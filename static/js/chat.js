/* InfraDash — assistant en langage naturel (fenêtre flottante globale) : /api/chat/ask en flux NDJSON, sources [D#] / [L#] cliquables,
   commandes « / » (questions prêtes, choix du moteur, navigation, outils locaux) */
"use strict";

const CH = { open: false, busy: false, turns: [], status: null, ctl: null, engine: "auto", big: false, items: [], sel: 0, menuOff: null };
const CH_KEY = "infradash.chat.v1";
const CH_SUGG = {
  today: ["Qu'est-ce qui demande mon attention aujourd'hui ?", "Que s'est-il passé cette nuit ?"],
  overview: ["Qu'est-ce qui demande mon attention aujourd'hui ?", "Pourquoi ma note n'est-elle pas meilleure ?"],
  scores: ["Comment remonter ma note le plus vite ?", "Quelle catégorie pèse le plus sur la note ?"],
  machines: ["Quelle machine est la plus chargée ?", "Y a-t-il des mises à jour ou des redémarrages en attente ?"],
  containers: ["Quel conteneur consomme le plus de mémoire ?", "Quels ports sont exposés sur le LAN ?"],
  ports: ["Quels ports sont en conflit ?", "Quelles bases de données sont exposées ?"],
  vulns: ["Quelle est la faille la plus urgente à corriger ?", "Quels composants sont en fin de vie ?"],
  egress: ["Où partent mes données hors de l'UE ?", "Qui contourne mon DNS ?"],
  ai: ["Quels sont les risques principaux ?", "Quand le NAS sera-t-il plein ?"],
  planning: ["Qu'est-ce qui tourne cette nuit ?", "À quelle heure se fait la sauvegarde du homelab ?"],
  storage: ["Quand le NAS sera-t-il plein ?", "Quel disque est le plus chaud ou le plus plein ?"],
  backups: ["Mes sauvegardes sont-elles à jour ?", "Ai-je une copie hors site ?"],
  network: ["Quels domaines publics sont en erreur ?", "Quand expire le prochain certificat ?"],
  lan: ["Quels appareils inconnus sont sur le réseau ?", "Qui est connecté en Wi-Fi ?"],
  insights: ["Quelles alertes sont critiques ?", "Que dois-je corriger en premier ?"],
  journal: ["Que s'est-il passé cette nuit ?", "Y a-t-il eu des redémarrages récents ?"],
};
const CH_DEFAULT_SUGG = ["Qu'est-ce qui demande mon attention ?", "Quel conteneur consomme le plus de mémoire ?"];
const CH_ENG = { auto: "Auto", local: "IA locale", cloud: "Haiku" };

const chView = () => { const v = (location.hash || "#today").slice(1).split("/")[0]; return v === "overview" ? "today" : v; };
const chFold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const chViews = () => (CH.status && CH.status.views) || {};

/* --------------------------------------------------------------------------- commandes « / »
   q : question envoyée à l'assistant (texte ou fonction de l'argument) ; view : page dont les documents sont favorisés ;
   run : commande exécutée dans le navigateur, sans IA ; opts : valeurs proposées pour l'argument */
