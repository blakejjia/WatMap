import 'package:flutter/foundation.dart' show immutable;

@immutable
class Location {
  final String id;
  final String name;
  final double lat;
  final double lng;
  final int floor;
  final String? buildingId;

  const Location({
    required this.id,
    required this.name,
    required this.lat,
    required this.lng,
    this.floor = 0,
    this.buildingId,
  });

  factory Location.fromJson(Map<String, dynamic> json) {
    return Location(
      id: json['id'] as String,
      name: json['name'] as String,
      lat: (json['lat'] as num).toDouble(),
      lng: (json['lng'] as num).toDouble(),
      floor: (json['floor'] as num?)?.toInt() ?? 0,
      buildingId: json['building_id'] as String?,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'name': name,
      'lat': lat,
      'lng': lng,
      'floor': floor,
      'building_id': buildingId,
    };
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is Location && runtimeType == other.runtimeType && id == other.id;

  @override
  int get hashCode => id.hashCode;

  @override
  String toString() => 'Location($name, floor: $floor, id: $id)';
}
