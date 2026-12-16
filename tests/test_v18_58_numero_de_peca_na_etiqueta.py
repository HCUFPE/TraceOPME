# tests/test_v18_58_numero_de_peca_na_etiqueta.py
"""Caso real (HC-UFPE, 30/11/2026): FIO GUIA 0.014 Abbott HI-TORQUE WHISPER MS.

Camila: "esses produtos são de mesmo lote. mas na hora de colocar o código de
barras, biparam o 2º código de barras que começa com (17). só que se você
perceber o (91) muda a cada produto. por isso que na hora de identificar não
identificou."

A embalagem tem DOIS códigos de barras:

    1º  (01)08717648037818                      <- o produto. Igual em todas as peças.
    2º  (17)270430 (10)5053071 (91)7824         <- validade + lote + nº da peça

O campo (91) é "informação interna da empresa": a Abbott usa para numerar a
PEÇA. Quatro embalagens do MESMO lote 5053071 trazem 7824, 7823, 1350 e 7825.

Sem o separador FNC1 — que a maioria dos leitores não manda — o lote, que é de
tamanho variável, engole esse número e cada peça chega como um lote diferente:
5053071917824, 5053071917823, 5053071911350... Daí "não identificou".

O que se testa aqui:
  1. o leitor separa o nº de peça do lote (as quatro peças dão o mesmo lote);
  2. bipar o 2º código de barras acha o material — em qualquer peça do lote;
  3. a conferência de devolução ("Conferir bipando o material") aceita o 2º
     código de barras — era exatamente a tela do print da Camila;
  4. mesmo com o cadastro já gravado com o nº de peça de UMA peça, bipar OUTRA
     peça do mesmo lote identifica;
  5. o cadastro não grava o nº de peça no campo Lote quando dá para confirmar.
"""
import pytest

from src.providers.implementations.opme import db, gs1
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA
from src.providers.implementations.opme.services import (atendimentos, dispensacoes, estoque,
                                                         fechamento, fluxo)
from src.providers.implementations.opme.utils import hoje_iso

FARM = "HEMODINAMICA - PDT"
SALA = {"username": "admin", "nome": "Administrador", "papel": "admin"}
XPROD = ("FIO GUIA 0.014, PARA ANGIOPLASTIA CORONARIA, COM REVESTIMENTO HIDROFILICO, "
         "ACO INOXIDAVEL, 175 A 190 CM, ESTERIL, DESCARTAVEL, PONTA ANGULADA, FLOPPY")
GTIN_CAIXA = "28717648037812"      # o que veio na nota (nível caixa)
GTIN_PECA = "08717648037818"       # o 1º código de barras da embalagem
VALIDADE, VAL_GS1 = "2027-04-30", "270430"

# As quatro etiquetas das quatro fotos, lidas SEM o separador FNC1.
LOTE_REAL = "5053071"
PECAS_REAIS = [f"17{VAL_GS1}10{LOTE_REAL}91{p}" for p in ("7824", "7823", "1350", "7825")]
UDI_REAL = f"01{GTIN_PECA}17{VAL_GS1}10{LOTE_REAL}917824"

_n = [0]


