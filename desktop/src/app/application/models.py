"""DTOs de aplicacao compartilhados entre UI, ports e infraestrutura."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date


@dataclass(frozen=True)
class CompanyRef:
    """Empresa selecionavel dentro de uma conexao ERP."""

    code: str
    name: str


@dataclass(frozen=True)
class ErpConnectionRef:
    """Referencia de banco ERP vinda do cslogin.xml."""

    login_id: str
    database_type: str
    server: str
    database: str
    default_company: CompanyRef | None = None
    last_user: str = ""


@dataclass(frozen=True)
class AuthenticatedUser:
    """Usuario validado no ERP para iniciar a sessao do Desktop."""

    code: int
    login: str
    name: str
    is_manager: bool = False
    # Codigos de Empresas.CodEmpresa liberados em Usuarios.EmpresasAutorizado.
    # Conjunto vazio = nenhuma empresa (ver app.application.empresas).
    empresas_autorizadas: frozenset[int] = frozenset()


@dataclass(frozen=True)
class LoginSession:
    """Sessao local do operador/gerente no Desktop."""

    user: AuthenticatedUser
    connection: ErpConnectionRef
    company: CompanyRef | None = None


@dataclass(frozen=True)
class TransportadorRef:
    """Transportador/veiculo do ERP. A chave e a placa (PK de Transportadores)."""

    placa: str
    nome: str
    motorista: str = ""
    #: Transportadores.CapacidadeKG — carga util, nao peso bruto total.
    capacidade_kg: float = 0.0
    #: Transportadores.Tara — peso do veiculo vazio. Informativo: nao entra na
    #: regra de excesso (ver app.application.capacidade).
    tara: float = 0.0

    @property
    def rotulo(self) -> str:
        """Texto de uma linha para a lista de selecao."""
        return f"{self.placa} — {self.nome}" if self.nome else self.placa


@dataclass(frozen=True)
class CargaRef:
    """Carga disponivel para roteirizar. Identificada por (empresa, carga)."""

    cod_empresa: int
    cod_carga: int
    placa: str
    data_abertura: date | None = None
    peso_bruto: float = 0.0
    total_notas: int = 0
    total_valor: float = 0.0
    motorista: str = ""
    situacao: str = ""


@dataclass(frozen=True)
class LicenseStatus:
    """Resultado da validacao da licenca local."""

    valid: bool
    message: str
    path: str | None = None
