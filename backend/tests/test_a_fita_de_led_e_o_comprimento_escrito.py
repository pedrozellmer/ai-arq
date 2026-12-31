# -*- coding: utf-8 -*-
"""Dois achados do mesmo projeto (31/12/2026, job 1e7e4b59, PDF de iluminação).

1. FITA DE LED SE MEDE EM METRO. A regra de disciplina × unidade acusa qualquer
   linha de Iluminação em metro ("luminárias se contam em 'un', não em metros").
   Em 120 dias o aviso saiu 23 vezes, as 23 em fita de LED. Com a chave
   AVISO_DE_UN_POUPA_FITA_DE_LED em 1 a fita e o perfil de LED deixam de levar o
   aviso; em 0 (como nasce) só é contado (`motor:aviso-de-un-em-fita-de-led`).

2. O COMPRIMENTO ESCRITO NA PRANCHA, EM LINHA EM BRANCO. Só registro
   (`motor:comprimento-escrito-em-branco`): das linhas lineares em branco, quantas
   citam um comprimento e em quantas ele está no texto do PDF da prancha.
"""
import os
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules  # noqa: E402
import main  # noqa: E402

_CHAVE = "AVISO_DE_UN_POUPA_FITA_DE_LED"
_AVISO = "⚠ Revisar: luminárias se contam em 'un', não em metros"


# ═════════════════ 1. a fita de LED ═════════════════

@pytest.mark.parametrize("descricao", [
    "Fita de LED para cortineiro (com fonte)", "FITA LED 12V 3000K", "Fitas de led em sanca",
    "Perfil de LED em marcenaria", "Perfis de LED de embutir", "LED em perfil de alumínio",
])
def test_fita_e_perfil_de_led_se_medem_em_metro(descricao):
    assert engine_rules.luminaria_que_se_mede_em_metro(descricao)


@pytest.mark.parametrize("descricao", [
    "Luminária de embutir LED 12W", "Spot de LED", "Arandela", "Fita isolante",
    "Perfil de alumínio para forro", "Pendente", "Filed de luz", "", None,
    # "led" dentro de outra palavra não é LED
    "Fita de vedação Toledo", "Perfil Caledônia",
])
def test_CONTROLE_o_que_nao_e_fita_nem_perfil_de_led(descricao):
    assert not engine_rules.luminaria_que_se_mede_em_metro(descricao)


class _Item:
    def __init__(self, descricao, unit="m", discipline="Iluminação", qty=4.9,
                 obs="Tamanho indicado na planta.", ref="planta.pdf (p1)", origem="vision_pdf"):
        self.description, self.unit, self.discipline = descricao, unit, discipline
        self.quantity, self.observations, self.confidence = qty, obs, "confirmado"
        self.ref_sheet, self.origem = ref, origem


class _Projeto:
    total_area = 0


