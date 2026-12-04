"""Builds the post-quantum video in the Signal HUD style (references/video-styles/signal-hud.md), 1080x1920, 120 BPM.
Typewriter key times are computed here once and used by both the picture (JS) and the key-click sounds."""
import json, random, sys, pathlib

W = pathlib.Path(sys.argv[1])
CAPS = (W / "caps.json").read_text()
SC = [(0, 11, "THE DEADLINE"), (11, 10, "THE AGENCIES"), (21, 9, "THE RISK"), (30, 10, "THE STANDARDS"), (40, 9, "FIRST STEP")]


def keys(text, start, cps, seed):
    """Per-character reveal times: +-25% seeded jitter, x2.2 pause after . , —"""
    r, t, out = random.Random(seed), start, []
    for ch in text:
        out.append(round(t, 3))
        d = (1 / cps) * r.uniform(.75, 1.25)
        t += d * (2.2 if ch in ".,—" else 1)
    return out


# every typed line: id -> (text, global start, cps, font role)
LINES = {
    # 1 boot + counter
    "b0": ("$ pq_status --org cloudflare", -0.7, 34, "mono"),
    "b1": ("target ...... fully post-quantum [ok]", 1.3, 70, "mono"),
    "b2": ("deadline .... 2029 (old)         [ok]", 2.4, 70, "mono"),
    "b3": ("deadline .... moving ...         [!!]", 3.4, 70, "mono"),
    # 2 oscilloscope
    "o0": ("NO IMMEDIATE", 11.6, 9, "anton"),
    "o1": ("THREAT", 13.2, 9, "anton"),
    "o2": ("and widespread, to current", 14.9, 16, "serif"),
    "o3": ("cryptography.", 16.6, 16, "serifi"),
    # 3 terminal
    "t0": ("~/traffic $", 21.2, 34, "mono"),
    "t1": ("> record --encrypted", 21.6, 9, "monobig"),
    "t2": ("capturing session 01 ..... [ok]", 24.0, 70, "mono"),
    "t3": ("capturing session 02 ..... [ok]", 24.6, 70, "mono"),
    "t4": ("open ......... later ..... [??]", 26.8, 70, "mono"),
    "t5": ("Recorded today,", 23.3, 14, "serif"),
    "t6": ("opened later.", 25.0, 14, "serifi"),
    # 5 end
    "e0": ("Find where you use", 41.5, 18, "serif"),
    "e1": ("vulnerable algorithms,", 42.7, 18, "serifi"),
    "e2": ("then plan to replace them.", 44.2, 18, "serifi"),
    "e3": ("END OF TRANSMISSION", 46.6, 22, "mono40"),
}
KT = {k: keys(t, s, cps, i) for i, (k, (t, s, cps, _)) in enumerate(LINES.items())}
GLITCH = [10.75, 20.75, 26.6, 29.75, 39.75, 46.35]
SFX = []
for k, ts in KT.items():
    soft = LINES[k][3].startswith("serif")
    SFX += [("key-press", t, .12 if soft else .2) for i, t in enumerate(ts) if t >= 0 and i % (3 if LINES[k][2] < 30 else 6) == 0]
SFX += [(f"glitch-{1 + i % 3}", g, .3) for i, g in enumerate(GLITCH)]
SFX += [("click-soft", s, .3) for s, _, _ in SC[1:]]
SFX += [("riser", 5.6, .25), ("impact-bass-2", 7.7, .5), ("chime", 7.75, .3),
        ("click", 31.6, .35), ("click", 32.1, .35), ("click", 32.6, .35), ("impact-bass-1", 30.25, .4), ("impact-bass-1", 36.7, .5)]

