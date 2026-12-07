# SPDX-License-Identifier: GPL-2.0-or-later
"""Pure geometry for TierCraft: W(theta), cut sampling, gutter ribbons and the
boolean-operation wrapper (spec sections 4.1, 7.2 and 9).

Shapes passed between modules are plain Python data:

* a *point* is ``(x, y)``;
* a *ring* is a list of points, closed implicitly;
* a *shape* is a list of polygons, each ``(outer_ring, [hole_ring, ...])``.

Only this module (and later ``poppanel.py``) imports the vendored ``clipping``
library, through :func:`subtract`, :func:`unite` and :func:`intersect`, so the
library can be swapped without touching the rest of TierCraft.
"""

from __future__ import annotations

import math
from typing import Iterable, List, Sequence, Tuple

from . import vendor_path  # noqa: F401  (puts the vendored libraries on sys.path)

Point = Tuple[float, float]
Ring = List[Point]
Polygon = Tuple[Ring, List[Ring]]
Shape = List[Polygon]

# --------------------------------------------------------------------------
# Gutter width, section 4.1
# --------------------------------------------------------------------------


def gutter_width(theta: float, w_v: float, w_h: float) -> float:
    """W(theta) = W_v + (W_h - W_v) * sin^2(theta).

    ``theta`` is the unsigned angle (radians) between the cut's local tangent
    and the vertical axis: 0 for a vertical cut, pi/2 for a horizontal one.
    """
    s = math.sin(theta)
    return w_v + (w_h - w_v) * s * s


def tangent_angle_from_vertical(dx: float, dy: float) -> float:
    """Unsigned angle in [0, pi/2] between the direction (dx, dy) and the y axis."""
    length = math.hypot(dx, dy)
    if length == 0:
        return 0.0
    return math.acos(min(1.0, abs(dy) / length))


def signed_angle_deg(p0: Point, p1: Point, kind: str) -> float:
    """Rotation of a cut's chord from its base orientation, clockwise positive
    as seen on the page (SVG y runs down, so screen clockwise is the usual
    mathematical sign of atan2 in SVG coordinates)."""
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    if kind == "horizontal":
        if dx < 0:
            dx, dy = -dx, -dy
        ang = math.degrees(math.atan2(dy, dx))
    else:
        if dy < 0:
            dx, dy = -dx, -dy
        ang = -math.degrees(math.atan2(dx, dy))
    return round(ang, 6)


# --------------------------------------------------------------------------
# Sampling of cut paths, section 9 step 6
# --------------------------------------------------------------------------


def _cubic_point(p0, p1, p2, p3, t):
    mt = 1 - t
    a = mt * mt * mt
    b = 3 * mt * mt * t
    c = 3 * mt * t * t
    d = t * t * t
    return (a * p0[0] + b * p1[0] + c * p2[0] + d * p3[0],
            a * p0[1] + b * p1[1] + c * p2[1] + d * p3[1])