def _plausibilidade(itens, job_id="jobteste"):
    """Recorta e EXECUTA o laço de plausibilidade do `process_job`."""
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("        flagged_count = 0\n")
    fim = src.index("        # ── Calibração por DENSIDADE", i)
    codigo = textwrap.dedent(src[i:fim])
    logs = []
    exec(compile(codigo, "laco-de-plausibilidade", "exec"), {
        "all_items": itens, "project_data": _Projeto(), "job_id": job_id,
        "_check_plausibility": main._check_plausibility,
        "_DISCIPLINE_UNIT_MISMATCHES": main._DISCIPLINE_UNIT_MISMATCHES,
        "_chave_do_job": main._chave_do_job,
        "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, kw))})
    return logs


def _selo(it):
    return str(getattr(it.confidence, "value", it.confidence))


def test_CONTROLE_desligada_a_fita_leva_o_aviso_como_hoje_e_e_contada(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    fita, spot = _Item("Fita de LED para cortineiro"), _Item("Spot de LED")
    logs = _plausibilidade([fita, spot])
    assert fita.observations.endswith(_AVISO) and _selo(fita) == "estimado"
    assert spot.observations.endswith(_AVISO) and _selo(spot) == "estimado"
    assert logs == [("motor:aviso-de-un-em-fita-de-led", "linhas=1 liga=0", {"severity": "info"})]


def test_ligada_a_fita_nao_leva_o_aviso_nem_perde_o_selo(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    fita, perfil = _Item("Fita de LED para cortineiro"), _Item("Perfil de LED em marcenaria")
    logs = _plausibilidade([fita, perfil])
    for it in (fita, perfil):
        assert it.observations == "Tamanho indicado na planta." and _selo(it) == "confirmado"
    assert logs == [("motor:aviso-de-un-em-fita-de-led", "linhas=2 liga=1", {"severity": "info"})]


def test_CONTROLE_ligada_a_luminaria_em_metro_segue_avisada(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    spot = _Item("Spot de LED de embutir")
    assert _plausibilidade([spot]) == []
    assert spot.observations.endswith(_AVISO) and _selo(spot) == "estimado"


def test_CONTROLE_ligada_a_fita_em_metro_quadrado_segue_avisada(monkeypatch):
    """Só o aviso do METRO é poupado: fita em m² continua sendo unidade errada."""
    monkeypatch.setenv(_CHAVE, "1")
    fita = _Item("Fita de LED para cortineiro", unit="m²")
    assert _plausibilidade([fita]) == []
    assert "luminárias se contam em 'un', não em área" in fita.observations


def test_CONTROLE_ligada_fita_de_outra_disciplina_e_fita_em_un_nao_mudam(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    a, b = _Item("Fita de LED", discipline="Marcenaria"), _Item("Fita de LED", unit="un")
    assert _plausibilidade([a, b]) == []
    assert a.observations == b.observations == "Tamanho indicado na planta."


@pytest.mark.parametrize("valor", ["0", "", "sim", "true", "2"])
def test_CONTROLE_a_chave_so_liga_com_1(monkeypatch, valor):
    monkeypatch.setenv(_CHAVE, valor)
    fita = _Item("Fita de LED")
    assert _plausibilidade([fita])[0][1] == "linhas=1 liga=0"
    assert fita.observations.endswith(_AVISO)


def test_a_avaliacao_liga_so_para_ela(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evteste1", {_CHAVE: "1"})
    fita = _Item("Fita de LED")
    assert _plausibilidade([fita], job_id="evteste1")[0][1] == "linhas=1 liga=1"
    assert fita.observations == "Tamanho indicado na planta."
    outra = _Item("Fita de LED")
    assert _plausibilidade([outra], job_id="evoutro")[0][1] == "linhas=1 liga=0"


def test_a_chave_pode_ser_pedida_numa_avaliacao():
    assert _CHAVE in main._CHAVES_AVALIAVEIS


# ═════════════════ 2. o comprimento escrito ═════════════════

_OBS = ("Tamanho da fita indicado explicitamente na planta: 4,90m. | Estimativa: lido de PDF, "
        "não medido em geometria | Comprimento NÃO medido (estimado de PDF pela IA, não da "
        "geometria) — medimos a planta, mas comprimento de PDF não é confiável o bastante.")
_ditos = engine_rules.comprimentos_ditos_na_observacao
_conta = engine_rules.comprimento_escrito_em_linha_em_branco
_resumo = engine_rules.resumo_do_comprimento_escrito_em_branco


def _nums(*valores):
    return frozenset(int(round(v * 100)) for v in valores)


_PRANCHA = {("planta.pdf", 0): _nums(4.9, 3.2, 2.6)}


def _linha(qtd=0, obs=_OBS, un="m", arquivo="planta.pdf", pagina=0, origem="vision_pdf"):
    return {"arquivo": arquivo, "pagina": pagina, "unidade": un, "quantidade": qtd,
            "texto": obs, "origem": origem}


@pytest.mark.parametrize("obs, esperado", [
    (_OBS, [4.9]),
    ("comprimento de 4,90 m", [4.9]), ("3,20 m de fita", [3.2]), ("12.5 metros", [12.5]),
    ("perfil de 2,00 m e 3,50 m", [2.0, 3.5]), ("4,90m; 4,90 m", [4.9]),
    ("3 × 1,20 m = 3,60 m", [3.6]),
    # 🧪 CONTROLE: fator de conta, altura, área, inteiro, milhar, velocidade
    ("3x1,20 m", []), ("2 * 1,20 m", []), ("ponto a 1,10 m do piso", []), ("h=2,60 m", []),
    ("altura de 2,60 m", []), ("0,30 m acima da bancada", []), ("área de 12,50 m²", []),
    ("12,50 m2", []), ("5 m", []), ("1.234,56 m", []), ("12,5 m/s", []), ("", []), (None, []),
])
def test_os_comprimentos_ditos(obs, esperado):
    assert _ditos(obs) == esperado


@pytest.mark.parametrize("obs, esperado", [
    (_OBS, True), ("Comprimento cotado no detalhe 3: 2,40 m", True),
    ("valor informado na legenda", True),
    ("Tamanho não indicado na planta; estimado 4,5 m", False),
    ("não está escrito na prancha", False), ("estimativa visual de 4,5 m", False), ("", False),
])
def test_a_observacao_diz_que_esta_escrito(obs, esperado):
    assert engine_rules.a_observacao_diz_que_esta_escrito(obs) is esperado


def test_o_numero_da_observacao_esta_no_texto_da_prancha():
    assert _conta([_linha()], _PRANCHA) == {
        "brancas": 1, "um": 1, "varios": 0, "no_texto": 1, "diz_escrito": 1,
        "fora_do_texto": 0, "sem_texto": 0}


def test_no_texto_sem_a_frase_e_contado_sem_o_diz_escrito():
    r = _conta([_linha(obs="fita de 3,20 m no cortineiro")], _PRANCHA)
    assert (r["no_texto"], r["diz_escrito"]) == (1, 0)


def test_numero_que_nao_esta_na_prancha():
    r = _conta([_linha(obs="indicado na planta: 7,77 m")], _PRANCHA)
    assert (r["um"], r["no_texto"], r["fora_do_texto"], r["diz_escrito"]) == (1, 0, 1, 0)


def test_a_prancha_e_a_da_linha():
    r = _conta([_linha(pagina=1)], _PRANCHA)
    assert (r["um"], r["sem_texto"], r["no_texto"]) == (1, 1, 0)
    assert _conta([_linha(arquivo="outra.pdf")], _PRANCHA)["sem_texto"] == 1
    assert _conta([_linha(pagina=None)], _PRANCHA)["no_texto"] == 1


def test_CONTROLE_linha_sem_arquivo_nao_casa_com_prancha_sem_nome():
    sem_nome = {("", 0): _nums(4.9)}
    r = _conta([_linha(arquivo="")], sem_nome)
    assert (r["um"], r["sem_texto"], r["no_texto"]) == (1, 1, 0)
    r = _conta([_linha(arquivo="", pagina=None)], sem_nome)
    assert (r["um"], r["sem_texto"], r["no_texto"]) == (1, 1, 0)


def test_mais_de_um_comprimento_nao_se_escolhe():
    r = _conta([_linha(obs="perfil de 4,90 m e 3,20 m")], _PRANCHA)
    assert (r["brancas"], r["um"], r["varios"], r["no_texto"]) == (1, 0, 1, 0)


def test_as_brancas_sem_comprimento_entram_so_no_total():
    r = _conta([_linha(), _linha(obs="estimativa visual, sem cota")], _PRANCHA)
    assert (r["brancas"], r["um"]) == (2, 1)


@pytest.mark.parametrize("linha", [
    _linha(qtd=4.9),                                   # já tem número
    _linha(un="m²"), _linha(un="un"),                  # não é linear
    _linha(origem="revisao_cliente"),                  # número do cliente
    _linha(obs="estimativa visual, sem cota"),         # não cita comprimento
    _linha(qtd="x"),
])
def test_CONTROLE_linha_que_nao_gera_registro(linha):
    assert _conta([linha], _PRANCHA) == {}


def test_ml_tambem_e_linear_e_a_linha_nao_muda():
    l = _linha(un="ml")
    antes = dict(l)
    assert _conta([l], _PRANCHA)["no_texto"] == 1 and l == antes


def test_o_resumo():
    assert _resumo(_conta([_linha(), _linha(obs="perfil de 4,90 m e 3,20 m")], _PRANCHA)) == (
        "brancas=2 um=1 varios=1 no_texto=1 diz_escrito=1 fora_do_texto=0 sem_texto=0")


# ── no process_job ──

def _roda(itens, numeros="tem", quebra=False):
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("# 31/12: o comprimento ESCRITO na prancha em linha linear em branco")
    ini = src.rindex(chr(10), 0, i) + 1
    fim = src.index("# ── A CONTA NA OBSERVAÇÃO DA LINHA EM BRANCO (instrumento)", i)
    codigo = textwrap.dedent(src[ini:src.rindex(chr(10), 0, fim) + 1])
    logs = []
    ns = {"all_items": itens, "job_id": "jobteste",
          "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, job, kw))}
    if numeros == "tem":
        ns["_numeros_do_texto_por_prancha"] = dict(_PRANCHA)
    elif numeros == "vazio":
        ns["_numeros_do_texto_por_prancha"] = {}
    if quebra:
        import builtins
        real = builtins.__import__

        def _imp(nome, *a, **k):
            if nome == "engine_rules":
                raise RuntimeError("boom")
            return real(nome, *a, **k)
        ns["__builtins__"] = dict(vars(builtins), __import__=_imp)
    exec(compile(codigo, "passo-do-comprimento-escrito", "exec"), ns)
    return logs


_STAGE = "motor:comprimento-escrito-em-branco"


def test_o_log_e_gravado_e_a_linha_fica_igual():
    it = _Item("Fita de LED", qty=0, obs=_OBS)
    assert _roda([it]) == [(_STAGE, "brancas=1 um=1 varios=0 no_texto=1 diz_escrito=1 "
                                    "fora_do_texto=0 sem_texto=0", "jobteste",
                            {"severity": "info"})]
    assert (it.quantity, it.observations, it.confidence) == (0, _OBS, "confirmado")


def test_a_pagina_vem_do_ref_sheet():
    assert "sem_texto=1" in _roda([_Item("Fita de LED", qty=0, obs=_OBS,
                                         ref="planta.pdf (p2)")])[0][1]


@pytest.mark.parametrize("numeros", ["vazio", "nao-existe"])
def test_CONTROLE_projeto_sem_texto_de_pdf_nao_grava_nada(numeros):
    assert _roda([_Item("Fita de LED", qty=0, obs=_OBS)], numeros=numeros) == []


def test_CONTROLE_sem_linha_em_branco_com_comprimento_nao_ha_registro():
    assert _roda([_Item("Fita de LED", qty=4.9, obs=_OBS)]) == []


def test_um_erro_no_passo_nao_derruba_o_job():
    assert _roda([_Item("Fita de LED", qty=0, obs=_OBS)], quebra=True) == [
        (_STAGE, "FALHOU: boom", "jobteste", {"severity": "warning"})]
