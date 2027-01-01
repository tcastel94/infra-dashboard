/* InfraDash, nouvelle interface : la page elle-même (menu, pages, fiches).
   Le chemin d'une donnée : connexion.js la reçoit, donnees.js la traduit, vues.js en fait du HTML, ce fichier le pose à l'écran.
   Le chemin d'un ordre : un bouton, gestes.js qui le lit, actions.js qui l'envoie. Aucun ordre ne part d'ici.
   La scène 3D est un complément chargé à part (baie.js) : si elle manque, tout le reste fonctionne. */
import { ouvrir } from "./connexion.js";
import { modele, horsLigne } from "./donnees.js";
import { ic, LOGO, nombre } from "./outils.js";
import { page, fiche, cible, dansLaBaie, tempo } from "./vues.js";
import { adresse } from "./morceaux.js";
import { ongletReseau } from "./vue-reseau.js";
import { ongletSecurite, destinations } from "./vue-securite.js";
import { monter as monterLectures } from "./lectures.js";
import { monter as monterGestes } from "./gestes.js";
import { monter as monterCourbes } from "./courbes.js";
import { monter as monterDialogue } from "./dialogue.js";

const $ = (s) => document.querySelector(s), corps = document.body;
const CALME = matchMedia("(prefers-reduced-motion: reduce)").matches;   // réglage « réduire les animations » du système
const petit = () => innerWidth <= 760;

const PAGES = [["aujourdhui", "Aujourd'hui"], ["machines", "Machines"], ["reseau", "Réseau"], ["securite", "Sécurité"], ["historique", "Historique"]];
const ONGLETS = { reseau: ongletReseau, securite: ongletSecurite };   // pages à onglets
/* recu : dernier modèle traduit ; m : celui du panneau ; scene : celui de la baie. Les trois sont le même tant que le serveur répond.
   fiche : [genre, id] affichée ; pile : celles d'où l'on vient (bouton Retour) ; retour : ce qui reprend le clavier à la fermeture.
   ui : ce qui est réglé sur les pages (recherche, filtres, durée des courbes) ; perdu au rechargement, c'est voulu. */
const S = { recu: modele({}, 0), m: modele({}, 0), scene: modele({}, 0), heure: null, coupe: false, page: null, fiche: null, pile: [], retour: null, recharger: false, ui: {} };
let gestes = null;    // les boutons qui agissent, voir gestes.js
let dialogue = null;  // l'assistant et le pilote, voir dialogue.js
let courbes = null;   // l'historique, voir courbes.js
let lectures = null;  // ce qui ne se lit que quand on le regarde, voir lectures.js
let baie = null;   // la scène 3D, quand elle est là : { majour, viser, survol, cable, cadrer, decor }, voir baie.js

/* ---------- mise à jour sans clignotement ----------
   Un message arrive toutes les 2 s. Réécrire tout le HTML ferait repartir les animations et perdre le focus du clavier.
   On compare donc l'écran au HTML voulu et on ne change que ce qui diffère, comme rsync ne copie que les différences.
   Un bloc data-garde reste tel quel tant que sa valeur ne change pas : formulaire en cours de frappe, résultat affiché, volet déplié. */
function accorder(ici, voulu) {
  if (ici.dataset && ici.dataset.garde && voulu.dataset && ici.dataset.garde === voulu.dataset.garde) return;
  if (ici.nodeType !== voulu.nodeType || ici.nodeName !== voulu.nodeName) { ici.replaceWith(voulu); return; }
  if (ici.nodeType === Node.TEXT_NODE) { if (ici.data !== voulu.data) ici.data = voulu.data; return; }
  for (const { name, value } of [...voulu.attributes || []]) if (ici.getAttribute(name) !== value) ici.setAttribute(name, value);
  for (const { name } of [...ici.attributes || []]) if (!voulu.hasAttribute(name) && !(name === "open" && ici.nodeName === "DETAILS")) ici.removeAttribute(name);
  const a = [...ici.childNodes], b = [...voulu.childNodes];
  b.forEach((n, i) => { if (a[i]) accorder(a[i], n); else ici.append(n); });
  a.slice(b.length).forEach((n) => n.remove());
}
function poser(boite, html) {
  const voulu = boite.cloneNode(false); voulu.innerHTML = html;
  accorder(boite, voulu);
}

