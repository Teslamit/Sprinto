/* The product story and the booked-call moment, drawn with about 30,000 tiny lit dots on the graphics chip (WebGL, no
   library). One bright group is the same set of dots in every shape, so you follow the same companies through the story.
   Without WebGL the same shapes are drawn with 2,000 dots; with reduced motion they are still pictures. */
"use strict";

const STORY_STAGES = [
  { key: "found", title: "Find the companies worth your time", sub: "From your list, a CSV or funding news.", unit: (n) => `${plural(n, "company")} found` },
  { key: "fit", title: "Keep only the ones that fit", sub: "Each one is researched and scored against your ICP.", unit: (n) => `${n} fit your ICP` },
  { key: "email", title: "A first email from real signals", sub: "Written by the agent, sent only when you approve it.", unit: (n) => `${plural(n, "email")} written` },
  { key: "reply", title: "Replies sorted, answers drafted", sub: "The agent reads each reply and drafts your answer.", unit: (n) => `${plural(n, "prospect")} replied` },
  { key: "meet", title: "An intro call that follows your rules", sub: "30 minutes, weekdays 10:00 to 18:00 IST, never back to back.", unit: (n) => `${plural(n, "call")} booked` },
];
// Land on a 10-degree grid, 85N down to 85S, from 180W: enough to recognise the continents once the coast is roughened.
const LAND = ["............####....................", "......######.####.......######......", ".#########..##..#..###############..", "..#..#######.....#################.#", ".....######.......##############....", "......####.......##.#########..##...", ".......##.......########.##.###.....", "........##......#######..#.##.#.....", "..........###....######.....##......", "..........#####....###......#####...", "..........####.....####.......###...", "...........###.....##........#####..", "..........###................#.##...", "..........##.......................#", "...........#........................", "....................................", ".##############.####################", "####################################"];
const CITIES = [[37.8, -122.4], [34, -118], [47.6, -122.3], [39.7, -105], [30.3, -97.7], [41.9, -87.6], [40.7, -74], [43.7, -79.4], [33.7, -84.4], [19.4, -99], [-23.5, -46.6], [-34.6, -58.4], [51.5, -0.1], [48.9, 2.3], [52.5, 13.4], [59.3, 18], [40.4, -3.7], [45.5, 9.2], [52.2, 21], [32.1, 34.8], [25.2, 55.3], [6.5, 3.4], [-1.3, 36.8], [-33.9, 18.4], [19.1, 72.9], [13, 77.6], [28.6, 77.2], [17.4, 78.5], [22.6, 88.4], [1.35, 103.8], [13.8, 100.5], [-6.2, 106.8], [22.3, 114.2], [31.2, 121.5], [37.6, 127], [35.7, 139.7], [-33.9, 151.2], [-37.8, 145]];

