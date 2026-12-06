part of 'algorithms.dart';

Future<MyRoute?> findRoute(
  MyMap map,
  Building start,
  Building end, {
  Weather weather = Weather.snowy,
}) async {
  final startLocs =
      map.locations.where((e) => e.buildingId == start.id).toList();
  final endLocs = map.locations.where((e) => e.buildingId == end.id).toList();
  if (startLocs.isEmpty || endLocs.isEmpty) {
    return null;
  }

  final startHubs =
      startLocs.where((l) => _isBuildingHub(l, start)).toList();
  final endHubs = endLocs.where((l) => _isBuildingHub(l, end)).toList();

  final startWeights = <Location, double>{
    for (final l in (startHubs.isNotEmpty ? startHubs : startLocs)) l: 0.0,
  };
  final goalWeights = <Location, double>{
    for (final l in (endHubs.isNotEmpty ? endHubs : endLocs)) l: 0.0,
  };

  final locations = aStarMulti(
    startWeights,
    goalWeights,
    map,
    weather: weather,
  );
  if (locations.isEmpty) {
    return null;
  }

  final List<MyPath> paths = [];
  for (int i = 0; i < locations.length - 1; i++) {
    paths.add(createMyPath(locations[i], locations[i + 1], map));
  }

  // Guard against leading/trailing vertical connectors on whole-building routes
  while (paths.isNotEmpty && paths.first.isVertical()) {
    paths.removeAt(0);
  }
  while (paths.isNotEmpty && paths.last.isVertical()) {
    paths.removeLast();
  }

  return MyRoute(paths, locations, locations.first, locations.last);
}

Future<MyRoute?> findRouteForEndpoints(
  MyMap map,
  RouteEndpoint start,
  RouteEndpoint end, {
  Weather weather = Weather.snowy,
}) async {
  if (start is BuildingEndpoint && end is BuildingEndpoint) {
    return findRoute(map, start.building, end.building, weather: weather);
  }

  final locById = {for (final l in map.locations) l.id: l};
  final buildingsById = {for (final b in map.buildings) b.id: b};

  _EdgeSnapResult? snapStart;
  _EdgeSnapResult? snapEnd;

  late final Map<Location, double> startWeights;
  if (start is BuildingEndpoint) {
    final startLocs =
        map.locations.where((e) => e.buildingId == start.building.id).toList();
    if (startLocs.isEmpty) return null;
    final hubs =
        startLocs.where((l) => _isBuildingHub(l, start.building)).toList();
    startWeights = {
      for (final l in (hubs.isNotEmpty ? hubs : startLocs)) l: 0.0,
    };
  } else if (start is RoomEndpoint) {
    startWeights = {start.location: 0.0};
  } else {
    snapStart = _snapPointToEdge(
      map,
      start.position,
      locById: locById,
      buildingsById: buildingsById,
      idPrefix: 'pt-start',
      label: start.displayName,
      weather: weather,
    );
    if (snapStart == null) return null;
    startWeights = snapStart.weights;
  }

  late final Map<Location, double> goalWeights;
  if (end is BuildingEndpoint) {
    final endLocs =
        map.locations.where((e) => e.buildingId == end.building.id).toList();
    if (endLocs.isEmpty) return null;
    final hubs =
        endLocs.where((l) => _isBuildingHub(l, end.building)).toList();
    goalWeights = {
      for (final l in (hubs.isNotEmpty ? hubs : endLocs)) l: 0.0,
    };
  } else if (end is RoomEndpoint) {
    goalWeights = {end.location: 0.0};
  } else {
    snapEnd = _snapPointToEdge(
      map,
      end.position,
      locById: locById,
      buildingsById: buildingsById,
      idPrefix: 'pt-end',
      label: end.displayName,
      weather: weather,
    );
    if (snapEnd == null) return null;
    goalWeights = snapEnd.weights;
  }

  // Same-edge direct walk when both endpoints snap to the same edge.
  if (snapStart != null &&
      snapEnd != null &&
      snapStart.path.id == snapEnd.path.id) {
    final direct = _buildSameEdgeDirectRoute(snapStart, snapEnd);
    final locations = aStarMulti(
      startWeights,
      goalWeights,
      map,
      weather: weather,
    );
    if (locations.isEmpty) {
      return direct;
    }
    final walkMult =
        weather == Weather.sunny ? 1.0 : AppStrings.outsideCostMultiplier;
    final directSubLen = _polylineMeters(
      _subPolyline(snapStart.pts, snapStart.projection, snapEnd.projection),
    );
    final directCost =
        (snapStart.projection.perpMeters + snapEnd.projection.perpMeters) *
            walkMult +
        directSubLen * snapStart.path.typeMultiplier(weather);
    final graphRoute = _assembleEndpointRoute(
      map: map,
      locations: locations,
      snapStart: snapStart,
      snapEnd: snapEnd,
    );
    double graphCost =
        (startWeights[locations.first] ?? 0.0) +
        (goalWeights[locations.last] ?? 0.0);
    for (int i = 0; i < locations.length - 1; i++) {
      graphCost += createMyPath(locations[i], locations[i + 1], map).getCost(
        map,
        weather: weather,
        locA: locations[i],
        locB: locations[i + 1],
      );
    }
    return directCost <= graphCost ? direct : graphRoute;
  }

  final locations = aStarMulti(
    startWeights,
    goalWeights,
    map,
    weather: weather,
  );
  if (locations.isEmpty) return null;

  return _assembleEndpointRoute(
    map: map,
    locations: locations,
    snapStart: snapStart,
    snapEnd: snapEnd,
    stripLeadingVertical: start is BuildingEndpoint,
    stripTrailingVertical: end is BuildingEndpoint,
  );
}

