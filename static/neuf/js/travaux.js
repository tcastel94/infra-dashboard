/* InfraDash, nouvelle interface : ce qu'il y a à faire, les créneaux validés et la nuit qui vient.
   Partie du traducteur (donnees.js l'appelle) : elle range ce que le serveur sait déjà, elle ne décide de rien et ne lance rien.
   Sources : derived.todo (infradash/todo.py), slow.maint (maint.py), derived.agenda (agenda.py), derived.remedy, derived.jobs.
   Fonctions pures. Contrôles : node tools/test-neuf.mjs

   Travaux = {
     execution: true | false | null,     le serveur a-t-il le droit d'exécuter (phrase secrète configurée) ; null : pas encore lu
     propose: bool,                      le serveur a-t-il calculé ses propositions ; false dans les minutes qui suivent son démarrage
     essai: bool,                        serveur de test : rien ne s'exécute
     taches: [Tache], rangees: [Tache],  à faire, et mises de côté
     pause: { n, machines: [nom] },      conseils suspendus parce que leur machine est éteinte
     creneaux: [Creneau],                en cours d'abord, puis par heure
     finis: [Creneau],                   finis depuis moins de 24 h, le plus récent d'abord
     nuit: { debut, fin, taches, lignes: [{ t, titres, machines }] },
     planning: [Planifiee] }             toutes les tâches planifiées (cron, timers, User Scripts), la prochaine d'abord, les désactivées à la fin
   Planifiee = { id, titre, detail, machine, lieu, rythme, cron, prochaine, precedente, active, sure, par, source, commande }
     sure : false si l'horaire vient d'une sauvegarde ou de l'installation, et n'a pas été relu sur la machine.
   Tache.role : « infradash » (un bouton peut la régler), « programme » (créneau déjà validé), « toi » (à faire à la main). */

import { objet, liste, texte, textes, nombre } from "./lire.js";

/* titres fabriqués par le serveur, sans la parenthèse technique que l'écran dit déjà autrement (machine, état du conteneur) */
const titre = (v) => texte(v).replace(/ \((unhealthy|nas|homelab|clawhost)\)/g, "").replace(/^Redémarrer le conteneur /, "Redémarrer ");

export const MACHINES = { nas: "NAS", homelab: "Homelab", clawhost: "clawhost" };
const nomMachine = (h) => MACHINES[h] || (h === "infra" || h === "internet" || !h ? "Réseau" : String(h));
const ACTIFS = ["planifié", "en cours"], JOUR_S = 86400;

/* Immich : redémarrer est la seule action possible d'ici. Une mise à jour peut changer la base des photos, et InfraDash ne sait pas
   vérifier qu'une sauvegarde récente existe (décision de l'utilisateur, 31/12/2026). Le serveur, lui, n'est pas modifié. */
const SANS_MAJ = /immich/i;
const RAISON_SANS_MAJ = "Immich ne se met pas à jour d'ici : InfraDash ne peut pas vérifier que tes photos et leur base sont sauvegardées";

/* Ce que fait vraiment le moteur en cas d'échec (infradash/agenda.py, point 6) : rien de plus n'est promis à l'écran. */
function retourArriere(plan) {
  const genre = texte(plan.kind), id = texte(plan.id);
  if (genre === "restart") return "Rien à défaire : même version, mêmes données.";
  if (genre.startsWith("apt")) return "Pas de retour automatique. À la première erreur, InfraDash s'arrête et te prévient.";
  if (/:db:/.test(id)) return "Pas de retour automatique : il y a une base de données. À la première erreur, InfraDash s'arrête et te prévient.";
  if (["lot", "nas-compose", "nas-custom"].includes(genre)) return "L'ancienne version est remise si un conteneur ne repart pas, sauf s'il y a une base de données.";
  return "Pas de retour automatique connu.";
}

