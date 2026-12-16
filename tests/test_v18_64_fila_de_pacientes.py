# tests/test_v18_64_fila_de_pacientes.py
"""v18.64 — vários pacientes num lançamento só: o robô faz um atrás do outro.

Camila (03/12/2026): "hoje a rm e nota de consumo é individual paciente por
paciente. isso é bom. mas poderia ter uma opção para adicionar todos ou mais de
um paciente ao mesmo tempo. consegue pensar como isso poderia ser melhorado?
isso seria uma segunda opção ao lançamento individual."

Ela escolheu: "Uma RM por paciente, em fila" — e para os três documentos (RM de
OPME, nota de consumo e RM da caixa padrão).

No AGHU cada requisição nasce amarrada a UM atendimento, então não existe uma
RM de vários pacientes. O que a fila poupa é a ida e volta à tela do TraceOPME
entre um paciente e outro e a abertura do AGHU a cada vez: um link só, o robô
abre o navegador uma vez e percorre a fila.

O que esta bateria garante:
  * cada paciente mantém o SEU código e volta sozinho quando grava — um erro no
    meio da fila não contamina os outros, nem "gravado" vira coletivo;
  * paciente que não pode entrar (já lançado, sem item) é PULADO com o motivo
    dito, em vez de impedir a fila inteira;
  * o robô antigo, que não entende fila, ainda lança ao menos o primeiro;
  * o robô novo percorre a fila numa sessão só do navegador e avisa o TraceOPME
    uma vez por paciente.
"""
import base64
import importlib
import json
import sys
from pathlib import Path

import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import atendimentos, caixa_padrao as cp
from src.providers.implementations.opme.services import estoque
from src.providers.implementations.opme.services import nota_consumo as nc
from src.providers.implementations.opme.utils import hoje_iso

RAIZ = Path(__file__).resolve().parents[1]
HEMO = "HEMODINAMICA - PDT"
_n = [0]


def _atendimento(com_uso=True) -> str:
    """Um paciente do dia; com_uso=True deixa um material utilizado nele."""
    _n[0] += 1
    ok, ida = atendimentos.abrir(
        {"prontuario": f"64{_n[0]:05d}", "paciente": f"PACIENTE DA FILA {_n[0]}",
         "unidade": HEMO, "sala": str(6400 + _n[0]), "especialidade": "HEMODINAMICA",
         "data_procedimento": hoje_iso()}, "admin")
    assert ok, ida
    db.executar("UPDATE atendimentos SET sala_aberta_em = ? WHERE id_atendimento = ?",
                (db.agora(), ida))
    if com_uso:
        barras = f"789640000{_n[0]:04d}"
        ok, m = estoque.cadastrar_manual(
            {"xProd": f"MATERIAL DA FILA {_n[0]}", "codigo_barras": barras,
             "codigo_aghu": f"64{_n[0]:04d}", "fornecedor": "F", "marca_fabricante": "M",
             "nLote": f"FILA{_n[0]:04d}", "dVal": "2031-01-01", "quantidade": "1",
             "tipo_entrada": "aquisicao_propria"}, "admin")
        assert ok, m
        db.executar("""UPDATE unidades SET status = 'utilizado', id_atendimento = ?
                       WHERE codigo_barras = ?""", (ida, barras))
    return ida


def _ler(link: str) -> dict:
    b = link.split("lancar/", 1)[1]
    return json.loads(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))


# =============================================================== o link da fila
def test_tres_pacientes_num_link_so(client):
    """Cada um com o seu código; todos marcados como em lançamento."""
    ids = [_atendimento() for _ in range(3)]
    ok, msg, link = nc.iniciar_lote(ids, "farm1", "http://10.1.2.3:8000/", "rm")
    assert ok, msg
    d = _ler(link)
    assert d["k"] == "rm" and d["s"] == "http://10.1.2.3:8000"
    assert [f["c"] for f in d["f"]] == ids
    assert len({f["t"] for f in d["f"]}) == 3, "pacientes dividindo o mesmo código"
    for f in d["f"]:
        assert f["n"] and f["p"], "o robô precisa do prontuário e do nome para mostrar a fila"
    for i in ids:
        assert nc.atendimento(i)["aghu_rm_status"] == "em_lancamento"
    assert "3 paciente(s)" in msg


