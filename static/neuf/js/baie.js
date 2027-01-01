/* InfraDash, nouvelle interface : le lien entre la page et la scène 3D. Souris, doigts, étiquettes posées sur la scène, cadence des images.
   La 3D est un confort, jamais une condition : sans WebGL, ou si la carte graphique lâche en route, une image fixe prend sa place
   et le reste de la page continue. Même logique qu'un service secondaire : s'il tombe, le principal reste debout.

   Réglages par l'adresse :  ?mesure=1  affiche le compteur de fluidité ;  ?niveau=1 à 3  impose la finesse (sinon 3, 2 sur téléphone). */
import { etiquette } from "./vues.js";
import { esc, borne } from "./outils.js";
import { monter as monterFlux } from "./flux.js";
import { monter as monterMonde } from "./monde.js";

const $ = (s) => document.querySelector(s), corps = document.body, options = new URLSearchParams(location.search);
const REPOS_MS = 20000;   // sans geste depuis 20 s : 30 images par seconde suffisent, le ventilateur du PC dit merci

/* monter({ modele, calme, petit, ouvrirFiche, fermerFiche, quitterPiece }) -> { majour, viser, survol, cable, cadrer, decor }, ou null si la 3D n'est pas possible.
   Asynchrone : la page s'affiche d'abord, la scène (700 Ko) arrive ensuite. */
