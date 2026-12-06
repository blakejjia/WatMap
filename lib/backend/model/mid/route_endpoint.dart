import 'package:latlong2/latlong.dart';

import '../base/building.dart';
import '../base/location.dart';

/// Represents a selectable routing endpoint on the campus map: a
/// [BuildingEndpoint], an indoor [RoomEndpoint], or an arbitrary
/// [PointEndpoint] (map tap or GPS position).
sealed class RouteEndpoint {
  const RouteEndpoint();

  String get displayName;
  LatLng get position;
}

final class BuildingEndpoint extends RouteEndpoint {
  final Building building;

  const BuildingEndpoint(this.building);

  @override
  String get displayName => building.name;

  @override
  LatLng get position => LatLng(building.lat, building.lng);

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is BuildingEndpoint && other.building.id == building.id;

  @override
  int get hashCode => building.id.hashCode;
}

final class RoomEndpoint extends RouteEndpoint {
  final Building building;
  final Location location;

  const RoomEndpoint(this.building, this.location);

  int get floor => location.floor;

  @override
  String get displayName {
    final rc = location.roomCode;
    if (rc != null && rc.isNotEmpty) {
      return '${building.name} $rc';
    }
    return location.name;
  }

  @override
  LatLng get position => LatLng(location.lat, location.lng);

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is RoomEndpoint && other.location.id == location.id;

  @override
  int get hashCode => location.id.hashCode;
}

final class PointEndpoint extends RouteEndpoint {
  @override
  final LatLng position;
  final String label;
  final bool isUserLocation;

  const PointEndpoint(
    this.position, {
    this.label = 'Selected Point',
    this.isUserLocation = false,
  });

  @override
  String get displayName => label;

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is PointEndpoint &&
          other.position.latitude == position.latitude &&
          other.position.longitude == position.longitude &&
          other.label == label &&
          other.isUserLocation == isUserLocation;

  @override
  int get hashCode => Object.hash(
        position.latitude,
        position.longitude,
        label,
        isUserLocation,
      );
}
