// Field reports page: send a report, list reports, officials review them.
"use strict";

(async () => {
  await AG.init();
  const esc = AG.esc;
  const s = AG.session();
  if (!s) { document.getElementById("signedOut").hidden = false; return; }
  document.getElementById("signedIn").hidden = false;
  const canReport = ["field_staff", "official", "authority"].includes(s.role);
  const canReview = ["official", "authority"].includes(s.role);
  if (!canReport) { document.getElementById("reportForm").hidden = true; document.getElementById("cannotReport").hidden = false; }

  // default time: now, local
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const local = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
  const ft = document.getElementById("fire_time");
  ft.value = local(now);
  ft.max = local(now);
  ft.min = local(new Date(now.getTime() - 30 * 86400e3));

  // map for picking the location
  const latIn = document.getElementById("lat"), lonIn = document.getElementById("lon");
  let pickMap, marker;
  if (canReport) {
    pickMap = L.map("pickMap").setView([30.1, 79.2], 7);
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 17,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors' }).addTo(pickMap);
    AG.getJSON("/api/v1/layers/districts").then((g) => L.geoJSON(g, { style: { color: "#2f5d43", weight: 1, fill: false }, interactive: false }).addTo(pickMap)).catch(() => {});
    const place = (lat, lon, zoom) => {
      latIn.value = lat.toFixed(5); lonIn.value = lon.toFixed(5);
      marker ? marker.setLatLng([lat, lon]) : (marker = L.marker([lat, lon]).addTo(pickMap));
      if (zoom) pickMap.setView([lat, lon], zoom);
    };
    pickMap.on("click", (e) => place(e.latlng.lat, e.latlng.lng));
    const typed = () => { const a = parseFloat(latIn.value), b = parseFloat(lonIn.value); if (isFinite(a) && isFinite(b)) place(a, b, 11); };
    latIn.onchange = typed; lonIn.onchange = typed;
    document.getElementById("useGps").onclick = () => {
      if (!navigator.geolocation) return;
      navigator.geolocation.getCurrentPosition((p) => place(p.coords.latitude, p.coords.longitude, 13),
        () => { document.getElementById("formMsg").textContent = "Location not available."; });
    };

    // coming from a satellite detection on the map
    const q = new URLSearchParams(location.search);
    if (q.get("det")) {
      const box = document.getElementById("detBox");
      box.hidden = false;
      box.innerHTML = `<strong>Checking satellite detection</strong><br><span class="muted">${esc(q.get("det"))}</span>
        <label for="verdict">What did you find?</label>
        <select id="verdict"><option value="confirmed">Fire confirmed</option><option value="not a fire">Not a fire</option></select>`;
      place(parseFloat(q.get("lat")), parseFloat(q.get("lon")), 12);
    }

    document.getElementById("reportForm").onsubmit = async (e) => {
      e.preventDefault();
      const msg = document.getElementById("formMsg");
      const fd = new FormData();
      fd.append("lat", latIn.value); fd.append("lon", lonIn.value);
      fd.append("fire_time", ft.value); fd.append("size_class", document.getElementById("size_class").value);
      fd.append("note", document.getElementById("note").value);
      const det = q.get("det");
      if (det) { fd.append("detection_ref", det); fd.append("detection_verdict", document.getElementById("verdict").value); }
      const photo = document.getElementById("photo").files[0];
      if (photo) {
        if (photo.size > 5 * 1024 * 1024) { msg.textContent = "The photo is larger than 5 MB."; return; }
        fd.append("photo", photo);
      }
      if (!latIn.value || !lonIn.value) { msg.textContent = "Choose a location first."; return; }
      msg.textContent = "Sending…";
      try {
        const r = await (await AG.api("/api/v1/reports", { method: "POST", body: fd })).json();
        msg.innerHTML = `<span class="ok-text">Report #${r.id} saved (${esc(r.district)}).</span>`;
        e.target.reset(); ft.value = local(new Date());
        if (det) history.replaceState(null, "", "reports.html");
        loadList();
      } catch (err) { msg.innerHTML = `<span class="error-text">${esc(err.message)}</span>`; }
    };
  }

  // list
  const filter = document.getElementById("filterDistrict");
  AG.getJSON("/api/v1/layers/districts").then((g) => g.features.map((f) => f.properties.district).sort()
    .forEach((d) => filter.insertAdjacentHTML("beforeend", `<option>${esc(d)}</option>`))).catch(() => {});
  filter.onchange = loadList;

  async function loadList() {
    const box = document.getElementById("reportList");
    try {
      const d = filter.value ? "?district=" + encodeURIComponent(filter.value) : "";
      const { reports } = await AG.getJSON("/api/v1/reports" + d);
      if (!reports.length) { box.innerHTML = `<p class="muted">No reports yet.</p>`; return; }
      box.innerHTML = reports.map((r) => `
        <article class="report" id="r${r.id}">
          <div><strong>#${r.id}</strong> · ${esc(r.fire_time.replace("T", " "))} IST · ${esc(r.district)}
            <span class="status ${esc(r.status)}">${esc(r.status)}</span></div>
          <div>${esc(r.size_class)} · ${r.lat.toFixed(4)}, ${r.lon.toFixed(4)} · by ${esc(r.reporter)}</div>
          ${r.detection_ref ? `<div>Satellite detection: <strong>${esc(r.detection_verdict)}</strong></div>` : ""}
          ${r.note ? `<div>${esc(r.note)}</div>` : ""}
          ${r.photo_url ? `<button type="button" class="link" data-photo="${r.id}">Show photo</button>` : ""}
          ${r.reviewed_by ? `<div class="muted">Reviewed by ${esc(r.reviewed_by)}${r.review_note ? ": " + esc(r.review_note) : ""}</div>` : ""}
          ${canReview && r.status === "new" ? `<div style="margin-top:.3rem">
            <input placeholder="review note" data-note="${r.id}" size="24" aria-label="Review note for report ${r.id}">
            <button type="button" data-review="${r.id}" data-status="checked">Checked</button>
            <button type="button" class="secondary" data-review="${r.id}" data-status="rejected">Reject</button></div>` : ""}
        </article>`).join("");
      if (location.hash) { const el = document.querySelector(location.hash); if (el) el.scrollIntoView(); }
    } catch (err) { box.innerHTML = `<p class="error-text">${esc(err.message)}</p>`; }
  }

  document.getElementById("reportList").addEventListener("click", async (e) => {
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.photo) {
      try {
        const blob = await (await AG.api(`/api/v1/reports/${b.dataset.photo}/photo`)).blob();
        const img = Object.assign(document.createElement("img"), { className: "photo", alt: `Photo for report ${b.dataset.photo}`, src: URL.createObjectURL(blob) });
        b.replaceWith(img);
      } catch (err) { b.textContent = err.message; }
    } else if (b.dataset.review) {
      const note = document.querySelector(`[data-note="${b.dataset.review}"]`).value;
      try {
        await AG.api(`/api/v1/reports/${b.dataset.review}/review`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ status: b.dataset.status, note }) });
        loadList();
      } catch (err) { alert(err.message); }
    }
  });
  loadList();
})();
