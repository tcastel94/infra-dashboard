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

/* « en attente de mesures » : une seule fois (bandeau) quand la carte est en attente, jamais sinon ; ni dans le texte ni dans un ::before */
async function assertWaitingOnce(page, waiting) {
  const n = await page.evaluate(() => {
    const els = [...document.querySelectorAll("#fl-stage, #fl-stage *, #fl-rail, #fl-rail *")];
    const txt = (document.querySelector("#fl-stage").textContent + document.querySelector("#fl-rail").textContent).split("en attente de mesures").length - 1;
    const css = els.filter((e) => ["::before", "::after"].some((q) => getComputedStyle(e, q).content.includes("en attente de mesures"))).length;
    return { txt, css };
  });
  assert(n.css === 0, "un pseudo-élément CSS écrit « en attente de mesures »");
  assert(n.txt === (waiting ? 1 : 0), `« en attente de mesures » apparaît ${n.txt} fois (attendu ${waiting ? 1 : 0})`);
}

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

  const texts = (page, sel) => page.$$eval(sel, (els) => els.map((e) => e.textContent.replace(/\s+/g, " ").trim()));
  const pcts = (list) => list.flatMap((t) => [...t.matchAll(/(\d+)\s*%/g)].map((m) => +m[1]));

  await check("jeu « calme » : panneau (bavardes, liens, protocoles, boutons) et bandeau", async () => {
    await goto(page, "/?demo=calme#flows");
    await page.waitForSelector("#fl-rank li", { timeout: 10000 });
    const rank = await texts(page, "#fl-rank li");
    assert(rank.length === 6, `#fl-rank li : ${rank.length} lignes au lieu de 6`);
    assert(rank[0].includes("SMB") && rank[0].includes("NAS Unraid"), `première ligne : ${rank[0]}`);
    const jelly = rank.find((t) => t.includes("jellyfin")), smb = rank.find((t) => t.includes("SMB"));
    assert(jelly && jelly.includes("≈"), `jellyfin sans « ≈ » : ${jelly}`);
    assert(smb && !smb.includes("≈"), `le flux SMB mesuré porte « ≈ » : ${smb}`);
    const links = await texts(page, "#fl-links li");
    assert(links.length === 3, `#fl-links li : ${links.length} lignes au lieu de 3`);
    for (const t of links) assert(/fluide|chargé|saturé/.test(t), `ligne sans mot d'état : ${t}`);
    assert((await texts(page, "#fl-protos"))[0].includes("Non attribué"), "#fl-protos sans « Non attribué »");
    assert((await page.$$("#fl-nodes button[data-id]")).length === 9, "#fl-nodes : 9 boutons attendus");
    const hud = (await texts(page, "#fl-hud"))[0];
    for (const m of ["Direct", "Fibre utilisée par les serveurs", "Débit total"]) assert(hud.includes(m), `#fl-hud sans « ${m} » : ${hud}`);
    assert((hud.match(/≈/g) || []).length >= 2, `#fl-hud : moins de deux « ≈ » : ${hud}`);
    assert(!/NaN|null|undefined/.test(hud + rank.join() + links.join()), "valeur absente écrite à l'écran");
    await assertWaitingOnce(page, false);
    const e = await page.evaluate(() => {
      const fm = JSON.parse(JSON.stringify(flowsData())), li = () => document.querySelector("#fl-rank li:first-child").textContent;
      fm.rank[0].rate = 100; fm.rank[0].est = true; flowsRail(fm);
      const faible = li();
      fm.rank = []; fm.protos = []; flowsRail(fm);
      const vide = { rows: document.querySelectorAll("#fl-rank li").length, none: document.querySelector("#fl-rank-none").textContent, hid: document.querySelector("#fl-rank-none").hidden, pro: document.querySelector("#fl-protos").textContent };
      flowsRail(flowsData());
      return { faible, vide, apres: document.querySelector("#fl-rank-none").hidden && document.querySelectorAll("#fl-rank li").length === 6 };
    });
    assert(e.faible.includes("≈") && !e.faible.includes("au repos"), `ligne faible estimée : ${e.faible}`);
    assert(e.vide.rows === 0 && !e.vide.hid && e.vide.none.includes("aucun flux mesuré") && e.vide.pro.includes("aucun flux mesuré"), "liste réellement vide : message absent");
    assert(e.apres, "le message de liste vide reste à côté de vraies lignes");
    assert(!rank.some((t) => t.includes("au repos")), "une ligne du classement dit « au repos »");
    await page.waitForTimeout(1500);
  });

  await check("jeu « calme » : survol d'une ligne du classement", async () => {
    assert((await stats(page)).hover === null, "survol non nul au départ");
    await page.hover("#fl-rank li:nth-child(2)");
    assert((await stats(page)).hover !== null, "stats().hover reste nul sur une ligne survolée");
    await page.mouse.move(5, 5);
    assert((await stats(page)).hover === null, "stats().hover reste non nul souris sortie");
  });

  await check("jeu « sature » : liens chargés, pourcentages plafonnés, texte inerte", async () => {
    await goto(page, "/?demo=sature#flows");
    await page.waitForSelector("#fl-links li", { timeout: 10000 });
    const links = await texts(page, "#fl-links li");
    assert(/Fibre|Port du NAS/.test(links[0]), `première ligne : ${links[0]}`);
    assert(links[0].includes("saturé") && links[1].includes("saturé"), `deux premières lignes non saturées : ${links.slice(0, 2).join(" / ")}`);
    const nas = links.find((t) => t.includes("Port du NAS"));
    assert(nas && nas.includes("SMB"), `ligne du NAS : ${nas}`);
    const all = pcts(links.concat(await texts(page, "#fl-hud")));
    assert(all.length && all.every((n) => n <= 100), `pourcentage au-dessus de 100 : ${all}`);
    // le nom `a<b>&"c` (présent dans les applications du jeu, mais hors du classement) est injecté dans le classement et dans un contributeur
    const r = await page.evaluate(() => {
      const fm = JSON.parse(JSON.stringify(flowsData())), bad = 'a<b>&"c';
      fm.rank[1].name = bad; fm.ports.nas.top = { kind: "app", name: bad, host: "nas", proto: "tcp", rate: 1000, est: true };
      flowsRail(fm);
      const out = { rank: document.querySelector("#fl-rank").textContent, links: document.querySelector("#fl-links").textContent,
        tags: document.querySelectorAll("#fl-rank b b, #fl-rank li > b, #fl-links b, #fl-links u u").length };
      flowsRail(flowsData());
      return out;
    });
    assert(r.rank.includes('a<b>&"c') && r.links.includes('a<b>&"c'), "nom à caractères spéciaux absent ou mal écrit");
    assert(r.tags === 0, "un nom d'application a été lu comme du HTML");
    await page.waitForTimeout(1500);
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
    assert(await page.isVisible("#fl-rail"), "#fl-rail n'est pas affiché sans jeu d'exemple");
    assert(!/NaN|null|undefined/.test((await texts(page, "#fl-rail"))[0] + (await texts(page, "#fl-hud"))[0]), "valeur absente écrite à l'écran");
    const [hud, links] = [(await texts(page, "#fl-hud"))[0], (await texts(page, "#fl-links"))[0]];
    if (hud.includes("en attente de mesures")) assert(!/Débit total|Fibre utilisée|Appareils présents/.test(hud) && !/fluide|chargé|saturé/.test(links), `carte en attente : des chiffres s'affichent quand même (${hud} | ${links})`);
    await assertWaitingOnce(page, hud.includes("en attente de mesures"));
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

  for (const width of [1920, 1700, 1500, 1280, 1000, 800, 420]) {
    page = await openPage({ width, height: 900 });
    await check(`largeur ${width} px : pas de débordement de la page`, async () => {
      await goto(page, "/?demo=calme#flows");
      await flowsReady(page);
      await page.waitForTimeout(2000);
      const [sw, iw] = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
      assert(sw <= iw, `scrollWidth ${sw} > innerWidth ${iw}`);
      await shot(page, `calme-${width}`);
      const [st, ra] = await page.evaluate(() => { const a = document.querySelector("#fl-stage").getBoundingClientRect(), b = document.querySelector("#fl-rail").getBoundingClientRect();
        return [{ l: a.left, r: a.right, t: a.top, b: a.bottom }, { l: b.left, r: b.right, t: b.top, b: b.bottom }]; });
      if (width >= 1700) assert(ra.l >= st.r - 1 && ra.t < st.b, `à ${width} px, #fl-rail (${ra.l}, ${ra.t}) n'est pas à droite de #fl-stage (droite ${st.r})`);
      else assert(ra.t >= st.b - 1, `à ${width} px, #fl-rail (haut ${ra.t}) n'est pas sous #fl-stage (bas ${st.b})`);
      if (width < 1700 && width > 700) {   // empilé : le panneau n'a pas de défilement interne
        const [sh, ch] = await page.evaluate(() => { const e = document.querySelector(".fl-rail-in"); return [e.scrollHeight, e.clientHeight]; });
        assert(sh <= ch + 1, `à ${width} px, le panneau défile (${sh} > ${ch})`);
      }
      if (width === 420) assert(!(await page.isVisible("#fl-hud")), "#fl-hud est visible à 420 px");
      else assert(await page.isVisible("#fl-hud"), `#fl-hud n'est pas visible à ${width} px`);
      if (width === 1920 || width === 1500) {
        await goto(page, "/?demo=sature#flows");
        await flowsReady(page);
        await page.waitForTimeout(2000);
        await shot(page, `sature-${width}`);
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
