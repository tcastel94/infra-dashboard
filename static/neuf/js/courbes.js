/* InfraDash, nouvelle interface : les courbes. Un seul dessin pour toutes : même axe du temps, un trait, un remplissage léger.
   Une page demande une courbe en posant un bloc vide (courbe("cpu|nas|24h")) ; monter() le repère, lit l'historique et dessine dedans.
   L'historique vient de VictoriaMetrics par /api/history, une liste fermée de mesures : le navigateur n'envoie jamais de requête libre.
   Adresse d'une courbe : mesure|machine|durée, « * » pour les trois machines l'une sous l'autre, à la même échelle, sinon on ne
   pourrait pas les comparer. Un trou de mesure (machine éteinte) coupe le trait : relier les deux bords inventerait des valeurs.
   Contrôles des fonctions pures : node tools/test-neuf.mjs */
import { nombre, heure, esc } from "./outils.js";
import { debit } from "./donnees.js";
import { MACHINES } from "./travaux.js";

const PLAGES = { "24h": 86400, "7d": 7 * 86400, "30d": 30 * 86400 };
export const DUREES = [["24h", "24 h"], ["7d", "7 j"], ["30d", "30 j"]];
/* paliers : hauteurs possibles de l'échelle, la première qui contient tout est prise. bas : vrai si l'échelle ne part pas de 0
   (une température qui varie de 34 à 38 °C serait une ligne plate). cles : ce qu'il faut lire, avec le sens du trait. */
const MESURES = {
  cpu: { nom: "Processeur", dit: (v) => nombre(v, 0, " %"), paliers: [25, 50, 100], cles: [["cpu", ""]] },
  mem: { nom: "Mémoire", dit: (v) => nombre(v, 0, " %"), paliers: [100], cles: [["mem", ""]] },
  reseau: { nom: "Réseau", dit: debit, paliers: [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2500, 10000], facteur: 8 / 1e6, cles: [["rx", "Reçu"], ["tx", "Envoyé"]] },
  disk_temp: { nom: "Température", dit: (v) => nombre(v, 0, " °C"), bas: true, cles: [["disk_temp", ""]] },
  note: { nom: "Note", dit: (v) => nombre(v, 1), bas: true, cles: [["note", ""]] },
  ping: { nom: "Latence", dit: (v) => nombre(v, 1, " ms"), paliers: [5, 10, 20, 50, 100, 200, 500], cles: [["ping", ""]] },
  speed_dl: { nom: "Test descendant", dit: debit, paliers: [100, 500, 1000, 2500, 5000, 10000], cles: [["speed_dl", ""]] },
  speed_ul: { nom: "Test montant", dit: debit, paliers: [100, 500, 1000, 2500, 5000, 10000], cles: [["speed_ul", ""]] },
};

/* le bloc vide que pose une page ; titre : vide si la page en a déjà un */
export const courbe = (cle, titre = MESURES[cle.split("|")[0]].nom) =>
  `<figure class="courbe" data-courbe="${esc(cle)}" data-garde="courbe:${esc(cle)}"><figcaption><h3>${esc(titre)}</h3><output></output></figcaption><div class="traces"><div class="attend" style="--n:${cle.split("|")[1] === "*" ? 3 : 1}"></div></div></figure>`;

/* coupe une série aux trous de mesure : plus de deux pas et demi sans valeur */
export function morceler(valeurs, pas) {
  const l = [];
  for (const [t, v] of valeurs) { const m = l.at(-1); if (m && t - m.at(-1)[0] <= pas * 2.5) m.push([t, v]); else l.push([[t, v]]); }
  return l;
}

/* réponses de l'API -> ce qu'il faut dessiner. lues : [{ nom, moities: [{ nom, valeurs }] }], une entrée par machine */
export function preparer(mesure, lues, pas, duree_s) {
  const M = MESURES[mesure], toutes = lues.flatMap((l) => l.moities.flatMap((x) => x.valeurs)); if (!toutes.length) return null;
  const fin = Math.max(...toutes.map(([t]) => t)), vs = toutes.map(([, v]) => v), haut = Math.max(...vs), creux = Math.min(...vs);
  const marge = Math.max((haut - creux) * 0.2, 1), min = M.bas ? Math.floor(creux - marge) : 0, max = M.bas ? Math.ceil(haut + marge) : M.paliers.find((p) => p >= haut) || haut;
  return { mesure, debut: fin - duree_s, fin, pas, min, max, lignes: lues.map((l) => ({ nom: l.nom, moities: l.moities.map((x) => ({ nom: x.nom, morceaux: morceler(x.valeurs, pas) })) })) };
}