def test_o_robo_antigo_ainda_lanca_o_primeiro(client):
    """Robô que não conhece `f` lê `c`/`t`/`n` e faz um paciente, em vez de travar."""
    ids = [_atendimento() for _ in range(2)]
    ok, _msg, link = nc.iniciar_lote(ids, "farm1", "http://srv:8000", "consumo")
    assert ok
    d = _ler(link)
    assert d["c"] == ids[0] and d["t"] == d["f"][0]["t"] and d["n"] == d["f"][0]["n"]


def test_cada_paciente_tem_o_seu_codigo_e_volta_sozinho(client, admin_headers):
    """O retorno de um paciente não marca os outros."""
    ids = [_atendimento() for _ in range(3)]
    ok, _m, link = nc.iniciar_lote(ids, "farm1", "http://srv:8000", "rm")
    assert ok
    fichas = {f["c"]: f["t"] for f in _ler(link)["f"]}
    # o código de um paciente não serve para outro
    r = client.get("/api/robo-aghu/consumo",
                   params={"chave": ids[1], "token": fichas[ids[0]], "tipo": "rm"})
    assert r.status_code == 403
    # cada um busca os seus materiais
    for i in ids:
        m = client.get("/api/robo-aghu/consumo", params={"chave": i, "token": fichas[i], "tipo": "rm"}).json()
        assert m["ok"] and m["itens"], m
    # o segundo grava; os outros continuam pendentes
    r = client.post("/api/robo-aghu/retorno",
                    json={"tipo": "rm", "chave": ids[1], "token": fichas[ids[1]], "gravou": True})
    assert r.status_code == 200, r.text
    situacao = [nc.atendimento(i)["aghu_rm_status"] for i in ids]
    assert situacao == ["em_lancamento", "lancada", "em_lancamento"], situacao
    assert nc.atendimento(ids[1])["aghu_rm_lancado_por"] == "farm1"


# ========================================================= quem fica de fora
def test_paciente_ja_lancado_e_pulado_sem_derrubar_a_fila(client):
    ids = [_atendimento() for _ in range(3)]
    nc.marcar(ids[1], "lancada", "farm1", "rm")
    ok, msg, link = nc.iniciar_lote(ids, "farm1", "http://srv:8000", "rm")
    assert ok, msg
    assert [f["c"] for f in _ler(link)["f"]] == [ids[0], ids[2]]
    assert "1 fora da fila" in msg and "já marcado como lançado" in msg
    assert nc.atendimento(ids[1])["aghu_rm_status"] == "lancada", "o pulado foi mexido"


def test_paciente_sem_material_e_pulado_com_o_motivo(client):
    bom, vazio = _atendimento(), _atendimento(com_uso=False)
    ok, msg, link = nc.iniciar_lote([vazio, bom], "farm1", "http://srv:8000", "consumo")
    assert ok, msg
    assert [f["c"] for f in _ler(link)["f"]] == [bom]
    assert "nenhum material com código AGHU" in msg


def test_fila_toda_sem_o_que_lancar_nao_abre_o_robo(client):
    vazios = [_atendimento(com_uso=False) for _ in range(2)]
    ok, msg, link = nc.iniciar_lote(vazios, "farm1", "http://srv:8000", "consumo")
    assert not ok and not link
    assert "Nenhum dos pacientes marcados" in msg


def test_sem_ninguem_marcado_pede_para_marcar(client):
    ok, msg, _l = nc.iniciar_lote([], "farm1", "http://srv:8000", "rm")
    assert not ok and "ao menos um paciente" in msg


def test_ids_repetidos_entram_uma_vez(client):
    a = _atendimento()
    ok, _m, link = nc.iniciar_lote([a, a, a], "farm1", "http://srv:8000", "rm")
    assert ok and [f["c"] for f in _ler(link)["f"]] == [a]


def test_fila_longa_demais_e_recusada(client):
    ok, msg, _l = nc.iniciar_lote([f"X{k}" for k in range(nc.LIMITE_FILA + 1)],
                                  "farm1", "http://srv:8000", "rm")
    assert not ok and f"máximo {nc.LIMITE_FILA}" in msg


