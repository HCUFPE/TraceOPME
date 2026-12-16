"""v18.74 — código que não é GS1 tem de ser achado assim mesmo.

Camila (12/12/2026):

    "21ABC-99, 101001040200015400181, 10706;26 ou aqueles com caracteres
    diferentes é exatamente o que é lido pelo leitor quando eu aponto ou para o
    código de barras ou para a etiqueta. Então quando for dispensado pelas
    farmácias ou usado na sala ou recebido como não utilizado eles vão bipar a
    etiqueta e vai ter que associar exatamente o que está sendo bipado. vai ter
    que encontrar de toda forma. independente se não é gs1.

     106348(STG0902-26A) esse formato é quando o material não tem nenhum código
     de barras e o sistema gera. vai ter que achar também."

A REGRA. O que está gravado como código de barras de uma peça é o código dela.
Bipar esse mesmo texto tem de achar a peça — seja GS1, seja o código interno
que o próprio almoxarifado imprime, seja um número que por acaso começa com os
dígitos de um identificador GS1.

ONDE JÁ VALIA. Nas telas de operação — dispensar, usar, devolver, remessa,
caixa de consignado — todas passam por `busca.interpretar`, que desde a v18.43.1
não lê como etiqueta um texto que está gravado como código de alguma unidade.
Conferido peça a peça no banco de produção de 12/12/2026 (10.309 peças): zero
falhas.

ONDE NÃO VALIA, e esta versão conserta:

 1. O CADASTRO. Ali a peça ainda não existe, então aquela trava não pode ser
    usada — e um código comum começando com 10/11/17/21 era lido como etiqueta,
    preenchendo o LOTE EM BRANCO com a sobra do código ("10706;26" virava lote
    "706;26"). Nasciam lotes que nenhuma embalagem reproduz.

 2. O CÓDIGO INTERNO `AGHU(LOTE)`, que o próprio sistema gera para material sem
    código de barras de fábrica: "106348(STG0902-26A)" era lido como lote
    "6348(STG0902-26A)".

 3. A TELA DE ESTOQUE, que lia o termo buscado direto pelo gs1: procurando o
    código real "10706;26" ela mostrava a peça certa e, junto, o aviso falso de
    que aquele lote não estava naquela farmácia.
"""
from src.providers.implementations.opme import busca, db, gs1
from src.providers.implementations.opme.services import estoque, etiquetas

# Os quatro casos que ela citou, verbatim.
INTERNO = "106348(STG0902-26A)"      # gerado pelo sistema: AGHU(LOTE)
NUMERICO = "101001040200015400181"   # código de fábrica que começa com "10"
TECLADO = "10706;26"                 # SET DE MANGUEIRAS, AGHU 403331
SERIE = "21ABC-99"
# E duas etiquetas de verdade, que NÃO podem parar de funcionar.
SECUNDARIA = "172808211075825082227X"
COMPLETA = "(01)07898716350372(17)290311(10)130325"


# ------------------------------------------------- o parser
def test_codigo_interno_nao_e_etiqueta():
    assert gs1.interpretar(INTERNO) is None


def test_qualquer_codigo_com_parentese_no_meio_nao_e_etiqueta():
    """A regra é do formato, não da lista de casos conhecidos."""
    assert gs1.interpretar("403331(1070626)") is None
    assert gs1.interpretar("24350(SP1026071408)") is None


def test_o_formato_gerado_pelo_sistema_cai_nessa_regra():
    """Se o gerador mudar de formato, este teste avisa."""
    codigo = etiquetas.gerar_codigo_interno("106348", "STG0902-26A")
    assert codigo == INTERNO
    assert gs1.interpretar(codigo) is None


def test_etiqueta_de_verdade_continua_sendo_lida():
    completa = gs1.interpretar(COMPLETA)
    assert completa["gtin"] == "07898716350372" and completa["lote"] == "130325"
    secundaria = gs1.interpretar(SECUNDARIA)
    assert secundaria["lote"] == "75825082227X" and secundaria["validade"] == "2028-08-21"


