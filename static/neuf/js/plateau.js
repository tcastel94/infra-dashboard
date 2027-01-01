/* InfraDash, nouvelle interface : « Qui parle à qui », le plateau en relief de la page Réseau.
   Les machines sont celles de la baie (mêmes formes, copiées), les pièces de la maison sont des dalles de verre, chaque échange est un
   ruban de lumière qui suit le vrai chemin des câbles. Une deuxième scène, dessinée par la même carte graphique que la baie (scene.js),
   jamais en même temps qu'elle. Ce fichier ne connaît pas la page : flux.js lui dit quoi montrer. Le plan vient d'implantation.js. */
import { T, V, PI, teinte, jeter, ROUGE } from "./outils3d.js";
import { MACHINES, HAUTEUR, LARGEUR, implanter, chemin, choisir, voies, troncon, idPiece } from "./implantation.js";
import { PARENT, USAGES } from "./reseau.js";
import { borne } from "./outils.js";

const INCLINAISON = (40 * PI) / 180, CHAMP = 13, BIAIS = -PI / 4, EPAISSEUR = 0.12;   // caméra haute et lointaine : presque une vue de plan, sans déformation
const COPIES = { routeur: [0.6, -0.4], nas: [0.58, -0.62], switch: [0.47, -0.5], homelab: [1.02, -0.62], clawhost: [0.56, -0.62], ha: [0.98, -0.62], tempo: [0.92, -0.62] };   // échelle et angle de chaque copie
const VOIE = 0.17, ROND = 0.55;
/* 10 kb/s et 900 Mb/s doivent se voir ensemble : échelle logarithmique, de 0 à 5 environ */
const force = (mbps) => Math.log10(1 + Math.max(0, mbps) * 156);
const approche = (vitesse, dt) => 1 - Math.exp(-vitesse * dt);

/* programmes de la carte graphique (voir effets.js) */
const SUR_SOL = "varying vec3 w;void main(){w=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*viewMatrix*vec4(w,1.);}";
const TROIS_POINTS = "varying vec2 u;void main(){u=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}";
const LE_LONG = "varying vec2 u;void main(){u=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}";   // u.x : distance parcourue ; u.y : -1 à 1 en travers
const TRAME = `uniform float t;uniform vec3 a;varying vec3 w;void main(){vec2 q=vec2(w.x-w.z,w.x+w.z)*.7071/.62,f=fract(q)-.5;float d=length(f),e=fwidth(q.x)*1.2,r=length(w.xz*vec2(1.,.62)),p=smoothstep(.055+e,.055,d),o=.5+.5*sin(r*.55-t*.35);
vec3 c=vec3(.0022,.0036,.0068)+vec3(.004,.010,.024)*exp(-r*r*.012);c+=mix(vec3(.10,.15,.24),a*.5,.35)*p*(.10+.17*o)*smoothstep(19.,4.,r);gl_FragColor=vec4(c,1.);}`;
const OMBRE = "varying vec2 u;void main(){float r=length(max(abs(u)-.55,0.))/.45;gl_FragColor=vec4(0.,0.,0.,.75*smoothstep(1.,0.,r));}";
const GLOBE = `uniform float t;uniform vec3 a;varying vec3 o,n,e;void main(){float lo=atan(o.z,o.x)+t*.12,la=asin(clamp(o.y,-1.,1.));vec2 g=vec2(lo,la)*12./3.14159,f=abs(fract(g)-.5),w=fwidth(g);w.x=min(w.x,.5);
float l=max(smoothstep(w.x*1.6,0.,.5-f.x),smoothstep(w.y*1.6,0.,.5-f.y)),fr=pow(1.-max(dot(normalize(n),normalize(e)),0.),2.6),c=smoothstep(.2,.75,sin(lo*2.+sin(la*3.+1.)*1.4)*cos(la*2.3+sin(lo*3.)*.8));
vec2 q=fract(vec2(lo,la)*26./3.14159)-.5;float p=smoothstep(.34,.2,length(q))*c;gl_FragColor=vec4(vec3(.006,.018,.05)+a*l*.20+mix(a,vec3(1.),.35)*p*.75+mix(a,vec3(1.),.25)*fr*1.7,1.);}`;
const ONDE = "uniform float t;uniform vec3 a;varying vec2 u;void main(){float d=length(u),k=0.;for(int i=0;i<3;i++){float f=fract(t*.16+float(i)/3.);k+=smoothstep(.022,0.,abs(d-.3-f*.7))*(1.-f)*(1.-f);}gl_FragColor=vec4(a*k*.5,1.);}";
const LIEN = "uniform float o,w;varying vec2 u;void main(){float k=smoothstep(.34,.12,abs(u.y))*mix(1.,smoothstep(.62,.5,fract(u.x*2.2)),w);gl_FragColor=vec4(vec3(.16,.26,.42)*k*mix(.62,.42,w)*o,1.);}";
/* ruban : un filet continu, et des comètes dans chaque sens. ph : avancée ; ec : écart entre deux comètes ; w : largeur ; ka, kb : force de l'aller et du retour ;
   L : longueur ; q : décalage propre au ruban ; r : part déjà dessinée (arrivée) ; o : 0 éteint, 1 allumé */
