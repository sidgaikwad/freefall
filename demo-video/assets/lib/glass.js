// The 3D glass: the light behind everything, the glass bar of the opening and the glass word of the ending.
// Every frame is drawn from the film's time alone.
import * as THREE from './three.module.min.js';
const C = window.FILM, W = 1920, H = 1080, TAU = Math.PI * 2;
const cl = (x, a = 0, b = 1) => Math.min(b, Math.max(a, x)), lerp = (a, b, k) => a + (b - a) * k;
const sm = x => { x = cl(x); return x * x * (3 - 2 * x); }, out = x => 1 - Math.pow(1 - cl(x), 4), io = x => { x = cl(x); return x < .5 ? 8 * x ** 4 : 1 - Math.pow(-2 * x + 2, 4) / 2; };
const canvas = document.getElementById('gl');
const R = new THREE.WebGLRenderer({ canvas, antialias: true, preserveDrawingBuffer: true, powerPreference: 'high-performance' });
R.setPixelRatio(1); R.setSize(W, H, false); R.toneMapping = THREE.ACESFilmicToneMapping; R.toneMappingExposure = 1.05;
const scene = new THREE.Scene(), cam = new THREE.PerspectiveCamera(28, W / H, .1, 100); cam.position.z = 14;

// Light seen through ribbed glass
const U = { t: { value: 0 }, k: { value: 1 }, warm: { value: 0 }, open: { value: 0 } };
const back = new THREE.Mesh(new THREE.PlaneGeometry(2, 2), new THREE.ShaderMaterial({ uniforms: U, depthTest: false, depthWrite: false,
  vertexShader: 'varying vec2 v; void main(){ v = uv; gl_Position = vec4(position.xy, 1., 1.); }',
  fragmentShader: `varying vec2 v; uniform float t, k, warm, open;
  float g(vec2 p, vec2 c, vec2 s){ vec2 d = (p - c) / s; return exp(-dot(d, d)); }
  float h(vec2 p){ return fract(sin(dot(p, vec2(12.9898, 78.233))) * 43758.5453); }
  vec3 light(vec2 p){
    vec3 c = vec3(.0016, .0024, .0046);
    c += vec3(.010, .16, .30) * g(p, vec2(.20 + .07 * sin(t * .21), .20 + .06 * cos(t * .17)), vec2(.26, .46));
    c += vec3(.060, .050, .34) * g(p, vec2(.80 + .06 * sin(t * .16 + 2.), .76 + .07 * cos(t * .13)), vec2(.30, .42));
    c += vec3(.18, .045, .26) * g(p, vec2(.58 + .10 * sin(t * .12 + 4.), .10), vec2(.34, .24)) * .7;
    c += vec3(.42, .11, .035) * g(p, vec2(.90, .16 + .05 * sin(t * .19)), vec2(.13, .26)) * (.22 + warm);
    c += vec3(.08, .30, .42) * g(p, vec2(.5, .58), vec2(.24, .30)) * open;
    return c; }
  void main(){ float r = v.x * 30.; float f = fract(r) - .5; vec2 p = v + vec2(f * abs(f) * .34, f * .012);
    vec3 c = light(p) * k; c *= .88 + .17 * cos(f * 6.2831); c += light(v + vec2(.05, .02)) * smoothstep(.40, .5, abs(f)) * .5 * k;
    float d = distance(v, vec2(.5)); c *= 1. - .55 * smoothstep(.35, .85, d);
    gl_FragColor = vec4(c, 1.);
    #include <tonemapping_fragment>
    #include <colorspace_fragment>
    gl_FragColor.rgb += (h(gl_FragCoord.xy + fract(t) * 91.) - .5) / 90.; }` }));
back.frustumCulled = false; back.renderOrder = -10; scene.add(back);

