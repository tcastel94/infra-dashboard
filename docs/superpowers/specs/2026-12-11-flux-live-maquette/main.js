/* Maquette Flux live : boucle d'animation, commandes, bandeau de chiffres, panneau latéral, focus sur une machine ou une pièce */
"use strict";

const $ = (s, el = document) => el.querySelector(s);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const stage = $("#stage"), cv = $("#cv"), g = cv.getContext("2d");
const V = { hover: null, hoverFlow: null, s: 1, ox: 0, oy: 0, dpr: 1, mx: W / 2, my: H / 2 };
const skin = Iso;
let focusId = null;

function resize() {
  const cw = stage.clientWidth, ch = stage.clientHeight; if (!cw || !ch) return;
  V.dpr = Math.min(2, window.devicePixelRatio || 1);
  cv.width = Math.round(cw * V.dpr); cv.height = Math.round(ch * V.dpr);
  V.s = Math.min(cw / W, ch / H); V.ox = (cw - W * V.s) / 2; V.oy = (ch - H * V.s) / 2;
}
new ResizeObserver(resize).observe(stage);

let last = performance.now(), T = 0, railT = 0;
function frame(now) {
  const dt = Math.min(0.05, Math.max(0, (now - last) / 1000)); last = now; T += dt;
  tlStep(dt); simStep(dt);
  g.setTransform(1, 0, 0, 1, 0, 0); g.globalAlpha = 1; g.globalCompositeOperation = "source-over";
  g.clearRect(0, 0, cv.width, cv.height);
  g.setTransform(V.dpr * V.s, 0, 0, V.dpr * V.s, V.dpr * V.ox, V.dpr * V.oy);
  skin.draw(g, V, dt, T);
  if (now - railT > 450) { railT = now; rail(); }
  requestAnimationFrame(frame);
}

/* ---------- interactions sur la scène ---------- */
const toWorld = (e) => { const r = stage.getBoundingClientRect(); return [(e.clientX - r.left - V.ox) / V.s, (e.clientY - r.top - V.oy) / V.s]; };
stage.addEventListener("mousemove", (e) => {
  const [x, y] = toWorld(e); V.mx = x; V.my = y;
  const h = skin.pick(x, y); V.hover = h && h !== focusId ? h : null;
  stage.style.cursor = V.hover ? "pointer" : "default";
});
stage.addEventListener("mouseleave", () => { V.hover = null; V.mx = W / 2; V.my = H / 2; });
stage.addEventListener("click", (e) => { const h = skin.pick(...toWorld(e)); if (h && h !== focusId) setFocus(h); });
$("#back").addEventListener("click", (e) => { e.stopPropagation(); setFocus(null); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && focusId) setFocus(null); });

function setFocus(id) {
  focusId = id; V.hover = null; V.hoverFlow = null;
  skin.setFocus(id);
  $("#back").hidden = !id; stage.classList.toggle("focus", !!id);
  $("#hint").textContent = id ? "Cliquez un pair pour passer à lui · Échap pour revenir" : "Cliquez une machine ou une pièce pour l'ouvrir";
  $("#rail-over").hidden = !!id; $("#rail-focus").hidden = !id;
  if (id) buildFocusRail(id);
  rail();
  // Sur téléphone, le schéma est plus large que l'écran : à l'ouverture d'une machine, on recentre
  // le défilement sur le milieu de la scène, là où s'affiche son détail.
  const wrap = stage.parentElement, extra = wrap.scrollWidth - wrap.clientWidth;
  if (id && extra > 0) wrap.scrollTo({ left: extra / 2, behavior: REDUCED ? "auto" : "smooth" });
}
/* raccourcis « Aller à » : la tête de lecture glisse jusqu'à l'instant choisi (le bouton s'allume quand elle y est) */
$("#seg-scen").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) goTo(SHORTCUT[+b.dataset.v]); });
/* calques : chaque bouton s'allume ou s'éteint indépendamment des autres */
$("#seg-lay").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  const on = (LAYERS[b.dataset.v] = !LAYERS[b.dataset.v]);
  b.classList.toggle("on", on); b.setAttribute("aria-pressed", on ? "true" : "false");
});

