import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import '../application/delivery_provider.dart';

class DeliveryListScreen extends ConsumerStatefulWidget {
  final String motoristaId;

  const DeliveryListScreen({super.key, required this.motoristaId});

  @override
  ConsumerState<DeliveryListScreen> createState() => _DeliveryListScreenState();
}

class _DeliveryListScreenState extends ConsumerState<DeliveryListScreen> {
  @override
  void initState() {
    super.initState();
    // Carrega a rota ativa assim que a tela inicializa
    Future.microtask(() =>
        ref.read(routeProvider.notifier).loadRoute(widget.motoristaId));
  }

  Color _getStatusColor(String status) {
    switch (status.toUpperCase()) {
      case 'CONCLUIDA':
        return Colors.green;
      case 'EM_ANDAMENTO':
        return Colors.orange;
      case 'CANCELADA':
        return Colors.red;
      default:
        return Colors.grey;
    }
  }

  @override
  Widget build(BuildContext context) {
    final routeState = ref.watch(routeProvider);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Minhas Entregas'),
        backgroundColor: const Color(0xff1A365D),
        foregroundColor: Colors.white,
        actions: [
          IconButton(
            icon: const Icon(Icons.refresh),
            onPressed: () => ref.read(routeProvider.notifier).loadRoute(widget.motoristaId),
          )
        ],
      ),
      body: routeState.isLoading
          ? const Center(child: CircularProgressIndicator())
          : routeState.errorMessage != null
              ? Center(child: Text(routeState.errorMessage!, style: const TextStyle(color: Colors.red)))
              : routeState.activeRoute == null
                  ? const Center(child: Text('Nenhuma rota ativa para hoje.'))
                  : Column(
                      children: [
                        _buildRouteHeader(routeState.activeRoute!),
                        Expanded(
                          child: ListView.builder(
                            itemCount: (routeState.activeRoute!['entregas'] as List).length,
                            itemBuilder: (context, index) {
                              final entrega = routeState.activeRoute!['entregas'][index];
                              return _buildDeliveryCard(entrega);
                            },
                          ),
                        ),
                      ],
                    ),
    );
  }

  Widget _buildRouteHeader(Map<String, dynamic> route) {
    final distKm = (route['distancia_total_m'] ?? 0) / 1000;
    return Container(
      padding: const EdgeInsets.all(16),
      color: Colors.grey[100],
      child: Row(
        mainAxisAlignment: MainAxisAlignment.spaceBetween,
        children: [
          Text('Veículo: ${route['placa_veiculo']}', style: const TextStyle(fontWeight: FontWeight.bold)),
          Text('Distância: ${distKm.toStringAsFixed(1)} km', style: const TextStyle(fontWeight: FontWeight.bold)),
        ],
      ),
    );
  }

  Widget _buildDeliveryCard(Map<String, dynamic> entrega) {
    final status = entrega['status'] ?? 'PENDENTE';
    return Card(
      margin: const EdgeInsets.symmetric(horizontal: 12, vertical: 6),
      child: ListTile(
        leading: CircleAvatar(
          backgroundColor: _getStatusColor(status),
          foregroundColor: Colors.white,
          child: Text('${entrega['sequencia']}'),
        ),
        title: Text(entrega['cliente_nome'] ?? 'Cliente Desconhecido'),
        subtitle: Text('${entrega['endereco']}, ${entrega['numero_end']} - ${entrega['bairro']}'),
        trailing: status == 'PENDENTE'
            ? ElevatedButton(
                onPressed: () => ref.read(routeProvider.notifier).confirmDelivery(
                      entrega['id'].toString(),
                      'EM_ANDAMENTO',
                      'Iniciando deslocamento',
                    ),
                child: const Text('Iniciar'),
              )
            : Container(
                padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 4),
                decoration: BoxDecoration(
                  color: _getStatusColor(status).withAlpha(51), // ~20% de opacidade
                  borderRadius: BorderRadius.circular(4),
                ),
                child: Text(status, style: TextStyle(color: _getStatusColor(status), fontWeight: FontWeight.bold, fontSize: 12)),
              ),
      ),
    );
  }
}