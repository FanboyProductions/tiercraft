# SPDX-License-Identifier: GPL-2.0-or-later
"""End-to-end tests of the Phase 1 commands through inkex (no Inkscape GUI)."""

import os
import sys

import pytest

inkex = pytest.importorskip("inkex")

HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, "..", "tiercraft"))

from tiercraft_core import svgdoc as D  # noqa: E402
import tc_add_tier  # noqa: E402
import tc_merge  # noqa: E402
import tc_new_composition  # noqa: E402
import tc_rebuild  # noqa: E402
import tc_split  # noqa: E402
import tc_unmerge  # noqa: E402

BLANK = """<?xml version="1.0" encoding="UTF-8"?>
<svg xmlns="http://www.w3.org/2000/svg" xmlns:inkscape="http://www.inkscape.org/namespaces/inkscape"
     xmlns:sodipodi="http://sodipodi.sourceforge.net/DTD/sodipodi-0.dtd"
     width="210mm" height="297mm" viewBox="0 0 793.7 1122.5">
  <sodipodi:namedview id="namedview1"/>
  <g inkscape:groupmode="layer" id="layer1" inkscape:label="Art"/>
</svg>
"""


def run(cls, path, *args):
    out = path + ".out"
    cls().run([path] + list(args), output=out)
    os.replace(out, path)
    return inkex.load_svg(path).getroot()


def add_line(path, d, eid="drawn1", transform=None):
    doc = inkex.load_svg(path)
    root = doc.getroot()
    layer = root.getElementById("layer1")
    el = inkex.PathElement()
    el.set("id", eid)
    el.set("d", d)
    if transform:
        el.set("transform", transform)
    layer.add(el)
    doc.write(path)


@pytest.fixture
def doc(tmp_path):
    p = str(tmp_path / "page.svg")
    with open(p, "w") as fh:
        fh.write(BLANK)
    return p


def state_of(root):
    return D.read_state(root)


def test_new_composition_with_tiers(doc):
    root = run(tc_new_composition.NewComposition, doc, "--lay_tiers=true")
    st = state_of(root)
    pid = st["composition"]["page_ids"][0]
    assert len(st["pages"][pid]["tier_ids"]) == 3
    assert len(st["regions"]) == 3
    assert root.get("width") == "10.3125in"  # (6.625" + 2 x 0.125") x 1.5
    for lid, label, _ in D.LAYERS:
        assert root.getElementById(lid) is not None
    assert len(root.xpath("//*[@data-tc-segment-id]")) == 2
    assert len(root.defs.xpath("./svg:clipPath")) == 3
    guides = [gd for gd in root.namedview.get_guides() if gd.get("inkscape:locked") == "true"]
    assert len(guides) == 4


def test_new_composition_twice_refused(doc):
    run(tc_new_composition.NewComposition, doc)
    with pytest.raises(SystemExit):
        run(tc_new_composition.NewComposition, doc)


def test_cut_merge_unmerge_round_trip(doc):
    run(tc_new_composition.NewComposition, doc, "--lay_tiers=true")
    root = inkex.load_svg(doc).getroot()
    st = state_of(root)
    block = st["pages"][st["composition"]["page_ids"][0]]["block"]
    xm = (block[0] + block[2]) / 2
    add_line(doc, "M %f,%f L %f,%f" % (xm, block[1] + 20, xm, block[1] + 200))
    root = run(tc_split.Split, doc, "--mode=cut", "--id=drawn1")
    assert root.getElementById("drawn1") is None
    st = state_of(root)
    assert len(st["regions"]) == 4
    vseg = next(s for s in st["segments"].values() if st["cuts"][s["cut_id"]]["kind"] == "vertical")
    root = run(tc_merge.Merge, doc, "--id=tc-seg-%s" % vseg["id"])
    assert len(state_of(root)["regions"]) == 3
    root = run(tc_unmerge.Unmerge, doc, "--id=tc-seg-%s" % vseg["id"])
    assert set(state_of(root)["regions"]) == set(st["regions"])


