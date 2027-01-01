/* InfraDash, nouvelle interface : le matériel de la baie, construit pièce par pièce.
   Chaque fonction ajoute un appareil à la scène et rend { majour(modele) } : la même pièce, remise à jour quand les mesures changent.
   Aucune valeur du réseau réel n'est écrite ici : textes, débits et états viennent du modèle (donnees.js).
   Cotes : 1 unité = 10 cm environ, façade de la baie en z = 0. */
import { T, V, PI, teinte, police, jeter, VERT } from "./outils3d.js";
import { placePort, placePrise, Y_SWITCH, Y_BRASSAGE } from "./cables.js";
import { DISQUE_PLEIN } from "./morceaux.js";
import { nombre } from "./outils.js";

const BAS = 2.35, HAUT = 7.1, SOMMET = BAS + HAUT, LARGEUR = 5.7, FOND = 4.4;   // la baie : pied, hauteur, dessus, largeur, profondeur
export const SPHERE = V(-0.35, SOMMET + 2.5, -1.75);
const ALERTE = "#ffab3d";

/* ---------- pièce : mur à lames, meuble bas ---------- */
export function decor({ scene, toile, matiere, lumineux, bloc, objet, M }) {
  const n = 150, lames = new T.InstancedMesh(bloc(0.2, 24, 0.22, 0.03, 1), matiere("#2b313b", 0.55, 0.1), n), o = new T.Object3D();
  for (let i = 0; i < n; i++) { o.position.set((i - n / 2) * 0.36 + 3, 11, -6.6); o.updateMatrix(); lames.setMatrixAt(i, o.matrix); }
  lames.receiveShadow = true; scene.add(lames);
  objet(new T.PlaneGeometry(60, 30), matiere("#0b0e13", 0.9), 0, 11, -6.75, scene, false);

  const noyer = toile(1024, 256, (g, l, h) => {
    const d = g.createLinearGradient(0, 0, 0, h); d.addColorStop(0, "#7a4722"); d.addColorStop(1, "#5a3216"); g.fillStyle = d; g.fillRect(0, 0, l, h);
    for (let i = 0; i < 260; i++) {   // veines du bois
      const y = Math.random() * h, a = 2 + Math.random() * 6;
      g.strokeStyle = `rgba(${Math.random() > 0.4 ? "40,20,8" : "190,130,80"},${0.05 + Math.random() * 0.13})`; g.lineWidth = 0.6 + Math.random() * 1.8;
      g.beginPath(); for (let x = 0; x <= l; x += 32) g.lineTo(x, y + Math.sin(x * 0.006 + i) * a); g.stroke();
    }
  });
  objet(bloc(5.9, 0.03, 0.04, 0.01), lumineux("#bcd8ff", 1.5), 0, BAS - 0.215, 0.2, scene, false);
  objet(bloc(6.7, 0.2, 4.9, 0.05), matiere("#ffffff", 0.42, 0, { map: noyer, bumpMap: noyer, bumpScale: 0.3 }), 0, BAS - 0.1, -2.15);
  for (const x of [-3.15, 3.15]) for (const z of [0.12, -4.4]) objet(bloc(0.13, BAS - 0.2, 0.13, 0.02), M.graphite, x, (BAS - 0.2) / 2, z);
  for (const z of [0.12, -4.4]) objet(bloc(6.3, 0.1, 0.1, 0.02), M.graphite, 0, 0.16, z);
}

/* ---------- la baie : montants, chapeau, vitres fumées, filets lumineux, porte vitrée. Rend la porte, qui pivote à droite ---------- */
export function baie({ scene, toile, matiere, lumineux, accent, bloc, boite, objet, M }) {
  const milieu = BAS + HAUT / 2;
  objet(bloc(LARGEUR, 0.24, FOND, 0.06), M.noir, 0, SOMMET - 0.12, -FOND / 2 + 0.1);
  objet(bloc(LARGEUR, 0.2, FOND, 0.05), M.noir, 0, BAS + 0.1, -FOND / 2 + 0.1);
  const rail = toile(64, 1024, (g, l, h) => {
    g.fillStyle = "#8a929d"; g.fillRect(0, 0, l, h);
    for (let y = 10; y < h; y += 21) { g.fillStyle = "#05070a"; g.fillRect(20, y, 24, 12); g.strokeStyle = "rgba(255,255,255,.35)"; g.strokeRect(20, y, 24, 12); }
  });
  for (const s of [-1, 1]) {
    objet(bloc(0.3, HAUT - 0.4, 0.34, 0.05), M.noir, s * (LARGEUR / 2 - 0.15), milieu, -0.07);
    objet(bloc(0.22, HAUT - 0.4, 0.3, 0.04), M.noir, s * (LARGEUR / 2 - 0.12), milieu, -FOND + 0.3);
    objet(boite(0.03, HAUT - 0.42, FOND - 0.6), M.fume, s * (LARGEUR / 2 - 0.04), milieu, -FOND / 2 + 0.1, scene, false);
    objet(bloc(0.035, HAUT - 0.5, 0.03, 0.012), accent(1.61), s * (LARGEUR / 2 - 0.15), milieu, 0.108, scene, false);      // filet de façade
    objet(bloc(0.05, HAUT - 0.7, 0.06, 0.02), lumineux("#bcd8ff", 1.7), s * 2.47, milieu, -0.36, scene, false);             // lumière intérieure
    objet(boite(0.26, HAUT - 0.5, 0.05), matiere("#ffffff", 0.34, 0.9, { map: rail }), s * 2.29, milieu, -0.14);
  }
  objet(bloc(LARGEUR - 0.5, 0.03, 0.03, 0.012), accent(1.61), 0, SOMMET - 0.12, 0.108, scene, false);
  const tole = toile(128, 128, (g, l, h) => {
    g.fillStyle = "#0d1015"; g.fillRect(0, 0, l, h); g.fillStyle = "#020304";
    for (let y = 0; y < 8; y++) for (let x = 0; x < 8; x++) { g.beginPath(); g.arc(x * 16 + 8 + (y % 2) * 8, y * 16 + 8, 5, 0, 7); g.fill(); }
  }, { repete: [9, 11] });
  objet(boite(LARGEUR - 0.4, HAUT - 0.4, 0.05), matiere("#ffffff", 0.5, 0.6, { map: tole }), 0, milieu, -FOND + 0.2);

  const porte = new T.Group(), l = LARGEUR - 0.1, h = HAUT - 0.1; porte.position.set(LARGEUR / 2 - 0.02, milieu, 0.16); scene.add(porte);
  objet(boite(l, h, 0.035), M.verre, -l / 2, 0, 0, porte, false);
  for (const y of [h / 2, -h / 2]) objet(bloc(l, 0.07, 0.06, 0.02), M.graphite, -l / 2, y, 0, porte);
  for (const x of [0, -l]) objet(bloc(0.07, h, 0.06, 0.02), M.graphite, x, 0, 0, porte);
  objet(bloc(0.05, 0.9, 0.1, 0.02), M.alu, -l + 0.16, 0, 0.06, porte);
  return porte;
}

