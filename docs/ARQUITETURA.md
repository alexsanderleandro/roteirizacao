# Sistema de Roteirização e Monitoramento de Entregas — Análise Arquitetural

> **Status:** Proposta para aprovação. Nenhum código de aplicação foi gerado ainda.
> **Versão do documento:** 0.1 — 2026-06-15
> **Autor:** Arquitetura (proposta)

Este documento contém a análise arquitetural completa solicitada **antes** da geração de
código: riscos, desafios, custos, tecnologias, modelagem do banco central, comunicação entre
sistemas e cronograma. A geração da base de código só inicia após aprovação.

---

## 1. Visão Geral

Três aplicações independentes, comunicação centralizada pela API.

```
            ┌──────────────────────────────────────────────────────────────┐
            │                        ERP (cliente)                          │
            │   SQL Server / PostgreSQL on-premise — MÚLTIPLOS bancos        │
            │   Cargas · NotaSaida · NotaSaidaAdicionaisNFe ·               │
            │   Transportadores · SerieNotaFiscal · Usuarios                 │
            └───────────────▲──────────────────────────────────────────────┘
                            │ (somente leitura, por banco/empresa)
                            │
            ┌───────────────┴───────────────┐
            │      DESKTOP (Kivy/KivyMD)     │   Operador / Gerente
            │  - Licença .key                │
            │  - Login (cslogin.xml + ERP)   │
            │  - Multi-banco / multi-empresa │
            │  - Montagem e otimização rota  │
            │  - Drag & drop / PDF           │
            │  - Painel tempo real (mapa)    │
            └───────┬───────────────▲────────┘
                    │ HTTPS (REST)  │ WebSocket (telemetria/eventos)
                    │               │
            ┌───────▼───────────────┴────────┐         ┌────────────────────┐
            │       API CENTRAL (FastAPI)     │◄───────►│  OSRM  /  Nominatim │
            │  - JWT · REST · WebSocket       │ HTTP    │  (rota / geocode)   │
            │  - SQLAlchemy + Alembic         │         └────────────────────┘
            │  - Camada de domínio (rotas,    │
            │    entregas, telemetria)        │
            └───────┬───────────────▲────────┘
                    │               │
            ┌───────▼───────────────┴────────┐
            │   BANCO CENTRAL (PostgreSQL)    │
            │   Nuvem: Azure DB / AWS RDS / VM│
            └─────────────────────────────────┘
                    ▲               │
                    │ REST + WS     │ push de posição GPS / status
            ┌───────┴───────────────▼────────┐
            │      MOBILE (Flutter/Dart)      │   Motorista
            │  flutter_map · geolocator · dio │
            │  websocket · riverpod           │
            └─────────────────────────────────┘
```

**Princípio central:** o ERP é a **fonte da verdade dos dados de origem** (cargas, notas,
transportadores) e é lido somente pelo Desktop. O **Banco Central** é a fonte da verdade do
**ciclo de vida operacional** (rota gerada, sequência, status de entrega, telemetria GPS). Não
há escrita do sistema no ERP do cliente — reduz risco e responsabilidade.

---

## 2. Decisões Arquiteturais (ADRs resumidos)

| # | Decisão | Justificativa |
|---|---------|---------------|
| ADR-01 | **Clean Architecture** nos três apps (domain → application → infrastructure → presentation) | Desacopla regra de negócio de Kivy/FastAPI/Flutter; permite testes e troca de banco. |
| ADR-02 | API é o **único** ponto de escrita no Banco Central | Mobile e Desktop nunca acessam o banco nuvem direto. Segurança e versionamento de schema. |
| ADR-03 | Desktop lê o ERP **direto** (read-only), não via API | A API não tem acesso aos bancos on-premise dos clientes; o Desktop já roda na rede do cliente. |
| ADR-04 | **PostgreSQL** no banco central, com PostGIS para geo | Consultas espaciais (proximidade, bounding box do mapa), índices GiST. |
| ADR-05 | Geocodificação com **cache persistente** | Nominatim tem rate limit (1 req/s público). Cache evita reprocessar CEP/endereço repetidos. |
| ADR-06 | **OSRM self-hosted** para otimização/trip | Sem custo por requisição, sem limite. Google Maps só se houver necessidade técnica comprovada. |
| ADR-07 | Telemetria via **WebSocket** + persistência assíncrona | Tempo real para o painel; histórico para auditoria/relatórios. |
| ADR-08 | Multi-tenant **lógico** (coluna `tenant`/origem) no banco central | Centenas de usuários; isola dados por banco-ERP + empresa sem múltiplos bancos físicos. |
| ADR-09 | Reúso do mecanismo de **licença .key** e **cslogin.xml** existentes via *adapter* | Preserva compatibilidade; abstração `ILicenseValidator` permite futura validação online. |
| ADR-10 | **JWT** com refresh token; escopos distintos (operador, gerente, motorista) | Autorização por perfil; motorista só vê a própria rota. |

