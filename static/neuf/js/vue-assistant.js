/* InfraDash, nouvelle interface : l'assistant et ses trois rapports (rapport du matin, analyse des risques, conseils d'architecture).
   Fonctions pures (elles rendent du HTML). Les clics sont traités par dialogue.js et gestes.js, qui lisent ces attributs :
     data-question-ia (formulaire), data-demande (question prête), data-arrete-ia, data-refaire, data-copie-reponse, data-neuve, data-relance, data-dossier. */
import { esc, ic, quand, heure, nombre } from "./outils.js";
import { phrase, adresse } from "./morceaux.js";
import { segments } from "./vue-machines.js";
import { ligne, entete, commande, faits } from "./vue-aujourdhui.js";

const majuscule = (s) => s.charAt(0).toUpperCase() + s.slice(1), pluriel = (n, mot) => `${n} ${mot}${n > 1 ? "s" : ""}`;
const BADGE = { ok: "vert", wn: "wn", cr: "cr", off: "gris" }, puces = (l) => (l.length ? `<ul class="puces">${l.map((x) => `<li>${phrase(x)}</li>`).join("")}</ul>` : "");

/* ---------- la réponse du modèle ----------
   Il écrit en Markdown, un format de texte léger (**gras**, listes à tirets, blocs de commandes). Tout est neutralisé d'abord, puis seules
   ces quelques formes redeviennent du HTML : un modèle ne peut donc pas glisser de code ni de lien dans la page. */
const enLigne = (s) => esc(s).replace(/`([^`\n]+)`/g, "<code>$1</code>").replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/ ?\[([DL]\d+)\]/g, '<em class="cite">$1</em>');
export function rediger(txt) {
  const out = []; let liste = "", code = null;
  const passer = (genre) => { if (liste !== genre) { if (liste) out.push(`</${liste}>`); if (genre) out.push(`<${genre}>`); liste = genre; } };
  for (const l of String(txt).split("\n")) {
    if (/^\s*```/.test(l)) { if (code) { out.push(commande(code.join("\n"))); code = null; } else { passer(""); code = []; } continue; }
    if (code) { code.push(l); continue; }
    const tiret = /^\s*[-•*]\s+(.*)$/.exec(l), numero = /^\s*\d+[.)]\s+(.*)$/.exec(l), titre = /^#{1,4}\s+(.*)$/.exec(l);
    if (tiret || numero) { passer(tiret ? "ul" : "ol"); out.push(`<li>${enLigne((tiret || numero)[1])}</li>`); }
    else if (l.trim()) { passer(""); out.push(titre ? `<h4>${enLigne(titre[1])}</h4>` : `<p>${enLigne(l)}</p>`); }
  }
  passer(""); if (code && code.length) out.push(commande(code.join("\n")));   // réponse encore en cours : le bloc n'est pas fermé
  return out.join("");
}

