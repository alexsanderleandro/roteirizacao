"""Repositorios: funcoes finas de query/persistencia. Routers chamam aqui."""

from __future__ import annotations

import datetime
import uuid

from sqlalchemy import Select, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.domain.enums import OrigemEvento, StatusEntrega, StatusRota
from app.domain.motorista import raio_por_precisao
from app.infrastructure.db import repo_motorista
from app.infrastructure.db.models import (
    Entrega,
    EntregaStatusHist,
    EstacaoChave,
    Licenciado,
    Motorista,
    Rota,
    TenantOrigem,
)
from app.presentation.schemas import OrigemRota, RotaCreate, TenantResolveRequest

# --------------------------------------------------------------------------- #
# Rota
# --------------------------------------------------------------------------- #


def criar_rota(
    session: Session,
    dados: RotaCreate,
    criado_por: uuid.UUID | None = None,
    *,
    substituir: list[Rota] | None = None,
) -> tuple[Rota, bool]:
    """Cria a rota com suas entregas (snapshot) em uma unica transacao.

    Nasce com status ROTA_GERADA: e o desktop quem decide quando a rota esta
    pronta para o motorista, entao nao ha rascunho intermediario no banco central.

    Devolve ``(rota, criada)``. Quando ``dados.idempotency_key`` repete uma chave
    ja gravada — reenvio apos timeout, por exemplo — a rota existente e
    devolvida com ``criada=False`` em vez de duplicar (mesmo padrao de
    ``resolver_tenant``: idempotente, tolerante a corrida entre duas estacoes).

    ``substituir``: rotas antigas (ja validadas pelo router) canceladas no mesmo
    commit da nova — ou as duas coisas acontecem, ou nenhuma.
    """
    if dados.idempotency_key is not None:
        existente = session.scalars(consulta_rota_repetida(dados)).first()
        if existente is not None:
            return existente, False

    for antiga in substituir or []:
        antiga.status = StatusRota.CANCELADA
        repo_motorista.revogar_acessos(session, antiga.id)

    rota = Rota(
        tenant_id=dados.tenant_id,
        placa_veiculo=dados.placa_veiculo,
        transportador_nome=dados.transportador_nome,
        motorista_id=dados.motorista_id,
        data_abertura=dados.data_abertura,
        distancia_total_m=dados.distancia_total_m,
        tempo_estimado_s=dados.tempo_estimado_s,
        criado_por=criado_por,
        criado_por_nome=dados.criado_por_nome,
        estacao=dados.estacao,
        idempotency_key=dados.idempotency_key,
        status=StatusRota.ROTA_GERADA,
    )
    for item in dados.entregas:
        rota.entregas.append(
            Entrega(
                sequencia=item.sequencia,
                sequencia_original=item.sequencia_original,
                cod_carga=item.cod_carga,
                cod_empresa=item.cod_empresa,
                numero_nota=item.numero_nota,
                num_pedido=item.num_pedido,
                nfe_tipo_serie=item.nfe_tipo_serie,
                nfe_chave_acesso=item.nfe_chave_acesso,
                cep=item.cep,
                endereco=item.endereco,
                numero_end=item.numero_end,
                latitude=item.latitude,
                longitude=item.longitude,
                geo_accuracy=item.geo_accuracy,
                geo_provider=item.geo_provider,
                cliente_nome=item.cliente_nome,
                bairro=item.bairro,
                cidade=item.cidade,
                uf=item.uf,
                peso_kg=item.peso_kg,
                raio_m=raio_por_precisao(item.geo_accuracy, dados.raio_base_m),
            )
        )
    session.add(rota)
    try:
        session.commit()
    except IntegrityError:
        # Duas tentativas com a mesma chave colidiram (retry duplo em paralelo,
        # ou corrida real): a que perdeu so precisa reler o que a outra gravou.
        session.rollback()
        if dados.idempotency_key is not None:
            existente = session.scalars(consulta_rota_repetida(dados)).first()
            if existente is not None:
                return existente, False
        raise
    session.refresh(rota)
    return rota, True


