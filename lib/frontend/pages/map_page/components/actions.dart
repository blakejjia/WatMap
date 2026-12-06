import 'dart:math';

import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/model/models.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/map_page/components/floor_picker.dart';
import 'package:watmap/frontend/pages/map_page/components/search_sheet.dart';
import 'package:watmap/frontend/pages/map_page/views/components/route_dialog.dart';
import 'package:watmap/frontend/theme/app_theme.dart';
import '../../settings_page/settings_page.dart';

/// Visual state for the map's "My location" button.
enum LocationTrackingState { idle, locating, active }

/// Material Design 3 responsive map overlay layer:
/// - Top-left: compact floating [RouteSummaryCard] (or single-selection hint)
///   leaving the rest of the map unobstructed on both mobile and desktop.
/// - Top-right: elevated Settings button.
/// - Bottom-right: optional My Location button (hidden when off-campus)
///   stacked above the Weather Extended FAB.
class MapActions extends StatelessWidget {
  const MapActions({
    super.key,
    this.onLocatePressed,
    this.locationState = LocationTrackingState.idle,
    this.onFocusLocation,
  });

  final VoidCallback? onLocatePressed;
  final LocationTrackingState locationState;
  final void Function(LatLng target, double zoom)? onFocusLocation;

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: LayoutBuilder(
        builder: (context, constraints) {
          final isCompact = AppBreakpoints.isCompact(constraints.maxWidth);
          final edgePadding = AppBreakpoints.pageHorizontalPadding(
            constraints.maxWidth,
          );
          final routeCardMaxWidth =
              isCompact
                  ? max(200.0, min(constraints.maxWidth - 88.0, 280.0))
                  : 320.0;

          return Padding(
            padding: EdgeInsets.all(edgePadding),
            child: BlocBuilder<MapBloc, MapState>(
              builder: (context, mapState) {
                final hasRoute = mapState is MapTriedFoundRoute;
                final singleSelection =
                    mapState is MapIdeal &&
                            !hasRoute &&
                            mapState.selectedEndpoints.length == 1
                        ? mapState.selectedEndpoints.first
                        : null;

                return Stack(
                  children: [
                    // Top-left: single-selection prompt OR compact route card
                    if (singleSelection != null)
                      Align(
                        alignment: Alignment.topLeft,
                        child: ConstrainedBox(
                          constraints: BoxConstraints(
                            maxWidth: routeCardMaxWidth,
                          ),
                          child: _SelectionHintChip(
                            endpointName: singleSelection.displayName,
                            onClear: () {
                              context.read<MapBloc>().add(MapClearSelection());
                            },
                          ),
                        ),
                      ),
                    if (hasRoute)
                      Align(
                        alignment: Alignment.topLeft,
                        child: ConstrainedBox(
                          constraints: BoxConstraints(
                            maxWidth: routeCardMaxWidth,
                          ),
                          child: RouteSummaryCard(state: mapState),
                        ),
                      ),

                    // Top-right: Search & Settings utility buttons
                    Align(
                      alignment: Alignment.topRight,
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          _SearchMapButton(onFocusLocation: onFocusLocation),
                          const SizedBox(width: AppSpacing.xs),
                          const _SettingsMapButton(),
                        ],
                      ),
                    ),

                    // Center-right: Google Maps-style indoor floor picker
                    const Align(
                      alignment: Alignment.centerRight,
                      child: FloorPicker(),
                    ),

                    // Bottom-right: My Location (when on campus) + Weather FAB
                    Align(
                      alignment: Alignment.bottomRight,
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.end,
                        children: [
                          if (onLocatePressed != null) ...[
                            _LocateMeButton(
                              state: locationState,
                              onPressed: onLocatePressed!,
                            ),
                            const SizedBox(height: AppSpacing.sm),
                          ],
                          const _WeatherModeFab(),
                        ],
                      ),
                    ),
                  ],
                );
              },
            ),
          );
        },
      ),
    );
  }
}

class _LocateMeButton extends StatelessWidget {
  const _LocateMeButton({required this.state, required this.onPressed});

  final LocationTrackingState state;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final isActive = state == LocationTrackingState.active;
    final isLocating = state == LocationTrackingState.locating;

    return FloatingActionButton.small(
      heroTag: 'map_location_fab',
      tooltip: isActive ? 'Center on my location' : 'Show my location',
      backgroundColor:
          isActive
              ? colorScheme.secondaryContainer
              : colorScheme.surfaceContainerHigh,
      foregroundColor:
          isActive ? colorScheme.onSecondaryContainer : colorScheme.onSurface,
      elevation: 3,
      onPressed: isLocating ? null : onPressed,
      child:
          isLocating
              ? SizedBox(
                width: 18,
                height: 18,
                child: CircularProgressIndicator(
                  strokeWidth: 2.2,
                  color: colorScheme.primary,
                ),
              )
              : const Icon(Icons.my_location_rounded),
    );
  }
}

