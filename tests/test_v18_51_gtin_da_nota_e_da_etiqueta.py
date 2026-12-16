# tests/test_v18_51_gtin_da_nota_e_da_etiqueta.py
"""v18.51: o código da nota fiscal e o da etiqueta são o mesmo produto.

Camila (29/11/2026): "estou com um problema no cadastro por nota fiscal do
material. o número disponibilizado na NF não está batendo com o código de
barras do material."

O caso real (CATGUIA VISTA BRITE 6F, Cordis):

    nota fiscal (cEAN)  10705032020534
    etiqueta da caixa   20705032020531

Parecem códigos diferentes, mas não são. Um GTIN-14 é
`indicador + 12 dígitos + dígito verificador`. Os 12 dígitos do meio
identificam o PRODUTO; o indicador diz o nível de embalagem (0 = a peça,
1 = caixa com N peças, 2 = caixa maior). Como o dígito verificador é calculado
em cima do indicador, dois níveis do mesmo produto não têm nenhum dígito igual
nas pontas — mas o miolo é idêntico:

    peça   0 070503202053 7
    caixa  1 070503202053 4   <- a nota
    caixa  2 070503202053 1   <- a etiqueta

Agora a comparação de código olha esse miolo. Vale para a busca, para a
bipagem e para o cadastro — e resolve de uma vez a lista antiga de cadastros
com "GTIN de caixa", que estava para ser corrigida à mão.
"""
import pytest

from src.providers.implementations.opme import busca, gs1
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA
from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import estoque, fluxo

FARM = "HEMODINAMICA - PDT"
NF = "10705032020534"          # o que veio na nota
CAIXA = "20705032020531"       # o que está na etiqueta da embalagem
PECA = "00705032020537"        # o que estaria na etiqueta da peça
_n = [0]


def _verificador(treze: str) -> str:
    soma = sum(int(d) * (3 if i % 2 == 0 else 1) for i, d in enumerate(treze))
    return str((10 - soma % 10) % 10)


def _familia(nucleo: str) -> dict[str, str]:
    """Os três níveis de embalagem de um mesmo produto, com verificador certo."""
    return {nivel: (nivel + nucleo + _verificador(nivel + nucleo)) for nivel in "012"}


def _nucleo_novo() -> str:
    """Um produto só deste teste — os testes dividem o mesmo banco."""
    _n[0] += 1
    return f"7705032{_n[0]:05d}"


def _cadastrar(codigo, nome="CATGUIA VISTA BRITE 6F 670 AR1", quantidade="3"):
    _n[0] += 1
    ok, m = estoque.cadastrar_manual({
        "xProd": f"{nome} {_n[0]}", "codigo_barras": codigo,
        "codigo_aghu": f"6701{_n[0]:02d}", "fornecedor": "CORDIS",
        "marca_fabricante": "CORDIS", "nLote": f"18598439-{_n[0]}",
        "dVal": "2029-05-31", "quantidade": quantidade,
        "tipo_entrada": "aquisicao_propria"}, "camila51")
    assert ok, m
    return f"{nome} {_n[0]}"


# ------------------------------------------------------------ o núcleo
def test_o_nucleo_do_gtin():
    assert gs1.nucleo_do_gtin(NF) == "070503202053"
    assert gs1.nucleo_do_gtin(CAIXA) == "070503202053"
    assert gs1.nucleo_do_gtin(PECA) == "070503202053"
    # EAN-13 da peça (sem o indicador) tem o mesmo núcleo
    assert gs1.nucleo_do_gtin("0705032020537") == "070503202053"
    # etiqueta GS1 inteira também
    assert gs1.nucleo_do_gtin(f"(01){CAIXA}(17)290531(10)18598439") == "070503202053"


def test_o_que_nao_e_gtin_nao_tem_nucleo():
    """Código com letras continua sendo comparado pelo texto, como antes."""
    assert gs1.nucleo_do_gtin("LT: 410/25") == ""
    assert gs1.nucleo_do_gtin("") == ""
    assert gs1.nucleo_do_gtin(None) == ""
    assert gs1.nucleo_do_gtin("1234567") == ""        # curto demais para GTIN


