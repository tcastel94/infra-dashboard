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
  const strandW = (rate) => (rate < 300 ? 0 : 1.4 + 1.9 * inten(rate));     // épaisseur d'un brin, en pixels du monde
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
  const protoCol = (p) => (PROTO[p] || PROTO.tcp)[0];
  const protoName = (p) => (PROTO[p] || PROTO.tcp)[1];
  const num = (x) => (typeof x === "number" && isFinite(x) ? x : null);

  /* ------------------------------------------------------------------ modèle de travail du dessin */
  /* objet dessiné et couleur de chaque nœud de la carte (positions : circuit-iso.js) */
  const DRAW = { internet: ["globe", "#AEAEB2"], box: ["router", "#4A9EFF"], homelab: ["rack", "#64D2FF"], nas: ["nas", "#BF5AF2"],
    clawhost: ["mini", "#FF375F"], ha: ["house", "#A3D977"], vps: ["cloud", "#7D7AFF"], mobile: ["phone", "#30D158"], lan: ["room", "#D7DBE2"] };
  const LABELS = { internet: "Internet", box: "Routeur", homelab: "Homelab", nas: "NAS Unraid", clawhost: "clawhost", ha: "Home Assistant",
    vps: "VPS", mobile: "Mobiles", lan: "Appareils du réseau local" };
  const PORT_OF = { homelab: "homelab", nas: "nas", clawhost: "clawhost", internet: "fibre" };   // port mesuré de chaque nœud
  const TRACKS = [["internet", "box"], ["box", "homelab"], ["box", "nas"], ["box", "clawhost"], ["homelab", "nas"], ["homelab", "clawhost"],
    ["nas", "clawhost"], ["nas", "ha"], ["homelab", "vps"], ["homelab", "mobile"], ["homelab", "lan"], ["nas", "lan"]];

  /* M.nodes[id] : nœud de la carte + kind (objet dessiné) + col + port ; M.edges[id] : pistes, brins côte à côte ;
     M.flows : flux + edges (pistes dans l'ordre du chemin) + shown (débit affiché) ; M.apps[id].rate : ce qui quitte la
     machine quand on sait le séparer (`out`), sinon tout son débit, comme le panneau ; M.bars[serveur] : ses 4 applications
     les plus bavardes sur cette valeur ; M.top : premier du classement. `prev` (modèle précédent) garde les débits affichés. */
  function model(fm, prev) {
    const ok = !!fm && typeof fm === "object", src = ok ? fm : {};
    const nodes0 = src.nodes || {}, ports = src.ports || {};
    const M = { waiting: !ok || !!src.waiting, nodes: {}, edges: {}, flows: [], byId: {}, apps: {}, bars: {}, ports: {}, top: null, topFlow: null, topName: null };
    for (const id in DRAW) {
      const n0 = nodes0[id] || {}, old = prev && prev.nodes[id], rate = num(n0.rate);
      M.nodes[id] = { ...n0, id, type: n0.kind || null, kind: DRAW[id][0], col: DRAW[id][1], label: n0.label || LABELS[id],
        port: PORT_OF[id] ? ports[PORT_OF[id]] || null : null, rate, cpu: num(n0.cpu), present: num(n0.present),
        shown: rate == null ? null : old && old.shown != null ? old.shown : rate };
    }
    for (const k of ["homelab", "nas", "clawhost", "fibre"]) M.ports[k] = ports[k] ? ports[k].state ?? null : null;
    const tracks = Array.isArray(src.tracks) && src.tracks.length ? src.tracks : TRACKS.map(([a, b]) => ({ id: a + "-" + b, a, b, strands: [] }));
    for (const t of tracks) {
      if (!t || !DRAW[t.a] || !DRAW[t.b]) continue;
      const id = t.id || t.a + "-" + t.b, old = prev && prev.edges[id];
      const e = { id, a: t.a, b: t.b, load: num(t.load), state: t.state ?? null, est: !!t.est, rate: num(t.rate), strands: [], flows: [], top: null,
        dead: M.nodes[t.a].up === false || M.nodes[t.b].up === false };   // un bout injoignable : piste au repos, sans chiffre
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

  /* ------------------------------------------------------------------ modèle du focus (maquette, data.js : focusModel)
     Les lignes = les flux qui touchent le nœud, plus ses applications en marche sans aucun flux (barre sans brin), triées par
     débit, 8 au plus. Chaque pair est rangé à gauche ou à droite, en alternance, dans l'ordre des lignes ; un flux en transit
     (le routeur) a le bout local à gauche et Internet à droite. left / right : pairs de chaque côté, dans l'ordre des lignes. */
  function focusModel(M, id) {
    let rows = [];
    for (const f of M.flows) {
      const i = f.path.indexOf(id); if (i < 0) continue;
      const first = f.path[0], last = f.path[f.path.length - 1];
      const rate = f.dead ? 0 : f.rate;               // flux d'une machine injoignable : sans chiffre, rangé en dernier
      if (i > 0 && i < f.path.length - 1) rows.push({ f, rate, left: first === "internet" ? last : first, right: first === "internet" ? first : last });
      else rows.push({ f, rate, peer: i === 0 ? last : first });
    }
    for (const k in M.apps) {
      const a = M.apps[k];
      if (a.host !== id || a.state !== "on" || M.flows.some((f) => f.kind === "app" && f.host === id && f.app === a.name)) continue;
      rows.push({ app: a, rate: a.rate || 0 });
    }
    const key = (r) => (r.f ? r.f.id : "app:" + r.app.id);
    rows.sort((a, b) => b.rate - a.rate || (key(a) < key(b) ? -1 : 1));
    rows = rows.slice(0, 8);
    const side = {}; let k = 0;
    for (const r of rows) if (!r.peer && r.f) { side[r.left] = side[r.left] || "L"; side[r.right] = side[r.right] || "R"; }   // un pair n'a qu'une place
    for (const r of rows) if (r.peer) { if (!(r.peer in side)) side[r.peer] = k++ % 2 ? "L" : "R"; if (side[r.peer] === "L") r.left = r.peer; else r.right = r.peer; }
    const order = (s) => {
      const m = {};
      rows.forEach((r, i) => { if (r[s]) (m[r[s]] = m[r[s]] || []).push(i); });
      return Object.keys(m).sort((a, b) => m[a].reduce((x, y) => x + y) / m[a].length - m[b].reduce((x, y) => x + y) / m[b].length);
    };
    return { id, rows, left: order("left"), right: order("right") };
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
        if (f.dead || f.shown < 300) continue;
        const tot = f.ab + f.ba || 1;
        for (const d of [0, 1]) {
          const r = (f.shown * (d ? f.ba : f.ab)) / tot;
          if (r < 300) continue;
          f.acc[d] += (0.5 + inten(r) * 1.7) * dt * (red ? 0.3 : 1);
          while (f.acc[d] >= 1) {
            f.acc[d] -= 1;
            if (this.list.length < 900) this.list.push({ f, dir: d ? -1 : 1, seg: 0, d: 0, big: f === M.topFlow && Math.random() < 0.3 });
          }
        }
      }
      const tf = M.topFlow;
      this.tagT -= dt;
      if (!red && tf && !tf.dead && tf.shown > 300 && this.tagT <= 0 && this.list.length < 900) {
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

  const CX = { W, H, lerp, clamp, smooth, ease, inten, strandW, rgba, mix, sprite, rr, pill, heatCol, protoCol, protoName, num,
    BUSY, SAT, STATE_COL, SANS, MONO, model, step, focusModel, parts, Iso: null,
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
      this.sel = null; this.mouse = null; this.frames = 0; this.focus = null; this.FM = null;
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
    setData(fm) {
      this.M = model(fm || null, this.M);
      if (this.focus) this.FM = focusModel(this.M, this.focus);
      CX.Iso.setModel(this.M, this.FM); parts.rebind(this.M);
      this.applyHover();
    }
    /* focus sur un nœud de la carte (pas l'îlot), ou null pour la vue d'ensemble : zoom fondu d'environ 0,75 s */
    setFocus(id) {
      id = id && Object.hasOwn(DRAW, id) && id !== "lan" ? id : null;
      if (id === this.focus) return;
      this.focus = id; this.mouse = null; this.sel = null; this.applyHover();
      this.FM = id ? focusModel(this.M, id) : null;
      CX.Iso.setFocus(id, this.FM);
      this.cv.setAttribute("aria-label", id ? `Schéma animé des flux de ${this.M.nodes[id].label}` : "Schéma animé des flux du réseau");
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
       où cliquer chaque machine cliquable, en pixels du canevas */
    stats() {
      const V = this.V, at = {}, A = CX.Iso.anchors();
      for (const id in A) at[id] = [A[id][0] * V.s + V.ox, A[id][1] * V.s + V.oy];
      return { tracks: Object.keys(this.M.edges).length, particles: parts.list.length, frames: this.frames, focus: this.focus,
        hover: V.hover || V.hoverApp || V.hoverFlow || null, reduced: CX.REDUCED, ports: { ...this.M.ports }, subs: CX.Iso.subs(), at };
    }
  }

  return [CX, Circuit];
})();
