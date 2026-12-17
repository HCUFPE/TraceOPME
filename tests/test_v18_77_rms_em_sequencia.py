"""v18.77 — as quatro RMs numa sessão só do AGHU.

Camila (13/12/2026): "faz sentido fazer a nota de consumo separado da RM. Mas
não faz sentido fechar e abrir a página do AGHU para fazer as RMs. De fato no
sistema tem que ser feito RMs diferentes. eu só queria que depois que eu gravar
consignado, seguiria para materiais hospitalares, daí salvaria e em seguida
medicamento e gravaria (gravar será sempre manual)."

O QUE MUDA E O QUE NÃO MUDA. As requisições continuam separadas — é o AGHU que
separa por natureza de material, e isso não está em discussão. O que sai do
caminho é a volta ao TraceOPME, o clique e o login a cada RM: o robô abre o
AGHU UMA vez e percorre a sequência. Gravar continua sendo da pessoa.

A nota de consumo fica fora da sequência, a pedido dela: é outra tela do AGHU.

COMO FOI FEITO. A fila que o robô já percorria era de PACIENTES, com um tipo de
documento global. Agora cada passo da fila carrega o SEU tipo, e a mesma
máquina serve às duas coisas: vários pacientes do mesmo documento (v18.64) ou
vários documentos do mesmo paciente (esta versão).
"""
import ast
import base64
import json
from pathlib import Path

from src.providers.implementations.opme import db
from src.providers.implementations.opme.services import nota_consumo as nc
from tests.test_v18_66_conferencia_do_uso import HEMO, SALA, _atendimento, _peca

ROBO = Path(__file__).resolve().parents[1] / "ferramentas" / "robo_nota_aghu" / "robo_nota_aghu.py"


def _constante(nome: str):
    for no in ast.parse(ROBO.read_text(encoding="utf-8")).body:
        if isinstance(no, ast.Assign) and any(
                isinstance(a, ast.Name) and a.id == nome for a in no.targets):
            return ast.literal_eval(no.value)
    raise AssertionError(f"{nome} não existe no robô")


def _abrir_link(link: str) -> dict:
    bloco = link.split("://", 1)[1].split("/", 1)[1]
    bloco += "=" * (-len(bloco) % 4)
    return json.loads(base64.urlsafe_b64decode(bloco).decode())


def _usar(codigo: str, aghu: str, ida: str, consignado: bool = False) -> None:
    from src.providers.implementations.opme.services import fluxo
    _peca(codigo, aghu=aghu, lote="L77", farmacia=HEMO)
    if consignado:
        db.executar("UPDATE unidades SET tipo_entrada = 'consignado' WHERE codigo_barras = ?", (codigo,))
    assert fluxo.bipar(operacao="registrar_uso", codigo=codigo, usuario=SALA["username"],
                       id_atendimento=ida, farmacia=HEMO, confirmar_extra=True)["ok"]


# ------------------------------------------------- a ordem
def test_a_ordem_das_rms_e_a_que_ela_pediu():
    assert nc.ORDEM_DAS_RMS == ("rm", "caixa", "medicamento", "consignado")
    ordem = list(nc.ORDEM_DAS_RMS)
    # a sequência dela (17/12/2026): OPME → material hospitalar → medicamento → OPME consignado
    assert ordem.index("rm") < ordem.index("caixa") < ordem.index("medicamento") < ordem.index("consignado")


def test_a_nota_de_consumo_fica_fora_da_sequencia():
    """"faz sentido fazer a nota de consumo separado da RM"."""
    assert "consumo" not in nc.ORDEM_DAS_RMS
    assert set(nc.ORDEM_DAS_RMS) == set(nc.TIPOS_RM)


# ------------------------------------------------- o link
def test_o_link_leva_as_rms_do_paciente_na_ordem(client):
    ida = _atendimento(unidade=HEMO)
    _usar("07899100877101", "877101", ida)
    _usar("07899100877102", "877102", ida, consignado=True)

    ok, mensagem, link = nc.iniciar_rms(ida, "camila77", "https://servidor")
    assert ok, mensagem
    dados = _abrir_link(link)
    assert [d["k"] for d in dados["d"]] == ["rm", "consignado"]
    # cada documento com o SEU código, como no lançamento avulso
    assert len({d["t"] for d in dados["d"]}) == 2
    assert all(d["c"] == ida for d in dados["d"])
    assert "sequência" in mensagem


