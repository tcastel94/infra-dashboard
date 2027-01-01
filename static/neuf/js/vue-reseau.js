/* InfraDash, nouvelle interface : la page Réseau (les flux, les appareils, les câbles) et ses fiches (appareil, prise, switch, routeur).
   Fonctions pures : du modèle vers du HTML. Le plateau 3D des flux est posé derrière ce HTML par flux.js : sans lui, la page reste
   complète (liste des échanges, appareils). Réglages lus dans ui, voir app.js :
     reseau.onglet (flux, appareils, cables ; vient de l'adresse #reseau/appareils), lan.f (filtre), lan.g (classement), lan.q (recherche),
     flux.usage (usage mis en avant), flux.piece (pièce regardée). Lus par gestes.js : data-scan, data-appareil (formulaire de nom). */
import { esc, nombre, heure, quand, ic } from "./outils.js";
import { debit } from "./donnees.js";
import { USAGES, MACHINES_RESEAU, trouver } from "./reseau.js";
import { SWITCH, compteur, enTete, prises, portDe, ouvreBout } from "./morceaux.js";
import { segments } from "./vue-machines.js";
import { faits } from "./vue-aujourdhui.js";
import { courbe } from "./courbes.js";

const ONGLETS = [["flux", "Les flux", "flux"], ["appareils", "Les appareils", "maison"], ["cables", "Les câbles", "prise"]];
export const ongletReseau = (ui) => (ONGLETS.some(([id]) => id === ui["reseau.onglet"]) ? ui["reseau.onglet"] : "flux");
const MENEURS = 5;   // échanges montrés à gauche du plateau
export const SANS_PIECE = "Sans pièce";
const sansAccent = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(), s1 = (n) => (n > 1 ? "s" : "");
const majuscule = (s) => s.charAt(0).toUpperCase() + s.slice(1);

/* ---------- petits morceaux ---------- */
const tete = (titre, phrase, onglet) => `<div class="tete-page" style="--i:0"><div class="lead"><h1>${titre}</h1><p>${phrase}</p></div>
  <nav class="segments onglets" aria-label="Vues du réseau">${ONGLETS.map(([id, nom, i]) => `<a href="#reseau/${id}"${id === onglet ? ' aria-current="true"' : ""}>${ic(i)}<span>${nom}</span></a>`).join("")}</nav></div>`;
/* un bout d'échange : machine du dessin, Internet, ou appareil de la maison -> nom, et fiche à ouvrir */
export const nomDe = (m, n) => (MACHINES_RESEAU[n] ? MACHINES_RESEAU[n][0] : trouver(m.lan, n).nom || "Appareil inconnu");
export const ouvreDe = (n) => (MACHINES_RESEAU[n] ? MACHINES_RESEAU[n].slice(1) : ["appareil", n]);
const ouvre = (n) => { const [g, id] = ouvreDe(n); return `data-ouvre="${g}" data-id="${esc(id)}"`; };
const nomsDe = (e) => (e.usage === "na" ? "mesuré sur le câble" : e.noms.length > 2 ? `${e.noms[0]} et ${e.noms.length - 1} autres` : e.noms.join(" et ") || USAGES[e.usage][0]);
const couleur = (usage) => `--c:${USAGES[usage][1]}`;
const somme = (l) => l.reduce((s, e) => s + e.mbps, 0);
export const echangesDe = (m, n) => m.lan.echanges.filter((e) => e.a === n || e.b === n);

/* « avec qui » : une ligne par échange d'une machine ou d'un appareil, pour sa fiche */
export function avecQui(m, n) {
  const l = echangesDe(m, n).slice(0, 8), max = l.length ? l[0].mbps : 1; if (!l.length) return "";
  return `<h3>Échanges en ce moment</h3><ul class="echanges">${l.map((e) => { const autre = e.a === n ? e.b : e.a, gris = e.usage === "na";
    return `<li><button ${gris ? "disabled" : ouvre(autre)}><i style="${couleur(e.usage)}"></i><span class="tt"><b>${gris ? USAGES.na[0] : esc(nomDe(m, autre))}</b><small>${esc(nomsDe(e))}</small></span><u style="${couleur(e.usage)};--v:${Math.max(3, (100 * e.mbps) / max).toFixed(1)}"></u><em>${debit(e.mbps)}</em></button></li>`; }).join("")}</ul>`;
}

