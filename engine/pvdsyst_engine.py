# PVDsyst simulation engine
# PHYS 1640 final project, Baurice Kovatchev & Ethan Lynn
#
# This file turns a cell datasheet and hourly weather into the power of a PV array, hour by hour.
#
# I-V ENGINE: the physics we built and test. It works on ONE cell.
#   Block 1  Datasheet fit         datasheet -> five single-diode parameters at STC     (nonlinear least squares)
#   Block 2  Translation           parameters at STC -> parameters at any light and temperature
#   Block 3  Current at a voltage  single-diode equation solved for I(V)                (Newton's method)
#   Block 4  Maximum power point   the voltage that maximizes V x I                     (golden-section search)
#
# SUPPORTING MODELS: standard published models that supply the engine's two inputs and use its output.
#   Block 5  Sun position
#   Block 6  Light reaching the cell   -> G_eff, the engine's first input
#   Block 7  Cell temperature          -> T_cell, the engine's second input   (RK4 on the heat-balance ODE)
#   Block 8  Study: runs every hour, scales one cell up to the array, totals the energy
#
# Entry point used by the web app: run_study(study, weather) -> results   (formats in docs/ENGINE_API.md)

import numpy as np
from scipy.optimize import least_squares


# =====================================================================================================
# Block 0  Constants
# This section sets the physical constants and the standard test conditions (STC),
# the reference point that datasheet values and fitted parameters are quoted at.
# =====================================================================================================

q = 1.602176634e-19          # elementary charge (C)
k_B = 1.380649e-23           # Boltzmann constant (J/K)
k_eV = 8.617333262e-5        # Boltzmann constant (eV/K), for band-gap terms
T_REF = 298.15               # STC cell temperature (K), 25 °C
G_REF = 1000.0               # STC irradiance (W/m^2)


# =====================================================================================================
# Block 1  Datasheet fit  (I-V engine)
# This section finds the cell's five single-diode parameters at STC (IL, I0, Rs, Rsh, n),
# by solving five equations built from the datasheet with bounded nonlinear least squares.
# =====================================================================================================

# Role: the fit's scorecard. How far is a trial set of parameters from reproducing the datasheet?
def desoto_residuals(x, d):
  # Trial parameters (I0 and Rsh are searched as logarithms because they span many decades)
  IL, log_I0, Rs, log_Rsh, n = x
  I0, Rsh, a = np.exp(log_I0), np.exp(log_Rsh), n*k_B*T_REF/q
  Isc, Voc, Imp, Vmp = d["Isc"], d["Voc"], d["Imp"], d["Vmp"]

  # The same cell 2 K hotter, using the Block 2 rules, for the fifth equation
  p = {"IL": IL, "I0": I0, "Rs": Rs, "Rsh": Rsh, "a": a, "alpha_isc": d["alpha"], "Eg": d["Eg"], "dEgdT": d["dEgdT"]}
  IL2, I02, _, Rsh2, a2 = translate_parameters(p, G_REF, 25.0 + 2.0)
  Voc2 = Voc + 2.0*d["beta"]

  # Slope of the diode current at the max power point, for the fourth equation
  slope = I0/a*np.exp((Vmp + Imp*Rs)/a)

  # Each line is zero when the parameters reproduce one datasheet fact
  return np.array([
    Isc - IL + I0*np.expm1(Isc*Rs/a) + Isc*Rs/Rsh,                       # curve passes through (0, Isc)
    -IL + I0*np.expm1(Voc/a) + Voc/Rsh,                                  # curve passes through (Voc, 0)
    Imp - IL + I0*np.expm1((Vmp + Imp*Rs)/a) + (Vmp + Imp*Rs)/Rsh,       # curve passes through (Vmp, Imp)
    Imp - Vmp*(slope + 1/Rsh)/(1 + Rs*(slope + 1/Rsh)),                  # power peaks there (dP/dV = 0)
    -IL2 + I02*np.expm1(Voc2/a2) + Voc2/Rsh2,                            # Voc falls with heat at the datasheet rate
  ])/Isc                                                                 # scaled by Isc so the five are comparable

