# tests/test_v18_60_bipar_o_segundo_codigo.py
"""v18.60 — o 2º código de barras vale em TODA conferência bipando.

Camila (01/12/2026), com o FIO GUIA Abbott Hi-Torque Command ES na mão,
conferindo o recebimento de uma dispensação: "BIPEI ESSE. E O CÓDIGO
CADASTRADO FOI ESSE." — a tela respondeu "O código 17270831105090272916693
não está nesta dispensação", com as 6 unidades do lote 5090272 na lista.

    1º  (01) 08717648176685                      <- o produto
    2º  (17) 270831 (10) 5090272 (91) 6693       <- validade + lote + nº da peça

Na v18.58 isso foi consertado na conferência de devolução do paciente. Mas o
mesmo defeito estava em OUTRAS QUATRO telas, porque cada uma tinha sua própria
cópia da comparação — todas só pelo texto do código:

    * recebimento da dispensação pela sala      (dispensacoes.identificar)
    * conferência do envio na farmácia          (remessas.identificar)
    * retorno da caixa da sala                  (caixas_sala.identificar_item)
    * ciência dos não utilizados                (devolucoes.identificar_bip)
    * não utilizados do paciente                (fechamento.identificar_sobra)

Agora as cinco passam pelo mesmo `busca.conferir_bipado`. Este arquivo cobre
as cinco com a etiqueta real da foto, e cobre também o que NÃO pode mudar:
bipar código de outra lista continua recusado.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA, EM_ESTOQUE_RECEBIMENTO
from src.providers.implementations.opme.services import (atendimentos, caixas, caixas_sala,
                                                         devolucoes, dispensacoes, estoque,
                                                         fechamento, fluxo, remessas)
from src.providers.implementations.opme.utils import hoje_iso

FARM = "HEMODINAMICA - PDT"
_envios_abertos: list[str] = []


@pytest.fixture(autouse=True)
def _fechar_envios():
    """Os testes compartilham um banco só, e outras suítes conferem o total de
    envios a receber. O que este arquivo abre, este arquivo cancela."""
    yield
    while _envios_abertos:
        remessas.cancelar(_envios_abertos.pop(), "almox1", "fim do teste")

SALA = {"username": "admin", "nome": "Administrador", "papel": "admin"}
XPROD = "FIO GUIA 0,14 DE TROCA, CORPO STIFF, HIDROFILICO, PARA USO PERIFERICO."
GTIN = "08717648176685"          # 1º código de barras da embalagem
VAL, VAL_GS1 = "2027-08-31", "270831"
_n = [0]


def _lote_novo() -> str:
    """Lote de 7 dígitos, único por teste e sem o algarismo 9 (ver v18.58)."""
    _n[0] += 1
    n = _n[0]
    return "5090" + "".join(str((n // 9 ** k) % 9) for k in (2, 1, 0))


def _segunda_etiqueta(lote: str, peca: str = "6693") -> str:
    """O 2º código de barras, lido sem o separador FNC1 — como o leitor manda."""
    return f"17{VAL_GS1}10{lote}91{peca}"


def _cadastrar(lote: str, quantidade: int = 6) -> str:
    aghu = f"4019{_n[0]:03d}"
    ok, m = estoque.cadastrar_manual({
        "xProd": XPROD, "codigo_barras": GTIN, "codigo_aghu": aghu,
        "fornecedor": "abbott", "marca_fabricante": "abbott", "nLote": lote,
        "dVal": VAL, "quantidade": str(quantidade),
        "tipo_entrada": "aquisicao_propria"}, "admin")
    assert ok, m
    return aghu


def _ids(lote: str) -> list[str]:
    return [l["id_unidade"] for l in db.consultar(
        "SELECT id_unidade FROM unidades WHERE lote_norm(nLote) = lote_norm(?) ORDER BY id_unidade",
        (lote,))]


def _na_farmacia(lote: str) -> None:
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE lote_norm(nLote) = lote_norm(?)",
                (EM_ESTOQUE_FARMACIA, FARM, lote))


def _atendimento() -> str:
    _n[0] += 1
    ok, ida = atendimentos.abrir(
        {"prontuario": f"60{_n[0]:05d}", "unidade": FARM, "sala": str(6000 + _n[0]),
         "especialidade": "HEMODINAMICA", "data_procedimento": hoje_iso()}, "admin")
    assert ok, ida
    assert atendimentos.abrir_sala(ida, "admin")[0]
    return ida


# ------------------------------------------------- 1. a tela do print da Camila
def test_recebimento_da_dispensacao_aceita_o_segundo_codigo(client):
    """"O código (...) não está nesta dispensação" — com o material na mão."""
    lote = _lote_novo()
    _cadastrar(lote, 6)
    _na_farmacia(lote)
    ida = _atendimento()
    for id_unidade in _ids(lote):
        r = fluxo.bipar(operacao="dispensar_sala", codigo=id_unidade, usuario="farm1",
                        id_atendimento=ida, farmacia=FARM)
        assert r["ok"], r.get("mensagem")
    d = dispensacoes.pendente_do_atendimento(ida)

    r = dispensacoes.identificar(d["id_dispensacao"], _segunda_etiqueta(lote))
    assert r["ok"], r.get("mensagem")
    assert len(r["itens"]) == 6, "as 6 unidades do lote são do mesmo material"


def test_recebimento_recusa_codigo_de_outra_dispensacao(client):
    """Trava: a tela não pode passar a aceitar qualquer código."""
    lote = _lote_novo()
    _cadastrar(lote, 1)
    _na_farmacia(lote)
    ida = _atendimento()
    fluxo.bipar(operacao="dispensar_sala", codigo=_ids(lote)[0], usuario="farm1",
                id_atendimento=ida, farmacia=FARM)
    d = dispensacoes.pendente_do_atendimento(ida)
    assert not dispensacoes.identificar(d["id_dispensacao"], _segunda_etiqueta("5080111"))["ok"]
    assert not dispensacoes.identificar(d["id_dispensacao"], "NAO-EXISTE-1")["ok"]


# --------------------------------------------- 2. conferência do envio (farmácia)
def _envio(lote: str, quantidade: int = 2) -> str:
    """Almoxarifado monta um envio para a farmácia e finaliza.

    Cada unidade é bipada pelo próprio ID, uma a uma: o código de barras é o
    mesmo em todos os testes e traria unidades de outros lotes.
    """
    ok, id_remessa = remessas.abrir(FARM, "almox1")
    assert ok, id_remessa
    for id_unidade in _ids(lote)[:quantidade]:
        r = remessas.bipar(id_remessa, id_unidade, "almox1", 1)
        assert r.get("ok"), r.get("mensagem")
    ok, m = remessas.finalizar_envio(id_remessa, "almox1")
    assert ok, m
    _envios_abertos.append(id_remessa)
    return id_remessa


def test_conferencia_do_envio_aceita_o_segundo_codigo(client):
    lote = _lote_novo()
    _cadastrar(lote, 2)
    id_remessa = _envio(lote, 2)
    r = remessas.identificar(id_remessa, _segunda_etiqueta(lote))
    assert r["ok"], r.get("mensagem")
    assert len(r["itens"]) == 2
    assert not remessas.identificar(id_remessa, _segunda_etiqueta("5080222"))["ok"]


# --------------------------------------------------- 3. retorno da caixa da sala
def test_retorno_da_caixa_aceita_o_segundo_codigo(client):
    lote = _lote_novo()
    _cadastrar(lote, 2)
    _na_farmacia(lote)
    ids = _ids(lote)
    ok, _m, id_caixa = caixas.criar({"nome": f"CX {lote}", "especialidade": "HEMODINAMICA"}, "farm1")
    assert ok, _m
    for u in ids:
        r = caixas.adicionar_item(id_caixa, u, "farm1")
        assert r.get("ok"), r.get("mensagem")
    ok, m, id_turno = caixas_sala.enviar(id_caixa, FARM, "601", "farm1")
    assert ok, m

    r = caixas_sala.identificar_item(id_turno, _segunda_etiqueta(lote))
    assert r["ok"], r.get("mensagem")
    assert len(r["itens"]) == 2
    assert not caixas_sala.identificar_item(id_turno, _segunda_etiqueta("5080333"))["ok"]


# ------------------------------------------- 4. ciência dos não utilizados
def test_ciencia_dos_nao_utilizados_aceita_o_segundo_codigo(client):
    lote = _lote_novo()
    _cadastrar(lote, 2)
    _na_farmacia(lote)
    ida = _atendimento()
    for u in _ids(lote):
        fluxo.bipar(operacao="dispensar_sala", codigo=u, usuario="farm1",
                    id_atendimento=ida, farmacia=FARM)
    d = dispensacoes.pendente_do_atendimento(ida)
    assert dispensacoes.confirmar(id_dispensacao=d["id_dispensacao"], logado=SALA)[0]
    with db.transacao() as conn:
        id_dev = devolucoes.abrir_retorno(conn, ida, "sala1", unidades=_ids(lote))
    assert id_dev, "a sala devolvendo o que não usou abre a lista de não utilizados"

    r = devolucoes.identificar_bip(id_dev, _segunda_etiqueta(lote))
    assert r["ok"], r.get("mensagem")
    assert len(r["itens"]) == 2
    assert not devolucoes.identificar_bip(id_dev, _segunda_etiqueta("5080444"))["ok"]


# ------------------------------- 5. não utilizados do paciente (já valia na 18.58)
def test_nao_utilizados_do_paciente_continua_valendo(client):
    lote = _lote_novo()
    _cadastrar(lote, 1)
    _na_farmacia(lote)
    ida = _atendimento()
    fluxo.bipar(operacao="dispensar_sala", codigo=_ids(lote)[0], usuario="farm1",
                id_atendimento=ida, farmacia=FARM)
    d = dispensacoes.pendente_do_atendimento(ida)
    assert dispensacoes.confirmar(id_dispensacao=d["id_dispensacao"], logado=SALA)[0]
    assert fechamento.identificar_sobra(ida, _segunda_etiqueta(lote))["ok"]


# ------------------------------------------------------- o caminho compartilhado
def test_o_primeiro_codigo_de_barras_tambem_identifica(client):
    """Bipar o código do produto (01) marca as unidades daquele produto."""
    lote = _lote_novo()
    _cadastrar(lote, 3)
    ids = _ids(lote)
    id_remessa = _envio(lote, 3)
    for codigo in (GTIN, f"01{GTIN}17{VAL_GS1}10{lote}916693"):
        r = remessas.identificar(id_remessa, codigo)
        assert r["ok"], f"{codigo}: {r.get('mensagem')}"
        assert len(r["itens"]) == 3


@pytest.mark.parametrize("peca", ["6693", "6694", "1", "99999999"])
def test_qualquer_numero_de_peca_serve(client, peca):
    """O campo (91) muda a cada peça — nenhum valor dele pode atrapalhar."""
    lote = _lote_novo()
    _cadastrar(lote, 1)
    id_remessa = _envio(lote, 1)
    assert remessas.identificar(id_remessa, _segunda_etiqueta(lote, peca))["ok"]


def test_etiqueta_de_outro_lote_do_mesmo_produto_e_recusada(client):
    """O GTIN é o mesmo nos dois lotes: quem separa é o lote da etiqueta."""
    lote_a, lote_b = _lote_novo(), _lote_novo()
    _cadastrar(lote_a, 1)
    _cadastrar(lote_b, 1)
    id_remessa = _envio(lote_a, 1)
    assert remessas.identificar(id_remessa, _segunda_etiqueta(lote_a))["ok"]
    r = remessas.identificar(id_remessa, _segunda_etiqueta(lote_b))
    assert not r["ok"], "o lote B não está neste envio"


def test_a_conferencia_tambem_aceita_id_da_unidade_e_serie(client):
    """Trava: o que já funcionava antes não pode ter se perdido no caminho único."""
    lote = _lote_novo()
    _cadastrar(lote, 1)
    id_unidade = _ids(lote)[0]
    db.executar("UPDATE unidades SET numero_serie = ? WHERE id_unidade = ?", ("SN-60-A", id_unidade))
    id_remessa = _envio(lote, 1)
    for codigo in (id_unidade, "SN-60-A", GTIN):
        assert remessas.identificar(id_remessa, codigo)["ok"], codigo
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?",
                      (id_unidade,)) != EM_ESTOQUE_RECEBIMENTO
