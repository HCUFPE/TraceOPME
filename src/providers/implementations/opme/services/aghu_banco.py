"""v18.55 — consulta direta ao banco do AGHU (PostgreSQL, somente leitura).

Camila (29/11/2026): "eu tenho acesso a esse banco de dados (...) eu precisava
trazer os dados dos procedimentos pesquisando no banco de dados (...) quando
digitar o prontuário, já trazer o nome da pessoa."

Duas consultas, as duas de LEITURA e as duas guardadas em arquivo
(`src/providers/sql/aghu/`), como manda a arquitetura do framework:

* `cirurgias_do_dia.sql` — a agenda cirúrgica do dia. As colunas saem com os
  mesmos nomes do export do AGHU de propósito: assim o resultado entra pelo
  MESMO caminho da agenda em CSV (`atendimentos.importar_agenda_csv`), que já
  sabe não duplicar o que foi importado antes e completar o pedido de OPME.
  Nenhuma regra de importação foi reescrita aqui.
* `paciente_por_prontuario.sql` — o nome do paciente, para a tela preencher
  sozinha quando se digita o prontuário.

SOBRE A SENHA: a DSN vem do `.env` do servidor (`POSTGRES_DSN`) e de lugar
nenhum mais. Não há credencial neste arquivo, e ela nunca é registrada em log
nem devolvida para a tela — nem dentro de mensagem de erro.

SOBRE O DADO DO PACIENTE: a consulta traz só prontuário, nome e nascimento. A
consulta original também devolvia nome da mãe, do pai, sexo e cor; nada disso
é necessário para preencher um nome, e dado de paciente que não se usa é dado
que não deve sair do AGHU.
"""

from __future__ import annotations

import asyncio
import csv
import io
import os
import re
import threading
from datetime import date, datetime, timedelta
from pathlib import Path

from .. import db, log
from ..utils import data_iso, texto

PASTA_SQL = Path(__file__).resolve().parents[3] / "sql" / "aghu"
TEMPO_LIMITE = 25           # segundos: a tela não pode ficar pendurada no AGHU
LIMITE_LINHAS = 5000
_LOCK_SYNC = threading.RLock()

SQL_TABELA = """CREATE TABLE IF NOT EXISTS aghu_consultas (
    id_consulta INTEGER PRIMARY KEY AUTOINCREMENT,
    quando      TEXT NOT NULL,
    consulta    TEXT NOT NULL,          -- cirurgias | paciente
    parametro   TEXT,
    usuario     TEXT,
    ok          INTEGER NOT NULL,
    linhas      INTEGER,
    mensagem    TEXT
)"""


class ErroAghu(Exception):
    """Falha ao falar com o banco do AGHU — já com mensagem para a tela."""


# --------------------------------------------------------------------- conexão
def dsn() -> str:
    return texto(os.getenv("POSTGRES_DSN", ""))


def configurado() -> bool:
    """Há DSN no .env? (não diz que o banco responde — só que foi configurado)"""
    valor = dsn()
    return bool(valor) and "usuario_exemplo" not in valor


def automatica() -> bool:
    """True quando a sincronização periódica direto do banco do AGHU está ligada."""
    return configurado() and texto(os.getenv("AGHU_AGENDA_AUTOMATICA", "1")) == "1"


def intervalo_minutos() -> int:
    try:
        return max(1, int(texto(os.getenv("AGHU_AGENDA_INTERVALO_MIN", "15")) or "15"))
    except ValueError:
        return 15


def dias() -> list[int]:
    saida = []
    for d in texto(os.getenv("AGHU_AGENDA_DIAS", "0,1") or "0,1").split(","):
        try:
            saida.append(int(d.strip()))
        except ValueError:
            pass
    return saida or [0]


def _dsn_asyncpg(valor: str) -> str:
    """O asyncpg quer `postgresql://`; o .env guarda o dialeto do SQLAlchemy."""
    return re.sub(r"^postgresql\+\w+://", "postgresql://", texto(valor))


def _esconder_senha(texto_erro: str) -> str:
    """Nunca deixar a senha vazar para a tela, para o log ou para a auditoria."""
    return re.sub(r"://([^:/@\s]+):[^@\s]*@", r"://\1:***@", texto(texto_erro))


def _ler_sql(nome: str) -> str:
    caminho = PASTA_SQL / nome
    if not caminho.exists():
        raise ErroAghu(f"Consulta {nome} não encontrada no servidor.")
    return caminho.read_text(encoding="utf-8")