/* les chiffres défilent de 0 à leur valeur quand une page ou une fiche s'ouvre */
function compter(boite) {
  if (CALME) return;
  const t0 = performance.now(), lots = [...boite.querySelectorAll("[data-n]")];
  const pas = (t) => {
    const p = Math.min(1, (t - t0) / 700), e = 1 - (1 - p) ** 3;
    lots.forEach((el) => { if (el.isConnected) el.textContent = nombre(p < 1 ? Number(el.dataset.n) * e : Number(el.dataset.n), Number(el.dataset.d)); });
    if (p < 1) requestAnimationFrame(pas);
  };
  requestAnimationFrame(pas);
}
/* contenu neuf : arrivée en cascade (classe « entre »), puis chiffres qui défilent */
function remplacer(boite, html) {
  boite.innerHTML = html; boite.classList.remove("entre"); void boite.offsetWidth; boite.classList.add("entre"); compter(boite); if (courbes) courbes.remplir();
}

/* ---------- pages ---------- */
function allerPage() {
  const avant = PAGES.some(([p]) => location.hash.slice(1).split("/")[0] === p) ? null : adresse(location.hash.split("/")[0]);   // ancienne adresse (favori, lien d'une alerte) : « #vulns »
  if (avant) history.replaceState(null, "", avant.lien);
  const [voulue, onglet = ""] = location.hash.slice(1).split("/"), nom = PAGES.some(([p]) => p === voulue) ? voulue : "aujourdhui";   // « #reseau/appareils » : page, puis onglet
  if (nom === S.page && (S.ui[`${nom}.onglet`] || "") === onglet) return;
  fermerFiche(); S.page = S.ui.page = nom; corps.dataset.page = nom; S.ui[`${nom}.onglet`] = onglet; corps.dataset.onglet = ONGLETS[nom] ? ONGLETS[nom](S.ui) : ""; if (corps.dataset.onglet !== "flux") S.ui["flux.piece"] = null;
  document.querySelectorAll("nav a").forEach((a) => { if (a.hash === `#${nom}`) a.setAttribute("aria-current", "page"); else a.removeAttribute("aria-current"); });
  lentille(); remplacer($("#vue"), page(nom, S.m, S.ui)); $("#vue").scrollTop = 0; viser(); demander(); if (petit()) scrollTo(0, 0);
}
/* lit tout de suite ce que la page ou la fiche ouverte réclame en plus */
function demander() { if (lectures) lectures.passer(); }
/* la pastille lumineuse du menu glisse sous la page choisie */
function lentille() {
  const a = $('nav [aria-current="page"]'); if (a) $(".lentille").style.transform = `translate(${a.offsetLeft}px,${a.offsetTop}px)`;
}

/* ---------- fiches ---------- */
function ouvrirFiche(genre, id, depuis) {
  const html = fiche(S.m, genre, id, S.ui); if (!html) return;
  if (!S.fiche) S.retour = depuis || document.activeElement;
  else if (depuis && $("#fiche").contains(depuis)) S.pile.push(S.fiche); else S.pile = [];
  montrerFiche([genre, id], html);
}
function montrerFiche(f, html) {
  S.fiche = f; corps.dataset.fiche = f[0]; $("#tiroir").removeAttribute("inert"); $("#fiche").classList.toggle("empilee", S.pile.length > 0);
  remplacer($("#fiche .corps"), html); $("#fiche").scrollTop = 0; $("#fiche").focus({ preventScroll: true }); viser(); demander();
  if (f[0] === "assistant" && dialogue) dialogue.ouvert();
}
function revenir() {
  const f = S.pile.pop(), html = f && fiche(S.m, ...f, S.ui); if (html) montrerFiche(f, html); else fermerFiche();
}
function fermerFiche() {
  if (!S.fiche) return;
  S.fiche = null; S.pile = []; delete corps.dataset.fiche; $("#tiroir").setAttribute("inert", "");
  if (S.retour && S.retour.isConnected) S.retour.focus({ preventScroll: true });
  S.retour = null; viser(); if (S.recharger) location.reload();
}
/* la caméra suit ce qui est ouvert */
function viser() {
  if (!baie) return; const o = S.fiche && cible(S.m, S.fiche), onglet = corps.dataset.onglet;
  if (onglet === "flux") baie.decor("plateau", { piece: S.ui["flux.piece"] ?? null, usage: S.ui["flux.usage"] || null, fige: !!S.ui["flux.fige"], fiche: o || S.fiche });
  else if (onglet === "internet") baie.decor("globe", { dest: destinations(S.m, S.ui).map((d) => d.id), pays: S.ui["net.pays"] || "", fiche: S.fiche });
  else { baie.decor(null); baie.cadrer(); baie.viser(onglet === "appareils" ? "aujourdhui" : S.page, o || (onglet === "ports" ? ["machine", S.ui["pt.h"] || "nas"] : null)); }
}