/* ---------- onglet « Les flux » ---------- */
function flux(m, ui) {
  const r = m.lan, vrais = r.echanges.filter((e) => e.usage !== "na"), piece = ui["flux.piece"] !== undefined && ui["flux.piece"] !== null ? r.pieces.find((p) => p.nom === ui["flux.piece"]) : null;
  if (piece) return pieceOuverte(m, piece);
  const phrase = !r.t ? "Premier relevé en cours." : `${vrais.length} échange${s1(vrais.length)} identifié${s1(vrais.length)}, relevé à ${heure(r.t)}.`;
  return tete("Qui parle à qui", phrase, "flux")
    + `<section class="meneurs" style="--i:1"><ul>${vrais.slice(0, MENEURS).map((e) => `<li><button data-echange="${esc(e.cle)}" ${ouvre(e.b === "internet" ? e.a : e.b)}><i style="${couleur(e.usage)}"></i><span class="tt"><b>${esc(e.noms[0] || USAGES[e.usage][0])}</b><small>${esc(nomDe(m, e.a))} et ${esc(nomDe(m, e.b))}</small></span><em>${debit(e.mbps)}</em></button></li>`).join("")}</ul></section>`
    + piedFlux(r, ui);
}
const piedFlux = (r, ui) => `<div class="pied-flux" style="--i:2"><div class="pastilles">${r.usages.map((u) => { const choisi = ui["flux.usage"] === u.id;
  return `<button data-usage="${u.id}" data-regle="flux.usage" data-val="${choisi ? "" : u.id}" aria-pressed="${choisi}"><i style="${couleur(u.id)}"></i>${USAGES[u.id][0]}<small>${debit(u.mbps)}</small></button>`; }).join("")}</div>
  <button class="rond-seul plateau-seul" data-regle="flux.fige" data-val="${ui["flux.fige"] ? "" : "1"}" aria-label="${ui["flux.fige"] ? "Relancer" : "Figer"} l'animation">${ic(ui["flux.fige"] ? "lecture" : "pause")}</button></div>`;
function pieceOuverte(m, p) {
  const l = p.appareils.map((c) => trouver(m.lan, c)).map((a) => ({ a, v: somme(echangesDe(m, a.cle)) })).sort((x, y) => y.v - x.v || y.a.present - x.a.present), parlent = l.filter((x) => x.v > 0).length;
  return tete(esc(p.nom || SANS_PIECE), `${l.length} appareil${s1(l.length)}, ${parlent || "aucun"} en échange avec tes machines.`, "flux")
    + `<section class="meneurs piece" style="--i:1"><ul><li><button class="un retour" data-regle="flux.piece" data-sans>${ic("retour")}<b>Toute la maison</b></button></li>${l.map(({ a, v }) => `<li><button class="un${a.present ? "" : " absent"}" data-noeud="${esc(a.cle)}" data-ouvre="appareil" data-id="${esc(a.cle)}">${ic(a.icone)}<b>${esc(a.nom)}</b><em>${v ? debit(v) : a.present ? "" : "absent"}</em></button></li>`).join("")}</ul></section>`;
}

/* ---------- onglet « Les appareils » ---------- */
const FILTRES = { "": ["Allumés", (a) => a.present], cable: ["Ethernet", (a) => a.present && a.lien === "cable"], wifi: ["Wi-Fi", (a) => a.present && a.lien === "wifi"], faible: ["Signal faible", (a) => a.signal !== null && a.signal <= 1],
  inconnus: ["À identifier", (a) => a.inconnu], range: ["Sans pièce", (a) => a.present && !a.piece], absents: ["Absents", (a) => !a.present] };
