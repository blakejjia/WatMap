import 'package:watmap/backend/model/models.dart';
import 'package:watmap/frontend/algorithm/algorithms.dart';

extension StringPath on MyPath {
  /// the name will be the last of this list
  /// use for bold text
  List<String> toListString(
    MyMap map, {
    Location? locB,
    Map<String, Location>? locationLookup,
  }) {
    final List<String> output = [];
    final Location pointB =
        locB ??
        locationLookup?[locBId] ??
        map.locations.firstWhere((element) => element.id == locBId);
    final String baseName =
        pointB.buildingId != null ? pointB.name.split('-')[0] : pointB.name;
    final String locBName =
        pointB.roomCode != null && pointB.roomCode!.isNotEmpty
            ? '$baseName ${pointB.roomCode}'
            : baseName;
    switch (pathType) {
      case PATH_STAIRS:
        output.add("climb to");
        output.add("$locBName (floor ${pointB.floor})");
        break;
      case PATH_ELEVATOR:
        output.add("Take elevator to");
        output.add("$locBName (floor ${pointB.floor})");
        break;
      case PATH_BRIDGE:
        output.add("Take bridge to");
        output.add(locBName);
        break;
      case PATH_TUNNEL:
        output.add("Take tunnel to");
        output.add(locBName);
        break;
      case PATH_OUTSIDE:
        output.add("Walk outside to");
        output.add(locBName);
        break;
      case PATH_INSIDE:
        output.add("Go straight through to");
        output.add(locBName);
        break;
      case PATH_BRIEFLY_OUTSIDE:
        output.add("Go briefly outside to");
        output.add(locBName);
        break;
      default:
        output.add("Unknown path type");
        break;
    }
    return output;
  }

  String toLocAString(MyMap map, {Map<String, Location>? locationLookup}) {
    final Location pointA =
        locationLookup?[locAId] ??
        map.locations.firstWhere((element) => element.id == locAId);
    return pointA.toReadableString();
  }

  String toLocBString(MyMap map, {Map<String, Location>? locationLookup}) {
    final Location pointB =
        locationLookup?[locBId] ??
        map.locations.firstWhere((element) => element.id == locBId);
    return pointB.toReadableString();
  }
}

extension StringRoute on MyRoute {
  String toTimeString(MyMap map) {
    final time = getTime(map);
    final distance = getMeter(map);
    return "Time: ${Duration(seconds: time.round()).inMinutes} minutes, ${distance.round()} meters";
  }
}

extension StringLocation on Location {
  String toReadableString() {
    if (buildingId == null) {
      return name;
    }
    final baseName = name.split('-')[0];
    if (roomCode != null && roomCode!.isNotEmpty) {
      return '$baseName $roomCode (floor $floor)';
    }
    return "$baseName(floor $floor)";
  }
}