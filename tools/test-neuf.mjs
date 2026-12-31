/* Contrôles de la nouvelle interface (static/neuf) qui ne demandent ni serveur, ni navigateur, ni machine.
   Lancer : node tools/test-neuf.mjs      Sortie : une ligne par contrôle, code retour 1 au premier échec. */
let n = 0;
const controle = (nom, ok) => { n++; console.log((ok ? "ok    " : "ÉCHEC ") + nom); if (!ok) process.exit(1); };
const depuis = (chemin) => import(new URL("../static/" + chemin, import.meta.url));

/* ---------- three.js figé ---------- */
const T = await depuis("vendor/three-0.188.0.min.js");
controle("three : version 188", T.REVISION === "188");
controle("three : modules complémentaires", ["RoundedBoxGeometry", "EffectComposer", "RenderPass", "UnrealBloomPass", "OutputPass", "Reflector"].every((k) => typeof T[k] === "function"));

console.log(`${n} contrôles passés.`);
