/* InfraDash, nouvelle interface : la sécurité, traduite pour l'écran. Partie du traducteur (donnees.js l'appelle).
   Sources : slow.vulns (infradash/vulns.py), slow.netscan, derived.vulns_refresh, slow.egress (egress.py), slow.ports (ports.py), slow.public,
   live.tailscale. Ce qui est trop gros pour le flux arrive à part, à la demande, dans detail (lectures.js).
   Fonctions pures. Contrôles : node tools/test-neuf.mjs

   Securite = {
     failles: { lu, t, prochaine, comptes: { critique, haute, moyenne, basse }, logiciels: { vus, total }, actions: [Faille], fins: [Fin], verif, maison },
     sorties: { lu, t, maison: { lat, lon }, dest: [Sortie], pays, sources, constats, comptes, muettes: [nom de machine], note, credit },
     ports: { nas | homelab | clawhost: { etat: lu | muet | attente, erreur, t, liste: [Port] | null, conflits, libres, bandes } },
     ouvert: { domaines: [Site], distants: [Appareil relié à distance], lu } }
   detail et liste à null : pas encore demandé. Une liste vide veut dire « aucun », jamais « je ne sais pas ». */
import { objet, liste, texte, textes, nombre } from "./lire.js";
import { MACHINES } from "./travaux.js";

const PRIORITES = ["critique", "haute", "moyenne", "basse"], EXPOSITIONS = ["internet", "lan", "local"], RISQUES = ["eleve", "moyen", "faible"];
const parmi = (v, l, sinon) => (l.includes(v) ? v : sinon), lieu = (h) => MACHINES[h] || "Réseau";

/* ---------- failles ---------- */
const cve = (f) => ({ id: texte(f.id), titre: texte(f.title) || texte(f.summary), gravite: nombre(f.cvss), priorite: parmi(f.priority, PRIORITES, "basse"), exploitee: f.kev === true, corrigee: texte(f.fixed), sansCorrectif: f.nofix === true, composant: texte(f.component) });

/* bilan d'une relecture. « corrige » ne vient que du serveur, et seulement quand il a relu la machine : tout mot inconnu devient « incertain » */
const VERDICTS = ["corrige", "incertain", "ameliore", "toujours", "aggrave"];
function verif(r) {
  const d = objet(r.diff), c = objet(d.focus), n = (k) => liste(d[k]).length, fini = r.status === "ok" && nombre(d.before) !== null;
  return { enCours: r.status === "en_cours", phase: texte(r.phase), depuis: nombre(r.started), attendu: nombre(r.expected_s), fini: nombre(r.finished), visee: texte(r.focus), erreur: r.status === "erreur" ? texte(r.error) || "L'analyse a échoué." : "",
    bilan: fini ? { resolues: n("resolved"), ameliorees: n("improved"), aggravees: n("worse"), nouvelles: n("added"), incertaines: n("uncertain") } : null,
    cible: c.id ? { id: texte(c.id), titre: texte(c.title), lieu: lieu(c.host), mot: parmi(c.verdict, VERDICTS, "incertain"), pourquoi: texte(c.why), relue: c.reread !== false, sauvegarde: c.snapshot === true } : null };
}

