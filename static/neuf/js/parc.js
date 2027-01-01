/* InfraDash, nouvelle interface : ce que portent les machines (conteneurs, sauvegardes, array du NAS, carte graphique, système).
   Partie du traducteur (donnees.js l'appelle). Fonctions pures. Contrôles : node tools/test-neuf.mjs
   Règle : une machine éteinte n'a plus de conteneurs à montrer, et une valeur absente vaut null, jamais 0.

   Parc = {
     conteneurs: [{ id: "nas/nom", nom, machine, lieu, etat: "malade" | "demarre" | "marche" | "arrete", description, image, projet, statut,
                    cpu, mem, recu, emis, ports: [n] }],            les malades d'abord, puis par mémoire ; octets et octets/s
     sauvegardes: [{ id, nom, niveau: "ok" | "wn" | "cr", derniere, probleme, contenu, destination, horaire, methode, taille, ecart, copies, total }],
     array: { demarre, disques, deplaceur, controle: { pct, reste } | null, dernier, erreurs } | null,
     gpu: { nom, charge, temp, memoire, total, watts } | null,
     systeme: { nas, homelab, clawhost: [[nom, valeur]] }, partitions: { nas, homelab, clawhost: [{ nom, pct, utilise, taille }] },
     gestes: Map(id -> { id, nom, modifie, question, note }) }      actions sans danger du catalogue (actions.py), disponibles en ce moment */
import { MACHINES } from "./travaux.js";
import { objet, liste, texte, nombre, part, remplissage } from "./lire.js";

const positif = (v) => (nombre(v) > 0 ? nombre(v) : null);
const ports = (v) => [...new Set((texte(v).match(/(\d+)->/g) || []).map((x) => Number(x.slice(0, -2))))].sort((a, b) => a - b);

function etatConteneur(c) {
  if (c.state !== undefined && c.state !== "running") return "arrete";
  return c.health === "unhealthy" ? "malade" : c.health === "starting" ? "demarre" : "marche";
}
const RANG = { malade: 0, demarre: 1, marche: 2, arrete: 3 };
function conteneur(machine, c) {
  const etat = etatConteneur(c), vit = etat !== "arrete", net = vit && c.net_measured !== false;
  return { id: `${machine}/${c.name}`, nom: c.name, machine, lieu: MACHINES[machine], etat, description: texte(c.desc), image: texte(c.image), projet: texte(c.project), statut: texte(c.status),
    cpu: vit ? nombre(c.cpu) : null, mem: vit ? positif(c.mem) : null, recu: net ? nombre(c.rx) : null, emis: net ? nombre(c.tx) : null, ports: ports(c.ports) };
}
function conteneurs(live, slow, machines) {
  const claw = new Map(liste(objet(objet(live.clawhost).metrics).containers).map((c) => [c.name, c]));
  // clawhost : la liste complète vient du relevé SSH (toutes les 10 min), les mesures du relevé en direct
  const l = { nas: liste(live.nas_containers), homelab: liste(live.homelab_containers), clawhost: liste(objet(slow.claw_ssh).containers).map((c) => ({ ...c, ...claw.get(c.name) })) };
  return Object.entries(l).filter(([m]) => machines[m].etat === "marche").flatMap(([m, cs]) => cs.filter((c) => typeof c.name === "string" && c.name).map((c) => conteneur(m, c)))
    .sort((a, b) => RANG[a.etat] - RANG[b.etat] || (b.mem ?? -1) - (a.mem ?? -1) || a.nom.localeCompare(b.nom));
}

const NIVEAUX = { ok: "ok", warn: "wn", crit: "cr" };
const sauvegardes = (b) => liste(objet(b).chains).filter((c) => c.id).map((c) => ({ id: String(c.id), nom: texte(c.label) || String(c.id), niveau: NIVEAUX[c.status] || "cr", derniere: nombre(c.last_time), probleme: texte(c.problem), contenu: texte(c.src),
  destination: texte(c.dest), horaire: texte(c.when), methode: texte(c.method), taille: positif(c.last_size), ecart: nombre(c.size_delta), copies: nombre(c.count), total: positif(c.total) }))
  .sort((a, b) => "cr wn ok".indexOf(a.niveau) - "cr wn ok".indexOf(b.niveau));

