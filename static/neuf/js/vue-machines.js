/* InfraDash, nouvelle interface : la page Machines et ses fiches (machine, disque, conteneur, sauvegarde, onduleur, tâches planifiées).
   Fonctions pures : du modèle vers du HTML. ui : ce que l'utilisateur a réglé sur la page (recherche, filtre, liste dépliée), voir app.js ;
   les commandes qui le changent portent data-regle + data-val (bouton) ou data-cherche (champ). */
import { esc, nombre, duree, octets, quand, ic } from "./outils.js";
import { debit } from "./donnees.js";
import { MACHINES } from "./travaux.js";
import { courbe } from "./courbes.js";
import { ETATS, plein, enPanne, voyant, phrase, mesure, enTete, ligneMachine } from "./morceaux.js";
import { avecQui } from "./vue-reseau.js";
import { ligne, ligneTache, ligneCreneau, lignePlanning, commande, geste, faits } from "./vue-aujourdhui.js";

const COURTE = 5;   // conteneurs montrés avant « Voir tout »
const sansAccent = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
const pluriel = (n, mot) => `${n} ${mot}${n > 1 ? "s" : ""}`;
const ETAT_CT = { malade: ["Contrôle de santé en échec", "cr"], demarre: ["Démarre", ""], marche: ["En marche", ""], arrete: ["Arrêté", "gris"] };
/* « Up 5 days (healthy) » -> « 5 jours » : Docker ne parle qu'anglais */
const UNITES = { second: "s", minute: "min", hour: "h", day: "jours", week: "semaines", month: "mois", year: "ans" };
const depuis = (s) => { const x = s.match(/(\d+|an?|less than a) (second|minute|hour|day|week|month|year)s?/i); return x ? `${/^\d/.test(x[1]) ? x[1] : 1} ${x[1] === "1" || !/^\d/.test(x[1]) ? UNITES[x[2].toLowerCase()].replace(/(jour|semaine|an)s$/, "$1") : UNITES[x[2].toLowerCase()]}` : ""; };

/* ---------- lignes ---------- */
const ligneConteneur = (c) => ligne("conteneur", c.id, ic("conteneur"), ETAT_CT[c.etat][1], c.nom, c.etat === "marche" ? [c.lieu, c.description].filter(Boolean).join(", ") : `${ETAT_CT[c.etat][0]}, ${c.lieu}`, c.mem === null ? "" : `<em class="val">${octets(c.mem)}</em>`);
const ligneSauvegarde = (s, t) => ligne("sauvegarde", s.id, ic(s.niveau === "ok" ? "ok" : "alerte"), s.niveau === "ok" ? "vert" : s.niveau, s.nom, s.niveau === "ok" ? (s.derniere === null ? "" : `Faite ${quand(s.derniere, t)}`) : s.probleme || "À vérifier", s.taille === null ? "" : `<em class="val">${octets(s.taille)}</em>`);
/* une baie de la tour : P1, P2 (parités), 1 à n (données), puis les caches */
const baieDisque = (d, i) => `<button data-ouvre="disque" data-id="${i}" class="${d.defaut ? "cr" : d.role === "parite" ? "parite" : plein(d.pct) ? "wn" : ""}" aria-label="${esc(d.nom)}, ${d.defaut ? "en défaut" : d.role === "parite" ? "protège les autres" : d.pct === null ? "pas de mesure" : `rempli à ${nombre(d.pct, 0)} %`}">
  <i style="--v:${d.pct === null ? 0 : d.pct.toFixed(1)}"></i><b>${d.defaut ? "!" : d.role === "parite" ? nombre(d.to, 0) : nombre(d.pct, 0)}<small>${d.defaut ? "" : d.role === "parite" ? " To" : d.pct === null ? "" : " %"}</small></b><small>${d.role === "parite" ? d.nom.replace("Parité ", "P") : d.role === "donnees" ? d.nom.replace("Disque ", "") : esc(d.nom)}</small></button>`;
