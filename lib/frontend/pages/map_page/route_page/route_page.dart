import 'package:material_ui/material_ui.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:watmap/frontend/algorithm/algorithms.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/map_page/views/format_string.dart';
import 'package:watmap/frontend/theme/app_theme.dart';
import '../../../../backend/model/models.dart';
import '../../../blocs/map_bloc/map_bloc.dart';

part 'components/path_card.dart';

class RoutePage extends StatelessWidget {
  final MapTriedFoundRoute state;
  const RoutePage(this.state, {super.key});

  @override
  Widget build(BuildContext context) {
    final MyRoute route = state.route;
    final MyMap map = state.map;

    return Scaffold(
      appBar: AppBar(
        title: Text('${route.start.name} → ${route.end.name}'),
      ),
      body: LayoutBuilder(
        builder: (context, constraints) {
          final horizontalPadding = AppBreakpoints.pageHorizontalPadding(
            constraints.maxWidth,
          );

          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(
                maxWidth: AppBreakpoints.contentMaxWidth,
              ),
              child: ListView(
                padding: EdgeInsets.fromLTRB(
                  horizontalPadding,
                  AppSpacing.md,
                  horizontalPadding,
                  AppSpacing.xl,
                ),
                children: [
                  _RouteSummaryHeader(route: route, map: map),
                  const SizedBox(height: AppSpacing.md),
                  _EndpointCard(
                    icon: Icons.trip_origin_rounded,
                    label: 'Start',
                    locationText: route.paths.first.toLocAString(map),
                    isDestination: false,
                  ),
                  const SizedBox(height: AppSpacing.xs),
                  for (int i = 0; i < route.paths.length; i++) ...[
                    _PathStepCard(
                      path: route.paths[i],
                      map: map,
                      stepNumber: i + 1,
                    ),
                    const SizedBox(height: AppSpacing.xs),
                  ],
                  _EndpointCard(
                    icon: Icons.flag_rounded,
                    label: 'Arrive',
                    locationText: route.paths.last.toLocBString(map),
                    isDestination: true,
                  ),
                ],
              ),
            ),
          );
        },
      ),
    );
  }
}
