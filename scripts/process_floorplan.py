#!/usr/bin/env python3
"""Clean UWaterloo CAD floor-plan PDFs into Google-Maps-style WebP overlays
and pixel-coordinate grid images for subagent digitization.

Uses only Python stdlib + Pillow + numpy + pdftoppm (no PyMuPDF/OpenCV needed).

Usage:
    python scripts/process_floorplan.py --building B1 --input-dir "C:\\Users\\GRAPE\\Downloads\\floor-maps"
    python scripts/process_floorplan.py --building B1 --file path/to/B1_01.pdf --floor 1 --label 1F
"""

from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import tempfile
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

REPO_ROOT = Path(__file__).resolve().parents[1]

FLOOR_SUFFIX_RE = re.compile(r"^(?P<bldg>.+?)_(?P<suffix>B\d+|0*\d+|G)(?:_.*)?$", re.IGNORECASE)


def parse_floor_from_filename(pdf_path: Path) -> tuple[int, str]:
    """Infer integer floor and display label from UWaterloo filename (e.g. B1_01, AL_B1)."""
    stem = pdf_path.stem
    m = FLOOR_SUFFIX_RE.match(stem)
    if not m:
        raise ValueError(
            f"Cannot infer floor number from filename '{pdf_path.name}'. "
            "Pass --floor and --label explicitly."
        )
    suffix = m.group("suffix").upper()
    if suffix == "G":
        return 0, "G"
    if suffix.startswith("B"):
        num = int(suffix[1:])
        if num == 1:
            return 0, "B"
        return -(num - 1), f"B{num}"
    num = int(suffix)
    if num == 0:
        return 0, "G"
    return num, f"{num}F"


def render_pdf_page(pdf_path: Path, dpi: int, tmp_dir: Path) -> Image.Image:
    """Render page 1 of a PDF to an L PIL Image using pdftoppm."""
    pdftoppm = shutil.which("pdftoppm")
    if not pdftoppm:
        raise RuntimeError(
            "pdftoppm executable not found on PATH. Install Poppler/MiKTeX pdftoppm."
        )
    out_prefix = tmp_dir / "page"
    cmd = [
        pdftoppm,
        "-png",
        "-r",
        str(dpi),
        "-f",
        "1",
        "-l",
        "1",
        "-singlefile",
        str(pdf_path),
        str(out_prefix),
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"pdftoppm failed for {pdf_path}: {proc.stderr.strip()}")
    png_file = out_prefix.with_suffix(".png")
    if not png_file.exists():
        raise RuntimeError(f"pdftoppm did not produce expected file {png_file}")
    return Image.open(png_file).convert("L")


def _downsample_any(mask: np.ndarray, factor: int) -> np.ndarray:
    h, w = mask.shape
    nh, nw = h // factor, w // factor
    if nh == 0 or nw == 0:
        return mask.copy()
    trimmed = mask[: nh * factor, : nw * factor]
    return trimmed.reshape(nh, factor, nw, factor).any(axis=(1, 3))


