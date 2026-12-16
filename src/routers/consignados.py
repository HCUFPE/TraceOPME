"""Router — Consignados (TraceOPME).

Endpoints REST do módulo. Protegidos por padrão (Default-Private Router
Pattern): o token JWT é exigido no APIRouter e o RBAC local é conferido no
controller (exigir_modulo). A regra de cada tela está em
src/controllers/consignados_controller.py.
"""

from typing import Optional  # noqa: F401


from fastapi import APIRouter, Depends, Request

from ..auth.auth import auth_handler
from ..controllers import consignados_controller as controller
from ..helpers.web_helper import Requisicao, executar, obter_requisicao

router = APIRouter(
    prefix="/api/consignados",
    tags=["Consignados"],
    dependencies=[Depends(auth_handler.decode_token)],
)

@router.get("")
async def hub(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: GET /consignados"""
    return await executar(request, req, controller.hub)


@router.get("/pendentes")
async def pendentes(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: GET /consignados/pendentes"""
    return await executar(request, req, controller.pendentes)


@router.post("/vincular")
async def vincular(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: POST /consignados/vincular"""
    return await executar(request, req, controller.vincular, id_unidade=req.campo("id_unidade", ""), id_empenho=req.campo("id_empenho", ""), observacao=req.campo("observacao", ""))


@router.get("/empenhos")
async def lista_empenhos(
    request: Request,
    fornecedor: str = "",
    status: str = "",
    termo: str = "",
    uso: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: GET /consignados/empenhos"""
    return await executar(request, req, controller.lista_empenhos, fornecedor=fornecedor, status=status, termo=termo, uso=uso)


@router.get("/ciclo")
async def ciclo(
    request: Request,
    inicio: str = "",
    fim: str = "",
    fornecedor: str = "",
    etapa: str = "",
    atrasados: str = "",
    com_ocorrencia: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.75 — Consignados: GET /consignados/ciclo"""
    return await executar(request, req, controller.ciclo, inicio=inicio, fim=fim, fornecedor=fornecedor, etapa=etapa, atrasados=atrasados, com_ocorrencia=com_ocorrencia)


@router.get("/ciclo/pdf")
async def pdf_ciclo(
    request: Request,
    inicio: str = "",
    fim: str = "",
    fornecedor: str = "",
    etapa: str = "",
    atrasados: str = "",
    com_ocorrencia: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.75 — Consignados: GET /consignados/ciclo/pdf"""
    return await executar(request, req, controller.pdf_ciclo, inicio=inicio, fim=fim, fornecedor=fornecedor, etapa=etapa, atrasados=atrasados, com_ocorrencia=com_ocorrencia)


@router.post("/ciclo/ocorrencia")
async def registrar_ocorrencia(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.75 — Consignados: POST /consignados/ciclo/ocorrencia"""
    return await executar(request, req, controller.registrar_ocorrencia)


@router.post("/ciclo/ocorrencia/resolver")
async def resolver_ocorrencia(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.75 — Consignados: POST /consignados/ciclo/ocorrencia/resolver"""
    return await executar(request, req, controller.resolver_ocorrencia)


@router.get("/vinculados")
async def vinculados(
    request: Request,
    aba: str = "todos",
    situacao: str = "",
    inicio: str = "",
    fim: str = "",
    fornecedor: str = "",
    termo: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.73 — Consignados: GET /consignados/vinculados"""
    return await executar(request, req, controller.vinculados, aba=aba, situacao=situacao, inicio=inicio, fim=fim, fornecedor=fornecedor, termo=termo)


@router.get("/vinculados/pdf")
async def pdf_vinculados(
    request: Request,
    aba: str = "todos",
    situacao: str = "",
    inicio: str = "",
    fim: str = "",
    fornecedor: str = "",
    termo: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.73 — Consignados: GET /consignados/vinculados/pdf"""
    return await executar(request, req, controller.pdf_vinculados, aba=aba, situacao=situacao, inicio=inicio, fim=fim, fornecedor=fornecedor, termo=termo)


@router.get("/comunicar")
async def comunicar(
    request: Request,
    fornecedor: str = "",
    situacao: str = "a_comunicar",
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.72 — Consignados: GET /consignados/comunicar"""
    return await executar(request, req, controller.comunicar, fornecedor=fornecedor, situacao=situacao)


@router.post("/comunicar/marcar")
async def marcar_comunicado(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.72 — Consignados: POST /consignados/comunicar/marcar"""
    return await executar(request, req, controller.marcar_comunicado)


@router.post("/comunicar/nf")
async def registrar_nf(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """v18.72 — Consignados: POST /consignados/comunicar/nf"""
    return await executar(request, req, controller.registrar_nf)


@router.get("/empenhos/novo")
async def novo_empenho(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: GET /consignados/empenhos/novo"""
    return await executar(request, req, controller.novo_empenho)


@router.post("/empenhos/novo")
async def criar_empenho(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: POST /consignados/empenhos/novo"""
    return await executar(request, req, controller.criar_empenho)


@router.post("/empenhos/importar")
async def importar_empenhos(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """v17 — cadastra empenhos a partir de uma planilha (.xlsx ou .csv)."""
    return await executar(request, req, controller.importar_empenhos)


@router.get("/empenhos/{id_empenho}/pdf")
async def pdf_empenho(
    request: Request,
    id_empenho: str,
    inicio: str = "",
    fim: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """v17 — materiais vinculados ao empenho, em PDF, no período escolhido."""
    return await executar(request, req, controller.pdf_empenho, id_empenho=id_empenho, inicio=inicio, fim=fim)


@router.get("/empenhos/{id_empenho}")
async def detalhe_empenho(
    request: Request,
    id_empenho: str,
    inicio: str = "",
    fim: str = "",
    comunicacao: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: GET /consignados/empenhos/{id_empenho}"""
    return await executar(request, req, controller.detalhe_empenho, id_empenho=id_empenho, inicio=inicio, fim=fim, comunicacao=comunicacao)


@router.get("/empenhos/{id_empenho}/editar")
async def editar_empenho(
    request: Request,
    id_empenho: str,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: GET /consignados/empenhos/{id_empenho}/editar"""
    return await executar(request, req, controller.editar_empenho, id_empenho=id_empenho)


@router.post("/empenhos/{id_empenho}/editar")
async def salvar_empenho(
    request: Request,
    id_empenho: str,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: POST /consignados/empenhos/{id_empenho}/editar"""
    return await executar(request, req, controller.salvar_empenho, id_empenho=id_empenho)


@router.post("/empenhos/{id_empenho}/excluir")
async def excluir_empenho(
    request: Request,
    id_empenho: str,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: POST /consignados/empenhos/{id_empenho}/excluir"""
    return await executar(request, req, controller.excluir_empenho, id_empenho=id_empenho, motivo=req.campo("motivo", ""))


@router.post("/empenhos/{id_empenho}/encerrar")
async def encerrar_empenho(
    request: Request,
    id_empenho: str,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: POST /consignados/empenhos/{id_empenho}/encerrar"""
    return await executar(request, req, controller.encerrar_empenho, id_empenho=id_empenho, motivo=req.campo("motivo", ""))


@router.post("/empenhos/{id_empenho}/reabrir")
async def reabrir_empenho(
    request: Request,
    id_empenho: str,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: POST /consignados/empenhos/{id_empenho}/reabrir"""
    return await executar(request, req, controller.reabrir_empenho, id_empenho=id_empenho, motivo=req.campo("motivo", ""))


@router.post("/vinculo/{id_vinculo}/cancelar")
async def cancelar_vinculo(
    request: Request,
    id_vinculo: str,
    req: Requisicao = Depends(obter_requisicao),
):
    """Consignados: POST /consignados/vinculo/{id_vinculo}/cancelar"""
    return await executar(request, req, controller.cancelar_vinculo, id_vinculo=id_vinculo, motivo=req.campo("motivo", ""))


# ---------------------------------------------------------------- nov/2026: código consignado ↔ AGHU

@router.get("/associacoes")
async def associacoes(
    request: Request,
    termo: str = "",
    editar: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """Associações código consignado ↔ código AGHU."""
    return await executar(request, req, controller.associacoes, termo=termo, editar=editar)


@router.get("/associacoes/consultar")
async def associacao_consultar(
    request: Request,
    codigo: str = "",
    req: Requisicao = Depends(obter_requisicao),
):
    """AGHU associado a um código consignado (JSON)."""
    return await executar(request, req, controller.associacao_consultar, codigo=codigo)


@router.post("/associacoes")
async def associacao_salvar(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """Cria ou atualiza uma associação."""
    return await executar(request, req, controller.associacao_salvar,
                          codigo_consignado=req.campo("codigo_consignado", ""), codigo_aghu=req.campo("codigo_aghu", ""),
                          fornecedor=req.campo("fornecedor", ""), descricao=req.campo("descricao", ""))


@router.post("/associacoes/excluir")
async def associacao_excluir(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """Exclui uma associação (se não estiver em empenho ativo)."""
    return await executar(request, req, controller.associacao_excluir,
                          codigo_consignado=req.campo("codigo_consignado", ""))


@router.post("/associacoes/importar")
async def associacoes_importar(
    request: Request,
    req: Requisicao = Depends(obter_requisicao),
):
    """Importa associações de uma planilha (Código consignado, Código AGHU)."""
    return await executar(request, req, controller.associacoes_importar)
