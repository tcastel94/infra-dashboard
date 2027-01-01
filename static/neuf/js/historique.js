/* InfraDash, nouvelle interface : ce qui s'est passé (note jour par jour, alertes, journal).
   Partie du traducteur (donnees.js l'appelle). Fonctions pures. Contrôles : node tools/test-neuf.mjs

   Historique = {
     notes: [{ t, note }],                                    une par jour, du plus ancien au plus récent
     pertes: Map(domaine -> [{ titre, perte, detail, conseil }]),   ce qui coûte des points, le plus cher d'abord
     alertes: { actives: [Alerte], resolues: [Alerte], envoi: { actif, attention, dernier } } | null,     null : pas encore lues
     journal: [{ t, niveau, machine, lieu, titre, detail }] }       le plus récent d'abord
   Alerte = { cle, niveau: "crit" | "warn", titre, detail, conseil, machine, lieu, depuis, resolue, vue } */
import { MACHINES } from "./travaux.js";
import { objet, liste, texte, nombre } from "./lire.js";

const lieu = (h) => MACHINES[h] || (h === "dashboard" ? "InfraDash" : "Réseau");
const NIVEAUX = ["crit", "warn", "ok"];
const alerte = (a) => ({ cle: String(a.key), niveau: a.level === "crit" ? "crit" : "warn", titre: texte(a.title), detail: texte(a.detail), conseil: texte(a.action), machine: texte(a.host), lieu: lieu(a.host),
  depuis: nombre(a.first_seen), resolue: nombre(a.resolved_t) ?? nombre(a.last_seen), vue: a.acked === true });

export function historique(der, evenements) {
  const sc = objet(der.scores), al = objet(der.alerts), envoi = objet(al.notify);
  return {
    // « 2026-12-30 » -> midi ce jour-là : au milieu du jour, le décalage horaire ne fait pas changer de date
    notes: liste(sc.history).map((p) => ({ t: Date.parse(`${p.date}T11:00:00Z`) / 1000, note: nombre(p.global) })).filter((p) => p.t && p.note !== null).sort((a, b) => a.t - b.t),
    pertes: new Map(liste(sc.categories).map((c) => [c.id, liste(c.items).map((i) => ({ titre: texte(i.label), perte: nombre(i.penalty) || 0, detail: texte(i.detail), conseil: texte(i.fix) })).sort((a, b) => b.perte - a.perte)])),
    alertes: Array.isArray(al.active) ? { actives: liste(al.active).filter((a) => a.key).map(alerte), resolues: liste(al.resolved).filter((a) => a.key).map(alerte), envoi: { actif: envoi.enabled === true, attention: envoi.notify_warn === true, dernier: nombre(envoi.last_sent) } } : null,
    journal: liste(evenements).filter((e) => nombre(e.t) !== null && texte(e.title)).map((e) => ({ t: nombre(e.t), niveau: NIVEAUX.includes(e.level) ? e.level : "info", machine: texte(e.host), lieu: lieu(e.host), titre: e.title, detail: texte(e.detail) })).sort((a, b) => b.t - a.t),
  };
}