/* ---------- appareils en rack ---------- */
/* prise réseau : trou sombre, contacts dorés, languette */
function prise(g, x, y, l, h) {
  g.fillStyle = "#030405"; g.fillRect(x, y, l, h); g.fillStyle = "#14181e"; g.fillRect(x + l * 0.1, y + h * 0.1, l * 0.8, h * 0.62);
  g.fillStyle = "#030405"; g.fillRect(x + l * 0.3, y + h * 0.7, l * 0.4, h * 0.3);
  g.fillStyle = "#d9a441"; for (let i = 0; i < 8; i++) g.fillRect(x + l * (0.17 + i * 0.085), y + h * 0.1, l * 0.035, h * 0.28);
  g.strokeStyle = "rgba(255,255,255,.22)"; g.lineWidth = 2; g.strokeRect(x, y, l, h);
}
/* une unité de rack : façade, caisson, quatre vis */
function unite({ appareil, objet, bloc, boite, plan, matiere, zone, M }, nom, y, h, m, facade, cible) {
  const g = appareil(nom, 0, y, 0);
  objet(bloc(4.84, h, 0.06, 0.02), m, 0, 0, 0, g); objet(boite(4.5, h - 0.05, 1.8), M.profond, 0, 0, -0.95, g);
  for (const x of [-2.29, 2.29]) for (const d of [-0.13, 0.13]) objet(new T.CylinderGeometry(0.045, 0.045, 0.04, 14), M.alu, x, d, 0.03, g).rotation.x = PI / 2;
  if (facade) plan(4.4, h * 0.96, matiere("#ffffff", 0.45, 0.2, { map: facade, transparent: true }), 0, 0, 0.033, g);
  zone(g, boite(4.84, h, 0.3), 0, 0, 0, cible);
  return g;
}

export function brassage(o) {
  unite(o, "brassage", Y_BRASSAGE, 0.44, o.M.noir, o.toile(2200, 220, (g) => {
    const X = (x) => (x + 2.2) * 500;
    g.fillStyle = "#aab2bd"; for (let b = 0; b < 3; b++) { g.beginPath(); g.roundRect(X(placePrise(b * 8 + 1)) - 46, 72, 646, 104, 8); g.fill(); }
    for (let n = 1; n <= 24; n++) { prise(g, X(placePrise(n)) - 33, 82, 66, 82); police(g, 30); g.fillStyle = "#aeb8c6"; g.textAlign = "center"; g.fillText(n, X(placePrise(n)), 58); }
  }), ["decor", "brassage"]);
}
export function reserve(o) {
  unite(o, "reserve", 7.96, 0.46, o.matiere("#2b3f49", 0.45, 0.5), o.toile(2200, 220, (g) => {
    for (let b = 0; b < 4; b++) for (let i = 0; i < 6; i++) for (let r = 0; r < 2; r++) prise(g, 520 + b * 370 + i * 56, 34 + r * 78, 48, 62);
    police(g, 34); g.fillStyle = "#8ba3ad"; g.fillText("en réserve", 60, 122);
  }), ["decor", "reserve"]);
}