// A dark studio with soft strips, only to be reflected
const studio = new THREE.Scene(); studio.background = new THREE.Color(.004, .006, .010);
const strip = (w, h, x, y, z, c, i) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({ color: new THREE.Color(c).multiplyScalar(i), side: THREE.DoubleSide })); m.position.set(x, y, z); m.lookAt(0, 0, 0); studio.add(m); };
strip(9, 1.1, 0, 7, 2, '#ffffff', 11); strip(14, 2.2, 0, 5.5, 9, '#dff3ff', 2.6); strip(2.2, 9, -9, 0, 6, '#bfe6ff', 3.4); strip(2, 9, 9, 1, 6, '#cfc6ff', 3); strip(1, 8, -8, 1, 1, '#8fdcff', 7); strip(1.2, 8, 8, 0, 2, '#a99bff', 6); strip(7, .7, 0, -7, 3, '#ffb48a', 3); strip(3, .5, -4, 4, 7, '#ffffff', 5);
const env = new THREE.PMREMGenerator(R).fromScene(studio, .03).texture; scene.environment = env;

const glass = o => new THREE.MeshPhysicalMaterial({ transmission: 1, roughness: .05, ior: 1.42, thickness: 1, color: '#ffffff', envMapIntensity: 1.25, specularIntensity: 1, clearcoat: 1, clearcoatRoughness: .04, attenuationColor: new THREE.Color('#bfe9ff'), attenuationDistance: 4, ...o });

// The star, drawn the way Friday's own bar draws it
const SC = document.createElement('canvas'); SC.width = 1600; SC.height = 800; const c2 = SC.getContext('2d'); const tex = new THREE.CanvasTexture(SC); tex.colorSpace = THREE.SRGBColorSpace; tex.generateMipmaps = false; tex.minFilter = THREE.LinearFilter;
const RAYS = [...Array(26)].map((_, d) => ({ a: (d + .5) / 26 * TAU + Math.sin(d * 7.3) * .09, p: d * 2.39, s: .45 + .55 * Math.abs(Math.sin(d * 2.3 + .4)) }));
let col = [150, 214, 255]; const mix = (m, a) => `rgba(${col.map(v => Math.round(lerp(v, 255, m)))},${cl(a)})`;
function glint(c, rh, rv) { c.beginPath(); c.moveTo(-rh, 0); c.quadraticCurveTo(0, 0, 0, -rv); c.quadraticCurveTo(0, 0, rh, 0); c.quadraticCurveTo(0, 0, 0, rv); c.quadraticCurveTo(0, 0, -rh, 0); c.closePath(); }
function bloom(c, r, al, sx) { c.save(); c.scale(sx, 1); const g = c.createRadialGradient(0, 0, 0, 0, 0, r); for (const [o, k] of [[0, 1], [.18, .62], [.4, .26], [.68, .07], [1, 0]]) g.addColorStop(o, mix(0, al * k)); c.fillStyle = g; c.fillRect(-r, -r, 2 * r, 2 * r); c.restore(); }
function spike(c, l, t, a, al) { c.save(); c.rotate(a); const g = c.createLinearGradient(-l, 0, l, 0); for (const [o, m, k] of [[0, 0, 0], [.25, 0, .16], [.42, .3, .6], [.5, 1, 1], [.58, .3, .6], [.75, 0, .16], [1, 0, 0]]) g.addColorStop(o, mix(m, k * al)); c.fillStyle = g; c.beginPath(); c.moveTo(-l, 0); c.quadraticCurveTo(-l * .1, -t * .16, 0, -t); c.quadraticCurveTo(l * .1, -t * .16, l, 0); c.quadraticCurveTo(l * .1, t * .16, 0, t); c.quadraticCurveTo(-l * .1, t * .16, -l, 0); c.fill(); c.restore(); }
function star(T, E, Z, flash) { const c = c2; c.setTransform(1, 0, 0, 1, 0, 0); c.globalCompositeOperation = 'source-over'; c.fillStyle = '#000'; c.fillRect(0, 0, 1600, 800); if (Z <= .01) { tex.needsUpdate = true; return; }
  c.translate(800, 400); c.scale(12, 12); c.globalCompositeOperation = 'lighter';
  bloom(c, (8 + 11 * E) * Z, .42 + .4 * E, 1.55); if (flash > 0) { bloom(c, 22, .5 * flash, 2.4); spike(c, 62 * Math.sqrt(flash), 1.1, 0, flash); }
  c.lineCap = 'round'; c.lineWidth = .3; for (const r of RAYS) { const tw = .62 + .38 * Math.sin(T * 1.9 * r.s + r.p), l = (2.2 + 12 * E) * r.s * tw * Z, x = Math.cos(r.a) * l * 1.65, y = Math.sin(r.a) * l * .76, g = c.createLinearGradient(0, 0, x, y); g.addColorStop(0, mix(.9, .7)); g.addColorStop(.4, mix(.2, .34)); g.addColorStop(1, mix(0, 0)); c.strokeStyle = g; c.beginPath(); c.moveTo(0, 0); c.lineTo(x, y); c.stroke(); }
  spike(c, (7 + 22 * E) * Z, .75 * Z, 0, .5 + .5 * E); spike(c, (4.6 + 6.4 * E) * Z, .7 * Z, Math.PI / 2, .5 + .5 * E); c.globalCompositeOperation = 'source-over';
  const r = (2.7 + 1.7 * E) * Z; glint(c, r * 1.1, r); c.fillStyle = '#fff'; c.fill(); c.beginPath(); c.arc(0, 0, (.8 + .6 * E) * Z, 0, TAU); c.fill(); tex.needsUpdate = true; }
