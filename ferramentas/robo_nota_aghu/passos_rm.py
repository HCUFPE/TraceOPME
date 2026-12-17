"""Passos do robô na REQUISIÇÃO DE MATERIAL (RM) do AGHU (v18.8).

Duas telas do AGHU:
  1. "Geração/Alteração de Requisição de Material" (geracaoRequisicaoMaterial.xhtml)
     A pessoa preenche o cabeçalho (CA, almoxarifado, grupo) e vincula o paciente.
     O robô inclui cada material com a quantidade (botão "Gravar" do item).
     A pessoa clica em "Confirmar" e depois em "Acessar Efetivação de RM".
  2. "Efetivar Requisição Material" (efetivarRequisicaoMaterial.xhtml)
     Para cada material, o robô seleciona o item, marca no "Controle de Validade" o
     LOTE usado no paciente (o que foi bipado no TraceOPME) e põe a quantidade atendida.
     Lote que não existe no AGHU: marca o que vence primeiro entre os disponíveis
     e avisa, para a pessoa conferir antes de efetivar (v18.43.6).
     A pessoa confere e clica em "Efetivar".

O robô não confirma nem efetiva: só preenche.
"""

from __future__ import annotations

import difflib
import re
import time


# ------------------------------------------------------------------ v18.67: tela que se redesenha
#
# Camila (08/12/2026): "o robô da RM ainda está dando erro".
#   ElementHandle.query_selector_all: Protocol error (DOM.describeNode): Cannot
#   find context with specified id
#   ElementHandle.inner_text: Execution context was destroyed, most likely
#   because of a navigation
#
# Os dois dizem a mesma coisa: o robô pegou um pedaço da tela (uma <tr>, uma
# <td>) e foi usá-lo depois que o AGHU redesenhou a página. O JSF do AGHU
# recarrega a tela inteira em cada "Gravar" e troca a tabela a cada ajax, e
# qualquer pedaço guardado de antes aponta para um documento que já não existe.
#
# A correção não é tentar de novo mais vezes: é não guardar pedaço nenhum. Cada
# leitura de tabela passou a ser UMA viagem ao navegador que volta com texto
# puro; e o que depende de clicar usa `locator`, que reencontra o elemento na
# hora do clique. O `_resiliente` cobre o caso em que a troca acontece durante
# a própria leitura.

_TRANSITORIO = (
    "execution context was destroyed",
    "cannot find context",
    "frame was detached",
    "frame got detached",
    "target closed",
    "node is detached",
    "element is not attached",
    "no node found for given backend id",
)


def _e_transitorio(erro) -> bool:
    """A tela trocou embaixo da leitura — dá para ler de novo."""
    texto_erro = str(erro).lower()
    return any(marca in texto_erro for marca in _TRANSITORIO)


def _resiliente(frame_ou_funcao, leitura, tentativas: int = 4, espera_ms: int = 400):
    """Repete `leitura(frame)` enquanto o AGHU estiver redesenhando a tela.

    `frame_ou_funcao` pode ser o frame ou uma função que o reencontra — depois
    de uma navegação o frame antigo também morre, e aí só reencontrando.
    """
    ultimo = None
    for tentativa in range(max(tentativas, 1)):
        frame = frame_ou_funcao() if callable(frame_ou_funcao) else frame_ou_funcao
        if frame is not None:
            try:
                return leitura(frame)
            except Exception as erro:
                if not _e_transitorio(erro):
                    raise
                ultimo = erro
        if tentativa + 1 < tentativas:
            try:
                (frame or frame_ou_funcao).page.wait_for_timeout(espera_ms)
            except Exception:
                time.sleep(espera_ms / 1000)
    if ultimo:
        raise ultimo
    return None


_JS_LINHAS = """
(sel) => Array.from(document.querySelectorAll(sel)).map((tr) => ({
  ri: tr.getAttribute('data-ri'),
  celulas: Array.from(tr.children)
    .filter((e) => e.tagName === 'TD')
    .map((td) => (td.innerText || '').replace(/\\s+/g, ' ').trim()),
}))
"""


def _linhas(frame_ou_funcao, seletor: str) -> list[dict]:
    """Lê uma tabela do AGHU numa viagem só: volta texto, não elementos."""
    try:
        return _resiliente(frame_ou_funcao,
                           lambda f: f.evaluate(_JS_LINHAS, seletor)) or []
    except Exception:
        return []


def _norm_lote(v) -> str:
    return re.sub(r"[^0-9A-Z]", "", str(v or "").upper())


def _partes_lote_aghu(bruto: str) -> list[str]:
    """Extrai trechos candidatos de um lote do AGHU.

    No AGHU, OPME consignado costuma trazer a medida junto ao lote:
      '(3.5X18) 93220207043' → '93220207043'
      'D 18.0(TGR401S6)'     → 'TGR401S6'
      '(D20.5)0000019782'    → '0000019782'
      '1 220817562'          → '220817562'
    """
    s = str(bruto or "").strip().upper()
    if not s:
        return []
    partes: list[str] = []
    fora = _norm_lote(re.sub(r"\([^)]*\)", " ", s))
    if fora:
        partes.append(fora)
    for dentro in re.findall(r"\(([^)]*)\)", s):
        n = _norm_lote(dentro)
        if n and n not in partes:
            partes.append(n)
    for tok in re.split(r"[\s()/_-]+", s):
        n = _norm_lote(tok)
        if n and n not in partes:
            partes.append(n)
    return partes


