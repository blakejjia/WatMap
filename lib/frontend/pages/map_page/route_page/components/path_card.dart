part of '../route_page.dart';

class _RouteSummaryHeader extends StatelessWidget {
  const _RouteSummaryHeader({required this.route, required this.map});

  final MyRoute route;
  final MyMap map;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;
    final weather = context.watch<SettingsBloc>().state.weather;
    final minutes = Duration(seconds: route.getTime(map).round()).inMinutes;
    final meters = route.getMeter(map).round();

    return Card(
      color: colorScheme.primaryContainer,
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Row(
          children: [
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    '$minutes min ($meters m)',
                    style: textTheme.headlineSmall?.copyWith(
                      color: colorScheme.onPrimaryContainer,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.xxs),
                  Text(
                    '${route.paths.length} segment${route.paths.length == 1 ? '' : 's'}',
                    style: textTheme.bodyMedium?.copyWith(
                      color: colorScheme.onPrimaryContainer,
                    ),
                  ),
                ],
              ),
            ),
            Container(
              padding: const EdgeInsets.symmetric(
                horizontal: AppSpacing.sm,
                vertical: AppSpacing.xs,
              ),
              decoration: BoxDecoration(
                color: colorScheme.surface.withValues(alpha: 0.75),
                borderRadius: BorderRadius.circular(AppRadii.full),
              ),
              child: Row(
                mainAxisSize: MainAxisSize.min,
                children: [
                  Icon(
                    weather == Weather.snowy
                        ? Icons.ac_unit_rounded
                        : Icons.wb_sunny_rounded,
                    size: 16,
                    color: colorScheme.primary,
                  ),
                  const SizedBox(width: AppSpacing.xxs),
                  Text(
                    weather == Weather.snowy ? 'Snowy' : 'Sunny',
                    style: textTheme.labelLarge?.copyWith(
                      color: colorScheme.onSurface,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _EndpointCard extends StatelessWidget {
  const _EndpointCard({
    required this.icon,
    required this.label,
    required this.locationText,
    required this.isDestination,
  });

  final IconData icon;
  final String label;
  final String locationText;
  final bool isDestination;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;
    final containerColor =
        isDestination
            ? colorScheme.tertiaryContainer
            : colorScheme.secondaryContainer;
    final onContainerColor =
        isDestination
            ? colorScheme.onTertiaryContainer
            : colorScheme.onSecondaryContainer;

    return Card(
      color: colorScheme.surfaceContainerLow,
      child: ListTile(
        contentPadding: const EdgeInsets.symmetric(
          horizontal: AppSpacing.md,
          vertical: AppSpacing.xxs,
        ),
        leading: CircleAvatar(
          backgroundColor: containerColor,
          foregroundColor: onContainerColor,
          child: Icon(icon, size: 20),
        ),
        title: Text(
          label,
          style: textTheme.labelMedium?.copyWith(
            color: colorScheme.onSurfaceVariant,
          ),
        ),
        subtitle: Text(
          locationText,
          style: textTheme.titleMedium?.copyWith(
            color: colorScheme.onSurface,
            fontWeight: FontWeight.w600,
          ),
        ),
      ),
    );
  }
}

class _PathStepCard extends StatelessWidget {
  const _PathStepCard({
    required this.path,
    required this.map,
    required this.stepNumber,
    this.locationLookup,
  });

  final MyPath path;
  final MyMap map;
  final int stepNumber;
  final Map<String, Location>? locationLookup;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;
    final spec = _pathSpec(path.pathType, colorScheme);

    return Card.outlined(
      color: colorScheme.surface,
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadii.medium),
        side: BorderSide(color: colorScheme.outlineVariant),
      ),
      child: Padding(
        padding: const EdgeInsets.all(AppSpacing.md),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            CircleAvatar(
              radius: 20,
              backgroundColor: spec.containerColor,
              foregroundColor: spec.onContainerColor,
              child: Icon(spec.icon, size: 20),
            ),
            const SizedBox(width: AppSpacing.md),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    'Step $stepNumber • ${spec.badgeLabel}',
                    style: textTheme.labelMedium?.copyWith(
                      color: colorScheme.primary,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.xxs),
                  Text(
                    spec.instruction,
                    style: textTheme.bodyLarge?.copyWith(
                      color: colorScheme.onSurface,
                    ),
                  ),
                  const SizedBox(height: AppSpacing.xxs),
                  Text(
                    '${path.toLocAString(map, locationLookup: locationLookup)} → ${path.toLocBString(map, locationLookup: locationLookup)}',
                    style: textTheme.bodyMedium?.copyWith(
                      color: colorScheme.onSurfaceVariant,
                    ),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

({
  IconData icon,
  String badgeLabel,
  String instruction,
  Color containerColor,
  Color onContainerColor,
})
_pathSpec(String pathType, ColorScheme colorScheme) {
  return switch (pathType) {
    PATH_OUTSIDE => (
      icon: Icons.directions_walk_rounded,
      badgeLabel: 'Outside',
      instruction: 'Walk outside along the campus path',
      containerColor: colorScheme.tertiaryContainer,
      onContainerColor: colorScheme.onTertiaryContainer,
    ),
    PATH_INSIDE => (
      icon: Icons.meeting_room_outlined,
      badgeLabel: 'Indoor',
      instruction: 'Stay inside and continue through the corridor',
      containerColor: colorScheme.primaryContainer,
      onContainerColor: colorScheme.onPrimaryContainer,
    ),
    PATH_STAIRS => (
      icon: Icons.stairs_outlined,
      badgeLabel: 'Stairs',
      instruction: 'Take the stairs to change floors',
      containerColor: colorScheme.secondaryContainer,
      onContainerColor: colorScheme.onSecondaryContainer,
    ),
    PATH_ELEVATOR => (
      icon: Icons.elevator_outlined,
      badgeLabel: 'Elevator',
      instruction: 'Take the elevator to change floors',
      containerColor: colorScheme.secondaryContainer,
      onContainerColor: colorScheme.onSecondaryContainer,
    ),
    PATH_TUNNEL => (
      icon: Icons.subway_outlined,
      badgeLabel: 'Tunnel',
      instruction: 'Take the underground tunnel',
      containerColor: colorScheme.primaryContainer,
      onContainerColor: colorScheme.onPrimaryContainer,
    ),
    PATH_BRIDGE => (
      icon: Icons.connecting_airports_rounded,
      badgeLabel: 'Bridge',
      instruction: 'Cross the indoor pedestrian bridge',
      containerColor: colorScheme.primaryContainer,
      onContainerColor: colorScheme.onPrimaryContainer,
    ),
    PATH_BRIEFLY_OUTSIDE => (
      icon: Icons.umbrella_outlined,
      badgeLabel: 'Briefly outside',
      instruction: 'Step briefly outside between entrances',
      containerColor: colorScheme.secondaryContainer,
      onContainerColor: colorScheme.onSecondaryContainer,
    ),
    _ => (
      icon: Icons.help_outline_rounded,
      badgeLabel: 'Path',
      instruction: 'Continue along the marked path',
      containerColor: colorScheme.surfaceContainerHighest,
      onContainerColor: colorScheme.onSurfaceVariant,
    ),
  };
}
