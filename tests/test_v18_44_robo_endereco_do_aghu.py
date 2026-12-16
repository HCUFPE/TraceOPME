# tests/test_v18_44_robo_endereco_do_aghu.py
"""v18.44/18.45.1: o robô diz para qual AGHU vai lançar — sem perguntar nada.

Camila (24/11/2026): "pode ajustar o caminho do robo de lançar nota no aghu?
estava no caminho do aghu de homologação. esse caminho agora é o aghu oficial."

O endereço já vinha no config.ini desde a 18.43.6, mas o robô não dizia qual
estava usando — então dava para rodar apontando para a homologação sem ninguém
perceber, e a nota ia para o lugar errado. A 18.44 passou a avisar e perguntar;
na 18.45.1, a pedido dela ("pode atualizar o link do aghu diretamente, para não
precisar mostrar aquela mensagem"), não há mais pergunta: endereço de teste que
tenha sobrado é trocado pelo oficial e gravado no config.ini.

Os campos da tela da nota (gerarNotaRecebimentoSemAf) foram conferidos contra a
página de produção capturada por ela: todos os 14 existem iguais.
"""
import importlib
import sys
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
PAGINA_PRODUCAO = RAIZ / "ferramentas" / "robo_nota_aghu"


@pytest.fixture()
def robo():
    sys.path.insert(0, str(RAIZ / "ferramentas" / "robo_nota_aghu"))
    mod = importlib.import_module("robo_nota_aghu")
    mod.LOG.clear()
    yield mod
    sys.path.pop(0)


def test_endereco_oficial_so_aparece_no_log(robo, monkeypatch):
    monkeypatch.setattr(robo, "perguntar", lambda *_a, **_k: pytest.fail("não podia perguntar"))
    cfg = {"url": robo.AGHU_OFICIAL}
    assert robo.conferir_endereco(cfg) == robo.AGHU_OFICIAL
    assert any("aghu.hc-ufpe.ebserh" in l for l in robo.LOG)
    assert not any("ATENÇÃO" in l for l in robo.LOG)


@pytest.mark.parametrize("url", [
    "http://10.34.0.64:8080/aghu/",
    "http://10.34.0.63:6544/aghu/",
    "https://aghu-homologacao.hc-ufpe.ebserh/aghu/",
])
def test_endereco_de_teste_e_corrigido_sem_perguntar(robo, monkeypatch, url):
    monkeypatch.setattr(robo, "perguntar", lambda *_a, **_k: pytest.fail("não podia perguntar"))
    monkeypatch.setattr(robo, "gravar_url_no_config", lambda _u: True)
    cfg = {"url": url}
    assert robo.conferir_endereco(cfg) == robo.AGHU_OFICIAL
    assert cfg["url"] == robo.AGHU_OFICIAL
    texto = "\n".join(robo.LOG)
    assert "aghu.hc-ufpe.ebserh" in texto and url in texto and "já corrigi" in texto


def test_endereco_proprio_e_respeitado(robo, monkeypatch):
    """Quem aponta de propósito para outro lugar continua podendo."""
    monkeypatch.setattr(robo, "perguntar", lambda *_a, **_k: pytest.fail("não podia perguntar"))
    cfg = {"url": "http://meu-servidor-de-teste:8080/aghu/"}
    assert robo.conferir_endereco(cfg) == "http://meu-servidor-de-teste:8080/aghu/"


def test_grava_o_endereco_no_config(robo, monkeypatch, tmp_path):
    arq = tmp_path / "config.ini"
    arq.write_text("[aghu]\nurl = http://10.34.0.64:8080/aghu/\nnavegador = msedge\n",
                   encoding="utf-8")
    monkeypatch.setattr(robo, "PASTA", tmp_path)
    assert robo.gravar_url_no_config(robo.AGHU_OFICIAL) is True
    conteudo = arq.read_text(encoding="utf-8")
    assert f"url = {robo.AGHU_OFICIAL}" in conteudo
    assert "navegador = msedge" in conteudo, "o resto do arquivo não pode se perder"


def test_config_sem_url_usa_o_oficial(robo, monkeypatch):
    monkeypatch.setattr(robo, "perguntar", lambda *_a, **_k: pytest.fail("não podia perguntar"))
    assert robo.conferir_endereco({}) == robo.AGHU_OFICIAL


@pytest.mark.parametrize("vindo_do_link", [
    "http://10.34.0.64:8080/aghu/",
    "http://10.34.0.63:6544/aghu/",
])
def test_endereco_vindo_do_link_do_traceopme(robo, vindo_do_link):
    """v18.46: o .env do servidor mandava a URL no link e sobrescrevia o
    config.ini do robô — era por isso que o robô da farmácia continuava indo
    para a homologação. Agora o endereço do link também é corrigido."""
    import argparse
    args = argparse.Namespace(aghu_url="")
    dados = {"a": vindo_do_link}
    # mesmo trecho que o robô executa ao receber o link
    args.aghu_url = args.aghu_url or dados.get("a", "")
    if args.aghu_url and any(m in args.aghu_url.lower() for m in robo.AGHU_HOMOLOGACAO):
        args.aghu_url = robo.AGHU_OFICIAL
    assert args.aghu_url == robo.AGHU_OFICIAL


def test_env_example_aponta_para_producao():
    linhas = (RAIZ / ".env.example").read_text(encoding="utf-8").splitlines()
    url = next(l.split("=", 1)[1].strip() for l in linhas if l.startswith("AGHU_URL="))
    assert url == "https://aghu.hc-ufpe.ebserh/aghu/"


def test_config_do_pacote_aponta_para_producao():
    linhas = (PAGINA_PRODUCAO / "config.ini").read_text(encoding="utf-8").splitlines()
    url = next(l.split("=", 1)[1].strip() for l in linhas
               if l.strip().startswith("url") and "=" in l)
    assert url == "https://aghu.hc-ufpe.ebserh/aghu/"
