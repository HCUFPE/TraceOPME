"""v18.67 — bipar É conferir, na devolução.

A farmácia bipava o material devolvido e ele saía como "não voltou": a tela só
mandava `bipado`, e o controller monta `nao_recebidos` com tudo que não vier em
`recebido`. As outras telas que conferem bipando (dispensação, recebimento da
remessa) já tratavam o bipe como recebimento; a devolução era a exceção.
"""

import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA
from src.providers.implementations.opme.services import devolucoes, dispensacoes, fluxo
from tests.test_v18_66_conferencia_do_uso import FARMACIA, HEMO, SALA, _atendimento, _peca


def _preparar(codigo: str, aghu: str, lote: str) -> tuple[str, str]:
    """Dispensa uma peça para a sala e a devolve, deixando a lista pendente."""
    ida = _atendimento(unidade=HEMO)
    _peca(codigo, aghu=aghu, lote=lote, farmacia=HEMO)
    assert fluxo.bipar(operacao="dispensar_sala", codigo=codigo, usuario=FARMACIA["username"],
                       id_atendimento=ida, farmacia=HEMO)["ok"]
    pend = dispensacoes.pendente_do_atendimento(ida)
    dispensacoes.confirmar(id_dispensacao=pend["id_dispensacao"], logado=SALA)
    assert devolucoes.bipar(codigo=codigo, id_atendimento=ida, usuario=SALA["username"],
                            devolvido_por=SALA["nome"])["ok"]
    dev = devolucoes.pendente_do_atendimento(ida)
    return ida, dev["id_devolucao"]


def _situacoes(id_devolucao: str) -> dict:
    return {i["xProd"] or i["id_unidade"]: i["situacao"]
            for i in devolucoes.buscar(id_devolucao)["itens"]}


def test_bipar_na_farmacia_recebe_o_material(client, admin_headers):
    """O item bipado volta para o estoque — sem passar por 'Recebi de volta'."""
    _ida, id_dev = _preparar("07899100895101", "895101", "LBIP1")
    itens = devolucoes.itens(id_dev, so_pendentes=True)
    id_item = str(itens[0]["id_item"])

    r = client.post(f"/api/devolucoes/{id_dev}/confirmar", headers=admin_headers,
                    data={"modo": "bipando", "bipado": id_item, "item_conferido": id_item},
                    follow_redirects=False)
    assert r.status_code in (200, 302, 303), r.text

    assert list(_situacoes(id_dev).values()) == ["recebido"]
    unidade = db.consultar_um("SELECT status, id_atendimento FROM unidades WHERE id_unidade = ?",
                              (itens[0]["id_unidade"],))
    assert unidade["status"] == EM_ESTOQUE_FARMACIA
    assert not unidade["id_atendimento"]


def test_o_que_nao_foi_bipado_continua_como_nao_voltou(client, admin_headers):
    """A proteção segue valendo: o que a farmácia não bipou fica pendente na sala."""
    ida = _atendimento(unidade=HEMO)
    ids = []
    for n, (codigo, aghu, lote) in enumerate(
            [("07899100895201", "895201", "LBIP2"), ("07899100895202", "895202", "LBIP3")]):
        _peca(codigo, aghu=aghu, lote=lote, farmacia=HEMO)
        assert fluxo.bipar(operacao="dispensar_sala", codigo=codigo, usuario=FARMACIA["username"],
                           id_atendimento=ida, farmacia=HEMO)["ok"]
    pend = dispensacoes.pendente_do_atendimento(ida)
    dispensacoes.confirmar(id_dispensacao=pend["id_dispensacao"], logado=SALA)
    for codigo in ("07899100895201", "07899100895202"):
        assert devolucoes.bipar(codigo=codigo, id_atendimento=ida, usuario=SALA["username"],
                                devolvido_por=SALA["nome"])["ok"]
    id_dev = devolucoes.pendente_do_atendimento(ida)["id_devolucao"]
    itens = devolucoes.itens(id_dev, so_pendentes=True)
    ids = [str(i["id_item"]) for i in itens]

    r = client.post(f"/api/devolucoes/{id_dev}/confirmar", headers=admin_headers,
                    data={"modo": "bipando", "bipado": ids[0], "item_conferido": ids},
                    follow_redirects=False)
    assert r.status_code in (200, 302, 303), r.text

    por_item = {str(i["id_item"]): i["situacao"] for i in devolucoes.buscar(id_dev)["itens"]}
    assert por_item[ids[0]] == "recebido"
    assert por_item[ids[1]] == "nao_recebido"


def test_pela_lista_nada_muda(client, admin_headers):
    """O modo lista continua desmarcando o que não voltou."""
    _ida, id_dev = _preparar("07899100895301", "895301", "LBIP4")
    id_item = str(devolucoes.itens(id_dev, so_pendentes=True)[0]["id_item"])

    r = client.post(f"/api/devolucoes/{id_dev}/confirmar", headers=admin_headers,
                    data={"modo": "lista", "item_conferido": id_item}, follow_redirects=False)
    assert r.status_code in (200, 302, 303), r.text
    assert list(_situacoes(id_dev).values()) == ["nao_recebido"]
