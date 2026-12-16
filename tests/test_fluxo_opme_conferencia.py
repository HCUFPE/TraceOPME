"""Regressões do recebimento, uso e devolução de OPME nas duas unidades."""

from collections.abc import Callable
from itertools import count
from types import ModuleType

import pytest
from fastapi.testclient import TestClient

from src.providers.implementations.opme import db
from src.providers.implementations.opme.domain import EM_ESTOQUE_FARMACIA, EM_SALA, TRANSITO_SALA, UTILIZADO
from src.providers.implementations.opme.services import (
    atendimentos, caixas, caixas_consignado, devolucoes, dispensacoes, fechamento, fluxo,
)
from tests.test_v18_66_conferencia_do_uso import BLOCO, FARMACIA, HEMO, SALA, _atendimento, _peca


_sequencia = count(1)


@pytest.fixture(params=(HEMO, BLOCO))
def farmacia(request: pytest.FixtureRequest) -> str:
    """Executa o mesmo fluxo na farmácia própria de cada procedimento."""
    return request.param


def _material(farmacia: str) -> tuple[str, str, str]:
    """Cadastra uma peça com código e lote exclusivos nesta bateria."""
    numero = next(_sequencia)
    codigo = f"07899100894{numero:03d}"
    lote = f"LCONF{numero}"
    return codigo, lote, _peca(codigo, aghu=f"894{numero:03d}", lote=lote, farmacia=farmacia)


def _dispensar(ida: str, codigo: str, farmacia: str) -> str:
    """Dispensa o material e devolve o identificador da lista pendente."""
    resultado = fluxo.bipar(operacao="dispensar_sala", codigo=codigo, usuario="farm1",
                            id_atendimento=ida, farmacia=farmacia)
    assert resultado["ok"], resultado
    return dispensacoes.pendente_do_atendimento(ida)["id_dispensacao"]


def _devolver(ida: str, codigo: str, id_unidade: str = "") -> dict:
    """Bipa a sobra como a sala, com opção explícita de unidade quando necessária."""
    return devolucoes.bipar(codigo=codigo, id_atendimento=ida, usuario=SALA["username"],
                            devolvido_por=SALA["nome"], id_unidade=id_unidade)


def _confirmar_devolucao(ida: str, *, encerrar_auto: bool = True) -> tuple[bool, str]:
    """Confirma a lista em aberto como a farmácia responsável."""
    dev = devolucoes.pendente_do_atendimento(ida)
    return devolucoes.confirmar(id_devolucao=dev["id_devolucao"], operador=FARMACIA["username"],
                                responsavel=FARMACIA, encerrar_auto=encerrar_auto)


def _incluir_apos_leitura(modulo: ModuleType, monkeypatch: pytest.MonkeyPatch,
                         incluir: Callable[[], object]) -> None:
    """Intercala uma nova bipagem entre a leitura da lista e sua confirmação."""
    original = modulo.itens
    incluiu = False

    def itens(id_lista: str, so_pendentes: bool = False) -> list[dict]:
        """Devolve à primeira conferência a lista capturada antes da nova bipagem."""
        nonlocal incluiu
        resultado = original(id_lista, so_pendentes=so_pendentes)
        if so_pendentes and not incluiu:
            incluiu = True
            incluir()
        return resultado

    monkeypatch.setattr(modulo, "itens", itens)


def test_lista_de_dispensacao_mudou_durante_a_ciencia(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, farmacia: str,
) -> None:
    """Uma nova peça permanece pendente até a sala conferir a lista atualizada."""
    ida = _atendimento(farmacia)
    _, _, primeira = _material(farmacia)
    _, _, segunda = _material(farmacia)
    lista = _dispensar(ida, primeira, farmacia)
    exibidos = {i["id_item"] for i in dispensacoes.itens(lista, so_pendentes=True)}
    _incluir_apos_leitura(dispensacoes, monkeypatch, lambda: _dispensar(ida, segunda, farmacia))

    ok, mensagem = dispensacoes.confirmar(id_dispensacao=lista, logado=SALA)
    assert not ok and "lista de dispensação mudou" in mensagem
    assert dispensacoes.buscar(lista)["status"] == "pendente"
    assert fluxo.buscar_unidade(segunda)["status"] == TRANSITO_SALA
    assert not fluxo.bipar(operacao="registrar_uso", codigo=segunda,
                            usuario=SALA["username"], id_atendimento=ida)["ok"]
    assert not dispensacoes.confirmar(id_dispensacao=lista, logado=SALA, itens_conferidos=exibidos)[0]
    assert dispensacoes.confirmar(id_dispensacao=lista, logado=SALA)[0]
    assert fluxo.buscar_unidade(segunda)["status"] == EM_SALA


