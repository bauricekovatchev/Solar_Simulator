# PVDsyst engine validation
# PHYS 1640 final project, Baurice Kovatchev & Ethan Lynn
#
# This file checks each computational method in the engine against an answer obtained independently of that method,
# prints the results, and draws the validation figure for the paper.
#
# Run from the repository folder:
#   python validation/validate_engine.py > validation/validation_output.txt
# Outputs: the printed results, and validation/validation_figure.pdf (+ .png)
# Needs:   numpy, scipy, pandas, matplotlib, pvlib (pip install pvlib)
#
#   Check 1  Datasheet fit         least squares       vs the datasheet, a value the fit never sees, a plain root finder,
#                                                      and pvlib's own De Soto fitter
#   Check 2  Current and Voc       Newton's method     vs the exact Lambert W solution
#   Check 3  Maximum power point   golden section      vs the exact peak, found separately with Brent's method on dP/dV = 0
#   Check 4  Cell temperature      RK4                 vs the steady state and the exact solution for rising sunlight
#   Check 5  Photocurrent ceiling  trapezoid rule      vs the AM1.5G normalisation and each library cell's measured Isc
#   Check 6  Whole chain           independent code    vs pvlib and NREL's solar position algorithm, on a year of real weather

import json, os, sys, warnings
from pathlib import Path
import numpy as np
import pandas as pd
import pvlib
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from scipy import optimize
from scipy.special import wrightomega


# =====================================================================================================
# Setup
# This section loads the engine and the cell library, and sets the test conditions every check shares.
# =====================================================================================================

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/"engine"))
import pvdsyst_engine as eng

CELLS = json.load(open(ROOT/"data"/"cells.json"))["cells"]
h = 6.62607015e-34          # Planck constant (J s)
c = 2.99792458e8            # speed of light (m/s)
V_T = eng.k_B*eng.T_REF/eng.q                                      # thermal voltage at STC (V)
trapezoid = getattr(np, "trapezoid", None) or np.trapz
warnings.simplefilter("ignore")                                    # solvers warn on failed starts; the checks report results

# Test grid: every combination of these light levels (W/m^2) and cell temperatures (°C)
G_GRID, T_GRID = [x.ravel() for x in np.meshgrid([50, 200, 400, 600, 800, 1000, 1100], [-10, 10, 25, 45, 65, 80])]

def heading(text):
  print("\n" + "="*100 + "\n" + text + "\n" + "="*100)

# Role: one cell's five parameters at every grid condition, ready for Blocks 3 and 4.
def grid_parameters(params):
  IL, I0, Rs, Rsh, a = eng.translate_parameters(params, G_GRID, T_GRID)
  return IL, I0, np.full_like(IL, Rs), Rsh, a

# Role: one cell's five parameters at STC, as one-element arrays.
def stc_parameters(params):
  IL, I0, Rs, Rsh, a = eng.translate_parameters(params, np.array([1000.0]), np.array([25.0]))
  return IL, I0, np.full_like(IL, Rs), Rsh, a

# Role: a datasheet in the fit's units (A, V, A/K, V/K), as Block 1 builds it.
def datasheet(cell):
  Isc, Voc = cell["isc_a"], cell["voc_v"]
  return {"Isc": Isc, "Voc": Voc, "Imp": cell["imp_a"], "Vmp": cell["vmp_v"],
          "alpha": cell["alpha_isc_pct"]/100*Isc, "beta": cell["beta_voc_pct"]/100*Voc,
          "Eg": cell.get("eg_ev", 1.121), "dEgdT": cell.get("degdt", -0.0002677)}



# =====================================================================================================
# Check 1  Datasheet fit  (Block 1, nonlinear least squares)
# This section tests whether the fitted parameters reproduce the datasheet and the one datasheet value the fit never
# uses, and why the fit uses bounded least squares, by comparing it with a plain root finder and with pvlib's fitter.
# =====================================================================================================

