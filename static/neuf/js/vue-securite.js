/* InfraDash, nouvelle interface : la page Sécurité (les failles, ce qui passe par Internet, les ports ouverts) et ses fiches.
   Fonctions pures : du modèle (securite.js) vers du HTML. Derrière l'onglet « Internet », un globe en relief (globe.js, monde.js) ; sans lui la
   liste dit la même chose. Réglages lus dans ui, voir app.js : securite.onglet, sec.h (machine), sec.tout, net.f (filtre), net.q (recherche),
   net.pays (pays regardé sur le globe), net.tout, pt.h (machine), pt.q. Lus par gestes.js : data-reverifie, data-copier, form.libre. */
import { esc, nombre, duree, quand, heure, ic } from "./outils.js";
import { MACHINES } from "./travaux.js";
import { ETATS, phrase, tetePage, enTete } from "./morceaux.js";
import { segments } from "./vue-machines.js";
import { ligne, ligneTache, faits, commande, entete } from "./vue-aujourdhui.js";

const ONGLETS = [["failles", "Les failles", "bouclier"], ["internet", "Internet", "internet"], ["ports", "Les ports", "prise"]];
export const ongletSecurite = (ui) => (ONGLETS.some(([id]) => id === ui["securite.onglet"]) ? ui["securite.onglet"] : "failles");
const tete = (titre, mots, onglet) => tetePage(titre, mots, "securite", ONGLETS, onglet);
const sansAccent = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase(), s1 = (n) => (n > 1 ? "s" : ""), majuscule = (s) => s.charAt(0).toUpperCase() + s.slice(1);
const ET = new Intl.ListFormat("fr", { type: "conjunction" }), jours = (n) => `${n}\u00a0jour${s1(n)}`;
const replie = (ui, cle, n, total) => (total > n ? `<button class="b2" data-regle="${cle}" data-val="${ui[cle] ? "" : "1"}">${ui[cle] ? "Réduire la liste" : `Voir les ${total}`}</button>` : "");

/* ---------- onglet « Les failles » ---------- */
const COURTE = 5;
const PRIORITE = { critique: ["cr", "Critique"], haute: ["wn", "Haute"], moyenne: ["", "Moyenne"], basse: ["gris", "Basse"] };
const EXPOSE = { internet: "ouvert sur Internet", lan: "visible dans la maison", local: "interne à la machine", inconnue: "exposition inconnue" };
/* Le radar : une machine par tiers, du plus caché (au centre) au plus exposé (au bord). Un point par correction, plus gros s'il y a plus de failles */
const ANNEAU = { internet: 158, lan: 112, local: 66, inconnue: 66 }, CX = 200, CY = 178;
function radar(l) {
  const ids = Object.keys(MACHINES), polaire = (r, a) => [(CX - r * Math.cos(a)).toFixed(1), (CY - r * Math.sin(a)).toFixed(1)], part = Math.PI / ids.length;
  const points = ids.flatMap((h, k) => Object.keys(ANNEAU).flatMap((x) => {
    const ici = l.filter((f) => f.machine === h && f.exposition === x);
    return ici.map((f, i) => { const [cx, cy] = polaire(ANNEAU[x] + (ici.length > 3 && i % 2 ? -17 : 0), part * (k + (i + 1) / (ici.length + 1))); return `<g class="cible ${PRIORITE[f.priorite][0] || "bleu"}${f.lisible ? "" : " vieux"}" data-ouvre="faille" data-id="${esc(f.id)}" style="--i:${i + k * 3}"><circle class="onde" cx="${cx}" cy="${cy}" r="${8 + Math.min(f.n, 12)}"/><circle cx="${cx}" cy="${cy}" r="${(5.5 + Math.min(f.n, 12) * 0.45).toFixed(1)}"/><title>${esc(f.titre)}</title></g>`; });
  }));
  const arc = (r) => `M${CX - r} ${CY}A${r} ${r} 0 0 1 ${CX + r} ${CY}`, rayon = (k) => { const [x, y] = polaire(176, part * k); return `<path class="rayon" d="M${CX} ${CY}L${x} ${y}"/>`; };
  return `<svg class="radar" viewBox="-20 0 440 204" aria-hidden="true"><defs><linearGradient id="balai" x1="0" y1="1" x2="1" y2="0"><stop offset=".3" stop-color="#4A9EFF" stop-opacity="0"/><stop offset="1" stop-color="#4A9EFF" stop-opacity=".34"/></linearGradient><clipPath id="demi"><path d="${arc(176)}Z"/></clipPath></defs>
    <path class="dehors" d="${arc(176)}Z"/><path class="milieu" d="${arc(135)}Z"/><path class="dedans" d="${arc(89)}Z"/>${[1, 2].map(rayon).join("")}
    <g clip-path="url(#demi)"><path class="balai" d="M${CX} ${CY}L${CX - 176} ${CY}A176 176 0 0 1 ${CX - 124} ${CY - 124}Z"/></g><circle class="coeur" cx="${CX}" cy="${CY}" r="5"/>
    ${ids.map((h, k) => { const [x, y] = polaire(190, part * (k + 0.5)); return `<text x="${x}" y="${k === 1 ? 10 : y}" text-anchor="${["end", "middle", "start"][k]}">${MACHINES[h]}</text>`; }).join("")}
    ${[["Internet", 155.500], ["Maison", 112], ["Machine", 62]].map(([mot, r]) => `<text class="zone" x="${CX + r}" y="196" text-anchor="middle">${mot}</text>`).join("")}${points.join("")}</svg>`;
}
const ligneFaille = (f) => ligne("faille", f.id, ic(f.tache ? "maj" : "main"), PRIORITE[f.priorite][0], f.titre, `${f.lieu}, ${EXPOSE[f.exposition]}`, f.exploitee ? '<em class="puce cr">Attaquée</em>' : f.n ? `<em class="val">${f.n} faille${s1(f.n)}</em>` : undefined);

