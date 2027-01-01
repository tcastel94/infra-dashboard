/* InfraDash, nouvelle interface : ce que dit l'IA, traduit pour l'écran.
   L'assistant répond aux questions (infradash/chat.py), et trois rapports se lisent tels quels : celui du matin (night.py), l'analyse des
   risques (ai.py) et les conseils d'architecture (architect.py). Tout est relu par InfraDash avant d'arriver ici ; ce fichier n'interroge rien.
   La conversation vit dans la page seulement : elle disparaît au rechargement. */
import { objet, liste, texte, textes, nombre } from "./lire.js";
import { MACHINES } from "./travaux.js";

const lieu = (h) => MACHINES[h] || (h === "internet" ? "Internet" : texte(h));
const ETATS = ["en_cours", "ok", "erreur", "reportee"], NIVEAUX = { bon: ["Tout va bien", "ok"], a_surveiller: ["À surveiller", "wn"], degrade: ["Dégradé", "wn"], critique: ["Critique", "cr"] };
const SOLIDITE = { fragile: ["Fragile", "wn"], correct: ["Correct", "ok"], solide: ["Solide", "ok"] };
const GRAVITES = { critique: "cr", attention: "wn", info: "off" }, FEUX = { vert: "ok", orange: "wn", rouge: "cr" };
const RANG = { elevee: 0, moyenne: 1, faible: 2 }, CHANCES = { elevee: "probable", moyenne: "possible", faible: "peu probable" }, ECHEANCES = { "24h": "sous 24 h", "7j": "cette semaine", "30j": "ce mois-ci", "90j": "sous 3 mois" };
const choisi = (table, cle) => (typeof cle === "string" && Object.hasOwn(table, cle) ? table[cle] : null);
const effort = (v) => texte(v).replace("eleve", "élevé");

/* état d'un calcul de l'IA : jamais lancé, en cours, fini, en erreur ou remis à plus tard */
const calcul = (d) => ({ etat: ETATS.includes(d.status) ? d.status : "jamais", erreur: texte(d.error), modele: texte(d.model) });

function analyse(brut) {
  const d = objet(brut), r = objet(d.result), n = choisi(NIVEAUX, r.etat_global);
  return { ...calcul(d), niveau: n ? r.etat_global : null, mot: n ? n[0] : "", ton: n ? n[1] : "off", synthese: texte(r.synthese), fini: nombre(d.finished), prochaine: nombre(d.next_run),
    risques: liste(r.risques).map((x) => ({ titre: texte(x.titre), rang: choisi(RANG, x.probabilite) ?? 3, mot: [choisi(CHANCES, x.probabilite), choisi(ECHEANCES, x.horizon)].filter(Boolean).join(", "), ton: x.probabilite === "elevee" ? "cr" : x.probabilite === "moyenne" ? "wn" : "off",
      impact: texte(x.impact), suite: texte(x.enchainement), signaux: textes(x.signaux), action: texte(x.action) })).sort((a, b) => a.rang - b.rang),
    actions: liste(r.actions_prioritaires).map((x) => ({ titre: texte(x.action), pourquoi: texte(x.pourquoi), effort: effort(x.effort), lieu: lieu(x.hote) })), positifs: textes(r.points_positifs), questions: textes(r.questions_ouvertes) };
}
function rapport(brut) {
  const d = objet(brut), lu = nombre(d.t) !== null;
  return { lu, date: texte(d.date), t: nombre(d.t), debut: nombre(d.t0), fin: nombre(d.t1), ton: choisi(FEUX, d.etat) || "off", resume: texte(d.resume), ia: d.ia === true, raison: texte(d.raison), escalade: d.escalade === true,
    incidents: liste(d.incidents).map((x) => ({ titre: texte(x.titre), grave: choisi(GRAVITES, x.gravite) || "off", cause: texte(x.cause_probable), action: texte(x.action) })),
    changements: textes(d.changes), motChangements: texte(d.changes_label) || "Changements", pilote: textes(d.pilot),
    propositions: liste(d.proposals).map((x) => ({ titre: texte(x.title), lieu: lieu(x.host), pourquoi: texte(x.why), etapes: liste(x.steps).map((s) => ({ texte: texte(s.label), commande: texte(s.cmd) })), controle: texte(x.check), risque: texte(x.risk) })) };
}
function conseils(brut) {
  const d = objet(brut), r = objet(d.result), n = choisi(SOLIDITE, r.niveau), constats = new Map(liste(d.facts).map((f) => [f.id, texte(f.title)]));
  return { ...calcul(d), niveau: n ? r.niveau : null, mot: n ? n[0] : "", ton: n ? n[1] : "off", synthese: texte(r.synthese), fini: nombre(d.result_t),
    recos: liste(r.recommandations).map((x) => ({ titre: texte(x.titre), priorite: /^P[1-3]$/.test(x.priorite) ? x.priorite : "P3", constats: textes(x.faits).map((id) => constats.get(id)).filter(Boolean), pourquoi: texte(x.pourquoi), cible: texte(x.etat_cible), etapes: textes(x.etapes),
      verification: texte(x.verification), retour: texte(x.retour_arriere), gain: texte(x.gain), effort: effort(x.effort), risque: effort(x.risque) })).sort((a, b) => a.priorite.localeCompare(b.priorite)), eviter: textes(r.ne_pas_faire) };
}
/* ce qui arrivera à une date connue, le plus proche d'abord ; sans date, il n'y a rien à prévoir */
const previsions = (brut) => liste(objet(brut).items).filter((x) => nombre(x.eta_days) !== null && texte(x.title)).map((x) => ({ titre: x.title, jours: Math.max(0, nombre(x.eta_days)), detail: texte(x.detail), lieu: lieu(x.host), ton: { crit: "cr", warn: "wn" }[x.severity] || "off" })).sort((a, b) => a.jours - b.jours);

