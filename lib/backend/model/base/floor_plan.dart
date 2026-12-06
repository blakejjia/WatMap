import 'dart:math' as math;

import 'package:flutter/foundation.dart' show immutable;
import 'package:flutter_map/flutter_map.dart' show LatLngBounds;
import 'package:latlong2/latlong.dart';

/// Georeferenced indoor floor plan metadata aligned to OSM coordinates via a
/// 3-corner affine transformation matching `RotatedOverlayImage`.
@immutable
class FloorPlan {
  final String id;
  final String buildingId;
  final String buildingName;
  final int floor;
  final String floorLabel;
  final String imageAsset;
  final int imageWidth;
  final int imageHeight;
  final LatLng topLeft;
  final LatLng bottomLeft;
  final LatLng bottomRight;
  final double north;
  final double south;
  final double east;
  final double west;

  const FloorPlan({
    required this.id,
    required this.buildingId,
    required this.buildingName,
    required this.floor,
    required this.floorLabel,
    required this.imageAsset,
    required this.imageWidth,
    required this.imageHeight,
    required this.topLeft,
    required this.bottomLeft,
    required this.bottomRight,
    required this.north,
    required this.south,
    required this.east,
    required this.west,
  });

  /// Derived top-right corner completing the affine parallelogram.
  LatLng get topRight => LatLng(
    topLeft.latitude - bottomLeft.latitude + bottomRight.latitude,
    topLeft.longitude - bottomLeft.longitude + bottomRight.longitude,
  );

  LatLng get center => LatLng((north + south) / 2.0, (east + west) / 2.0);

  LatLngBounds get latLngBounds =>
      LatLngBounds(LatLng(south, west), LatLng(north, east));

  /// Converts image pixel coordinates `(x, y)` into geographic [LatLng].
  LatLng pixelToLatLng(double x, double y) {
    final s = imageWidth > 0 ? x / imageWidth : 0.0;
    final t = imageHeight > 0 ? y / imageHeight : 0.0;
    final lat =
        topLeft.latitude +
        s * (bottomRight.latitude - bottomLeft.latitude) +
        t * (bottomLeft.latitude - topLeft.latitude);
    final lng =
        topLeft.longitude +
        s * (bottomRight.longitude - bottomLeft.longitude) +
        t * (bottomLeft.longitude - topLeft.longitude);
    return LatLng(lat, lng);
  }

  /// Whether [point] falls inside this floor plan's bounding box (with optional margin).
  bool containsPoint(LatLng point, {double paddingDeg = 0.00012}) {
    return point.latitude >= south - paddingDeg &&
        point.latitude <= north + paddingDeg &&
        point.longitude >= west - paddingDeg &&
        point.longitude <= east + paddingDeg;
  }

  /// Whether this floor plan intersects the visible map [viewBounds].
  bool intersectsBounds(LatLngBounds viewBounds) {
    return !(east < viewBounds.west ||
        west > viewBounds.east ||
        north < viewBounds.south ||
        south > viewBounds.north);
  }

  factory FloorPlan.fromJson(Map<String, dynamic> json) {
    final corners = json['corners'] as Map<String, dynamic>;
    final tl = corners['top_left'] as List<dynamic>;
    final bl = corners['bottom_left'] as List<dynamic>;
    final br = corners['bottom_right'] as List<dynamic>;

    final topLeft = LatLng(
      (tl[0] as num).toDouble(),
      (tl[1] as num).toDouble(),
    );
    final bottomLeft = LatLng(
      (bl[0] as num).toDouble(),
      (bl[1] as num).toDouble(),
    );
    final bottomRight = LatLng(
      (br[0] as num).toDouble(),
      (br[1] as num).toDouble(),
    );

    final topRightLat =
        topLeft.latitude - bottomLeft.latitude + bottomRight.latitude;
    final topRightLng =
        topLeft.longitude - bottomLeft.longitude + bottomRight.longitude;

    final bounds = json['bounds'] as Map<String, dynamic>?;
    final north =
        bounds != null
            ? (bounds['north'] as num).toDouble()
            : [
              topLeft.latitude,
              bottomLeft.latitude,
              bottomRight.latitude,
              topRightLat,
            ].reduce(math.max);
    final south =
        bounds != null
            ? (bounds['south'] as num).toDouble()
            : [
              topLeft.latitude,
              bottomLeft.latitude,
              bottomRight.latitude,
              topRightLat,
            ].reduce(math.min);
    final east =
        bounds != null
            ? (bounds['east'] as num).toDouble()
            : [
              topLeft.longitude,
              bottomLeft.longitude,
              bottomRight.longitude,
              topRightLng,
            ].reduce(math.max);
    final west =
        bounds != null
            ? (bounds['west'] as num).toDouble()
            : [
              topLeft.longitude,
              bottomLeft.longitude,
              bottomRight.longitude,
              topRightLng,
            ].reduce(math.min);

    return FloorPlan(
      id: json['id'] as String,
      buildingId: json['building_id'] as String,
      buildingName: json['building_name'] as String,
      floor: (json['floor'] as num).toInt(),
      floorLabel: json['floor_label'] as String,
      imageAsset: json['image_asset'] as String,
      imageWidth: (json['image_width'] as num).toInt(),
      imageHeight: (json['image_height'] as num).toInt(),
      topLeft: topLeft,
      bottomLeft: bottomLeft,
      bottomRight: bottomRight,
      north: north,
      south: south,
      east: east,
      west: west,
    );
  }

  Map<String, dynamic> toJson() {
    return {
      'id': id,
      'building_id': buildingId,
      'building_name': buildingName,
      'floor': floor,
      'floor_label': floorLabel,
      'image_asset': imageAsset,
      'image_width': imageWidth,
      'image_height': imageHeight,
      'corners': {
        'top_left': [topLeft.latitude, topLeft.longitude],
        'bottom_left': [bottomLeft.latitude, bottomLeft.longitude],
        'bottom_right': [bottomRight.latitude, bottomRight.longitude],
      },
      'bounds': {
        'north': north,
        'south': south,
        'east': east,
        'west': west,
      },
    };
  }

  @override
  bool operator ==(Object other) =>
      identical(this, other) ||
      other is FloorPlan && runtimeType == other.runtimeType && id == other.id;

  @override
  int get hashCode => id.hashCode;

  @override
  String toString() => 'FloorPlan($buildingName $floorLabel, id: $id)';
}
