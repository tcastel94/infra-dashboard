/* InfraDash, nouvelle interface : la boîte à outils de la scène 3D. Matières, textures dessinées à la volée, objets, appareils.
   Tout est fabriqué ici ou dans materiel.js : aucun modèle ni image à télécharger.

   Pour lire ces fichiers quand on ne fait pas de 3D : un « mesh » est une forme + une matière posées quelque part ; un « groupe » est
   un dossier d'objets qu'on déplace d'un bloc ; une « texture » est une image collée sur une face, ici dessinée par du code. */
import * as T from "../../vendor/three-0.188.0.min.js";

export { T };
export const PI = Math.PI;
export const V = (x, y, z) => new T.Vector3(x, y, z);
export const teinte = (hex) => new T.Color(hex);
export const BLEU = teinte("#0096ff"), ROUGE = teinte("#ff2e36"), VERT = teinte("#3ddc97");

/* écrit dans une toile avec la police de l'interface */
export const police = (g, taille, graisse = 500) => { g.font = `${graisse} ${taille}px Geist, "Segoe UI", system-ui, sans-serif`; };

/* libère la mémoire de la carte graphique : le navigateur ne le fait pas seul, contrairement au reste (comme un volume Docker orphelin) */
export function jeter(objet) {
  objet.traverse((o) => {
    if (o.geometry) o.geometry.dispose();
    for (const m of [].concat(o.material || []).filter((x) => !x.commune)) { for (const v of Object.values(m)) if (v && v.isTexture && !v.commune) v.dispose(); m.dispose(); }
  });
  objet.removeFromParent();
}

export function outils(scene) {
  const appareils = {}, zones = [], accents = [], animations = [];

  /* texture dessinée ; .redessiner(f) la refait. lineaire : elle porte du relief ou de la rugosité, pas une couleur */
  const toile = (largeur, hauteur, dessin, { lineaire = false, repete = null, commune = false } = {}) => {
    const c = document.createElement("canvas"); c.width = largeur; c.height = hauteur;
    const g = c.getContext("2d"), t = new T.CanvasTexture(c);
    t.colorSpace = lineaire ? T.NoColorSpace : T.SRGBColorSpace; t.anisotropy = 8; t.commune = commune;
    if (repete) { t.wrapS = t.wrapT = T.RepeatWrapping; t.repeat.set(...repete); }
    t.redessiner = (f) => { g.reset(); f(g, largeur, hauteur); t.needsUpdate = true; };
    if (dessin) dessin(g, largeur, hauteur);
    return t;
  };

  const matiere = (couleur, rugosite = 0.5, metal = 0, options = {}) => new T.MeshStandardMaterial({ color: couleur, roughness: rugosite, metalness: metal, ...options });
  /* matière qui émet sa propre lumière ; force > 1 : elle déborde en halo */
  const lumineux = (couleur, force = 2, options = {}) => new T.MeshBasicMaterial({ color: teinte(couleur).multiplyScalar(force), ...options });
  /* matière lumineuse de la couleur d'ambiance : bleue, ou rouge en cas de panne ; éteinte avec son appareil */
  const accent = (force = 2, appareil = null, options = {}) => { const m = lumineux("#ffffff", 1, options); accents.push({ m, force, appareil }); return m; };

  const bloc = (l, h, p, rayon = 0.04, finesse = 3) => new T.RoundedBoxGeometry(l, h, p, finesse, Math.min(rayon, l / 2.01, h / 2.01, p / 2.01));
  const boite = (l, h, p) => new T.BoxGeometry(l, h, p);
  const objet = (forme, m, x = 0, y = 0, z = 0, parent = scene, ombre = true) => {
    const o = new T.Mesh(forme, m); o.position.set(x, y, z); if (ombre) o.castShadow = o.receiveShadow = true; parent.add(o); return o;
  };
  const plan = (l, h, m, x, y, z, parent = scene) => objet(new T.PlaneGeometry(l, h), m, x, y, z, parent, false);

  /* un appareil : un groupe nommé, qui avance au survol. feu : 0 éteint, 1 allumé ; il rejoint « allume » en douceur */
  const appareil = (nom, x, y, z) => {
    const g = new T.Group(); g.position.set(x, y, z); g.z0 = z; g.avance = 0; g.feu = 0; g.allume = 0;
    scene.add(g); appareils[nom] = g; return g;
  };
  /* volume invisible qui reçoit la souris, plus large que l'objet ; cible : [genre, id] d'une fiche (vues.js) */
  const zone = (g, forme, x, y, z, cible) => {
    const o = new T.Mesh(forme, new T.MeshBasicMaterial()); o.visible = false; o.position.set(x, y, z); o.cible = cible;
    g.add(o); zones.push(o); return o;
  };

  /* ---------- matières communes ---------- */
  const grain = toile(256, 256, (g, l, h) => {
    const d = g.createImageData(l, h);
    for (let i = 0; i < d.data.length; i += 4) { d.data[i] = d.data[i + 1] = d.data[i + 2] = 118 + Math.random() * 22; d.data[i + 3] = 255; }
    g.putImageData(d, 0, 0);
  }, { lineaire: true, repete: [3, 3], commune: true });
  const brosse = toile(512, 256, (g, l, h) => {   // rayures fines du métal brossé
    g.fillStyle = "#808080"; g.fillRect(0, 0, l, h);
    for (let i = 0; i < 1500; i++) { g.fillStyle = Math.random() > 0.5 ? "rgba(255,255,255,.06)" : "rgba(0,0,0,.06)"; g.fillRect(Math.random() * l - 100, Math.random() * h, 80 + Math.random() * 400, 1); }
  }, { lineaire: true, repete: [1, 1], commune: true });
  const verre = (o) => new T.MeshPhysicalMaterial({ metalness: 0, transparent: true, side: T.DoubleSide, depthWrite: false, ...o });
  const M = {
    noir: matiere("#15181d", 0.42, 0.55, { bumpMap: grain, bumpScale: 0.15 }), profond: matiere("#0a0c0f", 0.6, 0.3),
    graphite: matiere("#2a2f37", 0.34, 0.85, { roughnessMap: brosse }), alu: matiere("#b4bcc7", 0.36, 0.7, { roughnessMap: brosse }), blanc: matiere("#c4cad3", 0.4, 0.05),
    verre: verre({ color: "#9cc4ff", roughness: 0.3, opacity: 0.05, envMapIntensity: 2.2 }), fume: verre({ color: "#0d141f", roughness: 0.08, opacity: 0.42, envMapIntensity: 1.6 }),
  };
  for (const m of Object.values(M)) m.commune = true;   // partagées : jeter() ne les détruit pas
  return { scene, appareils, zones, accents, animations, toile, matiere, lumineux, accent, bloc, boite, objet, plan, appareil, zone, brosse, M };
}
