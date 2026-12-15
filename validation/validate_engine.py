# PVDsyst engine validation
# PHYS 1640 final project, Baurice Kovatchev & Ethan Lynn
#
# This file checks each computational method in the engine against an answer obtained independently of that method.
# Run it from the repository folder:   python validation/validate_engine.py
#
#   Check 1  Datasheet fit           nonlinear least squares   vs the datasheet, plus one value the fit never sees
#   Check 2  Current and Voc         Newton's method           vs the exact Lambert W solution
#   Check 3  Maximum power point     golden-section search     vs the peak condition dP/dV = 0
#   Check 4  Cell temperature        RK4 on the heat ODE       vs the steady state and the exact solution for rising sunlight
#   Check 5  Photocurrent ceiling    numerical integration     vs each library cell's measured Isc
#
# Check 5 tests a calculation that is NOT in the website's hourly simulation, which scales photocurrent with irradiance
# (a fixed AM1.5G spectral shape). It shows the physical ceiling that scaling sits under.

import json, sys
from pathlib import Path
import numpy as np
from scipy.special import wrightomega

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/"engine"))
import pvdsyst_engine as eng

CELLS = json.load(open(ROOT/"data"/"cells.json"))["cells"]
h = 6.62607015e-34          # Planck constant (J s)
c = 2.99792458e8            # speed of light (m/s)
trapezoid = getattr(np, "trapezoid", None) or np.trapz

# Test grid: every combination of these light levels (W/m^2) and cell temperatures (°C)
G_GRID, T_GRID = [x.ravel() for x in np.meshgrid([50, 200, 400, 600, 800, 1000, 1100], [-10, 10, 25, 45, 65, 80])]

def heading(text):
  print("\n" + "="*100 + "\n" + text + "\n" + "="*100)

# Role: one cell's five parameters at every grid condition, ready for Blocks 3 and 4.
def grid_parameters(params):
  IL, I0, Rs, Rsh, a = eng.translate_parameters(params, G_GRID, T_GRID)
  return IL, I0, np.full_like(IL, Rs), Rsh, a


# =====================================================================================================
# Check 1  Datasheet fit  (Block 1, nonlinear least squares)
# This section tests whether the fitted parameters reproduce the datasheet, by evaluating the model at STC,
# and tests the temperature physics with the datasheet's power temperature coefficient, which the fit never uses.
# =====================================================================================================

def check_fit():
  heading("Check 1  Datasheet fit (least squares)")
  print(f"{'cell':28s} {'worst residual':>14s} {'Pmax model':>11s} {'Vmp x Imp':>10s} {'error':>8s}"
        f" {'gamma model':>12s} {'gamma datasheet':>16s}")
  for cell in CELLS:
    p = eng.fit_single_diode(cell)
    stc = eng.cell_operating_point(p, [1000.0], [25.0])["Pmp"][0]
    hot = eng.cell_operating_point(p, [1000.0], [35.0])["Pmp"][0]
    gamma = (hot/stc - 1)/10*100                                   # model's power change per °C (%/°C)
    target = cell["vmp_v"]*cell["imp_a"]                           # datasheet power at STC (W)
    print(f"{cell['id']:28s} {p['fit_residual']:14.1e} {stc:11.4f} {target:10.4f} {100*(stc/target - 1):+7.3f}%"
          f" {gamma:12.3f} {cell.get('gamma_pmax_pct', float('nan')):16.3f}")
  print("Residual: largest of the five fit equations, as a fraction of Isc. Above ~1e-6 the datasheet cannot be matched\n"
        "exactly by a single-diode model, and the Pmax error shows by how much. Gamma (%/°C) is held out of the fit.")


# =====================================================================================================
# Check 2  Current and Voc  (Block 3, Newton's method)
# This section compares Newton's answers with the exact Lambert W solution of the same equation,
# then shows how fast Newton's error shrinks from one step to the next.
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

