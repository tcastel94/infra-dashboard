/* InfraDash, nouvelle interface : ce qui vit dans la scène. Sphère d'état, câbles où passent les impulsions, sol poli, poussière.
   Ces objets utilisent des « shaders » : de petits programmes (langage GLSL, entre accents graves) que la carte graphique exécute
   pour chaque point de l'image. Leurs entrées s'appellent « uniforms » : c'est l'équivalent de variables d'environnement. */
import { T, V, PI, teinte, jeter } from "./outils3d.js";
import { placePort, TRAJET, COULEUR, FINIT_AU_BRASSAGE, Y_SWITCH } from "./cables.js";
import { SPHERE } from "./materiel.js";

/* bruit : hasard continu, qui donne à la sphère son aspect liquide */
const BRUIT = `
vec3 h3(vec3 q){q=vec3(dot(q,vec3(127.1,311.7,74.7)),dot(q,vec3(269.5,183.3,246.1)),dot(q,vec3(113.5,271.9,124.6)));return -1.+2.*fract(sin(q)*43758.5453);}
float br(vec3 q){vec3 i=floor(q),f=fract(q),u=f*f*(3.-2.*f);
  return mix(mix(mix(dot(h3(i),f),dot(h3(i+vec3(1,0,0)),f-vec3(1,0,0)),u.x),mix(dot(h3(i+vec3(0,1,0)),f-vec3(0,1,0)),dot(h3(i+vec3(1,1,0)),f-vec3(1,1,0)),u.x),u.y),
             mix(mix(dot(h3(i+vec3(0,0,1)),f-vec3(0,0,1)),dot(h3(i+vec3(1,0,1)),f-vec3(1,0,1)),u.x),mix(dot(h3(i+vec3(0,1,1)),f-vec3(0,1,1)),dot(h3(i+vec3(1,1,1)),f-vec3(1,1,1)),u.x),u.y),u.z);}`;
const FACE = "varying vec2 u;void main(){u=uv*2.-1.;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}";

/* ---------- la sphère : l'état général. Cinq arcs, un par domaine de la note.
   Bleue : tout va bien ; bleue marbrée d'ambre : à surveiller ; rouge : panne ; grise : pas encore lu, ou serveur injoignable ----------
   U : { t: temps, m: 0 … 1 panne, w: 0 … 1 à surveiller, g: 0 … 1 éteinte, p: position de la souris } ; couleur : la couleur d'ambiance du moment */
