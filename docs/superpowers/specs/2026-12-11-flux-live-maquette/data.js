/* Maquette Flux live (circuit en relief) : données d'exemple, simulation et moteur de particules.
   Aucune machine n'est contactée : tous les chiffres, toutes les pièces et tous les appareils sont inventés pour montrer le rendu. */
"use strict";

const TAU = Math.PI * 2;
const W = 1360, H = 850;                        // taille du « monde » dessiné, mis à l'échelle de l'écran
const LAYERS = { lat: false, dest: false };     // calques qu'on allume par-dessus les débits : latence, destinations Internet

/* couleurs par protocole : celles d'InfraDash */
const PROTO = {
  smb: ["#FF9F0A", "SMB"], ssh: ["#30D158", "SSH"], https: ["#64D2FF", "HTTPS"], dns: ["#FFD60A", "DNS"],
  tailscale: ["#BF5AF2", "Tailscale"], media: ["#FF375F", "Média"], metrics: ["#66D4CF", "Métriques"],
  ai: ["#7D7AFF", "IA"], domotique: ["#A3D977", "Domotique"], torrent: ["#F2785C", "Torrent"],
};
const PORDER = Object.keys(PROTO);

/* cpu, ms (temps de réponse au ping) et loss (% de paquets perdus) : une valeur par scénario (calme, sauvegarde, lien saturé).
   Une « pièce » (kind: room) regroupe des appareils du réseau local : up = présent, wifi = liaison sans fil, ms = temps de réponse. */
const NODES = {
  internet: { label: "Internet", sub: "IP publique", kind: "globe", col: "#AEAEB2", ms: [9, 9, 48], loss: [0, 0, 3] },
  box: { label: "Routeur", sub: "192.168.2.1", kind: "router", col: "#4A9EFF", ms: [0.4, 0.4, 0.7] },
  homelab: { label: "Homelab", sub: "192.168.2.4", kind: "rack", col: "#64D2FF", host: 1, cpu: [6, 38, 9], ram: 41, temp: 47, conts: 14 },
  nas: { label: "NAS Unraid", sub: "192.168.2.3", kind: "nas", col: "#BF5AF2", host: 1, cpu: [16, 44, 71], ram: 63, temp: 39, conts: 41, ms: [0.4, 0.6, 0.9] },
  clawhost: { label: "clawhost", sub: "192.168.2.5", kind: "mini", col: "#FF375F", host: 1, cpu: [29, 34, 31], ram: 52, temp: 55, conts: 6, ms: [0.5, 0.5, 0.6] },
  ha: { label: "Home Assistant", sub: "VM sur le NAS", kind: "house", col: "#A3D977", ms: [0.6, 0.7, 1.1] },
  vps: { label: "VPS", sub: "n8n · Tailscale", kind: "cloud", col: "#7D7AFF", ms: [28, 28, 74] },
  mobile: { label: "Mobiles", sub: "à distance · Tailscale", kind: "phone", col: "#30D158", ms: [46, 44, 96] },
  cine: { label: "Salle de cinéma", kind: "room", col: "#FF6482", devs: [
    { id: "tele", name: "Télé", ico: "tv", up: 1, ms: 2 },
    { id: "ampli", name: "Ampli", ico: "ampli", up: 1, ms: 1 },
    { id: "boitier", name: "Boîtier multimédia", ico: "boitier", wifi: 1, up: 1, ms: 6 },
    { id: "console", name: "Console", ico: "console", wifi: 1, up: 0 }] },
  bureau: { label: "Bureau", kind: "room", col: "#4A9EFF", devs: [
    { id: "pc", name: "PC fixe", ico: "pc", up: 1, ms: 1 },
    { id: "portable", name: "Portable", ico: "laptop", wifi: 1, up: 1, ms: 4 },
    { id: "imprimante", name: "Imprimante", ico: "printer", wifi: 1, up: 1, ms: 9 }] },
  salon: { label: "Salon", kind: "room", col: "#66D4CF", devs: [
    { id: "tel", name: "Téléphone", ico: "phone", wifi: 1, up: 1, ms: 5 },
    { id: "tablette", name: "Tablette", ico: "tablet", wifi: 1, up: 1, ms: 7 },
    { id: "enceinte", name: "Enceinte", ico: "speaker", wifi: 1, up: 1, ms: 8 },
    { id: "tel2", name: "Téléphone 2", ico: "phone", wifi: 1, up: 0 }] },
  domo: { label: "Maison connectée", sub: "sans pièce : rangés par famille", kind: "room", col: "#FFB340", devs: [
    { id: "capteurs", name: "Capteurs ×5", ico: "sensor", wifi: 1, up: 1, ms: 14 },
    { id: "prises", name: "Prises ×3", ico: "plug", wifi: 1, up: 1, ms: 11 },
    { id: "ampoules", name: "Ampoules ×4", ico: "bulb", wifi: 1, up: 1, ms: 12 },
    { id: "camera", name: "Caméra", ico: "camera", wifi: 1, up: 1, ms: 9 },
    { id: "thermostat", name: "Thermostat", ico: "thermo", wifi: 1, up: 1, ms: 16 },
    { id: "aspirateur", name: "Aspirateur", ico: "vacuum", wifi: 1, up: 0 }] },
};
const ROOMS = Object.keys(NODES).filter((id) => NODES[id].kind === "room");
const DEVS = {};                                // appareil par identifiant

