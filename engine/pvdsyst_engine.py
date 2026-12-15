# PVDsyst - Simulation engine
# Datasheet single-diode model (De Soto 2006) driven by hourly NSRDB weather.
#
# Pipeline for every hour:
#   sun position (NOAA) -> plane-of-array irradiance (Perez / Hay-Davies / isotropic sky)
#   -> angle-of-incidence losses (ASHRAE IAM) -> soiling -> cell temperature (PVsyst/Faiman thermal model)
#   -> single-diode parameters translated to (G, T) -> maximum power point -> array (series x parallel)
#   -> mismatch, wiring, inverter -> AC power
#
# ENTRY POINT used by the web app (and by any replacement backend):  run_study(study, weather) -> results
# The results dictionary is documented in docs/ENGINE_API.md; the report module only reads that dictionary.

import numpy as np
from scipy.optimize import least_squares
from scipy.special import wrightomega

# Constants
k_eV = 8.617333262e-5        # Boltzmann constant (eV/K)
q = 1.602176634e-19          # elementary charge (C)
k_B = 1.380649e-23           # Boltzmann constant (J/K)
T_REF = 298.15               # STC cell temperature (K)
G_REF = 1000.0               # STC irradiance (W/m^2)


# =====================================================================================================
# Sun position (NOAA solar position algorithm, based on Meeus; ~0.01 deg accuracy)
# =====================================================================================================

def sun_position(time_utc, latitude, longitude):
  # time_utc: numpy datetime64 array. Returns zenith (apparent, deg) and azimuth (deg clockwise from north)
  julian_day = (time_utc - np.datetime64("1970-01-01T00:00")).astype("timedelta64[s]").astype(float)/86400 + 2440587.5
  T = (julian_day - 2451545.0)/36525

  mean_longitude = (280.46646 + T*(36000.76983 + 0.0003032*T)) % 360
  mean_anomaly = 357.52911 + T*(35999.05029 - 0.0001537*T)
  eccentricity = 0.016708634 - T*(0.000042037 + 0.0000001267*T)
  M = np.radians(mean_anomaly)
  equation_of_center = (np.sin(M)*(1.914602 - T*(0.004817 + 0.000014*T))
                        + np.sin(2*M)*(0.019993 - 0.000101*T) + np.sin(3*M)*0.000289)
  omega = np.radians(125.04 - 1934.136*T)
  apparent_longitude = mean_longitude + equation_of_center - 0.00569 - 0.00478*np.sin(omega)

  mean_obliquity = 23 + (26 + (21.448 - T*(46.815 + T*(0.00059 - T*0.001813)))/60)/60
  obliquity = mean_obliquity + 0.00256*np.cos(omega)
  declination = np.arcsin(np.sin(np.radians(obliquity))*np.sin(np.radians(apparent_longitude)))

  y = np.tan(np.radians(obliquity)/2)**2
  L0 = np.radians(mean_longitude)
  e = eccentricity
  equation_of_time = 4*np.degrees(y*np.sin(2*L0) - 2*e*np.sin(M) + 4*e*y*np.sin(M)*np.cos(2*L0)
                                  - 0.5*y**2*np.sin(4*L0) - 1.25*e**2*np.sin(2*M))   # minutes

  minutes_utc = ((time_utc - time_utc.astype("datetime64[D]")).astype("timedelta64[s]").astype(float))/60
  hour_angle = np.radians(((minutes_utc + equation_of_time + 4*longitude) % 1440)/4 - 180)

  lat = np.radians(latitude)
  cos_zenith = np.sin(lat)*np.sin(declination) + np.cos(lat)*np.cos(declination)*np.cos(hour_angle)
  zenith = np.degrees(np.arccos(np.clip(cos_zenith, -1, 1)))
  azimuth = (np.degrees(np.arctan2(np.sin(hour_angle),
                                   np.cos(hour_angle)*np.sin(lat) - np.tan(declination)*np.cos(lat))) + 180) % 360

  # Atmospheric refraction (NOAA approximation)
  elevation = 90 - zenith
  tan_el = np.tan(np.radians(elevation))
  with np.errstate(divide="ignore", invalid="ignore"):
    refraction = np.select(
      [elevation > 85, elevation > 5, elevation > -0.575],
      [0.0, 58.1/tan_el - 0.07/tan_el**3 + 0.000086/tan_el**5,
       1735 + elevation*(-518.2 + elevation*(103.4 + elevation*(-12.79 + elevation*0.711)))],
      default=-20.772/tan_el)/3600
  return zenith - refraction, azimuth


