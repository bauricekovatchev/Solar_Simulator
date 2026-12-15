// PVDsyst - US map location picker
// Draws the lower-48 states (Albers equal-area conic, see build/build_map.py) and converts clicks to lat/lon.

const PVDMap = (() => {
  const P = US_MAP_PROJECTION;
  const rad = Math.PI / 180;
  const n = (Math.sin(P.phi1 * rad) + Math.sin(P.phi2 * rad)) / 2;
  const C = Math.cos(P.phi1 * rad) ** 2 + 2 * n * Math.sin(P.phi1 * rad);
  const rho0 = Math.sqrt(C - 2 * n * Math.sin(P.phi0 * rad)) / n;

  // lon/lat (deg) -> SVG x/y
  function project(lon, lat) {
    const rho = Math.sqrt(C - 2 * n * Math.sin(lat * rad)) / n;
    const theta = n * (lon - P.lam0) * rad;
    return [P.tx + P.scale * rho * Math.sin(theta), P.ty - P.scale * (rho0 - rho * Math.cos(theta))];
  }

  // SVG x/y -> lon/lat (deg), inverse Albers
  function unproject(X, Y) {
    const x = (X - P.tx) / P.scale;
    const y = (P.ty - Y) / P.scale;
    const rho = Math.sign(n) * Math.sqrt(x * x + (rho0 - y) ** 2);
    const theta = Math.atan2(x, rho0 - y);
    const lat = Math.asin((C - (rho * n) ** 2) / (2 * n)) / rad;
    const lon = P.lam0 + theta / n / rad;
    return [lon, lat];
  }

  // Muted "atlas" colours, assigned by state id so neighbours usually differ
  const FILLS = ["#e9d9a6", "#cfe0b4", "#f0c9a8", "#d7c8e3", "#bfe0dc", "#f3e0b9"];

  // State capitals of the lower 48 (name, lat, lon)
  const CITIES = [
    ["Montgomery, AL", 32.377, -86.300], ["Phoenix, AZ", 33.448, -112.074], ["Little Rock, AR", 34.746, -92.289],
    ["Sacramento, CA", 38.576, -121.494], ["Denver, CO", 39.739, -104.990], ["Hartford, CT", 41.764, -72.682],
    ["Dover, DE", 39.158, -75.524], ["Tallahassee, FL", 30.438, -84.281], ["Atlanta, GA", 33.749, -84.388],
    ["Boise, ID", 43.615, -116.202], ["Springfield, IL", 39.798, -89.654], ["Indianapolis, IN", 39.768, -86.158],
    ["Des Moines, IA", 41.587, -93.625], ["Topeka, KS", 39.048, -95.678], ["Frankfort, KY", 38.200, -84.873],
    ["Baton Rouge, LA", 30.451, -91.187], ["Augusta, ME", 44.311, -69.780], ["Annapolis, MD", 38.978, -76.492],
    ["Boston, MA", 42.360, -71.058], ["Lansing, MI", 42.733, -84.556], ["Saint Paul, MN", 44.954, -93.090],
    ["Jackson, MS", 32.299, -90.185], ["Jefferson City, MO", 38.577, -92.173], ["Helena, MT", 46.589, -112.039],
    ["Lincoln, NE", 40.814, -96.703], ["Carson City, NV", 39.164, -119.767], ["Concord, NH", 43.208, -71.538],
    ["Trenton, NJ", 40.221, -74.756], ["Santa Fe, NM", 35.687, -105.938], ["Albany, NY", 42.653, -73.757],
    ["Raleigh, NC", 35.780, -78.639], ["Bismarck, ND", 46.808, -100.784], ["Columbus, OH", 39.961, -82.999],
    ["Oklahoma City, OK", 35.468, -97.516], ["Salem, OR", 44.943, -123.035], ["Harrisburg, PA", 40.264, -76.884],
    ["Providence, RI", 41.824, -71.413], ["Columbia, SC", 34.000, -81.035], ["Pierre, SD", 44.368, -100.351],
    ["Nashville, TN", 36.163, -86.781], ["Austin, TX", 30.267, -97.743], ["Salt Lake City, UT", 40.761, -111.891],
    ["Montpelier, VT", 44.260, -72.576], ["Richmond, VA", 37.541, -77.436], ["Olympia, WA", 47.038, -122.900],
    ["Charleston, WV", 38.350, -81.633], ["Madison, WI", 43.073, -89.401], ["Cheyenne, WY", 41.140, -104.820],
  ];

  // Rough lower-48 bounds (the map and the NSRDB request both assume the contiguous US)
  function inLower48(lat, lon) { return lat >= 24.3 && lat <= 49.5 && lon >= -125.0 && lon <= -66.8; }

  function build(container, onPick, onHover) {
    const svgNS = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(svgNS, "svg");
    svg.setAttribute("viewBox", "0 0 920 560");

    // Graticule every 5 degrees
    const grat = document.createElementNS(svgNS, "path");
    let d = "";
    for (let lon = -130; lon <= -60; lon += 5) {
      for (let lat = 20; lat <= 52; lat += 1) { const [x, y] = project(lon, lat); d += (lat === 20 ? "M" : "L") + x.toFixed(1) + "," + y.toFixed(1); }
    }
    for (let lat = 20; lat <= 50; lat += 5) {
      for (let lon = -130; lon <= -60; lon += 1) { const [x, y] = project(lon, lat); d += (lon === -130 ? "M" : "L") + x.toFixed(1) + "," + y.toFixed(1); }
    }
    grat.setAttribute("d", d); grat.setAttribute("class", "graticule");
    svg.appendChild(grat);

    US_STATES.forEach(s => {
      const p = document.createElementNS(svgNS, "path");
      p.setAttribute("d", s.d);
      p.setAttribute("class", "state");
      p.setAttribute("fill", FILLS[parseInt(s.id, 10) % FILLS.length]);
      const t = document.createElementNS(svgNS, "title"); t.textContent = s.name; p.appendChild(t);
      svg.appendChild(p);
    });

    // City dots
    CITIES.forEach(([name, lat, lon]) => {
      const [x, y] = project(lon, lat);
      const c = document.createElementNS(svgNS, "circle");
      c.setAttribute("cx", x); c.setAttribute("cy", y); c.setAttribute("r", 2.2);
      c.setAttribute("fill", "#333"); c.setAttribute("pointer-events", "none");
      svg.appendChild(c);
    });

    // Marker: crosshair + sun dot
    const marker = document.createElementNS(svgNS, "g");
    marker.innerHTML = '<line x1="-14" y1="0" x2="14" y2="0" stroke="#8c1d18" stroke-width="1.5"/>' +
      '<line x1="0" y1="-14" x2="0" y2="14" stroke="#8c1d18" stroke-width="1.5"/>' +
      '<circle r="6" fill="#e8a317" stroke="#8c1d18" stroke-width="2"/>' +
      '<text x="10" y="-9" font-family="Consolas,monospace" font-size="12" fill="#5e120f" stroke="#fff" stroke-width="3" paint-order="stroke"></text>';
    marker.setAttribute("pointer-events", "none");
    svg.appendChild(marker);

    function toSvg(evt) {
      const pt = svg.createSVGPoint(); pt.x = evt.clientX; pt.y = evt.clientY;
      return pt.matrixTransform(svg.getScreenCTM().inverse());
    }
    svg.addEventListener("click", evt => {
      if (!evt.target.classList || !evt.target.classList.contains("state")) return;   // ignore clicks on water / Canada / Mexico
      const p = toSvg(evt); const [lon, lat] = unproject(p.x, p.y); onPick(lat, lon);
    });
    svg.addEventListener("mousemove", evt => { const p = toSvg(evt); const [lon, lat] = unproject(p.x, p.y); onHover && onHover(lat, lon); });

    container.appendChild(svg);
    return {
      setMarker(lat, lon, label) {
        const [x, y] = project(lon, lat);
        const visible = x > -20 && x < 940 && y > -20 && y < 580;
        marker.setAttribute("transform", `translate(${x},${y})`);
        marker.style.display = visible ? "" : "none";
        const txt = marker.querySelector("text");
        txt.textContent = label || "";
        const flip = x > 700;
        txt.setAttribute("x", flip ? -10 : 10); txt.setAttribute("text-anchor", flip ? "end" : "start");
        return visible;
      },
    };
  }

  return { build, project, unproject, CITIES, inLower48 };
})();
