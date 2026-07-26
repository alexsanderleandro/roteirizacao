"""Adapter da licenca .key existente (CSCollectLicence/Manager).

Enquanto o validador criptografico legado nao esta no repositorio, este adapter
isola a validacao local minima: arquivo existe, e arquivo regular e possui
conteudo. Quando o modulo legado for fornecido, a troca fica confinada aqui.

A **descoberta** do arquivo segue o mesmo padrao do cslogin.xml
(``app.infrastructure.auth.cslogin.get_cslogin_path``): o caminho configurado tem
prioridade, mas se nao existir ainda tentamos os locais habituais. Em instalacao
real a licenca fica junto do executavel; em desenvolvimento, na raiz do repo.
"""

from __future__ import annotations

from pathlib import Path

from app.application.models import LicenseStatus

#: Nomes aceitos. O Windows nao diferencia maiusculas, mas o Linux do CI sim.
NOMES = ("licenca.key", "Licenca.key")


def _locais_padrao() -> list[Path]:
    """Pastas onde a licenca costuma estar, da mais especifica para a mais geral."""
    aqui = Path(__file__).resolve()
    # .../desktop/src/app/infrastructure/licensing/__init__.py -> .../desktop
    desktop = aqui.parents[4]
    return [
        Path.cwd(),
        desktop,
        desktop.parent,  # raiz do repositorio
        Path(r"C:\ceosoftware"),
    ]


def encontrar_licenca(caminho: str | Path | None = None) -> tuple[Path | None, list[Path]]:
    """Localiza o .key. Devolve (encontrado ou None, locais tentados)."""
    tentados: list[Path] = []

    if caminho:
        informado = Path(caminho).expanduser()
        tentados.append(informado.resolve())
        if informado.is_file():
            return informado.resolve(), tentados

    for pasta in _locais_padrao():
        for nome in NOMES:
            candidato = (pasta / nome).resolve()
            if candidato in tentados:
                continue
            tentados.append(candidato)
            if candidato.is_file():
                return candidato, tentados

    return None, tentados


class KeyFileLicenseValidator:
    """Valida a presenca basica do arquivo de licenca `.key`."""

    def __init__(self, path: str | Path | None = None) -> None:
        self._path = path

    def validate(self) -> LicenseStatus:
        encontrado, tentados = encontrar_licenca(self._path)

        if encontrado is None:
            locais = "\n".join(f"  • {p}" for p in tentados)
            return LicenseStatus(
                False,
                f"Arquivo de licenca nao encontrado. Procurado em:\n{locais}",
                None,
            )

        alvo = str(encontrado)
        try:
            if encontrado.stat().st_size <= 0:
                return LicenseStatus(False, f"Arquivo de licenca vazio: {alvo}", alvo)
        except OSError as exc:
            return LicenseStatus(False, f"Nao foi possivel ler a licenca: {exc}", alvo)
        return LicenseStatus(True, f"Licenca local encontrada: {alvo}", alvo)

    def is_valid(self) -> bool:
        return self.validate().valid


__all__ = ["KeyFileLicenseValidator", "encontrar_licenca"]
