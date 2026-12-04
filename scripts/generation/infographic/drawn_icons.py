"""Icons drawn in code for the whiteboard look: marker strokes on a 64x64 grid, a light tint fill, no external set.

`svg(name, colour)` returns the SVG text. In shapes, fill="T" becomes the tint of the stroke colour. The renderer
roughens them, so they read as hand-drawn. Add a new icon here as a few simple shapes; keep it recognisable.
"""

ICONS = {
    "key": '<circle cx="20" cy="22" r="12" fill="T"/><circle cx="20" cy="22" r="4"/><path d="M29 30 L54 55 M44 45 L50 39 M50 51 L56 45"/>',
    "lock": '<path d="M20 28 V20 a12 12 0 0 1 24 0 V28"/><rect x="12" y="28" width="40" height="28" rx="5" fill="T"/><circle cx="32" cy="40" r="4"/><path d="M32 44 V50"/>',
    "unlock": '<path d="M20 28 V20 a12 12 0 0 1 23 -4"/><rect x="12" y="28" width="40" height="28" rx="5" fill="T"/><circle cx="32" cy="41" r="4"/>',
    "server": '<rect x="10" y="8" width="44" height="14" rx="3" fill="T"/><rect x="10" y="25" width="44" height="14" rx="3" fill="T"/><rect x="10" y="42" width="44" height="14" rx="3" fill="T"/><path d="M17 15 h2 M17 32 h2 M17 49 h2 M38 15 h10 M38 32 h10 M38 49 h10"/>',
    "building": '<path d="M12 56 V14 L34 8 V56 M34 24 L52 28 V56 M8 56 H56"/><path d="M12 56 V14 L34 8 V56 Z" fill="T"/><path d="M19 20 h2 M27 20 h2 M19 30 h2 M27 30 h2 M19 40 h2 M27 40 h2 M41 36 h4 M41 46 h4"/>',
    "calendar": '<rect x="9" y="13" width="46" height="42" rx="5" fill="T"/><path d="M9 25 H55 M21 8 V18 M43 8 V18"/><path d="M18 34 h3 M30 34 h3 M42 34 h3 M18 44 h3 M30 44 h3"/>',
    "radar": '<circle cx="32" cy="32" r="24" fill="T"/><circle cx="32" cy="32" r="15"/><circle cx="32" cy="32" r="5"/><path d="M32 32 L50 14"/><circle cx="44" cy="40" r="2.5" fill="currentColor"/>',
    "terminal": '<rect x="7" y="11" width="50" height="42" rx="5" fill="T"/><path d="M7 21 H57 M17 32 L25 38 L17 44 M30 45 H44"/>',
    "file-key": '<path d="M14 6 H38 L50 18 V58 H14 Z" fill="T"/><path d="M38 6 V18 H50"/><circle cx="28" cy="36" r="6"/><path d="M33 40 L42 49 M38 45 L41 42"/>',
    "file": '<path d="M14 6 H38 L50 18 V58 H14 Z" fill="T"/><path d="M38 6 V18 H50 M21 30 H43 M21 39 H43 M21 48 H35"/>',
    "shield": '<path d="M32 6 L52 13 V30 C52 44 43 53 32 58 C21 53 12 44 12 30 V13 Z" fill="T"/><path d="M23 31 L30 38 L42 25"/>',
    "shield-alert": '<path d="M32 6 L52 13 V30 C52 44 43 53 32 58 C21 53 12 44 12 30 V13 Z" fill="T"/><path d="M32 20 V34 M32 42 v1"/>',
    "warning": '<path d="M32 8 L58 54 H6 Z" fill="T"/><path d="M32 24 V38 M32 46 v1"/>',
    "check": '<circle cx="32" cy="32" r="25" fill="T"/><path d="M20 33 L29 42 L45 23"/>',
    "cross": '<circle cx="32" cy="32" r="25" fill="T"/><path d="M22 22 L42 42 M42 22 L22 42"/>',
    "bug": '<ellipse cx="32" cy="36" rx="13" ry="17" fill="T"/><path d="M32 20 V53 M19 30 H8 M19 40 H8 M45 30 H56 M45 40 H56 M24 20 L19 10 M40 20 L45 10"/>',
    "cloud": '<path d="M18 48 H48 a11 11 0 0 0 0 -22 a16 16 0 0 0 -30 -2 a10 10 0 0 0 0 24 Z" fill="T"/>',
    "database": '<ellipse cx="32" cy="14" rx="20" ry="7" fill="T"/><path d="M12 14 V50 C12 54 21 57 32 57 C43 57 52 54 52 50 V14 M12 26 C12 30 21 33 32 33 C43 33 52 30 52 26 M12 38 C12 42 21 45 32 45 C43 45 52 42 52 38"/>',
    "clock": '<circle cx="32" cy="32" r="25" fill="T"/><path d="M32 17 V32 L42 38"/>',
    "search": '<circle cx="27" cy="27" r="17" fill="T"/><path d="M40 40 L56 56"/>',
    "user": '<circle cx="32" cy="20" r="11" fill="T"/><path d="M10 57 C10 43 20 36 32 36 C44 36 54 43 54 57"/>',
    "user-check": '<circle cx="26" cy="20" r="10" fill="T"/><path d="M6 56 C6 43 15 36 26 36 C31 36 35 37 38 39 M40 46 L46 52 L58 38"/>',
    "wrench": '<path d="M44 8 a13 13 0 0 0 -13 18 L9 48 a5 5 0 0 0 7 7 L38 33 a13 13 0 0 0 18 -13 l-8 8 l-8 -2 l-2 -8 Z" fill="T"/>',
    "inbox": '<path d="M8 36 L16 12 H48 L56 36 V54 H8 Z" fill="T"/><path d="M8 36 H22 L26 43 H38 L42 36 H56"/>',
    "robot": '<rect x="12" y="20" width="40" height="30" rx="8" fill="T"/><path d="M32 20 V11"/><circle cx="32" cy="9" r="3"/><circle cx="24" cy="34" r="4"/><circle cx="40" cy="34" r="4"/><path d="M26 43 H38 M12 32 H7 M52 32 H57"/>',
    "refresh": '<path d="M51 26 A20 20 0 0 0 14 22 M13 38 A20 20 0 0 0 50 42"/><path d="M51 12 V26 H37 M13 52 V38 H27"/>',
    "plug": '<path d="M22 8 V20 M42 8 V20"/><path d="M14 20 H50 V30 C50 40 42 46 32 46 C22 46 14 40 14 30 Z" fill="T"/><path d="M32 46 V58"/>',
    "plug-off": '<path d="M22 8 V20 M42 8 V20"/><path d="M14 20 H50 V30 C50 40 42 46 32 46 C22 46 14 40 14 30 Z" fill="T"/><path d="M32 46 V58 M8 8 L56 56"/>',
    "gear": '<circle cx="32" cy="32" r="9"/><path d="M32 6 V14 M32 50 V58 M6 32 H14 M50 32 H58 M13 13 L19 19 M45 45 L51 51 M51 13 L45 19 M19 45 L13 51"/><circle cx="32" cy="32" r="18" fill="T"/>',
    "chart": '<path d="M8 56 H58 M8 56 V8"/><rect x="15" y="34" width="9" height="20" fill="T"/><rect x="29" y="22" width="9" height="32" fill="T"/><rect x="43" y="12" width="9" height="42" fill="T"/>',
    "code": '<path d="M22 18 L8 32 L22 46 M42 18 L56 32 L42 46 M36 12 L28 52"/>',
    "list": '<rect x="10" y="8" width="44" height="50" rx="5" fill="T"/><path d="M18 22 l3 3 l5 -6 M32 22 H46 M18 34 l3 3 l5 -6 M32 34 H46 M18 46 l3 3 l5 -6 M32 46 H46"/>',
    "pause": '<circle cx="32" cy="32" r="25" fill="T"/><path d="M26 22 V42 M38 22 V42"/>',
    "lightbulb": '<path d="M22 40 C14 34 14 18 24 11 C30 7 38 7 44 12 C52 19 50 34 42 40 V46 H22 Z" fill="T"/><path d="M24 52 H40 M27 58 H37"/>',
    "rocket": '<path d="M32 6 C44 14 46 30 40 46 H24 C18 30 20 14 32 6 Z" fill="T"/><circle cx="32" cy="24" r="5"/><path d="M24 40 L14 48 V54 L24 48 M40 40 L50 48 V54 L40 48 M28 52 L32 60 L36 52"/>',
    "money": '<rect x="6" y="16" width="52" height="32" rx="4" fill="T"/><circle cx="32" cy="32" r="8"/><path d="M14 24 v1 M50 39 v1"/>',
    "globe": '<circle cx="32" cy="32" r="25" fill="T"/><path d="M7 32 H57 M32 7 C22 18 22 46 32 57 M32 7 C42 18 42 46 32 57"/>',
    "mail": '<rect x="7" y="14" width="50" height="36" rx="4" fill="T"/><path d="M8 16 L32 35 L56 16"/>',
    "users": '<circle cx="23" cy="22" r="9" fill="T"/><circle cx="43" cy="24" r="7"/><path d="M6 54 C6 42 14 36 23 36 C32 36 40 42 40 54 M42 36 C51 36 58 42 58 52"/>',
}


def svg(name: str, colour: str) -> str:
    if name not in ICONS:
        raise KeyError(name)
    body = ICONS[name].replace('fill="T"', f'fill="{colour}" fill-opacity=".16"')
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" fill="none" stroke="{colour}" color="{colour}" '
            f'stroke-width="3.4" stroke-linecap="round" stroke-linejoin="round">{body}</svg>')