def test_lista_de_devolucao_mudou_durante_a_ciencia(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, farmacia: str,
) -> None:
    """Uma nova peça continua na fila se entrou durante a conferência da farmácia."""
    ida = _atendimento(farmacia)
    _, _, primeira = _material(farmacia)
    _, _, segunda = _material(farmacia)
    _dispensar(ida, primeira, farmacia)
    lista = _dispensar(ida, segunda, farmacia)
    assert dispensacoes.confirmar(id_dispensacao=lista, logado=SALA)[0]
    assert _devolver(ida, primeira)["ok"]
    dev = devolucoes.pendente_do_atendimento(ida)["id_devolucao"]
    exibidos = {i["id_item"] for i in devolucoes.itens(dev, so_pendentes=True)}

    def incluir() -> None:
        """Registra a segunda sobra enquanto a farmácia dá ciência."""
        assert _devolver(ida, segunda)["ok"]

    _incluir_apos_leitura(devolucoes, monkeypatch, incluir)
    ok, mensagem = _confirmar_devolucao(ida)
    assert not ok and "lista de devolução mudou" in mensagem
    assert devolucoes.buscar(dev)["status"] == "pendente"
    assert {i["id_unidade"] for i in devolucoes.itens(dev, so_pendentes=True)} == {primeira, segunda}
    assert not devolucoes.confirmar(id_devolucao=dev, operador=FARMACIA["username"],
                                    responsavel=FARMACIA, itens_conferidos=exibidos)[0]
    assert _confirmar_devolucao(ida)[0]


def test_lote_divergente_e_retorno_de_peca_dispensada_novamente(client: TestClient, farmacia: str) -> None:
    """Lote divergente exige escolha e a mesma peça pode cumprir dois ciclos."""
    ida = _atendimento(farmacia)
    codigo, _, peca = _material(farmacia)
    lista = _dispensar(ida, peca, farmacia)
    assert dispensacoes.confirmar(id_dispensacao=lista, logado=SALA)[0]
    etiqueta = f"(01){codigo}(17)300630(10)OUTROLOTE"
    leitura = _devolver(ida, etiqueta)
    assert not leitura["ok"] and leitura["lote_nao_encontrado"] == "OUTROLOTE", leitura
    assert devolucoes.pendente_do_atendimento(ida) is None
    assert _devolver(ida, etiqueta, id_unidade=peca)["ok"]
    assert _confirmar_devolucao(ida, encerrar_auto=False)[0]

    lista = _dispensar(ida, peca, farmacia)
    assert dispensacoes.confirmar(id_dispensacao=lista, logado=SALA)[0]
    assert _devolver(ida, peca)["ok"]
    assert _confirmar_devolucao(ida)[0]
    assert fluxo.buscar_unidade(peca)["status"] == EM_ESTOQUE_FARMACIA


def test_codigo_ja_lido_na_devolucao_pede_escolha_da_outra_peca(client: TestClient, farmacia: str) -> None:
    """Com duas embalagens iguais, a segunda leitura não cria outro item sozinha."""
    ida = _atendimento(farmacia)
    codigo, lote, peca = _material(farmacia)
    _dispensar(ida, peca, farmacia)
    aghu = fluxo.buscar_unidade(peca)["codigo_aghu"]
    _peca(codigo, aghu=aghu, lote=lote, farmacia=farmacia)
    lista = _dispensar(ida, codigo, farmacia)
    assert dispensacoes.confirmar(id_dispensacao=lista, logado=SALA)[0]

    primeira = _devolver(ida, codigo)
    assert primeira["ok"], primeira
    segunda = _devolver(ida, codigo)
    assert not segunda["ok"] and segunda["leitura_repetida"], segunda
    assert len(devolucoes.pendentes_do_atendimento(ida)) == 1
    outra = segunda["opcoes"][0]["id_unidade"]
    assert outra != primeira["item"]["id_unidade"]
    assert _devolver(ida, codigo, id_unidade=outra)["ok"]


def test_caixa_em_devolucao_trava_o_uso_e_divergencia_trava_fechamento(client: TestClient, farmacia: str) -> None:
    """Exige cancelar a devolução antes do uso e resolver a divergência antes de concluir."""
    ida = _atendimento(farmacia)
    _, _, peca = _material(farmacia)
    ok, mensagem, caixa = caixas_consignado.criar({"nome": "Caixa teste conferência"}, "farm1")
    assert ok, mensagem
    assert caixas.adicionar_item(caixa, peca, "farm1")["ok"]
    lista = _dispensar(ida, caixa, farmacia)
    assert dispensacoes.confirmar(id_dispensacao=lista, logado=SALA)[0]
    assert fechamento.finalizar_uso(ida, SALA)[0]
    resultado = fluxo.bipar(operacao="registrar_uso", codigo=peca, usuario=SALA["username"], id_atendimento=ida)
    assert not resultado["ok"] and "confirmação da farmácia" in resultado["mensagem"], resultado
    assert fluxo.buscar_unidade(peca)["status"] == EM_SALA

    # Estado legado em que a peça já saiu da caixa depois de entrar na devolução.
    db.executar("UPDATE unidades SET status = ?, id_caixa = NULL WHERE id_unidade = ?", (UTILIZADO, peca))
    assert _confirmar_devolucao(ida)[0]
    assert atendimentos.buscar(ida)["status"] == "aberto"
    ok, mensagem = fechamento.concluir(ida, FARMACIA)
    assert not ok and "caixa com divergência" in mensagem
    assert caixas_consignado.conferir(caixa, FARMACIA["username"], "Conferência da caixa fictícia", [])[0]
    assert fechamento.concluir(ida, FARMACIA)[0]
