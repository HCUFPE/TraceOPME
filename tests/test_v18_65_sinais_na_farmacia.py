# tests/test_v18_65_sinais_na_farmacia.py
"""v18.65 — a farmácia vê o que a sala já via, e "não recebido" para de virar "sem destino".

Três coisas que a Camila encontrou no banco de produção em 03-04/12/2026:

1. A tela de conferência chamava de "sem destino" o material que a sala tinha
   declarado NÃO ter recebido — o oposto do que a sala fez — e oferecia "Recebi
   de volta", que registraria a devolução de algo que nunca chegou lá. Eram os
   3 cateteres do prontuário 22376289.

2. A conciliação mostrava TRÊS linhas para DUAS peças, porque a mesma peça
   aparece na dispensação e no uso sem dispensação quando volta à farmácia e é
   bipada depois (prontuário 21064936).

3. A correção da peça do uso e o "usado em outro prontuário" só apareciam na
   tela da SALA. A farmácia via a contradição, ficava com o botão "Concluir"
   travado e não tinha caminho nenhum.

E a pista: quando a peça fica presa, dizer onde o mesmo material foi usado na
mesma sala no mesmo dia. Sinal, não conclusão — decisão da Camila: material que
circula entre pacientes o sistema sinaliza e não resolve.
"""
from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import NAO_RECEBIDO
from src.providers.implementations.opme.services import (
    atendimentos, devolucoes, dispensacoes, estoque, fechamento, fluxo)
from src.providers.implementations.opme.utils import hoje_iso

HEMO = "HEMODINAMICA - PDT"
_n = [0]


def _peca(codigo, *, aghu, lote, nome="MATERIAL SINAL"):
    _n[0] += 1
    ok, m = estoque.cadastrar_manual(
        {"xProd": f"{nome} {_n[0]}", "codigo_barras": codigo, "codigo_aghu": aghu,
         "fornecedor": "F65", "marca_fabricante": "M65", "nLote": lote,
         "dVal": "2030-06-30", "quantidade": "1", "tipo_entrada": "aquisicao_propria"},
        "admin", HEMO)
    assert ok, m
    return db.escalar("SELECT id_unidade FROM unidades WHERE codigo_barras = ? AND nLote = ? "
                      "ORDER BY criado_em DESC LIMIT 1", (codigo, lote))


def _atendimento(sala=None):
    _n[0] += 1
    ok, ida = atendimentos.abrir(
        {"prontuario": f"66{_n[0]:05d}", "paciente": f"PACIENTE SINAL {_n[0]}", "unidade": HEMO,
         "sala": sala or f"{660 + _n[0]}", "especialidade": "CARDIO",
         "data_procedimento": hoje_iso()}, "admin")
    assert ok, ida
    db.executar("UPDATE atendimentos SET sala_aberta_em = ? WHERE id_atendimento = ?",
                (db.agora(), ida))
    return ida


SALA = {"username": "sala1", "nome": "Enf. Teste", "papel": "sala-procedimento"}


def _dar_ciencia(disp):
    """A sala recebe tudo o que a farmácia mandou."""
    return dispensacoes.confirmar(id_dispensacao=disp["id_dispensacao"], modo="lista", logado=SALA)


def _dispensar(codigo, ida):
    r = fluxo.bipar(operacao="dispensar_sala", codigo=codigo, usuario="farm1",
                    id_atendimento=ida, farmacia=HEMO)
    assert r["ok"], r.get("mensagem")
    return r["item"]["id_unidade"]


def _usar(codigo, ida, **k):
    r = fluxo.bipar(operacao="registrar_uso", codigo=codigo, usuario="sala1",
                    id_atendimento=ida, **k, confirmar_extra=True)
    assert r["ok"], r.get("mensagem")
    return r["item"]["id_unidade"]


