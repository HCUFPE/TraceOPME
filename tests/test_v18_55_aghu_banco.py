# tests/test_v18_55_aghu_banco.py
"""v18.55: consulta direta ao banco do AGHU.

Camila (29/11/2026): "eu tenho acesso a esse banco de dados (...) eu precisava
trazer os dados dos procedimentos pesquisando no banco de dados (...) quando
digitar o prontuário, já trazer o nome da pessoa."

Não dá para alcançar o 10.34.0.92 daqui (fica na rede do hospital), então o
banco do AGHU é imitado: o que se prova aqui é tudo o que está do LADO DE CÁ —
a leitura das consultas, a conversão do resultado, a entrada pelo caminho da
agenda, o que acontece quando o AGHU não responde e, principalmente, que a
senha não vaza.
"""
from datetime import date

import pytest

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import aghu_banco, atendimentos
from src.providers.implementations.opme.utils import hoje_iso

# uma linha como o AGHU devolve: arrays do PostgreSQL, datas, nomes de coluna
LINHA_AGHU = {
    "codigo_cirurgia": 991001, "codigo_unidade_funcional": 12,
    "descricao_unidade_funcional": "HEMODINAMICA - PDT", "sala": "01",
    "dthr_inicio_cirg": None, "dthr_fim_cirg": None, "nro_agenda": 7788,
    "prontuario": 5555001, "nome": "PACIENTE DO TESTE 55", "idade": 61,
    "convenio": "SUS", "regime": "Internação", "lado_cirurgia": "Não se aplica",
    "diagnostico": "I20 - Angina", "especialidade": "HEMODINAMICA",
    "procedimentos": ["123 / 1 - CATETERISMO", "124 / 1 - ANGIOPLASTIA"],
    "opme": ["(ROMP 1) | 23265 - INTRODUTOR FEMORAL N 6,0",
             "(Material Adicionado pelo Usuário) 24870 - INTRODUTOR FEMORAL N 5,0"],
    "equipamentos": None, "componentes_sanguineos": None, "anestesia": "1 - LOCAL",
    "exames": None, "solicitacao_especial": None,
    "medicos": "MPF: DR FULANO", "anestesista": None, "quarto_leito": None,
}


@pytest.fixture()
def aghu_de_mentira(monkeypatch):
    """Finge o banco do AGHU: devolve linhas sem sair da máquina."""
    chamadas = []

    def _falso(nome_sql, *parametros):
        chamadas.append((nome_sql, parametros))
        if nome_sql == "paciente_por_prontuario.sql":
            if parametros[0] == "5555001":
                return [{"prontuario": 5555001, "nome": "PACIENTE DO TESTE 55",
                         "dt_nascimento": date(1965, 3, 14)}]
            return []
        linha = dict(LINHA_AGHU)
        linha["dthr_inicio_cirg"] = f"{parametros[0]} 09:30"
        return [linha]

    monkeypatch.setattr(aghu_banco, "consultar", _falso)
    monkeypatch.setattr(aghu_banco, "configurado", lambda: True)
    return chamadas


# ------------------------------------------------------------ as consultas
def test_as_duas_consultas_estao_em_arquivo(client):
    """A arquitetura do framework manda o SQL morar em arquivo, não no Python."""
    for nome in ("paciente_por_prontuario.sql", "cirurgias_do_dia.sql"):
        assert (aghu_banco.PASTA_SQL / nome).exists(), nome
    paciente = aghu_banco._ler_sql("paciente_por_prontuario.sql")
    assert "agh.aip_pacientes" in paciente and "$1" in paciente
    cirurgias = aghu_banco._ler_sql("cirurgias_do_dia.sql")
    assert "agh.mbc_cirurgias" in cirurgias
    assert "$1::date" in cirurgias, "a data tem de ser parâmetro, não texto colado"


def test_a_consulta_do_paciente_traz_so_o_necessario(client):
    """Dado de paciente que não se usa não deve sair do AGHU."""
    sql = aghu_banco._ler_sql("paciente_por_prontuario.sql")
    # só o SELECT importa aqui; o comentário acima dele fala justamente do que
    # ficou de fora, então não dá para procurar a palavra no arquivo inteiro
    sem_comentarios = "\n".join(l for l in sql.splitlines() if not l.strip().startswith("--"))
    colunas = sem_comentarios.lower().split("select", 1)[1].split("from")[0]
    assert set(c.strip() for c in colunas.split(",")) == {"prontuario", "nome", "dt_nascimento"}