html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1920">
<title>Post-quantum: 2029 to 2027 (signal HUD)</title>
<link href="https://fonts.googleapis.com/css2?family=Anton&family=Instrument+Serif:ital@0;1&family=JetBrains+Mono:wght@400;700&display=block" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
<style>#root{{position:relative;width:1080px;height:1920px;overflow:hidden;background:#0B0B0B}}#cv{{position:absolute;inset:0}}
.fw{{position:absolute;left:-999px;font:20px Anton}}.fw i{{font:italic 20px "Instrument Serif"}}.fw s{{font:20px "Instrument Serif"}}.fw b{{font:20px "JetBrains Mono"}}</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="53.0" data-width="1080" data-height="1920">
<canvas id="cv" class="clip" width="1080" height="1920" data-start="0" data-duration="49" data-track-index="2"></canvas>
<div class="fw">A<i>a</i><s>a</s><b>A</b></div>
<div id="end-card-host" data-composition-id="end-card" data-composition-src="compositions/end-card.html" data-start="49" data-duration="4" data-track-index="9" data-width="1080" data-height="1920"></div>
<audio id="music" src="assets/audio/music.wav" data-start="0" data-duration="53.0" data-volume="0.13"></audio>
<audio id="voice" src="assets/audio/voice.wav" data-start="0" data-duration="49.0" data-volume="1"></audio>
{"".join(f'<audio id="fx{i}" src="assets/sfx/{f}.mp3" data-start="{t}" data-duration="{1.0 if f.startswith("glitch") else 0.4}" data-volume="{v}"></audio>' for i, (f, t, v) in enumerate(SFX))}
<audio id="ec-click" src="assets/sfx/click.mp3" data-start="51.05" data-duration="0.4" data-volume="0.8"></audio>
</div>
<script>
const BG = "#0B0B0B", TXT = "#EDEAE4", ORG = "#FF5A1F", GRY = "#6E6E6E";
const tx = (a) => `rgba(237,234,228,${{a}})`, og = (a) => `rgba(255,90,31,${{a}})`;
const CAPS = {CAPS}, LINES = {json.dumps(LINES)}, KT = {json.dumps(KT)}, GLITCH = {GLITCH};
const SC = {json.dumps(SC)};
const cv = document.getElementById("cv"), c = cv.getContext("2d");
const F = {{mono: '400 30px "JetBrains Mono"', monobig: '400 56px "JetBrains Mono"', mono40: '700 40px "JetBrains Mono"', anton: '190px Anton', serif: '104px "Instrument Serif"', serifi: 'italic 104px "Instrument Serif"'}};
const hash = (a, b) => {{ let n = (a * 374761393 + b * 668265263) | 0; n = Math.imul(n ^ (n >>> 13), 1274126177); return ((n ^ (n >>> 16)) >>> 0) / 4294967295; }};
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v)), pr = (t, s, d) => clamp((t - s) / d);
const quint = (p) => 1 - Math.pow(1 - clamp(p), 5), cubic = (p) => 1 - Math.pow(1 - clamp(p), 3);
function mono(s, x, y, size = 15, col = tx(.62), align = "left", sp = 1.6, w = 400) {{ c.font = `${{w}} ${{size}}px "JetBrains Mono"`; c.letterSpacing = sp + "px"; c.textAlign = align; c.textBaseline = "alphabetic"; c.fillStyle = col; c.fillText(s, x, y); c.letterSpacing = "0px"; }}
function glow(fn, blur = 18, a = .5) {{ c.save(); c.filter = `blur(${{blur}}px)`; c.globalAlpha = a; fn(); c.restore(); fn(); }}
// typed text: shows the characters whose key time has passed; returns [shown, done, caretX]
function typed(id, x, y, t, col = TXT, align = "left", colourize = null) {{
  const [text, , , role] = LINES[id], ks = KT[id]; let n = 0; while (n < ks.length && t >= ks[n]) n++;
  c.font = F[role]; c.textAlign = "left"; c.textBaseline = "alphabetic"; const full = c.measureText(text).width, x0 = align === "center" ? x - full / 2 : x;
  const s = text.slice(0, n); if (colourize) colourize(s, x0, y); else {{ c.fillStyle = col; c.fillText(s, x0, y); }}
  return [n, n >= text.length, x0 + c.measureText(s).width, ks[ks.length - 1]];
}}
function caret(x, y, h, t, on = true) {{ if (!on || Math.floor(t * 4.8) % 2) return; c.fillStyle = ORG; c.fillRect(x + 6, y - h * .78, h * .5, h * .9); }}
function termLine(id, x, y, t) {{ return typed(id, x, y, t, TXT, "left", (s, x0, yy) => {{
  const m = s.match(/^(.*?)(\\[(ok|!!|\\?\\?)\\]?)?$/); const main = m ? m[1] : s; c.fillStyle = id === "t1" || id === "b0" ? TXT : tx(.86); c.fillText(main, x0, yy);
  if (m && m[2]) {{ c.fillStyle = m[2].includes("ok") ? GRY : ORG; c.fillText(m[2], x0 + c.measureText(main).width, yy); }} }}); }}
