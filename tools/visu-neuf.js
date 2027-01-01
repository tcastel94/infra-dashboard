/* InfraDash — contrôle visuel de la nouvelle interface (/neuf/), pour une session cloud.

   Ouvre l'interface d'un serveur de test déjà lancé (http://127.0.0.1:7070, INFRADASH_STAGING=1) dans Chromium
   (Playwright préinstallé), la manipule sur les jeux d'exemple et prend des captures pour les regarder à l'œil.
   Usage : node tools/visu-neuf.js [dossier des captures]   (par défaut : $TMPDIR/visu-neuf, jamais dans le dépôt)
           SEUL=panne node tools/visu-neuf.js …             ne lance que les contrôles dont le nom contient « panne »
           node tools/visu-neuf.js --affiche                refait static/neuf/img/baie.jpg, l'image montrée quand la 3D est impossible
   Sortie : une ligne « ok » ou « ÉCHEC » par contrôle, puis « N contrôles passés. » ; code retour 1 s'il y a un échec.
   Toute erreur de page ou de console pendant un contrôle le fait échouer. Aucune valeur affichée n'est jugée.
   Deux navigateurs : l'un sans WebGL (rapide, contrôle la page et l'image fixe), l'autre avec la 3D calculée par le processeur.
   La fluidité ne se mesure pas ici : il n'y a pas de carte graphique dans le cloud. */
"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");
const { chromium } = require("playwright");

const BASE = "http://127.0.0.1:7070";
const REPO = path.resolve(__dirname, "..");
const AFFICHE = process.argv[2] === "--affiche";
const OUT = path.resolve((!AFFICHE && process.argv[2]) || path.join(process.env.TMPDIR || os.tmpdir(), "visu-neuf"));
if (OUT === REPO || OUT.startsWith(REPO + path.sep)) {
  console.log(`ÉCHEC dossier des captures : ${OUT} est dans le dépôt`);
  process.exit(1);
}
fs.mkdirSync(OUT, { recursive: true });
const EXEMPLE = (nom) => JSON.parse(fs.readFileSync(path.join(REPO, "static", "demo", `neuf-${nom}.json`), "utf8"));

const nav = {};
const verifie = (cond, msg) => { if (!cond) throw new Error(msg); };
const PC = { width: 1440, height: 900 }, TEL = { width: 390, height: 844 };
const REFUS = /^Failed to load resource/;   // requêtes que le contrôle fait échouer lui-même
const BRUIT = /GPU stall due to ReadPixels/;

const photo = (page, nom) => page.screenshot({ path: path.join(OUT, nom + ".png"), timeout: 60000 });
const texte = (page, sel) => page.$eval(sel, (e) => e.innerText);
/* fiche ouverte dont le texte contient « mot » : on attend l'état, pas un délai (la 3D calculée par le processeur ralentit la page) */
const ficheOuverte = (page, mot) => page.waitForFunction((m) => document.body.dataset.fiche && document.querySelector("#fiche .corps").innerText.includes(m), mot, { timeout: 8000 })
  .catch(() => { throw new Error(`pas de fiche « ${mot} »`); });
const pret = (page) => page.waitForFunction(() => document.body.classList.contains("pret"), null, { timeout: 40000 });
/* rien ne dépasse en largeur : ni la page, ni un élément visible */
const deborde = (page) => page.evaluate(() => {
  if (document.documentElement.scrollWidth > innerWidth) return `page large de ${document.documentElement.scrollWidth}`;
  for (const e of document.querySelectorAll("main *, .fiche *, .menu nav *")) {
    if (e.closest("svg") || !e.getClientRects().length || getComputedStyle(e).visibility === "hidden" || (e.closest(".pastilles") && e.closest(".pastilles") !== e && getComputedStyle(e.closest(".pastilles")).overflowX === "auto")) continue;   // rangée qui défile du doigt
    const r = e.getBoundingClientRect(); if (r.right > innerWidth + 1 || r.left < -1) return `${e.tagName}.${e.className} de ${Math.round(r.left)} à ${Math.round(r.right)}`;
  }
  return "";
});

/* ---------- les contrôles : [nom, avec 3D ou non, fonction] ; « ouvrir » rend une page neuve dont les erreurs sont notées ---------- */
const CONTROLES = [];
const controle = (nom, fn) => CONTROLES.push({ nom, fn, avec3d: false });
const controle3d = (nom, fn) => CONTROLES.push({ nom, fn, avec3d: true });

for (const [nomTaille, taille] of [["pc", PC], ["tel", TEL]]) {
  controle(`${nomTaille} : les 5 pages s'ouvrent, rien ne dépasse, fiche du NAS fermée par Échap, focus rendu`, async (ouvrir) => {
    const page = await ouvrir("/neuf/?demo=calme", { taille });
    for (const [id, titre] of [["aujourdhui", ""], ["machines", "Machines"], ["reseau", "Qui parle à qui"], ["securite", "corrections urgentes"], ["historique", "sur 100"]]) {
      await page.click(`nav a[href="#${id}"]`);
      await page.waitForTimeout(900);
      verifie(await page.getAttribute("body", "data-page") === id, `page ${id} non affichée`);
      verifie((await texte(page, "#vue h1")).includes(titre), `titre de la page ${id}`);
      const d = await deborde(page); verifie(!d, `page ${id} : ${d}`);
      await photo(page, `${nomTaille}-${id}`);
    }
    await page.click('nav a[href="#machines"]');
    await page.click('#vue [data-ouvre="machine"][data-id="nas"]');
    await page.waitForTimeout(900);
    verifie(await page.isVisible("#fiche"), "la fiche ne s'ouvre pas");
    verifie((await texte(page, "#fiche h2")) === "NAS", "ce n'est pas la fiche du NAS");
    const d = await deborde(page); verifie(!d, `fiche : ${d}`);
    await photo(page, `${nomTaille}-fiche-nas`);
    await page.keyboard.press("Escape");
    await page.waitForTimeout(500);
    verifie(!(await page.isVisible("#fiche")), "Échap ne ferme pas la fiche");
    verifie(await page.evaluate(() => document.activeElement.dataset.id) === "nas", "le focus n'est pas rendu à la ligne du NAS");
  });
}

controle("fiche fermée par le fond et par la croix", async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=calme#machines", { taille: TEL });
  for (const fermer of [() => page.touchscreen.tap(195, 60), () => page.click(".croix")]) {
    await page.click('#vue [data-ouvre="machine"][data-id="clawhost"]'); await page.waitForTimeout(700);
    verifie(await page.isVisible("#fiche"), "la fiche ne s'ouvre pas");
    await fermer(); await page.waitForTimeout(500);
    verifie(!(await page.isVisible("#fiche")), "la fiche reste ouverte");
  }
});

controle("toutes les fiches du menu s'ouvrent, menu replié ou non", async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=calme");
  const n = await page.$$eval("#mini button", (b) => b.length); verifie(n >= 7, `${n} éléments dans « Dans la baie »`);
  for (let i = 0; i < n; i++) {
    await page.click(`#mini button:nth-child(${i + 1})`); await page.waitForTimeout(700);
    verifie((await texte(page, "#fiche .corps")).length > 20, `fiche ${i + 1} vide`);
    const d = await deborde(page); verifie(!d, `fiche ${i + 1} : ${d}`);
    await photo(page, `fiche-${i + 1}`); await page.keyboard.press("Escape");
  }
  await page.click("#plier"); await page.waitForTimeout(800);
  verifie((await page.locator(".menu").boundingBox()).width < 90, "le menu ne se replie pas");
  await photo(page, "pc-menu-replie");
});