const CH_CMDS = [
  { n: "resume", g: "Questions", d: "Résumé de l'état de l'infra", view: "overview",
    q: "Résume l'état actuel de mon infrastructure : ce qui va bien, ce qui ne va pas, et les points à surveiller." },
  { n: "urgent", g: "Questions", d: "Ce qui demande une action maintenant", view: "insights",
    q: "Qu'est-ce qui demande une action de ma part maintenant ? Classe par urgence, du plus grave au moins grave." },
  { n: "page", g: "Questions", d: "Explique la page affichée", view: "@",
    q: () => `Explique ce que montre la page « ${chViews()[chView()] || chView()} » et ce que je dois en retenir.` },
  { n: "failles", g: "Questions", d: "Vulnérabilités à corriger en priorité", view: "vulns",
    q: "Quelles vulnérabilités dois-je corriger en priorité, et comment ?" },
  { n: "conteneurs", g: "Questions", d: "Conteneurs arrêtés, en erreur ou gourmands", view: "containers",
    q: "Quels conteneurs sont arrêtés, en erreur ou anormalement gourmands en mémoire ou en CPU ?" },
  { n: "disques", g: "Questions", d: "Espace, santé et température des disques", view: "storage",
    q: "Fais le point sur mes disques : espace libre, santé SMART, température, et date de remplissage prévue." },
  { n: "sauvegardes", g: "Questions", d: "Fraîcheur et couverture des sauvegardes", view: "backups",
    q: "Mes sauvegardes sont-elles à jour et complètes ? Qu'est-ce qui n'est pas sauvegardé ?" },
  { n: "reseau", g: "Questions", d: "Domaines, certificats, appareils inconnus", view: "network",
    q: "Fais le point sur mon réseau : domaines publics en erreur, certificats proches de l'expiration, appareils inconnus." },
  { n: "nuit", g: "Questions", d: "Ce qui s'est passé cette nuit", view: "journal",
    q: "Que s'est-il passé cette nuit : tâches planifiées, redémarrages, erreurs ?" },
  { n: "machine", g: "Questions", arg: "<nom>", d: "Point complet sur une machine", view: "machines",
    opts: () => [["homelab", "Debian, supervision"], ["nas", "Unraid, stockage"], ["clawhost", "Ubuntu, OpenClaw"]].map(([v, l]) => ({ v, l })),
    q: (a) => `Fais le point sur ${a || "mes machines"} : charge, mémoire, disques, mises à jour en attente, alertes.` },
  { n: "logs", g: "Questions", arg: "<service>", d: "Erreurs récentes dans les logs",
    q: (a) => (a ? `Quelles erreurs récentes apparaissent dans les logs de ${a} ?` : "Quelles erreurs récentes apparaissent dans les logs ?") },
  { n: "haiku", g: "Moteur", arg: "<question>", need: true, d: "Poser une question à Claude Haiku", engine: "cloud", q: (a) => a },
  { n: "local", g: "Moteur", arg: "<question>", need: true, d: "Poser une question à l'IA locale", engine: "local", q: (a) => a },
  { n: "moteur", g: "Moteur", arg: "auto|local|haiku", need: true, d: "Choisir le moteur par défaut",
    opts: () => [["auto", "IA locale, puis Haiku en secours"], ["local", "IA locale uniquement"], ["haiku", "Claude Haiku (API Anthropic)"]].map(([v, l]) => ({ v, l })),
    run: (a, raw) => {
      const e = { auto: "auto", local: "local", haiku: "cloud", cloud: "cloud" }[chFold(a)];
      if (!e) return chNote(raw, `Moteur inconnu : « ${a} ». Choix possibles : auto, local, haiku.`, true);
      if (e === "cloud" && CH.status && !CH.status.cloud) return chNote(raw, "Haiku n'est pas configuré (clé API absente).", true);
      chEngine(e); chNote(raw, `Moteur par défaut : ${CH_ENG[e]}.`);
    } },
  { n: "aller", g: "Outils", arg: "<page>", need: true, d: "Ouvrir une page du dashboard",
    opts: () => Object.entries(chViews()).map(([v, l]) => ({ v, l })),
    run: (a, raw) => {
      const f = chFold(a), vs = Object.entries(chViews());
      const hit = vs.find(([k]) => k === f) || vs.find(([k, l]) => chFold(l).startsWith(f)) || vs.find(([k, l]) => k.startsWith(f) || chFold(l).includes(f));
      if (!hit) return chNote(raw, `Page introuvable : « ${a} ».`, true);
      location.hash = "#" + hit[0]; chNote(raw, `Page ouverte : ${hit[1]}.`);
      if (matchMedia("(max-width: 640px)").matches) chToggle(false);
    } },
  { n: "copier", g: "Outils", d: "Copier la dernière réponse",
    run: async (a, raw) => {
      const t = [...CH.turns].reverse().find((x) => x.a && !x.sys);
      if (!t) return chNote(raw, "Aucune réponse à copier.", true);
      chNote(raw, (await chCopy(chPlain(t.a))) ? "Dernière réponse copiée dans le presse-papiers." : "Copie refusée par le navigateur.", false);
    } },
  { n: "statut", g: "Outils", d: "État de l'assistant : modèles, index, quota",
    run: async (a, raw) => { await chStatus(); CH.turns.push({ sys: "statut", cmd: raw, data: CH.status }); chSave(); chPaint(true); } },
  { n: "nouveau", g: "Outils", alias: ["effacer", "clear"], d: "Nouvelle conversation", run: () => chClear() },
  { n: "aide", g: "Outils", alias: ["help", "?"], d: "Liste des commandes",
    run: (a, raw) => { CH.turns.push({ sys: "aide", cmd: raw }); chSave(); chPaint(true); } },
];
const chCmd = (name) => CH_CMDS.find((c) => c.n === name || (c.alias || []).includes(name));

