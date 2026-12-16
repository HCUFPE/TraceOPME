"""v18.77 — o robô lança as quatro RMs, não só duas.

Camila (13/12/2026): "preciso que me ajude com o robo. não está funcionando
para lançar a RM de medicamento."

O QUE ACONTECIA. A v18.67 separou o lançamento em cinco documentos — a nota de
consumo e QUATRO RMs, uma por natureza de material, que é como o AGHU separa a
requisição. O robô ficou com a lista de antes, que só conhecia "consumo", "rm"
e "caixa". Então "medicamento" e "consignado" não batiam em nenhum caminho de
RM e caíam no fluxo da planilha de nota fiscal: em vez de abrir a requisição no
AGHU, o robô pedia uma planilha.

Como o robô roda no computador de quem lança e não é importado pelo servidor, o
único jeito de pegar essa divergência é comparar os dois lados — é o que este
arquivo faz. Se nascer um sexto documento no servidor e ninguém avisar o robô,
a suíte reprova aqui.
"""
import ast
import re
from pathlib import Path

from src.providers.implementations.opme.services.nota_consumo import DOCUMENTOS, TIPOS_RM

ROBO = Path(__file__).resolve().parents[1] / "ferramentas" / "robo_nota_aghu" / "robo_nota_aghu.py"


def _constante(nome: str):
    """Lê a constante do robô sem importar o módulo (ele depende do Playwright)."""
    arvore = ast.parse(ROBO.read_text(encoding="utf-8"))
    for no in arvore.body:
        if isinstance(no, ast.Assign) and any(
                isinstance(a, ast.Name) and a.id == nome for a in no.targets):
            return ast.literal_eval(no.value)
    raise AssertionError(f"{nome} não existe no robô")


def test_o_robo_conhece_os_mesmos_documentos_do_servidor():
    assert set(_constante("DOCUMENTOS")) == set(DOCUMENTOS), (
        "servidor e robô têm de conhecer os mesmos documentos — foi essa "
        "diferença que impediu a RM de medicamento de ser lançada")


def test_o_robo_trata_as_quatro_rms_como_rm():
    assert tuple(_constante("TIPOS_RM")) == tuple(TIPOS_RM)
    assert "medicamento" in _constante("TIPOS_RM")
    assert "consignado" in _constante("TIPOS_RM")


def test_cada_documento_tem_a_sua_pergunta():
    perguntas = _constante("DOCUMENTOS")
    assert "MEDICAMENTOS" in perguntas["medicamento"]
    assert "CONSIGNADOS" in perguntas["consignado"]
    assert "MATERIAL HOSPITALAR" in perguntas["caixa"]
    # Cada uma precisa dizer o que vai ser lançado: a pessoa confirma no escuro
    # se a pergunta for igual para todos.
    assert len(set(perguntas.values())) == len(perguntas)


def test_nenhum_documento_cai_no_caminho_da_planilha_de_nf():
    """O portão de entrada do robô decide entre documento e planilha de NF."""
    codigo = ROBO.read_text(encoding="utf-8")
    portao = re.search(r"if ARGS\.tipo in ([^:]+):\n\s+main_consumo", codigo)
    assert portao, "não achei o portão de entrada do robô"
    assert portao.group(1).strip() == "DOCUMENTOS", (
        "o portão tem de usar a lista única; lista escrita à mão foi o que "
        "deixou medicamento e consignado de fora")


def test_o_robo_nao_tem_mais_lista_de_tipos_escrita_a_mao():
    codigo = ROBO.read_text(encoding="utf-8")
    corpo = codigo[codigo.index("def main_consumo"):]
    assert '("rm", "caixa")' not in corpo
    assert '("consumo", "rm", "caixa")' not in codigo
