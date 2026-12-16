"""Monitoramento de mudanças na programação cirúrgica semanal (Bloco e Hemodinâmica).

Regra operacional do HC-UFPE (Camila, 16/12/2026):
* A programação da semana seguinte (segunda a sexta) fecha sempre na semana anterior:
  - Bloco Cirúrgico: toda terça-feira à meia-noite (virada terça → quarta 00:00).
  - Hemodinâmica:    toda quinta-feira à meia-noite (virada quinta → sexta 00:00).
* A partir da baseline congelada, ao longo da semana o sistema compara com a
  programação vigente no banco do AGHU e classifica cada item em:
  - `trocou`:     saiu um paciente e entrou outro na mesma vaga (dia + sala)
  - `saiu`:       estava na baseline e saiu da programação (cancelado/removido)
  - `incluido`:   não estava na baseline e foi incluído depois (encaixe)
  - `remanejado`: mesmo paciente mudou de dia ou sala dentro da semana
  - `mantido`:    permaneceu no mesmo dia e sala da baseline
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import threading
from datetime import date, datetime, timedelta

from .. import db, log
from ..utils import (
    data_br, data_iso, gerar_id, normalizar_sala,
    padronizar_especialidade, padronizar_unidade, texto,
)
from . import aghu_banco, atendimentos

UNIDADES_PROGRAMACAO: dict[str, dict] = {
    "BLOCO CIRURGICO": {
        "chave": "BLOCO CIRURGICO",
        "rotulo": "Bloco Cirúrgico",
        "filtro_sql": "BLOCO CIRURGICO",
        "dias_antes_segunda": 5,  # quarta 00:00 = fim da terça-feira anterior
        "regra_fechamento": "Terça-feira à meia-noite (virada terça → quarta 00:00)",
    },
    "HEMODINAMICA - PDT": {
        "chave": "HEMODINAMICA - PDT",
        "rotulo": "Hemodinâmica",
        "filtro_sql": "HEMODINAM",
        "dias_antes_segunda": 3,  # sexta 00:00 = fim da quinta-feira anterior
        "regra_fechamento": "Quinta-feira à meia-noite (virada quinta → sexta 00:00)",
    },
}

DIAS_SEMANA = ("Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo")
ORDEM_TIPOS = {"trocou": 0, "saiu": 1, "incluido": 2, "remanejado": 3, "mantido": 4}
ROTULO_TIPO = {
    "trocou": "Trocou paciente",
    "saiu": "Saiu paciente",
    "incluido": "Incluído paciente",
    "remanejado": "Remanejado",
    "mantido": "Mantido",
}

_LOCK_PROG = threading.RLock()


# ------------------------------------------------------------------ datas/semanas

def chave_unidade(valor: str) -> str:
    """Normaliza a unidade para uma das duas monitoradas (padrão: Bloco Cirúrgico)."""
    u = padronizar_unidade(valor)
    if u in UNIDADES_PROGRAMACAO:
        return u
    bruto = texto(valor).upper()
    if "HEMODIN" in bruto:
        return "HEMODINAMICA - PDT"
    return "BLOCO CIRURGICO"


def limites_semana(referencia: str | date | None = None) -> tuple[str, str]:
    """Devolve (segunda_iso, sexta_iso) da semana útil de `referencia`."""
    if isinstance(referencia, datetime):
        d = referencia.date()
    elif isinstance(referencia, date):
        d = referencia
    else:
        iso = data_iso(texto(referencia))
        d = date.fromisoformat(iso) if iso else date.today()
    segunda = d - timedelta(days=d.weekday())
    sexta = segunda + timedelta(days=4)
    return segunda.isoformat(), sexta.isoformat()


def proxima_semana(referencia: date | None = None) -> tuple[str, str]:
    """Devolve (segunda_iso, sexta_iso) da semana seguinte à `referencia`."""
    d = referencia or date.today()
    seg_atual = d - timedelta(days=d.weekday())
    seg_prox = seg_atual + timedelta(days=7)
    return seg_prox.isoformat(), (seg_prox + timedelta(days=4)).isoformat()


def horario_fechamento(semana_inicio: str, unidade: str) -> datetime:
    """Data/hora exata em que a baseline da semana `semana_inicio` fecha automaticamente."""
    cfg = UNIDADES_PROGRAMACAO[chave_unidade(unidade)]
    seg = date.fromisoformat(semana_inicio)
    dia_fecha = seg - timedelta(days=cfg["dias_antes_segunda"])
    return datetime(dia_fecha.year, dia_fecha.month, dia_fecha.day, 0, 0, 0)


def _dia_semana_rotulo(iso: str) -> str:
    try:
        d = date.fromisoformat(iso[:10])
        return DIAS_SEMANA[d.weekday()]
    except ValueError:
        return ""


# --------------------------------------------------------- consulta ao AGHU

def _extrair_hora(valor) -> str:
    if isinstance(valor, datetime):
        return valor.strftime("%H:%M")
    bruto = texto(valor)
    m = re.search(r"(\d{2}:\d{2})", bruto)
    return m.group(1) if m else ""


def _normalizar_linha_aghu(row: dict, unidade_padrao: str) -> dict | None:
    prontuario = re.sub(r"\D", "", texto(row.get("prontuario")))
    data_c = row.get("data_cirurgia")
    if isinstance(data_c, datetime):
        data_str = data_c.date().isoformat()
    elif isinstance(data_c, date):
        data_str = data_c.isoformat()
    else:
        data_str = data_iso(texto(data_c))
    if not data_str or not prontuario:
        return None
    unidade = padronizar_unidade(row.get("descricao_unidade_funcional")) or unidade_padrao
    sala = normalizar_sala(row.get("sala")) or "—"
    hora = _extrair_hora(row.get("dthr_inicio_cirg"))
    esp = padronizar_especialidade(row.get("especialidade")) or "NAO INFORMADA"
    proc_bruto = aghu_banco._valor_csv(row.get("procedimentos"))
    proc = atendimentos._limpar_procedimento(proc_bruto)
    med = atendimentos._limpar_medico(texto(row.get("medicos")))
    return {
        "codigo_cirurgia": texto(row.get("codigo_cirurgia")),
        "data_cirurgia": data_str,
        "unidade": unidade,
        "sala": sala,
        "hora_inicio": hora,
        "prontuario": prontuario,
        "paciente": texto(row.get("nome")),
        "especialidade": esp,
        "procedimento": proc,
        "medico": med,
    }


def consultar_aghu_semana(semana_inicio: str, unidade: str) -> list[dict]:
    """Lê a programação vigente (segunda a sexta) direto do banco do AGHU."""
    un = chave_unidade(unidade)
    seg, sex = limites_semana(semana_inicio)
    filtro = UNIDADES_PROGRAMACAO[un]["filtro_sql"]
    brutas = aghu_banco.consultar("cirurgias_periodo.sql", seg, sex, filtro)
    saida: list[dict] = []
    for row in brutas:
        item = _normalizar_linha_aghu(row, un)
        if item and item["unidade"] == un:
            saida.append(item)
    return saida


# --------------------------------------------------------- algoritmo de diff

def _chave_item(it: dict) -> tuple:
    return (
        texto(it.get("data_cirurgia")),
        texto(it.get("sala")),
        texto(it.get("hora_inicio")) or "99:99",
        texto(it.get("prontuario")),
    )


def comparar_listas(
    baseline_itens: list[dict],
    atuais_itens: list[dict],
    semana_inicio: str = "",
) -> dict:
    """Compara a lista congelada da baseline com a lista vigente do AGHU.

    Classifica cada movimento em:
    * `mantido`    — mesmo paciente no mesmo dia e sala
    * `remanejado` — mesmo paciente mudou de dia ou sala dentro da semana
    * `trocou`     — saiu um paciente e entrou outro na mesma vaga (dia + sala)
    * `saiu`       — estava na baseline e saiu da programação
    * `incluido`   — não estava na baseline e entrou na programação
    """
    base = [dict(x) for x in baseline_itens]
    atual = [dict(x) for x in atuais_itens]
    usados_b: set[int] = set()
    usados_a: set[int] = set()
    mudancas: list[dict] = []

    def _registrar_igual(ib: int, ia: int):
        b, a = base[ib], atual[ia]
        usados_b.add(ib)
        usados_a.add(ia)
        mudou_dia = texto(b.get("data_cirurgia")) != texto(a.get("data_cirurgia"))
        mudou_sala = texto(b.get("sala")) != texto(a.get("sala"))
        mudou_hora = (
            texto(b.get("hora_inicio")) and texto(a.get("hora_inicio"))
            and texto(b.get("hora_inicio")) != texto(a.get("hora_inicio"))
        )
        if mudou_dia or mudou_sala:
            det = (f"Era {data_br(b['data_cirurgia'])} sala {b.get('sala') or '—'} "
                   f"→ foi para {data_br(a['data_cirurgia'])} sala {a.get('sala') or '—'}")
            tipo = "remanejado"
        else:
            det = (f"Horário alterado de {b['hora_inicio']} para {a['hora_inicio']}"
                   if mudou_hora else "")
            tipo = "mantido"
        mudancas.append({
            "tipo": tipo,
            "rotulo": ROTULO_TIPO[tipo],
            "data_cirurgia": a["data_cirurgia"],
            "dia_semana": _dia_semana_rotulo(a["data_cirurgia"]),
            "sala": a.get("sala") or "—",
            "hora_inicio": a.get("hora_inicio") or b.get("hora_inicio") or "",
            "especialidade": a.get("especialidade") or b.get("especialidade") or "",
            "prontuario": a["prontuario"],
            "paciente": a.get("paciente") or b.get("paciente") or "",
            "procedimento": a.get("procedimento") or b.get("procedimento") or "",
            "medico": a.get("medico") or b.get("medico") or "",
            "anterior": b,
            "atual": a,
            "detalhe": det,
        })

    # 1) Match exato por codigo_cirurgia + mesmo prontuário
    por_cod: dict[tuple[str, str], list[int]] = {}
    for ia, a in enumerate(atual):
        cod = texto(a.get("codigo_cirurgia"))
        if cod:
            por_cod.setdefault((cod, texto(a.get("prontuario"))), []).append(ia)
    for ib, b in enumerate(base):
        cod = texto(b.get("codigo_cirurgia"))
        chave = (cod, texto(b.get("prontuario")))
        if cod and por_cod.get(chave):
            ia = por_cod[chave].pop(0)
            _registrar_igual(ib, ia)

    # 2) Match por (data_cirurgia, prontuario)
    for ib, b in enumerate(base):
        if ib in usados_b:
            continue
        for ia, a in enumerate(atual):
            if ia in usados_a:
                continue
            if b["data_cirurgia"] == a["data_cirurgia"] and b["prontuario"] == a["prontuario"]:
                _registrar_igual(ib, ia)
                break

    # 3) Match por prontuario em outro dia da mesma semana (remanejamento de data)
    for ib, b in enumerate(base):
        if ib in usados_b:
            continue
        for ia, a in enumerate(atual):
            if ia in usados_a:
                continue
            if b["prontuario"] == a["prontuario"]:
                _registrar_igual(ib, ia)
                break

    # 4) Pareamento de TROCA DE PACIENTE na mesma vaga (dia + sala)
    so_b = [ib for ib in range(len(base)) if ib not in usados_b]
    so_a = [ia for ia in range(len(atual)) if ia not in usados_a]

    def _parear_trocas(criterio):
        for ib in list(so_b):
            if ib in usados_b:
                continue
            b = base[ib]
            for ia in list(so_a):
                if ia in usados_a:
                    continue
                a = atual[ia]
                if criterio(b, a):
                    usados_b.add(ib)
                    usados_a.add(ia)
                    det = (f"Saiu {b['prontuario']} ({b.get('paciente') or '—'}) "
                           f"→ entrou {a['prontuario']} ({a.get('paciente') or '—'})")
                    mudancas.append({
                        "tipo": "trocou",
                        "rotulo": ROTULO_TIPO["trocou"],
                        "data_cirurgia": a["data_cirurgia"],
                        "dia_semana": _dia_semana_rotulo(a["data_cirurgia"]),
                        "sala": a.get("sala") or b.get("sala") or "—",
                        "hora_inicio": a.get("hora_inicio") or b.get("hora_inicio") or "",
                        "especialidade": a.get("especialidade") or b.get("especialidade") or "",
                        "prontuario": a["prontuario"],
                        "paciente": a.get("paciente") or "",
                        "procedimento": a.get("procedimento") or "",
                        "medico": a.get("medico") or "",
                        "anterior": b,
                        "atual": a,
                        "detalhe": det,
                    })
                    break

    # 4a) mesmo dia + mesma sala + mesma hora (quando informada)
    _parear_trocas(
        lambda b, a: b["data_cirurgia"] == a["data_cirurgia"]
        and b.get("sala") == a.get("sala")
        and texto(b.get("hora_inicio"))
        and b.get("hora_inicio") == a.get("hora_inicio")
    )
    # 4b) mesmo dia + mesma sala + mesma especialidade
    _parear_trocas(
        lambda b, a: b["data_cirurgia"] == a["data_cirurgia"]
        and b.get("sala") == a.get("sala")
        and b.get("especialidade") == a.get("especialidade")
    )
    # 4c) mesmo dia + mesma sala
    _parear_trocas(
        lambda b, a: b["data_cirurgia"] == a["data_cirurgia"]
        and b.get("sala") == a.get("sala")
    )

    # 5) Restantes só na baseline -> SAIU PACIENTE
    for ib in range(len(base)):
        if ib in usados_b:
            continue
        b = base[ib]
        mudancas.append({
            "tipo": "saiu",
            "rotulo": ROTULO_TIPO["saiu"],
            "data_cirurgia": b["data_cirurgia"],
            "dia_semana": _dia_semana_rotulo(b["data_cirurgia"]),
            "sala": b.get("sala") or "—",
            "hora_inicio": b.get("hora_inicio") or "",
            "especialidade": b.get("especialidade") or "",
            "prontuario": b["prontuario"],
            "paciente": b.get("paciente") or "",
            "procedimento": b.get("procedimento") or "",
            "medico": b.get("medico") or "",
            "anterior": b,
            "atual": None,
            "detalhe": "Estava na programação fechada e saiu do AGHU",
        })

    # 6) Restantes só no atual -> INCLUÍDO PACIENTE
    for ia in range(len(atual)):
        if ia in usados_a:
            continue
        a = atual[ia]
        mudancas.append({
            "tipo": "incluido",
            "rotulo": ROTULO_TIPO["incluido"],
            "data_cirurgia": a["data_cirurgia"],
            "dia_semana": _dia_semana_rotulo(a["data_cirurgia"]),
            "sala": a.get("sala") or "—",
            "hora_inicio": a.get("hora_inicio") or "",
            "especialidade": a.get("especialidade") or "",
            "prontuario": a["prontuario"],
            "paciente": a.get("paciente") or "",
            "procedimento": a.get("procedimento") or "",
            "medico": a.get("medico") or "",
            "anterior": None,
            "atual": a,
            "detalhe": "Incluído na programação após o fechamento da baseline",
        })

    # Ordenação: data → tipo de mudança (alterações primeiro) → sala → hora
    mudancas.sort(
        key=lambda m: (
            m["data_cirurgia"],
            ORDEM_TIPOS.get(m["tipo"], 9),
            m["sala"],
            m["hora_inicio"] or "99:99",
            m["prontuario"],
        )
    )

    cont = {k: 0 for k in ORDEM_TIPOS}
    for m in mudancas:
        cont[m["tipo"]] += 1

    total_base = len(base)
    total_atual = len(atual)
    total_mudancas = cont["trocou"] + cont["saiu"] + cont["incluido"] + cont["remanejado"]
    aderencia = round((cont["mantido"] / total_base) * 100, 1) if total_base else 100.0
    taxa_alt = round(((cont["trocou"] + cont["saiu"] + cont["incluido"]) / total_base) * 100, 1) if total_base else 0.0

    # Resumo por dia útil (segunda a sexta)
    dias_mapa: dict[str, dict] = {}
    if semana_inicio:
        seg = date.fromisoformat(semana_inicio)
        for off in range(5):
            d_iso = (seg + timedelta(days=off)).isoformat()
            dias_mapa[d_iso] = {
                "data": d_iso, "dia_semana": DIAS_SEMANA[off],
                "baseline": 0, "atual": 0,
                "mantido": 0, "remanejado": 0, "trocou": 0, "saiu": 0, "incluido": 0,
            }
    for b in base:
        d = dias_mapa.setdefault(b["data_cirurgia"], {
            "data": b["data_cirurgia"], "dia_semana": _dia_semana_rotulo(b["data_cirurgia"]),
            "baseline": 0, "atual": 0, "mantido": 0, "remanejado": 0, "trocou": 0, "saiu": 0, "incluido": 0,
        })
        d["baseline"] += 1
    for a in atual:
        d = dias_mapa.setdefault(a["data_cirurgia"], {
            "data": a["data_cirurgia"], "dia_semana": _dia_semana_rotulo(a["data_cirurgia"]),
            "baseline": 0, "atual": 0, "mantido": 0, "remanejado": 0, "trocou": 0, "saiu": 0, "incluido": 0,
        })
        d["atual"] += 1
    for m in mudancas:
        d = dias_mapa.get(m["data_cirurgia"])
        if d:
            d[m["tipo"]] += 1
    por_dia = [dias_mapa[k] for k in sorted(dias_mapa)]

    # Resumo por especialidade
    esp_mapa: dict[str, dict] = {}
    for m in mudancas:
        e = m["especialidade"] or "NAO INFORMADA"
        reg = esp_mapa.setdefault(e, {
            "especialidade": e, "mantido": 0, "remanejado": 0, "trocou": 0, "saiu": 0, "incluido": 0, "alteracoes": 0,
        })
        reg[m["tipo"]] += 1
        if m["tipo"] != "mantido":
            reg["alteracoes"] += 1
    por_especialidade = sorted(
        esp_mapa.values(),
        key=lambda x: (-x["alteracoes"], -(x["mantido"] + x["alteracoes"]), x["especialidade"]),
    )

    return {
        "kpis": {
            "total_baseline": total_base,
            "total_atual": total_atual,
            "mantidos": cont["mantido"],
            "remanejados": cont["remanejado"],
            "trocados": cont["trocou"],
            "sairam": cont["saiu"],
            "incluidos": cont["incluido"],
            "total_mudancas": total_mudancas,
            "aderencia_pct": aderencia,
            "taxa_alteracao_pct": taxa_alt,
        },
        "por_dia": por_dia,
        "por_especialidade": por_especialidade,
        "itens": mudancas,
    }


# --------------------------------------------------------- persistência / ações

def buscar_baseline(semana_inicio: str, unidade: str) -> dict | None:
    seg, _ = limites_semana(semana_inicio)
    un = chave_unidade(unidade)
    return db.consultar_um(
        "SELECT * FROM programacao_baselines WHERE semana_inicio = ? AND unidade = ?",
        (seg, un),
    )


def itens_da_baseline(id_baseline: str) -> list[dict]:
    return db.consultar(
        """SELECT codigo_cirurgia, data_cirurgia, unidade, sala, hora_inicio,
                  prontuario, paciente, especialidade, procedimento, medico
             FROM programacao_baseline_itens
            WHERE id_baseline = ?
            ORDER BY data_cirurgia, sala, COALESCE(NULLIF(hora_inicio,''),'99:99'), prontuario""",
        (id_baseline,),
    )


def checagens_da_baseline(id_baseline: str, limite: int = 20) -> list[dict]:
    return db.consultar(
        """SELECT * FROM programacao_checagens
            WHERE id_baseline = ?
            ORDER BY id_checagem DESC LIMIT ?""",
        (id_baseline, int(limite)),
    )


def listar_baselines(unidade: str = "", limite: int = 16) -> list[dict]:
    if texto(unidade):
        un = chave_unidade(unidade)
        linhas = db.consultar(
            """SELECT b.*, (SELECT c.aderencia_pct FROM programacao_checagens c
                             WHERE c.id_baseline = b.id_baseline
                             ORDER BY c.id_checagem DESC LIMIT 1) AS ultima_aderencia,
                      (SELECT c.trocados + c.sairam + c.incluidos + c.remanejados
                         FROM programacao_checagens c
                        WHERE c.id_baseline = b.id_baseline
                        ORDER BY c.id_checagem DESC LIMIT 1) AS ultimas_mudancas
                 FROM programacao_baselines b
                WHERE b.unidade = ?
                ORDER BY b.semana_inicio DESC LIMIT ?""",
            (un, int(limite)),
        )
    else:
        linhas = db.consultar(
            """SELECT b.*, (SELECT c.aderencia_pct FROM programacao_checagens c
                             WHERE c.id_baseline = b.id_baseline
                             ORDER BY c.id_checagem DESC LIMIT 1) AS ultima_aderencia,
                      (SELECT c.trocados + c.sairam + c.incluidos + c.remanejados
                         FROM programacao_checagens c
                        WHERE c.id_baseline = b.id_baseline
                        ORDER BY c.id_checagem DESC LIMIT 1) AS ultimas_mudancas
                 FROM programacao_baselines b
                ORDER BY b.semana_inicio DESC, b.unidade LIMIT ?""",
            (int(limite),),
        )
    for l in linhas:
        l["unidade_rotulo"] = UNIDADES_PROGRAMACAO.get(l["unidade"], {}).get("rotulo", l["unidade"])
    return linhas


def capturar_baseline(
    semana_inicio: str,
    unidade: str,
    usuario: str,
    origem: str = "manual",
    substituir: bool = False,
) -> tuple[bool, str]:
    """Congela a programação da semana (seg a sex) direto do AGHU como baseline."""
    un = chave_unidade(unidade)
    seg, sex = limites_semana(semana_inicio)
    cfg = UNIDADES_PROGRAMACAO[un]

    with _LOCK_PROG:
        existente = buscar_baseline(seg, un)
        if existente and not substituir:
            return False, (
                f"Já existe baseline fechada para {cfg['rotulo']} na semana de "
                f"{data_br(seg)} a {data_br(sex)} (fechada em {existente['fechada_em']})."
            )
        try:
            itens = consultar_aghu_semana(seg, un)
        except aghu_banco.ErroAghu as e:
            return False, str(e)

        agora = db.agora()
        resumo_inicial = comparar_listas(itens, itens, semana_inicio=seg)
        resumo_json = json.dumps(resumo_inicial, ensure_ascii=False)
        id_base = gerar_id("PB")

        with db.transacao() as conn:
            if existente:
                conn.execute("DELETE FROM programacao_baseline_itens WHERE id_baseline = ?", (existente["id_baseline"],))
                conn.execute("DELETE FROM programacao_checagens WHERE id_baseline = ?", (existente["id_baseline"],))
                conn.execute("DELETE FROM programacao_baselines WHERE id_baseline = ?", (existente["id_baseline"],))
            conn.execute(
                """INSERT INTO programacao_baselines
                   (id_baseline, semana_inicio, semana_fim, unidade, origem, fechada_em,
                    fechada_por, total_itens, ultima_consulta_em, ultimo_resumo_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (id_base, seg, sex, un, origem, agora, usuario, len(itens), agora, resumo_json),
            )
            conn.executemany(
                """INSERT INTO programacao_baseline_itens
                   (id_baseline, codigo_cirurgia, data_cirurgia, unidade, sala, hora_inicio,
                    prontuario, paciente, especialidade, procedimento, medico)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                [(id_base, i["codigo_cirurgia"], i["data_cirurgia"], i["unidade"], i["sala"],
                  i["hora_inicio"], i["prontuario"], i["paciente"], i["especialidade"],
                  i["procedimento"], i["medico"]) for i in itens],
            )
            conn.execute(
                """INSERT INTO programacao_checagens
                   (id_baseline, quando, usuario, total_atual, mantidos, remanejados,
                    sairam, incluidos, trocados, aderencia_pct)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (id_base, agora, usuario, len(itens), len(itens), 0, 0, 0, 0, 100.0),
            )

        log.info(
            f"baseline programação · {cfg['rotulo']} · {seg}..{sex} · {len(itens)} itens · origem={origem}",
            usuario=usuario,
        )
        return True, (
            f"Baseline de {cfg['rotulo']} ({data_br(seg)} a {data_br(sex)}) capturada com "
            f"{len(itens)} procedimento(s)."
        )


