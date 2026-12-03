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
  MapBloc({
    required MapRepository mapRepository,
    required Weather Function() getWeather,
  }) : _mapRepository = mapRepository,
       _getWeather = getWeather,
       super(MapInitial(camera: MapCamera.initialCamera(const MapOptions()))) {
    on<MapLoad>(_mapLoad);
    on<MapSelectBuilding>(_mapSelectBuilding);
    on<MapSelectPoint>(_mapSelectPoint);
    on<MapClearSelection>(_mapClearSelection);
    on<_MapFindRoute>(_mapFindRoute);
    on<MapRecalculateRoute>(_mapRecalculateRoute);
    on<UpdateMapCameraState>(_mapChangeZoom);

    add(MapLoad());
  }

  final MapRepository _mapRepository;
  final Weather Function() _getWeather;

  void _mapChangeZoom(UpdateMapCameraState event, Emitter<MapState> emit) {
    emit(state.copyWith(camera: event.camera));
  }

  Future<void> _mapLoad(MapLoad event, Emitter<MapState> emit) async {
    final map = await _mapRepository.getMap();
    emit(MapIdeal(const [], map, camera: state.camera));
  }

  bool _sameEndpoint(RouteEndpoint a, RouteEndpoint b) {
    if (a is BuildingEndpoint && b is BuildingEndpoint) {
      return a.building.id == b.building.id;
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

  void _selectEndpoint(RouteEndpoint endpoint, Emitter<MapState> emit) {
    if (state is! MapIdeal) return;

    final currentState = state as MapIdeal;
    final currentSelection = currentState.selectedEndpoints;

    if (currentSelection.any((e) => _sameEndpoint(e, endpoint))) {
      final updated =
          currentSelection.where((e) => !_sameEndpoint(e, endpoint)).toList();
      emit(MapIdeal(updated, currentState.map, camera: currentState.camera));
    } else {
      final List<RouteEndpoint> updated;
      if (currentSelection.length == 2) {
        updated = [endpoint];
      } else {
        updated = [...currentSelection, endpoint];
      }

      emit(MapIdeal(updated, currentState.map, camera: currentState.camera));

      if (updated.length == 2) {
        add(_MapFindRoute(updated[0], updated[1], _getWeather()));
      }
    }
  }

  void _mapSelectBuilding(MapSelectBuilding event, Emitter<MapState> emit) {
    _selectEndpoint(BuildingEndpoint(event.building), emit);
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
    emit(MapIdeal(const [], currentState.map, camera: currentState.camera));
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
    emit(
      MapTriedFoundRoute(
        currentState.selectedEndpoints,
        route,
        route.isNotEmpty,
        currentState.map,
        camera: state.camera,
      ),
    );
  }
}
