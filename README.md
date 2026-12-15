# PVDsyst

Photovoltaic system simulation from **cell datasheets** and **NSRDB weather**, in the browser.
PHYS 1640 final project (Brown University), Baurice Kovatchev & Ethan Lynn. Named for Providence (PVD).

**Live app:** https://bauricekovatchev.github.io/Solar_Simulator/

## What it does
1. **Location**: click a US map or type coordinates.
2. **Weather data**: NSRDB PSM v4 typical meteorological year, a historical year (1998–2023), or an uploaded NSRDB CSV.
3. **Study time**: a single instant, a typical day of a month, or a date range.
4. **Cell**: pick one of eight real cell datasheets or enter your own; the De Soto single-diode model is fitted to it.
5. **Arrangement**: cells in series × strings in parallel, tilt, azimuth, mounting, losses.
6. **Run**: hourly simulation and a multi-page PDF report (energy, yield, performance ratio, I–V curves, loss diagram).

The Python engine (`engine/`) runs inside the browser with [Pyodide](https://pyodide.org). The interface talks to it
through a small backend interface (`js/backend.js`), so another simulator can be swapped in.
See [docs/ENGINE_API.md](docs/ENGINE_API.md) for the models, data formats and plug-in API.

## Layout
| Path | Contents |
|---|---|
| `index.html`, `css/`, `js/` | the web app |
| `engine/` | Python: weather parser, simulation engine, PDF report, JS bridge |
| `data/cells.json` | cell datasheet library (built by `tools/build_cells.py`) |
| `docs/ENGINE_API.md` | models, validation, backend/results formats |
| `tools/` | scripts that build the cell library and the US map data |
| `Old/` | the earlier PV Cell Builder (layer-by-layer device physics) and notebooks |

## Running locally
Any static web server works, for example `python -m http.server` in this folder, then open http://localhost:8000.
(Opening `index.html` directly from disk does not work, because the browser blocks the Python worker.)