def test_a_etiqueta_do_fio_guia_nao_regrediu():
    """A correção da v18.71 continua de pé."""
    lido = gs1.interpretar("010694945040140810SP102607140817290714")
    assert lido["gtin"] == "06949450401408"
    assert lido["lote_curto"] == "SP1026071408"
    assert set(busca.chaves_de_comparacao("6949450401408")) & \
           set(busca.chaves_de_comparacao("06949450401408"))


# ------------------------------------------------- o cadastro
def test_cadastro_nao_inventa_lote_a_partir_do_codigo(client):
    """O lote em branco continuava em branco — e a pessoa digita o certo."""
    for codigo in (INTERNO, NUMERICO, TECLADO, SERIE):
        dados = estoque.limpar_codigo_do_formulario(
            {"codigo_barras": codigo, "codigo_aghu": "403331"})
        assert dados["codigo_barras"] == codigo, f"{codigo} foi alterado"
        assert not texto_de(dados.get("nLote")), f"{codigo} inventou o lote {dados.get('nLote')!r}"


def test_cadastro_continua_desmontando_etiqueta_de_verdade(client):
    completa = estoque.limpar_codigo_do_formulario({"codigo_barras": COMPLETA})
    assert completa["codigo_barras"] == "07898716350372"
    assert completa["nLote"] == "130325"

    secundaria = estoque.limpar_codigo_do_formulario({"codigo_barras": SECUNDARIA})
    assert secundaria["codigo_barras"] == SECUNDARIA, "sem GTIN, o código fica como foi bipado"
    assert secundaria["nLote"] == "75825082227X"


def test_cadastro_nao_sobrescreve_o_lote_digitado(client):
    dados = estoque.limpar_codigo_do_formulario(
        {"codigo_barras": SECUNDARIA, "nLote": "LOTE-DA-MAO"})
    assert dados["nLote"] == "LOTE-DA-MAO"


def test_aviso_falso_de_codigo_sem_produto_sumiu(client):
    """"Este código traz só validade e lote" era falso para código comum."""
    def avisos(codigo):
        return " ".join(estoque.avisos_do_cadastro(
            {"codigo_barras": codigo, "codigo_aghu": "403331", "nLote": "X1"}))
    assert "só validade e lote" not in avisos(TECLADO)
    assert "só validade e lote" not in avisos(INTERNO)
    assert "só validade e lote" in avisos(SECUNDARIA), "para etiqueta de verdade o aviso vale"


# ------------------------------------------------- a tela de estoque
def test_a_busca_do_estoque_nao_avisa_lote_errado(client):
    """Buscando o código real da peça, nenhum aviso de lote."""
    codigo = "10777;74"
    _peca_com_codigo(codigo, aghu="403341", lote="1070626C")
    r = estoque.estoque_consolidado_detalhado("em_estoque_farmacia", codigo, FARM)
    assert r["linhas"], "a peça tem de aparecer"
    assert not r["aviso"], f"aviso indevido: {r['aviso']}"


def test_a_busca_do_estoque_ainda_avisa_quando_o_lote_e_de_outro(client):
    """A proteção da v18.23 continua: etiqueta de verdade de um lote que não
    está nesta farmácia tem de avisar, em vez de mostrar outro lote calado."""
    _peca_com_codigo("07899999999991", aghu="403999", lote="LOTE-A")
    r = estoque.estoque_consolidado_detalhado(
        "em_estoque_farmacia", "(01)07899999999991(17)300402(10)LOTE-B", FARM)
    assert r["aviso"], "o lote LOTE-B não está aqui e isso precisa aparecer"


# ------------------------------------------------- as operações
def test_bipar_o_codigo_interno_acha_a_peca(client):
    """O caso dela: material sem código de fábrica, QR gerado pelo sistema."""
    from src.providers.implementations.opme.services import fluxo
    _peca_com_codigo(INTERNO, aghu="106348", lote="STG0902-26A")
    r = fluxo.bipar(operacao="saida_outros", codigo=INTERNO, usuario="camila74",
                    motivo="HEMODINAMICA", farmacia=FARM)
    assert r["ok"], r.get("mensagem")


