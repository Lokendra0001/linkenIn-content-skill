"""The code-drawn infographic renderer: spec to HTML (no network; pictures are local files)."""
import pytest

from scripts.generation.infographic import render_code_infographic as r

ICON = "assets/branding/footer/tech-samrajya-logo.png"


def spec(**kw):
    return {"headline": "Patching is only *step one.*",
            "sections": [{"title": "Numbers", "layout": "stats", "items": [{"icon": ICON, "value": "50,000+", "text": "stolen"}]},
                         {"layout": "strip", "label": "Targeted:", "text": "keys <and> tokens"},
                         {"title": "Steps", "layout": "cards", "items": [{"title": "Patch", "text": "CVE-2025-55182, CVSS 10", "mono": True}]}]} | kw


def test_text_is_escaped_accented_and_sections_numbered_by_title():
    used = []
    page = r.build_html(spec(), used)
    assert '<em class="hl">step one.</em>' in page and "keys &lt;and&gt; tokens" in page
    assert '<span class="sec-num">1</span><h2>Numbers</h2>' in page and '<span class="sec-num">2</span><h2>Steps</h2>' in page
    assert 'CVE-\u2060' + '2025-\u2060' + '55182' in page                # a word joiner keeps an id on one line
    assert used == [{"ref": ICON, "source": str(r.SKILL_ROOT / ICON)}] and "data:image/png;base64," in page


@pytest.mark.parametrize("bad, message", [
    ({"headline": ""}, "needs a headline"),
    ({"sections": [{"layout": "pie", "items": [{}]}]}, "unknown section layout"),
    ({"sections": [{"layout": "cards", "items": []}]}, "has no items"),
    ({"hero": {"image": "missing/file.png"}}, "asset not found"),
    ({"hero": {"image": "url:http://example.com/a.png"}}, "only https"),
])
def test_a_bad_spec_is_refused(bad, message):
    with pytest.raises(r.SpecError, match=message):
        r.build_html(spec(**bad), [])


def test_the_whiteboard_look_winds_its_flow_and_nests_columns():
    steps = {"title": "Steps", "layout": "flow", "columns": 2, "items": [{"title": t} for t in "ABCD"]}
    both = {"layout": "columns", "left": [{"layout": "map", "items": [{"from": "old <x>", "to": "new"}]}],
            "right": [{"title": "Notes", "layout": "notes", "items": [{"title": "Careful"}]}]}
    page = r.build_html(spec(look="whiteboard", sections=[steps, both]), [])
    assert "family=Caveat:wght@700" in page and "family=Patrick+Hand:wght@400&" in page      # only weights that exist
    assert [f"{n}. {t}" in page for n, t in enumerate("ABCD", 1)] == [True] * 4
    assert "grid-row:2;grid-column:2" in page and "grid-row:2;grid-column:1" in page         # C under B, D under A
    assert page.count('class="arr"') == 3 + 1 and "old &lt;x&gt;" in page
    assert '<span class="sec-num">2</span><h2>Notes</h2>' in page


@pytest.mark.parametrize("bad, message", [
    ({"sections": [{"layout": "columns", "left": [{"layout": "strip"}]}]}, "left and right"),
    ({"sections": [{"layout": "columns", "left": [{"layout": "columns"}], "right": [{"layout": "strip"}]}]}, "unknown section layout"),
    ({"markers": ['red"><script>']}, "markers are"),
])
def test_a_bad_whiteboard_spec_is_refused(bad, message):
    with pytest.raises(r.SpecError, match=message):
        r.build_html(spec(look="whiteboard", **bad), [])


def test_design_must_change_from_recent_runs(tmp_path):
    import json
    from scripts.generation.assets.execute_step08 import recent_design_shapes, design_shape
    spec = {"look": "whiteboard", "sections": [{"layout": "strip"}, {"layout": "flow"}, {"layout": "notes"}]}
    old = tmp_path / "run-a/step-08/data/posts/post-001/prompts"
    old.mkdir(parents=True)
    (old / "cand-a.spec.json").write_text(json.dumps(spec))
    (old / "cand-b.spec.json").write_text(json.dumps({"look": "soft3d", "sections": [{"layout": "stats"}]}))
    cur = tmp_path / "run-b/step-08/data"
    cur.mkdir(parents=True)
    recent = recent_design_shapes(cur)
    assert recent == {("whiteboard", "strip", "flow", "notes"): "run-a", ("soft3d", "stats"): "run-a"}
    assert design_shape(spec) in recent
    assert recent_design_shapes(tmp_path / "run-a/step-08/data") == {}   # a run never blocks itself


def test_every_template_renders_and_fits(tmp_path):
    """The template library (references/infographic-templates/<look>/<format>.json) always renders."""
    import pytest
    from scripts.generation.infographic import render_code_infographic as code
    if not code.chrome_binary():
        pytest.skip("no headless Chrome")
    specs = sorted((code.SKILL_ROOT / "references" / "infographic-templates").glob("*/*.json"))
    assert len({p.parent.name for p in specs}) >= 5 and len(specs) >= 30
    for p in specs:
        r = code.render(p, tmp_path / f"{p.parent.name}-{p.stem}.png", footer=False)
        assert not r.get("overflows"), p


def test_unknown_look_is_refused():
    import pytest
    from scripts.generation.infographic import render_code_infographic as code
    with pytest.raises(code.SpecError, match="unknown look"):
        code.build_html({"look": "neubrutal", "headline": "x", "sections": [{"layout": "strip", "text": "y"}]}, [])


def test_canvas_backgrounds_are_known_and_drawn_in_the_ink_colour():
    from scripts.generation.infographic import render_code_infographic as r
    assert r.canvas_css("plain", "#14171c") == ""
    for k in r.CANVASES[1:-1]:                     # paper is a neutral grain
        css = r.canvas_css(k, "#14171c")
        assert "body::before" in css and ("rgba(20,23,28" in css or "rgba%2820%2C23%2C28" in css)
    with pytest.raises(r.SpecError, match="unknown canvas"):
        r.canvas_css("neon", "#14171c")
