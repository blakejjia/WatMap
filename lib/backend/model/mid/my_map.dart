import '../base/building.dart';
import '../base/floor_plan.dart';
import '../base/location.dart';
import '../base/my_path.dart';

class MyMap {
  /// In-memory campus map data loaded from bundled static assets.
  final List<Building> buildings;
  final List<Location> locations;
  final List<MyPath> paths;
  final List<FloorPlan> floorPlans;

  const MyMap(
    this.buildings,
    this.locations,
    this.paths, [
    this.floorPlans = const [],
  ]);

  /// Floor plans for [buildingId] sorted descending by floor number (highest first).
  List<FloorPlan> floorPlansForBuilding(String buildingId) {
    final list =
        floorPlans.where((fp) => fp.buildingId == buildingId).toList()
          ..sort((a, b) => b.floor.compareTo(a.floor));
    return list;
  }

  /// Returns the floor plan for [buildingId] on [floor], if calibrated.
  FloorPlan? floorPlanFor(String buildingId, int floor) {
    for (final fp in floorPlans) {
      if (fp.buildingId == buildingId && fp.floor == floor) {
        return fp;
      }
    }
    return null;
  }

  /// Building IDs that have at least one calibrated indoor floor plan.
  Set<String> get buildingsWithFloorPlans => {
    for (final fp in floorPlans) fp.buildingId,
  };
}
