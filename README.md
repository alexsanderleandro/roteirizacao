# Roteirizacao

Sistema de roteirização e monitoramento de entregas, composto por três aplicações:

- **`desktop/`** — Aplicativo de roteirização (Python 3.13, Kivy/KivyMD). Lê o ERP (SQL Server/PostgreSQL), monta e otimiza rotas, gera PDF e exibe o painel de monitoramento em tempo real.
- **`api/`** — API Central (FastAPI). Único ponto de escrita no banco central, JWT, REST e WebSocket.
- **`mobile/`** — App do motorista (Flutter/Dart). Recebe a rota, registra status e envia posição GPS em tempo real.

Demais pastas:

- **`docs/`** — Arquitetura e modelagem. Comece por [docs/ARQUITETURA.md](docs/ARQUITETURA.md).
- **`infra/`** — Docker (PostgreSQL+PostGIS, OSRM, Nominatim) e deploy.

> Status: **Fase 0 concluída** — esqueleto dos 3 projetos + infra docker + CI gerados.
> Banco central aplicado no Neon (schema em [infra/sql/](infra/sql/)). Próximo: Fase 1 (API base).
> Passo a passo de setup em [SETUP.md](SETUP.md).
>
> Mecanismos de licença (`.key`) e login (`cslogin.xml`) reutilizados dos projetos
> CSCollectLicence/CSCollectManager via *adapter* — o login já foi adaptado em
> [desktop/src/app/infrastructure/auth/](desktop/src/app/infrastructure/auth/).