def _melhor_ratio_lote(alvo: str, bruto: str) -> float:
    """Maior similaridade entre `alvo` e os trechos de `bruto` (sem penalizar prefixo de medida)."""
    aghu_norm = _norm_lote(bruto)
    if not alvo or not aghu_norm:
        return 0.0
    melhor = difflib.SequenceMatcher(None, alvo, aghu_norm).ratio()
    for p in _partes_lote_aghu(bruto):
        if len(p) >= 4:
            melhor = max(melhor, difflib.SequenceMatcher(None, alvo, p).ratio())
    # Quando a medida veio colada sem parênteses (ex.: '2.75X33MM93150107008'),
    # compara janelas do mesmo tamanho do alvo para não penalizar o prefixo.
    if len(alvo) >= 5 and len(aghu_norm) > len(alvo):
        tam = len(alvo)
        melhor = max(melhor, difflib.SequenceMatcher(None, alvo, aghu_norm[-tam:]).ratio())
        for pos in range(len(aghu_norm) - tam + 1):
            melhor = max(melhor, difflib.SequenceMatcher(None, alvo, aghu_norm[pos:pos + tam]).ratio())
    return melhor


def _buscar_lote_aproximado(
    lote: str,
    val: str,
    qtd: int,
    brutos: dict,
    validades: dict,
    saldos: dict,
    usados_ris: set,
) -> tuple[str | None, int, float]:
    """Busca por aproximação exclusiva para RM de OPME consignado.

    Devolve `(ri_escolhido, nivel, score)`:
      - nivel 1: lote exato dentro/fora de parênteses ou sem zeros à esquerda
      - nivel 2: sufixo/contido ou truncado pelo limite de 20 caracteres do AGHU
      - nivel 3: similaridade textual >= 80% (ou >= 75% com mesma validade)
    """
    alvo = _norm_lote(lote)
    if not alvo:
        return None, 0, 0.0
    alvo_sz = alvo.lstrip("0") or alvo

    candidatos: list[tuple] = []
    for ri, bruto in brutos.items():
        if ri in usados_ris:
            continue
        aghu_norm = _norm_lote(bruto)
        if not aghu_norm:
            continue
        partes = _partes_lote_aghu(bruto)
        partes_sz = {p.lstrip("0") or p for p in partes}
        val_aghu = (validades.get(ri) or "").strip()
        mesma_val = bool(val and val_aghu and val_aghu == val)
        saldo = float(saldos.get(ri) or 0.0)

        nivel, score = 0, 0.0
        # Nível 1: exatamente igual a uma parte isolada (fora/dentro de parênteses ou token)
        if alvo in partes:
            nivel, score = 1, 1.0
        elif len(alvo_sz) >= 4 and alvo_sz in partes_sz:
            nivel, score = 1, 0.99
        # Nível 2: sufixo/contido (ex.: "2.75X33MM93150107009") ou truncado no AGHU (limite 20 chars)
        elif len(alvo) >= 4 and aghu_norm.endswith(alvo):
            nivel, score = 2, 0.98
        elif len(alvo) >= 5 and alvo in aghu_norm:
            nivel, score = 2, 0.95
        elif len(alvo) >= 6 and any(len(p) >= 6 and (alvo.startswith(p) or p in alvo)
                                    and (len(p) / len(alvo)) >= 0.70 for p in partes):
            p_max = max((len(p) for p in partes if len(p) >= 6 and (alvo.startswith(p) or p in alvo)), default=0)
            nivel, score = 2, round(p_max / len(alvo), 3)
        # Nível 3: similaridade aproximada (erro de digitação ou 1-2 caracteres de diferença)
        elif len(alvo) >= 5:
            ratio = _melhor_ratio_lote(alvo, bruto)
            limiar = 0.75 if mesma_val else 0.80
            if ratio >= limiar:
                nivel, score = 3, round(ratio, 3)

        if nivel:
            # Ordenação: menor nível (1 > 2 > 3), maior score, mesma validade,
            # saldo suficiente, validade mais próxima.
            candidatos.append((
                nivel,
                -score,
                not mesma_val,
                saldo < qtd,
                _data_validade(val_aghu),
                ri,
                score,
            ))

    if not candidatos:
        return None, 0, 0.0
    candidatos.sort()
    melhor = candidatos[0]
    return melhor[5], melhor[0], melhor[6]


def _numero(v) -> float:
    try:
        return float(str(v).replace(".", "").replace(",", ".") or 0)
    except ValueError:
        return 0.0


def _achar(mod, pagina, form_id: str):
    for f in pagina.frames:
        try:
            if f.query_selector(mod.sel(form_id)):
                return f
        except Exception:
            continue
    return None


def _esperar_pagina(frame) -> None:
    """Os botões "Gravar" do AGHU recarregam a tela inteira (não é ajax)."""
    try:
        frame.page.wait_for_timeout(400)
        frame.wait_for_load_state("load", timeout=30_000)
    except Exception:
        pass


def _codigo_da_linha(texto_linha: str) -> str:
    m = re.search(r"(?:^|\|)\s*0*(\d+)\s*-\s", texto_linha)
    return m.group(1) if m else ""


def _linhas_itens_geracao(frame) -> list[str]:
    """Códigos já incluídos na RM (tabela de itens da tela de geração)."""
    cods = []
    for linha in _linhas(frame, "#formRequisicaoMaterialItens tbody[id$='resultList_data'] > tr"):
        c = _codigo_da_linha(" | ".join(linha["celulas"]))
        if c:
            cods.append(c)
    return cods


def _data_validade(valor) -> tuple:
    """dd/mm/aaaa → ordenável. Sem data, vai para o fim da fila."""
    m = re.search(r"(\d{1,2})/(\d{1,2})/(\d{2,4})", str(valor or ""))
    if not m:
        return (1, 9999, 12, 31)
    d, mes, a = (int(x) for x in m.groups())
    return (0, a + 2000 if a < 100 else a, mes, d)


def _linha_do_lote(frame, ri_lote) -> list[str]:
    linhas = _linhas(frame, "tbody[id$='tabelaControleValidade:resultList_data'] > "
                            f"tr[data-ri='{ri_lote}']")
    return linhas[0]["celulas"] if linhas else []


def _saldo_do_lote(frame, ri_lote) -> float:
    celulas = _linha_do_lote(frame, ri_lote)
    return _numero(celulas[-1]) if celulas else 0.0