Future<MyRoute?> findRouteBetweenPoints(
  MyMap map,
  LatLng start,
  LatLng end, {
  Weather weather = Weather.snowy,
}) {
  return findRouteForEndpoints(
    map,
    PointEndpoint(start, label: 'Start Point'),
    PointEndpoint(end, label: 'Destination'),
    weather: weather,
  );
}

Future<MyRoute?> findRouteFromPointToBuilding(
  MyMap map,
  LatLng start,
  Building end, {
  Weather weather = Weather.snowy,
}) {
  return findRouteForEndpoints(
    map,
    PointEndpoint(start, label: 'Start Point'),
    BuildingEndpoint(end),
    weather: weather,
  );
}

List<Location> aStar(
  Location loc1,
  Location loc2,
  MyMap map, {
  Weather weather = Weather.snowy,
}) {
  return aStarMulti(
    {loc1: 0.0},
    {loc2: 0.0},
    map,
    weather: weather,
  );
}

List<Location> aStarMulti(
  Map<Location, double> startWeights,
  Map<Location, double> goalWeights,
  MyMap map, {
  Weather weather = Weather.snowy,
}) {
  if (startWeights.isEmpty || goalWeights.isEmpty) return [];

  final Map<String, Location> locById = {
    for (final loc in map.locations) loc.id: loc,
  };
  final Map<String, List<LocationAndDistance>> adj = {};
  for (final MyPath path in map.paths) {
    final a = locById[path.locAId];
    final b = locById[path.locBId];
    if (a == null || b == null) continue;
    final cost = path.getCost(map, weather: weather, locA: a, locB: b);
    (adj[a.id] ??= []).add(LocationAndDistance(b, cost));
    (adj[b.id] ??= []).add(LocationAndDistance(a, cost));
  }

  final distTable = <String, double>{};
  final previous = <String, String?>{};
  final goalEntries = goalWeights.entries.toList(growable: false);

  double heuristic(Location a) {
    double best = double.infinity;
    const dist = Distance();
    for (final entry in goalEntries) {
      final h =
          dist.as(
            LengthUnit.Meter,
            LatLng(a.lat, a.lng),
            LatLng(entry.key.lat, entry.key.lng),
          ) +
          entry.value;
      if (h < best) best = h;
    }
    return best;
  }

  const superGoalId = '__GOAL__';
  final queue = PriorityQueue<String>(
    (a, b) => ((distTable[a] ?? double.infinity) +
            (a == superGoalId ? 0.0 : heuristic(locById[a]!)))
        .compareTo(
          (distTable[b] ?? double.infinity) +
              (b == superGoalId ? 0.0 : heuristic(locById[b]!)),
        ),
  );
  final visited = <String>{};

  for (final entry in startWeights.entries) {
    distTable[entry.key.id] = entry.value;
    previous[entry.key.id] = null;
    queue.add(entry.key.id);
  }

  String? bestGoalId;
  final goalWeightById = {
    for (final entry in goalEntries) entry.key.id: entry.value,
  };

  while (queue.isNotEmpty) {
    final curId = queue.removeFirst();
    if (!visited.add(curId)) continue;
    if (curId == superGoalId) break;

    final curDist = distTable[curId]!;
    final gw = goalWeightById[curId];
    if (gw != null) {
      final totalGoal = curDist + gw;
      if (totalGoal < (distTable[superGoalId] ?? double.infinity)) {
        distTable[superGoalId] = totalGoal;
        bestGoalId = curId;
        queue.add(superGoalId);
      }
    }

    for (final next in adj[curId] ?? const <LocationAndDistance>[]) {
      final altDist = curDist + next.distance;
      if (altDist < (distTable[next.location.id] ?? double.infinity)) {
        distTable[next.location.id] = altDist;
        previous[next.location.id] = curId;
        queue.add(next.location.id);
      }
    }
  }

  if (bestGoalId == null) return [];

  final path = <Location>[];
  for (String? at = bestGoalId; at != null; at = previous[at]) {
    path.add(locById[at]!);
  }
  return path.reversed.toList();
}

