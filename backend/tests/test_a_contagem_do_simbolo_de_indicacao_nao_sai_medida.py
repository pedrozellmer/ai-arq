# -*- coding: utf-8 -*-
"""A contagem cujo bloco FONTE é um símbolo de indicação não sai com selo.

🩸 14/12/2026 — prédio com a planta dentro de bloco. O símbolo que aponta a
porta corta-fogo no desenho (bloco com nome de indicação) saiu como a própria
peça em mais de dez linhas, de 13 a 122 un, seis com selo de medido. A marca
aponta a peça: pode haver mais de uma por peça, ou nenhuma.

🔑 Só rebaixa, e só o bloco FONTE da linha. Nome que COMEÇA por IND / IND. /
INDICADOR / INDICAÇÃO; "símbolo" e "seta" ficam de fora (vaga pintada no piso
e seta de fluxo são serviço).
🛑 Chave SELO_BLOCO_DE_INDICACAO_REBAIXA em 0: só anota
(`motor:bloco-de-indicacao`). Nomes de bloco sintéticos.
"""
import ast
import os
import re
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import engine_rules as er  # noqa: E402
from engine_rules import (  # noqa: E402
    nome_de_bloco_de_indicacao as e_indicacao,
    selo_apos_bloco_de_indicacao as regra,
)

NOMES = {"IND. PCF", "PCF-90", "Indicador de subida", "Tomada 2P+T", "IND PILAR NASCE",
         "Pilar 20x40", "SIMBOLO VAGA PNE"}
OBS_PCF = ("Fonte: 122 INSERTs do bloco 'IND. PCF' (CONTAGEM DE BLOCOS). "
           "Porta corta-fogo P90 conforme legenda.")


# ── o nome ───────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("nome", [
    "IND. PCF", "IND PILAR NASCE", "ind-flux", "IND_POR_JAN_1_75", "IND",
    "INDICADOR DE SUBIDA", "Indicador de descida", "Indicadores",
    "Indicação de passagem", "INDICACAO DE ACESSO", "INDICAÇÕES", "  Ind. Nível",
])
def test_nome_de_indicacao(nome):
    assert e_indicacao(nome) is True


@pytest.mark.parametrize("nome", [
    "INDESQ2", "INDIVIDUAL", "Individuais", "Cooktop de indução", "INDUSTRIAL 3P",
    "INDICE", "Tomada IND", "PCF IND.", "SIMBOLO VAGA PNE", "Símbolo acesso",
    "Seta Fluxo", "CHAMADA DE ENFERMEIRA", "P70", "", None, 7,
])
def test_CONTROLE_nome_que_nao_e_indicacao(nome):
    assert e_indicacao(nome) is False


# ── a regra ──────────────────────────────────────────────────────────────────
def test_o_caso_a_contagem_do_simbolo_perde_o_selo_com_o_motivo_na_frente():
    conf, obs, rebaixou = regra("confirmado", OBS_PCF, 122, "un", NOMES)
    assert (conf, rebaixou) == ("estimado", True)
    assert obs.startswith(er.MARCA_BLOCO_DE_INDICACAO + ": o bloco contado ('IND. PCF')")
    assert obs.endswith(OBS_PCF)
    # o essencial cabe no que a tela de revisão mostra
    assert "APONTA a peça" in obs[:110]


@pytest.mark.parametrize("obs, q, unit", [
    ("Fonte: 7 INSERTs do bloco 'Indicador de subida'.", 7, "un"),
    ("bloco IND PILAR NASCE contado: 3", 3.0, "pç"),
    ("Fonte: contagem de INSERTs dos blocos Indicador de subida. Soma: tipo 1 = 4 un + "
     "tipo 2 = 3 un = 7 un.", 7, "un"),
])
def test_outras_formas(obs, q, unit):
    assert regra("confirmado", obs, q, unit, NOMES)[2] is True


def test_a_quantidade_nao_muda_e_a_observacao_original_fica():
    _conf, obs, _ = regra("confirmado", OBS_PCF, 122, "un", NOMES)
    assert obs.count(OBS_PCF) == 1


