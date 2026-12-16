"""Controle de saldo de empenho para materiais consignados.

Para materiais consignados, o fornecedor deixa o material no hospital e só
fatura quando ele é usado. Cada uso precisa ser vinculado a um empenho — a
"linha de crédito" que autoriza aquele gasto — e debita uma unidade do saldo.
Sem saldo, não dá para vincular: é preciso pedir mais orçamento à gestão antes
de continuar. Um empenho costuma cobrir várias medidas/especificações do mesmo
material (ex.: cateter balão em vários tamanhos) — todas debitam do mesmo
saldo, contado em unidades, não por especificação.

Este módulo não altera o fluxo de rastreabilidade existente. Ele só observa
unidades que já chegaram ao estado final `utilizado` (registrado no paciente)
com `tipo_entrada == 'consignado'`, e controla um vínculo à parte — nunca muda
o status da unidade em si.
"""

import sqlite3
from datetime import date, timedelta

from .. import db, log
from ..config import LIMIAR_ALERTA_EMPENHO
from ..domain import UTILIZADO
from ..erros import ErroDeNegocio
from ..utils import data_br, data_iso, decimal, gerar_id, hoje_iso, inteiro, texto
from . import alertas

MODULO = "consignados"


# =========================================================
# EMPENHOS
# =========================================================

def _com_saldo(linha: dict) -> dict:
    empenho = dict(linha)
    vinculados = empenho.pop("vinculados", 0) or 0
    total = empenho["quantidade_total"] or 0
    saldo = max(0, total - vinculados)
    empenho["saldo"] = saldo
    empenho["utilizados"] = vinculados
    empenho["valor_total"] = round(total * empenho["valor_unitario"], 2)
    empenho["valor_utilizado"] = round(vinculados * empenho["valor_unitario"], 2)
    empenho["valor_saldo"] = round(saldo * empenho["valor_unitario"], 2)
    empenho["percentual_usado"] = round(100 * vinculados / total, 1) if total else 0.0
    # v17: limite de segurança em unidades. Empenho antigo, sem limite gravado,
    # usa o percentual geral da configuração.
    limite = empenho.get("limite_seguranca")
    if limite is None:
        limite = int(round(total * (1 - LIMIAR_ALERTA_EMPENHO)))
    empenho["limite"] = limite
    empenho["no_limite"] = empenho.get("status") == "ativo" and saldo <= limite
    codigos = texto(empenho.pop("codigos_aghu", "") or "")
    empenho["codigos_aghu"] = [c for c in codigos.split(",") if c]
    # nov/2026: códigos consignados cobertos, cada um com o AGHU associado.
    pares = texto(empenho.pop("pares_consignado", "") or "")
    empenho["pares"] = [{"consignado": p.split("=", 1)[0], "aghu": (p.split("=", 1) + [""])[1]}
                        for p in sorted(pares.split(",")) if p]
    empenho["codigos_consignado"] = [p["consignado"] for p in empenho["pares"]]
    # v17: vigência da licitação. Fora da vigência o empenho não recebe débito.
    hoje = hoje_iso()
    inicio, fim = texto(empenho.get("vigencia_inicio")), texto(empenho.get("vigencia_fim"))
    empenho["vigencia"] = ("vencida" if fim and fim < hoje else
                           "futura" if inicio and inicio > hoje else "vigente")
    empenho["identificacao"] = (texto(empenho.get("numero"))
                                or (f"Registro {empenho['numero_registro']}" if texto(empenho.get("numero_registro")) else "")
                                or (f"Pregão {empenho['numero_pregao']}" if texto(empenho.get("numero_pregao")) else "")
                                or (f"Processo {empenho['numero_processo']}" if texto(empenho.get("numero_processo")) else "")
                                or "—")
    return empenho


def _codigos(valor) -> list[str]:
    import re
    return list(dict.fromkeys(
        c.strip().upper() for c in re.split(r"[\s,;]+", texto(valor)) if c.strip()))


def cadastrar(dados: dict, usuario: str) -> tuple[bool, str]:
    fornecedor = texto(dados.get("fornecedor"))
    material = texto(dados.get("material"))
    numero = texto(dados.get("numero"))
    quantidade = inteiro(dados.get("quantidade_total"), 0)
    valor_unitario = decimal(dados.get("valor_unitario"))

    processo = texto(dados.get("numero_processo"))
    pregao = texto(dados.get("numero_pregao"))
    registro = texto(dados.get("numero_registro"))
    if not (numero or processo or pregao or registro):
        return False, ("Informe ao menos um número: do empenho, do processo, do pregão ou "
                       "do registro de licitação.")
    if not fornecedor:
        return False, "Informe o fornecedor."
    # nov/2026: o empenho é cadastrado pelo CÓDIGO CONSIGNADO; o AGHU vem da
    # associação (ou é informado ao lado, e a associação é criada).
    from . import consignado_aghu
    ok_pares, pares = consignado_aghu.resolver_pares(_pares(dados))
    if not ok_pares:
        return False, pares
    codigos = list(dict.fromkeys(a for _, a, _ in pares))
    if not material:
        from . import materiais
        material = materiais.descritivo_hospital(codigos[0])
    if not material:
        # Sem catálogo carregado: identifica pelo(s) código(s) AGHU.
        material = "AGHU " + ", ".join(codigos)
    if quantidade <= 0:
        return False, "A quantidade de unidades do empenho precisa ser maior que zero."
    if valor_unitario <= 0:
        return False, "Informe o valor unitário."
    import math
    limite_txt = texto(dados.get("limite_seguranca"))
    limite = inteiro(limite_txt, -1) if limite_txt else math.ceil(quantidade * 0.2)
    if limite < 0 or limite >= quantidade:
        return False, ("O limite de segurança precisa ser um número de unidades entre 0 e "
                       f"{quantidade - 1}.")

    vig_inicio = data_iso(dados.get("vigencia_inicio")) if texto(dados.get("vigencia_inicio")) else ""
    vig_fim = data_iso(dados.get("vigencia_fim")) if texto(dados.get("vigencia_fim")) else ""
    if texto(dados.get("vigencia_inicio")) and not vig_inicio:
        return False, "Data de início da vigência inválida (use dd/mm/aaaa)."
    if texto(dados.get("vigencia_fim")) and not vig_fim:
        return False, "Data de fim da vigência inválida (use dd/mm/aaaa)."
    if vig_inicio and vig_fim and vig_fim < vig_inicio:
        return False, "O fim da vigência não pode ser antes do início."

    data_empenho = data_iso(dados.get("data_empenho")) or vig_inicio or db.agora()[:10]

    id_empenho = gerar_id("EMP")
    with db.transacao() as conn:
        conn.execute(
            """INSERT INTO empenhos
               (id_empenho, numero, fornecedor, material, data_empenho, quantidade_total,
                valor_unitario, status, observacao, criado_em, criado_por, limite_seguranca,
                vigencia_inicio, vigencia_fim, numero_processo, numero_pregao, numero_registro)
               VALUES (?,?,?,?,?,?,?,'ativo',?,?,?,?,?,?,?,?,?)""",
            (id_empenho, numero, fornecedor, material, data_empenho,
             quantidade, valor_unitario, texto(dados.get("observacao")), db.agora(), usuario,
             limite, vig_inicio or None, vig_fim or None, processo or None, pregao or None,
             registro or None),
        )
        for codigo in codigos:
            conn.execute("INSERT INTO empenho_aghu (id_empenho, codigo_aghu) VALUES (?,?)",
                         (id_empenho, codigo))
        for consignado, aghu, nova in pares:
            if nova:
                consignado_aghu.salvar(consignado, aghu, usuario, fornecedor, conn=conn)
            conn.execute("INSERT INTO empenho_consignado (id_empenho, codigo_consignado, codigo_aghu) VALUES (?,?,?)",
                         (id_empenho, consignado, aghu))
    return True, id_empenho


def _vinculos_ativos(id_empenho: str) -> int:
    return inteiro(db.escalar(
        """SELECT COUNT(*) FROM empenho_vinculos
            WHERE id_empenho = ? AND COALESCE(cancelado_em, '') = ''""", (texto(id_empenho),)), 0)