def test_servidor_invalido_nao_gera_link(client):
    a = _atendimento()
    ok, msg, link = nc.iniciar_lote([a], "farm1", "10.1.2.3:8000", "rm")
    assert not ok and not link and "servidor" in msg.lower()
    assert nc.atendimento(a)["aghu_rm_status"] == "", "marcou antes de validar o servidor"


# ================================================================= pela rota
def test_a_rota_do_lote(client, admin_headers):
    ids = [_atendimento() for _ in range(2)]
    r = client.post("/api/farmacia/nota-consumo/aghu/lancar-lote", headers=admin_headers,
                    json={"servidor": "http://10.1.2.3:8000", "tipo": "rm", "atendimentos": ids}).json()
    assert r["ok"], r
    assert r["link"].startswith("traceopme-aghu://lancar/")
    assert [f["c"] for f in _ler(r["link"])["f"]] == ids


def test_a_rota_recusa_tipo_estranho_virando_consumo(client, admin_headers):
    a = _atendimento()
    r = client.post("/api/farmacia/nota-consumo/aghu/lancar-lote", headers=admin_headers,
                    json={"servidor": "http://srv:8000", "tipo": "xpto", "atendimentos": [a]}).json()
    assert r["ok"] and _ler(r["link"])["k"] == "consumo"


# ======================================================= fila da caixa padrão
def _com_quantidade(ida: str) -> None:
    caixa = cp.caixas()[0]
    item = cp.itens(caixa["id_caixa"])[0]
    ok, m = cp.salvar_consumo(ida, {item["id_item"]: "3"}, "farm1")
    assert ok, m


def test_a_fila_da_caixa_lista_so_quem_tem_quantidade(client):
    cheio, vazio = _atendimento(com_uso=False), _atendimento(com_uso=False)
    _com_quantidade(cheio)
    agenda = [a for a in atendimentos.listar(data=hoje_iso(), unidade=HEMO)
              if a["id_atendimento"] in (cheio, vazio)]
    fila = cp.fila_do_dia(agenda)
    assert [p["id_atendimento"] for p in fila] == [cheio]
    assert fila[0]["itens"] == 1 and fila[0]["unidades"] == 3
    assert fila[0]["prontuario"] and fila[0]["paciente"]


def test_a_fila_da_caixa_nao_lista_quem_ja_foi_lancado(client):
    ida = _atendimento(com_uso=False)
    _com_quantidade(ida)
    agenda = [a for a in atendimentos.listar(data=hoje_iso(), unidade=HEMO)
              if a["id_atendimento"] == ida]
    assert cp.fila_do_dia(agenda), "não listou quem está pendente"
    nc.marcar(ida, "lancada", "farm1", "caixa")
    agenda = [a for a in atendimentos.listar(data=hoje_iso(), unidade=HEMO)
              if a["id_atendimento"] == ida]
    assert not cp.fila_do_dia(agenda)


def test_a_caixa_padrao_tambem_vai_em_fila(client):
    ids = [_atendimento(com_uso=False) for _ in range(2)]
    for i in ids:
        _com_quantidade(i)
    ok, msg, link = nc.iniciar_lote(ids, "farm1", "http://srv:8000", "caixa")
    assert ok, msg
    d = _ler(link)
    assert d["k"] == "caixa" and [f["c"] for f in d["f"]] == ids
    assert "RM de material hospitalar" in msg   # v18.67: a caixa virou duas RMs
    for i in ids:
        assert nc.atendimento(i)["aghu_caixa_status"] == "em_lancamento"


def test_a_tela_da_caixa_padrao_traz_a_fila(client, admin_headers):
    ida = _atendimento(com_uso=False)
    _com_quantidade(ida)
    r = client.get(f"/api/farmacia/caixa-padrao?data={hoje_iso()}", headers=admin_headers).json()
    assert r["tela"] == "farmacia/caixa_padrao.html"
    assert any(p["id_atendimento"] == ida for p in r["dados"]["fila"]), r["dados"].get("fila")


