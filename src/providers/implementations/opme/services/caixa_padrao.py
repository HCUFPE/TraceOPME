"""v18.59 — caixa padrão: medicamento e material hospitalar na mesma RM.

Camila (30/11/2026): "algo à parte para a farmácia. é usar o mesmo robô de RM
de OPME para medicamento e material hospitalar (...) a ideia é disponibilizar a
lista desses materiais e a farmácia colocar a quantidade que cada material foi
utilizado. e seguir o robô da requisição de material. nesse caso não se
preocupa com o lote escolhido. pode ser qualquer um. o importante é a
quantidade. e é criado uma requisição de material que inclua tanto medicamento
quanto produtos hospitalares."

O QUE ISTO NÃO É: não é rastreabilidade. Aqui não existe unidade, etiqueta nem
lote — ninguém bipa nada. É a lista em papel do Núcleo Integrado de Dispensação
Imagem virando tela, com a quantidade utilizada por paciente, e daí para a RM
do AGHU pelo robô que já existe.

AS TRÊS DECISÕES DA CAMILA (30/11/2026):
  * uma RM só, com material e medicação juntos — inclusive os controlados;
  * a lista é editável por ela na tela, não fixa no programa;
  * o paciente é escolhido entre os atendimentos do dia.

O LOTE: o robô recebe `lote_livre` e marca qualquer lote com saldo no AGHU,
preferindo o que vence primeiro. Não é descuido — é o que ela pediu: estes
materiais não são rastreados por peça, então amarrar a RM a um lote específico
só daria trabalho e erro.
"""
from __future__ import annotations

import uuid

from .. import db, log
from ..utils import texto

GRUPOS = ("Material", "Medicamento")


# ------------------------------------------------------------------ cadastro
def _novo_id(prefixo: str) -> str:
    return f"{prefixo}{uuid.uuid4().hex[:12]}"


def carga_inicial(usuario: str = "sistema") -> int:
    """Sobe as duas listas transcritas dos formulários — só se ainda não existem.

    Roda na abertura do banco. Nunca sobrescreve: a partir da primeira carga a
    lista é da Camila, e o que ela editar fica como está, versão após versão.
    """
    from ..dados.caixas_padrao import CAIXAS
    criadas = 0
    for n, (nome, itens) in enumerate(CAIXAS.items()):
        if db.escalar("SELECT 1 FROM caixas_padrao WHERE nome = ?", (nome,)):
            continue
        id_caixa = _novo_id("cxp_")
        db.executar("""INSERT INTO caixas_padrao (id_caixa, nome, unidade, ativa, ordem, criado_em, criado_por)
                       VALUES (?, ?, '', 1, ?, ?, ?)""",
                    (id_caixa, nome, n, db.agora(), usuario))
        for ordem, (codigo, descricao, cota, grupo, controlado, secao) in enumerate(itens):
            db.executar(
                """INSERT INTO caixa_padrao_itens
                       (id_item, id_caixa, codigo_aghu, descricao, cota, grupo, controlado, ordem, ativo, secao)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1, ?)""",
                (_novo_id("cpi_"), id_caixa, texto(codigo), texto(descricao), int(cota),
                 grupo if grupo in GRUPOS else "Material", 1 if controlado else 0, ordem,
                 texto(secao)))
        criadas += 1
        log.info(f"caixa padrão “{nome}” criada com {len(itens)} itens (carga inicial)", usuario)
    return criadas


def caixas(incluir_inativas: bool = False) -> list[dict]:
    onde = "" if incluir_inativas else " WHERE ativa = 1"
    return db.consultar(
        f"""SELECT c.*, (SELECT COUNT(*) FROM caixa_padrao_itens i
                          WHERE i.id_caixa = c.id_caixa AND i.ativo = 1) AS total_itens
            FROM caixas_padrao c{onde} ORDER BY c.ordem, c.nome""")


def caixa(id_caixa: str) -> dict | None:
    return db.consultar_um("SELECT * FROM caixas_padrao WHERE id_caixa = ?", (texto(id_caixa),))


def itens(id_caixa: str, incluir_inativos: bool = False) -> list[dict]:
    onde = "" if incluir_inativos else " AND ativo = 1"
    return db.consultar(
        f"""SELECT * FROM caixa_padrao_itens WHERE id_caixa = ?{onde}
            ORDER BY ordem, descricao""", (texto(id_caixa),))


