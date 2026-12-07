# SPDX-License-Identifier: GPL-2.0-or-later
"""Page access in both Inkscape page formats (spec section 7.3).

Inkscape 1.4 stores pages as ``inkscape:page`` elements in the namedview;
Inkscape 1.5 moves them to ``<view>`` elements. Phase 1 works on one page,
the document's page box; every page access goes through this module so the
1.5 format can be added in one place (Phase 3, spreads).
"""

from __future__ import annotations

from typing import List, Tuple

Box = Tuple[float, float, float, float]


def page_boxes(svg) -> List[Box]:
    """Each page's box (x0, y0, x1, y1) in document user units."""
    boxes: List[Box] = []
    try:
        pages = svg.namedview.get_pages()
    except Exception:  # older or newer inkex without get_pages
        pages = []
    for page in pages:
        x = float(page.get("x", 0))
        y = float(page.get("y", 0))
        w = float(page.get("width", 0))
        h = float(page.get("height", 0))
        if w > 0 and h > 0:
            boxes.append((x, y, x + w, y + h))
    if not boxes:
        vb = svg.get_viewbox()
        boxes.append((vb[0], vb[1], vb[0] + vb[2], vb[1] + vb[3]))
    return boxes


def set_single_page(svg, width_in: float, height_in: float) -> Box:
    """Size the document as one page of the given size in inches; user units are px."""
    w_px, h_px = width_in * 96.0, height_in * 96.0
    svg.set("width", "%.6gin" % width_in)
    svg.set("height", "%.6gin" % height_in)
    svg.set("viewBox", "0 0 %.6g %.6g" % (w_px, h_px))
    nv = svg.namedview
    import inkex
    for page in list(nv.findall(inkex.addNS("page", "inkscape"))):
        nv.remove(page)
    nv.set("inkscape:document-units", "in")
    return (0.0, 0.0, w_px, h_px)