function readout(rows, x, y, t, t0) {{ rows.forEach(([k, v, hot], i) => {{ const a = cubic(pr(t, t0 + i * .08, .3)); if (a <= 0) return; c.globalAlpha = a;
  mono(k, x, y + i * 44, 15, hot ? ORG : TXT); mono(v, x, y + i * 44 + 22, 15, GRY); c.globalAlpha = 1; }}); }}
function readoutRow(rows, y, t, t0) {{ rows.forEach((r, i) => readout([r], 80 + i * 300, y, t, t0 + i * .08)); }}
// ---------------- HUD
function hud(t, k) {{
  const fr = Math.round(t * 30), tc = [Math.floor(t / 60), Math.floor(t) % 60, fr % 30].map((v) => String(v).padStart(2, "0")).join(":");
  mono("POST-QUANTUM — A DEADLINE", 56, 70, 14); mono(`SC 0${{k + 1}}/05 · ${{SC[k][2]}}`, 1024, 96, 14, tx(.62), "right");
  mono(tc, 56, 1790, 14); c.fillStyle = (t * 2) % 1 < .25 ? ORG : GRY; c.fillRect(150, 1781, 8, 8);
  const hex = "0x" + Math.floor(hash(Math.floor(t * 2), 5) * 0xffffff).toString(16).toUpperCase().padStart(6, "0"); mono(`${{hex}} · 120 BPM · 30 FPS`, 1024, 1816, 14, tx(.62), "right");
  c.strokeStyle = tx(.45); c.lineWidth = 1.2; [[28, 28, 1, 1], [1052, 28, -1, 1], [28, 1892, 1, -1], [1052, 1892, -1, -1]].forEach(([x, y, sx, sy]) => {{ c.beginPath(); c.moveTo(x, y + 26 * sy); c.lineTo(x, y); c.lineTo(x + 26 * sx, y); c.stroke(); }});
  c.strokeStyle = GRY; [[540, 0, 540, 12], [540, 1920, 540, 1908], [0, 960, 12, 960], [1080, 960, 1068, 960]].forEach(([a, b, d, e]) => {{ c.beginPath(); c.moveTo(a, b); c.lineTo(d, e); c.stroke(); }});
}}
function caption(t) {{ const q = CAPS.find((q) => t >= q.start && t < q.end + .05); if (!q) return; c.font = '700 30px "JetBrains Mono"'; c.letterSpacing = "2px"; const s = q.text.toUpperCase(), w = c.measureText(s).width + 44;
  c.fillStyle = "rgba(11,11,11,.9)"; c.fillRect(540 - w / 2, 1632, w, 60); c.strokeStyle = tx(.18); c.lineWidth = 1; c.strokeRect(540 - w / 2, 1632, w, 60); c.fillStyle = TXT; c.textAlign = "center"; c.fillText(s, 540, 1673); c.letterSpacing = "0px"; }}