def test_a_consulta_e_so_de_leitura(client):
    """Nenhuma das duas pode escrever no AGHU."""
    for nome in ("paciente_por_prontuario.sql", "cirurgias_do_dia.sql"):
        sql = aghu_banco._ler_sql(nome).upper()
        for proibido in ("INSERT ", "UPDATE ", "DELETE ", "DROP ", "ALTER ", "TRUNCATE "):
            assert proibido not in sql, f"{nome} tem {proibido.strip()}"


# ------------------------------------------------------------ a senha
def test_a_senha_nunca_aparece_na_mensagem(client):
    sujo = ("connection failed: postgresql://usuario_leitura:senha_ficticia_teste@10.0.0.1:5432/dbaghu")
    limpo = aghu_banco._esconder_senha(sujo)
    assert "senha_ficticia_teste" not in limpo
    assert "usuario_leitura" in limpo and "***" in limpo


def test_nao_ha_credencial_no_codigo(client):
    fonte = open("src/providers/implementations/opme/services/aghu_banco.py",
                 encoding="utf-8").read()
    assert "POSTGRES_DSN" in fonte, "a DSN vem do .env"
    for pedaco in ("10.34.0.92", "ugen_integra"):
        assert pedaco not in fonte, f"{pedaco} não pode estar no código"
    sql = aghu_banco._ler_sql("cirurgias_do_dia.sql")
    assert "10.34.0" not in sql


def test_o_dialeto_do_sqlalchemy_vira_dsn_do_asyncpg(client):
    assert aghu_banco._dsn_asyncpg("postgresql+asyncpg://u:p@h:5432/d") == "postgresql://u:p@h:5432/d"
    assert aghu_banco._dsn_asyncpg("postgresql://u:p@h:5432/d") == "postgresql://u:p@h:5432/d"


def test_parametros_sao_convertidos_para_o_tipo_do_asyncpg(client):
    sql_cir = aghu_banco._ler_sql("cirurgias_do_dia.sql")
    assert aghu_banco._ajustar_parametros(sql_cir, ("2026-12-14", "HEMODIN")) == (
        date(2026, 12, 14), "HEMODIN"
    )
    sql_pac = aghu_banco._ler_sql("paciente_por_prontuario.sql")
    assert aghu_banco._ajustar_parametros(sql_pac, ("5555001",)) == (5555001,)


def test_csv_usa_data_padrao_quando_dthr_inicio_vier_vazia(client):
    linhas = [dict(LINHA_AGHU, dthr_inicio_cirg=None)]
    csv = aghu_banco.cirurgias_em_csv(linhas, data_padrao="2026-12-14").decode("utf-8")
    assert "2026-12-14" in csv


# ------------------------------------------------------------ paciente
def test_o_prontuario_traz_o_nome(client, aghu_de_mentira):
    ok, dados = aghu_banco.paciente_por_prontuario("5555001", "camila55")
    assert ok, dados
    assert dados["nome"] == "PACIENTE DO TESTE 55"
    assert dados["nascimento"] == "1965-03-14"


def test_prontuario_com_pontuacao_funciona(client, aghu_de_mentira):
    """Quem digita às vezes põe ponto; o leitor às vezes manda espaço."""
    ok, dados = aghu_banco.paciente_por_prontuario(" 5.555.001 ", "camila55")
    assert ok and dados["nome"] == "PACIENTE DO TESTE 55"


def test_prontuario_que_nao_existe_avisa(client, aghu_de_mentira):
    ok, mensagem = aghu_banco.paciente_por_prontuario("9999999", "camila55")
    assert not ok and "não encontrado" in mensagem


def test_prontuario_vazio_nao_consulta(client, aghu_de_mentira):
    ok, mensagem = aghu_banco.paciente_por_prontuario("", "camila55")
    assert not ok and "Digite" in mensagem
    assert not aghu_de_mentira, "não pode sair consulta para o AGHU sem prontuário"


# ------------------------------------------------------------ agenda
def test_a_agenda_do_aghu_entra_pelo_caminho_de_sempre(client, aghu_de_mentira):
    dia = hoje_iso()
    ok, mensagem = aghu_banco.buscar_e_importar(dia, "camila55")
    assert ok, mensagem
    achados = [a for a in atendimentos.listar(dia) if a["prontuario"] == "5555001"]
    assert achados, "o procedimento do AGHU tem de virar atendimento"
    at = achados[0]
    assert at["paciente"] == "PACIENTE DO TESTE 55"
    assert at["sala"] == "01"
    assert at["procedimento"] == "CATETERISMO; ANGIOPLASTIA"
    assert at["medico"] == "DR FULANO"
    assert "INTRODUTOR FEMORAL" in (at["opme_solicitado"] or ""), at["opme_solicitado"]