class _SearchMapButton extends StatelessWidget {
  const _SearchMapButton({this.onFocusLocation});

  final void Function(LatLng target, double zoom)? onFocusLocation;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final mapBloc = context.read<MapBloc>();

    return FloatingActionButton.small(
      heroTag: 'map_search_fab',
      tooltip: 'Search buildings or rooms',
      backgroundColor: colorScheme.surfaceContainerHigh,
      foregroundColor: colorScheme.onSurface,
      elevation: 3,
      onPressed: () {
        final map = mapBloc.state.map;
        if (map.buildings.isEmpty) return;
        showMapSearchSheet(
          context: context,
          map: map,
          onSelected: (endpoint, focusPoint, zoom) {
            if (endpoint is BuildingEndpoint) {
              mapBloc.add(MapSelectBuilding(endpoint.building));
            } else if (endpoint is RoomEndpoint) {
              mapBloc.add(MapSelectRoom(endpoint.building, endpoint.location));
            }
            onFocusLocation?.call(focusPoint, zoom);
          },
        );
      },
      child: const Icon(Icons.search_rounded),
    );
  }
}

class _SettingsMapButton extends StatelessWidget {
  const _SettingsMapButton();

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;

    return FloatingActionButton.small(
      heroTag: 'map_settings_fab',
      tooltip: 'Settings',
      backgroundColor: colorScheme.surfaceContainerHigh,
      foregroundColor: colorScheme.onSurface,
      elevation: 3,
      onPressed: () {
        Navigator.of(context).push(
          MaterialPageRoute(builder: (context) => const SettingsPage()),
        );
      },
      child: const Icon(Icons.settings_rounded),
    );
  }
}

class _WeatherModeFab extends StatelessWidget {
  const _WeatherModeFab();

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;

    return BlocBuilder<SettingsBloc, SettingsState>(
      builder: (context, state) {
        final isSnowy = state.weather == Weather.snowy;
        final label = isSnowy ? 'Snowy' : 'Sunny';
        final icon = isSnowy ? Icons.ac_unit_rounded : Icons.wb_sunny_rounded;

        return FloatingActionButton.extended(
          heroTag: 'map_weather_fab',
          tooltip:
              isSnowy
                  ? 'Snowy mode: prefers indoor tunnels & bridges. Tap to switch to Sunny.'
                  : 'Sunny mode: shortest path. Tap to switch to Snowy.',
          backgroundColor: colorScheme.primaryContainer,
          foregroundColor: colorScheme.onPrimaryContainer,
          elevation: 3,
          onPressed: () {
            context.read<SettingsBloc>().add(ChangeWeather(state.weather));
          },
          icon: AnimatedSwitcher(
            duration: AppMotion.standardDuration,
            switchInCurve: AppMotion.emphasizedDecelerate,
            switchOutCurve: AppMotion.emphasizedAccelerate,
            child: Icon(icon, key: ValueKey(icon)),
          ),
          label: AnimatedSwitcher(
            duration: AppMotion.standardDuration,
            child: Text(label, key: ValueKey(label)),
          ),
        );
      },
    );
  }
}

class _SelectionHintChip extends StatelessWidget {
  const _SelectionHintChip({
    required this.endpointName,
    required this.onClear,
  });

  final String endpointName;
  final VoidCallback onClear;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Material(
      elevation: 3,
      color: colorScheme.surfaceContainerHigh,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadii.full),
        side: BorderSide(color: colorScheme.outlineVariant),
      ),
      child: Padding(
        padding: const EdgeInsets.only(
          left: AppSpacing.sm,
          right: AppSpacing.xxs,
          top: AppSpacing.xxs,
          bottom: AppSpacing.xxs,
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.trip_origin_rounded, size: 16, color: colorScheme.primary),
            const SizedBox(width: AppSpacing.xxs),
            Flexible(
              child: Text(
                'From $endpointName — tap destination',
                style: textTheme.labelMedium?.copyWith(
                  color: colorScheme.onSurface,
                ),
                overflow: TextOverflow.ellipsis,
              ),
            ),
            IconButton(
              tooltip: 'Clear selection',
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.close_rounded, size: 16),
              onPressed: onClear,
            ),
          ],
        ),
      ),
    );
  }
}
