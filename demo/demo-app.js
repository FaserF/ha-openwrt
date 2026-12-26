const state = {
  fixture: null,
  mock: null,
  tab: "overview",
  band: "all",
  clientQ: "",
  leases: [
    { name: "nas-storage", mac: "02:42:ac:11:00:10", ip: "192.0.2.10", active: true },
    { name: "workstation-pro", mac: "02:42:ac:11:00:11", ip: "192.0.2.11", active: true },
    { name: "ha-server", mac: "02:42:ac:11:00:12", ip: "192.0.2.12", active: true },
  ],
  dns: [
    { type: "A", name: "ha.home.arpa", value: "192.0.2.12" },
    { type: "A", name: "nas.home.arpa", value: "192.0.2.10" },
    { type: "CNAME", name: "gateway.home.arpa", value: "gw-main.lan" },
  ],
  fwInstalled: false,
  panelMounted: false,
};

const $ = (s) => document.querySelector(s);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const notify = (msg) => {
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = msg;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2200);
};
const pingApi = (path, body) => fetch(`/api/demo/openwrt/${path}`, { method: "POST", body: JSON.stringify(body || {}) }).catch(() => {});

function resolveTheme() {
  try {
    const stored = localStorage.getItem("faserf-theme") || localStorage.getItem("faserf-demo-theme");
    if (stored === "dark" || stored === "light") return stored;
  } catch {}
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function setTheme(next, persist = true) {
  const theme = next === "dark" ? "dark" : "light";
  document.documentElement.setAttribute("data-faserf-theme", theme);
  $("#theme-toggle").textContent = `Theme: ${theme === "dark" ? "Dark" : "Light"}`;
  if (persist) {
    try {
      localStorage.setItem("faserf-theme", theme);
      localStorage.setItem("faserf-demo-theme", theme);
    } catch {}
  }
}

function renderOverview() {
  const snap = state.mock.hass.states;
  const xray = state.fixture.ws_responses["openwrt/xray_snapshot"];
  const cpu = snap["sensor.gw_main_cpu_usage"]?.state || "0";
  const down = snap["sensor.gw_main_wan_download"]?.state || "0";
  const up = snap["sensor.gw_main_wan_upload"]?.state || "0";
  const ping = snap["sensor.gw_main_ping_latency"]?.state || "0";
  const conntrack = snap["sensor.gw_main_conntrack"]?.state || "0";
  const fwUpd = !state.fwInstalled && snap["update.ap_office_firmware"]?.state === "on";

  $("#tab-overview").innerHTML = `
    <div class="kpis">
      <div class="kpi"><div class="kpi-lbl">Mesh Routers</div><div class="kpi-val">${xray.routers.length} / ${xray.routers.length}</div><div class="kpi-sub">All nodes online</div></div>
      <div class="kpi"><div class="kpi-lbl">WAN Throughput</div><div class="kpi-val">${down} / ${up}</div><div class="kpi-sub">Mbit/s down / up</div></div>
      <div class="kpi"><div class="kpi-lbl">Ping Latency</div><div class="kpi-val">${ping} ms</div><div class="kpi-sub">Target 198.51.100.1 · 0% loss</div></div>
      <div class="kpi"><div class="kpi-lbl">Conntrack</div><div class="kpi-val">${conntrack}</div><div class="kpi-sub">of 65,536 max entries</div></div>
    </div>
    <div class="grid">
      ${xray.routers.map((r) => {
        const useCpu = r.entry_id === "gw_main" ? Number(cpu) : r.cpu_load;
        return `<article class="card">
          <div class="card-hdr">
            <div><h2>${r.name}</h2><div class="muted">${r.model} · ${r.host} · ${r.firmware}</div></div>
            <span class="pill ok">Online</span>
          </div>
          <div style="margin:10px 0">
            <div class="row"><span class="muted">CPU Load</span><span class="spacer"></span><strong>${useCpu}%</strong></div>
            <div class="bar"><span style="width:${Math.min(100, useCpu)}%"></span></div>
          </div>
          <div style="margin:10px 0">
            <div class="row"><span class="muted">Memory</span><span class="spacer"></span><strong>${r.mem_pct}%</strong></div>
            <div class="bar"><span style="width:${r.mem_pct}%"></span></div>
          </div>
          <div class="row muted" style="margin-top:10px">
            <span>Clients: <strong>${r.client_count}</strong></span>
            <span>Temp: <strong>${r.temperature} °C</strong></span>
            <span>Conntrack: <strong>${r.conntrack_count}</strong></span>
          </div>
        </article>`;
      }).join("")}
    </div>
    <div class="grid">
      <article class="card">
        <div class="card-hdr"><div><h3>Actions &amp; Firmware</h3><p class="muted">Trigger real HA services against the mock runtime.</p></div></div>
        <div class="row" style="margin-top:8px">
          <button id="btn-wol" class="btn primary" type="button">Wake on LAN: Home NAS</button>
          <button id="btn-fw" class="btn ${fwUpd ? "" : "sm"}" type="button" ${fwUpd ? "" : "disabled"}>
            ${fwUpd ? "Install AP Update (24.10.2)" : "Firmware Up to Date (24.10.2)"}
          </button>
        </div>
        <div id="router-card-mount" style="margin-top:14px"></div>
      </article>
      <article class="card">
        <div class="card-hdr"><div><h3>Services &amp; Firewall</h3><p class="muted">Core init.d daemons on Gateway AX6000.</p></div><span class="pill ok">Protected</span></div>
        <div class="row">${xray.services.filter((s) => s.entry_id === "gw_main").map((s) =>
          `<button class="btn sm svc-btn" data-svc="${s.name}" type="button">${s.name}: ${s.running ? "ON" : "OFF"}</button>`).join("")}
        </div>
      </article>
    </div>`;

  $("#btn-wol").onclick = async () => {
    await state.mock.hass.callService("openwrt", "wake_on_lan", { entity_id: "button.gw_main_wake_nas", mac: "02:42:ac:11:00:10" });
    pingApi("wake_on_lan", { mac: "02:42:ac:11:00:10" });
    notify("Magic packet sent to 02:42:ac:11:00:10 (Home NAS)");
  };
  $("#btn-fw").onclick = async () => {
    state.fwInstalled = true;
    await state.mock.hass.callService("update", "install", { entity_id: "update.ap_office_firmware" });
    pingApi("firmware_install", { target: "ap_office", version: "24.10.2" });
    notify("Attended Sysupgrade simulated: ap-office updated to 24.10.2");
    renderOverview();
  };
  document.querySelectorAll(".svc-btn").forEach((btn) => {
    btn.onclick = async () => {
      const svc = btn.dataset.svc;
      const item = xray.services.find((s) => s.entry_id === "gw_main" && s.name === svc);
      if (item) item.running = !item.running;
      await state.mock.hass.callService("openwrt", "manage_service", { service_name: svc, action: item?.running ? "start" : "stop" });
      pingApi("manage_service", { service: svc, running: item?.running });
      notify(`${svc} ${item?.running ? "started" : "stopped"}`);
      renderOverview();
    };
  });
  const cardEl = document.createElement("openwrt-router-card");
  if (customElements.get("openwrt-router-card")) {
    cardEl.setConfig({ title: "Embedded Dashboard Card (openwrt.js)" });
    cardEl.hass = state.mock.hass;
    $("#router-card-mount").appendChild(cardEl);
  }
}

function renderWifi() {
  const switches = ["switch.gw_main_wifi_home_5g", "switch.gw_main_wifi_guest", "switch.gw_main_wifi_iot", "switch.gw_main_adblock"];
  $("#tab-wifi").innerHTML = `<div class="grid">${switches.map((id) => {
    const s = state.mock.hass.states[id];
    const on = s.state === "on";
    return `<article class="card">
      <div class="card-hdr">
        <div><h2>${s.attributes.friendly_name}</h2><div class="muted">${s.attributes.band || "DNS Filter"} ${s.attributes.channel ? `· Ch ${s.attributes.channel}` : ""} ${s.attributes.encryption || ""}</div></div>
        <span class="pill ${on ? "ok" : "err"}">${on ? "Enabled" : "Disabled"}</span>
      </div>
      <div class="row">
        <span class="muted">${s.attributes.blocked_domains ? `${s.attributes.blocked_domains.toLocaleString()} domains blocked` : `Clients: ${s.attributes.clients ?? 0}`}</span>
        <span class="spacer"></span>
        <button class="btn ${on ? "danger" : "primary"} sm toggle-sw" data-id="${id}" type="button">${on ? "Turn Off" : "Turn On"}</button>
      </div>
    </article>`;
  }).join("")}</div>`;
  document.querySelectorAll(".toggle-sw").forEach((b) => {
    b.onclick = async () => {
      await state.mock.hass.callService("switch", "toggle", { entity_id: b.dataset.id });
      pingApi("switch_toggle", { entity_id: b.dataset.id, state: state.mock.hass.states[b.dataset.id].state });
      notify(`${b.dataset.id} → ${state.mock.hass.states[b.dataset.id].state}`);
      renderWifi();
    };
  });
}

function renderClients() {
  const all = state.fixture.ws_responses["openwrt/xray_snapshot"].clients;
  const q = state.clientQ.trim().toLowerCase();
  const rows = all.filter((c) => (state.band === "all" || c.band === state.band) && (!q || `${c.hostname} ${c.ip} ${c.mac} ${c.ssid}`.toLowerCase().includes(q)));
  $("#tab-clients").innerHTML = `<div class="card">
    <div class="row" style="margin-bottom:12px">
      <input id="client-search" type="search" placeholder="Search hostname, IP, MAC..." value="${esc(state.clientQ)}" aria-label="Search clients" />
      <select id="band-filter" aria-label="Filter by band">
        ${["all", "6GHz", "5GHz", "2.4GHz", "wired"].map((b) => `<option value="${b}" ${state.band === b ? "selected" : ""}>${b === "all" ? "All Bands" : b}</option>`).join("")}
      </select>
      <span class="spacer"></span><span class="muted">${rows.length} of ${all.length} clients</span>
    </div>
    <div class="tbl-wrap"><table><thead><tr><th>Hostname</th><th>IP</th><th>MAC</th><th>SSID / Band</th><th>AP</th><th>Signal</th><th>Action</th></tr></thead>
    <tbody>${rows.map((c) => `<tr><td><strong>${c.hostname}</strong></td><td><code>${c.ip}</code></td><td><code>${c.mac}</code></td><td>${c.ssid} (${c.band})</td><td>${c.router_host}</td><td>${c.signal == null ? "Wired" : `${c.signal} dBm`}</td><td><button class="btn sm wol-row" data-mac="${c.mac}" data-host="${c.hostname}" type="button">WoL</button></td></tr>`).join("")}</tbody></table></div>
  </div>`;
  $("#client-search").oninput = (e) => { state.clientQ = e.target.value; renderClients(); };
  $("#band-filter").onchange = (e) => { state.band = e.target.value; renderClients(); };
  document.querySelectorAll(".wol-row").forEach((b) => {
    b.onclick = () => { pingApi("wake_on_lan", { mac: b.dataset.mac }); notify(`WoL sent to ${b.dataset.host}`); };
  });
}

function renderDhcp() {
  $("#tab-dhcp").innerHTML = `<div class="grid">
    <article class="card">
      <div class="card-hdr"><h3>Static DHCP Reservations</h3><span class="pill accent">192.0.2.0/24</span></div>
      <div class="tbl-wrap"><table><thead><tr><th>Name</th><th>MAC</th><th>IP</th><th></th></tr></thead>
      <tbody>${state.leases.map((l, i) => `<tr><td>${esc(l.name)}</td><td><code>${esc(l.mac)}</code></td><td><code>${esc(l.ip)}</code></td><td><button class="btn sm danger rm-lease" data-i="${i}" type="button">Remove</button></td></tr>`).join("")}</tbody></table></div>
      <form id="lease-form" class="row" style="margin-top:10px">
        <input name="name" type="text" placeholder="hostname" required style="width:120px" />
        <input name="mac" type="text" placeholder="02:42:ac:11:00:55" required style="width:155px" />
        <input name="ip" type="text" placeholder="192.0.2.55" required style="width:120px" />
        <button class="btn primary sm" type="submit">Add Lease</button>
      </form>
    </article>
    <article class="card">
      <div class="card-hdr"><h3>Local DNS Records</h3><span class="pill accent">dnsmasq</span></div>
      <div class="tbl-wrap"><table><thead><tr><th>Type</th><th>Name</th><th>Target</th><th></th></tr></thead>
      <tbody>${state.dns.map((r, i) => `<tr><td><span class="pill accent">${esc(r.type)}</span></td><td><code>${esc(r.name)}</code></td><td><code>${esc(r.value)}</code></td><td><button class="btn sm danger rm-dns" data-i="${i}" type="button">Remove</button></td></tr>`).join("")}</tbody></table></div>
      <form id="dns-form" class="row" style="margin-top:10px">
        <select name="type"><option>A</option><option>CNAME</option></select>
        <input name="name" type="text" placeholder="app.home.arpa" required style="width:140px" />
        <input name="value" type="text" placeholder="192.0.2.20" required style="width:130px" />
        <button class="btn primary sm" type="submit">Add Record</button>
      </form>
    </article>
  </div>`;
  $("#lease-form").onsubmit = (e) => { e.preventDefault(); const fd = new FormData(e.target); state.leases.push({ name: fd.get("name"), mac: fd.get("mac"), ip: fd.get("ip"), active: false }); pingApi("set_static_lease", Object.fromEntries(fd)); notify("DHCP lease saved (session)"); renderDhcp(); };
  $("#dns-form").onsubmit = (e) => { e.preventDefault(); const fd = new FormData(e.target); state.dns.push({ type: fd.get("type"), name: fd.get("name"), value: fd.get("value") }); pingApi("set_dns_record", Object.fromEntries(fd)); notify("DNS record saved (session)"); renderDhcp(); };
  document.querySelectorAll(".rm-lease").forEach((b) => { b.onclick = () => { state.leases.splice(Number(b.dataset.i), 1); renderDhcp(); }; });
  document.querySelectorAll(".rm-dns").forEach((b) => { b.onclick = () => { state.dns.splice(Number(b.dataset.i), 1); renderDhcp(); }; });
}

async function mountPanel() {
  if (state.panelMounted) return;
  state.panelMounted = true;
  await import("./bundle/openwrt-panel.js");
  const tag = customElements.get("openwrt-panel") ? "openwrt-panel" : "openwrt-xray-panel";
  const el = document.createElement(tag);
  el.hass = state.mock.hass;
  el.narrow = window.innerWidth < 768;
  el.route = { path: "/", prefix: "/" };
  $("#ha-panel-mount").appendChild(el);
}

function showTab(id) {
  state.tab = id;
  document.querySelectorAll(".tab-btn").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.tab === id)));
  ["overview", "wifi", "clients", "dhcp", "panel"].forEach((t) => $(`#tab-${t}`).classList.toggle("hidden", t !== id));
  if (id === "overview") renderOverview();
  if (id === "wifi") renderWifi();
  if (id === "clients") renderClients();
  if (id === "dhcp") renderDhcp();
  if (id === "panel") void mountPanel();
}

async function boot() {
  const res = await fetch("./demo-data.json");
  state.fixture = await res.json();
  state.mock = window.FaserfHaMockRuntime.createBrowserMockHass(state.fixture);
  await import("./bundle/openwrt.js").catch(() => {});
  setTheme(resolveTheme(), false);
  window.matchMedia?.("(prefers-color-scheme: dark)").addEventListener?.("change", (ev) => {
    let saved = null;
    try { saved = localStorage.getItem("faserf-theme") || localStorage.getItem("faserf-demo-theme"); } catch {}
    if (!saved) setTheme(ev.matches ? "dark" : "light", false);
  });
  $("#theme-toggle").onclick = () => setTheme(document.documentElement.getAttribute("data-faserf-theme") === "dark" ? "light" : "dark");
  $("#scenario-select").onchange = (e) => { state.mock.applyScenario(e.target.value); pingApi("scenario", { id: e.target.value }); showTab(state.tab); };
  document.querySelectorAll(".tab-btn").forEach((b) => { b.onclick = () => showTab(b.dataset.tab); });
  window.__FASERF_DEMO_RESET__ = () => { state.fwInstalled = false; state.mock.reset(); showTab("overview"); notify("Demo reset"); };
  showTab("overview");
}
boot();