def _lote_da_linha(frame, ri_lote) -> str:
    celulas = _linha_do_lote(frame, ri_lote)
    return celulas[1] if len(celulas) > 1 else "?"


def _quantidade_do_item(mod, frame, ri: str | int, quantidade: int) -> bool:
    """v18.12: Quantidade Entregue na linha do ITEM (sdTable…:resultList:{ri}:qtdeEntregue).

    É esse campo que o AGHU usa para preencher a Quantidade Atendida do lote.
    """
    campo = (frame.query_selector(f'[id$="sdTableItemRequisicaoMaterial:resultList:{ri}:qtdeEntregue"]')
             or frame.query_selector(f"tbody[id$='sdTableItemRequisicaoMaterial:resultList_data'] > "
                                     f"tr[data-ri='{ri}'] input[type=text]"))
    if campo is None or campo.is_disabled():
        return False
    campo.click(click_count=3)
    campo.fill(str(int(quantidade)))
    campo.press("Tab")
    mod.esperar_ajax(frame)
    return True


def mostrar_resumo(mod, at: dict, itens: list[dict]) -> None:
    mod.falar(f"Requisição de material (RM) · prontuário {at.get('prontuario')} · {at.get('paciente') or ''} · "
              f"{at.get('data_br') or ''}")
    mod.falar("-" * 78)
    for n, i in enumerate(itens, 1):
        lotes = ", ".join(f"{l['lote'] or 'sem lote'} val {l.get('validade') or '—'} ({l['quantidade']})" for l in i["lotes"])
        mod.falar(f"{n:>2}. AGHU {i['codigo']:<8} qtd {i['quantidade']:>3}  lotes: {lotes}")
        mod.falar(f"    {(i.get('descricao') or '')[:70]}")
    mod.falar("-" * 78)
    for d in at.get("sem_codigo") or []:
        mod.falar(f"ATENÇÃO: {d} está sem código AGHU no TraceOPME — lance à mão.")


def _conferir_paciente(mod, frame, at: dict, campo: str) -> bool:
    pront_tela = re.sub(r"\D", "", mod.valor_campo(frame, campo) or "")
    pront = re.sub(r"\D", "", str(at.get("prontuario") or ""))
    if pront_tela and pront and not (pront_tela == pront or pront_tela.startswith(pront) or pront.startswith(pront_tela)):
        return mod.sim(f"ATENÇÃO: o prontuário da tela ({pront_tela}) é diferente do TraceOPME ({pront}). "
                       "Continuar assim mesmo?")
    if not pront_tela:
        return mod.sim("A RM na tela ainda não tem paciente vinculado. Continuar assim mesmo?")
    return True


CABECALHO = (("sbCCReq", "CA Requisição"), ("sbCCAplicacao", "CA Aplicação"), ("sbAlmoxarifado", "Almoxarifado"))


def _faltando_cabecalho(mod, frame) -> list[str]:
    """Campos do cabeçalho que não foram ESCOLHIDOS na lista (só digitar não vale no AGHU)."""
    faltam = []
    for base, nome in CABECALHO:
        visivel = mod.valor_campo(frame, f"{base}:{base}:suggestion_input")
        escolhido = mod.valor_campo(frame, f"{base}:{base}:suggestion_hinput")
        if not visivel or not escolhido:
            faltam.append(nome)
    return faltam


def _botao_gravar_item(mod, frame):
    """O botão que inclui o material na RM.

    v18.43.6: na homologação ele tinha id "btGravarItem:button"; na página de
    produção que a Camila capturou (23/11/2026) os botões do formulário de
    itens saem com id gerado pelo JSF (j_idt...). Então: tenta o id conhecido,
    depois o painel que o próprio AGHU nomeia (panelBtAdicionar) e, por fim,
    o botão pelo texto. Assim uma renumeração do JSF não derruba o robô.
    """
    alvo = frame.query_selector(mod.sel("btGravarItem:button"))
    if alvo:
        return alvo
    for seletor in ("#panelBtAdicionar button", "#panelBtAdicionar input[type=submit]"):
        alvo = frame.query_selector(seletor)
        if alvo:
            return alvo
    for texto in ("Gravar", "Adicionar", "Incluir"):
        try:
            loc = frame.locator(f"#formItens button:has-text('{texto}')").first
            if loc.count():
                return loc.element_handle()
        except Exception:
            continue
    return None


def _material_liberado(mod, frame) -> bool:
    campo = frame.query_selector(mod.sel("sbMaterial:sbMaterial:suggestion_input"))
    return bool(campo) and not campo.is_disabled()


# Códigos do cabeçalho da RM por unidade (o que a farmácia usa no AGHU). Unidade sem código
# conhecido: o robô pede para a pessoa escolher aquele campo à mão.
PADRAO_CABECALHO = {
    # CA Requisição fica com a pessoa (ela escolhe à mão).
    "HEMODINAMICA": {"sbCCAplicacao": "31047", "sbAlmoxarifado": "12"},
}


def _codigos_cabecalho(mod, at: dict) -> dict:
    un = mod.norm(at.get("unidade") or "").upper().replace(" ", "")
    for chave, cods in PADRAO_CABECALHO.items():
        if chave in un:
            base = dict(cods)
            break
    else:
        base = {}
    try:  # config.ini [rm] cc_requisicao / cc_aplicacao / almoxarifado sobrepõe
        import configparser
        c = configparser.ConfigParser()
        c.read(mod.PASTA / "config.ini", encoding="utf-8")
        if c.has_section("rm"):
            for chave, campo in (("cc_requisicao", "sbCCReq"), ("cc_aplicacao", "sbCCAplicacao"),
                                 ("almoxarifado", "sbAlmoxarifado")):
                if c["rm"].get(chave, "").strip():
                    base[campo] = c["rm"][chave].strip()
    except Exception:
        pass
    return base