function chRun(raw) {
  const v = (raw || "").trim(); if (!v) return;
  if (!v.startsWith("/")) return chSend(v);
  const m = /^\/(\S*)\s*([\s\S]*)$/.exec(v), name = chFold(m[1]), arg = m[2].trim();
  const c = chCmd(name);
  if (!c) return chNote(v, `Commande inconnue : /${name}. Tapez /aide pour la liste.`, true);
  if (c.need && !arg) return chNote(v, `Utilisation : /${c.n} ${c.arg}`, true);
  if (c.run) return c.run(arg, v);
  chSend(typeof c.q === "function" ? c.q(arg) : c.q, c.engine, c.view === "@" ? chView() : c.view, v);
}

function chNote(cmd, text, bad) { CH.turns.push({ sys: "note", cmd, text, bad: !!bad }); chSave(); chPaint(true); }

/* menu d'autocomplétion : liste des commandes, puis valeurs de l'argument */
function chMenu() {
  const inp = $("#chat-in"), box = $("#chat-cmds"), v = inp.value;
  const m = /^\/(\S*)(\s+([^\n]*))?$/.exec(v);
  let items = [];
  if (m && CH.menuOff !== v && !CH.busy) {
    const name = chFold(m[1]);
    if (m[2] === undefined) {
      const starts = CH_CMDS.filter((c) => c.n.startsWith(name) || (c.alias || []).some((a) => a.startsWith(name)));
      const inside = CH_CMDS.filter((c) => !starts.includes(c) && name && (c.n.includes(name) || chFold(c.d).includes(name)));
      items = [...starts, ...inside].map((c) => ({ k: "cmd", c }));
    } else {
      const c = chCmd(name), arg = chFold(m[3] || "").trim();
      const rank = (o) => (o.v.startsWith(arg) ? 0 : chFold(o.l).split(/[^a-z0-9]+/).some((w) => w.startsWith(arg)) ? 1 : 2);
      if (c && c.opts) items = c.opts().filter((o) => !arg || rank(o) < 2).sort((a, b) => rank(a) - rank(b)).map((o) => ({ k: "opt", c, o }));
      if (c && !items.length) items = [{ k: "hint", c }];
    }
  }
  CH.items = items; CH.sel = Math.min(CH.sel, Math.max(0, items.length - 1));
  box.hidden = !items.length;
  if (!items.length) return;
  let g = "";
  box.innerHTML = items.map((it, i) => {
    const c = it.c; let h = "";
    if (it.k === "cmd" && c.g !== g) { g = c.g; h += `<div class="grp">${esc(g)}</div>`; }
    if (it.k === "cmd") h += `<div class="chat-cmd${i === CH.sel ? " on" : ""}" data-k="${i}" role="option"><span class="n">/${esc(c.n)}${c.arg ? ` <em>${esc(c.arg)}</em>` : ""}</span><span class="d">${esc(c.d)}</span></div>`;
    else if (it.k === "opt") h += `<div class="chat-cmd${i === CH.sel ? " on" : ""}" data-k="${i}" role="option"><span class="n">${esc(it.o.v)}</span><span class="d">${esc(it.o.l)}</span></div>`;
    else h += `<div class="chat-cmd hint"><span class="n">/${esc(c.n)}${c.arg ? ` <em>${esc(c.arg)}</em>` : ""}</span><span class="d">${esc(c.d)} · Entrée pour lancer</span></div>`;
    return h;
  }).join("");
  $(".chat-cmd.on", box)?.scrollIntoView({ block: "nearest" });
}

function chPick(it) {
  const inp = $("#chat-in");
  if (it.k === "cmd" && it.c.arg) { inp.value = `/${it.c.n} `; CH.sel = 0; chMenu(); chInput(); inp.focus(); return; }
  const raw = it.k === "opt" ? `/${it.c.n} ${it.o.v}` : it.k === "cmd" ? `/${it.c.n}` : inp.value;
  inp.value = ""; chInput(); chRun(raw);
}

