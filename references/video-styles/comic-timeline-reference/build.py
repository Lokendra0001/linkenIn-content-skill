"""Builds the post-quantum video in the Comic Timeline style (references/video-styles/comic-timeline.md), 4:5.
Palette preset: Ocean / tech. One canvas, one deterministic render(t) driven by the paused GSAP timeline."""
import sys, pathlib

W = pathlib.Path(sys.argv[1])
CAPS = (W / "caps.json").read_text()
SFX = [("whoosh-short", .05, .5), ("ping", 7.6, .5), ("impact-bass-1", 9.0, .55), ("pop", 1.2, .35),
       ("whoosh-short", 11.25, .5), ("whoosh-short", 11.7, .45), ("ping", 11.0, .45), ("whoosh-short", 15.5, .4), ("whoosh-short", 16.05, .4), ("whoosh-short", 16.6, .4),
       ("whoosh-short", 21.25, .5), ("whoosh-short", 21.7, .45), ("whoosh-short", 23.3, .35), ("whoosh-short", 23.8, .35), ("whoosh-short", 24.3, .35), ("click", 25.5, .4),
       ("ping", 30.0, .45), ("whoosh-short", 30.25, .5), ("whoosh-short", 31.6, .4), ("whoosh-short", 32.15, .4), ("whoosh-short", 32.7, .4), ("impact-bass-1", 34.6, .55), ("pop", 37.5, .4),
       ("ping", 40.0, .45), ("sparkle", 40.3, .5), ("whoosh-short", 42.0, .4), ("whoosh-short", 43.5, .4), ("whoosh-short", 45.0, .4),
       ("riser", 45.3, .35), ("impact-bass-2", 46.6, .45), ("pop", 46.7, .4), ("sparkle", 46.8, .45)]

html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1350">
<title>Post-quantum: 2029 to 2027 (comic timeline)</title>
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
<style>
@font-face{{font-family:"Luckiest Guy";src:url(assets/fonts/LuckiestGuy-Regular.ttf) format("truetype")}}
@font-face{{font-family:"Permanent Marker";src:url(assets/fonts/PermanentMarker-Regular.ttf) format("truetype")}}
#root{{position:relative;width:1080px;height:1350px;overflow:hidden;background:#EEF6F8}}
#cv{{position:absolute;inset:0;width:1080px;height:1350px}}
.fontwarm{{position:absolute;left:-999px;font:20px "Luckiest Guy"}}.fontwarm b{{font:20px "Permanent Marker"}}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="53.0" data-width="1080" data-height="1350">
<canvas id="cv" class="clip" width="1080" height="1350" data-start="0" data-duration="49" data-track-index="2"></canvas>
<div class="fontwarm">A<b>A</b></div>
<div id="end-card-host" data-composition-id="end-card" data-composition-src="compositions/end-card.html" data-start="49.0" data-duration="4.0" data-track-index="9" data-width="1080" data-height="1350"></div>
<audio id="music" src="assets/audio/music.wav" data-start="0" data-duration="53.0" data-volume="0.13"></audio>
<audio id="voice" src="assets/audio/voice.wav" data-start="0" data-duration="49.0" data-volume="1"></audio>
{"".join(f'<audio id="fx{i}" src="assets/sfx/{f}.mp3" data-start="{t}" data-duration="0.6" data-volume="{v}"></audio>' for i, (f, t, v) in enumerate(SFX))}
<audio id="ec-click" src="assets/sfx/click.mp3" data-start="51.05" data-duration="0.4" data-volume="0.8"></audio>
</div>
<script>
const P = {{paper:"#EEF6F8", ink:"#0E1A24", shadow:"#13324A", h1:"#00A6FB", h2:"#FF6B35", h3:"#7BD389", dark:"#0B2545", bright:"#48CAE4", bright2:"#5FD3EA",
  earth:"#6C757D", acc:["#FFD23F", "#EE4266", "#3BCEAC", "#A06CD5"], cap:"#FFFFFF"}};
