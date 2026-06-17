# Desktop — Roteirização (Kivy/KivyMD)

Aplicativo do operador/gerente. Lê o ERP (read-only), monta e otimiza rotas, gera
PDF e exibe o painel em tempo real. Clean Architecture.

## Estrutura

```
src/app/
├─ core/             # config (.env), logging, i18n
├─ domain/           # entidades, enums, regras puras
├─ application/      # casos de uso + ports (ILicenseValidator, IAuthProvider, IErpDataSource)
├─ infrastructure/
│  ├─ erp/           # leitura ERP (SQL Server/PostgreSQL) — Fase 3
│  ├─ licensing/     # adapter do .key existente — Fase 2
│  ├─ auth/          # cslogin.xml + verify_user no ERP (adaptado do CSCollectManager)
│  ├─ api_client/    # cliente httpx da API Central + JWT
│  └─ pdf/           # ReportLab — Fase 5
└─ presentation/     # telas Kivy (login, painel, mapa, cards)
```

## Autenticação (reuso CEOSoftware)

`infrastructure/auth/` foi adaptado dos módulos legados `authentication.py` e
`login.py` (mantidos na raiz do repo como referência):

- `cslogin.py` — lê `cslogin.xml` e persiste preferências (`login.json`).
- `erp_connection.py` — conexão pyodbc + `verify_user` via `csspValidaSenha` + `Usuarios`.
- `CsLoginErpAuthProvider` — implementa o port `IAuthProvider`, amarrando os dois.

## Rodar

```bash
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
copy .env.example .env
python -m app.main
```

> `pyodbc` exige um driver ODBC do SQL Server instalado (ex.: *ODBC Driver 17/18*).
> Os testes de parser do `cslogin.xml` não dependem de driver nem de banco.

## Qualidade

```bash
ruff check . && ruff format --check .
pytest
```
