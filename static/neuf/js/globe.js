/* InfraDash, nouvelle interface : le globe de la page Sécurité. Un arc de lumière par service contacté, depuis la maison, et un trait
   dressé à l'arrivée, d'autant plus haut qu'il y a de connexions. Troisième scène de la même carte graphique (voir scene.js), fabriquée à sa
   première ouverture. Ce fichier ne connaît pas la page : monde.js lui dit quoi montrer. Les continents viennent de
   vendor/world-dots.json (Natural Earth, domaine public) ; s'il manque, le globe reste nu et le reste marche. */
import { T, V, PI, teinte } from "./outils3d.js";
import { borne } from "./outils.js";

const CHAMP = 24, RAD = PI / 180, approche = (vitesse, dt) => 1 - Math.exp(-vitesse * dt);
const LUMIERE = { transparent: true, depthWrite: false, blending: T.AdditiveBlending };
/* latitude, longitude -> point de la sphère ; la longitude 0 regarde la caméra */
export const surSphere = (lat, lon, r = 1) => { const a = lat * RAD, b = lon * RAD; return V(Math.cos(a) * Math.sin(b) * r, Math.sin(a) * r, Math.cos(a) * Math.cos(b) * r); };

/* programmes de la carte graphique (voir effets.js) */
const FACE = "varying vec3 o,n,e;void main(){o=position;n=normalize(normalMatrix*normal);vec4 q=modelViewMatrix*vec4(position,1.);e=-normalize(q.xyz);gl_Position=projectionMatrix*q;}";
/* l'océan : presque noir, éclairé d'en haut à gauche, un quadrillage à peine visible et un liseré de lumière sur le bord */
const MER = `uniform vec3 a;varying vec3 o,n,e;void main(){vec3 N=normalize(n);float jour=max(dot(N,normalize(vec3(-.55,.6,.62))),0.),fr=pow(1.-max(dot(N,normalize(e)),0.),3.2);
vec2 g=vec2(atan(o.x,o.z),asin(clamp(o.y,-1.,1.)))*12./3.14159,f=abs(fract(g)-.5),w=fwidth(g);w.x=min(w.x,.5);float l=max(smoothstep(w.x*1.3,0.,.5-f.x),smoothstep(w.y*1.3,0.,.5-f.y));
gl_FragColor=vec4(vec3(.0035,.0075,.018)+vec3(.010,.026,.062)*jour+a*(l*.022+fr*1.05*(.45+.55*jour)),1.);}`;
/* l'air autour : une lueur qui s'éteint vers l'extérieur */
const AIR = "uniform vec3 a;varying vec3 o,n,e;void main(){float d=max(dot(normalize(-n),normalize(e)),0.),h=dot(normalize(o.xyz),vec3(0.,1.,0.));gl_FragColor=vec4(a*pow(d,4.5)*1.5,1.);}";
/* la terre : des points, plus gros et plus vifs face à nous ; k : couleur du service le plus proche, noire s'il n'y en a pas */
const TERRE_V = `uniform float h,fin,o;attribute vec3 k;attribute float s;varying vec4 c;uniform float t;void main(){vec4 q=modelViewMatrix*vec4(position,1.);vec3 n=normalize(normalMatrix*normalize(position));float f=max(dot(n,normalize(-q.xyz)),0.);
float v=max(k.r,max(k.g,k.b));c=vec4(mix(vec3(.13,.23,.42)*(.55+.75*max(dot(n,normalize(vec3(-.55,.6,.62))),0.)),k*(1.05+.3*sin(t*1.7+s*6.283)),min(v*1.4,1.)),smoothstep(.02,.42,f)*o);gl_PointSize=fin*h*(.55+.45*f)*(1.+.25*v)/-q.z;gl_Position=projectionMatrix*q;}`;
const TERRE_F = "varying vec4 c;void main(){float d=length(gl_PointCoord-.5),e=fwidth(d);float m=smoothstep(.5,.5-max(e*1.5,.06),d);if(m*c.a<.01)discard;gl_FragColor=vec4(c.rgb,m*c.a);}";
const LE_LONG = "varying vec2 u;void main(){u=uv;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}";
/* un arc : un filet, et des comètes qui partent de la maison. r : part déjà tracée ; o : 0 éteint, 1 allumé ; n : nombre de comètes */
const ARC = `uniform float t,q,r,o,n,v;uniform vec3 c;varying vec2 u;void main(){float s=fract(u.x*n-t*v+q),k=pow(s,7.)*smoothstep(1.,.985,s),b=smoothstep(0.,.05,u.x)*smoothstep(1.,.97,u.x);
gl_FragColor=vec4((c*(.30+k*2.6)+mix(c,vec3(1.),.7)*pow(k,3.)*1.8)*b*o*smoothstep(u.x-.08,u.x,r*1.08),1.);}`;
const TRAIT = "uniform float o;uniform vec3 c;varying vec2 u;void main(){gl_FragColor=vec4(c*pow(1.-u.y,1.5)*1.9*o,1.);}";
const ONDE = "uniform float t,o;uniform vec3 c;varying vec2 u;void main(){float d=length(u*2.-1.),k=smoothstep(.16,.10,d)*1.6;for(int i=0;i<2;i++){float f=fract(t*.4+float(i)*.5);k+=smoothstep(.07,0.,abs(d-f*.95))*(1.-f)*(1.-f);}gl_FragColor=vec4(c*k*o,1.);}";