def editar(id_empenho: str, dados: dict, usuario: str) -> tuple[bool, str]:
    """v18.68 — corrigir um empenho já cadastrado.

    Camila (09/12/2026): "caso eu erre algum dado (...) ter as possibilidades de
    editar e excluir são importantes."

    As mesmas validações do cadastro, mais uma: a quantidade não pode cair
    abaixo do que já foi debitado, senão o saldo ficaria negativo e o alerta de
    limite passaria a mentir. Os códigos (consignado → AGHU) não mudam por aqui;
    para trocá-los existe a associação, que tem histórico próprio.
    """
    atual = buscar(id_empenho)
    if not atual:
        return False, "Empenho não encontrado."

    quantidade = inteiro(dados.get("quantidade_total"), 0)
    valor_unitario = decimal(dados.get("valor_unitario"))
    fornecedor = texto(dados.get("fornecedor"))
    numero = texto(dados.get("numero"))
    processo = texto(dados.get("numero_processo"))
    pregao = texto(dados.get("numero_pregao"))
    registro = texto(dados.get("numero_registro"))

    if not (numero or processo or pregao or registro):
        return False, ("Informe ao menos um número: do empenho, do processo, do pregão ou "
                       "do registro de licitação.")
    if not fornecedor:
        return False, "Informe o fornecedor."
    if quantidade <= 0:
        return False, "A quantidade de unidades do empenho precisa ser maior que zero."
    if valor_unitario <= 0:
        return False, "Informe o valor unitário."

    usados = _vinculos_ativos(id_empenho)
    if quantidade < usados:
        return False, (f"Este empenho já tem {usados} unidade(s) debitada(s); a quantidade não "
                       f"pode ficar abaixo disso. Para reduzir, cancele os vínculos primeiro.")

    import math
    limite_txt = texto(dados.get("limite_seguranca"))
    limite = inteiro(limite_txt, -1) if limite_txt else math.ceil(quantidade * 0.2)
    if limite < 0 or limite >= quantidade:
        return False, ("O limite de segurança precisa ser um número de unidades entre 0 e "
                       f"{quantidade - 1}.")

    vig_inicio = data_iso(dados.get("vigencia_inicio")) if texto(dados.get("vigencia_inicio")) else ""
    vig_fim = data_iso(dados.get("vigencia_fim")) if texto(dados.get("vigencia_fim")) else ""
    if texto(dados.get("vigencia_inicio")) and not vig_inicio:
        return False, "Data de início da vigência inválida (use dd/mm/aaaa)."
    if texto(dados.get("vigencia_fim")) and not vig_fim:
        return False, "Data de fim da vigência inválida (use dd/mm/aaaa)."
    if vig_inicio and vig_fim and vig_fim < vig_inicio:
        return False, "O fim da vigência não pode ser antes do início."

    material = texto(dados.get("material")) or texto(atual.get("material"))
    data_empenho = (data_iso(dados.get("data_empenho")) or texto(atual.get("data_empenho"))
                    or vig_inicio or db.agora()[:10])

    db.executar(
        """UPDATE empenhos
              SET numero = ?, fornecedor = ?, material = ?, data_empenho = ?,
                  quantidade_total = ?, valor_unitario = ?, observacao = ?,
                  limite_seguranca = ?, vigencia_inicio = ?, vigencia_fim = ?,
                  numero_processo = ?, numero_pregao = ?, numero_registro = ?
            WHERE id_empenho = ?""",
        (numero, fornecedor, material, data_empenho, quantidade, valor_unitario,
         texto(dados.get("observacao")), limite, vig_inicio or None, vig_fim or None,
         processo or None, pregao or None, registro or None, texto(id_empenho)))
    log.info(f"empenho {id_empenho} editado "
             f"(qtd {atual.get('quantidade_total')} → {quantidade})", usuario)
    return True, "Empenho atualizado."


def excluir(id_empenho: str, usuario: str, motivo: str = "") -> tuple[bool, str]:
    """v18.68 — apagar um empenho lançado em duplicidade.

    Só sai o que nunca foi usado. Empenho com unidade debitada guarda o
    histórico do consumo, e apagá-lo deixaria peça consignada sem a origem —
    para esse caso existe o "Encerrar", que fecha sem apagar nada.
    """
    empenho = buscar(id_empenho)
    if not empenho:
        return False, "Empenho não encontrado."
    usados = _vinculos_ativos(id_empenho)
    if usados:
        return False, (f"Este empenho já tem {usados} unidade(s) debitada(s) e não pode ser "
                       f"excluído — o consumo perderia a origem. Use “Encerrar empenho”.")
    with db.transacao() as conn:
        conn.execute("DELETE FROM empenho_vinculos WHERE id_empenho = ?", (texto(id_empenho),))
        conn.execute("DELETE FROM empenho_consignado WHERE id_empenho = ?", (texto(id_empenho),))
        conn.execute("DELETE FROM empenho_aghu WHERE id_empenho = ?", (texto(id_empenho),))
        conn.execute("DELETE FROM alertas WHERE link = ?", (f"/consignados/empenhos/{id_empenho}",))
        conn.execute("DELETE FROM empenhos WHERE id_empenho = ?", (texto(id_empenho),))
    log.info(f"empenho {id_empenho} excluído ({empenho.get('identificacao') or '—'}, "
             f"{empenho.get('fornecedor') or '—'})" + (f" · motivo: {motivo}" if texto(motivo) else ""),
             usuario)
    return True, "Empenho excluído."


def _pares(dados: dict) -> list[tuple[str, str]]:
    """Pares (código consignado, AGHU) do formulário ou da planilha.

    Formulário: lista `pares`. Planilha/texto: `codigos_consignado` (um ou
    vários, separados por vírgula) e `codigos_aghu` alinhados — um AGHU só vale
    para todos; AGHU em branco vem da associação.
    """
    if dados.get("pares"):
        return [(texto(c), texto(a)) for c, a in dados["pares"]]
    consignados = _codigos(dados.get("codigos_consignado"))
    aghus = _codigos(dados.get("codigos_aghu"))
    if not consignados:
        return []
    if len(aghus) == len(consignados):
        return list(zip(consignados, aghus))
    if len(aghus) == 1:
        return [(c, aghus[0]) for c in consignados]
    return [(c, "") for c in consignados]


PARADO_DIAS = 90


def _preencher_codigo_master(linhas: list[dict]) -> None:
    """v18.73 — item 1a: o código master na lista de empenhos.

    Camila (11/12/2026): "preciso que também traga o código master".

    Ele não fica no empenho: vem da planilha da MasterTools, que já é
    importada para `materiais_mestre` com a coluna "Código Master". Aqui a
    gente só puxa pelo código AGHU — guardar uma cópia no empenho criaria uma
    segunda verdade, que envelheceria na primeira vez que a planilha fosse
    recarregada.

    Uma consulta só para a lista inteira; um empenho que cobre vários AGHU
    mostra os masters de todos eles.
    """
    aghus = {texto(c).upper() for l in linhas for c in (l.get("codigos_aghu") or [])}
    aghus.discard("")
    if not aghus:
        for l in linhas:
            l["codigos_master"] = []
        return
    marcadores = ",".join("?" for _ in aghus)
    por_aghu = {texto(r["codigo_aghu"]).upper(): texto(r["codigo_master"])
                for r in db.consultar(
                    f"""SELECT codigo_aghu, codigo_master FROM materiais_mestre
                        WHERE UPPER(codigo_aghu) IN ({marcadores})
                          AND COALESCE(codigo_master, '') <> ''""", list(aghus))}
    for l in linhas:
        masters = [por_aghu.get(texto(c).upper(), "") for c in (l.get("codigos_aghu") or [])]
        l["codigos_master"] = sorted({m for m in masters if m})


def listar(fornecedor: str = "", status: str = "", termo: str = "",
           uso: str = "") -> list[dict]:
    """v18.72 — a lista abre pelo que está em movimento.

    POR QUE A ORDEM MUDOU. No banco de produção em 10/12/2026 havia 22
    empenhos cadastrados e 20 deles nunca tinham recebido um único uso. A ordem
    antiga (situação, depois data do empenho) deixava o único que andava —
    002054, Microport, com os dois stents de 09 e 10/12 — no meio de vinte
    linhas paradas, todas com a mesma cara: "6 de 6", "8 de 8", "20 de 20".

    Agora o critério é o último uso, do mais recente para o mais antigo, e os
    que nunca andaram vão para o fim (mantendo entre si a ordem antiga). O
    `ultimo_uso` também vai para a tela como coluna, porque sem ele não dá para
    distinguir um empenho que nunca foi usado de um usado toda semana.

    `uso` filtra: "com_uso", "sem_uso" ou "parados" (com uso, mas nenhum nos
    últimos PARADO_DIAS dias — esses são os que valem uma pergunta: ou o
    material deixou de ser usado, ou o vínculo está deixando de ser feito).
    """
    condicoes = ["1=1"]
    params: list = []
    if texto(fornecedor):
        condicoes.append("e.fornecedor = ?")
        params.append(texto(fornecedor))
    if texto(status):
        condicoes.append("e.status = ?")
        params.append(texto(status))
    if texto(termo):
        condicoes.append("""(e.material LIKE ? OR e.numero LIKE ? OR e.fornecedor LIKE ?
            OR e.numero_processo LIKE ? OR e.numero_pregao LIKE ? OR e.numero_registro LIKE ?
            OR EXISTS (SELECT 1 FROM empenho_aghu x WHERE x.id_empenho = e.id_empenho
                       AND x.codigo_aghu LIKE ?)
            OR EXISTS (SELECT 1 FROM empenho_consignado y WHERE y.id_empenho = e.id_empenho
                       AND y.codigo_consignado LIKE ?))""")
        params += [f"%{texto(termo)}%"] * 7 + [f"%{texto(termo).upper()}%"]

    linhas = db.consultar(
        f"""SELECT e.*, COUNT(v.id_vinculo) AS vinculados,
                   MAX(v.data_vinculo) AS ultimo_uso,
                   SUM(CASE WHEN v.id_vinculo IS NOT NULL
                             AND COALESCE(v.comunicado_em, '') = ''
                             AND COALESCE(v.nf_numero, '') = ''
                            THEN 1 ELSE 0 END) AS a_comunicar,
                   (SELECT GROUP_CONCAT(codigo_aghu) FROM empenho_aghu x
                     WHERE x.id_empenho = e.id_empenho) AS codigos_aghu,
                   (SELECT GROUP_CONCAT(codigo_consignado || '=' || COALESCE(codigo_aghu, '')) FROM empenho_consignado y
                     WHERE y.id_empenho = e.id_empenho) AS pares_consignado
            FROM empenhos e
            LEFT JOIN empenho_vinculos v
                   ON v.id_empenho = e.id_empenho AND v.status = 'ativo'
            WHERE {' AND '.join(condicoes)}
            GROUP BY e.id_empenho
            -- Quem tem uso primeiro, do mais recente para o mais antigo; os
            -- nunca usados no fim, na ordem de antes.
            ORDER BY (v.id_vinculo IS NULL), MAX(v.data_vinculo) DESC,
                     e.status, e.data_empenho DESC, e.criado_em DESC""",
        params,
    )
    linhas = [_com_saldo(l) for l in linhas]
    _preencher_codigo_master(linhas)
    corte = (date.today() - timedelta(days=PARADO_DIAS)).isoformat()
    for l in linhas:
        l["ultimo_uso"] = texto(l.get("ultimo_uso"))
        l["a_comunicar"] = int(l.get("a_comunicar") or 0)
        l["parado"] = bool(l["ultimo_uso"]) and l["ultimo_uso"][:10] < corte
    if texto(uso) == "com_uso":
        linhas = [l for l in linhas if l["ultimo_uso"]]
    elif texto(uso) == "sem_uso":
        linhas = [l for l in linhas if not l["ultimo_uso"]]
    elif texto(uso) == "parados":
        linhas = [l for l in linhas if l["parado"]]
    return linhas