const CAPS = {CAPS};
const SC = [[0, 11], [11, 10], [21, 9], [30, 10], [40, 9]];
const cv = document.getElementById("cv"), c = cv.getContext("2d");
// ---------- deterministic helpers
const hash = (a, b) => {{ let n = (a * 374761393 + b * 668265263) | 0; n = Math.imul(n ^ (n >>> 13), 1274126177); return ((n ^ (n >>> 16)) >>> 0) / 4294967295; }};
let G = 0;                                   // boil frame group (8 per second)
const jit = (k, amp = 2) => (hash(k, G) - .5) * 2 * amp;
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const pr = (t, s, d) => clamp((t - s) / d);
const back = (p, s = 1.9) => p <= 0 ? 0 : p >= 1 ? 1 : 1 + (s + 1) * Math.pow(p - 1, 3) + s * Math.pow(p - 1, 2);
const sine = (p) => .5 - Math.cos(Math.PI * clamp(p)) / 2;
function boilPath(pts, closed, seed, amp = 2) {{
  const q = pts.map(([x, y], i) => [x + jit(seed * 97 + i * 2, amp), y + jit(seed * 97 + i * 2 + 1, amp)]);
  c.beginPath();
  if (closed) {{ const m = (a, b) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2]; let s = m(q[q.length - 1], q[0]); c.moveTo(...s);
    q.forEach((p, i) => {{ const e = m(p, q[(i + 1) % q.length]); c.quadraticCurveTo(p[0], p[1], e[0], e[1]); }}); c.closePath(); }}
  else {{ c.moveTo(...q[0]); for (let i = 1; i < q.length - 1; i++) {{ const e = [(q[i][0] + q[i + 1][0]) / 2, (q[i][1] + q[i + 1][1]) / 2]; c.quadraticCurveTo(q[i][0], q[i][1], e[0], e[1]); }} c.lineTo(...q[q.length - 1]); }}
}}
function rrPts(x, y, w, h, r) {{ const p = [], n = 5;
  [[x + w - r, y + r, -Math.PI / 2], [x + w - r, y + h - r, 0], [x + r, y + h - r, Math.PI / 2], [x + r, y + r, Math.PI]].forEach(([cx, cy, a0]) => {{
    for (let i = 0; i <= n; i++) {{ const a = a0 + i / n * Math.PI / 2; p.push([cx + r * Math.cos(a), cy + r * Math.sin(a)]); }} }});
  const mid = []; for (let i = 0; i < p.length; i++) {{ mid.push(p[i]); const q = p[(i + 1) % p.length], d = Math.hypot(q[0] - p[i][0], q[1] - p[i][1]);
    for (let k = 1; k < d / 60; k++) mid.push([p[i][0] + (q[0] - p[i][0]) * k / Math.ceil(d / 60), p[i][1] + (q[1] - p[i][1]) * k / Math.ceil(d / 60)]); }} return mid; }}
const circPts = (cx, cy, r, n = 16) => Array.from({{length: n}}, (_, i) => [cx + r * Math.cos(i / n * 2 * Math.PI), cy + r * Math.sin(i / n * 2 * Math.PI)]);
function shape(pts, fill, seed, lw = 8, stroke = P.ink, amp = 2, closed = true) {{ boilPath(pts, closed, seed, amp); if (fill) {{ c.fillStyle = fill; c.fill(); }}
  if (lw) {{ c.lineWidth = lw; c.strokeStyle = stroke; c.lineJoin = c.lineCap = "round"; c.stroke(); }} }}
