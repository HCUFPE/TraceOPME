# tests/test_v18_71_zero_a_esquerda_do_gtin.py
"""v18.71: o mesmo GTIN com e sem o zero à esquerda é o mesmo código.

Camila (10/12/2026): "consegui dispensar para a sala, mas a sala não conseguiu
bipar. só que eu fui rastrear a movimentação do material e vi que conseguiu
movimentar para a sala. e vi o estoque desse material na farmácia."

O CASO REAL (FIO GUIA HIDROFILICO 0,35 145CM, AGHU 87578):

    cadastro antigo (35 peças)     06949450401408    <- GTIN-14, da etiqueta
    NF 70779, lote SP1026071408    6949450401408     <- EAN-13, do cEAN da nota

É o MESMO código. Um GTIN-14 é o EAN-13 com um zero à esquerda. Mas, como
texto, "6949450401408" e "06949450401408" são diferentes — e era por texto que
a comparação entre registros era feita.

O QUE A SALA VIU. A consulta ao banco estava certa: ela compara
`gtin(codigo_barras) = gtin(?)`, normaliza os dois lados, e trouxe as 98 peças
do material. Quem derrubou foi `preferir_exatos`, logo depois: das 98 sobraram
as 38 gravadas com 14 dígitos, e as 60 do lote que estava na sala sumiram
ANTES de a etiqueta ser consultada. Daí o sistema avisou que o lote da etiqueta
não existia e ofereceu três lotes que não eram o que estava na mão dela.

Nada se perdeu — o uso acabou sendo registrado à mão. Mas o bipe é a garantia
de que a peça registrada é a peça que entrou no paciente, e aqui ele falhou.

O AGRAVANTE DA ETIQUETA. A etiqueta desse lote põe o campo (10) ANTES do (17),
sem separador. Como o lote é de tamanho variável, ele engole a validade e vira
"SP102607140817290714". O `gs1` já sabe se recuperar disso (devolve
`lote_curto`), mas a recuperação acontece DEPOIS do filtro — com o lote certo
já fora da lista, não havia o que recuperar. Com o zero no lugar, o bipe passa
mesmo com a etiqueta nessa ordem.

NO BANCO DE PRODUÇÃO, no dia: 1.714 peças gravadas com 13 dígitos e 33
combinações material+GTIN com as duas grafias ao mesmo tempo. Cada uma era a
mesma armadilha esperando a sala bipar.

As duas correções:
  1. a comparação entre registros normaliza o GTIN (conserta o que já está
     cadastrado, sem mexer no banco);
  2. a entrada por NF grava o cEAN numérico com 14 dígitos (para a base parar
     de acumular a diferença).
"""
from src.providers.implementations.opme import busca, db, gs1
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA, EM_SALA, UTILIZADO
from src.providers.implementations.opme.services import estoque, fluxo

FARM = "HEMODINAMICA - PDT"
EAN13 = "6949450401408"          # como veio no cEAN da NF 70779
GTIN14 = "06949450401408"        # como está na etiqueta da embalagem
LOTE = "SP1026071408"
# A etiqueta real, com (10) antes de (17) e sem separador.
ETIQUETA = f"01{GTIN14}10{LOTE}17290714"
_n = [0]


def _cadastrar(codigo, lote=LOTE, quantidade="3", nome="FIO GUIA HIDROFILICO 0,35 145CM"):
    _n[0] += 1
    nome = f"{nome} {_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": nome, "codigo_barras": codigo,
        "codigo_aghu": f"8757{_n[0]:03d}", "fornecedor": "SELLMED",
        "marca_fabricante": "APT MEDICAL", "nLote": lote,
        "dVal": "2029-07-14", "quantidade": quantidade,
        "tipo_entrada": "aquisicao_propria"}, "camila71")
    assert ok, m
    return nome


# ------------------------------------------------------ a comparação
def test_as_duas_grafias_do_mesmo_gtin_sao_a_mesma_chave():
    de13 = set(busca.chaves_de_comparacao(EAN13))
    de14 = set(busca.chaves_de_comparacao(GTIN14))
    assert de13 & de14, "o mesmo GTIN com e sem zero deve ter chave em comum"
    assert GTIN14 in de13


def test_codigos_diferentes_continuam_diferentes():
    """A normalização só tira zeros à esquerda — não aproxima códigos distintos."""
    assert not (set(busca.chaves_de_comparacao("06949450401408"))
                & set(busca.chaves_de_comparacao("06949450401409")))
    assert not (set(busca.chaves_de_comparacao("7898912631022"))
                & set(busca.chaves_de_comparacao("6949450401408")))


def test_codigo_com_letras_nao_vira_gtin():
    """Código de texto continua comparado como texto, com a troca de teclado."""
    chaves = busca.chaves_de_comparacao("LT: 610;25 Val. 07;2027")
    assert chaves == busca.chaves_de_codigo("LT: 610;25 Val. 07;2027")


