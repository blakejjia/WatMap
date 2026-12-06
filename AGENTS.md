# AGENTS.md — WatMap

This file provides architectural context, conventions, and development workflows for AI coding agents working on **WatMap** (`watmap` v2.1.1+8), a cross-platform Flutter campus navigation app for the University of Waterloo.

## 1. Tech Stack & Key Dependencies

- **Framework**: Flutter (`sdk: ^3.7.0`), targeting Android, iOS, and Web.
- **State Management & DI**: `flutter_bloc` + `hydrated_bloc` for state & persistence, `get_it` (`getIt`) for service/BLoC singletons.
- **Campus Data**: Bundled static JSON assets in `assets/data/` (`buildings.json`, `locations.json`, `paths.json`), loaded via `MapAssetService` and cached in memory by `MapRepository`. No external database or `.env` file is required.
- **Community Feedback**: Opens prefilled GitHub Issues on `blakejjia/WatMap` via `url_launcher` (`GitHubIssueService`).
- **Map Rendering**: `flutter_map` + `latlong2` using OpenStreetMap tiles, with `flutter_map_tile_caching` (FMTC ObjectBox) on mobile and `flutter_map_cancellable_tile_provider` on Web.

## 2. Project Structure & Architecture

```text
assets/
├── data/                         # Bundled static campus graph + floor_plans.json
│   ├── buildings.json
│   ├── floor_plans.json          # Georeferenced indoor floor-plan overlays (3-corner affine corners + bounds)
│   ├── locations.json
│   └── paths.json
├── floorplans/                   # Cleaned transparent WebP floor-plan overlays (per-building subfolders listed in pubspec.yaml)
│   └── B1/
└── lang/
    └── appInfo.json

lib/
├── main.dart                     # App entrypoint, init() DI setup, MyApp theme & BlocProviders
├── backend/
│   ├── model/
│   │   ├── models.dart           # Barrel export for models
│   │   ├── base/                 # Immutable pure-Dart models with fromJson/toJson
│   │   │   ├── building.dart
│   │   │   ├── location.dart
│   │   │   └── my_path.dart      # PATH_* constants + MyPath model
│   │   └── mid/                  # In-memory domain models used by UI & routing
│   │       ├── my_map.dart       # Holds full lists of buildings, locations, paths in memory
│   │       └── my_route.dart     # Computed route (paths, locations, start, end)
│   ├── repositories/
│   │   └── map_repository.dart   # Single source of truth caching MyMap in memory
│   └── services/
│       ├── map_asset_service.dart    # Reads and decodes assets/data/*.json via rootBundle
│       └── github_issue_service.dart # Builds & launches prefilled GitHub issue URLs
└── frontend/
    ├── app_strings.dart          # Routing constants (outsideCostMultiplier = 4, walkSpeed = 1.5, etc.)
    ├── algorithm/
    │   ├── algorithms.dart       # AlgorPath / AlgorRoute extensions (cost, meters, time)
    │   ├── find_route.dart       # Pure findRoute() & aStar() accepting Weather explicitly
    │   └── format_route_path.dart
    ├── blocs/
    │   ├── map_bloc/             # MapLoad, MapSelectBuilding (up to 2), MapRecalculateRoute, _MapFindRoute, UpdateMapCameraState
    │   └── settings_bloc/        # HydratedBloc: weather (snowy/sunny), newUsr
    └── pages/
        ├── home_page/            # Homepage (shows WelcomeView on mobile first launch; skipped on kIsWeb)
        ├── map_page/             # WatMapPage -> OSMap + MapActions + dialogBox + RoutePage
        └── settings_page/        # SettingsPage, ReportRoutePage, MessageUsPage, InfoView

scripts/
├── csv_to_json.py                # Validates and converts CSV exports into assets/data/*.json
├── fetch_building_footprint.py   # Fetches OSM building polygon for floor-plan georeferencing
├── import_osm_outdoor.py         # Imports OSM campus pedestrian footpaths
└── process_floorplan.py          # Cleans CAD floor-plan PDFs -> WebP overlays + pixel grid previews

docs/
└── INDOOR_ONBOARDING_GUIDE.md    # Subagent SOP for onboarding new buildings' indoor maps & routing

.github/
├── ISSUE_TEMPLATE/               # new-route.yml & feedback.yml
└── workflows/
    └── build-android.yml         # CI workflow building a unified release APK (WatMap-universal.apk)
```

## 3. Core Data & Routing Flow

1. **Startup (`lib/main.dart`)**:
   - `init()` initializes platform-specific `HydratedBloc.storage` (and FMTC on `!kIsWeb`), then registers `MapAssetService`, `MapRepository`, `GitHubIssueService`, `SettingsBloc`, and `MapBloc` in `getIt`.
2. **Map & Route Calculation**:
   - `MapBloc` calls `MapRepository.getMap()` to load `buildings`, `locations`, and `paths` from `assets/data/*.json` into memory (`MapIdeal` state).
   - Selecting two buildings triggers `findRoute(map, start, end, weather: weather)` using `aStar()` from each building's `mainFloor` location.
   - **Weather Mode**: Controlled by `SettingsBloc` (`Weather.snowy` vs `Weather.sunny`); changing weather automatically triggers `MapRecalculateRoute` if two buildings are selected:
     - `Weather.sunny`: All edge types have multiplier `1`.
     - `Weather.snowy`: `INSIDE` / `TUNNEL` / `BRIDGE` have multiplier `1`, `BRIEFLY_OUTSIDE` has `1 + (outsideCostMultiplier - 1) * 0.2`, and `OUTSIDE` has `outsideCostMultiplier` (`4`).
   - Result emits `MapTriedFoundRoute`, rendering polylines in `OSMap` and summary/details via `dialogBox` -> `RoutePage`.

## 4. Development & Build Commands

- **Install dependencies**: `flutter pub get`
- **Update campus data from CSV exports**:
  ```bash
  python3 scripts/csv_to_json.py --input-dir <csv_dir> --output-dir assets/data
  ```
- **Static analysis & tests**:
  ```bash
  flutter analyze
  flutter test
  ```
- **Build Web**:
  ```bash
  flutter build web
  ```
- **Build Unified Android APK**:
  ```bash
  flutter build apk --release
  ```

## 5. Conventions & Important Gotchas

- **Platform Branching (`kIsWeb`)**: Keep `FMTC` (`flutter_map_tile_caching`) and `path_provider` strictly guarded behind `if (!kIsWeb)`. On Web, use `CancellableNetworkTileProvider` and `HydratedStorageDirectory.web`.
- **Android Release Signing**: `android/app/build.gradle.kts` uses `android/key.properties` when present and falls back to the debug signing config otherwise so GitHub Actions can build a unified APK without requiring keystore secrets.
- **Installed Agent Skills**: Project-level Dart & Flutter skills are installed in `.agents/skills/` (from `flutter/skills`), plus `.agents/skills/watmap-indoor-onboarding/` for onboarding new indoor building floor plans and navigation graphs (paired with `docs/INDOOR_ONBOARDING_GUIDE.md`). Prefer consulting relevant skills (e.g., `watmap-indoor-onboarding`, `dart-run-static-analysis`, `flutter-apply-architecture-best-practices`, `flutter-add-widget-test`, `flutter-build-responsive-layout`) before making substantial changes.
