"""Geracao do manifesto em PDF a partir de um ResumoRota real.

Nao ha como testar o conteudo visual, mas a integracao completa — dados reais
indo ate um arquivo PDF valido, sem excecao — vale o teste: e onde a versao
anterior tinha o corte de 25 caracteres e o pagesize letter.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import pytest
from reportlab import rl_config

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


def test_texto_do_erp_com_marcacao_aparece_no_pdf(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Razao social e endereco trazem "<" e "&". Sem escapar, o ``Paragraph`` le
    ``<MATERIAIS>`` como tag desconhecida e o texto some do manifesto em silencio."""
    # Sem compressao, o texto fica legivel nos bytes do PDF.
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    paradas = agrupar_por_endereco(
        [
            _nota(
                "1",
                "C1",
                cliente_nome="M&M <MATERIAIS> LTDA",
                endereco="RUA A & B <BLOCO 2>",
                status_nfe="Pendente",
            ),
            _nota("2", "C2", numero_end="10"),
        ]
    )
    resumo = resumir_rota(paradas, None)
    destino = tmp_path / "marcacao.pdf"

    ManifestoPdfGenerator.gerar_manifesto(
        str(destino),
        codigo_rota=7,
        resumo=resumo,
        transportador=TransportadorRef(placa="ABC1D23", nome="TRANSP <X> & FILHOS"),
        data_abertura=date(2026, 7, 16),
    )

    # O ReportLab fatia a linha em varios ``(trecho) Tj``; junta para ler o texto.
    texto = re.sub(rb"\)\s*Tj\s*\(", b"", destino.read_bytes())
    assert b"M&M <MATERIAIS>" in texto
    assert b"<BLOCO 2>" in texto
    assert b"TRANSP <X> & FILHOS" in texto


def test_manifesto_traz_o_codigo_e_a_validade_do_acesso(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rl_config, "pageCompression", 0)
    paradas = agrupar_por_endereco([_nota("1", "C1")])
    destino = tmp_path / "com_qr.pdf"

    ManifestoPdfGenerator.gerar_manifesto(
        str(destino),
        codigo_rota=9,
        resumo=resumir_rota(paradas, None),
        transportador=TransportadorRef(placa="ABC1D23", nome="T"),
        data_abertura=date(2026, 10, 22),
        acesso=("K7M2Q-9XDTA", "2026-10-25T02:59:59+00:00"),
    )

    texto = re.sub(rb"\)\s*Tj\s*\(", b"", destino.read_bytes())
    assert b"K7M2Q-9XDTA" in texto
    assert b"24/10/2026 23:59" in texto  # horario de Brasilia
