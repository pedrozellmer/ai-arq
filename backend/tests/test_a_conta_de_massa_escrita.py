# -*- coding: utf-8 -*-
"""A conta de MASSA escrita na observação que não bate com a coluna (31/12/2026).

🩸 job 27e1a1a4 (PDF de pavimentação): a observação diz "1.793,31 m² × 0,05 m ×
2,4 t/m³ ≈ 215,20 m³ × 2,4 ≈ 394,53 t" e a coluna saiu com 394,53 t — a conta
escrita dá 215,20. SÓ REGISTRO (`motor:massa-conta-escrita`): o número e a
observação não mudam, e não há chave.
"""
import os
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules  # noqa: E402
import main  # noqa: E402

_STAGE = "motor:massa-conta-escrita"
_CASO = ("Fonte: área do pavimento 1.793,31 m² × 0,05 m × 2,4 t/m³ ≈ 215,20 m³ × 2,4 ≈ "
         "394,53 t. Confirmar a densidade com a usina.")
_confere = engine_rules.conferencia_da_conta_de_massa


class _Item:
    def __init__(self, qty, obs, unit="t", origem="vision_pdf"):
        self.description = "Concreto asfáltico usinado a quente, capa"
        self.unit, self.quantity, self.observations = unit, qty, obs
        self.origem = origem
        self.confidence = "estimado"


# ───────────────────────── a régua ─────────────────────────

def test_o_caso_a_coluna_e_quase_o_dobro_da_conta():
    c = _confere(_CASO, 394.53, "t")
    assert c and abs(c["calculado"] - 215.1972) < 1e-6 and abs(c["razao"] - 1.8333) < 0.0001


@pytest.mark.parametrize("coluna", [215.2, 215.0, 211.0, 219.4])
def test_CONTROLE_coluna_que_e_a_conta_nao_diverge(coluna):
    """2% de folga: cabe o arredondamento."""
    assert _confere(_CASO, coluna, "t") is None


@pytest.mark.parametrize("coluna", [210.0, 220.5, 107.6, 430.4])
def test_fora_dos_dois_por_cento_diverge_pros_dois_lados(coluna):
    assert _confere(_CASO, coluna, "t")


@pytest.mark.parametrize("obs, coluna, un, massa", [
    ("120 m² × 5 cm × 2,4 t/m³", 30.0, "t", 14.4),               # espessura em cm
    ("120 m2 x 50 mm x 2.4 t/m3", 30.0, "t", 14.4),              # em mm, x e ponto
    ("120 m² × 0,05 m × 2.400 kg/m³", 30.0, "t", 14.4),          # densidade em kg/m³, linha em t
    ("120 m² × 0,05 m × 2,4 t/m³", 30000.0, "kg", 14400.0),      # densidade em t/m³, linha em kg
    ("120 m² × 0,05 m × 2400 kg/m³", 30000.0, "KG", 14400.0),
    ("1.200,5 m² * 0,10 m * 2,5 ton/m³", 500.0, "ton", 300.125),
])
def test_as_unidades_da_espessura_e_da_densidade(obs, coluna, un, massa):
    c = _confere(obs, coluna, un)
    assert c and abs(c["calculado"] - massa) < 1e-6, c


def test_CONTROLE_duas_contas_nao_ha_a_quem_comparar():
    assert _confere(_CASO + " Binder: 1.793,31 m² × 0,04 m × 2,4 t/m³.", 394.53, "t") is None


@pytest.mark.parametrize("obs", [
    "área 1.793,31 m² × 0,05 m = 89,67 m³ de massa asfáltica",       # sem densidade
    "89,67 m³ × 2,4 t/m³ = 215,2 t",                                  # volume × densidade
    "1.793,31 m² × 2,4 t/m³",                                         # sem espessura
    "1.793,31 m × 0,05 m × 2,4 t/m³",                                 # não é área
    "1.793,31 m² × 0,05 m × 2,4 t/m²",                                # não é densidade
    "taxa de 2,4 t/m³ conforme a usina", "", None,
])
def test_CONTROLE_so_a_forma_area_espessura_densidade(obs):
    assert _confere(obs, 394.53, "t") is None


