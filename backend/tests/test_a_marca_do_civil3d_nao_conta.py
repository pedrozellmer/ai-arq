# -*- coding: utf-8 -*-
"""A MARCA DE ESTACA do Civil 3D não entra na contagem de blocos.

🩸 30/12/2026 — o Civil 3D desenha o estaqueamento do alinhamento com blocos do
próprio programa: um traço em cada estaca, um círculo ou um triângulo em cada
ponto notável. O nome deles começa por "AeccTick". Entravam na contagem, e a
planilha de dois projetos de estrada e loteamento saiu com "marcos de
estaqueamento, 506 un" e "pontos notáveis, 48 un": 4 linhas, 3 com selo de
medido.

🔑 A régua olha o COMEÇO do nome do bloco (depois do prefixo de referência).
Nasce DESLIGADA (MARCA_DO_CIVIL3D_NAO_CONTA): em 0 só anota, pro log
`motor:marca-do-civil3d`.

O que NÃO pode mudar: a peça de drenagem do mesmo desenho (boca de lobo, poço de
visita), o bloco de biblioteca com "tick" ou "aecc" no meio do nome, outro bloco
"Aecc…" que não seja marca (fica contado, só aparece no registro), e todo o
resto do arquivo (comprimento, área, textos).
"""
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import marcas_do_civil3d, nome_de_marca_do_civil3d  # noqa: E402

CHAVE = "MARCA_DO_CIVIL3D_NAO_CONTA"
_VAZIO = {"tipos": {}, "outros": 0}


# ── a régua ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("nome", [
    "AeccTickLine", "AeccTickCircle", "AeccTickTriangle",
    "AECCTICKLINE", "aecctickcircle", "  AeccTickLine  ",
    # o conversor renomeia o bloco por instância
    "AeccTickLine_1_1", "AeccTickTriangle_12",
    # o desenho de eixo entrou como referência (vinculada e anexada)
    "eixo$0$AeccTickLine", "eixo|AeccTickCircle", "a$0$b$0$AeccTickLine",
])
def test_o_bloco_de_estaca_do_civil3d_e_marca(nome):
    assert nome_de_marca_do_civil3d(nome) is True


@pytest.mark.parametrize("nome", [
    "", None, 0, "TICK", "TickLine", "MARCO", "ESTACA", "BOCA_DE_LOBO",
    # "aecctick" no MEIO do nome não é o bloco do programa
    "POSTE_AECCTICK", "XAeccTickLine", "Marco AeccTickLine", "eixo-AeccTickLine",
    # outro bloco do Civil 3D que não é a marca de estaca
    "Aecc", "AeccOutro", "AeccTic", "eixo$0$AeccOutro",
])
def test_CONTROLE_o_que_nao_e_marca(nome):
    assert nome_de_marca_do_civil3d(nome) is False


def test_separa_a_marca_do_outro_bloco_do_civil3d():
    r = marcas_do_civil3d({"AeccTickLine": 506, "eixo$0$AeccTickCircle": 48, "AeccOutro": 3,
                           "BOCA_DE_LOBO": 30, "POCO_DE_VISITA": 13})
    assert r == {"tipos": {"AeccTickLine": 506, "eixo$0$AeccTickCircle": 48}, "outros": 1}
    # 🧪 CONTROLE: sem nenhum "Aecc…" não há o que dizer
    assert marcas_do_civil3d({"BOCA_DE_LOBO": 30, "POCO_DE_VISITA": 13}) == _VAZIO
    # só o outro: nada a tirar, mas conta
    assert marcas_do_civil3d({"AeccOutro": 3}) == {"tipos": {}, "outros": 1}


def test_nunca_levanta():
    assert marcas_do_civil3d(None) == _VAZIO
    assert marcas_do_civil3d({}) == _VAZIO
    assert marcas_do_civil3d([("AeccTickLine", 3)]) == _VAZIO
    assert marcas_do_civil3d({"AeccTickLine": "x", "AeccTickCircle": None}) == {
        "tipos": {"AeccTickLine": 0, "AeccTickCircle": 0}, "outros": 0}
    assert marcas_do_civil3d({None: 2, 7: 1}) == _VAZIO


