// Shared by every page: header with sign-in, data warnings banner, footer, API helper.
"use strict";

const AG = (() => {
  const PAGES = [
    ["index.html", "Map"],
    ["history.html", "History"],
    ["reports.html", "Field reports"],
    ["about.html", "About & limits"],
  ];

  function esc(s) {
    return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function session() {
    try { return JSON.parse(sessionStorage.getItem("agnimarg_session") || "null"); } catch { return null; }
  }
  function setSession(s) {
    try { s ? sessionStorage.setItem("agnimarg_session", JSON.stringify(s)) : sessionStorage.removeItem("agnimarg_session"); } catch { /* storage blocked */ }
  }

  async function api(path, opts = {}) {
    const s = session();
    const headers = Object.assign({}, opts.headers || {});
    if (s && s.token) headers["Authorization"] = "Bearer " + s.token;
    const res = await fetch(path, Object.assign({}, opts, { headers }));
    if (res.status === 401 && s) { setSession(null); renderHeader(); }
    if (!res.ok) {
      let msg = res.status + " " + res.statusText;
      try { const j = await res.json(); if (j.detail) msg = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail); } catch { /* not JSON */ }
      throw new Error(msg);
    }
    return res;
  }
  const getJSON = async (path) => (await api(path)).json();

  function renderHeader() {
    const here = location.pathname.split("/").pop() || "index.html";
    const s = session();
    const nav = PAGES.map(([href, label]) =>
      `<a href="${href}"${href === here ? ' aria-current="page"' : ""}>${label}</a>`).join("");
    const signin = s
      ? `<span class="who">${esc(s.username)} <span class="role">${esc(s.role.replace("_", " "))}</span></span>
         <button type="button" id="signOut" class="link">Sign out</button>`
      : `<form id="signIn" class="signin" autocomplete="on">
           <input name="username" placeholder="username" aria-label="Username" required size="10">
           <input name="password" type="password" placeholder="password" aria-label="Password" required size="12">
           <button type="submit">Sign in</button><span id="signInMsg" class="msg" role="status"></span>
         </form>`;
    document.getElementById("siteHeader").innerHTML =
      `<a class="brand" href="index.html">Agni<span>marg</span></a>
       <nav aria-label="Pages">${nav}</nav>
       <div class="account">${signin}</div>`;
    if (s) {
      document.getElementById("signOut").onclick = () => { setSession(null); location.reload(); };
    } else {
      document.getElementById("signIn").onsubmit = async (e) => {
        e.preventDefault();
        const f = new FormData(e.target);
        const msg = document.getElementById("signInMsg");
        msg.textContent = "…";
        try {
          const res = await fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ username: f.get("username"), password: f.get("password") }) });
          if (!res.ok) throw new Error("Wrong username or password");
          setSession(await res.json());
          location.reload();
        } catch (err) { msg.textContent = err.message; }
      };
    }
  }

  async function renderBanner() {
    const el = document.getElementById("banner");
    try {
      const m = await getJSON("/api/v1/meta");
      AG.meta = m;
      el.innerHTML = m.warnings.map((w) => `<p>${esc(w)}</p>`).join("");
      el.hidden = m.warnings.length === 0;
      const d = document.getElementById("dataDates");
      if (d) d.textContent = `Fire data ${m.labels_from} to ${m.labels_to} · weather to ${m.weather_to} · model ${m.model_version || "none"}`;
      return m;
    } catch (err) {
      el.innerHTML = `<p>Map data is not available: ${esc(err.message)}</p>`;
      el.hidden = false;
      el.classList.add("error");
      return null;
    }
  }

  function renderFooter() {
    document.getElementById("siteFooter").innerHTML =
      `<p><strong>Decision support for officials, not an instruction to the public.</strong>
       Satellite detections miss small fires and fires under cloud or canopy.
       <a href="about.html">About &amp; limits</a></p>
       <p id="dataDates" class="muted"></p>`;
  }

  function init() {
    renderHeader();
    renderFooter();
    return renderBanner();
  }

  return { init, api, getJSON, esc, session, meta: null };
})();
