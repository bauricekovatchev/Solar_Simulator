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
| `relay/` | Cloudflare Worker that fetches NSRDB data for the site (browsers can't read the API directly) |
| `Old/` | the earlier PV Cell Builder (layer-by-layer device physics) and notebooks |

## Running locally
Any static web server works, for example `python -m http.server` in this folder, then open http://localhost:8000.
(Opening `index.html` directly from disk does not work, because the browser blocks the Python worker.)

## Weather relay (one-time setup)
Browsers block web pages from reading the NSRDB API directly (no CORS header), so the site asks a small relay instead.
1. Create a free Cloudflare account, then **Workers & Pages → Create → Create Worker**, name it `pvdsyst-nsrdb`, deploy.
2. **Edit code**, replace everything with `relay/nsrdb_relay_worker.js`, deploy.
3. **Settings → Variables and Secrets**: add secrets `NSRDB_API_KEY` and `NSRDB_EMAIL` (free key: https://developer.nlr.gov/signup/).
4. Test: `https://pvdsyst-nsrdb.<your-subdomain>.workers.dev/?dataset=tmy&lat=41.82&lon=-71.41` should download a CSV.
5. Put that URL in `relay_url` in `js/storage.js` (or in the site under Tools ▸ Settings). Current relay: https://dawn-fog-ae82.bb-kovatchev.workers.dev

Without a relay, studies still run from an NSRDB CSV uploaded in step 2.