/* avancement d'une relecture : la durée habituelle est connue, la barre la suit sans jamais afficher « fini » avant le serveur */
const avance = (v, t) => `<div class="relit"><p class="note">${v.phase === "attente" ? "Une analyse automatique tourne déjà, la tienne part juste après." : "Je relis tes machines et je compare avec les failles connues."}</p><div class="tank fine"><i style="--v:${v.attendu && v.depuis ? Math.min(95, (100 * Math.max(0, t - v.depuis)) / v.attendu).toFixed(1) : 8}"></i></div></div>`;
const nb = (n, mot, pluriel = `${mot}s`) => (n ? `${n} ${n > 1 ? pluriel : mot}` : "");
function bilan(v, t) {
  if (v.erreur) return `<p class="note wn">Dernière relecture en échec : ${phrase(v.erreur)}.</p>`; if (!v.bilan) return "";
  const b = v.bilan, l = [nb(b.resolues, "corrigée"), nb(b.ameliorees, "améliorée"), nb(b.nouvelles, "nouvelle"), nb(b.aggravees, "aggravée"), nb(b.incertaines, "à confirmer", "à confirmer")].filter(Boolean);
  return `<p class="note">Relecture ${quand(v.fini, t)} : ${l.length ? ET.format(l) : "rien n'a changé"}.</p>`;
}
function onglFailles(m, ui) {
  const f = m.securite.failles, c = f.comptes, h = ui["sec.h"] || "", v = f.verif; if (!f.lu) return tete("Les failles", "Premier relevé en cours, environ deux minutes après un démarrage.", "failles");
  const l = f.actions.filter((a) => !h || a.machine === h), titre = c.critique ? `${c.critique} correction${s1(c.critique)} urgente${s1(c.critique)}` : f.actions.length ? "Rien d'urgent" : "Aucune faille connue";
  const vieux = [...new Set(f.actions.filter((a) => !a.lisible).map((a) => a.lieu))], mots = `${f.logiciels.vus === null ? "" : `${f.logiciels.vus} logiciels suivis, relevé `}${f.logiciels.vus === null ? "Relevé " : ""}${quand(f.t, m.t)}.${vieux.length ? ` ${ET.format(vieux)} éteint${s1(vieux.length)} : d'avant l'arrêt.` : ""}`;
  const appareil = (nom) => m.lan.appareils.find((a) => a.nom === nom);
  const maison = [...f.maison.failles.map((x) => [x.appareil, `${x.produit || "Logiciel"}, ${x.n} faille${s1(x.n)}${x.sure ? "" : ", version à confirmer"}`, "wn"]), ...f.maison.attention.map((x) => [x.appareil, x.titre, "wn"])];
  return tete(titre, mots, "failles")
    + `<section class="card" style="--i:1">${radar(l)}<div class="outils">${segments("sec.h", h, [["", "Toutes"], ...Object.entries(MACHINES)], "Machine")}</div>
      <div class="lignes">${(ui["sec.tout"] ? l : l.slice(0, COURTE)).map(ligneFaille).join("")}</div>${l.length ? "" : `<p class="note">Rien à corriger ici.</p>`}${v.enCours ? avance(v, m.t) : bilan(v, m.t)}
      <footer>${replie(ui, "sec.tout", COURTE, l.length)}<button class="b2" data-reverifie=""${v.enCours ? " disabled" : ""}>${v.enCours ? '<i class="roue"></i>Relecture' : `${ic("relance")}Tout revérifier`}</button></footer><p class="dit" role="status"></p></section>`
    + (f.fins.length ? `<section class="card" style="--i:2"><h3>Versions qui ne sont plus suivies</h3><ul class="faitslignes">${f.fins.map((x) => `<li><span class="tt"><b>${esc(x.composant)} ${esc(x.version)}</b><small>${esc([x.conteneur, x.lieu].filter(Boolean).join(", "))}</small></span><em class="${x.finie ? "wn" : ""}">${x.finie ? (x.depuis === null ? "finie" : `finie depuis ${jours(x.depuis)}`) : x.branche ? `la ${esc(x.branche)} existe` : "en retard"}</em></li>`).join("")}</ul></section>` : "")
    + (maison.length ? `<section class="card" style="--i:3"><h3>Appareils de la maison</h3><div class="lignes">${maison.map(([nom, mot, k]) => { const a = appareil(nom); return a ? ligne("appareil", a.cle, ic(a.icone), k, nom, mot) : `<div class="ligne fixe-l"><span class="badge ${k}">${ic("alerte")}</span><span class="tt"><b>${esc(nom)}</b><small>${esc(mot)}</small></span></div>`; }).join("")}</div></section>` : "");
}