/* ---------- bandeau de chiffres incrusté dans la scène ---------- */
function hud() {
  const tot = FLOWS.reduce((a, f) => a + f.rate, 0), wan = edgeOf("box", "internet"), net = NODES.internet;
  let up = 0, all = 0;
  for (const id of ROOMS) { up += NODES[id].nUp; all += NODES[id].devs.length; }
  const cells = [
    ["Instant affiché", TL.h > 0.04 ? whenTxt(TL.h) : "Direct", TL.h > 0.04 ? "#4A9EFF" : "#30D158"],
    ["Débit total", fmtRate(tot), ""],
    ["Fibre utilisée", (wan.usage < 0.01 ? "< 1" : Math.round(wan.usage * 100)) + " %", heatCol(wan.usage)],
    ["Latence Internet", msTxt(net.msNow) + (net.lossNow >= 0.5 ? ` · ${Math.round(net.lossNow)} % perdus` : ""), latCol(net.msNow, net.lossNow)],
    ["Appareils présents", `${up} sur ${all}`, ""],
  ];
  $("#hud").innerHTML = cells.map(([k, v, c]) => `<div class="hk"><small>${k}</small><b${c ? ` style="color:${c}"` : ""}>${v}</b></div>`).join("");
}

/* ---------- panneau latéral ---------- */
/* liste à clés : les lignes existantes sont réutilisées et glissent à leur nouveau rang */
function syncList(ol, items, key, make, upd) {
  const old = new Map(), tops = new Map();
  [...ol.children].forEach((el) => { old.set(el.dataset.k, el); tops.set(el.dataset.k, el.offsetTop); });
  const els = items.map((it) => { const k = String(key(it)); let el = old.get(k); if (!el) { el = make(it); el.dataset.k = k; } old.delete(k); upd(el, it); return el; });
  old.forEach((el) => el.remove());
  els.forEach((el, i) => { if (ol.children[i] !== el) ol.insertBefore(el, ol.children[i] || null); });
  els.forEach((el) => {
    const o = tops.get(el.dataset.k); if (o == null) return;
    const d = o - el.offsetTop; if (!d) return;
    el.style.transition = "none"; el.style.transform = `translateY(${d}px)`;
    requestAnimationFrame(() => requestAnimationFrame(() => { el.style.transition = ""; el.style.transform = ""; }));
  });
}
const ROW = `<span class="mg"></span><div class="nm"><b></b><small></small></div><div class="rt"><b></b><i class="bar"><u></u></i></div>`;
/* ligne d'un flux (une application qui parle) */
function flowRow(f) {
  const li = document.createElement("li"); li.innerHTML = ROW;
  li.addEventListener("mouseenter", () => (V.hoverFlow = f));
  li.addEventListener("mouseleave", () => (V.hoverFlow = null));
  return li;
}
function flowUpd(li, f, sub) {
  const pc = PROTO[f.proto][0], hot = f.usage > 0.6 && f.rate > 300;
  li.style.setProperty("--c", pc); li.classList.toggle("idle", f.rate < 300);
  $(".mg", li).textContent = f.app.slice(0, 2).toUpperCase();
  $(".nm b", li).textContent = f.app; $(".nm small", li).textContent = sub;
  const b = $(".rt b", li); b.textContent = f.rate < 300 ? "au repos" : rateTxt(f); b.style.color = hot ? heatCol(f.usage) : "";
  $(".bar u", li).style.width = Math.round(clamp(inten(f.rate) / 5.2, 0.02, 1) * 100) + "%";
}
/* ligne d'un appareil (dans le détail d'une pièce) */
function devRow(d) {
  const li = document.createElement("li"); li.innerHTML = ROW;
  li.addEventListener("mouseenter", () => (V.hoverFlow = d.flow));
  li.addEventListener("mouseleave", () => (V.hoverFlow = null));
  return li;
}
function devUpd(li, d) {
  const f = d.flow, on = d.up && d.rate > 300 && f, room = NODES[d.room];
  li.style.setProperty("--c", on ? PROTO[f.proto][0] : room.col); li.classList.toggle("idle", !on);
  $(".mg", li).textContent = d.name.slice(0, 2).toUpperCase();
  $(".nm b", li).textContent = d.name;
  const other = on ? (f.path[0] === d.room ? f.path[f.path.length - 1] : f.path[0]) : null;
  $(".nm small", li).textContent = (d.wifi ? "Wi-Fi" : "Filaire") + (d.up ? ` · ${msTxt(d.ms)}` : "") + (on ? ` · ${f.app} sur ${NODES[other].label}` : "");
  $(".rt b", li).textContent = !d.up ? "hors ligne" : on ? "≈ " + fmtRate(d.rate) : "au repos";
  $(".bar u", li).style.width = Math.round(clamp(inten(d.rate) / 5.2, 0.02, 1) * 100) + "%";
}
const route = (f) => `${endLabel(f, f.path[0])} → ${endLabel(f, f.path[f.path.length - 1])} · ${PROTO[f.proto][1]}`;
const tile = ([k, v, u]) => `<div class="tile"><small>${k}</small><b>${v}</b>${u == null ? "" : `<div class="gauge" style="--c:${heatCol(u)}"><u style="width:${Math.round(clamp(u, 0.02, 1) * 100)}%"></u></div>`}</div>`;

