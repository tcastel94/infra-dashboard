/* InfraDash, nouvelle interface : le HTML des pages et des fiches, à partir du seul modèle (donnees.js).
   Fonctions pures : elles rendent du texte, ne touchent ni à la page ni au réseau. Tout texte venu de l'API passe par esc().
   Attributs lus par app.js : data-ouvre + data-id (ouvre une fiche), data-page (change de page), data-cable (allume un câble 3D). */
import { esc, nombre, duree, ic, borne } from "./outils.js";
import { debit } from "./donnees.js";

/* état d'une machine -> [mots affichés, couleur du voyant] */
const ETATS = { marche: ["en marche", "ok"], prevu: ["éteint, prévu", "off"], a_confirmer: ["à confirmer", "wn"], panne: ["ne répond pas", "cr"], inconnu: ["pas encore lu", "off"] };
export const DISQUE_PLEIN = 85;   // en %, au-delà le disque passe en ambre
const plein = (v) => v !== null && v >= DISQUE_PLEIN;
/* une machine peut tourner et porter un service en panne : c'est alors la panne qu'on montre */
const enPanne = (m, id) => m.etat.mot === "panne" && m.etat.machine === id;
const voyant = (m, id) => { const x = m.machines[id]; return enPanne(m, id) ? "cr" : x.etat === "marche" && plein(x.disque) ? "wn" : ETATS[x.etat][1]; };

/* phrase venue de l'API : neutralisée, et sans « : » rejeté seul au début d'une ligne */
const phrase = (s) => esc(s).replace(/ (?=[:;?!%])/g, "\u00a0");
/* chiffre qui défile à l'ouverture : app.js part de 0 jusqu'à data-n */
const compteur = (v, decimales = 0) => (v === null ? "–" : `<em data-n="${v}" data-d="${decimales}">${nombre(v, decimales)}</em>`);
const jauge = (v) => `<span class="jauge"><i style="--v:${v === null ? 0 : borne(v, 0, 100).toFixed(1)}"></i></span>`;
const mesure = (nom, v, unite, { decimales = 0, alerte = false, max = 100 } = {}) =>
  `<div class="mesure${alerte ? " alerte" : ""}"><span>${nom}</span><b>${compteur(v, decimales)}${v === null ? "" : unite}</b>${jauge(v === null ? null : (100 * v) / max)}</div>`;
const chiffre = (nom, v, unite, decimales = 0) => `<div><h3>${nom}</h3><p class="fig">${compteur(v, decimales)}<small>${unite}</small></p></div>`;
const enTete = (voyantClasse, titre, phrase) => `<header><span class="voyant ${voyantClasse}"></span><div><h2>${titre}</h2><p>${phrase}</p></div></header>`;
const detail = (ancre) => `<footer><a class="b2" href="/${ancre}">Voir le détail${ic("suite")}</a></footer>`;

/* ---------- accueil ----------
   La section « secours » ne se voit que sur téléphone sans 3D : là, ni la baie ni le menu de gauche ne donnent accès aux fiches. */
function ligneMachine(modele, id) {
  const m = modele.machines[id], marche = m.etat === "marche", surDisque = marche && plein(m.disque), v = surDisque ? m.disque : m.cpu;
  const mot = !marche ? ETATS[m.etat][0] : enPanne(modele, id) ? `<span class="cr">un service en panne</span>` : surDisque ? "disque presque plein" : "processeur";
  return `<button class="ml" data-ouvre="machine" data-id="${id}"><span><b>${m.nom}</b><small>${mot}</small></span>
    <span class="tank${surDisque ? " wn" : ""}"><i style="--v:${v === null ? 0 : borne(v, 0, 100).toFixed(1)}"></i></span><b class="v${surDisque ? " wn" : ""}">${v === null ? "–" : `${compteur(v)} %`}</b></button>`;
}