export const segments = (cle, actuel, choix, nom) => `<div class="segments" role="group" aria-label="${nom}">${choix.map(([v, mot]) => `<button data-regle="${cle}" data-val="${v}" aria-pressed="${actuel === v}">${mot}</button>`).join("")}</div>`;

/* ---------- la page ---------- */
function carteConteneurs(m, ui) {
  const tous = m.parc.conteneurs, q = sansAccent(ui["ct.q"] || "").trim(), h = ui["ct.h"] || "", presentes = Object.keys(MACHINES).filter((x) => tous.some((c) => c.machine === x));
  if (!tous.length) return "";
  const vus = tous.filter((c) => (!h || c.machine === h) && (!q || sansAccent([c.nom, c.description, c.image, c.projet].join(" ")).includes(q))), l = q || ui["ct.tout"] ? vus : vus.slice(0, COURTE);
  return `<section class="card" style="--i:3"><h3>Conteneurs</h3><div class="outils"><label class="champ petit">${ic("cherche")}<input type="search" data-cherche="ct.q" value="${esc(ui["ct.q"] || "")}" placeholder="Chercher" aria-label="Chercher un conteneur"></label>
    ${presentes.length > 1 ? segments("ct.h", h, [["", "Tous"], ...presentes.map((x) => [x, MACHINES[x]])], "Machine") : ""}</div>
    ${l.length ? `<div class="lignes">${l.map(ligneConteneur).join("")}</div>` : `<p class="note">Aucun conteneur ne correspond.</p>`}
    ${!q && vus.length > COURTE ? `<footer><button class="b2" data-regle="ct.tout" data-val="${ui["ct.tout"] ? "" : "1"}">${ui["ct.tout"] ? "Réduire la liste" : `Voir les ${vus.length}`}</button></footer>` : ""}</section>`;
}
function phraseArray(m) {
  const a = m.parc.array; if (!a) return "";
  if (!a.demarre) return `<p class="note wn">Les disques ne sont pas démarrés : déverrouille l'array dans Unraid.</p>`;
  return a.controle ? `<p class="note">Contrôle de parité en cours, ${nombre(a.controle.pct, 0)}\u00a0%${a.controle.reste === null ? "" : `, encore ${duree(a.controle.reste)}`}.</p><div class="tank fine"><i style="--v:${a.controle.pct.toFixed(1)}"></i></div>` : "";
}
export function machines(m, ui = {}) {
  const p = m.parc, malades = p.conteneurs.filter((c) => c.etat === "malade").length, retard = p.sauvegardes.filter((s) => s.niveau !== "ok").length, actifs = p.conteneurs.filter((c) => c.etat !== "arrete").length, eteintes = Object.values(m.machines).filter((x) => x.etat === "prevu");
  const dits = [malades ? `${pluriel(malades, "conteneur")} en mauvaise santé` : "", retard ? `${pluriel(retard, "sauvegarde")} à vérifier` : ""].filter(Boolean);
  const mots = `${actifs ? `${pluriel(actifs, "conteneur")} en marche.` : "Pas de conteneur lu."}${eteintes.length ? ` ${eteintes.map((x) => x.nom).join(" et ")} éteint${eteintes.length > 1 ? "s" : ""}, prévu.` : ""}${dits.length ? ` ${dits.join(", ")}.` : ""}`;
  return `<div class="lead" style="--i:0"><h1>Machines</h1><p>${mots}</p></div>`
    + `<section class="card" style="--i:1">${Object.keys(MACHINES).map((id) => ligneMachine(m, id)).join("")}</section>`
    + (m.disques.length ? `<section class="card" style="--i:2"><h3>Disques du NAS</h3><div class="baies">${m.disques.map(baieDisque).join("")}</div>${phraseArray(m)}</section>` : "")
    + carteConteneurs(m, ui)
    + (p.sauvegardes.length ? `<section class="card" style="--i:4"><h3>Sauvegardes</h3><div class="lignes">${p.sauvegardes.map((s) => ligneSauvegarde(s, m.t)).join("")}</div></section>` : "")
    + (m.travaux.planning.length ? `<section class="card" style="--i:5"><div class="lignes">${lignePlanning(m)}</div></section>` : "");
}

