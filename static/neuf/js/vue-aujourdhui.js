/* InfraDash, nouvelle interface : la page Aujourd'hui et ses fiches (une tâche, un créneau, la nuit).
   C'est ici que l'on agit. Rien de nouveau côté serveur : les mêmes ordres que l'ancienne interface, la même phrase secrète, le même
   moteur (maint.py, agenda.py, remedy.py). Une fiche dit toujours, avant le bouton : ce qui est coupé, combien de temps, et le retour arrière.
   Fonctions pures (elles rendent du HTML). Les clics sont traités par gestes.js, qui lit ces attributs :
     data-lance (formulaire : une action), data-lots (formulaire : plusieurs), data-geste, data-statut, data-annule, data-copie.
   data-garde : bloc laissé tel quel par la mise à jour toutes les 2 s, sinon une phrase secrète en cours de frappe serait effacée. */
import { esc, nombre, minutes, heure, quand, ic, borne } from "./outils.js";
import { phrase, enTete, dansLaBaie, adresse } from "./morceaux.js";

const LIGNES = 4;   // tâches montrées sur la page ; le reste est dans la liste
const majuscule = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const faisables = (m) => m.travaux.taches.filter((x) => x.role === "infradash"), aLaMain = (m) => m.travaux.taches.filter((x) => x.role === "toi");
/* actions que « Tout programmer » peut prendre : un créneau proposé, et aucun déjà validé */
const programmables = (m) => faisables(m).flatMap((x) => x.interventions.filter((i) => !i.creneau && i.creneaux.length).map((i) => ({ tache: x, i, debut: i.creneaux[0].debut })));
const ET = new Intl.ListFormat("fr", { type: "conjunction" });

/* ---------- lignes ---------- */
export const ligne = (ouvre, id, icone, classe, titre, sous, bout = ic("suite", "va")) =>
  `<button class="ligne" data-ouvre="${ouvre}" data-id="${esc(id)}"><span class="badge ${classe}">${icone}</span><span class="tt"><b>${phrase(titre)}</b><small>${phrase(sous)}</small></span>${bout}</button>`;
const iconeTache = (x) => (x.role === "toi" ? "main" : x.role === "programme" ? "nuit" : x.interventions.some((i) => !i.creneau && i.retour.startsWith("Rien à défaire")) ? "relance" : x.interventions.length ? "maj" : "reglage");
export function ligneTache(x) {
  const duree = x.interventions.reduce((n, i) => n + (i.minutes || 0), 0);
  const sous = x.role === "toi" ? [x.lieu, x.bloque || (x.effort ? `effort ${x.effort}` : "")] : [x.lieu, duree ? `environ ${minutes(duree)}` : x.interventions.length ? "" : "réglage immédiat"];
  return ligne("tache", x.cle, ic(iconeTache(x)), x.urgence === "now" ? "cr" : x.role === "toi" ? "gris" : "", x.titre, sous.filter(Boolean).join(", "),
    x.role === "toi" && x.gain ? `<em class="gain">+${nombre(x.gain, 1)}</em>` : undefined);
}

/* état d'un créneau -> [mots, couleur du voyant] ; « fait » n'est écrit que si le serveur a relu la machine */
const ETAT_CRENEAU = { "planifié": ["Programmé", "ok"], "en cours": ["En cours", "ok"], fait: ["Fait et vérifié", "ok"], "échec": ["Échec", "cr"], "à confirmer": ["À confirmer", "wn"],
  "reporté": ["Reporté, rien n'a été lancé", "wn"], "périmé": ["Périmé, rien n'a été lancé", "wn"], "simulé": ["Simulé, rien n'a été lancé", "off"], "rappel envoyé": ["Rappel envoyé", "off"], "annulé": ["Annulé", "off"] };