const box = (x, y, w, h, r, fill, seed, lw = 8) => shape(rrPts(x, y, w, h, r), fill, seed, lw);
function hardBox(x, y, w, h, r, fill, seed, lw = 7, off = 10) {{ shape(rrPts(x + off, y + off, w, h, r), P.shadow, seed + 500, 0); box(x, y, w, h, r, fill, seed, lw); }}
function withT(x, y, rot, sc, fn) {{ c.save(); c.translate(x, y); c.rotate(rot); c.scale(sc, sc); fn(); c.restore(); }}
// ---------- type
function headline(txt, x, y, size, col, tilt, sc, align = "center") {{
  if (sc <= 0.001) return;
  withT(x, y, tilt, sc, () => {{
    c.font = `${{size}}px "Luckiest Guy"`; c.textAlign = align; c.textBaseline = "middle"; c.lineJoin = "round";
    const off = size * .07; c.fillStyle = P.shadow; c.strokeStyle = P.shadow; c.lineWidth = size * .3;
    c.strokeText(txt, off, off); c.fillText(txt, off, off);
    c.strokeStyle = P.ink; c.lineWidth = size * .3; c.strokeText(txt, 0, 0);
    c.fillStyle = col; c.fillText(txt, 0, 0);
    c.save(); c.beginPath(); c.rect(-2000, -size * .5, 4000, size * .3); c.clip(); c.fillStyle = "rgba(255,255,255,.35)"; c.fillText(txt, 0, 0); c.restore();
  }});
}}
function tag(txt, x, y, size, col, tilt = 0, sc = 1) {{ withT(x, y, tilt, sc, () => {{ c.font = `${{size}}px "Luckiest Guy"`; c.textAlign = "center"; c.textBaseline = "middle";
  c.lineJoin = "round"; c.lineWidth = size * .22; c.strokeStyle = P.ink; c.strokeText(txt, 0, 0); c.fillStyle = col; c.fillText(txt, 0, 0); }}); }}
function stamp(t0, t, x, y, big, small, col = P.h1) {{
  const p = pr(t, t0, .35); if (p <= 0) return; const sc = 2.4 - 1.4 * sine(p), sh = p < 1 ? 0 : Math.max(0, 1 - (t - t0 - .35) / .3) * 10 * Math.sin((t - t0) * 70);
  withT(x + sh, y, -.17, sc, () => {{ c.globalAlpha = Math.min(1, p * 2);
    box(-250, -95, 500, 190, 26, "rgba(238,246,248,.85)", 901, 0); box(-250, -95, 500, 190, 26, null, 902, 9); c.strokeStyle = col; c.lineWidth = 9; box(-230, -75, 460, 150, 18, null, 903, 0);
    shape(rrPts(-250, -95, 500, 190, 26), null, 904, 9, col); shape(rrPts(-228, -73, 456, 146, 18), null, 905, 5, col);
    c.font = '64px "Luckiest Guy"'; c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = col; c.fillText(big, 0, -14);
    c.font = '30px "Luckiest Guy"'; c.fillText(small, 0, 44); c.globalAlpha = 1; }});
}}
// ---------- backgrounds
function halftone(x, y, w, h, col) {{ c.fillStyle = col; for (let i = 0; i < w; i += 22) for (let j = 0; j < h; j += 22) {{ const r = 5 * (1 - Math.hypot(i - w / 2, j - h / 2) / (Math.max(w, h) * .6)); if (r > .5) {{ c.beginPath(); c.arc(x + i + (j / 22 % 2) * 11, y + j, r, 0, 7); c.fill(); }} }} }}
function sunburst(t) {{ c.fillStyle = P.bright; c.fillRect(0, 0, 1080, 1350); c.save(); c.translate(540, 700); c.rotate(t * .12); c.fillStyle = P.bright2;
  for (let i = 0; i < 18; i++) {{ c.beginPath(); c.moveTo(0, 0); c.arc(0, 0, 1600, i * Math.PI / 9, i * Math.PI / 9 + Math.PI / 18); c.closePath(); c.fill(); }} c.restore(); }}