/* un flux = une application qui parle : path[0] émet vers le dernier ; r = débit (octets/s) par scénario.
   dev = l'appareil concerné quand un bout du flux est une pièce ; est = débit estimé (réparti au prorata des connexions), pas mesuré. */
const FLOWS = [
  { app: "jellyfin", host: "nas", path: ["nas", "cine"], dev: "tele", est: 1, proto: "media", r: [4.2e6, 0, 6.5e6], note: "Lecture d'un film" },
  { app: "delugevpn", host: "nas", path: ["nas", "box", "internet"], proto: "torrent", r: [0.9e6, 0.4e6, 90e6], note: "Partage torrent derrière VPN" },
  { app: "sabnzbd", host: "nas", path: ["internet", "box", "nas"], proto: "https", r: [0, 0, 14e6], note: "Téléchargement Usenet" },
  { app: "nginx-proxy", host: "nas", path: ["internet", "box", "nas"], proto: "https", r: [33e3, 9e3, 80e3], note: "Entrées publiques" },
  { app: "navidrome", host: "nas", path: ["nas", "cine"], dev: "ampli", est: 1, proto: "media", r: [160e3, 0, 160e3], note: "Musique" },
  { app: "vaultwarden", host: "nas", path: ["salon", "nas"], dev: "tel", est: 1, proto: "https", r: [12e3, 3e3, 20e3], note: "Coffre de mots de passe" },
  { app: "partages SMB", host: "nas", path: ["nas", "bureau"], dev: "pc", est: 1, proto: "smb", r: [210e3, 0, 1.4e6], note: "Fichiers du NAS" },
  { app: "paperless", host: "nas", path: ["bureau", "nas"], dev: "portable", est: 1, proto: "https", r: [24e3, 0, 60e3], note: "Documents numérisés" },
  { app: "ollama", host: "nas", path: ["clawhost", "nas"], proto: "ai", r: [175e3, 20e3, 300e3], note: "Requêtes vers le LLM local" },
  { app: "home-assistant", host: "nas", path: ["nas", "ha"], proto: "domotique", r: [17e3, 15e3, 17e3], note: "VM domotique" },
  { app: "domotique", host: "ha", path: ["domo", "ha"], dev: "capteurs", est: 1, proto: "domotique", r: [9e3, 8e3, 9e3], note: "Capteurs et prises" },
  { app: "infradash", host: "homelab", path: ["homelab", "nas"], proto: "ssh", r: [47e3, 50e3, 50e3], note: "Collecte du tableau de bord" },
  { app: "sauvegarde", host: "homelab", path: ["homelab", "nas"], proto: "smb", r: [0, 84e6, 0], note: "Sauvegarde nocturne" },
  { app: "victoriametrics", host: "homelab", path: ["nas", "homelab"], proto: "metrics", r: [22e3, 22e3, 22e3], note: "Métriques" },
  { app: "adguardhome", host: "homelab", path: ["salon", "homelab"], dev: "tablette", est: 1, proto: "dns", r: [1.8e3, 0.9e3, 4e3], note: "Requêtes DNS" },
  { app: "unbound", host: "homelab", path: ["homelab", "box", "internet"], proto: "dns", r: [1.2e3, 0.6e3, 3e3], note: "Résolution DNS" },
  { app: "tailscale mobiles", host: "homelab", path: ["homelab", "mobile"], proto: "tailscale", r: [9e3, 1e3, 30e3], note: "Accès distant" },
  { app: "n8n", host: "vps", path: ["vps", "homelab"], proto: "tailscale", r: [4e3, 4e3, 4e3], note: "Automatisations" },
  { app: "openclaw", host: "clawhost", path: ["clawhost", "box", "internet"], proto: "ai", r: [42e3, 6e3, 120e3], note: "Agent IA" },
  { app: "sauvegarde", host: "clawhost", path: ["clawhost", "nas"], proto: "smb", r: [0, 21e6, 0], note: "Sauvegarde nocturne" },
];