const FAMILLES = ["Multimédia", "Maison connectée", "Mobiles", "Ordinateurs & serveurs", "Réseau", "Autres"];
const PAR = { routeur: "routeur", repeteur: "répéteur" }, FORCE = ["", "trop faible", "moyen", "bon", "excellent"];
const barres = (s) => (s === null ? "" : `<span class="barres n${s}" role="img" aria-label="Signal ${FORCE[s]}">${[1, 2, 3, 4].map((i) => `<i${i <= s ? ' class="on"' : ""}></i>`).join("")}</span>`);
const passage = (a) => (a.port !== null ? `port ${a.port}` : PAR[a.via] || "");
function liaison(a, t) {
  if (!a.present) return `<em class="liaison">${a.vu === null ? "jamais revu" : `vu ${quand(a.vu, t)}`}</em>`;
  if (!a.lien) return `<em class="liaison">liaison à confirmer</em>`;
  const faible = a.signal === 1;
  return `<em class="liaison ${faible ? "faible" : a.lien}">${ic(a.lien === "cable" ? "cable" : "ondes")}${[a.lien === "cable" ? "Ethernet" : "Wi-Fi", faible ? "signal faible" : passage(a)].filter(Boolean).join(" · ")}</em>`;
}
const carte = (a, classe, t) => `<li><button class="appareil${a.inconnu ? " neuf" : ""}${a.present ? "" : " absent"}" data-ouvre="appareil" data-id="${esc(a.cle)}"><span class="rond">${ic(a.icone)}<i></i></span>
  <span class="tt"><b>${esc(a.nom)}</b><small>${esc([classe === "piece" ? "" : a.piece, a.marque].filter(Boolean).join(" · ") || (classe === "piece" ? a.famille : "sans pièce"))}</small>${liaison(a, t)}</span>${barres(a.signal)}</button></li>`;
function appareils(m, ui) {
  const r = m.lan, c = r.comptes, maison = r.appareils.filter((a) => !a.machine), f = Object.hasOwn(FILTRES, ui["lan.f"] || "") ? ui["lan.f"] || "" : "", g = ui["lan.g"] === "piece" ? "piece" : "famille", q = sansAccent(ui["lan.q"] || "").trim();
  if (!r.lu) return tete("Les appareils", "Premier relevé en cours.", "appareils");
  const vus = maison.filter(q ? (a) => sansAccent([a.nom, a.piece, a.marque, a.hote, a.ip, a.famille].join(" ")).includes(q) : FILTRES[f][1]);
  const ordre = g === "piece" ? r.pieces.map((p) => p.nom) : [...FAMILLES, ...new Set(vus.map((a) => a.famille).filter((x) => !FAMILLES.includes(x)))];
  const blocs = ordre.map((k) => [k, vus.filter((a) => a[g] === k).sort((a, b) => b.present - a.present || a.nom.localeCompare(b.nom, "fr"))]).filter(([, l]) => l.length);
  const la = maison.filter((a) => a.present).length, baie = c.presents - la, abs = maison.length - la, sc = r.scan;
  const phrase = [baie ? `Plus ${baie} dans la baie.` : "", [`${abs || "Aucun"} absent${s1(abs)}`, c.inconnus ? `${c.inconnus} à identifier` : ""].filter(Boolean).join(", ")].filter(Boolean).join(" ");
  return tete(`${la} appareil${s1(la)} allumé${s1(la)}`, `${phrase}.`, "appareils")
    + `<section class="card parc${sc.enCours ? " balaie" : ""}" style="--i:1"><div class="outils"><div class="pastilles">${Object.entries(FILTRES).map(([k, [nom, garde]]) => { const n = maison.filter(garde).length;
      return n || !k || k === f ? `<button data-regle="lan.f" data-val="${k}" aria-pressed="${!q && k === f}"${["faible", "inconnus"].includes(k) && n ? ' class="ambre"' : ""}>${nom}<small>${n}</small></button>` : ""; }).join("")}</div>
      <label class="champ petit">${ic("cherche")}<input type="search" data-cherche="lan.q" value="${esc(ui["lan.q"] || "")}" placeholder="Chercher" aria-label="Chercher un appareil"></label>${segments("lan.g", g, [["famille", "Famille"], ["piece", "Pièce"]], "Classement")}</div>
      <div class="parc-liste">${blocs.map(([k, l]) => `<h4>${esc(k || SANS_PIECE)}<em>${l.length}</em></h4><ul class="grille">${l.map((a) => carte(a, g, m.t)).join("")}</ul>`).join("") || `<p class="note">${q ? "Aucun appareil ne correspond." : "Plus rien ici, tout est rangé."}</p>`}</div>
      <footer><button class="b2" data-scan${sc.enCours ? " disabled" : ""}>${ic("ondes")}${sc.enCours ? `${esc(majuscule(sc.phase || "scan en cours"))}${sc.pct === null ? "" : `, ${sc.pct}\u00a0%`}` : "Scanner le réseau"}</button>
      <span class="val">${sc.erreur ? `Dernier scan en échec : ${esc(sc.erreur)}` : sc.t === null ? "" : `Dernier scan ${quand(sc.t, m.t)}`}</span></footer></section>`;
}

