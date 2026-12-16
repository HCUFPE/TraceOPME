# tests/test_v18_44_dispensa_para_outros.py
"""v18.44: a dispensa para outros procedimentos vira um conjunto.

Camila (24/11/2026): "na aba de dispensar para outros procedimentos no
almoxarifado e farmácia, ter um botão de 'finalizar dispensa' e também ter a
opção de reabrir ou cancelar aquela dispensa. Além disso ter a opção de
imprimir a dispensa."

Antes cada bipe era um evento solto. Agora os bipes de uma mesma entrega ficam
numa dispensa, com destino e itens, que se finaliza, reabre, cancela e imprime.

O que NÃO mudou: o material sai do estoque no BIPE, não na finalização —
segurar a saída até o fim mudaria a regra do estoque, e ninguém pediu isso.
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
    """Cadastra e devolve os códigos de barras, um por unidade."""
    _n[0] += 1
    cod, lote = f"78994400{_n[0]:06d}", f"DIS{_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": "CATETER PARA OUTRO PROCEDIMENTO", "codigo_barras": cod,
        "codigo_aghu": f"4440{_n[0]}", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": lote, "dVal": "2031-01-01", "quantidade": str(quantas),
        "tipo_entrada": "aquisicao_propria"}, "almox")
    assert ok, m
    if na_farmacia:
        db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE nLote = ?",
                    (EM_ESTOQUE_FARMACIA, FARM, lote))
    return cod, lote


def _bipar(cod, usuario="farm1", operacao="saida_outros", destino="Ambulatório — curativo",
           farmacia=FARM):
    r = fluxo.bipar(operacao=operacao, codigo=cod, usuario=usuario,
                    motivo=destino, farmacia=farmacia)
    assert r["ok"], r.get("mensagem")
    origem = "almoxarifado" if operacao == "saida_outros_almox" else "farmacia"
    return serv.registrar_item(r["item"]["id_unidade"], usuario, origem,
                               farmacia=farmacia if origem == "farmacia" else "",
                               destino=destino)


# ------------------------------------------------------------ agrupamento
def test_bipes_seguidos_entram_na_mesma_dispensa(client):
    cod, _l = _unidades(2)
    id1 = _bipar(cod, "fa")
    id2 = _bipar(cod, "fa")
    assert id1 and id1 == id2, "o segundo bipe tem de cair na mesma dispensa"
    d = serv.situacao(id1)
    assert d["qtd_itens"] == 2 and d["status"] == "aberta"
    assert d["destino"] == "Ambulatório — curativo"
    assert d["origem_rotulo"] and d["origem"] == "farmacia"


def test_cada_pessoa_tem_a_sua_dispensa(client):
    cod, _l = _unidades(2)
    id1 = _bipar(cod, "fb")
    id2 = _bipar(cod, "fb2")
    assert id1 != id2, "duas pessoas dispensando ao mesmo tempo não se misturam"


def test_o_material_sai_do_estoque_no_bipe(client):
    cod, lote = _unidades(1)
    _bipar(cod, "fc")
    assert db.escalar("SELECT status FROM unidades WHERE nLote = ?", (lote,)) == SAIDA_OUTROS


# -------------------------------------------------------------- finalizar
def test_finalizar(client):
    cod, _l = _unidades(1)
    ida = _bipar(cod, "fd")
    ok, msg = serv.finalizar(ida, "fd")
    assert ok, msg
    d = serv.situacao(ida)
    assert d["status"] == "finalizada" and d["finalizada_por"] == "fd"
    assert d["pode_reabrir"] and not d["pode_finalizar"]
    assert db.escalar("""SELECT COUNT(*) FROM eventos
                         WHERE tipo = 'dispensa_avulsa_finalizada'""") >= 1


def test_a_bipagem_ja_exige_o_destino(client):
    """O destino é obrigatório no bipe — a dispensa nunca nasce sem ele."""
    cod, _l = _unidades(1)
    r = fluxo.bipar(operacao="saida_outros", codigo=cod, usuario="fe", motivo="", farmacia=FARM)
    assert not r["ok"] and "destino" in (r.get("mensagem") or "").lower()


def test_nao_finaliza_dispensa_vazia(client):
    """Guarda do serviço: dispensa sem item não finaliza."""
    cod, _l = _unidades(1)
    ida = _bipar(cod, "fe")
    db.executar("DELETE FROM dispensa_avulsa_itens WHERE id_dispensa = ?", (ida,))
    ok, msg = serv.finalizar(ida, "fe")
    assert not ok and "ao menos um item" in msg


def test_depois_de_finalizar_o_proximo_bipe_abre_outra(client):
    cod, _l = _unidades(2)
    ida = _bipar(cod, "ff")
    assert serv.finalizar(ida, "ff")[0]
    nova = _bipar(cod, "ff")
    assert nova != ida, "a dispensa finalizada não pode receber bipe novo"


def test_finalizar_duas_vezes_e_recusado(client):
    cod, _l = _unidades(1)
    ida = _bipar(cod, "fg")
    assert serv.finalizar(ida, "fg")[0]
    ok, msg = serv.finalizar(ida, "fg")
    assert not ok and "já está finalizada" in msg


# ---------------------------------------------------------------- reabrir
def test_reabrir_e_bipar_de_novo(client):
    cod, _l = _unidades(2)
    ida = _bipar(cod, "fh")
    assert serv.finalizar(ida, "fh")[0]
    assert serv.reabrir(ida, "fh", "oi")[0] is False, "motivo curto é recusado"
    ok, msg = serv.reabrir(ida, "fh", "faltou bipar um item")
    assert ok, msg
    assert serv.situacao(ida)["status"] == "aberta"
    assert _bipar(cod, "fh") == ida, "o bipe volta para a dispensa reaberta"
    assert serv.situacao(ida)["qtd_itens"] == 2


def test_nao_reabre_com_outra_aberta(client):
    cod, _l = _unidades(2)
    ida = _bipar(cod, "fi")
    assert serv.finalizar(ida, "fi")[0]
    nova = _bipar(cod, "fi")
    ok, msg = serv.reabrir(ida, "fi", "faltou bipar um item")
    assert not ok and nova in msg


# --------------------------------------------------------------- cancelar
def test_cancelar_devolve_tudo_ao_estoque(client):
    cod, lote = _unidades(3)
    ida = _bipar(cod, "fj")
    _bipar(cod, "fj")
    _bipar(cod, "fj")
    assert db.escalar("SELECT COUNT(*) FROM unidades WHERE nLote = ? AND status = ?",
                      (lote, SAIDA_OUTROS)) == 3
    ok, msg = serv.cancelar(ida, "fj", "o setor desistiu do material")
    assert ok, msg
    assert "3 de 3" in msg
    assert db.escalar("SELECT COUNT(*) FROM unidades WHERE nLote = ? AND status = ?",
                      (lote, EM_ESTOQUE_FARMACIA)) == 3
    assert serv.situacao(ida)["status"] == "cancelada"


def test_cancelar_respeita_item_que_ja_voltou(client):
    cod, lote = _unidades(2)
    ida = _bipar(cod, "fk")
    _bipar(cod, "fk")
    um = db.consultar_um("SELECT id_unidade FROM unidades WHERE nLote = ? LIMIT 1", (lote,))
    assert serv.desfazer(um["id_unidade"], "fk", "bipei por engano")[0]
    ok, msg = serv.cancelar(ida, "fk", "o setor desistiu do material")
    assert ok and "1 de 2" in msg
    assert db.escalar("SELECT COUNT(*) FROM unidades WHERE nLote = ? AND status = ?",
                      (lote, EM_ESTOQUE_FARMACIA)) == 2


def test_cancelar_finalizada_tambem_vale(client):
    cod, lote = _unidades(1)
    ida = _bipar(cod, "fl")
    assert serv.finalizar(ida, "fl")[0]
    ok, msg = serv.cancelar(ida, "fl", "entrega não aconteceu")
    assert ok, msg
    assert db.escalar("SELECT status FROM unidades WHERE nLote = ?", (lote,)) == EM_ESTOQUE_FARMACIA


def test_cancelada_nao_reabre(client):
    cod, _l = _unidades(1)
    ida = _bipar(cod, "fm")
    assert serv.cancelar(ida, "fm", "entrega não aconteceu")[0]
    ok, msg = serv.reabrir(ida, "fm", "quero usar de novo")
    assert not ok and "cancelada" in msg.lower()


# ------------------------------------------------------------ almoxarifado
def test_almoxarifado_tem_a_sua_dispensa(client):
    cod, lote = _unidades(1, na_farmacia=False)
    assert db.escalar("SELECT status FROM unidades WHERE nLote = ?", (lote,)) == EM_ESTOQUE_RECEBIMENTO
    ida = _bipar(cod, "almox1", operacao="saida_outros_almox", farmacia="")
    d = serv.situacao(ida)
    assert d["origem"] == "almoxarifado" and d["origem_rotulo"] == "Almoxarifado"
    assert serv.finalizar(ida, "almox1")[0]
    assert serv.cancelar(ida, "almox1", "o setor desistiu do material")[0]
    assert db.escalar("SELECT status FROM unidades WHERE nLote = ?", (lote,)) == EM_ESTOQUE_RECEBIMENTO


# ------------------------------------------------------------------ telas
def _sessao(farmacia=FARM):
    """Cabeçalho X-Sessao: a farmácia em que a pessoa está trabalhando."""
    import base64
    import json
    return {"X-Sessao": base64.b64encode(
        json.dumps({"farmacia": farmacia}).encode()).decode()}


def test_pela_tela(client, admin_headers):
    cod, _l = _unidades(2)
    cabecalhos = {**admin_headers, **_sessao()}
    r = client.post("/api/bipar", json={
        "operacao": "saida_outros", "codigo": cod, "motivo": "UTI — curativo"},
        headers=cabecalhos)
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["ok"], corpo.get("mensagem")
    assert corpo.get("dispensa"), "a resposta do bipe traz a dispensa para a tela"
    ida = corpo["dispensa"]["id_dispensa"]

    tela = client.get("/api/bipagem/saida_outros", headers=cabecalhos)
    assert tela.status_code == 200 and ida in tela.text

    r = client.post(f"/api/farmacia/dispensa/{ida}/finalizar", headers=cabecalhos)
    assert r.status_code == 200, r.text
    assert serv.situacao(ida)["status"] == "finalizada"

    folha = client.get(f"/api/farmacia/dispensa/{ida}/imprimir", headers=cabecalhos)
    assert folha.status_code == 200
    assert "UTI — curativo" in folha.text and ida in folha.text

    r = client.post(f"/api/farmacia/dispensa/{ida}/cancelar",
                    data={"motivo": "entrega não aconteceu"}, headers=cabecalhos)
    assert r.status_code == 200, r.text
    assert serv.situacao(ida)["status"] == "cancelada"


def test_a_tela_do_almoxarifado_tambem(client, admin_headers):
    cod, _l = _unidades(1, na_farmacia=False)
    ida = _bipar(cod, "admin", operacao="saida_outros_almox", farmacia="")
    r = client.post(f"/api/almoxarifado/dispensa/{ida}/finalizar", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert serv.situacao(ida)["status"] == "finalizada"
    folha = client.get(f"/api/almoxarifado/dispensa/{ida}/imprimir", headers=admin_headers)
    assert folha.status_code == 200 and ida in folha.text