// A shape is n points of [x, y, z, nx, ny, nz, tone]. Every twelfth one belongs to the bright group. -z faces you, y points down.
function dotShape(key, n) {
  const TAU = Math.PI * 2, R = Math.random, M = Math.ceil(n / 12), clamp = (v, a, b) => Math.max(a, Math.min(b, v));
  let q = Math.floor(R() * 1000); const r2 = () => { q++; return [(q * 0.7548776662) % 1, (q * 0.5698402910) % 1]; }; // evenly spread, never clumped
  const fill = (m, make) => { const out = []; for (let guard = 0; out.length < m && guard < m * 60; guard++) { const p = make(...r2()); if (p) out.push(p); } while (out.length < m) out.push(out[Math.floor(R() * out.length)]); return out; };
  const rrect = (px, py, w, h, r) => { const qx = Math.abs(px) - w / 2 + r, qy = Math.abs(py) - h / 2 + r, ox = Math.max(qx, 0), oy = Math.max(qy, 0), l = Math.hypot(ox, oy); // distance inside the edge, and the way out
    return [r - l - Math.min(Math.max(qx, qy), 0), ...(l ? [Math.sign(px) * ox / l, Math.sign(py) * oy / l] : qx > qy ? [Math.sign(px), 0] : [0, Math.sign(py)])]; };
  const slab = (m, cx, cy, w, h, r, z, bevel, tone, skip) => fill(m, (a, b) => { const x = (a - 0.5) * w, y = (b - 0.5) * h, [d, ex, ey] = rrect(x, y, w, h, r); if (d < 0 || skip?.(cx + x, cy + y)) return null;
    const t = d < bevel ? 1 - d / bevel : 0, c = Math.sqrt(1 - t * t * 0.96), v = tone(cx + x, cy + y); return v == null ? null : [cx + x, cy + y, z + bevel * (1 - c), ex * t, ey * t, -c, v]; });
  const dome = (m, cx, cy, z, r, tone = 0) => fill(m, (a, b) => { const u = Math.sqrt(a), th = b * TAU, x = Math.cos(th) * u, y = Math.sin(th) * u, c = Math.sqrt(1 - u * u * 0.98); return [cx + x * r, cy + y * r, z - c * r * 0.7, x, y, -c, tone]; });
  const ball = (m, cx, cy, r, tone = 0) => fill(m, (a, b) => { const c = 2 * a - 1, s = Math.sqrt(1 - c * c), th = b * TAU, x = Math.cos(th) * s, z = Math.sin(th) * s; return [cx + x * r, cy + c * r, z * r, x, c, z, tone]; });
  const near = (x, y, pts) => { let best = 9; for (let i = 1; i < pts.length; i++) { const [ax, ay] = pts[i - 1], [bx, by] = pts[i], dx = bx - ax, dy = by - ay, t = clamp(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy), 0, 1); best = Math.min(best, Math.hypot(x - ax - dx * t, y - ay - dy * t)); } return best; };
  const N = n - M; let body, hi, pose = { rx: -0.12, ry: 0.3 };
  if (key === "found") {
    const cell = (a, o) => (LAND[clamp(a, 0, 17)][(o + 36) % 36] === "#" ? 1 : 0); // blended between grid squares, so coasts curve
    const land = (lat, lon) => { const a = (90 - lat) / 10 - 0.5, o = (lon + 180) / 10 - 0.5, i = Math.floor(a), j = Math.floor(o), u = a - i, v = o - j;
      return (cell(i, j) * (1 - v) + cell(i, j + 1) * v) * (1 - u) + (cell(i + 1, j) * (1 - v) + cell(i + 1, j + 1) * v) * u + Math.sin(lon * 0.31 + lat * 0.23) * 0.05 + Math.sin(lon * 0.73 - lat * 0.57) * 0.05 > 0.47; };
    const at = (lat, lon, r) => { const a = lat * Math.PI / 180, o = (lon - 62) * Math.PI / 180, x = Math.cos(a) * Math.sin(o), y = -Math.sin(a), z = -Math.cos(a) * Math.cos(o); return [x * r, y * r, z * r, x, y, z]; };
    body = fill(N, (a, b) => { const lat = Math.asin(2 * a - 1) * 180 / Math.PI, lon = b * 360 - 180, on = land(lat, lon); return !on && R() > 0.1 ? null : [...at(lat, lon, 0.95), on ? 0.12 : -0.2]; });
    hi = Array.from({ length: M }, (_, i) => { const [la, lo] = CITIES[i % CITIES.length], u = Math.sqrt(R()) * 1.9, th = R() * TAU; return [...at(la + Math.sin(th) * u, lo + Math.cos(th) * u / Math.cos(la * Math.PI / 180), 0.985), 0]; });
    pose = { rx: 0.3, ry: 0, turn: -1.25 };
  } else if (key === "fit") {
    const prof = (t) => t < 0.72 ? [-0.55 + t * 1.0, 0.95 - t * 1.08] : [0.17 + (t - 0.72) * 1.35, 0.172 - (t - 0.72) * 0.12], wall = (inside) => (a, b) => { const t = Math.sqrt(1 - a) > 0.02 ? 1 - Math.sqrt(1 - a * 0.985) : 0, [y, r] = prof(t * 1.14 > 1 ? 1 : t * 1.14), th = b * TAU, s = inside ? -1 : 1, up = t * 1.14 < 0.72 ? 0.62 : 0.05, l = Math.hypot(1, up); if (inside && y > 0) return null;
      return [Math.cos(th) * r * (inside ? 0.96 : 1), y, Math.sin(th) * r * (inside ? 0.96 : 1), Math.cos(th) / l * s, up / l * s, Math.sin(th) / l * s, inside ? -0.22 : 0.02]; };
    body = [...fill(Math.round(N * 0.62), wall(false)), ...fill(Math.round(N * 0.2), wall(true)), ...fill(Math.round(N * 0.08), (a, b) => { const th = a * TAU, v = b * TAU; return [Math.cos(th) * (0.95 + 0.022 * Math.cos(v)), -0.55 + 0.022 * Math.sin(v), Math.sin(th) * (0.95 + 0.022 * Math.cos(v)), Math.cos(th) * Math.cos(v), Math.sin(v), Math.sin(th) * Math.cos(v), 0.3]; })];
    body = body.concat(fill(N - body.length, (a, b) => { const th = a * TAU, h = b * b, u = Math.sqrt(R()) * (0.8 - h * 0.3) * (0.75 + R() * 0.3); return [Math.cos(th) * u, -0.6 - h * 0.5, Math.sin(th) * u * 0.8, 0, 0, 0, 0.3 - h * 0.2]; })); // everything found, falling in
    hi = [...ball(Math.round(M * 0.68), 0, 0.9, 0.13), ...ball(Math.round(M * 0.22), 0, 0.685, 0.07), ...ball(M - Math.round(M * 0.68) - Math.round(M * 0.22), 0, 0.565, 0.042)]; pose = { rx: 0.34, ry: 0 };
  } else if (key === "email") {
    const w = 1.76, h = 1.16, tip = 0.1, fl = (x) => -h / 2 + 0.02 + (tip + h / 2) * (1 - Math.abs(x) / (w / 2)); // the flap's edge
    const tone = (x, y) => { const e = y - fl(x); if (e > 0 && e < 0.07) return -0.52 + e * 5; if (e <= 0) return null; const crease = Math.abs(y - (h / 2 - (h / 2 - tip) * (1 - Math.abs(x) / (w / 2)) * 1.02)); return crease < 0.013 ? -0.4 : y > h / 2 - (h / 2 - tip) * (1 - Math.abs(x) / (w / 2)) ? 0.02 : -0.13; };
    const inSeal = (x, y) => Math.hypot(x, y - tip) < 0.155;
    body = [...slab(Math.round(N * 0.6), 0, 0, w, h, 0.07, -0.06, 0.05, tone, inSeal)];
    body = body.concat(fill(N - body.length, (a, b) => { const x = (a - 0.5) * (w - 0.04), y = -h / 2 + b * (tip + h / 2), e = fl(x) - y; if (e < 0 || inSeal(x, y)) return null; const l = e < 0.03 ? 0.32 : 0.14; return [x, y, -0.1 - (y + h / 2) * 0.05, 0, -0.42, -0.9, l]; }));
    hi = fill(M, (a, b) => { const u = Math.sqrt(a), th = b * TAU, x = Math.cos(th) * u, y = Math.sin(th) * u; if (near(x, y, [[-0.42, 0.02], [-0.1, 0.34], [0.46, -0.32]]) < 0.085) return null; return [x * 0.165, tip + y * 0.165, -0.2 - Math.sqrt(1 - u * u * 0.9) * 0.05, x * 0.7, y * 0.7, -0.7, 0]; });
  } else if (key === "reply") {
    const F = { x: -0.12, y: 0.06, w: 1.62, h: 0.98, r: 0.3 }, inF = (x, y, g) => rrect(x - F.x, y - F.y, F.w + g, F.h + g, F.r + g / 2)[0] >= 0, tail = (x, y) => y > 0.5 && y < 0.95 && x > -0.66 && x < -0.66 + (0.95 - y) * 0.92;
    body = [...slab(Math.round(N * 0.7), F.x, F.y, F.w, F.h, F.r, -0.18, 0.2, () => 0.02), ...fill(Math.round(N * 0.07), (a, b) => { const x = -0.7 + a * 0.5, y = 0.5 + b * 0.46; return tail(x, y) ? [x, y, -0.02, -0.25, 0.3, -0.9, -0.05] : null; })];
    body = body.concat(slab(N - body.length, 0.55, -0.5, 1.0, 0.72, 0.24, 0.16, 0.14, () => -0.3, (x, y) => inF(x, y, 0.09)));
    hi = [-0.52, -0.12, 0.28].flatMap((x, i) => dome(i < 2 ? Math.floor(M / 3) : M - 2 * Math.floor(M / 3), x, 0.06, -0.19, 0.125));
  } else {
    const w = 1.56, h = 1.5, cy = 0.06, top = cy - h / 2, cw = 0.262, X = (i) => (i - 2) * cw, Y = (j) => top + 0.55 + j * cw, on = [3, 1], sq = 0.095;
    const tone = (x, y) => { if (y < top + 0.33) return y > top + 0.315 ? -0.6 : -0.3; for (let i = 0; i < 5; i++) for (let j = 0; j < 4; j++) if ((i !== on[0] || j !== on[1]) && Math.abs(x - X(i)) < sq * 0.78 && Math.abs(y - Y(j)) < sq * 0.78) return -0.36; return 0.16; };
    const cell = (x, y) => Math.abs(x - X(on[0])) < sq * 1.2 && Math.abs(y - Y(on[1])) < sq * 1.2;
    body = [...slab(Math.round(N * 0.93), 0, cy, w, h, 0.13, -0.08, 0.06, tone, cell)];
    body = body.concat([-0.42, 0.42].flatMap((x, i) => fill(i ? N - Math.round(N * 0.93) - Math.floor(N * 0.035) : Math.floor(N * 0.035), (a, b) => { const th = a * TAU; return [x + Math.cos(th) * 0.045, top - 0.12 + b * 0.27, -0.12 + Math.sin(th) * 0.045, Math.cos(th), 0, Math.sin(th), 0.28]; })));
    hi = fill(M, (a, b) => { const x = (a - 0.5) * sq * 2.7, y = (b - 0.5) * sq * 2.7, d = rrect(x, y, sq * 2.7, sq * 2.7, 0.045)[0]; if (d < 0 || near(x, y, [[-0.062, 0.006], [-0.018, 0.052], [0.068, -0.046]]) < 0.0165) return null; return [X(on[0]) + x, Y(on[1]) + y, -0.17, 0, 0, -1, 0]; });
  }
  while (body.length < N) body.push(body[Math.floor(R() * body.length)].slice()); body.length = N;
  for (let i = 0; i < N; i++) if (R() < 0.03) { const p = body[i], d = 0.015 + R() * 0.055, th = R() * TAU; body[i] = [p[0] + Math.cos(th) * d, p[1] + Math.sin(th) * d, p[2] - R() * 0.05, 0, 0, 0, p[6]]; } // a few strays, so the edge is not cut out
  const order = (a, b) => Math.round(a[0] * 12) - Math.round(b[0] * 12) || a[1] - b[1]; body.sort(order); hi.sort(order); // so dots travel to a similar place in the next shape
  return { body, hi, ...pose };
}
const DOT_CACHE = new Map(), DOT_PERM = new Map();
function dotCloud(key, n) { // interleaved for the graphics chip, in an order where any first half is still the whole shape
  const id = `${key}${n}`; if (DOT_CACHE.has(id)) return DOT_CACHE.get(id);
  const s = dotShape(key, n), out = new Float32Array(n * 7), perm = (m) => { if (!DOT_PERM.has(m)) { const p = Array.from({ length: m }, (_, i) => i); for (let i = m - 1; i > 0; i--) { const j = Math.floor(Math.random() * (i + 1)); [p[i], p[j]] = [p[j], p[i]]; } DOT_PERM.set(m, p); } return DOT_PERM.get(m); };
  const pb = perm(s.body.length), ph = perm(s.hi.length); let b = 0, h = 0;
  for (let i = 0; i < n; i++) out.set(i % 12 === 0 ? s.hi[ph[h++]] : s.body[pb[b++]], i * 7);
  const c = { data: out, rx: s.rx, ry: s.ry, turn: s.turn || 0 }; DOT_CACHE.set(id, c); return c;
}