controle("jour rouge : machines éteintes, aucune couleur de panne", async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=rouge"); await page.waitForTimeout(1000);
  verifie(await page.getAttribute("body", "data-humeur") !== "panne", "l'état est « panne »");
  verifie(!(await page.$(".cr")), "un voyant de panne est affiché");
  verifie((await texte(page, "#mini")).includes("éteint, prévu"), "« éteint, prévu » absent du menu");
  await page.click('nav a[href="#machines"]'); await page.waitForTimeout(500);
  verifie((await texte(page, "#vue")).includes("éteint, prévu") && !(await page.$(".cr")), "page Machines : « éteint, prévu » absent, ou couleur de panne");
});

controle("panne : visible sur l'accueil et dans le menu", async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=panne"); await page.waitForTimeout(1000);
  verifie(await page.getAttribute("body", "data-humeur") === "panne", "l'état n'est pas « panne »");
  verifie(await page.$("#mini .cr"), "aucun voyant de panne dans le menu");
});

/* faille critique non acquittée : le serveur la range dans les alertes, rien n'est arrêté */
const FAILLE = { key: "vuln:exemple", level: "crit", title: "Faille critique dans exemple", detail: "Une version corrigée existe.", source: "vulnérabilités", host: "homelab", acked: false, first_seen: 1 };
const calmeAvec = (changer) => (p) => p.route("**/demo/neuf-calme.json", (r) => { const e = EXEMPLE("calme"); changer(e); return r.fulfill({ json: e }); });
controle("à surveiller : titre en ambre, ni calme ni panne", async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=calme", { avant: calmeAvec((e) => e.derived.alerts.active.push(FAILLE)) }); await page.waitForTimeout(1000);
  verifie((await texte(page, "#vue h1")).includes("Faille"), "le titre n'est pas celui de l'alerte");
  verifie(await page.$eval("#vue h1", (e) => getComputedStyle(e).color) === "rgb(255, 181, 71)", "le titre n'est pas en ambre");
});

controle("serveur coupé : « Déconnecté », puis reprise seule", async (ouvrir) => {
  let coupe = true;
  const page = await ouvrir("/neuf/", { attendues: REFUS, avant: async (p) => {
    await p.clock.install();
    await p.route("**/api/state", (r) => r.fulfill({ json: EXEMPLE("calme") }));
    await p.route("**/api/stream", (r) => (coupe ? r.abort() : r.fulfill({ contentType: "text/event-stream", body: `event: live\ndata: {"t": ${Date.now() / 1000}, "live": {}}\n\n` })));
  } });
  await page.clock.runFor(2000);
  verifie((await texte(page, "#lecture")).includes("En direct"), `au départ : « ${await texte(page, "#lecture")} »`);
  await page.clock.runFor(25000);
  verifie((await texte(page, "#lecture")).includes("Déconnecté depuis"), `après 25 s de silence : « ${await texte(page, "#lecture")} »`);
  verifie((await texte(page, "#vue h1")) === "Déconnecté" && /Dernier état connu à \d\d:\d\d/.test(await texte(page, "#vue .lead p")), `titre après la coupure : « ${await texte(page, "#vue .lead")} »`);
  await photo(page, "deconnecte");
  coupe = false; await page.clock.runFor(4000);
  await page.waitForFunction(() => document.querySelector("#lecture").innerText.includes("En direct"), null, { timeout: 5000 });
  verifie((await texte(page, "#vue h1")) === "Tout tourne", "le titre ne revient pas après la reprise");
});

controle("nouvelle version du serveur : rechargement attendu tant qu'une fiche est ouverte", async (ouvrir) => {
  const etat = EXEMPLE("calme"); let chargements = 0;
  const page = await ouvrir("/neuf/#machines", { attendues: REFUS, avant: async (p) => {
    p.on("load", () => chargements++);
    await p.route("**/api/state", (r) => r.fulfill({ json: { ...etat, build: "a" } }));
    await p.route("**/api/stream", async (r) => {
      await new Promise((ok) => setTimeout(ok, 1500));
      await r.fulfill({ contentType: "text/event-stream", body: `event: live\ndata: ${JSON.stringify({ t: etat.t, live: {}, build: chargements > 1 ? "a" : "b" })}\n\n` }).catch(() => {});
    });
  } });
  await page.click('#vue [data-ouvre="machine"][data-id="nas"]');
  await page.waitForTimeout(2500);
  verifie(chargements === 1 && await page.isVisible("#fiche"), "la page s'est rechargée pendant la lecture d'une fiche");
  await page.keyboard.press("Escape");
  await page.waitForFunction(() => performance.now() < 2000, null, { timeout: 5000 });
  await page.waitForTimeout(400); verifie(chargements === 2, `${chargements} chargements au lieu de 2`);
});

controle("serveur de test : aucune machine joignable, rien ne casse", async (ouvrir) => {
  const page = await ouvrir("/neuf/"); await page.waitForTimeout(3000);
  verifie(!/NaN|undefined|null|Infinity/.test(await texte(page, "body")), "valeur brute affichée");
  await photo(page, "serveur-de-test");
});

controle("sans WebGL : image fixe, fiches intactes", async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=calme"); await pret(page);
  verifie(await page.evaluate(() => document.body.classList.contains("sans3d")), "l'image fixe n'est pas affichée");
  await page.click('#mini [data-id="nas"]'); await page.waitForTimeout(700); verifie(await page.isVisible("#fiche"), "la fiche ne s'ouvre pas");
  await page.keyboard.press("Escape"); await page.waitForTimeout(700); await photo(page, "sans-webgl");
});

controle("téléphone sans WebGL : toutes les fiches de la baie restent à portée de doigt", async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=calme", { taille: TEL }); await pret(page);
  const n = await page.$$eval(".secours button", (b) => b.length); verifie(n >= 9, `${n} éléments`);
  for (const genre of ["switch", "routeur", "onduleur", "tempo", "note"]) {
    await page.click(`.secours [data-ouvre="${genre}"]`); await page.waitForTimeout(500);
    verifie(await page.isVisible("#fiche"), `la fiche « ${genre} » ne s'ouvre pas`); await page.keyboard.press("Escape"); await page.waitForTimeout(400);
  }
  const d = await deborde(page); verifie(!d, d); await page.evaluate(() => document.querySelector(".secours").scrollIntoView()); await photo(page, "tel-sans-webgl");
});

/* ---------- les boutons qui agissent : le serveur est joué par le contrôle, aucun ordre ne part ---------- */
const faux = (ordres, repondre) => async (p) => {
  const etat = EXEMPLE("calme");
  await p.route("**/api/state", (r) => r.fulfill({ json: etat }));
  await p.route("**/api/stream", (r) => r.fulfill({ contentType: "text/event-stream", body: `event: live\ndata: {"t": ${etat.t}, "live": {}}\n\n` }));
  await p.route("**/api/maint", (r) => r.fulfill({ json: { ...etat.slow.maint, agenda: etat.derived.agenda } }));
  await p.route("**/api/remedy/status", (r) => r.fulfill({ json: { run: etat.derived.remedy || null } }));
  await p.route(/\/api\/(maint\/|todo\/|actions\/)/, async (r) => {
    const q = r.request(), corps = q.postDataJSON(); ordres.push([new URL(q.url()).pathname, corps, q.headers()["x-infradash"]]);
    await r.fulfill({ json: repondre(corps, etat) });
  });
};
const depose = (corps, etat) => { const e = { ...etat.derived.agenda.entries[0], id: `e${etat.derived.agenda.entries.length}`, item_id: corps.item, title: corps.item, host: "nas", start: corps.start || etat.t, status: corps.now ? "en cours" : "planifié" }; etat.derived.agenda.entries.push(e); return { ok: true, entry: e, warnings: [] }; };

