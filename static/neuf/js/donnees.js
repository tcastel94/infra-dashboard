/* InfraDash, nouvelle interface : le traducteur entre l'API et l'écran.
   L'écran et la scène 3D ne lisent que le modèle rendu ici, jamais la réponse brute de /api/state. C'est le rôle d'un reverse proxy :
   si une donnée change de nom ou de place côté serveur, il n'y a que ce fichier à corriger.
   Fonctions pures : ni page, ni réseau, ni horloge. Contrôles : node tools/test-neuf.mjs

   Règle d'or : une valeur absente vaut null (affichée « – »), jamais 0. Une machine muette n'a plus de chiffres : les derniers sont périmés.

   Ce qu'il y a à faire et les créneaux sont traduits à côté, dans travaux.js.

   Modele = {
     t, etat: { mot: "ok" | "attention" | "panne" | "inconnu", titre, phrase, machine: "nas" | "homelab" | "clawhost" | null },
     note: { globale, lettre, categories: [{ id, nom, note, lettre }] },          toujours les 5 catégories, dans l'ordre de scores.py
     machines: { nas, homelab, clawhost },                                        voir machine()
     disques: [{ nom, role: "donnees" | "parite" | "cache", to, pct, temp, defaut }],
     ports: [{ n, actif, mbps, bout, nom }],                                      [] si le switch n'a jamais été lu
     etatSwitch: "lu" | "muet" | "absent",                                        muet : derniers branchements connus, débits inconnus
     tempo: { jour, demain, joignable }, reseau: { down, up, ping }, onduleur: { batterie, minutes, secteur: true | false | null, statut },
     afaire: { now, week, later },
     travaux: voir travaux.js,
     facade: { switch, onduleur } }                                               modèles lus sur les appareils, écrits sur leur façade en 3D */

import { travaux } from "./travaux.js";

const objet = (v) => (v && typeof v === "object" && !Array.isArray(v) ? v : {});
const liste = (v) => (Array.isArray(v) ? v.filter((x) => x && typeof x === "object") : []);
const texte = (v) => (typeof v === "string" ? v : "");
/* nombre fini ou null ; accepte « 34 » et « 62.0 Minutes » (Unraid et l'onduleur écrivent leurs chiffres en texte) */
const nombre = (v) => {
  if (typeof v === "number") return Number.isFinite(v) ? v : null;
  const lu = typeof v === "string" ? parseFloat(v) : NaN;
  return Number.isFinite(lu) ? lu : null;
};
const part = (utilise, total) => (utilise === null || !total ? null : (100 * utilise) / total);
/* remplissage d'un disque, comme la colonne « Use% » de df : utilisé / (utilisé + libre). Le système réserve environ 5 % à root ; rapporté à
   la taille totale, un disque à 89 % s'afficherait à 85 %. Sans l'espace utilisé, il reste taille moins libre. */
const remplissage = (utilise, libre, total) => (utilise !== null && libre !== null ? part(utilise, utilise + libre) : utilise !== null ? part(utilise, total) : libre !== null && total ? part(total - libre, total) : null);

const NOMS = { nas: "NAS", homelab: "Homelab", clawhost: "clawhost" };
const CATEGORIES = [["sante", "Santé"], ["securite", "Sécurité"], ["resilience", "Résilience"], ["maintenance", "Maintenance"], ["confidentialite", "Confidentialité"]];
const JOURS = ["bleu", "blanc", "rouge"];
/* seules ces sources du centre d'alertes décrivent un service ou une machine qui ne marche plus ; une faille ou une prévision critique
   demande de l'attention, ce n'est pas une panne */
const SOURCES_PANNE = ["diagnostic", "supervision"];
/* constats que le serveur relève à travers le NAS : NAS éteint, ils ne valent rien. Copie de VIA_NAS (infradash/tempo.py), comparée par
   tools/test-neuf.mjs : si l'une change sans l'autre, le contrôle échoue */
export const VIA_NAS = /^(npm-|homepage-|home-assistant$|ip-change:|clawhost-ip$)/;
const SWITCH_MUET_S = 45;   // comme STALE_S dans infradash/switch.py : au-delà, les débits lus ne sont plus ceux du moment

