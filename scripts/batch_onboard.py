#!/usr/bin/env python3
"""Batch-preprocess every in-scope WatMap building's CAD PDFs and georeference them.

Deterministic, zero-LLM prep step:
  1. ``scripts/process_floorplan.py`` for each building -> assets/floorplans/<B>/*.webp
  2. ``scripts/georef_floorplan.py`` -> raw_floorplans/<B>/_work/georef.json + overlays
  3. ``studio_cli.py upsert-floor`` -> assets/data/floor_plans.json
  4. Append the per-building asset folder to pubspec.yaml

Some PDFs are misnamed relative to their title block; ``FILE_OVERRIDES`` below
handles those by content. See docs/INDOOR_ONBOARDING_GUIDE.md.

Usage:
    python scripts/batch_onboard.py --steps process,georef,floors,pubspec
    python scripts/batch_onboard.py --buildings AL MC --steps all
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = Path(r"C:\Users\GRAPE\Downloads\floor-maps")

# In-scope: main-campus teaching/academic/service buildings that exist in
# buildings.json. Excludes residences (V1, REV, UWP, MKV, MHR), the north
# research park (RA2, RAC, TJB), federated colleges (REN, STJ, UTD) and the
# buildings with no source PDFs (E7, LHI, PAC, EXP, PLAZA, TRANSIT).
BUILDINGS = [
    "AL", "B2", "BMH", "C2", "CPH", "DC", "DWE", "E2", "E3", "E5", "E6", "EIT",
    "ERC", "ESC", "EV1", "EV2", "EV3", "HH", "LIB", "M3", "MC", "ML", "NH",
    "OPT", "PAS", "PHY", "QNC", "RCH", "STC", "SCH", "SLC", "TC", "ECH",
    "EC1", "EC2", "EC3", "EC4", "EC5", "GSC", "COM", "HS", "FED", "UC", "CIF",
    "AVR",
]

# (pdf stem, owning building, floor, label). Content beats filename.
FILE_OVERRIDES: list[tuple[str, str, int, str]] = [
    # QNC_0B_CON is the true QNC concourse (level 0, below 1F).
    ("QNC_0B_CON", "QNC", 0, "B"),
    # QNC_0M_MEZ.pdf actually draws the EIT LOWER LEVEL plan (Building 39).
    ("QNC_0M_MEZ", "EIT", 0, "LL"),
    # EIT_LL.pdf actually draws the QNC MEZZANINE plan (Building 52) - skipped
    # (no unique rooms worth routing through; concourse+1F already cover QNC).
    # STC_MB is the Science Teaching Complex basement/mid level.
    ("STC_MB", "STC", 0, "B"),
]
SKIP_STEMS = {"EIT_LL"}
# E3_02_MEZ is a mezzanine of 3F with no unique rooms; E3_02 already covers it.
SKIP_STEMS.add("E3_02_MEZ")


def run(cmd: list[str]) -> int:
    print("$", " ".join(cmd))
    proc = subprocess.run(cmd, cwd=REPO_ROOT)
    return proc.returncode


def pdfs_for(bldg: str) -> list[Path]:
    prefix = f"{bldg}_".lower()
    out = []
    for p in sorted(SOURCE_DIR.iterdir()):
        if p.suffix.lower() != ".pdf":
            continue
        if not p.name.lower().startswith(prefix):
            continue
        if p.stem in SKIP_STEMS:
            continue
        out.append(p)
    return out


def step_process(bldgs: list[str]) -> None:
    overrides_by_bldg: dict[str, list[tuple[str, int, str]]] = {}
    for stem, owner, floor, label in FILE_OVERRIDES:
        overrides_by_bldg.setdefault(owner, []).append((stem, floor, label))
    claimed = {stem for stem, _, _, _ in FILE_OVERRIDES}

    for bldg in bldgs:
        auto_pdfs = [
            p for p in pdfs_for(bldg)
            if p.stem not in claimed and p.stem not in SKIP_STEMS
        ]
        if auto_pdfs:
            cmd = [sys.executable, "scripts/process_floorplan.py", "--building", bldg,
                   "--input-dir", str(SOURCE_DIR)]
            # Never let a misnamed sheet be processed under the wrong building
            for stem in sorted({s for s, _, _, _ in FILE_OVERRIDES} | SKIP_STEMS):
                cmd += ["--exclude-stem", stem]
            rc = run(cmd)
            if rc != 0:
                print(f"  !! process failed for {bldg}")
        for stem, floor, label in overrides_by_bldg.get(bldg, []):
            pdf = SOURCE_DIR / f"{stem}.pdf"
            if not pdf.exists():
                print(f"  !! missing override source {pdf}")
                continue
            run([sys.executable, "scripts/process_floorplan.py", "--building", bldg,
                 "--file", str(pdf), "--floor", str(floor), "--label", label])


def step_georef(bldgs: list[str], jobs: int = 4) -> None:
    import concurrent.futures as cf

    todo = [
        b for b in bldgs
        if (REPO_ROOT / "raw_floorplans" / b / "_work" / "manifest.json").exists()
    ]
    for b in bldgs:
        if b not in todo:
            print(f"  !! no manifest for {b}, skipping georef")

    def one(bldg: str) -> str:
        # Run the fit silently in parallel; --apply does not touch shared JSON
        # until the end, so we only apply serially below.
        proc = subprocess.run(
            [sys.executable, "scripts/georef_floorplan.py", "--building", bldg],
            cwd=REPO_ROOT, capture_output=True, text=True,
        )
        return f"{bldg}: {proc.stdout.strip().splitlines()[-2] if proc.returncode == 0 else 'FAILED'}"

    with cf.ThreadPoolExecutor(max_workers=jobs) as ex:
        for msg in ex.map(one, todo):
            print("  " + msg)

    # Serialise the writes into floor_plans.json (one JSON file, many writers)
    for bldg in todo:
        geo = REPO_ROOT / "raw_floorplans" / bldg / "_work" / "georef.json"
        if geo.exists():
            run([sys.executable, "scripts/studio_cli.py", "upsert-floor", bldg,
                 "--georef", str(geo)])


def step_pubspec(bldgs: list[str]) -> None:
    pubspec = REPO_ROOT / "pubspec.yaml"
    text = pubspec.read_text(encoding="utf-8")
    have = set(re.findall(r"-\s+assets/floorplans/([A-Za-z0-9_]+)/", text))
    missing = [b for b in bldgs if b not in have]
    if not missing:
        print("pubspec: all asset folders already registered")
        return
    lines = text.splitlines()
    idx = next(
        (i for i, ln in enumerate(lines) if ln.strip() == "assets:"), None
    )
    if idx is None:
        raise SystemExit("pubspec.yaml has no 'assets:' block")
    # Insert after the last consecutive '- assets/...' entry in that block
    last = idx
    for j in range(idx + 1, len(lines)):
        if lines[j].strip().startswith("- "):
            last = j
        elif lines[j].strip() and not lines[j].startswith("    "):
            break
    indent = re.match(r"^(\s*)", lines[last]).group(1)
    new_lines = [f"{indent}- assets/floorplans/{b}/" for b in missing]
    lines[last + 1:last + 1] = new_lines
    pubspec.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"pubspec: registered {len(missing)} folders: {' '.join(missing)}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--buildings", nargs="*", default=None)
    ap.add_argument("--steps", default="all")
    ap.add_argument("--jobs", type=int, default=4, help="Parallel georef workers.")
    args = ap.parse_args()

    bldgs = args.buildings or BUILDINGS
    steps = {"process", "georef", "pubspec"} if args.steps == "all" else set(args.steps.split(","))

    if "process" in steps:
        step_process(bldgs)
    if "georef" in steps:
        step_georef(bldgs, jobs=args.jobs)
    if "pubspec" in steps:
        step_pubspec(bldgs)


if __name__ == "__main__":
    main()