const etatCreneau = (c) => ETAT_CRENEAU[c.etat] || [majuscule(c.etat), "off"];
export function ligneCreneau(c, t) {
  const [mot, v] = etatCreneau(c), cours = c.etat === "en cours";
  return ligne("creneau", c.id, cours ? '<i class="roue"></i>' : ic(c.etat === "planifié" ? "nuit" : v === "ok" ? "ok" : "alerte"), cours || c.etat === "planifié" ? "" : v === "ok" ? "vert" : v === "off" ? "gris" : v,
    c.titre, c.etat === "planifié" ? `${majuscule(quand(c.debut, t))}, ${c.lieu}` : `${mot}, ${c.lieu}${cours ? "" : `, ${quand(c.fini, t)}`}`);
}

/* ---------- la nuit, en arc de cercle : 22 h à gauche, 8 h à droite ---------- */
function arc(m) {
  const { debut, fin, lignes } = m.travaux.nuit, L = 400, H = 132, B = H - 26;   // B : hauteur des extrémités de l'arc
  const at = (t) => { const k = borne((t - debut) / (fin - debut), 0, 1), u = 1 - k; return [(u * u * 20 + 2 * u * k * (L / 2) + k * k * (L - 20)).toFixed(1), (u * u * B + 2 * u * k * -78 + k * k * B).toFixed(1)]; };
  const mots = [22, 0, 2, 4, 6, 8].map((h, i) => { const [x] = at(debut + i * 7200); return `<text x="${x}" y="${H - 6}" text-anchor="middle">${String(h).padStart(2, "0")} h</text>`; }).join("");
  const points = lignes.map((l, i) => { const [x, y] = at(l.t); return `<circle class="pt" style="--i:${i}" cx="${x}" cy="${y}" r="${(4.5 + Math.min(l.titres.length, 5) * 1.5).toFixed(1)}"><title>${heure(l.t)} ${esc(l.titres.join(", "))}</title></circle>`; }).join("");
  const miens = m.travaux.creneaux.filter((c) => c.debut >= debut && c.debut <= fin).map((c) => { const [x, y] = at(c.debut); return `<circle class="mien" cx="${x}" cy="${y}" r="8"><title>${heure(c.debut)} ${esc(c.titre)}</title></circle>`; }).join("");
  const ici = m.t > debut && m.t < fin ? (() => { const [x, y] = at(m.t); return `<circle class="ici" cx="${x}" cy="${y}" r="4"/>`; })() : "";
  return `<svg class="arc" viewBox="0 0 ${L} ${H}" aria-hidden="true"><path d="M20 ${B}Q${L / 2} -78 ${L - 20} ${B}"/>${mots}${points}${miens}${ici}</svg>`;
}

