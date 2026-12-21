/* InfraDash — Flux live, circuit en relief : outils de dessin, modèle de travail, paquets et moteur `Circuit`.
   Porté de la maquette validée (docs/superpowers/specs/2026-12-11-flux-live-maquette : data.js pour les outils et les
   paquets, main.js pour le canevas et la souris). Le dessin lui-même (`CX.Iso`) est dans circuit-iso.js.
   Seuls `CX` et `Circuit` sont globaux : tout le reste vit dans la fonction englobante, pour ne pas heurter les noms de
   l'app (`TAU`, `sprite`, `REDUCED`…). Données : la carte des flux (`S.flowmap`, infradash/flowmap.py) ; une valeur
   absente (`null`) n'est jamais dessinée comme un chiffre. */
"use strict";

const [CX, Circuit] = (() => {
  const TAU = Math.PI * 2;
  const W = 1360, H = 850;                       // taille du « monde » dessiné, mis à l'échelle de la scène
  const RM = matchMedia("(prefers-reduced-motion: reduce)");

  /* ------------------------------------------------------------------ outils (maquette, data.js) */
  const lerp = (a, b, t) => a + (b - a) * t;
  const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  const smooth = (a, b, v) => { const t = clamp((v - a) / (b - a), 0, 1); return t * t * (3 - 2 * t); };
  const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
  const inten = (rate) => (rate > 0 ? Math.log10(1 + rate / 800) : 0);     // 1 ko/s ≈ 0,35 · 100 ko/s ≈ 2,1 · 10 Mo/s ≈ 4,1
  /* seuil d'allumage, en octets par seconde, le seul de la vue (scène et panneau, views.js) : à partir de lui, un brin, un
     fil, une barre ou un appareil s'allume et porte des paquets ; en dessous, il reste éteint */
  const LIT = 300;
  const strandW = (rate) => (rate < LIT ? 0 : 1.4 + 1.9 * inten(rate));     // épaisseur d'un brin, en pixels du monde
  function rgba(hex, a) { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${clamp(a, 0, 1).toFixed(3)})`; }
  function mix(h1, h2, t) {
    const a = parseInt(h1.slice(1), 16), b = parseInt(h2.slice(1), 16);
    const c = (s) => Math.round(lerp((a >> s) & 255, (b >> s) & 255, t));
    return "#" + ((1 << 24) | (c(16) << 16) | (c(8) << 8) | c(0)).toString(16).slice(1);
  }
  /* seuils de charge d'un port (spec § 5.1) : chargé au-delà de 60 %, saturé au-delà de 85 % */
  const BUSY = 0.6, SAT = 0.85;
  const heatCol = (u) => (u > SAT ? "#FF453A" : u > BUSY ? "#FF9F0A" : "#30D158");
  const STATE_COL = { busy: "#FF9F0A", sat: "#FF453A" };
  const SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, system-ui, sans-serif';
  const MONO = "ui-monospace, SFMono-Regular, Menlo, Consolas, monospace";

  /* pastille lumineuse pré-calculée par couleur (dessinée en mode additif : c'est elle qui fait « briller » les paquets) */
  const SPR = {};
  function sprite(col) {
    if (SPR[col]) return SPR[col];
    const c = document.createElement("canvas"); c.width = c.height = 64;
    const g = c.getContext("2d"), gr = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    gr.addColorStop(0, rgba(col, 1)); gr.addColorStop(0.18, rgba(col, 0.75)); gr.addColorStop(0.45, rgba(col, 0.18)); gr.addColorStop(1, rgba(col, 0));
    g.fillStyle = gr; g.fillRect(0, 0, 64, 64);
    return (SPR[col] = c);
  }
  /* rectangle arrondi ; repli tracé à la main pour les navigateurs sans `roundRect` */
  function rr(g, x, y, w, h, r) {
    g.beginPath();
    if (typeof g.roundRect === "function") { g.roundRect(x, y, w, h, r); return; }
    r = Math.max(0, Math.min(r, w / 2, h / 2));
    g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r);
    g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath();
  }
  /* petite étiquette arrondie centrée sur (x, y) ; renvoie sa largeur */
  function pill(g, x, y, txt, o = {}) {
    const fs = o.size || 11.5, padX = o.pad || 8, hh = fs + 9;
    g.font = `${o.weight || 500} ${fs}px ${o.mono ? MONO : SANS}`;
    const tw = g.measureText(txt).width, dot = o.dot ? 11 : 0, w = tw + padX * 2 + dot;
    rr(g, x - w / 2, y - hh / 2, w, hh, hh / 2);
    g.fillStyle = o.bg || "rgba(16,16,19,.86)"; g.fill();
    g.strokeStyle = o.border || "rgba(255,255,255,.14)"; g.lineWidth = 1; g.stroke();
    if (o.dot) { g.fillStyle = o.dot; g.beginPath(); g.arc(x - w / 2 + padX + 3, y, 3, 0, TAU); g.fill(); }
    g.fillStyle = o.col || "#f5f5f7"; g.textAlign = "left"; g.textBaseline = "middle";
    g.fillText(txt, x - w / 2 + padX + dot, y + 0.5);
    return w;
  }
  const protoOf = (p) => (typeof p === "string" && Object.hasOwn(PROTO, p) ? PROTO[p] : PROTO.tcp);   // protocole inconnu : couleur neutre
  const protoCol = (p) => protoOf(p)[0];
  const protoName = (p) => protoOf(p)[1];
  const num = (x) => (typeof x === "number" && isFinite(x) ? x : null);

  /* ------------------------------------------------------------------ modèle de travail du dessin */
  /* objet dessiné et couleur de chaque nœud de la carte (positions : circuit-iso.js). Le switch est un boîtier plat à
     16 voyants, le répéteur une petite borne Wi-Fi ; Home Assistant est le boîtier domotique (sa maison). */
  const DRAW = { internet: ["globe", "#AEAEB2"], box: ["router", "#4A9EFF"], switch: ["switch", "#C7C7CC"], repeater: ["ap", "#7FB8FF"],
    homelab: ["rack", "#64D2FF"], nas: ["nas", "#BF5AF2"], clawhost: ["mini", "#FF375F"], ha: ["house", "#A3D977"], vps: ["cloud", "#7D7AFF"],
    mobile: ["phone", "#30D158"] };
  const LABELS = { internet: "Internet", box: "Routeur", switch: "Switch", repeater: "Répéteur", homelab: "Homelab", nas: "NAS Unraid",
    clawhost: "clawhost", ha: "Home Assistant", vps: "VPS", mobile: "Mobiles (Tailscale)" };
  const PORT_OF = { homelab: "homelab", nas: "nas", clawhost: "clawhost", internet: "fibre" };   // port mesuré de chaque nœud
  /* squelette physique, si la carte n'envoie pas ses pistes : routeur, switch, serveurs, Home Assistant, répéteur, puis les
     deux arcs Tailscale du homelab (même ordre que flowmap.py) */
  const TRACKS = [["internet", "box"], ["box", "nas"], ["box", "switch"], ["switch", "homelab"], ["switch", "clawhost"], ["switch", "ha"],
    ["switch", "repeater"], ["homelab", "vps"], ["homelab", "mobile"]];
  /* îlots de la carte : pièces ou familles d'appareils, six au plus, toujours dans l'ordre lan1 … lan6 (teinte neutre).
     Liste figée : exportée (CX.ISLETS), elle ne peut être modifiée ni par une vue ni par la console */
  const ISLETS = Object.freeze(["lan1", "lan2", "lan3", "lan4", "lan5", "lan6"]), ROOM_COL = "#D7DBE2";
  const isIslet = (id) => typeof id === "string" && ISLETS.includes(id);
  const txt = (x, alt) => (typeof x === "string" && x ? x : alt);

  /* M.nodes[id] : nœud de la carte + kind (objet dessiné) + col + port ; M.edges[id] : pistes, brins côte à côte ;
     M.flows : flux + edges (pistes dans l'ordre du chemin) + shown (débit affiché) ; M.apps[id].rate : ce qui quitte la
     machine quand on sait le séparer (`out`), sinon tout son débit, comme le panneau ; M.bars[serveur] : ses 4 applications
     les plus bavardes sur cette valeur (le moteur les remplace par un classement à place tenue, calmBars) ; M.top : premier
     du classement ; M.rooms : îlots de la carte (lan1 … lan6, ceux qu'elle envoie), leurs nœuds portent `devs`, leurs
     appareils dans l'ordre reçu ; M.devices[id] : les mêmes appareils, par identifiant. `prev` (modèle précédent) garde les
     débits affichés.
     Une piste porte aussi sa mesure de câble (`meas` : { ab, ba, est, src, cap }, ab = reçu par le bout b, ba = émis par
     lui, null si inconnu ; `meas` vaut null pour un câble sans compteur), ses ports du switch (`ports`) et `unsure` (pièce
     dont le chemin est à confirmer). M.switch : état du switch publié par la carte ({ state, ports }), « off » s'il n'est pas
     relevé (aucun port connu). */
  /* mesure d'un câble telle que la carte l'envoie : un objet { ab, ba, est, src, cap } (débit inconnu : null), ou null */
  const measOf = (m) => (m && typeof m === "object" ? { ab: num(m.ab), ba: num(m.ba), est: !!m.est, src: txt(m.src, null), cap: num(m.cap) } : null);
  const portsOf = (l) => (Array.isArray(l) ? l.filter((n) => Number.isInteger(n) && n > 0) : []);
  /* piste `id` d'une carte : celle du modèle de travail (M.edges), ou celle de la carte reçue (son tableau `tracks`), ramenée
     à { id, a, b, meas, ports, unsure, strands } comme dans le modèle ; null si la carte ne l'a pas. Sert au voisinage d'une
     pièce (neigh) et aux tuiles de câble du panneau (views.js), qui lisent la carte reçue. */
  function trackOf(fm, id) {
    const src = fm && typeof fm === "object" ? fm : {};
    if (src.edges && typeof src.edges === "object") return Object.hasOwn(src.edges, id) ? src.edges[id] : null;
    const t = Array.isArray(src.tracks) ? src.tracks.find((x) => x && typeof x === "object" && (x.id || x.a + "-" + x.b) === id) : null;
    return t ? { id, a: t.a, b: t.b, meas: measOf(t.meas), ports: portsOf(t.ports), unsure: t.unsure === true,
      strands: (Array.isArray(t.strands) ? t.strands : []).filter((s) => s && typeof s === "object")
        .map((s) => ({ proto: String(s.proto || "tcp"), ab: num(s.ab) || 0, ba: num(s.ba) || 0, est: !!s.est })) } : null;
  }
  /* état du switch : « ok » (relevé frais), « stale » (relevé ancien), « off » (non relevé : aucun port connu) ; ports triés
     par numéro, sans doublon. Un port n'est actif que si la carte le dit (`up` vrai). */
  function switchOf(sw) {
    const s0 = sw && typeof sw === "object" ? sw : {}, seen = new Set(), ports = [];
    for (const p of Array.isArray(s0.ports) ? s0.ports : []) {
      if (!p || typeof p !== "object" || !Number.isInteger(p.n) || p.n < 1 || seen.has(p.n)) continue;
      seen.add(p.n);
      ports.push({ n: p.n, up: p.up === true, label: txt(p.label, ""), role: txt(p.role, null), speed: num(p.speed), rx: num(p.rx), tx: num(p.tx) });
    }
    ports.sort((x, y) => x.n - y.n);
    return { state: ports.length && (s0.state === "ok" || s0.state === "stale") ? s0.state : "off", ports };
  }
  function model(fm, prev) {
    const ok = !!fm && typeof fm === "object", src = ok ? fm : {};
    const nodes0 = src.nodes || {}, ports = src.ports || {};
    const M = { waiting: !ok || !!src.waiting, nodes: {}, edges: {}, flows: [], byId: {}, apps: {}, bars: {}, ports: {}, top: null, topFlow: null, topName: null,
      rooms: [], devices: Object.create(null) };       // sans prototype : un identifiant d'appareil n'y rencontre aucun nom hérité
    const shown = (rate, old) => (rate == null ? null : old && old.shown != null ? old.shown : rate);
    for (const id in DRAW) {
      const n0 = nodes0[id] && typeof nodes0[id] === "object" ? nodes0[id] : {}, rate = num(n0.rate);
      M.nodes[id] = { ...n0, id, type: n0.kind || null, kind: DRAW[id][0], col: DRAW[id][1], label: txt(n0.label, LABELS[id]),
        port: PORT_OF[id] ? ports[PORT_OF[id]] || null : null, rate, cpu: num(n0.cpu), present: num(n0.present),
        shown: shown(rate, prev && prev.nodes[id]) };
    }
    /* îlots : ceux que la carte envoie, dans l'ordre lan1 … lan6 ; `devs` = leurs appareils dans l'ordre reçu (jamais trié
       ici : la place d'un appareil sur sa dalle ne dépend que de ce rang, ni du débit ni de la présence) */
    const devs0 = Array.isArray(src.devices) ? src.devices.filter((d) => d && typeof d === "object" && typeof d.id === "string") : [];
    for (const id of ISLETS) {
      const n0 = nodes0[id];
      if (!n0 || typeof n0 !== "object") continue;
      const rate = num(n0.rate), devs = [];
      for (const d0 of devs0) {
        if (d0.islet !== id || M.devices[d0.id]) continue;
        const r = num(d0.rate), d = { ...d0, name: txt(d0.name, "Appareil"), icon: txt(d0.icon, "unknown"), present: d0.present === true, rate: r,
          est: !!d0.est, links: Array.isArray(d0.links) ? d0.links.filter((l) => l && typeof l === "object") : [], shown: shown(r, prev && prev.devices[d0.id]) };
        devs.push(d); M.devices[d.id] = d;
      }
      M.nodes[id] = { ...n0, id, type: "islet", kind: "room", col: ROOM_COL, label: txt(n0.label, "Pièce"), group: txt(n0.group, null), port: null,
        rate, est: !!n0.est, cpu: null, up: null, present: num(n0.present), total: num(n0.total), devs, shown: shown(rate, prev && prev.nodes[id]) };
      M.rooms.push(id);
    }
    for (const k of ["homelab", "nas", "clawhost", "fibre"]) M.ports[k] = ports[k] ? ports[k].state ?? null : null;
    M.switch = switchOf(src.switch);
    const has = (id) => typeof id === "string" && Object.hasOwn(M.nodes, id);
    const tracks = Array.isArray(src.tracks) && src.tracks.length ? src.tracks : TRACKS.map(([a, b]) => ({ id: a + "-" + b, a, b, strands: [] }));
    for (const t of tracks) {
      if (!t || !has(t.a) || !has(t.b)) continue;
      const id = t.id || t.a + "-" + t.b, old = prev && prev.edges[id];
      const e = { id, a: t.a, b: t.b, load: num(t.load), state: t.state ?? null, est: !!t.est, rate: num(t.rate), strands: [], flows: [], top: null,
        dead: M.nodes[t.a].up === false || M.nodes[t.b].up === false,   // un bout injoignable : piste au repos, sans chiffre
        meas: measOf(t.meas), ports: portsOf(t.ports), unsure: t.unsure === true };
      for (const s of t.strands || []) {
        const ab = num(s.ab) || 0, ba = num(s.ba) || 0, os = old && old.strands.find((x) => x.proto === s.proto);
        e.strands.push({ proto: String(s.proto || "tcp"), est: !!s.est, ab, ba, rate: ab + ba, shown: os ? os.shown : ab + ba, w: 0, off: 0 });
      }
      M.edges[id] = e;
    }
    const edgeOf = (a, b) => M.edges[a + "-" + b] || M.edges[b + "-" + a];
    for (const f0 of src.flows || []) {
      const path = Array.isArray(f0 && f0.path) ? f0.path : [], edges = [];
      for (let i = 0; i < path.length - 1; i++) { const e = edgeOf(path[i], path[i + 1]); if (!e) { edges.length = 0; break; } edges.push(e); }
      if (!edges.length) continue;
      const old = prev && prev.byId[f0.id], rate = num(f0.rate) || 0;
      const f = { ...f0, path, edges, rate, ab: num(f0.ab) || 0, ba: num(f0.ba) || 0, shown: old ? old.shown : rate,
        acc: old ? old.acc : [Math.random(), Math.random()], dead: edges.some((e) => e.dead) };
      M.flows.push(f); M.byId[f.id] = f;
      for (const e of edges) { e.flows.push(f); if (!e.top || f.rate > e.top.rate) e.top = f; }
    }
    for (const a of src.apps || []) {
      if (!a || !DRAW[a.host]) continue;
      const rate = num(a.out) ?? num(a.rate), old = prev && prev.apps[a.id], peers = (a.peers || []).slice().sort((x, y) => (y.rate || 0) - (x.rate || 0));
      M.apps[a.id] = { ...a, rate, proto: peers.length ? peers[0].proto : "tcp", shown: rate == null ? null : old && old.shown != null ? old.shown : rate };
    }
    for (const h of ["homelab", "nas", "clawhost"]) {
      M.bars[h] = Object.values(M.apps).filter((a) => a.host === h && a.rate != null).sort((x, y) => y.rate - x.rate || (x.name < y.name ? -1 : 1)).slice(0, 4);
    }
    const top = (src.rank || [])[0] || null;
    if (top) {
      M.top = top; M.topName = top.name || protoName(top.proto);
      M.topFlow = top.kind === "app" ? M.flows.filter((f) => f.kind === "app" && f.host === top.host && f.app === top.name).sort((x, y) => y.rate - x.rate)[0] || null
        : M.byId[top.id] || null;
    }
    return M;
  }

  /* le débit affiché rejoint la mesure en 1 s environ (pas de saut à chaque relevé) ; brins recalculés, décalés côte à côte */
  function step(M, dt) {
    const k = 1 - Math.exp(-dt * 4.5), go = (o) => { o.shown += (o.rate - o.shown) * k; if (Math.abs(o.shown - o.rate) < 0.5) o.shown = o.rate; };
    for (const f of M.flows) go(f);
    for (const id in M.nodes) { const n = M.nodes[id]; if (n.rate == null) n.shown = null; else go(n); }
    for (const id in M.apps) { const a = M.apps[id]; if (a.rate != null) go(a); }
    for (const id in M.devices) { const d = M.devices[id]; if (d.rate == null) d.shown = null; else go(d); }
    for (const id in M.edges) {
      const e = M.edges[id];
      let tot = 0;
      for (const s of e.strands) { go(s); s.w = e.dead || M.waiting ? 0 : strandW(s.shown); tot += s.w; }
      const live = e.strands.filter((s) => s.w > 0);
      tot += Math.max(0, live.length - 1) * 2.5;
      let off = -tot / 2;
      for (const s of e.strands) { s.off = off + s.w / 2; if (s.w > 0) off += s.w + 2.5; }
      e.shown = e.strands.reduce((a, s) => a + s.shown, 0);
    }
  }

  /* ------------------------------------------------------------------ affichage calme : des places qui ne s'agitent pas
     Sur un vrai réseau, les débits bougent à chaque relevé (toutes les 2 s) et un flux tombé à zéro n'est plus envoyé du tout :
     un classement refait à chaque fois sur le débit de l'instant change donc sans arrêt, et l'écran devient illisible.
     `steady` tient un classement à places fixes ; seules les hauteurs et les chiffres suivent la mesure.
       - le rang se décide sur un débit lissé (moyenne glissante sur une quinzaine de secondes), jamais sur l'instant ;
       - deux voisins n'échangent leurs places que si le second dépasse le premier de moitié, au plus toutes les 5 s ;
       - un nouveau venu prend une place libre en fin de liste ; liste pleine, il ne prend la place du plus faible que s'il
         le dépasse de moitié ;
       - un absent garde sa place `hold` secondes (0 : il part tout de suite) et n'en change pas entre-temps ;
       - sans relevé depuis plus d'une minute (onglet resté caché), le classement repart du relevé courant.
     st : état créé par steadyState() ; items : [{ key, rate }], les ex æquo gardent l'ordre fourni ; now : secondes ;
     o.max : nombre de places ; o.hold : secondes, ou fonction (clé) -> secondes. Renvoie les clés, dans l'ordre à afficher. */
  const CALM = { tau: 15, swap: 1.5, enter: 1.5, every: 5, floor: 300, hold: 20, stale: 60 };
  const steadyState = () => ({ ema: {}, seen: {}, order: [], t: null, moved: -1e9 });
  function steady(st, items, now, o = {}) {
    const max = o.max || Infinity, hold = typeof o.hold === "function" ? o.hold : () => o.hold || 0;
    if (st.t != null && (now < st.t || now - st.t > CALM.stale)) Object.assign(st, steadyState());
    const first = st.t == null, k = first ? 1 : 1 - Math.exp(-(now - st.t) / CALM.tau), here = new Set();
    st.t = now;
    for (const it of items) {
      here.add(it.key); st.seen[it.key] = now;
      st.ema[it.key] = it.key in st.ema ? st.ema[it.key] + (it.rate - st.ema[it.key]) * k : it.rate;
    }
    for (const key in st.ema) {
      if (here.has(key)) continue;
      if (now - st.seen[key] >= hold(key)) { delete st.ema[key]; delete st.seen[key]; } else st.ema[key] *= 1 - k;
    }
    const e = (key) => st.ema[key];
    st.order = st.order.filter((key) => key in st.ema);
    const placed = new Set(st.order);
    for (const key of items.map((it) => it.key).filter((key) => !placed.has(key)).sort((x, y) => e(y) - e(x))) {
      if (st.order.length < max) { st.order.push(key); continue; }
      let w = 0;
      for (let i = 1; i < st.order.length; i++) if (e(st.order[i]) < e(st.order[w])) w = i;
      if (e(key) > e(st.order[w]) * CALM.enter + CALM.floor) st.order[w] = key;
    }
    if (!first && now - st.moved >= CALM.every) {      // une passe, de la fin vers le début : un gros nouveau monte d'un coup
      let moved = false;
      for (let i = st.order.length - 1; i > 0; i--) {
        const up = st.order[i - 1], lo = st.order[i];
        if (!here.has(up) || !here.has(lo)) continue;   // un absent gardé ne change pas de place
        if (e(lo) > e(up) * CALM.swap + CALM.floor) { st.order[i - 1] = lo; st.order[i] = up; moved = true; }
      }
      if (moved) st.moved = now;
    }
    return st.order.slice();
  }
  /* barres d'un serveur dans la vue d'ensemble : ses 4 applications, à place tenue (remplace le tri à l'instant de model) */
  function calmBars(M, st, now) {
    for (const h in st) {
      const apps = Object.values(M.apps).filter((a) => a.host === h && a.rate != null).sort((x, y) => (x.name < y.name ? -1 : 1));
      M.bars[h] = steady(st[h], apps.map((a) => ({ key: a.id, rate: a.rate })), now, { max: 4 }).map((id) => M.apps[id]);
    }
  }

  /* ------------------------------------------------------------------ une pièce ouverte : ses appareils et leurs objets
     État d'un appareil (ou d'un objet de la pièce, dont `present` compte les appareils présents) : « off » s'il n'est pas
     présent, « rate » s'il échange avec un serveur, sinon « quiet ». Jamais « au repos » : un appareil présent sans échange
     vu fait peut-être autre chose (il regarde un film en ligne, par exemple), mais rien vers les serveurs.
     Sauf si l'un des deux serveurs n'a pas pu être relu (`nodes` : les nœuds de la carte ou du modèle, `up === false`) :
     ses échanges sont inconnus, un appareil présent sans débit mesuré est alors « unsure » (« à confirmer »), jamais
     « quiet ». */
  const DEV_WORD = { quiet: "rien vers les serveurs", unsure: "à confirmer", off: "hors ligne" };
  /* serveurs (homelab, NAS) injoignables d'après les nœuds `nodes` (carte ou modèle), dans cet ordre */
  const blind = (nodes) => ["homelab", "nas"].filter((h) => !!nodes && typeof nodes === "object" && !!nodes[h] && nodes[h].up === false);
  function devState(d, nodes) {
    const on = !!d && (d.present === true || (typeof d.present === "number" && d.present > 0));
    return !on ? "off" : (num(d.rate) || 0) > 0 ? "rate" : blind(nodes).length ? "unsure" : "quiet";
  }
  /* point d'accès Wi-Fi en minuscules (« Répéteur » → « répéteur ») ; « ? » (à confirmer), vide ou autre type : rien.
     Liaison d'un appareil : « Wi-Fi » suivi du point d'accès s'il est connu, « filaire », ou rien si elle est inconnue. */
  const apWord = (ap) => (typeof ap === "string" && ap && ap !== "?" ? ap.toLowerCase() : "");
  const linkWord = (d) => (!d ? "" : d.conn === "wifi" ? ["Wi-Fi", apWord(d.ap)].filter(Boolean).join(" ") : d.conn === "wired" ? "filaire" : "");
  /* nom d'un groupe d'appareils de même icône (« Prises ×3 ») */
  const PLURAL = { server: "Serveurs", nas: "NAS", pc: "PC", laptop: "Portables", phone: "Téléphones", tablet: "Tablettes", watch: "Montres",
    tv: "Télés", speaker: "Enceintes", camera: "Caméras", printer: "Imprimantes", bulb: "Ampoules", plug: "Prises", thermo: "Thermostats",
    gamepad: "Consoles", router: "Routeurs", wifi: "Bornes Wi-Fi", lock: "Serrures", home: "Box domotiques", cloud: "Services en ligne", claw: "Mini-PC" };
  /* objets dessinés dans une pièce ouverte, 8 au plus, dans l'ordre de leurs places.
     - 8 appareils ou moins : un objet par appareil (« d:<id> »), dans l'ordre reçu (par nom) ;
     - plus de 8 : les appareils de même icône forment un objet (« g:<icône> », « Prises ×3 ») ; une icône portée par un seul
       appareil reste cet appareil ; objets triés par libellé. Le regroupement ne dépend que des appareils rangés dans la pièce
       et de leurs icônes : jamais du débit ni de la présence, un groupe ne se fait ni ne se défait d'un relevé à l'autre ;
     - s'il reste plus de 8 objets : les 8 gardés sont choisis par CX.steady (st), les objets qui ont un appareil présent
       passant devant à égalité. Un objet gardé garde sa place ; un entrant prend celle de l'objet qu'il remplace (au premier
       relevé, les places suivent l'ordre des libellés).
     Chaque objet : key, label, icon, n (appareils), devs, present (appareils présents), rate (leur débit), est (l'un est
     estimé), proto (protocole du lien le plus fort, null sans lien). */
  function roomSlots(devs, st, now) {
    const list = (Array.isArray(devs) ? devs : []).filter((d) => d && typeof d === "object");
    const obj = (key, label, icon, ds) => {
      const on = ds.filter((d) => d.present === true), links = ds.flatMap((d) => (Array.isArray(d.links) ? d.links : []));
      const top = links.reduce((a, l) => (l && (!a || (num(l.rate) || 0) > (num(a.rate) || 0)) ? l : a), null);
      return { key, label, icon, n: ds.length, devs: ds, present: on.length, rate: on.reduce((a, d) => a + (num(d.rate) || 0), 0),
        est: on.some((d) => !!d.est), proto: top && typeof top.proto === "string" ? top.proto : null };
    };
    const name = (d) => txt(d.name, "Appareil"), icon = (d) => txt(d.icon, "unknown");
    if (list.length <= 8) return list.map((d) => obj("d:" + d.id, name(d), icon(d), [d]));
    const by = new Map();
    for (const d of list) { const k = icon(d); if (!by.has(k)) by.set(k, []); by.get(k).push(d); }
    const objs = [...by].map(([k, ds]) => (ds.length > 1 ? obj("g:" + k, `${Object.hasOwn(PLURAL, k) ? PLURAL[k] : "Appareils"} ×${ds.length}`, k, ds)
      : obj("d:" + ds[0].id, name(ds[0]), k, ds)));
    objs.sort((a, b) => a.label.localeCompare(b.label, "fr") || (a.key < b.key ? -1 : 1));
    if (objs.length <= 8) return objs;
    st = st || steadyState();
    const items = objs.map((o, i) => [o, i]).sort((a, b) => (b[0].present > 0) - (a[0].present > 0) || a[1] - b[1]).map(([o]) => ({ key: o.key, rate: o.rate }));
    const keep = new Set(steady(st, items, now, { max: 8 }));
    const slots = (st.slots || []).map((k) => (keep.has(k) ? k : null));
    for (const o of objs) if (keep.has(o.key) && !slots.includes(o.key)) { const i = slots.indexOf(null); if (i < 0) slots.push(o.key); else slots[i] = o.key; }
    st.slots = slots.filter(Boolean);
    const byKey = new Map(objs.map((o) => [o.key, o]));
    return st.slots.map((k) => byKey.get(k));
  }

  /* ------------------------------------------------------------------ modèle du focus (maquette, data.js : focusModel)
     Les lignes = les flux qui touchent le nœud, plus ses applications en marche sans aucun flux (barre sans brin) : 8 au
     plus, à place tenue (steady). La carte n'envoie pas un flux tombé à zéro : sa ligne reste alors 20 s à sa place, en
     « fantôme » (gone : tuile plate, brin au repos, aucun chiffre), au lieu de disparaître et de revenir.
     Les pairs ont une place fixe : le voisinage du nœud (neigh), dans cet ordre, qu'il y ait un échange ou non ; un
     pair inattendu est ajouté à la suite et y reste jusqu'à la fin du focus. Rangée du fond (right) : Internet, routeur,
     switch, répéteur, VPS, mobiles ; rangée de devant (left) : les autres machines ; îlots (rooms) : troisième groupe, à
     part des machines, toujours dans l'ordre lan1 … lan6 (la place d'un îlot ne dépend que de son numéro). r.ends : le ou
     les pairs d'une ligne (deux pour un flux qui traverse le nœud : « en transit » par le routeur, le switch ou le
     répéteur) ; live : pairs qui ont un échange visible. st : état du focus (focusState), neuf à chaque ouverture. */
  const NEIGH = { homelab: ["internet", "box", "switch", "vps", "mobile", "nas", "clawhost", "ha"], nas: ["internet", "box", "switch", "homelab", "clawhost", "ha"],
    clawhost: ["homelab", "nas"], box: ["internet", "nas", "switch", "homelab"], switch: ["box", "homelab", "clawhost", "ha", "repeater"], repeater: ["switch"],
    internet: ["homelab", "nas"], ha: ["homelab", "nas"], vps: ["homelab"], mobile: ["homelab"] };
  /* ce par quoi une pièce est reliée au réseau (ses câbles « <rattachement>-lanN »), dans cet ordre */
  const VIAS = ["switch", "box", "repeater"];
  /* voisinage d'un nœud, dans un ordre fixe. `fm` : la carte des flux (ou le modèle de travail).
     - une pièce (lan1 … lan6) : ses câbles, c'est-à-dire les rattachements (switch, box, repeater) dont la piste
       « <rattachement>-lanN » existe ;
     - le homelab et le NAS : leurs voisins, puis tous les îlots de la carte (ils échangent avec chacun) ;
     - le switch, le routeur et le répéteur : leurs voisins, puis les îlots qu'ils câblent ;
     les îlots s'ajoutent toujours dans l'ordre lan1 … lan6. */
  function neigh(fm, id) {
    if (isIslet(id)) return VIAS.filter((v) => !!trackOf(fm, v + "-" + id));
    const base = typeof id === "string" && Object.hasOwn(NEIGH, id) ? NEIGH[id].slice() : [];
    const nodes = fm && typeof fm === "object" && fm.nodes && typeof fm.nodes === "object" ? fm.nodes : {};
    const rooms = ISLETS.filter((k) => nodes[k] && typeof nodes[k] === "object");
    if (id === "homelab" || id === "nas") return base.concat(rooms);
    if (VIAS.includes(id)) return base.concat(rooms.filter((k) => !!trackOf(fm, id + "-" + k)));
    return base;
  }
  const BACKROW = ["internet", "box", "switch", "repeater", "vps", "mobile"];
  /* room : objets d'une pièce ouverte (roomSlots) ; peers : débit lissé de chacun de ses câbles */
  const focusState = () => ({ rank: steadyState(), rows: {}, extra: [], room: steadyState(), peers: steadyState() });
  /* une pièce ouverte : ses objets (slots), ses câbles à place fixe (peers : switch, box, repeater, ceux que la carte trace
     vers elle, qu'il y ait un échange ou non) et ceux où passe un échange (live). Un câble est dit en échange sur le débit de
     sa piste (conversations et non attribué) lissé comme dans un focus machine (CALM.floor) : il ne passe pas en retrait et
     n'en revient pas à chaque relevé. ghost : un câble au moins n'est pas mesuré (Wi-Fi, câble sans compteur, chemin à
     confirmer) ; ce que la pièce envoie droit vers Internet par lui n'est alors pas mesuré (fil fantôme). Un câble mesuré,
     même relevé il y a trop longtemps (« à confirmer »), a son compteur : son non attribué tient lieu du fil fantôme. */
  function roomModel(M, id, st, now) {
    const n = M.nodes[id], slots = n ? roomSlots(n.devs, st.room, now) : [], peers = neigh(M, id).filter((p) => M.nodes[p]);
    const items = peers.map((p) => { const e = M.edges[p + "-" + id]; return { key: p, rate: e && !e.dead && !M.waiting ? num(e.rate) || 0 : 0 }; });
    steady(st.peers, items, now);
    const live = {};
    for (const it of items) if (Math.max(it.rate, st.peers.ema[it.key] || 0) >= CALM.floor) live[it.key] = true;
    const ghost = !peers.length || peers.some((p) => !(M.edges[p + "-" + id] || {}).meas);
    return { id, room: true, rows: [], slots, peers, left: [], right: [], rooms: [], live, ghost };
  }
  /* identité d'un îlot : son libellé (sans la casse) et sa sorte (pièce, famille…). Le serveur numérote les îlots dans
     l'ordre alphabétique des pièces (flowmap.py) : une pièce ajoutée ou vidée peut donner le numéro de la pièce ouverte à
     une autre, que l'identité distingue. */
  const isletKey = (n) => (n ? String(n.label).toLowerCase() + "\n" + String(n.group) : null);
  function focusModel(M, id, st = focusState(), now = CX.now()) {
    if (isIslet(id)) return roomModel(M, id, st, now);
    const cand = {}, kept = st.rank.order.map((key) => st.rows[key]).filter(Boolean);
    for (const f of M.flows) {
      const i = f.path.indexOf(id); if (i < 0) continue;
      const first = f.path[0], last = f.path[f.path.length - 1], mid = i > 0 && i < f.path.length - 1;
      // flux d'une machine injoignable : sans chiffre, rangé en dernier
      cand[f.id] = { key: f.id, f, rate: f.dead ? 0 : f.rate, ends: mid ? [first, last] : [i === 0 ? last : first] };
    }
    for (const k in M.apps) {
      const a = M.apps[k], mine = (f) => f.kind === "app" && f.host === id && f.app === a.name;
      // pas de tuile d'application tant qu'une ligne de flux de cette application est là, présente ou gardée en fantôme
      if (a.host !== id || a.state !== "on" || M.flows.some(mine) || kept.some((r) => r.f && mine(r.f))) continue;
      cand["app:" + a.id] = { key: "app:" + a.id, app: a, rate: a.rate || 0, ends: [] };
    }
    const items = Object.keys(cand).sort().map((key) => ({ key, rate: cand[key].rate }));
    const keep = steady(st.rank, items, now, { max: 8, hold: (key) => (key.startsWith("app:") ? 0 : CALM.hold) });
    const rows = [], before = st.rows;
    st.rows = {};
    for (const key of keep) {
      let r = cand[key];
      if (!r && before[key] && before[key].f) {        // flux absent du relevé : gardé à sa place, éteint
        const o = before[key];
        r = { ...o, rate: 0, gone: true, f: { ...o.f, edges: [], dead: true, rate: 0, shown: 0, ab: 0, ba: 0 } };
      }
      if (r) { rows.push(r); st.rows[key] = r; }
    }
    const base = neigh(M, id).filter((p) => M.nodes[p]), known = new Set(base.concat(st.extra));
    for (const r of rows) for (const p of r.ends) if (p !== id && M.nodes[p] && !known.has(p)) { known.add(p); st.extra.push(p); }
    const all = base.concat(st.extra.filter((p) => M.nodes[p])), live = {};   // un pair disparu de la carte (îlot rangé autrement) n'est plus dessiné
    for (const r of rows) if (!r.gone && Math.max(r.rate, st.rank.ema[r.key] || 0) >= CALM.floor) for (const p of r.ends) live[p] = true;
    return { id, rows, left: all.filter((p) => !BACKROW.includes(p) && !isIslet(p)), right: all.filter((p) => BACKROW.includes(p)),
      rooms: ISLETS.filter((p) => all.includes(p)), live };
  }

  /* ------------------------------------------------------------------ paquets (maquette, data.js : partStep)
     Une « scène » fournit la géométrie : segs(f), len(p, seg), load(p, seg). Un paquet va dans le sens réel de l'échange :
     dir = 1 de path[0] vers le dernier nœud (débit ab), dir = -1 en sens inverse (débit ba). */
  const parts = {
    list: [], tagT: 0,
    reset() { this.list.length = 0; this.tagT = 0.6; },
    rebind(M) {                                   // nouvelles données : chaque paquet retrouve son flux (ou disparaît)
      this.list = this.list.filter((p) => (p.f = M.byId[p.f.id]) && !p.f.dead);
    },
    step(M, sc, dt) {
      if (!M || M.waiting) { this.list.length = 0; return; }
      const red = CX.REDUCED;
      for (const f of M.flows) {
        if (f.dead || f.shown < LIT) continue;
        const tot = f.ab + f.ba || 1;
        for (const d of [0, 1]) {
          const r = (f.shown * (d ? f.ba : f.ab)) / tot;
          if (r < LIT) continue;
          f.acc[d] += (0.5 + inten(r) * 1.7) * dt * (red ? 0.3 : 1);
          while (f.acc[d] >= 1) {
            f.acc[d] -= 1;
            if (this.list.length < 900) this.list.push({ f, dir: d ? -1 : 1, seg: 0, d: 0, big: f === M.topFlow && Math.random() < 0.3 });
          }
        }
      }
      const tf = M.topFlow;
      this.tagT -= dt;
      if (!red && tf && !tf.dead && tf.shown >= LIT && this.tagT <= 0 && this.list.length < 900) {
        this.tagT = 2.6; this.list.push({ f: tf, dir: tf.ab >= tf.ba ? 1 : -1, seg: 0, d: 0, tag: 1 });
      }
      const keep = [];
      for (const p of this.list) {
        const n = sc.segs(p.f); if (p.seg >= n) continue;
        const slow = 1 - 0.72 * smooth(0.55, 1, sc.load(p, p.seg));   // port chargé : les paquets ralentissent et s'entassent
        p.d += (130 + 62 * inten(p.f.shown)) * slow * dt * (p.tag ? 0.85 : 1);
        let L = sc.len(p, p.seg), dead = false;
        while (p.d >= L) { p.d -= L; p.seg++; if (p.seg >= n) { dead = true; break; } L = sc.len(p, p.seg); }
        if (!dead) keep.push(p);
      }
      this.list = keep;
    },
  };

  const CX = { W, H, lerp, clamp, smooth, ease, inten, LIT, strandW, rgba, mix, sprite, rr, pill, heatCol, protoCol, protoName, num,
    BUSY, SAT, STATE_COL, SANS, MONO, model, step, focusModel, parts, Iso: null, steady, steadyState, neigh, trackOf, switchOf, isIslet, ISLETS,
    devState, apWord, linkWord, blind, roomSlots, DEV_WORD,
    now: () => performance.now() / 1000,          // horloge des classements calmes, en secondes (les contrôles la remplacent)
    get REDUCED() { return RM.matches; } };

  /* ------------------------------------------------------------------ moteur : canevas, souris, boucle (maquette, main.js) */
  class Circuit {
    constructor(el, opts = {}) {
      this.el = el; this.opts = opts;
      this.cv = document.createElement("canvas"); this.cv.className = "fl-canvas";
      // le rôle d'image est sur le canevas seul : le bandeau (HTML, dans la même scène) reste lu par un lecteur d'écran
      this.cv.setAttribute("role", "img"); this.cv.setAttribute("aria-label", "Schéma animé des flux du réseau");
      el.appendChild(this.cv);
      this.g = this.cv.getContext("2d");
      this.V = { hover: null, hoverApp: null, hoverFlow: null, s: 1, ox: 0, oy: 0, dpr: 1, mx: W / 2, my: H / 2 };
      this.sel = null; this.mouse = null; this.frames = 0; this.focus = null; this.focusKey = null; this.FM = null;
      this.calmReset();
      this.M = model(null, null);
      CX.Iso.init(); CX.Iso.setModel(this.M); parts.reset();
      new ResizeObserver(() => this.resize()).observe(el);
      this.resize();
      const toWorld = (e) => { const r = this.cv.getBoundingClientRect(); return [(e.clientX - r.left - this.V.ox) / this.V.s, (e.clientY - r.top - this.V.oy) / this.V.s]; };
      this.cv.addEventListener("mousemove", (e) => {
        const [x, y] = toWorld(e); this.V.mx = x; this.V.my = y;
        this.mouse = CX.Iso.pick(x, y);
        this.cv.style.cursor = this.mouse ? "pointer" : "default";
        this.applyHover();
      });
      this.cv.addEventListener("mouseleave", () => { this.mouse = null; this.V.mx = W / 2; this.V.my = H / 2; this.cv.style.cursor = "default"; this.applyHover(); });
      // vue d'ensemble : une machine ; focus : un pair (la machine ouverte n'est pas cliquable)
      this.cv.addEventListener("click", (e) => { const id = CX.Iso.pick(...toWorld(e)); if (id && id !== this.focus && this.opts.onPick) this.opts.onPick(id); });
      ENGINES.add(this);
    }
    resize() {
      const cw = this.el.clientWidth, ch = this.el.clientHeight, V = this.V;
      if (!cw || !ch) return;
      V.dpr = Math.min(2, window.devicePixelRatio || 1);
      this.cv.width = Math.round(cw * V.dpr); this.cv.height = Math.round(ch * V.dpr);
      V.s = Math.min(cw / W, ch / H); V.ox = (cw - W * V.s) / 2; V.oy = (ch - H * V.s) / 2;
    }
    /* classements calmes remis à neuf : à la création, et quand la source des données change (jeu d'exemple chargé) */
    calmReset() {
      this.calm = { bars: { homelab: steadyState(), nas: steadyState(), clawhost: steadyState() }, focus: this.focus ? focusState() : null };
    }
    setData(fm) {
      const now = CX.now();
      this.M = model(fm || null, this.M);
      calmBars(this.M, this.calm.bars, now);
      // la pièce ouverte n'est plus dans la carte, ou son numéro désigne maintenant une autre pièce (appareils rangés
      // autrement) : vue d'ensemble, sans rien garder de l'ancienne pièce (classements calmes compris)
      if (isIslet(this.focus) && isletKey(this.M.nodes[this.focus]) !== this.focusKey) this.setFocus(null);
      if (this.focus) this.FM = focusModel(this.M, this.focus, this.calm.focus, now);
      CX.Iso.setModel(this.M, this.FM); parts.rebind(this.M);
      this.applyHover();
    }
    /* focus sur une machine de la carte ou sur un îlot qu'elle envoie (une pièce), ou null pour la vue d'ensemble : zoom
       fondu d'environ 0,75 s */
    setFocus(id) {
      id = typeof id === "string" && (Object.hasOwn(DRAW, id) || (isIslet(id) && !!this.M.nodes[id])) ? id : null;
      if (id === this.focus) return;
      this.focus = id; this.mouse = null; this.sel = null; this.applyHover();
      this.focusKey = isIslet(id) ? isletKey(this.M.nodes[id]) : null;   // la pièce ouverte, pas seulement son numéro
      this.calm.focus = id ? focusState() : null;      // chaque ouverture repart d'un classement neuf
      this.FM = id ? focusModel(this.M, id, this.calm.focus, CX.now()) : null;
      CX.Iso.setFocus(id, this.FM);
      this.cv.setAttribute("aria-label", id ? `Schéma animé des flux de ${this.M.nodes[id].label}` : "Schéma animé des flux du réseau");
    }
    /* abscisse, en pixels du canevas, du milieu du sol de la pièce ouverte (sans la parallaxe de la souris) ; null hors d'une
       pièce. Calculée sur la taille de la scène à cet instant : views.js y fait défiler la scène sur téléphone. */
    roomX() {
      const cw = this.el.clientWidth, ch = this.el.clientHeight;
      if (!isIslet(this.focus) || !cw || !ch) return null;
      const s = Math.min(cw / W, ch / H);
      return CX.Iso.roomMid()[0] * s + (cw - W * s) / 2;
    }
    /* survol venu du panneau : null, {node}, {app} ou {flow} ; la souris sur la scène passe devant */
    setHover(sel) { this.sel = sel || null; this.applyHover(); }
    applyHover() {
      const s = this.sel || {}, V = this.V;
      V.hover = this.mouse || s.node || null;
      V.hoverApp = this.mouse ? null : s.app || null;
      V.hoverFlow = this.mouse ? null : s.flow || null;
    }
    /* une image ; une erreur est gardée ici (signalée une seule fois dans la console) : la boucle partagée de flows.js
       s'arrêterait sinon pour toutes les vues animées */
    frame(dt, t) {
      this.frames++;
      const g = this.g, V = this.V;
      try {
        step(this.M, dt);
        g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
        g.clearRect(0, 0, this.cv.width, this.cv.height);
        g.setTransform(V.dpr * V.s, 0, 0, V.dpr * V.s, V.dpr * V.ox, V.dpr * V.oy);
        CX.Iso.draw(g, V, dt, t);
      } catch (e) {
        g.setLineDash([]); g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
        if (!this.failed) { this.failed = true; console.error("Flux live : erreur de dessin", e); }
      }
    }
    /* état pour les contrôles : `subs` = seconde ligne affichée sous chaque machine de la scène (null si rien), `at` = point
       où cliquer chaque machine cliquable, en pixels du canevas, `rows` = les barres du focus dans l'ordre affiché,
       `bars` = les barres de chaque serveur dans la vue d'ensemble, dans l'ordre affiché, `rooms` = les îlots dessinés,
       `labels` = le rectangle [x, y, largeur, hauteur] de l'étiquette de chaque nœud dessiné (vue d'ensemble ; dans un
       focus : chaque pair et la machine ouverte), en pixels du canevas, `tips` = dans un focus, en cases de la grille, le bout
       de chaque brin [pair, x, y], la place de chaque pair et la demi-largeur d'une dalle d'îlot (vide dans la vue d'ensemble),
       `slots` = dans une pièce ouverte, la clé de chaque objet dessiné, dans l'ordre de leurs places (`subs` et `labels` y
       ajoutent la seconde ligne et le cadre de l'étiquette de chaque objet, et la pastille du fil fantôme sous la clé
       « direct »), `spots` = dans une pièce ouverte, le pied de chaque objet, en pixels du canevas, `lit` = dans une pièce
       ouverte, les clés des objets dont le fil est allumé (wires) et les identifiants des appareils allumés (devs),
       `dim` = vue d'ensemble : les pistes estompées par le survol, `pills` = vue d'ensemble : l'étiquette de chaque câble
       affichée au survol (identifiant de piste -> texte), `leds` = les 16 voyants du switch tels que dessinés (vrai = allumé) */
    stats() {
      const V = this.V, at = {}, A = CX.Iso.anchors(), bars = {}, labels = {}, L = CX.Iso.labels(), spots = {}, SP = CX.Iso.spots();
      for (const id in A) at[id] = [A[id][0] * V.s + V.ox, A[id][1] * V.s + V.oy];
      for (const id in L) labels[id] = [L[id][0] * V.s + V.ox, L[id][1] * V.s + V.oy, L[id][2] * V.s, L[id][3] * V.s];
      for (const k in SP) spots[k] = [SP[k][0] * V.s + V.ox, SP[k][1] * V.s + V.oy];
      for (const h in this.M.bars) bars[h] = this.M.bars[h].map((a) => a.id);
      return { tracks: Object.keys(this.M.edges).length, particles: parts.list.length, frames: this.frames, focus: this.focus,
        hover: V.hover || V.hoverApp || V.hoverFlow || null, reduced: CX.REDUCED, ports: { ...this.M.ports }, subs: CX.Iso.subs(), at,
        rows: this.FM ? this.FM.rows.map((r) => r.key) : [], bars, rooms: CX.Iso.rooms(), labels, tips: CX.Iso.tips(),
        slots: this.FM && this.FM.slots ? this.FM.slots.map((o) => o.key) : [], spots, lit: CX.Iso.glow(),
        dim: CX.Iso.dim(), pills: CX.Iso.pills(), leds: CX.Iso.leds() };
    }
  }

  return [CX, Circuit];
})();
