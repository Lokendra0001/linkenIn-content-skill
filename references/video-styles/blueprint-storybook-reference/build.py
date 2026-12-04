"""Builds the post-quantum video in the Blueprint x Storybook style (references/video-styles/blueprint-storybook.md)."""
import json, random, sys, pathlib

W = pathlib.Path(sys.argv[1])
CAPS = (W / "caps.json").read_text()
INK, RED, RED_D, BLUSH, GREEN, GREEN_L, PAPER = "#3B2A20", "#E5523F", "#9C2E22", "#F7A08E", "#4E8A55", "#7FB77E", "#FBF6EA"
NAVY, GRID, LINE, CORAL = "#0F1640", "#1C2A6B", "#E8ECFF", "#E0645A"


def torn(seed, n=14, j=1.6):
    """A torn-paper edge as a clip-path polygon (percent points with small random bites)."""
    r = random.Random(seed)
    pts = [(i * 100 / n, r.uniform(0, j)) for i in range(n + 1)]
    pts += [(100 - r.uniform(0, j * .6), i * 100 / 6) for i in range(1, 6)]
    pts += [(100 - i * 100 / n, 100 - r.uniform(0, j * 2)) for i in range(n + 1)]
    pts += [(r.uniform(0, j * .6), 100 - i * 100 / 6) for i in range(1, 6)]
    return "polygon(" + ",".join(f"{x:.1f}% {y:.1f}%" for x, y in pts) + ")"


def wob(seed, x1, y1, x2, y2, k=6, amp=2.0):
    """A hand-drawn line: points along the segment with a small seeded offset, as a smooth path."""
    r = random.Random(seed)
    pts = [(x1 + (x2 - x1) * i / k + (r.uniform(-amp, amp) if 0 < i < k else 0),
            y1 + (y2 - y1) * i / k + (r.uniform(-amp, amp) if 0 < i < k else 0)) for i in range(k + 1)]
    d = f"M{pts[0][0]:.1f} {pts[0][1]:.1f}"
    for a, b in zip(pts, pts[1:]):
        d += f" Q{a[0]:.1f} {a[1]:.1f} {(a[0]+b[0])/2:.1f} {(a[1]+b[1])/2:.1f}"
    return d + f" L{pts[-1][0]:.1f} {pts[-1][1]:.1f}"


def rect(seed, x, y, w, h, amp=1.5):
    return " ".join(wob(seed + i, *s, k=4, amp=amp) for i, s in enumerate(
        [(x, y, x + w, y), (x + w, y, x + w, y + h), (x + w, y + h, x, y + h), (x, y + h, x, y)]))


def mascot(mid, x, eyes="normal", prop="", scale=1.0, outline=False):
    """The padlock mascot, standing with its feet on y=0 of its group (placed at the floor line)."""
    fill = "none" if outline else RED
    ink = LINE if outline else INK
    sw = 2.5 if outline else 4
    if eyes == "wide":
        e = (f'<circle cx="-28" cy="-108" r="12" fill="{PAPER}" stroke="{ink}" stroke-width="3"/><circle cx="28" cy="-108" r="12" fill="{PAPER}" stroke="{ink}" stroke-width="3"/>'
             f'<circle cx="-28" cy="-106" r="6" fill="{ink}"/><circle cx="28" cy="-106" r="6" fill="{ink}"/>')
    elif eyes == "happy":
        e = f'<path d="M-38 -106 q10 -12 20 0 M18 -106 q10 -12 20 0" fill="none" stroke="{ink}" stroke-width="4" stroke-linecap="round"/>'
    else:
        e = (f'<circle cx="-28" cy="-108" r="8" fill="{ink}"/><circle cx="28" cy="-108" r="8" fill="{ink}"/>'
             + ("" if outline else '<circle cx="-25" cy="-111" r="2.6" fill="#fff"/><circle cx="31" cy="-111" r="2.6" fill="#fff"/>'))
    face = "" if outline else (f'<ellipse cx="-50" cy="-88" rx="11" ry="6" fill="{BLUSH}"/><ellipse cx="50" cy="-88" rx="11" ry="6" fill="{BLUSH}"/>')
    smile = f'<path d="M-13 -90 q13 11 26 0" fill="none" stroke="{ink}" stroke-width="{sw}" stroke-linecap="round"/>'
    return f'''<g transform="translate({x} 0) scale({scale})"><g id="{mid}" class="mascot">
  <path d="M-30 -42 L-34 -4 M30 -42 L34 -4" stroke="{ink}" stroke-width="{sw+1}" stroke-linecap="round" fill="none"/>
  <path d="M-46 -2 q12 -8 22 0 M24 -2 q12 -8 22 0" stroke="{ink}" stroke-width="{sw}" stroke-linecap="round" fill="none"/>
  <path d="M-46 -158 v-34 a46 46 0 0 1 92 0 v34" fill="none" stroke="{ink}" stroke-width="{18 if not outline else 3}" stroke-linecap="round"/>
  {'' if outline else f'<path d="M-46 -158 v-34 a46 46 0 0 1 92 0 v34" fill="none" stroke="#D9CDBB" stroke-width="10" stroke-linecap="round"/>'}
  <path d="{rect(sum(map(ord, mid)), -78, -160, 156, 120, 1.2)}" fill="{fill}" stroke="{ink}" stroke-width="{sw}" stroke-linejoin="round"/>
  {'' if outline else f'<path d="M-74 -62 h148 v18 h-148z" fill="{RED_D}" opacity=".35"/>'}
  <path class="arm-l" d="M-76 -96 q-26 6 -36 26" stroke="{ink}" stroke-width="{sw+1}" fill="none" stroke-linecap="round"/>
  {prop}
  <g class="eyes">{e}</g>{face}{smile}
</g></g>'''


