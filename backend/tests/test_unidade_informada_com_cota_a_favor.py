# -*- coding: utf-8 -*-
"""A unidade informada entra também na prancha em que o motor NÃO chutou, se
as cotas dela qualificam essa unidade (chave UNIDADE_INFORMADA_COM_COTA_A_FAVOR).

🩸 02/01/2027: um DWG declara milímetro, a parede tem 1,5 cm nessa unidade e
as cotas só ficam em tamanho de obra em centímetro. Nenhuma régua decide, fica
o cabeçalho, nada sai medido — e a unidade informada era ignorada, porque só
entrava onde o motor tinha chutado. A avaliação "em centímetros" saiu idêntica
ao original.

🔑 O desenho destes testes é o caso inteiro, feito aqui: cabeçalho em mm,
desenhado em cm, cotas de texto automático. Roda o EXTRATOR de verdade.
🪤 Cota qualificar não é prova: só abre a porta. Quem decide se sai medido é a
conferência física (parede E texto) — e há teste do lado em que ela não fecha.
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)

import dwg_extractor as dx  # noqa: E402
from engine_rules import extraction_has_quality_caveat  # noqa: E402

CHAVE = "UNIDADE_INFORMADA_COM_COTA_A_FAVOR"


@pytest.fixture(autouse=True)
def _limpo(monkeypatch):
    monkeypatch.delenv("UNIDADE_DO_CLIENTE", raising=False)
    monkeypatch.delenv(CHAVE, raising=False)


def _desenho(tmp_path, k=100.0, h_txt=15.0, cota=400.0, n_cotas=12, insunits=4, nome="d.dxf"):
    """Cabeçalho em mm; desenhado em cm (k=100): cômodo de 4 m = 400 unidades,
    parede de 15, letra de 15. Cotas de texto automático de `cota` unidades."""
    import ezdxf
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = insunits
    doc.layers.add("PAREDE")
    msp = doc.modelspace()
    for i in range(6):
        for j in range(5):
            x, y = i * 5.0 * k, j * 4.0 * k
            for a, b in (((x, y), (x + 4.0 * k, y)), ((x, y + .15 * k), (x + 4.0 * k, y + .15 * k)),
                         ((x, y), (x, y + 3.0 * k)), ((x + .15 * k, y), (x + .15 * k, y + 3.0 * k))):
                msp.add_line(a, b, dxfattribs={"layer": "PAREDE"})
    for n in range(40):
        msp.add_text("SALA %d" % n, height=h_txt,
                     dxfattribs={"insert": ((1 + (n % 6) * 5) * k, (1 + (n // 6) * 4) * k)})
    for c in range(n_cotas):
        x, y = (c % 6) * 5.0 * k, (c // 6) * 4.0 * k
        msp.add_linear_dim(base=(x, y - 0.5 * k), p1=(x, y), p2=(x + cota, y),
                           override={"dimlfac": 1.0}).render()
    p = str(tmp_path / nome)
    doc.saveas(p)
    return p


def _md(p, monkeypatch, cliente=None, chave=None):
    if cliente is not None:
        monkeypatch.setenv("UNIDADE_DO_CLIENTE", cliente)
    if chave is not None:
        monkeypatch.setenv(CHAVE, chave)
    return dx.extract_dxf(p).metadata


# ══════════════════════════════════════════════════════════════════════════
#  1. O caso, no extrator de verdade
# ══════════════════════════════════════════════════════════════════════════
def test_CONTROLE_o_desenho_e_o_caso_nenhuma_regua_decide_e_a_parede_desmente(tmp_path, monkeypatch):
    md = _md(_desenho(tmp_path), monkeypatch)
    assert md["fator_para_metros"] == "0.001" and md["regua_cotas_status"] == "nao-decidiu"
    assert "qualificaram (0.01)" in md["regua_cotas_motivo"]
    assert md.get("unidade_contradita_pela_parede") and extraction_has_quality_caveat(md)
    assert "unidade_do_cliente" not in md


def test_CONTROLE_com_a_chave_desligada_a_unidade_informada_e_ignorada_como_era(tmp_path, monkeypatch):
    md = _md(_desenho(tmp_path), monkeypatch, cliente="0.01")
    assert md["fator_para_metros"] == "0.001" and "unidade_do_cliente" not in md
    assert extraction_has_quality_caveat(md)


@pytest.mark.parametrize("valor", ["0", "", "true", "2", " 1"])
def test_so_o_1_liga(tmp_path, monkeypatch, valor):
    md = _md(_desenho(tmp_path), monkeypatch, cliente="0.01", chave=valor)
    assert md["fator_para_metros"] == "0.001" and "unidade_do_cliente" not in md


def test_ligada_a_unidade_informada_entra_e_a_conferencia_fecha(tmp_path, monkeypatch):
    md = _md(_desenho(tmp_path), monkeypatch, cliente="0.01", chave="1")
    assert md["fator_para_metros"] == "0.01"
    assert md["unidade_do_cliente"].startswith("fator=0.01 palpite=0.001 ok=1")
    assert "centímetro" in md["unidade_confirmada_pelo_cliente"]
    assert not md.get("alerta_unidade") and not md.get("unidade_contradita_pela_parede")
    assert not extraction_has_quality_caveat(md)
    assert md["regua_cotas_status"] == "nao-decidiu", "a régua segue dizendo o que disse"


def test_ligada_sem_unidade_informada_nada_muda(tmp_path, monkeypatch):
    md = _md(_desenho(tmp_path), monkeypatch, chave="1")
    assert md["fator_para_metros"] == "0.001" and "unidade_do_cliente" not in md
    assert extraction_has_quality_caveat(md)


def test_unidade_que_as_cotas_nao_qualificam_nao_entra(tmp_path, monkeypatch):
    """Diz METRO; as cotas do desenho só qualificam centímetro. É o que protege
    o detalhe em milímetro de virar ×1000 num projeto em metro."""
    md = _md(_desenho(tmp_path), monkeypatch, cliente="1", chave="1")
    assert md["fator_para_metros"] == "0.001" and "unidade_do_cliente" not in md


def test_a_mesma_unidade_que_ja_foi_lida_nao_e_resposta_nova(tmp_path, monkeypatch):
    md = _md(_desenho(tmp_path), monkeypatch, cliente="0.001", chave="1")
    assert md["fator_para_metros"] == "0.001" and "unidade_do_cliente" not in md


def test_sem_cota_no_desenho_a_porta_nao_abre(tmp_path, monkeypatch):
    md = _md(_desenho(tmp_path, n_cotas=0), monkeypatch, cliente="0.01", chave="1")
    assert "unidade_do_cliente" not in md
    assert md["fator_para_metros"] != "0.01" or md.get("unidade_corrigida_por_plausibilidade"), \
        "sem cota, só o caminho antigo (o palpite do motor) aceita a resposta"


def test_cota_qualifica_mas_o_texto_nao_fecha_segue_estimado_com_o_motivo(tmp_path, monkeypatch):
    """Letra de 1,5 unidade: em centímetro, 1,5 cm — não é letra de prancha."""
    md = _md(_desenho(tmp_path, h_txt=1.5), monkeypatch, cliente="0.01", chave="1")
    assert md["fator_para_metros"] == "0.01"                  # leu na unidade dita...
    assert "ok=0" in md["unidade_do_cliente"]
    assert "você confirmou centímetro" in md["alerta_unidade"]    # ...e diz o que não fechou
    assert not md.get("unidade_confirmada_pelo_cliente")
    assert extraction_has_quality_caveat(md)


def test_CONTROLE_prancha_provada_por_cota_nao_e_tocada(tmp_path, monkeypatch):
    """Cabeçalho em cm, desenho em cm, cotas provam cm: "mm" informado não entra."""
    md = _md(_desenho(tmp_path, insunits=5), monkeypatch, cliente="0.001", chave="1")
    assert md["fator_para_metros"] == "0.01" and md["regua_cotas_status"] == "validada"
    assert "unidade_do_cliente" not in md


# ══════════════════════════════════════════════════════════════════════════
#  2. A regra pura
# ══════════════════════════════════════════════════════════════════════════
_Q = [{"fator": 0.01, "n": 12, "mediana_m": 4.0, "digitadas": 0}]


@pytest.mark.parametrize("f, atual, dim, esperado", [
    (0.01, 0.001, {"status": None, "qualificados": _Q}, True),
    (0.01, 0.001, {"qualificados": _Q}, True),
    (0.01, 0.001, {"status": None, "qualificados": _Q + [{"fator": 1.0}]}, True),
    (1.0, 0.001, {"status": None, "qualificados": _Q}, False),          # não qualificada
    (0.01, 0.01, {"status": None, "qualificados": _Q}, False),          # a mesma já lida
    (0.01, 0.001, {"status": "ambigua", "qualificados": _Q}, False),    # empate: outra ressalva
    (0.01, 0.001, {"status": "validada", "qualificados": _Q}, False),
    (0.01, 0.001, {"status": "corrigida", "qualificados": _Q}, False),
    (0.01, 0.001, {"status": "corrigida_plausibilidade", "qualificados": _Q}, False),
    (0.01, 0.001, {"status": None, "qualificados": []}, False),
    (0.01, 0.001, {"status": None}, False),
    (0.01, 0.001, {"status": None, "qualificados": None}, False),
    (0.01, 0.001, {"status": None, "qualificados": [{"n": 3}, "x", None]}, False),
    (None, 0.001, {"status": None, "qualificados": _Q}, False),
    (0.0, 0.001, {"status": None, "qualificados": _Q}, False),
    (0.01, 0.0, {"status": None, "qualificados": _Q}, False),
    (0.01, None, {"status": None, "qualificados": _Q}, False),
    ("x", 0.001, {"status": None, "qualificados": _Q}, False),
    (0.01, 0.001, None, False),
    (0.01, 0.001, "nao-decidiu", False),
])
def test_a_regra(f, atual, dim, esperado):
    assert dx.unidade_informada_com_cota_a_favor(f, atual, dim) is esperado


# ══════════════════════════════════════════════════════════════════════════
#  3. A chave
# ══════════════════════════════════════════════════════════════════════════
def test_a_chave_e_avaliavel_e_nasce_desligada():
    import main
    assert CHAVE in main._CHAVES_AVALIAVEIS
    fonte = open(dx.__file__, encoding="utf-8").read()
    assert 'os.environ.get("%s", "0") == "1"' % CHAVE in fonte
