"""v18.73 — as melhorias do consignado que a Camila listou em 11/12/2026.

Do documento "Melhorias_consignado.docx":

 1a. "preciso que também traga o código master"
 1b. "diminuir a largura da tabela, para não precisar ter a barra" (tela)
  2. "criar uma aba em consignado no qual consolidasse apenas todos os OPME por
      paciente, com os respectivos dados do material (trazer o código master
      tb) e o respectivo número do empenho vinculado. Ter a opção de imprimir"
  3. "Depois que comunica o material vinculado, ele desaparece da lista (...)
      deve ter a lista de todos os materiais vinculados. (...) Depois de
      'comunicado' não faz sentido ter opção de cancelar."
  4. "Depois de comunicado não faz sentido ter o botão de 'marcar como
      comunicado'." (tela)
  5. "onde eu consigo ver a relação de consignados com NF?"
  6. "depois que eu receber a nota fiscal, esse número aparecer na
      identificação do material"
 Extra 1. "trazer o cnpj do fornecedor (...) na lista de origem e destino"

A trava do item 3 foi decidida com ela: o botão some enquanto estiver
comunicado, e volta depois de desmarcar — cumpre a regra sem deixar um engano
sem conserto.
"""
from datetime import date, timedelta

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import empenhos, fluxo
from tests.test_v18_66_conferencia_do_uso import _peca

HOJE = date.today()
_n = [0]


def _dia(delta: int) -> str:
    return (HOJE + timedelta(days=delta)).strftime("%d/%m/%Y")


def _empenho(numero: str, *, aghu: str, fornecedor: str) -> str:
    ok, resultado = empenhos.cadastrar(
        {"numero": numero, "fornecedor": fornecedor, "material": f"MATERIAL {numero}",
         "quantidade_total": 9, "valor_unitario": "1000,00",
         "pares": [(f"C{numero}", aghu)], "numero_pregao": "90075/2025",
         "vigencia_inicio": _dia(-365), "vigencia_fim": _dia(365)}, "camila73")
    assert ok, resultado
    return resultado


def _usar(id_empenho: str, aghu: str, *, atendimento: str = "") -> str:
    _n[0] += 1
    unidade = _peca(f"7891{_n[0]:09d}", aghu=aghu, lote=f"L73{_n[0]}")
    db.executar("UPDATE unidades SET status = 'utilizado', tipo_entrada = 'consignado' "
                "WHERE id_unidade = ?", (unidade,))
    if atendimento:
        db.executar("UPDATE unidades SET id_atendimento = ? WHERE id_unidade = ?",
                    (atendimento, unidade))
    ok, mensagem = empenhos.vincular(unidade, id_empenho, "camila73")
    assert ok, mensagem
    return db.escalar("SELECT id_vinculo FROM empenho_vinculos WHERE id_unidade = ?", (unidade,))


def _com_master(aghu: str, master: str) -> None:
    db.executar(
        "INSERT INTO materiais_mestre (codigo_aghu, descritivo_hospital, codigo_master, atualizado_em) "
        "VALUES (?, ?, ?, ?) ON CONFLICT(codigo_aghu) DO UPDATE SET codigo_master = excluded.codigo_master",
        (aghu, f"DESCRITIVO {aghu}", master, db.agora()))


# ------------------------------------------------- 1a. código master
def test_a_lista_de_empenhos_traz_o_codigo_master(client):
    _com_master("473001", "107588")
    ide = _empenho("E73-MASTER", aghu="473001", fornecedor="FORN A 73")
    por_id = {e["id_empenho"]: e for e in empenhos.listar()}
    assert por_id[ide]["codigos_master"] == ["107588"]


def test_sem_master_na_planilha_a_lista_nao_inventa(client):
    ide = _empenho("E73-SEM-MASTER", aghu="473002", fornecedor="FORN B 73")
    por_id = {e["id_empenho"]: e for e in empenhos.listar()}
    assert por_id[ide]["codigos_master"] == []


def test_o_master_vem_da_planilha_e_nao_de_uma_copia(client):
    """Recarregar a planilha muda o que a lista mostra, sem tocar no empenho."""
    _com_master("473003", "111111")
    ide = _empenho("E73-RECARGA", aghu="473003", fornecedor="FORN C 73")
    _com_master("473003", "222222")
    por_id = {e["id_empenho"]: e for e in empenhos.listar()}
    assert por_id[ide]["codigos_master"] == ["222222"]