PROPS = {
    "flag": f'<path d="M76 -96 q22 -6 30 -34" stroke="{INK}" stroke-width="5" fill="none" stroke-linecap="round"/>'
            f'<path d="M106 -128 L106 -250" stroke="{INK}" stroke-width="5" stroke-linecap="round"/>'
            f'<path class="flagcloth" d="M106 -250 q40 -14 80 0 q-4 22 0 46 q-40 -14 -80 0z" fill="{GREEN_L}" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/>'
            f'<path d="M128 -230 l12 12 l22 -24" stroke="{INK}" stroke-width="5" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
    "magnifier": f'<path d="M76 -96 q24 -4 34 -26" stroke="{INK}" stroke-width="5" fill="none" stroke-linecap="round"/>'
                 f'<circle cx="138" cy="-158" r="34" fill="#E9F1F5" fill-opacity=".7" stroke="{INK}" stroke-width="5"/>'
                 f'<path d="M114 -134 L100 -112" stroke="{INK}" stroke-width="9" stroke-linecap="round"/>',
    "none": f'<path d="M76 -96 q26 6 36 26" stroke="{INK}" stroke-width="5" fill="none" stroke-linecap="round"/>',
}


def frame(n, title, look):
    acc = RED if look == "a" else CORAL
    col = INK if look == "a" else LINE
    return f'''<div class="tag {look}"><span>{n:02d} · {title}</span><svg class="ul" viewBox="0 0 400 14" preserveAspectRatio="none"><path class="dr" pathLength="1" d="{wob(n*7, 2, 7, 396, 8, 8, 2.4)}" stroke="{acc}" stroke-width="4" fill="none" stroke-linecap="round"/></svg></div>
<div class="badge"><svg viewBox="0 0 80 80"><circle cx="40" cy="40" r="30" fill="none" stroke="{col}" stroke-opacity=".18" stroke-width="7"/>
<circle class="arc" pathLength="1" cx="40" cy="40" r="30" fill="none" stroke="{acc}" stroke-width="7" stroke-linecap="round" transform="rotate(-90 40 40)"/></svg><b style="color:{col}">{n}/5</b></div>'''


def storybook_bg(seed):
    return f'''<div class="wall"></div><svg class="floor" viewBox="0 0 1080 300" preserveAspectRatio="none">
<rect x="0" y="0" width="1080" height="300" fill="#7A5A3A"/><rect x="0" y="0" width="1080" height="16" fill="#E8D9BE"/>
<path d="{wob(seed, 0, 16, 1080, 16, 10, 1)}" stroke="{INK}" stroke-width="3" fill="none"/>
{''.join(f'<path d="{wob(seed+i, 0, 16+y, 1080, 16+y, 10, 1.2)}" stroke="#5F4329" stroke-width="3" fill="none"/>' for i, y in enumerate((70, 135, 205)))}
{''.join(f'<path d="{wob(seed+30+i, x, a, x+4, b, 3, 1)}" stroke="#5F4329" stroke-width="3" fill="none"/>' for i, (x, a, b) in enumerate(((140,16,86),(520,16,86),(880,16,86),(330,86,151),(760,86,151),(90,151,221),(610,151,221),(980,151,221))))}
</svg><div class="paper-tex"></div>'''


def blueprint_bg(seed):
    return f'''<div class="bp-grid"></div><div class="bp-tex"></div><svg class="full" viewBox="0 0 1080 1350"><g filter="url(#wbB)">
<path class="dr border" pathLength="1" d="{rect(seed, 40, 40, 1000, 1270, 2.2)}" stroke="{LINE}" stroke-opacity=".55" stroke-width="2.5" fill="none"/></g></svg>'''


def paper_label(lid, x, y, w, h, html, seed, tape=True, rot=-1.5, extra=""):
    return f'''<div class="plw" id="{lid}" style="left:{x}px;top:{y}px;width:{w}px;height:{h}px"><div class="pl-rot" style="rotate:{rot}deg">
<div class="pl" style="clip-path:{torn(seed)}">{html}</div>{'<i class="tape"></i>' if tape else ''}{extra}</div></div>'''


def title_block(n, topic, src):
    return f'''<div class="tblock" id="tb{n}"><div>sheet 0{n} · {topic}</div><div>source: {src}</div></div>'''


years = list(range(2025, 2031))
X = lambda y: 120 + (y - 2025) * 168

