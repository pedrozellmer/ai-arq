# -*- coding: utf-8 -*-
"""A eletrocalha e o eletroduto com layer em inglês abreviado, em sombra (13/12/2026).

As réguas de linha dupla escolhem o layer pelo NOME (duto, leito, eletrocalha,
bandeja; eletroduto, conduit; pipe, tubo). O export do Revit no padrão de
layers em inglês chama a eletrocalha de "E-CABL-TRAY" e o eletroduto de
"E-POWR-CNDT": nenhuma casa, a soma das bordas vai para a IA como comprimento
e ela escolhe, prancha a prancha, entre a soma e o layer do eixo.

Este registro roda AS MESMAS réguas nesses layers e só anota o que elas
diriam. O que este arquivo prova, além da conta: nada do que vai para o
cliente muda — nem comprimento por layer, nem aviso, nem o texto que a IA lê.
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
CALHA, EIXO_CALHA = "E-CABL-TRAY", "E-CABL-TRAY-CNTR"
ELETRODUTO, EIXO_ELETRODUTO = "E-POWR-CNDT", "E-POWR-CNTR"


def _ler(tmp_path, desenha, insunits=6, nome="ele.dxf"):
    d = ezdxf.new("R2018")
    d.header["$INSUNITS"] = insunits
    desenha(d.modelspace())
    p = str(tmp_path / nome)
    d.saveas(p)
    return dx.extract_dxf(p)


def _trechos(msp, layer, ys, n=12, k=1.0, comp=8.0, passo=3.0):
    """n trechos paralelos ao x, cada um com as linhas em `ys` (m)."""
    for i in range(n):
        y0 = i * passo
        for y in ys:
            msp.add_line((0, (y0 + y) * k), (comp * k, (y0 + y) * k), dxfattribs={"layer": layer})


def _calha_com_eixo(msp, k=1.0):
    _trechos(msp, CALHA, (0, 0.10), k=k)            # as duas bordas, a 10 cm
    _trechos(msp, EIXO_CALHA, (0.05,), k=k)         # o eixo, no layer irmão


def _eletroduto_com_eixo(msp, k=1.0):
    _trechos(msp, ELETRODUTO, (0, 0.025), k=k)      # as duas paredes, a 25 mm
    _trechos(msp, EIXO_ELETRODUTO, (0.0125,), k=k)


def _metros(ex, layer):
    return float(ex.get_walls_by_layer().get(layer) or 0.0)


# ── a conta ───────────────────────────────────────────────────────────────
def test_a_eletrocalha_pelas_duas_bordas_e_o_eixo_que_o_desenho_traz(tmp_path):
    ex = _ler(tmp_path, _calha_com_eixo)
    r = (ex.metadata.get(CHAVE) or {}).get(CALHA)
    assert r and r["tipo"] == "calha", ex.metadata.get(CHAVE)
    assert r["m"] == pytest.approx(192.0, abs=0.5)           # 12 × 2 × 8 m
    assert r["eixo_m"] == pytest.approx(96.0, abs=1.0)       # a régua do leito diria a metade
    assert r["pares"] >= 12
    assert r["irmao"] == EIXO_CALHA and r["irmao_m"] == pytest.approx(96.0, abs=0.5)


def test_o_desenho_em_milimetro(tmp_path):
    ex = _ler(tmp_path, lambda m: _calha_com_eixo(m, k=1000.0), insunits=4)
    r = (ex.metadata.get(CHAVE) or {}).get(CALHA)
    assert r and r["m"] == pytest.approx(192.0, abs=0.5), ex.metadata.get(CHAVE)
    assert r["eixo_m"] == pytest.approx(96.0, abs=1.0)


def test_a_eletrocalha_em_polilinha_fechada_usa_os_lados(tmp_path):
    """O contorno da peça (retângulo 8 m × 10 cm): sem os lados da polilinha a
    régua veria uma reta do 1º ao último vértice — que aqui são o mesmo ponto."""
    def desenha(msp):
        for i in range(12):
            y = i * 3.0
            msp.add_lwpolyline([(0, y), (8, y), (8, y + 0.10), (0, y + 0.10)], close=True,
                               dxfattribs={"layer": CALHA})
    ex = _ler(tmp_path, desenha)
    r = (ex.metadata.get(CHAVE) or {}).get(CALHA)
    assert r and r["m"] == pytest.approx(12 * 16.2, abs=0.5), ex.metadata.get(CHAVE)
    # 12 × 8 m de eixo + as tampas de 10 cm, que a régua do leito deixa
    # (lado menor que 25 cm não entra no pareamento)
    assert r["eixo_m"] == pytest.approx(98.4, abs=0.5) and r["pares"] == 12
    assert r["irmao"] == ""


def test_o_eletroduto_pelas_duas_paredes(tmp_path):
    ex = _ler(tmp_path, _eletroduto_com_eixo)
    r = (ex.metadata.get(CHAVE) or {}).get(ELETRODUTO)
    assert r and r["tipo"] == "eletroduto", ex.metadata.get(CHAVE)
    assert r["m"] == pytest.approx(192.0, abs=0.5)
    assert r["fracao"] >= 0.9 and r["mm"][0] == 25
    assert r["irmao"] == EIXO_ELETRODUTO and r["irmao_m"] == pytest.approx(96.0, abs=0.5)


def test_rede_de_linha_unica_fica_registrada_sem_par(tmp_path):
    def desenha(msp):
        _trechos(msp, CALHA, (0,))
        _trechos(msp, ELETRODUTO, (1.0,))
    reg = _ler(tmp_path, desenha).metadata.get(CHAVE) or {}
    assert reg[CALHA]["eixo_m"] is None and reg[CALHA]["pares"] == 0
    assert reg[ELETRODUTO]["fracao"] == 0.0 and reg[ELETRODUTO]["mm"] == []


def test_o_eixo_e_o_rotulo_nao_sao_a_rede(tmp_path):
    def desenha(msp):
        _calha_com_eixo(msp)
        _trechos(msp, "E-CABL-TRAY-IDEN", (0.2, 0.3))
    reg = _ler(tmp_path, desenha).metadata.get(CHAVE) or {}
    assert set(reg) == {CALHA}


@pytest.mark.parametrize("nome, tipo", [
    ("E-CABL-TRAY", "calha"), ("ELE_TRAY_FORCA", "calha"), ("Perfilado 38x38", "calha"),
    ("E-POWR-CNDT", "eletroduto"), ("E-LITE-CNDT", "eletroduto"),
    # quem JÁ tem régua pelo nome não entra no registro
    ("ELETROCALHA", ""), ("LEITO DE CABOS", ""), ("M-HVAC-DUCT", ""),
    ("E-ELETRODUTO-ILUM", ""), ("CONDUIT-POWER", ""), ("P-PIPE", ""),
    # nem o eixo, o rótulo, a peça, o forro em bandeja, o layer genérico
    ("E-CABL-TRAY-CNTR", ""), ("E-CABL-TRAY-IDEN", ""), ("E-POWR-CNDT-CAIXA", ""),
    ("A-CLNG-TRAY", ""), ("0", ""), ("A-WALL", ""), ("ASHTRAY", ""), ("", ""),
])
def test_quem_o_registro_escolhe(nome, tipo):
    assert dx._layer_de_rede_em_sombra(nome) == tipo


def test_o_eixo_irmao():
    soma = {CALHA: 100.0, EIXO_CALHA: 25.0, ELETRODUTO: 50.0, EIXO_ELETRODUTO: 9.0,
            "E-CABL-TRAY-IDEN": 3.0, "A-GRID-CNTR": 400.0}
    assert dx._eixo_irmao(CALHA, soma) == (EIXO_CALHA, 25.0)
    assert dx._eixo_irmao(ELETRODUTO, soma) == (EIXO_ELETRODUTO, 9.0)
    assert dx._eixo_irmao("E-LITE-CNDT", soma) == ("", 0.0)
    assert dx._eixo_irmao(CALHA, {CALHA: 100.0}) == ("", 0.0)


# ── nada muda para o cliente ──────────────────────────────────────────────
def _tudo(msp):
    _calha_com_eixo(msp)
    _eletroduto_com_eixo(msp)


def test_o_comprimento_e_os_avisos_seguem_como_estao(tmp_path):
    ex = _ler(tmp_path, _tudo)
    assert CHAVE in ex.metadata
    # a soma das bordas continua sendo o que o motor diz do layer
    assert _metros(ex, CALHA) == pytest.approx(192.0, abs=0.5)
    assert _metros(ex, ELETRODUTO) == pytest.approx(192.0, abs=0.5)
    # nenhuma régua de verdade passou a marcar esses layers
    assert CALHA not in str(ex.metadata.get("duto_linha_dupla") or "")
    assert not (set(ex.metadata.get("tubos_em_face_dupla") or {}) & {CALHA, ELETRODUTO})
    prompt = ex.to_structured_prompt()
    assert CHAVE not in prompt and "em_sombra" not in prompt
    assert "eixo_m" not in prompt and "irmao" not in prompt


def test_com_o_registro_e_sem_ele_a_ia_le_o_mesmo_texto(tmp_path, monkeypatch):
    """A/B: o mesmo desenho, com o registro e com ele (e a forma da polilinha
    que ele pede) desligados. O texto que a IA lê e os metros por layer têm de
    ser iguais."""
    def desenha(msp):
        _tudo(msp)
        for i in range(6):
            y = 60.0 + i * 3.0
            msp.add_lwpolyline([(0, y), (8, y), (8, y + 0.10), (0, y + 0.10)], close=True,
                               dxfattribs={"layer": CALHA})
    com = _ler(tmp_path, desenha, nome="com.dxf")
    assert CHAVE in com.metadata

    monkeypatch.setenv("REDE_EM_LINHA_DUPLA_SOMBRA", "0")
    monkeypatch.setattr(dx, "_layer_de_rede_em_sombra", lambda _l: "")
    sem = _ler(tmp_path, desenha, nome="sem.dxf")
    assert CHAVE not in sem.metadata

    assert com.get_walls_by_layer() == sem.get_walls_by_layer()
    assert (com.to_structured_prompt().replace("com.dxf", "X")
            == sem.to_structured_prompt().replace("sem.dxf", "X"))
    sem_o_registro = {k: v for k, v in com.metadata.items() if k != CHAVE}
    assert sem_o_registro == sem.metadata


def test_a_chave_desliga(tmp_path, monkeypatch):
    monkeypatch.setenv("REDE_EM_LINHA_DUPLA_SOMBRA", "0")
    assert CHAVE not in _ler(tmp_path, _tudo).metadata


def test_quem_ja_tem_regua_continua_com_ela_e_fora_do_registro(tmp_path):
    def desenha(msp):
        _trechos(msp, "ELETROCALHA", (0, 0.10))
        _trechos(msp, "E-ELETRODUTO", (5.0, 5.025))
    ex = _ler(tmp_path, desenha)
    assert CHAVE not in ex.metadata
    assert "ELETROCALHA" in str(ex.metadata.get("duto_linha_dupla") or "")
    assert "E-ELETRODUTO" in (ex.metadata.get("tubos_em_face_dupla") or {})


# ── a função, sem arquivo ─────────────────────────────────────────────────
def _paredes(layer, ys, n=12, comp=8.0, passo=3.0):
    return [WallSegment(layer=layer, length=comp, start=(0.0, i * passo + y),
                        end=(comp, i * passo + y)) for i in range(n) for y in ys]


def test_a_lista_que_entra_nao_e_alterada():
    walls = _paredes(CALHA, (0, 0.10)) + _paredes(ELETRODUTO, (1.0, 1.025))
    antes = [(w.layer, w.length, w.start, w.end) for w in walls]
    reg = rede_em_linha_dupla_sombra(walls, 1.0)
    assert reg[CALHA]["eixo_m"] == pytest.approx(96.0, abs=1.0)
    assert reg[ELETRODUTO]["fracao"] >= 0.9
    assert [(w.layer, w.length, w.start, w.end) for w in walls] == antes


def test_o_layer_que_a_legenda_ja_corrigiu_fica_de_fora():
    walls = _paredes(CALHA, (0, 0.10))
    assert CALHA in rede_em_linha_dupla_sombra(walls, 1.0)
    assert rede_em_linha_dupla_sombra(walls, 1.0, ja_corrigidos={CALHA}) == {}


def test_sem_rede_e_rede_pequena_nao_registram():
    assert rede_em_linha_dupla_sombra([], 1.0) == {}
    assert rede_em_linha_dupla_sombra(_paredes("A-WALL", (0, 0.15)), 1.0) == {}
    assert rede_em_linha_dupla_sombra(_paredes(CALHA, (0, 0.10), n=1, comp=2.0), 1.0) == {}


def test_o_registro_cabe_em_poucos_layers():
    walls = []
    for i in range(12):
        walls += _paredes("E-CABL-TRAY-%02d" % i, (0, 0.10), n=2 + i)
    reg = rede_em_linha_dupla_sombra(walls, 1.0)
    assert len(reg) == dx._SOMBRA_MAX_LAYERS
    assert "E-CABL-TRAY-11" in reg and "E-CABL-TRAY-00" not in reg     # os maiores


# ── o registro chega ao log e não entope o painel de erros ────────────────
def _fonte(nome):
    return io.open(os.path.join(os.path.dirname(_AQUI), nome), encoding="utf-8").read()


def test_o_registro_fica_fora_do_prompt_e_dentro_do_diagnostico():
    ext = _fonte("dwg_extractor.py")
    i = ext.index("_METADADOS_FORA_DO_PROMPT = frozenset({")
    assert '"%s"' % CHAVE in ext[i:ext.index("})", i)]
    main = _fonte("main.py")
    i = main.index("_STAGES_DIAGNOSTICO = frozenset({")
    assert '"motor:rede-em-linha-dupla"' in main[i:main.index("})", i)]
    assert main.count('"motor:rede-em-linha-dupla"') == 2          # a lista e o log
