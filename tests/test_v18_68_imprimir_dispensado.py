"""v18.68 — imprimir tudo que a farmácia dispensou para a sala.

Camila (09/12/2026): "ter a possibilidade de imprimir a lista de todos os
materiais dispensados para a sala pela farmácia (os solicitados e enviados fora
da solicitação), pq hoje só dá para imprimir quando a solicitação for atendida."
"""

from src.providers.implementations.opme.services import (
    caixa_padrao as cp, dispensacoes, fluxo, solicitacoes)
from tests.test_v18_66_conferencia_do_uso import FARMACIA, HEMO, SALA, _atendimento, _peca


def _dispensar(codigo: str, aghu: str, lote: str, ida: str) -> None:
    _peca(codigo, aghu=aghu, lote=lote, farmacia=HEMO)
    assert fluxo.bipar(operacao="dispensar_sala", codigo=codigo, usuario=FARMACIA["username"],
                       id_atendimento=ida, farmacia=HEMO)["ok"]


def test_a_folha_separa_o_do_pedido_do_que_foi_sem_pedido(client):
    ida = _atendimento(unidade=HEMO)
    ok, msg = solicitacoes.adicionar_avulso(ida, "770801", 1, "FIO GUIA 0,035", SALA["username"])
    assert ok, msg
    _dispensar("07899100770801", "770801", "LPED", ida)   # casa com a linha do pedido
    _dispensar("07899100770802", "770802", "LSEM", ida)   # não foi pedido

    folha = dispensacoes.folha_do_atendimento(ida)
    assert folha["total"] == 2
    assert {i["codigo_aghu"] for i in folha["fora_do_pedido"]} >= {"770802"}
    for i in folha["itens"]:
        assert i["origem_rotulo"] in ("Pedido da sala", "Enviado sem pedido")


def test_imprime_mesmo_sem_solicitacao_nenhuma(client, admin_headers):
    """É o ponto do pedido dela: a folha não depende de solicitação atendida."""
    ida = _atendimento(unidade=HEMO)
    _dispensar("07899100770803", "770803", "LSOLO", ida)
    assert not solicitacoes.situacao(ida)["existe"]

    r = client.get(f"/api/farmacia/atendimento/{ida}/dispensado/imprimir", headers=admin_headers)
    assert r.status_code == 200, r.text
    folha = r.json()["dados"]["folha"]
    assert folha["total"] == 1
    assert folha["itens"][0]["codigo_aghu"] == "770803"
    assert folha["do_pedido"] == []


def test_a_caixa_padrao_entra_na_folha(client, admin_headers):
    ida = _atendimento(unidade=HEMO)
    cp.carga_inicial("teste")
    caixa = next(c for c in cp.caixas() if c["nome"].startswith("Caixa padrão vascular"))
    item = cp.itens(caixa["id_caixa"])[0]
    ok, msg = cp.salvar_consumo(ida, {item["id_item"]: 5}, FARMACIA["username"])
    assert ok, msg

    folha = dispensacoes.folha_do_atendimento(ida)
    assert any(l["codigo_aghu"] == item["codigo_aghu"] and l["quantidade"] == 5
               for l in folha["caixa"])


def test_procedimento_sem_nada_dispensado_abre_a_folha_vazia(client, admin_headers):
    ida = _atendimento(unidade=HEMO)
    r = client.get(f"/api/farmacia/atendimento/{ida}/dispensado/imprimir", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["dados"]["folha"]["total"] == 0