/* switch : 16 ports, un voyant par port qui bat au rythme du débit, petit écran */
export function commutateur(o) {
  const { toile, matiere, objet, plan, bloc, animations, M } = o, g = unite(o, "switch", Y_SWITCH, 0.5, M.noir, null, ["switch", ""]);
  const facade = toile(1830, 220), ecran = toile(512, 160); let modele = null, ecrit = null, dessine = "";
  objet(bloc(3.7, 0.46, 0.1, 0.035), M.alu, 0, 0, 0.02, g); plan(3.66, 0.44, matiere("#ffffff", 0.42, 0.25, { map: facade, transparent: true }), 0, 0, 0.0735, g);
  objet(bloc(0.86, 0.3, 0.03, 0.02), M.profond, 1.4, 0, 0.075, g); plan(0.8, 0.25, new T.MeshBasicMaterial({ map: ecran, transparent: true, toneMapped: false }), 1.4, 0, 0.093, g);
  const voyants = new T.InstancedMesh(new T.CircleGeometry(0.018, 12), new T.MeshBasicMaterial(), 16), place = new T.Object3D(), c = teinte("#000000"), eteint = teinte("#0c1015"), debits = new Array(16).fill(undefined);
  for (let i = 0; i < 16; i++) { place.position.set(-1.33 + (i >> 1) * 0.058, i % 2 ? -0.04 : 0.04, 0.076); place.updateMatrix(); voyants.setMatrixAt(i, place.matrix); voyants.setColorAt(i, eteint); }
  g.add(voyants);
  animations.push((t) => {   // undefined : port libre ; null : branché, débit inconnu
    debits.forEach((v, i) => {
      const bat = Math.sin(t * (3 + Math.min(v || 0, 40) * 0.6) + i * 1.7) + Math.sin(t * 7.3 + i) * 0.5 > -0.35;
      voyants.setColorAt(i, v === undefined ? eteint : c.copy(VERT).multiplyScalar(v && bat ? 3.4 : 0.6));
    });
    voyants.instanceColor.needsUpdate = true;
  });
  const dessinerFacade = (nom) => facade.redessiner((g2) => {
    const X = (x) => (x + 1.83) * 500, Y = (y) => 110 - y * 500;
    g2.fillStyle = "#1b2027"; for (const x of [-0.83, 0.11]) { g2.beginPath(); g2.roundRect(X(x), 16, 405, 188, 10); g2.fill(); }
    for (let n = 1; n <= 16; n++) { const [x, y] = placePort(n); prise(g2, X(x) - 41, Y(y) - 36, 82, 72); }
    police(g2, 24); g2.fillStyle = "#3f4955"; g2.fillText(nom.slice(0, 26), 40, 188, 320);
  });
  return { majour(m) {
    modele = m; const lu = m.etatSwitch === "lu"; g.allume = lu ? 1 : 0;
    if (ecrit !== m.facade.switch) dessinerFacade(ecrit = m.facade.switch);
    debits.fill(undefined); if (lu) for (const p of m.ports) if (p.actif && p.n >= 1 && p.n <= 16) debits[p.n - 1] = p.mbps;
    const cle = JSON.stringify([lu, debits]); if (cle === dessine) return; dessine = cle;
    const r = modele.ports.find((p) => p.actif && p.bout === "routeur"), v = r ? r.mbps : null;
    ecran.redessiner((g2) => {
      if (!lu) return;
      police(g2, 84, 600); g2.fillStyle = "#eaf3ff"; g2.textBaseline = "middle"; g2.fillText(nombre(v, v !== null && v < 10 ? 1 : 0), 30, 80, 150);
      police(g2, 36); g2.fillStyle = "#8ea6c4"; g2.fillText("Mb/s", 188, 90);
      // une barre par port, échelle logarithmique : 20 kb/s et 900 Mb/s restent lisibles ensemble
      debits.forEach((d, i) => { const b = d === undefined ? 0 : 5 + 21 * Math.log10(1 + Math.max(0, d || 0) * 30); g2.fillStyle = b ? "#6fb0ff" : "#1c2838"; g2.fillRect(296 + i * 13, 128 - Math.max(3, b), 8, Math.max(3, b)); });
    });
  } };
}

/* ---------- étagère : le Raspberry de Home Assistant et le mini PC du Homelab ---------- */
const ETAGERE = 6.62;
export function etagere({ bloc, objet, M }) { objet(bloc(4.84, 0.07, 2.7, 0.02), M.graphite, 0, ETAGERE - 0.035, -1.4); objet(bloc(4.84, 0.16, 0.05, 0.02), M.graphite, 0, ETAGERE - 0.06, -0.03); }

