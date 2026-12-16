"""v18.75 — o ciclo administrativo do consignado, do uso ao pagamento.

Camila (13/12/2026): "preciso que me ajude melhor organizar e permitir a gestão
da atividade dos consignados. (...) a parte de comunicação com o fornecedor,
recebimento da NF, acompanhamento até por tempo dessas etapas entre uso e
comunicação, comunicação até receber a nota fiscal e o tempo completo desse
processo. ter a possibilidade de registrar problemas até o recebimento da NF
(caso o fornecedor não responda...), dá um relatório de forma fácil dessas
pendências."

O CICLO TEM TRÊS MARCOS E DOIS INTERVALOS:

    uso no paciente ──(1)── comunicação ao fornecedor ──(2)── nota fiscal
         │                                                        │
         └────────────────── (3) o processo inteiro ──────────────┘

O marco 1 o sistema registra sozinho, no bipe da sala. Os outros dois são
pessoas marcando que fizeram algo fora do sistema — e é por isso que medir o
tempo importa: ninguém esquece de bipar, mas todo mundo esquece de cobrar.

PRAZOS (Camila, 13/12/2026): uma semana para comunicar, quinze dias para a
nota chegar. Editáveis em Indicadores → Metas, porque prazo de processo muda
e código não deveria mudar junto.

Amarelo na metade do prazo, vermelho ao estourar. A régua é a mesma dos
indicadores, para a farmácia não ter de aprender duas.
"""
from datetime import date, datetime

from .. import db, log
from ..utils import data_br, gerar_id, texto

MODULO = "consignados"

# Dias corridos. Corridos e não úteis de propósito: o fornecedor não para no
# fim de semana, e contar dia útil esconderia a espera real do paciente.
PRAZO_COMUNICAR = 7
PRAZO_NF = 15

TIPOS_OCORRENCIA = {
    "fornecedor_nao_respondeu": "Fornecedor não respondeu",
    "nf_com_divergencia": "NF veio com divergência",
    "aguardando_empenho": "Aguardando empenho ou saldo",
    "pendencia_interna": "Pendência com o setor interno",
    "outros": "Outros",
}

ETAPAS = {
    "a_comunicar": "Usado, falta comunicar",
    "aguardando_nf": "Comunicado, aguardando a NF",
    "concluido": "Nota fiscal recebida",
}


def prazos() -> dict[str, int]:
    """Os prazos em vigor, com a meta salva tendo precedência sobre o padrão."""
    from .indicadores import metas_atuais
    salvas = metas_atuais()
    def valor(codigo: str, padrao: int) -> int:
        meta = (salvas.get(codigo) or {}).get("meta")
        try:
            return int(float(meta)) if meta not in (None, "") else padrao
        except (TypeError, ValueError):
            return padrao
    return {"comunicar": valor("tempo_uso_ate_comunicacao", PRAZO_COMUNICAR),
            "nf": valor("tempo_comunicacao_ate_nf", PRAZO_NF)}


def _dias(de: str, ate: str = "") -> int | None:
    """Dias corridos entre dois instantes; None quando falta um deles."""
    de, ate = texto(de)[:10], texto(ate)[:10]
    if not de:
        return None
    try:
        inicio = date.fromisoformat(de)
        fim = date.fromisoformat(ate) if ate else date.today()
    except ValueError:
        return None
    return (fim - inicio).days


def _situacao(dias: int | None, prazo: int) -> str:
    """verde / amarelo / vermelho — amarelo a partir da metade do prazo."""
    if dias is None:
        return ""
    if dias > prazo:
        return "vermelho"
    return "amarelo" if dias >= prazo / 2 else "verde"


def medir(vinculo: dict, limites: dict | None = None) -> dict:
    """Acrescenta ao vínculo os tempos do ciclo e o semáforo de cada etapa.

    Enquanto a etapa não fechou, o relógio conta até HOJE — é assim que um
    atraso aparece enquanto ainda dá para agir, em vez de só no retrato final.
    """
    limites = limites or prazos()
    usado = texto(vinculo.get("data_vinculo"))
    comunicado = texto(vinculo.get("comunicado_em"))
    nota = texto(vinculo.get("nf_em"))

    v = dict(vinculo)
    v["etapa"] = ("concluido" if nota else ("aguardando_nf" if comunicado else "a_comunicar"))
    v["etapa_rotulo"] = ETAPAS[v["etapa"]]

    v["dias_ate_comunicar"] = _dias(usado, comunicado)
    v["dias_ate_nf"] = _dias(comunicado, nota) if comunicado else None
    v["dias_total"] = _dias(usado, nota)

    v["situacao_comunicar"] = _situacao(v["dias_ate_comunicar"], limites["comunicar"])
    v["situacao_nf"] = _situacao(v["dias_ate_nf"], limites["nf"])
    # A etapa em curso é a que manda no semáforo da linha.
    v["situacao"] = (v["situacao_nf"] if v["etapa"] == "aguardando_nf"
                     else ("" if v["etapa"] == "concluido" else v["situacao_comunicar"]))
    v["atrasado"] = v["situacao"] == "vermelho"
    v["dias_parado"] = (v["dias_ate_nf"] if v["etapa"] == "aguardando_nf"
                        else (v["dias_ate_comunicar"] if v["etapa"] == "a_comunicar" else None))
    return v


