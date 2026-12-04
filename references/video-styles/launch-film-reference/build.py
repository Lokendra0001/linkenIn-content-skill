"""Builds the post-quantum video in the Launch Film style (references/video-styles/launch-film.md), 4:5, 100 BPM.
Arc mapped to the news: hook (the deadline) -> problem lines (the agencies) -> feature 1 (the risk) ->
feature 2 (the standards) -> outcome (the first step) + the Cloudflare lockup."""
import sys, pathlib

W = pathlib.Path(sys.argv[1])
CAPS = (W / "caps.json").read_text()
G, GH, BG = "#1F6B4A", "#4CD08F", "#06140F"
CK = '<svg viewBox="0 0 24 24"><path d="M6 12.5l4 4 8-9" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"/></svg>'
LOCK = '<svg viewBox="0 0 24 24"><rect x="5" y="11" width="14" height="10" rx="2.5" fill="#0E1C16"/><path d="M8 11V8a4 4 0 018 0v3" fill="none" stroke="#0E1C16" stroke-width="2.2"/></svg>'
tag = lambda tid, txt, style: f'<div class="tag" id="{tid}" style="{style}"><i></i>{txt}</div>'
check = lambda cid, txt, sub: f'''<div class="step" id="{cid}"><div class="ring"><b class="spin"></b><b class="ok">{CK}</b></div><div><div class="st">{txt}</div><div class="ss">{sub}</div></div></div>'''
SFX = [("whoosh", c - .45, .3) for c in (11, 21, 30, 40)] + [
    ("click", 3.0, .3), ("pop", 7.7, .35), ("pop", 8.6, .4),
    *[("click-soft", t, .25) for t in (11.2, 12.6, 13.6, 14.9, 16.7, 18.2)],
    ("whoosh-short", 21.6, .3), ("click", 23.3, .3), ("click", 23.9, .3), ("click", 24.5, .3), ("pop", 25.6, .3), ("click", 26.8, .3), ("pop", 27.3, .35), ("pop", 27.9, .35),
    ("whoosh-short", 30.6, .3), ("ping", 32.9, .25), ("ping", 33.6, .25), ("ping", 34.3, .25), ("pop", 34.6, .3), ("chime", 37.0, .25), ("pop", 37.5, .35),
    ("whoosh-short", 40.6, .3), ("typing", 42.0, .25), ("ping", 43.9, .25), ("ping", 44.9, .25), ("ping", 45.9, .25), ("impact-bass-2", 46.9, .35), ("chime", 47.0, .25), ("pop", 47.9, .35)]

