part of 'algorithms.dart';

Future<MyRoute?> findRoute(
  MyMap map,
  Building start,
  Building end, {
  Weather weather = Weather.snowy,
}) async {
  // Real start from the main floor of each building
  final Location? locationA = _getLocationFromBuilding(start, map);
  final Location? locationB = _getLocationFromBuilding(end, map);
  if (locationA == null || locationB == null) {
    return null;
  }

  // Here we find the path
  final List<Location> locations = aStar(
    locationA,
    locationB,
    map,
    weather: weather,
  );
  final List<MyPath> paths = [];
  for (int i = 0; i < locations.length - 1; i++) {
    final Location locA = locations[i];
    final Location locB = locations[i + 1];
    paths.add(createMyPath(locA, locB, map));
  }

  // Check if the first or last path is a "STAIR" and remove it if so
  if (paths.isNotEmpty && paths.first.pathType == PATH_STAIRS) {
    paths.removeAt(0);
  }
  if (paths.isNotEmpty && paths.last.pathType == PATH_STAIRS) {
    paths.removeLast();
  }

  // Return route
  return MyRoute(paths, locations, locationA, locationB);
}

List<Location> aStar(
  Location loc1,
  Location loc2,
  MyMap map, {
  Weather weather = Weather.snowy,
}) {
  final Map<Location, double> distTable = {};
  final Map<Location, Location?> previous = {};
  for (final Location loc in map.locations) {
    distTable[loc] = double.infinity;
    previous[loc] = null;
  }
  distTable[loc1] = 0.0;

  double heuristic(Location a, Location b) {
    // Manhattan distance as the heuristic function
    return (a.lat - b.lat).abs() + (a.lng - b.lng).abs();
  }

  final PriorityQueue<Location> queue = PriorityQueue<Location>(
    (a, b) => (distTable[a]! + heuristic(a, loc2)).compareTo(
      distTable[b]! + heuristic(b, loc2),
    ),
  );

  queue.add(loc1);

  while (queue.isNotEmpty) {
    final Location cur = queue.removeFirst();

    if (cur == loc2) break;

    for (final LocationAndDistance next in getAdjacentLocations(
      cur,
      map,
      weather: weather,
    )) {
      final double altDist = distTable[cur]! + next.distance;
      if (altDist < distTable[next.location]!) {
        distTable[next.location] = altDist;
        previous[next.location] = cur;

        if (queue.contains(next.location)) {
          queue.remove(next.location);
        }
        queue.add(next.location);
      }
    }
  }

  if (distTable[loc2] == double.infinity) return [];

  final List<Location> path = [];
  for (Location? at = loc2; at != null; at = previous[at]) {
    path.add(at);
  }
  return path.reversed.toList();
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

Location? _getLocationFromBuilding(Building building, MyMap map) {
  for (final element in map.locations) {
    if (element.buildingId == building.id &&
        element.floor == building.mainFloor) {
      return element;
    }
  }
  for (final element in map.locations) {
    if (element.buildingId == building.id) {
      return element;
    }
  }
  return null;
}