export function sphere({ appareil, objet, accent, lumineux, zone, animations }, U, couleur) {
  const g = appareil("sphere", SPHERE.x, SPHERE.y, SPHERE.z), additif = { transparent: true, depthWrite: false, blending: T.AdditiveBlending };
  objet(new T.SphereGeometry(1.14, 96, 64), new T.ShaderMaterial({ uniforms: U,
    vertexShader: "varying vec3 vO,vN,vE;void main(){vO=normalize(position);vN=normalize(normalMatrix*normal);vec4 e=modelViewMatrix*vec4(position,1.);vE=-normalize(e.xyz);gl_Position=projectionMatrix*e;}",
    fragmentShader: `uniform float t,m,w,g;uniform vec2 p;varying vec3 vO,vN,vE;${BRUIT}
void main(){
  float T=t*(1.+m*1.6);
  vec3 fond=mix(vec3(.004,.016,.09),vec3(.07,.004,.012),m),mi=mix(vec3(.02,.22,1.05),vec3(.95,.06,.08),m),haut=mix(vec3(.26,.74,1.),vec3(1.,.5,.26),m),violet=mix(vec3(.3,.14,1.),vec3(.7,.02,.22),m);
  haut=mix(haut,vec3(1.,.66,.2),w);violet=mix(violet,vec3(1.,.36,.02),w);
  // matière : du bruit déformé par du bruit, qui tourne lentement
  float ca=cos(T*.12),sa=sin(T*.12);vec3 q=vec3(vO.x*ca+vO.z*sa,vO.y,-vO.x*sa+vO.z*ca)*.95;
  vec3 r=vec3(br(q+vec3(0,T*.11,0)),br(q+vec3(5.2,1.3,T*.1)),br(q+vec3(1.7,T*.08,9.2)));vec3 v=q+r*1.9;float s=br(v*1.15+T*.05);
  float fo=.5+.5*sin((v.y*1.7+v.x*.9+s*2.6)*2.1+T*.25),sk=pow(fo,7.);
  vec3 c=mix(fond,mi,smoothstep(.12,.95,fo)*.95);c=mix(c,violet,smoothstep(-.05,.5,r.x+s*.6)*.6*(1.-sk));c+=haut*sk*.6;
  // éclairage : lumière qui suit la souris, bord lumineux, deux reflets, centre assombri pour que la note reste lisible
  vec3 N=normalize(vN),E=normalize(vE),L=normalize(vec3(-.4+p.x*.6,.7+p.y*.6,.7));c*=.38+1.05*max(dot(N,L),0.);
  float fz=max(dot(N,E),0.),fr=pow(1.-fz,2.4);c+=mix(mi,haut,.35)*fr*1.25;
  c+=vec3(1.)*pow(max(dot(reflect(-L,N),E),0.),60.)*1.3;c+=vec3(.7,.85,1.)*pow(max(dot(reflect(-normalize(vec3(.8,-.1,.5)),N),E),0.),24.)*.25;
  c*=mix(1.,.36,smoothstep(.72,.97,fz));c=mix(c,vec3(.30,.34,.40)*dot(c,vec3(.3,.5,.2)),g);gl_FragColor=vec4(c*1.28,1.);}` }), 0, 0, 0, g, false);
  const halo = objet(new T.PlaneGeometry(7.6, 7.6), new T.ShaderMaterial({ ...additif, uniforms: { ...U, a: { value: couleur } }, vertexShader: FACE,
    fragmentShader: "uniform vec3 a;uniform float t,w;varying vec2 u;void main(){float d=length(u),g=max(d-.3,0.),k=(.34*exp(-g*9.)+.13*exp(-g*3.2))*smoothstep(1.,.5,d);gl_FragColor=vec4(mix(a,vec3(1.,.5,.1),w)*k*(1.+.08*sin(t*1.3)),1.);}" }), 0, 0, 0, g, false);
  // faisceau entre le routeur et la sphère
  objet(new T.CylinderGeometry(0.75, 0.55, 1.4, 48, 1, true), new T.ShaderMaterial({ ...additif, side: T.DoubleSide, uniforms: { ...U, a: { value: couleur } }, vertexShader: FACE,
    fragmentShader: "uniform vec3 a;uniform float t;varying vec2 u;void main(){float y=u.y*.5+.5,k=.10+.07*sin(y*26.-t*3.);gl_FragColor=vec4(a*k*smoothstep(0.,.25,y)*smoothstep(1.,.3,y),1.);}" }), 0, -1.2, 0, g, false);

  const arcs = new T.Group(), PART = (2 * PI) / 5, LONG = PART - 0.1, anneau = (l, r) => new T.TorusGeometry(1.5, r, 10, 60, l); let vues = ""; g.add(arcs);
  const bleu = accent(1.98), ambre = lumineux("#ffab3d", 2.3), creux = new T.MeshBasicMaterial({ color: "#24344d", transparent: true, opacity: 0.9 }); bleu.commune = ambre.commune = creux.commune = true;
  const tracer = (notes) => {
    [...arcs.children].forEach(jeter);
    notes.forEach((c, i) => {
      const fin = PI / 2 - i * PART - 0.05; objet(anneau(LONG, 0.012), creux, 0, 0, 0, arcs, false).rotation.z = fin - LONG;
      if (c.note !== null) { const l = LONG * Math.max(0.01, Math.min(100, c.note) / 100); objet(anneau(l, 0.024), c.note < 75 ? ambre : bleu, 0, 0, 0.001, arcs, false).rotation.z = fin - l; }
    });
  };
  const orbites = [[1.8, 0.55, 0.3], [1.98, -0.4, -0.22]].map(([r, x, vitesse]) => {
    const o = new T.Group(); o.rotation.set(PI / 2 + x * 0.6, 0, x); g.add(o); objet(new T.TorusGeometry(r, 0.006, 6, 140), accent(0.5, null, { transparent: true, opacity: 0.5 }), 0, 0, 0, o, false);
    const bille = objet(new T.SphereGeometry(0.035, 14, 10), accent(3.72), r, 0, 0, o, false); animations.push((t) => bille.position.set(Math.cos(t * vitesse * 3) * r, Math.sin(t * vitesse * 3) * r, 0)); return o;
  });
  zone(g, new T.SphereGeometry(1.55, 16, 12), 0, 0, 0, ["note", ""]);
  return {
    majour(m) { const v = JSON.stringify(m.note.categories.map((c) => c.note)); if (v !== vues) { vues = v; tracer(m.note.categories); } },
    /* arcs et halo toujours face à la caméra */
    animer(t, dt, camera) {
      halo.quaternion.copy(camera.quaternion); arcs.quaternion.copy(camera.quaternion); arcs.rotateX(-0.06);
      orbites[0].rotation.z += dt * 0.12; orbites[1].rotation.z -= dt * 0.09; g.position.y = SPHERE.y + Math.sin(t * 0.8) * 0.045;
    },
  };
}

