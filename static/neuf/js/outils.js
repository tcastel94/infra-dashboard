/* InfraDash, nouvelle interface : petits outils communs (texte sûr, nombres à la française, icônes). Aucune dépendance. */

/* Tout texte venu de l'API passe par ici avant d'entrer dans la page : un appareil du réseau choisit lui-même son nom, il pourrait
   donc y glisser du code. Même idée que mettre des guillemets autour d'une variable dans un script Bash. */
const NEUTRE = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
export const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => NEUTRE[c]);

/* 12.44 -> « 12,4 % » ; valeur absente -> « – » (jamais 0) */
export const nombre = (v, decimales = 0, unite = "") => (v === null || v === undefined || Number.isNaN(v) ? "–"
  : v.toLocaleString("fr-FR", { maximumFractionDigits: decimales }) + unite);

export function duree(s) {
  if (s === null || s === undefined) return "–";
  if (s < 60) return "moins d'une minute";
  if (s < 3600) return `${Math.floor(s / 60)} min`;
  if (s < 86400) return `${Math.floor(s / 3600)} h`;
  return `${Math.floor(s / 86400)} j`;
}

/* octets -> « 1,2 Go », « 300 Mo » (par pas de 1024, comme df -h) ; c'est une taille, les débits restent en bits par seconde (donnees.js) */
export function octets(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return "–";
  const unites = ["Ko", "Mo", "Go", "To"]; let n = v / 1024, i = 0; while (n >= 1000 && i < 3) { n /= 1024; i++; }
  return nombre(n, n < 10 && i > 0 ? 1 : 0, ` ${unites[i]}`);
}

/* minutes -> « 25 min », « 1 h 20 » */
export const minutes = (n) => (n === null || n === undefined ? "–" : n < 60 ? `${Math.max(1, Math.round(n))} min` : `${Math.floor(n / 60)} h${n % 60 ? ` ${String(Math.round(n % 60)).padStart(2, "0")}` : ""}`);

/* Une heure, toujours à Paris, dite par rapport à maintenant : « cette nuit, 02:30 », « demain, 14:00 », « mer. 15/11, 02:30 » */
const PARIS = { timeZone: "Europe/Paris" };
const jourParis = (t) => new Date(t * 1000).toLocaleDateString("sv-SE", PARIS);   // AAAA-MM-JJ
export const heure = (t) => (t === null || t === undefined ? "–" : new Date(t * 1000).toLocaleTimeString("fr-FR", { ...PARIS, hour: "2-digit", minute: "2-digit" }));
export function quand(t, ref) {
  if (t === null || t === undefined) return "–";
  const h = Number(heure(t).slice(0, 2)), ecart = Math.round((Date.parse(jourParis(t)) - Date.parse(jourParis(ref))) / 86400000);
  const jour = ecart === 0 ? (h < 6 && t >= ref ? "cette nuit" : "aujourd'hui") : ecart === 1 ? (h < 6 ? "cette nuit" : "demain") : ecart === -1 ? "hier"
    : new Date(t * 1000).toLocaleDateString("fr-FR", { ...PARIS, weekday: "short", day: "2-digit", month: "2-digit" });
  return `${jour}, ${heure(t)}`;
}

export const borne = (v, min, max) => Math.max(min, Math.min(max, v));