export function homeAssistant({ appareil, toile, matiere, lumineux, bloc, boite, objet, plan, zone, brosse, animations, M }) {
  const g = appareil("ha", -0.98, ETAGERE, -0.62), l = 0.62, h = 0.4, r = 0.15, s = new T.Shape();   // capot arrondi en aluminium
  s.moveTo(-l, 0.12); s.lineTo(-l, h - r); s.quadraticCurveTo(-l, h, -l + r, h); s.lineTo(l - r, h); s.quadraticCurveTo(l, h, l, h - r); s.lineTo(l, 0.12); s.closePath();
  objet(new T.ExtrudeGeometry(s, { depth: 0.86, bevelEnabled: true, bevelSize: 0.025, bevelThickness: 0.025, bevelSegments: 3, curveSegments: 10 }), matiere("#8f98a4", 0.46, 0.75, { roughnessMap: brosse }), 0, 0, -0.43, g);
  objet(bloc(1.24, 0.14, 0.9, 0.03), M.noir, 0, 0.07, 0.01, g);
  for (let i = 0; i < 7; i++) objet(bloc(0.03, 0.012, 0.6, 0.005), M.profond, -0.24 + i * 0.08, 0.428, 0, g, false);
  plan(0.34, 0.17, new T.MeshBasicMaterial({ map: toile(256, 128, (c) => {   // petite maison gravée
    c.strokeStyle = "#2b3340"; c.lineWidth = 9; c.lineJoin = "round"; c.beginPath(); c.moveTo(84, 66); c.lineTo(128, 26); c.lineTo(172, 66); c.lineTo(172, 108); c.lineTo(84, 108); c.closePath(); c.stroke();
    c.beginPath(); c.moveTo(128, 106); c.lineTo(128, 62); c.stroke();
  }), transparent: true }), 0, 0.26, 0.457, g);
  const rouge = teinte("#ff4a3d"), voyant = lumineux("#ff4a3d", 5), lueur = new T.PointLight("#ff4030", 0.5, 1.1, 1.6);
  objet(bloc(0.16, 0.035, 0.02, 0.01), voyant, 0, 0.075, 0.465, g, false); lueur.position.set(0, 0.05, 0.62); g.add(lueur);
  animations.push(() => { voyant.color.copy(rouge).multiplyScalar(0.1 + 4.9 * g.feu); lueur.intensity = 0.5 * g.feu; });
  zone(g, boite(1.35, 0.5, 1.1), 0, 0.22, 0, ["port", "ha"]);
  return { majour(m) { g.allume = m.etatSwitch === "lu" && m.ports.some((p) => p.actif && p.bout === "ha") ? 1 : 0; } };
}

/* jauge de disque en façade : un trait lumineux, ambre quand le disque est presque plein */
function jaugeDisque({ accent, lumineux, bloc, objet }, appareil, g, l, x, y, z, h) {
  const bleu = accent(2.48, appareil), ambre = lumineux(ALERTE, 2.6), o = objet(bloc(l, h, 0.012, 0.006), bleu, x, y, z, g, false); o.visible = false;
  return (pct) => { o.visible = pct !== null; if (pct === null) return; const v = Math.max(0.02, Math.min(100, pct) / 100); o.scale.x = v; o.position.x = x - (l * (1 - v)) / 2; o.material = pct >= DISQUE_PLEIN ? ambre : bleu; };
}

export function homelab(o) {
  const { appareil, matiere, accent, bloc, boite, objet, zone, animations, M } = o, g = appareil("homelab", 1.02, ETAGERE, -0.68);
  objet(bloc(1.3, 0.52, 1.25, 0.1, 5), M.alu, 0, 0.29, 0, g); objet(bloc(1.18, 0.03, 1.13, 0.015), matiere("#07090c", 0.38, 0.2), 0, 0.555, 0, g); objet(bloc(1.12, 0.2, 0.03, 0.03), matiere("#07090c", 0.2, 0.3), 0, 0.34, 0.615, g);
  for (const x of [-0.3, -0.08]) objet(bloc(0.15, 0.06, 0.01, 0.008), matiere("#10151d", 0.4, 0.2, { emissive: "#1d5cff", emissiveIntensity: 0.5 }), x, 0.34, 0.634, g, false);   // prises USB
  const bouton = objet(new T.TorusGeometry(0.05, 0.009, 8, 28), accent(2.48, g), 0.36, 0.34, 0.634, g, false); animations.push((t) => bouton.scale.setScalar(1 + Math.sin(t * 2) * 0.05));
  objet(bloc(1.02, 0.022, 0.01, 0.006), matiere("#0a0c10", 0.6), 0, 0.12, 0.627, g, false); const disque = jaugeDisque(o, g, g, 1.02, 0, 0.12, 0.63, 0.026);
  zone(g, boite(1.35, 0.62, 1.3), 0, 0.3, 0, ["machine", "homelab"]);
  return { majour(m) { g.allume = m.machines.homelab.etat === "marche" ? 1 : 0; disque(m.machines.homelab.disque); } };
}