def check_newton():
  heading("Check 2  Current and Voc (Newton's method vs exact Lambert W)")
  print(f"{'cell':28s} {'max |dI|/IL':>12s} {'max |dVoc| (V)':>15s} {'Voc residual: Newton':>21s} {'Lambert W':>10s}")
  for cell in CELLS:
    IL, I0, Rs, Rsh, a = grid_parameters(eng.fit_single_diode(cell))

    # Current at 101 voltages from 0 to Voc, at every grid condition
    Voc = lambertw_voc(IL, I0, Rsh, a)
    worst_I = max(np.max(np.abs(eng.current_at_voltage(f*Voc, IL, I0, Rs, Rsh, a)
                                - lambertw_current(f*Voc, IL, I0, Rs, Rsh, a))/IL) for f in np.linspace(0, 1, 101))

    # Voc from both methods, and how well each satisfies the diode equation at zero current
    voc_n = eng.open_circuit_voltage(IL, I0, Rsh, a)
    residual = lambda V: np.max(np.abs(IL - I0*np.expm1(V/a) - V/Rsh)/IL)
    print(f"{cell['id']:28s} {worst_I:12.1e} {np.max(np.abs(voc_n - Voc)):15.1e} {residual(voc_n):21.1e} {residual(Voc):10.1e}")
  print("Where Voc differs, the residual shows which answer satisfies the equation: Lambert W subtracts two numbers near\n"
        "IL x Rsh, which loses precision when the fitted Rsh is very large.")

  # Convergence: Newton's error after each step, for one cell at STC at its max-power voltage
  IL, I0, Rs, Rsh, a = eng.translate_parameters(eng.fit_single_diode(CELLS[0]), np.array([1000.0]), np.array([25.0]))
  Rs = np.full_like(IL, Rs)
  Vmp = eng.max_power_point(IL, I0, Rs, Rsh, a)[0]
  exact = lambertw_current(Vmp, IL, I0, Rs, Rsh, a)[0]
  saved = eng.NEWTON_MAX_STEPS
  print(f"\nNewton's error after each step ({CELLS[0]['id']}, STC, V = Vmp = {Vmp[0]:.4f} V):")
  for k in range(1, 6):
    eng.NEWTON_MAX_STEPS = k                                       # stop Newton after k steps
    print(f"  step {k}: |I - I_exact| = {abs(eng.current_at_voltage(Vmp, IL, I0, Rs, Rsh, a)[0] - exact):.1e} A")
  eng.NEWTON_MAX_STEPS = saved
  print("Each error is roughly the square of the one before (quadratic convergence) until it reaches machine precision.")


# =====================================================================================================
# Check 3  Maximum power point  (Block 4, golden-section search)
# This section tests the voltage found by the search against the defining condition of a peak, dP/dV = 0,
# with dI/dV taken exactly from the single-diode equation, and converts the leftover slope into voltage and power errors.
# =====================================================================================================

# Role: the exact slope of the power curve. Is the search's voltage on the peak, where dP/dV = 0?
def power_slope(V, IL, I0, Rs, Rsh, a):
  I = eng.current_at_voltage(V, IL, I0, Rs, Rsh, a)
  g = I0/a*np.exp((V + I*Rs)/a) + 1/Rsh                           # slope of diode + shunt current at the junction
  return I + V*(-g/(1 + Rs*g))                                    # dP/dV = I + V dI/dV

