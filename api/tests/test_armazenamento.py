"""Assinatura de URL S3 (SigV4) contra o exemplo oficial da documentacao da AWS."""

from __future__ import annotations

import datetime

import pytest

from app.infrastructure import armazenamento
from app.infrastructure.armazenamento import Bucket, url_assinada


def test_bate_com_o_exemplo_da_documentacao_da_aws() -> None:
    """'Authenticating Requests: Using Query Parameters (AWS Signature Version 4)'."""
    url = url_assinada(
        metodo="GET",
        host="examplebucket.s3.amazonaws.com",
        caminho="/test.txt",
        regiao="us-east-1",
        chave_id="AKIAIOSFODNN7EXAMPLE",
        chave_secreta="wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
        expira_s=86400,
        agora=datetime.datetime(2013, 5, 24, tzinfo=datetime.UTC),
    )

    assert url == (
        "https://examplebucket.s3.amazonaws.com/test.txt"
        "?X-Amz-Algorithm=AWS4-HMAC-SHA256"
        "&X-Amz-Credential=AKIAIOSFODNN7EXAMPLE%2F20130524%2Fus-east-1%2Fs3%2Faws4_request"
        "&X-Amz-Date=20130524T000000Z&X-Amz-Expires=86400&X-Amz-SignedHeaders=host"
        "&X-Amz-Signature=aeeed9bbccd4d02ee5c0109b86d86835f995330da4c265957d157751f604d404"
    )


BUCKET = Bucket(
    endpoint="https://s3.us-east-005.backblazeb2.com",
    regiao="us-east-005",
    nome="roteirizacao-comprovantes",
    chave_id="005abc",
    chave_secreta="segredo",
)


def test_url_de_envio_usa_estilo_de_caminho_e_put() -> None:
    url = BUCKET.url_envio("lic/rota/arquivo.jpg")

    assert url.startswith(
        "https://s3.us-east-005.backblazeb2.com/roteirizacao-comprovantes/lic/rota/arquivo.jpg?"
    )
    assert "X-Amz-Expires=600" in url


class _Resposta:
    def __init__(self, status: int, tamanho: int = 0) -> None:
        self.status_code = status
        self.headers = {"content-length": str(tamanho)}

    def raise_for_status(self) -> None:
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def test_tamanho_do_objeto(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(armazenamento.httpx, "head", lambda url, timeout: _Resposta(200, 1234))
    assert BUCKET.tamanho("x.jpg") == 1234


def test_objeto_que_nao_chegou(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(armazenamento.httpx, "head", lambda url, timeout: _Resposta(404))
    assert BUCKET.tamanho("x.jpg") is None
