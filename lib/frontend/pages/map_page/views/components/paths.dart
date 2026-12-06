part of '../map.dart';

/// Builds connected geographic coordinates for a single non-stairs [MyPath].
List<LatLng> _segmentPoints(
  MyPath path,
  MyMap map, {
  Map<String, Location>? locationLookup,
  LatLng? prependStart,
  LatLng? appendEnd,
}) {
  if (path.pathType == PATH_STAIRS) return const [];

  final locA =
      locationLookup?[path.locAId] ??
      map.locations.firstWhere((e) => e.id == path.locAId);
  final locB =
      locationLookup?[path.locBId] ??
      map.locations.firstWhere((e) => e.id == path.locBId);
  final rawPoints = path.route?['route'] as List<dynamic>?;

  final List<LatLng> points = [
    if (prependStart != null) prependStart,
    LatLng(locA.lat, locA.lng),
    if (rawPoints != null && rawPoints.isNotEmpty)
      ...rawPoints.map((p) {
        final pair = p as List<dynamic>;
        return LatLng(
          (pair[0] as num).toDouble(),
          (pair[1] as num).toDouble(),
        );
      }),
    LatLng(locB.lat, locB.lng),
    if (appendEnd != null) appendEnd,
  ];

  return points;
}

/// Builds per-segment styled [Polyline]s using intuitive cartographic patterns:
/// - INSIDE: solid primary line
/// - BRIDGE: elevated double-rail primary line with bright deck + subtle shadow
/// - TUNNEL: dashed primary line (universal underground convention)
/// - OUTSIDE / BRIEFLY_OUTSIDE: dotted tertiary walking line
List<Polyline> _paths(MapTriedFoundRoute state, BuildContext context) {
  if (state.route.paths.isEmpty) return [];
  final colorScheme = Theme.of(context).colorScheme;
  final nonStairs =
      state.route.paths.where((p) => !p.isVertical()).toList();
  if (nonStairs.isEmpty) return [];

  final List<Polyline> casingLayer = [];
  final List<Polyline> coreLayer = [];
  final lookup = state.route.buildLocationLookup(state.map);
  final bool indoorZoomActive = state.camera.zoom >= MapBloc.indoorZoomThreshold;
  final buildingsWithPlans = state.map.buildingsWithFloorPlans;

  for (int i = 0; i < nonStairs.length; i++) {
    final path = nonStairs[i];
    final points = _segmentPoints(path, state.map, locationLookup: lookup);
    if (points.length < 2) continue;

    final locA = lookup[path.locAId];
    final locB = lookup[path.locBId];
    double floorOpacity = 1.0;
    if (indoorZoomActive &&
        path.pathType == PATH_INSIDE &&
        locA?.buildingId != null &&
        buildingsWithPlans.contains(locA!.buildingId)) {
      final selectedFl = state.selectedFloorFor(locA.buildingId!);
      final sameFloor =
          locA.floor == selectedFl || locB?.floor == selectedFl;
      if (!sameFloor) {
        floorOpacity = 0.22;
      }
    }

    switch (path.pathType) {
      case PATH_BRIDGE:
        // Elevated shadow + double-rail bridge silhouette
        casingLayer.add(
          Polyline(
            points: points,
            strokeWidth: 10.5,
            color: colorScheme.shadow.withValues(alpha: 0.22),
          ),
        );
        casingLayer.add(
          Polyline(
            points: points,
            strokeWidth: 8.0,
            color: colorScheme.primary,
          ),
        );
        coreLayer.add(
          Polyline(
            points: points,
            strokeWidth: 3.5,
            color: colorScheme.primaryContainer,
          ),
        );
      case PATH_TUNNEL:
        // Underground dashed passage
        casingLayer.add(
          Polyline(
            points: points,
            strokeWidth: 7.5,
            color: colorScheme.surface.withValues(alpha: 0.78),
          ),
        );
        coreLayer.add(
          Polyline(
            points: points,
            strokeWidth: 4.5,
            color: colorScheme.primary.withValues(alpha: 0.88),
            pattern: StrokePattern.dashed(segments: const [8, 6]),
          ),
        );
      case PATH_OUTSIDE:
        // Dotted outdoor walking path
        casingLayer.add(
          Polyline(
            points: points,
            strokeWidth: 7.5,
            color: colorScheme.surface.withValues(alpha: 0.88),
            pattern: const StrokePattern.dotted(spacingFactor: 1.8),
          ),
        );
        coreLayer.add(
          Polyline(
            points: points,
            strokeWidth: 4.5,
            color: colorScheme.tertiary,
            pattern: const StrokePattern.dotted(spacingFactor: 1.8),
          ),
        );
      case PATH_BRIEFLY_OUTSIDE:
        // Denser dotted briefly-outdoor path
        casingLayer.add(
          Polyline(
            points: points,
            strokeWidth: 7.5,
            color: colorScheme.surface.withValues(alpha: 0.88),
            pattern: const StrokePattern.dotted(spacingFactor: 1.4),
          ),
        );
        coreLayer.add(
          Polyline(
            points: points,
            strokeWidth: 4.5,
            color: colorScheme.tertiary,
            pattern: const StrokePattern.dotted(spacingFactor: 1.4),
          ),
        );
      case PATH_INSIDE:
      default:
        // Solid indoor corridor (dimmed when viewing a different floor of this building)
        casingLayer.add(
          Polyline(
            points: points,
            strokeWidth: 7.5,
            color: colorScheme.surface.withValues(alpha: 0.92 * floorOpacity),
          ),
        );
        coreLayer.add(
          Polyline(
            points: points,
            strokeWidth: 4.5,
            color: colorScheme.primary.withValues(alpha: floorOpacity),
          ),
        );
    }
  }

  return [...casingLayer, ...coreLayer];
}