def check_mpp():
  heading("Check 3  Maximum power point (golden-section search vs dP/dV = 0)")
  print(f"{'cell':28s} {'max |dP/dV| / IL':>17s} {'max |dV| / Vmp':>15s} {'max |dP| / Pmp':>15s}")
  for cell in CELLS:
    IL, I0, Rs, Rsh, a = grid_parameters(eng.fit_single_diode(cell))
    Vmp, Imp, Voc, _ = eng.max_power_point(IL, I0, Rs, Rsh, a)
    slope = power_slope(Vmp, IL, I0, Rs, Rsh, a)

    # Distance to the true peak: slope / curvature, and the power that distance costs (curvature x dV^2 / 2)
    dv = 1e-4*Vmp
    curvature = (power_slope(Vmp + dv, IL, I0, Rs, Rsh, a) - power_slope(Vmp - dv, IL, I0, Rs, Rsh, a))/(2*dv)
    dV = np.abs(slope/curvature)
    dP = 0.5*np.abs(curvature)*dV**2
    print(f"{cell['id']:28s} {np.max(np.abs(slope)/IL):17.1e} {np.max(dV/Vmp):15.1e} {np.max(dP/(Vmp*Imp)):15.1e}")
  print(f"After {eng.GOLDEN_STEPS} steps the search interval is {((np.sqrt(5) - 1)/2)**eng.GOLDEN_STEPS:.0e} of Voc wide, "
        "but the voltage is only found to ~1e-8:\nnear a flat peak, power at two nearby voltages differs by less than "
        "rounding error (~1e-16), so the search\ncannot tell which side is higher. The power lost to that is ~1e-16, "
        "far below anything measurable.")


# =====================================================================================================
# Check 4  Cell temperature  (Block 7, RK4 on the heat-balance ODE)
# This section tests the engine's RK4 solution of  C dT/dt = absorbed heat - U (T - T_air)
# against two independent answers: the steady-state formula, and the exact solution when sunlight rises steadily.
# =====================================================================================================

