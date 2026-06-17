import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import 'core/config.dart';

void main() {
  runApp(const ProviderScope(child: RoteirizacaoApp()));
}

/// App do motorista — Fase 0: shell mínimo. Telas reais entram na Fase 6.
class RoteirizacaoApp extends StatelessWidget {
  const RoteirizacaoApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Roteirização — Motorista',
      theme: ThemeData(colorSchemeSeed: Colors.blue, useMaterial3: true),
      home: const _HomePlaceholder(),
    );
  }
}

class _HomePlaceholder extends StatelessWidget {
  const _HomePlaceholder();

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Roteirização')),
      body: Center(
        child: Text('App do motorista\nAPI: ${AppConfig.apiBaseUrl}',
            textAlign: TextAlign.center),
      ),
    );
  }
}