# ---------------------------------------------------------------- scene 1: blueprint, the deadline
s1 = f'''<div id="scene-01" class="clip scene bp" data-start="0" data-duration="11.7" data-track-index="2">
{blueprint_bg(11)}{frame(1, "the new deadline", "b")}
<h1 class="mono-h" id="h1">fully post-quantum:<br><span class="c">2029 → 2027</span></h1>
<div class="spec" id="spec1"><div class="spec-h">cloudflare · the plan</div><div class="spec-logo"><img src="assets/logos/cloudflare.png" alt="Cloudflare"></div></div>
<svg class="full" viewBox="0 0 1080 1350"><g filter="url(#wbB)" fill="none" stroke-linecap="round" stroke-linejoin="round">
 <path class="dr s1spec" pathLength="1" d="{rect(21, 64, 470, 380, 170, 1.4)}" stroke="{LINE}" stroke-width="2.5"/>
 <path class="dr s1spec" pathLength="1" d="{wob(22, 64, 524, 444, 524, 6, 1)}" stroke="{LINE}" stroke-width="2"/>
 <path class="dr" id="axis" pathLength="1" d="{wob(31, 90, 820, 1000, 820, 12, 1.5)}" stroke="{LINE}" stroke-width="3"/>
 {''.join(f'<circle class="node n{y}" cx="{X(y)}" cy="820" r="13" fill="{NAVY}" stroke="{CORAL if y == 2027 else LINE}" stroke-width="3"/>' for y in years)}
 <circle class="dr" id="was" pathLength="1" cx="{X(2029)}" cy="820" r="40" stroke="{LINE}" stroke-width="2.5"/>
 <path class="dr" id="xout" pathLength="1" d="{wob(41, X(2029)-34, 892, X(2029)+40, 862, 4, 1.5)}" stroke="{CORAL}" stroke-width="5"/>
 <path class="dr" id="conn" pathLength="1" d="M{X(2029)} 780 V700 H{X(2027)} V790" stroke="{CORAL}" stroke-width="4"/>
 <circle id="conndot" cx="{X(2027)}" cy="800" r="9" fill="{CORAL}"/>
 <path class="dr" id="dim" pathLength="1" d="M{X(2027)} 980 H{X(2029)} M{X(2027)} 966 V994 M{X(2029)} 966 V994" stroke="{LINE}" stroke-width="2"/>
 <g transform="translate(900 640)">{mascot("cameo1", 0, outline=True, scale=.75)}</g>
</g></svg>
{''.join(f'<div class="yr mono y{y}" style="left:{X(y)-60}px;top:850px">{y}</div>' for y in years)}
<div class="mono note" id="wasl" style="left:{X(2029)-70}px;top:900px">was 2029</div>
<div class="mono note cb" id="nowl" style="left:{X(2027)-150}px;top:652px">fully post-quantum</div>
<div class="mono note" id="diml" style="left:{X(2027)-30}px;top:1000px;width:400px">2 years sooner</div>
{title_block(1, "post-quantum", "cloudflare")}
</div>'''

# ---------------------------------------------------------------- scene 2: storybook, no panic yet
seals = [("nsa", "nsa.png"), ("cisa", "cisa.png"), ("oncd", "oncd.jpg")]
cards = "".join(
    f'''<div class="hang" id="hang{i}" style="left:{110 + i * 250}px;top:452px"><div class="pin"></div>
<div class="card" style="clip-path:{torn(50+i, 10, 2.5)}"><img src="assets/photos/{f}" alt="{n}"><b>{n}</b></div></div>''' for i, (n, f) in enumerate(seals))
s2 = f'''<div id="scene-02" class="clip scene sb" data-start="11" data-duration="10" data-track-index="3">
{storybook_bg(2)}{frame(2, "no panic yet", "a")}
{paper_label("lab2", 64, 150, 820, 190, '<h2 class="hand" id="h2">no immediate &amp; widespread threat</h2>', 2)}
<svg class="full" viewBox="0 0 1080 1350"><g filter="url(#wbA)" fill="none" stroke-linecap="round">
 <path class="dr" id="twine" pathLength="1" d="M60 440 Q 400 480 820 438" stroke="{INK}" stroke-width="3"/>
 <path class="dr" id="tick2" pathLength="1" d="M900 250 l26 28 l56 -64" stroke="{GREEN}" stroke-width="10"/>
 <path class="dr" id="arr2" pathLength="1" d="M760 900 q-60 40 -150 -10 m0 0 l20 -26 m-20 26 l30 8" stroke="{INK}" stroke-width="4"/>
 <g transform="translate(860 1053)">{mascot("m2", 0, "happy", PROPS["flag"])}</g>
</g></svg>
{cards}
<div class="hand note2" id="n2">joint statement</div>
<div class="src-floor" id="src2">source: joint statement, quoted by cloudflare</div>
</div>'''