def check_thermal():
  heading("Check 4  Cell temperature (RK4 on the heat-balance ODE)")
  params = eng.fit_single_diode(CELLS[0])
  eff = eng.cell_operating_point(params, [1000.0], [25.0])["Pmp"][0]/(1000.0*CELLS[0]["area_cm2"]*1e-4)
  U = eng.MOUNTING_U["free_standing"][0]
  tau = eng.C_PANEL/U
  print(f"Heat capacity {eng.C_PANEL:.0f} J/m^2/K (assumed), U = {U} W/m^2/K  ->  thermal time constant tau = {tau/60:.1f} min")

  # (a) Sunlight on from the second hour onward: after a few hours the ODE must sit at the steady-state temperature
  poa = np.array([0.0, 800.0, 800.0, 800.0, 800.0])
  air, wind = np.full(5, 20.0), np.full(5, 1.0)
  T_ode = eng.cell_temperature_ode(poa, air, wind, eff, "free_standing", 1.0)[-1]
  T_ss = eng.cell_temperature(800.0, 20.0, 1.0, eff, "free_standing")
  print(f"\n(a) 800 W/m^2, 20 °C air, 3 h after the light settles: ODE {T_ode:.6f} °C   steady state {T_ss:.6f} °C")

  # (b) Sunlight rising steadily from 0 to 1000 W/m^2 over one hour. Exact solution for a linear rise at rate r:
  #     T(t) = T_ss(t) - r tau/U + (r tau/U) exp(-t/tau),   where T_ss(t) is the steady temperature at time t
  Q = 0.9*1000.0*(1 - eff)                                         # heat coming in at the end of the hour (W/m^2)
  r = Q/3600                                                       # how fast the heat input rises (W/m^2/s)
  exact = 20.0 + Q/U - r*tau/U + r*tau/U*np.exp(-3600/tau)
  print(f"\n(b) Temperature after a one-hour rise from 0 to 1000 W/m^2 (exact {exact:.6f} °C):")
  saved = eng.ODE_STEP_S
  prev = None
  for step in (900.0, 450.0, 225.0, 112.5, 56.25):
    eng.ODE_STEP_S = step                                          # run the engine's ODE at this RK4 step
    T = eng.cell_temperature_ode(np.array([0.0, 1000.0]), np.full(2, 20.0), np.full(2, 1.0), eff, "free_standing", 1.0)[-1]
    err = abs(T - exact)
    if step > 2*tau:
      note = "   (2.7 tau: near RK4's stability limit of ~2.8 tau, so not used in the trend)"
    else:
      note = "" if prev is None else f"   halving the step cut the error by x{prev/err:.1f}"
    print(f"    RK4 step {step:6.1f} s: error {err:.2e} °C{note}")
    prev = err if step <= 2*tau else None
  eng.ODE_STEP_S = saved
  print(f"    Below the stability limit the error falls by a factor approaching 16 per halving: fourth-order convergence.\n"
        f"    The engine uses {eng.ODE_STEP_S:.0f} s steps (0.9 tau for open-rack panels, 0.5 tau for roof-integrated ones).")

  # (c) What the steady-state formula leaves out: a day of one-minute data with clouds passing every 10 minutes
  minutes = np.arange(0, 12*60)                                    # 06:00 to 18:00
  poa_day = 1000*np.sin(np.pi*minutes/(12*60))*np.where((minutes//10) % 2 == 1, 0.3, 1.0)
  air, wind = np.full(len(minutes), 20.0), np.full(len(minutes), 1.0)
  T_ode = eng.cell_temperature_ode(poa_day, air, wind, eff, "free_standing", 1/60)
  T_steady = eng.cell_temperature(poa_day, air, wind, eff, "free_standing")
  E_ode = eng.cell_operating_point(params, poa_day, T_ode)["Pmp"].sum()/60
  E_steady = eng.cell_operating_point(params, poa_day, T_steady)["Pmp"].sum()/60
  print(f"\n(c) Synthetic day, clouds every 10 min (one cell): peak temperature ODE {T_ode.max():.1f} °C vs steady "
        f"{T_steady.max():.1f} °C;\n    day energy ODE {E_ode:.3f} Wh vs steady {E_steady:.3f} Wh "
        f"({100*(E_ode/E_steady - 1):+.2f} %)")
  print("    Thermal lag smooths the temperature; the steady-state formula overshoots in sun and undershoots in shade.")


# =====================================================================================================
# Check 5  Photocurrent ceiling  (numerical integration of the AM1.5G spectrum)
# This section integrates the standard sunlight spectrum to get total irradiance and the most current a cell
# could collect at its band gap, by the trapezoid rule on the spectrum's own wavelength grid.
# =====================================================================================================

def check_spectrum():
  heading("Check 5  Photocurrent ceiling (integration of the AM1.5G spectrum)")
  data = np.loadtxt(ROOT/"ASTMG173.csv", delimiter=",", skiprows=2)
  lam, E = data[:, 0], data[:, 2]                                  # wavelength (nm), AM1.5G power per nm (W/m^2/nm)

  # Total irradiance: the standard spectrum is normalised to about 1000 W/m^2
  print(f"Integrated AM1.5G irradiance: {trapezoid(E, lam):.2f} W/m^2")

  # Photon flux, and the current if every photon above the band gap gave one electron
  photons = E*lam*1e-9/(h*c)                                       # photons per second per m^2 per nm
  def ceiling(Eg):                                                 # most current per area at band gap Eg (mA/cm^2)
    cutoff = h*c/(Eg*eng.q)*1e9                                    # longest wavelength the cell can use (nm)
    use = lam <= cutoff
    return eng.q*trapezoid(photons[use], lam[use])/10              # A/m^2 -> mA/cm^2
  print(f"Ceiling at 1.12 eV (silicon): {ceiling(1.121):.1f} mA/cm^2;   at 1.40 eV: {ceiling(1.40):.1f} mA/cm^2")

  print(f"\n{'cell':28s} {'Isc / area (mA/cm^2)':>21s} {'share of ceiling':>17s}")
  for cell in CELLS:
    jsc = 1000*cell["isc_a"]/cell["area_cm2"]
    print(f"{cell['id']:28s} {jsc:21.1f} {100*jsc/ceiling(cell.get('eg_ev', 1.121)):16.1f}%")
  print("Area is the library's cell area, derived from Pmax and the stated efficiency (tools/build_cells.py).")


if __name__ == "__main__":
  check_fit()
  check_newton()
  check_mpp()
  check_thermal()
  check_spectrum()