# Role: the fit against the datasheet. Does the model reproduce it, including the value it never saw (gamma)?
def fit_vs_datasheet():
  heading("Check 1  Datasheet fit (least squares)")
  print(f"{'cell':28s} {'worst residual':>14s} {'Pmax model':>11s} {'Vmp x Imp':>10s} {'error':>8s}"
        f" {'gamma model':>12s} {'gamma datasheet':>16s}")
  out = {"gamma_model": [], "gamma_sheet": [], "exact": []}
  for cell in CELLS:
    p = eng.fit_single_diode(cell)
    stc = eng.cell_operating_point(p, [1000.0], [25.0])["Pmp"][0]
    hot = eng.cell_operating_point(p, [1000.0], [35.0])["Pmp"][0]
    gamma = (hot/stc - 1)/10*100                                   # model's power change per °C (%/°C)
    target = cell["vmp_v"]*cell["imp_a"]                           # datasheet power at STC (W)
    print(f"{cell['id']:28s} {p['fit_residual']:14.1e} {stc:11.4f} {target:10.4f} {100*(stc/target - 1):+7.3f}%"
          f" {gamma:12.3f} {cell['gamma_pmax_pct']:16.3f}")
    out["gamma_model"].append(gamma); out["gamma_sheet"].append(cell["gamma_pmax_pct"])
    out["exact"].append(p["fit_residual"] < 1e-6)
  print("Residual: largest of the five fit equations, as a fraction of Isc. Above ~1e-6 the datasheet cannot be matched\n"
        "exactly by a single-diode model, and the Pmax error shows by how much. Gamma (%/°C) is never used in the fit.")
  return out

# Role: why bounded least squares. From the engine's own 16 starting guesses, how often does a plain root finder succeed?
def root_finder_vs_least_squares():
  print("\n(b) Starts that reach the exact fit, from the engine's 16 starting guesses (cells with an exact fit only):")
  totals = [0, 0]
  for cell in CELLS:
    if eng.fit_single_diode(cell)["fit_residual"] > 1e-6:
      continue                                                     # no exact solution exists for this datasheet
    d = datasheet(cell)
    Isc, Voc, Imp, Vmp = d["Isc"], d["Voc"], d["Imp"], d["Vmp"]
    starts = [[Isc, np.log(Isc) - Voc/(n0*V_T), f*Vmp/Imp, np.log(r*Voc/Isc), n0]          # same guesses as Block 1
              for n0 in (1.2, 1.0, 1.5, 2.0) for f in (0.02, 0.1) for r in (100, 1000)]
    bounds = ([0.9*Isc, np.log(1e-25), 0.0, np.log(1e-3), 0.5], [1.2*Isc, np.log(1e-3), 0.5*Vmp/Imp, np.log(1e10), 3.0])
    n_root = n_lsq = 0
    with np.errstate(all="ignore"):
      for x0 in starts:
        x = optimize.root(eng.desoto_residuals, x0, args=(d,), method="hybr").x            # Powell hybrid, no bounds
        physical = x[2] >= 0 and 0.3 < x[4] < 4
        n_root += physical and np.max(np.abs(eng.desoto_residuals(x, d))) < 1e-8
        r = optimize.least_squares(eng.desoto_residuals, x0, args=(d,), bounds=bounds,
                                   xtol=1e-15, ftol=1e-15, gtol=1e-15, max_nfev=4000).fun
        n_lsq += np.max(np.abs(r)) < 1e-8
    totals[0] += n_root; totals[1] += n_lsq
    print(f"    {cell['id']:28s} root finder {n_root:2d}/16   bounded least squares {n_lsq:2d}/16")
  print(f"    total: root finder {totals[0]}, bounded least squares {totals[1]}")

# Role: an independent fitter. Does pvlib's De Soto fitter (a root finder) land on the same parameters?
def pvlib_fitter():
  print("\n(c) pvlib's De Soto fitter (pvlib.ivtools.sdm.fit_desoto) on the same datasheets:")
  for cell in CELLS:
    p = eng.fit_single_diode(cell)
    args = (cell["vmp_v"], cell["imp_a"], cell["voc_v"], cell["isc_a"], p["alpha_isc"], p["beta_voc"], 1)
    near = {"IL_0": 1.01*p["IL"], "Io_0": 1.1*p["I0"], "Rs_0": 1.1*max(p["Rs"], 1e-4), "Rsh_0": 1.1*p["Rsh"],
            "a_0": 1.02*p["a"]}                                     # within ~10% of our answer
    out = []
    for label, guess in (("default guess", {}), ("near our fit", near)):
      try:
        with np.errstate(all="ignore"):
          f, _ = pvlib.ivtools.sdm.fit_desoto(*args, EgRef=p["Eg"], dEgdT=p["dEgdT"], init_guess=guess)
        diff = max(abs(f["I_L_ref"]/p["IL"] - 1), abs(f["I_o_ref"]/p["I0"] - 1), abs(f["R_sh_ref"]/p["Rsh"] - 1),
                   abs(f["a_ref"]/p["a"] - 1))
        out.append(f"{label}: converged, parameters within {diff:.0e} of ours")
      except Exception:
        out.append(f"{label}: did not converge")
    print(f"    {cell['id']:28s} " + " | ".join(out))
  print("    pvlib's fitter needs a starting guess near the answer; where it converges it lands on the same parameters.")