/* ---------- onglet « Les câbles » ---------- */
function cables(m) {
  const n = m.ports.filter((p) => p.actif).length;
  return tete(n ? `${n} câble${s1(n)} branché${s1(n)}` : "Les câbles", m.etatSwitch === "lu" ? "Passe sur une ligne : son câble s'allume dans la baie." : m.etatSwitch === "muet" ? "Le switch ne répond plus : derniers branchements connus, débits inconnus." : "Le switch n'est pas encore lu, ou n'est pas configuré.", "cables")
    + (n ? `<section class="card" style="--i:1"><h3>Débit en ce moment</h3>${prises(m)}</section>` : "")
    + (m.lan.pieces.length ? `<section class="card" style="--i:2"><h3>Appareils allumés, par pièce</h3><ul class="par-piece">${m.lan.pieces.map((p) => `<li><button data-piece="${esc(p.nom)}"><span>${esc(p.nom || SANS_PIECE)}</span><u>${p.appareils.slice(0, 14).map((_, i) => `<i${i < Math.min(p.presents, 14) ? ' class="on"' : ""}></i>`).join("")}</u><b>${p.presents}<small> sur ${p.appareils.length}</small></b></button></li>`).join("")}</ul></section>` : "");
}

const VUES_RESEAU = { flux, appareils, cables };
export const reseau = (m, ui = {}) => VUES_RESEAU[ongletReseau(ui)](m, ui);

/* ---------- fiches ---------- */
/* le chemin des données, de l'appareil jusqu'au routeur : trait plein pour un câble, pointillé pour le Wi-Fi */
function chemin(m, a) {
  if (!a.present || !a.lien || !a.via) return "";
  const rep = portDe(m, "repeteur"), pas = [[a.icone, "Lui", a.lien]];
  if (a.via === "repeteur") pas.push(["ondes", "Répéteur", "cable"], ["prise", rep ? `Switch, port\u00a0${Number(rep.n)}` : "Switch", "cable"]);
  if (a.via === "switch") pas.push(["prise", a.port === null ? "Switch" : `Switch, port\u00a0${a.port}`, "cable"]);
  pas.push(["routeur", "Routeur", ""]);
  return `<div class="chemin">${pas.map(([i, nom, suite]) => `<div><span class="badge">${ic(i)}</span><small>${nom}</small></div>${suite ? `<i class="${suite}"></i>` : ""}`).join("")}</div>`;
}
const TYPES = { server: "Serveur", nas: "NAS", pc: "Ordinateur fixe", laptop: "Ordinateur portable", phone: "Téléphone", tablet: "Tablette", watch: "Montre", tv: "Télé, boîtier, ampli", speaker: "Enceinte", camera: "Caméra", printer: "Imprimante", bulb: "Lampe", plug: "Prise, module",
  thermo: "Thermostat", gamepad: "Console de jeux", router: "Routeur, switch", wifi: "Borne Wi-Fi", lock: "Serrure", home: "Domotique", cloud: "Cloud", claw: "clawhost", unknown: "Inconnu" };
