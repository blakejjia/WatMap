#!/usr/bin/env python3
"""Deterministic floor-plan georeferencing for WatMap.

Emits the three affine corners `upsert_floor_plan` needs
(`top_left`, `bottom_left`, `bottom_right`).

Method (no iterative search, no token cost):
  1. Opaque footprint bbox of each cleaned WebP -> pixel-space rectangle.
  2. Minimum-area bounding rectangle of the building's OSM outer polygon
     (rotating calipers) -> metre-space rectangle.
  3. One shared scale + rotation for the whole building, taken from the floor
     with the largest footprint (floors above ground are inset from the OSM
     ground-floor outline, so the biggest plan is the right reference).
  4. Per-floor translation aligning that floor's footprint centroid to the
     polygon centroid.
  5. Overlay PNG (plan + OSM outline + fitted frame) for eyeballing.

Optional `--refine-*` nudges and `--extra-rot` cover residual hand-tuning.

Usage:
    python scripts/georef_floorplan.py --building AL
    python scripts/georef_floorplan.py --building AL --apply
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from fetch_building_footprint import fetch_footprint  # noqa: E402

M_PER_DEG_LAT = 111320.0
# Metres-per-pixel for a UWaterloo CAD sheet rendered at --dpi 250 and scaled
# to <=2000 px wide. Wider bounds only serve as a sanity tripwire.
SCALE_SANE = (0.002, 0.15)


def m_per_deg_lng(lat: float) -> float:
    return M_PER_DEG_LAT * math.cos(math.radians(lat))


def to_local_m(points: np.ndarray, lat0: float, lng0: float) -> np.ndarray:
    out = np.empty_like(points, dtype=np.float64)
    out[:, 0] = (points[:, 1] - lng0) * m_per_deg_lng(lat0)
    out[:, 1] = (points[:, 0] - lat0) * M_PER_DEG_LAT
    return out


def from_local_m(xy: np.ndarray, lat0: float, lng0: float) -> np.ndarray:
    out = np.empty_like(xy, dtype=np.float64)
    out[:, 0] = xy[:, 1] / M_PER_DEG_LAT + lat0
    out[:, 1] = xy[:, 0] / m_per_deg_lng(lat0) + lng0
    return out


def polygon_area(poly: np.ndarray) -> float:
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def convex_hull(points: np.ndarray) -> np.ndarray:
    pts = np.unique(np.round(points, 4), axis=0)
    if len(pts) < 3:
        return pts

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    pts = pts[np.lexsort((pts[:, 1], pts[:, 0]))]
    lower: list[tuple[float, float]] = []
    for p in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], tuple(p)) <= 0:
            lower.pop()
        lower.append(tuple(p))
    upper: list[tuple[float, float]] = []
    for p in pts[::-1]:
        while len(upper) >= 2 and cross(upper[-2], upper[-1], tuple(p)) <= 0:
            upper.pop()
        upper.append(tuple(p))
    return np.array(lower[:-1] + upper[:-1], dtype=np.float64)


def min_area_rect(poly: np.ndarray) -> tuple[np.ndarray, float, float]:
    """Minimum-area bounding rectangle of a polygon. Returns (4 corners, w, h)."""
    hull = convex_hull(poly)
    best = None
    n = len(hull)
    for i in range(n):
        edge = hull[(i + 1) % n] - hull[i]
        norm = np.linalg.norm(edge)
        if norm < 1e-9:
            continue
        axis = edge / norm
        perp = np.array([-axis[1], axis[0]])
        pu = hull @ axis
        pv = hull @ perp
        w = float(pu.max() - pu.min())
        h = float(pv.max() - pv.min())
        area = w * h
        if best is None or area < best[0]:
            u0, v0 = float(pu.min()), float(pv.min())
            corners = np.array(
                [
                    axis * u0 + perp * v0,
                    axis * (u0 + w) + perp * v0,
                    axis * (u0 + w) + perp * (v0 + h),
                    axis * u0 + perp * (v0 + h),
                ]
            )
            best = (area, w, h, corners)
    if best is None:
        raise RuntimeError("degenerate polygon for min-area rect")
    _, w, h, corners = best
    return corners, w, h


def rect_axes(corners: np.ndarray) -> tuple[np.ndarray, np.ndarray, float, float]:
    """Return (unit x-axis, unit y-axis, width, height) of a rectangle's corners."""
    ax = corners[1] - corners[0]
    ay = corners[3] - corners[0]
    w = float(np.linalg.norm(ax))
    h = float(np.linalg.norm(ay))
    return ax / max(w, 1e-12), ay / max(h, 1e-12), w, h


def footprint_bbox(webp_path: Path) -> tuple[np.ndarray, float]:
    """Tight bbox of the opaque footprint in *math pixel space* (y up).

    Returns (corners CCW in image-pixel space, opaque pixel area).
    """
    img = Image.open(webp_path).convert("RGBA")
    arr = np.asarray(img)
    alpha = arr[..., 3]
    # Footprint = *ink*, not the filled interior. Some sheets fill a large
    # white-outlined area (roof, unexcavated, parking hatching) whose alpha is
    # high but which is not the building envelope; using alpha's bbox inflates
    # the footprint and squashes the metres-per-pixel estimate. Dark pixels in
    # the interior fill (#F6F8FA) stay well above the ink threshold.
    lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    mask = (alpha > 40) & (lum < 200)
    if mask.sum() < 200:
        # Fall back to opaque if this plan is unusually pale
        mask = alpha > 40
    ys, xs = np.nonzero(mask)
    if xs.size == 0:
        raise RuntimeError(f"{webp_path}: no opaque pixels")
    h = mask.shape[0]
    x0, x1 = float(xs.min()), float(xs.max()) + 1.0
    y0, y1 = float(ys.min()), float(ys.max()) + 1.0
    # Image-pixel corners, clockwise from top-left
    corners = np.array([[x0, y0], [x1 - 1, y1 - 1], [x0, y1 - 1], [x1 - 1, y0]], dtype=float)
    # Keep a stable CLOCKWISE order: TL, TR, BR, BL
    corners = np.array([[x0, y0], [x1 - 1, y0], [x1 - 1, y1 - 1], [x0, y1 - 1]], dtype=float)
    return corners, float(xs.size)


