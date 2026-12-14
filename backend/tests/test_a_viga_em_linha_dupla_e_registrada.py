# -*- coding: utf-8 -*-
"""A viga desenhada pelas duas faces, em sombra (14/12/2026).

Em planta de fôrma a viga aparece com duas linhas, uma de cada face. Nenhuma
régua de linha dupla escolhe layer de viga, então a soma das faces vai para a
IA como "comprimento do layer" e vira concreto e fôrma.

Este registro roda a régua do leito nos layers de viga e só anota o que ela
diria (log `motor:rede-em-linha-dupla`, tipo `viga`). O que este arquivo prova,
além da conta: nada do que vai para o cliente muda — nem o comprimento por
layer, nem o texto que a IA lê.
"""
import io
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import WallSegment, rede_em_linha_dupla_sombra  # noqa: E402

CHAVE = "rede_em_linha_dupla_sombra"
VIGA, ROTULO = "EST-FOR-VIG", "EST-FOR-VIG-IDE"


def _ler(tmp_path, desenha, insunits=6, nome="est.dxf"):
    d = ezdxf.new("R2018")
    d.header["$INSUNITS"] = insunits
    desenha(d.modelspace())
    p = str(tmp_path / nome)
    d.saveas(p)
    return dx.extract_dxf(p)


def _vigas(msp, layer=VIGA, n=12, k=1.0, comp=8.0, passo=3.0, largura=0.14):
    """n vigas paralelas ao x, cada uma pelas duas faces (a `largura` m)."""
    for i in range(n):
        y0 = i * passo
        for y in (0.0, largura):
            msp.add_line((0, (y0 + y) * k), (comp * k, (y0 + y) * k), dxfattribs={"layer": layer})


def _metros(ex, layer):
    return float(ex.get_walls_by_layer().get(layer) or 0.0)


# ── a conta ───────────────────────────────────────────────────────────────
def test_a_viga_pelas_duas_faces(tmp_path):
    ex = _ler(tmp_path, _vigas)
    r = ex.metadata[CHAVE][VIGA]
    assert r["tipo"] == "viga"
    assert r["m"] == pytest.approx(192.0, abs=0.5), "12 vigas × 2 faces × 8 m"
    assert r["eixo_m"] == pytest.approx(96.0, abs=0.5), "o eixo é a metade"
    assert r["pares"] == 12


def test_o_desenho_em_centimetro(tmp_path):
    ex = _ler(tmp_path, lambda msp: _vigas(msp, k=100.0), insunits=5)
    r = ex.metadata[CHAVE][VIGA]
    assert r["m"] == pytest.approx(192.0, abs=0.5)
    assert r["eixo_m"] == pytest.approx(96.0, abs=0.5)


def test_CONTROLE_viga_em_linha_unica_fica_sem_par(tmp_path):
    def desenha(msp):
        for i in range(12):
            msp.add_line((0, i * 3.0), (8, i * 3.0), dxfattribs={"layer": VIGA})
    r = _ler(tmp_path, desenha).metadata[CHAVE][VIGA]
    assert r["m"] == pytest.approx(96.0, abs=0.5)
    assert r["pares"] == 0 and r["eixo_m"] is None, "sem par a régua não diz eixo nenhum"


def test_CONTROLE_o_rotulo_da_viga_nao_e_a_viga(tmp_path):
    def desenha(msp):
        _vigas(msp)
        _vigas(msp, layer=ROTULO)
    reg = _ler(tmp_path, desenha).metadata[CHAVE]
    assert VIGA in reg and ROTULO not in reg


@pytest.mark.parametrize("nome, tipo", [
    ("EST-FOR-VIG", "viga"), ("S-BEAM", "viga"), ("EST_VIGAS", "viga"), ("VIGA", "viga"),
    ("VIGAS BALDRAME", "viga"), ("S-STRS-BEAMS", "viga"), ("VIG1", "viga"),
    # rótulo, eixo e nome que só parece
    ("EST-FOR-VIG-IDE", ""), ("VIGA-TEXTO", ""), ("S-BEAM-IDEN", ""), ("S-BEAM-CNTR", ""),
    ("VIGA_TXT", ""), ("VIGOTA", ""), ("E-VIGIA", ""), ("VIGILANCIA", ""), ("S-COLS", ""),
    ("EST-FOR-PIL", ""), ("EST-FOR-LAJ", ""), ("0", ""),
    # os de 13/12 seguem como estavam
    ("E-CABL-TRAY", "calha"), ("E-POWR-CNDT", "eletroduto"), ("A-CLNG-TRAY", ""),
])
def test_quem_o_registro_escolhe(nome, tipo):
    assert dx._layer_de_rede_em_sombra(nome) == tipo


