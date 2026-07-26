# Roteirizacao

Sistema de roteirização e monitoramento de entregas, composto por três aplicações:

- **`desktop/`** — Aplicativo de roteirização (Python 3.13, PySide6). Lê o ERP (SQL Server/PostgreSQL), monta e otimiza rotas, gera PDF e exibe o painel de monitoramento em tempo real.
- **`api/`** — API Central (FastAPI). Único ponto de escrita no banco central, JWT, REST e WebSocket.
- **`mobile/`** — App do motorista (Flutter/Dart). Recebe a rota, registra status e envia posição GPS em tempo real.

Demais pastas:

- **`docs/`** — Arquitetura e modelagem. Comece por [docs/ARQUITETURA.md](docs/ARQUITETURA.md).
- **`infra/`** — Docker (PostgreSQL+PostGIS, OSRM, Nominatim) e deploy.

## Status

| Fase | Escopo | Situação |
|---|---|---|
| 0 | Fundação: esqueleto dos 3 projetos, infra docker, CI, schema no Neon | ✅ concluída |
| 1 | API base: Alembic, JWT, CRUD rota/entrega | ✅ concluída |
| — | **Auditoria e limpeza** do que existe | ✅ concluída — ver [docs/AUDITORIA-FASE0.md](docs/AUDITORIA-FASE0.md) |
| 2 | Desktop: login e seleção (base → empresas → transportador → cargas) | ⏭️ próxima, aguardando aprovação |
| 3+ | Montagem da rota, PDF, mobile, tempo real | pendente |

A auditoria lista o que foi corrigido, o que ficou parqueado para fases futuras e os pontos que
ainda dependem de validação contra a base real do ERP. Passo a passo de setup em [SETUP.md](SETUP.md).

> Mecanismos de licença (`.key`) e login (`cslogin.xml`) reutilizados dos projetos
> CSCollectLicence/CSCollectManager via *adapter* — o login já foi adaptado em
> [desktop/src/app/infrastructure/auth/](desktop/src/app/infrastructure/auth/).