/* ---------- données ---------- */
function surEtat(etat) {
  S.recu = modele(etat, Date.now() / 1000);
  if (etat.t) S.heure = new Date(etat.t * 1000).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  rendre();
}
function rendre() {
  if (S.coupe) ({ panneau: S.m, scene: S.scene } = horsLigne(S.recu, S.heure)); else S.m = S.scene = S.recu;
  corps.dataset.humeur = S.m.etat.mot;
  poser($("#vue"), page(S.page, S.m, S.ui)); poser($("#mini"), dansLaBaie(S.m)); poser($("#tempo"), tempo(S.m));
  poser($(".note3"), `<b>${nombre(S.scene.note.globale, 0)}</b><small>sur 100</small>`);
  if (S.fiche && !(gestes && gestes.occupe())) { const html = fiche(S.m, ...S.fiche, S.ui); if (html) poser($("#fiche .corps"), html); else fermerFiche(); }
  if (courbes) courbes.remplir();
  if (baie) baie.majour(S.scene);
}
const MOTS = { direct: "En direct", ralenti: "Ralenti", coupe: "Déconnecté", exemple: "Exemple, données inventées" };
function surFraicheur(mot, ageS) {
  corps.dataset.fraicheur = mot;
  const depuis = mot === "coupe" ? ` depuis ${ageS < 60 ? `${Math.round(ageS)} s` : `${Math.floor(ageS / 60)} min`}` : "";
  poser($("#lecture"), `<i></i>${MOTS[mot]}${depuis}`);
  if (S.coupe !== (mot === "coupe")) { S.coupe = mot === "coupe"; rendre(); }   // coupure ou reprise : tout l'écran change
}

/* ---------- montage ---------- */
$(".marque").innerHTML = `${LOGO}<b>InfraDash</b>`; $(".croix").innerHTML = ic("fermer"); $(".demander").innerHTML = `${ic("assistant")}<span>Demander</span>`; $(".revenir").innerHTML = `${ic("retour")}Retour`;
$("nav").insertAdjacentHTML("beforeend", PAGES.map(([id, nom]) => `<a href="#${id}">${ic(id)}<span>${nom}</span></a>`).join(""));
const plier = (oui) => {
  corps.dataset.pli = oui ? "1" : ""; $("#plier").innerHTML = `${ic("replier")}<span>Replier</span>`;
  $("#plier").setAttribute("aria-label", oui ? "Déplier le menu" : "Replier le menu"); if (baie) baie.cadrer();
};
plier((localStorage.getItem("infradash.neuf.pli") ?? (innerWidth < 1240 ? "1" : "")) === "1");
$("#plier").onclick = () => { const oui = !corps.dataset.pli; localStorage.setItem("infradash.neuf.pli", oui ? "1" : ""); plier(oui); };

