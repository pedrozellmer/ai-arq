# -*- coding: utf-8 -*-
"""O aviso de fonte = anotação só diz "o comprimento foi medido" em linha de metro.

🩸 05/11/2026: "Fornecimento e instalação de split — 1 un" com "o comprimento foi
medido, mas do desenho da anotação" — a fonte era a nota "split a instalar".
📏 30 dias de cliente: 869 linhas em 56 projetos fora do metro.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules as er  # noqa: E402

_SRC = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                         "main.py"), encoding="utf-8").read()


@pytest.mark.parametrize("u", ["m", "ml", "ML", " m "])
def test_em_metro_a_frase_segue_a_de_antes(u):
    f = er.frase_da_fonte_anotacao(u)
    assert f.startswith(er.MARCA_FONTE_ANOTACAO)
    assert "o comprimento foi medido, mas do desenho da anotação" in f


@pytest.mark.parametrize("u", ["un", "m²", "m2", "vb", "m³", "kg", "", None])
def test_fora_do_metro_nao_diz_que_mediu(u):
    f = er.frase_da_fonte_anotacao(u)
    assert f.startswith(er.MARCA_FONTE_ANOTACAO), "o prefixo é o que a revisão mostra"
    assert "medido" not in f and "comprimento" not in f
    assert "não de medição" in f and "Confirme o serviço e a quantidade." in f


def test_a_frase_nova_nao_vira_nome_de_layer():
    """A observação é relida por `_layers_da_obs`: o aviso não pode ganhar layer."""
    import main as m
    for u in ("un", "m"):
        obs = er.frase_da_fonte_anotacao(u) + " Fonte: texto 'split a instalar' no layer COTA."
        assert m._layers_da_obs(obs) == ["COTA"], m._layers_da_obs(obs)


def test_o_motor_usa_a_funcao_com_a_unidade_normalizada():
    # 13/12: a quantidade da linha entra junto (linha em branco não diz "medido")
    assert "_fr_anot(normalized_unit, qty)" in _SRC


@pytest.mark.parametrize("q", [0, 0.0, "0", ""])
def test_em_metro_e_em_branco_nao_diz_que_mediu(q):
    f = er.frase_da_fonte_anotacao("ml", q)
    assert f.startswith(er.MARCA_FONTE_ANOTACAO)
    assert "medido" not in f and "comprimento" not in f
    assert f.endswith("a linha vem de uma anotação do desenho. Confirme o serviço e a quantidade.")


@pytest.mark.parametrize("q", [12.5, 1, "3,2", None])
def test_CONTROLE_em_metro_com_comprimento_a_frase_e_a_de_antes(q):
    assert er.frase_da_fonte_anotacao("ml", q) == er.frase_da_fonte_anotacao("ml")
    assert "o comprimento foi medido" in er.frase_da_fonte_anotacao("ml", q)


def test_fora_do_metro_a_quantidade_nao_muda_a_frase():
    for u in ("un", "m²", "vb"):
        assert er.frase_da_fonte_anotacao(u, 0) == er.frase_da_fonte_anotacao(u)


def test_a_frase_da_linha_em_branco_nao_vira_nome_de_layer():
    import main as m
    obs = er.frase_da_fonte_anotacao("ml", 0) + " Fonte: nota no layer G-ANNO-TEXT."
    assert m._layers_da_obs(obs) == ["G-ANNO-TEXT"], m._layers_da_obs(obs)
    assert "foi medido, mas do desenho da anotação. Confirme o \"" not in _SRC


# ── 13/12: a linha zerada DEPOIS de a frase nascer ────────────────────────
_RESTO = " Fonte: comprimento do layer G-ANNO-TEXT. | Comprimento NÃO medido (estimado)."


def test_a_linha_zerada_depois_perde_o_foi_medido():
    antes = er.frase_da_fonte_anotacao("ml") + _RESTO
    depois = er.frase_da_anotacao_apos_zerar(antes, "ml", 0)
    assert "o comprimento foi medido" not in depois
    assert depois == er.frase_da_fonte_anotacao("ml", 0) + _RESTO, "o resto da observação fica"


@pytest.mark.parametrize("u, q", [("ml", 12.5), ("m", "3"), ("un", 0), ("m²", 0), ("ml", "x")])
def test_CONTROLE_com_numero_ou_fora_do_metro_o_texto_nao_muda(u, q):
    antes = er.frase_da_fonte_anotacao("ml") + _RESTO
    assert er.frase_da_anotacao_apos_zerar(antes, u, q) == antes


def test_CONTROLE_observacao_sem_a_frase_volta_igual():
    for obs in ("", None, "Fonte: layer A-WALL, 12,5 m.", er.frase_da_fonte_anotacao("un")):
        assert er.frase_da_anotacao_apos_zerar(obs, "ml", 0) == str(obs or "")


def test_a_passada_final_fica_depois_do_selo_sem_medida_e_antes_da_planilha():
    i = _SRC.index("_sem_medida = _selos_sem_medida(all_items)")
    j = _SRC.index("_fr_apos_zerar(", i)
    assert 0 < j - i < 3500, "a troca da frase saiu de perto da última passada"
    assert "_it.quantity =" not in _SRC[j:j + 700] and "confidence" not in _SRC[j:j + 700], (
        "a passada só troca texto")
    k = _SRC.index("_STAGES_DIAGNOSTICO = frozenset({")
    assert '"motor:frase-da-anotacao-em-branco"' in _SRC[k:_SRC.index("})", k)]
