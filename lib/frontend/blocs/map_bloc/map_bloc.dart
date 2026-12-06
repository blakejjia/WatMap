// ignore: depend_on_referenced_packages
import 'package:bloc/bloc.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';

import '../../../backend/model/models.dart';
import '../../../backend/repositories/map_repository.dart';
import '../../algorithm/algorithms.dart';
import '../settings_bloc/settings_bloc.dart';

part 'map_event.dart';
part 'map_state.dart';

class MapBloc extends Bloc<MapEvent, MapState> {
  static const double indoorZoomThreshold = 17.5;

  MapBloc({
    required MapRepository mapRepository,
    required Weather Function() getWeather,
  }) : _mapRepository = mapRepository,
       _getWeather = getWeather,
       super(MapInitial(camera: MapCamera.initialCamera(const MapOptions()))) {
    on<MapLoad>(_mapLoad);
    on<MapSelectBuilding>(_mapSelectBuilding);
    on<MapSelectRoom>(_mapSelectRoom);
    on<MapSelectFloor>(_mapSelectFloor);
    on<MapSelectPoint>(_mapSelectPoint);
    on<MapClearSelection>(_mapClearSelection);
    on<_MapFindRoute>(_mapFindRoute);
    on<MapRecalculateRoute>(_mapRecalculateRoute);
    on<UpdateMapCameraState>(_mapChangeZoom);

    add(MapLoad());
  }

  final MapRepository _mapRepository;
  final Weather Function() _getWeather;

  String? _detectActiveIndoorBuilding(MyMap map, MapCamera camera) {
    if (camera.zoom < indoorZoomThreshold || map.floorPlans.isEmpty) {
      return null;
    }

    const dist = Distance();
    String? bestBuildingId;
    double bestDist = double.infinity;

    for (final bid in map.buildingsWithFloorPlans) {
      final plans = map.floorPlansForBuilding(bid);
      if (plans.isEmpty) continue;
      final bool contains = plans.any((fp) => fp.containsPoint(camera.center));
      final b = map.buildings.where((x) => x.id == bid).firstOrNull;
      final center = b != null ? LatLng(b.lat, b.lng) : plans.first.center;
      final d = dist.as(LengthUnit.Meter, camera.center, center);
      if (contains || d <= 85.0) {
        if (d < bestDist) {
          bestDist = d;
          bestBuildingId = bid;
        }
      }
    }
    return bestBuildingId;
  }

  void _mapChangeZoom(UpdateMapCameraState event, Emitter<MapState> emit) {
    final activeId = _detectActiveIndoorBuilding(state.map, event.camera);
    emit(
      state.copyWith(
        camera: event.camera,
        activeIndoorBuildingId: activeId,
        clearActiveIndoor: activeId == null,
      ),
    );
  }

  Future<void> _mapLoad(MapLoad event, Emitter<MapState> emit) async {
    final map = await _mapRepository.getMap();
    final activeId = _detectActiveIndoorBuilding(map, state.camera);
    emit(
      MapIdeal(
        const [],
        map,
        camera: state.camera,
        activeIndoorBuildingId: activeId,
        selectedFloors: state.selectedFloors,
      ),
    );
  }

  bool _sameEndpoint(RouteEndpoint a, RouteEndpoint b) {
    if (a is BuildingEndpoint && b is BuildingEndpoint) {
      return a.building.id == b.building.id;
    }
    if (a is RoomEndpoint && b is RoomEndpoint) {
      return a.location.id == b.location.id;
    }
    if (a is PointEndpoint && b is PointEndpoint) {
      return const Distance().as(
            LengthUnit.Meter,
            a.position,
            b.position,
          ) <=
          5.0;
    }
    return false;
  }

