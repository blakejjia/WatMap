import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter_map/flutter_map.dart';
import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/services/location_service.dart';
import 'package:watmap/frontend/pages/map_page/views/map.dart';
import 'package:watmap/main.dart';

import 'components/actions.dart';

class WatMapPage extends StatefulWidget {
  const WatMapPage({super.key, this.locationService});

  /// Optional override for testing; defaults to [getIt<LocationService>()].
  final LocationService? locationService;

  @override
  State<WatMapPage> createState() => _WatMapPageState();
}

class _WatMapPageState extends State<WatMapPage> with WidgetsBindingObserver {
  final MapController _mapController = MapController();
  StreamSubscription<UserLocation>? _locationSub;
  UserLocation? _userLocation;
  LocationTrackingState _locationState = LocationTrackingState.idle;
  bool _trackingEnabled = false;
  bool _isOutsideCampus = false;

  LocationService get _locationService =>
      widget.locationService ?? getIt<LocationService>();

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _checkExistingLocationSilently();
  }

  /// If the user has already granted location permission, check their position
  /// without prompting so off-campus users do not see the "Locate me" button.
  Future<void> _checkExistingLocationSilently() async {
    if (!await _locationService.hasPermission()) return;
    final location = await _locationService.getCurrentLocation();
    if (!mounted || location == null) return;

    if (campusBounds.contains(location.position)) {
      _trackingEnabled = true;
      _startLocationStream();
      setState(() {
        _isOutsideCampus = false;
        _userLocation = location;
        _locationState = LocationTrackingState.active;
      });
    } else {
      setState(() {
        _isOutsideCampus = true;
        _userLocation = null;
        _locationState = LocationTrackingState.idle;
      });
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (!_trackingEnabled) return;
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.inactive) {
      _stopLocationStream();
    } else if (state == AppLifecycleState.resumed) {
      _startLocationStream();
    }
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    _stopLocationStream();
    _mapController.dispose();
    super.dispose();
  }

  void _startLocationStream() {
    if (_locationSub != null) return;
    _locationSub = _locationService
        .positionStream(distanceFilter: 5)
        .listen(
          (loc) {
            if (!mounted) return;
            final inCampus = campusBounds.contains(loc.position);
            setState(() {
              _isOutsideCampus = !inCampus;
              _userLocation = inCampus ? loc : null;
              _locationState =
                  inCampus
                      ? LocationTrackingState.active
                      : LocationTrackingState.idle;
            });
          },
          onError: (_) {
            // Keep last known position on transient indoor GPS drops.
          },
        );
  }

  void _stopLocationStream() {
    _locationSub?.cancel();
    _locationSub = null;
  }

  Future<void> _handleLocatePressed() async {
    if (_locationState == LocationTrackingState.locating) return;

    setState(() {
      _locationState = LocationTrackingState.locating;
    });

    final permission = await _locationService.checkAndRequestPermission();
    if (!mounted) return;

    switch (permission) {
      case LocationPermissionStatus.serviceDisabled:
        setState(() => _locationState = LocationTrackingState.idle);
        _showSnackBar(
          'Location services are turned off.',
          actionLabel: kIsWeb ? null : 'Settings',
          onAction: kIsWeb ? null : _locationService.openLocationSettings,
        );
        return;
      case LocationPermissionStatus.denied:
        setState(() => _locationState = LocationTrackingState.idle);
        _showSnackBar(
          'Location permission is needed to show your position on the map.',
        );
        return;
      case LocationPermissionStatus.deniedForever:
        setState(() => _locationState = LocationTrackingState.idle);
        _showSnackBar(
          'Location permission is permanently denied.',
          actionLabel: kIsWeb ? null : 'Open settings',
          onAction: kIsWeb ? null : _locationService.openAppSettings,
        );
        return;
      case LocationPermissionStatus.granted:
        break;
    }

    final location = await _locationService.getCurrentLocation();
    if (!mounted) return;

    if (location == null) {
      setState(() {
        _locationState =
            _userLocation != null
                ? LocationTrackingState.active
                : LocationTrackingState.idle;
      });
      _showSnackBar(
        'Unable to determine your location right now. Indoor GPS signal may be weak.',
      );
      return;
    }

    if (!campusBounds.contains(location.position)) {
      _trackingEnabled = false;
      _stopLocationStream();
      setState(() {
        _isOutsideCampus = true;
        _userLocation = null;
        _locationState = LocationTrackingState.idle;
      });
      _showSnackBar(
        "You're currently outside the University of Waterloo campus.",
      );
      return;
    }

    _trackingEnabled = true;
    _startLocationStream();

    setState(() {
      _isOutsideCampus = false;
      _userLocation = location;
      _locationState = LocationTrackingState.active;
    });

    final targetZoom = max(_mapController.camera.zoom, 17.0);
    _mapController.move(location.position, targetZoom);
  }

  void _showSnackBar(
    String message, {
    String? actionLabel,
    VoidCallback? onAction,
  }) {
    final messenger = ScaffoldMessenger.of(context);
    messenger.hideCurrentSnackBar();
    messenger.showSnackBar(
      SnackBar(
        content: Text(message),
        action:
            actionLabel != null && onAction != null
                ? SnackBarAction(label: actionLabel, onPressed: onAction)
                : null,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: Stack(
        children: [
          OSMap(
            mapController: _mapController,
            userLocation: _userLocation,
          ),
          MapActions(
            onLocatePressed: _isOutsideCampus ? null : _handleLocatePressed,
            locationState: _locationState,
            onFocusLocation: (target, zoom) {
              _mapController.move(target, zoom);
            },
          ),
        ],
      ),
    );
  }
}
