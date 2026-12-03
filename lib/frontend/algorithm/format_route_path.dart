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

  final Location startPoint = state.map.locations.firstWhere(
    (element) => element.id == state.route.paths.first.locAId,
  );
  steps.add(
    RouteStep(
      prefix: 'Start at',
      highlight: startPoint.toReadableString(),
      isStart: true,
    ),
  );

  int counter = 1;
  for (final path in state.route.paths) {
    final formattedPath = path.toListString(state.map);
    if (formattedPath.isEmpty) continue;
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

  final Location endPoint = state.map.locations.firstWhere(
    (element) => element.id == state.route.paths.last.locBId,
  );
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
  List<List<String>> output = [];

  if (state.route.paths.isEmpty) {
    return [
      ["", "No route found"],
    ];
  }

  // Starting point
  Location startPoint = state.map.locations.firstWhere(
    (element) => element.id == state.route.paths[0].locAId,
  );
  output.add(["Starting at \n", "${startPoint.toReadableString()}\n"]);

  int counter = 1;
  for (var i = 0; i < state.route.paths.length; i++) {
    var path = state.route.paths[i];
    var formattedPath = path.toListString(state.map);
    if (formattedPath.isEmpty) continue;
    output.add(["$counter.", ...formattedPath]);
    counter++;
  }

  // Ending point
  Location endPoint = state.map.locations.firstWhere(
    (element) =>
        element.id == state.route.paths[state.route.paths.length - 1].locBId,
  );
  output.add(["Ending at", (endPoint.toReadableString())]);

  return output;
}