def test_bipar_codigo_que_comeca_com_10_acha_a_peca(client):
    from src.providers.implementations.opme.services import fluxo
    # Código próprio deste teste, com a mesma forma do real ("10" + ";" do
    # teclado): o `10706;26` da Camila já é usado em test_v18_43_1, e o banco
    # dos testes é compartilhado.
    codigo = "10888;74"
    _peca_com_codigo(codigo, aghu="403340", lote="1070626B")
    r = fluxo.bipar(operacao="saida_outros", codigo=codigo, usuario="camila74",
                    motivo="HEMODINAMICA", farmacia=FARM)
    assert r["ok"], r.get("mensagem")


def test_bipar_codigo_que_comeca_com_21_acha_a_peca(client):
    from src.providers.implementations.opme.services import fluxo
    _peca_com_codigo(SERIE, aghu="403332", lote="L74A")
    r = fluxo.bipar(operacao="saida_outros", codigo=SERIE, usuario="camila74",
                    motivo="HEMODINAMICA", farmacia=FARM)
    assert r["ok"], r.get("mensagem")


# ------------------------------------------------- apoio
FARM = "HEMODINAMICA - PDT"
_n = [0]


def texto_de(valor) -> str:
    return str(valor or "").strip()


def _peca_com_codigo(codigo: str, *, aghu: str, lote: str) -> str:
    _n[0] += 1
    ok, mensagem = estoque.cadastrar_manual({
        "xProd": f"MATERIAL 74 {_n[0]}", "codigo_barras": codigo,
        "codigo_aghu": aghu, "fornecedor": "FORN 74",
        "marca_fabricante": "MARCA 74", "nLote": lote,
        "dVal": "2030-01-31", "quantidade": "1",
        "tipo_entrada": "aquisicao_propria"}, "camila74")
    assert ok, mensagem
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE codigo_aghu = ? AND nLote = ?",
                ("em_estoque_farmacia", FARM, aghu, lote))
    return codigo


# ------------------------------------------------- a conferência das etiquetas
def test_conferencia_aprova_cadastro_bom(client):
    """Peça com GTIN normal e lote próprio não tem o que conferir."""
    from src.providers.implementations.opme.services import conferencia_etiquetas as ce
    _peca_com_codigo("07899999999922", aghu="403950", lote="LOTE-OK-74")
    achados = [a for a in ce.conferir()["achados"] if a["codigo_aghu"] == "403950"]
    assert achados == []


def test_o_qr_do_manual_acha_o_item_e_nao_e_erro(client):
    """Camila (12/12/2026): "isso é o que apareceu ao bipar o único qr que tinha
    na caixa. então eu quero que associe esse texto ao relativo item."

    O leitor troca ":" por "Ç" e "/" por ";". Esse texto É o código daquele
    item: tem de achar, e não pode ser tratado como cadastro errado.
    """
    from src.providers.implementations.opme.services import conferencia_etiquetas as ce
    from src.providers.implementations.opme.services import fluxo
    qr = "httpsÇ;;exemplo.com;ifu;74"
    _peca_com_codigo(qr, aghu="403951", lote="LOTE-74-A")
    _peca_com_codigo(qr, aghu="403951", lote="LOTE-74-B")

    # A conferência vem primeiro: ela olha o que está EM CIRCULAÇÃO, e bipar
    # abaixo tira uma peça do estoque.
    resultado = ce.conferir()
    assert [a for a in resultado["achados"] if a["codigo_aghu"] == "403951"] == [], \
        "o QR da caixa não é erro de cadastro"
    grupos = [g for g in resultado["escolha_por_validade"] if g["codigo_aghu"] == "403951"]
    assert len(grupos) == 1, "mas a tela mostra onde o código não distingue o lote"
    assert sorted(grupos[0]["lotes"]) == ["LOTE-74-A", "LOTE-74-B"]

    # O QR acha o material. Como o mesmo QR vem nas caixas dos dois lotes, o
    # sistema mostra os dois e pergunta qual está na mão — que é o certo: o
    # código não distingue, e adivinhar poria o lote errado no prontuário.
    # O que ele NÃO faz é dizer "não encontrado".
    r = fluxo.bipar(operacao="saida_outros", codigo=qr, usuario="camila74",
                    motivo="HEMODINAMICA", farmacia=FARM)
    assert r.get("escolha"), f"o QR da caixa tem de achar o item: {r.get('mensagem')}"
    assert len(r["opcoes"]) == 2
    assert not r.get("lote_nao_encontrado")

    # E escolhendo o lote, registra.
    confirmado = fluxo.bipar(operacao="saida_outros", codigo=qr, usuario="camila74",
                             motivo="HEMODINAMICA", farmacia=FARM,
                             id_unidade=r["opcoes"][0]["id_unidade"])
    assert confirmado["ok"], confirmado.get("mensagem")