controle("actions : phrase secrète refusée puis acceptée, créneau programmé, annulation", async (ouvrir) => {
  const ordres = [], page = await ouvrir("/neuf/", { avant: faux(ordres, (c, etat) => (c.entry ? (etat.derived.agenda.entries.pop(), { ok: true }) : c.pin === "bonne" ? depose(c, etat) : { ok: false, pin: true, error: "Phrase secrète incorrecte." })) });
  await page.click('#vue [data-id="maj:lot1"]'); await page.waitForTimeout(700); await photo(page, "action-fiche");
  const d = await deborde(page); verifie(!d, d);
  await page.fill("#phrase-secrete", "fausse"); await page.waitForTimeout(4000);   // un message du flux passe toutes les 3 s
  verifie(await page.inputValue("#phrase-secrete") === "fausse", "la mise à jour de l'écran efface la saisie");
  await page.keyboard.press("Enter"); await page.waitForFunction(() => document.querySelector(".lancer .dit").textContent !== "");
  verifie(/incorrecte/.test(await texte(page, ".lancer .dit")) && await page.inputValue("#phrase-secrete") === "", "refus non affiché, ou phrase gardée");
  await page.fill("#phrase-secrete", "bonne"); await page.click('.lancer [name="quand"] >> nth=0'); await page.waitForFunction(() => document.querySelector("#toast").classList.contains("on"));
  await page.waitForTimeout(600); verifie(!(await page.isVisible("#fiche")) && /Programmé/.test(await texte(page, "#toast")), "pas de confirmation"); await photo(page, "action-programmee");
  verifie(ordres.length === 2 && ordres.every(([r, c, h]) => r === "/api/maint/approve" && h === "1" && Number.isInteger(c.start) && !("now" in c)), JSON.stringify(ordres));
  await page.click("[data-defaire]"); await page.waitForTimeout(600); verifie(ordres[2] && ordres[2][0] === "/api/maint/cancel", "l'annulation n'est pas partie");
});

controle("actions : lancer maintenant ouvre le suivi", async (ouvrir) => {
  const ordres = [], page = await ouvrir("/neuf/", { avant: faux(ordres, depose) });
  await page.click('#vue [data-id="maj:lot1"]'); await page.fill("#phrase-secrete", "x"); await page.click('.lancer [value="now"]');
  await ficheOuverte(page, "En cours"); verifie(ordres[0][1].now === true && !("start" in ordres[0][1]), JSON.stringify(ordres)); await photo(page, "action-suivi");
});

controle("actions : tout programmer, une seule phrase, chaque action à son heure", async (ouvrir) => {
  const ordres = [], page = await ouvrir("/neuf/", { avant: faux(ordres, depose) });
  await page.click('#vue [data-ouvre="lot"]'); await page.fill("#phrase-lot", "x"); await page.keyboard.press("Enter");
  await page.waitForFunction(() => document.querySelector("#toast").classList.contains("on"));
  verifie(ordres.length === 2 && ordres[0][1].start !== ordres[1][1].start && ordres.every((o) => o[1].pin === "x"), JSON.stringify(ordres));
});

controle("actions : geste qui change un réglage, question d'abord ; tâche faite, puis rouverte", async (ouvrir) => {
  const ordres = [], page = await ouvrir("/neuf/", { avant: faux(ordres, (c, etat) => (c.status ? { ...etat.derived.todo, items: etat.derived.todo.items.filter((i) => c.status === "open" || i.key !== c.key) } : { ok: true, summary: "Réglage appliqué." })) });
  await page.click('#vue [data-id="parity-tuning"]'); await page.click("[data-geste]"); await page.waitForTimeout(300); verifie(ordres.length === 0, "parti sans confirmation");
  await photo(page, "action-question"); await page.click("[data-oui]"); await page.waitForFunction(() => /appliqué/.test(document.querySelector(".sortie").textContent));
  verifie(ordres[0][0] === "/api/actions/run" && ordres[0][1].id === "parity-pause", JSON.stringify(ordres));
  await page.click('[data-statut="done"]'); await page.waitForTimeout(700); verifie(!(await page.$('#vue [data-id="parity-tuning"]')), "la tâche reste affichée");
  await page.click("[data-defaire]"); await page.waitForTimeout(500); verifie(ordres[2][1].status === "open" && await page.$('#vue [data-id="parity-tuning"]'), "la tâche n'est pas rouverte");
});

controle("actions : en exemple, rien n'est envoyé ; retour d'une fiche à l'autre", async (ouvrir) => {
  let envois = 0; const page = await ouvrir("/neuf/?demo=calme", { avant: (p) => p.on("request", (q) => { if (q.method() === "POST") envois++; }) });
  await page.click('#vue [data-ouvre="liste"]'); await page.waitForTimeout(500); await page.click('#fiche [data-id="maj:lot1"]'); await page.waitForTimeout(500);
  await page.fill("#phrase-secrete", "x"); await page.keyboard.press("Enter"); await page.waitForTimeout(300); verifie(/rien n'est envoyé/.test(await texte(page, ".lancer .dit")) && envois === 0, `${envois} envoi(s)`);
  await page.click("[data-revenir]"); await ficheOuverte(page, "À faire"); verifie(!(await page.isVisible(".revenir")), "bouton Retour de trop");
});

/* ---------- Machines et Historique ---------- */
controle("machines : la recherche filtre et garde le clavier, les boutons choisissent la machine", async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=calme#machines"), lignes = () => page.$$eval('#vue [data-ouvre="conteneur"]', (l) => l.map((b) => b.dataset.id));
  await page.click("[data-cherche]"); await page.keyboard.type("phototh", { delay: 30 });
  verifie(JSON.stringify(await lignes()) === '["nas/photos-exemple"]' && await page.evaluate(() => document.activeElement.matches("[data-cherche]")), `${await lignes()}`);
  await page.fill("[data-cherche]", ""); await page.click('[data-regle="ct.h"][data-val="homelab"]');
  verifie((await lignes()).length === 3 && (await lignes()).every((id) => id.startsWith("homelab/")), `${await lignes()}`);
  verifie(await page.getAttribute(`[data-regle="ct.h"][data-val="homelab"]`, "aria-pressed") === "true", "le bouton choisi ne reste pas enfoncé"); await page.waitForTimeout(300); await photo(page, "machines-filtre");
});

controle("tâches planifiées : recherche dans la fiche sans perdre le clavier, détail, retour à la liste filtrée", async (ouvrir) => {
  const page = await ouvrir("/neuf/#machines", { taille: TEL, avant: faux([], () => ({})) }), lignes = () => page.$$eval('#fiche [data-ouvre="planifiee"]', (l) => l.length);
  await page.click('#vue [data-ouvre="planning"]'); await page.click('#fiche [data-cherche="pl.q"]'); await page.keyboard.type("sauvegarde", { delay: 30 }); await page.waitForTimeout(3500);
  verifie(await lignes() === 3 && await page.evaluate(() => document.activeElement.dataset.cherche) === "pl.q", `${await lignes()} lignes, ou clavier perdu`);
  await page.click('#fiche [data-ouvre="planifiee"]'); await ficheOuverte(page, "Commande"); const d = await deborde(page); verifie(!d, d); await photo(page, "planifiee"); await page.click("[data-revenir]"); await ficheOuverte(page, "Tâches planifiées"); verifie(await lignes() === 3, "la recherche est perdue au retour");
});

