# SPDX-License-Identifier: GPL-2.0-or-later
"""Phase 1 tests for the pure TierCraft core (no Inkscape needed)."""

import copy
import math
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tiercraft"))

from tiercraft_core import geometry as g  # noqa: E402
from tiercraft_core import lattice as L  # noqa: E402
from tiercraft_core import operations as O  # noqa: E402
from tiercraft_core import rebuild as RB  # noqa: E402
from tiercraft_core import standards as S  # noqa: E402
from tiercraft_core.lattice import TierCraftError  # noqa: E402

BLOCK = (54.0, 54.0, 900.0, 1413.0)


def units(**over):
    std = S.load(None)
    for path, value in over.items():
        block, key = path.split("__")
        std[block][key] = value
    return S.Units(std)


def hline(y, x0=BLOCK[0] - 5, x1=BLOCK[2] + 5):
    return [["M", [x0, y]], ["L", [x1, y]]]


def vline(x, y0, y1):
    return [["M", [x, y0]], ["L", [x, y1]]]


def fresh():
    st = L.new_state()
    pid = L.add_page(st, BLOCK)
    return st, pid


def three_tiers(u=None):
    u = u or units()
    st, pid = fresh()
    for y in (500.0, 960.0):
        st, _, _ = O.add_cut(st, pid, hline(y), u)
    return st, pid, u


def seg_between(st, ra, rb):
    ca, cb = set(st["regions"][ra]["cells"]), set(st["regions"][rb]["cells"])
    for s in st["segments"].values():
        a, b = s["cells"]
        if (a in ca and b in cb) or (a in cb and b in ca):
            return s["id"]
    raise AssertionError("no segment between %s and %s" % (ra, rb))


def region_at(st, pid, u, x, y):
    topo = L.Topology(st, pid, u.tolerance)
    for key, shape in topo.cells.items():
        if L.point_in_shape((x, y), shape):
            return L.region_of_cell(st, key)
    raise AssertionError("no cell at %s,%s" % (x, y))


# -- W(theta) and ribbons ----------------------------------------------------

def test_gutter_width_formula():
    assert g.gutter_width(0, 2, 6) == pytest.approx(2)
    assert g.gutter_width(math.pi / 2, 2, 6) == pytest.approx(6)
    assert g.gutter_width(math.pi / 4, 2, 6) == pytest.approx(4)


def test_equal_baselines_ignore_tilt():
    for th in (0, 0.3, 1.0, math.pi / 2):
        assert g.gutter_width(th, 3, 3) == pytest.approx(3)


def test_ribbon_width_follows_angle():
    rib = g.ribbon([(0, 0), (100, 0)], 10, 30)
    ys = sorted({round(p[1], 6) for p in rib})
    assert ys == [-15, 15]
    rib = g.ribbon([(0, 0), (0, 100)], 10, 30)
    xs = sorted({round(p[0], 6) for p in rib})
    assert xs == [-5, 5]


def test_bezier_sampling_within_tolerance():
    pts = g.sample_segments([("M", (0, 0)), ("C", (0, 100), (100, 100), (100, 0))], 0.01)
    assert len(pts) > 20
    for p in pts:  # every sample lies on the curve's convex hull
        assert -1e-9 <= p[0] <= 100 + 1e-9 and 0 <= p[1] <= 75 + 1e-9


# -- tiers --------------------------------------------------------------------

def test_first_full_width_cuts_become_tiers():
    st, pid, u = three_tiers()
    assert len(st["pages"][pid]["tier_ids"]) == 3
    assert sum(1 for c in st["cuts"].values() if c["role"] == "spine") == 2
    assert len(st["regions"]) == 3


def test_tier_question_needs_a_choice():
    st, pid, u = three_tiers()
    with pytest.raises(TierCraftError, match="Tier choice"):
        O.add_cut(st, pid, hline(1200), u)


def test_answer_split_then_no_question():
    st, pid, u = three_tiers()
    st, _, msg = O.add_cut(st, pid, hline(1200), u, tier_choice="split")
    assert "answered" in msg
    st, _, msg = O.add_cut(st, pid, hline(250), u)
    assert msg == ""
    assert len(st["pages"][pid]["tier_ids"]) == 3