/* --------------------------------------------------------------------------- conversation */
function chLoad() {
  try { const d = JSON.parse(sessionStorage.getItem(CH_KEY) || "null"); if (d && Array.isArray(d.turns)) CH.turns = d.turns.filter((t) => t && (t.q || t.sys)); } catch (e) { /* stockage indisponible : la conversation reste en mémoire */ }
}
function chSave() {
  try { sessionStorage.setItem(CH_KEY, JSON.stringify({ turns: CH.turns.filter((t) => !t.pending).slice(-12) })); } catch (e) { /* idem */ }
}
function chClear() { CH.ctl?.abort(); CH.turns = []; chSave(); chPaint(); $("#chat-in").focus(); }

const chPlain = (txt) => String(txt || "").replace(/\s?\[[DL]\d+\]/g, "").replace(/\*\*([^*\n]+)\*\*/g, "$1").replace(/`([^`\n]+)`/g, "$1");
function chCopyOld(txt) {
  const ta = document.createElement("textarea"); ta.value = txt; ta.style.cssText = "position:fixed;top:0;left:0;opacity:0"; document.body.appendChild(ta); ta.select();
  let ok = false; try { ok = document.execCommand("copy"); } catch (e) { /* refusé */ }
  ta.remove(); return ok;
}
async function chCopy(txt) {   // le presse-papiers moderne exige HTTPS : en HTTP sur le LAN, repli sur execCommand
  if (navigator.clipboard && window.isSecureContext) { try { await navigator.clipboard.writeText(txt); return true; } catch (e) { /* repli */ } }
  return chCopyOld(txt);
}

/* texte de réponse → HTML : échappé d'abord, puis gras / code / listes / pastilles de citation */
function chFmt(txt) {
  const h = esc(txt).replace(/\*\*([^*\n]+)\*\*/g, "<b>$1</b>").replace(/`([^`\n]+)`/g, "<code>$1</code>")
    .replace(/\[([DL]\d+)\]/g, (m, id) => `<a href="#" class="cite" data-cite="${id}">${id}</a>`);
  const out = []; let list = false;
  for (const l of h.split("\n")) {
    const m = /^\s*(?:[-•*]|\d+[.)])\s+(.*)$/.exec(l);
    if (m) { if (!list) { out.push("<ul>"); list = true; } out.push(`<li>${m[1]}</li>`); }
    else { if (list) { out.push("</ul>"); list = false; } if (l.trim()) out.push(`<p>${l}</p>`); }
  }
  if (list) out.push("</ul>");
  return out.join("");
}

function chSources(t) {
  const cited = new Set(t.cited || []);
  const all = [...(t.sources || []), ...(t.logs || []).map((e) => ({ id: e.id, title: "Extrait de logs (Loki)", text: e.text, view: "" }))];
  if (!all.length) return "";
  all.sort((a, b) => cited.has(b.id) - cited.has(a.id));
  return `<details class="cm-src"><summary><svg><use href="#i-chev"/></svg>${all.length} sources${cited.size ? ` · ${cited.size} citée${cited.size > 1 ? "s" : ""}` : ""}</summary><div class="cm-src-list">`
    + all.map((s) => `<div class="cm-s ${cited.has(s.id) ? "cited" : ""}" data-sid="${esc(s.id)}"><span class="id">${esc(s.id)}</span><span class="t">${esc(s.title)}</span>`
      + `${s.view ? `<a class="go" href="#${esc(s.view)}" data-go>${esc(chViews()[s.view] || s.view)} →</a>` : ""}<span class="x">${esc(s.text)}</span></div>`).join("") + "</div></details>";
}

function chQ(t) {
  if (!t.cmd) return `<div class="cm-q">${esc(t.q)}</div>`;
  const m = /^(\/\S*)\s*([\s\S]*)$/.exec(t.cmd);
  const exp = t.q && t.q !== m[2] ? `<span class="exp">${esc(t.q)}</span>` : "";
  return `<div class="cm-q"><span class="cmd">${esc(m[1])}</span>${esc(m[2])}${exp}</div>`;
}