class Transform:
    """Image pixel (x right, y down) -> local metres (east, north)."""

    def __init__(
        self,
        scale: float,
        theta: float,
        anchor_px: np.ndarray,
        anchor_m: np.ndarray,
        height: float,
        mirror: bool = False,
    ):
        self.scale = scale
        self.theta = theta
        self.anchor_px = np.asarray(anchor_px, dtype=float)  # in image px
        self.anchor_m = np.asarray(anchor_m, dtype=float)
        self.height = float(height)
        self.mirror = bool(mirror)

    def _flip(self, pts: np.ndarray) -> np.ndarray:
        out = np.atleast_2d(np.asarray(pts, dtype=float)).copy()
        out[:, 1] = self.height - 1.0 - out[:, 1]
        if self.mirror:
            # Mirror in the building's own frame (x about the anchor)
            out[:, 0] = 2.0 * self.anchor_px[0] - out[:, 0]
        return out

    def _unflip(self, pts: np.ndarray) -> np.ndarray:
        out = np.atleast_2d(np.asarray(pts, dtype=float)).copy()
        if self.mirror:
            out[:, 0] = 2.0 * self.anchor_px[0] - out[:, 0]
        out[:, 1] = self.height - 1.0 - out[:, 1]
        return out

    def _rot(self) -> np.ndarray:
        c, s = math.cos(self.theta), math.sin(self.theta)
        return np.array([[c, -s], [s, c]])

    def to_m(self, xy: np.ndarray) -> np.ndarray:
        local = self._flip(xy) - self._flip(self.anchor_px)
        return (local @ self._rot().T) * self.scale + self.anchor_m

    def to_px(self, m: np.ndarray) -> np.ndarray:
        local = (np.atleast_2d(m) - self.anchor_m) / self.scale
        out = local @ self._rot().T + self._flip(self.anchor_px)
        return self._unflip(out)


def render_overlay(
    webp_path: Path, tf: Transform, osm_ring: np.ndarray, out_path: Path, px_per_m: float = 6.0
) -> None:
    """North-up check image: plan warped into OSM metres, OSM outline drawn over it.

    The plan's own drawing is axis-aligned in its raster, so viewing the OSM
    polygon on the raw raster looks rotated. Here both are placed in the OSM
    metre frame, which is what the app actually renders on the map.
    """
    img = Image.open(webp_path).convert("RGBA")
    w, h = img.size

    # Build the affine mapping raster px -> output px (north-up metres scaled)
    sample = np.array([[0.0, 0.0], [w - 1.0, 0.0], [0.0, h - 1.0], [w - 1.0, h - 1.0]])
    m = tf.to_m(sample)
    all_pts = np.vstack([m, osm_ring])
    ox0, oy0 = all_pts.min(axis=0)
    ox1, oy1 = all_pts.max(axis=0)
    pad = 8.0
    # Decouple output pixel size from px_per_m: keep the warp near 1:1 so the
    # raster isn't downsampled below one pixel per source pixel.
    span_x = ox1 - ox0 + 2 * pad
    span_y = oy1 - oy0 + 2 * pad
    out_w = max(400, min(2400, int(span_x * px_per_m)))
    out_h = max(400, min(2400, int(span_y * px_per_m)))
    sx = out_w / span_x
    sy = out_h / span_y
    scale_x, scale_y = min(sx, sy), min(sx, sy)

    def m_to_out(pts: np.ndarray) -> np.ndarray:
        p = np.atleast_2d(pts)
        out = np.empty_like(p)
        out[:, 0] = (p[:, 0] - ox0 + pad) * scale_x
        out[:, 1] = (oy1 - p[:, 1] + pad) * scale_y  # north up
        return out

    # PIL's AFFINE maps OUTPUT pixels -> INPUT image pixels, so solve against
    # the source *image* pixels (not metres).
    src_m = m[:3]  # TL, TR, BL in metres
    dst = m_to_out(src_m)
    a_mat = np.array([[dst[0, 0], dst[0, 1], 1], [dst[1, 0], dst[1, 1], 1], [dst[2, 0], dst[2, 1], 1]])
    bx = np.linalg.solve(a_mat, sample[:3, 0])
    by = np.linalg.solve(a_mat, sample[:3, 1])
    coeffs = (bx[0], bx[1], bx[2], by[0], by[1], by[2])

    canvas = Image.new("RGB", (out_w, out_h), (255, 255, 255))
    warped = img.transform(
        (out_w, out_h), Image.Transform.AFFINE, coeffs, resample=Image.Resampling.BICUBIC
    )
    canvas.paste(warped, (0, 0), warped)

    draw = ImageDraw.Draw(canvas)
    ring = m_to_out(osm_ring)
    draw.line([tuple(p) for p in ring], fill=(220, 30, 40), width=3)
    for label, pt in zip(("TL", "TR", "BR", "BL"), m_to_out(m)):
        draw.ellipse([pt[0] - 5, pt[1] - 5, pt[0] + 5, pt[1] + 5], fill=(25, 118, 210))
        draw.text((pt[0] + 7, pt[1] - 5), label, fill=(25, 118, 210))
    draw.text(
        (6, 4),
        f"north up   {scale_x:.1f} px/m   {int(span_x)}x{int(span_y)} m",
        fill=(60, 60, 60),
    )
    canvas.save(out_path, format="PNG")