/* une correction qu'InfraDash sait lancer */
function intervention(run, plan, actif) {
  return { id: run.id, titre: titre(run.title) || titre(plan.title), contenu: textes(run.titles).map(titre), minutes: nombre(run.duration_min) ?? nombre(plan.duration_min),
    coupure: texte(run.impact) || texte(plan.impact), retour: retourArriere(plan), notes: textes(plan.notes), machine: texte(plan.host),
    creneaux: liste(plan.slots).filter((s) => nombre(s.start) !== null).map((s) => ({ debut: s.start, nom: texte(s.label), raisons: textes(s.reasons) })),
    creneau: actif ? actif.id : null };
}

function tache(it, plans, actifs) {
  const lancables = [], interdites = [];
  for (const run of liste(it.runs)) {
    if (!texte(run.id)) continue;
    const plan = objet(plans.get(run.id)), mots = [run.title, plan.title, ...textes(run.titles), ...textes(plan.titles)].join(" ");
    (SANS_MAJ.test(mots) && plan.kind !== "restart" ? interdites : lancables).push(intervention(run, plan, actifs.get(run.id)));
  }
  const gestes = liste(it.safe).filter((s) => texte(s.id)).map((s) => ({ id: s.id, nom: texte(s.title), modifie: s.kind === "change", question: texte(s.confirm), note: texte(s.about) }));
  const role = lancables.some((i) => !i.creneau) || gestes.some((g) => g.modifie) ? "infradash" : lancables.length ? "programme" : "toi";
  return { cle: it.key, titre: titre(it.title), sousTitre: texte(it.meta), machine: texte(it.host), lieu: nomMachine(it.host), domaine: texte(it.domain),
    urgence: ["now", "week", "later"].includes(it.urgency) ? it.urgency : "later", niveau: ["crit", "warn"].includes(it.level) ? it.level : "info",
    gain: nombre(it.gain) || 0, effort: texte(it.effort).replace("eleve", "élevé"), pourquoi: texte(it.why), constats: textes(it.facts),
    etapes: liste(it.steps).map((s) => ({ texte: texte(s.text), commande: texte(s.cmd) })), interventions: lancables, gestes, role,
    bloque: interdites.length ? RAISON_SANS_MAJ : texte(it.blocked), page: texte(it.page), membres: textes(it.members), statut: texte(it.status), statutTexte: texte(it.status_label), depuis: nombre(it.first_seen) };
}

function creneau(e, moteur) {
  const enCours = e.status === "en cours", run = enCours && moteur.status === "en_cours" ? moteur : {};
  const etapes = liste(run.steps).map((s) => ({ titre: texte(s.text), etat: texte(s.status), duree: nombre(s.dur), depuis: nombre(s.t0) }));
  return { id: e.id, intervention: texte(e.item_id), titre: titre(e.title), machine: texte(e.host), lieu: nomMachine(e.host), debut: nombre(e.start), fini: nombre(objet(e.result).finished) ?? nombre(e.end) ?? nombre(e.start),
    etat: texte(e.status), auto: e.auto !== false, phase: texte(e.phase), phaseDepuis: nombre(e.phase_t), detail: texte(e.detail), contenu: textes(e.titles).map(titre),
    controles: liste(e.checks).map((c) => ({ ok: c.ok === true, texte: texte(c.text) })), commandes: liste(e.unit_status).map((u) => ({ titre: texte(u.title), etat: texte(u.status), duree: nombre(u.dur) })),
    etapes, sortie: texte(liste(run.steps).filter((s) => s.out).at(-1)?.out).split("\n").slice(-8).join("\n"), alertes: textes(e.warnings), exclues: nombre(e.n_skipped) || 0,
    deroule: liste(e.history).map((h) => ({ t: nombre(h.t), etat: texte(h.status) })), pilote: e.origin === "pilote" };
}

/* secondes écoulées depuis minuit, à Paris */
const heureParis = (t) => { const [h, m, s] = new Date(t * 1000).toLocaleTimeString("fr-FR", { timeZone: "Europe/Paris", hourCycle: "h23" }).split(":").map(Number); return h * 3600 + m * 60 + s; };
const DEBUT_NUIT = 22 * 3600, DUREE_NUIT = 10 * 3600;   // 22 h à 8 h

