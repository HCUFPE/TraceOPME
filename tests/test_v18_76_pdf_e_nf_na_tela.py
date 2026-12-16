"""v18.76 — os PDFs baixam, e a NF só aparece onde pode ser registrada.

Camila (13/12/2026):

  "esses itens faltam comunicar ao fornecedor e está disponível para registrar
   a NF. Isso é um erro. quando tem o filtro de aguardando NF aí sim era para
   aparecer a opção com mais evidência de colocar a NF."
  "o botão de relatório de pendências ainda não está funcionando."
  "o 'baixar pdf' em materiais vinculados tb não está funcionando."

OS DOIS PDFs: o backend estava certo o tempo todo — o que faltava era um
atributo no link. O app intercepta todo clique em link interno e troca a tela
sem recarregar a página (PaginaOpme.aoClicar); um link que devolve arquivo
precisa de `data-baixar` para o roteador deixar o navegador baixar. Sem ele o
clique "não faz nada", que é exatamente o que ela viu.

É um erro fácil de repetir a cada tela nova com download, e invisível para os
testes de Python. Por isso o teste abaixo varre os .vue: qualquer link que
aponte para uma rota de arquivo e não tenha `data-baixar` quebra a suíte.
"""
import re
from pathlib import Path

VIEWS = Path(__file__).resolve().parents[1] / "frontend" / "src" / "views" / "opme"
COMPONENTES = Path(__file__).resolve().parents[1] / "frontend" / "src" / "components" / "opme"


#: Um link é de arquivo pelo destino OU pelo que ele diz ao usuário. Os dois
#: critérios juntos, porque href calculado (:href="urlPdf") esconde a rota, e
#: rótulo genérico ("Exportar") esconde o formato. Foi assim que os dois links
#: da v18.75 passaram: o href era uma propriedade calculada.
ROTA_DE_ARQUIVO = re.compile(r"/pdf|\.pdf|/baixar|/exportar|/csv|/xlsx", re.I)
ROTULO_DE_ARQUIVO = re.compile(r"\bpdf\b|baixar|exportar|download|relat[óo]rio|planilha", re.I)


def _links_de_arquivo():
    """Todo <a> que leva a um arquivo, pelo destino ou pelo que ele promete."""
    achados = []
    for arquivo in list(VIEWS.rglob("*.vue")) + list(COMPONENTES.rglob("*.vue")):
        texto = arquivo.read_text(encoding="utf-8")
        for elemento in re.findall(r"<a\b[^>]*>.*?</a>", texto, flags=re.S):
            tag = elemento[:elemento.index(">") + 1]
            rotulo = re.sub(r"<[^>]+>", " ", elemento[len(tag):])
            href = re.search(r':?href="([^"]*)"', tag)
            if not href:
                continue
            alvo = href.group(1)
            # Um href calculado só conta se o nome ou o rótulo denunciarem o
            # arquivo — senão todo link da aplicação entraria na conta.
            if ROTA_DE_ARQUIVO.search(alvo) or (
                    alvo.strip().isidentifier() and ROTULO_DE_ARQUIVO.search(alvo + " " + rotulo)):
                achados.append((arquivo.name, alvo, "data-baixar" in tag))
    return achados


def test_todo_link_de_download_tem_data_baixar():
    faltando = [(nome, alvo) for nome, alvo, tem in _links_de_arquivo() if not tem]
    assert not faltando, (
        "sem data-baixar o roteador do app engole o clique e o arquivo nunca baixa: "
        + ", ".join(f"{nome} -> {alvo}" for nome, alvo in faltando))


def test_o_teste_acima_esta_mesmo_olhando_alguma_coisa():
    """Rede de proteção: se o varredor parar de achar links, ele vira enfeite."""
    assert len(_links_de_arquivo()) >= 4


def test_as_duas_telas_que_ela_reportou_estao_cobertas():
    telas = {nome for nome, _, _ in _links_de_arquivo()}
    assert "ConsignadosCiclo.vue" in telas, "o Relatório de pendências"
    assert "ConsignadosVinculados.vue" in telas, "o Baixar PDF dos vinculados"


def test_a_tela_de_comunicar_so_oferece_a_nf_para_quem_foi_comunicado():
    """O formulário da NF é montado a partir de `prontosParaNf`, que filtra
    pelos já comunicados — e não de `g.itens`, que traz a fila inteira."""
    tela = (VIEWS / "ConsignadosComunicar.vue").read_text(encoding="utf-8")
    bloco = tela[tela.index('action="/consignados/comunicar/nf"'):]
    bloco = bloco[:bloco.index("</form>")]
    assert 'name="id_vinculo"' in bloco
    assert "prontosParaNf(g)" in bloco, "a lista da NF tem de sair do filtro"
    assert "v-for=\"i in g.itens\"" not in bloco, "não pode oferecer a fila inteira"
    assert "i.comunicado && !i.tem_nf" in tela
