/* InfraDash, nouvelle interface : le plan du plateau des flux. Où se pose chaque machine et chaque pièce, par où passe un échange,
   et quels échanges on dessine. Calcul pur, sans 3D ni page : contrôlé par tools/test-neuf.mjs, dessiné par plateau.js.

   Repère : le sol vu de dessus. x va de gauche à droite, z du fond vers l'avant, 1 unité = la même que dans la baie.
   Les dalles sont tournées d'un huitième de tour. On raisonne donc dans leur propre repère (u, v), où leurs bords sont droits :
   deux dalles se touchent si elles se recouvrent à la fois en u et en v. */
import { PARENT } from "./reseau.js";

const R = Math.SQRT1_2, INCLINAISON = Math.sin((40 * Math.PI) / 180);   // la caméra regarde le plateau à 40 degrés
export const HAUTEUR = 14.4, LARGEUR = 25;                              // ce que l'écran montre, en unités
const pose = (x, y, cote) => ({ x, z: (y - HAUTEUR / 2) / INCLINAISON, l: cote, p: cote });   // y : hauteur à l'écran, 0 en haut
/* les machines ont une place fixe : on les retrouve toujours au même endroit, comme dans la baie */
export const MACHINES = { internet: pose(-3.7, 1.5, 1.35), routeur: pose(-3.3, 4.3, 2.3), nas: pose(2.5, 2.9, 2.4), switch: pose(0.2, 6.5, 2.1), homelab: pose(5.5, 4.1, 1.8),
  clawhost: pose(8.8, 4, 1.9), ha: pose(10.5, 6.3, 1.7), tempo: pose(6.6, 7.7, 1.5), repeteur: pose(3.4, 9.3, 1.35) };

/* ---------- les pièces ---------- */
const PLACES_MAX = 24, AIR = 0.28;                        // appareils par dalle ; espace minimal entre deux dalles
const CADRE = { x: 12.3, haut: -2.3, bas: 9.7 };         // en haut à gauche, la liste des échanges ; en bas, les usages
const ETIQUETTE = { l: 1.25, h: 0.95 };                   // demi-largeur et hauteur du nom écrit sous la dalle
const SERRER = [1, 0.88, 0.76, 0.64, 0.52, 0.42, 0.34];   // maison trop grande pour le cadre : on réduit toutes les dalles ensemble

const uv = (x, z) => [(x - z) * R, (x + z) * R], demi = (d) => ((d.l + d.p) * R) / 2;
const touche = (a, b, air) => { const [ua, va] = uv(a.x, a.z), [ub, vb] = uv(b.x, b.z); return Math.abs(ua - ub) < (a.p + b.p) / 2 + air && Math.abs(va - vb) < (a.l + b.l) / 2 + air; };
const dedans = (x, z, d, air = 0.1) => { const [u, v] = uv(x, z), [a, b] = uv(d.x, d.z); return Math.abs(u - a) < d.p / 2 + air && Math.abs(v - b) < d.l / 2 + air; };
/* le trait de a à b passe-t-il sur la dalle d ? (bords compris, à « air » près) */
function coupe(a, b, d, air = 0.12) {
  const [u0, v0] = uv(a.x, a.z), [u1, v1] = uv(b.x, b.z), [u, v] = uv(d.x, d.z); let debut = 0, fin = 1;
  for (const [p0, p1, c, t] of [[u0, u1, u, d.p], [v0, v1, v, d.l]]) {
    const pas = p1 - p0, bas = c - t / 2 - air - p0, haut = c + t / 2 + air - p0;
    if (Math.abs(pas) < 1e-9) { if (bas > 0 || haut < 0) return false; continue; }
    debut = Math.max(debut, Math.min(bas / pas, haut / pas)); fin = Math.min(fin, Math.max(bas / pas, haut / pas));
  }
  return debut < fin;
}
/* le nom est écrit sous la pointe basse de la dalle : ces points ne doivent tomber sur aucune autre */
const nomDe = (d) => { const bas = d.z + demi(d); return [-1, -0.5, 0, 0.5, 1].flatMap((i) => [0.15, ETIQUETTE.h].map((h) => [d.x + i * ETIQUETTE.l, bas + h])); };
const nomGene = (a, b) => nomDe(a).some(([x, z]) => dedans(x, z, b)) || nomDe(b).some(([x, z]) => dedans(x, z, a)) || (Math.abs(a.x - b.x) < 2 * ETIQUETTE.l && Math.abs(a.z + demi(a) - b.z - demi(b)) < ETIQUETTE.h);