class _PolylineProjection {
  final LatLng projectedPoint;
  final double perpMeters;
  final double arcMeters;
  final int segIndex;
  final List<LatLng> toA;
  final List<LatLng> toB;
  final double lenA;
  final double lenB;

  const _PolylineProjection({
    required this.projectedPoint,
    required this.perpMeters,
    required this.arcMeters,
    required this.segIndex,
    required this.toA,
    required this.toB,
    required this.lenA,
    required this.lenB,
  });
}

class _EdgeSnapResult {
  final MyPath path;
  final Location locA;
  final Location locB;
  final List<LatLng> pts;
  final _PolylineProjection projection;
  final Location pointNode;
  final Location? projNode;
  final Map<Location, double> weights;

  const _EdgeSnapResult({
    required this.path,
    required this.locA,
    required this.locB,
    required this.pts,
    required this.projection,
    required this.pointNode,
    required this.projNode,
    required this.weights,
  });
}

double _polylineMeters(List<LatLng> pts) {
  if (pts.length < 2) return 0.0;
  const dist = Distance();
  double total = 0.0;
  for (int i = 0; i < pts.length - 1; i++) {
    total += dist.as(LengthUnit.Meter, pts[i], pts[i + 1]);
  }
  return total;
}

List<LatLng> _dedupLatLngs(List<LatLng> pts) {
  final out = <LatLng>[];
  for (final p in pts) {
    if (out.isEmpty ||
        (out.last.latitude - p.latitude).abs() > 1e-8 ||
        (out.last.longitude - p.longitude).abs() > 1e-8) {
      out.add(p);
    }
  }
  return out;
}

