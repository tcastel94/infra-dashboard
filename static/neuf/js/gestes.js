/* InfraDash, nouvelle interface : ce qui se passe quand on appuie sur un bouton qui agit (formulaires et boutons décrits dans vue-aujourdhui.js).
   Ce fichier lit le formulaire, demande l'envoi à actions.js, puis dit le résultat. La phrase secrète n'est ni gardée ni journalisée :
   elle part une fois vers le serveur et le champ est vidé. */
import { appeler } from "./actions.js";
import { resultat } from "./vue-aujourdhui.js";
import { trouver } from "./reseau.js";
import { esc, ic, quand } from "./outils.js";

const VEILLE_MS = 2000;   // pendant une exécution, relecture toutes les 2 s : le flux normal ne pousse l'agenda que par à-coups
const TOAST_MS = 7000;

/* le presse-papiers moderne n'existe qu'en https ; InfraDash est servi en http sur le réseau local, d'où l'ancienne méthode en secours */
async function copier(texte) {
  if (navigator.clipboard && isSecureContext) { await navigator.clipboard.writeText(texte); return; }
  const z = document.createElement("textarea"); z.value = texte; z.style.cssText = "position:fixed;opacity:0"; document.body.append(z); z.select(); document.execCommand("copy"); z.remove();
}

/* monter({ exemple, completer, modele, ouvrirFiche, fermerFiche }) -> { occupe(), dire(texte), copier(texte) }
   completer(f) : remplace l'état brut par f(état), voir connexion.js ; modele() : le modèle affiché.
   occupe() : vrai pendant une série d'envois ; app.js laisse alors la fiche ouverte telle quelle. */