# ------------------------------------------------- 2. por paciente
def test_aba_por_paciente_agrupa_e_traz_o_empenho(client):
    _com_master("473010", "900100")
    ide = _empenho("E73-PAC", aghu="473010", fornecedor="FORN D 73")
    from tests.test_v18_66_conferencia_do_uso import _atendimento
    ida = _atendimento()
    _usar(ide, "473010", atendimento=ida)
    _usar(ide, "473010", atendimento=ida)

    grupos = {g["id_atendimento"]: g for g in empenhos.por_paciente()}
    assert grupos[ida]["quantidade"] == 2
    item = grupos[ida]["itens"][0]
    assert item["codigo_master"] == "900100"
    assert item["numero_empenho"] == "E73-PAC"
    assert item["fornecedor"] == "FORN D 73"


def test_o_mesmo_paciente_em_dois_atendimentos_nao_se_mistura(client):
    ide = _empenho("E73-DOIS", aghu="473011", fornecedor="FORN E 73")
    from tests.test_v18_66_conferencia_do_uso import _atendimento
    a, b = _atendimento(), _atendimento()
    _usar(ide, "473011", atendimento=a)
    _usar(ide, "473011", atendimento=b)
    ids = {g["id_atendimento"] for g in empenhos.por_paciente()}
    assert {a, b} <= ids


# ------------------------------------------------- 3 e 5. as listas
def test_comunicar_nao_tira_o_material_do_historico(client):
    """A queixa dela: comunicou, sumiu. Na fila some; no histórico, não."""
    ide = _empenho("E73-HIST", aghu="473020", fornecedor="FORN F 73")
    id_vinculo = _usar(ide, "473020")
    empenhos.marcar_comunicado([id_vinculo], "camila73")

    todos = {v["id_vinculo"] for v in empenhos.vinculados()}
    fila = {v["id_vinculo"] for v in empenhos.vinculados(situacao="a_comunicar")}
    assert id_vinculo in todos, "o histórico tem de guardar tudo"
    assert id_vinculo not in fila, "a fila de trabalho mostra só o que falta"


def test_aba_com_nota_fiscal(client):
    ide = _empenho("E73-NF", aghu="473030", fornecedor="FORN G 73")
    com_nf = _usar(ide, "473030")
    sem_nf = _usar(ide, "473030")
    empenhos.marcar_comunicado([com_nf], "camila73")   # v18.75: a NF vem depois
    empenhos.registrar_nf([com_nf], "70779", "camila73")

    na_aba = {v["id_vinculo"] for v in
              empenhos.vinculados(situacao="nf_recebida", fornecedor="FORN G 73")}
    assert na_aba == {com_nf}
    assert sem_nf not in na_aba


def test_filtros_das_abas(client):
    ide = _empenho("E73-FILTRO", aghu="473040", fornecedor="FORN FILTRO 73")
    outro = _empenho("E73-FILTRO2", aghu="473041", fornecedor="FORN OUTRO 73")
    meu = _usar(ide, "473040")
    _usar(outro, "473041")

    so_meu = {v["id_vinculo"] for v in empenhos.vinculados(fornecedor="FORN FILTRO 73")}
    assert so_meu == {meu}
    # o termo procura por AGHU, paciente, prontuário, master, material e NF
    assert meu in {v["id_vinculo"] for v in empenhos.vinculados(termo="473040")}
    assert meu not in {v["id_vinculo"] for v in empenhos.vinculados(termo="NAO-EXISTE-73")}


def test_cancelados_so_aparecem_quando_pedidos(client):
    ide = _empenho("E73-CANC", aghu="473050", fornecedor="FORN H 73")
    id_vinculo = _usar(ide, "473050")
    empenhos.cancelar_vinculo(id_vinculo, "camila73", "engano")

    assert id_vinculo not in {v["id_vinculo"] for v in empenhos.vinculados()}
    assert id_vinculo in {v["id_vinculo"] for v in empenhos.vinculados(situacao="cancelados")}


def test_pdf_de_cada_aba(client):
    _com_master("473060", "900200")
    ide = _empenho("E73-PDF", aghu="473060", fornecedor="FORN I 73")
    from tests.test_v18_66_conferencia_do_uso import _atendimento
    _usar(ide, "473060", atendimento=_atendimento())

    assert empenhos.pdf_vinculados(fornecedor="FORN I 73")[:4] == b"%PDF"
    assert empenhos.pdf_vinculados(fornecedor="FORN I 73", agrupar_por_paciente=True)[:4] == b"%PDF"
    # Sem itens não se gera um PDF vazio — a tela avisa e não baixa nada.
    # (filtrado por este fornecedor, que não tem nenhuma NF registrada)
    assert empenhos.pdf_vinculados(fornecedor="FORN I 73", situacao="nf_recebida") is None