def buscar(id_empenho: str) -> dict | None:
    linha = db.consultar_um(
        """SELECT e.*, COUNT(v.id_vinculo) AS vinculados,
                  MAX(v.data_vinculo) AS ultimo_uso,
                  SUM(CASE WHEN v.id_vinculo IS NOT NULL
                            AND COALESCE(v.comunicado_em, '') = ''
                            AND COALESCE(v.nf_numero, '') = ''
                           THEN 1 ELSE 0 END) AS a_comunicar,
                  (SELECT GROUP_CONCAT(codigo_aghu) FROM empenho_aghu x
                    WHERE x.id_empenho = e.id_empenho) AS codigos_aghu,
                  (SELECT GROUP_CONCAT(codigo_consignado || '=' || COALESCE(codigo_aghu, '')) FROM empenho_consignado y
                     WHERE y.id_empenho = e.id_empenho) AS pares_consignado
           FROM empenhos e
           LEFT JOIN empenho_vinculos v
                  ON v.id_empenho = e.id_empenho AND v.status = 'ativo'
           WHERE e.id_empenho = ?
           GROUP BY e.id_empenho""",
        (texto(id_empenho),),
    )
    if not linha:
        return None
    linha = _com_saldo(linha)
    _preencher_codigo_master([linha])
    linha["ultimo_uso"] = texto(linha.get("ultimo_uso"))
    linha["a_comunicar"] = int(linha.get("a_comunicar") or 0)
    return linha


def disponiveis(fornecedor: str = "") -> list[dict]:
    """Empenhos ativos com saldo — as opções válidas para um novo vínculo."""
    return [e for e in listar(fornecedor=fornecedor, status="ativo") if e["saldo"] > 0]


def candidatos_para_unidade(unidade) -> list[dict]:
    """v18.69 — os empenhos que podem receber ESTE uso, na ordem do débito.

    Pelo código AGHU, como `empenhos_da_unidade`. Se o material não tem empenho
    nenhum pelo AGHU, cai para o nome do fornecedor, que é o que a tela fazia
    antes — ali ainda é melhor mostrar algo do que uma lista vazia.
    """
    candidatos = [buscar(i) for i in empenhos_da_unidade(unidade)]
    com_saldo = [e for e in candidatos if e and e["saldo"] > 0]
    if com_saldo:
        return com_saldo
    return disponiveis(fornecedor=texto(_valor(unidade, "fornecedor")))


def encerrar(id_empenho: str, usuario: str, motivo: str = "") -> tuple[bool, str]:
    empenho = buscar(id_empenho)
    if not empenho:
        return False, "Empenho não encontrado."
    if empenho["status"] != "ativo":
        return False, "Este empenho já não está ativo."
    with db.transacao() as conn:
        conn.execute(
            """UPDATE empenhos SET status = 'encerrado', encerrado_em = ?, encerrado_por = ?,
                                   observacao = CASE WHEN ? <> '' THEN
                                       COALESCE(observacao || ' | ', '') || 'Encerrado: ' || ?
                                       ELSE observacao END
               WHERE id_empenho = ?""",
            (db.agora(), usuario, texto(motivo), texto(motivo), id_empenho),
        )
    return True, ("Empenho encerrado. Ele deixa de aparecer como opção para novos vínculos, "
                  "mas o histórico continua disponível.")


def reabrir(id_empenho: str, usuario: str, motivo: str = "") -> tuple[bool, str]:
    """Cancela o encerramento de um empenho fechado por engano, voltando-o a 'ativo'."""
    empenho = buscar(id_empenho)
    if not empenho:
        return False, "Empenho não encontrado."
    if empenho["status"] == "ativo":
        return False, "Este empenho já está ativo."
    if empenho["status"] != "encerrado":
        return False, "Só é possível cancelar o encerramento de um empenho encerrado."
    motivo = texto(motivo)
    with db.transacao() as conn:
        conn.execute(
            """UPDATE empenhos SET status = 'ativo', encerrado_em = NULL, encerrado_por = NULL,
                                   observacao = CASE WHEN ? <> '' THEN
                                       COALESCE(NULLIF(observacao, '') || ' | ', '') || 'Encerramento cancelado: ' || ?
                                       ELSE observacao END
               WHERE id_empenho = ? AND status = 'encerrado'""",
            (motivo, motivo, id_empenho),
        )
        db.registrar_evento(
            conn, tipo="empenho_reaberto", usuario=usuario, motivo=motivo,
            observacao=f"Empenho {empenho.get('identificacao') or id_empenho} reaberto (encerramento cancelado).",
        )
    log.info(f"empenho reaberto · {empenho.get('identificacao') or id_empenho}", usuario=usuario)
    return True, "Encerramento cancelado. O empenho voltou a ficar ativo para novos vínculos."


# =========================================================
# VÍNCULO USO → EMPENHO
# =========================================================

def itens_pendentes_de_vinculo(limite: int = 200) -> list[dict]:
    """Consignados já utilizados no paciente que ainda não têm vínculo ativo a um empenho."""
    return db.consultar(
        f"""SELECT u.id_unidade, u.xProd, u.codigo_aghu, u.codigo_consignado, u.nLote, u.numero_serie, u.dVal,
                   u.fornecedor, u.vUnCom, a.prontuario, a.paciente, a.sala, a.especialidade,
                   a.data_procedimento,
                   (SELECT data_evento FROM eventos ev WHERE ev.id_unidade = u.id_unidade
                     AND ev.tipo = 'registrar_uso' ORDER BY ev.id_evento DESC LIMIT 1) AS data_uso
            FROM unidades u
            LEFT JOIN atendimentos a ON a.id_atendimento = u.id_atendimento
            WHERE u.status = '{UTILIZADO}' AND u.tipo_entrada = 'consignado'
              AND NOT EXISTS (
                  SELECT 1 FROM empenho_vinculos v
                  WHERE v.id_unidade = u.id_unidade AND v.status = 'ativo'
              )
            ORDER BY u.atualizado_em DESC LIMIT ?""",
        (limite,),
    )


def contar_pendentes_de_vinculo() -> int:
    return db.escalar(
        f"""SELECT COUNT(*) FROM unidades u
            WHERE u.status = '{UTILIZADO}' AND u.tipo_entrada = 'consignado'
              AND NOT EXISTS (
                  SELECT 1 FROM empenho_vinculos v
                  WHERE v.id_unidade = u.id_unidade AND v.status = 'ativo'
              )"""
    )


def vincular(id_unidade: str, id_empenho: str, usuario: str, observacao: str = "") -> tuple[bool, str]:
    """Vincula uma unidade consignada já utilizada a um empenho, debitando o saldo.

    Funciona como um limite de cartão de crédito: sem saldo, o vínculo é
    recusado — não dá para gerar um gasto sem cobertura de empenho.
    """
    id_unidade = texto(id_unidade)
    id_empenho = texto(id_empenho)
    if not id_unidade or not id_empenho:
        return False, "Selecione o item e o empenho."

    unidade = db.consultar_um("SELECT * FROM unidades WHERE id_unidade = ?", (id_unidade,))
    if not unidade:
        return False, "Item não encontrado."
    if unidade["status"] != UTILIZADO:
        return False, "Este item ainda não foi registrado como utilizado no paciente."
    coberto = db.escalar(
        "SELECT COUNT(*) FROM empenho_aghu WHERE id_empenho = ? AND codigo_aghu = ?",
        (id_empenho, texto(unidade["codigo_aghu"]).upper())) or db.escalar(
        "SELECT COUNT(*) FROM empenho_consignado WHERE id_empenho = ? AND codigo_consignado = ?",
        (id_empenho, texto(_valor(unidade, "codigo_consignado")).upper().replace(" ", "")))
    if unidade["tipo_entrada"] != "consignado" and not coberto:
        return False, "Este item não é consignado — não precisa de vínculo a empenho."

    id_vinculo = gerar_id("VIN")
    try:
        # Saldo e vínculo duplicado são checados DENTRO da transação. Conferir
        # antes e gravar depois abre uma janela em que duas pessoas vinculam ao
        # mesmo tempo, cada uma vendo a última unidade livre — e o empenho
        # estoura o saldo sem ninguém perceber.
        with db.transacao() as conn:
            linha = conn.execute(
                """SELECT e.*, COUNT(v.id_vinculo) AS vinculados
                   FROM empenhos e
                   LEFT JOIN empenho_vinculos v
                          ON v.id_empenho = e.id_empenho AND v.status = 'ativo'
                   WHERE e.id_empenho = ?
                   GROUP BY e.id_empenho""",
                (id_empenho,),
            ).fetchone()
            if linha is None:
                raise ErroDeNegocio("Empenho não encontrado.")
            empenho = _com_saldo(dict(linha))
            if empenho["status"] != "ativo":
                raise ErroDeNegocio("Este empenho está encerrado e não aceita novos vínculos.")
            if empenho["saldo"] <= 0:
                raise ErroDeNegocio(
                    f"Empenho {empenho.get('identificacao') or empenho['numero']} sem saldo disponível "
                    f"({empenho['quantidade_total']} de {empenho['quantidade_total']} já usadas). "
                    f"Solicite mais saldo à gestão antes de vincular este uso.")
            if conn.execute(
                "SELECT 1 FROM empenho_vinculos WHERE id_unidade = ? AND status = 'ativo'",
                (id_unidade,),
            ).fetchone():
                raise ErroDeNegocio("Este item já está vinculado a um empenho.")

            saldo_antes = empenho["saldo"]
            conn.execute(
                """INSERT INTO empenho_vinculos
                   (id_vinculo, id_empenho, id_unidade, status, data_vinculo, usuario, observacao)
                   VALUES (?,?,?,'ativo',?,?,?)""",
                (id_vinculo, id_empenho, id_unidade, db.agora(), usuario, texto(observacao)),
            )
    except ErroDeNegocio as recusa:
        return False, str(recusa)
    except sqlite3.IntegrityError:
        # Índice único parcial: a outra ponta da corrida chegou primeiro.
        return False, "Este item já está vinculado a um empenho."

    saldo_depois = saldo_antes - 1
    _avaliar_alerta(empenho, saldo_antes, saldo_depois, usuario)

    return True, (f"Vinculado ao empenho {empenho.get('identificacao') or empenho['numero']} — "
                  f"{saldo_depois} de {empenho['quantidade_total']} unidade(s) restante(s).")