@pytest.mark.parametrize("un", ["m³", "m²", "un", "vb", "", None])
def test_CONTROLE_linha_que_nao_e_de_massa(un):
    assert _confere(_CASO, 394.53, un) is None


@pytest.mark.parametrize("qtd", [0, None, -3, "x", ""])
def test_CONTROLE_sem_quantidade_nao_ha_o_que_conferir(qtd):
    assert _confere(_CASO, qtd, "t") is None


# ───────────────────────── o passo ─────────────────────────

def test_so_conta_e_a_linha_nao_muda():
    it = _Item(394.53, _CASO)
    assert main._registra_conta_de_massa([it]) == (1, ["394,53/215,20=1.83"])
    assert (it.quantity, it.observations, it.confidence) == (394.53, _CASO, "estimado")


def test_cad_tambem_entra_e_o_numero_do_cliente_nao():
    assert main._registra_conta_de_massa([_Item(394.53, _CASO, origem="dxf_geom")])[0] == 1
    assert main._registra_conta_de_massa([_Item(394.53, _CASO, origem="revisao_cliente")]) == (0, [])


def test_o_registro_guarda_ate_quatro_exemplos():
    n, ex = main._registra_conta_de_massa([_Item(300.0 + i, _CASO) for i in range(6)])
    assert n == 6 and len(ex) == 4 and ex[0] == "300,00/215,20=1.39"


def test_item_estranho_nao_derruba():
    class _Torto:
        unit, quantity, observations = "t", "muito", _CASO
    assert main._registra_conta_de_massa([_Torto(), _Item(394.53, _CASO)])[0] == 1


# ───────────────────────── no process_job ─────────────────────────

def _roda(itens, funcao=None):
    """Recorta e EXECUTA o trecho do `process_job` que chama o passo."""
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("# 31/12: a conta de MASSA escrita na observação")
    ini = src.rindex(chr(10), 0, i) + 1
    fim = src.index("# 🛑 ACO_CONFERE_A_CONTA_ESCRITA NASCE DESLIGADA", i)
    codigo = textwrap.dedent(src[ini:src.rindex(chr(10), 0, fim) + 1])
    logs = []
    exec(compile(codigo, "passo-da-conta-de-massa", "exec"), {
        "all_items": itens, "job_id": "jobteste",
        "_registra_conta_de_massa": funcao or main._registra_conta_de_massa,
        "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, job, kw))})
    return logs


def test_o_log_e_gravado_e_a_linha_fica_igual():
    it = _Item(394.53, _CASO)
    assert _roda([it]) == [(_STAGE, "linhas=1 coluna/conta=394,53/215,20=1.83", "jobteste",
                            {"severity": "info"})]
    assert (it.quantity, it.observations) == (394.53, _CASO)


def test_CONTROLE_sem_linha_divergente_nao_ha_registro():
    assert _roda([_Item(215.2, _CASO), _Item(12.0, "sem conta", unit="m³")]) == []


def test_um_erro_no_passo_nao_derruba_o_job():
    def _quebra(*a, **k):
        raise RuntimeError("boom")
    assert _roda([], funcao=_quebra) == [(_STAGE, "FALHOU: boom", "jobteste",
                                          {"severity": "warning"})]


def test_o_passo_esta_dentro_do_process_job_antes_da_conta_do_aco():
    from _corpo import fonte
    src = fonte("main.py")
    assert src.count("_registra_conta_de_massa(all_items)") == 1
    assert src.index("_registra_conta_de_massa(all_items)") < src.index(
        "# 🛑 ACO_CONFERE_A_CONTA_ESCRITA NASCE DESLIGADA")