def _dilate_bool(mask: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return mask
    pil = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    pil = pil.filter(ImageFilter.MaxFilter(size=2 * radius + 1))
    return np.asarray(pil) > 127


def _erode_bool(mask: np.ndarray, radius: int) -> np.ndarray:
    if radius <= 0:
        return mask
    pil = Image.fromarray((mask.astype(np.uint8) * 255), mode="L")
    pil = pil.filter(ImageFilter.MinFilter(size=2 * radius + 1))
    return np.asarray(pil) > 127


def _connected_components_4(mask: np.ndarray) -> tuple[np.ndarray, list[dict[str, Any]]]:
    """Fast 4-connected component labeling in pure Python/numpy on a downsampled grid."""
    h, w = mask.shape
    labels = np.zeros((h, w), dtype=np.int32)
    comps: list[dict[str, Any]] = []
    ys, xs = np.nonzero(mask)
    cur_label = 0

    for sy, sx in zip(ys.tolist(), xs.tolist()):
        if labels[sy, sx] != 0:
            continue
        cur_label += 1
        labels[sy, sx] = cur_label
        q: deque[tuple[int, int]] = deque([(sy, sx)])
        area = 0
        min_x = max_x = sx
        min_y = max_y = sy
        while q:
            y, x = q.popleft()
            area += 1
            if x < min_x:
                min_x = x
            if x > max_x:
                max_x = x
            if y < min_y:
                min_y = y
            if y > max_y:
                max_y = y
            if y > 0 and mask[y - 1, x] and labels[y - 1, x] == 0:
                labels[y - 1, x] = cur_label
                q.append((y - 1, x))
            if y + 1 < h and mask[y + 1, x] and labels[y + 1, x] == 0:
                labels[y + 1, x] = cur_label
                q.append((y + 1, x))
            if x > 0 and mask[y, x - 1] and labels[y, x - 1] == 0:
                labels[y, x - 1] = cur_label
                q.append((y, x - 1))
            if x + 1 < w and mask[y, x + 1] and labels[y, x + 1] == 0:
                labels[y, x + 1] = cur_label
                q.append((y, x + 1))
        comps.append(
            {
                "label": cur_label,
                "area": area,
                "bbox": (min_x, min_y, max_x, max_y),
            }
        )
    return labels, comps


def _flood_exterior(solid_mask: np.ndarray) -> np.ndarray:
    """Flood-fill background starting from a 1-px white border around solid_mask."""
    h, w = solid_mask.shape
    padded = np.zeros((h + 2, w + 2), dtype=bool)
    padded[1:-1, 1:-1] = solid_mask
    ext = np.zeros_like(padded, dtype=bool)
    ext[0, 0] = True
    q: deque[tuple[int, int]] = deque([(0, 0)])
    ph, pw = padded.shape
    while q:
        y, x = q.popleft()
        if y > 0 and not padded[y - 1, x] and not ext[y - 1, x]:
            ext[y - 1, x] = True
            q.append((y - 1, x))
        if y + 1 < ph and not padded[y + 1, x] and not ext[y + 1, x]:
            ext[y + 1, x] = True
            q.append((y + 1, x))
        if x > 0 and not padded[y, x - 1] and not ext[y, x - 1]:
            ext[y, x - 1] = True
            q.append((y, x - 1))
        if x + 1 < pw and not padded[y, x + 1] and not ext[y, x + 1]:
            ext[y, x + 1] = True
            q.append((y, x + 1))
    return ext[1:-1, 1:-1]


def _bbox_gap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    dx = max(0, max(ax1, bx1) - min(ax2, bx2))
    dy = max(0, max(ay1, by1) - min(ay2, by2))
    return float((dx * dx + dy * dy) ** 0.5)


def _drop_detached_insets(interior_mask: np.ndarray, keep_ratio: float = 0.30) -> np.ndarray:
    """Zero out small detached opaque islands (site key-maps, legends, title blocks).

    Runs on a 4x-downsampled mask, keeps every component at least ``keep_ratio``
    the area of the largest, and returns the filtered full-resolution mask.
    Inset boxes that physically touch the main building survive and still need
    ``--exclude-box``.
    """
    h, w = interior_mask.shape
    ds_factor = 4
    ds = _downsample_any(interior_mask, ds_factor)
    if not ds.any():
        return interior_mask
    labels, comps = _connected_components_4(ds)
    biggest = max(c["area"] for c in comps)
    keep = {c["label"] for c in comps if c["area"] >= biggest * keep_ratio}
    kept_ds = np.isin(labels, list(keep))
    kept = Image.fromarray((kept_ds.astype(np.uint8) * 255), mode="L").resize(
        (w, h), resample=Image.Resampling.NEAREST
    )
    result = interior_mask & (np.asarray(kept) > 127)

    # Site key-maps in EC-series (and many others) sit in the top-left corner and
    # are often tethered to the plan by a thin leader line, so they survive the
    # island filter. Clear a gutter column when the left band is a thin,
    # discontinuous strip that the plan does not actually occupy.
    result = _clear_site_keymap(result)
    return result


def _clear_site_keymap(mask: np.ndarray) -> np.ndarray:
    """Zero the left-hand site key-map box when it is clearly separate from the plan."""
    h, w = mask.shape
    ds = _downsample_any(mask, 4)
    dh, dw = ds.shape
    # Column occupancy (fraction of opaque rows) to find a vertical empty seam
    col_occ = ds.mean(axis=0) if dh else np.zeros(dw)
    # Look for a seam in the first 55% of the width where occupancy drops near 0
    seam = None
    for x in range(int(dw * 0.12), int(dw * 0.55)):
        if col_occ[x] < 0.06 and col_occ[max(0, x - 2):x + 3].max() < 0.12:
            # Require real content to the left (the key-map) and to the right
            if col_occ[:x].max() > 0.25 and col_occ[x:].max() > 0.35:
                seam = x
                break
    if seam is None:
        return mask
    # Only cut if the left slab is smaller than the right slab in area
    left_area = ds[:, :seam].sum()
    right_area = ds[:, seam:].sum()
    if left_area >= right_area:
        return mask
    out = mask.copy()
    out[:, : int(seam * 4)] = False
    return out


def clean_floorplan_image(
    gray_img: Image.Image,
    *,
    max_width: int = 2000,
    exclude_boxes: list[tuple[float, float, float, float]] | None = None,
) -> tuple[Image.Image, dict[str, Any]]:
    """Isolate the main architectural floor plan, fill interior softly, and make exterior transparent."""
    gray = np.asarray(gray_img, dtype=np.uint8)
    h, w = gray.shape

    # 1. Clear outer CAD border margin & any user exclusion boxes
    margin_x = max(14, int(w * 0.015))
    margin_y = max(14, int(h * 0.015))
    work_gray = gray.copy()
    work_gray[:margin_y, :] = 255
    work_gray[-margin_y:, :] = 255
    work_gray[:, :margin_x] = 255
    work_gray[:, -margin_x:] = 255

    for x1f, y1f, x2f, y2f in exclude_boxes or ():
        x1 = max(0, min(w, int(round(x1f * w))))
        x2 = max(0, min(w, int(round(x2f * w))))
        y1 = max(0, min(h, int(round(y1f * h))))
        y2 = max(0, min(h, int(round(y2f * h))))
        work_gray[y1:y2, x1:x2] = 255

    # 2. Break 1-2px leader lines / hairlines by checking 3x3 dark wall neighborhoods
    # while still keeping architectural lines (including lighter gray wing walls < 210)
    dark_wall = work_gray < 210
    thick_wall = _erode_bool(work_gray < 175, radius=1)
    # Also keep connected medium architectural lines (< 205) where a 2x2 patch exists
    patch_2x2 = np.zeros_like(dark_wall)
    patch_2x2[:-1, :-1] = (
        dark_wall[:-1, :-1]
        & dark_wall[1:, :-1]
        & dark_wall[:-1, 1:]
        & dark_wall[1:, 1:]
    )
    arch_mask = thick_wall | patch_2x2

    # 3. Downsample 4x for fast architectural body segmentation
    ds_factor = 4
    ds_arch = _downsample_any(arch_mask, ds_factor)
    dh, dw = ds_arch.shape

    # Bridge doorway gaps (~16px at full res = 2px dilation at 4x)
    ds_bridged = _dilate_bool(ds_arch, radius=2)
    labels, comps = _connected_components_4(ds_bridged)

    # Filter out UWaterloo standard CAD chrome regions
    candidate_comps: list[dict[str, Any]] = []
    for c in comps:
        bx1, by1, bx2, by2 = c["bbox"]
        nx1, ny1, nx2, ny2 = bx1 / dw, by1 / dh, bx2 / dw, by2 / dh
        bw, bh = nx2 - nx1, ny2 - ny1
        if bw > 0.90 and bh > 0.90:
            continue
        if nx2 < 0.47 and ny2 < 0.46:
            continue
        if nx1 > 0.68 and ny1 > 0.78:
            continue
        if ny2 < 0.28:
            continue
        candidate_comps.append(c)

    if not candidate_comps:
        raise RuntimeError("Could not isolate main building body from PDF page.")

    candidate_comps.sort(key=lambda c: c["area"], reverse=True)
    main_comp = candidate_comps[0]
    selected_labels = {main_comp["label"]}

    # Degenerate guard: if the "main body" spans almost the whole page, leader
    # lines/hatching have bridged everything into one blob (common on thin,
    # multi-wing diagonally-placed plans like SLC). Coarse segmentation is then
    # useless; fall back to a dark-ink envelope so the caller still gets a plan,
    # and flag it so a human/agent can add an --exclude-box.
    bx1, by1, bx2, by2 = main_comp["bbox"]
    body_w = (bx2 - bx1) / dw
    body_h = (by2 - by1) / dh
    # Also degenerate when the chosen body is a thin sliver (thin diagonal
    # plans lose their walls at 4x downsample): a real building body covers a
    # meaningful share of the page in both directions.
    sliver = (body_w * body_h) < 0.05 or min(body_w, body_h) < 0.12
    degenerate = (body_w > 0.80 and body_h > 0.80) or sliver
    if degenerate:
        # Use the union of dark ink, closed and cropped to its own bbox
        ink = work_gray < 230
        ds_ink = _downsample_any(ink, ds_factor)
        ds_ink = _erode_bool(_dilate_bool(ds_ink, radius=3), radius=3)
        labels2, comps2 = _connected_components_4(ds_ink)
        if comps2:
            keep = {c["label"] for c in comps2 if c["area"] >= max(1, int(ds_ink.sum() * 0.02))}
            main_ds = np.isin(labels2, list(keep))
        else:
            main_ds = ds_ink
        main_ds_env = _dilate_bool(main_ds, radius=2)
        env_full_pil = Image.fromarray((main_ds_env.astype(np.uint8) * 255), mode="L").resize(
            (w, h), resample=Image.Resampling.NEAREST
        )
        env_full = np.asarray(env_full_pil) > 127
        ys, xs = np.nonzero(env_full)
        pad = 24
        cx1 = max(0, int(xs.min()) - pad)
        cy1 = max(0, int(ys.min()) - pad)
        cx2 = min(w, int(xs.max()) + pad + 1)
        cy2 = min(h, int(ys.max()) + pad + 1)
        crop_gray = work_gray[cy1:cy2, cx1:cx2]
        crop_env = env_full[cy1:cy2, cx1:cx2]
        crop_wall = (crop_gray < 230) & crop_env
        ds_wall_crop = _downsample_any(crop_wall, ds_factor)
        ds_closed = _erode_bool(_dilate_bool(ds_wall_crop, radius=5), radius=5)
        ds_exterior = _flood_exterior(ds_closed)
        ds_interior = ~ds_exterior
        ch, cw = crop_gray.shape
        interior_pil = Image.fromarray((ds_interior.astype(np.uint8) * 255), mode="L").resize(
            (cw, ch), resample=Image.Resampling.NEAREST
        )
        interior_mask = (np.asarray(interior_pil) > 127) | crop_wall
        interior_mask = _drop_detached_insets(interior_mask)
        return _render_rgba(
            crop_gray, interior_mask, crop_env, cx1, cy1, cx2, cy2, w, h, max_width, degenerate
        )

    # Merge major adjacent wing components (e.g. split corridor wings like B1 3F or adjacent hex wings)
    # that are close in bbox distance and substantial in size, without pulling in distant floating insets
    max_wing_gap_ds = max(14.0, dw * 0.025)
    for c in candidate_comps[1:]:
        if c["area"] < main_comp["area"] * 0.14:
            continue
        gap = _bbox_gap(main_comp["bbox"], c["bbox"])
        if gap <= max_wing_gap_ds:
            selected_labels.add(c["label"])

    main_ds = np.isin(labels, list(selected_labels))
    main_ds_env = _dilate_bool(main_ds, radius=2)

    # Upsample main envelope back to full resolution
    env_full_pil = Image.fromarray((main_ds_env.astype(np.uint8) * 255), mode="L").resize(
        (w, h), resample=Image.Resampling.NEAREST
    )
    env_full = np.asarray(env_full_pil) > 127

    # Tight bounding box around the isolated building
    ys, xs = np.nonzero(env_full)
    pad = 24
    cx1 = max(0, int(xs.min()) - pad)
    cy1 = max(0, int(ys.min()) - pad)
    cx2 = min(w, int(xs.max()) + pad + 1)
    cy2 = min(h, int(ys.max()) + pad + 1)

    crop_gray = work_gray[cy1:cy2, cx1:cx2]
    crop_env = env_full[cy1:cy2, cx1:cx2]

    # Compute building interior mask by closing exterior door/corridor gaps on 4x grid
    crop_wall = (crop_gray < 230) & crop_env
    ds_wall_crop = _downsample_any(crop_wall, ds_factor)
    ds_closed = _erode_bool(_dilate_bool(ds_wall_crop, radius=5), radius=5)
    ds_exterior = _flood_exterior(ds_closed)
    ds_interior = ~ds_exterior

    ch, cw = crop_gray.shape
    interior_pil = Image.fromarray((ds_interior.astype(np.uint8) * 255), mode="L").resize(
        (cw, ch), resample=Image.Resampling.NEAREST
    )
    interior_mask = (np.asarray(interior_pil) > 127) | crop_wall
    # Strip detached site key-maps / legends that survived the envelope merge
    interior_mask = _drop_detached_insets(interior_mask)

    return _render_rgba(
        crop_gray, interior_mask, crop_env, cx1, cy1, cx2, cy2, w, h, max_width, False
    )


def _render_rgba(
    crop_gray, interior_mask, crop_env, cx1, cy1, cx2, cy2, w, h, max_width, degenerate
) -> tuple[Image.Image, dict[str, Any]]:
    """Style a cropped interior mask as a Google-Maps-like RGBA overlay."""
    ch, cw = crop_gray.shape
    # Keep ALL crisp original ink (room numbers, ELV labels, thin stairs) inside interior_mask | crop_env
    keep_ink_mask = interior_mask | crop_env
    crop_ink_clean = np.where(keep_ink_mask, crop_gray, 255)

    ink_strength = np.clip((255.0 - crop_ink_clean.astype(np.float32)) / 255.0, 0.0, 1.0)
    ink_strength = np.where(keep_ink_mask, np.power(ink_strength, 0.72), 0.0)

    bg_r, bg_g, bg_b = 246.0, 248.0, 250.0
    fg_r, fg_g, fg_b = 37.0, 42.0, 52.0

    out_rgba = np.zeros((ch, cw, 4), dtype=np.uint8)
    r = np.round(bg_r * (1.0 - ink_strength) + fg_r * ink_strength).astype(np.uint8)
    g = np.round(bg_g * (1.0 - ink_strength) + fg_g * ink_strength).astype(np.uint8)
    b = np.round(bg_b * (1.0 - ink_strength) + fg_b * ink_strength).astype(np.uint8)
    alpha = np.where(
        interior_mask,
        np.clip(np.round(246.0 + 9.0 * ink_strength), 0, 255),
        0,
    ).astype(np.uint8)

    out_rgba[..., 0] = np.where(interior_mask, r, 0)
    out_rgba[..., 1] = np.where(interior_mask, g, 0)
    out_rgba[..., 2] = np.where(interior_mask, b, 0)
    out_rgba[..., 3] = alpha

    out_img = Image.fromarray(out_rgba, mode="RGBA")
    if cw > max_width:
        new_w = max_width
        new_h = max(1, int(round(ch * (max_width / cw))))
        out_img = out_img.resize((new_w, new_h), resample=Image.Resampling.LANCZOS)

    meta = {
        "source_size": [int(w), int(h)],
        "crop_box": [int(cx1), int(cy1), int(cx2), int(cy2)],
        "output_size": [int(out_img.width), int(out_img.height)],
        "degenerate_body": bool(degenerate),
    }
    return out_img, meta


def make_grid_preview(rgba_img: Image.Image, step: int = 100) -> Image.Image:
    """Composite the cleaned floorplan over white and draw a labeled pixel coordinate grid."""
    w, h = rgba_img.size
    canvas = Image.new("RGBA", (w, h), (255, 255, 255, 255))
    canvas.alpha_composite(rgba_img)
    rgb = canvas.convert("RGB")
    draw = ImageDraw.Draw(rgb)
    font = ImageFont.load_default()

    major_color = (25, 118, 210)
    minor_color = (180, 210, 240)
    text_bg = (255, 255, 255)

    for x in range(0, w, step):
        is_major = x % (step * 2) == 0
        draw.line([(x, 0), (x, h)], fill=major_color if is_major else minor_color, width=1)
        if is_major:
            label = str(x)
            draw.rectangle([x + 2, 2, x + 36, 15], fill=text_bg)
            draw.text((x + 3, 3), label, fill=major_color, font=font)
            draw.rectangle([x + 2, h - 16, x + 36, h - 2], fill=text_bg)
            draw.text((x + 3, h - 15), label, fill=major_color, font=font)

    for y in range(0, h, step):
        is_major = y % (step * 2) == 0
        draw.line([(0, y), (w, y)], fill=major_color if is_major else minor_color, width=1)
        if is_major:
            label = str(y)
            draw.rectangle([2, y + 2, 36, y + 15], fill=text_bg)
            draw.text((3, y + 3), label, fill=major_color, font=font)
            draw.rectangle([w - 38, y + 2, w - 2, y + 15], fill=text_bg)
            draw.text((w - 37, y + 3), label, fill=major_color, font=font)

    return rgb


def parse_exclude_box(raw: str) -> tuple[float, float, float, float]:
    parts = [float(p.strip()) for p in raw.split(",")]
    if len(parts) != 4:
        raise ValueError(f"Invalid --exclude-box '{raw}'; expected 'x1,y1,x2,y2' in 0..1.")
    return (parts[0], parts[1], parts[2], parts[3])


def process_pdf(
    *,
    building: str,
    pdf_path: Path,
    floor: int | None,
    label: str | None,
    dpi: int,
    max_width: int,
    exclude_boxes: list[tuple[float, float, float, float]],
    assets_dir: Path,
    work_dir: Path,
) -> dict[str, Any]:
    inferred_floor, inferred_label = (
        parse_floor_from_filename(pdf_path)
        if floor is None
        else (floor, label or f"{floor}F")
    )
    floor_num = inferred_floor
    floor_label = label or inferred_label

    bldg_upper = building.upper()
    out_asset_dir = (assets_dir / bldg_upper).resolve()
    out_asset_dir.mkdir(parents=True, exist_ok=True)
    out_work_dir = (work_dir / bldg_upper / "_work").resolve()
    out_work_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory() as tmp:
        gray = render_pdf_page(pdf_path, dpi=dpi, tmp_dir=Path(tmp))

    cleaned, meta = clean_floorplan_image(
        gray,
        max_width=max_width,
        exclude_boxes=exclude_boxes,
    )

    webp_path = out_asset_dir / f"{floor_num}.webp"
    cleaned.save(webp_path, format="WEBP", quality=90, method=6)

    grid_img = make_grid_preview(cleaned, step=100)
    grid_path = out_work_dir / f"grid_{floor_num}.png"
    grid_img.save(grid_path, format="PNG")

    rel_asset = f"assets/floorplans/{bldg_upper}/{floor_num}.webp"
    entry = {
        "building": bldg_upper,
        "floor": floor_num,
        "floor_label": floor_label,
        "image_asset": rel_asset,
        "image_width": cleaned.width,
        "image_height": cleaned.height,
        "grid_preview": str(grid_path),
        "source_pdf": str(pdf_path),
        "webp_bytes": webp_path.stat().st_size,
        **meta,
    }
    return entry


def main() -> None:
    parser = argparse.ArgumentParser(description="Clean UWaterloo CAD floor-plan PDFs for WatMap.")
    parser.add_argument("--building", required=True, help="Building short code (e.g. B1, MC, DC).")
    parser.add_argument("--input-dir", help="Directory containing <BUILDING>_*.pdf files.")
    parser.add_argument("--file", help="Single PDF file to process.")
    parser.add_argument("--floor", type=int, help="Explicit floor number (required only if filename lacks suffix).")
    parser.add_argument("--label", help="Explicit floor label (e.g. 1F, B, G).")
    parser.add_argument("--dpi", type=int, default=250, help="PDF render DPI (default 250).")
    parser.add_argument("--max-width", type=int, default=2000, help="Max output WebP width (default 2000).")
    parser.add_argument(
        "--exclude-box",
        action="append",
        default=[],
        help="Optional normalized exclusion box 'x1,y1,x2,y2' (0..1 page coordinates).",
    )
    parser.add_argument("--output-assets", default="assets/floorplans", help="Output WebP root directory.")
    parser.add_argument("--work-dir", default="raw_floorplans", help="Working directory for grid previews & manifest.")
    parser.add_argument(
        "--exclude-stem",
        action="append",
        default=[],
        help="Skip these PDF stems when globbing --input-dir (e.g. a misnamed sheet).",
    )
    args = parser.parse_args()

    bldg = args.building.upper()
    exclude_boxes = [parse_exclude_box(b) for b in args.exclude_box]
    assets_dir = (REPO_ROOT / args.output_assets).resolve()
    work_dir = (REPO_ROOT / args.work_dir).resolve()

    pdfs: list[Path] = []
    if args.file:
        pdfs.append(Path(args.file).resolve())
    elif args.input_dir:
        in_dir = Path(args.input_dir).resolve()
        prefix = f"{bldg}_".lower()
        skip = set(args.exclude_stem)
        pdfs = sorted(
            p for p in in_dir.iterdir()
            if p.is_file() and p.suffix.lower() == ".pdf" and p.name.lower().startswith(prefix)
            and p.stem not in skip
        )
    else:
        raise SystemExit("Provide either --input-dir or --file.")

    if not pdfs:
        raise SystemExit(f"No matching PDFs found for building {bldg}.")

    results: list[dict[str, Any]] = []
    for pdf in pdfs:
        entry = process_pdf(
            building=bldg,
            pdf_path=pdf,
            floor=args.floor if args.file else None,
            label=args.label if args.file else None,
            dpi=args.dpi,
            max_width=args.max_width,
            exclude_boxes=exclude_boxes,
            assets_dir=assets_dir,
            work_dir=work_dir,
        )
        results.append(entry)
        print(
            f"Processed {pdf.name} -> {entry['image_asset']} "
            f"({entry['image_width']}x{entry['image_height']}, {entry['webp_bytes'] // 1024} KB)"
        )

    manifest_path = work_dir / bldg / "_work" / "manifest.json"
    if args.file and manifest_path.exists():
        try:
            existing = json.loads(manifest_path.read_text(encoding="utf-8"))
            by_floor = {int(item["floor"]): item for item in existing}
            for r in results:
                by_floor[int(r["floor"])] = r
            results = list(by_floor.values())
        except Exception:
            pass
    results.sort(key=lambda r: r["floor"])
    manifest_path.write_text(json.dumps(results, indent=2) + "\n", encoding="utf-8")
    print(f"Manifest saved: {manifest_path}")


if __name__ == "__main__":
    main()
