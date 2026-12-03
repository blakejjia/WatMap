import 'package:hydrated_bloc/hydrated_bloc.dart';

part 'settings_event.dart';
part 'settings_state.dart';

class SettingsBloc extends HydratedBloc<SettingsEvent, SettingsState> {
  SettingsBloc()
    : super(const SettingsState(weather: Weather.snowy, newUsr: true)) {
    on<NotNewUsr>(_onNotNewUser);
    on<ChangeWeather>(_onChangeWeather);
  }

  void _onChangeWeather(ChangeWeather event, Emitter<SettingsState> emit) {
    emit(state.copyWith(weather: event.weather));
  }

  void _onNotNewUser(NotNewUsr event, Emitter<SettingsState> emit) {
    emit(state.copyWith(newUsr: false));
  }

  @override
  SettingsState? fromJson(Map<String, dynamic> json) {
    try {
      return SettingsState.fromMap(json);
    } catch (_) {
      return null;
    }
  }

  @override
  Map<String, dynamic>? toJson(SettingsState state) {
    try {
      return state.toMap();
    } catch (_) {
      return null;
    }
  }
}