/* ---------- onglet « Internet » ---------- */
export const RISQUE = { eleve: ["cr", "À regarder", "#ff5a5f"], moyen: ["wn", "À surveiller", "#ffb547"], faible: ["", "Attendu", "#4A9EFF"] };
const FILTRES = { "": ["Toutes", () => true], eleve: ["À regarder", (d) => d.risque === "eleve"], nouvelles: ["Nouvelles", (d) => d.nouvelle], horsue: ["Hors d'Europe", (d) => d.horsUE] };
/* destinations retenues par les réglages de la page : la liste et le globe lisent la même */
export function destinations(m, ui) {
  const l = m.securite.sorties.dest, q = sansAccent(ui["net.q"] || "").trim(), f = Object.hasOwn(FILTRES, ui["net.f"] || "") ? ui["net.f"] || "" : "", p = ui["net.pays"] || "";
  return l.filter(q ? (d) => sansAccent([d.nom, d.org, d.pays, ...d.domaines, ...d.sources.map((s) => s.nom)].join(" ")).includes(q) : FILTRES[f][1]).filter((d) => !p || d.code === p);
}
const ligneSortie = (d) => ligne("sortie", d.id, `<b class="code-pays">${esc(d.code || "?")}</b>`, RISQUE[d.risque][0], d.nom, [d.sources[0] ? d.sources[0].nom : "", d.sources.length > 1 ? `et ${d.sources.length - 1} autre${s1(d.sources.length - 1)}` : "", d.domaines[0] || d.pays].filter(Boolean).join(", ").replace(", et", " et"), d.nouvelle ? '<em class="puce">Nouvelle</em>' : undefined);
const etatCert = (d) => (d.cert === null ? "" : d.cert < 0 ? "certificat périmé" : `certificat : ${jours(d.cert)}`);
const ligneSite = (d) => ligne("site", d.nom, ic(d.repond === false ? "alerte" : "internet"), d.repond === false ? "cr" : d.cert !== null && d.cert < 14 ? "wn" : d.repond === null ? "gris" : "vert", d.nom, d.repond === null ? `${d.lieu} éteint, prévu` : [d.repond ? `vers ${d.vers || d.lieu}` : "ne répond pas", etatCert(d)].filter(Boolean).join(", "));
function onglInternet(m, ui) {
  const o = m.securite.sorties, a = m.securite.ouvert, c = o.comptes, f = ui["net.f"] || "", q = ui["net.q"] || "", p = ui["net.pays"] ? o.pays.find((x) => x.code === ui["net.pays"]) : null;
  const sites = a.domaines.length ? `<section class="card" style="--i:3"><h3>Ouvert vers chez toi</h3><div class="lignes">${(ui["net.sites"] ? a.domaines : a.domaines.slice(0, 4)).map(ligneSite).join("")}</div>${a.domaines.length > 4 ? `<footer>${replie(ui, "net.sites", 4, a.domaines.length)}</footer>` : ""}</section>` : "";
  const distants = a.distants.length ? `<section class="card" style="--i:4"><h3>Tes appareils reliés à distance</h3><ul class="faitslignes">${a.distants.map((x) => `<li><i class="point ${x.enLigne ? "ok" : "off"}"></i><span class="tt"><b>${esc(x.nom)}</b><small>${esc(x.systeme)}${x.cle !== null && x.cle - m.t < 21 * 86400 ? `, clé à renouveler ${x.cle > m.t ? `dans ${duree(x.cle - m.t)}` : "maintenant"}` : ""}</small></span><em>${x.enLigne ? (x.direct ? "lien direct" : x.relais ? "par un relais" : "en ligne") : x.vu === null ? "absent" : `vu ${quand(x.vu, m.t)}`}</em></li>`).join("")}</ul></section>` : "";
  if (!o.lu) return tete("Ce qui passe par Internet", "Premier relevé en cours.", "internet") + sites + distants;
  const l = destinations(m, ui), mots = `${c.dest} service${s1(c.dest)} contacté${s1(c.dest)}${c.risque ? `, ${c.risque} à regarder` : ", rien de suspect"}. Relevé à ${heure(o.t)}.${o.muettes.length ? ` Sans ${ET.format(o.muettes)}, pas relu${s1(o.muettes.length)}.` : ""}`;
  return tete(c.pays === null ? "Ce qui sort d'ici" : `Tes machines parlent à ${c.pays} pays`, mots, "internet")
    + o.constats.map((x) => `<section class="card alarme" style="--i:1"><span class="badge wn">${ic("alerte")}</span><div class="tt"><b>${phrase(x.titre)}</b><small>${phrase(x.detail)}</small></div></section>`).join("")
    + `<section class="card" style="--i:2"><div class="outils"><div class="pastilles">${p ? `<button data-regle="net.pays" data-val="" aria-pressed="true">${esc(p.nom)}${ic("fermer")}</button>` : Object.entries(FILTRES).map(([k, [nom, garde]]) => { const n = o.dest.filter(garde).length; return n || !k || k === f ? `<button data-regle="net.f" data-val="${k}" aria-pressed="${!q && k === f}"${["eleve", "nouvelles"].includes(k) && n ? ' class="ambre"' : ""}>${nom}<small>${n}</small></button>` : ""; }).join("")}</div>
      <label class="champ petit">${ic("cherche")}<input type="search" data-cherche="net.q" value="${esc(q)}" placeholder="Chercher" aria-label="Chercher une destination"></label></div>
      ${l.length ? `<div class="lignes">${(ui["net.tout"] || q || p ? l : l.slice(0, 6)).map(ligneSortie).join("")}</div>` : `<p class="note">Aucune destination ne correspond.</p>`}
      <footer>${q || p ? "" : replie(ui, "net.tout", 6, l.length)}</footer><details class="bloc" data-garde="qui-sort:${o.sources.length}"><summary>Qui sort le plus</summary><ul class="faitslignes">${o.sources.slice(0, 12).map((s) => `<li><span class="tt"><b>${esc(s.nom)}</b><small>${esc(s.lieu)}, ${s.pays} pays</small></span><em class="${RISQUE[s.risque][0]}">${s.n} destination${s1(s.n)}</em></li>`).join("")}</ul>${o.note ? `<p class="note">${phrase(o.note)}</p>` : ""}</details>
      ${o.credit ? `<p class="credit">${esc(o.credit)}</p>` : ""}</section>` + sites + distants;
}