_PolylineProjection _projectPointOnPolyline(LatLng point, List<LatLng> pts) {
  if (pts.length < 2) {
    final p0 = pts.isNotEmpty ? pts.first : point;
    final d = const Distance().as(LengthUnit.Meter, point, p0);
    return _PolylineProjection(
      projectedPoint: p0,
      perpMeters: d,
      arcMeters: 0.0,
      segIndex: 0,
      toA: [p0],
      toB: [p0],
      lenA: 0.0,
      lenB: 0.0,
    );
  }

  double sumLat = 0.0;
  for (final p in pts) {
    sumLat += p.latitude;
  }
  final refLat = sumLat / pts.length;
  const mPerLat = 111320.0;
  final mPerLng = 111320.0 * math.cos(refLat * math.pi / 180.0);

  double toX(LatLng p) => (p.longitude - pts.first.longitude) * mPerLng;
  double toY(LatLng p) => (p.latitude - pts.first.latitude) * mPerLat;

  final px = toX(point);
  final py = toY(point);

  double bestDistSq = double.infinity;
  int bestSeg = 0;
  LatLng bestProj = pts.first;

  for (int i = 0; i < pts.length - 1; i++) {
    final ax = toX(pts[i]);
    final ay = toY(pts[i]);
    final bx = toX(pts[i + 1]);
    final by = toY(pts[i + 1]);
    final dx = bx - ax;
    final dy = by - ay;
    final segLenSq = dx * dx + dy * dy;
    final double t =
        segLenSq <= 1e-12
            ? 0.0
            : (((px - ax) * dx + (py - ay) * dy) / segLenSq).clamp(0.0, 1.0);
    final cx = ax + t * dx;
    final cy = ay + t * dy;
    final dSq = (px - cx) * (px - cx) + (py - cy) * (py - cy);
    if (dSq < bestDistSq) {
      bestDistSq = dSq;
      bestSeg = i;
      bestProj = LatLng(
        pts[i].latitude + (pts[i + 1].latitude - pts[i].latitude) * t,
        pts[i].longitude + (pts[i + 1].longitude - pts[i].longitude) * t,
      );
    }
  }

  final prefix = _dedupLatLngs([...pts.sublist(0, bestSeg + 1), bestProj]);
  final toA = prefix.reversed.toList();
  final toB = _dedupLatLngs([bestProj, ...pts.sublist(bestSeg + 1)]);
  final lenA = _polylineMeters(toA);
  final lenB = _polylineMeters(toB);
  final perpM = const Distance().as(LengthUnit.Meter, point, bestProj);

  return _PolylineProjection(
    projectedPoint: bestProj,
    perpMeters: perpM,
    arcMeters: lenA,
    segIndex: bestSeg,
    toA: toA,
    toB: toB,
    lenA: lenA,
    lenB: lenB,
  );
}

List<LatLng> _subPolyline(
  List<LatLng> pts,
  _PolylineProjection projStart,
  _PolylineProjection projEnd,
) {
  final reverse = projStart.arcMeters > projEnd.arcMeters;
  final first = reverse ? projEnd : projStart;
  final second = reverse ? projStart : projEnd;
  final sub = <LatLng>[
    first.projectedPoint,
    for (int k = first.segIndex + 1; k <= second.segIndex; k++) pts[k],
    second.projectedPoint,
  ];
  return _dedupLatLngs(reverse ? sub.reversed.toList() : sub);
}

Map<String, dynamic>? _interiorWaypointsRoute(List<LatLng> fullPts) {
  if (fullPts.length <= 2) return null;
  return {
    'route': [
      for (final p in fullPts.sublist(1, fullPts.length - 1))
        [p.latitude, p.longitude],
    ],
  };
}

