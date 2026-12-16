"""v18.69 — o empenho responde pelo código AGHU, e saldo vencido vale.

Camila (09/12/2026):
  1. "vincular empenhos a partir do código AGHU e não do consignado";
  2. "se o empenho tiver saldo, mesmo fora da vigência, é possível usar o
      saldo. Se tiver mais de um empenho para o mesmo produto, usar o empenho
      de validade mais próxima de encerrar."
"""

from datetime import date, timedelta

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import empenhos
from tests.test_v18_66_conferencia_do_uso import _peca

HOJE = date.today()


def _dia(delta: int) -> str:
    return (HOJE + timedelta(days=delta)).strftime("%d/%m/%Y")


def _empenho(numero: str, *, consignado: str, aghu: str, fim: str = "", quantidade: int = 5,
             fornecedor: str = "MICROPORT SCIENTIFIC VASCULAR BRASIL LTDA.") -> str:
    ok, resultado = empenhos.cadastrar(
        {"numero": numero, "fornecedor": fornecedor, "material": "CATETER BALAO",
         "quantidade_total": quantidade, "valor_unitario": "1000,00",
         "pares": [(consignado, aghu)], "numero_pregao": "90075/2025",
         "vigencia_inicio": _dia(-365), "vigencia_fim": fim}, "farm1")
    assert ok, resultado
    return resultado


def test_casa_pelo_aghu_mesmo_com_consignado_diferente(client):
    """O caso da tela dela: consignado novo, AGHU igual, saldo sobrando ao lado."""
    ide = _empenho("E-AGHU-1", consignado="400085", aghu="401850", fim=_dia(30))
    achado = empenhos.empenho_para_unidade({"codigo_aghu": "401850", "codigo_consignado": "401847"})
    assert achado and achado["id_empenho"] == ide


def test_sem_empenho_para_o_aghu_ainda_vale_o_consignado(client):
    ide = _empenho("E-AGHU-2", consignado="409999", aghu="409999A", fim=_dia(30))
    db.executar("DELETE FROM empenho_aghu WHERE id_empenho = ?", (ide,))
    db.executar("UPDATE empenho_consignado SET codigo_aghu = '' WHERE id_empenho = ?", (ide,))
    achado = empenhos.empenho_para_unidade({"codigo_aghu": "SEM-AGHU", "codigo_consignado": "409999"})
    assert achado and achado["id_empenho"] == ide


def test_saldo_fora_da_vigencia_pode_ser_usado(client):
    vencido = _empenho("E-VENCIDO", consignado="400086", aghu="401851", fim=_dia(-10))
    assert empenhos.buscar(vencido)["vigencia"] == "vencida"
    achado = empenhos.empenho_para_unidade({"codigo_aghu": "401851", "codigo_consignado": ""})
    assert achado and achado["id_empenho"] == vencido, "o saldo vencido não pode ficar parado"


def test_entre_varios_usa_o_que_vence_primeiro(client):
    longe = _empenho("E-LONGE", consignado="400087", aghu="401852", fim=_dia(300))
    perto = _empenho("E-PERTO", consignado="400088", aghu="401852", fim=_dia(5))
    sem_fim = _empenho("E-SEM-FIM", consignado="400089", aghu="401852", fim="")

    achado = empenhos.empenho_para_unidade({"codigo_aghu": "401852", "codigo_consignado": ""})
    assert achado["id_empenho"] == perto, "o saldo em risco sai primeiro"

    ordem = empenhos.empenhos_da_unidade({"codigo_aghu": "401852", "codigo_consignado": ""})
    assert ordem.index(perto) < ordem.index(longe) < ordem.index(sem_fim)


def test_o_vencido_sai_antes_do_vigente(client):
    vigente = _empenho("E-ORD-VIG", consignado="400090", aghu="401853", fim=_dia(60))
    vencido = _empenho("E-ORD-VEN", consignado="400091", aghu="401853", fim=_dia(-3))
    achado = empenhos.empenho_para_unidade({"codigo_aghu": "401853", "codigo_consignado": ""})
    assert achado["id_empenho"] == vencido
    assert vigente  # fica para depois


def test_sem_saldo_pula_para_o_proximo(client):
    zerado = _empenho("E-ZERO", consignado="400092", aghu="401854", fim=_dia(1), quantidade=2)
    bom = _empenho("E-BOM", consignado="400093", aghu="401854", fim=_dia(90))
    for n in range(2):      # zera o saldo, uma peça diferente em cada vínculo
        codigo = f"0789910088100{n}"
        _peca(codigo, aghu="401854", lote=f"LZ{n}")
        db.executar("""INSERT INTO empenho_vinculos (id_vinculo, id_empenho, id_unidade, status, data_vinculo)
                       VALUES (?, ?, (SELECT id_unidade FROM unidades WHERE codigo_barras = ?), 'ativo', ?)""",
                    (f"V-ZERO-{n}", zerado, codigo, db.agora()))
    assert empenhos.buscar(zerado)["saldo"] == 0
    achado = empenhos.empenho_para_unidade({"codigo_aghu": "401854", "codigo_consignado": ""})
    assert achado["id_empenho"] == bom


def test_candidatos_da_tela_vem_pelo_aghu_e_nao_pelo_nome_do_fornecedor(client):
    """O nome do fornecedor chega escrito de jeitos diferentes na NF."""
    ide = _empenho("E-CAND", consignado="400094", aghu="401855", fim=_dia(20),
                   fornecedor="MICROPORT SCIENTIFIC VASCULAR BRASIL LTDA.")
    candidatos = empenhos.candidatos_para_unidade(
        {"codigo_aghu": "401855", "codigo_consignado": "401847", "fornecedor": "Microport Scientific"})
    assert [c["id_empenho"] for c in candidatos] == [ide]


def test_empenho_encerrado_continua_de_fora(client):
    ide = _empenho("E-ENCERRADO", consignado="400095", aghu="401856", fim=_dia(30))
    ok, _ = empenhos.encerrar(ide, "farm1", "saldo devolvido")
    assert ok
    assert empenhos.empenho_para_unidade({"codigo_aghu": "401856", "codigo_consignado": ""}) is None
