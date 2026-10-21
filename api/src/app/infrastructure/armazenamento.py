"""Armazenamento de comprovantes (fotos e assinaturas) em bucket compativel com S3.

O alvo e o Backblaze B2 (decisao D7), mas qualquer S3 serve. Os arquivos nunca
passam pela API: ela so assina URLs (AWS Signature V4 por query string) para o
app enviar direto ao bucket e para o desktop ler. A assinatura e feita aqui, com
``hashlib``/``hmac``, sem SDK — sao ~40 linhas e o teste confere contra o exemplo
oficial da documentacao da AWS.
"""

from __future__ import annotations

import datetime
import hashlib
import hmac
from dataclasses import dataclass
from urllib.parse import quote, urlsplit

import httpx

_ALGORITMO = "AWS4-HMAC-SHA256"


def _assinar(chave: bytes, texto: str) -> bytes:
    return hmac.new(chave, texto.encode("utf-8"), hashlib.sha256).digest()


def url_assinada(
    *,
    metodo: str,
    host: str,
    caminho: str,
    regiao: str,
    chave_id: str,
    chave_secreta: str,
    expira_s: int,
    agora: datetime.datetime,
    esquema: str = "https",
) -> str:
    """URL pre-assinada (SigV4, servico s3, so o cabecalho ``host`` assinado).

    ``caminho`` ja comeca com ``/`` e nao vem codificado; cada segmento e
    codificado aqui do jeito que o S3 espera.
    """
    data_hora = agora.astimezone(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")
    data = data_hora[:8]
    escopo = f"{data}/{regiao}/s3/aws4_request"
    parametros = {
        "X-Amz-Algorithm": _ALGORITMO,
        "X-Amz-Credential": f"{chave_id}/{escopo}",
        "X-Amz-Date": data_hora,
        "X-Amz-Expires": str(expira_s),
        "X-Amz-SignedHeaders": "host",
    }
    consulta = "&".join(
        f"{quote(k, safe='-_.~')}={quote(v, safe='-_.~')}" for k, v in sorted(parametros.items())
    )
    caminho_codificado = quote(caminho, safe="/-_.~")
    requisicao_canonica = "\n".join(
        [metodo, caminho_codificado, consulta, f"host:{host}", "", "host", "UNSIGNED-PAYLOAD"]
    )
    texto_a_assinar = "\n".join(
        [
            _ALGORITMO,
            data_hora,
            escopo,
            hashlib.sha256(requisicao_canonica.encode("utf-8")).hexdigest(),
        ]
    )
    chave = _assinar(f"AWS4{chave_secreta}".encode(), data)
    for parte in (regiao, "s3", "aws4_request"):
        chave = _assinar(chave, parte)
    assinatura = hmac.new(chave, texto_a_assinar.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"{esquema}://{host}{caminho_codificado}?{consulta}&X-Amz-Signature={assinatura}"


@dataclass(frozen=True)
class Bucket:
    """Bucket configurado (estilo de caminho: ``https://<endpoint>/<bucket>/<objeto>``)."""

    endpoint: str
    regiao: str
    nome: str
    chave_id: str
    chave_secreta: str

    def _url(self, metodo: str, objeto: str, expira_s: int) -> str:
        partes = urlsplit(self.endpoint)
        return url_assinada(
            metodo=metodo,
            host=partes.netloc,
            caminho=f"/{self.nome}/{objeto}",
            regiao=self.regiao,
            chave_id=self.chave_id,
            chave_secreta=self.chave_secreta,
            expira_s=expira_s,
            agora=datetime.datetime.now(tz=datetime.UTC),
            esquema=partes.scheme or "https",
        )

    def url_envio(self, objeto: str, expira_s: int = 600) -> str:
        return self._url("PUT", objeto, expira_s)

    def url_leitura(self, objeto: str, expira_s: int = 300) -> str:
        return self._url("GET", objeto, expira_s)

    def tamanho(self, objeto: str) -> int | None:
        """Tamanho do objeto no bucket, ou None se ainda nao chegou."""
        resposta = httpx.head(self._url("HEAD", objeto, 60), timeout=10.0)
        if resposta.status_code == 404:
            return None
        resposta.raise_for_status()
        return int(resposta.headers.get("content-length", "0"))
