# tests/test_v18_49_1_bateria_de_espacos.py
"""v18.49.1: a bateria de etiquetas com espaço — busca E bipagem.

Camila (25/11/2026): "qualquer outra etiqueta com espaço já consegue
identificar?"

Em vez de responder de memória, passei uma bateria. Os espaços estavam
resolvidos nos dois caminhos. Mas apareceu uma falha que a v18.49 não tinha
pegado: a TROCA DE TECLADO funcionava na busca e NÃO na bipagem.

Motivo: a bipagem não usa `busca.condicao`. Ela procura a unidade por
`gtin(codigo_barras) = gtin(?)`, que trata o código como número/GTIN — e para
um código de texto isso não cobre a troca ";"/"/" e "Ç"/":". Resultado: a tela
de Consultas achava o material e a bipagem dizia "Código não encontrado", o
pior dos dois mundos.

Esta bateria roda os mesmos casos pelos dois caminhos, sempre juntos, para que
nenhum conserto futuro valha só para um deles.
"""
import pytest

from src.providers.implementations.opme.services import estoque, fluxo

# (nome do caso, como foi CADASTRADO, como foi LIDO depois)
CASOS = [
    ("espaço simples no meio",        "ABC 12345",              "ABC 12345"),
    ("cadastrado com, lido sem",      "ABC 22345",              "ABC22345"),
    ("cadastrado sem, lido com",      "ABC32345",               "ABC 32345"),
    ("vários espaços",                "LT 410 25 VAL 07 2027",  "LT 410 25 VAL 07 2027"),
    ("espaço + barra",                "LT: 510/25 Val. 07/2027", "LT: 510/25 Val. 07/2027"),
    ("espaço + troca de teclado",     "LT: 610/25 Val. 07/2027", "LTÇ 610;25 Val. 07;2027"),
    ("troca de teclado sem espaço",   "LT:710/25",              "LTÇ710;25"),
    ("tabulação no lugar do espaço",  "ABC 42345",              "ABC\t42345"),
    ("espaço sobrando nas pontas",    "ABC52345",               "  ABC52345  "),
    ("espaço duplo",                  "ABC  62345",             "ABC 62345"),
    ("só números com espaço",         "7896181917441",          "789 618 191 7441"),
    ("minúscula + espaço",            "equipo via 777",         "EQUIPO VIA 777"),
]


@pytest.mark.parametrize("nome,cadastro,leitura",
                         CASOS, ids=[c[0] for c in CASOS])
def test_a_etiqueta_e_achada_na_busca_e_na_bipagem(client, nome, cadastro, leitura):
    produto = f"MATERIAL DA BATERIA 491 {CASOS.index((nome, cadastro, leitura))}"
    ok, m = estoque.cadastrar_manual({
        "xProd": produto, "codigo_barras": cadastro,
        "codigo_aghu": f"4910{CASOS.index((nome, cadastro, leitura)):02d}",
        "fornecedor": "F", "marca_fabricante": "M",
        "nLote": f"LOTE491{CASOS.index((nome, cadastro, leitura))}",
        "dVal": "2030-01-01", "quantidade": "1",
        "tipo_entrada": "aquisicao_propria"}, "bat491")
    assert ok, m

    achadas = estoque.buscar_unidades(leitura, "ativos")
    assert any(l["xProd"] == produto for l in achadas), f"busca não achou: {nome}"

    r = fluxo.bipar(operacao="saida_outros_almox", codigo=leitura, usuario="bat491",
                    motivo="teste da bateria", farmacia="")
    assert r["ok"], f"bipagem não achou ({nome}): {r.get('mensagem')}"
    assert produto in (r.get("mensagem") or ""), f"bipou outro material ({nome})"


def test_a_bipagem_e_a_busca_nao_podem_discordar(client):
    """O pior dos mundos: a Consultas acha e a bipagem diz que não existe."""
    ok, m = estoque.cadastrar_manual({
        "xProd": "MATERIAL DA CONCORDANCIA 491", "codigo_barras": "LT: 910/25",
        "codigo_aghu": "491099", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": "LOTE491X", "dVal": "2030-01-01", "quantidade": "1",
        "tipo_entrada": "aquisicao_propria"}, "bat491b")
    assert ok, m
    torto = "LTÇ 910;25"
    pela_busca = any(l["xProd"] == "MATERIAL DA CONCORDANCIA 491"
                     for l in estoque.buscar_unidades(torto, "ativos"))
    r = fluxo.bipar(operacao="saida_outros_almox", codigo=torto, usuario="bat491b",
                    motivo="teste", farmacia="")
    assert pela_busca is bool(r["ok"]), (
        f"busca={pela_busca} e bipagem={r['ok']} — os dois caminhos têm de concordar")