# Role: the cell's identity. Which five parameters describe this cell at standard test conditions?
def fit_single_diode(cell):
  # Datasheet values in SI units
  d = {"Isc": cell["isc_a"], "Voc": cell["voc_v"], "Imp": cell["imp_a"], "Vmp": cell["vmp_v"],
       "alpha": cell["alpha_isc_pct"]/100*cell["isc_a"],      # Isc temperature coefficient (A/K)
       "beta": cell["beta_voc_pct"]/100*cell["voc_v"],        # Voc temperature coefficient (V/K)
       "Eg": cell.get("eg_ev", 1.121),                        # band gap at STC (eV), silicon by default
       "dEgdT": cell.get("degdt", -0.0002677)}                # fractional band-gap change per K
  Isc, Voc, Imp, Vmp = d["Isc"], d["Voc"], d["Imp"], d["Vmp"]
  V_T = k_B*T_REF/q                                           # thermal voltage at STC (V)

  # Bounds that keep every parameter physical: [IL, ln I0, Rs, ln Rsh, n]
  lower = [0.9*Isc, np.log(1e-25), 0.0,         np.log(1e-3), 0.5]
  upper = [1.2*Isc, np.log(1e-3),  0.5*Vmp/Imp, np.log(1e10), 3.0]

  # Several starting guesses, because one start can stall in a poor fit (I0 guessed from Voc = n V_T ln(Isc/I0))
  starts = [[Isc, np.log(Isc) - Voc/(n0*V_T), f*Vmp/Imp, np.log(r*Voc/Isc), n0]
            for n0 in (1.2, 1.0, 1.5, 2.0) for f in (0.02, 0.1) for r in (100, 1000)]

  # Keep the fit with the smallest worst-case residual, and stop once it matches the datasheet to 1e-10
  best_x, best_err = None, np.inf
  for x0 in starts:
    sol = least_squares(desoto_residuals, x0, args=(d,), bounds=(lower, upper),
                        xtol=1e-15, ftol=1e-15, gtol=1e-15, max_nfev=4000)
    err = np.max(np.abs(sol.fun))
    if err < best_err:
      best_x, best_err = sol.x, err
    if best_err < 1e-10:
      break

  # The parameters Block 2 needs (a = n V_T is the diode term's voltage scale)
  IL, log_I0, Rs, log_Rsh, n = best_x
  return {"IL": float(IL), "I0": float(np.exp(log_I0)), "Rs": float(Rs), "Rsh": float(np.exp(log_Rsh)),
          "a": float(n*V_T), "n": float(n), "alpha_isc": d["alpha"], "beta_voc": d["beta"],
          "Eg": d["Eg"], "dEgdT": d["dEgdT"], "fit_residual": float(best_err)}


# =====================================================================================================
# Block 2  Translation  (I-V engine)
# This section moves the five STC parameters to the light and temperature of any hour,
# by applying the De Soto (2006) rules for how each parameter depends on irradiance and cell temperature.
# =====================================================================================================

# Role: carries the cell into any hour. What are its five parameters at this light level and temperature?
def translate_parameters(p, G_eff, T_cell_C):
  # Conditions of this hour: light reaching the cell (W/m^2) and cell temperature (K)
  G = np.asarray(G_eff, float)
  T = np.asarray(T_cell_C, float) + 273.15

  # Band gap at this temperature: narrows slightly as the cell heats (eV)
  Eg = p["Eg"]*(1 + p["dEgdT"]*(T - T_REF))

  # The five parameters at this hour
  IL = G/G_REF*(p["IL"] + p["alpha_isc"]*(T - T_REF))                    # photocurrent: proportional to light, rises slightly with heat
  I0 = p["I0"]*(T/T_REF)**3*np.exp(p["Eg"]/(k_eV*T_REF) - Eg/(k_eV*T))   # dark current: grows steeply with heat
  a = p["a"]*T/T_REF                                                     # diode voltage scale n k T / q: proportional to temperature
  Rs = p["Rs"]                                                           # series resistance: held constant
  with np.errstate(divide="ignore"):
    Rsh = p["Rsh"]*G_REF/G                                               # shunt resistance: inversely proportional to light (assumption)
  return IL, I0, Rs, Rsh, a


# =====================================================================================================
# Block 3  Current at a voltage  (I-V engine)
# This section solves the single-diode equation for the current at any voltage, and for Voc,
# by Newton's method, because the current appears on both sides of the equation and has no simple formula.
# =====================================================================================================

NEWTON_TOL = 1e-12        # stop once a step changes the answer by less than this (A or V)
NEWTON_MAX_STEPS = 100    # safety limit on the number of steps

# Role: the I-V curve itself. What current does the cell deliver at a given voltage?
def current_at_voltage(V, IL, I0, Rs, Rsh, a):
  # Start at the photocurrent, which is never below the answer, so each step moves toward it without overshooting
  I = np.broadcast_to(IL, np.broadcast(V, IL, I0, Rs, Rsh, a).shape).astype(float)
  for _ in range(NEWTON_MAX_STEPS):
    Vj = V + I*Rs                                         # voltage across the junction itself
    f = IL - I0*np.expm1(Vj/a) - Vj/Rsh - I               # single-diode equation: zero at the right current
    df = -I0*Rs/a*np.exp(Vj/a) - Rs/Rsh - 1               # its slope with respect to I
    step = f/df                                           # Newton step
    I = I - step
    if np.max(np.abs(step)) < NEWTON_TOL:
      break
  return I

# Role: where the I-V curve ends. What is the highest voltage it reaches, where the current falls to zero (Voc)?
def open_circuit_voltage(IL, I0, Rsh, a):
  # Start at the Voc of a cell with no shunt leakage, which is never below the answer
  V = a*np.log1p(IL/I0)
  for _ in range(NEWTON_MAX_STEPS):
    g = IL - I0*np.expm1(V/a) - V/Rsh                     # single-diode equation at zero current: zero at Voc
    dg = -I0/a*np.exp(V/a) - 1/Rsh                        # its slope with respect to V
    step = g/dg                                           # Newton step
    V = V - step
    if np.max(np.abs(step)) < NEWTON_TOL:
      break
  return V



# =====================================================================================================
# Block 4  Maximum power point  (I-V engine)
# This section finds the operating point where the cell delivers the most power each hour,
# by a golden-section search over voltage from 0 to Voc, using Block 3 for the current at each trial voltage.
# =====================================================================================================

GOLDEN_STEPS = 60         # each step keeps 61.8% of the interval; past ~40 steps rounding near the flat peak sets the limit (~1e-8 of Vmp)