def test_qr_de_um_lote_so_nem_pergunta(client):
    from src.providers.implementations.opme.services import fluxo
    qr = "httpsÇ;;exemplo.com;ifu;74b"
    _peca_com_codigo(qr, aghu="403954", lote="LOTE-74-UNICO")
    r = fluxo.bipar(operacao="saida_outros", codigo=qr, usuario="camila74",
                    motivo="HEMODINAMICA", farmacia=FARM)
    assert r["ok"], r.get("mensagem")


def test_gtin_em_varios_lotes_nao_e_problema(client):
    """Um GTIN identifica o PRODUTO — cobrir vários lotes é o normal.

    Marcar isso como problema enterraria o sinal de verdade: no banco de
    produção de 12/12/2026 eram 4.596 peças caindo aqui à toa.
    """
    from src.providers.implementations.opme.services import conferencia_etiquetas as ce
    _peca_com_codigo("07899999999939", aghu="403952", lote="LOTE-74-C")
    _peca_com_codigo("07899999999939", aghu="403952", lote="LOTE-74-D")
    resultado = ce.conferir()
    assert [a for a in resultado["achados"] if a["codigo_aghu"] == "403952"] == []
    assert [g for g in resultado["escolha_por_validade"] if g["codigo_aghu"] == "403952"] == []


def test_a_conferencia_nao_altera_nada(client):
    from src.providers.implementations.opme.services import conferencia_etiquetas as ce
    _peca_com_codigo("07899999999946", aghu="403953", lote="LOTE-74-E")
    antes = db.consultar("SELECT id_unidade, status, nLote, codigo_barras FROM unidades ORDER BY id_unidade")
    ce.conferir()
    depois = db.consultar("SELECT id_unidade, status, nLote, codigo_barras FROM unidades ORDER BY id_unidade")
    assert [dict(l) for l in antes] == [dict(l) for l in depois]


# ------------------------------------------------- o LOTE também não é etiqueta
def test_lote_legitimo_que_comeca_com_digitos_de_AI_nao_e_mutilado():
    """Mesma raiz do código, no campo Lote.

    Um lote de fábrica como "1070626B" começa com "10", que em GS1 é o
    identificador de lote. O cadastro lia isso como etiqueta e gravava
    "70626B" — um lote que a embalagem não tem, e que nenhuma leitura acharia
    depois.
    """
    assert gs1.lote_limpo("1070626B") == "1070626B"
    assert gs1.lote_limpo("10SP2026") == "10SP2026"
    assert gs1.lote_limpo("21ABC-99") == "21ABC-99"
    assert gs1.lote_limpo("170425A") == "170425A"


def test_etiqueta_colada_no_campo_lote_continua_sendo_limpa():
    """A proteção da v18.25 continua: quem bipa a etiqueta dentro do campo Lote."""
    assert gs1.lote_limpo("(10)N24SNAAN") == "N24SNAAN"
    assert gs1.lote_limpo("LOTE: SP11250314005") == "SP11250314005"
    assert gs1.lote_limpo("(01)07898716350372(17)290311(10)130325") == "130325"


def test_o_lote_digitado_chega_inteiro_ao_banco(client):
    """Ponta a ponta: o que a pessoa digita é o que fica gravado."""
    _peca_com_codigo("07899999999953", aghu="403960", lote="1070626B")
    gravado = db.escalar("SELECT nLote FROM unidades WHERE codigo_aghu = ?", ("403960",))
    assert gravado == "1070626B"