def _rasterize(poly: list[np.ndarray], bbox: tuple[float, float, float, float], cell: float) -> np.ndarray:
    """Rasterise polygons (metres) into a boolean grid over bbox (x0, y0, x1, y1)."""
    from PIL import Image as _Image

    x0, y0, x1, y1 = bbox
    w = max(1, int(math.ceil((x1 - x0) / cell)))
    h = max(1, int(math.ceil((y1 - y0) / cell)))
    img = _Image.new("1", (w, h), 0)
    d = ImageDraw.Draw(img)
    for p in poly:
        pts = [((px - x0) / cell, (py - y0) / cell) for px, py in p]
        d.polygon(pts, fill=1)
    return np.asarray(img, dtype=bool)


def _mask_polygons(mask: np.ndarray, ds: int) -> list[np.ndarray]:
    """Extract the coarse outline of each sizable opaque island, in image pixels.

    Uses the true silhouette (not its convex hull) so L-shaped / multi-wing plans
    are scored honestly; separate islands (wings, insets) become their own rings.
    """
    from PIL import Image as _Image

    small = mask[::ds, ::ds]
    h, w = small.shape
    vis = np.zeros_like(small)
    rings: list[np.ndarray] = []
    ys, xs = np.nonzero(small)
    min_area = max(30, int(len(ys) * 0.004))

    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if vis[sy, sx] or not small[sy, sx]:
            continue
        q = [(sy, sx)]
        vis[sy, sx] = True
        pixels: list[tuple[int, int]] = []
        while q:
            y, x = q.pop()
            pixels.append((y, x))
            for ny, nx in ((y - 1, x), (y + 1, x), (y, x - 1), (y, x + 1)):
                if 0 <= ny < h and 0 <= nx < w and small[ny, nx] and not vis[ny, nx]:
                    vis[ny, nx] = True
                    q.append((ny, nx))
        if len(pixels) < min_area:
            continue
        boundary: list[tuple[float, float]] = []
        pixset = set(pixels)
        for (y, x) in pixels:
            if (y - 1, x) not in pixset or (y + 1, x) not in pixset or (y, x - 1) not in pixset or (y, x + 1) not in pixset:
                boundary.append((float(x * ds), float(y * ds)))
        if len(boundary) > 8:
            rings.append(np.array(boundary, dtype=float))
    return rings


_SIL_CACHE: dict[str, list[np.ndarray]] = {}


def silhouettes(webp_path: Path, ds_hint: int = 480) -> list[np.ndarray]:
    """Cached coarse silhouette rings (image pixels) for a floor-plan WebP."""
    key = f"{webp_path}|{ds_hint}"
    if key in _SIL_CACHE:
        return _SIL_CACHE[key]
    img = Image.open(webp_path).convert("RGBA")
    w, h = img.size
    ds = max(1, int(max(w, h) / ds_hint))
    rings = _mask_polygons(np.asarray(img)[..., 3] > 40, ds)
    _SIL_CACHE[key] = rings
    return rings


def _rendered(a: float, b: float, c: float, d: float, e: float, f: float, pts: list[np.ndarray]) -> np.ndarray:
    """Rasterize polygons under an affine (x' = a x + b y + c, y' = d x + e y + f)."""
    if not pts:
        return np.zeros((1, 1), dtype=bool)
    allp = np.vstack(pts)
    out = allp @ np.array([[a, d], [b, e]]) + np.array([c, f])
    x0, y0 = out.min(axis=0) - 1.0
    x1, y1 = out.max(axis=0) + 1.0
    cell = 0.5
    w = max(1, int(math.ceil((x1 - x0) / cell)))
    h = max(1, int(math.ceil((y1 - y0) / cell)))
    img = Image.new("1", (w, h), 0)
    dr = ImageDraw.Draw(img)
    for p in pts:
        rp = p @ np.array([[a, d], [b, e]]) + np.array([c, f])
        dr.polygon([((x - x0) / cell, (y - y0) / cell) for x, y in rp], fill=1)
    return np.asarray(img, dtype=bool), (x0, y0)


def _chamfer(pts: np.ndarray, ring: np.ndarray, quantile: float = 0.5) -> float:
    """Quantile of the distance from each point to the nearest ring point (m).

    The median ignores OSM thin spikes/arms that would otherwise drag the mean.
    """
    d = np.linalg.norm(pts[:, None, :] - ring[None, :, :], axis=2).min(axis=1)
    return float(np.quantile(d, quantile))


def robust_extent(points: np.ndarray, axis: np.ndarray, q: float = 0.06) -> tuple[float, float]:
    """Low/high quantile of points projected on `axis`, ignoring thin spikes."""
    proj = points @ axis
    return float(np.quantile(proj, q)), float(np.quantile(proj, 1.0 - q))


