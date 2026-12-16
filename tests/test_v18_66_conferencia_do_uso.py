# tests/test_v18_66_conferencia_do_uso.py
"""v18.66 — o bipe para de escolher calado, e a conta fecha por material.

Camila (04/12/2026): "eu preciso que seja revisado o fluxo dessas bipagens.
está dando muito erro. (...) estou tendo muitos problemas de conferência do que
realmente está sendo utilizado e voltado para a sala. isso é urgente."

O fluxo que ela descreve é simples: a farmácia da unidade dispensa para a sala
da unidade, a sala dá ciência, usa o dispensado ou um extra, devolve o que
sobrou, a farmácia dá ciente. A raiz de quase todos os erros estava num detalhe
que o sistema escondia:

    O CÓDIGO DE BARRAS IDENTIFICA O PRODUTO, NÃO A PEÇA.

Havia 20 fios guia iguais no banco; o bipe escolhia um por validade e não dizia
qual. Quem bipava achava que registrara a peça da mão, e o sistema debitara
outra. Daí saíam a peça dispensada encalhada como "não voltou", o estoque da
outra farmácia debitado errado e o mesmo material bipado duas vezes sem ninguém
notar — foi o que aconteceu no prontuário 22451140, em 04/12/2026:

    15:18:42  bipa o uso  -> pega o fio guia DISPENSADO            (certo)
    15:20:42  bipa de novo -> pega um do estoque do Bloco Cirúrgico (uso sem dispensação)
    15:25:07  exclui o bip do dispensado                            (ele volta a ficar na sala)
    = a peça dispensada virou "não voltou" e o uso ficou na do estoque

Esta bateria garante as três mudanças:

1. Material extra é ESCOLHA: o bipe que cai numa peça da prateleira para e
   pergunta, mostrando o que a farmácia mandou e o que já foi usado. Nada é
   gravado enquanto a pergunta está de pé. O caminho continua existindo — na
   hemodinâmica a farmácia fica ao lado da sala e isso é o fluxo de urgência.
2. O bipe DIZ qual peça pegou e de onde.
3. A conta fecha POR MATERIAL, e a tela mostra a linha torta antes de concluir.
"""
import logging

import pytest
from fastapi.testclient import TestClient

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA
from src.providers.implementations.opme.services import (
    atendimentos, caixas, caixas_consignado, devolucoes, dispensacoes, estoque, fechamento, fluxo)
from src.providers.implementations.opme.utils import hoje_iso

HEMO = "HEMODINAMICA - PDT"
BLOCO = "BLOCO CIRURGICO"
SALA = {"username": "sala1", "nome": "Enf. Teste", "papel": "sala-procedimento"}
FARMACIA = {"username": "farm1", "nome": "Farmácia Teste", "papel": "farmacia"}
_n = [0]


def _peca(codigo, *, aghu, lote, farmacia=HEMO, val="2030-06-30"):
    _n[0] += 1
    ok, m = estoque.cadastrar_manual(
        {"xProd": f"MATERIAL 66 {_n[0]}", "codigo_barras": codigo, "codigo_aghu": aghu,
         "fornecedor": "F66", "marca_fabricante": "M66", "nLote": lote, "dVal": val,
         "quantidade": "1", "tipo_entrada": "aquisicao_propria"}, "admin", farmacia)
    assert ok, m
    return db.escalar("SELECT id_unidade FROM unidades WHERE codigo_barras = ? AND nLote = ? "
                      "ORDER BY criado_em DESC LIMIT 1", (codigo, lote))


def _atendimento(unidade=HEMO):
    _n[0] += 1
    ok, ida = atendimentos.abrir(
        {"prontuario": f"67{_n[0]:05d}", "paciente": f"PACIENTE 66 {_n[0]}", "unidade": unidade,
         "sala": f"{670 + _n[0]}", "especialidade": "CARDIO",
         "data_procedimento": hoje_iso()}, "admin")
    assert ok, ida
    db.executar("UPDATE atendimentos SET sala_aberta_em = ? WHERE id_atendimento = ?",
                (db.agora(), ida))
    return ida