/* étiquettes de temps : heures sur 24 h, jours au-delà */
function temps(t, duree_s) {
  const d = new Date(t * 1000), P = { timeZone: "Europe/Paris" };
  return duree_s <= 86400 ? `${d.toLocaleTimeString("fr-FR", { ...P, hour: "2-digit", hourCycle: "h23" }).replace(/\D/g, "")} h` : d.toLocaleDateString("fr-FR", { ...P, day: "numeric", month: "short" });
}
function trait(morceaux, d) {
  const x = (t) => (((t - d.debut) / (d.fin - d.debut)) * 1000).toFixed(1), y = (v) => (100 - (100 * (v - d.min)) / (d.max - d.min || 1)).toFixed(1);
  const ligne = (m) => m.map(([t, v]) => `${x(t)} ${y(v)}`).join("L"), vus = morceaux.filter((m) => m.at(-1)[0] >= d.debut);
  return `<path class="aire" d="${vus.map((m) => `M${x(m[0][0])} 100L${ligne(m)}L${x(m.at(-1)[0])} 100Z`).join("")}"/><path class="trait" d="${vus.map((m) => `M${ligne(m)}${m.length === 1 ? "h.1" : ""}`).join("")}"/>`;
}
const dernier = (x) => (x.morceaux.length ? x.morceaux.at(-1).at(-1)[1] : null);
/* le dessin s'étire à la largeur disponible (preserveAspectRatio none) ; les textes restent en HTML, sinon ils s'étireraient aussi */
export function dessin(d) {
  const M = MESURES[d.mesure], duree_s = d.fin - d.debut, trou = d.lignes.some((l) => l.moities.some((x) => x.morceaux.length > 1));
  const bandes = d.lignes.map((l) => `<div class="bande">${l.nom || l.moities[0].nom ? `<div class="tete">${l.nom ? `<b>${esc(l.nom)}</b>` : ""}${l.moities.map((x) => `<span class="lu">${x.nom ? `${x.nom} ` : ""}<em>${M.dit(dernier(x))}</em></span>`).join("")}</div>` : ""}${l.moities.some((x) => x.morceaux.length)
    ? l.moities.map((x, i) => `<svg${i ? ' class="bas"' : ""} viewBox="0 0 1000 100" preserveAspectRatio="none" aria-hidden="true">${trait(x.morceaux, d)}</svg>`).join("") : `<p class="rien">Pas d'historique</p>`}</div>`).join("");
  const axe = [0, 0.25, 0.5, 0.75].map((k) => `<span style="left:${k * 100}%">${temps(d.debut + k * duree_s, duree_s)}</span>`).join("");
  return `<small class="echelle">${M.bas ? `de ${M.dit(d.min)} à ${M.dit(d.max)}` : `${d.lignes.length > 1 ? "échelle commune, " : ""}haut du cadre : ${M.dit(d.max)}`}</small><div class="zone${d.lignes.length > 1 ? " groupe" : ""}${M.bas ? " sans-aire" : ""}">${bandes}<i class="fil"></i></div><div class="axe" aria-hidden="true">${axe}<span class="fin">${duree_s <= 86400 ? "maintenant" : "aujourd'hui"}</span></div>${trou ? `<p class="trou">Trait coupé : machine éteinte ou injoignable.</p>` : ""}`;
}
/* résumé lu par un lecteur d'écran, à la place du dessin */
export function resume(d) {
  const M = MESURES[d.mesure];
  return d.lignes.map((l) => l.moities.map((x) => { const v = x.morceaux.flat().map((p) => p[1]); return `${[l.nom, x.nom].filter(Boolean).join(", ")}${l.nom || x.nom ? " : " : ""}${v.length ? `de ${M.dit(Math.min(...v))} à ${M.dit(Math.max(...v))}, ${M.dit(v.at(-1))} en dernier` : "pas d'historique"}`; }).join(" ; ")).join(". ");
}
/* valeur la plus proche d'un instant ; null dans un trou */
export function valeurA(x, t, pas) {
  let best = null;
  for (const m of x.morceaux) for (const p of m) if (!best || Math.abs(p[0] - t) < Math.abs(best[0] - t)) best = p;
  return best && Math.abs(best[0] - t) <= pas * 1.5 ? best[1] : null;
}

/* ---------- lecture et montage ---------- */
const FRAIS_MS = 60000;   // une courbe se relit au plus une fois par minute
export function monter({ exemple, modele }) {
  const cache = new Map(), dessins = new WeakMap();
  let fichier = null;   // jeu d'exemple : un seul fichier de 24 h, étiré sur la durée demandée
  async function lire(cle, hote, plage) {
    if (!exemple) return (await fetch(`/api/history?${new URLSearchParams({ key: cle, host: hote, range: plage })}`, { cache: "no-store" })).json();
    fichier ||= fetch("/demo/neuf-courbes.json").then((r) => r.json());
    const r = (await fichier)[`${cle}|${hote}`] || { series: [], step: 900 }, k = PLAGES[plage] / 86400, fin = modele().t;
    return { step: r.step * k, series: r.series.map((s) => ({ ...s, values: s.values.map(([t, v]) => [fin - (fin - t) * k, v]) })) };
  }
  async function charger(adresse) {
    const [mesure, hote, plage, filtre] = adresse.split("|"), M = MESURES[mesure];
    if (mesure === "note") { const h = modele().historique.notes; return preparer("note", [{ nom: "", moities: [{ nom: "", valeurs: h.map((p) => [p.t, p.note]) }] }], 86400, h.length ? h.at(-1).t - h[0].t || 86400 : 86400); }
    const hotes = hote === "*" ? Object.keys(MACHINES) : [hote]; let pas = 300;
    const lues = await Promise.all(hotes.map(async (h) => ({ nom: hote === "*" ? MACHINES[h] : "", moities: await Promise.all(M.cles.map(async ([cle, nom]) => {
      const r = await lire(cle, h, plage); if (r.error || !Array.isArray(r.series)) throw new Error(r.error || "réponse illisible");
      pas = r.step || pas; const s = r.series.find((x) => !filtre || Object.values(x.labels).includes(filtre));
      return { nom, valeurs: (s ? s.values : []).map(([t, v]) => [t, v * (M.facteur || 1)]) };
    })) })));
    return preparer(mesure, lues, pas, PLAGES[plage]);
  }
  /* remplit les courbes demandées par la page et pas encore dessinées, ou dessinées il y a plus d'une minute */
  function remplir() {
    for (const f of document.querySelectorAll("[data-courbe]")) {
      const adresse = f.dataset.courbe, c = cache.get(adresse), etat = dessins.get(f);
      if (etat && etat.adresse === adresse && Date.now() - etat.t < FRAIS_MS) continue;
      dessins.set(f, { adresse, t: Date.now(), d: etat && etat.adresse === adresse ? etat.d : null });
      const poser = (d) => {
        const e = dessins.get(f); if (!f.isConnected || !e || e.adresse !== adresse) return;
        const neuve = !e.d; e.d = d; const M = MESURES[adresse.split("|")[0]], seule = d && d.lignes.length === 1 && !d.lignes[0].moities[0].nom;
        f.querySelector(".traces").innerHTML = d ? dessin(d) : `<p class="rien">Pas encore d'historique.</p>`; f.classList.toggle("neuve", neuve);
        f.querySelector("output").textContent = seule ? M.dit(dernier(d.lignes[0].moities[0])) : ""; f.setAttribute("aria-label", d ? resume(d) : "Pas d'historique");
      };
      if (c && Date.now() - c.t < FRAIS_MS) { poser(c.d); continue; }
      charger(adresse).then((d) => { cache.set(adresse, { t: Date.now(), d }); poser(d); })
        .catch(() => { const e = dessins.get(f); if (e && e.adresse === adresse && !e.d) f.querySelector(".traces").innerHTML = `<p class="rien">Historique indisponible.</p>`; });
    }
  }
  /* survol (ou doigt) : un fil vertical commun, et les valeurs de cet instant à la place des dernières */
  function suivre(e) {
    const zone = e.target.closest && e.target.closest(".zone"), f = zone && zone.closest(".courbe"), etat = f && dessins.get(f);
    document.querySelectorAll(".courbe.suivie").forEach((x) => { if (x !== f) lacher(x); });
    if (!etat || !etat.d) return;
    const d = etat.d, r = zone.getBoundingClientRect(), k = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)), t = d.debut + k * (d.fin - d.debut);
    f.classList.add("suivie"); zone.querySelector(".fil").style.left = `${k * 100}%`; ecrire(f, d, t);
  }
  function ecrire(f, d, t) {
    const M = MESURES[d.mesure], l = d.lignes.flatMap((x) => x.moities), dit = (x) => { const v = t === null ? dernier(x) : valeurA(x, t, d.pas); return v === null ? "pas de mesure" : M.dit(v); };
    const quand = t === null ? "" : d.fin - d.debut > 86400 ? `${temps(t, 1e9)}${d.mesure === "note" ? "" : `, ${heure(t)}`}` : heure(t), sortie = f.querySelector("output"), ems = f.querySelectorAll(".lu em");
    if (ems.length) { l.forEach((x, i) => { if (ems[i]) ems[i].textContent = dit(x); }); sortie.textContent = quand; } else sortie.textContent = quand ? `${quand} : ${dit(l[0])}` : dit(l[0]);
  }
  function lacher(f) { f.classList.remove("suivie"); const etat = dessins.get(f); if (etat && etat.d) ecrire(f, etat.d, null); }
  addEventListener("pointermove", suivre, { passive: true }); addEventListener("pointerdown", suivre, { passive: true });
  return { remplir };
}