const COURBES = EXEMPLE("courbes");
controle("courbes : lues par /api/history, trou respecté, valeurs au survol, panne de l'historique dite", async (ouvrir) => {
  const lues = []; let casse = false;
  const page = await ouvrir("/neuf/#historique", { attendues: REFUS, avant: async (p) => {
    await faux([], () => ({}))(p);
    await p.route("**/api/history?*", (r) => { const q = new URL(r.request().url()).searchParams; lues.push(`${q.get("key")}|${q.get("host")}|${q.get("range")}`); return r.fulfill({ json: casse ? { error: "requête inconnue" } : COURBES[`${q.get("key")}|${q.get("host")}`] }); });
  } });
  await page.waitForSelector('[data-courbe="cpu|*|24h"] .trait'); await page.waitForTimeout(4500);   // deux messages du flux passent : rien n'est relu
  verifie(lues.sort().join() === "cpu|clawhost|24h,cpu|homelab|24h,cpu|nas|24h", lues.join());
  verifie((await page.$eval('[data-courbe="cpu|*|24h"] .trait', (e) => e.getAttribute("d"))).match(/M/g).length === 2, "le trou du NAS est relié");
  await page.locator('[data-courbe="cpu|*|24h"] .zone').scrollIntoViewIfNeeded(); const z = await page.locator('[data-courbe="cpu|*|24h"] .zone').boundingBox();
  await page.mouse.move(z.x + z.width * 0.43, z.y + 30); await page.waitForTimeout(200); const dit = await texte(page, '[data-courbe="cpu|*|24h"]');
  verifie(/pas de mesure/.test(dit) && /\d\d:\d\d/.test(dit), dit); await photo(page, "courbe-survol");
  casse = true; await page.click('[data-regle="h.mesure"][data-val="mem"]'); await page.waitForFunction(() => /indisponible/.test(document.querySelector('[data-courbe^="mem"]').innerText));
});

controle("historique : alerte rangée puis rouverte, réglage d'envoi", async (ouvrir) => {
  const ordres = [], etat = EXEMPLE("panne"), cle = etat.derived.alerts.active[0].key;
  const page = await ouvrir("/neuf/#historique", { avant: async (p) => {
    await p.route("**/api/state", (r) => r.fulfill({ json: etat })); await p.route("**/api/stream", (r) => r.fulfill({ contentType: "text/event-stream", body: `event: live\ndata: {"t": ${etat.t}, "live": {}}\n\n` })); await p.route("**/api/history?*", (r) => r.fulfill({ json: { series: [], step: 300 } }));
    await p.route(/\/api\/(alerts\/ack|settings)$/, (r) => { const c = r.request().postDataJSON(); ordres.push(c); if (c.key) { const a = etat.derived.alerts.active.find((x) => x.key === c.key); a.acked = !c.undo; } return r.fulfill({ json: c.key ? etat.derived.alerts : { notify_unraid: true } }); });
  } });
  await page.click(`[data-acquitte="${cle}"]`); await page.waitForSelector(`[data-acquitte="${cle}"][data-rouvre]`); await page.click("[data-defaire]"); await page.waitForSelector(`[data-acquitte="${cle}"]:not([data-rouvre])`);
  await page.click('#vue [data-ouvre="reglages"]'); await page.click('[data-envoi="notify_unraid"]'); await page.waitForTimeout(300);
  verifie(JSON.stringify(ordres) === JSON.stringify([{ key: cle }, { key: cle, undo: true }, { notify_unraid: true }]), JSON.stringify(ordres));
});

/* ---------- Réseau ---------- */
for (const [nomTaille, taille] of [["pc", PC], ["tel", TEL]]) controle(`réseau, ${nomTaille} : trois onglets sans 3D, rien ne dépasse, une pièce s'ouvre et se referme`, async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=calme#reseau", { taille }); await pret(page);
  for (const [o, mot] of [["flux", "Qui parle à qui"], ["appareils", "appareils allumés"], ["cables", "câbles branchés"]]) {
    await page.click(`.onglets a[href="#reseau/${o}"]`); await page.waitForTimeout(700); verifie((await texte(page, "#vue h1")).includes(mot), `onglet ${o} : « ${await texte(page, "#vue h1")} »`);
    const d = await deborde(page); verifie(!d, `onglet ${o} : ${d}`); await photo(page, `reseau-${o}-${nomTaille}`);
  }
  await page.click('.par-piece [data-piece="Salon"]'); await page.waitForTimeout(700); verifie((await texte(page, "#vue h1")) === "Salon" && await page.getAttribute("body", "data-onglet") === "flux", "la pièce ne s'ouvre pas");
  verifie(!(await page.isVisible(".plateau-seul")), "bouton de l'animation affiché sans 3D"); await page.keyboard.press("Escape"); await page.waitForTimeout(500); verifie((await texte(page, "#vue h1")) === "Qui parle à qui", "Échap ne ramène pas à toute la maison");
});
controle("réseau : chercher, filtrer, renommer un appareil, puis annuler", async (ouvrir) => {
  const ordres = [], page = await ouvrir("/neuf/#reseau/appareils", { avant: async (p) => { await faux(ordres, () => ({ ok: true }))(p); await p.route("**/api/lan/device", (r) => { const q = r.request(); ordres.push([q.postDataJSON(), q.headers()["x-infradash"]]); return r.fulfill({ json: { ok: true } }); }); await p.route("**/api/lan", (r) => r.fulfill({ json: EXEMPLE("calme").slow.lan_inventory })); } });
  await page.fill('[data-cherche="lan.q"]', "tele"); await page.waitForTimeout(300); const trouves = await page.$$eval(".parc .appareil", (l) => l.map((b) => b.dataset.id)); verifie(trouves.includes("ex-tele") && trouves.length < 5, trouves.join());
  await page.click('.parc [data-id="ex-tele"]'); await ficheOuverte(page, "Télé"); await page.fill('.nommer [name="name"]', "Grand écran"); await page.waitForTimeout(3500); verifie(await page.inputValue('.nommer [name="name"]') === "Grand écran", "la saisie est effacée par la mise à jour");
  await page.click(".nommer .b1"); await page.waitForFunction(() => document.querySelector("#toast").classList.contains("on")); verifie(JSON.stringify(ordres) === JSON.stringify([[{ mac: "ex-tele", name: "Grand écran" }, "1"]]), JSON.stringify(ordres));
  await page.click("[data-defaire]"); await page.waitForTimeout(500); verifie(ordres.length === 2 && ordres[1][0].name !== "Grand écran", JSON.stringify(ordres));
});