/// Computes the exact arc-length midpoint along a polyline [points].
LatLng _polylineMidpoint(List<LatLng> points) {
  if (points.length == 1) return points.first;
  const distCalc = Distance();
  double totalMeters = 0;
  final List<double> segLengths = [];

  for (int i = 0; i < points.length - 1; i++) {
    final len = distCalc.as(LengthUnit.Meter, points[i], points[i + 1]);
    segLengths.add(len);
    totalMeters += len;
  }

  if (totalMeters <= 0) return points[points.length ~/ 2];

  final half = totalMeters / 2;
  double walked = 0;
  for (int i = 0; i < segLengths.length; i++) {
    final len = segLengths[i];
    if (walked + len >= half && len > 0) {
      final t = (half - walked) / len;
      final a = points[i];
      final b = points[i + 1];
      return LatLng(
        a.latitude + (b.latitude - a.latitude) * t,
        a.longitude + (b.longitude - a.longitude) * t,
      );
    }
    walked += len;
  }
  return points[points.length ~/ 2];
}

/// Builds subtle midpoint micro-badges for [PATH_BRIDGE] and [PATH_TUNNEL]
/// segments when zoomed in (`zoom >= 16.0`) and segment length >= 5m.
List<Marker> _pathBadges(MapTriedFoundRoute state, BuildContext context) {
  if (state.camera.zoom < 16.0 || state.route.paths.isEmpty) return const [];

  final colorScheme = Theme.of(context).colorScheme;
  final double rotation = -state.camera.rotation * pi / 180;
  final List<Marker> badges = [];
  final lookup = state.route.buildLocationLookup(state.map);

  for (final path in state.route.paths) {
    if (path.pathType != PATH_BRIDGE && path.pathType != PATH_TUNNEL) continue;
    final locA = lookup[path.locAId];
    final locB = lookup[path.locBId];
    if (path.getMeter(state.map, locA: locA, locB: locB) < 5) continue;

    final points = _segmentPoints(path, state.map, locationLookup: lookup);
    if (points.length < 2) continue;

    final midpoint = _polylineMidpoint(points);
    final label = path.pathType == PATH_BRIDGE ? 'Bridge' : 'Tunnel';

    badges.add(
      Marker(
        point: midpoint,
        width: 22,
        height: 22,
        alignment: Alignment.center,
        child: Transform.rotate(
          angle: rotation,
          child: Semantics(
            label: label,
            child: Container(
              width: 20,
              height: 20,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: colorScheme.surfaceContainerHigh,
                border: Border.all(color: colorScheme.primary, width: 1.5),
                boxShadow: [
                  BoxShadow(
                    color: colorScheme.shadow.withValues(alpha: 0.25),
                    blurRadius: 4,
                    offset: const Offset(0, 1),
                  ),
                ],
              ),
              alignment: Alignment.center,
              child: PathTypeIcon(
                pathType: path.pathType,
                color: colorScheme.primary,
                size: 12,
              ),
            ),
          ),
        ),
      ),
    );
  }

  return badges;
}

/// Interactive floor-change badges placed at stairs/elevator transitions when zoomed in.
/// Tapping a badge switches the active floor picker to the destination floor.
List<Marker> _verticalChangeBadges(
  MapTriedFoundRoute state,
  BuildContext context,
) {
  if (state.camera.zoom < 17.0 || state.route.paths.isEmpty) return const [];

  final colorScheme = Theme.of(context).colorScheme;
  final textTheme = Theme.of(context).textTheme;
  final double rotation = -state.camera.rotation * pi / 180;
  final lookup = state.route.buildLocationLookup(state.map);
  final List<Marker> markers = [];

  for (final path in state.route.paths) {
    if (!path.isVertical()) continue;
    final locA = lookup[path.locAId];
    final locB = lookup[path.locBId];
    if (locA == null || locB == null || locA.buildingId == null) continue;
    final buildingId = locA.buildingId!;
    if (!state.map.buildingsWithFloorPlans.contains(buildingId)) continue;

    final currentFloor = state.selectedFloorFor(buildingId);
    final int targetFloor =
        currentFloor == locB.floor ? locA.floor : locB.floor;
    final bool goingUp = locB.floor > locA.floor;
    final targetPlan = state.map.floorPlanFor(buildingId, targetFloor);
    final floorText = targetPlan?.floorLabel ?? '${targetFloor}F';
    final arrow = goingUp ? '↑' : '↓';
    final point =
        currentFloor == locB.floor
            ? LatLng(locB.lat, locB.lng)
            : LatLng(locA.lat, locA.lng);

    markers.add(
      Marker(
        point: point,
        width: 66,
        height: 28,
        alignment: Alignment.center,
        child: Transform.rotate(
          angle: rotation,
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: () {
              context.read<MapBloc>().add(
                MapSelectFloor(buildingId, targetFloor),
              );
            },
            child: Center(
              child: Container(
                padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 3),
                decoration: BoxDecoration(
                  color: colorScheme.secondaryContainer,
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: colorScheme.primary, width: 1.4),
                  boxShadow: [
                    BoxShadow(
                      color: colorScheme.shadow.withValues(alpha: 0.25),
                      blurRadius: 4,
                      offset: const Offset(0, 1),
                    ),
                  ],
                ),
                child: Row(
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    PathTypeIcon(
                      pathType: path.pathType,
                      color: colorScheme.onSecondaryContainer,
                      size: 12,
                    ),
                    const SizedBox(width: 2),
                    Text(
                      '$arrow$floorText',
                      style: textTheme.labelSmall?.copyWith(
                        color: colorScheme.onSecondaryContainer,
                        fontWeight: FontWeight.w700,
                        fontSize: 10,
                        height: 1.0,
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }

  return markers;
}
