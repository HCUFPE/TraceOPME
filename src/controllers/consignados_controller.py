"""Controller — Consignados (TraceOPME).

Regras de tela do módulo, portadas de app/routers/consignados.py da versão 17.
Cada função recebe a Requisicao (usuário já autenticado no AD/local e
autorizado no RBAC) e devolve render/redirecionar/JSON. Os endpoints
HTTP ficam em src/routers/consignados.py.
Original:
    Módulo Consignados — saldo de empenho para materiais consignados.
    
    Depois que um material consignado é usado no paciente, o uso precisa ser
    vinculado a um empenho antes de o fornecedor poder cobrar a nota. Este módulo
    controla o saldo (quantas unidades ainda cabem em cada empenho) e recusa o
    vínculo quando o saldo acabar — como um limite de cartão de crédito.
"""

from ..helpers.web_helper import Requisicao as Request, ArquivoEnviado as UploadFile

from ..providers.implementations.opme.services import alertas, empenhos

MODULO = "consignados"


def hub(request: Request):
    from ..helpers.web_helper import render
    from ..helpers.web_helper import exigir_modulo
    exigir_modulo(request, MODULO)
    return render(request, "consignados/hub.html", {
        "pendentes": empenhos.contar_pendentes_de_vinculo(),
        # v18.72: a segunda fila do módulo — usos já vinculados que ainda não
        # foram comunicados ao fornecedor.
        "a_comunicar": empenhos.contar_a_comunicar(),
        # v18.75: quantos estão fora do prazo em alguma etapa do ciclo.
        "atrasados_ciclo": _atrasados_no_ciclo(),
        "ativos": empenhos.listar(status="ativo"),
        "alertas": alertas.abertos_do_modulo(MODULO),
    })


def pendentes(request: Request):
    from ..helpers.web_helper import render
    from ..helpers.web_helper import exigir_modulo
    exigir_modulo(request, MODULO)
    itens = empenhos.itens_pendentes_de_vinculo()
    for item in itens:
        # v18.69: os candidatos vêm pelo CÓDIGO AGHU, não pelo nome do fornecedor.
        # O mesmo fornecedor chega escrito de jeitos diferentes na NF ("Microport
        # Scientific" e "MICROPORT SCIENTIFIC VASCULAR BRASIL LTDA.") e a tela
        # dizia "nenhum empenho com saldo" tendo saldo ao lado.
        item["candidatos"] = empenhos.candidatos_para_unidade(item)
    return render(request, "consignados/pendentes.html", {"itens": itens})


def vincular(request: Request, id_unidade: str = "", id_empenho: str = "",
            observacao: str = ("")):
    from ..helpers.web_helper import avisar
    from ..helpers.web_helper import exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    ok, mensagem = empenhos.vincular(id_unidade, id_empenho, usuario["username"], observacao)
    avisar(request, mensagem, "sucesso" if ok else "erro")
    return redirecionar("/consignados/pendentes")


def _atrasados_no_ciclo() -> int:
    from ..providers.implementations.opme.services import ciclo_consignado
    return ciclo_consignado.painel()["atrasados"]


def lista_empenhos(request: Request, fornecedor: str = "", status: str = "", termo: str = "",
                   uso: str = ""):
    from ..helpers.web_helper import render
    from ..helpers.web_helper import exigir_modulo
    exigir_modulo(request, MODULO)
    return render(request, "consignados/empenhos.html", {
        "empenhos": empenhos.listar(fornecedor=fornecedor, status=status, termo=termo, uso=uso),
        "fornecedor": fornecedor, "status": status, "termo": termo, "uso": uso,
        "parado_dias": empenhos.PARADO_DIAS,
    })


# ---------------------------------------------------------
# Comunicação ao fornecedor (v18.72)
# ---------------------------------------------------------
def comunicar(request: Request, fornecedor: str = "", situacao: str = "a_comunicar"):
    """A fila de trabalho: usos a comunicar, agrupados por fornecedor.

    O agrupamento não é enfeite — é a forma da tarefa. Vai um e-mail por
    fornecedor, com todos os itens dele; por empenho seriam vários e-mails
    para a mesma pessoa.
    """
    from ..helpers.web_helper import render
    from ..helpers.web_helper import exigir_modulo
    exigir_modulo(request, MODULO)
    return render(request, "consignados/comunicar.html", {
        "grupos": empenhos.por_fornecedor(situacao=situacao),
        "situacao": situacao,
        "fornecedor": fornecedor,
        "texto_email": empenhos.texto_para_o_email(fornecedor) if fornecedor else "",
        "total": empenhos.contar_a_comunicar(),
    })


