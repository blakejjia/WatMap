// ignore_for_file: constant_identifier_names
import 'package:flutter/foundation.dart' show immutable;

const String LOC_KIND_HUB = 'hub';
const String LOC_KIND_CORRIDOR = 'corridor';
const String LOC_KIND_ROOM = 'room';
const String LOC_KIND_STAIRS = 'stairs';
const String LOC_KIND_ELEVATOR = 'elevator';
const String LOC_KIND_ENTRANCE = 'entrance';
const String LOC_KIND_PORTAL = 'portal';
const String LOC_KIND_WASHROOM = 'washroom';

@immutable
class Location {
  final String id;
  final String name;
  final double lat;
  final double lng;
  final int floor;
  final String? buildingId;
  final String? kind;
  final String? roomCode;

  const Location({
    required this.id,
    required this.name,
    required this.lat,
    required this.lng,
    this.floor = 0,
    this.buildingId,
    this.kind,
    this.roomCode,
  });

  bool get isRoom => kind == LOC_KIND_ROOM || roomCode != null;

  factory Location.fromJson(Map<String, dynamic> json) {
    return Location(
      id: json['id'] as String,
      name: json['name'] as String,
      lat: (json['lat'] as num).toDouble(),
      lng: (json['lng'] as num).toDouble(),
      floor: (json['floor'] as num?)?.toInt() ?? 0,
      buildingId: json['building_id'] as String?,
      kind: json['kind'] as String?,
      roomCode: json['room_code'] as String?,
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
      if (kind != null) 'kind': kind,
      if (roomCode != null) 'room_code': roomCode,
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