/* ---------- machines ---------- */
function machine(id, { muette, connue, verdict, valeurs, jugee = true }) {
  const vide = { cpu: null, mem: null, temp: null, disque: null, uptime_s: null, conteneurs: null };
  if (!connue) return { nom: NOMS[id], etat: "inconnu", texte: "Pas encore de mesure.", ...vide };
  if (!muette) return { nom: NOMS[id], etat: "marche", texte: "", ...vide, ...valeurs };
  // machine muette : tempo-pi seul peut dire que c'est prévu (jour rouge). Le serveur publie son verdict 20 à 50 s après la coupure ;
  // d'ici là, ni « prévu » ni « panne ». jugee = false : machine que tempo-pi n'éteint jamais, son silence est une panne.
  const v = objet(verdict), etat = !v.etat ? (jugee ? "a_confirmer" : "panne") : ["prevu", "a_confirmer"].includes(v.etat) ? v.etat : "panne";
  return { nom: NOMS[id], etat, texte: texte(v.txt) || (jugee ? "Ne répond plus. Arrêt prévu ou panne : réponse dans une minute." : "Aucune réponse depuis la dernière lecture."), ...vide };
}

const compte = (conteneurs) => {
  if (!Array.isArray(conteneurs)) return null;
  const c = liste(conteneurs);
  return { actifs: c.filter((x) => x.state === undefined || x.state === "running").length, total: c.length };
};

function machines(live, slow, tempo) {
  const h = objet(live.homelab), n = objet(live.nas), c = objet(live.clawhost), cm = objet(c.metrics), cs = objet(slow.claw_ssh), ns = objet(slow.nas);
  const rf = objet(h.root_fs), capteurs = objet(ns.sensors), hotes = objet(tempo.hosts);
  // capteurs du NAS : « puce:étiquette ». La sonde du processeur d'abord ; à défaut une étiquette « CPU », jamais un ventilateur (« fan:… »)
  const sondes = Object.keys(capteurs).filter((k) => !k.startsWith("fan:")), cle = sondes.find((k) => /package id|tctl|tdie/i.test(k)) || sondes.find((k) => /cpu/i.test(k));
  let plein = 0, taille = 0;
  Object.values(objet(ns.disks)).forEach((d) => { const s = nombre(objet(d).fsSize); if (objet(d).type === "Data" && s) { taille += s; plein += s - (nombre(d.fsFree) || 0); } });
  const racine = liste(cs.df).find((d) => d.mount === "/") || {};
  return {
    nas: machine("nas", { connue: n.down === true || nombre(n.cpu) !== null, muette: n.down === true, verdict: hotes.nas,
      valeurs: { cpu: nombre(n.cpu), mem: nombre(n.mem), temp: cle ? nombre(capteurs[cle]) : null, disque: part(plein, taille),
        uptime_s: nombre(n.uptime) ?? nombre(ns.uptime), conteneurs: compte(live.nas_containers) } }),
    homelab: machine("homelab", { connue: h.down === true || nombre(h.cpu) !== null, muette: h.down === true, jugee: false,
      valeurs: { cpu: nombre(h.cpu), mem: nombre(h.mem), temp: nombre(objet(h.temps).cpu) || null,   // 0 : aucun capteur trouvé (infradash/homelab.py)
       
        disque: remplissage(nombre(rf.used), nombre(rf.free), nombre(rf.size)), uptime_s: nombre(h.uptime), conteneurs: compte(live.homelab_containers) } }),
    clawhost: machine("clawhost", { connue: !!c.t || c.up === true, muette: c.up !== true, verdict: hotes.clawhost,
      valeurs: { cpu: nombre(cm.cpu), mem: nombre(cm.mem), temp: null, disque: remplissage(nombre(racine.used), nombre(racine.free), nombre(racine.size)),
        uptime_s: nombre(cm.uptime) ?? nombre(cs.uptime_s), conteneurs: cs.docker_access === false ? null : compte(cs.containers) } }),
  };
}

/* ---------- disques du NAS : parités, disques de données, puis cache ---------- */
function disques(nasLent, lisible) {
  const rang = (k) => (k.startsWith("parity") ? 0 : /^disk\d+$/.test(k) ? 1 : 2), num = (k) => +(k.match(/\d+$/) || [1])[0];
  return Object.entries(objet(nasLent.disks)).filter(([k, d]) => ["Parity", "Data", "Cache"].includes(objet(d).type) && nombre(d.size))
    .sort(([a], [b]) => rang(a) - rang(b) || num(a) - num(b) || a.localeCompare(b))
    .map(([k, d]) => {
      const role = d.type === "Parity" ? "parite" : d.type === "Data" ? "donnees" : "cache", fs = nombre(d.fsSize);
      return { nom: role === "parite" ? `Parité ${num(k)}` : role === "donnees" ? `Disque ${num(k)}` : k.charAt(0).toUpperCase() + k.slice(1), role,
        to: (nombre(d.size) * 1024) / 1e12, pct: lisible && fs ? remplissage(nombre(d.fsUsed), nombre(d.fsFree), fs) : null,
        temp: lisible ? nombre(d.temp) : null, defaut: lisible && !!d.status && d.status !== "DISK_OK" };
    });
}

