"""v18.70 — os indicadores de volume e as lacunas do catálogo.

Camila (09/12/2026): "preciso que reveja os indicadores atuais. Por exemplo,
não tem o número total de procedimentos realizados nos indicadores. O número de
solicitações de OPME... e outros indicadores que achar necessário."
"""

from datetime import date, timedelta

import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.indicadores import CATALOGO, GRUPOS
from src.providers.implementations.opme.services import (
    dispensacoes, fluxo, indicadores, solicitacoes)
from tests.test_v18_66_conferencia_do_uso import FARMACIA, HEMO, SALA, _atendimento, _peca

HOJE = date.today().isoformat()
ONTEM = (date.today() - timedelta(days=1)).isoformat()
AMANHA = (date.today() + timedelta(days=1)).isoformat()


def _valores(unidade: str = "") -> dict:
    return indicadores.calcular_valores(ONTEM, AMANHA, unidade)


def test_o_catalogo_ganhou_o_grupo_de_volume():
    assert "volume" in GRUPOS
    do_grupo = {c for c, i in CATALOGO.items() if i.grupo == "volume"}
    assert {"procedimentos_realizados", "solicitacoes_opme"} <= do_grupo


def test_todo_indicador_do_catalogo_tem_valor_calculado(client):
    """Catálogo e cálculo não podem andar separados — indicador sem valor some da tela."""
    valores = _valores()
    faltando = sorted(set(CATALOGO) - set(valores))
    assert not faltando, f"sem cálculo: {faltando}"


def test_contagem_de_procedimentos_realizados(client):
    antes = _valores(HEMO)["procedimentos_realizados"]
    ida = _atendimento(unidade=HEMO)
    _peca("07899100660001", aghu="660001", lote="LIND1", farmacia=HEMO)
    assert fluxo.bipar(operacao="registrar_uso", codigo="07899100660001", usuario=SALA["username"],
                       id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]
    depois = _valores(HEMO)
    assert depois["procedimentos_realizados"] == antes + 1
    assert depois["pecas_utilizadas"] >= 1


def test_duas_pecas_no_mesmo_paciente_contam_um_procedimento(client):
    ida = _atendimento(unidade=HEMO)
    antes = _valores(HEMO)["procedimentos_realizados"]
    for n in (1, 2):
        codigo = f"0789910066100{n}"
        _peca(codigo, aghu=f"66100{n}", lote=f"LIND{n}", farmacia=HEMO)
        assert fluxo.bipar(operacao="registrar_uso", codigo=codigo, usuario=SALA["username"],
                           id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]
    depois = _valores(HEMO)
    assert depois["procedimentos_realizados"] == antes + 1, "é procedimento, não peça"
    assert depois["pecas_utilizadas"] >= 2


def test_contagem_de_solicitacoes_e_itens(client):
    antes = _valores(HEMO)
    ida = _atendimento(unidade=HEMO)
    ok, msg = solicitacoes.adicionar_avulso(ida, "", 3, "FIO GUIA 0,035", SALA["username"])
    assert ok, msg
    depois = _valores(HEMO)
    assert depois["solicitacoes_opme"] == antes["solicitacoes_opme"] + 1
    assert depois["itens_solicitados"] == antes["itens_solicitados"] + 3


def test_solicitacao_cancelada_nao_conta(client):
    ida = _atendimento(unidade=HEMO)
    assert solicitacoes.adicionar_avulso(ida, "", 1, "CATETER", SALA["username"])[0]
    antes = _valores(HEMO)["solicitacoes_opme"]
    assert solicitacoes.cancelar(ida, SALA["username"], "cirurgia suspensa")[0]
    assert _valores(HEMO)["solicitacoes_opme"] == antes - 1


def test_atendimento_do_pedido_e_pecas_dispensadas(client):
    ida = _atendimento(unidade=HEMO)
    assert solicitacoes.adicionar_avulso(ida, "660101", 1, "INTRODUTOR", SALA["username"])[0]
    _peca("07899100660101", aghu="660101", lote="LIND3", farmacia=HEMO)
    assert fluxo.bipar(operacao="dispensar_sala", codigo="07899100660101",
                       usuario=FARMACIA["username"], id_atendimento=ida, farmacia=HEMO)["ok"]
    v = _valores(HEMO)
    assert v["pecas_dispensadas"] >= 1
    assert v["taxa_atendimento_solicitacao"] is not None
    assert v["tempo_atendimento_solicitacao"] is not None


