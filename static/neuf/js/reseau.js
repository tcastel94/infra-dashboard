/* InfraDash, nouvelle interface : le réseau de la maison traduit pour l'écran. Deux sources du serveur, recoupées ici :
     slow.lan_inventory + slow.lan_scan : les appareils vus (infradash/lan.py) ;
     derived.flowmap                    : qui échange avec qui, et combien (infradash/flowmap.py).
   Fonctions pures, contrôlées par tools/test-neuf.mjs. Tout débit sort en Mb/s ; entre deux sens, c'est le plus fort qui compte, partout.

   appareil : { cle, nom, ip, piece, famille, icone, present, machine, lien, via, port, signal, rssi, acces, ms, vitesse, marque, hote,
                inconnu, nouveau, confiance, note, ports, vu, depuis, preuves, sur, perso, autres }
   échange  : { cle, a, b, usage, noms, aller, retour, mbps, estime } ; a et b : une machine du dessin, « internet », ou la clé d'un appareil */
import { objet, liste, texte, textes, nombre } from "./lire.js";

/* usage d'un échange -> [nom, couleur]. Les mêmes couleurs servent aux rubans 3D, aux listes et aux pastilles. */
export const USAGES = { video: ["Vidéo", "#F0489E"], web: ["Web", "#3B8CFF"], fichiers: ["Fichiers", "#F5C542"], services: ["Services", "#8FF2E2"], na: ["Non identifié", "#8894A8"] };
/* les machines que l'écran dessine : nom affiché, et fiche à ouvrir */
export const MACHINES_RESEAU = { internet: ["Internet", "routeur", ""], routeur: ["Routeur", "routeur", ""], nas: ["NAS", "machine", "nas"], switch: ["Switch", "switch", ""], homelab: ["Homelab", "machine", "homelab"],
  clawhost: ["clawhost", "machine", "clawhost"], ha: ["Home Assistant", "port", "ha"], tempo: ["tempo-pi", "tempo", ""], repeteur: ["Répéteur", "port", "repeteur"] };
/* par où passe le câble de chaque machine : enfant -> parent */
export const PARENT = { internet: "routeur", nas: "routeur", switch: "routeur", homelab: "switch", clawhost: "switch", ha: "switch", tempo: "switch", repeteur: "switch" };
export const SIGNAL_FAIBLE = 1;   // barres, sur 4

const DU_SERVEUR = { box: "routeur", repeater: "repeteur", mobile: "internet", vps: "internet" };   // noms du serveur -> noms du dessin
const ici = (n) => DU_SERVEUR[n] || n, mb = (octets) => (octets * 8) / 1e6;
const SANS_NOM = "Appareil inconnu", simple = (s) => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();

/* ---------- appareils ---------- */
/* puissance reçue, en dBm (toujours négative : -50 excellent, -80 mauvais) -> barres de 1 à 4 */
export const signal = (rssi) => (rssi === null ? null : rssi >= -55 ? 4 : rssi >= -65 ? 3 : rssi >= -75 ? 2 : 1);

/* la machine du dessin que cet appareil EST, s'il en est une */
function machineDe(d, nom, tempo) {
  const sw = objet(d.sw);
  if (["nas", "homelab", "clawhost", "ha"].includes(d.infra)) return d.infra;
  if (d.infra === "box") return "routeur";
  if (/tempo.?pi/i.test(nom) || (tempo && sw.port === tempo && sw.role === "direct")) return "tempo";
  if (d.cat !== "Réseau") return null;
  return /\bswitch\b|\bdgs-/i.test(nom) ? "switch" : /r[ée]p[ée]teur|repeater|extender/i.test(nom) ? "repeteur" : null;
}
/* Un appareil que personne n'a nommé s'annonce parfois par un identifiant (UUID, suite hexadécimale, adresse) : illisible, donc pas un nom.
   La marque le remplace, l'identifiant reste dans la fiche. Le suffixe du réseau (« .home », « .local ») saute ; un nom choisi à la main ne change jamais. */
