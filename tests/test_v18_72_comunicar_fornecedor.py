"""v18.72 — acompanhar o empenho pelo uso, e comunicar o fornecedor.

Camila (10/12/2026), duas coisas:

  1. "dá pra ordenar o empenho pelo o que está sendo utilizado. ou pode sugerir
      uma alternativa de como acompanhar os empenhos que estão sendo utilizados."

  2. "na aba dos materiais vinculados, pode ter um checkbox do lado de
      'comunicação com fornecedor', pq toda vez que um material é utilizado, em
      seguida é preciso comunicar para o fornecedor para solicitar a NF de
      compra. (...) tem que ter uma opção de filtro daqueles que ainda que
      faltam comunicação."

POR QUE A ORDEM IMPORTAVA. No banco de produção, naquele dia, havia 22
empenhos cadastrados e 20 nunca tinham recebido um único uso. A ordem antiga
(situação, depois data do empenho) deixava o único que andava no meio de vinte
linhas paradas, todas com a mesma cara — "6 de 6", "8 de 8", "20 de 20".

POR QUE A MARCA FICA NO VÍNCULO. Um uso é um item a pedir ao fornecedor. Mas o
trabalho não é feito por empenho: vai um e-mail por FORNECEDOR, com vários
itens. Por isso existe `por_fornecedor`, e por isso a tela de trabalho é uma só
para todos os empenhos.

E O CICLO SÓ FECHA COM A NOTA. Comunicar não é o fim — o fim é a NF chegar. Até
ela chegar, o hospital tem material no paciente, saldo de empenho debitado e
nada faturado. Daí o segundo estado.
"""
from datetime import date, timedelta

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import empenhos
from tests.test_v18_66_conferencia_do_uso import _peca

HOJE = date.today()
_n = [0]


def _dia(delta: int) -> str:
    return (HOJE + timedelta(days=delta)).strftime("%d/%m/%Y")


def _empenho(numero: str, *, aghu: str, fornecedor: str, quantidade: int = 5) -> str:
    ok, resultado = empenhos.cadastrar(
        {"numero": numero, "fornecedor": fornecedor, "material": f"MATERIAL {numero}",
         "quantidade_total": quantidade, "valor_unitario": "1000,00",
         "pares": [(f"C{numero}", aghu)], "numero_pregao": "90075/2025",
         "vigencia_inicio": _dia(-365), "vigencia_fim": _dia(365)}, "camila72")
    assert ok, resultado
    return resultado


def _usar(id_empenho: str, aghu: str, *, dias_atras: int = 0) -> str:
    """Um uso vinculado ao empenho — é isso que vira item a comunicar."""
    _n[0] += 1
    unidade = _peca(f"7899{_n[0]:09d}", aghu=aghu, lote=f"L72{_n[0]}")
    db.executar("UPDATE unidades SET status = 'utilizado', tipo_entrada = 'consignado' "
                "WHERE id_unidade = ?", (unidade,))
    ok, mensagem = empenhos.vincular(unidade, id_empenho, "camila72")
    assert ok, mensagem
    id_vinculo = db.escalar(
        "SELECT id_vinculo FROM empenho_vinculos WHERE id_unidade = ?", (unidade,))
    if dias_atras:
        quando = (HOJE - timedelta(days=dias_atras)).isoformat() + "T10:00:00"
        db.executar("UPDATE empenho_vinculos SET data_vinculo = ? WHERE id_vinculo = ?",
                    (quando, id_vinculo))
    return id_vinculo


# ------------------------------------------------- 1. acompanhar pelo uso
def test_quem_tem_uso_vem_antes_de_quem_nunca_andou(client):
    """O problema dela: o empenho que anda fica escondido entre os parados."""
    parado = _empenho("E72-PARADO", aghu="472001", fornecedor="FORN A 72")
    andando = _empenho("E72-ANDA", aghu="472002", fornecedor="FORN B 72")
    _usar(andando, "472002")

    ordem = [e["id_empenho"] for e in empenhos.listar()]
    assert ordem.index(andando) < ordem.index(parado)