def test_additional_tier_needs_both_confirmations():
    st, pid, u = three_tiers()
    with pytest.raises(TierCraftError, match="really sure"):
        O.add_cut(st, pid, hline(1200), u, tier_choice="additional", confirm1=True)
    st, _, _ = O.add_cut(st, pid, hline(1200), u, tier_choice="additional",
                         confirm1=True, confirm2=True)
    assert len(st["pages"][pid]["tier_ids"]) == 4


def test_add_tier_at_position_above_standard():
    st, pid, u = three_tiers()
    with pytest.raises(TierCraftError):
        O.add_tier_at(st, pid, 1200, u, True, False)
    st, _ = O.add_tier_at(st, pid, 1200, u, True, True)
    assert len(st["pages"][pid]["tier_ids"]) == 4


# -- cuts ---------------------------------------------------------------------

def test_third_horizontal_cut_refused():
    st, pid, u = three_tiers()
    st, _, _ = O.add_cut(st, pid, hline(150), u, tier_choice="split")
    st, _, _ = O.add_cut(st, pid, hline(300), u)
    with pytest.raises(TierCraftError, match="two per tier"):
        O.add_cut(st, pid, hline(420), u)


def test_vertical_cuts_unlimited_and_tilt_keeps_kind():
    st, pid, u = three_tiers()
    for i in range(6):
        x = 100 + i * 120
        st, _, _ = O.add_cut(st, pid, vline(x, 60, 490), u)
    tid = st["pages"][pid]["tier_ids"][0]
    assert len([c for c in st["cuts"].values() if c["tier_id"] == tid]) == 6
    # a steeply tilted "horizontal" stays horizontal and counts toward the limit
    st, cid, _ = O.add_cut(st, pid, [["M", [60, 700]], ["L", [880, 900]]], u,
                           kind="horizontal", tier_choice="split")
    assert st["cuts"][cid]["kind"] == "horizontal"


def test_vertical_cut_through_stacked_panels_splits_both():
    st, pid, u = three_tiers()
    st, _, _ = O.add_cut(st, pid, hline(250), u, tier_choice="split")
    before = len(st["regions"])
    st, _, _ = O.add_cut(st, pid, vline(450, 60, 490), u)
    assert len(st["regions"]) == before + 2


def test_split_panel_and_grid():
    st, pid = fresh()
    u = units()
    st = O.grid(st, pid, 3, 3, u)
    assert len(st["regions"]) == 9
    st2, pid2 = fresh()
    rid = next(iter(st2["regions"]))
    st2 = O.split_panel(st2, pid2, rid, "vertical", 4, u)
    assert len(st2["regions"]) == 4


# -- merges -------------------------------------------------------------------

def test_merge_inside_tier_and_unmerge_restores_ids():
    st, pid, u = three_tiers()
    st, _, _ = O.add_cut(st, pid, vline(450, 60, 490), u)
    left = region_at(st, pid, u, 200, 200)
    right = region_at(st, pid, u, 700, 200)
    sid = seg_between(st, left, right)
    st2, _ = O.merge(st, [sid], u)
    assert left in st2["regions"] and right not in st2["regions"]
    st3, _ = O.merge(st2, [sid], u)          # idempotent
    assert st3["regions"].keys() == st2["regions"].keys()
    st4 = O.unmerge(st3, [sid], u)
    assert set(st4["regions"]) == set(st["regions"])
    assert st4["regions"][right]["cells"] == st["regions"][right]["cells"]
    st5 = O.unmerge(st4, [sid], u)           # idempotent
    assert st5["regions"].keys() == st4["regions"].keys()


def test_concatenation_allowed():
    st, pid, u = three_tiers()
    st, _, _ = O.add_cut(st, pid, vline(450, 60, 490), u)
    st, _, _ = O.add_cut(st, pid, vline(450, 520, 950), u)
    top_left = region_at(st, pid, u, 200, 200)
    mid_left = region_at(st, pid, u, 200, 700)
    st2, _ = O.merge(st, [seg_between(st, top_left, mid_left)], u)
    assert top_left in st2["regions"] and mid_left not in st2["regions"]


def test_partial_merge_refused():
    st, pid, u = three_tiers()
    st, _, _ = O.add_cut(st, pid, hline(250), u, tier_choice="split")
    lower_stack = region_at(st, pid, u, 400, 400)
    mid = region_at(st, pid, u, 400, 700)
    with pytest.raises(TierCraftError, match="partial merge"):
        O.merge(st, [seg_between(st, lower_stack, mid)], u)