function failles(slow, der, detail, machines, taches) {
  const v = objet(slow.vulns), s = objet(v.stats), lu = nombre(v.generated_at) !== null, par = objet(s.actions_by_priority), complet = objet(detail.vulns), dig = objet(objet(slow.netscan).digest);
  const cves = Array.isArray(complet.findings) ? new Map(liste(complet.findings).map((f) => [f.id, f])) : null, dedans = new Map(liste(complet.actions).map((a) => [a.id, textes(a.findings)]));
  const tenue = new Map(taches.flatMap((x) => [...x.membres.filter((k) => k.startsWith("vuln:")).map((k) => k.slice(5)), ...x.interventions.map((i) => i.id)].map((id) => [id, x.cle])));
  return {
    lu, t: nombre(v.generated_at), prochaine: nombre(v.next_refresh), partiel: s.partial === true,
    comptes: Object.fromEntries(PRIORITES.map((p) => [p, lu ? nombre(par[p]) ?? liste(v.actions).filter((a) => a.priority === p).length : null])),
    logiciels: { vus: nombre(s.scanned_components), total: nombre(s.total_components) },
    actions: liste(v.actions).filter((a) => texte(a.id)).map((a) => ({
      id: a.id, titre: texte(a.title) || texte(a.component) || a.id, composant: texte(a.component), machine: texte(a.host), lieu: lieu(a.host), conteneur: texte(a.container), conteneurs: textes(a.containers),
      version: texte(a.version), cible: texte(a.target_version), priorite: parmi(a.priority, PRIORITES, "basse"), score: nombre(a.max_score), n: nombre(a.n_findings) || 0, critiques: nombre(a.n_critical) || 0, sansCorrectif: nombre(a.n_nofix) || 0,
      exploitee: a.kev === true, exposition: parmi(a.exposure, EXPOSITIONS, "inconnue"), ou: texte(a.exposure_detail), remede: texte(a.remediation), commandes: textes(a.commands), majeure: a.major === true, genre: texte(a.kind),
      tache: tenue.get(a.id) || null, lisible: !machines[a.host] || machines[a.host].etat === "marche", detail: cves ? (dedans.get(a.id) || []).map((id) => cves.get(id)).filter(Boolean).map(cve) : null })),
    fins: liste(v.eol).map((x) => ({ composant: texte(x.component), conteneur: texte(x.container), machine: texte(x.host), lieu: lieu(x.host), version: texte(x.version), finie: x.status === "fin de vie", depuis: nombre(x.days_past), suivante: texte(x.latest), branche: texte(x.best_cycle) })),
    verif: verif(objet(der.vulns_refresh)),
    maison: { t: nombre(dig.last_scan_ok) ?? nombre(dig.last_scan), failles: liste(dig.active).map((x) => ({ appareil: texte(x.device), produit: [x.product, x.version].filter((k) => typeof k === "string" && k).join(" "), n: nombre(x.n) || 0, gravite: nombre(x.max_cvss), pourquoi: texte(x.why), sure: x.precise === true })),
      attention: liste(dig.attention).map((x) => ({ appareil: texte(x.device), titre: texte(x.title), detail: texte(x.detail) })) },
  };
}

/* ---------- ce qui sort vers Internet ---------- */
function sorties(slow) {
  const e = objet(slow.egress), lu = nombre(e.generated_at) !== null && Array.isArray(e.destinations), cat = objet(e.categories), st = objet(e.stats), cov = objet(e.coverage), maison = objet(e.home);
  const genre = (k) => texte(objet(cat[k]).label) || "Inconnu", par = (a, b) => RISQUES.indexOf(a.risque) - RISQUES.indexOf(b.risque) || b.conns - a.conns;
  const dest = liste(e.destinations).map((d) => ({
    id: texte(d.ip), nom: texte(d.service) || texte(d.org) || textes(d.domains)[0] || texte(d.ptr) || texte(d.ip), org: texte(d.org), domaines: textes(d.domains), pays: texte(d.country_name) || "Pays inconnu", code: texte(d.country), region: texte(d.region),
    lat: nombre(d.lat), lon: nombre(d.lon), flottante: d.anycast === true, genre: genre(d.category), risque: parmi(d.risk, RISQUES, "moyen"), pourquoi: texte(d.why), conns: nombre(d.conns) || 0, ports: (Array.isArray(d.ports) ? d.ports : []).filter(Number.isFinite),
    horsUE: d.eu !== true, rgpd: d.gdpr === true, nouvelle: d.is_new === true, depuis: nombre(d.first_seen), vue: nombre(d.last_seen),
    sources: liste(d.sources).map((s) => ({ nom: texte(s.name) || lieu(s.host), machine: texte(s.host), lieu: lieu(s.host), conns: nombre(s.conns) || 0 })),
    bloquer: liste(d.block).map((b) => ({ ou: texte(b.method), comment: texte(b.how), regle: texte(b.rule), effet: texte(b.impact) })) })).sort(par);
  return {
    lu, t: nombre(e.generated_at), erreur: texte(e.error), maison: { lat: nombre(maison.lat), lon: nombre(maison.lon) }, dest,
    pays: liste(e.countries).map((p) => ({ code: texte(p.code), nom: texte(p.name), lat: nombre(p.lat), lon: nombre(p.lon), conns: nombre(p.conns) || 0, n: nombre(p.n_dest) || 0, horsUE: p.eu !== true, risque: parmi(p.risk, RISQUES, "moyen") })),
    sources: liste(e.by_source).map((s) => ({ nom: texte(s.name), machine: texte(s.host), lieu: lieu(s.host), n: nombre(s.n_dest) || 0, conns: nombre(s.conns) || 0, pays: textes(s.countries).length, risque: parmi(s.risk, RISQUES, "moyen") })),
    constats: liste(e.findings).map((f) => ({ titre: texte(f.title), detail: texte(f.detail), action: texte(f.action), grave: f.level === "crit" })),
    comptes: { dest: lu ? dest.length : null, pays: lu ? nombre(st.n_countries) : null, horsUE: lu ? nombre(st.n_outside_eu) : null, risque: lu ? dest.filter((d) => d.risque === "eleve").length : null, nouvelles: lu ? dest.filter((d) => d.nouvelle).length : null },
    muettes: Object.keys(MACHINES).filter((h) => cov[h] && objet(cov[h]).ok !== true).map(lieu), note: texte(cov.note), credit: texte(e.attribution),
  };
}

