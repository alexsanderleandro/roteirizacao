import 'package:dio/dio.dart';

class DeliveryRepository {
  final Dio _dio;
  final String baseUrl;

  DeliveryRepository(this._dio, {required this.baseUrl});

  /// Obtém a rota ativa atual do motorista autenticado
  Future<Map<String, dynamic>?> fetchActiveRoute(String motoristaId) async {
    try {
      final response = await _dio.get('$baseUrl/rotas/motorista/$motoristaId');
      if (response.statusCode == 200) {
        return response.data as Map<String, dynamic>;
      }
    } on DioException catch (e) {
      if (e.response?.statusCode == 404) {
        return null; // Nenhuma rota ativa pendente
      }
      rethrow;
    }
    return null;
  }

  /// Envia a transição de status de uma entrega com o snapshot de coordenadas GPS
  Future<bool> updateDeliveryStatus({
    required String entregaId,
    required String status,
    double? latitude,
    double? longitude,
    String? observacao,
  }) async {
    final response = await _dio.patch(
      '$baseUrl/rotas/entregas/$entregaId/status',
      data: {
        'status': status,
        'latitude': latitude,
        'longitude': longitude,
        'observacao': observacao,
      },
    );
    
    if (response.statusCode == 200 && response.data['status'] == 'sucesso') {
      return true;
    }
    return false;
  }
}