# Role: the operating point. At which voltage does V x I peak, and what are Vmp, Imp, Voc and Isc?
def max_power_point(IL, I0, Rs, Rsh, a):
  # Search interval: power is zero at both ends, V = 0 and V = Voc
  Voc = open_circuit_voltage(IL, I0, Rsh, a)
  lo, hi = np.zeros_like(Voc), Voc.copy()
  ratio = (np.sqrt(5) - 1)/2                              # golden-section fraction, 0.618

  # Compare power at two inner voltages and drop the side that cannot hold the peak
  for _ in range(GOLDEN_STEPS):
    v1 = hi - ratio*(hi - lo)
    v2 = lo + ratio*(hi - lo)
    p1 = v1*current_at_voltage(v1, IL, I0, Rs, Rsh, a)
    p2 = v2*current_at_voltage(v2, IL, I0, Rs, Rsh, a)
    peak_is_right = p1 < p2
    lo = np.where(peak_is_right, v1, lo)
    hi = np.where(peak_is_right, hi, v2)

  # The four points that describe this hour's curve
  Vmp = (lo + hi)/2
  Imp = current_at_voltage(Vmp, IL, I0, Rs, Rsh, a)
  Isc = current_at_voltage(np.zeros_like(Voc), IL, I0, Rs, Rsh, a)
  return Vmp, Imp, Voc, Isc

# Role: the engine's front door. Given the cell and each hour's light and temperature, what does one cell produce?
def cell_operating_point(params, G_eff, T_cell_C):
  # One entry per hour
  G = np.atleast_1d(np.asarray(G_eff, float))
  T = np.broadcast_to(np.asarray(T_cell_C, float), G.shape)

  # Dark hours (1 W/m^2 or less) produce nothing and are skipped
  out = {k: np.zeros_like(G) for k in ("Vmp", "Imp", "Voc", "Isc", "Pmp")}
  lit = G > 1.0
  if lit.any():
    IL, I0, Rs, Rsh, a = translate_parameters(params, G[lit], T[lit])          # Block 2
    Vmp, Imp, Voc, Isc = max_power_point(IL, I0, np.full_like(IL, Rs), Rsh, a)  # Blocks 3 and 4
    for key, val in (("Vmp", Vmp), ("Imp", Imp), ("Voc", Voc), ("Isc", Isc), ("Pmp", Vmp*Imp)):
      out[key][lit] = val
  return out

# Role: the full curve for plots. What current flows at evenly spaced voltages from 0 to Voc?
def iv_curve(params, G_eff, T_cell_C, points=120):
  IL, I0, Rs, Rsh, a = translate_parameters(params, np.array([G_eff]), np.array([T_cell_C]))
  Voc = open_circuit_voltage(IL, I0, Rsh, a)[0]
  V = np.linspace(0, Voc, points)
  I = current_at_voltage(V, IL[0], I0[0], Rs, Rsh[0], a[0])
  return V, np.maximum(I, 0)                              # clip tiny negative rounding at Voc


# =====================================================================================================
# Block 5  Sun position  (supporting model)
# This section finds where the sun is in the sky at each hour,
# by the NOAA solar position algorithm (based on Meeus, Astronomical Algorithms), accurate to about 0.01 degrees.
# =====================================================================================================

# Role: the sun's direction. Where is the sun (zenith and azimuth, degrees) at each moment?
def sun_position(time_utc, latitude, longitude):
  # Time in Julian centuries since noon on 1 January 2000
  julian_day = (time_utc - np.datetime64("1970-01-01T00:00")).astype("timedelta64[s]").astype(float)/86400 + 2440587.5
  T = (julian_day - 2451545.0)/36525

  # The sun's position along its apparent yearly path
  mean_longitude = (280.46646 + T*(36000.76983 + 0.0003032*T)) % 360
  mean_anomaly = 357.52911 + T*(35999.05029 - 0.0001537*T)
  eccentricity = 0.016708634 - T*(0.000042037 + 0.0000001267*T)
  M = np.radians(mean_anomaly)
  equation_of_center = (np.sin(M)*(1.914602 - T*(0.004817 + 0.000014*T))
                        + np.sin(2*M)*(0.019993 - 0.000101*T) + np.sin(3*M)*0.000289)
  omega = np.radians(125.04 - 1934.136*T)
  apparent_longitude = mean_longitude + equation_of_center - 0.00569 - 0.00478*np.sin(omega)

  # Declination: the sun's angle north or south of the equator
  mean_obliquity = 23 + (26 + (21.448 - T*(46.815 + T*(0.00059 - T*0.001813)))/60)/60
  obliquity = mean_obliquity + 0.00256*np.cos(omega)
  declination = np.arcsin(np.sin(np.radians(obliquity))*np.sin(np.radians(apparent_longitude)))

  # Equation of time: how far solar noon drifts from clock noon over the year (minutes)
  y = np.tan(np.radians(obliquity)/2)**2
  L0 = np.radians(mean_longitude)
  e = eccentricity
  equation_of_time = 4*np.degrees(y*np.sin(2*L0) - 2*e*np.sin(M) + 4*e*y*np.sin(M)*np.cos(2*L0)
                                  - 0.5*y**2*np.sin(4*L0) - 1.25*e**2*np.sin(2*M))

  # Hour angle: how far the sun has turned past local solar noon
  minutes_utc = ((time_utc - time_utc.astype("datetime64[D]")).astype("timedelta64[s]").astype(float))/60
  hour_angle = np.radians(((minutes_utc + equation_of_time + 4*longitude) % 1440)/4 - 180)

  # Zenith (angle from straight up) and azimuth (compass direction, clockwise from north)
  lat = np.radians(latitude)
  cos_zenith = np.sin(lat)*np.sin(declination) + np.cos(lat)*np.cos(declination)*np.cos(hour_angle)
  zenith = np.degrees(np.arccos(np.clip(cos_zenith, -1, 1)))
  azimuth = (np.degrees(np.arctan2(np.sin(hour_angle),
                                   np.cos(hour_angle)*np.sin(lat) - np.tan(declination)*np.cos(lat))) + 180) % 360

  # Atmospheric refraction lifts the sun slightly near the horizon (NOAA approximation)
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
# Block 6  Light reaching the cell  (supporting model)
# This section turns the weather file's horizontal sunlight into G_eff, the light that actually reaches the cell,
# by splitting it into direct sun, sky light and ground reflection on the tilted panel, then removing glass and dirt losses.
# =====================================================================================================