# ── no extrator inteiro ──────────────────────────────────────────────────

def _bloco_retangulo(doc, nome, larg, alt):
    b = doc.blocks.new(nome)
    b.add_lwpolyline([(0, 0), (larg, 0), (larg, alt), (0, alt)], close=True)
    return b


def _doc(com_marcas=True, prefixo="", com_outro=False):
    """Planta de rua em metros: eixo de 300 m, duas guias e as duas divisas dos
    lotes, uma travessa de 120 m com 3 poços de visita, 5 bocas de lobo na rua e 3
    poços de visita e, com `com_marcas`, o estaqueamento do Civil 3D — 16 traços
    (um a cada 20 m), 4 círculos e 2 triângulos nos pontos notáveis. `prefixo` =
    nome de referência na frente dos blocos do Civil 3D; `com_outro` = mais um
    bloco "Aecc…" que não é marca."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_line((0, 0), (300, 0), dxfattribs={"layer": "EIXO"})
    msp.add_line((0, 4), (300, 4), dxfattribs={"layer": "GUIA"})
    msp.add_line((0, -4), (300, -4), dxfattribs={"layer": "GUIA"})
    msp.add_line((0, 30), (300, 30), dxfattribs={"layer": "DIVISA"})
    msp.add_line((0, -30), (300, -30), dxfattribs={"layer": "DIVISA"})
    msp.add_line((150, 0), (150, 120), dxfattribs={"layer": "EIXO"})
    _bloco_retangulo(doc, "BOCA_DE_LOBO", 1.0, 0.6)
    b = doc.blocks.new("POCO_DE_VISITA")
    b.add_circle((0, 0), 0.6)
    for k in range(5):
        msp.add_blockref("BOCA_DE_LOBO", (30 + 60 * k, 4.2), dxfattribs={"layer": "DRENAGEM"})
    for k in range(3):
        # na travessa: o desenho tem altura, a marca de 2 m é miúda perto dele
        msp.add_blockref("POCO_DE_VISITA", (150, 40 + 40 * k), dxfattribs={"layer": "DRENAGEM"})
    if com_marcas:
        t = doc.blocks.new(prefixo + "AeccTickLine")
        t.add_line((0, -1), (0, 1))
        c = doc.blocks.new(prefixo + "AeccTickCircle")
        c.add_circle((0, 0), 0.5)
        tr = doc.blocks.new(prefixo + "AeccTickTriangle")
        tr.add_lwpolyline([(-0.5, 0), (0.5, 0), (0, 0.9)], close=True)
        for k in range(16):
            msp.add_blockref(prefixo + "AeccTickLine", (20 * k, 0), dxfattribs={"layer": "ESTAQUEAMENTO"})
        for k in range(4):
            msp.add_blockref(prefixo + "AeccTickCircle", (70 * k + 7, 0), dxfattribs={"layer": "ESTAQUEAMENTO"})
        for k in range(2):
            msp.add_blockref(prefixo + "AeccTickTriangle", (130 * k + 13, 0), dxfattribs={"layer": "ESTAQUEAMENTO"})
    if com_outro:
        _bloco_retangulo(doc, "AeccOutro", 2.0, 2.0)
        for k in range(3):
            msp.add_blockref("AeccOutro", (90 * k + 9, 9), dxfattribs={"layer": "DRENAGEM"})
    return doc


def _extrai(tmp_path, monkeypatch, valor, **kw):
    if valor is None:
        monkeypatch.delenv(CHAVE, raising=False)
    else:
        monkeypatch.setenv(CHAVE, valor)
    caminho = os.path.join(str(tmp_path), "via.dxf")
    _doc(**kw).saveas(caminho)
    return dx.extract_dxf(caminho)


def _contagem(ex):
    return {b.name: b.count for b in ex.blocks}


def _resto(ex):
    return (round(sum(float(w.length) for w in ex.walls), 2), len(ex.texts),
            round(sum(float(h.area) for h in ex.hatches), 2))


_PECAS = {"BOCA_DE_LOBO": 5, "POCO_DE_VISITA": 3}
_MARCAS = {"AeccTickLine": 16, "AeccTickCircle": 4, "AeccTickTriangle": 2}
_REGISTRO = {"tipos": 3, "insercoes": 22, "outros": 0,
             "ex": ["AeccTickLine=16", "AeccTickCircle=4", "AeccTickTriangle=2"]}


@pytest.mark.parametrize("valor", [None, "0", "", "sim", "true"])
def test_chave_em_0_as_marcas_seguem_contadas_e_o_registro_diz(tmp_path, monkeypatch, valor):
    ex = _extrai(tmp_path, monkeypatch, valor)
    assert _contagem(ex) == dict(_PECAS, **_MARCAS)
    assert ex.metadata["marcas_do_civil3d"] == dict(_REGISTRO, liga=0)
    assert "civil3d" not in ex.blocos_descartados


def test_chave_em_1_as_marcas_saem_e_o_resto_fica_igual(tmp_path, monkeypatch):
    antes = _extrai(tmp_path, monkeypatch, "0")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert _contagem(ex) == _PECAS
    assert ex.metadata["marcas_do_civil3d"] == dict(_REGISTRO, liga=1)
    assert ex.blocos_descartados["civil3d"] == 22
    # o que não é bloco não muda
    assert _resto(ex) == _resto(antes) == (1620.0, 0, 0.0)
    # e o nome que saiu não aparece no texto que vai pra leitura
    p = ex.to_structured_prompt()
    assert "BOCA_DE_LOBO" in p and "POCO_DE_VISITA" in p
    assert "aecctick" not in p.lower()
    # 🧪 CONTROLE: com a chave em 0 os três estão lá
    p0 = antes.to_structured_prompt()
    assert all(nome in p0 for nome in _MARCAS)


def test_CONTROLE_arquivo_sem_bloco_do_civil3d_nao_muda_nem_ganha_registro(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        ex = _extrai(tmp_path, monkeypatch, valor, com_marcas=False)
        assert _contagem(ex) == _PECAS, valor
        assert "marcas_do_civil3d" not in ex.metadata, valor
        assert "civil3d" not in ex.blocos_descartados, valor


def test_o_outro_bloco_do_civil3d_fica_contado_e_so_entra_no_registro(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        ex = _extrai(tmp_path, monkeypatch, valor, com_marcas=False, com_outro=True)
        assert _contagem(ex) == dict(_PECAS, AeccOutro=3), valor
        assert ex.metadata["marcas_do_civil3d"] == {
            "liga": int(valor), "tipos": 0, "insercoes": 0, "outros": 1, "ex": []}, valor
        assert "civil3d" not in ex.blocos_descartados, valor
    # junto com as marcas: elas saem, ele fica
    ex = _extrai(tmp_path, monkeypatch, "1", com_outro=True)
    assert _contagem(ex) == dict(_PECAS, AeccOutro=3)
    assert ex.metadata["marcas_do_civil3d"] == dict(_REGISTRO, liga=1, outros=1)


def test_a_marca_que_veio_por_referencia_sai_e_o_registro_nao_guarda_o_nome_do_arquivo(tmp_path, monkeypatch):
    # referência ANEXADA: o bloco conta com o nome do arquivo na frente
    antes = _extrai(tmp_path, monkeypatch, "0", prefixo="viario|")
    assert _contagem(antes) == dict(_PECAS, **{"viario|" + n: q for n, q in _MARCAS.items()})
    assert "viario" in antes.to_structured_prompt().lower()
    # o registro traz o nome a partir de "Aecc", sem o prefixo
    assert antes.metadata["marcas_do_civil3d"] == dict(_REGISTRO, liga=0)
    ex = _extrai(tmp_path, monkeypatch, "1", prefixo="viario|")
    assert _contagem(ex) == _PECAS
    assert ex.metadata["marcas_do_civil3d"] == dict(_REGISTRO, liga=1)
    assert "viario" not in ex.to_structured_prompt().lower()


def test_CONTROLE_a_referencia_vinculada_ja_ficava_fora_da_contagem(tmp_path, monkeypatch):
    # "arquivo$0$nome" o extrator já descarta como anônimo, antes desta régua:
    # com a chave em 0 ou em 1 nada muda e não há registro
    for valor in ("0", "1"):
        ex = _extrai(tmp_path, monkeypatch, valor, prefixo="eixo$0$")
        assert _contagem(ex) == _PECAS, valor
        assert "marcas_do_civil3d" not in ex.metadata, valor
        assert ex.blocos_descartados["anonimo"] == 22, valor


def test_a_marca_de_dentro_da_planta_aberta_sai_tambem_do_registro_de_contados(tmp_path, monkeypatch):
    # com a planta aberta o bloco conta pelo nome sem o prefixo da referência
    monkeypatch.setattr(dx, "abrir_planta_em_bloco", lambda doc: {"liga": 1, "abertos": 1})
    antes = _extrai(tmp_path, monkeypatch, "0", prefixo="eixo$0$")
    assert _contagem(antes) == dict(_PECAS, **_MARCAS)
    assert set(antes.metadata["dinamicos_contados"]) >= set(_MARCAS)
    ex = _extrai(tmp_path, monkeypatch, "1", prefixo="eixo$0$")
    assert _contagem(ex) == _PECAS
    assert not set(ex.metadata.get("dinamicos_contados") or {}) & set(_MARCAS)


def test_o_registro_nao_vai_cru_pro_prompt(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        ex = _extrai(tmp_path, monkeypatch, valor)
        assert "marcas_do_civil3d" not in ex.to_structured_prompt(), valor
    # 🧪 CONTROLE: sem a lista que tira o registro do prompt, ele aparece
    monkeypatch.setattr(dx.DXFExtraction, "_METADADOS_FORA_DO_PROMPT", frozenset())
    assert "marcas_do_civil3d" in ex.to_structured_prompt()


def test_a_regua_que_falha_nao_derruba_a_extracao(tmp_path, monkeypatch):
    def quebra(_contagem_de_blocos):
        raise RuntimeError("de propósito")
    monkeypatch.setattr(dx, "marcas_do_civil3d", quebra)
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert _contagem(ex) == dict(_PECAS, **_MARCAS)
    assert "marcas_do_civil3d" not in ex.metadata


# ── no log e na avaliação ────────────────────────────────────────────────

def test_a_linha_do_log(tmp_path, monkeypatch):
    import main
    ex = _extrai(tmp_path, monkeypatch, "0")
    assert main._marca_do_civil3d_resumo(ex) == (
        "liga=0 tipos=3 insercoes=22 outros=0 "
        "ex=[AeccTickLine=16; AeccTickCircle=4; AeccTickTriangle=2]")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert main._marca_do_civil3d_resumo(ex).startswith("liga=1 tipos=3 insercoes=22 ")
    # sem o caso não há linha
    assert main._marca_do_civil3d_resumo(_extrai(tmp_path, monkeypatch, "0", com_marcas=False)) == ""
    assert main._marca_do_civil3d_resumo(None) == ""
    assert main._marca_do_civil3d_resumo(object()) == ""


def test_a_chave_nasce_desligada_e_e_avaliavel_e_a_etapa_e_diagnostico():
    import main
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert "motor:marca-do-civil3d" in main._STAGES_DIAGNOSTICO
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        fonte = f.read()
    assert fonte.count('"motor:marca-do-civil3d",') == 2, "um no conjunto de stages, um no log"
    assert fonte.count("_marca_do_civil3d_resumo(extraction)") == 2, "a função e a chamada no log"
    assert os.environ.get(CHAVE, "0") in ("0", "")
    # a chave é lida no extrator, uma vez só, e só "1" liga
    with open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8") as f:
        fonte_dx = f.read()
    assert fonte_dx.count('os.environ.get("%s", "0").strip() == "1"' % CHAVE) == 1
