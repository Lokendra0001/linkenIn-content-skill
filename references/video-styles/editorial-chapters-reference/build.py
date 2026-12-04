"""Builds the post-quantum video in the Editorial Chapters style (references/video-styles/editorial-chapters.md), 4:5."""
import sys, pathlib

W = pathlib.Path(sys.argv[1])
CAPS = (W / "caps.json").read_text()
A, B, NEU = "#4FD1A5", "#E9845A", "#B9B3A8"
a = lambda t: f'<em class="sa">{t}</em>'          # side A: Cloudflare
b = lambda t: f'<em class="sb">{t}</em>'          # side B: the quantum threat

# scene: id, start, dur, counter, label, date, headline, cards [(tag, colour, html)], sources, meter (0..1)
SCENES = [
    ("01", 0, 11, "PROLOGUE", None, None, None, [], "SOURCES · CLOUDFLARE", .55),
    ("02", 11, 10, "01 / 03", "CHAPTER 01 — THE AGENCIES", "JOINT STATEMENT", "No threat, <i>yet.</i>",
     [("US AGENCIES", NEU, 'NSA, CISA and ONCD see no "immediate and widespread" threat to current cryptography.'),
      ("NOTE", NEU, f"The joint statement is quoted by {a('Cloudflare')}.")],
     "SOURCES · JOINT STATEMENT · CLOUDFLARE", .8),
    ("03", 21, 9, "02 / 03", "CHAPTER 02 — THE RISK", "TODAY → LATER", "Recorded now, <i>opened later.</i>",
     [("QUANTUM THREAT", B, f"Encrypted traffic can be {b('recorded today')}."),
      ("WHY START EARLY", A, f"And {b('opened later')}, {a('Cloudflare')} says.")],
     "SOURCES · CLOUDFLARE", .35),
    ("04", 30, 10, "03 / 03", "CHAPTER 03 — THE STANDARDS", "AUG 2024", "Three standards. <i>Use them now.</i>",
     [("NIST", NEU, "Aug 2024: NIST, the US standards body, released three final standards."),
      ("NIST", NEU, f"Its advice: {a('use them now.')}")],
     "SOURCES · NIST", .6),
    ("05", 40, 9, "END", None, None, None, [], "SOURCES · NIST", .7),
]


def cards(sid, cs):
    return "".join(f'''<div class="card c{sid}"><span class="pill" style="color:{col};border-color:{col}">{tag}</span><p>{t}</p></div>'''
                   for tag, col, t in cs)


def scene(s):
    sid, start, dur, counter, label, date, head, cs, src, _ = s
    if sid == "01":
        body = f'''<div class="opener" id="op1"><div class="l1">A deadline moved.</div><div class="l2"><i>Two years sooner.</i></div></div>
<div class="key" id="key1">
 <div class="krow kr1"><i class="kd" style="background:{A};box-shadow:0 0 18px {A}"></i><div><div class="kn sa">Cloudflare</div><div class="kl" style="color:{A}">FULLY POST-QUANTUM · 2029 → 2027</div></div></div>
 <div class="krow kr1"><i class="kd" style="background:{B};box-shadow:0 0 18px {B}"></i><div><div class="kn sb">Quantum computers</div><div class="kl" style="color:{B}">THE FUTURE THREAT</div></div></div>
</div>'''
    elif sid == "05":
        body = f'''<div class="lab" id="lab5">EPILOGUE — THE FIRST STEP</div>
<h2 class="head" id="q5">Where do you <i>start?</i></h2>
{cards(sid, [("NIST", NEU, "Find where you use vulnerable algorithms."), ("NIST", NEU, "Then plan to replace them.")])}
<div class="closing" id="cl5">Find it. <i>Replace it.</i></div>'''
    else:
        body = f'''<div class="lab" id="lab{sid}">{label}</div><div class="date" id="dt{sid}">{date}</div>
<h2 class="head" id="hd{sid}">{head}</h2>{cards(sid, cs)}'''
    return f'''<div id="scene-{sid}" class="clip scene" data-start="{start}" data-duration="{dur}" data-track-index="{2 + int(sid) % 2}">
<div class="counter">{counter}</div><div class="cards-col">{body}</div><div class="src" id="src{sid}">{src}</div></div>'''


