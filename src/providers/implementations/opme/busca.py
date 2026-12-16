"""Busca de unidades pelo que o leitor manda (nov/2026).

Na entrada, a etiqueta GS1/UDI completa vira só o GTIN — é por ele que o
material fica cadastrado (ver `gs1.codigo_de_busca`). A bipagem já sabia
separar o GTIN do resto da etiqueta; as telas de busca (Consultas → Itens,
rastreio por lote, Corrigir cadastro, estoque da farmácia, envio...) não:
procuravam o texto bipado inteiro dentro do código cadastrado e não achavam
nada. Aqui a busca passa a entender o código bipado do mesmo jeito que a
bipagem:

* etiqueta GS1 com GTIN → procura pelo GTIN (com ou sem zeros à esquerda) e,
  se a etiqueta traz lote/série/validade, mostra primeiro as unidades daquele
  lote/série (sem esconder as outras se nenhuma conferir);
* etiqueta secundária (só lote/validade, sem GTIN) → procura pelo lote;
* número de 8 a 14 dígitos → também compara como GTIN (763000726591 é o mesmo
  produto que 00763000726591);
* qualquer outro texto → a busca de sempre (parte do texto, em vários campos).
"""

import re

from . import db, gs1
from .utils import texto


# v18.49 — o código para COMPARAR.
#
# Dois problemas reais, os dois da etiqueta do EQUIPO VIA PUMP (25/11/2026):
#
# 1) ESPAÇOS. No cadastro o código é gravado sem espaço nenhum (`gs1.
#    codigo_de_busca` tira), mas a busca comparava o texto como veio do leitor,
#    COM os espaços. "LTÇ 4107;25 Val. 07;2027" virava "LTÇ4107;25Val.07;2027"
#    no banco e nunca mais era achado por quem bipasse a mesma etiqueta.
#
# 2) TECLADO. O leitor da Camila está configurado como teclado americano num
#    Windows com teclado ABNT2: onde a etiqueta diz "/" ele manda ";", e onde
#    diz ":" ele manda "Ç". O mesmo código lido por um leitor configurado
#    certo (ou digitado à mão) ficaria diferente, caractere por caractere.
#    Então ";" e "/" (e "Ç" e ":") valem um pelo outro na comparação de código
#    — só na igualdade exata, nunca na busca por parte do texto.
TROCAS_DE_TECLADO = {";": "/", "/": ";", "Ç": ":", ":": "Ç"}


def chaves_de_codigo(valor) -> list[str]:
    """As formas de comparar um código: sem espaços, maiúsculo, e a do teclado."""
    base = re.sub(r"\s+", "", texto(valor)).upper()
    if not base:
        return []
    trocado = "".join(TROCAS_DE_TECLADO.get(c, c) for c in base)
    return [base] if trocado == base else [base, trocado]


def chaves_de_comparacao(valor) -> list[str]:
    """As chaves de `chaves_de_codigo` MAIS a forma de 14 dígitos do GTIN.

    v18.71 — POR QUE ISTO EXISTE. Caso real (HC-UFPE, 10/12/2026): o FIO GUIA
    HIDROFILICO (AGHU 87578) tinha 35 peças cadastradas com o código
    "06949450401408" e, depois da NF 70779, mais 60 peças do lote SP1026071408
    com "6949450401408" — o MESMO GTIN, só que sem o zero à esquerda, porque é
    assim que o cEAN vem no XML da nota (EAN-13; a etiqueta da embalagem traz
    o GTIN-14, que é o EAN-13 com um zero na frente).

    A sala bipou a etiqueta e o sistema disse "lote não encontrado", oferecendo
    três lotes que não eram o que estava na sala. A consulta ao banco estava
    certa — ela compara `gtin(codigo_barras) = gtin(?)`, que normaliza os dois
    lados e trouxe as 98 peças. Quem derrubou foi a comparação ENTRE REGISTROS
    logo depois (`preferir_exatos`), que comparava o texto literal: das 98
    candidatas sobraram 38, e as 60 do lote que estava na sala sumiram antes de
    a etiqueta sequer ser consultada.

    Então: onde se compara o código de um registro com o de outro (ou com o que
    foi bipado), dois códigos numéricos que são o mesmo GTIN valem um pelo
    outro. Isso conserta também o que já está cadastrado — no banco de
    produção eram 1.714 peças com 13 dígitos e 33 combinações material+GTIN
    com as duas grafias ao mesmo tempo, cada uma delas a mesma armadilha.

    Não entra em `e_codigo_cadastrado` nem na igualdade literal da `condicao`:
    lá a pergunta é estrita de propósito ("este TEXTO, como veio, está gravado
    como código?"), e é ela que decide se o texto bipado deve ser lido como
    etiqueta GS1. Do lado do banco essas consultas já usam `gtin()`.
    """
    chaves = chaves_de_codigo(valor)
    como_gtin = gs1.gtin(valor)
    # Só o GTIN numérico. `gs1.gtin` também sabe extrair o GTIN de dentro de uma
    # etiqueta inteira — aqui isso não serve, senão a etiqueta de um produto
    # passaria a ser "igual" a qualquer peça dele e a leitura do lote ia junto.
    if como_gtin and como_gtin not in chaves and re.sub(r"\s+", "", texto(valor)).isdigit():
        chaves = chaves + [como_gtin]
    return chaves


