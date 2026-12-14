# -*- coding: utf-8 -*-
"""A etiqueta de peça que está em mais de um desenho do arquivo, em sombra (14/12/2026).

🩸 Num projeto estrutural a seção de cada pilar estava escrita em três plantas
do mesmo arquivo, sem título que dissesse o que cada desenho era. A IA leu
"14x60 ×12" e a planilha saiu com 24 pilares; o desenho tem 8.

Este registro só anota (log `motor:etiqueta-entre-desenhos`): quantas etiquetas
curtas e com número estão em mais de um desenho, quanto a IA lê somado e quanto
daria o maior desenho. O que este arquivo prova, além da conta: nada do que vai
para o cliente muda — nem o texto que a IA lê, nem a marca de fora da contagem.
"""
import io
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
import main  # noqa: E402
from dwg_extractor import TextAnnotation, etiquetas_repetidas_entre_desenhos  # noqa: E402

CHAVE = "etiquetas_entre_desenhos"
ROT = "EST-PIL-IDE"
A, B, C = (0, 0, 20, 15), (40, 0, 60, 15), (80, 0, 100, 15)


def _mapa(*caixas, tipos=None, origem=""):
    tipos = tipos or [""] * len(caixas)
    m = {"folhas": [{"folha": "F%d" % i, "titulo": "", "tipo": t, "caixa": c}
                    for i, (c, t) in enumerate(zip(caixas, tipos))]}
    if origem:
        m["origem"] = origem
    return m


def _t(texto, x, y, layer=ROT, **mais):
    t = TextAnnotation(layer=layer, text=texto, position=(x, y))
    for k, v in mais.items():
        setattr(t, k, v)
    return t


def _pilares(caixa, n=4, secao="14x60"):
    """n pilares num desenho: o código de cada um e a seção, lado a lado."""
    x0, y0 = caixa[0] + 2, caixa[1] + 2
    out = []
    for i in range(n):
        out.append(_t("P%d" % (i + 1), x0 + i * 3, y0))
        out.append(_t(secao, x0 + i * 3, y0 + 1))
    return out


# ── a conta ─────────────────────────────────────────────────────────────────
def test_a_secao_do_pilar_em_tres_plantas():
    textos = _pilares(A) + _pilares(B) + _pilares(C)
    r = etiquetas_repetidas_entre_desenhos(textos, _mapa(A, B, C))
    assert r["desenhos"] == 3 and r["tipos"] == {"sem tipo": 3}
    assert r["textos"] == 5, "P1, P2, P3, P4 e a seção"
    assert r["ocorrencias"] == 4 * 3 + 12, "o que a IA lê: cada código ×3 e a seção ×12"
    assert r["maior_num_desenho"] == 4 * 1 + 4, "num desenho só: cada código 1 vez e a seção 4"
    assert r["iguais_em_todos"] == 5, "a mesma quantidade em cada desenho: é o mesmo desenho de novo"
    assert r["ex"][0] == "14x60:12/3/4", "o maior excesso vem primeiro: total/desenhos/maior"


def test_o_excesso_e_a_diferenca_entre_as_duas_contas():
    r = etiquetas_repetidas_entre_desenhos(_pilares(A) + _pilares(B), _mapa(A, B))
    assert r["ocorrencias"] - r["maior_num_desenho"] == 8, "metade do que a IA lê"


def test_desenhos_com_quantidades_diferentes_nao_sao_iguais_em_todos():
    r = etiquetas_repetidas_entre_desenhos(_pilares(A, n=4) + _pilares(B, n=2), _mapa(A, B))
    assert r["textos"] == 3, "P1, P2 e a seção estão nos dois; P3 e P4 só num"
    assert r["iguais_em_todos"] == 2, "a seção aparece 4 num e 2 no outro"
    assert "14x60:6/2/4" in r["ex"]


def test_a_etiqueta_fora_de_todo_desenho_entra_no_que_a_ia_le():
    textos = _pilares(A, n=1) + _pilares(B, n=1) + [_t("14x60", 500, 500)]
    r = etiquetas_repetidas_entre_desenhos(textos, _mapa(A, B))
    assert "14x60:3/2/1" in r["ex"], "3 no ×N da IA, em 2 desenhos, 1 em cada"