def test_entre_os_usados_o_mais_recente_vem_antes(client):
    antigo = _empenho("E72-ANTIGO", aghu="472010", fornecedor="FORN C 72")
    recente = _empenho("E72-RECENTE", aghu="472011", fornecedor="FORN D 72")
    _usar(antigo, "472010", dias_atras=30)
    _usar(recente, "472011")

    ordem = [e["id_empenho"] for e in empenhos.listar()]
    assert ordem.index(recente) < ordem.index(antigo)


def test_ultimo_uso_distingue_o_nunca_usado(client):
    """Sem esta coluna, "6 de 6" parado e "6 de 6" ativo são a mesma linha."""
    nunca = _empenho("E72-NUNCA", aghu="472020", fornecedor="FORN E 72")
    usado = _empenho("E72-USADO", aghu="472021", fornecedor="FORN F 72")
    _usar(usado, "472021")

    por_id = {e["id_empenho"]: e for e in empenhos.listar()}
    assert por_id[nunca]["ultimo_uso"] == ""
    assert por_id[usado]["ultimo_uso"]


def test_filtro_com_uso_sem_uso_e_parados(client):
    nunca = _empenho("E72-F-NUNCA", aghu="472030", fornecedor="FORN G 72")
    novo = _empenho("E72-F-NOVO", aghu="472031", fornecedor="FORN H 72")
    velho = _empenho("E72-F-VELHO", aghu="472032", fornecedor="FORN I 72")
    _usar(novo, "472031")
    _usar(velho, "472032", dias_atras=empenhos.PARADO_DIAS + 10)

    com_uso = {e["id_empenho"] for e in empenhos.listar(uso="com_uso")}
    sem_uso = {e["id_empenho"] for e in empenhos.listar(uso="sem_uso")}
    parados = {e["id_empenho"] for e in empenhos.listar(uso="parados")}

    assert {novo, velho} <= com_uso and nunca not in com_uso
    assert nunca in sem_uso and novo not in sem_uso
    assert velho in parados and novo not in parados


def test_empenho_sem_vinculo_nao_conta_item_a_comunicar(client):
    """O LEFT JOIN traz uma linha nula; ela não é um material a comunicar."""
    vazio = _empenho("E72-VAZIO", aghu="472040", fornecedor="FORN J 72")
    por_id = {e["id_empenho"]: e for e in empenhos.listar()}
    assert por_id[vazio]["a_comunicar"] == 0


# ------------------------------------------------- 2. comunicar o fornecedor
def test_uso_novo_nasce_a_comunicar(client):
    ide = _empenho("E72-NASCE", aghu="472050", fornecedor="FORN K 72")
    id_vinculo = _usar(ide, "472050")

    linha = [v for v in empenhos.vinculos_do_empenho(ide) if v["id_vinculo"] == id_vinculo][0]
    assert linha["situacao_comunicacao"] == "a_comunicar"
    assert not linha["comunicado"]


def test_marcar_e_desmarcar(client):
    ide = _empenho("E72-MARCA", aghu="472060", fornecedor="FORN L 72")
    id_vinculo = _usar(ide, "472060")

    ok, _ = empenhos.marcar_comunicado([id_vinculo], "camila72", "e-mail ao representante")
    assert ok
    linha = empenhos.buscar_vinculo(id_vinculo)
    assert linha["comunicado_em"] and linha["comunicado_por"] == "camila72"
    assert linha["comunicado_observacao"] == "e-mail ao representante"

    ok, _ = empenhos.marcar_comunicado([id_vinculo], "camila72", comunicado=False)
    assert ok, "desmarcar tem de ser possível — a marca afirma algo feito fora do sistema"
    assert not empenhos.buscar_vinculo(id_vinculo)["comunicado_em"]


def test_marcar_duas_vezes_nao_muda_a_data(client):
    ide = _empenho("E72-DUASVEZES", aghu="472070", fornecedor="FORN M 72")
    id_vinculo = _usar(ide, "472070")
    empenhos.marcar_comunicado([id_vinculo], "camila72")
    primeira = empenhos.buscar_vinculo(id_vinculo)["comunicado_em"]

    ok, mensagem = empenhos.marcar_comunicado([id_vinculo], "outro")
    assert not ok, mensagem
    assert empenhos.buscar_vinculo(id_vinculo)["comunicado_em"] == primeira