/* ---------- Sécurité ---------- */
for (const [nomTaille, taille] of [["pc", PC], ["tel", TEL]]) controle(`sécurité, ${nomTaille} : trois onglets et leurs fiches sans 3D, rien ne dépasse`, async (ouvrir) => {
  const page = await ouvrir("/neuf/?demo=calme#securite", { taille }); await pret(page);
  for (const [o, mot, f] of [["failles", "corrections urgentes", "faille"], ["internet", "pays", "sortie"], ["internet", "pays", "site"], ["ports", "ports sur NAS", "portouvert"]]) {
    await page.click(`.onglets a[href="#securite/${o}"]`); await page.waitForTimeout(600); verifie((await texte(page, "#vue h1")).includes(mot), `onglet ${o} : « ${await texte(page, "#vue h1")} »`);
    let d = await deborde(page); verifie(!d, `onglet ${o} : ${d}`); await photo(page, `securite-${o}-${nomTaille}`);
    await page.click(`#vue button[data-ouvre="${f}"]`); await page.waitForTimeout(700); d = await deborde(page); verifie(await page.isVisible("#fiche") && !d, `fiche ${f} : ${d || "fermée"}`); await photo(page, `securite-${f}-${nomTaille}`); await page.keyboard.press("Escape"); await page.waitForTimeout(400);
  }
});
/* le serveur joué : relecture en deux temps, et les lectures à la demande */
const fauxSecurite = (lues, suite) => async (p) => {
  const etat = EXEMPLE("calme"), d = etat.detail; etat.detail = undefined;
  await p.route("**/api/state", (r) => r.fulfill({ json: etat }));
  await p.route("**/api/stream", (r) => r.fulfill({ contentType: "text/event-stream", body: `event: live\ndata: {"t": ${etat.t}, "live": {}}\n\n` }));
  await p.route(/\/api\/(vulns|ports|pilot|chat)(\/|\?|$)/, (r) => {
    const q = r.request(), u = new URL(q.url()), ordre = q.method() === "POST"; lues.push(`${q.method()} ${u.pathname}${u.search}${ordre ? ` ${q.postData()} ${q.headers()["x-infradash"]}` : ""}`);
    const reponses = { "/api/vulns/refresh": () => (ordre ? { accepted: true } : suite()), "/api/vulns": () => ({ ...etat.slow.vulns, ...d.vulns }), "/api/ports": () => ({ ...etat.slow.ports, ...d.ports }), "/api/ports/free": () => (u.searchParams.get("from") === "99" ? { error: "plage refusée" } : { ports: [3001, 3002] }) };
    return r.fulfill({ json: (reponses[u.pathname] || (() => ({})))() });
  });
};
controle("sécurité : revérifier une faille, avancement dit, verdict du serveur et rien d'autre", async (ouvrir) => {
  const lues = [], id = EXEMPLE("calme").slow.vulns.actions[0].id; let tour = 0;
  const fini = { status: "ok", finished: 2, focus: id, diff: { before: 10, after: 9, resolved: [{ id }], focus: { id, title: "x", host: "nas", verdict: "incertain", reason: "le NAS n'a pas pu être relu", reread: false } } };
  const page = await ouvrir("/neuf/#securite/failles", { avant: fauxSecurite(lues, () => (tour++ < 2 ? { status: "en_cours", phase: "analyse", started: 1, expected_s: 60, focus: id } : fini)) });
  await page.waitForTimeout(2500); verifie(!lues.length, `lu sans être regardé : ${lues}`);
  await page.click(`.lignes [data-ouvre="faille"][data-id="${id}"]`); await page.waitForFunction(() => /EX-2023/.test(document.querySelector("#fiche .corps").textContent)); verifie(lues.join() === "GET /api/vulns", lues.join());
  await page.click("#fiche [data-reverifie]"); await page.waitForSelector("#fiche .relit"); await photo(page, "securite-relecture"); verifie(!/À confirmer/.test(await texte(page, "#fiche")), "verdict avant la fin");
  await ficheOuverte(page, "À confirmer"); verifie(/pas pu être relu/.test(await texte(page, "#fiche")), "raison absente"); await photo(page, "securite-verdict"); verifie(lues[1] === `POST /api/vulns/refresh {"focus":"${id}"} 1`, lues[1]);
});
controle("sécurité : ports lus à l'ouverture, recherche, port libre demandé au serveur", async (ouvrir) => {
  const lues = [], page = await ouvrir("/neuf/#securite/ports", { avant: fauxSecurite(lues, () => ({})) }); await page.waitForSelector(".tuile"); verifie(lues[0] === "GET /api/ports", lues.join());
  await page.fill('[data-cherche="pt.q"]', "5432"); await page.waitForTimeout(300); verifie((await page.$$(".tuile")).length === 1, "recherche"); await page.click(".tuile"); await ficheOuverte(page, "Base de données"); await page.keyboard.press("Escape"); await page.fill('[data-cherche="pt.q"]', "");
  await page.fill('.libre [name="de"]', "99"); await page.keyboard.press("Enter"); await page.waitForSelector(".libre .sortie .wn"); await page.fill('.libre [name="de"]', "3000"); await page.keyboard.press("Enter"); await page.waitForSelector('.libre .sortie [data-copier="3001"]');
  verifie(lues.includes("GET /api/ports/free?host=nas&from=3000&to=3999&n=10"), lues.join()); await page.waitForTimeout(3500); verifie(await page.isVisible('.libre .sortie [data-copier="3001"]'), "la réponse disparaît à la mise à jour"); await photo(page, "securite-port-libre");
});

/* ---------- assistant, rapports, pilote ---------- */
for (const [nomTaille, taille] of [["pc", PC], ["tel", TEL]]) controle(`assistant et pilote, ${nomTaille} : chaque fiche s'ouvre en exemple, rien ne dépasse, rien n'est envoyé`, async (ouvrir) => {
  let envois = 0; const page = await ouvrir("/neuf/?demo=calme", { taille, avant: (p) => p.on("request", (q) => { if (q.method() === "POST") envois++; }) }); await pret(page);
  for (const f of ["rapport", "pilote"]) {
    await page.click(`#vue [data-ouvre="${f}"]`); await page.waitForTimeout(700); const d = await deborde(page); verifie(await page.isVisible("#fiche") && !d, `fiche ${f} : ${d || "fermée"}`); await photo(page, `${f}-${nomTaille}`); await page.keyboard.press("Escape"); await page.waitForTimeout(400);
  }
  await page.click(".demander"); await page.waitForTimeout(600); await page.click("#fiche [data-demande]"); await page.waitForSelector("#fiche [data-copie-reponse]", { timeout: 15000 });
  const d = await deborde(page); verifie(!d, `réponse : ${d}`); await photo(page, `assistant-${nomTaille}`); verifie(envois === 0, `${envois} envoi(s)`);
});
controle("assistant : la question part une fois, la réponse s'affiche au fil de l'eau, une source mène à la nouvelle page", async (ouvrir) => {
  const lues = [], page = await ouvrir("/neuf/#machines", { avant: async (p) => {
    await fauxSecurite(lues, () => ({}))(p);
    await p.route("**/api/chat/ask", (r) => { const q = r.request(); lues.push([q.postDataJSON(), q.headers()["x-infradash"]]); return r.fulfill({ contentType: "application/x-ndjson", body: [{ type: "start", engine: "local", model: "exemple", notices: [], sources: [{ id: "D1", title: "Failles", text: "Une faille urgente.", view: "vulns" }], logs: [] }, { type: "delta", text: "Une faille <b>urgente</b> [D1]" }, { type: "done", answer: "Une faille <b>urgente</b> [D1]", cited: ["D1"], uncited: false, engine: "local", model: "exemple", can_cloud: false }].map((l) => `${JSON.stringify(l)}\n`).join("") }); });
  } });
  await page.keyboard.press("/"); await page.waitForTimeout(500); await page.keyboard.type("Que faire ?"); await page.waitForTimeout(3500); verifie(await page.inputValue("[data-question-ia] textarea") === "Que faire ?", "la mise à jour de l'écran efface la question");
  await page.keyboard.press("Enter"); await ficheOuverte(page, "urgente"); const q = lues.filter(Array.isArray);
  verifie(q.length === 1 && q[0][0].question === "Que faire ?" && q[0][0].view === "machines" && q[0][1] === "1", JSON.stringify(q)); verifie(!(await page.$("#fiche .corps b:text-is('urgente')")), "du HTML du modèle est passé tel quel"); await photo(page, "assistant-reponse");
  await page.click('#fiche summary:has-text("source")').catch(() => {}); await page.click('#fiche a[href="#securite/failles"]'); await page.waitForTimeout(600); verifie(await page.getAttribute("body", "data-page") === "securite" && !(await page.isVisible("#fiche")), "la source ne mène pas à la page Sécurité");
});
controle("pilote : signature refusée puis acceptée, et arrêt sans phrase secrète", async (ouvrir) => {
  const ordres = [], lu = EXEMPLE("calme").detail.pilote, page = await ouvrir("/neuf/", { avant: async (p) => {
    await fauxSecurite([], () => ({}))(p);
    await p.route(/\/api\/pilot(\/|$)/, (r) => {
      const q = r.request(), chemin = new URL(q.url()).pathname; if (q.method() === "GET") return r.fulfill({ json: lu });
      const c = q.postDataJSON(); ordres.push([chemin, c, q.headers()["x-infradash"]]);
      if (chemin === "/api/pilot/stop") { lu.stopped = true; return r.fulfill({ json: { ok: true } }); }
      if (c.pin !== "bonne") return r.fulfill({ json: { ok: false, pin: true, error: "Phrase secrète incorrecte." } });
      Object.assign(lu.classes.find((x) => x.id === c.classe), { mode: c.mode, effective: c.mode, mandate_expires: lu.classes[0].mandate_expires }); return r.fulfill({ json: { ok: true } });
    });
  } });
  await page.click('#vue [data-ouvre="pilote"]'); await page.click('[data-regle="pi.maj_images"][data-val="préavis"]'); const champ = '[data-signe="maj_images"] input[name="phrase"]';
  await page.fill(champ, "fausse"); await page.waitForTimeout(3500); verifie(await page.inputValue(champ) === "fausse", "la mise à jour de l'écran efface la saisie"); await page.keyboard.press("Enter"); await ficheOuverte(page, "incorrecte");
  verifie(await page.inputValue(champ) === "", "phrase gardée après un refus"); await page.fill(champ, "bonne"); await page.keyboard.press("Enter"); await page.waitForSelector('[data-regle="pi.maj_images"][data-val="préavis"].en-place'); await photo(page, "pilote-signe");
  await page.click('[data-pilote="arreter"]'); await ficheOuverte(page, "Il ne lance plus rien"); await photo(page, "pilote-arrete");
  verifie(ordres.map((o) => o[0]).join() === "/api/pilot/mandate,/api/pilot/mandate,/api/pilot/stop" && ordres.every((o) => o[2] === "1" && !("via" in o[1])) && ordres[1][1].mode === "préavis", JSON.stringify(ordres));
});

