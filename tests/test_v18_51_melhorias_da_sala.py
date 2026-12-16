# tests/test_v18_51_melhorias_da_sala.py
"""v18.51: três pedidos da Camila (29/11/2026).

1. "na lista de solicitações, pode vir primeiro mais mais pedidos? para que a
   pessoa não fique passando a lista até o final? (...) ou melhor, tudo que eu
   for pedido, ficar nas primeiras linhas do pedido."

2. "Quando a farmácia for atender o pedido da sala, já tem a opção de 'marcar
   como atendido', mas pode também ter a opção de 'Falta no estoque' e 'Não é
   OPME'. (a sala de procedimento está usando para solicitar alguns materiais
   que não são OPME, por isso é importante ter essa opção)."

3. "tem como colocar um filtro de 'turno'? em todas as telas que aparecem a
   lista de procedimentos. até 12h é 'manhã'. para frente é 'tarde'."
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import atendimentos, solicitacoes
from src.providers.implementations.opme.utils import TURNOS, faixa_turno, hoje_iso, rotulo_turno

_n = [0]


def _atendimento(hora="", unidade="HEMODINAMICA - PDT", sala="01"):
    _n[0] += 1
    ok, idat = atendimentos.abrir({
        "prontuario": f"5151{_n[0]:04d}", "paciente": f"PACIENTE 51 {_n[0]}",
        "sala": sala, "data_procedimento": hoje_iso(), "hora_inicio": hora,
        "especialidade": "HEMODINAMICA", "unidade": unidade}, "camila51")
    assert ok, idat
    return idat


# ------------------------------------------------------------ 1. ordem do formulário
def test_o_que_ja_esta_no_pedido_vem_nas_primeiras_linhas(client):
    idat = _atendimento()
    chave = next(iter(solicitacoes.FORMULARIOS))
    linhas = solicitacoes.formulario_da_tela(idat, chave)
    assert len(linhas) > 3, "o formulário precisa ter linhas para este teste valer"
    # pede uma linha lá do fim da lista
    alvo = linhas[-1]
    ok, m = solicitacoes.salvar_formulario(
        idat, chave, {str(alvo["linha"]): "2"},
        {str(alvo["linha"]): "tipo teste"} if alvo["pede_especificacao"] else {}, "camila51")
    assert ok, m
    depois = solicitacoes.formulario_da_tela(idat, chave)
    assert depois[0]["linha"] == alvo["linha"], "o já pedido tem de subir para o topo"
    assert depois[0]["ja_pedido"] is True
    assert depois[0]["quantidade"] == 2
    assert all(not l["ja_pedido"] for l in depois[1:])


def test_o_mais_pedido_vem_antes_do_menos_pedido(client):
    chave = next(iter(solicitacoes.FORMULARIOS))
    base = solicitacoes.formulario_da_tela(_atendimento(), chave)
    popular = base[-1]                      # a última linha da ordem alfabética
    for _ in range(3):                      # três solicitações diferentes pedem ela
        idat = _atendimento()
        ok, m = solicitacoes.salvar_formulario(
            idat, chave, {str(popular["linha"]): "1"},
            {str(popular["linha"]): "tipo teste"} if popular["pede_especificacao"] else {},
            "camila51")
        assert ok, m
    nova = solicitacoes.formulario_da_tela(_atendimento(), chave)
    # a lista inteira vem do mais pedido para o menos pedido
    frequencias = [l["vezes_pedido"] for l in nova]
    assert frequencias == sorted(frequencias, reverse=True), frequencias
    posicao = next(i for i, l in enumerate(nova) if l["linha"] == popular["linha"])
    assert nova[posicao]["vezes_pedido"] >= 3
    assert nova[posicao]["ja_pedido"] is False, "neste atendimento ainda não foi pedida"
    # e ela subiu: era a última da ordem alfabética
    assert posicao < len(nova) - 1


def test_a_contagem_e_por_solicitacao_e_nao_por_unidade(client):
    """Pedir 9 unidades numa cirurgia conta 1, não 9."""
    chave = next(iter(solicitacoes.FORMULARIOS))
    linha = solicitacoes.formulario_da_tela(_atendimento(), chave)[0]
    antes = solicitacoes.vezes_pedido().get(
        (linha["codigos"] or linha["descricao"]).strip().upper(), 0)
    idat = _atendimento()
    solicitacoes.salvar_formulario(
        idat, chave, {str(linha["linha"]): "9"},
        {str(linha["linha"]): "tipo teste"} if linha["pede_especificacao"] else {}, "camila51")
    depois = solicitacoes.vezes_pedido().get(
        (linha["codigos"] or linha["descricao"]).strip().upper(), 0)
    assert depois == antes + 1


def test_a_tela_pinta_de_verde_o_que_ja_foi_pedido(client):
    tela = open("frontend/src/views/opme/SalaSolicitacao.vue", encoding="utf-8").read()
    assert "ja-pedido" in tela and "já pedido" in tela


# ------------------------------------------------------------ 2. respostas da farmácia
def _linha_pedida():
    idat = _atendimento()
    ok, m = solicitacoes.adicionar_avulso(idat, "87578", 2, "FIO GUIA PARA O TESTE 51", "camila51")
    assert ok, m
    return idat, solicitacoes.situacao(idat)["linhas"][0]


def test_falta_no_estoque_e_nao_e_opme_sao_respostas_diferentes(client):
    idat, linha = _linha_pedida()
    ok, msg = solicitacoes.marcar_falta(idat, linha["id_item"], "", "farmaceutica",
                                        tipo="nao_opme")
    assert ok, msg
    atual = solicitacoes.situacao(idat)["linhas"][0]
    assert atual["status"] == "falta"
    assert atual["falta_tipo"] == "nao_opme"
    assert atual["falta_rotulo"] == "não é OPME"
    assert "não é OPME" in atual["falta_motivo"].lower() or "OPME" in atual["falta_motivo"]

    solicitacoes.marcar_falta(idat, linha["id_item"], "", "farmaceutica", falta=False)
    ok, msg = solicitacoes.marcar_falta(idat, linha["id_item"], "", "farmaceutica",
                                        tipo="sem_estoque")
    assert ok, msg
    atual = solicitacoes.situacao(idat)["linhas"][0]
    assert atual["falta_tipo"] == "sem_estoque" and atual["falta_rotulo"] == "sem estoque"


def test_o_botao_nao_exige_motivo_escrito(client):
    """Quem está atendendo não pode ser obrigado a digitar para dizer o óbvio."""
    idat, linha = _linha_pedida()
    ok, _m = solicitacoes.marcar_falta(idat, linha["id_item"], "", "farmaceutica",
                                       tipo="sem_estoque")
    assert ok
    assert solicitacoes.situacao(idat)["linhas"][0]["falta_motivo"]


def test_motivo_escrito_continua_valendo(client):
    """O caminho antigo (motivo livre) não some."""
    idat, linha = _linha_pedida()
    ok, _m = solicitacoes.marcar_falta(idat, linha["id_item"],
                                       "o fornecedor nao entregou ainda", "farmaceutica")
    assert ok
    atual = solicitacoes.situacao(idat)["linhas"][0]
    assert atual["falta_motivo"] == "o fornecedor nao entregou ainda"
    assert atual["falta_tipo"] == "sem_estoque"


def test_resposta_desconhecida_e_recusada(client):
    idat, linha = _linha_pedida()
    ok, msg = solicitacoes.marcar_falta(idat, linha["id_item"], "", "f", tipo="qualquer_coisa")
    assert not ok and "desconhecida" in msg.lower()


def test_desfazer_devolve_a_linha_para_a_fila(client):
    idat, linha = _linha_pedida()
    solicitacoes.marcar_falta(idat, linha["id_item"], "", "f", tipo="nao_opme")
    ok, _m = solicitacoes.marcar_falta(idat, linha["id_item"], "", "f", falta=False)
    assert ok
    atual = solicitacoes.situacao(idat)["linhas"][0]
    assert atual["status"] != "falta" and not atual["falta_tipo"]


def test_a_tela_da_farmacia_tem_os_dois_botoes(client):
    painel = open("frontend/src/components/opme/SolicitacaoPainel.vue", encoding="utf-8").read()
    assert "falta no estoque" in painel and "não é OPME" in painel
    assert "nao_opme" in painel and "sem_estoque" in painel


# ------------------------------------------------------------ 3. turno
def test_a_regra_dos_turnos_e_a_da_camila(client):
    """Até 12h é manhã; para frente é tarde. Só esses dois."""
    assert list(TURNOS) == ["manha", "tarde"]
    assert faixa_turno("manha") == ("00:00", "12:00")
    assert faixa_turno("tarde") == ("12:00", "23:59")


def test_link_antigo_com_turno_noite_continua_valendo(client):
    assert faixa_turno("noite") == faixa_turno("tarde")
    assert rotulo_turno("noite") == "Tarde"


def test_o_filtro_separa_manha_de_tarde(client):
    de_manha = _atendimento(hora="08:30")
    de_tarde = _atendimento(hora="14:00")
    fim_do_dia = _atendimento(hora="19:30")     # antes caía num terceiro turno
    manha = {a["id_atendimento"] for a in atendimentos.listar(hoje_iso(), turno="manha")}
    tarde = {a["id_atendimento"] for a in atendimentos.listar(hoje_iso(), turno="tarde")}
    assert de_manha in manha and de_manha not in tarde
    assert de_tarde in tarde and de_tarde not in manha
    assert fim_do_dia in tarde, "19:30 é tarde pela regra da Camila"


def test_meio_dia_em_ponto_e_tarde(client):
    meio_dia = _atendimento(hora="12:00")
    assert meio_dia in {a["id_atendimento"] for a in atendimentos.listar(hoje_iso(), turno="tarde")}
    assert meio_dia not in {a["id_atendimento"] for a in atendimentos.listar(hoje_iso(), turno="manha")}


def test_sem_hora_cadastrada_fica_fora_do_filtro_e_nao_no_turno_errado(client):
    sem_hora = _atendimento(hora="")
    for t in ("manha", "tarde"):
        assert sem_hora not in {a["id_atendimento"]
                                for a in atendimentos.listar(hoje_iso(), turno=t)}
    assert sem_hora in {a["id_atendimento"] for a in atendimentos.listar(hoje_iso())}


def test_as_tres_telas_de_procedimentos_tem_o_filtro(client, admin_headers):
    for url in ("/api/procedimentos", "/api/farmacia/atendimentos",
                "/api/sala-procedimento/atendimentos"):
        r = client.get(url, headers=admin_headers)
        assert r.status_code == 200, url
        dados = r.json()["dados"]
        assert "turnos" in dados and "turno" in dados, url
        assert list(dados["turnos"]) == ["manha", "tarde"], url
    for arquivo in ("frontend/src/views/opme/Procedimentos.vue",
                    "frontend/src/views/opme/FarmaciaAtendimentos.vue",
                    "frontend/src/views/opme/SalaAtendimentos.vue"):
        assert 'name="turno"' in open(arquivo, encoding="utf-8").read(), arquivo
