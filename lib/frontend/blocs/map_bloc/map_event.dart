part of 'map_bloc.dart';

@immutable
sealed class MapEvent {}

final class MapLoad extends MapEvent {}

final class MapSelectBuilding extends MapEvent {
  final Building building;

  MapSelectBuilding(this.building);
}

final class MapClearSelection extends MapEvent {}

final class MapRecalculateRoute extends MapEvent {
  final Weather weather;

  MapRecalculateRoute(this.weather);
}

final class _MapFindRoute extends MapEvent {
  final Building start;
  final Building end;
  final Weather weather;

  _MapFindRoute(this.start, this.end, this.weather);
}

final class UpdateMapCameraState extends MapEvent {
  final MapCamera camera;

  UpdateMapCameraState(this.camera);
}
