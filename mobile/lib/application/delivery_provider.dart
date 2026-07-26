import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:geolocator/geolocator.dart';
import 'package:dio/dio.dart';
import '../core/config.dart';
import '../infrastructure/repositories/delivery_repository.dart';
import '../infrastructure/services/telemetry_service.dart';

/// Estado da rota ativa no mobile
class RouteState {
  final Map<String, dynamic>? activeRoute;
  final bool isLoading;
  final String? errorMessage;

  RouteState({this.activeRoute, this.isLoading = false, this.errorMessage});

  RouteState copyWith({Map<String, dynamic>? activeRoute, bool? isLoading, String? errorMessage}) {
    return RouteState(
      activeRoute: activeRoute ?? this.activeRoute,
      isLoading: isLoading ?? this.isLoading,
      errorMessage: errorMessage ?? this.errorMessage,
    );
  }
}

class RouteNotifier extends StateNotifier<RouteState> {
  final DeliveryRepository _repository;
  final TelemetryService _telemetryService;

  RouteNotifier(this._repository, this._telemetryService) : super(RouteState());

  @override
  void dispose() {
    _telemetryService.stopTracking();
    super.dispose();
  }

  Future<void> loadRoute(String motoristaId) async {
    state = state.copyWith(isLoading: true, errorMessage: null);
    try {
      final route = await _repository.fetchActiveRoute(motoristaId);
      state = state.copyWith(activeRoute: route, isLoading: false);
      
      // Inicia telemetria se houver rota ativa
      if (route != null && route['id'] != null) {
        _telemetryService.startTracking(route['id'].toString());
        _updateGeofenceTarget(route);
      }
    } catch (e) {
      state = state.copyWith(isLoading: false, errorMessage: e.toString());
    }
  }

  void _updateGeofenceTarget(Map<String, dynamic> route) {
    // Busca a primeira entrega que está "EM_ANDAMENTO" para monitorar o geofence
    final entregas = route['entregas'] as List? ?? [];
    final target = entregas.firstWhere(
      (e) => e['status'] == 'EM_ANDAMENTO',
      orElse: () => null,
    );

    if (target != null && target['latitude'] != null) {
      _telemetryService.setGeofenceTarget(
        target['id'].toString(),
        target['latitude'],
        target['longitude'],
      );
    } else {
      _telemetryService.setGeofenceTarget(null, null, null);
    }
  }

  Future<void> confirmDelivery(String entregaId, String status, String? obs) async {
    if (state.activeRoute == null) return;

    try {
      // Captura posição atual para auditoria (ADR-07)
      final Position position = await Geolocator.getCurrentPosition();
      
      final success = await _repository.updateDeliveryStatus(
        entregaId: entregaId,
        status: status,
        latitude: position.latitude,
        longitude: position.longitude,
        observacao: obs,
      );

      if (success) {
        // Envia atualização imediata via WS para o painel de monitoramento
        _telemetryService.sendStatusUpdate({
          "type": "status_update",
          "entrega_id": entregaId,
          "status": status,
          "timestamp": DateTime.now().toIso8601String(),
        });

        // Recarrega a rota para atualizar a UI
        loadRoute(state.activeRoute!['motorista_id'] ?? "");
      }
    } catch (e) {
      state = state.copyWith(errorMessage: "Erro ao confirmar: $e");
    }
  }
}

/// Cliente HTTP compartilhado.
final dioProvider = Provider<Dio>((ref) => Dio());

final deliveryRepositoryProvider = Provider<DeliveryRepository>(
  (ref) => DeliveryRepository(ref.watch(dioProvider), baseUrl: AppConfig.apiBaseUrl),
);

final telemetryServiceProvider = Provider<TelemetryService>((ref) {
  final service = TelemetryService(wsBaseUrl: AppConfig.wsBaseUrl);
  ref.onDispose(service.stopTracking);
  return service;
});

/// Estado da rota ativa do motorista.
final routeProvider = StateNotifierProvider<RouteNotifier, RouteState>(
  (ref) => RouteNotifier(
    ref.watch(deliveryRepositoryProvider),
    ref.watch(telemetryServiceProvider),
  ),
);