/* ---------- le NAS : tour noire, écran, quatre ventilateurs lumineux sur une porte, les disques derrière ---------- */
export function nas(o) {
  const { appareil, toile, matiere, lumineux, accent, bloc, boite, objet, plan, zone, animations, M } = o, l = 3, h = 3.75, p = 3.3, g = appareil("nas", 0, BAS + 0.24, -0.12);
  objet(bloc(l, h, p, 0.1, 5), M.noir, 0, h / 2, -p / 2, g); objet(bloc(l - 0.5, 0.06, p - 0.5, 0.02), M.profond, 0, h + 0.01, -p / 2, g);
  const coin = new T.Shape(); [[0, 0], [0.62, 0], [0.5, -0.075], [0.13, -0.075], [0.075, -0.13], [0.075, -0.62], [0, -0.74]].forEach((q, i) => (i ? coin.lineTo(...q) : coin.moveTo(...q))); coin.closePath();
  const formeCoin = new T.ExtrudeGeometry(coin, { depth: 0.05, bevelEnabled: true, bevelSize: 0.012, bevelThickness: 0.012, bevelSegments: 2 });
  for (const s of [-1, 1]) { objet(formeCoin, M.blanc, -s * (l / 2 - 0.03), h - 0.03, -0.012, g).scale.x = s; objet(formeCoin, M.blanc, -s * (l / 2 - 0.03), 0.03, -0.012, g).scale.set(s, -0.8, 1); }
  objet(bloc(2.62, 0.66, 0.06, 0.05), matiere("#05070a", 0.1, 0.3), 0, h - 0.52, 0.005, g);
  const ecran = toile(1024, 256); plan(2.5, 0.58, new T.MeshBasicMaterial({ map: ecran, transparent: true, toneMapped: false }), 0, h - 0.52, 0.037, g);
  const plaque = toile(420, 78, (c, w, k) => { c.fillStyle = "#aeb6c1"; c.beginPath(); c.roundRect(0, 0, w, k, 14); c.fill(); police(c, 40, 700); c.fillStyle = "#1a1f27"; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText("NAS", w / 2, k / 2 + 3); });
  plan(0.7, 0.13, matiere("#ffffff", 0.35, 0.9, { map: plaque, transparent: true }), 0, 0.105, 0.012, g).receiveShadow = true;

  /* cage des disques : un tiroir par disque du modèle, refaite seulement si la liste change */
  objet(bloc(2.62, 2.62, 0.05, 0.05), M.profond, 0, 1.55, -0.03, g);
  const tiroirs = []; let cles = null;
  const ecrireTiroir = (t, d, marche) => {
    const cle = [d.nom, d.temp, d.pct, d.defaut, marche].join("|"); if (cle === t.cle) return; t.cle = cle;
    t.texte.redessiner((c, w) => { police(c, 46); c.fillStyle = "#dfe6ef"; c.textBaseline = "middle"; c.fillText(d.nom, 34, 50, 330); c.textAlign = "right"; c.fillStyle = "#9ba7b7"; c.fillText(d.temp === null ? "" : `${Math.round(d.temp)}°`, w - 34, 50); });
    const v = d.role === "parite" ? 100 : d.pct; t.barre.visible = v !== null && marche;
    if (v !== null) { const r = Math.max(0.0235, v / 100); t.barre.scale.x = r; t.barre.position.x = 0.1 - 0.64 * (1 - r); t.barre.material = d.role === "parite" ? t.parite : d.pct >= DISQUE_PLEIN ? t.ambre : t.bleu; }
    t.voyant.material.color.copy(d.defaut ? teinte("#ff4a3d") : VERT).multiplyScalar(3);
  };
  const construireTiroirs = (disques) => {
    tiroirs.splice(0).forEach((t) => { o.zones.splice(o.zones.indexOf(t.zone), 1); jeter(t); });
    const pas = Math.min(0.234, 2.57 / Math.max(1, disques.length)), k = pas / 0.234;   // au-delà de 11 disques, les tiroirs s'amincissent
    disques.forEach((d, i) => {
      const t = new T.Group(); t.position.y = 2.72 - i * pas; t.scale.y = k; t.avance = 0; g.add(t);
      objet(bloc(2.46, 0.206, 0.1, 0.025), M.graphite, 0, 0, 0, t); t.texte = toile(1210, 95); plan(2.42, 0.19, matiere("#ffffff", 0.5, 0.1, { transparent: true, map: t.texte }), 0, 0, 0.0515, t);
      objet(bloc(1.28, 0.05, 0.012, 0.012), matiere("#05070a", 0.7), 0.1, 0, 0.05, t, false);
      t.bleu = lumineux("#0a92ff", 1.49); t.ambre = lumineux(ALERTE, 2.4); t.parite = lumineux("#8f9dff", 0.8); t.barre = objet(bloc(1.28, 0.05, 0.014, 0.012), t.bleu, 0.1, 0, 0.052, t, false);
      t.voyant = objet(new T.CircleGeometry(0.018, 10), lumineux("#3ddc97", 3), 0.9, 0, 0.053, t, false);
      t.zone = zone(t, boite(2.46, 0.21, 0.12), 0, 0, 0.02, ["disque", String(i)]); t.zone.tiroir = t; tiroirs.push(t);
    });
  };
  animations.push((t) => tiroirs.forEach((x, i) => { x.voyant.visible = g.feu > 0.5 && Math.sin(t * (5 + i * 0.7) + i * 2) > -0.4; }));

  /* porte à nid d'abeille, charnière à gauche, avec ses quatre ventilateurs */
  const volet = new T.Group(), v = new T.Group(), ventilateurs = []; volet.position.set(-1.36, 1.55, 0.06); g.add(volet); v.position.x = 1.36; volet.add(v);
  for (const y of [1.33, -1.33]) objet(bloc(2.72, 0.09, 0.12, 0.03), M.noir, 0, y, 0.02, v);
  for (const x of [1.32, -1.32]) objet(bloc(0.09, 2.7, 0.12, 0.03), M.noir, x, 0, 0.02, v);
  objet(boite(0.05, 2.6, 0.05), M.profond, 0, 0, 0, v); objet(boite(2.6, 0.05, 0.05), M.profond, 0, 0, 0, v);
  const pale = new T.Shape(); pale.moveTo(0.12, -0.03); pale.bezierCurveTo(0.25, -0.16, 0.4, -0.2, 0.53, -0.1); pale.lineTo(0.5, 0.13); pale.bezierCurveTo(0.38, 0.02, 0.25, 0.03, 0.13, 0.08); pale.closePath();
  const formePale = new T.ExtrudeGeometry(pale, { depth: 0.02, bevelEnabled: false }), matierePale = matiere("#8d97a6", 0.3, 0.2, { transparent: true, opacity: 0.5, side: T.DoubleSide, emissive: "#ffffff", emissiveIntensity: 0.1 });
  o.accents.push({ m: matierePale, force: 1, appareil: g, emission: true });
  [[-0.65, 0.65], [0.65, 0.65], [-0.65, -0.65], [0.65, -0.65]].forEach(([x, y], i) => {
    const f = new T.Group(), roue = new T.Group(); f.position.set(x, y, -0.01); v.add(f); f.add(roue);
    for (let k = 0; k < 9; k++) { const b = objet(formePale, matierePale, 0, 0, 0, roue, false); b.rotation.z = (k / 9) * 2 * PI; b.rotation.x = 0.25; }
    objet(new T.CylinderGeometry(0.135, 0.135, 0.07, 28), M.noir, 0, 0, 0.02, roue, false).rotation.x = PI / 2; objet(new T.CircleGeometry(0.05, 24), accent(0.99, g), 0, 0, 0.06, roue, false);
    objet(new T.TorusGeometry(0.575, 0.024, 10, 64), accent(2.11, g), 0, 0, 0.02, f, false); objet(new T.CircleGeometry(0.62, 40), matiere("#06080b", 0.8), 0, 0, -0.045, f, false);
    roue.sens = i % 2 ? 1 : -1; roue.rotation.z = i; ventilateurs.push(roue);
  });
  const s = 0.118, places = [], place = new T.Object3D();
  for (let a = -9; a <= 9; a++) for (let b = -13; b <= 13; b++) { const x = a * s * 1.5, y = (b + (a % 2 ? 0.5 : 0)) * s * 1.732; if (Math.abs(x) < 1.24 && Math.abs(y) < 1.24) places.push([x, y]); }
  const grille = new T.InstancedMesh(new T.RingGeometry(s * 0.83, s * 1.02, 6, 1), matiere("#3b424d", 0.3, 1), places.length);
  places.forEach(([x, y], i) => { place.position.set(x, y, 0.075); place.updateMatrix(); grille.setMatrixAt(i, place.matrix); }); v.add(grille);
  zone(g, boite(l, h, 0.25), 0, h / 2, 0.02, ["machine", "nas"]).devantLesDisques = true;

  /* écran : le processeur, ou en clair ce qui ne va pas */
  let modele = null;
  const MOTS = { prevu: ["éteint, prévu", "#7f91aa"], a_confirmer: ["à confirmer", ALERTE], panne: ["ne répond pas", "#ff6a6d"], inconnu: ["", "#7f91aa"] };
  const ecrire = (t) => {
    if (!modele) return;
    const x = modele.machines.nas, service = modele.etat.mot === "panne" && modele.etat.machine === "nas" && x.etat === "marche", mot = service ? ["service en panne", "#ff6a6d"] : MOTS[x.etat];
    ecran.redessiner((c, w, k) => {
      if (mot) { police(c, 84, 600); c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = mot[1]; c.globalAlpha = mot[1] === "#ff6a6d" ? 0.7 + 0.3 * Math.sin(t * 5) : 1; c.fillText(mot[0], w / 2, k / 2 + 4, w - 80); return; }
      c.textBaseline = "alphabetic"; police(c, 108, 600); c.fillStyle = "#eef5ff"; c.fillText(nombre(x.cpu, 0, " %"), 40, 128, 260); police(c, 42); c.fillStyle = "#8ea6c4"; c.fillText("processeur", 42, 196);
      // tracé animé, façon cardiogramme : il dit seulement que la machine tourne
      const X0 = 330, L = w - 370, tete = (t * 210) % L; c.strokeStyle = "#7dbbff"; c.lineWidth = 7; c.lineJoin = "round"; c.shadowColor = "#7dbbff"; c.shadowBlur = 16; c.beginPath();
      for (let q = 0; q < L; q += 4) {
        const r = (q % 236) / 236, y = r > 0.42 && r < 0.62 ? [0, -18, 0, 84, -44, 0][Math.floor((r - 0.42) / 0.0334)] || 0 : 0;
        if (((tete - q + L) % L) / L > 0.93) { c.stroke(); c.beginPath(); continue; }
        c.lineTo(X0 + q, 142 - y * 1.05);
      }
      c.stroke();
    });
  };
  return {
    volet, tiroirs, ventilateurs, ecrire,
    majour(m) {
      modele = m; g.allume = m.machines.nas.etat === "marche" ? 1 : 0;
      const c = m.disques.map((d) => d.nom).join("|"); if (c !== cles) { cles = c; construireTiroirs(m.disques); }
      m.disques.forEach((d, i) => ecrireTiroir(tiroirs[i], d, g.allume === 1));
    },
  };
}