def test_filtro_do_que_falta_comunicar(client):
    """O que ela pediu: ver, dentro do empenho, só o que ainda falta."""
    ide = _empenho("E72-FILTRO", aghu="472080", fornecedor="FORN N 72")
    feito = _usar(ide, "472080")
    falta = _usar(ide, "472080")
    empenhos.marcar_comunicado([feito], "camila72")

    pendentes = {v["id_vinculo"] for v in empenhos.vinculos_do_empenho(ide, comunicacao="a_comunicar")}
    prontos = {v["id_vinculo"] for v in empenhos.vinculos_do_empenho(ide, comunicacao="comunicado")}
    assert pendentes == {falta}
    assert prontos == {feito}


def test_a_fila_agrupa_por_fornecedor(client):
    """Vai um e-mail por fornecedor, não um por empenho."""
    um = _empenho("E72-G1", aghu="472090", fornecedor="FORN MESMO 72")
    outro = _empenho("E72-G2", aghu="472091", fornecedor="FORN MESMO 72")
    terceiro = _empenho("E72-G3", aghu="472092", fornecedor="FORN OUTRO 72")
    _usar(um, "472090")
    _usar(outro, "472091")
    _usar(terceiro, "472092")

    grupos = {g["fornecedor"]: g for g in empenhos.por_fornecedor()}
    assert grupos["FORN MESMO 72"]["quantidade"] == 2, "dois empenhos, um fornecedor, um e-mail"
    assert grupos["FORN OUTRO 72"]["quantidade"] == 1


def test_quem_espera_ha_mais_tempo_vem_primeiro(client):
    recente = _empenho("E72-ESPERA-A", aghu="472100", fornecedor="FORN RECENTE 72")
    antigo = _empenho("E72-ESPERA-B", aghu="472101", fornecedor="FORN ANTIGO 72")
    _usar(recente, "472100")
    _usar(antigo, "472101", dias_atras=40)

    nomes = [g["fornecedor"] for g in empenhos.por_fornecedor()]
    assert nomes.index("FORN ANTIGO 72") < nomes.index("FORN RECENTE 72")
    grupos = {g["fornecedor"]: g for g in empenhos.por_fornecedor()}
    assert grupos["FORN ANTIGO 72"]["dias_parado"] == 40


def test_o_contador_do_hub(client):
    antes = empenhos.contar_a_comunicar()
    ide = _empenho("E72-CONTA", aghu="472110", fornecedor="FORN O 72")
    id_vinculo = _usar(ide, "472110")
    assert empenhos.contar_a_comunicar() == antes + 1
    empenhos.marcar_comunicado([id_vinculo], "camila72")
    assert empenhos.contar_a_comunicar() == antes


def test_texto_do_email_leva_o_que_o_fornecedor_precisa(client):
    ide = _empenho("E72-EMAIL", aghu="472120", fornecedor="FORN EMAIL 72")
    _usar(ide, "472120")

    texto = empenhos.texto_para_o_email("FORN EMAIL 72")
    for esperado in ("FORN EMAIL 72", "AGHU 472120", "Lote", "Empenho E72-EMAIL", "Pregão 90075/2025"):
        assert esperado in texto, f"falta {esperado!r} no texto do e-mail"
    assert empenhos.texto_para_o_email("FORNECEDOR QUE NAO EXISTE") == ""


# ------------------------------------------------- 3. a nota fecha o ciclo
def test_nf_recebida_sai_da_fila(client):
    ide = _empenho("E72-NF", aghu="472130", fornecedor="FORN P 72")
    id_vinculo = _usar(ide, "472130")
    empenhos.marcar_comunicado([id_vinculo], "camila72")

    ok, _ = empenhos.registrar_nf([id_vinculo], "70779", "camila72")
    assert ok
    linha = empenhos.buscar_vinculo(id_vinculo)
    assert linha["nf_numero"] == "70779" and linha["nf_por"] == "camila72"
    assert id_vinculo not in {v["id_vinculo"] for v in empenhos.por_fornecedor()
                              for v in v["itens"]}


