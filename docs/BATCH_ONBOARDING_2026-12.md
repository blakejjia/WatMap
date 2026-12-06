# WatMap Indoor Onboarding — Batch Run (2026-12)

Scope: **45 main-campus non-residence buildings** with source PDFs.

| | |
| :--- | :--- |
| Source PDFs | `C:\Users\GRAPE\Downloads\floor-maps` |
| Cleaned assets | `assets/floorplans/<BLDG>/<floor>.webp` |
| Grid previews | `raw_floorplans/<BLDG>/_work/grid_<floor>.png` |
| Georef output | `raw_floorplans/<BLDG>/_work/georef.json` + `overlay_<floor>.png` |
| Indoor spec | `raw_floorplans/<BLDG>/_work/indoor_spec.json` |

## In-scope buildings

```
AL B2 BMH C2 CPH DC DWE E2 E3 E5 E6 EIT ERC ESC EV1 EV2 EV3 HH LIB M3 MC ML NH
OPT PAS PHY QNC RCH STC SCH SLC TC ECH EC1 EC2 EC3 EC4 EC5 GSC COM HS FED UC
CIF AVR
```

**Out of scope** (residences, north research park, federated colleges,
buildings with no source PDF): `V1 REV UWP MKV MHR RAC RA2 TJB REN STJ UTD
E7 EXP GH LHI PAC PLAZA TRANSIT`

## Pipeline (deterministic, already run)

```bash
python scripts/batch_onboard.py --steps process      # PDFs -> WebP + grids + manifests
python scripts/batch_onboard.py --steps georef       # auto georeference every floor
python scripts/batch_onboard.py --steps pubspec      # register asset folders
```

## Per-building agent workflow

See `.agents/skills/watmap-indoor-onboarding/SKILL.md` and
`docs/INDOOR_ONBOARDING_GUIDE.md`, plus `docs/INDOOR_SPEC_FORMAT.md` for the
exact `indoor_spec.json` schema and verification commands.

```bash
# 1. read the plan: raw_floorplans/<BLDG>/_work/grid_<floor>.png
# 2. inspect what already exists (never read locations.json directly):
python scripts/studio_cli.py inspect <BLDG>
# 3. write raw_floorplans/<BLDG>/_work/indoor_spec.json
# 4. apply + verify:
python scripts/studio_cli.py apply-spec raw_floorplans/<BLDG>/_work/indoor_spec.json
python scripts/studio_cli.py diagnostics --building <BLDG>
python scripts/studio_cli.py route-locations <roomA> <roomB>
```

## Content quirks fixed during preprocessing

- `QNC_0B_CON.pdf` is the real QNC concourse (floor 0).
- `QNC_0M_MEZ.pdf` actually draws **EIT lower level**; processed as `EIT` floor 0.
- `EIT_LL.pdf` actually draws the **QNC mezzanine**; skipped (no unique rooms).
- `E3_02_MEZ.pdf` is a 3F mezzanine with no unique rooms; skipped.
- `STC_MB.pdf` is the Science Teaching Complex basement; processed as `STC` floor 0.

## Georeferencing notes

`scripts/georef_floorplan.py` fits each floor by bbox + minimum-area-rectangle
match, then picks orientation/mirror by (a) how many existing hand-placed
entrance nodes land on the plan's wall line and (b) silhouette IoU against the
OSM footprint. Floors flagged `<-- LOW-IOU` / `<-- OFFSET` / `<-- SCALE` in the
batch output are worth an overlay check before trusting them.

Manual nudge (pixels) if a floor is slightly off:

```bash
python scripts/georef_floorplan.py --building <BLDG> --floor 2 \
  --refine-dx 6 --refine-dy -3 --refine-drot 0.4 --apply
```