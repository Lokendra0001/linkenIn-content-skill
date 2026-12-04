"""Code-drawn infographic: a JSON spec becomes HTML, and headless Chrome renders it to a PNG.

Step 08 uses it for a candidate that carries a `code_spec` (steps/08 section 4b). Every word is real text set in real fonts, so
spelling is exact, and the pictures are free, keyless assets instead of model drawings:

    icons8:<name>            Icons8 "3D Fluency" icon, e.g. icons8:server (free WITH a link to icons8.com: put
                             "Icons by Icons8" in the post, or buy their licence)
    fluent3d:<name>          Microsoft Fluent Emoji 3D icon (MIT), e.g. fluent3d:key, fluent3d:locked with key
    iconify:<set>:<name>     any Iconify icon (open-source sets), e.g. iconify:lucide:shield-check; single-colour
                             icons take the accent colour
    undraw:<slug or words>   unDraw illustration (free to use, no attribution), recoloured to the accent,
                             e.g. undraw:server-status_7viz or undraw:online security
    url:https://...          any image or SVG on the web (a press photo, an illustration you have rights to)
    a local path             a file you downloaded yourself (IconScout and similar need an account: download
                             the file there, then point at it)

    render  --spec spec.json --out out.png [--no-footer]    make the infographic (and print what was used)
    search  --q "server"                                     find names for fluent3d, iconify and undraw

Assets are cached in .cache/infographic-assets/. Fonts come from Google Fonts by name (spec `fonts`), so pick
them from references/typography-library.md. The spec is described in examples/README.md beside this file.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import html
import json
import re
from urllib.parse import quote
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from scripts.generation.assets.brand_footer import add_footer  # noqa: E402
from scripts.generation.assets.brand_logos import chrome_binary  # noqa: E402
from scripts.research.config_loader import DEFAULT_CONFIG_DIR, load_yaml  # noqa: E402
from scripts.utils.run_paths import SKILL_ROOT  # noqa: E402

CACHE = SKILL_ROOT / ".cache" / "infographic-assets"
FLUENT = "https://raw.githubusercontent.com/microsoft/fluentui-emoji/main/assets/{folder}/3D/{file}_3d.png"
ICONS8 = "https://img.icons8.com/3d-fluency/375/{name}.png"
ICONIFY = "https://api.iconify.design"
UNDRAW_SEARCH = "https://undraw.co/api/search?q="
UNDRAW_CDN = "https://cdn.undraw.co/illustration/{slug}.svg"
UNDRAW_PRIMARY = "#6c63ff"                       # unDraw's default accent, swapped for the spec's
MAX_BYTES = 15_000_000
W, H = 1080, 1350                                # 4:5, rendered at 2x

DEFAULT_THEME = {"bg": "#fbf8f1", "ink": "#14171c", "muted": "#5b6470", "accent": "#0f7a5a",
                 "accent_ink": "#ffffff", "soft": "#e6f1ec", "line": "#d9d4c7"}
DEFAULT_FONTS = {"heading": "Plus Jakarta Sans", "heading_weight": 800, "heading_italic": False,
                 "body": "Inter", "body_weights": "400;500;600;700", "mono": "JetBrains Mono"}


# The soft 3D look: gradient ground, soft-shadow cards and lifted icons instead of hard outlines.
SOFT3D = """
html,body{{background:linear-gradient(180deg,{bg} 0%,{soft} 100%)}}
section{{border-top:0;padding-top:6px}}
.sec-num{{border:0;border-radius:11px;background:linear-gradient(145deg,{accent},{ink});box-shadow:0 8px 16px rgba(20,40,90,.28),inset 0 1px 0 rgba(255,255,255,.35)}}
.ic,.ic-s{{filter:drop-shadow(0 12px 12px rgba(20,40,90,.24))}}
.stats .item,.panel .item,.top.boxed{{border:0;border-radius:24px;background:linear-gradient(160deg,#ffffff 0%,{soft} 130%);
  box-shadow:0 18px 34px rgba(20,40,90,.13),0 2px 4px rgba(20,40,90,.06),inset 0 1px 0 #fff}}
.strip{{border:0;border-radius:18px;background:linear-gradient(120deg,{accent},{ink});box-shadow:0 16px 28px rgba(20,40,90,.26),inset 0 1px 0 rgba(255,255,255,.25)}}
.num{{background:linear-gradient(145deg,{accent},{ink});box-shadow:0 6px 12px rgba(20,40,90,.3)}}
.chip{{border:0;box-shadow:0 8px 16px rgba(20,40,90,.12)}}
.card{{border:0;border-radius:22px;background:linear-gradient(160deg,#ffffff 0%,{soft} 140%);
  box-shadow:0 14px 28px rgba(20,40,90,.12),0 2px 4px rgba(20,40,90,.06),inset 0 1px 0 #fff}}
.path-node,.tl-dot{{box-shadow:0 8px 16px rgba(20,40,90,.28)}}
.source{{border-top:0}}
html,body{{background:radial-gradient(900px 700px at 105% -5%,{soft},transparent 60%),radial-gradient(800px 700px at -10% 55%,{soft},transparent 60%),linear-gradient(180deg,#ffffff 0%,{bg} 100%)}}
h1{{text-wrap:balance}}
.it-title,h2{{font-family:'{heading}',sans-serif}}
.panel.flow .item{{padding:30px 20px 20px;justify-content:flex-start}}
.panel.flow .item::before{{content:"";position:absolute;left:0;right:0;top:0;height:7px;border-radius:24px 24px 0 0;background:linear-gradient(90deg,{accent},{ink})}}
.panel.flow .ic{{height:var(--ic,110px);width:auto;max-width:80%;margin:4px auto 10px}}
.panel.flow .it-title{{text-align:center;width:100%}}
.panel.flow .bul{{margin-top:8px}}
.panel.flow .num{{left:auto;right:14px;top:16px;width:34px;height:34px;font-size:18px}}
.flow .item:not(:last-child)::after{{content:"";position:absolute;right:-17px;top:50%;width:14px;height:14px;border-top:3px solid {accent};border-right:3px solid {accent};transform:translateY(-50%) rotate(45deg);z-index:2}}
.side .item{{padding:22px 24px}}
.side .it-body{{flex:1}}
.side .ic{{filter:drop-shadow(0 16px 16px rgba(20,40,90,.28))}}
.sec-head .sec-num{{display:{numbers}}}
.chain{{display:flex;align-items:center;justify-content:center;gap:4px;margin-top:18px;width:100%}}
.chain .ch{{width:58px;height:58px;object-fit:contain;filter:drop-shadow(0 8px 8px rgba(20,40,90,.22))}}
.chain .dash{{flex:1;max-width:26px;border-top:3px dashed {accent}}}
.chain .brk{{font:800 22px '{body}';color:#e5484d;width:34px;height:34px;border-radius:50%;background:#fde0e0;display:grid;place-items:center}}
"""


# The whiteboard look: hand-drawn marker lines on white, sticky notes, handwritten type. The wobble is an SVG
# filter, so any single-colour line icon (iconify:lucide:...) becomes a marker sketch.
BOARD_THEME = {"bg": "#fdfdfb", "ink": "#1d2330", "muted": "#1d2330", "accent": "#d0362b", "accent_ink": "#ffffff",
               "soft": "#fff3a6", "line": "#1d2330", "highlight": "#ffd84d"}
BOARD_FONTS = {"heading": "Caveat", "heading_weight": 700, "body": "Patrick Hand", "body_weights": "400"}
BOARD_MARKERS = ["#1f5fd0", "#d0362b", "#15803d"]          # item colours, in turn (spec `markers` replaces them)
NOTE_COLOURS = ["#fff3a6", "#ffd5cf", "#cdebd6", "#d6e6ff"]
ARROW = ('<svg class="arr" viewBox="0 0 60 30"><path d="M3 18 C 20 6, 38 8, 55 16 M42 5 L55 16 L40 26"/></svg>')
ROUGH = ('<svg width="0" height="0" style="position:absolute"><filter id="rough" x="-10%" y="-25%" width="120%" height="150%">'
         '<feTurbulence baseFrequency=".025" numOctaves="2" seed="4"/><feDisplacementMap in="SourceGraphic" scale="5"/>'
         '</filter></svg>')
DOODLES = {   # small hand-drawn marks a whiteboard spec can scatter (spec "doodles"); path data on a 0-100 grid
    "star": '<path d="M50 6 L61 38 L95 38 L67 58 L78 92 L50 71 L22 92 L33 58 L5 38 L39 38 Z"/>',
    "spark": '<path d="M50 4 V34 M50 66 V96 M4 50 H34 M66 50 H96 M20 20 L36 36 M64 64 L80 80 M80 20 L64 36 M36 64 L20 80"/>',
    "swirl": '<path d="M50 50 m-6 0 a6 6 0 1 1 12 0 a14 14 0 1 1 -26 0 a22 22 0 1 1 42 0 a30 30 0 1 1 -58 0"/>',
    "circle": '<ellipse cx="50" cy="50" rx="46" ry="40" transform="rotate(-6 50 50)"/>',
    "underline": '<path d="M4 60 C 30 40, 60 72, 96 46"/>',
    "arrow": '<path d="M8 80 C 30 30, 60 20, 90 30 M74 18 L90 30 L76 44"/>',
    "check": '<path d="M10 55 L38 82 L92 18"/>',
    "dots": '<circle cx="20" cy="50" r="6"/><circle cx="50" cy="50" r="6"/><circle cx="80" cy="50" r="6"/>',
}

WHITEBOARD = """
#page{{gap:22px}}
h1{{line-height:.98;letter-spacing:-.01em;isolation:isolate}}
.top-text.solo{{padding-right:130px}}
h1 .hl{{position:relative;display:inline-block}}
h1 .hl::after{{content:"";position:absolute;left:-6px;right:-14px;bottom:2px;height:13px;border-radius:8px;background:{highlight};z-index:-1;filter:url(#rough)}}
.sub{{font-size:27px;margin-top:10px}}
section{{border-top:0;padding-top:0;gap:14px}}
section.rule::before{{content:"";border-top:4px dotted {ink};margin-bottom:8px;filter:url(#rough)}}
.sec-num{{display:none}}
h2{{font-size:42px;line-height:1}}
.it-title{{font:700 37px/1 '{heading}';color:var(--mk)}}
.it-text{{font-size:24px;line-height:1.18}}
.value{{font:700 60px/.9 '{heading}';color:var(--mk)}}
.ic,.ic-s,.ic-c,.hero img{{filter:url(#rough)}}
.arr{{display:block;filter:url(#rough);color:{accent}}}
.stats .item,.panel .item{{background:none;border:0;box-shadow:none;border-radius:0;padding:20px 22px}}
.stats .it-text{{font-size:24px}}
.stats .item::before,.panel .item::before,.strip::before,.chip::before,.map .box::before{{content:"";position:absolute;inset:0;border:3.5px solid var(--mk);border-radius:3px;filter:url(#rough)}}
.flow{{column-gap:72px;row-gap:60px}}
.flow .item:not(:last-child)::after{{content:none}}
.flow.wide .item{{flex-direction:row;align-items:center;gap:22px}}
.flow .arr{{position:absolute;right:-64px;top:calc(50% - 14px);width:56px}}
.flow .left .arr{{right:auto;left:-64px;transform:scaleX(-1)}}
.flow .down .arr{{right:auto;left:calc(50% - 22px);top:calc(100% + 19px);width:44px;transform:rotate(90deg)}}
.strip{{position:relative;background:none;color:{ink};border:0;border-radius:0;box-shadow:none;font-size:27px;line-height:1.22;padding:18px 26px;--mk:{accent}}}
.strip b{{font:700 37px/1 '{heading}';color:{accent};margin-right:6px}}
.chips-label{{font:700 34px '{heading}'}}
.chip,.chip.ok,.chip.warn,.chip.bad{{position:relative;background:none;border:0;font:400 25px '{body}';--mk:{ink};color:var(--mk)}}
.chip.ok{{--mk:#15803d}}.chip.warn{{--mk:#a15c00}}.chip.bad{{--mk:#d0362b}}
.map .box{{border:0}}
.map .from{{--mk:{ink}}}
.map .to{{--mk:#15803d}}
.notes .item{{border:0;border-radius:2px;box-shadow:2px 5px 9px rgba(0,0,0,.13);--mk:{ink}}}
.notes .item::after{{content:"";position:absolute;left:50%;top:-14px;width:96px;height:28px;transform:translateX(-50%) rotate(-3deg);
  background:rgba(255,255,255,.55);border:1px solid rgba(0,0,0,.06);box-shadow:0 1px 2px rgba(0,0,0,.08)}}
.notes .item:nth-child(even)::after{{transform:translateX(-50%) rotate(4deg)}}
#page{{position:relative}}
.doodle{{position:absolute;z-index:0;pointer-events:none;filter:url(#rough);overflow:visible}}
.doodle *{{fill:none;stroke:currentColor;stroke-width:5;stroke-linecap:round;stroke-linejoin:round}}
.doodle.fill *{{fill:currentColor;stroke:none}}
.strip.bubble{{border-radius:0;margin-bottom:18px}}
.strip.bubble::after{{content:"";position:absolute;left:70px;bottom:-26px;width:34px;height:30px;border-left:3.5px solid var(--mk);border-bottom:3.5px solid var(--mk);
  background:{bg};transform:skewY(-35deg);filter:url(#rough)}}
.top-text{{position:relative;z-index:1}}section{{position:relative;z-index:1}}
.notes .it-title{{font-size:34px}}
.notes .item:nth-child(odd){{transform:rotate(-1.5deg)}}
.notes .item:nth-child(even){{transform:rotate(1.2deg)}}
.note{{font-size:21px;font-style:normal}}
.source{{border-top:0;font-size:20px;padding-top:0}}
"""


# The flat editorial look: light type with a script accent, a calm palette, flat line icons, hairlines and space.
# No shadows, no glass, no gradients on cards and never a neubrutalist outline or offset shadow.
EDITORIAL = """
html,body{{background:{bg}}}
#page{{gap:30px;padding:60px 66px 36px}}
h1{{font-weight:500;letter-spacing:-.025em;line-height:1.06;text-wrap:balance}}
h1 .hl{{font-family:'{script}',cursive;font-weight:600;font-size:1.12em;letter-spacing:0;color:{accent};white-space:nowrap}}
.sub{{font-size:23px;color:{muted}}}
.tag{{background:none;color:{accent};padding:0;font:600 18px '{body}';margin-bottom:14px}}
.top{{align-items:flex-start}}
.top-text{{flex:1}}.hero:not(:has(.cluster)){{flex:0 0 120px;justify-content:flex-end}}.hero:not(:has(.cluster)) img{{max-height:84px}}
.hero:has(.cluster){{flex:0 0 400px}}
.flow .ic,.panel.flow .ic{{align-self:flex-start;margin:0}}
section{{border-top:1px solid {line};padding-top:26px;gap:20px}}
.sec-num{{display:none}}
h2{{font-weight:500;font-size:30px}}
.it-title{{font:600 22px '{body}';letter-spacing:-.005em}}
.it-text,.bul li{{font-size:18.5px;color:{muted}}}
.ic{{height:var(--ic,52px);width:var(--ic,52px)}}
.panel .item,.stats .item,.card{{background:none;border:0;box-shadow:none;border-radius:0;padding:0}}
.grid{{gap:22px 34px}}
.flow{{position:relative;padding-top:58px}}
.flow::before{{content:"";position:absolute;left:12px;right:12px;top:21px;border-top:2px solid {line}}}
.flow .item::after{{content:none !important}}
.flow .num{{position:absolute;left:0;top:-58px;width:42px;height:42px;border-radius:50%;background:{bg};color:{accent};
  border:2px solid {accent};font:600 19px '{body}';box-shadow:none}}
.flow .item{{align-items:flex-start;gap:10px}}
.flow .ic{{margin:0}}
.pills{{gap:7px}}
.pill{{background:none;border:1.5px solid {line};padding:6px 12px;font-weight:600;font-size:16px}}
.pill i{{width:10px;height:10px;box-shadow:none}}
.pill.ok{{background:none;border-color:#9fd3b4;color:#14653b}}.pill.warn{{background:none;border-color:#ecd08a;color:#7a5200}}.pill.bad{{background:none;border-color:#eeaaa9;color:#8f1d1d}}
.tagline{{text-align:left}}
.tagline span{{background:none;padding:0;color:{muted};font-weight:500;font-style:italic}}
.btn{{box-shadow:none;border:1.5px solid {line};background:none;font-weight:600;font-size:16px;text-align:left;padding:8px 12px;border-radius:10px}}
.btn.primary{{background:{accent};border-color:{accent};color:#fff;box-shadow:none}}
.bul li::before{{width:6px;height:6px;top:.6em;background:{accent}}}
.side .item{{flex-direction:row !important;justify-content:flex-start;align-items:flex-start;gap:16px}}
.side .ic{{height:var(--ic,46px);width:var(--ic,46px);filter:none;margin-top:2px}}
.side .it-title{{font-size:22px}}
.cards.panel:not(.side) .item{{flex-direction:row}}
.quote{{font-family:'{script}',cursive;font-size:36px;line-height:1.15;color:{ink}}}
.quote b{{color:{accent};font-weight:600}}
.strip{{background:none;color:{ink};border:0;box-shadow:none;border-radius:0;padding:0;font-size:22px;line-height:1.35}}
.strip b{{font-family:'{script}',cursive;font-size:34px;font-weight:600;color:{accent};margin-right:10px}}
.source{{border-top:0;padding-top:0}}
"""


# The pastel look (creator's references 2026-12-03): a serif italic headline with an underline swash, section
# titles on a soft highlight bar, numbered step cards tinted in each item's colour, pinned sticky notes, sparks.
PASTEL_FONTS = {"heading": "Fraunces", "heading_weight": 600, "heading_italic": True, "body": "Plus Jakarta Sans",
                "body_weights": "400;500;600;700"}
PASTEL = """
html,body{{background:radial-gradient(700px 500px at 102% -4%,{soft},transparent 65%),radial-gradient(600px 600px at -8% 104%,{soft},transparent 60%),{bg}}}
h1{{letter-spacing:-.025em;text-wrap:balance}}
h1 .hl{{position:relative;white-space:nowrap}}
h1 .hl::after{{content:"";position:absolute;left:2%;right:0;bottom:-.08em;height:.16em;border-radius:99px;background:{accent};opacity:.35;transform:rotate(-1.2deg)}}
section{{border-top:0;padding-top:4px}}
.sec-num{{display:none}}
h2{{display:inline-block;font-size:32px;padding:4px 22px 6px 12px;border-radius:8px;background:linear-gradient(90deg,{soft} 60%,transparent)}}
.it-title{{font-family:'{heading}',serif;font-style:italic;font-weight:600;font-size:26px}}
.grid .item{{background:color-mix(in srgb,var(--mk) 9%,#fff);border:1.5px solid color-mix(in srgb,var(--mk) 30%,#fff);border-radius:20px;padding:22px 18px 18px}}
.flow .item{{align-items:center;text-align:center}}
.flow .item:not(:last-child)::after{{content:"→";right:-19px;top:50%;transform:translateY(-50%);width:26px;height:26px;border-radius:50%;
  border:2px solid {accent};color:{accent};background:#fff;font:700 15px '{body}';display:grid;place-items:center;z-index:2}}
.num{{left:-12px;top:-14px;width:40px;height:40px;font-size:19px;background:var(--mk);color:#fff;border:3px solid #fff;box-shadow:0 4px 10px rgba(0,0,0,.12)}}
.stats .item{{box-shadow:none}}
.strip{{background:color-mix(in srgb,{accent} 10%,#fff);color:{ink};border:0;border-left:6px solid {accent};box-shadow:none;border-radius:12px}}
.strip b{{font-family:'{heading}',serif;font-style:italic;color:{accent};font-size:24px;margin-right:6px}}
.notes .item{{border:0;border-radius:4px;box-shadow:0 10px 18px rgba(30,30,30,.10);padding:28px 22px 20px;transform:rotate(-1deg)}}
.notes .item:nth-child(even){{transform:rotate(1.2deg)}}
.notes .item::before{{content:"";position:absolute;top:-10px;left:50%;width:22px;height:22px;border-radius:50%;background:radial-gradient(circle at 35% 35%,#ff8a7a,#d6372b);box-shadow:0 3px 4px rgba(0,0,0,.25)}}
.notes .it-title{{font-size:26px}}
.card{{border:1.5px solid color-mix(in srgb,{accent} 22%,#fff);border-radius:18px;background:#fff;box-shadow:0 8px 20px rgba(40,30,20,.06)}}
.chip{{background:#fff;border-color:color-mix(in srgb,{accent} 30%,#fff)}}
.map .box{{border-radius:14px;background:#fff;border-color:color-mix(in srgb,var(--mk,{accent}) 35%,#fff)}}
.cmp-label{{background:color-mix(in srgb,{accent} 14%,#fff);color:{accent}}}
.tl-dot,.path-node{{background:{accent}}}
.source{{border-top:0;font-style:italic}}
"""

# The magazine look (creator's references 2026-12-03): a heavy serif italic headline in two colours, each section a
# white rounded panel with its title on a coloured tab, glossy-tinted icons, soft gradient cards, one sunny note.
MAGAZINE_FONTS = {"heading": "Fraunces", "heading_weight": 800, "heading_italic": True, "body": "Inter",
                  "body_weights": "400;500;600;700"}
MAGAZINE = """
html,body{{background:radial-gradient(800px 600px at 104% -6%,{soft},transparent 62%),linear-gradient(180deg,#fff,{bg})}}
#page{{gap:34px}}
h1{{letter-spacing:-.03em;line-height:1}}
section{{position:relative;border:1.5px solid {line};border-radius:24px;background:#fff;padding:46px 22px 20px;margin-top:8px;
  box-shadow:0 12px 28px rgba(20,30,60,.06)}}
.cols section{{margin-top:8px}}
.sec-head{{position:absolute;top:-24px;left:18px}}
.sec-num{{display:none}}
h2{{font-size:28px;color:#fff;background:linear-gradient(135deg,{accent},color-mix(in srgb,{accent} 70%,#000));padding:7px 22px 9px;border-radius:14px 14px 14px 4px;
  box-shadow:0 8px 16px color-mix(in srgb,{accent} 35%,transparent)}}
section:nth-of-type(even) h2{{background:linear-gradient(135deg,{ink},color-mix(in srgb,{ink} 75%,#456))}}
.it-title{{font-family:'{heading}',serif;font-style:italic;font-weight:700;font-size:25px}}
.ic,.ic-s{{filter:drop-shadow(0 8px 8px rgba(20,30,60,.16))}}
section:not(:has(.sec-head)){{padding-top:20px}}
.cards .item{{padding:16px 16px}}
.panel .item,.notes .item,.stats .item,.cards .item{{border:0;border-radius:18px;background:linear-gradient(150deg,color-mix(in srgb,var(--mk) 12%,#fff),color-mix(in srgb,var(--mk) 4%,#fff));box-shadow:0 8px 18px rgba(20,30,60,.07)}}
.notes .item:first-child{{background:linear-gradient(150deg,#fff6c9,#fffbe6)}}
.flow .item:not(:last-child)::after{{content:"→";right:-20px;top:40px;color:{accent};font-size:30px}}
.num{{display:none}}
.flow .it-title::before{{content:counter(step) ". ";counter-increment:step}}
.flow{{counter-reset:step}}
.strip{{background:linear-gradient(120deg,{accent},color-mix(in srgb,{accent} 65%,#000));border:0;box-shadow:0 10px 20px color-mix(in srgb,{accent} 30%,transparent);border-radius:16px}}
.card{{border:0;border-radius:16px;background:linear-gradient(150deg,#fff,{soft});box-shadow:0 8px 18px rgba(20,30,60,.08)}}
.map .box{{border-radius:12px;background:#fff}}
.source{{border-top:0}}
"""

# The poster look (creator's reference 2026-12-04, a hand-made "by the numbers" flyer): the figures are the design.
# A hand-lettered headline, a wobbly sticker badge (the spec "tag"), huge heavy numbers with handwritten labels, thick
# hand-drawn rules instead of cards, ink line icons on rough colour blobs (the markers), title tags in the accent.
POSTER_FONTS = {"heading": "Gochi Hand", "heading_weight": 400, "heading_italic": False, "body": "Patrick Hand",
                "body_weights": "400", "numbers": "Montserrat"}
POSTER = """
html,body{{background:{bg}}}
#page{{gap:22px;padding-top:50px}}
h1{{font-size:{hsize}px;line-height:.92;letter-spacing:.01em;text-transform:uppercase;padding-right:250px}}
h1 .hl{{color:{ink};position:relative;display:inline-block}}
h1 .hl::after{{content:"";position:absolute;left:-4px;right:-4px;bottom:.06em;height:.16em;background:{accent};opacity:.55;z-index:-1;filter:url(#rough)}}
h1{{isolation:isolate}}
.sub{{font:400 30px/1.2 '{body}';color:{ink};margin-top:12px}}
.top-text{{position:relative}}
.tag{{position:absolute;right:-6px;top:-8px;width:230px;height:200px;display:grid;place-items:center;text-align:center;padding:30px;
  font:400 38px/1 '{heading}';color:{accent_ink};background:{accent};border-radius:46% 54% 42% 58% / 55% 40% 60% 45%;
  transform:rotate(-8deg);filter:url(#rough);margin:0;z-index:2}}
.top{{border-bottom:7px solid {ink};padding-bottom:22px;border-radius:0 0 4px 30px/0 0 3px 8px}}
.top-text+br{{display:none}}
section{{border-top:0;padding-top:0;gap:12px}}
section.rule{{border-top:5px solid {ink};padding-top:18px}}
.sec-num{{display:none}}
h2{{display:inline-block;align-self:flex-start;font:400 25px/1 '{numbers}',sans-serif;font-weight:800;letter-spacing:.06em;text-transform:uppercase;
  color:{accent_ink};background:{accent};padding:8px 16px 7px;transform:rotate(-1deg)}}
.value{{font:900 {vsize}px/.9 '{numbers}',sans-serif;letter-spacing:-.03em;color:{ink}}}
.it-title{{font:400 30px/1.05 '{body}';color:{ink}}}
.it-text,.bul li{{font:400 25px/1.18 '{body}';color:{ink}}}
.ic,.ic-s{{filter:url(#rough);background:radial-gradient(ellipse 46% 40% at 34% 66%,color-mix(in srgb,var(--mk) 85%,#fff) 0 98%,transparent 100%);padding:4px}}
.stats .item,.panel .item,.cards .item,.card,.notes .item{{background:none;border:0;box-shadow:none;border-radius:0}}
.stats{{gap:0 34px}}
.stats .item{{flex-direction:row;align-items:center;gap:18px;padding:12px 0 16px;border-bottom:4px solid {ink};border-radius:0 0 30px 4px/0 0 5px 3px}}
.stats .item:nth-child(even) .it-body{{text-align:right;align-items:flex-end}}
.stats .item:nth-child(even){{flex-direction:row-reverse}}
.stats .it-body{{display:flex;flex-direction:column}}
.stats .ic{{height:var(--ic,96px);width:var(--ic,96px)}}
.stats .it-text{{font-size:27px;color:{ink}}}
.cols>div:first-child{{border-right:5px solid {ink};padding-right:36px;border-radius:0 6px 30px 0/0 40px 6px 0}}
.list .row{{align-items:center;gap:18px}}
.list .it-title{{display:inline-block;font:800 21px/1 '{numbers}',sans-serif;letter-spacing:.05em;text-transform:uppercase;color:{accent_ink};background:var(--mk);padding:8px 14px;min-width:200px}}
.list .it-text{{font:900 40px/1 '{numbers}',sans-serif;color:{ink}}}
.list .row>div{{display:flex;align-items:center;gap:22px}}
.flow .item:not(:last-child)::after{{content:"\2192";font:400 44px '{heading}';color:{accent};right:-26px;top:34px}}
.num{{background:{accent};color:{accent_ink};font-family:'{numbers}',sans-serif;font-weight:900}}
.strip{{background:{ink};color:{bg};border:0;box-shadow:none;border-radius:2px;font:400 30px/1.2 '{body}';padding:18px 26px}}
.strip b{{font:400 36px '{heading}';color:{accent};margin-right:8px}}
.chip{{background:none;border:3px solid {ink};font:400 25px '{body}';filter:url(#rough)}}
.chips-label{{font:400 32px '{heading}'}}
.tl-date{{font:900 34px '{numbers}',sans-serif;color:{ink}}}
.tl-dot,.path-node{{background:{accent}}}
.seg b{{font:900 24px '{numbers}',sans-serif}}
.note{{font:400 22px '{body}';font-style:normal}}
.doodle{{filter:url(#rough)}}
.source{{border-top:0;font:400 21px '{body}';padding-top:0}}
"""
LOOKS = {"pastel": (PASTEL, PASTEL_FONTS), "magazine": (MAGAZINE, MAGAZINE_FONTS), "poster": (POSTER, POSTER_FONTS)}

# Background canvases (spec "canvas"): a quiet pattern over the look's ground, drawn in the ink colour at low
# opacity so it never competes with the content. steps/08 section 4b says which canvas suits which story.
CANVASES = ("plain", "dots", "grid", "graph", "ruled", "diagonal", "cross", "isometric", "halftone", "paper")


def canvas_css(kind: str, ink: str) -> str:
    if kind not in CANVASES:
        raise SpecError(f"unknown canvas {kind!r}; use one of {', '.join(CANVASES)}")
    if kind == "plain":
        return ""
    r, g, b = (int(ink[i:i + 2], 16) for i in (1, 3, 5))
    c = lambda a: f"rgba({r},{g},{b},{a})"
    svg = lambda body, w, h: ("url(\"data:image/svg+xml," + quote(f"<svg xmlns='http://www.w3.org/2000/svg' width='{w}' "
                                                                     f"height='{h}'>{body}</svg>") + "\")")
    layer = {
        "dots": f"background-image:radial-gradient({c(.22)} 1.7px,transparent 2px);background-size:28px 28px",
        "grid": f"background-image:linear-gradient({c(.08)} 1px,transparent 1px),linear-gradient(90deg,{c(.08)} 1px,transparent 1px);"
                "background-size:40px 40px",
        "graph": f"background-image:linear-gradient({c(.11)} 1.5px,transparent 1.5px),linear-gradient(90deg,{c(.11)} 1.5px,transparent 1.5px),"
                 f"linear-gradient({c(.05)} 1px,transparent 1px),linear-gradient(90deg,{c(.05)} 1px,transparent 1px);"
                 "background-size:100px 100px,100px 100px,20px 20px,20px 20px",
        "ruled": f"background-image:linear-gradient(90deg,transparent 88px,rgba(214,69,65,.35) 88px,rgba(214,69,65,.35) 90px,transparent 90px),"
                 f"linear-gradient({c(.10)} 1px,transparent 1px);background-size:100% 100%,100% 44px",
        "diagonal": f"background-image:repeating-linear-gradient(45deg,{c(.06)} 0 1.5px,transparent 1.5px 22px)",
        "cross": "background-image:" + svg(f"<path d='M18 13v10M13 18h10' stroke='{c(.2)}' stroke-width='1.6'/>", 36, 36),
        "isometric": "background-image:" + svg(f"<g fill='{c(.24)}'><circle cx='2' cy='2' r='1.7'/><circle cx='26' cy='2' r='1.7'/>"
                                              f"<circle cx='14' cy='22.8' r='1.7'/></g>", 24, 41.6) + ";background-size:24px 41.6px",
        "halftone": f"background-image:radial-gradient({c(.20)} 2.2px,transparent 2.6px);background-size:18px 18px;"
                    "-webkit-mask-image:radial-gradient(120% 90% at 100% 0%,#000,transparent 70%)",
        "paper": "background-image:" + svg("<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.85' numOctaves='3' seed='7'/>"
                                          "<feColorMatrix values='0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 .09 0'/></filter>"
                                          "<rect width='100%' height='100%' filter='url(#n)'/>", 300, 300),
    }[kind]
    return f"body::before{{content:\"\";position:fixed;inset:0;z-index:0;pointer-events:none;{layer}}}#page{{position:relative;z-index:1}}"


class SpecError(ValueError):
    pass


# --------------------------------------------------------------------------- assets
def _get(url: str) -> tuple[bytes, str]:
    if not url.startswith("https://"):
        raise SpecError(f"only https URLs are fetched: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "infographic-renderer/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            data, ctype = r.read(MAX_BYTES + 1), r.headers.get_content_type()
    except Exception as e:  # noqa: BLE001 - one message for every network failure
        raise SpecError(f"could not fetch {url}: {e}") from e
    if len(data) > MAX_BYTES:
        raise SpecError(f"{url} is larger than {MAX_BYTES} bytes")
    return data, ctype


def _cached(url: str) -> tuple[bytes, str]:
    CACHE.mkdir(parents=True, exist_ok=True)
    key = hashlib.sha256(url.encode()).hexdigest()[:24]
    blob, meta = CACHE / key, CACHE / f"{key}.type"
    if not blob.exists():
        data, ctype = _get(url)
        blob.write_bytes(data)
        meta.write_text(ctype)
    return blob.read_bytes(), meta.read_text()


def _image_type(data: bytes, ctype: str) -> str:
    """The MIME type of real image bytes; anything else is refused."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if b"<svg" in data[:2000].lower():
        return "image/svg+xml"
    raise SpecError(f"not an image (served as {ctype})")


def resolve(ref: str, accent: str, stroke: str | None = None) -> dict:
    """An asset reference from the spec as {"uri": data URI, "source": where it came from}; `stroke` redraws
    Iconify line icons with that line width."""
    ref = ref.strip()
    if ref.startswith("draw:"):                              # drawn in code: scripts/generation/infographic/drawn_icons.py
        from scripts.generation.infographic import drawn_icons
        name = ref.split(":", 1)[1].strip()
        if name not in drawn_icons.ICONS:
            raise SpecError(f"no drawn icon {name!r}; available: {', '.join(sorted(drawn_icons.ICONS))}")
        return {"uri": _data_uri(drawn_icons.svg(name, accent).encode(), "image/svg+xml"), "source": f"drawn in code: {name}"}
    if ref.startswith("fluent3d:"):
        name = ref.split(":", 1)[1].strip().lower()
        url = FLUENT.format(folder=urllib.parse.quote(name.capitalize()), file=name.replace(" ", "_"))
    elif ref.startswith("icons8:"):
        url = ICONS8.format(name=urllib.parse.quote(ref.split(":", 1)[1].strip().lower().replace(" ", "-")))
    elif ref.startswith("iconify:"):
        _, prefix, name = (ref.split(":") + ["", ""])[:3]
        url = f"{ICONIFY}/{prefix}/{name}.svg?color={urllib.parse.quote(accent)}"
    elif ref.startswith("undraw:"):
        term = ref.split(":", 1)[1].strip()
        if not re.fullmatch(r"[a-z0-9-]+_[a-z0-9]+", term):           # words, not a slug: take the first hit
            hits = json.loads(_cached(UNDRAW_SEARCH + urllib.parse.quote(term))[0]).get("results") or []
            if not hits:
                raise SpecError(f"unDraw has no illustration for {term!r}")
            term = hits[0]["newSlug"]
        url = UNDRAW_CDN.format(slug=term)
    elif ref.startswith("url:"):
        url = ref[4:].strip()
    else:
        path = Path(ref) if Path(ref).is_absolute() else SKILL_ROOT / ref
        if not path.is_file():
            raise SpecError(f"asset not found: {ref}")
        data = path.read_bytes()
        return {"uri": _data_uri(data, _image_type(data, "file")), "source": str(path)}
    data, ctype = _cached(url)
    mime = _image_type(data, ctype)
    if ref.startswith("undraw:"):
        data = re.sub(UNDRAW_PRIMARY.encode(), accent.encode(), data, flags=re.I)
    if stroke and ref.startswith("iconify:") and "-color:" not in ref:   # multicolour sets keep their own lines
        data = re.sub(rb'stroke-width="[\d.]+"', f'stroke-width="{stroke}"'.encode(), data)
    return {"uri": _data_uri(data, mime), "source": url}


def _data_uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


# --------------------------------------------------------------------------- HTML
def esc(text) -> str:
    """Escaped text; *words* between asterisks become the accent phrase. A list is several lines, one per entry."""
    if isinstance(text, list):
        return "<br>".join(esc(t) for t in text)
    text = re.sub(r"\*(.+?)\*", r'<em class="hl">\1</em>', html.escape(str(text or "")))
    # Never break a hyphenated token such as P-256 or ML-KEM across lines.
    return re.sub(r"(?<=\w)-(?=\w)", "-\u2060", text)      # a word joiner after the hyphen


def build_html(spec: dict, used: list) -> str:
    look = spec.get("look") or "plain"
    if look not in ("plain", "whiteboard", "soft3d", "editorial", *LOOKS):
        raise SpecError(f"unknown look {look!r}; use whiteboard, {', '.join(LOOKS)}, editorial or soft3d")
    board = look == "whiteboard"
    poster = look == "poster"
    rough = board or poster                                  # hand-drawn wobble filter (#rough)
    css, look_fonts = LOOKS.get(look, ("", {}))
    theme = {**DEFAULT_THEME, **(BOARD_THEME if board else {}), **(spec.get("theme") or {})}
    fonts = ({**DEFAULT_FONTS, **BOARD_FONTS} if board          # whiteboard: font and format are fixed
             else {**DEFAULT_FONTS, **look_fonts, **(spec.get("fonts") or {})})
    markers = spec.get("markers") or (BOARD_MARKERS if board else [theme["accent"]])
    if any(not re.fullmatch(r"#[0-9a-fA-F]{6}", str(m)) for m in markers):
        raise SpecError("markers are #rrggbb colours")
    if not spec.get("headline") or not spec.get("sections"):
        raise SpecError("the spec needs a headline and at least one section")

    def img(ref, cls, colour=None):
        if not ref:
            return ""
        if poster and not cls == "":                         # poster: ink line icons; the item colour is the blob behind
            colour = theme["ink"]
        a = resolve(ref, colour or theme["accent"], "1.2" if board else "1.6" if poster else None)
        used.append({"ref": ref, "source": a["source"]})
        return f'<img class="{cls}" src="{a["uri"]}" alt="">'

    def extras(it):
        """Rich parts of a card: a bullet list, status pills, a tag and action buttons."""
        out = ""
        if it.get("chain"):                                  # a small row of pictures joined by dashes; "x" breaks a link
            parts = []
            for c in it["chain"]:
                parts.append('<span class="brk">✕</span>' if c == "x" else img(c, "ch"))
            out += '<div class="chain">' + '<span class="dash"></span>'.join(parts) + "</div>"
        if it.get("bullets"):
            out += '<ul class="bul">' + "".join(f"<li>{esc(b)}</li>" for b in it["bullets"]) + "</ul>"
        if it.get("pills"):
            out += '<div class="pills">' + "".join(
                f'<span class="pill {html.escape(str(x.get("tone") or ""))}"><i></i>{esc(x.get("text"))}</span>' for x in it["pills"]) + "</div>"
        if it.get("tag"):
            out += f'<div class="tagline"><span>{esc(it["tag"])}</span></div>'
        if it.get("buttons"):
            out += '<div class="btns">' + "".join(
                f'<span class="btn{" primary" if x.get("primary") else ""}">{esc(x.get("text"))}</span>' for x in it["buttons"]) + "</div>"
        return out

    def item(it, kind, n, numbered=True, cols=1, count=1):
        mk = markers[(n - 1) % len(markers)]
        if kind == "chips":                                  # a status pill: tone ok, warn, bad or none
            return f'<span class="chip {html.escape(str(it.get("tone") or ""))}">{img(it.get("icon"), "ic-c")}{esc(it.get("title"))}</span>'
        if kind == "map":                                    # one thing becomes another: from -> to
            return f'<div class="box from">{esc(it.get("from"))}</div>{ARROW}<div class="box to">{esc(it.get("to"))}</div>'
        numbered = numbered and kind in ("flow", "cards")
        badge = f'<span class="num">{n}</span>' if numbered and not board else ""
        step = f"{n}. " if numbered and board else ""        # a whiteboard writes the number into the heading
        title = f'<div class="it-title">{step}{esc(it.get("title"))}</div>' if it.get("title") else ""
        value = f'<div class="value">{esc(it.get("value"))}</div>' if it.get("value") else ""
        text = ""
        if it.get("mono"):                                   # technical ids never break inside a token
            parts = ", ".join(f'<span class="nb">{esc(t)}</span>' for t in str(it.get("text") or "").split(", "))
            text = f'<div class="it-text mono">{parts}</div>'
        elif it.get("text"):
            text = f'<div class="it-text">{esc(it["text"])}</div>'
        if kind == "list":
            return f'<div class="row" style="--mk:{mk}">{img(it.get("icon"), "ic-s", mk)}<div>{title}{text}</div></div>'
        turn, place, arrow = "", "", ""
        if kind == "flow" and board:                         # the path winds: odd rows run right to left
            row, col = divmod(n - 1, cols)
            turn = " down" if col == cols - 1 else " left" if row % 2 else ""
            place = f";grid-row:{row + 1};grid-column:{cols - col if row % 2 else col + 1}"
            arrow = ARROW if n < count else ""
        if kind == "notes":
            place = f";background:{html.escape(it.get('color') or NOTE_COLOURS[(n - 1) % len(NOTE_COLOURS)])}"
        return f'<div class="item{turn}" style="--mk:{mk}{place}">{badge}{img(it.get("icon"), "ic", mk)}{arrow}<div class="it-body">{value}{title}{text}{extras(it)}</div></div>'

    def text_block(it):
        title = f'<div class="it-title">{esc(it.get("title"))}</div>' if it.get("title") else ""
        text = f'<div class="it-text">{esc(it.get("text"))}</div>' if it.get("text") else ""
        return f'<div class="it-body">{title}{text}</div>'

    def compare(sec):                                        # two things, the same rows: left | label | right
        left, right, rows = sec.get("left") or {}, sec.get("right") or {}, sec.get("rows") or []
        if not (left.get("title") and right.get("title") and rows):
            raise SpecError("a compare section needs left and right (title, icon) and rows (label, left, right)")
        heads = "".join(f'<div class="cmp-head {side}">{img(x.get("icon"), "ic")}<div class="it-title">{esc(x["title"])}</div></div>'
                        for side, x in (("l", left), ("r", right)))
        cells = "".join(f'<div class="card cmp-cell l">{esc(r.get("left"))}</div><div class="cmp-label">{esc(r.get("label"))}</div>'
                        f'<div class="card cmp-cell r">{esc(r.get("right"))}</div>' for r in rows)
        return f'<div class="cmp">{heads.replace("</div><div class=\"cmp-head r", "</div><div class=\"cmp-vs\">vs</div><div class=\"cmp-head r", 1)}{cells}</div>'

    def special(kind, items):
        if kind == "timeline":                               # dated stops down one line
            return '<div class="tl">' + "".join(
                f'<div class="tl-date">{esc(it.get("date"))}</div><div class="tl-dot"></div>'
                f'<div class="card tl-card" style="--mk:{markers[i % len(markers)]}">{img(it.get("icon"), "ic", markers[i % len(markers)])}{text_block(it)}</div>'
                for i, it in enumerate(items)) + "</div>"
        if kind == "path":                                   # numbered steps that alternate around a centre line
            rows = ""
            for n, it in enumerate(items, 1):
                mk = markers[(n - 1) % len(markers)]
                card = f'<div class="card path-card" style="--mk:{mk}">{img(it.get("icon"), "ic", mk)}{text_block(it)}</div>'
                node = f'<div class="path-node">{n}</div>'
                rows += (card + node + "<div></div>") if n % 2 else ("<div></div>" + node + card)
            return f'<div class="path">{rows}</div>'
        out = ""                                             # ranges: a scale split into good / middle / poor bands
        for i, it in enumerate(items):
            segs = it.get("segments") or []
            if not segs:
                raise SpecError(f"range item {it.get('title')!r} needs segments (label, value, tone)")
            bar = "".join(f'<div class="seg {html.escape(str(g.get("tone") or ""))}"><b>{esc(g.get("value"))}</b>'
                          f'<span>{esc(g.get("label"))}</span></div>' for g in segs)
            out += f'<div class="card range">{img(it.get("icon"), "ic", markers[i % len(markers)])}{text_block(it)}<div class="bar">{bar}</div></div>'
        return f'<div class="ranges">{out}</div>'

    titled = 0                                               # only titled sections are numbered

    def section(sec, nested=False):
        nonlocal titled
        kind = sec.get("layout", "cards")
        if kind == "columns" and not nested:                 # two stacks of sections side by side
            if not sec.get("left") or not sec.get("right"):
                raise SpecError("a columns section needs left and right lists of sections")
            sides = "".join(f'<div>{"".join(section(x, True) for x in sec[side])}</div>' for side in ("left", "right"))
            ratio = float(sec.get("ratio", 1))               # left width / right width
            return f'<section class="{"rule" if sec.get("rule") else ""}"><div class="cols" style="grid-template-columns:{ratio}fr 1fr">{sides}</div></section>'
        if kind not in ("stats", "flow", "cards", "list", "strip", "chips", "map", "notes", "compare", "timeline",
                        "ranges", "path"):
            raise SpecError(f"unknown section layout {kind!r}")
        titled += bool(sec.get("title"))
        n = titled
        head = (f'<div class="sec-head"><span class="sec-num">{n}</span>'
                f'<h2>{esc(sec.get("title"))}</h2></div>') if sec.get("title") else ""
        if kind == "strip":                                  # a callout that belongs to the section above it
            shape = " bubble" if sec.get("style") == "bubble" else ""
            return f'<div class="strip{shape}"><b>{esc(sec.get("label"))}</b> {esc(sec.get("text"))}</div>'
        if kind == "compare":
            body = compare(sec)
        else:
            items = sec.get("items") or []
            if not items:
                raise SpecError(f"section {sec.get('title')!r} has no items")
            if kind in ("timeline", "ranges", "path"):
                size = f' style="--ic:{int(sec["icon_size"])}px"' if sec.get("icon_size") else ""
                note = f'<div class="note">{esc(sec.get("note"))}</div>' if sec.get("note") else ""
                return f'<section{size}>{head}{special(kind, items)}{note}</section>'
            cols = sec.get("columns") or (1 if kind in ("list", "map") else len(items))
            panel = " panel" if sec.get("style") == "panel" else ""
            panel += " side" if sec.get("card_style") == "side" else ""
            panel += " wide" if kind == "flow" and cols <= 2 else ""
            size = f";--ic:{int(sec['icon_size'])}px" if sec.get("icon_size") else ""
            cells = "".join(item(it, kind, i, sec.get("numbered", True), cols, len(items)) for i, it in enumerate(items, 1))
            if kind == "chips":
                label = f'<b class="chips-label">{esc(sec.get("label"))}</b>' if sec.get("label") else ""
                body = f'<div class="chips">{label}{cells}</div>'
            elif kind == "map":
                body = f'<div class="map">{cells}</div>'
            else:
                body = f'<div class="grid {kind}{panel}" style="grid-template-columns:repeat({cols},1fr){size}">{cells}</div>'
        note = f'<div class="note">{esc(sec.get("note"))}</div>' if sec.get("note") else ""
        return f'<section class="{"rule" if sec.get("rule") else ""}">{head}{body}{note}</section>'

    hw = int(fonts["heading_weight"])                          # ask for italics only when the face is set in italic
    families = {fonts["heading"]: (f"ital,wght@1,{hw}" if fonts["heading_italic"] else f"wght@{hw}"),
                fonts["body"]: f"wght@{fonts['body_weights']}", fonts["mono"]: "wght@400;500"}
    if fonts.get("script"):                                  # a script face for the accent phrase only
        families[fonts["script"]] = "wght@500;600"
    if fonts.get("numbers"):                                 # a heavy face for big figures (poster)
        families[fonts["numbers"]] = "wght@800;900"
    link = "https://fonts.googleapis.com/css2?" + "&".join(
        f"family={urllib.parse.quote_plus(name)}:{axes}" for name, axes in families.items()) + "&display=block"
    def blob(c):                                             # a drawn icon on a tinted disc reads as an illustration
        col = c.get("bg")
        if not col:
            return img(c.get("icon"), "")
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(col)):
            raise SpecError("hero bg colours are #rrggbb")
        return (f'<div class="blob" style="--b:{col}">{img(c.get("icon"), "", col)}'
                f'{"<i class=badge>!</i>" if c.get("alert") else ""}</div>')

    hero = spec.get("hero") or {}
    if hero.get("cluster"):                                  # several pictures composed into one 3D scene
        parts = "".join(
            f'<div class="piece" style="left:{float(c.get("left", 0))}%;top:{float(c.get("top", 0))}%;'
            f'width:{float(c.get("width", 40))}%;transform:rotate({float(c.get("rotate", 0))}deg);z-index:{int(c.get("z", 1))}">'
            f'{blob(c)}</div>' for c in hero["cluster"])
        arrows = "".join(f'<path d="{html.escape(str(d))}"/>' for d in hero.get("arrows") or [])
        hero_html = (f'<div class="hero"><div class="cluster" style="height:{int(hero.get("height", 300))}px">'
                     f'<div class="glow"></div>{parts}<svg viewBox="0 0 100 100" preserveAspectRatio="none">{arrows}</svg></div></div>')
    elif hero.get("image"):
        hero_html = f'<div class="hero">{img(hero["image"], "")}</div>'
    else:
        hero_html = ""
    soft = spec.get("look") == "soft3d"
    doodles = ""
    for d in spec.get("doodles") or []:                      # decoration only: never carries text or facts
        kind = d.get("kind")
        if kind not in DOODLES:
            raise SpecError(f"unknown doodle {kind!r}; use one of {sorted(DOODLES)}")
        col = d.get("color") or theme["accent"]
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(col)):
            raise SpecError("doodle colours are #rrggbb")
        doodles += (f'<svg class="doodle{" fill" if d.get("fill") else ""}" viewBox="0 0 100 100" style="left:{float(d.get("left", 0))}%;'
                    f'top:{float(d.get("top", 0))}%;width:{int(d.get("size", 60))}px;height:{int(d.get("size", 60))}px;'
                    f'color:{col};transform:rotate({float(d.get("rotate", 0))}deg)">{DOODLES[kind]}</svg>')
    sections = "".join(section(sec) for sec in spec["sections"])
    brand = f'<div class="brand">{img(spec["logo"], "")}</div>' if spec.get("logo") else ""   # authentic brand logo, top right
    return f"""<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="{link}"><style>
*{{box-sizing:border-box;margin:0;padding:0}}
html,body{{width:{W}px;height:{H}px;background:{theme['bg']};overflow:hidden}}
body{{font-family:'{fonts['body']}',sans-serif;color:{theme['ink']}}}
#page{{width:{W}px;min-height:{H}px;padding:54px 60px 34px;display:flex;flex-direction:column;gap:26px;transform-origin:0 0}}
.top{{display:flex;gap:28px;align-items:center}}
.top-text{{flex:1.25}}
.tag{{display:inline-block;font:600 19px '{fonts['body']}';color:{theme['accent_ink']};background:{theme['accent']};
  padding:7px 14px;border-radius:8px;margin-bottom:16px}}
h1{{font-family:'{fonts['heading']}',serif;font-weight:{fonts['heading_weight']};
  font-style:{'italic' if fonts['heading_italic'] else 'normal'};font-size:{spec.get('headline_size', 68)}px;
  line-height:1.04;letter-spacing:-.02em}}
.hl{{color:{theme['accent']};font-style:inherit}}
.sub{{font-size:25px;line-height:1.35;color:{theme['muted']};margin-top:14px}}
.hero{{flex:1;display:flex;justify-content:center}}
.hero img{{max-width:100%;max-height:300px;object-fit:contain}}
section{{border-top:1.5px solid {theme['line']};padding-top:20px;flex:1;display:flex;flex-direction:column;gap:16px;justify-content:center}}
.sec-head{{display:flex;align-items:center;gap:14px}}
.sec-num{{font:700 20px '{fonts['body']}';width:36px;height:36px;border-radius:8px;display:grid;place-items:center;
  background:{theme['accent']};color:{theme['accent_ink']};border:2px solid {theme['ink']};box-shadow:3px 3px 0 {theme['ink']}}}
h2{{font-family:'{fonts['heading']}',serif;font-weight:{fonts['heading_weight']};
  font-style:{'italic' if fonts['heading_italic'] else 'normal'};font-size:33px;letter-spacing:-.01em}}
.grid{{display:grid;gap:18px;align-items:stretch}}
.item{{position:relative;display:flex;flex-direction:column;gap:8px;align-items:flex-start}}
.ic{{height:var(--ic,92px);max-width:100%;object-fit:contain}}
.ic-s{{width:40px;height:40px;object-fit:contain;flex:none}}
.it-title{{font:700 24px '{fonts['body']}';letter-spacing:-.01em}}
.it-text{{font-size:19.5px;line-height:1.32;color:{theme['muted']}}}
.mono{{font-family:'{fonts['mono']}',monospace;font-size:17px}}
.value{{font:800 42px '{fonts['body']}';letter-spacing:-.03em;line-height:1}}
.stats .item{{flex-direction:row;align-items:center;gap:14px;background:{theme['soft']};border:2px solid {theme['ink']};
  border-radius:14px;box-shadow:5px 5px 0 {theme['ink']};padding:16px 18px}}
.stats .ic{{height:70px;width:70px;flex:none}}
.stats .it-text{{color:{theme['ink']};font-size:19px}}
.flow .item:not(:last-child)::after{{content:"→";position:absolute;right:-18px;top:30px;font:600 26px '{fonts['body']}';color:{theme['accent']}}}
.num{{font:700 17px '{fonts['body']}';width:30px;height:30px;border-radius:50%;display:grid;place-items:center;
  background:{theme['ink']};color:{theme['bg']};position:absolute;left:-6px;top:-6px;z-index:1}}
.cards .item{{flex-direction:row;gap:16px;align-items:center}}
.cards .ic{{height:var(--ic,84px);width:var(--ic,84px);flex:none}}
.row{{display:flex;gap:14px;align-items:flex-start}}
.strip{{font-size:20px;line-height:1.35;background:{theme['accent']};color:{theme['accent_ink']};border:2px solid {theme['ink']};
  border-radius:12px;box-shadow:5px 5px 0 {theme['ink']};padding:13px 18px}}
.top.boxed{{background:{theme['soft']};border-radius:26px;padding:34px 38px;border:2px solid {theme['ink']};box-shadow:7px 7px 0 {theme['ink']}}}
.panel .item{{background:#fff;border:1.5px solid {theme['line']};border-radius:18px;padding:18px 18px 16px}}
.panel.flow .item:not(:last-child)::after{{right:-20px;top:50%}}
.panel .num{{left:-10px;top:-10px}}
.panel.cards .item{{flex-direction:column;align-items:flex-start;gap:10px}}
.chips{{display:flex;flex-wrap:wrap;gap:12px;align-items:center}}
.chips-label{{font:700 20px '{fonts['body']}';margin-right:4px}}
.chip{{display:inline-flex;align-items:center;gap:9px;font:600 20px '{fonts['body']}';padding:9px 16px;border-radius:999px;
  background:#fff;border:1.5px solid {theme['line']}}}
.chip.ok{{background:#e3f6ea;border-color:#9bd7b1;color:#11633a}}
.chip.warn{{background:#fff3d6;border-color:#f0cf7a;color:#7a5200}}
.chip.bad{{background:#fde5e5;border-color:#f0a8a8;color:#8f1d1d}}
.ic-c{{width:26px;height:26px;object-fit:contain}}
.cols{{display:grid;gap:44px;flex:1}}
.cols>div{{display:flex;flex-direction:column;gap:26px;min-width:0}}
.cols section{{flex:none}}
.map{{display:grid;grid-template-columns:1fr 60px 1fr;gap:14px 12px;align-items:center}}
.map .box{{position:relative;text-align:center;font-size:24px;padding:9px 12px;border:2px solid {theme['line']};border-radius:10px;color:var(--mk,{theme['ink']})}}
.arr{{display:none;fill:none;stroke:currentColor;stroke-width:3.5;stroke-linecap:round;stroke-linejoin:round;color:{theme['accent']};overflow:visible}}
.map .arr{{display:block}}
.notes .item{{padding:16px 20px;border-radius:14px}}
.card{{background:#fff;border:1.5px solid {theme['line']};border-radius:18px}}
.cmp{{display:grid;grid-template-columns:1fr auto 1fr;gap:12px 14px;align-items:stretch}}
.cmp-head{{display:flex;align-items:center;gap:16px;padding:6px 4px 10px;--ic:86px}}
.cmp-head .it-title{{font-size:34px}}
.cmp-head.r{{flex-direction:row-reverse;text-align:right}}
.cmp-vs{{align-self:center;font:800 20px '{fonts['body']}';color:{theme['accent_ink']};background:{theme['ink']};border-radius:50%;width:52px;height:52px;display:grid;place-items:center}}
.cmp-cell{{font-size:21px;line-height:1.3;padding:15px 18px;display:flex;align-items:center}}
.cmp-cell.r{{justify-content:flex-end;text-align:right}}
.cmp-label{{align-self:center;justify-self:center;font:700 16px '{fonts['body']}';letter-spacing:.04em;text-transform:uppercase;
  color:{theme['accent_ink']};background:{theme['accent']};padding:8px 14px;border-radius:999px;white-space:nowrap}}
.tl{{position:relative;display:grid;grid-template-columns:118px 30px 1fr;gap:16px 16px;align-items:center}}
.tl::before{{content:"";position:absolute;left:147px;top:26px;bottom:26px;width:4px;border-radius:2px;background:{theme['line']}}}
.tl-date{{font:800 30px '{fonts['body']}';letter-spacing:-.02em;text-align:right;color:{theme['accent']}}}
.tl-dot{{width:24px;height:24px;border-radius:50%;background:{theme['accent']};border:5px solid {theme['bg']};box-shadow:0 0 0 2px {theme['accent']};z-index:1;justify-self:center}}
.tl-card,.path-card{{display:flex;align-items:center;gap:18px;padding:14px 20px;--ic:var(--ic,74px)}}
.tl{{row-gap:20px}}
.tl-card{{padding:20px 24px}}
.tl-card .it-title,.path-card .it-title{{font-size:27px}}
.tl-card .it-text,.path-card .it-text{{font-size:21px}}
.tl-card .ic,.path-card .ic,.range .ic{{height:var(--ic,74px);width:var(--ic,74px);flex:none}}
.path{{position:relative;display:grid;grid-template-columns:1fr 62px 1fr;gap:14px 18px;align-items:center}}
.path::before{{content:"";position:absolute;left:50%;top:20px;bottom:20px;border-left:4px dashed {theme['accent']};transform:translateX(-2px);opacity:.55}}
.path-node{{width:58px;height:58px;border-radius:50%;display:grid;place-items:center;font:800 26px '{fonts['body']}';
  background:{theme['accent']};color:{theme['accent_ink']};border:5px solid {theme['bg']};z-index:1;justify-self:center}}
.ranges{{display:flex;flex-direction:column;gap:16px}}
.range{{display:grid;grid-template-columns:auto 1fr;gap:6px 18px;align-items:center;padding:16px 20px 18px}}
.range .bar{{grid-column:1 / -1;display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:8px}}
.seg{{border-radius:10px;padding:9px 14px;display:flex;justify-content:space-between;align-items:baseline;gap:10px;background:{theme['soft']}}}
.seg b{{font:800 22px '{fonts['body']}'}}
.seg span{{font:600 15px '{fonts['body']}'}}
.seg.ok{{background:#d9f3e2;color:#0f5c33}}.seg.warn{{background:#ffecc2;color:#754c00}}.seg.bad{{background:#fbdcdc;color:#8a1b1b}}
.top.band{{margin:-54px -60px 0;padding:52px 60px 38px;background:linear-gradient(135deg,{theme['accent']},{theme['ink']});color:{theme['accent_ink']}}}
.top.band .hl{{color:{theme['soft']}}}
.top.band .sub{{color:{theme['accent_ink']};opacity:.86}}
.top.band .tag{{background:{theme['accent_ink']};color:{theme['accent']}}}
.bul{{margin:4px 0 0;padding:0;list-style:none;display:flex;flex-direction:column;gap:6px}}
.bul li{{position:relative;padding-left:20px;font-size:19px;line-height:1.3;color:{theme['muted']}}}
.bul li::before{{content:"";position:absolute;left:2px;top:.5em;width:9px;height:9px;border-radius:50%;background:{theme['accent']}}}
.pills{{display:flex;flex-direction:column;gap:8px;margin-top:10px;width:100%}}
.pill{{display:flex;align-items:center;gap:10px;font:700 17px '{fonts['body']}';padding:8px 12px;border-radius:999px;background:#eef1f5;color:{theme['ink']}}}
.pill i{{width:20px;height:20px;border-radius:50%;flex:none;background:#9aa3af;box-shadow:inset 0 -2px 0 rgba(0,0,0,.15)}}
.pill.ok{{background:#dcf5e6;color:#0f5c33}}.pill.ok i{{background:#22b35e}}
.pill.warn{{background:#fff0c9;color:#704a00}}.pill.warn i{{background:#f5b301}}
.pill.bad{{background:#fde0e0;color:#8a1b1b}}.pill.bad i{{background:#e5484d}}
.tagline{{margin-top:10px;text-align:center;width:100%}}
.tagline span{{display:inline-block;font:700 15px '{fonts['body']}';padding:5px 12px;border-radius:999px;background:#dcf5e6;color:#0f5c33}}
.btns{{display:flex;flex-direction:column;gap:8px;margin-top:8px;width:100%}}
.btn{{text-align:center;font:700 17px '{fonts['body']}';padding:10px 12px;border-radius:12px;background:#fff;color:{theme['ink']};
  box-shadow:0 4px 10px rgba(20,40,90,.10),inset 0 -2px 0 rgba(20,40,90,.08)}}
.btn.primary{{background:linear-gradient(180deg,#2fc46b,#1a9c50);color:#fff;box-shadow:0 8px 16px rgba(26,156,80,.35),inset 0 1px 0 rgba(255,255,255,.35)}}
.side .item{{flex-direction:row-reverse !important;align-items:center;justify-content:space-between;gap:16px}}
.side .ic{{height:var(--ic,110px);width:var(--ic,110px);flex:none}}
.side .it-title{{font-size:27px}}
.panel.flow .item{{align-items:stretch}}
.panel.flow .ic{{align-self:center;margin:6px 0 4px}}
.panel.flow .it-title{{font-size:23px}}
.note{{font-size:17px;font-style:italic;color:{theme['muted']}}}
#page{{position:relative}}
.doodle{{position:absolute;z-index:0;pointer-events:none;overflow:visible}}
.doodle *{{fill:none;stroke:currentColor;stroke-width:5;stroke-linecap:round;stroke-linejoin:round}}
.doodle.fill *{{fill:currentColor;stroke:none}}
.brand{{position:absolute;right:60px;top:52px;z-index:3;width:120px;height:120px;display:grid;place-items:center}}
.brand img{{max-width:100%;max-height:100%;object-fit:contain}}
.source{{font-size:16.5px;color:{theme['muted']};border-top:1.5px solid {theme['line']};padding-top:12px}}
.cluster{{position:relative;width:100%}}
.piece{{position:absolute}}
.piece img{{width:100%;display:block;filter:drop-shadow(0 18px 18px rgba(20,40,90,.28))}}
.cluster svg{{position:absolute;inset:0;width:100%;height:100%;z-index:5;overflow:visible}}
.cluster path{{fill:none;stroke:{theme['accent']};stroke-width:3px;stroke-dasharray:11 10;stroke-linecap:round;vector-effect:non-scaling-stroke}}
.blob{{position:relative;aspect-ratio:1;border-radius:32%;display:grid;place-items:center;padding:18%;
  background:linear-gradient(150deg,#fff,color-mix(in srgb,var(--b) 16%,#fff));border:2px solid color-mix(in srgb,var(--b) 28%,#fff);
  box-shadow:0 18px 30px color-mix(in srgb,var(--b) 22%,transparent),inset 0 2px 0 #fff}}
.blob img{{width:100%;height:100%;filter:none !important}}
.blob .badge{{position:absolute;right:-8%;top:-8%;width:30%;aspect-ratio:1;border-radius:50%;background:var(--b);color:#fff;
  font:800 24px sans-serif;font-style:normal;display:grid;place-items:center;border:4px solid #fff}}
.piece:has(.blob) img{{filter:none}}
.glow{{position:absolute;left:8%;right:8%;bottom:-4%;height:22%;border-radius:50%;background:radial-gradient(closest-side,rgba(20,40,90,.22),transparent)}}
{SOFT3D.format(**theme, body=fonts['body'], heading=fonts['heading'], numbers='none' if spec.get('hide_section_numbers') else 'grid') if soft else ''}
{WHITEBOARD.format(**theme, heading=fonts['heading'], body=fonts['body']) if board else ''}
{EDITORIAL.format(**theme, heading=fonts['heading'], body=fonts['body'], script=fonts.get('script') or fonts['heading']) if spec.get('look') == 'editorial' else ''}
{css.format(**theme, heading=fonts['heading'], body=fonts['body'], numbers=fonts.get('numbers') or fonts['body'], hsize=spec.get('headline_size', 104), vsize=spec.get('value_size', 92))}
{canvas_css(spec.get('canvas') or 'plain', theme['ink'])}
</style></head><body>{ROUGH if rough else ''}<div id="page">{doodles}
{brand}<div class="top{ {'panel': ' boxed', 'band': ' band'}.get(spec.get('header_style'), '') }"><div class="top-text{'' if hero_html else ' solo'}">{f'<span class="tag">{esc(spec["tag"])}</span><br>' if spec.get('tag') else ''}
<h1>{esc(spec['headline'])}</h1>{f'<div class="sub">{esc(spec["subhead"])}</div>' if spec.get('subhead') else ''}</div>
{hero_html}</div>
{sections}
{f'<div class="source">{esc(spec["source"])}</div>' if spec.get('source') else ''}
</div><script>
document.fonts.ready.then(() => {{                       // shrink to fit when the content is taller than the page
  const p = document.getElementById('page'); let z = 1;
  while (p.scrollHeight * z > {H} && z > 0.6) {{ z -= 0.01; p.style.width = ({W} / z) + 'px'; p.style.transform = 'scale(' + z + ')'; }}
  document.title = 'fit:' + z.toFixed(2) + ':' + Math.round(p.scrollHeight * z);
}});
</script></body></html>"""


# --------------------------------------------------------------------------- commands
def render(spec_path: Path, out: Path, footer: bool) -> dict:
    chrome = chrome_binary()
    if not chrome:
        raise SpecError("no headless Chrome found: install Google Chrome or Chromium")
    spec, used = json.loads(spec_path.read_text()), []
    page = build_html(spec, used)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        src, body = Path(tmp) / "page.html", Path(tmp) / "body.png"
        src.write_text(page)
        # a private profile per render: sharing the default one with a running Chrome (or another render) can hang
        base = [chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                "--no-default-browser-check", f"--user-data-dir={Path(tmp) / 'profile'}",
                f"--window-size={W},{H}", "--virtual-time-budget=15000"]
        subprocess.run(base + ["--force-device-scale-factor=2", f"--screenshot={body}", src.as_uri()],
                       capture_output=True, timeout=120, check=False)
        if not body.exists():
            raise SpecError("Chrome did not produce an image")
        dom = subprocess.run(base + ["--dump-dom", src.as_uri()], capture_output=True, text=True, timeout=120).stdout
        fit = re.search(r"<title>fit:([\d.]+):(\d+)</title>", dom)
        result = {"out": str(out), "size": [W * 2, H * 2], "assets": used,
                  "fit_scale": float(fit.group(1)) if fit else None,
                  "overflows": bool(fit and int(fit.group(2)) > H)}
        if footer:
            cfg = load_yaml(DEFAULT_CONFIG_DIR / "asset-generation.yaml")["footer"]
            result["footer"] = add_footer(body, out, cfg)["tone"]
        else:
            out.write_bytes(body.read_bytes())
    return result


def search(q: str) -> dict:
    def iconify(prefixes=""):
        url = f"{ICONIFY}/search?query={urllib.parse.quote(q)}&limit=32" + (f"&prefixes={prefixes}" if prefixes else "")
        return json.loads(_get(url)[0]).get("icons") or []
    undraw = json.loads(_get(UNDRAW_SEARCH + urllib.parse.quote(q))[0]).get("results") or []
    return {"fluent3d": [f"fluent3d:{n.split(':', 1)[1].replace('-', ' ')}" for n in iconify("fluent-emoji-flat")],
            "iconify": [f"iconify:{n}" for n in iconify()],
            "undraw": [f"undraw:{r['newSlug']}" for r in undraw[:12]]}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["render", "search"])
    ap.add_argument("--spec", type=Path)
    ap.add_argument("--out", type=Path)
    ap.add_argument("--no-footer", action="store_true", help="skip the creator footer")
    ap.add_argument("--q", help="search words")
    args = ap.parse_args(argv)
    try:
        if args.command == "search":
            if not args.q:
                raise SpecError("search needs --q")
            print(json.dumps(search(args.q), indent=2))
        else:
            if not args.spec or not args.out:
                raise SpecError("render needs --spec and --out")
            print(json.dumps(render(args.spec, args.out, not args.no_footer), indent=2))
    except (SpecError, json.JSONDecodeError, OSError) as e:
        print(json.dumps({"status": "failed", "error": str(e)}))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
