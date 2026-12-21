/* InfraDash — contrôle visuel de la carte « Switch » de « Réseau local », pour une session cloud.

   Ouvre l'interface d'un serveur de test déjà lancé (http://127.0.0.1:7070, INFRADASH_STAGING=1) dans Chromium
   (Playwright préinstallé), vérifie la carte sur les jeux d'exemple et prend des captures pour les regarder à l'œil.
   Usage : node tools/visu-switch.js [dossier des captures]   (par défaut : $TMPDIR/visu-switch, jamais dans le dépôt)
   Sortie : une ligne « ok » ou « ÉCHEC » par contrôle, arrêt au premier échec, puis « N contrôles passés. ».
   Toute erreur de page ou de console pendant un contrôle le fait échouer. Aucune valeur affichée n'est jugée : sans
   jeu d'exemple, les machines du homelab sont injoignables depuis le cloud. */
"use strict";

const fs = require("fs");
const os = require("os");
const path = require("path");
const { chromium } = require("playwright");

const BASE = "http://127.0.0.1:7070";
const REPO = path.resolve(__dirname, "..");
const OUT = path.resolve(process.argv[2] || path.join(process.env.TMPDIR || os.tmpdir(), "visu-switch"));
if (OUT === REPO || OUT.startsWith(REPO + path.sep)) {
  console.log(`ÉCHEC dossier des captures : ${OUT} est dans le dépôt`);
  process.exit(1);
}
fs.mkdirSync(OUT, { recursive: true });

let browser = null, passed = 0;
const errors = [];

function assert(cond, msg) { if (!cond) throw new Error(msg); }

/* une page neuve, qui note toute erreur de page ou de console */
async function openPage(opts = {}) {
  const ctx = await browser.newContext({ viewport: { width: opts.width || 1500, height: opts.height || 900 }, deviceScaleFactor: 1,
    reducedMotion: opts.reduced ? "reduce" : "no-preference" });
  const page = await ctx.newPage();
  page.on("pageerror", (e) => errors.push("page : " + e.message));
  page.on("console", (m) => {
    if (m.type() !== "error") return;
    // Session cloud : l'historique (/api/history) lit VictoriaMetrics du homelab, injoignable ici ; son refus (500) est attendu.
    if (/^Failed to load resource/.test(m.text()) && (m.location().url || "").includes("/api/history")) return;
    errors.push("console : " + m.text());
  });
  return page;
}
async function goto(page, url) {
  await page.goto(BASE + url, { waitUntil: "load" });
  await page.waitForFunction(() => typeof S !== "undefined" && S.ready, null, { timeout: 15000 });
}
const shot = (page, name) => page.screenshot({ path: path.join(OUT, name + ".png") });

async function check(name, fn) {
  errors.length = 0;
  try {
    await fn();
    assert(!errors.length, "erreur pendant le contrôle : " + errors.join(" | "));
  } catch (e) {
    console.log(`ÉCHEC ${name} : ${e.message.split("\n")[0]}`);
    await browser.close();
    process.exit(1);
  }
  passed++;
  console.log(`ok ${name}`);
}


const ports = (page, row) => page.$$eval(`#sw-card .sw-row.${row} .sw-port`, (els) => els.map((e) => Number(e.dataset.port)));
const range = (a, b) => Array.from({ length: (b - a) / 2 + 1 }, (_, i) => a + 2 * i);

