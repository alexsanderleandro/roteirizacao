# Auditoria — Fase 0

Data: 2026-07-25 · Escopo: todo o repositório (`api/`, `desktop/`, `mobile/`, `infra/`, `docs/`)

Este relatório responde ao checklist da seção 6 do `README.md` e registra o que foi
corrigido nesta fase, o que ficou parqueado e o que precisa de decisão sua.

---

## 1. Checklist do README — item a item

| # | Item | Situação antes | O que foi feito |
|---|---|---|---|
| 1 | Tela de seleção de base lê o XML certo e trata erro se o arquivo não existir? | Parcial | ✅ Corrigido — ver §2.1 |
| 2 | Login persiste usuário e valida senha contra a tabela certa? | Parcial | ✅ Corrigido — ver §2.2 e §2.3 |
| 3 | Filtro de empresas por `EmpresasAutorizado` parseia a string corretamente? | **Não existe** | ⏭️ Fase 2 — ver §4.1 |
| 4 | Filtro de cargas por transportador bate com `placatransportador`? | **Não existe** | ⏭️ Fase 2 — ver §4.2 |
| 5 | Lógica de endereço (`codendereco` 0 vs >0) está implementada? | **Não existia** | ✅ Implementada — ver §2.5 |
| 6 | Existe algo hardcoded ou de teste que precisa sair? | Sim, vários | ⚠️ Parcial — ver §3 |
| 7 | O que foi feito sem necessidade e pode ser removido? | Sim | ✅ Removido/parqueado — ver §2.6 e §5 |

---

## 2. Corrigido nesta fase

### 2.1 Descoberta do `cslogin.xml`
`get_cslogin_path()` retornava `None` quando o caminho informado não existia, **sem tentar
os caminhos padrão**. Como o default de `CSLOGIN_XML_PATH` é `./cslogin.xml` (que raramente
existe na instalação real), passar a configuração quebraria a descoberta do arquivo real em
`C:\ceosoftware`. Agora o caminho informado tem prioridade e os padrões entram como fallback.

`read_cslogin()` também passou a tratar `OSError` (arquivo sem permissão / em uso), não só
`ET.ParseError`. Três testes novos cobrem: arquivo ausente, XML corrompido e o fallback.

Arquivo: [desktop/src/app/infrastructure/auth/cslogin.py](desktop/src/app/infrastructure/auth/cslogin.py)

### 2.2 Falha de segurança no login — corrigida
`verify_user()` tinha este trecho:

```python
if not row:
    return {"CodUsuario": 0, "NomeUsuario": username}
```

Se a stored procedure `csspValidaSenha` aprovasse a senha mas o `SELECT` na tabela `Usuarios`
não retornasse linha (nome divergente, erro de permissão, `pyodbc.Error` capturado logo acima),
o login era **liberado sem avaliar `InativosN`** — ou seja, usuário inativo entrava.
Agora retorna `None`.

