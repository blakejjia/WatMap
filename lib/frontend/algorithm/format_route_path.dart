part of 'algorithms.dart';

/// Structured route step for rendering consistent icons and typography in UI.
class RouteStep {
  const RouteStep({
    required this.prefix,
    required this.highlight,
    this.pathType,
    this.isStart = false,
    this.isEnd = false,
  });

  final String prefix;
  final String highlight;
  final String? pathType;
  final bool isStart;
  final bool isEnd;
}

List<RouteStep> formatRouteSteps(MapTriedFoundRoute state) {
  if (state.route.paths.isEmpty) return const [];

  final List<RouteStep> steps = [];
  final paths = state.route.paths;
  final locationsById = state.route.buildLocationLookup(state.map);
  final buildingsById = {
    for (final b in state.map.buildings) b.id: b,
  };

  final Location startPoint = locationsById[paths.first.locAId]!;
  final String? startBuildingId = startPoint.buildingId;
  final Location endPoint = locationsById[paths.last.locBId]!;
  final String? endBuildingId = endPoint.buildingId;

  steps.add(
    RouteStep(
      prefix: 'Start at',
      highlight: startPoint.toReadableString(),
      isStart: true,
    ),
  );

  int counter = 1;
  int i = 0;
  while (i < paths.length) {
    final path = paths[i];
    final locA = locationsById[path.locAId]!;
    final locB = locationsById[path.locBId]!;

    if (path.pathType == PATH_TUNNEL || path.pathType == PATH_BRIDGE) {
      int j = i;
      while (j + 1 < paths.length &&
          locationsById[paths[j].locBId]?.buildingId == null &&
          paths[j + 1].pathType == path.pathType) {
        j++;
      }
      final destLoc = locationsById[paths[j].locBId]!;
      final destName =
          destLoc.buildingId != null
              ? destLoc.name.split('-')[0]
              : destLoc.name;
      steps.add(
        RouteStep(
          prefix:
              '$counter. ${path.pathType == PATH_BRIDGE ? 'Take bridge to' : 'Take tunnel to'}',
          highlight: destName,
          pathType: path.pathType,
        ),
      );
      counter++;
      i = j + 1;
      continue;
    }

    if (path.pathType == PATH_OUTSIDE ||
        path.pathType == PATH_BRIEFLY_OUTSIDE) {
      bool hasFullOutside = path.pathType == PATH_OUTSIDE;
      int j = i;
      while (j + 1 < paths.length &&
          (paths[j + 1].pathType == PATH_OUTSIDE ||
              paths[j + 1].pathType == PATH_BRIEFLY_OUTSIDE)) {
        j++;
        if (paths[j].pathType == PATH_OUTSIDE) {
          hasFullOutside = true;
        }
      }
      final destLoc = locationsById[paths[j].locBId]!;
      final destName =
          destLoc.buildingId != null
              ? destLoc.name.split('-')[0]
              : destLoc.name;
      final effectiveType =
          hasFullOutside ? PATH_OUTSIDE : PATH_BRIEFLY_OUTSIDE;
      steps.add(
        RouteStep(
          prefix:
              '$counter. ${hasFullOutside ? 'Walk outside to' : 'Go briefly outside to'}',
          highlight: destName,
          pathType: effectiveType,
        ),
      );
      counter++;
      i = j + 1;
      continue;
    }

    if (path.pathType == PATH_INSIDE &&
        locA.buildingId != null &&
        locA.buildingId == locB.buildingId) {
      final sameBuildingId = locA.buildingId!;
      int j = i;
      while (j + 1 < paths.length) {
        final nextPath = paths[j + 1];
        final nextA = locationsById[nextPath.locAId]!;
        final nextB = locationsById[nextPath.locBId]!;
        if (nextPath.pathType == PATH_INSIDE &&
            nextA.buildingId == sameBuildingId &&
            nextB.buildingId == sameBuildingId) {
          j++;
        } else {
          break;
        }
      }
      final bool hasAdjacentStairs =
          (i > 0 &&
              paths[i - 1].pathType == PATH_STAIRS &&
              locationsById[paths[i - 1].locBId]?.buildingId ==
                  sameBuildingId) ||
          (j + 1 < paths.length &&
              paths[j + 1].pathType == PATH_STAIRS &&
              locationsById[paths[j + 1].locAId]?.buildingId ==
                  sameBuildingId);
      if (sameBuildingId != startBuildingId &&
          sameBuildingId != endBuildingId &&
          !hasAdjacentStairs) {
        final bName =
            buildingsById[sameBuildingId]?.name ?? locB.name.split('-')[0];
        steps.add(
          RouteStep(
            prefix: '$counter. Walk through',
            highlight: bName,
            pathType: PATH_INSIDE,
          ),
        );
        counter++;
      }
      i = j + 1;
      continue;
    }

    final formattedPath = path.toListString(
      state.map,
      locB: locB,
      locationLookup: locationsById,
    );
    if (formattedPath.isNotEmpty) {
      final prefixParts = formattedPath.sublist(0, formattedPath.length - 1);
      final highlight = formattedPath.last;
      steps.add(
        RouteStep(
          prefix: '$counter. ${prefixParts.join(' ')}',
          highlight: highlight,
          pathType: path.pathType,
        ),
      );
      counter++;
    }
    i++;
  }

  steps.add(
    RouteStep(
      prefix: 'Arrive at',
      highlight: endPoint.toReadableString(),
      isEnd: true,
    ),
  );

  return steps;
}

List<List<String>> formatRoute(MapTriedFoundRoute state) {
  if (state.route.paths.isEmpty) {
    return [
      ["", "No route found"],
    ];
  }

  final steps = formatRouteSteps(state);
  return steps.map((step) {
    if (step.isStart) {
      return ["Starting at \n", "${step.highlight}\n"];
    }
    if (step.isEnd) {
      return ["Ending at", step.highlight];
    }
    final dotIdx = step.prefix.indexOf('. ');
    if (dotIdx >= 0) {
      return [
        step.prefix.substring(0, dotIdx + 1),
        step.prefix.substring(dotIdx + 2),
        step.highlight,
      ];
    }
    return ["", step.prefix, step.highlight];
  }).toList();
}