(async () => {
  browser = await chromium.launch();

  let page = await openPage();
  await check("jeu « calme » : carte, 16 tuiles, rangées, en-tête", async () => {
    await goto(page, "/?demo=calme#lan");
    await page.waitForSelector("#sw-card .sw-port", { state: "visible", timeout: 10000 });
    assert(await page.isVisible("#sw-card"), "#sw-card n'est pas visible");
    const demo = await page.$eval("#sw-demo", (e) => e.textContent);
    assert(demo.includes("données d'exemple"), `#sw-demo dit « ${demo} »`);
    assert((await page.$$("#sw-card .sw-port")).length === 16, "il n'y a pas 16 tuiles");
    const top = await ports(page, "top"), bot = await ports(page, "bottom");
    assert(top.join() === range(1, 15).join(), `rangée du haut : ${top}`);
    assert(bot.join() === range(2, 16).join(), `rangée du bas : ${bot}`);
    const t16 = await page.$eval('#sw-card .sw-port[data-port="16"]', (e) => e.textContent);
    assert(t16.includes("Homelab"), `tuile 16 : « ${t16} »`);
    const head = await page.$eval("#sw-card", (e) => e.textContent);
    assert(head.includes("traversant le switch"), "« traversant le switch » absent de l'en-tête");
    await page.waitForTimeout(300);
    await shot(page, "calme-1500");
  });

  await check("jeu « sature » : badge d'erreurs, à confirmer, table MAC incomplète", async () => {
    await goto(page, "/?demo=sature#lan");
    await page.waitForSelector("#sw-card .sw-port", { state: "visible", timeout: 10000 });
    assert(await page.$('#sw-card .sw-port[data-port="3"] .tag.warn'), "pas de badge .tag.warn sur la tuile 3");
    const t13 = await page.$eval('#sw-card .sw-port[data-port="13"]', (e) => e.textContent);
    assert(t13.includes("à confirmer"), `tuile 13 : « ${t13} »`);
    const h = await page.$eval("#sw-head", (e) => e.textContent);
    assert(h.includes("à confirmer"), `en-tête : « ${h} »`);
    assert(h.includes("table MAC incomplète"), "« table MAC incomplète » absent");
    await page.waitForTimeout(300);
    await shot(page, "sature-1500");
  });

  await check("clic sur la tuile 8 : détail déplié, puis replié, et il survit au rafraîchissement", async () => {
    await goto(page, "/?demo=calme#lan");
    await page.waitForSelector("#sw-card .sw-port", { state: "visible", timeout: 10000 });
    await page.click('#sw-card .sw-port[data-port="8"]');
    await page.waitForSelector("#sw-detail", { state: "visible", timeout: 3000 });
    const t = await page.$eval("#sw-detail", (e) => e.textContent);
    assert(t.includes("Port 8"), `détail : « ${t} »`);
    await page.evaluate(() => RENDER.lan(false));
    assert(await page.isVisible("#sw-detail"), "le détail s'est replié au rafraîchissement");
    await shot(page, "calme-detail");
    await page.click('#sw-card .sw-port[data-port="8"]');
    assert(!(await page.isVisible("#sw-detail")), "le détail reste visible au second clic");
  });

  await check("sans jeu d'exemple (cloud) : carte cachée", async () => {
    await goto(page, "/#lan");
    await page.waitForTimeout(800);
    assert(!(await page.isVisible("#sw-card")), "#sw-card est visible sans données");
  });
  await check("Diagnostics : ligne « switch » avec son libellé et « non configuré » (pas de switch.json dans le cloud)", async () => {
    await goto(page, "/#insights");
    await page.waitForSelector("#v-insights #in-coll tr", { state: "attached", timeout: 10000 });
    await page.waitForFunction(() => /switch/.test(document.querySelector("#in-coll").textContent), null, { timeout: 30000 });
    const row = await page.$$eval("#in-coll tr", (trs) => { const r = trs.find((t) => t.querySelector(".mono") && t.querySelector(".mono").textContent === "switch"); return r ? r.textContent : ""; });
    assert(row.includes("Switch : ports, débits et table MAC (15 s)"), `ligne switch : « ${row} »`);
    assert(row.includes("non configuré"), `« non configuré » absent : « ${row} »`);
    await shot(page, "diagnostics");
  });
  await page.context().close();

  page = await openPage({ width: 420, height: 900 });
  await check("largeur 420 px : pas de défilement horizontal de la page", async () => {
    await goto(page, "/?demo=calme#lan");
    await page.waitForSelector("#sw-card .sw-port", { state: "visible", timeout: 10000 });
    await page.waitForTimeout(300);
    const w = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
    assert(w[0] <= w[1], `scrollWidth ${w[0]} > innerWidth ${w[1]}`);
    await shot(page, "calme-420");
  });

  await browser.close();
  console.log(`${passed} contrôles passés.`);
})().catch(async (e) => {
  console.log(`ÉCHEC contrôle visuel : ${e.message.split("\n")[0]}`);
  if (browser) await browser.close();
  process.exit(1);
});
