# -*- coding: utf-8 -*-
"""A contagem de bloco que a troca de unidade pelo nome zerava (13/12/2026).

"Soleira de granito — 4 un", fonte "4 INSERTs do bloco SOLEIRA". O motor troca
a unidade para `ml` (soleira é palavra de item linear) e zera a quantidade,
porque contagem não é comprimento. A contagem que o desenho prova sai da
coluna e fica só na observação.

A regra nasce DESLIGADA (`CONTAGEM_DE_BLOCO_FICA_EM_UNIDADE`): desligada, só
registra onde agiria.
"""
import io
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)

import engine_rules as er  # noqa: E402

BLOCOS = {"SOLEIRA (tipo 4)": 4, "Eletrocalha (tipo 2)": 18, "P70": 72, "PISO TATIL": 30}
OBS_SOLEIRA = "Fonte: 4 INSERTs do bloco 'SOLEIRA (tipo 4)' — CONTAGEM DE BLOCOS."


def _fonte(nome):
    return io.open(os.path.join(_BACKEND, nome), encoding="utf-8").read()


def _regra(obs, q, de, para, blocos=BLOCOS, descricao=""):
    return er.contagem_que_a_troca_de_unidade_zeraria(obs, q, de, para, blocos, descricao=descricao)


# ── quando a regra reconhece ──────────────────────────────────────────────
def test_a_soleira_contada_pelo_bloco():
    assert _regra(OBS_SOLEIRA, 4, "un", "ml") == "SOLEIRA (tipo 4)"


def test_a_eletrocalha_contada_em_pecas_e_o_item_que_ia_para_area():
    obs = "Fonte: 18 INSERTs do bloco 'Eletrocalha (tipo 2)'."
    assert _regra(obs, 18, "un", "ml") == "Eletrocalha (tipo 2)"
    assert _regra(obs, 18, "pç", "m²") == "Eletrocalha (tipo 2)"


# ── quando não reconhece ──────────────────────────────────────────────────
def test_CONTROLE_numero_diferente_da_contagem_do_bloco_nao_vale():
    assert _regra(OBS_SOLEIRA, 5, "un", "ml") == ""
    assert _regra(OBS_SOLEIRA, 4.5, "un", "ml") == ""
    assert _regra(OBS_SOLEIRA, 0, "un", "ml") == ""


def test_CONTROLE_sem_citar_bloco_ou_com_bloco_que_a_extracao_nao_tem():
    assert _regra("Fonte: 4 soleiras contadas visualmente na planta.", 4, "un", "ml") == ""
    assert _regra("Fonte: 4 INSERTs do bloco 'SOLEIRA NOVA'.", 4, "un", "ml",
                  blocos={"OUTRO": 4}) == ""
    assert _regra(OBS_SOLEIRA, 4, "un", "ml", blocos={}) == ""


def test_CONTROLE_a_linha_que_nao_era_contagem_segue_a_regra_antiga():
    """Metro que vira unidade, ou área que vira metro, continua zerando: o
    número de metro não é contagem de bloco."""
    assert _regra(OBS_SOLEIRA, 4, "ml", "un") == ""
    assert _regra(OBS_SOLEIRA, 4, "m²", "ml") == ""


def test_troca_que_nao_muda_a_grandeza_nao_e_caso_desta_regra():
    assert _regra(OBS_SOLEIRA, 4, "un", "cj") == ""
    assert _regra(OBS_SOLEIRA, 4, "un", "vb") == ""


def test_o_piso_tatil_com_a_placa_escrita_continua_virando_conta():
    obs = "Fonte: 30 INSERTs do bloco 'PISO TATIL'."
    desc = "Piso tátil direcional 25x25 cm"
    assert er.placa_de_piso_tatil(desc), "o caso do controle depende da placa lida"
    assert _regra(obs, 30, "un", "m²", descricao=desc) == ""
    # sem a placa na descrição a contagem é o que há
    assert _regra(obs, 30, "un", "m²", descricao="Piso tátil direcional") == "PISO TATIL"


def test_a_regra_antiga_da_troca_nao_mudou():
    q, nota = er.quantidade_apos_troca_de_unidade(4, "un", "ml", descricao="Soleira")
    assert q == 0 and "EM BRANCO DE PROPÓSITO" in nota and "4 un" in nota


# ── como o motor usa ──────────────────────────────────────────────────────
def test_nasce_desligada_e_avaliavel():
    main = _fonte("main.py")
    i = main.index("_CHAVES_AVALIAVEIS = frozenset({")
    assert '"CONTAGEM_DE_BLOCO_FICA_EM_UNIDADE"' in main[i:main.index("})", i)]
    bloco = main[main.index("_bloco_ct = _ct_zeraria("):main.index("[contagem-fica-em-unidade] falhou")]
    assert 'if _liga_ct == "1":' in bloco
    assert bloco.index("_log_error(") < bloco.index('if _liga_ct == "1":'), (
        "o registro tem de sair com a chave desligada também")
    assert "normalized_unit, unit_corrected = original_unit, False" in bloco
    # a nota só entra com a chave ligada, e antes de a unidade voltar
    assert bloco.index('if _liga_ct == "1":') < bloco.index("_nota_ct(qty, original_unit, normalized_unit)")
    assert (bloco.index("_nota_ct(qty, original_unit, normalized_unit)")
            < bloco.index("normalized_unit, unit_corrected = original_unit, False"))


