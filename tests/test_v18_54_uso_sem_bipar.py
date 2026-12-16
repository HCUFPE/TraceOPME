# tests/test_v18_54_uso_sem_bipar.py
"""v18.54/18.56: a sala marca o material como utilizado sem bipar.

O pedido (29/11/2026): "quando a sala finaliza e o material retorna para a
farmácia, a sala pode ter esquecido um item, acha que pode dar a opção da sala
simplesmente marcar que o material foi utilizada, sem precisar 'bipar' (isso
seria uma opção, pois caso não tenha mais a etiquetas em mãos - tenha jogado no
lixo, por exemplo)."

E, logo depois, as duas travas (v18.56): "essa funcionalidade só deve ficar
disponível com liberação da supervisão e quando algum material foi informado
pela farmácia que não voltou."

As duas travas são o ponto deste arquivo. Na primeira versão a lista trazia
tudo o que estava com a sala, o tempo todo — enquanto o procedimento corre, o
caminho certo é o leitor. Agora a porta só existe no estado em que ela faz
sentido, e só abre com a senha de quem pode responder por isso.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import (EM_ESTOQUE_FARMACIA, EM_SALA,
                                                       TRANSITO_SALA, UTILIZADO)
from src.providers.implementations.opme.security import gerar_hash
from src.providers.implementations.opme.services import (atendimentos, estoque, fechamento,
                                                         fluxo, usuarios)
from src.providers.implementations.opme.utils import hoje_iso

FARM = "HEMODINAMICA - PDT"
SENHA = "Senha2026"
_n = [0]


@pytest.fixture(autouse=True)
def pessoas(client):   # o client cria o banco antes
    """Uma supervisora e uma pessoa da sala, como no resto do sistema."""
    for nome, papel in (("sup54", "supervisao"), ("sala54", "sala-procedimento"),
                        ("farm54", "farmacia")):
        if not db.consultar_um("SELECT 1 FROM usuarios WHERE username = ?", (nome,)):
            db.executar(
                """INSERT INTO usuarios (username, senha_hash, nome, email, setor, papel,
                                         status, criado_em)
                   VALUES (?,?,?,?,?,?,?,?)""",
                (nome, gerar_hash(SENHA), nome.upper(), "", "", papel, "ativo", db.agora()))


def _cenario(quantas=2, farmacia_informou=True):
    """Material da farmácia com a sala; opcionalmente já no estado de pendência.

    "Pendência" aqui é o estado real do fechamento em duas mãos: a sala
    finalizou o uso e o material não entrou na lista de devolução — ou seja, a
    farmácia não o recebeu de volta.
    """
    _n[0] += 1
    ok, idat = atendimentos.abrir({
        "prontuario": f"5454{_n[0]:04d}", "paciente": f"PACIENTE 54 {_n[0]}",
        "sala": "01", "data_procedimento": hoje_iso(), "hora_inicio": "09:00",
        "especialidade": "HEMODINAMICA", "unidade": FARM}, "sala54")
    assert ok, idat
    cod, lote = f"78994454{_n[0]:06d}", f"LOTE54{_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": f"CATETER DO TESTE 54 {_n[0]}", "codigo_barras": cod,
        "codigo_aghu": f"5454{_n[0]:02d}", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": lote, "dVal": "2030-01-01", "quantidade": str(quantas),
        "tipo_entrada": "aquisicao_propria"}, "almox54")
    assert ok, m
    db.executar("""UPDATE unidades SET status = ?, farmacia = ?, id_atendimento = ?
                   WHERE nLote = ?""", (EM_SALA, FARM, idat, lote))
    db.executar("UPDATE atendimentos SET sala_aberta_em = ? WHERE id_atendimento = ?",
                (db.agora(), idat))
    unidades = [u["id_unidade"] for u in
                db.consultar("SELECT id_unidade FROM unidades WHERE nLote = ? ORDER BY id_unidade",
                             (lote,))]
    if farmacia_informou:
        # a sala finaliza sem bipar nenhuma devolução: tudo fica com o paciente,
        # que é o estado em que a farmácia informa "não voltou"
        ok, msg, _enc = fechamento.finalizar_uso(
            idat, {"username": "sala54", "nome": "SALA54"}, devolver=set())
        assert ok, msg
    return idat, unidades


def _marcar(idat, id_unidade, **kw):
    dados = {"motivo": "etiqueta descartada depois do uso",
             "usuario_supervisao": "sup54", "senha_supervisao": SENHA}
    dados.update(kw)
    return fluxo.marcar_utilizado_sem_bipar(id_unidade, idat, "sala54", **dados)


# ------------------------------------------------- trava 1: só o que não voltou
def test_enquanto_o_procedimento_corre_a_lista_nem_existe(client):
    """O caminho normal é o leitor — a porta sem bipagem não pode ficar aberta."""
    idat, unidades = _cenario(2, farmacia_informou=False)
    assert fluxo.pendentes_para_uso_sem_bipar(idat) == []
    r = _marcar(idat, unidades[0])
    assert not r["ok"] and "não voltou" in r["mensagem"]
    assert db.consultar_um("SELECT status FROM unidades WHERE id_unidade = ?",
                           (unidades[0],))["status"] == EM_SALA


def test_depois_que_a_farmacia_informa_a_lista_aparece(client):
    idat, unidades = _cenario(2)
    na_lista = {u["id_unidade"] for u in fluxo.pendentes_para_uso_sem_bipar(idat)}
    assert na_lista == set(unidades)


def test_material_de_outro_paciente_nao_entra(client):
    idat, _u = _cenario(1)
    outro, do_outro = _cenario(1)
    r = _marcar(idat, do_outro[0])
    assert not r["ok"]
    assert db.consultar_um("SELECT status FROM unidades WHERE id_unidade = ?",
                           (do_outro[0],))["status"] == EM_SALA


def test_material_que_voltou_para_a_farmacia_sai_da_lista(client):
    idat, unidades = _cenario(1)
    db.executar("UPDATE unidades SET status = ? WHERE id_unidade = ?",
                (EM_ESTOQUE_FARMACIA, unidades[0]))
    assert fluxo.pendentes_para_uso_sem_bipar(idat) == []


# ------------------------------------------------- trava 2: liberação da supervisão
def test_sem_a_supervisao_nao_registra(client):
    idat, unidades = _cenario(1)
    r = _marcar(idat, unidades[0], usuario_supervisao="", senha_supervisao="")
    assert not r["ok"] and "supervisão" in r["mensagem"].lower()
    assert db.consultar_um("SELECT status FROM unidades WHERE id_unidade = ?",
                           (unidades[0],))["status"] == EM_SALA


def test_a_sala_nao_libera_para_si_mesma(client):
    """Quem opera não pode ser quem autoriza — senão a trava não trava nada."""
    idat, unidades = _cenario(1)
    r = _marcar(idat, unidades[0], usuario_supervisao="sala54", senha_supervisao=SENHA)
    assert not r["ok"] and "Supervisão" in r["mensagem"]


def test_a_farmacia_tambem_nao_libera(client):
    idat, unidades = _cenario(1)
    r = _marcar(idat, unidades[0], usuario_supervisao="farm54", senha_supervisao=SENHA)
    assert not r["ok"] and "Supervisão" in r["mensagem"]


def test_senha_errada_da_supervisao_nao_registra(client):
    idat, unidades = _cenario(1)
    r = _marcar(idat, unidades[0], senha_supervisao="errada123")
    assert not r["ok"]
    assert db.consultar_um("SELECT status FROM unidades WHERE id_unidade = ?",
                           (unidades[0],))["status"] == EM_SALA


def test_sem_motivo_nao_registra(client):
    """O motivo é o que explica, depois, por que o item não foi bipado."""
    idat, unidades = _cenario(1)
    r = _marcar(idat, unidades[0], motivo="")
    assert not r["ok"] and "motivo" in r["mensagem"].lower()


# ------------------------------------------------- com as duas travas atendidas
def test_com_a_liberacao_o_uso_e_registrado(client):
    idat, unidades = _cenario(2)
    r = _marcar(idat, unidades[0])
    assert r["ok"], r.get("mensagem")
    estado = db.consultar_um("SELECT status, id_atendimento FROM unidades WHERE id_unidade = ?",
                             (unidades[0],))
    assert estado["status"] == UTILIZADO and estado["id_atendimento"] == idat
    restantes = {u["id_unidade"] for u in fluxo.pendentes_para_uso_sem_bipar(idat)}
    assert unidades[0] not in restantes and unidades[1] in restantes


def test_fica_registrado_quem_liberou_e_por_que(client):
    idat, unidades = _cenario(1)
    assert _marcar(idat, unidades[0], motivo="etiqueta foi para o lixo")["ok"]
    eventos = db.consultar("SELECT motivo, observacao FROM eventos WHERE id_unidade = ?",
                           (unidades[0],))
    tudo = " ".join(f"{e['motivo'] or ''} {e['observacao'] or ''}" for e in eventos).lower()
    assert "sem bipar" in tudo
    assert "sup54" in tudo, "o nome de quem liberou tem de ficar"
    assert "lixo" in tudo, "o motivo tem de ficar"


def test_a_senha_da_supervisao_nao_fica_guardada(client):
    idat, unidades = _cenario(1)
    assert _marcar(idat, unidades[0])["ok"]
    eventos = db.consultar("SELECT motivo, observacao FROM eventos WHERE id_unidade = ?",
                           (unidades[0],))
    tudo = " ".join(f"{e['motivo'] or ''} {e['observacao'] or ''}" for e in eventos)
    assert SENHA not in tudo


def test_com_a_sala_fechada_nao_registra(client):
    """A regra da v18.9 vale aqui também."""
    idat, unidades = _cenario(1)
    db.executar("UPDATE atendimentos SET sala_aberta_em = NULL WHERE id_atendimento = ?", (idat,))
    r = _marcar(idat, unidades[0])
    assert not r["ok"] and "sala" in r["mensagem"].lower()


def test_sem_escolher_material_nao_faz_nada(client):
    idat, _u = _cenario(1)
    r = _marcar(idat, "")
    assert not r["ok"] and "Escolha" in r["mensagem"]


# ------------------------------------------------- a tela
def test_a_tela_pede_a_liberacao(client):
    tela = open("frontend/src/views/opme/Bipagem.vue", encoding="utf-8").read()
    assert "Marcar como utilizado sem bipar" in tela
    bloco = tela[tela.index('id="sem-bipar"'):tela.index('id="sem-bipar"') + 3500]
    assert "usuario_supervisao" in bloco and "senha_supervisao" in bloco
    assert 'type="password"' in bloco
    assert "não voltaram" in bloco, "a tela diz de onde vem a lista"
    assert "data-confirmar" in bloco


def test_a_tela_tem_trocar_paciente(client):
    """v18.56 — Camila (29/11): "pode ter uma ocorrência e precisar substituir
    um paciente pelo outro". Só troca de paciente na tela; o material dispensado
    continua ligado a quem ele foi."""
    tela = open("frontend/src/views/opme/Bipagem.vue", encoding="utf-8").read()
    assert "Trocar paciente" in tela
    assert "/sala-procedimento/atendimentos" in tela


# ------------------------------------------------- o que a trava NÃO pode pegar
def test_depois_do_aviso_a_sala_bipa_normalmente_sem_supervisao(client):
    """v18.56 — Camila (29/11): "quando o material é sinalizado que não voltou
    para farmácia, a sala pode bipar normalmente o que não foi utilizado. a
    opção de escolher sem bipar (caso tenha perdido a etiqueta) é que deve ser
    feita com a supervisão."

    A trava é da PORTA SEM BIPAGEM, não do estado. Com o leitor na mão, a sala
    resolve sozinha — e este teste existe para que nenhuma trava futura
    atravesse o caminho normal sem querer.
    """
    idat, unidades = _cenario(2)
    codigo = db.consultar_um("SELECT codigo_barras FROM unidades WHERE id_unidade = ?",
                             (unidades[0],))["codigo_barras"]
    # 1) o que foi usado: bipa o uso, sem supervisão nenhuma
    r = fluxo.bipar(operacao="registrar_uso", codigo=codigo, usuario="sala54",
                    id_atendimento=idat)
    assert r["ok"], r.get("mensagem")

    # 2) o que não foi usado: bipa a devolução, também sem supervisão
    r2 = fluxo.bipar(operacao="devolver_nao_utilizado", codigo=codigo, usuario="sala54",
                     id_atendimento=idat, devolvido_por="ENFERMEIRA DA SALA")
    assert r2["ok"], r2.get("mensagem")

    # as duas unidades saíram da pendência pelo leitor, sem ninguém liberar nada:
    # uma virou uso, a outra entrou na devolução (lá ela aguarda a farmácia
    # confirmar, por isso o status ainda é "em_sala" — mas já não é pendência)
    situacao = {u["id_unidade"]: u["status"] for u in db.consultar(
        "SELECT id_unidade, status FROM unidades WHERE id_unidade IN (?, ?)", tuple(unidades))}
    assert UTILIZADO in situacao.values(), situacao
    assert fluxo.pendentes_para_uso_sem_bipar(idat) == [], (
        "resolvido pelo leitor, nada deveria sobrar para a porta sem bipagem")
