const state = { tab: "live", species: "", visit: null };

async function api(path, opts) {
  const res = await fetch(path, opts);
  const type = res.headers.get("content-type") || "";
  const body = type.includes("json") ? await res.json() : await res.text();
  if (!res.ok) throw new Error((body && body.error) || res.statusText);
  return body;
}

function esc(value) {
  return String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[c]));
}

function show(id) {
  state.tab = id;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("on", b.dataset.tab === id));
  document.querySelectorAll(".panel").forEach((p) => p.classList.toggle("on", p.id === id));
  refresh();
}

document.querySelectorAll(".tab").forEach((b) => b.addEventListener("click", () => show(b.dataset.tab)));

function bars(rows) {
  if (!rows || !rows.length) return '<p class="muted">No identified visits yet.</p>';
  const max = Math.max(...rows.map((r) => r.count), 1);
  return '<div class="bars">' + rows.map((r) => `
    <div class="bar"><span>${esc(r.species)}</span><strong>${r.count}</strong>
    <i style="width:${Math.round((r.count / max) * 100)}%"></i></div>`).join("") + "</div>";
}

async function renderLive() {
  const [status, summary] = await Promise.all([api("/api/status"), api("/api/birds/summary")]);
  const st = status.status || {};
  const rtsp = status.rtsp || {};
  const el = document.getElementById("live");
  el.innerHTML = `
    <div class="grid">
      <div class="card"><div class="muted">Battery</div><div class="stat">${esc(st.battery ?? "—")}</div></div>
      <div class="card"><div class="muted">Solar</div><div class="stat">${esc(st.solar ?? st.solar_state ?? "—")}</div></div>
      <div class="card"><div class="muted">Dormancy</div><div class="stat">${esc(st.dormancy ?? "—")}</div></div>
      <div class="card"><div class="muted">SD free</div><div class="stat">${esc(st.sd_free ?? "—")}</div></div>
    </div>
    <div class="card">
      <h2>Live view</h2>
      <p>Camera: <strong>${esc(status.camera)}</strong> · Motion: ${esc(st.motion)} · Charging: ${esc(st.charging)} · RSSI: ${esc(st.rssi ?? "—")} · Wake: ${esc(st.wakeup ?? "—")}</p>
      <p>RTSP source: ${esc(rtsp.source || "not configured")} · paths ${esc(rtsp.main || "MainStream")} / ${esc(rtsp.sub || "SubStream")}</p>
      <p>HLS: <a href="/hls/index.m3u8">/hls/index.m3u8</a> · MQTT discovery: ${status.mqtt_enabled ? '<span class="ok">configured</span>' : '<span class="muted">not configured</span>'}</p>
      <p>Classifier: ${esc((summary.classifier || {}).active || "pending")} · ${(summary.classifier || {}).note || ""}</p>
      <img class="snap" src="/snapshot.jpg?ts=${Date.now()}" alt="Latest snapshot" onerror="this.replaceWith(Object.assign(document.createElement('p'), {className:'muted', textContent:'No snapshot uploaded yet.'}))">
    </div>`;
}

async function renderBirds() {
  const qs = state.species ? "?species=" + encodeURIComponent(state.species) : "";
  const [summary, visits, species] = await Promise.all([
    api("/api/birds/summary"),
    api("/api/birds/visits" + qs),
    api("/api/birds/species"),
  ]);
  const options = (species.suggestions || []).map((n) => `<option value="${esc(n)}"></option>`).join("");
  document.getElementById("species-list").innerHTML = options;
  const filterOpts = ['<option value="">All species</option>'].concat(
    (species.observed || []).map((s) => `<option ${state.species === s.species ? "selected" : ""} value="${esc(s.species)}">${esc(s.species)} (${s.count})</option>`)
  ).join("");
  const cards = (visits.visits || []).map((v) => {
    const img = v.snapshot_url ? `<img src="${esc(v.snapshot_url)}" alt="">` : `<div class="muted" style="height:140px;display:grid;place-items:center">No snapshot</div>`;
    const label = v.empty ? "Empty" : (v.species || "Pending review");
    return `<article class="card visit" data-id="${v.id}">${img}
      <p><strong>${esc(label)}</strong> <span class="pill ${esc(v.status)}">${esc(v.status)}</span></p>
      <p class="muted">${esc(v.time)} · ${esc(v.camera)} ${v.confidence != null ? "· " + Math.round(v.confidence * 100) + "%" : ""}</p>
      ${v.clip_url ? `<a href="${esc(v.clip_url)}">Clip</a>` : ""}
    </article>`;
  }).join("") || '<p class="muted">No visits recorded yet. A snapshot, clip, or motion event creates one.</p>';
  document.getElementById("birds").innerHTML = `
    <div class="grid">
      <div class="card"><h2>Today</h2>${bars(summary.today && summary.today.species)}<p class="muted">${summary.today ? summary.today.visits : 0} visits today · ${summary.pending_review || 0} pending review</p></div>
      <div class="card"><h2>Last 7 days</h2>${bars(summary.week && summary.week.species)}</div>
      <div class="card"><h2>All time</h2>${bars(summary.all_time && summary.all_time.species)}</div>
    </div>
    <div class="card">
      <div class="row">
        <h2 style="margin:0;flex:1">Recent visits</h2>
        <label style="margin:0">Species filter <select id="species-filter">${filterOpts}</select></label>
      </div>
      <form id="identify-form" class="row" style="margin-top:0.8rem">
        <input type="file" id="identify-file" accept="image/*">
        <button class="primary" type="submit">Identify image</button>
        <span id="identify-result" class="muted"></span>
      </form>
    </div>
    <div class="visits">${cards}</div>`;
  document.getElementById("species-filter").addEventListener("change", (e) => {
    state.species = e.target.value;
    renderBirds();
  });
  document.querySelectorAll(".visit").forEach((card) => card.addEventListener("click", () => openReview(Number(card.dataset.id))));
  document.getElementById("identify-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const file = document.getElementById("identify-file").files[0];
    if (!file) return;
    const result = await api("/api/birds/identify", { method: "POST", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } });
    const r = result.result || {};
    document.getElementById("identify-result").textContent = r.species
      ? `${r.species} (${r.confidence ?? "?"}) via ${r.backend}`
      : `Pending review via ${r.backend}: ${r.reason || "no model"}`;
  });
}

