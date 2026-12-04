"""Builds the post-quantum video in the Motion Reel style (references/video-styles/motion-reel.md), 4:5, 120 BPM.
Chapters (beats at 120 BPM): 01 graph 22 · 02 kinetic word 20 · 03 particle type 18 · 04 3D hero 20 · 05 closing 18."""
import sys, pathlib

W = pathlib.Path(sys.argv[1])
CAPS = (W / "caps.json").read_text()
CUTS = [11, 21, 30, 40]
SFX = [("whoosh-short", round(c - .575, 3), .4) for c in CUTS] + [("click-soft", c, .5) for c in CUTS] + [
    ("click", 3.0, .3), ("click", 7.7, .35), ("impact-bass-1", 12.5, .45), ("impact-bass-1", 13.5, .35), ("impact-bass-1", 14.5, .3),
    ("impact-bass-1", 15.5, .25), ("whoosh-cinematic", 21.1, .3), ("click", 26.0, .3), ("impact-bass-1", 30.2, .3),
    ("click", 31.6, .3), ("click", 32.8, .3), ("click", 34.0, .3), ("impact-bass-2", 40.0, .45), ("click", 42.1, .3), ("click", 45.0, .3)]

html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1350">
<title>Post-quantum: 2029 to 2027 (motion reel)</title>
<link href="https://fonts.googleapis.com/css2?family=Archivo+Black&family=JetBrains+Mono:wght@400;700&family=Playfair+Display:ital,wght@1,600&display=block" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
<style>#root{{position:relative;width:1080px;height:1350px;overflow:hidden;background:#0C0B0E}}#cv{{position:absolute;inset:0}}
.fw{{position:absolute;left:-999px;font:20px "Archivo Black"}}.fw i{{font:italic 600 20px "Playfair Display"}}.fw b{{font:20px "JetBrains Mono"}}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="53.0" data-width="1080" data-height="1350">
<canvas id="cv" class="clip" width="1080" height="1350" data-start="0" data-duration="49" data-track-index="2"></canvas>
<div class="fw">A<i>a</i><b>A</b></div>
<div id="end-card-host" data-composition-id="end-card" data-composition-src="compositions/end-card.html" data-start="49.0" data-duration="4.0" data-track-index="9" data-width="1080" data-height="1350"></div>
<audio id="music" src="assets/audio/music.wav" data-start="0" data-duration="53.0" data-volume="0.14"></audio>
<audio id="voice" src="assets/audio/voice.wav" data-start="0" data-duration="49.0" data-volume="1"></audio>
{"".join(f'<audio id="fx{i}" src="assets/sfx/{f}.mp3" data-start="{t}" data-duration="0.6" data-volume="{v}"></audio>' for i, (f, t, v) in enumerate(SFX))}
<audio id="ec-click" src="assets/sfx/click.mp3" data-start="51.05" data-duration="0.37" data-volume="0.8"></audio>
</div>
<script>
const BG = "#0C0B0E", INK = "#F1ECE4", RED = "#E4361F", NAVY = "#1B1D3A";
const ink = (a) => `rgba(241,236,228,${{a}})`;
const CAPS = {CAPS};
const CH = [[0, 11, "DEADLINE"], [11, 10, "NO PANIC"], [21, 9, "THE RISK"], [30, 10, "STANDARDS"], [40, 9, "FIRST STEP"]];
const cv = document.getElementById("cv"), c = cv.getContext("2d");
const GRO = (s) => `${{s}}px "Archivo Black"`, SER = (s) => `italic 600 ${{s}}px "Playfair Display"`, MONO = (s, w = 400) => `${{w}} ${{s}}px "JetBrains Mono"`;
const hash = (a, b) => {{ let n = (a * 374761393 + b * 668265263) | 0; n = Math.imul(n ^ (n >>> 13), 1274126177); return ((n ^ (n >>> 16)) >>> 0) / 4294967295; }};
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const pr = (t, s, d) => clamp((t - s) / d);
const quint = (p) => 1 - Math.pow(1 - clamp(p), 5), cubic = (p) => 1 - Math.pow(1 - clamp(p), 3), expo = (p) => p >= 1 ? 1 : 1 - Math.pow(2, -10 * clamp(p));
function mono(txt, x, y, s = 18, a = .72, align = "left", col = null, sp = 3) {{ c.font = MONO(s); c.letterSpacing = sp + "px"; c.textAlign = align; c.textBaseline = "alphabetic"; c.fillStyle = col || ink(a); c.fillText(txt, x, y); c.letterSpacing = "0px"; }}
// masked rise: text slides up from behind a clip line at its baseline
function rise(txt, font, size, x, y, t, t0, col = INK, align = "left", d = .55) {{
  const p = quint(pr(t, t0, d)); if (p <= 0) return; c.save(); c.beginPath(); c.rect(0, y - size * 1.15, 1080, size * 1.4); c.clip();
  c.font = font; c.textAlign = align; c.textBaseline = "alphabetic"; c.fillStyle = col; c.fillText(txt, x, y + (1 - p) * size * 1.3); c.restore(); }}