function grain(fr) {{ c.fillStyle = "rgba(14,26,36,.05)"; for (let i = 0; i < 900; i++) c.fillRect(hash(i, fr) * 1080, hash(i + 7, fr) * 1350, 2, 2); }}
function stars(t, n, area) {{ for (let i = 0; i < n; i++) {{ const x = hash(i, 3) * 1080, y = area[0] + hash(i, 4) * (area[1] - area[0]), tw = .5 + .5 * Math.sin(t * 3 + i * 1.7);
  c.fillStyle = `rgba(255,236,160,${{.35 + .65 * tw}})`; const r = 3 + 4 * tw; c.beginPath(); for (let k = 0; k < 8; k++) {{ const a = k * Math.PI / 4, rr = k % 2 ? r * .4 : r * 1.6; c.lineTo(x + rr * Math.cos(a), y + rr * Math.sin(a)); }} c.fill(); }} }}
function confetti(t, n) {{ for (let i = 0; i < n; i++) {{ const sp = 80 + hash(i, 9) * 120, x = hash(i, 1) * 1080 + Math.sin(t * 1.5 + i) * 30, y = ((hash(i, 2) * 1500 + t * sp) % 1500) - 100;
  withT(x, y, t * 3 + i, 1, () => {{ c.fillStyle = [...P.acc, P.h1, P.h2][i % 6]; c.fillRect(-9, -5, 18, 10); }}); }} }}
// ---------- the fixed timeline bar
const YRS = ["'24", "'25", "'26", "'27", "'28", "'29"], YX = (i) => 140 + i * 160;
function activeYear(t) {{ // the chip icon hops at each cut; scene 1 hops 2029 -> 2027 with the voice
  if (t < 7.7) return [5, 5, 0]; if (t < 11) return [5, 3, pr(t, 7.7, .6)]; if (t < 30) return [3, 2, pr(t, 11, .6)];
  if (t < 40) return [2, 0, pr(t, 30, .6)]; return [0, 3, pr(t, 40, .6)]; }}
function timeline(t, dark) {{
  hardBox(40, 28, 1000, 104, 50, dark ? "#16305A" : P.cap, 11, 6, 7);
  boilPath([[100, 80], [980, 80]], false, 12, 1.5); c.lineWidth = 5; c.strokeStyle = dark ? "#9FB4D0" : P.ink; c.stroke();
  const [from, to, p] = activeYear(t), cur = p >= 1 ? to : (p > .5 ? to : from);
  YRS.forEach((y, i) => {{ const on = i === cur; shape(circPts(YX(i), 80, on ? 15 : 10, 10), on ? P.h1 : (dark ? "#16305A" : P.cap), 20 + i, 5, dark ? "#9FB4D0" : P.ink, 1.2);
    c.font = '30px "Luckiest Guy"'; c.textAlign = "center"; c.fillStyle = on ? P.h1 : (dark ? "#D7E3F2" : P.ink); c.fillText(i === 2 ? "NOW" : y, YX(i), 124 - 4); }});
  const x = YX(from) + (YX(to) - YX(from)) * back(p, 1.6), hop = Math.sin(Math.PI * clamp(p)) * 46;
  withT(x, 48 - hop, 0, 1, () => {{ hardBox(-24, -24, 48, 48, 10, P.h2, 30, 5, 4); c.strokeStyle = P.ink; c.lineWidth = 4;
    for (let k = -1; k <= 1; k++) {{ c.beginPath(); c.moveTo(k * 12, -24); c.lineTo(k * 12, -34); c.moveTo(k * 12, 24); c.lineTo(k * 12, 34); c.stroke(); }}
    c.fillStyle = P.ink; c.font = '22px "Luckiest Guy"'; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText("Q", 0, 2); }});
}}
// ---------- caption box (Permanent Marker, the spoken words)
function caption(t) {{
  const k = CAPS.findIndex((q) => t >= q.start && t < q.end + .05); if (k < 0) return; const q = CAPS[k], p = back(pr(t, q.start, .25));
  c.font = '46px "Permanent Marker"'; const w = Math.min(980, c.measureText(q.text).width + 70);
  withT(540, 1250 + (1 - p) * 120, (k % 2 ? 1 : -1) * .02, 1, () => {{ hardBox(-w / 2, -50, w, 100, 18, P.cap, 40 + k % 3, 7, 9);
    c.fillStyle = P.ink; c.textAlign = "center"; c.textBaseline = "middle"; c.fillText(q.text, 0, 4); }});
}}
// ---------- props
function calendar(x, y, sc, year, col, crossed, glow) {{ withT(x, y, 0, sc, () => {{
  if (glow > 0) {{ const g = c.createRadialGradient(0, 0, 20, 0, 0, 260); g.addColorStop(0, `rgba(0,166,251,${{.55 * glow}})`); g.addColorStop(1, "rgba(0,166,251,0)"); c.fillStyle = g; c.fillRect(-300, -300, 600, 600); }}
  hardBox(-150, -150, 300, 290, 26, P.cap, 50 + year, 8); c.save(); boilPath(rrPts(-150, -150, 300, 290, 26), true, 50 + year, 2); c.clip(); c.fillStyle = col; c.fillRect(-160, -160, 320, 90); c.restore();
  box(-150, -150, 300, 290, 26, null, 50 + year, 8); c.strokeStyle = P.ink; c.lineWidth = 7; c.beginPath(); c.moveTo(-150, -70); c.lineTo(150, -70); c.stroke();
  c.fillStyle = P.ink; [-80, 80].forEach((dx) => {{ c.fillRect(dx - 6, -175, 12, 50); }});
  c.font = '96px "Luckiest Guy"'; c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = crossed ? "#9AA7B2" : P.ink; c.fillText(year, 0, 40); }}); }}