function chSysBody(t) {
  if (t.sys === "note") return `<div class="cm-sys"${t.bad ? ' style="color:var(--warn)"' : ""}>${esc(t.text)}</div>`;
  if (t.sys === "aide") {
    return `<div class="cm-sys"><h4>Commandes</h4><div class="cm-help">${CH_CMDS.map((c) => `<button data-fill="/${esc(c.n)}${c.arg ? " " : ""}">/${esc(c.n)}</button><span>${esc(c.d)}${c.arg ? ` <em>${esc(c.arg)}</em>` : ""}</span>`).join("")}</div>`
      + `<div style="margin-top:8px;color:var(--faint);font-size:11.5px">Tab complète, ↑ ↓ choisit, Entrée lance. Ctrl+K ouvre ou ferme la fenêtre, / l'ouvre depuis n'importe quelle page.</div></div>`;
  }
  if (t.sys === "statut") {
    const s = t.data;
    if (!s) return '<div class="cm-sys" style="color:var(--warn)">Statut indisponible.</div>';
    const row = (k, v) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`;
    return `<div class="cm-sys"><h4>État de l'assistant</h4><dl>${row("IA locale", s.local_model)}${row("Haiku", s.cloud ? `${s.cloud_model} · ${s.cloud_left} questions restantes aujourd'hui` : "non configuré")}`
      + `${row("Index", `${s.docs} documents`)}${row("Moteur par défaut", CH_ENG[CH.engine])}${(s.errors || []).length ? row("Erreurs", s.errors.join(" · ")) : ""}</dl></div>`;
  }
  return "";
}

const CH_AV = '<div class="chat-av"><svg><use href="#i-spark"/></svg></div>';

function chTurn(t, i) {
  if (t.sys) return `${chQ({ cmd: t.cmd })}<div class="cm-row">${CH_AV}<div class="cm-body">${chSysBody(t)}</div></div>`;
  let h = "";
  (t.notices || []).forEach((n) => { h += `<div class="cm-notice">⚠ ${esc(n)}</div>`; });
  if (t.error) h += `<div class="cm-err">${esc(t.error)}</div>`;
  else if (t.a) h += `<div class="cm-a${t.pending ? " streaming" : ""}">${chFmt(t.a)}</div>`;
  else if (t.pending) h += `<div class="cm-wait"><span class="cm-dots"><i></i><i></i><i></i></span>${t.sources ? `Lecture de ${t.sources.length} documents…` : "Recherche dans les données collectées…"}</div>`;
  if (t.stopped) h += '<div class="cm-warn">Réponse interrompue.</div>';
  if (t.done && t.uncited && t.a) h += '<div class="cm-warn">Aucune source citée : à vérifier dans les sources ci-dessous.</div>';
  if (t.dropped) h += `<div class="cm-warn">${t.dropped} citation(s) inexistante(s) retirée(s).</div>`;
  if (!t.pending) {
    const meta = [];
    if (t.model) meta.push(`<span class="eng ${t.engine === "cloud" ? "cloud" : ""}">${t.engine === "cloud" ? "Claude Haiku" : "IA locale"} · ${esc(t.model)}</span>`);
    if (t.dur) meta.push(`<span>${nf1.format(t.dur)} s</span>`);
    if (t.redacted) meta.push('<span title="Adresses IP publiques et MAC masquées avant envoi">masqué</span>');
    if (t.a) meta.push(`<button class="cm-act ico" data-copy="${i}" title="Copier la réponse" aria-label="Copier la réponse"><svg><use href="#i-copy"/></svg></button>`);
    if (t.canCloud) meta.push(`<button class="cm-act" data-recloud="${i}"><svg><use href="#i-spark"/></svg>Redemander à Haiku</button>`);
    if (meta.length) h += `<div class="cm-meta">${meta.join("")}</div>`;
  }
  return `${chQ(t)}<div class="cm-row"><div class="chat-av${t.pending ? " live" : ""}"><svg><use href="#i-spark"/></svg></div><div class="cm-body">${h}${chSources(t)}</div></div>`;
}

function chHello() {
  const qs = CH_SUGG[chView()] || CH_DEFAULT_SUGG, chev = '<svg><use href="#i-chev"/></svg>';
  const cmds = [["urgent", "Ce qui demande une action maintenant"], ["resume", "Résumé de l'état de l'infra"], ["page", "Explique la page affichée"]];
  return `<div class="chat-hello">${CH_AV.replace("chat-av", "chat-av lg")}<h3>Que voulez-vous savoir ?</h3>
    <p>Je réponds à partir de tout ce que le dashboard collecte (machines, conteneurs, disques, réseau, failles, sauvegardes, logs) et je cite mes sources.</p>
    <div class="chat-sugg">${qs.map((q) => `<button data-q="${esc(q)}"><span class="grow">${esc(q)}</span>${chev}</button>`).join("")}
    ${cmds.map(([n, d]) => `<button data-run="/${n}"><span class="k">/${n}</span><span class="grow">${esc(d)}</span>${chev}</button>`).join("")}</div></div>`;
}

