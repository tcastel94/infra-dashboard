/* InfraDash, nouvelle interface : la page Historique (note, courbes, alertes, journal) et la fiche d'un domaine de la note.
   Fonctions pures : du modèle vers du HTML. ui : réglages de la page, voir app.js. */
import { esc, nombre, heure, quand, ic } from "./outils.js";
import { MACHINES } from "./travaux.js";
import { courbe, DUREES } from "./courbes.js";
import { phrase, compteur, enTete } from "./morceaux.js";
import { segments } from "./vue-machines.js";
import { carteAPrevoir } from "./vue-assistant.js";
import { ligneTache } from "./vue-aujourdhui.js";

const MESURES = [["cpu", "Processeur"], ["mem", "Mémoire"], ["reseau", "Réseau"]], COURT = 12;   // événements montrés avant « Voir plus »
const choix = (v, permis, defaut) => (permis.some(([k]) => k === v) ? v : defaut);   // réglage inconnu : valeur par défaut

/* écart de la note sur la dernière semaine, s'il y a de quoi comparer */
function tendance(notes) {
  const fin = notes.at(-1), avant = fin && [...notes].reverse().find((p) => fin.t - p.t >= 6.5 * 86400); if (!avant) return "";
  const e = Math.round((fin.note - avant.note) * 10) / 10;
  return Math.abs(e) < 0.5 ? "Stable depuis une semaine." : `${e > 0 ? "+" : "−"}${nombre(Math.abs(e), 1)} point${Math.abs(e) >= 2 ? "s" : ""} en une semaine.`;
}
const ligneDomaine = (c) => `<li><button data-ouvre="domaine" data-id="${c.id}"><span>${c.nom}</span><u class="${c.note !== null && c.note < 75 ? "wn" : ""}" style="--v:${c.note === null ? 0 : c.note.toFixed(1)}"></u><b>${nombre(c.note, 0)}</b></button></li>`;
export const carteNote = (m, i) => `<section class="card" style="--i:${i}">${m.historique.notes.length > 1 ? courbe("note|*|30d", "Ta note, jour par jour") : "<h3>Ta note, par domaine</h3>"}<ul class="prises notes">${m.note.categories.map(ligneDomaine).join("")}</ul></section>`;

const ligneAlerte = (a, t) => `<li class="al ${a.vue ? "vue-deja" : ""}"><i class="point ${a.niveau === "crit" ? "cr" : "wn"}"></i><div class="tt"><b>${phrase(a.titre)}</b><small>${a.lieu}, depuis ${quand(a.depuis, t)}</small></div><button class="lien" data-acquitte="${esc(a.cle)}"${a.vue ? " data-rouvre" : ""}>${a.vue ? "Rouvrir" : "J'ai vu"}</button></li>`;
function carteAlertes(m) {
  const al = m.historique.alertes; if (!al) return "";
  return `<section class="card" style="--i:3"><h3>Alertes</h3>${al.actives.length ? `<ul class="alertes">${al.actives.slice(0, 12).map((a) => ligneAlerte(a, m.t)).join("")}</ul>` : `<p class="note">Aucune alerte en ce moment.</p>`}
    <footer>${al.resolues.length ? `<button class="b2" data-ouvre="resolues" data-id="">Résolues (${al.resolues.length})</button>` : ""}<button class="lien" data-ouvre="reglages" data-id="">Où les recevoir</button></footer></section>`;
}
const ligneJournal = (e) => `<li><time>${heure(e.t)}</time><i class="point ${{ crit: "cr", warn: "wn", ok: "", info: "off" }[e.niveau]}"></i><div class="tt"><b>${phrase(e.titre)}</b><small>${[e.lieu, e.detail].filter(Boolean).map(phrase).join(", ")}</small></div></li>`;
function carteJournal(m, ui) {
  const tous = m.historique.journal, h = choix(ui["j.h"], Object.entries(MACHINES), ""), l = tous.filter((e) => !h || e.machine === h), n = Math.max(COURT, Number(ui["j.n"]) || 0), jours = new Map();
  for (const e of l.slice(0, n)) { const j = quand(e.t, m.t).split(", ")[0].replace("cette nuit", "aujourd'hui"); jours.set(j, [...(jours.get(j) || []), e]); }
  return `<section class="card" style="--i:4"><h3>Journal</h3><div class="outils">${segments("j.h", h, [["", "Tout"], ...Object.entries(MACHINES)], "Machine")}</div>
    ${[...jours].map(([j, es]) => `<h4>${j.charAt(0).toUpperCase()}${j.slice(1)}</h4><ul class="journal">${es.map(ligneJournal).join("")}</ul>`).join("") || `<p class="note">${tous.length ? "Rien pour cette machine." : "Le journal se remplit au fil des changements."}</p>`}
    ${l.length > n ? `<footer><button class="b2" data-regle="j.n" data-val="${n + 30}">Voir plus</button></footer>` : ""}</section>`;
}

