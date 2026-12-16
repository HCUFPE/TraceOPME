# tests/test_v18_64_nf_em_lote.py
"""v18.64 — entrada em lote: a NF traz uma linha por lote, o cadastro é do produto.

Camila (03/12/2026): "ao lançar uma nota fiscal bem grande com 32 produtos,
todos eles eram um mesmo produto. foi preciso colocar o código aghu e
fornecedor um a um. teria como escolher que de x a y itens é um mesmo código e
fornecedor e replicar essa informação para todos. ou pense em uma forma
diferente para ajudar nesse problema."

A forma diferente: em vez de ela contar "de x a y" na tela, o sistema junta
sozinho as linhas do MESMO produto (mesma descrição e mesmo cEAN). Ela confere
o grupo, preenche o cadastro uma vez e dá entrada em todas.

O que é do produto — código AGHU, fornecedor, marca, classificação — vale para
o grupo. O que é da linha — LOTE, VALIDADE e QUANTIDADE — continua vindo da
própria nota, linha a linha. Nada é adivinhado: linha que a nota deixou sem
lote ou sem validade fica de fora do lote e é recebida uma a uma, como antes.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import estoque

_n = [0]
XPROD = "CATETER DIAGNOSTICO 5F, TIPO VERTEBRAL, 100CM"


def _nota(linhas: list[dict]) -> str:
    """Cria uma NF com as linhas pedidas. Cada linha é {nLote, dVal, qtd, xProd?, cEAN?}."""
    _n[0] += 1
    chave = f"NF64{_n[0]:040d}"
    db.executar("""INSERT INTO notas_fiscais (chave_nf, numero_nf, fornecedor, data_emissao,
                                              data_importacao, usuario)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (chave, f"{64000 + _n[0]}", "ABBOTT MEDICAL", "2026-12-01", db.agora(), "admin"))
    for k, l in enumerate(linhas):
        db.executar("""INSERT INTO nf_itens (id_item, chave_nf, xProd, cEAN, nLote, dVal,
                                             qtd_total, qtd_pendente, vUnCom, criado_em)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (f"IT64{_n[0]:04d}{k:03d}", chave, l.get("xProd", XPROD),
                     l.get("cEAN", ""), l.get("nLote", ""), l.get("dVal", ""),
                     l.get("qtd", 1), l.get("qtd", 1), 100.0, db.agora()))
    return chave


def _cadastro(**extra) -> dict:
    return {"codigo_aghu": "87545", "fornecedor": "ABBOTT MEDICAL",
            "marca_fabricante": "ABBOTT", "tipo_entrada": "aquisicao_propria",
            "sem_codigo_barras": "1"} | extra


def _unidades(chave: str) -> list[dict]:
    return db.consultar("SELECT * FROM unidades WHERE chave_nf = ? ORDER BY nLote", (chave,))


# ------------------------------------------------------------------ agrupar
def test_as_32_linhas_do_mesmo_produto_viram_um_grupo(client):
    """O caso da Camila: uma nota grande, um produto só."""
    chave = _nota([{"nLote": f"L{k:04d}", "dVal": "2028-05-31", "qtd": 1} for k in range(32)])
    grupos = estoque.grupos_para_entrada_em_lote(chave)
    assert len(grupos) == 1
    g = grupos[0]
    assert g["xProd"] == XPROD
    assert g["linhas"] == 32 and g["unidades"] == 32
    assert len(g["ids_prontos"]) == 32 and g["ids_a_digitar"] == []


def test_produtos_diferentes_nao_se_misturam(client):
    chave = _nota([{"nLote": "A1", "dVal": "2028-05-31"},
                   {"nLote": "A2", "dVal": "2028-05-31"},
                   {"nLote": "B1", "dVal": "2028-05-31", "xProd": "INTRODUTOR FEMORAL 5F"}])
    grupos = {g["xProd"]: g for g in estoque.grupos_para_entrada_em_lote(chave)}
    assert grupos[XPROD]["linhas"] == 2
    assert grupos["INTRODUTOR FEMORAL 5F"]["linhas"] == 1


def test_mesmo_nome_e_cean_diferente_sao_produtos_diferentes(client):
    """O cEAN é do produto: se mudou, não é o mesmo item, por mais que o nome bata."""
    chave = _nota([{"nLote": "A1", "dVal": "2028-05-31", "cEAN": "07891234567890"},
                   {"nLote": "A2", "dVal": "2028-05-31", "cEAN": "07890000000017"}])
    assert len(estoque.grupos_para_entrada_em_lote(chave)) == 2


def test_linha_sem_lote_ou_validade_fica_de_fora_do_lote(client):
    chave = _nota([{"nLote": "L1", "dVal": "2028-05-31"},
                   {"nLote": "", "dVal": "2028-05-31"},          # a nota não trouxe o lote
                   {"nLote": "L3", "dVal": ""}])                  # nem a validade
    g = estoque.grupos_para_entrada_em_lote(chave)[0]
    assert len(g["ids_prontos"]) == 1 and len(g["ids_a_digitar"]) == 2
    assert g["unidades_prontas"] == 1


# ------------------------------------------------------------------- entrada
def test_entrada_em_lote_cria_as_unidades_com_o_lote_de_cada_linha(client):
    chave = _nota([{"nLote": "LOTE-A", "dVal": "2028-05-31", "qtd": 2},
                   {"nLote": "LOTE-B", "dVal": "2029-01-31", "qtd": 3}])
    g = estoque.grupos_para_entrada_em_lote(chave)[0]
    ok, msg = estoque.dar_entrada_em_lote(g["ids_prontos"], _cadastro(), "admin")
    assert ok, msg

    unidades = _unidades(chave)
    assert len(unidades) == 5, "duas linhas, 2 + 3 unidades"
    por_lote = {}
    for u in unidades:
        por_lote.setdefault(u["nLote"], []).append(u)
    assert sorted(por_lote) == ["LOTE-A", "LOTE-B"]
    assert len(por_lote["LOTE-A"]) == 2 and len(por_lote["LOTE-B"]) == 3
    # a validade é a da própria linha, não uma só para todas
    assert por_lote["LOTE-A"][0]["dVal"][:10] == "2028-05-31"
    assert por_lote["LOTE-B"][0]["dVal"][:10] == "2029-01-31"
    # e o cadastro do produto é o mesmo em todas
    assert {u["codigo_aghu"] for u in unidades} == {"87545"}
    assert {u["fornecedor"] for u in unidades} == {"ABBOTT MEDICAL"}


def test_depois_do_lote_nao_sobra_pendencia(client):
    chave = _nota([{"nLote": f"L{k}", "dVal": "2028-05-31", "qtd": 2} for k in range(4)])
    g = estoque.grupos_para_entrada_em_lote(chave)[0]
    assert estoque.dar_entrada_em_lote(g["ids_prontos"], _cadastro(), "admin")[0]
    assert all(i["qtd_pendente"] == 0 for i in estoque.itens_da_nota(chave))
    assert estoque.grupos_para_entrada_em_lote(chave) == []


def test_o_lote_nao_toca_nas_linhas_que_ficaram_de_fora(client):
    chave = _nota([{"nLote": "L1", "dVal": "2028-05-31"},
                   {"nLote": "", "dVal": "2028-05-31"}])
    g = estoque.grupos_para_entrada_em_lote(chave)[0]
    assert estoque.dar_entrada_em_lote(g["ids_prontos"], _cadastro(), "admin")[0]
    pendentes = [i for i in estoque.itens_da_nota(chave) if i["qtd_pendente"] > 0]
    assert len(pendentes) == 1 and not pendentes[0]["nLote"]


def test_o_lote_recusa_sem_codigo_aghu(client):
    chave = _nota([{"nLote": "L1", "dVal": "2028-05-31"}])
    g = estoque.grupos_para_entrada_em_lote(chave)[0]
    ok, msg = estoque.dar_entrada_em_lote(g["ids_prontos"], _cadastro(codigo_aghu=""), "admin")
    assert not ok and "código AGHU" in msg
    assert not _unidades(chave)


def test_sem_nenhuma_linha_marcada_e_recusado(client):
    ok, msg = estoque.dar_entrada_em_lote([], _cadastro(), "admin")
    assert not ok and "ao menos uma linha" in msg


def test_uma_linha_recusada_nao_derruba_as_outras(client):
    """Parar tudo obrigaria a refazer o que já tinha dado certo."""
    chave = _nota([{"nLote": "L1", "dVal": "2028-05-31"},
                   {"nLote": "L2", "dVal": "2028-05-31"}])
    g = estoque.grupos_para_entrada_em_lote(chave)[0]
    # a segunda linha é recebida à mão antes do lote: fica sem pendência
    segunda = g["ids_prontos"][1]
    db.executar("UPDATE nf_itens SET qtd_pendente = 0 WHERE id_item = ?", (segunda,))
    ok, msg = estoque.dar_entrada_em_lote(g["ids_prontos"], _cadastro(), "admin")
    assert ok, msg
    assert len(_unidades(chave)) == 1


def test_a_tela_so_oferece_lote_quando_ha_mais_de_uma_linha(client, admin_headers):
    """Uma linha só não é lote: seria um formulário a mais sem ganho nenhum."""
    uma = _nota([{"nLote": "L1", "dVal": "2028-05-31"}])
    varias = _nota([{"nLote": "L1", "dVal": "2028-05-31"},
                    {"nLote": "L2", "dVal": "2028-05-31"}])
    r = client.get(f"/api/almoxarifado/nf/{uma}", headers=admin_headers)
    assert r.status_code == 200 and r.json()["dados"]["grupos_lote"] == []
    r = client.get(f"/api/almoxarifado/nf/{varias}", headers=admin_headers)
    assert len(r.json()["dados"]["grupos_lote"]) == 1


def test_entrada_em_lote_pela_tela(client, admin_headers):
    chave = _nota([{"nLote": "LT1", "dVal": "2028-05-31", "qtd": 2},
                   {"nLote": "LT2", "dVal": "2028-05-31", "qtd": 2}])
    g = estoque.grupos_para_entrada_em_lote(chave)[0]
    r = client.post(f"/api/almoxarifado/nf/{chave}/receber-lote", headers=admin_headers,
                    data=_cadastro(ids=g["ids_prontos"]))
    assert r.status_code == 200, r.text
    aviso = (r.json().get("aviso") or {})
    assert aviso.get("tipo") != "erro", aviso
    assert len(_unidades(chave)) == 4, aviso
