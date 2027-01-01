/* InfraDash, nouvelle interface : le HTML des pages et des fiches, à partir du seul modèle (donnees.js).
   Fonctions pures : elles rendent du texte, ne touchent ni à la page ni au réseau. Tout texte venu de l'API passe par esc().
   Attributs lus par app.js : data-ouvre + data-id (ouvre une fiche), data-page (change de page), data-cable (allume un câble 3D). */
import { esc, nombre, duree, ic } from "./outils.js";
import { debit } from "./donnees.js";
import { ETATS, SWITCH, JOUR, DECOR, plein, enPanne, voyant, compteur, mesure, enTete, prises, notes, portDe } from "./morceaux.js";
import { accueil, FICHES_TRAVAUX } from "./vue-aujourdhui.js";
export { etiquette, dansLaBaie, tempo } from "./morceaux.js";
export { accueil };

const detail = (ancre) => `<footer><a class="b2" href="/${ancre}">Voir le détail${ic("suite")}</a></footer>`;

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

/* ---------- fiches ---------- */
const FICHES = {
  ...FICHES_TRAVAUX,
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

/* objet de la baie que la caméra regarde quand une fiche est ouverte ; null : elle garde la vue de la page */
export function cible(m, [genre, id]) {
  const w = m.travaux, x = genre === "tache" ? w.taches.find((k) => k.cle === id) : genre === "creneau" ? [...w.creneaux, ...w.finis].find((k) => k.id === id) : null;
  if (x) return m.machines[x.machine] ? ["machine", x.machine] : null;
  return Object.hasOwn(FICHES_TRAVAUX, genre) ? null : [genre, id];
}