addEventListener("click", (e) => {
  const b = e.target.closest("[data-ouvre]"), r = e.target.closest("[data-regle]");
  const p = e.target.closest("[data-piece]");
  if (r) regler(r.dataset.regle, "sans" in r.dataset ? null : r.dataset.val); else if (p) ouvrirPiece(p.dataset.piece); else if (b) ouvrirFiche(b.dataset.ouvre, b.dataset.id, b); else if (e.target.closest("[data-ferme]")) fermerFiche(); else if (e.target.closest("[data-revenir]")) revenir();
  else { const a = e.target.closest("#fiche a[href^='#']"); if (a && a.hash === location.hash) fermerFiche(); }   // lien vers la page déjà affichée dessous
});
/* un réglage de page change : on redessine, la mise à jour ne touche que ce qui diffère (la recherche garde donc le clavier) */
function regler(cle, valeur) { S.ui[cle] = valeur; rendre(); if (cle.startsWith("net.") || cle === "pt.h") viser(); if (cle.startsWith("flux.")) { if (cle === "flux.piece") remplacer($("#vue"), page(S.page, S.m, S.ui)); viser(); } }
/* une pièce du plateau : on zoome dessus, un second clic ramène à toute la maison */
function ouvrirPiece(nom) {
  fermerFiche(); const ouverte = corps.dataset.onglet === "flux" && S.ui["flux.piece"] === nom;
  if (corps.dataset.onglet === "flux") regler("flux.piece", ouverte ? null : nom); else { S.ui["flux.piece"] = nom; location.hash = "#reseau/flux"; }
}
const quitterPiece = () => { if (S.ui["net.pays"]) regler("net.pays", ""); if (S.ui["flux.piece"] !== undefined && S.ui["flux.piece"] !== null) regler("flux.piece", null); };
addEventListener("input", (e) => { const c = e.target.closest("[data-cherche]"); if (c) regler(c.dataset.cherche, c.value); });
addEventListener("keydown", (e) => {
  if (e.key === "Escape") { if (S.pile.length) revenir(); else if (S.fiche) fermerFiche(); else quitterPiece(); }
  const ecrit = e.target.closest && e.target.closest("input, textarea, select");
  if ((e.key === "/" && !ecrit && !e.ctrlKey && !e.metaKey && !e.altKey) || (e.key.toLowerCase() === "k" && (e.ctrlKey || e.metaKey))) {   // « / » ou Ctrl+K : poser une question
    e.preventDefault(); if (S.fiche && S.fiche[0] === "assistant") fermerFiche(); else ouvrirFiche("assistant", "", $(".demander"));
  }
  if (e.key === "Tab" && S.fiche) {   // le clavier reste dans la fiche tant qu'elle est ouverte
    const f = [...$("#fiche").querySelectorAll("button, a[href], input, textarea, select, summary")].filter((x) => x.offsetParent && !x.disabled), bord = e.shiftKey ? f[0] : f[f.length - 1];
    if (document.activeElement === bord || (e.shiftKey && document.activeElement === $("#fiche"))) { e.preventDefault(); (e.shiftKey ? f[f.length - 1] : f[0]).focus(); }
  }
});
/* survol d'une ligne : l'objet ou le câble correspondant s'allume dans la baie */
addEventListener("pointerover", (e) => {
  if (!baie || e.target.tagName === "CANVAS") return;
  const cable = e.target.closest("[data-cable]"), b = e.target.closest(".mini [data-ouvre], .vue [data-ouvre]");
  baie.cable(cable ? Number(cable.dataset.cable) : 0); baie.survol(b ? [b.dataset.ouvre, b.dataset.id] : null);
});
addEventListener("pointermove", (e) => {   // reflet qui suit la souris sur le bord des cartes
  const c = e.target.closest && e.target.closest(".card"); if (!c) return;
  const r = c.getBoundingClientRect(); c.style.setProperty("--mx", `${e.clientX - r.left}px`); c.style.setProperty("--my", `${e.clientY - r.top}px`);
}, { passive: true });
addEventListener("hashchange", allerPage); addEventListener("resize", lentille);
allerPage(); surEtat({});
document.fonts.ready.then(lentille);
const { completer, exemple } = ouvrir({ surEtat, surFraicheur, surVersion() { S.recharger = true; if (!S.fiche) location.reload(); } });
lectures = monterLectures({ exemple, completer, ou: () => ({ page: S.page, onglet: corps.dataset.onglet, fiche: S.fiche && S.fiche[0] }) }); demander();
courbes = monterCourbes({ exemple, modele: () => S.m }); courbes.remplir();
gestes = monterGestes({ exemple, completer, modele: () => S.m, ouvrirFiche, fermerFiche });
dialogue = monterDialogue({ exemple, ui: () => S.ui, regler, relire: (nom) => lectures.relire(nom), dire: gestes.dire, copier: gestes.copier });

/* la 3D en dernier : la page est déjà lisible pendant qu'elle se prépare */
import("./baie.js").then((b) => b.monter({ modele: S.scene, calme: CALME, petit, ouvrirFiche, fermerFiche, quitterPiece, regler }))
  .then((b) => { baie = b; if (b) { b.majour(S.scene); viser(); } }).catch(() => corps.classList.add("sans3d", "pret"));