def consulta_rota_repetida(dados: RotaCreate) -> Select[Rota]:
    """Rota ja gravada com a mesma chave **no mesmo tenant**.

    Sem o tenant no filtro, quem mandasse a chave de uma rota alheia a receberia
    de volta. Com ele, a colisao entre tenants cai na unicidade da chave e vira
    409 — nunca devolve dado de outro licenciado.
    """
    return (
        select(Rota)
        .options(selectinload(Rota.entregas))
        .where(Rota.idempotency_key == dados.idempotency_key, Rota.tenant_id == dados.tenant_id)
    )


def rota_iniciada(rota: Rota) -> bool:
    """A rota ja saiu do escritorio: em andamento, concluida ou com entrega mexida."""
    if rota.status in (StatusRota.EM_ANDAMENTO, StatusRota.CONCLUIDA):
        return True
    return any(e.status != StatusEntrega.PENDENTE for e in rota.entregas)


def rotas_por_origem(
    session: Session, *, licenciado_id: uuid.UUID, banco_ref: str, itens: list[OrigemRota]
) -> list[tuple[OrigemRota, list[Rota]]]:
    """Para cada carga/pedido, as rotas nao canceladas que tem entrega dele.

    Pedido sem carga e casado por (empresa, pedido) com ``cod_carga`` 0 ou nulo;
    carga, por (empresa, carga). Itens sem rota ficam de fora da resposta.
    """
    if not itens:
        return []
    empresas = {i.cod_empresa for i in itens}
    cargas = {i.cod_carga for i in itens if i.cod_carga}
    pedidos = {i.num_pedido for i in itens if not i.cod_carga and i.num_pedido}
    filtros = []
    if cargas:
        filtros.append(Entrega.cod_carga.in_(cargas))
    if pedidos:
        filtros.append(Entrega.num_pedido.in_(pedidos))
    if not filtros:
        return []

    linhas = session.execute(
        select(Rota, Entrega.cod_empresa, Entrega.cod_carga, Entrega.num_pedido)
        .join(Entrega, Entrega.rota_id == Rota.id)
        .join(TenantOrigem, Rota.tenant_id == TenantOrigem.id)
        .options(selectinload(Rota.entregas))
        .where(
            TenantOrigem.licenciado_id == licenciado_id,
            TenantOrigem.banco_ref == banco_ref,
            Rota.status != StatusRota.CANCELADA,
            Entrega.cod_empresa.in_(empresas),
            or_(*filtros),
        )
        .order_by(Rota.criado_em.desc())
    ).all()

    por_carga: dict[tuple[int, int], dict[uuid.UUID, Rota]] = {}
    por_pedido: dict[tuple[int, str], dict[uuid.UUID, Rota]] = {}
    for rota, empresa, carga, pedido in linhas:
        if empresa is None:  # filtrado pelo IN acima; so para o verificador de tipos
            continue
        if carga:
            por_carga.setdefault((empresa, carga), {})[rota.id] = rota
        elif pedido:
            por_pedido.setdefault((empresa, pedido), {})[rota.id] = rota

    resultado: list[tuple[OrigemRota, list[Rota]]] = []
    for item in itens:
        if item.cod_carga:
            achadas = por_carga.get((item.cod_empresa, item.cod_carga), {})
        else:
            achadas = por_pedido.get((item.cod_empresa, item.num_pedido), {})
        if achadas:
            resultado.append((item, list(achadas.values())))
    return resultado


