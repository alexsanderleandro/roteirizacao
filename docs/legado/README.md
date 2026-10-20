# Legado do CSCollectManager

Arquivos copiados de outros produtos CEOSoftware e mantidos **só como referência**.
Nada aqui é importado pelo desktop, pela API ou pelo mobile.

| Arquivo | Origem | Onde virou código do projeto |
|---|---|---|
| `authentication.py` | CSCollectManager | [desktop/src/app/infrastructure/auth/erp_connection.py](../../desktop/src/app/infrastructure/auth/erp_connection.py) |
| `login.py` | CSCollectManager | [desktop/src/app/infrastructure/auth/cslogin.py](../../desktop/src/app/infrastructure/auth/cslogin.py) |
| `version.py`, `update_version.py`, `version.txt` | CSCollect Manager (versionamento por data e metadados do `.exe` do PyInstaller) | — ainda não adotado; referência para o versionamento do instalador |

> ⚠️ `authentication.py` contém os defeitos registrados na
> [auditoria da Fase 0](../AUDITORIA-FASE0.md#22-falha-de-segurança-no-login--corrigida) (coluna
> `InativosN`, que não existe, e o retorno de usuário genérico que liberava login de inativo).
> A versão corrigida é a do desktop — não copie daqui.