export function ia({ der, detail }) {
  const a = objet(detail.assistant);
  return { analyse: analyse(der.ai), rapport: rapport(der.night), conseils: conseils(der.architect), previsions: previsions(der.forecasts),
    assistant: { lu: typeof a.local_model === "string", modele: texte(a.local_model), enLigne: a.cloud === true, modeleEnLigne: texte(a.cloud_model), reste: nombre(a.cloud_left), documents: nombre(a.docs), erreurs: textes(a.errors) } };
}

/* ---------- la conversation ----------
   Une question et sa réponse = un tour. Le serveur envoie la réponse au fil de l'eau, un événement par ligne (start, delta, done, error),
   comme un tail -f ; suivre() rend le tour à jour, sans modifier le précédent. */
export const nouveauTour = (question, moteur, vue = "") => ({ question, moteur, vue, etat: "cours", texte: "", sources: [], cites: [], avis: [], erreur: "", modele: "", masque: false, sansSource: false, refaire: false, duree: null, enLigne: false });
export function suivre(tour, ev) {
  if (ev.type === "start") return { ...tour, modele: texte(ev.model), enLigne: ev.engine === "cloud", avis: textes(ev.notices), masque: ev.redacted === true,
    sources: [...liste(ev.sources).map((s) => ({ id: texte(s.id), titre: texte(s.title), texte: texte(s.text), vue: texte(s.view) })), ...liste(ev.logs).map((l) => ({ id: texte(l.id), titre: "Ligne de journal", texte: texte(l.text), vue: "" }))] };
  if (ev.type === "delta") return { ...tour, texte: tour.texte + texte(ev.text) };
  if (ev.type === "done") return { ...tour, etat: "fini", texte: texte(ev.answer) || tour.texte, cites: textes(ev.cited), sansSource: ev.uncited === true, refaire: ev.can_cloud === true, duree: nombre(ev.duration_s), modele: texte(ev.model) || tour.modele, enLigne: ev.engine === "cloud" };
  if (ev.type === "error") return { ...tour, etat: "echec", erreur: texte(ev.error) || "Aucune réponse reçue.", refaire: ev.can_cloud === true };
  return tour;
}
/* les trois derniers échanges finis partent avec la question suivante, pour qu'elle puisse s'y rapporter */
export const memoire = (tours) => tours.filter((x) => x.etat === "fini" && x.texte).slice(-3).map((x) => ({ q: x.question, a: x.texte }));
/* découpe le flux en lignes JSON ; un morceau peut s'arrêter au milieu d'une ligne : le reste attend le suivant */
export function couper(reste, morceau) {
  const l = (reste + morceau).split("\n"), suite = l.pop(), lus = [];
  for (const x of l) { try { const ev = JSON.parse(x); if (ev && typeof ev === "object") lus.push(ev); } catch { /* ligne abîmée : on passe à la suivante */ } }
  return [lus, suite];
}
