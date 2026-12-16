"""v18.75 — a gestão do ciclo do consignado, do uso ao pagamento.

Camila (13/12/2026), quatro pedidos:

 1. "Eu estou conseguindo informar o número da nota fiscal, mesmo sem ter
     comunicado ao fornecedor. Isso não pode acontecer. Primeiro tenho que
     comunicar, para depois receber a NF."
 2. "Essa possibilidade de ver o histórico, só fica disponível na página dos
     aguardando NF. Pode ser uma aba no grupo dos consignados."
 3. "a parte de comunicação com o fornecedor, recebimento da NF, acompanhamento
     até por tempo dessas etapas (...) ter a possibilidade de registrar
     problemas até o recebimento da NF (caso o fornecedor não responda...),
     dá um relatório de forma fácil dessas pendências."
 4. "preciso que melhore essa parte da aplicação."

PRAZOS, definidos por ela: uma semana para comunicar, quinze dias para a nota.
Em dias CORRIDOS — o fornecedor não para no fim de semana, e contar dia útil
esconderia a espera real.

POR QUE O ITEM 1 NÃO É SÓ UMA TRAVA. A v18.72 marcava a comunicação sozinha
quando a nota chegava ("se a nota veio, o fornecedor soube"). Isso apagava a
etapa: a data da comunicação virava a da nota, e o tempo entre as duas dava
ZERO. No banco de produção de 13/12/2026 o indicador "comunicação até a NF"
marcava 0,0 dias por causa de um único vínculo assim.
"""
from datetime import date, timedelta

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import ciclo_consignado as cc
from src.providers.implementations.opme.services import empenhos
from tests.test_v18_66_conferencia_do_uso import _peca

HOJE = date.today()
_n = [0]


def _empenho(numero: str, *, aghu: str, fornecedor: str) -> str:
    ok, resultado = empenhos.cadastrar(
        {"numero": numero, "fornecedor": fornecedor, "material": f"MATERIAL {numero}",
         "quantidade_total": 9, "valor_unitario": "1000,00",
         "pares": [(f"C{numero}", aghu)], "numero_pregao": "90075/2025",
         "vigencia_inicio": (HOJE - timedelta(days=365)).strftime("%d/%m/%Y"),
         "vigencia_fim": (HOJE + timedelta(days=365)).strftime("%d/%m/%Y")}, "camila75")
    assert ok, resultado
    return resultado


def _usar(id_empenho: str, aghu: str, *, ha_dias: int = 0) -> str:
    _n[0] += 1
    unidade = _peca(f"7892{_n[0]:09d}", aghu=aghu, lote=f"L75{_n[0]}")
    db.executar("UPDATE unidades SET status = 'utilizado', tipo_entrada = 'consignado' "
                "WHERE id_unidade = ?", (unidade,))
    ok, mensagem = empenhos.vincular(unidade, id_empenho, "camila75")
    assert ok, mensagem
    id_vinculo = db.escalar(
        "SELECT id_vinculo FROM empenho_vinculos WHERE id_unidade = ?", (unidade,))
    if ha_dias:
        db.executar("UPDATE empenho_vinculos SET data_vinculo = ? WHERE id_vinculo = ?",
                    ((HOJE - timedelta(days=ha_dias)).isoformat() + "T08:00:00", id_vinculo))
    return id_vinculo


def _comunicado_ha(id_vinculo: str, dias: int) -> None:
    empenhos.marcar_comunicado([id_vinculo], "camila75")
    db.executar("UPDATE empenho_vinculos SET comunicado_em = ? WHERE id_vinculo = ?",
                ((HOJE - timedelta(days=dias)).isoformat() + "T08:00:00", id_vinculo))


# ------------------------------------------------- 1. a ordem do processo
def test_a_nf_so_entra_depois_de_comunicado(client):
    ide = _empenho("E75-ORDEM", aghu="475001", fornecedor="FORN A 75")
    id_vinculo = _usar(ide, "475001")

    ok, mensagem = empenhos.registrar_nf([id_vinculo], "70779", "camila75")
    assert not ok and "comunicados ao fornecedor" in mensagem
    assert not empenhos.buscar_vinculo(id_vinculo)["nf_numero"]

    empenhos.marcar_comunicado([id_vinculo], "camila75")
    ok, _ = empenhos.registrar_nf([id_vinculo], "70779", "camila75")
    assert ok


def test_a_nf_nao_apaga_mais_a_data_da_comunicacao(client):
    """Era isso que fazia o tempo da etapa dar zero."""
    ide = _empenho("E75-DATA", aghu="475002", fornecedor="FORN B 75")
    id_vinculo = _usar(ide, "475002", ha_dias=20)
    _comunicado_ha(id_vinculo, 10)
    empenhos.registrar_nf([id_vinculo], "70780", "camila75")

    v = cc.medir(empenhos.buscar_vinculo(id_vinculo))
    assert v["dias_ate_comunicar"] == 10
    assert v["dias_ate_nf"] == 10
    assert v["dias_total"] == 20