const plane = (transparent, w) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, w / 2), new THREE.MeshBasicMaterial({ map: tex, blending: THREE.AdditiveBlending, depthWrite: false, transparent, toneMapped: false })); scene.add(m); return m; };
const inside = plane(false, 9), front = plane(true, 9); inside.renderOrder = -5; front.renderOrder = 5;
const key = new THREE.DirectionalLight('#eaf7ff', 0); key.position.set(-4, 7, 8); scene.add(key); const rim = new THREE.DirectionalLight('#b9a8ff', 0); rim.position.set(7, -3, 5); scene.add(rim);
const lamp = new THREE.PointLight('#a8e2ff', 0, 12, 1.6); scene.add(lamp);

// Friday's bar, large, in glass
const bar = new THREE.Mesh(new THREE.CapsuleGeometry(.86, 3.5, 32, 128).rotateZ(Math.PI / 2), glass({ thickness: 1.5, ior: 1.32, roughness: .02, attenuationColor: new THREE.Color('#7fa6c4'), attenuationDistance: 2.2 })); bar.scale.z = .82; scene.add(bar);

// The word, as thick glass letters; the star is the dot of the i
const word = new THREE.Group(), S = 9.4 / 2790, letters = []; let dot = [0, 0]; scene.add(word);
C.letters.forEach((cmds, i) => { let cs = [], cur; for (const q of cmds) { if (q[0] === 'M') cs.push(cur = []); cur.push(q); }
  if (i === 2) { const lo = c => Math.min(...c.filter(q => q.length > 2).map(q => q[2])); cs.sort((a, b) => lo(b) - lo(a)); const d = cs.shift().filter(q => q.length > 2), xs = d.map(q => q.at(-2)), ys = d.map(q => q.at(-1)); dot = [(Math.min(...xs) + Math.max(...xs)) / 2, (Math.min(...ys) + Math.max(...ys)) / 2]; }
  const p = new THREE.ShapePath(); for (const q of cs.flat()) { const n = q.slice(1); if (q[0] === 'M') p.moveTo(...n); else if (q[0] === 'L') p.lineTo(...n); else if (q[0] === 'Q') p.quadraticCurveTo(...n); else if (q[0] === 'C') p.bezierCurveTo(...n); }
  const g = new THREE.ExtrudeGeometry(p.toShapes(false), { depth: 150, bevelEnabled: true, bevelThickness: 46, bevelSize: 24, bevelOffset: -19, bevelSegments: 10, curveSegments: 20 }); g.computeBoundingBox(); const b = g.boundingBox, mx = (b.min.x + b.max.x) / 2; g.translate(-mx, -360, -75); g.scale(S, S, S);
  const m = new THREE.Mesh(g, glass({ thickness: .9, ior: 1.5, roughness: .05, envMapIntensity: 3.5, color: '#f4fbff', iridescence: .55, iridescenceIOR: 1.35, iridescenceThicknessRange: [180, 420] })); m.userData.x = (mx - 1465) * S; letters.push(m); word.add(m); });
dot = [(dot[0] - 1465) * S, (dot[1] - 360) * S];

