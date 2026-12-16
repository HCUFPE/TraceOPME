# tests/test_v18_62_telas_rapidas.py
"""v18.62 — uma conexão de leitura por requisição, em vez de uma por consulta.

Camila (02/12/2026): "é impressão minha ou a aplicação ficou mais lenta?"

Não era impressão. Cada leitura abria a SUA conexão com o SQLite. Uma consulta
sozinha não sente; onde há laço, a conta explode. Medido com 40 pedidos em
aberto e 300 unidades em estoque:

    tela inicial da farmácia .... 280 ms, 323 conexões
    lista de procedimentos ...... 148 ms, 168 conexões

O alerta de solicitações percorria todos os pedidos em aberto chamando
`situacao()` em cada um — e fazia isso TRÊS vezes por tela (o total e depois um
recontar por farmácia). A v18.61 ainda somou a isso o aviso sonoro, que repete
a consulta a cada 20 segundos. Daí a sensação de lentidão.

Agora a requisição inteira empresta uma conexão só para as leituras, e o
alerta é montado com uma consulta em vez de três.

Este arquivo trava as duas coisas pelo que dá para medir sem cronômetro — o
NÚMERO DE CONEXÕES. Tempo em teste varia com a máquina; contagem de conexões,
não. Se alguém reabrir conexão por consulta, ou voltar a recontar o alerta por
farmácia, estes testes reprovam.
"""
import pytest

import src.providers.implementations.opme.db as modulo_db
from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import atendimentos, solicitacoes
from src.providers.implementations.opme.utils import hoje_iso

_n = [0]


@pytest.fixture
def contador(monkeypatch):
    """Conta quantas conexões com o opme.db são abertas."""
    conta = {"n": 0}
    original = modulo_db._conectar_resource

    def espiada():
        conta["n"] += 1
        return original()

    monkeypatch.setattr(modulo_db, "_conectar_resource", espiada)
    return conta


def _pedidos(quantos=12):
    for _ in range(quantos):
        _n[0] += 1
        ok, ida = atendimentos.abrir(
            {"prontuario": f"62{_n[0]:05d}", "paciente": f"PACIENTE {_n[0]}",
             "unidade": "HEMODINAMICA - PDT", "sala": f"{_n[0] % 8 + 1:02d}",
             "especialidade": "HEMODINAMICA", "data_procedimento": hoje_iso()}, "admin")
        assert ok, ida
        linhas = solicitacoes.linhas("hemodinamica")[:4]
        solicitacoes.salvar_formulario(
            ida, "hemodinamica", {str(l["linha"]): 1 for l in linhas}, {}, "sala1")


# ------------------------------------------------- a conexão emprestada
def test_um_bloco_de_leitura_usa_uma_conexao_so(client, contador):
    _pedidos(6)
    contador["n"] = 0
    with db.conexao_de_leitura():
        for _ in range(20):
            db.consultar("SELECT COUNT(*) AS n FROM unidades")
            db.escalar("SELECT COUNT(*) FROM atendimentos")
    assert contador["n"] == 1, f"abriu {contador['n']} conexões para 40 leituras"


def test_sem_o_bloco_cada_leitura_abre_a_sua(client, contador):
    """Fora do bloco nada muda — nenhuma tela antiga depende de conexão nova."""
    contador["n"] = 0
    for _ in range(5):
        db.consultar("SELECT 1 AS um")
    assert contador["n"] == 5


def test_o_bloco_pode_ser_aninhado(client, contador):
    contador["n"] = 0
    with db.conexao_de_leitura():
        with db.conexao_de_leitura():
            db.consultar("SELECT 1 AS um")
        db.consultar("SELECT 1 AS um")
    assert contador["n"] == 1