/* calque « destinations Internet » : où vont les connexions sortantes (pays, usage, nombre de connexions par scénario) */
const DESTS = [
  { pays: "Pays-Bas", quoi: "torrent, via le VPN", app: "delugevpn", conns: [212, 96, 640] },
  { pays: "États-Unis", quoi: "IA dans le cloud", app: "openclaw", conns: [14, 3, 22] },
  { pays: "Allemagne", quoi: "Usenet", app: "sabnzbd", conns: [0, 0, 30] },
  { pays: "France", quoi: "DNS", app: "unbound", conns: [31, 12, 44] },
  { pays: "Irlande", quoi: "visiteurs du site", app: "nginx-proxy", conns: [6, 2, 9] },
];

/* liens vers les autres écrans, par machine : [libellé, destination, externe ?] */
const LINKS = {
  homelab: [["Fiche machine", "Machines › Homelab"], ["Ses conteneurs", "Port Docker › Homelab"], ["Ports ouverts", "Réseau › Ports"], ["Vulnérabilités", "Sécurité › Vulnérabilités"], ["Planning & crons", "Machines › Planning"], ["AdGuard Home", "interface web", 1]],
  nas: [["Fiche machine", "Machines › NAS"], ["Ses conteneurs", "Port Docker › NAS"], ["Stockage & montages", "Stockage"], ["Sauvegardes", "Stockage › Sauvegardes"], ["Vulnérabilités", "Sécurité › Vulnérabilités"], ["Interface Unraid", "interface web", 1]],
  clawhost: [["Fiche machine", "Machines › clawhost"], ["Ses conteneurs", "Port Docker › clawhost"], ["Vulnérabilités", "Sécurité › Vulnérabilités"], ["Journal", "Journal"]],
  box: [["Réseau local", "Réseau › Réseau local"], ["Exposition Internet", "Réseau › Exposition Internet"], ["Interface du routeur", "interface web", 1]],
  internet: [["Flux sortants", "Réseau › Flux sortants (carte du monde)"], ["Exposition Internet", "Réseau › Exposition Internet"]],
  ha: [["Machine virtuelle", "Machines › NAS"], ["Home Assistant", "interface web", 1]],
  vps: [["Tailscale et domaines", "Réseau › Exposition Internet"], ["n8n", "interface web", 1]],
  mobile: [["Appareils Tailscale", "Réseau › Exposition Internet"]],
};
const ROOM_LINKS = [["Ses appareils", "Réseau › Réseau local, filtré sur cette pièce"], ["Ranger un appareil dans une pièce", "Réseau › Réseau local (fiche de l'appareil)"], ["Ports ouverts", "Réseau › Ports"]];