def test_o_tipo_dos_desenhos_vai_no_registro():
    r = etiquetas_repetidas_entre_desenhos(
        _pilares(A) + _pilares(B) + _pilares(C), _mapa(A, B, C, tipos=["planta", "planta", ""]))
    assert r["tipos"] == {"planta": 2, "sem tipo": 1}
    r = etiquetas_repetidas_entre_desenhos(_pilares(A) + _pilares(B), _mapa(A, B, origem="modelo"))
    assert r["origem"] == "modelo"


def test_duas_janelas_da_mesma_regiao_sao_um_desenho_so():
    quase_a = (1, 0, 20, 15)
    r = etiquetas_repetidas_entre_desenhos(_pilares(A) + _pilares(B), _mapa(A, quase_a, B))
    assert r["desenhos"] == 2
    assert etiquetas_repetidas_entre_desenhos(_pilares(A), _mapa(A, quase_a)) == {}, \
        "a mesma planta em duas pranchas é UM texto: não há repetição"


# ── os controles: o que NÃO entra ───────────────────────────────────────────
def test_CONTROLE_um_desenho_so_nao_registra():
    assert etiquetas_repetidas_entre_desenhos(_pilares(A), _mapa(A)) == {}
    assert etiquetas_repetidas_entre_desenhos(_pilares(A), {}) == {}
    assert etiquetas_repetidas_entre_desenhos(_pilares(A), None) == {}


def test_CONTROLE_etiquetas_diferentes_em_cada_desenho_nao_registram():
    textos = [_t("P1", 2, 2), _t("P2", 5, 2), _t("P3", 42, 2), _t("P4", 45, 2)]
    assert etiquetas_repetidas_entre_desenhos(textos, _mapa(A, B)) == {}


def test_CONTROLE_repetida_dentro_de_um_desenho_so_nao_registra():
    # quatro pilares de mesma seção numa planta: são quatro pilares
    assert etiquetas_repetidas_entre_desenhos(_pilares(A) + [_t("V1", 42, 2)], _mapa(A, B)) == {}


@pytest.mark.parametrize("texto", [
    "PROJEÇÃO DA VIGA",                 # sem número: nota, não etiqueta de peça
    "VER DETALHE",
    "PILAR 14x60 COM ARMADURA LONGITUDINAL",    # longo demais
    "",
])
def test_CONTROLE_texto_que_nao_e_etiqueta_de_peca_fica_fora(texto):
    textos = [_t(texto, 2, 2), _t(texto, 42, 2)]
    assert etiquetas_repetidas_entre_desenhos(textos, _mapa(A, B)) == {}


def test_CONTROLE_o_que_ja_saiu_da_contagem_e_a_etiqueta_solta_ficam_fora():
    textos = [_t("P1", 2, 2), _t("P1", 42, 2, fora_da_contagem=True)]
    assert etiquetas_repetidas_entre_desenhos(textos, _mapa(A, B)) == {}
    textos = [_t("P1", 2, 2), _t("P1", 42, 2, de_attdef=True)]
    assert etiquetas_repetidas_entre_desenhos(textos, _mapa(A, B)) == {}


def test_CONTROLE_o_mesmo_texto_em_layers_diferentes_sao_duas_etiquetas():
    textos = [_t("P1", 2, 2, layer="EST-PIL-IDE"), _t("P1", 42, 2, layer="ARQ-PORTA")]
    assert etiquetas_repetidas_entre_desenhos(textos, _mapa(A, B)) == {}


def test_texto_sem_posicao_e_caixa_torta_nao_derrubam():
    textos = _pilares(A) + _pilares(B) + [_t("P1", 0, 0), TextAnnotation(layer=ROT, text="P1")]
    mapa = _mapa(A, B)
    mapa["folhas"] += [{"folha": "X"}, {"folha": "Y", "caixa": (5, 5, 5, 5)}, None]
    r = etiquetas_repetidas_entre_desenhos(textos, mapa)
    assert r["desenhos"] == 2 and r["textos"] == 5
    assert etiquetas_repetidas_entre_desenhos(None, mapa) == {}
    assert etiquetas_repetidas_entre_desenhos(object(), object()) == {}