/* ---------- fiches ---------- */
const gestes = (m, ids) => ids.map((id) => m.parc.gestes.get(id)).filter(Boolean).map(geste).join("");
const titre = (mot, html) => (html ? `<h3>${mot}</h3>${html}` : "");
const lignes = (l) => (l.length ? `<div class="lignes">${l.join("")}</div>` : "");

function ficheMachine(m, id) {
  const x = m.machines[id]; if (!x) return "";
  const marche = x.etat === "marche", c = x.conteneurs, siens = m.parc.conteneurs.filter((k) => k.machine === id), g = id === "nas" ? m.parc.gpu : null;
  const taches = m.travaux.taches.filter((k) => k.machine === id && k.role === "infradash").map(ligneTache), creneaux = m.travaux.creneaux.filter((k) => k.machine === id).map((k) => ligneCreneau(k, m.t));
  const details = marche ? [["Allumé depuis", duree(x.uptime_s)], c ? ["Conteneurs", `${c.actifs} actifs sur ${c.total}`] : null, g ? ["Carte graphique", `${esc(g.nom)}, ${nombre(g.charge, 0, " %")}, ${nombre(g.temp, 0, " °C")}`] : null, ...m.parc.systeme[id].map(([k, v]) => [k, phrase(v)])].filter(Boolean) : [];
  const parts = m.parc.partitions[id];
  return enTete(voyant(m, id), x.nom, marche ? (enPanne(m, id) ? `En marche, mais : ${esc(m.etat.titre)}. ${esc(m.etat.phrase)}` : "En marche.") : `${ETATS[x.etat][0]}. ${esc(x.texte)}`)
    + `<div class="mesures">${mesure("Processeur", x.cpu, " %")}${mesure("Mémoire", x.mem, " %")}${mesure("Disque", x.disque, " %", { alerte: plein(x.disque) })}${mesure("Température", x.temp, " °C")}</div>`
    + courbe(`cpu|${id}|24h`) + courbe(`reseau|${id}|24h`) + (marche ? avecQui(m, id) : "")
    + titre("Ce qu'InfraDash peut faire", lignes([...creneaux, ...taches]))
    + titre("Les plus gros conteneurs", lignes(siens.filter((k) => k.mem !== null).sort((a, b) => b.mem - a.mem).slice(0, 4).map(ligneConteneur)))
    + (details.length || parts.length ? `<details class="bloc" data-garde="systeme:${id}"><summary>Système et espaces de stockage</summary>${details.length ? faits(details) : ""}${parts.length ? `<ul class="prises disques">${parts.map((k) => `<li><div class="part"><span>${esc(k.nom)}</span><u style="--v:${(k.pct ?? 0).toFixed(1)}" class="${plein(k.pct) ? "wn" : ""}"></u><b>${nombre(k.pct, 0, " %")}</b></div></li>`).join("")}</ul>` : ""}</details>` : "");
}