/* ---------- onglet « Les ports » ---------- */
const PORTEE = { internet: ["Depuis Internet", "cr"], reseau: ["Depuis toute la maison", "bleu"], tailscale: ["Depuis tes appareils reliés à distance", "vert"], autre: ["Autres interfaces", "gris"], docker: ["Entre conteneurs seulement", "gris"], local: ["Dans la machine seulement", "gris"] };
const tuile = (p) => `<button class="tuile ${PORTEE[p.portee][1]}${p.reserve ? " reserve" : ""}" data-ouvre="portouvert" data-id="${esc(p.cle)}"><b>${p.port}${p.base ? `<i title="Base de données">${ic("disque")}</i>` : ""}</b><small>${esc(p.qui || p.service || "?")}</small></button>`;
function onglPorts(m, ui) {
  const h = MACHINES[ui["pt.h"]] ? ui["pt.h"] : "nas", x = m.securite.ports[h], q = sansAccent(ui["pt.q"] || "").trim(), choix = `<div class="outils">${segments("pt.h", h, Object.entries(MACHINES), "Machine")}<label class="champ petit">${ic("cherche")}<input type="search" data-cherche="pt.q" value="${esc(ui["pt.q"] || "")}" placeholder="Port ou service" aria-label="Chercher un port"></label></div>`;
  const etat = m.machines[h].etat;
  if (x.etat !== "lu") return tete("Les ports ouverts", "Qui écoute, et pour qui.", "ports") + `<section class="card" style="--i:1">${choix}<p class="note">${etat !== "marche" && etat !== "inconnu" ? `${MACHINES[h]} : ${ETATS[etat][0]}. Pas de relevé.` : x.etat === "attente" ? "Premier relevé en cours." : `Pas de relevé : ${phrase(x.erreur || "la machine ne répond pas")}.`}</p></section>`;
  const tous = x.liste || [], l = tous.filter((p) => !q || sansAccent([p.port, p.service, p.qui, ...p.domaines].join(" ")).includes(q)), bases = tous.filter((p) => p.base && ["reseau", "internet"].includes(p.portee)).length;
  const dits = [x.conflits.length ? `${x.conflits.length} conflit${s1(x.conflits.length)}` : "", bases ? `${bases} base${s1(bases)} de données visible${s1(bases)} dans la maison` : ""].filter(Boolean);
  return tete(`${x.n ?? tous.length} ports sur ${MACHINES[h]}`, dits.length ? `${majuscule(ET.format(dits))}.` : "Aucun conflit, aucune base de données exposée.", "ports")
    + `<section class="card" style="--i:1">${choix}${x.conflits.map((k) => `<div class="alarme dans"><span class="badge ${k.grave ? "cr" : "wn"}">${ic("alerte")}</span><div class="tt"><b>Port ${k.port} demandé deux fois</b><small>${phrase(k.texte)}</small></div></div>`).join("")}
      ${x.liste === null ? '<div class="attend" style="--n:1"></div>' : Object.entries(PORTEE).map(([k, [mot]]) => { const ici = l.filter((p) => p.portee === k); return ici.length ? `<h4>${mot}<em>${ici.length}</em></h4><div class="tuiles">${ici.map(tuile).join("")}</div>` : ""; }).join("") || `<p class="note">Aucun port ne correspond.</p>`}</section>`
    + (x.bandes.length ? `<section class="card" style="--i:2"><h3>Trouver un port libre</h3>${x.bandes.map((b) => `<div class="libres"><span>${esc(b.nom)}</span>${b.exemples.slice(0, 5).map((p) => `<button class="puce" data-copier="${p}">${p}</button>`).join("") || '<small class="note">aucun</small>'}</div>`).join("")}
      <form class="libre" data-machine="${h}" data-garde="libre:${h}"><label class="champ petit">${ic("prise")}<input name="de" inputmode="numeric" pattern="[0-9]*" maxlength="5" placeholder="À partir du port" aria-label="À partir du port"></label><button class="b2">Chercher</button><div class="sortie" role="status"></div></form><p class="note">Clique sur un numéro pour le copier.</p></section>` : "");
}