/* Icônes dessinées pour InfraDash : grille de 24, trait de 1,6. La partie de classe « m » bouge au survol. */
const ICONES = {
  aujourdhui: '<path d="M4 18.5a8 8 0 0 1 16 0"/><path class="m" d="M12 14.5l3.5-4.5"/><path d="M2.5 18.5h19"/>',
  machines: '<rect x="3.5" y="4" width="17" height="6.5" rx="2"/><rect x="3.5" y="13.5" width="17" height="6.5" rx="2"/><path class="m" d="M7 7.250h.01M7 16.750h.01M11 7.250h5.5M11 16.750h3"/>',
  reseau: '<circle cx="12" cy="5" r="2.2"/><circle cx="5" cy="18.5" r="2.2"/><circle cx="19" cy="18.5" r="2.2"/><path class="m" d="M10.900 7L6.200 16.5M13.100 7l4.700 9.5M7.300 18.5h9.400"/>',
  historique: '<path d="M3.5 12a8.5 8.5 0 1 0 2.600-6.100L3.5 8.300"/><path d="M3.5 3.800v4.5H8"/><path class="m" d="M12 7.5V12l3.200 2"/>',
  disque: '<ellipse cx="12" cy="5.5" rx="7.5" ry="2.800"/><path d="M4.5 5.5v13c0 1.5 3.400 2.800 7.5 2.800s7.5-1.300 7.5-2.800v-13"/><path class="m" d="M4.5 12c0 1.5 3.400 2.800 7.5 2.800s7.5-1.300 7.5-2.800"/>',
  conteneur: '<path d="M12 2.800l8.300 4.600v9.200L12 21.200l-8.300-4.600V7.400z"/><path class="m" d="M3.900 7.5l8.100 4.600 8.100-4.600M12 12.100v9"/>',
  cable: '<path d="M9 3v5M15 3v5M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0z"/><path class="m" d="M12 17v4"/>',
  nuit: '<path class="m" d="M20 14.300A8.300 8.300 0 0 1 9.700 4a8.300 8.300 0 1 0 10.300 10.300z"/>',
  energie: '<path class="m" d="M13 2.800L5 13.5h5.5L10.5 21.200 19 10.300h-5.5z"/>',
  ok: '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
  fermer: '<path d="M6 6l12 12M18 6L6 18"/>',
  suite: '<path class="m" d="M5 12h13M12.5 6.5L18 12l-5.5 5.5"/>',
  alerte: '<path d="M10.400 4.200L2.600 17.800a1.900 1.900 0 0 0 1.600 2.900h15.600a1.900 1.900 0 0 0 1.600-2.900L13.600 4.200a1.900 1.900 0 0 0-3.200 0z"/><path class="m" d="M12 9.5v4M12 17h.01"/>',
  bouclier: '<path d="M12 21.5s7.5-3.5 7.5-9.5V5.200L12 2.5 4.5 5.200V12c0 6 7.5 9.5 7.5 9.5z"/><path class="m" d="M9 11.800l2.200 2.200 4-4.2"/>',
  routeur: '<rect x="3" y="14" width="18" height="6" rx="2"/><path class="m" d="M7 14V5M17 14V5M12 14V8"/><path d="M6.5 17h.01M10 17h.01"/>',
  maison: '<path d="M3.5 11L12 4l8.5 7M6 9.5V20h12V9.5"/><path class="m" d="M10 20v-5h4v5"/>',
  ondes: '<path class="m" d="M3.5 9.5a12 12 0 0 1 17 0M6.5 13a7.700 7.700 0 0 1 11 0M9.5 16.300a3.5 3.5 0 0 1 5 0"/><path d="M12 19.5h.01"/>',
  relance: '<g class="m"><path d="M20 12a8 8 0 0 1-13.900 5.400"/><path d="M4 12a8 8 0 0 1 13.900-5.400"/><path d="M18.5 2.800v4.200h-4.200M5.5 21.200V17h4.200"/></g>',
  maj: '<path class="m" d="M12 3.5v11M7.5 10.300l4.500 4.500 4.500-4.500"/><path d="M4.5 16v2.500a2 2 0 0 0 2 2h11a2 2 0 0 0 2-2V16"/>',
  main: '<path d="M8 12V6a1.600 1.600 0 0 1 3.200 0v5M11.200 10.500V4.600a1.600 1.600 0 0 1 3.200 0v6M14.400 11V6.500a1.600 1.600 0 0 1 3.200 0V15a6.500 6.500 0 0 1-12 3.500L3.800 14.300a1.500 1.500 0 0 1 2.600-1.500L8 14.800"/>',
  reglage: '<path d="M4 7.500h9M17.500 7.500H20M4 16.500h2.500M11 16.500h9"/><circle class="m" cx="15.200" cy="7.500" r="2.300"/><circle class="m" cx="8.800" cy="16.500" r="2.300"/>',
  copier: '<rect x="8.500" y="8.500" width="12" height="12" rx="2.500"/><path d="M15.500 8.500V6a2.500 2.500 0 0 0-2.500-2.500H6A2.500 2.500 0 0 0 3.500 6v7A2.500 2.500 0 0 0 6 15.500h2.500"/>',
  retour: '<path class="m" d="M19 12H6M11.500 6.500L6 12l5.500 5.500"/>',
  attente: '<circle cx="12" cy="12" r="8.500"/><path class="m" d="M12 7.500V12l3 2"/>',
  cle: '<circle cx="8" cy="15.500" r="4"/><path class="m" d="M11 12.500l8-8M16 7.500l3 3"/>',
  cherche: '<circle cx="10.500" cy="10.500" r="6.500"/><path class="m" d="M15.500 15.500L20.500 20.500"/>',
  replier: '<rect x="3.5" y="4.5" width="17" height="15" rx="3"/><path d="M9 4.5v15"/><path class="m" d="M15.5 9.5L13 12l2.5 2.5"/>',
};
export const ic = (nom, classe = "") => `<svg class="ic ${classe}" viewBox="0 0 24 24" aria-hidden="true">${ICONES[nom] || ""}</svg>`;

export const LOGO = `<svg class="logo" viewBox="0 0 48 48" aria-hidden="true"><defs><radialGradient id="lo" cx=".36" cy=".3" r=".8"><stop stop-color="#d9f1ff"/>
<stop offset=".4" stop-color="#4A9EFF"/><stop offset="1" stop-color="#1b3fd0"/></radialGradient></defs><path class="an" d="M13 24L8.5 11M35 24l4.5-13M19 24l-2-5M29 24l2-5"/>
<circle class="orb" cx="24" cy="11.5" r="8" fill="url(#lo)"/><rect x="7" y="25" width="34" height="8" rx="2.5"/><rect x="7" y="36" width="34" height="8" rx="2.5"/>
<path class="pl" pathLength="1" d="M12 40h8l2.5-3 3 6 2.5-3h3"/><path class="dt" d="M12.5 29h.01M17 29h.01M21.5 29h.01"/></svg>`;