# Role: the sun's angle on the panel. How far from straight-on does direct sunlight hit it (degrees)?
def angle_of_incidence(sun_zenith, sun_azimuth, tilt, panel_azimuth):
  zen, tlt = np.radians(sun_zenith), np.radians(tilt)
  cos_aoi = np.cos(zen)*np.cos(tlt) + np.sin(zen)*np.sin(tlt)*np.cos(np.radians(sun_azimuth - panel_azimuth))
  return np.degrees(np.arccos(np.clip(cos_aoi, -1, 1)))

# Role: sunlight above the atmosphere. How bright is the sun today at Earth's distance (W/m^2, Spencer 1971)?
def extraterrestrial_irradiance(time_local):
  day_of_year = (time_local.astype("datetime64[D]") - time_local.astype("datetime64[Y]")).astype(int) + 1
  b = 2*np.pi*day_of_year/365
  return 1366.1*(1.00011 + 0.034221*np.cos(b) + 0.00128*np.sin(b) + 0.000719*np.cos(2*b) + 0.000077*np.sin(2*b))

# Role: path through the air. How many atmospheres thick is the path to the sun at this angle (Kasten & Young 1989)?
def relative_air_mass(sun_zenith):
  z = np.where(sun_zenith < 90, sun_zenith, np.nan)
  return 1/(np.cos(np.radians(z)) + 0.50572*(96.07995 - z)**-1.6364)

# Perez (1990) coefficients: how sky brightness is spread around the sun and the horizon, for 8 classes of sky clearness
PEREZ_F1 = np.array([[-0.008, 0.588, -0.062], [0.130, 0.683, -0.151], [0.330, 0.487, -0.221], [0.568, 0.187, -0.295],
                     [0.873, -0.392, -0.362], [1.132, -1.237, -0.412], [1.060, -1.600, -0.359], [0.678, -0.327, -0.250]])
PEREZ_F2 = np.array([[-0.060, 0.072, -0.022], [-0.019, 0.066, -0.029], [0.055, -0.064, -0.026], [0.109, -0.152, -0.014],
                     [0.226, -0.462, 0.001], [0.288, -0.823, 0.056], [0.264, -1.127, 0.131], [0.156, -1.377, 0.251]])
PEREZ_CLEARNESS_EDGES = [1.065, 1.23, 1.5, 1.95, 2.8, 4.5, 6.2]

# Role: sky light on the panel. How much of the sky's diffuse light lands on the tilted panel (W/m^2)?
def sky_diffuse(model, dhi, dni, dni_extra, sun_zenith, aoi, tilt, air_mass):
  tlt = np.radians(tilt)
  cos_aoi = np.maximum(np.cos(np.radians(aoi)), 0)

  # Isotropic: the sky is equally bright in every direction
  if model == "isotropic":
    return dhi*(1 + np.cos(tlt))/2

  # Hay-Davies: part of the sky light comes from the bright region around the sun
  if model == "haydavies":
    anisotropy = dni/dni_extra
    beam_ratio = cos_aoi/np.maximum(np.cos(np.radians(sun_zenith)), 0.01745)
    return dhi*(anisotropy*beam_ratio + (1 - anisotropy)*(1 + np.cos(tlt))/2)

  # Perez 1990 (default, as in PVsyst): extra brightness around the sun and along the horizon, by sky type
  z = np.radians(sun_zenith)
  with np.errstate(divide="ignore", invalid="ignore"):
    clearness = ((dhi + dni)/dhi + 1.041*z**3)/(1 + 1.041*z**3)
  brightness = dhi*air_mass/dni_extra
  bin_index = np.digitize(np.nan_to_num(clearness, nan=1.0), PEREZ_CLEARNESS_EDGES)
  F1c, F2c = PEREZ_F1[bin_index], PEREZ_F2[bin_index]
  F1 = np.maximum(F1c[:, 0] + F1c[:, 1]*brightness + F1c[:, 2]*z, 0)        # weight of the region around the sun
  F2 = F2c[:, 0] + F2c[:, 1]*brightness + F2c[:, 2]*z                       # weight of the horizon band
  b = np.maximum(np.cos(z), np.cos(np.radians(85)))
  sky = dhi*((1 - F1)*(1 + np.cos(tlt))/2 + F1*cos_aoi/b + F2*np.sin(tlt))
  return np.where((dhi > 0) & np.isfinite(air_mass), np.maximum(sky, 0), 0)