def comparar_com_aghu(semana_inicio: str, unidade: str, usuario: str) -> tuple[bool, str]:
    """Consulta a programação atual no AGHU e compara com a baseline congelada."""
    un = chave_unidade(unidade)
    seg, sex = limites_semana(semana_inicio)
    cfg = UNIDADES_PROGRAMACAO[un]

    with _LOCK_PROG:
        base = buscar_baseline(seg, un)
        if not base:
            return False, (
                f"Não há baseline capturada para {cfg['rotulo']} na semana de "
                f"{data_br(seg)} a {data_br(sex)}. Capture a baseline primeiro."
            )
        try:
            atuais = consultar_aghu_semana(seg, un)
        except aghu_banco.ErroAghu as e:
            return False, str(e)

        itens_base = itens_da_baseline(base["id_baseline"])
        resumo = comparar_listas(itens_base, atuais, semana_inicio=seg)
        k = resumo["kpis"]
        agora = db.agora()

        with db.transacao() as conn:
            conn.execute(
                """UPDATE programacao_baselines
                      SET ultima_consulta_em = ?, ultimo_resumo_json = ?
                    WHERE id_baseline = ?""",
                (agora, json.dumps(resumo, ensure_ascii=False), base["id_baseline"]),
            )
            conn.execute(
                """INSERT INTO programacao_checagens
                   (id_baseline, quando, usuario, total_atual, mantidos, remanejados,
                    sairam, incluidos, trocados, aderencia_pct)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (base["id_baseline"], agora, usuario, k["total_atual"], k["mantidos"],
                 k["remanejados"], k["sairam"], k["incluidos"], k["trocados"], k["aderencia_pct"]),
            )

        log.info(
            f"comparação programação · {cfg['rotulo']} · {seg}..{sex} · "
            f"trocados={k['trocados']} sairam={k['sairam']} incluidos={k['incluidos']} "
            f"remanejados={k['remanejados']} aderencia={k['aderencia_pct']}%",
            usuario=usuario,
        )
        return True, (
            f"Comparação atualizada ({cfg['rotulo']} · {data_br(seg)} a {data_br(sex)}): "
            f"{k['trocados']} troca(s), {k['sairam']} saída(s), {k['incluidos']} inclusão(ões), "
            f"{k['remanejados']} remanejamento(s) · aderência {k['aderencia_pct']}%."
        )


def painel(semana: str = "", unidade: str = "", tipo: str = "") -> dict:
    """Monta todos os dados da aba Indicadores -> Programação."""
    un = chave_unidade(unidade)
    seg, sex = limites_semana(semana)
    seg_atual, sex_atual = limites_semana(date.today())
    seg_prox, sex_prox = proxima_semana(date.today())
    cfg = UNIDADES_PROGRAMACAO[un]

    base = buscar_baseline(seg, un)
    comparacao = None
    checagens: list[dict] = []
    if base:
        checagens = checagens_da_baseline(base["id_baseline"], 15)
        bruto_json = base.get("ultimo_resumo_json")
        if bruto_json:
            try:
                comparacao = json.loads(bruto_json)
            except Exception:
                comparacao = None
        if comparacao is None:
            itens_base = itens_da_baseline(base["id_baseline"])
            comparacao = comparar_listas(itens_base, itens_base, semana_inicio=seg)

    filtro_tipo = texto(tipo) if texto(tipo) in (*ORDEM_TIPOS.keys(), "mudancas") else ""
    itens_filtrados = []
    if comparacao:
        todos_itens = comparacao.get("itens") or []
        if filtro_tipo == "mudancas":
            itens_filtrados = [i for i in todos_itens if i["tipo"] != "mantido"]
        elif filtro_tipo:
            itens_filtrados = [i for i in todos_itens if i["tipo"] == filtro_tipo]
        else:
            itens_filtrados = todos_itens

    fechamento_dt = horario_fechamento(seg, un)
    return {
        "unidade": un,
        "unidade_rotulo": cfg["rotulo"],
        "regra_fechamento": cfg["regra_fechamento"],
        "fechamento_previsto": fechamento_dt.isoformat(timespec="minutes"),
        "unidades_opcoes": [
            {"chave": c["chave"], "rotulo": c["rotulo"], "regra": c["regra_fechamento"]}
            for c in UNIDADES_PROGRAMACAO.values()
        ],
        "semana_inicio": seg,
        "semana_fim": sex,
        "semana_atual": {"inicio": seg_atual, "fim": sex_atual},
        "proxima_semana": {"inicio": seg_prox, "fim": sex_prox},
        "tipo": filtro_tipo,
        "aghu_configurado": aghu_banco.configurado(),
        "baseline": {
            "id_baseline": base["id_baseline"],
            "origem": base["origem"],
            "fechada_em": base["fechada_em"],
            "fechada_por": base["fechada_por"],
            "total_itens": base["total_itens"],
            "ultima_consulta_em": base["ultima_consulta_em"],
        } if base else None,
        "kpis": comparacao["kpis"] if comparacao else None,
        "por_dia": comparacao["por_dia"] if comparacao else [],
        "por_especialidade": comparacao["por_especialidade"] if comparacao else [],
        "itens": itens_filtrados,
        "checagens": checagens,
        "historico": listar_baselines(un, 12),
    }


def exportar_linhas(semana: str, unidade: str) -> list[dict]:
    """Linhas prontas para exportação CSV das mudanças da programação."""
    dados = painel(semana=semana, unidade=unidade, tipo="")
    linhas: list[dict] = []
    for it in dados["itens"]:
        ant = it.get("anterior") or {}
        atu = it.get("atual") or {}
        linhas.append({
            "Unidade": dados["unidade_rotulo"],
            "Semana": f"{data_br(dados['semana_inicio'])} a {data_br(dados['semana_fim'])}",
            "Data": data_br(it["data_cirurgia"]),
            "Dia": it["dia_semana"],
            "Sala": it["sala"],
            "Hora": it["hora_inicio"] or "—",
            "Classificacao": it["rotulo"],
            "Especialidade": it["especialidade"],
            "Prontuario_Atual": atu.get("prontuario") or "—",
            "Paciente_Atual": atu.get("paciente") or "—",
            "Procedimento_Atual": atu.get("procedimento") or "—",
            "Medico_Atual": atu.get("medico") or "—",
            "Prontuario_Baseline": ant.get("prontuario") or "—",
            "Paciente_Baseline": ant.get("paciente") or "—",
            "Procedimento_Baseline": ant.get("procedimento") or "—",
            "Medico_Baseline": ant.get("medico") or "—",
            "Detalhe": it.get("detalhe") or "",
        })
    return linhas


# --------------------------------------------------------- rotina automática

def executar_rotina(agora: datetime | None = None) -> list[str]:
    """Rotina automática de fechamento de baseline e acompanhamento da semana.

    1. Fecha a baseline da PRÓXIMA semana assim que passa do horário de corte:
       - Bloco Cirúrgico: quarta 00:00 (terça meia-noite)
       - Hemodinâmica:    sexta  00:00 (quinta meia-noite)
       Nunca sobrescreve uma baseline já fechada.
    2. Se a semana ATUAL já tem baseline e a última checagem foi há >= 60 min,
       atualiza a comparação automaticamente com o AGHU.
    """
    if not aghu_banco.configurado():
        return []
    agora = agora or datetime.now()
    mensagens: list[str] = []
    seg_atual, _ = limites_semana(agora.date())
    seg_prox, _ = proxima_semana(agora.date())

    for un, cfg in UNIDADES_PROGRAMACAO.items():
        # 1) Fechamento automático da baseline da semana seguinte
        corte = horario_fechamento(seg_prox, un)
        if agora >= corte and not buscar_baseline(seg_prox, un):
            ok, msg = capturar_baseline(seg_prox, un, "rotina-programacao", origem="automatica")
            mensagens.append(f"baseline {cfg['rotulo']} ({seg_prox}) · {'ok' if ok else 'falhou'} · {msg}")

        # 2) Reconciliação periódica da semana atual (a cada 60 min, se já há baseline)
        base_atual = buscar_baseline(seg_atual, un)
        if base_atual:
            precisa = True
            ult = texto(base_atual.get("ultima_consulta_em"))
            if ult:
                try:
                    dt_ult = datetime.fromisoformat(ult)
                    precisa = (agora - dt_ult) >= timedelta(minutes=60)
                except ValueError:
                    precisa = True
            if precisa:
                ok, msg = comparar_com_aghu(seg_atual, un, "rotina-programacao")
                mensagens.append(f"checagem {cfg['rotulo']} ({seg_atual}) · {'ok' if ok else 'falhou'} · {msg}")

    return mensagens


async def rotina(intervalo_min: int = 15) -> None:
    """Laço periódico iniciado no lifespan do FastAPI."""
    from starlette.concurrency import run_in_threadpool

    await asyncio.sleep(5)
    if "PYTEST_CURRENT_TEST" in os.environ:
        return
    while True:
        try:
            for m in await run_in_threadpool(executar_rotina):
                print(f"Programação semanal (AGHU): {m}")
        except asyncio.CancelledError:
            raise
        except Exception as erro:  # noqa: BLE001
            print(f"Programação semanal (AGHU): erro {erro.__class__.__name__}: {erro}")
        await asyncio.sleep(max(1, intervalo_min) * 60)
