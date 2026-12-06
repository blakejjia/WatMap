part of '../map.dart';

/// Builds georeferenced [RotatedOverlayImage] layers for calibrated buildings
/// visible in the current viewport when zoomed in past [MapBloc.indoorZoomThreshold].
List<BaseOverlayImage> _floorPlanOverlays(MapState state) {
  if (state.camera.zoom < MapBloc.indoorZoomThreshold ||
      state.map.floorPlans.isEmpty) {
    return const [];
  }

  final visibleBounds = state.camera.visibleBounds;
  final overlays = <BaseOverlayImage>[];

  for (final buildingId in state.map.buildingsWithFloorPlans) {
    final selectedFloor = state.selectedFloorFor(buildingId);
    final plans = state.map.floorPlansForBuilding(buildingId);
    if (plans.isEmpty) continue;

    final plan =
        state.map.floorPlanFor(buildingId, selectedFloor) ?? plans.last;
    if (!plan.intersectsBounds(visibleBounds)) continue;

    overlays.add(
      RotatedOverlayImage(
        key: ValueKey('fp-${plan.id}'),
        imageProvider: AssetImage(plan.imageAsset),
        topLeftCorner: plan.topLeft,
        bottomLeftCorner: plan.bottomLeft,
        bottomRightCorner: plan.bottomRight,
        opacity: 0.94,
        gaplessPlayback: true,
        filterQuality: FilterQuality.medium,
      ),
    );
  }

  return overlays;
}
