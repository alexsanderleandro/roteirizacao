"""Geracao do manifesto em PDF a partir de um ResumoRota real.

Nao ha como testar o conteudo visual, mas a integracao completa — dados reais
indo ate um arquivo PDF valido, sem excecao — vale o teste: e onde a versao
anterior tinha o corte de 25 caracteres e o pagesize letter.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

from app.application.models import TransportadorRef
from app.application.paradas import agrupar_por_endereco, resumir_rota
from app.domain.entities import EntregaERP
from app.infrastructure.pdf.generator import ManifestoPdfGenerator


def _nota(numero: str, cod_cliente: str, **campos) -> EntregaERP:
    base = {
        "cod_empresa": 3,
        "cod_carga": 1,
        "cod_cliente": cod_cliente,
        "numero_nota": numero,
        "num_pedido": "",
        "data_emissao": date(2026, 7, 16),
        # Nome propositalmente com mais de 25 caracteres: a versao anterior
        # cortava aqui com o comentario "mascaramento LGPD".
        "cliente_nome": "RIO WORD CONSTRUCENTER MATERIAL DE CONSTRUCAO LTDA",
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


def test_gera_pdf_valido(tmp_path: Path) -> None:
    paradas = agrupar_por_endereco(
        [_nota("1", "C1"), _nota("2", "C2", numero_end="10", status_nfe="Pendente")]
    )
    resumo = resumir_rota(
        paradas, TransportadorRef(placa="ABC1D23", nome="T", capacidade_kg=32_000)
    )
    destino = tmp_path / "manifesto.pdf"

    ManifestoPdfGenerator.gerar_manifesto(
        str(destino),
        codigo_rota=42,
        resumo=resumo,
        transportador=TransportadorRef(placa="ABC1D23", nome="TRANSPORTADORA X"),
        data_abertura=date(2026, 7, 16),
    )

    assert destino.exists()
    assert destino.stat().st_size > 0
    assert destino.read_bytes().startswith(b"%PDF")


def test_pdf_sem_paradas_bloqueadas_nao_estoura(tmp_path: Path) -> None:
    """Rota 100% liberada: a secao de bloqueadas simplesmente nao aparece."""
    paradas = agrupar_por_endereco([_nota("1", "C1")])
    resumo = resumir_rota(paradas, None)
    destino = tmp_path / "sem_bloqueadas.pdf"

    ManifestoPdfGenerator.gerar_manifesto(
        str(destino),
        codigo_rota=1,
        resumo=resumo,
        transportador=TransportadorRef(placa="ABC1D23", nome="T"),
        data_abertura=date(2026, 7, 16),
    )

    assert destino.exists()
    assert not resumo.bloqueadas