const TECHNIQUE = /^([0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}|[0-9a-f]{16,}|([0-9a-f]{2}[:-]){5}[0-9a-f]{2}|(\d{1,3}\.){3}\d{1,3})$/i;
function nommer(d) {
  const brut = texte(d.name).trim(), marque = texte(d.vendor).split(",")[0].trim(), nom = d.custom_name === true ? brut : brut.replace(/\.(home|lan|local|localdomain|home\.arpa)$/i, "");
  return nom && nom !== SANS_NOM && (d.custom_name === true || !TECHNIQUE.test(nom)) ? { nom, anonyme: false, brut } : { nom: marque ? `Appareil ${marque}` : SANS_NOM, anonyme: true, brut: brut === SANS_NOM ? "" : brut };
}
function traduire(d, flux, tempo) {
  const { nom, anonyme, brut } = nommer(d), lk = objet(d.link), ap = objet(d.ap), sw = objet(d.sw), drapeaux = textes(d.flags), present = d.alive === true, rssi = nombre(ap.rssi);
  const lien = lk.type === "wired" ? "cable" : lk.type === "wifi" ? "wifi" : null, f = objet(flux.get(d.mac));
  const via = { box: "routeur", repeater: "repeteur", switch: "switch" }[f.via] || (lien === "cable" && sw.port && ["direct", "partagé"].includes(sw.role) ? "switch" : sw.role === "répéteur" ? "repeteur" : null);
  return {
    cle: d.mac, nom, anonyme, ip: texte(d.ip), piece: texte(d.room).trim(), famille: texte(d.cat) || "Autres", icone: texte(d.icon) || "unknown", present, machine: machineDe(d, nom, tempo),
    lien, via, port: via === "switch" ? nombre(sw.port) : null, signal: lien === "wifi" && present ? signal(rssi) : null, rssi, acces: [texte(ap.node), texte(ap.band)].filter((x) => x && x !== "?").join(", "),
    ms: present ? nombre(objet(d.rtt).avg) : null, vitesse: nombre(lk.speed_mbps), marque: texte(d.vendor), hote: texte(d.hostname) || (anonyme ? brut : ""),
    inconnu: drapeaux.includes("à identifier") || (d.known !== true && !d.infra), nouveau: d.is_new === true, confiance: d.trusted === true, note: texte(d.note),
    ports: liste(d.ports).filter((p) => nombre(p.port) !== null).map((p) => ({ port: nombre(p.port), service: texte(p.service), risque: texte(p.risk) })),
    vu: nombre(d.last_seen), depuis: nombre(d.first_seen), preuves: textes(lk.evidence), sur: texte(lk.confidence), perso: { icone: d.custom_icon === true, famille: !!d.auto_cat && d.auto_cat !== d.cat, nom: d.custom_name === true, lien: texte(d.custom_conn) }, autres: [],
  };
}
/* Un même appareil a souvent deux cartes réseau (câble et Wi-Fi), ou une ancienne adresse : le serveur voit alors deux appareils du même nom.
   On n'en garde qu'un si un seul au plus est allumé et si leurs pièces ne se contredisent pas ; les autres restent listés dans sa fiche. */
function regrouper(tous) {
  const parNom = new Map();
  for (const a of tous) { const k = a.anonyme ? a.cle : simple(a.nom) || a.cle; parNom.set(k, [...(parNom.get(k) || []), a]); }
  return [...parNom.values()].flatMap((g) => {
    const pieces = new Set(g.map((a) => a.piece).filter(Boolean));
    if (g.length < 2 || g.filter((a) => a.present).length > 1 || pieces.size > 1) return g;
    const [garde, ...autres] = [...g].sort((a, b) => b.present - a.present || !!b.machine - !!a.machine || (b.vu || 0) - (a.vu || 0));
    return [{ ...garde, piece: garde.piece || [...pieces][0] || "", machine: garde.machine || (autres.find((a) => a.machine) || {}).machine || null, autres }];
  });
}
/* un appareil par sa clé, y compris ceux repliés dans la fiche d'un autre ; objet vide s'il n'existe pas */
export const trouver = (r, cle) => r.appareils.find((a) => a.cle === cle) || r.appareils.flatMap((a) => a.autres).find((a) => a.cle === cle) || {};

