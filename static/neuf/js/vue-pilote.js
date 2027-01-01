/* InfraDash, nouvelle interface : la fiche du pilote et celle d'une de ses décisions.
   Les clics sont traités par gestes.js, qui lit : data-pilote (arreter, retirer, lever : sans phrase secrète, ça ne fait que retirer un droit),
   data-signe et data-reprise (formulaires avec la phrase secrète), data-desaccord. Le choix d'un mode ne change rien tant qu'il n'est pas signé. */
import { esc, ic, quand, nombre } from "./outils.js";
import { phrase } from "./morceaux.js";
import { ligne, entete, phraseSecrete, faits } from "./vue-aujourdhui.js";

const MODES = { ombre: "Observe", "préavis": "Prévient, puis agit", autonome: "Agit seul" };
const DIT = { ombre: () => "Il note ce qu'il aurait fait. Il ne lance rien.", "préavis": (c) => `Il t'écrit sur Telegram, attend ${c.delai}, puis agit si tu n'as pas dit non.`, autonome: () => "Il agit, puis te le dit." };
const majuscule = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const erreur = `<p class="dit" role="alert"></p>`, ICONE = { ok: "ok", wn: "alerte", cr: "alerte", off: "attente" }, BADGE = { ok: "vert", wn: "wn", cr: "cr", off: "gris" };
const CLASSES = (p) => p.classes.filter((c) => c.mode !== "ombre").length;

/* la ligne de la page Aujourd'hui ; rien tant que le pilote n'a pas été lu */
export function lignePilote(m) {
  const p = m.pilote; if (!p.lu) return "";
  const n = CLASSES(p), saute = p.classes.some((c) => c.saute !== null);
  return ligne("pilote", "", ic("pilote"), p.arrete ? "cr" : saute ? "wn" : n ? "" : "gris", "Pilote", p.arrete ? "Arrêté, il ne lance plus rien" : saute ? "Un droit retiré après un échec" : n ? `${n} droit${n > 1 ? "s" : ""} sur ${p.classes.length}, le reste en observation` : "Il observe, il ne lance rien");
}

const signer = (c, mode, mot) => `<form class="lancer" data-signe="${esc(c.id)}" data-mode="${mode}" data-garde="signe:${esc(c.id)}:${mode}">${phraseSecrete(`phrase-${esc(c.id)}`)}<div class="duo"><button class="b1">${mot}</button></div>${erreur}</form>`;

const retirer = (c) => `<div class="duo"><button class="b2" data-pilote="retirer" data-classe="${esc(c.id)}">Retirer ce droit</button></div>${erreur}`;

/* ce qu'on voit sous les trois choix : selon que le mode choisi est celui en place, un droit à signer, ou un droit à retirer */
function suite(c, choisi, p, ui, t) {
  if (choisi === c.mode) {
    if (c.mode === "ombre") return c.signe === "ombre" ? "" : `<p class="note wn">Tu as signé « ${MODES[c.signe]} », mais ce droit ne s'applique pas en ce moment : instance de test, signature périmée ou bot Telegram absent.</p>${retirer(c)}`;
    const peut = c.droits[c.mode], ouvert = ui["pi.renouvelle"] === c.id;
    return (c.expire === null ? "" : `<p class="note">Signé jusqu'au ${new Date(c.expire * 1000).toLocaleDateString("fr-FR", { timeZone: "Europe/Paris", day: "numeric", month: "long" })}. ${peut.ok && !ouvert && !p.essai ? `<button class="lien" data-regle="pi.renouvelle" data-val="${esc(c.id)}">Renouveler</button>` : ""}</p>`)
      + (ouvert && peut.ok && !p.essai ? signer(c, c.mode, "Renouveler pour 90 jours") : "");
  }
  if (choisi === "ombre") return retirer(c);
  const d = c.saute !== null && choisi === "autonome" ? { ok: false, raisons: ["Après un échec, il repasse d'abord par « Prévient, puis agit »."] } : c.droits[choisi];
  if (!d.ok) return `<p class="note wn">Pas encore possible.</p><ul class="puces">${d.raisons.map((r) => `<li>${phrase(r)}</li>`).join("")}</ul>`;
  return p.essai ? "" : signer(c, choisi, "Signer pour 90 jours");
}
function soiree(c, p, t) {
  if (!c.soir) return "";
  const quandSoir = `${majuscule(quand(c.soir.debut, t))} : ${phrase(c.soir.titre)}.`;
  return `<p class="note">${quandSoir} ${p.arrete || c.mode === "ombre" ? "Rien ne sera lancé." : c.soir.depose ? "C'est programmé." : "Pas encore programmé."}</p>`;
}
function blocClasse(c, p, ui, t) {
  const choisi = Object.hasOwn(MODES, ui[`pi.${c.id}`] || "") ? ui[`pi.${c.id}`] : c.mode;
  return `<section class="bloc droit"><h3>${phrase(c.nom)}</h3><div class="segments trois" role="group" aria-label="${esc(c.nom)}">${Object.entries(MODES).map(([id, mot]) => `<button data-regle="pi.${esc(c.id)}" data-val="${id}" aria-pressed="${id === choisi}"${id === c.mode ? ' class="en-place"' : ""}>${mot}</button>`).join("")}</div>
    <p class="note">${DIT[choisi](c)} ${phrase(c.limites)}</p>${c.saute === null ? "" : `<p class="note wn">Droit retiré tout seul après un échec, ${quand(c.saute, t)}.</p>`}${soiree(c, p, t)}${suite(c, choisi, p, ui, t)}
    ${c.rappel ? `<details class="bloc"><summary>À savoir avant de signer</summary><p class="note">${phrase(c.rappel)}</p></details>` : ""}</section>`;
}
const lignes = (titre, l) => (l.length ? `<h3>${titre}</h3><div class="lignes">${l.join("")}</div>` : "");
const ligneDecision = (d, t) => ligne("decision", d.id, ic(ICONE[d.ton]), BADGE[d.ton], d.titre, `${d.mot}, ${quand(d.t, t)}`);
const ligneLance = (r, t) => `<div class="ligne fixe-l"><span class="badge ${BADGE[r.ton]}">${ic(ICONE[r.ton])}</span><span class="tt"><b>${phrase(r.titre)}</b><small>${phrase(r.mot)}, ${esc(r.lieu)}, ${quand(r.t, t)}</small></span></div>`;