/* ---------- switch ---------- */
/* Ce qu'il y a au bout d'un câble, d'après le rôle et le libellé que le serveur donne au port. null : rien de branché. */
export function boutCable(port) {
  const role = objet(port).role, nom = texte(objet(port).label);
  if (!role) return null;
  if (role === "routeur") return "routeur";
  if (role === "répéteur") return "repeteur";
  if (role === "silencieux" || role === "inconnu") return "inconnu";
  const connu = [["ha", /home.?assistant|\bhaos\b/i], ["tempo", /tempo/i], ["clawhost", /claw/i], ["homelab", /homelab|netnode/i], ["nas", /\bnas\b|unraid/i]].find(([, re]) => re.test(nom));
  return connu ? connu[0] : "mur";
}

/* « ok », « error » (relevé manqué : le serveur garde les derniers ports) ou « off » (non configuré) */
function lireSwitch(sw, t) {
  if (!["ok", "error"].includes(sw.status) || !liste(sw.ports).length) return "absent";
  return sw.status === "error" && !(t - nombre(sw.t) <= SWITCH_MUET_S) ? "muet" : "lu";
}
function ports(sw, etat) {
  if (etat === "absent") return [];
  return liste(sw.ports).map((p) => {
    const rx = etat === "lu" ? nombre(p.rx_mbps) : null, tx = etat === "lu" ? nombre(p.tx_mbps) : null;
    return { n: p.n, actif: p.up === true, mbps: rx === null && tx === null ? null : Math.max(rx ?? 0, tx ?? 0), bout: boutCable(p), nom: texte(p.label) };
  });
}

/* Débit lisible, toujours en bits par seconde (kb/s, Mb/s ou Gb/s) : le reste de l'interface ne parle jamais en octets. */
export function debit(mbps) {
  if (mbps === null || mbps === undefined) return "–";
  const fr = (v, d) => v.toLocaleString("fr-FR", { minimumFractionDigits: 0, maximumFractionDigits: d });
  return mbps < 1 ? `${fr(mbps * 1000, 0)} kb/s` : mbps < 1000 ? `${fr(mbps, mbps < 100 ? 1 : 0)} Mb/s` : `${fr(mbps / 1000, 1)} Gb/s`;
}

/* ---------- état général : ce que dit la sphère ---------- */
function etatGeneral(m, alertes, tempo, afaire) {
  const toutes = Object.entries(m), avec = (e) => toutes.filter(([, x]) => x.etat === e);
  if (avec("inconnu").length === toutes.length) return { mot: "inconnu", titre: "Lecture en cours", phrase: "InfraDash n'a pas encore de mesure à montrer.", machine: null };
  // constats en pause : même règle que le serveur (todo._suspendu). La machine elle-même et l'array à déverrouiller restent annoncés.
  const suspendus = Array.isArray(tempo.suspendus) ? tempo.suspendus : [];
  const enPause = (a) => !/^(host-|nas-array-locked$)/.test(texte(a.key)) && (suspendus.includes(a.host) || (suspendus.includes("nas") && VIA_NAS.test(texte(a.key))));
  // une machine muette est déjà jugée avec tempo-pi : ses propres alertes ne comptent pas une seconde fois
  const vives = liste(alertes.active).filter((a) => a.level === "crit" && !a.acked && !enPause(a) && !["prevu", "a_confirmer"].includes(objet(m[a.host]).etat))
    .sort((a, b) => (nombre(b.first_seen) || 0) - (nombre(a.first_seen) || 0));
  const chez = (a) => (Object.hasOwn(m, a.host) ? a.host : null);   // machine concernée par une alerte, si c'en est une des trois
  const [morte] = avec("panne"), service = vives.find((a) => SOURCES_PANNE.includes(a.source)), [doute] = avec("a_confirmer");
  if (morte) return { mot: "panne", titre: `${morte[1].nom} ne répond pas`, phrase: morte[1].texte, machine: morte[0] };
  if (service) return { mot: "panne", titre: texte(service.title), phrase: texte(service.detail).slice(0, 180), machine: chez(service) };
  if (doute) return { mot: "attention", titre: `${doute[1].nom} : à confirmer`, phrase: doute[1].texte, machine: doute[0] };
  if (vives.length) return { mot: "attention", titre: texte(vives[0].title), phrase: texte(vives[0].detail).slice(0, 180) || "Alerte critique, sans arrêt de service.", machine: chez(vives[0]) };
  // « tout va bien » se mérite : pas avant que les trois machines et les alertes aient été lues (environ 70 s après un démarrage du serveur)
  const attendues = avec("inconnu").map(([, x]) => x.nom);
  if (attendues.length || !Array.isArray(alertes.active)) return { mot: "inconnu", titre: "Vérification en cours", phrase: attendues.length ? `Pas encore de mesure : ${attendues.join(" et ")}.` : "InfraDash vient de démarrer et vérifie encore tes services.", machine: null };
  if (afaire.now) return { mot: "attention", titre: afaire.now > 1 ? `${afaire.now} choses à faire maintenant` : "Une chose à faire maintenant", phrase: "Rien n'est en panne.", machine: null };
  const off = avec("prevu");
  if (off.length) return { mot: "ok", titre: "Tout est normal", phrase: `${off.map(([, x]) => x.nom).join(" et ")} : ${off[0][1].texte.charAt(0).toLowerCase()}${off[0][1].texte.slice(1)}`, machine: null };
  const actifs = toutes.reduce((s, [, x]) => s + (x.conteneurs ? x.conteneurs.actifs : 0), 0);
  return { mot: "ok", titre: "Tout tourne", phrase: actifs ? `${actifs} conteneur${actifs > 1 ? "s actifs" : " actif"}, aucune panne.` : "Aucune panne.", machine: null };
}

