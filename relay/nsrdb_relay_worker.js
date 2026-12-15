// PVDsyst - NSRDB relay (Cloudflare Worker)
//
// Browsers may not read NSRDB downloads directly from another website (the API sends no CORS header).
// This Worker fetches the file server-side and returns it with the header the browser needs.
// The NSRDB API key and e-mail are stored as Worker secrets, so they are not in the public website.
//
// Request:  GET https://<worker>.workers.dev/?dataset=tmy&lat=41.82&lon=-71.41
//           GET https://<worker>.workers.dev/?dataset=year&year=2022&lat=41.82&lon=-71.41
// Secrets:  NSRDB_API_KEY, NSRDB_EMAIL   (Worker > Settings > Variables and Secrets)

const ALLOWED_ORIGINS = [
  "https://bauricekovatchev.github.io",
  "http://localhost:8000",
  "http://127.0.0.1:8000",
];
const UPSTREAM = "https://developer.nlr.gov/api/nsrdb/v2/solar/";
const ENDPOINTS = {
  tmy: "nsrdb-GOES-tmy-v4-0-0-download.csv",
  year: "nsrdb-GOES-aggregated-v4-0-0-download.csv",
};

export default {
  async fetch(request, env) {
    const origin = request.headers.get("Origin") || "";
    const cors = {
      "Access-Control-Allow-Origin": ALLOWED_ORIGINS.includes(origin) ? origin : ALLOWED_ORIGINS[0],
      "Access-Control-Allow-Methods": "GET, OPTIONS",
      "Vary": "Origin",
    };
    if (request.method === "OPTIONS") return new Response(null, { headers: cors });

    // Read and check the query
    const q = new URL(request.url).searchParams;
    const dataset = q.get("dataset") === "year" ? "year" : "tmy";
    const lat = parseFloat(q.get("lat"));
    const lon = parseFloat(q.get("lon"));
    const year = parseInt(q.get("year"), 10);
    if (!(Math.abs(lat) <= 90 && Math.abs(lon) <= 180)) {
      return new Response("lat and lon are required", { status: 400, headers: cors });
    }
    if (dataset === "year" && !(year >= 1998 && year <= 2030)) {
      return new Response("year must be 1998-2030", { status: 400, headers: cors });
    }

    // Forward to NSRDB with the secret key
    const params = new URLSearchParams({
      api_key: env.NSRDB_API_KEY,
      email: env.NSRDB_EMAIL,
      wkt: `POINT(${lon.toFixed(4)} ${lat.toFixed(4)})`,
      names: dataset === "year" ? String(year) : "tmy",
      interval: "60",
      utc: "false",
      leap_day: "false",
      attributes: "air_temperature,dhi,dni,ghi,wind_speed",
      full_name: "PVDsyst user",
      affiliation: "PVDsyst",
      reason: "research",
      mailing_list: "false",
    });
    const upstream = await fetch(UPSTREAM + ENDPOINTS[dataset] + "?" + params, {
      cf: { cacheTtl: 86400, cacheEverything: true },   // repeat requests for the same point come from Cloudflare's cache
    });
    const body = await upstream.text();
    return new Response(body, {
      status: upstream.status,
      headers: { ...cors, "Content-Type": upstream.headers.get("Content-Type") || "text/csv", "Cache-Control": "public, max-age=86400" },
    });
  },
};