/* ---------- clawhost : le cube noir à la pomme lumineuse, au sol ---------- */
export function clawhost(o) {
  const { appareil, matiere, lumineux, bloc, boite, objet, zone, brosse, animations, M } = o, g = appareil("clawhost", 0.1, 0.06, -0.75), l = 2.5, h = 1.86, p = 2.7;
  for (const x of [-1, 1]) for (const z of [-0.15, -p + 0.15]) objet(new T.CylinderGeometry(0.09, 0.1, 0.1, 20), M.graphite, x, 0.05, z, g);
  objet(bloc(l, h, p, 0.09, 5), matiere("#0c0e12", 0.22, 0.55), 0, h / 2 + 0.1, -p / 2, g); objet(bloc(l - 0.16, h - 0.5, 0.03, 0.05), matiere("#0a0c10", 0.3, 0.85, { roughnessMap: brosse }), 0, h / 2 - 0.03, 0.008, g);
  objet(bloc(l - 0.16, 0.22, 0.03, 0.03), matiere("#14181f", 0.5, 0.4), 0, h - 0.06, 0.008, g);
  const pomme = new T.Shape(), feuille = new T.Shape(); pomme.moveTo(0, 0.15);
  [[0.07, 0.21, 0.21, 0.19, 0.25, 0.1], [0.13, 0.03, 0.14, -0.12, 0.27, -0.16], [0.22, -0.29, 0.14, -0.36, 0.07, -0.36], [0.03, -0.36, 0.02, -0.33, -0.02, -0.33], [-0.06, -0.33, -0.07, -0.36, -0.11, -0.36], [-0.22, -0.36, -0.31, -0.16, -0.29, -0.03], [-0.27, 0.13, -0.13, 0.22, 0, 0.15]].forEach((q) => pomme.bezierCurveTo(...q));
  feuille.moveTo(-0.01, 0.21); feuille.bezierCurveTo(-0.02, 0.3, 0.05, 0.38, 0.14, 0.39); feuille.bezierCurveTo(0.15, 0.3, 0.08, 0.22, -0.01, 0.21);
  const blanc = teinte("#f3f7ff"), clair = lumineux("#f3f7ff", 1.7), lueur = new T.PointLight("#dfeaff", 1.6, 2.4, 1.6); lueur.position.set(0, 1.05, 0.5); g.add(lueur);
  for (const f of [pomme, feuille]) objet(new T.ShapeGeometry(f, 20), clair, 0, 1.06, 0.03, g, false);
  animations.push((t) => { clair.color.copy(blanc).multiplyScalar(0.05 + g.feu * (1.5 + Math.sin(t * 1.1) * 0.28)); lueur.intensity = 1.6 * g.feu; });
  objet(bloc(1.9, 0.035, 0.012, 0.01), matiere("#1b2028", 0.6), 0, 0.42, 0.026, g, false); const disque = jaugeDisque(o, g, g, 1.9, 0, 0.42, 0.028, 0.038);
  zone(g, boite(l, h, p), 0, h / 2 + 0.1, -p / 2, ["machine", "clawhost"]);
  return { majour(m) { g.allume = m.machines.clawhost.etat === "marche" ? 1 : 0; disque(m.machines.clawhost.disque); } };
}

