# Desktop — Roteirização (PySide6)

Aplicativo do operador/gerente. Lê o ERP (read-only), monta a rota, geocodifica os
endereços, gera o PDF do manifesto e grava o resultado no banco central. Clean
Architecture. Migrado de Kivy/KivyMD para PySide6 ao fim da Fase 2 — ver ADR-11 em
[docs/ARQUITETURA.md](../docs/ARQUITETURA.md#21-adr-11--pyside6-em-vez-de-kivykivymd).

## Estrutura

```
src/app/
├─ core/             # config (.env), logging (structlog, arquivo rotativo)
├─ domain/           # entidades, enums, regras puras, cliente da API Central
├─ application/      # casos de uso + ports (ILicenseValidator, IAuthProvider, IErpDataSource)
├─ infrastructure/
│  ├─ erp/           # leitura ERP (SQL Server)
│  ├─ licensing/     # adapter do .key existente
│  ├─ auth/          # cslogin.xml + verify_user no ERP (adaptado do CSCollectManager)
│  └─ pdf/           # manifesto da rota (ReportLab)
└─ presentation/     # janela PySide6: trilha de 7 etapas + pages/ (login → ... → fechamento)
```

> `domain/client.py` (o cliente httpx da API Central) é infraestrutura, não domínio — mora ali
> por enquanto; mover para o `infrastructure/` correspondente é debito técnico conhecido, não
> uma decisão de arquitetura.

## Autenticação (reuso CEOSoftware)

`infrastructure/auth/` foi adaptado dos módulos legados `authentication.py` e
`login.py` (mantidos em [docs/legado/](../docs/legado/) como referência):

- `cslogin.py` — lê `cslogin.xml` e persiste preferências (`login.json`).
- `erp_connection.py` — conexão pyodbc + `verify_user` via `csspValidaSenha` + `Usuarios`.
- `CsLoginErpAuthProvider` — implementa o port `IAuthProvider`, amarrando os dois.

## Rodar

```bash
uv sync                        # Python 3.13 + dependências do uv.lock
copy .env.example .env
uv run python -m app.main
```

Numa instalação, a configuração fica em `%PROGRAMDATA%\CEOSoftware\Roteirizacao\.env`
(o `.env` da pasta atual, se existir, tem prioridade — útil em desenvolvimento).

> `pyodbc` exige um driver ODBC do SQL Server instalado (ex.: *ODBC Driver 17/18*).
> Os testes de parser do `cslogin.xml` não dependem de driver nem de banco.

## Qualidade

```bash
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest --cov
```