function rail() {
  hud();
  if (!focusId) {
    syncList($("#top"), RANK.filter((f) => f.rate > 300).slice(0, 6), (f) => f.id, flowRow, (li, f) => flowUpd(li, f, route(f)));
    const eds = [...EDGES.values()].filter((e) => e.cap).sort((a, b) => b.usage - a.usage).slice(0, 3);
    $("#links").innerHTML = eds.map((e) => {
      const c = heatCol(e.usage), pct = Math.max(e.usage * 100, 0.1);
      return `<div class="lk" style="--c:${c}"><div class="l1"><span>${esc(NODES[e.a].label)} ⇄ ${esc(NODES[e.b].label)}</span><span class="chip">${heatWord(e.usage)}</span></div>
        <div class="gauge"><u style="width:${Math.min(100, pct).toFixed(1)}%"></u></div>
        <div class="l2"><span>${e.est ? "≈ " : ""}${pct < 1 ? "moins de 1" : Math.round(pct)} % de ${e.kind === "wan" ? "la fibre (800 Mb/s)" : "1 Gb/s"}</span><span>surtout ${esc(e.top.app)}</span></div></div>`;
    }).join("");
    const by = {}; let tot = 0;
    for (const f of FLOWS) { by[f.proto] = (by[f.proto] || 0) + f.rate; tot += f.rate; }
    const ps = PORDER.filter((p) => by[p] > 300).sort((a, b) => by[b] - by[a]);
    $("#pstack").innerHTML = ps.map((p) => `<i style="--c:${PROTO[p][0]};flex-grow:${Math.max(by[p] / tot, 0.012).toFixed(4)}" title="${PROTO[p][1]}"></i>`).join("");
    $("#pchips").innerHTML = ps.map((p) => `<span class="pc" style="--c:${PROTO[p][0]}"><i></i>${PROTO[p][1]} <b>${fmtRate(by[p])}</b></span>`).join("");
    return;
  }
  /* détail d'une machine ou d'une pièce : seules les valeurs changent, la structure est posée par buildFocusRail */
  const n = NODES[focusId], fl = flowsOf(focusId).sort((a, b) => b.rate - a.rate);
  let tiles;
  if (n.kind === "room") {
    const devs = n.devs.slice().sort((a, b) => b.up - a.up || b.rate - a.rate), wifi = n.devs.filter((d) => d.wifi).length;
    syncList($("#f-flows"), devs, (d) => d.id, devRow, devUpd);
    tiles = [["Appareils présents", `${n.nUp} sur ${n.devs.length}`, null], ["Débit avec tes serveurs", n.rate > 300 ? "≈ " + fmtRate(n.rate) : "au repos", null],
      ["Filaire / Wi-Fi", `${n.devs.length - wifi} / ${wifi}`, null], ["Temps de réponse moyen", msTxt(n.msNow), null]];
  } else {
    syncList($("#f-flows"), fl, (f) => f.id, flowRow, (li, f) => {
      const other = f.path[0] === focusId ? f.path[f.path.length - 1] : f.path[0];
      flowUpd(li, f, focusId === "box" ? route(f) : `${PROTO[f.proto][1]} ${f.path[0] === focusId ? "→" : "←"} ${endLabel(f, other)}${f.host !== focusId && f.host !== other ? " · sur " + NODES[f.host].label : ""}`);
    });
    const up = n.host ? edgeOf(focusId, "box") : null;
    tiles = n.host
      ? [["Processeur", Math.round(n.cpuNow) + " %", n.cpuNow / 100], ["Mémoire", n.ram + " %", n.ram / 100], ["Température", n.temp + " °C", n.temp / 90],
        ["Conteneurs", String(n.conts), null], ["Débit total", fmtRate(n.rate), null], ["Lien vers le routeur", up ? Math.max(1, Math.round(up.usage * 100)) + " %" : "–", up ? up.usage : null]]
      : [["Débit total", fmtRate(n.rate), null], ["Flux actifs", String(fl.filter((f) => f.rate > 300).length), null]];
    if (n.msNow != null) tiles.push(["Temps de réponse", msTxt(n.msNow), null], ["Paquets perdus", Math.round(n.lossNow) + " %", n.lossNow >= 0.5 ? 1 : null]);
  }
  $("#f-tiles").innerHTML = tiles.map(tile).join("");
  const peers = {};
  for (const f of fl) for (const p of [f.path[0], f.path[f.path.length - 1]]) if (p !== focusId) peers[p] = (peers[p] || 0) + f.rate;
  const ids = Object.keys(peers).sort((a, b) => peers[b] - peers[a]);
  const box = $("#f-peers");
  if (box.dataset.h !== ids.join()) { box.dataset.h = ids.join(); box.innerHTML = ids.map((p) => `<button type="button" class="pc" data-p="${p}" style="--c:${NODES[p].col}"><i></i>${esc(NODES[p].label)} <b></b></button>`).join(""); }
  ids.forEach((p) => ($(`[data-p="${p}"] b`, box).textContent = peers[p] < 300 ? "" : fmtRate(peers[p])));
}
function buildFocusRail(id) {
  const n = NODES[id], room = n.kind === "room";
  $("#f-head").innerHTML = `<div class="dot" style="--c:${n.col}"><i></i></div><div><h3>${esc(n.label)}</h3><small>${esc(n.sub)}</small></div><span class="chip" style="--c:var(--ok)">${room ? "pièce" : "en ligne"}</span>`;
  $("#f-ttl").textContent = room ? "Ses appareils" : n.host ? "Ses applications" : "Ses flux";
  $("#f-warn").hidden = !room;
  $("#f-flows").innerHTML = ""; $("#f-peers").dataset.h = ""; $("#f-note").textContent = "";
  $("#f-links").innerHTML = (LINKS[id] || (room ? ROOM_LINKS : [])).map(([l, d, ext]) => `<button type="button" data-d="${esc(d)}" data-x="${ext ? 1 : ""}">${esc(l)}<span>${ext ? "↗" : "→"}</span></button>`).join("");
}
$("#f-links").addEventListener("click", (e) => {
  const b = e.target.closest("button"); if (!b) return;
  $("#f-note").textContent = b.dataset.x ? `Lien inactif dans la maquette. Dans l'app, il ouvrirait l'${b.dataset.d} de « ${b.firstChild.textContent} » dans un nouvel onglet.`
    : `Lien inactif dans la maquette. Dans l'app, il ouvrirait « ${b.dataset.d} ».`;
});
$("#f-peers").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) setFocus(b.dataset.p); });

