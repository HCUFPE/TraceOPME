"""v18.67 — a folha de separação do pedido continua ao alcance depois de atender."""

from src.providers.implementations.opme.services import solicitacoes
from tests.test_v18_66_conferencia_do_uso import HEMO, SALA, _atendimento


def _pedir(ida: str) -> None:
    """A sala pede um item avulso para este atendimento."""
    ok, msg = solicitacoes.adicionar_avulso(ida, "", 1, "FIO GUIA 0,035", SALA["username"])
    assert ok, msg


def test_atendida_sai_de_em_aberto_mas_continua_imprimivel(client):
    ida = _atendimento(unidade=HEMO)
    _pedir(ida)
    assert any(p["id_atendimento"] == ida for p in solicitacoes.em_aberto(HEMO))
    assert not any(p["id_atendimento"] == ida for p in solicitacoes.atendidas(HEMO))

    assert solicitacoes.finalizar(ida, SALA["username"], "Atendido")[0]

    assert not any(p["id_atendimento"] == ida for p in solicitacoes.em_aberto(HEMO))
    assert any(p["id_atendimento"] == ida for p in solicitacoes.atendidas(HEMO))


def test_a_folha_abre_depois_de_atendida(client, admin_headers):
    ida = _atendimento(unidade=HEMO)
    _pedir(ida)
    assert solicitacoes.finalizar(ida, SALA["username"], "Atendido")[0]

    r = client.get(f"/api/farmacia/atendimento/{ida}/solicitacao/imprimir", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["dados"]["sol"]["existe"] is True


def test_a_tela_do_procedimento_sabe_da_solicitacao(client, admin_headers):
    """A farmácia imprime o pedido direto da tela do procedimento."""
    ida = _atendimento(unidade=HEMO)
    _pedir(ida)
    r = client.get(f"/api/farmacia/procedimento/{ida}", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["dados"]["solicitacao"]["existe"] is True


def test_cancelada_nao_entra_na_lista(client):
    ida = _atendimento(unidade=HEMO)
    _pedir(ida)
    assert solicitacoes.cancelar(ida, SALA["username"], "Cirurgia suspensa")[0]
    assert not any(p["id_atendimento"] == ida for p in solicitacoes.atendidas(HEMO))