export function accueil(m) {
  const a = m.afaire, enAttente = (a.now || 0) + (a.week || 0) + (a.later || 0);
  return `<div class="lead" style="--i:0"><h1>${phrase(m.etat.titre)}</h1><p>${phrase(m.etat.phrase)}</p></div>
    <section class="card" style="--i:1"><h3>Tes machines</h3>${["nas", "homelab", "clawhost"].map((id) => ligneMachine(m, id)).join("")}</section>
    <section class="card trio" style="--i:2">${chiffre("Test descendant", m.reseau.down, "Mb/s")}${chiffre("Test montant", m.reseau.up, "Mb/s")}${chiffre("Latence", m.reseau.ping, "ms", 1)}</section>
    <section class="card" style="--i:3"><div class="trio">${chiffre("À faire maintenant", a.now, "")}${chiffre("Cette semaine", a.week, "")}${chiffre("Quand tu veux", a.later, "")}</div>
    <footer><a class="b2" href="/#today">${enAttente ? "Voir la liste" : "Ouvrir l'interface actuelle"}${ic("suite")}</a></footer></section>
    <section class="card mini secours" style="--i:4"><h3>Dans la baie</h3>${dansLaBaie(m, [["note", ""]])}<p class="note">Vue fixe : la 3D n'est pas disponible. Recharge la page pour la retrouver.</p></section>`;
}

/* ---------- pages livrées plus tard ---------- */
const PAGES_A_VENIR = {
  machines: ["Machines", "Disques, conteneurs et sauvegardes arrivent bientôt ici. Tu peux déjà cliquer sur un disque dans la baie.", "/#machines"],
  reseau: ["Réseau", "Les flux animés et les appareils de la maison arrivent bientôt ici.", "/#flows"],
  historique: ["Historique", "Les courbes, ta note jour par jour et le journal arrivent bientôt ici.", "/#journal"],
};
export function page(nom, m) {
  if (nom === "aujourdhui") return accueil(m);
  const [titre, phrase, lien] = PAGES_A_VENIR[nom];
  const extra = nom === "historique" && m.note.globale !== null ? `<section class="card" style="--i:1">${notes(m)}</section>`
    : nom === "reseau" && m.ports.length ? `<section class="card" style="--i:1"><h3>Débit de chaque câble, en ce moment</h3>${prises(m)}</section>`
    : nom === "machines" && m.disques.length ? `<section class="card defile" style="--i:1"><h3>Disques du NAS</h3><ul class="prises disques">${m.disques.map((d, i) => `<li><button data-ouvre="disque" data-id="${i}"><span>${esc(d.nom)}</span><u style="--v:${d.pct === null ? 0 : d.pct.toFixed(1)}" class="${plein(d.pct) ? "wn" : ""}"></u><b>${d.pct === null ? "–" : nombre(d.pct, 0, " %")}</b></button></li>`).join("")}</ul></section>` : "";
  return `<div class="lead" style="--i:0"><h1>${titre}</h1><p>${phrase}</p></div>${extra}<div class="suite" style="--i:2"><a class="b2" href="${lien}">Ouvrir dans l'interface actuelle${ic("suite")}</a></div>`;
}

/* ---------- morceaux partagés ---------- */
function prises(m) {
  const actifs = m.ports.filter((p) => p.actif).sort((a, b) => (b.mbps ?? -1) - (a.mbps ?? -1)), max = Math.max(...actifs.map((p) => p.mbps ?? 0), 0.001);
  return `<ul class="prises">${actifs.map((p) => `<li data-cable="${Number(p.n)}"><span>${esc(p.nom)}</span><small>port ${Number(p.n)}</small><u style="--v:${((100 * (p.mbps ?? 0)) / max).toFixed(1)}"></u><b>${debit(p.mbps)}</b></li>`).join("")}</ul>`;
}
const notes = (m) => `<h3>Ta note, par domaine</h3><ul class="prises notes">${m.note.categories.map((c) => `<li><span>${c.nom}</span><u class="${c.note !== null && c.note < 75 ? "wn" : ""}" style="--v:${c.note === null ? 0 : c.note.toFixed(1)}"></u><b>${nombre(c.note, 0)}</b></li>`).join("")}</ul>`;
const portDe = (m, bout) => m.ports.find((p) => p.actif && p.bout === bout);

/* ---------- fiches ---------- */
const SWITCH = { lu: "ok", muet: "wn", absent: "off" };   // état du switch -> couleur du voyant
const JOUR = { bleu: "bleu", blanc: "blanc", rouge: "rouge", inconnu: "inconnu" };
/* objets de la baie sans mesure : décor, avec un nom au survol */
const DECOR = { brassage: ["Panneau de brassage", "24 prises"], reserve: ["Switch de réserve", "pas branché"] };

