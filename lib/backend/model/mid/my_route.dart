import '../base/location.dart';
import '../base/my_path.dart';
import 'my_map.dart';

class MyRoute {
  final List<MyPath> paths;
  final List<Location> locations;
  final Location start;
  final Location end;

  const MyRoute(this.paths, this.locations, this.start, this.end);

  bool get isNotEmpty => paths.isNotEmpty;

  /// Builds a lookup table merging persistent [map.locations] and any virtual
  /// snapped endpoints present in [locations].
  Map<String, Location> buildLocationLookup(MyMap map) {
    return {
      for (final loc in map.locations) loc.id: loc,
      for (final loc in locations) loc.id: loc,
    };
  }
}