/* ---------- câbles : créés d'après les ports du modèle, impulsions au rythme du débit ----------
   Débit inconnu (null) : le câble est là, sans impulsion. Vitesse en échelle logarithmique, pour distinguer 100 kb/s de 900 Mb/s. */
const vitesse = (mbps) => 0.2 + 0.24 * Math.log10(1 + Math.max(0, mbps) * 10);
export function cables({ scene, matiere, bloc, objet }) {
  const poses = new Map();   // numéro de port -> { groupe, cle, u, vitesse }
  const poser = (n, bout, rang) => {
    const [x, y] = placePort(n), depart = V(x, Y_SWITCH + y, 0.1), points = [depart, depart.clone().add(V(0, 0, 0.26)), ...TRAJET[bout](rang).map((p) => V(...p))];
    const courbe = new T.CatmullRomCurve3(points, false, "centripetal"), long = courbe.getLength(), groupe = new T.Group(); scene.add(groupe);
    const u = { phase: { value: 0 }, force: { value: 0 }, choisi: { value: 0 }, teinteP: { value: teinte(COULEUR[bout]).lerp(teinte("#ffffff"), 0.35) } };
    const m = matiere(COULEUR[bout], 0.42, 0, { defines: { USE_UV: "" } });
    // on greffe l'impulsion sur la matière standard de three.js : une bande claire qui avance le long du câble
    m.onBeforeCompile = (s) => {
      Object.assign(s.uniforms, u);
      s.fragmentShader = s.fragmentShader.replace("void main() {", "uniform float phase,force,choisi;uniform vec3 teinteP;\nvoid main() {")
        .replace("#include <emissivemap_fragment>", `#include <emissivemap_fragment>\nfloat pu=fract(vUv.x*${(long / 2.6).toFixed(2)}-phase);totalEmissiveRadiance+=teinteP*(smoothstep(.80,.985,pu)*smoothstep(1.,.985,pu)*(1.1+choisi*1.6)*force+choisi*.3);`);
    };
    m.customProgramCacheKey = () => `cable-${(long / 2.6).toFixed(2)}`;   // sinon three.js réutiliserait le programme d'un câble d'une autre longueur
    objet(new T.TubeGeometry(courbe, Math.round(long * 16), 0.042, 10), m, 0, 0, 0, groupe);
    for (const [p, dz] of [[depart, 0.07], ...(FINIT_AU_BRASSAGE.includes(bout) ? [[points[points.length - 1], 0.06]] : [])]) {   // fiches transparentes et leur manchon
      objet(bloc(0.115, 0.1, 0.16, 0.02), matiere("#dfe7f2", 0.2, 0, { transparent: true, opacity: 0.75 }), p.x, p.y, p.z - 0.03, groupe, false); objet(bloc(0.1, 0.095, 0.17, 0.035), m, p.x, p.y, p.z + dz + 0.02, groupe);
    }
    return { groupe, u, vitesse: 0, cible: 0 };
  };
  return {
    /* rend true si un câble a été posé ou retiré */
    majour(m) {
      const rangs = {}, voulus = new Map(); let change = false;
      for (const p of m.ports) if (p.actif && p.n >= 1 && p.n <= 16) { rangs[p.bout] = (rangs[p.bout] ?? -1) + 1; voulus.set(p.n, { p, cle: `${p.bout}/${rangs[p.bout]}` }); }
      for (const [n, c] of poses) if (!voulus.has(n) || voulus.get(n).cle !== c.cle) { jeter(c.groupe); poses.delete(n); change = true; }
      for (const [n, { p, cle }] of voulus) {
        if (!poses.has(n)) { poses.set(n, { ...poser(n, p.bout, Number(cle.split("/")[1])), cle }); change = true; }
        const c = poses.get(n); c.cible = p.mbps === null ? 0 : 1; c.vitesse = p.mbps === null ? 0 : vitesse(p.mbps);
      }
      return change;
    },
    animer(dt, choisi) {
      const k = 1 - Math.exp(-dt * 9);
      for (const [n, c] of poses) { c.u.phase.value = (c.u.phase.value + dt * c.vitesse) % 1; c.u.force.value += (c.cible - c.u.force.value) * k; c.u.choisi.value += ((n === choisi ? 1 : 0) - c.u.choisi.value) * k; }
    },
    get nombre() { return poses.size; },
  };
}

