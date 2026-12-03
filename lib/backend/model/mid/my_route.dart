import '../base/location.dart';
import '../base/my_path.dart';

class MyRoute {
  final List<MyPath> paths;
  final List<Location> locations;
  final Location start;
  final Location end;

  const MyRoute(this.paths, this.locations, this.start, this.end);

  bool get isNotEmpty => paths.isNotEmpty;
}
