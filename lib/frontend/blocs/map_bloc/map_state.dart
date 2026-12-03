part of 'map_bloc.dart';

class MapState {
  final MyMap map;
  final MapCamera camera;

  const MapState(this.map, {required this.camera});

  MapState copyWith({MyMap? map, MapCamera? camera}) {
    return MapState(map ?? this.map, camera: camera ?? this.camera);
  }
}

final class MapInitial extends MapState {
  const MapInitial({map = const MyMap([], [], []), required MapCamera camera})
    : super(map, camera: camera);

  @override
  MapInitial copyWith({MyMap? map, MapCamera? camera}) {
    return MapInitial(map: map ?? this.map, camera: camera ?? this.camera);
  }
}

final class MapIdeal extends MapState {
  final List<RouteEndpoint> selectedEndpoints;

  const MapIdeal(this.selectedEndpoints, super.map, {required super.camera});

  List<Building?> get selectedBuildings =>
      selectedEndpoints
          .whereType<BuildingEndpoint>()
          .map((e) => e.building)
          .toList();

  @override
  MapIdeal copyWith({
    List<RouteEndpoint>? selectedEndpoints,
    MyMap? map,
    MapCamera? camera,
  }) {
    return MapIdeal(
      selectedEndpoints ?? this.selectedEndpoints,
      map ?? this.map,
      camera: camera ?? this.camera,
    );
  }
}

/// State where route finding is used
/// CAN BE ROUTE NOT FOUND
final class MapTriedFoundRoute extends MapIdeal {
  final MyRoute route;
  final bool isFound;

  const MapTriedFoundRoute(
    super.selectedEndpoints,
    this.route,
    this.isFound,
    super.map, {
    required super.camera,
  });

  @override
  MapTriedFoundRoute copyWith({
    List<RouteEndpoint>? selectedEndpoints,
    MyRoute? route,
    bool? isFound,
    MyMap? map,
    MapCamera? camera,
  }) {
    return MapTriedFoundRoute(
      selectedEndpoints ?? this.selectedEndpoints,
      route ?? this.route,
      isFound ?? this.isFound,
      map ?? this.map,
      camera: camera ?? this.camera,
    );
  }
}