def listar_rotas(
    session: Session,
    *,
    licenciado_id: uuid.UUID,
    tenant_id: uuid.UUID | None = None,
    data_abertura: datetime.date | None = None,
    status: StatusRota | None = None,
) -> list[Rota]:
    """Lista as rotas do licenciado, com filtros opcionais por tenant/data/status."""
    stmt = (
        select(Rota)
        .join(TenantOrigem, Rota.tenant_id == TenantOrigem.id)
        .where(TenantOrigem.licenciado_id == licenciado_id)
        .options(selectinload(Rota.entregas))
        .order_by(Rota.criado_em.desc())
    )
    if tenant_id is not None:
        stmt = stmt.where(Rota.tenant_id == tenant_id)
    if data_abertura is not None:
        stmt = stmt.where(Rota.data_abertura == data_abertura)
    if status is not None:
        stmt = stmt.where(Rota.status == status)
    return list(session.scalars(stmt).all())


def obter_rota(session: Session, rota_id: uuid.UUID) -> Rota | None:
    """Recupera uma rota por id com suas entregas."""
    stmt = select(Rota).options(selectinload(Rota.entregas)).where(Rota.id == rota_id)
    return session.scalars(stmt).first()


# --------------------------------------------------------------------------- #
# Tenant
# --------------------------------------------------------------------------- #


def resolver_tenant(
    session: Session, dados: TenantResolveRequest, licenciado_id: uuid.UUID
) -> TenantOrigem:
    """Busca o tenant por (licenciado, banco_ref, cod_empresa); cria se for a primeira vez.

    Idempotente: chamar de novo com o mesmo par devolve a mesma linha. E o que
    permite o desktop resolver o tenant a cada rota sem se preocupar com
    duplicar cadastro. Dois licenciados com o mesmo "SRV01/CEO_DB" ganham tenants
    distintos.
    """
    stmt = select(TenantOrigem).where(
        TenantOrigem.licenciado_id == licenciado_id,
        TenantOrigem.banco_ref == dados.banco_ref,
        TenantOrigem.cod_empresa == dados.cod_empresa,
    )
    tenant = session.scalars(stmt).first()
    if tenant is not None:
        return tenant

    tenant = TenantOrigem(
        licenciado_id=licenciado_id,
        banco_ref=dados.banco_ref,
        cod_empresa=dados.cod_empresa,
        nome_empresa=dados.nome_empresa,
    )
    session.add(tenant)
    try:
        session.commit()
    except IntegrityError:
        # Duas estacoes resolvendo o mesmo tenant pela primeira vez ao mesmo
        # tempo: a UniqueConstraint pega a segunda, que so precisa reler a
        # linha que a primeira acabou de criar.
        session.rollback()
        tenant = session.scalars(stmt).first()
        if tenant is None:
            raise
        return tenant
    session.refresh(tenant)
    return tenant


def tenant_do_licenciado(session: Session, tenant_id: uuid.UUID, licenciado_id: uuid.UUID) -> bool:
    """O tenant existe e pertence ao licenciado?"""
    stmt = select(TenantOrigem.id).where(
        TenantOrigem.id == tenant_id, TenantOrigem.licenciado_id == licenciado_id
    )
    return session.scalars(stmt).first() is not None


# --------------------------------------------------------------------------- #
# Licenciado e chave de estacao
# --------------------------------------------------------------------------- #


def obter_chave_ativa(session: Session, chave_hash: str) -> EstacaoChave | None:
    """Chave ativa, de licenciado ativo, com esse hash — ou None."""
    stmt = (
        select(EstacaoChave)
        .join(Licenciado, EstacaoChave.licenciado_id == Licenciado.id)
        .where(
            EstacaoChave.chave_hash == chave_hash,
            EstacaoChave.ativa.is_(True),
            Licenciado.ativo.is_(True),
        )
    )
    return session.scalars(stmt).first()


def chave_cadastrada(session: Session, chave_hash: str) -> bool:
    """Ha alguma chave com esse hash, ativa ou revogada?"""
    stmt = select(EstacaoChave.id).where(EstacaoChave.chave_hash == chave_hash)
    return session.scalars(stmt).first() is not None