function chPaint(scroll) {
  const log = $("#chat-log"); if (!log) return;
  const open = new Set($$("#chat-log details[open]").map((d) => d.closest("[data-i]")?.dataset.i));
  const near = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  log.innerHTML = CH.turns.length ? CH.turns.map((t, i) => `<div class="cm" data-i="${i}">${chTurn(t, i)}</div>`).join("") : chHello();
  $$("#chat-log [data-i]").forEach((el) => { if (open.has(el.dataset.i)) $("details", el)?.setAttribute("open", ""); });
  if (scroll || near) log.scrollTop = log.scrollHeight;
  $("#chat").classList.toggle("busy", CH.busy);
  chInput();
}

function chInput() {   // bouton d'envoi : flèche, carré « Stop » pendant une réponse, grisé si rien à envoyer
  const inp = $("#chat-in"), b = $("#chat-send");
  inp.style.height = "auto"; inp.style.height = Math.min(140, inp.scrollHeight) + "px";
  b.classList.toggle("stop", CH.busy); b.disabled = !CH.busy && !inp.value.trim();
  b.innerHTML = `<svg><use href="#i-${CH.busy ? "stop" : "send"}"/></svg>`;
  b.title = CH.busy ? "Arrêter la réponse" : "Envoyer (Entrée)"; b.setAttribute("aria-label", CH.busy ? "Arrêter" : "Envoyer");
}

function chPaintAnswer(i) {   // pendant le flux : seule la réponse est redessinée (les sources ouvertes restent ouvertes)
  const el = $(`#chat-log [data-i="${i}"] .cm-body`); const t = CH.turns[i]; if (!el) return chPaint();
  const log = $("#chat-log"); const near = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
  let a = $(".cm-a", el);
  if (!a) { el.querySelector(".cm-wait")?.remove(); a = document.createElement("div"); a.className = "cm-a streaming"; el.prepend(a); }
  a.innerHTML = chFmt(t.a);
  if (near) log.scrollTop = log.scrollHeight;
}

function chHandle(t, i, ev) {
  if (ev.type === "start") {
    Object.assign(t, { sources: ev.sources, logs: ev.logs, engine: ev.engine, model: ev.model, notices: ev.notices, redacted: ev.redacted });
    chPaint(true);
  } else if (ev.type === "delta") {
    t.a += ev.text; chPaintAnswer(i);
  } else if (ev.type === "done") {
    Object.assign(t, { a: ev.answer, cited: ev.cited, uncited: ev.uncited, dropped: ev.dropped_citations, dur: ev.duration_s, engine: ev.engine, model: ev.model, canCloud: ev.can_cloud, done: true });
  } else if (ev.type === "error") {
    t.error = ev.error; t.canCloud = ev.can_cloud;
  }
}

async function chSend(q, engine, view, cmd) {
  if (CH.busy) return;
  q = (q || "").trim().slice(0, 500); if (!q) return;
  engine = engine || CH.engine;
  if (engine === "cloud" && CH.status && !CH.status.cloud) return chNote(cmd || q, "Haiku n'est pas configuré (clé API absente) : question non envoyée.", true);
  const history = CH.turns.filter((x) => x.a && x.done && !x.error).slice(-3).map((x) => ({ q: x.q, a: x.a }));
  const t = { q, cmd, view: view || "", a: "", pending: true }; CH.turns.push(t);
  const i = CH.turns.length - 1;
  CH.busy = true; CH.ctl = new AbortController(); chMenu(); chPaint(true);
  try {
    const r = await fetch("/api/chat/ask", { method: "POST", signal: CH.ctl.signal, headers: { "Content-Type": "application/json", "X-InfraDash": "1" },
      body: JSON.stringify({ question: q, engine, view: view || chView(), history }) });
    if (!r.ok) throw new Error("HTTP " + r.status);
    const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "";
    for (;;) {
      const { done, value } = await rd.read(); if (done) break;
      buf += dec.decode(value, { stream: true });
      let k;
      while ((k = buf.indexOf("\n")) >= 0) { const line = buf.slice(0, k).trim(); buf = buf.slice(k + 1); if (line) chHandle(t, i, JSON.parse(line)); }
    }
    if (!t.done && !t.error && !t.a) t.error = "Aucune réponse reçue.";
  } catch (e) {
    if (e.name === "AbortError") t.stopped = true; else if (!t.done) t.error = "Connexion interrompue : " + e.message;
  }
  t.pending = false; CH.busy = false; CH.ctl = null; chSave(); chPaint(true);
  if (!CH.open && CH.turns.includes(t)) $("#chat-dot").hidden = false;   // réponse arrivée fenêtre fermée
  if (CH.open) chStatus();   // quota Haiku à jour
}

