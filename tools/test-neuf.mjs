/* Contrôles de la nouvelle interface (static/neuf) qui ne demandent ni serveur, ni navigateur, ni machine.
   Lancer : node tools/test-neuf.mjs      Sortie : une ligne par contrôle, code retour 1 au premier échec. */
import { readFileSync } from "node:fs";
let n = 0;
const controle = (nom, ok) => { n++; console.log((ok ? "ok    " : "ÉCHEC ") + nom); if (!ok) process.exit(1); };
const depuis = (chemin) => import(new URL("../static/" + chemin, import.meta.url));
/* jeu d'exemple inventé (static/demo/neuf-*.json), relu à chaque appel : un contrôle peut le modifier sans gêner les autres */
const exemple = (nom) => JSON.parse(readFileSync(new URL(`../static/demo/neuf-${nom}.json`, import.meta.url), "utf8"));

/* ---------- three.js figé ---------- */
const T = await depuis("vendor/three-0.188.0.min.js");
controle("three : version 188", T.REVISION === "188");
controle("three : modules complémentaires", ["RoundedBoxGeometry", "EffectComposer", "RenderPass", "UnrealBloomPass", "OutputPass", "Reflector"].every((k) => typeof T[k] === "function"));

/* ---------- donnees.js : l'état de l'API devient un modèle ---------- */
const { modele, horsLigne, boutCable, debit, VIA_NAS } = await depuis("neuf/js/donnees.js");
const vide = modele({}, 0), calme = modele(exemple("calme"), 0), rouge = modele(exemple("rouge"), 0), panne = modele(exemple("panne"), 0);
controle("état vide : inconnu, et aucune valeur à 0", vide.etat.mot === "inconnu" && vide.machines.nas.cpu === null && vide.ports.length === 0 && vide.note.globale === null && vide.reseau.down === null);
controle("calme : tout tourne", calme.etat.mot === "ok" && calme.machines.nas.etat === "marche" && calme.note.categories.length === 5);
controle("calme : valeurs traduites", calme.machines.nas.cpu === 8.2 && calme.machines.nas.temp === 44 && calme.machines.homelab.disque === 56 && Math.round(calme.machines.clawhost.disque) === 72
  && calme.machines.nas.conteneurs.actifs === 3 && calme.machines.nas.conteneurs.total === 4 && calme.reseau.down === 620 && calme.onduleur.minutes === 62);
controle("disques : ordre, rôle, remplissage", calme.disques.map((d) => d.nom).join() === "Parité 1,Parité 2,Disque 1,Disque 2,Disque 3,Disque 4,Cache" && calme.disques[0].pct === null
  && Math.round(calme.disques[4].pct) === 88 && calme.disques[5].temp === null && Math.round(calme.disques[0].to) === 8);
controle("jour rouge : arrêt prévu, pas une panne", rouge.machines.nas.etat === "prevu" && rouge.machines.clawhost.etat === "prevu" && rouge.etat.mot === "ok");
controle("jour rouge : anciens chiffres effacés", rouge.machines.nas.cpu === null && rouge.machines.nas.conteneurs === null && rouge.disques.every((d) => d.pct === null && d.temp === null) && rouge.onduleur.minutes === null);
const eMuet = exemple("rouge"); eMuet.derived.tempo.hosts.nas.etat = "a_confirmer"; eMuet.derived.tempo.suspendus = ["clawhost"];
const muet = modele(eMuet, 0);
controle("tempo-pi muet : à confirmer", muet.machines.nas.etat === "a_confirmer" && muet.etat.mot === "attention");
const eImprevu = exemple("rouge"); eImprevu.derived.tempo.hosts.nas.etat = "imprevu"; eImprevu.derived.tempo.suspendus = [];
controle("machine muette sans arrêt prévu : panne", modele(eImprevu, 0).machines.nas.etat === "panne" && modele(eImprevu, 0).etat.mot === "panne" && /NAS/.test(modele(eImprevu, 0).etat.titre));
controle("panne : titre de l'alerte de service, pas celui de la faille", panne.etat.mot === "panne" && panne.etat.titre === "photos-exemple : unhealthy");
controle("panne d'un service : la machine concernée est désignée", panne.etat.machine === "nas" && modele(eImprevu, 0).etat.machine === "nas" && calme.etat.machine === null && vide.etat.machine === null);
const eRetard = exemple("rouge"); eRetard.derived.tempo.hosts.nas.etat = "retard";
controle("machine pas revenue après le rallumage : panne", modele(eRetard, 0).machines.nas.etat === "panne");
/* le NAS vient de se taire : le serveur ne publie le verdict de tempo-pi que 20 à 50 s plus tard */
const eTot = exemple("calme"); eTot.live.nas = { down: true };
const tot = modele(eTot, 0);
controle("machine muette, verdict pas encore publié : à confirmer, pas une panne", tot.machines.nas.etat === "a_confirmer" && tot.etat.mot === "attention" && tot.machines.nas.texte !== "");
const eHl = exemple("calme"); eHl.live.homelab = { down: true };
controle("Homelab muet : tempo-pi ne l'éteint jamais, c'est une panne", modele(eHl, 0).machines.homelab.etat === "panne");
/* alertes mises en pause : même règle que infradash/alerts.py et infradash/todo.py */
const alerte = (key, host, title) => ({ key, host, title, level: "crit", acked: false, source: "diagnostic", sources: ["diagnostic"], detail: "", first_seen: 1 });
const eArray = exemple("calme"); eArray.derived.tempo.suspendus = ["nas"]; eArray.derived.alerts.active = [alerte("nas-array-locked", "nas", "Array du NAS arrêté : passphrase à saisir")];
controle("array à déverrouiller : annoncé, même quand les constats du NAS sont en pause", modele(eArray, 0).etat.mot === "panne" && /Array du NAS/.test(modele(eArray, 0).etat.titre) && modele(eArray, 0).etat.machine === "nas");
const eNpm = exemple("rouge"); eNpm.derived.alerts.active = [alerte("npm-502:exemple", "internet", "exemple : 502")];
controle("jour rouge : un constat relevé à travers le NAS éteint n'est pas une panne", modele(eNpm, 0).etat.mot === "ok");
controle("constats relevés à travers le NAS : même liste que le serveur", readFileSync(new URL("../infradash/tempo.py", import.meta.url), "utf8").includes(`VIA_NAS = re.compile(r"${VIA_NAS.source}")`));
/* rien n'est « tout va bien » tant que tout n'a pas été lu */
const eDebut = exemple("calme"); delete eDebut.derived.alerts;
controle("alertes pas encore calculées : vérification en cours", modele(eDebut, 0).etat.mot === "inconnu" && /Vérification/.test(modele(eDebut, 0).etat.titre));
const eDemi = exemple("calme"); delete eDemi.live.nas;
controle("une machine pas encore lue : vérification en cours, et elle est nommée", modele(eDemi, 0).etat.mot === "inconnu" && /NAS/.test(modele(eDemi, 0).etat.phrase));
const eDemiPanne = exemple("panne"); delete eDemiPanne.live.clawhost;
controle("une panne déjà connue passe avant la vérification", modele(eDemiPanne, 0).etat.mot === "panne");
/* serveur injoignable */
const perdu = horsLigne(calme, "21:14");
controle("déconnecté : le titre le dit, avec l'heure du dernier état", /Déconnecté/.test(perdu.panneau.etat.titre) && perdu.panneau.etat.phrase.includes("21:14") && perdu.panneau.etat.mot === "inconnu" && perdu.panneau.machines.nas.cpu === 8.2);
controle("déconnecté : la baie s'éteint, sans aucun chiffre", perdu.scene.etat.mot === "inconnu" && perdu.scene.machines.nas.cpu === null && perdu.scene.machines.nas.etat !== "marche" && perdu.scene.note.globale === null
  && perdu.scene.ports.length === 16 && perdu.scene.ports.every((p) => p.mbps === null) && perdu.scene.etatSwitch !== "lu" && perdu.scene.disques.length === 7 && perdu.scene.disques.every((d) => d.pct === null) && perdu.scene.onduleur.minutes === null);
controle("déconnecté avant le premier message : pas d'heure inventée", !/\d/.test(horsLigne(vide, null).panneau.etat.phrase));
const eAcq = exemple("panne"); eAcq.derived.alerts.active.forEach((a) => { a.acked = true; });
controle("alerte acquittée : plus une panne", modele(eAcq, 0).etat.mot === "attention");
const eFaille = exemple("panne"); eFaille.derived.alerts.active.pop(); eFaille.derived.todo.counts.now = 0;
controle("faille critique seule : attention, pas panne", modele(eFaille, 0).etat.mot === "attention" && /Faille/.test(modele(eFaille, 0).etat.titre));
const eSans = exemple("calme"); eSans.slow.switch.ports.forEach((p) => { p.rx_mbps = p.tx_mbps = null; });
const sansDebit = modele(eSans, 0);
controle("premier relevé du switch : débit inconnu, pas 0", sansDebit.ports.length === 16 && sansDebit.ports.every((p) => p.mbps === null));
/* infradash/switch.py : « error » garde les derniers ports ; les débits passent à null après 45 s */
const eSw = exemple("calme"); Object.assign(eSw.slow.switch, { status: "error", t: eSw.t - 20 });
controle("switch : un relevé manqué ne retire aucun câble", modele(eSw, 0).ports.length === 16 && modele(eSw, 0).etatSwitch === "lu" && modele(eSw, 0).ports.some((p) => p.mbps > 0));
eSw.slow.switch.t = eSw.t - 60;
controle("switch muet : branchements gardés, débits inconnus", modele(eSw, 0).ports.length === 16 && modele(eSw, 0).etatSwitch === "muet" && modele(eSw, 0).ports.every((p) => p.mbps === null));
const eSwNon = exemple("calme"); eSwNon.slow.switch = { status: "off", ports: [] };
controle("switch non configuré : aucun port", modele(eSwNon, 0).ports.length === 0 && modele(eSwNon, 0).etatSwitch === "absent");
/* valeurs trompeuses que le serveur peut vraiment envoyer */
const eUps = exemple("calme"); eUps.slow.nas.ups.STATUS = "COMMLOST";
controle("onduleur : liaison perdue n'est pas une coupure de courant", modele(eUps, 0).onduleur.secteur === null && modele(eUps, 0).onduleur.statut === "COMMLOST");
eUps.slow.nas.ups.STATUS = "ONBATT";
controle("onduleur : sur batterie", modele(eUps, 0).onduleur.secteur === false && calme.onduleur.secteur === true);
const eTemp = exemple("calme"); eTemp.slow.nas.sensors = { "fan:nct-isa-0a20:CPU Fan": 900, "nct-isa-0a20:CPUTIN": 31, "coretemp-isa-0000:Package id 0": 62 };
controle("température du NAS : celle du processeur, ni un ventilateur ni un capteur voisin", modele(eTemp, 0).machines.nas.temp === 62);
const eZero = exemple("calme"); eZero.live.homelab.temps.cpu = 0; eZero.slow.claw_ssh.docker_access = false;
controle("capteur absent ou Docker illisible : inconnu, pas 0", modele(eZero, 0).machines.homelab.temp === null && modele(eZero, 0).machines.clawhost.conteneurs === null);
const eHier = exemple("calme"); eHier.slow.tempo = { ok: false, date: "2023-11-13" };
controle("couleur Tempo de la veille : inconnue aujourd'hui", modele(eHier, 0).tempo.jour === "inconnu" && calme.tempo.jour === "bleu");
eHier.slow.tempo.date = "2023-11-14"; controle("couleur Tempo du jour : gardée", modele(eHier, 0).tempo.jour === "bleu");
controle("débits en bits", debit(0.25) === "250 kb/s" && debit(5.49) === "5,5 Mb/s" && debit(2500) === "2,5 Gb/s" && debit(null) === "–" && debit(0) === "0 kb/s");
controle("Home Assistant reconnu sous le nom de son système", boutCable({ role: "appareils", label: "HAOS" }) === "ha" && boutCable({ role: "appareils", label: "haos-exemple" }) === "ha" && boutCable({ role: "appareils", label: "Chaos" }) === "mur");
/* comme df : utilisé / (utilisé + libre). Le système garde environ 5 % pour root ; compter cette réserve comme de la place libre rassure à tort */
const eReserve = exemple("calme"); eReserve.slow.claw_ssh.df = [{ mount: "/", size: 1000, used: 850, free: 100 }]; eReserve.live.homelab.root_fs = { size: 1000, free: 400, used: 550 };
Object.assign(Object.values(eReserve.slow.nas.disks).find((d) => d.type === "Cache"), { fsSize: "1000", fsFree: "450", fsUsed: "540" });
const reserve = modele(eReserve, 0);
controle("remplissage des disques : même calcul que df", Math.round(reserve.machines.clawhost.disque) === 89 && Math.round(reserve.machines.homelab.disque) === 58 && reserve.disques.at(-1).pct.toFixed(1) === "54.5");
eReserve.live.homelab.root_fs = { size: 1000, free: 400 };
controle("remplissage sans l'espace utilisé : taille moins libre", modele(eReserve, 0).machines.homelab.disque === 60);
controle("bout du câble", boutCable({ role: "routeur" }) === "routeur" && boutCable({ role: "répéteur" }) === "repeteur" && boutCable({ role: "machine", label: "Homelab" }) === "homelab"
  && boutCable({ role: "machine", label: "clawhost" }) === "clawhost" && boutCable({ role: "appareils", label: "Home Assistant" }) === "ha" && boutCable({ role: "appareils", label: "tempo-pi" }) === "tempo"
  && boutCable({ role: "silencieux" }) === "inconnu" && boutCable({ role: "appareils", label: "Imprimante" }) === "mur" && boutCable({ role: null }) === null);