const FICHES = {
  machine(m, id) {
    const x = m.machines[id]; if (!x) return "";
    const marche = x.etat === "marche", c = x.conteneurs;
    const faits = marche ? [["Allumé depuis", duree(x.uptime_s)], c ? ["Conteneurs", `${c.actifs} actifs sur ${c.total}`] : null].filter(Boolean) : [];
    return enTete(voyant(m, id), x.nom, marche ? (enPanne(m, id) ? `En marche, mais : ${esc(m.etat.titre)}. ${esc(m.etat.phrase)}` : "En marche.") : `${ETATS[x.etat][0]}. ${esc(x.texte)}`)
      + `<div class="mesures">${mesure("Processeur", x.cpu, " %")}${mesure("Mémoire", x.mem, " %")}${mesure("Disque", x.disque, " %", { alerte: plein(x.disque) })}${mesure("Température", x.temp, " °C")}</div>`
      + (faits.length ? `<dl>${faits.map(([k, v]) => `<div><dt>${k}</dt><dd>${v}</dd></div>`).join("")}</dl>` : "") + detail("#machines");
  },
  disque(m, id) {
    const d = m.disques[id]; if (!d) return "";
    return enTete(d.defaut ? "cr" : plein(d.pct) ? "wn" : m.machines.nas.etat === "marche" ? "ok" : "off", esc(d.nom),
      `${nombre(d.to, 1)} To, dans le NAS.${d.role === "parite" ? " Il protège tous les autres." : ""}${d.defaut ? " Unraid le signale en défaut." : ""}`)
      + `<div class="mesures deux">${d.role === "parite" ? "" : mesure("Rempli", d.pct, " %", { alerte: plein(d.pct) })}${mesure("Température", d.temp, " °C", { max: 60 })}</div>`
      + (d.temp === null && m.machines.nas.etat === "marche" ? `<p class="note">Disque en veille : pas de température.</p>` : "") + detail("#storage");
  },
  switch(m) {
    const actifs = m.ports.filter((p) => p.actif).length;
    return enTete(SWITCH[m.etatSwitch], "Switch", m.etatSwitch === "lu" ? `${actifs} ports sur ${m.ports.length} branchés.` : m.etatSwitch === "muet" ? "Il ne répond plus : derniers branchements connus, débits inconnus." : "Pas de mesure : le switch ne répond pas, ou n'est pas configuré.") + prises(m) + detail("#lan");
  },
  port(m, bout) {
    const p = portDe(m, bout); if (!p) return "";
    return enTete("ok", esc(p.nom), `Branché sur le port ${Number(p.n)} du switch.`) + `<div class="mesures un"><div class="mesure"><span>Débit en ce moment</span><b>${debit(p.mbps)}</b></div></div>` + detail("#lan");
  },
  routeur(m) {
    const p = portDe(m, "routeur"), r = m.reseau;
    return enTete(r.ping === null ? "off" : "ok", "Routeur", "Tout Internet passe par lui.")
      + `<div class="mesures trois"><div class="mesure"><span>Test descendant</span><b>${compteur(r.down)}${r.down === null ? "" : " Mb/s"}</b></div><div class="mesure"><span>Test montant</span><b>${compteur(r.up)}${r.up === null ? "" : " Mb/s"}</b></div><div class="mesure"><span>Latence</span><b>${compteur(r.ping, 1)}${r.ping === null ? "" : " ms"}</b></div></div>`
      + `<p class="note">Débits mesurés au dernier test, pas le trafic du moment.${p ? ` Vers le switch en ce moment : ${debit(p.mbps)}.` : ""}</p>` + detail("#network");
  },
  onduleur(m) {
    const o = m.onduleur;
    return enTete(o.secteur === null ? "off" : o.secteur ? "ok" : "cr", "Onduleur", o.secteur === null ? (o.statut ? `État non confirmé : l'onduleur annonce « ${esc(o.statut)} ».` : "Pas de mesure : c'est le NAS qui le lit.") : o.secteur ? "Sur secteur." : "Sur batterie : le courant est coupé.")
      + `<div class="mesures deux">${mesure("Batterie", o.batterie, " %")}${mesure("Autonomie", o.minutes, " min", { max: 120 })}</div>` + detail("#storage");
  },
  tempo(m) {
    const t = m.tempo, p = portDe(m, "tempo");
    return enTete(t.joignable ? "ok" : "wn", "tempo-pi", t.joignable ? "Il éteint le NAS et clawhost les jours rouges." : "Il ne répond pas : la couleur du jour n'est pas sûre.")
      + `<div class="mesures deux"><div class="mesure"><span>Aujourd'hui</span><b><i class="carre ${JOUR[t.jour]}"></i>${t.jour}</b></div><div class="mesure"><span>Demain</span><b><i class="carre ${JOUR[t.demain]}"></i>${t.demain}</b></div></div>`
      + (p ? `<p class="note">Port ${Number(p.n)} du switch, ${debit(p.mbps)}.</p>` : "") + detail("#today");
  },
  note(m) {
    return enTete(m.note.globale === null ? "off" : "ok", `${nombre(m.note.globale, 0)} sur 100`, m.note.lettre ? `Note ${esc(m.note.lettre)}, calculée par InfraDash.` : "Pas encore calculée.") + notes(m) + detail("#scores");
  },
  decor(m, id) { return DECOR[id] ? enTete("off", DECOR[id][0], `${DECOR[id][1]}.`) : ""; },
};
/* HTML d'une fiche ; chaîne vide si l'élément n'existe pas (ou plus) */
export const fiche = (m, genre, id) => (Object.hasOwn(FICHES, genre) ? FICHES[genre](m, id) : "");