---

## 3. Riscos e Desafios

### 3.1 Técnicos
| Risco | Impacto | Mitigação |
|-------|---------|-----------|
| **Ausência de lat/lng no ERP** — só CEP/Endereço/Número | Alto | Geocodificação + cache + fila; revisão manual no Desktop quando geocode falhar (pin arrastável). |
| **Qualidade de endereço** (CEP errado, sem número) | Alto | Estratégia em camadas: endereço completo → CEP → centro do município; sinalizar confiança (`accuracy`). |
| **Rate limit do Nominatim público** (1 req/s) | Médio | Cache agressivo + Nominatim self-hosted no roadmap (Fase 3) para volume. |
| **OSRM com restrições reais de tráfego limitadas** | Médio | OSRM otimiza distância/tempo e sentido de via via perfil; restrições dinâmicas não são cobertas — documentar limite. Reordenação manual (drag&drop) cobre exceções. |
| **GPS mobile drenando bateria / conexão instável** | Alto | Throttle adaptativo (parado vs movimento), buffer offline com reenvio, WebSocket com reconexão e fila local. |
| **Múltiplos bancos ERP heterogêneos** (SQL Server e PostgreSQL) | Médio | Camada de repositório por dialeto via SQLAlchemy; queries parametrizadas; abstração `ErpDataSource`. |
| **Concorrência (centenas simultâneos) na API** | Médio | FastAPI async, pool de conexões, WebSocket escalável (Redis pub/sub no roadmap), índices adequados. |
| **Kivy não é nativo para mapas** | Médio | Mapa via `kivy_garden.mapview` (tiles OSM) ou WebView embutida com Leaflet; avaliar na Fase 5. |

### 3.2 Negócio / Conformidade
- **LGPD:** o PDF e telas ocultam dados sensíveis (documento, telefone do cliente conforme perfil). Histórico de GPS do motorista é dado pessoal — definir retenção e finalidade (monitoramento de jornada). Necessário consentimento/política.
- **Licenciamento:** reúso do `.key` mantém modelo comercial atual; abstração permite SaaS/online no futuro.
- **Disponibilidade:** API central torna-se ponto único — exige backup, monitoramento e plano de indisponibilidade (Desktop deve degradar com mensagem clara).

### 3.3 Principais desafios de implementação (ordem de ataque)
1. Geocodificação confiável a partir de endereço fiscal sujo.
2. Tempo real fim-a-fim (mobile → API → desktop) com reconexão.
3. Integração de leitura multi-banco/multi-empresa no ERP.
4. UX de drag&drop + recálculo de rota no Kivy.

---

## 4. Tecnologias Recomendadas (confirmação da stack)

A stack obrigatória que você definiu está **aprovada e adequada**. Ajustes/adições propostos:

| Camada | Obrigatório (mantido) | Adição recomendada | Motivo |
|--------|----------------------|--------------------|--------|
| Desktop | Python 3.13, Kivy/KivyMD, SQLAlchemy, pyodbc, psycopg, ReportLab | `kivy_garden.mapview`, `httpx`, `pydantic`, `structlog`, `pytest` | mapa, cliente HTTP async, validação, logs estruturados, testes |
| API | FastAPI, SQLAlchemy, Alembic, JWT, WebSocket, Swagger/OpenAPI | `pydantic-settings`, `python-jose`/`pyjwt`, `passlib`, `structlog`, `PostGIS`, `pytest`+`httpx` | config, auth, geo, testes |
| Mobile | Flutter/Dart, flutter_map, geolocator, websocket, dio, provider/riverpod | `freezed`+`json_serializable`, `flutter_secure_storage`, `background_location` | DTOs imutáveis, token seguro, GPS em background |
| Infra | PostgreSQL nuvem | Docker, OSRM container, Nominatim (Fase 3), Redis (Fase 6 escala WS), Nginx/traefik | deploy reproduzível, escala |

