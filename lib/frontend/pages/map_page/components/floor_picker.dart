import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/model/models.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

/// Google-Maps-style floating vertical floor selector shown on the right edge
/// when the user zooms into a building with calibrated indoor floor plans.
class FloorPicker extends StatelessWidget {
  const FloorPicker({super.key});

  @override
  Widget build(BuildContext context) {
    return BlocBuilder<MapBloc, MapState>(
      builder: (context, state) {
        final buildingId = state.activeIndoorBuildingId;
        final isVisible =
            buildingId != null &&
            state.camera.zoom >= MapBloc.indoorZoomThreshold;

        final List<FloorPlan> plans =
            buildingId != null
                ? state.map.floorPlansForBuilding(buildingId)
                : const [];

        final Building? building =
            buildingId != null
                ? state.map.buildings
                    .where((b) => b.id == buildingId)
                    .firstOrNull
                : null;

        return AnimatedSwitcher(
          duration: AppMotion.standardDuration,
          switchInCurve: AppMotion.emphasizedDecelerate,
          switchOutCurve: AppMotion.emphasizedAccelerate,
          child:
              (!isVisible || plans.isEmpty)
                  ? const SizedBox.shrink()
                  : _FloorPickerCard(
                    key: ValueKey('picker-$buildingId'),
                    buildingName: building?.name ?? plans.first.buildingName,
                    buildingId: buildingId,
                    plans: plans,
                    selectedFloor: state.selectedFloorFor(buildingId),
                  ),
        );
      },
    );
  }
}

class _FloorPickerCard extends StatelessWidget {
  const _FloorPickerCard({
    super.key,
    required this.buildingName,
    required this.buildingId,
    required this.plans,
    required this.selectedFloor,
  });

  final String buildingName;
  final String buildingId;
  final List<FloorPlan> plans;
  final int selectedFloor;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Material(
      elevation: 4,
      color: colorScheme.surfaceContainerHigh.withValues(alpha: 0.96),
      shape: RoundedRectangleBorder(
        borderRadius: BorderRadius.circular(AppRadii.large),
        side: BorderSide(color: colorScheme.outlineVariant),
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 6, horizontal: 4),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 6, vertical: 2),
              child: Text(
                buildingName,
                style: textTheme.labelSmall?.copyWith(
                  color: colorScheme.onSurfaceVariant,
                  fontWeight: FontWeight.w700,
                ),
              ),
            ),
            const SizedBox(height: 2),
            for (final plan in plans)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 2),
                child: _FloorButton(
                  label: plan.floorLabel,
                  isSelected: plan.floor == selectedFloor,
                  onTap: () {
                    context.read<MapBloc>().add(
                      MapSelectFloor(buildingId, plan.floor),
                    );
                  },
                ),
              ),
          ],
        ),
      ),
    );
  }
}

class _FloorButton extends StatelessWidget {
  const _FloorButton({
    required this.label,
    required this.isSelected,
    required this.onTap,
  });

  final String label;
  final bool isSelected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Semantics(
      button: true,
      selected: isSelected,
      label: 'Floor $label',
      child: InkWell(
        onTap: onTap,
        borderRadius: BorderRadius.circular(AppRadii.medium),
        child: AnimatedContainer(
          duration: AppMotion.standardDuration,
          width: 40,
          height: 34,
          alignment: Alignment.center,
          decoration: BoxDecoration(
            color:
                isSelected
                    ? colorScheme.primary
                    : Colors.transparent,
            borderRadius: BorderRadius.circular(AppRadii.medium),
          ),
          child: Text(
            label,
            style: textTheme.labelMedium?.copyWith(
              color:
                  isSelected
                      ? colorScheme.onPrimary
                      : colorScheme.onSurface,
              fontWeight: isSelected ? FontWeight.w700 : FontWeight.w500,
            ),
          ),
        ),
      ),
    );
  }
}
