# tests/test_v18_48_abrir_a_dispensa.py
"""v18.48: abrir uma dispensa pela tela de saídas.

Camila (25/11/2026): "nessa tabela ter um botão para abrir a dispensa e aí ter
as opções de ajustar, cancelar e imprimir."

Até aqui as opções da dispensa só existiam no quadro da tela de bipagem — e só
para a dispensa que a própria pessoa tinha aberto. Quem chegasse pelo
histórico não tinha como mexer em nada. Agora a tela de saídas lista as
dispensas do período e cada uma abre numa tela própria.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA
from src.providers.implementations.opme.services import estoque, fluxo
from src.providers.implementations.opme.services import saidas_outros as serv

FARM = "HEMODINAMICA - PDT"
_n = [0]


def _unidades(quantas=2, na_farmacia=True):
    _n[0] += 1
    cod, lote = f"78994480{_n[0]:06d}", f"ABR48{_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": "FIO GUIA PARA OUTRO SERVICO", "codigo_barras": cod,
        "codigo_aghu": f"48480{_n[0]}", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": lote, "dVal": "2031-02-01", "quantidade": str(quantas),
        "tipo_entrada": "aquisicao_propria"}, "almox48")
    assert ok, m
    if na_farmacia:
        db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE nLote = ?",
                    (EM_ESTOQUE_FARMACIA, FARM, lote))
    return cod, lote


def _bipar(cod, usuario, destino="HOSPITAL REGIONAL DO AGRESTE"):
    r = fluxo.bipar(operacao="saida_outros", codigo=cod, usuario=usuario,
                    motivo=destino, farmacia=FARM)
    assert r["ok"], r.get("mensagem")
    return (serv.registrar_item(r["item"]["id_unidade"], usuario, "farmacia",
                                farmacia=FARM, destino=destino),
            r["item"]["id_unidade"])


# ------------------------------------------------------------ a lista
def test_a_tela_de_saidas_lista_as_dispensas_do_periodo(client, admin_headers):
    cod, _l = _unidades(2)
    id_disp, _u = _bipar(cod, "abr48a")
    r = client.get("/api/farmacia/saidas-outros", headers=admin_headers)
    assert r.status_code == 200
    dados = r.json()["dados"]
    assert "dispensas" in dados, "a tela precisa trazer as dispensas"
    ids = [x["id_dispensa"] for x in dados["dispensas"]]
    assert id_disp in ids
    linha = next(x for x in dados["dispensas"] if x["id_dispensa"] == id_disp)
    assert linha["qtd_itens"] == 1 and linha["status"] == "aberta"
    assert linha["destino"] == "HOSPITAL REGIONAL DO AGRESTE"


def test_o_filtro_de_destino_tambem_vale_para_as_dispensas(client):
    cod, _l = _unidades(1)
    _bipar(cod, "abr48b", destino="SETOR QUE SO EXISTE NESTE TESTE")
    cod2, _l2 = _unidades(1)
    _bipar(cod2, "abr48c", destino="OUTRO SETOR QUALQUER")
    achadas = serv.listar_dispensas("farmacia", destino="SO EXISTE NESTE TESTE")
    assert achadas and all("SO EXISTE NESTE TESTE" in x["destino"] for x in achadas)


def test_o_filtro_de_periodo_exclui_dispensa_antiga(client):
    cod, _l = _unidades(1)
    id_disp, _u = _bipar(cod, "abr48d")
    db.executar("UPDATE dispensas_avulsas SET aberta_em = ? WHERE id_dispensa = ?",
                ("2020-01-05 09:00:00", id_disp))
    assert id_disp not in [x["id_dispensa"]
                           for x in serv.listar_dispensas("farmacia", de="2026-01-01")]
    assert id_disp in [x["id_dispensa"]
                       for x in serv.listar_dispensas("farmacia", de="2019-01-01",
                                                      ate="2021-01-01")]


# ------------------------------------------------------------ a tela da dispensa
def test_abrir_a_dispensa_traz_itens_e_as_opcoes(client, admin_headers):
    cod, _l = _unidades(2)
    id_disp, _u = _bipar(cod, "abr48e")
    r = client.get(f"/api/farmacia/dispensa/{id_disp}", headers=admin_headers)
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["tela"] == "comum/dispensa_avulsa.html"
    dis = corpo["dados"]["dispensa"]
    assert dis["id_dispensa"] == id_disp
    assert len(dis["itens"]) == 1
    assert dis["pode_cancelar"] and dis["pode_retirar_item"] and dis["pode_finalizar"]


def test_dispensa_que_nao_existe_volta_para_as_saidas(client, admin_headers):
    r = client.get("/api/farmacia/dispensa/DIS-NAO-EXISTE", headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["redirecionar"] == "/farmacia/saidas-outros"


def test_a_acao_volta_para_a_tela_da_dispensa(client, admin_headers):
    """Quem ajusta a partir da tela da dispensa continua nela."""
    cod, _l = _unidades(2)
    id_disp, u1 = _bipar(cod, "abr48f")
    destino = f"/farmacia/dispensa/{id_disp}"
    r = client.post(f"/api/farmacia/dispensa/{id_disp}/retirar-item",
                    data={"id_unidade": u1, "motivo": "bipado por engano", "voltar": destino},
                    headers=admin_headers)
    assert r.status_code == 200
    assert r.json()["redirecionar"] == destino
    assert serv.situacao(id_disp)["qtd_itens"] == 0


def test_sem_voltar_a_acao_continua_indo_para_a_bipagem(client, admin_headers):
    cod, _l = _unidades(1)
    id_disp, _u = _bipar(cod, "abr48g")
    r = client.post(f"/api/farmacia/dispensa/{id_disp}/cancelar",
                    data={"motivo": "cancelando para o teste"}, headers=admin_headers)
    assert r.json()["redirecionar"] == "/bipagem/saida_outros"


def test_voltar_para_fora_do_modulo_e_ignorado(client, admin_headers):
    """O campo do formulário não pode virar desvio para qualquer endereço."""
    cod, _l = _unidades(1)
    id_disp, _u = _bipar(cod, "abr48h")
    r = client.post(f"/api/farmacia/dispensa/{id_disp}/cancelar",
                    data={"motivo": "cancelando para o teste",
                          "voltar": "https://exemplo.invalido/roubo"}, headers=admin_headers)
    assert r.json()["redirecionar"] == "/bipagem/saida_outros"


# ------------------------------------------------------------ almoxarifado
def test_o_almoxarifado_tem_a_mesma_tela(client, admin_headers):
    cod, _l = _unidades(1, na_farmacia=False)
    r = fluxo.bipar(operacao="saida_outros_almox", codigo=cod, usuario="abr48i",
                    motivo="Ambulatório", farmacia="")
    assert r["ok"], r.get("mensagem")
    id_disp = serv.registrar_item(r["item"]["id_unidade"], "abr48i", "almoxarifado",
                                  destino="Ambulatório")
    resp = client.get(f"/api/almoxarifado/dispensa/{id_disp}", headers=admin_headers)
    assert resp.status_code == 200
    assert resp.json()["dados"]["dispensa"]["id_dispensa"] == id_disp
    assert resp.json()["dados"]["base"] == "/almoxarifado"


# ------------------------------------------------------------ a tela
def test_a_tela_de_saidas_tem_o_botao_abrir(client):
    tela = open("frontend/src/views/opme/SaidasOutros.vue", encoding="utf-8").read()
    assert "Dispensas do período" in tela
    assert "/dispensa/${x.id_dispensa}`" in tela
    assert "Dispensar para outros serviços" in tela, "o botão do topo também foi renomeado"


def test_a_tela_da_dispensa_esta_registrada(client):
    telas = open("frontend/src/views/opme/telas.ts", encoding="utf-8").read()
    assert "comum/dispensa_avulsa.html" in telas
    tela = open("frontend/src/views/opme/DispensaAvulsa.vue", encoding="utf-8").read()
    for pedaco in ("retirar-item", "cancelar", "imprimir", "Ajustar esta dispensa"):
        assert pedaco in tela, pedaco
