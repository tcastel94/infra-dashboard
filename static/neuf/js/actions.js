/* InfraDash, nouvelle interface : le SEUL fichier qui envoie un ordre au serveur. Tout le reste de /neuf/ ne fait que lire.
   La liste des ordres est fermée, comme une règle sudoers : un nom d'ordre -> une route. Le serveur garde le dernier mot (phrase secrète,
   contrôles avant lancement, grammaire de remedy.py) : ce fichier ne donne aucun droit de plus que l'ancienne interface. */
import { couper } from "./ia.js";

export const ROUTES = {
  valider: "/api/maint/approve",   // { item, start | now, pin }
  annuler: "/api/maint/cancel",    // { entry }
  ranger: "/api/todo/set",         // { key, status: done | later | ignore | open }
  geste: "/api/actions/run",       // { id } d'une action du catalogue, sans danger
  acquitter: "/api/alerts/ack",    // { key, undo }
  reglages: "/api/settings",       // { notify_unraid | notify_warn }
  scanner: "/api/lan/scan",        // { deep } : balayage du réseau local, ne modifie aucun appareil
  appareil: "/api/lan/device",     // { mac, name | room | icon | cat | conn | trusted } : fiche tenue par InfraDash, rien n'est envoyé à l'appareil
  reverifier: "/api/vulns/refresh", // { focus } : relit les machines et refait l'analyse des failles, ne corrige rien
  question: "/api/chat/ask",       // { question, engine, view, history } : réponse au fil de l'eau, voir questionner()
  analyse: "/api/ai/run",          // {} : relance l'analyse des risques par l'IA locale
  conseils: "/api/architect/run",  // {} : relance les conseils d'architecture
  arreter: "/api/pilot/stop",      // {} : arrête le pilote, sans phrase secrète (ça ne peut rien casser)
  reprendre: "/api/pilot/resume",  // { pin }
  signer: "/api/pilot/mandate",    // { classe, mode, pin } : donne ou renouvelle un droit, 90 jours
  retirer: "/api/pilot/revoke",    // { classe } : retire un droit, sans phrase secrète
  lever: "/api/pilot/release",     // { action } : le pilote pourra la proposer de nouveau ; ne lance rien
  desaccord: "/api/pilot/disagree", // { decision, undo }
};
const SANS_REPONSE = "Pas de réponse du serveur. L'ordre est peut-être parti : regarde la liste avant de recommencer.";

const EN_TETES = { "Content-Type": "application/json", "X-InfraDash": "1" };

/* Envoie un ordre. Rend toujours un objet { ok, error, ... } : une panne du réseau est une réponse comme une autre, à afficher.
   exemple : sur ?demo=…, rien ne part. envoyer : remplaçable pour les contrôles. */
export async function appeler(nom, corps, { exemple = false, envoyer = fetch } = {}) {
  if (exemple) return { ok: false, error: "Exemple : rien n'est envoyé." };
  let r;
  try {
    r = await envoyer(ROUTES[nom], { method: "POST", headers: EN_TETES, body: JSON.stringify(corps) });
  } catch { return { ok: false, error: SANS_REPONSE }; }
  let d = null;
  try { d = await r.json(); } catch { /* page d'erreur d'un relais : pas du JSON */ }
  if (!d || typeof d !== "object") return { ok: false, error: r.ok ? SANS_REPONSE : `Le serveur a répondu une erreur (${r.status}).` };
  return { ...d, ok: r.ok && d.ok !== false && !d.error, error: d.error || (r.ok ? (d.ok === false ? "Refusé par le serveur." : "") : `Le serveur a répondu une erreur (${r.status}).`) };
}

/* Pose une question à l'assistant. La réponse arrive morceau par morceau : surEvenement(ev) est appelé pour chacun, et toujours une dernière fois
   avec « done » ou « error ». signal : pour l'interrompre (bouton Arrêter) ; une question interrompue n'appelle plus rien. */
const REPONSE_EXEMPLE = "Ceci est une réponse d'exemple, écrite à la main : aucune IA n'a été interrogée.\n\n- Le **disque 4** est rempli à 88 % [D1]\n- À ce rythme, il sera plein dans 7 semaines [D2]\n\nPour voir ce qui prend de la place :\n```\ndu -xh --max-depth=1 /mnt/disk4 | sort -h\n```";
const SOURCES_EXEMPLE = [{ id: "D1", title: "Disques du NAS", text: "Disque 4 : 88 % rempli, 41 °C.", view: "storage" }, { id: "D2", title: "Prévisions", text: "Disque 4 presque plein dans 49 jours.", view: "ai" }, { id: "D3", title: "Notes par domaine", text: "Stockage : 81 sur 100.", view: "scores" }];
export async function questionner(corps, { exemple = false, surEvenement, signal, envoyer = fetch, attendre = (ms) => new Promise((ok) => { setTimeout(ok, ms); }) }) {
  if (exemple) {
    await attendre(500); surEvenement({ type: "start", engine: "local", model: "exemple", notices: [], sources: SOURCES_EXEMPLE, logs: [] });
    for (const mot of REPONSE_EXEMPLE.match(/\S+\s*/g)) { if (signal && signal.aborted) return; await attendre(30); surEvenement({ type: "delta", text: mot }); }
    surEvenement({ type: "done", answer: REPONSE_EXEMPLE, cited: ["D1", "D2"], uncited: false, engine: "local", model: "exemple", can_cloud: false }); return;
  }
  let fini = false; const passer = (evs) => { for (const ev of evs) { if (ev.type === "done" || ev.type === "error") fini = true; surEvenement(ev); } };
  try {
    const r = await envoyer(ROUTES.question, { method: "POST", signal, headers: EN_TETES, body: JSON.stringify(corps) });
    if (!r.ok) { surEvenement({ type: "error", error: `Le serveur a répondu une erreur (${r.status}).` }); return; }
    const flux = r.body.getReader(), lecteur = new TextDecoder(); let reste = "", evs;
    for (;;) {
      const { done, value } = await flux.read(); if (done) break;
      [evs, reste] = couper(reste, lecteur.decode(value, { stream: true })); passer(evs);
    }
    passer(couper("", `${reste}\n`)[0]);
    if (!fini) surEvenement({ type: "error", error: "La réponse s'est arrêtée en route." });
  } catch { if (!(signal && signal.aborted)) surEvenement({ type: "error", error: "Pas de réponse du serveur." }); }
}
