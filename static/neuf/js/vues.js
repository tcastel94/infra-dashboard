/* InfraDash, nouvelle interface : le HTML des pages et des fiches, à partir du seul modèle (donnees.js).
   Fonctions pures : elles rendent du texte, ne touchent ni à la page ni au réseau. Tout texte venu de l'API passe par esc().
   Attributs lus par app.js : data-ouvre + data-id (ouvre une fiche), data-page (change de page), data-cable (allume un câble 3D). */
import { esc, ic } from "./outils.js";
import { debit } from "./donnees.js";
import { SWITCH, JOUR, DECOR, compteur, enTete, prises, portDe } from "./morceaux.js";
import { accueil, FICHES_TRAVAUX } from "./vue-aujourdhui.js";
import { machines, FICHES_MACHINES } from "./vue-machines.js";
import { pageHistorique, FICHES_HISTORIQUE } from "./vue-historique.js";
export { etiquette, dansLaBaie, tempo } from "./morceaux.js";
export { accueil };

/* ---------- page livrée plus tard ---------- */
const reseau = (m) => `<div class="lead" style="--i:0"><h1>Réseau</h1><p>Les flux animés et les appareils de la maison arrivent bientôt ici.</p></div>${m.ports.length ? `<section class="card" style="--i:1"><h3>Débit de chaque câble, en ce moment</h3>${prises(m)}</section>` : ""}
  <div class="suite" style="--i:2"><a class="b2" href="/#flows">Ouvrir dans l'interface actuelle${ic("suite")}</a></div>`;

/* HTML d'une page ; ui : ce que l'utilisateur a réglé dessus (recherche, filtres, durée), gardé par app.js */
const PAGES = { aujourdhui: accueil, machines, reseau, historique: pageHistorique };
export const page = (nom, m, ui = {}) => PAGES[nom](m, ui);

/* ---------- fiches ---------- */
const FICHES = {
  ...FICHES_TRAVAUX, ...FICHES_MACHINES, ...FICHES_HISTORIQUE,
  switch(m) {
    const actifs = m.ports.filter((p) => p.actif).length;
    return enTete(SWITCH[m.etatSwitch], "Switch", m.etatSwitch === "lu" ? `${actifs} ports sur ${m.ports.length} branchés.` : m.etatSwitch === "muet" ? "Il ne répond plus : derniers branchements connus, débits inconnus." : "Pas de mesure : le switch ne répond pas, ou n'est pas configuré.") + prises(m);
  },
  port(m, bout) {
    const p = portDe(m, bout); if (!p) return "";
    return enTete("ok", esc(p.nom), `Branché sur le port ${Number(p.n)} du switch.`) + `<div class="mesures un"><div class="mesure"><span>Débit en ce moment</span><b>${debit(p.mbps)}</b></div></div>`;
  },
  routeur(m) {
    const p = portDe(m, "routeur"), r = m.reseau;
    return enTete(r.ping === null ? "off" : "ok", "Routeur", "Tout Internet passe par lui.")
      + `<div class="mesures trois"><div class="mesure"><span>Test descendant</span><b>${compteur(r.down)}${r.down === null ? "" : " Mb/s"}</b></div><div class="mesure"><span>Test montant</span><b>${compteur(r.up)}${r.up === null ? "" : " Mb/s"}</b></div><div class="mesure"><span>Latence</span><b>${compteur(r.ping, 1)}${r.ping === null ? "" : " ms"}</b></div></div>`
      + `<p class="note">Débits mesurés au dernier test, pas le trafic du moment.${p ? ` Vers le switch en ce moment : ${debit(p.mbps)}.` : ""}</p>`;
  },
  tempo(m) {
    const t = m.tempo, p = portDe(m, "tempo");
    return enTete(t.joignable ? "ok" : "wn", "tempo-pi", t.joignable ? "Il éteint le NAS et clawhost les jours rouges." : "Il ne répond pas : la couleur du jour n'est pas sûre.")
      + `<div class="mesures deux"><div class="mesure"><span>Aujourd'hui</span><b><i class="carre ${JOUR[t.jour]}"></i>${t.jour}</b></div><div class="mesure"><span>Demain</span><b><i class="carre ${JOUR[t.demain]}"></i>${t.demain}</b></div></div>`
      + (p ? `<p class="note">Port ${Number(p.n)} du switch, ${debit(p.mbps)}.</p>` : "");
  },
  decor(m, id) { return DECOR[id] ? enTete("off", DECOR[id][0], `${DECOR[id][1]}.`) : ""; },
};
/* HTML d'une fiche ; chaîne vide si l'élément n'existe pas (ou plus) */
export const fiche = (m, genre, id) => (Object.hasOwn(FICHES, genre) ? FICHES[genre](m, id) : "");

const DANS_LA_BAIE = ["machine", "disque", "switch", "port", "routeur", "onduleur", "tempo", "note", "decor"];
/* objet de la baie que la caméra regarde quand une fiche est ouverte ; null : elle garde la vue de la page */
export function cible(m, [genre, id]) {
  const w = m.travaux, x = genre === "tache" ? w.taches.find((k) => k.cle === id) : genre === "creneau" ? [...w.creneaux, ...w.finis].find((k) => k.id === id) : null;
  if (x) return m.machines[x.machine] ? ["machine", x.machine] : null;
  if (genre === "conteneur") return ["machine", id.split("/")[0]];
  if (genre === "sauvegarde") return ["machine", "nas"];   // toutes les copies arrivent sur le NAS
  return DANS_LA_BAIE.includes(genre) ? [genre, id] : genre === "domaine" ? ["note", ""] : null;
}