def _lote_novo() -> str:
    """Lote de 7 dígitos, único por teste e SEM o algarismo 9.

    Os testes compartilham um banco só, e aqui se procura justamente pelo lote:
    dois testes com o mesmo lote se achariam. O 9 fica de fora porque é ele que
    abre os identificadores internos (90 a 99) — um lote com 9 no meio serviria
    para testar outra coisa, não esta.
    """
    _n[0] += 1
    n = _n[0]
    return "5053" + "".join(str((n // 9 ** k) % 9) for k in (2, 1, 0))


def _etiquetas(lote: str) -> list[str]:
    """As quatro etiquetas das quatro peças daquele lote."""
    return [f"17{VAL_GS1}10{lote}91{p}" for p in ("7824", "7823", "1350", "7825")]


def _cadastrar(lote, quantidade=4, codigo=GTIN_CAIXA):
    aghu = f"1073{_n[0]:03d}"
    ok, m = estoque.cadastrar_manual({
        "xProd": XPROD, "codigo_barras": codigo, "codigo_aghu": aghu,
        "fornecedor": "abbott", "marca_fabricante": "abbott", "nLote": lote,
        "dVal": VALIDADE, "quantidade": str(quantidade),
        "tipo_entrada": "aquisicao_propria"}, "admin")
    assert ok, m
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE lote_norm(nLote) = lote_norm(?)",
                (EM_ESTOQUE_FARMACIA, FARM, lote))
    return aghu


def _dispensar_sem_usar(lote):
    """Dispensa 1 unidade daquele lote para um paciente e NÃO usa: vira sobra.

    A dispensação é bipada pelo ID da unidade de propósito: o código de barras é
    o mesmo em todos os testes e traria unidades de outros lotes.
    """
    ok, ida = atendimentos.abrir(
        {"prontuario": f"58{_n[0]:05d}", "unidade": FARM, "sala": str(5800 + _n[0]),
         "especialidade": "HEMODINAMICA", "data_procedimento": hoje_iso()}, "admin")
    assert ok, ida
    assert atendimentos.abrir_sala(ida, "admin")[0]
    id_unidade = db.escalar(
        "SELECT id_unidade FROM unidades WHERE lote_norm(nLote) = lote_norm(?) LIMIT 1", (lote,))
    assert id_unidade
    r = fluxo.bipar(operacao="dispensar_sala", codigo=id_unidade, usuario="farm1",
                    id_atendimento=ida, farmacia=FARM)
    assert r["ok"], r.get("mensagem")
    d = dispensacoes.pendente_do_atendimento(ida)
    ok, m = dispensacoes.confirmar(id_dispensacao=d["id_dispensacao"], logado=SALA)
    assert ok, m
    return ida


# ------------------------------------------------------------------ 1. leitura
@pytest.mark.parametrize("etiqueta", PECAS_REAIS)
def test_as_quatro_pecas_dao_o_mesmo_lote(etiqueta):
    """O nº de peça (91) sai do lote: as quatro peças são do lote 5053071."""
    lido = gs1.interpretar(etiqueta)
    assert lido["validade"] == VALIDADE
    assert lido["lote_sem_interno"] == LOTE_REAL, (
        f"{etiqueta}: o lote veio {lido['lote']!r} e deveria render {LOTE_REAL!r}")


def test_o_lote_lido_inteiro_continua_disponivel():
    """A leitura alternativa AMPLIA: o lote inteiro continua sendo o principal."""
    lido = gs1.interpretar(PECAS_REAIS[0])
    assert lido["lote"] == "5053071917824"          # como veio, sem separador
    assert lido["lote_sem_interno"] == LOTE_REAL    # a segunda leitura


def test_lote_que_termina_em_digitos_nao_e_mutilado():
    """Trava: um lote de verdade não pode virar outro por causa desta regra.

    `9686013291005` tem "91" no meio e seria cortado em "96860132". O lote
    inteiro é tentado PRIMEIRO em toda comparação, então ele continua inteiro.
    """
    assert gs1._confere("9686013291005", "9686013291005", True)
    candidatas = [{"nLote": "9686013291005", "dVal": VALIDADE}]
    filtradas, aviso = gs1.filtrar(candidatas, {"lote": "9686013291005", "lote_ate_o_fim": True,
                                                "lote_sem_interno": "96860132"})
    assert filtradas == candidatas and not aviso


def test_duas_pecas_cadastradas_pelo_numero_continuam_separadas():
    """Trava: onde o nº de peça FAZ parte do cadastro, ele não pode ser ignorado.

    Caso nov/2026: `(10)21680129 (91)048` e `(91)049` foram cadastrados como
    lotes 21680129048 e 21680129049 — duas peças distintas. Bipar uma não pode
    trazer a outra. (O 9 do próprio lote encosta no 9 do "91", e um corte feito
    da esquerda para a direita juntava as duas.)
    """
    linhas = [{"nLote": "21680129048", "numero_serie": "", "dVal": "2029-08-07"},
              {"nLote": "21680129049", "numero_serie": "", "dVal": "2029-08-07"}]
    for final, lote in (("048", "21680129048"), ("049", "21680129049")):
        e = gs1.interpretar(f"010693996382168817290807102168012991{final}")
        filtradas, aviso = gs1.filtrar(linhas, e)
        assert [l["nLote"] for l in filtradas] == [lote] and not aviso


def test_etiqueta_com_separador_nao_e_tocada():
    """Com separador (ou com parênteses) o lote já vem limpo — nada a adivinhar."""
    lido = gs1.interpretar(f"(17){VAL_GS1}(10){LOTE_REAL}(91)7824")
    assert lido["lote"] == LOTE_REAL and lido["lote_sem_interno"] == ""


# ------------------------------------------------------------------ 2. bipagem
def test_bipar_qualquer_peca_acha_o_material(client):
    lote = _lote_novo()
    aghu = _cadastrar(lote)
    for etiqueta in _etiquetas(lote):
        achadas = [a for a in estoque.buscar_unidades(etiqueta, "ativos")
                   if a["codigo_aghu"] == aghu]
        assert len(achadas) == 4, f"{etiqueta} não achou as 4 unidades do lote"


def test_registrar_uso_pelo_segundo_codigo_de_barras(client):
    lote = _lote_novo()
    _cadastrar(lote, quantidade=1)
    ida = _dispensar_sem_usar(lote)
    r = fluxo.bipar(operacao="registrar_uso", codigo=_etiquetas(lote)[2], usuario="sala1",
                    id_atendimento=ida)
    assert r["ok"], r.get("mensagem")


# ------------------------------------------- 3. conferência de devolução (o print)
@pytest.mark.parametrize("peca", [0, 1, 2, 3])
def test_conferencia_de_devolucao_aceita_o_segundo_codigo(client, peca):
    """A tela "Não utilizados — conferir bipando o material" do print da Camila."""
    lote = _lote_novo()
    _cadastrar(lote, quantidade=1)
    ida = _dispensar_sem_usar(lote)
    assert fechamento.sobras(ida)["total"] == 1
    r = fechamento.identificar_sobra(ida, _etiquetas(lote)[peca])
    assert r["ok"], r.get("mensagem")
    assert len(r["chaves"]) == 1 and r["chaves"][0].startswith("u:")


def test_conferencia_aceita_a_etiqueta_udi_inteira(client):
    lote = _lote_novo()
    _cadastrar(lote, quantidade=1)
    ida = _dispensar_sem_usar(lote)
    assert fechamento.identificar_sobra(ida, f"01{GTIN_PECA}17{VAL_GS1}10{lote}917824")["ok"]


def test_conferencia_continua_recusando_o_que_nao_e_do_paciente(client):
    """Trava: a tela não pode passar a aceitar qualquer código."""
    lote = _lote_novo()
    _cadastrar(lote, quantidade=1)
    ida = _dispensar_sem_usar(lote)
    assert not fechamento.identificar_sobra(ida, f"17{VAL_GS1}108888888917824")["ok"]
    assert not fechamento.identificar_sobra(ida, "NAO-EXISTE-123")["ok"]


# --------------------------------------- 4. cadastro já gravado com o nº da peça
def test_cadastro_com_o_numero_da_peca_ainda_identifica_as_outras(client):
    """Quem já cadastrou bipando a etiqueta de UMA peça não fica a ver navios."""
    lote = _lote_novo()
    etiquetas = _etiquetas(lote)
    _cadastrar(f"{lote}917824", quantidade=1, codigo=etiquetas[0])
    ida = _dispensar_sem_usar(f"{lote}917824")
    r = fechamento.identificar_sobra(ida, etiquetas[3])     # outra peça, mesmo lote
    assert r["ok"], r.get("mensagem")


# -------------------------------------------------- 5. cadastro não suja o lote
def test_o_cadastro_nao_grava_o_numero_da_peca_no_lote(client):
    """Com o lote já cadastrado, bipar a etiqueta não cria um lote novo."""
    lote = _lote_novo()
    _cadastrar(lote)
    dados = estoque.limpar_codigo_do_formulario(
        {"codigo_barras": f"01{GTIN_PECA}17{VAL_GS1}10{lote}917824"})
    assert dados["nLote"] == lote, f"gravaria o lote {dados['nLote']!r}"
    assert dados["dVal"] == VALIDADE


def test_sem_nada_cadastrado_o_lote_lido_e_mantido(client):
    """Sem confirmação no cadastro, o sistema não inventa: fica o que foi lido."""
    dados = estoque.limpar_codigo_do_formulario(
        {"codigo_barras": f"01{GTIN_PECA}17{VAL_GS1}107777777918888"})
    assert dados["nLote"] == "7777777918888"