function cross(x, y, p) {{ c.strokeStyle = P.h2; c.lineWidth = 18; c.lineCap = "round"; const a = clamp(p * 2), b = clamp(p * 2 - 1);
  if (a > 0) {{ c.beginPath(); c.moveTo(x - 130, y - 120); c.lineTo(x - 130 + 260 * a, y - 120 + 250 * a); c.stroke(); }}
  if (b > 0) {{ c.beginPath(); c.moveTo(x + 130, y - 120); c.lineTo(x + 130 - 260 * b, y - 120 + 250 * b); c.stroke(); }} }}
function shield(x, y, sc, glow, tick) {{ withT(x, y, 0, sc, () => {{
  const g = c.createRadialGradient(0, 0, 30, 0, 0, 300); g.addColorStop(0, `rgba(123,211,137,${{.6 * glow}})`); g.addColorStop(1, "rgba(123,211,137,0)"); c.fillStyle = g; c.fillRect(-320, -320, 640, 640);
  const pts = [[0, -190], [70, -165], [150, -150], [150, -40], [130, 50], [70, 130], [0, 180], [-70, 130], [-130, 50], [-150, -40], [-150, -150], [-70, -165]];
  shape(pts.map(([a, b]) => [a + 10, b + 10]), P.shadow, 70, 0); shape(pts, P.h3, 71, 9);
  if (tick > 0) {{ c.strokeStyle = P.ink; c.lineWidth = 26; c.lineCap = c.lineJoin = "round"; c.beginPath(); c.moveTo(-70, 0);
    const a = clamp(tick * 2), b = clamp(tick * 2 - 1); c.lineTo(-70 + 50 * a, 50 * a); if (b > 0) c.lineTo(-20 + 110 * b, 50 - 140 * b); c.stroke(); }} }}); }}
function envelope(x, y, rot, sc) {{ withT(x, y, rot, sc, () => {{ hardBox(-70, -46, 140, 92, 10, P.cap, 80, 6, 6);
  c.strokeStyle = P.ink; c.lineWidth = 5; c.beginPath(); c.moveTo(-70, -46); c.lineTo(0, 10); c.lineTo(70, -46); c.stroke();
  box(-18, 6, 36, 28, 6, P.h2, 81, 4); c.beginPath(); c.arc(0, 6, 11, Math.PI, 0); c.stroke(); }}); }}
