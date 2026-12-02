"""PARQUEADO — Fases 4/5/6 (geocode, otimizacao, rota do motorista).

NAO registrado em main.py. Movido de ``desktop/src/app/domain/rota.py`` na Fase 0.
Nao e duplicata de ``rotas.py`` (que ja roda e e testado): os endpoints aqui sao
``POST /rotas/otimizar``, ``POST /rotas/salvar`` e ``GET /rotas/motorista/{id}``.

Pendencias antes de ativar:

* ``app.infrastructure.database.get_db`` nao existe — usar
  ``app.infrastructure.db.base.get_session``.
* ``EntregaStatusUpdateRequest`` nao esta definido em ``schemas_otimizacao``.
* ``PATCH /rotas/entregas/{id}/status`` duplica o ``PATCH /entregas/{id}/status``
  ja implementado em ``entregas.py`` — descartar um dos dois.
* SQL cru referencia colunas inexistentes no schema atual (``rota.transportador_nome``,
  ``entrega.severidade``, ``entrega.latitude``/``longitude`` — o schema usa
  ``entrega.ponto`` geography). Migrar para os models ORM de
  ``app.infrastructure.db.models``.
* Sem controle de perfil: os demais routers usam ``exigir_perfil`` de ``deps.py``.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.domain.geocoding import GeocodingService
from app.domain.router_service import OSRMService
from app.infrastructure.database import get_db
from app.presentation.schemas_otimizacao import (
    EntregaOtimizacaoRequest,
    EntregaOtimizadaResponse,
    EntregaStatusUpdateRequest,
    RotaOtimizadaResponse,
    RotaPersistRequest,
)

router = APIRouter(prefix="/rotas", tags=["Otimização"])

SessionDep = Annotated[Session, Depends(get_db)]


@router.post("/otimizar", response_model=RotaOtimizadaResponse)
async def otimizar_rota(
    request: list[EntregaOtimizacaoRequest],
    db: SessionDep,
):
    """
    Endpoint principal da Fase 4:
    1. Geocodifica cada endereço (via Cache ou Nominatim).
    2. Filtra pontos válidos e envia para o OSRM.
    3. Retorna a lista reordenada com coordenadas.
    """
    geo_service = GeocodingService(db)
    osrm_service = OSRMService()  # Em prod, passar a URL do config

    # 1. Geocodificação em massa
    resultados_geo = []
    pontos_validos = []  # Lista para o OSRM

    for idx, item in enumerate(request):
        lat, lon, acc = await geo_service.buscar_coordenadas(item.endereco_completo, item.cep)

        info = {
            "id_referencia": item.id_referencia,
            "latitude": lat,
            "longitude": lon,
            "geo_confianca": acc,
            "geocodificado": lat is not None,
            "original_idx": idx,
            "sequencia": idx + 1,  # Default caso falhe a otimização
        }
        resultados_geo.append(info)

        if lat and lon:
            pontos_validos.append({"lat": lat, "lon": lon, "geo_idx": len(resultados_geo) - 1})

    # 2. Otimização de Sequência (OSRM Trip)
    # Só otimizamos se houver 2 ou mais pontos válidos
    if len(pontos_validos) >= 2:
        coords_osrm = [{"lat": p["lat"], "lon": p["lon"]} for p in pontos_validos]
        nova_ordem_indices = await osrm_service.otimizar_sequencia(coords_osrm)

        # OSRM retorna a ordem dos pontos que enviamos.
        # Mapeamos de volta para os resultados_geo usando o 'geo_idx'
        for i, order_idx in enumerate(nova_ordem_indices):
            geo_idx = pontos_validos[order_idx]["geo_idx"]
            resultados_geo[geo_idx]["sequencia"] = i + 1

    # 3. Preparar Resposta
    # Ordenamos a lista final pelo campo sequencia para facilitar o consumo no Desktop/Mobile
    entregas_ordenadas = sorted(resultados_geo, key=lambda x: x["sequencia"])

    # Converter para o Schema de resposta (removendo campos internos como original_idx)
    response_items = [
        EntregaOtimizadaResponse(
            id_referencia=r["id_referencia"],
            latitude=r["latitude"],
            longitude=r["longitude"],
            sequencia=r["sequencia"],
            geo_confianca=r["geo_confianca"],
            geocodificado=r["geocodificado"],
        )
        for r in entregas_ordenadas
    ]

    return RotaOtimizadaResponse(entregas=response_items)


@router.post("/salvar")
async def salvar_rota(request: RotaPersistRequest, db: SessionDep):
    """
    Persiste a rota final e suas entregas ordenadas no Banco Central (Fase 5).
    Muda o status para 'ROTA_GERADA'.
    """
    try:
        # Inserção da Rota principal
        rota_query = text("""
            INSERT INTO rota
                (id, placa_veiculo, transportador_nome, status,
                 distancia_total_m, tempo_estimado_s, criado_em)
            VALUES
                (gen_random_uuid(), :placa, :transportador, 'ROTA_GERADA',
                 :distancia, :tempo, now())
            RETURNING id
        """)
        rota_id = db.execute(
            rota_query,
            {
                "placa": request.placa_veiculo,
                "transportador": request.transportador_nome,
                "distancia": request.distancia_total_m,
                "tempo": request.tempo_estimado_s,
            },
        ).scalar()

        # Inserção das Entregas associadas
        entrega_query = text("""
            INSERT INTO entrega
                (id, rota_id, sequencia, cod_carga, cod_empresa, numero_nota,
                 num_pedido, cliente_nome, cep, endereco, numero_end, bairro,
                 cidade, uf, peso_bruto, valor_nota, latitude, longitude,
                 geo_accuracy, status, criado_em)
            VALUES
                (gen_random_uuid(), :rota_id, :sequencia, :cod_carga, :cod_empresa,
                 :numero_nota, :num_pedido, :cliente_nome, :cep, :endereco,
                 :numero_end, :bairro, :cidade, :uf, :peso, :valor, :lat, :lon,
                 :acc, 'PENDENTE', now())
        """)
        for e in request.entregas:
            db.execute(
                entrega_query,
                {
                    **e.model_dump(),
                    "rota_id": rota_id,
                    "acc": e.geo_confianca,
                    "peso": e.peso_bruto,
                    "valor": e.valor_nota,
                    "lat": e.latitude,
                    "lon": e.longitude,
                },
            )

        db.commit()
        return {"status": "sucesso", "rota_id": str(rota_id)}
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Erro ao salvar rota: {exc}") from exc


@router.get("/motorista/{motorista_id}")
async def obter_rota_motorista(motorista_id: str, db: SessionDep):
    """Retorna a rota ativa gerada e atribuída ao motorista para execução no Mobile."""
    query = text("""
        SELECT id, placa_veiculo, transportador_nome, status, distancia_total_m, tempo_estimado_s
        FROM rota
        WHERE motorista_id = :motorista_id AND status IN ('ROTA_GERADA', 'EM_ANDAMENTO')
        ORDER BY criado_em DESC LIMIT 1
    """)
    rota = db.execute(query, {"motorista_id": motorista_id}).fetchone()
    if not rota:
        raise HTTPException(
            status_code=404, detail="Nenhuma rota ativa encontrada para este motorista."
        )

    entregas_query = text("""
        SELECT id, severidade, sequencia, numero_nota, num_pedido, cliente_nome,
               cep, endereco, numero_end, bairro, cidade, uf, peso_bruto,
               valor_nota, latitude, longitude, status
        FROM entrega
        WHERE rota_id = :rota_id
        ORDER BY sequencia ASC
    """)
    entregas = db.execute(entregas_query, {"rota_id": rota.id}).fetchall()

    return {
        "id": str(rota.id),
        "placa_veiculo": rota.placa_veiculo,
        "status": rota.status,
        "distancia_total_m": rota.distancia_total_m,
        "tempo_estimado_s": rota.tempo_estimado_s,
        "entregas": [dict(e._mapping) for e in entregas],
    }


@router.patch("/entregas/{entrega_id}/status")
async def atualizar_status_entrega(
    entrega_id: str, request: EntregaStatusUpdateRequest, db: SessionDep
):
    """Atualiza o estado de uma entrega e gera o histórico com coordenadas GPS."""
    try:
        update_query = text("""
            UPDATE entrega 
            SET status = :status, atualizado_em = now()
            WHERE id = :entrega_id
            RETURNING rota_id
        """)
        rota_id = db.execute(
            update_query, {"status": request.status, "entrega_id": entrega_id}
        ).scalar()
        if not rota_id:
            raise HTTPException(status_code=404, detail="Entrega não encontrada.")

        hist_query = text("""
            INSERT INTO entrega_status_hist
                (entrega_id, status, latitude, longitude, ocorrido_em, origem, observacao)
            VALUES (:entrega_id, :status, :lat, :lon, now(), 'mobile', :obs)
        """)
        db.execute(
            hist_query,
            {
                "entrega_id": entrega_id,
                "status": request.status,
                "lat": request.latitude,
                "lon": request.longitude,
                "obs": request.observacao,
            },
        )

        db.commit()
        return {"status": "sucesso", "entrega_id": entrega_id, "novo_status": request.status}
    except Exception as exc:
        db.rollback()
        if isinstance(exc, HTTPException):
            raise exc
        raise HTTPException(status_code=500, detail=f"Erro ao atualizar status: {exc}") from exc
