/* Contrôle du menu d'InfraDash : 4 pages, et chacune des vues rangée une seule fois (donc toujours atteignable).
   Lit static/js/core.js et static/js/lan.js, sans serveur ni navigateur.

   Lancer : node tools/test-nav.js      Sortie : une ligne par contrôle, code retour 1 au premier échec. */
const fs = require("fs"), path = require("path"), vm = require("vm");
const dir = path.join(__dirname, "..", "static");
const lire = (f) => fs.readFileSync(path.join(dir, f), "utf8");
const core = lire("js/core.js"), lan = lire("js/lan.js"), html = lire("index.html");
let n = 0;
const check = (nom, ok) => { n++; console.log((ok ? "ok    " : "ÉCHEC ") + nom); if (!ok) process.exit(1); };

const debut = core.indexOf("const VIEWS"), fin = core.indexOf("const SUBS");
const { VIEWS, PAGES, pageOf } = vm.runInNewContext(core.slice(debut, fin) + "\n;({ VIEWS, PAGES, pageOf })");
const vues = VIEWS.map((v) => v[0]).concat([...lan.matchAll(/VIEWS\.splice\(.*?\["(\w+)"/g)].map((m) => m[1]));
const rangees = PAGES.flatMap((p) => p[3].concat(p[4] || []));

check("menu : 4 pages", PAGES.map((p) => p[1]).join(", ") === "Aujourd'hui, Machines, Réseau, Historique");
check("chaque vue est rangée une seule fois", vues.length === 17 && [...rangees].sort().join() === [...vues].sort().join());
check("chaque vue a sa section dans la page", vues.every((v) => html.includes(`id="v-${v}"`)));
check("au plus 4 onglets toujours visibles par page", PAGES.every((p) => p[3].length <= 4));
check("une vue rangée sous « Plus » retrouve sa page", pageOf("ports")[0] === "network" && pageOf("architect")[0] === "today");
console.log(`${n} contrôles passés.`);
