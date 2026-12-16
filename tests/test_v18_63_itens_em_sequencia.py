# tests/test_v18_63_itens_em_sequencia.py
"""v18.63 — depois do cabeçalho, os itens da RM entram em sequência.

Camila (03/12/2026): "a cada inserção de um item na RM, ele considera preencher
o cabeçalho. e não é assim. depois que preenche uma vez, todos os itens são
adicionados em sequência."

Ela mandou a tela do robô: a partir do segundo material, cada item vinha com

    O campo Material ainda está bloqueado.
    Faça à mão NESTA ORDEM: prontuário -> Buscar -> selecione o atendimento...

item após item, com a RM funcionando do outro lado.

A CAUSA. Gravar um item recarrega a tela inteira do AGHU (JSF, não é ajax).
Enquanto recarrega, o campo Material fica desabilitado e os campos do
cabeçalho aparentam estar vazios. O robô esperava 400 ms, via isso e concluía
que o cabeçalho tinha se perdido — então chamava a pessoa. E não adiantava
repor: a CA Requisição é o único campo que o robô não tem como preencher (quem
escolhe é a pessoa), então ele pedia socorro a cada material.

A CORREÇÃO. Com um item JÁ na RM o cabeçalho está provado: a única pergunta
entre um item e outro é se dá para digitar o próximo material — e o robô
espera isso de verdade, até 20 segundos. Se faltar campo mesmo, o AGHU recusa
o gravar com "campo obrigatório", e esse caminho já existia.

Aqui o simulador faz o que o AGHU real faz: depois de gravar, bloqueia o campo
Material e esvazia o cabeçalho por 2,5 segundos.
"""
import importlib
import json
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
MOCK = RAIZ / "tests" / "fixtures" / "aghu_mock"

# A tela recarregando: Material bloqueado e cabeçalho "vazio" por um instante.
TELA_RECARREGANDO = """(() => {
  const bases = ["sbCCReq", "sbCCAplicacao", "sbAlmoxarifado"];
  const b = document.getElementById("btGravarItem:button");
  const antes = b.onclick;
  b.onclick = (e) => {
    antes(e);
    const mat = q("sbMaterial:sbMaterial:suggestion_input");
    const campos = bases.map((x) => q(x + ":" + x + ":suggestion_input"));
    const guardados = campos.map((i) => i.value);
    mat.disabled = true;
    campos.forEach((i) => { i.value = ""; });
    setTimeout(() => {
      campos.forEach((i, k) => { i.value = guardados[k]; });
      mat.disabled = false;
    }, 2500);
  };
})()"""

ITENS = [{"codigo": "24870", "quantidade": 1, "lotes": []},
         {"codigo": "401557", "quantidade": 2, "lotes": []}]


@pytest.fixture()
def robo():
    """O módulo do robô, com `perguntar` e `esperar_voce` devolvidos no fim.

    O módulo é o mesmo objeto para a sessão inteira de testes: deixar um dublê
    para trás muda o que a suíte seguinte responde ao robô.
    """
    sys.path.insert(0, str(RAIZ / "ferramentas" / "robo_nota_aghu"))
    mod = importlib.import_module("robo_nota_aghu")
    rm = importlib.import_module("passos_rm")
    guardados = (mod.perguntar, mod.esperar_voce)
    try:
        yield mod, rm
    finally:
        mod.perguntar, mod.esperar_voce = guardados
        sys.path.pop(0)