export async function monter({ modele, calme, petit, ouvrirFiche, fermerFiche, quitterPiece }) {
  const toile = $(".scene canvas"), scene = $(".scene"), nom = $(".nom"), note = $(".note3");
  const enImageFixe = (raison) => { corps.classList.add("sans3d", "pret"); console.info(`InfraDash : baie en image fixe (${raison}).`); return null; };
  let B = null, m = modele, creer, appareilDe;
  const impose = Number(options.get("niveau")), fixe = impose >= 1 && impose <= 3;
  try {
    ({ creer, appareilDe } = await import("./scene.js"));
    await Promise.race([document.fonts.load("600 40px Geist"), new Promise((ok) => setTimeout(ok, 3000))]);   // les écrans de la baie sont écrits avec la police de la page
    B = creer(toile, m, { niveau: fixe ? impose : petit() ? 2 : 3, fixe });
  } catch (e) { return enImageFixe(e.message); }

  /* ---------- cadrage : la zone libre entre le menu et le panneau ---------- */
  const cadrer = () => {
    const l = scene.clientWidth, h = scene.clientHeight; if (!B || !l) return;
    if (B.decor === "plateau") {   // le plateau occupe tout l'écran, moins le menu et la fiche ouverte
      const a = petit() ? 8 : (corps.dataset.pli ? 76 : 250) + 32, fin = !petit() && reglages && reglages.fiche ? $("#fiche").offsetWidth + 16 : 0;
      B.taille(l, h, petit() ? { x: a, y: 66, w: l - 2 * a, h: Math.min(h * 0.56, 520) - 60 } : { x: a, y: 14, w: Math.max(200, l - a - 16 - fin), h: h - 28 });
    } else if (petit()) B.taille(l, h, { x: 12, y: 66, w: l - 24, h: Math.min(h * 0.56, 520) - 60 });
    else { const a = (corps.dataset.pli ? 76 : 250) + 32, b = $("main").getBoundingClientRect().left; B.taille(l, h, { x: a, y: 14, w: Math.max(200, b - a - 14), h: h - 28 }); }
    redessiner = true;
  };
  let redessiner = true, vuA = performance.now(), avant = 0, vivant = true, demande = 0;
  /* ---------- les autres décors : même toile, autre scène, et leurs étiquettes ---------- */
  const couche = $(".etiquettes"), ETIQUETTES = { plateau: monterFlux({ couche }), globe: monterMonde({ couche }) };
  let voulu = null, reglages = null, bascule = 0;   // voulu : "plateau", "globe" ou null (la baie) ; reglages : ce que la page a choisi pour ce décor
  const basculer = () => {
    if (!B) return; if (voulu === B.decor) return; B.survol(null); for (const e of Object.values(ETIQUETTES)) e.sortir(); couche.innerHTML = "";
    const P = B.changer(voulu); cadrer(); if (P) { const e = ETIQUETTES[voulu]; e.regler(reglages, true); e.majour(m); e.entrer(P, true); if (calme) { P.sauter(); if (P.arrivee) P.arrivee.then(() => { redessiner = true; }); } } else viser(...vue);
    if (calme) B.sauter(); redessiner = true;
  };
  /* nom : le décor demandé par la page, ou null pour la baie */
  const decor = (nom, r = null) => {
    const avantFiche = reglages && reglages.fiche; voulu = nom; reglages = r; if (!B) return; B.figer(!!(r && r.fige)); redessiner = true;
    if (nom !== B.decor) {   // fondu : l'image s'efface, on change de scène, elle revient
      clearTimeout(bascule); if (calme) { basculer(); return; } corps.classList.add("fondu"); bascule = setTimeout(() => { basculer(); requestAnimationFrame(() => requestAnimationFrame(() => corps.classList.remove("fondu"))); }, 200); return;
    }
    corps.classList.remove("fondu"); clearTimeout(bascule); if (!nom) return; if (nom === "plateau" && JSON.stringify(avantFiche) !== JSON.stringify(r.fiche)) cadrer(); ETIQUETTES[nom].regler(r, calme);
  };
  let vue = ["aujourdhui", null];
  const viser = (page, fiche) => { vue = [page, fiche]; if (!B || B.decor) return; B.viser(fiche ? appareilDe(...fiche) : page, calme); redessiner = true; };

  /* ---------- souris et doigts : survoler, cliquer, glisser pour tourner autour ---------- */
  let geste = null, dessus = null;
  const montrer = (z, x, y) => {
    if (z !== dessus) { dessus = z; B.survol(z); redessiner = true; } toile.style.cursor = z ? "pointer" : "grab"; nom.classList.toggle("on", !!z); if (!z) return;
    const [titre, valeur] = etiquette(m, ...z.cible); nom.innerHTML = `<b>${esc(titre)}</b><small>${esc(valeur)}</small>`;
    nom.style.transform = `translate(${Math.min(x + 18, innerWidth - nom.offsetWidth - 8)}px,${y + 18}px)`;
  };
  const lieu = (e) => { const r = toile.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; };
  const bouger = (e) => {
    vuA = performance.now(); if (!B) return; if (!calme || geste) redessiner = true; if (!calme) B.souris((e.clientX / innerWidth) * 2 - 1, 1 - (e.clientY / innerHeight) * 2);
    if (geste) {
      const dx = e.clientX - geste.x, dy = e.clientY - geste.y; if (Math.abs(dx) + Math.abs(dy) > 5) geste.glisse = true;
      if (geste.glisse && B.decor) { B.ailleurs.glisser(dx - geste.fait[0], dy - geste.fait[1]); geste.fait = [dx, dy]; toile.style.cursor = "grabbing"; redessiner = true; return; }
      if (geste.glisse) { B.tourner(geste.a - dx * 0.22, geste.b + dy * 0.12); montrer(null); toile.style.cursor = "grabbing"; redessiner = true; } return;
    }
    if (B.decor) return; if (e.target === toile && e.pointerType === "mouse") montrer(B.sous(...lieu(e)), ...lieu(e)); else if (dessus) montrer(null);
  };
  const appuyer = (e) => { if (!B) return; const [a, b] = B.rotation; geste = { x: e.clientX, y: e.clientY, a, b, glisse: false, fait: [0, 0] }; if (e.pointerType === "mouse") toile.setPointerCapture(e.pointerId); };
  const lacher = (e) => {
    if (!geste || !B) return; const { glisse } = geste; geste = null; toile.style.cursor = "grab"; if (glisse) return;
    if (B.decor) { if (reglages && reglages.fiche) fermerFiche(); else quitterPiece(); return; }
    const z = B.sous(...lieu(e)); montrer(null); if (z) ouvrirFiche(...z.cible); else fermerFiche();
  };
  addEventListener("pointermove", bouger, { passive: true }); toile.addEventListener("pointerdown", appuyer); toile.addEventListener("pointerup", lacher); toile.addEventListener("pointercancel", () => { geste = null; });
  toile.addEventListener("dblclick", () => { if (B && !B.decor) { B.tourner(0, 0); redessiner = true; } });
  for (const t of ["keydown", "scroll", "pointerdown"]) addEventListener(t, () => { vuA = performance.now(); }, { passive: true });
  /* téléphone : la baie s'efface quand le contenu défile par-dessus */
  addEventListener("scroll", () => { if (petit()) corps.style.setProperty("--defile", borne(scrollY / 260, 0, 1).toFixed(3)); }, { passive: true });

  /* ---------- compteur de fluidité (?mesure=1) : rien n'est envoyé au serveur ---------- */
  const mesures = []; let compteur = null;
  if (options.get("mesure") === "1") { compteur = document.createElement("output"); compteur.className = "fluidite"; corps.append(compteur); setInterval(ecrireMesure, 500); }
  function ecrireMesure() {
    const t = performance.now(); while (mesures.length && mesures[0] < t - 5000) mesures.shift();
    if (!B) { compteur.textContent = "Image fixe, pas de 3D"; return; }
    const duree = mesures.length > 1 ? (mesures[mesures.length - 1] - mesures[0]) / 1000 : 0;
    compteur.textContent = `${duree ? Math.round((mesures.length - 1) / duree) : 0} images/s · finesse ${B.niveau} sur 3 · ${toile.width} × ${toile.height}${t - vuA > REPOS_MS ? " · au repos" : ""}`;
  }

  /* ---------- cadence : le navigateur appelle image() à chaque rafraîchissement de l'écran ---------- */
  const image = (t) => {
    if (!vivant) return; demande = requestAnimationFrame(image);
    const dt = (t - avant) / 1000, repos = t - vuA > REPOS_MS;
    if (document.hidden || (repos && dt < 0.031) || (calme && !redessiner)) return;
    // téléphone : baie entièrement passée derrière le contenu, inutile de la dessiner
    avant = t; redessiner = false; if (compteur) mesures.push(t);
    if (calme) { B.sauter(); if (B.decor) B.ailleurs.sauter(); B.image(0, true); } else B.image(Math.min(dt, 0.12), repos);
    if (B.decor) { ETIQUETTES[B.decor].image(); return; }
    const s = B.sphere(); note.style.transform = `translate(${s.x.toFixed(1)}px,${s.y.toFixed(1)}px) translate(-50%,-50%)`; note.style.fontSize = `${(s.r * 0.62).toFixed(1)}px`;
  };

  /* carte graphique indisponible en cours de route (veille, pilote, mémoire) : on passe à l'image fixe, sans recharger la page */
  toile.addEventListener("webglcontextlost", (e) => {
    e.preventDefault(); if (!vivant) return; vivant = false; cancelAnimationFrame(demande); montrerRien(); const b = B; B = null; try { b.detruire(); } catch { /* déjà perdue */ } enImageFixe("carte graphique perdue");
  });
  const montrerRien = () => { for (const e of Object.values(ETIQUETTES)) e.sortir(); nom.classList.remove("on"); dessus = null; geste = null; };

  cadrer(); new ResizeObserver(cadrer).observe(scene);
  if (calme) { B.ouvrirPorte(); B.sauter(); } else { B.arriver(); setTimeout(() => B && B.ouvrirPorte(), 350); }
  demande = requestAnimationFrame((t) => { avant = t; image(t); corps.classList.add("pret"); });
  if (options.has("mesure") || options.has("niveau")) window.baieInfraDash = { get scene() { return B; } };   // pour tools/visu-neuf.js et la console
  return {
    majour(modele2) { m = modele2; if (B) { B.majour(m); if (B.decor) ETIQUETTES[B.decor].majour(m); redessiner = true; } },
    viser, cadrer, decor,
    survol(cible) { if (B) { B.survol(cible); redessiner = true; } },
    cable(n) { if (B) { B.cable(n); redessiner = true; } },
  };
}