# =====================================================================================================
# Check 2  Current and Voc  (Block 3, Newton's method)
# This section compares Newton's answers with the exact Lambert W solution of the same equation,
# and records Newton's error after each step for the figure.
# =====================================================================================================

# Role: the independent answer for I(V). The single-diode equation solved exactly with the Lambert W function.
def lambertw_current(V, IL, I0, Rs, Rsh, a):
  Gsh = 1/Rsh
  arg = np.log(Rs*I0/(a*(Rs*Gsh + 1))) + (Rs*(IL + I0) + V)/(a*(Rs*Gsh + 1))
  return (IL + I0 - V*Gsh)/(Rs*Gsh + 1) - (a/Rs)*np.real(wrightomega(arg))

# Role: the independent answer for Voc, by the same exact method.
def lambertw_voc(IL, I0, Rsh, a):
  arg = np.log(I0*Rsh/a) + Rsh*(IL + I0)/a
  return (IL + I0)*Rsh - a*np.real(wrightomega(arg))

# Role: Newton against the exact answer, for every cell, grid condition, and 101 voltages from 0 to Voc.
def newton_vs_exact():
  heading("Check 2  Current and Voc (Newton's method vs exact Lambert W)")
  print(f"{'cell':28s} {'max |dI|/IL':>12s} {'max |dVoc| (V)':>15s} {'Voc residual: Newton':>21s} {'Lambert W':>10s}")
  for cell in CELLS:
    IL, I0, Rs, Rsh, a = grid_parameters(eng.fit_single_diode(cell))
    Voc = lambertw_voc(IL, I0, Rsh, a)
    worst_I = max(np.max(np.abs(eng.current_at_voltage(f*Voc, IL, I0, Rs, Rsh, a)
                                - lambertw_current(f*Voc, IL, I0, Rs, Rsh, a))/IL) for f in np.linspace(0, 1, 101))
    voc_newton = eng.open_circuit_voltage(IL, I0, Rsh, a)
    residual = lambda V: np.max(np.abs(IL - I0*np.expm1(V/a) - V/Rsh)/IL)      # how well V satisfies the equation at I = 0
    print(f"{cell['id']:28s} {worst_I:12.1e} {np.max(np.abs(voc_newton - Voc)):15.1e} "
          f"{residual(voc_newton):21.1e} {residual(Voc):10.1e}")
  print("Where Voc differs, the residual shows which answer satisfies the equation: Lambert W subtracts two numbers near\n"
        "IL x Rsh, which loses precision when the fitted Rsh is very large.")

# Role: Newton's error after each step, for each cell at STC and its max-power voltage (figure panel a).
def newton_error_by_step(max_steps=6):
  saved = eng.NEWTON_MAX_STEPS
  errors = []
  for cell in CELLS:
    IL, I0, Rs, Rsh, a = stc_parameters(eng.fit_single_diode(cell))
    Vmp = eng.max_power_point(IL, I0, Rs, Rsh, a)[0]
    exact = lambertw_current(Vmp, IL, I0, Rs, Rsh, a)
    row = []
    for k in range(1, max_steps + 1):
      eng.NEWTON_MAX_STEPS = k                                     # stop Newton after k steps
      row.append(abs(eng.current_at_voltage(Vmp, IL, I0, Rs, Rsh, a)[0] - exact[0])/IL[0])
    errors.append(row)
  eng.NEWTON_MAX_STEPS = saved
  errors = np.array(errors)
  print(f"\nNewton's error after each step, worst of the 8 cells (STC, V = Vmp), as a fraction of the photocurrent:")
  print("    " + "   ".join(f"step {k}: {e:.0e}" for k, e in enumerate(errors.max(axis=0), start=1)))
  return {"steps": np.arange(1, max_steps + 1), "errors": errors}


# =====================================================================================================
# Check 3  Maximum power point  (Block 4, golden-section search)
# This section compares the voltage the search finds with the exact peak, found separately by Brent's method
# on dP/dV = 0, and records the search's error after each step for the figure.
# =====================================================================================================

# Role: the slope of the power curve. dP/dV = I + V dI/dV, with dI/dV taken exactly from the single-diode equation.
def power_slope(V, IL, I0, Rs, Rsh, a):
  I = eng.current_at_voltage(V, IL, I0, Rs, Rsh, a)
  g = I0/a*np.exp((V + I*Rs)/a) + 1/Rsh                           # slope of diode + shunt current at the junction
  return I + V*(-g/(1 + Rs*g))