/* ---------- l'assistant ---------- */
const QUESTIONS = {
  aujourdhui: ["Qu'est-ce qui demande mon attention ?", "Que s'est-il passé cette nuit ?", "Comment remonter ma note le plus vite ?"],
  machines: ["Quelle machine est la plus chargée ?", "Quel conteneur consomme le plus de mémoire ?", "Mes sauvegardes sont-elles à jour ?"],
  reseau: ["Quels appareils inconnus sont sur le réseau ?", "Qui consomme le plus de débit ?", "Quels sites publics sont en erreur ?"],
  securite: ["Quelle faille corriger en premier ?", "Où partent mes données hors de l'Europe ?", "Quelles bases de données sont exposées ?"],
  historique: ["Que s'est-il passé cette nuit ?", "Y a-t-il eu des redémarrages récents ?", "Quand le NAS sera-t-il plein ?"],
};
const AGE_RAPPORT_S = 36 * 3600;
const calcule = (x, quoi, t) => (x.etat === "en_cours" ? "Calcul en cours" : x.niveau ? `${x.mot}${quoi}` : x.etat === "jamais" ? "Jamais lancé" : "Pas encore de résultat");
function sesRapports(m) {
  const { rapport: r, analyse: a, conseils: c } = m.ia, t = m.t;
  return `<div class="lignes">${ligne("rapport", "", ic("nuit"), r.lu ? BADGE[r.ton] : "gris", "Rapport du matin", r.lu ? (t - r.t > AGE_RAPPORT_S ? `Le dernier date de ${quand(r.t, t)}` : r.resume || "Prêt") : "Pas encore écrit")}`
    + ligne("analyse", "", ic("alerte"), BADGE[a.ton], "Analyse des risques", calcule(a, a.fini ? `, ${quand(a.fini, t)}` : "", t)) + ligne("conseils", "", ic("reglage"), BADGE[c.ton], "Conseils d'architecture", calcule(c, c.recos.length ? `, ${pluriel(c.recos.length, "conseil")}` : "", t)) + "</div>";
}
const COUPE = 260;   // longueur montrée d'une source
function source(s, cites) {
  const ou = adresse(s.vue), extrait = s.texte.length > COUPE ? `${s.texte.slice(0, COUPE)}…` : s.texte;
  return `<li${cites.includes(s.id) ? ' class="citee"' : ""}><em class="cite">${esc(s.id)}</em><div class="tt"><b>${ou ? `<a href="${ou.lien}">${phrase(s.titre)}</a>` : phrase(s.titre)}</b><small>${phrase(extrait)}</small></div></li>`;
}
function tour(x, i, m) {
  const sources = [...x.sources].sort((a, b) => x.cites.includes(b.id) - x.cites.includes(a.id)), fini = x.etat !== "cours", en = m.ia.assistant;
  const pied = fini ? `<footer>${x.texte ? `<button class="lien" data-copie-reponse="${i}">${ic("copier")}Copier</button>` : ""}${x.refaire && en.enLigne ? `<button class="lien" data-refaire="${i}">${ic("relance")}Refaire en ligne</button>` : ""}
    ${x.modele ? `<span class="note">${x.enLigne ? "Modèle en ligne" : "IA du NAS"}${x.duree === null ? "" : `, ${nombre(x.duree, 0)} s`}</span>` : ""}</footer>` : `<footer><button class="b2" data-arrete-ia>${ic("stop")}Arrêter</button></footer>`;
  return `<article class="tour"><p class="question">${phrase(x.question)}</p>${x.avis.map((a) => `<p class="note wn">${phrase(a)}</p>`).join("")}`
    + (x.etat === "echec" ? `<p class="dire wn">${phrase(x.erreur)}</p>` : x.texte ? `<div class="reponse${fini ? "" : " vient"}">${rediger(x.texte)}</div>` : x.etat === "cours" ? '<div class="defilante"></div><p class="note">Il cherche dans ce qu\'InfraDash a relevé.</p>' : "")
    + (x.etat === "coupe" ? '<p class="note">Réponse interrompue.</p>' : "") + (fini && x.sansSource && x.texte ? '<p class="note wn">Aucune source citée : vérifie avant d\'agir.</p>' : "")
    + (x.masque ? '<p class="note">Adresses publiques et adresses MAC masquées avant l\'envoi.</p>' : "")
    + (fini && sources.length ? `<details><summary>${pluriel(sources.length, "source")}${x.cites.length ? `, ${pluriel(x.cites.length, "citée")}` : ""}</summary><ul class="sources">${sources.map((s) => source(s, x.cites)).join("")}</ul></details>` : "") + pied + "</article>";
}
function ficheAssistant(m, id, ui = {}) {
  const a = m.ia.assistant, tours = ui["ia.tours"] || [], nas = m.machines.nas.etat, moteur = ui["ia.moteur"] || "auto", choix = [["auto", "Auto"], ["local", "NAS seulement"], ...(a.enLigne ? [["cloud", `En ligne${a.reste === null ? "" : ` (${nombre(a.reste)})`}`]] : [])];
  const note = moteur === "cloud" ? "La question part chez le fournisseur du modèle. Adresses publiques et adresses MAC sont masquées avant." : ["prevu", "panne", "a_confirmer"].includes(nas)
    ? `${nas === "prevu" ? "Le NAS est éteint" : "Le NAS ne répond pas"}, l'IA locale aussi.${a.enLigne && moteur === "auto" ? " La réponse viendra du modèle en ligne." : a.enLigne ? " Choisis « En ligne »." : ""}` : "";
  return entete(ic("assistant"), "", "Demander", "Il répond avec ce qu'InfraDash a relevé, et dit d'où ça vient.")
    + (tours.length ? `<div class="fil-ia">${tours.map((x, i) => tour(x, i, m)).join("")}</div>` : `${sesRapports(m)}<h3>Par exemple</h3><div class="exemples">${(QUESTIONS[ui.page] || QUESTIONS.aujourdhui).map((q) => `<button data-demande="${esc(q)}">${phrase(q)}</button>`).join("")}</div>`)
    + a.erreurs.map((e) => `<p class="note wn">${phrase(e)}</p>`).join("")
    + `<div class="pied-ia"><form class="demande" data-question-ia data-garde="ia"><textarea name="question" rows="1" maxlength="500" placeholder="Pose ta question" aria-label="Ta question"></textarea><button class="rond-seul" aria-label="Envoyer">${ic("envoyer")}</button></form>
      <div class="outils">${segments("ia.moteur", moteur, choix, "Qui répond")}${tours.length ? '<button class="lien" data-neuve>Recommencer</button>' : ""}</div>${note ? `<p class="note">${note}</p>` : ""}</div>`;
}