# ============================= 1. "a sala disse que não recebeu" tem nome
def test_nao_recebido_nao_e_mais_sem_destino(client):
    ida = _atendimento()
    _peca("07899000000013", aghu="466001", lote="L66NR")
    _peca("07899000000020", aghu="466002", lote="L66OK")
    sumida = _dispensar("07899000000013", ida)
    voltando = _dispensar("07899000000020", ida)

    # a sala confirma o recebimento marcando UMA como não recebida
    disp = dispensacoes.pendente_do_atendimento(ida)
    ok, m = dispensacoes.confirmar(
        id_dispensacao=disp["id_dispensacao"], modo="lista", logado=SALA,
        recebidos={i["id_item"] for i in dispensacoes.itens(disp["id_dispensacao"], so_pendentes=True)
                   if i["id_unidade"] == voltando})
    assert ok, m
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (sumida,)) == NAO_RECEBIDO

    # a sala devolve a outra e a farmácia abre a conferência
    r = fluxo.bipar(operacao="devolver_nao_utilizado", codigo=voltando, usuario="sala1",
                    id_atendimento=ida, devolvido_por="Enf. Teste")
    assert r["ok"], r.get("mensagem")
    dev = devolucoes.pendente_do_atendimento(ida)
    bal = devolucoes.balanco(dev["id_devolucao"])

    linha = next(l for l in bal["linhas"] if l["id_unidade"] == sumida)
    assert linha["situacao"] == "nao_recebido", linha["situacao"]
    assert bal["resumo"]["nao_recebido"] == 1
    assert bal["resumo"]["sem_destino"] == 0, "continuou contando como sem destino"


def test_sem_destino_de_verdade_continua_sendo_sem_destino(client):
    """A peça que a sala recebeu e não prestou conta — o caso do grampeador."""
    ida = _atendimento()
    _peca("07899000000037", aghu="466003", lote="L66SD1")
    _peca("07899000000044", aghu="466004", lote="L66SD2")
    presa = _dispensar("07899000000037", ida)
    outra = _dispensar("07899000000044", ida)
    disp = dispensacoes.pendente_do_atendimento(ida)
    ok, m = _dar_ciencia(disp)
    assert ok, m
    r = fluxo.bipar(operacao="devolver_nao_utilizado", codigo=outra, usuario="sala1",
                    id_atendimento=ida, devolvido_por="Enf. Teste")
    assert r["ok"], r.get("mensagem")
    bal = devolucoes.balanco(devolucoes.pendente_do_atendimento(ida)["id_devolucao"])
    linha = next(l for l in bal["linhas"] if l["id_unidade"] == presa)
    assert linha["situacao"] == "sem_destino"
    assert bal["resumo"]["sem_destino"] == 1 and bal["resumo"]["nao_recebido"] == 0


# ====================== 2. a mesma peça contada duas vezes na conciliação
def test_a_peca_que_voltou_e_foi_usada_nao_vira_duas(client):
    """O caso da Gabriely: dispensada, devolvida, recebida e usada depois."""
    ida = _atendimento()
    _peca("07899000000051", aghu="466005", lote="L66GAB")
    peca = _dispensar("07899000000051", ida)
    disp = dispensacoes.pendente_do_atendimento(ida)
    _dar_ciencia(disp)
    # devolvida e recebida de volta pela farmácia
    fluxo.bipar(operacao="devolver_nao_utilizado", codigo=peca, usuario="sala1",
                id_atendimento=ida, devolvido_por="Enf. Teste")
    dev = devolucoes.pendente_do_atendimento(ida)
    ok, m = devolucoes.confirmar(id_devolucao=dev["id_devolucao"], operador="farm1",
                                 responsavel={"username": "farm1", "nome": "Farm", "papel": "farmacia"})
    assert ok, m
    # e usada em seguida — vira "uso sem dispensação" da MESMA peça
    _usar("07899000000051", ida)

    c = dispensacoes.conciliacao(hoje_iso(), hoje_iso(), id_atendimento=ida)
    linha = c["salas"][0]
    assert linha["dispensado"] == 1 and linha["sem_dispensacao"] == 1
    assert linha["repetida"] == 1, "não percebeu que é a mesma peça"
    assert linha["pecas"] == 1, f"contou {linha['pecas']} peças onde há uma"
    assert c["sem_dispensacao"][0]["mesma_peca_dispensada"] is True


def test_uso_sem_dispensacao_de_peca_nova_nao_e_repetida(client):
    ida = _atendimento()
    _peca("07899000000068", aghu="466006", lote="L66NOVA")
    _usar("07899000000068", ida)
    c = dispensacoes.conciliacao(hoje_iso(), hoje_iso(), id_atendimento=ida)
    linha = c["salas"][0]
    assert linha["sem_dispensacao"] == 1 and linha["repetida"] == 0 and linha["pecas"] == 1