// ---------------- scenes (t is global time)
function s1(t) {{
  readout([["ORG", "CLOUDFLARE"], ["GOAL", "FULLY POST-QUANTUM", true]], 80, 180, t, -1);
  let last = null; ["b0", "b1", "b2", "b3"].forEach((id, i) => {{ const r = termLine(id, 80, 380 + i * 64, t); if (r[0] > 0) last = r; }});
  if (last && t < 4.6) caret(last[2], 380 + 3 * 64, 30, t);
  const lt = t; mono("DEADLINE", 540, 820, 30, TXT, "center", 8);
  const lock = 7.7; let val; if (lt < 1.4) val = null; else if (lt < lock) {{ const noise = 1 - pr(lt, 1.4, lock - 1.4); val = 2027 + Math.round((hash(Math.floor(lt * 15), 3) - .5) * 2 * (2 + 8 * noise)); }} else val = 2027;
  if (val !== null) {{ c.font = "320px Anton"; c.textAlign = "center"; c.textBaseline = "alphabetic";
    if (lt >= lock) glow(() => {{ c.fillStyle = ORG; c.fillText(String(val), 540, 1180); }}, 22 + 6 * Math.sin(lt * Math.PI * 2 * 2), .55); else {{ c.fillStyle = tx(lt < 4.6 ? .22 : 1); c.fillText(String(val), 540, 1180); }} }}
  if (lt > 8.2) {{ c.globalAlpha = cubic(pr(lt, 8.2, .5)); mono("(WAS 2029)", 540, 1250, 26, GRY, "center", 4); c.globalAlpha = 1; }}
  const ax = quint(pr(lt, 4.8, 1.4)), X = (y) => 100 + (y - 2025) * 176; c.strokeStyle = ORG; glow(() => {{ c.strokeStyle = ORG; c.lineWidth = 3; c.beginPath(); c.moveTo(100, 1380); c.lineTo(100 + 880 * ax, 1380); c.stroke(); }}, 8, .5);
  for (let y = 2025; y <= 2030; y++) if (ax >= (y - 2025) / 5) {{ c.strokeStyle = GRY; c.lineWidth = 1.5; c.beginPath(); c.moveTo(X(y), 1380); c.lineTo(X(y), 1400); c.stroke(); mono(String(y), X(y), 1430, 18, GRY, "center"); }}
  if (val !== null) {{ const mx = X(clamp(val, 2025, 2030)); c.strokeStyle = og(.6); c.lineWidth = 1; c.beginPath(); c.moveTo(mx, 1210); c.lineTo(mx, 1372); c.stroke(); glow(() => {{ c.fillStyle = ORG; c.beginPath(); c.arc(mx, 1380, 9, 0, 7); c.fill(); }}, 10, .7); }}
  readout([["STATUS", lt < lock ? "ESTIMATING" : "LOCKED", lt >= lock], ["SHIFT", lt < lock ? "---" : "−2 YEARS"], ["SOURCE", "CLOUDFLARE"]], 80, 1480, t, 5.0);
}}
function s2(t) {{
  const lt = t - 11; readout([["CH1", "NSA"], ["CH2", "CISA"], ["CH3", "ONCD"]].map((r) => r), 80, 180, t, 11.1);
  const gx0 = 80, gx1 = 1000, gy0 = 420, gy1 = 1500; c.lineWidth = 1;
  for (let i = 0; i <= 8; i++) {{ c.strokeStyle = i === 0 || i === 8 || i === 4 ? "rgba(110,110,110,.55)" : "rgba(110,110,110,.25)"; c.beginPath(); c.moveTo(gx0 + (gx1 - gx0) * i / 8, gy0); c.lineTo(gx0 + (gx1 - gx0) * i / 8, gy1); c.stroke(); }}
  for (let j = 0; j <= 12; j++) {{ c.strokeStyle = j === 0 || j === 12 || j === 6 ? "rgba(110,110,110,.55)" : "rgba(110,110,110,.25)"; c.beginPath(); c.moveTo(gx0, gy0 + (gy1 - gy0) * j / 12); c.lineTo(gx1, gy0 + (gy1 - gy0) * j / 12); c.stroke(); }}
  const amp = 30 + 25 * Math.sin(lt * 1.3), cy = 960, wave = (x) => cy + Math.sin(x / 920 * Math.PI * 4 + lt * 3) * amp;
  glow(() => {{ c.strokeStyle = ORG; c.lineWidth = 3; c.beginPath(); for (let x = gx0; x <= gx1; x += 6) {{ const y = wave(x); x === gx0 ? c.moveTo(x, y) : c.lineTo(x, y); }} c.stroke(); }}, 12, .55);
  // Anton words typed, then drawn in 6 px strips nudged by the same sine (a calm warp)
  const off = document.createElement("canvas"); off.width = 1080; off.height = 520; const o = off.getContext("2d"); const keep = c;
  ["o0", "o1"].forEach((id, i) => {{ const [text] = LINES[id], ks = KT[id]; let n = 0; while (n < ks.length && t >= ks[n]) n++; o.font = F.anton; o.textAlign = "center"; o.fillStyle = TXT; o.fillText(text.slice(0, n), 540, 210 + i * 220); }});
  const warp = 6 + 10 * pr(lt, 4, 4); for (let x = 0; x < 1080; x += 6) {{ const dy = Math.sin(x / 920 * Math.PI * 4 + lt * 3) * warp; c.drawImage(off, x, 0, 6, 520, x, 520 + dy, 6, 520); }}
  const r0 = typed("o2", 540, 1180, t, TXT, "center"), r1 = typed("o3", 540, 1290, t, TXT, "center");
  if (r0[0] > 0) caret(r1[0] > 0 ? r1[2] : r0[2], r1[0] > 0 ? 1290 : 1180, 104, t, !(r1[1] && lt > 9.2));
  if (lt > 6.6) {{ c.globalAlpha = cubic(pr(lt, 6.6, .4)); mono("— JOINT STATEMENT, QUOTED BY CLOUDFLARE", 540, 1390, 18, GRY, "center", 2); c.globalAlpha = 1; }}
  readout([["SIGNAL", "CALM (ILLUSTRATIVE)", true], ["THREAT", "NOT IMMEDIATE"]], 80, 1530, t, 11.4);
}}
function s3(t) {{
  const lt = t - 21; readout([["MODE", "RECORD", true], ["PAYLOAD", "ENCRYPTED"]], 80, 180, t, 21.1);
  typed("t0", 80, 400, t, GRY); const p = termLine("t1", 80, 480, t); if (!(t > 23.2)) caret(p[2], 480, 56, t);
  ["t2", "t3", "t4"].forEach((id, i) => termLine(id, 80, 580 + i * 56, t));
  const a = typed("t5", 80, 1080, t, TXT), b = typed("t6", 80, 1200, t, ORG);
  if (a[0] > 0) {{ glow(() => {{}}, 1, 0); caret(b[0] > 0 ? b[2] : a[2], b[0] > 0 ? 1200 : 1080, 104, t); }}
  readout([["OPEN", "LATER", true], ["SOURCE", "CLOUDFLARE"]], 80, 1480, t, 22.0);
}}
function s4(t) {{
  const lt = t - 30; readout([["BODY", "NIST · US STANDARDS"], ["RELEASED", "AUG 2024", true]], 80, 180, t, 30.1);
  ["THREE FINAL", "STANDARDS"].forEach((w, wi) => {{ c.save(); c.beginPath(); c.rect(0, 330 + wi * 150, 1080, 150); c.clip(); c.font = "140px Anton"; c.textAlign = "left"; let x = 80;
    for (let i = 0; i < w.length; i++) {{ const q = quint(pr(lt, .2 + wi * .25 + i * .06, .85)); c.fillStyle = TXT; c.fillText(w[i], x, 460 + wi * 150 + (1 - q) * 160); x += c.measureText(w[i]).width; }} c.restore(); }});
  [1.6, 2.1, 2.6].forEach((t0, i) => {{ const on = lt >= t0, y = 760 + i * 120, a = cubic(pr(lt, 1.2 + i * .15, .4)); c.globalAlpha = a;
    const beatOn = lt > 3.1 && lt < 6.6 && Math.floor(lt * 2) % 3 === i; if (on) {{ c.fillStyle = og(lt - t0 < .5 || beatOn ? .4 : .14); c.fillRect(80 + (beatOn ? -10 : 0), y - 52, 920 + (beatOn ? 20 : 0), 80); }} mono(on ? `[ STANDARD 0${{i + 1}} ]` : `  STANDARD 0${{i + 1}}  `, 104, y, 40, on ? ORG : TXT, "left", 3, 700);
    mono(on ? "FINAL" : "...", 976, y, 30, on ? TXT : GRY, "right", 3); c.globalAlpha = 1; }});
  if (lt > 6.5) {{ c.fillStyle = "rgba(11,11,11,.9)"; c.fillRect(0, 1140, 1080, 300); c.save(); c.beginPath(); c.rect(0, 1150, 1080, 280); c.clip();
    const q = quint(pr(lt, 6.6, .85)); c.font = "150px Anton"; c.textAlign = "center"; glow(() => {{ c.fillStyle = ORG; c.fillText("USE THEM NOW.", 540, 1380 + (1 - q) * 240); }}, 18, .45); c.restore(); }}
  readout([["STATUS", "FINAL"], ["ADVICE", lt > 6.6 ? "USE THEM NOW" : "---", lt > 6.6], ["SOURCE", "NIST"]], 80, 1480, t, 31.0);
}}
function s5(t) {{
  const lt = t - 40; if (lt < 6.35) {{
    const a = typed("e0", 80, 820, t, TXT), b = typed("e1", 80, 940, t, TXT), d = typed("e2", 80, 1060, t, ORG);
    const cur = d[0] > 0 ? [d, 1060] : b[0] > 0 ? [b, 940] : [a, 820]; caret(cur[0][2], cur[1], 104, t, a[0] > 0 || Math.floor(t * 4.8) % 2 === 0);
    if (lt > 5.4) {{ c.globalAlpha = cubic(pr(lt, 5.4, .4)); mono("— THE FIRST STEP, PER NIST", 80, 1170, 18, GRY, "left", 2); c.globalAlpha = 1; }}
  }} else {{ const r = typed("e3", 540, 960, t, TXT, "center"); caret(r[2], 960, 40, t);
    if (lt > 7.6) {{ c.globalAlpha = cubic(pr(lt, 7.6, .4)); mono("POST-QUANTUM — A DEADLINE · 2026", 540, 1030, 20, GRY, "center", 3); c.globalAlpha = 1; }} }}
}}
const SCN = [s1, s2, s3, s4, s5];
function post(t, fr) {{
  const g = GLITCH.find((x) => t >= x && t < x + .22); if (g !== undefined) {{ const k = 1 - (t - g) / .22, f = Math.floor(t * 30), n = 4 + Math.floor(hash(f, 1) * 8);
    for (let i = 0; i < n; i++) {{ const y = hash(f, i * 3) * 1920, h = (10 + hash(f, i * 3 + 1) * 90) * k, dx = (hash(f, i * 3 + 2) - .5) * 160 * k; c.drawImage(cv, 0, y, 1080, h, dx, y, 1080, h); }}
    c.save(); c.globalCompositeOperation = "lighter"; c.globalAlpha = .18 * k; c.drawImage(cv, 10 * k, 0); c.drawImage(cv, -10 * k, 0); c.restore(); }}
  const vg = c.createRadialGradient(540, 960, 540, 540, 960, 1100); vg.addColorStop(0, "rgba(0,0,0,0)"); vg.addColorStop(1, "rgba(0,0,0,.63)"); c.fillStyle = vg; c.fillRect(0, 0, 1080, 1920);
  for (let i = 0; i < 1600; i++) {{ c.fillStyle = hash(i, fr * 2) > .5 ? "rgba(255,255,255,.045)" : "rgba(0,0,0,.07)"; c.fillRect(hash(i, fr) * 1080, hash(i + 5, fr) * 1920, 2, 2); }}
}}
function render(t) {{
  const fr = Math.round(t * 30); let k = SC.findIndex(([s, d]) => t >= s && t < s + d); if (k < 0) k = 4;
  c.setTransform(1, 0, 0, 1, 0, 0); c.fillStyle = BG; c.fillRect(0, 0, 1080, 1920);
  SCN[k](t); caption(t); post(t, fr); hud(t, k);
  const fb = pr(t, 47.8, 1.2); if (fb > 0) {{ c.fillStyle = `rgba(0,0,0,${{fb}})`; c.fillRect(0, 0, 1080, 1920); }}
}}
const tl = gsap.timeline({{paused: true}}); const proxy = {{t: 0}};
tl.to(proxy, {{t: 49, duration: 49, ease: "none", onUpdate: () => render(proxy.t)}}, 0);
window.__timelines = window.__timelines || {{}}; window.__timelines["main"] = tl;
Promise.all(["190px Anton", '104px "Instrument Serif"', 'italic 104px "Instrument Serif"', '30px "JetBrains Mono"', '700 30px "JetBrains Mono"'].map((f) => document.fonts.load(f))).then(() => render(proxy.t));
render(0);
</script></body></html>'''
(W / "index.html").write_text(html)
print("ok", len(SFX), "sfx")
