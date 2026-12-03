part of '../map.dart';

List<Polyline> _paths(MapTriedFoundRoute state, BuildContext context) {
  if (state.route.paths.isEmpty) return [];
  final colorScheme = Theme.of(context).colorScheme;
  final List<LatLng> points = state.route.paths
      .expand((e) => e.getRoute(state.map))
      .toList();
  points.insert(0, LatLng(state.route.start.lat, state.route.start.lng));
  points.add(LatLng(state.route.end.lat, state.route.end.lng));

  return [
    // Subtle surface casing for contrast against busy OSM map tiles
    Polyline(
      points: points,
      strokeWidth: 7.5,
      color: colorScheme.surface.withValues(alpha: 0.9),
    ),
    Polyline(
      points: points,
      strokeWidth: 4.5,
      color: colorScheme.primary,
    ),
  ];
}
