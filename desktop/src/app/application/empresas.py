"""Regra de acesso as empresas: ``Usuarios.EmpresasAutorizado``.

O ERP guarda as empresas liberadas para o usuario numa unica coluna
``nvarchar(50)``, delimitada por virgula nas duas pontas: ``,1,3,4,9,10,``.

Conferido na base real (PEDREIRA, 248 usuarios):

* A lista **nao vem ordenada** — ``,1,3,2,4,5,9,7,8,10,12,6,13,14,15,`` e comum.
* Usuario sem nenhuma empresa e gravado como uma **unica virgula** (``,``), nao
  como string vazia. Nenhum usuario tinha NULL.
* Ha usuarios autorizados em codigos que nao existem mais em ``Empresas``, entao o
  cruzamento e uma intersecao — codigo desconhecido e ignorado, nao e erro.

.. warning::
   A coluna tem 50 caracteres e o maior valor em uso ja ocupa 40
   (``,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,17,``). Numa base com ~20 empresas o
   cadastro estoura silenciosamente e o usuario perde acesso as ultimas. E
   limitacao do ERP, nao deste app, mas vale avisar o cliente.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.application.models import CompanyRef


def parse_empresas_autorizado(valor: str | None) -> frozenset[int]:
    """Converte ``,1,3,4,`` no conjunto ``{1, 3, 4}``.

    Tolerante de proposito: espacos, delimitadores repetidos e lixo nao numerico
    sao descartados em silencio. Um cadastro torto no ERP deve reduzir o acesso do
    usuario, nunca derrubar a tela de selecao.

    ``None``, ``""`` e ``","`` significam **nenhuma empresa autorizada** — e nao
    "todas". Liberar tudo por engano seria falha de seguranca; nao liberar nada e
    visivel e o operador reclama.
    """
    if not valor:
        return frozenset()

    codigos: set[int] = set()
    for parte in valor.split(","):
        parte = parte.strip()
        if not parte:
            continue
        try:
            codigos.add(int(parte))
        except ValueError:
            # Codigo nao numerico: cadastro invalido, ignora essa entrada.
            continue
    return frozenset(codigos)


def filtrar_empresas_autorizadas(
    empresas: Iterable[CompanyRef], autorizadas: frozenset[int]
) -> list[CompanyRef]:
    """Interseca as empresas do banco com as liberadas para o usuario.

    ``CompanyRef.code`` vem como texto de ``Empresas.CodEmpresa``; codigo que nao
    converte para inteiro fica de fora, pelo mesmo motivo do parse.
    """
    if not autorizadas:
        return []

    permitidas: list[CompanyRef] = []
    for empresa in empresas:
        try:
            codigo = int(str(empresa.code).strip())
        except (ValueError, AttributeError):
            continue
        if codigo in autorizadas:
            permitidas.append(empresa)
    return permitidas


__all__ = ["filtrar_empresas_autorizadas", "parse_empresas_autorizado"]
