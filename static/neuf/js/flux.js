/* InfraDash, nouvelle interface : ce qui est posé sur le plateau des flux (plateau.js). Un bouton par machine, par pièce et par appareil,
   ce qui s'allume au survol, et le cadrage. La 3D dessine, ce fichier écrit et décide.
   Les étiquettes sont du HTML ordinaire placé par-dessus l'image : le clavier, le lecteur d'écran et le zoom du navigateur marchent dessus. */
import { esc, ic, borne } from "./outils.js";
import { debit } from "./donnees.js";
import { USAGES, MACHINES_RESEAU, trouver, noeudDe } from "./reseau.js";
import { eclairage, idPiece } from "./implantation.js";
import { nomDe, ouvreDe, echangesDe, SANS_PIECE } from "./vue-reseau.js";

/* de quel côté de la machine écrire son nom (g : gauche, d : droite, b : dessous), et largeur de la zone à cliquer, en unités du plateau */
const COTE = { internet: "d", routeur: "g", nas: "b", switch: "g", homelab: "b", clawhost: "b", ha: "b", tempo: "b", repeteur: "g" }, PRISE = { nas: 2.7, routeur: 2.7, switch: 2.7, clawhost: 2.2, homelab: 2.2 };
const petit = () => innerWidth <= 760;