def test_selector_transform_is_applied(doc):
    run(tc_new_composition.NewComposition, doc, "--lay_tiers=true")
    root = inkex.load_svg(doc).getroot()
    st = state_of(root)
    spine = next(c for c in st["cuts"].values() if c["role"] == "spine")
    y_before = spine["path"][0][1][1]
    tree = inkex.load_svg(doc)
    tree.getroot().getElementById("tc-cut-%s" % spine["id"]).set("transform", "translate(0,30)")
    tree.write(doc)
    root = run(tc_rebuild.Rebuild, doc)
    st2 = state_of(root)
    assert st2["cuts"][spine["id"]]["path"][0][1][1] == pytest.approx(y_before + 30)
    assert root.getElementById("tc-cut-%s" % spine["id"]).get("transform") is None


def test_duplicate_and_deleted_handles_reported(doc):
    run(tc_new_composition.NewComposition, doc, "--lay_tiers=true")
    tree = inkex.load_svg(doc)
    root = tree.getroot()
    st = state_of(root)
    spine = next(c for c in st["cuts"].values() if c["role"] == "spine")
    h = root.getElementById("tc-cut-%s" % spine["id"])
    dup = h.copy()
    dup.set("id", "dup1")
    h.getparent().add(dup)
    tree.write(doc)
    with pytest.raises(SystemExit):
        run(tc_rebuild.Rebuild, doc)
    tree = inkex.load_svg(doc)
    root = tree.getroot()
    for el in root.xpath("//*[@data-tc-cut-id='%s']" % spine["id"]):
        el.getparent().remove(el)
    tree.write(doc)
    with pytest.raises(SystemExit):
        run(tc_rebuild.Rebuild, doc)


def test_add_tier_needs_position_and_confirmation(doc):
    run(tc_new_composition.NewComposition, doc, "--lay_tiers=true")
    with pytest.raises(SystemExit):
        run(tc_add_tier.AddTier, doc)
    with pytest.raises(SystemExit):
        run(tc_add_tier.AddTier, doc, "--position=9")
    root = run(tc_add_tier.AddTier, doc, "--position=9", "--confirm_above=true", "--confirm_sure=true")
    st = state_of(root)
    assert len(st["pages"][st["composition"]["page_ids"][0]]["tier_ids"]) == 4


def test_grid_and_split_panel(doc):
    run(tc_new_composition.NewComposition, doc)
    root = run(tc_split.Split, doc, "--mode=grid", "--rows=3", "--cols=3")
    st = state_of(root)
    assert len(st["regions"]) == 9
    rid = sorted(st["regions"])[0]
    root = run(tc_split.Split, doc, "--mode=split", "--direction=vertical", "--parts=2",
               "--id=tc-border-%s" % rid)
    assert len(state_of(root)["regions"]) == 10


def test_clipped_art_follows_merge(doc):
    run(tc_new_composition.NewComposition, doc, "--lay_tiers=true")
    tree = inkex.load_svg(doc)
    root = tree.getroot()
    st = state_of(root)
    spine = sorted((c for c in st["cuts"].values() if c["role"] == "spine"), key=lambda c: c["id"])[0]
    seg = next(s for s in st["segments"].values() if s["cut_id"] == spine["id"])
    lower = next(r for r, reg in st["regions"].items() if seg["cells"][1] in reg["cells"])
    art = inkex.Rectangle(x="100", y="600", width="50", height="50")
    art.set("id", "art1")
    art.set("clip-path", "url(#tc-clip-%s)" % lower)
    root.getElementById("layer1").add(art)
    tree.write(doc)
    root = run(tc_merge.Merge, doc, "--id=tc-seg-%s" % seg["id"])
    art = root.getElementById("art1")
    assert art.get("clip-path") != "url(#tc-clip-%s)" % lower
    root = run(tc_unmerge.Unmerge, doc, "--id=tc-seg-%s" % seg["id"])
    assert root.getElementById("art1").get("clip-path") == "url(#tc-clip-%s)" % lower
