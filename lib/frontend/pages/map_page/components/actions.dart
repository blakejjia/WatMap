import 'package:material_ui/material_ui.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/map_page/views/components/route_dialog.dart';
import 'package:watmap/frontend/theme/app_theme.dart';
import '../../settings_page/settings_page.dart';

/// Material Design 3 responsive map overlay layer:
/// - Top-right: elevated Settings action button inside [SafeArea].
/// - Top-left (Medium+): docked floating [RouteSummaryCard] (Supporting Pane).
/// - Bottom (Compact): Weather Extended FAB stacked cleanly above [RouteSummaryCard]
///   so controls never collide.
class MapActions extends StatelessWidget {
  const MapActions({super.key});

  @override
  Widget build(BuildContext context) {
    return SafeArea(
      child: LayoutBuilder(
        builder: (context, constraints) {
          final isCompact = AppBreakpoints.isCompact(constraints.maxWidth);
          final edgePadding = AppBreakpoints.pageHorizontalPadding(
            constraints.maxWidth,
          );

          return Padding(
            padding: EdgeInsets.all(edgePadding),
            child: BlocBuilder<MapBloc, MapState>(
              builder: (context, mapState) {
                final hasRoute = mapState is MapTriedFoundRoute;
                final singleSelection =
                    mapState is MapIdeal &&
                            !hasRoute &&
                            mapState.selectedBuildings.length == 1
                        ? mapState.selectedBuildings.first
                        : null;

                return Stack(
                  children: [
                    // Top-left: single-selection prompt OR docked route panel on Medium+
                    if (singleSelection != null)
                      Align(
                        alignment: Alignment.topLeft,
                        child: _SelectionHintChip(
                          buildingName: singleSelection.name,
                          onClear: () {
                            context.read<MapBloc>().add(MapClearSelection());
                          },
                        ),
                      ),
                    if (hasRoute && !isCompact)
                      Align(
                        alignment: Alignment.topLeft,
                        child: ConstrainedBox(
                          constraints: const BoxConstraints(
                            maxWidth: AppBreakpoints.sidePaneMaxWidth,
                          ),
                          child: RouteSummaryCard(
                            state: mapState,
                            isCompact: false,
                          ),
                        ),
                      ),

                    // Top-right: Settings utility button
                    const Align(
                      alignment: Alignment.topRight,
                      child: _SettingsMapButton(),
                    ),

                    // Bottom: Weather FAB (+ RouteSummaryCard on Compact)
                    Align(
                      alignment: Alignment.bottomCenter,
                      child: Column(
                        mainAxisSize: MainAxisSize.min,
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          const Align(
                            alignment: Alignment.centerRight,
                            child: _WeatherModeFab(),
                          ),
                          if (hasRoute && isCompact) ...[
                            const SizedBox(height: AppSpacing.md),
                            RouteSummaryCard(
                              state: mapState,
                              isCompact: true,
                            ),
                          ],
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
    required this.buildingName,
    required this.onClear,
  });

  final String buildingName;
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
          left: AppSpacing.md,
          right: AppSpacing.xxs,
          top: AppSpacing.xxs,
          bottom: AppSpacing.xxs,
        ),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(Icons.trip_origin_rounded, size: 18, color: colorScheme.primary),
            const SizedBox(width: AppSpacing.xs),
            Text(
              'From $buildingName — tap a destination',
              style: textTheme.labelLarge?.copyWith(
                color: colorScheme.onSurface,
              ),
            ),
            IconButton(
              tooltip: 'Clear selection',
              visualDensity: VisualDensity.compact,
              icon: const Icon(Icons.close_rounded, size: 18),
              onPressed: onClear,
            ),
          ],
        ),
      ),
    );
  }
}