def nucleo_de_codigo(valor) -> str:
    """v18.51: o miolo do GTIN — casa níveis de embalagem do mesmo produto."""
    return gs1.nucleo_do_gtin(valor)


def coluna_de_codigo(prefixo: str = "", coluna: str = "codigo_barras") -> str:
    """A mesma limpeza da `chaves_de_codigo`, do lado do banco."""
    return f"UPPER(REPLACE(TRIM(COALESCE({prefixo}{coluna}, '')), ' ', ''))"


def e_codigo_cadastrado(termo) -> bool:
    """O texto bipado é, ele mesmo, um código de barras de material cadastrado?

    v18.43.1: o código do SET DE MANGUEIRAS (AGHU 403331) é "10706;26". Começa
    com "10", que em GS1 é o identificador de LOTE, então o sistema o lia como
    etiqueta, concluía que o lote era "706;26" e, na hora de enviar para a
    farmácia, dizia que esse lote não existia no almoxarifado — mesmo tendo
    achado o material. Se o texto bipado está gravado como código de alguma
    unidade, ele é um código, não uma etiqueta: ponto final.
    """
    chaves = chaves_de_codigo(termo)
    if not chaves:
        return False
    lugares = ",".join("?" for _ in chaves)
    # v18.51: o miolo do GTIN NÃO entra aqui. A pergunta desta função é
    # estrita — "este TEXTO, como veio, é um código cadastrado?" — e quem a
    # responde decide se o texto deve ou não ser lido como etiqueta GS1. Com o
    # miolo, a etiqueta inteira de um produto cadastrado passava a contar como
    # "código cadastrado", a leitura do lote era descartada, e a busca voltava
    # a misturar lotes (o defeito que a v18.23 tinha consertado).
    return bool(db.escalar(
        f"SELECT 1 FROM unidades WHERE {coluna_de_codigo()} IN ({lugares}) LIMIT 1",
        tuple(chaves)))


def interpretar(termo) -> dict | None:
    """A etiqueta GS1 bipada, ou None quando o termo é texto comum.

    Código cadastrado nunca é lido como etiqueta (ver `e_codigo_cadastrado`).
    """
    if e_codigo_cadastrado(termo):
        return None
    return gs1.interpretar(texto(termo))