def _avaliar_alerta(empenho: dict, saldo_antes: int, saldo_depois: int, usuario: str) -> None:
    """Dispara alerta ao esgotar o saldo, ou ao cruzar o limiar de aviso antecipado.

    A checagem "antes < limiar <= depois" garante que o alerta antecipado
    dispara uma única vez, no vínculo exato que cruza o limiar — não a cada
    vínculo seguinte, o que enche a lista de avisos repetidos e sem utilidade.
    """
    total = empenho["quantidade_total"]
    if total <= 0:
        return
    identificacao = f"{empenho.get('identificacao') or empenho['numero']} ({empenho['fornecedor']} · {empenho['material']})"
    limite = empenho.get("limite")
    if limite is None:
        limite = int(round(total * (1 - LIMIAR_ALERTA_EMPENHO)))

    if saldo_depois == 0:
        alertas.criar(
            modulo_destino=MODULO,
            titulo="Empenho sem saldo",
            mensagem=(f"O empenho {identificacao} chegou a 0 de {total} unidade(s) "
                      f"disponíveis. Solicite mais saldo à gestão antes do próximo uso "
                      f"deste material — sem isso, novos vínculos serão recusados."),
            usuario=usuario,
            link=f"/consignados/empenhos/{empenho['id_empenho']}",
        )
    elif saldo_depois <= limite < saldo_antes:
        # Cruzou o limite de segurança agora — um aviso só, neste uso.
        alertas.criar(
            modulo_destino=MODULO,
            titulo="Comprar mais empenho — limite de segurança atingido",
            mensagem=(f"O empenho {identificacao} chegou ao limite de segurança: restam "
                      f"{saldo_depois} de {total} unidade(s) (limite: {limite}). "
                      f"Providencie novo empenho antes que o saldo acabe."),
            usuario=usuario,
            link=f"/consignados/empenhos/{empenho['id_empenho']}",
        )


def buscar_vinculo(id_vinculo: str) -> dict | None:
    return db.consultar_um(
        "SELECT * FROM empenho_vinculos WHERE id_vinculo = ?", (texto(id_vinculo),)
    )


def cancelar_vinculo(id_vinculo: str, usuario: str, motivo: str) -> tuple[bool, str]:
    """Desfaz um vínculo feito por engano — o saldo do empenho volta.

    Nada é apagado: o vínculo original continua na tabela, marcado como
    cancelado com o motivo, seguindo o mesmo princípio do estorno de uso.
    """
    if not texto(motivo):
        return False, "Informe o motivo do cancelamento — ele fica registrado."
    vinculo = buscar_vinculo(id_vinculo)
    if not vinculo:
        return False, "Vínculo não encontrado."
    if vinculo["status"] != "ativo":
        return False, "Este vínculo já foi cancelado."
    # v18.73 — Camila (11/12/2026): "depois de 'comunicado' não faz sentido ter
    # opção de cancelar".
    #
    # O fornecedor já foi avisado de que este material foi usado e pode já estar
    # emitindo a nota; cancelar por baixo faria o hospital receber uma NF de um
    # uso que não existe mais. A v18.72 deixava cancelar e avisava depois — o
    # aviso chegava tarde demais, quando o estrago já estava feito.
    #
    # A trava não é um beco sem saída: quem errou desmarca a comunicação (e aí
    # sabe que precisa avisar o fornecedor) e o cancelamento volta a ser
    # possível. Com a NF registrada não há mais volta por aqui — aí o acerto é
    # com o fornecedor e com o financeiro, não no TraceOPME.
    if texto(vinculo.get("nf_numero")):
        return False, (f"Não dá para cancelar: a nota fiscal {texto(vinculo['nf_numero'])} "
                       "deste material já foi registrada. Resolva com o fornecedor.")
    if texto(vinculo.get("comunicado_em")):
        return False, (
            "Não dá para cancelar: este uso já foi comunicado ao fornecedor em "
            f"{data_br(texto(vinculo['comunicado_em'])[:10])}. Se foi engano, primeiro "
            "desmarque a comunicação — e avise o fornecedor para desconsiderar, porque "
            "ele pode já estar emitindo a nota fiscal.")

    with db.transacao() as conn:
        conn.execute(
            """UPDATE empenho_vinculos
               SET status = 'cancelado', motivo_cancelamento = ?,
                   cancelado_em = ?, cancelado_por = ?
               WHERE id_vinculo = ?""",
            (texto(motivo), db.agora(), usuario, texto(id_vinculo)),
        )
    return True, ("Vínculo cancelado. A unidade volta a aguardar vínculo e o saldo do "
                  "empenho volta.")


# =========================================================
# COMUNICAÇÃO AO FORNECEDOR  (v18.72)
# =========================================================
# Camila (10/12/2026): "toda vez que um material é utilizado, em seguida é
# preciso comunicar para o fornecedor para solicitar a NF de compra".
#
# O uso do consignado é o momento em que o material vira compra. O fornecedor
# só emite a nota depois de ser avisado, e até a nota chegar o hospital tem
# material no paciente, saldo de empenho debitado e nada faturado. Antes desta
# versão esse intervalo não existia em lugar nenhum do sistema: quem lembrava,
# lembrava de cabeça.
#
# A marca fica no VÍNCULO, que é a unidade da tarefa: um uso, um item a pedir.
# Mas o trabalho não é feito por empenho — é por fornecedor, num e-mail só com
# vários itens. Por isso `a_comunicar` varre todos os empenhos de uma vez e
# agrupa por fornecedor; a coluna dentro de um empenho é para consulta.

def _vinculo_para_comunicacao(linha: dict) -> dict:
    """Os rótulos que as telas usam, calculados num lugar só."""
    linha["comunicado"] = bool(texto(linha.get("comunicado_em")))
    linha["tem_nf"] = bool(texto(linha.get("nf_numero")))
    if linha["tem_nf"]:
        linha["situacao_comunicacao"] = "nf_recebida"
        linha["rotulo_comunicacao"] = f"NF {texto(linha['nf_numero'])}"
    elif linha["comunicado"]:
        linha["situacao_comunicacao"] = "comunicado"
        linha["rotulo_comunicacao"] = (
            f"comunicado {data_br(texto(linha['comunicado_em'])[:10])}"
            f" por {texto(linha.get('comunicado_por')) or '—'}")
    else:
        linha["situacao_comunicacao"] = "a_comunicar"
        linha["rotulo_comunicacao"] = "falta comunicar"
    return linha


def marcar_comunicado(ids: list[str], usuario: str, observacao: str = "",
                      comunicado: bool = True) -> tuple[bool, str]:
    """Marca (ou desmarca) usos como comunicados ao fornecedor.

    Desmarcar é permitido de propósito: marcar "comunicado" é afirmar que uma
    coisa foi feita FORA do sistema, e quem erra precisa poder voltar atrás. O
    que não acontece é apagar — a ida e a volta ficam no log.
    """
    ids = [texto(i) for i in (ids or []) if texto(i)]
    if not ids:
        return False, "Selecione pelo menos um material."
    marcados = 0
    with db.transacao() as conn:
        for id_vinculo in ids:
            linha = conn.execute(
                "SELECT status, comunicado_em, nf_numero FROM empenho_vinculos WHERE id_vinculo = ?",
                (id_vinculo,)).fetchone()
            if not linha or linha["status"] != "ativo":
                continue
            if comunicado and texto(linha["comunicado_em"]):
                continue                      # já estava marcado, não remarca a data
            if not comunicado and texto(linha["nf_numero"]):
                continue                      # com NF recebida, desmarcar não faz sentido
            conn.execute(
                """UPDATE empenho_vinculos
                   SET comunicado_em = ?, comunicado_por = ?, comunicado_observacao = ?
                   WHERE id_vinculo = ?""",
                ((db.agora(), usuario, texto(observacao)) if comunicado else ("", "", ""))
                + (id_vinculo,),
            )
            marcados += 1
    if not marcados:
        return False, ("Nada a marcar — os materiais escolhidos já estavam nessa situação "
                       "ou têm nota fiscal registrada.")
    verbo = "comunicado(s) ao fornecedor" if comunicado else "devolvido(s) para 'falta comunicar'"
    log.info(f"{marcados} vínculo(s) {verbo}", usuario=usuario)
    return True, f"{marcados} material(is) marcado(s) como {verbo}."


