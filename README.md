# Roteirizacao

Sistema de roteirização e monitoramento de entregas, composto por três aplicações:

- **`desktop/`** — Aplicativo de roteirização (Python 3.13, Kivy/KivyMD). Lê o ERP (SQL Server/PostgreSQL), monta e otimiza rotas, gera PDF e exibe o painel de monitoramento em tempo real.
- **`api/`** — API Central (FastAPI). Único ponto de escrita no banco central, JWT, REST e WebSocket.
- **`mobile/`** — App do motorista (Flutter/Dart). Recebe a rota, registra status e envia posição GPS em tempo real.

Demais pastas:

- **`docs/`** — Arquitetura e modelagem. Comece por [docs/ARQUITETURA.md](docs/ARQUITETURA.md).
- **`infra/`** — Docker (PostgreSQL+PostGIS, OSRM, Nominatim) e deploy.

> Status: arquitetura proposta, aguardando aprovação antes da geração de código (Fase 0).
> Mecanismos de licença (`.key`) e login (`cslogin.xml`) serão reutilizados dos projetos
> CSCollectLicence/CSCollectManager via *adapter*.