def flatten_cubic(p0, p1, p2, p3, tolerance: float, depth: int = 0) -> List[Point]:
    """Adaptive subdivision of a cubic Bezier into points (excluding p0)."""
    # flatness: distance of control points from the chord
    dx, dy = p3[0] - p0[0], p3[1] - p0[1]
    chord = math.hypot(dx, dy)
    if chord == 0:
        d1 = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        d2 = math.hypot(p2[0] - p0[0], p2[1] - p0[1])
        flat = max(d1, d2)
    else:
        d1 = abs((p1[0] - p0[0]) * dy - (p1[1] - p0[1]) * dx) / chord
        d2 = abs((p2[0] - p0[0]) * dy - (p2[1] - p0[1]) * dx) / chord
        flat = max(d1, d2)
    if flat <= tolerance or depth >= 16:
        return [p3]
    # de Casteljau split at t = 0.5
    p01 = ((p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2)
    p12 = ((p1[0] + p2[0]) / 2, (p1[1] + p2[1]) / 2)
    p23 = ((p2[0] + p3[0]) / 2, (p2[1] + p3[1]) / 2)
    p012 = ((p01[0] + p12[0]) / 2, (p01[1] + p12[1]) / 2)
    p123 = ((p12[0] + p23[0]) / 2, (p12[1] + p23[1]) / 2)
    mid = ((p012[0] + p123[0]) / 2, (p012[1] + p123[1]) / 2)
    return (flatten_cubic(p0, p01, p012, mid, tolerance, depth + 1)
            + flatten_cubic(mid, p123, p23, p3, tolerance, depth + 1))


def sample_segments(segments: Sequence[Tuple], tolerance: float) -> List[Point]:
    """Sample a cut given as a list of drawing commands.

    Each item is ``("M", p)``, ``("L", p)`` or ``("C", c1, c2, p)`` in absolute
    coordinates. Lines contribute their end points, cubics are subdivided to
    ``tolerance``. Consecutive duplicate points are dropped.
    """
    pts: List[Point] = []
    current = None
    for seg in segments:
        op = seg[0]
        if op == "M":
            current = seg[1]
            if not pts:
                pts.append(current)
        elif op == "L":
            current = seg[1]
            pts.append(current)
        elif op == "C":
            pts.extend(flatten_cubic(current, seg[1], seg[2], seg[3], tolerance))
            current = seg[3]
        else:
            raise ValueError("unsupported path command %r" % (op,))
    return dedupe(pts)


def dedupe(pts: Iterable[Point], eps: float = 1e-9) -> List[Point]:
    out: List[Point] = []
    for p in pts:
        if not out or abs(p[0] - out[-1][0]) > eps or abs(p[1] - out[-1][1]) > eps:
            out.append((float(p[0]), float(p[1])))
    return out


# --------------------------------------------------------------------------
# Polyline helpers
# --------------------------------------------------------------------------


def polyline_length(pts: Sequence[Point]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


def extend_polyline(pts: Sequence[Point], start: float, end: float) -> List[Point]:
    """Extend (positive) or leave the polyline's two ends along their end tangents."""
    pts = list(pts)
    if len(pts) < 2:
        return pts
    if start > 0:
        (x0, y0), (x1, y1) = pts[0], pts[1]
        d = math.hypot(x1 - x0, y1 - y0) or 1.0
        pts.insert(0, (x0 - (x1 - x0) / d * start, y0 - (y1 - y0) / d * start))
    if end > 0:
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        d = math.hypot(x1 - x0, y1 - y0) or 1.0
        pts.append((x1 + (x1 - x0) / d * end, y1 + (y1 - y0) / d * end))
    return pts


def segment_intersection(a0: Point, a1: Point, b0: Point, b1: Point):
    """Intersection of segments a and b: returns (t, u, point) or None,
    with t along a and u along b, both in [0, 1]."""
    rx, ry = a1[0] - a0[0], a1[1] - a0[1]
    sx, sy = b1[0] - b0[0], b1[1] - b0[1]
    den = rx * sy - ry * sx
    if abs(den) < 1e-15:
        return None
    qx, qy = b0[0] - a0[0], b0[1] - a0[1]
    t = (qx * sy - qy * sx) / den
    u = (qx * ry - qy * rx) / den
    if -1e-12 <= t <= 1 + 1e-12 and -1e-12 <= u <= 1 + 1e-12:
        return t, u, (a0[0] + t * rx, a0[1] + t * ry)
    return None


def polyline_intersections(a: Sequence[Point], b: Sequence[Point]):
    """All crossings of polylines a and b as (arc length along a, point)."""
    hits = []
    acc = 0.0
    for i in range(len(a) - 1):
        seg_len = math.hypot(a[i + 1][0] - a[i][0], a[i + 1][1] - a[i][1])
        for j in range(len(b) - 1):
            r = segment_intersection(a[i], a[i + 1], b[j], b[j + 1])
            if r:
                hits.append((acc + r[0] * seg_len, r[2]))
        acc += seg_len
    hits.sort(key=lambda h: h[0])
    return hits


def point_at_length(pts: Sequence[Point], s: float) -> Point:
    acc = 0.0
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        if acc + d >= s and d > 0:
            t = (s - acc) / d
            return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
        acc += d
    return pts[-1]


def sub_polyline(pts: Sequence[Point], s0: float, s1: float) -> List[Point]:
    """The part of a polyline between arc lengths s0 and s1 (s0 < s1)."""
    out = [point_at_length(pts, s0)]
    acc = 0.0
    for a, b in zip(pts, pts[1:]):
        d = math.hypot(b[0] - a[0], b[1] - a[1])
        acc += d
        if s0 < acc < s1:
            out.append(b)
    out.append(point_at_length(pts, s1))
    return dedupe(out)


def y_at_x(pts: Sequence[Point], x: float) -> float:
    """y of a mostly horizontal polyline at x (extrapolated at the ends)."""
    pts = sorted(pts) if pts[0][0] > pts[-1][0] else list(pts)
    if x <= pts[0][0]:
        a, b = pts[0], pts[1]
    elif x >= pts[-1][0]:
        a, b = pts[-2], pts[-1]
    else:
        for a, b in zip(pts, pts[1:]):
            if a[0] <= x <= b[0]:
                break
    if b[0] == a[0]:
        return a[1]
    return a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])


