/* InfraDash, nouvelle interface : la scène 3D. Ce fichier assemble le matériel, l'éclaire, place la caméra et dessine chaque image.
   Il ne connaît ni la page ni le réseau : baie.js lui donne une toile et le modèle.

   creer(toile, modele, { niveau, fixe }) rend l'objet décrit tout en bas ; lève une erreur si le navigateur n'a pas de WebGL
   (la 3D du navigateur, qui passe par la carte graphique). fixe : niveau de finesse imposé, pas de baisse automatique. */
import { T, V, PI, teinte, outils, BLEU, ROUGE } from "./outils3d.js";
import * as materiel from "./materiel.js";
import { sphere, cables, sol as creerSol, poussiere } from "./effets.js";
import { niveauSuivant, REGLAGES } from "./qualite.js";
import { creerPlateau } from "./plateau.js";
import { creerGlobe } from "./globe.js";
import { borne } from "./outils.js";

/* Une prise de vue par page et par appareil : point visé (x, y, z), largeur et hauteur à montrer, puis angles en degrés (de côté, de haut).
   « _tel » : variante pour un écran étroit, tenu debout. */
const VUES = {
  aujourdhui: [-0.35, 6.62, -1.6, 8.4, 14.3, -17, 3], aujourdhui_tel: [-0.2, 8.55, -1.2, 7, 10, -15, 5], machines: [-0.1, 5, -0.3, 5.7, 6.4, 15, 6], reseau: [0, 8.35, 0, 5.5, 4.4, 15, 9],
  historique: [-0.35, 11.35, -1.7, 7, 6.2, -9, 7], historique_tel: [-0.35, 11.4, -1.7, 9.4, 6, -9, 7], sphere: [-0.35, 11.35, -1.7, 7, 6.2, -9, 7],
  nas: [-0.1, 4.75, 0, 5, 5.2, 17, 6], homelab: [1.05, 6.95, 0, 2.7, 2.2, -20, 12], clawhost: [0, 1.15, -0.5, 4.2, 3, -20, 7], onduleur: [-4.1, 1.35, -0.3, 3.2, 3.4, 22, 7],
  switch: [0, 8.45, 0.1, 4.3, 2.6, 13, 9], brassage: [0, 8.85, 0.1, 4.6, 2.4, 10, 10], reserve: [0, 7.98, 0.1, 4.6, 2.2, -10, 8], routeur: [-0.35, 10.5, -1.7, 5, 4.6, -24, 16], ha: [-1.2, 6.9, -0.2, 2.5, 1.9, 18, 13], tempo: [1.95, 10, -0.9, 2.7, 2.3, 16, 10],
};
/* fiche ouverte ou ligne survolée -> appareil de la scène */
const GENRES = { switch: "switch", routeur: "routeur", onduleur: "onduleur", tempo: "tempo", note: "sphere", disque: "nas" };
export const appareilDe = (genre, id) => (genre === "machine" || genre === "decor" ? id : genre === "port" ? (id === "ha" ? "ha" : "switch") : GENRES[genre]);

const approche = (vitesse, dt) => 1 - Math.exp(-vitesse * dt);   // part du chemin parcourue en dt secondes, identique à 30 ou 120 images par seconde

