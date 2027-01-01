/* InfraDash, nouvelle interface : ce qui est posé sur le globe (globe.js). Une étiquette par pays contacté, et le cadrage sur ce que la page a choisi.
   Même contrat que flux.js : entrer, sortir, majour, regler, image. Les étiquettes sont des boutons ordinaires : clavier et lecteur d'écran marchent. */
import { esc } from "./outils.js";
import { RISQUE, destinations } from "./vue-securite.js";

const GRAVITE = ["faible", "moyen", "eleve"], petit = () => innerWidth <= 760;
const ecart = (x) => ((((x + 180) % 360) + 360) % 360) - 180;

export function monter({ couche }) {
  let P = null, m = null, r = { dest: [], pays: "", fiche: null }, lieux = [], el = new Map(), signature = "", actif = false, sur = null, tri = 0;
  const sortie = () => (r.fiche && r.fiche[0] === "sortie" ? m.securite.sorties.dest.find((d) => d.id === r.fiche[1]) || null : null);

  /* un lieu par pays, à l'endroit du service le plus bavard */
  function ecrire() {
    const s = m.securite.sorties, par = new Map(); for (const d of s.dest) if (d.lat !== null && d.code) { const l = par.get(d.code) || { code: d.code, pays: d.pays, dest: [] }; l.dest.push(d); par.set(d.code, l); }
    lieux = [...par.values()].map((l) => { const g = Math.max(...l.dest.map((d) => GRAVITE.indexOf(d.risque))), c = l.dest.reduce((a, d) => (d.conns > a.conns ? d : a)); return { ...l, risque: GRAVITE[g], lat: c.lat, lon: c.lon, poids: g * 1000 + l.dest.length * 10 + l.dest.reduce((n, d) => n + d.conns, 0) / 100 }; }).sort((a, b) => b.poids - a.poids);
    const cle = JSON.stringify([lieux.map((l) => [l.code, l.risque, l.dest.length, l.lat, l.lon]), s.maison]); if (cle === signature) return; signature = cle;
    couche.innerHTML = lieux.map((l) => `<button class="et-pays in" data-cle="${esc(l.code)}" data-pays="${esc(l.code)}" data-regle="net.pays" data-val="${esc(l.code)}" style="--c:${RISQUE[l.risque][2]}"><i></i><span><b>${esc(l.pays)}</b><small>${l.dest.length > 1 ? `${l.dest.length} services` : esc(l.dest[0].nom)}</small></span></button>`).join("")
      + (s.maison.lat === null ? "" : '<button class="et-pays in ici" data-cle="ici" tabindex="-1" aria-hidden="true" style="--c:#dff0ff"><i></i><span><b>Chez toi</b></span></button>');
    el = new Map([...couche.children].map((e) => [e.dataset.cle, e]));
  }

  function allumer() {
    if (!P || !m) return; const f = sortie(), retenus = f ? [f.id] : sur ? (lieux.find((l) => l.code === sur) || { dest: [] }).dest.map((d) => d.id) : r.dest, tous = retenus.length === m.securite.sorties.dest.length;
    P.eclairer(tous ? null : new Set(retenus)); couche.classList.toggle("choisi", !tous);
    for (const l of lieux) { const e = el.get(l.code); e.classList.toggle("in", l.dest.some((d) => retenus.includes(d.id))); e.classList.toggle("on", f ? f.code === l.code : r.pays === l.code); e.setAttribute("aria-pressed", r.pays === l.code); }
    for (const b of document.querySelectorAll('.vue [data-ouvre="sortie"]')) b.classList.toggle("on", !!sur && retenus.includes(b.dataset.id));
  }
  /* la caméra : entre la maison et ce qui est choisi ; sinon l'ensemble, un peu à l'ouest de la maison, là où sont la plupart des services */
  function cadrer(vite = false) {
    if (!P || !m) return; const h = m.securite.sorties.maison, f = sortie(), l = f && f.lat !== null ? f : r.pays ? lieux.find((x) => x.code === r.pays) : null; if (h.lat === null) { P.viser({ lat: 25, lon: 0, zoom: 1, fixe: false }, vite); return; }
    if (!l) { P.viser({ lat: 34, lon: h.lon - 32, zoom: 1, fixe: false }, vite); return; }
    const d = ecart(l.lon - h.lon), loin = Math.hypot(d * Math.cos(((l.lat + h.lat) * Math.PI) / 360), l.lat - h.lat);
    P.viser({ lat: (l.lat + h.lat) / 2 + (loin > 60 ? 12 : 0), lon: h.lon + d * 0.55, zoom: loin < 12 ? 2.5 : loin < 28 ? 2 : loin < 70 ? 1.3 : 1.06, fixe: true }, vite);
  }
  const lire = (e) => { if (!actif) return; const t = e && e.target.closest && e.target.closest(".etiquettes [data-pays], .vue [data-ouvre=sortie]"); let n = null; if (t) { n = t.dataset.pays || null; if (!n && m) { const d = m.securite.sorties.dest.find((x) => x.id === t.dataset.id); n = d && d.code; } } if (n !== sur) { sur = n; allumer(); } };
  addEventListener("pointermove", lire, { passive: true }); couche.addEventListener("focusin", lire); couche.addEventListener("focusout", () => lire(null));

  /* deux pays voisins ne s'écrivent pas l'un sur l'autre : le plus important garde son nom, l'autre le montre au survol */
  function demeler(places) {
    const pris = []; for (const [n, x, y, face] of places) {
      const e = el.get(n), s = e.querySelector("span"), l = s.offsetWidth + 8, h = 20, choisi = e.classList.contains("on") || n === "ici", b = [x - 6, y - h / 2, x + 11 + l, y + h / 2];
      const gene = face < 0.35 || (!choisi && pris.some((q) => b[0] < q[2] && b[2] > q[0] && b[1] < q[3] && b[3] > q[1])); e.classList.toggle("muet", gene); if (!gene) pris.push(b);
    }
  }
  return {
    entrer(globe, vite) { P = globe; actif = true; couche.hidden = false; sur = null; signature = ""; if (m) this.majour(m); cadrer(vite); allumer(); },
    sortir() { actif = false; couche.hidden = true; sur = null; signature = ""; },
    majour(modele) { m = modele; if (!actif) return; const s = m.securite.sorties; P.poser(s.maison, s.dest.map((d) => ({ id: d.id, lat: d.lat, lon: d.lon, conns: d.conns, couleur: RISQUE[d.risque][2] }))); ecrire(); r = { ...r, dest: r.ui ? destinations(m, r.ui).map((d) => d.id) : r.dest }; allumer(); },
    regler(n, vite) { const change = JSON.stringify([n.pays, n.fiche]) !== JSON.stringify([r.pays, r.fiche]); r = n; if (!actif) return; if (change) { sur = null; cadrer(vite); } allumer(); },
    image() {
      if (!actif || !P) return; const h = m.securite.sorties.maison, places = [], poser = (n, lat, lon) => { const e = el.get(n); if (!e) return; const [x, y, face] = P.ecran(lat, lon); e.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px)`; e.classList.toggle("cache", face < 0.25); places.push([n, x, y, face]); };
      if (h.lat !== null) poser("ici", h.lat, h.lon); for (const l of [...lieux].sort((a, b) => (b.code === r.pays) - (a.code === r.pays))) poser(l.code, l.lat, l.lon);
      if (tri++ % 12 === 0) demeler(petit() ? places.map((p) => [...p]) : places);
    },
  };
}
