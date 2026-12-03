import '../base/building.dart';
import '../base/location.dart';
import '../base/my_path.dart';

class MyMap {
  /// In-memory campus map data loaded from bundled static assets.
  final List<Building> buildings;
  final List<Location> locations;
  final List<MyPath> paths;

  const MyMap(this.buildings, this.locations, this.paths);
}