function format(n, echelle) {
  const pas = (n > 9 ? 0.68 : 0.78) * echelle, colonnes = n > 9 ? 6 : n > 4 ? 3 : Math.max(1, n), rangs = Math.ceil(Math.max(1, n) / colonnes), bord = 0.42 * Math.max(echelle, 0.7);
  return { pas, colonnes, rangs, l: colonnes * pas + bord, p: rangs * pas + bord };
}
const RESEAU = Object.entries(PARENT).map(([enfant, parent]) => [MACHINES[enfant], MACHINES[parent]]), FIXES = Object.values(MACHINES);

/* essaie de poser toutes les dalles, la plus grande d'abord ; null si l'une d'elles n'a aucune place libre */
function essayer(pieces, echelle) {
  const posees = [];
  for (const piece of pieces) {
    const n = Math.min(piece.appareils.length, PLACES_MAX), f = format(n, echelle), vias = (piece.via.length ? piece.via : ["routeur"]).map((v) => MACHINES[v] || MACHINES.routeur), h = ((f.l + f.p) * R) / 2;
    let choix = null, mieux = Infinity;
    for (let z = CADRE.haut + h; z <= CADRE.bas - h + 1e-9; z += 0.35) for (let x = -CADRE.x + h; x <= CADRE.x - h + 1e-9; x += 0.35) {
      const d = { x, z, l: f.l, p: f.p };
      if (FIXES.some((m) => touche(d, m, AIR * 2) || nomGene(d, m)) || posees.some((q) => touche(d, q, AIR) || nomGene(d, q)) || RESEAU.some(([a, b]) => coupe(a, b, d))) continue;
      let cout = 0;
      for (const v of vias) {   // près de ce qui la relie au réseau, sans trait qui passe sur une autre pièce
        cout += Math.hypot(x - v.x, (z - v.z) * 0.8) / vias.length;
        cout += 7 * [...posees, ...FIXES.filter((m) => m !== v)].filter((q) => coupe(d, v, q)).length;
      }
      for (const q of posees) { cout += 7 * q.vias.filter((v) => coupe(q, v, d)).length + 2.2 / (0.4 + Math.hypot(x - q.x, z - q.z) - h - demi(q) * 0.7 > 0.3 ? 0.4 + Math.hypot(x - q.x, z - q.z) - h - demi(q) * 0.7 : 0.3); }   // et un peu d'air autour
      if (cout < mieux) { mieux = cout; choix = d; }
    }
    if (!choix) return null;
    posees.push({ ...choix, ...f, vias, piece });
  }
  return posees;
}
/* pieces : [{ nom, appareils: [cle], via: [machine] }] (reseau.js) -> [{ nom, x, z, l, p, pas, via, appareils, places: [{ cle, x, z }], reste }]
   Le plan ne dépend que des pièces et de leurs appareils, jamais de ce qui est allumé : rien ne se déplace pendant qu'on regarde. */
export function implanter(pieces) {
  const ordre = [...pieces].sort((a, b) => b.appareils.length - a.appareils.length || (a.nom < b.nom ? -1 : a.nom > b.nom ? 1 : 0));
  let posees = null; for (const echelle of SERRER) { posees = essayer(ordre, echelle); if (posees) break; }
  return (posees || []).map(({ x, z, l, p, pas, colonnes, rangs, piece }) => {
    const appareils = [...piece.appareils].sort(), vus = appareils.slice(0, PLACES_MAX);
    const places = vus.map((cle, i) => {   // rangées centrées, dans le sens de la dalle
      const rang = Math.floor(i / colonnes), combien = Math.min(colonnes, vus.length - rang * colonnes), a = ((i % colonnes) - (combien - 1) / 2) * pas, b = (rang - (rangs - 1) / 2) * pas;
      return { cle, x: x + (a - b) * R, z: z + (a + b) * R };
    });
    return { nom: piece.nom, x, z, l, p, pas, via: piece.via, appareils, places, reste: appareils.length - vus.length };
  });
}