/* ------------------------------------------------------------------ outils */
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
const nfr = (v, d) => v.toLocaleString("fr-FR", { maximumFractionDigits: d, minimumFractionDigits: 0 });
function fmtRate(b) {
  if (b < 1) return "0";
  if (b < 1e3) return nfr(b, 0) + " o/s";
  if (b < 1e6) return nfr(b / 1e3, b < 1e4 ? 1 : 0) + " ko/s";
  return nfr(b / 1e6, b < 1e7 ? 1 : 0) + " Mo/s";
}
const rateTxt = (f) => (f.est ? "≈ " : "") + fmtRate(f.rate);            // « ≈ » devant tout débit estimé
const msTxt = (v) => nfr(v, v < 10 ? 1 : 0) + " ms";
const heatCol = (u) => (u > 0.85 ? "#FF453A" : u > 0.6 ? "#FF9F0A" : "#30D158");
const heatWord = (u) => (u > 0.85 ? "saturé" : u > 0.6 ? "chargé" : "fluide");
const latCol = (ms, loss) => (loss >= 1 || ms > 80 ? "#FF453A" : ms > 30 ? "#FF9F0A" : "#30D158");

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
function rr(g, x, y, w, h, r) { g.beginPath(); g.roundRect(x, y, w, h, r); }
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
const SANS = '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, system-ui, sans-serif';
const MONO = 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace';

/* ------------------------------------------------------------------ simulation */
const SIM = { scen: 0, t: 0, rankT: 0, w: [1, 0, 0], act: 1, jit: 1, fast: 0 };   // scen = situation dominante, w = dosage des trois situations
const EDGES = new Map();          // lien physique « a|b » -> { a, b, flows, cap, kind, rate, usage, strands, est }
let RANK = [];                    // flux triés du plus bavard au moins bavard

(function build() {
  FLOWS.forEach((f, i) => {
    f.id = i; f.rate = f.r[0]; f.ph = Math.random() * TAU; f.acc = Math.random(); f.usage = 0; f.edges = [];
    for (let k = 0; k < f.path.length - 1; k++) {
      const a = f.path[k], b = f.path[k + 1];
      let e = EDGES.get(a + "|" + b) || EDGES.get(b + "|" + a);
      if (!e) {
        const wan = a === "internet" || b === "internet", ts = f.proto === "tailscale";
        e = { a, b, key: a + "|" + b, flows: [], kind: wan ? "wan" : ts ? "ts" : "lan", cap: wan ? 100e6 : ts ? 0 : 125e6, rate: 0, usage: 0, strands: [] };
        EDGES.set(e.key, e);
      }
      e.flows.push(f); f.edges.push(e);
    }
  });
  EDGES.forEach((e) => (e.est = e.flows.every((f) => f.est)));              // lien dont tous les débits sont estimés : dessiné en tirets
  for (const id in NODES) {
    const n = NODES[id];
    Object.assign(n, { id, rate: 0, hist: [], cpuNow: (n.cpu || [0])[0], msNow: n.ms ? n.ms[0] : null, lossNow: 0 });
    if (n.kind !== "room") continue;
    n.devs.forEach((d) => { d.room = id; d.rate = 0; d.flow = null; DEVS[d.id] = d; });
    const up = n.devs.filter((d) => d.up);
    n.nUp = up.length;
    n.msNow = up.reduce((a, d) => a + d.ms, 0) / Math.max(1, up.length);     // temps de réponse moyen des appareils présents
    n.sub = n.sub || `${n.devs.length} appareils`;
  }
  for (const d of DESTS) d.flow = FLOWS.find((f) => f.app === d.app && f.path.includes("internet"));
})();
const edgeOf = (a, b) => EDGES.get(a + "|" + b) || EDGES.get(b + "|" + a);
const flowsOf = (id) => FLOWS.filter((f) => f.path[0] === id || f.path[f.path.length - 1] === id || (id === "box" && f.path.includes("box")));
/* nom d'un bout de flux ; si c'est une pièce, on donne directement l'appareil concerné */
const endLabel = (f, id) => (NODES[id].kind === "room" && f.dev ? DEVS[f.dev].name : NODES[id].label);