const O = C.outro; // when the word begins
function draw(t) {
  U.t.value = t; const a = t < 6, z = t > O - 1; bar.visible = a; word.visible = z; key.intensity = rim.intensity = 0; let E = 0, Z = 0, fl = 0, x = 0, y = 0, d = 0, w = 0, lampI = 0;
  const demo = sm((t - 4.4) / 1.6) * (1 - sm((t - O + .4) / 1.6)); U.k.value = lerp(z ? .6 : .92, z ? .56 : .58, demo) * sm(t / 1.1) * (1 - sm((t - C.end + .7) / .7)); U.warm.value = z ? .5 : .15; U.open.value = a ? .5 * sm((t - .3) / .5) * (1 - sm((t - 4.4) / 1)) : z ? .5 * sm((t - O - .4) / 1.6) : 0;
  if (a) { const go = io((t - 4.15) / 1.35), turn = out((t - .25) / 3.6);
    bar.rotation.set(lerp(.34, .06, turn), lerp(-.95, -.10, turn), 0); bar.position.set(0, .62 + go * 5.4, -go * 3); bar.scale.setScalar(lerp(.86, 1, turn)); bar.scale.z *= .82;
    fl = t > .3 ? (1 - sm((t - .42) / .75)) * out((t - .3) / .12) : 0; Z = out((t - .3) / .4); E = .20 + .75 * fl + .16 * Math.max(0, Math.sin((t - 1) * 2.1)) * sm((t - 1) / .6) * (1 - go);
    x = 0; y = bar.position.y; d = 1; w = 6.4; lampI = 5 * fl; inside.position.set(x, y, bar.position.z); front.position.set(x, y, bar.position.z + .9); inside.material.color.setScalar(.22 + .78 * fl); front.material.color.setScalar(.9 - .5 * fl); }
  if (z) { const k = t - O, fly = io((k - .55) / 1.75), sit = sm((k - 2.05) / .5); word.position.y = .92; key.intensity = 3.2 * sm(k / 1.2); rim.intensity = 2.4 * sm(k / 1.2); word.rotation.set(lerp(-.34, -.05, out(k / 3.4)), lerp(.42, .0, out(k / 3.4)), 0);
    letters.forEach((m, i) => { const q = out((k - .5 - i * .075) / 1.15); m.visible = k > .5 + i * .075; m.position.set(m.userData.x, (1 - q) * -1.4, (1 - q) * 5.5); m.rotation.set((1 - q) * 1.1, (1 - q) * -.7, 0); });
    const p = new THREE.Vector3(dot[0], dot[1], .12); word.updateMatrixWorld(); word.localToWorld(p);
    x = lerp(-9, p.x, fly) + Math.sin(fly * Math.PI) * 2.6; y = lerp(-.8, p.y, fly) - Math.sin(fly * Math.PI) * 1.1; const zz = lerp(-1.4, p.z, sm((k - 1.75) / .5));
    Z = k > .5 ? .95 : 0; fl = Math.exp(-Math.pow((k - 2.32) / .16, 2)); E = lerp(.62, .2, sit) + .6 * fl; col = [150, 214, 255]; w = 6; lampI = 26 * Z * lerp(1, .35, sit) + 30 * fl;
    inside.position.set(x, y, zz); front.position.set(x, y, zz + .05); const f = sm((k - 1.85) / .35); inside.material.color.setScalar(1 - f); front.material.color.setScalar(f);
    const bye = 1 - sm((t - C.end + .6) / .6); inside.material.color.multiplyScalar(bye); front.material.color.multiplyScalar(bye); }
  const on = (a && t > .28) || (z && Z > 0); inside.visible = front.visible = on; if (on) { star(t, E, Z, fl); inside.scale.setScalar(w / 6); front.scale.setScalar(w / 6); }
  lamp.intensity = on ? lampI : 0; lamp.position.set(x, y, (inside.position.z || 0) + .7);
  R.render(scene, cam);
}
window.__hf = window.__hf || {}; window.__hf.buildReady = window.__hf.buildReady || {};
window.__hf.buildReady.glass = (async () => { for (const o of [bar, word, inside, front]) o.visible = true; await R.compileAsync(scene, cam); draw(2); draw(O + 2); const px = new Uint8Array(4), gl = R.getContext(); gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, px); draw(window.__filmT || 0); window.__glassReady = true; })();
window.addEventListener('hf-seek', e => { window.__filmT = e.detail.time; draw(e.detail.time); });
