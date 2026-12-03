import 'package:material_ui/material_ui.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:watmap/frontend/algorithm/algorithms.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/pages/map_page/route_page/route_page.dart';
import 'package:watmap/frontend/pages/settings_page/pages/report_route/report_route_page.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

/// Material Design 3 floating route summary sheet/card for the map screen.
class RouteSummaryCard extends StatelessWidget {
  const RouteSummaryCard({
    super.key,
    required this.state,
    required this.isCompact,
  });

  final MapTriedFoundRoute state;
  final bool isCompact;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    if (!state.isFound) {
      return _buildNotFoundCard(context, colorScheme, textTheme);
    }

    final formattedSteps = formatRoute(state);
    final previewSteps = formattedSteps.take(3).toList();
    final remainingCount = formattedSteps.length - previewSteps.length;
    final minutes = Duration(
      seconds: state.route.getTime(state.map).round(),
    ).inMinutes;
    final meters = state.route.getMeter(state.map).round();

    return Card(
      elevation: 3,
      color: colorScheme.surfaceContainerHigh,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(
          isCompact ? AppRadii.extraLarge : AppRadii.large,
        ),
        side: BorderSide(color: colorScheme.outlineVariant),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(
          AppSpacing.md,
          AppSpacing.sm,
          AppSpacing.md,
          AppSpacing.md,
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            if (isCompact) ...[
              Center(
                child: Container(
                  width: 32,
                  height: 4,
                  margin: const EdgeInsets.only(bottom: AppSpacing.sm),
                  decoration: BoxDecoration(
                    color: colorScheme.onSurfaceVariant.withValues(alpha: 0.4),
                    borderRadius: BorderRadius.circular(AppRadii.full),
                  ),
                ),
              ),
            ],
            Row(
              children: [
                Icon(
                  Icons.route_rounded,
                  color: colorScheme.primary,
                  size: 20,
                ),
                const SizedBox(width: AppSpacing.xs),
                Expanded(
                  child: Text(
                    '${state.route.start.name} → ${state.route.end.name}',
                    style: textTheme.titleMedium?.copyWith(
                      color: colorScheme.onSurface,
                      fontWeight: FontWeight.w600,
                    ),
                    overflow: TextOverflow.ellipsis,
                  ),
                ),
                IconButton(
                  tooltip: 'Clear route',
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () {
                    context.read<MapBloc>().add(MapClearSelection());
                  },
                ),
              ],
            ),
            const SizedBox(height: AppSpacing.xs),
            Wrap(
              spacing: AppSpacing.xs,
              runSpacing: AppSpacing.xs,
              children: [
                _MetricPill(
                  icon: Icons.schedule_rounded,
                  label: '$minutes min',
                ),
                _MetricPill(
                  icon: Icons.straighten_rounded,
                  label: '$meters m',
                ),
              ],
            ),
            if (previewSteps.isNotEmpty) ...[
              const SizedBox(height: AppSpacing.sm),
              ...previewSteps.map(
                (parts) => Padding(
                  padding: const EdgeInsets.only(bottom: AppSpacing.xxs),
                  child: Row(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Padding(
                        padding: const EdgeInsets.only(top: 6),
                        child: Icon(
                          Icons.circle,
                          size: 6,
                          color: colorScheme.primary,
                        ),
                      ),
                      const SizedBox(width: AppSpacing.xs),
                      Expanded(
                        child: Text.rich(
                          TextSpan(
                            style: textTheme.bodyMedium?.copyWith(
                              color: colorScheme.onSurfaceVariant,
                            ),
                            children: [
                              for (int i = 0; i < parts.length; i++)
                                TextSpan(
                                  text:
                                      i == parts.length - 1
                                          ? parts[i]
                                          : '${parts[i]} ',
                                  style:
                                      i == parts.length - 1
                                          ? TextStyle(
                                            fontWeight: FontWeight.w600,
                                            color: colorScheme.onSurface,
                                          )
                                          : null,
                                ),
                            ],
                          ),
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              if (remainingCount > 0)
                Padding(
                  padding: const EdgeInsets.only(left: 14, top: 2),
                  child: Text(
                    '+$remainingCount more step${remainingCount == 1 ? '' : 's'}',
                    style: textTheme.labelMedium?.copyWith(
                      color: colorScheme.onSurfaceVariant,
                    ),
                  ),
                ),
            ],
            const SizedBox(height: AppSpacing.sm),
            SizedBox(
              width: double.infinity,
              child: FilledButton.tonalIcon(
                onPressed: () {
                  Navigator.push(
                    context,
                    MaterialPageRoute(builder: (context) => RoutePage(state)),
                  );
                },
                icon: const Icon(Icons.list_alt_rounded),
                label: const Text('View step-by-step directions'),
              ),
            ),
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
        borderRadius: BorderRadius.circular(
          isCompact ? AppRadii.extraLarge : AppRadii.large,
        ),
      ),
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(
                  Icons.wrong_location_outlined,
                  color: colorScheme.onErrorContainer,
                ),
                const SizedBox(width: AppSpacing.xs),
                Expanded(
                  child: Text(
                    'Route not found',
                    style: textTheme.titleMedium?.copyWith(
                      color: colorScheme.onErrorContainer,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                ),
                IconButton(
                  tooltip: 'Dismiss',
                  color: colorScheme.onErrorContainer,
                  icon: const Icon(Icons.close_rounded),
                  onPressed: () {
                    context.read<MapBloc>().add(MapClearSelection());
                  },
                ),
              ],
            ),
            const SizedBox(height: AppSpacing.xxs),
            Text(
              'If you know a connection between these buildings, let us know so we can add it.',
              style: textTheme.bodyMedium?.copyWith(
                color: colorScheme.onErrorContainer,
              ),
            ),
            const SizedBox(height: AppSpacing.sm),
            FilledButton.tonalIcon(
              onPressed: () {
                Navigator.push(
                  context,
                  MaterialPageRoute(
                    builder: (context) => const ReportRoutePage(),
                  ),
                );
              },
              icon: const Icon(Icons.add_location_alt_outlined),
              label: const Text('Report a missing route'),
            ),
          ],
        ),
      ),
    );
  }
}

class _MetricPill extends StatelessWidget {
  const _MetricPill({required this.icon, required this.label});

  final IconData icon;
  final String label;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Container(
      padding: const EdgeInsets.symmetric(
        horizontal: AppSpacing.sm,
        vertical: AppSpacing.xxs,
      ),
      decoration: BoxDecoration(
        color: colorScheme.secondaryContainer,
        borderRadius: BorderRadius.circular(AppRadii.full),
      ),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(icon, size: 16, color: colorScheme.onSecondaryContainer),
          const SizedBox(width: AppSpacing.xxs),
          Text(
            label,
            style: textTheme.labelLarge?.copyWith(
              color: colorScheme.onSecondaryContainer,
            ),
          ),
        ],
      ),
    );
  }
}