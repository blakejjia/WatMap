import 'dart:math' as math;

import 'package:latlong2/latlong.dart';
import 'package:uuid/uuid.dart';
import 'package:watmap/backend/model/models.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/map_page/views/format_string.dart';

// ignore: depend_on_referenced_packages
import 'package:collection/collection.dart';
import '../app_strings.dart';
import '../blocs/map_bloc/map_bloc.dart';

part 'find_route.dart';
part 'format_route_path.dart';

MyPath createMyPath(Location locA, Location locB, MyMap map) {
  for (final element in map.paths) {
    // Forward match
    if (element.locAId == locA.id && element.locBId == locB.id) {
      return element;
    }

    // Reverse match
    if (element.locAId == locB.id && element.locBId == locA.id) {
      final originalRoute = (element.route?["route"] as List<dynamic>?) ?? [];
      final reversedRoute = List<dynamic>.from(originalRoute.reversed);

      return MyPath(
        id: const Uuid().v4(),
        locAId: locA.id,
        locBId: locB.id,
        buildingId: element.buildingId,
        pathType: element.pathType,
        route: {"route": reversedRoute},
      );
    }
  }

  throw Exception("No path found between ${locA.id} and ${locB.id}");
}

extension AlgorPath on MyPath {
  double typeMultiplier(Weather weather) {
    if (weather == Weather.sunny) {
      return 1;
    }
    switch (pathType) {
      case PATH_INSIDE:
      case PATH_TUNNEL:
      case PATH_BRIDGE:
        return 1;
      case PATH_BRIEFLY_OUTSIDE:
        return 1 + (AppStrings.outsideCostMultiplier - 1) * 0.2;
      default:
        return AppStrings.outsideCostMultiplier;
    }
  }

  bool isStair() {
    return pathType == PATH_STAIRS;
  }

  bool isVertical() {
    return pathType == PATH_STAIRS || pathType == PATH_ELEVATOR;
  }

  bool isBridgeOrTunnel() {
    return pathType == PATH_BRIDGE || pathType == PATH_TUNNEL;
  }

  List<LatLng> getRoute(MyMap map, {Location? locA, Location? locB}) {
    if (isVertical()) {
      return [];
    }
    final rawPoints = route?["route"] as List<dynamic>?;
    if (rawPoints == null || rawPoints.isEmpty) {
      final a = locA ?? map.locations.firstWhere((e) => e.id == locAId);
      final b = locB ?? map.locations.firstWhere((e) => e.id == locBId);
      return [LatLng(a.lat, a.lng), LatLng(b.lat, b.lng)];
    }
    return rawPoints
        .map<LatLng>((p) {
          final pair = p as List<dynamic>;
          return LatLng(
            (pair[0] as num).toDouble(),
            (pair[1] as num).toDouble(),
          );
        })
        .toList();
  }

  double getCost(
    MyMap map, {
    Weather weather = Weather.snowy,
    Location? locA,
    Location? locB,
  }) {
    if (isVertical()) {
      final a = locA ?? map.locations.firstWhere((e) => e.id == locAId);
      final b = locB ?? map.locations.firstWhere((e) => e.id == locBId);
      final unitCost =
          pathType == PATH_ELEVATOR
              ? AppStrings.elevatorCost
              : AppStrings.stairsCost;
      return (a.floor - b.floor).abs() * unitCost;
    }
    // Score edges using full polyline distance and weather multiplier.
    return getMeter(map, locA: locA, locB: locB) * typeMultiplier(weather);
  }

  double getMeter(MyMap map, {Location? locA, Location? locB}) {
    if (isVertical()) {
      return 0;
    }
    final a = locA ?? map.locations.firstWhere((e) => e.id == locAId);
    final b = locB ?? map.locations.firstWhere((e) => e.id == locBId);
    final rawPoints = route?["route"] as List<dynamic>?;
    if (rawPoints == null || rawPoints.isEmpty) {
      return const Distance().as(
        LengthUnit.Meter,
        LatLng(a.lat, a.lng),
        LatLng(b.lat, b.lng),
      );
    }
    double dist = 0;
    final List<List<double>> realRoute = [
      [a.lat, a.lng],
      ...rawPoints.map<List<double>>(
        (e) =>
            (e as List<dynamic>)
                .map((v) => (v as num).toDouble())
                .toList(),
      ),
      [b.lat, b.lng],
    ];
    for (int i = 0; i < realRoute.length - 1; i++) {
      dist += const Distance().as(
        LengthUnit.Meter,
        LatLng(realRoute[i][0], realRoute[i][1]),
        LatLng(realRoute[i + 1][0], realRoute[i + 1][1]),
      );
    }
    return dist;
  }

  double getTime(MyMap map, {Location? locA, Location? locB}) {
    if (isVertical()) {
      final a = locA ?? map.locations.firstWhere((e) => e.id == locAId);
      final b = locB ?? map.locations.firstWhere((e) => e.id == locBId);
      final int floorDifference = (a.floor - b.floor).abs();
      if (pathType == PATH_ELEVATOR) {
        return 40 + math.max(0, floorDifference - 1) * 15;
      }
      return 50 + math.max(0, floorDifference - 1) * 30;
    }
    return getMeter(map, locA: locA, locB: locB) / AppStrings.walkSpeed;
  }
}

extension AlgorRoute on MyRoute {
  List<LatLng> getRoute(MyMap map) {
    final lookup = buildLocationLookup(map);
    final List<LatLng> route = [];
    for (final p in paths) {
      if (p.isVertical()) continue;
      route.addAll(
        p.getRoute(map, locA: lookup[p.locAId], locB: lookup[p.locBId]),
      );
    }
    return route;
  }

  double getTime(MyMap map) {
    final lookup = buildLocationLookup(map);
    double time = 0;
    for (final path in paths) {
      time += path.getTime(
        map,
        locA: lookup[path.locAId],
        locB: lookup[path.locBId],
      );
    }
    return time;
  }

  double getMeter(MyMap map) {
    final lookup = buildLocationLookup(map);
    double meter = 0;
    for (final path in paths) {
      meter += path.getMeter(
        map,
        locA: lookup[path.locAId],
        locB: lookup[path.locBId],
      );
    }
    return meter;
  }

  int getStairsCount() {
    int stairsCount = 0;
    for (final path in paths) {
      if (path.isVertical()) {
        stairsCount++;
      }
    }
    return stairsCount;
  }

  int getBridgeOrTunnelCount() {
    int bridgeOrTunnel = 0;
    for (final path in paths) {
      if (path.isBridgeOrTunnel()) {
        bridgeOrTunnel++;
      }
    }
    return bridgeOrTunnel;
  }
}
