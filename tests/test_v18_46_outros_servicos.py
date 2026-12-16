# tests/test_v18_46_outros_servicos.py
"""v18.46: "outros serviços" e as opções da dispensa sempre à vista.

Camila (25/11/2026): "na aba de dispensar para outros procedimentos, pode
trocar para 'dispensar para outros serviços'. tem que ter a opção de finalizar
dispensação, cancelar dispensa, adicionar item na dispensa."

As três opções já existiam na 18.44, mas o quadro só aparecia DEPOIS do
primeiro bipe — quem abria a tela não via que existiam. Agora o quadro está
sempre lá: sem dispensa, explicando como começar; com dispensa, com os botões.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA, OPERACOES
from src.providers.implementations.opme.services import estoque, fluxo
from src.providers.implementations.opme.services import saidas_outros as serv

FARM = "HEMODINAMICA - PDT"
_n = [0]


def _unidade():
    _n[0] += 1
    cod, lote = f"78996460{_n[0]:06d}", f"SRV{_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": "MATERIAL PARA OUTRO SERVICO", "codigo_barras": cod,
        "codigo_aghu": f"4460{_n[0]}", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": lote, "dVal": "2031-01-01", "quantidade": "2",
        "tipo_entrada": "aquisicao_propria"}, "almox")
    assert ok, m
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE nLote = ?",
                (EM_ESTOQUE_FARMACIA, FARM, lote))
    return cod


@pytest.mark.parametrize("operacao", ["saida_outros", "saida_outros_almox"])
def test_o_nome_da_operacao(operacao):
    assert OPERACOES[operacao].titulo == "Dispensar para outros serviços"
    assert "outro serviço" in OPERACOES[operacao].ajuda


def test_a_tela_nomeia_outros_servicos(client, admin_headers):
    r = client.get("/api/bipagem/saida_outros", headers=admin_headers)
    assert r.status_code == 200
    assert "Dispensar para outros serviços" in r.text
    assert "outros procedimentos" not in r.text


def test_sem_dispensa_a_tela_nao_traz_nenhuma(client):
    """O quadro vazio é desenhado pela tela; aqui se cobra o dado que o alimenta."""
    from src.controllers.bipagem_controller import _dispensa_da_tela
    quem = {"username": "ninguem.ainda"}
    assert _dispensa_da_tela("saida_outros", quem, FARM) is None
    assert _dispensa_da_tela("saida_outros_almox", quem, "") is None


def test_as_tres_opcoes_na_dispensa_aberta(client):
    cod = _unidade()
    r = fluxo.bipar(operacao="saida_outros", codigo=cod, usuario="srv1",
                    motivo="Ambulatório — curativo", farmacia=FARM)
    assert r["ok"], r.get("mensagem")
    ida = serv.registrar_item(r["item"]["id_unidade"], "srv1", "farmacia",
                              farmacia=FARM, destino="Ambulatório — curativo")
    d = serv.situacao(ida)
    assert d["pode_finalizar"] and d["pode_cancelar"] and not d["pode_reabrir"]

    assert serv.finalizar(ida, "srv1")[0]
    d = serv.situacao(ida)
    assert d["pode_reabrir"] and d["pode_cancelar"] and not d["pode_finalizar"]


def test_adicionar_item_depois_de_finalizar(client):
    """O que ela chamou de "adicionar item na dispensa"."""
    cod = _unidade()
    r = fluxo.bipar(operacao="saida_outros", codigo=cod, usuario="srv2",
                    motivo="UTI — curativo", farmacia=FARM)
    ida = serv.registrar_item(r["item"]["id_unidade"], "srv2", "farmacia",
                              farmacia=FARM, destino="UTI — curativo")
    assert serv.finalizar(ida, "srv2")[0]

    ok, msg = serv.reabrir(ida, "srv2", "faltou bipar um item")
    assert ok, msg
    r2 = fluxo.bipar(operacao="saida_outros", codigo=cod, usuario="srv2",
                     motivo="UTI — curativo", farmacia=FARM)
    assert r2["ok"], r2.get("mensagem")
    assert serv.registrar_item(r2["item"]["id_unidade"], "srv2", "farmacia",
                               farmacia=FARM, destino="UTI — curativo") == ida
    assert serv.situacao(ida)["qtd_itens"] == 2


def test_a_tela_mostra_a_dispensa_aberta(client, admin_headers):
    import base64
    import json
    sessao = {"X-Sessao": base64.b64encode(json.dumps({"farmacia": FARM}).encode()).decode()}
    cab = {**admin_headers, **sessao}
    cod = _unidade()
    r = client.post("/api/bipar", json={"operacao": "saida_outros", "codigo": cod,
                                        "motivo": "Ambulatório — curativo"}, headers=cab)
    assert r.status_code == 200 and r.json()["ok"], r.text
    ida = r.json()["dispensa"]["id_dispensa"]
    tela = client.get("/api/bipagem/saida_outros", headers=cab)
    assert tela.status_code == 200 and ida in tela.text
