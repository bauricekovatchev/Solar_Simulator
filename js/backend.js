// PVDsyst - Simulation backends
//
// The app never calls the physics directly. It talks to a "backend" object with this interface:
//
//   backend.name                       short text shown in the status bar
//   backend.init(onStatus)             start up; call onStatus(text) while loading; resolve when ready
//   backend.fitCell(cell)              -> {params, stc, curves}      (optional preview on the Cell screen)
//   backend.runStudy(study, weatherText, sourceLabel)
//                                      -> {results, pdf}   results = dict documented in docs/ENGINE_API.md,
//                                                          pdf = Uint8Array of the report
//
// To plug in another simulation program, write an object with the same methods (for example one that
// POSTs the study to a server running PVsyst/SAM/pvlib and returns its numbers in the results format) and
// register it below. The report can be produced by that program or by engine/pvdsyst_report.py.

const PVDBackends = (() => {

  // Default: the PVDsyst Python engine, running in the browser with Pyodide (inside a Web Worker)
  class PyodideBackend {
    constructor() {
      this.name = "PVDsyst engine (Python/Pyodide)";
      this.worker = null; this.pending = new Map(); this.nextId = 1; this.ready = false;
    }
    init(onStatus) {
      if (this.readyPromise) return this.readyPromise;
      const params = new URLSearchParams(location.search);
      const pyodideBase = new URL(params.get("pyodide") || "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/", location.href).href;
      const engineBase = new URL("engine/", location.href).href;
      this.worker = new Worker("js/pyodide_worker.js");
      this.readyPromise = new Promise((resolve, reject) => {
        this.worker.onmessage = (e) => {
          const m = e.data;
          if (m.type === "status") onStatus && onStatus(m.text);
          else if (m.type === "ready") { this.ready = true; resolve(); }
          else if (m.type === "fatal") reject(new Error(m.text));
          else if (m.type === "result") {
            const p = this.pending.get(m.id); this.pending.delete(m.id);
            if (p) m.ok ? p.resolve(m.value) : p.reject(new Error(m.error));
          }
        };
        this.worker.onerror = (e) => reject(new Error(e.message || "worker error"));
      });
      this.worker.postMessage({ type: "init", pyodideBase, engineBase });
      return this.readyPromise;
    }
    call(fn, args) {
      const id = this.nextId++;
      return new Promise((resolve, reject) => {
        this.pending.set(id, { resolve, reject });
        this.worker.postMessage({ type: "call", id, fn, args });
      });
    }
    async fitCell(cell) {
      await this.readyPromise;
      return JSON.parse(await this.call("fit_preview", [JSON.stringify(cell)]));
    }
    async runStudy(study, weatherText, sourceLabel) {
      await this.readyPromise;
      const out = await this.call("run", [JSON.stringify(study), weatherText, sourceLabel]);
      return { results: JSON.parse(out.json), pdf: out.pdf };
    }
  }

  // Template for an external simulator reached over HTTP (not active; shown as the plug-in pattern)
  class RemoteBackendExample {
    constructor(url) { this.name = "Remote simulator at " + url; this.url = url; this.ready = false; }
    async init(onStatus) { onStatus && onStatus("contacting server"); this.ready = true; }
    async fitCell(cell) { return null; }
    async runStudy(study, weatherText, sourceLabel) {
      const resp = await fetch(this.url, { method: "POST", headers: { "Content-Type": "application/json" },
                                          body: JSON.stringify({ study, weather_csv: weatherText, source: sourceLabel }) });
      const body = await resp.json();                          // expected: {results: {...}, pdf_base64: "..."}
      const pdf = Uint8Array.from(atob(body.pdf_base64), c => c.charCodeAt(0));
      return { results: body.results, pdf };
    }
  }

  const registry = { pyodide: new PyodideBackend() };
  return { registry, active: registry.pyodide, RemoteBackendExample };
})();