/* ---------- les rapports ---------- */
const relancer = (x, quoi, mot) => `<footer>${x.etat === "en_cours" ? `<span class="note"><i class="roue"></i>Calcul en cours sur le NAS, une à deux minutes.</span>` : `<button class="b2" data-relance="${quoi}">${ic("relance")}${mot}</button>`}<p class="dit" role="alert"></p></footer>`;
const soucis = (x) => (x.etat === "erreur" ? `<p class="note wn">Le dernier calcul a échoué${x.erreur ? ` : ${phrase(x.erreur)}` : ""}.${x.niveau ? " Voici le précédent." : ""}</p>` : x.etat === "reportee" ? '<p class="note">Remis à plus tard : la carte graphique du NAS est occupée.</p>' : "");
const jourLong = (t) => new Date(t * 1000).toLocaleDateString("fr-FR", { timeZone: "Europe/Paris", weekday: "long", day: "numeric", month: "long" });

function ficheRapport(m) {
  const r = m.ia.rapport; if (!r.lu) return entete(ic("nuit"), "gris", "Rapport du matin", "Il s'écrit chaque jour à 06:45. Pas encore de rapport.");
  const incident = (x) => `<section class="bloc"><h4><i class="point ${x.grave === "off" ? "" : x.grave}"></i>${phrase(x.titre)}</h4>${x.cause ? `<p class="note">${phrase(x.cause)}</p>` : ""}${x.action ? `<p>${phrase(x.action)}</p>` : ""}</section>`;
  const proposition = (x) => `<section class="bloc"><h4>${phrase(x.titre)}</h4><p class="note">${phrase([x.lieu, x.pourquoi].filter(Boolean).join(". "))}</p>${x.etapes.map((e) => `<p>${phrase(e.texte)}</p>${e.commande ? commande(e.commande) : ""}`).join("")}${faits([["Vérifier", phrase(x.controle)], ["Risque", phrase(x.risque)]])}</section>`;
  return entete(ic("nuit"), BADGE[r.ton], "Rapport du matin", `${majuscule(jourLong(r.t))}, ${heure(r.t)}.`) + (r.resume ? `<p class="dire">${phrase(r.resume)}</p>` : "")
    + (m.t - r.t > AGE_RAPPORT_S ? '<p class="note wn">C\'est le dernier écrit : il n\'y en a pas eu depuis.</p>' : "") + (r.ia ? "" : `<p class="note">Écrit sans l'IA${r.raison ? ` : ${phrase(r.raison)}` : ""}.</p>`)
    + (r.incidents.length ? `<h3>Cette nuit-là</h3>${r.incidents.map(incident).join("")}` : "") + (r.propositions.length ? `<h3>À lancer toi-même</h3>${r.propositions.map(proposition).join("")}` : "")
    + (r.pilote.length ? `<h3>Le pilote</h3>${puces(r.pilote)}` : "") + (r.changements.length ? `<h3>${phrase(r.motChangements)}</h3>${puces(r.changements)}` : "")
    + `<footer><button class="b2" data-dossier>${ic("copier")}Copier le dossier complet</button><p class="dit" role="alert"></p></footer><p class="note">De quoi demander de l'aide ailleurs : faits, journaux et commandes, en un texte.</p>`;
}
function ficheAnalyse(m) {
  const a = m.ia.analyse, risque = (x) => `<section class="bloc"><h4><i class="point ${x.ton}"></i>${phrase(x.titre)}</h4>${x.mot ? `<p class="note">${majuscule(x.mot)}</p>` : ""}${x.impact ? `<p>${phrase(x.impact)}</p>` : ""}${x.suite ? `<p class="note">${phrase(x.suite)}</p>` : ""}${puces(x.signaux)}${x.action ? `<p class="agir">${phrase(x.action)}</p>` : ""}</section>`;
  const action = (x) => `<li><div class="tt"><b>${phrase(x.titre)}</b><small>${phrase([x.pourquoi, x.lieu, x.effort ? `Effort ${x.effort}` : ""].filter(Boolean).join(" ").trim())}</small></div></li>`;
  return entete(ic("alerte"), BADGE[a.ton], a.niveau ? a.mot : "Analyse des risques", a.fini && a.niveau ? `Analyse des risques, ${quand(a.fini, m.t)}.` : "L'IA du NAS lit tout ce qu'InfraDash a relevé.") + soucis(a) + (a.synthese ? `<p class="dire">${phrase(a.synthese)}</p>` : "")
    + (a.actions.length ? `<h3>À faire d'abord</h3><ol class="faitslignes ordre">${a.actions.map(action).join("")}</ol>` : "") + (a.risques.length ? `<h3>Ce qui peut arriver</h3>${a.risques.map(risque).join("")}` : "")
    + (a.positifs.length ? `<h3>Ce qui va bien</h3>${puces(a.positifs)}` : "") + (a.questions.length ? `<h3>À toi de dire</h3>${puces(a.questions)}` : "") + relancer(a, "analyse", "Refaire l'analyse");
}
function ficheConseils(m) {
  const c = m.ia.conseils, conseil = (x) => `<details class="bloc conseil"><summary><span class="puce${x.priorite === "P1" ? " cr" : ""}">${x.priorite}</span><b>${phrase(x.titre)}</b></summary><p>${phrase(x.pourquoi)}</p>${puces(x.constats)}${x.cible ? `<p class="note">${phrase(x.cible)}</p>` : ""}
    ${x.etapes.length ? `<ol class="etapes-texte">${x.etapes.map((e) => `<li>${phrase(e)}</li>`).join("")}</ol>` : ""}${faits([["Vérifier", phrase(x.verification)], ["Revenir en arrière", phrase(x.retour)], ["Gain", phrase(x.gain)], ["Effort", phrase(x.effort)], ["Risque", phrase(x.risque)]])}</details>`;
  return entete(ic("reglage"), BADGE[c.ton], c.niveau ? `Architecture : ${c.mot.toLowerCase()}` : "Conseils d'architecture", c.fini && c.niveau ? `Lue par l'IA du NAS, ${quand(c.fini, m.t)}.` : "L'IA du NAS relit l'organisation de tes machines.") + soucis(c) + (c.synthese ? `<p class="dire">${phrase(c.synthese)}</p>` : "")
    + c.recos.map(conseil).join("") + (c.eviter.length ? `<h3>À ne pas faire</h3>${puces(c.eviter)}` : "") + relancer(c, "conseils", c.niveau ? "Refaire les conseils" : "Demander des conseils");
}
export const FICHES_IA = { assistant: ficheAssistant, rapport: ficheRapport, analyse: ficheAnalyse, conseils: ficheConseils };

/* ligne de la page Aujourd'hui, et carte de la page Historique */
export const ligneRapport = (m) => (m.ia.rapport.lu && m.t - m.ia.rapport.t < AGE_RAPPORT_S ? ligne("rapport", "", ic("nuit"), BADGE[m.ia.rapport.ton], "Rapport du matin", m.ia.rapport.resume || "Prêt") : "");
const dans = (j) => (j < 1 ? "sous 24 h" : j < 60 ? `dans ${pluriel(Math.round(j), "jour")}` : `dans ${Math.round(j / 30)} mois`);
export function carteAPrevoir(m, i) {
  const l = m.ia.previsions.slice(0, 5); if (!l.length) return "";
  return `<section class="card" style="--i:${i}"><h3>À prévoir</h3><ul class="faitslignes">${l.map((x) => `<li><i class="point ${x.ton}"></i><div class="tt"><b>${phrase(x.titre)}</b><small>${phrase(x.detail)}</small></div><em class="${x.ton}">${dans(x.jours)}</em></li>`).join("")}</ul></section>`;
}