export function creer(toile, modele, { niveau = 3, fixe = false } = {}) {
  const rendu = new T.WebGLRenderer({ canvas: toile, antialias: false, powerPreference: "high-performance" });
  rendu.shadowMap.enabled = true; rendu.shadowMap.type = T.PCFShadowMap; rendu.toneMapping = T.NeutralToneMapping;
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(26, 1, 0.5, 160); scene.background = teinte("#04060b"); scene.fog = new T.Fog("#04060b", 26, 58);
  const U = { t: { value: 0 }, m: { value: 0 }, w: { value: 0 }, g: { value: 1 }, p: { value: new T.Vector2() } }, ambiance = BLEU.clone(), o = outils(scene);

  eclairer(rendu, scene);
  const cle = lumieres(scene), { orbe, murs } = lueurs(scene), sol = creerSol(scene, ambiance);
  materiel.decor(o); const porte = materiel.baie(o); materiel.brassage(o); materiel.reserve(o); materiel.etagere(o); materiel.routeur(o);
  const tour = materiel.nas(o), boule = sphere(o, U, ambiance), fils = cables(o), poudre = poussiere(scene, U, ambiance);
  const pieces = [materiel.commutateur(o), materiel.homeAssistant(o), materiel.homelab(o), tour, materiel.clawhost(o), materiel.onduleur(o), materiel.tempo(o), boule];

  /* ---------- état de la scène ---------- */
  const etat = { panne: 0, surveiller: 0, eteinte: 1, vue: "aujourdhui", survol: null, tiroir: null, cable: 0, porte: 0, volet: 0 };
  let largeur = 1, hauteur = 1, cadre = { x: 0, y: 0, w: 1, h: 1 }, porteA = 0, porteV = 0, voletA = 0, ombres = 3, tEcrans = -1;   // tEcrans : dernier dessin de l'écran du NAS, -1 pour le refaire tout de suite
  const majour = (m) => { tEcrans = -1; const est = (mot) => (m.etat.mot === mot ? 1 : 0); etat.panne = est("panne"); etat.surveiller = est("attention"); etat.eteinte = est("inconnu"); for (const p of pieces) p.majour(m); if (fils.majour(m)) ombres = 3; };

  /* ---------- caméra : elle rejoint en douceur la prise de vue demandée ---------- */
  const but = {}, pos = {}, tour_ = { x: 0, y: 0, vx: 0, vy: 0 }; let sourisX = 0, sourisY = 0;
  const viser = (vue, vite = false) => {
    const v = (largeur < 760 && VUES[`${vue}_tel`]) || VUES[vue] || VUES.aujourdhui, f = hauteur / 2 / Math.tan((camera.fov * PI) / 360);
    etat.vue = vue; etat.volet = vue === "machines" || vue === "nas" ? 1 : 0; tour_.vx = tour_.vy = 0;
    // distance : assez loin pour que l'objet tienne dans la zone libre de l'écran, entre le menu et le panneau
    Object.assign(but, { x: v[0], y: v[1], z: v[2], d: Math.max((f * v[4]) / cadre.h, (f * v[3]) / cadre.w), a: v[5], e: v[6], cx: cadre.x + cadre.w / 2, cy: cadre.y + cadre.h / 2 });
    if (vite || pos.d === undefined) sauter();
  };
  const sauter = () => { Object.assign(pos, but); voletA = etat.volet; porteA = etat.porte; porteV = 0; U.m.value = etat.panne; U.w.value = etat.surveiller; U.g.value = etat.eteinte; for (const g of Object.values(o.appareils)) g.feu = g.allume; ombres = 3; };
  const placer = (dt) => {
    const k = approche(2.6, dt), s = approche(3, dt), r = approche(7, dt); for (const c in but) pos[c] += (but[c] - pos[c]) * k;
    tour_.x += (tour_.vx - tour_.x) * r; tour_.y += (tour_.vy - tour_.y) * r; sourisX += (U.p.value.x - sourisX) * s; sourisY += (U.p.value.y - sourisY) * s;
    const a = ((pos.a + sourisX * 5 + tour_.x) * PI) / 180, e = (Math.max(0.4, pos.e - sourisY * 3 + tour_.y) * PI) / 180;
    camera.position.set(pos.x + Math.sin(a) * Math.cos(e) * pos.d, pos.y + Math.sin(e) * pos.d, pos.z + Math.cos(a) * Math.cos(e) * pos.d); camera.lookAt(pos.x, pos.y, pos.z);
    camera.setViewOffset(largeur, hauteur, largeur / 2 - pos.cx, hauteur / 2 - pos.cy, largeur, hauteur); camera.updateMatrixWorld();
    scene.fog.near = pos.d + 2; scene.fog.far = pos.d + 34; sol.material.uniforms.distanceVue.value = pos.d;
  };

  /* ---------- image finale : la scène, un halo autour de ce qui brille, puis la mise en couleur ---------- */
  let chaine = null, passe = null, moyenneMs = 0, images = 0;
  /* une seule carte graphique, trois scènes : la baie, et deux décors fabriqués à leur première ouverture, le plateau des flux et le globe.
     ailleurs : le décor affiché, ou null quand c'est la baie */
  const FABRIQUES = { plateau: creerPlateau, globe: creerGlobe }, decors = {}; let ailleurs = null, decor = null, fige = false;
  const brancher = () => { passe.scene = ailleurs ? ailleurs.scene : scene; passe.camera = ailleurs ? ailleurs.camera : camera; };
  const monter = () => {
    const r = REGLAGES[niveau], finesse = Math.min(devicePixelRatio || 1, r.finesse); if (chaine) chaine.dispose();
    rendu.setPixelRatio(finesse); chaine = new T.EffectComposer(rendu, new T.WebGLRenderTarget(4, 4, { type: T.HalfFloatType, samples: r.lissage })); chaine.setPixelRatio(finesse);
    passe = new T.RenderPass(scene, camera); brancher(); chaine.addPass(passe); chaine.addPass(new T.UnrealBloomPass(new T.Vector2(256, 256), 0.3, 0.5, 1.12)); chaine.addPass(new T.OutputPass());
    sol.getRenderTarget().setSize(r.reflet, r.reflet); rendu.setSize(largeur, hauteur, false); chaine.setSize(largeur, hauteur); poudre.material.uniforms.h.value = hauteur * finesse; ombres = 3;
  };
  const taille = (w, h, zoneLibre) => {
    largeur = w; hauteur = h; cadre = zoneLibre; camera.aspect = w / h; camera.updateProjectionMatrix();
    if (chaine) { rendu.setSize(w, h, false); chaine.setSize(w, h); poudre.material.uniforms.h.value = h * rendu.getPixelRatio(); } else monter();
    if (ailleurs) { ailleurs.taille(w, h, zoneLibre); return; }
    const { vx, vy } = tour_; viser(etat.vue); tour_.vx = vx; tour_.vy = vy;
  };
  const juger = (dt) => {
    if (fixe || dt <= 0) return;
    moyenneMs = moyenneMs ? moyenneMs * 0.95 + dt * 50 : dt * 1000; images++;
    const suivant = niveauSuivant({ niveau, moyenneMs, images }); if (suivant !== niveau) { niveau = suivant; images = 0; moyenneMs = 0; monter(); }
  };

  const image = (dt, repos = false) => {
    const anime = ailleurs && fige ? 0 : dt, t = (U.t.value = (U.t.value + anime) % 3600), lent = approche(3.5, dt), vif = approche(9, dt);   // remis à zéro toutes les heures : au-delà, les calculs de la carte graphique perdent en précision
    U.m.value += (etat.panne - U.m.value) * lent; U.w.value += (etat.surveiller - U.w.value) * lent; U.g.value += (etat.eteinte - U.g.value) * lent;
    ambiance.copy(BLEU).lerp(ROUGE, U.m.value).multiplyScalar(1 - 0.85 * U.g.value);   // rien de lu : bandeaux et murs presque éteints
    if (!ailleurs) placer(dt);
    for (const [nom, g] of Object.entries(o.appareils)) {
      g.feu += (g.allume - g.feu) * lent; if (nom === "sphere" || nom === "routeur") continue;
      const v = etat.survol === nom && !etat.tiroir ? 0.14 : 0; g.avance += (v - g.avance) * vif; g.position.z = g.z0 + g.avance;
    }
    for (const { m, force, appareil, emission } of o.accents) { const f = appareil ? 0.04 + 0.96 * appareil.feu : 1; if (emission) { m.emissive.copy(ambiance); m.emissiveIntensity = 0.1 * f; } else m.color.copy(ambiance).multiplyScalar(force * f); }
    for (const r of tour.ventilateurs) r.rotation.z += r.sens * anime * 5.2 * o.appareils.nas.feu;
    for (const f of o.animations) f(t);
    if (Math.abs(t - tEcrans) > 0.1) { tEcrans = t; tour.ecrire(t); }   // l'écran du NAS : dix fois par seconde suffit
    if (ailleurs) { ailleurs.image(dt, anime); chaine.render(dt); if (!repos) juger(dt); return; }   // tout ce qui suit ne se voit que dans la baie
    orbe.color.copy(ambiance); for (const l of murs) { l.color.copy(ambiance); l.intensity = 64 * (etat.panne ? 0.75 + 0.25 * Math.sin(t * 3.2) : 1); }
    const p = Math.min(dt, 0.05); porteV += ((etat.porte - porteA) * 9 - porteV * 5.4) * p; porteA += porteV * p; porte.rotation.y = porteA * 1.8;
    voletA += (etat.volet - voletA) * approche(2.8, dt); tour.volet.rotation.y = -voletA * 2.1;
    for (const x of tour.tiroirs) { x.avance += ((etat.tiroir === x ? 0.16 : 0) - x.avance) * vif; x.position.z = x.avance; }
    fils.animer(dt, etat.cable); boule.animer(t, dt, camera);
    // les ombres ne sont recalculées que si quelque chose a bougé
    if (Math.abs(porteV) > 0.002 || Math.abs(etat.volet - voletA) > 0.002 || etat.survol || ombres > 0) { cle.shadow.needsUpdate = true; ombres--; }
    chaine.render(dt); if (!repos) juger(dt);
  };

  /* ---------- souris ---------- */
  const rayon = new T.Raycaster(), point = new T.Vector2(), v3 = V(0, 0, 0);
  /* ce qui se trouve sous un point de l'écran : une zone, ou null. Les disques ne se touchent que porte du NAS ouverte. */
  const sous = (x, y) => {
    point.set((x / largeur) * 2 - 1, 1 - (y / hauteur) * 2); rayon.setFromCamera(point, camera); const ouvert = voletA > 0.5;
    const touches = rayon.intersectObjects(o.zones.filter((z) => ouvert || !z.tiroir), false).map((h) => h.object); if (!touches.length) return null;
    return (touches[0].devantLesDisques && touches.find((z) => z.tiroir)) || touches[0];
  };

  const detruire = () => { if (chaine) chaine.dispose(); for (const d of Object.values(decors)) d.detruire(); scene.traverse((x) => { if (x.geometry) x.geometry.dispose(); }); sol.dispose(); rendu.dispose(); };
  majour(modele);
  return {
    majour, viser, taille, sous, sauter, image, detruire,
    /* cible : [genre, id] d'une fiche, une zone rendue par sous(), ou null */
    survol(cible) { const [g, id] = cible ? cible.cible || cible : []; etat.survol = g ? appareilDe(g, id) : null; etat.tiroir = g === "disque" ? (cible.cible ? cible.tiroir : tour.tiroirs[id]) || null : null; ombres = 12; },
    cable(n) { etat.cable = n; },
    /* nom : "plateau", "globe", ou null pour revenir à la baie ; rend le décor */
    changer(nom) { if (nom && !decors[nom]) decors[nom] = FABRIQUES[nom]({ o, scene, U, ambiance, tour }); decor = nom; ailleurs = nom ? decors[nom] : null; if (passe) brancher(); if (!nom) ombres = 3; return ailleurs; },
    get decor() { return decor; }, get ailleurs() { return ailleurs; }, figer(oui) { fige = oui; },
    ouvrirPorte() { etat.porte = 1; },
    souris(x, y) { U.p.value.set(x, y); },
    tourner(dx, dy) { tour_.vx = borne(dx, -62, 62); tour_.vy = borne(dy, -4, 34); },
    get rotation() { return [tour_.vx, tour_.vy]; },
    /* recul de départ : la caméra arrive de plus loin et de côté */
    arriver() { Object.assign(pos, { a: but.a - 46, e: 13, d: but.d * 1.3 }); },
    /* où se trouve la sphère à l'écran, et son rayon, en points : pour y écrire la note */
    sphere() { v3.set(materiel.SPHERE.x, materiel.SPHERE.y, materiel.SPHERE.z).project(camera); return { x: ((v3.x + 1) / 2) * largeur, y: ((1 - v3.y) / 2) * hauteur, r: ((1.14 / pos.d) * hauteur) / 2 / Math.tan((camera.fov * PI) / 360) }; },
    get niveau() { return niveau; }, get cables() { return fils.nombre; },
    centre(nom) { const g = o.appareils[nom], b = new T.Box3().setFromObject(g); b.getCenter(v3); v3.project(camera); return [((v3.x + 1) / 2) * largeur, ((1 - v3.y) / 2) * hauteur]; },
  };
}

