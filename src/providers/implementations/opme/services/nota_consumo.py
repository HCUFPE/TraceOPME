"""v18.6 — Nota de Consumo no AGHU (farmácia).

v18.7: o robô volta a rodar no computador de quem lança (o mesmo robô instalado da NF).
"Lançar no AGHU" gera um código de uso único e o link traceopme-aghu://lancar/… com
k = "consumo"; o robô busca os materiais em /api/robo-aghu/consumo e, no fim, conta
em /api/robo-aghu/retorno se a lista foi gravada.

A farmácia pesquisa os prontuários com uso no dia, vê tudo o que foi bipado para cada
paciente (agrupado por código AGHU) e manda o robô lançar na tela "Materiais Consumidos
Cirurgia" do AGHU. A pessoa abre a cirurgia no AGHU; o robô só preenche material e
quantidade e para antes de gravar (quem grava é a pessoa).

v18.8: o mesmo serviço atende a REQUISIÇÃO DE MATERIAL (RM). Cada documento tem a sua
situação no atendimento (colunas aghu_consumo_* e aghu_rm_*). A RM precisa do LOTE:
o robô recebe, por material, os lotes usados no paciente com a quantidade de cada um.
"""

from __future__ import annotations

import base64
import json
import os
import secrets
from datetime import datetime, timedelta

from .. import db, log
from ..domain import UTILIZADO
from ..utils import data_br, texto

HORAS_TOKEN = 12

ROTULO = {"": "Não lançada", "em_lancamento": "Em lançamento", "lancada": "Lançada no AGHU"}


def prontuarios_com_uso(data: str, unidade: str = "", pendentes: bool = False) -> list[dict]:
    """Atendimentos do dia com material utilizado (bipado no paciente)."""
    cond, params = ["a.data_procedimento = ?"], [texto(data)]
    if texto(unidade):
        cond.append("a.unidade = ?")
        params.append(texto(unidade))
    if pendentes:   # v18.8: falta lançar a nota de consumo OU a RM
        cond.append("(COALESCE(a.aghu_consumo_status, '') <> 'lancada' OR COALESCE(a.aghu_rm_status, '') <> 'lancada')")
    linhas = db.consultar(
        f"""SELECT a.id_atendimento, a.prontuario, a.paciente, a.unidade, a.sala, a.especialidade, a.data_procedimento,
                   a.hora_inicio, a.status, a.uso_finalizado_em, COALESCE(a.aghu_consumo_status, '') AS consumo_status,
                   a.aghu_consumo_lancado_em, a.aghu_consumo_lancado_por, a.aghu_consumo_iniciado_por,
                   COALESCE(a.aghu_rm_status, '') AS rm_status, a.aghu_rm_lancado_em, a.aghu_rm_lancado_por,
                   a.aghu_rm_iniciado_por,
                   -- v18.67: as outras três RMs, para a tela mostrar as quatro
                   COALESCE(a.aghu_consignado_status, '') AS consignado_status,
                   a.aghu_consignado_lancado_em, a.aghu_consignado_lancado_por, a.aghu_consignado_iniciado_por,
                   COALESCE(a.aghu_medicamento_status, '') AS medicamento_status,
                   a.aghu_medicamento_lancado_em, a.aghu_medicamento_lancado_por, a.aghu_medicamento_iniciado_por,
                   COALESCE(a.aghu_caixa_status, '') AS caixa_status,
                   a.aghu_caixa_lancado_em, a.aghu_caixa_lancado_por, a.aghu_caixa_iniciado_por,
                   COUNT(u.id_unidade) AS qtd_itens,
                   COUNT(DISTINCT COALESCE(NULLIF(u.codigo_aghu, ''), u.id_unidade)) AS qtd_materiais,
                   SUM(CASE WHEN COALESCE(u.codigo_aghu, '') = '' THEN 1 ELSE 0 END) AS sem_codigo
            FROM atendimentos a JOIN unidades u ON u.id_atendimento = a.id_atendimento AND u.status = ?
            WHERE {' AND '.join(cond)}
            GROUP BY a.id_atendimento
            ORDER BY a.unidade, a.sala, a.hora_inicio, a.paciente""", (UTILIZADO, *params))
    for l in linhas:
        l["consumo_rotulo"] = ROTULO.get(l["consumo_status"], l["consumo_status"])
        l["rm_rotulo"] = ROTULO.get(l["rm_status"], l["rm_status"])
        # v18.67: uma situação por RM, na ordem em que a farmácia as lança.
        for t in TIPOS_RM:
            l[f"{t}_rotulo"] = ROTULO.get(l.get(f"{t}_status", ""), l.get(f"{t}_status", ""))
        # v18.77: quantos itens cada RM tem de fato. A tela precisa disso para
        # não oferecer uma sequência de quatro quando só uma tem material —
        # a sequência só junta as RMs que têm item (ver iniciar_rms).
        for t in TIPOS_RM:
            l[f"{t}_qtd"] = len(itens_do_documento(l["id_atendimento"], t))
        l["rms"] = [{"tipo": t, "nome": DOCUMENTOS[t]["nome"], "status": l.get(f"{t}_status", ""),
                     "rotulo": l[f"{t}_rotulo"], "qtd": l[f"{t}_qtd"]} for t in TIPOS_RM]
    return linhas