_EdgeSnapResult? _snapPointToEdge(
  MyMap map,
  LatLng point, {
  required Map<String, Location> locById,
  required Map<String, Building> buildingsById,
  required String idPrefix,
  required String label,
  required Weather weather,
}) {
  final pacIds = {
    for (final b in buildingsById.values)
      if (b.name == 'PAC') b.id,
  };

  bool isAllowedPath(MyPath p) {
    if (p.isVertical()) return false;
    final a = locById[p.locAId];
    final b = locById[p.locBId];
    if (a == null || b == null) return false;
    if (pacIds.contains(a.buildingId) || pacIds.contains(b.buildingId)) {
      return false;
    }
    return true;
  }

  final outdoorPool =
      map.paths
          .where(
            (p) =>
                (p.pathType == PATH_OUTSIDE ||
                    p.pathType == PATH_BRIEFLY_OUTSIDE) &&
                isAllowedPath(p),
          )
          .toList();
  final pool =
      outdoorPool.isNotEmpty
          ? outdoorPool
          : map.paths.where(isAllowedPath).toList();
  if (pool.isEmpty) return null;

  MyPath? bestPath;
  Location? bestA;
  Location? bestB;
  List<LatLng>? bestPts;
  _PolylineProjection? bestProj;

  for (final path in pool) {
    final a = locById[path.locAId]!;
    final b = locById[path.locBId]!;
    final rawWps = path.route?['route'] as List<dynamic>?;
    final pts = <LatLng>[
      LatLng(a.lat, a.lng),
      if (rawWps != null)
        for (final wp in rawWps)
          LatLng(
            ((wp as List<dynamic>)[0] as num).toDouble(),
            (wp[1] as num).toDouble(),
          ),
      LatLng(b.lat, b.lng),
    ];
    if (pts.length < 2) continue;
    final proj = _projectPointOnPolyline(point, pts);
    if (bestProj == null || proj.perpMeters < bestProj.perpMeters) {
      bestPath = path;
      bestA = a;
      bestB = b;
      bestPts = pts;
      bestProj = proj;
    }
  }

  if (bestPath == null || bestA == null || bestB == null || bestPts == null || bestProj == null) {
    return null;
  }

  final pointNode = Location(
    id: idPrefix,
    name: label,
    lat: point.latitude,
    lng: point.longitude,
    floor: 1,
  );
  final projNode =
      bestProj.perpMeters >= 1.5
          ? Location(
            id: '$idPrefix-proj',
            name: 'Footpath',
            lat: bestProj.projectedPoint.latitude,
            lng: bestProj.projectedPoint.longitude,
            floor: 1,
          )
          : null;

  final edgeMult = bestPath.typeMultiplier(weather);
  final walkMult =
      weather == Weather.sunny ? 1.0 : AppStrings.outsideCostMultiplier;
  final perpCost = bestProj.perpMeters * walkMult;
  final weights = <Location, double>{
    bestA: perpCost + bestProj.lenA * edgeMult,
    bestB: perpCost + bestProj.lenB * edgeMult,
  };

  return _EdgeSnapResult(
    path: bestPath,
    locA: bestA,
    locB: bestB,
    pts: bestPts,
    projection: bestProj,
    pointNode: pointNode,
    projNode: projNode,
    weights: weights,
  );
}

MyRoute _buildSameEdgeDirectRoute(
  _EdgeSnapResult snapStart,
  _EdgeSnapResult snapEnd,
) {
  final subPts = _subPolyline(snapStart.pts, snapStart.projection, snapEnd.projection);
  final paths = <MyPath>[];
  final extraLocs = <Location>[snapStart.pointNode];
  Location current = snapStart.pointNode;

  if (snapStart.projNode != null) {
    extraLocs.add(snapStart.projNode!);
    paths.add(
      MyPath(
        id: 'snap-start-perp',
        locAId: current.id,
        locBId: snapStart.projNode!.id,
        pathType: PATH_OUTSIDE,
      ),
    );
    current = snapStart.projNode!;
  }

  final targetForEdge = snapEnd.projNode ?? snapEnd.pointNode;
  if (snapEnd.projNode != null) {
    extraLocs.add(snapEnd.projNode!);
  }
  paths.add(
    MyPath(
      id: 'snap-same-edge',
      locAId: current.id,
      locBId: targetForEdge.id,
      pathType: snapStart.path.pathType,
      route: _interiorWaypointsRoute(subPts),
    ),
  );
  current = targetForEdge;

  if (snapEnd.projNode != null) {
    paths.add(
      MyPath(
        id: 'snap-end-perp',
        locAId: current.id,
        locBId: snapEnd.pointNode.id,
        pathType: PATH_OUTSIDE,
      ),
    );
  }
  extraLocs.add(snapEnd.pointNode);

  return MyRoute(
    paths,
    extraLocs,
    snapStart.pointNode,
    snapEnd.pointNode,
  );
}