/* reflets de studio : de grands panneaux lumineux que le métal renvoie, photographiés une fois au départ */
function eclairer(rendu, scene) {
  const e = new T.Scene(), g = new T.PMREMGenerator(rendu);
  e.add(new T.Mesh(new T.SphereGeometry(30, 24, 12), new T.MeshBasicMaterial({ color: "#070b13", side: T.BackSide })));
  for (const [l, h, c, force, x, y, z] of [[14, 5, "#ffffff", 5, 0, 14, 4], [3, 16, "#dbe8ff", 7, -13, 3, 6], [2, 18, "#5aa4ff", 9, 14, 2, 2], [10, 3, "#fff1de", 2.4, 3, -3, 14], [1.2, 14, "#ffffff", 8, 7, 5, 12]]) {
    const p = new T.Mesh(new T.PlaneGeometry(l, h), new T.MeshBasicMaterial({ color: teinte(c).multiplyScalar(force), side: T.DoubleSide })); p.position.set(x, y, z); p.lookAt(0, 0, 0); e.add(p);
  }
  scene.environment = g.fromScene(e, 0.02).texture; scene.environmentIntensity = 0.62; g.dispose();
}
/* éclairage fixe : une lampe principale qui porte les ombres, un contre-jour bleuté, des lampes dans la baie et dessous */
function lumieres(scene) {
  const cle = new T.SpotLight("#fff1e0", 470, 60, 0.42, 0.7, 1.7); cle.position.set(-8.5, 17, 14); cle.target.position.set(0, 5.5, -1); cle.castShadow = true;
  Object.assign(cle.shadow, { radius: 7, bias: -0.0004, normalBias: 0.03, autoUpdate: false }); cle.shadow.mapSize.set(2048, 2048); cle.shadow.camera.near = 8; cle.shadow.camera.far = 40;
  const bord = new T.SpotLight("#7db4ff", 520, 50, 0.5, 0.8, 1.7); bord.position.set(12, 11, -2); bord.target.position.set(0, 6, -1); scene.add(cle, cle.target, bord, bord.target);
  for (const [x, y, z, force, couleur] of [[-1.76, 8.1, 1.15, 0.7, "#cfe0ff"], [1.76, 7.3, 1.15, 1.5, "#cfe0ff"], [-1.76, 4.6, 1.15, 1.5, "#cfe0ff"], [1.76, 4.1, 1.15, 1.5, "#cfe0ff"], [-0.4, 2, 0.9, 4, "#dbe8ff"]]) {
    const l = new T.PointLight(couleur, force, 5, y === 2 ? 1.4 : 1.1); l.position.set(x, y, z); scene.add(l);
  }
  return cle;
}
/* éclairage d'ambiance, de la couleur de l'état : la sphère, et deux lampes tournées vers le mur */
function lueurs(scene) {
  const orbe = new T.PointLight("#ffffff", 34, 14, 1.8); orbe.position.copy(materiel.SPHERE); scene.add(orbe);
  const murs = [[-1.7, 5.4, -1.9], [1.7, 9.2, 1.9]].map(([x, y, vise]) => { const l = new T.SpotLight("#ffffff", 64, 16, 1.32, 1, 1.4); l.position.set(x, y, -4.5); l.target.position.set(vise, y, -7); scene.add(l, l.target); return l; });
  return { orbe, murs };
}
