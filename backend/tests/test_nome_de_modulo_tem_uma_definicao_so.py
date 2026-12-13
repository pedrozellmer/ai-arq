# -*- coding: utf-8 -*-
"""Um nome de módulo tem UMA definição só (13/12/2026).

O caso: `engine_rules._UNIDADES_DE_CONTAGEM` era definido duas vezes no mesmo
arquivo — uma tupla curta em 04/09 e, 4.000 linhas abaixo, um conjunto maior em
22/09. Em Python vale a última, e função lê o nome na hora em que RODA: as três
réguas escritas para a lista curta passaram a rodar com a lista maior, sem erro,
sem aviso e sem teste que visse. Ninguém escolheu isso.

Este guarda lê a árvore do fonte (não procura texto) e reprova qualquer nome
definido mais de uma vez no nível do módulo, em todo módulo do backend:
atribuição, função ou classe. Definição dentro de `if`, `try` ou função não
entra — é escolha entre alternativas, não sobrescrita calada.
"""
import ast
import io
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parent.parent


def _definidos_no_modulo(fonte: str) -> dict:
    """{nome: [linhas]} do que o módulo define no nível de cima."""
    nomes: dict = {}
    for no in ast.parse(fonte).body:
        alvos = []
        if isinstance(no, ast.Assign):
            alvos = [a.id for a in no.targets if isinstance(a, ast.Name)]
        elif (isinstance(no, ast.AnnAssign) and isinstance(no.target, ast.Name)
              and no.value is not None):
            alvos = [no.target.id]
        elif isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            alvos = [no.name]
        for nome in alvos:
            nomes.setdefault(nome, []).append(no.lineno)
    return nomes


def _repetidos(fonte: str) -> dict:
    return {n: ls for n, ls in _definidos_no_modulo(fonte).items() if len(ls) > 1}


def _modulos():
    return sorted(p for p in BACKEND.glob("*.py"))


def test_ha_modulos_para_olhar():
    nomes = {p.name for p in _modulos()}
    assert {"engine_rules.py", "main.py", "dwg_extractor.py", "analyzer.py"} <= nomes


@pytest.mark.parametrize("modulo", _modulos(), ids=lambda p: p.name)
def test_nenhum_nome_e_definido_duas_vezes_no_modulo(modulo):
    fonte = io.open(modulo, encoding="utf-8").read()
    repetidos = _repetidos(fonte)
    assert not repetidos, (
        "%s define o mesmo nome mais de uma vez no nível do módulo: %s. Vale a "
        "ÚLTIMA definição para o arquivo inteiro, inclusive para as funções "
        "escritas antes dela. Dê outro nome à segunda." % (modulo.name, repetidos))


def test_as_unidades_de_contagem_sao_uma_lista_so():
    import engine_rules as er
    fonte = io.open(BACKEND / "engine_rules.py", encoding="utf-8").read()
    assert len(_definidos_no_modulo(fonte)["_UNIDADES_DE_CONTAGEM"]) == 1
    # o que está em produção desde 22/09: a lista maior
    assert {"un", "und", "unid", "pç", "pc", "cj", "par", "jogo"} <= set(
        er._UNIDADES_DE_CONTAGEM)
    assert not {"m", "m²", "m2", "m³", "kg", "ml", "vb"} & set(er._UNIDADES_DE_CONTAGEM)


def test_as_reguas_de_cima_seguem_como_estao_em_producao():
    """O conserto NÃO muda resultado: as três réguas leem a lista maior, como já
    liam em tempo de execução; e seguem recusando metro e metro quadrado."""
    import engine_rules as er
    desc = "Bloco não identificado — bloco CAD 'xpto'"
    for unidade in ("un", "pç", "cj"):
        assert er.item_e_bloco_sem_identidade(desc, unidade) is True
    for unidade in ("m", "m²", "kg", ""):
        assert er.item_e_bloco_sem_identidade(desc, unidade) is False
    obs = "bloco 'TU': 82 un. Nome do bloco sugere ponto de tubulação"
    assert er.identidade_e_palpite_pelo_nome(obs, "cj") is True
    assert er.identidade_e_palpite_pelo_nome(obs, "m") is False


# ── o guarda prova que reprova ────────────────────────────────────────────
def test_o_guarda_reprova_a_atribuicao_repetida():
    fonte = 'LISTA = ("un",)\n\ndef f(u):\n    return u in LISTA\n\nLISTA = {"un", "cj"}\n'
    assert _repetidos(fonte) == {"LISTA": [1, 6]}


def test_o_guarda_reprova_funcao_e_classe_repetidas():
    fonte = "def f():\n    return 1\n\ndef f():\n    return 2\n\nclass C:\n    pass\n\nclass C:\n    pass\n"
    assert sorted(_repetidos(fonte)) == ["C", "f"]


def test_o_guarda_reprova_funcao_que_apaga_constante():
    assert _repetidos("x = 1\n\ndef x():\n    return 2\n") == {"x": [1, 3]}


def test_o_guarda_aceita_alternativa_e_nome_local():
    fonte = (
        "try:\n    import json as j\nexcept ImportError:\n    j = None\n"
        "if j:\n    MODO = 1\nelse:\n    MODO = 2\n"
        "def f():\n    a = 1\n    a = 2\n    return a\n"
        "def g():\n    a = 3\n    return a\n"
        "total: int\ntotal = 0\n")
    assert _repetidos(fonte) == {}