/* ---------- la page d'accueil ---------- */
controle("accueil : « / » et les anciennes adresses mènent à la bonne page, aucun lien vers l'ancienne interface, qui marche encore sur /ancien/", async (ouvrir) => {
  const page = await ouvrir("/?demo=calme");
  for (const [de, vers] of [["/?demo=calme", "/neuf/?demo=calme"], ["/?demo=calme#insights", "/neuf/?demo=calme#aujourdhui"], ["/?demo=calme#vulns", "/neuf/?demo=calme#securite/failles"], ["/?demo=calme#flows/nas", "/neuf/?demo=calme#reseau/flux"], ["/neuf/?demo=calme#lan", "/neuf/?demo=calme#reseau/appareils"]]) {
    await page.goto("about:blank"); await page.goto(BASE + de); await page.waitForSelector("#vue h1"); verifie(page.url() === BASE + vers, `${de} arrive sur ${page.url().replace(BASE, "")}`);
    verifie(await page.getAttribute("body", "data-page") === (vers.split("#")[1] || "aujourdhui").split("/")[0], `${de} : mauvaise page affichée`);
  }
  for (const p of ["aujourdhui", "machines", "reseau/appareils", "securite/failles", "historique"]) {
    await page.evaluate((h) => { location.hash = h; }, p); await page.waitForTimeout(400);
    const dehors = await page.$$eval("a[href]", (l) => l.map((a) => a.getAttribute("href")).filter((h) => !/^#(aujourdhui|machines|reseau|securite|historique)/.test(h) && !/^https:/.test(h))); verifie(!dehors.length, `page ${p} : ${dehors}`);
  }
  await page.goto("about:blank"); await page.goto(`${BASE}/ancien?demo=calme#flows`); await page.waitForFunction(() => typeof S !== "undefined" && S.ready, null, { timeout: 15000 }); verifie(page.url() === `${BASE}/ancien/?demo=calme#flows`, page.url());
});

/* ---------- la baie en 3D ---------- */
const scene = (page, f, arg) => page.evaluate(([code, a]) => new Function("B", "a", `return (${code})(B, a)`)(window.baieInfraDash.scene, a), [f.toString(), arg]);
const PETIT = { width: 1000, height: 640 };   // moins de points à calculer
for (const jeu of ["calme", "rouge", "panne"]) {
  controle3d(`3D, jeu « ${jeu} » : un câble par port branché`, async (ouvrir) => {
    const page = await ouvrir(`/neuf/?niveau=1&demo=${jeu}`, { calme: true, taille: PETIT }); await pret(page); await page.waitForTimeout(600);
    const attendus = EXEMPLE(jeu).slow.switch.ports.filter((p) => p.link === "up" || p.up === true).length, poses = await scene(page, (B) => B.cables);
    verifie(attendus > 0 && poses === attendus, `${poses} câbles pour ${attendus} ports branchés`); await photo(page, `3d-${jeu}`);
  });
}

controle3d("3D : survol et clic sur le NAS, un glissé n'ouvre rien", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&demo=calme", { calme: true, taille: PETIT }); await pret(page); await page.waitForTimeout(600);
  const [x, y] = await scene(page, (B) => B.centre("nas"));
  await page.mouse.move(x, y); await page.waitForTimeout(400);
  verifie(await page.$eval(".nom", (e) => e.classList.contains("on") && e.innerText.startsWith("NAS")), "le nom du NAS ne s'affiche pas au survol");
  await photo(page, "3d-survol");
  await page.mouse.down(); await page.mouse.move(x + 60, y, { steps: 3 }); await page.mouse.up(); await page.waitForTimeout(300);
  verifie(!(await page.isVisible("#fiche")), "un glissé ouvre une fiche");
  await page.dblclick(".scene canvas", { position: { x: 140, y: 300 } }); await page.waitForTimeout(500);
  await page.mouse.click(x, y); await ficheOuverte(page, "NAS"); await page.waitForTimeout(900);
  await photo(page, "3d-fiche-nas");
});

controle3d("3D : à surveiller, la sphère se marbre d'ambre", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&demo=calme", { calme: true, taille: PETIT, avant: calmeAvec((e) => e.derived.alerts.active.push(FAILLE)) }); await pret(page); await page.waitForTimeout(600);
  await photo(page, "3d-attention");
});