# Role: the independent answer. Where exactly is the peak (the voltage where dP/dV = 0, by Brent's method)?
def exact_vmp(IL, I0, Rs, Rsh, a):
  Voc = eng.open_circuit_voltage(IL, I0, Rsh, a)
  return np.array([optimize.brentq(lambda V: float(power_slope(V, *args)), 0.0, voc, xtol=1e-15, rtol=1e-15)
                   for voc, args in zip(Voc, zip(IL, I0, Rs, Rsh, a))])

# Role: the search against the exact peak, for every cell at every grid condition.
def golden_vs_exact():
  heading("Check 3  Maximum power point (golden-section search vs the exact peak)")
  print(f"{'cell':28s} {'max |dV| / Vmp':>15s} {'max |dP| / Pmp':>15s}")
  for cell in CELLS:
    IL, I0, Rs, Rsh, a = grid_parameters(eng.fit_single_diode(cell))
    Vmp, Imp = eng.max_power_point(IL, I0, Rs, Rsh, a)[:2]
    V_true = exact_vmp(IL, I0, Rs, Rsh, a)
    P_true = V_true*eng.current_at_voltage(V_true, IL, I0, Rs, Rsh, a)
    print(f"{cell['id']:28s} {np.max(np.abs(Vmp/V_true - 1)):15.1e} {np.max(np.abs(Vmp*Imp/P_true - 1)):15.1e}")
  print("The voltage is found to ~1e-8, not to the search interval's final width (~3e-13 of Voc): near the flat peak,\n"
        "power at two nearby voltages differs by less than rounding error (~1e-16), so the search cannot tell which side\n"
        "is higher. The power lost to this is ~1e-16.")

# Role: the search's error after each step, for each cell at STC (figure panel b).
def golden_error_by_step():
  saved = eng.GOLDEN_STEPS
  errors = []
  for cell in CELLS:
    args = stc_parameters(eng.fit_single_diode(cell))
    V_true = exact_vmp(*args)[0]
    row = []
    for k in range(1, saved + 1):
      eng.GOLDEN_STEPS = k                                         # stop the search after k steps
      row.append(abs(eng.max_power_point(*args)[0][0]/V_true - 1))
    errors.append(row)
  eng.GOLDEN_STEPS = saved
  return {"steps": np.arange(1, saved + 1), "errors": np.array(errors)}


# =====================================================================================================
# Check 4  Cell temperature  (Block 7, RK4 on the heat-balance ODE)
# This section tests the engine's RK4 solution of  C dT/dt = absorbed heat - U (T - T_air)  against the steady state
# and against the exact solution when sunlight rises linearly, and measures how much thermal lag changes a cloudy day.
# =====================================================================================================

ABSORPTANCE = 0.9
U_FREE = eng.MOUNTING_U["free_standing"][0]                        # heat-loss coefficient, open-rack mounting (W/m^2/K)
TAU = eng.C_PANEL/U_FREE                                           # thermal time constant (s)

# Role: the exact answer for the convergence test. Temperature after sunlight rises from 0 to 1000 W/m^2 over one hour.
def exact_ramp_temperature(eff, t_air=20.0):
  Q = ABSORPTANCE*1000.0*(1 - eff)                                 # heat coming in at the end of the hour (W/m^2)
  r = Q/3600                                                       # how fast the heat input rises (W/m^2/s)
  return t_air + Q/U_FREE - r*TAU/U_FREE + r*TAU/U_FREE*np.exp(-3600/TAU)