def condicao(termo, campos: list[str], alias: str = "u") -> tuple[str, list, dict | None]:
    """(condição SQL entre parênteses, parâmetros, etiqueta interpretada).

    `campos` são as colunas da busca por texto, já com o prefixo da tabela
    (ex.: ``["u.xProd", "u.nLote"]``). `alias` é o da tabela de unidades na
    consulta ("" quando a consulta não usa alias).
    """
    termo = texto(termo)
    p = f"{alias}." if alias else ""
    etiqueta = interpretar(termo)
    # v18.41: o texto bipado, exatamente como veio, sempre vale como busca.
    #
    # Quando o código é lido como etiqueta GS1, a busca passava a ser só pelo
    # que a etiqueta diz (GTIN, lote, série) — e, se a leitura errasse, não
    # havia segunda chance. Caso real (HC-UFPE, 20/11/2026): o código
    # "10706;26" começa com "10", que em GS1 é o identificador de lote, então
    # o sistema procurava pelo lote "706;26" e não achava o material, mesmo
    # com o código gravado igual, caractere por caractere. Isto aqui é
    # igualdade literal — não traz material parecido, só o que tem exatamente
    # aquele código.
    # v18.49: a igualdade compara sem espaços e aceita a troca de teclado.
    chaves = chaves_de_codigo(termo)
    if chaves:
        igual = f"{coluna_de_codigo(p)} IN (" + ",".join("?" for _ in chaves) + ")"
        par_igual = list(chaves)
    else:
        igual, par_igual = "0=1", []
    # v18.51: o mesmo produto em outro nível de embalagem (caixa x peça).
    nucleo = nucleo_de_codigo(termo)
    if nucleo:
        igual = f"({igual} OR gtin_nucleo({p}codigo_barras) = ?)"
        par_igual.append(nucleo)
    if etiqueta and etiqueta.get("gtin"):
        codigo = gs1.gtin(etiqueta["gtin"])
        return (f"(gtin({p}codigo_barras) = ? OR gtin(COALESCE({p}cEAN, '')) = ? OR {igual})",
                [codigo, codigo] + par_igual, etiqueta)
    cond_lote, params_lote = gs1.sql_por_lote(etiqueta, alias or "unidades")
    if cond_lote:
        if not alias:
            cond_lote = cond_lote.replace("unidades.", "")
        return f"({cond_lote} OR {igual})", params_lote + par_igual, etiqueta
    if etiqueta and etiqueta.get("serie") and not etiqueta.get("gtin"):
        # Etiqueta secundária só com o número de série.
        return (f"(UPPER(REPLACE(COALESCE({p}numero_serie, ''), ' ', '')) = ? OR {igual})",
                [re.sub(r"\s+", "", etiqueta["serie"]).upper()] + par_igual, etiqueta)
    partes = [f"{c} LIKE ?" for c in campos]
    params: list = [f"%{termo}%"] * len(campos)
    limpo = re.sub(r"\s+", "", termo)
    if limpo.isdigit() and 8 <= len(limpo) <= 14:
        partes.append(f"gtin({p}codigo_barras) = ?")
        params.append(gs1.gtin(limpo))
    # v18.49: a igualdade de código vale TAMBÉM aqui, na busca por texto. Era o
    # único caminho que ficava sem ela — e é por ele que passa justamente o
    # código que não é etiqueta GS1, como "LTÇ 4107;25 Val. 07;2027": o LIKE
    # procurava o texto com espaços dentro de um código gravado sem eles.
    if par_igual:
        partes.append(igual)
        params += par_igual
    return "(" + " OR ".join(partes) + ")", params, etiqueta


def refinar(linhas: list[dict], etiqueta: dict | None, termo="") -> list[dict]:
    """Com etiqueta GS1, as unidades do lote/série da etiqueta (se houver alguma).

    A unidade cujo código de barras é exatamente o texto bipado nunca é
    descartada aqui: foi cadastrada com aquele código (v18.41).
    """
    if not etiqueta or not linhas:
        return linhas
    filtradas, _aviso = gs1.filtrar(linhas, etiqueta)
    alvos = set(chaves_de_codigo(termo))
    if alvos:                                 # v18.51: idem — aqui é estrito
        vistos = {id(l) for l in filtradas}
        filtradas = filtradas + [l for l in linhas if id(l) not in vistos
                                 and set(chaves_de_codigo(l.get("codigo_barras"))) & alvos]
    return filtradas


def preferir_exatos(linhas: list[dict], termo) -> list[dict]:
    """v18: quem bipa/digita um código inteiro quer só aquele código.

    Se alguma unidade tem exatamente o código buscado (código de barras, nº de
    série ou ID), mostra só essas — "abc" não traz mais "abc2". Sem nenhuma
    igual, fica a busca por parte do texto de sempre."""
    from .utils import normalizar_codigo
    alvo = texto(termo).upper()
    if not alvo or not linhas:
        return linhas
    # v18.49: as mesmas chaves do banco — sem espaços e com a troca de teclado.
    alvos = ({alvo, texto(normalizar_codigo(termo)).upper()}
             | set(chaves_de_comparacao(termo))
             | set(chaves_de_comparacao(normalizar_codigo(termo)))) - {""}
    # v18.51: o miolo do GTIN NÃO entra aqui. Ele serve para ACHAR o material
    # quando o cadastro veio da nota (caixa) e a etiqueta é de outro nível —
    # ampliar a busca. Aqui o trabalho é o contrário: entre as unidades já
    # achadas, ficar só com a que tem exatamente o código bipado. Como todas as
    # peças de um material têm o mesmo miolo, usá-lo aqui faria o bipe de UMA
    # prótese abrir os cinco lotes de novo (o defeito da v18.43.2).
    exatos = [l for l in linhas
              if ({texto(l.get("codigo_barras")).upper(), texto(l.get("numero_serie")).upper(),
                   texto(l.get("id_unidade")).upper()}
                  | set(chaves_de_comparacao(l.get("codigo_barras")))) & alvos]
    return exatos or linhas