def _rodar(mod, rm, itens, recarregando=True):
    """Roda a inclusão de itens e devolve (ok, log do AGHU, nº de socorros)."""
    from playwright.sync_api import sync_playwright
    # Aqui o `esperar_voce` é substituído (para contar os socorros), então ele
    # não consome mais o ENTER de "tela aberta": sobra só a escolha do atendimento.
    respostas = iter(["2"])              # atendimento nº 2 da lista
    socorros = []
    mod.perguntar = lambda msg: ("S" if "(S/N)" in msg else next(respostas, ""))
    mod.esperar_voce = lambda msg: socorros.append(msg)
    at = {"prontuario": "22068662", "paciente": "", "unidade": "HEMODINAMICA"}
    with sync_playwright() as pw:
        nav = pw.chromium.launch()
        pag = nav.new_page()
        pag.goto((MOCK / "rm_casca_vazia.html").as_uri())
        pag.wait_for_timeout(300)
        f1 = next(f for f in pag.frames if f.query_selector('[id="formItens"]'))
        f1.evaluate('fixa("sbCCReq","31011")')   # CA Requisição: a pessoa escolhe
        if recarregando:
            f1.evaluate(TELA_RECARREGANDO)
        ok = rm.incluir_itens(mod, lambda: pag, at, itens)
        f1 = next(f for f in pag.frames if f.query_selector('[id="formItens"]'))
        log = json.loads(f1.evaluate("JSON.stringify(window.LOG)"))
        nav.close()
    # A primeira chamada é sempre a instrução de abrir a tela da RM — essa é
    # a combinação de sempre. O que não pode haver é socorro ENTRE os itens.
    entre_itens = [m for m in socorros if "faça o login" not in m.lower()]
    return ok, log, entre_itens


# --------------------------------------------------------- o caso da Camila
def test_os_itens_entram_sem_pedir_o_cabecalho_de_novo(robo):
    """O defeito do print: a partir do 2º item, socorro a cada material."""
    mod, rm = robo
    mod.LOG.clear()
    ok, log, socorros = _rodar(mod, rm, ITENS)
    assert ok is True
    assert [l for l in log if l[0] == "item"] == [["item", "24870", "1"],
                                                  ["item", "401557", "2"]]
    assert socorros == [], f"pediu socorro {len(socorros)} vez(es): {socorros}"
    texto = "\n".join(mod.LOG)
    assert "Faça à mão" not in texto
    assert "campo Material ainda está bloqueado" not in texto


def test_o_cabecalho_automatico_roda_uma_vez_so(robo):
    mod, rm = robo
    mod.LOG.clear()
    _rodar(mod, rm, ITENS)
    assert "\n".join(mod.LOG).count("Preenchendo o cabeçalho") == 1


def test_o_atendimento_continua_sendo_vinculado_uma_vez_so(robo):
    """Trava da v18.50: refazer o vínculo podia trocar o atendimento da RM."""
    mod, rm = robo
    _ok, log, _s = _rodar(mod, rm, ITENS)
    vinculos = [l for l in log if l[0] == "atd"]
    assert len(vinculos) == 1 and vinculos[0][1] == "2750001"


def test_a_ca_requisicao_nao_e_reescrita(robo):
    """O robô não tem código para esse campo — e não pode inventar um."""
    mod, rm = robo
    _ok, log, _s = _rodar(mod, rm, ITENS)
    assert len([l for l in log if l[0] == "cab" and l[1] == "sbCCReq"]) == 1


def test_o_item_nao_e_dado_como_pulado_por_pressa(robo):
    """A lista de itens é redesenhada no recarregamento.

    Conferir uma vez só dava "não apareceu nos itens da RM" para material que
    tinha entrado — foi o que aconteceu com o 87545 no print da Camila.
    """
    mod, rm = robo
    mod.LOG.clear()
    _rodar(mod, rm, ITENS)
    assert "não apareceu nos itens da RM" not in "\n".join(mod.LOG)


# ------------------------------------------------------ o que não pode mudar
def test_sem_atraso_nenhum_segue_igual(robo):
    """A tela respondendo na hora: nada muda para quem já usava."""
    mod, rm = robo
    ok, log, socorros = _rodar(mod, rm, ITENS, recarregando=False)
    assert ok is True and socorros == []
    assert [l for l in log if l[0] == "item"] == [["item", "24870", "1"],
                                                  ["item", "401557", "2"]]
    assert len([l for l in log if l[0] == "atd"]) == 1