def _ajustar_parametros(sql: str, parametros: tuple) -> tuple:
    """Converte strings para o tipo exigido pelo asyncpg conforme o cast no SQL.

    O asyncpg valida os argumentos contra o tipo inferido pelo PostgreSQL
    ($1::date -> datetime.date; $1::integer -> int) e recusa str pura.
    """
    ajustados = []
    for idx, valor in enumerate(parametros, start=1):
        if isinstance(valor, str):
            if re.search(rf"\${idx}::date\b", sql, re.IGNORECASE):
                ajustados.append(date.fromisoformat(valor))
                continue
            if re.search(rf"\${idx}::(?:smallint|integer|int|bigint)\b", sql, re.IGNORECASE):
                ajustados.append(int(valor))
                continue
        ajustados.append(valor)
    return tuple(ajustados)


async def _rodar(sql: str, parametros: tuple) -> list[dict]:
    try:
        import asyncpg                      # noqa: PLC0415 (opcional até configurar)
    except ImportError as e:
        raise ErroAghu(
            "A biblioteca de conexão com o PostgreSQL não está instalada no servidor. "
            "Peça à TI para rodar o instalar.bat desta versão (requirements.txt)."
        ) from e
    conexao = None
    try:
        conexao = await asyncio.wait_for(
            asyncpg.connect(_dsn_asyncpg(dsn())), timeout=TEMPO_LIMITE)
        args = _ajustar_parametros(sql, parametros)
        linhas = await asyncio.wait_for(
            conexao.fetch(sql, *args), timeout=TEMPO_LIMITE)
        return [dict(l) for l in linhas[:LIMITE_LINHAS]]
    except asyncio.TimeoutError as e:
        raise ErroAghu(f"O AGHU não respondeu em {TEMPO_LIMITE} segundos.") from e
    except ErroAghu:
        raise
    except Exception as e:                  # rede, senha, permissão, SQL
        raise ErroAghu(f"Não foi possível consultar o AGHU: {_esconder_senha(str(e))}") from e
    finally:
        if conexao is not None:
            try:
                await conexao.close()
            except Exception:
                pass


def consultar(nome_sql: str, *parametros) -> list[dict]:
    """Roda uma das consultas guardadas. Chamado de dentro de uma thread.

    Os controllers rodam fora do *event loop* (`run_in_threadpool`), então abrir
    um loop próprio aqui é seguro.
    """
    if not configurado():
        raise ErroAghu("O banco do AGHU não está configurado no servidor "
                       "(POSTGRES_DSN no .env).")
    return asyncio.run(_rodar(_ler_sql(nome_sql), parametros))