def test_o_registro_esta_na_lista_de_diagnostico():
    main = _fonte("main.py")
    i = main.index("_STAGES_DIAGNOSTICO = frozenset({")
    assert '"motor:contagem-fica-em-unidade"' in main[i:main.index("})", i)]
    assert main.count('"motor:contagem-fica-em-unidade"') == 2


def test_so_o_caminho_do_cad_ganhou_a_regra():
    """No PDF não há bloco contado: o outro ponto de normalização não muda."""
    main = _fonte("main.py")
    assert main.count("_ct_zeraria(") == 1
    assert main.count("Unidade ajustada de {original_unit}") == 2


@pytest.mark.parametrize("ligada, unidade_final, zera", [("0", "ml", True), ("1", "un", False)])
def test_o_desfecho_com_a_chave_desligada_e_ligada(ligada, unidade_final, zera):
    """O trecho do motor, refeito aqui com as mesmas funções: desligada a linha
    troca de unidade e zera como hoje; ligada fica em `un` com a contagem."""
    import main
    desc, de, q = "Soleira de granito em nível — tipo 4", "un", 4
    para, trocou = main._normalize_unit_for_item(desc, de)
    assert (para, trocou) == ("ml", True)
    if trocou and _regra(OBS_SOLEIRA, q, de, para, descricao=desc) and ligada == "1":
        para, trocou = de, False
    if trocou:
        q, _nota = er.quantidade_apos_troca_de_unidade(q, de, para, descricao=desc)
    assert para == unidade_final and (q == 0) is zera


# ── a nota e a fusão ──────────────────────────────────────────────────────
def test_a_nota_diz_a_contagem_e_a_unidade_do_orcamento():
    n = er.nota_da_contagem_mantida(4, "un", "ml")
    assert n.startswith(er.MARCA_CONTAGEM_MANTIDA)
    assert "não comprimento" in n and "contou 4 un" in n and "orçado em ml" in n
    assert "não área" in er.nota_da_contagem_mantida(30.0, "un", "m²")


def test_a_nota_nao_vira_nome_de_layer():
    import main as m
    obs = er.nota_da_contagem_mantida(4, "un", "ml") + " Fonte: bloco no layer A-FLOR-SOLE."
    assert m._layers_da_obs(obs) == ["A-FLOR-SOLE"], m._layers_da_obs(obs)


def test_a_fusao_de_duas_contagens_mantidas_fica_em_unidade():
    """Sem o guarda, `_pick_best_unit` devolve `ml` e a linha fundida sai
    com o número de contagem em metro."""
    import main
    nota = er.nota_da_contagem_mantida(4, "un", "ml")
    escolhida = main._pick_best_unit(["un", "un"], "Soleira de granito")
    assert escolhida == "ml", "é o caso que o guarda existe para segurar"
    assert er.unidade_da_fusao_com_contagem_mantida(
        ["un", "un"], [nota + " Fonte: bloco.", "Fonte: bloco."], escolhida) == "un"


def test_CONTROLE_sem_a_nota_a_fusao_escolhe_como_antes():
    assert er.unidade_da_fusao_com_contagem_mantida(
        ["un", "un"], ["Fonte: bloco.", ""], "ml") == "ml"
    assert er.unidade_da_fusao_com_contagem_mantida(["un", "un"], [None, None], "ml") == "ml"


def test_CONTROLE_unidades_diferentes_na_familia_seguem_a_escolha_de_antes():
    nota = er.nota_da_contagem_mantida(4, "un", "ml")
    assert er.unidade_da_fusao_com_contagem_mantida(
        ["un", "ml"], [nota, ""], "ml") == "ml"


def test_a_fusao_do_motor_chama_o_guarda_logo_depois_da_escolha():
    main = _fonte("main.py")
    i = main.index("chosen_unit = _pick_best_unit(units, best.description)")
    trecho = main[i:i + 700]
    assert "chosen_unit = _un_fusao_ct(" in trecho
    assert trecho.index("_un_fusao_ct(") < trecho.index("unit_changed = len(set(units)) > 1")
    assert main.count("= _pick_best_unit(") == 1, "apareceu outra fusão: ela precisa do guarda"


def test_o_bloco_da_regra_nao_se_passa_por_ponto_de_troca_de_unidade():
    """O guarda de 14/09 exige a régua do número em todo `if unit_corrected:`.
    O bloco desta regra não reescreve a unidade; a condição dele diz isso, e
    os dois pontos de troca continuam sendo dois."""
    main = _fonte("main.py")
    assert main.count("if unit_corrected and _blocos_n:") == 1
    i = main.index("if unit_corrected and _blocos_n:")
    j = main.index("quantidade_apos_troca_de_unidade as _qtd_troca", i)
    assert "if unit_corrected:" in main[i:j], "a régua tem de vir depois, no bloco da troca"
    assert main.count('_chave_do_job(job_id, "CONTAGEM_DE_BLOCO_FICA_EM_UNIDADE")') == 1