export function pageHistorique(m, ui = {}) {
  const mesure = choix(ui["h.mesure"], MESURES, "cpu"), plage = choix(ui["h.duree"], DUREES, "24h"), g = m.note.globale;
  return `<div class="lead" style="--i:0"><h1>${g === null ? "Historique" : `${compteur(g)} sur 100`}</h1><p>${g === null ? "Ta note n'est pas encore calculée." : tendance(m.historique.notes) || "Ta note du jour."}</p></div>`
    + carteNote(m, 1)
    + `<section class="card" style="--i:2"><div class="outils">${segments("h.mesure", mesure, MESURES, "Mesure")}${segments("h.duree", plage, DUREES, "Durée")}</div>${courbe(`${mesure}|*|${plage}`, "")}</section>`
    + carteAPrevoir(m, 3) + carteAlertes(m) + carteJournal(m, ui);
}

/* ---------- fiches ---------- */
function ficheDomaine(m, id) {
  const c = m.note.categories.find((x) => x.id === id); if (!c) return "";
  const pertes = m.historique.pertes.get(id) || [], taches = m.travaux.taches.filter((x) => x.domaine === id).slice(0, 6);
  return enTete(c.note === null ? "off" : c.note < 75 ? "wn" : "ok", c.nom, c.note === null ? "Pas encore calculée." : `${nombre(c.note, 0)} sur 100${c.lettre ? `, note ${esc(c.lettre)}` : ""}.`)
    + (pertes.length ? `<h3>Ce qui coûte des points</h3><ul class="pertes">${pertes.map((p) => `<li><em>−${nombre(p.perte, 1)}</em><div class="tt"><b>${phrase(p.titre)}</b>${p.detail ? `<small>${phrase(p.detail)}</small>` : ""}${p.conseil ? `<p>${phrase(p.conseil)}</p>` : ""}</div></li>`).join("")}</ul>` : c.note === null ? "" : `<p class="dire">Aucun point perdu ici.</p>`)
    + (taches.length ? `<h3>À faire</h3><div class="lignes">${taches.map(ligneTache).join("")}</div>` : "");
}
const ficheNote = (m) => enTete(m.note.globale === null ? "off" : "ok", `${nombre(m.note.globale, 0)} sur 100`, m.note.lettre ? `Note ${esc(m.note.lettre)}, calculée par InfraDash. ${tendance(m.historique.notes)}` : "Pas encore calculée.")
  + `<ul class="prises notes">${m.note.categories.map(ligneDomaine).join("")}</ul>${m.historique.notes.length > 1 ? courbe("note|*|30d", "Jour par jour") : ""}`;
const ficheResolues = (m) => (m.historique.alertes ? enTete("ok", "Alertes résolues", "Les plus récentes d'abord.") + `<ul class="alertes">${m.historique.alertes.resolues.map((a) => `<li class="al"><i class="point"></i><div class="tt"><b>${phrase(a.titre)}</b><small>${a.lieu}, résolue ${quand(a.resolue, m.t)}</small></div></li>`).join("")}</ul>` : "");
function ficheReglages(m) {
  const al = m.historique.alertes; if (!al) return "";
  const inter = (nom, mot, sous, oui) => `<label class="inter"><span class="tt"><b>${mot}</b><small>${sous}</small></span><input type="checkbox" role="switch" data-envoi="${nom}"${oui ? " checked" : ""}></label>`;
  return enTete("ok", "Où recevoir les alertes", "Unraid les relaie vers le mail, Telegram ou Pushover, selon ses réglages.")
    + inter("notify_unraid", "Alertes critiques", "10 envois par jour au maximum", al.envoi.actif) + inter("notify_warn", "Alertes « attention » aussi", "Plus nombreuses, moins urgentes", al.envoi.attention)
    + (al.envoi.dernier ? `<p class="note">Dernier envoi : ${quand(al.envoi.dernier, m.t)}.</p>` : "") + `<p class="dit" role="alert"></p>`;
}
export const FICHES_HISTORIQUE = { note: ficheNote, domaine: ficheDomaine, resolues: ficheResolues, reglages: ficheReglages };
