"""v18.14 — dispensação de OPME para OUTROS PROCEDIMENTOS.

A farmácia e o almoxarifado às vezes entregam OPME para um procedimento que não
passa pelo fluxo de sala/paciente deste sistema: outro setor, ambulatório, um
serviço que registra o uso no próprio prontuário/AGHU. O que o TraceOPME precisa
garantir é o que ele garante em qualquer saída: o item **sai do estoque** na hora,
com registro de quem retirou, para onde foi e por quê.

O acompanhamento do uso item a item não é feito aqui (é isso que diferencia esta
saída da dispensação para a sala). O que fica é a trilha: o evento `saida_outros`
(ou `saida_outros_almox`) com o motivo/destino, o responsável e a observação.

A bipagem em si é a genérica (`fluxo.bipar` com a operação `saida_outros` na
farmácia e `saida_outros_almox` no almoxarifado). Este módulo é a leitura: a tela
"Saídas para outros procedimentos", com filtro de período e totais por destino.
"""

from .. import db
from ..config import rotulo_farmacia
from ..domain import SAIDA_OUTROS
from ..utils import data_br, hoje_iso, texto

# Destinos sugeridos (a pessoa pode digitar outro — o campo é livre).
DESTINOS = (
    "Ambulatório",
    "Centro cirúrgico — outro procedimento",
    "Hemodinâmica — outro procedimento",
    "UTI",
    "Pronto atendimento / emergência",
    "Internação / enfermaria",
    "Outra unidade do hospital",
    "Outro hospital / serviço externo",
    "Ensino e pesquisa",
)

OPERACOES = ("saida_outros", "saida_outros_almox")


def listar(de: str = "", ate: str = "", destino: str = "", origem: str = "") -> list[dict]:
    """Saídas para outros procedimentos no período (uma linha por item).

    `origem`: "farmacia" ou "almoxarifado" (de onde o material saiu); vazio = as duas.
    `destino`: filtra pelo texto do destino/motivo.
    """
    onde = ["e.tipo IN ('saida_outros','saida_outros_almox')"]
    params: list = []
    if de:
        onde.append("DATE(e.data_evento) >= DATE(?)")
        params.append(de)
    if ate:
        onde.append("DATE(e.data_evento) <= DATE(?)")
        params.append(ate)
    if origem == "farmacia":
        onde.append("e.tipo = 'saida_outros'")
    elif origem == "almoxarifado":
        onde.append("e.tipo = 'saida_outros_almox'")
    if texto(destino):
        onde.append("UPPER(COALESCE(e.motivo,'')) LIKE ?")
        params.append(f"%{texto(destino).upper()}%")
    linhas = db.consultar(
        f"""SELECT e.data_evento, e.usuario, e.motivo, e.observacao, e.tipo,
                   u.id_unidade, u.xProd, u.descritivo_hospital, u.codigo_aghu, u.nLote, u.dVal,
                   u.fornecedor, u.farmacia, u.status
            FROM eventos e
            JOIN unidades u ON u.id_unidade = e.id_unidade
            WHERE {' AND '.join(onde)}
            ORDER BY e.data_evento DESC, e.id_evento DESC""", tuple(params))
    for l in linhas:
        l["origem"] = "Almoxarifado" if l["tipo"] == "saida_outros_almox" else (
            rotulo_farmacia(l["farmacia"]) if texto(l.get("farmacia")) else "Farmácia")
        l["destino"] = texto(l.get("motivo")) or "—"
        l["data_br"] = data_br(texto(l["data_evento"])[:10]) or texto(l["data_evento"])[:10]
        l["hora"] = texto(l["data_evento"])[11:16]
        l["validade_br"] = data_br(l.get("dVal")) or "—"
        l["material"] = texto(l.get("descritivo_hospital")) or texto(l.get("xProd"))
        # Saída desfeita depois (correção do almoxarifado): o item voltou ao estoque.
        l["desfeita"] = l["status"] != SAIDA_OUTROS
    return linhas


def resumo(linhas: list[dict]) -> list[dict]:
    """Totais por destino, do maior para o menor (a tela mostra acima da lista)."""
    por: dict[str, dict] = {}
    for l in linhas:
        if l["desfeita"]:
            continue
        alvo = por.setdefault(l["destino"], {"destino": l["destino"], "itens": 0, "materiais": set()})
        alvo["itens"] += 1
        alvo["materiais"].add(texto(l.get("codigo_aghu")) or l["material"])
    saida = [{"destino": v["destino"], "itens": v["itens"], "materiais": len(v["materiais"])}
             for v in por.values()]
    return sorted(saida, key=lambda r: (-r["itens"], r["destino"]))