def test_o_registro_nao_mexe_nos_textos():
    textos = _pilares(A) + _pilares(B)
    antes = [(t.layer, t.text, t.position, getattr(t, "fora_da_contagem", False)) for t in textos]
    etiquetas_repetidas_entre_desenhos(textos, _mapa(A, B))
    assert [(t.layer, t.text, t.position, getattr(t, "fora_da_contagem", False)) for t in textos] == antes


# ── ponta a ponta, pela extração ────────────────────────────────────────────
def _viewport(lay, janela):
    x0, y0, x1, y1 = janela
    lay.add_viewport(center=(200, 150), size=((x1 - x0) * 10.0, (y1 - y0) * 10.0),
                     view_center_point=((x0 + x1) / 2, (y0 + y1) / 2), view_height=(y1 - y0))


def _arquivo(tmp_path, nome="est.dxf", plantas=(A, B, C)):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i, cx in enumerate(plantas):
        for k in range(4):
            x, y = cx[0] + 2 + k * 3, cx[1] + 3
            msp.add_lwpolyline([(x, y), (x + 0.14, y), (x + 0.14, y + 0.6), (x, y + 0.6)],
                               close=True, dxfattribs={"layer": "EST-PIL"})
            msp.add_text("P%d" % (k + 1), dxfattribs={"layer": ROT, "insert": (x, y + 1), "height": 0.2})
            msp.add_text("14x60", dxfattribs={"layer": ROT, "insert": (x, y + 1.5), "height": 0.2})
        _viewport(doc.layouts.new("FOLHA %d" % (i + 1)), cx)
    p = str(tmp_path / nome)
    doc.saveas(p)
    return p


def test_a_extracao_grava_o_registro(tmp_path, monkeypatch):
    monkeypatch.delenv("ETIQUETA_ENTRE_DESENHOS_SOMBRA", raising=False)
    r = dx.extract_dxf(_arquivo(tmp_path)).metadata[CHAVE]
    assert r["desenhos"] == 3 and r["textos"] == 5
    assert r["ocorrencias"] == 24 and r["maior_num_desenho"] == 8
    assert "14x60:12/3/4" in r["ex"]


def test_CONTROLE_arquivo_de_uma_planta_so_nao_tem_registro(tmp_path):
    assert CHAVE not in dx.extract_dxf(_arquivo(tmp_path, plantas=(A,))).metadata


def test_com_o_registro_e_sem_ele_a_ia_le_o_mesmo_texto(tmp_path, monkeypatch):
    monkeypatch.delenv("ETIQUETA_ENTRE_DESENHOS_SOMBRA", raising=False)
    com = dx.extract_dxf(_arquivo(tmp_path, "com.dxf"))
    assert CHAVE in com.metadata
    monkeypatch.setenv("ETIQUETA_ENTRE_DESENHOS_SOMBRA", "0")
    sem = dx.extract_dxf(_arquivo(tmp_path, "sem.dxf"))
    assert CHAVE not in sem.metadata, "a chave de desligar não desligou"
    assert (com.to_structured_prompt().replace("com.dxf", "X")
            == sem.to_structured_prompt().replace("sem.dxf", "X"))
    assert CHAVE not in com.to_structured_prompt()
    assert [getattr(t, "fora_da_contagem", False) for t in com.texts] \
        == [getattr(t, "fora_da_contagem", False) for t in sem.texts], "o registro tirou texto da conta"
    assert "14x60" in com.to_structured_prompt(), "a etiqueta continua indo para a IA"


# ── a fiação ────────────────────────────────────────────────────────────────
def test_o_registro_fica_fora_do_prompt_e_o_log_e_de_diagnostico():
    assert CHAVE in dx.DXFExtraction._METADADOS_FORA_DO_PROMPT
    assert "motor:etiqueta-entre-desenhos" in main._STAGES_DIAGNOSTICO
    fonte = io.open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8").read()
    assert fonte.count('"motor:etiqueta-entre-desenhos",') == 2, "um no conjunto de stages, um no log"
    assert '"etiquetas_entre_desenhos") or {})' in fonte
