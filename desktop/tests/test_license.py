from __future__ import annotations

from pathlib import Path

import pytest

from app.infrastructure import licensing
from app.infrastructure.licensing import KeyFileLicenseValidator, encontrar_licenca


@pytest.fixture
def sem_locais_padrao(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Isola os testes da licenca real da maquina (raiz do repo, C:\\ceosoftware)."""
    vazio = tmp_path / "sem-licenca"
    vazio.mkdir()
    monkeypatch.setattr(licensing, "_locais_padrao", lambda: [vazio])


def test_key_file_license_validator_accepts_non_empty_file(tmp_path: Path) -> None:
    key = tmp_path / "licenca.key"
    key.write_text("conteudo-legado", encoding="utf-8")

    status = KeyFileLicenseValidator(key).validate()

    assert status.valid is True
    assert status.path == str(key.resolve())


def test_key_file_license_validator_rejects_missing_file(tmp_path: Path, sem_locais_padrao) -> None:
    status = KeyFileLicenseValidator(tmp_path / "ausente.key").validate()

    assert status.valid is False
    assert "nao encontrado" in status.message


def test_mensagem_lista_os_locais_tentados(tmp_path: Path, sem_locais_padrao) -> None:
    """O erro precisa dizer ONDE procurou — foi o que travou o primeiro teste real."""
    status = KeyFileLicenseValidator(tmp_path / "ausente.key").validate()

    assert "ausente.key" in status.message
    assert "sem-licenca" in status.message


def test_key_file_license_validator_rejects_empty_file(tmp_path: Path) -> None:
    key = tmp_path / "vazia.key"
    key.write_text("", encoding="utf-8")

    status = KeyFileLicenseValidator(key).validate()

    assert status.valid is False
    assert "vazio" in status.message


# ------------------------------------------------------------------ descoberta


def test_encontra_nos_locais_padrao_quando_nao_ha_caminho_configurado(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cenario real: o .key foi copiado para a raiz do repo, nao para desktop/."""
    pasta = tmp_path / "raiz"
    pasta.mkdir()
    (pasta / "Licenca.key").write_text("x", encoding="utf-8")
    monkeypatch.setattr(licensing, "_locais_padrao", lambda: [pasta])

    encontrado, _ = encontrar_licenca(None)

    assert encontrado == (pasta / "Licenca.key").resolve()


def test_caminho_configurado_inexistente_cai_nos_locais_padrao(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """LICENSE_KEY_PATH aponta para ./licenca.key, que quase nunca existe."""
    pasta = tmp_path / "raiz"
    pasta.mkdir()
    (pasta / "licenca.key").write_text("x", encoding="utf-8")
    monkeypatch.setattr(licensing, "_locais_padrao", lambda: [pasta])

    encontrado, tentados = encontrar_licenca("./nao-existe.key")

    assert encontrado == (pasta / "licenca.key").resolve()
    assert len(tentados) >= 2  # o informado e o que funcionou


def test_caminho_configurado_tem_prioridade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    configurado = tmp_path / "escolhida.key"
    configurado.write_text("x", encoding="utf-8")
    outra = tmp_path / "raiz"
    outra.mkdir()
    (outra / "licenca.key").write_text("x", encoding="utf-8")
    monkeypatch.setattr(licensing, "_locais_padrao", lambda: [outra])

    encontrado, _ = encontrar_licenca(configurado)

    assert encontrado == configurado.resolve()