async function openReview(id) {
  const data = await api("/api/birds/visits/" + id);
  state.visit = data.visit;
  const v = state.visit;
  document.getElementById("review-meta").textContent = `${v.time} · ${v.status}`;
  const img = document.getElementById("review-img");
  if (v.snapshot_url) { img.src = v.snapshot_url; img.style.display = "block"; }
  else { img.removeAttribute("src"); img.style.display = "none"; }
  document.getElementById("review-species").value = v.species || "";
  document.getElementById("review-notes").value = v.notes || "";
  document.getElementById("review").showModal();
}

document.getElementById("review-form").addEventListener("submit", async (e) => {
  const action = e.submitter ? e.submitter.value : "cancel";
  if (action === "cancel" || !state.visit) return;
  const patch = {
    species: document.getElementById("review-species").value,
    notes: document.getElementById("review-notes").value,
  };
  if (action === "verify") patch.verified = true;
  if (action === "save") patch.verified = true;
  if (action === "empty") patch.empty = true;
  await api("/api/birds/visits/" + state.visit.id, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  if (state.tab === "birds") renderBirds();
});

function field(section, key, value, options) {
  const id = section + "." + key;
  if (typeof value === "boolean") {
    return `<label>${esc(key)}<select data-section="${section}" data-key="${key}">
      <option value="true" ${value ? "selected" : ""}>On</option>
      <option value="false" ${!value ? "selected" : ""}>Off</option></select></label>`;
  }
  if (options) {
    return `<label>${esc(key)}<select data-section="${section}" data-key="${key}">${options.map((o) => `<option ${String(o) === String(value) ? "selected" : ""}>${esc(o)}</option>`).join("")}</select></label>`;
  }
  return `<label>${esc(key)}<input data-section="${section}" data-key="${key}" value="${esc(value ?? "")}"></label>`;
}

const ENUMS = {
  "pir.pirSensitivity": ["high", "mid", "low"],
  "pir.pirRecordTime": ["10s", "15s", "20s", "60s", "120s", "180s"],
  "pir.sdCardPirRecordTime": ["10s", "15s", "20s", "60s", "120s", "180s"],
  "pir.pirCooldown": ["10s", "30s", "60s", "180s", "300s", "600s", "1200s", "1800s"],
  "image.videoResolution": ["2k", "mid"],
  "image.recResolution": ["2304x1296", "640x360", "auto"],
  "image.imageQuality": ["auto", "low", "medium", "high"],
  "image.nightVisionSensitivity": ["50", "20", "8"],
};

async function renderControls() {
  const data = await api("/api/settings");
  const settings = data.settings || {};
  const titles = {
    sleep: "Night sleep schedule",
    power: "Charge auto power-on, solar and battery",
    pir: "PIR / motion",
    sd: "SD card recording",
    audio: "Audio, speaker, and talk",
    image: "White light, night vision, flip, resolution",
  };
  const blocks = Object.keys(titles).map((section) => {
    const group = settings[section] || {};
    const fields = Object.keys(group).filter((k) => k !== "plans").map((k) => field(section, k, group[k], ENUMS[section + "." + k])).join("");
    const plans = section === "sleep" ? `<label>Sleep plans (JSON)<textarea data-section="sleep" data-key="plans" rows="4">${esc(JSON.stringify(group.plans || [], null, 2))}</textarea></label>` : "";
    return `<div class="card"><h3>${titles[section]}</h3>${fields}${plans}</div>`;
  }).join("");
  document.getElementById("controls").innerHTML = `
    <div class="card"><h2>Camera controls</h2>
      <p class="muted">These are Roost's local desired settings for native VicoHome features. They are stored on this server. <strong>applied_to_camera: ${esc(data.applied_to_camera)}</strong> until a local control channel can push them to the camera. Stock firmware behavior is not modified.</p>
      <button class="primary" id="save-settings">Save settings</button>
      <span id="settings-msg" class="muted"></span>
    </div>
    <div class="grid">${blocks}</div>`;
  document.getElementById("save-settings").addEventListener("click", saveSettings);
}

async function saveSettings() {
  const update = {};
  document.querySelectorAll("#controls [data-section]").forEach((el) => {
    const section = el.dataset.section;
    const key = el.dataset.key;
    update[section] = update[section] || {};
    let value = el.value;
    if (key === "plans") {
      try { value = JSON.parse(value || "[]"); } catch { value = []; }
    } else if (value === "true" || value === "false") value = value === "true";
    else if (value !== "" && !Number.isNaN(Number(value)) && /^-?\d+(\.\d+)?$/.test(value)) value = Number(value);
    update[section][key] = value;
  });
  try {
    const saved = await api("/api/settings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(update) });
    document.getElementById("settings-msg").textContent = "Saved locally. applied_to_camera: " + saved.applied_to_camera;
  } catch (err) {
    document.getElementById("settings-msg").textContent = err.message;
  }
}

async function renderSharing() {
  const [shares, status, classifier] = await Promise.all([
    api("/api/shares"),
    api("/api/status"),
    api("/api/birds/classifier"),
  ]);
  const rows = (shares.shares || []).map((s) => `<tr>
    <td>${esc(s.name)}</td><td>${esc(s.role)}</td><td>${s.revoked ? "revoked" : "active"}</td>
    <td>${s.revoked ? "" : `<button data-revoke="${esc(s.id)}">Revoke</button>`}</td></tr>`).join("") || '<tr><td colspan="4" class="muted">No share links yet.</td></tr>';
  document.getElementById("sharing").innerHTML = `
    <div class="card">
      <h2>Sharing</h2>
      <p class="muted">Viewer links can watch. Operator links can change local settings and review bird visits. Revoking a link stops it immediately. Auth is ${shares.auth_enabled ? "on" : "off (open on the LAN)"}.</p>
      <form id="share-form" class="row">
        <input name="name" placeholder="Name" required>
        <select name="role"><option value="viewer">viewer</option><option value="operator">operator</option></select>
        <button class="primary">Create link</button>
      </form>
      <p id="share-created"></p>
      <table><tr><th>Name</th><th>Role</th><th>State</th><th></th></tr>${rows}</table>
    </div>
    <div class="card">
      <h2>Integrations</h2>
      <p>Home Assistant MQTT discovery: ${status.mqtt_enabled ? '<span class="ok">broker configured</span>' : '<span class="muted">broker not configured</span>'}</p>
      <p>Bird classifier: <strong>${esc(classifier.active)}</strong> — ${esc(classifier.note)}</p>
      <p class="muted">Supported backends: ${(classifier.supports || []).map(esc).join(", ")}</p>
      <button id="publish-discovery">Publish MQTT discovery</button>
      <span id="discovery-msg" class="muted"></span>
    </div>`;
  document.getElementById("share-form").addEventListener("submit", async (e) => {
    e.preventDefault();
    const fd = new FormData(e.target);
    const created = await api("/api/shares", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name: fd.get("name"), role: fd.get("role") }),
    });
    document.getElementById("share-created").textContent = "Share path (shown once): " + created.share.share_path;
    renderSharing();
  });
  document.querySelectorAll("[data-revoke]").forEach((btn) => btn.addEventListener("click", async () => {
    await api("/api/shares/" + btn.dataset.revoke + "/revoke", { method: "POST" });
    renderSharing();
  }));
  document.getElementById("publish-discovery").addEventListener("click", async () => {
    const res = await api("/api/discovery", { method: "POST" });
    document.getElementById("discovery-msg").textContent = "Published " + res.published + " entities.";
  });
}

async function refresh() {
  try {
    if (state.tab === "live") await renderLive();
    if (state.tab === "birds") await renderBirds();
    if (state.tab === "controls") await renderControls();
    if (state.tab === "sharing") await renderSharing();
  } catch (err) {
    document.getElementById(state.tab).innerHTML = `<div class="card bad">${esc(err.message)}</div>`;
  }
}

refresh();
