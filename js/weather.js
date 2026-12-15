// PVDsyst - Weather providers
// Every provider returns the raw text of an NSRDB "SAM CSV" file; the engine's pvdsyst_weather.py parses it.
//   nsrdb: downloads from the NSRDB PSM v4 API (TMY or a historical year), cached in IndexedDB
//   upload: a CSV the user downloaded from the NSRDB Viewer (stored per project)

const PVDWeather = (() => {
  // NREL is now NLR: developer.nrel.gov stopped resolving on 29 May 2026, so only the new host is used
  const HOSTS = ["https://developer.nlr.gov"];
  const ENDPOINTS = {
    tmy: "/api/nsrdb/v2/solar/nsrdb-GOES-tmy-v4-0-0-download.csv",
    year: "/api/nsrdb/v2/solar/nsrdb-GOES-aggregated-v4-0-0-download.csv",
  };
  const YEARS = []; for (let y = 2023; y >= 1998; y--) YEARS.push(y);

  function cacheKey(w, lat, lon) {
    return `nsrdb:${w.dataset}:${w.dataset === "year" ? w.year : "tmy"}:${lat.toFixed(2)}:${lon.toFixed(2)}`;
  }

  // Build the request: through the PVDsyst relay (normal case) or straight to the API (needs your own key,
  // and only works where the browser allows it)
  function requestUrl(w, lat, lon, s) {
    if (s.relay_url) {
      const q = new URLSearchParams({ dataset: w.dataset === "year" ? "year" : "tmy", lat: lat.toFixed(4), lon: lon.toFixed(4) });
      if (w.dataset === "year") q.set("year", String(w.year));
      return s.relay_url.replace(/\/+$/, "") + "/?" + q;
    }
    const params = new URLSearchParams({
      api_key: s.nsrdb_api_key, email: s.nsrdb_email,
      wkt: `POINT(${lon.toFixed(4)} ${lat.toFixed(4)})`,
      names: w.dataset === "year" ? String(w.year) : "tmy",
      interval: "60", utc: "false", leap_day: "false",
      attributes: "air_temperature,dhi,dni,ghi,wind_speed",
      full_name: "PVDsyst user", affiliation: "PVDsyst", reason: "research", mailing_list: "false",
    });
    return `${HOSTS[0]}${ENDPOINTS[w.dataset === "year" ? "year" : "tmy"]}?${params}`;
  }

  async function fetchNSRDB(w, lat, lon, log) {
    const key = cacheKey(w, lat, lon);
    const cached = await PVDStore.blobs.get(key);
    if (cached) { log && log(`Weather: using cached NSRDB file (${key})`); return cached; }

    const s = PVDStore.settings.get();
    if (!s.relay_url && !s.nsrdb_api_key) {
      throw new Error("No weather source set up: add the relay URL (or your own NSRDB key) under Tools ▸ Settings, or upload an NSRDB file in step 2.");
    }
    const url = requestUrl(w, lat, lon, s);
    log && log(`Weather: requesting NSRDB ${s.relay_url ? "via relay" : "directly"} …`);
    let resp, text;
    try {
      resp = await fetch(url);
      text = await resp.text();
    } catch (e) {
      throw new Error(s.relay_url
        ? `Could not reach the relay at ${s.relay_url} (${e.message}).`
        : `The browser blocked the direct NSRDB request (${e.message}). Set up the relay (Tools ▸ Settings) or upload a file in step 2.`);
    }
    if (!resp.ok || !/^"?Source/.test(text.trim())) {
      let msg = text.slice(0, 300);
      try { const j = JSON.parse(text); msg = (j.errors || [j.error && j.error.message || j.message]).join("; "); } catch (e) { }
      throw new Error(`NSRDB answered HTTP ${resp.status}: ${msg}`);
    }
    await PVDStore.blobs.set(key, text);
    return text;
  }

  async function getWeatherText(project, log) {
    const w = project.weather;
    if (w.dataset === "upload") {
      const text = await PVDStore.blobs.get("upload:" + project.id);
      if (!text) throw new Error("No uploaded weather file for this project. Go to step 2 and upload an NSRDB CSV.");
      log && log(`Weather: using uploaded file ${w.uploadName || ""}`);
      return text;
    }
    return fetchNSRDB(w, project.location.latitude, project.location.longitude, log);
  }

  // Quick look at a file without Python: row count, annual sums, temperature range
  function quickStats(text) {
    const lines = text.split(/\r?\n/).filter(l => l.trim());
    const meta = Object.fromEntries(lines[0].split(",").map((k, i) => [k.trim().toLowerCase(), (lines[1].split(",")[i] || "").trim()]));
    const head = lines[2].split(",").map(h => h.trim().toLowerCase().replace(/[ _]/g, ""));
    const col = names => head.findIndex(h => names.includes(h));
    const iG = col(["ghi"]), iN = col(["dni"]), iD = col(["dhi"]), iT = col(["temperature", "airtemperature"]);
    let G = 0, N = 0, D = 0, tmin = 1e9, tmax = -1e9, rows = 0;
    for (const l of lines.slice(3)) {
      const c = l.split(","); if (c.length < 5) continue; rows++;
      G += +c[iG]; N += +c[iN]; D += +c[iD];
      const t = +c[iT]; if (t < tmin) tmin = t; if (t > tmax) tmax = t;
    }
    return { rows, ghi: G / 1000, dni: N / 1000, dhi: D / 1000, tmin, tmax,
             lat: meta.latitude, lon: meta.longitude, tz: meta["time zone"], elev: meta.elevation };
  }

  return { YEARS, getWeatherText, quickStats, fetchNSRDB };
})();
