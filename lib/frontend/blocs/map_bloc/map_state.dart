part of 'map_bloc.dart';

class MapState {
  final MyMap map;
  final MapCamera camera;
  final String? activeIndoorBuildingId;
  final Map<String, int> selectedFloors;

  const MapState(
    this.map, {
    required this.camera,
    this.activeIndoorBuildingId,
    this.selectedFloors = const {},
  });

  /// Returns the currently active floor number for [buildingId].
  int selectedFloorFor(String buildingId) {
    final chosen = selectedFloors[buildingId];
    if (chosen != null) return chosen;

    final plans = map.floorPlansForBuilding(buildingId);
    for (final b in map.buildings) {
      if (b.id == buildingId) {
        if (plans.isEmpty || plans.any((fp) => fp.floor == b.mainFloor)) {
          return b.mainFloor;
        }
        break;
      }
    }
    if (plans.isNotEmpty) {
      return plans.last.floor;
    }
    return 1;
  }

  MapState copyWith({
    MyMap? map,
    MapCamera? camera,
    String? activeIndoorBuildingId,
    bool clearActiveIndoor = false,
    Map<String, int>? selectedFloors,
  }) {
    return MapState(
      map ?? this.map,
      camera: camera ?? this.camera,
      activeIndoorBuildingId:
          clearActiveIndoor
              ? null
              : (activeIndoorBuildingId ?? this.activeIndoorBuildingId),
      selectedFloors: selectedFloors ?? this.selectedFloors,
    );
  }
}

final class MapInitial extends MapState {
  const MapInitial({
    MyMap map = const MyMap([], [], []),
    required super.camera,
    super.activeIndoorBuildingId,
    super.selectedFloors,
  }) : super(map);

  @override
  MapInitial copyWith({
    MyMap? map,
    MapCamera? camera,
    String? activeIndoorBuildingId,
    bool clearActiveIndoor = false,
    Map<String, int>? selectedFloors,
  }) {
    return MapInitial(
      map: map ?? this.map,
      camera: camera ?? this.camera,
      activeIndoorBuildingId:
          clearActiveIndoor
              ? null
              : (activeIndoorBuildingId ?? this.activeIndoorBuildingId),
      selectedFloors: selectedFloors ?? this.selectedFloors,
    );
  }
}

final class MapIdeal extends MapState {
  final List<RouteEndpoint> selectedEndpoints;

  const MapIdeal(
    this.selectedEndpoints,
    super.map, {
    required super.camera,
    super.activeIndoorBuildingId,
    super.selectedFloors,
  });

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
    String? activeIndoorBuildingId,
    bool clearActiveIndoor = false,
    Map<String, int>? selectedFloors,
  }) {
    return MapIdeal(
      selectedEndpoints ?? this.selectedEndpoints,
      map ?? this.map,
      camera: camera ?? this.camera,
      activeIndoorBuildingId:
          clearActiveIndoor
              ? null
              : (activeIndoorBuildingId ?? this.activeIndoorBuildingId),
      selectedFloors: selectedFloors ?? this.selectedFloors,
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
    super.activeIndoorBuildingId,
    super.selectedFloors,
  });

  @override
  MapTriedFoundRoute copyWith({
    List<RouteEndpoint>? selectedEndpoints,
    MyRoute? route,
    bool? isFound,
    MyMap? map,
    MapCamera? camera,
    String? activeIndoorBuildingId,
    bool clearActiveIndoor = false,
    Map<String, int>? selectedFloors,
  }) {
    return MapTriedFoundRoute(
      selectedEndpoints ?? this.selectedEndpoints,
      route ?? this.route,
      isFound ?? this.isFound,
      map ?? this.map,
      camera: camera ?? this.camera,
      activeIndoorBuildingId:
          clearActiveIndoor
              ? null
              : (activeIndoorBuildingId ?? this.activeIndoorBuildingId),
      selectedFloors: selectedFloors ?? this.selectedFloors,
    );
  }
}
