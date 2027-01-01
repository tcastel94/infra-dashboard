/* InfraDash, nouvelle interface : le HTML des pages et des fiches, à partir du seul modèle (donnees.js).
   Fonctions pures : elles rendent du texte, ne touchent ni à la page ni au réseau. Tout texte venu de l'API passe par esc().
   Attributs lus par app.js : data-ouvre + data-id (ouvre une fiche), data-page (change de page), data-cable (allume un câble 3D). */
import { debit } from "./donnees.js";
import { JOUR, DECOR, enTete, portDe } from "./morceaux.js";
import { accueil, FICHES_TRAVAUX } from "./vue-aujourdhui.js";
import { machines, FICHES_MACHINES } from "./vue-machines.js";
import { pageHistorique, FICHES_HISTORIQUE } from "./vue-historique.js";
import { reseau, avecQui, FICHES_RESEAU } from "./vue-reseau.js";
import { securite, FICHES_SECURITE } from "./vue-securite.js";
import { FICHES_PILOTE, lignePilote } from "./vue-pilote.js";
import { FICHES_IA, ligneRapport } from "./vue-assistant.js";
export { etiquette, dansLaBaie, tempo } from "./morceaux.js";
export { accueil };

/* HTML d'une page ; ui : ce que l'utilisateur a réglé dessus (recherche, filtres, durée), gardé par app.js */
const PAGES = { aujourdhui: (m) => accueil(m, [ligneRapport(m), lignePilote(m)].filter(Boolean)), machines, reseau, securite, historique: pageHistorique };
export const page = (nom, m, ui = {}) => PAGES[nom](m, ui);

/* ---------- fiches ---------- */
const FICHES = {
  ...FICHES_TRAVAUX, ...FICHES_MACHINES, ...FICHES_HISTORIQUE, ...FICHES_RESEAU, ...FICHES_SECURITE, ...FICHES_PILOTE, ...FICHES_IA,
  tempo(m) {
    const t = m.tempo, p = portDe(m, "tempo");
    return enTete(t.joignable ? "ok" : "wn", "tempo-pi", t.joignable ? "Il éteint le NAS et clawhost les jours rouges." : "Il ne répond pas : la couleur du jour n'est pas sûre.")
      + `<div class="mesures deux"><div class="mesure"><span>Aujourd'hui</span><b><i class="carre ${JOUR[t.jour]}"></i>${t.jour}</b></div><div class="mesure"><span>Demain</span><b><i class="carre ${JOUR[t.demain]}"></i>${t.demain}</b></div></div>`
      + (p ? `<p class="note">Port ${Number(p.n)} du switch, ${debit(p.mbps)}.</p>` : "") + avecQui(m, "tempo");
  },
  decor(m, id) { return DECOR[id] ? enTete("off", DECOR[id][0], `${DECOR[id][1]}.`) : ""; },
};
/* HTML d'une fiche ; chaîne vide si l'élément n'existe pas (ou plus) ; ui : comme pour une page */
export const fiche = (m, genre, id, ui = {}) => (Object.hasOwn(FICHES, genre) ? FICHES[genre](m, id, ui) : "");

const DANS_LA_BAIE = ["machine", "disque", "switch", "port", "prise", "routeur", "onduleur", "tempo", "note", "decor"];
/* objet de la baie que la caméra regarde quand une fiche est ouverte ; null : elle garde la vue de la page */
export function cible(m, [genre, id]) {
  const w = m.travaux, x = genre === "tache" ? w.taches.find((k) => k.cle === id) : genre === "creneau" ? [...w.creneaux, ...w.finis].find((k) => k.id === id) : null;
  if (x) return m.machines[x.machine] ? ["machine", x.machine] : null;
  if (genre === "conteneur") return ["machine", id.split("/")[0]];
  if (genre === "portouvert") return ["machine", id.split("/")[0]];
  if (genre === "faille" || genre === "site") { const f = genre === "faille" ? m.securite.failles.actions.find((k) => k.id === id) : m.securite.ouvert.domaines.find((k) => k.nom === id); return f && m.machines[f.machine] ? ["machine", f.machine] : null; }
  if (genre === "sortie") return ["routeur", ""];
  if (genre === "sauvegarde") return ["machine", "nas"];   // toutes les copies arrivent sur le NAS
  return DANS_LA_BAIE.includes(genre) ? [genre, id] : genre === "domaine" ? ["note", ""] : null;
}