# =====================================================================================================
# Irradiance on the plane of the array
# =====================================================================================================

def angle_of_incidence(sun_zenith, sun_azimuth, tilt, panel_azimuth):
  zen, tlt = np.radians(sun_zenith), np.radians(tilt)
  cos_aoi = np.cos(zen)*np.cos(tlt) + np.sin(zen)*np.sin(tlt)*np.cos(np.radians(sun_azimuth - panel_azimuth))
  return np.degrees(np.arccos(np.clip(cos_aoi, -1, 1)))

def extraterrestrial_irradiance(time_local):
  # Spencer (1971) Earth-sun distance correction (W/m^2)
  day_of_year = (time_local.astype("datetime64[D]") - time_local.astype("datetime64[Y]")).astype(int) + 1
  b = 2*np.pi*day_of_year/365
  return 1366.1*(1.00011 + 0.034221*np.cos(b) + 0.00128*np.sin(b) + 0.000719*np.cos(2*b) + 0.000077*np.sin(2*b))

def relative_air_mass(sun_zenith):
  # Kasten & Young (1989)
  z = np.where(sun_zenith < 90, sun_zenith, np.nan)
  return 1/(np.cos(np.radians(z)) + 0.50572*(96.07995 - z)**-1.6364)

PEREZ_F1 = np.array([[-0.008, 0.588, -0.062], [0.130, 0.683, -0.151], [0.330, 0.487, -0.221], [0.568, 0.187, -0.295],
                     [0.873, -0.392, -0.362], [1.132, -1.237, -0.412], [1.060, -1.600, -0.359], [0.678, -0.327, -0.250]])
PEREZ_F2 = np.array([[-0.060, 0.072, -0.022], [-0.019, 0.066, -0.029], [0.055, -0.064, -0.026], [0.109, -0.152, -0.014],
                     [0.226, -0.462, 0.001], [0.288, -0.823, 0.056], [0.264, -1.127, 0.131], [0.156, -1.377, 0.251]])
PEREZ_CLEARNESS_EDGES = [1.065, 1.23, 1.5, 1.95, 2.8, 4.5, 6.2]

def sky_diffuse(model, dhi, dni, dni_extra, sun_zenith, aoi, tilt, air_mass):
  tlt = np.radians(tilt)
  cos_aoi = np.maximum(np.cos(np.radians(aoi)), 0)
  if model == "isotropic":
    return dhi*(1 + np.cos(tlt))/2
  if model == "haydavies":
    anisotropy = dni/dni_extra
    beam_ratio = cos_aoi/np.maximum(np.cos(np.radians(sun_zenith)), 0.01745)
    return dhi*(anisotropy*beam_ratio + (1 - anisotropy)*(1 + np.cos(tlt))/2)
  # Perez 1990 (allsitescomposite1990), PVsyst's default
  z = np.radians(sun_zenith)
  with np.errstate(divide="ignore", invalid="ignore"):
    clearness = ((dhi + dni)/dhi + 1.041*z**3)/(1 + 1.041*z**3)
  brightness = dhi*air_mass/dni_extra
  bin_index = np.digitize(np.nan_to_num(clearness, nan=1.0), PEREZ_CLEARNESS_EDGES)
  F1c, F2c = PEREZ_F1[bin_index], PEREZ_F2[bin_index]
  F1 = np.maximum(F1c[:, 0] + F1c[:, 1]*brightness + F1c[:, 2]*z, 0)
  F2 = F2c[:, 0] + F2c[:, 1]*brightness + F2c[:, 2]*z
  b = np.maximum(np.cos(z), np.cos(np.radians(85)))
  sky = dhi*((1 - F1)*(1 + np.cos(tlt))/2 + F1*cos_aoi/b + F2*np.sin(tlt))
  return np.where((dhi > 0) & np.isfinite(air_mass), np.maximum(sky, 0), 0)