def test_a_parede_com_viga_no_nome_fica_com_a_regua_dela():
    """Layer que o motor trata como parede já tem dono para a linha dupla."""
    from engine_rules import layer_e_parede
    for nome in ("ALV-VIGA", "PAREDE VIGA"):
        if layer_e_parede(nome):
            assert dx._layer_de_rede_em_sombra(nome) == ""


# ── nada muda para o cliente ──────────────────────────────────────────────
def test_o_comprimento_por_layer_segue_o_das_duas_faces(tmp_path):
    ex = _ler(tmp_path, _vigas)
    assert _metros(ex, VIGA) == pytest.approx(192.0, abs=0.5)
    assert VIGA not in str(ex.metadata.get("duto_linha_dupla") or "")
    assert VIGA not in (ex.metadata.get("tubos_em_face_dupla") or {})
    prompt = ex.to_structured_prompt()
    assert CHAVE not in prompt and "eixo_m" not in prompt


def test_com_o_registro_e_sem_ele_a_ia_le_o_mesmo_texto(tmp_path, monkeypatch):
    """A/B: o mesmo desenho, com o registro e com ele (e a forma da polilinha
    que ele pede) desligados. O texto que a IA lê, os metros por layer e o
    resto do metadata têm de ser iguais."""
    def desenha(msp):
        _vigas(msp)
        _vigas(msp, layer=ROTULO)
        for i in range(6):                       # viga em retângulo fechado
            y = 60.0 + i * 3.0
            msp.add_lwpolyline([(0, y), (8, y), (8, y + 0.14), (0, y + 0.14)], close=True,
                               dxfattribs={"layer": VIGA})
        for i in range(4):                       # e em polilinha antiga
            y = 90.0 + i * 3.0
            msp.add_polyline2d([(0, y), (6, y), (6, y + 0.20), (0, y + 0.20)], close=True,
                               dxfattribs={"layer": VIGA})
    com = _ler(tmp_path, desenha, nome="com.dxf")
    assert VIGA in com.metadata[CHAVE]

    monkeypatch.setenv("REDE_EM_LINHA_DUPLA_SOMBRA", "0")
    monkeypatch.setattr(dx, "_layer_de_rede_em_sombra", lambda _l: "")
    sem = _ler(tmp_path, desenha, nome="sem.dxf")
    assert CHAVE not in sem.metadata

    assert com.get_walls_by_layer() == sem.get_walls_by_layer()
    assert (com.to_structured_prompt().replace("com.dxf", "X")
            == sem.to_structured_prompt().replace("sem.dxf", "X"))
    sem_o_registro = {k: v for k, v in com.metadata.items() if k != CHAVE}
    assert sem_o_registro == sem.metadata


def test_a_lista_que_entra_nao_e_alterada():
    walls = []
    for i in range(12):
        for y in (0.0, 0.14):
            walls.append(WallSegment(layer=VIGA, start=(0.0, i * 3.0 + y), end=(8.0, i * 3.0 + y),
                                     length=8.0))
    antes = [(w.layer, w.start, w.end, w.length) for w in walls]
    r = rede_em_linha_dupla_sombra(walls, 1.0)
    assert r[VIGA]["eixo_m"] == pytest.approx(96.0, abs=0.5)
    assert [(w.layer, w.start, w.end, w.length) for w in walls] == antes


def test_o_log_ja_leva_o_tipo():
    main = io.open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8").read()
    i = main.rindex('"motor:rede-em-linha-dupla",')
    assert '_v.get("tipo")' in main[i:i + 900] and '_v.get("eixo_m")' in main[i:i + 900]
