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
  await page.goto(BASE + "/ancien" + url, { waitUntil: "load" });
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
  /* jeu d'exemple tel que le serveur le sert, et ses comptes : pistes, machines (nœuds hors îlots), îlots (lan1 … lan6) */
  const demoMap = (page, name) => page.evaluate((n) => fetch(`/demo/flowmap-${n}.json`).then((r) => r.json()), name);
  const countOf = (fm) => {
    const ids = Object.keys(fm.nodes), isl = ids.filter((id) => /^lan[1-6]$/.test(id));
    return { tracks: fm.tracks.length, machines: ids.length - isl.length, islets: isl.length, nodes: ids.length,
      fixed: fm.tracks.filter((t) => !/^lan/.test(t.a) && !/^lan/.test(t.b)).length };
  };
  let CALME = null, SATURE = null;
  /* carte modifiée dans la page (`fm` : copie du jeu d'exemple courant, que les rendus suivants gardent), puis rétablie par restoreMap */
  const withMap = (page, edit) => page.evaluate((src) => {
    const fm = JSON.parse(JSON.stringify(FLOW_DEMO)); new Function("fm", src)(fm);
    window.__flSaved = FLOW_DEMO; FLOW_DEMO = fm; renderFlows(false);
  }, edit);
  const restoreMap = (page) => page.evaluate(() => { FLOW_DEMO = window.__flSaved; renderFlows(false); });
  await check("jeu « calme » : scène, pastille, pistes du jeu, paquets, animation", async () => {
    await goto(page, "/?demo=calme#flows");
    await page.waitForSelector("#fl-stage canvas", { timeout: 10000 });
    const w = await page.$eval("#fl-stage canvas", (c) => c.getBoundingClientRect().width);
    assert(w > 0, "le canevas de #fl-stage n'a pas de largeur");
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    const txt = await page.$eval("#fl-demo", (e) => e.textContent);
    assert(txt.includes("données d'exemple"), `#fl-demo dit « ${txt} »`);
    await flowsReady(page);
    // toutes les pistes du jeu sont dessinées : squelette (10 machines), puis les câbles des pièces (lan1 … lan6)
    CALME = countOf(await demoMap(page, "calme")); SATURE = countOf(await demoMap(page, "sature"));
    assert(CALME.machines === 10 && CALME.islets === 6 && SATURE.machines === 10, `jeux d'exemple : ${JSON.stringify([CALME, SATURE])}`);
    assert((await stats(page)).tracks === CALME.tracks, `stats().tracks vaut ${(await stats(page)).tracks} au lieu de ${CALME.tracks}`);
    const f0 = (await stats(page)).frames;
    await page.waitForTimeout(2000);
    const s = await stats(page);
    assert(s.particles > 0 && s.particles <= 900, `particles = ${s.particles}`);
    assert(s.frames > f0, "frames n'augmente pas");
    await shot(page, "calme-1500");
  });

  /* ---- câblage réel (lot B) : tracés au sol, objets Switch et Répéteur, étiquettes de câble, survol ---- */
  const SKELETON = ["internet-box", "box-nas", "box-switch", "switch-homelab", "switch-clawhost", "switch-ha", "switch-repeater"];
  await check("vue d'ensemble : chaque tracé au sol relie ses deux bouts sans couper un autre objet ni une dalle", async () => {
    const r = await page.evaluate(() => {
      const R = CX.Iso.ROUTES, F = CX.Iso.feet(), out = { cut: [], ends: [], frozen: Object.isFrozen(R) && Object.values(R).every(Object.isFrozen),
        ids: Object.keys(R), feet: Object.keys(F).sort().join(" "), depth: {} };
      // profondeur au sol de chaque objet (x + y du centre de son emprise) : plus elle est grande, plus il est bas à l'écran
      for (const id in F) out.depth[id] = (F[id][0] + F[id][2]) / 2 + (F[id][1] + F[id][3]) / 2;
      // segment [p, q] contre le rectangle [x0, y0, x1, y1] (cases de la grille, Liang–Barsky) : vrai si le segment le touche
      const cuts = (p, q, [x0, y0, x1, y1]) => {
        let t0 = 0, t1 = 1; const dx = q[0] - p[0], dy = q[1] - p[1];
        for (const [pp, qq] of [[-dx, p[0] - x0], [dx, x1 - p[0]], [-dy, p[1] - y0], [dy, y1 - p[1]]]) {
          if (pp === 0) { if (qq < 0) return false; continue; }
          const t = qq / pp;
          if (pp < 0) { if (t > t1) return false; t0 = Math.max(t0, t); } else { if (t < t0) return false; t1 = Math.min(t1, t); }
        }
        return t0 <= t1;
      };
      const inside = (p, [x0, y0, x1, y1]) => p[0] >= x0 - 1e-9 && p[0] <= x1 + 1e-9 && p[1] >= y0 - 1e-9 && p[1] <= y1 + 1e-9;
      for (const id in R) {
        const [a, b] = id.split("-"), pts = R[id];
        if (!F[a] || !F[b] || pts.length < 2 || !inside(pts[0], F[a]) || !inside(pts[pts.length - 1], F[b])) out.ends.push(id);
        for (let i = 0; i + 1 < pts.length; i++) for (const o in F) if (o !== a && o !== b && cuts(pts[i], pts[i + 1], F[o])) out.cut.push(`${id} (segment ${i}) coupe ${o}`);
      }
      return out;
    });
    const objets = ["box", "clawhost", "ha", "homelab", "internet", "lan1", "lan2", "lan3", "lan4", "lan5", "lan6", "mobile", "nas", "repeater", "switch", "vps"];
    assert(r.feet === objets.join(" "), `CX.Iso.feet() : ${r.feet}`);
    assert(r.frozen, "CX.Iso.ROUTES n'est pas gelée");
    const need = SKELETON.slice();
    for (let n = 1; n <= 6; n++) for (const s of ["switch", "box", "repeater"]) need.push(`${s}-lan${n}`);
    const missing = need.filter((id) => !r.ids.includes(id));
    assert(!missing.length, `tracés manquants : ${missing.join(", ")}`);
    assert(!r.ids.includes("homelab-vps") && !r.ids.includes("homelab-mobile"), "Tailscale (VPS, Mobiles) doit rester en arc");
    assert(!r.ends.length, `tracés qui ne partent pas de leur bout « a » ou n'arrivent pas sur leur bout « b » : ${r.ends.join(", ")}`);
    assert(!r.cut.length, `tracés qui coupent un objet ou une dalle : ${r.cut.join(" ; ")}`);
    // plan (spec § 8) : Internet, puis le routeur, puis le switch ; homelab, clawhost et Home Assistant en éventail sous le switch
    const d = r.depth, fmt = (ids) => ids.map((id) => `${id} ${d[id].toFixed(2)}`).join(", ");
    assert(d.internet < d.box && d.box < d.switch, `Internet, routeur, switch de haut en bas : ${fmt(["internet", "box", "switch"])}`);
    const above = ["homelab", "clawhost", "ha"].filter((id) => !(d[id] > d.switch));
    assert(!above.length, `pas sous le switch (profondeur au sol) : ${fmt(above)} ; switch ${d.switch.toFixed(2)}`);
  });

  /* étiquette de chaque câble au sol (ce que le survol affiche) ; puis, survol d'un nœud : pistes estompées et pastilles dessinées */
  const cableTexts = (page) => page.evaluate(() => {
    const M = FLOW_CIRCUIT.M, out = {};
    for (const id in M.edges) if (CX.Iso.ROUTES[id]) out[id] = CX.Iso.cableText(M.edges[id]);
    return out;
  });
  const hoverNode = async (page, id) => {
    await page.evaluate((n) => FLOW_CIRCUIT.setHover(n ? { node: n } : null), id);
    await page.waitForTimeout(250);
    return stats(page);
  };
  await check("étiquettes de câble (jeu « calme ») : « port N · reçu · émis », « non mesuré », « chemin à confirmer », jamais « 0 o/s »", async () => {
    const t = await cableTexts(page), all = Object.entries(t);
    assert(all.length === CALME.tracks - 2, `${all.length} câbles au sol au lieu de ${CALME.tracks - 2}`);
    for (const [id, x] of all) assert(typeof x === "string" && x && !/(^|[^\d,])0 o\/s|au repos|NaN|null|undefined/.test(x), `câble ${id} : « ${x} »`);
    assert(/^port 2 · reçu [\d,]+ [kMG]?o\/s · émis [\d,]+ [kMG]?o\/s( · non attribué .+)?$/.test(t["box-switch"]), `box-switch : « ${t["box-switch"]} »`);
    assert(/^port 16 · reçu [\d,]+ [kMG]?o\/s · émis [\d,]+ [kMG]?o\/s/.test(t["switch-homelab"]), `switch-homelab : « ${t["switch-homelab"]} »`);
    assert(/^reçu ≈ .+ · émis ≈ .+/.test(t["internet-box"]), `fibre (estimée, sans port) : « ${t["internet-box"]} »`);
    assert(/^port 3 · reçu .+ · émis .+ · non attribué .+/.test(t["switch-ha"]), `Home Assistant (brin gris seul) : « ${t["switch-ha"]} »`);
    assert(t["box-lan1"] === "non mesuré", `Wi-Fi de la box vers le Bureau : « ${t["box-lan1"]} »`);
    assert(t["box-lan6"] === "chemin à confirmer", `Mobiles (chemin à confirmer) : « ${t["box-lan6"]} »`);
    assert(/^port 8 · /.test(t["switch-lan3"]), `Salle de cinéma (port 8) : « ${t["switch-lan3"]} »`);
    assert(t["box-lan3"] === "non mesuré" && t["repeater-lan3"] === "non mesuré", `Salle de cinéma (Wi-Fi) : « ${t["box-lan3"]} », « ${t["repeater-lan3"]} »`);
    // le texte suit la mesure, jamais un 0 faute de mesure ; plusieurs ports ; un débit nul mesuré
    const x = await page.evaluate(() => {
      const c = (e) => CX.Iso.cableText(Object.assign({ id: "switch-lan9", a: "switch", b: "lan9", meas: null, ports: [], unsure: false, strands: [] }, e));
      return [c({ ports: [8, 13] }), c({ ports: [8, 13], unsure: true }), c({ ports: [7], meas: { ab: null, ba: null, est: false } }),
        c({ ports: [7], meas: { ab: 1500, ba: null, est: false } }), c({ ports: [5], meas: { ab: 0, ba: 0, est: false } }),
        c({ ports: [8, 13], meas: { ab: 2e6, ba: 1e6, est: false }, strands: [{ proto: "na", ab: 5e5, ba: 0 }] }),
        c({ ports: [3], meas: { ab: 2e6, ba: 1e6, est: false }, strands: [{ proto: "na", ab: 4.9e6, ba: 0, est: true }] })];
    });
    assert(x[0] === "ports 8 · 13 · non mesuré" && x[1] === "ports 8 · 13 · chemin à confirmer", `plusieurs ports : ${x.slice(0, 2).join(" | ")}`);
    assert(x[2] === "port 7 · à confirmer", `mesure inconnue : « ${x[2]} »`);
    assert(/^port 7 · reçu 1,5 ko\/s · émis à confirmer$/.test(x[3]), `un sens inconnu : « ${x[3]} »`);
    assert(x[4] === "port 5 · reçu moins de 1 ko/s · émis moins de 1 ko/s", `débit nul mesuré : « ${x[4]} »`);
    assert(/^ports 8 · 13 · reçu 2 Mo\/s · émis 1 Mo\/s · non attribué 500 ko\/s$/.test(x[5]), `non attribué : « ${x[5]} »`);
    // une conversation soustraite estimée : le reste non attribué l'est aussi (« ≈ »), même sur un câble mesuré
    assert(x[6] === "port 3 · reçu 2 Mo/s · émis 1 Mo/s · non attribué ≈ 4,9 Mo/s", `non attribué estimé : « ${x[6]} »`);
    const naEst = await page.evaluate(() => Object.values(FLOW_CIRCUIT.M.edges).filter((e) => CX.Iso.ROUTES[e.id] && e.meas
      && e.strands.some((s) => s.proto === "na" && s.est && s.ab + s.ba > 0)).map((e) => e.id));
    assert(naEst.length, "le jeu « calme » n'a plus de câble mesuré à brin gris estimé");
    for (const id of naEst) assert(/ · non attribué ≈ /.test(t[id]), `${id} (brin gris estimé) : « ${t[id]} »`);
    // survol des Mobiles (lan6) : leur câble montre « chemin à confirmer » ; survol du switch : « port 2 · reçu … · émis … »
    let s = await hoverNode(page, "lan6");
    assert(s.pills["box-lan6"] === "chemin à confirmer", `survol des Mobiles : pastilles ${JSON.stringify(s.pills)}`);
    s = await hoverNode(page, "switch");
    assert(/^port 2 · reçu .+ · émis .+/.test(s.pills["box-switch"] || ""), `survol du switch : pastille de box-switch « ${s.pills["box-switch"]} »`);
    for (const [id, x2] of Object.entries(s.pills)) assert(!/(^|[^\d,])0 o\/s|au repos/.test(x2), `pastille ${id} : « ${x2} »`);
    await hoverNode(page, null);
  });

  await check("survol du homelab : les câbles de ses conversations restent vifs (box-switch, homelab → NAS)", async () => {
    const s = await hoverNode(page, "homelab");
    const r = await page.evaluate(() => {
      const M = FLOW_CIRCUIT.M, keep = new Set();
      for (const f of M.flows) if (f.path.includes("homelab")) for (const e of f.edges) keep.add(e.id);
      for (const id in M.edges) if (M.edges[id].a === "homelab" || M.edges[id].b === "homelab") keep.add(id);
      return { dim: Object.keys(M.edges).filter((id) => !keep.has(id)).sort().join(" "),
        nas: M.flows.some((f) => f.path.join(">") === "homelab>switch>box>nas" || f.path.join(">") === "nas>box>switch>homelab") };
    });
    assert(r.nas, "le jeu « calme » n'a plus de conversation homelab → NAS par le switch");
    assert(!s.dim.includes("box-switch") && !s.dim.includes("box-nas"), `survol du homelab : box-switch ou box-nas estompé (${s.dim.join(" ")})`);
    assert(s.dim.length && s.dim.slice().sort().join(" ") === r.dim, `pistes estompées : ${s.dim.join(" ")} (attendu ${r.dim})`);
    await hoverNode(page, null);
    assert(!(await stats(page)).dim.length, "pistes estompées sans survol");
  });

  await check("objet Switch : 16 voyants lus dans l'état du switch (allumé = port actif, tous gris sans relevé frais)", async () => {
    const fm = await demoMap(page, "calme"), up = fm.switch.ports.filter((p) => p.up).length;
    assert((await page.evaluate(() => FLOW_CIRCUIT.M.switch.state)) === "ok", "jeu « calme » : relevé du switch non frais");
    let s = await stats(page);
    assert(Array.isArray(s.leds) && s.leds.length === 16, `voyants : ${JSON.stringify(s.leds)}`);
    assert(s.leds.filter(Boolean).length === up && up > 0, `${s.leds.filter(Boolean).length} voyants allumés au lieu de ${up}`);
    assert(fm.switch.ports.every((p) => s.leds[p.n - 1] === p.up), `voyants dans le désordre : ${s.leds.map(Number).join("")}`);
    await withMap(page, "delete fm.switch;");
    await page.waitForTimeout(300);
    s = await stats(page);
    assert(s.leds.length === 16 && !s.leds.some(Boolean), `switch non relevé : ${s.leds.map(Number).join("")}`);
    assert((await page.evaluate(() => FLOW_CIRCUIT.M.switch.state)) === "off", "M.switch.state sans bloc switch");
    await restoreMap(page);
    await page.waitForTimeout(300);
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

  await check("étiquettes de câble (jeu « sature ») : switch relevé il y a longtemps, « à confirmer » et jamais « 0 o/s »", async () => {
    const t = await cableTexts(page), all = Object.entries(t);
    assert(all.length === SATURE.tracks - 2, `${all.length} câbles au sol au lieu de ${SATURE.tracks - 2}`);
    for (const [id, x] of all) assert(typeof x === "string" && x && !/(^|[^\d,])0 o\/s|au repos|NaN|null|undefined/.test(x), `câble ${id} : « ${x} »`);
    const sw = all.filter(([id]) => id.split("-").includes("switch") && /à confirmer/.test(t[id]));
    assert(sw.length, `aucun câble du switch « à confirmer » : ${JSON.stringify(t)}`);
    assert(t["box-switch"] === "port 2 · à confirmer" && t["switch-clawhost"] === "port 7 · à confirmer", `box-switch « ${t["box-switch"]} », switch-clawhost « ${t["switch-clawhost"]} »`);
    assert(t["box-lan3"] === "chemin à confirmer", `« Sans pièce » : « ${t["box-lan3"]} »`);
    const s = await hoverNode(page, "switch");
    assert(s.pills["box-switch"] === "port 2 · à confirmer", `survol du switch : pastilles ${JSON.stringify(s.pills)}`);
    await hoverNode(page, null);
  });

  await check("objet Switch (jeu « sature ») : relevé ancien, les 16 voyants gris", async () => {
    const fm = await demoMap(page, "sature"), s = await stats(page);
    assert(fm.switch.state === "stale" && fm.switch.ports.some((p) => p.up), `jeu « sature » : switch ${fm.switch.state}, aucun port actif`);
    assert((await page.evaluate(() => FLOW_CIRCUIT.M.switch.state)) === "stale", "M.switch.state du jeu « sature »");
    assert(Array.isArray(s.leds) && s.leds.length === 16 && !s.leds.some(Boolean), `relevé ancien : voyants ${(s.leds || []).map(Number).join("")}`);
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
    const nb = (await page.$$("#fl-nodes button[data-id]")).length;
    assert(nb === CALME.nodes, `#fl-nodes : ${nb} boutons au lieu de ${CALME.nodes} (${CALME.machines} machines, ${CALME.islets} îlots)`);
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
    // clawhost injoignable : aucun chiffre pour lui dans le classement ; son port, « non mesuré ». Le panneau ne montre que les
    // 3 ports les plus chargés (clawhost, sans charge, est le 4e) : on retire le port du homelab pour faire paraître sa ligne.
    const rk = await texts(page, "#fl-rank li");
    assert(!rk.some((t) => t.includes("clawhost")), `classement avec clawhost injoignable : ${rk.join(" / ")}`);
    const cl = await page.evaluate(() => {
      const fm = JSON.parse(JSON.stringify(flowsData())); delete fm.ports.homelab; flowsRail(fm);
      const li = [...document.querySelectorAll("#fl-links li")].map((e) => e.textContent.replace(/\s+/g, " ").trim()).find((t) => t.includes("Port de clawhost"));
      flowsRail(flowsData());
      return li || "";
    });
    assert(cl.includes("non mesuré") && !/\d|fluide|chargé|saturé|surtout/.test(cl.replace("Port de clawhost", "")), `port de clawhost injoignable : ${cl}`);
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

  /* ---- focus sur une machine, adresses ---- */
  const hash = (page) => page.evaluate(() => location.hash);
  const focusIs = (page, id) => page.waitForFunction((x) => FLOW_CIRCUIT && FLOW_CIRCUIT.stats().focus === x, id, { timeout: 5000 });
  const openFocus = async (page, id) => { await page.evaluate((x) => setFlowFocus(x), id); await focusIs(page, id); await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 }); };
  /* lignes de « Ses applications » : [nom, texte complet, liens] */
  const appRows = (page) => page.$$eval("#fl-apps li", (els) => els.map((li) => ({ n: (li.querySelector(".fl-an") || {}).textContent || "",
    t: li.textContent.replace(/\s+/g, " ").trim(), a: [...li.querySelectorAll("a")].map((a) => [a.textContent.trim(), a.getAttribute("href"), a.target, a.rel]) })));
  const row = (rows, n) => rows.find((r) => r.n === n);

  for (const width of [1500, 1920]) {
    page = await openPage({ width, height: 900 });
    await check(`focus NAS (${width} px) : clic sur le bouton, adresse, panneau, captures focus et routeur`, async () => {
      await goto(page, "/?demo=calme#flows");
      await flowsReady(page);
      await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
      await page.click('#fl-nodes button[data-id="nas"]');
      await focusIs(page, "nas");
      assert((await hash(page)) === "#flows/nas", `adresse ${await hash(page)}`);
      await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
      assert((await texts(page, "#fl-focus"))[0].includes("NAS Unraid"), "#fl-focus sans « NAS Unraid »");
      assert(!(await page.isVisible("#fl-rank")), "#fl-rank reste visible pendant un focus");
      assert((await page.$$("#fl-tiles > *")).length >= 4, "moins de 4 tuiles");
      assert(await page.isVisible("#fl-back"), "#fl-back caché pendant un focus");
      assert((await texts(page, "#fl-hint"))[0] === "Clique un pair pour passer à lui · Échap pour revenir", "#fl-hint non mis à jour");
      const txt = (await texts(page, "#fl-focus"))[0];
      assert(!/NaN|null|undefined/.test(txt), "valeur absente écrite dans #fl-focus");
      await assertWaitingOnce(page, false);
      await page.waitForTimeout(1000);
      await shot(page, `focus-nas-${width}`);
      await openFocus(page, "box");
      await page.waitForTimeout(1000);
      await shot(page, `focus-routeur-${width}`);
    });
    await page.context().close();
  }

  /* ---- focus Switch et Répéteur (lot B) : les conversations qui les traversent, les ports du switch, le câble du répéteur ---- */
  page = await openPage();
  /* lignes de flux du focus ouvert : clé, bouts, chemin ; une ligne « en transit » a le nœud ouvert au milieu de son chemin et
     deux bouts (ceux du chemin) */
  const focusRows = (page) => page.evaluate(() => FLOW_CIRCUIT.FM.rows.filter((r) => r.f).map((r) => ({ key: r.key, ends: r.ends.slice(), path: r.f.path.slice() })));
  const notTransit = (rows, id) => rows.filter((r) => { const i = r.path.indexOf(id); return !(i > 0 && i < r.path.length - 1 && r.ends.length === 2); });
  /* liste des ports du focus Switch : [numéro et libellé, débits] */
  const portRows = (page) => page.$$eval("#fl-tiles .fl-ports li", (els) => els.map((li) => [li.querySelector(".fl-an").textContent, li.querySelector(".fl-as").textContent]));
  const RATE = "([\\d,]+ [kMG]?o\\/s|moins de 1 ko\\/s)";
  const SW_TIP = "vu du switch : reçu = envoyé par l'appareil";      // infobulle de la liste des ports du lot A (lan.js)
  await check("focus Switch (#flows/switch) : lignes « en transit », chaque port allumé dans le panneau (reçu, émis), vu du switch comme au lot A", async () => {
    await goto(page, "/?demo=calme#flows/switch");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, "switch");
    await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
    await page.waitForTimeout(1200);
    assert((await texts(page, "#fl-fhead h3"))[0] === "Switch", `titre de la fiche : ${(await texts(page, "#fl-fhead h3"))[0]}`);
    const rows = await focusRows(page), bad = notTransit(rows, "switch");
    assert(rows.length >= 2 && !bad.length, `focus Switch : ${rows.length} lignes, hors transit : ${bad.map((x) => x.path.join(">")).join(" | ")}`);
    const r = await page.evaluate((tip) => {
      // vu du switch, pour chaque port, celui du routeur compris : reçu = rx (envoyé par l'appareil), émis = tx (lot A)
      const want = Object.fromEntries(FLOW_DEMO.switch.ports.filter((p) => p.up).map((p) => [p.n, `reçu ${fmtRate(p.rx)} · émis ${fmtRate(p.tx)}`]));
      const ol = document.querySelector("#fl-tiles .fl-ports");
      return { want, up: FLOW_DEMO.switch.ports.filter((p) => p.up).map((p) => [p.n, p.label]), tiles: document.querySelector("#fl-tiles").textContent.replace(/\s+/g, " "),
        tips: [ol && ol.title, ...[...document.querySelectorAll("#fl-tiles .fl-ports li")].map((li) => li.title)].filter((t) => t !== tip) };
    }, SW_TIP);
    const list = await portRows(page);
    assert(r.up.length === 8 && list.length === r.up.length, `ports listés : ${list.map((x) => x[0]).join(" | ")} (attendu : ${r.up.map((p) => p[0]).join(", ")})`);
    r.up.forEach(([n, label], i) => {
      const [name, val] = list[i];
      assert(name === `port ${n} · ${label}`, `ligne ${i + 1} : « ${name} » (attendu « port ${n} · ${label} »)`);
      assert(new RegExp(`^reçu ${RATE} · émis ${RATE}$`).test(val), `port ${n} : « ${val} »`);
    });
    // « reçu » et « émis » vus du switch, comme la carte « Switch » et « Réseau local » : même sens pour le port du routeur (2)
    // et pour celui d'une pièce (8), à l'inverse de l'étiquette du câble de la pièce, lue depuis la pièce
    for (const n of [2, 3, 7, 8, 15, 16]) {
      const row = list.find((x) => x[0].startsWith(`port ${n} ·`));
      assert(row && row[1] === r.want[n], `port ${n} : « ${row && row[1]} » dans la liste, attendu « ${r.want[n]} » (vu du switch)`);
    }
    assert(!r.tips.length, `infobulle « ${SW_TIP} » absente de la liste des ports : ${JSON.stringify(r.tips)}`);
    for (const m of ["En transit", "Ports actifs", "8/16", "Ports vus du switch, comme dans Réseau local"]) assert(r.tiles.includes(m), `fiche du switch sans « ${m} » : ${r.tiles}`);
    assert(!/(^|[^\d,])0 o\/s|au repos|NaN|null|undefined/.test(r.tiles), `fiche du switch : ${r.tiles}`);
    await shot(page, "focus-switch-calme");
  });

  await check("focus Switch : libellé de port hostile écrit tel quel ; switch non relevé ; relevé ancien (jeu « sature ») « à confirmer », jamais 0", async () => {
    await withMap(page, `fm.switch.ports.find((p) => p.n === 1).label = "<b>x</b>";`);
    await page.waitForTimeout(300);
    const h = await page.evaluate(() => ({ name: [...document.querySelectorAll("#fl-tiles .fl-ports .fl-an")].map((e) => e.textContent).find((t) => t.startsWith("port 1 ")),
      made: [...document.querySelectorAll("#fl-rail b")].filter((e) => e.textContent === "x").length }));
    assert(h.name === "port 1 · <b>x</b>" && h.made === 0, `libellé de port hostile : « ${h.name} », ${h.made} élément <b> créé`);
    await restoreMap(page);
    await withMap(page, "delete fm.switch;");
    await page.waitForTimeout(300);
    const off = await page.evaluate(() => ({ n: document.querySelectorAll("#fl-tiles .fl-ports li").length, t: document.querySelector("#fl-tiles").textContent }));
    assert(off.n === 0 && off.t.includes("switch non relevé"), `switch non relevé : ${off.n} ports, « ${off.t} »`);
    await restoreMap(page);
    await goto(page, "/?demo=sature#flows/switch");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, "switch");
    await page.waitForSelector("#fl-tiles .fl-ports li", { timeout: 5000 });
    const list = await portRows(page), up = (await demoMap(page, "sature")).switch.ports.filter((p) => p.up).length;
    const t = (await texts(page, "#fl-tiles"))[0];
    assert(list.length === up && list.every((x) => x[1] === "à confirmer"), `relevé ancien : ${list.map((x) => x.join(" = ")).join(" | ")}`);
    assert(t.includes("Relevé du switch ancien") && /Ports actifs\s*à confirmer/.test(t) && !/(^|[^\d,])0 o\/s|reçu \d/.test(t), `fiche du switch (relevé ancien) : ${t}`);
    await shot(page, "focus-switch-sature");
  });

  await check("focus Répéteur (#flows/repeater) : lignes « en transit », mesure de son câble, pièces qu'il dessert", async () => {
    await goto(page, "/?demo=calme#flows/repeater");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, "repeater");
    await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
    await page.waitForTimeout(1200);
    assert((await texts(page, "#fl-fhead h3"))[0] === "Répéteur", `titre de la fiche : ${(await texts(page, "#fl-fhead h3"))[0]}`);
    const rows = await focusRows(page), bad = notTransit(rows, "repeater");
    assert(rows.length >= 2 && !bad.length, `focus Répéteur : ${rows.length} lignes, hors transit : ${bad.map((x) => x.path.join(">")).join(" | ")}`);
    const r = await page.evaluate(() => ({ cable: CX.Iso.cableText(FLOW_CIRCUIT.M.edges["switch-repeater"]),
      rooms: FLOW_DEMO.tracks.filter((t) => t.a === "repeater").map((t) => FLOW_DEMO.nodes[t.b].label),
      tiles: [...document.querySelectorAll("#fl-tiles .fl-tile")].map((e) => [...e.querySelectorAll("small, .fl-tv")].map((x) => x.textContent.trim())),
      at: Object.keys(FLOW_CIRCUIT.stats().at) }));
    const cab = r.tiles.find((x) => x[0] === "Câble du switch") || [], pcs = r.tiles.find((x) => x[0] === "Pièces desservies") || [];
    assert(/^port 15 · reçu .+ · émis .+/.test(r.cable) && cab[1] === r.cable, `tuile « Câble du switch » : ${cab.join(" | ")} (câble : ${r.cable})`);
    assert(r.rooms.length === 4 && pcs[1] === "4" && pcs[2] === r.rooms.join(" · "), `tuile « Pièces desservies » : ${pcs.join(" | ")} (attendu : ${r.rooms.join(" · ")})`);
    assert(r.tiles.some((x) => x[0] === "En transit"), `tuiles du répéteur : ${r.tiles.map((x) => x[0]).join(" | ")}`);
    assert(["switch", "lan2", "lan3", "lan4", "lan5"].every((k) => r.at.includes(k)), `pairs du répéteur sur la scène : ${r.at.join(" ")}`);
    await shot(page, "focus-repeater-calme");
  });
  await page.context().close();

  page = await openPage();
  await check("focus : applications (débit, au repos, non mesurée, lien, pairs, clawhost)", async () => {
    await goto(page, "/?demo=calme#flows/nas");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, "nas");
    await page.waitForSelector("#fl-apps li", { timeout: 5000 });
    let rows = await appRows(page);
    const plex = row(rows, "plex-host"), muet = row(rows, "muet"), jelly = row(rows, "jellyfin"), immich = row(rows, "immich");
    assert(plex && plex.t.includes("non mesurée") && !plex.t.includes("au repos"), `plex-host : ${plex && plex.t}`);
    assert(muet && muet.t.includes("au repos"), `muet : ${muet && muet.t}`);
    assert(jelly && jelly.t.includes("≈"), `jellyfin sans « ≈ » : ${jelly && jelly.t}`);
    assert(jelly.a.some(([t, h, tg, rl]) => t === "ouvrir" && h && tg === "_blank" && rl === "noopener"), `jellyfin sans lien « ouvrir » : ${JSON.stringify(jelly.a)}`);
    assert(!plex.a.length && !muet.a.length, "lien « ouvrir » sans adresse connue");
    assert(immich && immich.t.includes("conteneurs voisins"), `immich : ${immich && immich.t}`);
    const vals = rows.map((r) => r.t.match(/([\d,.]+)\s*[kMG]?o\/s/)).filter(Boolean);
    assert(rows[0].n === "jellyfin", `première application : ${rows[0].n}`);
    assert(vals.length >= 3, "débits des applications absents");
    assert(!(await page.$('#fl-peers [data-id="voisins"], #fl-peers [data-id="autre"]')), "pastille « Parle avec » pour un pair qui n'est pas une machine");
    const tiles = (await texts(page, "#fl-tiles"))[0];
    assert(tiles.includes("Non attribué"), `tuiles du NAS sans « Non attribué » : ${tiles}`);
    await openFocus(page, "homelab");
    rows = await appRows(page);
    const graf = row(rows, "grafana");
    assert(graf && graf.t.includes("destinataire non mesuré"), `grafana : ${graf && graf.t}`);
    await openFocus(page, "clawhost");
    assert((await texts(page, "#fl-apps"))[0].includes("applications non mesurées : seuls ses échanges avec les autres serveurs sont visibles"), "clawhost : phrase des applications non mesurées absente");
    await openFocus(page, "internet");
    const it = (await texts(page, "#fl-tiles"))[0];
    assert(it.includes("Fibre utilisée par les serveurs") && it.includes("≈"), `tuiles d'Internet : ${it}`);
    assert(!(await page.isVisible("#fl-apps")), "« Ses applications » affiché pour Internet");
  });

  await check("jeu « sature » : clawhost injoignable, nom hostile inerte dans le focus NAS", async () => {
    await goto(page, "/?demo=sature#flows/clawhost");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, "clawhost");
    await page.waitForFunction(() => document.querySelector("#fl-focus").textContent.includes("injoignable"), null, { timeout: 5000 });
    await openFocus(page, "nas");
    await page.waitForSelector("#fl-apps li", { timeout: 5000 });
    assert((await texts(page, "#fl-apps"))[0].includes('a<b>&"c'), "nom à caractères spéciaux absent de #fl-apps");
    assert(!(await page.$("#fl-apps b")), "un nom d'application a été lu comme du HTML");
    const t = (await texts(page, "#fl-tiles"))[0];
    assert(/saturé/.test(t) && !/≈\s*\d+ %/.test(t), `tuile du port du NAS (mesuré, saturé) : ${t}`);
    const claw = (await texts(page, '#fl-peers [data-id="clawhost"]'))[0] || "";
    assert(claw && !/o\/s/.test(claw), `pastille d'une machine injoignable avec un débit : ${claw}`);
    await openFocus(page, "clawhost");
    await page.waitForFunction(() => FLOW_CIRCUIT.stats().subs.clawhost === "injoignable", null, { timeout: 5000 });
    const ct = await page.evaluate(() => document.querySelector("#fl-tiles").textContent);
    assert(!/\d/.test(ct), `fiche de clawhost injoignable avec un chiffre : ${ct}`);
    await page.waitForTimeout(800);
    await shot(page, "sature-focus-clawhost");
  });

  await check("focus : serveur injoignable avec des applications dans la carte, et carte en attente", async () => {
    await goto(page, "/?demo=calme#flows/nas");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, "nas");
    await withMap(page, "fm.nodes.nas.up = false;");
    let apps = (await texts(page, "#fl-apps"))[0];
    assert(apps.includes("machine injoignable : applications non relevées"), `NAS injoignable : ${apps}`);
    assert(!/Mo\/s|ko\/s|au repos|jellyfin/.test(apps), `NAS injoignable, applications encore listées : ${apps}`);
    await restoreMap(page);
    await withMap(page, "fm.waiting = true; fm.apps.forEach((a) => { if (a.host === 'nas') { a.state = 'idle'; a.rate = 0; a.out = 0; } });");
    await page.waitForTimeout(300);
    apps = (await texts(page, "#fl-apps"))[0];
    const peers = (await texts(page, "#fl-peers"))[0] || "";
    assert(!/au repos|o\/s/.test(apps), `carte en attente, applications : ${apps}`);
    assert(!/o\/s/.test(peers), `carte en attente, « Parle avec » : ${peers}`);
    await assertWaitingOnce(page, true);
    await restoreMap(page);
  });

  await check("fibre sans test de débit : « pas de test de débit récent », aucun pourcentage de fibre", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    // la carte que rend flowmap sans test de débit : fibre sans capacité ni charge. Le panneau ne montre que 3 ports : on retire
    // ceux du homelab et de clawhost pour que la ligne de la fibre (sans charge, donc en dernier) paraisse.
    await withMap(page, "Object.assign(fm.ports.fibre, { cap_rx: null, cap_tx: null, load: null, state: null }); delete fm.ports.homelab; delete fm.ports.clawhost;");
    const links = await texts(page, "#fl-links li"), hud = (await texts(page, "#fl-hud"))[0];
    const fib = links.find((t) => t.startsWith("Fibre")) || "";
    assert(fib.includes("pas de test de débit récent") && !/\d+\s*%/.test(fib), `ligne de la fibre : ${fib}`);
    assert(/Fibre utilisée par les serveurs/.test(hud) && !/Fibre utilisée par les serveurs[^%]*%/.test(hud), `bandeau : pourcentage de fibre sans test de débit : ${hud}`);
    await restoreMap(page);
  });

  await check("canevas : « au repos » réservé aux serveurs mesurés, « ≈ » sur un nœud estimé, injoignable sans chiffre", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    // Home Assistant sans aucun flux vu (débit 0, non estimé) ; clawhost mesuré à 0 : seul lui peut être « au repos »
    await withMap(page, `fm.flows = fm.flows.filter((f) => !f.path.includes("ha") && !f.path.includes("clawhost"));
      fm.tracks.forEach((t) => { if ([t.a, t.b].includes("ha") || [t.a, t.b].includes("clawhost")) { t.strands = []; t.ab = t.ba = t.rate = 0; t.est = false; } });
      Object.assign(fm.nodes.ha, { rate: 0, est: false });
      Object.assign(fm.ports.clawhost, { rx: 0, tx: 0, load: 0, state: "ok", top: null }); Object.assign(fm.nodes.clawhost, { rate: 0, est: false });`);
    await page.waitForFunction(() => /au repos/.test(FLOW_CIRCUIT.stats().subs.clawhost || ""), null, { timeout: 8000 });
    const subs = (await stats(page)).subs, servers = ["homelab", "nas", "clawhost"];
    assert(Object.keys(subs).length === CALME.nodes, `sous-titres : ${Object.keys(subs).length} nœuds au lieu de ${CALME.nodes} (${CALME.machines} machines, ${CALME.islets} îlots)`);
    for (const [id, t] of Object.entries(subs)) assert(servers.includes(id) || !/au repos/.test(t || ""), `« ${id} » porte « au repos » : ${t}`);
    assert(!/au repos/.test(subs.ha || ""), `Home Assistant sans flux : ${subs.ha}`);
    const est = await page.evaluate(() => Object.keys(FLOW_CIRCUIT.M.nodes).filter((id) => { const n = FLOW_CIRCUIT.M.nodes[id]; return n.est && n.up !== false && n.rate > 0; }));
    assert(est.length && est.every((id) => (subs[id] || "").includes("≈")), `nœud estimé sans « ≈ » : ${est.map((id) => id + "=" + subs[id]).join(", ")}`);
    await restoreMap(page);
    await goto(page, "/?demo=sature#flows");
    await flowsReady(page);
    await page.waitForFunction(() => FLOW_CIRCUIT.stats().subs.clawhost === "injoignable", null, { timeout: 8000 });
    const s2 = (await stats(page)).subs;
    for (const [id, t] of Object.entries(s2)) assert(servers.includes(id) || !/au repos/.test(t || ""), `sature : « ${id} » porte « au repos » : ${t}`);
  });

  await check("barres de la vue d'ensemble : triées et chiffrées sur ce qui quitte la machine", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    const b = await page.evaluate(() => {
      const fm = flowsData(), M = FLOW_CIRCUIT.M, val = (a) => (typeof a.out === "number" ? a.out : a.rate);
      return { immich: M.apps["nas:immich"].rate, out: fm.apps.find((a) => a.id === "nas:immich").out,
        sorted: ["homelab", "nas"].every((h) => M.bars[h].every((a, i, l) => !i || l[i - 1].rate >= a.rate)),
        same: Object.values(M.apps).every((a) => a.rate == null || a.rate === val(fm.apps.find((x) => x.id === a.id))) };
    });
    assert(b.immich === b.out && b.immich === 300000, `immich : barre à ${b.immich}, sortie ${b.out}`);
    assert(b.sorted && b.same, "barres non triées sur la valeur du panneau");
  });

  await check("clic sur une machine dans le canevas : son focus s'ouvre", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await page.waitForFunction(() => FLOW_CIRCUIT.stats().at.nas, null, { timeout: 5000 });
    const at = (await stats(page)).at.nas, r = await page.$eval("#fl-stage canvas", (c) => { const b = c.getBoundingClientRect(); return { l: b.left, t: b.top }; });
    await page.mouse.move(r.l + at[0], r.t + at[1]);
    await page.waitForTimeout(200);
    const at2 = (await stats(page)).at.nas;   // la caméra suit un peu la souris : on vise le point recalculé
    await page.mouse.click(r.l + at2[0], r.t + at2[1]);
    await focusIs(page, "nas");
    assert((await hash(page)) === "#flows/nas", `adresse après le clic : ${await hash(page)}`);
  });

  /* ---- relevés qui changent à chaque fois, comme sur un vrai réseau : l'écran doit garder son plan ----
     Deux cartes alternent : le jeu d'exemple, et une copie où, dans chaque paire de voisins du classement, le second passe
     juste devant le premier (leur moyenne garde l'ordre). L'horloge de la vue (CX.now) est avancée de 2 s par relevé, la
     cadence du serveur. `read` (exécutée dans la page) lit l'état après chaque relevé, une fois dessiné. */
  const churn = (page, n, read) => page.evaluate(async ([n, src]) => {
    const A = FLOW_DEMO, B = JSON.parse(JSON.stringify(A)), readState = new Function("return (" + src + ")")();
    const cross = (list, get, set) => {
      const l = list.slice().sort((x, y) => get(y) - get(x));
      for (let i = 0; i + 1 < l.length; i += 2) { const lo = get(l[i + 1]); if (lo > 0) { set(l[i], lo * 0.8); set(l[i + 1], lo * 1.1); } }
    };
    cross(B.flows.filter((f) => f.rate > 0), (f) => f.rate, (f, v) => { const k = v / f.rate; f.rate = v; f.ab *= k; f.ba *= k; });
    for (const h of ["homelab", "nas"]) {
      cross(B.apps.filter((a) => a.host === h && (typeof a.out === "number" ? a.out : a.rate) > 0), (a) => (typeof a.out === "number" ? a.out : a.rate),
        (a, v) => { if (typeof a.out === "number") { a.rate = (a.rate || 0) - a.out + v; a.out = v; } else a.rate = v; });
    }
    cross(B.rank, (r) => r.rate, (r, v) => { r.rate = v; });
    B.rank.sort((x, y) => y.rate - x.rate || (x.id < y.id ? -1 : 1));           // le serveur envoie toujours son classement trié
    // appareils et îlots : un appareil sur deux change de présence, un sur trois n'échange plus rien, les autres débits sont divisés par deux
    (B.devices || []).forEach((d, i) => {
      if (i % 2) d.present = !d.present;
      if (i % 3 === 0) d.links = [];
      for (const l of d.links || []) { l.ab = Math.round(l.ab / 2); l.ba = Math.round(l.ba / 2); l.rate = l.ab + l.ba; }
      d.rate = (d.links || []).reduce((a, l) => a + l.rate, 0);
    });
    for (const id in B.nodes) {
      if (!/^lan[1-6]$/.test(id)) continue;
      const ds = (B.devices || []).filter((d) => d.islet === id);
      B.nodes[id].present = ds.filter((d) => d.present).length; B.nodes[id].rate = ds.reduce((a, d) => a + d.rate, 0);
    }
    let t = CX.now ? CX.now() : performance.now() / 1000;
    const real = CX.now, frame = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))), out = [];
    CX.now = () => t;
    try {
      for (let i = 0; i < n; i++) { t += 2; FLOW_DEMO = i % 2 ? A : B; renderFlows(false); await frame(); out.push(readState()); }
    } finally { FLOW_DEMO = A; CX.now = real; renderFlows(false); }
    return out;
  }, [n, read.toString()]);
  const changes = (list) => list.filter((x, i) => i && x !== list[i - 1]).length;

  await check("classement calme (CX.steady) : bruit sans effet, changement durable suivi, entrant en place, absent gardé", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    const r = await page.evaluate(() => {
      const run = (seq, o) => { const st = CX.steadyState(); return seq.map(([t, items]) => CX.steady(st, Object.entries(items).map(([key, rate]) => ({ key, rate })), t, o).join(",")); };
      const noise = [], lasting = [], hold = [];
      for (let i = 0; i < 20; i++) noise.push([i * 2, i % 2 ? { a: 50000, b: 70000 } : { a: 100000, b: 60000 }]);       // b passe devant un relevé sur deux
      for (let i = 0; i < 15; i++) lasting.push([i * 2, i < 3 ? { a: 100000, b: 60000 } : { a: 100000, b: 500000 }]);  // b passe devant pour de bon
      for (let i = 0; i < 16; i++) hold.push([i * 2, i >= 2 ? { a: 100000, c: 20000 } : { a: 100000, b: 60000, c: 20000 }]);   // b disparaît à t = 4
      return {
        first: run([[0, { x: 5, y: 900000, z: 40000 }]])[0],
        noise: run(noise), lasting: run(lasting),
        // liste pleine (3 places) : un entrant nettement plus fort que le plus faible prend sa place, les autres ne bougent pas
        enter: run([[0, { a: 100000, b: 20000, c: 60000 }], [2, { a: 100000, b: 20000, c: 60000, d: 70000 }]], { max: 3 }),
        weak: run([[0, { a: 100000, b: 20000, c: 60000 }], [2, { a: 100000, b: 20000, c: 60000, d: 25000 }]], { max: 3 }),
        hold: run(hold, { hold: 20 }), drop: run(hold),
      };
    });
    assert(r.first === "y,z,x", `premier classement : ${r.first}`);
    assert(r.noise.every((o) => o === "a,b"), `bruit : l'ordre a changé (${[...new Set(r.noise)].join(" / ")})`);
    assert(r.lasting[2] === "a,b" && r.lasting[14] === "b,a", `changement durable non suivi : ${r.lasting.join(" / ")}`);
    assert(r.lasting.filter((o, i) => i && o !== r.lasting[i - 1]).length === 1, `changement durable : plus d'un mouvement (${r.lasting.join(" / ")})`);
    assert(r.lasting.indexOf("b,a") <= 8, `changement durable suivi trop tard : relevé ${r.lasting.indexOf("b,a")}`);
    assert(r.enter[0] === "a,c,b" && r.enter[1] === "a,c,d", `entrant fort : ${r.enter.join(" / ")}`);
    assert(r.weak[1] === "a,c,b", `entrant à peine plus fort que le dernier : ${r.weak.join(" / ")}`);
    // b, absent à partir de t = 4 (vu pour la dernière fois à t = 2), garde sa place 20 s puis part ; il ne glisse pas entre-temps
    assert(r.hold[2] === "a,b,c" && r.hold[10] === "a,b,c" && r.hold[11] === "a,c", `absent gardé 20 s puis retiré : ${r.hold.join(" / ")}`);
    assert(r.drop[1] === "a,b,c" && r.drop[2] === "a,c", `sans garde, un absent part tout de suite : ${r.drop.join(" / ")}`);
  });

  /* les six îlots du jeu « calme », dans l'ordre de leurs emplacements */
  const ISLETS6 = ["lan1", "lan2", "lan3", "lan4", "lan5", "lan6"];
  /* voisinage fixe du homelab et du NAS (CX.neigh, câblage réel : le switch au fond, Home Assistant devant) */
  const NEAR = { homelab: ["internet", "box", "switch", "vps", "mobile", "nas", "clawhost", "ha"], nas: ["internet", "box", "switch", "homelab", "clawhost", "ha"] };
  await check("relevés changeants : le focus garde ses pairs à leur place et ses barres dans l'ordre", async () => {
    for (const id of ["homelab", "nas"]) {
      await goto(page, `/?demo=calme#flows/${id}`);
      await flowsReady(page);
      await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
      await focusIs(page, id);
      await page.waitForTimeout(1500);                          // fin du zoom d'entrée
      const snaps = await churn(page, 10, () => {
        const s = FLOW_CIRCUIT.stats(), M = FLOW_CIRCUIT.M, isl = s.rooms;
        return { rows: s.rows.join(" "), at: Object.keys(s.at).sort().map((k) => `${k}:${Math.round(s.at[k][0])},${Math.round(s.at[k][1])}`).join(" "),
          apps: [...document.querySelectorAll("#fl-apps .fl-an")].map((e) => e.textContent).join(" "),
          peers: [...document.querySelectorAll("#fl-peers [data-id]")].map((e) => e.dataset.id).join(" "),
          rooms: isl.join(" "), present: isl.map((k) => M.nodes[k].present + ":" + M.nodes[k].rate).join(","),
          labels: isl.map((k) => (s.labels[k] ? `${k}:${Math.round(s.labels[k][0])},${Math.round(s.labels[k][1])}` : k + ":?")).join(" ") };
      });
      const col = (k) => snaps.map((s) => s[k]);
      if (id === "homelab") assert(snaps[0].rows.split(" ").length === 8, `le focus du homelab n'a pas 8 barres : ${snaps[0].rows}`);
      assert(changes(col("present")) > 0, `focus ${id} : le jeu de relevés ne fait pas varier la présence ni le débit des îlots`);
      assert(changes(col("at")) === 0, `focus ${id} : les pairs changent de place d'un relevé à l'autre : ${[...new Set(col("at"))].join(" / ")}`);
      assert(changes(col("rows")) === 0, `focus ${id} : les barres changent d'ordre ${changes(col("rows"))} fois en 10 relevés : ${[...new Set(col("rows"))].join(" / ")}`);
      assert(changes(col("peers")) === 0, `focus ${id} : « Parle avec » change ${changes(col("peers"))} fois en 10 relevés : ${[...new Set(col("peers"))].join(" / ")}`);
      assert(changes(col("apps")) === 0, `focus ${id} : « Ses applications » change d'ordre ${changes(col("apps"))} fois en 10 relevés : ${[...new Set(col("apps"))].join(" / ")}`);
      // les six îlots forment le troisième groupe, dans l'ordre de leurs numéros ; ni eux ni leurs étiquettes ne bougent
      assert(changes(col("rooms")) === 0 && snaps[0].rooms === ISLETS6.join(" "), `focus ${id} : îlots dessinés ${[...new Set(col("rooms"))].join(" / ")}`);
      assert(changes(col("labels")) === 0 && !snaps[0].labels.includes("?"), `focus ${id} : étiquettes des îlots ${[...new Set(col("labels"))].join(" / ")}`);
      // tout le voisinage est là, qu'il y ait un échange ou non, et chaque voisin est cliquable
      const peers = snaps[0].peers.split(" "), at = snaps[0].at;
      for (const p of NEAR[id].concat(ISLETS6)) {
        assert(peers.includes(p), `focus ${id} : « Parle avec » sans ${p} : ${snaps[0].peers}`);
        assert(at.includes(p + ":"), `focus ${id} : voisin ${p} absent de la scène : ${at}`);
      }
      // place fixe donnée par le numéro : lan4 reste à la quatrième place quand il ne reste que quatre îlots (ou deux)
      const where = () => page.evaluate(() => { const a = FLOW_CIRCUIT.stats().at; return Object.fromEntries(Object.keys(a).map((k) => [k, a[k].map(Math.round).join(",")])); });
      const full = await where();
      for (const gone of [["lan5", "lan6"], ["lan1", "lan2", "lan5", "lan6"]]) {
        await withMap(page, `const g = ${JSON.stringify(gone)}; for (const k of g) delete fm.nodes[k];
          fm.tracks = fm.tracks.filter((t) => !g.includes(t.a) && !g.includes(t.b)); fm.flows = fm.flows.filter((f) => !f.path.some((p) => g.includes(p)));
          fm.devices = fm.devices.filter((d) => !g.includes(d.islet));`);
        await page.waitForTimeout(1200);
        const s = await stats(page), now = await where(), left = ISLETS6.filter((k) => !gone.includes(k));
        assert(s.rooms.join(" ") === left.join(" "), `focus ${id} sans ${gone} : îlots dessinés ${s.rooms}`);
        const moved = Object.keys(now).filter((k) => now[k] !== full[k]);
        assert(!moved.length, `focus ${id} sans ${gone} : ${moved.map((k) => `${k} ${full[k]} -> ${now[k]}`).join(", ")} ont changé de place`);
        await restoreMap(page);
      }
      if (id === "homelab") await shot(page, "focus-homelab-1500");
    }
  });

  await check("relevés changeants : vue d'ensemble, barres des serveurs et « Les plus bavardes » sans va-et-vient", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await page.waitForSelector("#fl-rank li", { timeout: 5000 });
    const snaps = await churn(page, 10, () => {
      const b = FLOW_CIRCUIT.stats().bars;
      return { bars: ["homelab", "nas"].map((h) => (b[h] || []).join(",")).join(" / "), rank: [...document.querySelectorAll("#fl-rank li")].map((li) => li.dataset.k).join(" ") };
    });
    const col = (k) => snaps.map((s) => s[k]);
    assert(snaps[0].rank.split(" ").length === 6, `« Les plus bavardes » n'a pas 6 lignes : ${snaps[0].rank}`);
    assert(changes(col("bars")) === 0, `les barres changent d'ordre ${changes(col("bars"))} fois en 10 relevés : ${[...new Set(col("bars"))].join(" | ")}`);
    assert(changes(col("rank")) === 0, `« Les plus bavardes » change d'ordre ${changes(col("rank"))} fois en 10 relevés : ${[...new Set(col("rank"))].join(" | ")}`);
  });

  /* ---- îlots de la vue d'ensemble : pièces et familles d'appareils ---- */
  const ISLETS = ["lan1", "lan2", "lan3", "lan4", "lan5", "lan6"];
  /* étiquettes de la vue d'ensemble qui se recouvrent, deux à deux (rectangles de stats().labels, en pixels du canevas) */
  const overlaps = (labels) => {
    const ids = Object.keys(labels), out = [];
    for (let i = 0; i < ids.length; i++) for (let j = i + 1; j < ids.length; j++) {
      const [ax, ay, aw, ah] = labels[ids[i]], [bx, by, bw, bh] = labels[ids[j]];
      if (ax < bx + bw && bx < ax + aw && ay < by + bh && by < ay + ah) out.push(`${ids[i]} / ${ids[j]}`);
    }
    return out;
  };
  for (const width of [1500, 1280]) {
    const p2 = await openPage({ width, height: 900 });
    await check(`six îlots (${width} px) : chacun à son emplacement, aucune étiquette n'en recouvre une autre`, async () => {
      await goto(p2, "/?demo=calme#flows");
      await flowsReady(p2);
      await p2.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
      await p2.waitForFunction(() => (FLOW_CIRCUIT.stats().rooms || []).length === 6, null, { timeout: 5000 });
      await p2.waitForTimeout(1500);
      const s = await stats(p2);
      assert(s.rooms.join(" ") === ISLETS.join(" "), `stats().rooms = ${s.rooms}`);
      assert(Object.keys(s.labels).length === CALME.nodes, `stats().labels : ${Object.keys(s.labels).length} étiquettes au lieu de ${CALME.nodes}`);
      const bad = overlaps(s.labels);
      assert(!bad.length, `étiquettes qui se recouvrent : ${bad.join(", ")}`);
      // emplacements lus de gauche à droite ; toutes les étiquettes tiennent dans la scène
      const cv = await p2.$eval("#fl-stage canvas", (c) => { const b = c.getBoundingClientRect(); return [b.width, b.height]; });
      const xs = ISLETS.map((id) => s.at[id][0]);
      assert(xs.every((x, i) => !i || x > xs[i - 1]), `îlots non rangés de gauche à droite : ${xs.map(Math.round)}`);
      for (const id of Object.keys(s.labels)) {
        const [x, y, w, h] = s.labels[id];
        assert(x >= 0 && y >= 0 && x + w <= cv[0] && y + h <= cv[1], `étiquette de ${id} hors de la scène : ${[x, y, w, h].map(Math.round)}`);
      }
      // étiquette d'un îlot : « présents/total », puis son débit s'il échange avec un serveur (« ≈ » seulement si estimé)
      assert(/^4\/4 présents · [\d,]+ [kM]o\/s$/.test(s.subs.lan1), `Bureau (mesuré) : ${s.subs.lan1}`);
      assert(s.subs.lan2 === "0/3 présents", `Chambre (éteinte) : ${s.subs.lan2}`);
      assert(/^10\/11 présents · ≈ [\d,]+ Mo\/s$/.test(s.subs.lan4), `Salon (estimé) : ${s.subs.lan4}`);
      assert(s.subs.lan5 === "3/4 présents", `Maison connectée (sans échange) : ${s.subs.lan5}`);
      assert(!ISLETS.some((id) => /au repos|0 o\/s/.test(s.subs[id])), `un îlot dit « au repos » ou « 0 o/s » : ${ISLETS.map((id) => s.subs[id]).join(" | ")}`);
      await shot(p2, `ensemble-${width}`);
    });
    await p2.context().close();
  }

  // une machine et un îlot ne portent jamais le même nom : les téléphones joints par Tailscale sont « Mobiles (Tailscale) »,
  // la famille d'appareils du réseau local garde « Mobiles »
  await check("aucun libellé en double parmi les nœuds de la vue d'ensemble (jeu « calme »)", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await page.waitForFunction(() => (FLOW_CIRCUIT.stats().rooms || []).length === 6, null, { timeout: 5000 });
    const r = await page.evaluate(() => ({ scene: Object.keys(FLOW_CIRCUIT.stats().labels).map((id) => FLOW_CIRCUIT.M.nodes[id].label),
      boutons: [...document.querySelectorAll("#fl-nodes button[data-id]")].map((b) => b.textContent.trim()) }));
    const doubles = (l) => [...new Set(l.filter((x, i) => l.indexOf(x) !== i))];
    assert(r.scene.length === CALME.nodes && r.boutons.length === CALME.nodes, `${r.scene.length} étiquettes et ${r.boutons.length} boutons au lieu de ${CALME.nodes}`);
    assert(!doubles(r.scene).length, `étiquettes de la scène en double : ${doubles(r.scene).join(", ")}`);
    assert(!doubles(r.boutons).length, `boutons de « Ouvrir » en double : ${doubles(r.boutons).join(", ")}`);
    assert(r.scene.includes("Mobiles (Tailscale)") && r.scene.includes("Mobiles"), `libellés de la scène : ${r.scene.join(" | ")}`);
  });

  await check("relevés changeants : les îlots et leurs appareils ne changent pas de place", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await page.waitForFunction(() => (FLOW_CIRCUIT.stats().rooms || []).length === 6, null, { timeout: 5000 });
    const snaps = await churn(page, 10, () => {
      const s = FLOW_CIRCUIT.stats(), M = FLOW_CIRCUIT.M, isl = s.rooms;
      return { rooms: isl.join(" "), at: isl.map((k) => `${k}:${Math.round(s.at[k][0])},${Math.round(s.at[k][1])}`).join(" "),
        devs: isl.map((k) => k + "=" + M.nodes[k].devs.map((d) => d.id).join(",")).join(" "),
        present: isl.map((k) => M.nodes[k].present).join(","), subs: isl.map((k) => s.subs[k]).join(" | "),
        labels: isl.map((k) => `${Math.round(s.labels[k][0] + s.labels[k][2] / 2)},${Math.round(s.labels[k][1])}`).join(" ") };
    });
    const col = (k) => snaps.map((s) => s[k]);
    assert(changes(col("present")) > 0 && changes(col("subs")) > 0, "le jeu de relevés ne fait pas varier la présence ni le débit des îlots");
    assert(changes(col("rooms")) === 0 && snaps[0].rooms === ISLETS.join(" "), `les îlots dessinés changent : ${[...new Set(col("rooms"))].join(" / ")}`);
    assert(changes(col("at")) === 0 && snaps[0].at === snaps[snaps.length - 1].at, `les îlots changent de place : ${[...new Set(col("at"))].join(" / ")}`);
    assert(changes(col("labels")) === 0, `les étiquettes des îlots changent de place : ${[...new Set(col("labels"))].join(" / ")}`);
    assert(changes(col("devs")) === 0, "les appareils d'un îlot changent de rang d'un relevé à l'autre");
  });

  await check("jeu « sature » : trois îlots dont « Sans pièce », noms hostiles inertes", async () => {
    await goto(page, "/?demo=sature#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await page.waitForFunction(() => (FLOW_CIRCUIT.stats().rooms || []).length === 3, null, { timeout: 5000 });
    await page.waitForSelector("#fl-rank li", { timeout: 5000 });
    const s = await stats(page);
    assert(s.rooms.join(" ") === "lan1 lan2 lan3" && s.tracks === SATURE.tracks, `îlots ${s.rooms}, ${s.tracks} pistes au lieu de ${SATURE.tracks}`);
    assert(!overlaps(s.labels).length, `étiquettes qui se recouvrent : ${overlaps(s.labels).join(", ")}`);
    const btn = await page.$$eval("#fl-nodes button[data-id]", (els) => els.map((b) => ({ id: b.dataset.id, t: b.textContent,
      kids: [...b.children].map((c) => c.tagName + ":" + c.textContent).join(",") })));
    assert(btn.length === SATURE.nodes, `#fl-nodes : ${btn.length} boutons au lieu de ${SATURE.nodes} (${SATURE.machines} machines, ${SATURE.islets} îlots)`);
    const b1 = btn.find((b) => b.id === "lan1"), b3 = btn.find((b) => b.id === "lan3");
    assert(b1 && b1.t === 'a<b>&"c', `bouton de la pièce au nom hostile : ${b1 && b1.t}`);
    assert(b3 && b3.t === "Sans pièce" && btn[btn.length - 1].id === "lan3", `dernier îlot : ${b3 && b3.t}`);
    assert(btn.every((b) => b.kids === "I:"), `un libellé a créé un élément : ${btn.map((b) => b.kids).join(" | ")}`);
    // jellyfin parle à la pièce au nom hostile : le classement l'écrit tel quel
    const rank = await texts(page, "#fl-rank li");
    assert(rank.some((t) => t.includes('NAS Unraid → a<b>&"c · Média')), `classement sans le libellé de la pièce : ${rank.join(" / ")}`);
    // ni le nom de la pièce (a<b>&"c) ni celui de l'appareil (<i>x</i>) n'ont créé d'élément <b> ou <i>
    const made = await page.evaluate(() => ({ i: [...document.querySelectorAll("#fl-rail i, #fl-hud i")].filter((e) => e.textContent.trim() === "x").length,
      b: [...document.querySelectorAll("#fl-rail b, #fl-hud b")].filter((e) => e.textContent.trim() === '&"c').length,
      inner: document.querySelectorAll("#fl-rank small b, #fl-rank small i, #fl-nodes b, #fl-nodes i i").length }));
    assert(made.i === 0 && made.b === 0 && made.inner === 0, `un nom hostile a été lu comme du HTML : ${JSON.stringify(made)}`);
    assert(s.subs.lan3 === "4/5 présents", `« Sans pièce » : ${s.subs.lan3}`);
    await page.waitForTimeout(1500);
    await shot(page, "sature-ensemble-1500");
  });

  await check(`carte sans îlot (registre vide) : ${CALME.machines} machines, « en attente de mesures », aucune erreur ; carte abîmée sans erreur`, async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    // ce que rend le serveur pour un registre vide et aucune mesure : les machines, les pistes du squelette, aucun appareil
    await withMap(page, `for (const id of Object.keys(fm.nodes)) if (/^lan/.test(id)) delete fm.nodes[id];
      fm.tracks = fm.tracks.filter((t) => !/^lan/.test(t.b)); fm.tracks.forEach((t) => { t.strands = []; t.ab = t.ba = t.rate = 0; });
      fm.flows = []; fm.rank = []; fm.apps = []; fm.protos = []; fm.devices = []; fm.present = 0; fm.waiting = true;`);
    await page.waitForFunction(() => FLOW_CIRCUIT.stats().rooms.length === 0, null, { timeout: 5000 });
    await page.waitForTimeout(600);
    const s = await stats(page);
    assert(s.tracks === CALME.fixed && Object.keys(s.labels).length === CALME.machines && Object.keys(s.at).length === CALME.machines,
      `sans îlot : ${s.tracks} pistes, ${Object.keys(s.labels).length} étiquettes, ${Object.keys(s.at).length} points cliquables`);
    assert((await page.$$("#fl-nodes button[data-id]")).length === CALME.machines, `#fl-nodes : ${CALME.machines} boutons attendus sans îlot`);
    const hud = (await texts(page, "#fl-hud"))[0];
    assert(hud.includes("en attente de mesures") && !/Appareils présents|Débit total/.test(hud), `bandeau : ${hud}`);
    await assertWaitingOnce(page, true);
    await shot(page, "sans-ilot-1500");
    // la même carte donnée directement au moteur, puis des cartes abîmées : le dessin continue, sans erreur
    const r = await page.evaluate(async () => {
      const frame = () => new Promise((ok) => requestAnimationFrame(() => requestAnimationFrame(ok))), out = [];
      const vide = JSON.parse(JSON.stringify(flowsData()));
      for (const fm of [vide, { nodes: { lan1: { kind: "islet", label: 5, present: "x", total: null }, lan2: null, lan3: "x", lan9: { kind: "islet", label: "hors liste" } },
        devices: [null, 3, { id: "x", islet: "lan1" }, { islet: "lan1", icon: 7, links: "y" }, { id: "z", islet: "lan9" }], tracks: "x" },
        { nodes: "x", devices: "y" }, { devices: [{ id: "seul", islet: "lan4", present: true }] }]) {
        FLOW_CIRCUIT.setData(fm); await frame();
        const st = FLOW_CIRCUIT.stats(); out.push(st.rooms.join(",") + "|" + Object.keys(st.labels).length);
      }
      return { out, failed: !!FLOW_CIRCUIT.failed };
    });
    assert(!r.failed, "le dessin a levé une erreur sur une carte abîmée");
    const m = CALME.machines;
    assert(r.out[0] === `|${m}`, `carte sans îlot donnée au moteur : ${r.out[0]}`);
    assert(r.out[1] === `lan1|${m + 1}`, `carte abîmée : seul l'îlot lan1 (un dictionnaire, identifiant connu) est dessiné : ${r.out[1]}`);
    assert(r.out[2] === `|${m}` && r.out[3] === `|${m}`, `cartes abîmées : ${r.out.slice(2).join(" ; ")}`);
    await restoreMap(page);
  });

  // dans un focus, un clic sur un îlot fait la même chose que dans la vue d'ensemble (même adresse #flows/lanN)
  await check("clic sur un îlot dans le canevas (vue d'ensemble, puis focus du homelab) : survol, puis le focus de la pièce s'ouvre", async () => {
    for (const [from, isl] of [["", "lan4"], ["/homelab", "lan5"]]) {
      await goto(page, "/?demo=calme#flows" + from);
      await flowsReady(page);
      await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
      if (from) { await focusIs(page, "homelab"); await page.waitForTimeout(1500); }
      await page.waitForFunction((k) => FLOW_CIRCUIT.stats().at[k], isl, { timeout: 5000 });
      const at = (await stats(page)).at[isl], r = await page.$eval("#fl-stage canvas", (c) => { const b = c.getBoundingClientRect(); return { l: b.left, t: b.top }; });
      await page.mouse.move(r.l + at[0], r.t + at[1]);
      await page.waitForTimeout(200);
      const s2 = await stats(page);                              // la caméra suit un peu la souris : on vise le point recalculé
      assert(s2.hover === isl, `survol de l'îlot ${isl}${from ? " dans le focus" : ""} : stats().hover = ${s2.hover}`);
      await page.mouse.click(r.l + s2.at[isl][0], r.t + s2.at[isl][1]);
      await focusIs(page, isl);
      assert((await hash(page)) === "#flows/" + isl, `adresse après le clic${from ? " dans le focus" : ""} : ${await hash(page)}`);
      assert(await page.isVisible("#fl-stage"), `clic sur ${isl} : la scène n'est plus affichée`);
    }
  });

  await check("« Les plus bavardes » : destinataire îlot (libellé de la carte) ou « autre destination »", async () => {
    await goto(page, "/?demo=calme#flows");
    await flowsReady(page);
    await page.waitForSelector("#fl-rank li", { timeout: 10000 });
    const r = await page.evaluate(() => {
      const fm = JSON.parse(JSON.stringify(flowsData())), sub = (i) => document.querySelectorAll("#fl-rank li small")[i].textContent;
      const ilot = sub(0);
      fm.rank[0].b = "autre"; fm.nodes.lan4.label = "<u>Salon</u>"; flowsRail(fm);
      const out = { ilot, autre: sub(0), hostile: [...document.querySelectorAll("#fl-rank li small")].map((e) => e.textContent).join(" / "),
        tags: document.querySelectorAll("#fl-rank u u, #fl-rank small u, #fl-nodes u").length };
      flowsRail(flowsData());
      return out;
    });
    assert(r.ilot === "NAS Unraid → Salon · SMB", `destinataire îlot : ${r.ilot}`);
    assert(r.autre === "NAS Unraid → autre destination · SMB", `destinataire « autre » : ${r.autre}`);
    assert(r.hostile.includes("<u>Salon</u>") && r.tags === 0, `libellé d'îlot lu comme du HTML : ${r.hostile}`);
  });

  /* ---- îlots parmi les pairs d'une machine (focus du homelab ou du NAS) ---- */
  for (const width of [1500, 1280, 1000]) {
    const p2 = await openPage({ width, height: 900 });
    await check(`focus Homelab avec six îlots (${width} px) : aucune étiquette de pair n'en recouvre une autre`, async () => {
      await goto(p2, "/?demo=calme#flows/homelab");
      await flowsReady(p2);
      await p2.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
      await focusIs(p2, "homelab");
      await p2.waitForFunction(() => (FLOW_CIRCUIT.stats().rooms || []).length === 6, null, { timeout: 5000 });
      await p2.waitForTimeout(1500);                          // fin du zoom d'entrée
      const s = await stats(p2);
      // une étiquette par pair (les 6 machines voisines du homelab, les 6 îlots) et celle de la machine ouverte
      const want = ["homelab"].concat(NEAR.homelab, ISLETS6);
      assert(want.every((k) => s.labels[k]) && Object.keys(s.labels).length === want.length,
        `stats().labels du focus : ${Object.keys(s.labels).join(" ")} (attendu ${want.join(" ")})`);
      const bad = overlaps(s.labels);
      assert(!bad.length, `étiquettes qui se recouvrent : ${bad.join(", ")}`);
      const cv = await p2.$eval("#fl-stage canvas", (c) => { const b = c.getBoundingClientRect(); return [b.width, b.height]; });
      for (const id of Object.keys(s.labels)) {
        const [x, y, w, h] = s.labels[id];
        assert(x >= 0 && y >= 0 && x + w <= cv[0] && y + h <= cv[1], `étiquette de ${id} hors de la scène : ${[x, y, w, h].map(Math.round)}`);
      }
      // la place d'un îlot suit son numéro (de gauche à droite)
      const xs = ISLETS6.map((k) => s.at[k][0]);
      assert(xs.every((x, i) => !i || x > xs[i - 1]), `îlots non rangés dans l'ordre de leurs numéros : ${xs.map(Math.round)}`);
      // aucun îlot ne dit « au repos » ni « 0 o/s ». Sur la scène, le focus n'écrit que le nom d'un îlot (aucune seconde
      // ligne) ; dans « Parle avec », un îlot qui échange porte son débit, un îlot calme aucun chiffre
      assert(ISLETS6.every((k) => Object.hasOwn(s.subs, k) && s.subs[k] === null), `seconde ligne sous un îlot du focus : ${ISLETS6.map((k) => s.subs[k]).join(" | ")}`);
      const chips = await texts(p2, "#fl-peers [data-id^='lan']");
      assert(chips.length === 6 && chips.some((t) => /[\d,]+ [kMG]?o\/s$/.test(t)) && !chips.some((t) => /au repos|(^|[^\d,])0 o\/s/.test(t)),
        `« Parle avec », îlots : ${chips.join(" | ")}`);
      const [sw, iw] = await p2.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
      assert(sw <= iw, `scrollWidth ${sw} > innerWidth ${iw}`);
      await shot(p2, `focus-homelab-ilots-${width}`);
    });
    await p2.context().close();
  }

  /* bouts de brin d'un focus : avec huit lignes (le plafond) vers un même pair, chaque brin aboutit sur ce pair. Un îlot : à
     moins d'une demi-largeur de sa dalle ; une machine : plus près d'elle que de tout autre pair. Deux cas : un îlot du
     homelab (emplacements au pas de 1,04 case), et le homelab dans le focus du NAS (machines de devant resserrées).
     La carte est donnée au moteur par FLOW_CIRCUIT.setData (et gardée comme jeu d'exemple pour les rendus suivants). */
  await check("focus : huit lignes vers un même pair, chaque brin aboutit sur lui (îlot du homelab, homelab dans le focus du NAS)", async () => {
    // chemin physique de chaque ligne (câblage réel) : le Bureau (lan1) est sur le Wi-Fi de la box, le homelab sur le switch
    const PATHS = { "homelab>lan1": ["homelab", "switch", "box", "lan1"], "nas>homelab": ["nas", "box", "switch", "homelab"] };
    for (const [id, to] of [["homelab", "lan1"], ["nas", "homelab"]]) {
      await goto(page, "/?demo=calme#flows");
      await flowsReady(page);
      await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
      await page.evaluate(([id, to, path]) => {
        const fm = JSON.parse(JSON.stringify(FLOW_DEMO)), protos = ["smb", "https", "ssh", "tailscale", "media", "dns", "tcp", "nfs"];
        fm.flows = fm.flows.filter((f) => !f.path.includes(id));     // seules lignes de la machine : les huit vers `to`
        fm.apps = fm.apps.filter((a) => a.host !== id);
        protos.forEach((proto, i) => {
          const rate = (8 - i) * 100000;
          fm.flows.push({ a: id, b: to, ab: rate * 0.75, ba: rate * 0.25, rate, est: false, app: null, host: null, id: `h:${id}>${to}:${proto}`, kind: "hote", path, proto });
        });
        window.__flSaved = FLOW_DEMO; FLOW_DEMO = fm; FLOW_CIRCUIT.setData(fm);
      }, [id, to, PATHS[`${id}>${to}`]]);
      await openFocus(page, id);
      await page.waitForTimeout(1800);                          // fin du zoom d'entrée et des glissements
      const s = await stats(page), t = s.tips || { ends: [], peers: {} }, mine = t.ends.filter((e) => e[0] === to);
      assert(s.rows.length === 8 && mine.length === 8, `focus ${id} : ${s.rows.length} lignes, ${mine.length} brins vers ${to} (8 attendus)`);
      if (id === "nas") assert(s.rooms.length === 6, `focus du NAS : ${s.rooms.length} îlots (6 attendus : machines de devant resserrées)`);
      const far = [];
      for (const [pid, x, y] of t.ends) {
        const own = t.peers[pid], d = own ? Math.hypot(x - own[0], y - own[1]) : Infinity;
        if (/^lan[1-6]$/.test(pid)) { if (!(d < t.slab)) far.push(`${pid} à ${d.toFixed(2)} case (dalle : ± ${(t.slab || 0).toFixed(2)})`); continue; }
        for (const q in t.peers) {
          const dq = Math.hypot(x - t.peers[q][0], y - t.peers[q][1]);
          if (q !== pid && !(d < dq)) far.push(`${pid} à ${d.toFixed(2)} case, ${q} à ${dq.toFixed(2)}`);
        }
      }
      assert(!far.length, `focus ${id} : brins qui n'aboutissent pas sur leur pair : ${far.join(" ; ")}`);
      await shot(page, `focus-${id}-8-lignes`);
      await restoreMap(page);
    }
  });

  await check("Parle avec : les îlots après les machines, les calmes en retrait", async () => {
    /* pastilles de « Parle avec » : identifiant, texte, classe de retrait, titre, éléments enfants ; débit attendu de chaque
       îlot avec la machine ouverte (somme de leurs flux, estimée si l'un l'est) et pairs vifs de la scène */
    const read = (id) => page.evaluate((id) => {
      const exp = {};
      for (const f of flowsData().flows) {
        const isl = f.path.find((p) => /^lan[1-6]$/.test(p));
        if (!isl || !f.path.includes(id)) continue;
        const e = exp[isl] || (exp[isl] = { rate: 0, est: false }); e.rate += f.rate; e.est = e.est || !!f.est;
      }
      return { exp, live: Object.keys(FLOW_CIRCUIT.FM.live), pills: [...document.querySelectorAll("#fl-peers [data-id]")].map((b) => ({ id: b.dataset.id,
        t: b.textContent.replace(/\s+/g, " ").trim(), quiet: b.classList.contains("fl-quiet"), title: b.getAttribute("title"), kids: [...b.children].map((c) => c.tagName).join(",") })) };
    }, id);
    for (const id of ["homelab", "nas"]) {
      await goto(page, `/?demo=calme#flows/${id}`);
      await flowsReady(page);
      await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
      await focusIs(page, id);
      await page.waitForTimeout(600);
      const r = await read(id), ids = r.pills.map((p) => p.id), isl = ids.filter((p) => /^lan/.test(p));
      // les machines d'abord, puis les îlots dans l'ordre de leurs numéros
      assert(isl.join(" ") === ISLETS6.join(" ") && ids.slice(ids.length - 6).join(" ") === ISLETS6.join(" "), `focus ${id} : ordre de « Parle avec » ${ids.join(" ")}`);
      for (const p of r.pills.filter((x) => /^lan/.test(x.id))) {
        const e = r.exp[p.id] || { rate: 0, est: false }, quiet = e.rate < 300;
        assert(!/au repos|0 o\/s/.test(p.t), `focus ${id} : pastille ${p.id} « ${p.t} »`);
        if (quiet) {
          assert(p.quiet && p.title === "aucun échange en ce moment" && p.kids === "I", `focus ${id} : îlot ${p.id} sans échange, pastille « ${p.t} » (classe ${p.quiet}, titre ${p.title}, ${p.kids})`);
          assert(!r.live.includes(p.id), `focus ${id} : îlot ${p.id} sans échange compté vif sur la scène`);
        } else {
          assert(!p.quiet && !p.title && p.kids === "I,B" && /[kM]o\/s$/.test(p.t) && p.t.includes("≈") === e.est,
            `focus ${id} : îlot ${p.id} qui échange (${e.est ? "estimé" : "mesuré"}), pastille « ${p.t} » (classe ${p.quiet}, titre ${p.title}, ${p.kids})`);
          assert(r.live.includes(p.id), `focus ${id} : îlot ${p.id} qui échange, en retrait sur la scène`);
        }
      }
      assert(Object.keys(r.exp).some((k) => r.exp[k].rate >= 300) && ISLETS6.some((k) => !(r.exp[k] && r.exp[k].rate >= 300)), `focus ${id} : le jeu n'a pas d'îlot vif et d'îlot calme`);
    }
    // nom de pièce hostile (jeu « sature ») : écrit tel quel, sans créer d'élément ; un îlot calme garde son titre
    await goto(page, "/?demo=sature#flows/nas");
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, "nas");
    await page.waitForTimeout(600);
    const s = await read("nas"), h = s.pills.find((p) => p.id === "lan1"), sp = s.pills.find((p) => p.id === "lan3");
    assert(h && h.t.startsWith('a<b>&"c ≈ ') && h.kids === "I,B", `pastille de la pièce au nom hostile : ${h && h.t} (${h && h.kids})`);
    assert(sp && sp.t === "Sans pièce" && sp.quiet && sp.title === "aucun échange en ce moment", `pastille « Sans pièce » : ${sp && sp.t}`);
    // une pastille d'îlot ouvre ce que la vue d'ensemble ouvre pour lui : le focus de la pièce
    await page.click('#fl-peers [data-id="lan2"]');
    await focusIs(page, "lan2");
    assert((await hash(page)) === "#flows/lan2", `adresse après la pastille : ${await hash(page)}`);
  });

  await check("« Parle avec », Échap (et seulement lui), « ← Vue d'ensemble »", async () => {
    await goto(page, "/?demo=calme#flows/nas");
    await flowsReady(page);
    await focusIs(page, "nas");
    await page.click('#fl-peers [data-id="homelab"]');
    await focusIs(page, "homelab");
    assert((await hash(page)) === "#flows/homelab", `adresse ${await hash(page)}`);
    await page.evaluate(() => chToggle(true));                 // l'assistant ouvert garde la touche
    await page.keyboard.press("Escape");
    await page.waitForTimeout(300);
    assert((await hash(page)) === "#flows/homelab" && !(await page.evaluate(() => CH.open)), "Échap a fermé le focus au lieu de l'assistant");
    await page.locator("#fl-stage canvas").click({ position: { x: 5, y: 5 } });   // le focus clavier quitte le bouton de l'assistant
    await page.keyboard.press("Escape");
    await focusIs(page, null);
    assert((await hash(page)) === "#flows", `adresse après Échap : ${await hash(page)}`);
    assert(await page.isVisible("#fl-rank"), "#fl-rank caché après Échap");
    assert(!(await page.isVisible("#fl-focus")), "#fl-focus visible après Échap");
    await page.keyboard.press("Escape");
    assert((await hash(page)) === "#flows", "Échap dans la vue d'ensemble change l'adresse");
    await openFocus(page, "nas");
    await page.click("#fl-back");
    await focusIs(page, null);
    assert((await hash(page)) === "#flows" && (await page.isVisible("#fl-rank")), "#fl-back ne ramène pas à la vue d'ensemble");
    assert(!(await page.isVisible("#fl-back")), "#fl-back visible dans la vue d'ensemble");
    assert((await texts(page, "#fl-hint"))[0] === "Clique une machine ou une pièce pour l'ouvrir", "#fl-hint non rétabli");
    await page.click('#fl-nodes button[data-id="lan1"]');
    await focusIs(page, "lan1");
    assert((await hash(page)) === "#flows/lan1" && await page.isVisible("#fl-back"), "le bouton de l'îlot n'ouvre pas le focus de la pièce");
    await page.keyboard.press("Escape");
    await focusIs(page, null);
    assert((await hash(page)) === "#flows", "Échap ne referme pas le focus de la pièce");
    await page.click('#fl-nodes button[data-id="lan1"]');
    await focusIs(page, "lan1");
    await page.click("#fl-back");
    await focusIs(page, null);
    assert((await hash(page)) === "#flows", "« ← Vue d'ensemble » ne referme pas le focus de la pièce");
    await page.evaluate(() => { location.hash = "#machines"; });
    await page.waitForSelector("#v-machines.active", { timeout: 5000 });
    await page.keyboard.press("Escape");
    assert((await hash(page)) === "#machines", "Échap hors de Flux live change l'adresse");
  });

  await check("« Aller plus loin » : liens par machine, fiche de la machine", async () => {
    await goto(page, "/?demo=calme#flows/nas");
    await flowsReady(page);
    await focusIs(page, "nas");
    const hrefs = () => page.$$eval("#fl-more a", (els) => els.map((a) => a.getAttribute("href")));
    let h = await hrefs();
    for (const x of ["#machines", "#containers", "#vulns", "#ports", "#planning", "#storage", "#backups"]) assert(h.includes(x), `NAS sans lien ${x} : ${h}`);
    const missing = await page.evaluate(() => Object.values(FLOW_MORE).flat().map((x) => x[1]).filter((v) => !VIEWS.some((w) => w[0] === v)));
    assert(!missing.length, `cibles absentes de VIEWS : ${missing}`);
    await openFocus(page, "box"); h = await hrefs();
    const twice = await page.evaluate(() => { const m = CX.focusModel(FLOW_CIRCUIT.M, "box"); return m.left.filter((x) => m.right.includes(x)); });
    assert(!twice.length, `pair placé des deux côtés du routeur : ${twice}`);
    assert(h.includes("#lan") && h.includes("#network"), `routeur : ${h}`);
    await openFocus(page, "internet"); h = await hrefs();
    assert(h.includes("#egress"), `Internet : ${h}`);
    await openFocus(page, "nas");
    await page.click('#fl-more a[href="#machines"]');
    await page.waitForSelector("#v-machines.active", { timeout: 5000 });
    assert((await page.evaluate(() => UI.machHost)) === "nas", "la fiche ouverte n'est pas celle du NAS");
  });

  await check("adresses chargées directement : focus, réseau local, topo, inconnue", async () => {
    for (const [id, label] of [["homelab", "Homelab"], ["nas", "NAS Unraid"], ["clawhost", "clawhost"], ["ha", "Home Assistant"], ["switch", "Switch"], ["repeater", "Répéteur"]]) {
      await goto(page, `/?demo=calme#flows/${id}`);
      await flowsReady(page);
      await focusIs(page, id);
      await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
      assert((await texts(page, "#fl-focus"))[0].includes(label), `focus ${id} sans « ${label} »`);
    }
    // ancien lien du schéma « Réseau local » (retiré) : vue d'ensemble, l'adresse redevient « #flows », chargée directement
    // comme depuis un focus ouvert ; un identifiant d'îlot de la carte ouvre son focus
    await goto(page, "/?demo=calme#flows/lan");
    await flowsReady(page);
    await page.waitForFunction(() => location.hash === "#flows", null, { timeout: 5000 });
    assert((await stats(page)).focus === null && await page.isVisible("#fl-rank") && await page.isVisible("#fl-stage") && !(await page.isVisible("#fl-back"))
      && (await texts(page, "#fl-hint"))[0] === "Clique une machine ou une pièce pour l'ouvrir", "#flows/lan n'affiche pas la vue d'ensemble");
    await openFocus(page, "nas");
    await page.evaluate(() => { location.hash = "#flows/lan"; });
    await focusIs(page, null);
    await page.waitForFunction(() => location.hash === "#flows", null, { timeout: 5000 });
    assert(await page.isVisible("#fl-rank") && !(await page.isVisible("#fl-focus")), "#flows/lan depuis le focus du NAS : pas la vue d'ensemble");
    for (const a of ["lan3", "lan6"]) {
      await goto(page, `/?demo=calme#flows/${a}`);
      await flowsReady(page);
      await focusIs(page, a);
      assert(await page.isVisible("#fl-stage"), `#flows/${a} n'ouvre pas le focus de la pièce`);
    }
    for (const a of ["topo", "inconnu", "lan7", "lan0", "lan12", "lan1x"]) {
      await goto(page, `/?demo=calme#flows/${a}`);
      await flowsReady(page);
      await page.waitForTimeout(500);
      assert((await stats(page)).focus === null, `#flows/${a} ouvre un focus`);
      assert(await page.isVisible("#fl-rank") && await page.isVisible("#fl-stage"), `#flows/${a} n'affiche pas la vue d'ensemble`);
    }
  });

  await check("accueil : boutons « NAS » et « Homelab » vers leur focus", async () => {
    for (const [txt, id] of [["NAS", "nas"], ["Homelab", "homelab"]]) {
      await goto(page, "/#today");
      const a = page.locator(".td-flux-btns a", { hasText: new RegExp(`^${txt}$`) });
      assert((await a.count()) === 1, `bouton « ${txt} » absent de la carte d'accueil`);
      assert((await a.getAttribute("href")) === `#flows/${id}`, `bouton « ${txt} » : ${await a.getAttribute("href")}`);
      await a.click();
      await flowsReady(page);
      await focusIs(page, id);
    }
    assert(!(await page.$(".td-flux-btns a:text('Galaxie')")), "un bouton « Galaxie » reste sur l'accueil");
  });
  await page.context().close();

  /* ---- focus sur une pièce : ses objets, leurs fils vers le point d'accès, ses câbles, sa fiche ---- */
  /* note de la fiche d'une pièce : un câble au moins n'est pas mesuré (NOTE), ou tous le sont (NOTE_MESURE : le seul câble de
     la pièce est un port du switch, son non attribué tient lieu du fil fantôme) */
  const NOTE = "Les débits précédés de « ≈ » sont estimés. Ce que ces appareils envoient directement vers Internet par un chemin non mesuré n'est pas compté : ça passe par le routeur, sans traverser tes serveurs. Les requêtes DNS ne sont pas réparties par appareil.";
  const NOTE_MESURE = "Les débits précédés de « ≈ » sont estimés. Le câble de cette pièce est mesuré par le switch : ce que ces appareils échangent sans passer par tes serveurs (Internet, par exemple) est compté dans son « non attribué ». Les requêtes DNS ne sont pas réparties par appareil.";
  const GHOST = "direct vers Internet · non mesuré";
  const ZERO = /(^|[^\d,])0 o\/s|au repos/;                     // jamais « au repos » ni « 0 o/s » pour un appareil ou une pièce
  /* une pièce ouverte par son adresse, une fois le zoom d'entrée fini */
  const openRoom = async (page, url, isl) => {
    await goto(page, url);
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, isl);
    await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
    await page.waitForTimeout(1500);
  };
  /* étiquettes et pastille de la scène : aucune ne recouvre une autre, toutes tiennent dans le canevas */
  const roomLabels = async (page, s) => {
    const bad = overlaps(s.labels);
    assert(!bad.length, `étiquettes qui se recouvrent : ${bad.join(", ")}`);
    const cv = await page.$eval("#fl-stage canvas", (c) => { const b = c.getBoundingClientRect(); return [b.width, b.height]; });
    for (const id of Object.keys(s.labels)) {
      const [x, y, w, h] = s.labels[id];
      assert(x >= 0 && y >= 0 && x + w <= cv[0] && y + h <= cv[1], `étiquette de ${id} hors de la scène : ${[x, y, w, h].map(Math.round)}`);
    }
  };
  for (const width of [1500, 1280, 800]) {
    const p2 = await openPage({ width, height: 900 });
    await check(`focus pièce (${width} px) : clic sur l'îlot, adresse #flows/lan4, appareils, trois états, fil fantôme, fiche`, async () => {
      await goto(p2, "/?demo=calme#flows");
      await flowsReady(p2);
      await p2.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
      await p2.waitForFunction(() => FLOW_CIRCUIT.stats().at.lan4, null, { timeout: 5000 });
      const r = await p2.$eval("#fl-stage canvas", (c) => { const b = c.getBoundingClientRect(); return { l: b.left, t: b.top }; });
      const a0 = (await stats(p2)).at.lan4;
      await p2.mouse.move(r.l + a0[0], r.t + a0[1]);
      await p2.waitForTimeout(200);
      const a1 = (await stats(p2)).at.lan4;                  // la caméra suit un peu la souris : on vise le point recalculé
      await p2.mouse.click(r.l + a1[0], r.t + a1[1]);
      await focusIs(p2, "lan4");
      assert((await hash(p2)) === "#flows/lan4", `adresse après le clic : ${await hash(p2)}`);
      await p2.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
      await p2.mouse.move(5, 5);
      await p2.waitForTimeout(1500);
      const s = await stats(p2), l2 = s.slots.map((k) => s.subs[k] || "");
      // le Salon : 11 appareils, dont 3 prises et 2 ampoules regroupées : 8 objets
      assert(s.slots.length === 8 && s.rows.length === 0, `objets dessinés : ${s.slots.join(" ")}`);
      assert(l2.some((t) => t.includes("rien vers les serveurs")), `aucun objet « rien vers les serveurs » : ${l2.join(" | ")}`);
      assert(l2.some((t) => /hors ligne$/.test(t)), `aucun objet « hors ligne » : ${l2.join(" | ")}`);
      assert(l2.some((t) => /≈ [\d,]+ [kMG]?o\/s$/.test(t)) && l2.some((t) => /· [\d,]+ [kMG]?o\/s$/.test(t)), `débits estimé et mesuré absents : ${l2.join(" | ")}`);
      assert(!l2.some((t) => ZERO.test(t)), `un objet dit « au repos » ou « 0 o/s » : ${l2.join(" | ")}`);
      assert(s.slots.filter((k) => k.startsWith("d:")).every((k) => /^(Wi-Fi( [^·]+)?|filaire) · /.test(s.subs[k])), `liaison absente d'un appareil : ${l2.join(" | ")}`);
      assert(/^10\/11 présents · ≈ [\d,]+ Mo\/s$/.test(s.subs.lan4 || ""), `étiquette de la pièce : ${s.subs.lan4}`);
      // point d'accès Wi-Fi : mot sur la seconde ligne d'un seul appareil, jamais sur un groupe
      const ids = await p2.evaluate(() => Object.fromEntries(FLOW_CIRCUIT.M.nodes.lan4.devs.map((d) => [d.name, d.id])));
      const sub = (nom) => s.subs["d:" + ids[nom]] || "";
      assert(sub("Ordinateur portable").startsWith("Wi-Fi répéteur · "), `seconde ligne de l'ordinateur portable : ${sub("Ordinateur portable")}`);
      assert(sub("Enceinte").startsWith("Wi-Fi box · "), `seconde ligne de l'enceinte : ${sub("Enceinte")}`);
      assert(sub("Tablette").startsWith("Wi-Fi · "), `seconde ligne de la tablette (point d'accès à confirmer, rien d'écrit) : ${sub("Tablette")}`);
      assert(!/box|répéteur/i.test(s.subs["g:plug"] || "") && !/box|répéteur/i.test(s.subs["g:bulb"] || ""), `groupes : ${s.subs["g:plug"]} | ${s.subs["g:bulb"]}`);
      const tuile = await p2.$$eval("#fl-tiles .fl-tile", (els) => els.map((e) => [...e.querySelectorAll("small, .fl-tv")].map((x) => x.textContent.trim())));
      const fw = tuile.find((t) => t[0] === "Filaire / Wi-Fi") || [];
      assert(fw[1] === "2 / 9" && fw[2] === "Box 3 · Répéteur 5 · 1 à confirmer", `tuile « Filaire / Wi-Fi » : ${fw.join(" | ")}`);
      const lignes = await p2.$$eval("#fl-devs li", (els) => els.map((li) => [li.querySelector(".fl-nm b").textContent, li.querySelector(".fl-nm small").textContent]));
      const lig = (nom) => (lignes.find((x) => x[0] === nom) || [])[1] || "";
      assert(lig("Tablette").includes("point d'accès à confirmer"), `ligne « Tablette » : ${lig("Tablette")}`);
      assert(lig("Ordinateur portable").startsWith("Wi-Fi répéteur") && !lig("Ordinateur portable").includes("à confirmer"), `ligne « Ordinateur portable » : ${lig("Ordinateur portable")}`);
      // fil fantôme : le Salon n'a que des câbles non mesurés (Wi-Fi de la box, Wi-Fi du répéteur) ; ses câbles, seuls cliquables
      assert(s.subs.direct === GHOST && s.labels.direct, `pastille du fil fantôme : ${s.subs.direct}`);
      assert(Object.keys(s.at).sort().join(" ") === "box repeater", `points cliquables : ${Object.keys(s.at).join(" ")}`);
      await roomLabels(p2, s);
      // la fiche de la pièce
      const txt = (await texts(p2, "#fl-focus"))[0];
      for (const m of ["Salon", "Appareils présents", "10/11", "Débit avec les serveurs", "Filaire / Wi-Fi", "Temps de réponse moyen", NOTE, "Appareils", "Parle avec",
        "Aller plus loin", "Réseau local", "rien vers les serveurs", "hors ligne"]) assert(txt.includes(m), `fiche sans « ${m} » : ${txt}`);
      assert(/≈ [\d,]+ [kMG]?o\/s/.test(txt) && !ZERO.test(txt) && !/NaN|null|undefined/.test(txt), `fiche : ${txt}`);
      assert((await texts(p2, "#fl-fhead h3"))[0] === "Salon", "titre de la fiche");
      const more = await p2.$$eval("#fl-more a", (els) => els.map((a) => a.textContent.replace(/\s+/g, " ").trim() + "=" + a.getAttribute("href")));
      assert(more.join() === "Réseau local→=#lan", `« Aller plus loin » : ${more}`);
      const peers = await p2.$$eval("#fl-peers [data-id]", (els) => els.map((b) => b.dataset.id));
      assert(peers.join(" ") === "homelab nas", `« Parle avec » : ${peers}`);
      assert(!(await p2.isVisible("#fl-apps-box")), "« Ses applications » affiché pour une pièce");
      const [sw, iw] = await p2.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
      assert(sw <= iw, `scrollWidth ${sw} > innerWidth ${iw}`);
      await shot(p2, `piece-salon-${width}`);
    });
    await p2.context().close();
  }

  /* ---- une pièce reçoit ses câbles (lot B) : port du switch, Wi-Fi de la box, Wi-Fi du répéteur, chacun avec son texte ---- */
  page = await openPage();
  /* tuiles d'une fiche : [titre, valeur, sous-ligne] */
  const tileRows = (page) => page.$$eval("#fl-tiles .fl-tile", (els) => els.map((e) => [...e.querySelectorAll("small, .fl-tv")].map((x) => x.textContent.trim())));
  const tileOf = (tiles, title) => (tiles.find((x) => x[0] === title) || [])[1];
  await check("focus pièce par câble : la Salle de cinéma reçoit le port 8, le Wi-Fi de la box et celui du répéteur, chacun avec son texte ; fil fantôme seulement si un câble n'est pas mesuré", async () => {
    await openRoom(page, "/?demo=calme#flows/lan3", "lan3");
    assert((await texts(page, "#fl-fhead h3"))[0] === "Salle de cinéma", `titre de la fiche : ${(await texts(page, "#fl-fhead h3"))[0]}`);
    let s = await stats(page);
    const port8 = await page.evaluate(() => CX.Iso.cableText(FLOW_CIRCUIT.M.edges["switch-lan3"]));
    assert(Object.keys(s.at).sort().join(" ") === "box repeater switch", `arrivées (cliquables) : ${Object.keys(s.at).join(" ")}`);
    assert(/^port 8 · reçu .+ · émis .+/.test(port8) && s.subs.switch === port8, `arrivée du switch : « ${s.subs.switch} » (câble : « ${port8} »)`);
    assert(s.subs.box === "Wi-Fi de la box · non mesuré", `arrivée de la box : « ${s.subs.box} »`);
    assert(s.subs.repeater === "Wi-Fi du répéteur · non mesuré", `arrivée du répéteur : « ${s.subs.repeater} »`);
    assert(s.subs.direct === GHOST && s.labels.direct, `Wi-Fi non mesuré : fil fantôme « ${s.subs.direct} »`);
    let tiles = await tileRows(page);
    assert(tileOf(tiles, "Switch") === port8 && tileOf(tiles, "Routeur") === "Wi-Fi de la box · non mesuré"
      && tileOf(tiles, "Répéteur") === "Wi-Fi du répéteur · non mesuré", `tuiles des câbles : ${tiles.map((x) => x.join(" = ")).join(" | ")}`);
    let txt = (await texts(page, "#fl-focus"))[0];
    assert(txt.includes(NOTE) && !txt.includes(NOTE_MESURE), `note de la fiche : ${txt}`);
    const peers = await page.$$eval("#fl-peers [data-id]", (els) => els.map((b) => b.dataset.id));
    assert(peers.join(" ") === "homelab nas", `« Parle avec » : les machines qui lui parlent (${peers.join(" ")})`);
    await roomLabels(page, s);
    // tous ses câbles mesurés (les deux Wi-Fi retirés : il reste le port 8) : plus de fil fantôme, son non attribué en tient lieu
    await withMap(page, `fm.tracks = fm.tracks.filter((t) => t.id !== "box-lan3" && t.id !== "repeater-lan3");`);
    await page.waitForTimeout(800);
    s = await stats(page);
    assert(s.focus === "lan3" && Object.keys(s.at).join(" ") === "switch", `arrivées sans les Wi-Fi : ${Object.keys(s.at).join(" ")}`);
    assert(!("direct" in s.subs) && !s.labels.direct, `câble mesuré : fil fantôme « ${s.subs.direct} » encore dessiné`);
    tiles = await tileRows(page);
    txt = (await texts(page, "#fl-focus"))[0];
    assert(tileOf(tiles, "Switch") === port8 && !tileOf(tiles, "Routeur") && !tileOf(tiles, "Répéteur") && txt.includes(NOTE_MESURE) && !txt.includes(NOTE),
      `fiche, câble mesuré : ${txt}`);
    await roomLabels(page, s);
    await shot(page, "piece-cinema-mesuree");
    await restoreMap(page);
    // le Salon : Wi-Fi de la box et Wi-Fi du répéteur, non mesurés ; les Mobiles : un seul câble, « chemin à confirmer »
    for (const [isl, want] of [["lan4", { box: "Wi-Fi de la box · non mesuré", repeater: "Wi-Fi du répéteur · non mesuré" }], ["lan6", { box: "chemin à confirmer" }]]) {
      await page.evaluate((k) => setFlowFocus(k), isl);
      await focusIs(page, isl);
      await page.waitForTimeout(1500);
      s = await stats(page);
      assert(Object.keys(s.at).sort().join(" ") === Object.keys(want).sort().join(" "), `${isl} : arrivées ${Object.keys(s.at).join(" ")}`);
      for (const k in want) assert(s.subs[k] === want[k], `${isl}, arrivée ${k} : « ${s.subs[k]} » (attendu « ${want[k]} »)`);
      assert(s.subs.direct === GHOST, `${isl} : fil fantôme absent`);
      tiles = await tileRows(page);
      for (const k in want) assert(tiles.some((x) => x[1] === want[k]), `${isl} : tuile « ${want[k]} » absente (${tiles.map((x) => x.join(" = ")).join(" | ")})`);
      await roomLabels(page, s);
    }
    // une arrivée se clique comme un pair : le switch de la Salle de cinéma ouvre son focus
    await page.evaluate(() => setFlowFocus("lan3"));
    await focusIs(page, "lan3");
    await page.waitForTimeout(1500);
    const r = await page.$eval("#fl-stage canvas", (c) => { const b = c.getBoundingClientRect(); return { l: b.left, t: b.top }; });
    const a0 = (await stats(page)).at.switch;
    await page.mouse.move(r.l + a0[0], r.t + a0[1]);
    await page.waitForTimeout(200);
    const a1 = (await stats(page)).at.switch;
    await page.mouse.click(r.l + a1[0], r.t + a1[1]);
    await focusIs(page, "switch");
    assert((await hash(page)) === "#flows/switch", `adresse après le clic sur l'arrivée du switch : ${await hash(page)}`);
  });
  await page.context().close();

  for (const width of [1500, 1280]) {
    const p2 = await openPage({ width, height: 900 });
    await check(`focus Switch, Répéteur et Salle de cinéma à trois câbles (${width} px) : aucune étiquette n'en recouvre une autre`, async () => {
      for (const [id, name] of [["switch", "focus-switch"], ["repeater", "focus-repeater"], ["lan3", "piece-cinema"]]) {
        await goto(p2, `/?demo=calme#flows/${id}`);
        await flowsReady(p2);
        await p2.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
        await focusIs(p2, id);
        await p2.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
        await p2.mouse.move(5, 5);
        await p2.waitForTimeout(1500);
        const s = await stats(p2);
        assert(Object.keys(s.labels).length >= 3, `focus ${id} : ${Object.keys(s.labels).length} étiquettes`);
        await roomLabels(p2, s);
        const [sw, iw] = await p2.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
        assert(sw <= iw, `focus ${id} : scrollWidth ${sw} > innerWidth ${iw}`);
        await shot(p2, `${name}-${width}`);
      }
    });
    await p2.context().close();
  }

  page = await openPage();
  await check("pièce de plus de 8 appareils : « Prises ×3 » et « Ampoules ×2 », liste complète dans la fiche", async () => {
    await openRoom(page, "/?demo=calme#flows/lan4", "lan4");
    const s = await stats(page);
    assert(s.slots.includes("g:plug") && s.slots.includes("g:bulb") && s.slots.length <= 8, `objets : ${s.slots.join(" ")}`);
    const objs = await page.evaluate(() => CX.roomSlots(FLOW_CIRCUIT.M.nodes.lan4.devs, CX.steadyState(), 0).map((o) => [o.key, o.label, o.n, o.present].join("/")));
    assert(objs.includes("g:plug/Prises ×3/3/3") && objs.includes("g:bulb/Ampoules ×2/2/2"), `groupes : ${objs.join(" | ")}`);
    assert(s.subs["g:plug"] === "3/3 présents · rien vers les serveurs", `groupe de prises : ${s.subs["g:plug"]}`);
    const rows = await page.$$eval("#fl-devs li", (els) => els.map((li) => ({ n: li.querySelector(".fl-nm b").textContent, t: li.textContent.replace(/\s+/g, " ").trim(), off: li.classList.contains("fl-off") })));
    const names = await page.evaluate(() => FLOW_CIRCUIT.M.nodes.lan4.devs.map((d) => d.name));
    assert(rows.length === 11 && rows.map((x) => x.n).join(" | ") === names.join(" | "), `liste de la fiche (attendu, dans l'ordre : ${names.join(" | ")}) : ${rows.map((x) => x.t).join(" | ")}`);
    const off = rows.filter((r) => r.off);
    assert(off.length === 1 && off[0].t.includes("Console") && off[0].t.includes("hors ligne"), `lignes estompées : ${off.map((r) => r.t).join(" | ")}`);
    assert(!rows.some((r) => ZERO.test(r.t)), "une ligne d'appareil dit « au repos » ou « 0 o/s »");
  });

  await check("CX.roomSlots : 8 appareils sans regroupement, 9 avec ; plus de 8 objets : huit gardés, à place tenue", async () => {
    const r = await page.evaluate(() => {
      const dev = (id, icon, o = {}) => ({ id, name: o.name || id, icon, present: o.present ?? true, rate: o.rate ?? 0, est: !!o.est, links: o.links || [] });
      const eight = [dev("a", "plug"), dev("b", "plug"), dev("c", "tv", { rate: 5000, est: true, links: [{ host: "nas", proto: "media", rate: 4000 }, { host: "homelab", proto: "https", rate: 1000 }] }),
        dev("d", "bulb"), dev("e", "phone", { present: false }), dev("f", "pc"), dev("g", "speaker"), dev("h", "laptop")];
      const nine = eight.concat([dev("i", "plug")]), odd = nine.concat([dev("j", "robot"), dev("k", "robot")]);
      // onze icônes différentes : onze objets ; le troisième est hors ligne
      const icons = ["tv", "pc", "laptop", "tablet", "phone", "watch", "speaker", "camera", "printer", "bulb", "thermo"];
      const many = icons.map((ic, i) => dev("m" + i, ic, { name: "Objet " + String.fromCharCode(65 + i), present: i !== 2 }));
      const st = CX.steadyState(), runs = [];
      for (let k = 0; k < 12; k++) runs.push(CX.roomSlots(many.map((d, i) => ({ ...d, rate: (k % 2 ? i + 1 : 11 - i) * 1000 })), st, k * 2).map((o) => o.key).join(","));
      const keys = (l) => l.map((o) => o.key).join(",");
      return { s8: keys(CX.roomSlots(eight, CX.steadyState(), 0)), s9: CX.roomSlots(nine, CX.steadyState(), 0).map((o) => [o.key, o.label, o.n, o.present, o.rate, o.est, o.proto].join("/")),
        odd: CX.roomSlots(odd, CX.steadyState(), 0).map((o) => o.label), zero: keys(CX.roomSlots(many, CX.steadyState(), 0)), runs,
        states: [CX.devState(dev("x", "tv", { present: false, rate: 5 })), CX.devState(dev("y", "tv")), CX.devState(dev("z", "tv", { rate: 10 }))] };
    });
    assert(r.s8 === "d:a,d:b,d:c,d:d,d:e,d:f,d:g,d:h", `8 appareils : ${r.s8}`);
    assert(r.s9.join(" | ") === "d:c/c/1/1/5000/true/media | d:d/d/1/1/0/false/ | d:e/e/1/0/0/false/ | d:f/f/1/1/0/false/ | d:g/g/1/1/0/false/ | d:h/h/1/1/0/false/ | g:plug/Prises ×3/3/3/0/false/",
      `9 appareils : ${r.s9.join(" | ")}`);
    assert(r.odd.includes("Appareils ×2"), `icône sans pluriel connu : ${r.odd.join(" | ")}`);
    assert(r.zero === "d:m0,d:m1,d:m3,d:m4,d:m5,d:m6,d:m7,d:m8", `onze objets au repos : les présents d'abord (${r.zero})`);
    assert(r.runs.every((x) => x === r.runs[0]) && r.runs[0].split(",").length === 8, `onze objets, débits qui oscillent : ${[...new Set(r.runs)].join(" / ")}`);
    assert(r.states.join(" ") === "off quiet rate", `CX.devState : ${r.states}`);
  });

  await check("CX.ISLETS : liste figée, que la page ne peut pas modifier", async () => {
    const r = await page.evaluate(() => {
      const before = CX.ISLETS.slice();
      let threw = false;
      try { CX.ISLETS.push("lan7"); } catch (e) { threw = e instanceof TypeError; }
      try { CX.ISLETS[0] = "lan9"; } catch (e) { /* tableau figé, mode strict : erreur aussi */ }
      const list = CX.ISLETS.join(" "), frozen = Object.isFrozen(CX.ISLETS);
      if (!frozen) CX.ISLETS.splice(0, CX.ISLETS.length, ...before);   // liste modifiable : la page est remise en état pour la suite
      return { frozen, threw, list };
    });
    assert(r.frozen && r.threw && r.list === "lan1 lan2 lan3 lan4 lan5 lan6", `CX.ISLETS : figée ${r.frozen}, ajout refusé ${r.threw}, liste après essai « ${r.list} »`);
  });

  await check("relevés changeants : dans une pièce ouverte, aucun objet ne change de place et aucun groupe ne se défait", async () => {
    await openRoom(page, "/?demo=calme#flows/lan4", "lan4");
    const snaps = await churn(page, 10, () => {
      // l'étiquette d'un objet est calée à gauche sur son trait : son coin haut gauche ne bouge pas (sa largeur suit le texte)
      const s = FLOW_CIRCUIT.stats(), c = (k) => (s.labels[k] ? `${Math.round(s.labels[k][0])},${Math.round(s.labels[k][1])}` : "?");
      return { slots: s.slots.join(" "), subs: s.slots.map((k) => s.subs[k]).join(" | "), labels: s.slots.map(c).join(" "),
        at: Object.keys(s.at).sort().map((k) => `${k}:${Math.round(s.at[k][0])},${Math.round(s.at[k][1])}`).join(" "),
        rows: [...document.querySelectorAll("#fl-devs li")].map((li) => li.dataset.k).join(" ") };
    });
    const col = (k) => snaps.map((x) => x[k]);
    assert(changes(col("subs")) > 0, "le jeu de relevés ne fait varier ni la présence ni le débit des appareils");
    assert(changes(col("slots")) === 0 && snaps[0].slots.includes("g:plug") && snaps[0].slots.includes("g:bulb"), `objets : ${[...new Set(col("slots"))].join(" / ")}`);
    assert(changes(col("labels")) === 0 && !snaps[0].labels.includes("?"), `étiquettes des objets : ${[...new Set(col("labels"))].join(" / ")}`);
    assert(changes(col("at")) === 0, `les serveurs changent de place : ${[...new Set(col("at"))].join(" / ")}`);
    assert(changes(col("rows")) === 0 && snaps[0].rows.split(" ").length === 11, `liste de la fiche : ${[...new Set(col("rows"))].join(" / ")}`);
  });

  await check("pièce entièrement hors ligne (« Chambre ») : tout est estompé, « hors ligne » partout, 0/N présents", async () => {
    await openRoom(page, "/?demo=calme#flows/lan2", "lan2");
    const s = await stats(page);
    assert(s.slots.length === 3 && s.slots.every((k) => s.subs[k] === "Wi-Fi · hors ligne"), `objets : ${s.slots.map((k) => k + "=" + s.subs[k]).join(" | ")}`);
    assert(s.subs.lan2 === "0/3 présents", `étiquette de la pièce : ${s.subs.lan2}`);
    assert(!Object.keys((await page.evaluate(() => FLOW_CIRCUIT.FM.live)) || {}).length, "un serveur est dit en échange avec une pièce éteinte");
    const rows = await page.$$eval("#fl-devs li", (els) => els.map((li) => ({ t: li.textContent, off: li.classList.contains("fl-off") })));
    assert(rows.length === 3 && rows.every((x) => x.off && x.t.includes("hors ligne")), `liste : ${rows.map((x) => x.t).join(" | ")}`);
    const tiles = (await texts(page, "#fl-tiles"))[0];
    assert(tiles.includes("0/3") && !tiles.includes("Temps de réponse moyen") && !ZERO.test(tiles), `tuiles : ${tiles}`);
    await roomLabels(page, s);
    await shot(page, "piece-chambre-1500");
  });

  /* appareils au chemin inconnu (flowmap : `hidden`) : leur trafic est compté dans le débit de la pièce (« ≈ ») sans être
     dessiné ; la fiche le dit en une ligne courte, au singulier ou au pluriel, et rien sans eux, ni pour une valeur abîmée,
     ni quand la carte attend */
  await check("fiche d'une pièce : « 1 appareil au chemin inconnu », « 2 appareils … », aucune ligne sans eux, valeur abîmée ou carte en attente", async () => {
    await openRoom(page, "/?demo=calme#flows/lan4", "lan4");
    const LIGNE = (k) => `${k} appareil${k > 1 ? "s" : ""} au chemin inconnu : trafic compté, non dessiné`;
    const read = () => page.evaluate(() => ({ notes: [...document.querySelectorAll("#fl-tiles p.fl-note")].map((e) => e.textContent),
      made: document.querySelectorAll("#fl-tiles b, #fl-tiles i").length, focus: FLOW_CIRCUIT.focus }));
    let r = await read();
    assert(!r.notes.some((t) => t.includes("au chemin inconnu")) && r.made === 0, `jeu « calme » (aucun appareil caché) : ${r.notes.join(" | ")}`);
    for (const k of [1, 2]) {
      await withMap(page, `fm.nodes.lan4.hidden = ${k}; fm.nodes.lan4.est = true;`);
      await page.waitForTimeout(300);
      r = await read();
      const tiles = await tileRows(page);
      assert(r.focus === "lan4" && r.notes.filter((t) => t === LIGNE(k)).length === 1, `hidden = ${k} : ${r.notes.join(" | ")}`);
      assert(r.notes.indexOf(LIGNE(k)) < r.notes.length - 1, `hidden = ${k} : la ligne doit précéder la note de la fiche (${r.notes.join(" | ")})`);
      assert(/^≈ [\d,]+ [kMG]?o\/s$/.test(tileOf(tiles, "Débit avec les serveurs") || ""), `hidden = ${k} : débit « ${tileOf(tiles, "Débit avec les serveurs")} »`);
      await restoreMap(page);
    }
    for (const bad of ['"<b>x</b>"', "0", "-2", "0.5", "null", "[3]", "{}"]) {
      await withMap(page, `fm.nodes.lan4.hidden = ${bad};`);
      await page.waitForTimeout(150);
      r = await read();
      assert(!r.notes.some((t) => t.includes("au chemin inconnu")) && r.made === 0, `hidden = ${bad} : ${r.notes.join(" | ")} (${r.made} élément créé)`);
      await restoreMap(page);
    }
    await withMap(page, "fm.waiting = true; fm.nodes.lan4.hidden = 3;");
    await page.waitForTimeout(150);
    r = await read();
    assert(!r.notes.some((t) => t.includes("au chemin inconnu")), `carte en attente : ${r.notes.join(" | ")}`);
    await restoreMap(page);
  });

  /* « Parle avec » d'une pièce qui compte des appareils au chemin inconnu : le débit de chaque serveur est celui de la carte
     (`peers`, même source que le débit de la pièce, leur trafic compris), « ≈ » ; sans eux, la somme des flux dessinés,
     inchangée (même avec `peers` modifié) ; `peers` abîmé : la somme des flux dessinés, « ≈ », rien de créé */
  await check("« Parle avec » d'une pièce : avec un appareil au chemin inconnu, le homelab porte toute la somme, « ≈ »", async () => {
    await openRoom(page, "/?demo=calme#flows/lan4", "lan4");
    const PLUS = 500000;
    const read = () => page.evaluate((plus) => {
      const fm = flowsData(), drawn = { homelab: { rate: 0, est: false }, nas: { rate: 0, est: false } };
      for (const f of fm.flows) if (f.path.includes("lan4") && drawn[f.path[0]]) { const e = drawn[f.path[0]]; e.rate += f.rate; e.est = e.est || !!f.est; }
      const txt = (v, est) => (est ? "≈ " : "") + fmtRate(v), n = fm.nodes.lan4;
      const chip = (p) => { const b = document.querySelector(`#fl-peers [data-id="${p}"]`);
        return b ? { v: b.querySelector("b") ? b.querySelector("b").textContent : null, kids: [...b.querySelectorAll("*")].map((e) => e.tagName).join(",") } : null; };
      return { focus: FLOW_CIRCUIT.focus, hl: chip("homelab"), nas: chip("nas"), drawnHl: txt(drawn.homelab.rate, drawn.homelab.est),
        drawnNas: txt(drawn.nas.rate, drawn.nas.est), estHl: txt(drawn.homelab.rate, true), estNas: txt(drawn.nas.rate, true),
        fullHl: txt(drawn.homelab.rate + plus, true), room: txt(n.rate, true),
        agree: n.peers && typeof n.peers === "object" && n.peers.homelab + n.peers.nas === n.rate };
    }, PLUS);
    let r = await read();
    assert(r.focus === "lan4" && r.hl && r.nas && r.hl.v === r.drawnHl && !r.drawnHl.startsWith("≈") && r.nas.v === r.drawnNas && r.agree,
      `jeu « calme » (aucun appareil caché) : homelab « ${r.hl && r.hl.v} » (attendu ${r.drawnHl}), NAS « ${r.nas && r.nas.v} » (attendu ${r.drawnNas})`);
    // un appareil au chemin inconnu qui échange 500 000 o/s avec le homelab : débit de la pièce et `peers` les comptent (flowmap.py)
    await withMap(page, `fm.nodes.lan4.hidden = 1; fm.nodes.lan4.est = true; fm.nodes.lan4.peers.homelab += ${PLUS}; fm.nodes.lan4.rate += ${PLUS};`);
    await page.waitForTimeout(300);
    r = await read();
    const tiles = await tileRows(page);
    assert(r.focus === "lan4" && r.hl.v === r.fullHl && r.hl.v !== r.estHl && r.hl.kids === "I,B",
      `appareil caché : homelab « ${r.hl.v} » au lieu de « ${r.fullHl} » (flux dessinés seuls : ${r.estHl})`);
    assert(r.nas.v === r.estNas && r.agree && tileOf(tiles, "Débit avec les serveurs") === r.room,
      `appareil caché : NAS « ${r.nas.v} » (attendu ${r.estNas}), débit de la pièce « ${tileOf(tiles, "Débit avec les serveurs")} » (attendu ${r.room})`);
    await restoreMap(page);
    // aucun appareil caché : `peers` n'est pas lu, les pastilles restent la somme des flux dessinés
    await withMap(page, `fm.nodes.lan4.peers.homelab += ${PLUS};`);
    await page.waitForTimeout(150);
    r = await read();
    assert(r.hl.v === r.drawnHl && r.nas.v === r.drawnNas, `aucun appareil caché, \`peers\` modifié : homelab « ${r.hl.v} », NAS « ${r.nas.v} »`);
    await restoreMap(page);
    for (const bad of ['{ homelab: "<b>x</b>", nas: -5 }', '"<b>x</b>"', "[1, 2]", "null"]) {
      await withMap(page, `fm.nodes.lan4.hidden = 1; fm.nodes.lan4.peers = ${bad};`);
      await page.waitForTimeout(150);
      r = await read();
      assert(r.hl.v === r.estHl && r.nas.v === r.estNas && r.hl.kids === "I,B" && r.nas.kids === "I,B",
        `\`peers\` = ${bad} : homelab « ${r.hl.v} » (${r.hl.kids}), NAS « ${r.nas.v} » (${r.nas.kids})`);
      await restoreMap(page);
    }
  });

  await check("jeu « sature » : pièce et appareil aux noms hostiles, texte inerte", async () => {
    await openRoom(page, "/?demo=sature#flows/lan1", "lan1");
    const r = await page.evaluate(() => ({ h3: document.querySelector("#fl-fhead h3").textContent, kids: document.querySelectorAll("#fl-fhead h3 *").length,
      rows: [...document.querySelectorAll("#fl-devs li .fl-nm b")].map((b) => b.textContent),
      made: [...document.querySelectorAll("#fl-rail i, #fl-rail b")].filter((e) => ["x", '&"c'].includes(e.textContent.trim())).length + document.querySelectorAll("#fl-devs b *, #fl-fhead b").length,
      aria: document.querySelector("#fl-stage canvas").getAttribute("aria-label"), failed: !!FLOW_CIRCUIT.failed }));
    assert(r.h3 === 'a<b>&"c' && r.kids === 0, `titre de la fiche : ${r.h3}`);
    assert(r.rows.includes("<i>x</i>") && r.made === 0, `nom d'appareil hostile : ${r.rows.join(" | ")} (${r.made} élément créé)`);
    assert(r.aria.includes('a<b>&"c') && !r.failed, `canevas : ${r.aria}`);
    const s = await stats(page);
    assert(/^filaire · ≈ [\d,]+ Mo\/s$/.test(s.subs["d:ex-h-tele"] || ""), `appareil au nom hostile : ${s.subs["d:ex-h-tele"]}`);
    // sans point d'accès connu (jeu sans `ap`) : ni « répéteur », ni « box », ni « point d'accès », ni sous-ligne de tuile
    const aps = await page.evaluate(() => ({ lignes: [...document.querySelectorAll("#fl-devs li .fl-nm small")].map((e) => e.textContent),
      tuile: [...document.querySelectorAll("#fl-tiles .fl-tile")].filter((t) => t.querySelector("small").textContent === "Filaire / Wi-Fi").map((t) => t.querySelectorAll("small").length) }));
    assert(!aps.lignes.some((t) => /répéteur|box|point d'accès/i.test(t)), `ligne d'appareil avec un point d'accès : ${aps.lignes.join(" | ")}`);
    // toutes les secondes lignes sauf les arrivées des câbles de la pièce, qui disent « Wi-Fi de la box » par construction (lot B)
    const l2s = Object.entries(s.subs).filter(([k]) => !["box", "switch", "repeater"].includes(k)).map(([, t]) => t || "");
    assert(s.slots.length && !l2s.some((t) => /répéteur|box|point d'accès/i.test(t)), `seconde ligne avec un point d'accès : ${l2s.join(" | ")}`);
    assert(aps.tuile.every((n) => n === 1), `sous-ligne de points d'accès sur la tuile : ${aps.tuile}`);
    await roomLabels(page, s);
  });

  /* un seul seuil d'allumage (CX.LIT) : le fil d'un objet et l'appareil s'allument ensemble, à partir du même débit. La
     Chambre reçoit trois appareils présents, chacun relié au NAS : 100, 300 et 5 000 o/s. */
  await check("seuil d'allumage unique (CX.LIT) : sous le seuil, fil et appareil éteints ; au seuil et au-dessus, allumés ensemble", async () => {
    await openRoom(page, "/?demo=calme#flows/lan2", "lan2");
    await withMap(page, `const rates = [100, 300, 5000];
      fm.devices = fm.devices.filter((d) => d.islet !== "lan2").concat(rates.map((r, i) => ({ id: "ex-seuil-" + i, name: "Seuil " + i, icon: "tv",
        islet: "lan2", present: true, conn: "wifi", ms: null, rate: r, est: false, links: [{ host: "nas", proto: "smb", app: null, rate: r, ab: r, ba: 0, est: false }] })));
      fm.nodes.lan2.present = 3; fm.nodes.lan2.rate = 5400;`);
    await page.waitForTimeout(800);
    const s = await stats(page);
    assert(s.focus === "lan2" && s.slots.join(" ") === "d:ex-seuil-0 d:ex-seuil-1 d:ex-seuil-2", `objets : ${s.slots.join(" ")}`);
    assert(s.lit.wires.join(" ") === "d:ex-seuil-1 d:ex-seuil-2" && s.lit.devs.slice().sort().join(" ") === "ex-seuil-1 ex-seuil-2",
      `allumés à 100, 300 et 5 000 o/s : fils ${s.lit.wires.join(" ") || "aucun"}, appareils ${s.lit.devs.join(" ") || "aucun"} (attendu : les deux derniers, fil et appareil)`);
    const c = await page.evaluate(() => ({ lit: CX.LIT, below: CX.strandW(CX.LIT - 1), at: CX.strandW(CX.LIT), idle: typeof FL_IDLE_RATE }));
    assert(c.lit === 300 && c.below === 0 && c.at > 0 && c.idle === "undefined", `CX.LIT : ${JSON.stringify(c)}`);
    await restoreMap(page);
  });

  /* NAS injoignable, comme la carte le publie (flowmap.py) : nœud du NAS « up: false » ; plus aucun flux, application ni
     lien d'appareil avec lui ; débits des appareils et des îlots refaits sans lui */
  const NAS_DOWN = `fm.nodes.nas.up = false; fm.nodes.nas.rate = null;
    fm.flows = fm.flows.filter((f) => !f.path.includes("nas")); fm.apps = fm.apps.filter((a) => a.host !== "nas");
    fm.rank = fm.rank.filter((r) => r.a !== "nas" && r.b !== "nas" && r.host !== "nas");
    for (const t of fm.tracks) if (t.a === "nas" || t.b === "nas") { t.strands = []; t.rate = 0; t.est = false; }
    for (const d of fm.devices) {
      d.links = d.links.filter((l) => l.host !== "nas");
      d.rate = d.links.reduce((a, l) => a + l.rate, 0); d.est = d.links.some((l) => l.est);
    }
    for (const k of ["lan1", "lan2", "lan3", "lan4", "lan5", "lan6"]) {
      const fl = fm.flows.filter((f) => f.path.includes(k));
      fm.nodes[k].rate = fl.reduce((a, f) => a + f.rate, 0); fm.nodes[k].est = fl.some((f) => f.est);
    }`;
  await check("pièce ouverte, NAS injoignable : « à confirmer » au lieu de « rien vers les serveurs » (scène, liste, tuile)", async () => {
    await openRoom(page, "/?demo=calme#flows/lan4", "lan4");
    await withMap(page, NAS_DOWN);
    await page.waitForTimeout(800);
    const s = await stats(page), l2 = s.slots.map((k) => s.subs[k] || "");
    // la pièce reçoit ses câbles, pas les serveurs : le NAS injoignable est dit par « Parle avec » (sans chiffre) et par la tuile
    const nasChip = (await texts(page, '#fl-peers [data-id="nas"]'))[0] || "";
    assert(s.focus === "lan4" && !("nas" in s.subs) && nasChip.startsWith("NAS Unraid") && !/o\/s/.test(nasChip), `NAS injoignable : scène « ${s.subs.nas} », « Parle avec » « ${nasChip} »`);
    assert(!l2.some((t) => t.includes("rien vers les serveurs")), `NAS injoignable, un objet dit « rien vers les serveurs » : ${l2.join(" | ")}`);
    assert(s.subs["g:plug"] === "3/3 présents · à confirmer" && s.subs["d:ex-salon-portable"] === "Wi-Fi répéteur · à confirmer", `objets sans débit : ${l2.join(" | ")}`);
    assert(/^filaire · [\d,]+ [kMG]?o\/s$/.test(s.subs["d:ex-salon-tele"] || ""), `Grande télé (lien mesuré avec le homelab) : ${s.subs["d:ex-salon-tele"]}`);
    assert(l2.some((t) => /hors ligne$/.test(t)) && !l2.some((t) => ZERO.test(t)), `objets : ${l2.join(" | ")}`);
    const rows = await page.$$eval("#fl-devs li", (els) => els.map((li) => li.textContent.replace(/\s+/g, " ").trim()));
    assert(rows.length === 11 && !rows.some((t) => t.includes("rien vers les serveurs")) && rows.some((t) => t.includes("à confirmer")), `liste « Appareils » : ${rows.join(" | ")}`);
    assert(rows.some((t) => t.includes("Console") && t.includes("hors ligne")), `appareil absent : ${rows.join(" | ")}`);
    // tuile « Débit avec les serveurs » : le débit mesuré (avec le homelab), et dessous « NAS injoignable »
    const tile = await page.$$eval("#fl-tiles .fl-tile", (els) => els.map((e) => e.textContent.replace(/\s+/g, " ").trim()).find((t) => t.includes("Débit avec les serveurs")) || "");
    assert(/[\d,]+ [kMG]?o\/s/.test(tile) && tile.endsWith("NAS injoignable"), `tuile : ${tile}`);
    await shot(page, "piece-salon-nas-injoignable");
    await page.$eval("#fl-focus", (e) => e.scrollIntoView());
    await shot(page, "piece-salon-nas-injoignable-fiche");
    // une pièce sans aucun débit mesuré : « à confirmer », jamais « rien vers les serveurs »
    await page.evaluate(() => setFlowFocus("lan5"));
    await focusIs(page, "lan5");
    await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
    await page.waitForTimeout(800);
    const t5 = (await texts(page, "#fl-tiles"))[0], s5 = await stats(page);
    assert(t5.includes("Débit avec les serveurs") && t5.includes("à confirmer") && !t5.includes("rien vers les serveurs"), `tuiles de lan5 : ${t5}`);
    assert(s5.slots.every((k) => !(s5.subs[k] || "").includes("rien vers les serveurs")), `objets de lan5 : ${s5.slots.map((k) => s5.subs[k]).join(" | ")}`);
    // le Homelab injoignable vaut pareil ; un appareil absent reste « hors ligne »
    const st = await page.evaluate(() => {
      const on = { present: true, rate: 0 }, up = { homelab: { up: true }, nas: { up: true } };
      return [CX.devState(on, { homelab: { up: false }, nas: { up: true } }), CX.devState(on, up), CX.devState({ present: false, rate: 0 }, { nas: { up: false } }),
        CX.devState({ present: true, rate: 5 }, { nas: { up: false } }), CX.DEV_WORD.unsure];
    });
    assert(st.join(" / ") === "unsure / quiet / off / rate / à confirmer", `CX.devState avec un serveur injoignable : ${st.join(" / ")}`);
    await restoreMap(page);
  });

  await check("adresses : #flows/lan2 chargée directement ; #flows/lan6 sans sixième îlot et #flows/lan7 → vue d'ensemble ; îlot ouvert qui disparaît → vue d'ensemble", async () => {
    await openRoom(page, "/?demo=calme#flows/lan2", "lan2");
    assert((await texts(page, "#fl-fhead h3"))[0] === "Chambre", "#flows/lan2 n'ouvre pas la Chambre");
    await goto(page, "/?demo=sature#flows/lan6");                // le jeu « sature » n'a que trois îlots
    await flowsReady(page);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await page.waitForFunction(() => location.hash === "#flows", null, { timeout: 5000 });
    assert((await stats(page)).focus === null && await page.isVisible("#fl-rank") && !(await page.isVisible("#fl-focus")), "#flows/lan6 sans sixième îlot : pas la vue d'ensemble");
    await goto(page, "/?demo=calme#flows/lan7");
    await flowsReady(page);
    await page.waitForTimeout(500);
    assert((await stats(page)).focus === null && await page.isVisible("#fl-rank"), "#flows/lan7 : pas la vue d'ensemble");
    // l'utilisateur range ses appareils autrement pendant que le Salon est ouvert : il ne reste que deux îlots
    await openRoom(page, "/?demo=calme#flows/lan4", "lan4");
    await withMap(page, `const g = ["lan3", "lan4", "lan5", "lan6"]; for (const k of g) delete fm.nodes[k];
      fm.tracks = fm.tracks.filter((t) => !g.includes(t.a) && !g.includes(t.b)); fm.flows = fm.flows.filter((f) => !f.path.some((p) => g.includes(p)));
      fm.devices = fm.devices.filter((d) => !g.includes(d.islet));`);
    await focusIs(page, null);
    await page.waitForTimeout(900);
    const s = await stats(page);
    assert((await hash(page)) === "#flows" && s.slots.length === 0 && s.rooms.join(" ") === "lan1 lan2", `îlot ouvert disparu : adresse ${await hash(page)}, objets ${s.slots}, îlots ${s.rooms}`);
    assert(await page.isVisible("#fl-rank") && !(await page.isVisible("#fl-focus")) && !(await page.isVisible("#fl-back")), "îlot ouvert disparu : la fiche reste affichée");
    // texte affiché (innerText) : la fiche cachée garde son dernier contenu, comme pour une machine
    assert(!(await page.$eval("#fl-rail", (e) => e.innerText)).includes("Salon") && !Object.keys(s.subs).some((k) => /^[dg]:/.test(k)), "îlot ouvert disparu : un reste du Salon à l'écran");
    await restoreMap(page);
  });

  /* Le serveur numérote les îlots dans l'ordre alphabétique des pièces (flowmap.py) : une pièce ajoutée ou vidée peut donner
     le numéro de la pièce ouverte à une autre. Renumérotation complète (nœuds, appareils, pistes, flux, applications, classement) :
     tout ce qui portait lan3 porte lan4 et inversement, le Salon devient lan3 et la Salle de cinéma lan4. */
  const RENUM = `const r = JSON.parse(JSON.stringify(fm).replace(/\\blan([34])\\b/g, (m, n) => "lan" + (7 - n)));
    for (const k of Object.keys(fm)) delete fm[k]; Object.assign(fm, r);`;
  await check("adresses : le Salon ouvert (#flows/lan4) renuméroté, une autre pièce porte lan4 → vue d'ensemble, adresse « #flows », aucun reste du Salon", async () => {
    await openRoom(page, "/?demo=calme#flows/lan4", "lan4");
    await withMap(page, RENUM);
    assert(await page.evaluate(() => FLOW_DEMO.nodes.lan4.label === "Salle de cinéma" && FLOW_DEMO.nodes.lan3.label === "Salon"), "renumérotation du jeu d'exemple ratée");
    await focusIs(page, null);
    await page.waitForFunction(() => location.hash === "#flows", null, { timeout: 5000 });
    await page.waitForTimeout(900);
    const s = await stats(page);
    assert(s.slots.length === 0 && !Object.keys(s.subs).some((k) => /^[dg]:/.test(k)), `pièce renumérotée : objets ${s.slots}, sous-titres ${Object.keys(s.subs)}`);
    const r = await page.evaluate(() => ({ calm: FLOW_CIRCUIT.calm.focus, view: FLOW_VIEW.focus, aria: document.querySelector("#fl-stage canvas").getAttribute("aria-label"),
      // lignes affichées du panneau (innerText : une section cachée n'en a pas)
      lines: [...document.querySelectorAll("#fl-rail section")].filter((x) => x.getClientRects().length).flatMap((x) => x.innerText.split("\n")).map((l) => l.trim()).filter(Boolean),
      chips: Object.fromEntries([...document.querySelectorAll("#fl-nodes button[data-id^='lan']")].map((b) => [b.dataset.id, b.textContent])) }));
    assert(r.calm === null && r.view === null && r.aria === "Schéma animé des flux du réseau", `pièce renumérotée : moteur ${JSON.stringify(r.calm)}, vue ${r.view}, canevas ${r.aria}`);
    assert(!(await page.isVisible("#fl-focus")) && !(await page.isVisible("#fl-back")) && await page.isVisible("#fl-rank"), "pièce renumérotée : la fiche reste affichée");
    // rien de la fiche du Salon (tuiles, note, appareils) ; le Salon n'est plus cité que comme lan3 : sa pastille dans
    // « Ouvrir une machine ou une pièce » et ses échanges dans « Les plus bavardes » (« NAS Unraid → Salon · SMB »)
    const left = r.lines.filter((l) => ["Appareils présents", "Filaire / Wi-Fi", "Temps de réponse moyen", "Grande télé", "Prise du sapin", "Thermostat", "directement vers Internet"].some((w) => l.includes(w))
      || (l.includes("Salon") && !/^(Salon|.+ → Salon · .+)$/.test(l)));
    assert(!left.length, `pièce renumérotée : un reste du Salon dans le panneau : ${left.join(" | ")}`);
    assert((r.chips.lan3 || "").includes("Salon") && (r.chips.lan4 || "").includes("Salle de cinéma"), `pièces proposées : ${JSON.stringify(r.chips)}`);
    // lan4 rouvert : la Salle de cinéma, avec un classement neuf
    await page.evaluate(() => { location.hash = "#flows/lan4"; });
    await focusIs(page, "lan4");
    await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
    const s2 = await stats(page);
    assert((await texts(page, "#fl-fhead h3"))[0] === "Salle de cinéma" && s2.slots.length === 5 && s2.slots.every((k) => k.startsWith("d:ex-cine-")), `lan4 rouvert : ${s2.slots}`);
    await restoreMap(page);
  });
  await page.context().close();

  /* #flows/lan4 avec un jeu d'exemple qui se charge : tant qu'il n'est pas arrivé, aucune pièce de la carte réelle ne s'ouvre
     (sa lan4 n'est pas forcément la même pièce) ; à son arrivée, la pièce du jeu s'ouvre et l'adresse reste. Carte « réelle »
     simulée dans la page : le jeu « calme » renuméroté (sa lan4 est la Salle de cinéma), sans flux continu ; jeu retardé de 1,5 s. */
  page = await openPage();
  await check("adresses : #flows/lan4 pendant que le jeu d'exemple se charge → la pièce du jeu s'ouvre à son arrivée, jamais celle de la carte réelle", async () => {
    const real = JSON.parse(fs.readFileSync(path.join(__dirname, "..", "static", "demo", "flowmap-calme.json"), "utf8").replace(/\blan([34])\b/g, (m, n) => "lan" + (7 - n)));
    delete real.demo;
    await page.addInitScript((fake) => {
      window.EventSource = class { addEventListener() {} close() {} };
      const f0 = window.fetch.bind(window);
      window.fetch = async (u, o) => {
        const url = String(u);
        if (url.startsWith("/demo/")) { await new Promise((ok) => setTimeout(ok, 1500)); return f0(u, o); }
        if (url !== "/api/state") return f0(u, o);
        const j = await (await f0(u, o)).json();
        j.flowmap = fake;
        return new Response(JSON.stringify(j), { headers: { "Content-Type": "application/json" } });
      };
    }, real);
    await goto(page, "/?demo=calme#flows/lan4");
    await flowsReady(page);
    assert(await page.evaluate(() => !FLOW_DEMO && S.flowmap.nodes.lan4.label === "Salle de cinéma"), "carte réelle simulée absente, ou jeu d'exemple déjà là");
    await page.waitForTimeout(400);
    const early = await page.evaluate(() => ({ focus: FLOW_CIRCUIT.stats().focus, hash: location.hash, demo: !!FLOW_DEMO }));
    assert(!early.demo && early.focus === null && early.hash === "#flows/lan4", `avant le jeu d'exemple : ${JSON.stringify(early)}`);
    await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
    await focusIs(page, "lan4");
    await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
    await page.waitForTimeout(900);
    assert((await hash(page)) === "#flows/lan4" && (await texts(page, "#fl-fhead h3"))[0] === "Salon" && (await stats(page)).slots.length === 8,
      `après le jeu d'exemple : adresse ${await hash(page)}, fiche ${(await texts(page, "#fl-fhead h3"))[0]}`);
  });
  await page.context().close();

  /* objets d'une pièce ouverte réellement à l'écran : ceux dont le pied et tout le cadre de l'étiquette sont dans la partie
     visible de la scène (le conteneur qui défile, dans la fenêtre) */
  const seen = (page) => page.evaluate(() => {
    const w = document.querySelector("#fl-wrap").getBoundingClientRect(), c = document.querySelector("#fl-stage canvas").getBoundingClientRect();
    const x0 = Math.max(0, w.left), x1 = Math.min(innerWidth, w.right), y0 = Math.max(0, w.top), y1 = Math.min(innerHeight, w.bottom);
    const inside = (x, y) => x >= x0 && x <= x1 && y >= y0 && y <= y1, s = FLOW_CIRCUIT.stats();
    return s.slots.filter((k) => {
      const p = s.spots[k], l = s.labels[k];
      return /^[dg]:/.test(k) && p && l && inside(c.left + p[0], c.top + p[1]) && inside(c.left + l[0], c.top + l[1]) && inside(c.left + l[0] + l[2], c.top + l[1] + l[3]);
    });
  });
  for (const reduced of [false, true]) {
    page = await openPage({ width: 420, height: 900, reduced });
    await check(`focus pièce à 420 px${reduced ? ", animations réduites" : ""} : aucune erreur, pas de débordement, des objets à l'écran`, async () => {
      await openRoom(page, "/?demo=calme#flows/lan4", "lan4");
      const [sw, iw] = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
      assert(sw <= iw, `scrollWidth ${sw} > innerWidth ${iw}`);
      assert(await page.isVisible("#fl-back") && (await stats(page)).slots.length === 8, "#fl-back caché ou objets absents à 420 px");
      const vis = await seen(page), left = await page.$eval("#fl-wrap", (e) => e.scrollLeft);
      assert(vis.length > 0, `à 420 px, aucun objet de la pièce (pied et étiquette) dans la partie visible de la scène (défilement : ${left} px)`);
      await shot(page, `piece-salon-420${reduced ? "-reduit" : ""}`);
      // la scène ramenée tout à gauche au doigt, puis la fenêtre change de largeur : la pièce revient à l'écran
      await page.$eval("#fl-wrap", (e) => { e.scrollLeft = 0; });
      await page.setViewportSize({ width: 400, height: 900 });
      await page.waitForTimeout(600);
      assert((await seen(page)).length > 0, "à 400 px, après redimensionnement, aucun objet de la pièce dans la partie visible de la scène");
    });
    await page.context().close();
  }

  /* pendant un focus, le bandeau ne garde que « Instant affiché » (et l'attente) : il ne doit recouvrir ni la machine agrandie,
     ni son étiquette, ni ses barres, et ne pas mettre un débit global à côté de celui de la machine */
  const hudBox = (page) => page.evaluate(() => {
    const hud = document.querySelector("#fl-hud"), cells = [...hud.querySelectorAll(".fl-hk")].filter((c) => c.getClientRects().length);
    const r = hud.getBoundingClientRect();
    return { txt: hud.textContent, h: cells.length ? r.height : 0, cell: cells.length ? Math.max(...cells.map((c) => c.getBoundingClientRect().height)) : 0 };
  });
  for (const width of [1500, 1280, 1000, 800]) {
    page = await openPage({ width, height: 900 });
    await check(`focus à ${width} px : bandeau réduit à « Instant affiché », rétabli en vue d'ensemble`, async () => {
      for (const id of width === 1280 ? ["nas", "homelab"] : ["nas"]) {
        await goto(page, `/?demo=calme#flows/${id}`);
        await flowsReady(page);
        await page.waitForSelector("#fl-demo", { state: "visible", timeout: 10000 });
        await focusIs(page, id);
        await page.waitForTimeout(1200);
        const b = await hudBox(page);
        assert(!/Débit total|Fibre utilisée|Latence Internet|Appareils présents/.test(b.txt), `#fl-hud dans le focus ${id} : ${b.txt}`);
        assert(b.h <= b.cell + 1, `#fl-hud (${b.h} px) plus haut qu'une cellule (${b.cell} px) dans le focus ${id}`);
        if (width === 1280 || width === 1000) await shot(page, `focus-${id}-${width}`);
      }
      await page.evaluate(() => setFlowFocus(null));
      await focusIs(page, null);
      const o = await hudBox(page);
      assert(/Débit total/.test(o.txt) && /Fibre utilisée/.test(o.txt), `#fl-hud en vue d'ensemble : ${o.txt}`);
      if (await page.isVisible(".fl-hk:not(.fl-hk-x):not(.fl-hk-wait) >> nth=1")) assert(o.h > o.cell + 1, "vue d'ensemble : le bandeau n'a plus qu'une cellule");
    });
    await page.context().close();
  }
  page = await openPage();
  await check("focus sans jeu d'exemple : « en attente de mesures » une seule fois", async () => {
    await goto(page, "/#flows/nas");
    await flowsReady(page);
    await focusIs(page, "nas");
    await page.waitForTimeout(800);
    const hud = (await texts(page, "#fl-hud"))[0];
    assert(!/Débit total|Fibre utilisée/.test(hud), `#fl-hud dans le focus : ${hud}`);
    const b = await hudBox(page);
    assert(b.h <= b.cell + 1, `#fl-hud (${b.h} px) plus haut qu'une cellule (${b.cell} px) dans le focus`);
    await assertWaitingOnce(page, hud.includes("en attente de mesures"));
  });
  await page.context().close();

  for (const reduced of [false, true]) {
    page = await openPage({ width: 420, height: 900, reduced });
    await check(`focus à 420 px${reduced ? ", animations réduites" : ""} : aucune erreur, pas de débordement`, async () => {
      await goto(page, "/?demo=calme#flows/nas");
      await flowsReady(page);
      await focusIs(page, "nas");
      await page.waitForSelector("#fl-focus", { state: "visible", timeout: 5000 });
      await page.waitForTimeout(1500);
      const [sw, iw] = await page.evaluate(() => [document.documentElement.scrollWidth, innerWidth]);
      assert(sw <= iw, `scrollWidth ${sw} > innerWidth ${iw}`);
      assert(await page.isVisible("#fl-back"), "#fl-back caché à 420 px");
      await shot(page, `focus-nas-420${reduced ? "-reduit" : ""}`);
      if (reduced) { await openFocus(page, "box"); await page.waitForTimeout(300); assert((await stats(page)).focus === "box", "focus routeur non appliqué"); }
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
  await check("réseau local : « Voir le schéma » ouvre la vue d'ensemble de Flux live", async () => {
    await goto(page, "/#lan");
    await page.waitForSelector("#v-lan.active #ns-schema", { timeout: 10000 });
    await page.click("#ns-schema");
    await flowsReady(page);
    await page.waitForTimeout(500);
    assert((await hash(page)) === "#flows", `adresse ${await hash(page)}`);
    assert((await stats(page)).focus === null && await page.isVisible("#fl-stage") && !(await page.isVisible("#fl-focus")) && !(await page.isVisible("#fl-back")),
      "« Voir le schéma » n'ouvre pas la vue d'ensemble");
  });
  await check("plus de carte « Clients du NAS » ni de schéma « Réseau local » dans la page", async () => {
    await goto(page, "/#flows");
    await flowsReady(page);
    const r = await page.evaluate(() => ({
      els: ["#flow-clients", "#fl-lan", ".fl-lan"].filter((q) => document.querySelector(q)),
      txt: ["Clients du NAS", "Appareils présents en ce moment"].filter((t) => document.body.textContent.includes(t)),
      // le code du schéma est retiré lui aussi (déclarations globales des scripts de la page)
      code: Object.entries({ Galaxy: typeof Galaxy, galaxyData: typeof galaxyData, FLOW_LAN: typeof FLOW_LAN, LAN_FLAG: typeof LAN_FLAG,
        "FLOW_VIEW.lan": typeof FLOW_VIEW.lan, "FL_HINT.lan": typeof FL_HINT.lan }).filter(([, t]) => t !== "undefined").map(([k]) => k) }));
    assert(!r.els.length && !r.txt.length && !r.code.length, `restes : éléments ${r.els}, textes ${r.txt}, code ${r.code}`);
    assert(await page.isVisible("#ch-net-live"), "le graphique « Trafic des machines » a disparu");
  });

  await browser.close();
  console.log(`${passed} contrôles passés.`);
})().catch(async (e) => {
  console.log(`ÉCHEC contrôle visuel : ${e.message.split("\n")[0]}`);
  if (browser) await browser.close();
  process.exit(1);
});
