"""v18.68 — três caixas, e todo medicamento numa caixa só, em duas seções.

Camila (09/12/2026):
  "tem duas listas de dispensação, uma caixa padrão vascular e outra
   cardiologia";
  "tanto na caixa padrão de vascular quanto cardiologia tem medicamentos,
   preciso que transfira os itens de medicamento para a caixa de medicamentos
   anestesia, mas que fique segregados (medicamento geral e anestesia)".
"""

from src.providers.implementations.opme import db
from src.providers.implementations.opme.dados import caixas_padrao as dados
from src.providers.implementations.opme.services import caixa_padrao as cp
from src.providers.implementations.opme.services import nota_consumo as nc
from tests.test_v18_66_conferencia_do_uso import FARMACIA, HEMO, _atendimento


def _caixa(prefixo: str) -> dict:
    return next(c for c in cp.caixas() if c["nome"].startswith(prefixo))


def test_existem_as_tres_caixas(client):
    nomes = [c["nome"] for c in cp.caixas()]
    assert dados.VASCULAR in nomes
    assert dados.CARDIOLOGIA in nomes
    assert dados.ANESTESIA in nomes


def test_as_caixas_de_material_nao_tem_medicamento(client):
    for prefixo in ("Caixa padrão vascular", "Caixa padrão cardiologia"):
        itens = cp.itens(_caixa(prefixo)["id_caixa"])
        assert itens, prefixo
        assert {i["grupo"] for i in itens} == {"Material"}, prefixo


def test_a_cardiologia_bate_com_o_formulario(client):
    por_codigo = {i["codigo_aghu"]: i for i in cp.itens(_caixa("Caixa padrão cardiologia")["id_caixa"])}
    # o que a cardiologia tem e a vascular não
    assert por_codigo["89130"]["descricao"] == "TRANSDUTOR DE PRESSÃO"
    # cota diferente da vascular (4 lá, 5 aqui)
    assert por_codigo["88896"]["cota"] == 5
    assert por_codigo["22771"]["cota"] == 5
    # os fios de sutura são só da vascular
    assert "89341" not in por_codigo
    vascular = {i["codigo_aghu"] for i in cp.itens(_caixa("Caixa padrão vascular")["id_caixa"])}
    assert "89341" in vascular


def test_os_medicamentos_estao_numa_caixa_so_em_duas_secoes(client):
    itens = cp.itens(_caixa("Medicações")["id_caixa"])
    secoes = {i["secao"] for i in itens}
    assert secoes == {"Geral", "Anestesia"}
    assert {i["grupo"] for i in itens} == {"Medicamento"}

    geral = {i["codigo_aghu"] for i in itens if i["secao"] == "Geral"}
    assert {"404925", "404957", "6953", "92460"} <= geral     # contrastes e nitroglicerina
    anestesia = {i["codigo_aghu"] for i in itens if i["secao"] == "Anestesia"}
    assert "2358" in anestesia                                 # PROPOFOL


def test_codigo_repetido_nas_duas_secoes_fica_como_duas_linhas(client):
    """ÁGUA DESTILADA (88) está na geral e na anestesia — e são linhas distintas."""
    itens = [i for i in cp.itens(_caixa("Medicações")["id_caixa"]) if i["codigo_aghu"] == "88"]
    assert {i["secao"] for i in itens} == {"Geral", "Anestesia"}


def test_a_rm_de_medicamento_soma_as_duas_secoes(client):
    """Duas seções, uma RM só: o AGHU recusaria a linha repetida."""
    ida = _atendimento(unidade=HEMO)
    itens = [i for i in cp.itens(_caixa("Medicações")["id_caixa"]) if i["codigo_aghu"] == "88"]
    ok, msg = cp.salvar_consumo(ida, {i["id_item"]: 3 for i in itens}, FARMACIA["username"])
    assert ok, msg
    linhas = [i for i in nc.itens_do_documento(ida, "medicamento") if i["codigo"] == "88"]
    assert len(linhas) == 1
    assert linhas[0]["quantidade"] == 3 * len(itens)


def test_a_migracao_move_sem_perder_o_que_ja_foi_lancado(client):
    """Banco antigo: medicamento dentro da caixa de material, com consumo lançado."""
    ida = _atendimento(unidade=HEMO)
    vascular = _caixa("Caixa padrão vascular")
    medicacoes = _caixa("Medicações")
    # finge o estado anterior: um medicamento de volta para a caixa de material
    item = next(i for i in cp.itens(medicacoes["id_caixa"]) if i["secao"] == "Geral")
    db.executar("UPDATE caixa_padrao_itens SET id_caixa = ?, secao = '' WHERE id_item = ?",
                (vascular["id_caixa"], item["id_item"]))
    ok, msg = cp.salvar_consumo(ida, {item["id_item"]: 7}, FARMACIA["username"])
    assert ok, msg
    db.executar("DELETE FROM migracoes_feitas WHERE nome = 'v18_68_medicamentos_numa_caixa'")

    db._medicamentos_numa_caixa_so(db.conectar())

    depois = next(i for i in cp.itens(medicacoes["id_caixa"]) if i["id_item"] == item["id_item"])
    assert depois["secao"] == "Geral"
    lancado = db.escalar("SELECT quantidade FROM caixa_padrao_consumo WHERE id_atendimento = ? AND id_item = ?",
                         (ida, item["id_item"]))
    assert lancado == 7, "a quantidade já lançada tem de sobreviver à mudança de caixa"
