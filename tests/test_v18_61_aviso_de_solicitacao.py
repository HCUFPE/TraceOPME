# tests/test_v18_61_aviso_de_solicitacao.py
"""v18.61 — aviso de solicitação de OPME nova: som, frase falada e notificação.

Camila (02/12/2026): "quando existe uma solicitação de OPME, hoje já fica um
alerta na página. Seria possível um alerta sonoro e se possível com uma frase
'Nova solicitação sala X, prontuário XXXX'? E se possível aparecer na tela
aqueles avisos de notificação (que vai se empilhando na tela no canto inferior
direito)?"

O que o servidor precisa dar para isso funcionar é a LISTA dos pedidos em
aberto, não só a contagem: é comparando a lista de agora com a de antes que a
tela descobre o que acabou de chegar. Daí vem a sala e o prontuário da frase.

O som, a voz e a pilha de avisos são da tela — foram conferidos no navegador,
com a sala fazendo o pedido ao vivo. O que se testa aqui é o que o servidor
promete:

  * a lista traz sala e prontuário de cada pedido em aberto;
  * cada farmácia só vê o que é dela;
  * o endereço do aviso é da FARMÁCIA — quem não tem o módulo recebe lista
    vazia, e nunca um erro que derrube a tela;
  * pedido atendido sai da lista (senão a tela anunciaria de novo).
"""
from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import atendimentos, solicitacoes
from src.providers.implementations.opme.utils import hoje_iso

HEMO, BLOCO = "HEMODINAMICA - PDT", "BLOCO CIRURGICO"
_n = [0]


def _pedido(unidade=HEMO, sala="3", chave="hemodinamica", quantas=2):
    """Abre um atendimento e faz a sala pedir material."""
    _n[0] += 1
    ok, ida = atendimentos.abrir(
        {"prontuario": f"61{_n[0]:05d}", "paciente": f"PACIENTE {_n[0]}", "unidade": unidade,
         "sala": sala, "especialidade": "HEMODINAMICA",
         "data_procedimento": hoje_iso()}, "admin")
    assert ok, ida
    linhas = solicitacoes.linhas(chave)[:quantas]
    ok, m = solicitacoes.salvar_formulario(
        ida, chave, {str(l["linha"]): 1 for l in linhas}, {}, "sala1")
    assert ok, m
    return ida, f"61{_n[0]:05d}"


def _chaves(unidade=""):
    return {p["chave"] for p in solicitacoes.resumo_para_alerta(unidade)}


# ------------------------------------------------------------------ a lista
def test_a_lista_traz_sala_e_prontuario(client):
    ida, pront = _pedido(sala="3")
    achado = next(p for p in solicitacoes.resumo_para_alerta() if p["chave"] == ida)
    assert achado["sala"] == "03"          # o sistema padroniza a sala com dois dígitos
    assert achado["prontuario"] == pront
    assert achado["unidade"] == HEMO
    assert achado["faltando"] >= 1


def test_a_lista_bate_com_a_contagem_do_alerta(client):
    _pedido()
    assert len(solicitacoes.resumo_para_alerta()) == solicitacoes.contar_em_aberto()
    assert len(solicitacoes.resumo_para_alerta(HEMO)) == solicitacoes.contar_em_aberto(HEMO)


def test_cada_farmacia_ve_so_o_que_e_dela(client):
    meu, _p = _pedido(unidade=HEMO)
    outro, _p2 = _pedido(unidade=BLOCO, chave="ortopedia")
    assert meu in _chaves(HEMO) and meu not in _chaves(BLOCO)
    assert outro in _chaves(BLOCO) and outro not in _chaves(HEMO)
    assert {meu, outro} <= _chaves()        # sem unidade, as duas aparecem


def test_pedido_atendido_sai_da_lista(client):
    """Se continuasse na lista, a tela anunciaria o mesmo pedido para sempre."""
    ida, _p = _pedido()
    assert ida in _chaves()
    db.executar("UPDATE solicitacoes SET finalizada_em = ? WHERE id_atendimento = ?",
                (db.agora(), ida))
    assert ida not in _chaves()


def test_pedido_cancelado_sai_da_lista(client):
    ida, _p = _pedido()
    db.executar("UPDATE solicitacoes SET cancelada_em = ? WHERE id_atendimento = ?",
                (db.agora(), ida))
    assert ida not in _chaves()


# --------------------------------------------------------------- o endereço
def test_o_endereco_do_aviso_responde_a_farmacia(client, admin_headers):
    ida, pront = _pedido(sala="7")
    r = client.get("/api/farmacia/alerta-solicitacoes", headers=admin_headers)
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["ok"] is True and corpo["n"] == len(corpo["lista"])
    achado = next(p for p in corpo["lista"] if p["chave"] == ida)
    assert achado["sala"] == "07" and achado["prontuario"] == pront


def test_sem_login_o_aviso_nao_vaza(client):
    _pedido()
    r = client.get("/api/farmacia/alerta-solicitacoes")
    assert r.status_code in (401, 403), "dado de paciente não sai sem autenticação"


def test_o_aviso_nunca_derruba_a_tela(client, admin_headers, monkeypatch):
    """Se a consulta falhar, o aviso cala — não devolve erro para a tela."""
    from src.controllers import farmacia_controller
    monkeypatch.setattr(
        "src.providers.implementations.opme.services.solicitacoes.resumo_para_alerta",
        lambda *a, **k: (_ for _ in ()).throw(RuntimeError("banco fora do ar")))
    r = client.get("/api/farmacia/alerta-solicitacoes", headers=admin_headers)
    assert r.status_code == 200
    assert r.json() == {"ok": False, "n": 0, "lista": []}
    assert farmacia_controller.MODULO == "farmacia"


# ------------------------------------------- a lista também vai no envelope
def test_a_tela_da_farmacia_ja_recebe_a_lista(client, admin_headers):
    """Assim o primeiro desenho da tela já sabe o que está aberto."""
    ida, _p = _pedido()
    r = client.get("/api/farmacia/solicitacoes", headers=admin_headers)
    assert r.status_code == 200
    d = r.json()["dados"]
    assert d["pedidos_opme_abertos"] == len(d["pedidos_opme_lista"])
    assert any(p["chave"] == ida for p in d["pedidos_opme_lista"])


def test_a_tela_da_sala_nao_recebe_a_lista(client, admin_headers):
    """v18.7.3: o alerta é da farmácia. A sala não ouve o pedido que ela fez."""
    _pedido()
    r = client.get("/api/procedimentos", headers=admin_headers)
    assert r.status_code == 200
    assert "pedidos_opme_lista" not in r.json()["dados"]