def x_at_y(pts: Sequence[Point], y: float) -> float:
    """x of a mostly vertical polyline at y (extrapolated at the ends)."""
    swapped = [(p[1], p[0]) for p in pts]
    return y_at_x(swapped, y)


# --------------------------------------------------------------------------
# Ribbons, section 9 step 7
# --------------------------------------------------------------------------


def _unit_normal(a: Point, b: Point) -> Point:
    dx, dy = b[0] - a[0], b[1] - a[1]
    d = math.hypot(dx, dy) or 1.0
    return (-dy / d, dx / d)


def offset_polyline(pts: Sequence[Point], widths: Sequence[float],
                    miter_limit: float = 4.0) -> List[Point]:
    """Offset a polyline to its left (normal (-dy, dx)) by a per-segment
    distance ``widths[k]`` for segment k, joining segments with miters
    limited to ``miter_limit`` times the larger offset (bevel beyond)."""
    n = len(pts)
    normals = [_unit_normal(pts[k], pts[k + 1]) for k in range(n - 1)]
    out: List[Point] = []
    first = (pts[0][0] + normals[0][0] * widths[0], pts[0][1] + normals[0][1] * widths[0])
    out.append(first)
    for k in range(1, n - 1):
        n1, n2 = normals[k - 1], normals[k]
        h1, h2 = widths[k - 1], widths[k]
        p = pts[k]
        # offset lines: q . n1 = p . n1 + h1 ; q . n2 = p . n2 + h2
        det = n1[0] * n2[1] - n1[1] * n2[0]
        if abs(det) < 1e-9:
            h = (h1 + h2) / 2
            out.append((p[0] + n1[0] * h, p[1] + n1[1] * h))
            continue
        c1 = p[0] * n1[0] + p[1] * n1[1] + h1
        c2 = p[0] * n2[0] + p[1] * n2[1] + h2
        qx = (c1 * n2[1] - c2 * n1[1]) / det
        qy = (n1[0] * c2 - n2[0] * c1) / det
        if math.hypot(qx - p[0], qy - p[1]) > miter_limit * max(abs(h1), abs(h2), 1e-12):
            out.append((p[0] + n1[0] * h1, p[1] + n1[1] * h1))
            out.append((p[0] + n2[0] * h2, p[1] + n2[1] * h2))
        else:
            out.append((qx, qy))
    last = (pts[-1][0] + normals[-1][0] * widths[-1], pts[-1][1] + normals[-1][1] * widths[-1])
    out.append(last)
    return out


def segment_half_widths(pts: Sequence[Point], w_v: float, w_h: float) -> List[float]:
    """Half of W(theta) for each straight piece of a sampled cut."""
    return [gutter_width(tangent_angle_from_vertical(b[0] - a[0], b[1] - a[1]), w_v, w_h) / 2
            for a, b in zip(pts, pts[1:])]


def ribbon(pts: Sequence[Point], w_v: float, w_h: float, min_half: float = 0.0,
           extend_start: float = 0.0, extend_end: float = 0.0) -> Ring:
    """The gutter ribbon G_e of a sampled centreline (section 9 step 7).

    Each side is offset by max(min_half, W(theta)/2); edge offsets arrive in
    Phase 2. The ends are first extended along their tangents.
    """
    line = extend_polyline(pts, extend_start, extend_end)
    halves = [max(min_half, h) for h in segment_half_widths(line, w_v, w_h)]
    left = offset_polyline(line, halves)
    right = offset_polyline(line, [-h for h in halves])
    return left + right[::-1]


def max_half_width(w_v: float, w_h: float) -> float:
    return max(w_v, w_h) / 2


# --------------------------------------------------------------------------
# Boolean operations (the thin wrapper of section 7.2)
# --------------------------------------------------------------------------

_ROUND = 9


def _ctx():
    from ground.base import get_context
    return get_context()


def _to_lib(shape: Shape):
    ctx = _ctx()
    P, C, Pg, M = ctx.point_cls, ctx.contour_cls, ctx.polygon_cls, ctx.multipolygon_cls
    polys = []
    for outer, holes in shape:
        if len(outer) < 3:
            continue
        polys.append(Pg(C([P(float(x), float(y)) for x, y in outer]),
                        [C([P(float(x), float(y)) for x, y in h]) for h in holes if len(h) >= 3]))
    return M(polys)


