# Clip Studio Paint `.clip` Frame Data: Field Notes

These notes record what the TierCraft project learned about how Clip Studio Paint stores comic frames (frame-border folders) in its `.clip` files. They come from reading sample pages saved by Clip Studio Paint 1.8.5 and from test files written by hand and opened in that version. The format is unpublished and these notes are unofficial. They are not affiliated with or endorsed by Celsys, and later versions may differ. Every statement here was checked against a real file; anything not yet understood is marked unknown.

The notes ship with TierCraft under its license, GPL-2.0-or-later, so that other free tools can read and write Clip Studio frames too. `tools/clip_inspect.py` is a small read-only inspector that prints every frame shape in a file.

The outer container (the chunks and the embedded database) was described before by the community's reverse-engineering work, such as the unofficial csp-format library (Rust, MIT). The frame shape data in sections 3 to 5 was worked out by this project.

## 1. Container

All integers are big-endian.

- **File header (24 bytes):** the ASCII text `CSFCHUNK`, a u64 holding the total file size, and a u64 holding 24, the offset of the first chunk.
- **Chunks:** each chunk is `CHNK`, a 4-letter type, a u64 body length, then the body. They come in this order:
  - `Head` (40 bytes): a u64 of 256 (meaning unknown), a u64 holding **the file offset of the `SQLi` chunk**, a u64 of 16, and a 16-byte id.
  - `Exta`, repeated: external data blocks (section 2).
  - `SQLi`: a complete SQLite database (section 2).
  - `Foot`: an empty body.
- **When a chunk changes size**, a writer must update four things: that chunk's length, the `Offset` of every later `Exta` in the `ExternalChunk` table, the `SQLi` offset in `Head`, and the file size in the header.

## 2. Database and Layers

These are the useful tables and columns:

- `Canvas`: `CanvasWidth` and `CanvasHeight` are in the document's unit (millimetres in the samples), and `CanvasResolution` is in dpi. Frame coordinates are **pixels** at that resolution.
- `ExternalChunk(ExternalID, Offset)`: `Offset` is the file offset of the `CHNKExta` chunk that holds that id.
- `VectorObjectList(LayerId, VectorData)`: `VectorData` is the external id (`extrnlid` plus 32 hex digits) of a layer's vector data.
- `Layer`:
  - **Tree:** `MainId` is the layer's id. `LayerFolder` is 1 for a folder. `LayerFirstChildIndex` gives a folder's first child, and `LayerNextIndex` the next sibling. Siblings run from bottom to top.
  - **Frame-border folder:** `LayerMasking` = 114 and `MaterialContentType` = 100. The folder also references cached images: `ComicFrameLineMipmap` (the border), `LayerLayerMaskMipmap` (the mask) and `LayerRenderMipmap`.
  - **Frame background layer:** a child layer with `MaterialContentType` = 160. It is the opaque fill Clip Studio puts behind a frame stacked over others.
  - **Visibility:** `LayerVisibility` is 1 on ordinary visible layers and 3 on visible frame folders. Setting a frame folder to 2 hid its border and background but still showed its mask outline.

The vector data of an `Exta` chunk is laid out as follows: a u64 of 40, the 40-byte ASCII id, a u64 data size, then the data. The data is **one or more shapes placed one after another**.

## 3. Shape Header (96 bytes)

| Offset | Type | Meaning |
|---|---|---|
| 0 | u32 | header size, 96 |
| 4 | u32 | 72 |
| 8 | u32 | point record size: 88 (straight or spline), 104 (quadratic Bézier), 120 (cubic Bézier) |
| 12 | u32 | 88 |
| 16 | u32 | number of points |
| 20 | u32 | shape flags (table below) |
| 24 | 4 × i32 | bounding box: left, top, right, bottom, in pixels, widened as in section 4 |
| 40–71 | | unknown; copied unchanged from a sample |
| 72 | u32 | 0x10 or 0x410 on bordered shapes, 0x400 on borderless shapes (seen; meaning unknown) |
| 84 | f64 | **line width** in pixels; **0 makes the shape borderless** |
| 92 | u32 | unknown id; copied unchanged |