function fichePilote(m, id, ui = {}) {
  const p = m.pilote, t = m.t; if (!p.lu) return entete(ic("pilote"), "gris", "Pilote", "Lecture en cours.");
  const sous = p.arrete ? "Arrêté. Il ne lance plus rien." : p.essai ? "Instance de test : il ne peut qu'observer." : "Il agit seul, dans les limites que tu signes.";
  const commande = p.arrete ? `<form class="lancer" data-reprise data-garde="reprise">${phraseSecrete("phrase-reprise")}<div class="duo"><button class="b1">Remettre en marche</button></div>${erreur}</form>`
    : `<div class="bloc arret"><button class="b2" data-pilote="arreter">${ic("stop")}Tout arrêter</button><p class="note">Immédiat, sans phrase secrète. Ce qu'il avait programmé est annulé.</p>${erreur}</div>`;
  return entete(ic("pilote"), p.arrete ? "cr" : "", "Pilote", sous) + commande
    + lignes("Il va agir", p.annonces.map((a) => `<div class="ligne fixe-l"><span class="badge">${ic("attente")}</span><span class="tt"><b>${phrase(a.titre)}</b><small>${esc(a.lieu)}, ${a.t === null ? "message pas encore envoyé" : quand(a.t, t)}</small></span></div>`))
    + p.classes.map((c) => blocClasse(c, p, ui, t)).join("")
    + (p.retenues.length ? `<section class="bloc">${lignes("Mis de côté après un échec", p.retenues.map((h) => `<div class="ligne fixe-l"><span class="badge wn">${ic("alerte")}</span><span class="tt"><b>${phrase(h.titre)}</b><small>jusqu'au ${new Date((h.jusqua ?? t) * 1000).toLocaleDateString("fr-FR", { timeZone: "Europe/Paris", day: "numeric", month: "long" })}</small></span><button class="b2" data-pilote="lever" data-action="${esc(h.id)}">Lever</button></div>`))}<p class="note">Lever une mise de côté ne lance rien : le pilote pourra seulement la proposer de nouveau.</p>${erreur}</section>` : "")
    + (p.lances === null ? `<h3>Ce qu'il a lancé</h3><p class="note wn">L'agenda n'a pas pu être relu : à confirmer.</p>` : lignes("Ce qu'il a lancé", p.lances.slice(0, 8).map((r) => ligneLance(r, t))))
    + lignes("Ce qu'il a décidé", p.decisions.filter((d) => d.id).slice(0, 8).map((d) => ligneDecision(d, t)));
}

function blocEnquete(e) {
  if (!e) return "";
  return `<h3>Ce qu'il a relevé</h3>${faits([["Conteneur", phrase(e.nom)], ["État", phrase([e.etat, e.sante].filter(Boolean).join(", "))], ["Relances", e.relances === null ? "" : nombre(e.relances)], ["Image", phrase(e.image)]])}`
    + (e.contexte.length ? `<ul class="puces">${e.contexte.map((x) => `<li>${phrase(x)}</li>`).join("")}</ul>` : "") + (e.journal.length ? `<pre>${esc(e.journal.join("\n"))}</pre>` : "");
}
function ficheDecision(m, id, ui = {}) {
  const d = m.pilote.decisions.find((x) => x.id && x.id === id); if (!d) return "";
  const non = (ui["pi.non"] || []).includes(d.id);
  return entete(ic(ICONE[d.ton]), BADGE[d.ton], d.titre, `${d.mot}, ${quand(d.t, m.t)}.`) + (d.raison ? `<p class="dire">${phrase(d.raison)}</p>` : "")
    + (d.notes.length ? `<ul class="puces">${d.notes.map((x) => `<li>${phrase(x)}</li>`).join("")}</ul>` : "") + (d.faits.length ? `<div class="bloc">${faits(d.faits.map(([k, v]) => [esc(k), esc(v)]))}</div>` : "") + blocEnquete(d.enquete)
    + (d.contestable ? `<div class="bloc"><button class="b2" data-desaccord="${esc(d.id)}"${non ? " data-retire" : ""}>${non ? "Retirer mon désaccord" : "Pas d'accord"}</button><p class="note">${non ? "Noté." : "Ton désaccord l'empêche d'obtenir son premier droit pendant 14 jours."}</p>${erreur}</div>` : "");
}
export const FICHES_PILOTE = { pilote: fichePilote, decision: ficheDecision };
