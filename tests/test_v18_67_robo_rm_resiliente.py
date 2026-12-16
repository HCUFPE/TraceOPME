"""v18.67 — o robô da RM não pode quebrar quando o AGHU redesenha a tela.

Os dois erros que a Camila mandou (08/12/2026) são o mesmo problema:
  ElementHandle.query_selector_all: Protocol error (DOM.describeNode): Cannot
    find context with specified id
  ElementHandle.inner_text: Execution context was destroyed, most likely
    because of a navigation

O robô guardava uma <tr> e ia ler a <td> dela depois que o JSF do AGHU já
tinha trocado a tabela. Aqui a tela é redesenhada de propósito no meio da
leitura, para provar que a leitura nova aguenta.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ferramentas" / "robo_nota_aghu"))
import passos_rm  # noqa: E402

playwright = pytest.importorskip("playwright.sync_api")

TABELA = """
<html><body>
<table><tbody id="formItens:sdTableItemRequisicaoMaterial:resultList_data">
  <tr data-ri="0"><td><div class="ui-radiobutton-box"></div></td>
      <td>0090632 - KIT CIRURGICO DESCARTAVEL</td><td>1</td></tr>
  <tr data-ri="1"><td><div class="ui-radiobutton-box"></div></td>
      <td>0022115 - LUVAS ESTEREIS 7,5</td><td>2</td></tr>
</tbody></table>
</body></html>
"""

SELETOR = "tbody[id$='sdTableItemRequisicaoMaterial:resultList_data'] > tr"


@pytest.fixture(scope="module")
def pagina():
    with playwright.sync_playwright() as p:
        navegador = p.chromium.launch()
        pag = navegador.new_page()
        yield pag
        navegador.close()


def test_le_a_tabela_inteira_de_uma_vez(pagina):
    pagina.set_content(TABELA)
    linhas = passos_rm._linhas(pagina, SELETOR)
    assert [l["ri"] for l in linhas] == ["0", "1"]
    assert "KIT CIRURGICO DESCARTAVEL" in linhas[0]["celulas"][1]
    assert passos_rm._codigo_da_linha(" | ".join(linhas[1]["celulas"])).lstrip("0") == "22115"


def test_aguenta_a_tabela_trocada_no_meio_da_leitura(pagina):
    """O AGHU redesenha a tabela entre uma linha e outra."""
    pagina.set_content(TABELA)
    pagina.evaluate("""() => {
        const corpo = document.querySelector('tbody');
        const antigo = corpo.innerHTML;
        corpo.innerHTML = '';          // some com tudo...
        corpo.innerHTML = antigo;      // ...e redesenha, como o JSF faz
    }""")
    linhas = passos_rm._linhas(pagina, SELETOR)
    assert len(linhas) == 2


def test_aguenta_navegacao(pagina):
    """Depois de navegar, a leitura reencontra o frame em vez de estourar."""
    pagina.set_content(TABELA)
    estado = {"navegou": False}

    def achar_frame():
        if not estado["navegou"]:
            estado["navegou"] = True
            pagina.set_content(TABELA)  # nova navegação: o documento anterior morre
        return pagina

    linhas = passos_rm._linhas(achar_frame, SELETOR)
    assert len(linhas) == 2


def test_reconhece_os_erros_transitorios_do_aghu():
    for mensagem in (
        "Protocol error (DOM.describeNode): Cannot find context with specified id",
        "Execution context was destroyed, most likely because of a navigation",
        "Frame was detached",
    ):
        assert passos_rm._e_transitorio(Exception(mensagem)), mensagem
    assert not passos_rm._e_transitorio(Exception("Timeout 30000ms exceeded"))


def test_erro_de_verdade_nao_vira_lista_vazia_silenciosa():
    """_resiliente repassa o que não for troca de tela."""
    with pytest.raises(ValueError):
        passos_rm._resiliente(object(), lambda _f: (_ for _ in ()).throw(ValueError("de verdade")))