def itens(id_atendimento: str) -> list[dict]:
    """O que foi bipado no paciente, agrupado por código AGHU (com os lotes)."""
    linhas = db.consultar(
        """SELECT COALESCE(u.codigo_aghu, '') AS codigo_aghu,
                  MAX(COALESCE(NULLIF(u.descritivo_hospital, ''), u.xProd)) AS descricao,
                  COUNT(*) AS quantidade,
                  GROUP_CONCAT(DISTINCT COALESCE(NULLIF(u.nLote, ''), '—')) AS lotes,
                  MAX(CASE WHEN u.tipo_entrada = 'consignado' THEN 1 ELSE 0 END) AS consignado,
                  GROUP_CONCAT(u.id_unidade) AS unidades
           FROM unidades u
           WHERE u.id_atendimento = ? AND u.status = ?
           GROUP BY CASE WHEN COALESCE(u.codigo_aghu, '') = '' THEN u.id_unidade ELSE u.codigo_aghu END
           ORDER BY descricao""", (texto(id_atendimento), UTILIZADO))
    for l in linhas:
        l["lotes"] = [x for x in (l["lotes"] or "").split(",") if x]
        l["unidades"] = (l["unidades"] or "").split(",")
    return linhas


def atendimento(id_atendimento: str) -> dict | None:
    return db.consultar_um("SELECT * FROM atendimentos WHERE id_atendimento = ?", (texto(id_atendimento),))


# Os documentos que a farmácia lança no AGHU a partir do que foi usado no paciente.
#
# v18.67 — Camila (08/12/2026): "tem que ser RMs diferentes: uma para OPME, uma
# para consignado, uma para medicamento e uma para material hospitalar."
#
# O AGHU separa a requisição por natureza do material, então o que era uma RM de
# tudo que foi bipado (`rm`) e uma RM da caixa padrão inteira (`caixa`) virou
# quatro. As chaves `rm` e `caixa` ficaram com o sentido mais estreito (OPME e
# material hospitalar) para não perder o que já foi lançado nelas; as duas novas
# têm coluna própria no banco.
DOCUMENTOS = {
    "consumo": {"prefixo": "aghu_consumo_", "nome": "Nota de consumo", "artigo": "a nota de consumo",
                "origem": "bipado"},
    "rm": {"prefixo": "aghu_rm_", "nome": "RM de OPME", "artigo": "a RM de OPME",
           "origem": "bipado", "consignado": False},
    "consignado": {"prefixo": "aghu_consignado_", "nome": "RM de consignado",
                   "artigo": "a RM de consignado", "origem": "bipado", "consignado": True},
    # Caixa padrão: a lista com as quantidades digitadas pela farmácia, que não
    # tem unidade nem lote. Os medicamentos da caixa vascular entram junto com a
    # caixa de anestesia — é uma RM de medicamento só, somando os códigos
    # repetidos (ÁGUA DESTILADA 88, HEPARINA 3464, LIDOCAÍNA 1707).
    "medicamento": {"prefixo": "aghu_medicamento_", "nome": "RM de medicamento",
                    "artigo": "a RM de medicamento", "origem": "caixa", "grupo": "Medicamento"},
    "caixa": {"prefixo": "aghu_caixa_", "nome": "RM de material hospitalar",
              "artigo": "a RM de material hospitalar", "origem": "caixa", "grupo": "Material"},
}

# As quatro RMs, na ordem em que a farmácia as lança:
# OPME → material hospitalar → medicamento → OPME consignado.
TIPOS_RM = ("rm", "caixa", "medicamento", "consignado")


