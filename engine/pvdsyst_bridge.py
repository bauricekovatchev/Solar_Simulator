# PVDsyst - Bridge between the web app and the Python engine
# The JavaScript side only calls these two functions (through js/pyodide_worker.js).
# To swap in another simulator, keep these signatures and return the same JSON (see docs/ENGINE_API.md).

import json, math
import pvdsyst_engine as engine
import pvdsyst_weather as weather_io
import pvdsyst_report as report


def _clean(x):
  # JSON cannot hold NaN/inf: replace them with null
  if isinstance(x, float):
    return x if math.isfinite(x) else None
  if isinstance(x, dict):
    return {k: _clean(v) for k, v in x.items()}
  if isinstance(x, (list, tuple)):
    return [_clean(v) for v in x]
  if hasattr(x, "item"):          # numpy scalar
    return _clean(x.item())
  return x


def fit_preview(cell_json):
  # Datasheet fit + STC I-V curve of one cell, for the cell-selection screen
  cell = json.loads(cell_json)
  params = engine.fit_single_diode(cell)
  V, I = engine.iv_curve(params, 1000.0, 25.0, points=80)
  V45, I45 = engine.iv_curve(params, 1000.0, 50.0, points=80)
  V200, I200 = engine.iv_curve(params, 200.0, 25.0, points=80)
  stc = engine.cell_operating_point(params, [1000.0], [25.0])
  return json.dumps(_clean({"params": params,
                            "stc": {k: float(v[0]) for k, v in stc.items()},
                            "curves": [{"label": "STC", "V": V.tolist(), "I": I.tolist()},
                                       {"label": "1000 W/m², 50 °C", "V": V45.tolist(), "I": I45.tolist()},
                                       {"label": "200 W/m², 25 °C", "V": V200.tolist(), "I": I200.tolist()}]}))


def run(study_json, weather_text, source_label):
  # Full study: parse weather, simulate, write the PDF. Returns (results JSON text, PDF bytes)
  study = json.loads(study_json)
  weather = weather_io.parse_nsrdb_csv(weather_text, source=source_label or "NSRDB PSM v4")
  results = engine.run_study(study, weather)
  pdf = report.make_report(study, results)
  return json.dumps(_clean(results)), pdf