# Role: reflection off the glass. What fraction of light gets through at this angle (ASHRAE form, b0 = 0.05 default)?
def iam_ashrae(theta, b0):
  with np.errstate(divide="ignore", invalid="ignore"):
    iam = 1 - b0*(1/np.cos(np.radians(theta)) - 1)
  return np.clip(np.where(theta < 90, iam, 0), 0, 1)

# Role: angles for diffuse light. At what single angle do sky and ground light effectively arrive (Brandemuehl & Beckman)?
def diffuse_effective_angles(tilt):
  sky = 59.7 - 0.1388*tilt + 0.001497*tilt**2
  ground = 90 - 0.5788*tilt + 0.002693*tilt**2
  return sky, ground

# Role: the engine's first input. How much light reaches the cell each hour (G_eff), and how much is lost on the way?
def light_on_cell(ghi, dni, dhi, zenith, azimuth, t_local, array):
  tilt = float(array["tilt"])

  # Light on the tilted panel (plane of array, POA): direct sun + sky light + light reflected off the ground
  aoi = angle_of_incidence(zenith, azimuth, tilt, float(array["azimuth"]))
  poa_beam = dni*np.maximum(np.cos(np.radians(aoi)), 0)
  poa_sky = sky_diffuse(array["sky_model"], dhi, dni, extraterrestrial_irradiance(t_local), zenith, aoi, tilt,
                        relative_air_mass(zenith))
  poa_ground = ghi*float(array["albedo"])*(1 - np.cos(np.radians(tilt)))/2
  poa = poa_beam + poa_sky + poa_ground

  # Reflection off the glass, each part at its own effective angle
  b0 = float(array["iam_b0"])
  sky_angle, ground_angle = diffuse_effective_angles(tilt)
  g_after_iam = poa_beam*iam_ashrae(aoi, b0) + poa_sky*iam_ashrae(sky_angle, b0) + poa_ground*iam_ashrae(ground_angle, b0)

  # Dirt on the glass
  g_eff = g_after_iam*(1 - float(array["soiling_pct"])/100)
  return {"aoi": aoi, "poa_beam": poa_beam, "poa_sky": poa_sky, "poa_ground": poa_ground, "poa": poa,
          "g_after_iam": g_after_iam, "g_eff": g_eff}


# =====================================================================================================
# Block 7  Cell temperature  (supporting model, with an RK4 solution of the heat-balance ODE)
# This section finds the cell temperature each hour, the engine's second input,
# by solving the panel's heat balance  C dT/dt = absorbed heat - U (T - T_air)  with fourth-order Runge-Kutta,
# so the panel warms and cools gradually (thermal lag) instead of jumping to its steady temperature.
# =====================================================================================================

MOUNTING_U = {                       # heat-loss coefficients (PVsyst defaults): Uc (W/m^2/K), Uv (W/m^2/K per m/s)
  "free_standing": (29.0, 0.0),      # open air behind the panel: cools best
  "semi_integrated": (20.0, 0.0),    # partly enclosed behind
  "integrated": (15.0, 0.0),         # built into a roof: cools worst
}                                    # Uv = 0 in these defaults, so wind speed does not change the temperature
C_PANEL = 9.5e3             # heat capacity per m^2 of panel (J/m^2/K), assumed: ~11 kg/m^2 at ~850 J/kg/K, typical glass panel
ODE_STEP_S = 300.0          # RK4 time step (s): 5 minutes, close to the panel's ~5.5-minute response time

# Role: the temperature the panel settles at. Where does heat lost to the air balance the heat coming in?
def cell_temperature(poa, t_air, wind_speed, efficiency_stc, mounting, absorptance=0.9):
  Uc, Uv = MOUNTING_U.get(mounting, MOUNTING_U["free_standing"])
  heat_in = absorptance*poa*(1 - efficiency_stc)          # absorbed light minus the share turned into electricity (W/m^2)
  return t_air + heat_in/(Uc + Uv*wind_speed)             # temperature at which heat lost to the air equals heat in

# Role: the engine's second input. How hot is the cell each hour, given that it takes time to warm and cool?
def cell_temperature_ode(poa, t_air, wind_speed, efficiency_stc, mounting, dt_h, absorptance=0.9):
  # Hourly inputs as plain lists (fast in a step-by-step loop)
  Uc, Uv = MOUNTING_U.get(mounting, MOUNTING_U["free_standing"])
  heat = (absorptance*np.asarray(poa, float)*(1 - efficiency_stc)).tolist()     # heat coming in (W/m^2)
  loss = (Uc + Uv*np.asarray(wind_speed, float)).tolist()                        # heat-loss coefficient (W/m^2/K)
  air = np.asarray(t_air, float).tolist()                                        # air temperature (°C)

  # RK4 steps per weather interval, and their length in seconds
  n_sub = max(1, int(round(dt_h*3600/ODE_STEP_S)))
  step = dt_h*3600/n_sub

  # Start settled at the first hour's steady temperature, then step through each interval
  T = [air[0] + heat[0]/loss[0]]
  for i in range(len(heat) - 1):
    # Heating rate (K/s) at fraction x of the way through this interval, inputs interpolated between the two hours
    def rate(Tc, x):
      q = heat[i] + x*(heat[i + 1] - heat[i])
      u = loss[i] + x*(loss[i + 1] - loss[i])
      ta = air[i] + x*(air[i + 1] - air[i])
      return (q - u*(Tc - ta))/C_PANEL

    Tc = T[-1]
    for k in range(n_sub):
      x0, xm, x1 = k/n_sub, (k + 0.5)/n_sub, (k + 1)/n_sub                     # start, middle and end of this step
      k1 = rate(Tc, x0)                                                          # slope at the start
      k2 = rate(Tc + step/2*k1, xm)                                              # slope at the middle, using k1
      k3 = rate(Tc + step/2*k2, xm)                                              # slope at the middle, using k2
      k4 = rate(Tc + step*k3, x1)                                                # slope at the end, using k3
      Tc += step/6*(k1 + 2*k2 + 2*k3 + k4)                                       # weighted average of the four slopes
    T.append(Tc)
  return np.array(T)


