import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_map_cancellable_tile_provider/flutter_map_cancellable_tile_provider.dart';
import 'package:flutter_map_tile_caching/flutter_map_tile_caching.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/model/models.dart';
import 'package:watmap/backend/services/location_service.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/map_page/views/path_style.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

import '../../../algorithm/algorithms.dart';

part 'components/floor_plans.dart';
part 'components/markers.dart';
part 'components/paths.dart';
part 'components/user_location_layer.dart';

/// University of Waterloo campus bounding box used for camera constraints
/// and off-campus location detection.
final LatLngBounds campusBounds = LatLngBounds(
  const LatLng(43.46331506457337, -80.52699695774027),
  const LatLng(43.4776931711855, -80.56239865789252),
);

class OSMap extends StatefulWidget {
  const OSMap({
    super.key,
    this.mapController,
    this.userLocation,
  });

  final MapController? mapController;
  final UserLocation? userLocation;

  @override
  State<OSMap> createState() => _OSMapState();
}

class _OSMapState extends State<OSMap> {
  MapController? _internalController;
  StreamSubscription<dynamic>? _cameraSub;

  MapController get _controller =>
      widget.mapController ?? (_internalController ??= MapController());

  @override
  void initState() {
    super.initState();
    final mapBloc = context.read<MapBloc>();
    if (mapBloc.state is MapInitial) {
      mapBloc.add(MapLoad());
    }
    _cameraSub = _controller.mapEventStream.listen((event) {
      if (mounted) {
        context.read<MapBloc>().add(UpdateMapCameraState(event.camera));
      }
    });
  }

  @override
  void dispose() {
    _cameraSub?.cancel();
    _internalController?.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    late FMTCTileProvider tileProvider;
    if (!kIsWeb) {
      tileProvider = FMTCTileProvider(
        stores: const {'mapStore': BrowseStoreStrategy.readUpdateCreate},
      );
    }

    final userLocation = widget.userLocation;

    return BlocListener<SettingsBloc, SettingsState>(
      listenWhen: (previous, current) => previous.weather != current.weather,
      listener: (context, state) {
        context.read<MapBloc>().add(MapRecalculateRoute(state.weather));
      },
      child: FlutterMap(
        mapController: _controller,
        options: MapOptions(
          initialCenter: const LatLng(43.4723, -80.5449),
          initialZoom: 16.0,
          maxZoom: 20.5,
          minZoom: 15.0,
          initialRotation: 23,
          cameraConstraint: CameraConstraint.containCenter(
            bounds: campusBounds,
          ),
          onTap: (_, latLng) {
            context.read<MapBloc>().add(MapSelectPoint(latLng));
          },
        ),
        children: [
          TileLayer(
            urlTemplate: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
            userAgentPackageName: 'com.jia-yx.watmap',
            maxNativeZoom: 19,
            maxZoom: 20.5,
            tileProvider:
                kIsWeb ? CancellableNetworkTileProvider() : tileProvider,
          ),
          BlocBuilder<MapBloc, MapState>(
            builder: (context, state) {
              final overlays = _floorPlanOverlays(state);
              if (overlays.isEmpty) return const SizedBox.shrink();
              return OverlayImageLayer(overlayImages: overlays);
            },
          ),
          if (userLocation != null) _userAccuracyLayer(userLocation, context),
          BlocBuilder<MapBloc, MapState>(
            builder: (context, state) {
              if (state is MapTriedFoundRoute) {
                return PolylineLayer(polylines: _paths(state, context));
              }
              return const SizedBox.shrink();
            },
          ),
          BlocBuilder<MapBloc, MapState>(
            builder: (context, state) {
              if (state is MapTriedFoundRoute) {
                final badges = _pathBadges(state, context);
                if (badges.isNotEmpty) {
                  return IgnorePointer(child: MarkerLayer(markers: badges));
                }
              }
              return const SizedBox.shrink();
            },
          ),
          BlocBuilder<MapBloc, MapState>(
            builder: (context, state) {
              final markers = _roomMarkers(state, context);
              if (markers.isNotEmpty) {
                return MarkerLayer(markers: markers);
              }
              return const SizedBox.shrink();
            },
          ),
          BlocBuilder<MapBloc, MapState>(
            builder: (context, state) {
              final markers = _buildingMarkers(state, context);
              return MarkerLayer(markers: markers);
            },
          ),
          BlocBuilder<MapBloc, MapState>(
            builder: (context, state) {
              if (state is MapTriedFoundRoute) {
                final vBadges = _verticalChangeBadges(state, context);
                if (vBadges.isNotEmpty) {
                  return MarkerLayer(markers: vBadges);
                }
              }
              return const SizedBox.shrink();
            },
          ),
          BlocBuilder<MapBloc, MapState>(
            builder: (context, state) {
              final markers = _pointEndpointMarkers(state, context);
              if (markers.isNotEmpty) {
                return MarkerLayer(markers: markers);
              }
              return const SizedBox.shrink();
            },
          ),
          if (userLocation != null)
            _userLocationMarkerLayer(userLocation, context),
        ],
      ),
    );
  }
}