#: v18.73 — as três abas do histórico de vínculos (itens 2, 3 e 5 da lista da
#: Camila). São recortes da mesma consulta; cada aba fixa a situação e o jeito
#: de agrupar. "Comunicar ao fornecedor" continua sendo a fila de trabalho —
#: estas aqui são para consultar e imprimir, e nada sai delas depois de tratado.
ABAS_VINCULADOS = {
    "por-paciente": {"titulo": "Consignados por paciente", "situacao": "",
                     "agrupar": True,
                     "ajuda": "Todos os consignados usados em cada paciente, com o "
                              "empenho que pagou cada peça."},
    "todos": {"titulo": "Todos os vinculados", "situacao": "", "agrupar": False,
              "ajuda": "Tudo o que já foi vinculado a um empenho, comunicado ou não. "
                       "Nada sai desta lista."},
    "com-nf": {"titulo": "Com nota fiscal", "situacao": "nf_recebida", "agrupar": False,
               "ajuda": "Materiais cuja nota fiscal de compra já chegou e foi registrada."},
}


def vinculados(request: Request, aba: str = "todos", situacao: str = "",
               inicio: str = "", fim: str = "", fornecedor: str = "", termo: str = ""):
    from ..helpers.web_helper import render
    from ..helpers.web_helper import exigir_modulo
    exigir_modulo(request, MODULO)
    config = ABAS_VINCULADOS.get(aba) or ABAS_VINCULADOS["todos"]
    # A aba manda na situação, menos quando a pessoa escolhe outra no filtro.
    situacao = texto_simples(situacao) or config["situacao"]
    comum = {"situacao": situacao, "inicio": inicio, "fim": fim,
             "fornecedor": fornecedor, "termo": termo}
    return render(request, "consignados/vinculados.html", {
        "aba": aba if aba in ABAS_VINCULADOS else "todos",
        "titulo": config["titulo"], "ajuda": config["ajuda"],
        "agrupar": config["agrupar"],
        "grupos": empenhos.por_paciente(**comum) if config["agrupar"] else [],
        "itens": [] if config["agrupar"] else empenhos.vinculados(**comum),
        "total": len(empenhos.vinculados(**comum)),
        "fornecedores": empenhos.fornecedores(),
        **comum,
    })