/* une fiche ouverte -> sa place sur le plateau des flux : une machine du dessin, la clé d'un appareil, ou null */
export function noeudDe(m, genre, id) {
  if (genre === "appareil") { const a = m.lan.appareils.find((x) => x.cle === id || x.autres.some((y) => y.cle === id)); return a ? a.machine || a.cle : null; }
  if (genre === "disque") return "nas";
  const trouvees = Object.entries(MACHINES_RESEAU).filter(([n, [, g, i]]) => n !== "internet" && g === genre && i === String(id ?? ""));
  return trouvees.length ? trouvees[0][0] : null;
}

/* ---------- échanges ---------- */
/* à quoi sert un échange : l'application d'abord (un film sort en « https »), le protocole ensuite */
const PAR_APPLI = [["video", /film|jellyfin|plex|emby|frigate|kodi|camera|eufy/i], ["fichiers", /photo|immich|nextcloud|deluge|torrent|telechargement|download|sabnzbd|duplicati|syncthing|paperless|document|sauvegarde|backup/i]];
const PAR_PROTO = { media: "video", smb: "fichiers", ftp: "fichiers", nfs: "fichiers", torrent: "fichiers", http: "web", https: "web" };
const NOM_PROTO = { media: "Vidéo", smb: "Partage de fichiers", ftp: "FTP", nfs: "Partage de fichiers", torrent: "Torrent", http: "Pages web", https: "Pages web", dns: "DNS", ssh: "SSH", metrics: "Mesures", tailscale: "Tailscale", db: "Base de données", ai: "IA", domotique: "Domotique", probe: "Sondes" };
const CHEZ = { mobile: "Mobiles (Tailscale)", vps: "Serveur distant (Tailscale)" };
function usageDe(proto, app) {
  const a = app && PAR_APPLI.find(([, re]) => re.test(app));
  return a ? a[0] : PAR_PROTO[proto] || (NOM_PROTO[proto] || app ? "services" : "na");
}
function echanges(fm, cles) {
  const tas = new Map();
  const ajouter = (a, b, usage, nom, ab, ba, estime) => {
    if (!a || !b || a === b || ab === null || ba === null || ab + ba <= 0) return;
    const cle = `${a}|${b}|${usage}`, e = tas.get(cle) || { cle, a, b, usage, parts: new Map(), aller: 0, retour: 0, estime: false };
    e.aller += mb(ab); e.retour += mb(ba); e.estime = e.estime || estime; if (nom) e.parts.set(nom, (e.parts.get(nom) || 0) + ab + ba); tas.set(cle, e);
  };
  for (const f of liste(fm.flows)) {   // un bout « lan1 », « lan2 »… est un groupe d'appareils : compté plus bas, appareil par appareil
    if (!texte(f.a) || !texte(f.b) || /^lan\d+$/.test(f.a) || /^lan\d+$/.test(f.b) || ![f.a, f.b].every((x) => MACHINES_RESEAU[ici(x)])) continue;
    ajouter(ici(f.a), ici(f.b), usageDe(f.proto, texte(f.app)), CHEZ[f.b] || CHEZ[f.a] || texte(f.app) || NOM_PROTO[f.proto] || "", nombre(f.ab), nombre(f.ba), f.est === true);
  }
  for (const d of liste(fm.devices)) for (const k of liste(d.links)) {
    if (cles.has(d.id) && MACHINES_RESEAU[ici(k.host)]) ajouter(ici(k.host), cles.get(d.id), usageDe(k.proto, texte(k.app)), texte(k.app) || NOM_PROTO[k.proto] || "", nombre(k.ab), nombre(k.ba), k.est === true);
  }
  for (const p of liste(fm.tracks)) {   // ce que le câble transporte sans qu'on sache l'attribuer ; seulement au pied des machines, sinon il serait compté à chaque étage
    const a = ici(p.a), b = ici(p.b), gris = liste(p.strands).find((s) => s.proto === "na");
    if (gris && PARENT[b] === a && !["switch", "repeteur", "internet"].includes(b)) ajouter(a, b, "na", "", nombre(gris.ab), nombre(gris.ba), false);
  }
  return [...tas.values()].map(({ parts, ...e }) => ({ ...e, mbps: Math.max(e.aller, e.retour), noms: [...parts].sort((x, y) => y[1] - x[1]).map(([n]) => n) })).sort((x, y) => y.mbps - x.mbps);
}
/* débit de chaque machine : celui lu sur le port du switch s'il existe (le même que dans « Les câbles »), sinon celui de la carte des flux */
function noeuds(fm, ports) {
  const n = objet(fm.nodes), pistes = liste(fm.tracks), o = {};
  for (const k of Object.keys(MACHINES_RESEAU)) {
    const p = ports.find((x) => x.actif && x.bout === k), piste = pistes.find((x) => ici(x.b) === k && ici(x.a) === PARENT[k]), ab = piste && nombre(piste.ab), ba = piste && nombre(piste.ba);
    const serveur = nombre(objet(n[{ routeur: "box", repeteur: "repeater" }[k] || k]).rate);
    o[k] = p && p.mbps !== null ? p.mbps : piste && ab !== null && ba !== null ? mb(Math.max(ab, ba)) : serveur && ["routeur", "switch", "repeteur", "internet"].includes(k) ? mb(serveur) : null;
  }
  return o;
}