def iam_ashrae(theta, b0):
  # Incidence angle modifier, ASHRAE form (PVsyst default b0 = 0.05)
  with np.errstate(divide="ignore", invalid="ignore"):
    iam = 1 - b0*(1/np.cos(np.radians(theta)) - 1)
  return np.clip(np.where(theta < 90, iam, 0), 0, 1)

def diffuse_effective_angles(tilt):
  # Brandemuehl & Beckman: equivalent incidence angles for sky and ground diffuse light (deg)
  sky = 59.7 - 0.1388*tilt + 0.001497*tilt**2
  ground = 90 - 0.5788*tilt + 0.002693*tilt**2
  return sky, ground


# =====================================================================================================
# Cell temperature (PVsyst / Faiman form)
# =====================================================================================================

MOUNTING_U = {                       # heat loss factors Uc (W/m^2/K), Uv (W/m^2/K per m/s)
  "free_standing": (29.0, 0.0),
  "semi_integrated": (20.0, 0.0),
  "integrated": (15.0, 0.0),
}

def cell_temperature(poa, t_air, wind_speed, efficiency_stc, mounting, absorptance=0.9):
  Uc, Uv = MOUNTING_U.get(mounting, MOUNTING_U["free_standing"])
  return t_air + absorptance*poa*(1 - efficiency_stc)/(Uc + Uv*wind_speed)


# =====================================================================================================
# Single-diode model: datasheet fit (De Soto 2006) and evaluation
# =====================================================================================================

def _desoto_equations(x, spec):
  # Five residuals of the De Soto (2006) system, scaled by Isc. x = [IL, ln I0, Rs, ln Rsh, n]
  IL, log_I0, Rs, log_Rsh, n = x
  I0, Rsh = np.exp(log_I0), np.exp(log_Rsh)
  a = n*k_B*T_REF/q
  Isc, Voc, Imp, Vmp, beta, alpha, Eg, dEgdT = spec
  e_mp = np.exp((Vmp + Imp*Rs)/a)
  T2 = T_REF + 2
  Voc2 = Voc + 2*beta
  a2 = a*T2/T_REF
  IL2 = IL + 2*alpha
  Eg2 = Eg*(1 + dEgdT*2)
  I02 = I0*(T2/T_REF)**3*np.exp(Eg/(k_eV*T_REF) - Eg2/(k_eV*T2))
  return np.array([
    (Isc - IL + I0*np.expm1(Isc*Rs/a) + Isc*Rs/Rsh)/Isc,                              # short circuit
    (-IL + I0*np.expm1(Voc/a) + Voc/Rsh)/Isc,                                         # open circuit
    (Imp - IL + I0*np.expm1((Vmp + Imp*Rs)/a) + (Vmp + Imp*Rs)/Rsh)/Isc,              # max power point
    (Imp - Vmp*((I0/a)*e_mp + 1/Rsh)/(1 + (I0*Rs/a)*e_mp + Rs/Rsh))/Isc,              # dP/dV = 0 at MPP
    (-IL2 + I02*np.expm1(Voc2/a2) + Voc2/Rsh)/Isc,                                    # Voc temperature coefficient
  ])

