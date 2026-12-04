# Code-drawn infographics

`render_code_infographic.py` makes an infographic from a JSON spec: the layout is HTML and CSS, the text is real
text in real fonts, and the pictures are free assets fetched by name. Step 08 uses it for every candidate that
carries a `code_spec` (steps/08 section 4b). The skill uses five looks (`whiteboard`, `pastel`, `magazine`, `soft3d`,
`editorial`), always with drawn icons (`draw:<name>`), starting from the templates in
`references/infographic-templates/<look>/`. Designed looks lead with a hero: `"hero": {"cluster": [{"icon":
"draw:key", "bg": "#dc2626", "left": 26, "top": 2, "width": 46, "alert": true}, …], "arrows": ["M30 78 C 40 92,
58 92, 68 80"]}`. The fetched pictures (Icons8, unDraw) described further down are not used by the skill.

```bash
P=.venv/bin/python
$P scripts/generation/infographic/render_code_infographic.py search --q "server"
$P scripts/generation/infographic/render_code_infographic.py render \
    --spec scripts/generation/infographic/examples/react2keys.json --out out.png
```

`render` writes a 2160 px wide 4:5 PNG with the creator footer below it (`--no-footer` to skip) and prints the
assets it used, the scale it applied to fit the page (`fit_scale`) and whether the content still overflows.

## Pictures

| Reference in the spec | What it is | Licence |
|---|---|---|
| `icons8:server` | Icons8 "3D Fluency" icon: glossy, professional 3D | Free **with a link to Icons8** ("Icons by Icons8" in the post), or their paid licence |
| `fluent3d:key` | Microsoft Fluent Emoji 3D icon | MIT |
| `iconify:lucide:shield-check` | Any Iconify icon; single-colour icons take the accent | Per icon set (shown on icon-sets.iconify.design) |
| `undraw:server-status_7viz` or `undraw:online security` | unDraw illustration, recoloured to the accent | Free to use, no attribution |
| `url:https://…` | Any image or SVG on the web | Yours to check |
| `assets/…/file.png` | A local file, for example one downloaded from IconScout with your account | Yours to check |

`search` returns ready-to-paste names for the first three. Prefer illustrations without people in them.

## Spec

```json
{
  "theme": {"bg": "#fbf8f1", "ink": "#14171c", "muted": "#5b6470", "accent": "#0f7a5a",
            "accent_ink": "#ffffff", "soft": "#e6f1ec", "line": "#d9d4c7"},
  "fonts": {"heading": "Playfair Display", "heading_weight": 600, "heading_italic": true,
            "body": "Inter", "mono": "JetBrains Mono"},
  "tag": "optional small label above the headline",
  "headline": "Patching is only *step one.*",
  "headline_size": 68,
  "subhead": "one line under the headline",
  "hero": {"image": "undraw:server-status_7viz"},
  "sections": [ … ],
  "source": "Sources: …"
}
```

- Words between `*asterisks*` take the accent colour.
- Fonts are Google Fonts family names; choose them from `references/typography-library.md`.
- Every key in `theme` and `fonts` is optional.

Each section has a `layout`, an optional `title` (titled sections are numbered) and an optional `note`:

| Layout | Items carry | Looks like |
|---|---|---|
| `stats` | `icon`, `value`, `text` | A row of outlined tiles with a big number |
| `flow` | `icon`, `title`, `text` | Numbered stages joined by arrows |
| `cards` | `icon`, `title`, `text` (+ section `columns`) | A grid of numbered steps |
| `list` | `icon`, `title`, `text` | Rows with a small icon |
| `strip` | section `label` and `text`, no items | One accent callout bar |
| `map` | `from`, `to` | Rows of two boxes joined by an arrow: this becomes that, old to new, problem to fix |
| `notes` | `title`, `text`, optional `color` (+ section `columns`) | Coloured sticky notes |
| `columns` | section `left` and `right`: lists of sections; `ratio` (left width ÷ right width) | Two stacks side by side |
| `chips` | `icon`, `title`, `tone` (`ok`, `warn`, `bad`) (+ section `label`) | A row of status pills |
| `compare` | section `left` and `right` (`title`, `icon`) and `rows` (`label`, `left`, `right`) | Two columns with the same rows and a label pill between |
| `timeline` | `date`, `icon`, `title`, `text` | Dated stops down one line |
| `ranges` | `icon`, `title`, `text`, `segments` (`label`, `value`, `tone`) | A scale split into good, middle and poor bands |
| `path` | `icon`, `title`, `text` | Numbered steps alternating around a centre line |

