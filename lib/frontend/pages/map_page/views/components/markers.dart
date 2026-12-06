part of '../map.dart';

List<Marker> _buildingMarkers(MapState state, BuildContext context) {
  final double scalar = max((state.camera.zoom - 15), 0.75);
  final double rotation = -state.camera.rotation * pi / 180;

  if (state is MapIdeal || state is MapTriedFoundRoute) {
    final idealState = state as MapIdeal;
    final selected = idealState.selectedBuildings.whereType<Building>().toSet();
    final hideActiveIndoorBadges =
        state.camera.zoom >= 18.2 && state.activeIndoorBuildingId != null;
    final unselected =
        idealState.map.buildings
            .where(
              (b) =>
                  !selected.contains(b) &&
                  !(hideActiveIndoorBadges &&
                      state.map.buildingsWithFloorPlans.contains(b.id)),
            )
            .toList();

    return [
      ...unselected.map((building) {
        return Marker(
          point: LatLng(building.lat, building.lng),
          alignment: Alignment.center,
          width: 48,
          height: 48,
          child: _buildingMarkerChip(
            building: building,
            scalar: scalar,
            rotation: rotation,
            context: context,
            isSelected: false,
          ),
        );
      }),
      ...selected.map((building) {
        return Marker(
          point: LatLng(building.lat, building.lng),
          alignment: Alignment.center,
          width: 48,
          height: 48,
          child: _buildingMarkerChip(
            building: building,
            scalar: scalar,
            rotation: rotation,
            context: context,
            isSelected: true,
          ),
        );
      }),
    ];
  }
  return [];
}