# ------------------------------------------------------------------- registro
def _registrar(consulta: str, parametro: str, usuario: str, ok: bool,
               linhas: int | None, mensagem: str) -> None:
    try:
        db.executar(SQL_TABELA)
        db.executar(
            """INSERT INTO aghu_consultas (quando, consulta, parametro, usuario, ok, linhas, mensagem)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (db.agora(), consulta, texto(parametro), texto(usuario), 1 if ok else 0,
             linhas, _esconder_senha(mensagem)[:500]))
    except Exception:
        pass            # registro é apoio: nunca derruba a consulta


def ultimas(limite: int = 10) -> list[dict]:
    try:
        db.executar(SQL_TABELA)
        return db.consultar(
            "SELECT * FROM aghu_consultas ORDER BY id_consulta DESC LIMIT ?", (int(limite),))
    except Exception:
        return []


def ultima_ok() -> str:
    """Horário (ISO) da última sincronização de cirurgias bem-sucedida."""
    try:
        db.executar(SQL_TABELA)
        linha = db.consultar_um(
            "SELECT quando FROM aghu_consultas WHERE consulta = 'cirurgias' AND ok = 1 "
            "ORDER BY id_consulta DESC LIMIT 1")
        return texto(linha.get("quando")) if linha else ""
    except Exception:
        return ""


def situacao() -> dict:
    return {
        "configurado": configurado(),
        "automatica": automatica(),
        "intervalo_min": intervalo_minutos(),
        "dias": dias(),
        "ultima_ok": ultima_ok(),
        "ultimas": ultimas(5),
    }


# -------------------------------------------------------------------- paciente
def paciente_por_prontuario(prontuario: str, usuario: str = "") -> tuple[bool, dict | str]:
    """O nome do paciente, para a tela preencher sozinha.

    Devolve (True, {prontuario, nome, nascimento}) ou (False, "motivo").
    """
    pront = re.sub(r"\D", "", texto(prontuario))
    if not pront:
        return False, "Digite o prontuário."
    try:
        linhas = consultar("paciente_por_prontuario.sql", pront)
    except ErroAghu as e:
        _registrar("paciente", pront, usuario, False, None, str(e))
        return False, str(e)
    _registrar("paciente", pront, usuario, True, len(linhas), "")
    if not linhas:
        return False, f"Prontuário {pront} não encontrado no AGHU."
    linha = linhas[0]
    nascimento = linha.get("dt_nascimento")
    return True, {
        "prontuario": texto(linha.get("prontuario")) or pront,
        "nome": texto(linha.get("nome")).strip(),
        "nascimento": nascimento.isoformat() if isinstance(nascimento, (date, datetime))
                      else texto(nascimento),
    }


# ------------------------------------------------------------------- cirurgias
def _valor_csv(v) -> str:
    """Arrays do PostgreSQL viram texto; datas viram ISO."""
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "; ".join(_valor_csv(x) for x in v if x is not None)
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d %H:%M")
    if isinstance(v, date):
        return v.isoformat()
    return texto(v)


def cirurgias_em_csv(linhas: list[dict], data_padrao: str = "") -> bytes:
    """As linhas do AGHU no formato que `importar_agenda_csv` já entende."""
    if not linhas:
        return b""
    saida = io.StringIO()
    escritor = csv.DictWriter(saida, fieldnames=list(linhas[0].keys()), delimiter=";")
    escritor.writeheader()
    for linha in linhas:
        registro = {k: _valor_csv(v) for k, v in linha.items()}
        if data_padrao and "dthr_inicio_cirg" in registro and not registro["dthr_inicio_cirg"]:
            registro["dthr_inicio_cirg"] = data_padrao
        escritor.writerow(registro)
    return saida.getvalue().encode("utf-8")


def buscar_e_importar(dia: str, usuario: str, unidade: str = "") -> tuple[bool, str]:
    """Agenda do dia direto do AGHU, importada pelo caminho de sempre."""
    from . import atendimentos
    data = data_iso(dia)
    if not data:
        return False, "Escolha a data."
    try:
        linhas = consultar("cirurgias_do_dia.sql", data, texto(unidade))
    except ErroAghu as e:
        _registrar("cirurgias", data, usuario, False, None, str(e))
        return False, str(e)
    if not linhas:
        _registrar("cirurgias", data, usuario, True, 0, "nenhuma cirurgia")
        return False, f"O AGHU não tem cirurgia marcada para {data}."
    with _LOCK_SYNC:
        ok, mensagem = atendimentos.importar_agenda_csv(cirurgias_em_csv(linhas, data_padrao=data), usuario)
    _registrar("cirurgias", data, usuario, ok, len(linhas), mensagem)
    log.info(f"agenda do AGHU · dia={data} · linhas={len(linhas)} · ok={ok}", usuario=usuario)
    return ok, mensagem


def executar_rotina(agora: datetime | None = None) -> list[str]:
    """Uma passada da rotina automática: sincroniza os dias configurados no AGHU."""
    if not automatica():
        return []
    if not _LOCK_SYNC.acquire(blocking=False):
        return []
    try:
        agora = agora or datetime.now()
        mensagens = []
        for deslocamento in dias():
            dia = (agora.date() + timedelta(days=deslocamento)).isoformat()
            ok, msg = buscar_e_importar(dia, "rotina-aghu")
            mensagens.append(f"{dia} · {'ok' if ok else 'falhou'} · {msg}")
        return mensagens
    finally:
        _LOCK_SYNC.release()


async def rotina() -> None:
    """Laço periódico iniciado no lifespan do FastAPI quando AGHU_AGENDA_AUTOMATICA=1."""
    from starlette.concurrency import run_in_threadpool

    # Espera curta no boot para não travar a subida (e evita disparo em testes curtos).
    await asyncio.sleep(2)
    if "PYTEST_CURRENT_TEST" in os.environ:
        return
    while True:
        try:
            for m in await run_in_threadpool(executar_rotina):
                print(f"Agenda automática (AGHU): {m}")
        except asyncio.CancelledError:
            raise
        except Exception as erro:  # noqa: BLE001 — nunca derruba a rotina
            print(f"Agenda automática (AGHU): erro {erro.__class__.__name__}: {_esconder_senha(str(erro))}")
        await asyncio.sleep(intervalo_minutos() * 60)