/* ---------- la page ---------- */
/* enPlus : lignes venues d'ailleurs (rapport du matin, pilote), sous l'arc de la nuit */
export function accueil(m, enPlus = []) {
  const w = m.travaux, f = faisables(m), main = aLaMain(m).length, lots = programmables(m), suivis = [...w.creneaux, ...w.finis].slice(0, 4);
  const pause = w.pause.n ? `<p class="note">${w.pause.n} conseil${w.pause.n > 1 ? "s" : ""} en pause : ${esc(ET.format(w.pause.machines))} ${w.pause.machines.length > 1 ? "sont éteints" : "est éteint"}.</p>` : "";
  const boutons = [f.length > LIGNES ? `<button class="b2" data-ouvre="liste" data-id="">Voir les ${f.length}</button>` : "",
    lots.length > 1 && w.execution ? `<button class="b2" data-ouvre="lot" data-id="">${ic("nuit")}Tout programmer (${lots.length})</button>` : "",
    main ? `<button class="lien" data-ouvre="liste" data-id="">${main} à faire toi-même</button>` : ""].join("");
  const lu = w.execution !== null || w.taches.length > 0;   // tant que rien n'est lu, pas de « rien à faire » inventé
  return `<div class="lead" style="--i:0"><h1>${phrase(m.etat.titre)}</h1><p>${phrase(m.etat.phrase)}</p></div>`
    + (lu ? `<section class="card" style="--i:1"><h3>${f.length ? "InfraDash peut s'en charger" : w.propose ? "Rien à lancer en ce moment" : "Propositions pas encore calculées"}</h3>${f.length ? `<div class="lignes">${f.slice(0, LIGNES).map(ligneTache).join("")}</div>` : ""}${w.propose ? "" : `<p class="note">InfraDash vient de démarrer et analyse tes machines. ${f.length ? "D'autres propositions" : "Ses propositions"} s'afficheront ici toutes seules.</p>`}${pause}${boutons ? `<footer>${boutons}</footer>` : ""}</section>` : "")
    + (suivis.length ? `<section class="card" style="--i:2"><h3>${w.creneaux.length ? "Programmé" : "Terminé depuis 24 h"}</h3><div class="lignes">${suivis.map((c) => ligneCreneau(c, m.t)).join("")}</div></section>` : "")
    + (w.nuit.lignes.length || enPlus.length ? `<section class="card" style="--i:3">${w.nuit.lignes.length ? `<button class="nuit" data-ouvre="nuit" data-id=""><h3>${m.t >= w.nuit.debut ? "Cette nuit" : "La nuit prochaine"}, ${w.nuit.taches} tâche${w.nuit.taches > 1 ? "s" : ""} prévue${w.nuit.taches > 1 ? "s" : ""}</h3>${arc(m)}</button>` : ""}${enPlus.length ? `<div class="lignes">${enPlus.join("")}</div>` : ""}</section>` : "")
    + `<section class="card mini secours" style="--i:4"><h3>Dans la baie</h3>${dansLaBaie(m, [["note", ""]])}<p class="note">Vue fixe : la 3D n'est pas disponible. Recharge la page pour la retrouver.</p></section>`;
}

/* ---------- fiches ---------- */
export const faits = (paires) => `<dl>${paires.filter(([, v]) => v).map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>`;
export const commande = (c) => `<div class="code"><code>${esc(c)}</code><button type="button" data-copie aria-label="Copier la commande">${ic("copier")}</button></div>`;
export const entete = (icone, classe, titre, sous) => `<header><span class="badge grand ${classe}">${icone}</span><div><h2>${phrase(titre)}</h2><p>${phrase(sous)}</p></div></header>`;
export const phraseSecrete = (id) => `<label class="champ" for="${id}">${ic("cle")}<input id="${id}" name="phrase" type="password" autocomplete="off" required placeholder="Phrase secrète" aria-label="Phrase secrète"></label>`;
/* datetime-local ne connaît pas les fuseaux : la valeur est l'heure affichée par l'appareil (gestes.js la retraduit en horodatage) */
const retard = `<p class="dit" role="alert"></p>`;

/* Le bouton principal est le premier du formulaire : c'est lui que la touche Entrée déclenche. Urgent : tout de suite ; sinon : le créneau conseillé. */
function formulaire(x, i, t) {
  const [conseil, ...autres] = i.creneaux, urgent = x.urgence === "now" || !conseil;
  const tout = (classe) => `<button class="${classe}" name="quand" value="now">Lancer maintenant</button>`;
  const plan = (s, classe) => `<button class="${classe}" name="quand" value="${Math.round(s.debut)}">${ic("nuit")}${majuscule(quand(s.debut, t))}</button>`;
  return `<form class="lancer" data-lance="${esc(i.id)}" data-garde="lance:${esc(i.id)}:${i.creneaux.map((s) => s.debut).join()}">${phraseSecrete("phrase-secrete")}
    <div class="duo">${urgent ? tout("b1") + (conseil ? plan(conseil, "b2") : "") : plan(conseil, "b1") + tout("b2")}</div>${retard}
    ${conseil && conseil.raisons.length ? `<p class="note">${majuscule(quand(conseil.debut, t))} : ${phrase(conseil.raisons.map((r) => r.charAt(0).toLowerCase() + r.slice(1)).join(", "))}.</p>` : ""}
    <details><summary>Une autre heure</summary><div class="duo">${autres.map((s) => plan(s, "b2")).join("")}</div>
    <div class="duo"><label class="champ" for="autre-heure">${ic("attente")}<input id="autre-heure" name="autre" type="datetime-local" aria-label="Date et heure"></label><button class="b2" name="quand" value="autre">Programmer</button></div></details></form>`;
}
function blocIntervention(m, x, i, seule) {
  const c = i.creneau && m.travaux.creneaux.find((k) => k.id === i.creneau);
  return `<section class="bloc">${seule ? "" : `<h3>${phrase(i.titre)}</h3>`}${i.contenu.length > 1 ? `<ul class="puces">${i.contenu.map((k) => `<li>${phrase(k)}</li>`).join("")}</ul>` : ""}`
    + faits([["Coupure", phrase(majuscule(i.coupure || "non précisée"))], ["Durée", i.minutes === null ? "" : `environ ${minutes(i.minutes)}`], ["Si ça rate", phrase(i.retour)]])
    + i.notes.map((k) => `<p class="note">${phrase(k)}</p>`).join("")
    + (c ? `<div class="lignes">${ligneCreneau(c, m.t)}</div>` : m.travaux.execution ? formulaire(x, i, m.t)
      : `<p class="note wn">${m.travaux.execution === null ? "Lecture en cours." : "Ce serveur n'a pas le droit d'exécuter : aucune phrase secrète n'y est configurée. Les commandes sont plus bas."}</p>`) + "</section>";
}
export const geste = (g) => `<div class="bloc geste" data-garde="geste:${esc(g.id)}"><button class="b2" data-geste="${esc(g.id)}"${g.modifie ? ` data-question="${esc(g.question || "Confirmer ?")}"` : ""}>${ic(g.modifie ? "reglage" : "attente")}${phrase(g.nom)}</button>${g.note ? `<p class="note">${phrase(g.note)}</p>` : ""}<div class="sortie" role="status"></div></div>`;

const ROLE = { infradash: ["", "InfraDash peut s'en charger"], programme: ["", "Déjà programmé"], toi: ["gris", "À faire toi-même"] };
const rangement = (x) => `<footer>${x.statut ? `<span class="note">${phrase(x.statutTexte || "Mis de côté")}</span><button class="b2" data-statut="open" data-id="${esc(x.cle)}">Remettre dans la liste</button>`
  : `<button class="lien" data-statut="done" data-id="${esc(x.cle)}">C'est fait</button><button class="lien" data-statut="later" data-id="${esc(x.cle)}">Plus tard</button><button class="lien" data-statut="ignore" data-id="${esc(x.cle)}">Ignorer</button>`}</footer>`;

function ficheTache(m, cle) {
  const w = m.travaux, x = w.taches.find((k) => k.cle === cle) || w.rangees.find((k) => k.cle === cle); if (!x) return "";
  const [classe, role] = ROLE[x.role], commandes = x.etapes.filter((e) => e.commande), main = x.role === "toi" && !x.interventions.length;
  const sousTitre = x.interventions.some((i) => i.contenu.length > 1) ? "" : x.sousTitre;   // le contenu d'un lot est déjà listé plus bas
  const etapes = x.etapes.length ? `<ol class="etapes-texte">${x.etapes.map((e) => `<li>${phrase(e.texte)}${e.commande ? commande(e.commande) : ""}</li>`).join("")}</ol>` : "";
  return entete(ic(iconeTache(x)), x.urgence === "now" ? "cr" : classe, x.titre, `${x.lieu}. ${role}.`)
    + (x.pourquoi || sousTitre ? `<p class="dire">${phrase(x.pourquoi || sousTitre)}</p>` : "")
    + (x.constats.length ? `<ul class="puces">${x.constats.map((k) => `<li>${phrase(k)}</li>`).join("")}</ul>` : "")
    + (x.bloque ? `<p class="note wn">${main ? "Pas de bouton ici" : "Le reste n'a pas de bouton"} : ${phrase(x.bloque)}.</p>` : "")
    + x.interventions.map((i) => blocIntervention(m, x, i, x.interventions.length === 1)).join("")
    + x.gestes.map(geste).join("")
    + (main ? (etapes ? `<h3>Les étapes</h3>${etapes}` : "") : commandes.length ? `<details class="bloc"><summary>Commandes exactes</summary>${etapes}</details>` : "")
    + (x.role === "toi" && adresse(x.page) && x.page !== "#insights" ? `<p class="note"><a href="${adresse(x.page).lien}">Voir la page ${adresse(x.page).nom}</a></p>` : "")
    + rangement(x);
}

const MARQUE = { ok: "fait", "en_cours": "cours", "en cours": "cours", erreur: "rate", "échec": "rate" };
function ficheCreneau(m, id) {
  const c = [...m.travaux.creneaux, ...m.travaux.finis].find((k) => k.id === id); if (!c) return "";
  const [mot, v] = etatCreneau(c), cours = c.etat === "en cours", plan = c.etat === "planifié", etapes = cours && c.etapes.length ? c.etapes : plan ? [] : c.commandes;
  return enTete(v, phrase(c.titre), `${mot}${plan ? ` : ${quand(c.debut, m.t)}` : ""}. ${c.lieu}.`) + (cours ? '<div class="defilante"></div>' : "")
    + (c.detail && !plan ? `<p class="dire">${phrase(c.detail)}</p>` : "")
    + (c.contenu.length > 1 ? `<ul class="puces">${c.contenu.map((k) => `<li>${phrase(k)}</li>`).join("")}</ul>` : "")
    + (etapes.length ? `<ul class="pas">${etapes.map((e) => `<li class="${MARQUE[e.etat] || "attente"}"><i></i><span>${phrase(e.titre)}</span><small>${e.duree === null ? "" : `${nombre(e.duree, 0)} s`}</small></li>`).join("")}</ul>` : "")
    + (c.sortie ? `<pre>${esc(c.sortie)}</pre>` : "")
    + (c.controles.some((k) => !k.ok) ? `<h3>Ce qui a bloqué</h3><ul class="puces">${c.controles.filter((k) => !k.ok).map((k) => `<li>${phrase(k.texte)}</li>`).join("")}</ul>` : "")
    + c.alertes.map((k) => `<p class="note wn">${phrase(k)}</p>`).join("") + (c.exclues ? `<p class="note">${c.exclues} commande${c.exclues > 1 ? "s" : ""} laissée${c.exclues > 1 ? "s" : ""} de côté, trop risquée${c.exclues > 1 ? "s" : ""} pour partir sans toi.</p>` : "")
    + (c.pilote ? `<p class="note">Déposé par le pilote, au titre d'un mandat que tu as signé.</p>` : "")
    + (plan ? `<p class="note">${c.auto ? "InfraDash refait ses contrôles juste avant : si quelque chose cloche, il ne lance rien et te prévient." : "Simple rappel : rien ne sera lancé."}</p><footer data-garde="annule:${esc(c.id)}"><button class="b2" data-annule="${esc(c.id)}">${ic("fermer")}Annuler ce créneau</button>${retard}</footer>`
      : cours ? `<p class="note">Tu peux fermer, ça continue.</p>` : "");
}

/* « Tout programmer » : chaque action garde son propre créneau ; la phrase secrète n'est tapée qu'une fois, le serveur la vérifie à chaque envoi */
function ficheLot(m) {
  const l = programmables(m); if (!l.length || !m.travaux.execution) return "";
  return entete(ic("nuit"), "", "Tout programmer", "Chaque action part à son heure, l'une après l'autre.")
    + `<form class="lancer" data-lots data-garde="lots:${esc(l.map((k) => k.i.id + k.debut).join())}"><ul class="choix">${l.map(({ tache, i, debut }, n) =>
      `<li><label for="lot-${n}"><input id="lot-${n}" type="checkbox" name="lot" value="${esc(i.id)}" data-debut="${Math.round(debut)}" checked><span class="tt"><b>${phrase(i.titre || tache.titre)}</b><small>${majuscule(quand(debut, m.t))}, ${tache.lieu}${i.minutes === null ? "" : `, environ ${minutes(i.minutes)}`}</small></span><em class="dit-ligne"></em></label></li>`).join("")}</ul>
      ${phraseSecrete("phrase-lot")}<div class="duo"><button class="b1" name="quand" value="lots">${ic("nuit")}Programmer</button></div>${retard}</form><p class="note">Avant chaque action, InfraDash refait ses contrôles. Tu peux annuler un créneau tant qu'il n'a pas commencé.</p>`;
}

function ficheListe(m) {
  const w = m.travaux, f = faisables(m), p = w.taches.filter((x) => x.role === "programme"), main = aLaMain(m), groupe = (titre, l) => (l.length ? `<h3>${titre}</h3><div class="lignes">${l.map(ligneTache).join("")}</div>` : "");
  const urg = (u) => main.filter((x) => x.urgence === u);
  return entete(ic("main"), "gris", "À faire", w.taches.length ? `${main.length} à faire toi-même, ${f.length} qu'InfraDash peut lancer.` : "Rien pour l'instant.")
    + groupe("InfraDash peut s'en charger", f) + groupe("Déjà programmé", p) + groupe("Toi-même, maintenant", urg("now")) + groupe("Toi-même, cette semaine", urg("week")) + groupe("Toi-même, quand tu veux", urg("later")) + groupe("De côté", w.rangees)
    + (main.some((x) => x.gain) ? `<p class="note">À droite : les points gagnés sur ta note.</p>` : "");
}

/* la porte vers la liste complète, sur la page Machines et au pied de la fiche de la nuit ; la liste est dans vue-machines.js */
export const lignePlanning = (m) => { const n = m.travaux.planning.filter((x) => x.active).length; return ligne("planning", "", ic("attente"), "", "Toutes les tâches planifiées", `${n} active${n > 1 ? "s" : ""}, leurs horaires et leurs commandes`); };
function ficheNuit(m) {
  const n = m.travaux.nuit;
  return entete(ic("nuit"), "", m.t >= n.debut ? "Cette nuit" : "La nuit prochaine", n.taches ? `${n.taches} tâches entre 22 h et 8 h.` : "Aucune tâche connue entre 22 h et 8 h.")
    + `<ul class="horaire">${n.lignes.map((l) => `<li><b>${heure(l.t)}</b><span>${phrase(l.titres.join(", "))}</span><small>${esc(l.machines.join(", "))}</small></li>`).join("")}</ul>`
    + (m.travaux.planning.length ? `<div class="lignes">${lignePlanning(m)}</div>` : "");
}

export const FICHES_TRAVAUX = { tache: ficheTache, creneau: ficheCreneau, lot: ficheLot, liste: ficheListe, nuit: ficheNuit };

/* résultat d'un geste sans danger (actions.py) : phrase, puis tableau ou lignes */
export function resultat(r) {
  if (r.error) return `<p class="note wn">${phrase(r.error)}</p>`;
  const cellules = (l, b) => `<tr>${(Array.isArray(l) ? l : []).map((c) => `<${b}>${esc(c)}</${b}>`).join("")}</tr>`, t = r.table && Array.isArray(r.table.rows) ? r.table : null;
  return `<p class="dire ${r.level === "warn" || r.level === "crit" ? "wn" : ""}">${phrase(r.summary || "Terminé.")}</p>`
    + (Array.isArray(r.kv) && r.kv.length ? faits(r.kv.filter(Array.isArray).map(([k, v]) => [esc(k), esc(v)])) : "")
    + (t ? `<div class="tableau"><table>${t.head ? cellules(t.head, "th") : ""}${t.rows.slice(0, 40).map((l) => cellules(l, "td")).join("")}</table></div>` : "")
    + (Array.isArray(r.lines) && r.lines.length ? `<pre>${esc(r.lines.slice(0, 40).join("\n"))}</pre>` : "");
}