def salvar_caixa(id_caixa: str, nome: str, usuario: str, ativa: bool = True) -> tuple[bool, str]:
    nome = texto(nome).strip()
    if not nome:
        return False, "Dê um nome à caixa padrão."
    gemea = db.escalar("SELECT id_caixa FROM caixas_padrao WHERE nome = ? AND id_caixa <> ?",
                       (nome, texto(id_caixa)))
    if gemea:
        return False, f"Já existe uma caixa padrão chamada “{nome}”."
    if texto(id_caixa) and caixa(id_caixa):
        db.executar("UPDATE caixas_padrao SET nome = ?, ativa = ? WHERE id_caixa = ?",
                    (nome, 1 if ativa else 0, texto(id_caixa)))
        log.info(f"caixa padrão “{nome}” alterada", usuario)
        return True, f"Caixa padrão “{nome}” salva."
    ordem = db.escalar("SELECT COALESCE(MAX(ordem), -1) + 1 FROM caixas_padrao") or 0
    db.executar("""INSERT INTO caixas_padrao (id_caixa, nome, unidade, ativa, ordem, criado_em, criado_por)
                   VALUES (?, ?, '', ?, ?, ?, ?)""",
                (_novo_id("cxp_"), nome, 1 if ativa else 0, ordem, db.agora(), usuario))
    log.info(f"caixa padrão “{nome}” criada", usuario)
    return True, f"Caixa padrão “{nome}” criada. Agora inclua os itens."


def salvar_item(id_caixa: str, dados: dict, usuario: str) -> tuple[bool, str]:
    """Inclui ou altera um item da lista. `id_item` vazio = item novo."""
    if not caixa(id_caixa):
        return False, "Caixa padrão não encontrada."
    codigo = texto(dados.get("codigo_aghu")).strip()
    descricao = texto(dados.get("descricao")).strip()
    if not codigo.isdigit():
        return False, "O código do AGHU é só número."
    if not descricao:
        return False, "Escreva a descrição do item."
    try:
        cota = max(0, int(texto(dados.get("cota")) or 0))
    except ValueError:
        return False, "A cota tem que ser um número inteiro."
    grupo = texto(dados.get("grupo")) if texto(dados.get("grupo")) in GRUPOS else "Material"
    controlado = 1 if texto(dados.get("controlado")) in ("1", "on", "sim", "true") else 0
    id_item = texto(dados.get("id_item"))
    if id_item:
        atual = db.consultar_um(
            "SELECT * FROM caixa_padrao_itens WHERE id_item = ? AND id_caixa = ?", (id_item, id_caixa))
        if not atual:
            return False, "Item não encontrado nesta caixa."
        db.executar("""UPDATE caixa_padrao_itens SET codigo_aghu = ?, descricao = ?, cota = ?,
                       grupo = ?, controlado = ? WHERE id_item = ?""",
                    (codigo, descricao, cota, grupo, controlado, id_item))
        log.info(f"item {codigo} da caixa padrão alterado", usuario)
        return True, f"{descricao} salvo."
    gemeo = db.escalar(
        "SELECT id_item FROM caixa_padrao_itens WHERE id_caixa = ? AND codigo_aghu = ? AND ativo = 1",
        (id_caixa, codigo))
    if gemeo:
        return False, f"O código {codigo} já está nesta caixa."
    ordem = db.escalar("SELECT COALESCE(MAX(ordem), -1) + 1 FROM caixa_padrao_itens WHERE id_caixa = ?",
                       (id_caixa,)) or 0
    db.executar("""INSERT INTO caixa_padrao_itens
                       (id_item, id_caixa, codigo_aghu, descricao, cota, grupo, controlado, ordem, ativo)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, 1)""",
                (_novo_id("cpi_"), id_caixa, codigo, descricao, cota, grupo, controlado, ordem))
    log.info(f"item {codigo} incluído na caixa padrão", usuario)
    return True, f"{descricao} incluído."