def _ring_from(contour) -> Ring:
    return [(round(float(v.x), _ROUND), round(float(v.y), _ROUND)) for v in contour.vertices]


def _from_lib(result) -> Shape:
    name = type(result).__name__
    if name == "Empty":
        return []
    if name == "Polygon":
        polys = [result]
    elif name == "Multipolygon":
        polys = list(result.polygons)
    else:  # Mix or other: keep only the polygonal part
        polys = []
        if hasattr(result, "shaped") and type(result.shaped).__name__ != "Empty":
            return _from_lib(result.shaped)
    shape: Shape = []
    for p in polys:
        outer = dedupe(_ring_from(p.border))
        holes = [dedupe(_ring_from(h)) for h in p.holes]
        if len(outer) >= 3:
            shape.append((outer, [h for h in holes if len(h) >= 3]))
    return shape


def as_shape(ring: Ring) -> Shape:
    return [(list(ring), [])]


def subtract(a: Shape, b: Shape) -> Shape:
    """a minus b."""
    from clipping.planar import subtract_multipolygons
    if not a:
        return []
    if not b:
        return a
    return _from_lib(subtract_multipolygons(_to_lib(a), _to_lib(b)))


def unite(a: Shape, b: Shape) -> Shape:
    from clipping.planar import unite_multipolygons
    if not a:
        return b
    if not b:
        return a
    return _from_lib(unite_multipolygons(_to_lib(a), _to_lib(b)))


def intersect(a: Shape, b: Shape) -> Shape:
    from clipping.planar import intersect_multipolygons
    if not a or not b:
        return []
    return _from_lib(intersect_multipolygons(_to_lib(a), _to_lib(b)))


def unite_all(shapes: Iterable[Shape]) -> Shape:
    out: Shape = []
    for s in shapes:
        out = unite(out, s)
    return out


def ring_area(ring: Sequence[Point]) -> float:
    s = 0.0
    for (x0, y0), (x1, y1) in zip(ring, list(ring[1:]) + [ring[0]]):
        s += x0 * y1 - x1 * y0
    return s / 2


def shape_area(shape: Shape) -> float:
    return sum(abs(ring_area(o)) - sum(abs(ring_area(h)) for h in hs) for o, hs in shape)


def shape_bbox(shape: Shape):
    xs = [p[0] for o, _ in shape for p in o]
    ys = [p[1] for o, _ in shape for p in o]
    if not xs:
        return None
    return (min(xs), min(ys), max(xs), max(ys))


def bbox_overlap(a, b, pad: float = 0.0) -> bool:
    return not (a[2] + pad < b[0] or b[2] + pad < a[0] or a[3] + pad < b[1] or b[3] + pad < a[1])


def rect(x0: float, y0: float, x1: float, y1: float) -> Ring:
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def side_polygon(pts: Sequence[Point], side: str, box) -> Ring:
    """The region on one side of a polyline that spans the box.

    ``side`` is "above", "below" (for a left-to-right polyline) or "left",
    "right" (for a top-to-bottom polyline). The polyline is extended past the
    box along its end tangents and closed around the box's far corners.
    """
    x0, y0, x1, y1 = box
    pad = max(x1 - x0, y1 - y0) * 4 + 10
    if side in ("above", "below"):
        line = sorted(pts, key=lambda p: p[0]) if pts[0][0] > pts[-1][0] else list(pts)
        line = extend_polyline(line, pad, pad)
        far = y0 - pad * 2 if side == "above" else y1 + pad * 2
        return line + [(line[-1][0], far), (line[0][0], far)]
    line = list(pts) if pts[0][1] <= pts[-1][1] else list(pts)[::-1]
    line = extend_polyline(line, pad, pad)
    far = x0 - pad * 2 if side == "left" else x1 + pad * 2
    return line + [(far, line[-1][1]), (far, line[0][1])]


def ring_to_path_d(ring: Sequence[Point]) -> str:
    return "M " + " L ".join("%.4f,%.4f" % p for p in ring) + " Z"


def shape_to_path_d(shape: Shape) -> str:
    parts = []
    for outer, holes in shape:
        parts.append(ring_to_path_d(outer))
        parts.extend(ring_to_path_d(h) for h in holes)
    return " ".join(parts)


def components(shape: Shape) -> List[Shape]:
    return [[p] for p in shape]