function line(x1, y1, x2, y2, p, w = 2, col = INK) {{ if (p <= 0) return; c.strokeStyle = col; c.lineWidth = w; c.lineCap = "round"; c.beginPath(); c.moveTo(x1, y1); c.lineTo(x1 + (x2 - x1) * p, y1 + (y2 - y1) * p); c.stroke(); }}
// ---------------- HUD
function hud(t, k) {{
  const fr = Math.round(t * 30), tc = [0, Math.floor(t / 60), Math.floor(t) % 60, fr % 30].map((v) => String(v).padStart(2, "0")).join(":");
  mono("PARTH PATIL — TECH NEWS", 60, 76, 15); mono("TECH SAMRAJYA — 2026", 1020, 76, 15, .72, "right");
  mono(tc, 60, 1266, 15); c.fillStyle = RED; c.fillRect(60, 1281, 12, 12); mono(`CH 0${{k + 1}}/05 ${{CH[k][2]}}`, 82, 1293, 15);
  const beat = Math.floor(t * 2) % 4; for (let i = 0; i < 4; i++) {{ c.fillStyle = i === beat ? (i === 0 ? RED : INK) : ink(.18); c.fillRect(1020 - 4 * 22 + i * 22, 1255, 14, 14); }}
  mono("1080×1350 · 30 FPS · 120 BPM", 1020, 1293, 15, .72, "right");
  c.strokeStyle = ink(.35); c.lineWidth = 2; [[30, 30, 1, 1], [1050, 30, -1, 1], [30, 1320, 1, -1], [1050, 1320, -1, -1]].forEach(([x, y, sx, sy]) => {{
    c.beginPath(); c.moveTo(x, y + 22 * sy); c.lineTo(x, y); c.lineTo(x + 22 * sx, y); c.stroke(); }});
}}
function vignette() {{ const g = c.createRadialGradient(540, 675, 0, 540, 675, 860); g.addColorStop(.45 * 0 + .52, "rgba(0,0,0,0)"); g.addColorStop(1, "rgba(0,0,0,.59)"); c.fillStyle = g; c.fillRect(0, 0, 1080, 1350); }}
function grain(fr) {{ const s = Math.floor(fr / 2); for (let i = 0; i < 1400; i++) {{ c.fillStyle = hash(i, s * 3) > .5 ? "rgba(255,255,255,.05)" : "rgba(0,0,0,.08)"; c.fillRect(hash(i, s) * 1080, hash(i + 9, s) * 1350, 2, 2); }} }}
function caption(t) {{ const q = CAPS.find((q) => t >= q.start && t < q.end + .05); if (!q) return; const p = cubic(pr(t, q.start, .2));
  c.font = MONO(30, 700); c.letterSpacing = "2px"; const txt = q.text.toUpperCase(), w = c.measureText(txt).width + 44;
  c.globalAlpha = p; c.fillStyle = "rgba(12,11,14,.86)"; c.fillRect(540 - w / 2, 1094, w, 58); c.strokeStyle = ink(.25); c.lineWidth = 1; c.strokeRect(540 - w / 2, 1094, w, 58);
  c.fillStyle = INK; c.textAlign = "center"; c.fillText(txt, 540, 1134); c.letterSpacing = "0px"; c.globalAlpha = 1; }}