def _botao(frame, dentro: str, texto: str):
    loc = frame.locator(f'[id="{dentro}"] button:has-text("{texto}")')
    return loc.first if loc.count() else None


def _vincular_atendimento(mod, frame, at: dict) -> bool:
    """Prontuário → Buscar → escolhe o atendimento → Selecionar. False = não conseguiu (pessoa faz à mão)."""
    pront = re.sub(r"\D", "", str(at.get("prontuario") or ""))
    buscar = _botao(frame, "selecionaPaciente", "Buscar")
    if not pront or buscar is None:
        return False
    campo = frame.locator(mod.sel("prontuarioEdicao:prontuarioEdicao:inputId"))
    if campo.count() and campo.is_enabled():
        mod.digitar(frame, "prontuarioEdicao:prontuarioEdicao:inputId", pront)
    buscar.click()
    mod.esperar_ajax(frame)
    linhas = frame.locator('[id="tabelaVincularAtendimento:resultList_data"] > tr')
    try:
        linhas.first.wait_for(state="visible", timeout=15_000)
    except Exception:
        _e, outras = mod.mensagens(frame)
        if any("não possui atendimento" in m.lower() for m in outras + _e):
            mod.falar("   ATENÇÃO: o AGHU diz que este paciente NÃO TEM ATENDIMENTO para vincular.")
            mod.falar("   Sem atendimento o AGHU não deixa gravar material com o paciente informado.")
            mod.falar("   Resolva no AGHU (atendimento do procedimento) e vincule à mão: Buscar → Selecionar.")
        else:
            mod.falar("   O AGHU não mostrou a lista de atendimentos do paciente.")
        return False
    ops = []
    for i in range(linhas.count()):
        tds = [re.sub(r"\s+", " ", t).strip() for t in linhas.nth(i).locator(":scope > td").all_inner_texts()]
        tem_radio = linhas.nth(i).locator("input[type=radio]").count() > 0
        if len(tds) >= 4 and tds[1] and tem_radio:
            ops.append((i, tds[1], tds[2], tds[3], tds[4] if len(tds) > 4 else ""))
    if not ops:
        if linhas.count():
            mod.falar("   O AGHU mostra atendimento, mas SEM código e sem opção para selecionar "
                      "(acontece na homologação). Vincule à mão se der, ou teste com outro paciente.")
        else:
            mod.falar("   O paciente não tem atendimento para vincular no AGHU.")
        try:
            fechar = _botao(frame, "modalVincularAtendimentoRM", "Fechar")
            if fechar is not None:
                fechar.click()
                mod.esperar_ajax(frame)
        except Exception:
            pass
        return False
    escolha = ops[0]
    if len(ops) > 1:
        mod.falar("   Atendimentos do paciente no AGHU:")
        for n, (_i, cod, data, unid, orig) in enumerate(ops, 1):
            mod.falar(f"     {n}) {cod} · {data} · {unid} · {orig}")
        resp = mod.perguntar(f"   Número do atendimento para esta RM [1]: ").strip() or "1"
        if not resp.isdigit() or not 1 <= int(resp) <= len(ops):
            return False
        escolha = ops[int(resp) - 1]
    i, cod, data, unid, orig = escolha
    mod.falar(f"   vinculando o atendimento {cod} ({data} · {unid} · {orig})")
    linhas.nth(i).locator("input[type=radio]").check()
    mod.esperar_ajax(frame)
    sel_btn = _botao(frame, "modalVincularAtendimentoRM", "Selecionar")
    if sel_btn is None:
        return False
    try:
        frame.wait_for_function(
            """() => { const b=[...document.querySelectorAll('[id="modalVincularAtendimentoRM"] button')]
                       .find(x => x.innerText.includes('Selecionar')); return b && !b.disabled; }""", timeout=10_000)
    except Exception:
        pass
    sel_btn.click()
    mod.esperar_ajax(frame)
    return True


def _escolher_codigo(mod, frame, base: str, codigo: str) -> bool:
    """Deixa o campo de busca `base` com a opção `codigo` ESCOLHIDA na lista."""
    if mod.valor_campo(frame, f"{base}:{base}:suggestion_hinput").endswith(codigo) and \
            mod.valor_campo(frame, f"{base}:{base}:suggestion_input") == codigo:
        return True
    campo = frame.locator(mod.sel(f"{base}:{base}:suggestion_input"))
    if campo.count() and campo.is_disabled():
        limpar = frame.locator(mod.sel(f"{base}:{base}:sgClear"))
        if not limpar.count():
            return False
        limpar.first.click()
        mod.esperar_ajax(frame)
    ok, _ops = mod.escolher_sugestao(
        frame, base, codigo, lambda ops: next((k for k, (rot, _d) in enumerate(ops) if rot.strip() == codigo), None))
    return ok


def _preencher_cabecalho(mod, frame, at: dict) -> None:
    """O robô vincula o atendimento e escolhe CC/almoxarifado. O que não der, a pessoa faz à mão."""
    mod.falar("Preenchendo o cabeçalho da RM…")
    # v18.12: digitar o prontuário APAGA o CA Requisição (o AGHU dispara sgClear sozinho).
    # Guardo o que a pessoa escolheu para repor depois de vincular o atendimento.
    cods = _codigos_cabecalho(mod, at)
    ja_escolhido = mod.valor_campo(frame, "sbCCReq:sbCCReq:suggestion_input").strip()
    if ja_escolhido and not cods.get("sbCCReq"):
        cods["sbCCReq"] = ja_escolhido
    if _vincular_atendimento(mod, frame, at):
        mod.falar("   atendimento vinculado.")
    else:
        mod.falar("   Não consegui vincular o atendimento sozinho.")
    if ja_escolhido:
        mod.falar(f"   (o AGHU apaga o CA Requisição ao vincular o paciente — vou repor o {ja_escolhido})")
    for base, nome in CABECALHO:   # depois do vínculo (vincular troca o CA Aplicação)
        cod = cods.get(base)
        if not cod:
            continue
        if _escolher_codigo(mod, frame, base, cod):
            mod.falar(f"   {nome}: {cod}")
        else:
            mod.falar(f"   Não consegui escolher {nome} {cod}.")


