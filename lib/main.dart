import 'package:animations/animations.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_map_tile_caching/flutter_map_tile_caching.dart';
import 'package:get_it/get_it.dart';
import 'package:hydrated_bloc/hydrated_bloc.dart';
import 'package:path_provider/path_provider.dart';
import 'package:watmap/backend/repositories/map_repository.dart';
import 'package:watmap/backend/services/github_issue_service.dart';
import 'package:watmap/backend/services/map_asset_service.dart';
import 'package:watmap/frontend/blocs/map_bloc/map_bloc.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';
import 'package:watmap/frontend/pages/home_page/home_page.dart';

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
            theme: ThemeData(
              pageTransitionsTheme: const PageTransitionsTheme(
                builders: {
                  TargetPlatform.android: FadeThroughPageTransitionsBuilder(),
                  TargetPlatform.iOS: FadeThroughPageTransitionsBuilder(),
                },
              ),
              colorScheme: ColorScheme.fromSeed(
                seedColor:
                    state.weather == Weather.snowy
                        ? Colors.blue
                        : Colors.yellow,
              ),
              snackBarTheme: SnackBarThemeData(
                backgroundColor:
                    Theme.of(context).colorScheme.secondaryContainer,
                behavior: SnackBarBehavior.floating,
                shape: RoundedRectangleBorder(
                  borderRadius: BorderRadius.circular(16),
                ),
                contentTextStyle: TextStyle(
                  color: Theme.of(context).colorScheme.onSecondaryContainer,
                  fontSize: 15,
                ),
              ),
            ),
            debugShowCheckedModeBanner: false,
            home: const Homepage(),
          );
        },
      ),
    );
  }
}