def registrar_nf(ids: list[str], numero: str, usuario: str) -> tuple[bool, str]:
    """Fecha o ciclo: a nota fiscal de compra chegou.

    Só depois disto o hospital pode pagar. Um uso com NF registrada conta como
    resolvido e sai da fila de pendências.
    """
    ids = [texto(i) for i in (ids or []) if texto(i)]
    if not ids:
        return False, "Selecione pelo menos um material."
    if not texto(numero):
        return False, "Informe o número da nota fiscal."
    agora = db.agora()
    gravados = 0
    sem_comunicar = 0
    with db.transacao() as conn:
        for id_vinculo in ids:
            linha = conn.execute(
                "SELECT status, comunicado_em FROM empenho_vinculos WHERE id_vinculo = ?",
                (id_vinculo,)).fetchone()
            if not linha or linha["status"] != "ativo":
                continue
            # v18.75 — a ordem do processo é lei.
            #
            # Camila (13/12/2026): "Eu estou conseguindo informar o número da
            # nota fiscal, mesmo sem ter comunicado ao fornecedor. Isso não
            # pode acontecer. Primeiro tenho que comunicar, para depois receber
            # a NF."
            #
            # A v18.72 marcava a comunicação sozinha quando a NF chegava, com o
            # argumento de que "se a nota veio, o fornecedor soube". Só que isso
            # apagava a etapa: a data da comunicação passava a ser a da nota, e
            # o tempo entre uma e outra — que é justamente o que ela quer
            # acompanhar — virava zero em todos os casos.
            if not texto(linha["comunicado_em"]):
                sem_comunicar += 1
                continue
            conn.execute(
                """UPDATE empenho_vinculos
                   SET nf_numero = ?, nf_em = ?, nf_por = ?
                   WHERE id_vinculo = ?""",
                (texto(numero), agora, usuario, id_vinculo),
            )
            gravados += 1
    if not gravados:
        if sem_comunicar:
            return False, (f"{sem_comunicar} material(is) ainda não foram comunicados ao "
                           "fornecedor. Comunique primeiro — a nota só vem depois disso.")
        return False, "Nada a registrar — os materiais escolhidos não estão ativos."
    log.info(f"NF {texto(numero)} registrada em {gravados} vínculo(s)", usuario=usuario)
    recado = f"NF {texto(numero)} registrada em {gravados} material(is)."
    if sem_comunicar:
        recado += (f" Outros {sem_comunicar} ficaram de fora porque ainda não foram "
                   "comunicados ao fornecedor.")
    return True, recado


def a_comunicar(fornecedor: str = "", situacao: str = "a_comunicar") -> list[dict]:
    """A fila de trabalho, de todos os empenhos, agrupada por fornecedor.

    `situacao`: "a_comunicar" (o padrão), "comunicado" (avisado, aguardando a
    nota) ou "" para os dois.
    """
    from ..config import rotulo_unidade
    condicoes = ["v.status = 'ativo'", "COALESCE(v.nf_numero, '') = ''"]
    params: list = []
    if texto(situacao) == "a_comunicar":
        condicoes.append("COALESCE(v.comunicado_em, '') = ''")
    elif texto(situacao) == "comunicado":
        condicoes.append("COALESCE(v.comunicado_em, '') <> ''")
    if texto(fornecedor):
        condicoes.append("e.fornecedor = ?")
        params.append(texto(fornecedor))
    linhas = db.consultar(
        f"""SELECT v.*, e.fornecedor, e.numero AS numero_empenho, e.numero_pregao,
                   e.id_empenho, u.xProd, u.codigo_aghu, u.codigo_consignado,
                   u.nLote, u.numero_serie, u.dVal,
                   COALESCE(NULLIF(u.descritivo_hospital, ''), NULLIF(m.descritivo_hospital, ''),
                            NULLIF(e.material, ''), u.xProd) AS descricao_aghu,
                   a.prontuario, a.paciente, a.sala, a.unidade, a.especialidade,
                   a.data_procedimento, a.procedimento, a.medico
            FROM empenho_vinculos v
            JOIN empenhos e ON e.id_empenho = v.id_empenho
            JOIN unidades u ON u.id_unidade = v.id_unidade
            LEFT JOIN materiais_mestre m ON m.codigo_aghu = u.codigo_aghu
            LEFT JOIN atendimentos a ON a.id_atendimento = u.id_atendimento
            WHERE {' AND '.join(condicoes)}
            ORDER BY e.fornecedor, v.data_vinculo""",
        params,
    )
    for l in linhas:
        _vinculo_para_comunicacao(l)
        l["descricao_hc"] = l["descricao_aghu"]
        l["unidade_rotulo"] = rotulo_unidade(l["unidade"]) if l.get("unidade") else "—"
    return linhas


def por_fornecedor(situacao: str = "a_comunicar") -> list[dict]:
    """A mesma fila, já agrupada — é assim que o trabalho é feito: um e-mail
    por fornecedor, com vários itens."""
    grupos: dict[str, dict] = {}
    for linha in a_comunicar(situacao=situacao):
        nome = texto(linha["fornecedor"]) or "(sem fornecedor)"
        grupo = grupos.setdefault(nome, {"fornecedor": nome, "itens": [], "mais_antigo": ""})
        grupo["itens"].append(linha)
        quando = texto(linha.get("data_vinculo"))[:10]
        if quando and (not grupo["mais_antigo"] or quando < grupo["mais_antigo"]):
            grupo["mais_antigo"] = quando
    for grupo in grupos.values():
        grupo["quantidade"] = len(grupo["itens"])
        grupo["dias_parado"] = _dias_desde(grupo["mais_antigo"])
    # O fornecedor que está esperando há mais tempo primeiro.
    return sorted(grupos.values(), key=lambda g: (-g["dias_parado"], g["fornecedor"]))


def _dias_desde(dia: str) -> int:
    if not texto(dia):
        return 0
    try:
        return (date.today() - date.fromisoformat(texto(dia)[:10])).days
    except ValueError:
        return 0


def contar_a_comunicar() -> int:
    """Para o contador do hub de Consignados, do lado de 'Vincular uso a empenho'."""
    linha = db.consultar_um(
        """SELECT COUNT(*) AS n FROM empenho_vinculos v
           WHERE v.status = 'ativo' AND COALESCE(v.comunicado_em, '') = ''
             AND COALESCE(v.nf_numero, '') = ''""")
    return int(linha["n"]) if linha else 0


def vinculados(situacao: str = "", inicio: str = "", fim: str = "",
               fornecedor: str = "", termo: str = "", limite: int = 5000) -> list[dict]:
    """v18.73 — TODOS os materiais vinculados, de todos os empenhos.

    Camila (11/12/2026): "Depois que comunica o material vinculado, ele
    desaparece da lista dos materiais que foram vinculados para um empenho.
    Para não se perder esses dados, deve ter a lista de todos os materiais
    vinculados." E, no item 5: "onde eu consigo ver a relação de consignados
    com NF? Hoje eu só consigo ver eu abrir o empenho."

    A tela "Comunicar ao fornecedor" é fila de trabalho: o que já foi tratado
    sai dela, de propósito. O histórico precisava de um lugar próprio, e é
    este. As três abas da v18.73 (Por paciente, Todos os vinculados, Com nota
    fiscal) são recortes desta mesma consulta.

    `situacao`: "" (todos), "a_comunicar", "comunicado" (sem NF) ou
    "nf_recebida". Cancelados entram só quando `situacao` é "" ou
    "cancelados" — um vínculo cancelado não é um material consignado a pagar,
    mas sumir com ele esconderia justamente o que se quer auditar.
    """
    from ..config import rotulo_unidade
    condicoes = ["1=1"]
    params: list = []
    if texto(situacao) == "cancelados":
        condicoes.append("v.status <> 'ativo'")
    else:
        condicoes.append("v.status = 'ativo'")
    if texto(situacao) == "a_comunicar":
        condicoes.append("COALESCE(v.comunicado_em, '') = '' AND COALESCE(v.nf_numero, '') = ''")
    elif texto(situacao) == "comunicado":
        condicoes.append("COALESCE(v.comunicado_em, '') <> '' AND COALESCE(v.nf_numero, '') = ''")
    elif texto(situacao) == "nf_recebida":
        condicoes.append("COALESCE(v.nf_numero, '') <> ''")
    if data_iso(inicio):
        condicoes.append("substr(v.data_vinculo, 1, 10) >= ?")
        params.append(data_iso(inicio))
    if data_iso(fim):
        condicoes.append("substr(v.data_vinculo, 1, 10) <= ?")
        params.append(data_iso(fim))
    if texto(fornecedor):
        condicoes.append("e.fornecedor = ?")
        params.append(texto(fornecedor))
    if texto(termo):
        alvo = f"%{texto(termo).upper()}%"
        condicoes.append(
            "(UPPER(COALESCE(a.paciente, '')) LIKE ? OR COALESCE(a.prontuario, '') LIKE ?"
            " OR COALESCE(u.codigo_aghu, '') LIKE ? OR UPPER(COALESCE(u.xProd, '')) LIKE ?"
            " OR COALESCE(m.codigo_master, '') LIKE ? OR COALESCE(v.nf_numero, '') LIKE ?)")
        params.extend([alvo] * 6)
    params.append(limite)
    linhas = db.consultar(
        f"""SELECT v.*, e.fornecedor, e.numero AS numero_empenho, e.numero_pregao,
                   e.id_empenho, e.valor_unitario,
                   u.xProd, u.codigo_aghu, u.codigo_consignado, u.nLote,
                   u.numero_serie, u.dVal, u.tipo_entrada,
                   m.codigo_master,
                   COALESCE(NULLIF(u.descritivo_hospital, ''), NULLIF(m.descritivo_hospital, ''),
                            NULLIF(e.material, ''), u.xProd) AS descricao_aghu,
                   a.prontuario, a.paciente, a.sala, a.unidade, a.especialidade,
                   a.data_procedimento, a.procedimento, a.medico, a.id_atendimento
            FROM empenho_vinculos v
            JOIN empenhos e ON e.id_empenho = v.id_empenho
            JOIN unidades u ON u.id_unidade = v.id_unidade
            LEFT JOIN materiais_mestre m ON m.codigo_aghu = u.codigo_aghu
            LEFT JOIN atendimentos a ON a.id_atendimento = u.id_atendimento
            WHERE {' AND '.join(condicoes)}
            ORDER BY v.data_vinculo DESC
            LIMIT ?""",
        params,
    )
    for l in linhas:
        _vinculo_para_comunicacao(l)
        l["descricao_hc"] = l["descricao_aghu"]
        l["unidade_rotulo"] = rotulo_unidade(l["unidade"]) if l.get("unidade") else "—"
        l["codigo_master"] = texto(l.get("codigo_master"))
    return linhas