def test_o_link_continua_servindo_para_robo_antigo(client):
    """Robô anterior à v18.77 não conhece o campo "d": ignora e lança o
    primeiro, que vai solto no link. Pior caso é lançar uma RM em vez de
    duas — nunca a RM errada."""
    ida = _atendimento(unidade=HEMO)
    _usar("07899100877103", "877103", ida)
    _usar("07899100877104", "877104", ida, consignado=True)

    _, _, link = nc.iniciar_rms(ida, "camila77", "https://servidor")
    dados = _abrir_link(link)
    assert (dados["c"], dados["t"], dados["k"]) == (
        dados["d"][0]["c"], dados["d"][0]["t"], dados["d"][0]["k"])


def test_sem_material_nenhum_a_sequencia_nao_abre(client):
    ida = _atendimento(unidade=HEMO)
    ok, mensagem, link = nc.iniciar_rms(ida, "camila77", "https://servidor")
    assert not ok and not link
    assert "Nenhuma RM" in mensagem


def test_servidor_invalido(client):
    ida = _atendimento(unidade=HEMO)
    _usar("07899100877105", "877105", ida)
    ok, mensagem, _ = nc.iniciar_rms(ida, "camila77", "servidor-sem-http")
    assert not ok and "inválido" in mensagem


def test_a_tela_chama_a_sequencia_pelo_tipo_todas_rms(client):
    tela = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "views" / "opme"
            / "FarmaciaNotaConsumo.vue").read_text(encoding="utf-8")
    assert "lancar(a, 'todas_rms')" in tela
    controlador = (Path(__file__).resolve().parents[1] / "src" / "controllers"
                   / "farmacia_controller.py").read_text(encoding="utf-8")
    assert 'if tipo == "todas_rms"' in controlador
    assert "nc.iniciar_rms(" in controlador


# ------------------------------------------------- o robô
def test_o_robo_le_a_fila_de_documentos():
    codigo = ROBO.read_text(encoding="utf-8")
    assert 'dados.get("d") or dados.get("f")' in codigo, (
        "a fila pode ser de documentos ('d') ou de pacientes ('f')")
    assert '"tipo": f.get("k") or dados["k"]' in codigo, (
        "cada passo precisa do SEU tipo — era o tipo global que obrigava a "
        "reabrir o AGHU a cada RM")


def test_o_robo_escolhe_os_passos_por_documento():
    codigo = ROBO.read_text(encoding="utf-8")
    assert "def passos_de(tipo)" in codigo
    assert "pc = passos_de(tipo_do_passo)" in codigo, (
        "dentro do laço, não antes dele: uma sequência mistura naturezas")


def test_o_robo_baixa_cada_documento_com_o_proprio_tipo():
    assert 'passo.get("tipo") or ARGS.tipo' in ROBO.read_text(encoding="utf-8")


def test_o_robo_avisa_o_traceopme_com_o_tipo_do_passo():
    """Senão todas as RMs voltariam marcadas como a mesma."""
    assert ('ARGS.chave, ARGS.token, ARGS.tipo = passo["chave"], passo["token"], tipo_do_passo'
            in ROBO.read_text(encoding="utf-8"))


def test_o_robo_nao_manda_sair_do_aghu_entre_as_rms():
    assert "Não precisa sair do AGHU nem entrar de novo." in ROBO.read_text(encoding="utf-8")


def test_o_robo_conhece_os_documentos_do_servidor():
    assert set(_constante("DOCUMENTOS")) == set(nc.DOCUMENTOS)


# ------------------------------------------------- o cartão da sequência
def test_a_tela_sabe_quantos_itens_cada_rm_tem(client):
    """Achado ao conferir os botões (13/12/2026): o cartão contava as quatro
    RMs como pendentes sem saber se tinham material, então um paciente só de
    OPME via "4 pendentes" e a promessa de quatro requisições. O servidor
    fazia certo — juntava só as que têm item —, mas a tela prometia a mais."""
    ida = _atendimento(unidade=HEMO)
    _usar("07899100877201", "877201", ida)  # só OPME

    hoje = nc.atendimento(ida)["data_procedimento"]
    linha = next(l for l in nc.prontuarios_com_uso(hoje) if l["id_atendimento"] == ida)
    assert linha["rm_qtd"] == 1
    assert linha["consignado_qtd"] == 0
    assert linha["medicamento_qtd"] == 0
    assert linha["caixa_qtd"] == 0
    assert [r["qtd"] for r in linha["rms"]] == [1, 0, 0, 0]

    # e o servidor concorda: uma RM só, nada de sequência a prometer
    _, _, link = nc.iniciar_rms(ida, "camila77", "https://servidor")
    assert [d["k"] for d in _abrir_link(link)["d"]] == ["rm"]


def test_a_tela_so_oferece_a_sequencia_com_material():
    tela = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "views" / "opme"
            / "FarmaciaNotaConsumo.vue").read_text(encoding="utf-8")
    assert "_qtd']) > 0" in tela, "o cartão tem de olhar a contagem, não só a situação"