function array(a, t) {
  if (!texte(a.mdState)) return null;
  const pos = nombre(a.mdResyncPos) || 0, total = nombre(a.mdResyncSize) || nombre(a.mdResync), debut = nombre(a.sbSynced), ecoule = debut ? t - debut : 0;
  // vitesse moyenne depuis le départ ; les 10 premières minutes, elle ne veut rien dire
  const reste = pos > 0 && total && ecoule > 600 ? ((total - pos) * ecoule) / pos : null;
  return { demarre: a.mdState === "STARTED", disques: nombre(a.mdNumDisks), deplaceur: a.shareMoverActive === "yes", controle: pos > 0 && total ? { pct: (100 * pos) / total, reste } : null,
    dernier: pos > 0 ? null : debut || null, erreurs: nombre(a.sbSyncErrs) };
}

const partition = (nom, d) => ({ nom, utilise: nombre(d.used), taille: nombre(d.size), pct: remplissage(nombre(d.used), nombre(d.free), nombre(d.size)) });
const oui = (v) => (v === true ? "oui" : v === false ? "non" : "");
const attente = (n) => (nombre(n) === null ? "" : n ? `${n} en attente` : "à jour");

export function parc(live, slow, der, machines, t) {
  const nas = objet(slow.nas), hl = objet(slow.homelab), cs = objet(slow.claw_ssh), marche = (m) => machines[m].etat === "marche", g = objet(nas.gpu), a = objet(objet(live.nas).array);
  const systeme = {
    nas: [["Système", texte(a.version) && `Unraid ${a.version}`], ["Processeur", texte(nas.cpu_model).replace(/Intel\(R\) Core\(TM\) | CPU/g, "")], ["Machines virtuelles", liste(nas.vms).map((v) => `${texte(v.name)} (${texte(v.state)})`).join(", ")]],
    homelab: [["Noyau", texte(hl.kernel)], ["Mises à jour", attente(objet(slow.homelab_apt).pending)], ["Redémarrage conseillé", oui(hl.reboot_required)]],
    clawhost: [["Système", texte(cs.os)], ["Noyau", texte(cs.kernel)], ["Mises à jour", attente(cs.n_upgradable)], ["Redémarrage conseillé", oui(cs.reboot_required)], ["Services en échec", Array.isArray(cs.failed_units) ? cs.failed_units.map(String).join(", ") || "aucun" : ""]],
  };
  const catalogue = Object.values(objet(objet(der.actions).actions)).filter((x) => x && typeof x.id === "string" && x.available !== false);
  return {
    conteneurs: conteneurs(live, slow, machines), sauvegardes: sauvegardes(der.backups), array: marche("nas") ? array(a, t) : null,
    gpu: marche("nas") && texte(g.name) ? { nom: g.name, charge: nombre(g.util), temp: nombre(g.temp), memoire: nombre(g.mem_used), total: nombre(g.mem_total), watts: nombre(g.power) } : null,
    systeme: Object.fromEntries(Object.entries(systeme).map(([m, l]) => [m, marche(m) ? l.filter(([, v]) => v) : []])),
    partitions: { nas: marche("nas") ? liste(objet(slow.nas_sched).df).map((d) => partition(texte(d.target), d)) : [], homelab: marche("homelab") ? liste(hl.mounts).map((d) => partition(texte(d.target), d)) : [],
      clawhost: marche("clawhost") ? liste(cs.df).map((d) => partition(texte(d.mount), d)) : [] },
    gestes: new Map(catalogue.map((x) => [x.id, { id: x.id, nom: texte(x.title), modifie: x.kind === "change", question: texte(x.confirm), note: texte(x.about) }])),
  };
}