def _dispensar_e_receber(codigo, ida):
    r = fluxo.bipar(operacao="dispensar_sala", codigo=codigo, usuario="farm1",
                    id_atendimento=ida, farmacia=HEMO)
    assert r["ok"], r.get("mensagem")
    d = dispensacoes.pendente_do_atendimento(ida)
    ok, m = dispensacoes.confirmar(id_dispensacao=d["id_dispensacao"], modo="lista", logado=SALA)
    assert ok, m
    return r["item"]["id_unidade"]


# ======================================= 1. o extra deixa de ser invisível
def test_bipar_a_peca_dispensada_nao_pergunta_nada(client):
    """O caminho normal continua sem atrito nenhum."""
    ida = _atendimento()
    _peca("07899100000011", aghu="466100", lote="L66OK")
    peca = _dispensar_e_receber("07899100000011", ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000011", usuario="sala1",
                    id_atendimento=ida)
    assert r["ok"], r.get("mensagem")
    assert r["item"]["id_unidade"] == peca
    assert r["item"]["origem"] == "dispensada"
    assert "dispensada pela farmácia" in r["item"]["origem_rotulo"]


def test_a_peca_da_prateleira_para_e_pergunta(
    client: TestClient, caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """O aviso aguarda confirmação sem gravar o uso nem gerar erro técnico."""
    ida = _atendimento()
    peca = _peca("07899100000028", aghu="466101", lote="L66EXTRA")
    monkeypatch.setattr(logging.getLogger("opme"), "propagate", True)
    with caplog.at_level(logging.ERROR, logger="opme"):
        r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000028", usuario="sala1",
                        id_atendimento=ida)
    assert not r["ok"] and r["aviso_extra"], r
    assert r["titulo"] == "MATERIAL EXTRA — CONFIRA ANTES"
    assert "NÃO foi dispensada para este paciente" in r["mensagem"]
    assert r["escolhido"]["id_unidade"] == peca and r["escolhido"]["lote"] == "L66EXTRA"
    assert r["na_sala"] == [] and r["ja_usadas"] == []
    assert not r["precisa_motivo"]
    # nada foi gravado
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (peca,)) == EM_ESTOQUE_FARMACIA
    assert fluxo.lista_uso(ida) == []
    assert all(registro.levelno < logging.ERROR for registro in caplog.records)


def test_repetir_codigo_compartilhado_exige_confirmar_outra_peca(
    client: TestClient, admin_headers: dict[str, str],
) -> None:
    """A segunda leitura apenas consulta o estoque até a escolha explícita."""
    ida = _atendimento()
    codigo = "07899100000219"
    _peca(codigo, aghu="466117", lote="L66REPETIDO")
    primeira = _dispensar_e_receber(codigo, ida)
    _peca(codigo, aghu="466117", lote="L66REPETIDO")
    segunda = _dispensar_e_receber(codigo, ida)
    corpo = {"operacao": "registrar_uso", "codigo": codigo, "atendimento": ida}

    resposta = client.post("/api/bipar", json=corpo, headers=admin_headers).json()
    assert resposta["ok"], resposta
    usada = resposta["item"]["id_unidade"]
    assert usada in (primeira, segunda)
    restante = segunda if usada == primeira else primeira
    resposta = client.post("/api/bipar", json=corpo, headers=admin_headers).json()
    assert not resposta["ok"] and resposta["leitura_repetida"]
    assert [opcao["id_unidade"] for opcao in resposta["opcoes"]] == [restante]
    assert [i["id_unidade"] for i in fluxo.lista_uso(ida)] == [usada]

    resposta = client.post("/api/bipar", json={**corpo, "id_unidade": restante},
                           headers=admin_headers).json()
    assert resposta["ok"] and resposta["item"]["id_unidade"] == restante