def nf_do_consignado(id_unidade: str) -> dict | None:
    """v18.73 — item 6: a nota fiscal de compra desta peça consignada.

    Camila (11/12/2026): "para os consignados, depois que eu receber a nota
    fiscal, esse número aparecer na identificação do material quando eu clicar
    em cima do nome."

    Não confundir com a nota de ENTRADA: consignado entra sem nota, porque é do
    fornecedor; só vira compra quando é usado no paciente, e é essa nota que o
    hospital paga. Ela fica no vínculo do empenho, não na unidade.
    """
    linha = db.consultar_um(
        """SELECT v.nf_numero, v.nf_em, v.nf_por, v.comunicado_em,
                  e.numero AS numero_empenho, e.fornecedor
           FROM empenho_vinculos v
           JOIN empenhos e ON e.id_empenho = v.id_empenho
           WHERE v.id_unidade = ? AND v.status = 'ativo'
           ORDER BY v.data_vinculo DESC LIMIT 1""",
        (texto(id_unidade),))
    if not linha or not texto(linha["nf_numero"]):
        return None
    return {"numero": texto(linha["nf_numero"]),
            "em": texto(linha["nf_em"]),
            "por": texto(linha["nf_por"]),
            "empenho": texto(linha["numero_empenho"]),
            "fornecedor": texto(linha["fornecedor"])}


def fornecedores() -> list[str]:
    """Os fornecedores que têm empenho — para o filtro das abas."""
    return [texto(l["fornecedor"]) for l in db.consultar(
        "SELECT DISTINCT fornecedor FROM empenhos WHERE COALESCE(fornecedor, '') <> '' "
        "ORDER BY fornecedor") if texto(l["fornecedor"])]


def por_paciente(situacao: str = "", inicio: str = "", fim: str = "",
                 fornecedor: str = "", termo: str = "") -> list[dict]:
    """v18.73 — item 2: os consignados de cada paciente, com o empenho de cada peça.

    Camila: "consolidasse apenas todos os OPME por paciente, com os respectivos
    dados do material (trazer o código master tb) e o respectivo número do
    empenho vinculado."

    Agrupado pelo ATENDIMENTO, não pelo prontuário: o mesmo paciente pode ter
    vindo duas vezes, e juntar os dois procedimentos numa linha só faria
    perder de que procedimento cada peça foi.
    """
    grupos: dict[str, dict] = {}
    for linha in vinculados(situacao=situacao, inicio=inicio, fim=fim,
                            fornecedor=fornecedor, termo=termo):
        chave = texto(linha.get("id_atendimento")) or f"sem-atendimento-{linha['id_vinculo']}"
        grupo = grupos.setdefault(chave, {
            "id_atendimento": texto(linha.get("id_atendimento")),
            "paciente": texto(linha.get("paciente")) or "(sem paciente)",
            "prontuario": texto(linha.get("prontuario")),
            "sala": texto(linha.get("sala")),
            "unidade_rotulo": linha["unidade_rotulo"],
            "especialidade": texto(linha.get("especialidade")),
            "data_procedimento": texto(linha.get("data_procedimento")),
            "itens": [],
        })
        grupo["itens"].append(linha)
    for grupo in grupos.values():
        grupo["quantidade"] = len(grupo["itens"])
    return sorted(grupos.values(),
                  key=lambda g: (g["data_procedimento"] or "", g["paciente"]), reverse=True)


# (título, largura relativa) — a descrição é a que precisa de espaço.
_COLUNAS_PDF = [("Paciente", 2.0), ("Prontuário", 1.0), ("Cód. master", 1.0),
                ("AGHU", 0.9), ("Descrição", 3.4), ("Lote", 1.1), ("Validade", 1.0),
                ("Qtd.", 0.5), ("Fornecedor", 1.8), ("Empenho", 1.0), ("NF", 0.9)]


def _linha_pdf(v: dict) -> list[str]:
    from ..utils import data_br as _d
    return [texto(v.get("paciente")) or "—", texto(v.get("prontuario")) or "—",
            v["codigo_master"] or "—", texto(v.get("codigo_aghu")) or "—",
            texto(v["descricao_hc"]), texto(v.get("nLote")) or "—",
            _d(texto(v.get("dVal"))) or "—", "1",
            texto(v.get("fornecedor")) or "—", texto(v.get("numero_empenho")) or "—",
            texto(v.get("nf_numero")) or "—"]


_TITULO_ABA = {
    "": "Materiais vinculados a empenho",
    "a_comunicar": "Vinculados — falta comunicar ao fornecedor",
    "comunicado": "Vinculados — comunicados, aguardando a nota fiscal",
    "nf_recebida": "Vinculados — com nota fiscal recebida",
    "cancelados": "Vínculos cancelados",
}


def pdf_vinculados(situacao: str = "", inicio: str = "", fim: str = "",
                   fornecedor: str = "", termo: str = "",
                   agrupar_por_paciente: bool = False) -> bytes | None:
    """O PDF respeita o filtro da tela — o que você vê é o que imprime."""
    from ..pdf_simples import tabela
    from ..utils import data_br as _d
    itens = vinculados(situacao=situacao, inicio=inicio, fim=fim,
                       fornecedor=fornecedor, termo=termo)
    if not itens:
        return None
    periodo = (f"{_d(data_iso(inicio)) or 'início'} a {_d(data_iso(fim)) or 'hoje'}"
               if (data_iso(inicio) or data_iso(fim)) else "todo o período")
    if agrupar_por_paciente:
        linhas = []
        for grupo in por_paciente(situacao=situacao, inicio=inicio, fim=fim,
                                  fornecedor=fornecedor, termo=termo):
            for v in grupo["itens"]:
                linhas.append(_linha_pdf(v))
    else:
        linhas = [_linha_pdf(v) for v in itens]
    info = [("Situação", {"": "todos os vinculados",
                          "a_comunicar": "falta comunicar ao fornecedor",
                          "comunicado": "comunicados, aguardando a NF",
                          "nf_recebida": "com nota fiscal recebida",
                          "cancelados": "vínculos cancelados"}.get(texto(situacao), "todos")),
            ("Período", periodo),
            ("Fornecedor", texto(fornecedor) or "todos"),
            ("Total", f"{len(itens)} material(is)")]
    return tabela(
        titulo=_TITULO_ABA.get(texto(situacao), _TITULO_ABA[""]),
        subtitulo=("Agrupado por paciente · a data é a do uso no paciente"
                   if agrupar_por_paciente else "A data é a do uso no paciente"),
        informacoes=info,
        colunas=list(_COLUNAS_PDF),
        linhas=linhas,
        quebrar_linhas=True,
    )


def texto_para_o_email(fornecedor: str) -> str:
    """A lista pronta para colar no e-mail do fornecedor.

    Leva o que o fornecedor precisa para emitir a nota: o que foi usado, em
    quem, quando, e contra qual empenho. Sem isso a pessoa teria de montar o
    e-mail à mão, olhando a tela — que é exatamente o trabalho que esta tela
    existe para tirar.
    """
    from ..utils import data_br as _d
    itens = a_comunicar(fornecedor=fornecedor)
    if not itens:
        return ""
    linhas = [f"Materiais consignados utilizados — {texto(fornecedor)}",
              "Solicitamos a emissão da nota fiscal de compra dos itens abaixo.", ""]
    for n, i in enumerate(itens, 1):
        detalhe = [f"{n}. {texto(i['descricao_hc'])}"]
        detalhe.append(f"   AGHU {texto(i['codigo_aghu']) or '—'}"
                       f" · consignado {texto(i['codigo_consignado']) or '—'}")
        detalhe.append(f"   Lote {texto(i['nLote']) or '—'}"
                       f" · validade {_d(texto(i['dVal'])) or '—'}"
                       f" · série {texto(i['numero_serie']) or '—'}")
        detalhe.append(f"   Paciente {texto(i.get('paciente')) or '—'}"
                       f" (prontuário {texto(i.get('prontuario')) or '—'})"
                       f" · uso em {_d(texto(i['data_vinculo'])[:10]) or '—'}")
        if texto(i.get("procedimento")):
            detalhe.append(f"   Procedimento: {texto(i['procedimento'])}")
        if texto(i.get("medico")):
            detalhe.append(f"   Médico: {texto(i['medico'])}")
        detalhe.append(f"   Empenho {texto(i.get('numero_empenho')) or '—'}"
                       + (f" · Pregão {texto(i['numero_pregao'])}"
                          if texto(i.get("numero_pregao")) else ""))
        linhas.append("\n".join(detalhe))
    linhas.append("")
    linhas.append(f"Total: {len(itens)} item(ns).")
    return "\n".join(linhas)


def vinculos_do_empenho(id_empenho: str, limite: int = 300, inicio: str = "",
                        fim: str = "", so_ativos: bool = True,
                        comunicacao: str = "") -> list[dict]:
    """Materiais vinculados ao empenho, com a descrição do AGHU, validade, série,
    especialidade e unidade (Bloco ou Hemodinâmica). Filtro por período (data do
    vínculo, que é a data do uso). Por padrão só os vínculos ativos: o cancelado
    não debita o empenho e não interessa ao relatório."""
    from ..config import rotulo_unidade
    condicoes, params = ["v.id_empenho = ?"], [texto(id_empenho)]
    if so_ativos:
        condicoes.append("v.status = 'ativo'")
    if data_iso(inicio):
        condicoes.append("substr(v.data_vinculo, 1, 10) >= ?")
        params.append(data_iso(inicio))
    if data_iso(fim):
        condicoes.append("substr(v.data_vinculo, 1, 10) <= ?")
        params.append(data_iso(fim))
    # v18.72 — "o que ainda falta comunicar ao fornecedor", dentro deste empenho.
    if texto(comunicacao) == "a_comunicar":
        condicoes.append("COALESCE(v.comunicado_em, '') = '' AND COALESCE(v.nf_numero, '') = ''")
    elif texto(comunicacao) == "comunicado":
        condicoes.append("COALESCE(v.comunicado_em, '') <> '' AND COALESCE(v.nf_numero, '') = ''")
    elif texto(comunicacao) == "nf_recebida":
        condicoes.append("COALESCE(v.nf_numero, '') <> ''")
    params.append(limite)
    linhas = db.consultar(
        f"""SELECT v.*, u.xProd, u.codigo_aghu, u.codigo_consignado, u.nLote, u.numero_serie, u.dVal,
                   COALESCE(NULLIF(u.descritivo_hospital, ''), NULLIF(m.descritivo_hospital, ''),
                            NULLIF(e.material, ''), u.xProd) AS descricao_aghu,
                   a.prontuario, a.paciente, a.sala, a.unidade, a.especialidade, a.data_procedimento
            FROM empenho_vinculos v
            JOIN unidades u ON u.id_unidade = v.id_unidade
            LEFT JOIN empenhos e ON e.id_empenho = v.id_empenho
            LEFT JOIN materiais_mestre m ON m.codigo_aghu = u.codigo_aghu
            LEFT JOIN atendimentos a ON a.id_atendimento = u.id_atendimento
            WHERE {' AND '.join(condicoes)}
            ORDER BY v.data_vinculo DESC LIMIT ?""",
        params,
    )
    for l in linhas:
        _vinculo_para_comunicacao(l)
        l["descricao_hc"] = l["descricao_aghu"]
        l["unidade_rotulo"] = rotulo_unidade(l["unidade"]) if l.get("unidade") else "—"
    return linhas


