import 'package:animations/animations.dart';
import 'package:material_ui/material_ui.dart';
import 'package:watmap/frontend/blocs/settings_bloc/settings_bloc.dart';

/// Material Design 3 8dp spacing scale tokens.
abstract final class AppSpacing {
  static const double xxs = 4.0;
  static const double xs = 8.0;
  static const double sm = 12.0;
  static const double md = 16.0;
  static const double lg = 24.0;
  static const double xl = 32.0;
  static const double xxl = 48.0;
}

/// Material Design 3 shape corner radius tokens.
abstract final class AppRadii {
  static const double extraSmall = 4.0;
  static const double small = 8.0;
  static const double medium = 12.0;
  static const double large = 16.0;
  static const double extraLarge = 28.0;
  static const double full = 9999.0;
}

/// Material Design 3 window size class breakpoints & readable width limits.
abstract final class AppBreakpoints {
  static const double compact = 600.0;
  static const double medium = 840.0;
  static const double expanded = 1200.0;
  static const double contentMaxWidth = 720.0;
  static const double sidePaneMaxWidth = 360.0;

  static bool isCompact(double width) => width < compact;

  static double pageHorizontalPadding(double width) =>
      isCompact(width) ? AppSpacing.md : AppSpacing.lg;
}

/// Material Design 3 motion durations and curves.
abstract final class AppMotion {
  static const Duration enterDuration = Duration(milliseconds: 400);
  static const Duration exitDuration = Duration(milliseconds: 200);
  static const Duration standardDuration = Duration(milliseconds: 300);

  static const Curve emphasizedDecelerate = Curves.easeOutCubic;
  static const Curve emphasizedAccelerate = Curves.easeInCubic;
  static const Curve standard = Curves.easeInOutCubicEmphasized;
}

/// Centralized Material Design 3 theme builder for WatMap.
abstract final class AppTheme {
  static const Color _snowySeed = Color(0xFF1976D2);
  static const Color _sunnySeed = Color(0xFFD97706);

  static Color seedForWeather(Weather weather) {
    return switch (weather) {
      Weather.snowy => _snowySeed,
      Weather.sunny => _sunnySeed,
    };
  }

  static ThemeData light(Weather weather) =>
      _build(weather: weather, brightness: Brightness.light);

  static ThemeData dark(Weather weather) =>
      _build(weather: weather, brightness: Brightness.dark);

  static ThemeData _build({
    required Weather weather,
    required Brightness brightness,
  }) {
    final colorScheme = ColorScheme.fromSeed(
      seedColor: seedForWeather(weather),
      brightness: brightness,
    );

    return ThemeData(
      useMaterial3: true,
      colorScheme: colorScheme,
      pageTransitionsTheme: const PageTransitionsTheme(
        builders: {
          TargetPlatform.android: FadeThroughPageTransitionsBuilder(),
          TargetPlatform.iOS: FadeThroughPageTransitionsBuilder(),
        },
      ),
      appBarTheme: AppBarTheme(
        centerTitle: false,
        backgroundColor: colorScheme.surface,
        foregroundColor: colorScheme.onSurface,
        scrolledUnderElevation: 2,
      ),
      cardTheme: CardThemeData(
        elevation: 0,
        margin: EdgeInsets.zero,
        clipBehavior: Clip.antiAlias,
        color: colorScheme.surfaceContainerLow,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadii.medium),
        ),
      ),
      dividerTheme: DividerThemeData(
        color: colorScheme.outlineVariant,
        thickness: 1,
        space: 1,
      ),
      inputDecorationTheme: InputDecorationTheme(
        border: OutlineInputBorder(
          borderRadius: BorderRadius.circular(AppRadii.small),
        ),
        filled: false,
      ),
      floatingActionButtonTheme: FloatingActionButtonThemeData(
        elevation: 3,
        highlightElevation: 4,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadii.large),
        ),
      ),
      snackBarTheme: SnackBarThemeData(
        backgroundColor: colorScheme.inverseSurface,
        actionTextColor: colorScheme.inversePrimary,
        behavior: SnackBarBehavior.floating,
        shape: RoundedRectangleBorder(
          borderRadius: BorderRadius.circular(AppRadii.extraSmall),
        ),
        contentTextStyle: TextStyle(
          color: colorScheme.onInverseSurface,
        ),
      ),
    );
  }
}
