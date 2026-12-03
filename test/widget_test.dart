import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:watmap/backend/model/models.dart';
import 'package:watmap/backend/services/github_issue_service.dart';
import 'package:watmap/frontend/algorithm/algorithms.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';

MyMap _loadRealCampusMap() {
  final buildingsJson =
      jsonDecode(File('assets/data/buildings.json').readAsStringSync())
          as List<dynamic>;
  final locationsJson =
      jsonDecode(File('assets/data/locations.json').readAsStringSync())
          as List<dynamic>;
  final pathsJson =
      jsonDecode(File('assets/data/paths.json').readAsStringSync())
          as List<dynamic>;

  final buildings =
      buildingsJson
          .cast<Map<String, dynamic>>()
          .map(Building.fromJson)
          .toList();
  final locations =
      locationsJson
          .cast<Map<String, dynamic>>()
          .map(Location.fromJson)
          .toList();
  final paths =
      pathsJson.cast<Map<String, dynamic>>().map(MyPath.fromJson).toList();

  return MyMap(buildings, locations, paths);
}

void main() {
  group('Static campus data & routing', () {
    late MyMap campusMap;

    setUpAll(() {
      campusMap = _loadRealCampusMap();
    });

    test('loads all bundled buildings, locations, and paths', () {
      expect(campusMap.buildings.length, 66);
      expect(campusMap.locations.length, 153);
      expect(campusMap.paths.length, 366);
    });

    test('finds a valid route between MC and DC in snowy and sunny modes', () async {
      final mc = campusMap.buildings.firstWhere((b) => b.name == 'MC');
      final dc = campusMap.buildings.firstWhere((b) => b.name == 'DC');

      final snowyRoute = await findRoute(
        campusMap,
        mc,
        dc,
        weather: Weather.snowy,
      );
      final sunnyRoute = await findRoute(
        campusMap,
        mc,
        dc,
        weather: Weather.sunny,
      );

      expect(snowyRoute, isNotNull);
      expect(snowyRoute!.isNotEmpty, isTrue);
      expect(snowyRoute.getMeter(campusMap), greaterThan(0));
      expect(snowyRoute.getTime(campusMap), greaterThan(0));

      expect(sunnyRoute, isNotNull);
      expect(sunnyRoute!.isNotEmpty, isTrue);
    });

    test('snowy mode penalizes outside paths compared to indoor paths', () {
      final locA = campusMap.locations.first;
      final locB = campusMap.locations.last;

      final outsidePath = MyPath(
        id: 'p-out',
        locAId: locA.id,
        locBId: locB.id,
        pathType: PATH_OUTSIDE,
      );
      final insidePath = MyPath(
        id: 'p-in',
        locAId: locA.id,
        locBId: locB.id,
        pathType: PATH_INSIDE,
      );

      expect(
        outsidePath.getCost(campusMap, weather: Weather.snowy),
        greaterThan(insidePath.getCost(campusMap, weather: Weather.snowy)),
      );
      expect(
        outsidePath.getCost(campusMap, weather: Weather.sunny),
        equals(insidePath.getCost(campusMap, weather: Weather.sunny)),
      );
    });
  });

  group('GitHubIssueService', () {
    const service = GitHubIssueService();

    test('builds prefilled route report issue URI', () {
      final uri = service.buildRouteReportUri(
        buildingA: 'mc',
        floorA: '2',
        buildingB: 'dc',
        floorB: '2',
        pathType: 'BRIDGE',
        notes: 'Third floor bridge',
      );

      expect(uri.host, 'github.com');
      expect(uri.path, '/blakejjia/WatMap/issues/new');
      expect(uri.queryParameters['labels'], 'route-report');
      expect(uri.queryParameters['title'], contains('MC'));
      expect(uri.queryParameters['title'], contains('DC'));
      expect(uri.queryParameters['body'], contains('Third floor bridge'));
    });

    test('builds prefilled feedback issue URI', () {
      final uri = service.buildFeedbackUri(
        message: 'Great app!',
        contact: 'student@uwaterloo.ca',
      );

      expect(uri.host, 'github.com');
      expect(uri.path, '/blakejjia/WatMap/issues/new');
      expect(uri.queryParameters['labels'], 'feedback');
      expect(uri.queryParameters['body'], contains('Great app!'));
      expect(uri.queryParameters['body'], contains('student@uwaterloo.ca'));
    });
  });
}