const eTordu = { live: { nas: [], homelab: null, nas_containers: {}, latency: 3 }, slow: { nas: { disks: [] }, switch: { status: "ok", ports: null } }, derived: { alerts: { active: "x" }, tempo: null, scores: { categories: null } } };
controle("état incohérent : ne plante pas", ["inconnu", "attention", "ok", "panne"].includes(modele(eTordu, 0).etat.mot));

/* ---------- travaux.js : ce qu'il y a à faire, les créneaux, la nuit ---------- */
const texteDe = (h) => h.replace(/<[^>]*>/g, " ").replace(/\s+/g, " ");
const tr = calme.travaux, tache = (m, cle) => m.travaux.taches.find((x) => x.cle === cle);
controle("travaux vides : rien d'inventé", vide.travaux.taches.length === 0 && vide.travaux.creneaux.length === 0 && vide.travaux.nuit.lignes.length === 0 && vide.travaux.execution === null);
controle("rôle de chaque tâche : InfraDash, programmée, ou toi", tache(calme, "maj:lot1").role === "infradash" && tache(calme, "parity-tuning").role === "infradash" && tache(calme, "maj:apt").role === "programme"
  && ["offsite", "maj:unraid", "ups-shutdown", "cause:db-lan"].every((c) => tache(calme, c).role === "toi"));
const lot = tache(calme, "maj:lot1").interventions[0];
controle("intervention : contenu, durée, créneaux, retour arrière annoncés", lot.contenu.length === 3 && lot.minutes === 25 && lot.creneaux.length === 2 && lot.creneaux[0].debut > calme.t && /remise/.test(lot.retour) && lot.coupure !== "");
/* l'agenda fait foi : la file « À faire » n'est recalculée que toutes les 20 à 30 s */
const ePris = exemple("calme"); ePris.derived.agenda.entries.unshift({ ...ePris.derived.agenda.entries[0], id: "c0ffee000009", item_id: "lot:nas:app:1", title: "Lot de 3", host: "nas" });
controle("créneau tout juste validé : la tâche n'est plus proposée", tache(modele(ePris, 0), "maj:lot1").role === "programme" && tache(modele(ePris, 0), "maj:lot1").interventions[0].creneau === "c0ffee000009" && modele(ePris, 0).travaux.creneaux.length === 2);
const eAnnule = exemple("calme"); eAnnule.derived.agenda.entries[0].status = "annulé";
controle("créneau annulé : la tâche est de nouveau proposée", tache(modele(eAnnule, 0), "maj:apt").role === "infradash" && modele(eAnnule, 0).travaux.creneaux.length === 0);
/* Immich : « Redémarrer » est le seul bouton possible tant que la sauvegarde des photos ne se vérifie pas d'ici */
const eImm = exemple("calme"); eImm.slow.maint.items[1].titles[1] = "Mettre à jour Immich"; eImm.derived.todo.items[1].runs[0].titles[1] = "Mettre à jour Immich";
const imm = tache(modele(eImm, 0), "maj:lot1");
controle("Immich : aucune mise à jour à lancer, et la raison est donnée", imm.role === "toi" && imm.interventions.length === 0 && /sauvegard/.test(imm.bloque));
const eImmR = exemple("calme"); eImmR.slow.maint.items[0].title = eImmR.derived.todo.items[0].runs[0].title = "Redémarrer le conteneur immich_server (unhealthy)";
controle("Immich : redémarrer reste possible", tache(modele(eImmR, 0), "container:documents-exemple:unhealthy").role === "infradash");
const eSansPlan = exemple("calme"); delete eSansPlan.slow.maint; eSansPlan.derived.todo.items[1].runs[0].title = "Mettre à jour Immich";
controle("Immich : pas de bouton non plus quand le genre d'action est inconnu", tache(modele(eSansPlan, 0), "maj:lot1").interventions.length === 0);
const eNon = exemple("calme"); eNon.derived.agenda.caps.enabled = false;
controle("exécution désactivée sur le serveur : on le sait", modele(eNon, 0).travaux.execution === false && calme.travaux.execution === true);
controle("créneaux finis depuis moins de 24 h, avec leur état", tr.finis.length === 1 && tr.finis[0].etat === "fait" && tr.finis[0].commandes[0].titre.includes("films-exemple"));
const eVieux = exemple("calme"); eVieux.derived.agenda.entries[1].start -= 2 * 86400; eVieux.derived.agenda.entries[1].result.finished -= 2 * 86400;
controle("créneau fini il y a deux jours : plus affiché", modele(eVieux, 0).travaux.finis.length === 0);
controle("titres : sans la parenthèse technique", tr.finis[0].titre === "Redémarrer films-exemple" && lot.titre === "Lot de 3 mises à jour d'images");
controle("nuit : tâches regroupées par heure, sans les désactivées ni le bruit", tr.nuit.taches === 8 && tr.nuit.lignes.find((l) => l.titres.length === 2).titres[0] === "Analyse de la bibliothèque" && !JSON.stringify(tr.nuit).includes("désactivée") && !JSON.stringify(tr.nuit).includes("fréquent"));
controle("nuit : 22 h à 8 h, heure de Paris", new Date(tr.nuit.debut * 1000).toISOString() === "2023-11-14T21:00:00.000Z" && tr.nuit.fin - tr.nuit.debut === 36000);
const eMidi = exemple("calme"); eMidi.t += 12 * 3600; controle("en journée : la nuit qui vient", new Date(modele(eMidi, 0).travaux.nuit.debut * 1000).toISOString() === "2023-11-15T21:00:00.000Z");
const eMatin = exemple("calme"); eMatin.t += 4 * 3600; controle("à 3 h du matin : la nuit en cours", new Date(modele(eMatin, 0).travaux.nuit.debut * 1000).toISOString() === "2023-11-14T21:00:00.000Z");
controle("jour rouge : conseils en pause annoncés avec leurs machines", rouge.travaux.pause.n === 6 && rouge.travaux.pause.machines.join() === "clawhost,NAS");
const eTravauxTordus = exemple("calme"); eTravauxTordus.derived.todo = { items: [null, 3, { key: 4 }, { key: "x", runs: "a", steps: {}, safe: [null] }], parked: "b" }; eTravauxTordus.derived.agenda = { entries: [{}, null] }; eTravauxTordus.slow.maint = { items: [null, {}] }; eTravauxTordus.derived.jobs = { jobs: [{ runs24: "x" }, null] };
controle("travaux incohérents : ne plante pas", modele(eTravauxTordus, 0).travaux.taches.length === 1);

/* ---------- parc.js : conteneurs, sauvegardes, disques dur et détails des machines ---------- */
const pc = calme.parc, ct = (m, id) => m.parc.conteneurs.find((c) => c.id === id);
controle("parc vide : rien d'inventé", vide.parc.conteneurs.length === 0 && vide.parc.sauvegardes.length === 0 && vide.parc.array === null && vide.parc.gpu === null && vide.parc.gestes.size === 0);
controle("conteneurs : les trois machines, le malade d'abord, puis les plus gros", pc.conteneurs.length === 8 && pc.conteneurs[0].nom === "documents-exemple" && pc.conteneurs[0].etat === "malade" && pc.conteneurs[1].nom === "films-exemple" && pc.conteneurs.at(-1).etat === "arrete");
controle("conteneur de clawhost : état lu en SSH, mesures prises en direct", ct(calme, "clawhost/projet-exemple").cpu === 2.1 && ct(calme, "clawhost/projet-exemple").image === "exemple/projet:1");
controle("conteneur sans mesure du réseau : inconnu, pas 0", ct(calme, "homelab/mesures-exemple").recu === null && ct(calme, "nas/films-exemple").emis === 7800000);
controle("conteneur arrêté : aucune mesure", ct(calme, "nas/ancien-exemple").mem === null && ct(calme, "nas/ancien-exemple").cpu === null);
controle("jour rouge : pas de conteneurs d'une machine éteinte", rouge.parc.conteneurs.every((c) => c.machine === "homelab") && rouge.parc.array === null);
controle("ports publiés : numéros seuls", ct(calme, "nas/films-exemple").ports.join() === "8096");
controle("sauvegardes : niveau, âge, prochaine nuit", pc.sauvegardes.length === 3 && pc.sauvegardes[0].niveau === "cr" === false && pc.sauvegardes.find((x) => x.id === "appdata").niveau === "wn" && Math.round((calme.t - pc.sauvegardes.find((x) => x.id === "homelab").derniere) / 3600) === 20);
controle("array : contrôle de parité en cours, avancement", pc.array.demarre === true && Math.round(pc.array.controle.pct) === 41 && pc.array.erreurs === 0);
const eFixe = exemple("calme"); eFixe.live.nas.array.mdResyncPos = "0"; controle("array : pas de contrôle en cours", modele(eFixe, 0).parc.array.controle === null);
controle("carte graphique et détails système", pc.gpu.total === 12288 && pc.systeme.homelab.some(([k, v]) => k === "Redémarrage conseillé" && v === "oui") && pc.systeme.clawhost.some(([, v]) => v.includes("Ubuntu")));
controle("gestes : seulement ceux du moment", pc.gestes.has("parity-pause") && !pc.gestes.has("parity-resume") && pc.gestes.get("smart").modifie === false);
const eParcTordu = exemple("calme"); eParcTordu.live.nas_containers = [null, 3, { name: 4 }, { name: "x" }]; eParcTordu.derived.backups = { chains: [null, {}] }; eParcTordu.derived.actions = { actions: [1] }; eParcTordu.slow.nas_sched = { df: "a" }; eParcTordu.live.nas.array = null;
controle("parc incohérent : ne plante pas", modele(eParcTordu, 0).parc.conteneurs.some((c) => c.nom === "x"));

/* ---------- historique.js : note jour par jour, alertes, journal ---------- */
const hs = calme.historique;
controle("historique vide : rien d'inventé", vide.historique.notes.length === 0 && vide.historique.journal.length === 0 && vide.historique.alertes === null);
controle("note jour par jour, du plus ancien au plus récent", hs.notes.length === 30 && hs.notes.at(-1).note === 84.3 && hs.notes[0].t < hs.notes[1].t && Math.round((hs.notes[1].t - hs.notes[0].t) / 86400) === 1);
controle("ce qui coûte des points, le plus cher d'abord", hs.pertes.get("securite")[0].perte === 16 && hs.pertes.get("securite")[0].conseil.length > 0 && hs.pertes.get("sante").length === 2);
controle("journal : le plus récent d'abord, machine nommée", hs.journal[0].t > hs.journal.at(-1).t && hs.journal[0].lieu === "NAS" && hs.journal.find((e) => e.machine === "lan").lieu === "Réseau");
controle("alertes : actives et résolues", hs.alertes.actives.length === 0 && hs.alertes.resolues.length === 1 && hs.alertes.resolues[0].resolue === 1699892000 && panne.historique.alertes.actives.length > 0);
const eHistTordu = exemple("calme"); eHistTordu.events = [null, 3, { t: "x" }, { t: 5, title: 4 }]; eHistTordu.derived.scores.history = [null, { date: "hier", global: "x" }, 4]; eHistTordu.derived.scores.categories[0].items = "x"; eHistTordu.derived.alerts.active = [null, {}];
controle("historique incohérent : ne plante pas", modele(eHistTordu, 0).historique.notes.length === 0);

/* ---------- connexion.js : lecture en direct ---------- */
const { fusion, fraicheur, doitRecharger } = await depuis("neuf/js/connexion.js");
controle("fraîcheur : 6 s et 20 s", fraicheur(5) === "direct" && fraicheur(6) === "ralenti" && fraicheur(19) === "ralenti" && fraicheur(20) === "coupe");
controle("message partiel : garde les données lentes", fusion({ slow: { a: 1 }, live: { x: 1 } }, { live: { x: 2 } }, false).slow.a === 1);
controle("message partiel : garde les mesures absentes du message", fusion({ live: { x: 1, y: 1 } }, { live: { x: 2 } }, false).live.y === 1 && fusion({ live: { x: 1 } }, { live: { x: 2 } }, false).live.x === 2);
controle("message complet : remplace tout", fusion({ slow: { a: 1 }, live: { x: 1, y: 1 } }, { live: { x: 2 }, slow: { b: 2 } }, true).slow.a === undefined);
controle("nouvelle version : recharger", doitRecharger({ build: "a" }, { build: "b" }) && !doitRecharger({}, { build: "b" }) && !doitRecharger({ build: "a" }, {}) && !doitRecharger({ build: "a" }, { build: "a" }));