| Flags | Shape |
|---|---|
| 0x1118 | straight polygon, corner points |
| 0x1188 | smooth spline through the points (fits a uniform Catmull-Rom curve to about 2 px) |
| 0x3188 | freehand spline; the 0x2000 bit marks a freehand stroke, and the points carry pressure-like values |
| 0x1128 | quadratic Bézier, one control point per segment |
| 0x1148 | cubic Bézier, two control points per segment |

The outline is always closed: the last point joins the first.

## 4. Point Record

| Offset | Type | Meaning |
|---|---|---|
| 0 | 2 × f64 | x, y in pixels. Clip Studio stores pixel-centred values such as 911.501 |
| 16 | 4 × i32 | bounds of the segment from this point to the next, widened (below) |
| 32 | u32 | point type: 3 = corner on bordered shapes, 1 on borderless shapes, 0 = smooth |
| 36 | 7 × f32 | 1, 1, 0, 0, 1, 1, 1 in every straight sample |
| 64 | f32 | corner miter length = line width ÷ sin(corner angle ÷ 2), capped at 60; 0 on borderless shapes |
| 68 | 2 × f32 | unit direction of the miter, pointing to the outer side of the turn; 0 on borderless shapes |
| 76 | f32 | usually 0; meaning unknown |
| 80 | 2 × u32 | unknown; copied unchanged |
| 88 | 2 × f64 | quadratic Bézier: the control point of the segment to the next point |
| 88 | 4 × f64 | cubic Bézier: both control points (c1, c2) of the segment to the next point |

- **Segment bounds** are the bounds of the segment's points and control points, widened on each side by about the line width. In the Bézier samples the margin is the line width (checked to half a pixel); in the straight bordered samples it is the line width plus about 3 px; on borderless shapes it is 1 px.
- On the first point of a cubic shape, c1 is often equal to the point itself.

## 5. How Clip Studio Draws a Frame Folder

- **Mask:** the folder's art mask is the **union** of all its shapes.
- **Borders:** each bordered shape draws its own complete border, including along edges it shares with another shape in the same folder.
- **Borderless shapes:** a borderless shape adds to the mask, and it hides any border lying underneath it. This is how an artist "opens" a frame edge.
- **Holes:** Clip Studio's tools cannot cut a hole in a frame. A file can still show one: two interlocking halves in one folder, split straight through the hole, with a borderless strip over each split line (from the line's centre to half the line width plus 1 px on each side). Once redrawn, the cut edges are completely hidden and the mask is clean (Test03, confirmed in 1.8.5).
- **Cached images:** when it opens a file, Clip Studio shows the cached border and mask images (section 2), not the shapes. A frame redraws from its shapes only once it is edited; nudging a corner and undoing is enough. A writer must therefore write correct cached images, or find a way to make Clip Studio redraw on open. **This is the open question.**
- **Template gutters:** in Clip Studio's own frame templates, horizontal gutters are about 114 px and vertical gutters about 58 px at 600 dpi.

## 6. Sample and Test Files

| File | Shows |
|---|---|
| Sample01, Sample01B | straight frames, a tilted gutter, a cameo over a frame background; any polygon (Sample01B Frame 6) |
| Sample02 | an opened edge made with a borderless shape |
| Sample01C, Sample01D | freehand and smooth-spline curves |
| Sample01E | quadratic and cubic Bézier frames with handles |
| Sample_inset_illusion | a cameo inside a frame, faked with a bordered halo frame with a white background under the cameo frame |
| Test01_moved_corner | a corner moved outside Clip Studio; opened and re-saved by 1.8.5 |
| Test02_ring_frame | two halves around a hole, without strips: the split line shows once redrawn |
| Test03_ring_strips | the same with borderless strips: the split is hidden |
