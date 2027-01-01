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
  await page.goto(BASE + "/ancien" + url, { waitUntil: "load" });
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

  /* états d'erreur et de péremption : on pose `S.slow.switch` (et l'inventaire) dans la page puis on redessine ; aucun jeu d'exemple
     ni code produit n'y est ajouté. `age` : ancienneté du relevé en secondes (null = jamais relevé). */
  const inject = (pg, sw, age, devices) => pg.evaluate(([sw, age, devices]) => {
    const ports = [1, 2, 3].map((n) => ({ n, up: true, speed_mbps: 1000, rx_mbps: 12.5, tx_mbps: 3.5, errors_total: 0, errors_hour: 0,
      errors_since: null, role: n === 2 ? "routeur" : "inconnu", label: n === 2 ? "Routeur" : "Inconnu", macs: n === 2 ? ["02:00:00:00:00:02"] : [] }));
    S.slow.switch = Object.assign({ t: age == null ? null : Date.now() / 1000 - age, status: "ok", error: "", model: "DGS-1100-16 (exemple)",
      fdb_complete: true, total_mbps: 12.5 * 3, ports }, sw);
    if (devices) S.slow.lan_inventory = { devices };
    RENDER.lan(false);
    const card = document.querySelector("#sw-card");
    return { hidden: card.hidden, text: card.textContent, off: !!card.querySelector(".sw-wrap.off"), head: (document.querySelector("#sw-head") || {}).textContent || "" };
  }, [sw, age, devices || null]);
  const ERR_DOWN = "switch injoignable (aucune réponse SNMP)";
  await check("états d'erreur : réglage illisible (t nul) → le texte de l'erreur, pas « injoignable »", async () => {
    await goto(page, "/#lan");
    const r = await inject(page, { status: "error", error: "communauté illisible dans switch.json", total_mbps: null, ports: [] }, null);
    assert(!r.hidden, "carte cachée");
    assert(r.head.includes("communauté illisible dans switch.json"), `en-tête : « ${r.head} »`);
    assert(!r.head.includes("injoignable"), `« injoignable » à tort : « ${r.head} »`);
    await shot(page, "etat-reglage-illisible");
  });
  await check("états d'erreur : relevé impossible (t nul) → l'erreur, pas « injoignable »", async () => {
    const r = await inject(page, { status: "error", error: "relevé du switch impossible (RuntimeError)", total_mbps: null, ports: [] }, null);
    assert(r.head.includes("relevé du switch impossible (RuntimeError)") && !r.head.includes("injoignable"), `en-tête : « ${r.head} »`);
  });
  await check("états d'erreur : injoignable, relevé il y a 20 s → « relevé il y a » + l'erreur, débits affichés", async () => {
    const r = await inject(page, { status: "error", error: ERR_DOWN }, 20);
    assert(/relevé il y a/.test(r.head) && r.head.includes(ERR_DOWN), `en-tête : « ${r.head} »`);
    assert(!/injoignable depuis/.test(r.head), `« injoignable depuis » à tort : « ${r.head} »`);
    assert(r.text.includes("reçu 12,5 Mb/s"), `débits absents : « ${r.text} »`);
  });
  await check("états d'erreur : jamais relevé, erreur d'injoignabilité → « injoignable »", async () => {
    const r = await inject(page, { status: "error", error: ERR_DOWN, total_mbps: null, ports: [] }, null);
    assert(/injoignable/.test(r.head) && !/relevé il y a/.test(r.head), `en-tête : « ${r.head} »`);
  });
  await check("états d'erreur : relevé il y a 200 s → « injoignable depuis HH:MM », carte grisée", async () => {
    const r = await inject(page, { status: "error", error: ERR_DOWN }, 200);
    assert(/injoignable depuis \d\d:\d\d/.test(r.head), `en-tête : « ${r.head} »`);
    assert(r.off, "carte non grisée (.sw-wrap.off)");
    await shot(page, "etat-injoignable");
  });
  await check("péremption : statut ok, relevé il y a 60 s → débits et total « à confirmer »", async () => {
    const r = await inject(page, { status: "ok" }, 60);
    assert(r.head.includes("traversant le switch : à confirmer"), `en-tête : « ${r.head} »`);
    assert(r.text.includes("à confirmer") && !r.text.includes("reçu"), `tuiles : « ${r.text} »`);
  });
  await check("péremption : statut ok, relevé il y a 200 s → « injoignable depuis »", async () => {
    const r = await inject(page, { status: "ok" }, 200);
    assert(/injoignable depuis/.test(r.head) && r.off, `en-tête : « ${r.head} »`);
  });
  await check("péremption : statut ok, relevé il y a 10 s → débits affichés", async () => {
    const r = await inject(page, { status: "ok" }, 10);
    assert(r.text.includes("reçu 12,5 Mb/s") && r.head.includes("traversant le switch : 37,5 Mb/s"), `carte : « ${r.head} » / « ${r.text} »`);
  });
  await check("port routeur dont la seule MAC est celle du routeur → « aucun appareil vu derrière ce port » ; fiche : sens des débits", async () => {
    const dev = (mac, name, sw) => ({ mac, name, ip: "192.0.2.1", alive: true, known: true, cat: "Réseau", icon: "router", link: { type: "wired" }, ports: [], flags: [], sw });
    await inject(page, { status: "ok" }, 10, [dev("02:00:00:00:00:02", "Routeur d'exemple", { port: 2, role: "direct", others: 0 })]);
    await page.click('#sw-card .sw-port[data-port="2"]');
    let t = await page.$eval("#sw-detail", (e) => e.textContent);
    assert(t.includes("aucun appareil vu derrière ce port"), `détail : « ${t} »`);
    await inject(page, { status: "ok" }, 10, [dev("02:00:00:00:00:02", "Routeur d'exemple", { port: 2, role: "direct", others: 0 })]);
    await page.evaluate(() => { S.slow.switch.ports[1].macs = ["02:00:00:00:00:02", "02:00:00:00:02:01"]; RENDER.lan(false); });
    t = await page.$eval("#sw-detail", (e) => e.textContent);
    assert(t.includes("1 appareil vu derrière ce port"), `détail : « ${t} »`);
    await page.evaluate(() => { S.slow.switch.ports[1].macs = ["02:00:00:00:00:02", "02:00:00:00:02:01", "02:00:00:00:02:02"]; RENDER.lan(false); });
    t = await page.$eval("#sw-detail", (e) => e.textContent);
    assert(t.includes("2 appareils vus derrière ce port"), `détail : « ${t} »`);
    await page.click('#sw-card .sw-port[data-port="2"]');
  });
  await check("fiche d'appareil : ligne « Switch » avec le sens des débits ; port NetScan seulement sans lien switch", async () => {
    const dev = (mac, sw, extra) => Object.assign({ mac, name: "Appareil d'exemple", ip: "192.0.2.9", alive: true, known: true, cat: "PC", icon: "pc",
      link: { type: "wired" }, ports: [], flags: [], switch_port: "7", sw }, extra);
    await inject(page, { status: "ok" }, 10, [dev("02:00:00:00:00:09", { port: 1, role: "direct", others: 0 })]);
    await page.click('#ns-devices [data-mac="02:00:00:00:00:09"]');
    await page.waitForSelector("#drawer .link-big", { state: "visible", timeout: 3000 });
    let h = await page.$eval("#drawer", (e) => e.innerHTML);
    assert(/title="vu du switch : reçu = envoyé par l'appareil">Switch : port 1/.test(h), "title absent sur la ligne « Switch »");
    assert(!h.includes("port switch 7"), "« port switch 7 » de NetScan affiché malgré le lien du switch");
    await page.click("#drawer [data-close]");
    await page.waitForTimeout(300);
    await inject(page, { status: "ok" }, 10, [dev("02:00:00:00:00:09", null)]);
    await page.click('#ns-devices [data-mac="02:00:00:00:00:09"]');
    await page.waitForSelector("#drawer .link-big", { state: "visible", timeout: 3000 });
    h = await page.$eval("#drawer", (e) => e.innerHTML);
    assert(h.includes("port switch 7 (NetScan)"), "« port switch 7 (NetScan) » absent sans lien du switch");
    await page.click("#drawer [data-close]");
    await page.waitForTimeout(300);
  });

  await check("sans jeu d'exemple (cloud) : carte cachée", async () => {
    await page.goto("about:blank");   // page rechargée : l'état injecté plus haut ne doit pas survivre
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
