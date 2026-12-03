import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:material_ui/material_ui.dart';
import 'package:watmap/frontend/algorithm/algorithms.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/pages/map_page/views/path_style.dart';
import 'package:watmap/frontend/pages/settings_page/pages/report_route/report_route_page.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

/// Compact Material Design 3 top-left route card that displays all route steps
/// with matching path-type icons while keeping the map unobstructed.
class RouteSummaryCard extends StatelessWidget {
  const RouteSummaryCard({
    super.key,
    required this.state,
  });

  final MapTriedFoundRoute state;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    if (!state.isFound) {
      return _buildNotFoundCard(context, colorScheme, textTheme);
    }

    final steps = formatRouteSteps(state);
    final minutes = Duration(
      seconds: state.route.getTime(state.map).round(),
    ).inMinutes;
    final meters = state.route.getMeter(state.map).round();

    return Card(
      elevation: 3,
      color: colorScheme.surfaceContainerHigh.withValues(alpha: 0.96),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadii.medium),
        side: BorderSide(color: colorScheme.outlineVariant),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.sm,
          AppSpacing.xs,
          AppSpacing.xs,
          AppSpacing.sm,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  Icons.route_rounded,
                  color: colorScheme.primary,
                  size: 16,
                ),
                const SizedBox(width: AppSpacing.xxs),
                Expanded(
                  child: Text(
                    state.selectedEndpoints.length == 2
                        ? '${state.selectedEndpoints[0].displayName} → ${state.selectedEndpoints[1].displayName}'
                        : '${state.route.start.name} → ${state.route.end.name}',
                    style: textTheme.titleSmall?.copyWith(
                      color: colorScheme.onSurface,
                      fontWeight: FontWeight.w700,
                    ),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                IconButton(
                  tooltip: 'Clear route',
                  visualDensity: VisualDensity.compact,
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints(
                    minWidth: 32,
                    minHeight: 32,
                  ),
                  iconSize: 18,
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () {
                    context.read<MapBloc>().add(MapClearSelection());
                  },
                ),
              ],
            ),
            Text(
              '$minutes min · $meters m',
              style: textTheme.labelMedium?.copyWith(
                color: colorScheme.primary,
                fontWeight: FontWeight.w600,
              ),
            ),
            if (steps.isNotEmpty) ...[
              const SizedBox(height: AppSpacing.xs),
              const Divider(height: 1),
              const SizedBox(height: AppSpacing.xs),
              ConstrainedBox(
                constraints: const BoxConstraints(maxHeight: 220),
                child: SingleChildScrollView(
                  child: Column(
                    mainAxisSize: MainAxisSize.min,
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      for (int s = 0; s < steps.length; s++)
                        Padding(
                          padding: EdgeInsets.only(
                            bottom:
                                s == steps.length - 1 ? 0 : AppSpacing.xxs,
                          ),
                          child: _RouteStepRow(step: steps[s]),
                        ),
                    ],
                  ),
                ),
              ),
            ],
          ],
        ),
      ),
    );
  }

  Widget _buildNotFoundCard(
    BuildContext context,
    ColorScheme colorScheme,
    TextTheme textTheme,
  ) {
    return Card(
      elevation: 3,
      color: colorScheme.errorContainer,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadii.medium),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.sm,
          AppSpacing.xs,
          AppSpacing.xs,
          AppSpacing.sm,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  Icons.wrong_location_outlined,
                  size: 16,
                  color: colorScheme.onErrorContainer,
                ),
                const SizedBox(width: AppSpacing.xxs),
                Expanded(
                  child: Text(
                    'Route not found',
                    style: textTheme.titleSmall?.copyWith(
                      color: colorScheme.onErrorContainer,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Dismiss',
                  visualDensity: VisualDensity.compact,
                  padding: EdgeInsets.zero,
                  constraints: const BoxConstraints(
                    minWidth: 32,
                    minHeight: 32,
                  ),
                  iconSize: 18,
                  color: colorScheme.onErrorContainer,
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () {
                    context.read<MapBloc>().add(MapClearSelection());
                  },
                ),
              ],
            ),
            Text(
              'Know a path for this route?',
              style: textTheme.bodySmall?.copyWith(
                color: colorScheme.onErrorContainer,
              ),
            ),
            const SizedBox(height: AppSpacing.xs),
            TextButton.icon(
              style: TextButton.styleFrom(
                foregroundColor: colorScheme.onErrorContainer,
                padding: const EdgeInsets.symmetric(
                  horizontal: AppSpacing.xs,
                  vertical: 2,
                ),
                visualDensity: VisualDensity.compact,
              ),
              onPressed: () {
                Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (context) => const ReportRoutePage(),
                  ),
                );
              },
              icon: const Icon(Icons.add_location_alt_outlined, size: 16),
              label: const Text('Report route'),
            ),
          ],
        ),
      ),
    );
  }
}

class _RouteStepRow extends StatelessWidget {
  const _RouteStepRow({required this.step});

  final RouteStep step;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;
    final iconColor = pathTypeColor(step.pathType, colorScheme);

    final Widget leadingIcon;
    if (step.isStart) {
      leadingIcon = Icon(
        Icons.trip_origin_rounded,
        size: 13,
        color: colorScheme.primary,
      );
    } else if (step.isEnd) {
      leadingIcon = Icon(
        Icons.flag_rounded,
        size: 13,
        color: colorScheme.tertiary,
      );
    } else {
      leadingIcon = PathTypeIcon(
        pathType: step.pathType ?? '',
        color: iconColor,
        size: 13,
      );
    }

    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 2),
          child: SizedBox(width: 15, height: 15, child: Center(child: leadingIcon)),
        ),
        const SizedBox(width: 6),
        Expanded(
          child: Text.rich(
            TextSpan(
              style: textTheme.bodySmall?.copyWith(
                color: colorScheme.onSurfaceVariant,
                height: 1.3,
              ),
              children: [
                TextSpan(text: '${step.prefix} '),
                TextSpan(
                  text: step.highlight,
                  style: TextStyle(
                    fontWeight: FontWeight.w600,
                    color: colorScheme.onSurface,
                  ),
                ),
              ],
            ),
          ),
        ),
      ],
    );
  }
}