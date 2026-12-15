// PVDsyst - Pyodide worker
// Runs the Python engine (engine/*.py) in a background thread with Pyodide (CPython compiled to WebAssembly),
// so the page never freezes. Messages in:  {type:"init", pyodideBase, engineBase}
//                                          {type:"call", id, fn:"fit_preview"|"run", args:[...]}
// Messages out: {type:"status", text} | {type:"ready"} | {type:"fatal", text} | {type:"result", id, ok, value|error}

let pyodide = null;
const ENGINE_FILES = ["pvdsyst_engine.py", "pvdsyst_weather.py", "pvdsyst_report.py", "pvdsyst_bridge.py"];

async function init(pyodideBase, engineBase) {
  importScripts(pyodideBase + "pyodide.js");
  postMessage({ type: "status", text: "loading Python runtime" });
  pyodide = await loadPyodide({ indexURL: pyodideBase });
  postMessage({ type: "status", text: "loading numpy, scipy, matplotlib" });
  await pyodide.loadPackage(["numpy", "scipy", "matplotlib"]);
  postMessage({ type: "status", text: "loading PVDsyst engine" });
  pyodide.FS.mkdirTree("/pvdsyst");
  for (const f of ENGINE_FILES) {
    const resp = await fetch(engineBase + f + "?v=" + Date.now());
    if (!resp.ok) throw new Error(`could not load engine/${f} (HTTP ${resp.status})`);
    pyodide.FS.writeFile("/pvdsyst/" + f, await resp.text());
  }
  pyodide.runPython(`
import os, sys
os.environ["MPLBACKEND"] = "Agg"
sys.path.insert(0, "/pvdsyst")
import pvdsyst_bridge
`);
  postMessage({ type: "ready" });
}

self.onmessage = async (e) => {
  const m = e.data;
  if (m.type === "init") {
    try { await init(m.pyodideBase, m.engineBase); }
    catch (err) { postMessage({ type: "fatal", text: String(err && err.message || err) }); }
    return;
  }
  if (m.type === "call") {
    try {
      const fn = pyodide.globals.get("pvdsyst_bridge")[m.fn];
      const out = fn(...m.args);
      let value;
      if (m.fn === "run") {
        const [json, pdf] = out.toJs();
        out.destroy();
        value = { json, pdf };
        postMessage({ type: "result", id: m.id, ok: true, value }, [pdf.buffer]);
        return;
      }
      value = out;
      postMessage({ type: "result", id: m.id, ok: true, value });
    } catch (err) {
      // Keep the Python traceback's last lines: they say what went wrong
      const text = String(err && err.message || err).trim().split("\n").slice(-4).join("\n");
      postMessage({ type: "result", id: m.id, ok: false, error: text });
    }
  }
};