def _preparar_cabecalho(mod, pagina_atual, at: dict, automatico: bool = True, inicio: bool = True):
    """Robô preenche o cabeçalho; a pessoa confere/completa. Devolve o frame ou None."""
    if inicio:
        mod.esperar_voce("No navegador: faça o login e abra Estoque → Requisição de Material → Nova Requisição "
                         "(tela em branco). NÃO precisa preencher nada: o robô põe o prontuário, vincula o "
                         "atendimento e escolhe CA Aplicação e Almoxarifado; o CA REQUISIÇÃO fica com você "
                         "(escolha na lista antes ou quando eu pedir)")
    tentou = False
    while True:
        frame = _achar(mod, pagina_atual(), "formItens")
        if frame is None:
            mod.esperar_voce("Não achei a tela Geração/Alteração de Requisição de Material. Abra a RM no navegador")
            continue
        if automatico and not tentou:
            tentou = True
            try:
                _preencher_cabecalho(mod, frame, at)
            except Exception as e:  # noqa: BLE001
                mod.falar(f"   Não consegui preencher tudo sozinho ({e.__class__.__name__}).")
            frame = _achar(mod, pagina_atual(), "formItens") or frame
        faltam = _faltando_cabecalho(mod, frame)
        if not faltam and _material_liberado(mod, frame):
            return frame
        if faltam:
            mod.falar(f"   Falta escolher NA LISTA: {', '.join(faltam)}.")
        else:
            mod.falar("   O campo Material ainda está bloqueado.")
        mod.falar("   Faça à mão NESTA ORDEM: prontuário → Buscar → selecione o atendimento → Selecionar; "
                  "só DEPOIS escolha na lista CA Requisição, CA Aplicação e Almoxarifado "
                  "(vincular o paciente apaga o CA Requisição).")
        resp = mod.perguntar("   Arrume na tela e aperte ENTER para eu conferir de novo (ou S para sair): ").upper()
        if resp.startswith("S"):
            return None


def _repor_cabecalho(mod, frame, at: dict, faltam: list[str]) -> bool:
    """v18.50: repõe SÓ o campo que o AGHU perdeu — sem refazer o cabeçalho inteiro."""
    cods = _codigos_cabecalho(mod, at)
    reposto = False
    for base, nome in CABECALHO:
        if nome not in faltam or not cods.get(base):
            continue
        if _escolher_codigo(mod, frame, base, cods[base]):
            mod.falar(f"   repus {nome}: {cods[base]} (o AGHU tinha perdido).")
            reposto = True
    return reposto


SEGUNDOS_LIBERAR_MATERIAL = 20


def _esperar_material(mod, pagina_atual, frame, segundos: int = SEGUNDOS_LIBERAR_MATERIAL):
    """v18.63 — espera o AGHU liberar o campo Material depois de gravar um item.

    Gravar um item recarrega a tela inteira (JSF, não é ajax) e o campo
    Material fica desabilitado enquanto isso. O robô esperava 400 ms e, se
    ainda estivesse bloqueado, já chamava a pessoa para refazer o cabeçalho —
    a cada item. Agora ele espera de verdade, conferindo de 400 em 400 ms.

    Devolve (frame, liberado).
    """
    limite = time.monotonic() + segundos
    while True:
        frame = _achar(mod, pagina_atual(), "formItens") or frame
        if _material_liberado(mod, frame):
            return frame, True
        if time.monotonic() >= limite:
            return frame, False
        try:
            frame.page.wait_for_timeout(400)
        except Exception:
            return frame, False


def _conferir_entre_itens(mod, pagina_atual, at: dict, frame, ja_tem_item: bool = False):
    """v18.50/v18.63 — entre um item e outro o cabeçalho NÃO é refeito.

    Camila (25/11/2026): "tá preenchendo o cabeçalho a cada inserção da
    requisição de material. só precisa uma única vez."
    Camila (03/12/2026): "depois que preenche uma vez, todos os itens são
    adicionados em sequência."

    Antes da v18.50, bastava um campo parecer vazio logo depois de gravar um
    item para o robô refazer o cabeçalho INTEIRO — inclusive buscar o
    prontuário e escolher o atendimento outra vez. Havia um risco sério: ao
    repetir o vínculo o robô podia pegar OUTRO atendimento (um paciente com
    internação e ambulatório no mesmo dia), trocando o atendimento da RM no
    meio do lançamento.

    A v18.50 parou de refazer, mas ainda CONFERIA o cabeçalho inteiro antes de
    cada item, e chamava a pessoa quando algum campo parecia vazio. Na prática
    o AGHU limpa a CA Requisição ao vincular o paciente, e o robô não tem como
    repor esse campo (quem escolhe é a pessoa) — então ele pedia socorro item
    após item, mesmo com a RM funcionando.

    Agora, com um item JÁ na RM, o cabeçalho está provado: a única pergunta é
    se dá para digitar o próximo material. Se o AGHU estiver mesmo faltando
    campo, ele recusa o gravar com "campo obrigatório", e aí sim o robô repõe
    o que falta ou chama a pessoa (ver o laço de `incluir_itens`).
    """
    frame, liberado = _esperar_material(mod, pagina_atual, frame)
    if liberado:
        return frame
    faltam = _faltando_cabecalho(mod, frame)
    if faltam and _repor_cabecalho(mod, frame, at, faltam):
        frame, liberado = _esperar_material(mod, pagina_atual, frame, 8)
        if liberado:
            return frame
    if ja_tem_item:
        # A RM já tem item: não há cabeçalho a refazer, é a tela que não
        # liberou. Pedir o cabeçalho inteiro aqui só confundiria.
        mod.falar(f"   o campo Material não liberou em {SEGUNDOS_LIBERAR_MATERIAL}s.")
        mod.esperar_voce("Deixe a tela pronta para digitar o próximo material e aperte ENTER")
        return _achar(mod, pagina_atual(), "formItens") or frame
    # Nenhum item entrou ainda: aí o cabeçalho é mesmo o suspeito.
    return _preparar_cabecalho(mod, pagina_atual, at, automatico=False, inicio=False)