def _doc(tipo: str) -> dict:
    return DOCUMENTOS.get(tipo or "consumo", DOCUMENTOS["consumo"])


def itens_do_documento(id_atendimento: str, tipo: str) -> list[dict]:
    """v18.59: os itens que vão para o AGHU, conforme o documento.

    consumo/rm/consignado vêm do que foi BIPADO no paciente (tabela `unidades`);
    medicamento/caixa vêm da lista da caixa padrão, com as quantidades digitadas
    pela farmácia, que não tem unidade nem lote. Um ponto só para as duas
    origens, para nenhuma tela sair perguntando "é OPME ou é caixa?".

    v18.67: cada RM leva só a sua natureza de material — OPME, consignado,
    medicamento ou material hospitalar.
    """
    d = _doc(tipo)
    if d.get("origem") == "caixa":
        from . import caixa_padrao
        return caixa_padrao.itens_para_rm(id_atendimento, grupo=d.get("grupo", ""))
    if tipo in ("rm", "consignado"):
        return itens_por_lote(id_atendimento, consignado=bool(d.get("consignado")))
    return [{"codigo": i["codigo_aghu"], "descricao": i["descricao"], "quantidade": i["quantidade"]}
            for i in itens(id_atendimento) if i["codigo_aghu"]]


def itens_por_lote(id_atendimento: str, consignado: bool | None = None) -> list[dict]:
    """v18.8 (RM): por código AGHU, os lotes usados no paciente e a quantidade de cada lote.

    v18.67: `consignado` separa as duas RMs do material bipado — False traz o
    que é de aquisição própria (OPME), True traz o consignado. None traz tudo,
    como antes, para quem só quer a lista inteira.
    """
    filtro = ""
    if consignado is True:
        filtro = "AND u.tipo_entrada = 'consignado'"
    elif consignado is False:
        filtro = "AND COALESCE(u.tipo_entrada, '') <> 'consignado'"
    linhas = db.consultar(
        f"""SELECT u.codigo_aghu, COALESCE(NULLIF(u.nLote, ''), '') AS lote, u.dVal AS validade, COUNT(*) AS quantidade,
                  MAX(COALESCE(NULLIF(u.descritivo_hospital, ''), u.xProd)) AS descricao
           FROM unidades u WHERE u.id_atendimento = ? AND u.status = ? AND COALESCE(u.codigo_aghu, '') <> ''
                 {filtro}
           GROUP BY u.codigo_aghu, lote ORDER BY descricao, lote""", (texto(id_atendimento), UTILIZADO))
    por_codigo: dict[str, dict] = {}
    for l in linhas:
        it = por_codigo.setdefault(l["codigo_aghu"], {"codigo": l["codigo_aghu"], "descricao": l["descricao"],
                                                      "quantidade": 0, "lotes": []})
        if consignado is True:
            # No AGHU, lotes de OPME consignado costumam vir com dimensão junto
            # (ex.: "(3.5X18) 93220207043", "D 18.0(TGR401S6)"). O robô usa busca
            # por aproximação APENAS para consignado.
            it["lote_aproximado"] = True
        it["quantidade"] += l["quantidade"]
        it["lotes"].append({"lote": l["lote"], "validade": data_br(l["validade"]) if l["validade"] else "",
                            "quantidade": l["quantidade"]})
    return list(por_codigo.values())


def iniciar(id_atendimento: str, usuario: str) -> None:
    db.executar("""UPDATE atendimentos SET aghu_consumo_status = 'em_lancamento', aghu_consumo_iniciado_em = ?,
                   aghu_consumo_iniciado_por = ? WHERE id_atendimento = ? AND COALESCE(aghu_consumo_status,'') <> 'lancada'""",
                (db.agora(), usuario, texto(id_atendimento)))


def marcar(id_atendimento: str, acao: str, usuario: str, tipo: str = "consumo") -> tuple[bool, str]:
    """lancada | desfazer | (vazio: volta para não lançada, se estava em lançamento)."""
    d = _doc(tipo)
    p = d["prefixo"]
    at = atendimento(id_atendimento)
    if not at:
        return False, "Atendimento não encontrado."
    if acao == "lancada":
        db.executar(f"""UPDATE atendimentos SET {p}status = 'lancada', {p}lancado_em = ?, {p}lancado_por = ?,
                        {p}token = NULL WHERE id_atendimento = ?""", (db.agora(), usuario, at["id_atendimento"]))
        msg = f"{d['nome']} marcada como lançada no AGHU."
    elif acao == "desfazer":
        db.executar(f"""UPDATE atendimentos SET {p}status = '', {p}lancado_em = NULL, {p}lancado_por = NULL,
                        {p}token = NULL WHERE id_atendimento = ?""", (at["id_atendimento"],))
        msg = f"{d['nome']} voltou para não lançada."
    else:
        db.executar(f"""UPDATE atendimentos SET {p}status = '' WHERE id_atendimento = ?
                        AND {p}status = 'em_lancamento'""", (at["id_atendimento"],))
        msg = f"{d['nome']} continua não lançada."
    return True, msg


