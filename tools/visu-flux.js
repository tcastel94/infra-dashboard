/* InfraDash — contrôle visuel de la vue « Flux live » (circuit en relief), pour une session cloud.

   Ouvre l'interface d'un serveur de test déjà lancé (http://127.0.0.1:7070, INFRADASH_STAGING=1) dans Chromium
   (Playwright préinstallé), vérifie la vue sur les jeux d'exemple et prend des captures pour les regarder à l'œil.
   Usage : node tools/visu-flux.js [dossier des captures]   (par défaut : $TMPDIR/visu-flux, jamais dans le dépôt)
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
const OUT = path.resolve(process.argv[2] || path.join(process.env.TMPDIR || os.tmpdir(), "visu-flux"));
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
/* la vue Flux live est affichée et son moteur existe */
async function flowsReady(page) {
  await page.waitForFunction(() => document.querySelector("#v-flows.active") && typeof FLOW_CIRCUIT !== "undefined" && FLOW_CIRCUIT,
    null, { timeout: 10000 });
}
const stats = (page) => page.evaluate(() => FLOW_CIRCUIT.stats());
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

(async () => {
  browser = await chromium.launch();

  let page = await openPage();
  await check("jeu « calme » : scène, pastille, 12 pistes, paquets, animation", async () => {
    await goto(page, "/?demo=calme#flows");
    await page.waitForSelector("#fl-stage canvas", { timeout: 10000 });
    const w = await page.$eval("#fl-stage canvas", (c) => c.getBoundingClientRect().width);
    assert(w > 0, "le canevas de #fl-stage n'a pas de largeur");
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    const txt = await page.$eval("#fl-demo", (e) => e.textContent);
    assert(txt.includes("données d'exemple"), `#fl-demo dit « ${txt} »`);
    await flowsReady(page);
    assert((await stats(page)).tracks === 12, "stats().tracks n'est pas 12");
    const f0 = (await stats(page)).frames;
    await page.waitForTimeout(2000);
    const s = await stats(page);
    assert(s.particles > 0 && s.particles <= 900, `particles = ${s.particles}`);
    assert(s.frames > f0, "frames n'augmente pas");
    await shot(page, "calme-1500");
  });

  await check("jeu « sature » : port du NAS et fibre saturés", async () => {
    await goto(page, "/?demo=sature#flows");
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await flowsReady(page);
    await page.waitForFunction(() => FLOW_CIRCUIT.stats().ports.nas === "sat", null, { timeout: 10000 });
    const s = await stats(page);
    assert(s.ports.nas === "sat", `ports.nas = ${s.ports.nas}`);
    assert(s.ports.fibre === "sat", `ports.fibre = ${s.ports.fibre}`);
    await page.waitForTimeout(2000);
    await shot(page, "sature-1500");
  });

  await check("vue cachée : le dessin s'arrête", async () => {
    await page.evaluate(() => { location.hash = "#machines"; });
    await page.waitForTimeout(500);
    const f1 = (await stats(page)).frames;
    await page.waitForTimeout(500);
    const f2 = (await stats(page)).frames;
    assert(f2 === f1, `frames passe de ${f1} à ${f2} alors que la vue est cachée`);
  });

  await check("sans jeu d'exemple : aucune erreur, pastille cachée", async () => {
    await goto(page, "/#flows");
    await flowsReady(page);
    await page.waitForTimeout(800);
    assert(!(await page.isVisible("#fl-demo")), "#fl-demo est visible sans jeu d'exemple");
    await shot(page, "sans-demo-1500");
  });

  await check("jeu inconnu (?demo=nimporte) : ignoré", async () => {
    await goto(page, "/?demo=nimporte#flows");
    await flowsReady(page);
    await page.waitForTimeout(800);
    assert(!(await page.isVisible("#fl-demo")), "#fl-demo est visible pour un jeu inconnu");
  });
  await page.context().close();

  page = await openPage({ reduced: true });
  await check("animations réduites", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForTimeout(1500);
    assert((await stats(page)).reduced === true, "stats().reduced n'est pas vrai");
    await shot(page, "reduit-1500");
  });
  await page.context().close();

  for (const width of [1280, 800, 420]) {
    page = await openPage({ width, height: 900 });
    await check(`largeur ${width} px : pas de débordement de la page`, async () => {
      await goto(page, "/?demo=calme#flows");
      await flowsReady(page);
      await page.waitForTimeout(2000);
      const [sw, iw] = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
      assert(sw <= iw, `scrollWidth ${sw} > innerWidth ${iw}`);
      await shot(page, `calme-${width}`);
      if (width === 1280) {
        await goto(page, "/?demo=sature#flows");
        await flowsReady(page);
        await page.waitForTimeout(2000);
        await shot(page, "sature-1280");
      }
    });
    await page.context().close();
  }

  page = await openPage();
  await check("accueil : la carte des flux est toujours dessinée", async () => {
    await goto(page, "/#today");
    await page.waitForSelector("#td-topo canvas", { state: "attached", timeout: 10000 });
  });
  await check("sauvegardes : aucune erreur", async () => {
    await goto(page, "/#backups");
    await page.waitForTimeout(1000);
  });
  await check("réseau local : « Voir le schéma » ouvre Flux live", async () => {
    await goto(page, "/#lan");
    await page.waitForSelector("#v-lan.active #ns-schema", { timeout: 10000 });
    await page.click("#ns-schema");
    await page.waitForSelector("#v-flows.active", { timeout: 5000 });
    await page.waitForTimeout(800);
  });

  await browser.close();
  console.log(`${passed} contrôles passés.`);
})().catch(async (e) => {
  console.log(`ÉCHEC contrôle visuel : ${e.message.split("\n")[0]}`);
  if (browser) await browser.close();
  process.exit(1);
});
