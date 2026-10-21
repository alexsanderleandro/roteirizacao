# Roteirizacao

Sistema de roteirização e monitoramento de entregas, composto por três aplicações:

- **`desktop/`** — Aplicativo de roteirização (Python 3.13, PySide6). Lê o ERP (SQL Server), monta a rota com uma parada por endereço, geocodifica, permite ajustar pino e ordem no mapa, grava no banco central e gera o manifesto em PDF. Otimização automática da sequência e painel em tempo real ainda não existem.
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
| 2 | Desktop: login e seleção (base → empresas → transportador → cargas) | ✅ concluída |
| 3 | Desktop: montagem da rota (cards por parada, capacidade do veículo) | ✅ concluída |
| 4 | Desktop: geocodificação + ajuste de pino + reordenação por arraste | ✅ concluída |
| 5 | Desktop: identificação da rota, PDF e gravação no Neon | ✅ concluída |
| — | **Etapa 1 da profissionalização:** correções críticas de segurança e robustez (API e desktop) | ✅ concluída |
| — | **Etapa 2:** fundação de produção — uv.lock, Python 3.13, CI completo, Docker + Render, Sentry, chave de estação por licenciado — ver [docs/DEPLOY.md](docs/DEPLOY.md) | ✅ código pronto; deploy depende das contas |
| — | **Etapa 3:** API do motorista (QR, entrega com foto e assinatura, ocorrências, telemetria) e painel ao vivo — contrato aprovado | ✅ código pronto |
| 6+ | Mobile (app do motorista) — Etapa 4 | pendente |

> A numeração de fases deste README segue a ordem em que o código foi entregue; o roadmap do
> [docs/ARQUITETURA.md](docs/ARQUITETURA.md#8-roadmap-de-desenvolvimento-fases) foi escrito antes
> da Fase 3 e divide o mesmo trabalho de forma um pouco diferente (lá, "Fase 4 — Geo + otimização"
> e "Fase 5 — PDF + GERAR ROTA" correspondem ao que aqui são as Fases 4 e 5).

O app mobile (`mobile/`) ainda é só o shell da Fase 0 (nenhuma tela real); o desktop cobre hoje o
ciclo completo de montar uma rota, geocodificar, ajustar no mapa e gravar no banco central com
manifesto em PDF. A auditoria lista o que foi corrigido, o que ficou parqueado para fases futuras
e os pontos que ainda dependem de validação contra a base real do ERP. Passo a passo de setup em
[SETUP.md](SETUP.md).

> Mecanismos de licença (`.key`) e login (`cslogin.xml`) reutilizados dos projetos
> CSCollectLicence/CSCollectManager via *adapter* — o login já foi adaptado em
> [desktop/src/app/infrastructure/auth/](desktop/src/app/infrastructure/auth/).