/* monter({ couche }) ; couche : l'élément qui porte les étiquettes, par-dessus la scène */
export function monter({ couche }) {
  let P = null, m = null, vus = [], el = new Map(), signature = "", sur = {}, reglages = { piece: null, usage: null, fiche: null }, actif = false;
  const pieceChoisie = () => (reglages.piece === null ? null : m.lan.pieces.find((p) => p.nom === reglages.piece) || null), noeudFiche = () => (reglages.fiche ? noeudDe(m, ...reglages.fiche) : null);
  const total = (n) => vus.filter((e) => e.usage !== "na" && (e.a === n || e.b === n)).reduce((s, e) => s + e.mbps, 0);

  /* ---------- étiquettes ---------- */
  const bouton = (id, classe, attributs, dedans) => `<button class="${classe}" data-cle="${esc(id)}" ${attributs}>${dedans}</button>`, ouvre = (n) => { const [g, id] = ouvreDe(n); return `data-noeud="${esc(n)}" data-ouvre="${g}" data-id="${esc(id)}"`; };
  function ecrire() {
    const s = JSON.stringify(P.plan.map((d) => [d.nom, d.appareils])); if (s === signature) return; signature = s;
    couche.innerHTML = P.plan.map((d) => {   // la zone à cliquer d'une pièce a la forme de sa dalle : un losange
      const t = (50 * (d.p - d.l)) / (d.l + d.p), nom = d.nom || SANS_PIECE;
      return bouton(idPiece(d.nom), "et-piece", `data-piece="${esc(d.nom)}" aria-label="${esc(nom)}, ${d.appareils.length} appareil${d.appareils.length > 1 ? "s" : ""}"`, `<i class="prise" style="clip-path:polygon(0 ${50 + t}%,${50 + t}% 0,100% ${50 - t}%,${50 - t}% 100%)"></i><span style="left:${50 - t}%"><b>${esc(nom)}</b></span>`);
    }).join("") + Object.keys(MACHINES_RESEAU).map((n) => bouton(n, `et-machine ${COTE[n]}`, ouvre(n), `<i class="prise"></i><span><b>${esc(MACHINES_RESEAU[n][0])}</b><small></small></span>`)).join("")
      + [...P.places.keys()].map((n) => bouton(n, "et-appareil", `${ouvre(n)} tabindex="-1"`, "<i></i><span><b></b><small></small></span>")).join("");
    el = new Map([...couche.children].map((e) => [e.dataset.cle, e]));
  }
  const dire = (e, texte) => { const p = e.querySelector("small"); if (p && p.textContent !== texte) p.textContent = texte; };
  /* textes de départ, avant ce que le survol y change */
  function nommer() {
    for (const n of Object.keys(MACHINES_RESEAU)) {
      const e = el.get(n), x = m.machines[n], v = m.lan.noeuds[n]; if (!e) continue; e.style.removeProperty("--c");
      e.classList.toggle("panne", !!x && x.etat === "panne"); e.classList.toggle("eteinte", !!x && x.etat === "prevu");
      dire(e, x && x.etat === "panne" ? "en panne" : x && x.etat === "prevu" ? "éteint, prévu" : v ? debit(v) : "");
    }
    for (const n of P.places.keys()) {
      const e = el.get(n), a = trouver(m.lan, n), v = total(n), u = vus.find((x) => x.usage !== "na" && (x.a === n || x.b === n)); if (!e || !a.cle) continue;
      const nom = e.querySelector("b"), icone = e.querySelector("i"); if (nom.textContent !== a.nom) nom.textContent = a.nom; if (icone.dataset.i !== a.icone) { icone.dataset.i = a.icone; icone.innerHTML = ic(a.icone); }
      e.classList.toggle("vif", !!v); e.classList.toggle("absent", !a.present); e.classList.toggle("neuf", a.inconnu); e.style.setProperty("--c", u ? USAGES[u.usage][1] : "#4a9eff"); dire(e, v ? debit(v) : a.present ? "rien vers tes machines" : "absent");
    }
  }

  /* ---------- ce qui reste allumé ---------- */
  function allumer() {
    if (!P || !m) return;
    const p = pieceChoisie(), f = noeudFiche(), survole = sur.echange || sur.noeud || sur.piece !== undefined || sur.usage, pieceSur = sur.piece !== undefined ? m.lan.pieces.find((x) => x.nom === sur.piece) : null;
    const quoi = survole ? { echange: sur.echange, noeud: sur.noeud, piece: pieceSur ? pieceSur.nom : null, usage: sur.usage, appareils: pieceSur ? pieceSur.appareils : [], via: pieceSur ? pieceSur.via : [] }
      : f ? { noeud: f } : p ? { piece: p.nom, appareils: p.appareils, via: p.via } : { usage: reglages.usage || null };
    const l = eclairage(vus, P.pieceDe, quoi), moi = quoi.noeud || null, precis = l && !(quoi.usage && !quoi.noeud && !quoi.echange && quoi.piece == null);
    P.eclairer(l, moi || (quoi.piece != null ? idPiece(quoi.piece) : null)); nommer(); couche.classList.toggle("choisi", !!l);
    for (const [n, e] of el) { e.classList.toggle("in", !l || l.lies.has(n)); e.classList.remove("nomme", "gg", "dd"); }
    /* au bout de chaque échange allumé : ce qui circule, et combien */
    if (precis) for (const e of vus.filter((x) => l.vifs.has(x.cle) && x.usage !== "na")) for (const n of [e.a, e.b]) {
      const b = el.get(n); if (!b) continue; b.classList.add("nomme"); if (n === moi || (quoi.piece != null && quoi.appareils && quoi.appareils.includes(n))) continue;
      const siens = vus.filter((x) => l.vifs.has(x.cle) && x.usage !== "na" && (x.a === n || x.b === n)); b.style.setProperty("--c", USAGES[e.usage][1]);
      dire(b, `${siens.length > 1 || l.vifs.size > 4 || !e.noms.length ? "" : `${e.noms[0]}, `}${debit(siens.reduce((s, x) => s + x.mbps, 0))}`);
    }
    if (moi && el.get(moi)) el.get(moi).classList.add("nomme");
    /* une petite pièce ouverte montre tous ses noms ; au-delà de six, la liste de gauche les porte */
    if (p && !f) for (const n of p.appareils) { const e = el.get(n); if (e && ((p.appareils.length < 7 && !petit()) || e.classList.contains("vif"))) e.classList.add("nomme"); }
    /* le nom d'un appareil s'écrit du côté libre : vers l'extérieur de la pièce, ou dessous si rien ne gêne */
    for (const [n, q] of P.places) {
      const e = el.get(n); if (!e || !e.classList.contains("nomme")) continue; const dx = q.x - P.pos[idPiece(P.pieceDe(n))].x, gene = [...P.places].some(([k, r]) => k !== n && r.z > q.z && r.z - q.z < 1.4 && Math.abs(r.x - q.x) < 1.2);
      if (Math.abs(dx) > 0.2 || gene) e.classList.add(dx > 0.2 ? "dd" : "gg");
    }
    for (const b of document.querySelectorAll("[data-echange]")) b.classList.toggle("on", !!l && l.vifs.has(b.dataset.echange));
  }
  /* la caméra suit ce qui est choisi : une fiche et ses échanges, une pièce, ou toute la maison */
  function cadrer(vite = false) {
    if (!P || !m) return; const f = noeudFiche(), p = pieceChoisie();
    if (f && P.pos[f]) {
      const avec = new Set([f]); for (const e of vus) if (e.usage !== "na" && (e.a === f || e.b === f)) e.chemin.forEach((n) => avec.add(n)); if (avec.size === 1) avec.add(P.viaDe(f) || "switch");
      P.viser(P.autour([...avec], 4.2, 9), vite);
    } else if (p) { const n = p.appareils.length, c = P.autour([idPiece(p.nom)], 1.6, n < 7 ? 7 : 10, n < 7 ? 5 : 7); if (c && innerWidth > 900) c.gauche = 290; P.viser(c, vite); } else P.viser(null, vite);
    for (const [n, e] of el) if (P.places.has(n)) e.tabIndex = p && p.appareils.includes(n) ? 0 : -1;
  }

  const lire = (e) => {
    if (!actif) return; const t = e && e.target.closest && e.target.closest(".etiquettes [data-noeud], .etiquettes [data-piece], .vue [data-echange], .vue [data-usage], .vue [data-noeud]"), d = t ? t.dataset : {};
    const neuf = d.echange ? { echange: d.echange } : d.noeud ? { noeud: d.noeud } : d.piece !== undefined ? { piece: d.piece } : d.usage ? { usage: d.usage } : {}; if (JSON.stringify(neuf) !== JSON.stringify(sur)) { sur = neuf; allumer(); }
  };
  addEventListener("pointermove", lire, { passive: true }); couche.addEventListener("focusin", lire); couche.addEventListener("focusout", () => lire(null));

  return {
    entrer(plateau, vite) { P = plateau; actif = true; couche.hidden = false; signature = ""; sur = {}; if (m) this.majour(m); cadrer(vite); allumer(); },
    sortir() { actif = false; couche.hidden = true; sur = {}; },
    majour(modele) { m = modele; if (!actif) return; vus = P.poser(m.lan); P.panne(m.etat.mot === "panne" ? m.etat.machine : null); ecrire(); allumer(); },
    /* { piece, usage, fiche } : ce que la page a choisi */
    regler(r, vite) { const change = JSON.stringify([r.piece, r.fiche]) !== JSON.stringify([reglages.piece, reglages.fiche]); reglages = r; if (!actif) return; if (change) { sur = {}; cadrer(vite); } allumer(); },   // la caméra part : ce qui arrive sous une souris immobile n'est pas un survol
    /* après chaque image : chaque étiquette rejoint son objet */
    image() {
      if (!actif || !P) return; const u = P.unite, poser = (n, [x, y], l, h) => { const e = el.get(n); if (!e) return; e.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; if (l) { e.style.setProperty("--l", `${l.toFixed(1)}px`); e.style.setProperty("--h", `${h.toFixed(1)}px`); } };
      couche.style.setProperty("--rond", `${borne(u * 0.5, 21, 56).toFixed(1)}px`);
      for (const d of P.plan) { const c = (d.l + d.p) * Math.SQRT1_2; poser(idPiece(d.nom), P.ecran(P.pos[idPiece(d.nom)], 0.1), c * u, c * 0.643 * u); }
      for (const n of Object.keys(MACHINES_RESEAU)) { const h = P.haut[n]; poser(n, P.ecran(P.pos[n], h * 0.5), (PRISE[n] || 1.9) * u, (h * 0.766 + 1.35) * u); }
      for (const [n, q] of P.places) poser(n, P.ecran(q, 0.34));
    },
  };
}