/* ------------------------------------------------------------------ frise des dernières 24 h (retour en arrière)
   Horloge fictive : il est 16 h 10. Les trois situations d'exemple sont posées sur la journée : le calme presque partout,
   le pic d'hier soir (fibre saturée vers 21 h 30) et la sauvegarde nocturne (de 3 h à 4 h).
   TL.h = recul de l'instant affiché, en heures (0 = direct). */
const NOW_MIN = 16 * 60 + 10;
const TL = { h: 0, N: 288, play: false, goal: null };       // N pas de 5 min, comme l'historique 24 h d'InfraDash
const H_PIC = 18 + 40 / 60, H_SAUV = 12 + 40 / 60;         // hier 21 h 30 et aujourd'hui 3 h 30, en heures de recul
const SHORTCUT = [0, 12 + 50 / 60, H_PIC];                 // raccourcis : maintenant, sauvegarde (3 h 20), pic d'hier soir
const EVENTS = [
  { h: H_PIC, half: 0.9, b: "Pic", more: " du soir · saturé", col: "#FF453A" },
  { h: H_SAUV, half: 0.75, b: "Sauvegarde", more: " · chargé", col: "#FF9F0A" },
];
const plateau = (h, c, half, edge) => 1 - smooth(half, half + edge, Math.abs(h - c));
/* poids des trois situations à l'instant h : [calme, sauvegarde, saturé] */
function weightsAt(h) {
  const ws = plateau(h, H_PIC, 0.55, 0.35), wb = plateau(h, H_SAUV, 0.5, 0.25) * (1 - ws);
  return [1 - ws - wb, wb, ws];
}
/* activité de fond selon l'heure : creux la nuit (minuit à 6 h), pleine de 9 h 30 à 23 h */
function actAt(h) {
  const hr = ((((NOW_MIN - h * 60) / 60) % 24) + 24) % 24;
  return 0.3 + 0.7 * (smooth(6, 9.5, hr) - smooth(23, 24, hr));
}
const jitAt = (h) => 1 + 0.1 * Math.sin(h * 2.9) + 0.07 * Math.sin(h * 7.3);      // petites variations ; vaut 1 en direct
const flowBase = (f, w = SIM.w, act = SIM.act, jit = SIM.jit) => f.r[0] * w[0] * act * jit + (f.r[1] * w[1] + f.r[2] * w[2]) * (1 + (jit - 1) * 0.3);
const sv = (arr) => arr[0] * SIM.w[0] + arr[1] * SIM.w[1] + arr[2] * SIM.w[2];   // valeur d'un triplet [calme, sauvegarde, saturé] à l'instant affiché
/* place l'instant affiché ; renvoie vrai si la situation dominante a changé (le détail ouvert doit alors se réorganiser) */
function setTime(h) {
  TL.h = clamp(h, 0, 24);
  SIM.w = weightsAt(TL.h); SIM.act = actAt(TL.h); SIM.jit = jitAt(TL.h);
  const s = SIM.w.indexOf(Math.max(...SIM.w)), changed = s !== SIM.scen;
  SIM.scen = s; SIM.fast = 0.8; SIM.rankT = Math.min(SIM.rankT, 0.15);
  return changed;
}
/* heure d'horloge d'un instant, arrondie au pas de 5 min */
function clockAt(h) {
  const m = NOW_MIN - Math.round(h * 12) * 5, mm = ((m % 1440) + 1440) % 1440;
  return { txt: String(Math.floor(mm / 60)).padStart(2, "0") + ":" + String(mm % 60).padStart(2, "0"), hier: m < 0 };
}
const whenTxt = (h) => { const c = clockAt(h); return (c.hier ? "hier " : "") + c.txt; };
function agoTxt(h) {
  const m = Math.round(h * 12) * 5;
  return m < 60 ? `il y a ${m} min` : `il y a ${Math.floor(m / 60)} h${m % 60 ? " " + String(m % 60).padStart(2, "0") : ""}`;
}
/* la courbe de la frise : un point par pas de 5 min, du plus ancien (i = 0, il y a 24 h) au direct (i = N) */
const DAY = [];
for (let i = 0; i <= TL.N; i++) {
  const h = 24 * (1 - i / TL.N), w = weightsAt(h), act = actAt(h), jit = jitAt(h), er = new Map();
  let tot = 0, top = null, topR = 0;
  for (const f of FLOWS) { const r = flowBase(f, w, act, jit); tot += r; if (r > topR) { topR = r; top = f; } for (const e of f.edges) er.set(e, (er.get(e) || 0) + r); }
  let load = 0, edge = null;
  er.forEach((r, e) => { if (e.cap && r / e.cap > load) { load = r / e.cap; edge = e; } });
  DAY.push({ h, tot, top, load: Math.min(1, load), edge });   // load = charge du lien le plus sollicité à cet instant
}

