# API Central — Roteirização (FastAPI)

Único ponto de escrita no banco central. Clean Architecture, JWT, REST + WebSocket.

## Estrutura

```
src/app/
├─ core/             # config (pydantic-settings), logging estruturado
├─ domain/           # entidades, enums, regras puras (sem framework)
├─ application/      # casos de uso, ports (interfaces), DTOs
├─ infrastructure/   # SQLAlchemy (db/base, db/models), repos, clients OSRM/Nominatim, JWT
└─ presentation/     # routers REST, WebSocket, schemas Pydantic
alembic/             # migrações (env.py usa MIGRATION_DATABASE_URL — endpoint DIRECT)
tests/
```

## Rodar local

```bash
uv sync                             # Python 3.13 + dependências do uv.lock
copy .env.example .env              # preencha as connection strings do Neon
uv run uvicorn app.main:app --reload
```

- Liveness: <http://127.0.0.1:8000/health>
- Readiness (checa o banco): <http://127.0.0.1:8000/health/db>
- Swagger: <http://127.0.0.1:8000/docs>

## Qualidade

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest --cov
```

## Licenciados e chaves de estação

Cada instalação do desktop se autentica com uma chave própria, ligada a um **licenciado**
(quem tem a licença). O token só enxerga os tenants desse licenciado. Administração:

```bash
uv run python -m app.cli --help
```

Detalhes e passo a passo em [docs/DEPLOY.md](../docs/DEPLOY.md#3-chaves-de-estação-cli).

## App do motorista

Contrato aprovado na Etapa 3. O motorista entra pelo QR do manifesto (`POST /motorista/acesso`)
e recebe um token que só enxerga aquela rota. Toda ação que muda estado exige o cabeçalho
`Idempotency-Key`: reenviar a mesma ação devolve a resposta guardada, sem gravar de novo.

| Endpoint | Quem | O que faz |
|---|---|---|
| `POST /motorista/acesso` | público (limite de tentativas) | código do QR → token da rota |
| `GET /motorista/rota` | app | paradas na ordem do desktop |
| `POST /motorista/rota/iniciar` · `/finalizar` | app | finalizar exige desfecho em toda parada |
| `POST /motorista/paradas/{n}/chegada` · `/concluir` | app | concluir exige foto e assinatura |
| `POST /motorista/entregas/{id}/ocorrencia` | app | ausente/fechado não encerram; os demais viram `NAO_ENTREGUE` |
| `POST /motorista/comprovantes/{id}/envio` · `/confirmar` | app | URL assinada para o B2 e conferência do arquivo |
| `POST /motorista/telemetria` | app | posições em lote; guarda 1 a cada 30 s |
| `POST /rotas/{id}/acesso` | estação | código novo; desliga o antigo |
| `GET /painel/rotas?data=` · `/rotas/{id}/trajeto` · `/entregas/{id}/comprovantes` | estação | acompanhamento |
| `WS /ws/painel` | estação (token na 1ª mensagem) | eventos ao vivo |
| `POST /admin/manutencao` | `X-Admin-Chave` | limpeza diária |

Os testes de integração do fluxo completo ficam em `tests/integracao/` e rodam no CI contra
PostGIS (`INTEGRACAO=1`).

## Imagem e deploy

`Dockerfile` (multi-stage com uv, usuário não-root) e o [render.yaml](../render.yaml) na
raiz. Roteiro completo em [docs/DEPLOY.md](../docs/DEPLOY.md).

## Alembic

Banco **novo** (local, CI, outro projeto Neon): `uv run alembic upgrade head` cria tudo.
Em produção as migrações rodam pelo workflow **Migrar banco (Neon)** do GitHub Actions.

### Histórico — baseline (stamp)

O Neon atual recebeu o schema à mão (via `infra/sql/001_schema.sql`) e foi alinhado ao
Alembic por *stamp* da baseline:

```bash
# .env preenchido com MIGRATION_DATABASE_URL (endpoint DIRECT, sem -pooler)
alembic stamp 0001
alembic current        # deve mostrar 0001 (head)
```

Se estiver na raiz do repositorio, use a venv da API e o `alembic.ini` da raiz:

```bash
.\api\.venv\Scripts\python.exe -m alembic current
.\api\.venv\Scripts\python.exe -m alembic stamp 0001
```

> ⚠️ Isso vale só para a **0001** (o baseline, já aplicado manualmente via
> `infra/sql/001_schema.sql` — rodar o `upgrade()` dela de novo recriaria o schema do zero).
> As migrações seguintes (**0002+**) são incrementais de verdade: rode
> `alembic upgrade head` normalmente para aplicá-las contra o Neon.

Mudanças de schema: altere `infrastructure/db/models.py` e gere a migração com
`uv run alembic revision --autogenerate -m "..."` — **revise o arquivo gerado** antes de
commitar.

## Migrações aplicadas

| Rev. | O que mudou |
|---|---|
| 0001 | Baseline — schema completo (stamp, não upgrade) |
| 0002 | `geo_accuracy` ganha o valor `RUA` (faltava no enum original) |
| 0003 | `rota.criado_por_nome` e `rota.estacao` — rastreabilidade sem FK para `usuario_painel` |
| 0004 | `rota.idempotency_key` — reenviar `POST /rotas` após timeout não duplica a rota |
| 0005 | `licenciado` + `estacao_chave`; `tenant_origem.licenciado_id` (escopo por cliente do produto) |
| 0006 | App do motorista: `rota_acesso`, `sessao_motorista`, `ocorrencia`, `comprovante`, `requisicao_idempotente`; dados do cliente e recebedor em `entrega`; status `NAO_ENTREGUE` |