const VUES_SECURITE = { failles: onglFailles, internet: onglInternet, ports: onglPorts };
export const securite = (m, ui = {}) => VUES_SECURITE[ongletSecurite(ui)](m, ui);

/* ---------- fiches ---------- */
/* « corrigé » n'est écrit que si le serveur a relu la machine et n'y trouve plus la faille (infradash/vulns.py) */
const VERDICT = { corrige: ["ok", "Corrigé", "La faille a disparu du dernier relevé."], incertain: ["wn", "À confirmer", "Elle n'apparaît plus, mais tout n'a pas pu être relu."], ameliore: ["ok", "Mieux, mais pas fini", "Il reste des failles, moins ou moins graves."], toujours: ["wn", "Toujours là", "Rien n'a changé depuis la dernière relecture."], aggrave: ["cr", "Plus grave qu'avant", "De nouvelles failles sont connues."] };
function verdict(v, id) {
  if (!v.cible || v.cible.id !== id || v.enCours) return ""; const [k, mot, suite] = VERDICT[v.cible.mot], c = v.cible;
  return `<div class="alarme dans ${k}"><span class="badge ${k === "ok" ? "vert" : k}">${ic(k === "ok" ? "ok" : "alerte")}</span><div class="tt"><b>${mot}</b><small>${phrase(c.pourquoi ? `${majuscule(c.pourquoi)}.` : suite)}${c.mot !== "incertain" && !c.relue ? " La machine n'a pas été relue en direct." : ""}${c.sauvegarde ? " Versions lues dans la sauvegarde de la nuit : revérifie demain." : ""}</small></div></div>`;
}
const SANS_MAJ = /immich/i;
function ficheFaille(m, id) {
  const s = m.securite.failles, v = s.verif, f = s.actions.find((x) => x.id === id);
  const bouton = (mot) => (v.enCours && v.visee === id ? avance(v, m.t) : `<footer><button class="b2" data-reverifie="${esc(id)}"${v.enCours ? " disabled" : ""}>${ic("relance")}${mot}</button></footer>`) + '<p class="dit" role="status"></p>';
  if (!f) return v.cible && v.cible.id === id ? entete(ic("bouclier"), v.cible.mot === "corrige" ? "vert" : "wn", v.cible.titre || "Correction", v.cible.lieu) + verdict(v, id) + (v.cible.mot === "corrige" ? "" : bouton("Revérifier")) : "";
  const [classe, prio] = PRIORITE[f.priorite], x = f.tache && m.travaux.taches.find((k) => k.cle === f.tache), immich = f.genre !== "exposition" && SANS_MAJ.test([f.titre, f.conteneur, ...f.conteneurs].join(" "));
  const commandes = !immich && f.commandes.length ? f.commandes.map(commande).join("") : "";
  return entete(ic(x ? "maj" : "bouclier"), classe, f.titre, `${[f.lieu, f.conteneur].filter(Boolean).join(", ")}. Priorité ${prio.toLowerCase()}.`) + verdict(v, id)
    + `<div class="mesures ${f.cible ? "trois" : "deux"}"><div class="mesure"><span>Installé</span><b class="court">${esc(f.version || "–")}</b></div>${f.cible ? `<div class="mesure"><span>Corrigé dans</span><b class="court">${esc(f.cible)}</b></div>` : ""}<div class="mesure${f.critiques ? " alerte" : ""}"><span>Failles</span><b>${f.n || "–"}</b></div></div>`
    + (f.remede ? `<p class="dire">${phrase(f.remede)}</p>` : "") + (f.majeure ? '<p class="note wn">Changement de version majeure : lis les notes de version et sauvegarde d\'abord.</p>' : "")
    + (immich ? "<p class=\"note wn\">Immich ne se met pas à jour d'ici : InfraDash ne peut pas vérifier que tes photos et leur base sont sauvegardées.</p>" : "")
    + faits([["Exposition", phrase(majuscule(EXPOSE[f.exposition])) + (f.ou ? ` <small>${esc(f.ou)}</small>` : "")], ["Attaques", f.exploitee ? '<span class="cr">Déjà exploitée ailleurs dans le monde</span>' : ""], ["Sans correctif", f.sansCorrectif ? `${f.sansCorrectif} faille${s1(f.sansCorrectif)}, à attendre` : ""], ["Relevé", f.lisible ? "" : `${f.lieu} est éteint : versions d'avant l'arrêt`]])
    + (x ? `<h3>${x.role === "toi" ? "Dans ta liste" : "InfraDash peut s'en charger"}</h3><div class="lignes">${ligneTache(x)}</div>` : "")
    + (commandes ? (x && x.role !== "toi" ? `<details class="bloc" data-garde="cmd:${esc(id)}"><summary>Commandes exactes</summary>${commandes}</details>` : `<h3>À lancer toi-même</h3>${commandes}`) : "")
    + (f.detail === null ? (f.n ? `<h3>Les failles</h3><div class="attend" style="--n:1"></div>` : "") : f.detail.length ? `<details class="bloc" data-garde="cve:${esc(id)}:${f.detail.length}"><summary>${f.detail.length > 1 ? `Les ${f.detail.length} failles` : "La faille"}</summary><ul class="faitslignes">${f.detail.map((k) => `<li><span class="tt"><b>${phrase(k.titre || k.id)}</b><small>${esc(k.id)}${k.exploitee ? ", déjà exploitée" : ""}${k.sansCorrectif ? ", pas encore de correctif" : ""}</small></span><em class="${PRIORITE[k.priorite][0]}">${nombre(k.gravite, 1)}</em></li>`).join("")}</ul><p class="note">À droite : la gravité officielle, sur 10.</p></details>` : "")
    + bouton(x ? "Revérifier" : "C'est corrigé, revérifier");
}