def pdf_vinculos(id_empenho: str, inicio: str = "", fim: str = "") -> bytes | None:
    """v17 — relatório em PDF dos materiais vinculados, no período escolhido."""
    from ..pdf_simples import tabela
    from ..utils import data_br, data_hora_br, moeda
    empenho = buscar(id_empenho)
    if not empenho:
        return None
    vinculos = vinculos_do_empenho(id_empenho, limite=100000, inicio=inicio, fim=fim)
    ativos = vinculos
    periodo = (f"{data_br(data_iso(inicio)) or 'início'} a {data_br(data_iso(fim)) or 'hoje'}"
               if (data_iso(inicio) or data_iso(fim)) else "todo o período")
    info = [("Fornecedor", empenho["fornecedor"]),
            ("Material / AGHU", f"{empenho['material']} · AGHU {', '.join(empenho['codigos_aghu'])}"),
            ("Código consignado → AGHU", ", ".join(f"{p['consignado']} → {p['aghu'] or '—'}" for p in empenho["pares"]) or "—"),
            ("Licitação", " · ".join(x for x in (
                f"Processo {empenho.get('numero_processo')}" if empenho.get("numero_processo") else "",
                f"Pregão {empenho.get('numero_pregao')}" if empenho.get("numero_pregao") else "",
                f"Registro {empenho.get('numero_registro')}" if empenho.get("numero_registro") else "",
            ) if x) or "—"),
            ("Vigência", f"{data_br(empenho.get('vigencia_inicio')) or '—'} a {data_br(empenho.get('vigencia_fim')) or '—'}"),
            ("Saldo atual", f"{empenho['saldo']} de {empenho['quantidade_total']} unidade(s) · "
                            f"valor unitário {moeda(empenho['valor_unitario'])}")]
    linhas = [[data_hora_br(v["data_vinculo"]),
               v["descricao_aghu"] or "",
               v["codigo_consignado"] or "", v["codigo_aghu"] or "", v["nLote"] or "", data_br(v["dVal"]) or "",
               v["numero_serie"] or "", v["prontuario"] or "",
               v["paciente"] or "", v["especialidade"] or "", v["unidade_rotulo"]] for v in vinculos]
    return tabela(
        titulo=f"Empenho {empenho['identificacao']} — materiais vinculados",
        subtitulo=f"Período: {periodo}",
        informacoes=info,
        colunas=[("Data do uso", 1.25), ("Produto (descrição AGHU)", 3.0), ("Consignado", 1.0), ("AGHU", .8), ("Lote", 1.1),
                 ("Validade", 1.2), ("Nº série", 1.0), ("Prontuário", 1.25), ("Paciente", 1.7),
                 ("Especialidade", 1.45), ("Unidade", 1.3)],
        linhas=linhas,
        quebrar_linhas=True,
        totais=[f"{len(ativos)} material(is) vinculado(s) no período · "
                f"{moeda(len(ativos) * (empenho['valor_unitario'] or 0))}"],
        rodape="TraceOPME · Consignados - Empenhos",
    )



# =========================================================
# v17 — DÉBITO AUTOMÁTICO PELO CÓDIGO AGHU
# =========================================================

# v18.69: aqui existia uma segunda `empenho_para_aghu`, da v17, que a definição
# mais abaixo já sobrescrevia — código morto que ainda bloqueava o empenho fora
# da vigência e enganava quem lesse o arquivo. A que vale delega para
# `empenho_para_unidade`.


def aghu_tem_empenho(codigo_aghu: str) -> bool:
    return bool(db.escalar(
        """SELECT COUNT(*) FROM empenho_aghu x JOIN empenhos e ON e.id_empenho = x.id_empenho
           WHERE x.codigo_aghu = ? AND e.status = 'ativo'""",
        (texto(codigo_aghu).strip().upper(),)))


def _valor(linha, campo: str):
    try:
        return linha[campo]
    except (KeyError, IndexError):
        return None


def _consignado_da_unidade(unidade) -> str:
    return texto(_valor(unidade, "codigo_consignado")).upper().replace(" ", "")


def _ids_por_consignado(codigo: str) -> list[str]:
    return [l["id_empenho"] for l in db.consultar(
        """SELECT e.id_empenho FROM empenhos e JOIN empenho_consignado y ON y.id_empenho = e.id_empenho
           WHERE y.codigo_consignado = ? AND e.status = 'ativo'
           ORDER BY CASE WHEN COALESCE(e.vigencia_fim, '') = '' THEN 1 ELSE 0 END, e.vigencia_fim,
                     COALESCE(e.data_empenho, e.criado_em), e.criado_em""", (codigo,))]


def _ids_por_aghu(codigo_aghu: str) -> list[str]:
    """v18.69 — todo empenho ativo que cobre este AGHU, o que vence primeiro à frente.

    O AGHU vem de duas origens: do próprio empenho (`empenho_aghu`) e do par
    consignado → AGHU (`empenho_consignado`). As duas contam, senão o empenho
    cadastrado pelo código do fornecedor ficaria invisível para o material.
    """
    return [l["id_empenho"] for l in db.consultar(
        """SELECT e.id_empenho FROM empenhos e
            WHERE e.status = 'ativo'
              AND (EXISTS (SELECT 1 FROM empenho_aghu x
                            WHERE x.id_empenho = e.id_empenho AND x.codigo_aghu = ?)
                OR EXISTS (SELECT 1 FROM empenho_consignado y
                            WHERE y.id_empenho = e.id_empenho AND y.codigo_aghu = ?))
            ORDER BY CASE WHEN COALESCE(e.vigencia_fim, '') = '' THEN 1 ELSE 0 END, e.vigencia_fim,
                      COALESCE(e.data_empenho, e.criado_em), e.criado_em""",
        (texto(codigo_aghu).strip().upper(), texto(codigo_aghu).strip().upper()))]


def empenhos_da_unidade(unidade) -> list[str]:
    """Empenhos ativos que cobrem a unidade — pelo CÓDIGO AGHU.

    v18.69 — Camila (09/12/2026): "vincular empenhos a partir do código AGHU e
    não do consignado."

    Até aqui o casamento era pelo código consignado, e só caía no AGHU quando
    nenhum empenho tinha aquele consignado. Na prática o mesmo produto chega com
    códigos consignados diferentes (cada fornecedor tem o seu, e um produto novo
    ganha código novo), e o uso ficava "sem empenho" com saldo sobrando ao lado:
    o AGHU é o que identifica o material, e é por ele que o empenho responde.

    Ordem de preferência: o que VENCE PRIMEIRO, para gastar o saldo que corre
    risco antes do que ainda tem prazo; empenho sem fim de vigência fica por
    último; empatou, o mais antigo.
    """
    aghu = texto(_valor(unidade, "codigo_aghu")).strip().upper()
    if aghu:
        ids = _ids_por_aghu(aghu)
        if ids:
            return ids
    # Sem AGHU (ou nenhum empenho para ele), ainda vale o código consignado:
    # é o caso do material cadastrado só com o código do fornecedor.
    consignado = _consignado_da_unidade(unidade)
    return _ids_por_consignado(consignado) if consignado else []


def empenho_para_aghu(codigo_aghu: str) -> dict | None:
    """Compatibilidade: empenho ativo, vigente e com saldo que cobre o AGHU (unidade sem código consignado)."""
    return empenho_para_unidade({"codigo_aghu": codigo_aghu, "codigo_consignado": ""})


def empenho_para_unidade(unidade) -> dict | None:
    """O empenho ativo e com saldo que cobre a unidade.

    v18.69 — Camila (09/12/2026): "se o empenho tiver saldo, mesmo fora da
    vigência, é possível usar o saldo. Se tiver mais de um empenho para o mesmo
    produto, usar o empenho de validade mais próxima de encerrar."

    Antes a vigência vencida bloqueava o débito, e o uso caía em "pendente de
    vínculo" com saldo parado ao lado. Quem decide se o saldo vencido pode ser
    usado é a gestão, não o sistema; o papel dele é debitar do lugar certo e
    deixar registrado.

    A ordem vem de `empenhos_da_unidade`: vence primeiro, debita primeiro — o
    saldo em risco sai antes do que ainda tem prazo. Como o vencido é o que já
    "encerrou", ele é naturalmente o primeiro da fila.
    """
    for id_empenho in empenhos_da_unidade(unidade):
        empenho = buscar(id_empenho)
        if empenho and empenho["saldo"] > 0:
            return empenho
    return None