**Google Maps:** mantido fora. Só entra com justificativa técnica (ex.: roteirização com trânsito em tempo real que OSRM não cobre).

---

## 5. Modelagem do Banco Central (PostgreSQL + PostGIS)

Escopo: **somente** o ciclo operacional. Dados do ERP são copiados como *snapshot* no momento da geração da rota (desnormalizado por design — a rota é um documento imutável daquele instante).

### 5.1 Diagrama lógico
```
tenant_origem 1───* rota 1───* entrega 1───* entrega_status_hist
                       │                 *
                       │                 └──* (snapshot de nota)
                       1
                       └───* posicao_veiculo
geocode_cache (independente)
motorista 1───* device · motorista 1───* rota (atribuição)
usuario_painel (operador/gerente)
```

### 5.2 Tabelas

**`tenant_origem`** — identifica a origem dos dados (banco ERP + empresa).
| Coluna | Tipo | Notas |
|--------|------|-------|
| id | uuid PK | |
| banco_ref | varchar | identificador do banco no cslogin.xml |
| cod_empresa | int | CodEmpresa do ERP |
| nome_empresa | varchar | |
| ativo | bool | |
| criado_em | timestamptz | |
| *unique* | (banco_ref, cod_empresa) | |

**`usuario_painel`** — usuários do Desktop (autenticados via ERP, espelhados aqui p/ auditoria e JWT).
| id uuid PK · login varchar · nome varchar · perfil enum(operador,gerente,admin) · ativo bool · criado_em timestamptz |

**`motorista`**
| id uuid PK · nome · documento (mascarável) · telefone (mascarável) · ativo bool · criado_em |

**`device`** — dispositivo do motorista (para push/token).
| id uuid PK · motorista_id FK · plataforma enum(android,ios) · push_token · ultimo_login timestamptz |

**`rota`**
| Coluna | Tipo | Notas |
|--------|------|-------|
| id | uuid PK | |
| tenant_id | uuid FK | origem |
| codigo | serial/varchar | número legível |
| placa_veiculo | varchar | Transportadores.PlacaVeiculo |
| transportador_nome | varchar | snapshot |
| motorista_id | uuid FK null | atribuição |
| data_abertura | date | Cargas.DataAbertura (filtro) |
| status | enum | `RASCUNHO, ROTA_GERADA, EM_ANDAMENTO, CONCLUIDA, CANCELADA` |
| distancia_total_m | int | do OSRM |
| tempo_estimado_s | int | do OSRM |
| geometria | geometry(LineString,4326) | polyline da rota (PostGIS) |
| criado_por | uuid FK usuario_painel | |
| criado_em / atualizado_em | timestamptz | |

Índices: `(tenant_id, data_abertura)`, `(placa_veiculo, data_abertura)`, `(status)`, `(motorista_id, status)`.

**`entrega`** — uma por NotaSaida (origem do card).
| Coluna | Tipo | Notas |
|--------|------|-------|
| id | uuid PK | |
| rota_id | uuid FK | |
| sequencia | int | ordem otimizada/ajustada (drag&drop) |
| sequencia_original | int | rastreabilidade da otimização |
| cod_carga | int | Cargas.CodCarga (snapshot) |
| cod_empresa | int | snapshot |
| numero_nota | varchar | NotaSaida.Numero |
| num_pedido | varchar | NotaSaida.NumPedido |
| nfe_tipo_serie | int | 12/18 → NFe |
| nfe_chave_acesso | varchar null | status "Autorizada" se ≠ '' |
| cep / endereco / numero_end | varchar | NotaSaidaAdicionaisNFe |
| latitude / longitude | double | resultado geocode |
| geo_accuracy | enum | `EXATO, CEP, MUNICIPIO, MANUAL, FALHOU` |
| geo_provider | varchar | nominatim/manual |
| status | enum | `PENDENTE, EM_ANDAMENTO, CONCLUIDA, CANCELADA` |
| criado_em / atualizado_em | timestamptz | |

Índices: `(rota_id, sequencia)`, `(rota_id, status)`, `GIST(geog)` (ponto), `(cep)`.

**`entrega_status_hist`** — auditoria de cada mudança (exigência do escopo).
| id bigserial PK · entrega_id FK · status enum · latitude · longitude · ocorrido_em timestamptz · origem enum(mobile,painel,sistema) · observacao text |

**`posicao_veiculo`** — telemetria GPS (alto volume).
| id bigserial PK · rota_id FK · motorista_id FK · posicao geography(Point,4326) · velocidade · direcao · precisao_m · capturado_em timestamptz · recebido_em timestamptz |