List<Marker> _roomMarkers(MapState state, BuildContext context) {
  if (state.camera.zoom < 18.8 || state.activeIndoorBuildingId == null) {
    return const [];
  }
  final activeBid = state.activeIndoorBuildingId!;
  final building =
      state.map.buildings.where((b) => b.id == activeBid).firstOrNull;
  if (building == null) return const [];

  final activeFloor = state.selectedFloorFor(activeBid);
  final selectedRoomIds =
      state is MapIdeal
          ? state.selectedEndpoints
              .whereType<RoomEndpoint>()
              .map((e) => e.location.id)
              .toSet()
          : const <String>{};

  final colorScheme = Theme.of(context).colorScheme;
  final textTheme = Theme.of(context).textTheme;
  final double rotation = -state.camera.rotation * pi / 180;

  final rooms = state.map.locations.where(
    (l) =>
        l.buildingId == activeBid &&
        l.floor == activeFloor &&
        l.kind == LOC_KIND_ROOM &&
        l.roomCode != null &&
        l.roomCode!.isNotEmpty,
  );

  final List<Marker> markers = [];
  for (final room in rooms) {
    final isSelected = selectedRoomIds.contains(room.id);
    final label = room.roomCode!;
    markers.add(
      Marker(
        point: LatLng(room.lat, room.lng),
        alignment: Alignment.center,
        width: 52,
        height: 26,
        child: Semantics(
          button: true,
          selected: isSelected,
          label: '${building.name} $label',
          child: GestureDetector(
            behavior: HitTestBehavior.opaque,
            onTap: () {
              context.read<MapBloc>().add(MapSelectRoom(building, room));
            },
            child: Center(
              child: Transform.rotate(
                angle: rotation,
                child: Container(
                  padding: const EdgeInsets.symmetric(
                    horizontal: 6,
                    vertical: 2,
                  ),
                  decoration: BoxDecoration(
                    color:
                        isSelected
                            ? colorScheme.tertiary
                            : colorScheme.surfaceContainerHigh.withValues(
                              alpha: 0.92,
                            ),
                    borderRadius: BorderRadius.circular(10),
                    border: Border.all(
                      color:
                          isSelected
                              ? colorScheme.surface
                              : colorScheme.primary.withValues(alpha: 0.55),
                      width: isSelected ? 1.8 : 1.0,
                    ),
                    boxShadow: [
                      BoxShadow(
                        color: colorScheme.shadow.withValues(alpha: 0.16),
                        blurRadius: 3,
                        offset: const Offset(0, 1),
                      ),
                    ],
                  ),
                  child: Text(
                    label,
                    maxLines: 1,
                    overflow: TextOverflow.ellipsis,
                    style: textTheme.labelSmall?.copyWith(
                      fontSize: 10,
                      fontWeight: FontWeight.w700,
                      color:
                          isSelected
                              ? colorScheme.onTertiary
                              : colorScheme.onSurface,
                      height: 1.1,
                    ),
                  ),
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

List<Marker> _pointEndpointMarkers(MapState state, BuildContext context) {
  if (state is! MapIdeal) return const [];
  final endpoints = state.selectedEndpoints;
  if (endpoints.isEmpty) return const [];

  final colorScheme = Theme.of(context).colorScheme;
  final double rotation = -state.camera.rotation * pi / 180;
  final List<Marker> markers = [];

  for (int i = 0; i < endpoints.length; i++) {
    final ep = endpoints[i];
    if (ep is BuildingEndpoint) continue;
    final isDestination = i == 1;
    final fillColor = isDestination ? colorScheme.tertiary : colorScheme.primary;
    final onFillColor =
        isDestination ? colorScheme.onTertiary : colorScheme.onPrimary;
    final iconData =
        isDestination ? Icons.flag_rounded : Icons.trip_origin_rounded;

    markers.add(
      Marker(
        point: ep.position,
        alignment: Alignment.center,
        width: 40,
        height: 40,
        child: Semantics(
          button: true,
          selected: true,
          label: ep.displayName,
          child: Tooltip(
            message: ep.displayName,
            child: GestureDetector(
              behavior: HitTestBehavior.opaque,
              onTap: () {
                if (ep is PointEndpoint) {
                  context.read<MapBloc>().add(
                    MapSelectPoint(
                      ep.position,
                      label: ep.label,
                      isUserLocation: ep.isUserLocation,
                    ),
                  );
                } else if (ep is RoomEndpoint) {
                  context.read<MapBloc>().add(
                    MapSelectRoom(ep.building, ep.location),
                  );
                }
              },
              child: Center(
                child: Transform.rotate(
                  angle: rotation,
                  child: Container(
                    width: 28,
                    height: 28,
                    decoration: BoxDecoration(
                      shape: BoxShape.circle,
                      color: fillColor,
                      border: Border.all(
                        color: colorScheme.surface,
                        width: 2.0,
                      ),
                      boxShadow: [
                        BoxShadow(
                          color: colorScheme.shadow.withValues(alpha: 0.35),
                          blurRadius: 6,
                          offset: const Offset(0, 1),
                        ),
                      ],
                    ),
                    alignment: Alignment.center,
                    child: Icon(iconData, size: 15, color: onFillColor),
                  ),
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

Widget _buildingMarkerChip({
  required Building building,
  required double scalar,
  required double rotation,
  required BuildContext context,
  required bool isSelected,
}) {
  final colorScheme = Theme.of(context).colorScheme;
  final textTheme = Theme.of(context).textTheme;

  final Color fillColor =
      isSelected ? colorScheme.tertiary : colorScheme.primary;
  final Color onFillColor =
      isSelected ? colorScheme.onTertiary : colorScheme.onPrimary;
  final double badgeSize = (isSelected ? 26.0 : 22.0) * scalar.clamp(0.75, 1.35);

  return Semantics(
    button: true,
    selected: isSelected,
    label: 'Building ${building.name}',
    child: Tooltip(
      message: building.name,
      child: GestureDetector(
        behavior: HitTestBehavior.opaque,
        onTap: () {
          context.read<MapBloc>().add(MapSelectBuilding(building));
        },
        child: Center(
          child: Transform.rotate(
            angle: rotation,
            child: AnimatedContainer(
              duration: AppMotion.standardDuration,
              curve: AppMotion.standard,
              width: badgeSize,
              height: badgeSize,
              decoration: BoxDecoration(
                shape: BoxShape.circle,
                color: fillColor,
                border: Border.all(
                  color: colorScheme.surface,
                  width: isSelected ? 2.0 : 1.5,
                ),
                boxShadow: [
                  BoxShadow(
                    color: colorScheme.shadow.withValues(
                      alpha: isSelected ? 0.35 : 0.2,
                    ),
                    blurRadius: isSelected ? 6 : 3,
                    offset: const Offset(0, 1),
                  ),
                ],
              ),
              alignment: Alignment.center,
              padding: const EdgeInsets.symmetric(horizontal: 2),
              child: FittedBox(
                fit: BoxFit.scaleDown,
                child: Text(
                  building.name,
                  textAlign: TextAlign.center,
                  style: textTheme.labelSmall?.copyWith(
                    color: onFillColor,
                    fontWeight: FontWeight.w700,
                    height: 1.0,
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    ),
  );
}