def test_em_lote_passa_so_quem_foi_comunicado(client):
    ide = _empenho("E75-LOTE", aghu="475003", fornecedor="FORN C 75")
    pronto, cru = _usar(ide, "475003"), _usar(ide, "475003")
    empenhos.marcar_comunicado([pronto], "camila75")

    ok, mensagem = empenhos.registrar_nf([pronto, cru], "70781", "camila75")
    assert ok and "1 ficaram de fora" in mensagem
    assert empenhos.buscar_vinculo(pronto)["nf_numero"] == "70781"
    assert not empenhos.buscar_vinculo(cru)["nf_numero"]


# ------------------------------------------------- 3. os tempos
def test_as_tres_etapas_do_ciclo(client):
    ide = _empenho("E75-ETAPAS", aghu="475010", fornecedor="FORN D 75")
    usado = _usar(ide, "475010")
    comunicado = _usar(ide, "475010")
    _comunicado_ha(comunicado, 3)
    concluido = _usar(ide, "475010")
    _comunicado_ha(concluido, 5)
    empenhos.registrar_nf([concluido], "70782", "camila75")

    por_id = {v["id_vinculo"]: v for v in cc.painel()["linhas"]}
    assert por_id[usado]["etapa"] == "a_comunicar"
    assert por_id[comunicado]["etapa"] == "aguardando_nf"
    assert por_id[concluido]["etapa"] == "concluido"


def test_o_semaforo_do_prazo(client):
    """7 dias para comunicar: verde até 3, amarelo de 4 a 7, vermelho depois."""
    ide = _empenho("E75-SEMAFORO", aghu="475020", fornecedor="FORN E 75")
    novo = _usar(ide, "475020", ha_dias=1)
    meio = _usar(ide, "475020", ha_dias=5)
    tarde = _usar(ide, "475020", ha_dias=30)

    por_id = {v["id_vinculo"]: v for v in cc.painel()["linhas"]}
    assert por_id[novo]["situacao"] == "verde" and not por_id[novo]["atrasado"]
    assert por_id[meio]["situacao"] == "amarelo" and not por_id[meio]["atrasado"]
    assert por_id[tarde]["situacao"] == "vermelho" and por_id[tarde]["atrasado"]


def test_o_relogio_corre_enquanto_a_etapa_esta_aberta(client):
    """O atraso tem de aparecer enquanto ainda dá para agir."""
    ide = _empenho("E75-RELOGIO", aghu="475030", fornecedor="FORN F 75")
    id_vinculo = _usar(ide, "475030", ha_dias=12)
    v = cc.medir(empenhos.buscar_vinculo(id_vinculo))
    assert v["dias_ate_comunicar"] == 12, "conta até hoje, não espera fechar"
    assert v["dias_parado"] == 12 and v["atrasado"]


def test_a_media_so_conta_quem_fechou_a_etapa(client):
    """Senão cada consignado novo derrubaria a média do dia."""
    ide = _empenho("E75-MEDIA", aghu="475040", fornecedor="FORN MEDIA 75")
    fechado = _usar(ide, "475040", ha_dias=10)
    _comunicado_ha(fechado, 6)          # levou 4 dias para comunicar
    _usar(ide, "475040", ha_dias=90)    # aberto há 90 dias, não entra na média

    p = cc.painel(fornecedor="FORN MEDIA 75")
    assert p["tempos"]["uso_ate_comunicacao"] == 4.0


def test_os_mais_parados_vem_primeiro(client):
    ide = _empenho("E75-ORDEM2", aghu="475050", fornecedor="FORN ORDEM 75")
    _usar(ide, "475050", ha_dias=2)
    velho = _usar(ide, "475050", ha_dias=40)
    linhas = cc.painel(fornecedor="FORN ORDEM 75")["linhas"]
    assert linhas[0]["id_vinculo"] == velho


# ------------------------------------------------- 3. as ocorrências
def test_registrar_e_resolver_ocorrencia(client):
    ide = _empenho("E75-OCOR", aghu="475060", fornecedor="FORN G 75")
    id_vinculo = _usar(ide, "475060")
    _comunicado_ha(id_vinculo, 20)

    ok, mensagem = cc.registrar_ocorrencia(
        id_vinculo, "fornecedor_nao_respondeu", "cobrado por e-mail dia 10", "camila75")
    assert ok and "Fornecedor não respondeu" in mensagem

    abertas = cc.ocorrencias_do_vinculo(id_vinculo)
    assert len(abertas) == 1 and abertas[0]["aberta"]
    assert abertas[0]["descricao"] == "cobrado por e-mail dia 10"

    ok, _ = cc.resolver_ocorrencia(abertas[0]["id_ocorrencia"], "representante confirmou", "camila75")
    assert ok
    depois = cc.ocorrencias_do_vinculo(id_vinculo)[0]
    assert not depois["aberta"] and depois["resolucao"] == "representante confirmou"


def test_os_cinco_tipos_que_ela_pediu():
    assert set(cc.TIPOS_OCORRENCIA) == {
        "fornecedor_nao_respondeu", "nf_com_divergencia", "aguardando_empenho",
        "pendencia_interna", "outros"}