# ================================= 3. os sinais na tela da farmácia
def test_a_tela_da_farmacia_traz_a_correcao_e_a_pista(client, admin_headers):
    sala = "669"
    meu = _atendimento(sala)
    vizinho = _atendimento(sala)
    _peca("07899000000075", aghu="466010", lote="L66PRESA")
    _peca("07899000000082", aghu="466010", lote="L66USADA")
    presa = _dispensar("07899000000075", meu)
    disp = dispensacoes.pendente_do_atendimento(meu)
    _dar_ciencia(disp)
    # o mesmo material foi usado no paciente ao lado, na mesma sala e no mesmo dia
    _usar("07899000000082", vizinho)

    pistas = fechamento.pistas_das_sobras(meu)
    assert len(pistas) == 1 and pistas[0]["id_unidade"] == presa
    assert pistas[0]["usos_na_sala"][0]["id_atendimento"] == vizinho
    assert pistas[0]["usos_na_sala"][0]["prontuario"]

    r = client.get(f"/api/farmacia/procedimento/{meu}", headers=admin_headers).json()
    assert r["tela"] == "farmacia/procedimento.html"
    d = r["dados"]
    assert d["pistas"] and d["pistas"][0]["id_unidade"] == presa
    assert "usos_a_corrigir" in d and "usados_em_outro" in d


def test_a_pista_nao_atravessa_sala_nem_dia(client):
    meu = _atendimento("671")
    longe = _atendimento("672")      # outra sala
    _peca("07899000000099", aghu="466011", lote="L66P1")
    _peca("07899000000105", aghu="466011", lote="L66P2")
    _dispensar("07899000000099", meu)
    disp = dispensacoes.pendente_do_atendimento(meu)
    _dar_ciencia(disp)
    _usar("07899000000105", longe)
    assert fechamento.pistas_das_sobras(meu) == []


def test_sem_peca_presa_nao_ha_pista(client):
    ida = _atendimento()
    assert fechamento.pistas_das_sobras(ida) == []
    assert fechamento.pistas_das_sobras("AT-NAO-EXISTE") == []


# ============================== 4. o aviso de lote já cadastrado com outro código
def test_cadastro_avisa_que_o_lote_ja_entrou_com_outro_codigo(client):
    _peca("07899000000112", aghu="466020", lote="L66DOIS")
    ok, msg = estoque.cadastrar_manual(
        {"xProd": "MESMO MATERIAL OUTRO CODIGO", "codigo_barras": "17300630 10L66DOIS".replace(" ", ""),
         "codigo_aghu": "466020", "fornecedor": "F65", "marca_fabricante": "M65",
         "nLote": "L66DOIS", "dVal": "2030-06-30", "quantidade": "1",
         "tipo_entrada": "aquisicao_propria"}, "admin", HEMO)
    assert ok, msg
    assert "já está no estoque com outro código" in msg and "07899000000112" in msg
    # e o aviso não impede nada: o bipe encontra as duas
    assert db.escalar("""SELECT COUNT(*) FROM unidades
                         WHERE codigo_aghu = '466020' AND nLote = 'L66DOIS'""") == 2


def test_cadastro_do_mesmo_codigo_nao_avisa_nada(client):
    _peca("07899000000129", aghu="466021", lote="L66IGUAL")
    ok, msg = estoque.cadastrar_manual(
        {"xProd": "MESMO CODIGO", "codigo_barras": "07899000000129", "codigo_aghu": "466021",
         "fornecedor": "F65", "marca_fabricante": "M65", "nLote": "L66IGUAL",
         "dVal": "2030-06-30", "quantidade": "1", "tipo_entrada": "aquisicao_propria"}, "admin", HEMO)
    assert ok and "outro código" not in msg, msg


def test_lote_diferente_do_mesmo_material_nao_avisa(client):
    _peca("07899000000136", aghu="466022", lote="L66LA")
    ok, msg = estoque.cadastrar_manual(
        {"xProd": "OUTRO LOTE", "codigo_barras": "07899000000143", "codigo_aghu": "466022",
         "fornecedor": "F65", "marca_fabricante": "M65", "nLote": "L66LB",
         "dVal": "2030-06-30", "quantidade": "1", "tipo_entrada": "aquisicao_propria"}, "admin", HEMO)
    assert ok and "outro código" not in msg, msg
