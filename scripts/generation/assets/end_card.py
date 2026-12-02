"""The closing end card of every video: a clean, centred creator card (round photo, name, headline, brand, profile
URL) with a LinkedIn Follow button that a cursor clicks and that turns into "Following".

It is a HyperFrames sub-composition written into the video's composition folder (compositions/end-card.html, media
in assets/end-card/). The host index.html mounts it as the last clip with `host_html(...)`. Only real creator data
from config is shown (no follower count, no invented numbers); everything is sized for the video's canvas.
"""

from __future__ import annotations

import html
import shutil
from pathlib import Path

COMPOSITION_ID = "end-card"
FILE = "compositions/end-card.html"
BLUE = "#0A66C2"


def _px(u: float, v: float) -> str:
    return f"{round(u * v, 1)}px"


def write(comp: Path, *, width: int, height: int, name: str, headline: str, brand_name: str, url: str,
          portrait: Path, mark: Path | None) -> Path:
    """Write compositions/end-card.html and copy the photo and brand mark into assets/end-card/."""
    a = comp / "assets" / "end-card"
    a.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(portrait, a / f"portrait{portrait.suffix}")
    if mark:
        shutil.copyfile(mark, a / f"mark{mark.suffix}")
    u = min(width, height) / 1080                       # 1 design unit = 1 px on a 1080-wide canvas
    p = lambda v: _px(u, v)                             # noqa: E731
    e = html.escape
    short_url = url.split("://", 1)[-1].removeprefix("www.").rstrip("/")
    mark_html = f'<img id="ec-mark" src="assets/end-card/mark{mark.suffix}" alt="">' if mark else ""
    doc = f"""<!doctype html>
<html>
  <head><meta charset="UTF-8"></head>
  <body>
    <template>
      <style>
        #root {{ position: absolute; inset: 0; overflow: hidden; font-family: Poppins, sans-serif; color: #f5f7fa;
                background: #0c0e12; }}
        #ec-light {{ position: absolute; left: 50%; top: 34%; width: {p(1300)}; height: {p(1300)};
                    margin: -{p(650)} 0 0 -{p(650)}; border-radius: 50%; opacity: 0;
                    background: radial-gradient(circle, rgba(64,120,190,.32) 0%, rgba(64,120,190,.08) 38%,
                                rgba(12,14,18,0) 68%); }}
        #ec-stack {{ position: absolute; left: 0; right: 0; top: 50%; margin-top: -{p(380)};
                    display: flex; flex-direction: column; align-items: center; text-align: center; }}
        #ec-photo-wrap {{ width: {p(264)}; height: {p(264)}; border-radius: 50%; padding: {p(5)};
                         background: linear-gradient(160deg, rgba(255,255,255,.55), rgba(255,255,255,.06));
                         box-shadow: 0 {p(24)} {p(60)} rgba(0,0,0,.55); opacity: 0; }}
        #ec-photo {{ width: 100%; height: 100%; border-radius: 50%; object-fit: cover; display: block; }}
        #ec-name {{ margin-top: {p(44)}; font-size: {p(78)}; font-weight: 600; letter-spacing: -.02em;
                   line-height: 1; opacity: 0; }}
        #ec-headline {{ margin-top: {p(20)}; font-size: {p(31)}; font-weight: 400; color: #a7afba; opacity: 0; }}
        #ec-brand {{ margin-top: {p(30)}; display: flex; align-items: center; gap: {p(14)}; opacity: 0;
                    font-size: {p(28)}; font-weight: 500; color: #dfe4ea; letter-spacing: .01em; }}
        #ec-mark {{ height: {p(36)}; filter: brightness(0) invert(1); opacity: .92; }}
        #ec-rule {{ margin-top: {p(40)}; width: {p(120)}; height: 1px; background: rgba(255,255,255,.18);
                   transform-origin: center; }}
        #ec-button {{ position: relative; margin-top: {p(44)}; width: {p(380)}; height: {p(88)};
                     border-radius: {p(44)}; background: {BLUE}; opacity: 0;
                     box-shadow: 0 {p(14)} {p(34)} rgba(10,102,194,.35); }}
        #ec-outline {{ position: absolute; inset: 0; border-radius: {p(44)};
                      box-shadow: inset 0 0 0 1.5px rgba(255,255,255,.4); opacity: 0; }}
        .ec-label {{ position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
                    gap: {p(14)}; font-size: {p(32)}; font-weight: 600; color: #fff; }}
        #ec-following {{ opacity: 0; }}
        #ec-url {{ margin-top: {p(26)}; font-size: {p(24)}; color: #7f8894; letter-spacing: .01em; opacity: 0; }}
        #ec-cursor {{ position: absolute; left: 50%; top: 50%; width: {p(44)}; height: {p(44)}; opacity: 0;
                     filter: drop-shadow(0 {p(4)} {p(8)} rgba(0,0,0,.5)); }}
      </style>

      <div id="root" data-composition-id="{COMPOSITION_ID}" data-width="{width}" data-height="{height}">
        <div id="ec-light"></div>
        <div id="ec-stack">
          <div id="ec-photo-wrap"><img id="ec-photo" src="assets/end-card/portrait{portrait.suffix}" alt=""></div>
          <div id="ec-name">{e(name)}</div>
          <div id="ec-headline">{e(headline)}</div>
          <div id="ec-brand">{mark_html}<span>{e(brand_name)}</span></div>
          <div id="ec-rule"></div>
          <div id="ec-button">
            <div id="ec-outline"></div>
            <div id="ec-follow" class="ec-label"><span>+</span><span>Follow</span></div>
            <div id="ec-following" class="ec-label">
              <svg width="{p(30)}" height="{p(30)}" viewBox="0 0 24 24"><path id="ec-check" d="M4 12.5l5 5L20 6.5"
                fill="none" stroke="#fff" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"
                stroke-dasharray="26" stroke-dashoffset="26"/></svg>
              <span>Following</span>
            </div>
          </div>
          <div id="ec-url">{e(short_url)}</div>
        </div>
        <svg id="ec-cursor" viewBox="0 0 24 24"><path d="M5 3l14 8-6.2 1.6L16 20l-2.6 1.2-3.3-7.3L5 18z"
          fill="#fff" stroke="#0c0e12" stroke-width="1.2" stroke-linejoin="round"/></svg>
      </div>

      <script>
        (function () {{
          const tl = gsap.timeline({{ paused: true }});
          const rise = {{ y: 0, opacity: 1, filter: "blur(0px)", duration: 0.7, ease: "power3.out" }};
          tl.fromTo("#ec-light", {{ opacity: 0, scale: 0.8 }}, {{ opacity: 1, scale: 1, duration: 1.6,
                    ease: "power2.out" }}, 0)
            .fromTo("#ec-photo-wrap", {{ opacity: 0, scale: 0.86, filter: "blur(10px)" }},
                    {{ opacity: 1, scale: 1, filter: "blur(0px)", duration: 0.8, ease: "power3.out" }}, 0.1)
            .fromTo("#ec-name", {{ y: {round(30 * u)}, opacity: 0, filter: "blur(8px)" }}, rise, 0.35)
            .fromTo("#ec-headline", {{ y: {round(24 * u)}, opacity: 0, filter: "blur(6px)" }}, rise, 0.48)
            .fromTo("#ec-brand", {{ y: {round(20 * u)}, opacity: 0, filter: "blur(6px)" }}, rise, 0.6)
            .fromTo("#ec-rule", {{ scaleX: 0 }}, {{ scaleX: 1, duration: 0.6, ease: "power2.inOut" }}, 0.7)
            .fromTo("#ec-button", {{ y: {round(20 * u)}, opacity: 0 }}, {{ y: 0, opacity: 1, duration: 0.6,
                    ease: "power3.out" }}, 0.85)
            .fromTo("#ec-url", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.6, ease: "power1.out" }}, 1.0)
            .fromTo("#ec-cursor", {{ opacity: 0, x: {round(300 * u)}, y: {round(470 * u)} }},
                    {{ opacity: 1, x: {round(70 * u)}, y: {round(258 * u)}, duration: 0.8, ease: "power2.inOut" }},
                    1.25)
            .to("#ec-cursor", {{ scale: 0.85, duration: 0.08, ease: "power1.in" }}, 2.05)
            .to("#ec-cursor", {{ scale: 1, duration: 0.16, ease: "power1.out" }}, 2.13)
            .to("#ec-button", {{ scale: 0.96, duration: 0.08, ease: "power1.in" }}, 2.05)
            .to("#ec-button", {{ scale: 1, backgroundColor: "rgba(255,255,255,0)", boxShadow: "0 0 0 rgba(0,0,0,0)",
                duration: 0.35, ease: "power2.out" }}, 2.13)
            .fromTo("#ec-outline", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.3 }}, 2.15)
            .fromTo("#ec-follow", {{ opacity: 1, y: 0 }}, {{ opacity: 0, y: -{round(16 * u)}, duration: 0.18 }}, 2.1)
            .fromTo("#ec-following", {{ opacity: 0, y: {round(16 * u)} }}, {{ opacity: 1, y: 0, duration: 0.3,
                    ease: "power3.out" }}, 2.18)
            .fromTo("#ec-check", {{ strokeDashoffset: 26 }}, {{ strokeDashoffset: 0, duration: 0.35,
                    ease: "power2.out" }}, 2.25)
            .to("#ec-cursor", {{ opacity: 0, x: {round(200 * u)}, y: {round(420 * u)}, duration: 0.5,
                ease: "power2.in" }}, 2.7)
            .to("#ec-light", {{ scale: 1.06, duration: 1.8, ease: "sine.inOut" }}, 1.6);
          window.__timelines["{COMPOSITION_ID}"] = tl;
        }})();
      </script>
    </template>
  </body>
</html>
"""
    out = comp / FILE
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(doc, encoding="utf-8")
    return out


CLICK_AT = 2.05                                          # the cursor presses Follow, seconds into the card
SOUNDS = (("ec-whoosh", "whoosh-short.mp3", 0.05, 0.45), ("ec-click", "click.mp3", CLICK_AT, 0.8))


def host_html(start: float, seconds: float, width: int, height: int) -> str:
    """The clip that mounts the end card in index.html, with its two sound effects (paste them as the last
    children of the root)."""
    clip = (f'<div id="end-card-host" data-composition-id="{COMPOSITION_ID}" data-composition-src="{FILE}" '
            f'data-start="{round(start, 3)}" data-duration="{round(seconds, 3)}" data-track-index="9" '
            f'data-width="{width}" data-height="{height}"></div>')
    sounds = [f'<audio id="{i}" src="assets/sfx/{f}" data-start="{round(start + t, 3)}" data-duration="1" '
              f'data-volume="{v}"></audio>' for i, f, t, v in SOUNDS]
    return "\n".join([clip, *sounds])


def mounted(comp: Path) -> bool:
    index = comp / "index.html"
    return index.is_file() and f'data-composition-src="{FILE}"' in index.read_text(encoding="utf-8")
