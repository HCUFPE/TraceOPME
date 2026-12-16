# tests/test_v18_57_painel_cabe_na_tela.py
"""v18.57: o quadro do pedido não pode exigir barra de rolagem.

Camila (30/11/2026): "O espaço ficou muito grande para encontrar a opção
confirmar e os outros itens. tem que ficar passando a barra."

A causa fui eu: na v18.51 a linha do pedido ganhou mais dois botões ("falta no
estoque" e "não é OPME"), e eles ficavam numa coluna da tabela marcada com
`white-space: nowrap`. Três botões lado a lado, mais o formulário de associar
material (select + motivo + confirmar), empurravam a tabela inteira para fora
da tela — e o "confirmar" ficava escondido atrás da barra.

Agora as ações saíram da coluna e ocupam uma linha própria, de largura inteira,
onde quebram sozinhas. Medido no navegador antes e depois, na largura real da
coluna da tela de bipagem (587 px): antes a tabela pedia 649 px e precisava de
barra; depois pede 587 e não precisa.
"""
import re

import pytest

ARQUIVO = "frontend/src/components/opme/SolicitacaoPainel.vue"


@pytest.fixture()
def painel():
    return open(ARQUIVO, encoding="utf-8").read()


def test_a_coluna_de_acoes_nao_existe_mais(painel):
    """Os botões saíram da 6ª coluna; o cabeçalho tem 5."""
    cabecalho = painel[painel.index("<thead>"):painel.index("</thead>")]
    colunas = re.findall(r"<th[ >]", cabecalho)
    assert len(colunas) == 5, cabecalho
    assert "<th></th>" not in cabecalho, "a coluna vazia das ações tem de ter saído"


def test_as_acoes_ficam_numa_linha_de_largura_inteira(painel):
    assert 'colspan="5"' in painel
    assert 'class="acoes-linha"' in painel
    assert 'colspan="6"' not in painel, "sobrou um colspan do tempo das 6 colunas"


def test_nada_de_nowrap_segurando_a_tabela(painel):
    """Era o `white-space: nowrap` da célula que obrigava a barra."""
    bloco = painel[painel.index("<tbody>"):painel.index("</tbody>")]
    # sobra um só: o da coluna "Situação", que são rótulos curtos ("atendido",
    # "aguardando farmácia") e não esticam a tabela
    assert bloco.count("nowrap") == 1, [l.strip() for l in bloco.splitlines() if "nowrap" in l]
    acoes = bloco[bloco.index('class="acoes-linha"'):]
    assert "nowrap" not in acoes, "a linha das ações não pode voltar a ter nowrap"


def test_os_botoes_podem_quebrar_o_rotulo(painel):
    """Sem isto, "falta no estoque" fica cortado quando o espaço aperta."""
    estilo = painel[painel.index("<style scoped>"):]
    assert ".acoes-linha" in estilo
    assert re.search(r"\.acoes-linha \.botao\s*\{[^}]*white-space:\s*normal", estilo), estilo


def test_o_formulario_de_associar_cabe_na_largura(painel):
    """O select e o motivo não podem exigir 22rem + 15rem lado a lado."""
    assert "flex:2 1 22rem" not in painel
    assert "flex:1 1 15rem" not in painel
    assert "min-width:0" in painel


def test_os_tres_botoes_da_farmacia_continuam_la(painel):
    """A arrumação não pode ter levado embora o que a v18.51 acrescentou."""
    for pedaco in ("marcar atendido", "falta no estoque", "não é OPME",
                   "sem_estoque", "nao_opme", "confirmar"):
        assert pedaco in painel, pedaco