Particionamento por tempo (`capturado_em`) no roadmap (volume alto). Índice `GIST(posicao)`, `(rota_id, capturado_em)`.

**`geocode_cache`** — chave de endereço normalizado → coordenada.
| id uuid PK · hash_endereco varchar unique · cep · endereco · numero · latitude · longitude · accuracy enum · provider · criado_em · ult_uso |

### 5.3 Retenção / LGPD
- `posicao_veiculo`: reter N dias (config, ex.: 90) e agregar/descartar.
- Máscara de `documento`/`telefone` por perfil na serialização (Pydantic) e no PDF.

---

## 6. Comunicação entre Sistemas

### 6.1 ERP → Desktop (read-only)
- SQLAlchemy com engine por banco (dialeto SQL Server via pyodbc / PostgreSQL via psycopg).
- Queries por **banco + lista de empresas** selecionados.
- Fluxo de montagem: `Cargas` (DataAbertura, PlacaTransportador) → `NotaSaida` (Situacao='F', CodCarga, CodEmpresa) → `NotaSaidaAdicionaisNFe` (CEP/Endereco/NumeroEnd) → `SerieNotaFiscal` (TipoSerie 12/18 → NFe; NFEChaveAcesso ≠ '' → Autorizada).

### 6.2 Desktop → API (REST/HTTPS)
- Autenticação: login local (cslogin.xml + ERP Usuarios: `InativoSN=false`, empresa em `EmpresasAutorizado` formato `,2,4,8,`) → troca por **JWT** da API.
- `POST /rotas` (GERAR ROTA): envia snapshot completo da rota + entregas + sequência + geometria.
- `GET /rotas/{id}/tempo-real` e **WebSocket** `/ws/painel` para posição/status ao vivo.

### 6.3 Mobile ↔ API
- `POST /auth/login` (motorista) → JWT.
- `GET /motorista/rotas` rota atribuída.
- `PATCH /entregas/{id}/status` (PENDENTE→EM_ANDAMENTO→CONCLUIDA/CANCELADA) com lat/lng/hora.
- **WebSocket** `/ws/telemetria`: push contínuo de posição GPS (com buffer offline e reenvio).

### 6.4 API → Serviços de geo
- Nominatim (geocode) e OSRM (`/trip` para otimização, `/route` para geometria). Geocode pode ocorrer no Desktop (mais próximo do operador para correção manual) **ou** na API — proposta: **Desktop dispara, API valida e persiste cache compartilhado**. (Ponto a decidir — ver §10.)

### 6.5 Contratos
- DTOs Pydantic na API; espelho em `freezed` no Flutter; dataclasses/pydantic no Desktop.
- OpenAPI/Swagger gerado automaticamente; client Dart pode ser gerado do schema.

---

## 7. Estrutura de Diretórios (proposta)

```
Roteirizacao/
├─ Roteirizacao.code-workspace
├─ docs/                      # arquitetura, ADRs, modelagem
├─ infra/                     # docker-compose (postgres+postgis, osrm, nominatim), nginx
│
├─ api/                       # FastAPI — Clean Architecture
│  ├─ src/app/
│  │  ├─ domain/              # entidades, value objects, enums, regras puras
│  │  ├─ application/         # casos de uso, ports (interfaces), DTOs
│  │  ├─ infrastructure/      # SQLAlchemy models, repos, OSRM/Nominatim clients, JWT
│  │  ├─ presentation/        # routers REST, websocket, schemas Pydantic
│  │  └─ core/                # config, logging estruturado, i18n, erros
│  ├─ alembic/                # migrações
│  └─ tests/
│
├─ desktop/                   # Kivy/KivyMD — Clean Architecture
│  ├─ src/app/
│  │  ├─ domain/
│  │  ├─ application/         # casos de uso (montar rota, otimizar, gerar PDF)
│  │  ├─ infrastructure/      # ERP repos (SQL Server/PG), licença, cslogin, API client, ReportLab
│  │  │  ├─ erp/
│  │  │  ├─ licensing/        # adapter do .key existente + ILicenseValidator
│  │  │  └─ auth/             # adapter cslogin.xml existente
│  │  ├─ presentation/        # telas Kivy (login, painel, mapa, cards)
│  │  └─ core/
│  └─ tests/
│
└─ mobile/                    # Flutter/Dart
   └─ lib/
      ├─ domain/
      ├─ application/         # providers/notifiers (riverpod)
      ├─ infrastructure/      # dio client, websocket, geolocator, secure storage
      └─ presentation/        # telas (rota, mapa, status)
```

