/* InfraDash, nouvelle interface : petits outils communs (texte sûr, nombres à la française, icônes). */
import { ICONES, ICONES_APPAREILS } from "./icones.js";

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

export const ic = (nom, classe = "") => `<svg class="ic ${classe}" viewBox="0 0 24 24" aria-hidden="true">${ICONES[nom] || ICONES_APPAREILS[nom] || ""}</svg>`;

export const LOGO = `<svg class="logo" viewBox="0 0 48 48" aria-hidden="true"><defs><radialGradient id="lo" cx=".36" cy=".3" r=".8"><stop stop-color="#d9f1ff"/>
<stop offset=".4" stop-color="#4A9EFF"/><stop offset="1" stop-color="#1b3fd0"/></radialGradient></defs><path class="an" d="M13 24L8.5 11M35 24l4.5-13M19 24l-2-5M29 24l2-5"/>
<circle class="orb" cx="24" cy="11.5" r="8" fill="url(#lo)"/><rect x="7" y="25" width="34" height="8" rx="2.5"/><rect x="7" y="36" width="34" height="8" rx="2.5"/>
<path class="pl" pathLength="1" d="M12 40h8l2.5-3 3 6 2.5-3h3"/><path class="dt" d="M12.5 29h.01M17 29h.01M21.5 29h.01"/></svg>`;