def test_ocorrencia_exige_tipo_valido(client):
    ide = _empenho("E75-OCOR2", aghu="475070", fornecedor="FORN H 75")
    id_vinculo = _usar(ide, "475070")
    ok, mensagem = cc.registrar_ocorrencia(id_vinculo, "qualquer_coisa", "", "camila75")
    assert not ok and "tipo" in mensagem.lower()


def test_nao_se_abre_ocorrencia_em_quem_ja_tem_nota(client):
    ide = _empenho("E75-OCOR3", aghu="475080", fornecedor="FORN I 75")
    id_vinculo = _usar(ide, "475080")
    empenhos.marcar_comunicado([id_vinculo], "camila75")
    empenhos.registrar_nf([id_vinculo], "70783", "camila75")
    ok, mensagem = cc.registrar_ocorrencia(id_vinculo, "nf_com_divergencia", "", "camila75")
    assert not ok and "já chegou" in mensagem


def test_a_ocorrencia_aparece_na_linha_do_painel(client):
    ide = _empenho("E75-OCOR4", aghu="475090", fornecedor="FORN OC 75")
    id_vinculo = _usar(ide, "475090", ha_dias=30)
    cc.registrar_ocorrencia(id_vinculo, "pendencia_interna", "parado no financeiro", "camila75")

    p = cc.painel(fornecedor="FORN OC 75")
    linha = [v for v in p["linhas"] if v["id_vinculo"] == id_vinculo][0]
    assert linha["ocorrencia"]["tipo_rotulo"] == "Pendência com o setor interno"
    assert p["com_ocorrencia"] == 1
    assert len(cc.painel(fornecedor="FORN OC 75", so_com_ocorrencia=True)["linhas"]) == 1


def test_resolver_duas_vezes_nao_vale(client):
    ide = _empenho("E75-OCOR5", aghu="475100", fornecedor="FORN J 75")
    id_vinculo = _usar(ide, "475100")
    cc.registrar_ocorrencia(id_vinculo, "outros", "", "camila75")
    oc = cc.ocorrencias_do_vinculo(id_vinculo)[0]["id_ocorrencia"]
    assert cc.resolver_ocorrencia(oc, "feito", "camila75")[0]
    assert not cc.resolver_ocorrencia(oc, "de novo", "camila75")[0]


# ------------------------------------------------- 3. o relatório
def test_o_relatorio_de_pendencias(client):
    ide = _empenho("E75-PDF", aghu="475110", fornecedor="FORN PDF 75")
    id_vinculo = _usar(ide, "475110", ha_dias=40)
    cc.registrar_ocorrencia(id_vinculo, "fornecedor_nao_respondeu", "sem retorno", "camila75")

    assert cc.pdf_pendencias(fornecedor="FORN PDF 75")[:4] == b"%PDF"
    assert cc.pdf_pendencias(fornecedor="FORN PDF 75", so_atrasados=True)[:4] == b"%PDF"
    assert cc.pdf_pendencias(fornecedor="FORNECEDOR QUE NAO EXISTE") is None


def test_filtro_de_atrasados(client):
    ide = _empenho("E75-FILTRO", aghu="475120", fornecedor="FORN FILTRO 75")
    _usar(ide, "475120", ha_dias=1)
    atrasado = _usar(ide, "475120", ha_dias=40)
    so = cc.painel(fornecedor="FORN FILTRO 75", so_atrasados=True)["linhas"]
    assert [v["id_vinculo"] for v in so] == [atrasado]


# ------------------------------------------------- os prazos
def test_os_prazos_sao_os_que_ela_definiu():
    assert cc.PRAZO_COMUNICAR == 7 and cc.PRAZO_NF == 15
    assert cc.prazos() == {"comunicar": 7, "nf": 15}


def test_o_prazo_pode_ser_mudado_sem_mexer_no_codigo(client):
    from src.providers.implementations.opme.services import indicadores
    indicadores.salvar_meta("tempo_uso_ate_comunicacao", 3, 5, "camila75")
    assert cc.prazos()["comunicar"] == 3

    ide = _empenho("E75-META", aghu="475130", fornecedor="FORN META 75")
    id_vinculo = _usar(ide, "475130", ha_dias=4)
    linha = [v for v in cc.painel(fornecedor="FORN META 75")["linhas"]
             if v["id_vinculo"] == id_vinculo][0]
    assert linha["atrasado"], "com prazo de 3 dias, 4 dias é atraso"


# ------------------------------------------------- os indicadores
def test_os_indicadores_do_ciclo(client):
    from src.providers.implementations.opme.indicadores import CATALOGO
    for codigo in ("tempo_uso_ate_comunicacao", "tempo_comunicacao_ate_nf",
                   "tempo_ciclo_consignado", "consignados_fora_do_prazo"):
        assert codigo in CATALOGO, codigo
    assert CATALOGO["tempo_uso_ate_comunicacao"].meta == 7
    assert CATALOGO["tempo_comunicacao_ate_nf"].meta == 15