/* --------------------------------------------------------------------------- moteur, statut, fenêtre */
function chEngine(e) {
  CH.engine = e;
  $$("#chat-engine [data-eng]").forEach((b) => { const on = b.dataset.eng === e; b.classList.toggle("on", on); b.setAttribute("aria-checked", on); });
  try { localStorage.setItem("infradash.chat.engine", e); } catch (err) { /* ignoré */ }
}

async function chStatus() {
  try {
    CH.status = await (await fetch("/api/chat/status")).json();
    const s = CH.status, b = $('#chat-engine [data-eng="cloud"]');
    b.disabled = !s.cloud;
    b.innerHTML = s.cloud ? `Haiku<small>${s.cloud_left}</small>` : "Haiku";
    b.title = s.cloud ? `Claude Haiku (API Anthropic) : ${s.cloud_left} questions restantes aujourd'hui. IP publiques et MAC masquées avant envoi.` : "Haiku non configuré (clé API absente)";
    $("#chat-sub").textContent = `${s.local_model} · ${s.docs} documents indexés`;
    $("#chat-led").className = "chat-led " + ((s.errors || []).length ? "" : "ok");
    if (!s.cloud && CH.engine === "cloud") chEngine("auto");
    if ($("#chat-in").value.startsWith("/")) chMenu();   // les pages proposées par /aller viennent du statut
  } catch (e) { $("#chat-sub").textContent = "Statut indisponible"; $("#chat-led").className = "chat-led bad"; }
}

function chToggle(open) {
  CH.open = open === undefined ? !CH.open : open;
  $("#chat").hidden = !CH.open; $("#chat-fab").hidden = CH.open;
  if (CH.open) { $("#chat-dot").hidden = true; chStatus(); chPaint(true); setTimeout(() => $("#chat-in").focus(), 80); }
  else { $("#chat-cmds").hidden = true; $("#chat-fab").focus({ preventScroll: true }); }
}

function chBig(on) {
  CH.big = on; $("#chat").classList.toggle("big", on);
  const b = $("#chat-max"); b.innerHTML = `<svg><use href="#i-${on ? "shrink" : "expand"}"/></svg>`; b.title = on ? "Réduire" : "Agrandir"; b.setAttribute("aria-label", b.title);
  try { localStorage.setItem("infradash.chat.big", on ? "1" : ""); } catch (e) { /* ignoré */ }
}

const chEditable = (el) => el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));

