import 'dart:async';
import 'dart:convert';
import 'package:flutter/foundation.dart';
import 'package:geolocator/geolocator.dart';
import 'package:web_socket_channel/io.dart';
import 'package:web_socket_channel/web_socket_channel.dart';

class TelemetryService {
  final String wsBaseUrl;
  WebSocketChannel? _channel;
  StreamSubscription<Position>? _positionSubscription;
  bool _isTracking = false;

  // Variáveis para Geofencing
  String? _targetEntregaId;
  double? _targetLat, _targetLon;
  bool _geofenceTriggered = false;

  TelemetryService({required this.wsBaseUrl});

  /// Inicia a conexão WebSocket e o rastreamento GPS
  void startTracking(String rotaId) {
    if (_isTracking) return;
    
    final wsUrl = '$wsBaseUrl/ws/tracking/$rotaId';
    _channel = IOWebSocketChannel.connect(Uri.parse(wsUrl));
    _isTracking = true;

    // Configura as opções do Geolocator (precisão e distância mínima de atualização)
    const locationSettings = LocationSettings(
      accuracy: LocationAccuracy.high,
      distanceFilter: 10, // Atualiza a cada 10 metros
    );

    _positionSubscription = Geolocator.getPositionStream(locationSettings: locationSettings).listen(
      (Position position) {
        _sendPositionUpdate(position);
      },
      onError: (error) {
        debugPrint("Erro no streaming de posição: $error");
        stopTracking();
      },
    );
  }

  /// Define o alvo para monitoramento de Geofencing (raio de 300m)
  void setGeofenceTarget(String? id, double? lat, double? lon) {
    if (_targetEntregaId != id) {
      _targetEntregaId = id;
      _targetLat = lat;
      _targetLon = lon;
      _geofenceTriggered = false;
    }
  }

  void _checkGeofence(Position pos) {
    if (_targetLat == null || _targetLon == null || _geofenceTriggered) return;

    final double distance = Geolocator.distanceBetween(
        pos.latitude, pos.longitude, _targetLat!, _targetLon!);

    if (distance < 300) { // Raio de 300 metros
      _geofenceTriggered = true;
      _sendGeofenceEvent(pos);
    }
  }

  /// Envia o payload formatado para a API via WebSocket
  void _sendPositionUpdate(Position pos) {
    if (_channel == null) return;

    final payload = {
      "type": "position_update",
      "lat": pos.latitude,
      "lon": pos.longitude,
      "speed": pos.speed,
      "timestamp": DateTime.now().toIso8601String(),
    };

    _checkGeofence(pos);

    try {
      _channel!.sink.add(jsonEncode(payload));
    } catch (e) {
      debugPrint("Erro ao enviar via WebSocket: $e");
      // Implementar lógica de reconexão se necessário
    }
  }

  void _sendGeofenceEvent(Position pos) {
    if (_channel == null || _targetEntregaId == null) return;

    final payload = {
      "type": "geofence_event",
      "entrega_id": _targetEntregaId,
      "event": "ENTRADA_RAIO_CLIENTE",
      "lat": pos.latitude,
      "lon": pos.longitude,
      "timestamp": DateTime.now().toIso8601String(),
    };
    _channel!.sink.add(jsonEncode(payload));
  }

  /// Para o rastreamento e fecha a conexão
  void stopTracking() {
    _positionSubscription?.cancel();
    _positionSubscription = null;
    _channel?.sink.close();
    _channel = null;
    _isTracking = false;
  }

  /// Verifica se o serviço está ativo
  bool get isTracking => _isTracking;

  /// Envia um evento manual (ex: mudança de status da entrega)
  void sendStatusUpdate(Map<String, dynamic> data) {
    if (_channel != null) {
      _channel!.sink.add(jsonEncode(data));
    }
  }
}