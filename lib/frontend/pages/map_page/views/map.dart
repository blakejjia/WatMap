import 'dart:async';
import 'dart:math';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_map/flutter_map.dart';
import 'package:flutter_map_cancellable_tile_provider/flutter_map_cancellable_tile_provider.dart';
import 'package:flutter_map_tile_caching/flutter_map_tile_caching.dart';
import 'package:latlong2/latlong.dart';
import 'package:watmap/backend/model/models.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/map_page/views/format_string.dart';

import '../../../algorithm/algorithms.dart';
import '../route_page/route_page.dart';

part 'components/markers.dart';
part 'components/paths.dart';
part 'components/route_dialog.dart';

class OSMap extends StatefulWidget {
  const OSMap({super.key});

  @override
  State<OSMap> createState() => _OSMapState();
}

class _OSMapState extends State<OSMap> {
  final MapController controller = MapController();
  StreamSubscription<dynamic>? _cameraSub;

  @override
  void initState() {
    super.initState();
    final mapBloc = context.read<MapBloc>();
    if (mapBloc.state is MapInitial) {
      mapBloc.add(MapLoad());
    }
    _cameraSub = controller.mapEventStream.listen((event) {
      if (mounted) {
        context.read<MapBloc>().add(UpdateMapCameraState(event.camera));
      }
    });
  }

  @override
  void dispose() {
    _cameraSub?.cancel();
    controller.dispose();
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

    return BlocListener<SettingsBloc, SettingsState>(
      listenWhen: (previous, current) => previous.weather != current.weather,
      listener: (context, state) {
        context.read<MapBloc>().add(MapRecalculateRoute(state.weather));
      },
      child: Stack(
        children: [
          FlutterMap(
            mapController: controller,
            options: MapOptions(
              initialCenter: const LatLng(43.4723, -80.5449),
              initialZoom: 16.0,
              maxZoom: 18.0,
              minZoom: 15.0,
              initialRotation: 23,
              cameraConstraint: CameraConstraint.containCenter(
                bounds: LatLngBounds(
                  const LatLng(43.46331506457337, -80.52699695774027),
                  const LatLng(43.4776931711855, -80.56239865789252),
                ),
              ),
            ),
            children: [
              TileLayer(
                urlTemplate: "https://tile.openstreetmap.org/{z}/{x}/{y}.png",
                userAgentPackageName: 'com.jia-yx.watmap',
                tileProvider:
                    kIsWeb ? CancellableNetworkTileProvider() : tileProvider,
              ),
              BlocBuilder<MapBloc, MapState>(
                builder: (context, state) {
                  if (state is MapTriedFoundRoute) {
                    return PolylineLayer(polylines: _paths(state, context));
                  }
                  return const SizedBox();
                },
              ),
              BlocBuilder<MapBloc, MapState>(
                builder: (context, state) {
                  final markers = _buildingMarkers(state, context);
                  return MarkerLayer(markers: markers);
                },
              ),
            ],
          ),
          BlocBuilder<MapBloc, MapState>(
            builder: (context, state) {
              if (state is MapTriedFoundRoute) {
                return dialogBox(state, context);
              }
              return const SizedBox();
            },
          ),
        ],
      ),
    );
  }
}
