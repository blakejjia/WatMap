import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:material_ui/material_ui.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_map_tile_caching/flutter_map_tile_caching.dart';
import 'package:get_it/get_it.dart';
import 'package:hydrated_bloc/hydrated_bloc.dart';
import 'package:path_provider/path_provider.dart';
import 'package:watmap/backend/repositories/map_repository.dart';
import 'package:watmap/backend/services/github_issue_service.dart';
import 'package:watmap/backend/services/location_service.dart';
import 'package:watmap/backend/services/map_asset_service.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/home_page/home_page.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

final getIt = GetIt.instance;

void main() async {
  await init();
  runApp(const MyApp());
}

Future<void> init() async {
  WidgetsFlutterBinding.ensureInitialized();
  if (!kIsWeb) {
    await FMTCObjectBoxBackend().initialise();
    await FMTCStore('mapStore').manage.create();

    final storageDir = await getApplicationDocumentsDirectory();
    HydratedBloc.storage = await HydratedStorage.build(
      storageDirectory: HydratedStorageDirectory(storageDir.path),
    );
  } else {
    HydratedBloc.storage = await HydratedStorage.build(
      storageDirectory: HydratedStorageDirectory.web,
    );
  }

  getIt.registerSingleton<MapAssetService>(MapAssetService());
  getIt.registerSingleton<MapRepository>(
    MapRepository(assetService: getIt<MapAssetService>()),
  );
  getIt.registerSingleton<GitHubIssueService>(const GitHubIssueService());
  getIt.registerSingleton<LocationService>(const LocationService());
  getIt.registerSingleton<SettingsBloc>(SettingsBloc());
  getIt.registerSingleton<MapBloc>(
    MapBloc(
      mapRepository: getIt<MapRepository>(),
      getWeather: () => getIt<SettingsBloc>().state.weather,
    ),
  );
}

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MultiBlocProvider(
      providers: [
        BlocProvider<MapBloc>(create: (context) => getIt<MapBloc>()),
        BlocProvider<SettingsBloc>(create: (context) => getIt<SettingsBloc>()),
      ],
      child: BlocBuilder<SettingsBloc, SettingsState>(
        builder: (context, state) {
          return MaterialApp(
            title: 'WatMap',
            theme: AppTheme.light(state.weather),
            darkTheme: AppTheme.dark(state.weather),
            themeMode: ThemeMode.system,
            debugShowCheckedModeBanner: false,
            home: const Homepage(),
          );
        },
      ),
    );
  }
}
