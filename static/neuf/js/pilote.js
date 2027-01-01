/* InfraDash, nouvelle interface : le pilote (infradash/pilot.py), traduit pour l'écran.
   Le pilote est un opérateur à droits limités : par sorte d'action, il observe, il prévient puis agit, ou il agit seul. Ces droits se signent
   avec la phrase secrète et expirent au bout de 90 jours. Deux sources à ne pas confondre :
     les décisions disent ce qu'il a voulu faire ; les lancements, relus dans l'agenda, disent ce qui est vraiment parti.
   Rien n'est dit « fait » ni « pas lancé » sans preuve : dans le doute, c'est « à confirmer ». */
import { objet, liste, texte, textes, nombre } from "./lire.js";
import { MACHINES } from "./travaux.js";
import { octets, heure } from "./outils.js";

const MODES = ["ombre", "préavis", "autonome"];
/* nom court par sorte d'action ; une sorte inconnue garde le nom donné par le serveur */
const NOMS = { redemarrage: "Redémarrer un conteneur malade", maj_images: "Mettre à jour une application", maj_maison: "Reconstruire une image maison" };
const LIMITES = { redemarrage: "Sur le NAS et le Homelab, jamais une base de données.", maj_images: "Sur le NAS, la nuit, une par nuit, jamais une application avec base de données.", maj_maison: "Sur le NAS, la nuit, une par nuit, jamais un projet avec base de données." };
const RAPPELS = {
  maj_images: "Revenir en arrière remet l'ancienne image, pas les données. Si une application a transformé ses données, le seul recours est la sauvegarde Appdata, restaurée à la main. Une application dont la base tourne dans un autre projet n'est pas reconnue : ne la laisse pas au pilote.",
  maj_maison: "Revenir en arrière remet l'image d'avant, pas les données. Une reconstruction retélécharge ses dépendances : le résultat n'est pas exactement la même application.",
};
const lieu = (h) => MACHINES[h] || texte(h);
const entier = (v) => Number.isInteger(v) && v >= 0;

/* un lancement relu dans l'agenda -> [mots, couleur] */
function issue(r) {
  const parti = r.launched === true, compte = entier(r.done) && entier(r.total), s = texte(r.status);
  if (s === "planifié") return ["Programmé", "ok"];
  if (s === "en cours") return ["En cours", "ok"];
  if (s === "fait") return compte && r.done < r.total ? [`Fait en partie, ${r.done} sur ${r.total}`, "wn"] : ["Fait", "ok"];
  if (!parti && ["échec", "reporté", "périmé", "annulé", "simulé"].includes(s)) return ["Pas lancé", "off"];
  if (s === "échec" && r.undo === "fait") return r.done === 0 ? ["Échec, remis comme avant", "wn"] : ["Échec, retour arrière partiel : à vérifier", "wn"];
  if (s === "échec") return ["Échec après lancement : à confirmer", "cr"];
  if (s === "reporté" || s === "périmé") return ["Interrompu après lancement : à confirmer", "wn"];
  return ["À confirmer", "wn"];
}

/* valeurs relevées au moment d'une décision ; une valeur absente est « inconnu », jamais un « non » */
function faitsDe(f) {
  if (!f || typeof f !== "object" || Array.isArray(f)) return [];
  const oui = (v) => (v === true ? "oui" : v === false ? "non" : "inconnu"), age = nombre(f.backup_age_h), slot = nombre(f.slot), place = nombre(f.docker_free);
  return [["Créneau", slot === null ? "aucun" : heure(slot)], ["Dernière sauvegarde", age === null ? "inconnue" : age < 1 ? "il y a moins d'une heure" : `il y a ${Math.round(age)} h`],
    ["Conteneurs relus", oui(f.targets_ok)], ["Machine déjà occupée", oui(f.host_busy_night)], ["Nuit déjà prise", oui(f.night_taken)], ["Base de données", oui(f.db_project)],
    ...("docker_free" in f ? [["Place libre pour Docker", place === null ? "inconnue" : octets(place)]] : []), ...("worst_end_ok" in f ? [["Fini avant 8 h au pire", oui(f.worst_end_ok)]] : [])];
}
const enquete = (e) => (e && typeof e === "object" && !Array.isArray(e) ? { nom: texte(e.name), lieu: lieu(e.host), t: nombre(e.t), etat: texte(e.state), sante: texte(e.health), relances: nombre(e.restarts), image: texte(e.image), contexte: textes(e.contexte), journal: textes(e.logs) } : null);

const VERDICTS = { attendre: ["Il attend", "off"], "écarté": ["Écarté", "off"] };
function decision(d) {
  const observe = d.mode === "ombre", lancer = d.verdict === "lancer", [mot, ton] = lancer ? [observe ? "Aurait lancé" : "A décidé d'agir", "ok"] : VERDICTS[d.verdict] || ["À confirmer", "wn"];
  return { id: texte(d.id), t: nombre(d.t), titre: texte(d.title), classe: texte(d.classe), mot, ton, raison: texte(d.raison), faits: faitsDe(d.faits), notes: textes(d.faits), contestable: observe && lancer && !!texte(d.id), enquete: enquete(d.enquete) };
}
function classe(c) {
  const can = objet(c.can), droit = (m) => { const [ok, raisons] = Array.isArray(can[m]) ? can[m] : []; return { ok: ok === true, raisons: textes(raisons) }; }, id = texte(c.id), s = c.tonight && nombre(c.tonight.slot) !== null ? c.tonight : null;
  const saute = nombre(c.tripped_at), depuis = nombre(c.mode_since), mode = MODES.includes(c.effective) ? c.effective : "ombre";
  return { id, nom: NOMS[id] || texte(c.label), limites: LIMITES[id] || "", rappel: RAPPELS[id] || "", mode, signe: MODES.includes(c.mode) ? c.mode : "ombre", delai: id === "redemarrage" ? "15 minutes" : "3 heures", droits: { "préavis": droit("préavis"), autonome: droit("autonome") },
    expire: mode === "ombre" ? null : nombre(c.mandate_expires), saute: saute !== null && saute >= (depuis ?? 0) ? saute : null, reussites: nombre(c.manual_ok),
    nuit: "tonight" in c, soir: s ? { titre: texte(s.title), debut: s.slot, depose: s.deposited === true } : null };
}

export function pilote(brut) {
  const d = objet(brut), lu = Array.isArray(d.classes);
  return { lu, arrete: d.stopped === true, essai: d.staging === true, classes: liste(d.classes).filter((c) => texte(c.id)).map(classe),
    annonces: liste(d.notices).map((n) => ({ titre: texte(n.title), lieu: lieu(n.host), t: nombre(n.at) })),
    lances: Array.isArray(d.runs) ? liste(d.runs).map((r) => { const [mot, ton] = issue(r); return { titre: texte(r.title), lieu: lieu(r.host), t: nombre(r.start), mot, ton }; }) : null,
    decisions: liste(d.decisions).map(decision), enquetes: liste(d.enquetes).map(enquete), retenues: liste(d.holds).filter((h) => texte(h.action)).map((h) => ({ id: h.action, titre: texte(h.titre), jusqua: nombre(h.until) })) };
}