const choix = (nom, libelle, actuel, options) => `<label class="champ"><span>${libelle}</span><select name="${nom}">${options.map(([v, mot]) => `<option value="${esc(v)}"${v === actuel ? " selected" : ""}>${esc(mot)}</option>`).join("")}</select></label>`;
function formulaire(m, a) {
  const sansNom = a.nom === "Appareil inconnu", liste = `pieces-${esc(a.cle)}`;
  return `<form class="nommer" data-appareil="${esc(a.cle)}" data-garde="nommer:${esc(a.cle)}"><h3>${a.inconnu ? "C'est quoi ?" : "Le ranger"}</h3>
    <label class="champ"><span>Nom</span><input name="name" maxlength="48" autocomplete="off" value="${sansNom ? "" : esc(a.nom)}" placeholder="${sansNom ? "Donne-lui un nom" : ""}"></label>
    <label class="champ"><span>Pièce</span><input name="room" maxlength="40" autocomplete="off" list="${liste}" value="${esc(a.piece)}" placeholder="${SANS_PIECE}"></label><datalist id="${liste}">${m.lan.pieces.filter((p) => p.nom).map((p) => `<option value="${esc(p.nom)}"></option>`).join("")}</datalist>
    <details class="bloc"><summary>Corriger le type ou la liaison</summary>${choix("icon", "Type", a.perso.icone ? a.icone : "", [["", `Automatique${a.perso.icone ? "" : ` (${(TYPES[a.icone] || TYPES.unknown).toLowerCase()})`}`], ...Object.entries(TYPES)])}
      ${choix("cat", "Famille", a.famille, FAMILLES.map((x) => [x, x]))}${choix("conn", "Liaison", a.perso.lien, [["", "Automatique"], ["wired", "Ethernet"], ["wifi", "Wi-Fi"]])}</details>
    ${a.inconnu || a.confiance ? `<label class="inter"><input type="checkbox" name="trusted"${a.confiance ? " checked" : ""}><span class="tt"><b>Je connais cet appareil</b><small>Il ne sera plus signalé comme à identifier</small></span></label>` : ""}
    <div class="duo"><button class="b1">Enregistrer</button></div><p class="dit" role="status"></p></form>`;
}
function ficheAppareil(m, cle) {
  const a = trouver(m.lan, cle); if (!a.cle) return "";
  const t = m.t, l = echangesDe(m, a.machine || a.cle), e = enTete(a.inconnu ? "wn" : a.present ? (a.signal === 1 ? "wn" : "ok") : "off", esc(a.nom),
    a.present ? `${[a.piece || SANS_PIECE, a.lien === "cable" ? "par câble" : a.lien === "wifi" ? "en Wi-Fi" : "liaison à confirmer", passage(a)].filter(Boolean).map(esc).join(", ")}.` : a.vu === null ? "Absent." : `Absent, vu ${quand(a.vu, t)}.`);
  const mesures = a.present ? `<div class="mesures ${a.lien === "wifi" ? "trois" : "deux"}">${a.lien === "wifi" ? `<div class="mesure${a.signal === 1 ? " alerte" : ""}"><span>Signal</span><b>${a.signal === null ? "–" : FORCE[a.signal]}</b></div>` : ""}<div class="mesure"><span>Réponse</span><b>${nombre(a.ms, 1, " ms")}</b></div><div class="mesure"><span>Vers tes machines</span><b>${l.length ? debit(somme(l)) : "rien"}</b></div></div>` : "";
  return e + chemin(m, a) + mesures + avecQui(m, a.machine || a.cle) + formulaire(m, a)
    + (a.ports.length ? `<h3>Ports ouverts</h3><ul class="ouverts">${a.ports.map((p) => `<li${p.risque ? ' class="risque"' : ""}><b>${p.port}</b><span class="tt"><b>${esc(p.service)}</b>${p.risque ? `<small>${esc(p.risque)}</small>` : ""}</span></li>`).join("")}</ul>` : "")
    + (a.autres.length ? `<h3>Ses autres cartes réseau</h3><div class="lignes">${a.autres.map((x) => `<button class="ligne" data-ouvre="appareil" data-id="${esc(x.cle)}"><span class="badge gris">${ic(x.icone)}</span><span class="tt"><b>${esc(x.ip || x.cle)}</b><small>${x.vu === null ? "jamais revue" : `vue ${quand(x.vu, t)}`}</small></span>${ic("suite", "va")}</button>`).join("")}</div>` : "")
    + `<details class="bloc" data-garde="identite:${esc(a.cle)}"><summary>Identité</summary>${faits([["Adresse IP", esc(a.ip)], ["Adresse MAC", esc(a.cle)], ["Marque", esc(a.marque)], ["Nom annoncé", esc(a.hote)], ["Point d'accès", esc([a.acces, a.rssi === null ? "" : `${nombre(a.rssi, 0)} dBm`].filter(Boolean).join(", "))],
      ["Première fois", a.depuis === null ? "" : quand(a.depuis, t)], ["Liaison déduite", esc(a.preuves.join(", "))], ["Note", esc(a.note)]])}</details>`;
}