# Role: RK4 against both independent answers, at a range of step sizes (figure panel c).
def rk4_vs_exact():
  heading("Check 4  Cell temperature (RK4 on the heat-balance ODE)")
  params = eng.fit_single_diode(CELLS[0])
  eff = eng.cell_operating_point(params, [1000.0], [25.0])["Pmp"][0]/(1000.0*CELLS[0]["area_cm2"]*1e-4)
  print(f"Heat capacity {eng.C_PANEL:.0f} J/m^2/K (assumed), U = {U_FREE} W/m^2/K -> thermal time constant "
        f"tau = {TAU/60:.1f} min")

  # (a) Light on from the second hour: after a few hours the ODE must sit at the steady-state temperature
  T_ode = eng.cell_temperature_ode([0, 800, 800, 800, 800], [20]*5, [1]*5, eff, "free_standing", 1.0)[-1]
  T_ss = eng.cell_temperature(800.0, 20.0, 1.0, eff, "free_standing")
  print(f"\n(a) 800 W/m^2, 20 °C air, 3 h after the light settles: ODE {T_ode:.6f} °C   steady state {T_ss:.6f} °C")

  # (b) One-hour linear rise in sunlight, at step sizes 3600/n seconds
  exact = exact_ramp_temperature(eff)
  saved = eng.ODE_STEP_S
  steps, errors = [], []
  for n in (2, 4, 8, 16, 32, 64, 128):
    eng.ODE_STEP_S = 3600/n                                        # run the engine's ODE at this RK4 step
    T = eng.cell_temperature_ode([0, 1000], [20, 20], [1, 1], eff, "free_standing", 1.0)[-1]
    steps.append(3600/n); errors.append(abs(T - exact))
  eng.ODE_STEP_S = saved
  print(f"\n(b) Error after a one-hour rise from 0 to 1000 W/m^2 (exact {exact:.6f} °C):")
  print(f"    {'step (s)':>9s} {'step/tau':>9s} {'RK4 error':>11s} {'error ratio':>12s}")
  for i, (step, err) in enumerate(zip(steps, errors)):
    ratio = f"{errors[i - 1]/err:12.1f}" if i > 0 and steps[i - 1] < 2*TAU else ""
    print(f"    {step:9.1f} {step/TAU:9.2f} {err:11.2e} {ratio}")
  print("    Steps longer than ~2 tau are near or past RK4's stability limit (~2.8 tau) and the error blows up. Below it,\n"
        "    halving the step cuts the error by a factor approaching 16: fourth-order convergence. The engine uses 300 s.")
  return {"steps": np.array(steps), "rk4": np.array(errors), "params": params, "eff": eff}