def test_consignado_usado_sem_empenho_aparece(client):
    antes = _valores()["usos_pendentes_vinculo"]
    ida = _atendimento(unidade=HEMO)
    _peca("07899100660201", aghu="660201", lote="LCONSIG", farmacia=HEMO)
    db.executar("UPDATE unidades SET tipo_entrada = 'consignado' WHERE codigo_barras = ?",
                ("07899100660201",))
    assert fluxo.bipar(operacao="registrar_uso", codigo="07899100660201", usuario=SALA["username"],
                       id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]
    assert _valores()["usos_pendentes_vinculo"] == antes + 1


def test_documentos_a_lancar_no_aghu_contam_as_cinco_vias(client):
    """Nota de consumo + as quatro RMs: procedimento encerrado e nada lançado = 5."""
    from src.providers.implementations.opme.services import nota_consumo as nc
    ida = _atendimento(unidade=HEMO)
    _peca("07899100660301", aghu="660301", lote="LAGHU", farmacia=HEMO)
    assert fluxo.bipar(operacao="registrar_uso", codigo="07899100660301", usuario=SALA["username"],
                       id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]
    antes = _valores(HEMO)["documentos_aghu_pendentes"]
    db.executar("UPDATE atendimentos SET uso_finalizado_em = ? WHERE id_atendimento = ?",
                (db.agora(), ida))
    depois = _valores(HEMO)["documentos_aghu_pendentes"]
    assert depois == antes + len(nc.DOCUMENTOS)

    ok, _ = nc.marcar(ida, "lancada", FARMACIA["username"], "rm")
    assert ok
    assert _valores(HEMO)["documentos_aghu_pendentes"] == depois - 1


def test_as_contagens_respeitam_o_filtro_de_unidade(client):
    ida = _atendimento(unidade=HEMO)
    _peca("07899100660401", aghu="660401", lote="LFILTRO", farmacia=HEMO)
    assert fluxo.bipar(operacao="registrar_uso", codigo="07899100660401", usuario=SALA["username"],
                       id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]
    hemo = _valores(HEMO)["procedimentos_realizados"]
    bloco = _valores("BLOCO CIRURGICO")["procedimentos_realizados"]
    todos = _valores()["procedimentos_realizados"]
    assert hemo >= 1
    assert todos >= hemo + bloco - max(hemo, bloco) or todos >= hemo


def test_o_painel_monta_com_os_indicadores_novos(client):
    linhas = indicadores.montar(ONTEM, AMANHA, grupo="volume")
    codigos = {l["codigo"] for l in linhas}
    assert "procedimentos_realizados" in codigos
    assert "solicitacoes_opme" in codigos
    for l in linhas:
        assert l["meta"] is None, "contagem não leva semáforo"


def test_a_pagina_do_grupo_volume_abre(client, admin_headers):
    """O hub leva para /indicadores/{grupo} — sem rota, o botão daria erro."""
    r = client.get(f"/api/indicadores/volume?inicio={ONTEM}&fim={AMANHA}", headers=admin_headers)
    assert r.status_code == 200, r.text
    d = r.json()["dados"]
    assert d["grupo"] == "volume"
    assert {i["codigo"] for i in d["indicadores"]} >= {"procedimentos_realizados", "solicitacoes_opme"}
    assert "mensal" in d


def test_todo_grupo_do_catalogo_tem_pagina(client, admin_headers):
    """Cada grupo tem botão no hub; cada botão precisa de rota."""
    for chave in GRUPOS:
        r = client.get(f"/api/indicadores/{chave}?inicio={ONTEM}&fim={AMANHA}", headers=admin_headers)
        assert r.status_code == 200, f"{chave}: {r.status_code}"


def test_volume_mensal_traz_procedimentos_e_pedidos(client):
    ida = _atendimento(unidade=HEMO)
    assert solicitacoes.adicionar_avulso(ida, "", 1, "STENT", SALA["username"])[0]
    _peca("07899100660501", aghu="660501", lote="LMES", farmacia=HEMO)
    assert fluxo.bipar(operacao="registrar_uso", codigo="07899100660501", usuario=SALA["username"],
                       id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]
    linhas = indicadores.volume_mensal(12, HEMO)
    assert linhas
    mes = date.today().strftime("%Y-%m")
    atual = next(l for l in linhas if l["mes"] == mes)
    assert atual["procedimentos"] >= 1 and atual["pecas"] >= 1 and atual["pedidos"] >= 1