def incluir_itens(mod, pagina_atual, at: dict, itens: list[dict], parar=lambda: False) -> bool | None:
    """Tela 1 — Geração da RM: inclui material + quantidade. None = parou."""
    frame = _preparar_cabecalho(mod, pagina_atual, at)
    if frame is None:
        return None
    if not _conferir_paciente(mod, frame, at, "prontuarioEdicao:prontuarioEdicao:inputId"):
        return None
    feitos, pulados = [], []
    for it in itens:
        if parar():
            raise KeyboardInterrupt
        cod, qtd = str(it["codigo"]).strip(), int(it["quantidade"])
        mod.falar(f"\n== Material {cod} — qtd {qtd} — {(it.get('descricao') or '')[:60]}")
        for tentativa in range(3):
            frame = _achar(mod, pagina_atual(), "formItens") or frame
            if cod.lstrip("0") in [c.lstrip("0") for c in _linhas_itens_geracao(frame)]:
                mod.falar("   está na RM." if tentativa else "   já está na RM — não incluí de novo.")
                feitos.append(cod)
                break
            # v18.63: com item já na RM, o cabeçalho está provado — a única
            # pergunta entre um item e outro é se o campo Material liberou.
            # Conferir o cabeçalho inteiro aqui fazia o robô pedir socorro a
            # cada item, porque o AGHU limpa a CA Requisição ao vincular o
            # paciente e esse campo é a pessoa quem escolhe.
            if feitos:
                if not _material_liberado(mod, frame):
                    frame = _conferir_entre_itens(mod, pagina_atual, at, frame, ja_tem_item=True)
            elif _faltando_cabecalho(mod, frame) or not _material_liberado(mod, frame):
                frame = _conferir_entre_itens(mod, pagina_atual, at, frame)
            if frame is None:
                return None
            ok, opcoes = mod.escolher_sugestao(
                frame, "sbMaterial", cod,
                lambda ops: next((k for k, (rot, _d) in enumerate(ops) if rot.lstrip("0") == cod.lstrip("0")), None))
            if not ok:
                vistos = ", ".join(r for r, _d in opcoes[:5]) or "nenhum"
                mod.falar(f"   ATENÇÃO: não achei o material {cod} neste almoxarifado (opções: {vistos}). Pulei — lance à mão.")
                pulados.append(cod)
                break
            mod.limpar_mensagens(frame)
            mod.digitar(frame, "qtd:qtd:inputId_input", str(qtd), tab=False)
            botao = _botao_gravar_item(mod, frame)
            if botao is None:
                mod.falar("   não achei o botão que inclui o material na RM.")
                mod.esperar_voce(f"Inclua o material {cod} com quantidade {qtd} à mão e volte aqui")
                frame = _achar(mod, pagina_atual(), "formItens") or frame
                if cod.lstrip("0") in [c.lstrip("0") for c in _linhas_itens_geracao(frame)]:
                    feitos.append(cod)
                else:
                    pulados.append(cod)
                break
            botao.click()
            _esperar_pagina(frame)
            frame = _achar(mod, pagina_atual(), "formItens") or frame
            erros, _o = mod.mensagens(frame)
            if any("atendimento" in e.lower() for e in erros):
                for e in erros:
                    mod.falar(f"   ERRO DO AGHU: {e}")
                mod.falar("   Vou vincular o atendimento do paciente e tentar este material de novo.")
                try:
                    _vincular_atendimento(mod, frame, at)
                except Exception:
                    pass
                continue
            if any("obrigat" in e.lower() for e in erros):
                for e in erros:
                    mod.falar(f"   ERRO DO AGHU: {e}")
                mod.falar("   O AGHU perdeu um campo do cabeçalho. Vou pedir para conferir e tento este material de novo.")
                continue
            if not mod.checar_erros(frame, "gravar item"):
                pulados.append(cod)
                break
            # v18.63: a lista de itens é redesenhada no recarregamento da
            # página. Conferir uma vez só dava "não apareceu" para material que
            # tinha entrado — e aí o robô o dava por pulado.
            entrou = False
            for _ in range(6):
                frame = _achar(mod, pagina_atual(), "formItens") or frame
                if cod.lstrip("0") in [c.lstrip("0") for c in _linhas_itens_geracao(frame)]:
                    entrou = True
                    break
                try:
                    frame.page.wait_for_timeout(500)
                except Exception:
                    break
            if entrou:
                mod.falar(f"   incluído (qtd {qtd}).")
                feitos.append(cod)
            else:
                mod.falar(f"   ATENÇÃO: o {cod} não apareceu nos itens da RM. Confira.")
                pulados.append(cod)
            break
        else:
            mod.falar(f"   Não consegui incluir o {cod} depois de 3 tentativas. Lance à mão.")
            pulados.append(cod)
    mod.falar("\n" + "=" * 78)
    mod.falar(f"Na RM: {len(feitos)} material(is) {', '.join(feitos)}")
    if pulados:
        mod.falar(f"Para conferir / lançar à mão: {', '.join(pulados)}")
    return True


