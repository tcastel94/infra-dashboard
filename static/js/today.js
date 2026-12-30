/* InfraDash — accueil « Aujourd'hui » : une ligne par machine, file « À faire » (derived.todo, voir infradash/todo.py) avec
   panneau de détail et statuts Fait / Plus tard / Ignoré, topologie animée compacte, résumé du journal (derived.digest),
   tâches lourdes de la nuit, tendances ; recherche factuelle de l'en-tête (Ctrl+K), sans IA.
   Chargé après views.js et lan.js : s'enregistre dans RENDER sans les modifier. Tout texte dynamique passe par esc(). */
"use strict";
(function () {
  const TD = { topo: null, open: null, later: localStorage.getItem("infradash.todo.later") === "1", busy: null, qT: null };
  const now = () => Date.now() / 1000;
  const fold = (s) => String(s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const HOSTS = { homelab: "Homelab", nas: "NAS Unraid", clawhost: "clawhost" };
  const URG = { now: ["Maintenant", "crit"], week: ["Cette semaine", "warn"], later: ["Quand tu veux", "info"] };
  const BIND = { all: "toutes les interfaces", lan: "LAN", local: "local", tailscale: "Tailscale" };

  /* ---------- lignes machines ---------- */
  const chip = (k, v, cls = "") => (v == null || v === "" ? null : { k, v: String(v), cls });
  const pchip = (k, v, warn = 75, crit = 90) => (v == null || isNaN(v) ? null : chip(k, nf0.format(v) + " %", v >= crit ? "crit" : v >= warn ? "warn" : ""));
  const chipHTML = (c) => `<span class="chip ${c.cls}">${c.k ? esc(c.k) + " " : ""}<b>${esc(c.v)}</b></span>`;
  const chipText = (c) => (c.k ? c.k + " " : "") + c.v;

  function machineRows() {
    const lv = L(), sl = SL(), rows = [];
    const h = lv.homelab || {}, hs = sl.homelab || {}, apt = sl.homelab_apt || {};
    const rootPct = h.root_fs ? 100 * (1 - h.root_fs.free / h.root_fs.size) : null;
    rows.push({ id: "homelab", name: "Homelab", state: h.down ? "crit" : h.cpu != null ? "ok" : "mute",
      sub: `192.168.2.4 · DNS et supervision du réseau${h.uptime ? " · depuis " + fmtDur(h.uptime) : ""}`,
      chips: [pchip("CPU", h.cpu), pchip("RAM", h.mem), pchip("Disque", rootPct),
        h.temps && h.temps.cpu != null ? chip("", nf0.format(h.temps.cpu) + " °C", h.temps.cpu >= 85 ? "crit" : h.temps.cpu >= 72 ? "warn" : "") : null,
        chip("Conteneurs", (lv.homelab_containers || []).length), lv.dns ? chip("DNS", lv.dns.ok ? lv.dns.ms + " ms" : "KO", lv.dns.ok ? "" : "crit") : null,
        hs.reboot_required ? chip("", "redémarrage en attente", "warn") : null, apt.pending ? chip("MAJ", apt.pending) : null] });
    const n = lv.nas || {}, ns = sl.nas || {}, disks = ns.disks || {};
    let used = 0, size = 0; const pools = [];
    Object.entries(disks).forEach(([k, d]) => {
      if (d.fsSize && d.type === "Data") { size += +d.fsSize; used += d.fsSize - d.fsFree; }
      if (d.type === "Cache" && +d.fsSize) pools.push(pchip(k === "cache" ? "Cache" : k.charAt(0).toUpperCase() + k.slice(1), 100 * (1 - d.fsFree / d.fsSize), 80, 90));
    });
    const arr = n.array || {}, parity = +arr.mdResyncPos > 0 ? (100 * arr.mdResyncPos) / (arr.mdResyncSize || arr.mdResync) : null;
    const nc = lv.nas_containers || [], run = nc.filter((c) => c.state === "running").length;
    const bad = nc.filter((c) => c.state !== "running" || (c.health || "") === "unhealthy");
    const gpu = ns.gpu, ups = ns.ups || {}, up = ns.uptime || (sl.nas_sched || {}).uptime;
    rows.push({ id: "nas", name: "NAS Unraid", state: n.down ? "crit" : n.cpu != null ? "ok" : "mute",
      sub: `192.168.2.3 · stockage, médias, applis${up ? " · redémarré " + ago(now() - up) : ""}`,
      chips: [pchip("CPU", n.cpu), pchip("RAM", n.mem), size ? pchip("Array", (100 * used) / size, 80, 90) : null, ...pools,
        chip("Conteneurs", `${run} / ${nc.length}`), bad.length ? chip("", `${bad.length} arrêté${bad.length > 1 ? "s" : ""} ou unhealthy`, "warn") : null,
        parity != null ? chip("Parité", nf1.format(parity) + " %", "warn") : null,
        gpu ? chip("GPU", `${nf0.format(gpu.util || 0)} % · ${nf0.format(gpu.temp || 0)} °C`) : null,
        ups.STATUS ? chip("Onduleur", /ONLINE/.test(ups.STATUS) ? String(ups.BCHARGE || "en ligne").replace(/\.0? Percent/, " %") : ups.STATUS, /ONLINE/.test(ups.STATUS) ? "ok" : "crit") : null],
      bad: bad.map((c) => c.name) });
    const c = lv.clawhost || {}, cs = sl.claw_ssh || {}, pr = c.probes || [], m = c.metrics || null, ko = pr.filter((p) => !p.up);
    const chain = ((D().backups || {}).chains || []).find((x) => x.id === "clawhost");
    rows.push({ id: "clawhost", name: "clawhost", state: c.up ? "ok" : c.t ? "crit" : "mute",
      sub: `192.168.2.5 · agent OpenClaw, NetScan${m && m.uptime ? " · depuis " + fmtDur(m.uptime) : ""}`,
      chips: [m ? pchip("CPU", m.cpu) : null, m ? pchip("RAM", m.mem) : null, c.ping != null ? chip("Ping", nf1.format(c.ping) + " ms") : null,
        pr.length ? chip("Services", `${pr.length - ko.length} / ${pr.length}`, ko.length ? "warn" : "ok") : null,
        ...ko.map((p) => chip("", `${p.name || p.port} KO`, "crit")),
        cs.n_upgradable ? chip("MAJ", `${cs.n_upgradable}${cs.reboot_required ? " + redémarrage" : ""}`, cs.reboot_required ? "warn" : "") : null,
        chain && chain.last_time ? chip("Sauvegarde", ago(chain.last_time).replace("il y a ", ""), chain.status === "ok" ? "ok" : "warn") : null] });
    // machine muette : tempo-pi dit si l'arrêt est prévu (jour rouge) ; ses derniers chiffres sont périmés, on ne les montre pas
    const tp = (D().tempo || {}).hosts || {};
    rows.forEach((r) => {
      const v = tp[r.id];
      if (v && r.state === "crit") { r.sub = v.txt; r.chips = [chip("", v.etat === "prevu" ? "éteint, prévu" : v.etat === "a_confirmer" ? "à confirmer" : "ne répond pas", v.etat === "prevu" ? "" : "crit")]; if (v.etat === "prevu") { r.state = "mute"; r.off = true; } }
      r.chips = r.chips.filter(Boolean);
    });
    return rows;
  }
  function renderMachines() {
    const rows = machineRows();
    setHTML($("#td-machines"), rows.map((r) => `<a class="td-machine" href="#machines" data-host="${r.id}"><div class="td-mname"><span class="dot ${r.state}"></span><div><b>${esc(r.name)}</b><div class="cell-sub">${esc(r.sub)}</div></div></div><div class="td-chips">${r.chips.map(chipHTML).join("")}</div></a>`).join(""));
    const conts = allContainers().filter((c) => !c.inventory);
    $("#td-mach-sub").textContent = `${rows.filter((r) => r.state === "ok").length} / 3 en ligne${rows.some((r) => r.off) ? ` · ${rows.filter((r) => r.off).length} à l'arrêt, prévu` : ""} · ${conts.filter((c) => c.state === "running").length} conteneurs actifs sur ${conts.length}`;
  }

  /* ---------- file « À faire » ---------- */
  const findItem = (key) => { const t = D().todo || {}; return (t.items || []).concat(t.parked || []).find((i) => i.key === key); };
  /* bouton de la ligne : choisi par le serveur (todo.py, `_boutons`) ; « Lancer » ouvre le panneau, où la phrase secrète est demandée */
  function rowBtn(it) {
    const b = it.btn || { kind: "steps", label: "Étapes" };
    if (b.kind === "page") return `<a class="btn small" href="${esc(b.page)}">${esc(b.label)}</a>`;
    if (b.kind === "scheduled") return `<a class="btn small ghost" href="#planning">${esc(b.label)}</a>`;
    return `<button class="btn small ${b.kind === "run" ? "primary" : ""}" data-key="${esc(it.key)}">${esc(b.label)}</button>`;
  }
  /* formulaire « Lancer » : mêmes classes et mêmes attributs que la vue Planning, donc même code d'envoi (maintAct, views.js) */
  function runForm(r) {
    if (r.entry) return `<div class="td-run"><b>${esc(r.title)}</b><div class="cell-sub">${r.entry.status === "en cours" ? "En cours d'exécution" : "Prévu " + esc(maintWhen(r.entry.start))} · <a href="#planning" data-close>suivre ou annuler</a></div></div>`;
    return `<div class="td-run mt-item" data-id="${esc(r.id)}"><b>${esc(r.title)}</b>
      <div class="cell-sub">Environ ${maintDur(r.duration_min || 0)} · ${esc(r.impact || "")}</div>
      ${r.titles.length > 1 ? `<ul class="td-list">${r.titles.map((t) => `<li>${esc(t)}</li>`).join("")}</ul>` : ""}
      <input class="mt-pin search" type="password" autocomplete="off" placeholder="Phrase secrète" aria-label="Phrase secrète">
      <div class="row-flex wrap"><button class="btn small primary" data-mt="1" data-mt-now="1">Lancer maintenant</button>${r.slot ? `<button class="btn small" data-mt="1" data-mt-slot="0">Programmer : ${esc(r.slot)}</button>` : ""}</div>
      <span class="mt-err" role="alert"></span></div>`;
  }
  function todoRow(it) {
    const sub = [HOST_LABEL[it.host] || it.host, it.domain, it.gain ? "+" + nf1.format(it.gain) + " pts" : "", it.status === "stale" ? it.status_label : ""].filter(Boolean).join(" · ");
    return `<div class="td-row ${it.status && it.status !== "stale" ? "parked" : ""}" data-key="${esc(it.key)}"><span class="td-dot ${it.status && it.status !== "stale" ? "mute" : it.level}"></span>
      <span><button class="td-title" data-key="${esc(it.key)}">${esc(it.title)}</button><span class="cell-sub">${esc(sub)}${it.meta ? " · " + esc(it.meta) : ""}</span></span>
      ${it.status && it.status !== "stale" ? `<span class="tag mute">${esc(it.status_label.split(" · ")[0])}</span>` : rowBtn(it)}</div>`;
  }
  function renderTodo() {
    const t = D().todo, el = $("#td-todo");
    if (!t) { setHTML(el, '<div class="empty">Calcul en cours…</div>'); return; }
    const items = t.items || [], parked = t.parked || [];
    let html = "";
    ["now", "week", "later"].forEach((u) => {
      const its = items.filter((i) => i.urgency === u);
      if (!its.length) return;
      const collapsed = u === "later" && !TD.later;
      html += `<div class="td-grp ${URG[u][1]}"><span>${URG[u][0]}</span><span class="cell-sub">${its.length}</span>${u === "later" ? `<button class="btn ghost small" data-toggle-later>${collapsed ? "afficher" : "replier"}</button>` : ""}</div>`;
      if (!collapsed) html += its.map(todoRow).join("");
    });
    if (parked.length) html += `<div class="td-grp mute"><span>Mis de côté</span><span class="cell-sub">${parked.length}</span></div>` + parked.map(todoRow).join("");
    const ns = (t.counts || {}).suspended || 0, who = (t.suspended_hosts || []).map((h) => HOSTS[h] || h).join(" et ");
    if (ns) html += `<div class="td-grp mute"><span>En pause : ${who} à l'arrêt ou de retour depuis peu</span><span class="cell-sub">${ns} conseil${ns > 1 ? "s" : ""}</span></div>`;
    setHTML(el, html || '<div class="empty">Rien à faire : tout est en ordre</div>');
    const c = t.counts || {};
    $("#td-todo-sub").textContent = `${c.active || 0} à faire · ${c.now || 0} maintenant${c.parked ? " · " + c.parked + " mis de côté" : ""}`;
  }

  /* ---------- panneau de détail ---------- */
  function closeDrawer() { TD.open = null; $("#td-drawer").hidden = true; $("#td-back").hidden = true; }
  function openTodo(key) { TD.open = key; renderDrawer(); }
  function renderDrawer() {
    const it = TD.open && findItem(TD.open), d = $("#td-drawer");
    if (!it) { if (TD.open) closeDrawer(); return; }
    d.hidden = false; $("#td-back").hidden = false;
    const page = it.page || "#insights", pageLabel = (VIEWS.find((v) => "#" + v[0] === page) || [])[1] || "la page";
    const parked = it.status && it.status !== "stale";
    const meta = [HOST_LABEL[it.host] || it.host, it.domain, "effort " + it.effort, it.gain ? "+" + nf1.format(it.gain) + " pts sur la note" : "",
      (URG[it.urgency] || [""])[0].toLowerCase(), it.first_seen ? "depuis " + fmtDate(it.first_seen) : ""].filter(Boolean).join(" · ");
    d.innerHTML = `<div class="td-dh"><span class="td-dot ${parked ? "mute" : it.level}"></span><h2>${esc(it.title)}</h2><button class="btn ghost small" data-close aria-label="Fermer">${icon("close")}</button></div>
      <div class="cell-sub">${esc(meta)}</div>
      ${it.status_label ? `<div><span class="tag ${parked ? "mute" : "warn"}">${esc(it.status_label)}</span></div>` : ""}
      ${it.meta && !(it.why || "").startsWith(it.meta.replace(/…$/, "")) && !(it.runs || []).some((r) => r.titles.length > 1) ? `<p class="td-meta">${esc(it.meta)}</p>` : ""}
      ${it.why ? `<p class="td-why">${esc(it.why)}</p>` : ""}
      ${!parked && (it.runs || []).length ? `<div><h3>Corriger depuis InfraDash</h3>${it.runs.map(runForm).join("")}</div>` : ""}
      ${!parked && it.blocked ? `<p class="td-meta">À lancer toi-même, InfraDash ne peut pas le faire : ${esc(it.blocked)}.</p>` : ""}
      ${(it.facts || []).length ? `<div><h3>Constats</h3><ul class="td-list">${it.facts.map((f) => `<li>${esc(f)}</li>`).join("")}</ul></div>` : ""}
      ${(it.steps || []).length ? `<div><h3>Pour corriger</h3><ol class="td-list">${it.steps.map((s) => `<li>${esc(s.text)}${s.cmd ? `<div class="vuln-cmd"><pre>${esc(s.cmd)}</pre>${copyBtn(s.cmd)}</div>` : ""}</li>`).join("")}</ol></div>` : ""}
      ${(it.safe || []).length ? `<div><h3>Depuis le dashboard</h3><div class="row-flex wrap">${it.safe.map((s) => `<button class="btn small ${s.kind === "change" ? "primary" : ""}" data-safe="${esc(s.id)}" data-kind="${esc(s.kind || "")}" data-confirm="${esc(s.confirm || "")}" title="${esc(s.about || "")}" ${TD.busy ? "disabled" : ""}>${TD.busy === s.id ? '<span class="ai-spin"></span>' : icon(s.kind === "change" ? "refresh" : "info")}${esc(s.title)}</button>`).join("")}</div>${it.safe.map((s) => actResult(s.id, s.title)).join("")}</div>` : ""}
      ${(it.sources || []).length ? `<div><h3>Vu aujourd'hui dans</h3><div class="td-src">${it.sources.map((s) => `<span class="tag mute">${esc(s)}</span>`).join("")}</div></div>` : ""}
      <div class="td-dfoot">${parked ? '<button class="btn" data-st="open">Rouvrir</button>' : '<button class="btn primary" data-st="done">Fait</button><button class="btn" data-st="later">Plus tard</button><button class="btn" data-st="ignore">Ignorer</button>'}
        <a class="btn ghost" href="${esc(page)}" data-close style="margin-left:auto">Ouvrir dans ${esc(pageLabel)}</a></div>`;
  }
  async function setStatus(key, status) {
    try { const r = await postJSON("/api/todo/set", { key, status }); if (r && r.items) S.derived.todo = r; } catch (e) { /* le flux rattrapera l'état */ }
    closeDrawer(); renderTodo(); if (window.Views) Views.tick(false);
  }
  async function runSafe(id, kind, confirmMsg) {
    if (kind === "change" && !window.confirm(confirmMsg || "Confirmer ?")) return;
    TD.busy = id; renderDrawer();
    try { ACT.res[id] = Object.assign({ t: now() }, (await postJSON("/api/actions/run", { id })) || {}); } catch (e) { ACT.res[id] = { ok: false, error: "Serveur injoignable.", t: now() }; }
    TD.busy = null; renderDrawer();
  }

  /* ---------- flux live, journal, nuit, tendances ---------- */
  function renderTopo() {
    const el = $("#td-topo"); if (!el) return;
    if (!TD.topo) TD.topo = new Topology(el, { small: true, labels: false, onNode: (id) => { if (["homelab", "nas", "clawhost"].includes(id)) { UI.machHost = id; location.hash = "#machines"; } else location.hash = "#flows"; } });
    TD.topo.setData(S.topology);
  }
  const lvlDot = (l) => (l === "crit" ? "crit" : l === "warn" ? "warn" : l === "ok" ? "ok" : "");
  /* Rapport du matin (derived.night, infradash/night.py) : état, résumé, incidents avec cause et action, changements depuis la veille. */
  function nightHTML(nr) {
    if (!nr) return "";
    const lvl = { vert: "ok", orange: "warn", rouge: "crit" }[nr.etat] || "", g = { critique: "crit", attention: "warn" };
    const cut = (t, n) => (t.length > n ? t.slice(0, n - 1).trimEnd() + "…" : t);
    const inc = (nr.incidents || []).filter((i) => i.gravite !== "info").slice(0, 3).map((i) => `<div class="td-ev"><time></time><span class="dot ${g[i.gravite] || ""}"></span><div>${esc(i.titre)}<small>${
      esc(cut(i.action && !/^aucune$/i.test(i.action) ? "À faire : " + i.action : (i.cause_probable || ""), 120))}</small></div></div>`).join("");
    const prop = (nr.proposals || []).slice(0, 3).map((p) => `<div class="td-ev"><time></time><span class="dot"></span><div>Proposé : ${esc(p.title)}<small>${
      p.steps.length ? p.steps.map((st) => `<code>${esc(st.cmd)}</code> ${copyBtn(st.cmd)}`).join(" ") + ` · sur ${esc(HOSTS[p.host] || p.host)}, rien n'est exécuté` : esc(p.check)}</small></div></div>`).join("");
    const chg = (nr.changes || []).length ? `<div class="td-ev"><time></time><span class="dot"></span><div>${esc(nr.changes_label || "Depuis hier")}<small>${esc(nr.changes.join(" · "))}</small></div></div>` : "";
    const pil = (nr.pilot || []).length ? `<div class="td-ev"><time></time><span class="dot"></span><div>Pilote<small>${esc(nr.pilot.join(" · "))}</small></div></div>` : "";
    return `<div class="td-ev"><time>${fmtTime(nr.t)}</time><span class="dot ${lvl}"></span><div><b>Rapport du matin</b> — ${esc(nr.resume || "")}<small>${
      nr.ia ? "rédigé par l'IA locale, relu par le dashboard" : "sans IA : " + esc(nr.raison || "alertes brutes")}${nr.escalade ? " · escalade conseillée" : ""} · <a href="/kiosk#detail">détail</a> · <a href="/api/night/dossier" target="_blank" rel="noopener">dossier d'escalade</a> <button class="btn ghost copy" data-night-dossier title="Copie le dossier Markdown, avec les hypothèses examinées par l'IA locale">Copier le dossier</button></small></div></div>${inc}${prop}${chg}${pil}`;
  }
  /* Pilote (GET /api/pilot, infradash/pilot.py) : une ligne à l'accueil, rien quand il n'a rien fait. Relu au plus une fois par minute. */
  async function loadPilot() {
    if (TD.pilotBusy || (TD.pilotT && now() - TD.pilotT < 60)) return;
    TD.pilotBusy = true;
    try { const r = await fetch("/api/pilot", { cache: "no-store" }); const p = await r.json(); if (p && Array.isArray(p.decisions)) { TD.pilot = p; TD.pilotT = now(); renderDigest(); } }
    catch (e) { /* injoignable : aucune ligne, jamais de chiffre inventé */ }
    TD.pilotBusy = false;
  }
  function pilotRow() {
    const P = TD.pilot;
    if (!P) return "";
    if (P.stopped) return `<div class="td-ev"><time></time><span class="dot crit"></span><div>Pilote arrêté<small><a href="#planning">Planning &amp; crons</a></small></div></div>`;
    /* Compte les vrais lancements (créneaux du pilote de l'agenda, result.launched), jamais les décisions du journal. */
    if (P.runs == null) return `<div class="td-ev"><time></time><span class="dot warn"></span><div>Pilote : actions à confirmer<small>Créneaux du pilote illisibles · <a href="#planning">Planning &amp; crons</a></small></div></div>`;
    const recent = P.runs.filter((r) => r && now() - (r.finished || r.start || 0) < 86400);
    const n = recent.filter((r) => r.launched === true).length, k = recent.filter((r) => r.status === "à confirmer").length;
    if (!n && !k) return "";
    return `<div class="td-ev"><time></time><span class="dot${k ? " warn" : ""}"></span><div>Pilote : ${n} action${n > 1 ? "s" : ""} lancée${n > 1 ? "s" : ""} depuis hier${k ? ` · ${k} à confirmer` : ""}`
      + `<small><a href="#planning">Voir les actions du pilote</a></small></div></div>`;
  }
  function renderDigest() {
    loadPilot();
    const dg = D().digest, el = $("#td-digest");
    if (!dg) { setHTML(el, '<div class="empty">Calcul en cours…</div>'); return; }
    const nr = D().night, lines = (dg.lines || []).slice(0, nr ? 4 : 7);
    let html = pilotRow() + nightHTML(nr) + lines.map((l) => `<div class="td-ev"><time>${l.kind === "repeat" ? "×" + l.n : fmtTime(l.t)}</time><span class="dot ${lvlDot(l.level)}"></span><div>${esc(l.title)}${l.detail ? `<small>${esc(l.detail)}</small>` : ""}</div></div>`).join("");
    if (dg.n_noise) html += `<div class="td-ev"><time>${nf0.format(dg.n_noise)} ×</time><span class="dot"></span><div>Bruit replié<small>${esc((dg.noise || []).map((x) => `${x.n} ${x.label}`).join(" · "))}</small></div></div>`;
    setHTML(el, (html || '<div class="empty">Rien depuis hier</div>') + '<div class="td-more"><a href="#journal">Tout le journal →</a></div>');
    $("#td-digest-sub").textContent = `${nf0.format(dg.n_events || 0)} événements · ${lines.length} ligne${lines.length > 1 ? "s" : ""}`;
  }
  function renderNight() {
    const t0 = now(), horizon = t0 + 14 * 3600, heavy = [];
    jobsList().filter((j) => j.enabled && ["backup", "stockage", "media", "maintenance"].includes(j.cat) && (j.per_day || 0) <= 30)
      .forEach((j) => (j.runs24 || []).forEach((r) => { if (r > t0 && r < horizon) heavy.push([r, j]); }));
    heavy.sort((a, b) => a[0] - b[0]);
    const byTime = new Map();
    heavy.forEach(([r, j]) => { const k = fmtTime(r); if (!byTime.has(k)) byTime.set(k, []); byTime.get(k).push(j); });
    const rows = [...byTime.entries()].slice(0, 6).map(([k, js]) => `<div class="td-ev"><time>${k}</time><span class="dot"></span><div>${esc(js.map((j) => j.title).slice(0, 3).join(" · "))}${js.length > 3 ? ` et ${js.length - 3} autres` : ""}<small>${esc([...new Set(js.map((j) => HOST_LABEL[j.host] || j.host))].join(", "))}</small></div></div>`);
    const par = ((D().forecasts || {}).items || []).find((f) => /contrôle de parité/i.test(f.title || ""));
    if (par && par.eta_days != null) rows.push(`<div class="td-ev"><time>${esc(fmtDate(t0 + par.eta_days * 86400, false))}</time><span class="dot"></span><div>Prochain contrôle de parité<small>${esc(par.detail || "")}</small></div></div>`);
    setHTML($("#td-night"), rows.join("") || '<div class="empty">Aucune tâche lourde dans les 14 prochaines heures</div>');
  }
  /* Créneaux de maintenance proposés (slow.maint) : le premier choix de chaque action, du plus proche au plus lointain. */
  function renderMaintCard() {
    const M = (S.slow || {}).maint, el = $("#td-maint");
    if (!el) return;
    if (!M || !M.items) { setHTML(el, '<div class="empty">Calcul en cours…</div>'); $("#td-maint-sub").textContent = ""; return; }
    const AG = D().agenda || { entries: [], refused: {} };
    const plan = {}; (AG.entries || []).filter((e) => e.status === "planifié" || e.status === "en cours").forEach((e) => { plan[e.item_id] = e; });
    const at = (it) => (plan[it.id] ? plan[it.id].start : it.slots[0].start);
    const its = M.items.filter((it) => (it.slots.length || plan[it.id]) && !(AG.refused || {})[it.id]).sort((a, b) => (plan[b.id] ? 1 : 0) - (plan[a.id] ? 1 : 0) || at(a) - at(b));
    const dot = { haute: "crit", moyenne: "warn" };
    const day = (t) => new Date(t * 1000).toLocaleDateString("fr-FR", { weekday: "long", day: "2-digit", month: "2-digit" });
    const rows = its.slice(0, 4).map((it) => { const e = plan[it.id];
      return `<div class="td-ev"><time>${fmtTime(at(it))}</time><span class="dot ${dot[it.priority] || ""}"></span><div>${esc(it.title)}<small>${esc(day(at(it)))} · ${it.duration_min} min · `
        + `${e ? `<b>${esc(e.status)}</b>` : "proposé"} · ${it.auto ? "exécutable par InfraDash" : "manuelle"}</small>`
        + (e && e.status === "en cours" && e.phase ? `<small class="td-live"><span class="dot live"></span> ${esc(e.phase)} · <a href="#planning">suivre →</a></small>` : "") + `</div></div>`; });
    setHTML(el, (rows.join("") || '<div class="empty">Aucune action à planifier</div>') + '<div class="td-more"><a href="#planning">Tous les créneaux et leur justification →</a></div>');
    $("#td-maint-sub").textContent = `${M.items.length} action${M.items.length > 1 ? "s" : ""} · ${Object.keys(plan).length} validée(s)`;
  }
  function renderTrends() {
    const fc = ((D().forecasts || {}).items || []).filter((f) => f.severity === "crit" || f.severity === "warn");
    fc.sort((a, b) => (a.eta_days == null ? 999 : a.eta_days) - (b.eta_days == null ? 999 : b.eta_days));
    setHTML($("#td-trends"), fc.slice(0, 4).map((f) => `<div class="td-ev"><time>${f.eta_days != null ? (f.eta_days < 1 ? "< 1 j" : nf0.format(f.eta_days) + " j") : esc(f.horizon || "")}</time><span class="dot ${lvlDot(f.severity)}"></span><div>${esc(f.title)}<small>${esc((f.detail || "").slice(0, 150))}</small></div></div>`).join("")
      + '<div class="td-more"><a href="#ai">Toutes les prévisions →</a></div>');
  }

  function renderToday(first) {
    renderMachines(); renderTopo(); renderTodo(); renderDigest(); renderNight(); renderMaintCard(); renderTrends();
    if (first) {   // #today/<clé> ouvre directement le panneau d'un item (lien partageable, résultats de recherche)
      const sub = location.hash.split("/").slice(1).join("/");
      if (sub) { try { TD.want = decodeURIComponent(sub); } catch (e) { TD.want = sub; } }
    }
    if (TD.want && findItem(TD.want)) { TD.open = TD.want; TD.want = null; }
    // pas de nouveau rendu pendant une saisie ou un message d'erreur : il effacerait la phrase secrète en cours de frappe
    const dr = $("#td-drawer"), saisie = [...dr.querySelectorAll(".mt-pin")].some((i) => i.value || i === document.activeElement)
      || [...dr.querySelectorAll(".mt-err")].some((x) => x.textContent);
    if (TD.open && !saisie) renderDrawer();
  }
  RENDER.today = renderToday;

  /* ---------- recherche factuelle (en-tête) ---------- */
  function answer(qRaw) {
    const q = qRaw.trim(), s = fold(q);
    if (!s) return null;
    const out = { title: "", lines: [], go: null, filter: null, host: null, keys: null, ask: false };
    if (/^\d{1,5}$/.test(q)) {   // le détail des ports ne voyage pas dans le flux : chargé à la demande depuis /api/ports
      const ports = (TD.ports || {}).hosts || {};
      const n = +q; out.title = `Port ${n}`; out.go = "#ports";
      if (!TD.ports) { loadPorts(); out.lines.push("Lecture de l'inventaire des ports…"); return out; }
      Object.entries(HOSTS).forEach(([h, lab]) => {
        const list = (ports[h] || {}).ports, hits = (list || []).filter((p) => +p.port === n);
        if (!list) out.lines.push(`${lab} : inventaire des ports indisponible`);
        else if (!hits.length) out.lines.push(`${lab} : libre`);
        else hits.forEach((p) => out.lines.push(`${lab} : ${p.owner || p.process || "?"}${p.service ? " (" + p.service + ")" : ""} · ${BIND[p.bind] || p.bind || ""}${p.proto && p.proto !== "tcp" ? " · " + p.proto : ""}${p.state && p.state !== "écoute" ? " · " + p.state : ""}`));
      });
      return out;
    }
    const cts = allContainers().filter((c) => fold(c.name).includes(s) || fold(c.image).includes(s));
    if (cts.length) {
      const c = cts[0]; out.title = `${c.name} · ${HOSTS[c.host] || c.host}`; out.go = "#containers"; out.filter = c.name;
      out.lines.push(`${c.state === "running" ? "En ligne" : "Arrêté"}${c.status ? " · " + c.status : ""}`);
      if (c.image) out.lines.push(`Image ${c.image}`);
      if (c.ports) out.lines.push(`Ports ${String(c.ports).replace(/, \[::\][^,]*/g, "")}`);
      if (c.cpu != null || c.mem != null) out.lines.push(`CPU ${nf1.format(c.cpu || 0)} % · RAM ${fmtBytes(c.mem)}`);
      if (cts.length > 1) out.lines.push(`${cts.length - 1} autre${cts.length > 2 ? "s" : ""} : ${cts.slice(1, 6).map((x) => x.name).join(", ")}`);
      return out;
    }
    for (const [h, lab] of Object.entries(HOSTS)) {
      if (s === h || fold(lab).includes(s) || (h === "nas" && /unraid|tcastelnas/.test(s)) || (h === "homelab" && /netnode/.test(s))) {
        const r = machineRows().find((x) => x.id === h);
        out.title = `${lab} · ${r.state === "ok" ? "en ligne" : r.state === "crit" ? "injoignable" : r.off ? "éteint, prévu" : "inconnu"}`; out.go = "#machines"; out.host = h;
        out.lines.push(r.sub); out.lines.push(r.chips.map(chipText).join(" · "));
        if (r.bad && r.bad.length) out.lines.push("Arrêtés ou unhealthy : " + r.bad.join(", "));
        return out;
      }
    }
    const devs = (window.lanDevices ? lanDevices() : []).filter((d) => [d.name, d.ip, d.mac, d.vendor, d.dns].some((x) => x && fold(x).includes(s)));
    if (devs.length) {
      const d = devs[0]; out.title = `${d.name || d.ip} · ${d.alive ? "présent" : "absent"}`; out.go = "#lan";
      out.lines.push([d.ip, d.mac, d.vendor, d.cat, (d.link || {}).type === "wifi" ? "Wi-Fi" : (d.link || {}).type === "wired" ? "Ethernet" : ""].filter(Boolean).join(" · "));
      if ((d.services || []).length) out.lines.push("Services : " + d.services.map((x) => (x.port != null ? x.port + (x.name ? " " + x.name : "") : x)).slice(0, 8).join(", "));
      if (devs.length > 1) out.lines.push(`${devs.length - 1} autre${devs.length > 2 ? "s" : ""} appareil${devs.length > 2 ? "s" : ""} : ${devs.slice(1, 5).map((x) => x.name || x.ip).join(", ")}`);
      return out;
    }
    const pub = ((SL().public || {}).endpoints || []).filter((e) => fold(e.domain).includes(s));
    if (pub.length) {
      out.title = pub.length === 1 ? pub[0].domain : `${pub.length} domaines`; out.go = "#network";
      pub.slice(0, 6).forEach((e) => out.lines.push(`${e.domain} → ${e.backend}:${e.port} · ${e.ok ? "OK" : "en erreur" + (e.code ? " (HTTP " + e.code + ")" : "")}${e.cert_days != null ? " · certificat " + e.cert_days + " j" : ""}`));
      return out;
    }
    const ns = SL().nas || {}, nasDisks = ns.disks || {};
    if (/cache|scratch|nvme/.test(s)) {
      out.title = "Cache du NAS"; out.go = "#storage";
      Object.entries(nasDisks).filter(([, d]) => d.type === "Cache" && +d.fsSize).forEach(([k, d]) => out.lines.push(`${k} : ${nf0.format(100 * (1 - d.fsFree / d.fsSize))} % utilisés, ${fmtBytes(d.fsFree * 1024)} libres${d.temp && d.temp !== "*" ? " · " + d.temp + " °C" : ""}`));
      const fc = ((D().forecasts || {}).items || []).find((f) => /cache/i.test(f.title || "")); if (fc) out.lines.push(fc.detail || fc.title);
      if (out.lines.length) return out;
    }
    if (/sauvegarde|backup/.test(s)) {
      const ch = (D().backups || {}).chains || []; out.title = `Sauvegardes : ${ch.filter((c) => c.status === "ok").length} chaîne${ch.length > 1 ? "s" : ""} à jour sur ${ch.length}`; out.go = "#backups";
      ch.forEach((c) => out.lines.push(`${c.label || c.id} : ${c.last_time ? ago(c.last_time) : "absente"}${c.last_size ? " · " + fmtBytes(c.last_size) : ""}${c.status !== "ok" ? " · " + (c.problem || c.status) : ""}`));
      return out;
    }
    if (/parit/.test(s)) {
      const arr = (L().nas || {}).array || {}; out.title = "Parité du NAS"; out.go = "#storage";
      out.lines.push(+arr.mdResyncPos > 0 ? `Contrôle en cours : ${nf1.format((100 * arr.mdResyncPos) / (arr.mdResyncSize || arr.mdResync))} %` : "Aucun contrôle en cours");
      const par = ((D().forecasts || {}).items || []).find((f) => /parité/i.test(f.title || "")); if (par) out.lines.push(par.detail || par.title);
      return out;
    }
    if (/gpu|ollama|vram/.test(s) && ns.gpu) { const g = ns.gpu; out.title = g.name || "GPU"; out.go = "#machines"; out.host = "nas"; out.lines.push(`${nf0.format(g.util || 0)} % · ${nf0.format(g.temp || 0)} °C · ${nf0.format(g.mem_used || 0)} / ${nf0.format(g.mem_total || 0)} Mo`); if ((g.procs || []).length) out.lines.push("Processus : " + [...new Set(g.procs)].join(", ")); return out; }
    if (/onduleur|ups|batterie/.test(s) && ns.ups) { const u = ns.ups; out.title = `Onduleur : ${u.STATUS || "?"}`; out.go = "#storage"; out.lines.push(`Batterie ${u.BCHARGE || "?"} · charge ${u.LOADPCT || "?"} · autonomie ${u.TIMELEFT || "?"}`); return out; }
    if (/tailscale/.test(s)) { const ps = (L().tailscale || {}).peers || []; out.title = `Tailscale : ${ps.filter((p) => p.online).length} / ${ps.length} en ligne`; out.go = "#network"; ps.forEach((p) => out.lines.push(`${p.dns || p.host} : ${p.online ? "en ligne" : "hors ligne"}`)); return out; }
    if (/dns|adguard/.test(s) && L().dns) { const d = L().dns; out.title = `DNS AdGuard : ${d.ok ? d.ms + " ms" : "KO"}`; out.go = "#network"; out.lines.push(d.blocking ? "Filtrage actif" : "Filtrage inactif"); return out; }
    if (/urgent|faire|action|priorit|attention/.test(s)) {
      const its = ((D().todo || {}).items || []).filter((i) => i.urgency === "now"); out.title = `${its.length} chose${its.length > 1 ? "s" : ""} à faire maintenant`; out.go = "#today";
      its.slice(0, 6).forEach((i) => out.lines.push(i.title)); out.keys = its.slice(0, 6).map((i) => [i.key, i.title]);
      return out;
    }
    const its = ((D().todo || {}).items || []).filter((i) => fold(i.title).includes(s) || fold(i.meta).includes(s) || fold(i.why).includes(s));
    if (its.length) { out.title = `${its.length} chose${its.length > 1 ? "s" : ""} à faire`; out.keys = its.slice(0, 6).map((i) => [i.key, i.title]); return out; }
    out.title = `Pas de réponse directe pour « ${q} »`; out.ask = true;
    out.lines.push("La recherche connaît les ports, conteneurs, machines, appareils, domaines, sauvegardes et la file « À faire ». Pour le reste, l'assistant.");
    return out;
  }
  const pageName = (hash) => (VIEWS.find((v) => "#" + v[0] === hash) || [])[1] || "la page";
  async function loadPorts() {
    if (TD.portsBusy) return;
    TD.portsBusy = true;
    try { const r = await fetch("/api/ports", { cache: "no-store" }); const p = await r.json(); if (p && p.hosts) { TD.ports = p; TD.portsT = now(); } } catch (e) { /* réponse « indisponible » */ TD.ports = { hosts: {} }; }
    TD.portsBusy = false;
    renderSearch();
    setTimeout(() => { TD.ports = null; }, 120000);   // inventaire relu au plus toutes les 2 min
  }
  function renderSearch() {
    const inp = $("#q"), p = $("#search-panel"); if (!inp || !p) return;
    const a = answer(inp.value);
    if (!a) { p.hidden = true; return; }
    const r = $("#search-box").getBoundingClientRect();
    p.style.top = r.bottom + 6 + "px"; p.style.left = Math.max(8, Math.min(r.left, innerWidth - 460)) + "px"; p.style.width = Math.max(r.width, 440) + "px";
    p.hidden = false;
    p.innerHTML = `<div class="sp-title">${esc(a.title)}<span class="cell-sub">données en direct · sans IA</span></div>${a.lines.map((l) => `<div class="sp-line">${esc(l)}</div>`).join("")}
      ${a.keys ? a.keys.map(([k, t]) => `<button class="sp-item" data-key="${esc(k)}">${esc(t)}</button>`).join("") : ""}
      <div class="sp-foot">${a.go ? `<a class="btn small" href="${esc(a.go)}" data-go${a.filter ? ` data-filter="${esc(a.filter)}"` : ""}${a.host ? ` data-host="${a.host}"` : ""}>Ouvrir ${esc(pageName(a.go))}</a>` : ""}<button class="btn small ghost" data-ask>Demander à l'assistant</button></div>`;
  }
  function askAssistant(q) {
    if (typeof chToggle === "function" && typeof chSend === "function") { chToggle(true); if (q) chSend(q); }
    else { const fab = $("#chat-fab"); if (fab) fab.click(); }
  }
  function closeSearch(clear) { const p = $("#search-panel"); if (p) p.hidden = true; if (clear) { const inp = $("#q"); if (inp) inp.value = ""; } }

  /* ---------- événements ---------- */
  document.addEventListener("DOMContentLoaded", () => {
    const inp = $("#q"), panel = $("#search-panel"), box = $("#search-box");
    if (inp) {
      inp.addEventListener("input", () => { clearTimeout(TD.qT); TD.qT = setTimeout(renderSearch, 120); });
      inp.addEventListener("focus", () => { if (inp.value.trim()) renderSearch(); });
      inp.addEventListener("keydown", (e) => {
        if (e.key === "Escape") { closeSearch(true); inp.blur(); }
        else if (e.key === "Enter") { e.preventDefault(); const a = answer(inp.value); if (!a) return; if (a.keys && a.keys.length && !a.go) openTodo(a.keys[0][0]); else if (a.go) { if (a.host) UI.machHost = a.host; if (a.filter && $("#ct-search")) $("#ct-search").value = a.filter; location.hash = a.go; } else if (a.ask) askAssistant(inp.value.trim()); closeSearch(false); }
      });
      box.addEventListener("submit", (e) => e.preventDefault());
      panel.addEventListener("click", (e) => {
        const k = e.target.closest("[data-key]"), go = e.target.closest("[data-go]"), ask = e.target.closest("[data-ask]");
        if (k) { openTodo(k.dataset.key); closeSearch(false); }
        else if (go) { if (go.dataset.host) UI.machHost = go.dataset.host; if (go.dataset.filter && $("#ct-search")) $("#ct-search").value = go.dataset.filter; closeSearch(false); }
        else if (ask) { askAssistant(inp.value.trim()); closeSearch(true); }
      });
      document.addEventListener("click", (e) => { if (!panel.hidden && !panel.contains(e.target) && !box.contains(e.target)) closeSearch(false); });
      addEventListener("hashchange", () => closeSearch(false));
      const q0 = new URLSearchParams(location.search).get("q");   // ?q=… pré-remplit la recherche (lien partageable, captures de test)
      if (q0) { inp.value = q0; setTimeout(renderSearch, 3000); }
    }
    $("#td-machines").addEventListener("click", (e) => { const a = e.target.closest("[data-host]"); if (a) UI.machHost = a.dataset.host; });
    $("#td-todo").addEventListener("click", (e) => {
      const t = e.target.closest("[data-toggle-later]"), r = e.target.closest("[data-key]");
      if (t) { TD.later = !TD.later; localStorage.setItem("infradash.todo.later", TD.later ? "1" : "0"); renderTodo(); }
      else if (r && !e.target.closest("a")) openTodo(r.dataset.key);
    });
    $("#td-drawer").addEventListener("click", async (e) => {   // « Lancer » : validation par l'agenda, avec la phrase secrète
      const b = e.target.closest("button[data-mt]"); if (!b || b.disabled) return;
      const err = b.closest(".mt-item").querySelector(".mt-err");
      await maintAct(b);
      if (!err.textContent && ((D().agenda || {}).entries || []).some((x) => x.item_id === b.closest(".mt-item").dataset.id && ["planifié", "en cours"].includes(x.status))) { closeDrawer(); location.hash = "#planning"; }
    });
    $("#td-back").addEventListener("click", closeDrawer);
    $("#td-digest").addEventListener("click", async (e) => {   // dossier d'escalade : généré côté serveur (logs + hypothèses de l'IA locale), copié ici
      const b = e.target.closest("[data-night-dossier]"); if (!b || b.disabled) return;
      b.disabled = true; b.textContent = "Préparation…";
      let txt = "Échec";
      try {
        const r = await fetch("/api/night/dossier", { method: "POST", headers: { "Content-Type": "application/json", "X-InfraDash": "1" }, body: "{}" });
        const j = await r.json();
        txt = j.ok && (await copyText(j.markdown)) ? "Copié" : "Échec";
      } catch (err) { txt = "Échec"; }
      b.textContent = txt; setTimeout(() => { b.disabled = false; b.textContent = "Copier le dossier"; }, 2500);
    });
    $("#td-drawer").addEventListener("click", (e) => {
      const st = e.target.closest("[data-st]"), sf = e.target.closest("[data-safe]"), cl = e.target.closest("[data-close]");
      if (st) setStatus(TD.open, st.dataset.st);
      else if (sf) runSafe(sf.dataset.safe, sf.dataset.kind, sf.dataset.confirm);
      else if (cl) closeDrawer();
    });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && TD.open) closeDrawer(); });
  });
})();
