/* InfraDash — contrôle visuel de la nouvelle interface (/neuf/), pour une session cloud.

   Ouvre l'interface d'un serveur de test déjà lancé (http://127.0.0.1:7070, INFRADASH_STAGING=1) dans Chromium
   (Playwright préinstallé), la manipule sur les jeux d'exemple et prend des captures pour les regarder à l'œil.
   Usage : node tools/visu-neuf.js [dossier des captures]   (par défaut : $TMPDIR/visu-neuf, jamais dans le dépôt)
   Sortie : une ligne « ok » ou « ÉCHEC » par contrôle, arrêt au premier échec, puis « N contrôles passés. ».
   Toute erreur de page ou de console pendant un contrôle le fait échouer. Aucune valeur affichée n'est jugée. */
"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");
const { chromium } = require("playwright");

const BASE = "http://127.0.0.1:7070";
const REPO = path.resolve(__dirname, "..");
const OUT = path.resolve(process.argv[2] || path.join(process.env.TMPDIR || os.tmpdir(), "visu-neuf"));
if (OUT === REPO || OUT.startsWith(REPO + path.sep)) {
  console.log(`ÉCHEC dossier des captures : ${OUT} est dans le dépôt`);
  process.exit(1);
}
fs.mkdirSync(OUT, { recursive: true });
const EXEMPLE = (nom) => fs.readFileSync(path.join(REPO, "static", "demo", `neuf-${nom}.json`), "utf8");

let navigateur = null, passes = 0;
const erreurs = [];
const verifie = (cond, msg) => { if (!cond) throw new Error(msg); };