html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1350">
<title>Post-quantum: 2029 to 2027 (launch film)</title>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&display=block" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
<style>
@font-face{{font-family:"Jakarta";src:url(assets/fonts/PlusJakartaSans-Variable.ttf) format("truetype");font-weight:200 800}}
#root{{position:relative;width:1080px;height:1350px;overflow:hidden;background:{BG};color:#fff;font-family:"Jakarta",sans-serif}}
#bg{{position:absolute;inset:0}}
.scene{{position:absolute;inset:0}}
.lab{{position:absolute;left:60px;top:96px;font:500 18px "JetBrains Mono";letter-spacing:.18em;color:rgba(255,255,255,.62)}}.lab b{{color:{GH};font-weight:500}}
.h{{position:absolute;left:60px;right:60px;top:140px;font-weight:750;font-size:80px;line-height:1.02;letter-spacing:-.04em}}
.hero{{position:absolute;left:0;right:0;top:330px;text-align:center;font-weight:800;font-size:120px;line-height:.98;letter-spacing:-.045em}}
.hero em{{font-style:normal;color:{GH}}}
.card{{position:absolute;left:60px;right:60px;background:#F7F9F8;color:#0E1C16;border-radius:26px;box-shadow:0 40px 90px rgba(0,0,0,.55),0 8px 24px rgba(0,0,0,.35),inset 0 1px 0 #fff;padding:34px 38px}}
.ch{{display:flex;align-items:center;justify-content:space-between;padding-bottom:20px;border-bottom:1px solid #E2E9E5;margin-bottom:18px}}
.ch b{{font-weight:800;font-size:28px;letter-spacing:-.02em}}.ill{{font:500 15px "JetBrains Mono";letter-spacing:.14em;color:#5F6F68}}
.pill{{display:inline-block;border-radius:999px;padding:7px 16px;font-weight:700;font-size:20px;white-space:nowrap}}
.p-warn{{background:#FCEBD9;color:#A85A16}}.p-ok{{background:#DDF3E7;color:#1E9E62}}.p-grey{{background:#E9EFEC;color:#5F6F68}}
.row{{display:flex;align-items:center;gap:18px;padding:16px 0;border-bottom:1px solid #E2E9E5}}.row:last-child{{border-bottom:0}}
.row .ic{{width:46px;height:46px;border-radius:12px;background:#E9EFEC;display:grid;place-items:center}}.row .ic svg{{width:26px;height:26px}}
.row .tx{{flex:1;font-weight:650;font-size:26px}}.row .tx small{{display:block;font-weight:500;font-size:18px;color:#5F6F68;margin-top:2px}}
.flip{{position:relative;width:200px;height:40px}}.flip .pill{{position:absolute;right:0;top:0}}
.tag{{position:absolute;display:flex;align-items:center;gap:10px;background:{BG};border:1.5px solid #2E8F63;border-radius:999px;padding:12px 22px;font:500 19px "JetBrains Mono";letter-spacing:.14em;color:#fff;
  box-shadow:0 0 0 6px rgba(31,107,74,.18),0 0 30px rgba(76,208,143,.25);z-index:5}}.tag i{{width:10px;height:10px;border-radius:50%;background:{GH};box-shadow:0 0 10px {GH}}}
.lines{{position:absolute;left:60px;right:60px;top:170px;display:flex;flex-direction:column;gap:22px}}
.ln{{font-weight:650;font-size:64px;letter-spacing:-.03em;line-height:1.05;color:#fff}}.ln.cf{{color:{GH}}}
.step{{display:flex;align-items:center;gap:20px;padding:16px 0;border-bottom:1px solid #E2E9E5}}.step:last-child{{border-bottom:0}}
.ring{{position:relative;width:34px;height:34px;flex:none}}.ring .spin{{position:absolute;inset:0;border-radius:50%;border:3px solid #E2E9E5;border-top-color:#5F6F68}}
.ring .ok{{position:absolute;inset:0;border-radius:50%;background:#1E9E62;display:grid;place-items:center}}.ring .ok svg{{width:22px;height:22px}}
.st{{font-weight:700;font-size:28px;letter-spacing:-.01em}}.ss{{font-weight:500;font-size:18px;color:#5F6F68;margin-top:2px}}
.big{{font-weight:800;font-size:36px;letter-spacing:-.02em;margin-top:22px;padding:22px 26px;border-radius:18px;background:#DDF3E7;color:#14653F}}
.field{{border:1.5px solid #E2E9E5;border-radius:16px;padding:18px 22px;font-weight:600;font-size:28px;min-height:76px;margin-bottom:12px;background:#fff}}
.field .label{{display:block;font:500 15px "JetBrains Mono";letter-spacing:.14em;color:#5F6F68;margin-bottom:6px}}
.caret{{display:inline-block;width:3px;height:30px;background:#1E9E62;vertical-align:-5px;margin-left:2px}}
.lock{{position:absolute;left:0;right:0;top:420px;display:flex;flex-direction:column;align-items:center;gap:34px}}
.lockup{{display:flex;align-items:center;gap:32px}}.lockup img{{height:110px}}.lockup b{{font-weight:800;font-size:108px;letter-spacing:-.045em}}
.status{{font-weight:650;font-size:40px;color:rgba(255,255,255,.82);letter-spacing:-.02em}}
.url{{display:flex;align-items:center;gap:14px;padding:16px 28px;border-radius:999px;background:rgba(255,255,255,.06);border:1px solid rgba(255,255,255,.22);font-weight:650;font-size:30px}}
.url i{{width:12px;height:12px;border-radius:50%;background:{GH};box-shadow:0 0 10px {GH}}}.url span{{opacity:.6}}
.caps{{position:absolute;left:60px;right:60px;top:1150px;height:80px;z-index:20}}
.cap{{position:absolute;inset:0;display:flex;justify-content:center;align-items:center;opacity:0}}
.cap span{{background:rgba(31,107,74,.92);border:1px solid #2E8F63;border-radius:999px;padding:12px 28px;font-weight:700;font-size:34px;letter-spacing:-.01em}}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="53.0" data-width="1080" data-height="1350">
<canvas id="bg" class="clip" width="1080" height="1350" data-start="0" data-duration="49" data-track-index="1"></canvas>

<div id="scene-01" class="clip scene" data-start="0" data-duration="11" data-track-index="2">
 <div class="lab" id="l1" style="left:0;right:0;top:260px;text-align:center"><b>00</b> — CLOUDFLARE · POST-QUANTUM</div>
 <div class="hero" id="hero">Fully<br>post-quantum<br>by <em>2027.</em></div>
 <div class="card" id="dl" style="top:780px;left:200px;right:200px;padding:26px 32px">
  <div class="row" style="border:0;padding:0"><div class="ic">{LOCK}</div><div class="tx">Fully post-quantum<small>Cloudflare's deadline</small></div>
   <div class="flip"><span class="pill p-warn" id="old">2029</span><span class="pill p-ok" id="new">2027</span></div></div></div>
 {tag("t1", "2 YEARS SOONER", "left:50%;top:930px;margin-left:-150px")}
</div>

<div id="scene-02" class="clip scene" data-start="11" data-duration="10" data-track-index="3">
 <div class="lab" id="l2"><b>US AGENCIES</b> — JOINT STATEMENT</div>
 <div class="lines">{"".join(f'<div class="ln{" cf" if i == 5 else ""}" id="ln{i}">{t}</div>' for i, t in enumerate(["US agencies see", "no immediate", "and widespread threat", "to current cryptography.", "In a joint statement,", "quoted by Cloudflare."]))}</div>
</div>

<div id="scene-03" class="clip scene" data-start="21" data-duration="9" data-track-index="2">
 <div class="lab" id="l3"><b>01</b> — THE RISK</div>
 <div class="h" id="h3">Recorded today.<br>Opened later.</div>
 <div class="card" id="c3" style="top:400px">
  <div class="ch" id="c3h"><b>Encrypted traffic</b><span class="ill">ILLUSTRATIVE</span></div>
  {"".join(f'<div class="row r3"><div class="ic">{LOCK}</div><div class="tx">Encrypted session<small>sent today</small></div><div class="flip"><span class="pill p-grey a3">Recorded</span><span class="pill p-warn b3">Stored</span></div></div>' for _ in range(3))}
  <div class="row r3x" id="later" style="background:#FCEBD9;border-radius:16px;padding:16px 18px;margin-top:10px;border:0"><div class="tx" style="color:#A85A16">Later: the stored traffic can be opened</div><span class="pill p-warn" style="background:#fff">Opened later</span></div>
 </div>
 {tag("t3a", "RECORDED TODAY", "left:80px;top:1080px")}{tag("t3b", "OPENED LATER", "right:80px;top:1080px")}
</div>

<div id="scene-04" class="clip scene" data-start="30" data-duration="10" data-track-index="3">
 <div class="lab" id="l4"><b>02</b> — THE STANDARDS</div>
 <div class="h" id="h4">Three final standards.<br>Use them now.</div>
 <div class="card" id="c4" style="top:400px">
  <div class="ch" id="c4h"><b>NIST · US standards body</b><span class="pill p-grey" id="aug">August 2024</span></div>
  {check("s41", "Final standard", "released by NIST")}{check("s42", "Final standard", "released by NIST")}{check("s43", "Final standard", "released by NIST")}
  <div class="big" id="adv">NIST's advice: use them now.</div>
 </div>
 {tag("t4", "USE THEM NOW", "right:90px;top:1060px")}
</div>

<div id="scene-05" class="clip scene" data-start="40" data-duration="9" data-track-index="2">
 <div id="s5a">
 <div class="lab" id="l5"><b>03</b> — THE FIRST STEP.</div>
 <div class="h" id="h5">Find it. Plan it.<br>Replace it.</div>
 <div class="card" id="c5" style="top:400px">
  <div class="field" id="fld"><span class="label">NIST · FIRST STEP</span><span id="typed"></span><span class="caret" id="caret"></span></div>
  {check("s51", "Find", "where you use vulnerable algorithms")}{check("s52", "Plan", "the replacement")}{check("s53", "Replace", "vulnerable algorithms")}
 </div></div>
 <div class="lock" id="lock"><div class="lockup" id="lk"><img src="assets/logos/cloudflare.png" alt="Cloudflare" id="lkimg"><b>Cloudflare</b></div>
  <div class="status" id="lkst">Fully post-quantum by 2027</div><div class="url" id="lkurl"><i></i>cloudflare.com <span>→</span></div></div>
</div>

<div class="caps clip" id="caps" data-start="0" data-duration="49" data-track-index="5" data-track-kind="captions"></div>
<div id="end-card-host" data-composition-id="end-card" data-composition-src="compositions/end-card.html" data-start="49.0" data-duration="4.0" data-track-index="9" data-width="1080" data-height="1350"></div>
<audio id="music" src="assets/audio/music.wav" data-start="0" data-duration="53.0" data-volume="0.16"></audio>
<audio id="voice" src="assets/audio/voice.wav" data-start="0" data-duration="49.0" data-volume="1"></audio>
{"".join(f'<audio id="fx{i}" src="assets/sfx/{f}.mp3" data-start="{round(t, 3)}" data-duration="{1.4 if f == "typing" else 0.6}" data-volume="{v}"></audio>' for i, (f, t, v) in enumerate(SFX))}
<audio id="ec-click" src="assets/sfx/click.mp3" data-start="51.05" data-duration="0.37" data-volume="0.8"></audio>
</div>
<script>
const tl = gsap.timeline({{paused: true}});
const CAPS = {CAPS};
const Q = "power4.out", C = "power3.out";
const blurIn = (s, t, d = 1.1) => tl.fromTo(s, {{opacity: 0, filter: "blur(26px)", y: 14, scale: 1.02}}, {{opacity: 1, filter: "blur(0px)", y: 0, scale: 1, duration: d, ease: Q}}, t);
const rise = (s, t, dy = 24, d = .65, st = 0) => tl.fromTo(s, {{opacity: 0, y: dy}}, {{opacity: 1, y: 0, duration: d, ease: Q, stagger: st}}, t);
const cardRise = (s, t) => tl.fromTo(s, {{opacity: 0, y: 90, scale: .97}}, {{opacity: 1, y: 0, scale: 1, duration: 1.1, ease: Q}}, t);
const pop = (s, t) => tl.fromTo(s, {{opacity: 0, scale: .55, y: 10}}, {{opacity: 1, scale: 1, y: 0, duration: .55, ease: "back.out(1.6)"}}, t);
const out = (s, t) => tl.to(s, {{opacity: 0, filter: "blur(16px)", scale: .985, duration: .45, ease: "power2.in"}}, t);
const push = (s, t, d) => tl.fromTo(s, {{scale: 1}}, {{scale: 1.035, duration: d, ease: "sine.inOut"}}, t);
const flip = (a, b, t) => {{ tl.to(a, {{opacity: 0, scale: .6, duration: .45, ease: C}}, t); pop(b, t + .1); }};
const checkStep = (s, t) => {{ rise(s, t, 20, .5); tl.fromTo(`${{s}} .spin`, {{rotation: 0}}, {{rotation: 360, duration: .5, ease: "none"}}, t + .1);
  tl.fromTo(`${{s}} .ok`, {{opacity: 0, scale: .4}}, {{opacity: 1, scale: 1, duration: .4, ease: "back.out(1.6)"}}, t + .6); }};
gsap.set(".ok, #new, .b3", {{opacity: 0}});

// background: diagonal dashed lines, two bright bands sweeping, a drifting green glow, a vignette
const bg = document.getElementById("bg"), g = bg.getContext("2d");
function drawBg(t) {{
  g.setTransform(1, 0, 0, 1, 0, 0); g.fillStyle = "{BG}"; g.fillRect(0, 0, 1080, 1350);
  const gx = 540 + Math.sin(t * .23) * 260, gy = 600 + Math.cos(t * .17) * 200, rg = g.createRadialGradient(gx, gy, 0, gx, gy, 700);
  rg.addColorStop(0, "rgba(31,107,74,.42)"); rg.addColorStop(1, "rgba(31,107,74,0)"); g.fillStyle = rg; g.fillRect(0, 0, 1080, 1350);
  const lines = (alpha, w, glow) => {{ g.save(); g.translate(540, 675); g.rotate(-35 * Math.PI / 180); g.strokeStyle = `rgba(31,107,74,${{alpha}})`; g.lineWidth = w;
    if (glow) {{ g.shadowColor = "{GH}"; g.shadowBlur = 12; g.strokeStyle = `rgba(76,208,143,${{alpha}})`; }}
    g.setLineDash([140, 40]); for (let y = -1100; y <= 1100; y += 26) {{ g.lineDashOffset = -(t * 40 + y * 3.1); g.beginPath(); g.moveTo(-1100, y); g.lineTo(1100, y); g.stroke(); }} g.restore(); }};
  g.globalAlpha = 1; lines(.55, 1.2, false);
  const endLift = t > 46.9 ? Math.min(1, (t - 46.9) / 1) : 0;
  [[150, 0], [95, 700]].forEach(([v, off]) => {{ const x = ((t * v + off) % 2200) - 560; g.save(); g.beginPath(); g.moveTo(x, 0); g.lineTo(x + 220, 0); g.lineTo(x + 220 - 800, 1350); g.lineTo(x - 800, 1350); g.closePath(); g.clip(); lines(.95, 1.4, true); g.restore(); }});
  if (endLift) {{ g.save(); g.globalAlpha = endLift * .6; g.beginPath(); g.arc(540, 640, 420, 0, 7); g.clip(); lines(.9, 1.4, true); g.restore(); }}
  const vg = g.createRadialGradient(540, 675, 300, 540, 675, 900); vg.addColorStop(0, "rgba(3,10,7,0)"); vg.addColorStop(1, "rgba(3,10,7,.85)"); g.fillStyle = vg; g.fillRect(0, 0, 1080, 1350);
}}
const proxy = {{t: 0}}; tl.to(proxy, {{t: 49, duration: 49, ease: "none", onUpdate: () => drawBg(proxy.t)}}, 0);

// 1 hook: the headline is on screen at frame 0; the deadline card flips 2029 -> 2027 with the voice
rise("#l1", .1, 14, .6); push("#hero", 0, 10.5); cardRise("#dl", 2.8); flip("#old", "#new", 7.7); pop("#t1", 8.6); out("#scene-01", 10.55);
// 2 problem: story lines appear dim, then whiten one at a time with the voice
rise("#l2", 11.1, 14, .6);
[11.2, 12.6, 13.6, 14.9, 16.7, 18.2].forEach((t, i) => {{ tl.fromTo(`#ln${{i}}`, {{opacity: 0, y: 14, color: "rgba(255,255,255,.4)"}}, {{opacity: 1, y: 0, duration: .6, ease: C}}, 11.3 + i * .12);
  tl.to(`#ln${{i}}`, {{color: i === 5 ? "{GH}" : "#ffffff", duration: .7, ease: C}}, t); }});
gsap.set(".ln", {{color: "rgba(255,255,255,.4)"}}); out("#scene-02", 20.55);
// 3 feature 1: the risk card builds, sessions go Recorded -> Stored, the "later" panel lands, tags pop
rise("#l3", 21.1, 14); blurIn("#h3", 21.25); cardRise("#c3", 21.6); rise("#c3h", 22.15, 14, .6); push("#c3", 22.7, 6.8);
rise(".r3", 23.3, 30, .65, .6); [0, 1, 2].forEach((i) => flip(`.r3:nth-of-type(${{i + 2}}) .a3`, `.r3:nth-of-type(${{i + 2}}) .b3`, 25.6 + i * .15));
rise("#later", 26.8, 30); pop("#t3a", 27.3); pop("#t3b", 27.9); out("#scene-03", 29.55);
// 4 feature 2: three standards check through, the advice lands
rise("#l4", 30.1, 14); blurIn("#h4", 30.25); cardRise("#c4", 30.6); rise("#c4h", 31.15, 14, .6); push("#c4", 31.7, 7.8);
checkStep("#s41", 32.3); checkStep("#s42", 33.0); checkStep("#s43", 33.7); pop("#aug", 34.6); rise("#adv", 37.0, 30, .8); pop("#t4", 37.5); out("#scene-04", 39.55);
// 5 outcome: the first step is typed, the three steps check, then the Cloudflare lockup
rise("#l5", 40.1, 14); blurIn("#h5", 40.25); cardRise("#c5", 40.6); rise("#fld", 41.2, 14, .6);
const TXT = "Find where you use vulnerable algorithms", ty = {{n: 0}}, typed = document.getElementById("typed");
tl.fromTo(ty, {{n: 0}}, {{n: TXT.length, duration: TXT.length / 30, ease: "none", onUpdate: () => {{ typed.textContent = TXT.slice(0, Math.round(ty.n)); }}}}, 42.0);
tl.fromTo("#caret", {{opacity: 1}}, {{opacity: 0, duration: .3, ease: "steps(1)", repeat: 13, yoyo: true}}, 41.2);
checkStep("#s51", 43.3); checkStep("#s52", 44.3); checkStep("#s53", 45.3); out("#s5a", 46.5);
tl.fromTo("#lkimg", {{opacity: 0, scale: .6, rotation: -90}}, {{opacity: 1, scale: 1, rotation: 0, duration: 1.0, ease: Q}}, 46.9);
blurIn("#lk b", 47.1, .9); rise("#lkst", 47.5, 18); pop("#lkurl", 47.9);
// captions on a dark green pill
CAPS.forEach((q) => {{ const d = document.createElement("div"); d.className = "cap"; const s = document.createElement("span"); s.textContent = q.text; d.appendChild(s);
  document.getElementById("caps").appendChild(d); tl.fromTo(d, {{opacity: 0, y: 10}}, {{opacity: 1, y: 0, duration: .2, ease: C}}, q.start).to(d, {{opacity: 0, duration: .12}}, Math.max(q.start + .2, q.end - .12)); }});
window.__timelines = window.__timelines || {{}}; window.__timelines["main"] = tl;
drawBg(0);
</script></body></html>'''
(W / "index.html").write_text(html)
print("ok")