/* ---------- outils.js et vues.js : textes et fiches ---------- */
const { esc, nombre, duree } = await depuis("neuf/js/outils.js");
const { accueil, fiche, dansLaBaie } = await depuis("neuf/js/vues.js");
controle("esc neutralise le HTML", esc(`<img src=x onerror=a>"'&`) === "&lt;img src=x onerror=a&gt;&quot;&#39;&amp;" && esc(null) === "");
controle("valeur absente : tiret", nombre(null, 0, " %") === "–" && nombre(0, 0, " %") === "0 %" && nombre(12.44, 1, " %") === "12,4 %");
controle("durées", duree(null) === "–" && duree(50) === "moins d'une minute" && duree(720) === "12 min" && duree(10800) === "3 h" && duree(864000) === "10 j");
const eHtml = exemple("panne"); eHtml.derived.alerts.active[1].title = "<img src=x onerror=a>"; eHtml.slow.switch.ports[3].label = "Home Assistant<script>";
const piege = modele(eHtml, 0);
controle("titre d'alerte ou nom de port piégé : affiché, pas exécuté", !/<img|<script/.test(accueil(piege) + dansLaBaie(piege) + fiche(piege, "switch") + fiche(piege, "port", "ha")) && accueil(piege).includes("&lt;img"));
controle("débits Internet : annoncés comme un test, pas comme le trafic du moment", /Test/.test(fiche(calme, "routeur")) && !/Reçu|Envoyé/.test(fiche(calme, "routeur")) && /dernier test/.test(fiche(calme, "routeur")));
controle("téléphone sans 3D : l'accueil donne accès à toute la baie", ["tempo", "switch", "routeur", "onduleur", "note"].every((g) => accueil(calme).includes(`data-ouvre="${g}"`)));
controle("switch muet : la fiche le dit", /ne répond plus/.test(fiche({ ...calme, etatSwitch: "muet" }, "switch")));
const eUn = exemple("calme"); eUn.live.nas_containers = [{ state: "running" }]; eUn.live.homelab_containers = []; eUn.slow.claw_ssh.containers = [];
controle("un seul conteneur : au singulier", /1 conteneur actif,/.test(accueil(modele(eUn, 0))));
controle("machine éteinte un jour rouge : texte clair, aucun chiffre", /éteint, prévu/.test(fiche(rouge, "machine", "nas")) && !/\d\s?%/.test(fiche(rouge, "machine", "nas")));
controle("fiche d'une machine : quatre mesures", ["Processeur", "Mémoire", "Disque", "Température"].every((x) => fiche(calme, "machine", "homelab").includes(x)));
controle("panne d'un service : visible sur sa machine, dans l'accueil, le menu et la fiche", [accueil(panne), dansLaBaie(panne), fiche(panne, "machine", "nas")].every((h) => /class="[^"]*\bcr\b/.test(h))
  && fiche(panne, "machine", "nas").includes("photos-exemple") && !/\bcr\b/.test(fiche(panne, "machine", "homelab") + accueil(calme) + dansLaBaie(calme)));
controle("disque presque plein : signalé", /class="[^"]*alerte/.test(fiche(calme, "disque", 4)) && !/class="[^"]*alerte/.test(fiche(calme, "disque", 2)));
controle("élément disparu : pas de fiche, pas d'erreur", fiche(vide, "disque", 4) === "" && fiche(vide, "port", "ha") === "" && fiche(calme, "machine", "x") === "");
controle("aucune valeur : l'accueil s'affiche quand même", accueil(vide).includes("Lecture en cours") && !/NaN|undefined|null/.test(accueil(vide) + dansLaBaie(vide) + fiche(vide, "machine", "nas") + fiche(vide, "onduleur") + fiche(vide, "routeur") + fiche(vide, "switch") + fiche(vide, "tempo") + fiche(vide, "note")));

controle("façades : modèle du switch et de l'onduleur lus dans l'API, vides sinon", calme.facade.switch === "Switch d'exemple, 16 ports" && calme.facade.onduleur === "Onduleur d'exemple" && vide.facade.switch === "" && rouge.facade.onduleur === "");