def test_importar_duas_vezes_nao_duplica(client, aghu_de_mentira):
    """Quem reimporta o dia não pode ganhar o paciente em dobro."""
    dia = hoje_iso()
    aghu_banco.buscar_e_importar(dia, "camila55")
    quantos = len([a for a in atendimentos.listar(dia) if a["prontuario"] == "5555001"])
    aghu_banco.buscar_e_importar(dia, "camila55")
    assert len([a for a in atendimentos.listar(dia) if a["prontuario"] == "5555001"]) == quantos


def test_o_csv_intermediario_trata_array_e_data(client):
    linhas = [dict(LINHA_AGHU, dthr_inicio_cirg="2026-11-30 09:30")]
    csv = aghu_banco.cirurgias_em_csv(linhas).decode("utf-8")
    assert "prontuario" in csv.splitlines()[0]
    assert "23265 - INTRODUTOR FEMORAL N 6,0; (Material" in csv.replace('"', ''), csv[:400]
    assert "2026-11-30 09:30" in csv


def test_dia_sem_cirurgia_avisa_e_nao_quebra(client, monkeypatch):
    monkeypatch.setattr(aghu_banco, "consultar", lambda *a, **k: [])
    monkeypatch.setattr(aghu_banco, "configurado", lambda: True)
    ok, mensagem = aghu_banco.buscar_e_importar(hoje_iso(), "camila55")
    assert not ok and "não tem cirurgia" in mensagem


# ------------------------------------------------------------ quando falha
def test_sem_configuracao_a_tela_explica(client, monkeypatch):
    monkeypatch.setattr(aghu_banco, "dsn", lambda: "")
    ok, mensagem = aghu_banco.buscar_e_importar(hoje_iso(), "camila55")
    assert not ok and "não está configurado" in mensagem


def test_aghu_fora_do_ar_nao_derruba_a_tela(client, monkeypatch):
    def _explode(*a, **k):
        raise aghu_banco.ErroAghu("O AGHU não respondeu em 25 segundos.")
    monkeypatch.setattr(aghu_banco, "consultar", _explode)
    monkeypatch.setattr(aghu_banco, "configurado", lambda: True)
    ok, mensagem = aghu_banco.buscar_e_importar(hoje_iso(), "camila55")
    assert not ok and "não respondeu" in mensagem
    ok2, mensagem2 = aghu_banco.paciente_por_prontuario("5555001", "camila55")
    assert not ok2 and "não respondeu" in mensagem2


def test_a_falha_fica_registrada_para_consulta(client, monkeypatch):
    def _explode(*a, **k):
        raise aghu_banco.ErroAghu("senha errada em postgresql://u:segredo@h/db")
    monkeypatch.setattr(aghu_banco, "consultar", _explode)
    monkeypatch.setattr(aghu_banco, "configurado", lambda: True)
    aghu_banco.paciente_por_prontuario("5555001", "camila55")
    registros = aghu_banco.ultimas(5)
    assert registros and registros[0]["ok"] == 0
    assert "segredo" not in (registros[0]["mensagem"] or ""), "a senha não pode ir para o registro"


def test_a_tela_de_procedimentos_tem_o_quadro(client, admin_headers):
    r = client.get("/api/procedimentos", headers=admin_headers)
    assert r.status_code == 200
    assert "aghu_banco" in r.json()["dados"]
    tela = open("frontend/src/views/opme/Procedimentos.vue", encoding="utf-8").read()
    assert "Buscar agenda no AGHU" in tela
    assert "paciente-aghu" in tela
    assert "POSTGRES_DSN" in tela, "a tela diz o que falta quando não está configurado"


def test_rotina_automatica_do_aghu_importa_os_dias(client, aghu_de_mentira, monkeypatch):
    monkeypatch.setenv("AGHU_AGENDA_AUTOMATICA", "1")
    monkeypatch.setenv("AGHU_AGENDA_DIAS", "0")
    mensagens = aghu_banco.executar_rotina()
    assert len(mensagens) == 1 and "ok" in mensagens[0]
    sit = aghu_banco.situacao()
    assert sit["automatica"] is True
    assert sit["intervalo_min"] >= 1
    assert sit["ultima_ok"]
