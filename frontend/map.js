// Map page: fire history cells, repeat-fire cells, latest detections, districts, villages, field reports.
"use strict";

(async () => {
  await AG.init();
  const esc = AG.esc;
  const RAMP = ["#fff3b0", "#ffd166", "#f8961e", "#e4572e", "#b5179e", "#5a0b4d"];   // light = few fires, dark = many
  const ramp = document.getElementById("ramp");
  ramp.innerHTML = RAMP.map((c) => `<span style="background:${c}"></span>`).join("");

  const map = L.map("map", { preferCanvas: true, zoomControl: true }).setView([30.1, 79.2], 8);
  L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 17,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
  }).addTo(map);
  const canvas = L.canvas({ padding: 0.3 });

  let cellsData, districtsGJ, layers = {};
  try {
    [cellsData, districtsGJ] = await Promise.all([AG.getJSON("/api/v1/layers/cells"), AG.getJSON("/api/v1/layers/districts")]);
  } catch (err) {
    document.getElementById("summary").textContent = "Could not load map data: " + err.message;
    return;
  }
  const seasons = cellsData.seasons;
  const partial = new Set((AG.meta && AG.meta.partial_seasons) || []);
  const hist = await AG.getJSON("/api/v1/history").catch(() => null);
  const repeatMin = hist ? hist.repeat_min_seasons : 3;
  document.getElementById("repeatMin").textContent = repeatMin;
  if (hist) hist.partial_seasons.forEach((s) => partial.add(s));

  // controls
  const seasonSel = document.getElementById("season");
  const label = (s) => `Season ${s - 1}-${String(s).slice(2)} (Nov-Jun)${partial.has(s) ? ", Apr-Jun only" : ""}`;
  seasonSel.innerHTML = `<option value="all">All seasons ${seasons[0]}-${seasons[seasons.length - 1]}</option>` +
    seasons.slice().reverse().map((s) => `<option value="${s}">${label(s)}</option>`).join("");
  const distSel = document.getElementById("district");
  cellsData.districts.forEach((d) => distSel.insertAdjacentHTML("beforeend", `<option>${esc(d)}</option>`));

  // districts layer
  layers.districts = L.geoJSON(districtsGJ, {
    style: { color: "#2f5d43", weight: 1.5, fill: false },
    onEachFeature: (f, l) => l.bindTooltip(`${f.properties.district} (${f.properties.division})`, { sticky: true }),
  }).addTo(map);

  // fire history cells
  layers.history = L.layerGroup().addTo(map);
  layers.repeat = L.layerGroup();             // off at first: 13,000 outlines hide the colours at state scale
  function colour(n, max) {
    if (n <= 0) return null;
    const i = Math.min(RAMP.length - 1, Math.floor((Math.log(n) / Math.log(max + 1)) * RAMP.length));
    return RAMP[i];
  }
  function drawCells() {
    layers.history.clearLayers();
    layers.repeat.clearLayers();
    const s = seasonSel.value;
    const si = s === "all" ? -1 : seasons.indexOf(Number(s));
    const dname = distSel.value;
    const di = dname ? cellsData.districts.indexOf(dname) : -1;
    const rows = [];
    let total = 0, cells = 0, max = 1;
    for (const c of cellsData.cells) {
      if (di >= 0 && c[1] !== di) continue;
      const n = si < 0 ? c[3].reduce((a, b) => a + b, 0) : c[3][si];
      const burnedSeasons = c[3].filter((x) => x > 0).length;
      rows.push([c, n, burnedSeasons]);
      if (n > 0) { total += n; cells += 1; max = Math.max(max, n); }
    }
    const scale = document.getElementById("rampScale");
    scale.innerHTML = `<span>1</span><span>${max}</span>`;
    for (const [c, n, burned] of rows) {
      const ll = [[c[2][1], c[2][0]], [c[2][3], c[2][2]], [c[2][5], c[2][4]], [c[2][7], c[2][6]]];
      if (n > 0) {
        const poly = L.polygon(ll, { renderer: canvas, stroke: false, fillColor: colour(n, max), fillOpacity: 0.8 });
        poly.on("click", () => {
          const rowsHtml = seasons.map((x, i) => `<tr><td>${label(x)}</td><td>${c[3][i]}</td></tr>`).join("");
          poly.bindPopup(`<strong>1 km cell ${c[0]}</strong><br>${esc(cellsData.districts[c[1]])} district<br>
            Burned in ${burned} of ${seasons.length} seasons<table>${rowsHtml}</table>`).openPopup();
        });
        layers.history.addLayer(poly);
      }
      if (burned >= repeatMin && (si < 0 || n > 0)) {
        layers.repeat.addLayer(L.polygon(ll, { renderer: canvas, color: "#7a1f9e", weight: 1.2, fill: false, interactive: false }));
      }
    }
    const what = si < 0 ? "all seasons" : label(Number(s));
    document.getElementById("summary").textContent =
      `${total.toLocaleString()} forest fire-days in ${cells.toLocaleString()} cells (${what}${dname ? ", " + dname : ""}).`;
  }
  seasonSel.onchange = drawCells;
  distSel.onchange = () => {
    drawCells();
    const f = districtsGJ.features.find((x) => x.properties.district === distSel.value);
    map.fitBounds(f ? L.geoJSON(f).getBounds() : layers.districts.getBounds());
  };
  drawCells();
  map.fitBounds(layers.districts.getBounds());

  // layer checkboxes
  const list = [
    ["history", "Fire history (1 km cells)", true],
    ["repeat", "Repeat-fire cells (outlined)", false],
    ["detections", "Latest satellite detections", true],
    ["reports", AG.session() ? "Field reports (last 60 days)" : "Field reports (sign in to see)", true],
    ["districts", "District boundaries", true],
    ["villages", "Villages and towns (zoom in)", true],
  ];
  document.getElementById("layerList").innerHTML = list.map(([k, t, on]) =>
    `<div><input type="checkbox" id="lyr-${k}" ${on ? "checked" : ""}> <label for="lyr-${k}" style="display:inline;font-weight:400">${t}</label></div>`).join("");
  list.forEach(([k]) => {
    if (k === "villages") return;
    document.getElementById("lyr-" + k).onchange = (e) => (e.target.checked ? map.addLayer(layers[k]) : map.removeLayer(layers[k]));
  });

  // latest detections
  layers.detections = L.layerGroup().addTo(map);
  AG.getJSON("/api/v1/layers/detections").then((d) => {
    document.getElementById("detWindow").textContent = `${d.from} to ${d.to}, not live`;
    d.detections.forEach((x, i) => {
      const ref = `${x.satellite}-${x.date}-${x.time_utc}-${x.lat}-${x.lon}`;
      L.circleMarker([x.lat, x.lon], { renderer: canvas, radius: 5, color: "#fff", weight: 1, fillColor: "#ff2d00", fillOpacity: 0.95 })
        .bindPopup(`<strong>Satellite detection</strong><br>${x.date}, ${x.time_utc.slice(0, 2)}:${x.time_utc.slice(2)} UTC<br>
          ${esc(x.satellite.toUpperCase())}, confidence ${esc(x.confidence)}, fire power ${x.frp_mw} MW<br>
          ${x.forest ? "In a forest cell" : "Outside the forest cells"}<br>
          <a href="reports.html?det=${encodeURIComponent(ref)}&lat=${x.lat}&lon=${x.lon}">Confirm or reject on the ground</a>`)
        .addTo(layers.detections);
    });
  }).catch(() => {});

  // villages: shown only when zoomed in
  layers.villages = L.layerGroup();
  AG.getJSON("/api/v1/layers/villages").then((v) => {
    v.villages.forEach((p) => L.circleMarker([p.lat, p.lon], { renderer: canvas, radius: 3, color: "#555", weight: 1, fillColor: "#555", fillOpacity: 0.8 })
      .bindTooltip(`${esc(p.name)} (${p.type})`).addTo(layers.villages));
    const sync = () => {
      const on = document.getElementById("lyr-villages").checked && map.getZoom() >= 11;
      on ? map.addLayer(layers.villages) : map.removeLayer(layers.villages);
    };
    map.on("zoomend", sync);
    document.getElementById("lyr-villages").addEventListener("change", sync);
  }).catch(() => {});

  // field reports (signed-in users)
  layers.reports = L.layerGroup().addTo(map);
  if (AG.session()) {
    AG.getJSON("/api/v1/reports?days=60").then((r) => r.reports.forEach((x) =>
      L.circleMarker([x.lat, x.lon], { radius: 6, color: "#fff", weight: 1.5, fillColor: "#1f6feb", fillOpacity: 1 })
        .bindPopup(`<strong>Field report #${x.id}</strong> <span class="status ${esc(x.status)}">${esc(x.status)}</span><br>
          ${esc(x.fire_time.replace("T", " "))} IST · ${esc(x.district)}<br>Size: ${esc(x.size_class)}<br>
          ${x.note ? esc(x.note) + "<br>" : ""}by ${esc(x.reporter)} · <a href="reports.html#r${x.id}">open</a>`)
        .addTo(layers.reports))).catch(() => {});
  }

})();