function ficheSortie(m, id) {
  const d = m.securite.sorties.dest.find((x) => x.id === id); if (!d) return ""; const [classe, mot] = RISQUE[d.risque];
  const source = (s) => { const c = m.parc.conteneurs.find((k) => k.id === `${s.machine}/${s.nom}`), fin = `<em class="val">${s.conns} connexion${s1(s.conns)}</em>`; return c ? ligne("conteneur", c.id, ic("conteneur"), "", s.nom, s.lieu, fin) : ligne("machine", m.machines[s.machine] ? s.machine : "nas", ic("server"), "gris", s.nom, s.lieu, fin); };
  return entete(`<b class="code-pays">${esc(d.code || "?")}</b>`, classe, d.nom, `${[d.org && d.org !== d.nom ? d.org : "", d.region, d.pays].filter(Boolean).join(", ")}. ${mot}.`)
    + (d.pourquoi ? `<p class="dire">${phrase(d.pourquoi)}</p>` : "")
    + (d.sources.length ? `<h3>Qui lui parle</h3><div class="lignes">${d.sources.filter((s) => m.machines[s.machine]).map(source).join("")}</div>` : "")
    + faits([["Adresses", d.domaines.map(esc).join("<br>")], ["Port", d.ports.join(", ")], ["Hors d'Europe", d.horsUE ? "Oui" : "Non"], ["Vue depuis", d.depuis === null ? "" : d.nouvelle ? "Aujourd'hui" : quand(d.depuis, m.t)], ["Position", d.flottante ? "Approximative : ce service répond depuis plusieurs pays" : ""]])
    + (d.bloquer.length ? `<h3>Pour la couper</h3>${d.bloquer.map((b) => `<section class="bloc"><p>${phrase(b.comment || b.ou)}</p>${b.regle ? commande(b.regle) : ""}${b.effet ? `<p class="note">Ce que ça change : ${phrase(b.effet.charAt(0).toLowerCase() + b.effet.slice(1))}</p>` : ""}</section>`).join("")}<p class="note">InfraDash ne bloque rien lui-même : la règle est à poser par toi.</p>` : "");
}