---

## 8. Roadmap de Desenvolvimento (fases)

| Fase | Entrega | Principais itens | Depende de |
|------|---------|------------------|------------|
| **0 — Fundação** | Esqueleto dos 3 projetos, CI, infra docker | estrutura Clean Arch, lint/format/test, docker-compose (PG+PostGIS, OSRM) | — |
| **1 — API base** | API + banco central + auth | migrações Alembic, JWT, CRUD rota/entrega, Swagger, logs, testes | Fase 0 |
| **2 — Desktop: licença + login** | Boot do Desktop | **adapter do .key existente**, `ILicenseValidator`, **cslogin.xml**, login multi-banco/multi-empresa, validação `Usuarios` | arquivos legados fornecidos |
| **3 — Desktop: montagem de rota** | Cards de entrega | leitura ERP (Cargas→NotaSaida→Adicionais), filtros (data/placa), cards, status NFe | Fase 2 |
| **4 — Geo + otimização** | Rota otimizada | geocode + cache, OSRM trip, ordenação automática, drag&drop, recálculo | Fase 3 |
| **5 — PDF + GERAR ROTA** | Rota persistida | ReportLab (layout corporativo, QR, máscara LGPD), `POST /rotas`, status ROTA_GERADA | Fases 1,4 |
| **6 — Mobile** | App motorista | login, recebimento de rota, mapa, status de entrega, push GPS + WS | Fase 1 |
| **7 — Tempo real fim-a-fim** | Painel ao vivo | WS API, painel mapa no Desktop, histórico posição/status | Fases 5,6 |
| **8 — Escala + observabilidade** | Produção | Redis p/ WS, particionamento posicao_veiculo, métricas, retenção LGPD | Fase 7 |
| **9 — i18n + validação online** | Comercial | i18n ativada, licença online via abstração, hardening | — |

Estimativa de ordem de grandeza (1 dev full-stack sênior): **Fases 0–5 ≈ núcleo desktop+API; 6–7 ≈ mobile+tempo real; 8–9 ≈ produção/comercial.** Cronograma detalhado em dias/sprints será fechado após definição de equipe — ver §10.

---

## 9. Custos (ordem de grandeza, mensal)

| Item | Opção econômica | Opção robusta |
|------|-----------------|---------------|
| Banco PostgreSQL nuvem | VM pequena c/ PG self-managed (~US$ 15–40) | Azure DB / RDS gerenciado (~US$ 60–200) |
| API (container) | 1 VM compartilhada | App Service / ECS autoescala |
| OSRM | container na mesma VM (região do país, ~poucos GB RAM) | VM dedicada por região de mapa |
| Nominatim self-hosted | Fase 3, opcional (uso de RAM/disco alto) | VM dedicada |
| Push (FCM/APNs) | gratuito (FCM) | — |
| **Sem custo por requisição** de mapa/rota (OSRM/Nominatim próprios) | ✔ | ✔ |

Custo principal é **infra de VM + banco**. OSM/OSRM evitam taxas por chamada de mapas pagos.

---

## 10. Decisões em Aberto (preciso da sua definição)

1. **Banco central — nuvem alvo inicial:** Azure Database, AWS RDS ou VM com PostgreSQL self-managed? (afeta infra/IaC da Fase 0).
2. **Geocodificação — onde executar:** no Desktop (melhor p/ correção manual do operador) ou na API (cache compartilhado central)? Proposta atual: Desktop dispara + API persiste cache.
3. **Autenticação do motorista:** cadastro de motorista é feito no Desktop/painel, ou os motoristas já existem em alguma tabela do ERP (`Transportadores`/outra)?
4. **Identidade visual do PDF e do app** (logo, cores) — existe manual de marca?
5. **Idiomas do i18n** além de pt-BR (es, en?) — para já estruturar os catálogos.
6. **Retenção do histórico GPS** (dias) para política LGPD.

---

## 11. Próximo Passo

Após sua **aprovação desta arquitetura** (e respostas da §10), inicio a **Fase 0**: gerar a base
de código dos três projetos (pastas, classes, interfaces, modelos, DTOs, serviços, repositórios),
infra docker e migrações iniciais — sem reescrever os mecanismos legados de licença/login, que
serão integrados via *adapter* quando você fornecer os arquivos.