def chamfer_align(
    webp_path: Path,
    tf: Transform,
    osm_ring: np.ndarray,
    iterations: int = 80,
    fit_scale: bool = False,
) -> tuple[Transform, float]:
    """ICP: pull the plan silhouette onto the OSM ring, rotation fixed.

    Translation-only by default. Letting ICP fit scale makes it collapse the
    plan into a corner of a large (multi-wing) footprint, which is exactly the
    degenerate solution we must avoid; scale comes from the bbox estimate.
    Objective is the 80th-percentile chamfer, robust to OSM spikes.
    """
    rings = silhouettes(webp_path)
    if not rings:
        return tf, 999.0
    bp_px = np.vstack([r[:: max(1, len(r) // 80)] for r in rings])
    # Rotated (untranslated) plan points in metres, centred on the origin
    c, s_ = math.cos(tf.theta), math.sin(tf.theta)
    rot = np.array([[c, -s_], [s_, c]])
    rel_px = bp_px.copy()
    if tf.mirror:
        rel_px[:, 0] = 2.0 * tf.anchor_px[0] - rel_px[:, 0]
    rel_px[:, 1] = tf.height - 1.0 - rel_px[:, 1]
    rel_px = rel_px - tf.anchor_px
    base_m = rel_px @ rot.T  # unit-scale, rotation-applied, centred

    scale = tf.scale
    trans = tf.anchor_m.copy()
    best = (float("inf"), scale, trans.copy())
    for _ in range(iterations):
        pts = base_m * scale + trans
        d_all = np.linalg.norm(pts[:, None, :] - osm_ring[None, :, :], axis=2)
        nn = d_all.argmin(axis=1)
        near = osm_ring[nn]
        norms = np.linalg.norm(near - pts, axis=1)
        # 80th percentile: catches a whole wing sitting where the polygon isn't,
        # which a median would ignore when most of the silhouette is fine.
        med = float(np.quantile(norms, 0.80))
        if med < best[0]:
            best = (med, scale, trans.copy())
        keep = norms <= np.quantile(norms, 0.75) + 1e-9
        if not keep.any():
            break
        a = base_m[keep]
        b = near[keep]
        if fit_scale:
            denom = float((a * a).sum())
            scale_new = float((a * b).sum() / denom) if denom > 0 else scale
            scale_new = min(max(scale_new, scale * 0.7), scale * 1.4)
        else:
            scale_new = scale
        trans_new = b.mean(axis=0) - scale_new * a.mean(axis=0)
        if abs(scale_new - scale) < 1e-4 and np.linalg.norm(trans_new - trans) < 0.02:
            scale, trans = scale_new, trans_new
            break
        scale = scale * 0.7 + scale_new * 0.3
        trans = trans * 0.4 + trans_new * 0.6
    med, scale, trans = best
    return (
        Transform(scale, tf.theta, tf.anchor_px, trans, tf.height, tf.mirror),
        med,
    )


def score_transform(webp_path: Path, tf: Transform, osm_ring: np.ndarray, _pts=None) -> float:
    """Goodness of a placement in [0, 1], robust to thin OSM spikes.

    Symmetric median chamfer between plan boundary and OSM ring, blended with
    the area ratio. Median (not mean) keeps a spike or a missing sliver from
    dominating, which is what broke IoU on L-shaped and spiky footprints.
    """
    rings_px = _pts if _pts is not None else silhouettes(webp_path)
    if not rings_px:
        return 0.0
    plan_polys = [tf.to_m(r) for r in rings_px]
    bp = np.vstack([p[:: max(1, len(p) // 150)] for p in plan_polys])
    if len(bp) > 500:
        bp = bp[:: max(1, len(bp) // 500)]
    d_plan = _chamfer(bp, osm_ring)
    osm_sample = osm_ring[:: max(1, len(osm_ring) // 400)]
    d_osm = _chamfer(osm_sample, bp, quantile=0.75)
    plan_area = sum(abs(polygon_area(p)) for p in plan_polys if len(p) >= 3)
    osm_area = abs(polygon_area(osm_ring[:-1])) if len(osm_ring) > 2 else 1.0
    ratio = min(plan_area, osm_area) / max(plan_area, osm_area, 1e-9)
    return float(0.35 * math.exp(-d_plan / 4.0) + 0.25 * math.exp(-d_osm / 8.0) + 0.4 * ratio)


def anchors_for(building: str, lat0: float, lng0: float) -> list[tuple[int, np.ndarray]]:
    """Existing entrance nodes as (floor, local-metre point) pairs.

    These were positioned by hand on real OSM doors, so they are the only
    absolute orientation cue for a newly digitised plan — and each must be
    compared against the silhouette of *its own* floor.
    """
    loc_file = REPO_ROOT / "assets" / "data" / "locations.json"
    if not loc_file.exists():
        return []
    locations = json.loads(loc_file.read_text(encoding="utf-8"))
    buildings = json.loads((REPO_ROOT / "assets" / "data" / "buildings.json").read_text(encoding="utf-8"))
    b = next((x for x in buildings if x["name"].upper() == building.upper()), None)
    if b is None:
        return []
    out: list[tuple[int, np.ndarray]] = []
    for loc in locations:
        if loc.get("building_id") != b["id"]:
            continue
        if not re.match(r"^.+-E\d+$", loc.get("name", "")):
            continue
        pt = to_local_m(np.array([[loc["lat"], loc["lng"]]], dtype=float), lat0, lng0)[0]
        out.append((int(loc.get("floor", 0)), pt))
    return out


def _dist_to_boundary(webp_path: Path, tf: Transform, anchor_m: np.ndarray, ds_hint: int = 480) -> float:
    """Distance (m) from one point to the mapped plan's silhouette."""
    img = Image.open(webp_path).convert("RGBA")
    w, h = img.size
    ds = max(1, int(max(w, h) / ds_hint))
    rings_px = silhouettes(webp_path, ds_hint)
    if not rings_px:
        return 999.0
    bpts = tf.to_m(np.vstack(rings_px))
    return float(np.linalg.norm(bpts - np.atleast_2d(anchor_m), axis=1).min())


def boundary_residual(webp_path: Path, tf: Transform, anchors_m: np.ndarray, ds_hint: int = 480) -> float:
    """Mean distance (m) from each anchor point to the mapped plan's silhouette.

    Entrance/portal nodes were hand-placed on real exterior doors, so a correct
    transform puts them on the wall line. A 180-degree or mirrored misplacement
    throws them across the building, which this measures directly.
    """
    if len(anchors_m) == 0:
        return 0.0
    img = Image.open(webp_path).convert("RGBA")
    w, h = img.size
    ds = max(1, int(max(w, h) / ds_hint))
    mask = np.asarray(img)[..., 3] > 40
    rings_px = _mask_polygons(mask, ds)
    if not rings_px:
        return 999.0
    bpts = tf.to_m(np.vstack(rings_px))
    # Point-to-pointset distance is enough at 0.5 m sampling density
    d = np.linalg.norm(anchors_m[:, None, :] - bpts[None, :, :], axis=2).min(axis=1)
    return float(d.mean())


def pick_osm_way(building: str, osm_ways: list[dict[str, Any]], target_area: float | None = None) -> dict[str, Any]:
    """Choose the OSM way for `building`.

    Preference: an exact `ref` match; then a fuzzy full-name match against the
    building's WatMap `full_name`; then the polygon nearest in area to the floor
    plan (a neighbouring tower's footprint is usually a different size).
    """
    buildings = json.loads((REPO_ROOT / "assets" / "data" / "buildings.json").read_text(encoding="utf-8"))
    b_info = next((x for x in buildings if x["name"].upper() == building.upper()), None)
    full_name = (b_info or {}).get("full_name", "").lower()
    key = building.upper()

    def area_of(w: dict[str, Any]) -> float:
        pts = np.array(w["points"], dtype=float)
        lat0, lng0 = pts.mean(axis=0)
        return abs(polygon_area(to_local_m(pts, lat0, lng0)))

    candidates = []
    for w in osm_ways:
        pts = np.array(w["points"], dtype=float)
        if len(pts) < 3:
            continue
        area = area_of(w)
        if area < 150.0:
            continue
        name = (w.get("name") or "").lower()
        ref = (w.get("ref") or "").upper()
        ref_match = ref == key
        name_match = bool(full_name) and (name == full_name or full_name in name or name in full_name)
        candidates.append({"way": w, "area": area, "ref": ref_match, "name": name_match})

    if not candidates:
        raise RuntimeError(f"No usable OSM polygon near {building}")
    for flag in ("ref", "name"):
        hits = [c for c in candidates if c[flag]]
        if hits:
            hits.sort(key=lambda c: abs(math.log(c["area"] / target_area)) if target_area else -c["area"])
            return hits[0]["way"]
    # No tag match: fall back to area similarity, but reject slivers and
    # components far smaller than a building (a 293 m^2 fragment is never it).
    min_area = 0.25 * target_area if target_area else 400.0
    plausible = [c for c in candidates if c["area"] >= min_area]
    pool = plausible or candidates
    if target_area:
        pool.sort(key=lambda c: abs(math.log(c["area"] / max(target_area, 1.0))))
    else:
        pool.sort(key=lambda c: -c["area"])
    return pool[0]["way"]


def main() -> None:
    ap = argparse.ArgumentParser(description="Auto-georeference WatMap floor plans.")
    ap.add_argument("--building", required=True)
    ap.add_argument("--floor", type=int, help="Only fit this floor (others are kept as-is).")
    ap.add_argument("--refine-dx", type=float, default=0.0, help="Pixel nudge applied after the fit (x).")
    ap.add_argument("--refine-dy", type=float, default=0.0, help="Pixel nudge applied after the fit (y).")
    ap.add_argument("--refine-drot", type=float, default=0.0, help="Extra rotation (degrees).")
    ap.add_argument("--refine-scale", type=float, default=1.0, help="Extra scale multiplier.")
    ap.add_argument("--osm-way", type=int, default=None, help="Force a specific OSM way id.")
    ap.add_argument(
        "--per-floor-orientation",
        action="store_true",
        help="Let each floor pick its own rotation/mirror from its own best fit, "
        "instead of one shared by the building. Use for sets whose sheets were "
        "drawn/re-oriented independently (e.g. C2).",
    )
    ap.add_argument("--out", default=None)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args()

    bldg = args.building.upper()
    work = REPO_ROOT / "raw_floorplans" / bldg / "_work"
    manifest_path = work / "manifest.json"
    if not manifest_path.exists():
        raise SystemExit(f"Missing {manifest_path}; run scripts/process_floorplan.py first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    osm_path = work / "osm.json"
    if not osm_path.exists():
        buildings = json.loads((REPO_ROOT / "assets/data/buildings.json").read_text(encoding="utf-8"))
        target = next((b for b in buildings if b["name"].upper() == bldg), None)
        if not target:
            raise SystemExit(f"Unknown building {bldg}")
        ways = fetch_footprint(target["lat"], target["lng"], radius_m=140)
        osm_path.write_text(json.dumps(ways, indent=2) + "\n", encoding="utf-8")
    osm_ways = json.loads(osm_path.read_text(encoding="utf-8"))
    # Reference floor-plan footprint area in px, scaled by a rough 0.03 m/px, to
    # give `pick_osm_way` a size hint when the OSM name is missing/wrong.
    ref_area_hint = 0.0
    if args.osm_way is not None:
        way = next((w for w in osm_ways if w["osm_id"] == args.osm_way), None)
        if way is None:
            raise SystemExit(f"OSM way {args.osm_way} not in {osm_path}")
    else:
        if manifest:
            biggest = max(
                manifest,
                key=lambda e: int(e["image_width"]) * int(e["image_height"]),
            )
            c, a_px = footprint_bbox(REPO_ROOT / biggest["image_asset"])
            ref_area_hint = a_px * (0.03 ** 2)
        way = pick_osm_way(bldg, osm_ways, target_area=ref_area_hint or None)

    osm_pts = np.array(way["points"], dtype=float)
    lat0, lng0 = osm_pts.mean(axis=0)
    osm_m = to_local_m(osm_pts, lat0, lng0)
    osm_obb, osm_w, osm_h = min_area_rect(osm_m)
    osm_ax, osm_ay, _, _ = rect_axes(osm_obb)
    osm_center = osm_obb.mean(axis=0)
    osm_bbox = np.array([osm_m[:, 0].min(), osm_m[:, 1].min(), osm_m[:, 0].max(), osm_m[:, 1].max()])
    osm_ring = np.vstack([osm_m, osm_m[:1]])

    floors = [m for m in manifest if args.floor is None or int(m["floor"]) == args.floor]
    if not floors:
        raise SystemExit("Nothing to fit.")

    # ---- Per-floor footprint boxes
    boxes: dict[int, dict[str, Any]] = {}
    for entry in floors:
        fl = int(entry["floor"])
        webp = REPO_ROOT / entry["image_asset"]
        corners_px, area_px = footprint_bbox(webp)
        w_px = float(corners_px[:, 0].max() - corners_px[:, 0].min())
        h_px = float(corners_px[:, 1].max() - corners_px[:, 1].min())
        boxes[fl] = {
            "entry": entry,
            "corners_px": corners_px,
            "w_px": w_px,
            "h_px": h_px,
            "area_px": area_px,
            "center_px": np.array([(corners_px[0, 0] + corners_px[2, 0]) / 2.0,
                                   (corners_px[0, 1] + corners_px[2, 1]) / 2.0]),
            "aspect": w_px / max(h_px, 1e-9),
        }

    # ---- Scale from the largest floor, then search orientation candidates by IoU
    ref_fl = max(boxes, key=lambda f: boxes[f]["area_px"])
    ref = boxes[ref_fl]
    ref_webp = REPO_ROOT / ref["entry"]["image_asset"]

    # Scale from robust 6–94th percentile extents along the OSM rectangle's axes,
    # so a thin spike (which OSM footprints sometimes carry) cannot inflate it.
    osm_u0, osm_u1 = robust_extent(osm_m, osm_ax)
    osm_v0, osm_v1 = robust_extent(osm_m, osm_ay)
    osm_u, osm_v = osm_u1 - osm_u0, osm_v1 - osm_v0
    plan_u, plan_v = ref["w_px"], ref["h_px"]
    # Pair the plan's sides with the OSM rect sides in both possible ways and
    # take the more consistent (rotation of the sheet vs. OSM winding varies).
    est_a = (osm_u / max(plan_u, 1e-9) + osm_v / max(plan_v, 1e-9)) / 2.0
    est_b = (osm_u / max(plan_v, 1e-9) + osm_v / max(plan_u, 1e-9)) / 2.0
    scale = float(abs(est_a) if abs(est_a) < abs(est_b) else abs(est_b))

    base_theta = math.atan2(osm_ax[1], osm_ax[0])
    # Anchors: hand-placed entrance nodes of this building, each tied to its own
    # floor. They pin the absolute orientation that geometry alone cannot.
    anchors = anchors_for(bldg, lat0, lng0)

    def floor_scale(box: dict[str, Any]) -> float:
        """Metres-per-pixel for one floor, from its own footprint vs the OSM rect."""
        if box["w_px"] >= box["h_px"]:
            u_osm, v_osm = (osm_u, osm_v) if osm_u >= osm_v else (osm_v, osm_u)
        else:
            u_osm, v_osm = (osm_u, osm_v) if osm_u <= osm_v else (osm_v, osm_u)
        est_a = u_osm / max(box["w_px"], 1e-9)
        est_b = v_osm / max(box["h_px"], 1e-9)
        est_c = v_osm / max(box["w_px"], 1e-9)
        est_d = u_osm / max(box["h_px"], 1e-9)
        # Choose the pairing (with/without a 90-degree swap) that fits tighter
        cand1 = abs(est_a - est_b)
        cand2 = abs(est_c - est_d)
        if cand1 <= cand2:
            val = (est_a + est_b) / 2.0
        else:
            val = (est_c + est_d) / 2.0
        return float(val) if SCALE_SANE[0] <= val <= SCALE_SANE[1] else scale

    def transforms_for(theta_c: float, mirror_c: bool) -> dict[int, Transform]:
        return {
            fl: Transform(
                floor_scale(box), theta_c, box["center_px"], osm_center,
                float(box["entry"]["image_height"]), mirror_c,
            )
            for fl, box in boxes.items()
        }

    def anchor_stats(theta_c: float, mirror_c: bool) -> tuple[int, float, list[float]]:
        tfs = transforms_for(theta_c, mirror_c)
        dists = []
        for fl, pt in anchors:
            if fl in tfs:
                dists.append(_dist_to_boundary(REPO_ROOT / boxes[fl]["entry"]["image_asset"], tfs[fl], pt))
        if not dists:
            return 0, 999.0, []
        return sum(1 for d in dists if d < 3.0), float(np.mean(dists)), dists

    if not anchors and os.environ.get("WATMAP_DEBUG"):
        print(f"  [debug] no entrance anchors for {bldg}; orientation falls back to IoU only")

    ref_h = float(ref["entry"]["image_height"])
    candidates: list[dict[str, Any]] = []
    for mirror in (False, True):
        for k in range(8):  # every 45 deg: some CAD sheets are drawn skew
            theta_c = base_theta + k * math.pi / 4.0
            tf_c = Transform(floor_scale(ref), theta_c, ref["center_px"], osm_center, ref_h, mirror)
            # Run the ICP and score at the aligned optimum: an L-shaped plan is
            # only distinguishable from its 180-degree twin after alignment.
            aligned, chamfer = chamfer_align(ref_webp, tf_c, osm_ring)
            score = score_transform(ref_webp, aligned, osm_ring)
            on_wall, mean_dist, _ = anchor_stats(theta_c, mirror)
            candidates.append(
                {
                    "mirror": mirror,
                    "k": k,
                    "theta": theta_c,
                    "iou": score,
                    "chamfer": chamfer,
                    "on_wall": on_wall,
                    "mean_dist": mean_dist,
                }
            )

    # Rank by geometric fit (median chamfer -> robust to OSM spikes); the
    # hand-placed entrance anchors break near-ties in favour of the true side.
    if anchors:
        candidates.sort(
            key=lambda c: (
                round(c["chamfer"], 1),
                -c["on_wall"],
                c["mean_dist"],
                -c["iou"],
            )
        )
    else:
        candidates.sort(key=lambda c: (round(c["chamfer"], 1), -c["iou"]))
    chosen = candidates[0]
    theta = float(chosen["theta"])
    mirror = bool(chosen["mirror"])
    if not args.quiet:
        print(
            f"  orientation: k={chosen['k']} mirror={mirror} rot={math.degrees(theta):.1f}deg "
            f"chamfer={chosen['chamfer']:.2f}m score={chosen['iou']:.2f} "
            f"anchors_on_wall={chosen['on_wall']}/{len(anchors)} mean_dist={chosen['mean_dist']:.2f}m"
        )

    # Axis-aligned sheets are the norm; snap when the winner is nearly aligned
    quarter = round(theta / (math.pi / 2.0)) * (math.pi / 2.0)
    if abs(theta - quarter) < math.radians(1.5):
        theta = quarter

    scale_ok = SCALE_SANE[0] <= scale <= SCALE_SANE[1]

    # ---- Deterministic coordinate-descent on translation (and modest scale),
    # maximising the same objective used to choose orientation. Centroid
    # alignment is wrong for L-shaped plans, so each floor is nudged onto the
    # polygon that best overlaps it.
    def objective(tf: Transform, fl: int) -> float:
        iou = score_transform(REPO_ROOT / boxes[fl]["entry"]["image_asset"], tf, osm_ring)
        bonus = 0.0
        for afl, pt in anchors:
            if afl == fl:
                d = _dist_to_boundary(REPO_ROOT / boxes[fl]["entry"]["image_asset"], tf, pt)  # noqa: E501
                bonus += 1.0 if d < 3.0 else max(0.0, 1.0 - d / 10.0)
        return iou + 0.10 * bonus

    refined_fits: dict[int, dict[str, Any]] = {}
    for fl, box in boxes.items():
        h = float(box["entry"]["image_height"])
        webp = REPO_ROOT / box["entry"]["image_asset"]

        # Per-floor orientation: choose this floor's own rotation + mirror by
        # geometric fit, for sets whose sheets were re-oriented independently.
        fl_theta, fl_mirror = theta, mirror
        if args.per_floor_orientation:
            floor_cands = []
            for m_c in (False, True):
                for kk in range(8):
                    th_c = base_theta + kk * math.pi / 4.0
                    for sc in (scale * 0.8, scale, scale * 1.25):
                        cand = Transform(sc, th_c, box["center_px"], osm_center, h, m_c)
                        cand_al, ch = chamfer_align(webp, cand, osm_ring, fit_scale=False)
                        scv = objective(cand_al, fl)
                        floor_cands.append((scv, -ch, th_c, m_c))
            floor_cands.sort(reverse=True)
            _, _, fl_theta, fl_mirror = floor_cands[0]
        theta_fl = fl_theta
        mirror_fl = fl_mirror

        # CAD sheets in one set can be drafted at DIFFERENT plot scales, so each
        # floor gets its own scale estimate from its own footprint, then ICP
        # refines scale+translation with the (shared or per-floor) rotation.
        if box["w_px"] >= box["h_px"]:
            u_osm, v_osm = (osm_u, osm_v) if osm_u >= osm_v else (osm_v, osm_u)
        else:
            u_osm, v_osm = (osm_u, osm_v) if osm_u <= osm_v else (osm_v, osm_u)
        floor_scale = float((u_osm / max(box["w_px"], 1e-9) + v_osm / max(box["h_px"], 1e-9)) / 2.0)
        if not (SCALE_SANE[0] <= floor_scale <= SCALE_SANE[1]):
            floor_scale = scale
        base_tf = Transform(floor_scale, theta_fl, box["center_px"], osm_center, h, mirror_fl)
        aligned_tf, _ch = chamfer_align(webp, base_tf, osm_ring, fit_scale=False)
        # Wider deterministic scale sweep: some sheets are blown up to a fixed
        # pixel width, so one floor's m/px can be ~1.5x another's. For each
        # candidate scale, re-align translation then score with the same
        # objective used for orientation.
        options = [base_tf, aligned_tf]
        for dsc in (0.6, 0.7, 0.8, 0.9, 1.0, 1.15, 1.3, 1.5, 1.75):
            cand = Transform(floor_scale * dsc, theta_fl, box["center_px"], osm_center, h, mirror_fl)
            cand_al, _ = chamfer_align(webp, cand, osm_ring, fit_scale=False)
            options.append(cand_al)
        best_tf = max(options, key=lambda t: objective(t, fl))
        refined_fits[fl] = {
            "anchor_px": best_tf.anchor_px,
            "anchor_m": best_tf.anchor_m,
            "scale": best_tf.scale,
            "theta": best_tf.theta,
            "mirror": best_tf.mirror,
        }

    # ---- Emit
    out: dict[str, Any] = {}
    for fl, box in sorted(boxes.items()):
        entry = box["entry"]
        h = float(entry["image_height"])
        rf = refined_fits[fl]
        tf = Transform(rf["scale"], rf["theta"], rf["anchor_px"], rf["anchor_m"], h, rf["mirror"])

        wpx = float(entry["image_width"])
        if args.refine_dx or args.refine_dy or args.refine_drot or args.refine_scale != 1.0:
            rd = math.radians(args.refine_drot)
            c, s_ = math.cos(rd), math.sin(rd)
            base_to_m = tf.to_m

            def refined(xy, _b=base_to_m, _c=c, _s=s_, _w=wpx, _h=h):
                pts = np.atleast_2d(np.asarray(xy, dtype=float))
                cx, cy = _w / 2.0, _h / 2.0
                rel = pts - np.array([cx, cy])
                rel = (rel @ np.array([[_c, -_s], [_s, _c]]).T) * args.refine_scale
                return _b(rel + np.array([cx + args.refine_dx, cy + args.refine_dy]))

            tf.to_m = refined  # type: ignore[method-assign]

        corners_px3 = np.array([[0.0, 0.0], [0.0, h - 1.0], [wpx - 1.0, h - 1.0]])
        corners_ll = from_local_m(tf.to_m(corners_px3), lat0, lng0)

        # Residual check: how much of the plan's box falls outside the OSM bbox
        mapped_box = tf.to_m(np.array([
            [0.0, 0.0], [wpx - 1.0, 0.0], [wpx - 1.0, h - 1.0], [0.0, h - 1.0]
        ]))
        mx0, my0 = mapped_box[:, 0].min(), mapped_box[:, 1].min()
        mx1, my1 = mapped_box[:, 0].max(), mapped_box[:, 1].max()
        outside = (
            max(0.0, osm_bbox[0] - mx0) + max(0.0, mx1 - osm_bbox[2])
            + max(0.0, osm_bbox[1] - my0) + max(0.0, my1 - osm_bbox[3])
        )
        osm_diag = float(np.hypot(osm_bbox[2] - osm_bbox[0], osm_bbox[3] - osm_bbox[1]))
        outside_frac = outside / max(osm_diag, 1e-9)

        out[str(fl)] = {
            "floor": fl,
            "floor_label": entry["floor_label"],
            "image_asset": entry["image_asset"],
            "image_width": int(entry["image_width"]),
            "image_height": int(entry["image_height"]),
            "top_left": [round(float(corners_ll[0, 0]), 7), round(float(corners_ll[0, 1]), 7)],
            "bottom_left": [round(float(corners_ll[1, 0]), 7), round(float(corners_ll[1, 1]), 7)],
            "bottom_right": [round(float(corners_ll[2, 0]), 7), round(float(corners_ll[2, 1]), 7)],
            "osm_way": way["osm_id"],
            "osm_name": way.get("name"),
            "fit_scale_m_per_px": round(float(rf["scale"]), 6),
            "fit_rotation_deg": round(math.degrees(rf["theta"]), 3),
            "fit_mirror": bool(rf["mirror"]),
            "fit_outside_frac": round(outside_frac, 4),
            "fit_iou": round(score_transform(REPO_ROOT / entry["image_asset"], tf, osm_ring), 3),
            "fit_scale_sane": bool(scale_ok),
        }
        overlay = work / f"overlay_{fl}.png"
        render_overlay(REPO_ROOT / entry["image_asset"], tf, osm_m, overlay)
        out[str(fl)]["overlay"] = str(overlay)

        iou = out[str(fl)]["fit_iou"]
        flag = ""
        if iou < 0.55:
            flag += "  <-- LOW-IOU"
        if outside_frac > 0.10:
            flag += "  <-- OFFSET"
        if not scale_ok:
            flag += "  <-- SCALE"
        if not args.quiet:
            print(
                f"  F{fl:<3} {bldg}: scale={rf['scale']:.4f} m/px rot={math.degrees(rf['theta']):7.1f}deg "
                f"iou={iou:.2f} outside={outside_frac * 100:5.1f}%{flag}"
            )

    out_path = Path(args.out) if args.out else work / "georef.json"
    merged: dict[str, Any] = {}
    if out_path.exists() and args.floor is not None:
        try:
            merged = json.loads(out_path.read_text(encoding="utf-8"))
        except Exception:
            merged = {}
    merged.update(out)
    out_path.write_text(json.dumps(merged, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    if not args.quiet:
        print(f"Saved {len(out)} floor fit(s) -> {out_path}")

    if args.apply:
        sys.path.insert(0, str(REPO_ROOT))
        from tools.map_studio.store import MapStudioStore

        store = MapStudioStore()
        for fl_key, rec in sorted(merged.items(), key=lambda kv: int(kv[0])):
            store.upsert_floor_plan(
                building=bldg,
                floor=int(rec["floor"]),
                floor_label=rec["floor_label"],
                image_asset=rec["image_asset"],
                image_width=int(rec["image_width"]),
                image_height=int(rec["image_height"]),
                top_left=rec["top_left"],
                bottom_left=rec["bottom_left"],
                bottom_right=rec["bottom_right"],
            )
        print(f"Applied {len(merged)} floor plan(s) for {bldg} to assets/data/floor_plans.json")


if __name__ == "__main__":
    main()