/* clarté (0 à 255) du point le plus clair d'un morceau de la page : dit si un écran de la baie est allumé */
const clarte = async (page, clip) => page.evaluate(async (png) => {
  const image = await createImageBitmap(await (await fetch(`data:image/png;base64,${png}`)).blob()), c = new OffscreenCanvas(image.width, image.height).getContext("2d");
  c.drawImage(image, 0, 0); const d = c.getImageData(0, 0, image.width, image.height).data; let max = 0; for (let i = 0; i < d.length; i += 4) max = Math.max(max, (d[i] + d[i + 1] + d[i + 2]) / 3); return Math.round(max);
}, (await page.screenshot({ clip, timeout: 60000 })).toString("base64"));
const ECRAN_NAS = { x: 325, y: 346, width: 60, height: 16 };   // chiffre du processeur, page d'accueil en taille PETIT
controle3d("3D : serveur coupé, la baie s'éteint et ne montre plus de chiffre", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&mesure=1", { calme: true, taille: PETIT, attendues: REFUS, avant: async (p) => {
    await p.route("**/api/state", (r) => r.fulfill({ json: EXEMPLE("calme") })); await p.route("**/api/stream", (r) => r.abort());
  } });
  await pret(page); await page.waitForTimeout(600); const avant = await clarte(page, ECRAN_NAS); verifie(avant > 150, `l'écran du NAS n'est pas allumé au départ (${avant})`);
  await page.waitForFunction(() => document.body.dataset.fraicheur === "coupe", null, { timeout: 40000 }); await page.waitForTimeout(800);
  verifie((await texte(page, ".note3")).startsWith("–"), "la note reste affichée sur la sphère"); await photo(page, "3d-deconnecte");
  const apres = await clarte(page, ECRAN_NAS); verifie(apres < 100, `l'écran du NAS affiche encore un chiffre (clarté ${apres})`);
});

controle3d("3D : switch muet, les câbles restent", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&demo=calme", { calme: true, taille: PETIT, avant: calmeAvec((e) => Object.assign(e.slow.switch, { status: "error", t: e.t - 60 })) }); await pret(page); await page.waitForTimeout(600);
  verifie(await scene(page, (B) => B.cables) > 0, "les câbles ont disparu"); await page.click('#mini [data-ouvre="switch"]'); await ficheOuverte(page, "ne répond plus");
});

controle3d("3D : switch non configuré, aucun câble, rien ne casse", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&demo=calme", { calme: true, taille: PETIT, avant: calmeAvec((e) => { e.slow.switch = { status: "off", ports: [] }; }) }); await pret(page); await page.waitForTimeout(600);
  verifie(await scene(page, (B) => B.cables) === 0, "il reste des câbles");
  await page.click('#mini [data-ouvre="switch"]'); await ficheOuverte(page, "Pas de mesure");
});

controle3d("3D : carte graphique perdue en route, image fixe et fiches intactes", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&mesure=1&demo=calme", { calme: true, taille: PETIT }); await pret(page);
  await page.evaluate(() => document.querySelector(".scene canvas").getContext("webgl2").getExtension("WEBGL_lose_context").loseContext());
  await page.waitForFunction(() => document.body.classList.contains("sans3d"), null, { timeout: 10000 });
  await page.click('#mini [data-id="nas"]'); await ficheOuverte(page, "NAS");
});

/* plateau des flux : les étiquettes sont du HTML posé sur l'image, on juge leur place et leur état */
const etiquette = (page, cle) => page.$eval(`.etiquettes [data-cle="${cle}"]`, (e) => { const r = (e.querySelector(".prise") || e.querySelector("i")).getBoundingClientRect(); return { x: r.x + r.width / 2, y: r.y + r.height / 2, l: r.width, in: e.classList.contains("in"), nomme: e.classList.contains("nomme"), texte: e.innerText }; });
controle3d("3D, plateau : chaque machine et chaque pièce à l'écran, survol, pièce, fiche, retour à la baie", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&demo=calme#reseau/flux", { calme: true, taille: PETIT }); await pret(page); await page.waitForSelector('.etiquettes [data-cle="nas"]', { state: "attached" }); await page.waitForTimeout(1200);
  const dehors = await page.$$eval(".etiquettes :is(.et-machine, .et-piece)", (l) => l.filter((e) => { const r = e.querySelector(".prise").getBoundingClientRect(); return r.left < 90 || r.right > innerWidth + 2 || r.top < 0 || r.bottom > innerHeight; }).map((e) => e.dataset.cle)); verifie(!dehors.length, `hors de l'écran : ${dehors}`);
  await photo(page, "plateau"); const nas = await etiquette(page, "nas"); await page.mouse.move(nas.x, nas.y); await page.waitForTimeout(900);
  verifie((await etiquette(page, "nas")).in && !(await etiquette(page, "tempo")).in && /Mb\/s/.test((await etiquette(page, "ex-tele")).texte), "le survol du NAS n'allume pas ses échanges, et eux seuls"); await photo(page, "plateau-survol");
  const avant = (await etiquette(page, "piece:Salon")).l; const libre = await page.evaluate(() => { const z = document.querySelector('.etiquettes [data-piece="Salon"] .prise'), r = z.getBoundingClientRect(); for (let y = r.top; y < r.bottom; y += 3) for (let x = r.left; x < r.right; x += 3) if (document.elementFromPoint(x, y) === z) return [x, y]; return null; }); verifie(libre, "aucun point de la pièce n'est cliquable"); await page.mouse.click(...libre); await page.waitForTimeout(1200); verifie((await texte(page, "#vue h1")) === "Salon" && (await etiquette(page, "piece:Salon")).l > avant * 1.4, "le clic sur une pièce ne zoome pas"); await photo(page, "plateau-piece");
  await page.click('.etiquettes [data-cle="ex-tele"] > i'); await ficheOuverte(page, "Télé"); await page.waitForTimeout(900); const tele = await etiquette(page, "ex-tele"), fiche = await page.locator("#fiche").boundingBox(); verifie(tele.x < fiche.x, "l'appareil ouvert est caché derrière sa fiche"); await photo(page, "plateau-fiche");
  await page.keyboard.press("Escape"); await page.waitForTimeout(300); await page.keyboard.press("Escape"); await page.waitForTimeout(900); verifie((await texte(page, "#vue h1")) === "Qui parle à qui", "Échap ne ramène pas à toute la maison");
  await page.click('nav a[href="#machines"]'); await page.waitForTimeout(1200); verifie(!(await page.isVisible(".etiquettes")) && await scene(page, (B) => !B.decor), "les étiquettes du plateau restent sur la baie"); const [x, y] = await scene(page, (B) => B.centre("nas")); await page.mouse.move(x, y); await page.waitForTimeout(400); verifie(await page.$eval(".nom", (e) => e.classList.contains("on") && e.innerText.length > 2), "la baie ne répond plus au survol");
});
controle3d("3D, plateau : serveur coupé, plus aucun échange dessiné", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1#reseau/flux", { calme: true, taille: PETIT, attendues: REFUS, avant: async (p) => { await p.route("**/api/state", (r) => r.fulfill({ json: EXEMPLE("calme") })); await p.route("**/api/stream", (r) => r.abort()); } }); await pret(page); await page.waitForSelector('.etiquettes [data-cle="nas"]', { state: "attached" });
  await page.waitForFunction(() => document.body.dataset.fraicheur === "coupe", null, { timeout: 40000 }); await page.waitForTimeout(900); verifie(!/\d/.test((await etiquette(page, "nas")).texte) && !(await page.$(".etiquettes .vif")), "des débits restent affichés"); await photo(page, "plateau-deconnecte");
});
controle3d("3D, plateau : carte graphique perdue, la liste reste", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&demo=calme#reseau/flux", { calme: true, taille: PETIT }); await pret(page); await page.waitForSelector('.etiquettes [data-cle="nas"]', { state: "attached" });
  await page.evaluate(() => document.querySelector(".scene canvas").getContext("webgl2").getExtension("WEBGL_lose_context").loseContext()); await page.waitForFunction(() => document.body.classList.contains("sans3d"), null, { timeout: 10000 });
  verifie(!(await page.isVisible(".etiquettes")) && await page.isVisible(".meneurs [data-echange]"), "étiquettes sans image, ou liste absente"); await page.click(".meneurs [data-echange]"); await page.waitForTimeout(500); verifie(await page.isVisible("#fiche"), "la fiche ne s'ouvre pas");
});

