# tests/test_v18_53_finalizar_sem_travar.py
"""v18.53: finalizar a dispensa não exige mais motivo.

Camila (29/11/2026), sobre o bloco "Finalizar a dispensa com item faltando",
que pedia o motivo com asterisco de obrigatório: "eu não quero que tenha isso.
isso vai travar a dispensa."

Ela tem razão, e o risco é maior do que o incômodo: quem está com o paciente na
sala não pode ficar preso numa caixa de texto para encerrar a dispensa. O
motivo continua sendo gravado quando escrito, e a divergência continua indo
para a auditoria — o sistema passa a registrar o que aconteceu em vez de
impedir que aconteça.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import atendimentos, solicitacoes
from src.providers.implementations.opme.utils import hoje_iso

_n = [0]


def _pedido_com_item_faltando():
    _n[0] += 1
    ok, idat = atendimentos.abrir({
        "prontuario": f"5353{_n[0]:04d}", "paciente": f"PACIENTE 53 {_n[0]}",
        "sala": "01", "data_procedimento": hoje_iso(), "hora_inicio": "09:00",
        "especialidade": "HEMODINAMICA", "unidade": "HEMODINAMICA - PDT"}, "camila53")
    assert ok, idat
    ok, m = solicitacoes.adicionar_avulso(idat, "87578", 2, f"FIO GUIA 53 {_n[0]}", "sala53")
    assert ok, m
    return idat


def test_finaliza_sem_motivo_mesmo_com_item_faltando(client):
    """O caso da Camila: não pode travar."""
    idat = _pedido_com_item_faltando()
    assert solicitacoes.situacao(idat)["qtd_faltando"] > 0
    ok, msg = solicitacoes.finalizar(idat, "farmaceutica")
    assert ok, f"travou: {msg}"
    assert solicitacoes.situacao(idat)["finalizada_em"]


def test_o_motivo_escrito_continua_sendo_guardado(client):
    idat = _pedido_com_item_faltando()
    ok, _m = solicitacoes.finalizar(idat, "farmaceutica", "sem estoque na farmacia")
    assert ok
    assert solicitacoes.situacao(idat)["motivo_faltas"] == "sem estoque na farmacia"


def test_a_divergencia_continua_na_auditoria(client):
    """Não exigir o motivo não pode virar não registrar o que faltou."""
    idat = _pedido_com_item_faltando()
    assert solicitacoes.finalizar(idat, "farmaceutica")[0]
    eventos = db.consultar("SELECT tipo FROM eventos WHERE id_atendimento = ?", (idat,))
    assert any(e["tipo"] == "solicitacao_divergente" for e in eventos), \
        "a divergência tem de ficar registrada mesmo sem motivo escrito"


def test_as_travas_que_devem_continuar(client):
    """Finalizar duas vezes, ou finalizar o que a sala cancelou, continua barrado."""
    idat = _pedido_com_item_faltando()
    assert solicitacoes.finalizar(idat, "farmaceutica")[0]
    ok, msg = solicitacoes.finalizar(idat, "farmaceutica")
    assert not ok and "já foi finalizada" in msg

    outro = _pedido_com_item_faltando()
    solicitacoes.cancelar(outro, "sala53", "a sala desistiu do procedimento")
    ok, msg = solicitacoes.finalizar(outro, "farmaceutica")
    assert not ok and "cancelada" in msg.lower()


def test_a_tela_nao_pede_mais_motivo_obrigatorio(client):
    tela = open("frontend/src/views/opme/Bipagem.vue", encoding="utf-8").read()
    assert "Finalizar a dispensa com item faltando" not in tela
    assert "Finalizar dispensa assim mesmo" not in tela
    assert "Finalizar dispensa" in tela
    assert "anotar o motivo do que faltou (opcional)" in tela
    # o campo de motivo não pode voltar a ser obrigatório
    inicio = tela.index('id="finalizar"')
    bloco = tela[inicio:inicio + 2000]
    assert 'class="obrigatorio"' not in bloco and "required" not in bloco
