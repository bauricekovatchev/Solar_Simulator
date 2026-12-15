// PVDsyst - Application
// Welcome screen (recent projects), project navigator with six steps, and the run/report flow.

const App = (() => {

  // ---------------------------------------------------------------------------------------------
  // State
  // ---------------------------------------------------------------------------------------------
  let CELLS = [];                 // built-in cell library (data/cells.json)
  let project = null;             // project currently open
  let step = 0;
  let lastResult = null;          // {results, pdfUrl, pdfBytes} for the open project
  let mapCtl = null;
  let running = false;
  const backend = PVDBackends.active;

  const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const TECH_COLORS = { "IBC": "#2b2b2b", "TOPCon": "#1d3557", "PERC": "#3a6ea5", "Multi": "#5f8fb4", "HJT": "#167a7a" };

  const STEPS = [
    { key: "location", label: "Location", render: renderLocation, check: checkLocation },
    { key: "weather", label: "Weather Data", render: renderWeather, check: checkWeather },
    { key: "timing", label: "Study Time", render: renderTiming, check: checkTiming },
    { key: "cell", label: "Cell", render: renderCell, check: checkCell },
    { key: "array", label: "Arrangement", render: renderArray, check: checkArray },
    { key: "run", label: "Run & Report", render: renderRun, check: checkRun },
  ];

  // ---------------------------------------------------------------------------------------------
  // Small helpers
  // ---------------------------------------------------------------------------------------------
  const $ = (sel, root = document) => root.querySelector(sel);
  const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
  const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const num = (x, d = 2) => (x === null || x === undefined || !isFinite(x)) ? "–" : Number(x).toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d });
  const uid = () => "p" + Date.now().toString(36) + Math.random().toString(36).slice(2, 7);
  const deepCopy = o => JSON.parse(JSON.stringify(o));
  function status(msg) { $("#sb-message").textContent = msg; }
  function techColor(t) { for (const k in TECH_COLORS) if ((t || "").includes(k)) return TECH_COLORS[k]; return "#777"; }
  function dataYear(p) { return p.weather.dataset === "year" ? p.weather.year : 2023; }
  function inputsHash(p) { return JSON.stringify([p.location, p.weather, p.timing, p.cell, p.array]); }

  let cellCounter = 0;
  function nbCell(inner, out = false) {
    cellCounter++;
    return `<div class="cell"><div class="in-label${out ? " out" : ""}">${out ? `Out[${cellCounter}]=` : `In[${cellCounter}]:=`}</div><div class="cell-body">${inner}</div></div>`;
  }

  // ---------------------------------------------------------------------------------------------
  // Project model
  // ---------------------------------------------------------------------------------------------
  function newProject(overrides = {}) {
    const p = {
      format: "pvdsyst-project/1", id: uid(), name: nextUntitled(),
      created: new Date().toISOString(), modified: new Date().toISOString(),
      location: { name: "Providence, RI", latitude: 41.8240, longitude: -71.4128 },
      weather: { dataset: "tmy", year: 2022, uploadName: null },
      timing: { mode: "period", period_start: "01-01", period_end: "12-31", typical_month: 6, instant_date: "06-21", instant_hour: 12 },
      cellId: CELLS[0] ? CELLS[0].id : "custom",
      cell: CELLS[0] ? deepCopy(CELLS[0]) : null,
      array: { cells_series: 60, strings_parallel: 1, tilt: 30, azimuth: 180, albedo: 0.2, mounting: "free_standing",
               sky_model: "perez", iam_b0: 0.05, soiling_pct: 2, mismatch_pct: 1, wiring_pct: 1.5, inverter_eff_pct: 96 },
      lastRun: null, step: 0,
    };
    return Object.assign(p, overrides);
  }

  function nextUntitled() {
    const used = new Set(PVDStore.projects.list().map(p => p.name));
    let k = 1; while (used.has("Untitled-" + k)) k++;
    return "Untitled-" + k;
  }

  function examples() {
    const byId = id => deepCopy(CELLS.find(c => c.id === id) || CELLS[0]);
    return [
      { title: "Providence rooftop, full year", note: "Maxeon Gen III, 96 cells, TMY",
        make: () => newProject({ name: "Example - Providence rooftop", cellId: "maxeon-gen3-363", cell: byId("maxeon-gen3-363"),
          array: Object.assign(newProject().array, { cells_series: 96, tilt: 25, azimuth: 195, mounting: "semi_integrated" }) }) },
      { title: "Phoenix field, typical July day", note: "Tongwei TOPCon, 2 x 72 cells",
        make: () => newProject({ name: "Example - Phoenix July day", location: { name: "Phoenix, AZ", latitude: 33.448, longitude: -112.074 },
          cellId: "tongwei-tnc-m10-252", cell: byId("tongwei-tnc-m10-252"),
          timing: Object.assign(newProject().timing, { mode: "typical_day", typical_month: 7 }),
          array: Object.assign(newProject().array, { cells_series: 72, strings_parallel: 2, tilt: 25 }) }) },
      { title: "Seattle, winter solstice noon", note: "Multicrystalline cells, single instant",
        make: () => newProject({ name: "Example - Seattle solstice noon", location: { name: "Seattle, WA", latitude: 47.606, longitude: -122.332 },
          cellId: "enewe-p156-4bb-180", cell: byId("enewe-p156-4bb-180"),
          timing: Object.assign(newProject().timing, { mode: "instant", instant_date: "12-21", instant_hour: 12 }),
          array: Object.assign(newProject().array, { cells_series: 60, tilt: 45 }) }) },
    ];
  }

  function save() { if (project) { PVDStore.projects.save(project); updateChrome(); } }

  // ---------------------------------------------------------------------------------------------
  // Checks (traffic lights): returns [state, message]   state: "green" | "amber" | "red" | "grey"
  // ---------------------------------------------------------------------------------------------
  function checkLocation(p) {
    const { latitude: la, longitude: lo } = p.location;
    if (!isFinite(la) || !isFinite(lo) || Math.abs(la) > 90 || Math.abs(lo) > 180) return ["red", "Coordinates are not valid."];
    if (lo > -20 || la < -60 || la > 60) return ["amber", "Outside NSRDB coverage (the Americas); use an uploaded file."];
    return ["green", ""];
  }
  function checkWeather(p) {
    if (p.weather.dataset === "upload" && !p.weather.uploadName) return ["red", "Upload an NSRDB CSV file."];
    return ["green", ""];
  }
  function checkTiming(p) {
    const t = p.timing, ok = s => /^\d\d-\d\d$/.test(s || "");
    if (t.mode === "instant" && !ok(t.instant_date)) return ["red", "Pick a date."];
    if (t.mode === "period" && (!ok(t.period_start) || !ok(t.period_end) || t.period_end < t.period_start)) return ["red", "End date must be after the start date."];
    return ["green", ""];
  }
  function checkCell(p) {
    const c = p.cell;
    if (!c) return ["red", "Choose a cell."];
    const keys = ["pmax_w", "vmp_v", "imp_a", "voc_v", "isc_a", "area_cm2", "alpha_isc_pct", "beta_voc_pct"];
    if (keys.some(k => !isFinite(c[k]))) return ["red", "Datasheet values missing."];
    if (c.vmp_v >= c.voc_v || c.imp_a >= c.isc_a || c.isc_a <= 0 || c.voc_v <= 0) return ["red", "Need Vmpp < Voc and Impp < Isc."];
    if (c.beta_voc_pct >= 0) return ["amber", "Voc temperature coefficient should be negative."];
    return ["green", ""];
  }
  function checkArray(p) {
    const a = p.array;
    if (!(a.cells_series >= 1 && a.strings_parallel >= 1)) return ["red", "Need at least one cell."];
    if (!(a.tilt >= 0 && a.tilt <= 90)) return ["red", "Tilt must be 0-90°."];
    return ["green", ""];
  }
  function checkRun(p) {
    if (!p.lastRun) return ["grey", "Not run yet."];
    if (p.lastRun.hash !== inputsHash(p)) return ["amber", "Inputs changed since the last run."];
    return ["green", "Report up to date."];
  }

  // ---------------------------------------------------------------------------------------------
  // Chrome: title bar, toolbar state, navigator
  // ---------------------------------------------------------------------------------------------
  function updateChrome() {
    $("#title-text").textContent = project ? `PVDsyst 1.0 — ${project.name}` : "PVDsyst 1.0";
    $("#tool-project").textContent = project ? `${project.id}.pvd` : "";
    $$(".needs-project").forEach(e => { e.classList.toggle("disabled", !project); if (e.tagName === "BUTTON") e.disabled = !project; });
    if (!project) return;
    $("#nav-steps").innerHTML = STEPS.map((s, i) => {
      const [state, msg] = s.check(project);
      return `<div class="nav-step${i === step ? " active" : ""}" data-step="${i}" title="${esc(msg)}">
        <span class="num">${i + 1}</span><span class="lbl">${s.label}</span><i class="light light-${state}"></i></div>`;
    }).join("");
    $$(".nav-step").forEach(e => e.onclick = () => goto(+e.dataset.step));
    const p = project, a = p.array, t = p.timing;
    const when = t.mode === "instant" ? `${t.instant_date} ${String(t.instant_hour).padStart(2, "0")}:00`
      : t.mode === "typical_day" ? `typical ${MONTHS[t.typical_month - 1].slice(0, 3)} day` : `${t.period_start} → ${t.period_end}`;
    $("#nav-summary").innerHTML = `<b class="pname" title="click to rename">${esc(p.name)}</b><br>
      <span class="k">site</span> ${esc(p.location.name || "custom")}<br>
      <span class="k">lat/lon</span> ${(+p.location.latitude).toFixed(3)}, ${(+p.location.longitude).toFixed(3)}<br>
      <span class="k">data</span> ${p.weather.dataset === "year" ? "NSRDB " + p.weather.year : p.weather.dataset === "upload" ? "uploaded file" : "NSRDB TMY"}<br>
      <span class="k">study</span> ${when}<br>
      <span class="k">cell</span> ${esc(p.cell ? p.cell.model : "–")}<br>
      <span class="k">array</span> ${a.cells_series}s × ${a.strings_parallel}p, ${a.tilt}°/${a.azimuth}°`;
    $("#nav-summary .pname").onclick = () => command("rename");
  }

  function showScreen(which) {
    $("#screen-welcome").classList.toggle("hidden", which !== "welcome");
    $("#screen-project").classList.toggle("hidden", which !== "project");
  }

  function goto(i) {
    if (!project) return;
    step = Math.max(0, Math.min(STEPS.length - 1, i));
    project.step = step; save();
    cellCounter = 0;
    const nb = $("#notebook");
    nb.innerHTML = "";
    STEPS[step].render(nb);
    const footer = document.createElement("div");
    footer.className = "nb-footer";
    footer.innerHTML = `<button class="btn" ${step === 0 ? "disabled" : ""} id="nb-back">« Back</button>
      <span class="hint">Step ${step + 1} of ${STEPS.length} · changes are saved automatically in this browser</span>
      ${step < STEPS.length - 1 ? `<button class="btn btn-gold" id="nb-next">Next »</button>` : `<span></span>`}`;
    nb.appendChild(footer);
    $("#nb-back").onclick = () => goto(step - 1);
    if ($("#nb-next")) $("#nb-next").onclick = () => goto(step + 1);
    $("#notebook-wrap").scrollTop = 0;
    updateChrome();
  }

  async function openProject(p) {
    project = p;
    lastResult = null;
    showScreen("project");
    step = p.step || 0;
    goto(step);
    status(`Opened "${p.name}"`);
    // Restore the last report of this project, if stored
    const stored = await PVDStore.blobs.get("result:" + p.id);
    if (stored && project === p) {
      lastResult = { results: stored.results, pdfBytes: stored.pdf, pdfUrl: URL.createObjectURL(new Blob([stored.pdf], { type: "application/pdf" })) };
      if (step === 5) goto(5);
    }
  }

  function closeProject() {
    project = null; lastResult = null;
    renderWelcome(); showScreen("welcome"); updateChrome(); status("Ready");
  }

  // ---------------------------------------------------------------------------------------------
  // Welcome screen
  // ---------------------------------------------------------------------------------------------
  const SUN_SVG = `<svg class="sun" viewBox="0 0 80 80"><g stroke="#e8a317" stroke-width="4" stroke-linecap="round">
    ${[...Array(12)].map((_, k) => { const a = k * Math.PI / 6; return `<line x1="${40 + 26 * Math.cos(a)}" y1="${40 + 26 * Math.sin(a)}" x2="${40 + 37 * Math.cos(a)}" y2="${40 + 37 * Math.sin(a)}"/>`; }).join("")}
    </g><circle cx="40" cy="40" r="19" fill="#e8a317"/><circle cx="40" cy="40" r="19" fill="none" stroke="#5e120f" stroke-width="2"/></svg>`;
  const TIPS = [
    "<b>Shift+Enter</b> runs the study from any step, like evaluating a cell in Mathematica.",
    "Projects are kept in this browser. Use <b>File ▸ Save Project File</b> to keep a copy or send it to someone.",
    "Weather downloads are cached, so a second run at the same site starts instantly.",
    "The report's <b>γ Pmax</b> row is a model prediction, not a fit: compare it with the datasheet value.",
    "Providence gets roughly 1,300–1,400 kWh/m² of sunlight a year on a south-facing 30° roof.",
  ];

  function renderWelcome() {
    const list = PVDStore.projects.list();
    const rows = list.map(p => `<tr data-id="${p.id}"><td>${esc(p.name)}</td><td>${esc(p.location.name || (+p.location.latitude).toFixed(2) + ", " + (+p.location.longitude).toFixed(2))}</td>
      <td>${esc(p.cell ? p.cell.model : "")}</td><td class="num">${(p.modified || "").slice(0, 16).replace("T", " ")}</td>
      <td>${p.lastRun ? '<i class="light light-green"></i>run' : '<i class="light light-grey"></i>–'}</td></tr>`).join("");
    $("#screen-welcome").innerHTML = `
      <div class="welcome">
        <div class="welcome-banner">${SUN_SVG}<h1>PVD<b>syst</b></h1>
          <div class="tag">Photovoltaic simulation from cell datasheets &amp; NSRDB weather · made in Providence</div>
          <div class="ver">version 1.0 · PHYS 1640 · Brown University</div><div class="stripe"></div></div>
        <div class="welcome-body">
          <div class="welcome-actions">
            <div class="welcome-action" data-cmd="new"><span class="wa-ico wa-new"></span><span><b>New Project</b><small>location → weather → time → cell → array</small></span></div>
            <div class="welcome-action" data-cmd="open-file"><span class="wa-ico wa-open"></span><span><b>Open Project File…</b><small>a .pvd file saved earlier</small></span></div>
            ${examples().map((ex, i) => `<div class="welcome-action" data-example="${i}"><span class="wa-ico wa-example"></span><span><b>${esc(ex.title)}</b><small>example · ${esc(ex.note)}</small></span></div>`).join("")}
          </div>
          <div class="welcome-recent">
            <h3>Recent projects</h3>
            ${list.length ? `<table class="list" id="recent"><thead><tr><th>Name</th><th>Location</th><th>Cell</th><th>Modified</th><th>Report</th></tr></thead><tbody>${rows}</tbody></table>
              <div style="margin-top:8px;display:flex;gap:6px"><button class="btn" id="rp-open" disabled>Open</button><button class="btn" id="rp-del" disabled>Delete…</button>
              <span class="hint" style="align-self:center">double-click a row to open</span></div>`
              : `<div class="empty-note">No projects yet. Start a <b>New Project</b> or open one of the examples.</div>`}
          </div>
        </div>
        <div class="welcome-res">
          <a href="https://github.com/bauricekovatchev/Solar_Simulator/blob/main/docs/ENGINE_API.md" target="_blank" rel="noopener">Engine &amp; model documentation<small>equations, data flow, plug-in API</small></a>
          <a href="https://nsrdb.nlr.gov/data-viewer" target="_blank" rel="noopener">NSRDB Data Viewer<small>download weather files by hand</small></a>
          <a href="https://github.com/bauricekovatchev/Solar_Simulator" target="_blank" rel="noopener">Source on GitHub<small>bauricekovatchev/Solar_Simulator</small></a>
          <a href="Old/" target="_blank">PV Cell Builder (old version)<small>layer-by-layer device physics</small></a>
        </div>
        <div class="tip">Tip: ${TIPS[Math.floor(Math.random() * TIPS.length)]}</div>
      </div>`;
    $$(".welcome-action[data-cmd]").forEach(e => e.onclick = () => command(e.dataset.cmd));
    $$(".welcome-action[data-example]").forEach(e => e.onclick = () => {
      const p = examples()[+e.dataset.example].make(); PVDStore.projects.save(p); openProject(p);
    });
    let selected = null;
    $$("#recent tbody tr").forEach(tr => {
      tr.onclick = () => { $$("#recent tr").forEach(r => r.classList.remove("sel")); tr.classList.add("sel"); selected = tr.dataset.id; $("#rp-open").disabled = $("#rp-del").disabled = false; };
      tr.ondblclick = () => openProject(PVDStore.projects.get(tr.dataset.id));
    });
    if ($("#rp-open")) {
      $("#rp-open").onclick = () => selected && openProject(PVDStore.projects.get(selected));
      $("#rp-del").onclick = async () => {
        if (!selected) return;
        const p = PVDStore.projects.get(selected);
        if (await dialog("Delete project", `Delete <b>${esc(p.name)}</b> from this browser? This cannot be undone.`, ["Delete", "Cancel"]) === "Delete") {
          PVDStore.projects.remove(selected); renderWelcome();
        }
      };
    }
  }

  // ---------------------------------------------------------------------------------------------
  // Step 1: Location
  // ---------------------------------------------------------------------------------------------
  function renderLocation(nb) {
    const L = project.location;
    nb.insertAdjacentHTML("beforeend", `
      <div class="nb-title">Location</div>
      <div class="nb-subtitle">Where is the array? Click the map, pick a city, or type coordinates.</div>
      ${nbCell(`<div class="map-row">
        <div class="map-box" id="map"></div>
        <div>
          <fieldset><legend>Site</legend>
            <label class="row"><span>Name</span></label><input type="text" id="loc-name" style="width:100%" value="${esc(L.name)}">
            <label class="row" style="margin-top:8px"><span style="min-width:70px">Latitude</span><input type="number" id="loc-lat" step="0.0001" style="width:110px" value="${L.latitude}"><span class="unit">° N</span></label>
            <label class="row"><span style="min-width:70px">Longitude</span><input type="number" id="loc-lon" step="0.0001" style="width:110px" value="${L.longitude}"><span class="unit">° E</span></label>
            <div class="hint">West longitudes are negative (Providence is −71.41).</div>
          </fieldset>
          <fieldset><legend>Quick pick</legend>
            <select id="loc-city" style="width:100%"><option value="">— city —</option>${PVDMap.CITIES.map((c, i) => `<option value="${i}">${c[0]}</option>`).join("")}</select>
          </fieldset>
          <div class="readout" id="loc-readout"></div>
        </div></div>`)}
      <div class="nb-text">Weather comes from NREL's National Solar Radiation Database (NSRDB), which covers the Americas on a ~4 km grid.
      Alaska, Hawaii and other places off the map can be entered as coordinates.</div>`);
    const lat = $("#loc-lat"), lon = $("#loc-lon"), name = $("#loc-name");
    function apply(la, lo, nm) {
      project.location.latitude = Math.round(la * 10000) / 10000;
      project.location.longitude = Math.round(lo * 10000) / 10000;
      if (nm !== undefined) project.location.name = nm;
      lat.value = project.location.latitude; lon.value = project.location.longitude; name.value = project.location.name;
      const shown = mapCtl.setMarker(project.location.latitude, project.location.longitude, project.location.name);
      const [st, msg] = checkLocation(project);
      $("#loc-readout").innerHTML = `<b>LAT</b> ${project.location.latitude.toFixed(4)}°<br><b>LON</b> ${project.location.longitude.toFixed(4)}°<br>` +
        (shown ? "" : "<b>off the lower-48 map</b><br>") + (msg ? `<span style="color:#ff9b8a">${esc(msg)}</span>` : "NSRDB coverage: yes");
      save();
    }
    mapCtl = PVDMap.build($("#map"), (la, lo) => apply(la, lo, `Custom point (${la.toFixed(2)}, ${lo.toFixed(2)})`),
      (la, lo) => { $("#sb-coords").textContent = `${la.toFixed(3)}°, ${lo.toFixed(3)}°`; });
    lat.onchange = lon.onchange = () => apply(+lat.value, +lon.value);
    name.onchange = () => { project.location.name = name.value; save(); mapCtl.setMarker(project.location.latitude, project.location.longitude, name.value); };
    $("#loc-city").onchange = e => { const c = PVDMap.CITIES[+e.target.value]; if (c) apply(c[1], c[2], c[0]); };
    apply(L.latitude, L.longitude);
  }

  // ---------------------------------------------------------------------------------------------
  // Step 2: Weather data (timeframe of the data)
  // ---------------------------------------------------------------------------------------------
  function renderWeather(nb) {
    const W = project.weather, s = PVDStore.settings.get();
    nb.insertAdjacentHTML("beforeend", `
      <div class="nb-title">Weather Data</div>
      <div class="nb-subtitle">Which year of hourly weather should drive the simulation?</div>
      ${nbCell(`<div class="opts">
        <div class="opt${W.dataset === "tmy" ? " on" : ""}" data-ds="tmy"><input type="radio" name="ds" ${W.dataset === "tmy" ? "checked" : ""}>
          <h4>Typical meteorological year</h4><div class="hint">One "typical" year built from the most representative month of each calendar month (NSRDB PSM v4 TMY). Best for expected yearly yield.</div></div>
        <div class="opt${W.dataset === "year" ? " on" : ""}" data-ds="year"><input type="radio" name="ds" ${W.dataset === "year" ? "checked" : ""}>
          <h4>A specific historical year</h4><div class="hint">Real measured-from-satellite weather for one year.</div>
          <div class="opt-body"><select id="w-year">${PVDWeather.YEARS.map(y => `<option${y === W.year ? " selected" : ""}>${y}</option>`).join("")}</select></div></div>
        <div class="opt${W.dataset === "upload" ? " on" : ""}" data-ds="upload"><input type="radio" name="ds" ${W.dataset === "upload" ? "checked" : ""}>
          <h4>Upload an NSRDB file</h4><div class="hint">A CSV downloaded from the <a href="https://nsrdb.nlr.gov/data-viewer" target="_blank" rel="noopener">NSRDB Viewer</a> (SAM CSV format).</div>
          <div class="opt-body"><button class="btn" id="w-upload">Choose file…</button> <span class="hint" id="w-upname">${esc(W.uploadName || "no file")}</span></div></div>
      </div>`)}
      <div class="nb-section">Data access</div>
      ${nbCell(`<div style="display:flex;gap:16px;align-items:center;flex-wrap:wrap">
        <span>${s.relay_url ? `NSRDB via relay <span class="num">${esc(s.relay_url.replace("https://", ""))}</span>`
          : s.nsrdb_api_key ? `NSRDB direct, key <span class="num">${esc(s.nsrdb_api_key.slice(0, 6))}…</span> (browsers may block this)`
          : `<span class="warn">No relay or API key set: use Change… or upload a file.</span>`}</span>
        <button class="btn" id="w-settings">Change…</button>
        <button class="btn btn-gold" id="w-fetch">Download &amp; preview</button></div>
        <div class="stats" id="w-stats" style="margin-top:8px">Press "Download &amp; preview" to check the data now (it is also fetched automatically when you run).</div>`)}
      <div class="nb-text">If the download is blocked by your browser or network, download the CSV from the NSRDB Viewer for the same point and choose "Upload an NSRDB file".</div>`);
    $$(".opt[data-ds]").forEach(o => o.onclick = e => {
      if (e.target.closest("select,button,a")) return;
      project.weather.dataset = o.dataset.ds; save(); goto(step);
    });
    $("#w-year").onchange = e => { project.weather.year = +e.target.value; project.weather.dataset = "year"; save(); goto(step); };
    $("#w-upload").onclick = () => $("#file-weather").click();
    $("#w-settings").onclick = () => command("settings");
    $("#w-fetch").onclick = async () => {
      const box = $("#w-stats");
      box.textContent = "Contacting NSRDB…";
      try {
        const text = await PVDWeather.getWeatherText(project, m => box.textContent += "\n" + m);
        const st = PVDWeather.quickStats(text);
        box.textContent = `NSRDB grid point   ${st.lat}, ${st.lon}   elevation ${st.elev} m   UTC${st.tz >= 0 ? "+" : ""}${st.tz}
rows (hours)       ${st.rows}
annual GHI         ${st.ghi.toFixed(0)} kWh/m²
annual DNI         ${st.dni.toFixed(0)} kWh/m²
annual DHI         ${st.dhi.toFixed(0)} kWh/m²
air temperature    ${st.tmin.toFixed(1)} … ${st.tmax.toFixed(1)} °C`;
        status("Weather data ready");
      } catch (e) {
        box.innerHTML = `<span style="color:#ff9b8a">${esc(e.message)}</span>\nUse the NSRDB Viewer + "Upload an NSRDB file" as a fallback.`;
      }
    };
  }

  // ---------------------------------------------------------------------------------------------
  // Step 3: Study time
  // ---------------------------------------------------------------------------------------------
  function renderTiming(nb) {
    const T = project.timing, y = dataYear(project);
    const yLabel = project.weather.dataset === "year" ? y : "TMY";
    nb.insertAdjacentHTML("beforeend", `
      <div class="nb-title">Study Time</div>
      <div class="nb-subtitle">One moment, an average day, or a stretch of the ${yLabel} weather year?</div>
      ${nbCell(`<div class="opts">
        <div class="opt${T.mode === "instant" ? " on" : ""}" data-mode="instant"><input type="radio" name="md" ${T.mode === "instant" ? "checked" : ""}>
          <h4>Specific instant</h4><div class="hint">Operating point, I-V curve and irradiance at one hour.</div>
          <div class="opt-body"><input type="date" id="t-idate" value="${y}-${T.instant_date}" min="${y}-01-01" max="${y}-12-31">
          <select id="t-ihour">${[...Array(24)].map((_, h) => `<option value="${h}"${h === +T.instant_hour ? " selected" : ""}>${String(h).padStart(2, "0")}:00</option>`).join("")}</select>
          <div class="hint">local standard time (no daylight saving)</div></div></div>
        <div class="opt${T.mode === "typical_day" ? " on" : ""}" data-mode="typical_day"><input type="radio" name="md" ${T.mode === "typical_day" ? "checked" : ""}>
          <h4>Typical day</h4><div class="hint">Every day of a month simulated, then averaged hour by hour.</div>
          <div class="opt-body"><select id="t-month">${MONTHS.map((m, i) => `<option value="${i + 1}"${i + 1 === +T.typical_month ? " selected" : ""}>${m}</option>`).join("")}</select></div></div>
        <div class="opt${T.mode === "period" ? " on" : ""}" data-mode="period"><input type="radio" name="md" ${T.mode === "period" ? "checked" : ""}>
          <h4>Time period</h4><div class="hint">Hour-by-hour from start to end date (inclusive).</div>
          <div class="opt-body">from <input type="date" id="t-start" value="${y}-${T.period_start}" min="${y}-01-01" max="${y}-12-31"><br>
          to&nbsp;&nbsp;&nbsp; <input type="date" id="t-end" value="${y}-${T.period_end}" min="${y}-01-01" max="${y}-12-31">
          <div style="margin-top:6px;display:flex;gap:4px;flex-wrap:wrap">
            <button class="btn" data-pp="01-01,12-31">Full year</button><button class="btn" data-pp="06-01,08-31">Jun–Aug</button>
            <button class="btn" data-pp="01-01,03-31">Q1</button><button class="btn" data-pp="07-01,07-31">July</button></div></div></div>
      </div>`)}
      <div class="nb-text" id="t-msg"></div>`);
    const mmdd = v => v ? v.slice(5) : "";
    function setMode(m) { project.timing.mode = m; save(); goto(step); }
    $$(".opt[data-mode]").forEach(o => o.onclick = e => { if (e.target.closest("input:not([type=radio]),select,button")) return; setMode(o.dataset.mode); });
    $("#t-idate").onchange = e => { project.timing.instant_date = mmdd(e.target.value); project.timing.mode = "instant"; save(); goto(step); };
    $("#t-ihour").onchange = e => { project.timing.instant_hour = +e.target.value; project.timing.mode = "instant"; save(); goto(step); };
    $("#t-month").onchange = e => { project.timing.typical_month = +e.target.value; project.timing.mode = "typical_day"; save(); goto(step); };
    $("#t-start").onchange = e => { project.timing.period_start = mmdd(e.target.value); project.timing.mode = "period"; save(); goto(step); };
    $("#t-end").onchange = e => { project.timing.period_end = mmdd(e.target.value); project.timing.mode = "period"; save(); goto(step); };
    $$("[data-pp]").forEach(b => b.onclick = () => { const [a, z] = b.dataset.pp.split(","); Object.assign(project.timing, { period_start: a, period_end: z, mode: "period" }); save(); goto(step); });
    const [st, msg] = checkTiming(project);
    $("#t-msg").innerHTML = st === "red" ? `<span class="warn">${esc(msg)}</span>` : "";
  }

  // ---------------------------------------------------------------------------------------------
  // Step 4: Cell
  // ---------------------------------------------------------------------------------------------
  const DS_FIELDS = [
    ["manufacturer", "Manufacturer", "text"], ["model", "Model", "text"], ["technology", "Technology", "text"], ["area_cm2", "Area (cm²)", "number"],
    ["pmax_w", "Pmax (W)", "number"], ["vmp_v", "Vmpp (V)", "number"], ["imp_a", "Impp (A)", "number"], ["eff_pct", "Efficiency (%)", "number"],
    ["voc_v", "Voc (V)", "number"], ["isc_a", "Isc (A)", "number"], ["alpha_isc_pct", "α Isc (%/°C)", "number"], ["beta_voc_pct", "β Voc (%/°C)", "number"],
    ["gamma_pmax_pct", "γ Pmax (%/°C)", "number"], ["eg_ev", "Bandgap Eg (eV)", "number"],
  ];

  function renderCell(nb) {
    const c = project.cell;
    const custom = project.cellId === "custom";
    nb.insertAdjacentHTML("beforeend", `
      <div class="nb-title">Cell</div>
      <div class="nb-subtitle">Pick a cell from the datasheet library, or type in your own datasheet.</div>
      ${nbCell(`<div class="cell-grid">
        <div>
          <div class="lib-wrap"><table class="list" id="lib"><thead><tr><th>Manufacturer</th><th>Model</th><th>Technology</th><th>Pmax W</th><th>η %</th><th>Voc V</th><th>Isc A</th></tr></thead>
          <tbody>${CELLS.map(x => `<tr data-id="${x.id}" class="${x.id === project.cellId ? "sel" : ""}"><td><span class="tech-chip" style="background:${techColor(x.technology)}"></span>${esc(x.manufacturer)}</td>
            <td>${esc(x.model)}</td><td>${esc(x.technology)}</td><td class="num">${x.pmax_w.toFixed(3)}</td><td class="num">${x.eff_pct.toFixed(1)}</td>
            <td class="num">${x.voc_v.toFixed(3)}</td><td class="num">${x.isc_a.toFixed(3)}</td></tr>`).join("")}
            <tr data-id="custom" class="${custom ? "sel" : ""}"><td colspan="7"><i>Custom datasheet…</i></td></tr></tbody></table></div>
          <fieldset style="margin-top:10px"><legend>Datasheet values (STC: 1000 W/m², 25 °C, AM1.5G)${custom ? "" : " — edit to make a custom copy"}</legend>
            <div class="ds-form">${DS_FIELDS.map(([k, lab, ty]) => `<label>${lab}<input type="${ty}" data-k="${k}" step="any" value="${esc(c ? c[k] ?? "" : "")}"></label>`).join("")}</div>
            <div class="hint" id="ds-msg" style="margin-top:6px"></div>
          </fieldset>
        </div>
        <div>
          <div class="datasheet"><div class="ds-head">${esc(c ? c.manufacturer + " · " + c.model : "No cell")}</div>
            <table>${c ? `<tr><td>Technology</td><td>${esc(c.technology)}</td></tr><tr><td>Wafer</td><td>${esc(c.wafer || "–")}</td></tr>
            <tr><td>Fill factor</td><td>${(c.pmax_w / (c.voc_v * c.isc_a) * 100).toFixed(2)} %</td></tr>
            <tr><td>Area</td><td>${(+c.area_cm2).toFixed(1)} cm²</td></tr>` : ""}</table>
            <div class="src">${c && c.source_url ? `Source: <a href="${esc(c.source_url)}" target="_blank" rel="noopener">${esc(c.source_name)}</a>` : "Source: user-entered datasheet"}
            ${c && c.notes ? `<br>Note: ${esc(c.notes)}` : ""}</div></div>
          <div style="margin-top:10px"><canvas class="ivprev" id="ivprev" width="600" height="360"></canvas></div>
          <div class="readout" id="fit-readout" style="margin-top:8px">single-diode fit: waiting for the Python engine…</div>
        </div></div>`)}
      <div class="nb-text">The five single-diode parameters (photocurrent, saturation current, series and shunt resistance, ideality) are solved from
      Isc, Voc, Impp, Vmpp and the Voc temperature coefficient (De Soto 2006). The fit is shown at STC, at 50 °C and at 200 W/m².</div>`);

    $$("#lib tbody tr").forEach(tr => tr.onclick = () => {
      if (tr.dataset.id === "custom") { project.cellId = "custom"; project.cell = deepCopy(project.cell || CELLS[0]); project.cell.manufacturer = "Custom"; project.cell.source_url = ""; project.cell.notes = ""; }
      else { project.cellId = tr.dataset.id; project.cell = deepCopy(CELLS.find(x => x.id === tr.dataset.id)); }
      save(); goto(step);
    });
    $$(".ds-form input").forEach(inp => inp.onchange = () => {
      const k = inp.dataset.k;
      if (project.cellId !== "custom") { project.cellId = "custom"; project.cell.source_url = ""; project.cell.source_name = "edited from " + project.cell.model; }
      project.cell[k] = inp.type === "number" ? parseFloat(inp.value) : inp.value;
      if (["pmax_w", "eff_pct"].includes(k) && project.cell.eff_pct > 0) project.cell.area_cm2 = Math.round(project.cell.pmax_w / (project.cell.eff_pct / 100 * 1000) * 1e5) / 10;
      if (!isFinite(project.cell.eg_ev)) project.cell.eg_ev = 1.121;
      project.cell.degdt = project.cell.degdt ?? -0.0002677;
      save(); goto(step);
    });
    const [st, msg] = checkCell(project);
    $("#ds-msg").innerHTML = st === "green" ? "Values look consistent." : `<span class="warn">${esc(msg)}</span>`;
    if (st !== "red") previewFit();
  }

  async function previewFit() {
    const ro = $("#fit-readout"), cv = $("#ivprev");
    const cell = deepCopy(project.cell);
    drawAxes(cv, null);
    if (!backend.ready) { ro.textContent = "single-diode fit: Python engine still loading…"; backend.readyPromise && backend.readyPromise.then(() => { if ($("#ivprev") === cv) previewFit(); }); return; }
    try {
      const f = await backend.fitCell(cell);
      if ($("#ivprev") !== cv) return;          // user moved on
      const p = f.params;
      ro.innerHTML = `<b>IL</b> ${p.IL.toFixed(4)} A   <b>I0</b> ${p.I0.toExponential(3)} A<br><b>Rs</b> ${(p.Rs * 1000).toFixed(3)} mΩ   <b>Rsh</b> ${p.Rsh.toPrecision(4)} Ω   <b>n</b> ${p.n.toFixed(3)}<br>` +
        `<b>model Pmax</b> ${f.stc.Pmp.toFixed(4)} W   <b>fit residual</b> ${p.fit_residual.toExponential(1)}` +
        (p.fit_residual > 1e-6 ? `<br><span style="color:#ff9b8a">datasheet not exactly reproducible by a single diode (see report)</span>` : "");
      drawAxes(cv, f.curves);
    } catch (e) { ro.innerHTML = `<span style="color:#ff9b8a">fit failed: ${esc(e.message)}</span>`; }
  }

  function drawAxes(cv, curves) {
    const g = cv.getContext("2d"), W = cv.width, H = cv.height, L = 70, R = 18, T = 18, B = 54;
    g.fillStyle = "#fff"; g.fillRect(0, 0, W, H);
    let vmax = 0.8, imax = 10;
    if (curves) { vmax = Math.max(...curves.flatMap(c => c.V)) * 1.05; imax = Math.max(...curves.flatMap(c => c.I)) * 1.12; }
    const X = v => L + (W - L - R) * v / vmax, Y = i => H - B - (H - T - B) * i / imax;
    g.strokeStyle = "#ddd"; g.lineWidth = 1; g.font = "21px Tahoma, Verdana, sans-serif"; g.fillStyle = "#444";
    for (let k = 0; k <= 4; k++) {
      const v = vmax * k / 4, i = imax * k / 4;
      g.beginPath(); g.moveTo(X(v), T); g.lineTo(X(v), H - B); g.stroke(); g.fillText(v.toFixed(2), X(v) - 16, H - B + 22);
      g.beginPath(); g.moveTo(L, Y(i)); g.lineTo(W - R, Y(i)); g.stroke(); g.fillText(i.toFixed(1), 8, Y(i) + 6);
    }
    g.strokeStyle = "#333"; g.strokeRect(L, T, W - L - R, H - T - B);
    g.fillText("voltage (V)", W / 2 - 40, H - 6); g.save(); g.translate(18, H / 2 + 40); g.rotate(-Math.PI / 2); g.fillText("current (A)", 0, 0); g.restore();
    if (!curves) return;
    const cols = ["#1d3557", "#8c1d18", "#e8a317"];
    curves.forEach((c, k) => {
      g.strokeStyle = cols[k]; g.lineWidth = 3.5; g.beginPath();
      c.V.forEach((v, j) => j ? g.lineTo(X(v), Y(c.I[j])) : g.moveTo(X(v), Y(c.I[j]))); g.stroke();
      g.fillStyle = cols[k]; g.fillText(c.label, L + 12, T + 28 + 26 * k);
    });
  }

  // ---------------------------------------------------------------------------------------------
  // Step 5: Arrangement
  // ---------------------------------------------------------------------------------------------
  function renderArray(nb) {
    const a = project.array, c = project.cell;
    const az = [[0, "N"], [90, "E"], [135, "SE"], [180, "S"], [225, "SW"], [270, "W"]];
    nb.insertAdjacentHTML("beforeend", `
      <div class="nb-title">Arrangement</div>
      <div class="nb-subtitle">How many cells, how they are wired, and how the array is mounted.</div>
      ${nbCell(`<div class="arr-grid">
        <fieldset><legend>Electrical</legend>
          <label class="row"><span>Cells in series (per string)</span><span class="spinner"><button data-sp="cells_series,-1">−</button><input type="number" id="a-ns" min="1" value="${a.cells_series}"><button data-sp="cells_series,1">+</button></span></label>
          <label class="row"><span>Strings in parallel</span><span class="spinner"><button data-sp="strings_parallel,-1">−</button><input type="number" id="a-np" min="1" value="${a.strings_parallel}"><button data-sp="strings_parallel,1">+</button></span></label>
          <div style="margin:6px 0;display:flex;gap:4px;flex-wrap:wrap"><span class="hint" style="align-self:center">presets:</span>
            <button class="btn" data-ap="1,1">1 cell</button><button class="btn" data-ap="36,1">36-cell panel</button><button class="btn" data-ap="60,1">60-cell</button>
            <button class="btn" data-ap="72,1">72-cell</button><button class="btn" data-ap="96,1">96-cell</button><button class="btn" data-ap="60,10">10 × 60</button></div>
          <div class="array-pic" id="a-pic"></div>
          <div class="readout" id="a-readout" style="margin-top:8px"></div>
        </fieldset>
        <div>
          <fieldset><legend>Orientation &amp; mounting</legend>
            <label class="row"><span>Tilt from horizontal</span><input type="range" id="a-tilt-r" min="0" max="90" value="${a.tilt}" style="width:120px"><input type="number" id="a-tilt" min="0" max="90" value="${a.tilt}" style="width:60px"><span class="unit">°</span></label>
            <svg class="tilt-pic" id="a-tiltpic" viewBox="0 0 300 110"></svg>
            <label class="row"><span>Azimuth (direction faced)</span><input type="number" id="a-az" min="0" max="360" value="${a.azimuth}" style="width:60px"><span class="unit">°</span>
              ${az.map(([d, n]) => `<button class="btn" data-az="${d}" style="padding:2px 6px">${n}</button>`).join("")}</label>
            <label class="row"><span>Mounting (thermal)</span><select id="a-mount">
              <option value="free_standing"${a.mounting === "free_standing" ? " selected" : ""}>Free-standing rack (Uc = 29 W/m²K)</option>
              <option value="semi_integrated"${a.mounting === "semi_integrated" ? " selected" : ""}>Semi-integrated / roof gap (Uc = 20)</option>
              <option value="integrated"${a.mounting === "integrated" ? " selected" : ""}>Integrated / insulated back (Uc = 15)</option></select></label>
            <label class="row"><span>Ground albedo</span><input type="number" id="a-alb" min="0" max="1" step="0.05" value="${a.albedo}" style="width:60px">
              <span class="hint">grass 0.2 · concrete 0.3 · snow 0.8</span></label>
            <label class="row"><span>Sky diffuse model</span><select id="a-sky">
              <option value="perez"${a.sky_model === "perez" ? " selected" : ""}>Perez 1990 (PVsyst default)</option>
              <option value="haydavies"${a.sky_model === "haydavies" ? " selected" : ""}>Hay–Davies</option>
              <option value="isotropic"${a.sky_model === "isotropic" ? " selected" : ""}>Isotropic</option></select></label>
            <label class="row"><span>IAM (ASHRAE b0)</span><input type="number" id="a-b0" min="0" max="0.2" step="0.01" value="${a.iam_b0}" style="width:60px"><span class="hint">0.05 = PVsyst default for glass</span></label>
          </fieldset>
          <fieldset><legend>Losses</legend>
            <label class="row"><span>Soiling</span><input type="number" id="a-soil" step="0.1" min="0" max="50" value="${a.soiling_pct}" style="width:60px"><span class="unit">%</span></label>
            <label class="row"><span>Cell mismatch</span><input type="number" id="a-mis" step="0.1" min="0" max="20" value="${a.mismatch_pct}" style="width:60px"><span class="unit">%</span></label>
            <label class="row"><span>DC wiring</span><input type="number" id="a-wire" step="0.1" min="0" max="20" value="${a.wiring_pct}" style="width:60px"><span class="unit">%</span></label>
            <label class="row"><span>Inverter efficiency</span><input type="number" id="a-inv" step="0.1" min="50" max="100" value="${a.inverter_eff_pct}" style="width:60px"><span class="unit">%</span></label>
          </fieldset>
        </div></div>`)}`);
    const setA = (k, v) => { project.array[k] = v; save(); drawArray(); };
    $$("[data-sp]").forEach(b => b.onclick = () => { const [k, d] = b.dataset.sp.split(","); setA(k, Math.max(1, project.array[k] + +d)); $("#a-ns").value = project.array.cells_series; $("#a-np").value = project.array.strings_parallel; });
    $("#a-ns").onchange = e => setA("cells_series", Math.max(1, Math.round(+e.target.value) || 1));
    $("#a-np").onchange = e => setA("strings_parallel", Math.max(1, Math.round(+e.target.value) || 1));
    $$("[data-ap]").forEach(b => b.onclick = () => { const [s, p] = b.dataset.ap.split(",").map(Number); project.array.cells_series = s; project.array.strings_parallel = p; save(); goto(step); });
    const tiltR = $("#a-tilt-r"), tiltN = $("#a-tilt");
    tiltR.oninput = () => { tiltN.value = tiltR.value; setA("tilt", +tiltR.value); };
    tiltN.onchange = () => { tiltR.value = tiltN.value; setA("tilt", Math.min(90, Math.max(0, +tiltN.value))); };
    $("#a-az").onchange = e => setA("azimuth", ((+e.target.value % 360) + 360) % 360);
    $$("[data-az]").forEach(b => b.onclick = () => { $("#a-az").value = b.dataset.az; setA("azimuth", +b.dataset.az); });
    $("#a-mount").onchange = e => setA("mounting", e.target.value);
    $("#a-alb").onchange = e => setA("albedo", +e.target.value);
    $("#a-sky").onchange = e => setA("sky_model", e.target.value);
    $("#a-b0").onchange = e => setA("iam_b0", +e.target.value);
    $("#a-soil").onchange = e => setA("soiling_pct", +e.target.value);
    $("#a-mis").onchange = e => setA("mismatch_pct", +e.target.value);
    $("#a-wire").onchange = e => setA("wiring_pct", +e.target.value);
    $("#a-inv").onchange = e => setA("inverter_eff_pct", +e.target.value);
    drawArray();
  }

  function drawArray() {
    const a = project.array, c = project.cell;
    const ns = a.cells_series, np = a.strings_parallel;
    const cols = Math.min(ns, 24), rows = Math.min(np, 8);
    const w = 16, h = 16, gx = 3, gy = 10;
    const W = cols * (w + gx) + 70, H = rows * (h + gy) + 20;
    let s = `<svg viewBox="0 0 ${W} ${H}" width="${Math.min(W * 1.4, 470)}">`;
    for (let r = 0; r < rows; r++) {
      const y = 10 + r * (h + gy);
      s += `<line x1="18" y1="${y + h / 2}" x2="${30 + cols * (w + gx)}" y2="${y + h / 2}" stroke="#8c1d18" stroke-width="1.2"/>`;
      for (let k = 0; k < cols; k++) {
        const x = 24 + k * (w + gx);
        s += `<rect x="${x}" y="${y}" width="${w}" height="${h}" fill="${techColor(c && c.technology)}" stroke="#bcd" stroke-width=".8"/>
              <line x1="${x + 2}" y1="${y + 5}" x2="${x + w - 2}" y2="${y + 5}" stroke="#9ab" stroke-width=".6"/><line x1="${x + 2}" y1="${y + 11}" x2="${x + w - 2}" y2="${y + 11}" stroke="#9ab" stroke-width=".6"/>`;
      }
    }
    s += `<line x1="18" y1="${10 + h / 2}" x2="18" y2="${10 + (rows - 1) * (h + gy) + h / 2}" stroke="#8c1d18" stroke-width="2"/>
          <line x1="${30 + cols * (w + gx)}" y1="${10 + h / 2}" x2="${30 + cols * (w + gx)}" y2="${10 + (rows - 1) * (h + gy) + h / 2}" stroke="#1d3557" stroke-width="2"/>
          <text x="4" y="${10 + h}" font-size="12" fill="#8c1d18">+</text><text x="${36 + cols * (w + gx)}" y="${10 + h}" font-size="12" fill="#1d3557">−</text>`;
    if (ns > cols) s += `<text x="${W - 34}" y="${H - 4}" font-size="9" fill="#555">… ${ns} in series</text>`;
    if (np > rows) s += `<text x="24" y="${H - 1}" font-size="9" fill="#555">… ${np} strings</text>`;
    $("#a-pic").innerHTML = s + "</svg>";
    if (c) {
      const n = ns * np;
      $("#a-readout").innerHTML = `<b>cells</b> ${n}   <b>active area</b> ${(n * c.area_cm2 / 1e4).toFixed(3)} m²<br>` +
        `<b>Voc</b> ${(ns * c.voc_v).toFixed(2)} V   <b>Isc</b> ${(np * c.isc_a).toFixed(2)} A<br>` +
        `<b>Vmpp</b> ${(ns * c.vmp_v).toFixed(2)} V   <b>Impp</b> ${(np * c.imp_a).toFixed(2)} A<br>` +
        `<b>P (STC, datasheet)</b> ${(n * c.vmp_v * c.imp_a).toFixed(1)} W` + (ns * c.voc_v > 1000 ? `<br><span style="color:#ff9b8a">string Voc above 1000 V</span>` : "");
    }
    // Side view of the tilt
    const t = project.array.tilt * Math.PI / 180, L = 90, x0 = 110, y0 = 85;
    const x1 = x0 + L * Math.cos(t), y1 = y0 - L * Math.sin(t);
    $("#a-tiltpic").innerHTML = `<line x1="0" y1="${y0}" x2="300" y2="${y0}" stroke="#6b7d45" stroke-width="2"/>
      <line x1="${x0}" y1="${y0}" x2="${x1}" y2="${y1}" stroke="#1d3557" stroke-width="7" stroke-linecap="square"/>
      <line x1="${x1}" y1="${y1}" x2="${x1}" y2="${y0}" stroke="#777" stroke-width="2"/>
      <path d="M ${x0 + 34} ${y0} A 34 34 0 0 0 ${x0 + 34 * Math.cos(t)} ${y0 - 34 * Math.sin(t)}" fill="none" stroke="#8c1d18" stroke-width="1.5"/>
      <text x="${x0 + 40}" y="${y0 - 6}" font-family="Consolas" font-size="13" fill="#8c1d18">${project.array.tilt}°</text>
      <circle cx="40" cy="22" r="10" fill="#e8a317"/><text x="200" y="20" font-size="11" fill="#444" font-family="Tahoma">facing ${project.array.azimuth}° →</text>`;
    updateChrome();
  }

  // ---------------------------------------------------------------------------------------------
  // Step 6: Run & report
  // ---------------------------------------------------------------------------------------------
  function studyFor(p) {
    return { name: p.name, location: p.location, timing: p.timing, cell: p.cell, array: p.array };
  }

  function renderRun(nb) {
    const p = project, t = p.timing;
    const timingExpr = t.mode === "instant" ? `Instant["${t.instant_date}", ${t.instant_hour}]` : t.mode === "typical_day" ? `TypicalDay[${t.typical_month}]` : `Period["${t.period_start}", "${t.period_end}"]`;
    const bad = STEPS.slice(0, 5).map((s, i) => [i, ...s.check(p)]).filter(x => x[1] === "red");
    nb.insertAdjacentHTML("beforeend", `
      <div class="nb-title">Run &amp; Report</div>
      <div class="nb-subtitle">Simulate the study and produce the PDF report.</div>
      ${nbCell(`<div class="input-form"><span class="kw">RunStudy</span>[
  <span class="kw">Location</span>[${(+p.location.latitude).toFixed(4)}, ${(+p.location.longitude).toFixed(4)}],   <span class="str">(* ${esc(p.location.name)} *)</span>
  <span class="kw">Weather</span>[<span class="str">"${p.weather.dataset === "year" ? "NSRDB " + p.weather.year : p.weather.dataset === "upload" ? "upload: " + esc(p.weather.uploadName || "?") : "NSRDB TMY"}"</span>],
  <span class="kw">${timingExpr.split("[")[0]}</span>[${timingExpr.split("[")[1]},
  <span class="kw">Cell</span>[<span class="str">"${esc(p.cell ? p.cell.model : "?")}"</span>],
  <span class="kw">Array</span>[${p.array.cells_series} → series, ${p.array.strings_parallel} → parallel, tilt → ${p.array.tilt}°, azimuth → ${p.array.azimuth}°]
]</div>`)}
      ${bad.length ? `<div class="nb-text warn">Fix before running: ${bad.map(b => `step ${b[0] + 1} (${esc(b[2])})`).join(", ")}.</div>` : ""}
      <div style="display:flex;gap:12px;align-items:center;margin:10px 0">
        <button class="btn btn-gold btn-big" id="run-btn" ${bad.length || running ? "disabled" : ""}>▶ Run Study</button>
        <div class="progress" style="flex:1"><div id="run-prog"></div></div>
        <span class="hint">Shift+Enter</span></div>
      <div class="console" id="run-log"><span class="dim">engine: ${esc(backend.name)}\n${backend.ready ? "ready" : "loading…"}</span></div>
      <div id="run-out"></div>`);
    $("#run-btn").onclick = runStudy;
    if (lastResult) showResults();
  }

  function log(msg, cls) {
    const box = $("#run-log"); if (!box) return;
    const t = new Date().toTimeString().slice(0, 8);
    box.insertAdjacentHTML("beforeend", `\n<span class="${cls || ""}">[${t}] ${esc(msg)}</span>`);
    box.scrollTop = box.scrollHeight;
  }
  function progress(pct) { const b = $("#run-prog"); if (b) b.style.width = pct + "%"; }

  async function runStudy() {
    if (!project || running) return;
    const bad = STEPS.slice(0, 5).findIndex(s => s.check(project)[0] === "red");
    if (bad >= 0) { goto(bad); status("Fix the red step before running."); return; }
    if (step !== 5) goto(5);
    running = true; $("#run-btn").disabled = true; $("#run-out").innerHTML = "";
    const p = project, t0 = performance.now();
    try {
      progress(5); log(`Starting study: ${p.timing.mode.replace("_", " ")} · ${p.cell.model} · ${p.array.cells_series}s × ${p.array.strings_parallel}p`);
      if (!backend.ready) { log("Waiting for the Python engine to finish loading…", "dim"); await backend.readyPromise; }
      progress(15);
      const text = await PVDWeather.getWeatherText(p, m => log(m, "dim"));
      progress(45); log(`Weather file: ${(text.length / 1024).toFixed(0)} kB`);
      log("Simulating: sun position → POA → IAM → cell temperature → single diode → array → report…");
      const source = p.weather.dataset === "upload" ? "Uploaded NSRDB file" : "NSRDB PSM v4";
      const { results, pdf } = await backend.runStudy(studyFor(p), text, source);
      progress(95);
      if (project !== p) return;
      const pdfUrl = URL.createObjectURL(new Blob([pdf], { type: "application/pdf" }));
      lastResult = { results, pdfBytes: pdf, pdfUrl };
      p.lastRun = { when: new Date().toISOString(), hash: inputsHash(p), energy_ac_kwh: results.summary.energy_ac_kwh };
      save();
      await PVDStore.blobs.set("result:" + p.id, { results, pdf });
      (results.warnings || []).forEach(w => log("warning: " + w, "err"));
      log(`Done in ${((performance.now() - t0) / 1000).toFixed(1)} s.`);
      progress(100); status("Study complete");
      showResults();
    } catch (e) {
      log("ERROR: " + e.message, "err"); status("Study failed"); progress(0);
    } finally {
      running = false; if ($("#run-btn")) $("#run-btn").disabled = false; updateChrome();
    }
  }

  function showResults() {
    const out = $("#run-out"); if (!out || !lastResult) return;
    const r = lastResult.results, s = r.summary;
    const stale = project.lastRun && project.lastRun.hash !== inputsHash(project);
    let m;
    if (s.mode === "instant") {
      const i = r.instant;
      m = [["AC power", num(i.p_ac, 1), "W", 1], ["DC power", num(i.p_dc, 1), "W"], ["POA irradiance", num(i.poa, 0), "W/m²"], ["Cell temperature", num(i.t_cell, 1), "°C"],
           ["Operating voltage", num(i.v_mp, 2), "V"], ["Operating current", num(i.i_mp, 2), "A"], ["Sun elevation", num(90 - i.sun_zenith, 1), "°"], ["Angle of incidence", num(i.aoi, 1), "°"]];
    } else {
      m = [["AC energy", num(s.energy_ac_kwh, 2), "kWh", 1], ["Average per day", num(s.mode === "typical_day" ? s.typical_day_kwh : s.avg_daily_ac_kwh, 3), "kWh/day", 1],
           ["Specific yield", num(s.specific_yield_kwh_per_kwp, 1), "kWh/kWp"], ["Performance ratio", num(s.performance_ratio * 100, 1), "%"],
           ["Peak AC power", num(s.peak_power_ac_w, 1), "W"], ["Peak efficiency", num(s.peak_efficiency_pct, 2), "%"],
           ["Max cell temp.", num(s.max_cell_temp_c, 1), "°C"], ["POA irradiation", num(s.insolation_poa_kwh_m2, 1), "kWh/m²"]];
    }
    const name = (project.name || "pvdsyst").replace(/[^A-Za-z0-9 _.-]/g, "").replace(/\s+/g, "_");
    out.innerHTML = nbCell(`
      ${stale ? `<div class="warn" style="margin-bottom:6px">Inputs changed since this report was made. Run again to update.</div>` : ""}
      <div class="metric-grid">${m.map(([l, v, u, hl]) => `<div class="metric${hl ? " hl" : ""}"><div class="m-l">${l}</div><span class="m-v">${v}</span><span class="m-u">${u}</span></div>`).join("")}</div>
      <div class="hint" style="margin:6px 0">${esc(r.location.weather_source)} · ${s.hours} h · array ${num(s.p_stc_w, 1)} W at STC · ${esc(r.engine)}</div>
      ${(r.warnings || []).map(w => `<div class="warn">⚠ ${esc(w)}</div>`).join("")}
      <div style="display:flex;gap:6px;margin:8px 0">
        <a class="btn btn-gold" style="display:inline-block;text-decoration:none;line-height:16px" href="${lastResult.pdfUrl}" download="${name}_report.pdf">Download PDF report</a>
        <button class="btn" id="res-open">Open PDF in new tab</button>
        <button class="btn" id="res-json">Download results (JSON)</button>
        <button class="btn" id="res-proj">Save project file</button></div>
      <iframe class="pdf" src="${lastResult.pdfUrl}" title="PDF report"></iframe>`, true);
    $("#res-open").onclick = () => window.open(lastResult.pdfUrl, "_blank");
    $("#res-json").onclick = () => download(`${name}_results.json`, JSON.stringify(lastResult.results, null, 1), "application/json");
    $("#res-proj").onclick = () => command("save-file");
  }

  // ---------------------------------------------------------------------------------------------
  // Files, dialogs, menus, commands
  // ---------------------------------------------------------------------------------------------
  function download(filename, content, type) {
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([content], { type }));
    a.download = filename; document.body.appendChild(a); a.click(); a.remove();
  }

  function dialog(title, bodyHTML, buttons = ["OK"]) {
    return new Promise(resolve => {
      const layer = $("#dialog-layer");
      layer.innerHTML = `<div class="dialog"><div class="d-title">${esc(title)}<span data-b="">×</span></div><div class="d-body">${bodyHTML}</div>
        <div class="d-buttons">${buttons.map((b, i) => `<button class="btn${i === 0 ? " btn-gold" : ""}" data-b="${esc(b)}">${esc(b)}</button>`).join("")}</div></div>`;
      layer.classList.remove("hidden");
      $$("[data-b]", layer).forEach(b => b.onclick = () => {
        const vals = {}; $$("input,select", layer).forEach(i => vals[i.id] = i.value);
        dialog.values = vals; layer.classList.add("hidden"); resolve(b.dataset.b);
      });
      const first = $("input", layer); first && first.focus();
    });
  }

  async function command(cmd) {
    closeMenus();
    if (cmd.startsWith("goto-")) { if (project) goto(+cmd.slice(5)); return; }
    switch (cmd) {
      case "new": { const p = newProject(); PVDStore.projects.save(p); openProject(p); status("New project"); break; }
      case "open-file": $("#file-open").click(); break;
      case "save-file": if (project) { download(`${project.name.replace(/[^A-Za-z0-9 _.-]/g, "").replace(/\s+/g, "_") || "project"}.pvd`, JSON.stringify(project, null, 1), "application/json"); status("Project file saved"); } break;
      case "rename": if (project) {
        if (await dialog("Rename project", `<label class="row"><span style="min-width:60px">Name</span><input type="text" id="dlg-name" style="width:300px" value="${esc(project.name)}"></label>`, ["Rename", "Cancel"]) === "Rename") {
          project.name = dialog.values["dlg-name"] || project.name; save(); goto(step);
        } } break;
      case "close": closeProject(); break;
      case "welcome": closeProject(); break;
      case "prev": goto(step - 1); break;
      case "next": goto(step + 1); break;
      case "run": runStudy(); break;
      case "settings": {
        const s = PVDStore.settings.get();
        const r = await dialog("Settings — NSRDB access", `<p class="hint">Weather comes from the NSRDB API. Browsers cannot read it directly from this site, so requests go through
          a small relay (see <span class="num">relay/</span> in the repository). Alternatively enter your own key (free at
          <a href="https://developer.nlr.gov/signup/" target="_blank" rel="noopener">developer.nlr.gov/signup</a>); direct requests work only where the browser allows them.</p>
          <label class="row"><span style="min-width:80px">Relay URL</span><input type="text" id="dlg-relay" style="width:320px" value="${esc(s.relay_url)}" placeholder="https://pvdsyst-nsrdb.<you>.workers.dev"></label>
          <label class="row"><span style="min-width:80px">API key</span><input type="text" id="dlg-key" style="width:320px" value="${esc(s.nsrdb_api_key)}" placeholder="only without a relay"></label>
          <label class="row"><span style="min-width:80px">E-mail</span><input type="text" id="dlg-mail" style="width:320px" value="${esc(s.nsrdb_email)}" placeholder="only without a relay"></label>`, ["Save", "Cancel"]);
        if (r === "Save") {
          PVDStore.settings.set({ relay_url: dialog.values["dlg-relay"].trim(), nsrdb_api_key: dialog.values["dlg-key"].trim(), nsrdb_email: dialog.values["dlg-mail"].trim() });
          if (project && step === 1) goto(1); status("Settings saved");
        }
        break;
      }
      case "clear-cache": await PVDStore.blobs.clear(); status("Weather cache and stored reports cleared"); break;
      case "engine-info":
        dialog("Simulation engine", `<p>Active backend: <b>${esc(backend.name)}</b> (${backend.ready ? "ready" : "loading"}).</p>
          <p>The interface talks to the simulation through a small backend interface (<span class="num">init</span>, <span class="num">fitCell</span>, <span class="num">runStudy</span>) defined in <span class="num">js/backend.js</span>.
          Another simulator can be dropped in by implementing those three methods and returning the documented results dictionary.</p>
          <p><a href="https://github.com/bauricekovatchev/Solar_Simulator/blob/main/docs/ENGINE_API.md" target="_blank" rel="noopener">Read the engine &amp; API documentation</a></p>`); break;
      case "about":
        dialog("About PVDsyst", `<p style="font:italic bold 22px Georgia;color:#8c1d18;margin:0">PVDsyst 1.0</p>
          <p>Photovoltaic simulation from cell datasheets and NSRDB weather. Named for Providence (PVD), where it was written.</p>
          <p>PHYS 1640 final project, Brown University<br>Baurice Kovatchev &amp; Ethan Lynn</p>
          <p class="hint">Models: NOAA solar position · Perez / Hay–Davies / isotropic transposition · ASHRAE IAM · PVsyst thermal model ·
          De Soto (2006) single-diode model fitted to datasheets. Weather: NREL NSRDB PSM v4. Map: US Census boundaries (us-atlas). Runs Python in the browser with Pyodide.</p>`); break;
      case "docs": window.open("https://github.com/bauricekovatchev/Solar_Simulator/blob/main/docs/ENGINE_API.md", "_blank"); break;
      case "old": window.open("Old/", "_blank"); break;
    }
  }

  function closeMenus() { $$(".menu.open").forEach(m => m.classList.remove("open")); }
  function wireMenus() {
    $$(".menu").forEach(m => {
      m.addEventListener("mousedown", e => {
        if (e.target.closest(".menu-drop")) return;
        const was = m.classList.contains("open"); closeMenus(); if (!was) m.classList.add("open");
      });
      m.addEventListener("mouseenter", () => { if ($(".menu.open") && !m.classList.contains("open")) { closeMenus(); m.classList.add("open"); } });
    });
    $$(".menu-drop [data-cmd], #toolbar [data-cmd]").forEach(e => e.addEventListener("click", () => command(e.dataset.cmd)));
    document.addEventListener("mousedown", e => { if (!e.target.closest(".menu")) closeMenus(); });
    document.addEventListener("keydown", e => {
      if (e.key === "Enter" && e.shiftKey && project) { e.preventDefault(); runStudy(); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "n") { e.preventDefault(); command("new"); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "o") { e.preventDefault(); command("open-file"); }
      else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); command("save-file"); }
      else if (e.key === "Escape") closeMenus();
    });
    $("#file-open").onchange = async e => {
      const f = e.target.files[0]; e.target.value = ""; if (!f) return;
      try {
        const p = JSON.parse(await f.text());
        if (p.format !== "pvdsyst-project/1") throw new Error("not a PVDsyst project file");
        if (PVDStore.projects.get(p.id)) p.id = uid();
        p.lastRun = null; PVDStore.projects.save(p); openProject(p);
      } catch (err) { dialog("Open project", `Could not open <b>${esc(f.name)}</b>: ${esc(err.message)}`); }
    };
    $("#file-weather").onchange = async e => {
      const f = e.target.files[0]; e.target.value = ""; if (!f || !project) return;
      const text = await f.text();
      try {
        const st = PVDWeather.quickStats(text);
        if (!st.rows) throw new Error("no data rows found");
        await PVDStore.blobs.set("upload:" + project.id, text);
        project.weather.dataset = "upload"; project.weather.uploadName = f.name; save(); goto(step);
        $("#w-stats").textContent = `${f.name}: ${st.rows} rows, annual GHI ${st.ghi.toFixed(0)} kWh/m², grid point ${st.lat}, ${st.lon}`;
      } catch (err) { dialog("Upload weather", `This does not look like an NSRDB CSV (${esc(err.message)}).`); }
    };
  }

  // ---------------------------------------------------------------------------------------------
  // Start-up
  // ---------------------------------------------------------------------------------------------
  async function start() {
    wireMenus();
    try { CELLS = (await (await fetch("data/cells.json")).json()).cells; }
    catch (e) { status("Could not load the cell library (data/cells.json)"); }
    renderWelcome(); showScreen("welcome"); updateChrome();
    const sb = $("#sb-engine");
    backend.init(t => sb.innerHTML = `<i class="light light-amber"></i>Python: ${esc(t)}…`)
      .then(() => { sb.innerHTML = `<i class="light light-green"></i>Python engine ready`; if (project && step === 3) previewFit(); const rl = $("#run-log"); if (rl) log("engine ready", "dim"); })
      .catch(e => { sb.innerHTML = `<i class="light light-red"></i>Python failed: ${esc(e.message)}`; });
  }

  return { start, command };
})();

App.start();