def desfazer(id_unidade: str, usuario: str, motivo: str) -> tuple[bool, str]:
    """Bipou por engano: o item volta para o estoque de onde saiu.

    Volta para a farmácia dona do item; sem farmácia, para o almoxarifado — a
    mesma regra de qualquer retorno (`domain.estoque_de_volta`).
    """
    from ..domain import estoque_de_volta
    motivo = texto(motivo)
    if len(motivo) < 5:
        return False, "Informe o motivo para desfazer a saída."
    u = db.consultar_um(
        "SELECT id_unidade, status, farmacia, xProd, descritivo_hospital, nLote FROM unidades "
        "WHERE id_unidade = ?", (texto(id_unidade),))
    if not u:
        return False, "Item não encontrado."
    if u["status"] != SAIDA_OUTROS:
        return False, "Este item não está como saída para outro procedimento."
    destino = estoque_de_volta(u.get("farmacia"))
    with db.transacao() as conn:
        conn.execute("UPDATE unidades SET status = ?, atualizado_em = ?, atualizado_por = ? "
                     "WHERE id_unidade = ? AND status = ?",
                     (destino, db.agora(), usuario, u["id_unidade"], SAIDA_OUTROS))
        db.registrar_evento(conn, tipo="saida_outros_desfeita", id_unidade=u["id_unidade"],
                            status_anterior=SAIDA_OUTROS, status_novo=destino,
                            usuario=usuario, motivo=motivo)
    onde = "estoque da farmácia" if destino != "em_estoque_recebimento" else "estoque do almoxarifado"
    nome = texto(u.get("descritivo_hospital")) or texto(u.get("xProd"))
    return True, f"Saída desfeita: {nome} (lote {u.get('nLote') or '—'}) voltou para o {onde}."


def periodo_padrao(de: str = "", ate: str = "") -> tuple[str, str]:
    from datetime import date, timedelta
    if not de and not ate:
        return (date.today() - timedelta(days=30)).isoformat(), hoje_iso()
    return de, ate


# ---------------------------------------------------------------------------
# v18.44 — A DISPENSA como um conjunto
#
# Camila (24/11/2026): "na aba de dispensar para outros procedimentos no
# almoxarifado e farmácia, ter um botão de 'finalizar dispensa' e também ter a
# opção de reabrir ou cancelar aquela dispensa. Além disso ter a opção de
# imprimir a dispensa."
#
# Até aqui cada bipe era um evento solto: saía do estoque e pronto. Agora os
# bipes de uma mesma entrega ficam numa DISPENSA, com destino, responsável e
# itens — que se finaliza, reabre, cancela e imprime, como a remessa e a
# solicitação. O que NÃO muda: o item sai do estoque no bipe, não na
# finalização. Finalizar é fechar a conferência e liberar a folha; segurar a
# saída até o fim seria mudar a regra do estoque, que ninguém pediu.
# ---------------------------------------------------------------------------

ABERTA, FINALIZADA, CANCELADA = "aberta", "finalizada", "cancelada"


def _origem(origem: str) -> str:
    return "almoxarifado" if texto(origem).lower().startswith("almox") else "farmacia"


def aberta_de(usuario: str, origem: str, farmacia: str = "") -> dict | None:
    """A dispensa aberta desta pessoa neste estoque, se houver."""
    return db.consultar_um(
        """SELECT * FROM dispensas_avulsas
           WHERE status = ? AND aberta_por = ? AND origem = ?
             AND COALESCE(farmacia,'') = COALESCE(?,'')
           ORDER BY aberta_em DESC LIMIT 1""",
        (ABERTA, texto(usuario), _origem(origem), texto(farmacia)))


