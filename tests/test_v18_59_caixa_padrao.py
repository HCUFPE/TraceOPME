# tests/test_v18_59_caixa_padrao.py
"""v18.59 — caixa padrão: medicamento e material hospitalar na RM do AGHU.

Camila (30/11/2026): "algo à parte para a farmácia. é usar o mesmo robô de RM
de OPME para medicamento e material hospitalar (...) a ideia é disponibilizar a
lista desses materiais e a farmácia colocar a quantidade que cada material foi
utilizado. e seguir o robô da requisição de material. nesse caso não se
preocupa com o lote escolhido. pode ser qualquer um. o importante é a
quantidade. e é criado uma requisição de material que inclua tanto medicamento
quanto produtos hospitalares. tem que informar qual o prontuário daquela lista."

As três decisões que ela tomou na mesma conversa:
  * uma RM só, material e medicação juntos, inclusive os controlados;
  * a lista é editável na tela, não fixa no programa;
  * o paciente é escolhido entre os atendimentos do dia.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import atendimentos, caixa_padrao as cp
from src.providers.implementations.opme.services import nota_consumo as nc
from src.providers.implementations.opme.utils import hoje_iso

HEMO = "HEMODINAMICA - PDT"
_n = [0]


def _atendimento():
    _n[0] += 1
    ok, ida = atendimentos.abrir(
        {"prontuario": f"59{_n[0]:05d}", "unidade": HEMO, "sala": str(5900 + _n[0]),
         "especialidade": "HEMODINAMICA", "data_procedimento": hoje_iso()}, "admin")
    assert ok, ida
    return ida


def _caixa_nova(nome_extra=""):
    _n[0] += 1
    nome = f"Caixa de teste {_n[0]}{nome_extra}"
    ok, m = cp.salvar_caixa("", nome, "admin")
    assert ok, m
    return next(c for c in cp.caixas() if c["nome"] == nome)


# ------------------------------------------------------------- carga inicial
def test_as_duas_listas_do_papel_vem_prontas(client):
    nomes = [c["nome"] for c in cp.caixas()]
    assert "Caixa padrão vascular da Hemodinâmica" in nomes
    assert "Medicações para anestesia da Hemodinâmica" in nomes
    vascular = next(c for c in cp.caixas() if c["nome"].startswith("Caixa padrão vascular"))
    itens = cp.itens(vascular["id_caixa"])
    por_codigo = {i["codigo_aghu"]: i for i in itens}
    # amostras conferidas contra a foto do formulário
    assert por_codigo["23833"]["descricao"] == "GAZE" and por_codigo["23833"]["cota"] == 15
    assert por_codigo["101118"]["cota"] == 2
    # v18.68: a caixa de material ficou só com material — o medicamento mudou
    # de casa (Camila, 09/12/2026).
    assert "404925" not in por_codigo
    assert {i["grupo"] for i in itens} == {"Material"}
    medic = next(c for c in cp.caixas() if c["nome"].startswith("Medicações"))
    assert any(i["codigo_aghu"] == "404925" and i["secao"] == "Geral"
               for i in cp.itens(medic["id_caixa"]))


def test_a_carga_inicial_nao_atropela_o_que_foi_editado(client):
    """Rodar a abertura do banco de novo não desfaz a edição da farmácia."""
    vascular = next(c for c in cp.caixas() if c["nome"].startswith("Caixa padrão vascular"))
    gaze = next(i for i in cp.itens(vascular["id_caixa"]) if i["codigo_aghu"] == "23833")
    ok, m = cp.salvar_item(vascular["id_caixa"],
                           {"id_item": gaze["id_item"], "codigo_aghu": "23833",
                            "descricao": "GAZE", "cota": "20", "grupo": "Material"}, "admin")
    assert ok, m
    db.inicializar()
    depois = next(i for i in cp.itens(vascular["id_caixa"]) if i["codigo_aghu"] == "23833")
    assert depois["cota"] == 20, "a carga inicial sobrescreveu a cota editada"
    assert len(cp.caixas()) == len({c["nome"] for c in cp.caixas()}), "caixa duplicada"


# ---------------------------------------------------------------- cadastro
def test_incluir_alterar_e_retirar_item(client):
    caixa = _caixa_nova()
    ok, m = cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99001", "descricao": "ITEM TESTE",
                                               "cota": "3", "grupo": "Material"}, "admin")
    assert ok, m
    item = cp.itens(caixa["id_caixa"])[0]
    assert item["cota"] == 3 and item["controlado"] == 0

    ok, m = cp.salvar_item(caixa["id_caixa"], {"id_item": item["id_item"], "codigo_aghu": "99001",
                                               "descricao": "ITEM TESTE 2", "cota": "7",
                                               "grupo": "Medicamento", "controlado": "1"}, "admin")
    assert ok, m
    item = cp.itens(caixa["id_caixa"])[0]
    assert (item["descricao"], item["cota"], item["grupo"], item["controlado"]) == \
           ("ITEM TESTE 2", 7, "Medicamento", 1)

    ok, m = cp.excluir_item(item["id_item"], "admin")
    assert ok, m
    assert not cp.itens(caixa["id_caixa"])
    assert cp.itens(caixa["id_caixa"], incluir_inativos=True), "o item não pode ser apagado de verdade"


@pytest.mark.parametrize("dados,pedaco", [
    ({"codigo_aghu": "ABC", "descricao": "X", "cota": "1"}, "só número"),
    ({"codigo_aghu": "123", "descricao": "", "cota": "1"}, "descrição"),
    ({"codigo_aghu": "123", "descricao": "X", "cota": "dois"}, "número inteiro"),
])
def test_o_cadastro_recusa_item_malformado(client, dados, pedaco):
    caixa = _caixa_nova()
    ok, msg = cp.salvar_item(caixa["id_caixa"], dados, "admin")
    assert not ok and pedaco in msg


def test_codigo_repetido_na_mesma_caixa_e_recusado(client):
    caixa = _caixa_nova()
    assert cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99100", "descricao": "A", "cota": "1"}, "admin")[0]
    ok, msg = cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99100", "descricao": "B", "cota": "1"}, "admin")
    assert not ok and "já está nesta caixa" in msg


# ------------------------------------------------------- quantidade utilizada
def test_salvar_e_zerar_quantidade(client):
    ida = _atendimento()
    caixa = _caixa_nova()
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99200", "descricao": "A", "cota": "5"}, "admin")
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99201", "descricao": "B", "cota": "5"}, "admin")
    a, b = cp.itens(caixa["id_caixa"])

    ok, m = cp.salvar_consumo(ida, {a["id_item"]: "3", b["id_item"]: ""}, "farm1")
    assert ok, m
    assert cp.consumo(ida) == {a["id_item"]: 3}, "item em branco não pode virar linha"

    ok, m = cp.salvar_consumo(ida, {a["id_item"]: "0"}, "farm1")
    assert ok, m
    assert cp.consumo(ida) == {}, "zerar tem que apagar a linha"


def test_quantidade_invalida_e_recusada(client):
    ida = _atendimento()
    caixa = _caixa_nova()
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99300", "descricao": "A", "cota": "5"}, "admin")
    item = cp.itens(caixa["id_caixa"])[0]
    assert not cp.salvar_consumo(ida, {item["id_item"]: "dois"}, "farm1")[0]
    assert not cp.salvar_consumo(ida, {item["id_item"]: "-1"}, "farm1")[0]
    assert cp.consumo(ida) == {}


def test_uma_caixa_nao_zera_a_outra(client):
    """A tela manda só os itens que ela mostra; o resto fica como está."""
    ida = _atendimento()
    c1, c2 = _caixa_nova("-a"), _caixa_nova("-b")
    cp.salvar_item(c1["id_caixa"], {"codigo_aghu": "99400", "descricao": "A", "cota": "1"}, "admin")
    cp.salvar_item(c2["id_caixa"], {"codigo_aghu": "99401", "descricao": "B", "cota": "1"}, "admin")
    i1, i2 = cp.itens(c1["id_caixa"])[0], cp.itens(c2["id_caixa"])[0]
    cp.salvar_consumo(ida, {i1["id_item"]: "2"}, "farm1")
    cp.salvar_consumo(ida, {i2["id_item"]: "4"}, "farm1")
    assert cp.consumo(ida) == {i1["id_item"]: 2, i2["id_item"]: 4}


# -------------------------------------------------------------- o que vai à RM
def test_o_mesmo_codigo_nas_duas_listas_vira_uma_linha_so(client):
    """ÁGUA DESTILADA (88) está nos dois formulários: na RM é um item só."""
    ida = _atendimento()
    c1, c2 = _caixa_nova("-x"), _caixa_nova("-y")
    cp.salvar_item(c1["id_caixa"], {"codigo_aghu": "88", "descricao": "ÁGUA DESTILADA 10ML",
                                    "cota": "5", "grupo": "Medicamento"}, "admin")
    cp.salvar_item(c2["id_caixa"], {"codigo_aghu": "88", "descricao": "ÁGUA DESTILADA",
                                    "cota": "10", "grupo": "Medicamento"}, "admin")
    cp.salvar_item(c2["id_caixa"], {"codigo_aghu": "99500", "descricao": "OUTRO",
                                    "cota": "1", "grupo": "Material"}, "admin")
    i1 = cp.itens(c1["id_caixa"])[0]
    i2, i3 = cp.itens(c2["id_caixa"])
    cp.salvar_consumo(ida, {i1["id_item"]: "2", i2["id_item"]: "3", i3["id_item"]: "1"}, "farm1")

    para_rm = {i["codigo"]: i for i in cp.itens_para_rm(ida)}
    assert set(para_rm) == {"88", "99500"}
    assert para_rm["88"]["quantidade"] == 5, "as duas listas têm que somar"
    assert para_rm["88"]["lotes"] == [{"lote": "", "validade": "", "quantidade": 5}]
    assert para_rm["88"]["lote_livre"] is True


def test_material_e_medicacao_saem_na_mesma_rm(client):
    ida = _atendimento()
    caixa = _caixa_nova()
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99600", "descricao": "GAZE",
                                       "cota": "15", "grupo": "Material"}, "admin")
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99601", "descricao": "FENTANIL",
                                       "cota": "1", "grupo": "Medicamento", "controlado": "1"}, "admin")
    a, b = cp.itens(caixa["id_caixa"])
    cp.salvar_consumo(ida, {a["id_item"]: "4", b["id_item"]: "1"}, "farm1")
    resumo = cp.resumo(ida)
    assert len(resumo["para_rm"]) == 2, "material e medicação na MESMA requisição"
    assert resumo["unidades"] == 5
    assert [c["descricao"] for c in resumo["controlados"]] == ["FENTANIL"]


# ------------------------------------------------------------------- o robô
def test_o_robo_recebe_a_caixa_com_lote_livre(client):
    ida = _atendimento()
    caixa = _caixa_nova()
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99700", "descricao": "SERINGA", "cota": "4"}, "admin")
    item = cp.itens(caixa["id_caixa"])[0]
    cp.salvar_consumo(ida, {item["id_item"]: "2"}, "farm1")

    ok, msg, link = nc.iniciar_local(ida, "farm1", "http://servidor", "caixa")
    assert ok, msg
    assert link.startswith("traceopme-aghu://lancar/")
    token = db.escalar("SELECT aghu_caixa_token FROM atendimentos WHERE id_atendimento = ?", (ida,))
    pacote = nc.para_robo(ida, token, "caixa")
    assert pacote["ok"] and pacote["tipo"] == "caixa"
    assert pacote["atendimento"]["prontuario"]
    assert pacote["atendimento"]["sem_codigo"] == [], "caixa padrão não tem item sem código"
    assert pacote["itens"] == [{"codigo": "99700", "descricao": "SERINGA", "quantidade": 2,
                                "lote_livre": True,
                                "lotes": [{"lote": "", "validade": "", "quantidade": 2}]}]


def test_sem_quantidade_o_robo_nao_e_chamado(client):
    ida = _atendimento()
    ok, msg, _link = nc.iniciar_local(ida, "farm1", "http://servidor", "caixa")
    assert not ok and "caixa padrão" in msg


def test_a_rm_da_caixa_e_separada_da_rm_de_opme(client):
    """Duas requisições do mesmo paciente: lançar uma não marca a outra."""
    ida = _atendimento()
    caixa = _caixa_nova()
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99800", "descricao": "X", "cota": "1"}, "admin")
    cp.salvar_consumo(ida, {cp.itens(caixa["id_caixa"])[0]["id_item"]: "1"}, "farm1")
    ok, _m = nc.marcar(ida, "lancada", "farm1", "caixa")
    assert ok
    linha = db.consultar_um("SELECT * FROM atendimentos WHERE id_atendimento = ?", (ida,))
    assert linha["aghu_caixa_status"] == "lancada"
    assert linha["aghu_rm_status"] == "" and linha["aghu_consumo_status"] == ""


def test_lancada_tranca_a_edicao_das_quantidades(client):
    ida = _atendimento()
    caixa = _caixa_nova()
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99900", "descricao": "X", "cota": "1"}, "admin")
    item = cp.itens(caixa["id_caixa"])[0]
    cp.salvar_consumo(ida, {item["id_item"]: "1"}, "farm1")
    nc.marcar(ida, "lancada", "farm1", "caixa")
    ok, msg = cp.salvar_consumo(ida, {item["id_item"]: "9"}, "farm1")
    assert not ok and "já foi lançada" in msg
    assert cp.consumo(ida) == {item["id_item"]: 1}
    nc.marcar(ida, "desfazer", "farm1", "caixa")
    assert cp.salvar_consumo(ida, {item["id_item"]: "9"}, "farm1")[0]


# -------------------------------------------------------------------- telas
def test_a_tela_abre_e_lista_a_agenda_do_dia(client, admin_headers):
    ida = _atendimento()
    r = client.get("/api/farmacia/caixa-padrao", params={"id_atendimento": ida}, headers=admin_headers)
    assert r.status_code == 200
    d = r.json()["dados"]
    assert r.json()["tela"] == "farmacia/caixa_padrao.html"
    assert d["id_atendimento"] == ida
    assert any(a["id_atendimento"] == ida for a in d["agenda"])
    assert d["blocos"] and d["blocos"][0]["itens"], "a lista tem que vir com os itens"


def test_salvar_pela_tela(client, admin_headers):
    ida = _atendimento()
    caixa = _caixa_nova()
    cp.salvar_item(caixa["id_caixa"], {"codigo_aghu": "99950", "descricao": "X", "cota": "2"}, "admin")
    item = cp.itens(caixa["id_caixa"])[0]
    r = client.post("/api/farmacia/caixa-padrao/salvar", headers=admin_headers,
                    data={"id_atendimento": ida, "id_caixa": caixa["id_caixa"],
                          "data": hoje_iso(), f"q_{item['id_item']}": "6"})
    assert r.status_code == 200
    assert cp.consumo(ida) == {item["id_item"]: 6}


def test_a_tela_de_cadastro_abre(client, admin_headers):
    r = client.get("/api/farmacia/caixas-padrao", headers=admin_headers)
    assert r.status_code == 200
    d = r.json()["dados"]
    assert r.json()["tela"] == "farmacia/caixas_padrao.html"
    assert d["caixa"] and d["itens"]