def excluir_item(id_item: str, usuario: str) -> tuple[bool, str]:
    """Tira o item da lista sem apagar o que já foi lançado com ele.

    O item sai das telas (ativo = 0), mas as quantidades já registradas em
    pacientes anteriores continuam de pé — senão uma RM antiga perderia linhas.
    """
    item = db.consultar_um("SELECT * FROM caixa_padrao_itens WHERE id_item = ?", (texto(id_item),))
    if not item:
        return False, "Item não encontrado."
    db.executar("UPDATE caixa_padrao_itens SET ativo = 0 WHERE id_item = ?", (texto(id_item),))
    log.info(f"item {item['codigo_aghu']} retirado da caixa padrão", usuario)
    return True, f"{item['descricao']} retirado da lista."


# ------------------------------------------------- o que foi usado no paciente
def consumo(id_atendimento: str) -> dict[str, int]:
    return {l["id_item"]: int(l["quantidade"]) for l in db.consultar(
        "SELECT id_item, quantidade FROM caixa_padrao_consumo WHERE id_atendimento = ?",
        (texto(id_atendimento),))}


def salvar_consumo(id_atendimento: str, quantidades: dict, usuario: str) -> tuple[bool, str]:
    """Grava a quantidade utilizada de cada item. Zero apaga a linha.

    `quantidades` é {id_item: quantidade} — só os itens que vieram no
    formulário são tocados, para a tela de uma caixa não zerar a outra.
    """
    if not texto(id_atendimento):
        return False, "Escolha o paciente."
    if ja_lancada(id_atendimento):
        return False, ("A RM da caixa padrão deste paciente já foi lançada no AGHU. "
                       "Desfaça o lançamento antes de mudar as quantidades.")
    validos = {l["id_item"] for l in db.consultar("SELECT id_item FROM caixa_padrao_itens")}
    gravados = apagados = 0
    for id_item, valor in (quantidades or {}).items():
        if id_item not in validos:
            continue
        bruto = texto(valor).strip().replace(",", ".")
        try:
            qtd = int(float(bruto)) if bruto else 0
        except ValueError:
            return False, f"Quantidade inválida: “{texto(valor)}”. Use só número."
        if qtd < 0:
            return False, "Quantidade não pode ser negativa."
        if qtd:
            db.executar("""INSERT INTO caixa_padrao_consumo
                               (id_atendimento, id_item, quantidade, atualizado_em, atualizado_por)
                           VALUES (?, ?, ?, ?, ?)
                           ON CONFLICT(id_atendimento, id_item) DO UPDATE SET
                               quantidade = excluded.quantidade,
                               atualizado_em = excluded.atualizado_em,
                               atualizado_por = excluded.atualizado_por""",
                        (texto(id_atendimento), id_item, qtd, db.agora(), usuario))
            gravados += 1
        else:
            apagados += db.executar(
                "DELETE FROM caixa_padrao_consumo WHERE id_atendimento = ? AND id_item = ?",
                (texto(id_atendimento), id_item)) or 0
    log.info(f"caixa padrão do atendimento {id_atendimento}: {gravados} item(ns) com quantidade", usuario)
    if not gravados:
        return True, "Nenhum item com quantidade — nada a lançar nesta RM."
    return True, f"{gravados} item(ns) salvo(s)."


def ja_lancada(id_atendimento: str) -> bool:
    return texto(db.escalar("SELECT aghu_caixa_status FROM atendimentos WHERE id_atendimento = ?",
                            (texto(id_atendimento),))) == "lancada"


def linhas_do_atendimento(id_atendimento: str) -> list[dict]:
    """Os itens com quantidade, com a caixa de onde vieram. Inclui item retirado."""
    return db.consultar(
        """SELECT c.quantidade, i.id_item, i.codigo_aghu, i.descricao, i.grupo, i.controlado,
                  i.ativo, cx.nome AS caixa
           FROM caixa_padrao_consumo c
           JOIN caixa_padrao_itens i ON i.id_item = c.id_item
           JOIN caixas_padrao cx     ON cx.id_caixa = i.id_caixa
           WHERE c.id_atendimento = ?
           ORDER BY cx.ordem, i.ordem""", (texto(id_atendimento),))