# ── controles: o que NÃO rebaixa ─────────────────────────────────────────────
def test_CONTROLE_a_peca_de_verdade_fica_com_o_selo():
    obs = "Fonte: 61 INSERTs do bloco 'PCF-90' (CONTAGEM DE BLOCOS)."
    assert regra("confirmado", obs, 61, "un", NOMES) == ("confirmado", obs, False)


def test_CONTROLE_o_simbolo_citado_de_passagem_nao_rebaixa():
    """A fonte é a porta; o símbolo aparece depois, como conferência (29/09)."""
    obs = ("Fonte: 61 INSERTs do bloco 'PCF-90'. O bloco 'IND. PCF' (122 un) é o "
           "símbolo de indicação e não foi contado.")
    assert regra("confirmado", obs, 61, "un", NOMES) == ("confirmado", obs, False)


def test_CONTROLE_sem_os_nomes_reais_a_peca_citada_antes_nao_e_vista():
    """Por isso a regra recebe TODOS os nomes, e não só os de indicação."""
    obs = ("Fonte: 61 INSERTs do bloco 'PCF-90'. O bloco 'IND. PCF' (122 un) é o "
           "símbolo de indicação e não foi contado.")
    assert regra("confirmado", obs, 61, "un", {"IND. PCF"})[2] is True


def test_CONTROLE_simbolo_de_vaga_e_servico():
    obs = "Fonte: 4 INSERTs do bloco 'SIMBOLO VAGA PNE'."
    assert regra("confirmado", obs, 4, "un", NOMES) == ("confirmado", obs, False)


@pytest.mark.parametrize("conf", ["estimado", "", None])
def test_CONTROLE_so_mexe_em_quem_tem_selo(conf):
    assert regra(conf, OBS_PCF, 122, "un", NOMES) == (conf, OBS_PCF, False)


@pytest.mark.parametrize("unit", ["m", "m²", "ml", "kg", "vb", "", None])
def test_CONTROLE_so_vale_pra_CONTAGEM(unit):
    assert regra("confirmado", OBS_PCF, 122, unit, NOMES)[2] is False


def test_CONTROLE_sem_a_palavra_bloco_nao_rebaixa():
    obs = "Texto 'IND. PCF' aparece 122 vezes na prancha."
    assert regra("confirmado", obs, 122, "un", NOMES) == ("confirmado", obs, False)


def test_CONTROLE_nome_por_prefixo_nao_casa():
    obs = "Fonte: 9 INSERTs do bloco 'IND. PCF-2'."
    assert regra("confirmado", obs, 9, "un", NOMES)[2] is False


@pytest.mark.parametrize("nomes", [None, set(), {}])
def test_sem_nomes_nao_rebaixa(nomes):
    assert regra("confirmado", OBS_PCF, 122, "un", nomes) == ("confirmado", OBS_PCF, False)


def test_a_marca_e_de_rebaixamento():
    """Senão a chave do selo promove de novo a linha que a regra rebaixou."""
    assert er.MARCA_BLOCO_DE_INDICACAO in er.MARCAS_DE_REBAIXAMENTO
    _c, obs, _ = regra("confirmado", OBS_PCF, 122, "un", NOMES)
    assert er.marca_de_rebaixamento(obs) == er.MARCA_BLOCO_DE_INDICACAO


def test_a_marca_nao_colide_com_as_outras():
    outras = [m for m in er.MARCAS_DE_REBAIXAMENTO if m != er.MARCA_BLOCO_DE_INDICACAO]
    assert not any(er.MARCA_BLOCO_DE_INDICACAO in m or m in er.MARCA_BLOCO_DE_INDICACAO
                   for m in outras)


# ── o laço de produção ───────────────────────────────────────────────────────
def _no_laco(liga, obs=OBS_PCF, qty=122, nomes=NOMES):
    from test_medicao_estava_na_observacao import _laco_de_itens_de_producao
    item = {"item_num": "1", "description": "Porta corta-fogo P90", "unit": "un",
            "quantity": qty, "confidence": "confirmado", "observations": obs}
    itens, esc, _ = _laco_de_itens_de_producao(
        [item], areas={}, compr={},
        extra={"_nomes_ind": set(nomes), "_liga_ind": liga, "_linhas_ind": [],
               "_blocos_n": {"IND. PCF": 122, "PCF-90": 61}})
    return itens[0], esc["_linhas_ind"]