function simStep(dt) {
  SIM.t += dt;
  const quick = SIM.fast > 0;                 // juste après un déplacement sur la frise, les valeurs rejoignent vite leur cible
  SIM.fast -= dt;
  for (const f of FLOWS) {
    const base = flowBase(f);
    const tgt = base * (1 + 0.09 * Math.sin(SIM.t * 0.9 + f.ph) + 0.05 * Math.sin(SIM.t * 2.7 + f.ph * 3));
    f.rate += (tgt - f.rate) * Math.min(1, dt * (quick ? 7 : 1.5));
    if (f.rate < 1) f.rate = 0;
  }
  EDGES.forEach((e) => {
    const by = {};
    e.rate = 0;
    for (const f of e.flows) { e.rate += f.rate; (by[f.proto] = by[f.proto] || { proto: f.proto, rate: 0, top: f }).rate += f.rate; if (f.rate > by[f.proto].top.rate) by[f.proto].top = f; }
    e.usage = e.cap ? Math.min(1, e.rate / e.cap) : 0;
    e.strands = PORDER.filter((p) => by[p]).map((p) => by[p]);
    let tot = 0;
    for (const s of e.strands) { s.w = strandW(s.rate); tot += s.w; }
    const live = e.strands.filter((s) => s.w > 0);
    tot += Math.max(0, live.length - 1) * 2.5;
    let off = -tot / 2;
    for (const s of e.strands) { s.off = off + s.w / 2; if (s.w > 0) off += s.w + 2.5; }
    e.width = tot;
    e.top = e.flows.reduce((m, f) => (f.rate > m.rate ? f : m), e.flows[0]);
  });
  for (const f of FLOWS) f.usage = Math.max(...f.edges.map((e) => e.usage));
  for (const id in DEVS) { DEVS[id].rate = 0; DEVS[id].flow = null; }
  for (const f of FLOWS) if (f.dev) { const d = DEVS[f.dev]; d.rate += f.rate; if (!d.flow || f.rate > d.flow.rate) d.flow = f; }
  for (const id in NODES) {
    const n = NODES[id], k = Math.min(1, dt * (quick ? 6 : 1));
    n.rate = flowsOf(id).reduce((a, f) => a + f.rate, 0);
    if (n.cpu) n.cpuNow += (sv(n.cpu) * (1 + 0.12 * Math.sin(SIM.t * 0.7 + id.length)) - n.cpuNow) * k;
    if (n.ms) n.msNow += (sv(n.ms) * (1 + 0.07 * Math.sin(SIM.t * 1.1 + id.length * 2)) - n.msNow) * k;
    if (n.loss) n.lossNow += (sv(n.loss) - n.lossNow) * k;
  }
  SIM.rankT -= dt;
  if (SIM.rankT <= 0) {
    SIM.rankT = 0.5;
    RANK = FLOWS.slice().sort((a, b) => b.rate - a.rate);
    for (const id in NODES) { const h = NODES[id].hist; h.push(NODES[id].rate); if (h.length > 60) h.shift(); }
  }
}
/* préchauffe : 60 s simulées pour que les valeurs ne démarrent pas à zéro */
for (let i = 0; i < 300; i++) simStep(0.2);