def vincular_automatico(id_unidade: str, usuario: str) -> dict | None:
    """Chamado logo depois do registro de uso. Debita o saldo do empenho do
    código consignado (nov/2026) — ou do AGHU, nos empenhos antigos.

    Devolve None quando não há empenho (nada a fazer), ou
    {"ok": bool, "mensagem": str, "alerta": bool} para a tela mostrar.
    """
    unidade = db.consultar_um(
        "SELECT id_unidade, codigo_aghu, codigo_consignado, tipo_entrada FROM unidades WHERE id_unidade = ?",
        (texto(id_unidade),))
    if not unidade or not (texto(unidade["codigo_aghu"]) or texto(unidade["codigo_consignado"])):
        return None
    consignado = _consignado_da_unidade(unidade)
    # v18.69: o empenho responde pelo AGHU, então é ele que a mensagem nomeia.
    rotulo_codigo = (f"AGHU {unidade['codigo_aghu']}" if texto(unidade["codigo_aghu"])
                     else f"código consignado {consignado}")
    if not empenhos_da_unidade(unidade):
        if unidade["tipo_entrada"] == "consignado":
            return {"ok": False, "alerta": True,
                    "mensagem": (f"Consignado sem empenho cadastrado para o {rotulo_codigo} "
                                 f"— ficou pendente de vínculo.")}
        return None
    empenho = empenho_para_unidade(unidade)
    if not empenho:
        alertas.criar(
            modulo_destino=MODULO,
            titulo="Uso sem saldo de empenho",
            mensagem=(f"Foi usada uma unidade do {rotulo_codigo} (AGHU {unidade['codigo_aghu'] or '—'}), mas nenhum "
                      f"empenho ativo tem saldo — nem fora da vigência. O uso ficou pendente de vínculo — cadastre "
                      f"novo empenho e vincule em Consignados."),
            usuario=usuario, ids_unidade=[unidade["id_unidade"]])
        return {"ok": False, "alerta": True,
                "mensagem": (f"SEM SALDO de empenho para o {rotulo_codigo}. "
                            f"Avise a gestão.")}
    ok, mensagem = vincular(unidade["id_unidade"], empenho["id_empenho"], usuario,
                            "Débito automático no registro de uso")
    if not ok:
        return {"ok": False, "alerta": True, "mensagem": mensagem}
    depois = buscar(empenho["id_empenho"])
    return {"ok": True, "alerta": bool(depois and depois["no_limite"]),
            "mensagem": (f"Empenho {empenho['identificacao']}: saldo {depois['saldo']} de "
                         f"{depois['quantidade_total']}"
                         + (" — LIMITE DE SEGURANÇA, pedir mais empenho" if depois["no_limite"] else ""))}


def desfazer_vinculo_da_unidade(id_unidade: str, usuario: str, motivo: str) -> None:
    """Uso estornado/excluído: o saldo volta ao empenho."""
    vinculo = db.consultar_um(
        "SELECT id_vinculo FROM empenho_vinculos WHERE id_unidade = ? AND status = 'ativo'",
        (texto(id_unidade),))
    if vinculo:
        cancelar_vinculo(vinculo["id_vinculo"], usuario, motivo or "Uso desfeito")


def no_limite() -> list[dict]:
    """Empenhos ativos no limite de segurança (ou zerados) — pedir mais empenho."""
    return [e for e in listar(status="ativo") if e["no_limite"]]


# =========================================================
# v17 — IMPORTAÇÃO DE EMPENHOS POR PLANILHA
# =========================================================

# Campo → palavras que precisam estar TODAS no título da coluna (sem acento,
# minúsculo). A ordem importa: o primeiro que casar leva a coluna.
_COLUNAS = [
    ("numero_registro", [["registro"]]),
    ("numero_pregao", [["pregao"]]),
    ("numero_processo", [["processo"]]),
    ("numero", [["empenho"]]),
    ("vigencia_inicio", [["inicio"]]),
    ("vigencia_fim", [["fim"], ["termino"], ["final"]]),
    ("codigos_consignado", [["consignado"]]),
    ("codigos_aghu", [["aghu"]]),
    ("quantidade_total", [["quant"], ["qtd"], ["qtde"]]),
    ("valor_unitario", [["valor"], ["preco"]]),
    ("limite_seguranca", [["limite"]]),
    ("fornecedor", [["fornecedor"]]),
    ("material", [["material"], ["descricao"]]),
]
OBRIGATORIAS = {"fornecedor": "Fornecedor", "codigos_consignado": "Código consignado",
                "quantidade_total": "Quantidade licitada", "valor_unitario": "Valor unitário"}


def _data_planilha(valor: str) -> str:
    """Data como vem do Excel: número de série (46000), 2026-01-31 ou 31/01/2026."""
    import datetime
    import re
    valor = texto(valor)
    if not valor:
        return ""
    if re.fullmatch(r"\d{4,5}(\.0+)?", valor):
        base = datetime.date(1899, 12, 30)
        return (base + datetime.timedelta(days=int(float(valor)))).isoformat()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", valor):
        return valor[:10]
    return valor  # dd/mm/aaaa — `cadastrar` converte e valida


def _mapear_colunas(cabecalho: list[str]) -> dict[str, int]:
    from .materiais import _cabecalho
    mapa: dict[str, int] = {}
    for indice, bruto in enumerate(cabecalho):
        titulo = _cabecalho(bruto)
        if not titulo:
            continue
        for campo, alternativas in _COLUNAS:
            if campo in mapa:
                continue
            if any(all(p in titulo for p in palavras) for palavras in alternativas):
                mapa[campo] = indice
                break
    return mapa


def importar_planilha(conteudo: bytes, nome_arquivo: str, usuario: str) -> tuple[bool, str, dict]:
    """Cadastra um empenho por linha. Linhas com erro são listadas e puladas;
    linhas iguais a um empenho ativo já cadastrado são ignoradas (não duplica)."""
    from .materiais import PlanilhaInvalida, _codigo, _linhas_csv, _linhas_xlsx, _valor

    try:
        linhas = (_linhas_csv(conteudo) if texto(nome_arquivo).lower().endswith(".csv")
                  else _linhas_xlsx(conteudo))
    except PlanilhaInvalida as erro:
        return False, str(erro), {}
    # O cabeçalho é a primeira linha (entre as 10 primeiras) que tenha as colunas obrigatórias.
    inicio, mapa = None, {}
    for i, linha in enumerate(linhas[:10]):
        tentativa = _mapear_colunas(linha)
        if all(c in tentativa for c in OBRIGATORIAS):
            inicio, mapa = i, tentativa
            break
    if inicio is None:
        return False, ("Não encontrei o cabeçalho. A planilha precisa ter as colunas: "
                       + ", ".join(OBRIGATORIAS.values()) + "."), {}

    resultado = {"criados": 0, "repetidos": 0, "erros": []}
    for numero_linha, linha in enumerate(linhas[inicio + 1:], start=inicio + 2):
        celula = lambda campo: texto(linha[mapa[campo]]) if campo in mapa and mapa[campo] < len(linha) else ""
        if not any(texto(c) for c in linha):
            continue
        valor = _valor(celula("valor_unitario"))
        quantidade = _valor(celula("quantidade_total"))
        dados = {
            "fornecedor": celula("fornecedor"),
            "codigos_consignado": ", ".join(_codigo(c) for c in celula("codigos_consignado").replace(";", ",").split(",") if c.strip()),
            "codigos_aghu": ", ".join(_codigo(c) for c in celula("codigos_aghu").replace(";", ",").split(",") if c.strip()),
            "quantidade_total": str(int(quantidade)) if quantidade else "",
            "valor_unitario": f"{valor:.2f}".replace(".", ",") if valor else "",
            "vigencia_inicio": _data_planilha(celula("vigencia_inicio")),
            "vigencia_fim": _data_planilha(celula("vigencia_fim")),
            "numero_processo": _codigo(celula("numero_processo")),
            "numero_pregao": _codigo(celula("numero_pregao")),
            "numero_registro": _codigo(celula("numero_registro")),
            "numero": _codigo(celula("numero")),
            "material": celula("material"),
            "limite_seguranca": _codigo(celula("limite_seguranca")),
            "observacao": f"Importado da planilha {texto(nome_arquivo)}",
        }
        faltando = [rotulo for campo, rotulo in OBRIGATORIAS.items() if not dados[campo]]
        if faltando:
            resultado["erros"].append({"linha": numero_linha, "mensagem": "Falta: " + ", ".join(faltando)})
            continue
        ok_pares, pares_lin = __import__(__package__ + ".consignado_aghu", fromlist=["x"]).resolver_pares(_pares(dados))
        if not ok_pares:
            resultado["erros"].append({"linha": numero_linha, "mensagem": pares_lin})
            continue
        codigos = sorted({a for _, a, _ in pares_lin})
        repetido = db.escalar(
            """SELECT COUNT(*) FROM empenhos e WHERE e.status = 'ativo' AND e.fornecedor = ?
                 AND COALESCE(e.numero, '') = ? AND COALESCE(e.numero_processo, '') = ?
                 AND COALESCE(e.numero_pregao, '') = ? AND COALESCE(e.numero_registro, '') = ?
                 AND e.quantidade_total = ?
                 AND (SELECT GROUP_CONCAT(codigo_aghu) FROM (SELECT codigo_aghu FROM empenho_aghu x
                        WHERE x.id_empenho = e.id_empenho ORDER BY codigo_aghu)) = ?""",
            (dados["fornecedor"], dados["numero"], dados["numero_processo"], dados["numero_pregao"],
             dados["numero_registro"], inteiro(dados["quantidade_total"], 0), ",".join(sorted(codigos))))
        if repetido:
            resultado["repetidos"] += 1
            continue
        ok, retorno = cadastrar(dados, usuario)
        if ok:
            resultado["criados"] += 1
        else:
            resultado["erros"].append({"linha": numero_linha, "mensagem": retorno})

    mensagem = f"{resultado['criados']} empenho(s) cadastrado(s) pela planilha."
    if resultado["repetidos"]:
        mensagem += f" {resultado['repetidos']} já existiam."
    if resultado["erros"]:
        mensagem += f" {len(resultado['erros'])} linha(s) com problema — veja abaixo."
    return True, mensagem, resultado