/* ---------- le tout ---------- */
export function lan(slow, der, { ports = [] } = {}) {
  const inv = objet(slow.lan_inventory), sc = objet(slow.lan_scan), pr = objet(sc.progress), dern = objet(sc.last), fm = objet(der.flowmap);
  const flux = new Map(liste(fm.devices).map((d) => [d.id, d])), tempo = (ports.find((p) => p.bout === "tempo") || {}).n;
  const appareils = regrouper(liste(inv.devices).filter((d) => texte(d.mac)).map((d) => traduire(d, flux, tempo))), lu = liste(inv.devices).length > 0;
  /* toutes les cartes d'un appareil mènent à lui ; une machine du dessin porte son nom court */
  const cles = new Map(appareils.flatMap((a) => [a, ...a.autres].map((x) => [x.cle, a.machine || a.cle])));
  const e = echanges(fm, cles), vifs = appareils.filter((a) => a.present), combien = (liste2, f) => (lu ? liste2.filter(f).length : null), par = new Map();
  for (const a of appareils) if (!a.machine) par.set(a.piece, [...(par.get(a.piece) || []), a]);
  const total = new Map(); for (const x of e) total.set(x.usage, (total.get(x.usage) || 0) + x.mbps);
  const fait = nombre(pr.done), sur = nombre(pr.total);
  return {
    lu, t: nombre(fm.t) ?? nombre(inv.t), appareils, echanges: e, noeuds: noeuds(fm, ports),
    usages: [...total].map(([id, mbps]) => ({ id, mbps })).sort((a, b) => b.mbps - a.mbps),
    pieces: [...par].map(([nom, l]) => ({ nom, appareils: l.map((a) => a.cle), presents: l.filter((a) => a.present).length, via: [...new Set(l.map((a) => a.via || "routeur"))],
      ondes: [...new Set(l.map((a) => a.via || "routeur"))].filter((v) => l.every((a) => (a.via || "routeur") !== v || a.lien === "wifi")) }))
      .sort((a, b) => !a.nom - !b.nom || b.appareils.length - a.appareils.length || a.nom.localeCompare(b.nom, "fr")),
    comptes: { total: lu ? appareils.length : null, presents: lu ? vifs.length : null, absents: lu ? appareils.length - vifs.length : null, cable: combien(vifs, (a) => a.lien === "cable"), wifi: combien(vifs, (a) => a.lien === "wifi"),
      faible: combien(vifs, (a) => a.signal !== null && a.signal <= SIGNAL_FAIBLE), sansPiece: combien(appareils, (a) => !a.machine && !a.piece), inconnus: combien(appareils, (a) => a.inconnu) },
    scan: { enCours: sc.status === "en_cours", phase: texte(pr.phase), pct: fait !== null && sur ? Math.round((100 * fait) / sur) : null, t: nombre(dern.t), vus: nombre(dern.alive), nouveaux: nombre(dern.new), duree: nombre(dern.duration_s), erreur: texte(sc.error) },
  };
}