/* la nuit en cours (avant 8 h du matin) ou celle qui vient : tâches lourdes seulement, comme l'accueil actuel */
function nuit(jobs, t) {
  const s = heureParis(t), debut = t - s + DEBUT_NUIT - (s < DEBUT_NUIT + DUREE_NUIT - JOUR_S ? JOUR_S : 0), fin = debut + DUREE_NUIT, heures = new Map();
  for (const j of liste(jobs)) {
    if (!j.enabled || !["backup", "stockage", "media", "maintenance"].includes(j.cat) || (nombre(j.per_day) || 0) > 30 || !Array.isArray(j.runs24)) continue;
    for (const r of j.runs24) if (r >= debut && r <= fin) { const l = heures.get(r) || { t: r, titres: [], machines: [] }; l.titres.push(titre(j.title)); if (!l.machines.includes(nomMachine(j.host))) l.machines.push(nomMachine(j.host)); heures.set(r, l); }
  }
  const lignes = [...heures.values()].sort((a, b) => a.t - b.t);
  return { debut, fin, taches: lignes.reduce((n, l) => n + l.titres.length, 0), lignes };
}

/* la commande est affichée telle que le serveur l'envoie : il en a déjà retiré les mots de passe (redact, dans infradash/model.py) */
const planifiee = (j) => ({
  id: texte(j.id), titre: titre(j.title) || "Tâche sans nom", detail: texte(j.desc), machine: texte(j.host), lieu: nomMachine(j.host), rythme: texte(j.human), cron: texte(j.schedule),
  prochaine: j.enabled ? nombre(j.next) : null, precedente: nombre(j.prev), active: j.enabled === true, sure: j.verified !== false, par: texte(j.user), source: texte(j.source), commande: texte(j.command),
});
const planning = (jobs) => liste(jobs).filter((j) => texte(j.id)).map(planifiee).sort((a, b) => b.active - a.active || (a.prochaine ?? Infinity) - (b.prochaine ?? Infinity) || a.titre.localeCompare(b.titre, "fr"));

export function travaux(slow, der, t) {
  const todo = objet(der.todo), agenda = objet(der.agenda), moteur = objet(der.remedy), caps = objet(agenda.caps);
  const maint = objet(slow.maint), plans = new Map(liste(maint.items).filter((i) => i.id).map((i) => [i.id, i]));
  const entrees = liste(agenda.entries).filter((e) => typeof e.id === "string" && e.status), actives = entrees.filter((e) => ACTIFS.includes(e.status));
  // l'agenda est publié dans la seconde, la file « À faire » toutes les 20 à 30 s : c'est l'agenda qui dit si un créneau existe
  const actifs = new Map(actives.map((e) => [e.item_id, e])), lire = (l) => liste(l).filter((i) => typeof i.key === "string").map((i) => tache(i, plans, actifs));
  return {
    execution: typeof caps.enabled === "boolean" ? caps.enabled : null, propose: Array.isArray(maint.items) && maint.pending !== true, essai: agenda.staging === true,
    taches: lire(todo.items), rangees: lire(todo.parked),
    pause: { n: nombre(objet(todo.counts).suspended) || 0, machines: textes(todo.suspended_hosts).map(nomMachine) },
    creneaux: actives.map((e) => creneau(e, moteur)).sort((a, b) => (a.etat === "en cours" ? 0 : 1) - (b.etat === "en cours" ? 0 : 1) || a.debut - b.debut),
    finis: entrees.filter((e) => !ACTIFS.includes(e.status) && e.status !== "annulé").map((e) => creneau(e, moteur)).filter((c) => c.fini !== null && t - c.fini < JOUR_S).sort((a, b) => b.fini - a.fini),
    nuit: nuit(objet(der.jobs).jobs, t), planning: planning(objet(der.jobs).jobs),
  };
}