def itens_para_rm(id_atendimento: str, grupo: str = "") -> list[dict]:
    """O que vai para o robô: uma linha por código do AGHU, com a quantidade.

    O mesmo código aparece nas duas listas (ÁGUA DESTILADA 88, HEPARINA 3464,
    LIDOCAÍNA 1707) — na RM ele é UM item só, com a soma das quantidades, senão
    o AGHU recusaria a linha repetida.

    `lote_livre` diz ao robô para marcar qualquer lote com saldo, o que vence
    primeiro: estes materiais não são rastreados por peça.

    v18.67: `grupo` separa a RM de medicamento da RM de material hospitalar. Os
    medicamentos da caixa vascular entram na mesma RM dos da caixa de anestesia
    (Camila, 08/12/2026), e é aí que a soma por código acima faz diferença.
    """
    por_codigo: dict[str, dict] = {}
    for l in linhas_do_atendimento(id_atendimento):
        if grupo and texto(l.get("grupo")) != grupo:
            continue
        it = por_codigo.setdefault(l["codigo_aghu"], {
            "codigo": l["codigo_aghu"], "descricao": l["descricao"], "quantidade": 0,
            "lote_livre": True, "lotes": []})
        it["quantidade"] += int(l["quantidade"])
    for it in por_codigo.values():
        it["lotes"] = [{"lote": "", "validade": "", "quantidade": it["quantidade"]}]
    return list(por_codigo.values())


def resumo(id_atendimento: str) -> dict:
    linhas = linhas_do_atendimento(id_atendimento)
    return {
        "linhas": linhas,
        "itens": len(linhas),
        "unidades": sum(int(l["quantidade"]) for l in linhas),
        "controlados": [l for l in linhas if l["controlado"]],
        "para_rm": itens_para_rm(id_atendimento),
    }


def fila_do_dia(agenda: list[dict]) -> list[dict]:
    """v18.64 — os pacientes do dia que já têm quantidade e ainda não foram ao AGHU.

    Camila (03/12/2026): "poderia ter uma opção para adicionar todos ou mais de
    um paciente ao mesmo tempo". A caixa padrão é digitada paciente a paciente
    (é a quantidade utilizada em cada um), mas o LANÇAMENTO pode ir em fila:
    ela digita a manhã inteira e manda tudo de uma vez.

    Uma consulta só para toda a agenda — não uma por paciente.
    """
    ids = [texto(a["id_atendimento"]) for a in (agenda or [])
           if texto(a.get("aghu_caixa_status")) != "lancada"]
    if not ids:
        return []
    marcas = {}
    for l in db.consultar(
            f"""SELECT id_atendimento, COUNT(*) AS itens, SUM(quantidade) AS unidades
                FROM caixa_padrao_consumo
                WHERE quantidade > 0 AND id_atendimento IN ({','.join('?' * len(ids))})
                GROUP BY id_atendimento""", tuple(ids)):
        marcas[texto(l["id_atendimento"])] = l
    fila = []
    for a in agenda or []:
        m = marcas.get(texto(a["id_atendimento"]))
        if not m:
            continue
        fila.append({"id_atendimento": texto(a["id_atendimento"]),
                     "prontuario": texto(a.get("prontuario")),
                     "paciente": texto(a.get("paciente")),
                     "sala": texto(a.get("sala")),
                     "status": texto(a.get("aghu_caixa_status")),
                     "itens": int(m["itens"] or 0),
                     "unidades": int(m["unidades"] or 0)})
    return fila


def tela(id_atendimento: str, id_caixa: str = "") -> dict:
    """As caixas com seus itens e a quantidade já lançada naquele paciente."""
    lista = caixas()
    escolhida = texto(id_caixa) or (lista[0]["id_caixa"] if lista else "")
    usados = consumo(id_atendimento) if texto(id_atendimento) else {}
    blocos = []
    for c in lista:
        if escolhida and c["id_caixa"] != escolhida:
            continue
        linhas = [dict(i, quantidade=usados.get(i["id_item"], 0)) for i in itens(c["id_caixa"])]
        blocos.append({"caixa": c, "itens": linhas,
                       "com_quantidade": sum(1 for i in linhas if i["quantidade"])})
    return {"caixas": lista, "id_caixa": escolhida, "blocos": blocos,
            "resumo": resumo(id_atendimento) if texto(id_atendimento) else None}