/* jour « AAAA-MM-JJ » à Paris : tempo-pi date ses couleurs ainsi */
const dateParis = (t) => new Date(t * 1000).toLocaleDateString("sv-SE", { timeZone: "Europe/Paris" });

/* ---------- le modèle ---------- */
export function modele(etat, maintenant) {
  const e = objet(etat), live = objet(e.live), slow = objet(e.slow), der = objet(e.derived), tempo = objet(der.tempo), sc = objet(der.scores), sg = objet(sc.global);
  const m = machines(live, slow, tempo), nasLent = objet(slow.nas), lisible = m.nas.etat === "marche", ups = lisible ? objet(nasLent.ups) : {}, sp = objet(slow.speedtest);
  const cpt = objet(objet(der.todo).counts), afaire = { now: nombre(cpt.now), week: nombre(cpt.week), later: nombre(cpt.later) };
  const notes = new Map(liste(sc.categories).map((c) => [c.id, c])), mb = (v) => (nombre(v) === null ? null : v / 1e6);
  const t = nombre(e.t) ?? maintenant, sw = objet(slow.switch), etatSwitch = lireSwitch(sw, t), statut = texte(ups.STATUS);
  // relevé de la veille (tempo-pi muet depuis hier) : ses couleurs ne sont plus celles d'aujourd'hui
  const dateLue = texte(objet(slow.tempo).date), perime = dateLue !== "" && dateLue !== dateParis(t), jour = (j) => (!perime && JOURS.includes(j) ? j : "inconnu");
  return {
    t, etat: etatGeneral(m, objet(der.alerts), tempo, afaire),
    note: { globale: nombre(sg.score), lettre: texte(sg.grade) || null,
      categories: CATEGORIES.map(([id, nom]) => { const c = objet(notes.get(id)); return { id, nom, note: nombre(c.score), lettre: texte(c.grade) || null }; }) },
    machines: m, disques: disques(nasLent, lisible), ports: ports(sw, etatSwitch), etatSwitch,
    tempo: { jour: jour(tempo.couleur), demain: jour(tempo.demain), joignable: tempo.ok === true },
    reseau: { down: mb(sp.download), up: mb(sp.upload), ping: nombre(objet(objet(live.latency).internet).ms) },
    onduleur: { batterie: nombre(ups.BCHARGE), minutes: nombre(ups.TIMELEFT), secteur: /ONLINE/.test(statut) ? true : /ONBATT/.test(statut) ? false : null, statut },
    afaire, travaux: travaux(slow, der, t),
    facade: { switch: texte(sw.model).trim(), onduleur: texte(ups.MODEL).trim() },
  };
}

/* ---------- serveur injoignable ----------
   Rend deux modèles. « panneau » garde les derniers chiffres, que la feuille de style grise, sous un titre qui dit la coupure.
   « scene » éteint la baie : vue de loin, une baie calme et bleue voudrait dire « tout va bien ».
   heure : celle du dernier message (« 21:14 »), ou null si aucun n'est arrivé. */
export function horsLigne(m, heure) {
  const etat = { mot: "inconnu", titre: "Déconnecté", phrase: heure ? `Dernier état connu à ${heure} : « ${m.etat.titre} ».` : "InfraDash ne répond pas.", machine: null };
  return { panneau: { ...m, etat }, scene: { ...modele({}, m.t), etat, facade: m.facade, etatSwitch: m.etatSwitch === "absent" ? "absent" : "muet",
    disques: m.disques.map((d) => ({ ...d, pct: null, temp: null, defaut: false })), ports: m.ports.map((p) => ({ ...p, mbps: null })) } };
}
