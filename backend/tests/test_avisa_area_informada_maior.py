# -*- coding: utf-8 -*-
"""Quem informou bem mais área do que a planta deu é avisado.

🩸 28/12/2026 — job fc9f9766: o cliente informou 7.490 m² no envio, a planta
deu 3.092 m² e a planilha saiu sem uma palavra sobre a diferença. O aviso de
divergência só fala a partir de 25× — corte alto de propósito, porque informar
a área de REFORMA de um prédio maior é legítimo. Esse motivo só vale pra um
lado: quem informa a área de intervenção informa MENOS do que a planta mede.

🔑 AVISA_AREA_INFORMADA_MAIOR=1 põe o aviso nos avisos do projeto quando a
informada é de 1,5× a 25× a lida; com 0 só registra
(`motor:area-informada-maior`). A área usada não muda: segue a da planta.

📏 120 dias, clientes, projeto concluído com as duas áreas: 160; informada
maior entre 1,3× e 25×: 23 (1 abaixo de 1,5×). Entre 1,05× e 1,3× há 5 —
construída × útil, que não é erro; o corte fica acima.
🪤 Executa o ramo do `process_job` recortado do fonte (não reimplementa).
"""
import os
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules  # noqa: E402
import main  # noqa: E402

_CHAVE = "AVISA_AREA_INFORMADA_MAIOR"
_STAGE = "motor:area-informada-maior"
_AVISO = ("⚠ Confira a área: você informou 7.490 m² no envio e a planta mede "
          "3.092 m² (2,4× menos). Usamos a medição da planta. Se a área que você "
          "informou é a do projeto inteiro, pode ter faltado prancha neste envio "
          "(outro pavimento, outro bloco) — reenvie com todas.")
_razao = engine_rules.area_informada_maior_que_a_lida


# ───────────────────────── a régua ─────────────────────────

def test_o_caso_2_4_vezes():
    assert abs(_razao(7490, 3092.29) - 2.4222) < 0.001


@pytest.mark.parametrize("informada, lida", [(150, 100), (215, 140), (2499, 100)])
def test_de_1_5_ate_25_vezes_e_caso(informada, lida):
    assert _razao(informada, lida) == pytest.approx(informada / lida)


@pytest.mark.parametrize("informada, lida", [
    (100, 100),        # igual
    (105, 100),        # arredondamento
    (129, 100),        # construída × útil
    (149, 100),        # logo abaixo do corte
])
def test_CONTROLE_abaixo_do_corte_nao_e_caso(informada, lida):
    assert _razao(informada, lida) is None


@pytest.mark.parametrize("informada, lida", [(31, 30995.8), (40, 100), (99, 100)])
def test_CONTROLE_quem_informou_MENOS_nao_e_caso(informada, lida):
    """Área de intervenção dentro de um prédio maior: legítimo."""
    assert _razao(informada, lida) is None


@pytest.mark.parametrize("informada, lida", [(2500, 100), (30995.8, 31)])
def test_CONTROLE_de_25_vezes_pra_cima_e_do_aviso_de_divergencia(informada, lida):
    assert _razao(informada, lida) is None


@pytest.mark.parametrize("informada, lida", [(0, 100), (100, 0), (None, 100), (100, None),
                                             ("x", 100), (-5, 100), (100, -5)])
def test_CONTROLE_sem_uma_das_duas_areas_nao_ha_razao(informada, lida):
    assert _razao(informada, lida) is None


def test_os_dois_cortes_nao_se_cruzam():
    assert 1.3 < engine_rules.RAZAO_AREA_INFORMADA_MAIOR < engine_rules.RAZAO_AREA_DIVERGENTE
    assert engine_rules.RAZAO_AREA_DIVERGENTE == 25


# ───────────────────────── a frase ─────────────────────────

def test_a_frase_do_caso():
    assert main._aviso_area_informada_maior(7490, 3092.29) == _AVISO


def test_a_frase_formata_milhar_so_no_numero():
    f = main._aviso_area_informada_maior(22026, 1075)
    assert "você informou 22.026 m² no envio e a planta mede 1.075 m² (20,5× menos)." in f
    assert "Usamos a medição da planta. Se a área" in f, "a pontuação da frase fica"


def test_a_frase_nao_carrega_a_marca_do_aviso_que_a_rota_apaga():
    """'não trazia' é como o /inform-area reconhece (e apaga) o aviso da área
    informada que virou base — este aviso não pode sumir junto."""
    assert "não trazia" not in _AVISO


# ───────────────────────── o ramo do process_job ─────────────────────────

class _Projeto:
    def __init__(self, lida, avisos=None):
        self.total_area = lida
        self.warnings = avisos