# ---------------------------------------------------------------- v18.7: robô no computador

def _preparar_um(id_atendimento: str, usuario: str, tipo: str) -> tuple[dict | None, str]:
    """Marca o atendimento como "em lançamento" e devolve a ficha dele para o robô.

    Devolve (ficha, motivo). Com ficha = None, o `motivo` diz por que este
    paciente não entra — e, num lote, ele é pulado sem derrubar os outros.
    """
    d = _doc(tipo)
    p = d["prefixo"]
    at = atendimento(id_atendimento)
    if not at:
        return None, "atendimento não encontrado"
    if texto(at.get(f"{p}status")) == "lancada":
        return None, f"prontuário {texto(at.get('prontuario'))}: já marcado como lançado"
    if not itens_do_documento(id_atendimento, tipo):
        return None, (f"prontuário {texto(at.get('prontuario'))}: "
                      + ("nenhum item da caixa padrão com quantidade" if tipo == "caixa"
                         else "nenhum material com código AGHU"))
    token = texto(at.get(f"{p}token"))   # v18.7.2: reaproveita o código ainda válido
    if not (texto(at.get(f"{p}status")) == "em_lancamento" and token
            and texto(at.get(f"{p}token_expira")) > datetime.now().isoformat(timespec="seconds")):
        token = secrets.token_urlsafe(24)
    expira = (datetime.now() + timedelta(hours=HORAS_TOKEN)).isoformat(timespec="seconds")
    db.executar(f"""UPDATE atendimentos SET {p}status = 'em_lancamento', {p}iniciado_em = ?, {p}iniciado_por = ?,
                    {p}token = ?, {p}token_expira = ? WHERE id_atendimento = ?""",
                (db.agora(), usuario, token, expira, at["id_atendimento"]))
    return {"c": at["id_atendimento"], "t": token, "n": texto(at["prontuario"]),
            "p": texto(at.get("paciente") or "")}, ""


def _link(dados: dict) -> str:
    bloco = base64.urlsafe_b64encode(json.dumps(dados, separators=(",", ":")).encode()).decode().rstrip("=")
    return f"traceopme-aghu://lancar/{bloco}"


def iniciar_local(id_atendimento: str, usuario: str, servidor: str, tipo: str = "consumo") -> tuple[bool, str, str]:
    """Gera o código e o link que o navegador entrega ao robô deste computador."""
    d = _doc(tipo)
    servidor = texto(servidor).rstrip("/")
    if not servidor.startswith(("http://", "https://")):
        return False, "Endereço do servidor inválido.", ""
    if not atendimento(id_atendimento):
        return False, "Atendimento não encontrado.", ""
    ficha, motivo = _preparar_um(id_atendimento, usuario, tipo)
    if not ficha:
        # mensagem individual: aqui a pessoa pediu ESTE paciente, então o
        # motivo tem de vir inteiro, e não encurtado como numa lista.
        if "já marcado" in motivo:
            return False, f"{d['artigo'][0].upper() + d['artigo'][1:]} deste paciente já está marcada como lançada no AGHU.", ""
        return False, ("Nenhum item da caixa padrão tem quantidade neste paciente."
                       if tipo == "caixa"
                       else "Nenhum material com código AGHU foi utilizado neste paciente."), ""
    dados = {"k": tipo if tipo in DOCUMENTOS else "consumo", "s": servidor,
             "c": ficha["c"], "t": ficha["t"], "n": ficha["n"],
             "a": os.getenv("AGHU_URL", ""), "b": os.getenv("AGHU_NAVEGADOR", "")}
    log.info(f"robô do AGHU chamado para {d['artigo']} do prontuário {ficha['n']}", usuario)
    return True, (f"Abrindo o robô neste computador ({d['nome']}, prontuário {ficha['n']}). Se o navegador "
                  "perguntar, clique em “Abrir”. Siga a janela preta."), _link(dados)


LIMITE_FILA = 30