def test_no_laco_desligada_o_selo_fica_e_a_linha_e_anotada():
    item, linhas = _no_laco(False)
    assert item.confidence.value == "confirmado", item.observations
    assert er.MARCA_BLOCO_DE_INDICACAO not in item.observations
    assert len(linhas) == 1 and linhas[0].startswith("Porta corta-fogo P90=122")


def test_no_laco_ligada_a_linha_perde_o_selo_com_o_motivo():
    item, linhas = _no_laco(True)
    assert item.confidence.value == "estimado"
    assert er.MARCA_BLOCO_DE_INDICACAO in item.observations
    assert item.quantity == 122
    assert len(linhas) == 1


def test_CONTROLE_no_laco_ligada_a_peca_de_verdade_fica_com_o_selo():
    obs = "Fonte: 61 INSERTs do bloco 'PCF-90' (CONTAGEM DE BLOCOS)."
    item, linhas = _no_laco(True, obs=obs, qty=61)
    assert item.confidence.value == "confirmado", item.observations
    assert linhas == []


def test_CONTROLE_no_laco_sem_bloco_de_indicacao_no_arquivo_nada_roda():
    item, linhas = _no_laco(True, nomes=())
    assert item.confidence.value == "confirmado"
    assert linhas == []


# ── o motor chama a regra, com a chave desligada por padrão ──────────────────
# ── o motor chama a regra, com a chave desligada por padrão ──────────────────
_MAIN = os.path.join(os.path.dirname(_AQUI), "main.py")


def _fonte():
    with open(_MAIN, encoding="utf-8") as f:
        return f.read()


def test_o_motor_chama_a_regra_com_todos_os_nomes_do_arquivo():
    arvore = ast.parse(_fonte())
    chamadas = [c for c in ast.walk(arvore) if isinstance(c, ast.Call)
                and getattr(c.func, "id", None) == "_regra_ind"]
    assert len(chamadas) == 1
    assert [getattr(a, "id", None) for a in chamadas[0].args] == [
        "conf", "obs_raw", "qty", "normalized_unit", "_nomes_ind"]
    fonte = _fonte()
    assert '_nomes_ind = set(_blocos_n) | set(_soma_bl.get("grupos") or {})' in fonte


def test_so_troca_o_selo_com_a_chave_e_anota_sempre():
    fonte = _fonte()
    i = fonte.index("_conf_in, _obs_in, _era_ind = _regra_ind(")
    bloco = fonte[i:i + 700]
    anota = bloco.index('_linhas_ind.append("%s=%s" % (str(desc)[:28], qty))')
    liga = bloco.index("if _liga_ind:")
    troca = bloco.index("conf, obs_raw = _conf_in, _obs_in")
    marca = bloco.index("_rebaixado_pela_fonte = True")
    assert bloco.index("if _era_ind:") < anota < liga < troca < marca
    assert '_liga_ind = _chave_do_job(job_id, "SELO_BLOCO_DE_INDICACAO_REBAIXA") == "1"' in fonte
    assert not re.search(r'SELO_BLOCO_DE_INDICACAO_REBAIXA"\s*,\s*"1"', fonte)


def test_a_chave_esta_na_lista_das_que_a_avaliacao_aceita():
    fonte = _fonte()
    i = fonte.index('"SELO_BLOCO_DESCARTADO_REBAIXA",')
    assert '"SELO_BLOCO_DE_INDICACAO_REBAIXA",' in fonte[i:fonte.index("})", i)]


def test_o_registro_esta_na_lista_de_diagnostico_e_sai_com_a_chave_desligada():
    fonte = _fonte()
    i = fonte.index("_STAGES_DIAGNOSTICO = frozenset({")
    assert '"motor:bloco-de-indicacao"' in fonte[i:fonte.index("})", i)]
    assert fonte.count('"motor:bloco-de-indicacao"') == 2
    j = fonte.index('_log_error("motor:bloco-de-indicacao"')
    antes = fonte[j - 200:j]
    assert "if _linhas_ind:" in antes and "_liga_ind" not in antes
