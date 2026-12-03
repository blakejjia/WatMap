import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:watmap/backend/model/models.dart';

class MapAssetService {
  MapAssetService({AssetBundle? bundle}) : _bundle = bundle ?? rootBundle;

  static const String buildingsAssetPath = 'assets/data/buildings.json';
  static const String locationsAssetPath = 'assets/data/locations.json';
  static const String pathsAssetPath = 'assets/data/paths.json';

  final AssetBundle _bundle;

  Future<List<Building>> loadBuildings() async {
    final raw = await _bundle.loadString(buildingsAssetPath);
    final decoded = jsonDecode(raw) as List<dynamic>;
    return decoded
        .cast<Map<String, dynamic>>()
        .map(Building.fromJson)
        .toList(growable: false);
  }

  Future<List<Location>> loadLocations() async {
    final raw = await _bundle.loadString(locationsAssetPath);
    final decoded = jsonDecode(raw) as List<dynamic>;
    return decoded
        .cast<Map<String, dynamic>>()
        .map(Location.fromJson)
        .toList(growable: false);
  }

  Future<List<MyPath>> loadPaths() async {
    final raw = await _bundle.loadString(pathsAssetPath);
    final decoded = jsonDecode(raw) as List<dynamic>;
    return decoded
        .cast<Map<String, dynamic>>()
        .map(MyPath.fromJson)
        .toList(growable: false);
  }
}