def fit_single_diode(cell):
  # Five De Soto parameters at STC from the datasheet: IL, I0, Rs, Rsh, a (= n k T / q, one cell)
  Isc, Voc, Imp, Vmp = cell["isc_a"], cell["voc_v"], cell["imp_a"], cell["vmp_v"]
  alpha = cell["alpha_isc_pct"]/100*Isc        # A/K
  beta = cell["beta_voc_pct"]/100*Voc          # V/K
  Eg, dEgdT = cell.get("eg_ev", 1.121), cell.get("degdt", -0.0002677)
  spec = (Isc, Voc, Imp, Vmp, beta, alpha, Eg, dEgdT)
  V_T = k_B*T_REF/q

  # Bounded least squares from a few starting points (single cells have Voc ~0.7 V, so start near n ~ 1.2)
  lower = [0.9*Isc, np.log(1e-25), 0.0, np.log(1e-3), 0.5]
  upper = [1.2*Isc, np.log(1e-3), 0.5*Vmp/Imp, np.log(1e10), 3.0]
  best = None
  for n0 in (1.2, 1.0, 1.5, 2.0):
    for Rs_frac in (0.02, 0.1):
      for Rsh0 in (100*Voc/Isc, 1000*Voc/Isc):
        x0 = [Isc, np.log(Isc) - Voc/(n0*V_T), Rs_frac*Vmp/Imp, np.log(Rsh0), n0]
        sol = least_squares(_desoto_equations, x0, args=(spec,), bounds=(lower, upper),
                            xtol=1e-15, ftol=1e-15, gtol=1e-15, max_nfev=4000)
        err = float(np.max(np.abs(sol.fun)))
        if best is None or err < best[1]:
          best = (sol.x, err)
      if best[1] < 1e-10:
        break
    if best[1] < 1e-10:
      break
  IL, log_I0, Rs, log_Rsh, n = best[0]
  a = n*V_T
  return {"IL": float(IL), "I0": float(np.exp(log_I0)), "Rs": float(Rs), "Rsh": float(np.exp(log_Rsh)),
          "a": float(a), "n": float(n), "alpha_isc": float(alpha), "beta_voc": float(beta),
          "Eg": Eg, "dEgdT": dEgdT, "fit_residual": best[1]}

def translate_parameters(p, G_eff, T_cell_C):
  # De Soto translation of the STC parameters to irradiance G_eff (W/m^2) and cell temperature (C)
  Tc = np.asarray(T_cell_C, float) + 273.15
  S = np.asarray(G_eff, float)
  Eg = p["Eg"]*(1 + p["dEgdT"]*(Tc - T_REF))
  IL = S/G_REF*(p["IL"] + p["alpha_isc"]*(Tc - T_REF))
  I0 = p["I0"]*(Tc/T_REF)**3*np.exp(p["Eg"]/(k_eV*T_REF) - Eg/(k_eV*Tc))
  with np.errstate(divide="ignore"):
    Rsh = p["Rsh"]*G_REF/S
  a = p["a"]*Tc/T_REF
  return IL, I0, p["Rs"], Rsh, a

def current_at_voltage(V, IL, I0, Rs, Rsh, a):
  # Explicit single-diode solution with the Lambert W function, written with Wright omega for stability
  Gsh = 1/Rsh
  log_arg = np.log(Rs*I0/(a*(Rs*Gsh + 1))) + (Rs*(IL + I0) + V)/(a*(Rs*Gsh + 1))
  return (IL + I0 - V*Gsh)/(Rs*Gsh + 1) - (a/Rs)*np.real(wrightomega(log_arg))

def open_circuit_voltage(IL, I0, Rsh, a):
  log_arg = np.log(I0*Rsh/a) + Rsh*(IL + I0)/a
  return (IL + I0)*Rsh - a*np.real(wrightomega(log_arg))

def max_power_point(IL, I0, Rs, Rsh, a):
  # Golden-section search for the maximum of P = V I(V) on [0, Voc], vectorised over all hours
  Voc = open_circuit_voltage(IL, I0, Rsh, a)
  lo, hi = np.zeros_like(Voc), Voc.copy()
  ratio = (np.sqrt(5) - 1)/2
  for _ in range(60):
    v1 = hi - ratio*(hi - lo)
    v2 = lo + ratio*(hi - lo)
    p1 = v1*current_at_voltage(v1, IL, I0, Rs, Rsh, a)
    p2 = v2*current_at_voltage(v2, IL, I0, Rs, Rsh, a)
    upper = p1 < p2
    lo = np.where(upper, v1, lo)
    hi = np.where(upper, hi, v2)
  Vmp = (lo + hi)/2
  Imp = current_at_voltage(Vmp, IL, I0, Rs, Rsh, a)
  Isc = current_at_voltage(np.zeros_like(Voc), IL, I0, Rs, Rsh, a)
  return Vmp, Imp, Voc, Isc

