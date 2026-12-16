"""v18.67 — quatro RMs, uma por natureza de material.

Camila (08/12/2026): "tem que ser RMs diferentes: uma para OPME, uma para
consignado, uma para medicamento e uma para material hospitalar. Considere a
lista de MEDICAMENTOS em Caixa padrão vascular da Hemodinâmica na caixa de
anestesia."
"""

import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import caixa_padrao, nota_consumo as nc
from tests.test_v18_66_conferencia_do_uso import FARMACIA, HEMO, SALA, _atendimento, _peca


def _usar(codigo: str, aghu: str, lote: str, ida: str, consignado: bool = False) -> None:
    from src.providers.implementations.opme.services import fluxo
    _peca(codigo, aghu=aghu, lote=lote, farmacia=HEMO)
    if consignado:
        db.executar("UPDATE unidades SET tipo_entrada = 'consignado' WHERE codigo_barras = ?", (codigo,))
    assert fluxo.bipar(operacao="registrar_uso", codigo=codigo, usuario=SALA["username"],
                       id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]


def test_as_quatro_rms_estao_declaradas():
    assert nc.TIPOS_RM == ("rm", "consignado", "medicamento", "caixa")
    nomes = [nc.DOCUMENTOS[t]["nome"] for t in nc.TIPOS_RM]
    assert nomes == ["RM de OPME", "RM de consignado", "RM de medicamento",
                     "RM de material hospitalar"]
    # cada uma com a sua coluna no banco: nenhuma situação em cima da outra
    prefixos = {nc.DOCUMENTOS[t]["prefixo"] for t in nc.TIPOS_RM}
    assert len(prefixos) == 4


def test_opme_e_consignado_vao_em_rms_separadas(client):
    ida = _atendimento(unidade=HEMO)
    _usar("07899100770101", "770101", "LOPME", ida)
    _usar("07899100770102", "770102", "LCONS", ida, consignado=True)

    opme = {i["codigo"] for i in nc.itens_do_documento(ida, "rm")}
    consig = {i["codigo"] for i in nc.itens_do_documento(ida, "consignado")}
    assert opme == {"770101"}
    assert consig == {"770102"}
    assert not (opme & consig)


def test_medicamento_e_material_hospitalar_vao_em_rms_separadas(client):
    ida = _atendimento(unidade=HEMO)
    caixa_padrao.carga_inicial("teste")
    # v18.68: material e medicamento vivem em caixas diferentes
    vascular = next(c for c in caixa_padrao.caixas() if "vascular" in c["nome"].lower())
    medicacoes = next(c for c in caixa_padrao.caixas() if c["nome"].startswith("Medicações"))
    um_medic = next(i for i in caixa_padrao.itens(medicacoes["id_caixa"]) if i["grupo"] == "Medicamento")
    um_mat = next(i for i in caixa_padrao.itens(vascular["id_caixa"]) if i["grupo"] == "Material")
    ok, msg = caixa_padrao.salvar_consumo(
        ida, {um_medic["id_item"]: 2, um_mat["id_item"]: 3}, FARMACIA["username"])
    assert ok, msg

    medic = {i["codigo"]: i["quantidade"] for i in nc.itens_do_documento(ida, "medicamento")}
    mat = {i["codigo"]: i["quantidade"] for i in nc.itens_do_documento(ida, "caixa")}
    assert medic == {um_medic["codigo_aghu"]: 2}
    assert mat == {um_mat["codigo_aghu"]: 3}


def test_medicamento_da_caixa_vascular_soma_com_o_da_anestesia(client):
    """Mesmo código nas duas caixas = UMA linha na RM, com a soma.

    O AGHU recusa linha repetida, e a ÁGUA DESTILADA (88) está nas duas listas.
    """
    ida = _atendimento(unidade=HEMO)
    caixa_padrao.carga_inicial("teste")
    # a ÁGUA DESTILADA (88) está na caixa vascular E na de anestesia
    quantidades = {i["id_item"]: 4
                   for c in caixa_padrao.caixas()
                   for i in caixa_padrao.itens(c["id_caixa"]) if i["codigo_aghu"] == "88"}
    assert len(quantidades) >= 2, "a ÁGUA DESTILADA tem de estar em mais de uma caixa"
    esperado = 4 * len(quantidades)
    ok, msg = caixa_padrao.salvar_consumo(ida, quantidades, FARMACIA["username"])
    assert ok, msg

    linhas = [i for i in nc.itens_do_documento(ida, "medicamento") if i["codigo"] == "88"]
    assert len(linhas) == 1, "o AGHU recusaria a linha repetida"
    assert linhas[0]["quantidade"] == esperado
    assert not [i for i in nc.itens_do_documento(ida, "caixa") if i["codigo"] == "88"]


def test_a_tela_mostra_uma_situacao_por_rm(client):
    ida = _atendimento(unidade=HEMO)
    _usar("07899100770201", "770201", "LTELA", ida)
    at = nc.atendimento(ida)
    linhas = nc.prontuarios_com_uso(at["data_procedimento"], HEMO)
    linha = next(l for l in linhas if l["id_atendimento"] == ida)
    assert [r["tipo"] for r in linha["rms"]] == list(nc.TIPOS_RM)
    assert all(r["status"] == "" for r in linha["rms"]), "nenhuma lançada ainda"


def test_lancar_uma_rm_nao_marca_as_outras(client):
    ida = _atendimento(unidade=HEMO)
    _usar("07899100770301", "770301", "LMARCA", ida)
    ok, _msg = nc.marcar(ida, "lancada", FARMACIA["username"], "rm")
    assert ok
    at = nc.atendimento(ida)
    assert at["aghu_rm_status"] == "lancada"
    for tipo in ("consignado", "medicamento", "caixa"):
        assert at[nc.DOCUMENTOS[tipo]["prefixo"] + "status"] == ""
