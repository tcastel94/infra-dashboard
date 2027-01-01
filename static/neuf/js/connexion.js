/* InfraDash, nouvelle interface : lecture en direct de l'état, lecture seule.
   Une lecture complète au départ (/api/state), puis un flux que le serveur pousse (/api/stream) : un message « live » toutes les
   2 s avec les mesures rapides, un message « full » toutes les 20 s avec le reste. Même principe qu'un « tail -f » qui se relance tout seul.
   Contrôles des fonctions pures : node tools/test-neuf.mjs */

const REPRISE_MS = 3000;    // attente avant de rouvrir un flux coupé
const COUPE_S = 20;         // au-delà, les valeurs affichées ne sont plus d'actualité

/* âge du dernier message, en secondes -> état de la connexion (mêmes seuils que l'interface actuelle) */
export const fraicheur = (ageS) => (ageS < 6 ? "direct" : ageS < COUPE_S ? "ralenti" : "coupe");

/* nouvel état après un message. « live » est partiel : une mesure absente du message garde sa valeur précédente. */
export function fusion(etat, message, complet) {
  const suite = { ...etat, t: message.t ?? etat.t, build: etat.build ?? message.build, live: { ...etat.live, ...message.live } };
  if (complet) { suite.slow = message.slow || {}; suite.derived = message.derived || {}; suite.events = message.events || []; }
  return suite;
}

/* le serveur a été mis à jour depuis l'ouverture de la page : sans rechargement, l'ancien code resterait en mémoire */
export const doitRecharger = (etat, message) => !!(etat.build && message.build && etat.build !== message.build);

/* Ouvre la lecture. surEtat(etat) à chaque message, surFraicheur(mot, ageS) chaque seconde, surVersion() si le serveur a changé.
   Rend { fermer, completer, exemple } ; completer(f) remplace l'état par f(état) après une relecture ciblée (gestes.js). Sur l'adresse ?demo=calme|rouge|panne : jeu d'exemple inventé, aucun flux, fraîcheur « exemple ». */
export function ouvrir({ surEtat, surFraicheur, surVersion }) {
  let etat = {}, dernier = Date.now(), flux = null, reprise = 0, ferme = false;
  const demo = (new URLSearchParams(location.search).get("demo") || "").match(/^(calme|rouge|panne)$/);
  if (demo) {
    fetch(`/demo/neuf-${demo[1]}.json`).then((r) => r.json()).then((d) => { surFraicheur("exemple", 0); etat = d; surEtat(d); });
    return { fermer() {}, completer(f) { etat = f(etat); surEtat(etat); }, exemple: true };
  }
  const recevoir = (message, complet) => {
    if (ferme) return;
    if (doitRecharger(etat, message)) surVersion();
    etat = fusion(etat, message, complet); dernier = Date.now(); surEtat(etat); surFraicheur("direct", 0);
  };
  const brancher = () => {
    clearTimeout(reprise); if (ferme) return;
    if (flux) flux.close();
    flux = new EventSource("/api/stream");
    flux.addEventListener("live", (e) => recevoir(JSON.parse(e.data), false));
    flux.addEventListener("full", (e) => recevoir(JSON.parse(e.data), true));
    flux.onerror = () => { flux.close(); clearTimeout(reprise); reprise = setTimeout(brancher, REPRISE_MS); };
  };
  // Wi-Fi perdu ou téléphone sorti de veille : le navigateur ne signale pas toujours la coupure, on rouvre après 20 s de silence
  let essai = 0;
  const horloge = setInterval(() => {
    const age = (Date.now() - dernier) / 1000; surFraicheur(fraicheur(age), age);
    if (age >= COUPE_S && Date.now() - essai > COUPE_S * 1000) { essai = Date.now(); brancher(); }
  }, 1000);
  fetch("/api/state", { cache: "no-store" }).then((r) => r.json()).then((d) => recevoir(d, true)).catch(() => { /* le flux prendra le relais */ });
  brancher();
  return { fermer() { ferme = true; clearInterval(horloge); clearTimeout(reprise); if (flux) flux.close(); }, completer(f) { etat = f(etat); surEtat(etat); }, exemple: false };
}