def iniciar_lote(ids: list[str], usuario: str, servidor: str, tipo: str = "consumo") -> tuple[bool, str, str]:
    """v18.64 — vários pacientes num link só: o robô faz um atrás do outro.

    Camila (03/12/2026): "hoje a rm e nota de consumo é individual paciente por
    paciente. isso é bom. mas poderia ter uma opção para adicionar todos ou
    mais de um paciente ao mesmo tempo."

    No AGHU cada requisição nasce amarrada a UM atendimento, então não existe
    "uma RM de vários pacientes" — e ela escolheu assim: uma RM por paciente,
    em fila. O que o lote poupa é a ida e volta à tela entre um paciente e
    outro, e a abertura do AGHU a cada vez: o robô abre o navegador uma vez e
    percorre a fila.

    Cada paciente mantém o SEU código e o seu prazo, exatamente como no
    lançamento individual — e volta sozinho, um a um, conforme o robô grava.
    Paciente que não pode entrar (já lançado, sem item) é pulado com o motivo
    dito na mensagem, em vez de impedir o lote inteiro.
    """
    d = _doc(tipo)
    servidor = texto(servidor).rstrip("/")
    if not servidor.startswith(("http://", "https://")):
        return False, "Endereço do servidor inválido.", ""
    ids = list(dict.fromkeys(texto(i) for i in (ids or []) if texto(i)))
    if not ids:
        return False, "Marque ao menos um paciente.", ""
    if len(ids) > LIMITE_FILA:
        return False, (f"São {len(ids)} pacientes. Mande no máximo {LIMITE_FILA} por vez — "
                       "uma fila muito longa fica difícil de acompanhar na janela do robô."), ""
    fila, pulados = [], []
    for id_atendimento in ids:
        ficha, motivo = _preparar_um(id_atendimento, usuario, tipo)
        (fila.append(ficha) if ficha else pulados.append(motivo))
    if not fila:
        return False, "Nenhum dos pacientes marcados tem o que lançar. " + "; ".join(pulados[:3]), ""
    dados = {"k": tipo if tipo in DOCUMENTOS else "consumo", "s": servidor, "f": fila,
             # o primeiro também vai solto, para robô antigo continuar lançando
             # ao menos um paciente em vez de não entender o link.
             "c": fila[0]["c"], "t": fila[0]["t"], "n": fila[0]["n"],
             "a": os.getenv("AGHU_URL", ""), "b": os.getenv("AGHU_NAVEGADOR", "")}
    log.info(f"robô do AGHU chamado em fila: {len(fila)} paciente(s), {d['nome']}", usuario)
    recado = (f"Abrindo o robô neste computador ({d['nome']}, {len(fila)} paciente(s) na fila). "
              "Siga a janela preta: ele faz um paciente atrás do outro.")
    if pulados:
        recado += f" {len(pulados)} fora da fila: {'; '.join(pulados[:3])}"
    return True, recado, _link(dados)


#: v18.77 — a ordem em que as RMs são lançadas em sequência.
#:
#: Camila (17/12/2026): "eu preciso mudar a sequência: opme, material
#: hospitalar, medicamento e por fim OPME CONSIGNADO."
#:
#: São requisições diferentes no AGHU — isso não muda, porque é o AGHU que
#: separa por natureza de material. O que muda é não ter de voltar ao
#: TraceOPME, clicar de novo e refazer o login a cada uma.
#:
#: A nota de consumo fica FORA desta sequência, a pedido dela ("faz sentido
#: fazer a nota de consumo separado da RM"): ela é outra tela do AGHU e outro
#: tipo de documento.
ORDEM_DAS_RMS = ("rm", "caixa", "medicamento", "consignado")