# =====================================================================================================
# Block 8  Study  (supporting model)
# This section runs the whole simulation for the chosen place, time window, cell and array,
# by passing every hour through Blocks 5 to 7 and the I-V engine, scaling one cell up to the array,
# and totalling the energy, losses and summary figures used by the website and the PDF report.
# =====================================================================================================

DEFAULT_ARRAY = {"cells_series": 60, "strings_parallel": 1, "tilt": 30.0, "azimuth": 180.0, "albedo": 0.2,
                 "mounting": "free_standing", "sky_model": "perez", "iam_b0": 0.05,
                 "soiling_pct": 2.0, "mismatch_pct": 1.0, "wiring_pct": 1.5, "inverter_eff_pct": 96.0}

# Role: the time window. Which hours of the weather file belong to this study?
def _select_hours(time_local, timing):
  mode = timing.get("mode", "period")
  days = time_local.astype("datetime64[D]")
  year = str(time_local[0].astype("datetime64[Y]"))

  # Single instant: the one hour that starts at instant_hour (NSRDB stamps hourly values at :00 or at :30)
  if mode == "instant":
    target = np.datetime64(f"{year}-{timing['instant_date']}T{int(timing['instant_hour']):02d}:00")
    mask = (time_local >= target) & (time_local < target + np.timedelta64(60, "m"))
    if not mask.any():
      i = int(np.argmin(np.abs((time_local - target).astype("timedelta64[m]").astype(float))))
      mask[i] = True
    first = np.argmax(mask)
    mask[:] = False
    mask[first] = True
    return mask

  # Typical day: every hour of the chosen month
  if mode == "typical_day":
    month = (time_local.astype("datetime64[M]").astype(int) % 12) + 1
    return month == int(timing["typical_month"])

  # Period: every hour between the start and end dates
  start = np.datetime64(f"{year}-{timing.get('period_start', '01-01')}")
  end = np.datetime64(f"{year}-{timing.get('period_end', '12-31')}")
  return (days >= start) & (days <= end)