const DOT_VS = `attribute vec3 a0,b0,a1,b1; attribute vec2 tone; attribute vec4 sd; uniform float T,px,S,F,moment; uniform vec2 view; uniform vec4 rot; uniform vec3 cD,cM,cL,cH; varying vec4 col;
vec3 turn(vec3 p){ float x=p.x*rot.x+p.z*rot.y, z=-p.x*rot.y+p.z*rot.x; return vec3(x, p.y*rot.z-z*rot.w, p.y*rot.w+z*rot.z); }
void main(){ float t=clamp((T-sd.x)/(1.-.34),0.,1.), e=t<.5?4.*t*t*t:1.-pow(-2.*t+2.,3.)/2., mid=sin(3.14159*e); vec3 p=mix(a0,a1,e);
  float hi=sd.w; vec3 away=vec3(cos(sd.y*6.283+p.y*2.),sin(sd.z*6.283+p.x*2.)*.7,sin(sd.y*12.)); p+=away*mid*(hi>.5?.03:(moment>.5?.05:.3))*(.4+sd.z); if(hi>.5) p.y-=mid*.16;
  vec3 q=turn(p), nn=mix(b0,b1,smoothstep(.55,1.,e)); float lit=length(nn); vec3 m=turn(nn); float face=-m.z, flat_=step(lit,.4);
  float diff=max(dot(m,normalize(vec3(-.5,-.62,-.6))),0.), tn=mix(tone.x,tone.y,e), v=mix(.1+diff*.78+tn-(q.x+q.y)*.09, .5+tn, flat_)+(sd.y-.5)*.16; v=clamp(v,0.,1.);
  vec3 c=v<.5?mix(cD,cM,v*2.):mix(cM,cL,v*2.-1.); if(hi>.5) c=mix(cH,cL,(1.-clamp(diff*1.5,0.,1.))*.28*(1.-flat_));
  float k=F/(F+q.z), vis=mix(smoothstep(-.02,.12,face),1.,max(flat_,mid)); col=vec4(c,vis*(flat_>.5&&hi<.5?.75:1.));
  gl_Position=vec4(q.x*S*k/view.x*2., -q.y*S*k/view.y*2., q.z*.3, 1.); gl_PointSize=vis<.02?0.:(1.05+sd.z*.45)*px*k*(hi>.5?1.2:1.); }`;