function chInit() {
  if (!$("#chat")) return;
  chLoad();
  let e0 = "auto", big = false;
  try { e0 = localStorage.getItem("infradash.chat.engine") || "auto"; big = !!localStorage.getItem("infradash.chat.big"); } catch (e) { /* ignoré */ }
  chEngine(CH_ENG[e0] ? e0 : "auto"); chBig(big);
  $("#chat-engine").addEventListener("click", (e) => { const b = e.target.closest("[data-eng]"); if (b && !b.disabled) chEngine(b.dataset.eng); });
  $("#chat-fab").addEventListener("click", () => chToggle(true));
  $("#chat-close").addEventListener("click", () => chToggle(false));
  $("#chat-new").addEventListener("click", chClear);
  $("#chat-max").addEventListener("click", () => chBig(!CH.big));

  const inp = $("#chat-in");
  const go = () => { if (CH.busy) { CH.ctl?.abort(); return; } const v = inp.value; if (!v.trim()) return; inp.value = ""; CH.menuOff = null; chMenu(); chInput(); chRun(v); };
  $("#chat-form").addEventListener("submit", (e) => { e.preventDefault(); go(); });
  inp.addEventListener("input", () => { if (CH.menuOff !== inp.value) CH.menuOff = null; CH.sel = 0; chMenu(); chInput(); });
  inp.addEventListener("keydown", (e) => {
    const menu = !$("#chat-cmds").hidden && CH.items.length, it = CH.items[CH.sel];
    if (menu && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault(); const n = CH.items.length; CH.sel = (CH.sel + (e.key === "ArrowDown" ? 1 : n - 1)) % n; chMenu();
    } else if (menu && e.key === "Tab" && it && it.k !== "hint") {
      e.preventDefault(); inp.value = it.k === "opt" ? `/${it.c.n} ${it.o.v}` : `/${it.c.n}${it.c.arg ? " " : ""}`; CH.sel = 0; chMenu(); chInput();
    } else if (menu && e.key === "Escape") {
      e.preventDefault(); e.stopPropagation(); CH.menuOff = inp.value; chMenu();
    } else if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
      e.preventDefault();
      if (CH.busy) return;   // seul le bouton « Stop » interrompt une réponse : on peut préparer la question suivante
      if (menu && it && it.k !== "hint") chPick(it); else go();
    } else if (e.key === "ArrowUp" && !inp.value) {   // rappel de la dernière question
      const last = [...CH.turns].reverse().find((t) => t.q || t.cmd);
      if (last) { e.preventDefault(); inp.value = last.cmd || last.q; chMenu(); chInput(); }
    }
  });
  inp.addEventListener("blur", () => setTimeout(() => { if (document.activeElement !== inp) $("#chat-cmds").hidden = true; }, 120));
  inp.addEventListener("focus", chMenu);
  $("#chat-cmds").addEventListener("mousedown", (e) => {
    const r = e.target.closest("[data-k]"); e.preventDefault();
    if (r) chPick(CH.items[+r.dataset.k]);
  });
  $("#chat-cmds").addEventListener("mousemove", (e) => {
    const r = e.target.closest("[data-k]"); if (r && +r.dataset.k !== CH.sel) { CH.sel = +r.dataset.k; $$("#chat-cmds .chat-cmd").forEach((x) => x.classList.toggle("on", x === r)); }
  });

  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {   // Ctrl+K : la recherche factuelle de l'en-tête ; l'assistant reste sur « / »
      e.preventDefault(); const q = $("#q");
      if (q && !CH.open) { q.focus(); q.select(); } else chToggle(!CH.open);
    }
    else if (e.key === "Escape" && CH.open) chToggle(false);
    else if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !CH.open && !chEditable(e.target)) {   // « / » ouvre la fenêtre sur le menu des commandes
      e.preventDefault(); chToggle(true); inp.value = "/"; CH.sel = 0; chMenu(); chInput();
    }
  });
  $("#chat-log").addEventListener("click", async (e) => {
    const c = e.target.closest("[data-cite]");
    if (c) {
      e.preventDefault();
      const turn = c.closest("[data-i]"); const d = $("details", turn); if (d) d.open = true;
      $$(".cm-s.on", turn).forEach((x) => x.classList.remove("on"));
      const s = $(`.cm-s[data-sid="${c.dataset.cite}"]`, turn); if (s) { s.classList.add("on"); s.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
      return;
    }
    const b = e.target.closest("[data-q],[data-run],[data-fill],[data-copy],[data-recloud],[data-go]"); if (!b) return;
    if (b.dataset.q) chSend(b.dataset.q);
    else if (b.dataset.run) chRun(b.dataset.run);
    else if (b.dataset.fill) { inp.value = b.dataset.fill; inp.focus(); CH.sel = 0; chMenu(); chInput(); }
    else if (b.dataset.copy) {
      const ok = await chCopy(chPlain(CH.turns[+b.dataset.copy]?.a));
      b.innerHTML = ok ? "✓" : "✗"; setTimeout(() => { b.innerHTML = '<svg><use href="#i-copy"/></svg>'; }, 1400);
    } else if (b.dataset.recloud) { const t = CH.turns[+b.dataset.recloud]; if (t) chSend(t.q, "cloud", t.view); }
    else if (b.hasAttribute("data-go") && matchMedia("(max-width: 640px)").matches) chToggle(false);
  });
  window.addEventListener("hashchange", () => { if (!CH.turns.length) chPaint(); });
  chPaint(true);
}
document.addEventListener("DOMContentLoaded", chInit);
