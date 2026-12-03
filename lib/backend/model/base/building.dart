import 'package:flutter/foundation.dart' show immutable;

@immutable
class Building {
  final String id;
  final String name;
  final String fullName;
  final double lat;
  final double lng;
  final int mainFloor;
  final String? description;
  final Map<String, dynamic>? otherInfo;

  const Building({
    required this.id,
    required this.name,
    required this.fullName,
    required this.lat,
    required this.lng,
    required this.mainFloor,
    this.description,
    this.otherInfo,
  });

  factory Building.fromJson(Map<String, dynamic> json) {
    final otherInfo = json['other_info'];
    return Building(
      id: json['id'] as String,
      name: json['name'] as String,
      fullName: json['full_name'] as String,
      lat: (json['lat'] as num).toDouble(),
      lng: (json['lng'] as num).toDouble(),
      mainFloor: (json['main_floor'] as num).toInt(),
      description: json['description'] as String?,
      otherInfo:
          otherInfo is Map<String, dynamic>
              ? Map<String, dynamic>.unmodifiable(otherInfo)
              : null,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'name': name,
      'full_name': fullName,
      'lat': lat,
      'lng': lng,
      'main_floor': mainFloor,
      'description': description,
      'other_info': otherInfo,
    };
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is Building && runtimeType == other.runtimeType && id == other.id;

  @override
  int get hashCode => id.hashCode;

  @override
  String toString() => 'Building($name, id: $id)';
}
