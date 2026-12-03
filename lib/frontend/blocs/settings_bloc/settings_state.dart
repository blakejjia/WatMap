part of 'settings_bloc.dart';

enum Weather { sunny, snowy }

class SettingsState {
  final bool newUsr;
  final Weather weather;

  const SettingsState({required this.newUsr, required this.weather});

  factory SettingsState.fromMap(Map<String, dynamic> map) {
    return SettingsState(
      newUsr: map['newUsr'] as bool? ?? true,
      weather: Weather.values.firstWhere(
        (e) => e.name == map['weather'],
        orElse: () => Weather.snowy,
      ),
    );
  }

  Map<String, dynamic> toMap() {
    return {'newUsr': newUsr, 'weather': weather.name};
  }

  SettingsState copyWith({bool? newUsr, Weather? weather}) {
    return SettingsState(
      newUsr: newUsr ?? this.newUsr,
      weather: weather ?? this.weather,
    );
  }
}