export function monter({ exemple, completer, modele, ouvrirFiche, fermerFiche }) {
  const toast = document.querySelector("#toast"), ordre = (nom, corps) => appeler(nom, corps, { exemple });
  let serie = false, minuterie = 0, defaire = null;

  function dire(texte, annuler = null) {
    clearTimeout(minuterie); defaire = annuler;
    toast.innerHTML = `${ic("ok")}<span>${esc(texte)}</span>${annuler ? "<button data-defaire>Annuler</button>" : ""}`; toast.classList.add("on");
    minuterie = setTimeout(() => { toast.classList.remove("on"); defaire = null; }, TOAST_MS);
  }
  /* relit l'agenda et l'exécution en cours, sans attendre le prochain message du flux */
  async function relire() {
    if (exemple) return;
    const lire = (u) => fetch(u, { cache: "no-store" }).then((r) => r.json());
    try {
      const [maint, remede] = await Promise.all([lire("/api/maint"), lire("/api/remedy/status")]);
      completer((e) => ({ ...e, slow: { ...e.slow, maint }, derived: { ...e.derived, agenda: maint.agenda, remedy: remede.run } }));
    } catch { /* le prochain message du flux, ou le prochain passage, rattrapera */ }
  }
  setInterval(() => { if (!document.hidden && !serie && modele().travaux.creneaux.some((c) => c.etat === "en cours" || c.debut < Date.now() / 1000 + 60)) relire(); }, VEILLE_MS);

  const annulerCreneaux = async (ids) => {
    const reponses = []; for (const entry of ids) reponses.push(await ordre("annuler", { entry }));
    await relire(); const rate = reponses.find((r) => !r.ok);
    dire(rate ? rate.error : ids.length > 1 ? `${ids.length} créneaux annulés` : "Créneau annulé"); return !rate;
  };
  const bloquer = (boite, oui) => { boite.setAttribute("aria-busy", oui); boite.querySelectorAll("button, input, select").forEach((b) => { b.disabled = oui; }); };

  /* une action : tout de suite, au créneau conseillé, ou à une heure choisie */
  async function lancer(f, choix) {
    const mot = f.querySelector(".dit"), champ = f.elements.phrase, corps = { item: f.dataset.lance, pin: champ.value };
    if (choix === "now") corps.now = true;
    else { corps.start = choix === "autre" ? new Date(f.elements.autre.value).getTime() / 1000 : Number(choix); if (!Number.isFinite(corps.start)) { mot.textContent = "Choisis une date et une heure."; return; } }
    mot.textContent = ""; bloquer(f, true); const r = await ordre("valider", corps); bloquer(f, false); champ.value = "";
    if (!r.ok) { mot.textContent = r.error; if (r.pin) champ.focus(); return; }
    await relire();
    if (choix === "now") { ouvrirFiche("creneau", r.entry.id); return; }
    fermerFiche(); dire([`Programmé : ${quand(r.entry.start, Date.now() / 1000)}.`, ...(r.warnings || [])].join(" "), () => annulerCreneaux([r.entry.id]));
  }
  /* plusieurs actions, l'une après l'autre ; une phrase secrète refusée arrête tout (le serveur se verrouille après 5 erreurs) */
  async function lancerLots(f) {
    const mot = f.querySelector(".dit"), champ = f.elements.phrase, pin = champ.value, cases = [...f.querySelectorAll("input[name=lot]:checked")], faits = [];
    if (!cases.length) { mot.textContent = "Coche au moins une action."; return; }
    let rate = 0; serie = true; mot.textContent = ""; bloquer(f, true);
    for (const c of cases) {
      const ligne = c.closest("li").querySelector(".dit-ligne"), r = await ordre("valider", { item: c.value, start: Number(c.dataset.debut), pin });
      if (r.ok) { faits.push(r.entry.id); ligne.textContent = "Programmé"; ligne.className = "dit-ligne ok"; c.checked = false; c.name = "";
        continue; }
      rate++; if (r.pin || exemple) { mot.textContent = r.error; break; }
      ligne.textContent = r.error; ligne.className = "dit-ligne cr";
    }
    bloquer(f, false); champ.value = ""; await relire(); serie = false;
    if (!rate) { fermerFiche(); dire(`${faits.length} action${faits.length > 1 ? "s" : ""} programmée${faits.length > 1 ? "s" : ""}`, () => annulerCreneaux(faits)); }
    else if (!mot.textContent) mot.textContent = `${faits.length} programmée${faits.length > 1 ? "s" : ""}, ${rate} refusée${rate > 1 ? "s" : ""}.`;
    else champ.focus();
  }
  /* geste sans danger du catalogue ; s'il change un réglage, la question d'abord, dans la fiche */
  async function geste(b) {
    const boite = b.closest(".geste"), sortie = boite.querySelector(".sortie");
    if (b.dataset.question && !b.dataset.oui) { sortie.innerHTML = `<p class="dire">${esc(b.dataset.question)}</p><button class="b1" data-geste="${esc(b.dataset.geste)}" data-question="1" data-oui="1">Oui, le faire</button>`; sortie.querySelector("button").focus(); return; }
    sortie.innerHTML = '<div class="defilante"></div>'; bloquer(boite, true); const r = await ordre("geste", { id: b.dataset.geste }); bloquer(boite, false); sortie.innerHTML = resultat(r);
  }
  const RANGE = { done: "Noté. À confirmer à la prochaine lecture.", later: "Remis à demain matin", ignore: "Ignoré", open: "Remis dans la liste" };
  async function ranger(key, status) {
    const { ok, error, ...todo } = await ordre("ranger", { key, status });
    if (!ok) { dire(error); return; }
    fermerFiche(); completer((e) => ({ ...e, derived: { ...e.derived, todo } })); dire(RANGE[status], status === "open" ? null : () => ranger(key, "open"));
  }

  /* alertes : « J'ai vu » la range sans la faire disparaître ; le serveur rend la liste à jour */
  async function acquitter(key, undo) {
    const { ok, error, ...alerts } = await ordre("acquitter", undo ? { key, undo: true } : { key });
    if (!ok) { dire(error); return; }
    completer((e) => ({ ...e, derived: { ...e.derived, alerts } })); dire(undo ? "Alerte rouverte" : "Alerte rangée", undo ? null : () => acquitter(key, true));
  }
  async function reglerEnvoi(c) {
    c.disabled = true; const r = await ordre("reglages", { [c.dataset.envoi]: c.checked }); c.disabled = false;
    if (!r.ok) { c.checked = !c.checked; document.querySelector("#fiche .dit").textContent = r.error; }
  }

  /* fiche d'un appareil : seuls les champs changés partent ; une valeur vide rend la main à la détection automatique */
  async function nommer(f) {
    const mot = f.querySelector(".dit"), mac = f.dataset.appareil, perso = trouver(modele().lan, mac).perso || {}, corps = {}, avant = {};
    const auto = { name: !perso.nom, icon: !perso.icone, cat: !perso.famille };
    for (const c of f.elements) {
      if (!c.name) continue;
      const defaut = c.type === "checkbox" ? c.defaultChecked : c.tagName === "SELECT" ? ([...c.options].find((o) => o.defaultSelected) || c.options[0]).value : c.defaultValue, v = c.type === "checkbox" ? c.checked : c.value.trim();
      if (v !== defaut) { corps[c.name] = v; avant[c.name] = auto[c.name] ? "" : defaut; }
    }
    if (!Object.keys(corps).length) { mot.textContent = "Rien n'a changé."; return; }
    mot.textContent = ""; bloquer(f, true); const r = await noterAppareil(mac, corps); bloquer(f, false);
    if (!r.ok) { mot.textContent = r.error; return; }
    fermerFiche(); dire("Appareil enregistré", async () => { const x = await noterAppareil(mac, avant); dire(x.ok ? "Remis comme avant" : x.error); });
  }
  async function noterAppareil(mac, corps) {
    const r = await ordre("appareil", { mac, ...corps });
    if (r.ok && r.device) completer((e) => { const inv = (e.slow || {}).lan_inventory || {}; return { ...e, slow: { ...e.slow, lan_inventory: { ...inv, devices: (inv.devices || []).map((d) => (d && d.mac === mac ? r.device : d)) } } }; });
    return r;
  }
  /* scan du réseau : environ une minute ; l'avancement est relu toutes les 1,5 s, puis la liste des appareils une fois fini */
  let suivi = false;
  async function suivreScan() {
    if (suivi) return; suivi = true; const lire = (u) => fetch(u, { cache: "no-store" }).then((r) => r.json());
    try {
      for (let i = 0; i < 400; i++) {
        const lan_scan = await lire("/api/lan/scan"); completer((e) => ({ ...e, slow: { ...e.slow, lan_scan } }));
        if (lan_scan.status !== "en_cours") {
          const lan_inventory = await lire("/api/lan/inventory"); completer((e) => ({ ...e, slow: { ...e.slow, lan_inventory } }));
          const d = lan_scan.last || {}; dire(lan_scan.error ? `Scan en échec : ${lan_scan.error}` : `${d.alive} appareils vus${d.new ? `, dont ${d.new} nouveau${d.new > 1 ? "x" : ""}` : ""}`); break;
        }
        await new Promise((ok) => { setTimeout(ok, 1500); });
      }
    } catch { dire("Scan lancé, mais le serveur ne répond plus."); }
    suivi = false;
  }
  async function scanner(b) {
    b.disabled = true; const r = await ordre("scanner", { deep: true }); b.disabled = false;
    if (r.ok || /déjà en cours/.test(r.error)) suivreScan(); else dire(r.error);
  }

  /* relit les machines et refait l'analyse des failles (une à deux minutes) ; focus : la correction dont on veut le verdict, ou "" pour tout */
  let relecture = false;
  async function suivreRelecture(focus) {
    if (relecture) return; relecture = true; const lire = (u) => fetch(u, { cache: "no-store" }).then((r) => r.json());
    try {
      for (let i = 0; i < 400; i++) {
        const vulns_refresh = await lire("/api/vulns/refresh"); completer((e) => ({ ...e, derived: { ...e.derived, vulns_refresh } }));
        if (vulns_refresh.status !== "en_cours") {
          const v = await lire("/api/vulns"); completer((e) => ({ ...e, slow: { ...e.slow, vulns: v }, detail: { ...e.detail, vulns: v } }));
          const c = modele().securite.failles.verif.cible; if (vulns_refresh.error) dire(`Relecture en échec : ${vulns_refresh.error}`); else if (!focus || !c || c.id !== focus) dire("Relecture terminée"); break;
        }
        await new Promise((ok) => { setTimeout(ok, 2000); });
      }
    } catch { dire("Relecture lancée, mais le serveur ne répond plus."); }
    relecture = false;
  }
  async function reverifier(b) {
    const focus = b.dataset.reverifie, mot = b.closest(".corps, .card").querySelector(":scope > .dit"); b.disabled = true; mot.textContent = "";
    const r = await ordre("reverifier", focus ? { focus } : {});
    if (r.ok && r.accepted !== false) { suivreRelecture(focus); return; }
    b.disabled = false; mot.textContent = r.error || r.message || "Refusé par le serveur.";
  }
  /* ports libres à partir d'un numéro : une lecture, rien n'est réservé */
  async function chercherPorts(f) {
    const sortie = f.querySelector(".sortie"), de = Number(f.elements.de.value); if (!(de >= 1 && de <= 65535)) { sortie.innerHTML = '<p class="note wn">Donne un numéro entre 1 et 65535.</p>'; return; }
    if (exemple) { sortie.innerHTML = '<p class="note">Exemple : rien n\'est demandé au serveur.</p>'; return; }
    let r; try { r = await (await fetch(`/api/ports/free?host=${encodeURIComponent(f.dataset.machine)}&from=${de}&to=${Math.min(65535, de + 999)}&n=10`, { cache: "no-store" })).json(); } catch { r = { error: "Pas de réponse du serveur." }; }
    const l = Array.isArray(r.ports) ? r.ports.filter(Number.isFinite) : [];
    sortie.innerHTML = r.error ? `<p class="note wn">${esc(r.error)}</p>` : l.length ? `<div class="libres">${l.map((p) => `<button type="button" class="puce" data-copier="${p}">${p}</button>`).join("")}</div>` : '<p class="note">Aucun port libre dans les mille suivants.</p>';
  }

  addEventListener("change", (e) => { if (e.target.dataset && e.target.dataset.envoi) reglerEnvoi(e.target); });
  addEventListener("submit", (e) => {
    const n = e.target.closest("form.nommer"); if (n) { e.preventDefault(); if (n.getAttribute("aria-busy") !== "true") nommer(n); return; }
    const p = e.target.closest("form.libre"); if (p) { e.preventDefault(); chercherPorts(p); return; }
    const f = e.target.closest("form.lancer"); if (!f || !("lance" in f.dataset || "lots" in f.dataset)) return;   // les autres : dialogue.js
    e.preventDefault(); if (f.getAttribute("aria-busy") === "true") return;
    if ("lots" in f.dataset) lancerLots(f); else lancer(f, e.submitter ? e.submitter.value : "");
  });
  addEventListener("click", async (e) => {
    const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
    if ("geste" in d) geste(b);
    else if ("scan" in d) scanner(b);
    else if ("reverifie" in d) reverifier(b);
    else if (d.copier) { await copier(d.copier); dire(`${d.copier} copié`); }
    else if (d.statut) ranger(d.id, d.statut);
    else if (d.acquitte) acquitter(d.acquitte, "rouvre" in d);
    else if (d.annule) { const pied = b.closest("footer"); bloquer(pied, true); const r = await ordre("annuler", { entry: d.annule }); bloquer(pied, false); if (r.ok) { await relire(); fermerFiche(); dire("Créneau annulé"); } else pied.querySelector(".dit").textContent = r.error; }
    else if ("copie" in d) { await copier(b.parentElement.querySelector("code").textContent); b.innerHTML = ic("ok"); setTimeout(() => { b.innerHTML = ic("copier"); }, 1500); }
    else if ("defaire" in d) { const f = defaire; toast.classList.remove("on"); defaire = null; if (f) f(); }
  });
  return { occupe: () => serie, dire, copier };
}