# =========================================================
# OCORRÊNCIAS
# =========================================================

def registrar_ocorrencia(id_vinculo: str, tipo: str, descricao: str,
                         usuario: str) -> tuple[bool, str]:
    """Abre uma pendência neste vínculo. Nada é apagado depois — só resolvido."""
    id_vinculo = texto(id_vinculo)
    if not id_vinculo:
        return False, "Escolha o material."
    if texto(tipo) not in TIPOS_OCORRENCIA:
        return False, "Escolha o tipo da ocorrência."
    vinculo = db.consultar_um(
        "SELECT status, nf_numero FROM empenho_vinculos WHERE id_vinculo = ?", (id_vinculo,))
    if not vinculo:
        return False, "Material não encontrado."
    if vinculo["status"] != "ativo":
        return False, "Este vínculo foi cancelado."
    if texto(vinculo["nf_numero"]):
        return False, ("A nota fiscal deste material já chegou — não há mais o que cobrar. "
                       "Se a nota veio errada, registre a ocorrência antes de dar a NF por "
                       "recebida.")
    db.executar(
        """INSERT INTO empenho_ocorrencias
           (id_ocorrencia, id_vinculo, tipo, descricao, registrada_em, registrada_por)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (gerar_id("OC"), id_vinculo, texto(tipo), texto(descricao), db.agora(), usuario))
    log.info(f"ocorrência '{TIPOS_OCORRENCIA[texto(tipo)]}' no vínculo {id_vinculo}",
             usuario=usuario)
    return True, f"Ocorrência registrada: {TIPOS_OCORRENCIA[texto(tipo)]}."


def resolver_ocorrencia(id_ocorrencia: str, resolucao: str, usuario: str) -> tuple[bool, str]:
    linha = db.consultar_um(
        "SELECT resolvida_em FROM empenho_ocorrencias WHERE id_ocorrencia = ?",
        (texto(id_ocorrencia),))
    if not linha:
        return False, "Ocorrência não encontrada."
    if texto(linha["resolvida_em"]):
        return False, "Esta ocorrência já foi resolvida."
    db.executar(
        """UPDATE empenho_ocorrencias
           SET resolvida_em = ?, resolvida_por = ?, resolucao = ?
           WHERE id_ocorrencia = ?""",
        (db.agora(), usuario, texto(resolucao), texto(id_ocorrencia)))
    log.info(f"ocorrência {id_ocorrencia} resolvida", usuario=usuario)
    return True, "Ocorrência resolvida."


def ocorrencias_do_vinculo(id_vinculo: str) -> list[dict]:
    linhas = db.consultar(
        """SELECT * FROM empenho_ocorrencias WHERE id_vinculo = ?
           ORDER BY registrada_em DESC""", (texto(id_vinculo),))
    for l in linhas:
        l["tipo_rotulo"] = TIPOS_OCORRENCIA.get(texto(l["tipo"]), texto(l["tipo"]))
        l["aberta"] = not texto(l["resolvida_em"])
        l["dias_aberta"] = _dias(l["registrada_em"], l["resolvida_em"] or "")
    return linhas


def _abertas_por_vinculo() -> dict[str, dict]:
    """A ocorrência aberta mais recente de cada vínculo, numa consulta só."""
    por_vinculo: dict[str, dict] = {}
    for l in db.consultar(
            """SELECT * FROM empenho_ocorrencias WHERE COALESCE(resolvida_em, '') = ''
               ORDER BY registrada_em"""):
        l["tipo_rotulo"] = TIPOS_OCORRENCIA.get(texto(l["tipo"]), texto(l["tipo"]))
        l["dias_aberta"] = _dias(l["registrada_em"])
        por_vinculo[texto(l["id_vinculo"])] = l
    return por_vinculo


# =========================================================
# O PAINEL
# =========================================================

def painel(inicio: str = "", fim: str = "", fornecedor: str = "",
           etapa: str = "", so_atrasados: bool = False,
           so_com_ocorrencia: bool = False) -> dict:
    """Tudo que a gestão do consignado precisa ver numa tela.

    As três filas, o tempo que cada etapa está levando, quem está atrasado e o
    que já foi registrado como problema. Os mais parados vêm primeiro, porque
    são os que custam dinheiro: material no paciente e nada faturado.
    """
    from .empenhos import vinculados
    limites = prazos()
    abertas = _abertas_por_vinculo()

    linhas = []
    for bruto in vinculados(inicio=inicio, fim=fim, fornecedor=fornecedor):
        v = medir(bruto, limites)
        v["ocorrencia"] = abertas.get(texto(v["id_vinculo"]))
        linhas.append(v)

    resumo = {chave: {"etapa": chave, "rotulo": rotulo, "quantidade": 0, "atrasados": 0,
                      "dias": []} for chave, rotulo in ETAPAS.items()}
    for v in linhas:
        caixa = resumo[v["etapa"]]
        caixa["quantidade"] += 1
        if v["atrasado"]:
            caixa["atrasados"] += 1
        if v["dias_parado"] is not None:
            caixa["dias"].append(v["dias_parado"])

    def media(valores):
        return round(sum(valores) / len(valores), 1) if valores else None

    tempos = {
        "uso_ate_comunicacao": media([v["dias_ate_comunicar"] for v in linhas
                                      if v["dias_ate_comunicar"] is not None
                                      and v["etapa"] != "a_comunicar"]),
        "comunicacao_ate_nf": media([v["dias_ate_nf"] for v in linhas
                                     if v["etapa"] == "concluido"
                                     and v["dias_ate_nf"] is not None]),
        "processo_inteiro": media([v["dias_total"] for v in linhas
                                   if v["dias_total"] is not None]),
    }
    for caixa in resumo.values():
        caixa["dias_medio"] = media(caixa["dias"])
        caixa["dias_maior"] = max(caixa["dias"]) if caixa["dias"] else None
        del caixa["dias"]

    mostrados = linhas
    if texto(etapa):
        mostrados = [v for v in mostrados if v["etapa"] == texto(etapa)]
    if so_atrasados:
        mostrados = [v for v in mostrados if v["atrasado"]]
    if so_com_ocorrencia:
        mostrados = [v for v in mostrados if v["ocorrencia"]]
    # Quem está esperando há mais tempo primeiro; concluídos por último.
    mostrados.sort(key=lambda v: (v["etapa"] == "concluido", -(v["dias_parado"] or 0)))

    return {
        "resumo": list(resumo.values()),
        "tempos": tempos,
        "prazos": limites,
        "linhas": mostrados,
        "total": len(linhas),
        "atrasados": sum(1 for v in linhas if v["atrasado"]),
        "com_ocorrencia": sum(1 for v in linhas if v["ocorrencia"]),
        "tipos_ocorrencia": TIPOS_OCORRENCIA,
        "etapas": ETAPAS,
        "etapa": texto(etapa), "so_atrasados": so_atrasados,
        "so_com_ocorrencia": so_com_ocorrencia,
        "inicio": inicio, "fim": fim, "fornecedor": fornecedor,
    }


def pdf_pendencias(inicio: str = "", fim: str = "", fornecedor: str = "",
                   etapa: str = "", so_atrasados: bool = False,
                   so_com_ocorrencia: bool = False) -> bytes | None:
    """O relatório das pendências — o que ela pediu "de forma fácil"."""
    from ..pdf_simples import tabela
    dados = painel(inicio=inicio, fim=fim, fornecedor=fornecedor, etapa=etapa,
                   so_atrasados=so_atrasados, so_com_ocorrencia=so_com_ocorrencia)
    if not dados["linhas"]:
        return None
    linhas = []
    for v in dados["linhas"]:
        ocorrencia = v["ocorrencia"]
        linhas.append([
            texto(v.get("fornecedor")) or "—",
            texto(v["descricao_hc"])[:60],
            texto(v.get("paciente")) or "—",
            data_br(texto(v.get("data_vinculo"))[:10]) or "—",
            v["etapa_rotulo"],
            "—" if v["dias_parado"] is None else f"{v['dias_parado']} d",
            texto(v.get("nf_numero")) or "—",
            (f"{ocorrencia['tipo_rotulo']} ({ocorrencia['dias_aberta']} d)"
             if ocorrencia else "—"),
        ])
    t = dados["tempos"]
    def mostrar(valor, sufixo=" dias"):
        return "—" if valor is None else f"{valor}{sufixo}"
    return tabela(
        titulo="Consignados — pendências do ciclo",
        subtitulo=(f"Prazos: comunicar em {dados['prazos']['comunicar']} dias, "
                   f"nota fiscal em {dados['prazos']['nf']} dias"),
        informacoes=[
            ("Materiais", f"{len(dados['linhas'])} de {dados['total']}"),
            ("Atrasados", str(dados["atrasados"])),
            ("Com ocorrência aberta", str(dados["com_ocorrencia"])),
            ("Uso → comunicação", mostrar(t["uso_ate_comunicacao"])),
            ("Comunicação → NF", mostrar(t["comunicacao_ate_nf"])),
            ("Processo inteiro", mostrar(t["processo_inteiro"])),
        ],
        colunas=[("Fornecedor", 1.8), ("Material", 3.2), ("Paciente", 1.8),
                 ("Usado em", 1.0), ("Etapa", 1.6), ("Parado", 0.7),
                 ("NF", 0.9), ("Ocorrência", 1.8)],
        linhas=linhas,
        quebrar_linhas=True,
    )