MyRoute _assembleEndpointRoute({
  required MyMap map,
  required List<Location> locations,
  _EdgeSnapResult? snapStart,
  _EdgeSnapResult? snapEnd,
  bool stripLeadingVertical = true,
  bool stripTrailingVertical = true,
}) {
  final paths = <MyPath>[];
  final routeLocs = <Location>[];

  if (snapStart != null) {
    routeLocs.add(snapStart.pointNode);
    if (snapStart.projNode != null) {
      routeLocs.add(snapStart.projNode!);
      paths.add(
        MyPath(
          id: 'snap-start-perp',
          locAId: snapStart.pointNode.id,
          locBId: snapStart.projNode!.id,
          pathType: PATH_OUTSIDE,
        ),
      );
    }
    final chosenFirst = locations.first;
    final toChosen =
        chosenFirst.id == snapStart.locA.id
            ? snapStart.projection.toA
            : snapStart.projection.toB;
    final fromLoc = snapStart.projNode ?? snapStart.pointNode;
    if (toChosen.length >= 2) {
      paths.add(
        MyPath(
          id: 'snap-start-edge',
          locAId: fromLoc.id,
          locBId: chosenFirst.id,
          pathType: snapStart.path.pathType,
          route: _interiorWaypointsRoute(toChosen),
        ),
      );
    }
  }

  routeLocs.addAll(locations);
  final graphPaths = <MyPath>[
    for (int i = 0; i < locations.length - 1; i++)
      createMyPath(locations[i], locations[i + 1], map),
  ];
  if (snapStart == null && stripLeadingVertical) {
    while (graphPaths.isNotEmpty && graphPaths.first.isVertical()) {
      graphPaths.removeAt(0);
    }
  }
  if (snapEnd == null && stripTrailingVertical) {
    while (graphPaths.isNotEmpty && graphPaths.last.isVertical()) {
      graphPaths.removeLast();
    }
  }
  paths.addAll(graphPaths);

  if (snapEnd != null) {
    final chosenLast = locations.last;
    final fromChosen =
        (chosenLast.id == snapEnd.locA.id
                ? snapEnd.projection.toA
                : snapEnd.projection.toB)
            .reversed
            .toList();
    final toLoc = snapEnd.projNode ?? snapEnd.pointNode;
    if (fromChosen.length >= 2) {
      paths.add(
        MyPath(
          id: 'snap-end-edge',
          locAId: chosenLast.id,
          locBId: toLoc.id,
          pathType: snapEnd.path.pathType,
          route: _interiorWaypointsRoute(fromChosen),
        ),
      );
    }
    if (snapEnd.projNode != null) {
      routeLocs.add(snapEnd.projNode!);
      paths.add(
        MyPath(
          id: 'snap-end-perp',
          locAId: snapEnd.projNode!.id,
          locBId: snapEnd.pointNode.id,
          pathType: PATH_OUTSIDE,
        ),
      );
    }
    routeLocs.add(snapEnd.pointNode);
  }

  return MyRoute(
    paths,
    routeLocs,
    routeLocs.first,
    routeLocs.last,
  );
}

bool _isBuildingHub(Location loc, Building building) {
  if (loc.kind == LOC_KIND_HUB) return true;
  return const Distance().as(
        LengthUnit.Meter,
        LatLng(loc.lat, loc.lng),
        LatLng(building.lat, building.lng),
      ) <=
      5.5;
}

/// Returns a list of adjacent locations along with the cost to reach them.
List<LocationAndDistance> getAdjacentLocations(
  Location loc,
  MyMap map, {
  Weather weather = Weather.snowy,
}) {
  final List<LocationAndDistance> adjacents = [];
  for (final MyPath path in map.paths) {
    if (path.locAId == loc.id) {
      final Location adjacent = map.locations.firstWhere(
        (element) => element.id == path.locBId,
      );
      final double dist = path.getCost(map, weather: weather);
      adjacents.add(LocationAndDistance(adjacent, dist));
    }
    if (path.locBId == loc.id) {
      final Location adjacent = map.locations.firstWhere(
        (element) => element.id == path.locAId,
      );
      final double dist = path.getCost(map, weather: weather);
      adjacents.add(LocationAndDistance(adjacent, dist));
    }
  }
  return adjacents;
}

/// Wrapper class containing a location and the distance to that location.
class LocationAndDistance {
  final Location location;
  final double distance;

  LocationAndDistance(this.location, this.distance);

  @override
  String toString() {
    return '$distance: $location';
  }
}