def test_nf_so_entra_depois_da_comunicacao(client):
    """v18.75 mudou esta regra, a pedido da Camila (13/12/2026).

    "Eu estou conseguindo informar o número da nota fiscal, mesmo sem ter
    comunicado ao fornecedor. Isso não pode acontecer. Primeiro tenho que
    comunicar, para depois receber a NF."

    A v18.72 marcava a comunicação sozinha quando a nota chegava. Isso apagava
    a etapa: a data da comunicação virava a da nota, e o tempo entre as duas —
    que é o que ela acompanha — dava zero sempre.
    """
    ide = _empenho("E72-NF2", aghu="472140", fornecedor="FORN Q 72")
    id_vinculo = _usar(ide, "472140")

    ok, mensagem = empenhos.registrar_nf([id_vinculo], "70780", "camila72")
    assert not ok and "comunicados ao fornecedor" in mensagem
    assert not empenhos.buscar_vinculo(id_vinculo)["nf_numero"]

    empenhos.marcar_comunicado([id_vinculo], "camila72")
    ok, _ = empenhos.registrar_nf([id_vinculo], "70780", "camila72")
    assert ok
    assert empenhos.buscar_vinculo(id_vinculo)["nf_numero"] == "70780"


def test_nf_exige_numero(client):
    ide = _empenho("E72-NF3", aghu="472150", fornecedor="FORN R 72")
    id_vinculo = _usar(ide, "472150")
    ok, mensagem = empenhos.registrar_nf([id_vinculo], "  ", "camila72")
    assert not ok and "número" in mensagem.lower()


def test_com_nf_nao_da_para_desmarcar_a_comunicacao(client):
    ide = _empenho("E72-NF4", aghu="472160", fornecedor="FORN S 72")
    id_vinculo = _usar(ide, "472160")
    empenhos.marcar_comunicado([id_vinculo], "camila72")
    empenhos.registrar_nf([id_vinculo], "70781", "camila72")
    ok, _ = empenhos.marcar_comunicado([id_vinculo], "camila72", comunicado=False)
    assert not ok
    assert empenhos.buscar_vinculo(id_vinculo)["comunicado_em"]


# ------------------------------------------------- 4. a armadilha
def test_cancelar_depois_de_comunicado_e_barrado(client):
    """v18.73 mudou esta regra, a pedido da Camila (11/12/2026).

    Na v18.72 o cancelamento passava e avisava depois — o aviso chegava tarde,
    com o fornecedor já avisado e talvez já emitindo a nota. Ela escreveu:
    "depois de 'comunicado' não faz sentido ter opção de cancelar".

    Agora é barrado, e a saída é desmarcar a comunicação primeiro — está em
    test_v18_73_abas_vinculados.test_desmarcou_volta_a_poder_cancelar.
    """
    ide = _empenho("E72-CANCELA", aghu="472170", fornecedor="FORN T 72")
    id_vinculo = _usar(ide, "472170")
    empenhos.marcar_comunicado([id_vinculo], "camila72")

    ok, mensagem = empenhos.cancelar_vinculo(id_vinculo, "camila72", "bipado em duplicidade")
    assert not ok
    assert "já foi comunicado ao fornecedor" in mensagem
    assert empenhos.buscar_vinculo(id_vinculo)["status"] == "ativo"


def test_cancelar_sem_ter_comunicado_nao_avisa_nada(client):
    ide = _empenho("E72-CANCELA2", aghu="472180", fornecedor="FORN U 72")
    id_vinculo = _usar(ide, "472180")
    ok, mensagem = empenhos.cancelar_vinculo(id_vinculo, "camila72", "engano")
    assert ok and "COMUNICADO" not in mensagem


def test_vinculo_cancelado_sai_da_fila(client):
    ide = _empenho("E72-CANCELA3", aghu="472190", fornecedor="FORN V 72")
    id_vinculo = _usar(ide, "472190")
    antes = empenhos.contar_a_comunicar()
    empenhos.cancelar_vinculo(id_vinculo, "camila72", "engano")
    assert empenhos.contar_a_comunicar() == antes - 1


def test_marcar_sem_selecionar_nada(client):
    ok, mensagem = empenhos.marcar_comunicado([], "camila72")
    assert not ok and "selecione" in mensagem.lower()
