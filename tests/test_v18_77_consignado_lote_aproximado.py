"""v18.77 — busca aproximada de lote exclusiva para RM de OPME consignado.

No AGHU, lotes de OPME consignado costumam ser cadastrados com a dimensão do
stent/balão/prótese junto ao número do lote (ex.: '(3.5X18) 93220207043',
'D 18.0(TGR401S6)', '2.75X33MM93150107009'), enquanto o TraceOPME guarda o
lote limpo da etiqueta ('93220207043', 'TGR401S6', '93150107009').

A busca por aproximação vale APENAS para a RM de consignado; OPME próprio,
material hospitalar e medicamento mantêm exatamente o comportamento anterior.
"""

import importlib
import sys
from pathlib import Path

import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import nota_consumo as nc
from tests.test_v18_66_conferencia_do_uso import HEMO, SALA, _atendimento, _peca

RAIZ = Path(__file__).resolve().parents[1]
ROBO_DIR = str(RAIZ / "ferramentas" / "robo_nota_aghu")


@pytest.fixture()
def rm_mod(monkeypatch):
    if ROBO_DIR not in sys.path:
        sys.path.insert(0, ROBO_DIR)
    mod = importlib.import_module("robo_nota_aghu")
    rm = importlib.import_module("passos_rm")
    monkeypatch.setattr(mod, "perguntar", lambda msg: "S" if "(S/N)" in msg else "")
    monkeypatch.setattr(mod, "ARGS", None)
    mod.LOG.clear()
    yield mod, rm


def _usar(codigo: str, aghu: str, lote: str, ida: str, consignado: bool = False) -> None:
    from src.providers.implementations.opme.services import fluxo
    _peca(codigo, aghu=aghu, lote=lote, farmacia=HEMO)
    if consignado:
        db.executar("UPDATE unidades SET tipo_entrada = 'consignado' WHERE codigo_barras = ?", (codigo,))
    assert fluxo.bipar(operacao="registrar_uso", codigo=codigo, usuario=SALA["username"],
                       id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]


# ------------------------------------------------ servidor marca só consignado
def test_servidor_marca_lote_aproximado_apenas_para_consignado(client):
    ida = _atendimento(unidade=HEMO)
    _usar("07899100991001", "401845", "93220207043", ida, consignado=True)
    _usar("07899100991002", "87631", "SP5325112731", ida, consignado=False)

    itens_consig = nc.itens_do_documento(ida, "consignado")
    itens_opme = nc.itens_do_documento(ida, "rm")
    assert len(itens_consig) == 1 and itens_consig[0].get("lote_aproximado") is True
    assert len(itens_opme) == 1 and not itens_opme[0].get("lote_aproximado")


# ------------------------------------------------ padrões reais do AGHU HC-UFPE
@pytest.mark.parametrize("lote_trace, lote_aghu, nivel_esperado", [
    ("93220207043", "(3.5X18) 93220207043", 1),       # medida antes com espaço
    ("21760057039", "(2.25X15)21760057039", 1),       # medida antes colada
    ("TGR401S6", "D 18.0(TGR401S6)", 1),              # lote dentro dos parênteses
    ("19782", "(D20.5)0000019782", 1),                # zeros à esquerda
    ("220817562", "1 220817562", 1),                  # prefixo separado por espaço
    ("93150107009", "2.75X33MM93150107009", 2),       # medida colada sem parênteses
    ("93150107009", "(2.75X33)9315010700", 2),        # truncado pelo limite de 20 chars
    ("93220207043", "(3.5X18) 93220207048", 3),       # 1 dígito trocado na digitação
])
def test_padroes_reais_de_lote_consignado_no_aghu(rm_mod, lote_trace, lote_aghu, nivel_esperado):
    _, rm = rm_mod
    brutos = {"0": "(4 X 18) 93270115023", "1": lote_aghu, "2": "(2.5X15) 21800199019"}
    validades = {"0": "01/03/2027", "1": "15/08/2028", "2": "30/12/2029"}
    saldos = {"0": 2.0, "1": 1.0, "2": 3.0}

    ri, nivel, score = rm._buscar_lote_aproximado(lote_trace, "15/08/2028", 1, brutos, validades, saldos, set())
    assert ri == "1", f"esperava casar '{lote_trace}' com '{lote_aghu}', veio ri={ri} (nivel={nivel}, score={score})"
    assert nivel == nivel_esperado


