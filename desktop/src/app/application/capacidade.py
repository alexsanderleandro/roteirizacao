"""Regra de capacidade do veiculo: a carga cabe no caminhao?

``Transportadores.CapacidadeKG`` e a **carga util** — quanto o veiculo pode
transportar —, nao o peso bruto total. Conferido no ERP real: a placa KZQ0237 tem
``Tara = 14.500`` e ``CapacidadeKG = 32.000``, o que da 46,5 t de PBT, exatamente
o padrao de uma carreta brasileira. Por isso a comparacao e direta::

    peso da carga > CapacidadeKG  ->  excesso

A tara **nao entra na conta**. Soma-la faria uma carga de 30 t, que cabe nos 32 t
permitidos, disparar alerta indevido. Ela e mantida aqui apenas para compor o
texto informativo com o PBT resultante.

Realidade do cadastro: de 7.239 transportadores do PEDREIRA, apenas 350 (4,8%)
tinham tara e capacidade preenchidas. **Nao conseguir avaliar e o caso comum**, e
a interface trata isso como situacao normal, com aviso discreto.

Nao ha piso de sanidade de proposito. Existe placa cadastrada com
``CapacidadeKG = 100`` e outra com ``420.000``; descartar valores implausiveis em
silencio esconderia cadastro ruim. Deixar o alerta aparecer pressiona a correcao
no ERP.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.application.models import TransportadorRef


@dataclass(frozen=True)
class AvaliacaoCapacidade:
    """Resultado da comparacao entre o peso da carga e a capacidade do veiculo."""

    #: Havia ``CapacidadeKG`` cadastrada? Quando ``False``, os demais campos nao
    #: significam nada — a checagem simplesmente nao pode ser feita.
    avaliavel: bool
    excedeu: bool
    peso_kg: float
    capacidade_kg: float
    #: Quanto passou da capacidade. Zero quando cabe.
    excesso_kg: float
    #: Quanto ainda cabe. Zero quando excede.
    folga_kg: float
    tara_kg: float = 0.0

    @property
    def pbt_kg(self) -> float:
        """Peso bruto total resultante (tara + carga), so para exibicao."""
        return self.tara_kg + self.peso_kg

    def resumo(self) -> str:
        """Texto curto para a coluna da tabela."""
        if not self.avaliavel:
            return "não cadastrada"
        if self.excedeu:
            return f"excede {_kg(self.excesso_kg)}"
        return f"folga {_kg(self.folga_kg)}"

    def detalhe(self) -> str:
        """Frase completa para a linha de mensagem da tela."""
        if not self.avaliavel:
            return (
                "Capacidade do veículo não cadastrada no ERP — "
                "não foi possível verificar o peso desta carga."
            )
        base = f"Carga de {_kg(self.peso_kg)} para capacidade de {_kg(self.capacidade_kg)}"
        if self.tara_kg:
            base += f" (tara {_kg(self.tara_kg)}, PBT {_kg(self.pbt_kg)})"
        if self.excedeu:
            return f"{base}. Excede em {_kg(self.excesso_kg)}."
        return f"{base}. Folga de {_kg(self.folga_kg)}."


def avaliar_capacidade(
    transportador: TransportadorRef | None, peso_kg: float
) -> AvaliacaoCapacidade:
    """Compara o peso da carga com a carga util do veiculo.

    Sem transportador, ou sem ``CapacidadeKG`` util (ausente, zero ou negativa),
    devolve ``avaliavel=False`` — o caso da maioria dos cadastros.
    """
    capacidade = float(transportador.capacidade_kg) if transportador else 0.0
    tara = float(transportador.tara) if transportador else 0.0
    peso = float(peso_kg or 0.0)

    if capacidade <= 0:
        return AvaliacaoCapacidade(
            avaliavel=False,
            excedeu=False,
            peso_kg=peso,
            capacidade_kg=0.0,
            excesso_kg=0.0,
            folga_kg=0.0,
            tara_kg=tara,
        )

    diferenca = peso - capacidade
    excedeu = diferenca > 0
    return AvaliacaoCapacidade(
        avaliavel=True,
        excedeu=excedeu,
        peso_kg=peso,
        capacidade_kg=capacidade,
        excesso_kg=diferenca if excedeu else 0.0,
        folga_kg=0.0 if excedeu else -diferenca,
        tara_kg=tara,
    )


def _kg(valor: float) -> str:
    """Formata quilos no padrao brasileiro: 39.780 kg."""
    return f"{valor:,.0f} kg".replace(",", ".")


__all__ = ["AvaliacaoCapacidade", "avaliar_capacidade"]