Section options: `"style": "panel"` puts each item in a white card, `"icon_size": 118` sets the picture height in
pixels (use it for illustrations), `"numbered": false` drops the step numbers. At the top level,
`"header_style": "panel"` puts the headline and hero in an outlined tinted panel.

The 3D look: set `"look": "soft3d"` at the top level for a gradient ground, soft-shadow cards and lifted icons
instead of hard outlines. A hero can be one picture (`"image"`) or a composed scene:
`"hero": {"height": 310, "cluster": [{"icon": "icons8:server", "left": 4, "top": 4, "width": 52, "z": 2}, …],
"arrows": ["M 56 30 C 64 24, 72 34, 80 50"]}`. Positions and widths are percentages of the hero box; arrows are
SVG paths on a 0–100 grid, drawn dashed in the accent colour.

Examples in this folder: `react2keys-3d.json` (soft 3D look, composed 3D hero). Also: `react2keys.json` (editorial serif, 3D icons) and `n8n-self-healing.json`
(panel header, illustration tiles, status pills).

## The whiteboard look

`"look": "whiteboard"` draws the page like a marker whiteboard (reference: `docs/examples/infographic-whiteboard.jpg`):
white ground, wobbly hand-drawn lines, Caveat headings, Patrick Hand text, a highlighter stroke under the
`*accent phrase*`, the step number written into each heading. The style is fixed; **the layout is not**. Compose the
sections the story needs, in the order it needs them.

- Icons are drawn in code: `draw:<name>` from `drawn_icons.py` (marker strokes with a light tint in the item's
  colour). Never icons from the internet, `icons8:` or `fluent3d:` here. Missing an icon? Add it to `drawn_icons.py`.
- `"doodles"` (star, spark, swirl, circle, underline, arrow, check, dots) decorate empty margins; `"logo"` puts a
  brand's approved logo top right.
- `flow` with fewer `columns` than items winds back and forth with arrows (`"columns": 2` for four steps).
- `"rule": true` on a section draws a dotted line above it.
- `"markers": ["#1f5fd0", "#d0362b", "#15803d"]` sets the item colours in turn; `theme.accent` colours the arrows,
  the key phrase and the callout, `theme.highlight` the stroke under it.
- Leave out `hero` to keep the top right free for the brand's logo overlay.
- `"doodles": [{"kind": "star", "left": 88, "top": 13, "size": 54, "color": "#f59e0b", "fill": true, "rotate": 12}]`
  scatters hand-drawn marks (star, spark, swirl, circle, underline, arrow, check, dots); `left` and `top` are page
  percentages. Sticky notes get tape automatically. A `strip` with `"style": "bubble"` becomes a speech bubble.
- Fonts are fixed in this look; any `fonts` in the spec is ignored. Approved reference: `n8n-whiteboard.json`.
- Patrick Hand has one weight: a different `fonts.body` also sets `fonts.body_weights`, for example `"400;700"`.

Two examples with the same style and different layouts: `whiteboard-steps.json` (winding steps, a mapping, sticky
notes) and `whiteboard-report.json` (figures, a four-stage chain, a row of notes). Do not copy either one's layout
for the next story.

An item with `"mono": true` sets its text in the monospace face and keeps ids such as `CVE-2025-55182` unbroken.

## Templates

Six ready layouts are in `templates/`; copy one and replace its text and icons. `"header_style": "band"` gives a
full-width accent band behind the headline.

| File | Use it for |
|---|---|
| `01-report.json` | A news report: hero scene, flow, status pills, callout, info cards |
| `02-comparison.json` | X vs Y on the same rows |
| `03-timeline.json` | Dated history or a rollout |
| `04-cheat-sheet.json` | A grid of facts to save |
| `05-chart.json` | Thresholds and ranges |
| `06-steps-path.json` | A how-to in numbered steps |
