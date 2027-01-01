/* InfraDash, nouvelle interface : le SEUL fichier qui envoie un ordre au serveur. Tout le reste de /neuf/ ne fait que lire.
   La liste des ordres est fermée, comme une règle sudoers : un nom d'ordre -> une route. Le serveur garde le dernier mot (phrase secrète,
   contrôles avant lancement, grammaire de remedy.py) : ce fichier ne donne aucun droit de plus que l'ancienne interface. */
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
};
const SANS_REPONSE = "Pas de réponse du serveur. L'ordre est peut-être parti : regarde la liste avant de recommencer.";

/* Envoie un ordre. Rend toujours un objet { ok, error, ... } : une panne du réseau est une réponse comme une autre, à afficher.
   exemple : sur ?demo=…, rien ne part. envoyer : remplaçable pour les contrôles. */
export async function appeler(nom, corps, { exemple = false, envoyer = fetch } = {}) {
  if (exemple) return { ok: false, error: "Exemple : rien n'est envoyé." };
  let r;
  try {
    r = await envoyer(ROUTES[nom], { method: "POST", headers: { "Content-Type": "application/json", "X-InfraDash": "1" }, body: JSON.stringify(corps) });
  } catch { return { ok: false, error: SANS_REPONSE }; }
  let d = null;
  try { d = await r.json(); } catch { /* page d'erreur d'un relais : pas du JSON */ }
  if (!d || typeof d !== "object") return { ok: false, error: r.ok ? SANS_REPONSE : `Le serveur a répondu une erreur (${r.status}).` };
  return { ...d, ok: r.ok && d.ok !== false && !d.error, error: d.error || (r.ok ? (d.ok === false ? "Refusé par le serveur." : "") : `Le serveur a répondu une erreur (${r.status}).`) };
}
