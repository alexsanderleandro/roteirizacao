"""Montagem do payload de POST /rotas a partir do ResumoRota da tela."""

from __future__ import annotations

from dataclasses import replace
from datetime import date

from app.application.models import TransportadorRef
from app.application.paradas import agrupar_por_endereco, resumir_rota
from app.application.rota_final import montar_rota_para_gravar
from app.domain.entities import EntregaERP


def _nota(numero: str, cod_cliente: str, **campos) -> EntregaERP:
    base = {
        "cod_empresa": 3,
        "cod_carga": 1,
        "cod_cliente": cod_cliente,
        "numero_nota": numero,
        "num_pedido": "PED1",
        "data_emissao": date(2026, 7, 16),
        "cliente_nome": "CLIENTE",
        "cep": "21042000",
        "endereco": "AVENIDA BENTO RIBEIRO DANTAS",
        "numero_end": "555",
        "bairro": "MARE",
        "cidade": "RIO DE JANEIRO",
        "uf": "RJ",
        "peso_bruto": 1000.0,
        "status_nfe": "Autorizada",
    }
    return EntregaERP(**{**base, **campos})


def _transportador() -> TransportadorRef:
    return TransportadorRef(placa="ABC1D23", nome="TRANSPORTADORA X", capacidade_kg=32_000)


def test_paradas_bloqueadas_nao_entram_no_payload():
    """Regra ja aplicada na tela de montagem: NFe pendente fica de fora."""
    paradas = agrupar_por_endereco(
        [
            _nota("1", "C1", status_nfe="Autorizada"),
            _nota("2", "C2", status_nfe="Pendente", numero_end="999"),
        ]
    )
    resumo = resumir_rota(paradas, None)

    rota = montar_rota_para_gravar(
        tenant_id="t1",
        resumo=resumo,
        transportador=_transportador(),
        data_abertura=date(2026, 7, 16),
        estacao="SRV/BANCO",
        usuario="alex",
    )

    assert len(rota.entregas) == 1
    assert rota.entregas[0]["numero_nota"] == "1"


def test_parada_com_duas_entregas_gera_duas_linhas_mesma_sequencia():
    """Uma parada agrupada (2 notas, mesmo cliente/endereço) -> 2 EntregaCreate."""
    paradas = agrupar_por_endereco(
        [_nota("1", "C1"), _nota("2", "C1")]  # mesmo cliente e endereço: 1 parada
    )
    resumo = resumir_rota(paradas, None)
    assert len(resumo.paradas) == 1  # confirma o agrupamento antes do teste real

    rota = montar_rota_para_gravar(
        tenant_id="t1",
        resumo=resumo,
        transportador=_transportador(),
        data_abertura=date(2026, 7, 16),
        estacao="SRV/BANCO",
        usuario="alex",
    )

    assert len(rota.entregas) == 2
    assert {e["numero_nota"] for e in rota.entregas} == {"1", "2"}
    assert rota.entregas[0]["sequencia"] == rota.entregas[1]["sequencia"] == 1


def test_sequencia_original_preserva_ordem_geografica():
    """sequencia_original nao muda mesmo que a rodada de mapa reordene depois."""
    paradas = agrupar_por_endereco(
        [
            _nota("1", "C1", cidade="ANGRA DOS REIS"),
            _nota("2", "C2", cidade="NITEROI", numero_end="10"),
        ]
    )
    # agrupar_por_endereco ja ordena geograficamente: Angra antes de Niteroi
    # (paradas[i].ordem_original ja fica gravado aqui, antes do arraste abaixo)

    # Simula o operador reordenando por arraste: inverte a ordem liberada.
    resumo_reordenado = resumir_rota(list(reversed(paradas)), None)

    rota = montar_rota_para_gravar(
        tenant_id="t1",
        resumo=resumo_reordenado,
        transportador=_transportador(),
        data_abertura=date(2026, 7, 16),
        estacao="SRV/BANCO",
        usuario="alex",
    )

    por_nota = {e["numero_nota"]: e for e in rota.entregas}
    # sequencia segue a ordem NOVA (arrastada); sequencia_original, a original.
    assert por_nota["1"]["sequencia"] == 2  # Angra foi para o fim
    assert por_nota["2"]["sequencia"] == 1
    assert por_nota["1"]["sequencia_original"] == 1  # mas a original se mantem
    assert por_nota["2"]["sequencia_original"] == 2