/* ---------- vue-aujourdhui.js et actions.js : la page qui agit ---------- */
const hAuj = accueil(calme), fLot = fiche(calme, "tache", "maj:lot1");
const eRelance = exemple("calme"); delete eRelance.slow.maint; eRelance.derived.todo = { items: [], parked: [], counts: {} };   // le serveur vient de redémarrer : ses propositions ne sont pas encore calculées
const hRelance = texteDe(accueil(modele(eRelance, 0))), eRienLa = exemple("calme"); eRienLa.slow.maint.items = []; eRienLa.derived.todo = { items: [], parked: [], counts: {} };
controle("juste après un redémarrage : « en cours de calcul », jamais « rien à lancer »", !/Rien à lancer/.test(hRelance) && /pas encore calculées/.test(hRelance) && /Rien à lancer en ce moment/.test(texteDe(accueil(modele(eRienLa, 0)))) && modele(eRelance, 0).travaux.propose === false && calme.travaux.propose === true);
controle("accueil : ce qu'InfraDash peut faire, avec une fiche par ligne", ["container:documents-exemple:unhealthy", "maj:lot1", "parity-tuning"].every((c) => hAuj.includes(`data-ouvre="tache" data-id="${c}"`)) && !hAuj.includes('data-id="offsite"'));
controle("accueil : créneau validé et nuit à venir", hAuj.includes('data-ouvre="creneau" data-id="c0ffee000001"') && /8 tâches/.test(texteDe(hAuj)) && hAuj.includes('data-ouvre="nuit"'));
controle("accueil : le reste est à faire à la main, compté", /5 à faire toi-même/.test(texteDe(hAuj)) && hAuj.includes('data-ouvre="liste"'));
controle("fiche d'une tâche : coupure, durée, retour arrière, phrase secrète", /Coupure/.test(fLot) && /25 min/.test(fLot) && /remise/.test(fLot) && /type="password"/.test(fLot) && fLot.includes('value="now"') && /value="\d{10}"/.test(fLot));
controle("fiche d'une tâche : les 3 mises à jour du lot sont nommées", ["films-exemple", "musique-exemple", "recettes-exemple"].every((x) => fLot.includes(x)));
controle("tâche programmée : plus de lancement, mais le créneau", !/type="password"/.test(fiche(calme, "tache", "maj:apt")) && fiche(calme, "tache", "maj:apt").includes('data-id="c0ffee000001"'));
controle("tâche à la main : les étapes, aucun lancement", !/type="password"/.test(fiche(calme, "tache", "offsite")) && /<ol/.test(fiche(calme, "tache", "offsite")));
controle("geste sans danger : proposé par son nom", fiche(calme, "tache", "parity-tuning").includes('data-geste="parity-pause"') && fiche(calme, "tache", "ups-shutdown").includes('data-geste="ups"'));
controle("serveur sans phrase secrète : aucun formulaire, et la raison", !/type="password"/.test(fiche(modele(eNon, 0), "tache", "maj:lot1")) && /n'a pas le droit d'exécuter/.test(fiche(modele(eNon, 0), "tache", "maj:lot1")));
controle("Immich : la fiche n'a aucun bouton de mise à jour", !/type="password"/.test(fiche(modele(eImm, 0), "tache", "maj:lot1")) && /sauvegard/.test(fiche(modele(eImm, 0), "tache", "maj:lot1")));
controle("créneau : planifié s'annule, fini ne s'annule plus", fiche(calme, "creneau", "c0ffee000001").includes('data-annule="c0ffee000001"') && !fiche(calme, "creneau", "c0ffee000000").includes("data-annule"));
const eCours = exemple("calme"); Object.assign(eCours.derived.agenda.entries[0], { status: "en cours", phase: "commande" }); eCours.derived.remedy = { status: "en_cours", steps: [{ text: "apt-get update", status: "ok", dur: 4 }, { text: "apt-get upgrade", status: "en_cours" }] };
const mCours = modele(eCours, 0);
controle("créneau en cours : ses étapes, pas d'annulation", /apt-get upgrade/.test(fiche(mCours, "creneau", "c0ffee000001")) && !fiche(mCours, "creneau", "c0ffee000001").includes("data-annule") && /En cours/.test(texteDe(accueil(mCours))));
const eDoute = exemple("calme"); eDoute.derived.agenda.entries[1].status = "à confirmer";
controle("résultat non relu : « à confirmer », jamais « fait »", /À confirmer/i.test(texteDe(fiche(modele(eDoute, 0), "creneau", "c0ffee000000"))) && !/Fait et vérifié/.test(texteDe(fiche(modele(eDoute, 0), "creneau", "c0ffee000000"))));
controle("tout programmer : chaque action, son heure, une seule phrase secrète", (fiche(calme, "lot", "").match(/type="password"/g) || []).length === 1 && (fiche(calme, "lot", "").match(/type="checkbox"/g) || []).length === 2);
controle("liste à faire soi-même : gain, mises de côté", fiche(calme, "liste", "").includes('data-id="offsite"') && /De côté/.test(texteDe(fiche(calme, "liste", ""))));
controle("nuit : chaque heure et ses tâches", /02:00|02:30|03:00/.test(fiche(calme, "nuit", "")) && fiche(calme, "nuit", "").includes("Analyse de la bibliothèque"));
controle("jour rouge : conseils en pause expliqués", /6 conseils en pause/.test(texteDe(accueil(rouge))));
const ePiege2 = exemple("calme"); ePiege2.derived.todo.items[1].title = ePiege2.derived.todo.items[1].runs[0].titles[0] = ePiege2.derived.todo.items[1].steps[0].cmd = `"><img src=x onerror=a>`; ePiege2.derived.agenda.entries[0].title = "<script>1</script>"; ePiege2.derived.jobs.jobs[0].title = "<script>1</script>";
const mP2 = modele(ePiege2, 0);
controle("textes piégés : affichés, pas exécutés", !/<img|<script/.test(accueil(mP2) + fiche(mP2, "tache", "maj:lot1") + fiche(mP2, "creneau", "c0ffee000001") + fiche(mP2, "nuit", "") + fiche(mP2, "lot", "") + fiche(mP2, "liste", "")));
controle("fiches absentes : rien, sans planter", fiche(calme, "tache", "zzz") === "" && fiche(calme, "creneau", "zzz") === "" && !/NaN|undefined|null/.test(accueil(vide) + fiche(vide, "liste", "") + fiche(vide, "nuit", "")));
controle("nouvelle interface : aucun lien vers l'ancienne depuis l'accueil et ses fiches", !/href="\//.test(hAuj + fLot + fiche(calme, "liste", "") + fiche(calme, "tache", "cause:db-lan")));

const { quand, minutes } = await depuis("neuf/js/outils.js"), T0 = Date.UTC(2026, 11, 31, 21, 0) / 1000;   // 31/12 à 22 h, heure de Paris
controle("heures : à Paris, dites par rapport à maintenant", quand(T0 + 4.5 * 3600, T0) === "cette nuit, 02:30" && quand(T0 + 16 * 3600, T0) === "demain, 14:00" && quand(T0 - 3600, T0) === "aujourd'hui, 21:00" && quand(T0 - 24 * 3600, T0) === "hier, 22:00" && /^sam\. 02\/01, 14:00$/.test(quand(T0 + 40 * 3600, T0)) && quand(null, T0) === "–");
controle("durées en minutes", minutes(25) === "25 min" && minutes(80) === "1 h 20" && minutes(120) === "2 h" && minutes(null) === "–");

const { ROUTES, appeler } = await depuis("neuf/js/actions.js");
controle("actions : seulement des routes connues", Object.values(ROUTES).every((r) => /^\/api\/(maint\/(approve|cancel)|todo\/set|actions\/run|alerts\/ack|settings|lan\/(scan|device)|vulns\/refresh|pilot\/(mandate|revoke|stop|resume|release|disagree)|ai\/run|architect\/run|chat\/ask)$/.test(r)));
controle("actions : en exemple, rien n'est envoyé", (await appeler("valider", { item: "x" }, { exemple: true, envoyer: () => { throw new Error("envoyé !"); } })).ok === false);
let vu = null; const rep = await appeler("annuler", { entry: "a" }, { envoyer: async (u, o) => { vu = [u, o]; return { ok: true, status: 200, json: async () => ({ ok: true }) }; } });
controle("actions : en-tête exigé par le serveur", rep.ok === true && vu[0] === "/api/maint/cancel" && vu[1].headers["X-InfraDash"] === "1" && vu[1].method === "POST" && JSON.parse(vu[1].body).entry === "a");
controle("actions : serveur muet ou en erreur, on le dit", (await appeler("annuler", {}, { envoyer: async () => { throw new TypeError("réseau"); } })).error !== "" && (await appeler("annuler", {}, { envoyer: async () => ({ ok: false, status: 500, json: async () => ({ error: "boum" }) }) })).ok === false
  && (await appeler("annuler", {}, { envoyer: async () => ({ ok: false, status: 502, json: async () => { throw new Error("pas du JSON"); } }) })).ok === false);
controle("actions : réponse perdue après un envoi, le doute est dit", /peut-être/.test((await appeler("valider", {}, { envoyer: async () => { throw new TypeError("réseau"); } })).error));

/* ---------- vue-machines.js ---------- */
const { page } = await depuis("neuf/js/vues.js"), { octets } = await depuis("neuf/js/outils.js");
const hMach = page("machines", calme, {});
controle("octets lisibles", octets(1258291200) === "1,2 Go" && octets(314572800) === "300 Mo" && octets(null) === "–" && octets(900) === "1 Ko" && octets(38 * 1024 ** 3) === "38 Go");
controle("page Machines : trois machines, disques, conteneurs, sauvegardes", ["nas", "homelab", "clawhost"].every((x) => hMach.includes(`data-ouvre="machine" data-id="${x}"`)) && hMach.includes('data-ouvre="disque"') && hMach.includes('data-ouvre="conteneur" data-id="nas/documents-exemple"') && hMach.includes('data-ouvre="sauvegarde" data-id="appdata"'));
controle("conteneurs : recherche sans accents ni majuscules, et tri par machine", page("machines", calme, { "ct.q": "MEDIATHEQUE" }).includes("nas/films-exemple") && !page("machines", calme, { "ct.q": "MEDIATHEQUE" }).includes("nas/documents-exemple") && !page("machines", calme, { "ct.h": "homelab" }).includes("nas/films-exemple"));
controle("recherche sans résultat : dite, et texte piégé neutralisé", /Aucun conteneur/.test(page("machines", calme, { "ct.q": "zzz" })) && !/<img/.test(page("machines", calme, { "ct.q": "<img src=x>" })));
controle("fiche d'un conteneur malade : ses mesures et sa tâche", /documents-exemple/.test(fiche(calme, "conteneur", "nas/documents-exemple")) && fiche(calme, "conteneur", "nas/documents-exemple").includes('data-ouvre="tache" data-id="container:documents-exemple:unhealthy"'));
controle("fiche d'un conteneur arrêté : dit arrêté, sans chiffre", /Arrêté/i.test(fiche(calme, "conteneur", "nas/ancien-exemple")) && !/\d\s?%/.test(fiche(calme, "conteneur", "nas/ancien-exemple")));
controle("fiche d'une machine : courbes, conteneurs, tâches de cette machine", fiche(calme, "machine", "nas").includes('data-courbe="cpu|nas|24h"') && fiche(calme, "machine", "nas").includes('data-id="maj:lot1"') && !fiche(calme, "machine", "homelab").includes('data-id="maj:lot1"'));
controle("fiche d'un disque : température dans le temps et état de santé", fiche(calme, "disque", 4).includes('data-courbe="disk_temp|nas|24h|disk3"') && fiche(calme, "disque", 4).includes('data-geste="smart"') && fiche(calme, "disque", 0).includes('data-geste="parity-pause"'));
controle("fiche d'une sauvegarde en retard : le problème et la vérification", /manque/.test(fiche(calme, "sauvegarde", "appdata")) && fiche(calme, "sauvegarde", "appdata").includes('data-geste="appdata"') && !fiche(calme, "sauvegarde", "homelab").includes("data-geste"));
const pl = calme.travaux.planning, fPl = fiche(calme, "planning", "", {});
controle("tâches planifiées : toutes, la prochaine d'abord, les désactivées à la fin", pl.length === 10 && pl[0].prochaine <= pl[1].prochaine && pl.at(-1).active === false && pl.at(-1).prochaine === null && pl.every((x) => x.id && x.lieu));
controle("tâches planifiées : liste, recherche sans accents, machine", (fPl.match(/data-ouvre="planifiee"/g) || []).length === 10 && (fiche(calme, "planning", "", { "pl.q": "bibliotheque" }).match(/data-ouvre="planifiee"/g) || []).length === 1 && (fiche(calme, "planning", "", { "pl.h": "homelab" }).match(/data-ouvre="planifiee"/g) || []).length === 4);
controle("tâches planifiées : rythme, horaire et commande dans la fiche, lien depuis Machines et la nuit", /tous les jours à/.test(fiche(calme, "planifiee", pl[0].id)) && fiche(calme, "planifiee", pl[0].id).includes("data-copie") && /^\d+ \d+ \* \* \*$/.test(pl[0].cron) && hMach.includes('data-ouvre="planning"') && fiche(calme, "nuit", "").includes('data-ouvre="planning"'));
const ePl = exemple("calme"); Object.assign(ePl.derived.jobs.jobs[0], { title: "<img src=x>", command: "<script>1</script>", next: "x", verified: false }); const mPl = modele(ePl, 0), douteuse = mPl.travaux.planning.find((x) => x.titre.includes("img"));
controle("tâches planifiées : textes piégés affichés, heure illisible = « – », horaire non relu annoncé", !/<img|<script/.test(fiche(mPl, "planning", "") + fiche(mPl, "planifiee", douteuse.id)) && douteuse.prochaine === null && /pas relu/.test(fiche(mPl, "planifiee", douteuse.id)) && fiche(calme, "planifiee", "zzz") === "" && !/undefined|NaN/.test(fiche(vide, "planning", "")));
controle("machines et fiches : aucun lien vers l'ancienne interface", !/href="\//.test(hMach + ["nas", "homelab", "clawhost"].map((x) => fiche(calme, "machine", x)).join("") + fiche(calme, "disque", 1) + fiche(calme, "onduleur") + fiche(calme, "tempo") + fiche(calme, "sauvegarde", "homelab") + fiche(calme, "conteneur", "nas/films-exemple")));
controle("machines sans rien de lu : pas de valeur inventée", !/NaN|undefined|null/.test(page("machines", vide, {}) + page("machines", rouge, {}) + fiche(rouge, "machine", "nas")));
const { morceler } = await depuis("neuf/js/courbes.js");
controle("courbe : un trou de mesure coupe le trait", morceler([[0, 1], [60, 2], [600, 3], [660, 4]], 60).length === 2 && morceler([[0, 1], [60, 2], [120, 3]], 60).length === 1 && morceler([], 60).length === 0);

/* ---------- vue-historique.js ---------- */
const hHist = page("historique", calme, {});
controle("page Historique : note, courbes des trois machines, journal", hHist.includes('data-courbe="note|') && hHist.includes('data-courbe="cpu|*|24h"') && hHist.includes("clawhost ne répond plus") && !/href="\//.test(hHist));
controle("courbes : mesure et durée choisies", page("historique", calme, { "h.mesure": "reseau", "h.duree": "7d" }).includes('data-courbe="reseau|*|7d"') && page("historique", calme, { "h.mesure": "x", "h.duree": "<b>" }).includes('data-courbe="cpu|*|24h"'));
controle("journal filtré par machine", !page("historique", calme, { "j.h": "homelab" }).includes("clawhost ne répond plus") && page("historique", calme, { "j.h": "homelab" }).includes("Sauvegarde du homelab"));
controle("fiche d'un domaine de la note : ce qui coûte, et quoi faire", /Limiter l&#39;adresse/.test(fiche(calme, "domaine", "securite")) && /16/.test(fiche(calme, "domaine", "securite")) && fiche(calme, "domaine", "x") === "");
const hAl = page("historique", panne, {}); controle("alertes actives : bouton pour les ranger", hAl.includes("data-acquitte=") && !/NaN|undefined|null/.test(hAl + hHist + page("historique", vide, {})));

/* ---------- reseau.js : appareils de la maison et échanges ---------- */
const { lan, USAGES, trouver, signal } = await depuis("neuf/js/reseau.js");
const R = calme.lan, chez = (x) => trouver(R, `ex-${x}`), ech = (a, b, u) => R.echanges.find((e) => e.a === a && e.b === b && e.usage === u);
controle("réseau : rien de lu, rien d'inventé", vide.lan.appareils.length === 0 && vide.lan.lu === false && vide.lan.comptes.presents === null && vide.lan.echanges.length === 0 && vide.lan.scan.t === null && vide.lan.noeuds.nas === null);
controle("réseau : un appareil traduit", chez("enceinte").nom === "Enceinte" && chez("enceinte").piece === "Salon" && chez("enceinte").lien === "wifi" && chez("enceinte").via === "routeur" && chez("enceinte").signal === 4 && chez("prise").signal === 1 && chez("prise").via === "repeteur" && chez("salle-ampli").port === 8 && chez("salle-ampli").via === "switch" && chez("salle-ampli").signal === null);
controle("signal Wi-Fi : quatre barres, absent = null", signal(-50) === 4 && signal(-60) === 3 && signal(-70) === 2 && signal(-80) === 1 && signal(null) === null);
controle("réseau : les machines du dessin sont reconnues, pas rangées dans une pièce", ["nas", "homelab", "clawhost", "ha", "routeur", "tempo", "switch", "repeteur"].every((x) => R.appareils.some((a) => a.machine === x)) && R.pieces.every((p) => p.appareils.every((c) => !trouver(R, c).machine)));
controle("réseau : deux cartes du même appareil, une seule ligne", R.appareils.filter((a) => a.nom === "Home Assistant").length === 1 && chez("ha").autres.length === 1 && R.appareils.filter((a) => a.nom === "Portable").length === 1 && chez("portable-2").piece === "Bureau" && chez("portable-2").autres[0].cle === "ex-portable" && chez("portable").nom === "Portable");
const eDeux = exemple("calme"), invDe = (e, k) => e.slow.lan_inventory.devices.find((d) => d.mac === `ex-${k}`);
invDe(eDeux, "portable").alive = true; controle("réseau : deux appareils du même nom tous deux allumés restent deux", modele(eDeux, 0).lan.appareils.filter((a) => a.nom === "Portable").length === 2);
const eAilleurs = exemple("calme"); invDe(eAilleurs, "portable-2").room = "Salon"; controle("réseau : même nom dans deux pièces différentes, ce sont deux appareils", modele(eAilleurs, 0).lan.appareils.filter((a) => a.nom === "Portable").length === 2);
const eTech = exemple("calme"), baptiser = (k, name, vendor, plus = {}) => Object.assign(invDe(eTech, k), { name, vendor, custom_name: false, hostname: "" }, plus);   // noms que la machine se donne toute seule
baptiser("enceinte", "0a1b2c3d-1111-2222-3333-0123456789ab.home", "Exemple, Inc."); baptiser("prise", "192.0.2.7", "", { ip: "192.0.2.7" }); baptiser("tele", "0A1B2C3D0123456789ABCDEF01234567", "Exemple, Inc."); baptiser("portable", "portable-exemple.local", "Exemple");
const Tech = modele(eTech, 0), nomT = (k) => trouver(Tech.lan, `ex-${k}`).nom;
controle("réseau : un identifiant technique n'est pas un nom, la marque le remplace", nomT("enceinte") === "Appareil Exemple" && nomT("prise") === "Appareil inconnu" && nomT("portable") === "portable-exemple" && trouver(Tech.lan, "ex-enceinte").hote.startsWith("0a1b2c3d"));
controle("réseau : deux appareils sans vrai nom de la même marque restent deux", trouver(Tech.lan, "ex-tele").nom === "Appareil Exemple" && trouver(Tech.lan, "ex-tele").autres.length === 0 && trouver(Tech.lan, "ex-tele").cle !== trouver(Tech.lan, "ex-enceinte").cle);
controle("réseau : sa fiche propose un champ vide, et garde l'identifiant annoncé", /name="name"[^>]*value=""/.test(fiche(Tech, "appareil", "ex-enceinte")) && fiche(Tech, "appareil", "ex-enceinte").includes("0a1b2c3d-1111"));
controle("réseau : sans vrai nom, la carte montre l'adresse pour le retrouver", />Appareil inconnu<\/b><small>[^<]*192\.0\.2\.7/.test(page("reseau", Tech, { "reseau.onglet": "appareils" })));
baptiser("enceinte", "192.0.2.9", "", { custom_name: true }); controle("réseau : un nom choisi à la main n'est jamais remplacé", trouver(modele(eTech, 0).lan, "ex-enceinte").nom === "192.0.2.9");
controle("réseau : comptes", R.comptes.total === R.appareils.length && R.comptes.presents + R.comptes.absents === R.comptes.total && R.comptes.inconnus === 2 && R.comptes.faible === 2 && R.comptes.cable + R.comptes.wifi <= R.comptes.presents);
controle("réseau : pièces, la plus remplie d'abord, « sans pièce » à la fin", R.pieces[0].nom === "Salon" && R.pieces[0].appareils.length === 6 && R.pieces.at(-1).nom === "" && R.pieces.find((p) => p.nom === "Salon").via.includes("repeteur"));
controle("échanges : regroupés par paire et par usage, en Mb/s, dans le sens le plus fort", Math.abs(ech("nas", "ex-tele", "video").mbps - 2.08) < 1e-9 && ech("nas", "ex-tele", "video").noms.join() === "films-exemple" && Math.abs(ech("homelab", "nas", "services").aller - 0.0344) < 1e-9 && Math.abs(ech("homelab", "nas", "services").mbps - 0.508) < 1e-9 && ech("nas", "ex-pc", "fichiers") && ech("homelab", "routeur", "services"));
controle("échanges : le flux vers un groupe de pièces n'est pas compté une seconde fois", !R.echanges.some((e) => /^lan\d/.test(e.a + e.b)) && R.echanges.filter((e) => e.usage === "video" && e.b === "ex-tele").length === 1);
controle("échanges : un accès Tailscale passe par Internet, et garde son nom", ech("homelab", "internet", "services").noms.includes("Mobiles (Tailscale)"));
controle("échanges : non identifié, mesuré sur le câble", ech("routeur", "nas", "na") && Math.abs(ech("routeur", "nas", "na").mbps - 1.68) < 1e-9 && !ech("routeur", "nas", "na").estime);
controle("usages : total de chacun, décroissant", R.usages.length >= 4 && R.usages.every((u, i) => USAGES[u.id] && (!i || R.usages[i - 1].mbps >= u.mbps)) && Math.abs(R.usages.find((u) => u.id === "video").mbps - R.echanges.filter((e) => e.usage === "video").reduce((s, e) => s + e.mbps, 0)) < 1e-9);
controle("débit des machines : celui du câble, le même que dans « Les câbles »", R.noeuds.homelab === 4.2 && R.noeuds.tempo === 0.04 && Math.abs(R.noeuds.nas - 9.44) < 1e-9 && rouge.lan.noeuds.nas === null);
controle("jour rouge : aucun échange avec les machines éteintes", !rouge.lan.echanges.some((e) => ["nas", "clawhost"].includes(e.a) || ["nas", "clawhost"].includes(e.b)) && rouge.lan.echanges.length > 0);
controle("scan : dernier passage, et un scan en cours", R.scan.enCours === false && R.scan.t === 1700000000 - 1900 && lan({ lan_scan: { status: "en_cours", progress: { phase: "balayage", done: 90, total: 254 } } }, {}, {}).scan.pct === 35);
const ePiege = exemple("calme"); ePiege.slow.lan_inventory.devices.push(null, 3, { mac: "x" }, { name: "sans adresse" }); ePiege.derived.flowmap.flows.push(null, { a: 1 }); ePiege.derived.flowmap.devices.push({ id: "x", links: "?" });
controle("réseau : données abîmées, l'écran tient", trouver(modele(ePiege, 0).lan, "x").nom === "Appareil inconnu" && modele(ePiege, 0).lan.appareils.length === R.appareils.length + 1);
const eCoupe = horsLigne(calme, "21:14"); controle("déconnecté : plus aucun échange dessiné, les appareils restent en liste", eCoupe.scene.lan.echanges.length === 0 && eCoupe.panneau.lan.appareils.length === R.appareils.length);

/* ---------- vue-reseau.js ---------- */
const pr = (ui, m = calme) => page("reseau", m, ui), ong = (o, ui = {}, m = calme) => pr({ "reseau.onglet": o, ...ui }, m), fa = (x, m = calme) => fiche(m, "appareil", `ex-${x}`);
controle("page Réseau : trois onglets, « Les flux » d'abord", ["#reseau/flux", "#reseau/appareils", "#reseau/cables"].every((x) => pr({}).includes(`href="${x}"`)) && /href="#reseau\/flux"[^>]*aria-current="true"/.test(pr({})) && /Qui parle à qui/.test(pr({})));
controle("flux : les échanges les plus forts, et le total par usage", pr({}).includes("films-exemple") && (pr({}).match(/data-echange=/g) || []).length === 5 && pr({}).includes('data-usage="video"') && /2,1 Mb\/s/.test(pr({})));
const hApp = ong("appareils");
controle("appareils : compte, familles, cartes qui ouvrent une fiche", /17 appareils allumés/.test(hApp) && hApp.includes("Multimédia") && hApp.includes('data-ouvre="appareil" data-id="ex-enceinte"') && !hApp.includes('data-id="ex-console"') && /signal faible/i.test(hApp));
controle("appareils : rangés par pièce, filtrés, cherchés", ong("appareils", { "lan.g": "piece" }).includes("<h4>Salon") && ong("appareils", { "lan.f": "absents" }).includes('data-id="ex-console"') && !ong("appareils", { "lan.f": "absents" }).includes('data-id="ex-enceinte"') && (ong("appareils", { "lan.f": "inconnus" }).match(/data-ouvre="appareil"/g) || []).length === 2
  && ong("appareils", { "lan.q": "TELEPHONE" }).includes("ex-tel-1") && !ong("appareils", { "lan.q": "telephone" }).includes("ex-enceinte") && /Aucun appareil/.test(ong("appareils", { "lan.q": "zzz" })) && ong("appareils", { "lan.f": "x", "lan.g": "<b>" }).includes("ex-enceinte"));
controle("appareils : scanner, avec l'avancement", hApp.includes("data-scan") && /Balayage, 35/.test(ong("appareils", {}, (() => { const e = exemple("calme"); e.slow.lan_scan = { status: "en_cours", progress: { phase: "balayage", done: 90, total: 254 } }; return modele(e, 0); })())));
controle("câbles : une ligne par port, et sa fiche", ong("cables").includes('data-cable="8"') && ong("cables").includes('data-ouvre="prise" data-id="8"') && ong("cables").includes('data-ouvre="machine" data-id="homelab"') && /Ampli/.test(fiche(calme, "prise", "8")) && fiche(calme, "prise", "7") === "");
controle("fiche d'un appareil : liaison, échanges, formulaire de nom", /port 8/.test(fa("salle-ampli")) && fa("tele").includes("films-exemple") && fa("tele").includes('data-appareil="ex-tele"') && fa("tele").includes('value="Salon"') && fa("x") === "");
controle("fiche d'un appareil : ports ouverts et risque dit", /Bureau à distance ouvert/.test(fa("pc")) && /3389/.test(fa("pc")) && /SMB/.test(fa("pc")));
controle("fiche d'un appareil : ses autres cartes réseau", fa("portable-2").includes('data-id="ex-portable"') && /carte/i.test(fa("portable-2")));
controle("fiches des machines : avec qui elles parlent", fiche(calme, "machine", "nas").includes('data-id="ex-tele"') && fiche(calme, "port", "repeteur").includes("Télé") && fiche(calme, "routeur", "").includes('data-courbe="speed_dl|'));
const ePirate = exemple("calme"); invDe(ePirate, "tele").name = '"><img src=x>'; invDe(ePirate, "tele").room = "<script>"; const pirate = modele(ePirate, 0);
controle("réseau : un nom d'appareil piégé est neutralisé partout", !/<img|<script/.test(pr({}, pirate) + ong("appareils", { "lan.g": "piece" }, pirate) + ong("cables", {}, pirate) + fa("tele", pirate) + fiche(pirate, "machine", "nas")));
const tousOnglets = (m) => ["flux", "appareils", "cables"].map((o) => ong(o, {}, m)).join("");
controle("réseau : rien de lu, pas de valeur inventée, et aucun lien vers l'ancienne interface", ![vide, rouge, calme, panne].some((m) => /NaN|undefined|null|href="\//.test(tousOnglets(m))) && !/NaN|undefined|null|href="\//.test(calme.lan.appareils.map((a) => fiche(calme, "appareil", a.cle)).join("")));
const { ICONES_APPAREILS } = await depuis("neuf/js/icones.js"), lanPy = readFileSync(new URL("../infradash/lan.py", import.meta.url), "utf8");
controle("icônes : une pour chaque nom connu du serveur", lanPy.match(/^ICONS = \[([^\]]*)\]/m)[1].match(/"(\w+)"/g).every((x) => ICONES_APPAREILS[x.slice(1, -1)]));

/* ---------- la baie en 3D : ce qui se vérifie sans navigateur ---------- */
const { niveauSuivant } = await depuis("neuf/js/qualite.js"), { TRAJET, COULEUR, placePort } = await depuis("neuf/js/cables.js");
controle("qualité : baisse quand ça rame", niveauSuivant({ niveau: 3, moyenneMs: 40, images: 120 }) === 2);
controle("qualité : un écran à 30 images par seconde garde sa finesse", niveauSuivant({ niveau: 3, moyenneMs: 33.4, images: 500 }) === 3);
controle("qualité : ne descend pas sous 1", niveauSuivant({ niveau: 1, moyenneMs: 90, images: 500 }) === 1);
controle("qualité : attend 90 images avant de juger, ne remonte pas", niveauSuivant({ niveau: 3, moyenneMs: 40, images: 30 }) === 3 && niveauSuivant({ niveau: 2, moyenneMs: 5, images: 900 }) === 2);
const BOUTS = ["routeur", "repeteur", "homelab", "clawhost", "nas", "ha", "tempo", "mur", "inconnu"];
controle("un trajet et une couleur pour chaque bout de câble", BOUTS.every((b) => TRAJET[b] && COULEUR[b]) && calme.ports.every((p) => !p.actif || TRAJET[p.bout]));
controle("trajets : des points en trois dimensions, deux câbles de même bout ne se superposent pas", BOUTS.every((b) => { const a = TRAJET[b](0), c = TRAJET[b](1); return a.length >= 3 && a.concat(c).every((p) => p.length === 3 && p.every(Number.isFinite)) && JSON.stringify(a) !== JSON.stringify(c); }));
controle("16 ports, 16 places différentes sur la façade", new Set(Array.from({ length: 16 }, (_, i) => placePort(i + 1).join())).size === 16);

controle("réseau : serveur coupé, le plateau garde les pièces mais plus aucun échange ni débit", ((x) => x.scene.lan.pieces.length === calme.lan.pieces.length && x.scene.lan.echanges.length === 0 && Object.values(x.scene.lan.noeuds).every((v) => v === null) && x.scene.lan.appareils.length > 0)(horsLigne(calme, "22:10")));
/* ---------- le plateau des flux : qui se pose où, par quel chemin, et quels échanges on dessine ---------- */
const { MACHINES, implanter, chemin, choisir, voies, eclairage } = await depuis("neuf/js/implantation.js"), { PARENT, noeudDe } = await depuis("neuf/js/reseau.js");
{
  /* dalles tournées d'un huitième de tour : on compare dans leur repère (u, v), où elles sont droites */
  const R = Math.SQRT1_2, uv = (p) => [(p.x - p.z) * R, (p.x + p.z) * R], croise = (a, b, marge = 0) => { const [ua, va] = uv(a), [ub, vb] = uv(b); return Math.abs(ua - ub) < (a.p + b.p) / 2 + marge && Math.abs(va - vb) < (a.l + b.l) / 2 + marge; };
  const maison = (tailles) => tailles.map((n, i) => ({ nom: `Pièce ${i}`, appareils: Array.from({ length: n }, (_, k) => `${i}-${k}`), via: [["routeur", "repeteur", "switch"][i % 3]] }));
  const machines = Object.entries(MACHINES).map(([id, m]) => ({ id, ...m })), propre = (l) => l.every((a, i) => l.every((b, j) => j <= i || !croise(a, b)) && machines.every((k) => !croise(a, k)));
  const grande = maison([14, 9, 8, 6, 5, 4, 3, 3, 2, 2, 1, 1]), posee = implanter(grande), exemplePose = implanter(calme.lan.pieces);
  controle("plateau : une dalle par pièce, aucune ne touche une autre dalle ni une machine", posee.length === 12 && propre(posee) && exemplePose.length === calme.lan.pieces.length && propre(exemplePose));
  controle("plateau : tout tient dans le cadre", [...posee, ...exemplePose, ...machines].every((d) => Math.abs(d.x) + (d.l + d.p) * R / 2 <= 12.9 && Math.abs(d.z) + (d.l + d.p) * R / 2 <= 11.6));
  controle("plateau : chaque appareil a sa place, sur sa dalle, sans chevaucher son voisin", posee.every((d) => d.places.length === d.appareils.length && d.places.every((a, i) => { const [u, v] = uv({ x: a.x - d.x, z: a.z - d.z }); return Math.abs(u) < d.p / 2 && Math.abs(v) < d.l / 2 && d.places.every((b, j) => j === i || Math.hypot(a.x - b.x, a.z - b.z) > 0.55); })));
  controle("plateau : le même plan quel que soit l'ordre reçu, rien ne bouge quand un appareil s'éteint", JSON.stringify(implanter([...grande].reverse())) === JSON.stringify(posee) && JSON.stringify(implanter(grande.map((g) => ({ ...g, presents: 0 })))) === JSON.stringify(posee));
  controle("plateau : au-delà de 24 appareils, une dalle garde les premiers et dit combien manquent", (([d]) => d.places.length === 24 && d.reste === 6)(implanter(maison([30]))) && implanter([]).length === 0);
  const pire = implanter(maison([30, 24, 20, 18, 16, 14, 12, 10, 9, 8, 7, 6, 5, 4, 3, 2])); controle("plateau : une maison bien trop grande reste dessinée, dalles réduites, sans erreur", pire.length === 16 && propre(pire) && pire.every((d) => [d.x, d.z, d.l, d.p].every(Number.isFinite)));
  const par = (n) => PARENT[n] || { tele: "repeteur", ampli: "switch" }[n] || null;
  controle("chemin : un échange suit les vrais câbles", chemin("nas", "tele", par).join() === "nas,routeur,switch,repeteur,tele" && chemin("homelab", "ampli", par).join() === "homelab,switch,ampli" && chemin("nas", "routeur", par).join() === "nas,routeur" && chemin("nas", "ailleurs", par).length === 0);
  const e = (cle, mbps, usage = "web") => ({ cle, mbps, usage, a: "nas", b: "homelab" }), foule = Array.from({ length: 50 }, (_, i) => e(`e${i}`, 50 - i)), gris = e("gris", 0.01, "na");
  controle("plateau : les plus gros échanges seulement, et la part non identifiée toujours", choisir([...foule, gris], new Set()).map((x) => x.cle).join() === [...foule.slice(0, 28).map((x) => x.cle), "gris"].join());
  controle("plateau : un échange déjà dessiné ne clignote pas quand il passe de la 28e à la 32e place", choisir(foule, new Set(["e31", "e45"])).some((x) => x.cle === "e31") && !choisir(foule, new Set(["e31", "e45"])).some((x) => x.cle === "e45"));
  const rub = [{ cle: "film", a: "nas", b: "tele", usage: "video", chemin: ["nas", "routeur", "switch", "repeteur", "tele"] }, { cle: "web", a: "homelab", b: "pc", usage: "web", chemin: ["homelab", "switch", "routeur", "pc"] }, { cle: "gris", a: "routeur", b: "nas", usage: "na", chemin: ["routeur", "nas"] }];
  const ou = (n) => ({ tele: "Salon", pc: "Bureau", lampe: "Salon" })[n] ?? null, vu = (quoi) => { const x = eclairage(rub, ou, quoi); return x && [[...x.vifs].sort().join(), [...x.lies].sort().join()]; };
  controle("lumière : rien de choisi, tout reste allumé", eclairage(rub, ou, {}) === null && eclairage(rub, ou, { noeud: null, piece: null, usage: "" }) === null);
  controle("lumière : une machine allume ce qui la traverse, mais pas la part non identifiée d'une autre", vu({ noeud: "switch" })[0] === "film,web" && vu({ noeud: "nas" })[0] === "film,gris");
  controle("lumière : un échange allume ses deux bouts, son chemin et la pièce au bout", vu({ echange: "film" }).join(" / ") === "film / nas,piece:Salon,repeteur,routeur,switch,tele");
  controle("lumière : une pièce allume ses appareils, même muets ; un usage, tous ses rubans", vu({ piece: "Salon", appareils: ["tele", "lampe"], via: ["repeteur"] }).join(" / ") === "film / lampe,nas,piece:Salon,repeteur,routeur,switch,tele" && vu({ usage: "web" })[0] === "web");
  controle("lumière : le survol passe avant la fiche ouverte, l'échange avant la machine", vu({ echange: "web", noeud: "nas", usage: "video" })[0] === "web" && vu({ noeud: "lampe" }).join(" / ") === " / lampe,piece:Salon");
  controle("plateau : chaque fiche ouverte retrouve sa place", noeudDe(calme, "machine", "nas") === "nas" && noeudDe(calme, "switch", "") === "switch" && noeudDe(calme, "routeur", "") === "routeur" && noeudDe(calme, "port", "ha") === "ha" && noeudDe(calme, "tempo", "") === "tempo" && noeudDe(calme, "disque", "0") === "nas"
    && noeudDe(calme, "appareil", "ex-salle-ampli") === "ex-salle-ampli" && noeudDe(calme, "tache", "x") === null && noeudDe(calme, "appareil", "ailleurs") === null);
  controle("pièces : reliées par les ondes seules, ou par un câble", calme.lan.pieces.every((p) => p.ondes.every((x) => p.via.includes(x))) && calme.lan.pieces.find((p) => p.nom === "Salle d'exemple").ondes.length === 0 && calme.lan.pieces.find((p) => p.nom === "Jardin").ondes.join() === "repeteur");
  const v = voies([{ cle: "b", chemin: ["nas", "routeur", "switch"] }, { cle: "a", chemin: ["switch", "routeur"] }, { cle: "c", chemin: ["homelab", "switch"] }]);
  controle("plateau : deux rubans du même câble se rangent côte à côte, dans un ordre stable", v.get("a").join() === "-0.5" && v.get("b").join() === "0,0.5" && v.get("c").join() === "0");
}

/* ---------- securite.js : failles, sorties vers Internet, ports, ce qui est ouvert vers la maison ---------- */
{
  const s = calme.securite, f = s.failles, films = f.actions.find((a) => a.id === "nas:ct:films-exemple");
  controle("sécurité, état vide : rien d'inventé", !vide.securite.failles.lu && !vide.securite.sorties.lu && vide.securite.failles.actions.length === 0 && vide.securite.failles.comptes.critique === null && vide.securite.sorties.comptes.pays === null && vide.securite.ports.nas.libres === null && vide.securite.ouvert.domaines.length === 0);
  controle("failles : dans l'ordre du serveur, avec machine, exposition et gravité", f.lu && f.actions.length === 10 && f.actions[0] === films && films.lieu === "NAS" && films.exposition === "internet" && films.priorite === "critique" && films.cible === "1.41.0" && films.exploitee && films.n === 4 && f.comptes.critique === 2 && f.comptes.basse === 3);
  controle("failles : celle qu'un bouton peut corriger mène à sa tâche, les autres non", films.tache === "maj:lot1" && f.actions.find((a) => a.id === "homelab:apt").tache === "maj:apt" && f.actions.find((a) => a.id === "nas:samba").tache === null);
  controle("failles : le détail arrive à part, et se range sous chaque correction", films.detail.length === 4 && films.detail[0].exploitee && films.detail[3].sansCorrectif && f.actions.find((a) => a.id === "nas:samba").detail.length === 0);
  const sans = exemple("calme"); delete sans.detail; controle("failles : détail pas encore demandé, c'est dit (null), pas « aucune »", modele(sans, 0).securite.failles.actions[0].detail === null && modele(sans, 0).securite.ports.nas.liste === null);
  controle("failles : versions en fin de vie et appareils de la maison", f.fins.length === 2 && f.fins[0].finie && !f.fins[1].finie && f.maison.failles.length === 1 && f.maison.attention.length === 1);
  controle("jour rouge : les failles du NAS éteint restent, marquées d'avant l'arrêt", rouge.securite.failles.actions[0].lisible === false && rouge.securite.failles.actions.find((a) => a.machine === "homelab").lisible === true);
  const bilan = (v) => { const e = exemple("calme"); e.derived.vulns_refresh = v; return modele(e, 0).securite.failles.verif; };
  controle("relecture : en cours, avec le temps attendu", bilan({ status: "en_cours", phase: "analyse", started: 1699999970, expected_s: 70, focus: null }).enCours && bilan({ status: "en_cours", phase: "attente", started: 1, expected_s: 70 }).phase === "attente");
  const verdict = (v) => bilan({ status: "ok", finished: 1, focus: "nas:x", diff: { resolved: [], uncertain: [], improved: [], worse: [], added: [], focus: { id: "nas:x", ...v } } }).cible;
  controle("relecture : « corrigé » seulement si la machine a été relue", verdict({ verdict: "corrige" }).mot === "corrige" && verdict({ verdict: "incertain", why: "l'inventaire du NAS n'a pas pu être relu" }).mot === "incertain" && verdict({ verdict: "toujours", reread: false }).relue === false && verdict({ verdict: "inventé" }).mot === "incertain");
  const o = s.sorties;
  controle("sorties : chaque destination a un nom, un pays, un risque et ses sources", o.lu && o.dest.length === 12 && o.dest.every((d) => d.nom && d.pays && ["eleve", "moyen", "faible"].includes(d.risque) && d.sources.length) && o.dest[0].risque === "eleve" && o.dest.at(-1).risque === "faible");
  controle("sorties : d'où partent les arcs, et les comptes", o.maison.lat === 48.86 && o.comptes.dest === 12 && o.comptes.nouvelles === 1 && o.comptes.risque === 2 && o.pays.length === 9 && o.credit.includes("DB-IP"));
  controle("sorties : ce qui n'a pas été relu est dit", o.muettes.length === 0 && rouge.securite.sorties.muettes.join() === "NAS,clawhost");
  const sansNom = exemple("calme"); Object.assign(sansNom.slow.egress.destinations[1], { service: "", org: "", ptr: "", domains: [] }); controle("sorties : destination sans nom : l'adresse, jamais « undefined »", modele(sansNom, 0).securite.sorties.dest.find((d) => d.id === "dest-02").nom === "dest-02");
  const p = s.ports;
  controle("ports : par machine, avec qui écoute et pour qui", p.nas.etat === "lu" && p.nas.liste.length === 12 && p.nas.conflits.length === 1 && p.nas.conflits[0].port === 8200 && p.nas.liste.find((x) => x.port === 5432).base && p.nas.liste.find((x) => x.port === 631).portee === "local");
  controle("ports : Internet l'emporte sur le réseau local", p.nas.liste.find((x) => x.port === 443).portee === "internet" && p.nas.liste.find((x) => x.port === 2283).portee === "reseau" && p.homelab.liste.find((x) => x.port === 41641).portee === "tailscale");
  controle("ports : machine éteinte, pas de liste inventée", rouge.securite.ports.nas.etat === "muet" && rouge.securite.ports.nas.libres === null && rouge.securite.ports.homelab.etat === "lu");
  const a = s.ouvert;
  controle("ouvert : sites publiés, certificats et accès à distance", a.domaines.length === 3 && a.domaines[0].nom === "ancien.exemple.test" && !a.domaines[0].repond && a.domaines[0].cert === 8 && a.distants.length === 3 && a.distants.filter((x) => x.enLigne).length === 2);
}

/* ---------- vue-securite.js : la page Sécurité et ses fiches ---------- */
{
  const onglet = (m, o, ui = {}) => page("securite", m, { "securite.onglet": o, ...ui }), tous = (m, ui) => ["failles", "internet", "ports"].map((o) => onglet(m, o, ui)).join(""), MAUVAIS = /NaN|undefined|null|href="\//;
  const f = onglet(calme, "failles"), o = onglet(calme, "internet"), p = onglet(calme, "ports"), visees = (h, genre) => [...h.matchAll(new RegExp(`data-ouvre="${genre}" data-id="([^"]*)"`, "g"))].map((x) => x[1].replace(/&#39;/g, "'"));
  controle("sécurité : rien de lu, rien d'inventé, aucun lien vers l'ancienne interface", ![vide, calme, rouge, panne].some((m) => MAUVAIS.test(tous(m))) && /Premier relevé/.test(onglet(vide, "failles")) && /Premier relevé/.test(onglet(vide, "internet")));
  controle("sécurité : adresse inconnue, on tombe sur les failles", onglet(calme, "zzz") === f && f.includes('href="#securite/ports"'));
  controle("failles : le radar porte un point par correction, et la liste commence par la plus grave", (f.match(/class="cible /g) || []).length === 10 && visees(f.slice(f.indexOf("lignes")), "faille")[0] === "nas:ct:films-exemple" && f.includes("data-reverifie"));
  controle("failles : tri par machine", (() => { const h = onglet(calme, "failles", { "sec.h": "clawhost", "sec.tout": "1" }), l = visees(h.slice(h.indexOf("lignes")), "faille"); return l.length === 2 && l.every((x) => x.startsWith("clawhost")); })());
  const films = fiche(calme, "faille", "nas:ct:films-exemple"), samba = fiche(calme, "faille", "nas:samba"), cache = fiche(calme, "faille", "nas:expo:cache-exemple");
  controle("faille corrigeable d'ici : mène à la tâche qui porte le bouton", films.includes('data-ouvre="tache" data-id="maj:lot1"') && films.includes("EX-2023-0101") && /déjà exploitée/i.test(films));
  controle("faille à corriger soi-même : commandes à copier, et de quoi revérifier", cache.includes("data-copie") && cache.includes("docker compose up -d") && cache.includes('data-reverifie="nas:expo:cache-exemple"') && !cache.includes('data-ouvre="tache"'));
  controle("faille sans correctif : aucune commande inventée", !samba.includes("data-copie") && samba.includes("Attendre la mise à jour"));
  const eImm = exemple("calme"); eImm.slow.vulns.actions[5].container = "immich_server"; eImm.slow.vulns.actions[5].title = "Mettre à jour immich_server";
  const imm = fiche(modele(eImm, 0), "faille", "nas:ct:photos-exemple"); controle("Immich : pas de mise à jour d'ici, la fiche dit pourquoi et ne donne pas la commande", /photos et leur base/.test(imm) && !imm.includes("docker compose pull"));
  const relu = (focus, garde) => { const e = exemple("calme"); if (!garde) e.slow.vulns.actions.shift(); e.derived.vulns_refresh = { status: "ok", finished: 1699999990, focus: "nas:ct:films-exemple", diff: { before: 10, after: 9, focus: { id: "nas:ct:films-exemple", title: "Mettre à jour films-exemple", host: "nas", ...focus } } }; return fiche(modele(e, 0), "faille", "nas:ct:films-exemple"); };
  controle("faille disparue : « corrigé » si la machine a été relue, « à confirmer » sinon", /Corrigé/.test(relu({ verdict: "corrige" })) && /À confirmer/.test(relu({ verdict: "incertain", why: "l'inventaire du NAS n'a pas pu être relu" })) && !/Corrigé/.test(relu({ verdict: "incertain", why: "x" })) && /Toujours là/.test(relu({ verdict: "toujours" }, true)));
  controle("internet : destinations, filtres, et provenance des positions toujours citée", visees(o, "sortie")[0] === "dest-01" && o.includes("DB-IP") && visees(onglet(calme, "internet", { "net.f": "nouvelles" }), "sortie").join() === "dest-02" && visees(onglet(calme, "internet", { "net.pays": "JP" }), "sortie").join() === "dest-09" && /Aucune/.test(onglet(calme, "internet", { "net.q": "zzz" })));
  controle("internet : machines éteintes, le relevé partiel est dit", /NAS et clawhost/.test(onglet(rouge, "internet")) && !/NAS et clawhost/.test(o));
  const s1 = fiche(calme, "sortie", "dest-01"); controle("destination : pourquoi, qui parle, comment couper et ce que ça casse", s1.includes("||stats.pisteur.test^") && /rien à l&#39;écran/i.test(s1) && s1.includes('data-ouvre="conteneur" data-id="nas/films-exemple"'));
  controle("sites publiés : certificat bientôt périmé et site muet en tête", visees(o, "site")[0] === "ancien.exemple.test" && /8\u00a0jours/.test(o) && fiche(calme, "site", "films.exemple.test").includes("films-exemple"));
  controle("site tenu par une machine éteinte : pas une panne", /éteint/.test(fiche(rouge, "site", "films.exemple.test")) && !/ne répond pas/i.test(fiche(rouge, "site", "films.exemple.test")));
  controle("ports : conflit d'abord, puis du plus ouvert au plus fermé", p.indexOf("ancien-exemple") < p.indexOf("Depuis Internet") && p.indexOf("Depuis Internet") < p.indexOf("Depuis toute la maison") && p.indexOf("Depuis toute la maison") < p.indexOf("Dans la machine seulement"));
  controle("ports : par machine et par recherche", onglet(calme, "ports", { "pt.h": "homelab" }).includes("homelab/udp/53") && !onglet(calme, "ports", { "pt.h": "homelab" }).includes("nas/tcp/445") && visees(onglet(calme, "ports", { "pt.q": "postgres" }), "portouvert").length === 1 && p.includes('data-copier="3001"'));
  controle("ports : machine éteinte, dit sans liste", /éteint|ne répond pas/.test(onglet(rouge, "ports")) && visees(onglet(rouge, "ports"), "portouvert").length === 0);
  const toutes = (m) => [...m.securite.failles.actions.map((x) => ["faille", x.id]), ...m.securite.sorties.dest.map((x) => ["sortie", x.id]), ...m.securite.ouvert.domaines.map((x) => ["site", x.nom]), ...Object.values(m.securite.ports).flatMap((x) => (x.liste || []).map((k) => ["portouvert", k.cle]))].map((x) => fiche(m, ...x));
  controle("fiches de sécurité : toutes s'ouvrent, aucune valeur absente à l'écran", [calme, rouge, panne].every((m) => toutes(m).every((h) => h && !MAUVAIS.test(h))) && ["faille", "sortie", "site", "portouvert"].every((g) => fiche(calme, g, "zzz") === ""));
  const ePiege = exemple("calme"); ePiege.slow.egress.destinations[0].service = "<img src=x>"; ePiege.slow.vulns.actions[0].title = "<img src=x>"; ePiege.slow.public.endpoints[0].domain = "<img src=x>"; ePiege.detail.ports.hosts.nas.ports[0].owner = "<img src=x>"; ePiege.detail.ports.hosts.nas.ports[0].service = "<img src=x>";
  const mp = modele(ePiege, 0); controle("sécurité : texte piégé neutralisé partout", !/<img/.test(tous(mp) + toutes(mp).join("")));
}

/* ---------- pilote.js et vue-pilote.js : ce que le pilote a le droit de faire, ce qu'il a décidé, ce qu'il a vraiment lancé ---------- */
{
  const { pilote } = await depuis("neuf/js/pilote.js"), P = (f = () => {}) => { const d = exemple("calme").detail.pilote; f(d); return pilote(d); }, avec = (f, ui) => { const e = exemple("calme"); f(e.detail.pilote); const m = modele(e, 0); return fiche(m, "pilote", "", ui); };
  const p = P(), classe = (x, id) => x.classes.find((c) => c.id === id), MAUVAIS = /NaN|undefined|null|\[object/;
  controle("pilote : rien de lu, rien d'inventé", !pilote(undefined).lu && pilote(undefined).classes.length === 0 && pilote({ classes: "x", runs: 3 }).lances === null && !vide.pilote.lu);
  controle("pilote : mode en vigueur, droits et raisons du refus", p.lu && classe(p, "redemarrage").mode === "préavis" && classe(p, "redemarrage").droits.autonome.ok && !classe(p, "maj_images").droits.autonome.ok && /lancements manuels/.test(classe(p, "maj_images").droits.autonome.raisons[0]));
  controle("pilote : c'est le mode en vigueur qui compte, pas le mode signé", classe(P((d) => { d.classes[0].effective = "ombre"; }), "redemarrage").mode === "ombre");
  const saute = (d) => { Object.assign(d.classes[0], { mode: "ombre", effective: "ombre", mandate_expires: null, tripped_at: 1699990000, mode_since: 1699990000 }); };
  controle("pilote : disjoncté seulement si l'arrêt date du mode en cours", classe(P(saute), "redemarrage").saute === 1699990000 && classe(P((d) => { Object.assign(d.classes[0], { tripped_at: 5, mode_since: 9 }); }), "redemarrage").saute === null);
  const lance = (r) => P((d) => { d.runs = [{ title: "x", host: "nas", start: 1, finished: 2, launched: true, done: 1, total: 1, classe: "maj_images", ...r }]; }).lances[0];
  controle("lancé : fait, en partie, défait", lance({ status: "fait" }).ton === "ok" && /1 sur 3/.test(lance({ status: "fait", total: 3 }).mot) && lance({ status: "fait", total: 3 }).ton === "wn" && /comme avant/.test(lance({ status: "échec", undo: "fait", done: 0 }).mot) && /partiel/.test(lance({ status: "échec", undo: "fait", done: 1 }).mot));
  controle("lancé : « à confirmer » dès que la fin n'est pas prouvée", lance({ status: "échec" }).ton === "cr" && /confirmer/.test(lance({ status: "échec" }).mot) && /confirmer/.test(lance({ status: "périmé" }).mot) && /confirmer/.test(lance({ status: "zzz" }).mot) && /confirmer/.test(lance({ status: "annulé" }).mot));
  controle("lancé : « pas lancé » seulement si rien n'est parti", ["échec", "reporté", "périmé", "annulé", "simulé"].every((status) => lance({ status, launched: false }).mot === "Pas lancé"));
  const dec = (d) => P((x) => { x.decisions = [{ id: "a", t: 1, title: "x", classe: "maj_images", mode: "ombre", verdict: "lancer", raison: "", faits: null, ...d }]; }).decisions[0];
  controle("décision : en observation, il « aurait lancé »", dec({}).mot === "Aurait lancé" && dec({}).contestable && !dec({ mode: "préavis" }).contestable && !/^lancé/i.test(dec({ mode: "préavis" }).mot) && dec({ verdict: "écarté" }).mot === "Écarté");
  const faits = Object.fromEntries(dec({ faits: { slot: null, backup_age_h: 7.4, parity: null, targets_ok: true, host_busy_night: false, night_taken: null, db_project: false, docker_free: 32212254720, worst_end_ok: false } }).faits);
  controle("décision : faits relevés en clair, « inconnu » quand il manque une valeur", faits["Créneau"] === "aucun" && faits["Dernière sauvegarde"] === "il y a 7 h" && faits["Nuit déjà prise"] === "inconnu" && faits["Base de données"] === "non" && /30/.test(faits["Place libre pour Docker"]) && faits["Fini avant 8 h au pire"] === "non");

  const f = fiche(calme, "pilote", ""), ui = (o) => fiche(calme, "pilote", "", o);
  controle("fiche du pilote : aucune valeur absente à l'écran", [vide, calme, rouge, panne].every((m) => !MAUVAIS.test(fiche(m, "pilote", ""))) && /Lecture/.test(fiche(vide, "pilote", "")) && f.length > 500);
  controle("fiche du pilote : arrêt sans phrase secrète, reprise avec", f.includes('data-pilote="arreter"') && !f.includes("data-reprise") && (() => { const h = avec((d) => { d.stopped = true; }); return h.includes("data-reprise") && h.includes('name="phrase"') && !h.includes('data-pilote="arreter"') && /Arrêté/.test(h); })());
  controle("fiche du pilote : rien à signer tant qu'on ne choisit pas un autre mode", !f.includes("data-signe") && ui({ "pi.redemarrage": "autonome" }).includes('data-signe="redemarrage" data-mode="autonome"') && !ui({ "pi.redemarrage": "préavis" }).includes("data-signe"));
  controle("fiche du pilote : mode pas encore permis, les raisons et aucun formulaire", (() => { const h = ui({ "pi.maj_images": "autonome" }); return !h.includes("data-signe") && /lancements manuels/.test(h); })());
  controle("fiche du pilote : retirer un droit ne demande pas la phrase secrète", (() => { const h = ui({ "pi.redemarrage": "ombre" }); return h.includes('data-pilote="retirer" data-classe="redemarrage"') && !h.includes("data-signe"); })());
  controle("fiche du pilote : renouveler un mandat", (() => { const h = ui({ "pi.renouvelle": "redemarrage" }); return f.includes('data-regle="pi.renouvelle"') && h.includes('data-signe="redemarrage" data-mode="préavis"'); })());
  controle("fiche du pilote : après un échec, on ne repart qu'en préavis", (() => { const h = avec(saute, { "pi.redemarrage": "autonome" }); return /échec/.test(h) && !h.includes('data-mode="autonome"'); })());
  controle("fiche du pilote : ce soir, en observation, rien ne sera lancé", /rien ne sera lancé/i.test(f) && !/rien ne sera lancé/i.test(avec((d) => { Object.assign(d.classes[1], { mode: "préavis", effective: "préavis", mandate_expires: 1701728000 }); })));
  controle("fiche du pilote : le retour arrière ne rend pas les données, c'est écrit", (f.match(/pas les données/g) || []).length === 2);
  controle("fiche du pilote : retenue à lever, avec ce que ça ne fait pas", f.includes('data-pilote="lever" data-action="maj:nas:recettes-exemple"') && /ne lance rien/.test(f));
  controle("fiche du pilote : agenda illisible, à confirmer", /à confirmer/i.test(avec((d) => { d.runs = null; })) && !/à confirmer/i.test(f));
  controle("fiche du pilote : sur une instance de test, pas de signature", (() => { const h = avec((d) => { d.staging = true; }, { "pi.redemarrage": "autonome" }); return !h.includes("data-signe") && /test/.test(h); })());
  const d1 = fiche(calme, "decision", "dec-1"), d2 = fiche(calme, "decision", "dec-2");
  controle("décision : la raison, l'enquête, et « Pas d'accord » en observation seulement", d1.includes("12 échecs de suite") && d1.includes("Délai dépassé") && !d1.includes("data-desaccord") && d2.includes('data-desaccord="dec-2"') && fiche(calme, "decision", "dec-2", { "pi.non": ["dec-2"] }).includes("data-retire") && fiche(calme, "decision", "zzz") === "");
  const ligne = (f2) => { const e = exemple("calme"); f2(e.detail.pilote); return page("aujourdhui", modele(e, 0)); };
  controle("aujourd'hui : une ligne pour le pilote, en rouge s'il est arrêté", page("aujourdhui", calme).includes('data-ouvre="pilote"') && /Arrêté/.test(ligne((d) => { d.stopped = true; })) && !page("aujourdhui", vide).includes('data-ouvre="pilote"'));
  const ePiege = exemple("calme"), X = "<img src=x>"; Object.assign(ePiege.detail.pilote.classes[0], { label: X, can: { "préavis": [false, [X]], autonome: [false, [X]] } }); ePiege.detail.pilote.decisions[0] = { ...ePiege.detail.pilote.decisions[0], title: X, raison: X, faits: [X], enquete: { name: X, state: X, health: X, image: X, contexte: [X], logs: [X] } }; ePiege.detail.pilote.holds[0].titre = X; ePiege.detail.pilote.runs[0].title = X; ePiege.detail.pilote.classes[1].tonight.title = X;
  const mp = modele(ePiege, 0); controle("pilote : texte piégé neutralisé", !/<img/.test(fiche(mp, "pilote", "", { "pi.redemarrage": "autonome" }) + fiche(mp, "decision", "dec-1") + page("aujourdhui", mp)));
}

/* ---------- ia.js et vue-assistant.js : questions, rapport du matin, analyse, conseils ---------- */
{
  const { ia, suivre, nouveauTour, memoire, couper } = await depuis("neuf/js/ia.js"), { rediger } = await depuis("neuf/js/vue-assistant.js"), { questionner } = await depuis("neuf/js/actions.js");
  const MAUVAIS = /NaN|undefined|null|\[object/, A = (ui = {}, m = calme) => fiche(m, "assistant", "", ui);
  controle("ia : rien de lu, rien d'inventé", !vide.ia.assistant.lu && vide.ia.analyse.niveau === null && !vide.ia.rapport.lu && vide.ia.conseils.niveau === null && vide.ia.previsions.length === 0);
  controle("ia : analyse, rapport et conseils traduits", calme.ia.analyse.mot === "À surveiller" && calme.ia.analyse.ton === "wn" && calme.ia.analyse.risques.length === 2 && calme.ia.rapport.ton === "wn" && calme.ia.rapport.incidents[0].grave === "wn" && calme.ia.conseils.recos[0].priorite === "P1" && calme.ia.conseils.recos[0].constats[0] === "Photos copiées une seule fois");
  controle("ia : une valeur inconnue du serveur ne casse rien", ia({ der: { ai: { status: "ok", result: { etat_global: "zzz", risques: "x" } }, night: [], architect: { result: 3 } }, detail: {} }).analyse.niveau === null);
  controle("à prévoir : le plus proche d'abord, rien sans date", calme.ia.previsions.map((x) => x.titre).join() === "Certificat TLS films.exemple.test,Disque 4 presque plein");

  /* une question et sa réponse : le serveur envoie des événements, un par ligne */
  const fil = [{ type: "start", engine: "local", model: "m", notices: [], sources: [{ id: "D1", title: "Disques", text: "88 %", view: "storage" }, { id: "D2", title: "Notes", text: "x", view: "scores" }], logs: [{ id: "L1", text: "ligne" }], redacted: false }, { type: "delta", text: "Le disque " }, { type: "delta", text: "4 [D1]" }, { type: "done", answer: "Le disque 4 [D1]", cited: ["D1"], uncited: false, dropped_citations: 0, duration_s: 4.2, engine: "local", model: "m", can_cloud: true }];
  const debut = nouveauTour("Quel disque ?", "auto"), milieu = fil.slice(0, 3).reduce(suivre, debut), fini = fil.reduce(suivre, debut);
  controle("conversation : elle avance sans modifier l'étape d'avant", debut.texte === "" && milieu.texte === "Le disque 4 [D1]" && milieu.etat === "cours" && fini.etat === "fini" && fini.sources.length === 3 && fini.cites.join() === "D1" && fini.refaire);
  controle("conversation : erreur du serveur gardée, la question reste", suivre(debut, { type: "error", error: "IA occupée", can_cloud: true }).etat === "echec" && suivre(debut, { type: "zzz" }).etat === "cours");
  controle("conversation : trois derniers échanges finis, rien d'autre, partent comme contexte", memoire([fini, { ...fini, question: "b" }, { ...debut }, { ...fini, question: "c" }, { ...fini, question: "d" }]).map((x) => x.q).join() === "b,c,d");
  controle("flux coupé au milieu d'une ligne : la suite est attendue", (() => { const [l1, r1] = couper("", '{"a":1}\n{"b"'), [l2, r2] = couper(r1, ":2}\n"); return l1.length === 1 && l2[0].b === 2 && r2 === "" && couper("", "pas du json\n")[0].length === 0; })());

  const morceaux = (txt) => ({ ok: true, body: new ReadableStream({ start(c) { const o = new TextEncoder().encode(txt); for (let i = 0; i < o.length; i += 7) c.enqueue(o.slice(i, i + 7)); c.close(); } }) });
  let parti = null; const recus = [];
  await questionner({ question: "é ?" }, { surEvenement: (e) => recus.push(e), envoyer: async (u, o) => { parti = [u, o]; return morceaux(fil.map((e) => JSON.stringify({ ...e, accent: "é" })).join("\n")); } });
  controle("envoi d'une question : en-tête exigé, événements lus même coupés en deux, dernière ligne sans retour", parti[0] === "/api/chat/ask" && parti[1].headers["X-InfraDash"] === "1" && recus.length === 4 && recus.at(-1).type === "done" && recus[0].accent === "é");
  const echecs = []; await questionner({}, { surEvenement: (e) => echecs.push(e), envoyer: async () => { throw new TypeError("x"); } }); await questionner({}, { surEvenement: (e) => echecs.push(e), envoyer: async () => ({ ok: false, status: 503 }) });
  controle("envoi d'une question : une panne devient une réponse à afficher", echecs.length === 2 && echecs.every((e) => e.type === "error" && e.error));
  const faux = []; let envoye = false; await questionner({ question: "x" }, { exemple: true, surEvenement: (e) => faux.push(e), envoyer: async () => { envoye = true; }, attendre: async () => {} });
  controle("exemple : réponse inventée, rien n'est envoyé", !envoye && faux.at(-1).type === "done" && /exemple/i.test(faux.at(-1).answer));

  controle("réponse : gras, code, listes, citations", (() => { const h = rediger("Le **disque 4** :\n- plein `df -h`\n- chaud [D1][L2]\n\n1. un\n2. deux"); return h.includes("<b>disque 4</b>") && h.includes("<code>df -h</code>") && (h.match(/<ul/g) || []).length === 1 && (h.match(/<ol/g) || []).length === 1 && (h.match(/class="cite"/g) || []).length === 2; })());
  controle("réponse : bloc de commandes à copier, même s'il n'est pas encore fermé", rediger("Lance :\n```bash\ndocker ps\nuptime\n```\nfin").includes("data-copie") && /docker ps\nuptime/.test(rediger("```\ndocker ps\nuptime")) && !/```/.test(rediger("```\ndocker ps")));
  controle("réponse : rien de ce qu'écrit le modèle ne devient du code de page", !/<img|<script|href="javascript/i.test(rediger("<img src=x> **<script>** `<img>`\n```\n<img>\n```\n[x](javascript:alert(1))")));

  const h0 = A();
  controle("assistant : ses rapports et des questions prêtes tant que rien n'est demandé", ["rapport", "analyse", "conseils"].every((g) => h0.includes(`data-ouvre="${g}"`)) && (h0.match(/data-demande=/g) || []).length >= 3 && h0.includes("data-question-ia") && h0.includes('data-garde="ia"'));
  const h1 = A({ "ia.tours": [fini] });
  controle("assistant : la réponse, ce qu'elle cite en premier, et où le voir dans la nouvelle interface", /Quel disque\s\?/.test(h1) && h1.indexOf("Disques") < h1.indexOf("Notes") && h1.includes('href="#machines"') && !/href="(\/|#storage)/.test(h1) && h1.includes("data-refaire") && !h1.includes("data-demande="));
  controle("assistant : sans source citée, il le dit", /aucune source/i.test(A({ "ia.tours": [{ ...fini, cites: [], sansSource: true }] })) && !/aucune source/i.test(h1));
  controle("assistant : en cours, on peut l'arrêter", A({ "ia.tours": [milieu] }).includes("data-arrete-ia") && !h1.includes("data-arrete-ia"));
  controle("assistant : moteur en ligne proposé seulement s'il existe", h0.includes('data-val="cloud"') && (() => { const e = exemple("calme"); e.detail.assistant.cloud = false; const h = fiche(modele(e, 0), "assistant", "", { "ia.tours": [{ ...fini, refaire: true }] }); return !h.includes('data-val="cloud"') && !h.includes("data-refaire"); })());
  controle("assistant : NAS éteint, l'IA locale l'est aussi, c'est dit", /NAS est éteint/.test(A({}, rouge)) && !/NAS est éteint/.test(h0));
  controle("assistant : envoi en ligne, ce qui est masqué est dit", /masqu/i.test(A({ "ia.tours": [{ ...fini, masque: true }] })) && /masqu/i.test(A({ "ia.moteur": "cloud" })));
  const rap = fiche(calme, "rapport", ""), ana = fiche(calme, "analyse", ""), con = fiche(calme, "conseils", "");
  controle("rapport du matin : incidents, commandes à copier, ce qui a changé", rap.includes("Copie des documents en retard") && rap.includes("docker logs --tail 50 copie-exemple") && rap.includes("data-copie") && rap.includes("recettes-exemple est passé") && rap.includes("data-dossier"));
  controle("rapport du matin : sans IA, il le dit et donne la raison", (() => { const e = exemple("calme"); Object.assign(e.derived.night, { ia: false, raison: "NAS éteint" }); return /NAS éteint/.test(fiche(modele(e, 0), "rapport", "")); })());
  controle("analyse : risques par probabilité, actions, et de quoi la relancer", ana.indexOf("Serveur de films exposé") < ana.indexOf("Disque 4 bientôt plein") && ana.includes('data-relance="analyse"') && ana.includes("Déplacer les vieux fichiers"));
  const enCours = exemple("calme"); enCours.derived.ai.status = "en_cours"; enCours.derived.architect.status = "erreur"; enCours.derived.architect.error = "GPU occupé";
  controle("analyse en cours : pas de second départ ; conseils en erreur : la raison, et les derniers conseils restent", !fiche(modele(enCours, 0), "analyse", "").includes('data-relance="analyse"') && /GPU occupé/.test(fiche(modele(enCours, 0), "conseils", "")) && fiche(modele(enCours, 0), "conseils", "").includes("Une copie des photos hors du NAS"));
  controle("conseils : priorité, étapes, vérification et retour arrière", con.includes("P1") && con.includes("Programmer la copie le dimanche") && /Un album restauré/.test(con) && /Supprimer la tâche programmée/.test(con) && /Ajouter une machine/.test(con));
  const IA = ["assistant", "rapport", "analyse", "conseils"];
  controle("fiches de l'assistant : aucune valeur absente à l'écran, sur tous les jeux", [vide, calme, rouge, panne].every((m) => IA.every((g) => { const h = fiche(m, g, ""); return h && !MAUVAIS.test(h); })));
  controle("historique : une carte « À prévoir »", /À prévoir/.test(page("historique", calme)) && /26 jours/.test(page("historique", calme).replace(/\u00a0/g, " ")) && !/À prévoir/.test(page("historique", vide)));
  const X = "<img src=x>", eP = exemple("calme"), D = eP.derived; D.ai.result.synthese = D.ai.result.risques[0].titre = D.ai.result.actions_prioritaires[0].action = X; D.night.resume = D.night.incidents[0].titre = D.night.proposals[0].steps[0].cmd = D.night.changes[0] = X; D.architect.result.synthese = D.architect.result.recommandations[0].titre = D.architect.result.recommandations[0].etapes[0] = X; D.forecasts.items[0].title = X; eP.detail.assistant.errors = [X];
  const mp = modele(eP, 0); controle("assistant : texte piégé neutralisé partout", !/<img/.test(IA.map((g) => fiche(mp, g, "", { "ia.tours": [{ ...fini, question: X, texte: X, avis: [X], sources: [{ id: "D1", titre: X, texte: X, vue: X }], modele: X }] })).join("") + fiche(mp, "assistant", "", { "ia.tours": [{ ...debut, etat: "echec", erreur: X }] }) + page("historique", mp) + page("aujourdhui", mp)));
}

/* ---------- plus aucun renvoi vers l'ancienne interface ---------- */
{
  const { adresse } = await depuis("neuf/js/morceaux.js"), ANCIENNES = ["today", "overview", "scores", "machines", "containers", "ports", "vulns", "egress", "ai", "planning", "storage", "backups", "network", "lan", "flows", "insights", "journal", "architect"];
  controle("anciennes vues : chacune a sa place dans la nouvelle interface", ANCIENNES.every((v) => adresse(v) && /^#(aujourdhui|machines|reseau\/|securite\/|historique)/.test(adresse(v).lien)) && adresse("zzz") === null && adresse("") === null);
  const t = calme.travaux.taches.find((x) => x.role === "toi" && x.page === "#ports"); controle("tâche à faire soi-même : mène à la bonne page, dans la nouvelle interface", t && fiche(calme, "tache", t.cle).includes('href="#securite/ports"'));
}

/* ---------- chaque nom importé existe dans le fichier visé : sans outil de construction, l'erreur ne se verrait qu'à l'écran, et seulement
   sur un appareil avec WebGL pour les fichiers de la baie (elle y retombe sur l'image fixe sans rien casser d'autre) ---------- */
{
  const dossier = new URL("../static/neuf/js/", import.meta.url), { readdirSync, readFileSync } = await import("node:fs"), lit = (f) => readFileSync(new URL(f, dossier), "utf8");
  /* « export const A = 1, B = 2 » compte aussi : on cherche le nom suivi de « = » ou de « ( » sur une ligne qui commence par export */
  const exporte = (f, nom) => new RegExp(`^export .*\\b${nom}\\b(?: =|\\(| extends| \\{|,| \\})`, "m").test(lit(f));
  const absents = [];
  for (const f of readdirSync(dossier).filter((n) => n.endsWith(".js"))) for (const [, noms, cible] of lit(f).matchAll(/^import \{([^}]*)\} from "\.\/([\w-]+\.js)"/gm)) {
    for (const nom of noms.split(",").map((x) => x.trim().split(" as ")[0]).filter(Boolean)) if (!exporte(cible, nom)) absents.push(`${f} : ${nom} absent de ${cible}`);
  }
  controle(`imports : chaque nom importé existe ${absents.join(" ; ")}`.trim(), !absents.length);
}

console.log(`${n} contrôles passés.`);