// ---------------- chapter 01: graph + statement (the deadline playhead)
const YX = (y) => 150 + (y - 2025) * 156;
function ch1(t) {{
  rise("FULLY", GRO(92), 92, 90, 300, t, -1); rise("POST-QUANTUM", GRO(92), 92, 90, 400, t, -1); rise("by", SER(112), 112, 90, 535, t, -1); rise("2027", SER(112), 112, 230, 535, t, -1, RED);
  line(90, 560, 400, 560, quint(pr(t, .1, .8)), 3, RED);
  const ax = quint(pr(t, .3, 1.0)), gx0 = 120, gx1 = 960, gy0 = 640, gy1 = 1000;
  for (let i = 1; i < 4; i++) {{ line(gx0, gy0 + (gy1 - gy0) * i / 4, gx1, gy0 + (gy1 - gy0) * i / 4, ax, 1, ink(.07)); line(gx0 + (gx1 - gx0) * i / 4, gy1, gx0 + (gx1 - gx0) * i / 4, gy0, ax, 1, ink(.07)); }}
  line(gx0, gy1, gx1, gy1, ax, 2); line(gx0, gy1, gx0, gy0, ax, 2);
  for (let y = 2025; y <= 2030; y++) if (ax > (y - 2025) / 5) mono(String(y), YX(y), 1034, 17, .72, "center");
  mono("READINESS", gx0 + 10, gy0 - 14, 15, .5);
  const m = 2029 - 2 * expo(pr(t, 7.7, .8)), px = YX(m), cd = quint(pr(t, 1.2, 1.4));
  c.strokeStyle = INK; c.lineWidth = 4; c.lineCap = "round"; c.beginPath();
  const N = 60; for (let i = 0; i <= N * cd; i++) {{ const u = i / N, x = YX(2025) + (px - YX(2025)) * u, y = gy1 - 20 - (gy1 - gy0 - 80) * (u * u * (3 - 2 * u)); i ? c.lineTo(x, y) : c.moveTo(x, y); }}
  if (cd >= 1) c.lineTo(gx1, gy0 + 60); c.stroke();
  const pp = pr(t, 2.2, .5); if (pp > 0) {{ c.globalAlpha = cubic(pp); line(px, gy1, px, gy0 - 10, 1, 2, RED); c.fillStyle = RED; c.beginPath(); c.arc(px, gy0 + 60, 11, 0, 7); c.fill();
    mono(`DEADLINE ${{Math.round(m)}}`, px + 18, gy0 + 20, 20, 1, "left", INK); if (t > 8.5) mono("WAS 2029 · −2 YEARS", px + 18, gy0 + 46, 16, .6); c.globalAlpha = 1; }}
  if (t > 8.6) {{ c.setLineDash([6, 8]); line(YX(2029), gy1, YX(2029), gy0 + 60, cubic(pr(t, 8.6, .4)), 1.5, ink(.4)); c.setLineDash([]); }}
}}
// ---------------- chapter 02: kinetic word (a red ball lands on THREAT)
function ch2(t) {{
  rise("NO", GRO(120), 120, 90, 330, t, .05); rise("immediate", SER(130), 130, 90, 480, t, .17);
  const letters = "THREAT".split(""); c.font = GRO(178); const ws = letters.map((l) => c.measureText(l).width), tot = ws.reduce((a, b) => a + b, 0);
  let x = 540 - tot / 2; const base = 820, hits = [1.5, 2.5, 3.5, 4.5], tgt = [0, 2, 4, 5];
  letters.forEach((l, i) => {{ let dip = 0; hits.forEach((h, j) => {{ if (tgt[j] === i && t >= h) dip += 16 * Math.exp(-(t - h) * 7) * Math.cos((t - h) * 14); }});
    const p = quint(pr(t, .3 + i * .06, .55)); c.save(); c.beginPath(); c.rect(0, base - 190, 1080, 240); c.clip(); c.fillStyle = INK; c.textAlign = "left"; c.font = GRO(178);
    c.fillText(l, x, base + dip + (1 - p) * 230); c.restore(); letters[i] = [x, ws[i]]; x += ws[i]; }});
  // the ball: drops in, bounces letter to letter on the beat, rests on the last letter
  let bx, by, sq = 1; const top = base - 140 - 34;
  if (t < hits[0]) {{ const u = pr(t, .2, hits[0] - .2); bx = letters[0][0] + letters[0][1] / 2; by = 120 + (top - 120) * u * u; }}
  else {{ let j = hits.findIndex((h, i) => t >= h && (i === hits.length - 1 || t < hits[i + 1])); const a = letters[tgt[j]], b = letters[tgt[Math.min(j + 1, 3)]];
    const ax = a[0] + a[1] / 2, bxx = b[0] + b[1] / 2;
    if (j < 3) {{ const u = pr(t, hits[j], 1); bx = ax + (bxx - ax) * u; by = top - 260 * Math.sin(Math.PI * u) * (1 - j * .2); }} else {{ const u = t - hits[3]; bx = ax; by = top - (60 * Math.exp(-u * 3) + 22) * Math.abs(Math.sin(u * 4)); }}
    const since = t - hits[j]; if (since < .12) sq = 0; }}
  c.fillStyle = RED; c.beginPath(); c.ellipse(bx, by + (sq ? 0 : 10), 34 * (sq ? 1 : 1.35), 34 * (sq ? 1 : .7), 0, 0, 7); c.fill();
  const cp = cubic(pr(t, 2.2, .6)); c.globalAlpha = cp; line(90, 900, 90 + 360 * cp, 900, 1, 1.5, ink(.5));
  mono("NSA · CISA · ONCD", 90, 940, 20, .9); mono("JOINT STATEMENT · QUOTED BY CLOUDFLARE", 90, 972, 16, .6); mono(`IMPACTS ${{String(hits.filter((h) => t >= h).length).padStart(2, "0")}}/04`, 990, 940, 16, .5, "right"); c.globalAlpha = 1;
}}
// ---------------- chapter 03: particle type (packets settle into OPENED LATER)
let PTS = null;
function samplePts() {{ const o = document.createElement("canvas"); o.width = 1080; o.height = 500; const g = o.getContext("2d"); g.fillStyle = "#fff"; g.textAlign = "center";
  g.font = GRO(150); g.fillText("OPENED", 540, 170); g.fillText("LATER", 540, 340); const d = g.getImageData(0, 0, 1080, 500).data, out = [];
  for (let y = 0; y < 500; y += 7) for (let x = 0; x < 1080; x += 7) if (d[(y * 1080 + x) * 4 + 3] > 128) out.push([x, y + 520]); return out; }}
