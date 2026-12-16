# tests/test_v18_43_6_robo_lote_mais_proximo_de_vencer.py
"""v18.43.6: na RM, lote que não existe no AGHU → marca o que vence primeiro.

Camila (23/11/2026): "caso o lote não seja encontrado, marcar o que estiver
mais próximo de vencer."

Antes o robô pegava o lote com MAIOR saldo. Agora, entre os lotes disponíveis
no AGHU para aquele material, fica o de validade mais curta — e avisa, para a
pessoa conferir antes de efetivar.
"""
import importlib
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
MOCK = RAIZ / "tests" / "fixtures" / "aghu_mock"


@pytest.fixture()
def robo(monkeypatch):
    sys.path.insert(0, str(RAIZ / "ferramentas" / "robo_nota_aghu"))
    mod = importlib.import_module("robo_nota_aghu")
    rm = importlib.import_module("passos_rm")
    monkeypatch.setattr(mod, "perguntar", lambda msg: "S" if "(S/N)" in msg else "")
    yield mod, rm
    sys.path.pop(0)


def test_ordem_das_validades(robo):
    _mod, rm = robo
    datas = ["31/12/2029", "01/02/2027", "", "15/08/2028"]
    assert sorted(datas, key=rm._data_validade) == ["01/02/2027", "15/08/2028", "31/12/2029", ""]


def test_lote_inexistente_marca_o_que_vence_primeiro(robo):
    """No AGHU: GB2411 (05/03/2027), GB2415 (20/08/2028), GB2413 (31/12/2030).

    O TraceOPME manda um lote que não existe lá. Tem de marcar o GB2411.
    """
    from playwright.sync_api import sync_playwright
    mod, rm = robo
    at = {"prontuario": "22375521", "paciente": "ANA BEATRIZ DA SILVA", "data_br": "12/11/2026"}
    itens = [{"codigo": "401557", "quantidade": 1, "descricao": "CATETER",
              "lotes": [{"lote": "NAOEXISTE9", "validade": "10/10/2029", "quantidade": 1}]}]
    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        pag = nav.new_page()
        pag.goto((MOCK / "rm_casca_validades.html").as_uri())
        pag.wait_for_timeout(300)
        assert rm.lancar(mod, lambda: pag, at, itens) is True
        f2 = next(f for f in pag.frames if f.query_selector('[id="formControleValidade"]'))
        log = f2.evaluate("JSON.stringify(window.LOG)")
        nav.close()
    assert '"GB2411"' in log, f"devia marcar o que vence primeiro; log: {log}"
    assert '"GB2413"' not in log and '"GB2415"' not in log
    texto = "\n".join(mod.LOG)
    assert "NÃO existe no AGHU" in texto
    assert "vence primeiro" in texto and "GB2411" in texto


def test_saldo_vem_antes_da_validade(robo):
    """Quem não dá conta da quantidade não ganha da validade.

    Pedindo 3 unidades: GB2411 e GB2415 têm 1 cada; só o GB2413 (6) atende,
    mesmo sendo o que vence por último.
    """
    from playwright.sync_api import sync_playwright
    mod, rm = robo
    at = {"prontuario": "22375521", "paciente": "ANA BEATRIZ DA SILVA", "data_br": "12/11/2026"}
    itens = [{"codigo": "401557", "quantidade": 3, "descricao": "CATETER",
              "lotes": [{"lote": "NAOEXISTE9", "validade": "", "quantidade": 3}]}]
    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        pag = nav.new_page()
        pag.goto((MOCK / "rm_casca_validades.html").as_uri())
        pag.wait_for_timeout(300)
        assert rm.lancar(mod, lambda: pag, at, itens) is True
        f2 = next(f for f in pag.frames if f.query_selector('[id="formControleValidade"]'))
        log = f2.evaluate("JSON.stringify(window.LOG)")
        nav.close()
    assert '"GB2413"' in log, f"só esse lote atende a quantidade; log: {log}"


def test_lote_que_existe_continua_mandando(robo):
    """A regra nova só vale quando o lote do TraceOPME não está no AGHU."""
    from playwright.sync_api import sync_playwright
    mod, rm = robo
    at = {"prontuario": "22375521", "paciente": "ANA BEATRIZ DA SILVA", "data_br": "12/11/2026"}
    itens = [{"codigo": "401557", "quantidade": 1, "descricao": "CATETER",
              "lotes": [{"lote": "GB2415", "validade": "20/08/2028", "quantidade": 1}]}]
    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        pag = nav.new_page()
        pag.goto((MOCK / "rm_casca_validades.html").as_uri())
        pag.wait_for_timeout(300)
        assert rm.lancar(mod, lambda: pag, at, itens) is True
        f2 = next(f for f in pag.frames if f.query_selector('[id="formControleValidade"]'))
        log = f2.evaluate("JSON.stringify(window.LOG)")
        nav.close()
    assert '"GB2415"' in log and '"GB2411"' not in log