# ============================================================ o robô na fila
@pytest.fixture()
def robo():
    """O módulo do robô, com os dubles desfeitos no fim (o banco de testes é um só)."""
    sys.path.insert(0, str(RAIZ / "ferramentas" / "robo_nota_aghu"))
    mod = importlib.import_module("robo_nota_aghu")
    rm = importlib.import_module("passos_rm")
    guardado = {n: getattr(mod, n) for n in
                ("baixar_consumo", "perguntar", "sim", "abrir_navegador", "abrir_aghu",
                 "conferir_endereco", "_abrir_url", "falar", "esperar_voce")}
    guardado_rm = {n: getattr(rm, n) for n in ("lancar", "mostrar_resumo", "marcar_lotes")}
    args_antes, retorno_antes = mod.ARGS, mod.RETORNO_FEITO
    yield mod, rm
    for n, v in guardado.items():
        setattr(mod, n, v)
    for n, v in guardado_rm.items():
        setattr(rm, n, v)
    mod.ARGS, mod.RETORNO_FEITO = args_antes, retorno_antes
    sys.path.pop(0)


class _Pagina:
    def is_closed(self):
        return False


class _Contexto:
    pages = [_Pagina()]

    def new_page(self):
        return self.pages[0]


class _Navegador:
    fechado = False

    def new_context(self, **_k):
        return _Contexto()

    def close(self):
        _Navegador.fechado = True


def _montar_fila(mod, fila: list[dict], tipo="rm"):
    """Monta ARGS a partir de um link de fila de verdade (passando por ler_argumentos)."""
    pacotes = {f["c"]: {"ok": True, "atendimento": {"prontuario": f["n"], "paciente": f["p"],
                                                    "unidade": "HEMODINAMICA", "sem_codigo": []},
                        "itens": [{"codigo": "24870", "quantidade": 1, "lotes": []}]}
               for f in fila}
    mod.baixar_consumo = lambda servidor, chave, token, tipo="consumo": pacotes[chave]
    bloco = {"k": tipo, "s": "http://srv:8000", "f": fila, "c": fila[0]["c"], "t": fila[0]["t"],
             "n": fila[0]["n"], "a": "http://aghu.teste/aghu/", "b": ""}
    link = "traceopme-aghu://lancar/" + base64.urlsafe_b64encode(
        json.dumps(bloco).encode()).decode().rstrip("=")
    antes = sys.argv
    sys.argv = ["robo_nota_aghu.py", link]
    try:
        mod.ARGS = mod.ler_argumentos()
    finally:
        sys.argv = antes
    return pacotes


def _rodar_fila(mod, rm, fila, resultado=lambda n, at: True, tipo="rm", vazios=()):
    """Roda main_consumo sem navegador nem AGHU: só a fila e os avisos."""
    pacotes = _montar_fila(mod, fila, tipo)
    for chave in vazios:            # paciente que ficou sem material no meio do caminho
        pacotes[chave]["itens"] = []
    falas, avisos, lancados = [], [], []

    class _Resposta:
        def read(self):
            return b'{"mensagem": "ok"}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def _abrir_url(req, timeout=30):
        avisos.append(json.loads(req.data.decode()))
        return _Resposta()

    def _lancar(_mod, _pagina, at, itens):
        lancados.append(at["prontuario"])
        return resultado(len(lancados), at)

    mod.falar = falas.append
    mod.perguntar = lambda msg: ""
    mod.sim = lambda msg: True
    mod.abrir_navegador = lambda pw, cfg: _Navegador()
    mod.abrir_aghu = lambda pagina, url: None
    mod.conferir_endereco = lambda cfg: "http://aghu.teste/aghu/"
    mod._abrir_url = _abrir_url
    rm.lancar = _lancar
    rm.mostrar_resumo = lambda _mod, _at, _itens: None

    class _Pw:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    import playwright.sync_api
    antes = playwright.sync_api.sync_playwright
    playwright.sync_api.sync_playwright = lambda: _Pw()
    try:
        mod.main_consumo({"navegador": "msedge", "url": "http://aghu.teste/aghu/"})
    finally:
        playwright.sync_api.sync_playwright = antes
    return {"falas": "\n".join(falas), "avisos": avisos, "lancados": lancados, "pacotes": pacotes}


FILA3 = [{"c": "AT-1", "t": "tok1", "n": "1110001", "p": "ANA"},
         {"c": "AT-2", "t": "tok2", "n": "2220002", "p": "BRUNO"},
         {"c": "AT-3", "t": "tok3", "n": "3330003", "p": "CARLA"}]


