/* InfraDash, nouvelle interface : ce qui se passe quand on parle à l'assistant ou qu'on règle le pilote.
   Même rôle que gestes.js, pour deux fiches qui ont leur propre mémoire : la conversation, et les choix pas encore signés.
   La phrase secrète n'est ni gardée ni journalisée : elle part une fois vers le serveur et le champ est vidé. */
import { appeler, questionner } from "./actions.js";
import { nouveauTour, suivre, memoire } from "./ia.js";
import { ic } from "./outils.js";

const RYTHME_MS = 80;    // pendant une réponse, l'écran est redessiné au plus 12 fois par seconde
const MAX_TOURS = 20;

/* monter({ exemple, ui, regler, relire, dire, copier }) -> { ouvert() }
   ui() : les réglages de page tenus par app.js ; regler(cle, valeur) : en change un et redessine ; relire(nom) : relit « pilote » ou « assistant ». */
export function monter({ exemple, ui, regler, relire, dire, copier }) {
  const ordre = (nom, corps) => appeler(nom, corps, { exemple }), tours = () => ui()["ia.tours"] || [];
  let coupure = null;     // arrête la réponse en cours
  let brouillon = "";     // question commencée, gardée le temps d'aller lire un rapport

  /* ---------- l'assistant ---------- */
  const fiche = document.querySelector("#fiche"), enBas = () => { fiche.scrollTop = fiche.scrollHeight; };
  const presDuBas = () => fiche.scrollHeight - fiche.scrollTop - fiche.clientHeight < 90;
  async function demander(question, moteur) {
    const q = question.replace(/\s+/g, " ").trim().slice(0, 500); if (!q || coupure) return;
    const avant = tours(), arret = new AbortController(); coupure = arret;
    let t = nouveauTour(q, moteur, ui().page), prevu = 0;
    const montrer = () => { prevu = 0; if (coupure !== arret) return; const suit = presDuBas(); regler("ia.tours", [...avant, t].slice(-MAX_TOURS)); if (suit) enBas(); };
    montrer(); enBas();
    await questionner({ question: q, engine: moteur, view: VUES[t.vue] || "today", history: memoire(avant) }, { exemple, signal: arret.signal, surEvenement(ev) { t = suivre(t, ev); if (!prevu) prevu = setTimeout(montrer, RYTHME_MS); } });
    clearTimeout(prevu); if (arret.signal.aborted) t = { ...t, etat: "coupe" };
    if (coupure === arret) { montrer(); coupure = null; } relire("assistant");   // le nombre de questions en ligne restantes a pu changer
  }
  /* la page ouverte aide le serveur à choisir ce qu'il fait lire au modèle ; il la connaît sous son ancien nom */
  const VUES = { aujourdhui: "today", machines: "machines", reseau: "lan", securite: "vulns", historique: "journal" };
  const moteur = () => ui()["ia.moteur"] || "auto", champ = () => fiche.querySelector("[data-question-ia] textarea");
  const grandir = (z) => { z.style.height = "auto"; z.style.height = `${Math.min(150, z.scrollHeight)}px`; };
  function envoyer() { const z = champ(), q = z.value; if (!q.trim() || coupure) return; z.value = brouillon = ""; grandir(z); demander(q, moteur()); }

  async function relancer(b) {
    const quoi = b.dataset.relance, mot = b.closest("footer").querySelector(".dit"); b.disabled = true; mot.textContent = "";
    const r = await ordre(quoi, {}); b.disabled = false;
    if (!r.ok || r.accepted === false) { mot.textContent = r.error || r.message || "Refusé par le serveur."; return; }
    dire("Calcul lancé. Le résultat s'affichera ici.");   // l'état « en cours » arrive par le flux normal
  }
  async function dossier(b) {
    const mot = b.closest("footer").querySelector(".dit"); mot.textContent = ""; if (exemple) { mot.textContent = "Exemple : rien n'est demandé au serveur."; return; }
    b.disabled = true;
    try { const r = await fetch("/api/night/dossier", { cache: "no-store" }); if (!r.ok) throw new Error(r.status); await copier(await r.text()); dire("Dossier copié"); } catch { mot.textContent = "Le dossier n'a pas pu être lu."; }
    b.disabled = false;
  }

  /* ---------- le pilote ---------- */
  const bloquer = (boite, oui) => { boite.setAttribute("aria-busy", oui); boite.querySelectorAll("button, input").forEach((x) => { x.disabled = oui; }); };
  /* envoie un réglage du pilote, puis relit son état : c'est le serveur qui dit ce qui est en vigueur, jamais le bouton */
  async function regle(boite, nom, corps, bravo) {
    const mot = boite.querySelector(".dit"), secret = boite.querySelector("input[name=phrase]"); mot.textContent = ""; bloquer(boite, true);
    const r = await ordre(nom, secret ? { ...corps, pin: secret.value } : corps); bloquer(boite, false); if (secret) secret.value = "";
    if (!r.ok) { mot.textContent = [r.error, ...(Array.isArray(r.reasons) ? r.reasons : [])].filter(Boolean).join(" "); if (r.pin && secret) secret.focus(); return; }
    if (corps.classe) { regler(`pi.${corps.classe}`, null); regler("pi.renouvelle", null); }
    await relire("pilote"); dire(bravo);
  }
  async function desaccord(b) {
    const id = b.dataset.desaccord, undo = "retire" in b.dataset, avant = ui()["pi.non"] || [], mot = b.parentElement.querySelector(".dit"); b.disabled = true;
    const r = await ordre("desaccord", { decision: id, undo }); b.disabled = false; mot.textContent = r.ok ? "" : r.error;
    if (r.ok) { regler("pi.non", undo ? avant.filter((x) => x !== id) : [...avant, id]); relire("pilote"); }
  }
  const PILOTE = { arreter: [() => ({}), "Pilote arrêté"], retirer: [(d) => ({ classe: d.classe }), "Droit retiré"], lever: [(d) => ({ action: d.action }), "Le pilote pourra la proposer de nouveau"] };

  /* ---------- clavier et clics ---------- */
  addEventListener("submit", (e) => {
    const f = e.target, d = f.dataset || {}; if (!("questionIa" in d || "signe" in d || "reprise" in d)) return;
    e.preventDefault(); if (f.getAttribute("aria-busy") === "true") return;
    if ("questionIa" in d) envoyer(); else if ("signe" in d) regle(f, "signer", { classe: d.signe, mode: d.mode }, "Droit signé pour 90 jours"); else regle(f, "reprendre", {}, "Pilote remis en marche");
  });
  addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing && e.target.closest("[data-question-ia]") && e.target.nodeName === "TEXTAREA") { e.preventDefault(); envoyer(); } });
  addEventListener("input", (e) => { if (e.target.closest("[data-question-ia]")) { brouillon = e.target.value; grandir(e.target); } });
  addEventListener("click", async (e) => {
    const b = e.target.closest("button"); if (!b) return; const d = b.dataset;
    if (d.demande) demander(d.demande, moteur());
    else if ("arreteIa" in d) { if (coupure) coupure.abort(); }
    else if (d.refaire) { const t = tours()[d.refaire]; if (t) demander(t.question, "cloud"); }
    else if (d.copieReponse) { const t = tours()[d.copieReponse]; if (t) { await copier(t.texte.replace(/ ?\[[DL]\d+\]/g, "")); b.innerHTML = `${ic("ok")}Copié`; setTimeout(() => { b.innerHTML = `${ic("copier")}Copier`; }, 1500); } }
    else if ("neuve" in d) { if (coupure) coupure.abort(); coupure = null; regler("ia.tours", []); fiche.scrollTop = 0; champ().focus(); }
    else if (d.relance) relancer(b);
    else if ("dossier" in d) dossier(b);
    else if (d.desaccord) desaccord(b);
    else if (Object.hasOwn(PILOTE, d.pilote || "")) { const [corps, bravo] = PILOTE[d.pilote]; regle(b.closest(".bloc"), d.pilote, corps(d), bravo); }
  });
  /* ouverture : le clavier va droit au champ, sauf sur un téléphone où il masquerait la fiche */
  return { ouvert() { const z = champ(); if (!z) return; z.value = brouillon; grandir(z); if (matchMedia("(hover: hover)").matches) z.focus({ preventScroll: true }); if (tours().length) enBas(); } };
}