/* ---------- les échanges ---------- */
/* de a à b en suivant les câbles : on remonte des deux côtés jusqu'au premier point commun. par(n) : ce qui relie n au reste, ou null */
export function chemin(a, b, par) {
  const monter = (n) => { const l = [n]; while ((n = par(n)) && !l.includes(n)) l.push(n); return l; }, A = monter(a), B = monter(b), commun = A.find((x) => B.includes(x));
  return commun === undefined ? [] : [...A.slice(0, A.indexOf(commun) + 1), ...B.slice(0, B.indexOf(commun)).reverse()];
}
/* ceux qu'on dessine : les plus gros. Un ruban déjà à l'écran garde sa place un peu plus longtemps, sinon il clignoterait à la limite. */
const RUBANS = 28, SURSIS = 10;
export function choisir(echanges, dessines) {
  const vrais = echanges.filter((e) => e.usage !== "na");
  return [...vrais.filter((e, i) => i < RUBANS || (i < RUBANS + SURSIS && dessines.has(e.cle))), ...echanges.filter((e) => e.usage === "na")];
}
/* rubans qui partagent un câble : chacun sa voie, rangées par ordre alphabétique pour ne pas s'échanger à chaque relevé.
   l : [{ cle, chemin }] -> Map cle -> décalage sur chaque tronçon, en largeurs de voie, compté dans le sens « premier nom -> second nom » */
export const troncon = (a, b) => (a < b ? [a, b] : [b, a]);
export function voies(l) {
  const sur = new Map(), cle = (c, i) => troncon(c[i - 1], c[i]).join("|");
  for (const e of [...l].sort((a, b) => (a.cle < b.cle ? -1 : 1))) for (let i = 1; i < e.chemin.length; i++) sur.set(cle(e.chemin, i), [...(sur.get(cle(e.chemin, i)) || []), e.cle]);
  return new Map(l.map((e) => [e.cle, e.chemin.slice(1).map((_, i) => { const v = sur.get(cle(e.chemin, i + 1)); return v.indexOf(e.cle) - (v.length - 1) / 2; })]));
}

/* ce qui reste allumé quand on montre quelque chose, du plus précis au plus large : un échange, une machine ou un appareil, une pièce, un usage.
   rubans : [{ cle, a, b, usage, chemin }] ; pieceDe(n) : nom de la pièce d'un appareil, ou null ; quoi : { echange, noeud, piece, appareils, via, usage }
   -> null si rien n'est choisi, sinon { vifs: clés des rubans, lies: machines, appareils et « piece:nom » } */
export const idPiece = (nom) => `piece:${nom}`;
export function eclairage(rubans, pieceDe, { echange = null, noeud = null, piece = null, appareils = [], via = [], usage = null }) {
  const bout = (r, n) => r.a === n || r.b === n;
  const garde = echange ? (r) => r.cle === echange : noeud ? (r) => (r.usage === "na" ? bout(r, noeud) : r.chemin.includes(noeud)) : piece !== null ? (r) => appareils.some((n) => bout(r, n)) : usage ? (r) => r.usage === usage : null;
  if (!garde) return null;
  const vifs = rubans.filter(garde), lies = new Set(vifs.flatMap((r) => r.chemin));
  if (!echange && noeud) lies.add(noeud); else if (!echange && piece !== null) for (const n of [...appareils, ...via]) lies.add(n);
  for (const n of [...lies]) { const p = pieceDe(n); if (p !== null) lies.add(idPiece(p)); }
  return { vifs: new Set(vifs.map((r) => r.cle)), lies };
}
