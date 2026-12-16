# tests/test_v18_44_1_instalador_sem_internet.py
"""v18.44.1: instalar o robô num computador sem acesso ao pypi.org.

Camila (24/11/2026), instalando o robô: o pip não resolveu 'pypi.org' (a rede
do hospital barra) e a instalação morreu — inclusive o registro do botão
"Lançar no AGHU", que não depende de internet nenhuma.

Agora o instalador:
  - não baixa nada se os componentes já estiverem no .venv;
  - registra o botão mesmo quando o pip falha, se os componentes existirem;
  - explica as saídas (usar a pasta antiga, copiar o .venv, pôr um proxy);
  - aceita  proxy = http://...  no config.ini.
"""
import importlib
import subprocess
import sys
from pathlib import Path

import pytest

PASTA = Path(__file__).resolve().parents[1] / "ferramentas" / "robo_nota_aghu"


@pytest.fixture()
def inst(monkeypatch):
    sys.path.insert(0, str(PASTA))
    mod = importlib.import_module("instalar")
    importlib.reload(mod)
    monkeypatch.setattr(mod, "registrar_botao", lambda: setattr(mod, "_BOTAO", True))
    mod._BOTAO = False
    yield mod
    sys.path.pop(0)


def _pip_falha(*_a, **_k):
    return subprocess.CompletedProcess([], 1)


def test_nao_baixa_quando_ja_tem(inst, monkeypatch, capsys):
    monkeypatch.setattr(inst, "ja_instalado", lambda: True)
    monkeypatch.setattr(inst.Path, "exists", lambda _self: True)
    monkeypatch.setattr(inst, "instalar_componentes",
                        lambda: pytest.fail("não podia tentar baixar"))
    assert inst.main() == 0
    assert "já estão instalados" in capsys.readouterr().out
    assert inst._BOTAO, "o botão tem de ser religado"


def test_pip_falhou_mas_os_componentes_existem(inst, monkeypatch, capsys):
    """O caso de quem extraiu a atualização por cima: só religar o botão."""
    monkeypatch.setattr(inst.Path, "exists", lambda _self: True)
    chamadas = {"n": 0}

    def ja(_=None):
        chamadas["n"] += 1
        return chamadas["n"] > 1        # a 1ª diz que não tem; depois do erro, tem

    monkeypatch.setattr(inst, "ja_instalado", ja)
    monkeypatch.setattr(inst, "instalar_componentes", lambda: False)
    assert inst.main() == 0
    saida = capsys.readouterr().out
    assert "NÃO FOI POSSÍVEL BAIXAR" in saida and "Failed to resolve" in saida
    assert inst._BOTAO


def test_sem_internet_e_sem_componentes_explica(inst, monkeypatch, capsys):
    monkeypatch.setattr(inst.Path, "exists", lambda _self: True)
    monkeypatch.setattr(inst, "ja_instalado", lambda: False)
    monkeypatch.setattr(inst, "instalar_componentes", lambda: False)
    assert inst.main() == 1
    saida = capsys.readouterr().out
    for pedaco in ("JÁ TEM O ROBÔ EM OUTRA PASTA", "COPIAR DE UM PC QUE JÁ FUNCIONA",
                   "PROXY DA REDE", "proxy = http://"):
        assert pedaco in saida
    assert not inst._BOTAO


def test_proxy_do_config(inst, monkeypatch, tmp_path):
    arq = tmp_path / "config.ini"
    arq.write_text("[aghu]\nurl = https://aghu.hc-ufpe.ebserh/aghu/\n"
                   "proxy = http://proxy.ebserh:8080\n", encoding="utf-8")
    monkeypatch.setattr(inst, "PASTA", tmp_path)
    assert inst.proxy_do_config() == "http://proxy.ebserh:8080"


def test_sem_proxy_no_config(inst, monkeypatch, tmp_path):
    (tmp_path / "config.ini").write_text("[aghu]\nurl = x\n", encoding="utf-8")
    monkeypatch.setattr(inst, "PASTA", tmp_path)
    assert inst.proxy_do_config() == ""


def test_o_proxy_entra_no_comando_do_pip(inst, monkeypatch):
    monkeypatch.setattr(inst, "proxy_do_config", lambda: "http://proxy.ebserh:8080")
    visto = {}

    def fingir(cmd, *_a, **_k):
        visto["cmd"] = cmd
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(inst.subprocess, "run", fingir)
    assert inst.instalar_componentes() is True
    assert "--proxy" in visto["cmd"]
    assert visto["cmd"][visto["cmd"].index("--proxy") + 1] == "http://proxy.ebserh:8080"
