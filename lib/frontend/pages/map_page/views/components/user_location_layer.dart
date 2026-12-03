part of '../map.dart';

/// Builds the accuracy halo [CircleLayer] for the user's current position.
Widget _userAccuracyLayer(UserLocation userLocation, BuildContext context) {
  final colorScheme = Theme.of(context).colorScheme;
  final clampedAccuracy = userLocation.accuracyMeters.clamp(5.0, 120.0);

  return CircleLayer(
    circles: [
      CircleMarker(
        point: userLocation.position,
        radius: clampedAccuracy,
        useRadiusInMeter: true,
        color: colorScheme.primary.withValues(alpha: 0.14),
        borderColor: colorScheme.primary.withValues(alpha: 0.35),
        borderStrokeWidth: 1.5,
      ),
    ],
  );
}

/// Builds the MD3 user location dot [MarkerLayer] wrapped in [IgnorePointer]
/// so nearby building markers remain easy to tap.
Widget _userLocationMarkerLayer(
  UserLocation userLocation,
  BuildContext context,
) {
  final colorScheme = Theme.of(context).colorScheme;

  return IgnorePointer(
    child: MarkerLayer(
      markers: [
        Marker(
          point: userLocation.position,
          width: 24,
          height: 24,
          alignment: Alignment.center,
          child: Semantics(
            label: 'Your current location',
            child: Center(
              child: Container(
                width: 18,
                height: 18,
                decoration: BoxDecoration(
                  shape: BoxShape.circle,
                  color: colorScheme.primary,
                  border: Border.all(color: colorScheme.surface, width: 2.5),
                  boxShadow: [
                    BoxShadow(
                      color: colorScheme.shadow.withValues(alpha: 0.35),
                      blurRadius: 6,
                      offset: const Offset(0, 1),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ],
    ),
  );
}
