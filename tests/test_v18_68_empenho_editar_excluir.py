"""v18.68 — editar e excluir empenho.

Camila (09/12/2026): "na aba de empenhos, eu preciso que tenha a possibilidade
de editar ou excluir empenhos. Pq caso eu erre algum dado ou algum empenho
tenha sido em duplicado, ter as possibilidades de editar e excluir são
importantes."
"""

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import empenhos
from tests.test_v18_66_conferencia_do_uso import _peca


def _novo(numero: str, quantidade: int = 10, **extra) -> str:
    dados = {"numero": numero, "fornecedor": "CROMUS MATERIAIS", "material": "STENT CORONARIO",
             "quantidade_total": quantidade, "valor_unitario": "1500,00",
             "pares": [("400149", "85311")], "numero_pregao": "90069/2025"} | extra
    ok, resultado = empenhos.cadastrar(dados, "farm1")
    assert ok, resultado
    return resultado


def _unidade(codigo: str) -> str:
    """Uma peça de verdade: empenho_vinculos tem chave estrangeira para unidades."""
    _peca(codigo, aghu="85311", lote="LEMP")
    return db.escalar("SELECT id_unidade FROM unidades WHERE codigo_barras = ?", (codigo,))


def _campos(e: dict) -> dict:
    return {"numero": e.get("numero") or "", "fornecedor": e.get("fornecedor") or "",
            "material": e.get("material") or "", "quantidade_total": e.get("quantidade_total"),
            "valor_unitario": str(e.get("valor_unitario") or 0).replace(".", ","),
            "numero_pregao": e.get("numero_pregao") or ""}


def test_editar_corrige_os_dados(client):
    ide = _novo("EMP-EDIT-1", 10)
    e = empenhos.buscar(ide)
    ok, msg = empenhos.editar(ide, _campos(e) | {"quantidade_total": 25,
                                                 "valor_unitario": "1600,50",
                                                 "fornecedor": "CROMUS MATERIAIS MEDICOS"}, "farm1")
    assert ok, msg
    depois = empenhos.buscar(ide)
    assert depois["quantidade_total"] == 25
    assert depois["valor_unitario"] == 1600.50
    assert depois["fornecedor"] == "CROMUS MATERIAIS MEDICOS"
    assert depois["saldo"] == 25


def test_editar_recusa_quantidade_abaixo_do_que_ja_foi_usado(client):
    ide = _novo("EMP-EDIT-2", 10)
    db.executar("""INSERT INTO empenho_vinculos (id_vinculo, id_empenho, id_unidade, status, data_vinculo)
                   VALUES ('V-EDIT-2', ?, ?, 'ativo', ?)""", (ide, _unidade("07899100990001"), db.agora()))
    e = empenhos.buscar(ide)
    ok, msg = empenhos.editar(ide, _campos(e) | {"quantidade_total": 0}, "farm1")
    assert not ok and "maior que zero" in msg
    ok, msg = empenhos.editar(ide, _campos(e) | {"quantidade_total": 1,
                                                 "limite_seguranca": "0"}, "farm1")
    assert ok, msg          # 1 unidade debitada cabe em 1
    ok, msg = empenhos.editar(ide, _campos(e) | {"quantidade_total": 1}, "farm1")
    assert empenhos.buscar(ide)["quantidade_total"] == 1


def test_editar_exige_numero_e_fornecedor(client):
    ide = _novo("EMP-EDIT-3")
    e = empenhos.buscar(ide)
    ok, msg = empenhos.editar(ide, _campos(e) | {"fornecedor": ""}, "farm1")
    assert not ok and "fornecedor" in msg.lower()
    ok, msg = empenhos.editar(ide, _campos(e) | {"numero": "", "numero_pregao": ""}, "farm1")
    assert not ok and "ao menos um número" in msg


def test_excluir_apaga_o_duplicado(client):
    ide = _novo("EMP-DUP")
    ok, msg = empenhos.excluir(ide, "farm1", "lançado em duplicidade")
    assert ok, msg
    assert empenhos.buscar(ide) is None
    assert not db.consultar("SELECT 1 FROM empenho_consignado WHERE id_empenho = ?", (ide,))
    assert not db.consultar("SELECT 1 FROM empenho_aghu WHERE id_empenho = ?", (ide,))


def test_excluir_recusa_empenho_com_consumo(client):
    ide = _novo("EMP-COM-USO")
    db.executar("""INSERT INTO empenho_vinculos (id_vinculo, id_empenho, id_unidade, status, data_vinculo)
                   VALUES ('V-USO', ?, ?, 'ativo', ?)""", (ide, _unidade("07899100990002"), db.agora()))
    ok, msg = empenhos.excluir(ide, "farm1")
    assert not ok
    assert "Encerrar" in msg
    assert empenhos.buscar(ide) is not None, "o histórico do consumo não pode sumir"


def test_vinculo_cancelado_nao_impede_a_exclusao(client):
    ide = _novo("EMP-CANCELADO")
    db.executar("""INSERT INTO empenho_vinculos
                       (id_vinculo, id_empenho, id_unidade, status, data_vinculo, cancelado_em)
                   VALUES ('V-CANC', ?, ?, 'cancelado', ?, ?)""",
                (ide, _unidade("07899100990003"), db.agora(), db.agora()))
    ok, msg = empenhos.excluir(ide, "farm1")
    assert ok, msg


def test_pelas_rotas(client, admin_headers):
    ide = _novo("EMP-ROTA")
    r = client.get(f"/api/consignados/empenhos/{ide}/editar", headers=admin_headers)
    assert r.status_code == 200, r.text
    assert r.json()["dados"]["empenho"]["id_empenho"] == ide

    e = empenhos.buscar(ide)
    r = client.post(f"/api/consignados/empenhos/{ide}/editar", headers=admin_headers,
                    data=_campos(e) | {"quantidade_total": 33}, follow_redirects=False)
    assert r.status_code in (200, 302, 303), r.text
    assert empenhos.buscar(ide)["quantidade_total"] == 33

    r = client.post(f"/api/consignados/empenhos/{ide}/excluir", headers=admin_headers,
                    data={"motivo": "duplicado"}, follow_redirects=False)
    assert r.status_code in (200, 302, 303), r.text
    assert empenhos.buscar(ide) is None