def test_gravacao_nao_usa_a_conexao_emprestada(client):
    """Escrita continua com conexão própria: um bloco de leitura não pode
    segurar gravação nem enxergar transação pela metade."""
    _n[0] += 1
    chave = f"PERF-{_n[0]}"
    with db.conexao_de_leitura():
        db.executar("INSERT INTO eventos (tipo, data_evento, usuario, observacao) VALUES (?,?,?,?)",
                    ("teste_perf", db.agora(), "t", chave))
        # a leitura seguinte, na conexão emprestada, já enxerga o que foi gravado
        assert db.escalar("SELECT COUNT(*) FROM eventos WHERE observacao = ?", (chave,)) == 1
    assert db.escalar("SELECT COUNT(*) FROM eventos WHERE observacao = ?", (chave,)) == 1


def test_transacao_desfeita_nao_aparece_na_leitura(client):
    """Trava de isolamento: o que foi desfeito não pode ter sido visto."""
    _n[0] += 1
    chave = f"PERF-RB-{_n[0]}"
    with db.conexao_de_leitura():
        with pytest.raises(RuntimeError):
            with db.transacao() as conn:
                conn.execute("INSERT INTO eventos (tipo, data_evento, usuario, observacao) VALUES (?,?,?,?)",
                             ("teste_perf", db.agora(), "t", chave))
                raise RuntimeError("desfaz")
        assert db.escalar("SELECT COUNT(*) FROM eventos WHERE observacao = ?", (chave,)) == 0


# ------------------------------------------------------- as telas, de ponta a ponta
@pytest.mark.parametrize("tela", [
    "/api/farmacia", "/api/farmacia/solicitacoes", "/api/procedimentos",
    "/api/farmacia/alerta-solicitacoes", "/api/almoxarifado",
])
def test_cada_tela_abre_poucas_conexoes(client, admin_headers, contador, tela):
    """Com pedidos em aberto, a tela não pode abrir conexão por pedido.

    O limite é folgado de propósito — o que não pode é CRESCER com o número de
    pedidos. Antes desta versão, estas telas passavam de 150.
    """
    _pedidos(12)
    client.get(tela, headers=admin_headers)      # aquece
    contador["n"] = 0
    r = client.get(tela, headers=admin_headers)
    assert r.status_code == 200
    assert contador["n"] <= 8, f"{tela} abriu {contador['n']} conexões"


def test_a_tela_nao_piora_quando_chegam_mais_pedidos(client, admin_headers, contador):
    """A prova de que o laço acabou: dobrar os pedidos não dobra as conexões."""
    _pedidos(10)
    client.get("/api/farmacia", headers=admin_headers)
    contador["n"] = 0
    client.get("/api/farmacia", headers=admin_headers)
    com_poucos = contador["n"]

    _pedidos(25)
    contador["n"] = 0
    client.get("/api/farmacia", headers=admin_headers)
    com_muitos = contador["n"]
    assert com_muitos == com_poucos, (
        f"{com_poucos} conexões com poucos pedidos e {com_muitos} com muitos: "
        "voltou a abrir conexão por pedido")


# --------------------------------------------- o alerta, montado uma vez só
def test_o_alerta_percorre_os_pedidos_uma_vez_so(client, admin_headers, monkeypatch):
    """Antes: uma passada para o total e mais uma por farmácia. Agora, uma."""
    _pedidos(5)
    from src.helpers.web_helper import render
    chamadas = {"n": 0}
    original = solicitacoes.resumo_para_alerta

    def espiada(unidade=""):
        chamadas["n"] += 1
        return original(unidade)

    monkeypatch.setattr(solicitacoes, "resumo_para_alerta", espiada)

    class R:
        usuario = {"username": "f", "papel": "farmacia"}
        session = {}                       # sem farmácia escolhida: o pior caso
    d = render(R(), "farmacia/hub.html", {}).dados
    assert chamadas["n"] == 1, f"percorreu os pedidos {chamadas['n']} vezes"
    # e a separação por farmácia continua certa, saindo da mesma lista
    total_por_farmacia = sum(x["n"] for x in d.get("pedidos_opme_por_unidade", []))
    assert total_por_farmacia == d["pedidos_opme_abertos"]