const RUBAN = `uniform float ph,ec,w,ka,kb,L,q,r,o;uniform vec3 c;varying vec2 u;float tr(float x){float s=fract(x);return pow(s,5.)*smoothstep(1.,.985,s);}
void main(){float v=abs(u.y),co=smoothstep(w,w*.45,v),gl=exp(-v*v*7.)-.0009,h=max(ka*tr(u.x/ec-ph+q),kb*tr(-u.x/ec-ph*.8+q*1.7)),tete=smoothstep(w*2.4,0.,v)*h;
vec3 x=c*(co*.27+gl*.075)+c*tete*2.3+mix(c,vec3(1.),.6)*pow(h,4.)*smoothstep(w*1.3,0.,v)*1.6;float f=smoothstep(0.,.35,u.x)*smoothstep(L,L-.12,u.x);gl_FragColor=vec4(x*f*o*smoothstep(u.x-1.5,u.x,r*(L+1.5)),1.);}`;
const LUMIERE = { transparent: true, depthWrite: false, blending: T.AdditiveBlending, side: T.DoubleSide };

/* ---------- formes ---------- */
/* ligne brisée aux angles arrondis */
function arrondir(points) {
  const p = points.filter((x, i) => !i || x.distanceTo(points[i - 1]) > 0.001), l = [p[0]];
  for (let i = 1; i < p.length - 1; i++) {
    const c = p[i], a = p[i - 1], b = p[i + 1], da = c.distanceTo(a), db = c.distanceTo(b), d = c.clone().lerp(a, Math.min(ROND, da * 0.4) / da), f = c.clone().lerp(b, Math.min(ROND, db * 0.4) / db);
    for (let k = 0; k <= 8; k++) { const t = k / 8; l.push(d.clone().multiplyScalar((1 - t) ** 2).addScaledVector(c, 2 * t * (1 - t)).addScaledVector(f, t * t)); }
  }
  if (p.length > 1) l.push(p[p.length - 1]); return l;
}
/* bande posée au sol le long d'une ligne ; demi : demi-largeur ; y : hauteur */
function bande(points, demi, y) {
  const n = points.length, v = new Float32Array(n * 6), u = new Float32Array(n * 4), faces = []; let long = 0;
  for (let i = 0; i < n; i++) {
    const a = points[Math.max(0, i - 1)], b = points[Math.min(n - 1, i + 1)], dx = b.x - a.x, dz = b.z - a.z, l = Math.hypot(dx, dz) || 1; if (i) long += Math.hypot(points[i].x - a.x, points[i].z - a.z);
    [1, -1].forEach((s, j) => { v.set([points[i].x - (dz / l) * demi * s, y, points[i].z + (dx / l) * demi * s], (i * 2 + j) * 3); u.set([long, s], (i * 2 + j) * 2); });
    if (i) { const q = i * 2; faces.push(q - 2, q - 1, q, q, q - 1, q + 1); }
  }
  const g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(v, 3)); g.setAttribute("uv", new T.BufferAttribute(u, 2)); g.setIndex(faces); g.long = long; return g;
}
/* filet lumineux autour d'une dalle */
function contour(l, p, r = 0.16) {
  const s = new T.Shape(), x = l / 2, z = p / 2; s.moveTo(r - x, -z); s.lineTo(x - r, -z); s.absarc(x - r, r - z, r, -PI / 2, 0); s.lineTo(x, z - r); s.absarc(x - r, z - r, r, 0, PI / 2); s.lineTo(r - x, z); s.absarc(r - x, z - r, r, PI / 2, PI); s.lineTo(-x, r - z); s.absarc(r - x, r - z, r, PI, PI * 1.5);
  return new T.TubeGeometry(new T.CatmullRomCurve3(s.getPoints(8).map((q) => V(q.x, 0, q.y)), true, "catmullrom", 0.01), 120, 0.016, 6, true);
}

