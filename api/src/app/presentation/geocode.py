"""Endpoints de geocodificacao.

O desktop manda os enderecos da rota; a API resolve servindo do cache central
sempre que possivel e persiste o que consultou. E o cache ser central que faz o
ajuste manual de um operador valer para todas as estacoes.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.domain.enums import PerfilUsuario
from app.domain.geocoding import EnderecoConsulta, GeocodingService
from app.infrastructure.db.base import get_session
from app.presentation.deps import exigir_perfil
from app.presentation.schemas import (
    AjusteManualRequest,
    GeocodeRequest,
    GeocodeResponse,
    GeocodeResultado,
)

router = APIRouter(prefix="/geocode", tags=["geocode"])

SessionDep = Annotated[Session, Depends(get_session)]

_operador_ou_gerente = exigir_perfil(
    PerfilUsuario.OPERADOR.value, PerfilUsuario.GERENTE.value, PerfilUsuario.ADMIN.value
)


@router.post("", response_model=GeocodeResponse, dependencies=[Depends(_operador_ou_gerente)])
async def geocodificar(dados: GeocodeRequest, session: SessionDep) -> GeocodeResponse:
    """Resolve uma lista de enderecos.

    Pode demorar: o Nominatim so aceita 1 requisicao por segundo, entao uma rota
    com 20 paradas novas leva ~20 s. Do cache, e instantaneo — e o caso comum
    depois que a carteira de clientes se repete.
    """
    servico = GeocodingService(session)
    consultas = [
        EnderecoConsulta(
            endereco=e.endereco,
            numero=e.numero,
            bairro=e.bairro,
            cidade=e.cidade,
            uf=e.uf,
            cep=e.cep,
        )
        for e in dados.enderecos
    ]
    resultados = await servico.geocodificar(consultas)
    return GeocodeResponse(
        resultados=[
            GeocodeResultado(
                hash_endereco=r.hash_endereco,
                latitude=r.latitude,
                longitude=r.longitude,
                accuracy=r.accuracy,
                provider=r.provider,
                do_cache=r.do_cache,
                utilizavel=r.utilizavel,
            )
            for r in resultados
        ]
    )


@router.patch(
    "/{hash_endereco}",
    response_model=GeocodeResultado,
    status_code=status.HTTP_200_OK,
    dependencies=[Depends(_operador_ou_gerente)],
)
def ajustar_manualmente(
    hash_endereco: str, dados: AjusteManualRequest, session: SessionDep
) -> GeocodeResultado:
    """Grava o pino que o operador arrastou no mapa.

    Vira ``accuracy = MANUAL`` e passa a ter precedencia: nenhuma consulta
    automatica posterior sobrescreve. E o unico ponto confiavel que temos, e
    joga-lo fora seria perder trabalho humano.
    """
    servico = GeocodingService(session)
    r = servico.registrar_ajuste_manual(hash_endereco, dados.latitude, dados.longitude)
    return GeocodeResultado(
        hash_endereco=r.hash_endereco,
        latitude=r.latitude,
        longitude=r.longitude,
        accuracy=r.accuracy,
        provider=r.provider,
        do_cache=r.do_cache,
        utilizavel=r.utilizavel,
    )