def test_exato_sem_parenteses_vence_serial_vizinho(rm_mod):
    """Com 93220207042 e 93220207043 na tabela, nível 1 escolhe o 043 exato."""
    _, rm = rm_mod
    brutos = {"0": "(3.5X18) 93220207042", "1": "(3.5X18) 93220207043"}
    validades = {"0": "01/03/2027", "1": "15/08/2028"}
    saldos = {"0": 5.0, "1": 1.0}

    ri, nivel, _ = rm._buscar_lote_aproximado("93220207043", "", 1, brutos, validades, saldos, set())
    assert ri == "1" and nivel == 1


def test_lote_totalmente_diferente_nao_casa_por_engano(rm_mod):
    _, rm = rm_mod
    brutos = {"0": "(4 X 18) 93270115023", "1": "(2.5X15) 21800199019"}
    validades = {"0": "01/03/2027", "1": "15/08/2028"}
    saldos = {"0": 2.0, "1": 2.0}

    ri, nivel, _ = rm._buscar_lote_aproximado("93220207043", "15/08/2028", 1, brutos, validades, saldos, set())
    assert ri is None and nivel == 0


# ------------------------------------------------ ponta a ponta na tela mockada
TABELA_EFETIVACAO = """
<html><body>
<form id="formControleValidade">
  <table><tbody id="sdTableItemRequisicaoMaterial:resultList_data">
    <tr data-ri="0">
      <td><div class="ui-radiobutton-box"></div></td>
      <td>0401845 - STENT CORONARIO</td>
      <td><input type="text" id="sdTableItemRequisicaoMaterial:resultList:0:qtdeEntregue" value=""></td>
    </tr>
  </tbody></table>
  <table><tbody id="tabelaControleValidade:resultList_data">
    <tr data-ri="0">
      <td><input type="checkbox" id="chk0"><div class="ui-chkbox-box" onclick="document.getElementById('chk0').checked=true"></div></td>
      <td>(4 X 18) 93270115023</td><td>MARCA</td><td>01/03/2027</td><td>2</td>
    </tr>
    <tr data-ri="1">
      <td><input type="checkbox" id="chk1"><div class="ui-chkbox-box" onclick="document.getElementById('chk1').checked=true"></div></td>
      <td>(3.5X18) 93220207043</td><td>MARCA</td><td>20/08/2028</td><td>1</td>
    </tr>
  </tbody></table>
</form>
</body></html>
"""