# Role: what the steady-state formula leaves out. How much does thermal lag change a day with passing clouds?
def thermal_lag_day(params, eff):
  minutes = np.arange(0, 12*60)                                    # 06:00 to 18:00, one-minute data
  poa = 1000*np.sin(np.pi*minutes/(12*60))*np.where((minutes//10) % 2 == 1, 0.3, 1.0)   # clouds every 10 minutes
  air, wind = np.full(len(minutes), 20.0), np.full(len(minutes), 1.0)
  T_ode = eng.cell_temperature_ode(poa, air, wind, eff, "free_standing", 1/60)
  T_steady = eng.cell_temperature(poa, air, wind, eff, "free_standing")
  E_ode = eng.cell_operating_point(params, poa, T_ode)["Pmp"].sum()/60
  E_steady = eng.cell_operating_point(params, poa, T_steady)["Pmp"].sum()/60
  print(f"\n(c) Synthetic day, clouds every 10 min (one cell): peak temperature ODE {T_ode.max():.1f} °C vs steady "
        f"{T_steady.max():.1f} °C;\n    day energy ODE {E_ode:.3f} Wh vs steady {E_steady:.3f} Wh "
        f"({100*(E_ode/E_steady - 1):+.2f} %)")


# =====================================================================================================
# Check 5  Photocurrent ceiling  (numerical integration of the AM1.5G spectrum)
# This section integrates the standard sunlight spectrum with the trapezoid rule, to get the total irradiance and the most
# current a cell could collect at a given band gap, and compares each library cell's measured current with that ceiling.
# =====================================================================================================

# Role: the most current per area if every photon above the band gap gave one electron (mA/cm^2).
def photocurrent_ceiling(Eg, lam, photons):
  cutoff = h*c/(Eg*eng.q)*1e9                                      # longest wavelength the cell can use (nm)
  use = lam <= cutoff
  return eng.q*trapezoid(photons[use], lam[use])/10                # A/m^2 -> mA/cm^2

# Role: the spectrum checks, and the ceiling across band gaps (figure panel f).
def spectrum_check():
  heading("Check 5  Photocurrent ceiling (integration of the AM1.5G spectrum)")
  data = np.loadtxt(ROOT/"ASTMG173.csv", delimiter=",", skiprows=2)
  lam, E = data[:, 0], data[:, 2]                                  # wavelength (nm), AM1.5G power per nm (W/m^2/nm)
  photons = E*lam*1e-9/(h*c)                                       # photons per second per m^2 per nm
  print(f"Integrated AM1.5G irradiance: {trapezoid(E, lam):.2f} W/m^2 (the standard spectrum is normalised to ~1000)")
  print(f"Ceiling at 1.12 eV (silicon): {photocurrent_ceiling(1.121, lam, photons):.1f} mA/cm^2;   "
        f"at 1.40 eV: {photocurrent_ceiling(1.40, lam, photons):.1f} mA/cm^2")
  print(f"\n{'cell':28s} {'Isc / area (mA/cm^2)':>21s} {'share of ceiling':>17s}")
  jsc = []
  for cell in CELLS:
    j = 1000*cell["isc_a"]/cell["area_cm2"]
    jsc.append(j)
    print(f"{cell['id']:28s} {j:21.1f} {100*j/photocurrent_ceiling(cell.get('eg_ev', 1.121), lam, photons):16.1f}%")
  print("Area is the library's cell area, derived from Pmax and the stated efficiency (tools/build_cells.py).")
  gaps = np.linspace(0.7, 2.2, 151)
  return {"gaps": gaps, "ceiling": np.array([photocurrent_ceiling(g, lam, photons) for g in gaps]),
          "cell_gaps": np.array([cell.get("eg_ev", 1.121) for cell in CELLS]), "jsc": np.array(jsc)}


# =====================================================================================================
# Check 6  Whole chain against pvlib  (Blocks 3 to 6 vs an independent implementation)
# This section runs the engine's sun position, light on the panel, and max power point on the same inputs as pvlib
# and NREL's solar position algorithm (SPA), using a year of real typical-year weather for Greensboro, NC.
# =====================================================================================================

# Role: real weather. A year of hourly TMY3 data for Greensboro, NC, shipped with pvlib.
def load_weather():
  df, meta = pvlib.iotools.read_tmy3(os.path.join(os.path.dirname(pvlib.__file__), "data", "723170TYA.CSV"),
                                     coerce_year=2023, map_variables=True)
  t_local = np.array((df.index - pd.Timedelta(minutes=30)).tz_localize(None).values.astype("datetime64[m]"))  # mid-hour
  t_utc = t_local - np.timedelta64(int(round(meta["TZ"]*60)), "m")
  return df, meta, t_local, t_utc

# Role: the whole chain against pvlib: sun position, light on the panel, and max power (figure panel e).
def chain_vs_pvlib():
  heading("Check 6  Whole chain against pvlib (independent implementation)")
  df, meta, t_local, t_utc = load_weather()
  lat, lon = meta["latitude"], meta["longitude"]

  # (a) Sun position vs SPA, for the hours the sun is up
  zen, az = eng.sun_position(t_utc, lat, lon)
  spa = pvlib.solarposition.spa_python(pd.DatetimeIndex(t_utc).tz_localize("UTC"), lat, lon)
  up = spa.apparent_elevation.values > 0
  print(f"(a) Sun position vs SPA, {up.sum()} daylight hours: max zenith difference "
        f"{np.max(np.abs(zen - spa.apparent_zenith.values)[up]):.4f} deg, max azimuth difference "
        f"{np.max(np.abs((az - spa.azimuth.values + 180) % 360 - 180)[up]):.4f} deg")

  # (b) Light on a 30-degree, south-facing panel vs pvlib, same sun angles and weather, for each sky model
  ghi, dni, dhi = df.ghi.values, df.dni.values, df.dhi.values
  dni_extra = np.asarray(pvlib.irradiance.get_extra_radiation(pd.DatetimeIndex(t_local), method="spencer",
                                                              solar_constant=1366.1))
  air_mass = np.asarray(pvlib.atmosphere.get_relative_airmass(zen, model="kastenyoung1989"))
  print(f"(b) Light on the panel over the year (kWh/m^2), engine vs pvlib:")
  diffs = {}
  for model in ("perez", "haydavies", "isotropic"):
    ours = eng.light_on_cell(ghi, dni, dhi, zen, az, t_local, dict(eng.DEFAULT_ARRAY, sky_model=model))["poa"]
    with np.errstate(all="ignore"):
      theirs = np.nan_to_num(np.asarray(pvlib.irradiance.get_total_irradiance(
        30, 180, zen, az, dni, ghi, dhi, dni_extra=dni_extra, airmass=air_mass, albedo=0.2, model=model)["poa_global"]))
    diffs[model] = ours - theirs
    print(f"    {model:10s} {ours.sum()/1000:10.3f} {theirs.sum()/1000:10.3f}   largest hourly difference "
          f"{np.max(np.abs(ours - theirs)):.3f} W/m^2")

  # (c) Max power vs pvlib's single-diode solver, same parameters, every cell at every grid condition
  worst = 0.0
  for cell in CELLS:
    IL, I0, Rs, Rsh, a = grid_parameters(eng.fit_single_diode(cell))
    Vmp, Imp = eng.max_power_point(IL, I0, Rs, Rsh, a)[:2]
    worst = max(worst, np.max(np.abs(Vmp*Imp/np.asarray(pvlib.pvsystem.singlediode(IL, I0, Rs, Rsh, a)["p_mp"]) - 1)))
  print(f"(c) Max power vs pvlib.pvsystem.singlediode, 8 cells x {len(G_GRID)} conditions: "
        f"largest relative difference {worst:.1e}")
  day_of_year = (t_local - t_local.astype("datetime64[Y]")).astype("timedelta64[m]").astype(float)/1440
  return {"day": day_of_year, "diffs": diffs}


# =====================================================================================================
# Figure  Validation figure for the paper
# This section draws one six-panel figure from the checks' results: how each iterative method's error falls step by step
# (top row), and how the results agree with independent answers (bottom row).
# =====================================================================================================

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"               # series colors, in fixed order
INK, QUIET_INK, GRID = "#191919", "#666666", "#e6e6e6"             # text, secondary text, grid lines
EPS = np.finfo(float).eps                                          # machine precision, ~2.2e-16

# Role: the shared look of every panel: recessive grid and axes, secondary-ink tick labels.
def style(ax, title, xlabel, ylabel):
  ax.set_title(title, loc="left", fontsize=8.5, color=INK, fontweight="bold")
  ax.set_xlabel(xlabel, color=INK); ax.set_ylabel(ylabel, color=INK)
  ax.grid(True, color=GRID, linewidth=0.6); ax.set_axisbelow(True)
  for side in ("top", "right"):
    ax.spines[side].set_visible(False)
  for side in ("left", "bottom"):
    ax.spines[side].set_color(QUIET_INK)
  ax.tick_params(colors=QUIET_INK, labelcolor=QUIET_INK)

# Role: a quiet reference line with its label written on the plot.
def reference(ax, x, y, text, xy, **kw):
  ax.plot(x, y, color=QUIET_INK, linewidth=1, linestyle="--", **kw)
  ax.annotate(text, xy=xy, xycoords="axes fraction", color=QUIET_INK, fontsize=7)

def make_figure(newton, golden, rk4, fit, chain, spectrum, path):
  plt.rcParams.update({"font.size": 8, "font.family": "DejaVu Sans"})
  fig, axes = plt.subplots(2, 3, figsize=(7.0, 4.6))

  # (a) Newton: error after each step, one line per cell
  ax = axes[0, 0]
  for row in newton["errors"]:
    ax.semilogy(newton["steps"], np.maximum(row, 1e-17), color=BLUE, linewidth=1.5, marker="o", markersize=3, alpha=0.7)
  ax.axhline(EPS, color=QUIET_INK, linewidth=1, linestyle=":")
  ax.annotate("machine precision", xy=(0.42, 0.13), xycoords="axes fraction", color=QUIET_INK, fontsize=7)
  style(ax, "(a) Newton's method, I(V)", "step", "error / photocurrent")
  ax.set_ylim(1e-17, 1e-1)

  # (b) Golden section: error after each step vs the interval width, with the rounding floor
  ax = axes[0, 1]
  for row in golden["errors"]:
    ax.semilogy(golden["steps"], np.maximum(row, 1e-17), color=BLUE, linewidth=1.5, alpha=0.7)
  k = golden["steps"]
  reference(ax, k, 0.618**k, "interval width 0.618$^k$", (0.30, 0.86))
  ax.axhline(np.sqrt(EPS), color=QUIET_INK, linewidth=1, linestyle=":")
  ax.annotate("rounding floor", xy=(0.66, 0.56), xycoords="axes fraction",
              color=QUIET_INK, fontsize=7)
  style(ax, "(b) Golden-section search, $V_{\\mathrm{mp}}$", "step", "relative error in $V_{\\mathrm{mp}}$")
  ax.set_ylim(1e-15, 1)

  # (c) RK4: error against step size, with the fourth-order reference and the stability limit
  ax = axes[0, 2]
  s = rk4["steps"]
  ok = s < 2*TAU                                                   # steps comfortably inside the stability limit
  ax.loglog(s[ok], rk4["rk4"][ok], color=BLUE, linewidth=1.5, marker="o", markersize=4)
  ax.loglog(s[~ok], rk4["rk4"][~ok], color=BLUE, linestyle="none", marker="o", markersize=4, markerfacecolor="white")
  ax.loglog(s[ok], rk4["rk4"][ok][-1]*(s[ok]/s[ok][-1])**4, color=QUIET_INK, linewidth=1, linestyle="--")
  ax.annotate("slope 4", xy=(0.30, 0.10), xycoords="axes fraction", color=QUIET_INK, fontsize=7)
  ax.axvline(2.785*TAU, color=QUIET_INK, linewidth=1, linestyle=":")
  ax.annotate("stability\nlimit\n2.8$\\tau$", xy=(0.81, 0.10), xycoords="axes fraction", color=QUIET_INK, fontsize=7)
  ax.axvline(eng.ODE_STEP_S, color=QUIET_INK, linewidth=1, linestyle="-.")
  ax.annotate("engine\nstep", xy=(0.36, 0.78), xycoords="axes fraction", color=QUIET_INK, fontsize=7)
  style(ax, "(c) RK4, sunlight ramp", "time step (s)", "error in $T$ (°C)")

  # (d) Fit: model temperature coefficient vs the datasheet value it never saw
  ax = axes[1, 0]
  gs, gm = np.array(fit["gamma_sheet"]), np.array(fit["gamma_model"])
  lim = [min(gs.min(), gm.min()) - 0.02, max(gs.max(), gm.max()) + 0.02]
  ax.plot(lim, lim, color=QUIET_INK, linewidth=1, linestyle="--")
  ax.annotate("model = datasheet", xy=(0.05, 0.88), xycoords="axes fraction", color=QUIET_INK, fontsize=7)
  ax.scatter(gs, gm, s=28, color=BLUE, edgecolor="white", linewidth=1, zorder=3)
  ax.set_xlim(lim); ax.set_ylim(lim); ax.set_aspect("equal")
  style(ax, "(d) Fit, held-out $\\gamma_{P_{\\max}}$", "datasheet $\\gamma_{P_{\\max}}$ (%/K)", "model $\\gamma_{P_{\\max}}$ (%/K)")

  # (e) Light on the panel: engine minus pvlib, every hour of the year, three sky models
  ax = axes[1, 1]
  for (model, label), color in zip((("perez", "Perez"), ("haydavies", "Hay-Davies"), ("isotropic", "isotropic")),
                                   (BLUE, ORANGE, AQUA)):
    ax.scatter(chain["day"], chain["diffs"][model], s=1.5, color=color, label=label, linewidths=0)
  style(ax, "(e) Light on panel vs pvlib", "day of year", "engine $-$ pvlib (W/m$^2$)")
  ax.set_ylim(-0.06, 0.06); ax.set_xlim(0, 365)
  ax.legend(frameon=False, fontsize=7, markerscale=5, loc="upper right", ncol=3, handletextpad=0.0, columnspacing=0.4)

  # (f) Spectrum: photocurrent ceiling across band gaps, with the library cells' measured currents
  ax = axes[1, 2]
  ax.plot(spectrum["gaps"], spectrum["ceiling"], color=BLUE, linewidth=2, label="AM1.5G ceiling")
  ax.scatter(spectrum["cell_gaps"], spectrum["jsc"], s=22, color=ORANGE, edgecolor="white", linewidth=1, zorder=3,
             label="library cells")
  ax.annotate("AM1.5G ceiling", xy=(1.42, 39), color=INK, fontsize=7)
  ax.annotate("library cells\n(measured $I_{\\mathrm{sc}}$/area)", xy=(1.11, 35), xytext=(0.70, 13), color=INK, fontsize=7,
              arrowprops={"arrowstyle": "-", "color": QUIET_INK, "linewidth": 0.8})
  style(ax, "(f) Photocurrent ceiling", "band gap (eV)", "current density (mA/cm$^2$)")

  fig.tight_layout(w_pad=1.2, h_pad=1.4)
  fig.savefig(path.with_suffix(".pdf"))
  fig.savefig(path.with_suffix(".png"), dpi=200)


if __name__ == "__main__":
  fit = fit_vs_datasheet()
  root_finder_vs_least_squares()
  pvlib_fitter()
  newton_vs_exact()
  newton = newton_error_by_step()
  golden_vs_exact()
  golden = golden_error_by_step()
  rk4 = rk4_vs_exact()
  thermal_lag_day(rk4["params"], rk4["eff"])
  spectrum = spectrum_check()
  chain = chain_vs_pvlib()
  make_figure(newton, golden, rk4, fit, chain, spectrum, ROOT/"validation"/"validation_figure")
  print("\nFigure saved: validation/validation_figure.pdf and .png")