const PC = { width: 1440, height: 900 }, TEL = { width: 390, height: 844 };
/* une page neuve, qui note toute erreur ; attendues : expression des erreurs voulues par le contrôle (coupure simulée) */
async function ouvrirPage({ taille = PC, calme = false, attendues = null, nav = navigateur } = {}) {
  const ctx = await nav.newContext({ viewport: taille, deviceScaleFactor: 1, hasTouch: taille === TEL, isMobile: taille === TEL, reducedMotion: calme ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => erreurs.push("page : " + e.message));
  page.on("console", (m) => { if (m.type() === "error" && !(attendues && attendues.test(m.text()))) erreurs.push("console : " + m.text()); });
  return page;
}
async function aller(page, adresse) {
  await page.goto(BASE + adresse, { waitUntil: "load" });
  await page.waitForSelector("#mini button", { state: "attached", timeout: 15000 });
}
const photo = (page, nom) => page.screenshot({ path: path.join(OUT, nom + ".png") });
const texte = (page, sel) => page.$eval(sel, (e) => e.innerText);
/* rien ne dépasse en largeur : ni la page, ni un texte coupé hors de l'écran */
const deborde = (page) => page.evaluate(() => {
  if (document.documentElement.scrollWidth > innerWidth) return `page large de ${document.documentElement.scrollWidth}`;
  for (const e of document.querySelectorAll("main *, .fiche *, .menu nav *")) {
    if (e.closest("svg") || !e.getClientRects().length || getComputedStyle(e).visibility === "hidden") continue;
    const r = e.getBoundingClientRect(); if (r.right > innerWidth + 1 || r.left < -1) return `${e.tagName}.${e.className} de ${Math.round(r.left)} à ${Math.round(r.right)}`;
  }
  return "";
});

async function controle(nom, fn) {
  erreurs.length = 0;
  try {
    await fn();
    verifie(!erreurs.length, "erreur pendant le contrôle : " + erreurs.join(" | "));
  } catch (e) {
    console.log(`ÉCHEC ${nom} : ${e.message.split("\n")[0]}`);
    await navigateur.close();
    process.exit(1);
  }
  passes++;
  console.log(`ok ${nom}`);
}

(async () => {
  navigateur = await chromium.launch();

  for (const [nomTaille, taille] of [["pc", PC], ["tel", TEL]]) {
    const page = await ouvrirPage({ taille });
    await controle(`${nomTaille} : les 4 pages s'ouvrent, rien ne dépasse`, async () => {
      await aller(page, "/neuf/?demo=calme");
      for (const [id, titre] of [["aujourdhui", ""], ["machines", "Machines"], ["reseau", "Réseau"], ["historique", "Historique"]]) {
        await page.click(`nav a[href="#${id}"]`);
        await page.waitForTimeout(1000);
        verifie(await page.getAttribute("body", "data-page") === id, `page ${id} non affichée`);
        verifie((await texte(page, "#vue h1")).includes(titre), `titre de la page ${id}`);
        const d = await deborde(page); verifie(!d, `page ${id} : ${d}`);
        await photo(page, `${nomTaille}-${id}`);
      }
    });

    await controle(`${nomTaille} : fiche du NAS ouverte, fermée par Échap, focus rendu`, async () => {
      await page.click('nav a[href="#aujourdhui"]');
      await page.click('#vue [data-ouvre="machine"][data-id="nas"]');
      await page.waitForTimeout(1000);
      verifie(await page.isVisible("#fiche"), "la fiche ne s'ouvre pas");
      verifie((await texte(page, "#fiche h2")) === "NAS", "ce n'est pas la fiche du NAS");
      const d = await deborde(page); verifie(!d, `fiche : ${d}`);
      await photo(page, `${nomTaille}-fiche-nas`);
      await page.keyboard.press("Escape");
      await page.waitForTimeout(500);
      verifie(!(await page.isVisible("#fiche")), "Échap ne ferme pas la fiche");
      verifie(await page.evaluate(() => document.activeElement.dataset.id) === "nas", "le focus n'est pas rendu à la ligne du NAS");
    });
    await page.context().close();
  }

  await controle("fiche fermée par le fond et par la croix", async () => {
    const page = await ouvrirPage({ taille: TEL });
    await aller(page, "/neuf/?demo=calme");
    for (const fermer of [() => page.touchscreen.tap(195, 60), () => page.click(".croix")]) {
      await page.click('#vue [data-ouvre="machine"][data-id="clawhost"]'); await page.waitForTimeout(700);
      verifie(await page.isVisible("#fiche"), "la fiche ne s'ouvre pas");
      await fermer(); await page.waitForTimeout(500);
      verifie(!(await page.isVisible("#fiche")), "la fiche reste ouverte");
    }
    await page.context().close();
  });

  await controle("toutes les fiches du menu s'ouvrent, menu replié ou non", async () => {
    const page = await ouvrirPage();
    await aller(page, "/neuf/?demo=calme");
    const n = await page.$$eval("#mini button", (b) => b.length); verifie(n >= 7, `${n} éléments dans « Dans la baie »`);
    for (let i = 0; i < n; i++) {
      await page.click(`#mini button:nth-child(${i + 1})`); await page.waitForTimeout(750);
      verifie((await texte(page, "#fiche .corps")).length > 20, `fiche ${i + 1} vide`);
      const d = await deborde(page); verifie(!d, `fiche ${i + 1} : ${d}`);
      await photo(page, `fiche-${i + 1}`); await page.keyboard.press("Escape");
    }
    await page.click("#plier"); await page.waitForTimeout(800);
    verifie((await page.locator(".menu").boundingBox()).width < 90, "le menu ne se replie pas");
    await photo(page, "pc-menu-replie"); await page.context().close();
  });

  await controle("jour rouge : machines éteintes, aucune couleur de panne", async () => {
    const page = await ouvrirPage();
    await aller(page, "/neuf/?demo=rouge"); await page.waitForTimeout(1000);
    verifie(await page.getAttribute("body", "data-humeur") !== "panne", "l'état est « panne »");
    verifie(!(await page.$(".cr")), "un voyant de panne est affiché");
    verifie((await texte(page, "#vue")).includes("éteint, prévu"), "« éteint, prévu » absent");
    await photo(page, "rouge"); await page.context().close();
  });

  await controle("panne : visible sur l'accueil", async () => {
    const page = await ouvrirPage();
    await aller(page, "/neuf/?demo=panne"); await page.waitForTimeout(1000);
    verifie(await page.getAttribute("body", "data-humeur") === "panne", "l'état n'est pas « panne »");
    verifie(await page.$("#mini .cr"), "aucun voyant de panne dans le menu");
    await photo(page, "panne"); await page.context().close();
  });

  await controle("serveur coupé : « Déconnecté », valeurs estompées, puis reprise seule", async () => {
    const page = await ouvrirPage({ attendues: /^Failed to load resource/ });   // les refus sont provoqués par le contrôle
    await page.clock.install();
    let coupe = true;
    await page.route("**/api/state", (r) => r.fulfill({ contentType: "application/json", body: EXEMPLE("calme") }));
    await page.route("**/api/stream", (r) => (coupe ? r.abort() : r.fulfill({ contentType: "text/event-stream", body: `event: live\ndata: {"t": ${Date.now() / 1000}, "live": {}}\n\n` })));
    await aller(page, "/neuf/");
    await page.clock.runFor(2000);
    verifie((await texte(page, "#lecture")).includes("En direct"), `au départ : « ${await texte(page, "#lecture")} »`);
    await page.clock.runFor(25000);
    verifie((await texte(page, "#lecture")).includes("Déconnecté depuis"), `après 25 s de silence : « ${await texte(page, "#lecture")} »`);
    await photo(page, "deconnecte");
    coupe = false; await page.clock.runFor(4000);
    await page.waitForFunction(() => document.querySelector("#lecture").innerText.includes("En direct"), null, { timeout: 5000 });
    await page.context().close();
  });

  await controle("nouvelle version du serveur : rechargement attendu tant qu'une fiche est ouverte", async () => {
    const page = await ouvrirPage({ attendues: /^Failed to load resource/ });
    const etat = JSON.parse(EXEMPLE("calme")); let chargements = 0;
    page.on("load", () => chargements++);
    await page.route("**/api/state", (r) => r.fulfill({ json: { ...etat, build: "a" } }));
    await page.route("**/api/stream", async (r) => { await new Promise((ok) => setTimeout(ok, 1500)); await r.fulfill({ contentType: "text/event-stream", body: `event: live\ndata: ${JSON.stringify({ t: etat.t, live: {}, build: chargements > 1 ? "a" : "b" })}\n\n` }).catch(() => {}); });
    await aller(page, "/neuf/");
    await page.click('#vue [data-ouvre="machine"][data-id="nas"]');
    await page.waitForTimeout(2500);
    verifie(chargements === 1 && await page.isVisible("#fiche"), "la page s'est rechargée pendant la lecture d'une fiche");
    await page.keyboard.press("Escape");
    await page.waitForFunction(() => performance.now() < 2000, null, { timeout: 5000 });
    await page.waitForTimeout(300); verifie(chargements === 2, `${chargements} chargements au lieu de 2`);
    await page.context().close();
  });

  await controle("serveur de test : aucune machine joignable, rien ne casse", async () => {
    const page = await ouvrirPage();
    await aller(page, "/neuf/"); await page.waitForTimeout(3000);
    const t = await texte(page, "body"); verifie(!/NaN|undefined|null|Infinity/.test(t), "valeur brute affichée");
    await photo(page, "serveur-de-test"); await page.context().close();
  });

  await navigateur.close();
  console.log(`${passes} contrôles passés.`);
})();