def test_a_etiqueta_inteira_nao_vira_chave_de_codigo():
    """Senão a etiqueta de um produto seria "igual" a qualquer peça dele —
    e a leitura do lote iria junto (o defeito que a v18.23 consertou)."""
    assert GTIN14 not in busca.chaves_de_comparacao(ETIQUETA)


def test_preferir_exatos_nao_descarta_a_mesma_grafia(client):
    """O filtro que derrubou o bipe da Camila."""
    linhas = [{"codigo_barras": EAN13, "numero_serie": "", "id_unidade": "U-1"},
              {"codigo_barras": GTIN14, "numero_serie": "", "id_unidade": "U-2"}]
    ficaram = {l["id_unidade"] for l in busca.preferir_exatos(linhas, GTIN14)}
    assert ficaram == {"U-1", "U-2"}, "as duas grafias são o mesmo código"


# ------------------------------------------------------ a entrada pela nota
def test_a_nota_grava_o_gtin_com_14_digitos():
    assert estoque.cean_utilizavel(EAN13) == GTIN14
    assert estoque.cean_utilizavel(GTIN14) == GTIN14
    assert estoque.cean_utilizavel("SEM GTIN") == ""
    assert estoque.cean_utilizavel("") == ""


def test_a_nota_nao_mexe_em_codigo_que_nao_e_gtin():
    assert estoque.cean_utilizavel("ABC-123") == "ABC-123"


# ------------------------------------------------------ o caso ponta a ponta
def test_a_sala_bipa_a_peca_cadastrada_sem_o_zero(client):
    """O bipe exato que falhou no dia 10/12.

    Sem a correção este teste falha: o filtro por texto derruba a peça antes de
    a etiqueta ser lida.

    O cenário precisa ter OUTRAS peças do mesmo material gravadas com 14
    dígitos — como no banco dela, onde havia 35. É isso que faz
    `preferir_exatos` ter o que preferir; com a peça sozinha ele não filtra
    nada e o defeito não aparece.
    """
    nome = _cadastrar(EAN13, quantidade="1")
    _n[0] += 1
    ok, m = estoque.cadastrar_manual({
        "xProd": nome, "codigo_barras": GTIN14,
        "codigo_aghu": f"8759{_n[0]:03d}", "fornecedor": "SELLMED",
        "marca_fabricante": "APT MEDICAL", "nLote": "SP1024101104",
        "dVal": "2027-10-23", "quantidade": "3",
        "tipo_entrada": "aquisicao_propria"}, "camila71")
    assert ok, m
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE xProd = ?",
                (EM_ESTOQUE_FARMACIA, FARM, nome))

    r = fluxo.bipar(operacao="saida_outros", codigo=ETIQUETA, usuario="camila71",
                    motivo="HEMODINAMICA", farmacia=FARM)
    assert r["ok"], r.get("mensagem")
    assert nome in (r.get("mensagem") or "")
    saiu = db.consultar("SELECT nLote FROM unidades WHERE xProd = ? AND status <> ?",
                        (nome, EM_ESTOQUE_FARMACIA))
    assert [l["nLote"] for l in saiu] == [LOTE], "saiu peça de outro lote"


def test_o_lote_da_etiqueta_e_respeitado(client):
    """A correção não pode fazer o bipe pegar qualquer lote do material.

    Com dois lotes do mesmo produto, a etiqueta tem de escolher o dela.
    """
    _n[0] += 1
    nome = f"FIO GUIA DOIS LOTES {_n[0]}"
    for lote in (LOTE, "SP1025022708"):
        ok, m = estoque.cadastrar_manual({
            "xProd": nome, "codigo_barras": EAN13 if lote == LOTE else GTIN14,
            "codigo_aghu": f"8758{_n[0]:03d}", "fornecedor": "SELLMED",
            "marca_fabricante": "APT MEDICAL", "nLote": lote,
            "dVal": "2029-07-14" if lote == LOTE else "2028-03-02",
            "quantidade": "1", "tipo_entrada": "aquisicao_propria"}, "camila71")
        assert ok, m
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE xProd = ?",
                (EM_ESTOQUE_FARMACIA, FARM, nome))

    r = fluxo.bipar(operacao="saida_outros", codigo=ETIQUETA, usuario="camila71",
                    motivo="HEMODINAMICA", farmacia=FARM)
    assert r["ok"], r.get("mensagem")
    saiu = db.consultar(
        "SELECT nLote FROM unidades WHERE xProd = ? AND status <> ?",
        (nome, EM_ESTOQUE_FARMACIA))
    assert [l["nLote"] for l in saiu] == [LOTE], "saiu o lote errado"


def test_a_etiqueta_fora_de_ordem_ainda_da_o_lote_certo():
    """(10) antes de (17), sem separador: o lote engole a validade."""
    lido = gs1.interpretar(ETIQUETA)
    assert lido["lote"] == "SP102607140817290714"      # o que o leitor manda
    assert lido["lote_curto"] == LOTE                  # o que o gs1 recupera
    assert lido["validade_do_lote"] == "2029-07-14"
