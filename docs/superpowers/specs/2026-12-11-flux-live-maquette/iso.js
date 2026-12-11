/* Circuit en relief (vue isométrique).
   Vue d'ensemble : chaque machine est un petit appareil en 3D posé sur une carte, chaque pièce de la maison est une dalle qui porte
   ses appareils, les liens sont des pistes lumineuses (une piste par protocole, en tirets quand le débit est estimé),
   les applications les plus bavardes forment des barres à côté de leur machine, Tailscale passe en arche au-dessus du reste.
   Focus sur une machine : la machine en grand, une barre par application, une piste de chaque barre vers son pair.
   Focus sur une pièce : chaque appareil en grand, une piste de l'appareil vers le serveur auquel il parle. */
"use strict";

const Iso = (() => {
  /* ---------- projection : (x, y) au sol et z en hauteur -> écran ---------- */
  let T = 114, OX = 680, OY = 74, ZU = 48;
  const P = (x, y, z = 0) => [OX + (x - y) * T / 2, OY + (x + y) * T / 4 - z * ZU];
  const cam = (t, ox, oy) => { T = t; OX = ox; OY = oy; ZU = t * 0.42; };
  const OVER = [114, 680, 74];                           // cadrage de la vue d'ensemble

  /* positions sur la grille : machines, puis pièces (dalle de 2,4 × 1,5 cases) */
  const GP = { internet: [1.5, 1.5], box: [4.5, 4.5], homelab: [4.5, 10], nas: [8.5, 8.5], clawhost: [10, 4.5], ha: [10.6, 10.6], vps: [9.2, 1.2], mobile: [1.3, 7.0],
    cine: [8.5, 13.4], bureau: [16.0, 7.3], salon: [4.5, 13.6], domo: [13.4, 10.6] };
  const RK = 1.15;                                       // échelle des pièces
  const LABEL_OFF = { internet: [92, 74] };              // étiquette à côté du globe plutôt qu'au-dessus
  const TOPZ = { rack: 2.2, nas: 1.25, router: 0.36, mini: 0.8, house: 1.1, globe: 2.45, cloud: 1.95, phone: 0.72, room: 0.92 };
  /* pistes au sol : chaque tracé part de la première machine du nom du lien et arrive à la seconde */
  const ROUTE = {
    "box|internet": [[4.5, 4.5], [1.5, 1.5]], "nas|box": [[8.5, 8.5], [4.5, 4.5]], "homelab|box": [[4.5, 10], [4.5, 4.5]], "clawhost|box": [[10, 4.5], [4.5, 4.5]],
    "homelab|nas": [[4.5, 10], [7, 10], [8.5, 8.5]], "clawhost|nas": [[10, 4.5], [10, 6.2], [8.5, 6.2], [8.5, 8.5]], "nas|ha": [[8.5, 8.5], [10.6, 10.6]],
    "nas|cine": [[8.5, 8.5], [8.5, 12.54]], "nas|bureau": [[8.5, 8.5], [11.6, 8.5], [12.8, 7.3], [14.62, 7.3]], "salon|nas": [[4.9, 12.74], [4.9, 12.2], [7.9, 12.2], [7.9, 9.5], [8.5, 8.5]],
    "salon|homelab": [[4.5, 12.74], [4.5, 10]], "domo|ha": [[12.02, 10.6], [10.6, 10.6]],
  };
  const PILL_T = { "nas|box": 0.6, "homelab|nas": 0.3, "clawhost|nas": 0.3, "nas|cine": 0.55, "nas|bureau": 0.4, "salon|nas": 0.42, "salon|homelab": 0.55 };
  const DOCK = { homelab: [[1.9, 10.1], [0, 0.56]], nas: [[10.05, 7.3], [0.56, 0]], clawhost: [[11.6, 3.7], [0, 0.56]] };   // 1re barre et pas

  let focus = null, model = null, tr = 1, prevFocus = null, pivot = [W / 2, H / 2];
  const LN = new Map();            // pistes de la vue d'ensemble : « lien|protocole » -> polyligne écran
  let FL = [], segs = {};          // pistes du focus et, par flux, la suite de pistes parcourues
  let buf = null;

  /* ---------- géométrie ---------- */
  function offs(pts, d) {          // polyligne décalée de d sur le côté (coins raccordés)
    if (!d) return pts;
    const nrm = (a, b) => { const dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1; return [-dy / l, dx / l]; };
    return pts.map((p, i) => {
      const n1 = i > 0 ? nrm(pts[i - 1], p) : null, n2 = i < pts.length - 1 ? nrm(p, pts[i + 1]) : null;
      let m = n1 || n2;
      if (n1 && n2) { const k = 1 + n1[0] * n2[0] + n1[1] * n2[1]; m = [(n1[0] + n2[0]) / k, (n1[1] + n2[1]) / k]; }
      return [p[0] + m[0] * d, p[1] + m[1] * d];
    });
  }
  function poly(pts) {             // points écran + longueurs cumulées
    const d = [0]; for (let i = 1; i < pts.length; i++) d.push(d[i - 1] + Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]));
    return { pts, d, len: d[d.length - 1] || 1 };
  }
  const floor = (grid) => poly(grid.map((p) => P(p[0], p[1], 0)));
  function arc(a, za, b, zb, hgt) { const pts = []; for (let i = 0; i <= 30; i++) { const t = i / 30; pts.push(P(lerp(a[0], b[0], t), lerp(a[1], b[1], t), lerp(za, zb, t) + hgt * 4 * t * (1 - t))); } return poly(pts); }
  function along(L, dist) {
    const d = L.d; let i = 1; while (i < d.length - 1 && d[i] < dist) i++;
    const k = clamp((dist - d[i - 1]) / ((d[i] - d[i - 1]) || 1), 0, 1);
    return [lerp(L.pts[i - 1][0], L.pts[i][0], k), lerp(L.pts[i - 1][1], L.pts[i][1], k)];
  }
  const trace = (g, L) => { g.beginPath(); L.pts.forEach((p, i) => (i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1]))); };

  /* ---------- briques 3D ---------- */
  function quad(g, a, b, c, d, fill, stroke) {
    g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.lineTo(c[0], c[1]); g.lineTo(d[0], d[1]); g.closePath();
    if (fill) { g.fillStyle = fill; g.fill(); } if (stroke) { g.strokeStyle = stroke; g.lineWidth = 1; g.stroke(); }
  }
  /* boîte posée en (x, y) : largeur w (axe x), profondeur d (axe y), hauteur h, base à z0. Renvoie de quoi dessiner sur ses faces. */
  function box(g, x, y, w, d, h, z0, col, o = {}) {
    const x0 = x - w / 2, x1 = x + w / 2, y0 = y - d / 2, y1 = y + d / 2, z1 = z0 + h, body = o.body || "#1e1e24";
    const sh = (c, a, b) => { const gr = g.createLinearGradient(0, a[1], 0, b[1]); gr.addColorStop(0, mix(c, "#ffffff", 0.1)); gr.addColorStop(1, mix(c, "#000000", 0.28)); return gr; };
    quad(g, P(x0, y1, z1), P(x1, y1, z1), P(x1, y1, z0), P(x0, y1, z0), sh(body, P(x1, y1, z1), P(x1, y1, z0)));                        // face gauche
    quad(g, P(x1, y1, z1), P(x1, y0, z1), P(x1, y0, z0), P(x1, y1, z0), sh(mix(body, "#000000", 0.3), P(x1, y1, z1), P(x1, y1, z0)));   // face droite
    quad(g, P(x0, y0, z1), P(x1, y0, z1), P(x1, y1, z1), P(x0, y1, z1), o.top || mix(body, "#ffffff", 0.13), rgba(col, o.edge ?? 0.6));   // dessus
    g.beginPath(); const a = P(x1, y1, z1), b = P(x1, y1, z0); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = rgba(col, (o.edge ?? 0.6) * 0.55); g.lineWidth = 1; g.stroke();
    return { L: (u, v) => P(x0 + u * w, y1, z0 + v * h), R: (u, v) => P(x1, y1 - u * d, z0 + v * h), T: (u, v) => P(x0 + u * w, y0 + v * d, z1) };
  }
  function led(g, p, col, on, s = 13) {
    g.fillStyle = on ? col : "rgba(255,255,255,.12)"; g.beginPath(); g.arc(p[0], p[1], 1.5, 0, TAU); g.fill();
    if (on) { g.globalCompositeOperation = "lighter"; g.drawImage(sprite(col), p[0] - s / 2, p[1] - s / 2, s, s); g.globalCompositeOperation = "source-over"; }
  }
  function ring(g, x, y, r, z, stroke, lw, fill) {      // cercle posé à plat
    const c = P(x, y, z); g.beginPath(); g.ellipse(c[0], c[1], r * T * 0.707, r * T * 0.3535, 0, 0, TAU);
    if (fill) { g.fillStyle = fill; g.fill(); } if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw || 1; g.stroke(); }
  }
  function glowAt(g, p, col, w, h, a) { g.globalCompositeOperation = "lighter"; g.globalAlpha *= a; g.drawImage(sprite(col), p[0] - w / 2, p[1] - h / 2, w, h); g.globalAlpha /= a; g.globalCompositeOperation = "source-over"; }
  function pad(g, x, y, r, col, hl) {                   // socle lumineux sous un appareil
    glowAt(g, P(x, y), col, r * T * 2.6, r * T * 1.3, hl ? 0.5 : 0.26);
    quad(g, P(x - r, y - r), P(x + r, y - r), P(x + r, y + r), P(x - r, y + r), rgba(col, hl ? 0.12 : 0.055), rgba(col, hl ? 0.95 : 0.45));
    const q = r + 0.16; quad(g, P(x - q, y - q), P(x + q, y - q), P(x + q, y + q), P(x - q, y + q), null, rgba(col, 0.13));
  }

  /* ---------- appareils d'une pièce ----------
     forme, largeur (axe x), profondeur (axe y), hauteur, puis 1 si l'écran est posé sur un clavier (portable) */
  const GAD = {
    tv: ["screen", 0.62, 0.06, 0.46], pc: ["screen", 0.5, 0.06, 0.34], laptop: ["screen", 0.44, 0.05, 0.28, 1], tablet: ["screen", 0.3, 0.04, 0.36], phone: ["screen", 0.17, 0.04, 0.3],
    ampli: ["block", 0.5, 0.34, 0.16], boitier: ["block", 0.26, 0.26, 0.07], console: ["block", 0.3, 0.22, 0.1], printer: ["block", 0.4, 0.32, 0.22], speaker: ["block", 0.2, 0.2, 0.34],
    plug: ["block", 0.16, 0.16, 0.12], sensor: ["block", 0.16, 0.16, 0.08], camera: ["block", 0.16, 0.2, 0.18], thermo: ["block", 0.2, 0.06, 0.2], vacuum: ["block", 0.3, 0.3, 0.07],
    bulb: ["bulb", 0.16, 0.16, 0.3],
  };
  /* un appareil : s = échelle, col = couleur de la pièce, z0 = hauteur du sol. Éteint et estompé s'il est hors ligne,
     allumé à la couleur du protocole quand il échange avec un serveur. Renvoie la hauteur de son sommet. */
  function gadget(g, d, x, y, s, col, t, z0) {
    const [shape, w0, d0, h0, kb] = GAD[d.ico] || GAD.plug, w = w0 * s, dp = d0 * s, h = h0 * s;
    const on = d.up && d.rate > 300 && d.flow, fc = on ? PROTO[d.flow.proto][0] : col, a0 = g.globalAlpha, pu = 0.5 + 0.5 * Math.sin(t * 4 + x * 3);
    let top = z0 + h;
    g.globalAlpha = a0 * (d.up ? 1 : 0.32);
    if (on) ring(g, x, y, (Math.max(w, dp) * 0.62 + 0.05 * s * pu), z0, rgba(fc, 0.75 - 0.4 * pu), 1.5);
    if (shape === "screen") {
      let zs = z0;
      if (kb) { box(g, x, y + 0.15 * s, w, 0.26 * s, 0.03 * s, z0, col, { edge: 0.35 }); zs = z0 + 0.03 * s; }
      else if (w0 > 0.4) { box(g, x, y, w * 0.42, 0.2 * s, 0.03 * s, z0, col, { edge: 0.25 }); box(g, x, y, 0.06 * s, 0.06 * s, 0.07 * s, z0 + 0.03 * s, col, { edge: 0.2 }); zs = z0 + 0.1 * s; }
      const f = box(g, x, y, w, dp, h, zs, col, { edge: d.up ? 0.7 : 0.3 });
      const gr = g.createLinearGradient(0, f.L(0, 1)[1], 0, f.L(1, 0)[1]); gr.addColorStop(0, rgba(fc, d.up ? (on ? 0.92 : 0.5) : 0.1)); gr.addColorStop(1, rgba(fc, d.up ? 0.2 : 0.04));
      quad(g, f.L(0.06, 0.08), f.L(0.94, 0.08), f.L(0.94, 0.92), f.L(0.06, 0.92), gr);
      if (on) glowAt(g, f.L(0.5, 0.5), fc, w * T * 1.5, h * ZU * 2.4, 0.3 + 0.3 * pu);
      top = zs + h;
    } else if (shape === "bulb") {
      const a = P(x, y, z0), b = P(x, y, top);
      g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = "rgba(255,255,255,.35)"; g.lineWidth = 1.2 * Math.sqrt(s); g.stroke();
      if (d.up) glowAt(g, b, "#FFD60A", 30 * s, 30 * s, 0.75);
      g.fillStyle = d.up ? "#FFF1B8" : "#3a3a40"; g.beginPath(); g.arc(b[0], b[1], 2.6 * Math.sqrt(s), 0, TAU); g.fill();
    } else {
      const f = box(g, x, y, w, dp, h, z0, col, { edge: d.up ? 0.7 : 0.3 });
      led(g, f.L(0.76, 0.5), on ? fc : "#30D158", !!d.up && (!on || Math.sin(t * 9 + x * 5) > -0.3), 8 + 3 * s);
      if (on) glowAt(g, P(x, y, top), fc, w * T * 1.9, w * T * 1.0, 0.3 + 0.3 * pu);
    }
    g.globalAlpha = a0;
    return top;
  }
  /* une pièce : dalle lumineuse, deux murets au fond, et ses appareils posés dessus */
  function roomDraw(g, n, x, y, k, t, hl) {
    const c = n.col, w = 2.4 * k, d = 1.5 * k, zt = 0.07 * k, wh = 0.4 * k, x0 = x - w / 2, x1 = x + w / 2, y0 = y - d / 2, y1 = y + d / 2, q = 0.16;
    glowAt(g, P(x, y), c, w * T * 1.2, w * T * 0.6, hl ? 0.5 : 0.24);
    quad(g, P(x0 - q, y0 - q), P(x1 + q, y0 - q), P(x1 + q, y1 + q), P(x0 - q, y1 + q), null, rgba(c, 0.13));
    box(g, x, y, w, d, zt, 0, c, { body: mix("#141418", c, 0.16), top: mix("#15151a", c, hl ? 0.2 : 0.1), edge: hl ? 0.95 : 0.55 });
    quad(g, P(x0, y0, zt), P(x1, y0, zt), P(x1, y0, zt + wh), P(x0, y0, zt + wh), rgba(c, 0.07), rgba(c, 0.3));
    quad(g, P(x0, y0, zt), P(x0, y1, zt), P(x0, y1, zt + wh), P(x0, y0, zt + wh), rgba(c, 0.045), rgba(c, 0.3));
    const m = n.devs.length, per = m > 4 ? Math.ceil(m / 2) : m, rows = Math.ceil(m / per);
    n.devs.map((dv, i) => {
      const r = Math.floor(i / per), cnt = Math.min(per, m - r * per), j = i - r * per, sp = Math.min(0.62 * k, (w - 0.7 * k) / Math.max(1, cnt - 1));
      return [dv, x + (j - (cnt - 1) / 2) * sp, y + (rows === 1 ? 0.08 * k : (r - 0.5) * 0.62 * k)];
    }).sort((a, b) => a[1] + a[2] - b[1] - b[2]).forEach(([dv, px, py]) => gadget(g, dv, px, py, k, c, t, zt));
  }

  /* ---------- machines : k = échelle, act = activité réseau (0–1), t = temps ---------- */
  function device(g, n, x, y, k, t, hl) {
    if (n.kind === "room") return roomDraw(g, n, x, y, k * RK, t, hl);
    const c = n.col, act = clamp(inten(n.rate) / 5, 0.12, 1), blink = (i, sp) => Math.sin(t * (2 + sp * 9 * act) + i * 2.4) > 0.2 - act * 0.6;
    pad(g, x, y, (n.kind === "nas" ? 1.2 : n.kind === "rack" ? 0.95 : 0.82) * k, c, hl);
    if (n.kind === "rack") {
      const f = box(g, x, y, 1.25 * k, 1.25 * k, 2.2 * k, 0, c);
      for (let i = 0; i < 6; i++) { const v = 0.08 + i * 0.15; quad(g, f.L(0.1, v), f.L(0.9, v), f.L(0.9, v + 0.1), f.L(0.1, v + 0.1), "#0b0b0e", "rgba(255,255,255,.07)");
        led(g, f.L(0.78, v + 0.05), i % 3 ? c : "#30D158", blink(i, 1)); led(g, f.L(0.66, v + 0.05), c, blink(i + 7, 0.6), 9);
        g.beginPath(); const a = f.R(0.15, v + 0.05), b = f.R(0.85, v + 0.05); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = "rgba(255,255,255,.07)"; g.stroke(); }
    } else if (n.kind === "nas") {
      const f = box(g, x, y, 1.9 * k, 1.3 * k, 1.25 * k, 0, c);
      for (let i = 0; i < 5; i++) { const u = 0.07 + i * 0.178; quad(g, f.L(u, 0.2), f.L(u + 0.13, 0.2), f.L(u + 0.13, 0.86), f.L(u, 0.86), "#0b0b0e", rgba(c, 0.4)); led(g, f.L(u + 0.065, 0.1), i === 3 ? "#30D158" : c, blink(i, 1.2)); }
      for (let i = 0; i < 4; i++) { const a = f.R(0.2, 0.3 + i * 0.13), b = f.R(0.8, 0.3 + i * 0.13); g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = "rgba(255,255,255,.08)"; g.stroke(); }
      led(g, f.R(0.5, 0.86), "#30D158", true, 10);
    } else if (n.kind === "router") {
      for (let j = 0; j < 2; j++) { const fr = (t * 0.35 + j / 2) % 1; ring(g, x, y, 0.5 + fr * 1.5 * k, 0, rgba(c, (1 - fr) * 0.3), 1.2); }
      const f = box(g, x, y, 1.5 * k, 1.1 * k, 0.36 * k, 0, c);
      for (let i = 0; i < 5; i++) led(g, f.L(0.18 + i * 0.16, 0.5), i === 4 ? "#30D158" : c, blink(i, 1), 10);
      for (const sx of [-0.55, 0.55]) { const a = P(x + sx * k, y - 0.35 * k, 0.36 * k), b = P(x + sx * 1.15 * k, y - 0.42 * k, 1.5 * k);
        g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = mix("#2c2c34", c, 0.45); g.lineWidth = 2.5; g.lineCap = "round"; g.stroke(); led(g, b, c, true, 16); }
    } else if (n.kind === "mini") {
      const f = box(g, x, y, 1.05 * k, 1.05 * k, 0.8 * k, 0, c), pu = 0.5 + 0.5 * Math.sin(t * 2.2);
      ring(g, x, y, 0.3 * k, 0.8 * k, rgba(c, 0.55 + 0.4 * pu), 2); glowAt(g, P(x, y, 0.8 * k), c, 60 * k, 30 * k, 0.35 + 0.4 * pu);
      quad(g, f.L(0.15, 0.3), f.L(0.7, 0.3), f.L(0.7, 0.42), f.L(0.15, 0.42), "#0b0b0e"); led(g, f.L(0.84, 0.36), c, blink(1, 1));
      for (let i = 0; i < 3; i++) { const a = f.R(0.2, 0.35 + i * 0.16), b = f.R(0.8, 0.35 + i * 0.16); g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = "rgba(255,255,255,.08)"; g.lineWidth = 1; g.stroke(); }
    } else if (n.kind === "house") {
      const w = 1.05 * k, h = 0.62 * k, r = 0.48 * k, x0 = x - w / 2, x1 = x + w / 2, y0 = y - w / 2, y1 = y + w / 2;
      const f = box(g, x, y, w, w, h, 0, c);
      quad(g, P(x0, y0, h), P(x1, y0, h), P(x1, y, h + r), P(x0, y, h + r), "#17171c", rgba(c, 0.3));
      quad(g, P(x0, y1, h), P(x1, y1, h), P(x1, y, h + r), P(x0, y, h + r), mix("#24242b", c, 0.16), rgba(c, 0.6));
      g.beginPath(); const a = P(x1, y1, h), b = P(x1, y0, h), d = P(x1, y, h + r); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.lineTo(d[0], d[1]); g.closePath(); g.fillStyle = "#141418"; g.fill(); g.strokeStyle = rgba(c, 0.4); g.stroke();
      quad(g, f.L(0.56, 0.3), f.L(0.84, 0.3), f.L(0.84, 0.74), f.L(0.56, 0.74), rgba(c, 0.85)); glowAt(g, f.L(0.7, 0.5), c, 50 * k, 40 * k, 0.6);
      quad(g, f.L(0.18, 0), f.L(0.4, 0), f.L(0.4, 0.62), f.L(0.18, 0.62), "#0b0b0e", rgba(c, 0.3));
    } else if (n.kind === "globe") {
      const cc = P(x, y, 1.75 * k), R = 0.3 * T * k, b0 = P(x, y, 0);
      ring(g, x, y, 0.55 * k, 0, rgba(c, 0.5), 1.2, rgba(c, 0.06));
      g.globalCompositeOperation = "lighter"; const gr = g.createLinearGradient(0, b0[1], 0, cc[1]); gr.addColorStop(0, rgba(c, 0.16)); gr.addColorStop(1, rgba(c, 0));
      g.beginPath(); g.moveTo(b0[0] - 0.39 * T * k, b0[1]); g.lineTo(b0[0] + 0.39 * T * k, b0[1]); g.lineTo(cc[0] + R * 0.8, cc[1]); g.lineTo(cc[0] - R * 0.8, cc[1]); g.closePath(); g.fillStyle = gr; g.fill();
      g.globalCompositeOperation = "source-over"; glowAt(g, cc, "#64D2FF", R * 4.4, R * 4.4, 0.35);
      g.beginPath(); g.arc(cc[0], cc[1], R, 0, TAU); g.fillStyle = "rgba(14,16,22,.9)"; g.fill(); g.strokeStyle = rgba("#d1e9ff", 0.9); g.lineWidth = 1.4; g.stroke();
      g.lineWidth = 1; g.strokeStyle = rgba("#9fd0ff", 0.5);
      for (let j = 0; j < 3; j++) { g.beginPath(); g.ellipse(cc[0], cc[1], Math.max(0.5, R * Math.abs(Math.cos(t * 0.5 + j * Math.PI / 3))), R, 0, 0, TAU); g.stroke(); }
      for (const q of [-0.5, 0, 0.5]) { g.beginPath(); g.ellipse(cc[0], cc[1] + q * R, R * Math.sqrt(1 - q * q), R * 0.2 * Math.sqrt(1 - q * q), 0, 0, TAU); g.stroke(); }
    } else if (n.kind === "cloud") {
      const fl = 0.75 * k + 0.07 * Math.sin(t * 1.3);
      ring(g, x, y, 0.5 * k, 0, rgba(c, 0.45), 1); g.setLineDash([2, 5]); g.beginPath(); const a = P(x, y, 0), b = P(x, y, fl); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = rgba(c, 0.5); g.stroke(); g.setLineDash([]);
      const f = box(g, x, y, 0.85 * k, 0.85 * k, 1.1 * k, fl, c);
      for (let i = 0; i < 4; i++) { const v = 0.12 + i * 0.21; quad(g, f.L(0.12, v), f.L(0.88, v), f.L(0.88, v + 0.13), f.L(0.12, v + 0.13), "#0b0b0e"); led(g, f.L(0.74, v + 0.065), c, blink(i, 0.8), 10); }
    } else if (n.kind === "phone") {
      let f = box(g, x - 0.38 * k, y + 0.1 * k, 0.34 * k, 0.07 * k, 0.66 * k, 0, c); quad(g, f.L(0.1, 0.08), f.L(0.9, 0.08), f.L(0.9, 0.92), f.L(0.1, 0.92), rgba(c, 0.6)); glowAt(g, f.L(0.5, 0.5), c, 40 * k, 60 * k, 0.4);
      box(g, x + 0.32 * k, y + 0.22 * k, 0.8 * k, 0.55 * k, 0.05 * k, 0, c, { edge: 0.4 });
      f = box(g, x + 0.32 * k, y - 0.06 * k, 0.8 * k, 0.06 * k, 0.5 * k, 0.05 * k, c); quad(g, f.L(0.06, 0.1), f.L(0.94, 0.1), f.L(0.94, 0.9), f.L(0.06, 0.9), rgba(c, 0.45));
    }
  }
  function label(g, x, y, l1, l2, col, big) {
    g.font = `600 ${big ? 17 : 13}px ${SANS}`; const w1 = g.measureText(l1).width; g.font = `500 ${big ? 12 : 11.5}px ${MONO}`; const w2 = l2 ? g.measureText(l2).width : 0;
    const w = Math.max(w1, w2) + 22, h = l2 ? (big ? 48 : 40) : 24;
    rr(g, x - w / 2, y - h, w, h, 10); g.fillStyle = "rgba(11,11,14,.8)"; g.fill(); g.strokeStyle = rgba(col, 0.5); g.lineWidth = 1; g.stroke();
    g.textAlign = "center"; g.textBaseline = "alphabetic";
    g.font = `600 ${big ? 17 : 13}px ${SANS}`; g.fillStyle = "#f5f5f7"; g.fillText(l1, x, y - h + (big ? 21 : 17));
    if (l2) { g.font = `500 ${big ? 12 : 11.5}px ${MONO}`; g.fillStyle = "#c7c7cc"; g.fillText(l2, x, y - (big ? 10 : 8)); }
  }
  /* seconde ligne d'une étiquette : débit, puis CPU (serveurs) ou présence (pièces) ; avec le calque latence, le temps de réponse */
  const lat = (n) => (n.msNow == null ? "point de mesure" : msTxt(n.msNow) + (n.lossNow >= 0.5 ? ` · ${Math.round(n.lossNow)} % perdus` : ""));
  function sub2(n) {
    const a = [];
    if (n.kind === "room") a.push(`${n.nUp}/${n.devs.length} présents`);
    if (n.rate > 300) a.push((n.kind === "room" ? "≈ " : "") + fmtRate(n.rate)); else if (n.kind !== "room" && !LAYERS.lat) a.push(n.sub);
    if (LAYERS.lat) a.push(lat(n)); else if (n.host) a.push(`CPU ${Math.round(n.cpuNow)} %`);
    return a.join(" · ");
  }
  const edgeCol = (n) => (LAYERS.lat && n.msNow != null ? latCol(n.msNow, n.lossNow) : n.col);
  function bar(g, x, y, s, f, t, alert) {                       // une application : hauteur = débit, couleur = protocole
    const pc = PROTO[f.proto][0], on = f.rate > 300, h = on ? 0.14 + 0.44 * inten(f.rate) : 0.07, hot = alert && on && f.usage > 0.6;
    const col = pc;
    if (hot) { const hc = heatCol(f.usage), pu = 0.5 + 0.5 * Math.sin(t * 5); ring(g, x, y, s * (0.95 + 0.25 * pu), 0, rgba(hc, 0.9 - 0.5 * pu), 2); glowAt(g, P(x, y), hc, T * s * 4, T * s * 2, 0.5); }
    box(g, x, y, s, s, h, 0, col, { body: mix("#1a1a20", col, on ? 0.62 : 0.1), top: on ? mix(col, "#ffffff", 0.3) : mix("#1a1a20", col, 0.16), edge: on ? 0.9 : 0.22 });
    if (on) glowAt(g, P(x, y, h), col, T * s * 2.6, T * s * 1.5, 0.55);
    return h;
  }
  function gridFloor(g) {
    g.lineWidth = 1;
    for (let i = -6; i <= 26; i++) {
      g.strokeStyle = `rgba(255,255,255,${i % 4 ? 0.028 : 0.055})`;
      let a = P(i, -6), b = P(i, 26); g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
      a = P(-6, i); b = P(26, i); g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.stroke();
    }
    const v = g.createRadialGradient(W / 2, H * 0.5, 180, W / 2, H * 0.5, 860); v.addColorStop(0, "rgba(6,6,8,0)"); v.addColorStop(1, "rgba(6,6,8,.96)");
    g.fillStyle = v; g.fillRect(-300, -200, W + 600, H + 400);
  }
  function line(g, L, w, col, rate, sg, t, a, hot, usage, dash) {
    g.lineCap = "round"; g.lineJoin = "round";
    if (hot) { g.save(); g.globalAlpha = a * (0.35 + 0.2 * Math.sin(t * 5)); g.shadowColor = heatCol(usage); g.shadowBlur = 20; trace(g, L); g.strokeStyle = heatCol(usage); g.lineWidth = w + 5; g.stroke(); g.restore(); }
    g.globalCompositeOperation = "lighter"; g.globalAlpha = a * 0.6; trace(g, L); g.strokeStyle = rgba(col, 0.13); g.lineWidth = w + 11; g.stroke();
    g.globalCompositeOperation = "source-over"; g.globalAlpha = a;
    if (dash) { g.setLineDash(dash); g.lineCap = "butt"; }
    trace(g, L); g.strokeStyle = rgba(col, 0.55); g.lineWidth = Math.max(1.3, w * 0.85); g.stroke();
    g.lineCap = "round"; g.setLineDash([4, 15]); g.lineDashOffset = -sg * t * (36 + 26 * inten(rate));
    trace(g, L); g.strokeStyle = rgba(mix(col, "#ffffff", 0.45), 0.9); g.lineWidth = Math.max(1, w * 0.4); g.stroke(); g.setLineDash([]);
  }
  function idle(g, L, a, dash) { g.globalAlpha = a; g.setLineDash(dash || []); trace(g, L); g.strokeStyle = "rgba(255,255,255,.13)"; g.lineWidth = 1; g.stroke(); g.setLineDash([]); }
  const EST = [9, 6];                                     // tirets d'une piste dont le débit est estimé

  /* ---------- vue d'ensemble ---------- */
  function overCam(V) { cam(OVER[0], OVER[1] - (V.mx - W / 2) * 0.012, OVER[2] - (V.my - H / 2) * 0.012); }
  function buildOver() {
    LN.clear();
    EDGES.forEach((e) => {
      const r = ROUTE[e.key];
      if (!r) { const A = NODES[e.a], B = NODES[e.b]; LN.set(e.key + "|", arc(GP[e.a], TOPZ[A.kind], GP[e.b], TOPZ[B.kind], 1.9)); return; }
      LN.set(e.key + "|", floor(r));
      for (const s of e.strands) LN.set(e.key + "|" + s.proto, floor(offs(r, s.off / (T * 0.5))));
    });
  }
  const lineOf = (e, proto) => LN.get(e.key + "|" + proto) || LN.get(e.key + "|");
  const scOver = {
    visible: () => true, segs: (f) => f.edges.length, len: (f, s) => lineOf(f.edges[s], f.proto).len, usage: (f, s) => f.edges[s].usage,
    point(f, s, d) { const e = f.edges[s], L = lineOf(e, f.proto); return along(L, e.a === f.path[s] ? d : L.len - d); },
  };
  /* calque « destinations Internet » : une étiquette par pays à gauche du globe, reliée à lui par un fil où circule un point */
  function dests(g, t) {
    const c = P(GP.internet[0], GP.internet[1], 1.75), R = 0.3 * T;
    DESTS.forEach((d, i) => {
      const f = d.flow, n = Math.round(sv(d.conns)), on = n > 0, col = f ? PROTO[f.proto][0] : "#AEAEB2";
      const x = c[0] - 252, y = c[1] - 52 + i * 29;
      g.globalAlpha = on ? 1 : 0.4;
      const w = pill(g, x, y, `${d.pays} · ${d.quoi} · ${on ? nfr(n, 0) + " connexion" + (n > 1 ? "s" : "") : "aucune connexion"}`, { size: 11.5, dot: col, border: rgba(col, on ? 0.6 : 0.25) });
      const ax = x + w / 2 + 3, an = Math.atan2(y - c[1], ax - c[0]), bx = c[0] + Math.cos(an) * (R + 3), by = c[1] + Math.sin(an) * (R + 3), mx = (ax + bx) / 2;
      g.beginPath(); g.moveTo(ax, y); g.quadraticCurveTo(mx, y, bx, by); g.strokeStyle = rgba(col, on ? 0.55 : 0.2); g.lineWidth = 1.2; g.stroke();
      if (on && f) {
        const out = f.path[f.path.length - 1] === "internet", u0 = (t * 0.45 + i * 0.37) % 1, u = out ? u0 : 1 - u0;     // sortant : du globe vers le pays
        const px = (1 - u) * (1 - u) * bx + 2 * u * (1 - u) * mx + u * u * ax, py = (1 - u) * (1 - u) * by + 2 * u * (1 - u) * y + u * u * y;
        g.globalCompositeOperation = "lighter"; g.drawImage(sprite(col), px - 7, py - 7, 14, 14); g.globalCompositeOperation = "source-over";
      }
    });
    g.globalAlpha = 1;
  }
  function drawOver(g, V, t, pass) {
    overCam(V); buildOver();
    const hov = V.hover, dimE = (e) => (hov ? e.a !== hov && e.b !== hov : V.hoverFlow ? !e.flows.includes(V.hoverFlow) : false);
    gridFloor(g);
    EDGES.forEach((e) => {                                // pistes au sol
      if (!ROUTE[e.key]) return;
      const a = dimE(e) ? 0.13 : 1, live = e.strands.filter((s) => s.w > 0);
      if (!live.length) return idle(g, LN.get(e.key + "|"), a, e.est ? EST : null);
      for (const s of live) { const f = s.top; line(g, LN.get(e.key + "|" + s.proto), s.w, PROTO[s.proto][0], s.rate, f.path.indexOf(e.a) < f.path.indexOf(e.b) ? 1 : -1, t, a, e.usage > 0.6, e.usage, e.est ? EST : null); }
    });
    g.globalAlpha = 1;
    const items = [];                                    // machines, pièces et barres, du fond vers l'avant
    for (const id in GP) items.push({ z: GP[id][0] + GP[id][1], draw: () => { g.globalAlpha = hov && hov !== id && !FLOWS.some((f) => f.path.includes(hov) && f.path.includes(id)) ? 0.35 : 1; device(g, NODES[id], GP[id][0], GP[id][1], 1, t, hov === id); } });
    const tags = [];
    for (const id in DOCK) {
      const [[bx, by], [sx, sy]] = DOCK[id], fl = FLOWS.filter((f) => f.host === id).sort((a, b) => b.r[SIM.scen] - a.r[SIM.scen] || a.id - b.id).slice(0, 4);
      fl.forEach((f, i) => { const x = bx + sx * i, y = by + sy * i;
        items.push({ z: x + y, draw: () => { g.globalAlpha = (hov && hov !== id) || (V.hoverFlow && V.hoverFlow !== f) ? 0.3 : 1; const h = bar(g, x, y, 0.36, f, t); if (f === fl[0] && f.rate > 300) tags.push([P(x, y, h), f, g.globalAlpha]); } }); });
    }
    items.sort((a, b) => a.z - b.z).forEach((it) => it.draw());
    EDGES.forEach((e) => {                                // arches Tailscale, au-dessus de tout
      if (ROUTE[e.key]) return;
      const L = LN.get(e.key + "|"), a = dimE(e) ? 0.13 : 1, f = e.top;
      if (e.rate < 300) return idle(g, L, a, [2, 6]);
      line(g, L, strandW(e.rate), PROTO.tailscale[0], e.rate, f.path.indexOf(e.a) < f.path.indexOf(e.b) ? 1 : -1, t, a, false, 0, [1, 7]);
    });
    g.globalAlpha = 1;
    pass(scOver);
    for (const id in GP) {                               // étiquettes
      const n = NODES[id], p = P(GP[id][0], GP[id][1], TOPZ[n.kind]), o = LABEL_OFF[id] || [0, 0];
      g.globalAlpha = hov && hov !== id ? 0.5 : 1;
      label(g, p[0] + o[0], p[1] - 12 + o[1], n.label, sub2(n), edgeCol(n));
    }
    for (const [p, f, a] of tags) { g.globalAlpha = a; pill(g, p[0], p[1] - 16, `${f.app} · ${rateTxt(f)}`, { size: 11, dot: PROTO[f.proto][0], border: rgba(PROTO[f.proto][0], 0.6) }); }
    EDGES.forEach((e) => {                                // sur chaque lien : l'application la plus bavarde ; lien chargé : le pourcentage
      const L = LN.get(e.key + "|"), hot = e.usage > 0.6, mine = hov && (e.a === hov || e.b === hov);
      if (e.rate < 300 || !(hot || mine) || (!hot && L.len < 130)) return;
      const [x, y] = along(L, L.len * (PILL_T[e.key] ?? 0.5)), pc = PROTO[e.top.proto][0];
      g.globalAlpha = dimE(e) ? 0.15 : 1;
      if (hot) pill(g, x, y - 20, `${e.top.app} · ${Math.round(e.usage * 100)} % ${heatWord(e.usage)}`, { size: 11.5, weight: 600, border: heatCol(e.usage), col: "#fff", dot: pc });
      else pill(g, x, y - 16, `${e.top.app} · ${e.est ? "≈ " : ""}${fmtRate(e.rate)}`, { size: 11.5, dot: pc, border: rgba(pc, 0.55) });
    });
    g.globalAlpha = 1;
    if (LAYERS.dest) dests(g, t);
  }

  /* ---------- focus ---------- */
  const F0 = [4, 5], BACK = 1.4, FRONT = 8.6;
  const barX = (i) => 6 + i * 0.95;                                         // machine : une barre par application
  const slotX = (i, m) => 6.2 + i * Math.min(1.5, 6.6 / Math.max(1, m - 1));  // pièce : un emplacement par appareil
  function peerPos(side, k, m) { const a = side === "right" ? 7 : 6; return [m === 1 ? a + 2.75 : a + k * (5.5 / (m - 1)), side === "right" ? BACK : FRONT]; }
  function buildFocus() {
    FL = []; segs = {};
    const lane = { left: 0, right: 0 }, arr = {}, dv = model.devs;
    model.rows.forEach((r, i) => {
      const list = [], bx = dv ? slotX(Math.max(0, dv.findIndex((d) => d.id === r.f.dev)), dv.length) : barX(i);
      for (const s of ["left", "right"]) {
        const pid = r[s]; if (!pid) continue;
        const ids = model[s], [px, py] = peerPos(s, ids.indexOf(pid), ids.length), j = lane[s]++, o = ((arr[s + pid] = (arr[s + pid] || 0) + 1) - 1) * 0.2;
        const ly = s === "right" ? 3.55 - j * 0.24 : 6.45 + j * 0.24;
        const L = floor([[bx, F0[1]], [bx, ly], [px + o, ly], [px + o, py]]);
        const it = { L, f: r.f, pid }; FL.push(it); list.push(it);
      }
      const f = r.f, first = f.path[0];
      if (list.length === 2) segs[f.id] = first === "internet" ? [{ it: list[1], rev: 1 }, { it: list[0], rev: 0 }] : [{ it: list[0], rev: 1 }, { it: list[1], rev: 0 }];
      else if (list.length) segs[f.id] = [{ it: list[0], rev: first !== focus }];
    });
  }
  const scFocus = {
    visible: (f) => !!segs[f.id], segs: (f) => segs[f.id].length, len: (f, s) => segs[f.id][s].it.L.len, usage: (f) => f.usage,
    point(f, s, d) { const q = segs[f.id][s], L = q.it.L; return along(L, q.rev ? L.len - d : d); },
  };
  /* point d'accès au réseau de la pièce : un voyant par appareil, vert s'il est présent */
  function hub(g, n, t) {
    const c = n.col; pad(g, F0[0], F0[1], 0.78, c, true);
    for (let j = 0; j < 2; j++) { const fr = (t * 0.4 + j / 2) % 1; ring(g, F0[0], F0[1], 0.4 + fr * 0.75, 0.2, rgba(c, (1 - fr) * 0.45), 1.3); }
    const f = box(g, F0[0], F0[1], 0.9, 0.7, 0.2, 0, c);
    n.devs.forEach((d, i) => led(g, f.L(0.14 + i * (0.72 / Math.max(1, n.devs.length - 1)), 0.5), d.up ? "#30D158" : c, !!d.up, 10));
  }
  function drawFocus(g, V, t, pass) {
    cam(136, 388 - (V.mx - W / 2) * 0.012, 14 - (V.my - H / 2) * 0.012);
    buildFocus();
    const n = NODES[focus], hov = V.hover, dv = model.devs;
    gridFloor(g);
    quad(g, P(2.5, 3.75), P(14, 3.75), P(14, 6.25), P(2.5, 6.25), rgba(n.col, dv ? 0.06 : 0.04), rgba(n.col, 0.3));     // la carte de la machine, ou le sol de la pièce
    if (dv) {                                                                                                          // murets du fond de la pièce
      quad(g, P(2.5, 3.75), P(14, 3.75), P(14, 3.75, 0.5), P(2.5, 3.75, 0.5), rgba(n.col, 0.05), rgba(n.col, 0.22));
      quad(g, P(2.5, 3.75), P(2.5, 6.25), P(2.5, 6.25, 0.5), P(2.5, 3.75, 0.5), rgba(n.col, 0.035), rgba(n.col, 0.22));
    }
    for (const it of FL) {
      const f = it.f, w = strandW(f.rate), a = V.hoverFlow && V.hoverFlow !== f ? 0.13 : 1, q = segs[f.id].find((s) => s.it === it);
      if (w <= 0) idle(g, it.L, a, [2, 6]); else line(g, it.L, w, PROTO[f.proto][0], f.rate, q.rev ? -1 : 1, t, a, f.usage > 0.6, f.usage, f.est ? EST : null);
    }
    g.globalAlpha = 1;
    const items = [], tags = [];
    if (dv) {
      items.push({ z: F0[0] + F0[1], draw: () => { g.globalAlpha = 1; hub(g, n, t); } });
      dv.forEach((d, i) => { const x = slotX(i, dv.length);
        items.push({ z: x + F0[1], draw: () => { g.globalAlpha = V.hoverFlow && V.hoverFlow !== d.flow ? 0.35 : 1; const top = gadget(g, d, x, F0[1], 2, n.col, t, 0); tags.push([x, top, d, g.globalAlpha]); } }); });
    } else {
      items.push({ z: F0[0] + F0[1], draw: () => device(g, n, F0[0], F0[1], 1.55, t, true) });
      model.rows.forEach((r, i) => items.push({ z: barX(i) + F0[1], draw: () => { g.globalAlpha = V.hoverFlow && V.hoverFlow !== r.f ? 0.3 : 1; const h = bar(g, barX(i), F0[1], 0.46, r.f, t, true); tags.push([P(barX(i), F0[1], h), r.f, g.globalAlpha]); } }));
    }
    const peers = [];
    for (const s of ["left", "right"]) model[s].forEach((pid, k) => { const [px, py] = peerPos(s, k, model[s].length); peers.push([pid, px, py]); items.push({ z: px + py, draw: () => { g.globalAlpha = 1; device(g, NODES[pid], px, py, 0.85, t, hov === pid); } }); });
    items.sort((a, b) => a.z - b.z).forEach((it) => it.draw());
    g.globalAlpha = 1;
    pass(scFocus);
    for (const [pid, px, py] of peers) { const m = NODES[pid], p = P(px, py, TOPZ[m.kind] * 0.85); label(g, p[0], p[1] - 10, m.label, LAYERS.lat ? lat(m) : null, edgeCol(m)); }
    if (dv) {
      const p = P(F0[0] - 0.6, F0[1] + 0.6, 1.25), step = slotX(1, dv.length) - slotX(0, dv.length);
      const zl = Math.max(1.32, Math.max(...tags.map((q) => q[1])) + step * 0.6 + 0.08);    // assez haut pour ne masquer aucun appareil voisin
      const gh = floor([[F0[0], F0[1] - 0.4], [F0[0], BACK]]), ge = gh.pts[1];             // ce qui part droit vers Internet : on ne le voit pas
      idle(g, gh, 0.9, [2, 6]); g.globalAlpha = 1;
      pill(g, ge[0], ge[1] - 14, "direct vers Internet · non mesuré", { size: 11, col: "#98989f", border: "rgba(255,255,255,.2)" });
      label(g, p[0], p[1] - 14, n.label, `${n.nUp} présents sur ${n.devs.length}${n.rate > 300 ? " · ≈ " + fmtRate(n.rate) : ""}`, n.col, true);
      for (const [x, top, d, a] of tags) {              // une étiquette par appareil, toutes à la même hauteur, reliée à l'appareil par un fil
        const on = d.up && d.rate > 300 && d.flow, col = !d.up ? "#636366" : on ? PROTO[d.flow.proto][0] : n.col, q = P(x, F0[1], zl), b = P(x, F0[1], top);
        g.globalAlpha = a;
        g.beginPath(); g.moveTo(b[0], b[1] - 3); g.lineTo(q[0], q[1] - 12); g.strokeStyle = rgba(col, 0.45); g.lineWidth = 1; g.stroke();
        let l2 = (d.wifi ? "Wi-Fi · " : "filaire · ") + (!d.up ? "hors ligne" : on ? `${d.flow.app} ≈ ${fmtRate(d.rate)}` : "au repos");
        if (LAYERS.lat && d.up) l2 += " · " + msTxt(d.ms);
        label(g, q[0], q[1] - 12, d.name, l2, col);
      }
    } else {
      const p = P(F0[0], F0[1], TOPZ[n.kind] * 1.55), l2 = n.host ? `${n.sub} · CPU ${Math.round(n.cpuNow)} %` : n.sub;
      label(g, p[0], p[1] - 14, n.label, LAYERS.lat ? `${l2} · ${lat(n)}` : l2, edgeCol(n), true);
      for (const [q, f, a] of tags) {
        g.globalAlpha = a; const hot = f.rate > 300 && f.usage > 0.6;
        pill(g, q[0], q[1] - 15, f.rate > 300 ? `${f.app} · ${rateTxt(f)}` : f.app, { size: 11, dot: PROTO[f.proto][0], border: hot ? heatCol(f.usage) : rgba(PROTO[f.proto][0], 0.55), col: f.rate > 300 ? "#f5f5f7" : "#98989f" });
      }
    }
    g.globalAlpha = 1;
    FOCUS_PICK = peers.map(([pid, px, py]) => [pid, P(px, py, TOPZ[NODES[pid].kind] * 0.4), NODES[pid].kind === "room" ? 60 : 44]);
  }
  let FOCUS_PICK = [];

  /* ---------- particules : traits de lumière ---------- */
  function particles(g, V, sc, dt) {
    partStep(dt, sc);
    const tags = [];
    g.globalCompositeOperation = "lighter"; g.lineCap = "round";
    for (const p of PART.list) {
      const f = p.f, L = sc.len(f, p.seg), n = sc.segs(f), col = PROTO[f.proto][0];
      const [x, y] = sc.point(f, p.seg, p.d), [bx, by] = sc.point(f, p.seg, Math.max(0, p.d - (p.tag ? 34 : 15)));
      let a = (V.hoverFlow ? V.hoverFlow === f : !V.hover || focus || f.path.includes(V.hover)) ? 1 : 0.1;
      if (p.seg === 0) a *= Math.min(1, p.d / 24); if (p.seg === n - 1) a *= Math.min(1, (L - p.d) / 24);
      const s = p.tag ? 36 : p.big ? 22 : 13 + inten(f.rate) * 1.4;
      g.globalAlpha = a * 0.7; g.strokeStyle = col; g.lineWidth = p.tag ? 3.5 : 2; g.beginPath(); g.moveTo(bx, by); g.lineTo(x, y); g.stroke();
      g.globalAlpha = a; g.drawImage(sprite(col), x - s / 2, y - s / 2, s, s); g.drawImage(sprite("#ffffff"), x - s * 0.16, y - s * 0.16, s * 0.32, s * 0.32);
      if (p.tag) tags.push([x, y, f, a]);
    }
    g.globalCompositeOperation = "source-over";
    for (const [x, y, f, a] of tags) { g.globalAlpha = a; pill(g, x, y - 24, f.app, { size: 11.5, weight: 600, border: PROTO[f.proto][0], bg: rgba(mix("#101013", PROTO[f.proto][0], 0.25), 0.95) }); }
    g.globalAlpha = 1;
  }

  /* ---------- transitions : fondu et zoom entre deux scènes ---------- */
  function init() { focus = null; model = null; tr = 1; prevFocus = null; }
  function setFocus(id) {
    if (focus === null && id) { cam(...OVER); pivot = P(GP[id][0], GP[id][1], 0.6); }
    prevFocus = focus; focus = id; model = id ? focusModel(id) : null; tr = 0; partReset();
  }
  function scene(g, V, t, dt, which, live) {
    const pass = (sc) => (live ? particles(g, V, sc, dt) : null);
    if (which) { const keep = [focus, model]; focus = which.id; model = which.model; drawFocus(g, V, t, pass); [focus, model] = keep; } else drawOver(g, V, t, pass);
  }
  let old = null;                                         // scène quittée, gardée le temps du fondu
  function draw(g, V, dt, t) {
    const cur = focus ? { id: focus, model } : null;
    if (tr >= 1) { old = cur; return scene(g, V, t, dt, cur, true); }
    tr = Math.min(1, tr + dt / 0.75);
    const cv = g.canvas; if (!buf) buf = document.createElement("canvas");
    if (buf.width !== cv.width || buf.height !== cv.height) { buf.width = cv.width; buf.height = cv.height; }
    const b = buf.getContext("2d"), m = g.getTransform(), e = ease(tr);
    const comp = (which, a, zoom, live) => {
      if (a < 0.01) return;
      b.setTransform(1, 0, 0, 1, 0, 0); b.globalAlpha = 1; b.globalCompositeOperation = "source-over"; b.clearRect(0, 0, buf.width, buf.height); b.setTransform(m);
      scene(b, V, t, dt, which, live);
      const px = m.a * pivot[0] + m.e, py = m.d * pivot[1] + m.f;
      g.save(); g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = a; g.translate(px, py); g.scale(zoom, zoom); g.translate(-px, -py); g.drawImage(buf, 0, 0); g.restore();
    };
    const into = !!cur && !old, out = !cur;                // on entre dans une machine, ou on en sort
    comp(old, 1 - smooth(0, 0.55, tr), into ? 1 + 0.9 * e : out ? 1 - 0.12 * e : 1, false);
    comp(cur, smooth(0.4, 1, tr), into ? 0.82 + 0.18 * e : out ? 1.5 - 0.5 * e : 1, tr > 0.5);
    if (tr >= 1) old = cur;
  }
  function pick(x, y) {
    let hit = null, best = 1e9;
    if (focus) { for (const [id, p, r] of FOCUS_PICK) { const d = Math.hypot(x - p[0], y - p[1]); if (d < r && d < best) { best = d; hit = id; } } return hit; }
    for (const id in GP) {
      const n = NODES[id], room = n.kind === "room", p = P(GP[id][0], GP[id][1], TOPZ[n.kind] * 0.45);
      const d = Math.hypot(x - p[0], (y - p[1]) * (room ? 1.7 : 0.8)); if (d < (room ? 96 : 58) && d < best) { best = d; hit = id; }
    }
    return hit;
  }
  return { init, setFocus, draw, pick, get focus() { return focus; } };
})();
