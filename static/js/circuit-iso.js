/* InfraDash — Flux live, circuit en relief : le dessin de la vue d'ensemble, du focus sur une machine et du focus sur une
   pièce (`CX.Iso`).
   Porté de la maquette validée (docs/superpowers/specs/2026-12-11-flux-live-maquette/iso.js) : projection isométrique,
   briques 3D, objets des machines, pistes au sol et arches Tailscale, barres des applications, étiquettes, paquets.
   Chaque machine est un petit objet posé sur le plateau (le switch : boîtier plat à 16 voyants, un par port ; le
   répéteur : petite borne Wi-Fi) ; les appareils de la maison sont rangés par îlots (pièces ou
   familles), six au plus, chacun sur sa dalle ; chaque piste se décompose en brins (un par protocole,
   épaisseur = débit, tirets si le débit est estimé) ; le socle d'un serveur passe à l'orange ou au rouge quand son port
   est chargé ou saturé. N'ajoute aucun nom global : `CX.Iso` est posé sur l'objet de circuit.js. */
"use strict";

CX.Iso = (() => {
  const { W, H, lerp, clamp, inten, LIT, strandW, rgba, mix, sprite, rr, pill, protoCol, protoName, STATE_COL, SANS, MONO } = CX;
  const TAU = Math.PI * 2;

  /* ---------- projection : (x, y) au sol et z en hauteur -> écran ---------- */
  let T = 114, OX = 680, OY = 74, ZU = 48;
  const P = (x, y, z = 0) => [OX + (x - y) * T / 2, OY + (x + y) * T / 4 - z * ZU];
  const cam = (t, ox, oy) => { T = t; OX = ox; OY = oy; ZU = t * 0.42; };
  const OVER = [114, 680, 74];                           // cadrage de la vue d'ensemble

  /* positions sur la grille : le réseau tel qu'il est câblé, lu de haut en bas à l'écran. Internet en haut, le routeur
     dessous avec le NAS à sa droite (relié au routeur), le switch sous le routeur ; homelab, clawhost et Home Assistant
     en éventail sous le switch, tous trois plus profonds que lui (homelab à gauche ; à droite, clawhost en descendant et
     Home Assistant au bout, presque à l'horizontale), le répéteur au milieu, près des pièces ; VPS et
     Mobiles (arcs Tailscale du homelab) au-dessus du homelab. Le coin en haut à gauche reste vide : le bandeau de la vue
     (HTML) y est posé. Puis les six emplacements d'îlots, lus de gauche à droite à l'écran, en V ouvert vers le haut le
     long du bas. L'emplacement d'un îlot est celui de son identifiant, qu'il y en ait deux ou six : les autres restent
     vides. */
  const GP = { internet: [1.15, 1.15], box: [3.35, 3.35], nas: [6.05, 0.7], switch: [5.7, 5.7], homelab: [2.95, 10.4], clawhost: [9.91, 4.3],
    ha: [11.05, 1.05], repeater: [8.8, 8.8], vps: [-1.65, 5], mobile: [1.75, 5.8],
    lan1: [4.9, 14.6], lan2: [7.75, 14.4], lan3: [10.6, 13.9], lan4: [13.9, 10.6], lan5: [14.65, 8], lan6: [15.3, 5.6] };
  const RK = 0.78;                                       // échelle de la dalle d'un îlot (1,87 × 1,17 case)
  const ROOM_NAME = 150;                                 // largeur maximale du nom d'un îlot sur son étiquette, en pixels du monde
  /* étiquette à côté du globe plutôt qu'au-dessus (le routeur est dessous) ; celle du homelab un peu à droite (à sa gauche,
     la pastille de sa première barre), celle de clawhost aussi (à sa gauche, derrière lui, ses barres) */
  const LABEL_OFF = { internet: [92, 74], homelab: [26, 0], clawhost: [26, 0] };
  const ROOM_OFF = [0, -18];                             // étiquette d'un îlot : un peu plus haut, pour ne pas mordre sur la dalle voisine
  const TOPZ = { rack: 2.2, nas: 1.25, router: 0.36, switch: 0.3, ap: 1.0, mini: 0.8, house: 1.1, globe: 2.45, cloud: 1.95, phone: 0.72, room: 0.92 };
  /* demi-côté du socle de chaque objet, en cases (le cadre extérieur du socle est 0,16 plus loin) */
  const PAD = { nas: 1.2, rack: 0.95, switch: 0.72, ap: 0.6 };
  const padR = (kind) => PAD[kind] ?? 0.82;
  /* pistes au sol, par identifiant de piste : chaque tracé part du premier nœud de l'identifiant (track.a), du centre de
     son objet ; il arrive au centre de l'autre machine, ou au bord de la dalle d'un îlot. Règles (contrôlées par
     tools/visu-flux.js pour le premier point) : aucun tracé ne coupe l'emprise d'un objet ou d'une dalle (socle et son
     cadre) autre que ses deux bouts ; deux tracés se croisent plutôt que de se longer (jamais deux segments à moins de 12°
     et à moins de 26 pixels l'un de l'autre) ; au départ d'un objet, ses tracés s'ouvrent en éventail, à 12° au moins
     les uns des autres (angles mesurés à l'écran, vue d'ensemble). Les arcs Tailscale (homelab-vps, homelab-mobile) n'ont
     pas de tracé au sol. */
  const ROUTE = {
    /* squelette : chaque câble en ligne droite. Le switch est juste sous le routeur ; ses câbles vers les serveurs partent
       en descendant un peu (homelab à gauche ; à droite, Home Assistant presque à l'horizontale, au-dessus de clawhost,
       puis clawhost). */
    "internet-box": [[1.15, 1.15], [3.35, 3.35]], "box-nas": [[3.35, 3.35], [6.05, 0.7]], "box-switch": [[3.35, 3.35], [5.7, 5.7]],
    "switch-homelab": [[5.7, 5.7], [2.95, 10.4]], "switch-clawhost": [[5.7, 5.7], [9.91, 4.3]], "switch-ha": [[5.7, 5.7], [11.05, 1.05]],
    "switch-repeater": [[5.7, 5.7], [8.8, 8.8]],
    /* câbles des pièces : jusqu'à trois par îlot (port du switch, Wi-Fi de la box, Wi-Fi du répéteur), chacun arrive sur
       un bord arrière de la dalle (côté haut de l'écran), à un point à lui. Le switch et le répéteur rayonnent vers les
       six pièces, en ligne droite sauf switch-lan3 (au large du répéteur), switch-lan5 et switch-lan6 (sous clawhost).
       Le routeur est au-dessus du switch : ses câbles vers les pièces le contournent (box-lan2, box-lan3 par la gauche,
       box-lan4, box-lan5 par la droite) avant de descendre, box-lan1 plie à droite du homelab et box-lan6 passe sous
       clawhost ; ils croisent ceux du switch et du répéteur sans jamais les longer. */
    "switch-lan1": [[5.7, 5.7], [4.981, 14.015]], "box-lan1": [[3.35, 3.35], [3.91, 7.25], [5.398, 14.015]],
    "repeater-lan1": [[8.8, 8.8], [5.788, 14.015]],
    "switch-lan2": [[5.7, 5.7], [7.538, 13.815]], "box-lan2": [[3.35, 3.35], [3.16, 4.91], [7.983, 13.815]],
    "repeater-lan2": [[8.8, 8.8], [8.379, 13.815]],
    "switch-lan3": [[5.7, 5.7], [8.68, 10.96], [10.269, 13.315]], "box-lan3": [[3.35, 3.35], [4.32, 6.07], [9.853, 13.315]],
    "repeater-lan3": [[8.8, 8.8], [11.034, 13.315]],
    "switch-lan4": [[5.7, 5.7], [13.185, 10.015]], "box-lan4": [[3.35, 3.35], [4.74, 3.33], [13.668, 10.015]],
    "repeater-lan4": [[8.8, 8.8], [12.964, 10.768]],
    "switch-lan5": [[5.7, 5.7], [8.47, 6.54], [13.714, 7.574]], "box-lan5": [[3.35, 3.35], [4.4, 2.97], [13.714, 8.006]],
    "repeater-lan5": [[8.8, 8.8], [13.714, 8.454]],
    "switch-lan6": [[5.7, 5.7], [11.21, 6.12], [14.364, 5.4]], "box-lan6": [[3.35, 3.35], [8.88, 5.37], [14.364, 5.79]],
    "repeater-lan6": [[8.8, 8.8], [14.364, 6.182]],
  };
  const PILL_T = {};                                     // position de l'étiquette d'un câble le long de son tracé (0,5 par défaut)
  /* barres des applications : 1re barre et pas, en cases. Homelab : à sa gauche, en descendant ; NAS : à sa droite, la 1re
     la plus loin (sa pastille ne touche pas celle du port du NAS) ; clawhost : derrière lui, vers le switch (à sa droite,
     Home Assistant ; devant, les étiquettes des pièces) */
  const DOCK = { homelab: [[0.89, 10.62], [0, 0.56]], nas: [[6.68, -2.54], [0, 0.56]], clawhost: [[8.6, 4.31], [-0.56, 0]] };
  const PORT_TXT = { homelab: "port du homelab", nas: "port du NAS", clawhost: "port de clawhost", internet: "fibre" };
  const OFF = "#636366";                                 // couleur d'un objet éteint (machine injoignable)
  const EST = [9, 6];                                    // tirets d'un brin dont le débit est estimé
  const UNSURE = [3, 7];                                 // tirets courts d'un câble dont le chemin est à confirmer

  let M = null, SUBS = {};          // SUBS : seconde ligne affichée sous chaque machine de la scène courante (contrôles)
  let LBL = {}, ROOMS = [];        // LBL : cadre [x, y, largeur, hauteur] de chaque étiquette de la scène courante (vue d'ensemble ou focus) ; ROOMS : îlots dessinés
  /* TIPS (focus, contrôles) : en cases de la grille, le bout de chaque brin [pair, x, y], la place de chaque pair, et la
     demi-largeur d'une dalle d'îlot ; vide dans la vue d'ensemble */
  let TIPS = { ends: [], peers: {}, slab: 0 };
  /* pièce ouverte (contrôles) : SPOTS[clé d'un objet] = son pied, en pixels du monde ; GLOW = clés des objets dont le fil
     est allumé et identifiants des appareils allumés ; vides ailleurs */
  let SPOTS = {}, GLOW = { wires: [], devs: [] };
  /* vue d'ensemble (contrôles) : DIM = pistes estompées par le survol ; PILLS = étiquette de chaque câble affichée au
     survol ; LEDS = les 16 voyants du switch tels que dessinés */
  let DIM = [], PILLS = {}, LEDS = new Array(16).fill(false);
  /* nœuds de la vue d'ensemble : les machines, puis les îlots que la carte envoie (un emplacement sans îlot reste vide) */
  const drawn = () => Object.keys(GP).filter((id) => M.nodes[id]);
  /* texte raccourci par « … » pour tenir dans `max` pixels (police déjà posée sur g) */
  function fit(g, txt, max) {
    if (g.measureText(txt).width <= max) return txt;
    let s = txt;
    while (s.length > 1 && g.measureText(s + "…").width > max) s = s.slice(0, -1);
    return s.trimEnd() + "…";
  }
  const LN = new Map();            // pistes : « id|protocole » (brin) ou « id| » (axe) -> polyligne écran
  /* glissement : une valeur de mise en page (rang d'une barre, couloir d'un brin, opacité…) rejoint sa cible en un tiers de
     seconde environ au lieu de sauter. Première apparition (ou valeur plus suivie depuis une demi-seconde) : directement
     en place, ou depuis `from`. Animations réduites : toujours directement en place. */
  const GL = new Map();            // clé -> [valeur, instant du dernier dessin]
  let NOW = 0;                     // instant de l'image en cours (secondes)
  function glide(key, target, dt, from) {
    const cur = GL.get(key);
    let v = target;
    if (!CX.REDUCED) {
      if (!cur || NOW - cur[1] > 0.5) v = from ?? target;
      else { v = cur[0] + (target - cur[0]) * (1 - Math.exp(-dt * 7)); if (Math.abs(target - v) < 0.002) v = target; }
    }
    GL.set(key, [v, NOW]);
    return v;
  }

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
  /* socle lumineux sous un appareil ; heat = couleur du port chargé (orange) ou saturé (rouge), qui pulse */
  function pad(g, x, y, r, col, hl, heat, t) {
    const c = heat || col, pu = heat ? 0.5 + 0.5 * Math.sin(t * 5) : 0;
    glowAt(g, P(x, y), c, r * T * 2.6, r * T * 1.3, heat ? 0.55 + 0.25 * pu : hl ? 0.5 : 0.26);
    quad(g, P(x - r, y - r), P(x + r, y - r), P(x + r, y + r), P(x - r, y + r), rgba(c, heat ? 0.2 : hl ? 0.12 : 0.055), rgba(c, heat || hl ? 0.95 : 0.45));
    const q = r + 0.16; quad(g, P(x - q, y - q), P(x + q, y - q), P(x + q, y + q), P(x - q, y + q), null, rgba(c, heat ? 0.35 + 0.3 * pu : 0.13));
  }

  /* objets posés sur une dalle (maquette) : forme, largeur, profondeur, hauteur, [clavier]. Une icône sans objet à elle
     (serveur, routeur, borne Wi-Fi, serrure, inconnue…) est un petit boîtier ; la montre est un téléphone en plus petit. */
  const GAD = { tv: ["screen", 0.62, 0.06, 0.46], pc: ["screen", 0.5, 0.06, 0.34], laptop: ["screen", 0.44, 0.05, 0.28, 1], tablet: ["screen", 0.3, 0.04, 0.36],
    phone: ["screen", 0.17, 0.04, 0.3], watch: ["screen", 0.12, 0.03, 0.2], boitier: ["block", 0.26, 0.26, 0.07], gamepad: ["block", 0.3, 0.22, 0.1],
    printer: ["block", 0.4, 0.32, 0.22], speaker: ["block", 0.2, 0.2, 0.34], plug: ["block", 0.16, 0.16, 0.12], camera: ["block", 0.16, 0.2, 0.18],
    thermo: ["block", 0.2, 0.06, 0.2], bulb: ["bulb", 0.16, 0.16, 0.3] };
  /* un appareil : s = échelle, col = teinte de la dalle, z0 = hauteur du sol. Estompé s'il est hors ligne, allumé à la
     couleur du protocole (son premier lien : le plus fort) quand son débit affiché avec les serveurs atteint le seuil
     d'allumage (CX.LIT). Renvoie vrai s'il est allumé. */
  function gadget(g, d, x, y, s, col, t, z0) {
    const [shape, w0, d0, h0, kb] = GAD[Object.hasOwn(GAD, d.icon) ? d.icon : "boitier"], w = w0 * s, dp = d0 * s, h = h0 * s, up = d.present;
    const bx = (cx, cy, a, b, hh, z, o) => box(g, cx, cy, a, b, hh, z, col, o);
    const lk = d.links[0], on = up && !M.waiting && d.shown >= LIT && !!lk, fc = on ? protoCol(lk.proto) : col, a0 = g.globalAlpha, pu = 0.5 + 0.5 * Math.sin(t * 4 + x * 3);
    g.globalAlpha = a0 * (up ? 1 : 0.32);
    if (on) ring(g, x, y, Math.max(w, dp) * 0.62 + 0.05 * s * pu, z0, rgba(fc, 0.75 - 0.4 * pu), 1.5);
    if (shape === "screen") {
      let zs = z0;
      if (kb) { bx(x, y + 0.15 * s, w, 0.26 * s, 0.03 * s, z0, { edge: 0.35 }); zs = z0 + 0.03 * s; }
      else if (w0 > 0.4) { bx(x, y, w * 0.42, 0.2 * s, 0.03 * s, z0, { edge: 0.25 }); bx(x, y, 0.06 * s, 0.06 * s, 0.07 * s, z0 + 0.03 * s, { edge: 0.2 }); zs = z0 + 0.1 * s; }
      const F = bx(x, y, w, dp, h, zs, { edge: up ? 0.7 : 0.3 }).L;
      const gr = g.createLinearGradient(0, F(0, 1)[1], 0, F(1, 0)[1]); gr.addColorStop(0, rgba(fc, up ? (on ? 0.92 : 0.5) : 0.1)); gr.addColorStop(1, rgba(fc, up ? 0.2 : 0.04));
      quad(g, F(0.06, 0.08), F(0.94, 0.08), F(0.94, 0.92), F(0.06, 0.92), gr);
      if (on) glowAt(g, F(0.5, 0.5), fc, w * T * 1.5, h * ZU * 2.4, 0.3 + 0.3 * pu);
    } else if (shape === "bulb") {
      const a = P(x, y, z0), b = P(x, y, z0 + h);
      g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = "rgba(255,255,255,.35)"; g.lineWidth = 1.2 * Math.sqrt(s); g.stroke();
      if (up) glowAt(g, b, "#FFD60A", 30 * s, 30 * s, 0.75);
      g.fillStyle = up ? "#FFF1B8" : "#3a3a40"; g.beginPath(); g.arc(b[0], b[1], 2.6 * Math.sqrt(s), 0, TAU); g.fill();
    } else {
      const F = bx(x, y, w, dp, h, z0, { edge: up ? 0.7 : 0.3 }).L;
      led(g, F(0.76, 0.5), on ? fc : "#30D158", up && (!on || Math.sin(t * 9 + x * 5) > -0.3), 8 + 3 * s);
      if (on) glowAt(g, P(x, y, z0 + h), fc, w * T * 1.9, w * T * 1.0, 0.3 + 0.3 * pu);
    }
    g.globalAlpha = a0;
    return on;
  }
  /* un îlot (pièce ou famille d'appareils) : la dalle à deux murets de la maquette, en teinte neutre, et ses appareils posés
     dessus, six au plus (les six premiers de `devs`). La place d'un appareil ne dépend que de son rang dans `devs` et du
     nombre d'appareils rangés là : ni du débit ni de la présence. Aucun appareil présent : la dalle entière est estompée. */
  function islet(g, n, x, y, k, t, hl) {
    const c = n.col, w = 2.4 * k, d = 1.5 * k, zt = 0.07 * k, wh = 0.4 * k, x0 = x - w / 2, x1 = x + w / 2, y0 = y - d / 2, y1 = y + d / 2, q = 0.16;
    const list = n.devs.slice(0, 6), m = list.length, a0 = g.globalAlpha;
    if (!n.devs.some((dv) => dv.present)) g.globalAlpha = a0 * 0.5;
    glowAt(g, P(x, y), c, w * T * 1.2, w * T * 0.6, hl ? 0.42 : 0.16);
    quad(g, P(x0 - q, y0 - q), P(x1 + q, y0 - q), P(x1 + q, y1 + q), P(x0 - q, y1 + q), null, rgba(c, 0.13));
    box(g, x, y, w, d, zt, 0, c, { body: mix("#141418", c, 0.16), top: mix("#15151a", c, hl ? 0.2 : 0.1), edge: hl ? 0.95 : 0.55 });
    quad(g, P(x0, y0, zt), P(x1, y0, zt), P(x1, y0, zt + wh), P(x0, y0, zt + wh), rgba(c, 0.07), rgba(c, 0.3));
    quad(g, P(x0, y0, zt), P(x0, y1, zt), P(x0, y1, zt + wh), P(x0, y0, zt + wh), rgba(c, 0.045), rgba(c, 0.3));
    const per = m > 4 ? Math.ceil(m / 2) : m, rows = m ? Math.ceil(m / per) : 0;
    list.map((dv, i) => {
      const r = Math.floor(i / per), cnt = Math.min(per, m - r * per), j = i - r * per, sp = Math.min(0.62 * k, (w - 0.7 * k) / Math.max(1, cnt - 1));
      return [dv, x + (j - (cnt - 1) / 2) * sp, y + (rows === 1 ? 0.08 * k : (r - 0.5) * 0.62 * k)];   // le long de la dalle, puis en profondeur
    }).sort((a, b) => a[1] + a[2] - b[1] - b[2]).forEach(([dv, px, py]) => gadget(g, dv, px, py, k, c, t, zt));
    g.globalAlpha = a0;
  }

  /* ---------- machines : k = échelle, t = temps (figé si les animations sont réduites) ---------- */
  function device(g, n, x, y, k, t, hl) {
    const off = n.up === false, c = off ? OFF : n.col, a0 = g.globalAlpha;
    if (n.kind === "room") return islet(g, n, x, y, k * RK, t, hl);
    const act = off ? 0 : clamp(inten(n.shown || 0) / 5, 0.12, 1), blink = (i, sp) => !off && Math.sin(t * (2 + sp * 9 * act) + i * 2.4) > 0.2 - act * 0.6;
    const st = n.port && !off && !M.waiting ? STATE_COL[n.port.state] : null;   // en attente : socle neutre
    if (off) g.globalAlpha = a0 * 0.45;
    pad(g, x, y, padR(n.kind) * k, c, hl, st, t);
    const green = off ? OFF : "#30D158";
    if (n.kind === "rack") {
      const f = box(g, x, y, 1.25 * k, 1.25 * k, 2.2 * k, 0, c);
      for (let i = 0; i < 6; i++) { const v = 0.08 + i * 0.15; quad(g, f.L(0.1, v), f.L(0.9, v), f.L(0.9, v + 0.1), f.L(0.1, v + 0.1), "#0b0b0e", "rgba(255,255,255,.07)");
        led(g, f.L(0.78, v + 0.05), i % 3 ? c : green, blink(i, 1)); led(g, f.L(0.66, v + 0.05), c, blink(i + 7, 0.6), 9);
        g.beginPath(); const a = f.R(0.15, v + 0.05), b = f.R(0.85, v + 0.05); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = "rgba(255,255,255,.07)"; g.stroke(); }
    } else if (n.kind === "nas") {
      const f = box(g, x, y, 1.9 * k, 1.3 * k, 1.25 * k, 0, c);
      for (let i = 0; i < 5; i++) { const u = 0.07 + i * 0.178; quad(g, f.L(u, 0.2), f.L(u + 0.13, 0.2), f.L(u + 0.13, 0.86), f.L(u, 0.86), "#0b0b0e", rgba(c, 0.4)); led(g, f.L(u + 0.065, 0.1), i === 3 ? green : c, blink(i, 1.2)); }
      for (let i = 0; i < 4; i++) { const a = f.R(0.2, 0.3 + i * 0.13), b = f.R(0.8, 0.3 + i * 0.13); g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = "rgba(255,255,255,.08)"; g.stroke(); }
      led(g, f.R(0.5, 0.86), green, !off, 10);
    } else if (n.kind === "router") {
      if (!off) for (let j = 0; j < 2; j++) { const fr = (t * 0.35 + j / 2) % 1; ring(g, x, y, 0.5 + fr * 1.5 * k, 0, rgba(c, (1 - fr) * 0.3), 1.2); }
      const f = box(g, x, y, 1.5 * k, 1.1 * k, 0.36 * k, 0, c);
      for (let i = 0; i < 5; i++) led(g, f.L(0.18 + i * 0.16, 0.5), i === 4 ? green : c, blink(i, 1), 10);
      for (const sx of [-0.55, 0.55]) { const a = P(x + sx * k, y - 0.35 * k, 0.36 * k), b = P(x + sx * 1.15 * k, y - 0.42 * k, 1.5 * k);
        g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = mix("#2c2c34", c, 0.45); g.lineWidth = 2.5; g.lineCap = "round"; g.stroke(); led(g, b, c, !off, 16); }
    } else if (n.kind === "switch") {
      /* boîtier plat, une rangée de 16 voyants sur sa face avant : allumé = port actif (état publié par la carte), tous
         gris si le relevé du switch n'est pas frais (voir ledsOf) */
      const f = box(g, x, y, 1.3 * k, 0.6 * k, 0.24 * k, 0, c), on = ledsOf(M.switch).map((v) => v && !off);
      quad(g, f.L(0.03, 0.18), f.L(0.97, 0.18), f.L(0.97, 0.82), f.L(0.03, 0.82), "#0b0b0e", "rgba(255,255,255,.06)");
      on.forEach((v, i) => led(g, f.L(0.07 + i * 0.86 / 15, 0.5), green, v, 7));
      LEDS = on;
    } else if (n.kind === "ap") {
      /* petite borne Wi-Fi : ondes au sol (comme le routeur) et trois arcs au-dessus */
      if (!off) for (let j = 0; j < 2; j++) { const fr = (t * 0.35 + j / 2) % 1; ring(g, x, y, 0.35 + fr * 0.9 * k, 0, rgba(c, (1 - fr) * 0.3), 1.1); }
      const f = box(g, x, y, 0.46 * k, 0.46 * k, 0.6 * k, 0, c), top = P(x, y, 0.6 * k);
      led(g, f.L(0.5, 0.72), c, !off, 10);
      g.lineWidth = 1.6; g.lineCap = "round";
      for (let i = 0; i < 3; i++) { g.beginPath(); g.arc(top[0], top[1] + 2, (5 + i * 5) * k, -Math.PI * 0.78, -Math.PI * 0.22); g.strokeStyle = rgba(c, off ? 0.2 : 0.9 - i * 0.22); g.stroke(); }
    } else if (n.kind === "mini") {
      const f = box(g, x, y, 1.05 * k, 1.05 * k, 0.8 * k, 0, c), pu = 0.5 + 0.5 * Math.sin(t * 2.2);
      if (!off) { ring(g, x, y, 0.3 * k, 0.8 * k, rgba(c, 0.55 + 0.4 * pu), 2); glowAt(g, P(x, y, 0.8 * k), c, 60 * k, 30 * k, 0.35 + 0.4 * pu); }
      quad(g, f.L(0.15, 0.3), f.L(0.7, 0.3), f.L(0.7, 0.42), f.L(0.15, 0.42), "#0b0b0e"); led(g, f.L(0.84, 0.36), c, blink(1, 1));
      for (let i = 0; i < 3; i++) { const a = f.R(0.2, 0.35 + i * 0.16), b = f.R(0.8, 0.35 + i * 0.16); g.beginPath(); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = "rgba(255,255,255,.08)"; g.lineWidth = 1; g.stroke(); }
    } else if (n.kind === "house") {
      const w = 1.05 * k, h = 0.62 * k, r = 0.48 * k, x0 = x - w / 2, x1 = x + w / 2, y0 = y - w / 2, y1 = y + w / 2;
      const f = box(g, x, y, w, w, h, 0, c);
      quad(g, P(x0, y0, h), P(x1, y0, h), P(x1, y, h + r), P(x0, y, h + r), "#17171c", rgba(c, 0.3));
      quad(g, P(x0, y1, h), P(x1, y1, h), P(x1, y, h + r), P(x0, y, h + r), mix("#24242b", c, 0.16), rgba(c, 0.6));
      g.beginPath(); const a = P(x1, y1, h), b = P(x1, y0, h), d = P(x1, y, h + r); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.lineTo(d[0], d[1]); g.closePath(); g.fillStyle = "#141418"; g.fill(); g.strokeStyle = rgba(c, 0.4); g.stroke();
      quad(g, f.L(0.56, 0.3), f.L(0.84, 0.3), f.L(0.84, 0.74), f.L(0.56, 0.74), rgba(c, off ? 0.25 : 0.85)); if (!off) glowAt(g, f.L(0.7, 0.5), c, 50 * k, 40 * k, 0.6);
      quad(g, f.L(0.18, 0), f.L(0.4, 0), f.L(0.4, 0.62), f.L(0.18, 0.62), "#0b0b0e", rgba(c, 0.3));
    } else if (n.kind === "globe") {
      const cc = P(x, y, 1.75 * k), R = 0.3 * T * k, b0 = P(x, y, 0);
      ring(g, x, y, 0.55 * k, 0, rgba(c, 0.5), 1.2, rgba(c, 0.06));
      g.globalCompositeOperation = "lighter"; const gr = g.createLinearGradient(0, b0[1], 0, cc[1]); gr.addColorStop(0, rgba(c, 0.16)); gr.addColorStop(1, rgba(c, 0));
      g.beginPath(); g.moveTo(b0[0] - 0.39 * T * k, b0[1]); g.lineTo(b0[0] + 0.39 * T * k, b0[1]); g.lineTo(cc[0] + R * 0.8, cc[1]); g.lineTo(cc[0] - R * 0.8, cc[1]); g.closePath(); g.fillStyle = gr; g.fill();
      g.globalCompositeOperation = "source-over"; glowAt(g, cc, st || "#64D2FF", R * 4.4, R * 4.4, st ? 0.5 : 0.35);
      g.beginPath(); g.arc(cc[0], cc[1], R, 0, TAU); g.fillStyle = "rgba(14,16,22,.9)"; g.fill(); g.strokeStyle = rgba(st || "#d1e9ff", 0.9); g.lineWidth = 1.4; g.stroke();
      g.lineWidth = 1; g.strokeStyle = rgba(st || "#9fd0ff", 0.5);
      for (let j = 0; j < 3; j++) { g.beginPath(); g.ellipse(cc[0], cc[1], Math.max(0.5, R * Math.abs(Math.cos(t * 0.5 + j * Math.PI / 3))), R, 0, 0, TAU); g.stroke(); }
      for (const q of [-0.5, 0, 0.5]) { g.beginPath(); g.ellipse(cc[0], cc[1] + q * R, R * Math.sqrt(1 - q * q), R * 0.2 * Math.sqrt(1 - q * q), 0, 0, TAU); g.stroke(); }
    } else if (n.kind === "cloud") {
      const fl = 0.75 * k + 0.07 * Math.sin(t * 1.3);
      ring(g, x, y, 0.5 * k, 0, rgba(c, 0.45), 1); g.setLineDash([2, 5]); g.beginPath(); const a = P(x, y, 0), b = P(x, y, fl); g.moveTo(a[0], a[1]); g.lineTo(b[0], b[1]); g.strokeStyle = rgba(c, 0.5); g.stroke(); g.setLineDash([]);
      const f = box(g, x, y, 0.85 * k, 0.85 * k, 1.1 * k, fl, c);
      for (let i = 0; i < 4; i++) { const v = 0.12 + i * 0.21; quad(g, f.L(0.12, v), f.L(0.88, v), f.L(0.88, v + 0.13), f.L(0.12, v + 0.13), "#0b0b0e"); led(g, f.L(0.74, v + 0.065), c, blink(i, 0.8), 10); }
    } else if (n.kind === "phone") {
      let f = box(g, x - 0.38 * k, y + 0.1 * k, 0.34 * k, 0.07 * k, 0.66 * k, 0, c); quad(g, f.L(0.1, 0.08), f.L(0.9, 0.08), f.L(0.9, 0.92), f.L(0.1, 0.92), rgba(c, off ? 0.2 : 0.6)); if (!off) glowAt(g, f.L(0.5, 0.5), c, 40 * k, 60 * k, 0.4);
      box(g, x + 0.32 * k, y + 0.22 * k, 0.8 * k, 0.55 * k, 0.05 * k, 0, c, { edge: 0.4 });
      f = box(g, x + 0.32 * k, y - 0.06 * k, 0.8 * k, 0.06 * k, 0.5 * k, 0.05 * k, c); quad(g, f.L(0.06, 0.1), f.L(0.94, 0.1), f.L(0.94, 0.9), f.L(0.06, 0.9), rgba(c, off ? 0.15 : 0.45));
    }
    g.globalAlpha = a0;
  }
  /* largeur du cadre d'une étiquette (nom, seconde ligne éventuelle) */
  function labelW(g, l1, l2) {
    g.font = `600 13px ${SANS}`; const w1 = g.measureText(l1).width; g.font = `500 11.5px ${MONO}`; const w2 = l2 ? g.measureText(l2).width : 0;
    return Math.max(w1, w2) + 22;
  }
  /* étiquette à deux lignes : nom, puis débit et processeur ; (x, y) = milieu du bas du cadre ; renvoie [x, haut, largeur, hauteur] */
  function label(g, x, y, l1, l2, col) {
    const w = labelW(g, l1, l2), h = l2 ? 40 : 24;
    rr(g, x - w / 2, y - h, w, h, 10); g.fillStyle = "rgba(11,11,14,.8)"; g.fill(); g.strokeStyle = rgba(col, 0.5); g.lineWidth = 1; g.stroke();
    g.textAlign = "center"; g.textBaseline = "alphabetic";
    g.font = `600 13px ${SANS}`; g.fillStyle = "#f5f5f7"; g.fillText(l1, x, y - h + 17);
    if (l2) { g.font = `500 11.5px ${MONO}`; g.fillStyle = "#c7c7cc"; g.fillText(l2, x, y - 8); }
    return [x, y - h, w, h];
  }
  /* largeur d'une pastille (mêmes mesures que CX.pill), pour la caler sur une étiquette */
  function pillW(g, txt, fs, dot) { g.font = `600 ${fs}px ${SANS}`; return g.measureText(txt).width + 16 + (dot ? 11 : 0); }
  const rateTxt = (v, est) => (est ? "≈ " : "") + fmtRate(v);
  /* étiquette d'un câble au sol (survol) : ses ports du switch (« port 16 », « ports 8 · 13 », rien hors du switch), puis sa
     mesure vue du bout b de la piste (l'appareil en aval) : « reçu X · émis Y », et « non attribué Z » s'il porte un brin
     gris. Câble sans compteur : « non mesuré », ou « chemin à confirmer » si la pièce n'a pas de rattachement sûr ;
     mesure inconnue (switch muet, relevé ancien) : « à confirmer », pour un sens ou pour les deux. Jamais « 0 » : un
     débit mesuré sous 1 ko/s s'écrit « moins de 1 ko/s ». « ≈ » si la mesure est estimée (la fibre) ; devant le non
     attribué, aussi si son brin l'est. */
  function cableText(e) {
    const ports = Array.isArray(e && e.ports) ? e.ports : [], m = e && e.meas && typeof e.meas === "object" ? e.meas : null, out = [];
    if (ports.length) out.push(`${ports.length > 1 ? "ports" : "port"} ${ports.join(" · ")}`);
    if (!m) { out.push(e && e.unsure ? "chemin à confirmer" : "non mesuré"); return out.join(" · "); }
    const v = (x, est) => (typeof x !== "number" || !isFinite(x) ? "à confirmer" : x < 1000 ? `${est ? "≈ " : ""}moins de 1 ko/s` : rateTxt(x, est));
    if (v(m.ab) === "à confirmer" && v(m.ba) === "à confirmer") { out.push("à confirmer"); return out.join(" · "); }
    out.push(`reçu ${v(m.ab, m.est)}`, `émis ${v(m.ba, m.est)}`);
    /* le reste non attribué est estimé dès que la mesure l'est ou qu'une conversation soustraite l'est (brin « na » estimé) */
    const na = (Array.isArray(e.strands) ? e.strands : []).find((x) => x && x.proto === "na"), z = na ? (+na.ab || 0) + (+na.ba || 0) : 0;
    if (z > 0) out.push(`non attribué ${v(z, !!na.est || m.est)}`);
    return out.join(" · ");
  }
  /* voyants du switch : 16, allumé = port actif ; tous gris si le relevé n'est pas frais (« off » : non relevé, « stale » :
     relevé de plus de 45 s, qui ne dit plus quel port est actif) */
  const ledsOf = (sw) => Array.from({ length: 16 }, (_, i) => !!sw && sw.state === "ok" && Array.isArray(sw.ports) && sw.ports.some((p) => p.n === i + 1 && p.up));
  const flowName = (f) => f.app || protoName(f.proto);                                   // nom d'application, sinon libellé du protocole
  /* seconde ligne : « injoignable », ou le débit (« ≈ » si estimé) puis le processeur. Pour un îlot : « 3/4 présents »
     (présents / rangés là), puis son débit avec les serveurs s'il échange, et rien d'autre : jamais « au repos » ni
     « 0 o/s » (ce que ses appareils font ailleurs n'est pas mesuré). Une valeur absente n'est pas écrite. */
  function sub2(n) {
    if (n.up === false) return "injoignable";
    if (M.waiting) return null;
    if (n.kind === "room") {
      if (n.present == null || n.total == null) return null;
      const who = `${n.present}/${n.total} présents`;
      return n.shown != null && n.shown >= LIT ? `${who} · ${rateTxt(n.shown, n.est)}` : who;
    }
    const a = [];
    if (n.shown != null) {
      // « au repos » : seulement un serveur dont le port est mesuré. Pour les autres nœuds, le débit est une somme de flux
      // vus : 0 veut dire « rien de vu », pas « au repos » (leur trafic propre n'est pas mesuré) ; rien n'est écrit.
      const zero = n.rate === 0 && n.shown < 1 && !n.est, measured = n.type === "server" && n.port && CX.num(n.port.rx) != null;
      if (!zero) a.push(rateTxt(n.shown, n.est));
      else if (measured) a.push("au repos");
    }
    if (n.cpu != null) a.push(`CPU ${Math.round(n.cpu)} %`);
    return a.length ? a.join(" · ") : null;
  }
  function bar(g, x, y, s, app, t) {                    // une application : hauteur = débit, couleur = protocole
    const col = protoCol(app.proto), on = app.shown >= LIT, h = on ? 0.14 + 0.44 * inten(app.shown) : 0.07;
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
  /* un brin : halo, trait (en tirets si estimé), puis tirets lumineux qui défilent dans le sens dominant de l'échange */
  function line(g, L, w, col, rate, sg, t, a, dash) {
    g.lineCap = "round"; g.lineJoin = "round";
    g.globalCompositeOperation = "lighter"; g.globalAlpha = a * 0.6; trace(g, L); g.strokeStyle = rgba(col, 0.13); g.lineWidth = w + 11; g.stroke();
    g.globalCompositeOperation = "source-over"; g.globalAlpha = a;
    if (dash) { g.setLineDash(dash); g.lineCap = "butt"; }
    trace(g, L); g.strokeStyle = rgba(col, 0.55); g.lineWidth = Math.max(1.3, w * 0.85); g.stroke();
    g.lineCap = "round"; g.setLineDash([4, 15]); g.lineDashOffset = -sg * t * (36 + 26 * inten(rate));
    trace(g, L); g.strokeStyle = rgba(mix(col, "#ffffff", 0.45), 0.9); g.lineWidth = Math.max(1, w * 0.4); g.stroke(); g.setLineDash([]); g.lineDashOffset = 0;
  }
  function idle(g, L, a, dash) { g.globalAlpha = a; g.setLineDash(dash || []); trace(g, L); g.strokeStyle = "rgba(255,255,255,.13)"; g.lineWidth = 1; g.stroke(); g.setLineDash([]); }

  /* ---------- vue d'ensemble ---------- */
  /* parallaxe : la caméra suit un peu la souris, sauf si les animations sont réduites */
  const par = (V) => (CX.REDUCED ? [0, 0] : [(V.mx - W / 2) * 0.012, (V.my - H / 2) * 0.012]);
  function overCam(V) { const [dx, dy] = par(V); cam(OVER[0], OVER[1] - dx, OVER[2] - dy); }
  function buildOver() {
    LN.clear();
    for (const id in M.edges) {
      const e = M.edges[id], r = ROUTE[id];
      if (!r) { const A = M.nodes[e.a], B = M.nodes[e.b]; LN.set(id + "|", arc(GP[e.a], TOPZ[A.kind], GP[e.b], TOPZ[B.kind], 1.9)); continue; }
      LN.set(id + "|", floor(r));
      for (const s of e.strands) LN.set(id + "|" + s.proto, floor(offs(r, s.off / (T * 0.5))));
    }
  }
  const lineOf = (e, proto) => LN.get(e.id + "|" + proto) || LN.get(e.id + "|");
  /* géométrie des paquets : le segment s d'un paquet, parcouru dans son sens */
  const segOf = (p, s) => { const f = p.f, n = f.edges.length, i = p.dir > 0 ? s : n - 1 - s; return { e: f.edges[i], from: p.dir > 0 ? f.path[i] : f.path[i + 1] }; };
  const scOver = {
    segs: (f) => f.edges.length,
    len: (p, s) => lineOf(segOf(p, s).e, p.f.proto).len,
    load: (p, s) => segOf(p, s).e.load || 0,
    point(p, s, d) { const { e, from } = segOf(p, s), L = lineOf(e, p.f.proto); return along(L, e.a === from ? d : L.len - d); },
  };
  /* ce qui reste vif au survol : un nœud (et ses pistes), une application ou un flux du panneau */
  const flowLit = (V, f) => (V.hoverFlow ? f.id === V.hoverFlow : V.hoverApp ? f.kind === "app" && `${f.host}:${f.app}` === V.hoverApp : !V.hover || f.path.includes(V.hover));
  const anyHover = (V) => !!(V.hover || V.hoverApp || V.hoverFlow);

  function drawOver(g, V, t, dt, live) {
    overCam(V); buildOver();
    const hov = V.hover, td = CX.REDUCED ? 0 : t;      // animations réduites : pas de pulsation
    /* survol d'un nœud : restent vives ses pistes et celles de toutes les conversations dont le chemin le contient (le
       homelab qui parle au NAS garde vifs switch–homelab, routeur–switch et routeur–NAS) */
    const dimE = (e) => (hov ? e.a !== hov && e.b !== hov && !e.flows.some((f) => f.path.includes(hov)) : anyHover(V) ? !e.flows.some((f) => flowLit(V, f)) : false);
    gridFloor(g);
    for (const id in M.edges) {                          // pistes au sol
      const e = M.edges[id]; if (!ROUTE[id]) continue;
      const a = dimE(e) ? 0.13 : 1, live = e.strands.filter((s) => s.w > 0);   // brin « na » : gris « non attribué », sans paquets (aucun flux)
      if (!live.length) { idle(g, LN.get(id + "|"), a, e.unsure ? UNSURE : e.est && !e.dead && !M.waiting ? EST : null); continue; }
      for (const s of live) line(g, LN.get(id + "|" + s.proto), s.w, protoCol(s.proto), s.shown, s.ab >= s.ba ? 1 : -1, td, a, e.unsure ? UNSURE : s.est ? EST : null);
    }
    g.globalAlpha = 1;
    const items = [], tags = [], ids = drawn();          // machines, îlots et barres, du fond vers l'avant
    const near = (id) => M.flows.some((f) => f.path.includes(hov) && f.path.includes(id));
    for (const id of ids) items.push({ z: GP[id][0] + GP[id][1], draw: () => { g.globalAlpha = hov && hov !== id && !near(id) ? 0.35 : anyHover(V) && !hov ? 0.6 : 1; device(g, M.nodes[id], GP[id][0], GP[id][1], 1, td, hov === id); } });
    for (const id in DOCK) {
      if (M.nodes[id].up === false || M.waiting) continue;
      const [[bx, by], [sx, sy]] = DOCK[id], list = M.bars[id] || [];
      list.forEach((app, i) => { const gi = glide("bar|" + app.id, i, dt), x = bx + sx * gi, y = by + sy * gi;   // changement de rang : la barre glisse
        const lit = V.hoverApp ? V.hoverApp === app.id : V.hoverFlow ? M.flows.some((f) => f.id === V.hoverFlow && f.host === app.host && f.app === app.name) : !hov || hov === id;
        items.push({ z: x + y, draw: () => { g.globalAlpha = lit ? 1 : 0.3; const h = bar(g, x, y, 0.36, app, td); if (i === 0 && app.shown >= LIT) tags.push([P(x, y, h), app, g.globalAlpha]); } }); });
    }
    items.sort((a, b) => a.z - b.z).forEach((it) => it.draw());
    for (const id in M.edges) {                          // arches Tailscale, au-dessus de tout
      if (ROUTE[id]) continue;
      const e = M.edges[id], L = LN.get(id + "|"), a = dimE(e) ? 0.13 : 1, s = e.strands.find((x) => x.w > 0);
      if (!s) { idle(g, L, a, e.est && !e.dead && !M.waiting ? EST : null); continue; }
      line(g, L, strandW(e.shown), protoCol(s.proto), e.shown, s.ab >= s.ba ? 1 : -1, td, a, e.est ? EST : null);
    }
    g.globalAlpha = 1;
    if (live) particles(g, V, scOver, dt);
    const tops = {}, taken = [], subs = {}, lbl = {};  // taken : rectangles déjà occupés (étiquettes, pastilles) [x0, y0, x1, y1]
    const occupy = (cx, cy, w, h) => taken.push([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]);
    for (const id of ids) {                              // étiquettes ; le nom d'un îlot (jusqu'à 32 caractères) est raccourci
      const n = M.nodes[id], room = n.kind === "room", p = P(GP[id][0], GP[id][1], TOPZ[n.kind]), o = LABEL_OFF[id] || (room ? ROOM_OFF : [0, 0]);
      g.globalAlpha = hov && hov !== id ? 0.5 : 1;
      subs[id] = sub2(n);
      g.font = `600 13px ${SANS}`;
      const l1 = room ? fit(g, n.label, ROOM_NAME) : n.label, half = room ? labelW(g, l1, subs[id]) / 2 + 6 : 0;
      const cx = room ? clamp(p[0] + o[0], half, W - half) : p[0] + o[0];   // un îlot du bord : son étiquette reste dans la scène
      tops[id] = label(g, cx, p[1] - 12 + o[1], l1, subs[id], n.up === false ? OFF : n.col);
      const [lx, ly, lw, lh] = tops[id]; occupy(lx, ly + lh / 2, lw, lh); lbl[id] = [lx - lw / 2, ly, lw, lh];
    }
    for (const [p, app, a] of tags) { g.globalAlpha = a; const txt = `${app.name} · ${rateTxt(app.shown, app.est)}`;
      pill(g, p[0], p[1] - 16, txt, { size: 11, dot: protoCol(app.proto), border: rgba(protoCol(app.proto), 0.6) }); occupy(p[0], p[1] - 16, pillW(g, txt, 11, true), 20); }
    for (const id in PORT_TXT) {                         // port chargé ou saturé : pastille au-dessus de l'étiquette du serveur (ou du globe)
      const n = M.nodes[id], pt = n.port, col = pt && n.up !== false && !M.waiting ? STATE_COL[pt.state] : null;
      if (!col || pt.load == null) continue;
      const top = pt.top, who = top ? (top.kind === "app" && top.name ? top.name : protoName(top.proto)) : null;
      const txt = `${who ? who + " · " : ""}${PORT_TXT[id]} à ${pt.est ? "≈ " : ""}${Math.min(100, Math.round(pt.load * 100))} %`;   // port estimé (la fibre l'est toujours) : « ≈ »
      g.globalAlpha = hov && hov !== id ? 0.5 : 1;
      const [lx, ly, lw, lh] = tops[id], pw = pillW(g, txt, 11.5, true);
      const [px, py] = id === "internet" ? [lx - lw / 2 + pw / 2, ly + lh + 16] : [lx, ly - 16];   // fibre : sous l'étiquette, à droite du globe
      occupy(px, py, pw, 20.5);
      pill(g, px, py, txt, { size: 11.5, weight: 600, border: col, col: "#fff", dot: top ? protoCol(top.proto) : col, bg: rgba(mix("#101013", col, 0.22), 0.94) });
    }
    /* survol : sur chaque câble au sol du nœud survolé, son étiquette (cableText : ports, reçu, émis, non attribué, ou ce
       qui manque). Les arches Tailscale n'en ont pas : le débit est sous VPS et Mobiles. */
    const pills = {};
    if (hov && !M.waiting) for (const id in M.edges) {
      const e = M.edges[id], L = LN.get(id + "|");
      if (!ROUTE[id] || (e.a !== hov && e.b !== hov) || L.len < 60) continue;
      const txt = cableText(e), top = e.top || e.strands.find((x) => x.proto === "na"), pc = top ? protoCol(top.proto) : "#8E8E93";
      /* place libre le long de la piste : la position prévue, puis de part et d'autre, par pas de 6 % (la première qui ne
         coupe ni une étiquette de machine ni une autre pastille) ; à défaut, la position prévue */
      const w = pillW(g, txt, 11.5, true) + 6, h = 24, t0 = PILL_T[id] ?? 0.5;
      const free = (x, y) => !taken.some((r) => x - w / 2 < r[2] && x + w / 2 > r[0] && y - h / 2 < r[3] && y + h / 2 > r[1]);
      let at = null;
      for (let k = 0; k <= 12 && !at; k++) for (const sg of k ? [1, -1] : [1]) {
        const tt = t0 + sg * k * 0.06; if (tt < 0.08 || tt > 0.92) continue;
        const [x, y] = along(L, L.len * tt); if (free(x, y - 16)) { at = [x, y - 16]; break; }
      }
      if (!at) { const [x, y] = along(L, L.len * t0); at = [x, y - 16]; }
      occupy(at[0], at[1], w, h);
      g.globalAlpha = 1;
      pill(g, at[0], at[1], txt, { size: 11.5, dot: pc, border: rgba(pc, 0.55) });
      pills[id] = txt;
    }
    g.globalAlpha = 1;
    if (live) { SUBS = subs; LBL = lbl; ROOMS = ids.filter((id) => M.nodes[id].kind === "room"); TIPS = { ends: [], peers: {}, slab: 0 }; SPOTS = {}; GLOW = { wires: [], devs: [] };
      DIM = Object.keys(M.edges).filter((id) => dimE(M.edges[id])); PILLS = pills; }
    // « en attente de mesures » est dit par le bandeau de la vue (HTML), pas par le dessin
  }

  /* ---------- paquets : traits de lumière ; l'étiquette du premier du classement voyage avec les siens ---------- */
  function particles(g, V, sc, dt) {
    CX.parts.step(M, sc, dt);
    const tags = [];
    g.globalCompositeOperation = "lighter"; g.lineCap = "round";
    for (const p of CX.parts.list) {
      const f = p.f, L = sc.len(p, p.seg), n = sc.segs(f), col = protoCol(f.proto);
      const [x, y] = sc.point(p, p.seg, p.d), [bx, by] = sc.point(p, p.seg, Math.max(0, p.d - (p.tag ? 34 : 15)));
      let a = flowLit(V, f) ? 1 : 0.1;
      if (p.seg === 0) a *= Math.min(1, p.d / 24); if (p.seg === n - 1) a *= Math.min(1, (L - p.d) / 24);
      const s = p.tag ? 36 : p.big ? 22 : 13 + inten(f.shown) * 1.4;
      g.globalAlpha = a * 0.7; g.strokeStyle = col; g.lineWidth = p.tag ? 3.5 : 2; g.beginPath(); g.moveTo(bx, by); g.lineTo(x, y); g.stroke();
      g.globalAlpha = a; g.drawImage(sprite(col), x - s / 2, y - s / 2, s, s); g.drawImage(sprite("#ffffff"), x - s * 0.16, y - s * 0.16, s * 0.32, s * 0.32);
      if (p.tag) tags.push([x, y, f, a]);
    }
    g.globalCompositeOperation = "source-over";
    for (const [x, y, f, a] of tags) { g.globalAlpha = a; const c = protoCol(f.proto); pill(g, x, y - 24, M.topName, { size: 11.5, weight: 600, border: c, bg: rgba(mix("#101013", c, 0.25), 0.95) }); }
    g.globalAlpha = 1;
  }

  /* ---------- focus sur une machine (maquette, iso.js : buildFocus, drawFocus) ----------
     La machine en grand à gauche (F0), ses lignes en barres à sa droite (une par flux, ou par application sans flux), ses
     pairs en deux rangées : au fond (côté « right ») et devant (côté « left ») ; pour le homelab et le NAS, les îlots
     forment un troisième groupe (« rooms ») : une rangée de petites dalles devant à droite, chacune à l'emplacement de son
     numéro. Chaque brin part de la barre et rejoint son pair ; un flux en transit (routeur) en a deux. Mêmes règles que
     la vue d'ensemble : tirets seulement si le débit est estimé, rien de chiffré pour un flux d'une machine injoignable,
     une ligne gardée en « fantôme » ou une carte en attente.
     Rien ne saute d'un relevé à l'autre : les pairs ont une place fixe (focusModel), et quand une barre change de rang,
     arrive ou s'en va, barres, couloirs et brins glissent vers leur nouvelle place (glide). */
  const F0 = [4, 5], BACK = 1.4, FRONT = 8.6;
  /* troisième groupe : six emplacements fixes (x du premier, pas, rangée), échelle d'une dalle (× RK, celle de la vue
     d'ensemble étant 1) ; s'il y a des îlots, les machines de devant se resserrent à gauche (début, longueur) : trois au
     plus (homelab, NAS) sur `left`, quatre ou plus (switch : homelab, clawhost, HA et le NAS en transit) sur `left4`, qui
     part plus à gauche pour qu'aucune ne cache sa voisine */
  const HOUSE = { x: 9.6, dx: 1.04, y: 8.55, k: 0.45, left: [4.8, 3.4], left4: [4.2, 4] };
  const barX = (i) => 6 + i * 0.95;
  /* place d'un pair : k = son rang dans sa rangée de m pairs ; pour un îlot (rooms), k = son numéro moins un : sa place ne
     dépend que de lui, qu'il y ait deux îlots ou six. packed : le focus a des îlots. */
  function peerPos(side, k, m, packed) {
    if (side === "rooms") return [HOUSE.x + k * HOUSE.dx, HOUSE.y];
    const [a, span] = side === "right" ? [7, 5.5] : packed ? (m > 3 ? HOUSE.left4 : HOUSE.left) : [6, 5.5];
    return [m === 1 ? a + span / 2 : a + k * (span / (m - 1)), side === "right" ? BACK : FRONT];
  }
  /* arrivée du brin de rang k (0, 1, …) parmi les n lignes qui rejoignent un même pair, en cases le long de la rangée : pas de
     0,2 case, resserré pour que le bout reste sur son pair quel que soit n (8 au plus). Machine : depuis son centre vers la
     droite, 0,6 case au plus (la machine voisine la plus proche est à 1,3 case au moins : NAS, clawhost et HA resserrés) ; îlot :
     centré, ± 0,35 case au plus (sa dalle : ± 0,42 ; la suivante est à 1,04). Ne dépend que du rang de la ligne (ordre
     tenu par CX.steady) et du nombre de lignes retenues, jamais du débit. */
  function arrival(room, k, n) {
    const step = n > 1 ? Math.min(0.2, (room ? 0.7 : 0.6) / (n - 1)) : 0;
    return (room ? k - (n - 1) / 2 : k) * step;
  }
  let FS = {}, BX = {}, FOCUS_PICK = [], focusId = null;   // FS[flux] : ses brins dans le sens path[0] -> dernier nœud (fwd : brin parcouru de la barre vers le pair) ; BX[ligne] : abscisse de sa barre
  /* PP[pair] = sa position sur la grille. Les couloirs sont comptés par côté dans l'ordre des lignes, comme dans la maquette ;
     un îlot, devant comme les machines de devant, prend un couloir de devant (même compteur : deux couloirs ne se
     superposent jamais). */
  function buildFocus(id, fm, dt, PP) {
    const out = [], lane = { left: 0, right: 0 }, arr = {}, cnt = {};
    FS = {}; BX = {};
    for (const r of fm.rows) for (const pid of r.ends) if (PP[pid]) cnt[pid] = (cnt[pid] || 0) + 1;   // lignes vers chaque pair, comptées d'avance
    fm.rows.forEach((r, i) => {
      const list = [], bx = (BX[r.key] = barX(glide(`${id}|row|${r.key}`, i, dt)));
      for (const pid of r.ends) {
        const pp = PP[pid]; if (!pp) continue;
        const s = fm.right.includes(pid) ? "right" : "left", j = glide(`${id}|lane|${r.key}|${pid}`, lane[s]++, dt);
        const k = (arr[pid] = (arr[pid] || 0) + 1) - 1, o = glide(`${id}|arr|${r.key}|${pid}`, arrival(M.nodes[pid].kind === "room", k, cnt[pid]), dt);
        const ly = s === "right" ? 3.55 - j * 0.24 : 6.45 + j * 0.24;
        const it = { L: floor([[bx, F0[1]], [bx, ly], [pp[0] + o, ly], [pp[0] + o, pp[1]]]), f: r.f, key: r.key, pid, fwd: true, tip: [pp[0] + o, pp[1]] };
        out.push(it); list.push(it);
      }
      if (!r.f || !list.length) return;
      const f = r.f;
      if (list.length === 2) { const a = list.find((x) => x.pid === f.path[0]) || list[0], b = list.find((x) => x !== a); a.fwd = false; FS[f.id] = [a, b]; }
      else { list[0].fwd = f.path[0] === id; FS[f.id] = [list[0]]; }
    });
    return out;
  }
  const fseg = (p, s) => { const L = FS[p.f.id], q = p.dir > 0 ? L[s] : L[L.length - 1 - s]; return { q, fwd: p.dir > 0 ? q.fwd : !q.fwd }; };
  const scFocus = {
    segs: (f) => (FS[f.id] ? FS[f.id].length : 0),     // un flux absent du focus : aucun paquet
    len: (p, s) => fseg(p, s).q.L.len,
    load: () => { const pt = focusId && M.nodes[focusId].port; return (pt && pt.load) || 0; },
    point(p, s, d) { const { q, fwd } = fseg(p, s); return along(q.L, fwd ? d : q.L.len - d); },
  };
  function drawFocus(g, V, t, dt, id, fm, live) {
    const [dx, dy] = par(V); cam(136, 388 - dx, 14 - dy);
    focusId = id;
    const PP = {}, peers = [], fade = {}, groups = { left: fm.left, right: fm.right, rooms: fm.rooms || [] }, packed = groups.rooms.length > 0;
    for (const s in groups) groups[s].forEach((pid, k) => {
      const [px, py] = peerPos(s, s === "rooms" ? CX.ISLETS.indexOf(pid) : k, groups[s].length, packed), p = [glide(`${id}|peer|${pid}`, px, dt), py];
      PP[pid] = p; peers.push([pid, p[0], p[1]]);
    });
    const peerK = (pid) => (M.nodes[pid].kind === "room" ? HOUSE.k : 0.85);   // échelle d'un pair : machine, ou petite dalle
    for (const r of fm.rows) fade[r.key] = glide(`${id}|in|${r.key}`, 1, dt, 0);   // une ligne qui arrive apparaît en fondu
    const FL = buildFocus(id, fm, dt, PP), n = M.nodes[id], hov = V.hover, td = CX.REDUCED ? 0 : t;
    const mute = (f) => M.waiting || n.up === false || (f ? f.dead : false);      // pas de chiffre
    const dim = (r) => { const f = r.f;
      if (V.hoverFlow) return !f || f.id !== V.hoverFlow;
      if (V.hoverApp) return f ? !(f.kind === "app" && `${f.host}:${f.app}` === V.hoverApp) : r.app.id !== V.hoverApp;
      return hov ? !(f && f.path.includes(hov)) : false; };
    gridFloor(g);
    const nc = n.up === false ? OFF : n.col;
    quad(g, P(2.5, 3.75), P(14, 3.75), P(14, 6.25), P(2.5, 6.25), rgba(nc, 0.04), rgba(nc, 0.3));   // la carte de la machine (éteinte si injoignable)
    if (packed) {   // la maison : un sol à peine marqué, du premier emplacement à celui du dernier îlot ; son bord arrière reste
                    // derrière le dernier couloir de devant possible (8 lignes : y = 6,45 + 7 × 0,24 = 8,13)
      const last = CX.ISLETS.indexOf(groups.rooms[groups.rooms.length - 1]), rc = M.nodes[groups.rooms[0]].col;
      const x0 = HOUSE.x - 0.55, x1 = HOUSE.x + last * HOUSE.dx + 0.55, y0 = HOUSE.y - 0.37, y1 = HOUSE.y + 0.45;
      quad(g, P(x0, y0), P(x1, y0), P(x1, y1), P(x0, y1), rgba(rc, 0.03), rgba(rc, 0.2));
    }
    for (const it of FL) {
      const f = it.f, a = (dim({ f }) ? 0.13 : 1) * fade[it.key], w = mute(f) ? 0 : strandW(f.shown);
      if (w <= 0) idle(g, it.L, a, f.est && !mute(f) ? EST : null);
      else line(g, it.L, w, protoCol(f.proto), f.shown, (f.ab >= f.ba ? 1 : -1) * (it.fwd ? 1 : -1), td, a, f.est ? EST : null);
    }
    g.globalAlpha = 1;
    const items = [], tags = [], pa = {};
    items.push({ z: F0[0] + F0[1], draw: () => { g.globalAlpha = 1; device(g, n, F0[0], F0[1], 1.55, td, true); } });
    for (const r of fm.rows) {
      const x = BX[r.key], o = r.f || r.app, src = { proto: o.proto, shown: mute(r.f) ? 0 : o.shown || 0 };
      items.push({ z: x + F0[1], draw: () => { g.globalAlpha = (dim(r) ? 0.3 : 1) * fade[r.key]; const h = bar(g, x, F0[1], 0.46, src, td); tags.push([P(x, F0[1], h), r, src, g.globalAlpha]); } });
    }
    for (const [pid, px, py] of peers) {
      // un pair sans échange en ce moment (machine ou îlot) reste à sa place, en retrait ; injoignable : `device` l'éteint déjà
      const quiet = !fm.live[pid] && M.nodes[pid].up !== false && !M.waiting;
      pa[pid] = glide(`${id}|pa|${pid}`, quiet && hov !== pid ? 0.5 : 1, dt);
      items.push({ z: px + py, draw: () => { g.globalAlpha = pa[pid]; device(g, M.nodes[pid], px, py, peerK(pid), td, hov === pid); } });
    }
    items.sort((a, b) => a.z - b.z).forEach((it) => it.draw());
    g.globalAlpha = 1;
    if (live) particles(g, V, scFocus, dt);
    const subs = {}, lbl = {}, box1 = (r) => [r[0] - r[2] / 2, r[1], r[2], r[3]];
    /* étiquettes au-dessus des objets. Un îlot : son nom seul (raccourci), calé à gauche au-dessus de sa dalle : dans
       l'escalier des îlots, il s'étend vers la droite, côté libre, au lieu de mordre sur la dalle précédente. Une machine
       dont l'étiquette couvrirait celle d'une voisine de sa rangée (rangée serrée : quatre machines devant les îlots, au
       focus Switch) la place juste au-dessus, reliée à son objet par un trait. Les rangées se règlent de droite à gauche :
       une machine plus à gauche est plus haut à l'écran, monter l'écarte. Ne dépend que des libellés, jamais du débit. */
    const tl = peers.map(([pid, px, py]) => {
      const m = M.nodes[pid], room = m.kind === "room", p = P(px, py, TOPZ[m.kind] * peerK(pid));
      subs[pid] = m.up === false ? "injoignable" : null;
      g.font = `600 13px ${SANS}`;
      const l1 = room ? fit(g, m.label, ROOM_NAME) : m.label, w = labelW(g, l1, subs[pid]);
      return { pid, m, room, px, py, l1, w, h: subs[pid] ? 40 : 24, x: room ? p[0] + w / 2 - 20 : p[0], y: p[1] - 10, y0: p[1] - 10 };
    });
    const cover = (a, b) => Math.abs(a.x - b.x) < (a.w + b.w) / 2 + 2 && a.y - a.h < b.y + 2 && b.y - b.h < a.y + 2;
    const placed = [];
    for (const a of tl.filter((o) => !o.room).sort((u, v) => u.py - v.py || v.px - u.px)) {
      let o;
      while ((o = placed.find((b) => b.py === a.py && cover(a, b)))) a.y = o.y - o.h - 4;
      placed.push(a);
    }
    for (const a of tl) {
      const col = a.m.up === false ? OFF : a.m.col;
      g.globalAlpha = 0.4 + 0.6 * pa[a.pid];
      if (a.y < a.y0) { g.beginPath(); g.moveTo(a.x, a.y0 + 6); g.lineTo(a.x, a.y); g.strokeStyle = rgba(col, 0.45); g.lineWidth = 1; g.stroke(); }
      lbl[a.pid] = box1(label(g, a.x, a.y, a.l1, subs[a.pid], col));
    }
    g.globalAlpha = 1;
    const p = P(F0[0], F0[1], TOPZ[n.kind] * 1.55);
    subs[id] = sub2(n);
    lbl[id] = box1(label(g, p[0], p[1] - 14, n.label, subs[id], n.up === false ? OFF : n.col));
    if (live) {
      SUBS = subs; LBL = lbl; ROOMS = groups.rooms.slice();
      TIPS = { ends: FL.map((it) => [it.pid, it.tip[0], it.tip[1]]), peers: Object.fromEntries(peers.map(([pid, x, y]) => [pid, [x, y]])), slab: 1.2 * HOUSE.k * RK };
      SPOTS = {}; GLOW = { wires: [], devs: [] };
    }
    for (const [q, r, src, a] of tags) {
      const o = r.f || r.app, name = r.f ? flowName(r.f) : r.app.name, on = src.shown >= LIT, pc = protoCol(src.proto);
      g.globalAlpha = a;
      pill(g, q[0], q[1] - 15, on ? `${name} · ${rateTxt(src.shown, o.est)}` : name, { size: 11, dot: pc, border: rgba(pc, 0.55), col: on ? "#f5f5f7" : "#98989f" });
    }
    g.globalAlpha = 1;
    FOCUS_PICK = peers.map(([pid, px, py]) => [pid, P(px, py, TOPZ[M.nodes[pid].kind] * 0.4), M.nodes[pid].kind === "room" ? 48 : 44]);
  }

  /* ---------- focus sur une pièce (maquette, iso.js : slotX, hub, drawFocus) ----------
     Le point d'accès de la pièce (HUB) prend la place de la machine ouverte ; ses objets (CX.roomSlots, 8 au plus) sont posés
     en grand sur le sol de la pièce, chacun à la place que donne son rang (slotX) ; chacun est relié au point d'accès par un
     fil : allumé à la couleur du protocole et parcouru de paquets quand il échange, éteint sinon, estompé s'il est hors ligne.
     Les fils partent du côté droit du point d'accès et courent devant les objets, chacun dans son couloir (wirePts) : aucun
     fil n'en croise un autre. Les câbles de la pièce (CX.neigh : le switch, le routeur, le répéteur, ceux que la carte trace
     vers elle) arrivent devant elle, chacun à une place fixe, avec son texte (roomCable : port et mesure, « Wi-Fi de la
     box », « Wi-Fi du répéteur », « chemin à confirmer ») ; les brins de leur piste arrivent au point d'accès par l'avant, à
     gauche des fils. Un fil fantôme part du point d'accès vers le fond et sort par le muret de gauche, seulement si un câble
     de la pièce n'est pas mesuré : ce qui va droit vers Internet par lui n'est pas compté (un câble mesuré le compte dans
     son « non attribué »). Aucune place ne dépend du débit ni de la présence de l'instant. */
  const HUB = [4, 5], ROOM = { x0: 2.5, x1: 14, y0: 3.75, y1: 7 };
  const slotX = (i, m) => 6.2 + i * Math.min(1.5, 6.6 / Math.max(1, m - 1));   // place d'un objet (maquette)
  /* places des câbles, en escalier vers l'avant droit (routeur, répéteur, switch) : l'étiquette de chacun est posée sous
     lui, devant la pièce où rien d'autre n'est dessiné, et passe à gauche de l'appareil suivant ; le switch, au texte le
     plus long (ports et mesure, jusqu'à 430 pixels), est le dernier : rien ne se trouve sous son étiquette */
  const ROOM_PEER = { box: [3.9, 9], repeater: [7.2, 9], switch: [10.5, 9] };
  /* brins : du rattachement jusqu'au centre du point d'accès (caché par lui), dans le sens de la piste « <rattachement>-lanN ».
     Ils partent de l'arrière de l'appareil, vers le fond : jamais sous une étiquette de câble. Emboîtés, ils ne se croisent
     pas : celui du répéteur passe derrière le routeur, celui du switch derrière les deux, tous devant les couloirs des fils
     (le dernier est à y = 6,45) ; leurs dernières colonnes (x = 4,2 et 4,4) finissent sous le point d'accès. */
  const ROOM_ROUTE = { box: [[3.9, 8.47], [3.9, 5.2], [4, 5]], repeater: [[7.2, 8.5], [7.2, 7.05], [4.2, 7.05], [4.2, 5.2], [4, 5]],
    switch: [[10.5, 8.45], [10.5, 6.75], [4.4, 6.75], [4.4, 5.2], [4, 5]] };
  /* texte d'un câble de pièce : celui du câble au sol (cableText : port et mesure, « non mesuré »), précédé du Wi-Fi qui le
     porte pour la box et le répéteur ; « chemin à confirmer » seul si la pièce n'a pas de rattachement sûr */
  const ROOM_WIFI = { box: "Wi-Fi de la box", repeater: "Wi-Fi du répéteur" };
  function roomCable(via, e) {
    if (!e) return "à confirmer";
    if (e.unsure || !Object.hasOwn(ROOM_WIFI, via)) return cableText(e);
    return ROOM_WIFI[via] + " · " + cableText(e);
  }
  const GHOST = [[4, 4.85], [1, 4.85]];   // fil fantôme : sort du point d'accès par l'arrière gauche, puis traverse le muret de gauche
  /* hauteur d'un objet posé (mêmes mesures que gadget) */
  function gadTop(icon, s) {
    const [shape, w0, , h0, kb] = GAD[Object.hasOwn(GAD, icon) ? icon : "boitier"];
    return (h0 + (shape === "screen" ? (kb ? 0.03 : w0 > 0.4 ? 0.1 : 0) : 0)) * s;
  }
  /* un groupe (« Prises ×3 ») : jusqu'à trois exemplaires plus petits, l'un derrière l'autre, chacun pour l'un de ses
     appareils (dans l'ordre des noms) : un absent est estompé */
  const CLUSTER = { 2: [-0.17, 0.17], 3: [-0.3, 0, 0.3] };
  let RW = {}, RC = {}, roomId = null;   // RW : tracés de la pièce ouverte (« s|câble|protocole » : brin, « w|clé » : fil) ; RC[flux] : objets qui en reçoivent les paquets
  /* câble d'un flux de la pièce : le nœud voisin de la pièce sur son chemin (switch, box ou répéteur) ; roomFar : l'autre
     bout du flux (le serveur avec qui ses appareils échangent) */
  const roomPeer = (f) => (f.path[0] === roomId ? f.path[1] : f.path[f.path.length - 2]);
  const roomFar = (f) => (f.path[0] === roomId ? f.path[f.path.length - 1] : f.path[0]);
  /* paquets : un flux de la pièce parcourt le brin de son câble, puis le fil d'un objet qui échange ce protocole avec son
     serveur (choisi au hasard, au prorata de son débit) ; dans l'autre sens, le fil puis le brin */
  function pickWire(c) {
    let r = Math.random() * c.reduce((a, x) => a + x[1], 0);
    for (const [k, w] of c) { r -= w; if (r <= 0) return k; }
    return c[c.length - 1][0];
  }
  function rseg(p, s) {
    const f = p.f, toRoom = (p.dir > 0) === (f.path[0] !== roomId), two = scRoom.segs(f) === 2;
    if (!(two && (toRoom ? s === 1 : s === 0))) return { L: RW["s|" + roomPeer(f) + "|" + f.proto], fwd: toRoom };
    if (!p.wk || !RW["w|" + p.wk]) p.wk = pickWire(RC[f.id]);
    return { L: RW["w|" + p.wk], fwd: toRoom };
  }
  const scRoom = {
    segs: (f) => (!roomId || !f.path.includes(roomId) || !RW["s|" + roomPeer(f) + "|" + f.proto] ? 0 : RC[f.id] && RC[f.id].length ? 2 : 1),
    len: (p, s) => rseg(p, s).L.len,
    load: (p) => { const e = M.edges[roomPeer(p.f) + "-" + roomId]; return (e && e.load) || 0; },
    point(p, s, d) { const { L, fwd } = rseg(p, s); return along(L, fwd ? d : L.len - d); },
  };
  const ROOM_CAM = [136, 540, -15];                    // cadrage d'une pièce ouverte (le contenu centré dans la scène)
  /* milieu du sol de la pièce, sur la rangée des objets, en pixels du monde et sans parallaxe : le point que views.js
     amène au centre de l'écran quand la scène est plus large que lui (téléphone) */
  const roomMid = () => { const [t, ox, oy] = ROOM_CAM, x = (ROOM.x0 + ROOM.x1) / 2, y = HUB[1]; return [ox + (x - y) * t / 2, oy + (x + y) * t / 4]; };
  /* fil de l'objet de rang i parmi m, posé en x, depuis le centre du point d'accès (caché par lui). Le premier objet est
     relié tout droit. Les suivants sortent par la face avant droite, de plus en plus en avant ; chacun descend dans sa
     colonne (entre le point d'accès et le premier objet, de plus en plus à gauche), court dans son couloir devant les objets
     (de plus en plus en avant), puis rejoint son objet : aucun fil n'en croise un autre. */
  function wirePts(i, m, x) {
    if (i === 0) return [[4, 5], [x, 5]];
    const k = m > 2 ? (i - 1) / (m - 2) : 0, py = 5.06 + k * 0.24, cx = 5.5 - k * 0.85, ly = 5.55 + (i - 1) * 0.15;
    return [[4, 5], [4, py], [cx, py], [cx, ly], [x, ly], [x, 5.3]];
  }
  /* point d'accès au réseau de la pièce (maquette, hub) : un voyant par objet, vert si l'un de ses appareils est présent ;
     ondes seulement si quelqu'un est là */
  function hub(g, n, slots, t) {
    const [x, y] = HUB, c = n.col, m = slots.length, on = slots.some((o) => o.present > 0);
    pad(g, x, y, 0.78, c, on, null, t);
    if (on) for (let j = 0; j < 2; j++) { const fr = (t * 0.4 + j / 2) % 1; ring(g, x, y, 0.4 + fr * 0.75, 0.2, rgba(c, (1 - fr) * 0.45), 1.3); }
    const f = box(g, x, y, 0.9, 0.7, 0.2, 0, c);
    slots.forEach((o, i) => led(g, f.L(m > 1 ? 0.14 + i * (0.72 / (m - 1)) : 0.5, 0.5), "#30D158", o.present > 0, 10));
  }
  /* seconde ligne d'un objet : liaison (« Wi-Fi », « Wi-Fi box », « Wi-Fi répéteur » ou « filaire », si elle est connue) puis état : son débit avec les
     serveurs (« ≈ » si estimé), « rien vers les serveurs » ou « hors ligne » ; un groupe : « 2/3 présents » puis débit ou
     « rien vers les serveurs », ou « hors ligne » si aucun n'est là. Un serveur injoignable (CX.devState) : « à confirmer »
     au lieu de « rien vers les serveurs ». Jamais « au repos » ni « 0 o/s ». Carte en attente : aucun état ni aucun compte
     de présents, comme pour l'étiquette de la pièce (sub2) ; la liaison seule reste. */
  function slotSub(o, shown) {
    const val = () => rateTxt(shown >= 1 ? shown : o.rate, o.est);
    if (o.n > 1) {
      if (M.waiting) return null;
      if (!o.present) return CX.DEV_WORD.off;
      return `${o.present}/${o.n} présents · ${o.rate > 0 ? val() : CX.DEV_WORD[CX.blind(M.nodes).length ? "unsure" : "quiet"]}`;
    }
    const d = o.devs[0], st = CX.devState(d, M.nodes), via = CX.linkWord(d);
    const what = M.waiting ? "" : st === "rate" ? val() : CX.DEV_WORD[st];
    return [via, what].filter(Boolean).join(" · ") || null;
  }
  const GHOST_TXT = "direct vers Internet · non mesuré";
  function drawRoom(g, V, t, dt, id, fm, live) {
    const [dx, dy] = par(V); cam(ROOM_CAM[0], ROOM_CAM[1] - dx, ROOM_CAM[2] - dy);
    gridFloor(g);
    const n = M.nodes[id];
    if (!n || !fm) return;                               // la pièce vient de quitter la carte : seule sa sortie en fondu reste
    roomId = id;
    const slots = fm.slots, m = slots.length, hov = V.hover, td = CX.REDUCED ? 0 : t, wait = M.waiting, c = n.col;
    const step = m > 1 ? slotX(1, m) - slotX(0, m) : 1.5, s = Math.min(2, step / 0.68);
    RW = {}; RC = {};
    const { x0, x1, y0, y1 } = ROOM;                     // le sol de la pièce et ses deux murets (maquette)
    quad(g, P(x0, y0), P(x1, y0), P(x1, y1), P(x0, y1), rgba(c, 0.05), rgba(c, 0.28));
    quad(g, P(x0, y0), P(x1, y0), P(x1, y0, 0.5), P(x0, y0, 0.5), rgba(c, 0.05), rgba(c, 0.22));
    quad(g, P(x0, y0), P(x0, y1), P(x0, y1, 0.5), P(x0, y0, 0.5), rgba(c, 0.035), rgba(c, 0.22));
    const gh = fm.ghost ? floor(GHOST) : null;          // fil fantôme : jamais allumé, seulement si un câble n'est pas mesuré
    if (gh) { idle(g, gh, 0.9, [2, 6]); g.globalAlpha = 1; }
    /* fils des objets : allumés à la couleur du protocole de leur lien le plus fort quand le débit affiché de leurs appareils
       présents atteint le seuil d'allumage (CX.LIT, le même que pour un appareil, un brin ou une barre), éteints sinon,
       estompés si personne n'est là */
    const objs = slots.map((o, i) => {
      const x = slotX(i, m), on = o.devs.filter((d) => d.present), shown = on.reduce((a, d) => a + (d.shown || 0), 0);
      let ab = 0, ba = 0;
      for (const d of on) for (const l of d.links) { ab += CX.num(l.ab) || 0; ba += CX.num(l.ba) || 0; }
      const L = floor(wirePts(i, m, x)); RW["w|" + o.key] = L;
      return { o, x, L, shown, sg: ab >= ba ? 1 : -1, lit: !wait && o.present > 0 && shown >= LIT };
    });
    for (const q of objs) {
      const a = q.o.present ? 1 : 0.32;
      if (q.lit) line(g, q.L, strandW(q.shown), q.o.proto ? protoCol(q.o.proto) : c, q.shown, q.sg, td, a, q.o.est ? EST : null);
      else idle(g, q.L, a);
    }
    /* brins des câbles de la pièce : ceux de leur piste, du rattachement vers le point d'accès (sens « ab » de la piste) ;
       un câble au chemin à confirmer en tirets courts */
    const peers = fm.peers.filter((p) => Object.hasOwn(ROOM_PEER, p));
    for (const p of peers) {
      const e = M.edges[p + "-" + id], R = ROOM_ROUTE[p], a = hov && hov !== p ? 0.35 : 1, lv = e ? e.strands.filter((x) => x.w > 0) : [];
      const dash = (est) => (e && e.unsure ? UNSURE : est ? EST : null);
      if (e) for (const x of e.strands) RW[`s|${p}|${x.proto}`] = floor(offs(R, x.off / (T * 0.5)));
      if (!lv.length) { idle(g, floor(R), a, dash(e && e.est && !e.dead && !wait)); continue; }
      for (const x of lv) line(g, RW[`s|${p}|${x.proto}`], x.w, protoCol(x.proto), x.shown, x.ab >= x.ba ? 1 : -1, td, a, dash(x.est));
    }
    g.globalAlpha = 1;
    /* paquets d'un flux : vers les objets dont un appareil présent a ce lien (même serveur, protocole, application) */
    for (const f of M.flows) {
      if (!f.path.includes(id)) continue;
      const peer = roomFar(f), cand = [];
      for (const q of objs) {
        let w = 0;
        for (const d of q.o.devs) if (d.present) for (const l of d.links) {
          if (l.host === peer && l.proto === f.proto && (l.app || null) === (f.app || null)) w += CX.num(l.rate) || (CX.num(l.ab) || 0) + (CX.num(l.ba) || 0);
        }
        if (w > 0) cand.push([q.o.key, w]);
      }
      RC[f.id] = cand;
    }
    /* objets, point d'accès et serveurs, du fond vers l'avant. Un groupe : jusqu'à trois exemplaires plus petits, l'un
       derrière l'autre (ses trois premiers appareils par nom) */
    const items = [], tops = {}, pa = {}, PK = 0.85, spots = {}, litDevs = [];
    items.push({ z: HUB[0] + HUB[1], draw: () => { g.globalAlpha = 1; hub(g, n, slots, td); } });
    for (const q of objs) {
      const list = q.o.n > 1 ? q.o.devs.slice(0, 3) : q.o.devs, ks = q.o.n > 1 ? 0.8 * s : s, dy3 = CLUSTER[list.length] || [0];
      tops[q.o.key] = Math.max(...list.map((d) => gadTop(d.icon, ks)));
      spots[q.o.key] = P(q.x, HUB[1], 0);
      list.forEach((d, j) => items.push({ z: q.x + HUB[1] + dy3[j], draw: () => { g.globalAlpha = 1; if (gadget(g, d, q.x, HUB[1] + dy3[j], ks, c, td, 0)) litDevs.push(d.id); } }));
    }
    for (const p of peers) {
      // un câble sans échange en ce moment reste à sa place, en retrait ; appareil injoignable : `device` l'éteint déjà
      const [px, py] = ROOM_PEER[p], quiet = !fm.live[p] && M.nodes[p].up !== false && !wait;
      pa[p] = glide(`${id}|pa|${p}`, quiet && hov !== p ? 0.5 : 1, dt);
      items.push({ z: px + py, draw: () => { g.globalAlpha = pa[p]; device(g, M.nodes[p], px, py, PK, td, hov === p); } });
    }
    items.sort((a, b) => a.z - b.z).forEach((it) => it.draw());
    g.globalAlpha = 1;
    if (live) particles(g, V, scRoom, dt);
    const subs = {}, lbl = {}, box1 = (r) => [r[0] - r[2] / 2, r[1], r[2], r[3]];
    /* étiquette d'un câble : l'appareil qui le porte (Switch, Routeur, Répéteur), puis le texte du câble, sous l'appareil
       (ROOM_PEER) ; gardée dans la scène */
    for (const p of peers) {
      const nd = M.nodes[p], [px, py] = ROOM_PEER[p], q = P(px, py, 0);
      subs[p] = roomCable(p, M.edges[p + "-" + id]);
      g.globalAlpha = 0.4 + 0.6 * pa[p];
      const w = labelW(g, nd.label, subs[p]), x = Math.min(Math.max(q[0], w / 2 + 4), W - w / 2 - 4);
      lbl[p] = box1(label(g, x, q[1] + 66, nd.label, subs[p], nd.up === false ? OFF : nd.col));
    }
    g.globalAlpha = 1; g.font = `600 13px ${SANS}`;
    const hp = P(HUB[0], HUB[1], 0.9);                   // la pièce : au-dessus de son point d'accès
    subs[id] = sub2(n);
    lbl[id] = box1(label(g, hp[0], hp[1], fit(g, n.label, ROOM_NAME), subs[id], c));
    if (gh) {
      const ge = gh.pts[gh.pts.length - 1], gw = pill(g, ge[0], ge[1] - 14, GHOST_TXT, { size: 11, col: "#98989f", border: "rgba(255,255,255,.2)" });
      subs.direct = GHOST_TXT; lbl.direct = [ge[0] - gw / 2, ge[1] - 24, gw, 20];
    }
    /* étiquettes des objets : en escalier, reliées à leur objet par un trait. Chacune est calée à gauche sur son trait et
       s'étend vers la droite ; la première est la plus haute, et chaque suivante est au moins 46 pixels plus bas (une
       étiquette fait 40 pixels) : aucune ne couvre sa voisine, ni le trait d'un autre objet, ni un objet. Sa hauteur ne
       dépend que du rang de l'objet et du nombre d'objets, jamais du débit. */
    const zt = m ? Math.max(...slots.map((o) => tops[o.key])) : 0, rise = Math.max(0, (46 - step * T / 4) / ZU);
    for (const [i, q] of objs.entries()) {
      const o = q.o, l2 = slotSub(o, q.shown), off = !o.present, col = off ? OFF : q.lit && o.proto ? protoCol(o.proto) : c;
      const b = P(q.x, HUB[1], tops[o.key] + 0.05), top = P(q.x, HUB[1], zt + 0.35 + (m - 1 - i) * rise);
      g.globalAlpha = off ? 0.7 : 1;
      g.beginPath(); g.moveTo(b[0], b[1]); g.lineTo(top[0], top[1]); g.strokeStyle = rgba(col, 0.45); g.lineWidth = 1; g.stroke();
      g.font = `600 13px ${SANS}`;
      const l1 = fit(g, o.label, 190), w = labelW(g, l1, l2);
      lbl[o.key] = box1(label(g, top[0] - 16 + w / 2, top[1], l1, l2, col));
      subs[o.key] = l2;
    }
    g.globalAlpha = 1;
    if (live) {
      SUBS = subs; LBL = lbl; ROOMS = []; TIPS = { ends: [], peers: {}, slab: 0 };
      SPOTS = spots; GLOW = { wires: objs.filter((q) => q.lit).map((q) => q.o.key), devs: litDevs };
    }
    FOCUS_PICK = peers.map((p) => [p, P(ROOM_PEER[p][0], ROOM_PEER[p][1], TOPZ[M.nodes[p].kind] * 0.4), 44]);
  }

  /* ---------- transitions : fondu et zoom entre deux scènes (maquette, iso.js) ---------- */
  let focus = null, FM = null, tr = 1, pivot = [W / 2, H / 2], old = null, buf = null;
  function init() { M = null; LN.clear(); GL.clear(); focus = null; FM = null; tr = 1; old = null; SUBS = {}; LBL = {}; ROOMS = []; TIPS = { ends: [], peers: {}, slab: 0 }; SPOTS = {}; GLOW = { wires: [], devs: [] }; }
  function setModel(m, fm) { M = m; FM = fm || null; }
  function setFocus(id, fm) {
    const at = focus && id ? null : id || focus;       // entrée ou sortie : le zoom se fait autour de la machine
    if (at && GP[at]) { cam(...OVER); pivot = P(GP[at][0], GP[at][1], 0.6); }
    focus = id; FM = fm || null; tr = CX.REDUCED ? 1 : 0; CX.parts.reset();
  }
  function scene(g, V, t, dt, which, live) {
    if (!which) drawOver(g, V, t, dt, live);
    else (CX.isIslet(which.id) ? drawRoom : drawFocus)(g, V, t, dt, which.id, which.fm, live);
  }
  function draw(g, V, dt, t) {
    if (!M) return;
    NOW = t;
    const cur = focus ? { id: focus, fm: FM } : null;
    if (tr >= 1) { old = cur; return scene(g, V, t, dt, cur, true); }
    tr = Math.min(1, tr + dt / 0.75);
    const cv = g.canvas; if (!buf) buf = document.createElement("canvas");
    if (buf.width !== cv.width || buf.height !== cv.height) { buf.width = cv.width; buf.height = cv.height; }
    const b = buf.getContext("2d"), m = g.getTransform(), e = CX.ease(tr);
    const comp = (which, a, zoom, live) => {
      if (a < 0.01) return;
      b.setTransform(1, 0, 0, 1, 0, 0); b.globalAlpha = 1; b.globalCompositeOperation = "source-over"; b.clearRect(0, 0, buf.width, buf.height); b.setTransform(m);
      scene(b, V, t, dt, which, live);
      const px = m.a * pivot[0] + m.e, py = m.d * pivot[1] + m.f;
      g.save(); g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = a; g.translate(px, py); g.scale(zoom, zoom); g.translate(-px, -py); g.drawImage(buf, 0, 0); g.restore();
    };
    const into = !!cur && !old, out = !cur;              // on entre dans une machine, ou on en sort
    comp(old, 1 - CX.smooth(0, 0.55, tr), into ? 1 + 0.9 * e : out ? 1 - 0.12 * e : 1, false);
    comp(cur, CX.smooth(0.4, 1, tr), into ? 0.82 + 0.18 * e : out ? 1.5 - 0.5 * e : 1, tr > 0.5);
    if (tr >= 1) old = cur;
  }
  /* emprise au sol de chaque objet de la vue d'ensemble, en cases : [x0, y0, x1, y1]. Une machine : son socle et le cadre
     autour (0,16 case) ; un emplacement d'îlot (lan1 … lan6, qu'il soit occupé ou non) : sa dalle et son cadre. Sert au
     contrôle des tracés (tools/visu-flux.js) : aucun ne coupe l'emprise d'un objet autre que ses deux bouts. */
  function feet() {
    const out = {}, q = 0.16;
    for (const id in GP) {
      const [x, y] = GP[id];
      if (CX.isIslet(id)) { const w = 1.2 * RK + q, d = 0.75 * RK + q; out[id] = [x - w, y - d, x + w, y + d]; continue; }
      const r = padR(M && M.nodes[id] ? M.nodes[id].kind : null) + q;
      out[id] = [x - r, y - r, x + r, y + r];
    }
    return out;
  }
  /* tracés au sol, en lecture seule (contrôles) */
  const ROUTES = Object.freeze(Object.fromEntries(Object.entries(ROUTE).map(([k, v]) => [k, Object.freeze(v.map((p) => Object.freeze(p.slice())))])));
  /* points cliquables de la scène courante (coordonnées du monde) : ceux que `pick` reconnaît */
  function anchors() {
    const out = {};
    if (!M) return out;
    if (focus) { for (const [id, p] of FOCUS_PICK) out[id] = p; return out; }
    for (const id of drawn()) out[id] = P(GP[id][0], GP[id][1], TOPZ[M.nodes[id].kind] * 0.45);
    return out;
  }
  function pick(x, y) {
    if (!M) return null;
    let hit = null, best = 1e9;
    if (focus) { for (const [id, p, r] of FOCUS_PICK) { const d = Math.hypot(x - p[0], y - p[1]); if (d < r && d < best) { best = d; hit = id; } } return hit; }
    for (const id of drawn()) {
      const n = M.nodes[id], room = n.kind === "room", p = P(GP[id][0], GP[id][1], TOPZ[n.kind] * 0.45);
      const d = Math.hypot(x - p[0], (y - p[1]) * (room ? 1.7 : 0.8)); if (d < (room ? 74 : 58) && d < best) { best = d; hit = id; }
    }
    return hit;
  }
  return { init, setModel, setFocus, draw, pick, anchors, roomMid, ROUTES, feet, cableText, roomCable, dim: () => DIM.slice(), pills: () => ({ ...PILLS }),
    leds: () => LEDS.slice(), subs: () => ({ ...SUBS }), labels: () => ({ ...LBL }), rooms: () => ROOMS.slice(),
    tips: () => ({ ends: TIPS.ends.map((e) => e.slice()), peers: { ...TIPS.peers }, slab: TIPS.slab }),
    spots: () => Object.fromEntries(Object.entries(SPOTS).map(([k, p]) => [k, p.slice()])), glow: () => ({ wires: GLOW.wires.slice(), devs: GLOW.devs.slice() }) };
})();