def iniciar_rms(id_atendimento: str, usuario: str, servidor: str) -> tuple[bool, str, str]:
    """Um link só com TODAS as RMs pendentes deste paciente, em sequência.

    O robô abre o AGHU uma vez e vai de uma requisição à outra. Entre uma e
    outra, quem grava é a pessoa — o robô preenche, espera o gravar e segue.

    Entram só as RMs que têm item e ainda não foram lançadas. Se sobrar uma só,
    o link é o mesmo de sempre: não há sequência a fazer.
    """
    servidor = texto(servidor).rstrip("/")
    if not servidor.startswith(("http://", "https://")):
        return False, "Endereço do servidor inválido.", ""
    if not atendimento(id_atendimento):
        return False, "Atendimento não encontrado.", ""

    documentos, pulados = [], []
    for tipo in ORDEM_DAS_RMS:
        ficha, motivo = _preparar_um(id_atendimento, usuario, tipo)
        if ficha:
            documentos.append({**ficha, "k": tipo, "r": _doc(tipo)["nome"]})
        elif motivo:
            pulados.append(f"{_doc(tipo)['nome']}: {motivo.split(': ', 1)[-1]}")
    if not documentos:
        return False, ("Nenhuma RM a lançar para este paciente — ou já foram lançadas, ou "
                       "não há material em nenhuma das naturezas."), ""

    nomes = ", ".join(d["r"] for d in documentos)
    dados = {"k": documentos[0]["k"], "s": servidor,
             # "d" é a fila de DOCUMENTOS. Robô anterior à v18.77 não conhece o
             # campo, ignora, e lança só o primeiro — que vai solto abaixo.
             "d": documentos,
             "c": documentos[0]["c"], "t": documentos[0]["t"], "n": documentos[0]["n"],
             "a": os.getenv("AGHU_URL", ""), "b": os.getenv("AGHU_NAVEGADOR", "")}
    log.info(f"robô do AGHU chamado em sequência: {len(documentos)} RM(s) do prontuário "
             f"{documentos[0]['n']}", usuario)
    recado = (f"Abrindo o robô neste computador: {len(documentos)} RM(s) em sequência "
              f"({nomes}). O AGHU abre uma vez só; você grava cada requisição e o robô "
              "segue para a próxima.")
    if pulados:
        recado += f" Fora da sequência: {'; '.join(pulados[:3])}."
    return True, recado, _link(dados)


def _token_valido(at: dict | None, token: str, tipo: str = "consumo") -> str:
    p = _doc(tipo)["prefixo"]
    if not at or not texto(token) or not texto(at.get(f"{p}token")) \
            or not secrets.compare_digest(texto(at.get(f"{p}token")), texto(token)):
        return "Código do robô inválido (já usado ou de outro lançamento)."
    if texto(at.get(f"{p}token_expira")) < datetime.now().isoformat(timespec="seconds"):
        return "O código do robô expirou. Clique de novo em “Lançar no AGHU” na Farmácia."
    return ""


def para_robo(id_atendimento: str, token: str, tipo: str = "consumo") -> dict:
    """O que o robô precisa: paciente, data e materiais (com código AGHU; na RM, com os lotes)."""
    at = atendimento(id_atendimento)
    motivo = _token_valido(at, token, tipo)
    if motivo:
        return {"ok": False, "mensagem": motivo}
    itens_robo = itens_do_documento(id_atendimento, tipo)
    # "sem código AGHU" só existe no OPME: na caixa padrão o código é o cadastro.
    sem_codigo = [] if tipo == "caixa" else [i["descricao"] for i in itens(id_atendimento) if not i["codigo_aghu"]]
    return {
        "ok": True, "tipo": tipo,
        "atendimento": {"prontuario": at["prontuario"], "paciente": at.get("paciente") or "",
                        "data_br": data_br(at["data_procedimento"]) if at.get("data_procedimento") else "",
                        "sala": at.get("sala") or "", "unidade": at.get("unidade") or "",
                        "sem_codigo": sem_codigo},
        "itens": itens_robo,
    }


def retorno(id_atendimento: str, token: str, gravou: bool, tipo: str = "consumo") -> tuple[bool, str]:
    d = _doc(tipo)
    p = d["prefixo"]
    at = atendimento(id_atendimento)
    motivo = _token_valido(at, token, tipo)
    if motivo:
        return False, motivo
    quem = at.get(f"{p}iniciado_por") or "robô"
    if gravou:
        db.executar(f"""UPDATE atendimentos SET {p}status = 'lancada', {p}lancado_em = ?, {p}lancado_por = ?,
                        {p}token = NULL, {p}token_expira = NULL WHERE id_atendimento = ?""",
                    (db.agora(), quem, at["id_atendimento"]))
        log.info(f"{d['artigo']} do prontuário {at['prontuario']} lançada no AGHU (robô)", quem)
        return True, f"{d['nome']} do prontuário {at['prontuario']} marcada como lançada no AGHU."
    db.executar(f"""UPDATE atendimentos SET {p}status = '', {p}token = NULL, {p}token_expira = NULL
                    WHERE id_atendimento = ?""", (at["id_atendimento"],))
    return True, f"{d['nome']} do prontuário {at['prontuario']} continua como não lançada no AGHU."