/* ---------- frise des dernières 24 h : tracé, tête de lecture, survol, relecture ---------- */
const tl = $("#tl"), tlTrack = $("#tl-track"), tlRange = $("#tl-range");
const hOf = (i) => 24 * (1 - i / TL.N);                       // rang du point (0 = il y a 24 h, N = direct) -> heures de recul
const pct = (h) => ((1 - h / 24) * 100).toFixed(3) + "%";    // position horizontale d'un instant sur la frise
(function buildTimeline() {
  /* courbe : hauteur en racine carrée du débit, pour que les heures calmes ne soient pas écrasées par les deux pics */
  const max = Math.max(...DAY.map((d) => d.tot)), y = (v) => 92 - 82 * Math.sqrt(v / max);
  const pts = DAY.map((d, i) => `${i},${y(d.tot).toFixed(2)}`).join(" L");
  let strip = "";                                             // trait du bas : charge du lien le plus sollicité, quand il est chargé ou saturé
  for (let i = 0; i < TL.N; i++) { const u = Math.max(DAY[i].load, DAY[i + 1].load); if (u > 0.6) strip += `<rect x="${i}" y="96" width="1.02" height="4" fill="${heatCol(u)}"/>`; }
  $("#tl-svg").innerHTML = `<line x1="0" x2="288" y1="${y(max)}" y2="${y(max)}" stroke="rgba(255,255,255,.12)" stroke-dasharray="3 4" vector-effect="non-scaling-stroke"/>
    <path d="M${pts} L288,92 L0,92 Z" fill="rgba(74,158,255,.13)"/>
    <path d="M${pts}" fill="none" stroke="#4A9EFF" stroke-width="2" stroke-linejoin="round" vector-effect="non-scaling-stroke"/>${strip}`;
  $("#tl-ymax").textContent = "max. " + fmtRate(max);
  $("#tl-evs").innerHTML = EVENTS.map((e) => `<span style="left:calc(${pct(e.h - e.half)} + 6px);--c:${e.col}"><i></i><b>${e.b}</b><span>${e.more}</span></span>`).join("");
  /* graduations : une toutes les 3 h, aux heures rondes */
  let ax = "";
  for (let m = Math.ceil((NOW_MIN - 1440) / 180) * 180; m < NOW_MIN - 100; m += 180) {
    const hr = ((m / 60) % 24 + 24) % 24;
    ax += `<span style="left:${pct((NOW_MIN - m) / 60)}">${hr === 0 ? "minuit" : hr + " h"}</span>`;
  }
  $("#tl-axis").innerHTML = ax + `<span class="end">maintenant</span>`;
})();
/* affiche l'instant h (heures de recul) : état de la scène, tête de lecture, libellés */
function showTime(h) {
  const changed = setTime(h), past = TL.h > 0.04;
  if (changed && focusId) { skin.setFocus(focusId); buildFocusRail(focusId); }      // la situation a changé : le détail ouvert se réorganise
  const i = Math.round((1 - TL.h / 24) * TL.N), when = whenTxt(TL.h);
  tlRange.value = i; tlRange.setAttribute("aria-valuetext", past ? `${when}, ${agoTxt(TL.h)}` : "Direct, en ce moment");
  $("#tl-head").style.left = $("#tl-after").style.left = pct(TL.h);
  $("#tl-when").textContent = when; $("#tl-ago").textContent = past ? agoTxt(TL.h) : "en ce moment";
  tl.classList.toggle("past", past); stage.classList.toggle("past", past);
  const live = $("#tl-live"); live.classList.toggle("on", !past); live.setAttribute("aria-pressed", past ? "false" : "true");
  $("span", live).textContent = past ? "Revenir au direct" : "Direct";
  $("#top-when").textContent = past ? "à " + when.replace("hier ", "") + (when.startsWith("hier") ? " hier" : "") : "en ce moment";
  $("#seg-scen").querySelectorAll("button").forEach((b) => b.classList.toggle("on", Math.abs(SHORTCUT[+b.dataset.v] - TL.h) < 0.3));
}
function setPlay(on) {
  TL.play = on; const b = $("#tl-play");
  b.setAttribute("aria-pressed", on ? "true" : "false"); $("i", b).textContent = on ? "❚❚" : "▶"; $("span", b).textContent = on ? "Pause" : "Rejouer les 24 h";
}
const stopAuto = () => { TL.goal = null; if (TL.play) setPlay(false); };
/* glisse jusqu'à un instant (raccourcis de l'en-tête, retour au direct) */
function goTo(h) { stopAuto(); if (REDUCED) showTime(h); else TL.goal = h; }
/* appelé à chaque image : fait avancer un glissement ou la relecture accélérée (24 h en 40 s) */
function tlStep(dt) {
  if (TL.goal != null) {
    const d = TL.goal - TL.h, v = Math.sign(d) * Math.max(Math.abs(d) * 6, 4) * dt;
    if (Math.abs(d) <= Math.abs(v)) { showTime(TL.goal); TL.goal = null; } else showTime(TL.h + v);
  } else if (TL.play) {
    const h = TL.h - dt * 24 / 40;
    if (h <= 0) { showTime(0); setPlay(false); } else showTime(h);
  }
}
$("#tl-play").addEventListener("click", () => {
  if (TL.play) return setPlay(false);
  TL.goal = null; if (TL.h < 0.1) showTime(24);              // depuis le direct, on repart d'il y a 24 h
  setPlay(true);
});
$("#tl-live").addEventListener("click", () => goTo(0));
tlRange.addEventListener("input", () => { stopAuto(); showTime(hOf(+tlRange.value)); });
/* souris et doigt : on calcule soi-même le point visé, pour que la tête de lecture tombe exactement sous le pointeur */
const idxAt = (e) => { const r = tlTrack.getBoundingClientRect(); return clamp(Math.round(((e.clientX - r.left) / r.width) * TL.N), 0, TL.N); };
let tlDrag = false;
function tlTip(e) {
  const tip = $("#tl-tip"), ghost = $("#tl-ghost");
  if (!e || e.pointerType !== "mouse") { tip.hidden = ghost.hidden = true; return; }
  const i = idxAt(e), d = DAY[i], w = tlTrack.clientWidth, x = (i / TL.N) * w;
  ghost.hidden = tip.hidden = false; ghost.style.left = x + "px";
  tip.innerHTML = `<b>${whenTxt(d.h)}</b> · <b>${fmtRate(d.tot)}</b> · surtout ${esc(d.top.app)}` +
    (d.load > 0.6 && d.edge ? ` · ${esc(NODES[d.edge.a].label)} ⇄ ${esc(NODES[d.edge.b].label)} ${heatWord(d.load)}` : "");
  const half = tip.offsetWidth / 2; tip.style.left = clamp(x, half, Math.max(half, w - half)) + "px";
}
tlTrack.addEventListener("pointerdown", (e) => {
  if (e.button) return;
  tlDrag = true; tlTrack.setPointerCapture(e.pointerId); stopAuto(); showTime(hOf(idxAt(e)));
  tlRange.focus({ preventScroll: true }); e.preventDefault();
});
tlTrack.addEventListener("pointermove", (e) => { if (tlDrag) showTime(hOf(idxAt(e))); tlTip(e); });
for (const ev of ["pointerup", "pointercancel"]) tlTrack.addEventListener(ev, () => (tlDrag = false));
tlTrack.addEventListener("pointerleave", () => tlTip(null));

skin.init();
resize(); showTime(0); rail();
requestAnimationFrame(frame);