def test_marcar_lotes_usa_aproximacao_so_no_consignado(rm_mod, monkeypatch):
    """Exercita `marcar_lotes` ponta a ponta (sem depender do Playwright):
    - Consignado casa '(3.5X18) 93220207043' (ri=1) em vez do que vence primeiro (ri=0).
    - OPME comum NÃO faz aproximação e mantém a regra original (vence primeiro, ri=0).
    """
    mod, rm = rm_mod
    cliques: list[str] = []

    class FakeLoc:
        def __init__(self, seletor: str):
            self.seletor = seletor

        @property
        def first(self):
            return self

        def count(self):
            return 1

        def is_checked(self):
            return False

        def click(self, **_kw):
            cliques.append(self.seletor)

    class FakeFrame:
        def locator(self, seletor: str):
            return FakeLoc(seletor)

    fake_frame = FakeFrame()
    linhas_itens = [{"ri": "0", "celulas": ["", "0401845 - STENT CORONARIO", "1"]}]
    linhas_lotes = [
        {"ri": "0", "celulas": ["", "(4 X 18) 93270115023", "MARCA", "01/03/2027", "2"]},
        {"ri": "1", "celulas": ["", "(3.5X18) 93220207043", "MARCA", "20/08/2028", "1"]},
    ]

    def fake_linhas(_f, seletor: str):
        if "sdTableItemRequisicaoMaterial" in seletor:
            return linhas_itens
        if "tr[data-ri='0']" in seletor:
            return [linhas_lotes[0]]
        if "tr[data-ri='1']" in seletor:
            return [linhas_lotes[1]]
        return linhas_lotes

    monkeypatch.setattr(rm, "_esperar_efetivacao", lambda _m, _p: fake_frame)
    monkeypatch.setattr(rm, "_achar", lambda _m, _p, _id: fake_frame)
    monkeypatch.setattr(rm, "_linhas", fake_linhas)
    monkeypatch.setattr(rm, "_quantidade_do_item", lambda _m, _f, _ri, _q: True)
    monkeypatch.setattr(mod, "esperar_ajax", lambda _f: None)
    monkeypatch.setattr(mod, "checar_erros", lambda _f, _e: True)

    item_base = {
        "codigo": "401845", "quantidade": 1, "descricao": "STENT CORONARIO",
        "lotes": [{"lote": "93220207043", "validade": "20/08/2028", "quantidade": 1}],
    }

    # 1) Consignado: deve marcar tr[data-ri='1'] ('(3.5X18) 93220207043')
    cliques.clear()
    mod.LOG.clear()
    problemas_c = rm.marcar_lotes(mod, lambda: fake_frame, [dict(item_base, lote_aproximado=True)])
    assert any("tr[data-ri='1']" in c for c in cliques), cliques
    assert not any("tr[data-ri='0'] .ui-chkbox" in c for c in cliques), cliques
    assert any("lote aproximado (consignado)" in l for l in mod.LOG)
    assert problemas_c == []

    # 2) OPME comum: NÃO faz aproximação -> marca tr[data-ri='0'] (vence primeiro)
    cliques.clear()
    mod.LOG.clear()
    problemas_n = rm.marcar_lotes(mod, lambda: fake_frame, [dict(item_base)])
    assert any("tr[data-ri='0'] .ui-chkbox" in c for c in cliques), cliques
    assert not any("tr[data-ri='1']" in c for c in cliques), cliques
    assert any("NÃO existe no AGHU" in l for l in mod.LOG)
    assert len(problemas_n) == 1


def test_efetivacao_usa_aproximacao_no_consignado_e_nao_no_opme_comum(rm_mod):
    playwright = pytest.importorskip("playwright.sync_api")
    mod, rm = rm_mod
    item_base = {
        "codigo": "401845", "quantidade": 1, "descricao": "STENT CORONARIO",
        "lotes": [{"lote": "93220207043", "validade": "20/08/2028", "quantidade": 1}],
    }
    with playwright.sync_playwright() as pw:
        nav = pw.chromium.launch()
        try:
            # 1) Consignado: casa '(3.5X18) 93220207043' (chk1) em vez do que vence primeiro (chk0)
            pag = nav.new_page()
            pag.set_content(TABELA_EFETIVACAO)
            rm.marcar_lotes(mod, lambda: pag, [dict(item_base, lote_aproximado=True)])
            assert pag.locator("#chk1").is_checked()
            assert not pag.locator("#chk0").is_checked()
            assert any("lote aproximado (consignado)" in l for l in mod.LOG)

            # 2) OPME comum (não consignado): NÃO faz aproximação → marca o que vence primeiro (chk0)
            mod.LOG.clear()
            pag2 = nav.new_page()
            pag2.set_content(TABELA_EFETIVACAO)
            rm.marcar_lotes(mod, lambda: pag2, [dict(item_base)])
            assert pag2.locator("#chk0").is_checked()
            assert not pag2.locator("#chk1").is_checked()
            assert any("NÃO existe no AGHU" in l for l in mod.LOG)
        finally:
            nav.close()
