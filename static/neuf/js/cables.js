/* InfraDash, nouvelle interface : par où passe chaque câble de la baie, et de quelle couleur.
   Aucun plan de câblage ici : le départ est le numéro du port, l'arrivée est « bout » (donnees.js), tous deux lus dans l'API.
   Des nombres seulement, sans three.js : contrôlé par tools/test-neuf.mjs.
   Repère de la scène : 1 unité = 10 cm environ, x vers la droite, y vers le haut, z vers l'avant ; façade de la baie en z = 0. */

export const Y_SWITCH = 8.5, Y_BRASSAGE = 9.02;

/* centre d'un port sur la façade du switch : 2 rangées de 8, impairs en haut, comme sur le vrai */
export function placePort(n) {
  const colonne = Math.floor((n - 1) / 2);
  return [-0.72 + colonne * 0.2 + (colonne > 3 ? 0.14 : 0), n % 2 ? 0.085 : -0.085];
}
/* centre d'une prise du panneau de brassage : 3 blocs de 8 */
export function placePrise(n) {
  const i = n - 1, bloc = Math.floor(i / 8);
  return -2.07 + bloc * 1.34 + (i % 8) * 0.158;
}

/* Points de passage après la sortie du port. « rang » : 0 pour le premier câble de ce type, 1 pour le suivant… il décale un peu
   le trajet pour que deux câbles de même destination ne soient pas confondus. */
const versBrassage = (prise) => (rang) => {
  const x = placePrise(Math.min(24, prise + rang * 2));
  return [[x + 0.42, 8.7, 0.51], [x + 0.13, 8.83, 0.42], [x, 8.95, 0.1]];
};
const decale = (points) => (rang) => points.map(([x, y, z]) => [x + rang * 0.07, y - rang * 0.05, z + rang * 0.05]);

export const TRAJET = {
  routeur: decale([[-0.86, 8.24, 0.5], [-1.95, 8.36, 0.44], [-2.34, 8.8, 0.34], [-2.36, 9.4, 0.24], [-2.2, 9.64, -0.1], [-1.7, 9.6, -0.5], [-1.5, 9.6, -0.9]]),
  tempo: decale([[0.95, 8.36, 0.5], [1.95, 8.42, 0.44], [2.34, 8.8, 0.34], [2.4, 9.4, 0.24], [2.36, 9.62, -0.1], [2.55, 9.6, -0.9], [2.3, 9.62, -1.4]]),
  ha: decale([[-0.95, 8.2, 0.5], [-1.6, 7.75, 0.42], [-1.95, 7.2, 0.05], [-1.75, 6.86, -1], [-1.1, 6.8, -1.2]]),
  homelab: decale([[0.72, 8.2, 0.52], [1.55, 7.8, 0.46], [2, 7.3, 0.1], [1.9, 6.95, -1.1], [1.3, 6.9, -1.4]]),
  clawhost: decale([[-0.6, 8.16, 0.5], [-1.6, 7.98, 0.5], [-2.06, 7.3, 0.3], [-2.1, 5.4, 0.16], [-2.08, 3.4, 0.14], [-2.05, 2.62, 0.1], [-2.2, 2, -0.4], [-1.9, 0.7, -1.6], [-1.1, 0.6, -2]]),
  nas: decale([[0.9, 8.14, 0.52], [1.8, 7.95, 0.48], [2.08, 7.3, 0.3], [2.1, 5.6, 0.18], [2.06, 4.2, -0.6], [1.9, 3.4, -2.2], [1.3, 3.2, -3.4]]),
  mur: decale([[-0.1, 8.12, 0.56], [-1.5, 7.86, 0.56], [-1.96, 7.1, 0.34], [-2, 5.4, 0.22], [-1.98, 3.6, 0.1], [-2.1, 2.9, -1], [-2.2, 2.9, -3.6]]),
  repeteur: versBrassage(12),
  inconnu: versBrassage(3),
};
/* ces trajets finissent par une fiche visible, sur le panneau de brassage */
export const FINIT_AU_BRASSAGE = ["repeteur", "inconnu"];

export const COULEUR = {
  routeur: "#e2453f", ha: "#2fae86", homelab: "#f0c02e", tempo: "#3f74e8", clawhost: "#aab1bb", mur: "#c3c9d1", nas: "#8f7bea", repeteur: "#565d67", inconnu: "#565d67",
};
