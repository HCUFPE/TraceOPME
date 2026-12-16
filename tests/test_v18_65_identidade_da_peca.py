# tests/test_v18_65_identidade_da_peca.py
"""v18.65 — a identidade da peça é MATERIAL + LOTE, e o uso sai da farmácia certa.

Tudo aqui nasceu do banco de produção do HC-UFPE que a Camila mandou em
04/12/2026, e cada teste reproduz um caso real dele.

1. DOIS CÓDIGOS PARA A MESMA COISA (prontuário 21064936, 03/12)
   A farmácia dispensou duas peças do adesivo cirúrgico, AGHU 400785, lote
   3546R7. Uma estava cadastrada com o GTIN (`04038653700639`); a outra, com a
   etiqueta GS1 lida inteira (`17271112103546R7` — AI 17 = validade, AI 10 =
   lote, sem GTIN nenhum). Para o sistema eram produtos distintos.

   A sala devolveu uma peça às 09:29, a farmácia recebeu de volta às 09:53 e às
   09:54:45 a sala bipou o uso. Como bipou a etiqueta GS1, a peça que estava na
   sala (a do GTIN) nem era candidata: o sistema pegou a que tinha acabado de
   voltar ao estoque e gravou "uso sem dispensação". A outra ficou `em_sala`
   até hoje — o "não voltou" que a farmácia não conseguia fechar.

   Eram 112 combinações material+lote divididas assim, 2.124 unidades.

2. ATRAVESSANDO A FRONTEIRA ENTRE FARMÁCIAS
   11 peças do estoque do Bloco Cirúrgico foram consumidas em procedimentos da
   Hemodinâmica — e em 6 delas a Hemodinâmica TINHA o material na prateleira
   (até 29 unidades). O bipe ia parar na outra farmácia porque a escolha é FEFO
   e o FEFO não conhecia fronteira de farmácia. Camila (04/12): "a hemodinâmica
   só deve usar do estoque da farmácia da hemodinâmica".

3. O ATALHO PELO ALMOXARIFADO
   24 usos saíram direto do almoxarifado, sem passar por farmácia nenhuma. Na
   prática isso já tinha parado (o último foi 19/11), então fechar só pega quem
   estiver errado. Pegar da PRATELEIRA DA FARMÁCIA continua valendo: na
   hemodinâmica a farmácia fica ao lado da sala e é o fluxo de urgência.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import (
    EM_ESTOQUE_FARMACIA, EM_ESTOQUE_RECEBIMENTO, OPERACOES)
from src.providers.implementations.opme.services import atendimentos, estoque, fluxo
from src.providers.implementations.opme.utils import hoje_iso

HEMO = "HEMODINAMICA - PDT"
BLOCO = "BLOCO CIRURGICO"
_n = [0]


def _material(codigo_barras, *, aghu, lote, farmacia, qtd="1", val="2029-11-12", nome=""):
    _n[0] += 1
    ok, m = estoque.cadastrar_manual(
        {"xProd": nome or f"MATERIAL 65 {_n[0]}", "codigo_barras": codigo_barras,
         "codigo_aghu": aghu, "fornecedor": "F65", "marca_fabricante": "M65",
         "nLote": lote, "dVal": val, "quantidade": qtd,
         "tipo_entrada": "aquisicao_propria"}, "admin", farmacia or "")
    assert ok, m
    return [r["id_unidade"] for r in db.consultar(
        "SELECT id_unidade FROM unidades WHERE codigo_barras = ? AND nLote = ? ORDER BY criado_em",
        (codigo_barras, lote))]


def _atendimento(unidade=HEMO, sala=None):
    _n[0] += 1
    ok, ida = atendimentos.abrir(
        {"prontuario": f"65{_n[0]:05d}", "paciente": f"PACIENTE 65 {_n[0]}", "unidade": unidade,
         "sala": sala or f"{650 + _n[0]}", "especialidade": "CARDIO",
         "data_procedimento": hoje_iso()}, "admin")
    assert ok, ida
    db.executar("UPDATE atendimentos SET sala_aberta_em = ? WHERE id_atendimento = ?",
                (db.agora(), ida))
    return ida


def _para_a_sala(id_unidade, ida):
    """Como se a farmácia tivesse dispensado e a sala dado ciência."""
    db.executar("UPDATE unidades SET status = 'em_sala', id_atendimento = ? WHERE id_unidade = ?",
                (ida, id_unidade))


# ============================================ 1. dois códigos, mesma peça
GTIN = "04038653700639"
ETIQUETA_GS1 = "17291112103546R7"      # AI 17 validade 2029-11-12 + AI 10 lote


def test_o_caso_da_gabriely_bipar_uma_etiqueta_acha_a_peca_da_sala(client):
    """O caso real: a peça da sala tem outro código e precisa ser encontrada."""
    ida = _atendimento()
    (na_sala,) = _material(GTIN, aghu="465785", lote="3546R7", farmacia=HEMO)
    (no_estoque,) = _material(ETIQUETA_GS1, aghu="465785", lote="3546R7", farmacia=HEMO)
    _para_a_sala(na_sala, ida)

    r = fluxo.bipar(operacao="registrar_uso", codigo=ETIQUETA_GS1, usuario="sala1",
                    id_atendimento=ida)
    assert r["ok"], r.get("mensagem")
    assert r["item"]["id_unidade"] == na_sala, "pegou a do estoque em vez da que estava na sala"
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (no_estoque,)) \
        == EM_ESTOQUE_FARMACIA, "consumiu a peça errada"
    assert db.escalar("""SELECT COUNT(*) FROM eventos
                         WHERE id_atendimento = ? AND tipo = 'saida_sem_dispensacao'""", (ida,)) == 0, \
        "gravou uso sem dispensação tendo peça dispensada na sala"


def test_a_ampliacao_vale_nos_dois_sentidos(client):
    """Bipar o GTIN também acha a peça cadastrada com a etiqueta."""
    ida = _atendimento()
    (no_estoque,) = _material("07898400000021", aghu="465786", lote="LX65A", farmacia=HEMO)
    (na_sala,) = _material("17291112 10LX65A".replace(" ", ""), aghu="465786", lote="LX65A",
                           farmacia=HEMO)
    _para_a_sala(na_sala, ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000021", usuario="sala1",
                    id_atendimento=ida)
    assert r["ok"] and r["item"]["id_unidade"] == na_sala, r.get("mensagem")
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (no_estoque,)) \
        == EM_ESTOQUE_FARMACIA


def test_a_ampliacao_nunca_mistura_lotes(client):
    """O grupo É o lote: outro lote do mesmo material continua sendo outra coisa."""
    ida = _atendimento()
    (lote_a,) = _material("07898400000038", aghu="465787", lote="L65AAA", farmacia=HEMO)
    (lote_b,) = _material("07898400000045", aghu="465787", lote="L65BBB", farmacia=HEMO)
    _para_a_sala(lote_b, ida)
    # bipando o código do lote A, a peça do lote B na sala NÃO pode ser usada calada
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000038", usuario="sala1",
                    id_atendimento=ida)
    assert not r["ok"] and r.get("escolha"), r
    lotes = {o["lote"] for o in r["opcoes"]}
    assert lotes == {"L65AAA", "L65BBB"}, lotes
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (lote_a,)) \
        == EM_ESTOQUE_FARMACIA
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (lote_b,)) == "em_sala"


def test_bipar_o_id_da_peca_nao_amplia(client):
    """Quem bipa o id de uma unidade está escolhendo AQUELA peça."""
    ida = _atendimento()
    (uma,) = _material("07898400000052", aghu="465788", lote="L65ID", farmacia=HEMO)
    (outra,) = _material("07898400000069", aghu="465788", lote="L65ID", farmacia=HEMO)
    _para_a_sala(outra, ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo=uma, usuario="sala1", id_atendimento=ida,
                    confirmar_extra=True)
    assert r["ok"] and r["item"]["id_unidade"] == uma, r.get("mensagem")


def test_codigo_generico_nao_vira_varredura_de_estoque(client):
    """Acima do limite de grupos a ampliação desiste em vez de abrir o estoque."""
    assert fluxo.MAX_GRUPOS_AMPLIADOS >= 2
    muitos = [{"codigo_aghu": f"4659{k:02d}", "nLote": f"L{k}"}
              for k in range(fluxo.MAX_GRUPOS_AMPLIADOS + 1)]
    assert fluxo.sql_mesmo_material_e_lote(muitos) == ("", ())
    poucos = muitos[:2]
    sql, par = fluxo.sql_mesmo_material_e_lote(poucos)
    assert sql and len(par) == 4


def test_sem_aghu_ou_sem_lote_nao_amplia(client):
    assert fluxo.sql_mesmo_material_e_lote([{"codigo_aghu": "", "nLote": "L"}]) == ("", ())
    assert fluxo.sql_mesmo_material_e_lote([{"codigo_aghu": "4", "nLote": ""}]) == ("", ())
    assert fluxo.sql_mesmo_material_e_lote([]) == ("", ())


# ===================================== 2. a fronteira entre as farmácias
def test_o_uso_prefere_a_farmacia_do_proprio_procedimento(client):
    """6 dos 11 casos reais: a farmácia certa tinha o material e foi ignorada."""
    ida = _atendimento(HEMO)
    # a do Bloco vence antes: pelo FEFO puro, seria ela
    (do_bloco,) = _material("07898400000076", aghu="465790", lote="L65BLOCO", farmacia=BLOCO,
                            val="2027-01-31")
    (da_hemo,) = _material("07898400000083", aghu="465790", lote="L65HEMO", farmacia=HEMO,
                           val="2030-01-31")
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000083", usuario="sala1",
                    id_atendimento=ida, confirmar_extra=True)
    assert r["ok"], r.get("mensagem")
    assert r["item"]["id_unidade"] == da_hemo
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (do_bloco,)) \
        == EM_ESTOQUE_FARMACIA, "debitou da outra farmácia"


def test_so_a_outra_farmacia_tem_entao_pede_o_motivo(client):
    """5 dos 11: a farmácia certa não tinha. Não recusa — o material já está no
    paciente —, mas exige dizer de onde veio."""
    ida = _atendimento(HEMO)
    (do_bloco,) = _material("07898400000090", aghu="465791", lote="L65SOBLOCO", farmacia=BLOCO)
    # sem confirmar que é extra, o sistema nem chega a perguntar o motivo
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000090", usuario="sala1",
                    id_atendimento=ida)
    assert not r["ok"] and r.get("aviso_extra") and r["precisa_motivo"], r
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000090", usuario="sala1",
                    id_atendimento=ida, confirmar_extra=True)
    assert not r["ok"], r
    assert "Bloco Cirúrgico" in r["mensagem"] and "Hemodinâmica" in r["mensagem"]
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (do_bloco,)) \
        == EM_ESTOQUE_FARMACIA, "registrou sem o motivo"

    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000090", usuario="sala1",
                    id_atendimento=ida, confirmar_extra=True,
                    motivo="acabou na hemodinâmica, peguei no bloco")
    assert r["ok"], r.get("mensagem")
    obs = db.escalar("""SELECT observacao FROM eventos WHERE id_unidade = ?
                        AND tipo = 'saida_sem_dispensacao'""", (do_bloco,))
    assert "Bloco Cirúrgico" in obs and "peguei no bloco" in obs, obs


def test_peca_dispensada_para_a_sala_nao_pede_motivo(client):
    """Se a farmácia já dispensou para este paciente, a peça é dele venha de onde vier."""
    ida = _atendimento(HEMO)
    (do_bloco,) = _material("07898400000106", aghu="465792", lote="L65DISP", farmacia=BLOCO)
    _para_a_sala(do_bloco, ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000106", usuario="sala1",
                    id_atendimento=ida)
    assert r["ok"], r.get("mensagem")


def test_unidade_sem_farmacia_propria_nao_e_travada(client):
    """Endoscopia, Centro Obstétrico… não têm farmácia própria: a regra não se aplica."""
    ida = _atendimento("ENDOSCOPIA", sala="07")
    (peca,) = _material("07898400000113", aghu="465793", lote="L65ENDO", farmacia=BLOCO)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000113", usuario="sala1",
                    id_atendimento=ida, confirmar_extra=True)
    assert r["ok"], r.get("mensagem")
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (peca,)) == "utilizado"


# ========================================== 3. o atalho pelo almoxarifado
def test_o_uso_nao_sai_mais_do_almoxarifado(client):
    ida = _atendimento(HEMO)
    (peca,) = _material("07898400000120", aghu="465794", lote="L65ALMOX", farmacia=None)
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (peca,)) \
        == EM_ESTOQUE_RECEBIMENTO
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000120", usuario="sala1",
                    id_atendimento=ida)
    assert not r["ok"]
    assert "ALMOXARIFADO" in r["mensagem"] and "Receber do almoxarifado" in r["mensagem"], r["mensagem"]
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (peca,)) \
        == EM_ESTOQUE_RECEBIMENTO


def test_depois_que_a_farmacia_recebe_o_uso_passa(client):
    ida = _atendimento(HEMO)
    (peca,) = _material("07898400000137", aghu="465795", lote="L65PASSA", farmacia=None)
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE id_unidade = ?",
                (EM_ESTOQUE_FARMACIA, HEMO, peca))
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000137", usuario="sala1",
                    id_atendimento=ida, confirmar_extra=True)
    assert r["ok"], r.get("mensagem")


def test_a_prateleira_da_farmacia_continua_valendo(client):
    """Decisão da Camila: na hemodinâmica é o fluxo de urgência, não um desvio."""
    assert EM_ESTOQUE_FARMACIA in OPERACOES["registrar_uso"].de
    assert EM_ESTOQUE_RECEBIMENTO not in OPERACOES["registrar_uso"].de


# ============================= 4. a pergunta, dentro do mesmo atendimento
def test_pergunta_quando_a_peca_do_paciente_esta_na_sala_com_outro_lote(client):
    """Lote diferente o sistema não junta — mas também não decide calado."""
    ida = _atendimento(HEMO)
    (na_sala,) = _material("07898400000144", aghu="465796", lote="L65SALA", farmacia=HEMO)
    (no_estoque,) = _material("07898400000151", aghu="465796", lote="L65PRATELEIRA", farmacia=HEMO)
    _para_a_sala(na_sala, ida)

    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000151", usuario="sala1",
                    id_atendimento=ida)
    assert not r["ok"] and r.get("escolha"), r
    assert "separou" in r["mensagem"] and "lote" in r["mensagem"]
    assert {o["id_unidade"] for o in r["opcoes"]} == {na_sala, no_estoque}
    assert {o["lote"] for o in r["opcoes"]} == {"L65SALA", "L65PRATELEIRA"}
    # nada foi registrado enquanto a pergunta está de pé
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (no_estoque,)) \
        == EM_ESTOQUE_FARMACIA
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (na_sala,)) == "em_sala"


def test_escolhendo_a_peca_da_sala_o_uso_sai_dela(client):
    ida = _atendimento(HEMO)
    (na_sala,) = _material("07898400000168", aghu="465797", lote="L65ESC1", farmacia=HEMO)
    (no_estoque,) = _material("07898400000175", aghu="465797", lote="L65ESC2", farmacia=HEMO)
    _para_a_sala(na_sala, ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000175", usuario="sala1",
                    id_atendimento=ida, id_unidade=na_sala)
    assert r["ok"] and r["item"]["id_unidade"] == na_sala, r.get("mensagem")
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (no_estoque,)) \
        == EM_ESTOQUE_FARMACIA


def test_escolhendo_a_do_estoque_o_uso_sai_dela_e_a_da_sala_fica(client):
    """A sala pode ter usado material próprio mesmo — quem decide é quem está lá."""
    ida = _atendimento(HEMO)
    (na_sala,) = _material("07898400000182", aghu="465798", lote="L65ESC3", farmacia=HEMO)
    (no_estoque,) = _material("07898400000199", aghu="465798", lote="L65ESC4", farmacia=HEMO)
    _para_a_sala(na_sala, ida)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000199", usuario="sala1",
                    id_atendimento=ida, id_unidade=no_estoque, confirmar_extra=True)
    assert r["ok"] and r["item"]["id_unidade"] == no_estoque, r.get("mensagem")
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (na_sala,)) == "em_sala"


def test_nunca_oferece_peca_de_outro_paciente(client):
    """Material trocado entre pacientes o sistema só sinaliza — nunca resolve."""
    meu = _atendimento(HEMO)
    do_outro = _atendimento(HEMO)
    (do_outro_paciente,) = _material("07898400000205", aghu="465799", lote="L65OUTRO", farmacia=HEMO)
    (no_estoque,) = _material("07898400000212", aghu="465799", lote="L65MEU", farmacia=HEMO)
    _para_a_sala(do_outro_paciente, do_outro)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000212", usuario="sala1",
                    id_atendimento=meu, confirmar_extra=True)
    assert r["ok"], r.get("mensagem")
    assert r["item"]["id_unidade"] == no_estoque
    assert db.escalar("SELECT status FROM unidades WHERE id_unidade = ?", (do_outro_paciente,)) \
        == "em_sala", "mexeu em peça de outro paciente"


def test_sem_peca_na_sala_nao_pergunta_nada(client):
    ida = _atendimento(HEMO)
    (peca,) = _material("07898400000229", aghu="465800", lote="L65SOZINHO", farmacia=HEMO)
    r = fluxo.bipar(operacao="registrar_uso", codigo="07898400000229", usuario="sala1",
                    id_atendimento=ida, confirmar_extra=True)
    assert r["ok"] and r["item"]["id_unidade"] == peca, r.get("mensagem")