def test_ler_identificador_individual_da_segunda_peca_dispensa_confirmacao(client: TestClient) -> None:
    """Uma identificação individual continua selecionando diretamente a peça."""
    ida = _atendimento()
    codigo = "07899100000226"
    _peca(codigo, aghu="466118", lote="L66INDIVIDUAL")
    primeira = _dispensar_e_receber(codigo, ida)
    _peca(codigo, aghu="466118", lote="L66INDIVIDUAL")
    segunda = _dispensar_e_receber(codigo, ida)

    for id_unidade in (primeira, segunda):
        resultado = fluxo.bipar(operacao="registrar_uso", codigo=id_unidade, usuario="sala1",
                                id_atendimento=ida)
        assert resultado["ok"] and resultado["item"]["id_unidade"] == id_unidade


def test_confirmando_o_extra_o_uso_entra_e_fica_marcado_como_extra(client):
    ida = _atendimento()
    peca = _peca("07899100000035", aghu="466102", lote="L66EX2")
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000035", usuario="sala1",
                    id_atendimento=ida, confirmar_extra=True)
    assert r["ok"], r.get("mensagem")
    assert r["item"]["id_unidade"] == peca and r["item"]["origem"] == "extra"
    assert "prateleira da Farmácia da Hemodinâmica" in r["item"]["origem_rotulo"]
    assert db.escalar("""SELECT COUNT(*) FROM eventos WHERE id_unidade = ?
                         AND tipo = 'saida_sem_dispensacao'""", (peca,)) == 1


def test_a_pergunta_mostra_o_que_a_farmacia_mandou(client):
    """O caso da Gabriely visto pela sala: a peça certa está ali do lado."""
    ida = _atendimento()
    _peca("07899100000042", aghu="466103", lote="L66MANDADA")
    _peca("07899100000059", aghu="466103", lote="L66PRATELEIRA")
    dispensada = _dispensar_e_receber("07899100000042", ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000059", usuario="sala1",
                    id_atendimento=ida)
    assert not r["ok"], r
    # a peça dispensada está na sala: o sistema oferece a escolha antes de falar em extra
    assert r.get("escolha") or r.get("aviso_extra"), r
    ids = {o["id_unidade"] for o in (r.get("opcoes") or r.get("na_sala") or [])}
    assert dispensada in ids, r


def test_a_pergunta_avisa_que_o_material_ja_foi_registrado(client):
    """O caso de hoje: segundo bipe do mesmo material no mesmo paciente."""
    ida = _atendimento()
    _peca("07899100000066", aghu="466104", lote="L66UM")
    _peca("07899100000073", aghu="466104", lote="L66DOIS")
    dispensada = _dispensar_e_receber("07899100000066", ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000066", usuario="sala1",
                    id_atendimento=ida)
    assert r["ok"] and r["item"]["id_unidade"] == dispensada

    # segunda leitura do mesmo material: não há mais peça na sala, então cai no extra
    r2 = fluxo.bipar(operacao="registrar_uso", codigo="07899100000073", usuario="sala1",
                     id_atendimento=ida)
    assert not r2["ok"] and r2["aviso_extra"], r2
    assert "Você já registrou 1 unidade(s) deste material" in r2["mensagem"]
    assert [p["id_unidade"] for p in r2["ja_usadas"]] == [dispensada]


def test_a_pergunta_do_extra_de_outra_farmacia_exige_o_motivo(client):
    ida = _atendimento(HEMO)
    _peca("07899100000080", aghu="466105", lote="L66BLOCO", farmacia=BLOCO)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000080", usuario="sala1",
                    id_atendimento=ida)
    assert not r["ok"] and r["aviso_extra"] and r["precisa_motivo"], r
    assert "não é a farmácia deste procedimento" in r["mensagem"]


