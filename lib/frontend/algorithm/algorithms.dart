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

  bool isBridgeOrTunnel() {
    return pathType == PATH_BRIDGE || pathType == PATH_TUNNEL;
  }

  List<LatLng> getRoute(MyMap map) {
    if (pathType == PATH_STAIRS) {
      return [];
    }
    final rawPoints = route?["route"] as List<dynamic>?;
    if (rawPoints == null || rawPoints.isEmpty) {
      final a = map.locations.firstWhere((e) => e.id == locAId);
      final b = map.locations.firstWhere((e) => e.id == locBId);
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

  double getCost(MyMap map, {Weather weather = Weather.snowy}) {
    final a = map.locations.firstWhere((e) => e.id == locAId);
    final b = map.locations.firstWhere((e) => e.id == locBId);
    if (pathType == PATH_STAIRS) {
      return (a.floor - b.floor).abs() * AppStrings.stairsCost;
    }
    // Otherwise use the Euclidean distance.
    double cost = const Distance().as(
      LengthUnit.Meter,
      LatLng(a.lat, a.lng),
      LatLng(b.lat, b.lng),
    );
    // Penalize going outside.
    cost *= typeMultiplier(weather);
    return cost;
  }

  double getMeter(MyMap map) {
    if (pathType == PATH_STAIRS) {
      return 0;
    }
    final a = map.locations.firstWhere((e) => e.id == locAId);
    final b = map.locations.firstWhere((e) => e.id == locBId);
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

  double getTime(MyMap map) {
    final a = map.locations.firstWhere((e) => e.id == locAId);
    final b = map.locations.firstWhere((e) => e.id == locBId);
    if (pathType == PATH_STAIRS) {
      final int floorDifference = (a.floor - b.floor).abs();
      return 50 + (floorDifference - 1) * 30;
    }
    // Otherwise use the Euclidean distance.
    final routePoints = getRoute(map);
    double dist = 0;
    for (int i = 0; i < routePoints.length - 1; i++) {
      dist += const Distance().as(
        LengthUnit.Meter,
        routePoints[i],
        routePoints[i + 1],
      );
    }
    return dist / AppStrings.walkSpeed;
  }
}

extension AlgorRoute on MyRoute {
  List<LatLng> getRoute(MyMap map) {
    final List<LatLng> route = [];
    for (final p in paths) {
      if (p.pathType == PATH_STAIRS) continue;
      route.addAll(p.getRoute(map));
    }
    return route;
  }

  double getTime(MyMap map) {
    double time = 0;
    for (final path in paths) {
      time += path.getTime(map);
    }
    return time;
  }

  double getMeter(MyMap map) {
    double meter = 0;
    for (final path in paths) {
      meter += path.getMeter(map);
    }
    return meter;
  }

  int getStairsCount() {
    int stairsCount = 0;
    for (final path in paths) {
      if (path.pathType == PATH_STAIRS) {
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
