"""Instala o robô do AGHU neste computador (alternativa ao instalar.bat).

Use quando o Windows bloquear o .bat ("Controle de Aplicativo Inteligente"):
  1. Abra esta pasta no Explorador de Arquivos.
  2. Clique na barra de endereço, digite  cmd  e aperte ENTER.
  3. Na janela preta, digite  py instalar.py  e aperte ENTER.

O que faz: cria o ambiente (.venv) aqui, instala playwright e openpyxl e liga o
botão "Lançar no AGHU" do TraceOPME a este robô (protocolo traceopme-aghu, só para
o seu usuário do Windows). O protocolo chama o Python direto — sem arquivo .bat.
"""

from __future__ import annotations

import subprocess
import sys
import venv
from pathlib import Path

PASTA = Path(__file__).resolve().parent
VENV = PASTA / ".venv"
PY = VENV / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")


def passo(msg: str) -> None:
    print(f"\n>> {msg}", flush=True)


def ja_instalado() -> bool:
    """Os componentes já estão neste .venv? (v18.44)

    O instalador tentava instalar sempre, mesmo quando não precisava — e, numa
    rede sem acesso ao pypi.org, isso derrubava a instalação inteira, inclusive
    o registro do botão, que não depende de internet nenhuma.
    """
    if not PY.exists():
        return False
    r = subprocess.run([str(PY), "-c", "import playwright, openpyxl"],
                       capture_output=True)
    return r.returncode == 0


def proxy_do_config() -> str:
    """Proxy da rede, se estiver no config.ini (linha  proxy = http://... )."""
    arq = PASTA / "config.ini"
    if not arq.exists():
        return ""
    for linha in arq.read_text(encoding="utf-8", errors="replace").splitlines():
        if linha.strip().lower().startswith("proxy") and "=" in linha:
            return linha.split("=", 1)[1].strip()
    return ""


def instalar_componentes() -> bool:
    comando = [str(PY), "-m", "pip", "install", "--upgrade", "pip", "playwright", "openpyxl"]
    proxy = proxy_do_config()
    if proxy:
        passo(f"Usando o proxy do config.ini: {proxy}")
        comando = comando[:4] + ["--proxy", proxy] + comando[4:]
    return subprocess.run(comando).returncode == 0


def registrar_botao() -> None:
    """Liga o botão 'Lançar no AGHU' do TraceOPME a este robô. Não usa internet."""
    if sys.platform != "win32":
        return
    passo("Ligando o botão “Lançar no AGHU” do TraceOPME a este robô...")
    import winreg
    comando = f'"{PY}" "{PASTA / "robo_nota_aghu.py"}" --link "%1"'
    base = r"Software\Classes\traceopme-aghu"
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base) as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, "URL:Robo AGHU do TraceOPME")
        winreg.SetValueEx(k, "URL Protocol", 0, winreg.REG_SZ, "")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, base + r"\shell\open\command") as k:
        winreg.SetValueEx(k, "", 0, winreg.REG_SZ, comando)


def explicar_sem_internet() -> None:
    print("""
--------------------------------------------------------------------
 NÃO FOI POSSÍVEL BAIXAR OS COMPONENTES

 O erro acima ("Failed to resolve 'pypi.org'") quer dizer que este
 computador não alcança a internet — é a rede do hospital barrando,
 não um problema do robô.

 Três saídas, da mais simples para a menos:

 1. JÁ TEM O ROBÔ EM OUTRA PASTA NESTE PC?
    Não precisa instalar nada. Extraia a atualização POR CIMA daquela
    pasta (a que tem a subpasta .venv) e rode  py instalar.py  lá.
    Ele vai ver que os componentes já existem e só religar o botão.

 2. COPIAR DE UM PC QUE JÁ FUNCIONA
    Copie a subpasta  .venv  inteira de uma instalação que funcione
    para esta pasta e rode  py instalar.py  de novo.

 3. PROXY DA REDE
    Se a TI informar um proxy, acrescente no config.ini, na seção
    [aghu], uma linha assim:

        proxy = http://usuario:senha@endereco-do-proxy:porta

    e rode o instalador outra vez. (A senha fica só neste arquivo,
    no seu computador.)
--------------------------------------------------------------------""")


def main() -> int:
    print("=" * 62)
    print(" Robô da Nota de Recebimento no AGHU — instalação neste PC")
    print("=" * 62)
    if not PY.exists():
        passo("Criando o ambiente do robô (.venv)...")
        try:
            venv.EnvBuilder(with_pip=True).create(VENV)
        except Exception as e:  # noqa: BLE001
            print(f"\nNão deu para criar o ambiente: {e}")
            return 1

    if ja_instalado():
        passo("Os componentes já estão instalados aqui — nada a baixar.")
    else:
        passo("Instalando os componentes (playwright e openpyxl). Pode levar alguns minutos...")
        if not instalar_componentes():
            explicar_sem_internet()
            if ja_instalado():
                print(" Mas os componentes JÁ estavam aqui: vou só religar o botão.\n")
                registrar_botao()
                print("\nPronto! O botão “Lançar no AGHU” já funciona neste computador.")
                return 0
            return 1

    registrar_botao()
    print("\nPronto! Agora o botão “Lançar no AGHU agora” do TraceOPME abre o robô neste computador.")
    print("Na primeira vez o navegador pergunta se pode abrir: marque “Sempre permitir” e clique em Abrir.")
    print("Se mudar esta pasta de lugar, rode  py instalar.py  de novo.")
    return 0


if __name__ == "__main__":
    codigo = main()
    try:
        input("\nAperte ENTER para fechar...")
    except Exception:
        pass
    sys.exit(codigo)