def _three_columns_two_tiers():
    st, pid, u = three_tiers()
    for y0, y1 in ((60, 490), (520, 950)):
        st, _, _ = O.add_cut(st, pid, vline(330, y0, y1), u)
        st, _, _ = O.add_cut(st, pid, vline(620, y0, y1), u)
    return st, pid, u


def test_merge_up_the_middle_warns():
    st, pid, u = _three_columns_two_tiers()
    a = region_at(st, pid, u, 480, 200)
    b = region_at(st, pid, u, 480, 700)
    sid = seg_between(st, a, b)
    with pytest.raises(TierCraftError, match="up the middle"):
        O.merge(st, [sid], u)
    st2, notes = O.merge(st, [sid], u, up_middle_ok=True)
    assert b not in st2["regions"]
    u_hard = units(rules__merge_up_the_middle="hard")
    with pytest.raises(TierCraftError, match="hard"):
        O.merge(st, [sid], u_hard, up_middle_ok=True)


# -- rebuild ------------------------------------------------------------------

def test_rebuild_panels_and_gutter_widths():
    st, pid, u = three_tiers()
    st, _, _ = O.add_cut(st, pid, vline(450, 60, 490), u)
    st, res, rep = RB.rebuild(st, pid, u)
    assert not res.collapsed and rep == []
    left = res.panels[region_at(st, pid, u, 200, 200)]
    right = res.panels[region_at(st, pid, u, 700, 200)]
    gap = g.shape_bbox(right)[0] - g.shape_bbox(left)[2]
    assert gap == pytest.approx(u.w_v, abs=1e-6)


def test_rebuild_is_deterministic():
    st, pid, u = three_tiers()
    st, _, _ = O.add_cut(st, pid, vline(450, 60, 490), u)
    a, ra, _ = RB.rebuild(st, pid, u)
    b, rb, _ = RB.rebuild(a, pid, u)
    assert L.dumps(a) == L.dumps(b)
    assert ra.panels == rb.panels


def test_line_gutter_when_width_zero():
    u = units(gutters__vertical_width=0.0, gutters__horizontal_width=0.0)
    st, pid = fresh()
    st, _, _ = O.add_cut(st, pid, hline(500), u)
    st, res, _ = RB.rebuild(st, pid, u)
    assert len(res.panels) == 2 and res.line_gutters


def test_collapse_protection_walks_handle_back():
    st, pid, u = three_tiers()
    st, cid, _ = O.add_cut(st, pid, vline(450, 60, 490), u)
    st, _, _ = RB.rebuild(st, pid, u)
    # drag the divider almost onto the left page edge
    st["cuts"][cid]["path"] = vline(BLOCK[0] + 5, 60, 490)
    st2, res, rep = RB.rebuild(st, pid, u)
    assert rep and "Collapse protection" in rep[0]
    left = res.panels[region_at(st2, pid, u, BLOCK[0] + 1, 200)]
    x0, _, x1, _ = g.shape_bbox(left)
    assert x1 - x0 == pytest.approx(u.min_w, abs=0.05)


def test_crossed_handles_are_put_back():
    st, pid, u = three_tiers()
    st, c1, _ = O.add_cut(st, pid, vline(300, 60, 490), u)
    st, c2, _ = O.add_cut(st, pid, vline(600, 60, 490), u)
    st, _, _ = RB.rebuild(st, pid, u)
    st["cuts"][c1]["path"] = vline(750, 60, 490)
    st2, res, rep = RB.rebuild(st, pid, u)
    assert rep and not res.collapsed


def test_state_round_trip():
    st, pid, u = three_tiers()
    st, _, _ = O.add_cut(st, pid, vline(450, 60, 490), u)
    assert L.loads(L.dumps(st)) == st


def test_newer_state_refused():
    st, pid = fresh()
    st["version"] = 99
    with pytest.raises(TierCraftError, match="newer TierCraft"):
        L.loads(L.dumps(st))


def test_bezier_gutter_rebuilds():
    st, pid, u = three_tiers()
    path = [["M", [450, 60]], ["C", [300, 200], [600, 350], [450, 490]]]
    st, cid, _ = O.add_cut(st, pid, path, u)
    st, res, rep = RB.rebuild(st, pid, u)
    assert not res.collapsed
    assert st["cuts"][cid]["curve_type"] == "bezier"
