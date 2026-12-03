"""Geocodificacao com cache no banco central (ADR-05).

O desktop dispara, a API executa e persiste — resolve a decisao que estava em
aberto no ``docs/ARQUITETURA.md`` secao 10. O cache ser central e o que faz o
ajuste manual de um operador valer para todas as estacoes e rotas futuras.

**O que a medicao com enderecos reais mostrou** (12 amostras da base do cliente):

* o Nominatim encontrou **7 de 12**, e **nenhum no numero da casa** — 6 vieram
  como ``road``, nivel de rua;
* a causa nao e o servidor: o OpenStreetMap brasileiro nao tem numeracao predial
  na maior parte das ruas, entao instancia propria nao resolveria.

Por isso ``RUA`` foi acrescentado ao enum ``geo_accuracy`` (migracao 0002) e o
ajuste manual do pino deixou de ser excecao para virar parte do fluxo normal.

**Tentativas em sequencia.** Uma busca so desistia de enderecos que o ERP grava
com "sujeira" — na base EMBALART o bairro "RODOVIA, DEPOIS DO POSTO, TREVO 100M"
fazia o Nominatim nao achar nada. Agora, se a busca completa falha, tenta-se sem
o bairro, sem o numero, pelo CEP e, por ultimo, so pelo municipio. Cada degrau
limita a precisao que pode declarar (ver ``Tentativa.teto``): achar a rua sem o
numero nunca vira ``EXATO``, e o municipio continua bloqueando a rota.

.. important::
   O ajuste manual (``MANUAL``) **nunca** e sobrescrito por consulta automatica.
   E o unico dado confiavel que temos, e joga-lo fora seria perder trabalho
   humano.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass

import httpx
import structlog
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.domain.enderecos import chave_normalizada, hash_endereco, normalizar_numero

log = structlog.get_logger(__name__)

#: Politica de uso do Nominatim: no maximo 1 requisicao por segundo.
INTERVALO_MINIMO_S = 1.1

#: ``addresstype``/``type`` do Nominatim -> valor de ``geo_accuracy``.
#: Calibrado com o que a base real devolveu; ``road`` e o caso dominante.
PRECISAO_POR_TIPO = {
    "house": "EXATO",
    "house_number": "EXATO",
    "building": "EXATO",
    "shop": "EXATO",
    "amenity": "EXATO",
    "industrial": "EXATO",
    "road": "RUA",
    "residential": "RUA",
    "street": "RUA",
    "footway": "RUA",
    "postcode": "CEP",
    "postal_code": "CEP",
    "city": "MUNICIPIO",
    "town": "MUNICIPIO",
    "village": "MUNICIPIO",
    "municipality": "MUNICIPIO",
    "administrative": "MUNICIPIO",
    "suburb": "MUNICIPIO",
    "neighbourhood": "MUNICIPIO",
}

#: Precisoes que nao servem para guiar o motorista ate a porta.
PRECISOES_INSERVIVEIS = frozenset({"MUNICIPIO", "FALHOU"})

#: Da melhor para a pior. Usada para aplicar o teto de cada tentativa.
_ORDEM_PRECISAO = ("EXATO", "RUA", "CEP", "MUNICIPIO")


def _limitar(accuracy: str, teto: str) -> str:
    """A pior entre a precisao devolvida e o teto da tentativa."""
    if accuracy not in _ORDEM_PRECISAO:
        return accuracy
    return max(accuracy, teto, key=_ORDEM_PRECISAO.index)


@dataclass(frozen=True)
class Tentativa:
    """Uma busca no Nominatim e a melhor precisao que ela pode declarar."""

    nome: str
    parametros: dict[str, str]
    teto: str = "EXATO"


@dataclass(frozen=True)
class EnderecoConsulta:
    """Um endereco a geocodificar."""

    endereco: str
    numero: str = ""
    bairro: str = ""
    cidade: str = ""
    uf: str = ""
    cep: str = ""

    @property
    def hash(self) -> str:
        return hash_endereco(self.endereco, self.numero, self.bairro, self.cidade, self.uf)

    def texto_para_busca(self) -> str:
        """Texto natural para o Nominatim: acentos preservados, numero ausente omitido.

        Diferente da chave do cache, que e agressiva. Mandar "SN" como numero
        atrapalha a busca.
        """
        numero = normalizar_numero(self.numero)
        partes = [
            f"{self.endereco}, {numero}" if numero != "SN" else self.endereco,
            self.bairro,
            self.cidade,
            self.uf,
        ]
        return ", ".join(p.strip() for p in partes if (p or "").strip())

    def tentativas(self) -> list[Tentativa]:
        """Buscas em ordem, da mais completa para a mais generica.

        Degraus que repetiriam a anterior (sem bairro, sem numero, sem CEP) sao
        pulados — cada um custa ~1 s pela politica do Nominatim.
        """
        numero = normalizar_numero(self.numero)
        tem_numero = bool(numero) and numero != "SN"
        rua_numero = f"{self.endereco}, {numero}" if tem_numero else self.endereco
        cidade_uf = [self.cidade, self.uf]

        lista = [Tentativa("completo", {"q": self.texto_para_busca()})]
        if (self.bairro or "").strip():
            lista.append(Tentativa("sem_bairro", {"q": _juntar([rua_numero, *cidade_uf])}))
        if tem_numero:
            lista.append(
                Tentativa("sem_numero", {"q": _juntar([self.endereco, *cidade_uf])}, "RUA")
            )
        cep = "".join(c for c in (self.cep or "") if c.isdigit())
        if len(cep) == 8:
            lista.append(
                Tentativa("cep", {"postalcode": f"{cep[:5]}-{cep[5:]}", "country": "Brasil"}, "CEP")
            )
        if (self.cidade or "").strip():
            lista.append(Tentativa("municipio", {"q": _juntar(cidade_uf)}, "MUNICIPIO"))
        # Sem endereco algum, nao ha o que buscar.
        return [t for t in lista if any(v.strip() for v in t.parametros.values())]


def _juntar(partes: list[str]) -> str:
    return ", ".join(p.strip() for p in partes if (p or "").strip())


@dataclass(frozen=True)
class ResultadoGeocode:
    hash_endereco: str
    latitude: float | None
    longitude: float | None
    accuracy: str
    provider: str
    do_cache: bool

    @property
    def utilizavel(self) -> bool:
        """Serve para guiar o motorista, ou precisa de ajuste manual?"""
        return self.latitude is not None and self.accuracy not in PRECISOES_INSERVIVEIS


def precisao_de(resposta: dict) -> str:
    """Traduz a resposta do Nominatim para o enum ``geo_accuracy``."""
    tipo = (resposta.get("addresstype") or resposta.get("type") or "").lower()
    if tipo in PRECISAO_POR_TIPO:
        return PRECISAO_POR_TIPO[tipo]

    # Sem tipo conhecido, a classe ainda diz bastante.
    classe = (resposta.get("class") or "").lower()
    if classe == "highway":
        return "RUA"
    if classe in ("place", "building", "shop", "amenity", "office"):
        return "EXATO"
    if classe == "boundary":
        return "MUNICIPIO"

    # Na duvida, o valor mais pessimista: assim o ponto aparece como impreciso e
    # pede ajuste, em vez de fingir uma precisao que nao temos.
    log.warning("geocode.tipo_desconhecido", tipo=tipo, classe=classe)
    return "MUNICIPIO"


class GeocodingService:
    """Consulta o cache primeiro; so vai ao Nominatim quando precisa."""

    def __init__(self, db: Session, cliente: httpx.AsyncClient | None = None) -> None:
        self._db = db
        self._settings = get_settings()
        self._cliente = cliente
        self._ultima_chamada = 0.0

    async def geocodificar(self, enderecos: list[EnderecoConsulta]) -> list[ResultadoGeocode]:
        """Resolve a lista inteira, servindo do cache o que puder.

        Enderecos repetidos na mesma lista sao consultados uma vez so — comum,
        porque varias notas caem no mesmo lugar.
        """
        resultados: dict[str, ResultadoGeocode] = {}
        pendentes: dict[str, EnderecoConsulta] = {}

        for consulta in enderecos:
            chave = consulta.hash
            if chave in resultados or chave in pendentes:
                continue
            achado = self._buscar_no_cache(chave)
            if achado is not None:
                resultados[chave] = achado
            else:
                pendentes[chave] = consulta

        for chave, consulta in pendentes.items():
            resultados[chave] = await self._consultar_nominatim(consulta)

        # Devolve na ordem pedida, repetindo o resultado dos enderecos iguais.
        return [resultados[c.hash] for c in enderecos]

    # ------------------------------------------------------------- cache

    def _buscar_no_cache(self, chave: str) -> ResultadoGeocode | None:
        linha = self._db.execute(
            text(
                "SELECT latitude, longitude, accuracy::text AS accuracy, provider "
                "FROM geocode_cache WHERE hash_endereco = :h"
            ),
            {"h": chave},
        ).fetchone()
        if linha is None:
            return None

        # ult_uso alimenta a politica de retencao prevista para a Fase 8.
        self._db.execute(
            text("UPDATE geocode_cache SET ult_uso = now() WHERE hash_endereco = :h"),
            {"h": chave},
        )
        self._db.commit()
        return ResultadoGeocode(
            hash_endereco=chave,
            latitude=linha.latitude,
            longitude=linha.longitude,
            accuracy=linha.accuracy,
            provider=linha.provider,
            do_cache=True,
        )

    def _gravar_no_cache(
        self, consulta: EnderecoConsulta, lat: float, lon: float, accuracy: str, provider: str
    ) -> None:
        """Grava respeitando o ajuste manual, que tem precedencia sobre tudo."""
        self._db.execute(
            text("""
                INSERT INTO geocode_cache
                    (hash_endereco, cep, endereco, numero, latitude, longitude,
                     accuracy, provider)
                VALUES
                    (:h, :cep, :endereco, :numero, :lat, :lon,
                     CAST(:accuracy AS geo_accuracy), :provider)
                ON CONFLICT (hash_endereco) DO UPDATE SET
                    latitude  = EXCLUDED.latitude,
                    longitude = EXCLUDED.longitude,
                    accuracy  = EXCLUDED.accuracy,
                    provider  = EXCLUDED.provider,
                    ult_uso   = now()
                WHERE geocode_cache.accuracy <> 'MANUAL'
            """),
            {
                "h": consulta.hash,
                "cep": (consulta.cep or "")[:12],
                "endereco": chave_normalizada(
                    consulta.endereco,
                    consulta.numero,
                    consulta.bairro,
                    consulta.cidade,
                    consulta.uf,
                )[:255],
                "numero": normalizar_numero(consulta.numero)[:20],
                "lat": lat,
                "lon": lon,
                "accuracy": accuracy,
                "provider": provider,
            },
        )
        self._db.commit()

    def registrar_ajuste_manual(self, chave: str, lat: float, lon: float) -> ResultadoGeocode:
        """Pino arrastado pelo operador. Passa a valer para todas as rotas.

        Faz *upsert*: o endereco pode nunca ter sido geocodificado com sucesso —
        e justamente ai que o ajuste manual mais importa.
        """
        self._db.execute(
            text("""
                INSERT INTO geocode_cache
                    (hash_endereco, latitude, longitude, accuracy, provider)
                VALUES (:h, :lat, :lon, 'MANUAL', 'manual')
                ON CONFLICT (hash_endereco) DO UPDATE SET
                    latitude  = EXCLUDED.latitude,
                    longitude = EXCLUDED.longitude,
                    accuracy  = 'MANUAL',
                    provider  = 'manual',
                    ult_uso   = now()
            """),
            {"h": chave, "lat": lat, "lon": lon},
        )
        self._db.commit()
        return ResultadoGeocode(
            hash_endereco=chave,
            latitude=lat,
            longitude=lon,
            accuracy="MANUAL",
            provider="manual",
            do_cache=False,
        )

    # --------------------------------------------------------- nominatim

    async def _consultar_nominatim(self, consulta: EnderecoConsulta) -> ResultadoGeocode:
        """Percorre as tentativas e para na primeira que achar algo."""
        cabecalhos = {"User-Agent": self._settings.nominatim_user_agent}
        falhou = ResultadoGeocode(consulta.hash, None, None, "FALHOU", "nominatim", False)

        for tentativa in consulta.tentativas():
            await self._respeitar_limite()
            parametros: dict[str, str | int] = {
                **tentativa.parametros,
                "format": "json",
                "limit": 1,
                "addressdetails": 1,
                "countrycodes": "br",
            }
            try:
                dados = await self._get(parametros, cabecalhos)
            except (httpx.HTTPError, ValueError) as exc:
                # Falha de rede NAO entra no cache: seria gravar um erro transitorio
                # como se fosse a verdade do endereco, e o cache e permanente. Nem
                # adianta seguir tentando com o servico fora.
                log.warning("geocode.falhou", erro=str(exc), tentativa=tentativa.nome)
                return falhou

            if not dados:
                log.info("geocode.nao_encontrado", tentativa=tentativa.nome)
                continue

            primeiro = dados[0]
            lat, lon = float(primeiro["lat"]), float(primeiro["lon"])
            accuracy = _limitar(precisao_de(primeiro), tentativa.teto)
            log.info("geocode.encontrado", tentativa=tentativa.nome, accuracy=accuracy)
            self._gravar_no_cache(consulta, lat, lon, accuracy, "nominatim")
            return ResultadoGeocode(consulta.hash, lat, lon, accuracy, "nominatim", False)

        return falhou

    async def _get(self, parametros: dict[str, str | int], cabecalhos: dict) -> list:
        url = f"{self._settings.nominatim_base_url.rstrip('/')}/search"
        if self._cliente is not None:
            resposta = await self._cliente.get(url, params=parametros, headers=cabecalhos)
        else:
            async with httpx.AsyncClient(timeout=20.0) as cliente:
                resposta = await cliente.get(url, params=parametros, headers=cabecalhos)
        resposta.raise_for_status()
        return resposta.json()

    async def _respeitar_limite(self) -> None:
        """Politica do Nominatim: no maximo 1 req/s."""
        espera = INTERVALO_MINIMO_S - (time.monotonic() - self._ultima_chamada)
        if espera > 0:
            await asyncio.sleep(espera)
        self._ultima_chamada = time.monotonic()


__all__ = [
    "PRECISAO_POR_TIPO",
    "PRECISOES_INSERVIVEIS",
    "EnderecoConsulta",
    "Tentativa",
    "GeocodingService",
    "ResultadoGeocode",
    "precisao_de",
]