const DOT_FS = `precision mediump float; varying vec4 col; void main(){ float d=length(gl_PointCoord-.5); float a=col.a*(1.-smoothstep(.36,.5,d)); if(a<.04) discard; gl_FragColor=vec4(col.rgb*a,a); }`;
const DOT_COLORS = { light: ["#0e1b33", "#4f95dc", "#86b9e8", "#0b2a57"], dark: ["#2b5fa8", "#8ec5ff", "#d6eaff", "#ffffff"] }; // shadow, middle, light, the bright group

// One canvas of dots. show(key) pours the first shape in and morphs every later one; it sways a few seconds, then holds still.
function dotStage(cv, { n = 0, moment = false } = {}) {
  const phone = matchMedia("(max-width: 760px)").matches, F = 3.4, DUR = 1400, dpr = Math.min(2, window.devicePixelRatio || 1); let N = n || (phone ? 12000 : 30000);
  const hex = (h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16) / 255), pal = () => DOT_COLORS[document.documentElement.dataset.theme === "dark" ? "dark" : "light"];
  let gl = null; try { gl = cv.getContext("webgl", { antialias: false, alpha: true, premultipliedAlpha: true }); } catch { /* drawn in 2D below */ }
  let prog = null, U = {}, bufs = null, g2 = null;
  if (gl) { const sh = (type, src) => { const s = gl.createShader(type); gl.shaderSource(s, src); gl.compileShader(s); return s; }; prog = gl.createProgram(); gl.attachShader(prog, sh(gl.VERTEX_SHADER, DOT_VS)); gl.attachShader(prog, sh(gl.FRAGMENT_SHADER, DOT_FS)); gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) { console.warn("Particles: drawing in 2D.", gl.getProgramInfoLog(prog)); gl = null; const c2 = cv.cloneNode(false); cv.replaceWith(c2); cv = c2; } }
  if (gl) { gl.useProgram(prog); for (const u of ["T", "px", "S", "F", "moment", "view", "rot", "cD", "cM", "cL", "cH"]) U[u] = gl.getUniformLocation(prog, u); bufs = { a: gl.createBuffer(), b: gl.createBuffer(), s: gl.createBuffer() }; gl.enable(gl.BLEND); gl.blendFunc(gl.ONE, gl.ONE_MINUS_SRC_ALPHA); gl.enable(gl.DEPTH_TEST); gl.depthFunc(gl.LEQUAL); }
  else { g2 = cv.getContext("2d"); N = 2004; }
  const seeds = new Float32Array(N * 4); let from = new Float32Array(N * 7), to = null, cloud = null, t0 = 0, T = 0, raf = 0, dead = false, paused = false, visible = true, W = 0, H = 0, half = false, frames = 0, spent = 0, last = 0, clock = 0;
  for (let i = 0; i < N; i++) seeds.set([0, Math.random(), Math.random(), i % 12 === 0 ? 1 : 0], i * 4);
  const up = (buf, data, attrs, stride) => { gl.bindBuffer(gl.ARRAY_BUFFER, buf); gl.bufferData(gl.ARRAY_BUFFER, data, gl.DYNAMIC_DRAW); for (const [name, size, off] of attrs) { const l = gl.getAttribLocation(prog, name); if (l < 0) continue; gl.enableVertexAttribArray(l); gl.vertexAttribPointer(l, size, gl.FLOAT, false, stride * 4, off * 4); } };
  const size = () => { const r = cv.getBoundingClientRect(); W = Math.max(80, r.width); H = Math.max(80, r.height); cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr); gl?.viewport(0, 0, cv.width, cv.height); };
  const pose = () => { const s = clock / 1000, ease = Math.exp(-Math.max(0, s - 0.8) / 1.5), fade = Math.max(0, 1 - s / 6); return [cloud.rx + (reducedMotion() ? 0 : Math.sin(s * 1.1) * 0.05 * fade), cloud.ry + (reducedMotion() ? 0 : cloud.turn * Math.min(1, ease) + (cloud.turn ? 0 : Math.sin(s * 0.95) * 0.2 * fade))]; };
  const draw = () => {
    const [rx, ry] = pose(), S = Math.min(W * 0.4, H * 0.41), c = pal();
    if (gl) { gl.clearColor(0, 0, 0, 0); gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT); gl.uniform1f(U.T, T * 1.0); gl.uniform1f(U.px, dpr * (half ? 1.5 : 1.12) * Math.max(0.85, Math.min(1.35, S / 150))); gl.uniform1f(U.S, S); gl.uniform1f(U.F, F); gl.uniform1f(U.moment, moment ? 1 : 0); gl.uniform2f(U.view, W, H); gl.uniform4f(U.rot, Math.cos(ry), Math.sin(ry), Math.cos(rx), Math.sin(rx));
      ["cD", "cM", "cL", "cH"].forEach((k, i) => gl.uniform3fv(U[k], hex(c[i]))); gl.drawArrays(gl.POINTS, 0, half ? N >> 1 : N); return; }
    g2.setTransform(dpr, 0, 0, dpr, 0, 0); g2.clearRect(0, 0, W, H); const pts = [];
    for (let i = 0; i < N; i++) { const o = i * 7, t = Math.max(0, Math.min(1, (T - seeds[i * 4]) / 0.66)), e = t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2, v = (k) => from[o + k] + (to[o + k] - from[o + k]) * e, x = v(0), y = v(1), z = v(2), cy = Math.cos(ry), sy = Math.sin(ry), cx = Math.cos(rx), sx = Math.sin(rx), rot = (a, b, d) => { const zz = -a * sy + d * cy; return [a * cy + d * sy, b * cx - zz * sx, b * sx + zz * cx]; };
      const q = rot(x, y, z), m = rot(v(3), v(4), v(5)), fl = Math.hypot(...m) < 0.4; if (!fl && m[2] > 0 && e === 1) continue; const lum = fl ? 0.5 + v(6) : 0.1 + Math.max(0, m[0] * -0.5 + m[1] * -0.62 + m[2] * -0.6) * 0.78 + v(6); pts.push([q[2], q[0], q[1], seeds[i * 4 + 3] ? c[3] : lum < 0.3 ? c[0] : lum < 0.6 ? c[1] : c[2]]); }
    pts.sort((a, b) => b[0] - a[0]); for (const [z, x, y, col] of pts) { const k = F / (F + z); g2.fillStyle = col; g2.beginPath(); g2.arc(W / 2 + x * S * k, H / 2 + y * S * k, 1.7 * k, 0, 7); g2.fill(); }
  };
  const frame = (now) => { raf = 0; if (dead || !cv.isConnected) return; const dt = last ? now - last : 16; last = now; clock += dt; T = Math.min(1, clock / DUR);
    if (gl && !half && frames < 45) { if (frames++ > 5) spent += dt; if (frames === 45 && spent / 39 > 26) half = true; } // too slow here: half the dots, a little larger
    draw(); if (clock < 7000 && !paused && visible && !document.hidden) raf = requestAnimationFrame(frame); else last = 0; };
  const kick = () => { if (!raf && !dead && cloud) { last = 0; raf = requestAnimationFrame(frame); } };
  const io = new IntersectionObserver((en) => { visible = en.some((x) => x.isIntersecting); if (visible && clock < 7000) kick(); }); io.observe(cv);
  const mo = new MutationObserver(() => { if (cloud) draw(); }); mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
  const onSize = () => { if (!cv.isConnected) return stop(); if (cloud) { size(); draw(); } }; addEventListener("resize", onSize); const onVis = () => { if (!document.hidden && clock < 7000) kick(); }; document.addEventListener("visibilitychange", onVis);
  const stop = () => { dead = true; cancelAnimationFrame(raf); io.disconnect(); mo.disconnect(); removeEventListener("resize", onSize); document.removeEventListener("visibilitychange", onVis); gl?.getExtension("WEBGL_lose_context")?.loseContext(); };
  return { stop, prepare(key) { setTimeout(() => { if (!dead) dotCloud(key, N); }, 1700); }, pause(on) { paused = on; if (!on) kick(); }, settled: () => clock >= DUR,
    show(key, instant = false) { const first = !cloud; cloud = dotCloud(key, N); const next = cloud.data;
      for (let i = 0; i < N; i++) { const o = i * 7;
        if (first) { from.set([next[o] + (Math.random() - 0.5) * 0.35, -1.9 - Math.random() * 0.9, next[o + 2] + (Math.random() - 0.5) * 0.3, 0, 0, 0, next[o + 6]], o); seeds[i * 4] = Math.max(0, Math.min(0.34, (1 - (next[o + 1] + 1) / 2) * 0.24 + Math.random() * 0.1)); } // poured in: the bottom fills first
        else { const t = Math.max(0, Math.min(1, (T - seeds[i * 4]) / 0.66)), e = t < 0.5 ? 4 * t ** 3 : 1 - (2 - 2 * t) ** 3 / 2; for (let k = 0; k < 7; k++) from[o + k] += (to[o + k] - from[o + k]) * e; seeds[i * 4] = ((next[o] + 1) / 2) * 0.2 + Math.random() * 0.12; } }
      to = next; if (gl) { up(bufs.a, from, [["a0", 3, 0], ["b0", 3, 3]], 7); const tones = new Float32Array(N * 2); for (let i = 0; i < N; i++) { tones[i * 2] = from[i * 7 + 6]; tones[i * 2 + 1] = to[i * 7 + 6]; } up(bufs.b, to, [["a1", 3, 0], ["b1", 3, 3]], 7); up(bufs.s, seeds, [["sd", 4, 0]], 4); bufs.t = bufs.t || gl.createBuffer(); up(bufs.t, tones, [["tone", 2, 0]], 2); }
      size(); const quiet = instant || reducedMotion(); clock = quiet ? (reducedMotion() ? 7000 : DUR) : 0; T = quiet ? 1 : 0; draw(); if (clock < 7000) kick(); } };
}

