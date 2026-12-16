# tests/test_v18_49_codigo_com_espaco.py
"""v18.49: código com espaço (e com troca de teclado) não era encontrado.

Camila (25/11/2026), etiqueta do EQUIPO VIA PUMP: "cadastrei esse material e o
leitor leu isso: LTÇ 4107;25 Val. 07;2027. na hora de pesquisar, não
encontrei."

Dois defeitos, os dois reproduzidos com essa etiqueta:

1) ESPAÇOS — no cadastro o código é gravado sem espaço nenhum
   (`gs1.codigo_de_busca` tira), mas a busca procurava o texto COM os espaços
   dentro do código gravado SEM eles. Nunca batia. Pior: o caminho da busca
   por texto era o único que não tinha a comparação de igualdade de código
   (v18.41) — e é justamente por ele que passa um código assim, que não é
   etiqueta GS1.

2) TECLADO — o leitor dela está configurado como teclado americano num Windows
   ABNT2: onde a etiqueta diz "/" ele manda ";", e onde diz ":" ele manda "Ç".
   O mesmo código lido por um leitor configurado certo ficaria diferente
   caractere por caractere. Agora ";"/"/"" e "Ç"/":" valem um pelo outro na
   igualdade de código — nunca na busca por parte do texto.
"""
import pytest

from src.providers.implementations.opme import busca, db
from src.providers.implementations.opme.services import estoque

LIDO = "LTÇ 4107;25 Val. 07;2027"
_n = [0]


def _cadastrar(codigo, lote="410/25"):
    _n[0] += 1
    ok, m = estoque.cadastrar_manual({
        "xProd": f"EQUIPO VIA PUMP PARA BOMBA {_n[0]}", "codigo_barras": codigo,
        "codigo_aghu": f"4929{_n[0]:03d}", "fornecedor": "VIA MEDICAL",
        "marca_fabricante": "VIA MEDICAL", "nLote": f"{lote}-{_n[0]}",
        "dVal": "2027-07-31", "quantidade": "1",
        "tipo_entrada": "aquisicao_propria"}, "camila49")
    assert ok, m
    return codigo


# ------------------------------------------------------------ o caso da Camila
def test_a_etiqueta_do_equipo_via_pump_e_encontrada(client):
    _cadastrar(LIDO)
    achadas = estoque.buscar_unidades(LIDO, "ativos")
    assert achadas, "bipar a mesma etiqueta do cadastro tem de achar o material"
    assert "EQUIPO VIA PUMP" in achadas[0]["xProd"]


def test_o_codigo_e_gravado_sem_espacos(client):
    """A causa: cadastro grava sem espaço, busca procurava com espaço."""
    _cadastrar(LIDO)
    guardados = [l["codigo_barras"] for l in
                 db.consultar("SELECT codigo_barras FROM unidades WHERE codigo_aghu LIKE '4929%'")]
    assert any(" " not in g and g.startswith("LTÇ") for g in guardados)


def test_com_ou_sem_espaco_da_no_mesmo(client):
    _cadastrar(LIDO)
    com = estoque.buscar_unidades(LIDO, "ativos")
    sem = estoque.buscar_unidades(LIDO.replace(" ", ""), "ativos")
    assert com and sem
    assert [l["id_unidade"] for l in com] == [l["id_unidade"] for l in sem]


def test_e_codigo_cadastrado_enxerga_o_codigo_com_espaco(client):
    """Sem isto o sistema trata o código como etiqueta GS1 (defeito da 18.43.1)."""
    _cadastrar(LIDO)
    assert busca.e_codigo_cadastrado(LIDO)
    assert busca.e_codigo_cadastrado(LIDO.replace(" ", ""))


# ------------------------------------------------------------ troca de teclado
def test_leitor_americano_e_leitor_abnt2_acham_o_mesmo(client):
    certo = _cadastrar("LT: 710/25 Val. 07/2027", lote="710/25")
    torto = "LTÇ 710;25 Val. 07;2027"
    de_la = estoque.buscar_unidades(torto, "ativos")
    de_ca = estoque.buscar_unidades(certo, "ativos")
    assert de_la and de_ca
    assert {l["id_unidade"] for l in de_la} == {l["id_unidade"] for l in de_ca}


def test_a_troca_vale_nos_dois_sentidos(client):
    torto = _cadastrar("LTÇ 810;25 Val. 07;2027", lote="810/25")
    certo = "LT: 810/25 Val. 07/2027"
    assert estoque.buscar_unidades(certo, "ativos"), "cadastrado torto, procurado certo"
    assert estoque.buscar_unidades(torto, "ativos")


def test_as_chaves_de_codigo(client):
    assert busca.chaves_de_codigo("  ab c ") == ["ABC"]
    assert busca.chaves_de_codigo("") == []
    assert busca.chaves_de_codigo("LT: 1/2") == ["LT:1/2", "LTÇ1;2"]
    assert busca.chaves_de_codigo("7894900011517") == ["7894900011517"]


# ------------------------------------------------------------ o que NÃO pode mudar
def test_a_troca_de_teclado_nao_vale_para_busca_por_parte_do_texto(client):
    """Só a igualdade de código aceita a troca — senão a busca vira adivinhação."""
    _cadastrar("CODIGO-SEM-PONTUACAO-49")
    assert not estoque.buscar_unidades("ÇÇÇÇÇ", "ativos")


def test_codigo_parecido_continua_sem_aparecer(client):
    """"abc" não pode trazer "abc2" (regra da preferir_exatos)."""
    _cadastrar("VIAPUMP49A")
    _cadastrar("VIAPUMP49A2")
    achadas = estoque.buscar_unidades("VIAPUMP49A", "ativos")
    assert len(achadas) == 1
    assert achadas[0]["codigo_barras"] == "VIAPUMP49A"


def test_busca_por_nome_continua_trazendo_tudo(client):
    _cadastrar("NOMEBUSCA49A")
    _cadastrar("NOMEBUSCA49B")
    achadas = estoque.buscar_unidades("EQUIPO VIA PUMP PARA BOMBA", "ativos")
    assert len(achadas) >= 2
