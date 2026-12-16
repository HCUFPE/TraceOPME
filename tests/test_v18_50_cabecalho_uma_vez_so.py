# tests/test_v18_50_cabecalho_uma_vez_so.py
"""v18.50: o cabeçalho da RM é preenchido UMA vez, não a cada item.

Camila (25/11/2026): "tá preenchendo o cabeçalho a cada inserção da requisição
de material. só precisa uma única vez."

O robô refazia o cabeçalho inteiro sempre que, logo depois de gravar um item,
algum campo parecesse vazio ou o campo Material ainda estivesse bloqueado —
quase sempre era só a página do AGHU terminando de recarregar.

Além do retrabalho, havia um risco sério que só apareceu ao reproduzir: ao
repetir o cabeçalho o robô refazia o VÍNCULO DO ATENDIMENTO e escolhia sozinho
— num paciente com mais de um atendimento ele pegava outro, trocando o
atendimento da RM no meio do lançamento.

Aqui o simulador faz o que o AGHU real faz: perde um campo do cabeçalho a cada
item gravado.
"""
import importlib
import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
MOCK = RAIZ / "tests" / "fixtures" / "aghu_mock"

# o AGHU perde o Almoxarifado depois de gravar cada item
PERDE_CAMPO = """(() => {
  const b = document.getElementById("btGravarItem:button");
  const antes = b.onclick;
  b.onclick = (e) => { antes(e); limpa("sbAlmoxarifado"); };
})()"""


@pytest.fixture()
def robo():
    sys.path.insert(0, str(RAIZ / "ferramentas" / "robo_nota_aghu"))
    mod = importlib.import_module("robo_nota_aghu")
    rm = importlib.import_module("passos_rm")
    yield mod, rm
    sys.path.pop(0)


def _rodar(mod, rm, itens, perder_campo=True):
    from playwright.sync_api import sync_playwright
    respostas = iter(["", "2"])          # ENTER (tela aberta) · atendimento nº 2
    mod.perguntar = lambda msg: ("S" if "(S/N)" in msg else next(respostas, ""))
    at = {"prontuario": "22068662", "paciente": "", "unidade": "HEMODINAMICA"}
    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        pag = nav.new_page()
        pag.goto((MOCK / "rm_casca_vazia.html").as_uri())
        pag.wait_for_timeout(300)
        f1 = next(f for f in pag.frames if f.query_selector('[id="formItens"]'))
        f1.evaluate('fixa("sbCCReq","31011")')   # CA Requisição: a pessoa escolhe
        if perder_campo:
            f1.evaluate(PERDE_CAMPO)
        ok = rm.incluir_itens(mod, lambda: pag, at, itens)
        f1 = next(f for f in pag.frames if f.query_selector('[id="formItens"]'))
        log = json.loads(f1.evaluate("JSON.stringify(window.LOG)"))
        nav.close()
    return ok, log


ITENS = [{"codigo": "24870", "quantidade": 1, "lotes": []},
         {"codigo": "401557", "quantidade": 2, "lotes": []}]


def test_o_atendimento_e_vinculado_uma_unica_vez(robo):
    """O pior do defeito: refazer o vínculo podia trocar o atendimento da RM."""
    mod, rm = robo
    ok, log = _rodar(mod, rm, ITENS)
    assert ok is True
    vinculos = [l for l in log if l[0] == "atd"]
    assert len(vinculos) == 1, f"vinculou {len(vinculos)} vezes: {vinculos}"
    assert vinculos[0][1] == "2750001", "e tem de ser o atendimento escolhido pela pessoa"


def test_o_cabecalho_automatico_roda_uma_vez_so(robo):
    mod, rm = robo
    mod.LOG.clear()
    _ok, _log = _rodar(mod, rm, ITENS)
    assert "\n".join(mod.LOG).count("Preenchendo o cabeçalho") == 1


def test_repoe_so_o_campo_perdido(robo):
    """Repor o Almoxarifado sim; reescrever CA Aplicação e o resto, não."""
    mod, rm = robo
    _ok, log = _rodar(mod, rm, ITENS)
    cabecalho = [l for l in log if l[0] == "cab" and l[1] != "sbMaterial"]
    almox = [l for l in cabecalho if l[1] == "sbAlmoxarifado"]
    aplicacao = [l for l in cabecalho if l[1] == "sbCCAplicacao"]
    assert len(almox) == 2, "o campo perdido é reposto a cada vez que o AGHU o apaga"
    # 34309 vem do próprio vínculo do AGHU; 31047 é a correção do robô — uma vez cada
    assert [l[2] for l in aplicacao] == ["34309", "31047"]
    assert len([l for l in cabecalho if l[1] == "sbCCReq"]) == 1


def test_sem_o_aghu_perder_nada_nao_ha_reposicao(robo):
    """O caso normal: nada a repor entre um item e outro."""
    mod, rm = robo
    ok, log = _rodar(mod, rm, ITENS, perder_campo=False)
    assert ok is True
    assert len([l for l in log if l[0] == "atd"]) == 1
    assert len([l for l in log if l[0] == "cab" and l[1] == "sbAlmoxarifado"]) == 1
    assert [l for l in log if l[0] == "item"] == [["item", "24870", "1"],
                                                  ["item", "401557", "2"]]


def test_os_itens_entram_todos_mesmo_com_o_aghu_perdendo_campo(robo):
    """A reposição existe para a RM não travar — isso não pode ter se perdido."""
    mod, rm = robo
    ok, log = _rodar(mod, rm, ITENS)
    assert ok is True
    assert [l for l in log if l[0] == "item"] == [["item", "24870", "1"],
                                                  ["item", "401557", "2"]]
