# SPDX-License-Identifier: GPL-2.0-or-later
"""Everything TierCraft reads from and writes to the SVG (spec section 8).

This is the only core module that imports inkex. It owns the layer stack,
the ``<metadata><tiercraft:state>`` record, the handles on Scaffold_Handles
and the derived panels, clip paths and borders.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import inkex
from lxml import etree

from . import geometry as g
from . import lattice as L
from . import pages as P
from .lattice import TierCraftError

NS = "urn:x-tiercraft:1"
inkex.addNS  # noqa: B018  (keep the import obviously used)
STATE_TAG = "{%s}state" % NS

LAYERS = [
    # id, label, printed
    ("tc-layer-guides", "Page_Guides", False),
    ("tc-layer-fills", "Panel_Masks_And_Fills", True),
    ("tc-layer-borders", "Panel_Borders", True),
    ("tc-layer-pop", "Pop_Panels", True),
    ("tc-layer-handles", "Scaffold_Handles", False),
    ("tc-layer-pace", "Pace_Readout", False),
    ("tc-layer-order", "Reading_Order", False),
]

HANDLE_STYLE = {
    "spine": "fill:none;stroke:#1e66f5;stroke-width:2.5;stroke-dasharray:10,4;stroke-opacity:0.9",
    "vertical": "fill:none;stroke:#d20f39;stroke-width:1.5;stroke-dasharray:6,3;stroke-opacity:0.9",
    "horizontal": "fill:none;stroke:#df8e1d;stroke-width:1.5;stroke-dasharray:6,3;stroke-opacity:0.9",
}
MARKER_OPEN = "fill:#40a02b;stroke:#ffffff;stroke-width:1"
MARKER_MERGED = "fill:#ffffff;stroke:#7c7f93;stroke-width:1.5"


# --------------------------------------------------------------------------
# Layers
# --------------------------------------------------------------------------


def ensure_layers(svg) -> Dict[str, inkex.Layer]:
    out = {}
    for lid, label, printed in LAYERS:
        layer = svg.getElementById(lid)
        if layer is None:
            layer = inkex.Layer.new(label, id=lid)
            svg.add(layer)
        if lid == "tc-layer-guides":
            layer.set("sodipodi:insensitive", "true")
        out[lid] = layer
    # keep the stack order of section 8.1, bottom to top
    for lid, _, _ in LAYERS:
        layer = out[lid]
        svg.remove(layer)
        svg.append(layer)
    return out


def missing_layers(svg) -> List[str]:
    return [label for lid, label, _ in LAYERS if svg.getElementById(lid) is None]


# --------------------------------------------------------------------------
# State
# --------------------------------------------------------------------------


def _metadata(svg):
    md = svg.find(inkex.addNS("metadata", "svg"))
    if md is None:
        md = svg.add(inkex.Metadata())
    return md


def read_state(svg) -> Optional[dict]:
    md = svg.find(inkex.addNS("metadata", "svg"))
    if md is None:
        return None
    node = md.find(STATE_TAG)
    if node is None:
        return None
    return L.loads(node.text or "{}")


def write_state(svg, state: dict) -> None:
    md = _metadata(svg)
    node = md.find(STATE_TAG)
    if node is None:
        node = etree.SubElement(md, STATE_TAG, nsmap={"tiercraft": NS})
    node.set("version", str(state["version"]))
    node.text = etree.CDATA(L.dumps(state))


def check_not_stripped(svg, state: Optional[dict]) -> None:
    """Section 8.3: a Plain or Optimized SVG save strips layer data."""
    handles = handle_elements(svg)
    if state is not None and missing_layers(svg):
        raise TierCraftError(
            "This file has TierCraft data but its TierCraft layers are missing (%s). It was "
            "probably saved as Plain or Optimized SVG, which strips Inkscape's layer data. "
            "Nothing was changed. Reopen the Inkscape SVG version of the file."
            % ", ".join(missing_layers(svg)))
    if state is None and handles:
        raise TierCraftError(
            "This file has TierCraft handles but no TierCraft data in its metadata. It was "
            "probably saved as Plain or Optimized SVG, which can drop unknown data. Nothing "
            "was changed. Reopen the Inkscape SVG version of the file.")


# --------------------------------------------------------------------------
# Handles
# --------------------------------------------------------------------------


def handle_elements(svg) -> List[inkex.BaseElement]:
    return list(svg.xpath("//*[@data-tc-cut-id]"))


def path_commands(elem) -> List[list]:
    """A path element's first subpath as absolute M/L/C commands in document
    coordinates, with every transform (including the Selector tool's) applied."""
    if not isinstance(elem, inkex.PathElement):
        elem_path = elem.get_path()
    else:
        elem_path = elem.path
    csp = elem_path.transform(elem.composed_transform()).to_superpath()
    if not csp or not csp[0]:
        raise TierCraftError("Handle %s has no path data." % elem.get_id())
    sub = csp[0]
    out = [["M", [sub[0][1][0], sub[0][1][1]]]]
    for prev, cur in zip(sub, sub[1:]):
        p_out, c_in, pt = prev[2], cur[0], cur[1]
        straight = (abs(p_out[0] - prev[1][0]) < 1e-9 and abs(p_out[1] - prev[1][1]) < 1e-9
                    and abs(c_in[0] - pt[0]) < 1e-9 and abs(c_in[1] - pt[1]) < 1e-9)
        if straight:
            out.append(["L", [pt[0], pt[1]]])
        else:
            out.append(["C", [p_out[0], p_out[1]], [c_in[0], c_in[1]], [pt[0], pt[1]]])
    return out


def commands_to_d(cmds: List[list]) -> str:
    parts = []
    for c in cmds:
        parts.append(c[0] + " " + " ".join("%.6g,%.6g" % (p[0], p[1]) for p in c[1:]))
    return " ".join(parts)


def read_handles(svg, state: dict) -> None:
    """Section 9 step 1: read every handle into the state, applying transforms.
    Duplicated IDs (Inkscape's Duplicate) and orphaned records stop the run."""
    seen: Dict[str, inkex.BaseElement] = {}
    dupes = []
    for elem in handle_elements(svg):
        cid = elem.get("data-tc-cut-id")
        if cid in seen:
            dupes.append(cid)
            continue
        seen[cid] = elem
    if dupes:
        raise TierCraftError(
            "Duplicated handles for cut(s) %s, probably from Duplicate (Ctrl+D). Delete the "
            "copies and run Rebuild again. Nothing was changed." % ", ".join(sorted(set(dupes))))
    unknown = sorted(set(seen) - set(state["cuts"]))
    if unknown:
        raise TierCraftError(
            "Handles %s are not in the TierCraft data (copied from another file?). Delete them "
            "and run Rebuild again. Nothing was changed." % ", ".join(unknown))
    orphans = sorted(set(state["cuts"]) - set(seen))
    if orphans:
        raise TierCraftError(
            "The handles of cut(s) %s were deleted. Undo the deletion (Ctrl+Z) and run Rebuild "
            "again; to remove a panel use Merge. Nothing was changed." % ", ".join(orphans))
    for cid, elem in seen.items():
        state["cuts"][cid]["path"] = path_commands(elem)


def draw_handles(svg, state: dict, layers, centres: Dict[str, List[g.Point]]) -> None:
    layer = layers["tc-layer-handles"]
    for elem in list(layer):
        if elem.get("data-tc-cut-id") or elem.get("data-tc-segment-id"):
            layer.remove(elem)
    for cid, cut in sorted(state["cuts"].items()):
        el = inkex.PathElement()
        el.set("id", "tc-cut-%s" % cid)
        el.set("d", commands_to_d(cut["path"]))
        el.set("data-tc-cut-id", cid)
        el.set("style", HANDLE_STYLE["spine" if cut["role"] == "spine" else cut["kind"]])
        el.label = "%s %s" % ("Tier gutter" if cut["role"] == "spine" else
                              "%s cut" % cut["kind"].capitalize(), cid)
        layer.add(el)
    radius = 4.0
    for sid, seg in sorted(state["segments"].items()):
        centre = centres.get(sid)
        if not centre:
            continue
        mid = g.point_at_length(centre, g.polyline_length(centre) / 2)
        el = inkex.Circle(cx=str(mid[0]), cy=str(mid[1]), r=str(radius))
        el.set("id", "tc-seg-%s" % sid)
        el.set("data-tc-segment-id", sid)
        el.set("style", MARKER_MERGED if seg["merged"] else MARKER_OPEN)
        el.label = "Segment %s%s" % (sid, " (merged)" if seg["merged"] else "")
        layer.add(el)


def selected_segments(svg, selection) -> List[str]:
    out = []
    for elem in selection.values():
        sid = elem.get("data-tc-segment-id")
        if sid:
            out.append(sid)
    return out


def selected_region(selection) -> Optional[str]:
    for elem in selection.values():
        rid = elem.get("data-tc-region-id")
        if rid:
            return rid
    return None


# --------------------------------------------------------------------------
# Derived panels, clips and borders
# --------------------------------------------------------------------------


def write_panels(svg, state: dict, layers, panels: Dict[str, g.Shape], stroke: float,
                 std: dict) -> None:
    fills, borders = layers["tc-layer-fills"], layers["tc-layer-borders"]
    defs = svg.defs
    present = set(panels)
    color = std["borders"]["stroke_color"]
    join = std["borders"]["line_join"]
    miter = std["borders"]["miter_limit"]
    for layer, prefix in ((fills, "tc-fill-"), (borders, "tc-border-")):
        for elem in list(layer):
            rid = elem.get("data-tc-region-id")
            if rid and rid not in present:
                layer.remove(elem)
    for rid, shape in sorted(panels.items()):
        d = g.shape_to_path_d(shape)
        reg = state["regions"][rid]
        width = reg["line_weight"] if reg.get("line_weight") else stroke
        # clip path, updated in place by its stable ID (section 9 step 11)
        clip = svg.getElementById("tc-clip-%s" % rid)
        if clip is None:
            clip = inkex.ClipPath()
            clip.set("id", "tc-clip-%s" % rid)
            clip.set("clipPathUnits", "userSpaceOnUse")
            defs.add(clip)
        for child in list(clip):
            clip.remove(child)
        cp = inkex.PathElement()
        cp.set("d", d)
        cp.set("id", "tc-clip-path-%s" % rid)
        clip.add(cp)
        fill = _get_or_make(svg, fills, "tc-fill-%s" % rid)
        fill.set("d", d)
        fill.set("data-tc-region-id", rid)
        fill.set("style", "fill:#ffffff;fill-opacity:0.001;stroke:none")
        fill.label = "Panel %s" % rid
        border = _get_or_make(svg, borders, "tc-border-%s" % rid)
        border.set("d", d)
        border.set("data-tc-region-id", rid)
        border.set("style", "fill:none;stroke:%s;stroke-width:%.4f;stroke-linejoin:%s;"
                            "stroke-miterlimit:%s" % (color, width, join, miter))
        border.label = "Border %s" % rid
    # re-point artwork clipped to a panel that a merge absorbed (section 3.3)
    absorbed = {}
    for rid, reg in state["regions"].items():
        for rec in reg["merged"]:
            absorbed[rec["id"]] = rid
    for elem in svg.xpath("//*[@clip-path]"):
        ref = elem.get("clip-path")
        if not ref.startswith("url(#tc-clip-"):
            continue
        target = ref[len("url(#tc-clip-"):-1]
        original = elem.get("data-tc-clip-region") or target
        if original in present:
            if target != original:
                elem.set("clip-path", "url(#tc-clip-%s)" % original)
            elem.attrib.pop("data-tc-clip-region", None)
        elif original in absorbed:
            elem.set("data-tc-clip-region", original)
            elem.set("clip-path", "url(#tc-clip-%s)" % absorbed[original])
    for rid in list(_stale_clips(svg, present, absorbed)):
        node = svg.getElementById("tc-clip-%s" % rid)
        if node is not None:
            node.getparent().remove(node)


def _stale_clips(svg, present, absorbed):
    for node in svg.defs.xpath("./svg:clipPath[starts-with(@id,'tc-clip-')]", namespaces=inkex.NSS):
        rid = node.get("id")[len("tc-clip-"):]
        if rid not in present and rid not in absorbed:
            yield rid


def _get_or_make(svg, layer, eid):
    el = svg.getElementById(eid)
    if el is None:
        el = inkex.PathElement()
        el.set("id", eid)
        layer.add(el)
    return el


def write_guides(svg, block: Tuple[float, float, float, float]) -> None:
    """Zone 2 guides, re-placed and re-locked on every Rebuild (section 2.2)."""
    nv = svg.namedview
    for guide in list(nv.get_guides()):
        if (guide.get("inkscape:label") or "").startswith("TierCraft "):
            nv.remove(guide)
    x0, y0, x1, y1 = block
    for pos, orient, name in ((y0, True, "top"), (y1, True, "bottom"),
                              (x0, False, "left"), (x1, False, "right")):
        guide = nv.add_guide(pos, orient, "TierCraft margin %s" % name)
        guide.set("inkscape:locked", "true")
    layer = svg.getElementById("tc-layer-guides")
    if layer is not None:
        rect = svg.getElementById("tc-live-area")
        if rect is None:
            rect = inkex.Rectangle()
            rect.set("id", "tc-live-area")
            layer.add(rect)
        rect.set("x", str(x0))
        rect.set("y", str(y0))
        rect.set("width", str(x1 - x0))
        rect.set("height", str(y1 - y0))
        rect.set("style", "fill:none;stroke:#04a5e5;stroke-width:0.5;stroke-dasharray:2,2")
        rect.label = "Live area"
