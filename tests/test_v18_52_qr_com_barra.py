# tests/test_v18_52_qr_com_barra.py
"""v18.52: a etiqueta saía sem o QR quando o código tem barra.

Camila (29/11/2026) mandou a tela de impressão: no lugar do QR aparecia o
texto "QR 121902(185154/23)", por cima da descrição do material.

A imagem do QR era pedida por um endereço que levava o código DENTRO do
caminho: `/almoxarifado/qr/<código>.png`. Código de etiqueta tem de tudo —
barra, parêntese, espaço, dois-pontos. Com uma barra, "121902(185154/23)"
vira outro caminho, a imagem responde 404, e o navegador desenha o texto
alternativo esticado no lugar dela, empurrando o resto da etiqueta.

Agora o código vai como PARÂMETRO, onde qualquer caractere é aceito.
"""
from urllib.parse import quote

import pytest

# o que o encodeURIComponent do navegador deixa passar
_SEGURO = "!~*'()"
CODIGOS = ["ABC123", "121902(185154/23)", "LT: 410/25", "A+B&C", "ETIQ 123",
           "(01)07898716352758(17)290531"]


@pytest.mark.parametrize("codigo", CODIGOS)
def test_o_qr_sai_para_qualquer_codigo(client, admin_headers, codigo):
    r = client.get(f"/api/almoxarifado/qr.png?sem_legenda=1&codigo={quote(codigo, safe=_SEGURO)}",
                   headers=admin_headers)
    assert r.status_code == 200, f"{codigo!r} -> {r.status_code}"
    assert r.headers["content-type"].startswith("image/"), codigo
    assert r.content[:4] == b"\x89PNG", "tem de vir um PNG de verdade"


def test_o_caminho_antigo_com_barra_era_mesmo_o_defeito(client, admin_headers):
    """O endereço velho ainda falha para código com barra — por isso ele saiu."""
    velho = f"/api/almoxarifado/qr/{quote('121902(185154/23)', safe=_SEGURO)}.png"
    assert client.get(velho, headers=admin_headers).status_code == 404


def test_o_caminho_antigo_continua_valendo_para_codigo_simples(client, admin_headers):
    """Quem tiver link guardado não fica sem imagem."""
    r = client.get("/api/almoxarifado/qr/ABC123.png", headers=admin_headers)
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"


def test_a_farmacia_tem_a_mesma_rota(client, admin_headers):
    r = client.get(f"/api/farmacia/qr.png?codigo={quote('121902(185154/23)', safe=_SEGURO)}",
                   headers=admin_headers)
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG"


def test_sem_codigo_nao_quebra(client, admin_headers):
    r = client.get("/api/almoxarifado/qr.png", headers=admin_headers)
    assert r.status_code in (200, 400, 404), r.status_code


def test_a_tela_pede_o_qr_por_parametro(client):
    tela = open("frontend/src/views/opme/AlmoxarifadoEtiquetas.vue", encoding="utf-8").read()
    assert "qr.png?sem_legenda=1&codigo=" in tela
    assert "/qr/${encodeURIComponent" not in tela, "o caminho antigo não pode voltar"
    # e o texto alternativo não pode empurrar a etiqueta se algo falhar
    assert 'alt=""' in tela and "flex: 1 1 auto" in tela
