// ignore: depend_on_referenced_packages
import 'package:bloc/bloc.dart';
import 'package:material_ui/material_ui.dart';
import 'package:flutter_map/flutter_map.dart';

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

  void _mapSelectBuilding(MapSelectBuilding event, Emitter<MapState> emit) {
    if (state is! MapIdeal) return;

    final currentState = state as MapIdeal;
    final currentSelection = currentState.selectedBuildings;

    if (currentSelection.contains(event.building)) {
      // Remove the building and clear any active route
      final updated =
          currentSelection
              .whereType<Building>()
              .where((b) => b != event.building)
              .toList();

      emit(MapIdeal(updated, currentState.map, camera: currentState.camera));
    } else {
      final List<Building> updated;
      if (currentSelection.length == 2) {
        // Clear and start over with new building
        updated = [event.building];
      } else {
        updated = [...currentSelection.whereType<Building>(), event.building];
      }

      emit(MapIdeal(updated, currentState.map, camera: currentState.camera));

      // Only find route if we have exactly 2 selected buildings
      if (updated.length == 2) {
        add(_MapFindRoute(updated[0], updated[1], _getWeather()));
      }
    }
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
    final selected = (state as MapIdeal).selectedBuildings.whereType<Building>().toList();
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
    final route = await findRoute(
      currentState.map,
      event.start,
      event.end,
      weather: event.weather,
    );
    if (route == null) return;
    emit(
      MapTriedFoundRoute(
        currentState.selectedBuildings,
        route,
        route.isNotEmpty,
        currentState.map,
        camera: state.camera,
      ),
    );
  }
}
