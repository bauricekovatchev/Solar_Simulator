// PVDsyst - Browser storage
// Projects and settings live in localStorage (small JSON). Weather files and uploads live in IndexedDB (large text).

const PVDStore = (() => {
  const PROJECTS_KEY = "pvdsyst.projects.v1";
  const SETTINGS_KEY = "pvdsyst.settings.v1";

  // Default weather access: the PVDsyst relay (relay/nsrdb_relay_worker.js) holds the NSRDB key.
  // A personal NSRDB key (free at https://developer.nlr.gov/signup/) is only needed without a relay.
  const DEFAULT_SETTINGS = {
    relay_url: "https://dawn-fog-ae82.bb-kovatchev.workers.dev",
    nsrdb_api_key: "",
    nsrdb_email: "",
  };

  function readJSON(key, fallback) {
    try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : fallback; } catch (e) { return fallback; }
  }
  function writeJSON(key, value) {
    try { localStorage.setItem(key, JSON.stringify(value)); return true; } catch (e) { return false; }
  }

  const projects = {
    all() { return readJSON(PROJECTS_KEY, {}); },
    list() { return Object.values(projects.all()).sort((a, b) => (b.modified || "").localeCompare(a.modified || "")); },
    get(id) { return projects.all()[id] || null; },
    save(p) { const all = projects.all(); p.modified = new Date().toISOString(); all[p.id] = p; return writeJSON(PROJECTS_KEY, all); },
    remove(id) { const all = projects.all(); delete all[id]; writeJSON(PROJECTS_KEY, all); },
  };

  const settings = {
    get() { return Object.assign({}, DEFAULT_SETTINGS, readJSON(SETTINGS_KEY, {})); },
    set(s) { writeJSON(SETTINGS_KEY, s); },
  };

  // Minimal IndexedDB key/value store
  let dbPromise = null;
  function db() {
    if (!dbPromise) {
      dbPromise = new Promise((resolve, reject) => {
        const req = indexedDB.open("pvdsyst", 1);
        req.onupgradeneeded = () => req.result.createObjectStore("blobs");
        req.onsuccess = () => resolve(req.result);
        req.onerror = () => reject(req.error);
      });
    }
    return dbPromise;
  }
  const blobs = {
    async get(key) {
      try {
        const d = await db();
        return await new Promise((res, rej) => { const r = d.transaction("blobs").objectStore("blobs").get(key); r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error); });
      } catch (e) { return undefined; }
    },
    async set(key, value) {
      try {
        const d = await db();
        await new Promise((res, rej) => { const t = d.transaction("blobs", "readwrite"); t.objectStore("blobs").put(value, key); t.oncomplete = res; t.onerror = () => rej(t.error); });
      } catch (e) { /* storage full or private mode: run without cache */ }
    },
    async clear() {
      try {
        const d = await db();
        await new Promise((res, rej) => { const t = d.transaction("blobs", "readwrite"); t.objectStore("blobs").clear(); t.oncomplete = res; t.onerror = () => rej(t.error); });
      } catch (e) { }
    },
  };

  return { projects, settings, blobs };
})();
