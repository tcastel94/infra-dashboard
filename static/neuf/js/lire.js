/* InfraDash, nouvelle interface : lecture prudente de ce que rend l'API, commune aux traducteurs (donnees.js, travaux.js, parc.js…).
   Une valeur du mauvais genre devient vide ou null : un champ absent ou abîmé ne doit ni planter l'écran, ni devenir un 0. */
export const objet = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
export const liste = (v) => (Array.isArray(v) ? v.filter((x) => x && typeof x === "object") : []);
export const texte = (v) => (typeof v === "string" ? v : "");
export const textes = (v) => (Array.isArray(v) ? v.filter((x) => typeof x === "string" && x) : []);
/* nombre fini ou null ; accepte « 34 » et « 62.0 Minutes » (Unraid et l'onduleur écrivent leurs chiffres en texte) */
export const nombre = (v) => {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  const lu = typeof v === "string" ? parseFloat(v) : NaN;
  return Number.isFinite(lu) ? lu : null;
};
export const part = (utilise, total) => (utilise === null || !total ? null : (100 * utilise) / total);
/* remplissage d'un disque, comme la colonne « Use% » de df : utilisé / (utilisé + libre). Le système réserve environ 5 % à root ; rapporté à
   la taille totale, un disque à 89 % s'afficherait à 85 %. Sans l'espace utilisé, il reste taille moins libre. */
export const remplissage = (utilise, libre, total) => (utilise !== null && libre !== null ? part(utilise, utilise + libre) : utilise !== null ? part(utilise, total) : libre !== null && total ? part(total - libre, total) : null);
