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

  const CITIES = [
    ["Providence, RI", 41.824, -71.413], ["Boston, MA", 42.360, -71.059], ["New York, NY", 40.713, -74.006],
    ["Philadelphia, PA", 39.953, -75.165], ["Washington, DC", 38.907, -77.037], ["Atlanta, GA", 33.749, -84.388],
    ["Miami, FL", 25.762, -80.192], ["Chicago, IL", 41.878, -87.630], ["Minneapolis, MN", 44.978, -93.265],
    ["Houston, TX", 29.760, -95.370], ["Austin, TX", 30.267, -97.743], ["Denver, CO", 39.739, -104.990],
    ["Albuquerque, NM", 35.084, -106.650], ["Phoenix, AZ", 33.448, -112.074], ["Las Vegas, NV", 36.170, -115.140],
    ["Salt Lake City, UT", 40.761, -111.891], ["Los Angeles, CA", 34.052, -118.244], ["San Francisco, CA", 37.775, -122.419],
    ["Seattle, WA", 47.606, -122.332], ["Portland, OR", 45.515, -122.679],
  ];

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
    svg.addEventListener("click", evt => { const p = toSvg(evt); const [lon, lat] = unproject(p.x, p.y); onPick(lat, lon); });
    svg.addEventListener("mousemove", evt => { const p = toSvg(evt); const [lon, lat] = unproject(p.x, p.y); onHover && onHover(lat, lon); });

    container.appendChild(svg);
    const legend = document.createElement("div");
    legend.className = "map-legend";
    legend.textContent = "Albers equal-area · lower 48 · click to place the array";
    container.appendChild(legend);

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

  return { build, project, unproject, CITIES };
})();
