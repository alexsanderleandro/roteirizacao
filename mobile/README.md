# Mobile — Roteirização (Flutter/Dart)

App do motorista: recebe a rota atribuída, registra status de entrega e envia
posição GPS em tempo real. Clean Architecture + Riverpod.

## Estrutura

```
lib/
├─ core/             # config (dart-define), tema, erros
├─ domain/           # entidades, enums (sem Flutter)
├─ application/      # providers/notifiers (riverpod), casos de uso
├─ infrastructure/   # dio client, websocket, geolocator, secure storage
└─ presentation/     # telas (login, rota, mapa, status)
```

## Rodar

```bash
flutter pub get
flutter run --dart-define=API_BASE_URL=http://10.0.2.2:8000 \
            --dart-define=WS_BASE_URL=ws://10.0.2.2:8000
```

> `10.0.2.2` é o host da máquina vista pelo emulador Android. Em iOS/desktop use
> `127.0.0.1`. Geração de código (freezed/json): `dart run build_runner build`.

> **Nota:** a Fase 0 entrega só o shell (`lib/`, `pubspec.yaml`, teste). Os
> diretórios nativos `android/` e `ios/` são gerados com `flutter create .`
> dentro desta pasta na Fase 6 (não versionados ainda).

## Qualidade

```bash
flutter analyze
flutter test
```