def test_numero_de_14_digitos_que_nao_e_gtin_nao_casa_pelo_miolo():
    """A garantia vem do dígito verificador.

    Num GTIN o último dígito é calculado a partir dos outros treze, então dois
    produtos diferentes nunca têm o mesmo miolo com verificador válido. Num
    número de 14 dígitos qualquer (código interno, digitado à mão, um dígito
    trocado) essa garantia não existe — e casar pelo miolo juntaria materiais
    sem relação nenhuma. Nesse caso a comparação continua sendo pelo texto.
    """
    assert gs1.nucleo_do_gtin("78994480000001") == ""
    assert gs1.nucleo_do_gtin("78994480000002") == ""
    assert gs1.verificador_valido(NF) and gs1.verificador_valido(CAIXA)
    assert not gs1.verificador_valido("78994480000001")


# ------------------------------------------------------------ o caso da Camila
def test_cadastrado_pela_nota_e_achado_pela_etiqueta(client):
    nome = _cadastrar(NF)
    for rotulo, codigo in (("etiqueta da caixa", CAIXA),
                           ("etiqueta da peça", PECA),
                           ("etiqueta GS1 inteira", f"(01){CAIXA}(17)290531(10)18598439")):
        achadas = estoque.buscar_unidades(codigo, "")
        assert any(l["xProd"] == nome for l in achadas), f"não achou pela {rotulo}"


def test_a_bipagem_tambem_acha(client):
    nome = _cadastrar(NF, quantidade="2")
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE xProd = ?",
                (EM_ESTOQUE_FARMACIA, FARM, nome))
    r = fluxo.bipar(operacao="saida_outros", codigo=CAIXA, usuario="camila51",
                    motivo="UTI", farmacia=FARM)
    assert r["ok"], r.get("mensagem")
    assert nome in (r.get("mensagem") or "")


def test_vale_no_sentido_contrario(client):
    """Cadastrado pela etiqueta, achado pelo código da nota."""
    fam = _familia(_nucleo_novo())
    nome = _cadastrar(fam["2"])
    assert any(l["xProd"] == nome for l in estoque.buscar_unidades(fam["1"], ""))


def test_o_codigo_de_caixa_deixa_de_ser_um_cadastro_a_corrigir(client):
    """A lista antiga de cadastros com GTIN de caixa passa a funcionar sozinha."""
    fam = _familia(_nucleo_novo())
    nome = _cadastrar(fam["1"])                  # indicador 1 = caixa
    assert any(l["xProd"] == nome for l in estoque.buscar_unidades(fam["0"], ""))


# ------------------------------------------------------------ o que NÃO pode acontecer
def test_produto_diferente_nao_entra(client):
    """Só o nível de embalagem pode mudar — o miolo tem de ser o mesmo."""
    fam = _familia(_nucleo_novo())
    outra = _familia(_nucleo_novo())
    nosso = _cadastrar(fam["1"])
    estranho = _cadastrar(outra["1"], nome="PRODUTO SEM RELACAO")
    nomes = {l["xProd"] for l in estoque.buscar_unidades(fam["2"], "")}
    assert nosso in nomes
    assert estranho not in nomes, "produto sem relação apareceu na busca"


def test_um_digito_diferente_no_miolo_ja_e_outro_produto(client):
    nucleo = _nucleo_novo()
    fam = _familia(nucleo)
    vizinho = _familia(nucleo[:-1] + str((int(nucleo[-1]) + 1) % 10))
    nosso = _cadastrar(fam["1"])
    quase = _cadastrar(vizinho["1"], nome="QUASE IGUAL")
    nomes = {l["xProd"] for l in estoque.buscar_unidades(fam["2"], "")}
    assert nosso in nomes
    assert quase not in nomes, "um dígito diferente no miolo já é outro produto"


def test_codigo_com_letras_continua_exato(client):
    """A tolerância é só de GTIN: texto continua tendo de bater."""
    _cadastrar("ETIQUETA-TEXTO-51A", nome="MATERIAL DE TEXTO")
    assert not estoque.buscar_unidades("ETIQUETA-TEXTO-51B", "")
