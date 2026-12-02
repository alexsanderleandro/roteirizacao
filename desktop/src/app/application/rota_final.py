"""Monta o payload de ``POST /rotas`` a partir da rota montada na tela.

Fica separado da UI e da API de proposito: e uma transformacao de dados pura,
testavel sem Qt e sem rede — mesmo padrao de ``paradas.py`` e ``capacidade.py``.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import date

from app.application.models import TransportadorRef
from app.application.paradas import Parada, ResumoRota


@dataclass(frozen=True)
class RotaParaGravar:
    """Payload pronto para ``RoteirizacaoApiClient.criar_rota``."""

    tenant_id: str
    placa_veiculo: str
    transportador_nome: str
    data_abertura: date
    criado_por_nome: str
    estacao: str
    #: Hash deterministico do conteudo da rota — protege contra duplicar ao
    #: reenviar depois de um timeout. Ver ``_calcular_idempotency_key``.
    idempotency_key: str
    entregas: list[dict]


def montar_rota_para_gravar(
    tenant_id: str,
    resumo: ResumoRota,
    transportador: TransportadorRef,
    data_abertura: date,
    estacao: str,
    usuario: str,
) -> RotaParaGravar:
    """Converte o ``ResumoRota`` da tela no payload que a API espera.

    Cada ``Parada`` **liberada** vira uma ``EntregaCreate`` por nota — uma parada
    com duas entregas agrupadas gera duas linhas, todas com a mesma sequencia (a
    posicao da parada) e a mesma coordenada. Paradas **bloqueadas** por NFe
    pendente nunca chegam aqui: e a mesma decisao que a tela de montagem ja
    aplica ao decidir o que pode ser gerado.

    ``sequencia_original`` preserva a ordem geografica que ``agrupar_por_endereco``
    produziu, antes do operador reordenar por arraste — permite medir depois o
    quanto a sugestao automatica foi alterada. Vem de ``Parada.ordem_original``,
    gravado uma unica vez na propria parada: recalcular a partir da posicao atual
    em ``resumo.paradas`` estaria errado, porque essa lista ja pode refletir o
    arraste do operador (a tela reconstroi o ``ResumoRota`` a cada reordenacao).
    """
    entregas: list[dict] = []
    for posicao, parada in enumerate(resumo.liberadas, start=1):
        entregas.extend(_entregas_da_parada(parada, posicao, parada.ordem_original))

    return RotaParaGravar(
        tenant_id=tenant_id,
        placa_veiculo=transportador.placa,
        transportador_nome=transportador.nome,
        data_abertura=data_abertura,
        criado_por_nome=usuario,
        estacao=estacao,
        idempotency_key=_calcular_idempotency_key(
            tenant_id, transportador.placa, data_abertura, entregas
        ),
        entregas=entregas,
    )


def _calcular_idempotency_key(
    tenant_id: str, placa_veiculo: str, data_abertura: date, entregas: list[dict]
) -> str:
    """Hash estavel do conteudo da rota: mesma rota, mesma chave.

    Clicar duas vezes em "Confirmar e gravar" (ou um retry apos timeout) monta o
    mesmo payload e produz a mesma chave — a API devolve a rota ja gravada em
    vez de duplicar. Alterar qualquer nota (adicionar, tirar, remontar) muda o
    conjunto ``(cod_empresa, numero_nota)`` e portanto a chave: e uma rota
    diferente de verdade, deve poder ser gravada.
    """
    notas = sorted(f"{e['cod_empresa']}:{e['numero_nota']}" for e in entregas)
    bruto = "|".join([tenant_id, placa_veiculo, data_abertura.isoformat(), *notas])
    return hashlib.sha256(bruto.encode("utf-8")).hexdigest()


def _entregas_da_parada(parada: Parada, sequencia: int, sequencia_original: int) -> list[dict]:
    return [
        {
            "sequencia": sequencia,
            "sequencia_original": sequencia_original,
            "cod_carga": entrega.cod_carga,
            "cod_empresa": entrega.cod_empresa,
            "numero_nota": entrega.numero_nota,
            "num_pedido": entrega.num_pedido,
            "nfe_chave_acesso": entrega.nfe_chave,
            "cep": entrega.cep,
            "endereco": entrega.endereco,
            "numero_end": entrega.numero_end,
            "latitude": parada.latitude,
            "longitude": parada.longitude,
            "geo_accuracy": parada.accuracy or None,
        }
        for entrega in parada.entregas
    ]


__all__ = ["RotaParaGravar", "montar_rota_para_gravar"]