/* nom et valeur courte d'un élément : étiquette au survol de la baie, et liste du menu */
export function etiquette(m, genre, id) {
  if (genre === "machine") { const x = m.machines[id]; return [x.nom, x.etat === "marche" ? (plein(x.disque) ? `disque ${nombre(x.disque, 0, " %")}` : nombre(x.cpu, 0, " %")) : ETATS[x.etat][0]]; }
  if (genre === "disque") { const d = m.disques[id]; return d ? [d.nom, d.role === "parite" ? "protège les autres" : d.pct === null ? "–" : `${nombre(d.pct, 0, " %")} rempli`] : ["Disque", "–"]; }
  if (genre === "port") { const p = portDe(m, id); return p ? [p.nom, debit(p.mbps)] : [id === "ha" ? "Home Assistant" : "Appareil", "–"]; }
  if (genre === "switch") { const p = portDe(m, "routeur"); return ["Switch", p ? debit(p.mbps) : "–"]; }
  if (genre === "routeur") return ["Routeur", nombre(m.reseau.ping, 1, " ms")];
  if (genre === "tempo") return ["tempo-pi", m.tempo.jour === "inconnu" ? "–" : `jour ${m.tempo.jour}`];
  if (genre === "onduleur") return ["Onduleur", nombre(m.onduleur.minutes, 0, " min")];
  if (genre === "note") return ["Note générale", nombre(m.note.globale, 0, " sur 100")];
  return DECOR[id] || ["", ""];
}

/* liste « Dans la baie » du menu ; enPlus : éléments ajoutés à la fin */
export function dansLaBaie(m, enPlus = []) {
  const x = [["machine", "nas"], ["machine", "homelab"], ["machine", "clawhost"], ...(portDe(m, "ha") ? [["port", "ha"]] : []), ["tempo", ""], ["switch", ""], ["routeur", ""], ["onduleur", ""], ...enPlus];
  const couleur = (g, id) => (g === "machine" ? voyant(m, id) : g === "tempo" ? (m.tempo.joignable ? "ok" : "wn") : g === "onduleur" ? (m.onduleur.secteur === null ? "off" : m.onduleur.secteur ? "ok" : "cr")
    : g === "routeur" ? (m.reseau.ping === null ? "off" : "ok") : g === "switch" ? SWITCH[m.etatSwitch] : "ok");
  return x.map(([g, id]) => { const [nom, v] = etiquette(m, g, id); return `<button data-ouvre="${g}" data-id="${id}"><i class="point ${couleur(g, id)}"></i><span>${esc(nom)}</span><small>${esc(v)}</small></button>`; }).join("");
}

/* pastille Tempo du menu */
export function tempo(m) {
  const { jour, demain } = m.tempo;
  return `<i class="carre ${JOUR[jour]}"></i><i class="carre ${JOUR[demain]}"></i><span>${jour === "inconnu" ? "Tempo inconnu" : `${jour.charAt(0).toUpperCase()}${jour.slice(1)}, demain ${demain === "inconnu" ? "à venir" : demain}`}</span>`;
}
