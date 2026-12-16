# tests/test_v18_47_retirar_item_da_dispensa.py
"""v18.47: tirar UM material da dispensa para outros serviços.

Camila (25/11/2026): "tem como excluir um material da dispensação para outros
serviços?"

Antes só dava para cancelar a dispensa inteira (ou achar o item na tela de
saídas e desfazer um por um). Agora o item bipado por engano sai dali mesmo:
sai da lista da dispensa e volta para o estoque de onde saiu.

Por que SAIR da lista em vez de ficar riscado: a folha da dispensa vai
assinada por quem recebe o material, e um item que nunca foi entregue não tem
de aparecer nela. O histórico fica na auditoria, com o motivo.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import (
    EM_ESTOQUE_FARMACIA, EM_ESTOQUE_RECEBIMENTO, SAIDA_OUTROS)
from src.providers.implementations.opme.services import estoque, fluxo
from src.providers.implementations.opme.services import saidas_outros as serv

FARM = "HEMODINAMICA - PDT"
_n = [0]


def _unidades(quantas=2, na_farmacia=True):
    _n[0] += 1
    cod, lote = f"78994470{_n[0]:06d}", f"RET47{_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": "CATETER PARA OUTRO SERVICO", "codigo_barras": cod,
        "codigo_aghu": f"47470{_n[0]}", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": lote, "dVal": "2031-01-01", "quantidade": str(quantas),
        "tipo_entrada": "aquisicao_propria"}, "almox47")
    assert ok, m
    if na_farmacia:
        db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE nLote = ?",
                    (EM_ESTOQUE_FARMACIA, FARM, lote))
    return cod, lote


def _bipar(cod, usuario, operacao="saida_outros", destino="Ambulatório — curativo",
           farmacia=FARM):
    r = fluxo.bipar(operacao=operacao, codigo=cod, usuario=usuario,
                    motivo=destino, farmacia=farmacia)
    assert r["ok"], r.get("mensagem")
    origem = "almoxarifado" if operacao == "saida_outros_almox" else "farmacia"
    id_disp = serv.registrar_item(r["item"]["id_unidade"], usuario, origem,
                                  farmacia=farmacia if origem == "farmacia" else "",
                                  destino=destino)
    return id_disp, r["item"]["id_unidade"]


# ------------------------------------------------------------ o caso da Camila
def test_item_bipado_por_engano_sai_da_dispensa_e_volta_ao_estoque(client):
    cod, _l = _unidades(2)
    id_disp, u1 = _bipar(cod, "ret47a")
    _, u2 = _bipar(cod, "ret47a")
    assert serv.situacao(id_disp)["qtd_itens"] == 2

    ok, msg = serv.retirar_item(id_disp, u2, "ret47a", "bipei duas vezes")
    assert ok, msg
    assert "voltou para o estoque" in msg

    d = serv.situacao(id_disp)
    assert d["qtd_itens"] == 1, "o item retirado não fica mais na dispensa"
    assert [i["id_unidade"] for i in d["itens"]] == [u1]
    assert db.consultar_um("SELECT status FROM unidades WHERE id_unidade = ?",
                           (u2,))["status"] == EM_ESTOQUE_FARMACIA
    assert db.consultar_um("SELECT status FROM unidades WHERE id_unidade = ?",
                           (u1,))["status"] == SAIDA_OUTROS, "o que ficou não se mexe"


def test_a_retirada_fica_na_auditoria_com_o_motivo(client):
    cod, _l = _unidades(1)
    id_disp, u1 = _bipar(cod, "ret47b")
    assert serv.retirar_item(id_disp, u1, "ret47b", "o setor desistiu deste")[0]
    ev = db.consultar(
        "SELECT tipo, motivo FROM eventos WHERE id_unidade = ? ORDER BY id_evento", (u1,))
    tipos = [e["tipo"] for e in ev]
    assert "dispensa_avulsa_item_retirado" in tipos
    assert "saida_outros_desfeita" in tipos
    assert any("desistiu" in (e["motivo"] or "") for e in ev)


def test_sem_motivo_a_retirada_passa_com_motivo_padrao(client):
    """Quem bipou errado está com o leitor na mão: exigir texto trava o fluxo."""
    cod, _l = _unidades(1)
    id_disp, u1 = _bipar(cod, "ret47c")
    ok, _msg = serv.retirar_item(id_disp, u1, "ret47c")
    assert ok
    ev = db.consultar("SELECT motivo FROM eventos WHERE id_unidade = ? AND tipo = ?",
                      (u1, "dispensa_avulsa_item_retirado"))
    assert ev and "engano" in (ev[0]["motivo"] or "")


# ------------------------------------------------------------ almoxarifado
def test_vale_igual_no_almoxarifado(client):
    cod, _l = _unidades(1, na_farmacia=False)
    id_disp, u1 = _bipar(cod, "ret47d", operacao="saida_outros_almox", farmacia="")
    assert serv.retirar_item(id_disp, u1, "ret47d")[0]
    assert serv.situacao(id_disp)["qtd_itens"] == 0
    assert db.consultar_um("SELECT status FROM unidades WHERE id_unidade = ?",
                           (u1,))["status"] == EM_ESTOQUE_RECEBIMENTO


# ------------------------------------------------------------ dispensa finalizada
def test_da_para_retirar_de_uma_dispensa_finalizada(client):
    """Conferiu na hora de imprimir e viu um item sobrando."""
    cod, _l = _unidades(2)
    id_disp, u1 = _bipar(cod, "ret47e")
    _, u2 = _bipar(cod, "ret47e")
    assert serv.finalizar(id_disp, "ret47e")[0]
    assert serv.situacao(id_disp)["pode_retirar_item"] is True
    assert serv.retirar_item(id_disp, u2, "ret47e", "sobrou na conferencia")[0]
    d = serv.situacao(id_disp)
    assert d["status"] == "finalizada"
    assert d["qtd_itens"] == 1 and d["itens"][0]["id_unidade"] == u1


def test_dispensa_cancelada_nao_aceita_retirada(client):
    cod, _l = _unidades(1)
    id_disp, u1 = _bipar(cod, "ret47f")
    assert serv.cancelar(id_disp, "ret47f", "cancelando para o teste")[0]
    ok, msg = serv.retirar_item(id_disp, u1, "ret47f")
    assert not ok and "cancelada" in msg.lower()
    assert serv.situacao(id_disp)["pode_retirar_item"] is False


def test_item_de_outra_dispensa_nao_e_retirado(client):
    cod, _l = _unidades(1)
    id_disp, u1 = _bipar(cod, "ret47g")
    cod2, _l2 = _unidades(1)
    id_outra, _u = _bipar(cod2, "ret47h")
    ok, msg = serv.retirar_item(id_outra, u1, "ret47h")
    assert not ok and "não está nesta dispensa" in msg
    assert serv.situacao(id_disp)["qtd_itens"] == 1


def test_item_que_ja_tinha_voltado_so_sai_da_lista(client):
    """Desfez pela tela de saídas e depois tirou da dispensa: não mexe duas vezes."""
    cod, _l = _unidades(1)
    id_disp, u1 = _bipar(cod, "ret47i")
    assert serv.desfazer(u1, "ret47i", "desfazendo pela tela de saidas")[0]
    ok, msg = serv.retirar_item(id_disp, u1, "ret47i")
    assert ok and "já tinha voltado" in msg
    assert serv.situacao(id_disp)["qtd_itens"] == 0


# ------------------------------------------------------------ controller
def test_o_controller_aceita_a_acao_retirar_item(client):
    from src.controllers import farmacia_controller
    assert "retirar-item" in open(
        "src/controllers/farmacia_controller.py", encoding="utf-8").read()
    import inspect
    assinatura = inspect.signature(farmacia_controller.dispensa_avulsa_acao)
    assert "id_unidade" in assinatura.parameters, "a ação precisa saber qual item"


def test_a_tela_mostra_os_itens_para_retirar(client):
    tela = open("frontend/src/views/opme/Bipagem.vue", encoding="utf-8").read()
    assert "retirar-item" in tela
    assert "Itens desta dispensa" in tela
    assert "pode_retirar_item" in tela