# Role: the whole simulation. What does this array produce over the study window, and where is energy lost?
def run_study(study, weather):
  # Study settings
  cell = study["cell"]
  array = dict(DEFAULT_ARRAY, **study.get("array", {}))
  timing = study.get("timing", {"mode": "period"})
  mode = timing.get("mode", "period")
  lat, lon = float(study["location"]["latitude"]), float(study["location"]["longitude"])
  warnings = []

  # --- Hours in the study window, plus a one-day lead-in so the temperature ODE starts from a settled state ---
  mask = _select_hours(weather["time_local"], timing)
  if not mask.any():
    raise ValueError("The chosen study window contains no weather data.")
  steps = np.diff(weather["time_local"]).astype("timedelta64[m]").astype(float)
  dt_h = float(np.median(steps))/60 if steps.size else 1.0                             # time step (hours)
  hours = np.flatnonzero(mask)
  span = slice(max(hours[0] - int(round(24/dt_h)), 0), hours[-1] + 1)                # lead-in day + window
  keep = mask[span]                                                                    # which hours of the span are the window

  # --- Weather over the span ---
  t_local = weather["time_local"][span]
  ghi, dni, dhi = (np.maximum(weather[k][span], 0) for k in ("ghi", "dni", "dhi"))    # negative readings set to 0
  t_air, wind = weather["t_air"][span], weather["wind_speed"][span]

  # --- Light reaching the cell each hour (Blocks 5 and 6) ---
  t_utc = t_local - np.timedelta64(int(round(weather["utc_offset"]*60)), "m")        # NSRDB times are local standard time
  zenith, azimuth = sun_position(t_utc, lat, lon)
  light = light_on_cell(ghi, dni, dhi, zenith, azimuth, t_local, array)

  # --- The cell's parameters from its datasheet (Block 1), and the cell at STC ---
  params = fit_single_diode(cell)
  stc = cell_operating_point(params, [G_REF], [25.0])
  if params["fit_residual"] > 1e-6:
    gap = (stc["Pmp"][0]/(cell["vmp_v"]*cell["imp_a"]) - 1)*100
    warnings.append(f"The datasheet values cannot be matched exactly by a physical single-diode model "
                    f"(max residual {params['fit_residual']:.1e}); the fitted model's STC power differs from "
                    f"Vmpp x Impp by {gap:+.2f} %.")
  area_cell = cell["area_cm2"]*1e-4                                   # one cell's area (m^2)
  eff_stc = float(stc["Pmp"][0]/(G_REF*area_cell))                    # cell efficiency at STC

  # --- Cell temperature over the span (Block 7), then keep only the hours in the study window ---
  t_cell = cell_temperature_ode(light["poa"], t_air, wind, eff_stc, array["mounting"], dt_h)
  t_local, ghi, dni, dhi, t_air, wind, zenith, azimuth, t_cell = (
    x[keep] for x in (t_local, ghi, dni, dhi, t_air, wind, zenith, azimuth, t_cell))
  light = {k: v[keep] for k, v in light.items()}
  poa, g_eff = light["poa"], light["g_eff"]

  # --- One cell's max power point every hour (Blocks 2 to 4) ---
  op = cell_operating_point(params, g_eff, t_cell)
  op25 = cell_operating_point(params, g_eff, np.full_like(g_eff, 25.0))   # same hours with the cell held at 25 °C, to size the heat loss

  # --- Array: Ns cells in series per string, Np strings in parallel, all identical ---
  Ns, Np = int(array["cells_series"]), int(array["strings_parallel"])
  n_cells = Ns*Np
  area = n_cells*area_cell                                            # active cell area of the array (m^2)
  mismatch = 1 - float(array["mismatch_pct"])/100                     # share kept after cell-to-cell mismatch
  wiring = 1 - float(array["wiring_pct"])/100                         # share kept after wiring resistance
  inverter = float(array["inverter_eff_pct"])/100                     # inverter efficiency, DC to AC
  p_dc = op["Pmp"]*n_cells*mismatch*wiring                            # array DC power each hour (W)
  p_ac = p_dc*inverter                                                # AC power delivered each hour (W)
  p_stc_array = float(stc["Pmp"][0]*n_cells)                          # array rated power at STC (W)
  with np.errstate(divide="ignore", invalid="ignore"):
    efficiency = np.where(poa > 20, op["Pmp"]/(poa*area_cell), np.nan)    # cell efficiency each hour, skipped in very dim light

  # --- Energy totals and summary figures ---
  def kwh(power):                                                     # hourly power (W) or light (W/m^2) -> kWh or kWh/m^2
    return float(np.sum(power)*dt_h/1000)
  E_dc, E_ac = kwh(p_dc), kwh(p_ac)
  H_poa, H_ghi = kwh(poa), kwh(ghi)                                   # sunlight per m^2 on the panel and on the ground
  n_days = len(np.unique(t_local.astype("datetime64[D]")))
  lit = poa > 50                                                      # hours bright enough to judge efficiency
  summary = {
    "mode": mode, "hours": int(mask.sum()), "days": n_days, "time_step_h": dt_h,
    "window_start": str(t_local[0]), "window_end": str(t_local[-1]),
    "array_cells": n_cells, "array_area_m2": area, "p_stc_w": p_stc_array,
    "voc_array_stc_v": float(stc["Voc"][0]*Ns), "isc_array_stc_a": float(stc["Isc"][0]*Np),
    "vmp_array_stc_v": float(stc["Vmp"][0]*Ns), "imp_array_stc_a": float(stc["Imp"][0]*Np),
    "efficiency_stc_pct": eff_stc*100,
    "energy_dc_kwh": E_dc, "energy_ac_kwh": E_ac,
    "avg_daily_ac_kwh": E_ac/n_days if mode != "instant" else float("nan"),
    "specific_yield_kwh_per_kwp": E_ac/(p_stc_array/1000),            # energy per kW of rated power
    "performance_ratio": E_ac/(H_poa*p_stc_array/1000) if H_poa > 0 else float("nan"),   # actual vs ideal energy
    "capacity_factor_pct": E_ac/(p_stc_array/1000*mask.sum()*dt_h)*100,                  # actual vs full power all the time
    "peak_power_ac_w": float(p_ac.max()), "peak_power_time": str(t_local[int(np.argmax(p_ac))]),
    "peak_efficiency_pct": float(np.nanmax(efficiency[lit])*100) if lit.any() else float("nan"),
    "mean_efficiency_pct": float(np.sum(op["Pmp"][lit])/np.sum(poa[lit]*area_cell)*100) if lit.any() else float("nan"),
    "insolation_poa_kwh_m2": H_poa, "insolation_ghi_kwh_m2": H_ghi,
    "max_cell_temp_c": float(np.max(t_cell)), "mean_air_temp_c": float(np.mean(t_air)),
  }

  # --- Typical day: average of each hour of the day over the chosen month ---
  prof = None
  if mode == "typical_day":
    hour_of_day = (t_local - t_local.astype("datetime64[D]")).astype("timedelta64[m]").astype(int)//60
    prof = {key: [float(np.mean(arr[hour_of_day == h])) for h in range(24)]
            for key, arr in (("p_ac", p_ac), ("poa", poa), ("ghi", ghi), ("t_cell", t_cell), ("t_air", t_air))}
    prof["p_ac_min"] = [float(np.min(p_ac[hour_of_day == h])) for h in range(24)]
    prof["p_ac_max"] = [float(np.max(p_ac[hour_of_day == h])) for h in range(24)]
    summary["typical_day_kwh"] = float(np.sum(prof["p_ac"])*dt_h/1000)

  # --- Daily and monthly totals ---
  def totals(period, series):                                         # energy or sunlight summed over each day or month
    return [kwh(series[period == p]) for p in np.unique(period)]
  day, month = t_local.astype("datetime64[D]"), t_local.astype("datetime64[M]")
  daily = {"date": [str(d) for d in np.unique(day)],
           "energy_ac_kwh": totals(day, p_ac), "insolation_poa_kwh_m2": totals(day, poa)}
  monthly = {"month": [str(m) for m in np.unique(month)],
             "energy_ac_kwh": totals(month, p_ac), "insolation_poa_kwh_m2": totals(month, poa),
             "insolation_ghi_kwh_m2": totals(month, ghi)}

  # --- Loss chain: array energy (kWh) at each step from horizontal sunlight to AC output ---
  chain = [
    ("Global horizontal irradiation on array area", H_ghi*area),
    ("Plane-of-array irradiation (transposition)", H_poa*area),
    ("After angle-of-incidence (IAM) loss", kwh(light["g_after_iam"])*area),
    ("After soiling loss", kwh(g_eff)*area),
    ("Nominal DC energy at STC efficiency", kwh(g_eff)*area*eff_stc),
    ("After irradiance-level loss (cells at 25 C)", kwh(op25["Pmp"]*n_cells)),
    ("After temperature loss", kwh(op["Pmp"]*n_cells)),
    ("After mismatch loss", kwh(op["Pmp"]*n_cells*mismatch)),
    ("DC output (after wiring loss)", E_dc),
    ("AC output (after inverter)", E_ac),
  ]
  losses = [{"step": name, "energy_kwh": val} for name, val in chain]

  # --- Representative I-V curves of the whole array ---
  def array_iv(label, G, T):                                          # one cell's curve scaled: volts x Ns, amps x Np
    V, I = iv_curve(params, G, T)
    return {"label": label, "G": float(G), "T_cell": float(T), "V": (V*Ns).tolist(), "I": (I*Np).tolist()}
  noct_t = float(cell_temperature(np.array([800.0]), np.array([20.0]), np.array([1.0]), eff_stc, array["mounting"])[0])
  iv_curves = [array_iv("STC (1000 W/m², 25 °C)", 1000, 25),
               array_iv(f"800 W/m², {noct_t:.0f} °C (NMOT-like)", 800, noct_t),
               array_iv("200 W/m², 25 °C (low light)", 200, 25)]
  i_peak = int(np.argmax(p_ac))
  if g_eff[i_peak] > 1:
    iv_curves.append(array_iv(f"Study peak: {str(t_local[i_peak])[:16].replace('T', ' ')} "
                              f"({g_eff[i_peak]:.0f} W/m², {t_cell[i_peak]:.0f} °C)", g_eff[i_peak], t_cell[i_peak]))

  # --- Datasheet check: the model at STC, and its power loss per °C (the datasheet's gamma is never used in the fit) ---
  hot = cell_operating_point(params, [G_REF], [35.0])
  model_check = {
    "datasheet": {"isc_a": cell["isc_a"], "voc_v": cell["voc_v"], "imp_a": cell["imp_a"], "vmp_v": cell["vmp_v"],
                  "pmax_w": cell["pmax_w"], "gamma_pmax_pct": cell.get("gamma_pmax_pct")},
    "model": {"isc_a": float(stc["Isc"][0]), "voc_v": float(stc["Voc"][0]), "imp_a": float(stc["Imp"][0]),
              "vmp_v": float(stc["Vmp"][0]), "pmax_w": float(stc["Pmp"][0]),
              "gamma_pmax_pct": float((hot["Pmp"][0]/stc["Pmp"][0] - 1)/10*100)},
  }

  # --- Results dictionary for the website and the report (format in docs/ENGINE_API.md) ---
  def series(x):                                                      # hourly array -> JSON list, gaps as null
    return [None if not np.isfinite(v) else round(float(v), 4) for v in x]
  results = {
    "engine": "PVDsyst engine 1.2 (De Soto single-diode solved by Newton's method, RK4 cell temperature, NOAA sun position, "
              "Perez/Hay-Davies/isotropic sky)",
    "warnings": warnings,
    "location": {"latitude": lat, "longitude": lon, "elevation_m": weather["elevation"],
                 "utc_offset_h": weather["utc_offset"], "weather_source": weather["source"]},
    "summary": summary,
    "cell_model": {"params": params, "check": model_check, "area_cm2": cell["area_cm2"]},
    "timeseries": {"time": [str(t)[:16] for t in t_local], "ghi": series(ghi), "dni": series(dni), "dhi": series(dhi),
                   "poa": series(poa), "g_eff": series(g_eff), "sun_zenith": series(zenith), "sun_azimuth": series(azimuth),
                   "aoi": series(light["aoi"]), "t_air": series(t_air), "t_cell": series(t_cell), "wind_speed": series(wind),
                   "p_dc": series(p_dc), "p_ac": series(p_ac), "efficiency": series(efficiency)},
    "typical_day": prof,
    "daily": daily,
    "monthly": monthly,
    "losses": losses,
    "iv_curves": iv_curves,
  }
  if mode == "instant":
    results["instant"] = {k: float(np.asarray(v)[0]) for k, v in (
      ("ghi", ghi), ("dni", dni), ("dhi", dhi), ("poa", poa), ("poa_beam", light["poa_beam"]),
      ("poa_sky", light["poa_sky"]), ("poa_ground", light["poa_ground"]), ("g_eff", g_eff),
      ("sun_zenith", zenith), ("sun_azimuth", azimuth), ("aoi", light["aoi"]), ("t_air", t_air),
      ("t_cell", t_cell), ("p_dc", p_dc), ("p_ac", p_ac), ("v_mp", op["Vmp"]*Ns), ("i_mp", op["Imp"]*Np))}
    results["instant"]["time"] = str(t_local[0])[:16]
  return results