// ------------------------------------------------------------------ "How Sprinto works", in five steps
function mountStory(host, counts, { example = false } = {}) {
  if (!host) return;
  host.innerHTML = `<div class="story-stage"><canvas class="story-cv" aria-hidden="true"></canvas><div class="story-text" aria-live="polite"><span class="story-k"></span><h3 class="story-h"></h3><p class="story-p"></p><b class="story-n"></b>${example ? '<small class="story-ex">Example numbers</small>' : ""}</div></div>
    <div class="story-ctl"><div class="story-dots" role="tablist" aria-label="Steps">${STORY_STAGES.map((st, i) => `<button type="button" role="tab" data-st="${i}" aria-label="${i + 1}. ${esc(st.title)}"><i></i></button>`).join("")}</div><button class="btn sm ghost" type="button" data-play></button></div>`;
  const text = $(".story-text", host), play = $("[data-play]", host), END = STORY_STAGES.length - 1, st = dotStage($(".story-cv", host)); let at = -1, timer = 0, auto = false;
  const label = () => { play.textContent = auto ? "Pause" : at >= END ? "Play again" : "Play"; };
  const go = (i, quick) => { at = i; const s = STORY_STAGES[i], n = counts[s.key] ?? 0; text.classList.remove("in"); void text.offsetWidth; $(".story-k", text).textContent = `Step ${i + 1} of ${END + 1}`; $(".story-h", text).textContent = s.title; $(".story-p", text).textContent = s.sub; $(".story-n", text).textContent = s.unit(n); text.classList.add("in");
    $$("[data-st]", host).forEach((b, j) => { b.classList.toggle("on", j === i); b.classList.toggle("done", j < i); b.setAttribute("aria-selected", j === i); }); st.show(s.key, quick); if (i < END) st.prepare(STORY_STAGES[i + 1].key); label(); };
  const run = () => { clearTimeout(timer); auto = !reducedMotion(); st.pause(false); const step = () => { if (!host.isConnected) return st.stop(); if (!auto) return; if (at < END) { go(at + 1); timer = setTimeout(step, 3800); } else { auto = false; label(); } }; if (auto) step(); else go(at < 0 || at >= END ? 0 : at + 1, true); };
  play.onclick = () => { if (auto) { auto = false; clearTimeout(timer); st.pause(true); label(); } else { if (at >= END) at = -1; run(); } };
  $$("[data-st]", host).forEach((b) => b.onclick = () => { auto = false; clearTimeout(timer); st.pause(false); go(+b.dataset.st); });
  let begun = false; const io = new IntersectionObserver((en) => { if (!begun && en.some((x) => x.isIntersecting)) { begun = true; io.disconnect(); run(); } }, { threshold: 0.25 }); io.observe(host);
  return { replay() { at = -1; run(); }, stop() { clearTimeout(timer); st.stop(); }, go };
}