function ficheSite(m, nom) {
  const d = m.securite.ouvert.domaines.find((x) => x.nom === nom); if (!d) return ""; const c = m.parc.conteneurs.find((k) => k.id === `${d.machine}/${d.vers}`), siennes = m.travaux.taches.filter((x) => x.cle.includes(d.nom) || x.membres.some((k) => k.includes(d.nom)));
  return enTete(d.repond === false ? "cr" : d.repond === null ? "off" : d.cert !== null && d.cert < 14 ? "wn" : "ok", esc(d.nom), d.repond === null ? `${d.lieu} est éteint, prévu : le site revient avec lui.` : d.repond ? "Publié sur Internet, il répond." : `Publié sur Internet, mais il ne répond pas${d.code ? ` (erreur ${d.code})` : ""}.`)
    + `<div class="mesures deux"><div class="mesure"><span>Réponse</span><b>${nombre(d.ms, 0, " ms")}</b></div><div class="mesure${d.cert !== null && d.cert < 14 ? " alerte" : ""}"><span>Certificat valable</span><b>${d.cert === null ? "–" : jours(d.cert)}</b></div></div>`
    + (siennes.length ? `<div class="lignes">${siennes.map(ligneTache).join("")}</div>` : "")
    + `<h3>Ce qu'il y a derrière</h3><div class="lignes">${c ? ligne("conteneur", c.id, ic("conteneur"), "", c.nom, c.lieu) : m.machines[d.machine] ? ligne("machine", d.machine, ic("server"), "gris", d.vers || d.lieu, `${d.lieu}${d.port === null ? "" : `, port ${d.port}`}`) : `<p class="note">${esc(d.vers || "Machine inconnue")}</p>`}</div>`
    + faits([["Port", d.port === null ? "" : d.port], ["Certificat émis par", esc(d.autorite)]]);
}