def registrar_item(id_unidade: str, usuario: str, origem: str, farmacia: str = "",
                   destino: str = "", observacao: str = "") -> str:
    """Põe a unidade recém-bipada na dispensa aberta (abrindo uma, se precisar).

    Chamada depois do bipe dar certo. Nunca derruba a bipagem: se algo der
    errado aqui, o item já saiu do estoque e o evento já está na auditoria.
    """
    from ..utils import gerar_id
    try:
        atual = aberta_de(usuario, origem, farmacia)
        agora = db.agora()
        with db.transacao() as conn:
            if atual:
                id_dispensa = atual["id_dispensa"]
                # o destino da tela manda: a pessoa pode ter corrigido no meio
                if texto(destino) and texto(destino) != texto(atual["destino"]):
                    conn.execute("UPDATE dispensas_avulsas SET destino = ? WHERE id_dispensa = ?",
                                 (texto(destino), id_dispensa))
                if texto(observacao):
                    conn.execute("UPDATE dispensas_avulsas SET observacao = ? WHERE id_dispensa = ?",
                                 (texto(observacao), id_dispensa))
            else:
                id_dispensa = gerar_id("DIS")
                conn.execute(
                    """INSERT INTO dispensas_avulsas (id_dispensa, origem, farmacia, destino,
                                                      observacao, status, aberta_por, aberta_em)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (id_dispensa, _origem(origem), texto(farmacia), texto(destino),
                     texto(observacao), ABERTA, texto(usuario), agora))
            conn.execute(
                """INSERT OR IGNORE INTO dispensa_avulsa_itens
                       (id_dispensa, id_unidade, bipado_por, bipado_em, retirado_em)
                   VALUES (?,?,?,?,?)""",
                (id_dispensa, texto(id_unidade), texto(usuario), agora, agora))
        return id_dispensa
    except Exception:
        return ""


def itens(id_dispensa: str) -> list[dict]:
    linhas = db.consultar(
        """SELECT i.id_item, i.id_unidade, i.bipado_em, i.bipado_por,
                  u.xProd, u.descritivo_hospital, u.codigo_aghu, u.nLote, u.dVal,
                  u.numero_serie, u.fornecedor, u.status
           FROM dispensa_avulsa_itens i
           JOIN unidades u ON u.id_unidade = i.id_unidade
           WHERE i.id_dispensa = ?
           ORDER BY i.id_item""", (texto(id_dispensa),))
    for l in linhas:
        l["material"] = texto(l.get("descritivo_hospital")) or texto(l.get("xProd"))
        l["validade_br"] = data_br(l.get("dVal"))
        l["voltou"] = l["status"] != SAIDA_OUTROS
    return linhas


def situacao(id_dispensa: str) -> dict | None:
    """Cabeçalho + itens + contagens, para a tela e para a impressão."""
    d = db.consultar_um("SELECT * FROM dispensas_avulsas WHERE id_dispensa = ?",
                        (texto(id_dispensa),))
    if not d:
        return None
    d = dict(d)
    d["itens"] = itens(id_dispensa)
    d["qtd_itens"] = len(d["itens"])
    d["qtd_devolvidos"] = len([i for i in d["itens"] if i["voltou"]])
    d["origem_rotulo"] = ("Almoxarifado" if d["origem"] == "almoxarifado"
                          else (rotulo_farmacia(d["farmacia"]) if texto(d.get("farmacia")) else "Farmácia"))
    d["pode_finalizar"] = d["status"] == ABERTA and d["qtd_itens"] > 0
    d["pode_reabrir"] = d["status"] == FINALIZADA
    d["pode_cancelar"] = d["status"] in (ABERTA, FINALIZADA)
    # v18.47: tirar um material da dispensa enquanto ela não está cancelada.
    d["pode_retirar_item"] = d["status"] in (ABERTA, FINALIZADA) and d["qtd_itens"] > 0
    return d


def finalizar(id_dispensa: str, usuario: str) -> tuple[bool, str]:
    d = situacao(id_dispensa)
    if not d:
        return False, "Dispensa não encontrada."
    if d["status"] == CANCELADA:
        return False, "Esta dispensa foi cancelada."
    if d["status"] == FINALIZADA:
        return False, "Esta dispensa já está finalizada."
    if not d["qtd_itens"]:
        return False, "Bipe ao menos um item antes de finalizar."
    if not texto(d["destino"]):
        return False, "Informe o destino (setor/procedimento) antes de finalizar."
    with db.transacao() as conn:
        conn.execute("""UPDATE dispensas_avulsas SET status = ?, finalizada_por = ?, finalizada_em = ?
                        WHERE id_dispensa = ? AND status = ?""",
                     (FINALIZADA, texto(usuario), db.agora(), d["id_dispensa"], ABERTA))
        db.registrar_evento(conn, tipo="dispensa_avulsa_finalizada", usuario=usuario,
                            motivo=texto(d["destino"]),
                            observacao=(f"Dispensa {d['id_dispensa']} finalizada com "
                                        f"{d['qtd_itens']} item(ns) — destino: {d['destino']}."))
    return True, (f"Dispensa finalizada com {d['qtd_itens']} item(ns). "
                  "Dá para imprimir a folha agora.")


def reabrir(id_dispensa: str, usuario: str, motivo: str = "") -> tuple[bool, str]:
    """Faltou um item: a dispensa volta a receber bipes."""
    d = situacao(id_dispensa)
    if not d:
        return False, "Dispensa não encontrada."
    if d["status"] == CANCELADA:
        return False, "Esta dispensa foi cancelada — abra uma nova."
    if d["status"] == ABERTA:
        return False, "Esta dispensa já está aberta."
    motivo = texto(motivo)
    if len(motivo) < 5:
        return False, "Escreva o motivo da reabertura (ex.: faltou bipar um item)."
    outra = aberta_de(usuario, d["origem"], d["farmacia"])
    if outra:
        return False, (f"Você já tem a dispensa {outra['id_dispensa']} aberta neste estoque. "
                       "Finalize ou cancele aquela antes de reabrir esta.")
    with db.transacao() as conn:
        conn.execute("""UPDATE dispensas_avulsas SET status = ?, finalizada_por = NULL,
                               finalizada_em = NULL
                        WHERE id_dispensa = ? AND status = ?""",
                     (ABERTA, d["id_dispensa"], FINALIZADA))
        db.registrar_evento(conn, tipo="dispensa_avulsa_reaberta", usuario=usuario, motivo=motivo,
                            observacao=(f"Dispensa {d['id_dispensa']} reaberta "
                                        f"(estava finalizada em {data_br(d['finalizada_em'])})."))
    return True, "Dispensa reaberta. Pode bipar os itens que faltaram."


def cancelar(id_dispensa: str, usuario: str, motivo: str = "") -> tuple[bool, str]:
    """Cancela a dispensa e devolve ao estoque tudo o que ainda está fora.

    Item que já voltou por outro caminho (a saída desfeita uma a uma) fica como
    está — não se mexe duas vezes no mesmo material.
    """
    from ..domain import estoque_de_volta
    d = situacao(id_dispensa)
    if not d:
        return False, "Dispensa não encontrada."
    if d["status"] == CANCELADA:
        return False, "Esta dispensa já está cancelada."
    motivo = texto(motivo)
    if len(motivo) < 5:
        return False, "Escreva o motivo do cancelamento."
    voltaram = 0
    with db.transacao() as conn:
        for item in d["itens"]:
            if item["voltou"]:
                continue
            u = db.consultar_um("SELECT farmacia FROM unidades WHERE id_unidade = ?",
                                (item["id_unidade"],))
            destino = estoque_de_volta((u or {}).get("farmacia"))
            mexeu = conn.execute(
                "UPDATE unidades SET status = ?, atualizado_em = ?, atualizado_por = ? "
                "WHERE id_unidade = ? AND status = ?",
                (destino, db.agora(), texto(usuario), item["id_unidade"], SAIDA_OUTROS)).rowcount
            if mexeu:
                voltaram += 1
                db.registrar_evento(conn, tipo="saida_outros_desfeita", id_unidade=item["id_unidade"],
                                    status_anterior=SAIDA_OUTROS, status_novo=destino,
                                    usuario=usuario, motivo=motivo,
                                    observacao=f"Dispensa {d['id_dispensa']} cancelada.")
        conn.execute("""UPDATE dispensas_avulsas SET status = ?, cancelada_por = ?, cancelada_em = ?,
                               motivo_cancelamento = ?
                        WHERE id_dispensa = ?""",
                     (CANCELADA, texto(usuario), db.agora(), motivo, d["id_dispensa"]))
        db.registrar_evento(conn, tipo="dispensa_avulsa_cancelada", usuario=usuario, motivo=motivo,
                            observacao=(f"Dispensa {d['id_dispensa']} cancelada — "
                                        f"{voltaram} item(ns) voltaram ao estoque."))
    if not d["qtd_itens"]:
        return True, "Dispensa cancelada."
    return True, (f"Dispensa cancelada: {voltaram} de {d['qtd_itens']} item(ns) voltaram ao estoque."
                  + (" Os demais já tinham voltado antes." if voltaram < d["qtd_itens"] else ""))


def retirar_item(id_dispensa: str, id_unidade: str, usuario: str,
                 motivo: str = "") -> tuple[bool, str]:
    """v18.47 — tira UM material da dispensa: ele sai da lista e volta ao estoque.

    Camila (25/11/2026): "tem como excluir um material da dispensação para
    outros serviços?" Antes só dava para cancelar a dispensa inteira (ou achar
    o item na tela de saídas e desfazer um por um). Agora o item bipado por
    engano sai dali mesmo, na hora.

    O item SAI da lista da dispensa (não fica riscado): quem bipou errado não
    quer o erro na folha que vai assinada. O evento fica na auditoria, com o
    motivo, que é onde o histórico tem de ficar.
    """
    from ..domain import estoque_de_volta
    d = situacao(id_dispensa)
    if not d:
        return False, "Dispensa não encontrada."
    if d["status"] == CANCELADA:
        return False, "Esta dispensa foi cancelada."
    item = next((i for i in d["itens"] if i["id_unidade"] == texto(id_unidade)), None)
    if not item:
        return False, "Este item não está nesta dispensa."
    motivo = texto(motivo) or "Retirado da dispensa (bipado por engano)."
    voltou = False
    with db.transacao() as conn:
        if not item["voltou"]:
            u = db.consultar_um("SELECT farmacia FROM unidades WHERE id_unidade = ?",
                                (item["id_unidade"],))
            destino = estoque_de_volta((u or {}).get("farmacia"))
            voltou = bool(conn.execute(
                "UPDATE unidades SET status = ?, atualizado_em = ?, atualizado_por = ? "
                "WHERE id_unidade = ? AND status = ?",
                (destino, db.agora(), texto(usuario), item["id_unidade"], SAIDA_OUTROS)).rowcount)
            if voltou:
                db.registrar_evento(conn, tipo="saida_outros_desfeita",
                                    id_unidade=item["id_unidade"],
                                    status_anterior=SAIDA_OUTROS, status_novo=destino,
                                    usuario=usuario, motivo=motivo,
                                    observacao=f"Retirado da dispensa {d['id_dispensa']}.")
        conn.execute("DELETE FROM dispensa_avulsa_itens WHERE id_dispensa = ? AND id_unidade = ?",
                     (d["id_dispensa"], item["id_unidade"]))
        db.registrar_evento(conn, tipo="dispensa_avulsa_item_retirado",
                            id_unidade=item["id_unidade"], usuario=usuario, motivo=motivo,
                            observacao=(f"{item['material']} (lote {item.get('nLote') or '—'}) "
                                        f"saiu da dispensa {d['id_dispensa']}."))
    nome = item["material"] or "Item"
    if voltou:
        return True, f"{nome} saiu da dispensa e voltou para o estoque."
    return True, f"{nome} saiu da dispensa (já tinha voltado ao estoque antes)."


def listar_dispensas(origem: str = "", farmacia: str = "", status: str = "",
                     limite: int = 50, de: str = "", ate: str = "",
                     destino: str = "") -> list[dict]:
    """As últimas dispensas do estoque, para a tela de saídas.

    v18.48: o mesmo filtro da tela (período e destino) vale aqui, para a lista
    de dispensas acompanhar o que está sendo mostrado acima dela.
    """
    onde, params = ["1=1"], []
    if origem:
        onde.append("origem = ?")
        params.append(_origem(origem))
    if texto(farmacia):
        onde.append("COALESCE(farmacia,'') = ?")
        params.append(texto(farmacia))
    if status:
        onde.append("status = ?")
        params.append(status)
    if texto(de):
        onde.append("DATE(d.aberta_em) >= ?")
        params.append(texto(de))
    if texto(ate):
        onde.append("DATE(d.aberta_em) <= ?")
        params.append(texto(ate))
    if texto(destino):
        onde.append("UPPER(COALESCE(d.destino,'')) LIKE ?")
        params.append(f"%{texto(destino).upper()}%")
    linhas = db.consultar(
        f"""SELECT d.*, (SELECT COUNT(*) FROM dispensa_avulsa_itens i
                          WHERE i.id_dispensa = d.id_dispensa) AS qtd_itens
            FROM dispensas_avulsas d
            WHERE {' AND '.join(onde)}
            ORDER BY d.aberta_em DESC LIMIT ?""", tuple(params) + (int(limite),))
    for l in linhas:
        l["origem_rotulo"] = ("Almoxarifado" if l["origem"] == "almoxarifado"
                              else (rotulo_farmacia(l["farmacia"]) if texto(l.get("farmacia")) else "Farmácia"))
    return linhas