# ---------------------------------------------------------------- scene 3: storybook, why start early
env = lambda i, x, y: f'''<g transform="translate({x} {y})"><g class="env" id="env{i}"><path d="{rect(60+i, -46, -30, 92, 60, 1.2)}" fill="{PAPER}" stroke="{INK}" stroke-width="3.5"/>
<path d="M-46 -30 L0 6 L46 -30" fill="none" stroke="{INK}" stroke-width="3"/><rect x="-12" y="4" width="24" height="18" rx="3" fill="{RED}" stroke="{INK}" stroke-width="2.5"/><path d="M-7 4 v-6 a7 7 0 0 1 14 0 v6" fill="none" stroke="{INK}" stroke-width="2.5"/></g></g>'''
cal = lambda cid, x, word, seed: f'''<g transform="translate({x} 560)"><g id="{cid}"><path d="{rect(seed, -110, -90, 220, 190, 1.4)}" fill="{PAPER}" stroke="{INK}" stroke-width="4"/>
<path d="M-110 -40 H110" stroke="{INK}" stroke-width="3"/><path d="M-110 -90 h220 v50 h-220z" fill="{RED}" opacity=".85"/>
<path d="M-60 -104 v28 M60 -104 v28" stroke="{INK}" stroke-width="6" stroke-linecap="round"/></g></g>'''
s3 = f'''<div id="scene-03" class="clip scene sb" data-start="21" data-duration="9.7" data-track-index="2">
{storybook_bg(3)}{frame(3, "why start early", "a")}
{paper_label("lab3", 64, 150, 760, 190, '<h2 class="hand" id="h3">recorded today, opened later</h2>', 3, rot=1.2)}
<svg class="full" viewBox="0 0 1080 1350"><g filter="url(#wbA)" stroke-linecap="round" stroke-linejoin="round">
 {cal("cal1", 190, "today", 71)}{cal("cal2", 880, "later", 72)}
 <g id="chest" transform="translate(330 1053)"><path d="{rect(81, -150, -170, 300, 170, 1.5)}" fill="#B07A45" stroke="{INK}" stroke-width="4"/>
  <path d="M-150 -120 H150 M-150 -60 H150" stroke="#7A5A3A" stroke-width="4" fill="none"/><rect x="-22" y="-138" width="44" height="40" rx="4" fill="#E8C66A" stroke="{INK}" stroke-width="3.5"/></g>
 <g transform="translate(330 883)"><g id="lid"><path d="{rect(82, -158, -46, 316, 46, 1.5)}" fill="#C48A52" stroke="{INK}" stroke-width="4"/></g></g>
 {env(1, 260, 700)}{env(2, 400, 700)}{env(3, 330, 640)}
 <g transform="translate(880 700)"><g id="key3"><circle cx="-34" cy="0" r="20" fill="#E8C66A" stroke="{INK}" stroke-width="4"/><path d="M-14 0 H44 M28 0 v16 M40 0 v12" stroke="{INK}" stroke-width="6" fill="none"/></g></g>
 <path class="dr" id="arr3" pathLength="1" d="M490 820 Q 640 640 760 700 m0 0 l-28 -14 m28 14 l-22 22" stroke="{INK}" stroke-width="4.5" fill="none"/>
 <g transform="translate(640 1053)">{mascot("m3", 0, "wide", PROPS["none"], .9)}</g>
</g></svg>
<div class="hand cal-word" style="left:110px;top:560px">today</div><div class="hand cal-word" style="left:800px;top:560px">later</div>
<div class="hand note3" id="n3a" style="left:150px;top:760px">stored now</div>
<div class="hand note3" id="n3b" style="left:560px;top:600px">opened later</div>
<div class="src-floor" id="src3">source: cloudflare</div>
</div>'''

# ---------------------------------------------------------------- scene 4: blueprint, the standards
doc = lambda i, x: f'''<g class="doc" id="doc{i}"><path class="dr d4" pathLength="1" d="M{x} 470 H{x+200} L{x+260} 530 V800 H{x} Z M{x+200} 470 V530 H{x+260}" stroke="{LINE}" stroke-width="2.5" fill="none"/>
<path class="dr d4l" pathLength="1" d="M{x+28} 520 H{x+150}" stroke="{CORAL}" stroke-width="4"/>
{''.join(f'<path class="dr d4l" pathLength="1" d="{wob(90+i*10+k, x+28, 580+k*44, x+228-(k%2)*50, 580+k*44, 4, .8)}" stroke="{LINE}" stroke-opacity=".45" stroke-width="2"/>' for k in range(4))}</g>'''
s4 = f'''<div id="scene-04" class="clip scene bp" data-start="30" data-duration="10.7" data-track-index="3">
{blueprint_bg(44)}{frame(4, "the standards", "b")}
<h1 class="mono-h" id="h4">three final standards,<br><span class="c">usable now</span></h1>
<svg class="full" viewBox="0 0 1080 1350"><g filter="url(#wbB)" fill="none" stroke-linecap="round" stroke-linejoin="round">
 {doc(1, 110)}{doc(2, 410)}{doc(3, 710)}
 <path class="dr" id="dim4" pathLength="1" d="M110 880 H970 M110 866 V894 M970 866 V894" stroke="{LINE}" stroke-width="2"/>
</g></svg>
{''.join(f'<div class="mono note dl" style="left:{x}px;top:810px">final · aug 2024</div>' for x in (110, 410, 710))}
<div class="mono note" id="diml4" style="left:110px;top:900px;width:860px;text-align:center">3 final standards · nist · august 2024</div>
<div class="stampw" id="stamp"><div class="stamp">use them now</div></div>
{title_block(4, "nist standards", "nist")}
</div>'''

# ---------------------------------------------------------------- scene 5: storybook, first step
ICONS = {
    "find": f'<circle cx="34" cy="30" r="20" fill="none" stroke="{INK}" stroke-width="5"/><path d="M48 46 L64 64" stroke="{INK}" stroke-width="8" stroke-linecap="round"/>',
    "plan": f'<rect x="12" y="8" width="52" height="64" rx="4" fill="{PAPER}" stroke="{INK}" stroke-width="4"/><rect x="26" y="2" width="24" height="12" rx="3" fill="#B07A45" stroke="{INK}" stroke-width="3"/><path d="M22 32 h32 M22 46 h32 M22 60 h20" stroke="{INK}" stroke-width="3.5" stroke-linecap="round"/>',
    "replace": f'<path d="M18 62 L46 34" stroke="{INK}" stroke-width="10" stroke-linecap="round"/><path d="M42 14 a18 18 0 1 0 22 22 l-12 -2 l-8 -8 z" fill="#C9D6E0" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/>',
}
steps = [("find", "01", "find where you use them"), ("plan", "02", "plan the replacement"), ("replace", "03", "replace vulnerable algorithms")]
s5_labels = "".join(paper_label(f"st{i}", 330, 420 + i * 175, 690, 140,
    f'<svg class="sic" viewBox="0 0 76 76">{ICONS[k]}</svg><div class="stxt"><b>{n}</b><span>{t}</span></div>'
    f'<svg class="stick" viewBox="0 0 80 60"><path class="dr tk5" pathLength="1" d="M8 32 l20 20 l44 -46" stroke="{GREEN}" stroke-width="9" fill="none" stroke-linecap="round" stroke-linejoin="round"/></svg>',
    100 + i, rot=(-1.2, 1.0, -0.6)[i]) for i, (k, n, t) in enumerate(steps))
