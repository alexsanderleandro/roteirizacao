import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:roteirizacao_mobile/main.dart';

void main() {
  testWidgets('App sobe e mostra o título', (WidgetTester tester) async {
    await tester.pumpWidget(const ProviderScope(child: RoteirizacaoApp()));
    expect(find.text('Roteirização'), findsOneWidget);
    expect(find.byType(AppBar), findsOneWidget);
  });
}
