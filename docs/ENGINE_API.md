# PVDsyst — engine, models and plug-in API

PVDsyst separates the **interface** (the website), the **simulation backend**, and the **report**.
Any of them can be replaced without touching the others, as long as the data passed between them keeps the formats below.

```
 index.html + js/app.js          js/backend.js                     engine/ (Python, runs in Pyodide)
 ┌─────────────────────┐  study  ┌───────────────────────┐  call   ┌────────────────────────────────┐
 │ project wizard      │ ──────▶ │ SimulationBackend      │ ──────▶ │ pvdsyst_bridge.run()           │
 │ (location … array)  │ weather │  init / fitCell /      │         │  ├ pvdsyst_weather.parse_nsrdb  │
 │                     │ ◀────── │  runStudy              │ ◀────── │  ├ pvdsyst_engine.run_study     │
 │ results + PDF view  │ results │                        │ results │  └ pvdsyst_report.make_report   │
 └─────────────────────┘ + PDF   └───────────────────────┘ + PDF   └────────────────────────────────┘
```

## 1. Backend interface (`js/backend.js`)

| Method | Returns | Notes |
|---|---|---|
| `name` | string | shown in the status bar |
| `init(onStatus)` | Promise | resolve when ready; call `onStatus(text)` while loading |
| `fitCell(cell)` | `{params, stc, curves}` | optional; preview on the Cell screen |
| `runStudy(study, weatherText, sourceLabel)` | `{results, pdf}` | `results` as in §3, `pdf` a `Uint8Array` |

To use another simulator (PVsyst, SAM, pvlib on a server, …), write an object with these methods and register it in
`PVDBackends.registry` / set `PVDBackends.active`. `RemoteBackendExample` in `js/backend.js` shows the pattern for a
program reached over HTTP. The PDF can come from that program, or the program can return only `results` and the
backend can pass them to `engine/pvdsyst_report.py`.

## 2. Inputs

**`study`** (built from the project file):

```json
{
  "name": "Providence rooftop",
  "location": {"name": "Providence, RI", "latitude": 41.824, "longitude": -71.4128},
  "timing":   {"mode": "period" | "typical_day" | "instant",
               "period_start": "01-01", "period_end": "12-31",
               "typical_month": 6,
               "instant_date": "06-21", "instant_hour": 12},
  "cell":     {"manufacturer", "model", "technology", "area_cm2",
               "pmax_w", "vmp_v", "imp_a", "voc_v", "isc_a",
               "alpha_isc_pct", "beta_voc_pct", "gamma_pmax_pct", "eg_ev", "degdt"},
  "array":    {"cells_series", "strings_parallel", "tilt", "azimuth", "albedo",
               "mounting": "free_standing" | "semi_integrated" | "integrated",
               "sky_model": "perez" | "haydavies" | "isotropic", "iam_b0",
               "soiling_pct", "mismatch_pct", "wiring_pct", "inverter_eff_pct"}
}
```

**`weatherText`**: an NSRDB PSM v4 file in SAM CSV format (two metadata lines, a header line, hourly rows with
`Year, Month, Day, Hour, Minute, GHI, DNI, DHI, Temperature, Wind Speed`). Times are local standard time.
`engine/pvdsyst_weather.py` turns it into the weather dictionary the engine uses; TMY files are relabelled to one
calendar year (2023).

## 3. Results dictionary

| Key | Contents |
|---|---|
| `summary` | energies (`energy_ac_kwh`, `energy_dc_kwh`, `avg_daily_ac_kwh`, `typical_day_kwh`), `specific_yield_kwh_per_kwp`, `performance_ratio`, `capacity_factor_pct`, `peak_power_ac_w`, `peak_power_time`, `peak_efficiency_pct`, `mean_efficiency_pct`, `insolation_poa_kwh_m2`, `insolation_ghi_kwh_m2`, `max_cell_temp_c`, array STC values (`p_stc_w`, `voc_array_stc_v`, …), `mode`, `hours`, `days` |
| `location` | coordinates, elevation, UTC offset, weather source |
| `cell_model` | fitted `params` (IL, I0, Rs, Rsh, a, n, …) and `check` (datasheet vs model at STC, predicted γ Pmax) |
| `timeseries` | hourly lists: `time`, `ghi`, `dni`, `dhi`, `poa`, `g_eff`, `sun_zenith`, `sun_azimuth`, `aoi`, `t_air`, `t_cell`, `wind_speed`, `p_dc`, `p_ac`, `efficiency` |
| `daily`, `monthly` | energy and irradiation per day / month |
| `typical_day` | 24-hour average profiles (typical-day mode only) |
| `losses` | ordered energy chain from horizontal irradiation to AC output |
| `iv_curves` | array I–V curves at STC, NMOT-like, 200 W/m², and the study's peak hour |
| `instant` | single-hour details (instant mode only) |
| `warnings` | list of strings |

Non-finite numbers are sent as `null`.

## 4. Models in the PVDsyst engine

| Step | Model | Reference |
|---|---|---|
| Sun position | NOAA solar position algorithm with refraction | Meeus, *Astronomical Algorithms*; NOAA solar calculator |
| Extraterrestrial irradiance | Spencer (1971) | |
| Air mass | Kasten & Young (1989) | |
| Transposition | Perez 1990 (default), Hay–Davies, isotropic | Perez et al., *Solar Energy* 44 (1990) |
| Ground reflection | isotropic, albedo × GHI × (1 − cos β)/2 | |
| Angle losses | ASHRAE IAM, b0 = 0.05 by default; diffuse at Brandemuehl–Beckman effective angles | Duffie & Beckman |
| Soiling | constant fraction | |
| Cell temperature | Heat-balance ODE C dT/dt = α G (1 − η) − (U_c + U_v v)(T − T_a), α = 0.9, solved with RK4 (5-minute steps, weather interpolated between hours, one-day lead-in); its steady state is the PVsyst/Faiman formula. C = 9.5 kJ/m²K is an assumed typical value | PVsyst documentation (U values) |
| Cell I–V | De Soto 5-parameter single diode, fitted to Isc, Voc, Impp, Vmpp, α Isc, β Voc | De Soto, Klein & Beckman, *Solar Energy* 80 (2006) |
| Operating point | Newton's method for I(V) and Voc (checked against the exact Lambert-W solution); golden-section MPP search | Jain & Kapoor (2004) for the Lambert-W check |
| Array | identical cells, N_s in series × N_p in parallel; mismatch and wiring as fractions | |
| Inverter | constant efficiency, no clipping | |

The spectrum is assumed to keep the AM1.5G shape every hour (as in PVsyst's default for crystalline silicon).
Energies use the cells' active area only (no module frame or inactive area).

**Validation (sandbox tests against pvlib 0.16):** MPP power matches `pvlib.pvsystem.singlediode` to ~1e-11 relative
for all library cells over 50–1100 W/m² and 10–65 °C; fitted parameters satisfy pvlib's De Soto system of equations to
~1e-14; annual POA (Perez) matches `pvlib.irradiance.get_total_irradiance` to 0.01 kWh/m²; sun position matches NREL SPA
to ~0.02°.

## 5. Cell library (`data/cells.json`)

One power bin per published datasheet; area = Pmax / (η × 1000 W/m²). Built by `build/build_cells.py`, which checks
Vmpp × Impp ≈ Pmax. Two datasheets (Tongwei TNC-M10, Runda M6) cannot be reproduced *exactly* by a physical
single-diode model; the report states the size of the gap (≤ 0.33 % in Pmax).