function vault(x, y, glow) {{ withT(x, y, 0, 1, () => {{ if (glow > 0) {{ const g = c.createRadialGradient(0, -60, 20, 0, -60, 330); g.addColorStop(0, `rgba(255,210,63,${{.5 * glow}})`); g.addColorStop(1, "rgba(255,210,63,0)"); c.fillStyle = g; c.fillRect(-360, -400, 720, 720); }}
  hardBox(-210, -230, 420, 260, 26, "#3A5A80", 90, 8); shape(circPts(0, -100, 70, 14), "#22406A", 91, 7); shape(circPts(0, -100, 22, 10), P.acc[0], 92, 5);
  c.strokeStyle = P.ink; c.lineWidth = 6; for (let k = 0; k < 6; k++) {{ const a = k * Math.PI / 3 + glow * 2; c.beginPath(); c.moveTo(Math.cos(a) * 26, -100 + Math.sin(a) * 26); c.lineTo(Math.cos(a) * 64, -100 + Math.sin(a) * 64); c.stroke(); }} }}); }}
function clock(x, y, a) {{ withT(x, y, 0, 1, () => {{ shape(circPts(0, 0, 105, 18), P.cap, 95, 8); c.strokeStyle = P.ink; c.lineCap = "round";
  c.lineWidth = 10; c.beginPath(); c.moveTo(0, 0); c.lineTo(Math.sin(a) * 70, -Math.cos(a) * 70); c.stroke(); c.lineWidth = 7; c.beginPath(); c.moveTo(0, 0); c.lineTo(Math.sin(a * 12) * 85, -Math.cos(a * 12) * 85); c.stroke(); }}); }}
function wideCard(x, y, w, col, txt, seed, rot = 0, sub = "") {{ withT(x, y, rot, 1, () => {{ hardBox(0, -58, w, 116, 22, col, seed, 7, 10);
  c.font = '54px "Luckiest Guy"'; c.textAlign = "left"; c.textBaseline = "middle"; c.lineWidth = 9; c.strokeStyle = P.ink; c.lineJoin = "round"; c.strokeText(txt, 34, 4); c.fillStyle = "#fff"; c.fillText(txt, 34, 4);
  if (sub) {{ c.font = '30px "Permanent Marker"'; c.fillStyle = P.ink; c.textAlign = "right"; c.fillText(sub, w - 30, 6); }} }}); }}
function doc(x, y, rot, col, sc, ok) {{ withT(x, y, rot, sc, () => {{ hardBox(-115, -150, 230, 300, 18, P.cap, 110 + x, 8, 10); box(-115, -150, 230, 70, 18, col, 120 + x, 8);
  c.font = '40px "Luckiest Guy"'; c.textAlign = "center"; c.textBaseline = "middle"; c.fillStyle = "#fff"; c.lineWidth = 7; c.strokeStyle = P.ink; c.strokeText("FINAL", 0, -112); c.fillText("FINAL", 0, -112);
  c.strokeStyle = "#B8C6D2"; c.lineWidth = 10; c.lineCap = "round"; for (let k = 0; k < 4; k++) {{ c.beginPath(); c.moveTo(-80, -40 + k * 42); c.lineTo(k % 2 ? 40 : 80, -40 + k * 42); c.stroke(); }}
  if (ok > 0) withT(70, 110, 0, back(ok), () => {{ shape(circPts(0, 0, 40, 12), P.h3, 130 + x, 6); c.strokeStyle = P.ink; c.lineWidth = 10; c.beginPath(); c.moveTo(-18, 2); c.lineTo(-4, 16); c.lineTo(20, -14); c.stroke(); }}); }}); }}
function firework(t, t0, x, y, col) {{ const p = pr(t, t0, 1.2); if (p <= 0 || p >= 1) return; c.strokeStyle = col; c.lineWidth = 7; c.lineCap = "round";
  for (let k = 0; k < 14; k++) {{ const a = k / 14 * 2 * Math.PI, r1 = 40 + 170 * sine(p), r0 = r1 * .55; c.globalAlpha = 1 - p; c.beginPath(); c.moveTo(x + Math.cos(a) * r0, y + Math.sin(a) * r0); c.lineTo(x + Math.cos(a) * r1, y + Math.sin(a) * r1); c.stroke(); }} c.globalAlpha = 1; }}
