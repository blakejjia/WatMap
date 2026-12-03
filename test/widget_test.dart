import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/model/models.dart';
import 'package:watmap/backend/services/github_issue_service.dart';
import 'package:watmap/frontend/algorithm/algorithms.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/map_page/views/map.dart';
import 'package:watmap/frontend/pages/settings_page/pages/message_us/message_us_page.dart';
import 'package:watmap/frontend/pages/settings_page/pages/report_route/report_route_page.dart';
import 'package:watmap/frontend/pages/settings_page/settings_page.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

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
      expect(campusMap.buildings.length, 64);
      expect(campusMap.locations.length, 848);
      expect(campusMap.paths.length, 1365);
      expect(
        campusMap.buildings.any((b) => b.name == 'ARC' || b.name == 'DMS'),
        isFalse,
      );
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

    test('QNC to B1 route splits bridge and bypasses B2 hub', () async {
      final qnc = campusMap.buildings.firstWhere((b) => b.name == 'QNC');
      final b1 = campusMap.buildings.firstWhere((b) => b.name == 'B1');
      final route = await findRoute(
        campusMap,
        qnc,
        b1,
        weather: Weather.snowy,
      );

      expect(route, isNotNull);
      expect(route!.paths.any((p) => p.pathType == PATH_BRIDGE), isTrue);
      expect(route.paths.any((p) => p.pathType == PATH_INSIDE), isTrue);
      expect(
        route.locations.any((l) => l.name == 'B2-F2'),
        isFalse,
      );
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

    test('supports point-to-point, point-to-building, and building-to-point endpoints', () async {
      final dc = campusMap.buildings.firstWhere((b) => b.name == 'DC');
      const ptA = PointEndpoint(
        LatLng(43.4724, -80.5446),
        label: 'Ring Rd Walk',
      );
      const ptB = PointEndpoint(
        LatLng(43.4703, -80.5407),
        label: 'Engineering Courtyard',
      );

      final ptToPt = await findRouteForEndpoints(
        campusMap,
        ptA,
        ptB,
        weather: Weather.sunny,
      );
      expect(ptToPt, isNotNull);
      expect(ptToPt!.isNotEmpty, isTrue);
      expect(ptToPt.getMeter(campusMap), greaterThan(0));
      expect(ptToPt.getTime(campusMap), greaterThan(0));
      expect(ptToPt.buildLocationLookup(campusMap).containsKey(ptToPt.start.id), isTrue);

      final ptToBldg = await findRouteForEndpoints(
        campusMap,
        ptA,
        BuildingEndpoint(dc),
        weather: Weather.snowy,
      );
      expect(ptToBldg, isNotNull);
      expect(ptToBldg!.getMeter(campusMap), greaterThan(0));

      final bldgToPt = await findRouteForEndpoints(
        campusMap,
        BuildingEndpoint(dc),
        ptB,
        weather: Weather.snowy,
      );
      expect(bldgToPt, isNotNull);
      expect(bldgToPt!.getMeter(campusMap), greaterThan(0));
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

  group('Material Design 3 Theme & UI', () {
    test('AppTheme generates valid light and dark MD3 themes per weather', () {
      for (final weather in Weather.values) {
        final light = AppTheme.light(weather);
        final dark = AppTheme.dark(weather);

        expect(light.useMaterial3, isTrue);
        expect(dark.useMaterial3, isTrue);
        expect(light.colorScheme.brightness, Brightness.light);
        expect(dark.colorScheme.brightness, Brightness.dark);
        expect(
          light.snackBarTheme.backgroundColor,
          light.colorScheme.inverseSurface,
        );
        expect(
          light.snackBarTheme.contentTextStyle?.color,
          light.colorScheme.onInverseSurface,
        );
        expect(
          dark.snackBarTheme.backgroundColor,
          dark.colorScheme.inverseSurface,
        );
      }
    });

    testWidgets('SettingsPage renders MD3 SliverAppBar and grouped sections', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light(Weather.snowy),
          home: const SettingsPage(),
        ),
      );

      expect(find.byType(SliverAppBar), findsOneWidget);
      expect(find.text('Settings'), findsWidgets);
      expect(find.text('Contribute'), findsOneWidget);
      expect(find.text('About'), findsOneWidget);
      expect(find.text('Tell us an undiscovered route'), findsOneWidget);
      expect(find.text('Software information'), findsOneWidget);
      expect(find.text('Send us a message'), findsOneWidget);
    });

    testWidgets('MessageUsPage and ReportRoutePage use FilledButton CTAs', (
      tester,
    ) async {
      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.light(Weather.sunny),
          home: const MessageUsPage(),
        ),
      );
      expect(find.text('Open GitHub Issue'), findsOneWidget);

      await tester.pumpWidget(
        MaterialApp(
          theme: AppTheme.dark(Weather.snowy),
          home: const ReportRoutePage(),
        ),
      );
      expect(find.text('Start location'), findsOneWidget);
      expect(find.text('Destination'), findsOneWidget);
      expect(find.text('Path details'), findsOneWidget);
    });

    test('campusBounds contains UW campus and excludes off-campus points', () {
      const uwCenter = LatLng(43.4723, -80.5449);
      const toronto = LatLng(43.6532, -79.3832);

      expect(campusBounds.contains(uwCenter), isTrue);
      expect(campusBounds.contains(toronto), isFalse);
    });
  });
}
