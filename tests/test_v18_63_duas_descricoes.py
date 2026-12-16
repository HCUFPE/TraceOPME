# tests/test_v18_63_duas_descricoes.py
"""v18.63 — as duas descrições do material, uma sobre a outra.

Camila (03/12/2026): "Quando eu entro com o material via NF, ele puxa a
descrição da NF e isso está certo. Mas eu informo o código AGHU e também tem o
nome dele pelo hospital. Eu preciso que a descrição a partir do AGHU seja o
texto primário e a descrição da NF seja o texto secundário. Mas os dois
precisariam aparecer. Porque na descrição pela NF mostra o tamanho do material,
enquanto do AGHU só mostra as possíveis dimensões daquele material."

É a mesma tensão que a v18.11.5 já tinha visto no consignado:

    AGHU .... FIO GUIA 0,14 DE TROCA, CORPO STIFF, ..., 175 A 300 CM
    NF ...... HI-TORQUE COMMAND ES 0.014 X 300CM - REF 2078175

O do AGHU é por onde o material é requisitado e conferido; o da nota é o que
diz o tamanho que está na mão. As telas escolhiam UM e o outro sumia.

O que se testa aqui é o lado do servidor: a consulta do estoque precisa trazer
OS DOIS campos, senão a tela não tem o que mostrar. Quem decide a ordem e
esconde a repetição é `MaterialDescricao.vue` (conferido no navegador).
"""
from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA
from src.providers.implementations.opme.services import estoque

FARM = "HEMODINAMICA - PDT"
_n = [0]

AGHU_GENERICO = "FIO GUIA 0,14 DE TROCA, CORPO STIFF, HIDROFILICO, 175 A 300 CM"
NF_COM_TAMANHO = "HI-TORQUE COMMAND ES 0.014 X 300CM - REF 2078175"


def _material(descritivo_aghu: str, xprod: str, quantidade: int = 4) -> str:
    """Cadastra material como a entrada por NF faz: xProd da nota, descritivo do AGHU."""
    _n[0] += 1
    aghu = f"63{_n[0]:04d}"
    if descritivo_aghu:
        db.executar("""INSERT OR REPLACE INTO materiais_mestre
                           (codigo_aghu, descritivo_hospital, atualizado_em)
                       VALUES (?, ?, ?)""", (aghu, descritivo_aghu, db.agora()))
    ok, m = estoque.cadastrar_manual({
        "xProd": xprod, "codigo_barras": f"763{_n[0]:010d}", "codigo_aghu": aghu,
        "fornecedor": "abbott", "marca_fabricante": "abbott", "nLote": f"L63{_n[0]:05d}",
        "dVal": "2027-08-31", "quantidade": str(quantidade),
        "tipo_entrada": "aquisicao_propria"}, "admin")
    assert ok, m
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE codigo_aghu = ?",
                (EM_ESTOQUE_FARMACIA, FARM, aghu))
    return aghu


def _linha(aghu: str) -> dict:
    achadas = [l for l in estoque.estoque_consolidado(EM_ESTOQUE_FARMACIA, "", FARM)
               if l["codigo_aghu"] == aghu]
    assert len(achadas) == 1, f"esperava 1 linha para {aghu}, vieram {len(achadas)}"
    return achadas[0]


def test_o_estoque_traz_as_duas_descricoes(client):
    aghu = _material(AGHU_GENERICO, NF_COM_TAMANHO)
    l = _linha(aghu)
    assert l["descritivo_hospital"] == AGHU_GENERICO, "falta o descritivo do AGHU"
    assert l["xProd"] == NF_COM_TAMANHO, "falta a descrição da nota"


def test_sem_codigo_no_catalogo_sobra_a_descricao_da_nota(client):
    """Material cujo código ainda não está no catálogo do hospital."""
    aghu = _material("", NF_COM_TAMANHO)
    l = _linha(aghu)
    assert not l["descritivo_hospital"]
    assert l["xProd"] == NF_COM_TAMANHO, "sem AGHU, a da nota é a única que há"


def test_a_busca_continua_achando_pelos_dois_textos(client):
    """Quem procura digita o que lê na embalagem — ou o que lê na tela."""
    aghu = _material(AGHU_GENERICO, NF_COM_TAMANHO)
    for termo in ("COMMAND ES", "2078175", aghu):
        achadas = [l for l in estoque.estoque_consolidado(EM_ESTOQUE_FARMACIA, termo, FARM)
                   if l["codigo_aghu"] == aghu]
        assert achadas, f"a busca por {termo!r} não achou o material"


def test_lotes_diferentes_continuam_em_linhas_diferentes(client):
    """Trava: juntar o descritivo na consulta não pode fundir nem partir linhas."""
    aghu = _material(AGHU_GENERICO, NF_COM_TAMANHO, quantidade=3)
    db.executar("""UPDATE unidades SET nLote = 'OUTROLOTE'
                   WHERE codigo_aghu = ? AND id_unidade IN
                       (SELECT id_unidade FROM unidades WHERE codigo_aghu = ? LIMIT 1)""",
                (aghu, aghu))
    linhas = [l for l in estoque.estoque_consolidado(EM_ESTOQUE_FARMACIA, "", FARM)
              if l["codigo_aghu"] == aghu]
    assert len(linhas) == 2
    assert sorted(l["quantidade"] for l in linhas) == [1, 2]
    assert all(l["descritivo_hospital"] == AGHU_GENERICO for l in linhas)


def test_a_ordem_segue_a_descricao_que_a_tela_mostra(client):
    """A lista é ordenada pelo texto que a pessoa lê — o do AGHU na frente."""
    a = _material("ZZZ ULTIMO NA LISTA", "AAA PRIMEIRO PELA NOTA")
    b = _material("AAA PRIMEIRO NA LISTA", "ZZZ ULTIMO PELA NOTA")
    # Os dois têm a mesma validade, então quem desempata é a descrição.
    ordem = [l["codigo_aghu"] for l in estoque.estoque_consolidado(EM_ESTOQUE_FARMACIA, "", FARM)
             if l["codigo_aghu"] in (a, b)]
    assert ordem == [b, a], "ordenou pela descrição da nota, não pela do AGHU"


def test_corrigir_o_codigo_aghu_troca_o_descritivo(client):
    """Já valia antes; aqui fica travado, porque agora a tela depende dele."""
    aghu = _material(AGHU_GENERICO, NF_COM_TAMANHO, quantidade=1)
    _n[0] += 1
    novo = f"63{_n[0]:04d}"
    db.executar("""INSERT OR REPLACE INTO materiais_mestre
                       (codigo_aghu, descritivo_hospital, atualizado_em)
                   VALUES (?, ?, ?)""", (novo, "OUTRO DESCRITIVO DO HOSPITAL", db.agora()))
    id_unidade = db.escalar("SELECT id_unidade FROM unidades WHERE codigo_aghu = ?", (aghu,))
    ok, m = estoque.corrigir_unidade(id_unidade, {"codigo_aghu": novo}, "admin", "código errado")
    assert ok, m
    l = _linha(novo)
    assert l["descritivo_hospital"] == "OUTRO DESCRITIVO DO HOSPITAL"
    assert l["xProd"] == NF_COM_TAMANHO, "a descrição da nota não se perde na correção"