def test_o_link_da_fila_e_lido_pelo_robo(robo):
    mod, _rm = robo
    _montar_fila(mod, FILA3)
    assert [f["chave"] for f in mod.ARGS.fila] == ["AT-1", "AT-2", "AT-3"]
    assert [f["prontuario"] for f in mod.ARGS.fila] == ["1110001", "2220002", "3330003"]
    assert mod.ARGS.servidor == "http://srv:8000" and mod.ARGS.tipo == "rm"
    assert mod.ARGS.retorno == "http://srv:8000/api/robo-aghu/retorno"


def test_link_de_um_paciente_so_continua_funcionando(robo):
    """Sem `f` no link (lançamento individual), a fila tem um e só um."""
    mod, _rm = robo
    mod.baixar_consumo = lambda *a, **k: {"ok": True, "atendimento": {}, "itens": []}
    bloco = {"k": "consumo", "s": "http://srv:8000", "c": "AT-9", "t": "tok9", "n": "9990009"}
    link = "traceopme-aghu://lancar/" + base64.urlsafe_b64encode(
        json.dumps(bloco).encode()).decode().rstrip("=")
    antes = sys.argv
    sys.argv = ["robo_nota_aghu.py", link]
    try:
        args = mod.ler_argumentos()
    finally:
        sys.argv = antes
    # v18.77 (13/12/2026): cada passo da fila passou a carregar o SEU tipo de
    # documento, para o robô poder percorrer várias RMs numa sessão só do AGHU.
    # Num link de um paciente só, o tipo é o do link e não há rótulo.
    assert args.fila == [{"chave": "AT-9", "token": "tok9", "prontuario": "9990009",
                          "paciente": "", "tipo": "consumo", "rotulo_doc": ""}]


def test_o_robo_percorre_a_fila_numa_sessao_so(robo):
    mod, rm = robo
    r = _rodar_fila(mod, rm, FILA3)
    assert r["lancados"] == ["1110001", "2220002", "3330003"]
    # um aviso por paciente, cada um com o SEU código
    assert [(a["chave"], a["token"], a["gravou"]) for a in r["avisos"]] == [
        ("AT-1", "tok1", True), ("AT-2", "tok2", True), ("AT-3", "tok3", True)]
    assert _Navegador.fechado, "o robô não fechou o navegador no fim"
    assert "FIM DA FILA: 3 gravado(s)" in r["falas"]


def test_um_paciente_com_erro_nao_derruba_os_outros(robo):
    mod, rm = robo

    def resultado(n, _at):
        if n == 2:
            raise RuntimeError("o AGHU recusou a linha")
        return True

    r = _rodar_fila(mod, rm, FILA3, resultado)
    assert r["lancados"] == ["1110001", "2220002", "3330003"], "parou no erro"
    assert [(a["chave"], a["gravou"]) for a in r["avisos"]] == [
        ("AT-1", True), ("AT-2", False), ("AT-3", True)]
    assert "o AGHU recusou a linha" in r["falas"]
    assert "FIM DA FILA: 2 gravado(s)" in r["falas"] and "2220002" in r["falas"]
    assert "continuam pendentes no TraceOPME" in r["falas"]


def test_paciente_sem_item_e_pulado_na_janela_do_robo(robo):
    """O TraceOPME já filtra, mas se chegar um vazio o robô pula e segue a fila."""
    mod, rm = robo
    r = _rodar_fila(mod, rm, FILA3, vazios=["AT-2"])
    assert r["lancados"] == ["1110001", "3330003"]
    assert [(a["chave"], a["gravou"]) for a in r["avisos"]] == [("AT-1", True), ("AT-3", True)]
    assert "sem material para lançar" in r["falas"]
    assert "FIM DA FILA: 2 gravado(s)" in r["falas"]


