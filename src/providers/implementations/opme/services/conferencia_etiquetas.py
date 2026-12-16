"""v18.74 — a conferência das etiquetas.

Camila (12/12/2026): "eu preciso que se der um jeito de não ter problema com a
leitura das etiquetas."

A correção de um caso conserta aquele caso. O que impede o PRÓXIMO é esta
conferência: para cada peça em circulação, ela faz a pergunta que a sala faz na
hora do procedimento — *bipando o código que está gravado nesta peça, o sistema
acha esta peça?* — e lista as que respondem "não".

Roda em cima do banco inteiro em alguns segundos e não altera nada. Serve para
olhar depois de uma carga grande de nota fiscal, que é quando cadastros
estranhos entram em bloco, e serve como alarme: enquanto der zero, a leitura
está inteira.

As três perguntas, na ordem em que a sala esbarraria nelas:

  1. ACHA A PEÇA? A consulta que todo bipe usa (`gtin(codigo) = gtin(lido)`)
     devolve esta peça quando o lido é o código dela mesma?
  2. ESCOLHE O LOTE CERTO? Se o código é uma etiqueta, o lote que ela traz bate
     com o lote cadastrado — ou dispara "o lote não confere" e abre o diálogo
     de escolha, que foi o que enganou a farmácia em 10/12?
Além das duas, a tela mostra à parte — como INFORMAÇÃO, não como erro — onde o
bipe escolhe pela validade mais próxima em vez de pelo código.

Camila (12/12/2026), sobre o QR "httpsÇ;;kffmed.com;...": "isso é o que
apareceu ao bipar o único qr que tinha na caixa. então eu quero que associe
esse texto ao relativo item."

Então esse texto É o código daquele item e tem de achar — ponto. Acontece que a
mesma caixa, de outro lote, traz o mesmo QR do manual do fabricante; o código
não distingue os lotes, e aí o sistema escolhe a peça de validade mais próxima.
Está certo assim: é a mesma regra do estoque. Mas vale saber ONDE isso acontece,
porque é onde conferir o lote na embalagem importa mais.
"""
from .. import busca, db, gs1
from ..utils import texto

# Só o que ainda pode ser bipado. Peça já utilizada ou baixada não volta ao fluxo.
EM_CIRCULACAO = ("em_estoque_recebimento", "transito_farmacia", "em_estoque_farmacia",
                 "separado", "transito_sala", "em_sala", "transito_retorno",
                 "transito_almoxarifado", "divergencia", "nao_recebido_conferir")

PROBLEMAS = {
    "nao_encontra": "Bipar o código desta peça não traz ela mesma",
    "lote_nao_confere": "O lote da etiqueta não bate com o lote cadastrado",
}


def _e_gtin(chave: str) -> bool:
    """Código numérico de 14 dígitos — a forma em que `gs1.gtin` devolve um GTIN."""
    return len(chave) == 14 and chave.isdigit()


def conferir(limite: int = 500) -> dict:
    """Roda a conferência e devolve o resumo com os casos encontrados."""
    conn = db.conectar()
    linhas = [dict(r) for r in conn.execute(
        f"""SELECT u.id_unidade, u.codigo_barras, u.codigo_aghu, u.xProd, u.nLote,
                   u.dVal, u.numero_serie, u.status, u.farmacia
            FROM unidades u
            WHERE u.status IN ({','.join('?' for _ in EM_CIRCULACAO)})""",
        EM_CIRCULACAO).fetchall()]

    # Pergunta 3 preparada de uma vez: código que aparece em mais de um lote.
    repetidos: dict[str, set] = {}
    for u in linhas:
        chave = gs1.gtin(u["codigo_barras"])
        repetidos.setdefault(chave, set()).add(gs1.lote_normalizado(u["nLote"]))

    achados: list[dict] = []
    contagem = dict.fromkeys(PROBLEMAS, 0)
    for u in linhas:
        problemas = []

        # 1. a consulta que todo bipe faz
        encontrou = conn.execute(
            "SELECT 1 FROM unidades u WHERE u.id_unidade = ? AND gtin(u.codigo_barras) = gtin(?)",
            (u["id_unidade"], u["codigo_barras"])).fetchone()
        if not encontrou:
            problemas.append("nao_encontra")

        # 2. o lote que a etiqueta traz — pelo mesmo caminho das telas
        etiqueta = busca.interpretar(u["codigo_barras"])
        if etiqueta and gs1.filtrar([u], etiqueta)[1]:
            problemas.append("lote_nao_confere")

        if problemas:
            for p in problemas:
                contagem[p] += 1
            achados.append(u | {"problemas": problemas,
                                "rotulos": [PROBLEMAS[p] for p in problemas]})

    # Onde o código, sozinho, não diz qual lote é — informação, não erro.
    # Fica de fora o GTIN, que identifica o produto e naturalmente cobre vários
    # lotes (4.596 peças do banco de produção em 12/12/2026).
    por_validade: dict[str, dict] = {}
    for u in linhas:
        chave = gs1.gtin(u["codigo_barras"])
        if _e_gtin(chave) or len(repetidos.get(chave, set())) < 2:
            continue
        if busca.interpretar(u["codigo_barras"]):
            continue                       # a etiqueta diz o lote: não há dúvida
        grupo = por_validade.setdefault(chave, {
            "codigo": u["codigo_barras"], "codigo_aghu": texto(u["codigo_aghu"]),
            "xProd": texto(u["xProd"]), "lotes": set(), "pecas": 0})
        grupo["lotes"].add(texto(u["nLote"]))
        grupo["pecas"] += 1
    escolha_por_validade = sorted(
        ({**g, "lotes": sorted(g["lotes"])} for g in por_validade.values()),
        key=lambda g: -g["pecas"])

    achados.sort(key=lambda a: (-len(a["problemas"]), texto(a["codigo_aghu"])))
    return {
        "escolha_por_validade": escolha_por_validade,
        "conferidas": len(linhas),
        "com_problema": len(achados),
        "contagem": contagem,
        "rotulos": PROBLEMAS,
        "achados": achados[:limite],
        "truncado": len(achados) > limite,
    }
