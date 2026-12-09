// History page: fire-days by season, month and district.
"use strict";

(async () => {
  await AG.init();
  const esc = AG.esc;
  let h;
  try { h = await AG.getJSON("/api/v1/history"); } catch (err) {
    document.querySelector("main").insertAdjacentHTML("afterbegin", `<p class="error-text">Could not load history: ${esc(err.message)}</p>`);
    return;
  }
  const css = getComputedStyle(document.documentElement);
  const ACCENT = css.getPropertyValue("--accent").trim() || "#b4441b";
  const MUTED = css.getPropertyValue("--muted").trim() || "#5d655f";
  const LINE = css.getPropertyValue("--line").trim() || "#d9d6cc";
  if (window.Chart) { Chart.defaults.color = MUTED; Chart.defaults.borderColor = LINE; }

  const seasons = h.seasons;
  const partial = new Set(h.partial_seasons);
  const short = (s) => `${s - 1}-${String(s).slice(2)}${partial.has(s) ? "*" : ""}`;
  document.getElementById("partialNote").textContent = partial.size
    ? `* ${[...partial].map((s) => s - 1 + "-" + String(s).slice(2)).join(", ")}: April to June only (fire data starts 1 April 2018).` : "";
  document.getElementById("repeatNote").textContent =
    `${h.repeat_cells.toLocaleString()} forest cells burned in ${h.repeat_min_seasons} or more seasons (shown outlined on the map).`;

  const districts = Object.keys(h.by_district_season).sort();
  const distSel = document.getElementById("district");
  districts.forEach((d) => distSel.insertAdjacentHTML("beforeend", `<option>${esc(d)}</option>`));

  // table: district x season
  const head = `<tr><th>District</th>${seasons.map((s) => `<th>${short(s)}</th>`).join("")}<th>Total</th></tr>`;
  const rows = districts.map((d) => {
    const v = seasons.map((s) => h.by_district_season[d][String(s)] || 0);
    return `<tr><td>${esc(d)}</td>${v.map((x) => `<td>${x.toLocaleString()}</td>`).join("")}<td><strong>${v.reduce((a, b) => a + b, 0).toLocaleString()}</strong></td></tr>`;
  }).join("");
  const tot = seasons.map((s) => h.by_season[String(s)] || 0);
  document.getElementById("districtTable").innerHTML = head + rows +
    `<tr><th>Uttarakhand</th>${tot.map((x) => `<th>${x.toLocaleString()}</th>`).join("")}<th>${h.total.toLocaleString()}</th></tr>`;

  // charts (skipped with a note if Chart.js could not load, e.g. no internet)
  if (!window.Chart) {
    document.querySelectorAll("canvas").forEach((c) => c.replaceWith(Object.assign(document.createElement("p"),
      { className: "muted", textContent: "Charts need an internet connection (Chart.js). The table below has the same numbers." })));
  }
  let seasonChart, monthChart;
  function showDistrict() {
    const d = distSel.value;
    const vals = seasons.map((s) => (d ? h.by_district_season[d][String(s)] : h.by_season[String(s)]) || 0);
    const total = vals.reduce((a, b) => a + b, 0);
    let worst = 0;
    vals.forEach((v, i) => { if (!partial.has(seasons[i]) && v > vals[worst]) worst = i; });
    document.getElementById("statTotal").textContent = total.toLocaleString();
    document.getElementById("statWorst").textContent = `${short(seasons[worst])}: ${vals[worst].toLocaleString()}`;
    if (!window.Chart) return;
    if (seasonChart) seasonChart.destroy();
    seasonChart = new Chart(document.getElementById("bySeason"), {
      type: "bar",
      data: { labels: seasons.map(short), datasets: [{ label: d || "Uttarakhand", data: vals, backgroundColor: ACCENT }] },
      options: { plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true, title: { display: true, text: "forest fire-days" } } } },
    });
  }
  const MONTHS = [11, 12, 1, 2, 3, 4, 5, 6];
  const NAMES = { 11: "Nov", 12: "Dec", 1: "Jan", 2: "Feb", 3: "Mar", 4: "Apr", 5: "May", 6: "Jun" };
  const seasonSel = document.getElementById("season");
  seasonSel.innerHTML = seasons.slice().reverse().map((s) => `<option value="${s}">${short(s)}</option>`).join("");
  function showMonths() {
    if (!window.Chart) return;
    const s = Number(seasonSel.value);
    const vals = MONTHS.map((m) => h.by_season_month[`${s}-${String(m).padStart(2, "0")}`] || 0);
    if (monthChart) monthChart.destroy();
    monthChart = new Chart(document.getElementById("byMonth"), {
      type: "bar",
      data: { labels: MONTHS.map((m) => NAMES[m]), datasets: [{ data: vals, backgroundColor: ACCENT }] },
      options: { plugins: { legend: { display: false } }, scales: { y: { beginAtZero: true } } },
    });
  }
  distSel.onchange = showDistrict;
  seasonSel.onchange = showMonths;
  showDistrict();
  showMonths();
})();