function ficheDisque(m, id) {
  const d = m.disques[id]; if (!d) return "";
  const lu = m.machines.nas.etat === "marche", parite = d.role === "parite", a = m.parc.array;
  return enTete(d.defaut ? "cr" : plein(d.pct) ? "wn" : lu ? "ok" : "off", esc(d.nom), `${nombre(d.to, 1)} To, dans le NAS.${parite ? " Il protège tous les autres." : ""}${d.defaut ? " Unraid le signale en défaut." : ""}`)
    + `<div class="mesures ${parite ? "un" : "deux"}">${parite ? "" : mesure("Rempli", d.pct, " %", { alerte: plein(d.pct) })}${mesure("Température", d.temp, " °C", { max: 60 })}</div>`
    + (d.temp === null && lu ? `<p class="note">Disque en veille : pas de température.</p>` : "") + courbe(`disk_temp|nas|24h|${d.cle}`)
    + (parite ? phraseArray(m) + (a && !a.controle && a.dernier ? `<p class="note">Dernier contrôle de parité : ${quand(a.dernier, m.t)}${a.erreurs === null ? "" : a.erreurs ? `, ${a.erreurs} erreurs corrigées` : ", aucune erreur"}.</p>` : "") + gestes(m, ["parity-pause", "parity-resume"]) : "") + gestes(m, ["smart"]);
}

function ficheConteneur(m, id) {
  const c = m.parc.conteneurs.find((k) => k.id === id); if (!c) return "";
  const vit = c.etat !== "arrete", siennes = m.travaux.taches.filter((x) => x.machine === c.machine && (x.cle.split(":").includes(c.nom) || x.interventions.some((i) => i.contenu.some((k) => k.startsWith(`${c.nom} `) || k === c.nom))));
  const voisins = c.projet ? m.parc.conteneurs.filter((k) => k !== c && k.machine === c.machine && k.projet === c.projet) : [];
  return enTete({ malade: "cr", demarre: "wn", marche: "ok", arrete: "off" }[c.etat], esc(c.nom), `${ETAT_CT[c.etat][0]}, sur ${c.lieu}.${c.description ? ` ${phrase(c.description)}.` : ""}`)
    + (vit ? `<div class="mesures${c.recu === null ? " deux" : ""}">${mesure("Processeur", c.cpu, " %", { decimales: 1 })}<div class="mesure"><span>Mémoire</span><b>${octets(c.mem)}</b></div>${c.recu === null ? "" : `<div class="mesure"><span>Reçoit</span><b>${debit((c.recu * 8) / 1e6)}</b></div><div class="mesure"><span>Envoie</span><b>${debit((c.emis * 8) / 1e6)}</b></div>`}</div>` : "")
    + titre("Ce qu'il y a à faire", lignes(siennes.map(ligneTache)))
    + faits([["Allumé depuis", vit ? depuis(c.statut) : ""], ["Image", esc(c.image)], ["Projet", esc(c.projet)], ["Ports ouverts", c.ports.join(", ")]])
    + (vit && c.recu === null ? `<p class="note">Son trafic n'est pas mesuré : il partage le réseau de la machine.</p>` : "")
    + titre("Dans le même projet", lignes(voisins.map(ligneConteneur)));
}

function ficheSauvegarde(m, id) {
  const s = m.parc.sauvegardes.find((k) => k.id === id); if (!s) return "";
  const ecart = s.ecart === null || Math.abs(s.ecart) < 1 ? "" : `, ${s.ecart > 0 ? "+" : "−"}${nombre(Math.abs(s.ecart), 0)}\u00a0% par rapport à la précédente`;
  return enTete(s.niveau, phrase(s.nom), s.niveau === "ok" ? "Tout est à jour." : phrase(s.probleme || "À vérifier."))
    + `<div class="mesures deux"><div class="mesure"><span>Dernière</span><b>${s.derniere === null ? "–" : `il y a ${duree(Math.max(60, m.t - s.derniere))}`}</b></div><div class="mesure"><span>Taille</span><b>${octets(s.taille)}</b></div></div>`
    + faits([["Contenu", phrase(s.contenu)], ["Vers", phrase(s.destination)], ["Quand", phrase(s.horaire)], ["Comment", phrase(s.methode)], ["Faite", s.derniere === null ? "" : `${quand(s.derniere, m.t)}${ecart}`], ["Copies gardées", s.copies === null ? "" : `${s.copies}${s.total === null ? "" : `, ${octets(s.total)} en tout`}`]])
    + (s.id === "appdata" ? gestes(m, ["appdata"]) : "");
}