const ligneAppareil = (m, a) => { const v = somme(echangesDe(m, a.cle)); return `<button class="ligne" data-ouvre="appareil" data-id="${esc(a.cle)}"><span class="badge${a.inconnu ? " wn" : a.present ? "" : " gris"}">${ic(a.icone)}</span><span class="tt"><b>${esc(a.nom)}</b><small>${esc(a.piece || SANS_PIECE)}${a.present ? "" : ", absent"}</small></span>${v ? `<em class="val">${debit(v)}</em>` : ic("suite", "va")}</button>`; };
const derriere = (m, l) => (l.length ? `<h3>${l.length > 1 ? `${l.length} appareils derrière` : "Un appareil derrière"}</h3><div class="lignes">${l.sort((a, b) => b.present - a.present || somme(echangesDe(m, b.cle)) - somme(echangesDe(m, a.cle))).map((a) => ligneAppareil(m, a)).join("")}</div>` : "");
const debitPort = (p) => `<div class="mesures un"><div class="mesure"><span>Débit en ce moment</span><b>${debit(p.mbps)}</b></div></div>`;

export const FICHES_RESEAU = {
  appareil: ficheAppareil,
  switch(m) {
    const actifs = m.ports.filter((p) => p.actif).length;
    return enTete(SWITCH[m.etatSwitch], "Switch", m.etatSwitch === "lu" ? `${actifs} ports sur ${m.ports.length} branchés.` : m.etatSwitch === "muet" ? "Il ne répond plus : derniers branchements connus, débits inconnus." : "Pas de mesure : le switch ne répond pas, ou n'est pas configuré.") + prises(m);
  },
  /* une machine branchée sur le switch, désignée par son rôle (Home Assistant, répéteur) */
  port(m, bout) {
    const p = portDe(m, bout); if (!p) return "";
    return enTete("ok", esc(p.nom), `Branché sur le port ${Number(p.n)} du switch.`) + debitPort(p) + avecQui(m, bout) + (bout === "repeteur" ? derriere(m, m.lan.appareils.filter((a) => a.via === "repeteur" && !a.machine)) : "");
  },
  /* un port du switch, désigné par son numéro : une prise murale, un appareil muet */
  prise(m, n) {
    const p = m.ports.find((x) => x.actif && String(x.n) === String(n)); if (!p) return "";
    const l = m.lan.appareils.filter((a) => a.port === p.n && !a.machine);
    return enTete(l.length ? "ok" : "off", esc(p.nom), `Port ${Number(p.n)} du switch.${l.length ? "" : " Aucun appareil reconnu au bout de ce câble."}`) + debitPort(p) + derriere(m, l);
  },
  routeur(m) {
    const p = portDe(m, "routeur"), r = m.reseau, test = (nom, v) => `<div class="mesure"><span>${nom}</span><b>${compteur(v)}${v === null ? "" : " Mb/s"}</b></div>`;
    return enTete(r.ping === null ? "off" : "ok", "Routeur", "Tout Internet passe par lui.")
      + `<div class="mesures trois">${test("Test descendant", r.down)}${test("Test montant", r.up)}<div class="mesure"><span>Latence</span><b>${compteur(r.ping, 1)}${r.ping === null ? "" : " ms"}</b></div></div>`
      + `<p class="note">Débits mesurés au dernier test, pas le trafic du moment.${p ? ` Vers le switch en ce moment : ${debit(p.mbps)}.` : ""}</p>` + avecQui(m, "internet") + courbe("speed_dl|internet|7d") + courbe("speed_ul|internet|7d") + courbe("ping|internet|24h");
  },
};