def test_peca_de_caixa_da_sala_nao_vira_pergunta(client):
    """Caixa de sala tem fluxo próprio; o aviso só vale para a prateleira."""
    ida = _atendimento()
    peca = _peca("07899100000097", aghu="466106", lote="L66CAIXA")
    db.executar("UPDATE unidades SET id_caixa = 'CX-66' WHERE id_unidade = ?", (peca,))
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000097", usuario="sala1",
                    id_atendimento=ida)
    assert r["ok"], r.get("mensagem")
    assert r["item"]["origem"] == "caixa"


# ================================= 2. o bipe diz de onde saiu a peça
def test_a_origem_vem_em_toda_leitura_de_uso(client):
    ida = _atendimento()
    _peca("07899100000103", aghu="466107", lote="L66ORIG")
    _dispensar_e_receber("07899100000103", ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000103", usuario="sala1",
                    id_atendimento=ida)
    assert set(("origem", "origem_rotulo")) <= set(r["item"])
    assert r["item"]["lote"] == "L66ORIG" and r["item"]["validade"] == "30/06/2030"


@pytest.mark.parametrize("origem,numero", [("extra", 0), ("dispensada", 1), ("caixa", 2), ("outra", 3)])
def test_a_origem_aparece_ao_reabrir_a_bipagem(
    client: TestClient, admin_headers: dict[str, str], origem: str, numero: int,
) -> None:
    """A lista reaberta mostra a origem gravada no atendimento da leitura."""
    ida = _atendimento()
    codigo = f"0789910000040{numero}"
    peca = _peca(codigo, aghu=f"46615{numero}", lote=f"L66ORIGEM{numero}")
    if origem == "dispensada":
        _dispensar_e_receber(codigo, ida)
    elif origem == "caixa":
        ok, mensagem, caixa = caixas_consignado.criar({"nome": "Caixa para testar a origem"}, "farm1")
        assert ok, mensagem
        assert caixas.adicionar_item(caixa, peca, "farm1")["ok"]
        assert fluxo.bipar(operacao="dispensar_sala", codigo=caixa, usuario="farm1",
                            id_atendimento=ida, farmacia=HEMO)["ok"]
        disp = dispensacoes.pendente_do_atendimento(ida)
        assert dispensacoes.confirmar(id_dispensacao=disp["id_dispensacao"], logado=SALA)[0]
    elif origem == "outra":
        _dispensar_e_receber(codigo, _atendimento())

    bip = fluxo.bipar(operacao="registrar_uso", codigo=peca, usuario="sala1",
                      id_atendimento=ida, confirmar_extra=origem == "extra")
    assert bip["ok"] and bip["item"]["origem"] == origem, bip
    resposta = client.get("/api/bipagem/registrar_uso", params={"atendimento": ida}, headers=admin_headers)
    assert resposta.status_code == 200
    lista = resposta.json()["dados"]["uso_registrado"]["lista"]
    reaberto = next(item for item in lista if item["id_unidade"] == peca)
    assert reaberto["origem"] == bip["item"]["origem"]
    assert reaberto["origem_rotulo"] == bip["item"]["origem_rotulo"]
    if origem == "caixa":
        assert caixa in reaberto["origem_rotulo"] and not reaberto["caixa"]


def test_outras_operacoes_nao_ganham_origem(client):
    ida = _atendimento()
    _peca("07899100000110", aghu="466108", lote="L66DISP")
    r = fluxo.bipar(operacao="dispensar_sala", codigo="07899100000110", usuario="farm1",
                    id_atendimento=ida, farmacia=HEMO)
    assert r["ok"] and "origem" not in r["item"]


# ============================= 3. a conta fecha por material
def test_a_conta_bate_quando_o_fluxo_corre_certo(client):
    ida = _atendimento()
    _peca("07899100000127", aghu="466110", lote="L66C1")
    _peca("07899100000134", aghu="466111", lote="L66C2")
    _dispensar_e_receber("07899100000127", ida)
    _dispensar_e_receber("07899100000134", ida)
    fluxo.bipar(operacao="registrar_uso", codigo="07899100000127", usuario="sala1",
                id_atendimento=ida)
    ok, _m, _d = fechamento.finalizar_uso(ida, SALA)
    assert ok
    conta = {c["codigo_aghu"]: c for c in fechamento.conta_por_material(ida)}
    usado = conta["466110"]
    assert (usado["saiu"], usado["usado"], usado["extra"], usado["volta"], usado["na_sala"]) == (1, 1, 0, 0, 0)
    assert usado["confere"]
    voltando = conta["466111"]
    assert (voltando["saiu"], voltando["usado"], voltando["volta"]) == (1, 0, 1)
    assert voltando["confere"]


