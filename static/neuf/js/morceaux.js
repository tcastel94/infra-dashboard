/* InfraDash, nouvelle interface : les morceaux de HTML communs à toutes les pages et à toutes les fiches.
   Fonctions pures : elles rendent du texte, ne touchent ni à la page ni au réseau. Tout texte venu de l'API passe par esc(). */
import { esc, nombre, borne, ic } from "./outils.js";
import { debit } from "./donnees.js";

/* état d'une machine -> [mots affichés, couleur du voyant] */
export const ETATS = { marche: ["en marche", "ok"], prevu: ["éteint, prévu", "off"], a_confirmer: ["à confirmer", "wn"], panne: ["ne répond pas", "cr"], inconnu: ["pas encore lu", "off"] };
export const DISQUE_PLEIN = 85;   // en %, au-delà le disque passe en ambre
export const plein = (v) => v !== null && v >= DISQUE_PLEIN;
/* une machine peut tourner et porter un service en panne : c'est alors la panne qu'on montre */
export const enPanne = (m, id) => m.etat.mot === "panne" && m.etat.machine === id;
export const voyant = (m, id) => { const x = m.machines[id]; return enPanne(m, id) ? "cr" : x.etat === "marche" && plein(x.disque) ? "wn" : ETATS[x.etat][1]; };

/* phrase venue de l'API : neutralisée, et sans « : » rejeté seul au début d'une ligne */
export const phrase = (s) => esc(s).replace(/ (?=[:;?!%])/g, "\u00a0");
/* chiffre qui défile à l'ouverture : app.js part de 0 jusqu'à data-n */
export const compteur = (v, decimales = 0) => (v === null ? "–" : `<em data-n="${v}" data-d="${decimales}">${nombre(v, decimales)}</em>`);
export const jauge = (v) => `<span class="jauge"><i style="--v:${v === null ? 0 : borne(v, 0, 100).toFixed(1)}"></i></span>`;
export const mesure = (nom, v, unite, { decimales = 0, alerte = false, max = 100 } = {}) =>
  `<div class="mesure${alerte ? " alerte" : ""}"><span>${nom}</span><b>${compteur(v, decimales)}${v === null ? "" : unite}</b>${jauge(v === null ? null : (100 * v) / max)}</div>`;
export const chiffre = (nom, v, unite, decimales = 0) => `<div><h3>${nom}</h3><p class="fig">${compteur(v, decimales)}<small>${unite}</small></p></div>`;
export const enTete = (voyantClasse, titre, phrase) => `<header><span class="voyant ${voyantClasse}"></span><div><h2>${titre}</h2><p>${phrase}</p></div></header>`;

/* titre d'une page à onglets ; onglets : [[id, nom, icône]] ; l'onglet vient de l'adresse, « #reseau/appareils » */
export const tetePage = (titre, mots, page, onglets, onglet) => `<div class="tete-page" style="--i:0"><div class="lead"><h1>${titre}</h1><p>${mots}</p></div>
  <nav class="segments onglets" aria-label="Vues de la page">${onglets.map(([id, nom, i]) => `<a href="#${page}/${id}"${id === onglet ? ' aria-current="true"' : ""}>${ic(i)}<span>${nom}</span></a>`).join("")}</nav></div>`;

export const SWITCH = { lu: "ok", muet: "wn", absent: "off" };   // état du switch -> couleur du voyant
export const JOUR = { bleu: "bleu", blanc: "blanc", rouge: "rouge", inconnu: "inconnu" };
/* Une « vue » de l'ancienne interface -> sa page dans la nouvelle. Le serveur les nomme encore dans ses tâches (« #vulns ») et l'assistant dans
   ses sources (« vulns ») : sans cette table, un clic renverrait vers l'ancienne interface. */
const PAGES_DES_VUES = { vulns: ["securite/failles", "Sécurité"], egress: ["securite/internet", "Sécurité"], network: ["securite/internet", "Sécurité"], ports: ["securite/ports", "Sécurité"], lan: ["reseau/appareils", "Réseau"], flows: ["reseau/flux", "Réseau"],
  machines: ["machines", "Machines"], containers: ["machines", "Machines"], storage: ["machines", "Machines"], backups: ["machines", "Machines"], journal: ["historique", "Historique"], scores: ["historique", "Historique"],
  ...Object.fromEntries(["today", "overview", "insights", "planning", "ai", "architect"].map((v) => [v, ["aujourdhui", "Aujourd'hui"]])) };
export const adresse = (vue) => { const v = String(vue ?? "").replace(/^#/, ""); return Object.hasOwn(PAGES_DES_VUES, v) ? { lien: `#${PAGES_DES_VUES[v][0]}`, nom: PAGES_DES_VUES[v][1] } : null; };
/* objets de la baie sans mesure : décor, avec un nom au survol */
export const DECOR = { brassage: ["Panneau de brassage", "24 prises"], reserve: ["Switch de réserve", "pas branché"] };

export function ligneMachine(modele, id) {
  const m = modele.machines[id], marche = m.etat === "marche", surDisque = marche && plein(m.disque), v = surDisque ? m.disque : m.cpu;
  const mot = !marche ? ETATS[m.etat][0] : enPanne(modele, id) ? `<span class="cr">un service en panne</span>` : surDisque ? "disque presque plein" : "processeur";
  return `<button class="ml" data-ouvre="machine" data-id="${id}"><span><b>${m.nom}</b><small>${mot}</small></span>
    <span class="tank${surDisque ? " wn" : ""}"><i style="--v:${v === null ? 0 : borne(v, 0, 100).toFixed(1)}"></i></span><b class="v${surDisque ? " wn" : ""}">${v === null ? "–" : `${compteur(v)} %`}</b></button>`;
}

export function prises(m) {
  const actifs = m.ports.filter((p) => p.actif).sort((a, b) => (b.mbps ?? -1) - (a.mbps ?? -1)), max = Math.max(...actifs.map((p) => p.mbps ?? 0), 0.001);
  return `<ul class="prises cables">${actifs.map((p) => { const [g, id] = ouvreBout(p); return `<li data-cable="${Number(p.n)}"><button data-ouvre="${g}" data-id="${id}"><span>${esc(p.nom)}</span><small>port ${Number(p.n)}</small><u style="--v:${((100 * (p.mbps ?? 0)) / max).toFixed(1)}"></u><b>${debit(p.mbps)}</b></button></li>`; }).join("")}</ul>`;
}
/* la fiche de ce qui est au bout d'un câble ; une prise murale ou un appareil muet ont celle du port */
export const ouvreBout = (p) => ({ nas: ["machine", "nas"], homelab: ["machine", "homelab"], clawhost: ["machine", "clawhost"], ha: ["port", "ha"], repeteur: ["port", "repeteur"], tempo: ["tempo", ""], routeur: ["routeur", ""] })[p.bout] || ["prise", String(Number(p.n))];
export const portDe = (m, bout) => m.ports.find((p) => p.actif && p.bout === bout);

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