def _esperar_efetivacao(mod, pagina_atual, segundos: int = 240):
    """v18.12: espera a tela "Efetivar Requisição Material" abrir sozinha (sem pedir ENTER).

    No AGHU o caminho é: Confirmar → modal "Sim" → Efetivar. Enquanto a pessoa faz isso,
    o robô fica olhando a tela; assim ela não precisa voltar à janela preta.
    """
    mod.falar("\nAgora NA TELA DO AGHU: clique em CONFIRMAR, depois em SIM e, por fim, em EFETIVAR.")
    mod.falar("Estou esperando a tela “Efetivar Requisição Material” abrir…")
    for _ in range(max(1, segundos // 2)):
        frame = _achar(mod, pagina_atual(), "formControleValidade")
        if frame is not None:
            mod.falar("   tela de efetivação aberta.")
            return frame
        try:
            pagina_atual().wait_for_timeout(2000)
        except Exception:
            break
    while True:
        mod.esperar_voce("Não achei a tela Efetivar Requisição Material. Abra a efetivação da RM")
        frame = _achar(mod, pagina_atual(), "formControleValidade")
        if frame is not None:
            return frame


def marcar_lotes(mod, pagina_atual, itens: list[dict], parar=lambda: False) -> list[str]:
    """Tela 2 — Efetivação: em cada material, marca o lote usado e a quantidade atendida."""
    frame = _esperar_efetivacao(mod, pagina_atual)
    por_codigo = {str(i["codigo"]).lstrip("0"): i for i in itens}
    problemas: list[str] = []
    # v18.67: tudo nesta volta é lido pelo texto e clicado por `locator`. Nada do
    # que vem de uma leitura sobrevive ao próximo ajax do AGHU.
    SEL_ITENS = "tbody[id$='sdTableItemRequisicaoMaterial:resultList_data'] > tr"
    acha_frame = lambda: _achar(mod, pagina_atual(), "formControleValidade") or frame  # noqa: E731
    n_itens = len(_linhas(acha_frame, SEL_ITENS))
    for ri in range(n_itens):
        if parar():
            raise KeyboardInterrupt
        frame = _achar(mod, pagina_atual(), "formControleValidade") or frame
        linha_item = _linhas(frame, f"{SEL_ITENS}[data-ri='{ri}']")
        if not linha_item:
            continue
        cod = _codigo_da_linha(" | ".join(linha_item[0]["celulas"]))
        it = por_codigo.get(cod.lstrip("0"))
        mod.falar(f"\n== Efetivação · material {cod or '?'}")
        if not it:
            mod.falar("   este material não está no TraceOPME para este paciente — deixei para você.")
            continue
        # seleciona o item (o AGHU mostra os lotes dele no Controle de Validade).
        # locator, não handle: o elemento é reencontrado no instante do clique.
        alvo = f"{SEL_ITENS}[data-ri='{ri}'] "
        clicou = False
        for sufixo in (".ui-radiobutton-box", ".ui-chkbox-box", "input[type=radio], input[type=checkbox]"):
            try:
                caixa = frame.locator(alvo + sufixo).first
                if caixa.count():
                    caixa.click(timeout=10_000)
                    clicou = True
                    break
            except Exception as erro:
                if not _e_transitorio(erro):
                    continue
                frame = _achar(mod, pagina_atual(), "formControleValidade") or frame
        if not clicou:
            mod.falar("   não achei onde selecionar este item. Selecione à mão.")
            problemas.append(f"{cod} (selecionar item)")
            continue
        mod.esperar_ajax(frame)
        frame = _achar(mod, pagina_atual(), "formControleValidade") or frame
        mapa, validades, brutos, saldos = {}, {}, {}, {}
        for lr in _linhas(frame, "tbody[id$='tabelaControleValidade:resultList_data'] > tr"):
            tds = lr["celulas"]
            if len(tds) > 3:
                # mesmo lote em duas linhas: fica a de validade igual à do TraceOPME (resolvido abaixo)
                mapa.setdefault(_norm_lote(tds[1]), []).append(lr["ri"])
                validades[lr["ri"]] = tds[3]
                brutos[lr["ri"]] = tds[1]
                saldos[lr["ri"]] = _numero(tds[-1])
        # Busca aproximada APENAS para RM de OPME consignado (no AGHU o lote
        # costuma vir junto com a medida do stent/balão, ex.: '(3.5X18) 93220207043').
        usar_aproximacao = bool(it.get("lote_aproximado")) or (
            getattr(getattr(mod, "ARGS", None), "tipo", "") == "consignado"
        )
        # v18.12 (HAR 16/11): o AGHU preenche a "Quantidade Atendida" do lote sozinho
        # quando a QUANTIDADE ENTREGUE é digitada na LINHA DO ITEM. Então: marca o(s)
        # lote(s) → digita a quantidade do item → só ajusta o lote se houver mais de um.
        marcados = []
        for l in it["lotes"]:
            lote, q, val = l["lote"], int(l["quantidade"]), (l.get("validade") or "").strip()
            candidatos = mapa.get(_norm_lote(lote), []) if lote else []
            ri_lote = next((r for r in candidatos if val and validades.get(r) == val), None) or \
                (candidatos[0] if candidatos else None)
            aprox_nivel, aprox_score = 0, 0.0
            if ri_lote is None and usar_aproximacao and lote:
                ri_lote, aprox_nivel, aprox_score = _buscar_lote_aproximado(
                    lote, val, q, brutos, validades, saldos, {m[0] for m in marcados}
                )
                if ri_lote is not None:
                    aghu_txt = brutos.get(ri_lote) or _lote_da_linha(frame, ri_lote)
                    pct = int(round(aprox_score * 100))
                    mod.falar(f"   lote aproximado (consignado): TraceOPME {lote} → AGHU “{aghu_txt}” "
                              f"(validade {validades.get(ri_lote) or '—'}, correspondência {pct}%).")
                    if aprox_nivel >= 3:
                        problemas.append(f"{cod}: lote {lote} por aproximação ({pct}%) → {aghu_txt}")
            if ri_lote is not None and val and validades.get(ri_lote) and validades[ri_lote] != val:
                mod.falar(f"   ATENÇÃO: lote {lote} — validade no AGHU {validades[ri_lote]}, no TraceOPME {val}. Confira.")
                problemas.append(f"{cod} lote {lote} (validade)")
            if ri_lote is None:
                # v18.12: lote do TraceOPME que não existe no AGHU (lote cadastrado errado,
                # material trocado na ponta…) — o robô pega OUTRO lote para a RM não travar,
                # preferindo um com saldo suficiente, e avisa para a pessoa conferir.
                # v18.43.6 (pedido da Camila, 23/11/2026): "caso o lote não seja
                # encontrado, marcar o que estiver mais próximo de vencer".
                # Entre os que dão conta da quantidade, fica o de validade mais
                # curta; se nenhum der conta, o de validade mais curta mesmo
                # assim — e o aviso de saldo logo abaixo cuida do resto.
                livres = [(r, _saldo_do_lote(frame, r)) for rs in mapa.values() for r in rs
                          if r not in [m[0] for m in marcados]]
                livres.sort(key=lambda x: (x[1] < q, _data_validade(validades.get(x[0]))))
                if not livres:
                    mod.falar(f"   ATENÇÃO: o material não tem nenhum lote no estoque do AGHU. Resolva à mão.")
                    problemas.append(f"{cod} lote {lote or '—'} (sem lote no AGHU)")
                    continue
                ri_lote = livres[0][0]
                outro = _lote_da_linha(frame, ri_lote)
                if it.get("lote_livre"):
                    # v18.59 — caixa padrão (medicamento e material hospitalar).
                    # Camila (30/11/2026): "nesse caso não se preocupa com o lote
                    # escolhido. pode ser qualquer um. o importante é a quantidade."
                    # Aqui não há lote esperado, então escolher não é um problema a
                    # relatar: é o comportamento pedido. Fica só a linha do que foi
                    # marcado, para ela conferir antes de efetivar.
                    mod.falar(f"   lote livre: marquei {outro} (validade "
                              f"{validades.get(ri_lote) or '—'}), o que vence primeiro.")
                else:
                    disp = ", ".join(k for k in mapa if k) or "nenhum"
                    mod.falar(f"   ATENÇÃO: o lote {lote or '(sem lote)'} NÃO existe no AGHU para este material "
                              f"(lotes no AGHU: {disp}).")
                    mod.falar(f"   Marquei o lote {outro} (validade {validades.get(ri_lote) or '—'}), que é o que "
                              f"vence primeiro entre os disponíveis. CONFIRA antes de efetivar.")
                    problemas.append(f"{cod}: lote {lote or '—'} não existe — marquei {outro} "
                                     f"(vence {validades.get(ri_lote) or '—'})")
            base = f"tbody[id$='tabelaControleValidade:resultList_data'] > tr[data-ri='{ri_lote}']"
            saldo = _saldo_do_lote(frame, ri_lote)
            if saldo and saldo < q:
                mod.falar(f"   ATENÇÃO: o lote {lote} tem só {int(saldo)} no AGHU; no TraceOPME são {q}.")
                problemas.append(f"{cod} lote {lote} (saldo)")
            # v18.67: locator (reencontra no clique) no lugar do handle guardado.
            marcado = frame.locator(f"{base} input[type=checkbox]").first
            if not (marcado.count() and marcado.is_checked()):
                caixa_lote = frame.locator(f"{base} .ui-chkbox-box").first
                (caixa_lote if caixa_lote.count() else marcado).click(timeout=10_000)
                mod.esperar_ajax(frame)
                frame = _achar(mod, pagina_atual(), "formControleValidade") or frame
            marcados.append((ri_lote, lote, q, validades.get(ri_lote) or val))

        if not marcados:
            continue

        # quantidade entregue do item (soma dos lotes marcados)
        total = sum(q for _ri, _lote, q, _v in marcados)
        if not _quantidade_do_item(mod, frame, ri, total):
            mod.falar(f"   ATENÇÃO: não achei onde pôr a Quantidade Entregue do material {cod}. Preencha à mão.")
            problemas.append(f"{cod} (quantidade entregue)")
            continue
        frame = _achar(mod, pagina_atual(), "formControleValidade") or frame

        # com mais de um lote o AGHU não tem como repartir sozinho: digita lote a lote
        if len(marcados) > 1:
            for ri_lote, lote, q, _v in marcados:
                base = f"tbody[id$='tabelaControleValidade:resultList_data'] > tr[data-ri='{ri_lote}']"
                campo = frame.query_selector(f"{base} input[type=text]:not([readonly])")
                if campo is None:
                    mod.falar(f"   ATENÇÃO: a Quantidade Atendida do lote {lote} está travada. Preencha à mão.")
                    problemas.append(f"{cod} lote {lote}")
                    continue
                campo.click(click_count=3)
                campo.fill(str(q))
                campo.press("Tab")
                mod.esperar_ajax(frame)
                frame = _achar(mod, pagina_atual(), "formControleValidade") or frame
        if mod.checar_erros(frame, "quantidade"):
            for _ri, lote, q, v in marcados:
                mod.falar(f"   lote {lote} · validade {v or '—'}: {q} marcado(s).")
        else:
            problemas.append(f"{cod} (quantidade)")

    mod.falar("\n" + "=" * 78)
    if problemas:
        mod.falar(f"Para conferir à mão: {'; '.join(problemas)}")
    mod.falar("CONFIRA os lotes e quantidades e clique em EFETIVAR você mesma. O robô não efetiva.")
    return problemas


def lancar(mod, pagina_atual, at: dict, itens: list[dict], parar=lambda: False) -> bool | None:
    if incluir_itens(mod, pagina_atual, at, itens, parar) is None:
        return None
    marcar_lotes(mod, pagina_atual, itens, parar)
    try:
        import os
        if os.environ.get("ROBO_TESTE"):
            f = _achar(mod, pagina_atual(), "formControleValidade")
            print("MOCKLOG", f.evaluate("JSON.stringify(window.LOG || [])") if f else "[]")
    except Exception:
        pass
    mod.esperar_voce("Confira os lotes e as quantidades e clique em EFETIVAR (e depois em Sim) na tela do AGHU")
    return mod.sim("A RM foi EFETIVADA no AGHU?")
