# tests/test_v18_58_corrigir_na_farmacia.py
"""v18.58: corrigir o cadastro do material que já está na farmácia.

Camila (30/11/2026), logo depois do caso do fio-guia: "tem que ter a opção de
cadastrar [corrigir] o cadastro quando o material estiver na farmácia".

"Corrigir cadastro" era tela só do almoxarifado. Assim que o material era
enviado e recebido, quem estava com ele na mão — a farmácia — não tinha por
onde consertar um código de barras, um lote ou uma validade errados: tinha que
pedir ao almoxarifado, que não tem a embalagem para conferir.

Agora a MESMA tela existe em `/farmacia/correcoes`, com três limites:
  1. só aparece o estoque daquela farmácia;
  2. a trava não é só da consulta — mandar o ID de uma unidade de fora, na mão,
     também é recusado;
  3. mudar a quantidade do cadastro e excluir item cadastrado por engano
     continuam só no almoxarifado (o serviço só permite com a unidade parada
     lá, sem nenhuma movimentação — da farmácia daria sempre erro).
"""
from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA, EM_ESTOQUE_RECEBIMENTO
from src.providers.implementations.opme.services import estoque

BLOCO, HEMO = "BLOCO CIRURGICO", "HEMODINAMICA - PDT"
_n = [0]


def _unidade(farmacia="", lote=""):
    """Cadastra 1 unidade e a coloca na farmácia pedida (ou deixa no almoxarifado)."""
    _n[0] += 1
    lote = lote or f"CFARM{_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": f"CATETER CORRECAO {_n[0]}", "codigo_barras": f"789588{_n[0]:08d}",
        "codigo_aghu": f"5880{_n[0]:02d}", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": lote, "dVal": "2031-01-01", "quantidade": "1",
        "tipo_entrada": "aquisicao_propria"}, "admin")
    assert ok, m
    if farmacia:
        db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE nLote = ?",
                    (EM_ESTOQUE_FARMACIA, farmacia, lote))
    id_unidade = db.escalar("SELECT id_unidade FROM unidades WHERE nLote = ?", (lote,))
    return id_unidade, lote


def _lote_de(id_unidade):
    return db.escalar("SELECT nLote FROM unidades WHERE id_unidade = ?", (id_unidade,))


# ----------------------------------------------------------------- a busca
def test_a_farmacia_so_enxerga_o_estoque_dela(client):
    meu, lote_meu = _unidade(HEMO)
    outro, lote_outro = _unidade(BLOCO)
    almox, lote_almox = _unidade()

    achado = estoque.para_correcao(lote_meu, HEMO)
    assert [i["id_unidade"] for i in achado["itens"]] == [meu]
    assert not estoque.para_correcao(lote_outro, HEMO)["itens"]
    assert not estoque.para_correcao(lote_almox, HEMO)["itens"]
    # sem farmácia (almoxarifado) continua vendo tudo
    assert [i["id_unidade"] for i in estoque.para_correcao(lote_almox)["itens"]] == [almox]
    assert [i["id_unidade"] for i in estoque.para_correcao(lote_outro)["itens"]] == [outro]


def test_grupo_da_outra_farmacia_nao_aparece(client):
    _n[0] += 1
    lote = f"CGRUPO{_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": f"FIO GRUPO {_n[0]}", "codigo_barras": f"789577{_n[0]:08d}",
        "codigo_aghu": f"5770{_n[0]:02d}", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": lote, "dVal": "2031-01-01", "quantidade": "3",
        "tipo_entrada": "aquisicao_propria"}, "admin")
    assert ok, m
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE nLote = ?",
                (EM_ESTOQUE_FARMACIA, BLOCO, lote))
    assert estoque.grupos_para_correcao(lote, BLOCO), "o grupo é do Bloco e tem que aparecer lá"
    assert not estoque.grupos_para_correcao(lote, HEMO)
    assert estoque.grupos_para_correcao(lote), "o almoxarifado continua vendo o grupo"


# ------------------------------------------------------------------ a trava
def test_a_farmacia_corrige_o_que_e_dela(client):
    meu, _lote = _unidade(HEMO)
    ok, msg = estoque.corrigir_unidade(meu, {"nLote": "LOTECERTO1"}, "farm1",
                                       "lote estava com o número da peça", HEMO)
    assert ok, msg
    assert _lote_de(meu) == "LOTECERTO1"


def test_a_farmacia_nao_corrige_o_que_nao_e_dela(client):
    """Trava de serviço: não basta não aparecer na tela."""
    outro, lote_antes = _unidade(BLOCO)
    almox, lote_almox = _unidade()
    for id_unidade, antes in ((outro, lote_antes), (almox, lote_almox)):
        ok, msg = estoque.corrigir_unidade(id_unidade, {"nLote": "INVADIDO"}, "farm1",
                                           "tentativa", HEMO)
        assert not ok and "não está no estoque desta farmácia" in msg
        assert _lote_de(id_unidade) == antes


def test_correcao_em_lote_recusa_unidade_de_fora(client):
    meu, _l1 = _unidade(HEMO)
    outro, lote_outro = _unidade(BLOCO)
    ok, msg = estoque.corrigir_em_lote([meu, outro], {"nLote": "MISTURA"},
                                       {"nLote": ""}, "farm1", "tentativa", HEMO)
    assert not ok and "não está(ão) no estoque desta farmácia" in msg
    assert _lote_de(outro) == lote_outro          # todas ou nenhuma


def test_o_almoxarifado_continua_sem_restricao(client):
    """Sem farmácia informada, nada muda para quem já usava a tela."""
    almox, _l = _unidade()
    ok, msg = estoque.corrigir_unidade(almox, {"nLote": "ALMOXOK"}, "almox1", "ajuste")
    assert ok, msg
    assert _lote_de(almox) == "ALMOXOK"
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?",
                      (almox,)) == EM_ESTOQUE_RECEBIMENTO


# -------------------------------------------------------------------- a tela
def test_a_tela_da_farmacia_abre_e_aponta_para_a_farmacia(client, admin_headers):
    meu, lote = _unidade(HEMO)
    r = client.get("/api/farmacia/correcoes", params={"farmacia": HEMO, "busca": lote},
                   headers=admin_headers)
    assert r.status_code == 200
    d = r.json()["dados"]
    assert r.json()["tela"] == "almoxarifado/correcoes.html"
    assert d["base"] == "/farmacia" and d["farmacia"] == HEMO
    assert d["pode_excluir"] is False, "excluir/quantidade são do almoxarifado"
    assert [i["id_unidade"] for i in d["itens"]] == [meu]


def test_a_tela_do_almoxarifado_segue_igual(client, admin_headers):
    almox, lote = _unidade()
    r = client.get("/api/almoxarifado/correcoes", params={"busca": lote}, headers=admin_headers)
    assert r.status_code == 200
    d = r.json()["dados"]
    assert d["base"] == "/almoxarifado" and not d["farmacia"] and d["pode_excluir"] is True
    assert [i["id_unidade"] for i in d["itens"]] == [almox]


def test_salvar_pela_tela_da_farmacia(client, admin_headers):
    meu, lote = _unidade(HEMO)
    r = client.post(f"/api/farmacia/correcoes/{meu}", headers=admin_headers,
                    data={"nLote": "PELATELA1", "farmacia": HEMO, "busca": lote,
                          "motivo": "codigo de barras trazia o numero da peca"})
    assert r.status_code == 200
    assert _lote_de(meu) == "PELATELA1"