/* ---------- ports ouverts ---------- */
const PORTEES = { all: "reseau", lan: "reseau", local: "local", tailscale: "tailscale", docker: "docker" };
function ports(slow, detail, machines) {
  const resume = objet(objet(slow.ports).hosts), complet = detail.ports && objet(objet(detail.ports).hosts);
  return Object.fromEntries(Object.keys(MACHINES).map((h) => {
    const r = objet(resume[h]), c = complet ? objet(complet[h]) : null, libre = objet(c && c.free), allumee = !machines[h] || machines[h].etat === "marche";
    return [h, {
      etat: r.ok === true && allumee ? "lu" : r.ok === undefined && allumee ? "attente" : "muet", erreur: texte(r.error), t: nombre(r.t), source: texte(r.source), n: nombre(r.n_ports), libres: nombre(libre.n_free),
      liste: c && Array.isArray(c.ports) ? liste(c.ports).map((p) => {
        const noms = textes(p.domains);
        return { cle: `${h}/${p.proto}/${p.port}/${texte(p.owner) || texte(p.process)}`, port: nombre(p.port), proto: texte(p.proto), service: texte(p.service), qui: texte(p.owner) || texte(p.process), docker: p.kind === "docker", reserve: p.state === "réservé", base: p.db === true, domaines: noms, portee: noms.length ? "internet" : PORTEES[p.bind] || "autre" };
      }) : null,
      conflits: liste(r.conflicts).map((k) => ({ port: nombre(k.port), proto: texte(k.proto), texte: texte(k.text), grave: k.level === "crit" })),
      bandes: liste(libre.bands).map((b) => ({ nom: texte(b.label), libres: nombre(b.free), total: nombre(b.total), exemples: (Array.isArray(b.sample) ? b.sample : []).filter(Number.isFinite) })) }];
  }));
}

/* ---------- ce qui est ouvert vers la maison : sites publiés, accès à distance ---------- */
function ouvert(slow, live, machines) {
  const ts = objet(live.tailscale), sites = objet(slow.public);
  return {
    lu: Array.isArray(sites.endpoints),
    /* repond : null quand la machine qui tient le site est éteinte, ce n'est alors pas une panne du site */
    domaines: liste(sites.endpoints).map((d) => ({ nom: texte(d.domain), vers: texte(d.backend), machine: texte(d.backend_host), lieu: MACHINES[d.backend_host] || "", port: nombre(d.port), repond: machines[d.backend_host] && machines[d.backend_host].etat !== "marche" ? null : d.ok === true, code: nombre(d.code), ms: nombre(d.ms), cert: nombre(d.cert_days), autorite: texte(d.issuer) }))
      .sort((a, b) => (a.repond === false ? 0 : 1) - (b.repond === false ? 0 : 1) || (a.cert ?? 9999) - (b.cert ?? 9999)),
    distants: liste(ts.peers).map((p) => ({ nom: texte(p.host) || texte(p.dns), systeme: texte(p.os), enLigne: p.online === true, direct: p.direct === true, relais: texte(p.relay), vu: nombre(p.last_seen), cle: nombre(p.key_expiry) })).sort((a, b) => b.enLigne - a.enLigne || a.nom.localeCompare(b.nom, "fr")),
  };
}

/* taches : celles de travaux.js, pour dire laquelle sait corriger une faille */
export function securite({ slow, live, der, detail, machines, taches }) {
  return { failles: failles(slow, der, detail, machines, taches), sorties: sorties(slow), ports: ports(slow, detail, machines), ouvert: ouvert(slow, live, machines) };
}