def test_a_conta_acusa_a_troca_de_peca(client):
    """A assinatura do caso 22451140: mandou uma, usou outra do mesmo material."""
    ida = _atendimento()
    _peca("07899100000141", aghu="466112", lote="L66MANDOU")
    do_estoque = _peca("07899100000158", aghu="466112", lote="L66USOU")
    _dispensar_e_receber("07899100000141", ida)
    # a sala é perguntada (há peça deste material separada para o paciente) e
    # responde que usou a do estoque mesmo; depois confirma que é extra.
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000158", usuario="sala1",
                    id_atendimento=ida)
    assert not r["ok"] and r.get("escolha"), r
    r = fluxo.bipar(operacao="registrar_uso", codigo="07899100000158", usuario="sala1",
                    id_atendimento=ida, id_unidade=do_estoque, confirmar_extra=True)
    assert r["ok"], r.get("mensagem")
    fechamento.finalizar_uso(ida, SALA)
    c = next(x for x in fechamento.conta_por_material(ida) if x["codigo_aghu"] == "466112")
    assert (c["saiu"], c["usado"], c["extra"]) == (1, 1, 1)
    assert c["volta"] + c["na_sala"] == 1
    assert c["troca"] and not c["confere"], c


def test_a_conta_acusa_a_peca_parada_na_sala(client):
    ida = _atendimento()
    _peca("07899100000165", aghu="466113", lote="L66PARADA")
    _dispensar_e_receber("07899100000165", ida)
    assert fechamento.finalizar_uso(ida, SALA)[0]
    dev = devolucoes.pendente_do_atendimento(ida)
    item = devolucoes.itens(dev["id_devolucao"], so_pendentes=True)[0]
    assert devolucoes.remover_item(item["id_item"], SALA["username"])[0]
    c = next(x for x in fechamento.conta_por_material(ida) if x["codigo_aghu"] == "466113")
    assert c["volta"] == 0 and c["na_sala"] == 1 and c["sem_destino"] and not c["confere"], c


def test_a_conta_nao_conta_como_volta_o_que_a_farmacia_nao_recebeu(client: TestClient) -> None:
    """A recusa da farmácia mantém a unidade entre as sobras da sala."""
    ida = _atendimento()
    codigo = "07899100000233"
    _peca(codigo, aghu="466119", lote="L66FALTOU")
    _dispensar_e_receber(codigo, ida)
    assert fechamento.finalizar_uso(ida, SALA)[0]
    dev = devolucoes.pendente_do_atendimento(ida)
    item = devolucoes.itens(dev["id_devolucao"], so_pendentes=True)[0]
    assert devolucoes.confirmar(id_devolucao=dev["id_devolucao"], operador="farm1",
                               responsavel=FARMACIA, nao_recebidos=[item["id_item"]])[0]

    c = fechamento.conta_por_material(ida)[0]
    assert (c["volta"], c["na_sala"], c["confere"]) == (0, 1, False), c


def test_a_conta_nao_confunde_dispensa_repetida_com_devolucao_anterior(client: TestClient) -> None:
    """Uma devolução anterior não oculta a peça que voltou para a sala."""
    ida = _atendimento()
    codigo = "07899100000257"
    _peca(codigo, aghu="466121", lote="L66REDISPENSA")
    peca = _dispensar_e_receber(codigo, ida)
    assert fechamento.finalizar_uso(ida, SALA)[0]
    dev = devolucoes.pendente_do_atendimento(ida)
    assert devolucoes.confirmar(id_devolucao=dev["id_devolucao"], operador="farm1",
                               responsavel=FARMACIA, encerrar_auto=False)[0]
    assert _dispensar_e_receber(codigo, ida) == peca

    c = fechamento.conta_por_material(ida)[0]
    assert (c["volta"], c["na_sala"], c["confere"]) == (0, 1, False), c