function ch3(t) {{
  rise("RECORDED", GRO(112), 112, 90, 300, t, .05); rise("today", SER(124), 124, 90, 430, t, .17);
  if (!PTS) PTS = samplePts(); const n = PTS.length; let landed = 0;
  PTS.forEach(([tx, ty], i) => {{ const a0 = hash(i, 1) * Math.PI * 2, r0 = 520 + hash(i, 2) * 140, st = .4 + (tx / 1080) * .35, p = quint(pr(t, st, 3.6));
    const sw = (1 - p) * 2.4, ang = a0 + sw, sx = 540 + Math.cos(ang) * r0, sy = 770 + Math.sin(ang) * r0 * .8;
    const x = sx + (tx - sx) * p + Math.sin(t * 2.4 + i) * 3.2 * p, y = sy + (ty - sy) * p; if (p > .985) landed++;
    c.fillStyle = ink(.35 + .55 * p); c.beginPath(); c.arc(x, y, 2.3, 0, 7); c.fill(); }});
  const lp = quint(pr(t, 4.6, .8)), lx = 920, ly = 840; // the red lock lands after LATER
  c.save(); c.translate(lx, ly - (1 - lp) * 300); c.rotate((1 - lp) * Math.PI); c.globalAlpha = lp; c.fillStyle = RED; c.fillRect(-20, -14, 40, 32);
  c.strokeStyle = RED; c.lineWidth = 6; c.beginPath(); c.arc(0, -14, 12, Math.PI, 0); c.stroke(); c.restore(); c.globalAlpha = 1;
  mono(`POINTS LANDED ${{String(landed).padStart(4, "0")}}/${{n}}`, 90, 1010, 16, .55); mono("SOURCE · CLOUDFLARE", 990, 1010, 16, .55, "right");
}}
// ---------------- chapter 04: 3D hero (a low-poly sphere for the three standards)
let ICO = null;
function ico() {{ const p = (1 + Math.sqrt(5)) / 2; let v = [[-1, p, 0], [1, p, 0], [-1, -p, 0], [1, -p, 0], [0, -1, p], [0, 1, p], [0, -1, -p], [0, 1, -p], [p, 0, -1], [p, 0, 1], [-p, 0, -1], [-p, 0, 1]];
  let f = [[0,11,5],[0,5,1],[0,1,7],[0,7,10],[0,10,11],[1,5,9],[5,11,4],[11,10,2],[10,7,6],[7,1,8],[3,9,4],[3,4,2],[3,2,6],[3,6,8],[3,8,9],[4,9,5],[2,4,11],[6,2,10],[8,6,7],[9,8,1]];
  const nrm = (a) => {{ const l = Math.hypot(...a); return a.map((x) => x / l); }}; v = v.map(nrm); const mid = {{}}, F = [];
  const m = (a, b) => {{ const k = a < b ? a + "_" + b : b + "_" + a; if (mid[k] == null) {{ v.push(nrm(v[a].map((x, i) => (x + v[b][i]) / 2))); mid[k] = v.length - 1; }} return mid[k]; }};
  f.forEach(([a, b, cc]) => {{ const ab = m(a, b), bc = m(b, cc), ca = m(cc, a); F.push([a, ab, ca], [b, bc, ab], [cc, ca, bc], [ab, bc, ca]); }});
  v = v.map((x, i) => x.map((y) => y * (1 + (hash(i, 77) - .5) * .12))); return {{v, F, red: new Set([3, 27, 55])}}; }}