/* o : la boîte à outils et les appareils de la baie (outils3d.js) ; U.t : l'horloge ; ambiance : la couleur de l'état ; tour : le NAS (ventilateurs, volet) */
export function creerPlateau({ o, scene: baie, U, ambiance, tour }) {
  const { bloc, objet, accent, lumineux, M } = o, scene = new T.Scene(), camera = new T.PerspectiveCamera(CHAMP, 1, 1, 200);
  scene.background = teinte("#04060b"); scene.environment = baie.environment; scene.environmentIntensity = 0.8;
  const cle = new T.SpotLight("#fff1e0", 2600, 90, 0.5, 0.8, 1.7), bord = new T.DirectionalLight("#6fb0ff", 1.6); cle.position.set(-16, 26, 12); cle.castShadow = true; bord.position.set(14, 9, -14);
  Object.assign(cle.shadow, { radius: 6, bias: -0.0006, normalBias: 0.03, autoUpdate: false }); cle.shadow.mapSize.set(2048, 2048); cle.shadow.camera.near = 12; cle.shadow.camera.far = 70; scene.add(cle, cle.target, bord, new T.HemisphereLight("#a8c8ff", "#0a0f1a", 0.5));
  const horloge = { t: U.t, a: { value: ambiance } }, auSol = (m, taille, x, z, y) => { const q = new T.Mesh(new T.PlaneGeometry(taille, taille), m); q.rotation.x = -PI / 2; q.position.set(x, y, z); scene.add(q); return q; };
  auSol(new T.ShaderMaterial({ uniforms: horloge, vertexShader: SUR_SOL, fragmentShader: TRAME }), 160, 0, 0, 0);
  for (const [n, r] of [["routeur", 3.4], ["repeteur", 3]]) auSol(new T.ShaderMaterial({ ...LUMIERE, uniforms: horloge, vertexShader: TROIS_POINTS, fragmentShader: ONDE }), r * 2, MACHINES[n].x, MACHINES[n].z, 0.012);

  /* ---------- dalles ---------- */
  const ombre = new T.ShaderMaterial({ transparent: true, depthWrite: false, vertexShader: TROIS_POINTS, fragmentShader: OMBRE }), cloison = new T.MeshBasicMaterial({ color: "#5fa8ff", transparent: true, opacity: 0.06, side: T.DoubleSide, depthWrite: false, blending: T.AdditiveBlending });
  const verre = new T.MeshPhysicalMaterial({ color: "#16233a", roughness: 0.32, metalness: 0.35, envMapIntensity: 1.1, clearcoat: 0.6, clearcoatRoughness: 0.3 }), arete = lumineux("#7dbbff", 0.5); for (const m of [ombre, cloison, verre, arete]) m.commune = true;
  const dalles = {}, pos = {}, haut = {}; let panne = null, ombres = 4;
  const dalle = (id, d, h, parent) => {
    const g = new T.Group(); g.position.set(d.x, 0, d.z); g.rotation.y = BIAIS; parent.add(g); const f = objet(new T.PlaneGeometry(d.l * 1.7, d.p * 1.7), ombre, 0, 0.006, 0, g, false); f.rotation.x = -PI / 2;
    objet(bloc(d.l, h, d.p, 0.05), verre, 0, h / 2, 0, g); g.filet = lumineux("#4a9eff", 0.85); objet(contour(d.l - 0.03, d.p - 0.03), g.filet, 0, h, 0, g, false); g.vif = 0; g.but = 1; dalles[id] = g; pos[id] = V(d.x, 0, d.z); return g;
  };

  /* ---------- machines : des copies de la baie. Matières et écrans sont partagés, donc toujours à jour ; seules la place et les lampes sont propres à la copie ---------- */
  const suivis = [];   // [original, copie] : ce que la baie fait bouger et que la copie doit imiter
  for (const [nom, [echelle, angle]] of Object.entries(COPIES)) {
    const original = o.appareils[nom], copie = original.clone(), avant = [], apres = [], g = new T.Group(), c = V(0, 0, 0); original.traverse((x) => avant.push(x)); copie.traverse((x) => apres.push(x));
    avant.forEach((x, i) => {
      if (x.isInstancedMesh) apres[i].instanceColor = x.instanceColor;
      if (x.isPointLight || tour.ventilateurs.includes(x)) suivis.push([x, apres[i]]);
      if (x === tour.volet) apres[i].rotation.y = 0;
    });
    for (const x of apres) if (x.isMesh && !x.visible) x.removeFromParent();   // zones de souris de la baie
    copie.position.set(0, 0, 0); copie.updateMatrixWorld(true); const b = new T.Box3().setFromObject(copie); b.getCenter(c); copie.position.set(-c.x, -b.min.y, -c.z);
    g.add(copie); g.scale.setScalar(echelle); g.rotation.y = angle; g.position.set(MACHINES[nom].x, EPAISSEUR + 0.01, MACHINES[nom].z); scene.add(g); dalle(nom, MACHINES[nom], EPAISSEUR, scene); haut[nom] = (b.max.y - b.min.y) * echelle + EPAISSEUR;
  }
  { // répéteur : une borne blanche et ses deux antennes
    const g = new T.Group(); g.position.set(MACHINES.repeteur.x, 0, MACHINES.repeteur.z); g.rotation.y = -0.5; scene.add(g); objet(bloc(0.62, 0.86, 0.3, 0.09, 5), M.blanc, 0, 0.58, 0, g);
    for (const x of [-0.36, 0.36]) objet(bloc(0.07, 0.92, 0.07, 0.03), M.blanc, x, 0.95, -0.02, g).rotation.z = -x * 0.35;
    objet(new T.TorusGeometry(0.09, 0.014, 8, 32), accent(2.6), 0, 0.72, 0.155, g, false); objet(bloc(0.3, 0.02, 0.01, 0.005), accent(1.6), 0, 0.36, 0.153, g, false); dalle("repeteur", MACHINES.repeteur, EPAISSEUR, scene); haut.repeteur = 1.45;
  }
  { // Internet : un globe de lumière
    const g = objet(new T.SphereGeometry(0.92, 64, 40), new T.ShaderMaterial({ uniforms: horloge, fragmentShader: GLOBE, vertexShader: "varying vec3 o,n,e;void main(){o=position/.92;n=normalize(normalMatrix*normal);vec4 q=modelViewMatrix*vec4(position,1.);e=-normalize(q.xyz);gl_Position=projectionMatrix*q;}" }), MACHINES.internet.x, 1.35, MACHINES.internet.z, scene, false);
    g.renderOrder = 0; dalle("internet", MACHINES.internet, 0.1, scene); haut.internet = 2.3;
  }

  /* ---------- traits au sol : câble (plein), Wi-Fi (pointillé) ---------- */
  const lier = (a, b, ondes, parent) => { const m = new T.ShaderMaterial({ ...LUMIERE, uniforms: { o: { value: 1 }, w: { value: ondes ? 1 : 0 } }, vertexShader: LE_LONG, fragmentShader: LIEN }); parent.add(new T.Mesh(bande([pos[a], pos[b]], 0.055, 0.02), m)); return { a, b, m, vif: 1, but: 1 }; };
  const cables = Object.entries(PARENT).map(([enfant, parent]) => lier(parent, enfant, false, scene));

  /* ---------- pièces et appareils : refaits seulement quand la maison change (appareil ajouté, rangé ailleurs) ---------- */
  let maison = null, plan = [], traits = [], signature = "", chez = new Map(), disques = null; const ou = new Map();   // chez : appareil -> { piece, via } ; ou : appareil -> sa place
  const batir = (pieces, viaDe) => {
    if (maison) { jeter(maison); for (const d of plan) { delete dalles[idPiece(d.nom)]; delete pos[idPiece(d.nom)]; } for (const c of ou.keys()) delete pos[c]; ou.clear(); }
    maison = new T.Group(); scene.add(maison); plan = implanter(pieces); traits = []; chez = new Map(); ombres = 4;
    for (const d of plan) {
      const id = idPiece(d.nom), g = dalle(id, d, 0.1, maison), { ondes } = pieces.find((p) => p.nom === d.nom);
      for (const [long, x, z, angle] of [[d.l - 0.06, 0, 0.03 - d.p / 2, 0], [d.p - 0.06, 0.03 - d.l / 2, 0, PI / 2]]) { objet(new T.PlaneGeometry(long, 0.5), cloison, x, 0.35, z, g, false).rotation.y = angle; objet(bloc(long, 0.018, 0.018, 0.006), arete, x, 0.6, z, g, false).rotation.y = angle; }
      for (const a of d.appareils) { chez.set(a, { piece: d.nom, via: viaDe(a) }); pos[a] = pos[id]; }
      for (const p of d.places) { pos[p.cle] = V(p.x, 0, p.z); ou.set(p.cle, pos[p.cle]); }
      for (const v of d.via) traits.push(lier(v, id, ondes.includes(v), maison));
    }
    const n = ou.size, place = new T.Object3D(); place.rotation.x = -PI / 2;
    disques = new T.InstancedMesh(new T.RingGeometry(0.2, 0.235, 32), new T.MeshBasicMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending }), Math.max(1, n)); disques.count = n; maison.add(disques);
    [...ou.values()].forEach((p, i) => { place.position.set(p.x, 0.125, p.z); place.updateMatrix(); disques.setMatrixAt(i, place.matrix); disques.setColorAt(i, teinte("#000000")); });
  };

  /* ---------- rubans : un par échange. Un ruban connu change de débit en douceur ; son tracé n'est refait que si sa voie change ---------- */
  const rubans = new Map(), troupe = new T.Group(); scene.add(troupe);
  const tracer = (c, decalages) => arrondir(c.slice(1).flatMap((n, i) => {
    const bouts = [c[i], n], [p, s] = troncon(c[i], n), A = pos[p], B = pos[s], l = Math.hypot(B.x - A.x, B.z - A.z) || 1, d = decalages[i] * VOIE, nx = (-(B.z - A.z) / l) * d, nz = ((B.x - A.x) / l) * d;
    return bouts.map((k) => { const cote = chez.has(k) ? 0 : 1; return V(pos[k].x + nx * cote, 0, pos[k].z + nz * cote); });   // côte à côte sur le câble, réunis sur l'appareil
  }));
  /* lan : reseau.js. Rend les échanges dessinés, avec leur chemin */
  const poser = (lan) => {
    const via = new Map(lan.appareils.map((a) => [a.cle, a.via || "routeur"])), s = JSON.stringify(lan.pieces.map((p) => [p.nom, p.appareils, p.via, p.ondes])); if (s !== signature) { signature = s; batir(lan.pieces, (a) => via.get(a) || "routeur"); }
    const par = (n) => PARENT[n] || (chez.has(n) ? chez.get(n).via : null), vus = choisir(lan.echanges, new Set(rubans.keys())).map((e) => ({ ...e, chemin: pos[e.a] && pos[e.b] ? chemin(e.a, e.b, par) : [] })).filter((e) => e.chemin.length > 1), rangs = voies(vus), couleurs = new Map();
    for (const e of vus) {
      const cle = JSON.stringify([signature, e.chemin, rangs.get(e.cle)]), i = force(e.mbps), fort = Math.max(e.aller, e.retour, 1e-9); let r = rubans.get(e.cle);
      if (!r) { const q = [...e.cle].reduce((a, c) => (a * 31 + c.charCodeAt(0)) % 997, 7) / 997; r = { vif: 1, allume: 1, arrivee: 0, m: new T.ShaderMaterial({ ...LUMIERE, vertexShader: LE_LONG, fragmentShader: RUBAN, uniforms: { ph: { value: 0 }, ec: { value: 0 }, w: { value: 0 }, ka: { value: 0 }, kb: { value: 0 }, L: { value: 1 }, q: { value: q }, r: { value: 0 }, o: { value: 1 }, c: { value: teinte(USAGES[e.usage][1]) } } }) }; rubans.set(e.cle, r); }
      if (r.trace !== cle) { r.trace = cle; const g = bande(tracer(e.chemin, rangs.get(e.cle)), 0.34, 0.16); if (r.objet) { r.objet.geometry.dispose(); r.objet.geometry = g; } else { r.objet = new T.Mesh(g, r.m); r.objet.renderOrder = e.usage === "na" ? 1 : 2; r.objet.frustumCulled = false; troupe.add(r.objet); } r.m.uniforms.L.value = g.long; }
      r.but = { ec: Math.max(1.5, 4.3 - i * 0.62), w: 0.055 + i * 0.026, ka: Math.min(1, (e.aller / fort) * 1.4), kb: Math.min(1, (e.retour / fort) * 1.4) }; r.vitesse = 1.1 + i * 0.75; r.fond = e.usage === "na" ? 0.5 : 1; r.parti = false;
      if (!r.m.uniforms.ec.value) for (const k in r.but) r.m.uniforms[k].value = r.but[k];
      if (e.usage !== "na") for (const n of [e.a, e.b]) if (chez.has(n) && !couleurs.has(n)) couleurs.set(n, e.usage);
    }
    const ici = new Set(vus.map((e) => e.cle)); for (const [k, r] of rubans) if (!ici.has(k)) r.parti = true;
    const presents = new Set(lan.appareils.filter((a) => a.present).map((a) => a.cle)); [...ou.keys()].forEach((a, i) => { const u = couleurs.get(a); disques.setColorAt(i, teinte(u ? USAGES[u][1] : "#4a9eff").multiplyScalar(u ? 2.2 : presents.has(a) ? 0.42 : 0.12)); }); if (disques.instanceColor) disques.instanceColor.needsUpdate = true;
    return vus;
  };

  /* ---------- caméra : tout le plateau, ou un morceau ---------- */
  const TOUT = { x: -0.15, y: HAUTEUR / 2, l: LARGEUR, h: HAUTEUR }, zone = { x: 0, y: 0, w: 1, h: 1 }, but = {}, pos_ = {}, glisse = { x: 0, y: 0 }; let largeur = 1, hauteur = 1, vise = null, sourisX = 0, sourisY = 0;   // glisse : déplacement à la main
  const viser = (cadre, vite = false) => {
    vise = cadre; glisse.x = glisse.y = 0; const c = cadre || TOUT, gauche = (cadre && cadre.gauche) || 0, mini = largeur < 760 && !cadre ? zone.h / (HAUTEUR * 1.02) : 0, juste = Math.min((zone.w - gauche) / c.l, zone.h / c.h), u = Math.max(juste, mini);   // u : points d'écran par unité
    Object.assign(but, { x: c.x - (u > juste ? 1.2 : 0), y: c.y, u, cx: zone.x + gauche + (zone.w - gauche) / 2, cy: zone.y + zone.h / 2 }); if (vite || pos_.u === undefined) Object.assign(pos_, but);
  };
  const aLEcran = (p) => p.z * Math.sin(INCLINAISON) + HAUTEUR / 2;
  const placer = (dt) => {
    const k = approche(3.2, dt), s = approche(2.5, dt); for (const c in but) pos_[c] += (but[c] - pos_[c]) * k; sourisX += (U.p.value.x - sourisX) * s; sourisY += (U.p.value.y - sourisY) * s;
    const d = hauteur / pos_.u / 2 / Math.tan((CHAMP * PI) / 360), e = INCLINAISON - sourisY * 0.022, a = sourisX * 0.035, x = pos_.x + glisse.x, z = (pos_.y + glisse.y - HAUTEUR / 2) / Math.sin(INCLINAISON);
    camera.position.set(x + Math.sin(a) * Math.cos(e) * d, Math.sin(e) * d, z + Math.cos(a) * Math.cos(e) * d); camera.near = Math.max(1, d - 40); camera.far = d + 60; camera.lookAt(x, 0, z);
    camera.setViewOffset(largeur, hauteur, largeur / 2 - pos_.cx, hauteur / 2 - pos_.cy, largeur, hauteur); camera.updateMatrixWorld();
  };
  const v3 = V(0, 0, 0), rouge = ROUGE;
  return {
    scene, camera, poser, viser, pos, haut, get plan() { return plan; }, get places() { return ou; }, get unite() { return pos_.u || 1; }, pieceDe: (n) => (chez.has(n) ? chez.get(n).piece : null), viaDe: (n) => (chez.has(n) ? chez.get(n).via : null),
    taille(l, h, z) { largeur = l; hauteur = h; Object.assign(zone, z); camera.aspect = l / h; camera.updateProjectionMatrix(); const { x, y } = glisse; viser(vise, pos_.u === undefined); glisse.x = x; glisse.y = y; },
    /* cadre qui contient ces machines, appareils ou pièces */
    autour(ids, marge = 2.6, l = 7.5, h = 5) {
      let a = 1e9, b = -1e9, c = 1e9, d = -1e9;
      for (const n of ids) { if (!pos[n]) continue; const p = pos[n], y = aLEcran(p), s = plan.find((q) => idPiece(q.nom) === n), r = s ? (s.l + s.p) * 0.36 : 1; a = Math.min(a, p.x - r); b = Math.max(b, p.x + r); c = Math.min(c, y - r - (haut[n] || 0.5) * 0.4); d = Math.max(d, y + r * 0.7); }
      return a > b ? null : { x: (a + b) / 2, y: (c + d) / 2, l: Math.max(b - a + marge, l), h: Math.max(d - c + marge, h) };
    },
    glisser(dx, dy) { glisse.x = borne(glisse.x - dx / pos_.u, -13, 13); glisse.y = borne(glisse.y - dy / pos_.u, -8, 8); },
    /* un point du plateau, à la hauteur y, en points d'écran */
    ecran(p, y) { v3.set(p.x, y, p.z).project(camera); return [((v3.x + 1) / 2) * largeur, ((1 - v3.y) / 2) * hauteur]; },
    /* l : rendu d'eclairage() (implantation.js), ou null : tout allumé ; sur : la dalle sous la souris */
    eclairer(l, sur) {
      for (const [k, r] of rubans) r.allume = !l || l.vifs.has(k) ? 1 : 0.07;
      for (const x of [...cables, ...traits]) x.but = l ? (l.lies.has(x.a) && l.lies.has(x.b) ? 2 : 0.35) : 1;
      for (const k in dalles) dalles[k].but = sur === k ? 1.9 : l ? (l.lies.has(k) ? 1.35 : 0.3) : 1;
    },
    panne(nom) { panne = nom; },
    /* fin des mouvements en cours : réglage « réduire les animations » */
    sauter() { Object.assign(pos_, but); for (const r of rubans.values()) { r.arrivee = 1; r.vif = r.parti ? 0 : r.allume; } for (const k in dalles) dalles[k].vif = dalles[k].but; for (const x of [...cables, ...traits]) x.vif = x.but; },
    /* dt : temps écoulé ; anime : le même, ou 0 quand l'animation est figée (la caméra, elle, répond toujours) */
    image(dt, anime) {
      placer(dt); const k = approche(9, dt), lent = approche(2, dt);
      for (const [cle_, r] of rubans) {
        const u = r.m.uniforms; r.vif += ((r.parti ? 0 : r.allume) - r.vif) * k; r.arrivee = Math.min(1, r.arrivee + dt * 0.8); u.o.value = r.vif * r.fond; u.r.value = r.arrivee;
        for (const n in r.but) u[n].value += (r.but[n] - u[n].value) * lent;
        u.ph.value = (u.ph.value + (anime * r.vitesse) / u.ec.value) % 5;   // 5 tours : l'aller (1) et le retour (0,8) retombent juste, sans saut
        if (r.parti && r.vif < 0.01) { troupe.remove(r.objet); r.objet.geometry.dispose(); r.m.dispose(); rubans.delete(cle_); }
      }
      for (const x of [...cables, ...traits]) { x.vif += (x.but - x.vif) * k; x.m.uniforms.o.value = x.vif; }
      for (const n in dalles) { const g = dalles[n]; g.vif += (g.but - g.vif) * k; g.filet.color.copy(n === panne ? rouge : ambiance).multiplyScalar((n === panne ? 1.3 + 0.7 * Math.sin(U.t.value * 5) : 0.55) * g.vif + 0.06); }
      for (const [de, a] of suivis) if (de.isPointLight) a.intensity = de.intensity * 0.5; else a.rotation.z = de.rotation.z;
      if (ombres > 0) { ombres--; cle.shadow.needsUpdate = true; }
    },
    detruire() { scene.traverse((x) => { if (x.geometry) x.geometry.dispose(); }); },
  };
}