// ---------- scenes (lt = local time)
const pop = (t, t0) => back(pr(t, t0, .45));
const untilt = (t, t0, d) => d * (1 - sine(pr(t, t0, .45)));
const S = [
 (t) => {{ c.fillStyle = P.paper; c.fillRect(0, 0, 1080, 1350); halftone(620, 330, 440, 380, "#DCEBF0");
   headline("TWO YEARS", 540, 250, 140, P.h1, -.04, 1); headline("SOONER!", 540, 390, 160, P.h2, .035, 1);
   const p29 = pop(t, .9), p27 = pop(t, 1.6), grow = sine(pr(t, 7.7, .8));
   calendar(290, 760, p29 * (1 - .12 * grow), "2029", "#9AA7B2", t > 3.2, 0);
   calendar(790, 760 - 20 * grow, p27 * (1 + .18 * grow), "2027", P.h1, false, grow * (.75 + .25 * Math.sin(t * 4)));
   cross(290, 790, pr(t, 3.2, .5));
   if (t > 5.2) {{ const a = sine(pr(t, 5.2, .8)); c.strokeStyle = P.ink; c.lineWidth = 9; c.lineCap = "round"; c.beginPath();
     for (let i = 0; i <= 20 * a; i++) {{ const u = i / 20; c.lineTo(400 + 280 * u + jit(i, 1.5), 600 - 70 * Math.sin(Math.PI * u) + jit(i + 50, 1.5)); }} c.stroke();
     if (a >= 1) {{ c.beginPath(); c.moveTo(680, 600); c.lineTo(650, 570); c.moveTo(680, 600); c.lineTo(640, 608); c.stroke(); }} }}
   stamp(9.0, t, 540, 1020, "NEW DEADLINE", "FULLY POST-QUANTUM"); }},
 (t) => {{ c.fillStyle = P.paper; c.fillRect(0, 0, 1080, 1350); halftone(20, 420, 520, 520, "#DCEBF0"); stars(t, 10, [440, 1000]);
   headline("NO PANIC...", 540, 260, 130, P.h3, untilt(t, .3, -.25) - .03, pop(t, .3)); headline("YET!", 540, 400, 160, P.h2, untilt(t, .75, .25) + .04, pop(t, .75));
   shield(300, 700, sine(pr(t, 1.2, 1.2)) * (1 + .02 * Math.sin(t * 3)), .7 + .3 * Math.sin(t * 2.4), pr(t, 2.4, .7));
   [["NSA", P.acc[3]], ["CISA", P.h1], ["ONCD", P.acc[1]]].forEach(([n, col], i) => {{ const p = back(pr(t, 4.5 + i * .55, .5)); wideCard(560 + (1 - p) * 700, 560 + i * 150, 440, col, n, 140 + i, (i - 1) * .025, "agency"); }}); }},
 (t) => {{ c.fillStyle = P.dark; c.fillRect(0, 0, 1080, 1350); stars(t, 40, [150, 1050]);
   withT(880, 300, 0, 1, () => {{ shape(circPts(0, 0, 70, 14), "#FFE9A8", 160, 6, P.ink); shape(circPts(28, -14, 58, 14), P.dark, 161, 0); }});
   headline("RECORD NOW!", 520, 260, 124, P.h1, untilt(t, .25, -.2) - .03, pop(t, .25)); headline("OPEN LATER!", 560, 395, 124, P.h2, untilt(t, .7, .2) + .03, pop(t, .7));
   const vg = sine(pr(t, 5.8, 1.2)) * (.7 + .3 * Math.sin(t * 3)); vault(420, 1020, vg);
   [0, 1, 2].forEach((i) => {{ const p = pr(t, 2.3 + i * .5, .9); if (p <= 0 || p >= 1) return; const u = sine(p);
     envelope(90 + i * 40 + (330 - i * 40) * u, 560 + 360 * u - 220 * Math.sin(Math.PI * u), u * 3, 1 - .5 * u); }});
   if (t > 4.5) {{ clock(860, 820, sine(pr(t, 4.5, 3.5)) * Math.PI * 4); tag("LATER", 860, 970, 56, P.acc[0], .05, pop(t, 4.5)); }}
   tag("TODAY", 160, 520, 56, "#fff", -.06, pop(t, 2.0)); }},
 (t) => {{ c.fillStyle = P.paper; c.fillRect(0, 0, 1080, 1350); halftone(560, 440, 500, 560, "#DCEBF0");
   headline("THREE OF THEM!", 540, 260, 116, P.h1, untilt(t, .25, -.2) - .03, pop(t, .25)); headline("READY!", 540, 395, 150, P.h3, untilt(t, .7, .2) + .04, pop(t, .7));
   [[-.14, P.acc[3]], [0, P.h2], [.14, P.acc[2]]].forEach(([r, col], i) => {{ const p = back(pr(t, 1.6 + i * .55, .55)); if (p <= 0) return;
     doc(250 + i * 290, 720 + (1 - p) * 700 + Math.sin(t * 2 + i) * 6, r, col, 1, pr(t, 3.4 + i * .3, .4)); }});
   stamp(4.6, t, 540, 1000, "AUG 2024", "NIST · FINAL", P.h2);
   if (t > 7.5) tag("USE THEM NOW!", 540, 520, 72, P.acc[0], -.04 + .02 * Math.sin(t * 5), pop(t, 7.5)); }},
 (t) => {{ sunburst(t); confetti(t, 46);
   headline("START NOW!", 540, 290, 176, P.acc[0], untilt(t, .3, -.3) - .03 + .015 * Math.sin(t * 2.5), pop(t, .3));
   [["1 · FIND IT", P.h2, "where you use them"], ["2 · PLAN IT", P.acc[3], "the replacement"], ["3 · REPLACE IT", P.h3, "vulnerable algorithms"]].forEach(([n, col, sub], i) => {{
     const p = back(pr(t, [2.0, 3.5, 5.0][i], .55)); wideCard(70 - (1 - p) * 1100, 560 + i * 165, 940, col, n, 170 + i, (i - 1) * -.02, sub); }});
   firework(t, 6.6, 220, 470, P.acc[0]); firework(t, 6.9, 860, 450, P.h2); firework(t, 7.3, 540, 1040, P.acc[1]); }},
];
function render(t) {{
  G = Math.floor(t * 8); const fr = Math.round(t * 30);
  let k = SC.findIndex(([s, d]) => t >= s && t < s + d); if (k < 0) k = SC.length - 1; const lt = t - SC[k][0];
  c.setTransform(1, 0, 0, 1, 0, 0); c.clearRect(0, 0, 1080, 1350);
  const punch = k > 0 ? 1 + .08 * (1 - sine(pr(lt, 0, .3))) : 1;
  c.save(); c.translate(540, 675); c.scale(punch, punch); c.translate(-540, -675); S[k](lt); c.restore();
  timeline(t, k === 2); caption(t); grain(fr);
  if (k > 0 && lt < 2 / 30) {{ c.fillStyle = "#fff"; c.fillRect(0, 0, 1080, 1350); }}
  const fb = pr(t, 48.2, .8); if (fb > 0) {{ c.fillStyle = `rgba(0,0,0,${{fb}})`; c.fillRect(0, 0, 1080, 1350); }}
}}
const tl = gsap.timeline({{paused: true}});
const proxy = {{t: 0}};
tl.to(proxy, {{t: 49, duration: 49, ease: "none", onUpdate: () => render(proxy.t)}}, 0);
window.__timelines = window.__timelines || {{}}; window.__timelines["main"] = tl;
document.fonts.load('40px "Luckiest Guy"').then(() => document.fonts.load('40px "Permanent Marker"')).then(() => render(proxy.t));
render(0);
</script></body></html>'''
(W / "index.html").write_text(html)
print("ok")