def pdf_vinculados(request: Request, aba: str = "todos", situacao: str = "",
                   inicio: str = "", fim: str = "", fornecedor: str = "", termo: str = ""):
    from fastapi.responses import Response
    from ..helpers.web_helper import exigir_modulo, redirecionar
    exigir_modulo(request, MODULO)
    config = ABAS_VINCULADOS.get(aba) or ABAS_VINCULADOS["todos"]
    conteudo = empenhos.pdf_vinculados(
        situacao=texto_simples(situacao) or config["situacao"], inicio=inicio, fim=fim,
        fornecedor=fornecedor, termo=termo, agrupar_por_paciente=config["agrupar"])
    if not conteudo:
        return redirecionar(f"/consignados/vinculados?aba={aba}")
    nome = f"consignados_{aba}.pdf"
    return Response(conteudo, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


# ---------------------------------------------------------
# O ciclo do consignado (v18.75)
# ---------------------------------------------------------
def ciclo(request: Request, inicio: str = "", fim: str = "", fornecedor: str = "",
          etapa: str = "", atrasados: str = "", com_ocorrencia: str = ""):
    """Painel do ciclo: uso → comunicação → nota fiscal, com os tempos.

    Camila (13/12/2026): "acompanhamento até por tempo dessas etapas entre uso
    e comunicação, comunicação até receber a nota fiscal e o tempo completo
    desse processo (...) dá um relatório de forma fácil dessas pendências."
    """
    from ..helpers.web_helper import render
    from ..helpers.web_helper import exigir_modulo
    from ..providers.implementations.opme.services import ciclo_consignado
    exigir_modulo(request, MODULO)
    dados = ciclo_consignado.painel(
        inicio=inicio, fim=fim, fornecedor=fornecedor, etapa=etapa,
        so_atrasados=texto_simples(atrasados) == "1",
        so_com_ocorrencia=texto_simples(com_ocorrencia) == "1")
    dados["fornecedores"] = empenhos.fornecedores()
    return render(request, "consignados/ciclo.html", dados)


def pdf_ciclo(request: Request, inicio: str = "", fim: str = "", fornecedor: str = "",
              etapa: str = "", atrasados: str = "", com_ocorrencia: str = ""):
    from fastapi.responses import Response
    from ..helpers.web_helper import exigir_modulo, redirecionar
    from ..providers.implementations.opme.services import ciclo_consignado
    exigir_modulo(request, MODULO)
    conteudo = ciclo_consignado.pdf_pendencias(
        inicio=inicio, fim=fim, fornecedor=fornecedor, etapa=etapa,
        so_atrasados=texto_simples(atrasados) == "1",
        so_com_ocorrencia=texto_simples(com_ocorrencia) == "1")
    if not conteudo:
        return redirecionar("/consignados/ciclo")
    return Response(conteudo, media_type="application/pdf",
                    headers={"Content-Disposition":
                             'attachment; filename="consignados_pendencias.pdf"'})


async def registrar_ocorrencia(request: Request):
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    from ..providers.implementations.opme.services import ciclo_consignado
    usuario = exigir_modulo(request, MODULO)
    form = await request.form()
    ok, mensagem = ciclo_consignado.registrar_ocorrencia(
        texto_simples(form.get("id_vinculo")), texto_simples(form.get("tipo")),
        texto_simples(form.get("descricao")), usuario["username"])
    avisar(request, mensagem, "sucesso" if ok else "erro")
    return redirecionar(texto_simples(form.get("voltar")) or "/consignados/ciclo")


async def resolver_ocorrencia(request: Request):
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    from ..providers.implementations.opme.services import ciclo_consignado
    usuario = exigir_modulo(request, MODULO)
    form = await request.form()
    ok, mensagem = ciclo_consignado.resolver_ocorrencia(
        texto_simples(form.get("id_ocorrencia")), texto_simples(form.get("resolucao")),
        usuario["username"])
    avisar(request, mensagem, "sucesso" if ok else "erro")
    return redirecionar(texto_simples(form.get("voltar")) or "/consignados/ciclo")


async def marcar_comunicado(request: Request):
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    form = await request.form()
    ids = form.getlist("id_vinculo")
    desmarcar = texto_simples(form.get("desmarcar")) == "1"
    ok, mensagem = empenhos.marcar_comunicado(
        ids, usuario["username"], texto_simples(form.get("observacao")),
        comunicado=not desmarcar)
    avisar(request, mensagem, "sucesso" if ok else "erro")
    destino = texto_simples(form.get("voltar")) or "/consignados/comunicar"
    return redirecionar(destino)


async def registrar_nf(request: Request):
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    form = await request.form()
    ok, mensagem = empenhos.registrar_nf(
        form.getlist("id_vinculo"), texto_simples(form.get("nf_numero")), usuario["username"])
    avisar(request, mensagem, "sucesso" if ok else "erro")
    destino = texto_simples(form.get("voltar")) or "/consignados/comunicar"
    return redirecionar(destino)


def texto_simples(valor) -> str:
    return (valor or "").strip() if isinstance(valor, str) else ""


def novo_empenho(request: Request):
    from ..helpers.web_helper import render
    from ..helpers.web_helper import exigir_modulo
    exigir_modulo(request, MODULO)
    return render(request, "consignados/empenho_novo.html", {})


async def criar_empenho(request: Request):
    from ..helpers.web_helper import avisar
    from ..helpers.web_helper import exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    form = await request.form()
    formulario = dict(form)
    # nov/2026: linhas "código consignado | AGHU" da tabela do formulário.
    formulario["pares"] = list(zip(form.getlist("consignado"), form.getlist("aghu")))
    ok, resultado = empenhos.cadastrar(formulario, usuario["username"])
    if not ok:
        avisar(request, resultado, "erro")
        return redirecionar("/consignados/empenhos/novo")
    avisar(request, "Empenho cadastrado.", "sucesso")
    return redirecionar(f"/consignados/empenhos/{resultado}")


def editar_empenho(request: Request, id_empenho: str):
    """v18.68 — tela de correção do empenho."""
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar, render
    exigir_modulo(request, MODULO)
    empenho = empenhos.buscar(id_empenho)
    if not empenho:
        avisar(request, "Empenho não encontrado.", "erro")
        return redirecionar("/consignados/empenhos")
    return render(request, "consignados/empenho_novo.html",
                  {"empenho": empenho, "editando": True})


async def salvar_empenho(request: Request, id_empenho: str):
    """v18.68 — grava a correção."""
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    form = await request.form()
    ok, mensagem = empenhos.editar(id_empenho, dict(form), usuario["username"])
    avisar(request, mensagem, "sucesso" if ok else "erro")
    return redirecionar(f"/consignados/empenhos/{id_empenho}"
                        if ok else f"/consignados/empenhos/{id_empenho}/editar")


def excluir_empenho(request: Request, id_empenho: str, motivo: str = ("")):
    """v18.68 — apaga o empenho duplicado; recusa se já houve consumo."""
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    ok, mensagem = empenhos.excluir(id_empenho, usuario["username"], motivo)
    avisar(request, mensagem, "sucesso" if ok else "erro")
    return redirecionar("/consignados/empenhos" if ok
                        else f"/consignados/empenhos/{id_empenho}")


async def importar_empenhos(request: Request):
    """v17 — cadastra empenhos a partir de uma planilha (.xlsx ou .csv)."""
    from ..helpers.web_helper import avisar, render
    from ..helpers.web_helper import exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    formulario = await request.form()
    arquivo = formulario.get("arquivo")
    if not arquivo or not getattr(arquivo, "filename", ""):
        avisar(request, "Escolha a planilha.", "erro")
        return redirecionar("/consignados/empenhos/novo")
    conteudo = await arquivo.read()
    ok, mensagem, resultado = empenhos.importar_planilha(conteudo, arquivo.filename, usuario["username"])
    avisar(request, mensagem, "sucesso" if ok and not resultado.get("erros") else "erro")
    if not ok:
        return redirecionar("/consignados/empenhos/novo")
    return render(request, "consignados/empenho_novo.html", {"resultado_importacao": resultado})


def pdf_empenho(request: Request, id_empenho: str, inicio: str = "", fim: str = ""):
    """v17 — materiais vinculados ao empenho, em PDF, no período escolhido."""
    from fastapi.responses import Response
    from ..helpers.web_helper import exigir_modulo, redirecionar
    exigir_modulo(request, MODULO)
    conteudo = empenhos.pdf_vinculos(id_empenho, inicio, fim)
    if conteudo is None:
        return redirecionar("/consignados/empenhos")
    nome = f"empenho_{id_empenho}_{inicio or 'inicio'}_{fim or 'hoje'}.pdf".replace("/", "-")
    return Response(conteudo, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="{nome}"'})


def detalhe_empenho(request: Request, id_empenho: str, inicio: str = "", fim: str = "",
                    comunicacao: str = ""):
    from ..helpers.web_helper import render
    from ..helpers.web_helper import exigir_modulo, redirecionar
    exigir_modulo(request, MODULO)
    empenho = empenhos.buscar(id_empenho)
    if not empenho:
        return redirecionar("/consignados/empenhos")
    return render(request, "consignados/empenho.html", {
        "empenho": empenho,
        "vinculos": empenhos.vinculos_do_empenho(id_empenho, inicio=inicio, fim=fim,
                                                 comunicacao=comunicacao),
        "inicio": inicio, "fim": fim, "comunicacao": comunicacao,
    })


def encerrar_empenho(request: Request, id_empenho: str, motivo: str = ("")):
    from ..helpers.web_helper import avisar
    from ..helpers.web_helper import exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    ok, mensagem = empenhos.encerrar(id_empenho, usuario["username"], motivo)
    avisar(request, mensagem, "sucesso" if ok else "erro")
    return redirecionar(f"/consignados/empenhos/{id_empenho}")


def reabrir_empenho(request: Request, id_empenho: str, motivo: str = ("")):
    from ..helpers.web_helper import avisar
    from ..helpers.web_helper import exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    ok, mensagem = empenhos.reabrir(id_empenho, usuario["username"], motivo)
    avisar(request, mensagem, "sucesso" if ok else "erro")
    return redirecionar(f"/consignados/empenhos/{id_empenho}")


def cancelar_vinculo(request: Request, id_vinculo: str, motivo: str = ("")):
    from ..helpers.web_helper import avisar
    from ..helpers.web_helper import exigir_modulo, redirecionar
    usuario = exigir_modulo(request, MODULO)
    vinculo = empenhos.buscar_vinculo(id_vinculo)
    ok, mensagem = empenhos.cancelar_vinculo(id_vinculo, usuario["username"], motivo)
    avisar(request, mensagem, "sucesso" if ok else "erro")
    destino = f"/consignados/empenhos/{vinculo['id_empenho']}" if vinculo else "/consignados/empenhos"
    return redirecionar(destino)


# ---------------------------------------------------------
# nov/2026 — associação código consignado ↔ AGHU
# ---------------------------------------------------------

def associacoes(request: Request, termo: str = "", editar: str = ""):
    from ..helpers.web_helper import exigir_modulo, render
    from ..providers.implementations.opme.services import consignado_aghu
    exigir_modulo(request, MODULO)
    return render(request, "consignados/associacoes.html", {
        "associacoes": consignado_aghu.listar(termo), "termo": termo,
        "editando": consignado_aghu.buscar(editar) if editar else None})


def associacao_salvar(request: Request, codigo_consignado: str = "", codigo_aghu: str = "",
                      fornecedor: str = "", descricao: str = ""):
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    from ..providers.implementations.opme.services import consignado_aghu
    usuario = exigir_modulo(request, MODULO)
    ok, msg = consignado_aghu.salvar(codigo_consignado, codigo_aghu, usuario["username"], fornecedor, descricao)
    avisar(request, msg, "sucesso" if ok else "erro")
    return redirecionar("/consignados/associacoes")


def associacao_excluir(request: Request, codigo_consignado: str = ""):
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    from ..providers.implementations.opme.services import consignado_aghu
    usuario = exigir_modulo(request, MODULO)
    ok, msg = consignado_aghu.excluir(codigo_consignado, usuario["username"])
    avisar(request, msg, "sucesso" if ok else "erro")
    return redirecionar("/consignados/associacoes")


async def associacoes_importar(request: Request):
    from ..helpers.web_helper import avisar, exigir_modulo, redirecionar
    from ..providers.implementations.opme.services import consignado_aghu
    usuario = exigir_modulo(request, MODULO)
    form = await request.form()
    arquivo = form.get("arquivo")
    if not arquivo or not getattr(arquivo, "filename", ""):
        avisar(request, "Escolha a planilha.", "erro")
        return redirecionar("/consignados/associacoes")
    ok, msg, resultado = consignado_aghu.importar_planilha(await arquivo.read(), arquivo.filename, usuario["username"])
    if resultado.get("erros"):
        msg += " " + "; ".join(f"linha {e['linha']}: {e['mensagem']}" for e in resultado["erros"][:5])
    avisar(request, msg, "sucesso" if ok and not resultado.get("erros") else "erro")
    return redirecionar("/consignados/associacoes")


def associacao_consultar(request: Request, codigo: str = ""):
    """JSON para o formulário do empenho: o AGHU associado ao código consignado."""
    from fastapi.responses import JSONResponse
    from ..helpers.web_helper import exigir_modulo
    from ..providers.implementations.opme.services import consignado_aghu
    exigir_modulo(request, MODULO)
    linha = consignado_aghu.buscar(codigo)
    if not linha:
        return JSONResponse({"ok": False, "codigo": consignado_aghu.normalizar(codigo)})
    return JSONResponse({"ok": True, "codigo": linha["codigo_consignado"], "codigo_aghu": linha["codigo_aghu"],
                         "descricao": linha["descritivo_hospital"] or linha["descricao"] or "",
                         "fornecedor": linha["fornecedor"] or ""})
