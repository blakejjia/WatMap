// ignore_for_file: constant_identifier_names
import 'package:flutter/foundation.dart' show immutable;

const String PATH_OUTSIDE = "OUTSIDE";
const String PATH_INSIDE = "INSIDE";
const String PATH_STAIRS = "STAIRS";
const String PATH_ELEVATOR = "ELEVATOR";
const String PATH_TUNNEL = "TUNNEL";
const String PATH_BRIDGE = "BRIDGE";
const String PATH_BRIEFLY_OUTSIDE = "BRIEFLY_OUTSIDE";

@immutable
class MyPath {
  final String id;
  final String locAId;
  final String locBId;
  final String pathType;
  final String? buildingId;
  final Map<String, dynamic>? route;

  const MyPath({
    required this.id,
    required this.locAId,
    required this.locBId,
    required this.pathType,
    this.buildingId,
    this.route,
  });

  factory MyPath.fromJson(Map<String, dynamic> json) {
    final route = json['route'];
    return MyPath(
      id: json['id'] as String,
      locAId: json['loc_a_id'] as String,
      locBId: json['loc_b_id'] as String,
      pathType: json['path_type'] as String,
      buildingId: json['building_id'] as String?,
      route: route is Map<String, dynamic> ? route : null,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'loc_a_id': locAId,
      'loc_b_id': locBId,
      'path_type': pathType,
      'building_id': buildingId,
      'route': route,
    };
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is MyPath && runtimeType == other.runtimeType && id == other.id;

  @override
  int get hashCode => id.hashCode;

  @override
  String toString() => 'MyPath($pathType: $locAId -> $locBId)';
}