# ------------------------------------------------- 3. a trava do cancelar
def test_comunicado_nao_cancela(client):
    ide = _empenho("E73-TRAVA", aghu="473070", fornecedor="FORN J 73")
    id_vinculo = _usar(ide, "473070")
    empenhos.marcar_comunicado([id_vinculo], "camila73")

    ok, mensagem = empenhos.cancelar_vinculo(id_vinculo, "camila73", "engano")
    assert not ok
    assert "desmarque a comunicação" in mensagem
    assert empenhos.buscar_vinculo(id_vinculo)["status"] == "ativo"


def test_desmarcou_volta_a_poder_cancelar(client):
    """A saída combinada: desmarca, aí cancela."""
    ide = _empenho("E73-TRAVA2", aghu="473071", fornecedor="FORN K 73")
    id_vinculo = _usar(ide, "473071")
    empenhos.marcar_comunicado([id_vinculo], "camila73")
    empenhos.marcar_comunicado([id_vinculo], "camila73", comunicado=False)

    ok, _ = empenhos.cancelar_vinculo(id_vinculo, "camila73", "engano")
    assert ok
    assert empenhos.buscar_vinculo(id_vinculo)["status"] == "cancelado"


def test_com_nf_nao_cancela_nem_desmarcando(client):
    ide = _empenho("E73-TRAVA3", aghu="473072", fornecedor="FORN L 73")
    id_vinculo = _usar(ide, "473072")
    empenhos.marcar_comunicado([id_vinculo], "camila73")
    empenhos.registrar_nf([id_vinculo], "70779", "camila73")

    ok, mensagem = empenhos.cancelar_vinculo(id_vinculo, "camila73", "engano")
    assert not ok and "70779" in mensagem


def test_sem_comunicacao_cancela_como_sempre(client):
    ide = _empenho("E73-TRAVA4", aghu="473073", fornecedor="FORN M 73")
    id_vinculo = _usar(ide, "473073")
    ok, mensagem = empenhos.cancelar_vinculo(id_vinculo, "camila73", "engano")
    assert ok and "saldo do empenho volta" in mensagem


# ------------------------------------------------- 6 e Extra 1. a ficha
def test_a_nf_do_consignado_na_ficha(client):
    ide = _empenho("E73-FICHA", aghu="473080", fornecedor="FORN N 73")
    id_vinculo = _usar(ide, "473080")
    unidade = db.escalar("SELECT id_unidade FROM empenho_vinculos WHERE id_vinculo = ?",
                         (id_vinculo,))

    assert empenhos.nf_do_consignado(unidade) is None, "sem NF, nada a mostrar"
    empenhos.marcar_comunicado([id_vinculo], "camila73")
    empenhos.registrar_nf([id_vinculo], "70779", "camila73")
    nf = empenhos.nf_do_consignado(unidade)
    assert nf["numero"] == "70779" and nf["por"] == "camila73"
    assert nf["empenho"] == "E73-FICHA" and nf["fornecedor"] == "FORN N 73"


def test_o_cnpj_do_fornecedor_vem_da_nota(client):
    db.executar(
        "INSERT INTO notas_fiscais (chave_nf, numero_nf, fornecedor, fornecedor_cnpj, "
        "data_importacao, usuario) VALUES (?, ?, ?, ?, ?, ?)",
        ("CHAVE73", "70779", "SELLMED", "08862233000105", db.agora(), "camila73"))
    assert fluxo.cnpj_do_fornecedor({"chave_nf": "CHAVE73"}) == "08862233000105"


def test_sem_nota_nao_ha_cnpj(client):
    """Cadastro manual não tem nota — e a ficha não deve inventar um CNPJ."""
    assert fluxo.cnpj_do_fornecedor({"chave_nf": ""}) == ""
    assert fluxo.cnpj_do_fornecedor({"chave_nf": "CHAVE-QUE-NAO-EXISTE"}) == ""


# ------------------------------------------------- a 18.71 continua de pé
def test_a_leitura_da_etiqueta_nao_regrediu(client):
    """A Camila pediu: "sem perder a correção que fizemos de leitura".

    As duas grafias do mesmo GTIN continuam sendo o mesmo código.
    """
    from src.providers.implementations.opme import busca
    assert set(busca.chaves_de_comparacao("6949450401408")) & \
           set(busca.chaves_de_comparacao("06949450401408"))