def test_a_conta_reconhece_a_devolucao_da_caixa_antes_e_depois_da_ciencia(client: TestClient) -> None:
    """A contagem por caixa inclui as unidades pendentes e as recebidas."""
    ida = _atendimento()
    codigo = "07899100000240"
    peca = _peca(codigo, aghu="466120", lote="L66CAIXAVOLTA")
    ok, mensagem, id_caixa = caixas_consignado.criar({"nome": "Caixa de revisão"}, "farm1")
    assert ok, mensagem
    assert caixas.adicionar_item(id_caixa, peca, "farm1")["ok"]
    envio = fluxo.bipar(operacao="dispensar_sala", codigo=id_caixa, usuario="farm1",
                        id_atendimento=ida, farmacia=HEMO)
    assert envio["ok"], envio
    dispensa = dispensacoes.pendente_do_atendimento(ida)
    assert dispensacoes.confirmar(id_dispensacao=dispensa["id_dispensacao"], modo="lista", logado=SALA)[0]
    assert fechamento.finalizar_uso(ida, SALA)[0]
    dev = devolucoes.pendente_do_atendimento(ida)
    assert devolucoes.itens(dev["id_devolucao"], so_pendentes=True)[0]["tipo"] == "caixa"

    c = fechamento.conta_por_material(ida)[0]
    assert (c["volta"], c["na_sala"], c["confere"]) == (1, 0, True), c
    assert devolucoes.confirmar(id_devolucao=dev["id_devolucao"], operador="farm1", responsavel=FARMACIA)[0]
    c = fechamento.conta_por_material(ida)[0]
    assert (c["volta"], c["na_sala"], c["confere"]) == (1, 0, True), c


def test_as_linhas_para_conferir_vem_primeiro(client):
    ida = _atendimento()
    _peca("07899100000172", aghu="466114", lote="L66BOA")
    _peca("07899100000189", aghu="466115", lote="L66MANDOU2")
    do_estoque = _peca("07899100000196", aghu="466115", lote="L66USOU2")
    _dispensar_e_receber("07899100000172", ida)
    _dispensar_e_receber("07899100000189", ida)
    fluxo.bipar(operacao="registrar_uso", codigo="07899100000172", usuario="sala1", id_atendimento=ida)
    fluxo.bipar(operacao="registrar_uso", codigo="07899100000196", usuario="sala1",
                id_atendimento=ida, id_unidade=do_estoque, confirmar_extra=True)
    fechamento.finalizar_uso(ida, SALA)
    conta = fechamento.conta_por_material(ida)
    assert not conta[0]["confere"], [c["codigo_aghu"] for c in conta]
    assert conta[0]["codigo_aghu"] == "466115"


def test_a_conta_chega_nas_duas_telas(client, admin_headers):
    ida = _atendimento()
    _peca("07899100000202", aghu="466116", lote="L66TELA")
    _dispensar_e_receber("07899100000202", ida)
    fluxo.bipar(operacao="registrar_uso", codigo="07899100000202", usuario="sala1", id_atendimento=ida)
    fechamento.finalizar_uso(ida, SALA)

    r = client.get(f"/api/farmacia/procedimento/{ida}", headers=admin_headers).json()
    assert r["dados"]["conta"] and r["dados"]["conta"][0]["codigo_aghu"] == "466116"

    r2 = client.get(f"/api/sala-procedimento/atendimento/{ida}", headers=admin_headers).json()
    assert r2["dados"].get("conta"), r2["dados"].keys()


def test_atendimento_sem_material_tem_conta_vazia(client):
    assert fechamento.conta_por_material(_atendimento()) == []
