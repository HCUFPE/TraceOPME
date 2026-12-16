# tests/test_programacao_mudancas.py
"""Testes da aba Indicadores -> Programação (mudanças em relação à baseline semanal)."""

from datetime import date, datetime

from src.providers.implementations.opme.services import aghu_banco, programacao


def _linha(seq, dia, unidade, sala, hora, pront, nome, esp="CARDIOLOGIA INTERVENCIONISTA",
           proc="10 / 1 - CATETERISMO", med="MPF: DR FULANO"):
    return {
        "codigo_cirurgia": seq,
        "data_cirurgia": date.fromisoformat(dia),
        "codigo_unidade_funcional": 12,
        "descricao_unidade_funcional": unidade,
        "sala": sala,
        "dthr_inicio_cirg": datetime.fromisoformat(f"{dia}T{hora}:00") if hora else None,
        "prontuario": int(pront),
        "nome": nome,
        "especialidade": esp,
        "procedimentos": [proc],
        "medicos": med,
    }


def test_consulta_sql_periodo_existe_e_somente_leitura(client):
    sql = aghu_banco._ler_sql("cirurgias_periodo.sql")
    assert "$1::date" in sql and "$2::date" in sql and "$3" in sql
    upper = sql.upper()
    for proibido in ("INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "TRUNCATE "):
        assert proibido not in upper


def test_horarios_de_fechamento_terca_bloco_e_quinta_hemodinamica(client):
    # Semana seguinte: segunda 21/12/2026 a sexta 25/12/2026
    seg, sex = programacao.limites_semana("2026-12-23")
    assert (seg, sex) == ("2026-12-21", "2026-12-25")

    # Bloco fecha terça à meia-noite -> quarta 16/12 00:00
    assert programacao.horario_fechamento("2026-12-21", "BLOCO CIRURGICO") == datetime(2026, 12, 16, 0, 0, 0)
    # Hemodinâmica fecha quinta à meia-noite -> sexta 18/12 00:00
    assert programacao.horario_fechamento("2026-12-21", "HEMODINAMICA - PDT") == datetime(2026, 12, 18, 0, 0, 0)


def test_detecta_mantido_remanejado_trocou_saiu_e_incluido(client):
    base = [
        {"codigo_cirurgia": "1", "data_cirurgia": "2026-12-21", "unidade": "HEMODINAMICA - PDT",
         "sala": "01", "hora_inicio": "08:00", "prontuario": "1001", "paciente": "PAC MANTIDO",
         "especialidade": "CARDIOLOGIA INTERVENCIONISTA", "procedimento": "CATETERISMO", "medico": "DR A"},
        {"codigo_cirurgia": "2", "data_cirurgia": "2026-12-21", "unidade": "HEMODINAMICA - PDT",
         "sala": "01", "hora_inicio": "10:00", "prontuario": "1002", "paciente": "PAC TROCADO SAI",
         "especialidade": "CARDIOLOGIA INTERVENCIONISTA", "procedimento": "CATETERISMO", "medico": "DR A"},
        {"codigo_cirurgia": "3", "data_cirurgia": "2026-12-22", "unidade": "HEMODINAMICA - PDT",
         "sala": "01", "hora_inicio": "09:00", "prontuario": "1003", "paciente": "PAC SAIU",
         "especialidade": "RADIOLOGIA INTERVENCIONISTA", "procedimento": "ARTERIOGRAFIA", "medico": "DR B"},
        {"codigo_cirurgia": "4", "data_cirurgia": "2026-12-22", "unidade": "HEMODINAMICA - PDT",
         "sala": "01", "hora_inicio": "11:00", "prontuario": "1004", "paciente": "PAC REMANEJADO",
         "especialidade": "CARDIOLOGIA INTERVENCIONISTA", "procedimento": "ANGIOPLASTIA", "medico": "DR A"},
    ]
    atual = [
        # 1001 mantido
        dict(base[0]),
        # 1002 substituído por 2002 na mesma data/sala/hora -> TROCOU
        {"codigo_cirurgia": "20", "data_cirurgia": "2026-12-21", "unidade": "HEMODINAMICA - PDT",
         "sala": "01", "hora_inicio": "10:00", "prontuario": "2002", "paciente": "PAC TROCADO ENTRA",
         "especialidade": "CARDIOLOGIA INTERVENCIONISTA", "procedimento": "ANGIOPLASTIA", "medico": "DR A"},
        # 1003 saiu (ausente)
        # 1004 mudou de terça 22/12 para quinta 24/12 -> REMANEJADO
        dict(base[3], data_cirurgia="2026-12-24"),
        # 3005 novo encaixe na sexta -> INCLUIDO
        {"codigo_cirurgia": "30", "data_cirurgia": "2026-12-25", "unidade": "HEMODINAMICA - PDT",
         "sala": "01", "hora_inicio": "14:00", "prontuario": "3005", "paciente": "PAC ENCAIXE",
         "especialidade": "RADIOLOGIA INTERVENCIONISTA", "procedimento": "BIOPSIA", "medico": "DR C"},
    ]

    res = programacao.comparar_listas(base, atual, semana_inicio="2026-12-21")
    k = res["kpis"]
    assert k["total_baseline"] == 4
    assert k["total_atual"] == 4
    assert k["mantidos"] == 1
    assert k["trocados"] == 1
    assert k["sairam"] == 1
    assert k["incluidos"] == 1
    assert k["remanejados"] == 1
    assert k["aderencia_pct"] == 25.0

    troca = [i for i in res["itens"] if i["tipo"] == "trocou"][0]
    assert troca["anterior"]["prontuario"] == "1002"
    assert troca["atual"]["prontuario"] == "2002"


def test_rotina_automatica_respeita_terca_bloco_e_quinta_hemodinamica(client, monkeypatch):
    def _fake_consultar(nome_sql, seg, sex, filtro):
        if "BLOCO" in filtro:
            return [_linha(101, seg, "BLOCO CIRURGICO", "02", "08:00", "5001", "PAC BLOCO")]
        return [_linha(201, seg, "HEMODINAMICA - PDT", "01", "09:00", "6001", "PAC HEMO")]

    monkeypatch.setattr(aghu_banco, "consultar", _fake_consultar)
    monkeypatch.setattr(aghu_banco, "configurado", lambda: True)

    # Terça 15/12 às 23:55 -> ainda NÃO fechou nenhum dos dois para a semana 21/12
    assert programacao.executar_rotina(datetime(2026, 12, 15, 23, 55)) == []
    assert programacao.buscar_baseline("2026-12-21", "BLOCO CIRURGICO") is None
    assert programacao.buscar_baseline("2026-12-21", "HEMODINAMICA - PDT") is None

    # Quarta 16/12 às 00:05 -> fecha SOMENTE o Bloco Cirúrgico
    msgs = programacao.executar_rotina(datetime(2026, 12, 16, 0, 5))
    assert len(msgs) == 1 and "Bloco" in msgs[0]
    assert programacao.buscar_baseline("2026-12-21", "BLOCO CIRURGICO") is not None
    assert programacao.buscar_baseline("2026-12-21", "HEMODINAMICA - PDT") is None

    # Sexta 18/12 às 00:05 -> fecha a Hemodinâmica (e não duplica o Bloco)
    msgs2 = programacao.executar_rotina(datetime(2026, 12, 18, 0, 5))
    assert len(msgs2) == 1 and "Hemodinâmica" in msgs2[0]
    assert programacao.buscar_baseline("2026-12-21", "HEMODINAMICA - PDT") is not None


def test_endpoints_aba_programacao(client, admin_headers, monkeypatch):
    estado = {"passo": 1}

    def _fake_consultar(nome_sql, seg, sex, filtro):
        if estado["passo"] == 1:
            return [_linha(1, seg, "HEMODINAMICA - PDT", "01", "08:00", "7001", "PAC UM")]
        return [
            _linha(1, seg, "HEMODINAMICA - PDT", "01", "08:00", "7001", "PAC UM"),
            _linha(2, seg, "HEMODINAMICA - PDT", "01", "10:00", "7002", "PAC NOVO"),
        ]

    monkeypatch.setattr(aghu_banco, "consultar", _fake_consultar)
    monkeypatch.setattr(aghu_banco, "configurado", lambda: True)

    # Captura baseline
    r = client.post(
        "/api/indicadores/programacao/baseline",
        data={"semana": "2026-12-28", "unidade": "HEMODINAMICA - PDT"},
        headers=admin_headers,
    )
    assert r.status_code == 200

    # Inclui um novo paciente e compara
    estado["passo"] = 2
    r2 = client.post(
        "/api/indicadores/programacao/comparar",
        data={"semana": "2026-12-28", "unidade": "HEMODINAMICA - PDT"},
        headers=admin_headers,
    )
    assert r2.status_code == 200

    # Consulta a tela
    r3 = client.get(
        "/api/indicadores/programacao?semana=2026-12-28&unidade=HEMODINAMICA+-+PDT",
        headers=admin_headers,
    )
    assert r3.status_code == 200
    dados = r3.json()["dados"]
    assert dados["kpis"]["total_baseline"] == 1
    assert dados["kpis"]["incluidos"] == 1

    # Exporta CSV
    r4 = client.get(
        "/api/indicadores/programacao/exportar?semana=2026-12-28&unidade=HEMODINAMICA+-+PDT",
        headers=admin_headers,
    )
    assert r4.status_code == 200
    assert "PAC NOVO" in r4.text
