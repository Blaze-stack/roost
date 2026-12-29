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
    star: '<path d="m12 3.6 2.6 5.4 5.9.8-4.3 4.1 1.1 5.9L12 17l-5.3 2.8 1.1-5.9-4.3-4.1 5.9-.8z"/>',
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

  /* What stands for a camera: its kind and the color of its roof, bowl or bottle. All drawn here, in one 120 x 120 square. */
  const EMBLEM_KINDS = [["feeder", "Bird feeder"], ["house", "Bird house"], ["bath", "Bird bath"], ["hummingbird", "Hummingbird feeder"]];
  const EMBLEM_COLORS = { slate: ["#3b4a5a", "#26313d", "#6b7a8a"], teal: ["#2fae9f", "#17776c", "#7fdccf"], red: ["#d9534f", "#a8322f", "#f3a5a2"], blue: ["#3f7fd8", "#28549a", "#9cc1f3"], gold: ["#e0a33a", "#a8741c", "#f6d592"] };
  function emblem(kind, color) {
    const [c, dark, light] = EMBLEM_COLORS[color] || EMBLEM_COLORS.slate;
    const lens = (x, y, r) => '<circle cx="' + x + '" cy="' + y + '" r="' + r + '" fill="#111820"/><circle cx="' + x + '" cy="' + y + '" r="' + r * 0.56 + '" fill="#3d7fd6"/><circle cx="' + (x + r * 0.25) + '" cy="' + (y - r * 0.25) + '" r="' + r * 0.2 + '" fill="#cfe3ff"/>';
    const bird = (x, y, flip) => '<g transform="translate(' + x + " " + y + ")" + (flip ? " scale(-1 1)" : "") + '"><path d="M0 9c0-6 5-10 11-10 5 0 8 3 8 7 0 6-6 10-12 10L-6 20z" fill="#5a6b7c"/><path d="M4 12c2-4 7-5 11-4-1 4-5 7-10 7z" fill="#43525f"/><circle cx="14" cy="4" r="1.3" fill="#fff"/><path d="m19 4 6 2-6 2z" fill="#e8a33a"/></g>';
    const shapes = {
      feeder: '<path d="M60 14 20 44h80z" fill="' + c + '"/><path d="M60 14 100 44H60z" fill="' + dark + '" opacity=".45"/><path d="M36 33h48M28 39h64M60 16v28M46 25 40 43M74 25l6 18" stroke="' + light + '" stroke-width="1.2" opacity=".8"/>' +
        '<rect x="34" y="44" width="52" height="50" rx="4" fill="#f4f6f8" stroke="#cfd6dc"/><rect x="48" y="52" width="24" height="26" rx="3" fill="#2b3440"/>' + lens(60, 65, 8) +
        '<rect x="56" y="84" width="8" height="9" fill="#c9ced4"/><rect x="22" y="92" width="76" height="8" rx="3" fill="#d8b98a" stroke="#c2a272"/><circle cx="30" cy="88" r="4" fill="#e8c27a"/><circle cx="90" cy="88" r="4" fill="#e8c27a"/>',
      house: '<rect x="55" y="88" width="10" height="20" fill="#b58f5f"/><path d="M34 42h52v48H34z" fill="#e3c69a"/><path d="M60 42h26v48H60z" fill="#cfae7d" opacity=".55"/><path d="M34 58h52M34 74h52" stroke="#b8935f" stroke-width="1.4" opacity=".7"/>' +
        '<path d="M60 12 24 42l7 7 29-24 29 24 7-7z" fill="' + c + '"/><path d="m60 12 36 30-7 7-29-24z" fill="' + dark + '" opacity=".5"/><circle cx="60" cy="58" r="12" fill="' + light + '"/>' + lens(60, 58, 9) +
        '<rect x="58" y="76" width="4" height="10" rx="2" fill="#8a6a3f"/><rect x="46" y="84" width="28" height="4" rx="2" fill="#8a6a3f"/>',
      bath: '<path d="M54 62h12l5 36H49z" fill="#c3cad1"/><path d="M60 62h6l5 36H60z" fill="#a4adb6"/><rect x="38" y="98" width="44" height="8" rx="4" fill="#a4adb6"/>' +
        '<path d="M16 44h88c-3 15-20 24-44 24S19 59 16 44z" fill="' + c + '"/><path d="M60 44h44c-3 15-20 24-44 24z" fill="' + dark + '" opacity=".4"/><ellipse cx="60" cy="44" rx="44" ry="9" fill="' + light + '"/><ellipse cx="60" cy="45" rx="37" ry="6" fill="#7cc4ee"/>' +
        '<path d="M34 45c5-2 9 2 14 0M70 46c5-2 9 2 14 0" stroke="#fff" stroke-width="1.6" fill="none" opacity=".8" stroke-linecap="round"/>' + bird(48, 24) + '<path d="M36 28c-3 4-3 7 0 7s3-3 0-7zM88 26c-3 4-3 7 0 7s3-3 0-7z" fill="#7cc4ee"/>',
      hummingbird: '<path d="M60 6v12" stroke="#8b97a3" stroke-width="3" stroke-linecap="round"/><path d="M54 8a6 6 0 1 1 12 0" stroke="#8b97a3" stroke-width="3" fill="none"/><rect x="50" y="16" width="20" height="8" rx="3" fill="' + dark + '"/>' +
        '<path d="M48 24h24c6 6 9 14 9 24 0 12-7 18-9 28H48c-2-10-9-16-9-28 0-10 3-18 9-24z" fill="' + light + '" opacity=".55"/><path d="M40 42h40c2 14-6 21-8 34H48c-2-13-10-20-8-34z" fill="' + c + '" opacity=".85"/><path d="M48 32c-3 5-4 9-4 14" stroke="#fff" stroke-width="3" fill="none" opacity=".7" stroke-linecap="round"/>' +
        '<path d="M28 78h64l-7 14H35z" fill="' + dark + '"/><rect x="24" y="75" width="72" height="6" rx="3" fill="' + c + '"/>' + [38, 60, 82].map((x) => '<g fill="#ffd45e"><circle cx="' + x + '" cy="82" r="3"/><circle cx="' + x + '" cy="90" r="3"/><circle cx="' + (x - 4) + '" cy="86" r="3"/><circle cx="' + (x + 4) + '" cy="86" r="3"/></g><circle cx="' + x + '" cy="86" r="2.2" fill="#a8322f"/>').join("") +
        '<g transform="translate(94 60)"><path d="M-6 10c4-6 10-7 14-3l-4 9c-3 2-7 1-10-6z" fill="#2f9e6e"/><path d="M4 8C6-4 14-8 20-8 18 2 12 8 4 8z" fill="#7fd1aa"/><path d="m-5 9-16 6" stroke="#43525f" stroke-width="1.8" stroke-linecap="round"/><circle cx="-2" cy="9" r="1.1" fill="#111"/><path d="m4 15 6 8 1-9z" fill="#24795a"/></g>',
    };
    return '<svg viewBox="0 0 120 120" aria-hidden="true"><ellipse cx="60" cy="109" rx="40" ry="4" fill="rgba(0,0,0,.07)"/>' + (shapes[kind] || shapes.feeder) + "</svg>";
  }
  function emblemOf(id) {
    const c = S.cams.find((x) => x.id === (id || S.camId)) || {};
    return emblem((c.emblem || {}).kind, (c.emblem || {}).color);
  }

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
    while (root.children.length >= 3) root.firstElementChild.remove();
    const el = document.createElement("div");
    el.className = "toast" + (bad ? " bad" : "");
    el.textContent = msg;
    root.appendChild(el);
    setTimeout(() => { el.classList.add("leaving"); setTimeout(() => el.remove(), 260); }, bad ? 4200 : 2800);
  }

  /* Replace an element's HTML only when it differs from what setHtml last wrote there, so
     periodic refreshes don't reload images, restart animations, or drop keyboard focus.
     An element managed by setHtml must not have its innerHTML changed any other way. */
  const painted = new WeakMap();
  function setHtml(el, html) {
    if (!el || painted.get(el) === html) return;
    const focused = el.contains(document.activeElement) ? focusSelector(document.activeElement) : "";
    el.innerHTML = html;
    painted.set(el, html);
    const again = focused && $(focused, el);
    if (again) again.focus({ preventScroll: true });
  }
  function focusSelector(el) {
    for (const name of ["data-action", "data-go", "data-visit", "data-rv", "data-rv-jump", "data-lb-step", "data-queue", "data-day-species"]) {
      if (el.hasAttribute(name)) return "[" + name + '="' + CSS.escape(el.getAttribute(name)) + '"]';
    }
    return "";
  }

  function debounce(fn, ms) {
    let t = null;
    return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
  }

  /* Loading placeholders, sized like the content that replaces them */
  function skeletonLines(n) {
    return Array.from({ length: n }, (_, i) => '<div class="skeleton sk-line" style="width:' + [70, 92, 55, 80][i % 4] + '%"></div>').join("");
  }
  function skeletonCard(lines) { return '<div class="card pad" aria-busy="true">' + skeletonLines(lines) + "</div>"; }
  function skeletonGrid(n) { return '<div class="visitor-grid" aria-busy="true">' + '<div class="skeleton sk-tile"></div>'.repeat(n) + "</div>"; }

  /* A small copy of a picture, for lists. */
  const small = (url) => String(url || "").replace("/media/snapshots/", "/media/small/");
  function imgHtml(src, cls) {
    return '<img' + (cls ? ' class="' + cls + '"' : "") + ' src="' + esc(src) + '" alt="" loading="lazy" decoding="async" data-fallback>';
  }
  // A deleted snapshot shows an icon instead of the browser's broken-image glyph.
  document.addEventListener("error", (e) => {
    const img = e.target;
    if (!(img instanceof HTMLImageElement) || !img.hasAttribute("data-fallback")) return;
    const span = document.createElement("span");
    span.className = img.className;
    span.innerHTML = icon("image");
    img.replaceWith(span);
  }, true);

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

  /* Which camera a request is about. The first one needs no mention. */
  const MAIN_CAM = "main";
  function camUrl(path) {
    if (!S.camId || S.camId === MAIN_CAM || path.startsWith("/api/auth")) return path;
    return path + (path.includes("?") ? "&" : "?") + "cam=" + encodeURIComponent(S.camId);
  }

  async function api(path, opts) {
    opts = opts || {};
    const init = { method: opts.method || "GET", headers: opts.anon ? {} : authHeaders(opts.headers), credentials: "same-origin" };
    if (opts.json !== undefined) { init.headers["Content-Type"] = "application/json"; init.body = JSON.stringify(opts.json); }
    else if (opts.body !== undefined) init.body = opts.body;
    try {
      const res = await fetch(camUrl(path), init);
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
      const res = await fetch(camUrl(path), { headers: authHeaders(), credentials: "same-origin" });
      if (!res.ok) return { ok: false, status: res.status, error: "HTTP " + res.status };
      return { ok: true, status: res.status, blob: await res.blob(), etag: res.headers.get("etag") };
    } catch (e) { return { ok: false, status: 0, error: "Server unreachable" }; }
  }

  /* ------------------------------------------------------------------ */
  /* Sign-in: trade the access token for an HttpOnly session cookie       */
  /* ------------------------------------------------------------------ */
  function setAuth(d) {
    S.auth = { enabled: !!d.auth_enabled, authenticated: d.authenticated !== false, role: d.role || null };
  }
  function signInNeeded() { return S.auth.enabled && !S.auth.authenticated; }

  /* Returns "" on success, otherwise a message to show. */
  async function signIn(token) {
    const r = await api("/api/auth/session", { method: "POST", json: { token }, anon: true });
    if (!r.ok) return r.status === 401 ? "That password or token was not accepted." : (r.error || "Sign-in failed");
    setAuth(r.data);
    const check = await api("/api/auth/session", { anon: true });
    if (!S.auth.enabled || (check.ok && check.data && check.data.session)) store.del("token");
    else store.set("token", token); // cookies are blocked here (e.g. a cross-site iframe), so keep sending the token
    return "";
  }

  async function initAuth() {
    const saved = store.get("token", "");
    // Tokens saved by earlier versions move out of localStorage on the first visit.
    if (saved && (await signIn(saved)) === "") return;
    const r = await api("/api/auth/session");
    if (r.ok && r.data) setAuth(r.data);
  }

  async function signOut() {
    const r = await api("/api/auth/session", { method: "DELETE" });
    if (!r.ok) { toast(r.error || "Could not sign out", true); return; }
    store.del("token");
    location.reload(); // drops every visit, image and setting held in memory
  }

  function renderSignIn() {
    if ($("#signin")) return; // already showing; don't discard what was typed
    $("#view").innerHTML = '<form class="card signin" id="signin"><span class="brand-mark">' + LOGO + "</span>" +
      '<div><h2>Sign in to Roost</h2><p class="muted">Enter your Roost password, access token, or a share token.</p></div>' +
      '<label class="field">Password or token<input id="signin-token" type="password" autocomplete="current-password" required></label>' +
      '<p class="form-error" id="signin-error" role="alert" hidden></p>' +
      '<button class="btn primary" type="submit">Sign in</button></form>';
    $("#signin-token").focus();
    $("#signin").addEventListener("submit", async (e) => {
      e.preventDefault();
      const btn = $("#signin button"), out = $("#signin-error");
      btn.disabled = true;
      const error = await signIn($("#signin-token").value.trim());
      btn.disabled = false;
      out.textContent = error;
      out.hidden = !error;
      if (!error) { onRoute(); loadSpecies(); }
    });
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
    { id: "overview", label: "By Day" },
    { id: "review", label: "Review" },
    { id: "gallery", label: "Gallery" },
    { id: "life", label: "Life List" },
    { id: "known", label: "Known Birds" },
    { id: "patterns", label: "Patterns" },
    { id: "garden", label: "Garden" },
    { id: "dataset", label: "Dataset & Model" },
    { id: "settings", label: "Settings" },
  ];

  const S = {
    route: { tab: "home", sub: "" },
    status: null,
    summary: null,
    settings: null,
    camId: store.get("cam", MAIN_CAM),
    cams: [],
    applied: null,
    species: null,
    auth: { enabled: false, authenticated: true, role: null },
    pending: 0,
    events: [],
    muted: store.get("muted", true),
    hls: null,
    still: false,
    snapshotOk: null,
    snapshotTag: null,
    cameraHidden: store.get("cameraHidden", false),
    visits: [], // visits on the current screen, in order; the lightbox steps through these
    review: { items: [], index: 0, queue: "review", counts: {} },
    day: { date: "", species: "", sort: store.get("birdSort", ""), visits: [], counts: {} },
    birdSort: "", // the order set for everybody under Birds > Settings
    gallery: { species: "", status: "birds", q: "", offset: 0, total: 0 },
    library: { type: "all", empties: false, clips: [], snaps: [], items: [], shown: 0 },
    patterns: null,
    trendDays: 7,
  };
  const PATTERN_DAYS = 30;
  const GALLERY_PAGE = 60;
  const LIBRARY_PAGE = 48;

  function parseRoute() {
    const h = (location.hash || "#/home").replace(/^#\/?/, "");
    const parts = h.split("/").filter(Boolean);
    let tab = parts[0] || "home";
    let sub = parts[1] || "";
    if (!["home", "birds", "library", "user", "settings", "firmware"].includes(tab)) tab = "home";
    if (tab === "birds" && !BIRD_VIEWS.some((v) => v.id === sub)) sub = "overview";
    return { tab, sub };
  }

  function go(path) { location.hash = "#/" + path.replace(/^#?\/?/, ""); }

  const darkQuery = window.matchMedia("(prefers-color-scheme: dark)");
  function theme() { return document.documentElement.getAttribute("data-theme") === "dark" ? "dark" : "light"; }
  /* What the user picked: "light", "dark", or "auto" (follow the device). */
  function themeChoice() { const t = store.get("theme", "auto"); return t === "light" || t === "dark" ? t : "auto"; }
  function applyTheme() {
    const choice = themeChoice();
    const t = choice === "auto" ? (darkQuery.matches ? "dark" : "light") : choice;
    document.documentElement.setAttribute("data-theme", t);
    $('meta[name="theme-color"]').setAttribute("content", t === "dark" ? "#0d1114" : "#f4f6f8");
    renderNav();
    renderTopbar();
  }
  function setTheme(choice) { store.set("theme", choice); applyTheme(); }
  function toggleTheme() { setTheme(theme() === "dark" ? "light" : "dark"); }

  function homeName() { return store.get("homeName", "My House"); }
  function locationName() { return store.get("locationName", "Garden"); }

  /* ------------------------------------------------------------------ */
  /* Data loading                                                        */
  /* ------------------------------------------------------------------ */
  async function loadStatus() {
    const r = await api("/api/status");
    if (r.status === 404 && S.camId !== MAIN_CAM) { pickCamera(MAIN_CAM); return r; } // it was removed
    if (r.ok && r.data && typeof r.data === "object") {
      S.status = r.data;
      S.events = Array.isArray(r.data.events) ? r.data.events : S.events;
      S.cams = asArray(r.data.cameras);
      const st = r.data.status || {}, bad = st.control_error || "";
      S.link = st.link || null;
      if (bad && bad !== S.controlError) toast("The camera could not do that (" + bad.replace(/^failed: /, "") + ")", true);
      S.controlError = bad;
    } else if (r.status === 401) {
      // The session ended (expired, revoked, or the token changed). render() shows the sign-in card.
      S.auth = { enabled: true, authenticated: false, role: null };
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
  /* ------------------------------------------------------------------ */
  /* Picking a bird: a list that narrows down while you type             */
  /* ------------------------------------------------------------------ */
  const foldName = (n) => String(n || "").toLowerCase().replace(/['\u2019]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
  /* How many letters have to change to make b start like a. Stops counting past 3. */
  function typos(a, b) {
    let row = Array.from({ length: b.length + 1 }, (x, i) => i);
    for (let i = 1; i <= a.length; i++) {
      const next = [i];
      for (let j = 1; j <= b.length; j++) next[j] = Math.min(row[j] + 1, next[j - 1] + 1, row[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (Math.min(...next) > 3) return 9;
      row = next;
    }
    return Math.min(...row.slice(Math.max(0, a.length - 2)));
  }
  function findBirds(text, limit) {
    const q = foldName(text), all = S.birdNames || [], seen = S.birdSeen || {};
    if (!q) return all.slice(0, limit).map((x) => x[0]);
    const words = q.split(" "), found = [];
    all.forEach(([name, f], i) => {
      const parts = f.split(" ");
      let rank = f === q ? 0 : f.startsWith(q) ? 1 : words.every((w) => parts.some((p) => p.startsWith(w))) ? 2 : f.includes(q) ? 3 : 9;
      if (rank === 9 && q.length > 3) { // spelled almost like it
        const off = Math.min(typos(q, f), ...parts.map((p) => typos(q, p) + 0.5));
        if (off <= (q.length > 6 ? 2.5 : 1.5)) rank = 4 + off;
      }
      if (rank === 1 && i >= (S.species || []).length) rank = 2.5; // birds that come to feeders before a Wood Sandpiper
      if (rank < 9) found.push([rank, seen[name] ? 0 : 1, i, name]);
    });
    const good = found.some((x) => x[0] < 4);
    return found.filter((x) => !good || x[0] < 4).sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]).slice(0, limit).map((x) => x[3]);
  }
  const birdPick = { input: null, box: null, at: -1, names: [] };
  /* The part of the field that is being typed: all of it, or what is between two commas. */
  function birdPart(input) {
    if (input.dataset.birds !== "many") return [0, input.value.length];
    const at = input.selectionStart == null ? input.value.length : input.selectionStart;
    const end = input.value.indexOf(",", at);
    return [input.value.lastIndexOf(",", at - 1) + 1, end < 0 ? input.value.length : end];
  }
  function closeBirds() {
    if (birdPick.box) birdPick.box.remove();
    if (birdPick.input) { birdPick.input.setAttribute("aria-expanded", "false"); birdPick.input.removeAttribute("aria-activedescendant"); }
    Object.assign(birdPick, { input: null, box: null, at: -1, names: [] });
  }
  function showBirds(input, everything) {
    const [from, to] = birdPart(input), text = input.value.slice(from, to).trim();
    const names = findBirds(everything ? "" : text, 40);
    if (birdPick.input !== input) closeBirds();
    if (!names.length) { closeBirds(); return; }
    if (!birdPick.box) {
      birdPick.box = document.createElement("div");
      birdPick.box.className = "bird-pick"; birdPick.box.id = "bird-pick"; birdPick.box.setAttribute("role", "listbox"); birdPick.box.setAttribute("aria-label", "Birds");
      birdPick.box.addEventListener("pointerdown", (e) => e.preventDefault()); // the field keeps the cursor
      birdPick.box.addEventListener("click", (e) => { const o = e.target.closest("[data-pick]"); if (o) takeBird(o.dataset.pick); });
      document.body.appendChild(birdPick.box);
    }
    const q = foldName(text);
    birdPick.input = input; birdPick.names = names; birdPick.at = !everything && q ? 0 : -1;
    birdPick.box.innerHTML = names.map((n, i) => {
      const start = q && !everything ? n.toLowerCase().indexOf(text.toLowerCase()) : -1;
      return '<div class="bp-row" role="option" id="bp-' + i + '" data-pick="' + esc(n) + '" aria-selected="' + (i === birdPick.at) + '"><span>' + (start < 0 ? esc(n) : esc(n.slice(0, start)) + "<b>" + esc(n.slice(start, start + text.length)) + "</b>" + esc(n.slice(start + text.length))) + "</span>" +
        (S.birdSeen && S.birdSeen[n] ? "<small>" + S.birdSeen[n] + (S.birdSeen[n] === 1 ? " visit" : " visits") + "</small>" : "") + "</div>";
    }).join("");
    input.setAttribute("aria-expanded", "true");
    placeBirds(); markBird(birdPick.at);
  }
  function placeBirds() {
    if (!birdPick.box) return;
    const r = birdPick.input.getBoundingClientRect(), view = window.visualViewport ? window.visualViewport.height : innerHeight, below = view - r.bottom - 12, above = r.top - 12, up = below < 180 && above > below;
    if (!birdPick.input.isConnected || r.bottom < 0 || r.top > innerHeight) { closeBirds(); return; }
    const s = birdPick.box.style;
    const tall = Math.min(300, up ? above : below);
    s.maxHeight = tall + "px"; s.width = r.width + "px"; s.left = r.left + "px";
    s.top = (up ? r.top - 6 - Math.min(tall, birdPick.box.scrollHeight + 2) : r.bottom + 6) + "px";
  }
  function markBird(i) {
    birdPick.at = i;
    $$(".bp-row", birdPick.box).forEach((o, k) => { o.setAttribute("aria-selected", k === i); if (k === i) o.scrollIntoView({ block: "nearest" }); });
    if (i < 0) birdPick.input.removeAttribute("aria-activedescendant"); else birdPick.input.setAttribute("aria-activedescendant", "bp-" + i);
  }
  function takeBird(name) {
    const input = birdPick.input, [from, to] = birdPart(input), many = input.dataset.birds === "many";
    const before = input.value.slice(0, from), after = input.value.slice(to), lead = before ? " " : "";
    input.value = before + lead + name + after;
    const end = (before + lead + name).length;
    input.setSelectionRange(end, end);
    closeBirds(); birdHint(input);
    input.dispatchEvent(new Event("change", { bubbles: true }));
    if (many) input.focus();
  }
  /* Tidy the spelling when the field is left, and say so when a name is not on the list. */
  function tidyBirds(input) {
    const names = new Map((S.birdNames || []).map((x) => [foldName(x[0].replace(/['\u2019]s\b/g, "")), x[0]]).concat((S.birdNames || []).map((x) => [x[1], x[0]])));
    if (!names.size) return;
    const parts = input.dataset.birds === "many" ? input.value.split(",") : [input.value];
    const tidy = parts.map((p) => names.get(foldName(p)) || p.trim()).filter(Boolean).join(", ");
    if (tidy !== input.value) input.value = tidy;
    birdHint(input, parts.map((p) => p.trim()).find((p) => p && !names.has(foldName(p))));
  }
  function birdHint(input, unknown) {
    let hint = input.parentElement.querySelector(".bird-hint");
    if (!unknown) { if (hint) hint.remove(); return; }
    if (!hint) { hint = document.createElement("small"); hint.className = "bird-hint"; hint.setAttribute("role", "status"); input.after(hint); }
    const near = findBirds(unknown, 1)[0];
    hint.innerHTML = near ? 'Did you mean <button class="linkish" type="button">' + esc(near) + "</button>?" : "Not a bird Roost knows. You can still use the name.";
    if (near) $("button", hint).addEventListener("click", (e) => { e.preventDefault(); input.value = input.value.replace(unknown, near); hint.remove(); input.dispatchEvent(new Event("change", { bubbles: true })); });
  }
  const birdField = (e) => (e.target.matches && e.target.matches("input[data-birds]") ? e.target : null);
  document.addEventListener("focusin", (e) => {
    const input = birdField(e);
    if (!input) return;
    for (const [k, v] of [["role", "combobox"], ["aria-autocomplete", "list"], ["aria-controls", "bird-pick"], ["aria-expanded", "false"], ["autocomplete", "off"], ["autocapitalize", "words"], ["spellcheck", "false"]]) input.setAttribute(k, v);
    if (!S.birdNames) loadSpecies();
  });
  document.addEventListener("input", (e) => { const input = birdField(e); if (input) { birdHint(input); showBirds(input); } });
  document.addEventListener("click", (e) => { const input = birdField(e); if (input && birdPick.input !== input) showBirds(input, input.dataset.birds !== "many"); });
  document.addEventListener("focusout", (e) => { const input = birdField(e); if (input) { if (birdPick.input === input) closeBirds(); tidyBirds(input); } });
  document.addEventListener("keydown", (e) => {
    const input = birdField(e);
    if (!input || e.isComposing) return;
    const open = birdPick.input === input, n = birdPick.names.length;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { if (!open) showBirds(input, !input.value || input.dataset.birds !== "many"); else markBird((birdPick.at + (e.key === "ArrowDown" ? 1 : birdPick.at < 0 ? n : n - 1)) % n); }
    else if (open && e.key === "Enter" && birdPick.at >= 0) takeBird(birdPick.names[birdPick.at]);
    else if (open && e.key === "Escape") closeBirds();
    else if (open && e.key === "Tab" && birdPick.at >= 0) { takeBird(birdPick.names[birdPick.at]); return; }
    else return;
    e.preventDefault(); e.stopPropagation();
  }, true);
  window.addEventListener("scroll", (e) => { if (birdPick.box && e.target !== birdPick.box) placeBirds(); }, true);
  window.addEventListener("resize", placeBirds);

  async function loadSpecies() {
    const r = await api("/api/birds/species");
    if (r.ok && r.data) {
      const d = r.data;
      const list = Array.isArray(d) ? d : (d.suggestions || d.species || d.observed || []);
      S.species = list.map((x) => (typeof x === "string" ? x : x.species || x.name)).filter(Boolean);
      S.birdNames = [...new Set(S.species.concat(d.known || []))].map((n) => [n, foldName(n)]);
      S.birdSeen = Object.fromEntries((d.observed || []).map((x) => [x.species, x.count]));
    }
    return r;
  }
  async function saveSettings(patch, quiet) {
    const r = await api("/api/settings", { method: "POST", json: patch });
    if (r.ok && r.data) {
      S.settings = r.data.settings || S.settings;
      if ("applied_to_camera" in r.data) S.applied = r.data.applied_to_camera;
      if (!quiet) toast(!patch.pir && !patch.audio && !patch.image && !patch.power ? "Saved" : S.applied ? "Saved. If needed, the camera restarts to use it" : "Saved. The camera gets it when it is connected");
      return true;
    }
    toast(r.error || "Could not save settings", true);
    return false;
  }

  /* Flip one setting right away, then put it back if the server refuses. */
  async function saveOptimistic(group, key, value, message) {
    if (!S.settings) await loadSettings();
    if (!S.settings || !S.settings[group]) { toast("Camera settings are unavailable", true); return; }
    const before = S.settings[group][key];
    S.settings[group][key] = value;
    paintCamera();
    if (await saveSettings({ [group]: { [key]: value } }, true)) toast(message + (S.applied ? "" : ". The camera gets it when it is connected"));
    else if (S.settings) S.settings[group][key] = before;
    paintCamera();
  }

  function setConn(ok, status) {
    $("#conn-banner").hidden = ok || status !== 0;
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
    return (S.status && S.status.name) || "Bird Feeder";
  }
  /* A visit or recording knows its camera by key or id; show the name. */
  function cameraLabel(key) {
    const c = S.cams.find((x) => x.key === key || x.id === key);
    return c ? c.name : titleCase(key);
  }
  function pickCamera(id) {
    if (id === S.camId) return;
    stopWatching();
    S.camId = id; store.set("cam", id);
    S.status = S.settings = null; S.snapshotTag = null; S.snapshotOk = null; S.applied = null; S.controlError = ""; S.connectError = "";
    S.events = [];
    render();
    loadStatus().then(renderTopbar);
  }
  function camerasHtml() {
    if (S.cams.length < 2) return "";
    return '<div class="cam-pick" role="group" aria-label="Cameras">' + S.cams.map((c) =>
      '<button type="button" data-cam="' + esc(c.id) + '" aria-pressed="' + (c.id === S.camId) + '" class="' + (c.id === S.camId ? "on" : "") + '">' + icon("camera") + "<span>" + esc(c.name) + "</span></button>").join("") + "</div>";
  }
  function batteryText() {
    const b = cam().battery;
    return b == null || b === "" ? "—" : Math.round(Number(b)) + "%";
  }
  function voltageText() { // measured. The percentage is the camera's own guess, and it starts over when the camera does
    const mv = S.link && S.link.info && S.link.info.millivolts;
    return mv ? (mv / 1000).toFixed(2) + " V" : "";
  }
  function isCharging() {
    const c = cam().charging;
    return c === true || c === 1 || c === "1" || c === "true" || c === "charging";
  }
  const SUN = { charging: "Charging", ready: "Ready, not needed now", weak: "Too little light", dark: "No light" };
  /* What the solar panel does, or null when the camera has not said. */
  function solarText() {
    const st = cam(), v = Number(st.solar_voltage);
    if (!SUN[st.solar_state]) return null;
    return SUN[st.solar_state] + (st.solar_voltage != null && !isNaN(v) ? " · " + v.toFixed(2) + " V" : "");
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
    const html = navHtml();
    setHtml($("#bottomnav"), html);
    setHtml($("#side-tabs"), html);
    setHtml($("#side-theme"), icon(theme() === "dark" ? "sun" : "moon") + "<span>" + (theme() === "dark" ? "Light theme" : "Dark theme") + "</span>");
    setHtml($(".sidenav .brand-mark"), LOGO);
  }

  function renderTopbar() { setHtml($("#topbar"), topbarHtml()); }
  function topbarHtml() {
    const r = S.route;
    const themeBtn = '<button class="icon-btn" data-action="theme" type="button" title="Toggle light / dark theme" aria-label="Toggle theme">' + icon(theme() === "dark" ? "sun" : "moon") + "</button>";
    const alerts = unreadAlerts();
    const bell = '<button class="icon-btn" data-action="alerts" type="button" aria-label="Notifications' + (alerts ? ", " + alerts + " new" : "") + '">' + icon("bell") + (alerts ? '<span class="dot">' + (alerts > 9 ? "9+" : alerts) + "</span>" : "") + "</button>";
    if (r.tab === "settings") {
      return '<div class="topbar-inner settings-head"><button class="icon-btn" data-action="back-home" type="button" aria-label="Back">' + icon("chevLeft") + "</button><h1>Camera Settings</h1>" + themeBtn + "</div>";
    }
    if (r.tab === "home") {
      return '<div class="topbar-inner">' +
        '<button class="house-btn" data-action="house" type="button"><span>' + esc(homeName()) + "</span>" + icon("chevDown") + "</button>" +
        '<span class="spacer"></span>' + bell + themeBtn +
        '<button class="icon-btn filled" data-action="add-camera" type="button" aria-label="Add camera">' + icon("plus") + "</button>" +
        "</div>";
    }
    const titles = { birds: "Birds", library: "Library", user: "", firmware: "Firmware" };
    return '<div class="topbar-inner">' + (titles[r.tab] ? "<h1>" + titles[r.tab] + "</h1>" : "") + '<span class="spacer"></span>' + bell + themeBtn + "</div>";
  }

  function unreadAlerts() {
    const seen = store.get("alertsSeen", 0);
    return (S.events || []).filter((e) => { const t = toMs(e.ts || e.time || e.timestamp || e.received); return t && t > seen && alertEnabled(e); }).length;
  }

  /* ------------------------------------------------------------------ */
  /* Overlays: sheets, drawers, dialogs                                  */
  /* ------------------------------------------------------------------ */
  let overlayClose = null, overlayReturn = null;
  function overlayOpen() { return $("#overlay-root").children.length > 0; }
  function closeOverlay() {
    if (!overlayOpen()) return;
    $("#overlay-root").innerHTML = "";
    $("#app").inert = false;
    document.body.style.overflow = "";
    const back = overlayReturn; overlayReturn = null;
    if (back && back.isConnected) back.focus({ preventScroll: true });
    if (overlayClose) { const f = overlayClose; overlayClose = null; f(); }
  }
  /* Show a dialog. The app behind it becomes inert, so Tab and screen readers stay inside,
     and focus returns to the control that opened it. */
  function mountOverlay(html, onClose) {
    const root = $("#overlay-root");
    const opener = overlayReturn && overlayReturn.isConnected ? overlayReturn : document.activeElement;
    closeOverlay(); // settles whatever was open, such as an unanswered confirmDialog
    root.innerHTML = html;
    overlayReturn = opener;
    overlayClose = onClose || null;
    $("#app").inert = true;
    document.body.style.overflow = "hidden";
    const ov = $("[data-overlay]", root);
    ov.addEventListener("mousedown", (e) => { if (e.target === ov) closeOverlay(); });
    ov.addEventListener("click", (e) => { if (e.target.closest("[data-close]")) closeOverlay(); });
    $('[role="dialog"]', root).focus({ preventScroll: true });
    return root;
  }
  function openSheet(opts) {
    const drawer = !!opts.drawer;
    const root = mountOverlay('<div class="overlay' + (drawer ? " right" : "") + '" data-overlay>' +
      '<div class="sheet' + (drawer ? " drawer" : "") + '" role="dialog" aria-modal="true" tabindex="-1" aria-label="' + esc(opts.title || "") + '">' +
      (drawer ? "" : '<div class="grab"></div>') +
      '<div class="sheet-head"><h2>' + esc(opts.title || "") + '</h2><button class="icon-btn" data-close type="button" aria-label="Close">' + icon("x") + "</button></div>" +
      '<div class="sheet-body">' + (opts.body || "") + "</div>" +
      (opts.foot ? '<div class="sheet-foot">' + opts.foot + "</div>" : "") +
      "</div></div>", opts.onClose);
    if (opts.onMount) opts.onMount($(".sheet", root));
    return $(".sheet", root);
  }
  function confirmDialog(opts) {
    return new Promise((resolve) => {
      let done = false;
      openSheet({
        title: opts.title,
        body: '<p class="muted">' + esc(opts.message || "") + "</p>",
        foot: '<button class="btn" data-no type="button">' + esc(opts.cancel || "Cancel") + '</button><button class="btn ' + (opts.danger ? "danger solid" : "primary") + '" data-yes type="button">' + esc(opts.confirm || "Confirm") + "</button>",
        onClose: () => { if (!done) { done = true; resolve(false); } },
        onMount: (el) => {
          $("[data-no]", el).addEventListener("click", () => { done = true; closeOverlay(); resolve(false); });
          $("[data-yes]", el).addEventListener("click", () => { done = true; closeOverlay(); resolve(true); });
        },
      });
    });
  }
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeOverlay(); });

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
      const detail = e.file || (e.species ? [e.species].concat(e.also || []).join(" + ") : "") || (e.battery != null ? "Battery " + e.battery + "%" : "") + (e.left != null ? (e.seed || "Seed") + ", about " + e.left + "% left" : "") + (e.did ? " · turned on the " + e.did : "") + (e.free_mb != null ? (e.free_mb / 1000).toFixed(1) + " GB left" : "");
      const ico = /pir|motion|bird|visit/.test(kind) ? "motion" : /clip/.test(kind) ? "videoSet" : /snapshot/.test(kind) ? "camera" : /batt|charg|solar/.test(kind) ? "battery" : "bell";
      return '<div class="event-item"><div class="event-ico">' + icon(ico) + '</div><div><strong>' + esc(kind === "bird_seen" ? "Bird at the feeder" : kind === "animal_seen" ? "Not a bird" : kind === "known_bird" ? "Is it back? Answer under Known Birds" : kind === "feeder_quiet" ? "Is the feeder empty?" : kind === "feeder_low" ? "Time to refill the feeder" : kind === "disk_low" ? "The server's disk is almost full" : titleCase(kind)) + "</strong><span>" + esc(fmtTime(t)) + (detail ? " · " + esc(detail) : "") + "</span></div></div>";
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

  const SD_CONF = "[hardware_test]\nlonglive=1\ntelnet=0\nrtsp=1";

  function sdGuideHtml(ipValue) {
    const ip = ipValue || "<camera-ip>";
    return '<div class="banner info">' + icon("shield") + "<div><strong>Zero-flash setup.</strong> A small text file on the microSD card turns on the stock RTSP server. Nothing is flashed.</div></div>" +
      '<ol class="steps"><li>Format a spare microSD card as FAT32. This erases it, including any recordings.</li><li>Copy <code>hardware_test.conf</code> to the root of the card.</li><li>Insert the card while the camera runs stock firmware.</li><li>Find the camera IP in your router or DHCP leases.</li><li>Remove the card (or delete the file) to return to normal behavior.</li></ol>' +
      '<div class="code" id="sd-conf">' + esc(SD_CONF) + "</div>" +
      '<div class="row"><button class="btn sm" data-dl-conf type="button">' + icon("download") + 'Download hardware_test.conf</button><button class="btn sm" data-copy-conf type="button">' + icon("copy") + "Copy</button></div>" +
      '<label class="field">Camera IP address<input id="rtsp-ip" placeholder="192.168.1.50" value="' + esc(ipValue || "") + '" inputmode="decimal"></label>' +
      '<div class="code" id="rtsp-urls"></div>' +
      '<div class="row"><button class="btn sm" data-copy-rtsp type="button">' + icon("copy") + "Copy RTSP URLs</button></div>" +
      '<p class="muted small">This installs nothing, so the camera keeps its VicoHome firmware and account. <code>longlive=1</code> keeps it awake, which uses more battery. Leave <code>telnet=0</code> unless you need to inspect the camera: turning it on opens a shell with no password on your LAN.</p>' +
      '<div class="banner">' + icon("info") + "<div>Never copy a <code>.fw</code> file or <code>UPDATE.zip</code> to this card. Those can replace the camera's firmware.</div></div>";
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
    const m = String(rtsp.source || "").match(/rtsp:\/\/(?:[^@/]+@)?([^/:]+)/);
    openSheet({
      title: "Add Camera",
      body: '<form id="add-cam" class="stack" style="gap:14px"><p class="muted small">For another bird feeder camera of the same kind. It gets its own key, so it needs its own SD card files: they are the next step.</p>' +
        '<label class="field">Name<input name="name" maxlength="40" placeholder="Back yard" autocomplete="off" required></label>' +
        '<p class="form-error" id="add-error" role="alert" hidden></p>' +
        '<div class="row"><button class="btn primary" type="submit">Add camera</button></div></form>' +
        '<details class="tunnel-help"><summary>Only watch a camera on this network, without connecting it to Roost</summary>' + sdGuideHtml(m ? m[1] : "") + "</details>",
      onMount: (el) => {
        bindSdGuide(el);
        $("#add-cam", el).addEventListener("submit", async (e) => {
          e.preventDefault();
          const r = await api("/api/cameras", { method: "POST", json: { name: e.target.elements.name.value } });
          if (!r.ok) { const out = $("#add-error", el); out.hidden = false; out.textContent = r.error; return; }
          S.cams = r.data.cameras;
          closeOverlay();
          pickCamera(r.data.id);
          toast("Camera added. Now make its SD card");
          openCameraLink();
        });
      },
    });
  }

  /* Name and emblem. */
  function renameCamera() {
    const now = (S.cams.find((x) => x.id === S.camId) || {}).emblem || {};
    let kind = now.kind || "feeder", color = now.color || "slate";
    openSheet({
      title: "Name and emblem",
      body: '<form id="name-cam" class="stack" style="gap:14px"><label class="field">Name<input name="name" maxlength="40" autocomplete="off" required value="' + esc(cameraName()) + '"></label>' +
        '<div class="field">Emblem<div class="emblems" id="em-kinds" role="group" aria-label="Emblem"></div></div>' +
        '<div class="field">Color<div class="swatches" id="em-colors" role="group" aria-label="Color"></div></div>' +
        '<p class="form-error" id="name-error" role="alert" hidden></p><div class="row"><button class="btn primary" type="submit">Save</button></div></form>',
      onMount: (el) => {
        const draw = () => {
          $("#em-kinds", el).innerHTML = EMBLEM_KINDS.map(([k, label]) => '<button type="button" class="emblem' + (k === kind ? " on" : "") + '" data-kind="' + k + '" aria-pressed="' + (k === kind) + '">' + emblem(k, color) + "<span>" + label + "</span></button>").join("");
          $("#em-colors", el).innerHTML = Object.entries(EMBLEM_COLORS).map(([k, v]) => '<button type="button" class="swatch' + (k === color ? " on" : "") + '" data-color="' + k + '" aria-pressed="' + (k === color) + '" aria-label="' + titleCase(k) + '" style="background:' + v[0] + '"></button>').join("");
        };
        draw();
        el.addEventListener("click", (e) => {
          const b = e.target.closest("[data-kind], [data-color]");
          if (!b) return;
          kind = b.dataset.kind || kind; color = b.dataset.color || color;
          draw();
          const again = $(b.dataset.kind ? '[data-kind="' + kind + '"]' : '[data-color="' + color + '"]', el);
          if (again) again.focus();
        });
        $("#name-cam", el).addEventListener("submit", async (e) => {
          e.preventDefault();
          const r = await api("/api/cameras/" + S.camId, { method: "POST", json: { name: e.target.elements.name.value, emblem: { kind, color } } });
          if (!r.ok) { const out = $("#name-error", el); out.hidden = false; out.textContent = r.error; return; }
          S.cams = asArray(r.data.cameras);
          closeOverlay();
          render();
        });
      },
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
    if (S.hls === true || S.still) return '<span class="live-pill"><i></i>Live</span>';
    const sleep = sleepState().state;
    if (sleep === "asleep") return '<span class="live-pill standby"><i></i>Asleep</span>';
    if (sleep === "waking") return '<span class="live-pill standby"><i></i>Waking up</span>';
    const cs = cameraState();
    if (cs === "offline") return '<span class="live-pill offline"><i></i>Offline</span>';
    if (cs === "standby") return '<span class="live-pill standby"><i></i>Standby</span>';
    return '<span class="live-pill standby"><i></i>' + (cs === "online" && sleep ? "Ready" : S.snapshotOk ? "Snapshot" : "Standby") + "</span>";
  }
  const stateName = () => (sleepState().state === "waking" ? "Waking up" : asleepNow() ? "Asleep" : titleCase(cameraState()));
  function cameraPill() {
    const cs = cameraState();
    return '<span class="pill dot ' + (cs === "online" ? "ok" : cs === "standby" ? "warn" : "") + '">' + stateName() + "</span>";
  }

  /* The camera card is painted in sections, so refreshing its status never touches the stage and its video. */
  function camHeadHtml() {
    const st = cam();
    const pirOn = setting("pir", "pirSensor", true) !== false;
    return '<div class="cam-avatar">' + emblemOf() + "</div>" +
      '<div class="cam-id"><div class="cam-title"><span class="cam-name">' + esc(cameraName()) + "</span>" + (S.status ? cameraPill() : "") + "</div>" +
        '<div class="cam-meta">' +
          '<span class="' + (!pirOn ? "off" : st.motion ? "active" : "") + '" title="Motion detection ' + (!pirOn ? "off" : st.motion ? "on, motion detected" : "on") + '">' + icon("pir") + "</span>" +
          '<span title="Wi-Fi: ' + esc(wifiLabel()) + '">' + icon("wifi") + "</span>" +
          '<span class="batt" title="' + (isCharging() ? "Charging" : "Battery") + '">' + batteryIcon() + "<span>" + esc(batteryText()) + "</span>" + (isCharging() ? icon("bolt", "bolt") : "") + "</span>" +
        "</div></div>" +
      '<div class="cam-actions">' +
        '<button class="icon-btn" data-action="share" type="button" aria-label="Share" title="Share">' + icon("share") + "</button>" +
        '<button class="icon-btn" data-action="camera-settings" type="button" aria-label="Camera settings" title="Camera settings">' + icon("gear") + "</button>" +
        '<button class="icon-btn" data-action="library" type="button" aria-label="Events and library" title="Events &amp; Library">' + icon("mail") + "</button>" +
      "</div>";
  }

  /* Whether Roost can really drive the camera right now. While it cannot, controls that promise
     an immediate effect stay disabled; settings are kept and sent when the camera is back. */
  function controlReady() { return cam().controls === true; }
  function controlNote() {
    const link = S.link || {};
    if (!link.paired) return "Light, Color night and Alarm work once the camera is connected to Roost under Camera Settings.";
    if (link.online && link.new_version) return 'Update the camera software to use the light, night color and alarm. <button class="btn sm" data-action="camera-link" type="button">Update</button>';
    return link.online ? "" : "The camera is not connected right now, so its buttons are off.";
  }

  function camQuickHtml() {
    const ready = controlReady();
    const quick = (action, ico, label, title, on, needsCamera) =>
      '<button class="quick" data-action="' + action + '" type="button" title="' + title + (needsCamera && !ready ? " (camera not connected)" : "") + '"' + (needsCamera && !ready ? " disabled" : on == null ? "" : ' aria-pressed="' + on + '"') + '><span class="q-ico">' + icon(ico) + "</span><span>" + label + "</span></button>";
    return quick("sound", S.muted ? "mute" : "sound", "Sound", "Live sound", !S.muted) +
      quick("light", "bulb", "Light", "White light, for up to 10 minutes", cam().light === true, true) +
      quick("magicpix", "magic", "Color night", "Color at night with the white light instead of infrared", Number(setting("image", "nightVisionMode", 0)) === 1, true) +
      quick("alarm", "alarm", "Alarm", "Sound the audible alarm", null, true) +
      quick("more", "more", "More", "More actions");
  }

  function paintCamera() {
    setHtml($("#cam-head"), camHeadHtml());
    setHtml($("#cam-quick"), camQuickHtml());
    setHtml($("#stage-state"), liveStatePill());
    paintConnect();
    const talk = $("#talk-btn"), note = $("#cam-note"), label = $("#talk-label");
    if (talk && !talk.classList.contains("active")) {
      const why = talkBlocked();
      talk.disabled = !!why;
      label.textContent = why || "Hold to talk";
    }
    if (note) { const why = controlReady() ? "" : controlNote(); note.hidden = !why; setHtml($("span", note), why); }
  }

  function cameraCardHtml() {
    if (S.cameraHidden) {
      return '<div class="card"><div class="empty">' + icon("camera") + "<strong>No camera on this home</strong><span>The camera card was hidden in this browser.</span><button class=\"btn soft\" data-action=\"show-camera\" type=\"button\">Show camera again</button></div></div>";
    }
    return '<section class="cam-card" aria-label="Camera">' +
      '<div class="cam-head" id="cam-head"></div>' +
      '<div class="stage" id="stage">' +
        '<div class="placeholder" id="stage-ph">' + icon("camera") + "<span>Waiting for the first snapshot or stream</span>" +
          '<button class="btn sm" id="stage-setup" data-action="install-guide" type="button" hidden>Connect your camera</button></div>' +
        '<img id="stage-img" alt="Latest camera snapshot" decoding="async" hidden>' +
        '<video id="stage-video" playsinline muted autoplay hidden></video>' +
        '<div class="stage-connect" id="stage-connect" hidden></div>' +
        '<div class="stage-state" id="stage-state"></div>' +
        '<div class="stage-tools">' +
          '<button data-action="disconnect" type="button" id="stage-stop" aria-label="Disconnect" title="Disconnect" hidden>' + icon("x") + "</button>" +
          '<button data-action="record" type="button" class="rec" aria-label="Record" title="Record">' + icon("record") + "</button>" +
          '<button data-action="snapshot" type="button" aria-label="Snapshot" title="Snapshot">' + icon("camera") + "</button>" +
          '<button data-action="fullscreen" type="button" aria-label="Fullscreen" title="Fullscreen">' + icon("fullscreen") + "</button>" +
        "</div>" +
      "</div>" +
      '<div class="quick-row" id="cam-quick"></div>' +
      '<p class="cam-note" id="cam-note" hidden>' + icon("info") + "<span></span></p>" +
      '<div class="talk">' +
        '<button class="talk-btn" id="talk-btn" type="button" aria-label="Press to speak">' + icon("mic") + "</button>" +
        '<div class="talk-label" id="talk-label"></div>' +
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
      '<p class="small muted top-species">Top species today: <strong>' + esc(top) + "</strong></p>" +
      speciesBars(species, 5) +
      "</div>";
  }

  function recentVisitorsHtml(visits) {
    if (!visits.length) return '<div class="empty" style="padding:18px">' + icon("image") + "<span>No visits recorded yet.</span></div>";
    return visits.map((v) => {
      const img = v.snapshot_url ? imgHtml(small(v.snapshot_url), "thumb") : '<span class="thumb">' + icon("birds") + "</span>";
      return '<button class="mini-visit" data-visit="' + esc(v.id) + '" type="button">' + img + '<span class="mv-main"><strong>' + esc(visitLabel(v)) + "</strong><span>" + esc(fmtTime(v.time || v.ts)) + "</span></span>" + statusPill(v) + "</button>";
    }).join("");
  }

  function promoHtml() {
    return '<div class="promo-ico"><svg viewBox="0 0 24 24" aria-hidden="true">' + P.envelope + "</svg></div>" +
      "<div><h2>Your local feeder hub</h2><p>" + (S.pending ? S.pending + (S.pending === 1 ? " visit is" : " visits are") + " waiting for review" : "See what happened at home — all on your own network") + "</p></div>" +
      '<button class="promo-go" data-go="birds/review" type="button" aria-label="Open review queue">' + icon("arrowRight") + "</button>";
  }

  let homeVisits = null; // null until the first load, which shows skeletons
  function paintHome() {
    setHtml($("#home-cams"), camerasHtml());
    setHtml($("#home-promo"), promoHtml());
    paintCamera();
    setHtml($("#home-today"), homeVisits ? todayStripHtml() : skeletonCard(6));
    setHtml($("#home-visitors"), homeVisits
      ? '<div class="card pad"><div class="card-title"><h3>Recent visitors</h3><button class="btn sm" data-go="birds/gallery" type="button">Gallery</button></div>' + recentVisitorsHtml(homeVisits) + "</div>"
      : skeletonCard(6));
    setHtml($("#home-health"), S.status ? cameraHealthHtml() : skeletonCard(6));
  }

  async function renderHome() {
    stopWatching();
    $("#view").innerHTML = '<div id="home-cams"></div><div class="promo" id="home-promo"></div>' +
      '<div class="home-grid"><div class="stack">' + cameraCardHtml() + '<div id="home-today"></div></div>' +
      '<div class="side-stack"><div id="home-visitors"></div><div id="home-health"></div></div></div>';
    S.visits = homeVisits || [];
    paintHome();
    if (!S.cameraHidden) { setupStage(); bindTalk(); }
    await Promise.all([refreshHome(), loadSettings()]);
    paintCamera();
  }

  /* Reload the Home data and repaint only the sections that changed. */
  async function refreshHome() {
    const [, , visitsR] = await Promise.all([loadStatus(), loadSummary(), api("/api/birds/gallery?status=birds&limit=6")]);
    if (S.route.tab !== "home" || signInNeeded()) return;
    homeVisits = visitsR.ok ? asArray(visitsR.data, ["visits"]) : homeVisits || [];
    S.visits = homeVisits;
    paintHome();
    renderTopbar();
    renderNav();
  }

  function cameraHealthHtml() {
    const st = cam();
    const sd = sdNumbers();
    const rows = [
      ["Status", S.status && S.status.recording ? "Recording" : asleepNow() ? "Asleep, saving battery" : cameraState() === "online" ? "Online" : titleCase(cameraState())],
      ["Battery", batteryText() + (voltageText() ? " · " + voltageText() : "") + (isCharging() ? " · charging" : "")],
      ...(solarText() ? [["Solar panel", solarText()]] : []),
      ...(st.seed ? [["Feeder", (st.seed.seed || "Refilled") + (st.seed.left != null ? " · " + (st.seed.left ? "about " + st.seed.left + "% left" : "empty") : "")]] : []),
      ["Wi-Fi", wifiLabel() + (st.rssi != null ? " (" + st.rssi + ")" : "")],
      ["SD card", sd.used != null && sd.total != null ? sd.used.toFixed(1) + " / " + sd.total.toFixed(1) + " GB" : sd.free != null ? sd.free.toFixed(1) + " GB free" : "—"],
      ["Last update", st.updated ? fmtTime(st.updated) : "—"],
    ];
    return '<div class="card pad"><div class="card-title"><h3>Camera health</h3><button class="btn sm" data-action="camera-settings" type="button">Settings</button></div>' +
      rows.map((r) => '<div class="kv"><span class="muted small">' + r[0] + "</span><strong>" + esc(r[1]) + "</strong></div>").join("") + "</div>";
  }

  /* ---- live video ---------------------------------------------------- */
  /* Nothing runs until somebody presses Connect, so the camera can sleep in between. While
     connected, a call every few seconds tells Roost that somebody is still watching. */
  const WATCH_LIMIT = 10 * 60e3, HIDDEN_LIMIT = 60e3, CONNECT_LIMIT = 100e3;
  const sleepState = () => cam().sleep || {};
  let watch = null; // { id, since, playing, note, timer, abort, hiddenAt }

  async function setupStage() {
    if (!S.status) await loadStatus();
    const img = $("#stage-img");
    if (!img) return;
    img.onerror = () => { S.snapshotOk = false; img.hidden = true; $("#stage-ph").hidden = S.hls === true; paintCamera(); };
    loadSnapshot();
    paintCamera();
  }

  function paintConnect() {
    const box = $("#stage-connect"), stop = $("#stage-stop");
    if (!box) return;
    stop.hidden = !(watch && watch.playing);
    if ((watch && watch.playing) || !S.status || S.status.live === "off") { box.hidden = true; return; }
    box.hidden = false;
    $("#stage-ph").hidden = true;
    const sleep = sleepState().state;
    setHtml(box, watch
      ? '<div class="spinner" aria-hidden="true"></div><p role="status">' + esc(watch.note) + '</p><button class="btn sm" data-action="disconnect" type="button">Cancel</button>'
      : '<button class="btn primary" data-action="connect" type="button">' + icon("camera") + "Connect</button><p>" +
        (S.connectError ? esc(S.connectError) : sleep === "asleep" ? (sleepState().alone ? sleepState().why : "The camera is asleep. Connecting wakes it.") : cameraState() === "offline" ? "The camera is not connected right now." : "Live video with sound") + "</p>");
  }

  async function startWatching() {
    if (watch) return;
    const w = watch = { id: Math.random().toString(36).slice(2, 12) + "watch", since: Date.now(), playing: false, note: "Connecting…", abort: new AbortController(), hiddenAt: 0 };
    S.connectError = "";
    if (store.get("muted", null) === null) S.muted = false; // pressing Connect allows sound
    paintCamera();
    const beat = async () => {
      if (watch !== w) return;
      if (!$("#stage-video")) return stopWatching();
      if (document.hidden) { w.hiddenAt = w.hiddenAt || Date.now(); } else w.hiddenAt = 0;
      if (w.hiddenAt && Date.now() - w.hiddenAt > HIDDEN_LIMIT) return stopWatching();
      if (Date.now() - w.since > WATCH_LIMIT) return stopWatching("Disconnected after 10 minutes to save the battery. Connect again to keep watching.");
      const r = await api("/api/live/connect", { method: "POST", json: { id: w.id } });
      if (watch !== w) return;
      if (!r.ok && r.status && r.status !== 502 && r.status !== 503) return stopWatching(r.error);
      if (r.ok) {
        if (S.status) { S.status.live = r.data.live; if (S.status.status) S.status.status.sleep = r.data.sleep; }
        const sleep = r.data.sleep.state;
        w.note = sleep === "asleep" && sleepState().alone ? "The camera is asleep. This starts at the next motion, or when it next looks in." : sleep === "asleep" || sleep === "waking" ? "Waking the camera…" : sleep === "falling_asleep" ? "The camera was just falling asleep. One moment…"
          : sleep === "offline" && r.data.live !== "live" ? "Looking for the camera…" : "Starting the video…";
        if (r.data.live === "offline" && r.data.error) w.note = "Trying again: " + r.data.error;
      }
      if (!w.playing && Date.now() - w.since > CONNECT_LIMIT) return stopWatching("The camera did not answer. It may be out of Wi-Fi range or its battery may be empty.");
      paintCamera();
      w.timer = setTimeout(beat, w.playing ? 5000 : 2000);
    };
    await beat();
    if (watch === w) play(w);
  }

  function stopWatching(why) {
    const w = watch, vid = $("#stage-video");
    watch = null;
    S.hls = S.still = false;
    if (vid) { vid.onerror = null; vid.hidden = true; if (vid.hasAttribute("src")) { vid.removeAttribute("src"); vid.load(); } }
    if (!w) return;
    clearTimeout(w.timer);
    w.abort.abort();
    stopTalking();
    S.connectError = why || "";
    api("/api/live/disconnect", { method: "POST", json: { id: w.id } }).then(() => { if (!watch) loadSnapshot(); });
    if (S.status && S.status.live === "live") S.status.live = "idle";
    paintCamera();
  }
  window.addEventListener("pagehide", () => {
    if (watch) fetch(camUrl("/api/live/disconnect"), { method: "POST", keepalive: true, credentials: "same-origin", headers: authHeaders({ "Content-Type": "application/json" }), body: JSON.stringify({ id: watch.id }) }).catch(() => {});
  });

  function showStage(w, element) {
    if (watch !== w) return;
    const img = $("#stage-img"), vid = $("#stage-video");
    if (!img) return;
    w.playing = true;
    S.hls = element === vid;
    S.still = element === img;
    vid.hidden = element !== vid; img.hidden = element !== img; $("#stage-ph").hidden = true;
    paintCamera();
  }

  /* Fetches short MP4 pieces and plays them about a second behind. Falls back to HLS, then to still pictures. */
  async function play(w) {
    const MS = window.ManagedMediaSource || window.MediaSource, vid = $("#stage-video");
    let stream = "", after = -1, sink = null;
    while (watch === w && vid.isConnected) {
      let res;
      try {
        res = await fetch(camUrl("/live/pieces?id=" + w.id + "&stream=" + stream + "&after=" + after), { headers: authHeaders(), credentials: "same-origin", signal: w.abort.signal });
        if (!res.ok) throw new Error("HTTP " + res.status);
        if (res.status === 204) continue;
        const data = await res.arrayBuffer(), now = res.headers.get("X-Live-Stream");
        if (now !== stream || after < 0) {
          const kind = 'video/mp4; codecs="' + res.headers.get("X-Live-Codecs") + '"';
          if (!MS || !MS.isTypeSupported(kind)) return playOther(w, vid);
          if (sink) sink.close();
          sink = await openSink(w, MS, vid, kind);
          if (!sink) return playOther(w, vid);
        }
        stream = now; after = Number(res.headers.get("X-Live-Next"));
        await sink.add(data);
      } catch (e) {
        if (watch !== w) return;
        if (sink && sink.failed) { sink.close(); sink = null; stream = ""; after = -1; }
        await new Promise((r) => setTimeout(r, 1000));
      }
    }
  }

  async function openSink(w, MS, vid, kind) {
    const ms = new MS(), url = URL.createObjectURL(ms), sink = { failed: false };
    vid.disableRemotePlayback = true; // Safari asks for this
    vid.muted = S.muted;
    vid.src = url;
    const opened = await new Promise((r) => { ms.addEventListener("sourceopen", () => r(true), { once: true }); setTimeout(() => r(false), 5000); });
    URL.revokeObjectURL(url);
    if (!opened || watch !== w) return null;
    let buffer;
    try { buffer = ms.addSourceBuffer(kind); } catch (e) { return null; }
    const settled = () => new Promise((r) => { if (!buffer.updating) r(); else buffer.addEventListener("updateend", r, { once: true }); });
    vid.onerror = () => { sink.failed = true; };
    sink.close = () => { vid.onerror = null; sink.failed = true; };
    sink.add = async (data) => {
      if (sink.failed) throw new Error("the player stopped");
      await settled();
      try { buffer.appendBuffer(data); } catch (e) { sink.failed = true; throw e; }
      await settled();
      const b = vid.buffered;
      if (!b.length) return;
      const start = b.start(b.length - 1), end = b.end(b.length - 1);
      if (vid.currentTime < start || end - vid.currentTime > 4) vid.currentTime = Math.max(start, end - 0.7); // stay close to now
      if (vid.currentTime - b.start(0) > 40) { buffer.remove(0, vid.currentTime - 20); await settled(); }
      if (!w.playing) {
        try { await vid.play(); } catch (e) { // sound is only allowed after a click
          if (e.name === "NotAllowedError") vid.muted = S.muted = true;
          try { await vid.play(); } catch (e2) {}
        }
        showStage(w, vid);
      } else if (vid.paused && !document.hidden) vid.play().catch(() => {});
    };
    return sink;
  }

  function playOther(w, vid) {
    if (vid.canPlayType("application/vnd.apple.mpegurl")) {
      const begin = () => {
        if (watch !== w || !vid.isConnected) return;
        vid.src = S.camId === MAIN_CAM ? "/hls/index.m3u8" : "/hls/~" + S.camId + "/index.m3u8";
        vid.muted = S.muted;
        vid.onerror = () => { if (watch === w) setTimeout(begin, 2000); }; // the list appears after a few seconds
        vid.onplaying = () => setTimeout(() => { // some browsers play the sound but not this kind of picture
          if (watch !== w || w.playing) return;
          if (vid.videoWidth) showStage(w, vid); else stills(w, vid);
        }, 1200);
        vid.play().catch((e) => { if (e.name === "NotAllowedError") { vid.muted = S.muted = true; vid.play().catch(() => {}); } });
      };
      begin();
    } else stills(w);
  }

  /* For browsers that cannot play the camera's video: a fresh picture every couple of seconds. */
  function stills(w, sound) {
    const img = $("#stage-img");
    if (watch !== w || !img) return;
    const next = new Image();
    const again = () => { w.stillTimer = setTimeout(() => stills(w, sound), document.hidden ? 15000 : 2000); };
    next.onload = () => {
      if (watch !== w) return;
      img.src = next.src;
      if (!w.playing) toast("This browser cannot play the camera's video format, so you see still pictures" + (sound ? " with sound" : " without sound"));
      showStage(w, img);
      again();
    };
    next.onerror = again;
    next.src = camUrl("/live.jpg?t=" + Date.now());
  }

  let snapshotUrl = "";
  /* Fetch the latest snapshot. The browser revalidates it by ETag, so an unchanged
     image costs one small 304 and leaves the picture on screen alone. */
  async function loadSnapshot() {
    if (!$("#stage-img") || S.still || S.hls === true) return;
    const r = await apiBlob("/snapshot.jpg");
    const img = $("#stage-img"), ph = $("#stage-ph");
    if (!img || S.hls === true || S.still) return;
    if (r.ok) {
      if (!snapshotUrl || !r.etag || r.etag !== S.snapshotTag) {
        if (snapshotUrl) URL.revokeObjectURL(snapshotUrl);
        snapshotUrl = URL.createObjectURL(r.blob);
        S.snapshotTag = r.etag;
      }
      S.snapshotOk = true;
      if (img.getAttribute("src") !== snapshotUrl) { img.src = snapshotUrl; img.hidden = false; ph.hidden = true; }
    } else if (r.status === 404) {
      S.snapshotOk = false;
      img.hidden = true; ph.hidden = false;
      $("#stage-setup").hidden = false;
    } // on any other failure keep showing the last picture
    paintCamera();
  }

  /* Roost records, not the browser: with sound, in full quality, and it ends up in the library. */
  async function recordClip(btn) {
    const r = await api("/api/live/record", { method: "POST", json: {} });
    if (!r.ok) { toast(r.error, true); return; }
    toast((asleepNow() ? "Waking the camera, then recording" : "Recording") + " 15 seconds. It appears in the Library");
    btn.classList.add("on");
    setTimeout(() => btn.classList.remove("on"), 15000);
  }

  async function saveSnapshot() {
    const vid = $("#stage-video");
    try {
      if (vid && !vid.hidden && vid.videoWidth) {
        const c = document.createElement("canvas"); c.width = vid.videoWidth; c.height = vid.videoHeight;
        c.getContext("2d").drawImage(vid, 0, 0);
        c.toBlob((b) => { if (b) { downloadBlob(b, "roost-snapshot-" + Date.now() + ".jpg"); toast("Snapshot saved"); } }, "image/jpeg", 0.92);
        return;
      }
    } catch (e) {}
    const r = await apiBlob("/snapshot.jpg");
    if (r.ok && r.blob.size) { downloadBlob(r.blob, "roost-snapshot-" + Date.now() + ".jpg"); toast("Snapshot saved"); }
    else toast(r.status === 404 ? "No snapshot available yet" : r.error, true);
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

  const asleepNow = () => ["asleep", "waking"].includes(sleepState().state);
  async function audibleAlarm() {
    const ok = await confirmDialog({ title: "Sound the audible alarm?", message: "The camera plays its loud alarm through the speaker for a few seconds. It cannot be stopped early.", confirm: "Sound alarm", danger: true });
    if (!ok) return;
    const r = await sendCommand("audible_alarm");
    const m = commandMessage(r, asleepNow() ? "Waking the camera, then the alarm sounds" : "Alarm sent", "The camera is not connected right now");
    toast(m[0], m[1]);
  }

  async function toggleLight() {
    const on = cam().light === true;
    if (S.status) S.status.status.light = !on;
    paintCamera();
    const r = await sendCommand("white_light", { value: !on });
    const m = commandMessage(r, asleepNow() ? "Waking the camera first. This takes a few seconds" : on ? "Light off" : "Light on. It goes off by itself after 10 minutes", "The camera is not connected right now");
    toast(m[0], m[1]);
    await loadStatus();
    paintCamera();
  }

  async function toggleImageSetting(key, label) {
    if (!S.settings) await loadSettings();
    const on = Number(setting("image", key, 0)) === 1;
    await saveOptimistic("image", key, on ? 0 : 1, label + (on ? " off" : " on"));
  }

  function sleepNote() {
    const s = sleepState();
    if (s.alone && s.why) return s.why;
    if (s.state === "asleep" && s.rests_until) return "It rests after the last recording until " + new Date(s.rests_until * 1000).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }) + ". Connect or a button wakes it before";
    if (s.state === "asleep") return "It is asleep. Motion, a button or Connect wakes it";
    if (s.state === "waking") return "It is waking up";
    if (s.state === "falling_asleep") return "It is going to sleep";
    if (s.state === "offline" || !s.state) return "The camera is not connected right now";
    if (s.why) return s.why;
    return s.chip ? "Motion, a button or Connect wakes it again" : "Its Wi-Fi chip is not connected to Roost";
  }

  function openMore() {
    openSheet({
      title: "More",
      body:
        '<button class="menu-item" data-more="sleep" type="button"' + (sleepState().state === "awake" && (sleepState().chip || sleepState().alone) && !sleepState().failed ? "" : " disabled") + ">" + icon("moonSleep") + "<span>Sleep Now<small>" + esc(sleepNote()) + "</small></span></button>" +
        '<button class="menu-item" data-more="refresh" type="button">' + icon("refresh") + "<span>Refresh<small>Reload status and latest snapshot</small></span></button>" +
        '<button class="menu-item" data-more="settings" type="button">' + icon("gear") + "<span>Camera Settings</span></button>",
      onMount: (el) => {
        $$("[data-more]", el).forEach((b) => b.addEventListener("click", async () => {
          const a = b.dataset.more;
          closeOverlay();
          if (a === "sleep") {
            const r = await sendCommand("sleep_now");
            stopWatching();
            const m = commandMessage(r, "The camera goes to sleep in a few seconds", "The camera cannot sleep right now");
            toast(m[0], m[1]);
          } else if (a === "refresh") {
            await Promise.all([refreshHome(), S.hls === true ? null : loadSnapshot()]);
            const down = !$("#conn-banner").hidden; // set by the status request that just ran
            toast(down ? "Could not reach the server" : "Refreshed", down);
          } else if (a === "settings") go("settings");
        }));
      },
    });
  }

  /* ---- talking -------------------------------------------------------- */
  /* The microphone, brought down to 8 kHz mu-law and sent four times a second. */
  function talkBlocked() {
    if (!watch || !watch.playing) return "Connect to talk through the camera";
    if (!window.isSecureContext || !navigator.mediaDevices) return "To talk, open Roost at its https:// address";
    if (S.auth.enabled && S.auth.role === "viewer") return "Talking needs an operator account";
    return "";
  }
  let speaking = null;
  function mulaw(x) {
    let s = Math.max(-32635, Math.min(32635, Math.round(x * 32767))), sign = 0;
    if (s < 0) { sign = 0x80; s = -s; }
    s += 132;
    let e = 7;
    for (let m = 0x4000; e > 0 && !(s & m); m >>= 1) e--;
    return ~(sign | (e << 4) | ((s >> (e + 3)) & 15)) & 0xff;
  }
  async function startTalking() {
    const btn = $("#talk-btn"), label = $("#talk-label"), status = $("#talk-status"), vid = $("#stage-video");
    if (speaking || talkBlocked()) return;
    const me = speaking = { out: [], stop: null };
    btn.classList.add("active"); label.textContent = "Release to stop"; status.textContent = "Starting the microphone…";
    let mic;
    try { mic = await navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } }); }
    catch (e) { if (speaking === me) { stopTalking(); toast("Roost may not use the microphone. Allow it in the browser and try again", true); } return; }
    if (speaking !== me) { mic.getTracks().forEach((x) => x.stop()); return; }
    vid.muted = true; // no echo
    const ctx = new (window.AudioContext || window.webkitAudioContext)(), from = ctx.createMediaStreamSource(mic), node = ctx.createScriptProcessor(2048, 1, 1);
    const step = ctx.sampleRate / 8000;
    let sum = 0, n = 0, at = 0;
    node.onaudioprocess = (e) => {
      for (const x of e.inputBuffer.getChannelData(0)) { sum += x; n++; if (++at >= step) { at -= step; me.out.push(mulaw(sum / n)); sum = n = 0; } }
    };
    from.connect(node); node.connect(ctx.destination); // it stays silent, but only runs when connected
    status.textContent = "Talking. The camera plays it a moment later";
    const send = async () => {
      const part = me.out.splice(0, 8000);
      if (!part.length) return;
      const r = await api("/api/live/talk", { method: "POST", body: new Uint8Array(part) });
      if (!r.ok && speaking === me) { stopTalking(); toast(r.error, true); }
    };
    const timer = setInterval(send, 250);
    me.stop = () => { clearInterval(timer); send(); node.disconnect(); from.disconnect(); ctx.close(); mic.getTracks().forEach((x) => x.stop()); };
  }
  function stopTalking() {
    const me = speaking, btn = $("#talk-btn"), vid = $("#stage-video");
    speaking = null;
    if (me && me.stop) me.stop();
    if (vid) vid.muted = S.muted;
    if (!me || !btn) return;
    btn.classList.remove("active"); $("#talk-status").textContent = "";
    paintCamera();
  }
  function bindTalk() {
    const btn = $("#talk-btn");
    if (!btn) return;
    btn.addEventListener("pointerdown", (e) => { e.preventDefault(); try { btn.setPointerCapture(e.pointerId); } catch (x) {} startTalking(); });
    ["pointerup", "pointercancel", "lostpointercapture"].forEach((k) => btn.addEventListener(k, stopTalking));
    btn.addEventListener("contextmenu", (e) => e.preventDefault()); // a long press on a phone
    btn.addEventListener("keydown", (e) => { if ((e.key === " " || e.key === "Enter") && !e.repeat) { e.preventDefault(); startTalking(); } });
    btn.addEventListener("keyup", (e) => { if (e.key === " " || e.key === "Enter") stopTalking(); });
  }

  /* ------------------------------------------------------------------ */
  /* BIRDS                                                               */
  /* ------------------------------------------------------------------ */
  function visitLabel(v) {
    if (!v) return "Unknown";
    if (v.empty || v.status === "empty") return v.species === "Person" ? "Person" : "Empty / no bird";
    if (!v.species) return "Unidentified";
    return [v].concat(v.also || []).map((b) => b.species + (b.count > 1 ? " ×" + b.count : "")).join(" + ");
  }
  /* Every species in a visit, the main one first. */
  function speciesOf(v) { return v.species ? [v.species].concat((v.also || []).map((b) => b.species)) : []; }
  /* "Blue Jay, House Finch" and back. */
  const alsoText = (v) => (v.empty ? "" : (v.also || []).map((b) => b.species).join(", "));
  function alsoField(v, id) {
    return '<label class="field">Other birds in it<input id="' + id + '" data-birds="many" placeholder="None" value="' + esc(alsoText(v)) + '"></label>';
  }
  function alsoFrom(v, id) { // undefined when it was not changed
    const names = $("#" + id).value.split(",").map((x) => x.trim()).filter(Boolean);
    if (names.join(", ") === alsoText(v)) return undefined;
    return names.map((n) => (v.also || []).find((b) => b.species === n) || n);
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
  /* True while this screen is still showing; checked after each request before drawing. */
  function showing(tab, sub) { return S.route.tab === tab && (sub == null || S.route.sub === sub) && !signInNeeded(); }

  function loadFailed(el, r) {
    if (r.status === 401) { S.auth = { enabled: true, authenticated: false, role: null }; return; } // render() asks for sign-in
    el.innerHTML = '<div class="card"><div class="empty">' + icon("info") + "<strong>Could not load this screen</strong><span>" + esc(r.error) + '</span><button class="btn" data-action="refresh" type="button">Retry</button></div></div>';
  }

  /* A visit was edited: update every copy on the current screen without reloading it. */
  function visitChanged(v) {
    for (const list of [S.visits, S.library.snaps]) {
      const i = list.findIndex((x) => x.id === v.id);
      if (i >= 0) list[i] = v;
    }
    $$('.media-card[data-visit="' + v.id + '"], .clip-card[data-snapshot="' + v.id + '"]').forEach((el) => {
      const box = document.createElement("div");
      box.innerHTML = el.matches(".media-card") ? visitCard(v) : libraryItem({ kind: "snapshot", t: toMs(v.ts || v.time), v });
      const next = box.firstElementChild;
      if (el.contains(overlayReturn)) overlayReturn = next.matches("button") ? next : $("button", next);
      el.replaceWith(next);
    });
    if (S.route.tab === "home") refreshHome();
    else loadSummary().then(() => { renderNav(); paintBirdsNav(); });
  }

  function paintBirdsNav() {
    setHtml($("#birds-nav"), BIRD_VIEWS.map((v) => {
      const c = v.id === "review" && S.pending ? '<span class="count">' + (S.pending > 99 ? "99+" : S.pending) + "</span>" : "";
      const on = S.route.sub === v.id;
      return '<button class="' + (on ? "on" : "") + '"' + (on ? ' aria-current="page"' : "") + ' data-go="birds/' + v.id + '" type="button">' + v.label + c + "</button>";
    }).join(""));
    fadeBirdsNav();
  }

  /* Fade the edge that hides more tabs, so it is clear the row scrolls. */
  function fadeBirdsNav() {
    const nav = $("#birds-nav");
    if (!nav) return;
    nav.classList.toggle("more-left", nav.scrollLeft > 4);
    nav.classList.toggle("more-right", nav.scrollLeft + nav.clientWidth < nav.scrollWidth - 4);
  }

  async function renderBirds() {
    // Keep the sub-navigation in place when moving between Birds screens.
    if (!$("#birds-body")) {
      $("#view").innerHTML = '<nav class="subnav" id="birds-nav" aria-label="Birds sections"></nav><div id="birds-body"></div>';
      $("#birds-nav").addEventListener("scroll", fadeBirdsNav, { passive: true });
    }
    paintBirdsNav();
    const current = $("#birds-nav .on");
    if (current) current.scrollIntoView({ block: "nearest", inline: "center" }); // clear of the faded edges
    const body = $("#birds-body"), sub = S.route.sub;
    const counts = loadSummary().then(() => { renderNav(); paintBirdsNav(); });
    if (sub === "review") await renderReview(body);
    else if (sub === "gallery") await renderGallery(body);
    else if (sub === "life") await renderLife(body);
    else if (sub === "known") await renderKnown(body);
    else if (sub === "patterns") await renderPatterns(body);
    else if (sub === "garden") await renderGarden(body);
    else if (sub === "dataset") await renderDataset(body);
    else if (sub === "settings") await renderBirdSettings(body);
    else await renderBirdsDay(body, counts);
  }

  /* One day at the feeder: the birds that came, and nothing else. */
  const dayKey = (d) => d.getFullYear() + "-" + String(d.getMonth() + 1).padStart(2, "0") + "-" + String(d.getDate()).padStart(2, "0");
  const BIRD_SORTS = [["new", "Newest first"], ["old", "Oldest first"], ["bird", "By bird"]];
  let daySeq = 0;

  async function renderBirdsDay(body, counts) {
    const today = dayKey(new Date());
    if (!S.day.date || S.day.date > today) S.day.date = today;
    body.innerHTML =
      '<div class="daybar"><div class="day-nav"><button class="icon-btn" data-day-step="-1" type="button" aria-label="Previous day">' + icon("chevLeft") + '</button><label class="day-pick"><span id="day-label"></span><input type="date" id="day-date" aria-label="Day" max="' + today + '"></label><button class="icon-btn" data-day-step="1" type="button" aria-label="Next day">' + icon("chevRight") + "</button></div>" +
        '<div class="seg" id="day-sort" role="group" aria-label="Order">' + BIRD_SORTS.map((s) => '<button data-sort="' + s[0] + '" type="button">' + s[1] + "</button>").join("") + "</div></div>" +
      '<div id="day-recap"></div><div class="chips" id="day-chips" role="group" aria-label="Species"></div><div id="day-grid"></div><div id="day-more"></div>';
    $$("[data-day-step]", body).forEach((x) => x.addEventListener("click", () => {
      const d = new Date(S.day.date + "T12:00:00");
      d.setDate(d.getDate() + Number(x.dataset.dayStep));
      pickDay(dayKey(d));
    }));
    $("#day-date").addEventListener("change", (e) => { if (e.target.value) pickDay(e.target.value); });
    $$("[data-sort]", body).forEach((x) => x.addEventListener("click", () => { S.day.sort = x.dataset.sort; store.set("birdSort", S.day.sort); drawDay(); }));
    $("#day-chips").addEventListener("click", (e) => { const x = e.target.closest("[data-day-species]"); if (x) { S.day.species = x.dataset.daySpecies; drawDay(); } });
    await Promise.all([loadDay(), counts]);
    if (showing("birds", "overview")) drawBoards();
  }

  function pickDay(date) {
    if (date > dayKey(new Date())) return;
    S.day.date = date;
    S.day.species = "";
    loadDay();
  }

  async function loadDay() {
    const seq = ++daySeq, date = S.day.date;
    $("#day-date").value = date;
    $("#day-label").textContent = fmtDay(date + "T12:00:00");
    $('[data-day-step="1"]').disabled = date >= dayKey(new Date());
    $("#day-grid").innerHTML = skeletonGrid(4);
    const [r, prefs] = await Promise.all([api("/api/birds/gallery?status=birds&limit=500&from=" + date + "&to=" + date), S.birdSort ? null : api("/api/birds/settings")]);
    if (seq !== daySeq || !showing("birds", "overview") || !$("#day-grid")) return; // another day was picked meanwhile
    if (!r.ok) { loadFailed($("#day-grid"), r); if (signInNeeded()) render(); return; }
    if (prefs && prefs.ok) S.birdSort = (prefs.data.settings.find((x) => x.key === "bird_sort") || {}).value;
    S.day.visits = asArray(r.data, ["visits"]);
    S.day.counts = r.data.counts || {};
    drawDay();
    loadRecap(date);
  }
  /* The day's film, above the visits. */
  async function loadRecap(date, again) {
    const r = await api("/api/recap?date=" + date), box = $("#day-recap");
    if (!box || S.day.date !== date) return;
    const d = r.ok ? r.data : {};
    if (!d.ready && !d.making && !(d.possible && S.day.visits.length > 1)) { setHtml(box, ""); return; }
    setHtml(box, d.ready
      ? '<button class="recap" data-action="recap-play" type="button"><img src="' + esc(d.poster) + '" alt=""><span class="recap-play">' + icon("play") + "</span><span><strong>Recap of the day</strong><small>The best moments in one video</small></span></button>"
      : '<div class="recap plain"><span class="grow"><strong>' + (d.making ? "Making the recap…" : "Recap of the day") + "</strong><small>" + (d.making ? "This takes a minute or two" : d.error ? esc(d.error) : "A short video of the best moments") + "</small></span>" +
        (d.making ? '<div class="spinner" aria-hidden="true"></div>' : '<button class="btn sm" data-action="recap-make" type="button">Make it now</button>') + "</div>");
    S.day.recap = d;
    if (d.making) setTimeout(() => { if (S.day.date === date) loadRecap(date, true); }, 4000);
    else if (again && d.ready) toast("The recap is ready");
  }
  async function makeRecap() {
    const r = await api("/api/recap", { method: "POST", json: { date: S.day.date } });
    if (!r.ok) { toast(r.error, true); return; }
    loadRecap(S.day.date, true);
  }
  function playFilm(title, url) {
    openSheet({ title, body: '<video class="film" src="' + esc(url) + '" controls autoplay playsinline></video><div class="row"><a class="btn sm" href="' + esc(url) + '" download="' + esc(title.toLowerCase().replace(/[^a-z0-9]+/g, "-")) + '.mp4">' + icon("download") + "Download</a></div>" });
  }

  /* Timelapses, in the Library */
  const LAPSES = { day: "Last 24 hours", week: "Last 7 days", month: "Last month", year: "The last year" };
  async function openLapses() {
    const r = await api("/api/timelapse");
    if (!r.ok) { toast(r.error, true); return; }
    openSheet({ title: "Timelapse", body: '<p class="muted small">One picture for every hour, or every day for the longer ones, turned into a film. Pictures without a bird in them come first, so you see the garden change.</p><div id="lapses"></div>' });
    drawLapses(r.data);
  }
  function drawLapses(d) {
    const box = $("#lapses");
    if (!box) return;
    setHtml(box, '<div class="list">' + d.timelapses.map((t) => '<div class="list-row static"><span class="li-label">' + LAPSES[t.id] + "<small>" + (t.making ? "Making it… " + Math.round((t.part || 0) * 100) + "%" : t.error ? esc(t.error) : t.pictures + (t.pictures === 1 ? " picture" : " pictures") + (t.made ? " · made " + ago(t.made) : "")) + "</small></span>" +
      (t.url ? '<button class="btn sm primary" data-lapse-play="' + t.id + '" type="button">' + icon("play") + "Play</button>" : "") +
      '<button class="btn sm" data-lapse="' + t.id + '" type="button"' + (t.making || t.pictures < 2 ? " disabled" : "") + ">" + (t.url ? "Again" : "Make") + "</button></div>").join("") + "</div>");
    $$("[data-lapse]", box).forEach((b) => b.addEventListener("click", async () => { const r = await api("/api/timelapse", { method: "POST", json: { id: b.dataset.lapse } }); if (r.ok) drawLapses(r.data); else toast(r.error, true); }));
    $$("[data-lapse-play]", box).forEach((b) => b.addEventListener("click", () => playFilm("Timelapse " + LAPSES[b.dataset.lapsePlay].toLowerCase(), d.timelapses.find((t) => t.id === b.dataset.lapsePlay).url)));
    if (d.timelapses.some((t) => t.making)) setTimeout(async () => { if (!$("#lapses")) return; const r = await api("/api/timelapse"); if (r.ok) drawLapses(r.data); }, 2000);
  }

  function drawDay() {
    const d = S.day, sort = d.sort || S.birdSort || "new", c = d.counts, names = {};
    d.visits.forEach((v) => speciesOf(v).forEach((n) => { names[n] = (names[n] || 0) + 1; }));
    if (d.species && !names[d.species]) d.species = "";
    $$("#day-sort [data-sort]").forEach((x) => { x.classList.toggle("on", x.dataset.sort === sort); x.setAttribute("aria-pressed", String(x.dataset.sort === sort)); });
    const chip = (name, label, n) => '<button class="chip' + (d.species === name ? " on" : "") + '" data-day-species="' + esc(name) + '" aria-pressed="' + (d.species === name) + '" type="button">' + esc(label) + " <b>" + n + "</b></button>";
    setHtml($("#day-chips"), d.visits.length ? chip("", "All birds", d.visits.length) + Object.keys(names).sort((x, y) => names[y] - names[x] || x.localeCompare(y)).map((n) => chip(n, n, names[n])).join("") : "");
    const list = d.visits.filter((v) => !d.species || speciesOf(v).includes(d.species)); // comes newest first
    if (sort === "old") list.reverse();
    if (sort === "bird") list.sort((x, y) => names[y.species] - names[x.species] || x.species.localeCompare(y.species) || toMs(y.ts) - toMs(x.ts));
    S.visits = list;
    const isToday = d.date === dayKey(new Date());
    $("#day-grid").innerHTML = list.length ? '<div class="visitor-grid">' + list.map(visitCard).join("") + "</div>"
      : '<div class="card"><div class="empty">' + icon("birds") + "<strong>" + (isToday ? "No birds yet today" : "No birds that day") + "</strong><span>" + (isToday ? "They show up here as soon as one is recognised." : "Pick another day above.") + "</span></div></div>";
    const more = [];
    if (c.pending) more.push('<button class="linkish" data-go="birds/review" type="button">' + c.pending + (c.pending === 1 ? " visit" : " visits") + " to review</button>");
    if (c.empty) more.push(c.empty + " empty " + (c.empty === 1 ? "visit" : "visits") + ' hidden <button class="linkish" data-action="show-empties" type="button">Show</button>');
    setHtml($("#day-more"), more.length ? '<p class="muted small day-note">' + more.join(" · ") + "</p>" : "");
  }

  /* Who came most, below the day. */
  function drawBoards() {
    const s = S.summary || {}, week = s.week && Array.isArray(s.week.species) ? s.week.species : [], all = s.all_time || {}, allSpecies = Array.isArray(all.species) ? all.species : [];
    if (!allSpecies.length || $("#day-boards")) return;
    $("#birds-body").insertAdjacentHTML("beforeend", '<div class="two-col section-gap" id="day-boards">' +
      '<div class="card pad"><div class="card-title"><h3>Last 7 days</h3><button class="btn sm" data-go="birds/patterns" type="button">Patterns</button></div>' + speciesBars(week, 8) + "</div>" +
      '<div class="card pad"><div class="card-title"><h3>All time</h3><span class="muted small">' + allSpecies.length + " species</span></div>" + speciesBars(allSpecies, 8) + "</div></div>");
  }

  function visitCard(v) {
    const conf = pct(v.confidence);
    return '<button class="media-card" data-visit="' + esc(v.id) + '" type="button">' +
      '<div class="mc-img">' + (v.snapshot_url ? imgHtml(small(v.snapshot_url)) : icon(v.clip_url ? "videoSet" : "birds")) +
      statusPill(v) + (v.clip_url ? '<span class="clip-flag">' + icon("play") + "Clip</span>" : "") + "</div>" +
      '<div class="mc-body"><strong>' + esc(visitLabel(v)) + "</strong><span>" + esc(fmtTime(v.time || v.ts)) + (conf != null && !v.empty ? " · " + conf + "%" : "") + "</span></div></button>";
  }

  /* Review queue */
  async function renderReview(body) {
    body.innerHTML = '<div class="review-layout"><div class="skeleton sk-block" style="aspect-ratio:16/13" aria-busy="true"></div>' + skeletonCard(8) + "</div>";
    const queue = S.review.queue;
    const r = await api("/api/birds/review?limit=200&queue=" + queue);
    if (!showing("birds", "review") || queue !== S.review.queue) return;
    if (!r.ok) return loadFailed(body, r);
    S.review.items = asArray(r.data, ["visits"]);
    S.review.index = 0;
    S.review.counts = r.data.counts;
    S.pending = r.data.pending_count;
    body.innerHTML = '<div class="filterbar"><div class="seg" id="rv-queues" role="group" aria-label="Queue"></div><span class="grow"></span><span id="rv-all"></span></div><p class="muted small rv-hint" id="rv-hint"></p><div id="rv-root"></div>';
    drawReview();
  }

  const QUEUES = [
    ["review", "To review", ""],
    ["imported", "Imported", "Recordings you imported. Confirm the bird, or correct it, and the next one comes up."],
    ["filed", "Filed Empty", "Nothing moved and no bird was recognised, so these skipped To review. Their clips are deleted after the days set under Settings."],
    ["empty", "Empty", "Visits you marked as Empty or Person. They stay hidden everywhere else."],
    ["labelled", "Labelled", "Birds that were confirmed, by you or automatically."],
  ];
  function pickQueue(q) { S.review.queue = q; renderReview($("#birds-body")); }

  function drawQueues() {
    const q = S.review.queue, c = S.review.counts;
    c.review = S.pending;
    setHtml($("#rv-queues"), QUEUES.filter((x) => x[0] !== "imported" || c.imported || q === "imported").map((x) => '<button data-queue="' + x[0] + '" class="' + (x[0] === q ? "on" : "") + '" aria-pressed="' + (x[0] === q) + '" type="button">' + x[1] + (c[x[0]] ? " <b>" + c[x[0]] + "</b>" : "") + "</button>").join(""));
    $("#rv-hint").textContent = QUEUES.find((x) => x[0] === q)[2];
    $("#rv-hint").hidden = !$("#rv-hint").textContent;
    setHtml($("#rv-all"), q === "filed" && S.review.items.length > 1 ? '<button class="btn sm soft" data-rv="all-empty" type="button">' + icon("check") + "All " + S.review.items.length + " are empty</button>" : "");
  }

  /* Agree with everything filed as Empty that is on the list. */
  async function confirmEmpties() {
    const ids = S.review.items.map((v) => v.id);
    const r = await api("/api/birds/review/bulk-empty", { method: "POST", json: { ids } });
    toast(r.ok ? r.data.confirmed + " marked as empty" : "Not saved: " + r.error, !r.ok);
    if (showing("birds", "review")) renderReview($("#birds-body"));
  }

  function drawReview() {
    if (!$("#rv-root")) return;
    const items = S.review.items;
    drawQueues();
    S.review.index = Math.max(0, Math.min(S.review.index, items.length - 1));
    renderNav();
    paintBirdsNav();
    if (!items.length) {
      $("#rv-root").innerHTML = '<div class="card"><div class="empty">' + icon("check") + (S.review.queue === "review" ? "<strong>Review queue is clear</strong><span>Every visit has been confirmed, corrected, or marked empty.</span>" : "<strong>Nothing here</strong>") + "<button class=\"btn soft\" data-go=\"birds/gallery\" type=\"button\">Browse gallery</button></div></div>";
      return;
    }
    if (!$("#rv-main")) $("#rv-root").innerHTML = '<div class="review-layout"><div class="review-card"><div id="rv-main"></div><div class="review-pos" id="rv-pos"></div></div><div class="card pad" id="rv-queue"></div></div>';
    setHtml($("#rv-main"), reviewCardHtml(items[S.review.index]));
    drawReviewQueue();
    const next = items[S.review.index + 1];
    if (next && next.snapshot_url) new Image().src = next.snapshot_url; // so confirming feels instant
  }

  /* The queue list and position, painted apart from the card so an update never clears typed text. */
  function drawReviewQueue() {
    const items = S.review.items, i = S.review.index, list = $(".queue-list");
    const top = list ? list.scrollTop : 0;
    setHtml($("#rv-pos"), '<button class="btn sm" data-rv="prev" type="button"' + (i === 0 ? " disabled" : "") + ">" + icon("chevLeft") + 'Previous</button><span class="muted small">' + (i + 1) + " of " + items.length + '</span><button class="btn sm" data-rv="next" type="button"' + (i >= items.length - 1 ? " disabled" : "") + ">Skip" + icon("chevRight") + "</button>");
    drawQueues();
    setHtml($("#rv-queue"), '<div class="card-title"><h3>' + QUEUES.find((x) => x[0] === S.review.queue)[1] + '</h3><span class="pill' + (S.review.queue === "review" ? " warn" : "") + '">' + (S.review.counts[S.review.queue] || items.length) + "</span></div>" +
      (S.review.queue === "review" && items.some((q) => q.species && q.confidence != null) ? '<button class="btn sm soft bulk-open" data-rv="bulk" type="button">' + icon("check") + "Confirm several at once</button>" : "") +
      '<div class="queue-list">' + items.map((q, idx) => '<button class="queue-item' + (idx === i ? " on" : "") + '" data-rv-jump="' + idx + '" type="button">' +
        (q.snapshot_url ? imgHtml(small(q.snapshot_url), "thumb") : '<span class="thumb">' + icon("birds") + "</span>") +
        '<span class="qi-main"><strong>' + esc(visitLabel(q)) + "</strong><span>" + esc(fmtTime(q.time || q.ts)) + "</span></span></button>").join("") + "</div>");
    if (top) $(".queue-list").scrollTop = top;
  }

  /* The classifier's other ideas; tapping one fills in the species. */
  function guessesHtml(v) {
    const other = (v.suggested || []).filter((g) => g.species && g.species !== v.species);
    if (!other.length) return "";
    return '<div class="guesses"><span class="muted small">' + (v.species ? "Could also be" : "Best guesses") + "</span>" + other.map((g) => {
      const c = pct(g.confidence);
      return '<button class="btn sm" data-rv="guess" data-guess="' + esc(g.species) + '" type="button">' + esc(g.species) + (c != null ? " · " + c + "%" : "") + "</button>";
    }).join("") + "</div>";
  }

  /* What can be done with a visit: action, label, look, icon, key and what the key does. */
  function reviewButtons(v) {
    const q = S.review.queue;
    const empty = ["empty", q === "filed" ? "Yes, empty" : "Mark empty", q === "filed" ? " primary" : "", "x", "E", "empty"];
    const person = ["person", "Person", "", "user", "P", "person"];
    const correct = ["correct", v.empty ? "It is this bird" : "Save correction", " soft", "feedback"];
    const back = ["reopen", "Back to review", "", "refresh", "R", "back to review"];
    if (q === "filed") return [empty, correct, person, back];
    if (q === "empty") return [correct, back];
    if (q === "labelled") return [correct, empty, person, back];
    return [["confirm", "Confirm", " primary", "check", "C", "confirm"], correct, empty, person];
  }

  function reviewCardHtml(v) {
    const conf = pct(v.confidence);
    const media = v.clip_url
      ? '<video src="' + esc(v.clip_url) + '" controls playsinline preload="metadata"' + (v.snapshot_url ? ' poster="' + esc(v.snapshot_url) + '"' : "") + "></video>"
      : v.snapshot_url ? '<img src="' + esc(v.snapshot_url) + '" alt="Visit snapshot" decoding="async">' : icon("birds");
    return '<div class="review-media">' + media + "</div>" +
        '<div class="review-body">' +
          '<div class="review-detect"><div class="grow"><div class="muted small">Detected species</div><h3>' + esc(visitLabel(v)) + "</h3></div>" +
            (conf != null ? '<span class="conf">Confidence<div class="bar-track"><i style="width:' + conf + '%"></i></div><b>' + conf + "%</b></span>" : "") + statusPill(v) + "</div>" +
          '<div class="muted small">Visit #' + esc(v.id) + " · " + esc(fmtTime(v.time || v.ts)) + (v.camera ? " · " + esc(cameraLabel(v.camera)) : "") + "</div>" +
          guessesHtml(v) +
          '<div class="form-grid"><label class="field">Correct species<input id="rv-species" data-birds="one" placeholder="Start typing a species" value="' + esc(v.empty ? "" : v.species || "") + '"></label>' +
          alsoField(v, "rv-also") +
          '<label class="field">Notes<input id="rv-notes" placeholder="Optional notes" value="' + esc(v.notes || "") + '"></label></div>' +
          '<div class="review-actions">' + reviewButtons(v).map((x) => '<button class="btn' + x[2] + '" data-rv="' + x[0] + '" type="button">' + icon(x[3]) + x[1] + "</button>").join("") + "</div>" +
          '<p class="muted small kbd-hint">' + reviewButtons(v).filter((x) => x[4]).map((x) => "<kbd>" + x[4] + "</kbd> " + x[5]).join(" · ") + ' · <kbd>←</kbd> <kbd>→</kbd> move through the queue</p>' +
        "</div>";
  }

  /* Confirm every confident visit of one species in a single tap, with undo. */
  function openBulkConfirm() {
    let floor = 0.9, last = null, changed = false, load = 0;
    const draw = async (el) => {
      const mine = ++load;
      const r = await api("/api/birds/review/groups?min_confidence=" + floor);
      const box = $("#bulk-list", el);
      if (!box || mine !== load) return;
      if (!r.ok) { box.innerHTML = '<div class="empty">' + icon("info") + "<span>" + esc(r.error) + "</span></div>"; return; }
      S.pending = r.data.pending_count;
      box.innerHTML = (last ? '<div class="banner info bulk-done">' + icon("check") + '<div class="grow">Confirmed ' + last.ids.length + " × " + esc(last.species) + '</div><button class="btn sm" data-bulk-undo type="button">Undo</button></div>' : "") +
        (r.data.groups.length ? r.data.groups.map((g, i) =>
          '<div class="bulk-row"><span class="grow"><strong>' + esc(g.species) + "</strong><small>" + g.count + (g.count === 1 ? " visit" : " visits") + '</small></span><button class="btn sm primary" data-bulk="' + i + '" type="button" aria-label="Confirm ' + g.count + " " + esc(g.species) + '">Confirm ' + g.count + "</button></div>").join("")
          : '<div class="empty">' + icon("birds") + "<span>No unreviewed birds at this confidence.</span></div>");
      $$("[data-bulk]", box).forEach((b) => b.addEventListener("click", async () => {
        const g = r.data.groups[Number(b.dataset.bulk)];
        $$("button", box).forEach((x) => { x.disabled = true; });
        const done = await api("/api/birds/review/bulk-confirm", { method: "POST", json: { species: g.species, min_confidence: floor, up_to_id: g.up_to_id } });
        if (done.ok && done.data.ids.length) { last = { species: g.species, ids: done.data.ids }; changed = true; }
        else if (!done.ok) toast("Not confirmed: " + done.error, true);
        draw(el);
      }));
      const undo = $("[data-bulk-undo]", box);
      if (undo) undo.addEventListener("click", async () => {
        $$("button", box).forEach((x) => { x.disabled = true; });
        const back = await api("/api/birds/review/bulk-reopen", { method: "POST", json: { ids: last.ids } });
        if (back.ok) { toast(back.data.reopened + " sent back to review"); last = null; }
        else toast("Could not undo: " + back.error, true);
        draw(el);
      });
    };
    openSheet({
      title: "Confirm several at once",
      body: '<p class="muted small">Only includes birds the classifier was at least this sure about:</p>' +
        '<div class="seg bulk-floor" role="group" aria-label="Minimum confidence">' + [0.95, 0.9, 0.8, 0.7].map((f) => '<button data-floor="' + f + '" class="' + (f === floor ? "on" : "") + '" aria-pressed="' + (f === floor) + '" type="button">' + Math.round(f * 100) + "%</button>").join("") + "</div>" +
        '<div id="bulk-list" aria-live="polite">' + skeletonCard(3) + "</div>",
      onMount: (el) => {
        $$("[data-floor]", el).forEach((b) => b.addEventListener("click", () => {
          floor = Number(b.dataset.floor);
          $$("[data-floor]", el).forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", String(x === b)); });
          draw(el);
        }));
        draw(el);
      },
      onClose: () => { if (changed && showing("birds", "review")) renderReview($("#birds-body")); },
    });
  }

  function stepReview(by) {
    if (!S.review.items[S.review.index + by]) return;
    S.review.index += by;
    drawReview();
  }

  let reviewSaving = 0;
  /* Move on to the next visit at once; if saving fails, the visit returns to the queue. */
  async function reviewAction(action) {
    const { items, index } = S.review;
    const v = items[index], queue = S.review.queue, pending = queue === "review" || queue === "imported";
    if (!v || !reviewButtons(v).some((x) => x[0] === action)) return;
    const notes = $("#rv-notes").value;
    const species = $("#rv-species").value.trim();
    if (action === "correct" && !species) { toast("Enter the correct species first", true); $("#rv-species").focus(); return; }
    const json = {};
    if (notes !== (v.notes || "")) json.notes = notes;
    if ((action === "confirm" || action === "correct") && species && (v.empty || species !== (v.species || ""))) json.species = species;
    if (action === "person") json.person = true;
    if (action === "confirm" || action === "correct") json.also = alsoFrom(v, "rv-also");
    const call = action === "reopen" ? "/reopen" : action === "empty" || action === "person" ? "/empty" : "/confirm";
    items.splice(index, 1);
    if (pending) S.pending = Math.max(0, S.pending - 1);
    if (queue !== "review") S.review.counts[queue]--;
    drawReview();
    reviewSaving++;
    const r = await api("/api/birds/review/" + v.id + call, { method: "POST", json });
    reviewSaving--;
    if (r.ok) {
      S.pending = r.data.pending_count;
      const to = action === "reopen" ? "" : call === "/empty" ? "empty" : "labelled"; // where it went
      if (to) S.review.counts[to] = (S.review.counts[to] || 0) + 1;
      if (S.review.items === items) drawQueues();
      renderNav(); paintBirdsNav();
      toast(action === "empty" ? "Marked as empty" : action === "person" ? "Marked as a person" : action === "reopen" ? "Back in To review" : "Confirmed " + (species || "visit"));
    } else {
      toast("Visit #" + v.id + " was not saved: " + r.error, true);
      if (S.review.items !== items) return; // the queue was reloaded meanwhile and has it again
      const wasEmpty = !items.length;
      const at = Math.min(index, items.length);
      items.splice(at, 0, v);
      if (!wasEmpty && at <= S.review.index) S.review.index++; // stay on the visit being looked at
      if (pending) S.pending++;
      if (queue !== "review") S.review.counts[queue]++;
      if (wasEmpty) drawReview();
      else if ($("#rv-main")) { drawReviewQueue(); renderNav(); paintBirdsNav(); }
    }
    // The queue loads 200 at a time; fetch the next batch once this one is done.
    if (!S.review.items.length && (pending ? S.pending : S.review.counts[queue]) > 0 && !reviewSaving && showing("birds", "review")) renderReview($("#birds-body"));
  }

  /* Gallery */
  async function renderGallery(body) {
    const reload = debounce(() => loadGallery(), 250);
    body.innerHTML =
      '<div class="filterbar">' +
        '<label class="search">' + icon("search") + '<input class="input" id="gal-q" type="search" aria-label="Search visits" placeholder="Search species or notes" value="' + esc(S.gallery.q) + '"></label>' +
        '<select class="input" id="gal-species" aria-label="Species">' + speciesOptions(S.species || []) + "</select>" +
        '<div class="seg" id="gal-status">' + [["birds", "Birds"], ["verified", "Verified"], ["pending", "To review"], ["empty", "Empty"]].map((s) => '<button data-gs="' + s[0] + '" class="' + (S.gallery.status === s[0] ? "on" : "") + '" aria-pressed="' + (S.gallery.status === s[0]) + '" type="button">' + s[1] + "</button>").join("") + "</div>" +
      "</div>" +
      '<div id="gal-grid"></div>';
    $("#gal-q").addEventListener("input", (e) => { S.gallery.q = e.target.value; reload(); });
    $("#gal-species").addEventListener("change", (e) => { S.gallery.species = e.target.value; loadGallery(); });
    $$("#gal-status [data-gs]").forEach((b) => b.addEventListener("click", () => {
      S.gallery.status = b.dataset.gs;
      $$("#gal-status [data-gs]").forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); });
      loadGallery();
    }));
    await loadGallery();
  }

  function speciesOptions(names) {
    const chosen = S.gallery.species;
    if (chosen && !names.includes(chosen)) names = [chosen].concat(names);
    return '<option value="">All species</option>' + names.map((n) => "<option" + (n === chosen ? " selected" : "") + ">" + esc(n) + "</option>").join("");
  }

  let gallerySeq = 0;
  /* Load the first page for the current filters, or append the next one. */
  async function loadGallery(more) {
    const grid = $("#gal-grid");
    if (!grid) return;
    const seq = ++gallerySeq, g = S.gallery;
    if (more) $("#gal-more button").disabled = true;
    else { g.offset = 0; grid.innerHTML = skeletonGrid(8); }
    const params = new URLSearchParams({ limit: GALLERY_PAGE, offset: g.offset });
    if (g.species) params.set("species", g.species);
    params.set("status", g.status);
    if (g.q.trim()) params.set("q", g.q.trim());
    const r = await api("/api/birds/gallery?" + params);
    if (seq !== gallerySeq || !grid.isConnected) return; // a newer search replaced this one
    if (!r.ok) {
      if (!more) { loadFailed(grid, r); if (signInNeeded()) render(); return; }
      toast(r.error, true);
      $("#gal-more button").disabled = false;
      return;
    }
    const page = asArray(r.data, ["visits"]);
    g.offset += page.length;
    g.total = r.data.total;
    if (more) {
      // A visit that arrived since the last page shifts the offsets, so skip repeats.
      const seen = new Set(S.visits.map((v) => v.id));
      const fresh = page.filter((v) => !seen.has(v.id));
      S.visits = S.visits.concat(fresh);
      $(".visitor-grid", grid).insertAdjacentHTML("beforeend", fresh.map(visitCard).join(""));
    } else {
      S.visits = page;
      setHtml($("#gal-species"), speciesOptions(asArray(r.data, ["species"])));
      grid.innerHTML = page.length
        ? '<p class="muted small gal-count" id="gal-count" role="status"></p><div class="visitor-grid">' + page.map(visitCard).join("") + '</div><div class="more-row" id="gal-more"></div>'
        : '<div class="card"><div class="empty">' + icon("image") + "<strong>No matching visits</strong><span>Try a different species, status, or search.</span></div></div>";
      if (!page.length) return;
    }
    $("#gal-count").textContent = "Showing " + S.visits.length + " of " + g.total;
    const done = !page.length || g.offset >= g.total;
    $("#gal-more").innerHTML = done ? "" : '<button class="btn" data-action="gallery-more" type="button">Load more</button>';
  }

  /* Lightbox / visit detail */
  let lightbox = null; // { list, index } while open; the list stays fixed even if the screen refreshes
  function openVisit(id) {
    const list = S.visits;
    const index = list.findIndex((x) => String(x.id) === String(id));
    if (index < 0) return;
    mountOverlay('<div class="overlay lightbox" data-overlay><div class="lb-inner" id="lightbox" role="dialog" aria-modal="true" tabindex="-1" aria-label="Visit details"></div></div>', () => { lightbox = null; });
    lightbox = { list, index };
    drawVisit();
  }
  function stepVisit(by) {
    if (!lightbox || !lightbox.list[lightbox.index + by]) return;
    lightbox.index += by;
    drawVisit();
    if (document.activeElement === document.body) $("#lightbox").focus(); // the arrow just used is gone at either end
  }
  function drawVisit() {
    const { list, index } = lightbox;
    const v = list[index];
    const conf = pct(v.confidence);
    const media = v.clip_url
      ? '<video src="' + esc(v.clip_url) + '" controls playsinline preload="metadata"' + (v.snapshot_url ? ' poster="' + esc(v.snapshot_url) + '"' : "") + "></video>"
      : v.snapshot_url ? '<img src="' + esc(v.snapshot_url) + '" alt="Visit snapshot" decoding="async">' : '<div class="lb-empty">No media for this visit</div>';
    const arrow = (by, name, ico, label) => '<button class="lb-nav ' + name + '" data-lb-step="' + by + '" type="button" aria-label="' + label + '"' + (list[index + by] ? "" : " disabled") + ">" + icon(ico) + "</button>";
    setHtml($("#lightbox"),
      '<div class="lb-media">' + media + arrow(-1, "prev", "chevLeft", "Previous visit") + arrow(1, "next", "chevRight", "Next visit") + "</div>" +
      '<div class="lb-side"><div class="row"><h2 class="grow">' + esc(visitLabel(v)) + "</h2>" + statusPill(v) + '<button class="icon-btn star' + (v.favorite ? " on" : "") + '" data-star type="button" aria-pressed="' + !!v.favorite + '" aria-label="Favorite" title="Favorite">' + icon("star") + '</button><button class="icon-btn" data-close type="button" aria-label="Close">' + icon("x") + "</button></div>" +
      '<div class="muted small">Visit #' + esc(v.id) + " · " + esc(fmtTime(v.time || v.ts)) + (conf != null && !v.empty ? " · " + conf + "% confidence" : "") + "</div>" +
      '<label class="field">Species<input id="lb-species" data-birds="one" placeholder="Start typing a species" value="' + esc(v.empty ? "" : v.species || "") + '"></label>' +
      alsoField(v, "lb-also") +
      (!v.empty && v.species ? '<div id="lb-known"></div>' : "") +
      '<label class="field">Notes<textarea id="lb-notes" rows="3">' + esc(v.notes || "") + "</textarea></label>" +
      '<div class="review-actions"><button class="btn primary" data-lb="save" type="button">Save</button>' + (v.empty ? "" : '<button class="btn" data-lb="confirm" type="button">' + icon("check") + "Confirm</button>") + '' + (v.empty ? '<button class="btn" data-lb="reopen" type="button">Back to review</button>' : '<button class="btn" data-lb="empty" type="button">Mark empty</button>') + "</div>" +
      (v.clip_removed ? '<p class="muted small">Its clip was deleted ' + esc(fmtTime(v.clip_removed)) + ", as set under Birds > Settings.</p>" : "") +
      (v.clip_url ? '<a class="btn sm" href="' + esc(v.clip_url) + '" download>' + icon("download") + "Download clip</a>" : "") +
      (v.snapshot_url ? '<a class="btn sm" href="' + esc(v.snapshot_url) + '" download>' + icon("download") + "Download snapshot</a>" : "") +
      "</div>");
    if (!v.empty && v.species) drawVisitKnown(v);
  }

  async function starVisit() {
    const v = lightbox.list[lightbox.index], on = !v.favorite;
    const r = await api("/api/birds/visits/" + v.id, { method: "PATCH", json: { favorite: on } });
    if (!r.ok) { toast(r.error, true); return; }
    v.favorite = on;
    const b = $("[data-star]");
    if (b) { b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); }
    toast(on ? "Added to your favorites" : "No longer a favorite");
  }
  async function saveVisit(action) {
    const v = lightbox.list[lightbox.index];
    const species = $("#lb-species").value.trim();
    const notes = $("#lb-notes").value;
    const json = {};
    if (notes !== (v.notes || "")) json.notes = notes;
    if (action !== "empty" && action !== "reopen" && species && (v.empty || species !== (v.species || ""))) json.species = species;
    if (action !== "empty" && action !== "reopen") { const also = alsoFrom(v, "lb-also"); if (also) json.also = also; }
    if (action === "save" && !Object.keys(json).length) { closeOverlay(); return; }
    if (action === "save" && json.species) json.verified = true; // naming the bird settles the review; editing notes does not
    const buttons = $$("[data-lb]");
    buttons.forEach((b) => { b.disabled = true; });
    const r = action === "save"
      ? await api("/api/birds/visits/" + v.id, { method: "PATCH", json })
      : await api("/api/birds/review/" + v.id + "/" + action, { method: "POST", json });
    buttons.forEach((b) => { b.disabled = false; });
    if (!r.ok) { toast(r.error || "Could not update visit", true); return; }
    toast("Visit updated");
    visitChanged(r.data.visit);
    if (lightbox && lightbox.list[lightbox.index].id === v.id) closeOverlay();
  }

  /* Life list: every kind of bird that has been here */
  const MONTHS = ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"];
  async function renderLife(body) {
    body.innerHTML = skeletonGrid(6);
    const r = await api("/api/birds/life-list");
    if (!showing("birds", "life")) return;
    if (!r.ok) return loadFailed(body, r);
    const list = S.life = r.data.species, fresh = Date.now() - 7 * 86400e3;
    body.innerHTML = list.length ? '<div class="life-head"><h3>' + list.length + (list.length === 1 ? " species" : " species") + '</h3><span class="muted small">Newest arrivals first</span></div><div class="visitor-grid">' + list.map((s, i) =>
        '<button class="media-card" data-life="' + i + '" type="button"><div class="mc-img">' + (s.best ? imgHtml(small(s.best.snapshot_url)) : icon("birds")) + (toMs(s.first) > fresh ? '<span class="pill accent">New</span>' : "") + "</div>" +
        '<div class="mc-body"><strong>' + esc(s.species) + "</strong><span>Since " + esc(fmtDay(s.first).replace(/^(Today|Yesterday)$/, (x) => x.toLowerCase())) + " · " + s.visits + (s.visits === 1 ? " visit" : " visits") + "</span></div></button>").join("") + "</div>"
      : '<div class="card"><div class="empty">' + icon("birds") + "<strong>Your life list starts with the first bird</strong><span>Every new kind that visits is added here with its best picture.</span></div></div>";
    $$("[data-life]", body).forEach((b) => b.addEventListener("click", () => openLife(list[b.dataset.life])));
  }
  function openLife(s) {
    const top = Math.max(...s.months, 1), peak = s.hours.indexOf(Math.max(...s.hours));
    const stat = (k, v) => '<div class="stat"><div class="k">' + k + '</div><div class="v sm">' + esc(v) + "</div></div>";
    openSheet({ title: s.species,
      body: (s.best ? '<img class="life-photo" src="' + esc(s.best.snapshot_url) + '" alt="' + esc(s.species) + '">' : "") +
        '<div class="today-strip">' + stat("First visit", fmtTime(s.first)) + stat("Last visit", fmtTime(s.last)) + stat("Visits", s.visits) + stat("Days seen", s.days) + stat("Most at once", s.most) + stat("Busiest hour", new Date(2000, 0, 1, peak).toLocaleTimeString(undefined, { hour: "numeric" })) + "</div>" +
        '<h4>Through the year</h4><div class="months" role="img" aria-label="Visits per month">' + s.months.map((n, i) => '<div title="' + n + '"><i style="height:' + Math.round((n / top) * 100) + '%"></i><span>' + MONTHS[i] + "</span></div>").join("") + "</div>" +
        '<div class="row"><button class="btn primary" id="life-all" type="button">See all visits</button></div>' +
        '<p class="muted small">To choose the picture yourself, open a visit and give it a star.</p>',
      onMount: (el) => $("#life-all", el).addEventListener("click", () => { closeOverlay(); S.gallery.species = s.species; S.gallery.status = "birds"; S.gallery.q = ""; go("birds/gallery"); }) });
  }

  /* Birds that somebody knows by a mark. See known.py. */
  const mayName = () => !S.auth.enabled || S.auth.role !== "viewer";
  const knownKinds = (v) => [v.species].concat((v.also || []).map((b) => b.species));
  /* A close-up of a picture around a spot, with a ring on it. */
  function spotHtml(url, x, y, alt) {
    const Z = 2.3, w = Z * 100, h = Z * 75; // how large the picture is in a frame of 4 to 3, in percent of its width and height
    const left = Math.min(0, Math.max(100 - w, 50 - x * w)), top = Math.min(0, Math.max(100 - h, 50 - y * h));
    return '<span class="spot"><img src="' + esc(url) + '" alt="' + esc(alt) + '" style="width:' + w + "%;left:" + left.toFixed(1) + "%;top:" + top.toFixed(1) + '%" decoding="async">' +
      '<i style="left:' + (left + x * w).toFixed(1) + "%;top:" + (top + y * h).toFixed(1) + '%"></i></span>';
  }
  async function drawVisitKnown(v) {
    const r = await api("/api/known?visit=" + v.id), box = $("#lb-known");
    if (!box || !r.ok || !lightbox || lightbox.list[lightbox.index].id !== v.id) return;
    const said = r.data.said, is = r.data.birds.filter((b) => said[b.id] === "yes"), maybe = r.data.birds.filter((b) => said[b.id] === "maybe");
    box.innerHTML = (is.length ? '<div class="chips">' + is.map((b) => '<button class="chip on" data-bird="' + b.id + '" type="button">' + esc(b.name) + "</button>").join("") + "</div>" : "") +
      maybe.map((b) => '<div class="row"><span class="grow">Is this ' + esc(b.name) + '?</span>' + (mayName() ? '<button class="btn sm primary" data-say="yes" data-of="' + b.id + '" type="button">Yes</button><button class="btn sm" data-say="no" data-of="' + b.id + '" type="button">No</button>' : "") + "</div>").join("") +
      (mayName() && v.snapshot_url ? '<button class="btn sm" id="lb-i-know" type="button">' + icon("birds") + "I know this bird</button>" : "");
    $$("[data-bird]", box).forEach((b) => b.addEventListener("click", () => openKnown(b.dataset.bird)));
    $$("[data-say]", box).forEach((b) => b.addEventListener("click", async () => {
      b.disabled = true;
      const s = await api("/api/known/answer", { method: "POST", json: { id: Number(b.dataset.of), visit: v.id, answer: b.dataset.say } });
      if (!s.ok) toast(s.error, true);
      drawVisitKnown(v);
    }));
    if ($("#lb-i-know")) $("#lb-i-know").addEventListener("click", () => nameBird(v, r.data.birds.filter((b) => !said[b.id] || said[b.id] === "maybe")));
  }
  function nameBird(v, birds) {
    let at = null;
    const kinds = knownKinds(v), mine = birds.filter((b) => kinds.includes(b.species));
    openSheet({ title: "I know this bird",
      body: '<p class="muted">Tap the spot that sets this bird apart: a white feather, a bald patch, a band on its leg.</p>' +
        '<div class="tap" id="kb-tap" tabindex="0" role="application" aria-label="Picture of the bird. Tap the mark, or move the ring with the arrow keys"><img src="' + esc(v.snapshot_url) + '" alt="' + esc(visitLabel(v)) + '" draggable="false"><i hidden></i></div>' +
        '<div class="stack">' + (mine.length ? line("Which bird is it", selectHtml("kb-which", "", [["", "A new one"]].concat(mine.map((b) => [String(b.id), b.name])))) : "") +
        '<div class="stack" id="kb-new"><label class="field">Its name<input id="kb-name" maxlength="40" placeholder="Patches" autocomplete="off"></label>' +
          (kinds.length > 1 ? '<label class="field">Which of the birds' + selectHtml("kb-kind", kinds[0], kinds.map((k) => [k, k])) + "</label>" : "") +
          '<label class="field">What to look for<input id="kb-mark" maxlength="120" placeholder="White feather on the left wing"></label></div></div>' +
        '<p class="muted small">Pick something that lasts. A crest goes up and down with the bird\'s mood, and wet feathers look different.</p>',
      foot: '<button class="btn" data-close type="button">Cancel</button><button class="btn primary" id="kb-save" type="button">Save</button>',
      onMount: (el) => {
        const tap = $("#kb-tap", el), ring = $("i", tap), which = $("#kb-which", el);
        const put = (x, y) => { at = { x: Math.min(1, Math.max(0, x)), y: Math.min(1, Math.max(0, y)) }; ring.hidden = false; ring.style.left = at.x * 100 + "%"; ring.style.top = at.y * 100 + "%"; };
        tap.addEventListener("click", (e) => { const b = tap.getBoundingClientRect(); put((e.clientX - b.left) / b.width, (e.clientY - b.top) / b.height); });
        tap.addEventListener("keydown", (e) => {
          const d = { ArrowLeft: [-0.02, 0], ArrowRight: [0.02, 0], ArrowUp: [0, -0.03], ArrowDown: [0, 0.03] }[e.key];
          if (d) { e.preventDefault(); put((at ? at.x : 0.5) + d[0], (at ? at.y : 0.5) + d[1]); }
        });
        if (which) which.addEventListener("change", () => { $("#kb-new", el).hidden = !!which.value; });
        $("#kb-save", el).addEventListener("click", async (e) => {
          const old = which && which.value;
          if (!at && !old) { toast("Tap the mark on the picture first", true); return; }
          if (!old && !$("#kb-name", el).value.trim()) { toast("Give the bird a name", true); $("#kb-name", el).focus(); return; }
          e.target.disabled = true; e.target.textContent = "Saving…";
          const r = old ? await api("/api/known/spot", { method: "POST", json: { id: Number(old), visit: v.id, ...(at || {}) } })
            : await api("/api/known", { method: "POST", json: { visit: v.id, name: $("#kb-name", el).value, mark: $("#kb-mark", el).value, species: $("#kb-kind", el) ? $("#kb-kind", el).value : v.species, ...at } });
          if (!r.ok) { toast(r.error, true); e.target.disabled = false; e.target.textContent = "Save"; return; }
          toast(old ? "Saved" : "Roost now looks for " + r.data.name);
          openKnown(r.data.id, r);
        });
      } });
  }
  const askHtml = (q) => '<div class="card pad ask" data-ask="' + q.visit + '" data-of="' + q.bird + '"><h3>Is this ' + esc(q.name) + "?</h3>" +
    '<div class="ask-two"><figure>' + spotHtml(q.picture, q.x, q.y, "The visit in question") + "<figcaption>" + esc(fmtTime(q.ts)) + "</figcaption></figure>" +
      (q.known ? "<figure>" + spotHtml(q.known.picture, q.known.x, q.known.y, q.name) + "<figcaption>" + esc(q.name) + (q.mark ? ": " + esc(q.mark) : "") + "</figcaption></figure>" : "") + "</div>" +
    (mayName() ? '<div class="row"><button class="btn primary" data-say="yes" type="button">Yes</button><button class="btn" data-say="no" type="button">No</button></div>' : "") + "</div>";
  function wireAsks(root, then) {
    $$("[data-say]", root).forEach((b) => b.addEventListener("click", async () => {
      const card = b.closest("[data-ask]");
      $$("button", card).forEach((x) => { x.disabled = true; });
      const r = await api("/api/known/answer", { method: "POST", json: { id: Number(card.dataset.of), visit: Number(card.dataset.ask), answer: b.dataset.say } });
      if (!r.ok) toast(r.error, true);
      then(r.ok ? r : null);
    }));
  }
  const workingNote = (n) => (n ? '<p class="muted small" role="status">Roost is looking through ' + n + (n === 1 ? " recording" : " recordings") + ". This takes about " + (n < 15 ? "a minute" : Math.ceil(n / 12) + " minutes") + ".</p>" : "");
  async function renderKnown(body, quiet) {
    if (!quiet) body.innerHTML = skeletonGrid(4);
    const r = await api("/api/known");
    if (!showing("birds", "known")) return;
    if (!r.ok) return loadFailed(body, r);
    const d = r.data;
    body.innerHTML = d.birds.length ? workingNote(d.working) + (d.questions.length ? '<div class="asks">' + d.questions.slice(0, 4).map(askHtml).join("") + "</div>" : "") +
        '<div class="visitor-grid">' + d.birds.map((b) => '<button class="media-card" data-bird="' + b.id + '" type="button"><div class="mc-img">' + (b.picture ? imgHtml(small(b.picture)) : icon("birds")) + (b.questions ? '<span class="pill accent">' + b.questions + (b.questions === 1 ? " question" : " questions") + "</span>" : "") + "</div>" +
          '<div class="mc-body"><strong>' + esc(b.name) + "</strong><span>" + esc(b.species) + " · " + b.visits + (b.visits === 1 ? " visit" : " visits") + (b.last ? " · " + esc(ago(b.last)) : "") + "</span></div></button>").join("") + "</div>"
      : '<div class="card"><div class="empty">' + icon("birds") + "<strong>Do you know one of your birds?</strong><span>Open a visit of a bird with something special about it, like a white feather, and press <b>I know this bird</b>. Roost then looks for it and asks you when it may be back.</span></div></div>";
    $$("[data-bird]", body).forEach((b) => b.addEventListener("click", () => openKnown(b.dataset.bird)));
    wireAsks(body, () => { if (showing("birds", "known")) renderKnown(body, true); });
    if (d.working) setTimeout(() => { if (showing("birds", "known") && !$("[data-overlay]")) renderKnown(body, true); }, 8000);
  }
  async function openKnown(id, now) {
    const r = now || await api("/api/known/bird?id=" + id);
    if (!r.ok) { toast(r.error, true); return; }
    const b = r.data, stat = (k, v) => '<div class="stat"><div class="k">' + k + '</div><div class="v sm">' + esc(v) + "</div></div>", peak = b.hours.indexOf(Math.max(...b.hours));
    const mark = { good: ["check", "Its mark is easy to tell", "Hardly any other visit has a spot like it."],
      weak: ["info", "Its mark is hard to tell", b.others + "% of the other visits have a spot like it, so expect some wrong questions. Marking it on another picture helps."],
      usual: ["info", "Other birds look the same at that spot", b.others + "% of the other visits have a spot like it, so Roost does not ask about this bird. Open one of its visits and tap something only this bird has."],
      waiting: ["info", b.working ? "Roost is getting to know it" : "Roost needs more visits", b.working ? "It is looking through " + b.working + " recordings. Come back in a few minutes." : "It takes " + b.need + " recorded visits of this kind of bird to know what is special about one. There are " + b.of + "."] }[b.mark_is];
    const reload = (s) => { if (showing("birds", "known")) renderKnown($("#birds-body"), true); openKnown(b.id, s); };
    openSheet({ title: b.name,
      body: (b.picture ? '<img class="life-photo" src="' + esc(b.picture) + '" alt="' + esc(b.name) + '">' : "") + '<p class="muted">' + esc(b.species) + (b.mark ? ", " + esc(b.mark) : "") + "</p>" +
        '<div class="today-strip">' + stat("Visits", b.visits) + stat("Days seen", b.days) + (b.first ? stat("First seen", fmtTime(b.first)) + stat("Last seen", fmtTime(b.last)) : "") + (b.visits > 2 ? stat("Busiest hour", new Date(2000, 0, 1, peak).toLocaleTimeString(undefined, { hour: "numeric" })) : "") + "</div>" +
        '<div class="banner info">' + icon(mark[0]) + "<div><strong>" + esc(mark[1]) + "</strong><div>" + esc(mark[2]) + (b.right + b.wrong ? " Roost asked about it " + (b.right + b.wrong) + (b.right + b.wrong === 1 ? " time" : " times") + " and was right " + b.right + (b.right === 1 ? " time." : " times.") : "") + "</div></div></div>" +
        (b.asking.length ? '<div class="asks">' + b.asking.slice(0, 2).map(askHtml).join("") + "</div>" : "") +
        (b.company.length ? "<h4>Seen together with</h4><p>" + b.company.map((c) => esc(c[0]) + " (" + c[1] + ")").join(", ") + "</p>" : "") +
        (b.marks.length ? '<h4>Its mark</h4><div class="spots">' + b.marks.map((m) => spotHtml(m.picture, m.x, m.y, "Its mark")).join("") + "</div>" : "") +
        "<h4>Its visits</h4>" + '<div class="spots">' + b.all.map((v) => '<div class="kb-visit">' + (v.picture ? imgHtml(small(v.picture)) : icon("birds")) + "<span>" + esc(fmtTime(v.ts)) + "</span>" + (mayName() && b.visits > 1 ? '<button class="linkish small" data-not="' + v.id + '" type="button">Not this bird</button>' : "") + "</div>").join("") + "</div>" +
        (mayName() ? '<h4>Change it</h4><div class="stack"><label class="field">Name<input id="kb-rename" maxlength="40" value="' + esc(b.name) + '"></label><label class="field">What to look for<input id="kb-remark" maxlength="120" value="' + esc(b.mark) + '"></label>' +
          '<div class="row"><button class="btn" id="kb-change" type="button">Save</button><button class="btn danger" id="kb-forget" type="button">Forget this bird</button></div></div>' : ""),
      onMount: (el) => {
        wireAsks(el, (s) => reload(s));
        $$("[data-not]", el).forEach((x) => x.addEventListener("click", async () => {
          const s = await api("/api/known/answer", { method: "POST", json: { id: b.id, visit: Number(x.dataset.not), answer: "no" } });
          if (!s.ok) toast(s.error, true); else reload(s);
        }));
        if (!$("#kb-change", el)) return;
        $("#kb-change", el).addEventListener("click", async () => {
          const s = await api("/api/known/change", { method: "POST", json: { id: b.id, name: $("#kb-rename", el).value, mark: $("#kb-remark", el).value } });
          if (!s.ok) toast(s.error, true); else { toast("Saved"); reload(s); }
        });
        $("#kb-forget", el).addEventListener("click", async () => {
          if (!await confirmDialog({ title: "Forget " + b.name + "?", message: "Its visits stay. What you marked and answered about it is deleted.", confirm: "Forget", danger: true })) return;
          const s = await api("/api/known/forget", { method: "POST", json: { id: b.id } });
          if (!s.ok) toast(s.error, true); else { toast("Forgotten"); if (showing("birds", "known")) renderKnown($("#birds-body"), true); }
        });
      } });
  }

  /* Squirrels and other animals. See animals.py. */
  async function drawAnimals(admin, now) {
    const r = now || await api("/api/animals"), box = $("#g-animals");
    if (!box || !r.ok) { if (box) box.remove(); return; }
    const d = r.data, taught = Object.entries(d.taught), n = taught.reduce((a, x) => a + x[1], 0), lately = Object.entries(d.lately);
    box.innerHTML = '<div class="card-title"><h3>Squirrel alarm</h3><span class="pill' + (n ? " accent" : "") + '">' + (n ? "Learning from " + n + (n === 1 ? " visit" : " visits") : "Not taught yet") + "</span></div>" +
      '<p class="muted small">' + (n ? "Roost knows " + taught.map((x) => esc(x[0]) + " (" + x[1] + ")").join(", ") + " and says so by itself. Correct it when it is wrong, and it gets better." : "The bird classifier has never seen a squirrel. Label one or more visits <strong>Squirrel</strong> under Review, and from then on Roost recognizes the next ones by likeness. " + d.animals.slice(1, 5).join(", ") + " and others work the same way.") +
        (lately.length ? " Last 24 hours: " + lately.map((x) => esc(x[0]) + " " + x[1]).join(", ") + "." : "") + "</p>" +
      (admin ? line("Recognize animals", switchHtml("an-learn", d.learn)) +
        line("Switch on the camera's light", switchHtml("an-light", d.light), "For about 12 seconds, when one comes") + line("Sound the camera's alarm", switchHtml("an-siren", d.siren), "It is loud, for birds and neighbors too") +
        '<div class="chips" role="group" aria-label="Which animals set it off">' + d.animals.map((a) => '<button class="chip' + (d.which.includes(a) ? " on" : "") + '" data-animal="' + a + '" aria-pressed="' + d.which.includes(a) + '" type="button">' + a + "</button>").join("") + "</div>" +
        line("At most once every", selectHtml("an-pause", String(d.pause), [["2", "2 minutes"], ["10", "10 minutes"], ["30", "30 minutes"], ["60", "hour"]])) + '<p class="muted small">Roost has to see the recording first, so this comes some 20 seconds after the animal. It uses a little of the battery.</p>' : "");
    if (!admin) return;
    const save = async (json) => { const s = await api("/api/animals", { method: "POST", json }); if (!s.ok) toast(s.error, true); drawAnimals(admin, s.ok ? s : null); };
    ["learn", "light", "siren"].forEach((k) => $("#an-" + k).addEventListener("change", (e) => save({ [k]: e.target.checked })));
    $("#an-pause").addEventListener("change", (e) => save({ pause: Number(e.target.value) }));
    $$("[data-animal]", box).forEach((b) => b.addEventListener("click", () => save({ which: d.which.includes(b.dataset.animal) ? d.which.filter((x) => x !== b.dataset.animal) : d.which.concat(b.dataset.animal) })));
  }

  /* How full one feeder is, by the birds it has fed. See garden.py. */
  function feederHtml(f, d) {
    const admin = !S.auth.enabled || S.auth.role === "admin", low = f.left != null && f.left <= d.low;
    const text = !f.seed && !f.since ? "Note a refill, and Roost keeps count of the birds."
      : f.empty ? "Empty since the note below."
      : f.left == null ? f.birds + (f.birds === 1 ? " bird" : " birds") + " since the refill " + ago(f.since) + ". After the next refill Roost knows how long one lasts."
      : f.birds + " of about " + f.lasts + " birds since the refill " + ago(f.since) + (f.days != null ? ". At this pace it lasts " + (f.days < 1 ? "less than a day" : "about " + Math.round(f.days) + (Math.round(f.days) === 1 ? " more day" : " more days")) : "") + ".";
    return '<div class="feeder"><div class="row"><div class="grow"><strong>' + esc(f.seed || (f.since ? "Seed not noted" : "No seed noted")) + '</strong><small class="muted">' + esc(f.name) + "</small></div>" + (f.left != null ? '<strong class="feeder-left' + (low ? " low" : "") + '">' + (f.empty ? "Empty" : f.left + "%") + "</strong>" : "") + "</div>" +
      (f.left != null ? '<div class="bar-track' + (low ? " low" : "") + '" role="img" aria-label="' + f.left + '% left"><i style="width:' + f.left + '%"></i></div>' : "") +
      '<p class="muted small">' + esc(text) + (f.lasts ? " " + (f.from === "you" ? "You set how long a fill lasts." : "Averaged over " + f.from + (f.from === 1 ? " fill." : " fills.")) : "") + "</p>" +
      '<div class="row"><button class="btn sm primary" data-refill="' + esc(f.camera) + '" type="button">Refilled</button>' + (f.since && !f.empty ? '<button class="btn sm" data-ran-empty="' + esc(f.camera) + '" type="button">It ran empty</button>' : "") + (admin ? '<button class="linkish small" data-lasts="' + esc(f.camera) + '" type="button">Set how long a fill lasts</button>' : "") + "</div></div>";
  }

  /* Garden: what is in the feeder, and the weather. See garden.py. */
  async function renderGarden(body, now) {
    if (!now) body.innerHTML = skeletonCard(6);
    const r = now || await api("/api/garden");
    if (!showing("birds", "garden")) return;
    if (!r.ok) return loadFailed(body, r);
    const d = r.data, admin = !S.auth.enabled || S.auth.role === "admin", w = d.weather, deg = d.fahrenheit ? "°F" : "°C";
    const temp = (c) => Math.round(d.fahrenheit ? c * 9 / 5 + 32 : c) + deg, bars = (rows, label) => { const top = Math.max(...rows.map((x) => x.per_hour), 0.01); return rows.map((x) => '<div class="bar-row"><span class="name">' + esc(label(x)) + '</span><div class="bar-track"><i style="width:' + Math.round((x.per_hour / top) * 100) + '%"></i></div><span class="num" title="' + x.hours + ' hours">' + x.per_hour + "</span></div>").join(""); };
    body.innerHTML = '<div class="garden">' + (d.maybe_empty ? '<div class="banner">' + icon("info") + "<div><strong>Is the feeder empty?</strong> There are far fewer birds than usual since yesterday.</div></div>" : "") +
      '<section class="card pad"><div class="card-title"><h3>Seed</h3></div><div class="feeders">' + d.feeders.map((f) => feederHtml(f, d)).join("") + "</div>" +
        (admin ? line("Tell me when a feeder is down to", selectHtml("g-low", String(d.low), d.low_choices.map((n) => [String(n), n + "%"])), "In the app and to the webhooks that want to hear about the feeder") : "") + "</section>" +
      '<div class="two-col section-gap"><section class="card pad"><div class="card-title"><h3>Feeder log</h3></div>' +
        '<form id="g-log" class="stack"><div class="form-grid"><label class="field">What<select id="g-what">' + Object.entries(d.kinds).map(([k, v]) => '<option value="' + k + '">' + v + "</option>").join("") + '</select></label>' +
        '<label class="field" id="g-seed-box">Seed<input id="g-seed" list="g-seeds" placeholder="Black oil sunflower" maxlength="60"><datalist id="g-seeds">' + d.seeds.map((s) => '<option value="' + esc(s) + '"></option>').join("") + '</datalist></label></div>' +
        '<div class="form-grid">' + (d.feeders.length > 1 ? '<label class="field">Camera' + selectHtml("g-camera", d.feeders[0].camera, d.feeders.map((f) => [f.camera, f.name])) + "</label>" : "") + '<label class="field" id="g-left-box">How much was left' + selectHtml("g-left", "0", [["0", "Nothing, it was empty"], ["25", "About a quarter"], ["50", "About half"], ["75", "About three quarters"], ["", "I don\'t know"]]) + "</label></div>" +
        '<label class="field">Note<input id="g-note" placeholder="Optional" maxlength="300"></label><div class="row"><button class="btn primary" type="submit">' + icon("plus") + "Add</button></div></form>" +
        (d.log.length ? '<div class="list g-list">' + d.log.slice(0, 12).map((e) => '<div class="list-row static"><span class="li-label">' + esc(d.kinds[e.what]) + (e.seed ? ": " + esc(e.seed) : "") + "<small>" + esc(fmtTime(e.ts)) + (e.note ? " · " + esc(e.note) : "") + '</small></span><button class="icon-btn" data-unlog="' + e.id + '" type="button" aria-label="Delete this entry">' + icon("x") + "</button></div>").join("") + "</div>" : '<p class="muted small">Note every refill, and Roost shows which seed brings which birds.</p>') + "</section>" +
      '<section class="card pad"><div class="card-title"><h3>Which seed brings the birds</h3></div>' + (d.by_seed.length ? d.by_seed.map((s) => '<div class="g-seed"><div class="row"><strong class="grow">' + esc(s.seed) + "</strong><span>" + s.per_day + ' visits a day</span></div><small class="muted">' + s.days + (s.days === 1 ? " day" : " days") + (s.species.length ? " · " + s.species.map((x) => esc(x.species) + " " + x.count).join(", ") : "") + "</small></div>").join("") : '<p class="muted small">This fills up after the first refill you note.</p>') + "</section></div>" +
      '<section class="card pad section-gap"><div class="card-title"><h3>Weather and birds</h3>' + (d.now ? '<span class="pill accent">' + temp(d.now.temp) + (d.now.snow > 0 ? ", snow" : d.now.rain >= 0.1 ? ", rain" : "") + " now</span>" : "") + "</div>" +
        (d.place ? '<p class="muted small">' + esc(d.place.name) + (d.error ? " · " + esc(d.error) : "") + (admin ? ' · <button class="linkish" id="g-change" type="button">Change</button> · <button class="linkish" id="g-unit" type="button">Show ' + (d.fahrenheit ? "°C" : "°F") + "</button>" : "") + "</p>" +
          (w && w.hours > 5 ? '<div class="two-col"><div><h4>Visits an hour by temperature</h4>' + bars(w.temps, (x) => x.from + " to " + x.to + deg) + "</div><div><h4>Visits an hour by weather</h4>" + bars(w.kinds, (x) => x.kind) + "</div></div>" + '<p class="muted small">From ' + w.hours + " daytime hours. More days make it more telling.</p>" : '<p class="muted small">Roost is collecting. Come back in a day or two.</p>')
        : '<p class="muted small">Choose where your feeder is, and Roost compares visits with temperature, rain, snow and wind. It asks Open-Meteo, a free weather service, which learns the rough position (about a kilometer) and nothing else.</p>' + (admin ? "" : '<p class="muted small">Only the admin can set this up.</p>')) +
        (admin ? '<form id="g-find" class="row"' + (d.place ? " hidden" : "") + '><input class="input grow" id="g-town" placeholder="Your town" aria-label="Your town" maxlength="80"><button class="btn" type="submit">Find</button></form><div id="g-places" class="list"></div>' : "") + '</section><section class="card pad section-gap stack" id="g-animals"></section>' +
      (admin ? '<section class="card pad section-gap stack"><div class="card-title"><h3>Kinds of feed</h3></div><div class="chips" id="g-feeds">' + d.feeds.map((s) => '<span class="chip">' + esc(s) + ' <button data-drop-feed="' + esc(s) + '" type="button" aria-label="Remove ' + esc(s) + '">' + icon("x") + "</button></span>").join("") + '</div><form id="g-new-feed" class="row"><input class="input grow" id="g-feed-name" placeholder="Your own mix" aria-label="Another kind of feed" maxlength="60"><button class="btn" type="submit">Add</button></form></section>' : "") + "</div>";
    drawAnimals(admin);
    const post = async (path, json) => { const s = await api(path, { method: "POST", json }); if (!s.ok) { toast(s.error, true); return false; } await renderGarden(body, s); return true; };
    $("#g-what").addEventListener("change", (e) => { $("#g-seed-box").hidden = $("#g-left-box").hidden = e.target.value !== "refill"; });
    $("#g-log").addEventListener("submit", async (e) => { e.preventDefault(); const what = val("g-what"); if (await post("/api/garden/log", { what, seed: what === "refill" ? val("g-seed") : "", note: val("g-note"), ...($("#g-camera") ? { camera: val("g-camera") } : {}), ...(what === "refill" && val("g-left") !== "" ? { left: Number(val("g-left")) } : {}) })) toast("Noted"); });
    $$("[data-refill]", body).forEach((b) => b.addEventListener("click", () => { const f = d.feeders.find((x) => x.camera === b.dataset.refill); $("#g-what").value = "refill"; $("#g-what").dispatchEvent(new Event("change")); $("#g-seed").value = f.seed || ""; if ($("#g-camera")) $("#g-camera").value = f.camera; $("#g-log").scrollIntoView({ behavior: "smooth", block: "center" }); $("#g-seed").focus(); }));
    $$("[data-ran-empty]", body).forEach((b) => b.addEventListener("click", async () => { if (await post("/api/garden/log", { what: "empty", camera: b.dataset.ranEmpty })) toast("Noted. That tells Roost how long a fill lasts"); }));
    $$("[data-unlog]", body).forEach((b) => b.addEventListener("click", () => post("/api/garden/unlog", { id: Number(b.dataset.unlog) })));
    if (!admin) return;
    $("#g-low").addEventListener("change", (e) => post("/api/garden", { low: Number(e.target.value) }));
    $$("[data-lasts]", body).forEach((b) => b.addEventListener("click", () => {
      const f = d.feeders.find((x) => x.camera === b.dataset.lasts);
      const said = prompt("About how many birds does one fill feed? Leave it empty, and Roost works it out from your refills.", f.from === "you" ? f.lasts : "");
      if (said === null) return;
      if (said.trim() && !(Number(said) >= d.few)) { toast("Enter " + d.few + " or more", true); return; }
      post("/api/garden", { lasts: { [f.camera]: said.trim() ? Math.round(Number(said)) : null } });
    }));
    $("#g-feeds").addEventListener("click", (e) => { const b = e.target.closest("[data-drop-feed]"); if (b) post("/api/garden", { feeds: d.feeds.filter((x) => x !== b.dataset.dropFeed) }); });
    $("#g-new-feed").addEventListener("submit", (e) => { e.preventDefault(); const name = val("g-feed-name").trim(); if (name) post("/api/garden", { feeds: [name].concat(d.feeds) }); });
    if (d.place) {
      $("#g-change").addEventListener("click", () => { $("#g-find").hidden = false; $("#g-town").focus(); });
      $("#g-unit").addEventListener("click", () => post("/api/garden", { fahrenheit: !d.fahrenheit }));
    }
    $("#g-find").addEventListener("submit", async (e) => {
      e.preventDefault();
      const s = await api("/api/garden/places?q=" + encodeURIComponent(val("g-town")));
      if (!s.ok) { toast(s.error, true); return; }
      $("#g-places").innerHTML = s.data.places.length ? s.data.places.map((p, i) => '<button class="list-row" data-place="' + i + '" type="button"><span class="li-ico">' + icon("pin") + '</span><span class="li-label">' + esc(p.name) + "</span></button>").join("") : '<p class="muted small">No town with that name. Try one nearby.</p>';
      $$("[data-place]").forEach((b) => b.addEventListener("click", async () => { if (await post("/api/garden", { place: s.data.places[b.dataset.place] })) toast("Weather is on its way"); }));
    });
  }

  /* Patterns */
  async function renderPatterns(body) {
    if (S.patterns) drawPatterns(body); // show the last result while a fresh one loads
    else body.innerHTML = skeletonCard(6) + '<div class="section-gap">' + skeletonCard(6) + "</div>";
    const r = await api("/api/birds/patterns?days=" + PATTERN_DAYS);
    if (!showing("birds", "patterns")) return;
    if (!r.ok) return loadFailed(body, r);
    S.patterns = r.data;
    drawPatterns(body);
  }

  function drawPatterns(body) {
    const hours = S.patterns.hourly, species = S.patterns.species_stats;
    const trend = S.patterns.daily.slice(-S.trendDays).map((d) => ({ date: d.date, count: d.count, label: shortDate(d.date, S.trendDays) }));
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
    $$("[data-trend]", body).forEach((b) => b.addEventListener("click", () => {
      S.trendDays = Number(b.dataset.trend);
      drawPatterns(body);
      $('[data-trend="' + S.trendDays + '"]', body).focus({ preventScroll: true });
    }));
  }
  function shortDate(d, days) { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(d || "")); const t = m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(d); if (isNaN(t.getTime())) return String(d || ""); return t.toLocaleDateString(undefined, days > 7 ? { month: "numeric", day: "numeric" } : { weekday: "short" }); }
  function hourLabel(h) { h = Number(h); const ap = h >= 12 ? "PM" : "AM"; const hh = h % 12 === 0 ? 12 : h % 12; return hh + " " + ap; }

  /* Dataset & model */
  /* What Roost has learned from confirmed visits. See animals.py. */
  function learnedHtml(b) {
    if (!b || !b.learned) return "";
    const pct = (a, of) => (of ? Math.round((a / of) * 100) + "%" : "—");
    return '<div class="card pad section-gap"><div class="card-title"><h3>Learned from your birds</h3><span class="pill accent">' + b.learned + " confirmed visits</span></div>" +
      (b.asked ? '<div class="today-strip"><div class="stat"><div class="k">Right when it speaks up</div><div class="v sm">' + pct(b.right, b.named) + '</div></div><div class="stat"><div class="k">Speaks up</div><div class="v sm">' + pct(b.named, b.asked) + "</div></div></div>" : "") +
      '<p class="muted small" style="margin-top:12px">When the classifier is not sure, Roost compares the visit with the ones you confirmed, and takes their name if they agree. The numbers come from asking it about each confirmed visit without telling it the answer.</p></div>';
  }

  async function renderDataset(body) {
    body.innerHTML = skeletonCard(5) + '<div class="two-col section-gap">' + skeletonCard(8) + skeletonCard(5) + "</div>";
    const [ds, model, learn] = await Promise.all([api("/api/birds/dataset"), api("/api/birds/model"), api("/api/animals")]);
    if (!showing("birds", "dataset")) return;
    if (!ds.ok || !model.ok) return loadFailed(body, ds.ok ? model : ds);
    const d = ds.data, m = model.data;
    const active = m.active_backend, note = m.status && m.status.note;
    const kpis = [
      ["Total visits", d.total_visits],
      ["Labeled", d.labeled_count],
      ["Verified", d.verified_count],
      ["Marked empty", d.empty_count],
      ["Pending", d.pending_count],
      ["Species", d.species_breakdown.length],
    ];
    body.innerHTML =
      '<div class="card pad"><div class="card-title"><h3>Labeled dataset</h3><div class="row"><button class="btn sm" data-export="csv" type="button">' + icon("download") + 'Export CSV</button><button class="btn sm" data-export="json" type="button">' + icon("download") + "Export JSON</button></div></div>" +
        '<div class="today-strip">' + kpis.map((k) => '<div class="stat"><div class="k">' + k[0] + '</div><div class="v sm">' + esc(k[1]) + "</div></div>").join("") + "</div>" +
      "</div>" + learnedHtml(learn.ok && learn.data.birds) +
      '<div class="two-col section-gap">' +
        '<div class="card pad"><div class="card-title"><h3>Classifier</h3>' + (active ? '<span class="pill ' + (active === "pending" ? "warn" : "ok") + '">' + esc(active === "pending" ? "Pending-review mode" : "Active: " + active) + "</span>" : "") + "</div>" +
          (note ? '<p class="muted small" style="margin-bottom:12px">' + esc(note) + "</p>" : "") +
          '<form id="model-form" class="stack" style="gap:12px">' +
            '<label class="field">Backend<select name="backend">' + m.supports.map((b) => "<option" + (b === m.backend ? " selected" : "") + ">" + esc(b) + "</option>").join("") + "</select></label>" +
            '<label class="field">Model path<input name="model_path" value="' + esc(m.model_path) + '" placeholder="/data/models/birds.onnx"></label>' +
            '<label class="field">Vision endpoint URL<input name="vision_endpoint" value="' + esc(m.endpoint_url) + '" placeholder="http://vision-host:port/v1"></label>' +
            '<p class="muted small">How sure it has to be is set under <button class="linkish" data-go="birds/settings" type="button">Settings</button>.</p>' +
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
      const r = await api("/api/birds/model", { method: "PUT", json: payload });
      const msg = $("#model-msg");
      toast(r.ok ? "Classifier settings saved" : r.error, !r.ok);
      if (msg) msg.textContent = r.ok ? "Saved" : "Not saved";
    });
    bindDropzone();
  }

  /* Settings of the Birds screens. The server says what there is; a value is saved for everybody. */
  async function renderBirdSettings(body) {
    body.innerHTML = skeletonCard(6) + '<div class="section-gap">' + skeletonCard(4) + "</div>";
    const r = await api("/api/birds/settings");
    if (!showing("birds", "settings")) return;
    if (!r.ok) return loadFailed(body, r);
    drawBirdSettings(body, r.data);
  }

  function drawBirdSettings(body, data) {
    const groups = [...new Set(data.settings.map((s) => s.group))], st = data.stats, changed = {};
    const days = data.settings.find((s) => s.key === "empty_clip_days").value;
    const control = (s) => s.kind === "bool" ? switchHtml("bs-" + s.key, s.value)
      : s.kind === "choice" ? selectHtml("bs-" + s.key, s.value, s.choices)
      : '<span class="num-unit"><input class="input" id="bs-' + s.key + '" type="number" min="' + s.min + '" max="' + s.max + '" step="' + (s.kind === "int" ? 1 : "any") + '" value="' + esc(s.value) + '">' + (s.unit ? "<small>" + esc(s.unit) + "</small>" : "") + "</span>";
    const shown = (s) => s.kind === "bool" ? (s.default ? "on" : "off") : s.kind === "choice" ? s.choices.find((c) => c[0] === s.default)[1] : s.default + (s.unit ? " " + s.unit : "");
    body.innerHTML = '<form id="bird-settings" class="stack">' + groups.map((g) => '<div class="card pad stack"><h3>' + esc(g) + "</h3>" +
        data.settings.filter((s) => s.group === g).map((s) => '<div class="bird-setting"><div class="setting-line"><div class="sl-text"><label for="bs-' + s.key + '"><strong>' + esc(s.label) + "</strong></label></div>" + control(s) + "</div>" +
          '<small class="muted">' + esc(s.help) + ' <button class="linkish" data-default="' + s.key + '" type="button"' + (s.value === s.default ? " hidden" : "") + ">Back to " + esc(shown(s)) + "</button></small></div>").join("") +
        (g === "Empty visits" ? '<p class="muted small" id="empty-stats">' + st.filed + " filed as Empty · " + st.clips_deleted + (st.clips_deleted === 1 ? " clip" : " clips") + " deleted so far" + (days ? " · " + st.due_now + " due now" : "") + "</p>" : "") +
      "</div>").join("") +
      '<p class="form-error" id="bs-error" role="alert" hidden></p><div class="row"><button class="btn primary" type="submit" disabled>Save changes</button><span class="muted small" id="bs-msg"></span></div></form>';
    const form = $("#bird-settings"), save = $('[type="submit"]', form);
    const value = (s) => { const el = $("#bs-" + s.key); return s.kind === "bool" ? el.checked : s.kind === "choice" ? el.value : el.value === "" ? NaN : Number(el.value); };
    const look = () => {
      data.settings.forEach((s) => {
        const v = value(s);
        if (v === s.value) delete changed[s.key]; else changed[s.key] = v;
        $('[data-default="' + s.key + '"]', form).hidden = v === s.default;
      });
      save.disabled = !Object.keys(changed).length;
      $("#bs-msg").textContent = "";
    };
    form.addEventListener("input", look);
    $$("[data-default]", form).forEach((b) => b.addEventListener("click", () => {
      const s = data.settings.find((x) => x.key === b.dataset.default), el = $("#bs-" + s.key);
      if (s.kind === "bool") el.checked = s.default; else el.value = s.default;
      look();
    }));
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const wrong = data.settings.find((s) => Number.isNaN(changed[s.key]));
      const error = (text) => { $("#bs-error").textContent = text; $("#bs-error").hidden = !text; };
      if (wrong) { error(wrong.label + ": enter a number"); return; }
      error("");
      save.disabled = true;
      const r = await api("/api/birds/settings", { method: "PUT", json: changed });
      if (!showing("birds", "settings")) return;
      if (!r.ok) { error(r.error); save.disabled = false; return; }
      S.birdSort = "";
      drawBirdSettings(body, r.data);
      $("#bs-msg").textContent = "Saved";
      loadSummary().then(() => { renderNav(); paintBirdsNav(); });
    });
  }

  async function exportDataset(format) {
    const r = await apiBlob("/api/birds/dataset/export?format=" + format);
    if (!r.ok) { toast("Export failed: " + r.error, true); return; }
    downloadBlob(r.blob, "roost-bird-dataset." + format);
    toast("Export downloaded");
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

  let testImageUrl = "";
  async function identifyFile(file) {
    const out = $("#id-result");
    if (!out) return;
    if (!/^image\//.test(file.type || "")) { toast("Please choose an image file", true); return; }
    if (testImageUrl) URL.revokeObjectURL(testImageUrl);
    const url = testImageUrl = URL.createObjectURL(file);
    out.innerHTML = '<div class="id-result"><img src="' + url + '" alt="Test image"><div><span class="skeleton" style="display:block;width:60%;height:18px"></span><p class="muted small" style="margin-top:8px">Identifying…</p></div></div>';
    const r = await api("/api/birds/identify", { method: "POST", body: file, headers: { "Content-Type": file.type || "application/octet-stream" } });
    if (!out.isConnected || url !== testImageUrl) return;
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
  const LIBRARY_VISITS = 500; // the most the visits API returns at once

  async function renderLibrary() {
    if (S.route.sub === "card") return renderCard();
    const view = $("#view");
    view.innerHTML = '<div class="two-col">' + skeletonCard(3) + skeletonCard(3) + '</div><div class="section-gap">' + skeletonGrid(8) + "</div>";
    const [clipsR, visitsR] = await Promise.all([api("/api/clips"), api("/api/birds/visits?limit=" + LIBRARY_VISITS), S.settings ? null : loadSettings(), loadStatus()]);
    if (!showing("library")) return;
    if (!clipsR.ok || !visitsR.ok) return loadFailed(view, clipsR.ok ? visitsR : clipsR);
    const clips = S.library.clips = asArray(clipsR.data, ["clips"]);
    const visits = asArray(visitsR.data, ["visits"]);
    const snaps = S.library.snaps = visits.filter((v) => v.snapshot_url);
    S.library.hidden = new Set(visits.filter((v) => v.empty && v.clip_path).map((v) => v.clip_path.slice(6)));
    const partial = visits.length === LIBRARY_VISITS;
    const disk = clipsR.data.storage || {};
    const media = (disk.snapshots || 0) + (disk.clips || 0);
    const diskPct = disk.total ? Math.round((1 - disk.free / disk.total) * 100) : null;
    const sdMode = setting("sd", "sdCardVideoMode", null);
    view.innerHTML =
      '<div class="two-col"><div class="card pad"><div class="card-title"><h3>SD Card Video</h3><span class="pill accent">' + esc(sdMode === "eventual" ? "Event" : sdMode ? titleCase(sdMode) : "—") + "</span></div>" +
        '<p class="muted small">When motion wakes the camera, it records to its microSD card and Roost collects the recording. While it is awake, Roost records the motion itself. Older ones and everything else on the card are here:</p><button class="btn sm" data-go="library/card" type="button">' + icon("sd") + "Look at the SD card</button> " + '<button class="btn sm" data-action="import" type="button">' + icon("download") + 'Import recordings</button> <button class="btn sm" data-action="lapses" type="button">' + icon("videoSet") + "Timelapse</button></div>" +
        '<div class="card pad"><div class="card-title"><h3>Local Storage</h3><span class="muted small">' + (disk.free != null ? bytes(disk.free) + " free" : "—") + "</span></div>" +
        '<div class="storage-bar' + (diskPct >= 90 ? " full" : "") + '" title="' + (diskPct != null ? "Server disk " + diskPct + "% full" : "") + '"><i style="width:' + (diskPct ?? 0) + '%"></i></div><p class="muted small" style="margin-top:8px">' + clips.length + " clip" + (clips.length === 1 ? "" : "s") + " · " + (partial ? "snapshots from the latest " + LIBRARY_VISITS + " visits" : snaps.length + " snapshot" + (snaps.length === 1 ? "" : "s")) + " using " + bytes(media) + "</p>" + (diskPct >= 90 ? '<p class="small disk-low">The server disk is ' + diskPct + "% full. Roost only deletes the clips of empty visits by itself, as set under Birds > Settings, so free some space soon.</p>" : "") + "</div></div>" +
      '<div class="filterbar section-gap"><div class="seg" id="lib-type"></div><button class="chip" id="lib-empties" type="button"></button>' +
        '<span class="grow"></span><button class="btn sm" id="clip-pick" type="button">' + icon("upload") + 'Upload clip (test)</button><input type="file" id="clip-upload" accept="video/mp4,video/*" hidden></div>' +
      '<div class="timeline" id="lib-list"></div><div class="more-row" id="lib-more"></div>';
    $("#lib-type").addEventListener("click", (e) => {
      const b = e.target.closest("[data-lt]");
      if (b) { S.library.type = b.dataset.lt; drawLibrary(); $('[data-lt="' + S.library.type + '"]').focus({ preventScroll: true }); }
    });
    $("#lib-empties").addEventListener("click", () => { S.library.empties = !S.library.empties; drawLibrary(); });
    drawLibrary();
    $("#clip-pick").addEventListener("click", () => $("#clip-upload").click());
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

  /* Draw the timeline for the chosen type from data already loaded. */
  function drawLibrary() {
    const lib = S.library;
    $("#lib-type").innerHTML = [["all", "All"], ["clips", "Clips"], ["snapshots", "Snapshots"]].map((x) => '<button data-lt="' + x[0] + '" class="' + (lib.type === x[0] ? "on" : "") + '" aria-pressed="' + (lib.type === x[0]) + '" type="button">' + x[1] + "</button>").join("");
    lib.items = [];
    let hidden = 0; // recordings and pictures of empty visits are only shown on request
    const add = (empty, item) => { if (empty) hidden++; if (!empty || lib.empties) lib.items.push(item); };
    if (lib.type !== "snapshots") lib.clips.forEach((c) => add(lib.hidden.has(c.file), { kind: "clip", t: toMs(c.mtime), c }));
    if (lib.type !== "clips") lib.snaps.forEach((v) => add(v.empty, { kind: "snapshot", t: toMs(v.ts || v.time), v }));
    const chip = $("#lib-empties");
    chip.hidden = !hidden;
    chip.classList.toggle("on", lib.empties);
    chip.setAttribute("aria-pressed", String(lib.empties));
    chip.innerHTML = "Show empty <b>" + hidden + "</b>";
    lib.items.sort((a, b) => (b.t || 0) - (a.t || 0));
    lib.shown = 0;
    S.visits = lib.snaps.filter((v) => lib.empties || !v.empty);
    if (clipObserver) clipObserver.disconnect();
    $("#lib-list").innerHTML = lib.items.length ? ""
      : '<div class="card"><div class="empty">' + icon("library") + "<strong>Nothing recorded yet</strong><span>Clips and snapshots uploaded by the camera will show up here.</span></div></div>";
    showMoreLibrary();
  }

  /* Append the next page, continuing the last day's group where the previous page stopped. */
  function showMoreLibrary() {
    const lib = S.library, root = $("#lib-list");
    const page = lib.items.slice(lib.shown, lib.shown + LIBRARY_PAGE);
    lib.shown += page.length;
    const groups = [];
    page.forEach((it) => {
      const day = it.t ? fmtDay(it.t) : "Unknown date";
      const last = groups[groups.length - 1];
      if (last && last.day === day) last.html += libraryItem(it);
      else groups.push({ day, html: libraryItem(it) });
    });
    groups.forEach((g) => {
      const last = root.lastElementChild;
      if (last && last.dataset.day === g.day) $(".clip-grid", last).insertAdjacentHTML("beforeend", g.html);
      else root.insertAdjacentHTML("beforeend", '<div class="tl-day" data-day="' + esc(g.day) + '"><h3>' + esc(g.day) + '</h3><div class="clip-grid">' + g.html + "</div></div>");
    });
    $$('video[preload="none"]', root).forEach((v) => { if (clipObserver) clipObserver.observe(v); else v.preload = "metadata"; });
    const left = lib.items.length - lib.shown;
    $("#lib-more").innerHTML = left > 0 ? '<button class="btn" data-action="library-more" type="button">Show more (' + left + " left)</button>" : "";
  }

  // Clips fetch their first frame only when they come near the screen.
  const clipObserver = "IntersectionObserver" in window ? new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (!e.isIntersecting) return;
      e.target.preload = "metadata";
      clipObserver.unobserve(e.target);
    });
  }, { rootMargin: "200px" }) : null;

  function libraryItem(it) {
    if (it.kind === "clip") {
      const c = it.c;
      return '<div class="clip-card is-clip"><video src="' + esc(c.url) + '" controls preload="none" playsinline></video>' +
        '<div class="cc-body"><span class="pill accent">Clip</span><div class="grow"><strong>' + esc(S.cams.length > 1 ? cameraLabel(c.cam) : it.t ? fmtClock(it.t) : c.file) + "</strong><small>" + esc(it.t ? fmtClock(it.t) : "") + (c.bytes ? " · " + bytes(c.bytes) : "") + "</small></div>" +
        '<a class="icon-btn" href="' + esc(c.url) + '" download aria-label="Download clip">' + icon("download") + "</a></div></div>";
    }
    const v = it.v;
    return '<div class="clip-card" data-snapshot="' + esc(v.id) + '"><button class="cc-open" data-visit="' + esc(v.id) + '" type="button" aria-label="Open ' + esc(visitLabel(v)) + '">' + imgHtml(small(v.snapshot_url)) + "</button>" +
      '<div class="cc-body"><span class="pill">Snapshot</span><div class="grow"><strong>' + esc(visitLabel(v)) + "</strong><small>" + esc(it.t ? fmtClock(it.t) : "") + "</small></div>" + statusPill(v) + "</div></div>";
  }

  /* ---------- what is on the camera's SD card ---------- */
  /* The list is asked for once and kept. Small pictures are fetched one after the other as they come
     into view; a recording only when it is opened. Each of these wakes a sleeping camera. */
  const card = { data: null, shown: 0, queue: [], busy: 0, timer: null };
  const onCard = () => showing("library") && S.route.sub === "card";

  async function renderCard() {
    const view = $("#view");
    view.innerHTML = '<div class="section-gap">' + skeletonGrid(8) + "</div>";
    card.queue = [];
    const [r] = await Promise.all([api("/api/card"), loadStatus()]);
    if (!onCard()) return;
    if (!r.ok) return loadFailed(view, r);
    card.data = r.data;
    view.innerHTML = '<div class="row card-head"><button class="btn sm" data-go="library" type="button">' + icon("chevLeft") + 'Library</button><h2 class="grow">SD card</h2><button class="btn sm soft" data-action="import" type="button">' + icon("download") + "Import</button></div>" + camerasHtml() +
      '<div class="card pad" id="card-state" role="status"></div><div class="timeline section-gap" id="card-list"></div><div class="more-row" id="card-more"></div>';
    drawCard();
    if (!card.data.at && !card.data.reading && cameraState() !== "offline") refreshCard(); else if (card.data.reading) waitForCard();
  }

  /* Bring recordings in from the card in the camera, or from this computer. See importer.py. */
  let importTimer = null, importing = null; // importing: files of this computer on their way, { total, at, stop }
  async function openImport() {
    const [r, c] = await Promise.all([api("/api/import"), api("/api/card")]);
    if (!r.ok) { toast(r.error, true); return; }
    const files = c.ok ? c.data.files.filter((f) => f.kind === "video" && !f.clip) : [], days = (n) => files.filter((f) => !n || (f.time || 0) > Date.now() / 1000 - n * 86400);
    const option = (n, label) => { const l = days(n); return [n, label + " (" + l.length + ", " + bytes(l.reduce((a, f) => a + f.size, 0)) + ")"]; };
    openSheet({ title: "Import recordings",
      body: '<p class="muted small">Roost keeps the time they were made, names the birds, and lines them up so you can label them. What is in the Library already is left out.</p><div id="im-state" role="status"></div>' +
        "<h4>From the card in the camera</h4>" + (files.length
          ? '<label class="field">Which ones' + selectHtml("im-days", "0", [option(1, "Last 24 hours"), option(7, "Last 7 days"), option(30, "Last 30 days"), option(0, "Everything new")]) + '</label><p class="muted small">They come over Wi-Fi, which keeps the camera awake and uses its battery. For a lot of them, put the card in your computer instead.</p><button class="btn primary" id="im-card" type="button">' + icon("sd") + "Import from the camera</button>"
          : '<p class="muted small">' + (c.ok && c.data.at ? "Everything on the card is in the Library already." : "Roost has not read the card yet. Look at the SD card first.") + "</p>") +
        '<h4>From this computer</h4><p class="muted small">Put the SD card in your computer and choose its DCIM folder, or pick single files.</p><div class="row"><button class="btn primary" id="im-folder" type="button">' + icon("upload") + 'Choose folder</button><button class="btn" id="im-files" type="button">Choose files</button></div>' +
        '<input type="file" id="im-folder-in" webkitdirectory multiple hidden><input type="file" id="im-files-in" accept="video/mp4,image/jpeg,.mp4,.jpg" multiple hidden>' +
        line("Let me check every label", switchHtml("im-check", r.data.check), "Off: birds Roost is sure about are confirmed by themselves"),
      onClose: () => { clearTimeout(importTimer); },
      onMount: (el) => {
        drawImport(r.data);
        followImport();
        const card_ = $("#im-card", el);
        if (card_) card_.addEventListener("click", async () => {
          const n = Number(val("im-days"));
          const s = await api("/api/import/card", { method: "POST", json: { ...(n ? { days: n } : {}), check: chk("im-check") } });
          if (!s.ok) { toast(s.error, true); return; }
          drawImport(s.data); followImport();
        });
        for (const what of ["folder", "files"]) {
          $("#im-" + what, el).addEventListener("click", () => $("#im-" + what + "-in", el).click());
          $("#im-" + what + "-in", el).addEventListener("change", (e) => uploadAll(Array.from(e.target.files), chk("im-check")));
        }
      } });
  }
  async function uploadAll(files, check) {
    files = files.filter((f) => /\.(mp4|jpe?g)$/i.test(f.name) && !/\.thumbnail\.jpg$/i.test(f.name)).sort((a, b) => a.lastModified - b.lastModified);
    if (!files.length) { toast("There are no recordings in there", true); return; }
    if (importing) { toast("An import is running already", true); return; }
    const run = importing = { total: files.length, at: 0, stop: false };
    for (const f of files) {
      if (run.stop) break;
      drawImport();
      const r = await api("/api/import/file?name=" + encodeURIComponent(f.webkitRelativePath || f.name) + "&modified=" + f.lastModified + (check ? "" : "&check=0"), { method: "POST", body: f });
      if (!r.ok && (r.status === 0 || r.status === 401 || r.status === 403)) { toast("The import stopped: " + r.error, true); break; }
      if (!r.ok) toast(f.name + ": " + r.error, true);
      run.at++;
    }
    importing = null;
    const r = await api("/api/import");
    if (r.ok) { drawImport(r.data); if (r.data.done) toast(r.data.done + (r.data.done === 1 ? " recording" : " recordings") + " imported"); }
  }
  let importState = null;
  function drawImport(d) {
    d = importState = d || importState;
    const box = $("#im-state");
    if (!box || !d) return;
    const total = importing ? importing.total : d.done + d.known + d.failed.length + d.left, at = importing ? importing.at : total - d.left, busy = importing || d.running;
    if (!busy && !d.started) { box.innerHTML = ""; return; }
    setHtml(box, '<div class="banner info import-state"><div class="grow"><strong>' + (busy ? "Importing " + Math.min(at + 1, total) + " of " + total : "Import finished") + "</strong>" +
      (busy ? '<div class="bar-track"><i style="width:' + Math.round((at / Math.max(1, total)) * 100) + '%"></i></div>' : "") +
      '<div class="small">' + [d.done + " imported", d.known ? d.known + " there already" : "", d.failed.length ? d.failed.length + " did not work (" + esc(d.failed[d.failed.length - 1].why) + ")" : "", !importing && d.left ? bytes(d.left_bytes) + " to go" : ""].filter(Boolean).join(" · ") + "</div>" +
      (d.note && d.note !== "stopped" ? '<div class="small">' + esc(d.note) + "</div>" : "") + "</div>" +
      (busy ? '<button class="btn sm" data-action="import-stop" type="button">Stop</button>' : d.to_label ? '<button class="btn sm primary" data-action="import-label" type="button">Label ' + d.to_label + "</button>" : "") + "</div>");
  }
  function followImport() {
    clearTimeout(importTimer);
    importTimer = setTimeout(async () => {
      if (!$("#im-state")) return;
      const r = await api("/api/import");
      if (r.ok) drawImport(r.data);
      followImport();
    }, 3000);
  }

  function drawCardState() {
    const d = card.data, gb = (mb) => (mb / 1024).toFixed(1) + " GB", n = d.files.length;
    setHtml($("#card-state"), '<div class="row"><div class="grow"><strong>' + (d.reading ? (asleepNow() ? "Waking the camera…" : "Reading the card…") : d.at ? n + (n === 1 ? " file" : " files") : "Not read yet") + "</strong>" +
      '<div class="muted small">' + (d.error ? esc(d.error[0].toUpperCase() + d.error.slice(1)) + ". " : "") + (d.at ? "Read " + ago(d.at) + ". " : "") + (d.total ? gb(d.used) + " of " + gb(d.total) + " used" : "") + "</div></div>" +
      '<button class="btn sm" data-action="card-refresh" type="button"' + (d.reading ? " disabled" : "") + ">" + icon("refresh") + "Read again</button></div>");
  }

  function drawCard(more) {
    drawCardState();
    const d = card.data, root = $("#card-list");
    if (!more) { root.innerHTML = ""; card.shown = 0; }
    const page = d.files.slice(card.shown, card.shown + LIBRARY_PAGE);
    page.forEach((f, i) => {
      const day = f.time ? fmtDay(f.time) : "Unknown date", at = card.shown + i;
      let group = root.lastElementChild;
      if (!group || group.dataset.day !== day) {
        root.insertAdjacentHTML("beforeend", '<div class="tl-day" data-day="' + esc(day) + '"><h3>' + esc(day) + '</h3><div class="clip-grid"></div></div>');
        group = root.lastElementChild;
      }
      const small = f.kind === "picture" ? f.path : f.thumb;
      $(".clip-grid", group).insertAdjacentHTML("beforeend",
        '<button class="clip-card sd-file" data-card="' + at + '" type="button"' + (small ? ' data-small="' + esc(small) + '"' : "") + '><span class="sd-pic">' + icon(f.kind === "picture" ? "image" : "play") + "</span>" +
        '<span class="cc-body"><span class="grow"><strong>' + esc(f.time ? fmtClock(f.time) : f.path.split("/").pop()) + "</strong><small>" + bytes(f.size) + "</small></span>" + (f.clip ? '<span class="pill ok">In Library</span>' : "") + "</span></button>");
    });
    card.shown += page.length;
    if (cardObserver) $$("[data-small]", root).forEach((b) => { if (!b.dataset.seen) cardObserver.observe(b); });
    const left = d.files.length - card.shown;
    $("#card-more").innerHTML = left > 0 ? '<button class="btn" data-action="card-more" type="button">Show more (' + left + " left)</button>" : "";
    if (!d.files.length && d.at && !d.reading) root.innerHTML = '<div class="card"><div class="empty">' + icon("sd") + "<strong>No recordings on the card</strong><span>The camera adds one each time it notices motion.</span></div></div>";
  }

  async function refreshCard() {
    const r = await api("/api/card/refresh", { method: "POST", json: {} });
    if (!r.ok) { toast(r.error, true); return; }
    card.data.reading = true;
    drawCardState();
    waitForCard();
  }
  function waitForCard() {
    clearTimeout(card.timer);
    card.timer = setTimeout(async () => {
      const r = await api("/api/card");
      if (!onCard()) return;
      if (r.ok) {
        const was = card.data;
        card.data = r.data;
        if (r.data.reading) drawCardState(); else if (r.data.at !== was.at || r.data.error) { drawCard(); return; }
      }
      waitForCard();
    }, 2000);
  }

  const cardObserver = "IntersectionObserver" in window ? new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (!e.isIntersecting) return;
      cardObserver.unobserve(e.target);
      e.target.dataset.seen = "1";
      card.queue.push(e.target);
    });
    smallPictures();
  }, { rootMargin: "100px" }) : null;
  const cardFile = (path) => camUrl("/api/card/file?path=" + encodeURIComponent(path));

  /* Ask until the file has arrived. Returns whether it has. */
  async function fetchCardFile(path, small, still, progress) {
    for (let tries = 0; tries < 300; tries++) {
      const r = await api("/api/card/fetch", { method: "POST", json: { path, small } });
      if (!still()) return false;
      if (!r.ok) { if (!small) toast(r.error, true); return false; }
      if (r.data.ready) return true;
      if (progress) progress(r.data);
      await new Promise((ok) => setTimeout(ok, 1000));
      if (!still()) return false;
    }
    return false;
  }
  function smallPictures() { while (card.busy < 5 && card.queue.length) somePictures(); }
  async function somePictures() { // a few side by side, so the camera always has the next question
    card.busy++;
    while (card.queue.length && onCard()) {
      const b = card.queue.shift();
      if (!b.isConnected) continue;
      const here = card.data.files[Number(b.dataset.card)];
      if (!here || (!here.thumb_here && cameraState() === "offline")) continue;
      if (await fetchCardFile(b.dataset.small, true, () => onCard() && b.isConnected)) $(".sd-pic", b).innerHTML = '<img src="' + esc(cardFile(b.dataset.small)) + '" alt="" loading="lazy" decoding="async">';
    }
    card.busy--;
  }

  function openCardFile(at) {
    const f = card.data.files[Number(at)];
    if (!f) return;
    const name = f.path.split("/").pop();
    openSheet({
      title: f.time ? fmtTime(f.time) : name,
      body: '<div class="sd-view" id="sd-view"><div class="spinner" aria-hidden="true"></div><p role="status" id="sd-note">Asking the camera for it…</p></div>' +
        '<p class="muted small">' + esc(f.path) + " · " + bytes(f.size) + "</p>" +
        '<div class="row" id="sd-tools" hidden><a class="btn" id="sd-get" download="' + esc(name) + '">' + icon("download") + "Download</a>" +
        (f.clip ? '<span class="pill ok">In Library</span>' : '<button class="btn primary" id="sd-save" type="button">Add to Library</button>') + "</div>",
      onMount: async (el) => {
        const ok = await fetchCardFile(f.path, false, () => el.isConnected, (d) => {
          $("#sd-note", el).textContent = d.got ? "Getting it from the camera: " + Math.floor(100 * d.got / d.size) + "%" : asleepNow() ? "Waking the camera…" : "Asking the camera for it…";
        });
        if (!el.isConnected) return;
        if (!ok) { $("#sd-view", el).innerHTML = "<p>The camera did not send this file. Read the card again and try once more.</p>"; return; }
        const url = esc(cardFile(f.path));
        $("#sd-view", el).innerHTML = f.kind === "picture" ? '<img src="' + url + '" alt="Picture from the SD card">' : '<video src="' + url + '" controls autoplay playsinline></video>';
        $("#sd-get", el).href = cardFile(f.path);
        $("#sd-tools", el).hidden = false;
        const save = $("#sd-save", el);
        if (save) save.addEventListener("click", async () => {
          save.disabled = true;
          const r = await api("/api/card/save", { method: "POST", json: { path: f.path } });
          toast(r.ok ? "Added to the Library" : r.error, !r.ok);
          if (r.ok) { f.clip = r.data.file; save.textContent = "In Library"; } else save.disabled = false;
        });
      },
    });
  }

  /* ------------------------------------------------------------------ */
  /* USER                                                                */
  /* ------------------------------------------------------------------ */
  /* ---------- firmware: stored files, builder and remote updates ---------- */
  const JOB_TEXT = { pending: "Waiting for the camera", requested: "Waiting for the camera", downloading: "Downloading", rebooting: "Installing", succeeded: "Installed", failed: "Failed", cancelled: "Cancelled" };
  const jobKind = (s) => (s === "succeeded" ? "ok" : s === "failed" ? "danger" : s === "cancelled" ? "" : "warn");
  let fwTimer = null, fwPicked = null, fwMode = "remote";

  function fmtBytes(n) {
    n = Number(n) || 0;
    return n < 1048576 ? Math.round(n / 1024) + " KB" : (n / 1048576).toFixed(1) + " MB";
  }

  const fwTitle = (fw) => fw.build ? "Roost " + fw.version : fw.version;

  function fwCameraHtml(cam, builds) {
    const job = cam.current_job, last = cam.history[0], file = builds.find((f) => f.build && f.build === cam.system);
    const pct = job && job.total ? Math.min(100, Math.round(job.progress * 100 / job.total)) : 0;
    const runs = !cam.last_seen ? "Unknown until the camera connects" : file ? fwTitle(file) + " (" + cam.system + ")" : cam.system === "stock" ? "Stock VicoHome firmware" : cam.system || "Unknown";
    return '<div class="card-title"><h3>' + esc(cam.id) + '</h3><span class="pill ' + (cam.online ? "ok" : "warn") + '">' + (cam.online ? "Connected" : "Not connected") + "</span></div>" +
      '<div class="kv"><span class="muted small">Runs</span><strong>' + esc(runs) + "</strong></div>" +
      (cam.last_seen ? '<div class="kv"><span class="muted small">Last seen</span><strong>' + ago(cam.last_seen) + "</strong></div>" : "") +
      (job
        ? '<div class="kv"><span class="muted small">Update</span><strong>' + esc(job.filename || "") + ' <span class="pill warn">' + JOB_TEXT[job.status] + (job.status === "downloading" ? " " + pct + "%" : "") + "</span></strong></div>" +
          '<div class="ota-progress" role="progressbar" aria-label="Download" aria-valuemin="0" aria-valuemax="100" aria-valuenow="' + pct + '"><i style="width:' + pct + '%"></i></div>' +
          (job.status === "rebooting" ? '<p class="muted small">The camera restarts by itself. Do not switch it off.</p>' : '<button class="btn" data-fw-cancel type="button">Cancel update</button>')
        : last ? '<div class="kv"><span class="muted small">Last update</span><strong>' + esc(last.filename || "") + ' <span class="pill ' + jobKind(last.status) + '">' + JOB_TEXT[last.status] + "</span></strong></div>" + (last.error ? '<p class="muted small">' + esc(last.error) + "</p>" : "") : "") +
      (!cam.last_seen ? '<p class="muted small">Connect the camera first: <button class="btn sm" data-fw-link type="button">Camera Connection</button></p>'
        : cam.online && cam.card === false ? '<p class="muted small">Put the SD card back in the camera to update its firmware.</p>' : "");
  }

  async function renderFirmware() {
    clearTimeout(fwTimer);
    const view = $("#view"), admin = !S.auth.enabled || S.auth.role === "admin";
    const r = await api("/api/ota/firmware");
    if (!showing("firmware")) return;
    if (!r.ok) {
      view.innerHTML = '<div class="card"><div class="empty">' + icon("info") + "<strong>Could not load firmware</strong><span>" + esc(r.error) + "</span></div></div>";
      return;
    }
    const builds = r.data.firmware, cam = r.data.cameras[0], busy = !!cam.current_job;
    const remote = await api("/api/remote"), away = remote.ok ? remote.data : {};
    if (!showing("firmware")) return;
    const home = cam.home || (/^\d+(\.\d+){3}(:\d+)?$/.test(location.host) ? location.host : "");
    const rows = builds.map((fw) => {
      const runs = fw.build && fw.build === cam.system;
      return '<tr><td data-label="Firmware"><strong>' + esc(fwTitle(fw)) + "</strong>" + (runs ? ' <span class="pill ok">Installed</span>' : "") + (fw.old_key ? ' <span class="pill danger">Old key</span>' : "") +
        '<div class="muted small">' + esc(fw.target ? (fw.mode === "local" ? "Home network only, " : "") + fw.target.replace(/^https?:\/\//, "") : fw.filename) + (fw.scrubbed ? " · addresses removed" : "") + "</div>" + (fw.notes ? '<div class="muted small">' + esc(fw.notes) + "</div>" : "") +
        '</td><td data-label="Added">' + ago(fw.uploaded_at) + '</td><td class="num" data-label="Size">' + fmtBytes(fw.size) + "</td><td>" +
        (admin ? '<button class="btn soft" data-fw-install="' + esc(fw.id) + '" type="button"' + (cam.online && !busy && !runs && !fw.old_key ? "" : " disabled") + '>Install</button> <a class="btn" href="/api/ota/firmware/' + esc(fw.id) + '/file" download>Download</a> <button class="btn" data-fw-del="' + esc(fw.id) + '" type="button">Delete</button>' : "") + "</td></tr>";
    }).join("");
    const bases = builds.filter((f) => !f.build).map((f) => '<option value="' + esc(f.id) + '">' + esc(f.filename) + "</option>").join("");

    view.innerHTML =
      '<div class="card pad ota-cam" id="fw-cam" role="status">' + fwCameraHtml(cam, builds) + "</div>" +
      '<div class="card pad ota-cam"><div class="card-title"><h3>Stored firmware</h3>' + (admin ? '<button class="btn" id="fw-add" type="button">' + icon("upload") + "Add a .fw file</button>" : "") + "</div>" +
        (rows ? '<div class="table-wrap"><table class="data fw-table"><thead><tr><th>Firmware</th><th>Added</th><th>Size</th><th></th></tr></thead><tbody>' + rows + "</tbody></table></div>" : '<p class="muted small">Nothing here yet. ' + (admin ? "Add your stock .fw file, so you can always go back to it." : "") + "</p>") +
        '<input type="file" id="fw-file" accept=".fw" hidden><p class="form-error" id="fw-error" role="alert" hidden></p></div>' +
      (admin ? '<form class="card pad stack" id="fw-build-form" style="gap:14px"><div class="card-title"><h3>Build Roost firmware</h3></div>' +
        '<p class="muted small">Made from your own stock file. The camera then starts Roost by itself at every boot and blocks the rest of the internet.</p>' +
        '<div class="seg" id="fw-mode"><button data-mode="remote" type="button">From anywhere</button><button data-mode="local" type="button">Home network only</button></div>' +
        '<label class="field" id="fw-url-field">Roost from anywhere<input name="url" value="' + esc(cam.url || away.url || "") + '" placeholder="https://roost.example.com" inputmode="url" autocapitalize="none" autocomplete="off" spellcheck="false"></label>' +
        '<label class="field">Roost at home<input name="home" value="' + esc(home) + '" placeholder="192.168.1.20:8787" autocapitalize="none" autocomplete="off" spellcheck="false"></label>' +
        '<label class="field">Stock firmware<select name="base">' + bases + '<option value="">Choose a file…</option></select></label>' +
        '<div class="row" id="fw-stock-row"><button class="btn" id="fw-stock" type="button">Choose stock .fw</button><span class="muted small" id="fw-stock-name"></span></div><input type="file" id="fw-stock-file" accept=".fw" hidden>' +
        '<label class="check"><input name="scrub" type="checkbox"> Also remove VicoHome\'s addresses from the camera program</label>' +
        '<p class="muted small">Extra protection on top of the internet block. It changes the camera\'s main program, so install a normal build first and see that it works.</p>' +
        '<p class="form-error" id="fw-build-error" role="alert" hidden></p>' +
        '<div class="row"><button class="btn primary" type="submit">Build</button><span class="muted small" id="fw-build-status" role="status"></span></div>' +
        '<p class="muted small">The result holds this camera\'s private key. Do not share it. If Roost was set up on the camera from an SD card, the settings on that card are used first.</p></form>' : "");
    bindFirmware(builds, cam, away);
    fwPoll(builds, cam);
  }

  /* Keeps the camera card current; a finished update or a camera that comes back redraws the page. */
  function fwPoll(builds, cam) {
    const state = (c) => [c.online, c.system, !!c.current_job, c.history.length].join();
    fwTimer = setTimeout(async () => {
      const now = await api("/api/cameras/" + encodeURIComponent(cam.id) + "/ota/status");
      if (!showing("firmware")) return;
      if (now.ok) {
        setHtml($("#fw-cam"), fwCameraHtml(now.data, builds));
        const typing = $("#fw-build-form") && ($("#fw-build-form").contains(document.activeElement) || fwPicked || $("#fw-build-form").dataset.busy);
        if (state(now.data) !== state(cam) && !typing) return renderFirmware();
      }
      fwPoll(builds, cam);
    }, cam.current_job ? 2000 : 5000);
  }

  function bindFirmware(builds, cam, away) {
    const fail = (sel, msg) => { const el = $(sel); el.textContent = msg || ""; el.hidden = !msg; };
    const camApi = "/api/cameras/" + encodeURIComponent(cam.id) + "/ota/";
    $("#fw-cam").addEventListener("click", async (e) => {
      if (e.target.closest("[data-fw-link]")) return openCameraLink();
      if (!e.target.closest("[data-fw-cancel]")) return;
      const r = await api(camApi + "cancel", { method: "POST" });
      if (!r.ok) toast(r.error, true);
      renderFirmware();
    });
    $$("[data-fw-del]").forEach((b) => b.addEventListener("click", async () => {
      if (!(await confirmDialog({ title: "Delete this firmware?", message: "The stored file is removed from Roost. The camera is not changed.", confirm: "Delete", danger: true }))) return;
      const r = await api("/api/ota/firmware/" + b.dataset.fwDel, { method: "DELETE" });
      toast(r.ok ? "Deleted" : r.error, !r.ok);
      if (r.ok) renderFirmware();
    }));
    $$("[data-fw-install]").forEach((b) => b.addEventListener("click", async () => {
      const fw = builds.find((f) => f.id === b.dataset.fwInstall);
      if (!(await confirmDialog({ title: "Install " + fwTitle(fw) + "?", message: "The camera downloads it, checks it and restarts. It needs its SD card, a charged battery and a few minutes without losing power. A failed firmware update can leave the camera unusable until someone gets to it, so do the first one at home.", confirm: "Install" }))) return;
      const r = await api(camApi + "deploy?firmware=" + fw.id, { method: "POST" });
      toast(r.ok ? "The camera is getting the update" : r.error, !r.ok);
      renderFirmware();
    }));
    if (!$("#fw-add")) return;
    $("#fw-add").addEventListener("click", () => $("#fw-file").click());
    $("#fw-file").addEventListener("change", async (e) => {
      const f = e.target.files[0];
      if (!f) return;
      fail("#fw-error");
      $("#fw-add").disabled = true;
      const r = await api("/api/ota/firmware?filename=" + encodeURIComponent(f.name), { method: "POST", body: f, headers: { "Content-Type": "application/octet-stream" } });
      if (!showing("firmware")) return;
      $("#fw-add").disabled = false;
      if (r.ok) { toast("Added"); renderFirmware(); } else fail("#fw-error", r.error);
    });

    const form = $("#fw-build-form"), base = form.elements.base;
    const show = () => {
      $$("[data-mode]", form).forEach((b) => { const on = b.dataset.mode === fwMode; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on); });
      $("#fw-url-field").hidden = fwMode === "local";
      $("#fw-stock-row").hidden = !!base.value;
      $("#fw-stock-name").textContent = fwPicked ? fwPicked.name : "";
    };
    show();
    $("#fw-mode").addEventListener("click", (e) => { const b = e.target.closest("[data-mode]"); if (b) { fwMode = b.dataset.mode; show(); } });
    base.addEventListener("change", show);
    $("#fw-stock").addEventListener("click", () => $("#fw-stock-file").click());
    $("#fw-stock-file").addEventListener("change", (e) => { fwPicked = e.target.files[0] || null; show(); });
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      fail("#fw-build-error");
      if (!base.value && !fwPicked) return fail("#fw-build-error", "Choose your stock .fw file first");
      const button = $("[type=submit]", form), q = new URLSearchParams({ mode: fwMode, home: form.elements.home.value.trim(), url: form.elements.url.value.trim(), scrub: form.elements.scrub.checked ? "1" : "", base: base.value });
      button.disabled = true;
      form.dataset.busy = "1";
      $("#fw-build-status").textContent = "Building. This can take a minute.";
      const r = await api("/api/ota/build?" + q, { method: "POST", body: base.value ? null : fwPicked, headers: { "Content-Type": "application/octet-stream" } });
      if (!form.isConnected) { if (r.ok) toast("Firmware built"); return; }
      button.disabled = false;
      delete form.dataset.busy;
      $("#fw-build-status").textContent = "";
      if (!r.ok) return fail("#fw-build-error", r.error);
      fwPicked = null;
      toast(fwMode === "remote" && !away.enabled ? "Built. Turn on Remote Access too, or Roost refuses the camera away from home" : "Firmware built");
      renderFirmware();
    });
  }

  function renderUser() {
    const view = $("#view");
    const row = (action, ico, label, value, sub) => '<button class="list-row" data-user="' + action + '" type="button"><span class="li-ico">' + icon(ico) + '</span><span class="li-label">' + label + (sub ? "<small>" + sub + "</small>" : "") + "</span>" + (value ? '<span class="li-value">' + esc(value) + "</span>" : "") + '<span class="chev">' + icon("chevRight") + "</span></button>";
    view.innerHTML =
      '<div class="profile"><div class="profile-avatar">' + LOGO.replace('fill="#2fc4b2"', 'fill="rgba(255,255,255,.25)"') + '</div><div><h1>Roost Self-Hosted</h1><p>Local camera hub · ' + esc(homeName()) + "</p></div></div>" +
      '<div class="local-banner"><div class="grow"><h2>Private by design</h2><p>Camera video, bird visits, and settings stay on your own server. No cloud subscription required.</p></div><button class="btn" data-user="install" type="button">Setup guide</button></div>' +
      '<div class="list">' +
        row("devices", "device", "Device Management", S.cameraHidden ? "0 cameras" : "1 camera") +
        row("friend", "friend", "Add Friend's Device", "", "Open a camera shared with you") +
        row("firmware", "cloud", "Firmware", "", "Build, store and send updates to the camera") +
        row("ha", "ha", "Home Assistant &amp; MQTT", S.status && S.status.mqtt_enabled ? "MQTT on" : "") +
      "</div>" +
      '<div class="list">' +
        row("theme", theme() === "dark" ? "moon" : "sun", "Appearance", titleCase(themeChoice())) +
        row("location", "pin", "Home &amp; Location", homeName()) +
      "</div>" +
      '<div class="list">' +
        (!S.auth.enabled || S.auth.role === "admin" ? row("remote", "link", "Remote Access", "", "Use Roost away from home through your tunnel") : "") +
        (S.auth.enabled ? row("signout", "key", "Sign Out", "", "Signed in as " + esc(titleCase(S.auth.role || "viewer")))
          : '<div class="list-row static"><span class="li-ico">' + icon("key") + '</span><span class="li-label">Sign-in<small>Set a password under Remote Access to require it</small></span><span class="li-value">Off</span></div>') +
        row("install", "wrench", "Installation Guide") +
        (!S.auth.enabled || S.auth.role === "admin" ? row("updates", "cloud", "Updates", "", "The Roost server itself") : "") +
        row("about", "about", "About Roost") +
      "</div>";
  }

  function userAction(a) {
    if (a === "devices") return openDevices();
    if (a === "friend") return openFriend();
    if (a === "firmware") return go("firmware");
    if (a === "ha") return openHA();
    if (a === "theme") return openAppearance();
    if (a === "location") return openLocation();
    if (a === "signout") return signOut();
    if (a === "remote") return openRemote();
    if (a === "live") return openLive();
    if (a === "cameralink") return openCameraLink();
    if (a === "install") return openSheet({ title: "Installation Guide", body: sdGuideHtml(""), onMount: bindSdGuide });
    if (a === "updates") return openUpdates();
    if (a === "about") return openAbout();
  }

  /* New versions of the server. See updates.py. */
  async function openUpdates() {
    openSheet({ title: "Updates", body: '<div id="up-body">' + skeletonLines(5) + "</div>" });
    const r = await api("/api/updates");
    if (r.ok) drawUpdates(r.data); else toast(r.error, true);
  }
  function drawUpdates(d) {
    const box = $("#up-body"), l = d.latest;
    if (!box) return;
    const state = d.busy ? [ "info", d.busy + "…" ] : d.error ? ["info", d.error] : d.newer ? ["cloud", "Version " + l.version + " is out"] : l ? ["check", "This is the latest version"] : ["info", "Not checked yet"];
    box.innerHTML = '<div class="banner info" role="status">' + icon(state[0]) + "<div><strong>" + esc(state[1]) + "</strong><div>This is version " + esc(d.version) + (d.checked ? ", checked " + ago(d.checked) : "") + "</div></div></div>" +
      (d.failed ? '<div class="banner">' + icon("info") + "<div>Version " + esc(d.failed) + " did not stay up, so Roost went back to this one.</div></div>" : "") +
      (d.newer && l.notes ? '<div class="up-notes">' + esc(l.notes) + "</div>" : "") +
      '<div class="row">' + (d.newer && d.can_install && l.ready ? '<button class="btn primary" id="up-install" type="button"' + (d.busy ? " disabled" : "") + ">Install " + esc(l.version) + "</button>" : "") + '<button class="btn" id="up-check" type="button">Check now</button>' + (d.newer ? '<a class="btn" href="' + esc(l.page) + '" target="_blank" rel="noopener">On GitHub</a>' : "") + "</div>" +
      (d.can_install ? "" : '<p class="muted small">Roost was started without its launcher, so it can tell you about new versions but not install them.</p>') +
      line("Look for new versions once a day", switchHtml("up-on", d.check), "Asks GitHub, which sees your server's address and nothing else") +
      (d.can_install ? line("Install them by itself", switchHtml("up-auto", d.auto), "While nobody is watching. The database is backed up first, and a version that does not stay up is taken back") +
        line("At", selectHtml("up-hour", String(d.hour), Array.from({ length: 24 }, (x, h) => [String(h), (h % 12 || 12) + (h < 12 ? " AM" : " PM")]))) : "");
    const post = async (path, json) => { const s = await api("/api/updates" + path, { method: "POST", json: json || {} }); if (s.ok) drawUpdates(s.data); else toast(s.error, true); return s.ok; };
    $("#up-check").addEventListener("click", (e) => { e.target.disabled = true; post("/check"); });
    $("#up-on").addEventListener("change", (e) => post("", { check: e.target.checked }));
    if ($("#up-auto")) { $("#up-auto").addEventListener("change", (e) => post("", { auto: e.target.checked })); $("#up-hour").addEventListener("change", (e) => post("", { hour: Number(e.target.value) })); }
    if ($("#up-install")) $("#up-install").addEventListener("click", async (e) => {
      e.target.disabled = true; e.target.textContent = "Installing…";
      if (!(await post("/install"))) { e.target.disabled = false; e.target.textContent = "Install " + l.version; return; }
      for (let i = 0; i < 60; i++) {
        await new Promise((res) => setTimeout(res, 2000));
        const s = await api("/api/updates");
        if (s.ok && s.data.version !== d.version) { location.reload(); return; }
        if (s.ok && s.data.failed === l.version) { drawUpdates(s.data); return; }
      }
      toast("Roost has not come back yet. Look at its log.", true);
    });
  }

  const LIVE_LABEL = { live: "Playing", idle: "Ready", connecting: "Connecting…", offline: "Not reachable", off: "Off" };

  /* The camera's address, with the connection state updating while the sheet is open. */
  async function openLive() {
    const r = await api("/api/live");
    if (!r.ok) { toast(r.error, true); return; }
    const m = r.data;
    let timer = null;
    const stateHtml = (d) => icon(d.state === "live" || d.state === "idle" ? "check" : "info") + "<div><strong>" + LIVE_LABEL[d.state] + "</strong>" + (d.error ? ": " + esc(d.error) + ". Roost keeps trying." : "") + "</div>";
    openSheet({
      title: "Live Video",
      body:
        '<div class="banner info" id="live-state" role="status">' + stateHtml(m) + "</div>" +
        '<form id="live-form" class="stack" style="gap:14px">' +
          '<label class="field">Camera address<input name="url" value="' + esc(m.url) + '" placeholder="192.168.1.50" autocapitalize="none" autocomplete="off" spellcheck="false"></label>' +
          '<p class="muted small">Enter <code>camera</code> to let a camera with Roost on it send its video here from any network, only while someone is watching. At home, the IP address is enough for a VicoHome camera. For another camera, enter its full <code>rtsp://</code> address.</p>' +
          '<label class="check"><input name="enabled" type="checkbox"' + (m.enabled || !m.url ? " checked" : "") + "> Show live video</label>" +
          (m.url === "camera" ? '<p class="muted small">Motion is recorded either way.</p>' : "") +
          '<p class="form-error" id="live-error" role="alert" hidden></p>' +
          '<div class="row"><button class="btn primary" type="submit">Save</button><button class="btn" data-guide type="button">SD card guide</button></div>' +
        "</form>",
      onMount: (el) => {
        const poll = async () => {
          const now = await api("/api/live");
          if (!el.isConnected) return;
          if (now.ok) setHtml($("#live-state", el), stateHtml(now.data));
          timer = setTimeout(poll, 2000);
        };
        timer = setTimeout(poll, 2000);
        $("[data-guide]", el).addEventListener("click", () => openSheet({ title: "SD card guide", body: sdGuideHtml(""), onMount: bindSdGuide }));
        $("#live-form", el).addEventListener("submit", async (e) => {
          e.preventDefault();
          const fd = new FormData(e.target), out = $("#live-error", el);
          const res = await api("/api/live", { method: "PUT", json: { url: fd.get("url").trim(), enabled: fd.get("enabled") != null } });
          out.hidden = res.ok;
          if (!res.ok) { out.textContent = res.error; return; }
          $("[name=url]", el).value = res.data.url;
          setHtml($("#live-state", el), stateHtml(res.data));
          toast("Saved");
        });
      },
      onClose: () => { clearTimeout(timer); if (S.route.tab === "home") refreshHome(); else loadStatus(); },
    });
  }

  const ago = (t) => { const s = Math.max(0, Math.round(Date.now() / 1000 - t)); return s < 60 ? "just now" : s < 5400 ? Math.round(s / 60) + " min ago" : s < 129600 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " days ago"; };

  /* The camera's own connection: how it finds Roost, the SD card files, restart and updates. */
  /* How soon the camera sleeps, and how often it looks in. Kept with the connection, because the server decides it. */
  function lingerLines(d) {
    return line("Stay on after a recording", selectHtml("su-linger", d.linger || 0, [[0, "Not at all"], [5, "5 seconds"], [15, "15 seconds"], [45, "45 seconds"]]), "Every second awake uses battery") +
      line("While asleep, look in every", selectHtml("su-look", d.look_in || 15, [[5, "5 minutes"], [15, "15 minutes"], [30, "30 minutes"], [60, "Hour"], [180, "3 hours"]]), "Only when Roost cannot wake it from here");
  }
  async function saveLinger(d) {
    const linger = Number(val("su-linger")), look = Number(val("su-look"));
    if (val("su-linger") == null || (linger === (d.linger || 0) && look === (d.look_in || 15))) return true;
    const r = await api("/api/camera/setup", { method: "POST", json: { linger, look_in: look } });
    if (!r.ok) toast(r.error, true);
    return r.ok;
  }
  const SAVERS = [["always", "Always"], ["schedule", "Only in the hours set under Power Settings"], ["never", "Never, stay awake"]];
  async function openCameraLink() {
    const [r] = await Promise.all([api("/api/camera"), S.settings ? null : loadSettings()]);
    if (!r.ok) { toast(r.error, true); return; }
    let m = r.data, timer = null;
    const remote = await api("/api/remote");
    const away = remote.ok ? remote.data : {};
    const homeGuess = /^\d+(\.\d+){3}(:\d+)?$/.test(location.host) ? location.host : "";
    const updateText = (u) => {
      const name = u.kind === "agent" ? "Camera software" : "Firmware " + u.version;
      if (u.state === "downloading") return name + ": downloading, " + Math.min(99, Math.floor(100 * u.at / u.size)) + "%";
      if (u.state === "installing") return name + ": installing. The camera restarts by itself; do not switch it off";
      return name + ": " + u.state;
    };
    const top = (d) => {
      const i = d.info, on = d.online;
      const line = !d.paired ? "<strong>Not connected yet.</strong> Save the addresses below, then put the files on the camera's SD card."
        : !d.last_seen ? "<strong>Waiting for the camera.</strong> It appears here a minute or two after it starts with the card in."
        : on ? "<strong>Connected</strong> " + (d.via === "home" ? "over the home network" : "through " + esc(d.url.replace("https://", ""))) + "." + (i.internet_blocked ? " Everything else on the internet is blocked for it." : " <strong>The internet block is off.</strong>")
        : "<strong>Not connected.</strong> Last seen " + ago(d.last_seen) + ".";
      const last = d.last_update;
      return '<div class="banner info">' + icon(on ? "check" : "info") + "<div>" + line + "</div></div>" +
        (d.update ? '<div class="banner info">' + icon("info") + "<div>" + esc(updateText(d.update)) + (d.update.state === "installing" ? "" : ' <button class="btn sm" data-do="cancel" type="button">Cancel</button>') + "</div></div>" : "") +
        (!d.update && last ? '<p class="muted small">Last update: ' + esc(last.result) + ", " + ago(last.ended) + "</p>" : "") +
        (d.last_seen ? '<div class="row">' +
          (d.new_version && !d.update ? '<button class="btn primary" data-do="update" type="button">Update camera software</button>' : "") +
          '<button class="btn" data-do="restart" type="button"' + (on && !d.update ? "" : " disabled") + ">Restart camera</button></div>" +
          '<p class="muted small">Software ' + esc(i.agent || "?") + " (" + esc(i.build || "?") + ")" + (d.new_version ? "" : ", up to date") + " · Firmware " + esc(i.system || "?") + (i.ip ? " · " + esc(i.ip) : "") + (i.card === false ? " · no SD card" : "") + "</p>" : "");
    };
    openSheet({
      title: "Camera Connection",
      body:
        '<div id="link-state" class="stack" style="gap:12px" role="status">' + top(m) + "</div>" +
        '<form id="link-form" class="stack" style="gap:14px">' +
          '<label class="field">Roost at home<input name="home" value="' + esc(m.home || homeGuess) + '" placeholder="192.168.1.20:8787" autocapitalize="none" autocomplete="off" spellcheck="false"></label>' +
          '<label class="field">Roost from anywhere<input name="url" value="' + esc(m.url || away.url || "") + '" placeholder="https://roost.example.com" inputmode="url" autocapitalize="none" autocomplete="off" spellcheck="false"></label>' +
          '<p class="muted small">The camera uses the home address when it answers, and the web address on any other Wi-Fi.' + (away.enabled ? "" : " <strong>Turn on Remote Access too, or Roost refuses the camera when it calls from outside.</strong>") + "</p>" +
          '<details class="setup-more"><summary>Wi-Fi for the camera</summary><p class="muted small">Only for a new camera, or one that moves to another Wi-Fi. Leave this empty if the camera is on your Wi-Fi already. Its own Wi-Fi stays its first choice while that is in reach. The password goes on the SD card only, Roost does not keep it.</p>' +
            '<label class="field">Wi-Fi name<input name="wifi" maxlength="32" autocomplete="off" autocapitalize="none" spellcheck="false" placeholder="2.4 GHz network"></label><label class="field">Wi-Fi password<input name="wifipw" type="password" maxlength="63" autocomplete="new-password"></label></details>' +
          '<details class="setup-more"><summary>How it behaves</summary>' +
            line("Battery saver", selectHtml("su-saver", setting("power", "batterySaver", "always"), SAVERS), "It sleeps when nobody is watching. Motion still wakes it") +
            line("Motion sensitivity", selectHtml("su-sens", setting("pir", "pirSensitivity", "high"), [["high", "High"], ["mid", "Medium"], ["low", "Low"]])) +
            line("Length of a recording", selectHtml("su-len", setting("pir", "sdCardPirRecordTime", "10s"), DURATIONS), "Shorter ones save battery") +
            restLine("su-cool") +
            lingerLines(m) + "</details>" +
          '<label class="check"><input name="install" type="checkbox"' + (m.install === "yes" ? " checked" : "") + "> Keep Roost on the camera when the card is taken out</label>" +
          '<label class="check"><input name="high" type="checkbox"' + (m.live_quality === "high" ? " checked" : "") + "> Send full quality from away from home too (needs a fast connection there)</label>" +
          '<label class="check"><input name="auto" type="checkbox"' + (m.auto_update !== "no" ? " checked" : "") + "> Update the camera software by itself when Roost brings a new version</label>" +
          '<label class="check"><input name="lan" type="checkbox"' + (m.lan_feed === "yes" ? " checked" : "") + "> Let other devices on the camera's Wi-Fi open its video directly (it has no password)</label>" +
          '<p class="form-error" id="link-error" role="alert" hidden></p>' +
          '<div class="row"><button class="btn primary" type="submit">Save and download SD card files</button></div>' +
        "</form>" +
        '<form id="direct-form" class="card pad stack"><h3>Wake it right away</h3>' +
          '<label class="field">Direct address<input name="direct" value="' + esc(m.direct || "") + '" placeholder="' + esc(m.home || "192.168.1.50:8787") + '" autocapitalize="none" autocomplete="off" spellcheck="false"></label>' +
          '<p class="muted small">For a camera on another router than Roost. Forward ports 8787 and 8788 to Roost on the router in between, for the camera only, and enter that router\'s address on the camera\'s Wi-Fi. Then <strong>Connect</strong> wakes a sleeping camera within seconds, and clips arrive faster. While it does not answer, the camera uses the web address as before. Leave it empty to use the home address. No new SD card files are needed.</p>' +
          '<div class="row"><button class="btn" type="submit">Save direct address</button><span class="muted small" id="direct-msg" role="status"></span></div></form>' +
        '<ol class="steps"><li>Format a microSD card as <strong>FAT32</strong>.</li><li>Unzip the download and copy what is inside to the top level of the card. <code>debug.sh</code> must not be in a folder.</li><li>Switch the camera off, put the card in and switch it on.</li></ol>' +
        '<p class="muted small">The download holds this camera\'s private key. Do not share it.</p>' +
        '<div class="row"><button class="btn" data-close data-goto-fw type="button">Firmware and updates</button></div>' +
        (m.paired ? '<details class="tunnel-help"><summary>Lost the SD card?</summary><p class="muted small">Make a new key. The camera is refused until you put the new files on it.</p><button class="btn danger" data-newkey type="button">Make a new key</button></details>' : ""),
      onMount: (el) => {
        const show = (d) => { m = d; setHtml($("#link-state", el), top(d)); };
        const poll = async () => {
          const now = await api("/api/camera");
          if (!el.isConnected) return;
          if (now.ok) show(now.data);
          timer = setTimeout(poll, 2000);
        };
        timer = setTimeout(poll, 2000);
        const send = async (what, json) => {
          const res = await api("/api/camera/" + what, { method: "POST", json: json || {} });
          if (!res.ok) { toast(res.error, true); return null; }
          show(res.data);
          return res.data;
        };
        el.addEventListener("click", async (e) => {
          const b = e.target.closest("[data-do]");
          if (b) {
            if (b.dataset.do === "restart" && !confirm("Restart the camera now?")) return;
            b.disabled = true;
            if (await send(b.dataset.do) && b.dataset.do === "restart") toast("The camera restarts in a few seconds");
          }
          if (e.target.closest("[data-newkey]") && confirm("Make a new key? The camera stays disconnected until you put new files on its SD card.")) {
            if (await send("setup", { new_key: true })) toast("New key made. Download the SD card files again");
          }
          if (e.target.closest("[data-goto-fw]")) go("firmware");
        });
        $("#direct-form", el).addEventListener("submit", async (e) => {
          e.preventDefault();
          const done = await send("setup", { direct: e.target.direct.value });
          if (done) { e.target.direct.value = done.direct; $("#direct-msg", el).textContent = "Saved. The camera tries it the next time it calls"; }
        });
        $("#link-form", el).addEventListener("submit", async (e) => {
          e.preventDefault();
          const fd = new FormData(e.target), out = $("#link-error", el);
          const res = await api("/api/camera/setup", { method: "POST", json: { home: fd.get("home").trim(), url: fd.get("url").trim(), install: fd.get("install") != null ? "yes" : "no", live_quality: fd.get("high") != null ? "high" : "normal", auto_update: fd.get("auto") != null ? "yes" : "no", lan_feed: fd.get("lan") != null ? "yes" : "no" } });
          out.hidden = res.ok;
          if (!res.ok) { out.textContent = res.error; return; }
          if (!(await saveLinger(res.data))) return;
          if (!(await saveSettings({ power: { batterySaver: val("su-saver") }, pir: { pirSensitivity: val("su-sens"), sdCardPirRecordTime: val("su-len"), pirRecordTime: val("su-len"), pirCooldown: val("su-cool") } }, true))) return;
          show(res.data);
          const zip = await fetch(camUrl("/api/camera/card.zip"), { method: "POST", credentials: "same-origin", headers: authHeaders({ "Content-Type": "application/json" }), body: JSON.stringify({ wifi_name: fd.get("wifi"), wifi_password: fd.get("wifipw") }) }).catch(() => null);
          if (!zip || !zip.ok) { const why = zip ? await zip.json().catch(() => ({})) : {}; out.textContent = why.error || "The files could not be made"; out.hidden = false; return; }
          downloadBlob(await zip.blob(), "roost-sd-card.zip");
          e.target.wifipw.value = "";
        });
      },
      onClose: () => { clearTimeout(timer); if (S.route.tab === "home") refreshHome(); else loadStatus(); },
    });
  }

  async function openRemote() {
    const r = await api("/api/remote");
    if (!r.ok) { toast(r.error, true); return; }
    const m = r.data, hasAuth = !!m.auth;
    openSheet({
      title: "Remote Access",
      body:
        '<div class="banner info">' + icon("shield") + "<div>" + (m.enabled ? "On at <strong>" + esc(m.url) + "</strong>. Everyone has to sign in." : m.never_set && hasAuth ? "Not set up here yet. People who sign in can still come in through a tunnel; save with access off to block them." : "Off. Roost refuses visitors who come in through a Cloudflare tunnel.") + (m.via_tunnel ? " You are connected through the tunnel now." : "") + "</div></div>" +
        '<form id="remote-form" class="stack" style="gap:14px">' +
          '<label class="check"><input name="enabled" type="checkbox"' + (m.enabled ? " checked" : "") + "> Allow access from the internet</label>" +
          '<label class="field">Your tunnel address<input name="url" value="' + esc(m.url) + '" placeholder="https://roost.example.com" inputmode="url" autocapitalize="none" autocomplete="off"></label>' +
          (m.auth === "config"
            ? '<p class="muted small">Sign-in uses <code>admin_token</code> from the server configuration.</p>'
            : '<label class="field">' + (hasAuth ? "New password (leave empty to keep it)" : "Choose a password") + '<input name="password" type="password" minlength="12" maxlength="200" autocomplete="new-password" placeholder="At least 12 characters"></label>' +
              '<p class="muted small">The password is needed at home too. Give Home Assistant the same one as its Roost access token.</p>') +
          '<p class="form-error" id="remote-error" role="alert" hidden></p>' +
          '<div class="row"><button class="btn primary" type="submit">Save</button>' + (m.auth === "password" && !m.enabled ? '<button class="btn" data-nopass type="button">Remove password</button>' : "") + "</div>" +
        "</form>" +
        "<details class=\"tunnel-help\"><summary>Set up the Cloudflare side</summary><ol class=\"steps\"><li>In Cloudflare Zero Trust, open <strong>Networks</strong>, then your tunnel.</li><li>Add a public hostname, such as <code>roost</code> on your domain.</li><li>Choose <strong>HTTP</strong> and enter Roost's home address with its port, such as <code>192.168.1.20:8787</code>.</li><li>Enter the new address above, turn access on and save.</li></ol><p class=\"muted small\">For a second lock, put Cloudflare Access in front of the hostname. Never publish the camera's own RTSP or telnet ports.</p></details>",
      onMount: (el) => {
        const save = async (json, btn) => {
          const out = $("#remote-error", el);
          btn.disabled = true;
          const res = await api("/api/remote", { method: "PUT", json });
          btn.disabled = false;
          out.hidden = res.ok;
          if (!res.ok) { out.textContent = res.error; return; }
          store.del("token"); // the session cookie from this response replaces any older token
          const who = await api("/api/auth/session");
          if (who.ok) setAuth(who.data);
          closeOverlay();
          toast(res.data.enabled ? "Remote access is on" : "Saved");
          if (S.route.tab === "user") renderUser();
          if (signInNeeded()) render();
        };
        $("#remote-form", el).addEventListener("submit", (e) => {
          e.preventDefault();
          const fd = new FormData(e.target), json = { enabled: fd.get("enabled") != null, url: fd.get("url").trim() };
          if (fd.get("password")) json.password = fd.get("password");
          save(json, $("[type=submit]", el));
        });
        const drop = $("[data-nopass]", el);
        if (drop) drop.addEventListener("click", () => save({ remove_password: true }, drop));
      },
    });
  }

  async function openDevices() {
    await Promise.all([loadStatus(), loadSettings()]);
    const st = cam();
    openSheet({
      title: "Device Management",
      body: S.cameraHidden
        ? '<div class="empty">' + icon("camera") + "<strong>Camera hidden</strong><button class=\"btn soft\" data-unhide type=\"button\">Show camera again</button></div>"
        : '<div class="list"><div class="list-row static"><span class="cam-avatar" style="width:40px">' + emblemOf() + '</span><span class="li-label">' + esc(cameraName()) + "<small>" + esc(locationName()) + " · Battery " + esc(batteryText()) + " · Wi-Fi " + esc(wifiLabel()) + "</small></span>" + '<span class="pill ' + (cameraState() === "online" ? "ok" : "warn") + '">' + esc(titleCase(cameraState())) + "</span></div>" +
          '<button class="list-row" data-cs type="button"><span class="li-ico">' + icon("gear") + '</span><span class="li-label">Camera Settings</span><span class="chev">' + icon("chevRight") + "</span></button>" +
          '<button class="list-row" data-share type="button"><span class="li-ico">' + icon("share") + '</span><span class="li-label">Share</span><span class="chev">' + icon("chevRight") + "</span></button></div>" +
          '<div class="card pad"><div class="card-title"><h3>Telemetry</h3></div>' +
          [["Motion", st.motion == null ? "—" : st.motion ? "Detected" : "Clear"], ["Charging", st.charging == null ? "—" : isCharging() ? "Yes" : "No"], ["Solar", st.solar ?? st.solar_state ?? "—"], ["Dormancy", st.dormancy ?? "—"], ["Last event", st.last_event ? (typeof st.last_event === "object" ? (st.last_event.event || st.last_event.type || "event") : st.last_event) : "—"]]
            .map((r) => '<div class="kv"><span class="muted small">' + r[0] + "</span><strong>" + esc(titleCase(String(r[1]))) + "</strong></div>").join("") + "</div>",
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
      body: '<div class="row"><div class="seg">' + [["auto", "monitor", "Auto"], ["light", "sun", "Light"], ["dark", "moon", "Dark"]].map((t) =>
        '<button data-t="' + t[0] + '" class="' + (themeChoice() === t[0] ? "on" : "") + '" aria-pressed="' + (themeChoice() === t[0]) + '" type="button">' + icon(t[1]) + t[2] + "</button>").join("") + "</div></div>" +
        '<p class="muted small">Auto follows this device\'s light or dark setting.</p>',
      onMount: (el) => $$("[data-t]", el).forEach((b) => b.addEventListener("click", () => {
        setTheme(b.dataset.t);
        $$("[data-t]", el).forEach((x) => { x.classList.toggle("on", x === b); x.setAttribute("aria-pressed", x === b); });
        if (S.route.tab === "user") renderUser();
      })),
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
    const sheet = openSheet({ title: "Home Assistant & MQTT", body: '<div aria-busy="true">' + skeletonLines(8) + "</div>" });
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
    const sheet = openSheet({ title: "Share", body: '<div aria-busy="true">' + skeletonLines(6) + "</div>" });
    await drawShare(sheet);
  }
  /* The page with the day's birds, for anybody with its address. See public_page.py. */
  async function drawPublic(body, now) {
    const r = now || await api("/api/public-page");
    if (!r.ok || !body.isConnected) return;
    let box = $("#public-page", body);
    if (!box) { body.insertAdjacentHTML("afterbegin", '<section class="card pad stack" id="public-page"></section>'); box = $("#public-page", body); }
    const d = r.data, link = d.path ? (d.base || location.origin) + d.path : "";
    box.innerHTML = line("Public page with today's birds", switchHtml("pb-on", d.on), "Pictures, names and counts for anyone with the link. No live video and no way into your Roost") +
      (d.on ? '<div class="code">' + esc(link) + '</div><div class="row"><button class="btn sm primary" id="pb-copy" type="button">' + icon("copy") + 'Copy link</button><a class="btn sm" href="' + esc(link) + '" target="_blank" rel="noopener">Open</a><button class="btn sm" id="pb-new" type="button">New address</button></div>' +
        '<label class="field">Title<input id="pb-title" maxlength="60" value="' + esc(d.title) + '"></label>' + line("Show the time of each visit", switchHtml("pb-times", d.times)) + line("Show the recap of the day", switchHtml("pb-recap", d.recap)) : "");
    const save = async (json) => { const s = await api("/api/public-page", { method: "POST", json }); if (s.ok) drawPublic(body, s); else toast(s.error, true); };
    $("#pb-on").addEventListener("change", (e) => save({ on: e.target.checked }));
    if (!d.on) return;
    $("#pb-copy").addEventListener("click", () => copyText(link));
    $("#pb-new").addEventListener("click", () => { if (confirm("Make a new address? The old link stops working.")) save({ new_address: true }); });
    $("#pb-title").addEventListener("change", (e) => save({ title: e.target.value }));
    $("#pb-times").addEventListener("change", (e) => save({ times: e.target.checked }));
    $("#pb-recap").addEventListener("change", (e) => save({ recap: e.target.checked }));
  }

  async function drawShare(sheet, created) {
    const r = await api("/api/shares");
    const body = $(".sheet-body", sheet);
    if (!body) return;
    const shares = r.ok ? asArray(r.data, ["shares"]) : [];
    const remoteUrl = r.ok && r.data.remote_url; // links should work away from home when that is set up
    body.innerHTML =
      (r.ok ? "" : '<div class="banner">' + icon("info") + "<div>" + esc(r.status === 403 || r.status === 401 ? "Managing shares requires signing in with the admin token." : "Share list unavailable: " + (r.error || "")) + "</div></div>") +
      (created ? '<div class="banner info">' + icon("link") + '<div class="grow"><strong>Share link created — shown once.</strong><div class="code" style="margin-top:6px">' + esc(created) + '</div><button class="btn sm" data-copy-link type="button" style="margin-top:8px">' + icon("copy") + "Copy link</button></div></div>" : "") +
      '<form id="share-form" class="stack" style="gap:12px"><div class="form-grid"><label class="field">Name<input name="name" placeholder="Family" maxlength="40"></label>' +
        '<label class="field">Role<select name="role"><option value="viewer">Viewer — watch only</option><option value="operator">Operator — watch & control</option></select></label></div>' +
        '<label class="field">Expires<select name="expires_in"><option value="">Never</option><option value="86400">1 day</option><option value="604800">7 days</option><option value="2592000">30 days</option></select></label>' +
        '<button class="btn primary" type="submit">' + icon("plus") + "Create share link</button></form>" +
      '<div><h3 style="font-size:15px;margin:4px 0 8px">Existing links</h3>' +
        (shares.length ? '<div class="list">' + shares.map((s) => '<div class="list-row static"><span class="li-ico">' + icon(s.role === "operator" ? "gear" : "eye") + '</span><span class="li-label">' + esc(s.name || "Share") + "<small>" + esc(titleCase(s.role || "viewer")) + (s.expires ? " · expires " + esc(fmtTime(s.expires)) : "") + (s.revoked ? " · revoked" : "") + "</small></span>" +
          (s.revoked ? '<span class="pill">Revoked</span>' : '<button class="btn sm danger" data-revoke="' + esc(s.id) + '" type="button">Revoke</button>') + "</div>").join("") + "</div>"
          : '<p class="muted small">No share links yet.</p>') + "</div>";
    drawPublic(body);
    const form = $("#share-form", body);
    form.addEventListener("submit", async (e) => {
      e.preventDefault();
      const fd = new FormData(form);
      const payload = { name: fd.get("name"), role: fd.get("role") };
      if (fd.get("expires_in")) payload.expires_in = Number(fd.get("expires_in"));
      const res = await api("/api/shares", { method: "POST", json: payload });
      if (!res.ok) { toast(res.error || "Could not create share", true); return; }
      const sh = (res.data && res.data.share) || {};
      const link = sh.share_path ? (remoteUrl || location.origin) + sh.share_path : (sh.url || "");
      drawShare(sheet, link);
    });
    const cp = $("[data-copy-link]", body);
    if (cp) cp.addEventListener("click", () => copyText(created));
    $$("[data-revoke]", body).forEach((b) => b.addEventListener("click", async () => {
      const ok = await confirmDialog({ title: "Revoke this share link?", message: "Anyone using it will lose access.", confirm: "Revoke", danger: true });
      if (ok) {
        const res = await api("/api/shares/" + encodeURIComponent(b.dataset.revoke) + "/revoke", { method: "POST" });
        toast(res.ok ? "Share revoked" : (res.error || "Could not revoke"), !res.ok);
      }
      openShare(); // the confirmation replaced this sheet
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
    return '<select class="input" id="' + id + '">' + options.map((o) => { const v = Array.isArray(o) ? o[0] : o; const l = Array.isArray(o) ? o[1] : o; return '<option value="' + esc(v) + '"' + (String(v) === String(value) ? " selected" : "") + ">" + esc(l) + "</option>"; }).join("") + "</select>";
  }

  async function renderSettings() {
    const view = $("#view");
    if (!$(".settings-layout", view)) {
      view.innerHTML = '<div class="settings-layout">' + skeletonCard(6) + '<div class="tile-grid">' + '<div class="skeleton sk-block" style="height:118px"></div>'.repeat(4) + "</div>" + skeletonCard(5) + "</div>";
    }
    await Promise.all([loadSettings(), loadStatus()]);
    if (!showing("settings")) return;
    const panel = S.route.sub || "";
    const sens = String(setting("pir", "pirSensitivity", "mid"));
    const sd = sdNumbers();
    const usedPct = sd.used != null && sd.total ? Math.min(100, Math.round((sd.used / sd.total) * 100)) : null;
    const cs = cameraState();
    const row = (panelId, ico, label, value) => '<button class="list-row" data-panel="' + panelId + '" type="button"><span class="li-ico">' + icon(ico) + '</span><span class="li-label">' + label + '</span>' + (value ? '<span class="li-value">' + esc(value) + "</span>" : "") + '<span class="chev">' + icon("chevRight") + "</span></button>";
    view.innerHTML = '<div class="settings-layout">' + camerasHtml() +
      (S.applied === false ? '<div class="banner info">' + icon("info") + "<div>" + (controlNote() || "The camera is not ready for settings yet.") + " Settings you save are sent when it is ready.</div></div>" : "") +
      (!S.settings ? '<div class="banner">' + icon("info") + "<div>Camera settings could not be loaded from the server.</div></div>" : "") +
      '<section class="card cam-status"><div class="cs-top"><h2>' + esc(cameraName()) + '</h2><span class="batt" style="display:inline-flex;align-items:center;gap:3px;color:var(--text-2);font-weight:600">' + batteryIcon() + "<span>" + esc(batteryText()) + "</span>" + (isCharging() ? '<span style="color:#7ccf3f">' + icon("bolt") + "</span>" : "") + "</span></div>" +
        '<div class="cs-body"><div class="feeder-art">' + emblemOf() + '</div><div class="cs-lines">' +
          '<div><span class="c-wifi">' + icon("wifi") + "</span><span>Wi-Fi strength: " + esc(wifiLabel()) + "</span></div>" +
          '<div><span class="c-status">' + icon("shield") + "</span><span>Status: " + esc(stateName()) + "</span></div>" +
          '<div><span class="c-loc">' + icon("pin") + "</span><span>Location: " + esc(locationName()) + "</span></div>" +
        "</div></div></section>" +
      '<div class="tile-grid">' +
        '<button class="tile" data-panel="motion" type="button"><div class="t-top"><span class="t-ico c-blue">' + icon("motion") + '</span><span class="t-val">' + esc(setting("pir", "pirSensor", true) === false ? "Off" : titleCase(sens === "mid" ? "Medium" : sens)) + '</span></div><div class="t-label">Motion Detection</div></button>' +
        '<button class="tile" data-panel="notifications" type="button"><div class="t-top"><span class="t-ico c-amber">' + icon("mail") + '</span><span class="t-val"></span></div><div class="t-label">Notification Settings</div></button>' +
        '<button class="tile" data-panel="alarm" type="button"><div class="t-top"><span class="t-ico c-red">' + icon("alarm") + '</span><span class="t-val">Vol ' + esc(setting("audio", "alarmVolume", 50)) + '%</span></div><div class="t-label">Alarm Settings</div></button>' +
        '<button class="tile" data-panel="video" type="button"><div class="t-top"><span class="t-ico c-purple">' + icon("videoSet") + '</span><span class="t-val">' + esc(setting("image", "recResolution", "auto")) + '</span></div><div class="t-label">Video Settings</div></button>' +
      "</div>" +
      (panel ? '<div id="settings-panel">' + settingsPanelHtml(panel) + "</div>" : "") +
      '<button class="card sd-card" data-go="library/card" type="button"><div class="row"><span class="sd-ico">' + icon("sd") + '</span><span class="grow"></span><span class="pill accent">' + esc(setting("sd", "sdCardVideoMode", "eventual") === "eventual" ? "Event" : titleCase(setting("sd", "sdCardVideoMode", "eventual"))) + '</span></div><div>SD Card Video</div></button>' +
      '<div class="list">' +
        '<div class="list-row static"><span class="li-ico">' + icon("cloud") + '</span><span class="li-label">Cloud Storage<small>Not used — Roost stores clips locally</small></span><span class="pill accent">Local only</span></div>' +
        '<button class="list-row" data-panel="storage" type="button"><span class="li-ico">' + icon("localDisk") + '</span><span class="li-label">Local Storage</span>' +
          (usedPct != null ? '<div class="storage-bar" style="max-width:120px"><i style="width:' + usedPct + '%"></i></div>' : "") +
          '<span class="li-value">' + (sd.used != null && sd.total != null ? sd.used.toFixed(1) + "GB/" + sd.total.toFixed(1) + "GB" : "—") + '</span><span class="chev">' + icon("chevRight") + "</span></button>" +
      "</div>" +
      '<div class="list">' +
        (S.auth.enabled && S.auth.role !== "admin" ? "" : '<button class="list-row" data-user="cameralink" type="button"><span class="li-ico">' + icon("link") + '</span><span class="li-label">Camera Connection</span><span class="chev">' + icon("chevRight") + '</span></button><button class="list-row" data-user="live" type="button"><span class="li-ico">' + icon("camera") + '</span><span class="li-label">Live Video</span><span class="li-value">' + esc(LIVE_LABEL[(S.status || {}).live] || "") + '</span><span class="chev">' + icon("chevRight") + "</span></button>") +
        (S.auth.enabled && S.auth.role !== "admin" ? "" : '<button class="list-row" data-action="rename-camera" type="button"><span class="li-ico">' + icon("camera") + '</span><span class="li-label">Name and emblem</span><span class="li-value">' + esc(cameraName()) + '</span><span class="chev">' + icon("chevRight") + "</span></button>") +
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

  /* The camera's program does not use these, or decides them itself. */
  const NOT_YET = ["p-recResolution", "p-imageQuality", "p-nightVisionSensitivity", "p-chargingMode", "p-resumeChargeCapacity", "p-quantityCharge"];
  const DURATIONS = ["10s", "15s", "20s", "60s", "120s", "180s"];
  const COOLDOWNS = [["10s", "10 seconds"], ["30s", "30 seconds"], ["60s", "1 minute"], ["180s", "3 minutes"], ["300s", "5 minutes"], ["600s", "10 minutes"], ["1200s", "20 minutes"], ["1800s", "30 minutes"]];
  const restLine = (id) => line("Rest after a recording", selectHtml(id, setting("pir", "pirCooldown", "60s"), COOLDOWNS), "Motion does not wake the camera in this time. Longer saves battery on busy days, but some birds are missed");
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
        restLine("p-pirCooldown") +
        line("Recording image quality", selectHtml("p-pirRecordingImageQuality", setting("pir", "pirRecordingImageQuality", "auto"), QUALITY.map((q) => [q, titleCase(q)]))),
        "save-motion");
    }
    if (panel === "notifications") {
      const n = notifyPrefs();
      return panelShell("Notification Settings",
        '<p class="muted small">Choose which alerts appear in the Roost notifications drawer. Saved on the Roost server for all your devices.</p>' +
        line("Motion alerts", switchHtml("n-motion", n.motion !== false)) +
        line("Bird visit alerts", switchHtml("n-birds", n.birds !== false)) +
        line("Low battery alerts", switchHtml("n-battery", n.battery !== false)) +
        '<div id="alert-more"></div>',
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
        line("Live video resolution", selectHtml("p-videoResolution", setting("image", "videoResolution", "2k"), [["2k", "2K"], ["mid", "Standard (640x360)"]]), "Counts from the next time you connect") +
        line("Image quality", selectHtml("p-imageQuality", setting("image", "imageQuality", "auto"), QUALITY.map((q) => [q, titleCase(q)]))) +
        line("Mirror / flip image", switchHtml("p-mirrorFlip", Number(setting("image", "mirrorFlip", 0)) === 1), "Rotate the image 180° for upside-down mounts"),
        "save-video");
    }
    if (panel === "lights") {
      return panelShell("Indicator Light Settings",
        line("White light", switchHtml("p-whiteLight", Number(setting("image", "whiteLight", 0)) === 1), "On now, for up to 10 minutes") +
        line("Night vision", selectHtml("p-nightVisionMode", setting("image", "nightVisionMode", 0), [[0, "Infrared (black and white)"], [1, "Color, with the white light"]]), "What the camera does by itself in the dark") +
        line("Night vision sensitivity", selectHtml("p-nightVisionSensitivity", String(setting("image", "nightVisionSensitivity", "20")), [["50", "Low (50)"], ["20", "Medium (20)"], ["8", "High (8)"]])) +
        '<div id="lamp-box"></div>',
        "save-lights");
    }
    if (panel === "power") {
      const sp = sleepPlanInfo();
      const st = cam();
      return panelShell("Power Settings",
        "<h4>Battery saver</h4>" +
        line("Sleep when nobody is watching", selectHtml("p-batterySaver", setting("power", "batterySaver", "always"), [["always", "Always"], ["schedule", "Only in the hours below"], ["never", "Never, stay awake"]]), sleepState().alone ? "Motion still wakes the camera and records" : "Motion still wakes the camera and records. So does Connect") + restLine("p-pirCooldown") + '<div id="linger-box"></div>' +
        '<p class="muted small" role="status">' + esc(sleepNote()) + (sleepState().failed ? ' <button class="btn sm" data-action="retry-sleep" type="button">Try again</button>' : "") + "</p>" +
        '<div id="p-hours" class="stack" style="gap:12px"' + (setting("power", "batterySaver", "always") === "schedule" ? "" : " hidden") + '><div class="form-grid"><label class="field">Sleep start<input type="time" id="p-sleepStart" value="' + esc(sp.start) + '"></label><label class="field">Wake time<input type="time" id="p-sleepEnd" value="' + esc(sp.end) + '"></label></div>' +
        '<div class="days" id="p-days">' + DAYS.map((d, i) => '<button type="button" data-day="' + i + '" class="' + (sp.days.includes(i) ? "on" : "") + '">' + d + "</button>").join("") + "</div></div>" +
        "<h4>Sleep hours</h4>" + '<div id="night-box" class="stack"></div>' +
        "<h4>Charging</h4>" +
        line("Auto turn on at full charge", switchHtml("p-chargeAutoPowerOnSwitch", !!setting("power", "chargeAutoPowerOnSwitch", false))) +
        rangeLine("p-chargeAutoPowerOnCapacity", "Auto turn-on capacity", setting("power", "chargeAutoPowerOnCapacity", 100), 1, 100, "%") +
        line("Charging mode", selectHtml("p-chargingMode", setting("power", "chargingMode", 2), Array.from({ length: 11 }, (_, i) => [i, "Mode " + i]))) +
        '<div class="form-grid"><label class="field">Resume charge capacity (%)<input type="number" id="p-resumeChargeCapacity" min="0" max="100" value="' + esc(setting("power", "resumeChargeCapacity", "") ?? "") + '" placeholder="Default"></label>' +
        '<label class="field">Full charge max duration<input type="number" id="p-fullChargeMaxDuration" min="0" value="' + esc(setting("power", "fullChargeMaxDuration", "") ?? "") + '" placeholder="Default"></label></div>' +
        line("Quantity charge", switchHtml("p-quantityCharge", !!setting("power", "quantityCharge", false))) +
        "<h4>Battery planner</h4>" + '<div id="planner" class="planner"></div>' +
        line("Record less often when it is low", switchHtml("p-planOn", setting("power", "planOn", true) !== false), "Keeps the camera going through dark days") +
        '<div class="form-grid"><label class="field">Low means below' + selectHtml("p-planBelow", setting("power", "planBelow", 15), [10, 15, 20, 25, 30, 40, 50].map((n) => [n, n + "%"])) + '</label><label class="field">Then rest after a recording for' + selectHtml("p-planCooldown", setting("power", "planCooldown", "300s"), [["180s", "3 minutes"], ["300s", "5 minutes"], ["600s", "10 minutes"], ["1200s", "20 minutes"], ["1800s", "30 minutes"]]) + "</label></div>" +
        "<h4>Battery status</h4>" +
        '<div class="today-strip"><div class="stat"><div class="k">Battery</div><div class="v sm">' + esc(batteryText()) + '</div></div><div class="stat"><div class="k">Charging</div><div class="v sm">' + (isCharging() ? "Yes" : st.charging === false ? "No" : "—") + '</div></div>' + (solarText() ? '<div class="stat"><div class="k">Solar panel</div><div class="v sm">' + esc(solarText()) + "</div></div>" : "") + '<div class="stat"><div class="k">Camera</div><div class="v sm">' + (asleepNow() ? "Asleep" : titleCase(cameraState())) + "</div></div></div>",
        "save-power");
    }
    if (panel === "audio") {
      return panelShell("Audio Settings",
        line("Live audio", switchHtml("p-liveAudioToggleOn", setting("audio", "liveAudioToggleOn", true) !== false), "Hear sound from the camera in live view. Counts from the next time you connect") +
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
        '<div class="today-strip"><div class="stat"><div class="k">Used</div><div class="v sm">' + (sd.used != null ? sd.used.toFixed(1) + " GB" : "—") + '</div></div><div class="stat"><div class="k">Free</div><div class="v sm">' + (sd.free != null ? sd.free.toFixed(1) + " GB" : "—") + '</div></div><div class="stat"><div class="k">Total</div><div class="v sm">' + (sd.total != null ? sd.total.toFixed(1) + " GB" : "—") + "</div></div></div>" +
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
    if (panel === "notifications") loadAlertSettings();
    if (panel === "lights") drawLamp();
    if (panel === "power") drawNight();
    if (panel === "power") api("/api/power").then((r) => { const box = $("#planner"); if (box && r.ok) box.innerHTML = plannerHtml(r.data); });
    if (panel === "power" && !(S.auth.enabled && S.auth.role !== "admin")) api("/api/camera").then((r) => { const box = $("#linger-box"); if (box && r.ok) { box.innerHTML = lingerLines(r.data); box.linger = r.data; } });
    $$('input[type="range"]', root).forEach((r) => r.addEventListener("input", () => { const v = $("#" + r.id + "-v"); if (v) v.textContent = r.value + (r.dataset.unit || ""); }));
    $$("#p-days [data-day]", root).forEach((b) => b.addEventListener("click", () => b.classList.toggle("on")));
    NOT_YET.forEach((id) => {
      const el = $("#" + id, root), text = el && el.closest(".setting-line") && $(".sl-text", el.closest(".setting-line"));
      if (text) text.insertAdjacentHTML("beforeend", "<small>The camera decides this itself</small>");
    });
    if (panel === "install") bindSdGuide(root);
    const saver = $("#p-batterySaver", root);
    if (saver) saver.addEventListener("change", () => { $("#p-hours", root).hidden = saver.value !== "schedule"; });
    const save = $('[id^="save-"]', root);
    if (!save) return;
    save.addEventListener("click", async () => {
      let patch = null;
      if (panel === "motion") patch = { pir: { pirSensor: chk("p-pirSensor"), pirSensitivity: val("p-pirSensitivity"), pirRecordTime: val("p-pirRecordTime"), sdCardPirRecordTime: val("p-sdCardPirRecordTime"), pirCooldown: val("p-pirCooldown"), pirRecordingImageQuality: val("p-pirRecordingImageQuality") } };
      if (panel === "notifications") {
        const ok = await saveSettings({ notifications: { motion: chk("n-motion"), birds: chk("n-birds"), battery: chk("n-battery") } }, true) && await saveAlertSettings();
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
        const saver = val("p-batterySaver");
        const plans = days.map((d) => ({ weekday: d, periods: [{ startHour: sh || 0, startMinute: sm || 0, endHour: eh || 0, endMinute: em || 0, enabled: true }] }));
        const resume = val("p-resumeChargeCapacity"), full = val("p-fullChargeMaxDuration");
        patch = {
          sleep: { dormancyPlanSwitch: saver === "schedule", plans, utcOffset: -new Date().getTimezoneOffset() },
          power: { batterySaver: saver, chargeAutoPowerOnSwitch: chk("p-chargeAutoPowerOnSwitch"), chargeAutoPowerOnCapacity: Number(val("p-chargeAutoPowerOnCapacity")), chargingMode: Number(val("p-chargingMode")), resumeChargeCapacity: resume === "" ? null : Number(resume), fullChargeMaxDuration: full === "" ? null : Number(full), quantityCharge: chk("p-quantityCharge"), planOn: chk("p-planOn"), planBelow: Number(val("p-planBelow")), planCooldown: val("p-planCooldown") },
          pir: { pirCooldown: val("p-pirCooldown") },
        };
      }
      if (!patch) return;
      save.disabled = true;
      if (panel === "power" && $("#linger-box").linger && !(await saveLinger($("#linger-box").linger))) { save.disabled = false; return; }
      const ok = await saveSettings(patch);
      save.disabled = false;
      if (ok) renderSettings();
    });
  }

  /* The status light at the front of the camera. */
  async function drawLamp(now) {
    const r = now || await api("/api/camera"), box = $("#lamp-box");
    if (!box || !r.ok) return;
    const old = r.data.info && r.data.info.agent && r.data.info.lamp === undefined;
    box.innerHTML = line("Status light", switchHtml("lamp-on", r.data.lamp !== "off"), old ? "Update the camera software first, then this works" : "The small light on the camera while it is awake. Off, it may still blink for a second when the camera starts");
    $("#lamp-on").addEventListener("change", async (e) => {
      const s = await api("/api/camera/setup", { method: "POST", json: { lamp: e.target.checked ? "on" : "off" } });
      toast(s.ok ? "Saved. The camera does it when it is awake" : s.error, !s.ok); drawLamp(s.ok ? s : null);
    });
  }

  /* The hours in which the camera sleeps through. See night.py. */
  async function drawNight(now) {
    const [r, g] = await Promise.all([now || api("/api/camera"), api("/api/garden")]), box = $("#night-box");
    if (!box || !r.ok) return;
    const n = r.data.night, place = g.ok && g.data.place, sleep = r.data.sleep || {}, old = r.data.info && r.data.info.agent && r.data.info.dark === undefined;
    const clock = (t) => { const d = new Date(t * 1000); return d.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" }); };
    box.innerHTML = line("Sleep through certain hours", switchHtml("nt-on", n.on), "Nothing wakes the camera then, not even motion, so it uses next to no battery") +
      (n.on ? line("Which hours", selectHtml("nt-mode", n.mode, [["times", "The times below"], ["sun", "From dusk to dawn"]])) +
        (n.mode === "sun" ? '<p class="muted small">' + (place ? "It goes to sleep 20 minutes after sunset in " + esc(place.name) + " and is up 20 minutes before sunrise." : 'Roost needs to know roughly where the feeder is. <button class="linkish" data-go="birds/garden" type="button">Choose your town</button>. Until then the times 8 PM to 6:30 AM or your own count.') + "</p>" : "") +
        (n.mode === "times" || !place ? '<div class="form-grid"><label class="field">From<input id="nt-from" type="time" value="' + esc(n.from) + '"></label><label class="field">To<input id="nt-to" type="time" value="' + esc(n.to) + '"></label></div>' : "") +
        line("Connect may still wake it", switchHtml("nt-connect", n.connect), "Keeps its Wi-Fi chip connected, which uses a little battery all night") +
        (old ? '<div class="banner">' + icon("info") + "<div>Update the camera software, then it can do this.</div></div>" : sleep.until ? '<p class="small">These hours are on now, until ' + esc(clock(sleep.until)) + ".</p>" : "") : "");
    const save = async (json) => { const s = await api("/api/camera/setup", { method: "POST", json: { night: json } }); toast(s.ok ? "Saved" : s.error, !s.ok); drawNight(s.ok ? s : null); };
    $("#nt-on").addEventListener("change", (e) => save({ on: e.target.checked }));
    if (!n.on) return;
    $("#nt-mode").addEventListener("change", (e) => save({ mode: e.target.value }));
    $("#nt-connect").addEventListener("change", (e) => save({ connect: e.target.checked }));
    if ($("#nt-from")) { $("#nt-from").addEventListener("change", (e) => e.target.value && save({ from: e.target.value })); $("#nt-to").addEventListener("change", (e) => e.target.value && save({ to: e.target.value })); }
  }

  function plannerHtml(d) {
    if (d.level == null) return '<p class="muted small">Roost starts measuring as soon as the camera calls.</p>';
    const p = d.points, w = 600, h = 120, t0 = p[0][0], t1 = Math.max(p[p.length - 1][0], t0 + 1), x = (t) => ((t - t0) / (t1 - t0)) * w, y = (v) => h - 4 - (v / 100) * (h - 8);
    const path = p.map((q, i) => (i ? "L" : "M") + x(q[0]).toFixed(1) + " " + y(q[1]).toFixed(1)).join(" ");
    return '<div class="row"><div class="grow"><strong class="plan-level">' + d.level + "%</strong> " + (d.saving ? '<span class="pill warn">Saving power</span>' : "") + '<p class="small">' + esc(d.text) + "</p></div></div>" +
      (p.length > 2 ? '<svg class="plan-line" viewBox="0 0 ' + w + " " + h + '" preserveAspectRatio="none" role="img" aria-label="Battery level since ' + esc(fmtTime(t0)) + '"><path d="' + path + " L" + w + " " + h + " L0 " + h + ' Z" class="fill"/><path d="' + path + '" class="line"/></svg><div class="row muted small"><span class="grow">' + esc(fmtTime(t0)) + "</span><span>Now</span></div>" : "") +
      (d.sun ? '<p class="small">Solar panel: ' + esc(SUN[d.sun].toLowerCase()) + (d.in_mv ? ", " + (d.in_mv / 1000).toFixed(2) + " V" : "") + (d.sun_hours != null ? ". It has charged for about " + (d.sun_hours < 1 ? Math.round(d.sun_hours * 60) + " minutes" : d.sun_hours + " hours") + " in the last 24 hours" : "") + ".</p>" : "") +
      '<p class="muted small">Worked out from the voltage' + (d.mv ? " (" + (d.mv / 1000).toFixed(2) + " V)" : "") + ", so it can differ from the camera's own percentage.</p>";
  }

  /* Which birds are worth an alert, quiet hours, and webhooks. All kept by alerts.py. */
  let alertSettings = null;
  async function loadAlertSettings() {
    const r = await api("/api/alerts"), box = $("#alert-more");
    if (!box) return;
    if (!r.ok) { if (r.status !== 403) box.innerHTML = '<p class="muted small">' + esc(r.error) + "</p>"; return; }
    alertSettings = r.data;
    drawAlertSettings();
  }
  function drawAlertSettings() {
    const d = alertSettings, box = $("#alert-more");
    if (!box || !d) return;
    const pick = d.birds.pick;
    box.innerHTML = "<h4>Which birds</h4>" +
      line("Alert me about", selectHtml("al-pick", pick, Object.entries(d.choices.pick)), "Counts for the list above and for webhooks") +
      '<label class="field" id="al-species-box"' + (pick === "chosen" ? "" : " hidden") + '>These birds<input id="al-species" data-birds="many" placeholder="Blue Jay, Eastern Bluebird" value="' + esc(d.birds.species.join(", ")) + '"><small class="muted">Separate them with commas</small></label>' +
      "<h4>Quiet hours</h4>" +
      line("Hold alerts back at night", switchHtml("al-quiet", d.quiet.on), "Except for a low battery and a camera that is gone") +
      '<div class="form-grid" id="al-hours"' + (d.quiet.on ? "" : " hidden") + '><label class="field">From<input type="time" id="al-from" value="' + esc(d.quiet.from) + '"></label><label class="field">To<input type="time" id="al-to" value="' + esc(d.quiet.to) + '"></label></div>' +
      '<div class="card-title hooks-title"><h4>Webhooks</h4><button class="btn sm" data-hook="" type="button">' + icon("plus") + "Add webhook</button></div>" +
      '<p class="muted small">Sends alerts to Discord, Slack, ntfy, or any address that takes JSON, with a picture of the bird.</p>' +
      (d.webhooks.length ? '<div class="list">' + d.webhooks.map((h) => '<button class="list-row" data-hook="' + esc(h.id) + '" type="button"><span class="li-ico">' + icon("link") + '</span><span class="li-label">' + esc(h.name) +
        "<small>" + esc(d.choices.formats[h.format]) + " · " + (h.on ? esc(h.events.map((e) => d.choices.events[e]).join(", ") || "nothing chosen") : "off") +
        (h.last ? " · " + (h.last.ok ? "last sent " + ago(h.last.at) : '<span class="hook-bad">' + esc(h.last.text) + "</span>") : "") + '</small></span><span class="chev">' + icon("chevRight") + "</span></button>").join("") + "</div>" : "");
    $("#al-pick").addEventListener("change", (e) => { $("#al-species-box").hidden = e.target.value !== "chosen"; });
    $("#al-quiet").addEventListener("change", (e) => { $("#al-hours").hidden = !e.target.checked; });
    $$("[data-hook]", box).forEach((b) => b.addEventListener("click", () => openHook(b.dataset.hook)));
  }
  function alertForm() {
    return { birds: { pick: val("al-pick"), species: val("al-species").split(",").map((x) => x.trim()).filter(Boolean) }, quiet: { on: chk("al-quiet"), from: val("al-from"), to: val("al-to") } };
  }
  async function saveAlertSettings() {
    if (!$("#al-pick")) return true;
    const r = await api("/api/alerts", { method: "POST", json: alertForm() });
    if (!r.ok) { toast(r.error, true); return false; }
    alertSettings = r.data;
    return true;
  }
  function openHook(id) {
    const d = alertSettings, h = d.webhooks.find((x) => x.id === id) || { name: "", url: "", format: "discord", events: ["bird", "battery", "camera"], picture: true, on: true };
    const help = { discord: "In Discord: channel settings, Integrations, Webhooks, Copy Webhook URL.", slack: "In Slack: create an app with an Incoming Webhook and copy its address. Slack does not take pictures this way.",
      ntfy: "Your topic's address, for example https://ntfy.sh/my-birds. Anyone who knows it can read along, so pick a name nobody guesses.", json: "Gets the alert as JSON. With a secret, X-Roost-Signature proves it came from this Roost." };
    openSheet({ title: id ? "Webhook" : "Add a webhook",
      body: '<form id="hook-form" class="stack"><label class="field">Send to' + selectHtml("hk-format", h.format, Object.entries(d.choices.formats)) + '</label><p class="muted small" id="hk-help"></p>' +
        '<label class="field">Address<input id="hk-url" value="' + esc(h.url) + '" placeholder="https://" autocomplete="off" spellcheck="false" required></label>' +
        '<label class="field">Name<input id="hk-name" value="' + esc(h.name) + '" placeholder="Bird channel" maxlength="60"></label>' +
        '<label class="field" id="hk-secret-box">Secret<input id="hk-secret" type="password" autocomplete="new-password" placeholder="' + (h.has_secret ? "Saved. Type to replace it" : "Optional") + '"></label>' +
        "<h4>Tell it about</h4>" + Object.entries(d.choices.events).map(([k, label]) => line(esc(label), switchHtml("hk-e-" + k, h.events.includes(k)))).join("") +
        line("Send the picture", switchHtml("hk-picture", h.picture)) + line("On", switchHtml("hk-on", h.on)) +
        '<p class="form-error" id="hk-error" role="alert" hidden></p><div class="row"><button class="btn primary" type="submit">Save</button>' +
        (id ? '<button class="btn" id="hk-test" type="button">Send a test</button><button class="btn danger" id="hk-remove" type="button">Remove</button>' : "") + "</div></form>",
      onMount: (root) => {
        const kind = () => { const f = val("hk-format"); $("#hk-help").textContent = help[f]; $("#hk-secret-box").hidden = f !== "json"; };
        kind();
        $("#hk-format").addEventListener("change", kind);
        const store_ = async (hooks) => {
          const r = await api("/api/alerts", { method: "POST", json: { webhooks: hooks } });
          if (!r.ok) { $("#hk-error").textContent = r.error; $("#hk-error").hidden = false; return false; }
          alertSettings = { ...r.data, ...($("#al-pick") ? alertForm() : {}) }; // keep what was changed below but not saved yet
          drawAlertSettings();
          return true;
        };
        const others = () => d.webhooks.filter((x) => x.id !== id).map((x) => ({ id: x.id }));
        $("#hook-form", root).addEventListener("submit", async (e) => {
          e.preventDefault();
          const hook = { id: id || undefined, name: val("hk-name"), url: val("hk-url"), format: val("hk-format"), picture: chk("hk-picture"), on: chk("hk-on"), events: Object.keys(d.choices.events).filter((k) => chk("hk-e-" + k)) };
          if (val("hk-secret")) hook.secret = val("hk-secret");
          if (await store_(others().concat(hook))) { closeOverlay(); toast("Webhook saved"); }
        });
        if (!id) return;
        $("#hk-remove").addEventListener("click", async () => { if (await store_(others())) { closeOverlay(); toast("Webhook removed"); } });
        $("#hk-test").addEventListener("click", async (e) => {
          e.target.disabled = true;
          const r = await api("/api/alerts/test", { method: "POST", json: { id } });
          e.target.disabled = false;
          toast(r.ok && r.data.ok ? "Sent. Look for it there" : "It did not arrive: " + (r.ok ? r.data.text : r.error), !(r.ok && r.data.ok));
        });
      } });
  }

  async function retrySleep() {
    const r = await api("/api/camera/retry-sleep", { method: "POST", json: {} });
    toast(r.ok ? "Roost tries again in about a minute" : r.error, !r.ok);
    renderSettings();
  }

  async function removeCamera() {
    if (S.camId !== MAIN_CAM) {
      const sure = await confirmDialog({
        title: "Remove " + cameraName() + "?",
        message: "Roost forgets this camera and its key. Its recordings stay in the Library. To connect it again you need new SD card files.",
        confirm: "Remove camera", danger: true,
      });
      if (!sure) return;
      const r = await api("/api/cameras/" + S.camId, { method: "DELETE" });
      if (!r.ok) { toast(r.error, true); return; }
      S.cams = r.data.cameras;
      pickCamera(MAIN_CAM);
      go("home");
      return;
    }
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
    if (signInNeeded()) return renderSignIn();
    const r = S.route;
    try {
      if (r.tab === "home") await renderHome();
      else if (r.tab === "birds") await renderBirds();
      else if (r.tab === "library") await renderLibrary();
      else if (r.tab === "firmware") await renderFirmware();
      else if (r.tab === "user") {
        renderUser();
        if (!S.status) { await loadStatus(); if (showing("user")) renderUser(); }
      }
      else if (r.tab === "settings") await renderSettings();
    } catch (e) {
      const view = $("#view");
      if (view) view.innerHTML = '<div class="card"><div class="empty">' + icon("info") + "<strong>Something went wrong drawing this screen</strong><span>" + esc(e && e.message) + '</span><button class="btn" data-action="refresh" type="button">Retry</button></div></div>';
    }
    if (signInNeeded()) renderSignIn(); // a request found that the session has ended
  }

  function onRoute() {
    const prev = S.route;
    S.route = parseRoute();
    closeOverlay(); // the Back button leaves a dialog along with its screen
    if (prev.tab !== S.route.tab) window.scrollTo(0, 0);
    renderNav();
    renderTopbar();
    if (!S.status && S.route.tab === "birds" && !signInNeeded()) loadStatus().then(renderTopbar); // the other tabs load it themselves
    render();
  }

  /* Refresh while the page is visible. Polling stops in a hidden tab and catches up on return. */
  const POLL_MS = 20000;
  let pollTimer = null;
  async function poll() {
    clearTimeout(pollTimer);
    if (!overlayOpen() && !signInNeeded()) {
      if (S.route.tab === "home") await Promise.all([refreshHome(), S.hls === true ? null : loadSnapshot()]);
      else {
        await Promise.all([loadStatus(), loadSummary()]);
        renderNav(); renderTopbar(); paintBirdsNav();
      }
      if (signInNeeded()) render();
    }
    schedulePoll();
  }
  function schedulePoll() {
    clearTimeout(pollTimer);
    if (!document.hidden) pollTimer = setTimeout(poll, POLL_MS);
  }
  document.addEventListener("visibilitychange", () => { if (document.hidden) clearTimeout(pollTimer); else poll(); });

  document.addEventListener("click", (e) => {
    const t = e.target.closest("[data-go],[data-queue],[data-cam],[data-card],[data-action],[data-user],[data-panel],[data-visit],[data-rv],[data-rv-jump],[data-lb],[data-lb-step],[data-star]");
    if (!t) return;
    if (t.dataset.queue != null) { pickQueue(t.dataset.queue); return; }
    if (t.dataset.star != null) { starVisit(); return; }
    if (t.dataset.lb != null) { saveVisit(t.dataset.lb); return; }
    if (t.dataset.lbStep != null) { stepVisit(Number(t.dataset.lbStep)); return; }
    if (t.dataset.go != null) { go(t.dataset.go); return; }
    if (t.dataset.cam != null) { pickCamera(t.dataset.cam); return; }
    if (t.dataset.card != null) { openCardFile(t.dataset.card); return; }
    if (t.dataset.visit != null) { openVisit(t.dataset.visit); return; }
    if (t.dataset.user != null) { userAction(t.dataset.user); return; }
    if (t.dataset.panel != null) { if (t.dataset.panel === "share") { openShare(); return; } go("settings" + (t.dataset.panel ? "/" + t.dataset.panel : "")); return; }
    if (t.dataset.rvJump != null) { S.review.index = Number(t.dataset.rvJump); drawReview(); return; }
    if (t.dataset.rv != null) {
      const a = t.dataset.rv;
      if (a === "prev" || a === "next") stepReview(a === "next" ? 1 : -1);
      else if (a === "bulk") openBulkConfirm();
      else if (a === "all-empty") confirmEmpties();
      else if (a === "guess") $("#rv-species").value = t.dataset.guess;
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
    else if (a === "record") recordClip(t);
    else if (a === "rename-camera") renameCamera();
    else if (a === "card-refresh") refreshCard();
    else if (a === "import") openImport();
    else if (a === "lapses") openLapses();
    else if (a === "recap-make") makeRecap();
    else if (a === "recap-play") playFilm("Recap of " + fmtDay(S.day.date + "T12:00:00"), S.day.recap.url);
    else if (a === "import-stop") { if (importing) importing.stop = true; api("/api/import/stop", { method: "POST", json: {} }).then((r) => { if (r.ok) drawImport(r.data); }); }
    else if (a === "import-label") { closeOverlay(); S.review.queue = "imported"; go("birds/review"); }
    else if (a === "card-more") drawCard(true);
    else if (a === "snapshot") saveSnapshot();
    else if (a === "fullscreen") toggleFullscreen();
    else if (a === "sound") {
      S.muted = !S.muted; store.set("muted", S.muted);
      const v = $("#stage-video"); if (v) v.muted = S.muted;
      if (!v || v.hidden) toast(S.muted ? "Sound off" : "Sound on. You hear it after you press Connect");
      paintCamera();
    }
    else if (a === "connect") startWatching();
    else if (a === "disconnect") stopWatching();
    else if (a === "retry-sleep") retrySleep();
    else if (a === "alarm") audibleAlarm();
    else if (a === "install-guide") openLive();
    else if (a === "magicpix") toggleImageSetting("nightVisionMode", "Color night");
    else if (a === "light") toggleLight();
    else if (a === "camera-link") openCameraLink();
    else if (a === "show-empties") { S.gallery.status = "empty"; S.gallery.species = ""; S.gallery.q = ""; go("birds/gallery"); }
    else if (a === "gallery-more") loadGallery(true);
    else if (a === "library-more") showMoreLibrary();
    else if (a === "more") openMore();
    else if (a === "remove-camera") removeCamera();
    else if (a === "show-camera") { S.cameraHidden = false; store.set("cameraHidden", false); render(); }
    else if (a === "refresh") render();
  });

  const sideTheme = $("#side-theme");
  if (sideTheme) sideTheme.addEventListener("click", toggleTheme);

  window.addEventListener("hashchange", onRoute);
  window.addEventListener("resize", fadeBirdsNav);
  window.addEventListener("unhandledrejection", (e) => { e.preventDefault(); });

  // Arrow keys step through the lightbox and the review queue; letters settle a review.
  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest("input, select, textarea, video")) return;
    const by = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
    if (lightbox) { if (by) stepVisit(by); return; }
    if (overlayOpen() || !$("#rv-main")) return;
    if (by) stepReview(by);
    else if (!e.repeat && e.key.toLowerCase() === "c") reviewAction("confirm");
    else if (!e.repeat && e.key.toLowerCase() === "e") reviewAction("empty");
    else if (!e.repeat && e.key.toLowerCase() === "p") reviewAction("person");
    else if (!e.repeat && e.key.toLowerCase() === "r") reviewAction("reopen");
  });

  darkQuery.addEventListener("change", applyTheme); // only matters while the choice is "auto"

  (async function start() {
    applyTheme();
    if (!location.hash) history.replaceState(null, "", "#/home");
    await initAuth();
    onRoute();
    if (!signInNeeded()) loadSpecies();
    schedulePoll();
  })();
})();
