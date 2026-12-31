/* InfraDash, nouvelle interface : réglages de finesse de la scène 3D.
   Trois niveaux, comme un débit vidéo qui s'adapte : si la machine n'arrive pas à suivre, on baisse d'un cran. On ne remonte
   jamais tout seul, sinon l'image oscillerait entre deux niveaux. Fonction pure, contrôlée par tools/test-neuf.mjs */

export const SEUIL_MS = 38;      // plus de 38 ms par image (moins de 26 images par seconde), ça se voit. Un écran bridé à 30 images par seconde (33 ms) reste en dessous
const IMAGES_MIN = 90;           // attendre 90 images : l'ouverture de la page est toujours plus lente

/* finesse : points dessinés par point d'écran ; lissage : adoucissement des bords ; reflet : côté de l'image reflétée au sol, en points */
export const REGLAGES = {
  1: { finesse: 1, lissage: 0, reflet: 512 },
  2: { finesse: 1.25, lissage: 4, reflet: 614 },
  3: { finesse: 2, lissage: 4, reflet: 1024 },
};

export const niveauSuivant = ({ niveau, moyenneMs, images }) => (images >= IMAGES_MIN && moyenneMs > SEUIL_MS ? Math.max(1, niveau - 1) : niveau);
