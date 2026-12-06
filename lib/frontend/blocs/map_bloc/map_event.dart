part of 'map_bloc.dart';

@immutable
sealed class MapEvent {}

final class MapLoad extends MapEvent {}

final class MapSelectBuilding extends MapEvent {
  final Building building;

  MapSelectBuilding(this.building);
}

final class MapSelectRoom extends MapEvent {
  final Building building;
  final Location room;

  MapSelectRoom(this.building, this.room);
}

final class MapSelectFloor extends MapEvent {
  final String buildingId;
  final int floor;

  MapSelectFloor(this.buildingId, this.floor);
}

final class MapSelectPoint extends MapEvent {
  final LatLng point;
  final String label;
  final bool isUserLocation;

  MapSelectPoint(
    this.point, {
    this.label = 'Selected Point',
    this.isUserLocation = false,
  });
}

final class MapClearSelection extends MapEvent {}

final class MapRecalculateRoute extends MapEvent {
  final Weather weather;

  MapRecalculateRoute(this.weather);
}

final class _MapFindRoute extends MapEvent {
  final RouteEndpoint start;
  final RouteEndpoint end;
  final Weather weather;

  _MapFindRoute(this.start, this.end, this.weather);
}

final class UpdateMapCameraState extends MapEvent {
  final MapCamera camera;

  UpdateMapCameraState(this.camera);
}
