import 'package:watmap/backend/model/models.dart';
import 'package:watmap/backend/services/map_asset_service.dart';

class MapRepository {
  MapRepository({required MapAssetService assetService})
    : _assetService = assetService;

  final MapAssetService _assetService;
  MyMap? _cachedMap;

  Future<MyMap> getMap({bool forceReload = false}) async {
    if (_cachedMap != null && !forceReload) {
      return _cachedMap!;
    }

    final results = await Future.wait([
      _assetService.loadBuildings(),
      _assetService.loadLocations(),
      _assetService.loadPaths(),
      _assetService.loadFloorPlans(),
    ]);

    _cachedMap = MyMap(
      results[0] as List<Building>,
      results[1] as List<Location>,
      results[2] as List<MyPath>,
      results[3] as List<FloorPlan>,
    );
    return _cachedMap!;
  }
}