def _roda(informada, lida, job_id=None, sem_chave_do_job=False, avisos=None):
    """Recorta e EXECUTA o ramo 'o cliente informou E a planta mediu'."""
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("# 🛑 AVISA_AREA_INFORMADA_MAIOR NASCE DESLIGADA")
    ini = src.rindex("_med = float(project_data.total_area or 0)", 0, i)
    ini = src.rindex(chr(10), 0, ini) + 1
    fim = src.index("elif not (project_data.total_area or 0):", i)
    codigo = textwrap.dedent(src[ini:src.rindex(chr(10), 0, fim) + 1])
    logs = []
    pd = _Projeto(lida, avisos)
    ns = {
        "project_data": pd, "_uta": float(informada),
        "_aviso_area_informada_maior": main._aviso_area_informada_maior,
        "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, kw)),
        "job_id": job_id or "jobteste",
    }
    if not sem_chave_do_job:
        ns["_chave_do_job"] = main._chave_do_job
    exec(compile(codigo, "ramo-das-duas-areas", "exec"), ns)
    return pd, logs


def test_CONTROLE_desligada_registra_e_nao_avisa(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    pd, logs = _roda(7490, 3092.29)
    assert not pd.warnings
    assert logs == [(_STAGE, "informada 7490.0 m² × lida 3092.29 m² (2.42×) liga=0",
                     {"severity": "info"})], logs


def test_ligada_o_aviso_entra_e_a_area_usada_nao_muda(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    pd, logs = _roda(7490, 3092.29)
    assert pd.warnings == [_AVISO] and pd.total_area == 3092.29
    assert logs[0][1].endswith("liga=1") and len(logs) == 1


def test_ligada_os_avisos_que_ja_existiam_ficam(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    pd, _ = _roda(7490, 3092.29, avisos=["um aviso de antes"])
    assert pd.warnings == ["um aviso de antes", _AVISO]


@pytest.mark.parametrize("informada, lida", [(3092.29, 3092.29), (3200, 3092.29),
                                             (4500, 3092.29), (1500, 3092.29)])
def test_CONTROLE_ligada_abaixo_do_corte_ou_informou_menos_nada_acontece(
        monkeypatch, informada, lida):
    monkeypatch.setenv(_CHAVE, "1")
    pd, logs = _roda(informada, lida)
    assert not pd.warnings and logs == []


@pytest.mark.parametrize("informada, lida", [(31, 30995.8), (30995.8, 31)])
def test_CONTROLE_ligada_25_vezes_segue_com_o_aviso_de_divergencia_e_so_ele(
        monkeypatch, informada, lida):
    monkeypatch.setenv(_CHAVE, "1")
    pd, logs = _roda(informada, lida)
    assert len(pd.warnings) == 1 and "uma diferença de 1.000×" in pd.warnings[0]
    assert [s for s, _, _ in logs] == ["motor:area-divergente"]


def test_ligada_sem_a_funcao_da_chave_por_job_le_o_ambiente(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    pd, _ = _roda(7490, 3092.29, sem_chave_do_job=True)
    assert pd.warnings == [_AVISO]


def test_a_avaliacao_liga_so_para_ela(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evarea01", {_CHAVE: "1"})
    da_avaliacao, _ = _roda(7490, 3092.29, job_id="evarea01")
    do_cliente, _ = _roda(7490, 3092.29, job_id="cliente01")
    assert da_avaliacao.warnings == [_AVISO] and not do_cliente.warnings


@pytest.mark.parametrize("valor", ["", "0", "true", "sim", "2"])
def test_CONTROLE_a_chave_so_liga_com_1(monkeypatch, valor):
    monkeypatch.setenv(_CHAVE, valor)
    pd, logs = _roda(7490, 3092.29)
    assert not pd.warnings and logs[0][1].endswith("liga=0")


def test_a_chave_pode_ser_pedida_numa_avaliacao():
    assert _CHAVE in main._CHAVES_AVALIAVEIS


def test_um_erro_na_regua_nao_derruba_o_job(monkeypatch):
    def _quebra(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(engine_rules, "area_informada_maior_que_a_lida", _quebra)
    monkeypatch.setenv(_CHAVE, "1")
    pd, logs = _roda(7490, 3092.29)
    assert not pd.warnings
    assert logs == [(_STAGE, "FALHOU: boom", {"severity": "warning"})], logs


def test_o_corte_do_aviso_de_divergencia_no_motor_e_o_mesmo_da_regua():
    """As duas réguas dividem a reta no mesmo ponto — sem buraco nem sobra."""
    from _corpo import fonte
    assert fonte("main.py").count("if _razao >= 25:") == 1
