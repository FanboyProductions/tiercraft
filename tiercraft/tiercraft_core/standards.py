# SPDX-License-Identifier: GPL-2.0-or-later
"""project_standards.json: loading, validation and unit conversion (spec section 10).

All lengths in the file are print size in ``units``. The document is built at
print size x ``working_scale``, in Inkscape user units (px, 96 per inch).
Phase 1 reads the page, margins, gutters, grid, min_panel, rules,
snap tolerance and borders blocks; presets arrive with Phase 3.
"""

from __future__ import annotations

import copy
import json
import os
from typing import Optional

PX_PER = {"in": 96.0, "mm": 96.0 / 25.4, "cm": 96.0 / 2.54, "pt": 96.0 / 72.0, "px": 1.0}

DEFAULTS = {
    "schema_version": 2,
    "project_name": "Untitled Issue #1",
    "page_preset": "us_direct_market_floppy",
    "gutter_preset": "western_modern",
    "units": "in",
    "working_scale": 1.5,
    "reading_direction": "LTR",
    "page": {"trim_width": 6.625, "trim_height": 10.1875, "bleed_margin": 0.125,
             "fold_overlap": 0.0},
    "margins": {"top": 0.375, "bottom": 0.375, "outer_edge": 0.375,
                "inner_binding": 0.375, "seam_ratio": 1.0},
    "gutters": {"vertical_width": 0.125, "horizontal_width": 0.125,
                "interpolation": "sin_squared", "default_pop_halo": "interpolated",
                "edge_snap": "half_gutter", "edge_snap_guides_per_side": 8},
    "default_grid": {"tiers": 3, "columns_per_tier": 3},
    "min_panel": {"width": 0.0625, "height": 0.0625},
    "rules": {"merge_up_the_middle": "warn"},
    "snap_tolerance_mm": 0.5,
    "borders": {"stroke_width_pt": 1.5, "stroke_color": "#000000",
                "line_join": "miter", "miter_limit": 4.0},
    "bristol_print": {"board_preset": "us_comic_bristol_11x17", "non_repro_hex": "#A4D8F0",
                      "non_repro_tint": 1.0, "include_safe_zone_hairline": True},
}

GUTTER_PRESETS = {
    # print-size W_v, W_h and their unit (section 4.1)
    "western_modern": (0.125, 0.125, "in"),
    "western_classic": (0.25, 0.25, "in"),
    "western_tight": (0.08, 0.08, "in"),
    "manga_shogakukan": (2.5, 4.5, "mm"),
    "manga_commercial": (0.95, 2.4, "mm"),
    "manga_tankobon_median": (1.5, 2.8, "mm"),
}

FILENAME = "project_standards.json"


class StandardsError(ValueError):
    pass


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def validate(std: dict) -> None:
    tiers = std["default_grid"]["tiers"]
    if not isinstance(tiers, int) or not 1 <= tiers <= 10:
        raise StandardsError("default_grid.tiers must be a whole number from 1 to 10.")
    for k in ("width", "height"):
        if std["min_panel"][k] <= 0:
            raise StandardsError("min_panel.%s must be greater than 0." % k)
    if not 0 <= std["margins"]["seam_ratio"] <= 1:
        raise StandardsError("margins.seam_ratio must be between 0 and 1.")
    if std["gutters"]["edge_snap"] not in ("half_gutter", "off"):
        raise StandardsError('gutters.edge_snap must be "half_gutter" or "off".')
    if std["rules"]["merge_up_the_middle"] not in ("warn", "hard"):
        raise StandardsError('rules.merge_up_the_middle must be "warn" or "hard".')
    if std["units"] not in PX_PER:
        raise StandardsError("units must be one of %s." % ", ".join(sorted(PX_PER)))
    for k in ("vertical_width", "horizontal_width"):
        if std["gutters"][k] < 0:
            raise StandardsError("gutters.%s cannot be negative." % k)
    if std["reading_direction"] not in ("LTR", "RTL"):
        raise StandardsError('reading_direction must be "LTR" or "RTL".')


def load(directory: Optional[str], fallback: Optional[dict] = None) -> dict:
    """The project's standards: the file beside the SVG if there is one,
    otherwise the copy stored in the document, otherwise the defaults."""
    std = copy.deepcopy(DEFAULTS)
    if fallback:
        std = _merge(std, fallback)
    if directory:
        path = os.path.join(directory, FILENAME)
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as fh:
                try:
                    std = _merge(DEFAULTS, json.load(fh))
                except json.JSONDecodeError as exc:
                    raise StandardsError("%s is not valid JSON: %s" % (path, exc))
    validate(std)
    return std


class Units:
    """Print-size values of a standards dict converted to document user units."""

    def __init__(self, std: dict):
        self.std = std
        self.scale = PX_PER[std["units"]] * float(std["working_scale"])
        mm = PX_PER["mm"] * float(std["working_scale"])
        g = std["gutters"]
        self.w_v = g["vertical_width"] * self.scale
        self.w_h = g["horizontal_width"] * self.scale
        self.min_w = std["min_panel"]["width"] * self.scale
        self.min_h = std["min_panel"]["height"] * self.scale
        self.snap = std["snap_tolerance_mm"] * PX_PER["mm"]
        self.stroke = std["borders"]["stroke_width_pt"] * PX_PER["pt"] * float(std["working_scale"])
        self.tolerance = 0.01 * mm  # flatness for Bezier sampling, 0.01 mm (section 9)
        self.tiers = std["default_grid"]["tiers"]
        self.merge_rule = std["rules"]["merge_up_the_middle"]

    def length(self, value: float) -> float:
        return value * self.scale


def apply_gutter_preset(std: dict, preset: str) -> dict:
    w_v, w_h, unit = GUTTER_PRESETS[preset]
    factor = PX_PER[unit] / PX_PER[std["units"]]
    std = copy.deepcopy(std)
    std["gutter_preset"] = preset
    std["gutters"]["vertical_width"] = round(w_v * factor, 6)
    std["gutters"]["horizontal_width"] = round(w_h * factor, 6)
    return std