def cell_operating_point(params, G_eff, T_cell_C):
  # MPP of one cell at each (G, T); zero output in the dark
  G = np.atleast_1d(np.asarray(G_eff, float))
  T = np.broadcast_to(np.asarray(T_cell_C, float), G.shape)
  out = {k: np.zeros_like(G) for k in ("Vmp", "Imp", "Voc", "Isc", "Pmp")}
  lit = G > 1.0
  if lit.any():
    IL, I0, Rs, Rsh, a = translate_parameters(params, G[lit], T[lit])
    Vmp, Imp, Voc, Isc = max_power_point(IL, I0, np.full_like(IL, Rs), Rsh, a)
    for key, val in (("Vmp", Vmp), ("Imp", Imp), ("Voc", Voc), ("Isc", Isc), ("Pmp", Vmp*Imp)):
      out[key][lit] = val
  return out

def iv_curve(params, G_eff, T_cell_C, points=120):
  IL, I0, Rs, Rsh, a = translate_parameters(params, np.array([G_eff]), np.array([T_cell_C]))
  Voc = open_circuit_voltage(IL, I0, Rsh, a)[0]
  V = np.linspace(0, Voc, points)
  I = current_at_voltage(V, IL[0], I0[0], Rs, Rsh[0], a[0])
  return V, np.maximum(I, 0)


# =====================================================================================================
# Study
# =====================================================================================================

DEFAULT_ARRAY = {"cells_series": 60, "strings_parallel": 1, "tilt": 30.0, "azimuth": 180.0, "albedo": 0.2,
                 "mounting": "free_standing", "sky_model": "perez", "iam_b0": 0.05,
                 "soiling_pct": 2.0, "mismatch_pct": 1.0, "wiring_pct": 1.5, "inverter_eff_pct": 96.0}

def _select_hours(time_local, timing):
  # Boolean mask of the hours that belong to the study window
  mode = timing.get("mode", "period")
  days = time_local.astype("datetime64[D]")
  year = str(time_local[0].astype("datetime64[Y]"))
  if mode == "instant":
    # The hour that starts at instant_hour (NSRDB stamps hourly values at :00 or at the :30 midpoint)
    target = np.datetime64(f"{year}-{timing['instant_date']}T{int(timing['instant_hour']):02d}:00")
    mask = (time_local >= target) & (time_local < target + np.timedelta64(60, "m"))
    if not mask.any():
      i = int(np.argmin(np.abs((time_local - target).astype("timedelta64[m]").astype(float))))
      mask[i] = True
    first = np.argmax(mask)
    mask[:] = False
    mask[first] = True
    return mask
  if mode == "typical_day":
    month = (time_local.astype("datetime64[M]").astype(int) % 12) + 1
    return month == int(timing["typical_month"])
  start = np.datetime64(f"{year}-{timing.get('period_start', '01-01')}")
  end = np.datetime64(f"{year}-{timing.get('period_end', '12-31')}")
  return (days >= start) & (days <= end)