/* ---------- onduleur, au sol à gauche ---------- */
export function onduleur({ appareil, toile, matiere, bloc, boite, objet, plan, zone, M }) {
  const g = appareil("onduleur", -4.35, 0, -0.2), l = 1.02, h = 2.5, p = 3, ecran = toile(512, 420), plaque = toile(400, 200); let vu = "";
  objet(bloc(l, h, p, 0.07, 4), M.noir, 0, h / 2, -p / 2, g); objet(bloc(l - 0.1, 0.75, 0.03, 0.04), M.graphite, 0, h - 0.46, 0.004, g); objet(bloc(0.8, 0.64, 0.03, 0.04), matiere("#04070a", 0.1, 0.3), 0, 1.24, 0.006, g);
  plan(0.76, 0.6, new T.MeshBasicMaterial({ map: ecran, transparent: true, toneMapped: false }), 0, 1.24, 0.024, g); plan(0.8, 0.4, matiere("#ffffff", 0.4, 0.3, { transparent: true, map: plaque }), 0, h - 0.46, 0.022, g);
  for (let i = 0; i < 6; i++) objet(bloc(0.72, 0.022, 0.02, 0.008), M.profond, 0, 0.3 + i * 0.09, 0.004, g, false);
  zone(g, boite(l, h, p), 0, h / 2, -p / 2, ["onduleur", ""]);
  return { majour(m) {
    const u = m.onduleur, cle = JSON.stringify([u, m.facade.onduleur]); g.allume = u.secteur === null ? 0 : 1; if (cle === vu) return; vu = cle;
    plaque.redessiner((c, w) => { police(c, 40, 600); c.fillStyle = "#e8edf4"; c.textAlign = "center"; c.fillText(m.facade.onduleur || "Onduleur", w / 2, 112, w - 30); });
    ecran.redessiner((c, w) => {
      if (u.secteur === null) return;   // pas de mesure : écran noir
      const ton = u.secteur ? "61,220,151" : "255,171,61"; c.textAlign = "center"; police(c, 150, 600); c.fillStyle = u.secteur ? "#bff7da" : "#ffd9a0"; c.fillText(nombre(u.minutes, 0), w / 2, 170); police(c, 46); c.fillStyle = `rgba(${ton},.75)`; c.fillText("minutes", w / 2, 232);
      for (let i = 0; i < 6; i++) { c.fillStyle = `rgba(${ton},${u.batterie !== null && u.batterie > i * (100 / 6) ? 0.9 : 0.14})`; c.beginPath(); c.roundRect(76 + i * 62, 290, 48, 66, 9); c.fill(); }
    });
  } };
}