  void _selectEndpoint(
    RouteEndpoint endpoint,
    Emitter<MapState> emit, {
    Map<String, int>? extraFloors,
  }) {
    if (state is! MapIdeal) return;

    final currentState = state as MapIdeal;
    final currentSelection = currentState.selectedEndpoints;
    final nextFloors =
        extraFloors != null
            ? {...currentState.selectedFloors, ...extraFloors}
            : currentState.selectedFloors;

    if (currentSelection.any((e) => _sameEndpoint(e, endpoint))) {
      final updated =
          currentSelection.where((e) => !_sameEndpoint(e, endpoint)).toList();
      emit(
        MapIdeal(
          updated,
          currentState.map,
          camera: currentState.camera,
          activeIndoorBuildingId: currentState.activeIndoorBuildingId,
          selectedFloors: nextFloors,
        ),
      );
    } else {
      final List<RouteEndpoint> updated;
      if (currentSelection.length == 2) {
        updated = [endpoint];
      } else {
        updated = [...currentSelection, endpoint];
      }

      emit(
        MapIdeal(
          updated,
          currentState.map,
          camera: currentState.camera,
          activeIndoorBuildingId: currentState.activeIndoorBuildingId,
          selectedFloors: nextFloors,
        ),
      );

      if (updated.length == 2) {
        add(_MapFindRoute(updated[0], updated[1], _getWeather()));
      }
    }
  }

  void _mapSelectBuilding(MapSelectBuilding event, Emitter<MapState> emit) {
    _selectEndpoint(BuildingEndpoint(event.building), emit);
  }

  void _mapSelectRoom(MapSelectRoom event, Emitter<MapState> emit) {
    _selectEndpoint(
      RoomEndpoint(event.building, event.room),
      emit,
      extraFloors: {event.building.id: event.room.floor},
    );
  }

  void _mapSelectFloor(MapSelectFloor event, Emitter<MapState> emit) {
    final nextFloors = {
      ...state.selectedFloors,
      event.buildingId: event.floor,
    };
    emit(state.copyWith(selectedFloors: nextFloors));
  }

  void _mapSelectPoint(MapSelectPoint event, Emitter<MapState> emit) {
    _selectEndpoint(
      PointEndpoint(
        event.point,
        label: event.label,
        isUserLocation: event.isUserLocation,
      ),
      emit,
    );
  }

  void _mapClearSelection(MapClearSelection event, Emitter<MapState> emit) {
    if (state is! MapIdeal) return;
    final currentState = state as MapIdeal;
    emit(
      MapIdeal(
        const [],
        currentState.map,
        camera: currentState.camera,
        activeIndoorBuildingId: currentState.activeIndoorBuildingId,
        selectedFloors: currentState.selectedFloors,
      ),
    );
  }

  void _mapRecalculateRoute(
    MapRecalculateRoute event,
    Emitter<MapState> emit,
  ) {
    if (state is! MapIdeal) return;
    final selected = (state as MapIdeal).selectedEndpoints;
    if (selected.length == 2) {
      add(_MapFindRoute(selected[0], selected[1], event.weather));
    }
  }

  Future<void> _mapFindRoute(
    _MapFindRoute event,
    Emitter<MapState> emit,
  ) async {
    if (state is! MapIdeal) return;
    final currentState = state as MapIdeal;
    final route = await findRouteForEndpoints(
      currentState.map,
      event.start,
      event.end,
      weather: event.weather,
    );
    if (route == null) return;

    final nextFloors = Map<String, int>.from(state.selectedFloors);
    if (event.start is RoomEndpoint) {
      final r = event.start as RoomEndpoint;
      nextFloors[r.building.id] = r.floor;
    }
    if (event.end is RoomEndpoint) {
      final r = event.end as RoomEndpoint;
      nextFloors[r.building.id] = r.floor;
    }

    emit(
      MapTriedFoundRoute(
        currentState.selectedEndpoints,
        route,
        route.isNotEmpty,
        currentState.map,
        camera: state.camera,
        activeIndoorBuildingId: state.activeIndoorBuildingId,
        selectedFloors: nextFloors,
      ),
    );
  }
}