def test_dois_pacientes_de_verdade_no_simulador_do_aghu(robo):
    """Ponta a ponta no simulador: uma sessão do navegador, duas RMs completas.

    Entre um paciente e outro o robô para e pede a RM NOVA em branco — é o
    único passo manual da fila, e é o que o AGHU exige (cada requisição é de um
    atendimento só). Aqui a "pessoa" abre a RM nova recarregando a tela.
    """
    mod, rm = robo
    MOCK = (RAIZ / "tests" / "fixtures" / "aghu_mock" / "rm_casca_vazia.html").as_uri()
    fila = [{"c": "AT-A", "t": "tokA", "n": "2742016", "p": "ANA"},
            {"c": "AT-B", "t": "tokB", "n": "2750001", "p": "BRUNO"}]
    _montar_fila(mod, fila, "rm")
    avisos, logs = [], []

    class _R:
        def read(self):
            return b'{"mensagem": "ok"}'

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def _nova_rm(pagina):
        """O que a farmácia faz entre um paciente e outro: abrir a RM em branco."""
        pagina.goto(MOCK)
        pagina.wait_for_timeout(250)
        f = next(x for x in pagina.frames if x.query_selector('[id="formItens"]'))
        f.evaluate('fixa("sbCCReq","31011")')    # a CA Requisição é ela quem escolhe

    estado = {}
    mod.falar = lambda *a, **k: None
    mod.perguntar = lambda msg: ("S" if "(S/N)" in msg else "2")

    def _sim(msg):
        if "EFETIVADA" in msg:      # fim de um paciente: guarda o que foi feito nesta RM
            f = next(x for x in estado["pagina"].frames if x.query_selector('[id="formItens"]'))
            logs.append(json.loads(f.evaluate("JSON.stringify(window.LOG || [])")))
        return True

    mod.sim = _sim
    mod.abrir_aghu = lambda pagina, url: _nova_rm(pagina)
    mod.conferir_endereco = lambda cfg: MOCK
    mod._abrir_url = lambda req, timeout=30: (avisos.append(json.loads(req.data.decode())), _R())[1]
    mod.esperar_voce = lambda msg: _nova_rm(estado["pagina"]) if "Nova Requisição" in msg else None
    rm.marcar_lotes = lambda *a, **k: None          # a efetivação é da pessoa
    rm.mostrar_resumo = lambda *a, **k: None

    from playwright.sync_api import sync_playwright as real
    import playwright.sync_api

    class _Nav:
        def __init__(self, nav):
            self._n = nav

        def new_context(self, **k):
            ctx = self._n.new_context(**{x: v for x, v in k.items() if x != "viewport"})
            pagina = ctx.new_page()
            estado["pagina"] = pagina
            ctx.new_page = lambda: pagina
            return ctx

        def close(self):
            self._n.close()

    with real() as pw:
        mod.abrir_navegador = lambda _pw, cfg: _Nav(pw.chromium.launch())
        playwright.sync_api.sync_playwright = lambda: _CM(pw)
        try:
            mod.main_consumo({"navegador": "msedge", "url": MOCK})
        finally:
            playwright.sync_api.sync_playwright = real

    assert [(a["chave"], a["gravou"]) for a in avisos] == [("AT-A", True), ("AT-B", True)]
    # dois cabeçalhos e dois pares de itens, cada RM com os seus
    assert len(logs) >= 2, logs
    for log in logs[-2:]:
        itens = [l for l in log if l[0] == "item"]
        assert [(i[1], i[2]) for i in itens] == [("24870", "1")], itens
        assert any(l[0] == "atd" for l in log), "não vinculou o atendimento nesta RM"


class _CM:
    """Devolve o mesmo playwright já aberto para o `with` do main_consumo."""

    def __init__(self, pw):
        self.pw = pw

    def __enter__(self):
        return self.pw

    def __exit__(self, *a):
        return False


def test_a_recusa_na_pergunta_avisa_o_primeiro_e_nao_abre_o_navegador(robo):
    mod, rm = robo
    _montar_fila(mod, FILA3)
    avisos = []

    class _R:
        def read(self):
            return b"{}"

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    mod.falar = lambda *a, **k: None
    mod.sim = lambda msg: False
    mod._abrir_url = lambda req, timeout=30: (avisos.append(json.loads(req.data.decode())), _R())[1]
    rm.mostrar_resumo = lambda *a, **k: None
    mod.abrir_navegador = lambda *a, **k: pytest.fail("abriu o navegador depois do não")
    mod.main_consumo({"navegador": "msedge", "url": "x"})
    assert [(a["chave"], a["gravou"]) for a in avisos] == [("AT-1", False)]