/* ---------- tempo-pi : boîtier orange imprimé, deux carrés de lumière, aujourd'hui et demain ---------- */
const JOURS = { bleu: ["#0a8cff", 1.5], blanc: ["#f2f6ff", 1.08], rouge: ["#ff2f2a", 1.7], inconnu: ["#2a2f38", 1] };
export function tempo({ appareil, toile, matiere, lumineux, bloc, boite, objet, zone }) {
  const g = appareil("tempo", 2.02, SOMMET, -1.05), couches = toile(16, 256, (c, l, h) => { for (let y = 0; y < h; y += 4) { c.fillStyle = y % 8 ? "#9a9a9a" : "#5a5a5a"; c.fillRect(0, y, l, 4); } }, { lineaire: true });
  objet(bloc(1.12, 1.02, 0.82, 0.13, 5), matiere("#ff7a22", 0.5, 0, { emissive: "#ff5a10", emissiveIntensity: 0.16, bumpMap: couches, bumpScale: 1.2 }), 0, 0.53, 0, g); objet(bloc(0.82, 0.48, 0.03, 0.07), matiere("#130a05", 0.15, 0.2), 0, 0.58, 0.4, g);
  const carres = [-0.19, 0.19].map((x) => objet(bloc(0.28, 0.28, 0.02, 0.05), lumineux("#0a8cff", 1.5), x, 0.58, 0.415, g, false)), lueur = new T.PointLight("#3f8dff", 1.1, 1.8, 1.6); lueur.position.set(0, 0.55, 0.8); g.add(lueur);
  zone(g, boite(1.15, 1.05, 0.9), 0, 0.53, 0, ["tempo", ""]);
  return { majour(m) {
    g.allume = m.tempo.joignable ? 1 : 0;
    [m.tempo.jour, m.tempo.demain].forEach((j, i) => { const [c, f] = JOURS[j]; carres[i].material.color.copy(teinte(c)).multiplyScalar(f); });
    lueur.color.copy(teinte(JOURS[m.tempo.jour][0])); lueur.intensity = m.tempo.jour === "inconnu" ? 0 : 1.1;
  } };
}

/* ---------- routeur : huit antennes en couronne, qui portent la sphère ---------- */
export function routeur({ appareil, matiere, accent, bloc, boite, objet, zone, brosse, M }) {
  const g = appareil("routeur", SPHERE.x, SOMMET, SPHERE.z), s = new T.Shape(), q = 1.42, e = 0.5;
  [[-q, -q + e], [-q + e, -q], [q - e, -q], [q, -q + e], [q, q - e], [q - e, q], [-q + e, q], [-q, q - e]].forEach((p, i) => (i ? s.lineTo(...p) : s.moveTo(...p))); s.closePath();
  objet(new T.ExtrudeGeometry(s, { depth: 0.2, bevelEnabled: true, bevelSize: 0.09, bevelThickness: 0.07, bevelSegments: 3 }), matiere("#111419", 0.3, 0.7), 0, 0.1, 0, g).rotation.x = -PI / 2;
  const capot = objet(new T.ExtrudeGeometry(s, { depth: 0.05, bevelEnabled: true, bevelSize: 0.04, bevelThickness: 0.03, bevelSegments: 2 }), matiere("#1c2129", 0.22, 0.9, { roughnessMap: brosse }), 0, 0.4, 0, g); capot.rotation.x = -PI / 2; capot.scale.set(0.82, 0.82, 1);
  const cuivre = matiere("#d2763f", 0.25, 1); for (const [x, z] of [[-0.9, 0.25], [0.9, -0.25]]) objet(bloc(0.05, 0.02, 1.5, 0.008), cuivre, x, 0.49, z, g).rotation.y = 0.5;
  objet(new T.TorusGeometry(0.62, 0.02, 10, 72), accent(2.79), 0, 0.5, 0, g, false).rotation.x = PI / 2; objet(new T.TorusGeometry(0.42, 0.012, 8, 64), accent(1.86), 0, 0.5, 0, g, false).rotation.x = PI / 2;
  objet(new T.CircleGeometry(0.4, 48), accent(0.43), 0, 0.495, 0, g, false).rotation.x = -PI / 2; objet(bloc(1.5, 0.022, 0.012, 0.008), accent(2.11), 0, 0.2, 1.52, g, false);
  const lame = new T.Shape(); [[-0.12, 0], [-0.15, 1.3], [-0.06, 1.62], [0.09, 1.55], [0.13, 1.24], [0.1, 0]].forEach((p, i) => (i ? lame.lineTo(...p) : lame.moveTo(...p))); lame.closePath();
  const formeLame = new T.ExtrudeGeometry(lame, { depth: 0.06, bevelEnabled: true, bevelSize: 0.018, bevelThickness: 0.018, bevelSegments: 2 }), matiereLame = matiere("#14181e", 0.28, 0.75);
  for (let i = 0; i < 8; i++) {
    const a = ((i + 0.5) / 8) * 2 * PI - 0.28, antenne = new T.Group(), inclinee = new T.Group(); antenne.position.set(Math.sin(a) * 1.4, 0.25, Math.cos(a) * 1.4); antenne.rotation.y = a; g.add(antenne); inclinee.rotation.x = 0.52; antenne.add(inclinee);
    objet(formeLame, matiereLame, 0, 0, -0.03, inclinee); objet(bloc(0.014, 1, 0.012, 0.005), accent(1.49), -0.02, 0.72, 0.052, inclinee, false); objet(new T.CylinderGeometry(0.09, 0.09, 0.26, 16), M.graphite, 0, 0, 0, antenne).rotation.z = PI / 2;
  }
  zone(g, boite(3, 0.7, 3), 0, 0.3, 0, ["routeur", ""]);
}

export { SOMMET };