/* ------------------------------------------------------------------ modèle du focus : qui parle à la machine (ou à la pièce) choisie */
function focusModel(id) {
  let rows = [];
  for (const f of FLOWS) {
    const i = f.path.indexOf(id); if (i < 0) continue;
    const first = f.path[0], last = f.path[f.path.length - 1];
    if (i > 0 && i < f.path.length - 1) rows.push({ f, left: first === "internet" ? last : first, right: "internet" });   // transit (routeur) : local à gauche, Internet à droite
    else rows.push({ f, peer: i === 0 ? last : first });
  }
  rows.sort((a, b) => b.f.r[SIM.scen] - a.f.r[SIM.scen] || b.f.rate - a.f.rate);
  rows = rows.slice(0, 8);
  const side = {}; let k = 0;
  for (const r of rows) if (r.peer) { if (!(r.peer in side)) side[r.peer] = k++ % 2 ? "L" : "R"; if (side[r.peer] === "L") r.left = r.peer; else r.right = r.peer; }
  const order = (key) => {
    const m = {};
    rows.forEach((r, i) => { if (r[key]) (m[r[key]] = m[r[key]] || []).push(i); });
    return Object.keys(m).sort((a, b) => m[a].reduce((x, y) => x + y) / m[a].length - m[b].reduce((x, y) => x + y) / m[b].length);
  };
  const m = { id, rows, left: order("left"), right: order("right") };
  if (NODES[id].kind === "room") {             // une pièce : un emplacement par appareil, les présents et les plus bavards d'abord
    const base = (d) => FLOWS.reduce((a, f) => a + (f.dev === d.id ? f.r[SIM.scen] : 0), 0);
    m.devs = NODES[id].devs.slice().sort((a, b) => b.up - a.up || base(b) - base(a));
  }
  return m;
}

/* ------------------------------------------------------------------ particules
   Une « scène » fournit la géométrie : segs(f), len(f, seg), visible(f), usage(f, seg), point(f, seg, d). */
const PART = { list: [], tagT: 0 };
const REDUCED = window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches;
function partReset() { PART.list.length = 0; PART.tagT = 0.6; }
function partStep(dt, sc) {
  const top = RANK[0];
  for (const f of FLOWS) {
    if (!sc.visible(f) || f.rate < 300) continue;
    f.acc += (0.5 + inten(f.rate) * 1.7) * dt * (REDUCED ? 0.3 : 1);
    while (f.acc >= 1) { f.acc -= 1; if (PART.list.length < 900) PART.list.push({ f, seg: 0, d: 0, jit: Math.random() * 2 - 1, big: f === top && Math.random() < 0.3 }); }
  }
  PART.tagT -= dt;
  if (!REDUCED && top && top.rate > 300 && PART.tagT <= 0 && sc.visible(top)) { PART.tagT = 2.6; PART.list.push({ f: top, seg: 0, d: 0, jit: 0, tag: 1 }); }
  const keep = [];
  for (const p of PART.list) {
    if (!sc.visible(p.f)) continue;
    const n = sc.segs(p.f); if (p.seg >= n) continue;
    const slow = 1 - 0.72 * smooth(0.55, 1, sc.usage(p.f, p.seg));      // lien chargé : les paquets ralentissent et s'entassent
    p.d += (130 + 62 * inten(p.f.rate)) * slow * dt * (p.tag ? 0.85 : 1);
    let L = sc.len(p.f, p.seg), dead = false;
    while (p.d >= L) { p.d -= L; p.seg++; if (p.seg >= n) { dead = true; break; } L = sc.len(p.f, p.seg); }
    if (!dead) keep.push(p);
  }
  PART.list = keep;
}