/* ---------- sol poli : reflet flouté, qui s'efface au loin ---------- */
export function sol(scene, couleur) {
  const s = new T.Reflector(new T.PlaneGeometry(130, 110), { textureWidth: 1024, textureHeight: 1024, clipBias: 0.002, multisample: 0, shader: { name: "Sol",
    uniforms: { color: { value: null }, tDiffuse: { value: null }, textureMatrix: { value: null }, ambiance: { value: null }, distanceVue: { value: 30 } },
    vertexShader: "uniform mat4 textureMatrix;varying vec4 vU;varying vec3 vW;void main(){vU=textureMatrix*vec4(position,1.);vW=(modelMatrix*vec4(position,1.)).xyz;gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.);}",
    fragmentShader: `uniform sampler2D tDiffuse;uniform vec3 ambiance;uniform float distanceVue;varying vec4 vU;varying vec3 vW;
float ha(vec2 p){return fract(sin(dot(p,vec2(12.9898,78.233)))*43758.5453);}
void main(){
  // 24 lectures du reflet autour du point, d'autant plus écartées qu'on s'éloigne de la baie : le flou d'un sol satiné
  vec2 u=vU.xy/vU.w;float d=max(0.,vW.z+1.),r=.0018+.005*clamp(d*.35,0.,1.),a0=ha(gl_FragCoord.xy)*6.283;vec3 c=vec3(0.);
  for(int i=0;i<24;i++){float k=(float(i)+.5)/24.,a=a0+float(i)*2.4;c+=min(texture2D(tDiffuse,u+vec2(cos(a),sin(a)*2.2)*sqrt(k)*r).rgb,vec3(3.));}c/=24.;
  vec3 V=normalize(cameraPosition-vW);float fr=.16+.62*pow(1.-max(V.y,0.),3.);vec3 b=vec3(.010,.012,.017)+ambiance*.012*exp(-dot(vW.xz,vW.xz)*.012);
  float ombre=1.-.75*exp(-pow(max(abs(vW.x)-2.4,0.),2.)*1.8-pow(max(abs(vW.z+2.)-1.7,0.),2.)*1.8);
  gl_FragColor=vec4(mix(b*ombre+c*fr,vec3(.0012,.0018,.0033),smoothstep(distanceVue,distanceVue+30.,distance(cameraPosition,vW))),1.);}` } });
  s.material.uniforms.ambiance.value = couleur; s.rotation.x = -PI / 2; scene.add(s);
  return s;
}

/* ---------- poussière dans la lumière ---------- */
export function poussiere(scene, U, couleur) {
  const n = 260, p = new Float32Array(n * 3); for (let i = 0; i < n; i++) p.set([(Math.random() - 0.5) * 14, Math.random() * 14, Math.random() * 9 - 4.5], i * 3);
  const g = new T.BufferGeometry(); g.setAttribute("position", new T.BufferAttribute(p, 3));
  const o = new T.Points(g, new T.ShaderMaterial({ transparent: true, depthWrite: false, blending: T.AdditiveBlending, uniforms: { ...U, a: { value: couleur }, h: { value: 900 } },
    vertexShader: "uniform float t,h;varying float k;void main(){vec3 p=position;float i=position.x*7.+position.z*3.;p.y=mod(p.y+t*(.05+.05*fract(i)),14.);p.x+=sin(t*.2+i)*.3;vec4 e=modelViewMatrix*vec4(p,1.);k=.35+.65*pow(.5+.5*sin(t*.7+i*5.),3.);gl_Position=projectionMatrix*e;gl_PointSize=h*.028/-e.z*(.6+fract(i*3.)*1.2);}",
    fragmentShader: "uniform vec3 a;varying float k;void main(){float d=length(gl_PointCoord-.5)*2.;gl_FragColor=vec4(mix(a,vec3(1.),.4)*k*.32*pow(max(0.,1.-d),2.),1.);}" }));
  o.frustumCulled = false; scene.add(o); return o;
}
