# TierCraft

**TierCraft** is a free extension suite for [Inkscape](https://inkscape.org) that lays out comic-book pages the way the craft teaches them: **tiers first, then panels**. You carve one panel block per page with tier cuts, splits and merges, edit ordinary Inkscape handle paths with the native tools and snapping, and run **Rebuild Panels**. Gutter width follows the cut's angle, so tilted and curved gutters keep exact, consistent proportions:

```
W(θ) = W_v + (W_h − W_v)·sin²θ
```

TierCraft enforces only the few rules that keep the tier structure sound, warns on two risky choices, and leaves every other layout decision to the artist.

## Status

**Phase 1 (core lattice)** is in progress. It covers:

- **Composition:** one page, with its margins, locked guides and panel block (New Composition).
- **Tiers:** created from the first full-width horizontal cuts, with the one-time tier question. Add Tier asks for confirmation above the standard count.
- **Cuts:** vertical cuts limited only by the minimum panel size; at most two horizontal cuts per tier, with a third refused. Split Panel and R × C grids are included.
- **Merging:** Merge and Unmerge, each idempotent. Concatenation is allowed, merging up the middle needs confirmation, and partial merges are refused.
- **Gutters:** W(θ) gutters on straight, polyline and Bézier cuts, with line gutters at zero width.
- **Rebuild:** applies the Selector tool's transforms and reports duplicated or deleted handles. It also guards against collapse by walking a handle back to the minimum panel size, keeps panel IDs stable, keeps clip paths in place, and moves clipped art through merges.

Later phases add outer-edge handles, gutter edge offsets, pop panels, border modes and Flatten (Phase 2); then spreads, preset libraries, Bristol print, layered PSD and breakdown templates (Phase 3).

## Install

1. Copy the `tiercraft/` folder into Inkscape's user extensions folder:
   - Linux and macOS: `~/.config/inkscape/extensions/`
   - Windows: `%APPDATA%\inkscape\extensions\`
2. Restart Inkscape. The commands appear under **Extensions ▸ TierCraft**.

TierCraft needs nothing beyond Inkscape 1.4 or later: no internet access and no package installs. Its geometry runs on vendored pure-Python libraries (clipping 6.0.0 and its dependencies, all MIT), with their licenses in `tiercraft/tiercraft_core/vendor/LICENSES/`.

## Using Phase 1

1. In a new document, run **New Composition**. Tick "Lay down standard tiers now" for equal tiers.
2. **Cut:** draw a line across the panels with the Pen or Bézier tool, select it, and run **Cut, Split Panel or Grid** (Cut tab).
   - The first full-width horizontal cuts become tier gutters, up to the project's standard count.
   - After that, the Tier choice field answers the one-time tier question.
3. **Reshape:** move or reshape the dashed handles on `Scaffold_Handles` with the Selector or Node tool, then run **Rebuild Panels**.
4. **Merge:** select the green segment markers and run **Merge Segment**. Merged markers turn white; select them and run **Unmerge Segment** to undo.
5. **Draw:** clip your artwork to a panel's clip path (`tc-clip-R…`). It stays clipped through rebuilds and merges.

Settings come from `project_standards.json` beside the saved SVG when it exists. Otherwise they come from the values chosen in New Composition, which are stored in the document.

## Development

The tests run outside Inkscape:

```
python -m pip install --no-deps inkex==1.4.1
python -m pip install lxml numpy tinycss2 cssselect packaging pytest
python -m pytest
```

`tiercraft_core` is pure Python apart from `svgdoc.py` and `command.py`, which use inkex.

## License

TierCraft is free software under the **GNU General Public License, version 2 or (at your option) any later version** (GPL-2.0-or-later), the same license as Inkscape. See [LICENSE](LICENSE).

`docs/clip-frame-format.md` records what the project learned about Clip Studio Paint's `.clip` frame data. It is unofficial and not affiliated with or endorsed by Celsys.