function fichePort(m, cle) {
  const h = cle.split("/")[0], x = MACHINES[h] && m.securite.ports[h], p = x && x.liste && x.liste.find((k) => k.cle === cle); if (!p) return "";
  const c = m.parc.conteneurs.find((k) => k.id === `${h}/${p.qui}`), k = x.conflits.find((z) => z.port === p.port && z.proto === p.proto), sites = m.securite.ouvert.domaines.filter((d) => p.domaines.includes(d.nom));
  return enTete(k ? "cr" : p.portee === "internet" || (p.base && p.portee === "reseau") ? "wn" : p.reserve ? "off" : "ok", `Port ${p.port}${p.proto === "udp" ? " UDP" : ""}`, `${esc([p.service, MACHINES[h]].filter(Boolean).join(", "))}. ${PORTEE[p.portee][0]}.`)
    + (k ? `<p class="dire wn">${phrase(k.texte)}</p>` : p.reserve ? '<p class="dire">Réservé par un conteneur arrêté : il le reprendra à son démarrage.</p>' : "")
    + (p.base && ["reseau", "internet"].includes(p.portee) ? `<p class="dire">Base de données joignable par tous les appareils de la maison. Si seules tes applications s'en servent, publie-la sur la machine elle-même :</p>${commande(`"127.0.0.1:${p.port}:<port du conteneur>"`)}<p class="note">À changer dans le fichier compose, puis recréer le conteneur. Une application sur une autre machine ne la verrait plus.</p>` : "")
    + `<h3>Qui écoute</h3><div class="lignes">${c ? ligne("conteneur", c.id, ic("conteneur"), "", c.nom, c.lieu) : ligne("machine", h, ic("server"), "gris", p.qui || "Programme non identifié", `${p.docker ? "Conteneur" : "Système"}, ${MACHINES[h]}`)}${sites.map(ligneSite).join("")}</div>`;
}

export const FICHES_SECURITE = { faille: ficheFaille, sortie: ficheSortie, site: ficheSite, portouvert: fichePort };
