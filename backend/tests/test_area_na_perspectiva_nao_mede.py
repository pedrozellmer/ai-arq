# -*- coding: utf-8 -*-
"""Área desenhada dentro de PERSPECTIVA não vira m² medido.

🩸 04/12/2026 — dois projetos de cliente tiraram da mesma perspectiva
"impermeabilização de laje de varanda 670,65 m²" e "revestimento de fachada
716,68 m²", os dois BRANCOS. A leitura por folha punha a perspectiva junto de
corte e elevação ('vista'), e a área da vista FICA (é onde mora o revestimento
de parede, que só a elevação mostra). Só que a perspectiva não é verdadeira
grandeza: o plano está encurtado, a área desenhada não mede a peça.

🔑 Chave PERSPECTIVA_SEM_AREA, nasce 0 (muda medida). Ligada, a hachura e o
contorno cuja posição cai SÓ em perspectiva saem da medição inteira (sem a
exceção do "revestimento ao fundo" do corte). Comprimento e bloco não mudam:
comprimento de vista já saía; bloco segue a regra própria da vista.
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import BlockCount, HatchArea, WallSegment  # noqa: E402
from engine_rules import tipo_do_desenho, vista_e_perspectiva  # noqa: E402


@pytest.fixture(autouse=True)
def _sem_chave(monkeypatch):
    monkeypatch.delenv("PERSPECTIVA_SEM_AREA", raising=False)


# ── o nome ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("titulo, persp", [
    ("PERSPECTIVA 01", True), ("Perspectiva interna - sala", True),
    ("CORTE PERSPECTIVADO", True), ("%%UPERSPECTIVA", True), ("PERSPECTIVAS", True),
    ("ELEVAÇÃO 1", False), ("FACHADA NORTE", False), ("CORTE A-A", False),
    ("VISTA LATERAL", False), ("PLANTA BAIXA", False), ("", False), (None, False)])
def test_perspectiva_pelo_titulo(titulo, persp):
    assert vista_e_perspectiva(titulo) is persp


def test_CONTROLE_perspectiva_continua_sendo_vista():
    # o tipo do desenho NÃO muda: bloco na perspectiva segue a regra da vista
    # (numa folha sem planta, a peça é contada pela perspectiva)
    assert tipo_do_desenho("PERSPECTIVA 01") == "vista"


# ── a regra ───────────────────────────────────────────────────────────────────
def _mapa():
    return {"folhas": [
        {"tipo": "vista", "titulo": "PERSPECTIVA 01", "caixa": (0, 0, 10, 10)},
        {"tipo": "vista", "titulo": "ELEVAÇÃO 1", "caixa": (20, 0, 30, 10)},
        {"tipo": "vista", "titulo": "CORTE A-A", "caixa": (40, 0, 50, 10)},
        {"tipo": "planta", "titulo": "PLANTA", "caixa": (60, 0, 70, 10), "andares": 1},
        # região onde a perspectiva encosta numa elevação
        {"tipo": "vista", "titulo": "PERSPECTIVA 02", "caixa": (80, 0, 90, 10)},
        {"tipo": "vista", "titulo": "FACHADA SUL", "caixa": (85, 0, 95, 10)},
    ]}


def _aplica():
    walls = [WallSegment(layer="PERSP", length=8.0, start=(1, 5), end=(9, 5)),
             WallSegment(layer="PAREDE", length=7.0, start=(61, 5), end=(68, 5))]
    hatches = [HatchArea(layer="LAJE VARANDA", area=25.0, bbox=(2, 2, 7, 7)),       # na perspectiva
               HatchArea(layer="FACHADA", area=30.0, bbox=(22, 2, 28, 7)),         # na elevação
               HatchArea(layer="AZULEJO", area=9.0, bbox=(43, 3, 46, 6)),          # ao fundo do corte
               HatchArea(layer="LAJE CORTADA", area=2.7, bbox=(40.5, 4, 49.5, 4.3)),  # seção fina
               HatchArea(layer="PISO", area=20.0, bbox=(62, 2, 67, 6)),            # na planta
               HatchArea(layer="MISTA", area=4.0, bbox=(86, 4, 88, 6))]           # perspectiva + fachada
    polys = [HatchArea(layer="CONTORNO PERSP", area=12.0, bbox=(1, 1, 5, 4))]
    blocks = [BlockCount(name="VASO", count=1, layer="LOUCA", positions=[(5, 5)])]
    res = dx.aplicar_leitura_por_folha(walls, hatches, polys, blocks, _mapa())
    return res, walls, hatches, polys, blocks


def _por_layer(lista):
    return {h.layer: (round(h.area, 2), getattr(h, "peso", 1.0)) for h in lista}


def test_CONTROLE_sem_chave_a_perspectiva_fica_como_era():
    res, _, hatches, polys, _ = _aplica()
    ar = _por_layer(hatches)
    assert "LAJE VARANDA" in ar and ar["LAJE VARANDA"][1] == 1.0
    assert next(h for h in hatches if h.layer == "LAJE VARANDA").na_vista is True
    assert "CONTORNO PERSP" in _por_layer(polys)


def test_com_chave_a_area_da_perspectiva_sai(monkeypatch):
    monkeypatch.setenv("PERSPECTIVA_SEM_AREA", "1")
    res, _, hatches, polys, _ = _aplica()
    ar = _por_layer(hatches)
    assert "LAJE VARANDA" not in ar
    assert "CONTORNO PERSP" not in _por_layer(polys)
    # o que saiu entra na conta do que a vista tirou (2,7 da seção + 25 + 12)
    assert res["vista"]["m2"] == pytest.approx(2.7 + 25.0 + 12.0, abs=0.1)


def test_com_chave_elevacao_corte_e_planta_nao_mudam(monkeypatch):
    _, _, sem, _, _ = _aplica()
    monkeypatch.setenv("PERSPECTIVA_SEM_AREA", "1")
    _, _, com, _, _ = _aplica()
    a, b = _por_layer(sem), _por_layer(com)
    for lay in ("FACHADA", "AZULEJO", "PISO", "MISTA"):
        assert b[lay] == a[lay], lay
    assert "LAJE CORTADA" not in b and "LAJE CORTADA" not in a   # seção fina sai, como antes


def test_com_chave_comprimento_e_bloco_nao_mudam(monkeypatch):
    _, w0, _, _, b0 = _aplica()
    monkeypatch.setenv("PERSPECTIVA_SEM_AREA", "1")
    _, w1, _, _, b1 = _aplica()
    assert [(w.layer, w.length) for w in w1] == [(w.layer, w.length) for w in w0]
    assert [(b.name, b.count) for b in b1] == [(b.name, b.count) for b in b0]


@pytest.mark.parametrize("valor, sai", [("1", True), (" 1 ", True), ("0", False), ("", False),
                                        ("true", False)])
def test_so_o_1_liga(monkeypatch, valor, sai):
    monkeypatch.setenv("PERSPECTIVA_SEM_AREA", valor)
    _, _, hatches, _, _ = _aplica()
    assert ("LAJE VARANDA" not in _por_layer(hatches)) is sai


def test_a_chave_e_avaliavel():
    # a avaliação só repassa ao extrator as chaves desta lista
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        fonte = f.read()
    ini = fonte.index("_CHAVES_AVALIAVEIS = frozenset({")
    fim = fonte.index("})", ini)
    assert '"PERSPECTIVA_SEM_AREA"' in fonte[ini:fim]