def run_study(study, weather):
  warnings = []
  cell = study["cell"]
  array = dict(DEFAULT_ARRAY, **study.get("array", {}))
  timing = study.get("timing", {"mode": "period"})
  lat = float(study["location"]["latitude"])
  lon = float(study["location"]["longitude"])

  # Hours in the study window
  mask = _select_hours(weather["time_local"], timing)
  if not mask.any():
    raise ValueError("The chosen study window contains no weather data.")
  t_local = weather["time_local"][mask]
  ghi, dni, dhi = (np.maximum(weather[k][mask], 0) for k in ("ghi", "dni", "dhi"))
  t_air, wind = weather["t_air"][mask], weather["wind_speed"][mask]
  steps = np.diff(weather["time_local"]).astype("timedelta64[m]").astype(float)
  dt_h = float(np.median(steps))/60 if steps.size else 1.0

  # Sun position (NSRDB timestamps are local standard time)
  t_utc = t_local - np.timedelta64(int(round(weather["utc_offset"]*60)), "m")
  zenith, azimuth = sun_position(t_utc, lat, lon)

  # Plane-of-array irradiance
  tilt, panel_az = float(array["tilt"]), float(array["azimuth"])
  aoi = angle_of_incidence(zenith, azimuth, tilt, panel_az)
  dni_extra = extraterrestrial_irradiance(t_local)
  air_mass = relative_air_mass(zenith)
  poa_beam = dni*np.maximum(np.cos(np.radians(aoi)), 0)
  poa_sky = sky_diffuse(array["sky_model"], dhi, dni, dni_extra, zenith, aoi, tilt, air_mass)
  poa_ground = ghi*float(array["albedo"])*(1 - np.cos(np.radians(tilt)))/2
  poa = poa_beam + poa_sky + poa_ground

  # Optical losses: angle of incidence, then soiling
  b0 = float(array["iam_b0"])
  sky_angle, ground_angle = diffuse_effective_angles(tilt)
  g_after_iam = poa_beam*iam_ashrae(aoi, b0) + poa_sky*iam_ashrae(sky_angle, b0) + poa_ground*iam_ashrae(ground_angle, b0)
  g_eff = g_after_iam*(1 - float(array["soiling_pct"])/100)

  # Cell model from the datasheet
  params = fit_single_diode(cell)
  stc = cell_operating_point(params, [G_REF], [25.0])
  if params["fit_residual"] > 1e-6:
    gap = (stc["Pmp"][0]/(cell["vmp_v"]*cell["imp_a"]) - 1)*100
    warnings.append(f"The datasheet values cannot be matched exactly by a physical single-diode model "
                    f"(max residual {params['fit_residual']:.1e}); the fitted model's STC power differs from "
                    f"Vmpp x Impp by {gap:+.2f} %.")
  area_cell = cell["area_cm2"]*1e-4                                   # m^2
  eff_stc = stc["Pmp"][0]/(G_REF*area_cell)

  # Cell temperature and operating point
  t_cell = cell_temperature(poa, t_air, wind, eff_stc, array["mounting"])
  op = cell_operating_point(params, g_eff, t_cell)
  op25 = cell_operating_point(params, g_eff, np.full_like(g_eff, 25.0))

  # Array: Ns cells in series per string, Np strings in parallel (identical cells)
  Ns, Np = int(array["cells_series"]), int(array["strings_parallel"])
  n_cells = Ns*Np
  area = n_cells*area_cell
  mismatch = 1 - float(array["mismatch_pct"])/100
  wiring = 1 - float(array["wiring_pct"])/100
  inverter = float(array["inverter_eff_pct"])/100
  p_dc = op["Pmp"]*n_cells*mismatch*wiring
  p_ac = p_dc*inverter
  p_stc_array = stc["Pmp"][0]*n_cells
  with np.errstate(divide="ignore", invalid="ignore"):
    efficiency = np.where(poa > 20, op["Pmp"]/(poa*area_cell), np.nan)

  # Energy (kWh) and summary metrics
  e = lambda p: float(np.sum(p)*dt_h/1000)
  n_days = len(np.unique(t_local.astype("datetime64[D]")))
  mode = timing.get("mode", "period")
  E_dc, E_ac = e(p_dc), e(p_ac)
  H_poa = float(np.sum(poa)*dt_h/1000)                      # kWh/m^2
  H_ghi = float(np.sum(ghi)*dt_h/1000)
  performance_ratio = E_ac/(H_poa*p_stc_array/1000) if H_poa > 0 else float("nan")
  lit = poa > 50
  stc = {k: np.asarray(v, float) for k, v in stc.items()}
  p_stc_array = float(p_stc_array)
  eff_stc = float(eff_stc)
  summary = {
    "mode": mode, "hours": int(mask.sum()), "days": n_days, "time_step_h": dt_h,
    "window_start": str(t_local[0]), "window_end": str(t_local[-1]),
    "array_cells": n_cells, "array_area_m2": area, "p_stc_w": p_stc_array,
    "voc_array_stc_v": float(stc["Voc"][0]*Ns), "isc_array_stc_a": float(stc["Isc"][0]*Np),
    "vmp_array_stc_v": float(stc["Vmp"][0]*Ns), "imp_array_stc_a": float(stc["Imp"][0]*Np),
    "efficiency_stc_pct": eff_stc*100,
    "energy_dc_kwh": E_dc, "energy_ac_kwh": E_ac,
    "avg_daily_ac_kwh": E_ac/n_days if mode != "instant" else float("nan"),
    "specific_yield_kwh_per_kwp": E_ac/(p_stc_array/1000),
    "performance_ratio": performance_ratio,
    "capacity_factor_pct": E_ac/(p_stc_array/1000*mask.sum()*dt_h)*100,
    "peak_power_ac_w": float(p_ac.max()), "peak_power_time": str(t_local[int(np.argmax(p_ac))]),
    "peak_efficiency_pct": float(np.nanmax(efficiency[lit])*100) if lit.any() else float("nan"),
    "mean_efficiency_pct": float(np.sum(op["Pmp"][lit])/np.sum(poa[lit]*area_cell)*100) if lit.any() else float("nan"),
    "insolation_poa_kwh_m2": H_poa, "insolation_ghi_kwh_m2": H_ghi,
    "max_cell_temp_c": float(np.max(t_cell)), "mean_air_temp_c": float(np.mean(t_air)),
  }
  if mode == "typical_day":
    # Average hour-of-day profile over the month
    hour_of_day = (t_local - t_local.astype("datetime64[D]")).astype("timedelta64[m]").astype(int)//60
    prof = {key: [float(np.mean(arr[hour_of_day == h])) for h in range(24)]
            for key, arr in (("p_ac", p_ac), ("poa", poa), ("ghi", ghi), ("t_cell", t_cell), ("t_air", t_air))}
    prof["p_ac_min"] = [float(np.min(p_ac[hour_of_day == h])) for h in range(24)]
    prof["p_ac_max"] = [float(np.max(p_ac[hour_of_day == h])) for h in range(24)]
    summary["typical_day_kwh"] = float(np.sum(prof["p_ac"])*dt_h/1000)
  else:
    prof = None

  # Daily and monthly energy
  day_index = t_local.astype("datetime64[D]")
  days = np.unique(day_index)
  daily = {"date": [str(d) for d in days],
           "energy_ac_kwh": [float(np.sum(p_ac[day_index == d])*dt_h/1000) for d in days],
           "insolation_poa_kwh_m2": [float(np.sum(poa[day_index == d])*dt_h/1000) for d in days]}
  month_index = t_local.astype("datetime64[M]")
  months = np.unique(month_index)
  monthly = {"month": [str(m) for m in months],
             "energy_ac_kwh": [float(np.sum(p_ac[month_index == m])*dt_h/1000) for m in months],
             "insolation_poa_kwh_m2": [float(np.sum(poa[month_index == m])*dt_h/1000) for m in months],
             "insolation_ghi_kwh_m2": [float(np.sum(ghi[month_index == m])*dt_h/1000) for m in months]}

  # Loss chain (array energy, kWh): horizontal irradiation -> AC output
  nominal = float(np.sum(g_eff)*dt_h/1000*area*eff_stc)
  chain = [
    ("Global horizontal irradiation on array area", H_ghi*area),
    ("Plane-of-array irradiation (transposition)", H_poa*area),
    ("After angle-of-incidence (IAM) loss", float(np.sum(g_after_iam)*dt_h/1000*area)),
    ("After soiling loss", float(np.sum(g_eff)*dt_h/1000*area)),
    ("Nominal DC energy at STC efficiency", nominal),
    ("After irradiance-level loss (cells at 25 C)", e(op25["Pmp"]*n_cells)),
    ("After temperature loss", e(op["Pmp"]*n_cells)),
    ("After mismatch loss", e(op["Pmp"]*n_cells*mismatch)),
    ("DC output (after wiring loss)", E_dc),
    ("AC output (after inverter)", E_ac),
  ]
  losses = [{"step": name, "energy_kwh": val} for name, val in chain]

  # Representative I-V curves (array level)
  def array_iv(label, G, T):
    V, I = iv_curve(params, G, T)
    return {"label": label, "G": float(G), "T_cell": float(T), "V": (V*Ns).tolist(), "I": (I*Np).tolist()}
  iv_curves = [array_iv("STC (1000 W/m², 25 °C)", 1000, 25)]
  noct_t = float(cell_temperature(np.array([800.0]), np.array([20.0]), np.array([1.0]), eff_stc, array["mounting"])[0])
  iv_curves.append(array_iv(f"800 W/m², {noct_t:.0f} °C (NMOT-like)", 800, noct_t))
  iv_curves.append(array_iv("200 W/m², 25 °C (low light)", 200, 25))
  i_peak = int(np.argmax(p_ac))
  if g_eff[i_peak] > 1:
    iv_curves.append(array_iv(f"Study peak: {str(t_local[i_peak])[:16].replace('T', ' ')} "
                              f"({g_eff[i_peak]:.0f} W/m², {t_cell[i_peak]:.0f} °C)", g_eff[i_peak], t_cell[i_peak]))

  # Datasheet check: what the fitted model predicts at STC and its temperature coefficients
  hot = cell_operating_point(params, [G_REF], [35.0])
  model_check = {
    "datasheet": {"isc_a": cell["isc_a"], "voc_v": cell["voc_v"], "imp_a": cell["imp_a"], "vmp_v": cell["vmp_v"],
                  "pmax_w": cell["pmax_w"], "gamma_pmax_pct": cell.get("gamma_pmax_pct")},
    "model": {"isc_a": float(stc["Isc"][0]), "voc_v": float(stc["Voc"][0]), "imp_a": float(stc["Imp"][0]),
              "vmp_v": float(stc["Vmp"][0]), "pmax_w": float(stc["Pmp"][0]),
              "gamma_pmax_pct": float((hot["Pmp"][0]/stc["Pmp"][0] - 1)/10*100)},
  }

  def series(x):
    return [None if not np.isfinite(v) else round(float(v), 4) for v in x]

  results = {
    "engine": "PVDsyst engine 1.0 (De Soto single-diode, NOAA sun position, Perez/Hay-Davies/isotropic sky)",
    "warnings": warnings,
    "location": {"latitude": lat, "longitude": lon, "elevation_m": weather["elevation"],
                 "utc_offset_h": weather["utc_offset"], "weather_source": weather["source"]},
    "summary": summary,
    "cell_model": {"params": params, "check": model_check, "area_cm2": cell["area_cm2"]},
    "timeseries": {"time": [str(t)[:16] for t in t_local], "ghi": series(ghi), "dni": series(dni), "dhi": series(dhi),
                   "poa": series(poa), "g_eff": series(g_eff), "sun_zenith": series(zenith), "sun_azimuth": series(azimuth),
                   "aoi": series(aoi), "t_air": series(t_air), "t_cell": series(t_cell), "wind_speed": series(wind),
                   "p_dc": series(p_dc), "p_ac": series(p_ac), "efficiency": series(efficiency)},
    "typical_day": prof,
    "daily": daily,
    "monthly": monthly,
    "losses": losses,
    "iv_curves": iv_curves,
  }
  if mode == "instant":
    results["instant"] = {k: float(v[0]) for k, v in (("ghi", ghi), ("dni", dni), ("dhi", dhi), ("poa", poa),
                          ("poa_beam", poa_beam), ("poa_sky", poa_sky), ("poa_ground", poa_ground), ("g_eff", g_eff),
                          ("sun_zenith", zenith), ("sun_azimuth", azimuth), ("aoi", aoi), ("t_air", t_air),
                          ("t_cell", t_cell), ("p_dc", p_dc), ("p_ac", p_ac),
                          ("v_mp", op["Vmp"]*Ns), ("i_mp", op["Imp"]*Np))}
    results["instant"]["time"] = str(t_local[0])[:16]
  return results