function ch4(t) {{
  const g = c.createRadialGradient(540, 590, 20, 540, 590, 520); g.addColorStop(0, NAVY); g.addColorStop(1, "rgba(12,11,14,0)"); c.fillStyle = g; c.fillRect(0, 100, 1080, 1000);
  [[9, 330], [-6, 390]].forEach(([deg, s], i) => {{ const a = quint(pr(t, .1 + i * .15, .9)); c.save(); c.translate(540, 590); c.rotate((t * deg + (1 - a) * 90) * Math.PI / 180); c.globalAlpha = a; c.strokeStyle = ink(.3); c.lineWidth = 1.5; c.strokeRect(-s / 2, -s / 2, s, s); c.restore(); }});
  c.globalAlpha = 1; for (let i = 0; i < 26; i++) {{ const x = 540 + (hash(i, 5) - .5) * 900, y = 590 + (hash(i, 6) - .5) * 700 - t * 8 * hash(i, 7); c.fillStyle = ink(.25); c.fillRect(x, ((y - 150) % 760 + 760) % 760 + 150, 3, 3); }}
  if (!ICO) ICO = ico(); const sc = quint(pr(t, 0, 1.1)), ry = t * .35 + (1 - sc) * 3, rx = .35, R = 210 * sc, L = nrm3([-.6, -.7, .8]);
  const P = ICO.v.map(([x, y, z]) => {{ let X = x * Math.cos(ry) + z * Math.sin(ry), Z = -x * Math.sin(ry) + z * Math.cos(ry), Y = y * Math.cos(rx) - Z * Math.sin(rx); Z = y * Math.sin(rx) + Z * Math.cos(rx); return [X, Y, Z]; }});
  ICO.F.map((f, i) => [f, i, (P[f[0]][2] + P[f[1]][2] + P[f[2]][2]) / 3]).sort((a, b) => a[2] - b[2]).forEach(([f, i]) => {{
    const [a, b, cc] = f.map((k) => P[k]); const u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]], w = [cc[0] - a[0], cc[1] - a[1], cc[2] - a[2]];
    const n = nrm3([u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]]); if (n[2] < 0) return;
    const lit = clamp(.25 + .75 * Math.max(0, n[0] * L[0] + n[1] * L[1] + n[2] * L[2]));
    c.fillStyle = ICO.red.has(i) ? `rgb(${{Math.round(140 + 88 * lit)}},${{Math.round(30 + 24 * lit)}},${{Math.round(20 + 11 * lit)}})` : `rgb(${{Math.round(27 + 150 * lit)}},${{Math.round(29 + 150 * lit)}},${{Math.round(58 + 170 * lit)}})`;
    c.strokeStyle = c.fillStyle; c.lineWidth = 1; c.beginPath(); [a, b, cc].forEach(([x, y], k) => k ? c.lineTo(540 + x * R, 590 + y * R) : c.moveTo(540 + x * R, 590 + y * R)); c.closePath(); c.fill(); c.stroke(); }});
  [[1.6, 300, 420, 120, 230, "NIST · US STANDARDS BODY"], [2.8, 760, 520, 820, 330, "3 FINAL STANDARDS"], [4.0, 330, 760, 130, 860, "RELEASED AUG 2024"]].forEach(([t0, x1, y1, x2, y2, txt]) => {{
    const p = cubic(pr(t, t0, .7)); if (p <= 0) return; line(x1, y1, x1 + (x2 - x1) * p, y1 + (y2 - y1) * p, 1, 1.5, ink(.6)); c.fillStyle = INK; c.beginPath(); c.arc(x1, y1, 4, 0, 7); c.fill();
    c.globalAlpha = p; mono(txt, x2 + (x2 < 540 ? 0 : 0), y2 - 10, 18, .9, x2 < 540 ? "left" : "right"); c.globalAlpha = 1; }});
  c.font = GRO(104); const tw = c.measureText("THREE").width; rise("THREE", GRO(104), 104, 90, 960, t, .3); rise("standards", SER(112), 112, 90 + tw + 28, 960, t, .45);
  if (t > 6.7) {{ const p = cubic(pr(t, 6.7, .5)); c.globalAlpha = p; mono("ADVICE · USE THEM NOW", 90, 1010, 20, 1, "left", INK); mono("SOURCE · NIST", 990, 1010, 16, .55, "right"); c.globalAlpha = 1; }}
}}
const nrm3 = (a) => {{ const l = Math.hypot(...a) || 1; return a.map((x) => x / l); }};
// ---------------- chapter 05: closing title
function ch5(t) {{
  rise("FIND IT.", GRO(118), 118, 90, 330, t, .05); rise("replace", SER(132), 132, 90, 480, t, .2); rise("IT.", GRO(118), 118, 590, 480, t, .3);
  const d = quint(pr(t, .1, 1.1)); c.save(); c.translate(900, 270); c.rotate((1 - d) * Math.PI * 1.5 + Math.PI / 4 + t * .1); c.scale(d, d); c.fillStyle = RED; c.fillRect(-36, -36, 72, 72); c.restore();
  line(90, 520, 990, 520, quint(pr(t, .6, .9)), 1.5, ink(.4));
  [["01", "FIND WHERE YOU USE VULNERABLE ALGORITHMS", 2.1], ["02", "PLAN THE REPLACEMENT", 5.0], ["03", "REPLACE THEM", 6.2]].forEach(([n, txt, t0], i) => {{
    const p = quint(pr(t, t0, .6)); if (p <= 0) return; c.globalAlpha = p; const y = 620 + i * 110 + (1 - p) * 30;
    mono(n, 90, y, 26, 1, "left", RED, 2); mono(txt, 160, y, 26, .92, "left", null, 2); line(90, y + 34, 990, y + 34, 1, 1, ink(.12)); c.globalAlpha = 1; }});
  const sp = cubic(pr(t, 3.0, .6)); c.globalAlpha = sp; mono("FIRST STEP · SOURCE: NIST", 90, 1010, 16, .55); mono("POST-QUANTUM · 2029 → 2027", 990, 1010, 16, .55, "right"); c.globalAlpha = 1;
}}
const SCN = [ch1, ch2, ch3, ch4, ch5];
function render(t) {{
  const fr = Math.round(t * 30); let k = CH.findIndex(([s, d]) => t >= s && t < s + d); if (k < 0) k = 4;
  c.setTransform(1, 0, 0, 1, 0, 0); c.fillStyle = BG; c.fillRect(0, 0, 1080, 1350);
  const lt = t - CH[k][0], z = 1 + .08 * (lt / CH[k][1]), dx = -18 * (lt / CH[k][1]) * (k % 2 ? -1 : 1);   // slow push + drift through the hold
  c.save(); c.translate(540 + dx, 640); c.scale(z, z); c.translate(-540, -640); SCN[k](lt); c.restore(); caption(t); vignette(); hud(t, k); grain(fr);
}}
const tl = gsap.timeline({{paused: true}}); const proxy = {{t: 0}};
tl.to(proxy, {{t: 49, duration: 49, ease: "none", onUpdate: () => render(proxy.t)}}, 0);
window.__timelines = window.__timelines || {{}}; window.__timelines["main"] = tl;
Promise.all([GRO(40), SER(40), MONO(40)].map((f) => document.fonts.load(f))).then(() => {{ PTS = null; render(proxy.t); }});
render(0);
</script></body></html>'''
(W / "index.html").write_text(html)
print("ok")