# =========================================================
# v18.60 — conferência bipando: quando o TEXTO do código não bate
# =========================================================

def chaves_do_bipado(bruto) -> set[str]:
    """Todas as formas de escrever o que foi bipado: sem espaço e com a troca
    de teclado do leitor (v18.49)."""
    from .utils import normalizar_codigo
    return ({texto(bruto).upper(), texto(normalizar_codigo(bruto)).upper()}
            | set(chaves_de_comparacao(bruto))
            | set(chaves_de_comparacao(normalizar_codigo(bruto)))) - {""}


def chaves_do_item(item: dict) -> set[str]:
    """As formas de escrever o código de um item da lista conferida."""
    from .utils import normalizar_codigo
    campos = ("codigo_barras", "numero_serie", "id_unidade", "id_caixa")
    return ({texto(item.get(c)).upper() for c in campos}
            | {texto(normalizar_codigo(item.get("codigo_barras") or "")).upper()}
            | set(chaves_de_comparacao(item.get("codigo_barras")))) - {""}


def pela_etiqueta(itens: list[dict], etiqueta: dict | None) -> list[dict]:
    """Os itens da lista que a etiqueta GS1 bipada identifica. Vazio = não achei.

    POR QUE ISTO EXISTE (v18.58 no fechamento, v18.60 nas outras telas):
    toda conferência bipando comparava só o TEXTO do código lido com o código
    de barras gravado. Isso deixava de fora a embalagem com DOIS códigos de
    barras, que é a regra em OPME: o primeiro traz o produto (01) e o segundo
    traz validade, lote e — em muitas marcas — um número que muda a cada peça
    (AI 90 a 99). Quem bipava o segundo código ouvia "este código não está
    nesta dispensação" com o material na mão.

        FIO GUIA Abbott Command ES (HC-UFPE, 01/12/2026)
          1º  (01) 08717648176685                     <- o produto
          2º  (17) 270831 (10) 5090272 (91) 6693      <- val. + lote + nº da peça

    Aqui a etiqueta é usada como nas telas de busca e de bipagem: o GTIN
    restringe ao produto, em qualquer nível de embalagem (caixa ou peça), e
    lote, série e validade escolhem a unidade.

    NÃO é "aceitar parecido". Se a etiqueta não bate com nada da lista, a
    resposta é lista vazia e a tela recusa, como antes — marcar tudo seria dar
    por recebido o que não chegou.
    """
    if not etiqueta or not itens:
        return []
    alvo = itens
    if etiqueta.get("gtin"):
        codigo, nucleo = gs1.gtin(etiqueta["gtin"]), gs1.nucleo_do_gtin(etiqueta["gtin"])
        alvo = [i for i in itens
                if gs1.gtin(i.get("codigo_barras")) == codigo
                or (nucleo and gs1.nucleo_do_gtin(i.get("codigo_barras")) == nucleo)]
        if not alvo:
            return []
    if not (etiqueta.get("lote") or etiqueta.get("serie")):
        return alvo          # etiqueta só com o GTIN: identifica o produto
    achados, aviso = gs1.filtrar(alvo, etiqueta)
    # `filtrar` devolve a lista inteira, com aviso, quando o lote da etiqueta
    # não confere com nenhuma candidata. Ali isso é "confira a embalagem";
    # aqui é "não achei".
    return [] if aviso else achados


def conferir_bipado(itens: list[dict], codigo) -> list[dict]:
    """O caminho inteiro de uma conferência bipando, numa chamada só.

    Primeiro pelo texto do código (código de barras, nº de série, ID da unidade
    ou da caixa); entre os achados, o lote da etiqueta desempata; e só se nada
    bateu, a etiqueta GS1 é usada para procurar. Nesta ordem de propósito: o
    texto exato é a resposta mais certa, e a etiqueta é a rede embaixo.
    """
    lido = chaves_do_bipado(codigo)
    etiqueta = interpretar(texto(codigo))
    achados = [i for i in itens if chaves_do_item(i) & lido]
    if achados and etiqueta and etiqueta.get("lote"):
        do_lote = [i for i in achados
                   if gs1._confere(i.get("nLote"), etiqueta["lote"], etiqueta.get("lote_ate_o_fim"))]
        achados = do_lote or achados
    return achados or pela_etiqueta(itens, etiqueta)