Arquivo: [desktop/src/app/infrastructure/auth/erp_connection.py:181](desktop/src/app/infrastructure/auth/erp_connection.py#L181)

**Sobre o nome da coluna — validado contra o ERP real:** a coluna é **`InativoSN`** (`bit`).
O `docs/ARQUITETURA.md` estava certo; o código **e o legado**
[authentication.py:285](legado/authentication.py#L285) usavam `InativosN`, que não existe.

Isso interagia de forma perigosa com o bug acima: o `SELECT` falhava com "Invalid column name",
o `pyodbc.Error` era engolido, `row` virava `None` e o código caía no retorno genérico — ou seja,
**o `require_active` nunca foi avaliado em produção**. Com a correção de segurança sozinha, o
login pararia de funcionar para todo mundo. Os dois foram corrigidos juntos, e o `SELECT` agora
já traz `EmpresasAutorizado` para a Fase 2.

### 2.3 Tela de login não validava licença
`login_view.py` chamava `auth_provider.authenticate()` direto, pulando o `LoginUseCase` — que é
exatamente quem valida a licença `.key` antes de autenticar e bloqueia campos vazios. Na prática
o app rodava **sem validação de licença**, e o `LoginUseCase` só era exercitado pelos testes.

A tela foi reescrita para montar `LoginUseCase(KeyFileLicenseValidator, CsLoginErpAuthProvider)`
e delegar. Também passou a emitir o evento `on_login_success` com a `LoginSession` (ponto de
navegação para a Fase 2) e a preencher o campo Usuário a partir do `login.json`
(`load_last_login()`), com o `cslogin.xml` como fallback — antes o `login.json` era gravado mas
nunca lido.

Arquivo: [desktop/src/app/presentation/login_view.py](desktop/src/app/presentation/login_view.py)

### 2.4 Bug de closure no monitoramento em tempo real
Em `monitoramento.py`, `Clock.schedule_once(lambda dt: ...)` capturava `data` por referência
dentro do loop de mensagens do WebSocket. Como o Kivy executa o lambda depois, o marcador podia
ser desenhado com a **posição da mensagem seguinte**. Corrigido com binding por argumento default.

### 2.5 Endereço de entrega por `codendereco` — implementado
Decisão desta rodada: o endereço passa a vir de `NotaSaida.CodEndereco`, não do endereço fiscal
da NFe.

* `CodEndereco = 0` → endereço principal em `Clientes`
* `CodEndereco > 0` → `ClientesEnderecosAdicionais`
* `NotaSaidaAdicionaisNFe` permanece apenas como **último fallback**, quando o cadastro do
  cliente está incompleto (`COALESCE` + `NULLIF` por campo)

Dois bugs foram corrigidos junto:
* `IN :empresas` com `tuple(...)` **não funciona** no SQLAlchemy 2.0 — agora usa
  `bindparam("empresas", expanding=True)`. A query estourava antes de retornar qualquer linha.
* `float(row.PesoBruto)` / `float(row.ValorTotal)` estouravam `TypeError` com `NULL` — agora
  passam por helpers que tratam nulo.

O `INNER JOIN NotaSaidaAdicionaisNFe` virou `LEFT JOIN`: antes, notas sem registro de adicionais
**sumiam silenciosamente** da rota.

Arquivo: [desktop/src/app/infrastructure/erp/repository.py](desktop/src/app/infrastructure/erp/repository.py)

**Validado contra o ERP real** ([desktop/sql/validacao_colunas_erp.sql](../desktop/sql/validacao_colunas_erp.sql)).
A amostra confirmou a regra — 2896 notas com `CodEndereco = 0`, 94 com `> 0`, **nenhuma NULL** —
e derrubou várias suposições da primeira versão da query:

| Assumido na 1ª versão | Coluna real |
|---|---|
| `Cargas.PlacaVeiculo`, `Cargas.CodTransportador` | **não existem** — a ligação é `Cargas.PlacaTransportador` ↔ `Transportadores.PlacaVeiculo` |
| `SerieNotaFiscal.NFEChaveAcesso` | está em **`NotaSaida.NFeChaveAcesso`** — o JOIN com `SerieNotaFiscal` era desnecessário |
| `NotaSaida.CodNotaSaida`, `CodSerie`, `ValorTotal` | **não existem** |
| `UF` | é **`Estado`** em todas as tabelas |
| `CEP` | é **`Cep`** em `Clientes` e `ClientesEnderecosAdicionais` |

Como `CodEndereco` nunca vem NULL, as duas tabelas de cliente cobrem 100% das notas e o
**fallback para `NotaSaidaAdicionaisNFe` foi removido** — sai um JOIN cuja chave, aliás, não
existe (nenhuma das duas tabelas tem `CodNotaSaida`).

Também corrigido em `listar_cargas_disponiveis`: `DataAbertura` é `datetime`, e o
`WHERE DataAbertura = :data` perdia toda carga com hora preenchida. Agora filtra por intervalo
do dia. A função ganhou o parâmetro opcional `placa_transportador`, que é o filtro exigido pelo
README (seção 2, item 5).

**Rodada 2 da validação** (`Transportadores`/`Empresas`/`Cargas` completas + chaves primárias)
fechou o resto e encontrou mais dois defeitos:

* **A carga é identificada por (CodEmpresa, CodCarga)** — PK confirmada como composta. A query
  filtrava só `CodCarga = :carga AND CodEmpresa IN :empresas`, ou seja, com multi-empresa ligado a
  **carga 100 da empresa 1 e a carga 100 da empresa 2 virariam uma rota só**. A assinatura passou
  a ser `listar_entregas_por_carga(cod_empresa, cod_carga)`.
* **`Empresas` não tem coluna de inativo.** O parâmetro `only_active=True` de `list_companies()`
  montava `WHERE ISNULL(inativosn, 0) = 0` e quebraria com "Invalid column name". O parâmetro foi
  removido — o recorte por usuário é `Usuarios.EmpresasAutorizado`, não um flag de ativa.

Confirmações úteis: `Transportadores` tem PK **só em `PlacaVeiculo`** (não é por empresa), então
`Cargas.PlacaTransportador` → `Transportadores.PlacaVeiculo` é join direto, e a tabela já traz
`NomeTransportador` (nvarchar 120) e `NomeMotorista` para a tela da Fase 2.
`ClientesEnderecosAdicionais` tem PK (CodCliente, CodEndereco) — exatamente o JOIN implementado.

O valor da nota é **`NotaSaida.ValorNota`** (money), restaurado na query. Para o filtro de
`TipoSerie` 12/18 da Fase 3, a ligação é `SerieNotaFiscal` por (`CodEmpresa`, `Serie`) —
`NotaSaida.Serie` existe (nvarchar 3).

**Achado para a Fase 3:** `Empresas` tem `Latitude` e `Longitude` (nvarchar 15) — é o ponto de
partida da rota, já cadastrado, sem precisar geocodificar. E `Cargas` tem `SituacaoCarga`
(nvarchar 2), `DespachadoSN` e `DataFaturamento`, que provavelmente devem filtrar a lista de
cargas para não oferecer carga já despachada. Os valores de domínio de `SituacaoCarga` ainda
não são conhecidos.

### 2.5.1 Validação ponta a ponta — aprovada, com alertas sobre a qualidade do endereço
A query rodou contra dados reais e as 20 linhas retornaram **endereço completo**, confirmando a
lógica. A amostra, porém, expõe o risco número 1 do `docs/ARQUITETURA.md` (§3, "endereço fiscal
sujo") de forma concreta:

* **`NumeroEnd` não é numérico**: aparecem `SN`, `S/N`, `00325`, `00111`, `00011`. Precisa
  normalizar (zeros à esquerda e variantes de "sem número") antes de mandar ao Nominatim.
* **Logradouro abreviado e inconsistente**: `RUA` / `R` / `EST` / `ROD BR 040`, além de erros de
  digitação (`RU JOSE ELIAS RABHA`) e espaço duplo (`AVENIDA  BENTO RIBEIRO DANTAS`).
* **Acentuação inconsistente na mesma base**: `NOVA IGUAÇU` acentuado, mas `SAO GONCALO` e
  `NITEROI` sem acento — e o bairro `MARE` e `MARÉ` nas duas grafias. A normalização precisa vir
  antes do hash do cache de geocode.

  > **Corrigido depois pela medição.** Ao levantar os 46.751 endereços da base (ver
  > [ARQUITETURA.md §8.3](ARQUITETURA.md)), a variação de grafia se mostrou **cauda longa, não
  > epidemia**: `TRES RIOS` aparece 2.938 vezes contra 6 de `três rios`. A normalização completa
  > colapsa **6,2%** das chaves, não "o dobro" como estimado aqui — e a regra que mais rende é a
  > expansão de abreviação (`R`→`RUA`), não o acento. O risco dominante é outro: **21,7% dos
  > endereços não têm número** e 34,4% dos CEPs são genéricos de município.
* **Endereços sem número em rodovia** (`ROD BR 040`, `SN`, `AREAL`) só vão geocodificar em nível
  de município — é exatamente o caso de usar `geo_accuracy = MUNICIPIO` e pedir ajuste manual do
  pin no mapa.

Dois pontos de **produto** que a amostra levantou — **já decididos**, especificados em
[ARQUITETURA.md §8.1](ARQUITETURA.md):

1. **Um endereço = um card = uma parada**, exibindo a quantidade de entregas agrupadas. A amostra
   confirmou o caso: GONELLI com 2 notas e RIO WORD com 2, mesmo endereço e mesma carga.
2. **Status da NFe é indicador visual, não filtro** — a nota pendente aparece, mas só entra na
   rota quando autorizada; card com status misto fica bloqueado por inteiro; refresh em dois
   níveis (tela e card).

### 2.6 Código morto removido
`infrastructure/licensing/licence_validator.py` (`LegacyFileLicenseValidator`) foi **apagado**:
duplicava o `KeyFileLicenseValidator`, ninguém importava, não implementava o método `validate()`
exigido pelo port `ILicenseValidator` (quebraria em `AttributeError` se usado) e herdava de um
`Protocol` como classe base. O válido é `licensing/__init__.py`, já coberto por testes.

### 2.7 Configuração da API
Em `api/.env` (local, não versionado):
* `JWT_SECRET` estava com o valor de exemplo `troque-por-uma-chave-aleatoria-longa` — substituído
  por um segredo aleatório de 48 bytes.
* `MIGRATION_DATABASE_URL` apontava para o endpoint **POOLED** do Neon, contrariando
  `infra/sql/NEON.md`, que exige o **DIRECT** para DDL. Corrigido. `alembic current` confirmado
  em `0001 (head)` pelo novo endpoint.

### 2.8 Ambiente de desenvolvimento
`api/.venv` estava quebrado: o `pyvenv.cfg` apontava para `C:\Users\alex.CEOSOFTWAREAD\...`,
caminho anterior à mudança do repositório. Corrigido sem recriar o ambiente (mesma versão 3.11.9).

---

## 3. Hardcoded — o que saiu e o que fica

Nenhuma senha ou credencial literal foi encontrada no código-fonte. O que existe são caminhos e
URLs fixos:

| Valor | Local | Situação |
|---|---|---|
| `C:\ceosoftware\cslogin.xml`, `C:\CEOSoftware\login.json` | `auth/cslogin.py` | **Fica** — é o padrão de instalação do CEOSoftware |
| `ODBC Driver 17 for SQL Server` | `auth/erp_connection.py` | **Fica** — já é sobrescrevível por env |
| `TrustServerCertificate=yes`, `Encrypt=no` | `auth/erp_connection.py` | **Fica** — decidido: as instalações existentes já usam Windows Authentication ou `sa` na LAN do cliente |
| `https://nominatim.openstreetmap.org` | `api/domain/geocoding.py` | ⏭️ Fase 4 — usar `settings.nominatim_base_url` (já existe) |
| `http://localhost:5000` (OSRM) | `api/domain/router_service.py` | ⏭️ Fase 4 — usar `settings.osrm_base_url` (já existe) |
| `ws://localhost:8000` | `presentation/monitoramento.py` | ⏭️ Fase 7 |
| `-23.5505, -46.6333` (São Paulo) | `presentation/monitoramento.py` | ⏭️ Fase 7 — centrar na primeira parada |
| `SRV01/CEO_DB/admin` | `tests/test_cslogin.py` | **Fica** — é fixture de teste |

Um ponto adicional: em `erp_connection.py`, nomes de tabela e coluna são interpolados por f-string
nas queries (linhas ~122-126 e ~172-175). Os **valores** são parametrizados corretamente, então o
risco hoje é baixo (só os defaults são usados), mas a superfície de SQL injection existe se esses
parâmetros virarem configuráveis. Registrado, não alterado.

---

## 4. Lacunas confirmadas (não implementadas — são Fase 2+)

### 4.1 Filtro `EmpresasAutorizado` não existe
Zero ocorrências em todo o repositório. `list_companies()` lista **todas** as empresas do banco,
sem nenhum filtro por usuário. O `verify_user` já foi ajustado para **trazer a coluna**
(`Usuarios.EmpresasAutorizado`, `nvarchar(50)`), mas o parse da string `,2,4,8,` — tolerando
espaços, ex. `"1, 2,3"` — e o filtro da checklist são Fase 2.

### 4.2 Transportador não é consultado
Não há query na tabela `Transportadores`. A ligação confirmada no ERP é
**`Cargas.PlacaTransportador` ↔ `Transportadores.PlacaVeiculo`** (ambos `nvarchar(7)`) — não existe
`Cargas.CodTransportador`. `listar_cargas_disponiveis` já aceita o parâmetro `placa_transportador`;
falta a query que lista os transportadores para a tela escolher. Bloqueada até a rodada 2 de
validação identificar a chave primária e a coluna de nome/razão social de `Transportadores`.

### 4.3 Outras
* **`main.py` é placeholder** — mostra um label com a versão e não instancia nenhuma tela. O
  wiring do fluxo (base → login → empresas → transportador → cargas) é Fase 2.
* **`POST /auth/login` do operador na API é provisório** — valida apenas se o login existe e está
  ativo, **sem senha**, porque `usuario_painel` não tem coluna de senha. O fluxo real é
  cslogin.xml + ERP. Fase 2.
* **API sem WebSocket** e sem `GET /motorista/rotas` ativos — Fases 6/7.
* **Tolerância de geolocalização** — ✅ o parâmetro foi criado no desktop
  (`GEOFENCE_TOLERANCIA_M`, mín. 10 / máx. 500 / padrão 100 m, validado em
  [core/config.py](../desktop/src/app/core/config.py) e coberto por
  [tests/test_config.py](../desktop/tests/test_config.py)). **Falta o caminho até o mobile**: o
  schema do Neon não tem coluna para guardá-lo por rota, então `rota` precisa de uma
  `tolerancia_geofence_m` (migração Alembic) e o `POST /rotas` precisa enviá-la. Fase 4.
  Hoje o mobile usa 300 m fixos em `telemetry_service.dart`.
* **Sem alarme sonoro** no mobile — Fase 6.
* **Mobile sem `android/` e `ios/`** — serão gerados com `flutter create .` na Fase 5/6.

---

## 5. Reorganização — o que foi movido

Dez arquivos estavam em pastas erradas dentro de `desktop/src/app/`. Nenhum deles compilava ou
importava. Todos foram **movidos, não apagados** (decisão sua).

**Flutter → `mobile/lib/`** — os quatro `.dart` estavam em `desktop/src/app/domain/`, uma pasta
de domínio Python. Imports corrigidos (um apontava para `../../../desktop/src/app/domain/`), o
provider Riverpod `routeProvider` — que era só um comentário de exemplo e faltava para a tela
compilar — foi definido junto com `dioProvider`, `deliveryRepositoryProvider` e
`telemetryServiceProvider`. Ajustes de lint: `print` → `debugPrint`, `withOpacity` → `withAlpha`
(compatível com o Flutter mínimo do `pubspec.yaml`), `prefer_final_locals`.

| De | Para |
|---|---|
| `domain/delivery_list_screen.dart` | `mobile/lib/presentation/` |
| `domain/delivery_provider.dart` | `mobile/lib/application/` |
| `domain/delivery_repository.dart` | `mobile/lib/infrastructure/repositories/` |
| `domain/telemetry_service.dart` | `mobile/lib/infrastructure/services/` |

**Backend → `api/src/app/`** — routers FastAPI, manager de WebSocket com Redis e serviços de geo
estavam no desktop. `geocoding.py` e `router_service.py` também foram movidos: o primeiro recebe
uma sessão do **banco central** (tabela `geocode_cache`) e o segundo é o OSRM, ambos atrás da API
segundo os ADRs 05 e 06.

| De (`desktop/src/app/`) | Para (`api/src/app/`) |
|---|---|
| `domain/rota.py` | `presentation/rotas_otimizacao.py` |
| `domain/telemetry.py` | `presentation/telemetry.py` |
| `domain/manager.py` | `infrastructure/websocket/manager.py` |
| `domain/telemetry_repository.py` | `infrastructure/persistence/telemetry_repository.py` |
| `domain/geocoding.py` | `domain/geocoding.py` |
| `domain/router_service.py` | `domain/router_service.py` |
| `infrastructure/erp/rota.py` (eram schemas Pydantic) | `presentation/schemas_otimizacao.py` |

`domain/rota.py` **não era duplicata** de `presentation/rotas.py`: contém `POST /rotas/otimizar`,
`POST /rotas/salvar` e `GET /rotas/motorista/{id}`, endpoints das Fases 4/5/6 que ainda não
existem. Por isso foi preservado.

**Telas Kivy → `desktop/src/app/presentation/`** — `monitoramento.py` estava em `domain/` e
`montagem_rota.py` em `infrastructure/erp/`.

### Arquivos "parqueados"
Todos os arquivos movidos que ainda não funcionam receberam um cabeçalho `PARQUEADO` listando
suas pendências, e **nenhum foi registrado em `api/src/app/main.py`** — a API em produção não
mudou de comportamento. Eles passam no ruff mas não importam, por dependências ausentes de
propósito (`redis`) ou módulos que ainda não existem (`app.infrastructure.database`).

Pendências mais graves encontradas nesses arquivos, todas documentadas nos cabeçalhos:

* `telemetry_repository.py` grava `origem='sistema'` e `status='CHEGANDO'`, mas os enums do schema
  são `origem_evento` ('MOBILE'|'PAINEL'|'SISTEMA') e `status_entrega`
  ('PENDENTE'|'EM_ANDAMENTO'|'CONCLUIDA'|'CANCELADA') — os INSERTs **falhariam**.
* `geocoding.py` grava `accuracy` com o `type` do Nominatim ("house", "residential"), mas a coluna
  é o enum `geo_accuracy` — também **falharia**. E usa `md5()` onde o schema documenta sha256.
* `rotas_otimizacao.py` referencia colunas que não existem (`rota.transportador_nome`,
  `entrega.severidade`, `entrega.latitude`/`longitude` — o schema usa `entrega.ponto` geography).
* `manager.py` usa `redis`, dependência não declarada. **Não foi adicionada** ao pyproject — entra
  na fase que a usar (Fase 7).

> **Atualização (migração para PySide6).** As duas telas Kivy parqueadas — `montagem_rota.py` e
> `monitoramento.py` — foram **removidas** junto com a camada Kivy, e com elas saíram as pendências
> de `app.infrastructure.api.client`, `settings.API_URL`, `kivy_garden.mapview` e `websockets`.
> A montagem de rota é reescrita na Fase 3 (`QListWidget` com drag-and-drop + `QWebEngineView` com
> Leaflet) e o monitoramento em tempo real na Fase 7. Decisão registrada no ADR-11 do
> [ARQUITETURA.md](ARQUITETURA.md).

---

## 6. Estado da verificação

| Projeto | Comando | Resultado |
|---|---|---|
| API | `ruff check .` / `ruff format --check .` | ✅ limpo (38 arquivos) |
| API | `pytest` | ✅ 13 passed |
| API | varredura de imports | ✅ 26 módulos OK; 3 falham — só os parqueados, pelos motivos documentados |
| API | `alembic current` | ✅ `0001 (head)` no Neon via endpoint direct |
| Desktop | `ruff check .` / `ruff format --check .` | ✅ limpo (31 arquivos) |
| Desktop | `pytest` | ✅ 18 passed (eram 8) |
| Desktop | varredura de imports | ✅ só `pyodbc` ausente no ambiente local (está declarado no pyproject) |
| Mobile | `flutter analyze` | ⚠️ **não verificado localmente** — Flutter não está instalado nesta máquina; roda no CI |

**Limitação a registrar:** o Kivy 2.3.1 não tem wheels para Python 3.14 (única versão ≥3.13
disponível nesta máquina), então o venv local do desktop foi montado sem as dependências gráficas.
Os testes não precisam delas, mas os módulos de UI não foram importados localmente — o CI, que usa
Python 3.13, cobre isso.

---

## 7. O que precisa de decisão sua

1. ~~Query de endereço~~ — ✅ validada contra o ERP real (§2.5).
2. ~~Coluna `InativosN`~~ — ✅ é `InativoSN`, corrigida (§2.2).
3. ~~`TrustServerCertificate` / `Encrypt`~~ — ✅ decidido: fica como está (§3).
4. ~~Rodada 2 de validação do ERP~~ — ✅ concluída; query validada ponta a ponta (§2.5.1).
5. ~~Agrupar notas do mesmo endereço~~ — ✅ decidido: um endereço = um card ([§8.1](ARQUITETURA.md)).
6. ~~Status da NFe: filtro ou indicador?~~ — ✅ decidido: indicador, com bloqueio de inclusão na
   rota ([§8.1](ARQUITETURA.md)).
7. **Valores de domínio de `Cargas.SituacaoCarga`** — para não listar carga já despachada.
   Uma consulta `SELECT SituacaoCarga, COUNT(*) FROM Cargas GROUP BY SituacaoCarga` resolve.
8. **Tolerância de geolocalização** (§4.3) — o parâmetro já existe no desktop, mas ainda não
   chega ao mobile: falta a coluna em `rota` (migração no Neon) e o envio no `POST /rotas`.
9. **Nome do produto** — adiado por sua decisão; retomar antes da Fase 4 (identidade do PDF).
