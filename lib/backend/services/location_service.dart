import 'dart:async';

import 'package:geolocator/geolocator.dart';
import 'package:latlong2/latlong.dart';

/// Immutable snapshot of the user's geographic position and horizontal accuracy.
class UserLocation {
  const UserLocation({
    required this.position,
    required this.accuracyMeters,
  });

  final LatLng position;
  final double accuracyMeters;
}

/// Result of checking and requesting location permission.
enum LocationPermissionStatus {
  granted,
  denied,
  deniedForever,
  serviceDisabled,
}

/// Cross-platform wrapper around [Geolocator] for Android, iOS, and Web.
class LocationService {
  const LocationService();

  /// Returns true if location services are enabled and permission is already
  /// granted, without triggering a permission prompt.
  Future<bool> hasPermission() async {
    final serviceEnabled = await Geolocator.isLocationServiceEnabled();
    if (!serviceEnabled) return false;
    final permission = await Geolocator.checkPermission();
    return permission == LocationPermission.always ||
        permission == LocationPermission.whileInUse;
  }

  /// Checks whether location services are enabled and requests foreground
  /// permission if not yet granted.
  Future<LocationPermissionStatus> checkAndRequestPermission() async {
    final serviceEnabled = await Geolocator.isLocationServiceEnabled();
    if (!serviceEnabled) {
      return LocationPermissionStatus.serviceDisabled;
    }

    var permission = await Geolocator.checkPermission();
    if (permission == LocationPermission.denied) {
      permission = await Geolocator.requestPermission();
    }

    return switch (permission) {
      LocationPermission.always ||
      LocationPermission.whileInUse => LocationPermissionStatus.granted,
      LocationPermission.deniedForever =>
        LocationPermissionStatus.deniedForever,
      LocationPermission.denied ||
      LocationPermission.unableToDetermine => LocationPermissionStatus.denied,
    };
  }

  /// Fetches a single high-accuracy position snapshot.
  Future<UserLocation?> getCurrentLocation({
    Duration timeLimit = const Duration(seconds: 10),
  }) async {
    try {
      final pos = await Geolocator.getCurrentPosition(
        locationSettings: LocationSettings(
          accuracy: LocationAccuracy.high,
          timeLimit: timeLimit,
        ),
      );
      return _toUserLocation(pos);
    } catch (_) {
      return null;
    }
  }

  /// Streams continuous foreground location updates filtered by [distanceFilter] meters.
  Stream<UserLocation> positionStream({int distanceFilter = 5}) {
    return Geolocator.getPositionStream(
      locationSettings: LocationSettings(
        accuracy: LocationAccuracy.high,
        distanceFilter: distanceFilter,
      ),
    ).map(_toUserLocation);
  }

  Future<bool> openAppSettings() => Geolocator.openAppSettings();

  Future<bool> openLocationSettings() => Geolocator.openLocationSettings();

  static UserLocation _toUserLocation(Position pos) {
    return UserLocation(
      position: LatLng(pos.latitude, pos.longitude),
      accuracyMeters: pos.accuracy,
    );
  }
}
