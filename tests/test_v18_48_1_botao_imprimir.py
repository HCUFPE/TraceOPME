# tests/test_v18_48_1_botao_imprimir.py
"""v18.48.1: o botão "Imprimir" da dispensa não fazia nada.

Camila (25/11/2026): "o botão de imprimir não está funcionando."

O link estava marcado com `data-baixar`, que é o mecanismo de download
autenticado da aplicação (PDF, CSV). Só que `/dispensa/{id}/imprimir` não
devolve arquivo nenhum: devolve uma TELA, no envelope de sempre. O clique ia
para o caminho errado e o nada acontecia.

Erro meu, da v18.44, repetido na tela nova da v18.48. Aqui fica o teste para
não voltar: o endereço devolve uma tela e o link é link comum.
"""
import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA
from src.providers.implementations.opme.services import estoque, fluxo
from src.providers.implementations.opme.services import saidas_outros as serv

FARM = "HEMODINAMICA - PDT"
_n = [0]


def _dispensa(usuario="imp481"):
    _n[0] += 1
    cod, lote = f"78994481{_n[0]:06d}", f"IMP481{_n[0]}"
    ok, m = estoque.cadastrar_manual({
        "xProd": "PROTESE PARA OUTRO SERVICO", "codigo_barras": cod,
        "codigo_aghu": f"48148{_n[0]}", "fornecedor": "F", "marca_fabricante": "M",
        "nLote": lote, "dVal": "2031-03-01", "quantidade": "1",
        "tipo_entrada": "aquisicao_propria"}, "almox481")
    assert ok, m
    db.executar("UPDATE unidades SET status = ?, farmacia = ? WHERE nLote = ?",
                (EM_ESTOQUE_FARMACIA, FARM, lote))
    r = fluxo.bipar(operacao="saida_outros", codigo=cod, usuario=usuario,
                    motivo="UTI", farmacia=FARM)
    assert r["ok"], r.get("mensagem")
    return serv.registrar_item(r["item"]["id_unidade"], usuario, "farmacia",
                               farmacia=FARM, destino="UTI")


def test_imprimir_devolve_uma_tela_e_nao_um_arquivo(client, admin_headers):
    id_disp = _dispensa()
    r = client.get(f"/api/farmacia/dispensa/{id_disp}/imprimir", headers=admin_headers)
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json"), (
        "é tela, não arquivo — por isso o link não pode usar o download autenticado")
    corpo = r.json()
    assert corpo["tela"] == "comum/dispensa_avulsa_imprimir.html"
    assert corpo["dados"]["dispensa"]["id_dispensa"] == id_disp


def test_a_folha_sai_tambem_depois_de_finalizada(client, admin_headers):
    id_disp = _dispensa("imp481b")
    assert serv.finalizar(id_disp, "imp481b")[0]
    r = client.get(f"/api/farmacia/dispensa/{id_disp}/imprimir", headers=admin_headers)
    assert r.status_code == 200 and id_disp in r.text and "UTI" in r.text


def test_o_link_de_imprimir_e_link_comum_nas_duas_telas(client):
    for arquivo in ("frontend/src/views/opme/DispensaAvulsa.vue",
                    "frontend/src/views/opme/Bipagem.vue"):
        tela = open(arquivo, encoding="utf-8").read()
        for linha in tela.splitlines():
            if "/imprimir`" in linha and "dispensa" in linha.lower():
                assert "data-baixar" not in linha, f"{arquivo}: {linha.strip()}"


def test_a_folha_tem_o_proprio_botao_de_imprimir(client):
    folha = open("frontend/src/views/opme/DispensaAvulsaImprimir.vue", encoding="utf-8").read()
    assert "window.print()" in folha