html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1350">
<title>Post-quantum: 2029 to 2027 (editorial chapters)</title>
<link href="https://fonts.googleapis.com/css2?family=Space+Mono:wght@400;700&display=block" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
<style>
@font-face{{font-family:"Lora";src:url(assets/fonts/Lora-Variable.ttf) format("truetype");font-style:normal;font-weight:400 700}}
@font-face{{font-family:"Lora";src:url(assets/fonts/Lora-Italic-Variable.ttf) format("truetype");font-style:italic;font-weight:400 700}}
#root{{position:relative;width:1080px;height:1350px;overflow:hidden;background:#0B0F0E;color:#ECE8E1;font-family:"Lora",serif}}
.glow{{position:absolute;left:-380px;top:-420px;width:1200px;height:1200px;border-radius:50%;background:radial-gradient(closest-side,{A},transparent);opacity:.16}}
.warm{{position:absolute;left:0;right:0;bottom:0;height:40%;background:linear-gradient(0deg,#3A2418,transparent)}}
.grain{{position:absolute;inset:-40px;opacity:.035;z-index:40;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E%3Cfilter id='g'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='1.3' numOctaves='2'/%3E%3C/filter%3E%3Crect width='300' height='300' filter='url(%23g)'/%3E%3C/svg%3E")}}
.mono{{font-family:"Space Mono",monospace;text-transform:uppercase;letter-spacing:2px}}
.series{{position:absolute;left:64px;top:44px;font:700 22px "Space Mono";letter-spacing:2px;z-index:5}}
.series small{{display:block;font:400 16px "Space Mono";letter-spacing:2px;color:#8C948F;margin-top:4px}}
.hair{{position:absolute;left:64px;right:64px;top:116px;height:1px;background:#232D2A;z-index:5}}
.scene{{position:absolute;inset:0}}
.counter{{position:absolute;right:64px;top:44px;font:700 22px "Space Mono";letter-spacing:2px;color:#8C948F}}
.cards-col{{position:absolute;left:64px;right:64px;top:190px;display:flex;flex-direction:column;gap:26px}}
.lab{{font:700 20px "Space Mono";letter-spacing:2px;color:#8C948F}}
.date{{font:400 18px "Space Mono";letter-spacing:2px;color:#8C948F;margin-top:-14px}}
.head{{margin:6px 0 14px;font:500 84px/1.08 "Lora";letter-spacing:-.01em}}
.head i,.opener i,.closing i{{font-style:italic;font-weight:500}}
.card{{background:rgba(18,24,22,.92);border:1.5px solid #232D2A;border-radius:22px;padding:36px;display:flex;flex-direction:column;gap:18px}}
.pill{{align-self:flex-start;font:700 17px "Space Mono";letter-spacing:2px;border:1.6px solid;border-radius:999px;padding:6px 16px}}
.card p{{margin:0;font:400 40px/56px "Lora"}}
em.sa{{color:{A};font-style:italic}}em.sb{{color:{B};font-style:italic}}
.opener{{margin-top:120px;font:500 104px/1.05 "Lora";letter-spacing:-.015em}}
.key{{margin-top:80px;display:flex;flex-direction:column;gap:34px}}
.krow{{display:flex;align-items:center;gap:26px}}.kd{{width:26px;height:26px;border-radius:50%;flex:none}}
.kn{{font:500 46px "Lora"}}.kl{{font:400 19px "Space Mono";letter-spacing:2px;margin-top:4px}}
.closing{{margin-top:22px;font:500 100px/1.05 "Lora";letter-spacing:-.015em}}
.src{{position:absolute;left:64px;top:1052px;font:400 18px "Space Mono";letter-spacing:2px;color:#8C948F}}
.meter{{position:absolute;left:0;right:0;top:1222px;height:100px;z-index:5}}
.meter .ml{{position:absolute;left:0;right:0;top:0;text-align:center;font:700 17px "Space Mono";letter-spacing:3px;color:#8C948F}}
.meter .line{{position:absolute;left:540px;top:49px;height:3px;background-image:radial-gradient(circle,rgba(236,232,225,.35) 1.2px,transparent 1.6px);background-size:10px 3px}}
.meter .dot{{position:absolute;left:527px;top:38px;width:26px;height:26px}}
.meter .dot i{{position:absolute;inset:0;border-radius:50%}}.meter .dot b{{position:absolute;inset:-12px;border-radius:50%;opacity:.35}}
.meter .dot span{{position:absolute;top:36px;left:-120px;width:266px;text-align:center;font:400 16px "Space Mono";letter-spacing:2px}}
.caps{{position:absolute;left:60px;right:60px;top:1094px;height:110px;z-index:25}}
.cap{{position:absolute;inset:0;display:flex;flex-wrap:wrap;justify-content:center;align-content:center;gap:6px 10px;opacity:0;font:700 30px/1.3 "Space Mono";text-transform:uppercase;letter-spacing:1px}}
.cw{{background:rgba(18,24,22,.92);color:#ECE8E1;padding:4px 12px;border-radius:8px;border:1px solid #232D2A}}
.black{{position:absolute;inset:0;background:#000;opacity:0;z-index:30}}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="53.0" data-width="1080" data-height="1350">
<div class="glow" id="glow"></div><div class="warm"></div>
<div class="series">CLOUDFLARE × QUANTUM<small>A DEADLINE IN CHAPTERS</small></div><div class="hair"></div>
{"".join(scene(s) for s in SCENES)}
<div class="meter clip" id="meter" data-start="0" data-duration="49" data-track-index="6"><div class="ml">THE HEAD START</div><div class="line" id="mline"></div>
 <div class="dot" id="dA"><b style="background:{A}" id="hA"></b><i style="background:{A};box-shadow:0 0 16px {A}"></i><span style="color:{A}">CLOUDFLARE</span></div>
 <div class="dot" id="dB"><b style="background:{B}" id="hB"></b><i style="background:{B};box-shadow:0 0 16px {B}"></i><span style="color:{B}">QUANTUM</span></div></div>
<div class="caps clip" id="caps" data-start="0" data-duration="49" data-track-index="5" data-track-kind="captions"></div>
<div class="black clip" id="black" data-start="0" data-duration="49" data-track-index="7"></div>
<div class="grain clip" id="grain" data-start="0" data-duration="49" data-track-index="8"></div>
<div id="end-card-host" data-composition-id="end-card" data-composition-src="compositions/end-card.html" data-start="49.0" data-duration="4.0" data-track-index="9" data-width="1080" data-height="1350"></div>
<audio id="music" src="assets/audio/music.wav" data-start="0" data-duration="53.0" data-volume="0.5"></audio>
<audio id="voice" src="assets/audio/voice.wav" data-start="0" data-duration="49.0" data-volume="1"></audio>
{"".join(f'<audio id="sw{i}" src="assets/sfx/swell.mp3" data-start="{t}" data-duration="1.5" data-volume="0.35"></audio>' for i, t in enumerate((10.7, 20.7, 29.7, 39.7)))}
<audio id="ec-click" src="assets/sfx/click.mp3" data-start="51.05" data-duration="0.37" data-volume="0.8"></audio>
</div>
<script>
const tl = gsap.timeline({{paused: true}});
const CAPS = {CAPS};
const SC = {[[s[0], s[1], s[2], s[9]] for s in SCENES]};
const IN = (sel, t, dy = 22) => tl.fromTo(sel, {{opacity: 0, y: dy}}, {{opacity: 1, y: 0, duration: .9, ease: "power3.out"}}, t);
// ambient life: the glow breathes, the meter dots pulse out of sync, the grain moves
tl.fromTo("#glow", {{opacity: .12}}, {{opacity: .2, duration: 3, ease: "sine.inOut", yoyo: true, repeat: 16}}, 0);
tl.fromTo("#hA", {{scale: 1}}, {{scale: 1.5, duration: 1.3, ease: "sine.inOut", yoyo: true, repeat: 37}}, 0);
tl.fromTo("#hB", {{scale: 1.5}}, {{scale: 1, duration: 1.7, ease: "sine.inOut", yoyo: true, repeat: 28}}, 0);
tl.fromTo("#grain", {{x: 0, y: 0}}, {{x: 37, y: -29, duration: 49, ease: "steps(367)"}}, 0);
gsap.set("#mline", {{xPercent: -50}});
// the meter glides to each chapter's value over 2 s, never jumps
const spread = (v) => 70 + v * 330;
gsap.set("#dA", {{x: -spread(SC[0][3])}}); gsap.set("#dB", {{x: spread(SC[0][3])}}); gsap.set("#mline", {{width: 2 * spread(SC[0][3])}});
SC.forEach(([sid, st, dur, v], k) => {{
  if (k > 0) {{
    tl.to("#dA", {{x: -spread(v), duration: 2, ease: "sine.inOut"}}, st).to("#dB", {{x: spread(v), duration: 2, ease: "sine.inOut"}}, st)
      .to("#mline", {{width: 2 * spread(v), duration: 2, ease: "sine.inOut"}}, st);
    tl.fromTo(`#scene-${{sid}}`, {{opacity: 0}}, {{opacity: 1, duration: .7, ease: "sine.inOut"}}, st);
  }}
  if (k < SC.length - 1) tl.to(`#scene-${{sid}}`, {{opacity: 0, duration: .7, ease: "sine.inOut"}}, st + dur - .7);
  tl.fromTo(`#src${{sid}}`, {{opacity: 0}}, {{opacity: 1, duration: .8, ease: "power3.out"}}, st + Math.min(dur - 2, 7.6));
}});
// prologue: the opener is on screen at frame 0 (thumbnail), then the key
IN("#op1 .l2", 1.2); tl.fromTo(".kr1", {{opacity: 0, y: 22}}, {{opacity: 1, y: 0, duration: .9, ease: "power3.out", stagger: 2.6}}, 3.0);
// chapters: label 0.1 s, headline 0.5 s, cards about 2.8 s apart from 1.6 s
["02", "03", "04"].forEach((sid) => {{ const st = SC.find((s) => s[0] === sid)[1];
  IN(`#lab${{sid}}`, st + .1, 16); IN(`#dt${{sid}}`, st + .3, 16); IN(`#hd${{sid}}`, st + .5);
  tl.fromTo(`.c${{sid}}`, {{opacity: 0, y: 24}}, {{opacity: 1, y: 0, duration: .9, ease: "power3.out", stagger: 2.8}}, st + 1.6); }});
// epilogue
IN("#lab5", 40.1, 16); IN("#q5", 40.5);
tl.fromTo(".c05", {{opacity: 0, y: 24}}, {{opacity: 1, y: 0, duration: .9, ease: "power3.out", stagger: 2.8}}, 41.8);
IN("#cl5", 45.6, 26);
tl.fromTo("#black", {{opacity: 0}}, {{opacity: 1, duration: 1.5, ease: "sine.inOut"}}, 47.5);
// captions: Space Mono uppercase on the card fill
CAPS.forEach((c, i) => {{
  const g = document.createElement("div"); g.className = "cap";
  c.text.split(/\\s+/).filter(Boolean).forEach((w) => {{ const s = document.createElement("span"); s.className = "cw"; s.textContent = w; g.appendChild(s); }});
  document.getElementById("caps").appendChild(g);
  tl.fromTo(g, {{opacity: 0}}, {{opacity: 1, duration: .15, ease: "power2.out"}}, c.start).to(g, {{opacity: 0, duration: .1}}, Math.max(c.start + .2, c.end - .1));
}});
window.__timelines = window.__timelines || {{}}; window.__timelines["main"] = tl;
</script></body></html>'''
(W / "index.html").write_text(html)
print("ok")