function ficheOnduleur(m) {
  const o = m.onduleur;
  return enTete(o.secteur === null ? "off" : o.secteur ? "ok" : "cr", "Onduleur", o.secteur === null ? (o.statut ? `État non confirmé : l'onduleur annonce « ${esc(o.statut)} ».` : "Pas de mesure : c'est le NAS qui le lit.") : o.secteur ? "Sur secteur." : "Sur batterie : le courant est coupé.")
    + `<div class="mesures deux">${mesure("Batterie", o.batterie, " %")}${mesure("Autonomie", o.minutes, " min", { max: 120 })}</div>` + gestes(m, ["ups", "shutdowns"]);
}

/* ---------- tâches planifiées ---------- */
const lignePlanifiee = (x, t) => ligne("planifiee", x.id, ic(x.active ? "attente" : "stop"), x.active ? "" : "gris", x.titre, [x.lieu, x.rythme].filter(Boolean).join(", "), x.prochaine === null ? "" : `<em class="val">${quand(x.prochaine, t)}</em>`);
function fichePlanning(m, id, ui = {}) {
  const tous = m.travaux.planning, q = sansAccent(ui["pl.q"] || "").trim(), h = ui["pl.h"] || "", presentes = Object.keys(MACHINES).filter((x) => tous.some((j) => j.machine === x)), actives = tous.filter((x) => x.active).length;
  const vus = tous.filter((x) => (!h || x.machine === h) && (!q || sansAccent([x.titre, x.detail, x.commande].join(" ")).includes(q)));
  return enTete("ok", "Tâches planifiées", tous.length ? `${pluriel(actives, "active")}${tous.length > actives ? `, ${pluriel(tous.length - actives, "désactivée")}` : ""}. La prochaine d'abord.` : "Aucune tâche lue pour l'instant.")
    + (tous.length ? `<div class="outils"><label class="champ petit">${ic("cherche")}<input type="search" data-cherche="pl.q" value="${esc(ui["pl.q"] || "")}" placeholder="Chercher" aria-label="Chercher une tâche planifiée"></label>${presentes.length > 1 ? segments("pl.h", h, [["", "Toutes"], ...presentes.map((x) => [x, MACHINES[x]])], "Machine") : ""}</div>` : "")
    + (vus.length || !tous.length ? lignes(vus.map((x) => lignePlanifiee(x, m.t))) : `<p class="note">Aucune tâche ne correspond.</p>`);
}
function fichePlanifiee(m, id) {
  const x = m.travaux.planning.find((k) => k.id === id); if (!x) return "";
  return enTete(x.active ? "ok" : "off", phrase(x.titre), x.active ? `Sur ${x.lieu}${x.rythme ? `, ${phrase(x.rythme)}` : ""}.` : `Désactivée, sur ${x.lieu}.`)
    + (x.detail ? `<p class="dire">${phrase(x.detail)}</p>` : "") + (x.sure ? "" : `<p class="note wn">Horaire lu dans une sauvegarde ou à l'installation, pas relu sur la machine : à confirmer.</p>`)
    + faits([["Prochaine", x.prochaine === null ? "–" : quand(x.prochaine, m.t)], ["Précédente", x.precedente === null ? "" : quand(x.precedente, m.t)], ["Cron", x.cron ? `<code>${esc(x.cron)}</code>` : ""], ["Lancée par", esc(x.par)], ["Définie dans", esc(x.source)]])
    + (x.commande ? `<h3>Commande</h3>${commande(x.commande)}` : "");
}

export const FICHES_MACHINES = { machine: ficheMachine, disque: ficheDisque, conteneur: ficheConteneur, sauvegarde: ficheSauvegarde, onduleur: ficheOnduleur, planning: fichePlanning, planifiee: fichePlanifiee };