s5 = f'''<div id="scene-05" class="clip scene sb" data-start="40" data-duration="9" data-track-index="2">
{storybook_bg(5)}{frame(5, "first step", "a")}
{paper_label("lab5", 64, 150, 860, 190, '<h2 class="hand" id="h5">find it. plan it. replace it.</h2>', 5)}
{s5_labels}
<svg class="full" viewBox="0 0 1080 1350"><g filter="url(#wbA)"><g id="m5wrap"><g transform="translate(170 1053)">{mascot("m5", 0, "normal", PROPS["magnifier"], .95)}</g></g></g></svg>
<div class="src-floor" id="src5">source: nist</div>
<div class="dark" id="dark"></div>
</div>'''

html = f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=1080, height=1350">
<title>Post-quantum: 2029 to 2027 (blueprint x storybook)</title>
<link rel="preconnect" href="https://fonts.googleapis.com"><link href="https://fonts.googleapis.com/css2?family=Caveat:wght@600;700&family=Space+Mono:wght@400;700&display=block" rel="stylesheet">
<script src="https://cdn.jsdelivr.net/npm/gsap@3.14.2/dist/gsap.min.js"></script>
<style>
#root{{position:relative;width:1080px;height:1350px;overflow:hidden;background:{NAVY};font-family:"Space Mono",monospace}}
.scene{{position:absolute;inset:0;overflow:hidden}}
.full{{position:absolute;inset:0;width:1080px;height:1350px}}
.dr{{stroke-dasharray:1;stroke-dashoffset:1}}
.sb{{background:#F3EBD9}}
.wall{{position:absolute;left:0;right:0;top:0;height:1053px;background:repeating-linear-gradient(45deg,#C9D6E0 0 58px,#F3EBD9 58px 96px,#F2D9B8 96px 154px,#F3EBD9 154px 192px,#D6E8D0 192px 250px,#F3EBD9 250px 288px);opacity:.55}}
.floor{{position:absolute;left:0;top:1053px;width:1080px;height:297px}}
.paper-tex{{position:absolute;inset:0;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='400' height='400'%3E%3Cfilter id='f'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' seed='4'/%3E%3CfeColorMatrix values='0 0 0 0 .23 0 0 0 0 .16 0 0 0 0 .12 0 0 0 .5 0'/%3E%3C/filter%3E%3Crect width='400' height='400' filter='url(%23f)'/%3E%3C/svg%3E");opacity:.35;mix-blend-mode:multiply}}
.bp{{background:{NAVY}}}
.bp-grid{{position:absolute;inset:0;background-image:linear-gradient({GRID} 2px,transparent 2px),linear-gradient(90deg,{GRID} 2px,transparent 2px),linear-gradient({GRID} 1px,transparent 1px),linear-gradient(90deg,{GRID} 1px,transparent 1px);background-size:200px 200px,200px 200px,40px 40px,40px 40px;background-position:-10px -10px}}
.bp-tex{{position:absolute;inset:0;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='600' height='600'%3E%3Cfilter id='f'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.012' numOctaves='3' seed='9'/%3E%3CfeColorMatrix values='0 0 0 0 .5 0 0 0 0 .6 0 0 0 0 1 0 0 0 .22 0'/%3E%3C/filter%3E%3Crect width='600' height='600' filter='url(%23f)'/%3E%3C/svg%3E");mix-blend-mode:screen}}
.grain{{position:absolute;inset:-40px;z-index:40;pointer-events:none;opacity:.10;mix-blend-mode:overlay;background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='300' height='300'%3E%3Cfilter id='g'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='1.4' numOctaves='2' seed='2'/%3E%3C/filter%3E%3Crect width='300' height='300' filter='url(%23g)'/%3E%3C/svg%3E")}}
.tag{{position:absolute;left:64px;top:58px;font:400 26px "Space Mono";z-index:5}}
.tag.a{{color:{INK}}}.tag.b{{color:{LINE}}}.tag .ul{{position:absolute;left:0;bottom:-14px;width:100%;height:14px}}
.badge{{position:absolute;right:64px;top:46px;width:68px;height:68px;z-index:5}}.badge svg{{width:100%;height:100%}}
.badge .arc{{stroke-dasharray:1;stroke-dashoffset:1}}
.badge b{{position:absolute;inset:0;display:grid;place-items:center;font:700 18px "Space Mono"}}
.mono-h{{position:absolute;left:64px;top:160px;margin:0;font:700 66px/1.12 "Space Mono";color:{LINE};letter-spacing:-.02em}}
.mono-h .c{{color:{CORAL}}}
.mono{{font-family:"Space Mono"}}
.yr{{position:absolute;width:120px;text-align:center;font:700 28px "Space Mono";color:{LINE}}}
.note{{position:absolute;font:400 26px "Space Mono";color:{LINE};width:300px}}
.note.cb{{color:{CORAL};font-weight:700;width:300px;text-align:center}}
.spec{{position:absolute;left:64px;top:470px;width:380px;height:170px}}
.spec-h{{position:absolute;left:22px;top:14px;font:400 24px "Space Mono";color:{LINE}}}
.spec-logo{{position:absolute;left:22px;top:66px;width:336px;height:88px;display:grid;place-items:center}}
.spec-logo img{{position:absolute;inset:0;width:100%;height:100%;object-fit:contain}}
.tblock{{position:absolute;right:64px;top:1030px;width:420px;border:2px solid {LINE};color:{LINE};font:400 24px/1.4 "Space Mono";z-index:4}}
.tblock div{{padding:8px 16px}}.tblock div+div{{border-top:2px solid {LINE};color:{CORAL}}}
.plw{{position:absolute;z-index:3}}.pl-rot{{position:absolute;inset:0;filter:drop-shadow(7px 9px 0 rgba(59,42,32,.18))}}
.pl{{position:absolute;inset:0;background:{PAPER};display:flex;align-items:center;padding:0 40px}}
.tape{{position:absolute;left:44%;top:-18px;width:120px;height:38px;background:rgba(242,217,184,.85);rotate:-4deg}}
.hand{{font:700 84px/1 "Caveat",cursive;color:{INK};margin:0}}
.hang{{position:absolute;width:210px;height:270px;z-index:3}}
.hang .pin{{position:absolute;left:92px;top:-26px;width:26px;height:56px;border-radius:5px 5px 2px 2px;background:#C89B6A;border:3px solid {INK};z-index:2}}
.hang .card{{position:absolute;inset:0;background:{PAPER};display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;filter:none}}
.hang .card img{{width:150px;height:150px;object-fit:contain}}.hang .card b{{font:700 30px "Space Mono";color:{INK}}}
.note2{{position:absolute;left:540px;top:930px;font-size:62px;z-index:3}}
.cal-word{{position:absolute;width:160px;text-align:center;font-size:60px;z-index:3}}
.note3{{position:absolute;font-size:58px;z-index:3}}
.src-floor{{position:absolute;left:64px;top:1278px;font:400 24px "Space Mono";color:{PAPER};z-index:4}}
.stampw{{position:absolute;left:300px;top:560px;width:480px;height:200px;display:grid;place-items:center;z-index:4}}
.stamp{{rotate:-10deg;font:700 52px "Space Mono";color:{CORAL};padding:24px 44px;border:5px solid {CORAL};border-radius:50%;outline:3px solid {CORAL};outline-offset:8px;background:rgba(15,22,64,.85)}}
.sic{{width:76px;height:76px;flex:none;margin-right:24px}}
.stxt{{display:flex;flex-direction:column;padding-right:96px}}.stxt b{{font:700 26px "Space Mono";color:{RED}}}.stxt span{{font:400 32px/1.2 "Space Mono";color:{INK}}}
.stick{{position:absolute;right:30px;top:40px;width:80px;height:60px}}
.dark{{position:absolute;inset:0;background:#0A0E2C;opacity:0;z-index:30}}
.wipe-edge{{position:absolute;left:0;top:0;width:10px;height:1350px;z-index:35}}
.wipe-edge i{{position:absolute;left:-4px;top:-130px;width:8px;height:1610px;rotate:13.5deg}}
.caps{{position:absolute;left:60px;right:60px;top:1112px;height:130px;z-index:25}}
.cap{{position:absolute;inset:0;display:flex;flex-wrap:wrap;justify-content:center;align-content:center;gap:6px 10px;opacity:0;font:700 40px/1.2 "Space Mono";text-transform:lowercase}}
.cw{{display:inline-block;background:{INK};color:{PAPER};padding:4px 12px;border-radius:3px}}
</style></head><body>
<div id="root" data-composition-id="main" data-start="0" data-duration="53.0" data-width="1080" data-height="1350">
<svg width="0" height="0" style="position:absolute"><defs>
 <filter id="wbA" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence id="tA" type="fractalNoise" baseFrequency="0.03" numOctaves="2" seed="1"/><feDisplacementMap in="SourceGraphic" scale="3"/></filter>
 <filter id="wbB" x="-5%" y="-5%" width="110%" height="110%"><feTurbulence id="tB" type="fractalNoise" baseFrequency="0.03" numOctaves="2" seed="1"/><feDisplacementMap in="SourceGraphic" scale="2"/></filter>
</defs></svg>
{s1}{s2}{s3}{s4}{s5}
<div class="wipe-edge" id="we1"><i style="background:{RED}"></i></div>
<div class="wipe-edge" id="we3"><i style="background:{CORAL}"></i></div>
<div class="wipe-edge" id="we4"><i style="background:{RED}"></i></div>
<div class="grain clip" id="grain" data-start="0" data-duration="49" data-track-index="6"></div>
<div class="caps clip" id="caps" data-start="0" data-duration="49" data-track-index="5" data-track-kind="captions"></div>
<div id="end-card-host" data-composition-id="end-card" data-composition-src="compositions/end-card.html" data-start="49.0" data-duration="4.0" data-track-index="9" data-width="1080" data-height="1350"></div>
<audio id="music" src="assets/audio/music.wav" data-start="0" data-duration="53.0" data-volume="0.22"></audio>
<audio id="voice" src="assets/audio/voice.wav" data-start="0" data-duration="49.0" data-volume="1"></audio>
{''.join(f'<audio id="fx{i}" src="assets/sfx/{f}.mp3" data-start="{t}" data-duration="0.6" data-volume="{v}"></audio>' for i, (f, t, v) in enumerate([
 ("click-soft", 1.0, .3), ("click-soft", 3.4, .3), ("blip", 6.6, .3), ("click-soft", 7.4, .3), ("blip", 8.6, .35), ("swish", 11.0, .5),
 ("click-soft", 12.4, .3), ("click-soft", 13.0, .3), ("click-soft", 13.6, .3), ("blip", 15.6, .35), ("click-soft", 17.0, .3),
 ("click-soft", 21.6, .3), ("thunk", 23.9, .5), ("thunk", 24.4, .5), ("thunk", 24.9, .5), ("thunk", 26.0, .45), ("blip", 27.4, .3),
 ("swish", 30.0, .5), ("click-soft", 31.6, .3), ("click-soft", 32.0, .3), ("click-soft", 32.4, .3), ("thunk", 37.0, .6),
 ("swish", 40.0, .5), ("click-soft", 42.0, .3), ("blip", 42.9, .3), ("click-soft", 43.5, .3), ("blip", 44.4, .3), ("click-soft", 45.1, .3), ("blip", 46.3, .3)]))}
<audio id="ec-click" src="assets/sfx/click.mp3" data-start="51.05" data-duration="1" data-volume="0.8"></audio>
</div>
<script>
const tl = gsap.timeline({{paused: true}});
const E = "sine.inOut";
const CAPS = {CAPS};
const draw = (s, t, d = .6, gap = 0) => tl.fromTo(s, {{strokeDashoffset: 1}}, {{strokeDashoffset: 0, duration: d, ease: E, stagger: gap}}, t);
const write = (s, t, d = 1) => tl.fromTo(s, {{clipPath: "inset(-20% 100% -20% 0)"}}, {{clipPath: "inset(-20% 0% -20% 0)", duration: d, ease: E}}, t);
const type = (s, t, d = .8, n = 20) => tl.fromTo(s, {{clipPath: "inset(-20% 100% -20% 0)"}}, {{clipPath: "inset(-20% 0% -20% 0)", duration: d, ease: `steps(${{n}})`}}, t);
const slide = (s, t, gap = .3, dy = 50) => tl.fromTo(s, {{y: dy, opacity: 0}}, {{y: 0, opacity: 1, duration: .5, ease: E, stagger: gap}}, t);
const fade = (s, t, d = .4) => tl.fromTo(s, {{opacity: 0}}, {{opacity: 1, duration: d, ease: E}}, t);
const loop = (s, t0, t1, from, to, per) => tl.fromTo(s, from, {{...to, duration: per, ease: E, yoyo: true, repeat: Math.max(1, Math.floor((t1 - t0) / per) - 1)}}, t0);
const breathe = (s, t0, t1) => loop(s, t0, t1, {{scaleY: 1, scaleX: 1}}, {{scaleY: 1.035, scaleX: .985}}, 1.1);
const blink = (s, times) => times.forEach((t) => tl.fromTo(s, {{scaleY: 1}}, {{scaleY: .1, duration: .07, ease: E, yoyo: true, repeat: 1}}, t));
gsap.set(".mascot", {{transformOrigin: "50% 100%"}}); gsap.set(".eyes", {{transformOrigin: "50% 50%"}});
const frameIn = (n, t0, dur) => {{ draw(`#scene-0${{n}} .tag .dr`, t0 + .1, .5); tl.fromTo(`#scene-0${{n}} .badge .arc`, {{strokeDashoffset: 1}}, {{strokeDashoffset: 0, duration: dur, ease: "none"}}, t0); }};
const wipe = (scene, edge, t) => {{
  tl.fromTo(scene, {{clipPath: "polygon(0% 0%, 0% 0%, -30% 100%, -30% 100%)"}}, {{clipPath: "polygon(0% 0%, 130% 0%, 100% 100%, -30% 100%)", duration: .7, ease: E}}, t);
  tl.fromTo(edge, {{x: -162, opacity: 1}}, {{x: 1242, duration: .7, ease: E}}, t).set(edge, {{opacity: 0}}, t + .7);
}};
gsap.set(".wipe-edge", {{opacity: 0}});
// the lines boil: the wobble noise changes every 4 frames (30 fps), stepped so every frame is reproducible
tl.to("#tA", {{attr: {{seed: 398}}, duration: 53, ease: "steps(397)"}}, 0);
tl.to("#tB", {{attr: {{seed: 398}}, duration: 53, ease: "steps(397)"}}, 0);
tl.fromTo("#grain", {{x: 0, y: 0}}, {{x: 37, y: -29, duration: 49, ease: "steps(367)"}}, 0);

// captions: the words of each chunk light up in mascot red as they are spoken
CAPS.forEach((c, i) => {{
  const g = document.createElement("div"); g.className = "cap"; const parts = c.text.split(/\\s+/).filter(Boolean);
  const total = parts.reduce((a, w) => a + w.length + 1, 0); let at = c.start;
  parts.forEach((w, j) => {{ const s = document.createElement("span"); s.className = "cw"; s.id = `cw-${{i}}-${{j}}`; s.textContent = w; g.appendChild(s);
    const d = (c.end - c.start) * (w.length + 1) / total;
    tl.fromTo(s, {{backgroundColor: "{INK}"}}, {{backgroundColor: "{RED}", duration: .06, ease: E}}, at).to(s, {{backgroundColor: "{INK}", duration: .1, ease: E}}, at + Math.max(.12, d)); at += d; }});
  document.getElementById("caps").appendChild(g);
  tl.fromTo(g, {{opacity: 0, y: 14}}, {{opacity: 1, y: 0, duration: .16, ease: E}}, c.start).to(g, {{opacity: 0, duration: .1, ease: E}}, Math.max(c.start + .2, c.end - .1));
}});

// 1 blueprint: the headline is on screen at frame 0; the timeline proves it
frameIn(1, 0, 11); draw("#scene-01 .border", 0, .8);
draw(".s1spec", .6, .6, .2); fade("#spec1 .spec-h", 1.0); slide("#spec1 .spec-logo", 1.3, 0, 30);
draw("#axis", 3.0, .9); tl.fromTo(".node", {{scale: 0, transformOrigin: "50% 50%"}}, {{scale: 1, duration: .3, ease: E, stagger: .12}}, 3.4);
slide(".yr", 3.4, .12, 20);
draw("#was", 6.0, .5); type("#wasl", 6.3, .5, 8); draw("#xout", 6.6, .3);
draw("#conn", 7.3, 1.0); fade("#conndot", 8.2, .2); type("#nowl", 8.3, .7, 18);
tl.fromTo(".n2027", {{fill: "{NAVY}"}}, {{fill: "{CORAL}", duration: .3, ease: E}}, 8.6);
draw("#dim", 9.3, .5); type("#diml", 9.6, .5, 14);
fade("#cameo1", 4.4, .5); breathe("#cameo1", 4.4, 11.7); fade("#tb1", 1.6, .4);
// 2 storybook (diagonal wipe in from blueprint)
wipe("#scene-02", "#we1", 11.0); frameIn(2, 11, 10);
write("#h2", 11.5, 1.1); fade("#lab2", 11.2, .3);
draw("#twine", 12.0, .5); slide(".hang", 12.4, .6, -40);
gsap.set(".hang", {{transformOrigin: "50% 0%"}}); loop(".hang", 13.6, 21, {{rotation: -1.6}}, {{rotation: 1.6}}, 1.4);
breathe("#m2", 11, 21); blink("#m2 .eyes", [14.2, 17.8, 20.1]); gsap.set(".flagcloth", {{transformOrigin: "0% 50%"}});
loop("#m2 .flagcloth", 11, 21, {{skewY: -3}}, {{skewY: 3}}, .7);
draw("#tick2", 15.5, .45); write("#n2", 16.6, .7); draw("#arr2", 17.2, .5); fade("#src2", 12.0, .4);
// 3 storybook (hard cut, same look)
frameIn(3, 21, 9); write("#h3", 21.3, 1.0);
slide("#cal1", 21.8, 0, 40); slide("#cal2", 22.2, 0, 40); fade(".cal-word", 22.4, .5);
breathe("#m3", 21, 30.7); blink("#m3 .eyes", [22.8, 27.6]);
tl.fromTo(".env", {{y: -520, opacity: 0}}, {{y: 0, opacity: 1, duration: .6, ease: E, stagger: .5}}, 23.3);
tl.to(".env", {{opacity: 0, duration: .25, ease: E, stagger: .5}}, 23.9);
tl.fromTo("#lid", {{rotation: -24, transformOrigin: "0% 100%"}}, {{rotation: 0, duration: .4, ease: E}}, 25.6);
write("#n3a", 25.8, .7); draw("#arr3", 26.4, .7);
tl.fromTo("#key3", {{opacity: 0, x: -30}}, {{opacity: 1, x: 0, duration: .5, ease: E}}, 27.0); loop("#key3", 27.5, 30.7, {{rotation: -6}}, {{rotation: 6}}, .8);
write("#n3b", 27.3, .8); fade("#src3", 21.4, .4);
// 4 blueprint (diagonal wipe in from storybook)
wipe("#scene-04", "#we3", 30.0); frameIn(4, 30, 10); draw("#scene-04 .border", 30.1, .7);
type("#h4", 30.4, 1.0, 22);
draw(".d4", 31.5, .7, .35); draw(".d4l", 32.3, .25, .06); fade(".dl", 34.2, .4);
draw("#dim4", 34.6, .6); type("#diml4", 35.0, .8, 36); fade("#tb4", 31.0, .4);
tl.fromTo("#stamp", {{scale: 1.25, opacity: 0}}, {{scale: 1, opacity: 1, duration: .3, ease: E}}, 36.8);
loop(".doc", 32, 40.7, {{y: 0}}, {{y: -6}}, 1.3);
// 5 storybook (diagonal wipe in from blueprint)
wipe("#scene-05", "#we4", 40.0); frameIn(5, 40, 9); write("#h5", 40.4, 1.1);
breathe("#m5", 40, 49); blink("#m5 .eyes", [41.2, 45.6]);
[0, 1, 2].forEach((i) => {{ const t = [42.0, 43.5, 45.1][i];
  slide(`#st${{i}}`, t, 0, 50); draw(`#st${{i}} .tk5`, t + .9, .4);
  tl.fromTo("#m5wrap", {{y: 0}}, {{y: -36, duration: .2, ease: E, yoyo: true, repeat: 1}}, t - .1);
  tl.to("#m5wrap", {{x: 0, y: [-0, -0, -0][i]}}, t); }});
tl.fromTo("#m5wrap", {{x: 0}}, {{x: 0}}, 40);
loop("#st0, #st1, #st2", 46.5, 48, {{rotation: -.5}}, {{rotation: .5}}, .75);
fade("#src5", 40.5, .4);
tl.fromTo("#dark", {{opacity: 0}}, {{opacity: 1, duration: 1, ease: E}}, 48.0);
window.__timelines = window.__timelines || {{}}; window.__timelines["main"] = tl;
</script></body></html>'''
(W / "index.html").write_text(html)
print("ok", len(html))
