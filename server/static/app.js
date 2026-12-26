/* Roost web UI — vanilla JS, no external dependencies. Works fully offline on the LAN. */
(function () {
  "use strict";

  /* ------------------------------------------------------------------ */
  /* Icons (inline SVG, stroke-based)                                     */
  /* ------------------------------------------------------------------ */
  const P = {
    home: '<path d="M3.5 10.5 12 3.5l8.5 7"/><path d="M5.5 9.5V20h13V9.5"/><path d="M10 20v-5.5h4V20"/>',
    birds: '<path d="M4 13c0-4 3-7 7-7 1.5-2 4-2.5 5.5-1.5L20 6l-2 .8c.6 3.8-1.5 8.2-6 9.2-3 .7-5.5-.3-7-2"/><path d="M8 16.5 6.5 20"/><path d="M12 16.8 11.5 20"/><circle cx="14.5" cy="8" r=".6" fill="currentColor"/>',
    library: '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="8.5" cy="10" r="1.6"/><path d="m4.5 17 4.5-4.5 3.5 3.5 2.5-2.5 4.5 4"/>',
    user: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="10" r="3"/><path d="M6.5 17.5c1.4-2.2 3.3-3.2 5.5-3.2s4.1 1 5.5 3.2"/>',
    bell: '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 1.5h-15z"/><path d="M10 20.5a2 2 0 0 0 4 0"/>',
    monitor: '<rect x="3" y="4.5" width="18" height="12" rx="2"/><path d="M9 20h6M12 16.5V20"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    chevDown: '<path d="m6 9 6 6 6-6"/>',
    chevRight: '<path d="m9 6 6 6-6 6"/>',
    chevLeft: '<path d="m15 6-6 6 6 6"/>',
    arrowRight: '<path d="M5 12h14M13 6l6 6-6 6"/>',
    share: '<path d="M14 4h6v6"/><path d="M20 4 11 13"/><path d="M18 14v4.5a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 4 18.5v-11A1.5 1.5 0 0 1 5.5 6H10"/>',
    gear: '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    mail: '<rect x="3" y="5.5" width="18" height="13" rx="2.5"/><path d="m3.8 7 8.2 6 8.2-6"/>',
    sound: '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4 4 0 0 1 0 6"/><path d="M18 6.5a7.5 7.5 0 0 1 0 11"/>',
    mute: '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="m16 9.5 5 5M21 9.5l-5 5"/>',
    alarm: '<path d="M12 4 3.5 19.5h17z"/><path d="M12 10v4.5"/><circle cx="12" cy="17" r=".6" fill="currentColor"/><path d="m5 4 2 1.5M19 4l-2 1.5"/>',
    magic: '<circle cx="12" cy="12" r="8.5" stroke-dasharray="3 2.4"/><circle cx="12" cy="12" r="4.5"/><circle cx="12" cy="12" r="1.4" fill="currentColor"/>',
    more: '<path d="m7 10 5 5 5-5"/>',
    mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11.5a6.5 6.5 0 0 0 13 0"/><path d="M12 18v3"/>',
    camera: '<path d="M4 8.5A1.5 1.5 0 0 1 5.5 7h2.2l1.3-2h6l1.3 2h2.2A1.5 1.5 0 0 1 20 8.5v9a1.5 1.5 0 0 1-1.5 1.5h-13A1.5 1.5 0 0 1 4 17.5z"/><circle cx="12" cy="13" r="3.3"/>',
    record: '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="4" fill="currentColor"/>',
    fullscreen: '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    sun: '<circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/>',
    moon: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>',
    wifi: '<path d="M2.5 9.5a14 14 0 0 1 19 0"/><path d="M5.5 12.8a9.5 9.5 0 0 1 13 0"/><path d="M8.7 16a5 5 0 0 1 6.6 0"/><circle cx="12" cy="19" r="1" fill="currentColor"/>',
    pir: '<circle cx="12" cy="12" r="8.5" stroke-dasharray="2.2 2.2"/><path d="M12 8.5v4l2.5 1.5"/>',
    bolt: '<path d="M13 2.5 5 13.5h6l-1 8 8-11h-6z" fill="currentColor" stroke="none"/>',
    battery: '<rect x="2.5" y="7.5" width="16" height="9" rx="2"/><path d="M21 10.5v3"/>',
    sd: '<path d="M6 3.5h8.5L19 8v11a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 5 19V5A1.5 1.5 0 0 1 6 3.5z" fill="currentColor" stroke="none"/><path d="M8.5 6v3M11.5 6v3M14.5 6.5v2.5" stroke="var(--surface)" stroke-width="1.4"/>',
    cloud: '<path d="M7 18.5a4 4 0 0 1-.6-7.95A5.5 5.5 0 0 1 17 9.5a4.5 4.5 0 0 1 .5 9z"/>',
    localDisk: '<rect x="5" y="3.5" width="14" height="17" rx="2"/><path d="M8.5 7v3M12 7v3M15.5 7v3"/><path d="M8 16.5h8"/>',
    bulb: '<path d="M9 17.5h6M10 20.5h4"/><path d="M12 3.5a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3.5z"/>',
    power: '<path d="M12 3.5v8"/><path d="M6.8 6.8a7.5 7.5 0 1 0 10.4 0"/>',
    audioSet: '<path d="M4 9.5v5h3.5L12 18.5v-13L7.5 9.5z"/><path d="M15.5 9a4 4 0 0 1 0 6"/><path d="M18 6.5a7.5 7.5 0 0 1 0 11"/>',
    motion: '<circle cx="12" cy="12" r="8.5"/><path d="M12 3.5v3M12 17.5v3M3.5 12h3M17.5 12h3"/><circle cx="12" cy="12" r="3"/>',
    videoSet: '<rect x="3" y="6.5" width="12.5" height="11" rx="2.5"/><path d="m15.5 10.5 5-2.5v8l-5-2.5"/>',
    wrench: '<path d="M14.5 6.5a4 4 0 0 0 4.9 5L21 13l-8 8-2.5-2.5 8-8-1.5-1.6a4 4 0 0 0-5-4.9L14.5 6.5z" transform="rotate(0)"/>',
    device: '<rect x="7" y="3" width="10" height="18" rx="2.5"/><circle cx="12" cy="12" r="2.5"/><path d="M10.5 18h3"/>',
    friend: '<rect x="4" y="3.5" width="12" height="17" rx="2"/><path d="M8 8h4M8 11.5h4"/><circle cx="17.5" cy="16.5" r="3.5"/><path d="M17.5 15v3M16 16.5h3"/>',
    language: '<rect x="3.5" y="3.5" width="17" height="17" rx="3"/><path d="M7 16 10 8l3 8M8 13.5h4"/><path d="M14.5 9.5H19M16.7 8v1.5c0 2.5-1 4.5-2.7 6M15 12c.6 1.6 1.8 3 3.5 4"/>',
    pin: '<path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/>',
    feedback: '<path d="m4 20 1-4L16.5 4.5a2.1 2.1 0 0 1 3 3L8 19z"/><path d="m14.5 6.5 3 3"/>',
    faq: '<path d="M4 5.5A1.5 1.5 0 0 1 5.5 4h13A1.5 1.5 0 0 1 20 5.5v9a1.5 1.5 0 0 1-1.5 1.5H9l-5 4z"/>',
    about: '<path d="M6 3.5h9l4 4v13H6z"/><path d="M14.5 3.5v4.5H19"/><path d="M9 12h6M9 15.5h6"/>',
    ha: '<path d="M12 3 3.5 10v10.5h17V10z"/><path d="M9 20.5V14h6v6.5"/><circle cx="12" cy="10" r="1.5"/>',
    check: '<path d="m5 12.5 4.5 4.5L19 7.5"/>',
    x: '<path d="M6 6l12 12M18 6 6 18"/>',
    refresh: '<path d="M20 12a8 8 0 1 1-2.4-5.7"/><path d="M20 4v5h-5"/>',
    download: '<path d="M12 4v11M7.5 10.5 12 15l4.5-4.5"/><path d="M4.5 19.5h15"/>',
    upload: '<path d="M12 15V4M7.5 8.5 12 4l4.5 4.5"/><path d="M4.5 19.5h15"/>',
    search: '<circle cx="11" cy="11" r="6.5"/><path d="m16 16 4.5 4.5"/>',
    play: '<path d="M8 5.5v13l10-6.5z" fill="currentColor"/>',
    info: '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5"/><circle cx="12" cy="7.8" r=".7" fill="currentColor"/>',
    clock: '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    chart: '<path d="M4 20h16"/><path d="M7 16v-5M12 16V6M17 16v-8"/>',
    sparkle: '<path d="M12 3.5 13.8 9l5.7 1.8-5.7 1.8L12 18.3l-1.8-5.7L4.5 10.8 9.2 9z"/><path d="M19 16.5v4M17 18.5h4"/>',
    trash: '<path d="M4.5 7h15M9.5 7V4.5h5V7M6.5 7l1 13h9l1-13"/>',
    link: '<path d="M10 14a4 4 0 0 0 5.7 0l3-3a4 4 0 0 0-5.7-5.7l-1 1"/><path d="M14 10a4 4 0 0 0-5.7 0l-3 3a4 4 0 0 0 5.7 5.7l1-1"/>',
    copy: '<rect x="8.5" y="8.5" width="11" height="11" rx="2"/><path d="M15.5 8.5v-3a1 1 0 0 0-1-1h-9a1 1 0 0 0-1 1v9a1 1 0 0 0 1 1h3"/>',
    eye: '<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12z"/><circle cx="12" cy="12" r="3"/>',
    moonSleep: '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/><path d="M15 3h4l-4 4h4"/>',
    key: '<circle cx="8" cy="14" r="4"/><path d="m11 11 9-9M17 5l2.5 2.5M14.5 7.5 17 10"/>',
    github: '<path d="M9 19c-4 1.2-4-2-5.5-2.5M15 21v-3.2c0-1 .1-1.4-.5-2 2.8-.3 5.5-1.4 5.5-6a4.6 4.6 0 0 0-1.3-3.2 4.3 4.3 0 0 0-.1-3.2s-1-.3-3.4 1.3a11.5 11.5 0 0 0-6 0C6.8 2.9 5.8 3.2 5.8 3.2a4.3 4.3 0 0 0-.1 3.2A4.6 4.6 0 0 0 4.4 9.6c0 4.6 2.7 5.7 5.5 6-.6.6-.6 1.2-.5 2V21"/>',
    image: '<rect x="3.5" y="5" width="17" height="14" rx="2.5"/><circle cx="8.5" cy="10" r="1.6"/><path d="m4.5 17 4.5-4.5 3.5 3.5 2.5-2.5 4.5 4"/>',
    filter: '<path d="M4 6h16M7 12h10M10 18h4"/>',
    solar: '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M5.6 18.4 7 17M17 7l1.4-1.4"/>',
    shield: '<path d="M12 3.5 5 6v5.5c0 4.5 3 8 7 9.5 4-1.5 7-5 7-9.5V6z"/><path d="m9 12 2 2 4-4"/>',
    envelope: '<path d="M3 8.5 12 3l9 5.5v9A2.5 2.5 0 0 1 18.5 20h-13A2.5 2.5 0 0 1 3 17.5z" fill="#ffd24a" stroke="#f2b632" stroke-width="1"/><path d="M3.5 9 12 14.5 20.5 9v8.5a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z" fill="#ffc233" stroke="none"/><path d="M6.5 7.5h11v6h-11z" fill="#fff8e1" stroke="none"/>',
  };

  function icon(name, cls) {
    const body = P[name] || P.info;
    return '<svg class="' + (cls || "") + '" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + body + "</svg>";
  }

  const LOGO = '<svg viewBox="0 0 64 64" aria-hidden="true"><rect width="64" height="64" rx="16" fill="#2fc4b2"/><path d="M14 30 32 15l18 15v18a3 3 0 0 1-3 3H17a3 3 0 0 1-3-3z" fill="#fff"/><path d="M32 15 12 31M32 15l20 16" stroke="#fff" stroke-width="4" stroke-linecap="round" fill="none"/><circle cx="32" cy="36" r="6" fill="#2fc4b2"/><path d="M24 46h16" stroke="#2fc4b2" stroke-width="3" stroke-linecap="round"/></svg>';

  // Bird-feeder camera illustration (feeder house with solar roof + camera).
  const FEEDER = '<svg viewBox="0 0 120 120" aria-hidden="true">' +
    '<ellipse cx="60" cy="108" rx="40" ry="5" fill="rgba(0,0,0,.06)"/>' +
    '<path d="M60 14 20 44h80z" fill="#3b4652"/>' +
    '<path d="M60 14 20 44h80z" fill="url(#sol)"/>' +
    '<path d="M36 33h48M30 39h60M60 18v26M46 22 40 42M74 22l6 20" stroke="#6b7a8a" stroke-width="1.2" opacity=".8"/>' +
    '<defs><linearGradient id="sol" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#2d3a4a"/><stop offset="1" stop-color="#4a5a6c"/></linearGradient>' +
    '<linearGradient id="wall" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fbfbfb"/><stop offset="1" stop-color="#e6eaee"/></linearGradient></defs>' +
    '<rect x="34" y="44" width="52" height="50" rx="4" fill="url(#wall)" stroke="#cfd6dc"/>' +
    '<rect x="48" y="52" width="24" height="26" rx="3" fill="#2b3440"/>' +
    '<circle cx="60" cy="65" r="8" fill="#111820"/><circle cx="60" cy="65" r="4.5" fill="#3d7fd6"/><circle cx="62" cy="63" r="1.5" fill="#cfe3ff"/>' +
    '<rect x="22" y="92" width="76" height="8" rx="3" fill="#d8b98a" stroke="#c2a272"/>' +
    '<rect x="56" y="84" width="8" height="9" fill="#c9ced4"/>' +
    '<circle cx="30" cy="88" r="4" fill="#e8c27a"/><circle cx="90" cy="88" r="4" fill="#e8c27a"/>' +
    '</svg>';

  const FEEDER_SMALL = '<svg viewBox="0 0 48 48" aria-hidden="true">' +
    '<path d="M24 5 7 18h34z" fill="#3a4654"/>' +
    '<path d="M13 14h22M11 17h26M24 7v11" stroke="#6b7a8a" stroke-width=".8"/>' +
    '<rect x="13" y="18" width="22" height="20" rx="2" fill="#f3f5f7" stroke="#c9d0d6"/>' +
    '<rect x="19" y="21" width="10" height="10" rx="1.5" fill="#2b3440"/><circle cx="24" cy="26" r="3" fill="#3d7fd6"/>' +
    '<rect x="8" y="37" width="32" height="4" rx="1.5" fill="#d8b98a"/>' +
    '</svg>';

  /* ------------------------------------------------------------------ */
  /* Utilities                                                           */
  /* ------------------------------------------------------------------ */
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  function esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  const store = {
    get(k, d) { try { const v = localStorage.getItem("roost." + k); return v == null ? d : JSON.parse(v); } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem("roost." + k, JSON.stringify(v)); } catch (e) {} },
    del(k) { try { localStorage.removeItem("roost." + k); } catch (e) {} },
  };

  function toast(msg, bad) {
    const root = $("#toast-root");
    if (!root) return;
    const el = document.createElement("div");
    el.className = "toast" + (bad ? " bad" : "");
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => { el.style.opacity = "0"; el.style.transition = "opacity .25s"; setTimeout(() => el.remove(), 260); }, bad ? 4200 : 2800);
  }

  function fmtTime(ts, opts) {
    if (ts == null || ts === "") return "—";
    let d;
    if (typeof ts === "number") d = new Date(ts < 1e12 ? ts * 1000 : ts);
    else d = new Date(ts);
    if (isNaN(d.getTime())) return String(ts);
    return d.toLocaleString(undefined, opts || { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
  }
  function fmtClock(ts) { return fmtTime(ts, { hour: "numeric", minute: "2-digit" }); }
  function fmtDay(ts) {
    const d = typeof ts === "number" ? new Date(ts < 1e12 ? ts * 1000 : ts) : new Date(ts);
    if (isNaN(d.getTime())) return "Unknown date";
    const today = new Date(); const y = new Date(); y.setDate(today.getDate() - 1);
    if (d.toDateString() === today.toDateString()) return "Today";
    if (d.toDateString() === y.toDateString()) return "Yesterday";
    return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric", year: d.getFullYear() !== today.getFullYear() ? "numeric" : undefined });
  }
  function toMs(ts) { if (ts == null) return null; if (typeof ts === "number") return ts < 1e12 ? ts * 1000 : ts; const t = new Date(ts).getTime(); return isNaN(t) ? null : t; }
  function pct(v) { if (v == null || v === "" || isNaN(Number(v))) return null; const n = Number(v); return Math.round(n <= 1 ? n * 100 : n); }
  function bytes(n) { n = Number(n); if (!n && n !== 0) return "—"; if (n < 1024) return n + " B"; if (n < 1048576) return (n / 1024).toFixed(1) + " KB"; if (n < 1073741824) return (n / 1048576).toFixed(1) + " MB"; return (n / 1073741824).toFixed(2) + " GB"; }
  function num(v, d) { if (v == null || v === "") return d ?? null; const n = Number(v); return isNaN(n) ? (d ?? null) : n; }
  function titleCase(s) { return String(s || "").replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase()); }
  function asArray(data, keys) {
    if (Array.isArray(data)) return data;
    if (!data || typeof data !== "object") return [];
    for (const k of keys) if (Array.isArray(data[k])) return data[k];
    return [];
  }
  function download(url, name) {
    const a = document.createElement("a");
    a.href = url; if (name) a.download = name; a.rel = "noopener";
    document.body.appendChild(a); a.click(); a.remove();
  }
  function downloadBlob(blob, name) {
    const url = URL.createObjectURL(blob);
    download(url, name);
    setTimeout(() => URL.revokeObjectURL(url), 4000);
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); toast("Copied to clipboard"); }
    catch (e) {
      const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); toast("Copied to clipboard"); } catch (e2) { toast("Copy failed", true); }
      ta.remove();
    }
  }

  /* ------------------------------------------------------------------ */
  /* API helper — never throws                                           */
  /* ------------------------------------------------------------------ */
  function authHeaders(extra) {
    const h = Object.assign({}, extra || {});
    const tok = store.get("token", "");
    if (tok) h["Authorization"] = "Bearer " + tok;
    return h;
  }

  async function api(path, opts) {
    opts = opts || {};
    const init = { method: opts.method || "GET", headers: authHeaders(opts.headers), credentials: "same-origin" };
    if (opts.json !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.json); }
    else if (opts.body !== undefined) init.body = opts.body;
    try {
      const res = await fetch(path, init);
      const type = res.headers.get("content-type") || "";
      let data = null;
      if (type.includes("json")) { try { data = await res.json(); } catch (e) { data = null; } }
      else { try { data = await res.text(); } catch (e) { data = null; } }
      const err = !res.ok ? ((data && typeof data === "object" && data.error) || (res.status === 404 ? "Not available yet" : res.status === 401 ? "Authentication required" : res.status === 403 ? "Not permitted for this role" : "HTTP " + res.status)) : null;
      return { ok: res.ok, status: res.status, data, error: err, missing: res.status === 404 || res.status === 405 || res.status === 501 };
    } catch (e) {
      return { ok: false, status: 0, data: null, error: "Server unreachable", missing: false };
    }
  }

  async function apiBlob(path) {
    try {
      const res = await fetch(path, { headers: authHeaders(), credentials: "same-origin" });
      if (!res.ok) return { ok: false, status: res.status, missing: res.status === 404 || res.status === 405 || res.status === 501 };
      return { ok: true, status: res.status, blob: await res.blob() };
    } catch (e) { return { ok: false, status: 0 }; }
  }

  /* ------------------------------------------------------------------ */
  /* State & routing                                                     */
  /* ------------------------------------------------------------------ */
  const TABS = [
    { id: "home", label: "Home", icon: "home" },
    { id: "birds", label: "Birds", icon: "birds" },
    { id: "library", label: "Library", icon: "library" },
    { id: "user", label: "User", icon: "user" },
  ];
  const BIRD_VIEWS = [
    { id: "overview", label: "Overview" },
    { id: "review", label: "Review Queue" },
    { id: "gallery", label: "Gallery" },
    { id: "patterns", label: "Patterns & Species" },
    { id: "dataset", label: "Dataset & Model" },
  ];

  const S = {
    route: { tab: "home", sub: "" },
    status: null,
    summary: null,
    settings: null,
    applied: null,
    species: null,
    pending: 0,
    events: [],
    muted: store.get("muted", true),
    hls: null,
    snapshotOk: null,
    cameraHidden: store.get("cameraHidden", false),
    review: { items: [], index: 0, loaded: false },
    gallery: { species: "", status: "all", q: "" },
    library: { type: "all" },
    trendDays: 7,
    patternDays: 30,
    timer: null,
  };

  function parseRoute() {
    const h = (location.hash || "#/home").replace(/^#\/?/, "");
    const parts = h.split("/").filter(Boolean);
    let tab = parts[0] || "home";
    let sub = parts[1] || "";
    if (!["home", "birds", "library", "user", "settings"].includes(tab)) tab = "home";
    if (tab === "birds" && !BIRD_VIEWS.some((v) => v.id === sub)) sub = "overview";
    return { tab, sub };
  }

  function go(path) { location.hash = "#/" + path.replace(/^#?\/?/, ""); }

  function theme() { return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light"; }
  function setTheme(t) {
    document.documentElement.setAttribute("data-theme", t);
    store.set("theme", t);
    const meta = $('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", t === "dark" ? "#0d1114" : "#f4f6f8");
    renderNav();
    renderTopbar();
  }
  function toggleTheme() { setTheme(theme() === "dark" ? "light" : "dark"); }

  function homeName() { return store.get("homeName", "My House"); }
  function locationName() { return store.get("locationName", "Garden"); }

  /* ------------------------------------------------------------------ */
  /* Data loading                                                        */
  /* ------------------------------------------------------------------ */
  async function loadStatus() {
    const r = await api("/api/status");
    if (r.ok && r.data && typeof r.data === "object") {
      S.status = r.data;
      S.events = Array.isArray(r.data.events) ? r.data.events : S.events;
    } else if (r.status === 401) {
      S.status = S.status || null;
      S.authRequired = true;
    }
    setConn(r.ok, r.status);
    return r;
  }
  async function loadSummary() {
    const r = await api("/api/birds/summary");
    if (r.ok && r.data && typeof r.data === "object") {
      S.summary = r.data;
      if (typeof r.data.pending_review === "number") S.pending = r.data.pending_review;
    }
    return r;
  }
  async function loadSettings() {
    const r = await api("/api/settings");
    if (r.ok && r.data && typeof r.data === "object") {
      S.settings = r.data.settings || r.data;
      S.applied = r.data.applied_to_camera;
      await migrateNotifyPrefs();
    }
    return r;
  }

  /* Notification preferences used to live only in this browser (roost.notify).
     Move them to the server once so phone and desktop share the same choices. */
  let notifyMigrated = false;
  async function migrateNotifyPrefs() {
    if (notifyMigrated) return;
    let local = null;
    try { const raw = localStorage.getItem("roost.notify"); local = raw == null ? null : JSON.parse(raw); } catch (e) { local = null; }
    if (!local || typeof local !== "object") { notifyMigrated = true; return; }
    const server = S.settings && S.settings.notifications;
    if (server && server.updatedAt != null) { store.del("notify"); notifyMigrated = true; return; }
    const r = await api("/api/settings", { method: "POST", json: { notifications: {
      motion: local.motion !== false, birds: local.birds !== false, battery: local.battery !== false, onlyIfUnset: true } } });
    if (r.ok && r.data && r.data.settings) { S.settings = r.data.settings; store.del("notify"); notifyMigrated = true; }
    // On 401/403/network failure keep the local copy and retry on a later load.
  }

  function notifyPrefs() {
    const n = S.settings && S.settings.notifications;
    if (n && typeof n === "object") return { motion: n.motion !== false, birds: n.birds !== false, battery: n.battery !== false };
    const l = store.get("notify", null);
    if (l && typeof l === "object") return { motion: l.motion !== false, birds: l.birds !== false, battery: l.battery !== false };
    return { motion: true, birds: true, battery: true };
  }
  function alertCategory(e) {
    if (e && e.alert) return e.alert;
    const k = String((e && (e.event || e.type || e.kind)) || "").toLowerCase();
    if (/^(pir|motion|pir_wake|motion_detected)$/.test(k)) return "motion";
    if (/bird|visit/.test(k)) return "birds";
    if (/low.*batt|batt.*low/.test(k)) return "battery";
    return null;
  }
  function alertEnabled(e) {
    // Only categorized alerts (motion, bird visits, low battery) appear in the drawer.
    const c = alertCategory(e);
    return !!c && notifyPrefs()[c] !== false;
  }
  async function loadSpecies() {
    const r = await api("/api/birds/species");
    if (r.ok && r.data) {
      const d = r.data;
      const list = Array.isArray(d) ? d : (d.suggestions || d.species || d.observed || []);
      S.species = list.map((x) => (typeof x === "string" ? x : x.species || x.name)).filter(Boolean);
      const dl = $("#species-list");
      if (dl) dl.innerHTML = S.species.map((n) => '<option value="' + esc(n) + '"></option>').join("");
    }
    return r;
  }
  async function saveSettings(patch, quiet) {
    const r = await api("/api/settings", { method: "POST", json: patch });
    if (r.ok && r.data) {
      S.settings = r.data.settings || S.settings;
      if ("applied_to_camera" in r.data) S.applied = r.data.applied_to_camera;
      if (!quiet) toast(S.applied === false ? "Saved on Roost server" : "Settings saved");
      return true;
    }
    toast(r.error || "Could not save settings", true);
    return false;
  }
  function setConn(ok, status) {
    const el = $("#side-status");
    if (!el) return;
    el.classList.toggle("ok", !!ok);
    el.classList.toggle("bad", !ok);
    $("span", el).textContent = ok ? "Roost server online" : status === 401 ? "Sign-in token needed" : "Server unreachable";
  }

  function cam() {
    const st = (S.status && S.status.status) || {};
    return st;
  }
  function cameraName() {
    const n = (S.status && (S.status.camera || S.status.camera_name)) || "";
    if (!n || n === "birdfeeder") return "Smart Camera";
    return titleCase(n);
  }
  function batteryText() {
    const b = cam().battery;
    return b == null || b === "" ? "—" : Math.round(Number(b)) + "%";
  }
  function isCharging() {
    const c = cam().charging;
    return c === true || c === 1 || c === "1" || c === "true" || c === "charging";
  }
  function wifiLabel() {
    const r = cam().rssi;
    if (r == null || r === "") return "Unknown";
    const n = Number(r);
    if (isNaN(n)) return titleCase(r);
    if (n >= 0 && n <= 100 && n > -1 && String(r).indexOf("-") !== 0) return n > 66 ? "Strong" : n > 33 ? "Medium" : "Weak";
    return n >= -60 ? "Strong" : n >= -75 ? "Medium" : "Weak";
  }
  function cameraState() {
    const st = cam();
    if (!S.status) return "offline";
    const d = st.dormancy;
    if (d === true || d === 1 || d === "sleep" || d === "dormant" || d === "asleep") return "standby";
    if (st.online === false) return "offline";
    return "online";
  }
  function sdNumbers() {
    const st = cam();
    let total = num(st.sd_total), used = num(st.sd_used), free = num(st.sd_free);
    // Values are reported in MB on this camera family.
    const toGb = (v) => (v == null ? null : v / 1024);
    if (total == null && used != null && free != null) total = used + free;
    if (used == null && total != null && free != null) used = total - free;
    return { total: toGb(total), used: toGb(used), free: toGb(free) };
  }

  /* ------------------------------------------------------------------ */
  /* Navigation                                                          */
  /* ------------------------------------------------------------------ */
  function navHtml() {
    const active = S.route.tab === "settings" ? "home" : S.route.tab;
    return TABS.map((t) => {
      const badge = t.id === "birds" && S.pending > 0 ? '<span class="nav-badge">' + (S.pending > 99 ? "99+" : S.pending) + "</span>" : "";
      return '<button class="nav-item' + (t.id === active ? " on" : "") + '" data-go="' + t.id + '" type="button" aria-current="' + (t.id === active ? "page" : "false") + '">' + icon(t.icon) + "<span>" + t.label + "</span>" + badge + "</button>";
    }).join("");
  }
  function renderNav() {
    $("#bottomnav").innerHTML = navHtml();
    $("#side-tabs").innerHTML = navHtml();
    const st = $("#side-theme");
    if (st) st.innerHTML = icon(theme() === "dark" ? "sun" : "moon") + "<span>" + (theme() === "dark" ? "Light theme" : "Dark theme") + "</span>";
    const mark = $(".brand-mark");
    if (mark && !mark.innerHTML) mark.innerHTML = LOGO;
  }

  function renderTopbar() {
    const bar = $("#topbar");
    const r = S.route;
    const themeBtn = '<button class="icon-btn" data-action="theme" type="button" title="Toggle light / dark theme" aria-label="Toggle theme">' + icon(theme() === "dark" ? "sun" : "moon") + "</button>";
    const alerts = unreadAlerts();
    const bell = '<button class="icon-btn" data-action="alerts" type="button" aria-label="Notifications">' + icon("bell") + (alerts ? '<span class="dot">' + (alerts > 9 ? "9+" : alerts) + "</span>" : "") + "</button>";
    if (r.tab === "settings") {
      bar.innerHTML = '<div class="topbar-inner settings-head"><button class="icon-btn" data-action="back-home" type="button" aria-label="Back">' + icon("chevLeft") + '</button><h1>Camera Setting</h1>' + themeBtn + "</div>";
      return;
    }
    if (r.tab === "home") {
      bar.innerHTML = '<div class="topbar-inner">' +
        '<button class="house-btn" data-action="house" type="button">' + esc(homeName()) + icon("chevDown") + "</button>" +
        '<span class="spacer"></span>' + bell +
        '<button class="icon-btn" data-action="library" type="button" aria-label="Library">' + icon("monitor") + "</button>" +
        themeBtn +
        '<button class="icon-btn filled" data-action="add-camera" type="button" aria-label="Add camera">' + icon("plus") + "</button>" +
        "</div>";
      return;
    }
    const titles = { birds: "Birds", library: "Library", user: "User" };
    if (r.tab === "user") { bar.innerHTML = '<div class="topbar-inner"><span class="spacer"></span>' + bell + themeBtn + "</div>"; return; }
    bar.innerHTML = '<div class="topbar-inner"><h1>' + titles[r.tab] + '</h1><span class="spacer"></span>' + bell + themeBtn + "</div>";
  }

  function unreadAlerts() {
    const seen = store.get("alertsSeen", 0);
    return (S.events || []).filter((e) => { const t = toMs(e.ts || e.time || e.timestamp || e.received); return t && t > seen && alertEnabled(e); }).length;
  }

  /* ------------------------------------------------------------------ */
  /* Overlays: sheets, drawers, dialogs                                  */
  /* ------------------------------------------------------------------ */
  let overlayClose = null;
  function closeOverlay() {
    const root = $("#overlay-root");
    root.innerHTML = "";
    document.body.style.overflow = "";
    if (overlayClose) { const f = overlayClose; overlayClose = null; f(); }
  }
  function openSheet(opts) {
    const root = $("#overlay-root");
    const drawer = !!opts.drawer;
    root.innerHTML = '<div class="overlay' + (drawer ? " right" : "") + (opts.cls ? " " + opts.cls : "") + '" data-overlay>' +
      '<div class="sheet' + (drawer ? " drawer" : "") + '" role="dialog" aria-modal="true" aria-label="' + esc(opts.title || "") + '">' +
      (drawer ? "" : '<div class="grab"></div>') +
      '<div class="sheet-head"><h2>' + esc(opts.title || "") + '</h2><button class="icon-btn" data-close type="button" aria-label="Close">' + icon("x") + "</button></div>" +
      '<div class="sheet-body">' + (opts.body || "") + "</div>" +
      (opts.foot ? '<div class="sheet-foot">' + opts.foot + "</div>" : "") +
      "</div></div>";
    document.body.style.overflow = "hidden";
    overlayClose = opts.onClose || null;
    const ov = $("[data-overlay]", root);
    ov.addEventListener("mousedown", (e) => { if (e.target === ov) closeOverlay(); });
    $("[data-close]", root).addEventListener("click", closeOverlay);
    if (opts.onMount) opts.onMount($(".sheet", root));
    return $(".sheet", root);
  }
  function confirmDialog(opts) {
    return new Promise((resolve) => {
      let done = false;
      const sheet = openSheet({
        title: opts.title,
        body: '<p class="muted">' + esc(opts.message || "") + "</p>" + (opts.extra || ""),
        foot: '<button class="btn" data-no type="button">' + esc(opts.cancel || "Cancel") + '</button><button class="btn ' + (opts.danger ? "danger solid" : "primary") + '" data-yes type="button">' + esc(opts.confirm || "Confirm") + "</button>",
        onClose: () => { if (!done) { done = true; resolve(false); } },
        onMount: (el) => {
          $("[data-no]", el).addEventListener("click", () => { done = true; closeOverlay(); resolve(false); });
          $("[data-yes]", el).addEventListener("click", () => { done = true; closeOverlay(); resolve(true); });
        },
      });
      void sheet;
    });
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && $("#overlay-root").children.length) closeOverlay(); });

  /* ------------------------------------------------------------------ */
  /* Header actions                                                      */
  /* ------------------------------------------------------------------ */
  async function openAlerts() {
    const [r] = await Promise.all([api("/api/events"), loadSettings()]);
    let events = S.events;
    if (r.ok && r.data) events = asArray(r.data, ["events"]);
    events = events.filter(alertEnabled).slice().reverse();
    const body = events.length ? events.map((e) => {
      const kind = e.event || e.type || e.kind || "event";
      const t = e.ts || e.time || e.timestamp || e.received;
      const detail = e.file || e.species || (e.battery != null ? "Battery " + e.battery + "%" : "");
      const ico = /pir|motion|bird|visit/.test(kind) ? "motion" : /clip/.test(kind) ? "videoSet" : /snapshot/.test(kind) ? "camera" : /batt|charg|solar/.test(kind) ? "battery" : "bell";
      return '<div class="event-item"><div class="event-ico">' + icon(ico) + '</div><div><strong>' + esc(titleCase(kind)) + "</strong><span>" + esc(fmtTime(t)) + (detail ? " · " + esc(detail) : "") + "</span></div></div>";
    }).join("") : '<div class="empty">' + icon("bell") + "<strong>No alerts yet</strong><span>Motion, snapshot, and clip events from the camera will appear here.</span></div>";
    openSheet({ title: "Notifications", drawer: true, body });
    store.set("alertsSeen", Date.now());
    renderTopbar();
  }

  function openHouse() {
    openSheet({
      title: "Home",
      body: '<label class="field">Home name<input id="house-name" value="' + esc(homeName()) + '" maxlength="40"></label>' +
        '<label class="field">Location label<input id="house-loc" value="' + esc(locationName()) + '" maxlength="40" placeholder="Garden"></label>' +
        '<p class="muted small">Names are stored in this browser only.</p>',
      foot: '<button class="btn primary" data-save type="button">Save</button>',
      onMount: (el) => {
        $("[data-save]", el).addEventListener("click", () => {
          store.set("homeName", $("#house-name", el).value.trim() || "My House");
          store.set("locationName", $("#house-loc", el).value.trim() || "Garden");
          closeOverlay(); renderTopbar(); render();
        });
      },
    });
  }

  const SD_CONF = "[hardware_test]\nlonglive=1\ntelnet=1\nrtsp=1";

  function sdGuideHtml(ipValue) {
    const ip = ipValue || "<camera-ip>";
    return '<div class="banner info">' + icon("shield") + "<div><strong>Zero-flash setup.</strong> A small text file on the microSD card turns on the stock RTSP server. Nothing is flashed.</div></div>" +
      '<ol class="steps"><li>Format a microSD card as FAT32.</li><li>Copy <code>hardware_test.conf</code> to the root of the card.</li><li>Insert the card while the camera runs stock firmware.</li><li>Find the camera IP in your router or DHCP leases.</li><li>Remove the card (or delete the file) to return to normal behavior.</li></ol>' +
      '<div class="code" id="sd-conf">' + esc(SD_CONF) + "</div>" +
      '<div class="row"><button class="btn sm" data-dl-conf type="button">' + icon("download") + 'Download hardware_test.conf</button><button class="btn sm" data-copy-conf type="button">' + icon("copy") + "Copy</button></div>" +
      '<label class="field">Camera IP address<input id="rtsp-ip" placeholder="192.168.1.50" value="' + esc(ipValue || "") + '" inputmode="decimal"></label>' +
      '<div class="code" id="rtsp-urls"></div>' +
      '<div class="row"><button class="btn sm" data-copy-rtsp type="button">' + icon("copy") + "Copy RTSP URLs</button></div>" +
      '<p class="muted small">Set <code>telnet=0</code> after inspecting the camera: telnet opens an unauthenticated shell on your LAN. <code>longlive=1</code> keeps the camera awake, which uses more battery.</p>';
  }

  function bindSdGuide(el) {
    const ipInput = $("#rtsp-ip", el);
    const urls = () => { const ip = (ipInput && ipInput.value.trim()) || "<camera-ip>"; return "rtsp://" + ip + "/MainStream\nrtsp://" + ip + "/SubStream"; };
    const out = $("#rtsp-urls", el);
    if (out) out.textContent = urls();
    if (ipInput) ipInput.addEventListener("input", () => { out.textContent = urls(); });
    const dl = $("[data-dl-conf]", el);
    if (dl) dl.addEventListener("click", () => downloadBlob(new Blob([SD_CONF + "\n"], { type: "text/plain" }), "hardware_test.conf"));
    const cp = $("[data-copy-conf]", el);
    if (cp) cp.addEventListener("click", () => copyText(SD_CONF + "\n"));
    const cr = $("[data-copy-rtsp]", el);
    if (cr) cr.addEventListener("click", () => copyText(urls()));
  }

  function openAddCamera() {
    const rtsp = (S.status && S.status.rtsp) || {};
    let ip = "";
    const m = String(rtsp.source || "").match(/rtsp:\/\/(?:[^@/]+@)?([^/:]+)/);
    if (m) ip = m[1];
    openSheet({
      title: "Add Camera",
      body: sdGuideHtml(ip) + '<p class="small muted">Current RTSP source on Roost: <strong>' + esc(rtsp.source || "not configured") + "</strong></p>",
      onMount: bindSdGuide,
    });
  }

  /* ------------------------------------------------------------------ */
  /* HOME                                                                */
  /* ------------------------------------------------------------------ */
  function batteryIcon() {
    const b = num(cam().battery);
    const level = b == null ? 0 : Math.max(0, Math.min(100, b));
    const w = Math.round((level / 100) * 12);
    const color = b == null ? "currentColor" : level <= 15 ? "#e5484d" : level <= 35 ? "#f5a524" : "#7ccf3f";
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><rect x="2.5" y="7.5" width="16" height="9" rx="2"/><path d="M21 10.5v3" stroke-linecap="round"/>' + (b == null ? "" : '<rect x="4.5" y="9.5" width="' + w + '" height="5" rx="1" fill="' + color + '" stroke="none"/>') + "</svg>";
  }

  function liveStatePill() {
    if (S.hls === true) return '<span class="live-pill"><i></i>Live</span>';
    const cs = cameraState();
    if (cs === "offline") return '<span class="live-pill offline"><i></i>Offline</span>';
    if (cs === "standby") return '<span class="live-pill standby"><i></i>Standby</span>';
    return '<span class="live-pill standby"><i></i>' + (S.snapshotOk ? "Snapshot" : "Standby") + "</span>";
  }

  function cameraCardHtml() {
    if (S.cameraHidden) {
      return '<div class="card"><div class="empty">' + icon("camera") + "<strong>No camera on this home</strong><span>The camera card was hidden in this browser.</span><button class=\"btn soft\" data-action=\"show-camera\" type=\"button\">Show camera again</button></div></div>";
    }
    const st = cam();
    const pir = S.settings && S.settings.pir ? S.settings.pir : null;
    const pirOn = pir ? pir.pirSensor !== false : true;
    const events = (S.events || []).length;
    const evBadge = events ? '<span class="badge-count">' + (events > 99 ? "99+" : events) + "</span>" : "";
    const nv = S.settings && S.settings.image ? Number(S.settings.image.nightVisionMode) === 1 : false;
    return '<section class="cam-card" aria-label="Camera">' +
      '<div class="cam-head">' +
        '<div class="cam-avatar">' + FEEDER_SMALL + "</div>" +
        '<div class="cam-id"><div class="cam-name">' + esc(cameraName()) + "</div>" +
          '<div class="cam-meta" title="Motion detection ' + (pirOn ? "on" : "off") + '">' +
            '<span style="opacity:' + (pirOn ? 1 : .4) + (st.motion ? ";color:var(--accent)" : "") + '">' + icon("pir") + "</span>" +
            '<span title="Wi-Fi: ' + esc(wifiLabel()) + '">' + icon("wifi") + "</span>" +
            '<span class="batt" title="' + (isCharging() ? "Charging" : "Battery") + '">' + batteryIcon() + "<span>" + esc(batteryText()) + "</span>" + (isCharging() ? icon("bolt", "bolt") : "") + "</span>" +
          "</div></div>" +
        '<div class="cam-actions">' +
          '<button class="icon-btn" data-action="share" type="button" aria-label="Share" title="Share">' + icon("share") + "</button>" +
          '<button class="icon-btn" data-action="camera-settings" type="button" aria-label="Camera settings" title="Camera settings">' + icon("gear") + "</button>" +
          '<button class="icon-btn" data-action="library" type="button" aria-label="Events and library" title="Events & Library">' + icon("mail") + evBadge + "</button>" +
        "</div>" +
      "</div>" +
      '<div class="stage" id="stage">' +
        '<div class="placeholder" id="stage-ph">' + icon("camera") + "<span>Waiting for the first snapshot or stream</span></div>" +
        '<img id="stage-img" alt="Latest camera snapshot" hidden>' +
        '<video id="stage-video" playsinline muted autoplay hidden></video>' +
        liveStatePill() +
        '<div class="stage-tools">' +
          '<button data-action="record" type="button" class="rec" aria-label="Record" title="Record">' + icon("record") + "</button>" +
          '<button data-action="snapshot" type="button" aria-label="Snapshot" title="Snapshot">' + icon("camera") + "</button>" +
          '<button data-action="fullscreen" type="button" aria-label="Fullscreen" title="Fullscreen">' + icon("fullscreen") + "</button>" +
        "</div>" +
      "</div>" +
      '<div class="quick-row">' +
        '<button class="quick' + (S.muted ? "" : " on") + '" data-action="sound" type="button"><span class="q-ico">' + icon(S.muted ? "mute" : "sound") + '</span><span>' + (S.muted ? "Sound" : "Sound On") + "</span></button>" +
        '<button class="quick" data-action="alarm" type="button"><span class="q-ico">' + icon("alarm") + '</span><span>Audible Alarm</span></button>' +
        '<button class="quick' + (nv ? " on" : "") + '" data-action="magicpix" type="button"><span class="q-ico">' + icon("magic") + '</span><span>MagicPix</span></button>' +
        '<button class="quick" data-action="more" type="button"><span class="q-ico">' + icon("more") + '</span><span>More</span></button>' +
      "</div>" +
      '<div class="talk">' +
        '<button class="talk-btn" id="talk-btn" type="button" aria-label="Press to speak">' + icon("mic") + "</button>" +
        '<div class="talk-label" id="talk-label">Press to speak</div>' +
        '<div class="talk-status" id="talk-status"></div>' +
      "</div>" +
    "</section>";
  }

  function speciesBars(rows, limit) {
    rows = (rows || []).filter((r) => r && (r.species || r.name));
    if (!rows.length) return '<div class="empty" style="padding:18px">' + icon("birds") + "<span>No identified visits yet.</span></div>";
    const max = Math.max.apply(null, rows.map((r) => Number(r.count) || 0).concat([1]));
    return '<div class="bars">' + rows.slice(0, limit || 6).map((r) =>
      '<div class="bar-row"><span class="name">' + esc(r.species || r.name) + '</span><div class="bar-track"><i style="width:' + Math.round(((Number(r.count) || 0) / max) * 100) + '%"></i></div><span class="n">' + esc(r.count ?? 0) + "</span></div>").join("") + "</div>";
  }

  function todayStripHtml() {
    const s = S.summary || {};
    const today = s.today || {};
    const visits = today.visits ?? "—";
    const species = Array.isArray(today.species) ? today.species : [];
    const top = species.length ? (species[0].species || species[0].name) : "—";
    return '<div class="card pad"><div class="card-title"><h2>Today at the Feeder</h2><button class="btn sm soft" data-go="birds" type="button">Birds ' + icon("arrowRight") + "</button></div>" +
      '<div class="today-strip">' +
        '<div class="stat"><div class="k">Visits today</div><div class="v">' + esc(visits) + "</div></div>" +
        '<div class="stat"><div class="k">Species today</div><div class="v">' + esc(species.length) + "</div></div>" +
        '<div class="stat"><div class="k">Needs review</div><div class="v">' + esc(s.pending_review ?? "—") + "</div></div>" +
      "</div>" +
      '<p class="small muted" style="margin:12px 0 8px">Top species today: <strong style="color:var(--text)">' + esc(top) + "</strong></p>" +
      speciesBars(species, 5) +
      "</div>";
  }

  function recentVisitorsHtml(visits) {
    if (!visits.length) return '<div class="empty" style="padding:18px">' + icon("image") + "<span>No visits recorded yet.</span></div>";
    return visits.slice(0, 6).map((v) => {
      const img = v.snapshot_url ? '<img class="thumb" src="' + esc(v.snapshot_url) + '" alt="" loading="lazy">' : '<span class="thumb">' + icon("birds") + "</span>";
      return '<div class="mini-visit">' + img + '<div class="mv-main"><strong>' + esc(visitLabel(v)) + "</strong><span>" + esc(fmtTime(v.time || v.ts)) + "</span></div>" + statusPill(v) + "</div>";
    }).join("");
  }

  async function renderHome() {
    const view = $("#view");
    view.innerHTML = '<div class="promo"><div class="promo-ico">' + P.envelope.replace("<path", '<svg viewBox="0 0 24 24"').replace(/$/, "") + '</div><div><h2>Your local feeder hub</h2><p>See what happened at home — all on your own network</p></div>' +
      '<button class="promo-go" data-go="birds/review" type="button" aria-label="Open review queue">' + (S.pending ? '<span class="badge">' + (S.pending > 99 ? "99+" : S.pending) + "</span>" : "") + icon("arrowRight") + "</button></div>" +
      '<div class="home-grid"><div class="stack" id="home-left">' + cameraCardHtml() + '<div id="today-desktop"></div></div>' +
      '<div class="side-stack" id="home-side"></div></div>';
    // envelope icon: build properly
    const promoIco = $(".promo-ico", view);
    promoIco.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true">' + P.envelope + "</svg>";

    const [, , , visitsR] = await Promise.all([loadStatus(), loadSummary(), S.settings ? Promise.resolve() : loadSettings(), api("/api/birds/visits?limit=6")]);
    if (S.route.tab !== "home") return;
    const left = $("#home-left");
    left.innerHTML = cameraCardHtml() + '<div id="today-desktop"></div>';
    const visits = visitsR.ok ? asArray(visitsR.data, ["visits", "items"]) : [];
    const wide = window.matchMedia("(min-width: 1100px)").matches;
    const today = todayStripHtml();
    if (wide) $("#today-desktop").innerHTML = today; 
    $("#home-side").innerHTML = (wide ? "" : today) +
      '<div class="card pad"><div class="card-title"><h3>Recent visitors</h3><button class="btn sm" data-go="birds/gallery" type="button">Gallery</button></div>' + recentVisitorsHtml(visits) + "</div>" +
      cameraHealthHtml();
    renderTopbar();
    renderNav();
    setupStage();
    bindTalk();
  }

  function cameraHealthHtml() {
    const st = cam();
    const sd = sdNumbers();
    const rows = [
      ["Status", cameraState() === "online" ? "Online" : titleCase(cameraState())],
      ["Battery", batteryText() + (isCharging() ? " · charging" : "")],
      ["Solar", st.solar == null && st.solar_state == null ? "—" : titleCase(String(st.solar ?? st.solar_state))],
      ["Wi-Fi", wifiLabel() + (st.rssi != null ? " (" + st.rssi + ")" : "")],
      ["SD card", sd.used != null && sd.total != null ? sd.used.toFixed(1) + " / " + sd.total.toFixed(1) + " GB" : sd.free != null ? sd.free.toFixed(1) + " GB free" : "—"],
      ["Last update", st.updated ? fmtTime(st.updated) : "—"],
    ];
    return '<div class="card pad"><div class="card-title"><h3>Camera health</h3><button class="btn sm" data-action="camera-settings" type="button">Settings</button></div>' +
      rows.map((r) => '<div class="setting-line" style="padding:6px 0;border-bottom:1px solid var(--line)"><span class="muted small">' + r[0] + '</span><strong style="font-weight:600;font-size:14px">' + esc(r[1]) + "</strong></div>").join("") + "</div>";
  }

  async function setupStage() {
    const img = $("#stage-img"), vid = $("#stage-video"), ph = $("#stage-ph");
    if (!img) return;
    // Try HLS first (native support only: Safari / iOS). No external player libraries.
    let hlsOk = false;
    try {
      const head = await fetch("/hls/index.m3u8", { method: "GET", headers: authHeaders(), credentials: "same-origin", cache: "no-store" });
      hlsOk = head.ok && (head.headers.get("content-type") || "").includes("mpegurl");
    } catch (e) { hlsOk = false; }
    if (!$("#stage-img")) return;
    if (hlsOk && vid.canPlayType("application/vnd.apple.mpegurl")) {
      vid.src = "/hls/index.m3u8";
      vid.muted = S.muted;
      vid.hidden = false; img.hidden = true; ph.hidden = true;
      S.hls = true;
      vid.onerror = () => { S.hls = false; vid.hidden = true; loadSnapshot(); };
    } else {
      S.hls = false;
      loadSnapshot();
    }
    const pill = $(".live-pill");
    if (pill) pill.outerHTML = liveStatePill();
  }

  function loadSnapshot() {
    const img = $("#stage-img"), ph = $("#stage-ph");
    if (!img) return;
    const probe = new Image();
    probe.onload = () => {
      if (!$("#stage-img")) return;
      img.src = probe.src; img.hidden = false; if (ph) ph.hidden = true; S.snapshotOk = true;
      const pill = $(".live-pill"); if (pill && S.hls !== true) pill.outerHTML = liveStatePill();
    };
    probe.onerror = () => { S.snapshotOk = false; if (img) img.hidden = true; if (ph) ph.hidden = false; };
    probe.src = "/snapshot.jpg?t=" + Date.now();
  }

  let recorder = null, recChunks = [], recCanvasTimer = null;
  async function toggleRecord(btn) {
    if (recorder && recorder.state === "recording") { recorder.stop(); return; }
    const vid = $("#stage-video"), img = $("#stage-img");
    if (typeof MediaRecorder === "undefined") { toast("Recording is not supported in this browser", true); return; }
    let stream = null;
    try {
      if (vid && !vid.hidden && vid.captureStream) stream = vid.captureStream();
      else if (img && !img.hidden) {
        const c = document.createElement("canvas");
        c.width = img.naturalWidth || 1280; c.height = img.naturalHeight || 720;
        const ctx = c.getContext("2d");
        const draw = () => { try { ctx.drawImage(img, 0, 0, c.width, c.height); } catch (e) {} };
        draw();
        recCanvasTimer = setInterval(() => { loadSnapshot(); setTimeout(draw, 800); }, 2000);
        stream = c.captureStream(5);
      }
    } catch (e) { stream = null; }
    if (!stream) { toast("Nothing to record yet — waiting for video or a snapshot", true); return; }
    try {
      recChunks = [];
      recorder = new MediaRecorder(stream);
      recorder.ondataavailable = (e) => { if (e.data && e.data.size) recChunks.push(e.data); };
      recorder.onstop = () => {
        if (recCanvasTimer) { clearInterval(recCanvasTimer); recCanvasTimer = null; }
        const blob = new Blob(recChunks, { type: recorder.mimeType || "video/webm" });
        if (blob.size) downloadBlob(blob, "roost-recording-" + new Date().toISOString().replace(/[:.]/g, "-") + ".webm");
        recorder = null;
        const b = $('[data-action="record"]'); if (b) b.classList.remove("on");
        toast("Recording saved to your downloads");
      };
      recorder.start();
      btn.classList.add("on");
      toast("Recording… tap again to stop");
    } catch (e) { toast("Could not start recording", true); }
  }

  async function saveSnapshot() {
    const vid = $("#stage-video"), img = $("#stage-img");
    try {
      if (vid && !vid.hidden && vid.videoWidth) {
        const c = document.createElement("canvas"); c.width = vid.videoWidth; c.height = vid.videoHeight;
        c.getContext("2d").drawImage(vid, 0, 0);
        c.toBlob((b) => { if (b) { downloadBlob(b, "roost-snapshot-" + Date.now() + ".jpg"); toast("Snapshot saved"); } }, "image/jpeg", 0.92);
        return;
      }
    } catch (e) {}
    const r = await apiBlob("/snapshot.jpg?t=" + Date.now());
    if (r.ok && r.blob && r.blob.size && (r.blob.type || "").startsWith("image")) { downloadBlob(r.blob, "roost-snapshot-" + Date.now() + ".jpg"); toast("Snapshot saved"); }
    else toast("No snapshot available yet", true);
    void img;
  }

  function toggleFullscreen() {
    const stage = $("#stage");
    if (!stage) return;
    const doc = document;
    if (doc.fullscreenElement || doc.webkitFullscreenElement) { (doc.exitFullscreen || doc.webkitExitFullscreen).call(doc); return; }
    const fn = stage.requestFullscreen || stage.webkitRequestFullscreen;
    if (fn) { try { fn.call(stage); } catch (e) { toast("Fullscreen unavailable", true); } }
    else { const v = $("#stage-video"); if (v && v.webkitEnterFullscreen) v.webkitEnterFullscreen(); else toast("Fullscreen unavailable", true); }
  }

  function commandMessage(r, sent, notConnected) {
    if (!r.ok) return [r.error || "Command failed", true];
    const d = r.data && typeof r.data === "object" ? r.data : {};
    if (d.applied_to_camera) return [sent, false];
    return [notConnected || d.message || "Recorded by Roost; the camera's local control link isn't connected yet", false];
  }

  async function sendCommand(command, extra) {
    const r = await api("/api/ha/command", { method: "POST", json: Object.assign({ command }, extra || {}) });
    return r;
  }

  async function audibleAlarm() {
    const ok = await confirmDialog({ title: "Sound the audible alarm?", message: "This asks the camera to play its alarm sound through the speaker.", confirm: "Sound alarm", danger: true });
    if (!ok) return;
    const r = await sendCommand("audible_alarm");
    const m = commandMessage(r, "Alarm command sent", "Alarm request recorded by Roost, but the camera's local control link isn't connected yet");
    toast(m[0], m[1]);
  }

  async function magicPix() {
    if (!S.settings) await loadSettings();
    const cur = S.settings && S.settings.image ? Number(S.settings.image.nightVisionMode) === 1 : false;
    const ok = await saveSettings({ image: { nightVisionMode: cur ? 0 : 1 } }, true);
    if (ok) { toast("MagicPix (low-light night vision) " + (cur ? "off" : "on") + (S.applied === false ? " — saved on Roost server" : "")); render(); }
  }

  function openMore() {
    const white = S.settings && S.settings.image ? Number(S.settings.image.whiteLight) === 1 : false;
    openSheet({
      title: "More",
      body:
        '<button class="menu-item" data-more="white" type="button">' + icon("bulb") + '<span>White Light<small>' + (white ? "Currently on" : "Currently off") + "</small></span></button>" +
        '<button class="menu-item" data-more="sleep" type="button">' + icon("moonSleep") + "<span>Sleep Now<small>Ask the camera to enter its sleep mode</small></span></button>" +
        '<button class="menu-item" data-more="refresh" type="button">' + icon("refresh") + "<span>Refresh<small>Reload status and latest snapshot</small></span></button>" +
        '<button class="menu-item" data-more="settings" type="button">' + icon("gear") + "<span>Camera Settings</span></button>",
      onMount: (el) => {
        $$("[data-more]", el).forEach((b) => b.addEventListener("click", async () => {
          const a = b.dataset.more;
          closeOverlay();
          if (a === "white") {
            const ok = await saveSettings({ image: { whiteLight: white ? 0 : 1 } }, true);
            if (ok) toast("White light " + (white ? "off" : "on") + (S.applied === false ? " — saved on Roost server" : ""));
          } else if (a === "sleep") {
            const r = await sendCommand("sleep_now");
            const m = commandMessage(r, "Sleep command sent", "Sleep request recorded by Roost, but the camera's local control link isn't connected yet");
            toast(m[0], m[1]);
          } else if (a === "refresh") {
            await Promise.all([loadStatus(), loadSummary()]);
            render(); toast("Refreshed");
          } else if (a === "settings") go("settings");
        }));
      },
    });
  }

  function bindTalk() {
    const btn = $("#talk-btn");
    if (!btn) return;
    const label = $("#talk-label"), status = $("#talk-status");
    let active = false;
    const start = async (e) => {
      e.preventDefault();
      if (active) return;
      active = true;
      btn.classList.add("active"); label.textContent = "Release to stop"; status.textContent = "Connecting talk channel…";
      const r = await sendCommand("talk_start");
      if (!active) { sendCommand("talk_stop"); status.textContent = ""; return; }
      const talk = r.data && r.data.state && r.data.state.controls && r.data.state.controls.talk;
      if (r.ok && talk && talk.active) status.textContent = "Talking";
      else if (r.ok) status.textContent = "Talk requested, but two-way audio isn't connected to the camera yet";
      else status.textContent = r.error || "Talk unavailable";
    };
    const stop = async () => {
      if (!active) return;
      active = false;
      btn.classList.remove("active"); label.textContent = "Press to speak";
      await sendCommand("talk_stop");
    };
    btn.addEventListener("pointerdown", start);
    btn.addEventListener("pointerup", stop);
    btn.addEventListener("pointerleave", stop);
    btn.addEventListener("pointercancel", stop);
    btn.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) start(e); });
    btn.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") stop(); });
  }

  /* ------------------------------------------------------------------ */
  /* BIRDS                                                               */
  /* ------------------------------------------------------------------ */
  function visitLabel(v) {
    if (!v) return "Unknown";
    if (v.empty || v.status === "empty") return "Empty / no bird";
    return v.species || "Unidentified";
  }
  function visitStatus(v) {
    if (!v) return "pending";
    if (v.empty || v.status === "empty") return "empty";
    if (v.verified || v.status === "verified") return "verified";
    if (v.status === "identified") return "identified";
    return v.status || "pending";
  }
  function statusPill(v) {
    const s = visitStatus(v);
    const cls = s === "verified" ? "ok" : s === "empty" ? "" : s === "identified" ? "accent" : "warn";
    return '<span class="pill ' + cls + '">' + esc(titleCase(s)) + "</span>";
  }
  function mediaThumb(v) {
    if (v && v.snapshot_url) return '<img src="' + esc(v.snapshot_url) + '" alt="" loading="lazy" onerror="this.replaceWith(Object.assign(document.createElement(\'span\'),{className:\'thumb\'}))">';
    return "";
  }

  async function fetchVisits(params) {
    const q = new URLSearchParams(Object.assign({ limit: "200" }, params || {}));
    const r = await api("/api/birds/visits?" + q.toString());
    return r.ok ? asArray(r.data, ["visits", "items", "results"]) : [];
  }

  function birdsSubnav() {
    return '<div class="subnav" role="tablist">' + BIRD_VIEWS.map((v) => {
      const c = v.id === "review" && S.pending ? '<span class="count">' + (S.pending > 99 ? "99+" : S.pending) + "</span>" : "";
      return '<button role="tab" class="' + (S.route.sub === v.id ? "on" : "") + '" data-go="birds/' + v.id + '" type="button">' + v.label + c + "</button>";
    }).join("") + "</div>";
  }

  async function renderBirds() {
    const view = $("#view");
    view.innerHTML = birdsSubnav() + '<div id="birds-body"><div class="card"><div class="empty"><span class="skeleton" style="width:160px;height:14px"></span></div></div></div>';
    await loadSummary();
    if (S.route.tab !== "birds") return;
    const nav = $(".subnav", view);
    if (nav) nav.outerHTML = birdsSubnav();
    renderNav();
    const sub = S.route.sub;
    if (sub === "review") return renderReview();
    if (sub === "gallery") return renderGallery();
    if (sub === "patterns") return renderPatterns();
    if (sub === "dataset") return renderDataset();
    return renderBirdsOverview();
  }

  async function renderBirdsOverview() {
    const body = $("#birds-body");
    const [visits, speciesR] = await Promise.all([fetchVisits({ limit: "12" }), api("/api/birds/species")]);
    if (!$("#birds-body") || S.route.sub !== "overview") return;
    const s = S.summary || {};
    const today = s.today || {};
    const todaySpecies = Array.isArray(today.species) ? today.species : [];
    const week = s.week && Array.isArray(s.week.species) ? s.week.species : [];
    const all = s.all_time || {};
    const allSpecies = Array.isArray(all.species) ? all.species : [];
    const observed = speciesR.ok && speciesR.data ? asArray(speciesR.data, ["observed"]) : [];
    const uniqueToday = todaySpecies.length;
    const uniqueAll = observed.length || allSpecies.length;
    body.innerHTML =
      '<div class="kpi-grid">' +
        kpi("birds", "", today.visits ?? "—", "Visits today") +
        kpi("sparkle", "blue", uniqueToday, "Species today") +
        kpi("clock", "warn", s.pending_review ?? "—", "Pending review", "birds/review") +
        kpi("chart", "purple", all.visits ?? "—", "All-time visits · " + uniqueAll + " species") +
      "</div>" +
      '<div class="two-col section-gap">' +
        '<div class="card pad"><div class="card-title"><h3>Today\'s leaderboard</h3><button class="btn sm" data-go="birds/patterns" type="button">Patterns</button></div>' + speciesBars(todaySpecies, 8) + "</div>" +
        '<div class="card pad"><div class="card-title"><h3>Last 7 days</h3></div>' + speciesBars(week.length ? week : allSpecies, 8) + "</div>" +
      "</div>" +
      '<div class="card pad section-gap"><div class="card-title"><h3>Recent visitors</h3><button class="btn sm" data-go="birds/gallery" type="button">Open gallery</button></div>' +
        (visits.length ? '<div class="visitor-grid">' + visits.map(visitCard).join("") + "</div>" : '<div class="empty">' + icon("birds") + "<strong>No visits yet</strong><span>Visits appear when the camera uploads snapshots or clips.</span></div>") +
      "</div>";
  }
  function kpi(ico, color, value, label, link) {
    return '<div class="kpi"' + (link ? ' data-go="' + link + '" style="cursor:pointer"' : "") + '><div class="k-ico ' + color + '">' + icon(ico) + '</div><div class="v">' + esc(value) + '</div><div class="k">' + esc(label) + "</div></div>";
  }
  function visitCard(v) {
    const conf = pct(v.confidence);
    return '<button class="media-card" data-visit="' + esc(v.id) + '" type="button">' +
      '<div class="mc-img">' + (v.snapshot_url ? '<img src="' + esc(v.snapshot_url) + '" alt="" loading="lazy">' : icon(v.clip_url ? "videoSet" : "birds")) +
      statusPill(v) + (v.clip_url ? '<span class="clip-flag">' + icon("play") + "Clip</span>" : "") + "</div>" +
      '<div class="mc-body"><strong>' + esc(visitLabel(v)) + "</strong><span>" + esc(fmtTime(v.time || v.ts)) + (conf != null && !v.empty ? " · " + conf + "%" : "") + "</span></div></button>";
  }

  /* Review queue */
  async function loadReviewQueue() {
    const r = await api("/api/birds/review?limit=200");
    let items;
    if (r.ok) items = asArray(r.data, ["visits", "items", "queue", "review"]);
    else items = await fetchVisits({ status: "pending", limit: "200" });
    items = items.filter((v) => v && !v.empty && visitStatus(v) !== "verified");
    S.review.items = items;
    S.review.loaded = true;
    if (S.review.index >= items.length) S.review.index = Math.max(0, items.length - 1);
    S.pending = items.length;
    return items;
  }

  async function renderReview() {
    const body = $("#birds-body");
    await loadReviewQueue();
    if (!$("#birds-body") || S.route.sub !== "review") return;
    drawReview();
    renderNav();
  }

  function drawReview() {
    const body = $("#birds-body");
    if (!body) return;
    const items = S.review.items;
    if (!items.length) {
      body.innerHTML = '<div class="card"><div class="empty">' + icon("check") + "<strong>Review queue is clear</strong><span>Every visit has been confirmed, corrected, or marked empty.</span><button class=\"btn soft\" data-go=\"birds/gallery\" type=\"button\">Browse gallery</button></div></div>";
      return;
    }
    const i = S.review.index;
    const v = items[i];
    const conf = pct(v.confidence);
    const media = v.clip_url
      ? '<video src="' + esc(v.clip_url) + '" controls playsinline preload="metadata"' + (v.snapshot_url ? ' poster="' + esc(v.snapshot_url) + '"' : "") + "></video>"
      : v.snapshot_url ? '<img src="' + esc(v.snapshot_url) + '" alt="Visit snapshot">' : icon("birds");
    body.innerHTML =
      '<div class="review-layout"><div class="review-card">' +
        '<div class="review-media">' + media + "</div>" +
        '<div class="review-body">' +
          '<div class="review-detect"><div class="grow"><div class="muted small">Detected species</div><h3>' + esc(v.species || "Unidentified") + "</h3></div>" +
            (conf != null ? '<span class="conf">Confidence<div class="bar-track"><i style="width:' + conf + '%"></i></div><b>' + conf + "%</b></span>" : "") + statusPill(v) + "</div>" +
          '<div class="muted small">Visit #' + esc(v.id) + " · " + esc(fmtTime(v.time || v.ts)) + (v.camera ? " · " + esc(titleCase(v.camera)) : "") + "</div>" +
          '<div class="form-grid"><label class="field">Correct species<input id="rv-species" list="species-list" placeholder="Start typing a species" value="' + esc(v.species || "") + '"></label>' +
          '<label class="field">Notes<input id="rv-notes" placeholder="Optional notes" value="' + esc(v.notes || "") + '"></label></div>' +
          '<div class="review-actions">' +
            '<button class="btn primary" data-rv="confirm" type="button">' + icon("check") + "Confirm</button>" +
            '<button class="btn soft" data-rv="correct" type="button">' + icon("feedback") + "Save correction</button>" +
            '<button class="btn" data-rv="empty" type="button">' + icon("x") + "Mark empty</button>" +
          "</div>" +
          '<div class="row"><button class="btn sm" data-rv="prev" type="button"' + (i === 0 ? " disabled" : "") + ">" + icon("chevLeft") + 'Previous</button><span class="muted small grow" style="text-align:center">' + (i + 1) + " of " + items.length + '</span><button class="btn sm" data-rv="next" type="button"' + (i >= items.length - 1 ? " disabled" : "") + ">Skip" + icon("chevRight") + "</button></div>" +
        "</div></div>" +
        '<div class="card pad"><div class="card-title"><h3>Queue</h3><span class="pill warn">' + items.length + " pending</span></div>" +
          '<div class="queue-list">' + items.map((q, idx) => '<button class="queue-item' + (idx === i ? " on" : "") + '" data-rv-jump="' + idx + '" type="button">' +
            (q.snapshot_url ? '<img class="thumb" src="' + esc(q.snapshot_url) + '" alt="" loading="lazy">' : '<span class="thumb">' + icon("birds") + "</span>") +
            '<div class="qi-main"><strong>' + esc(q.species || "Unidentified") + "</strong><span>" + esc(fmtTime(q.time || q.ts)) + "</span></div></button>").join("") + "</div></div>" +
      "</div>";
  }

  async function reviewAction(action) {
    const items = S.review.items;
    const v = items[S.review.index];
    if (!v) return;
    const notes = ($("#rv-notes") || {}).value;
    const species = (($("#rv-species") || {}).value || "").trim();
    let r;
    if (action === "confirm") {
      r = await api("/api/birds/review/" + v.id + "/confirm", { method: "POST", json: Object.assign(notes != null ? { notes } : {}, species && species !== (v.species || "") ? { species } : {}) });
      if (!r.ok && r.missing) r = await api("/api/birds/visits/" + v.id, { method: "PATCH", json: Object.assign({ verified: true }, species ? { species } : {}, notes != null ? { notes } : {}) });
      if (r.ok) toast("Confirmed " + (species || v.species || "visit"));
    } else if (action === "correct") {
      if (!species) { toast("Enter the correct species first", true); return; }
      r = await api("/api/birds/visits/" + v.id, { method: "PATCH", json: Object.assign({ species, verified: true }, notes != null ? { notes } : {}) });
      if (r.ok) toast("Saved as " + species);
    } else if (action === "empty") {
      r = await api("/api/birds/review/" + v.id + "/empty", { method: "POST", json: notes ? { notes } : {} });
      if (!r.ok && r.missing) r = await api("/api/birds/visits/" + v.id, { method: "PATCH", json: { empty: true } });
      if (r.ok) toast("Marked as empty");
    }
    if (!r) return;
    if (!r.ok) { toast(r.error || "Could not update visit", true); return; }
    items.splice(S.review.index, 1);
    if (S.review.index >= items.length) S.review.index = Math.max(0, items.length - 1);
    S.pending = items.length;
    drawReview(); renderNav();
    const nav = $(".subnav"); if (nav) nav.outerHTML = birdsSubnav();
  }

  /* Gallery */
  async function renderGallery() {
    const body = $("#birds-body");
    if (!S.species) await loadSpecies();
    body.innerHTML =
      '<div class="filterbar">' +
        '<label class="search">' + icon("search") + '<input class="input" id="gal-q" placeholder="Search species or notes" value="' + esc(S.gallery.q) + '"></label>' +
        '<select class="input" id="gal-species"><option value="">All species</option>' + (S.species || []).map((n) => '<option' + (S.gallery.species === n ? " selected" : "") + ">" + esc(n) + "</option>").join("") + "</select>" +
        '<div class="seg" id="gal-status">' + ["all", "verified", "pending", "empty"].map((s) => '<button data-gs="' + s + '" class="' + (S.gallery.status === s ? "on" : "") + '" type="button">' + titleCase(s) + "</button>").join("") + "</div>" +
      "</div>" +
      '<div id="gal-grid"></div>';
    $("#gal-q").addEventListener("input", (e) => { S.gallery.q = e.target.value; drawGallery(); });
    $("#gal-species").addEventListener("change", (e) => { S.gallery.species = e.target.value; loadGallery(); });
    $$("#gal-status [data-gs]").forEach((b) => b.addEventListener("click", () => {
      S.gallery.status = b.dataset.gs;
      $$("#gal-status [data-gs]").forEach((x) => x.classList.toggle("on", x === b));
      loadGallery();
    }));
    await loadGallery();
  }

  async function loadGallery() {
    const grid = $("#gal-grid");
    if (!grid) return;
    grid.innerHTML = '<div class="visitor-grid">' + Array.from({ length: 4 }).map(() => '<div class="skeleton" style="aspect-ratio:4/3.6"></div>').join("") + "</div>";
    const params = new URLSearchParams({ limit: "200" });
    if (S.gallery.species) params.set("species", S.gallery.species);
    if (S.gallery.status !== "all") params.set("status", S.gallery.status);
    const r = await api("/api/birds/gallery?" + params.toString());
    let items;
    if (r.ok) items = asArray(r.data, ["visits", "items", "gallery", "results"]);
    else {
      const p = { limit: "300" };
      if (S.gallery.species) p.species = S.gallery.species;
      items = await fetchVisits(p);
    }
    if (S.gallery.status !== "all") items = items.filter((v) => {
      const s = visitStatus(v);
      if (S.gallery.status === "pending") return s === "pending" || s === "identified";
      return s === S.gallery.status;
    });
    if (S.gallery.species) items = items.filter((v) => !v.species || v.species === S.gallery.species || S.gallery.status === "empty");
    S.galleryItems = items;
    drawGallery();
  }

  function drawGallery() {
    const grid = $("#gal-grid");
    if (!grid) return;
    const q = (S.gallery.q || "").toLowerCase().trim();
    let items = S.galleryItems || [];
    if (q) items = items.filter((v) => (visitLabel(v) + " " + (v.notes || "") + " " + (v.camera || "")).toLowerCase().includes(q));
    grid.innerHTML = items.length
      ? '<p class="muted small" style="margin:0 2px 10px">' + items.length + " item" + (items.length === 1 ? "" : "s") + '</p><div class="visitor-grid">' + items.map(visitCard).join("") + "</div>"
      : '<div class="card"><div class="empty">' + icon("image") + "<strong>No matching visits</strong><span>Try a different species, status, or search.</span></div></div>";
  }

  /* Lightbox / visit detail */
  async function openVisit(id) {
    let v = (S.galleryItems || []).concat(S.review.items || []).find((x) => String(x.id) === String(id));
    const r = await api("/api/birds/visits/" + id);
    if (r.ok && r.data) v = r.data.visit || r.data;
    if (!v) { toast("Visit not found", true); return; }
    if (!S.species) loadSpecies();
    const conf = pct(v.confidence);
    const root = $("#overlay-root");
    const media = v.clip_url
      ? '<video src="' + esc(v.clip_url) + '" controls playsinline' + (v.snapshot_url ? ' poster="' + esc(v.snapshot_url) + '"' : "") + "></video>"
      : v.snapshot_url ? '<img src="' + esc(v.snapshot_url) + '" alt="Visit snapshot">' : '<div style="color:#9aa6ad;padding:40px">No media for this visit</div>';
    root.innerHTML = '<div class="overlay lightbox" data-overlay><div class="lb-inner">' +
      '<div class="lb-media">' + media + "</div>" +
      '<div class="lb-side"><div class="row"><h2 class="grow" style="font-size:20px">' + esc(visitLabel(v)) + "</h2>" + statusPill(v) + '<button class="icon-btn" data-close type="button" aria-label="Close">' + icon("x") + "</button></div>" +
      '<div class="muted small">Visit #' + esc(v.id) + " · " + esc(fmtTime(v.time || v.ts)) + (conf != null && !v.empty ? " · " + conf + "% confidence" : "") + "</div>" +
      '<label class="field">Species<input id="lb-species" list="species-list" value="' + esc(v.species || "") + '"></label>' +
      '<label class="field">Notes<textarea id="lb-notes" rows="3">' + esc(v.notes || "") + "</textarea></label>" +
      '<div class="review-actions"><button class="btn primary" data-lb="save" type="button">Save</button><button class="btn" data-lb="verify" type="button">' + icon("check") + 'Confirm</button><button class="btn" data-lb="empty" type="button">Mark empty</button></div>' +
      (v.clip_url ? '<a class="btn sm" href="' + esc(v.clip_url) + '" download>' + icon("download") + "Download clip</a>" : "") +
      (v.snapshot_url ? '<a class="btn sm" href="' + esc(v.snapshot_url) + '" download>' + icon("download") + "Download snapshot</a>" : "") +
      "</div></div></div>";
    document.body.style.overflow = "hidden";
    const ov = $("[data-overlay]", root);
    ov.addEventListener("mousedown", (e) => { if (e.target === ov) closeOverlay(); });
    $("[data-close]", root).addEventListener("click", closeOverlay);
    $$("[data-lb]", root).forEach((b) => b.addEventListener("click", async () => {
      const a = b.dataset.lb;
      const species = $("#lb-species", root).value.trim();
      const notes = $("#lb-notes", root).value;
      let res;
      if (a === "empty") {
        res = await api("/api/birds/review/" + v.id + "/empty", { method: "POST", json: {} });
        if (!res.ok && res.missing) res = await api("/api/birds/visits/" + v.id, { method: "PATCH", json: { empty: true, notes } });
      } else if (a === "verify") {
        res = await api("/api/birds/review/" + v.id + "/confirm", { method: "POST", json: Object.assign({ notes }, species && species !== (v.species || "") ? { species } : {}) });
        if (!res.ok && res.missing) res = await api("/api/birds/visits/" + v.id, { method: "PATCH", json: Object.assign({ verified: true, notes }, species ? { species } : {}) });
      } else {
        res = await api("/api/birds/visits/" + v.id, { method: "PATCH", json: Object.assign({ notes }, species ? { species, verified: true } : {}) });
      }
      if (!res.ok) { toast(res.error || "Could not update visit", true); return; }
      toast("Visit updated");
      closeOverlay();
      if (S.route.tab === "birds") renderBirds();
    }));
  }

  /* Patterns */
  function computePatterns(visits, days) {
    const hours = Array.from({ length: 24 }, (_, h) => ({ hour: h, count: 0 }));
    const dayMap = {};
    const sp = {};
    const since = Date.now() - days * 86400000;
    visits.forEach((v) => {
      const t = toMs(v.ts || v.time);
      if (!t || v.empty) return;
      const d = new Date(t);
      if (v.species) hours[d.getHours()].count++;
      const key = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
      if (t >= since) dayMap[key] = (dayMap[key] || 0) + 1;
      if (!v.species) return;
      const s = sp[v.species] || (sp[v.species] = { species: v.species, count: 0, confSum: 0, confN: 0, hours: Array(24).fill(0), first: t, last: t });
      s.count++;
      const c = pct(v.confidence); if (c != null) { s.confSum += c; s.confN++; }
      s.hours[d.getHours()]++;
      s.first = Math.min(s.first, t); s.last = Math.max(s.last, t);
    });
    const trend = [];
    for (let i = days - 1; i >= 0; i--) {
      const d = new Date(); d.setHours(0, 0, 0, 0); d.setDate(d.getDate() - i);
      const key = d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
      trend.push({ date: key, label: d.toLocaleDateString(undefined, days > 7 ? { month: "numeric", day: "numeric" } : { weekday: "short" }), count: dayMap[key] || 0 });
    }
    const species = Object.values(sp).map((s) => ({
      species: s.species, count: s.count, avg_confidence: s.confN ? s.confSum / s.confN : null,
      peak_hour: s.hours.indexOf(Math.max.apply(null, s.hours)), first_seen: s.first, last_seen: s.last,
    })).sort((a, b) => b.count - a.count);
    return { hours, trend, species };
  }

  function normalizeHours(h) {
    if (!h) return null;
    if (Array.isArray(h)) {
      if (h.length === 24 && typeof h[0] === "number") return h.map((c, i) => ({ hour: i, count: c }));
      const out = Array.from({ length: 24 }, (_, i) => ({ hour: i, count: 0 }));
      h.forEach((x) => { const hr = num(x.hour ?? x.h); if (hr != null && hr >= 0 && hr < 24) out[hr].count = num(x.count ?? x.visits, 0); });
      return out;
    }
    if (typeof h === "object") {
      return Array.from({ length: 24 }, (_, i) => ({ hour: i, count: num(h[i] ?? h[String(i)], 0) }));
    }
    return null;
  }

  async function renderPatterns() {
    const body = $("#birds-body");
    const days = S.patternDays;
    const [r, visits] = await Promise.all([api("/api/birds/patterns?days=" + days), fetchVisits({ limit: "500" })]);
    if (!$("#birds-body") || S.route.sub !== "patterns") return;
    const local = computePatterns(visits, days);
    let hours = local.hours, trend = local.trend, species = local.species;
    if (r.ok && r.data && typeof r.data === "object") {
      const d = r.data;
      hours = normalizeHours(d.hours || d.hourly || d.by_hour || d.activity) || hours;
      const tr = asArray(d.trend || d.daily || d.days || d, ["trend", "daily", "days"]);
      if (tr.length) trend = tr.map((x) => ({ date: x.date || x.day, label: x.label || shortDate(x.date || x.day, days), count: num(x.count ?? x.visits, 0) }));
      const sp = asArray(d.species_stats || d.species || d, ["species_stats", "species", "species_table"]);
      if (sp.length) species = sp.map((x) => typeof x === "string" ? { species: x } : x);
    }
    if (trend.length > S.trendDays) trend = trend.slice(-S.trendDays);
    trend = trend.map((t) => Object.assign({}, t, { label: shortDate(t.date, S.trendDays) }));
    const maxH = Math.max.apply(null, hours.map((h) => h.count).concat([1]));
    const maxT = Math.max.apply(null, trend.map((h) => h.count).concat([1]));
    const peak = hours.reduce((a, b) => (b.count > a.count ? b : a), hours[0]);
    body.innerHTML =
      '<div class="card pad"><div class="card-title"><h3>Activity by hour</h3><span class="pill accent">' + (peak && peak.count ? "Peak " + hourLabel(peak.hour) : "No data") + "</span></div>" +
        '<div class="chart-hours">' + hours.map((h) => '<div class="h' + (h.count ? "" : " zero") + '" title="' + hourLabel(h.hour) + ": " + h.count + ' visits"><i style="height:' + Math.max(2, Math.round((h.count / maxH) * 100)) + '%"></i></div>').join("") + "</div>" +
        '<div class="chart-axis">' + hours.map((h) => "<span>" + (h.hour % 3 === 0 ? h.hour : "") + "</span>").join("") + "</div>" +
      "</div>" +
      '<div class="card pad section-gap"><div class="card-title"><h3>Visit trend</h3><div class="seg"><button data-trend="7" class="' + (S.trendDays === 7 ? "on" : "") + '" type="button">7 days</button><button data-trend="30" class="' + (S.trendDays === 30 ? "on" : "") + '" type="button">30 days</button></div></div>' +
        '<div class="trend">' + trend.map((t) => '<div class="t' + (t.count ? "" : " zero") + '" title="' + esc(t.date) + ": " + t.count + '"><b>' + (t.count || "") + '</b><i style="height:' + Math.max(2, Math.round((t.count / maxT) * 100)) + '%"></i><span>' + esc(trend.length > 10 ? (trend.indexOf(t) % 3 === 0 ? t.label : "") : t.label) + "</span></div>").join("") + "</div>" +
      "</div>" +
      '<div class="card section-gap"><div class="card-title" style="padding:16px 18px 0"><h3>Species</h3><span class="muted small">' + species.length + " species</span></div>" +
        (species.length ? '<div class="table-wrap"><table class="data"><thead><tr><th>Species</th><th>Count</th><th>Avg confidence</th><th>Peak hour</th><th>First seen</th><th>Last seen</th></tr></thead><tbody>' +
          species.map((s) => { const c = pct(s.avg_confidence ?? s.confidence); const ph = s.peak_hour; return "<tr><td><strong>" + esc(s.species || s.name) + '</strong></td><td class="num">' + esc(s.count ?? "—") + '</td><td class="num">' + (c != null ? c + "%" : "—") + "</td><td>" + (ph != null && ph !== "" ? esc(typeof ph === "number" ? hourLabel(ph) : ph) : "—") + "</td><td>" + esc(s.first_seen ? fmtTime(s.first_seen, { month: "short", day: "numeric" }) : "—") + "</td><td>" + esc(s.last_seen ? fmtTime(s.last_seen) : "—") + "</td></tr>"; }).join("") +
          "</tbody></table></div>" : '<div class="empty">' + icon("birds") + "<span>No identified species yet.</span></div>") +
      "</div>";
    $$("[data-trend]", body).forEach((b) => b.addEventListener("click", () => { S.trendDays = Number(b.dataset.trend); S.patternDays = Math.max(S.patternDays, S.trendDays); renderPatterns(); }));
  }
  function shortDate(d, days) { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(d || "")); const t = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(d); if (isNaN(t.getTime())) return String(d || ""); return t.toLocaleDateString(undefined, days > 7 ? { month: "numeric", day: "numeric" } : { weekday: "short" }); }
  function hourLabel(h) { h = Number(h); const ap = h >= 12 ? "PM" : "AM"; const hh = h % 12 === 0 ? 12 : h % 12; return hh + " " + ap; }

  /* Dataset & model */
  async function renderDataset() {
    const body = $("#birds-body");
    const [ds, model, visits] = await Promise.all([api("/api/birds/dataset"), api("/api/birds/model"), fetchVisits({ limit: "500" })]);
    if (!$("#birds-body") || S.route.sub !== "dataset") return;
    let stats = {};
    if (ds.ok && ds.data && typeof ds.data === "object") stats = ds.data.stats || ds.data.dataset || ds.data;
    else {
      const verified = visits.filter((v) => visitStatus(v) === "verified").length;
      const empty = visits.filter((v) => visitStatus(v) === "empty").length;
      const pending = visits.filter((v) => ["pending", "identified"].includes(visitStatus(v))).length;
      const species = new Set(visits.filter((v) => v.species && !v.empty).map((v) => v.species)).size;
      stats = { total: visits.length, verified, labeled: verified + empty, empty, pending, species };
    }
    stats = Object.assign({}, stats, {
        total: stats.total ?? stats.total_visits, labeled: stats.labeled ?? stats.labeled_count,
        verified: stats.verified ?? stats.verified_count, empty: stats.empty ?? stats.empty_count,
        pending: stats.pending ?? stats.pending_count,
        species: stats.species ?? stats.species_count ?? (Array.isArray(stats.species_breakdown) ? stats.species_breakdown.length : undefined),
      });
    let m = {};
    if (model.ok && model.data && typeof model.data === "object") m = model.data.model || model.data.config || model.data;
    else {
      const c = await api("/api/birds/classifier");
      if (c.ok && c.data) m = c.data;
    }
    if (m.status && typeof m.status === "object") m = Object.assign({}, m, { note: m.note || m.status.note, active: m.active_backend || m.status.active });
    let supports = (m.supports || m.backends || ["onnx", "tflite", "huggingface", "speciesnet", "openai", "pending"]).slice();
    if (!supports.includes("auto")) supports.unshift("auto");
    const backend = m.backend || m.requested || m.bird_backend || "auto";
    const active = m.active || m.active_backend || "";
    const modelPath = m.model_path || m.bird_model_path || "";
    const endpoint = m.endpoint_url || m.vision_endpoint || m.endpoint || m.openai_base_url || m.bird_openai_base_url || "";
    const threshold = m.confidence_threshold ?? m.threshold ?? m.min_confidence ?? "";
    const kpis = [
      ["Total visits", stats.total ?? stats.total_visits ?? visits.length],
      ["Labeled", stats.labeled ?? stats.labeled_count ?? "—"],
      ["Verified", stats.verified ?? "—"],
      ["Marked empty", stats.empty ?? "—"],
      ["Pending", stats.pending ?? stats.pending_review ?? "—"],
      ["Species", stats.species ?? stats.species_count ?? (Array.isArray(stats.by_species) ? stats.by_species.length : "—")],
    ];
    body.innerHTML =
      '<div class="card pad"><div class="card-title"><h3>Labeled dataset</h3><div class="row"><button class="btn sm" data-export="csv" type="button">' + icon("download") + 'Export CSV</button><button class="btn sm" data-export="json" type="button">' + icon("download") + "Export JSON</button></div></div>" +
        (ds.ok ? "" : '<p class="muted small" style="margin-bottom:10px">Dataset endpoint not available yet — stats are computed from the visit log, and exports are generated in your browser.</p>') +
        '<div class="kpi-grid" style="grid-template-columns:repeat(3,minmax(0,1fr))">' + kpis.map((k) => '<div class="stat"><div class="k">' + k[0] + '</div><div class="v" style="font-size:22px">' + esc(k[1]) + "</div></div>").join("") + "</div>" +
      "</div>" +
      '<div class="two-col section-gap">' +
        '<div class="card pad"><div class="card-title"><h3>Classifier</h3>' + (active ? '<span class="pill ' + (active === "pending" ? "warn" : "ok") + '">' + esc(active === "pending" ? "Pending-review mode" : "Active: " + active) + "</span>" : "") + "</div>" +
          (m.note ? '<p class="muted small" style="margin-bottom:12px">' + esc(m.note) + "</p>" : "") +
          (!model.ok ? '<p class="muted small" style="margin-bottom:12px">Model settings endpoint not available yet. Status is read from the classifier; saving will work once it is wired.</p>' : "") +
          '<form id="model-form" class="stack" style="gap:12px">' +
            '<label class="field">Backend<select name="backend">' + supports.map((b) => "<option" + (String(b) === String(backend) ? " selected" : "") + ">" + esc(b) + "</option>").join("") + "</select></label>" +
            '<label class="field">Model path<input name="model_path" value="' + esc(modelPath) + '" placeholder="/data/models/birds.onnx"></label>' +
            '<label class="field">Vision endpoint URL<input name="vision_endpoint" value="' + esc(endpoint) + '" placeholder="http://vision-host:port/v1"></label>' +
            '<label class="field">Confidence threshold<input name="confidence_threshold" type="number" min="0" max="1" step="0.01" value="' + esc(threshold) + '" placeholder="0.50"></label>' +
            '<div class="row"><button class="btn primary" type="submit">Save classifier settings</button><span class="muted small" id="model-msg"></span></div>' +
          "</form></div>" +
        '<div class="card pad"><div class="card-title"><h3>Test Bird ID</h3></div>' +
          '<div class="dropzone" id="dropzone" tabindex="0" role="button" aria-label="Choose or drop a bird photo">' + icon("upload") + "<strong>Drop a photo here</strong><span>or click to choose an image</span></div>" +
          '<input type="file" id="id-file" accept="image/*" hidden>' +
          '<div id="id-result"></div>' +
        "</div>" +
      "</div>";
    $$("[data-export]", body).forEach((b) => b.addEventListener("click", () => exportDataset(b.dataset.export)));
    $("#model-form", body).addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const payload = { backend: fd.get("backend"), model_path: fd.get("model_path"), endpoint_url: fd.get("vision_endpoint") };
      if (fd.get("confidence_threshold") !== "") payload.confidence_threshold = Number(fd.get("confidence_threshold"));
      const r = await api("/api/birds/model", { method: "PUT", json: payload });
      const msg = $("#model-msg");
      if (r.ok) { toast("Classifier settings saved"); if (msg) msg.textContent = "Saved"; }
      else { toast(r.missing ? "Model settings endpoint isn't wired yet" : (r.error || "Save failed"), true); if (msg) msg.textContent = r.missing ? "Not available yet" : "Failed"; }
    });
    bindDropzone();
  }

  async function exportDataset(format) {
    const r = await apiBlob("/api/birds/dataset/export?format=" + format);
    if (r.ok && r.blob && r.blob.size && !(r.blob.type || "").includes("json") || (r.ok && format === "json" && r.blob && r.blob.size)) {
      downloadBlob(r.blob, "roost-bird-dataset." + format); toast("Export downloaded"); return;
    }
    if (r.status !== 404) { toast("Export failed: " + (r.error || (r.status ? "HTTP " + r.status : "server unreachable")), true); return; }
    const vr = await api("/api/birds/visits?limit=500");
    if (!vr.ok) { toast("Export failed: " + (vr.error || "could not load visits"), true); return; }
    const visits = asArray(vr.data, ["visits", "items", "results"]);
    if (format === "json") downloadBlob(new Blob([JSON.stringify({ visits }, null, 2)], { type: "application/json" }), "roost-bird-dataset.json");
    else {
      const cols = ["id", "time", "camera", "species", "confidence", "status", "verified", "empty", "notes", "snapshot_url", "clip_url"];
      const q = (v) => '"' + String(v ?? "").replace(/"/g, '""') + '"';
      const csv = [cols.join(",")].concat(visits.map((v) => cols.map((c) => q(v[c])).join(","))).join("\n");
      downloadBlob(new Blob([csv], { type: "text/csv" }), "roost-bird-dataset.csv");
    }
    toast("Exported from the visit log");
  }

  function bindDropzone() {
    const dz = $("#dropzone"), input = $("#id-file");
    if (!dz || !input) return;
    dz.addEventListener("click", () => input.click());
    dz.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); input.click(); } });
    ["dragenter", "dragover"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => dz.addEventListener(ev, (e) => { e.preventDefault(); dz.classList.remove("over"); }));
    dz.addEventListener("drop", (e) => { const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0]; if (f) identifyFile(f); });
    input.addEventListener("change", () => { if (input.files && input.files[0]) identifyFile(input.files[0]); });
  }

  async function identifyFile(file) {
    const out = $("#id-result");
    if (!out) return;
    if (!/^image\//.test(file.type || "")) { toast("Please choose an image file", true); return; }
    const url = URL.createObjectURL(file);
    out.innerHTML = '<div class="id-result"><img src="' + url + '" alt="Test image"><div><span class="skeleton" style="display:block;width:60%;height:18px"></span><p class="muted small" style="margin-top:8px">Identifying…</p></div></div>';
    const r = await api("/api/birds/identify", { method: "POST", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } });
    if (!$("#id-result")) return;
    if (!r.ok) {
      out.innerHTML = '<div class="id-result"><img src="' + url + '" alt="Test image"><div><strong>Identification unavailable</strong><p class="muted small">' + esc(r.error || "Request failed") + "</p></div></div>";
      return;
    }
    const res = (r.data && (r.data.result || r.data)) || {};
    const conf = pct(res.confidence);
    const dets = Array.isArray(res.detections) ? res.detections : [];
    const classifier = (r.data && r.data.classifier) || {};
    out.innerHTML = '<div class="id-result"><img src="' + url + '" alt="Test image"><div>' +
      '<div class="muted small">Result</div><h3 style="font-size:20px">' + esc(res.species || (res.status === "pending" ? "Needs manual review" : "No bird identified")) + "</h3>" +
      '<div class="row" style="margin-top:6px">' + (conf != null ? '<span class="conf">Confidence<div class="bar-track"><i style="width:' + conf + '%"></i></div><b>' + conf + "%</b></span>" : "") +
      (res.status ? '<span class="pill">' + esc(titleCase(res.status)) + "</span>" : "") + (res.backend || classifier.active ? '<span class="pill accent">' + esc(res.backend || classifier.active) + "</span>" : "") + "</div>" +
      (res.note || classifier.note ? '<p class="muted small" style="margin-top:8px">' + esc(res.note || classifier.note) + "</p>" : "") +
      (dets.length ? '<div class="small" style="margin-top:8px">' + dets.slice(0, 5).map((d) => esc((d.species || d.label || d.name || "detection") + (pct(d.confidence ?? d.score) != null ? " · " + pct(d.confidence ?? d.score) + "%" : ""))).join("<br>") + "</div>" : "") +
      "</div></div>";
  }

  /* ------------------------------------------------------------------ */
  /* LIBRARY                                                             */
  /* ------------------------------------------------------------------ */
  async function renderLibrary() {
    const view = $("#view");
    view.innerHTML = '<div class="card"><div class="empty"><span class="skeleton" style="width:160px;height:14px"></span></div></div>';
    const [clipsR, visits, ] = await Promise.all([api("/api/clips"), fetchVisits({ limit: "300" }), S.settings ? Promise.resolve() : loadSettings(), loadStatus()]);
    if (S.route.tab !== "library") return;
    const clips = clipsR.ok ? asArray(clipsR.data, ["clips", "items"]) : [];
    const snaps = visits.filter((v) => v.snapshot_url);
    const sd = sdNumbers();
    const sdMode = S.settings && S.settings.sd ? S.settings.sd.sdCardVideoMode : null;
    const type = S.library.type;
    const items = [];
    if (type !== "snapshots") clips.forEach((c) => items.push({ kind: "clip", t: toMs(c.mtime || c.ts || c.time), c }));
    if (type !== "clips") snaps.forEach((v) => items.push({ kind: "snapshot", t: toMs(v.ts || v.time), v }));
    items.sort((a, b) => (b.t || 0) - (a.t || 0));
    const groups = [];
    items.forEach((it) => {
      const day = it.t ? fmtDay(it.t) : "Unknown date";
      let g = groups.find((x) => x.day === day);
      if (!g) { g = { day, items: [] }; groups.push(g); }
      g.items.push(it);
    });
    const usedPct = sd.used != null && sd.total ? Math.min(100, Math.round((sd.used / sd.total) * 100)) : null;
    view.innerHTML =
      '<div class="two-col"><div class="card pad"><div class="card-title"><h3>SD Card Video</h3><span class="pill accent">' + esc(sdMode === "eventual" ? "Event" : sdMode ? titleCase(sdMode) : "—") + "</span></div>" +
        '<p class="muted small">The camera records motion events to its microSD card. Direct SD playback needs the local camera control channel; clips uploaded to Roost appear in the timeline below.</p></div>' +
        '<div class="card pad"><div class="card-title"><h3>Local Storage</h3><span class="muted small">' + (sd.used != null && sd.total != null ? sd.used.toFixed(1) + "GB/" + sd.total.toFixed(1) + "GB" : "—") + "</span></div>" +
        '<div class="storage-bar"><i style="width:' + (usedPct ?? 0) + '%"></i></div><p class="muted small" style="margin-top:8px">' + clips.length + " clip" + (clips.length === 1 ? "" : "s") + " · " + snaps.length + " snapshot" + (snaps.length === 1 ? "" : "s") + " stored on Roost</p></div></div>" +
      '<div class="filterbar section-gap"><div class="seg" id="lib-type">' + [["all", "All"], ["clips", "Clips"], ["snapshots", "Snapshots"]].map((x) => '<button data-lt="' + x[0] + '" class="' + (type === x[0] ? "on" : "") + '" type="button">' + x[1] + "</button>").join("") + "</div>" +
        '<span class="grow"></span><label class="btn sm" for="clip-upload" style="cursor:pointer">' + icon("upload") + 'Upload clip (test)</label><input type="file" id="clip-upload" accept="video/mp4,video/*" hidden></div>' +
      (groups.length ? '<div class="timeline">' + groups.map((g) => '<div class="tl-day"><h3>' + esc(g.day) + '</h3><div class="clip-grid">' + g.items.map(libraryItem).join("") + "</div></div>").join("") + "</div>"
        : '<div class="card"><div class="empty">' + icon("library") + "<strong>Nothing recorded yet</strong><span>Clips and snapshots uploaded by the camera will show up here.</span></div></div>");
    $$("#lib-type [data-lt]").forEach((b) => b.addEventListener("click", () => { S.library.type = b.dataset.lt; renderLibrary(); }));
    $("#clip-upload").addEventListener("change", async (e) => {
      const f = e.target.files && e.target.files[0];
      if (!f) return;
      toast("Uploading clip…");
      const headers = { "Content-Type": f.type || "video/mp4" };
      const dev = store.get("deviceToken", "");
      if (dev) headers["X-Device-Token"] = dev;
      const r = await api("/api/clip", { method: "POST", body: f, headers });
      if (r.ok) { toast("Clip uploaded"); renderLibrary(); }
      else if (r.status === 401) {
        openSheet({
          title: "Device token required",
          body: '<p class="muted small">Clip uploads use the camera device token. Enter it to test uploads from this browser.</p><label class="field">Device token<input id="dev-token" type="password" autocomplete="off"></label>',
          foot: '<button class="btn primary" data-save type="button">Save & retry</button>',
          onMount: (el) => $("[data-save]", el).addEventListener("click", async () => {
            store.set("deviceToken", $("#dev-token", el).value.trim());
            closeOverlay();
            const r2 = await api("/api/clip", { method: "POST", body: f, headers: { "Content-Type": f.type || "video/mp4", "X-Device-Token": store.get("deviceToken", "") } });
            if (r2.ok) { toast("Clip uploaded"); renderLibrary(); } else toast(r2.error || "Upload failed", true);
          }),
        });
      } else toast(r.error || "Upload failed", true);
    });
  }

  function libraryItem(it) {
    if (it.kind === "clip") {
      const c = it.c;
      return '<div class="clip-card"><video src="' + esc(c.url || ("/clips/" + c.file)) + '" controls preload="metadata" playsinline></video>' +
        '<div class="cc-body"><span class="pill accent">Clip</span><div class="grow"><strong>' + esc(c.file || "Clip") + "</strong><span>" + esc(it.t ? fmtClock(it.t) : "") + (c.bytes ? " · " + bytes(c.bytes) : "") + "</span></div>" +
        '<a class="icon-btn" href="' + esc(c.url || ("/clips/" + c.file)) + '" download aria-label="Download clip">' + icon("download") + "</a></div></div>";
    }
    const v = it.v;
    return '<div class="clip-card"><img src="' + esc(v.snapshot_url) + '" alt="" loading="lazy" data-visit="' + esc(v.id) + '" style="cursor:pointer">' +
      '<div class="cc-body"><span class="pill">Snapshot</span><div class="grow"><strong>' + esc(visitLabel(v)) + "</strong><span>" + esc(it.t ? fmtClock(it.t) : "") + "</span></div>" + statusPill(v) + "</div></div>";
  }

  /* ------------------------------------------------------------------ */
  /* USER                                                                */
  /* ------------------------------------------------------------------ */
  function renderUser() {
    const view = $("#view");
    const row = (action, ico, label, value, sub) => '<button class="list-row" data-user="' + action + '" type="button"><span class="li-ico">' + icon(ico) + '</span><span class="li-label">' + label + (sub ? "<small>" + sub + "</small>" : "") + "</span>" + (value ? '<span class="li-value">' + esc(value) + "</span>" : "") + '<span class="chev">' + icon("chevRight") + "</span></button>";
    view.innerHTML =
      '<div class="profile"><div class="profile-avatar">' + LOGO.replace('fill="#2fc4b2"', 'fill="rgba(255,255,255,.25)"') + '</div><div><h1>Roost Self-Hosted</h1><p>Local camera hub · ' + esc(homeName()) + "</p></div></div>" +
      '<div class="local-banner"><div class="grow"><h2>Private by design</h2><p>Camera video, bird visits, and settings stay on your own server. No cloud subscription required.</p></div><button class="btn" data-user="install" type="button">Setup guide</button></div>' +
      '<div class="list">' +
        row("devices", "device", "Device Management", S.cameraHidden ? "0 cameras" : "1 camera") +
        row("friend", "friend", "Add Friend's Device", "", "Open a camera shared with you") +
        row("ha", "ha", "Home Assistant &amp; MQTT", S.status && S.status.mqtt_enabled ? "MQTT on" : "") +
      "</div>" +
      '<div class="list">' +
        row("theme", "language", "Appearance", theme() === "dark" ? "Dark" : "Light") +
        row("location", "pin", "Home &amp; Location", homeName()) +
      "</div>" +
      '<div class="list">' +
        row("token", "key", "Access Token", store.get("token", "") ? "Set" : "Not set", "Only needed if Roost requires authentication") +
        row("install", "wrench", "Installation Guide") +
        row("about", "about", "About Roost") +
      "</div>";
  }

  function userAction(a) {
    if (a === "devices") return openDevices();
    if (a === "friend") return openFriend();
    if (a === "ha") return openHA();
    if (a === "theme") return openAppearance();
    if (a === "location") return openLocation();
    if (a === "token") return openToken();
    if (a === "install") return openSheet({ title: "Installation Guide", body: sdGuideHtml(""), onMount: bindSdGuide });
    if (a === "about") return openAbout();
  }

  async function openDevices() {
    await Promise.all([loadStatus(), loadSettings()]);
    const st = cam();
    openSheet({
      title: "Device Management",
      body: S.cameraHidden
        ? '<div class="empty">' + icon("camera") + "<strong>Camera hidden</strong><button class=\"btn soft\" data-unhide type=\"button\">Show camera again</button></div>"
        : '<div class="list"><div class="list-row static"><span class="cam-avatar" style="width:40px">' + FEEDER_SMALL + '</span><span class="li-label">' + esc(cameraName()) + "<small>" + esc(locationName()) + " · Battery " + esc(batteryText()) + " · Wi-Fi " + esc(wifiLabel()) + "</small></span>" + '<span class="pill ' + (cameraState() === "online" ? "ok" : "warn") + '">' + esc(titleCase(cameraState())) + "</span></div>" +
          '<button class="list-row" data-cs type="button"><span class="li-ico">' + icon("gear") + '</span><span class="li-label">Camera Settings</span><span class="chev">' + icon("chevRight") + "</span></button>" +
          '<button class="list-row" data-share type="button"><span class="li-ico">' + icon("share") + '</span><span class="li-label">Share</span><span class="chev">' + icon("chevRight") + "</span></button></div>" +
          '<div class="card pad"><div class="card-title"><h3>Telemetry</h3></div>' +
          [["Motion", st.motion == null ? "—" : st.motion ? "Detected" : "Clear"], ["Charging", st.charging == null ? "—" : isCharging() ? "Yes" : "No"], ["Solar", st.solar ?? st.solar_state ?? "—"], ["Dormancy", st.dormancy ?? "—"], ["Last event", st.last_event ? (typeof st.last_event === "object" ? (st.last_event.event || st.last_event.type || "event") : st.last_event) : "—"]]
            .map((r) => '<div class="setting-line" style="padding:6px 0"><span class="muted small">' + r[0] + "</span><strong style=\"font-weight:600;font-size:14px\">" + esc(titleCase(String(r[1]))) + "</strong></div>").join("") + "</div>",
      onMount: (el) => {
        const cs = $("[data-cs]", el); if (cs) cs.addEventListener("click", () => { closeOverlay(); go("settings"); });
        const sh = $("[data-share]", el); if (sh) sh.addEventListener("click", () => { closeOverlay(); openShare(); });
        const uh = $("[data-unhide]", el); if (uh) uh.addEventListener("click", () => { S.cameraHidden = false; store.set("cameraHidden", false); closeOverlay(); renderUser(); });
      },
    });
  }

  function openFriend() {
    openSheet({
      title: "Add Friend's Device",
      body: '<p class="muted small">Paste a share link or token that someone created in Roost under Camera Settings → Share.</p>' +
        '<label class="field">Share link or token<input id="friend-token" placeholder="https://…/share/… or token" autocomplete="off"></label>',
      foot: '<button class="btn primary" data-open type="button">Open shared camera</button>',
      onMount: (el) => $("[data-open]", el).addEventListener("click", () => {
        let v = $("#friend-token", el).value.trim();
        if (!v) { toast("Paste a share link or token", true); return; }
        const m = v.match(/\/share\/([^/?#\s]+)/);
        if (m) v = m[1];
        if (!/^[\w.\-~]+$/.test(v)) { toast("That doesn't look like a valid share token", true); return; }
        const list = store.get("friendShares", []);
        if (!list.includes(v)) { list.push(v); store.set("friendShares", list); }
        window.location.href = "/share/" + encodeURIComponent(v);
      }),
    });
  }

  function openAppearance() {
    openSheet({
      title: "Appearance",
      body: '<div class="seg" id="theme-seg"><button data-t="light" class="' + (theme() === "light" ? "on" : "") + '" type="button">' + icon("sun") + ' Light</button><button data-t="dark" class="' + (theme() === "dark" ? "on" : "") + '" type="button">' + icon("moon") + " Dark</button></div>",
      onMount: (el) => $$("[data-t]", el).forEach((b) => b.addEventListener("click", () => { setTheme(b.dataset.t); $$("[data-t]", el).forEach((x) => x.classList.toggle("on", x === b)); render(); })),
    });
  }

  function openLocation() {
    const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "";
    const savedTz = store.get("timezone", (S.summary && S.summary.timezone) || tz);
    let zones = [];
    try { zones = Intl.supportedValuesOf ? Intl.supportedValuesOf("timeZone") : []; } catch (e) { zones = []; }
    openSheet({
      title: "Home & Location",
      body: '<label class="field">Home name<input id="loc-home" value="' + esc(homeName()) + '" maxlength="40"></label>' +
        '<label class="field">Camera location label<input id="loc-name" value="' + esc(locationName()) + '" maxlength="40"></label>' +
        '<label class="field">Timezone' + (zones.length ? '<select id="loc-tz">' + zones.map((z) => "<option" + (z === savedTz ? " selected" : "") + ">" + esc(z) + "</option>").join("") + "</select>" : '<input id="loc-tz" value="' + esc(savedTz) + '">') + "</label>" +
        '<p class="muted small">Server timezone: ' + esc((S.summary && S.summary.timezone) || "—") + ". Display preferences are stored in this browser.</p>",
      foot: '<button class="btn primary" data-save type="button">Save</button>',
      onMount: (el) => $("[data-save]", el).addEventListener("click", () => {
        store.set("homeName", $("#loc-home", el).value.trim() || "My House");
        store.set("locationName", $("#loc-name", el).value.trim() || "Garden");
        store.set("timezone", $("#loc-tz", el).value);
        closeOverlay(); renderTopbar(); render(); toast("Saved");
      }),
    });
  }

  function openToken() {
    openSheet({
      title: "Access Token",
      body: '<p class="muted small">If this Roost server has an admin token configured, paste it here. It is stored only in this browser and sent as a Bearer token.</p><label class="field">Token<input id="acc-token" type="password" autocomplete="off" value="' + esc(store.get("token", "")) + '"></label>',
      foot: '<button class="btn" data-clear type="button">Clear</button><button class="btn primary" data-save type="button">Save</button>',
      onMount: (el) => {
        $("[data-save]", el).addEventListener("click", () => { store.set("token", $("#acc-token", el).value.trim()); closeOverlay(); toast("Token saved"); render(); });
        $("[data-clear]", el).addEventListener("click", () => { store.del("token"); closeOverlay(); toast("Token cleared"); render(); });
      },
    });
  }

  function openAbout() {
    openSheet({
      title: "About Roost",
      body: '<div class="row" style="gap:14px"><span class="brand-mark">' + LOGO + '</span><div><h3 style="font-size:20px">Roost</h3><span class="muted small">Self-hosted VicoHome camera hub with built-in bird ID</span></div></div>' +
        '<div class="list"><div class="list-row static"><span class="li-label">Version</span><span class="li-value" id="about-ver">1.0.0</span></div>' +
        '<div class="list-row static"><span class="li-label">License</span><span class="li-value">MIT</span></div>' +
        '<a class="list-row" href="https://github.com/Blaze-stack/roost" target="_blank" rel="noopener noreferrer"><span class="li-ico">' + icon("github") + '</span><span class="li-label">Source on GitHub</span><span class="chev">' + icon("chevRight") + "</span></a></div>" +
        '<p class="muted small">Roost is an independent project and is not affiliated with the camera manufacturer.</p>',
      onMount: async (el) => {
        const r = await api("/api/version");
        if (r.ok && r.data && typeof r.data === "object" && r.data.version) { const v = $("#about-ver", el); if (v) v.textContent = r.data.version; }
      },
    });
  }

  async function openHA() {
    const sheet = openSheet({ title: "Home Assistant & MQTT", body: '<div class="empty"><span class="skeleton" style="width:160px;height:14px"></span></div>' });
    const r = await api("/api/ha/config");
    const body = $(".sheet-body", sheet);
    if (!body) return;
    const cfg = r.ok && r.data && typeof r.data === "object" ? (r.data.config || r.data) : {};
    const mqttOn = S.status && S.status.mqtt_enabled;
    body.innerHTML =
      (r.ok ? "" : '<div class="banner info">' + icon("info") + "<div>The Home Assistant config endpoint isn't wired yet. MQTT discovery can still be published below.</div></div>") +
      '<div class="row"><span class="pill ' + (mqttOn ? "ok" : "") + '">MQTT broker ' + (mqttOn ? "configured" : "not configured") + "</span></div>" +
      '<form id="ha-form" class="stack" style="gap:12px">' +
        '<div class="form-grid"><label class="field">MQTT host<input name="mqtt_host" value="' + esc(cfg.mqtt_host ?? "") + '" placeholder="homeassistant.local"></label>' +
        '<label class="field">MQTT port<input name="mqtt_port" type="number" value="' + esc(cfg.mqtt_port ?? 1883) + '"></label></div>' +
        '<div class="form-grid"><label class="field">MQTT username<input name="mqtt_user" value="' + esc(cfg.mqtt_user ?? "") + '" autocomplete="off"></label>' +
        '<label class="field">MQTT password<input name="mqtt_password" type="password" value="" placeholder="' + (cfg.has_mqtt_password || cfg.mqtt_password_set || cfg.mqtt_password ? "•••••• (unchanged)" : "") + '" autocomplete="new-password"></label></div>' +
        '<div class="form-grid"><label class="field">Topic prefix<input name="mqtt_prefix" value="' + esc(cfg.mqtt_prefix ?? "roost") + '"></label>' +
        '<label class="field">Discovery prefix<input name="discovery_prefix" value="' + esc(cfg.discovery_prefix ?? "homeassistant") + '"></label></div>' +
        '<label class="field">Webhook URL (optional)<input name="webhook_url" value="' + esc(cfg.webhook_url ?? "") + '" placeholder="http://homeassistant.local:8123/api/webhook/…"></label>' +
        '<label class="field">Public base URL (optional)<input name="public_base_url" value="' + esc(cfg.public_base_url ?? "") + '" placeholder="http://roost.local:8787"></label>' +
        '<div class="row"><button class="btn primary" type="submit"' + (r.ok ? "" : " disabled") + '>Save</button><span class="muted small" id="ha-msg"></span></div>' +
      "</form>" +
      '<div class="list"><button class="list-row" data-ha="discovery" type="button"><span class="li-ico">' + icon("ha") + '</span><span class="li-label">Publish MQTT discovery<small>Announces Roost entities to Home Assistant</small></span><span class="chev">' + icon("chevRight") + "</span></button>" +
      '<button class="list-row" data-ha="webhook" type="button"><span class="li-ico">' + icon("bell") + '</span><span class="li-label">Send test webhook<small>Checks the Home Assistant webhook connection</small></span><span class="chev">' + icon("chevRight") + "</span></button></div>" +
      '<div class="card pad" style="box-shadow:none;background:var(--surface-2)"><strong>Home Assistant custom integration</strong><p class="muted small" style="margin-top:4px">Copy the Roost custom integration folder into <code>config/custom_components/</code> on Home Assistant, restart, then add the <em>Roost</em> integration and point it at this server\'s address. MQTT discovery is the alternative if you already run Mosquitto.</p></div>' +
      '<p class="muted small" id="ha-result"></p>';
    $("#ha-form", body).addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(e.target);
      const payload = {};
      ["mqtt_host", "mqtt_user", "mqtt_prefix", "discovery_prefix", "webhook_url", "public_base_url"].forEach((k) => { payload[k] = String(fd.get(k) || "").trim(); });
      if (fd.get("mqtt_port")) payload.mqtt_port = Number(fd.get("mqtt_port"));
      if (fd.get("mqtt_password")) payload.mqtt_password = String(fd.get("mqtt_password"));
      const res = await api("/api/ha/config", { method: "PUT", json: payload });
      $("#ha-msg", body).textContent = res.ok ? "Saved" : (res.error || "Failed");
      toast(res.ok ? "Home Assistant settings saved" : (res.error || "Save failed"), !res.ok);
    });
    $$("[data-ha]", body).forEach((b) => b.addEventListener("click", async () => {
      const out = $("#ha-result", body);
      if (b.dataset.ha === "discovery") {
        const res = await api("/api/discovery", { method: "POST" });
        out.textContent = res.ok ? "Published " + (res.data && res.data.published != null ? res.data.published : "") + " discovery entities" + (res.data && res.data.mqtt_enabled === false ? " (MQTT broker not configured)" : "") + "." : "Discovery failed: " + res.error;
      } else {
        const res = await api("/api/ha/test-webhook", { method: "POST", json: {} });
        out.textContent = res.ok ? "Test webhook sent" + (res.data && res.data.status ? " · " + res.data.status : "") + "." : res.missing ? "Test webhook endpoint isn't wired yet." : "Test webhook failed: " + res.error;
      }
    }));
  }

  /* ------------------------------------------------------------------ */
  /* SHARE                                                               */
  /* ------------------------------------------------------------------ */
  async function openShare() {
    const sheet = openSheet({ title: "Share", body: '<div class="empty"><span class="skeleton" style="width:140px;height:14px"></span></div>' });
    await drawShare(sheet);
  }
  async function drawShare(sheet, created) {
    const r = await api("/api/shares");
    const body = $(".sheet-body", sheet);
    if (!body) return;
    const shares = r.ok ? asArray(r.data, ["shares"]) : [];
    body.innerHTML =
      (r.ok ? "" : '<div class="banner">' + icon("info") + "<div>" + esc(r.status === 403 || r.status === 401 ? "Managing shares requires an admin token (User → Access Token)." : "Share list unavailable: " + (r.error || "")) + "</div></div>") +
      (created ? '<div class="banner info">' + icon("link") + '<div class="grow"><strong>Share link created — shown once.</strong><div class="code" style="margin-top:6px">' + esc(created) + '</div><button class="btn sm" data-copy-link type="button" style="margin-top:8px">' + icon("copy") + "Copy link</button></div></div>" : "") +
      '<form id="share-form" class="stack" style="gap:12px"><div class="form-grid"><label class="field">Name<input name="name" placeholder="Family" maxlength="40"></label>' +
        '<label class="field">Role<select name="role"><option value="viewer">Viewer — watch only</option><option value="operator">Operator — watch & control</option></select></label></div>' +
        '<label class="field">Expires<select name="expires_in"><option value="">Never</option><option value="86400">1 day</option><option value="604800">7 days</option><option value="2592000">30 days</option></select></label>' +
        '<button class="btn primary" type="submit">' + icon("plus") + "Create share link</button></form>" +
      '<div><h3 style="font-size:15px;margin:4px 0 8px">Existing links</h3>' +
        (shares.length ? '<div class="list">' + shares.map((s) => '<div class="list-row static"><span class="li-ico">' + icon(s.role === "operator" ? "gear" : "eye") + '</span><span class="li-label">' + esc(s.name || "Share") + "<small>" + esc(titleCase(s.role || "viewer")) + (s.expires ? " · expires " + esc(fmtTime(s.expires)) : "") + (s.revoked ? " · revoked" : "") + "</small></span>" +
          (s.revoked ? '<span class="pill">Revoked</span>' : '<button class="btn sm danger" data-revoke="' + esc(s.id) + '" type="button">Revoke</button>') + "</div>").join("") + "</div>"
          : '<p class="muted small">No share links yet.</p>') + "</div>";
    const form = $("#share-form", body);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      const payload = { name: fd.get("name"), role: fd.get("role") };
      if (fd.get("expires_in")) payload.expires_in = Number(fd.get("expires_in"));
      const res = await api("/api/shares", { method: "POST", json: payload });
      if (!res.ok) { toast(res.error || "Could not create share", true); return; }
      const sh = (res.data && res.data.share) || {};
      const link = sh.share_path ? location.origin + sh.share_path : (sh.url || "");
      drawShare(sheet, link);
    });
    const cp = $("[data-copy-link]", body);
    if (cp) cp.addEventListener("click", () => copyText(created));
    $$("[data-revoke]", body).forEach((b) => b.addEventListener("click", async () => {
      const ok = await confirmDialog({ title: "Revoke this share link?", message: "Anyone using it will lose access.", confirm: "Revoke", danger: true });
      openShare();
      if (!ok) return;
      let res = await api("/api/shares/" + encodeURIComponent(b.dataset.revoke) + "/revoke", { method: "POST" });
      if (!res.ok && res.missing) res = await api("/api/shares/" + encodeURIComponent(b.dataset.revoke), { method: "DELETE" });
      toast(res.ok ? "Share revoked" : (res.error || "Could not revoke"), !res.ok);
      closeOverlay(); openShare();
    }));
  }

  /* ------------------------------------------------------------------ */
  /* CAMERA SETTINGS                                                     */
  /* ------------------------------------------------------------------ */
  function setting(group, key, d) {
    const g = S.settings && S.settings[group];
    if (!g || g[key] == null) return d;
    return g[key];
  }
  function switchHtml(id, on) {
    return '<label class="switch"><input type="checkbox" id="' + id + '"' + (on ? " checked" : "") + '><span></span></label>';
  }
  function selectHtml(id, value, options) {
    return '<select class="input" id="' + id + '" style="width:auto;min-width:120px">' + options.map((o) => { const v = Array.isArray(o) ? o[0] : o; const l = Array.isArray(o) ? o[1] : o; return '<option value="' + esc(v) + '"' + (String(v) === String(value) ? " selected" : "") + ">" + esc(l) + "</option>"; }).join("") + "</select>";
  }
  function rangeHtml(id, value, min, max, unit) {
    return '<div class="range-line"><div class="rl-top"><span>' + "" + '</span><b id="' + id + '-v">' + esc(value) + (unit || "") + "</b></div><input type=\"range\" id=\"" + id + '" min="' + min + '" max="' + max + '" value="' + esc(value) + '"></div>';
  }

  async function renderSettings() {
    const view = $("#view");
    await Promise.all([loadSettings(), loadStatus()]);
    if (S.route.tab !== "settings") return;
    const panel = S.route.sub || "";
    const sens = String(setting("pir", "pirSensitivity", "mid"));
    const sd = sdNumbers();
    const usedPct = sd.used != null && sd.total ? Math.min(100, Math.round((sd.used / sd.total) * 100)) : null;
    const cs = cameraState();
    const row = (panelId, ico, label, value) => '<button class="list-row" data-panel="' + panelId + '" type="button"><span class="li-ico">' + icon(ico) + '</span><span class="li-label">' + label + '</span>' + (value ? '<span class="li-value">' + esc(value) + "</span>" : "") + '<span class="chev">' + icon("chevRight") + "</span></button>";
    view.innerHTML = '<div class="settings-layout">' +
      (S.applied === false ? '<div class="banner info">' + icon("info") + "<div>Saved on Roost server — camera sync activates once local control is connected.</div></div>" : "") +
      (!S.settings ? '<div class="banner">' + icon("info") + "<div>Camera settings could not be loaded from the server.</div></div>" : "") +
      '<section class="card cam-status"><div class="cs-top"><h2>' + esc(cameraName()) + '</h2><span class="batt" style="display:inline-flex;align-items:center;gap:3px;color:var(--text-2);font-weight:600">' + batteryIcon() + "<span>" + esc(batteryText()) + "</span>" + (isCharging() ? '<span style="color:#7ccf3f">' + icon("bolt") + "</span>" : "") + "</span></div>" +
        '<div class="cs-body"><div class="feeder-art">' + FEEDER + '</div><div class="cs-lines">' +
          '<div><span class="c-wifi">' + icon("wifi") + "</span><span>Wi-Fi strength: " + esc(wifiLabel()) + "</span></div>" +
          '<div><span class="c-status">' + icon("shield") + "</span><span>Status: " + esc(cs === "online" ? "Online" : titleCase(cs)) + "</span></div>" +
          '<div><span class="c-loc">' + icon("pin") + "</span><span>Location: " + esc(locationName()) + "</span></div>" +
        "</div></div></section>" +
      '<div class="tile-grid">' +
        '<button class="tile" data-panel="motion" type="button"><div class="t-top"><span class="t-ico c-blue">' + icon("motion") + '</span><span class="t-val">' + esc(setting("pir", "pirSensor", true) === false ? "Off" : titleCase(sens === "mid" ? "Medium" : sens)) + '</span></div><div class="t-label">Motion Detection</div></button>' +
        '<button class="tile" data-panel="notifications" type="button"><div class="t-top"><span class="t-ico c-amber">' + icon("mail") + '</span><span class="t-val"></span></div><div class="t-label">Notification Settings</div></button>' +
        '<button class="tile" data-panel="alarm" type="button"><div class="t-top"><span class="t-ico c-red">' + icon("alarm") + '</span><span class="t-val">Vol ' + esc(setting("audio", "alarmVolume", 50)) + '%</span></div><div class="t-label">Alarm Settings</div></button>' +
        '<button class="tile" data-panel="video" type="button"><div class="t-top"><span class="t-ico c-purple">' + icon("videoSet") + '</span><span class="t-val">' + esc(setting("image", "recResolution", "auto")) + '</span></div><div class="t-label">Video Settings</div></button>' +
      "</div>" +
      (panel ? '<div id="settings-panel">' + settingsPanelHtml(panel) + "</div>" : "") +
      '<section class="card sd-card"><div class="row"><span class="sd-ico">' + icon("sd") + '</span><span class="grow"></span><span class="pill accent">' + esc(setting("sd", "sdCardVideoMode", "eventual") === "eventual" ? "Event" : titleCase(setting("sd", "sdCardVideoMode", "eventual"))) + '</span></div><div>SD Card Video</div></section>' +
      '<div class="list">' +
        '<div class="list-row static"><span class="li-ico">' + icon("cloud") + '</span><span class="li-label">Cloud Storage<small>Not used — Roost stores clips locally</small></span><span class="pill accent">Local only</span></div>' +
        '<button class="list-row" data-panel="storage" type="button"><span class="li-ico">' + icon("localDisk") + '</span><span class="li-label">Local Storage</span>' +
          (usedPct != null ? '<div class="storage-bar" style="max-width:120px"><i style="width:' + usedPct + '%"></i></div>' : "") +
          '<span class="li-value">' + (sd.used != null && sd.total != null ? sd.used.toFixed(1) + "GB/" + sd.total.toFixed(1) + "GB" : "—") + '</span><span class="chev">' + icon("chevRight") + "</span></button>" +
      "</div>" +
      '<div class="list">' +
        row("lights", "bulb", "Indicator Light Settings") +
        row("power", "power", "Power Settings") +
        row("audio", "audioSet", "Audio Settings") +
      "</div>" +
      '<div class="list">' +
        row("share", "share", "Share") +
        row("install", "wrench", "Installation Guide") +
      "</div>" +
      '<button class="remove-btn" data-action="remove-camera" type="button">Remove Camera</button>' +
    "</div>";
    if (panel) bindSettingsPanel(panel);
    if (panel) { const p = $("#settings-panel"); if (p) setTimeout(() => p.scrollIntoView({ behavior: "smooth", block: "start" }), 30); }
  }

  function panelShell(title, inner, saveId) {
    return '<section class="card panel-inline"><div class="card-title"><h3>' + title + '</h3><button class="icon-btn" data-panel="" type="button" aria-label="Close panel">' + icon("x") + "</button></div>" + inner +
      (saveId ? '<div class="row" style="justify-content:flex-end"><button class="btn primary" id="' + saveId + '" type="button">Save</button></div>' : "") + "</section>";
  }
  function line(label, control, sub) {
    return '<div class="setting-line"><div class="sl-text"><strong>' + label + "</strong>" + (sub ? "<small>" + sub + "</small>" : "") + "</div>" + control + "</div>";
  }
  function rangeLine(id, label, value, min, max, unit) {
    return '<div class="range-line"><div class="rl-top"><span>' + label + '</span><b id="' + id + '-v">' + esc(value) + (unit || "") + '</b></div><input type="range" id="' + id + '" min="' + min + '" max="' + max + '" value="' + esc(value) + '" data-unit="' + (unit || "") + '"></div>';
  }

  const DURATIONS = ["10s", "15s", "20s", "60s", "120s", "180s"];
  const COOLDOWNS = ["10s", "30s", "60s", "180s", "300s", "600s", "1200s", "1800s"];
  const QUALITY = ["auto", "low", "medium", "high"];
  const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

  function sleepPlanInfo() {
    const plans = setting("sleep", "plans", []) || [];
    let start = "22:00", end = "06:00";
    const days = [];
    plans.forEach((p) => {
      const per = (p.periods || [])[0];
      if (per) {
        days.push(Number(p.weekday));
        start = String(per.startHour).padStart(2, "0") + ":" + String(per.startMinute).padStart(2, "0");
        end = String(per.endHour).padStart(2, "0") + ":" + String(per.endMinute).padStart(2, "0");
      }
    });
    return { start, end, days: days.length ? days : [0, 1, 2, 3, 4, 5, 6] };
  }

  function settingsPanelHtml(panel) {
    if (panel === "motion") {
      return panelShell("Motion Detection",
        line("PIR motion sensor", switchHtml("p-pirSensor", setting("pir", "pirSensor", true) !== false), "Detect movement and wake the camera") +
        line("Sensitivity", selectHtml("p-pirSensitivity", setting("pir", "pirSensitivity", "mid"), [["high", "High"], ["mid", "Medium"], ["low", "Low"]])) +
        line("Recording length", selectHtml("p-pirRecordTime", setting("pir", "pirRecordTime", "15s"), DURATIONS)) +
        line("SD card recording length", selectHtml("p-sdCardPirRecordTime", setting("pir", "sdCardPirRecordTime", "15s"), DURATIONS)) +
        line("Cooldown", selectHtml("p-pirCooldown", setting("pir", "pirCooldown", "60s"), COOLDOWNS), "Minimum time between motion events") +
        line("Recording image quality", selectHtml("p-pirRecordingImageQuality", setting("pir", "pirRecordingImageQuality", "auto"), QUALITY.map((q) => [q, titleCase(q)]))) +
        line("SD card cooldown", switchHtml("p-sdCardCooldownSwitch", !!setting("pir", "sdCardCooldownSwitch", false))) +
        line("SD card cooldown time", selectHtml("p-sdCardCooldownSeconds", setting("pir", "sdCardCooldownSeconds", "60s"), COOLDOWNS)),
        "save-motion");
    }
    if (panel === "notifications") {
      const n = notifyPrefs();
      return panelShell("Notification Settings",
        '<p class="muted small">Choose which alerts appear in the Roost notifications drawer. Saved on the Roost server for all your devices.</p>' +
        line("Motion alerts", switchHtml("n-motion", n.motion !== false)) +
        line("Bird visit alerts", switchHtml("n-birds", n.birds !== false)) +
        line("Low battery alerts", switchHtml("n-battery", n.battery !== false)),
        "save-notifications");
    }
    if (panel === "alarm") {
      return panelShell("Alarm Settings",
        rangeLine("p-alarmVolume", "Alarm volume", setting("audio", "alarmVolume", 50), 10, 100, "%") +
        '<div class="row"><button class="btn danger" data-action="alarm" type="button">' + icon("alarm") + "Test audible alarm</button></div>",
        "save-alarm");
    }
    if (panel === "video") {
      return panelShell("Video Settings",
        line("Recording resolution", selectHtml("p-recResolution", setting("image", "recResolution", "2304x1296"), [["2304x1296", "2304x1296 (2K)"], ["640x360", "640x360"], ["auto", "Auto"]])) +
        line("Live video resolution", selectHtml("p-videoResolution", setting("image", "videoResolution", "2k"), [["2k", "2K"], ["mid", "Standard"]])) +
        line("Image quality", selectHtml("p-imageQuality", setting("image", "imageQuality", "auto"), QUALITY.map((q) => [q, titleCase(q)]))) +
        line("Mirror / flip image", switchHtml("p-mirrorFlip", Number(setting("image", "mirrorFlip", 0)) === 1), "Rotate the image 180° for upside-down mounts"),
        "save-video");
    }
    if (panel === "lights") {
      return panelShell("Indicator Light Settings",
        line("White light", switchHtml("p-whiteLight", Number(setting("image", "whiteLight", 0)) === 1), "Illuminates the feeder in color at night") +
        line("Night vision", selectHtml("p-nightVisionMode", setting("image", "nightVisionMode", 0), [[0, "Off / Auto"], [1, "On"]])) +
        line("Night vision sensitivity", selectHtml("p-nightVisionSensitivity", String(setting("image", "nightVisionSensitivity", "20")), [["50", "Low (50)"], ["20", "Medium (20)"], ["8", "High (8)"]])) +
        '<p class="muted small">The status LED is controlled by the camera firmware and has no separate Roost setting yet.</p>',
        "save-lights");
    }
    if (panel === "power") {
      const sp = sleepPlanInfo();
      const st = cam();
      return panelShell("Power Settings",
        '<h4 style="font-size:14px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em">Night sleep schedule</h4>' +
        line("Sleep schedule", switchHtml("p-dormancyPlanSwitch", setting("sleep", "dormancyPlanSwitch", true) !== false), "Let the camera sleep during the scheduled hours") +
        '<div class="form-grid"><label class="field">Sleep start<input type="time" id="p-sleepStart" value="' + esc(sp.start) + '"></label><label class="field">Wake time<input type="time" id="p-sleepEnd" value="' + esc(sp.end) + '"></label></div>' +
        '<div class="days" id="p-days">' + DAYS.map((d, i) => '<button type="button" data-day="' + i + '" class="' + (sp.days.includes(i) ? "on" : "") + '">' + d + "</button>").join("") + "</div>" +
        '<h4 style="font-size:14px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;margin-top:6px">Charging</h4>' +
        line("Auto turn on at full charge", switchHtml("p-chargeAutoPowerOnSwitch", !!setting("power", "chargeAutoPowerOnSwitch", false))) +
        rangeLine("p-chargeAutoPowerOnCapacity", "Auto turn-on capacity", setting("power", "chargeAutoPowerOnCapacity", 100), 1, 100, "%") +
        line("Charging mode", selectHtml("p-chargingMode", setting("power", "chargingMode", 2), Array.from({ length: 11 }, (_, i) => [i, "Mode " + i]))) +
        '<div class="form-grid"><label class="field">Resume charge capacity (%)<input type="number" id="p-resumeChargeCapacity" min="0" max="100" value="' + esc(setting("power", "resumeChargeCapacity", "") ?? "") + '" placeholder="Default"></label>' +
        '<label class="field">Full charge max duration<input type="number" id="p-fullChargeMaxDuration" min="0" value="' + esc(setting("power", "fullChargeMaxDuration", "") ?? "") + '" placeholder="Default"></label></div>' +
        line("Quantity charge", switchHtml("p-quantityCharge", !!setting("power", "quantityCharge", false))) +
        '<h4 style="font-size:14px;color:var(--muted);text-transform:uppercase;letter-spacing:.04em;margin-top:6px">Solar & battery status</h4>' +
        '<div class="today-strip"><div class="stat"><div class="k">Battery</div><div class="v" style="font-size:20px">' + esc(batteryText()) + '</div></div><div class="stat"><div class="k">Solar</div><div class="v" style="font-size:20px">' + esc(st.solar ?? st.solar_state ?? "—") + '</div></div><div class="stat"><div class="k">Solar voltage</div><div class="v" style="font-size:20px">' + esc(st.solar_voltage ?? "—") + "</div></div></div>",
        "save-power");
    }
    if (panel === "audio") {
      return panelShell("Audio Settings",
        line("Live audio", switchHtml("p-liveAudioToggleOn", setting("audio", "liveAudioToggleOn", true) !== false), "Hear sound from the camera in live view") +
        line("Record audio", switchHtml("p-recordingAudioToggleOn", setting("audio", "recordingAudioToggleOn", true) !== false)) +
        rangeLine("p-liveSpeakerVolume", "Speaker volume", setting("audio", "liveSpeakerVolume", 100), 0, 100, "%") +
        line("Voice volume control", switchHtml("p-voiceVolumeSwitch", setting("audio", "voiceVolumeSwitch", true) !== false)) +
        rangeLine("p-voiceVolume", "Voice volume", setting("audio", "voiceVolume", 100), 0, 100, "%") +
        rangeLine("p-alarmVolume", "Alarm volume", setting("audio", "alarmVolume", 50), 10, 100, "%"),
        "save-audio");
    }
    if (panel === "storage") {
      const sd = sdNumbers();
      return panelShell("Local Storage",
        '<div class="today-strip"><div class="stat"><div class="k">Used</div><div class="v" style="font-size:20px">' + (sd.used != null ? sd.used.toFixed(1) + " GB" : "—") + '</div></div><div class="stat"><div class="k">Free</div><div class="v" style="font-size:20px">' + (sd.free != null ? sd.free.toFixed(1) + " GB" : "—") + '</div></div><div class="stat"><div class="k">Total</div><div class="v" style="font-size:20px">' + (sd.total != null ? sd.total.toFixed(1) + " GB" : "—") + "</div></div></div>" +
        line("SD card video mode", selectHtml("p-sdCardVideoMode", setting("sd", "sdCardVideoMode", "eventual"), [["eventual", "Event"]])) +
        '<button class="btn" data-go="library" type="button">' + icon("library") + "Open Library</button>",
        "save-storage");
    }
    if (panel === "install") {
      return panelShell("Installation Guide", sdGuideHtml(""));
    }
    return "";
  }

  function val(id) { const el = $("#" + id); return el ? el.value : undefined; }
  function chk(id) { const el = $("#" + id); return el ? el.checked : undefined; }

  function bindSettingsPanel(panel) {
    const root = $("#settings-panel");
    if (!root) return;
    $$('input[type="range"]', root).forEach((r) => r.addEventListener("input", () => { const v = $("#" + r.id + "-v"); if (v) v.textContent = r.value + (r.dataset.unit || ""); }));
    $$("#p-days [data-day]", root).forEach((b) => b.addEventListener("click", () => b.classList.toggle("on")));
    if (panel === "install") bindSdGuide(root);
    const save = $('[id^="save-"]', root);
    if (!save) return;
    save.addEventListener("click", async () => {
      let patch = null;
      if (panel === "motion") patch = { pir: { pirSensor: chk("p-pirSensor"), pirSensitivity: val("p-pirSensitivity"), pirRecordTime: val("p-pirRecordTime"), sdCardPirRecordTime: val("p-sdCardPirRecordTime"), pirCooldown: val("p-pirCooldown"), pirRecordingImageQuality: val("p-pirRecordingImageQuality"), sdCardCooldownSwitch: chk("p-sdCardCooldownSwitch"), sdCardCooldownSeconds: val("p-sdCardCooldownSeconds") } };
      if (panel === "notifications") {
        const ok = await saveSettings({ notifications: { motion: chk("n-motion"), birds: chk("n-birds"), battery: chk("n-battery") } }, true);
        if (ok) { store.del("notify"); notifyMigrated = true; toast("Notification preferences saved for all devices"); renderTopbar(); }
        return;
      }
      if (panel === "alarm") patch = { audio: { alarmVolume: Number(val("p-alarmVolume")) } };
      if (panel === "video") patch = { image: { recResolution: val("p-recResolution"), videoResolution: val("p-videoResolution"), imageQuality: val("p-imageQuality"), mirrorFlip: chk("p-mirrorFlip") ? 1 : 0 } };
      if (panel === "lights") patch = { image: { whiteLight: chk("p-whiteLight") ? 1 : 0, nightVisionMode: Number(val("p-nightVisionMode")), nightVisionSensitivity: val("p-nightVisionSensitivity") } };
      if (panel === "audio") patch = { audio: { liveAudioToggleOn: chk("p-liveAudioToggleOn"), recordingAudioToggleOn: chk("p-recordingAudioToggleOn"), liveSpeakerVolume: Number(val("p-liveSpeakerVolume")), voiceVolumeSwitch: chk("p-voiceVolumeSwitch"), voiceVolume: Number(val("p-voiceVolume")), alarmVolume: Number(val("p-alarmVolume")) } };
      if (panel === "storage") patch = { sd: { sdCardVideoMode: val("p-sdCardVideoMode") } };
      if (panel === "power") {
        const [sh, sm] = String(val("p-sleepStart") || "22:00").split(":").map(Number);
        const [eh, em] = String(val("p-sleepEnd") || "06:00").split(":").map(Number);
        const days = $$("#p-days [data-day].on", root).map((b) => Number(b.dataset.day));
        const plans = days.map((d) => ({ weekday: d, periods: [{ startHour: sh || 0, startMinute: sm || 0, endHour: eh || 0, endMinute: em || 0, enabled: true }] }));
        const resume = val("p-resumeChargeCapacity"), full = val("p-fullChargeMaxDuration");
        patch = {
          sleep: { dormancyPlanSwitch: chk("p-dormancyPlanSwitch"), plans },
          power: { chargeAutoPowerOnSwitch: chk("p-chargeAutoPowerOnSwitch"), chargeAutoPowerOnCapacity: Number(val("p-chargeAutoPowerOnCapacity")), chargingMode: Number(val("p-chargingMode")), resumeChargeCapacity: resume === "" ? null : Number(resume), fullChargeMaxDuration: full === "" ? null : Number(full), quantityCharge: chk("p-quantityCharge") },
        };
      }
      if (!patch) return;
      save.disabled = true;
      const ok = await saveSettings(patch);
      save.disabled = false;
      if (ok) renderSettings();
    });
  }

  async function removeCamera() {
    const ok = await confirmDialog({
      title: "Remove camera?",
      message: "This hides the camera card in this browser only. The camera, its recordings, and Roost data are not deleted, and you can show it again from User → Device Management.",
      confirm: "Hide camera", danger: true,
    });
    if (!ok) return;
    S.cameraHidden = true; store.set("cameraHidden", true);
    toast("Camera hidden in this browser");
    go("home");
  }

  /* ------------------------------------------------------------------ */
  /* Global events & render loop                                         */
  /* ------------------------------------------------------------------ */
  async function render() {
    const r = S.route;
    try {
      if (r.tab === "home") await renderHome();
      else if (r.tab === "birds") await renderBirds();
      else if (r.tab === "library") await renderLibrary();
      else if (r.tab === "user") { renderUser(); loadStatus().then(() => { if (S.route.tab === "user") renderUser(); }); }
      else if (r.tab === "settings") await renderSettings();
    } catch (e) {
      const view = $("#view");
      if (view) view.innerHTML = '<div class="card"><div class="empty">' + icon("info") + "<strong>Something went wrong drawing this screen</strong><span>" + esc(e && e.message) + '</span><button class="btn" data-action="refresh" type="button">Retry</button></div></div>';
    }
  }

  function onRoute() {
    const prev = S.route;
    S.route = parseRoute();
    if (prev.tab !== S.route.tab) window.scrollTo(0, 0);
    renderNav();
    renderTopbar();
    if (!S.status) loadStatus().then(() => { renderNav(); renderTopbar(); });
    render();
  }

  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-go],[data-action],[data-user],[data-panel],[data-visit],[data-rv],[data-rv-jump]");
    if (!t) return;
    if (t.dataset.go != null) { go(t.dataset.go); return; }
    if (t.dataset.visit != null) { openVisit(t.dataset.visit); return; }
    if (t.dataset.user != null) { userAction(t.dataset.user); return; }
    if (t.dataset.panel != null) { if (t.dataset.panel === "share") { openShare(); return; } go("settings" + (t.dataset.panel ? "/" + t.dataset.panel : "")); return; }
    if (t.dataset.rvJump != null) { S.review.index = Number(t.dataset.rvJump); drawReview(); return; }
    if (t.dataset.rv != null) {
      const a = t.dataset.rv;
      if (a === "prev") { S.review.index = Math.max(0, S.review.index - 1); drawReview(); }
      else if (a === "next") { S.review.index = Math.min(S.review.items.length - 1, S.review.index + 1); drawReview(); }
      else reviewAction(a);
      return;
    }
    const a = t.dataset.action;
    if (a === "theme") toggleTheme();
    else if (a === "alerts") openAlerts();
    else if (a === "library") go("library");
    else if (a === "add-camera") openAddCamera();
    else if (a === "house") openHouse();
    else if (a === "share") openShare();
    else if (a === "camera-settings") go("settings");
    else if (a === "back-home") go("home");
    else if (a === "record") toggleRecord(t);
    else if (a === "snapshot") saveSnapshot();
    else if (a === "fullscreen") toggleFullscreen();
    else if (a === "sound") {
      S.muted = !S.muted; store.set("muted", S.muted);
      const v = $("#stage-video"); if (v) v.muted = S.muted;
      if (!v || v.hidden) toast(S.muted ? "Sound off" : "Sound on — live audio plays once the stream is available");
      render();
    }
    else if (a === "alarm") audibleAlarm();
    else if (a === "magicpix") magicPix();
    else if (a === "more") openMore();
    else if (a === "remove-camera") removeCamera();
    else if (a === "show-camera") { S.cameraHidden = false; store.set("cameraHidden", false); render(); }
    else if (a === "refresh") render();
  });

  const sideTheme = $("#side-theme");
  if (sideTheme) sideTheme.addEventListener("click", toggleTheme);

  window.addEventListener("hashchange", onRoute);
  window.addEventListener("unhandledrejection", (e) => { e.preventDefault(); });
  let resizeT = null, lastWide = window.matchMedia("(min-width: 1100px)").matches;
  window.addEventListener("resize", () => {
    clearTimeout(resizeT);
    resizeT = setTimeout(() => { const w = window.matchMedia("(min-width: 1100px)").matches; if (w !== lastWide) { lastWide = w; if (S.route.tab === "home") render(); } }, 200);
  });

  // Periodic refresh of status on the Home tab (snapshot only, never interrupts playback).
  setInterval(async () => {
    if (document.hidden) return;
    if (S.route.tab === "home" && !$("#overlay-root").children.length) {
      await Promise.all([loadStatus(), loadSummary()]);
      if (S.hls !== true && S.route.tab === "home") loadSnapshot();
    }
  }, 20000);

  setTheme(theme());
  if (!location.hash) history.replaceState(null, "", "#/home");
  onRoute();
  loadSpecies();
})();