def test_coordenada_da_parada_vai_para_cada_entrega():
    paradas = agrupar_por_endereco([_nota("1", "C1")])
    parada_com_geo = replace(paradas[0], latitude=-22.86, longitude=-43.24, accuracy="RUA")
    resumo = resumir_rota([parada_com_geo], None)

    rota = montar_rota_para_gravar(
        tenant_id="t1",
        resumo=resumo,
        transportador=_transportador(),
        data_abertura=date(2026, 7, 16),
        estacao="SRV/BANCO",
        usuario="alex",
    )

    assert rota.entregas[0]["latitude"] == -22.86
    assert rota.entregas[0]["geo_accuracy"] == "RUA"


def test_sem_geocodificar_geo_accuracy_fica_none():
    """Payload nao pode mandar string vazia como se fosse um enum valido."""
    paradas = agrupar_por_endereco([_nota("1", "C1")])
    resumo = resumir_rota(paradas, None)

    rota = montar_rota_para_gravar(
        tenant_id="t1",
        resumo=resumo,
        transportador=_transportador(),
        data_abertura=date(2026, 7, 16),
        estacao="SRV/BANCO",
        usuario="alex",
    )

    assert rota.entregas[0]["geo_accuracy"] is None


def test_idempotency_key_repete_para_o_mesmo_conteudo():
    """Reenviar a mesma rota (retry apos timeout) tem que gerar a mesma chave."""
    paradas = agrupar_por_endereco([_nota("1", "C1")])
    resumo = resumir_rota(paradas, None)

    def _montar():
        return montar_rota_para_gravar(
            tenant_id="t1",
            resumo=resumo,
            transportador=_transportador(),
            data_abertura=date(2026, 7, 16),
            estacao="SRV/BANCO",
            usuario="alex",
        )

    assert _montar().idempotency_key == _montar().idempotency_key


def test_idempotency_key_muda_se_as_notas_mudam():
    """Uma rota com conteudo diferente precisa poder ser gravada — chave diferente."""
    resumo1 = resumir_rota(agrupar_por_endereco([_nota("1", "C1")]), None)
    resumo2 = resumir_rota(agrupar_por_endereco([_nota("2", "C1")]), None)

    def _chave(resumo):
        return montar_rota_para_gravar(
            tenant_id="t1",
            resumo=resumo,
            transportador=_transportador(),
            data_abertura=date(2026, 7, 16),
            estacao="SRV/BANCO",
            usuario="alex",
        ).idempotency_key

    assert _chave(resumo1) != _chave(resumo2)


def test_dados_gerais_da_rota():
    paradas = agrupar_por_endereco([_nota("1", "C1")])
    resumo = resumir_rota(paradas, None)

    rota = montar_rota_para_gravar(
        tenant_id="tenant-123",
        resumo=resumo,
        transportador=_transportador(),
        data_abertura=date(2026, 7, 16),
        estacao="CEOSOFT-SERV1/PEDREIRA",
        usuario="Alex Leandro",
    )

    assert rota.tenant_id == "tenant-123"
    assert rota.placa_veiculo == "ABC1D23"
    assert rota.transportador_nome == "TRANSPORTADORA X"
    assert rota.criado_por_nome == "Alex Leandro"
    assert rota.estacao == "CEOSOFT-SERV1/PEDREIRA"
    assert rota.data_abertura == date(2026, 7, 16)


def test_payload_leva_o_que_o_motorista_ve_na_parada():
    paradas = agrupar_por_endereco([_nota("1", "C1", cliente_nome="  RIO WORD LTDA ")])
    rota = montar_rota_para_gravar(
        tenant_id="t1",
        resumo=resumir_rota(paradas, None),
        transportador=_transportador(),
        data_abertura=date(2026, 7, 16),
        estacao="SRV/BANCO",
        usuario="alex",
        raio_base_m=150,
    )

    entrega = rota.entregas[0]
    assert entrega["cliente_nome"] == "RIO WORD LTDA"
    assert (entrega["bairro"], entrega["cidade"], entrega["uf"]) == ("MARE", "RIO DE JANEIRO", "RJ")
    assert entrega["peso_kg"] == 1000.0
    assert rota.raio_base_m == 150


def test_texto_longo_do_erp_e_cortado_no_tamanho_da_api():
    """Um cadastro longo no ERP nao pode barrar a gravacao da rota com 422."""
    paradas = agrupar_por_endereco([_nota("1", "C1", cliente_nome="X" * 300, uf="RJX")])
    rota = montar_rota_para_gravar(
        tenant_id="t1",
        resumo=resumir_rota(paradas, None),
        transportador=_transportador(),
        data_abertura=date(2026, 7, 16),
        estacao="SRV/BANCO",
        usuario="alex",
    )

    assert len(rota.entregas[0]["cliente_nome"]) == 200
    assert rota.entregas[0]["uf"] == "RJ"