def chave_esta_ativa(session: Session, chave_id: uuid.UUID) -> bool:
    """Consultada no refresh: revogar a chave derruba a estacao em ate 1 access token."""
    stmt = (
        select(EstacaoChave.id)
        .join(Licenciado, EstacaoChave.licenciado_id == Licenciado.id)
        .where(
            EstacaoChave.id == chave_id,
            EstacaoChave.ativa.is_(True),
            Licenciado.ativo.is_(True),
        )
    )
    return session.scalars(stmt).first() is not None


def registrar_uso_chave(session: Session, chave: EstacaoChave) -> None:
    chave.ultimo_uso_em = datetime.datetime.now(tz=datetime.UTC)
    session.commit()


def motorista_esta_ativo(session: Session, motorista_id: uuid.UUID) -> bool:
    """Consultada no refresh do app: motorista desligado perde o acesso."""
    stmt = select(Motorista.id).where(Motorista.id == motorista_id, Motorista.ativo.is_(True))
    return session.scalars(stmt).first() is not None


def obter_licenciado_por_nome(session: Session, nome: str) -> Licenciado | None:
    return session.scalars(select(Licenciado).where(Licenciado.nome == nome)).first()


def listar_licenciados(session: Session) -> list[Licenciado]:
    return list(session.scalars(select(Licenciado).order_by(Licenciado.nome)).all())


def criar_licenciado(session: Session, nome: str) -> Licenciado:
    licenciado = Licenciado(nome=nome)
    session.add(licenciado)
    session.commit()
    session.refresh(licenciado)
    return licenciado


def renomear_licenciado(session: Session, licenciado: Licenciado, nome: str) -> None:
    licenciado.nome = nome
    session.commit()


def criar_chave(
    session: Session, licenciado: Licenciado, descricao: str, chave_hash: str, prefixo: str
) -> EstacaoChave:
    chave = EstacaoChave(
        licenciado_id=licenciado.id, descricao=descricao, chave_hash=chave_hash, prefixo=prefixo
    )
    session.add(chave)
    session.commit()
    session.refresh(chave)
    return chave


def listar_chaves(session: Session, licenciado: Licenciado | None = None) -> list[EstacaoChave]:
    stmt = select(EstacaoChave).options(selectinload(EstacaoChave.licenciado))
    if licenciado is not None:
        stmt = stmt.where(EstacaoChave.licenciado_id == licenciado.id)
    return list(session.scalars(stmt.order_by(EstacaoChave.criado_em)).all())


def revogar_chaves(session: Session, prefixo: str) -> int:
    """Desativa as chaves ativas com esse prefixo. Devolve quantas."""
    chaves = session.scalars(
        select(EstacaoChave).where(EstacaoChave.prefixo == prefixo, EstacaoChave.ativa.is_(True))
    ).all()
    agora = datetime.datetime.now(tz=datetime.UTC)
    for chave in chaves:
        chave.ativa = False
        chave.revogada_em = agora
    session.commit()
    return len(chaves)


# --------------------------------------------------------------------------- #
# Entrega
# --------------------------------------------------------------------------- #


def obter_entrega(session: Session, entrega_id: uuid.UUID) -> Entrega | None:
    """Recupera uma entrega por id."""
    return session.get(Entrega, entrega_id)


def atualizar_status_entrega(
    session: Session,
    entrega: Entrega,
    *,
    status: StatusEntrega,
    latitude: float | None = None,
    longitude: float | None = None,
    observacao: str | None = None,
    origem: OrigemEvento = OrigemEvento.MOBILE,
) -> Entrega:
    """Atualiza o status da entrega e grava o registro de historico."""
    entrega.status = status
    session.add(
        EntregaStatusHist(
            entrega_id=entrega.id,
            status=status,
            latitude=latitude,
            longitude=longitude,
            observacao=observacao,
            origem=origem,
        )
    )
    session.commit()
    session.refresh(entrega)
    return entrega