controle3d("3D, globe : un pays par étiquette, clic sur un pays, fiche d'un service, retour à la baie", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&demo=calme#securite/internet", { calme: true, taille: PETIT }); await pret(page); await page.waitForSelector(".et-pays.ici", { state: "attached" }); await page.waitForTimeout(1500); await photo(page, "globe");
  verifie((await page.$$(".et-pays:not(.ici)")).length > 5, "étiquettes de pays absentes");
  const melange = await page.$$eval(".et-pays:not(.cache):not(.muet) b", (l) => { const r = l.map((e) => e.getBoundingClientRect()); return r.some((a, i) => r.some((c, j) => j > i && a.left < c.right && c.left < a.right && a.top < c.bottom && c.top < a.bottom)); }); verifie(!melange, "deux noms de pays se chevauchent");
  const pays = await page.$eval(".et-pays:not(.ici):not(.cache):not(.muet)", (e) => e.dataset.pays); await page.click(`.et-pays[data-pays="${pays}"] > i`); await page.waitForTimeout(1200);
  const codes = await page.$$eval("#vue [data-ouvre=sortie] .code-pays", (l) => l.map((e) => e.textContent)); verifie(codes.length && codes.every((c) => c === pays), `la liste ne suit pas le pays choisi : ${codes}`); await photo(page, "globe-pays");
  await page.click("#vue [data-ouvre=sortie]"); await page.waitForTimeout(1200); verifie(await page.isVisible("#fiche"), "fiche fermée"); await photo(page, "globe-fiche");
  await page.keyboard.press("Escape"); await page.waitForTimeout(300); await page.keyboard.press("Escape"); await page.waitForTimeout(600); verifie((await page.$$("#vue [data-ouvre=sortie]")).length > 3, "Échap ne ramène pas à tous les pays");
  await page.click('.onglets a[href="#securite/failles"]'); await page.waitForTimeout(900); verifie(!(await page.isVisible(".etiquettes")) && await scene(page, (B) => !B.decor), "le globe reste affiché");
  await page.click('nav a[href="#reseau"]'); await page.waitForSelector('.etiquettes [data-cle="nas"]', { state: "attached", timeout: 15000 }); verifie(!(await page.$(".et-pays")), "étiquettes du globe sur le plateau");
});

controle3d("3D : animations réduites, la scène reste immobile", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&demo=calme", { calme: true, taille: PETIT }); await pret(page); await page.waitForTimeout(1500);
  const prise = () => page.screenshot({ clip: { x: 110, y: 0, width: 400, height: 600 }, timeout: 60000 }), a = await prise(); await page.waitForTimeout(1200);
  verifie(a.equals(await prise()), "l'image change toute seule");
});

controle3d("3D : scène animée, compteur de fluidité affiché", async (ouvrir) => {
  const page = await ouvrir("/neuf/?niveau=1&mesure=1&demo=calme", { taille: PETIT }); await pret(page); await page.waitForTimeout(3000);
  const t = await texte(page, ".fluidite"); verifie(/^\d+ images\/s · finesse 1 sur 3 · \d+ × \d+/.test(t), `compteur : « ${t} »`);
  await page.click('nav a[href="#machines"]'); await page.waitForTimeout(2500); await photo(page, "3d-animee");
});

/* ---------- exécution : deux contrôles de page et un contrôle 3D à la fois, chacun dans son onglet ---------- */
async function lancer({ nom, fn, avec3d }) {
  const erreurs = [], ouvertes = [];
  const ouvrir = async (adresse, { taille = PC, calme = false, attendues = null, avant = null, densite = 1 } = {}) => {
    const tel = taille === TEL, ctx = await nav[avec3d ? "avec" : "sans"].newContext({ viewport: taille, deviceScaleFactor: densite, hasTouch: tel, isMobile: tel, reducedMotion: calme ? "reduce" : "no-preference" });
    ouvertes.push(ctx); const page = await ctx.newPage();
    page.on("pageerror", (e) => erreurs.push("page : " + e.message));
    page.on("console", (m) => { if ((m.type() === "error" || (m.type() === "warning" && avec3d)) && !BRUIT.test(m.text()) && !/context lost|CONTEXT_LOST/i.test(m.text()) && !(attendues && attendues.test(m.text())) && !(!avec3d && /WebGL/.test(m.text()))) erreurs.push("console : " + m.text().slice(0, 300)); });
    if (avant) await avant(page);
    await page.goto(BASE + adresse, { waitUntil: "load" }); await page.waitForSelector("#mini button", { state: "attached", timeout: 15000 });
    return page;
  };
  try {
    await fn(ouvrir); verifie(!erreurs.length, "erreur pendant le contrôle : " + erreurs.join(" | ")); console.log(`ok ${nom}`); return true;
  } catch (e) { console.log(`ÉCHEC ${nom} : ${e.message.split("\n")[0]}`); return false; }
  finally { await Promise.all(ouvertes.map((c) => c.close())); }
}

/* l'image fixe ne doit montrer aucun chiffre : ils seraient pris pour de vraies mesures */
async function refaireAffiche() {
  const ctx = await nav.avec.newContext({ viewport: { width: 1920, height: 1080 }, reducedMotion: "reduce" }), page = await ctx.newPage(); await page.goto(BASE + "/neuf/?niveau=3&demo=calme"); await pret(page);
  await page.addStyleTag({ content: ".menu,main,.voile,.sur-scene,.tiroir{visibility:hidden!important}" }); await page.waitForTimeout(1000);
  await page.evaluate(async () => {
    const { modele } = await import("/neuf/js/donnees.js"), m = modele(await (await fetch("/demo/neuf-calme.json")).json(), 0), B = window.baieInfraDash.scene;
    m.machines.nas.cpu = null; m.facade = { switch: "", onduleur: "" }; m.disques.forEach((d) => { d.pct = d.temp = null; }); m.ports.forEach((p) => { p.mbps = null; }); Object.assign(m.onduleur, { minutes: null, batterie: null }); Object.assign(m.tempo, { jour: "inconnu", demain: "inconnu" });
    m.note.categories.forEach((c) => { c.note = null; }); m.machines.homelab.disque = m.machines.clawhost.disque = null;
    B.majour(m); B.sauter(); B.image(0.2, true); B.image(0, true);
  });
  const f = path.join(REPO, "static", "neuf", "img", "baie.jpg"); fs.mkdirSync(path.dirname(f), { recursive: true }); await page.screenshot({ path: f, type: "jpeg", quality: 82, timeout: 60000 });
  console.log(`Écrit : static/neuf/img/baie.jpg (${fs.statSync(f).size} octets)`);
}

(async () => {
  nav.sans = await chromium.launch({ args: ["--disable-gpu", "--disable-software-rasterizer", "--disable-webgl", "--disable-webgl2"] });
  nav.avec = await chromium.launch({ args: ["--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--ignore-gpu-blocklist"] });
  let echecs = 0, passes = 0;
  if (AFFICHE) await refaireAffiche();
  else {
    const choisis = CONTROLES.filter((c) => c.nom.includes(process.env.SEUL || "")), page = choisis.filter((c) => !c.avec3d), baie = choisis.filter((c) => c.avec3d);
    const suivre = async (file) => { while (file.length) (await lancer(file.shift())) ? passes++ : echecs++; };
    await Promise.all([suivre(page), suivre(page), suivre(baie)]);
    console.log(echecs ? `${echecs} ÉCHEC(S), ${passes} contrôles passés.` : `${passes} contrôles passés.`);
  }
  await nav.sans.close(); await nav.avec.close();
  process.exit(echecs ? 1 : 0);
})();