/* arc d'un point à l'autre, au-dessus de la mer ; plus c'est loin, plus il monte */
function arc(a, b) {
  const angle = a.angleTo(b), haut = 0.05 + 0.34 * (angle / PI) ** 0.9, s = Math.sin(angle) || 1e-6, l = [];
  for (let i = 0; i <= 56; i++) { const x = i / 56, p = angle < 1e-4 ? a.clone() : a.clone().multiplyScalar(Math.sin((1 - x) * angle) / s).addScaledVector(b, Math.sin(x * angle) / s); l.push(p.normalize().multiplyScalar(1.004 + haut * Math.sin(PI * x) ** 0.85)); }
  return new T.TubeGeometry(new T.CatmullRomCurve3(l), 72, 0.0042, 5, false);
}
/* grille de world-dots.json -> positions ; chaque rangée est une suite de [colonne de départ, nombre de points] */
function points(g) {
  const l = []; for (const [lat, ...r] of g.rows) for (let i = 0; i < r.length; i += 2) for (let c = r[i]; c < r[i] + r[i + 1]; c++) l.push([lat, g.lon0 + c * g.step]); return l;
}

/* U.t : l'horloge ; ambiance : la couleur de l'état */
export function creerGlobe({ U, ambiance }) {
  const scene = new T.Scene(), camera = new T.PerspectiveCamera(CHAMP, 1, 0.1, 60), globe = new T.Group(); scene.background = teinte("#04060b"); scene.add(globe);
  const a = { value: ambiance }, t = U.t, H = { value: 900 };
  globe.add(new T.Mesh(new T.SphereGeometry(1, 96, 64), new T.ShaderMaterial({ uniforms: { a }, vertexShader: FACE, fragmentShader: MER })));
  const air = new T.Mesh(new T.SphereGeometry(1.19, 64, 40), new T.ShaderMaterial({ ...LUMIERE, side: T.BackSide, uniforms: { a }, vertexShader: FACE, fragmentShader: AIR })); scene.add(air);
  { // étoiles : lointaines, fixes, sans jamais attirer l'œil
    const n = 420, p = new Float32Array(n * 3), k = new Float32Array(n * 3), s = new Float32Array(n); for (let i = 0; i < n; i++) { const z = -3 - ((i * 0.37) % 9), y = (((i * 0.618034) % 1) - 0.5) * (7 - z), x = (((i * 0.7548777) % 1) - 0.5) * (12 - z * 1.6); p.set([x, y, z], i * 3); s[i] = (i * 0.569) % 1; }
    const g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(p, 3)); g.setAttribute("s", new T.BufferAttribute(s, 1)); g.setAttribute("k", new T.BufferAttribute(k, 3));
    const o = new T.Points(g, new T.ShaderMaterial({ ...LUMIERE, uniforms: { t, h: H }, vertexShader: "uniform float h,t;attribute float s;varying float c;void main(){c=.10+.16*s+.06*sin(t*.9+s*40.);vec4 q=modelViewMatrix*vec4(position,1.);gl_PointSize=max(1.2,h*.0042*(.5+s)/-q.z*3.);gl_Position=projectionMatrix*q;}", fragmentShader: "varying float c;void main(){gl_FragColor=vec4(vec3(.55,.7,1.)*c*smoothstep(.5,.1,length(gl_PointCoord-.5)),1.);}" })); o.frustumCulled = false; scene.add(o);
  }

  /* ---------- continents : une grille large partout, une plus fine sur l'Europe quand on s'en approche ---------- */
  const terres = []; let foyers = [];   // foyers : [position, couleur] des services, pour teinter la terre autour
  const teinter = (x) => {
    const k = x.g.getAttribute("k"), c = new T.Color(), v = V(0, 0, 0); for (let i = 0; i < x.n; i++) { c.setRGB(0, 0, 0); v.fromArray(x.p, i * 3).normalize(); let mieux = 0; for (const [p, couleur] of foyers) { const d = (v.dot(p) - 0.9962) / 0.0038; if (d > mieux) { mieux = d; c.copy(couleur); } } c.multiplyScalar(mieux); k.setXYZ(i, c.r, c.g, c.b); } k.needsUpdate = true;
  };
  const poserTerre = (l, finesse, o) => {
    const n = l.length, p = new Float32Array(n * 3), s = new Float32Array(n), g = new T.BufferGeometry(); l.forEach(([lat, lon], i) => { surSphere(lat, lon, 1.002).toArray(p, i * 3); s[i] = (i * 0.618034) % 1; });
    g.setAttribute("position", new T.BufferAttribute(p, 3)); g.setAttribute("s", new T.BufferAttribute(s, 1)); g.setAttribute("k", new T.BufferAttribute(new Float32Array(n * 3), 3));
    const x = { g, n, p, o: { value: o }, objet: null }; x.objet = new T.Points(g, new T.ShaderMaterial({ transparent: true, depthWrite: false, uniforms: { t, h: H, fin: { value: finesse }, o: x.o }, vertexShader: TERRE_V, fragmentShader: TERRE_F })); globe.add(x.objet); terres.push(x); teinter(x); return x;
  };
  let dessous = null, fine = null, pret = () => {}; const arrivee = new Promise((ok) => { pret = ok; });
  fetch(new URL("../../vendor/world-dots.json", import.meta.url)).then((r) => r.json()).then((d) => {
    const l = points(d), z = d.detail, dans = ([lat, lon]) => z && lat <= z.latMax && lat >= z.latMin && lon >= z.lon0 && lon <= z.lon0 + z.step * (z.cols - 1);
    poserTerre(l.filter((p) => !dans(p)), 0.0405, 1); dessous = poserTerre(l.filter(dans), 0.0405, 1); if (z) fine = poserTerre(points(z), 0.0112, 0);   // dessous : la grille large là où la fine peut prendre le relais
  }).catch((e) => console.info(`InfraDash : globe sans continents (${e.message}).`)).finally(() => pret());

  /* ---------- la maison et ses arcs ---------- */
  const rond = (taille, couleur) => { const m = new T.Mesh(new T.PlaneGeometry(taille, taille), new T.ShaderMaterial({ ...LUMIERE, uniforms: { t, o: { value: 1 }, c: { value: teinte(couleur) } }, vertexShader: LE_LONG, fragmentShader: ONDE })); globe.add(m); return m; };
  const coucher = (m, p) => { m.position.copy(p).multiplyScalar(1.006); m.lookAt(p.clone().multiplyScalar(3).applyMatrix4(globe.matrixWorld)); };
  const chezToi = rond(0.17, "#dff0ff"), arcs = new Map(); let maison = null; chezToi.visible = false;
  const colonne = new T.CylinderGeometry(0.0055, 0.0055, 1, 6, 1, true); colonne.translate(0, 0.5, 0);
  /* dest : [{ id, lat, lon, conns, couleur }] ; ceux sans position sont ignorés */
  const poser = (m, dest) => {
    if (!m || !Number.isFinite(m.lat)) { chezToi.visible = false; maison = null; return; }
    const cle = `${m.lat},${m.lon}`, neuve = maison !== cle, h = surSphere(m.lat, m.lon); maison = cle; globe.updateMatrixWorld(); if (neuve) { coucher(chezToi, h); chezToi.visible = true; }
    const l = dest.filter((d) => Number.isFinite(d.lat) && Number.isFinite(d.lon)), ici = new Set(l.map((d) => d.id));
    for (const [id, x] of arcs) if (!ici.has(id) || neuve) { globe.remove(x.objet, x.trait); x.objet.geometry.dispose(); x.objet.material.dispose(); x.trait.material.dispose(); arcs.delete(id); }
    l.forEach((d, i) => {
      let x = arcs.get(d.id); const p = surSphere(d.lat, d.lon);
      if (!x) {
        const q = ((i * 0.618034) % 1), c = { value: teinte(d.couleur) };
        x = { p, vif: 1, but: 1, arrivee: -i * 0.09, objet: new T.Mesh(arc(h, p), new T.ShaderMaterial({ ...LUMIERE, uniforms: { t, c, q: { value: q }, r: { value: 0 }, o: { value: 1 }, n: { value: 1 + Math.round(h.angleTo(p)) }, v: { value: 0.3 } }, vertexShader: LE_LONG, fragmentShader: ARC })),
          trait: new T.Mesh(colonne, new T.ShaderMaterial({ ...LUMIERE, side: T.DoubleSide, uniforms: { c, o: { value: 1 } }, vertexShader: LE_LONG, fragmentShader: TRAIT })) };
        x.trait.position.copy(p); x.trait.quaternion.setFromUnitVectors(V(0, 1, 0), p); globe.add(x.objet, x.trait); arcs.set(d.id, x);
      }
      x.objet.material.uniforms.c.value = x.trait.material.uniforms.c.value = teinte(d.couleur); x.haut = 0.035 + 0.045 * Math.log10(1 + Math.max(0, d.conns)); x.couleur = d.couleur;
    });
    foyers = [...arcs.values()].map((x) => [x.p, teinte(x.couleur)]); if (neuve || poser.signature !== [...ici].join()) { poser.signature = [...ici].join(); terres.forEach(teinter); }
  };

  /* ---------- caméra : elle ne bouge pas, c'est le globe qui tourne ---------- */
  const zone = { x: 0, y: 0, w: 1, h: 1 }, but = { lat: 30, lon: 0, zoom: 1 }, pos = {}, main = { lat: 0, lon: 0 }; let largeur = 1, hauteur = 1, tenu = false, balance = 1, sx = 0, sy = 0;
  const ecart = (x) => ((((x + 180) % 360) + 360) % 360) - 180;
  const viser = (v, vite = false) => {
    Object.assign(but, v, { cx: zone.x + zone.w / 2, cy: zone.y + zone.h / 2, u: Math.min(zone.w, zone.h) * 0.425 }); if (v) { main.lat = main.lon = 0; tenu = !!v.fixe; }   // u : rayon du globe en points d'écran, avant agrandissement
    if (pos.u === undefined || vite) Object.assign(pos, but); else pos.lon = but.lon + ecart(pos.lon - but.lon);
  };
  const placer = (dt) => {
    const k = approche(2.6, dt), s = approche(2.5, dt); for (const c of ["lat", "lon", "zoom", "cx", "cy", "u"]) pos[c] += (but[c] - pos[c]) * k; sx += (U.p.value.x - sx) * s; sy += (U.p.value.y - sy) * s; balance += ((tenu ? 0 : 1) - balance) * approche(1.5, dt);
    const lon = pos.lon + main.lon + balance * 20 * Math.sin((t.value * PI * 2 * 30) / 3600) - sx * 4, lat = borne(pos.lat + main.lat - sy * 3, -75, 80); globe.rotation.set(lat * RAD, -lon * RAD, 0); globe.updateMatrixWorld();
    const demi = Math.tan((CHAMP * PI) / 360), r = (pos.u * pos.zoom) / (hauteur / 2), d = Math.sqrt(1 + 1 / (r * demi) ** 2); camera.position.set(0, 0, d); camera.lookAt(0, 0, 0);
    camera.setViewOffset(largeur, hauteur, largeur / 2 - pos.cx, hauteur / 2 - pos.cy, largeur, hauteur); camera.updateMatrixWorld(); if (fine) { const f = borne((pos.zoom - 1.3) * 2, 0, 1); fine.o.value = f; dessous.o.value = 1 - f; }
  };
  const v3 = V(0, 0, 0), vers = V(0, 0, 0);
  return {
    scene, camera, poser, viser, arrivee, get rayon() { return (pos.u || 1) * (pos.zoom || 1); }, get zoom() { return pos.zoom || 1; }, get centre() { return [pos.cx, pos.cy]; },
    taille(l, h, z) { largeur = l; hauteur = h; Object.assign(zone, z); camera.aspect = l / h; camera.updateProjectionMatrix(); H.value = h * Math.min(devicePixelRatio || 1, 2); viser(null, pos.u === undefined); },
    glisser(dx, dy) { const k = 57 / (pos.u * pos.zoom); main.lon -= dx * k; main.lat = borne(main.lat + dy * k, -75 - pos.lat, 80 - pos.lat); tenu = true; },
    /* ids : services qui restent allumés, ou null : tous */
    eclairer(ids) { for (const [id, x] of arcs) x.but = !ids || ids.has(id) ? 1 : 0.06; },
    /* point du globe -> [x, y] d'écran, et s'il est de notre côté (0 : caché, 1 : bien en face) */
    ecran(lat, lon, haut = 1.01) { const p = surSphere(lat, lon); v3.copy(p).applyMatrix4(globe.matrixWorld); vers.copy(camera.position).sub(v3).normalize(); const face = v3.dot(vers); v3.multiplyScalar(haut).project(camera); return [((v3.x + 1) / 2) * largeur, ((1 - v3.y) / 2) * hauteur, borne((face - 0.05) * 6, 0, 1)]; },
    sauter() { Object.assign(pos, but); balance = tenu ? 0 : 1; for (const x of arcs.values()) { x.arrivee = 1; x.vif = x.but; } },
    image(dt) {
      placer(dt); const k = approche(8, dt);
      for (const x of arcs.values()) { x.vif += (x.but - x.vif) * k; x.arrivee = Math.min(1, x.arrivee + dt * 0.75); const u = x.objet.material.uniforms, r = borne(x.arrivee, 0, 1); u.o.value = x.vif; u.r.value = r; x.trait.material.uniforms.o.value = x.vif; x.trait.scale.set(1, Math.max(0.0001, x.haut * borne((r - 0.8) * 5, 0, 1)), 1); }
    },
    detruire() { scene.traverse((x) => { if (x.geometry) x.geometry.dispose(); if (x.material) x.material.dispose(); }); },
  };
}
