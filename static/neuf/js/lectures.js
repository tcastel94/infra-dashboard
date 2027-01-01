/* InfraDash, nouvelle interface : les lectures à la demande. Le flux normal (connexion.js) ne porte que ce qui sert partout ; le détail des
   failles, la liste des ports, le pilote et l'assistant sont lus seulement quand l'écran les montre, puis relus de temps en temps.
   Lecture seule : uniquement des GET, sur une liste fermée. Ce qui est lu se range dans etat.detail, que le traducteur lit (securite.js…). */
export const LECTURES = { vulns: ["/api/vulns", 600], ports: ["/api/ports", 30], pilote: ["/api/pilot", 15], assistant: ["/api/chat/status", 60] };   // route, et âge maximal en secondes
const REPRISE_S = 8;   // après un échec

/* ce que l'écran demande : page, onglet, et genre de la fiche ouverte */
export function besoins({ page, onglet, fiche }) {
  const l = new Set();
  if (fiche === "faille") l.add("vulns");
  if ((page === "securite" && onglet === "ports") || fiche === "portouvert") l.add("ports");
  if (page === "aujourdhui" || fiche === "pilote") l.add("pilote");
  if (fiche === "assistant") l.add("assistant");
  return [...l];
}

/* monter({ exemple, completer, ou }) -> { passer(), relire(nom) } ; ou() : { page, onglet, fiche } du moment. En exemple, tout est déjà dans le jeu d'exemple. */
export function monter({ exemple, completer, ou, lire = (u) => fetch(u, { cache: "no-store" }).then((r) => { if (!r.ok) throw new Error(r.status); return r.json(); }) }) {
  const lus = new Map(), cours = new Set();   // nom -> instant où la relire
  async function relire(nom) {
    if (exemple || cours.has(nom)) return; cours.add(nom);
    try { const d = await lire(LECTURES[nom][0]); lus.set(nom, Date.now() + LECTURES[nom][1] * 1000); completer((e) => ({ ...e, detail: { ...e.detail, [nom]: d } })); }
    catch { lus.set(nom, Date.now() + REPRISE_S * 1000); }
    cours.delete(nom);
  }
  const passer = () => { if (typeof document !== "undefined" && document.hidden) return; for (const n of besoins(ou())) if (!(lus.get(n) > Date.now())) relire(n); };
  if (!exemple && typeof document !== "undefined") setInterval(passer, 2000);
  return { passer, relire };
}
