# -*- coding: utf-8 -*-
"""A MARCA de corte com atributo não é o título da planta.

🩸 16/12/2026 — planta de um pavimento com o símbolo que marca por onde passa um
corte parcial. O símbolo tem dois atributos: a folha onde o corte está
desenhado e o nome do corte, este num tag de título. O nome do corte virou o
título da janela da planta inteira: ela ficou 'vista' e todo o comprimento dela
saiu da conta (de 32.545 m de linha sobraram 129 m; nenhuma parede).

🔑 Título de desenho diz o que o desenho É; a marca diz ONDE o corte está
desenhado. A regra só vale quando TODOS os títulos de atributo da janela são de
vista, cada um vem de um símbolo que cita uma folha, e a janela tem 3 ou mais
nomes de ambiente. Nasce DESLIGADA (MARCA_DE_CORTE_NO_ATRIBUTO_NAO_E_TITULO): em
0 só anota.

A marca sai do título e SÓ: a janela fica como a que não tem título de atributo,
e o título do PAPEL segue dizendo o que ela é.

O que NÃO pode mudar: o corte de verdade cujo título não cita folha (o corte
também etiqueta os ambientes), o corte sem ambientes, a planta e o detalhe
titulados por atributo.
"""
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import folha_citada, marca_de_corte_no_atributo  # noqa: E402
from test_a_leitura_por_folha import _viewport  # noqa: E402

CHAVE = "MARCA_DE_CORTE_NO_ATRIBUTO_NAO_E_TITULO"
_MARCA = ("CORTE PARCIAL 03", "FL. 0907")
_CORTE_DE_VERDADE = ("CORTE AA", "")
_AMBIENTES = ("HALL", "TERRAÇO", "SALA TÉCNICA", "COPA", "DEPÓSITO")
_RESUMO = "CORTE PARCIAL 03 (FL. 0907) · 5 ambientes"


# ── a régua ───────────────────────────────────────────────────────────────────

def test_a_marca_que_cita_folha_sobre_a_planta_e_marca():
    assert marca_de_corte_no_atributo([_MARCA], 5) == (_RESUMO, True)


def test_duas_marcas_citando_folha_saem_as_duas_no_resumo():
    resumo, e_marca = marca_de_corte_no_atributo([_MARCA, ("ELEVAÇÃO 02", "FOLHA 12")], 4)
    assert e_marca and resumo == "CORTE PARCIAL 03 (FL. 0907) | ELEVAÇÃO 02 (FOLHA 12) · 4 ambientes"


def test_CONTROLE_titulo_de_corte_que_nao_cita_folha_so_vai_pro_registro():
    assert marca_de_corte_no_atributo([_CORTE_DE_VERDADE], 5) == ("CORTE AA (sem folha) · 5 ambientes", False)
    # e UM que não cita, no meio das marcas, desarma tudo: a janela tem título
    resumo, e_marca = marca_de_corte_no_atributo([_MARCA, _CORTE_DE_VERDADE], 5)
    assert resumo and not e_marca


def test_CONTROLE_poucos_ambientes_nao_e_planta():
    assert marca_de_corte_no_atributo([_MARCA], 2) == ("", False)
    # 🧪 e a MESMA marca com o 3º ambiente passa (a régua mede os ambientes)
    assert marca_de_corte_no_atributo([_MARCA], 3)[1]


@pytest.mark.parametrize("titulo", ["PLANTA BAIXA 5º PAVIMENTO", "DETALHE DA BANCADA", "ESQUEMA VERTICAL",
                                    "QUADRO DE ÁREAS"])
def test_CONTROLE_titulo_que_nao_e_de_vista_nunca_e_marca(titulo):
    assert marca_de_corte_no_atributo([(titulo, "FL. 0907")], 9) == ("", False), titulo
    # e junto de uma marca também não: os títulos discordam, a janela já fica sem tipo
    assert marca_de_corte_no_atributo([_MARCA, (titulo, "FL. 0907")], 9) == ("", False), titulo


def test_vazio_nao_quebra():
    assert marca_de_corte_no_atributo([], 9) == ("", False)
    assert marca_de_corte_no_atributo(None, 9) == ("", False)


@pytest.mark.parametrize("valor", ["FL. 0907", "fl 0431D", "FLS. 31", "FOLHA 12", "Folha A-03", "PRANCHA 7",
                                   "PR-05", "PR.12", "FOLHA 03/10", "  FL.   0907  "])
def test_as_formas_de_citar_folha(valor):
    assert folha_citada(valor) == " ".join(valor.split()), valor


@pytest.mark.parametrize("valor", ["", None, "0907", "ESC. 1:50", "CORTE PARCIAL 03", "FLAT 2", "FLOREIRA 2",
                                   "PROJ 12", "PRAÇA 3", "FOLHA", "PRANCHA DE DETALHES", "FL. 0907 E 0908 DO ANEXO"])
def test_CONTROLE_o_que_nao_cita_folha(valor):
    assert folha_citada(valor) == "", valor


# ── na janela ─────────────────────────────────────────────────────────────────

def _doc(marcas=(_MARCA,), ambientes=_AMBIENTES, y_dos_ambientes=4, escala=""):
    """Uma folha com UMA janela (0..20 × 0..15): a planta, com duas paredes de
    18 m, seis peças e os nomes dos ambientes. Cada marca é um símbolo com o
    nome do corte num tag de título e, quando há, a folha citada em outro.
    `escala` = um terceiro atributo no símbolo, que NÃO cita folha."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i, t in enumerate(ambientes):
        msp.add_text(t, dxfattribs={"height": 0.25, "insert": (1 + 3.5 * i, y_dos_ambientes)})
    simbolo = doc.blocks.new("MARCA")
    simbolo.add_circle((0, 0), 0.4)
    simbolo.add_attdef("ESCALA", (0, 0.5), dxfattribs={"height": 0.2})
    simbolo.add_attdef("FOLHA", (0, 0.2), dxfattribs={"height": 0.2})
    simbolo.add_attdef("TITULO-DA-MARCA", (0, -0.2), dxfattribs={"height": 0.2})
    for k, (nome, folha) in enumerate(marcas):
        y = 8 + 1.5 * k
        ref = msp.add_blockref("MARCA", (15, y), dxfattribs={"layer": "SIMBOLO"})
        if escala:
            ref.add_attrib("ESCALA", escala, (15, y + 0.5))
        if folha:
            ref.add_attrib("FOLHA", folha, (15, y + 0.2))
        ref.add_attrib("TITULO-DA-MARCA", nome, (15, y - 0.2))
    peca = doc.blocks.new("PECA")
    peca.add_circle((0, 0), 0.05)
    for k in range(6):
        msp.add_blockref("PECA", (2 + 2.5 * k, 11), dxfattribs={"layer": "LOUCA"})
    msp.add_line((1, 13), (19, 13), dxfattribs={"layer": "PAREDE"})
    msp.add_line((1, 1), (19, 1), dxfattribs={"layer": "PAREDE"})
    _viewport(doc.layouts.new("F1"), (0, 0, 20, 15))
    return doc


def _folha(liga, **kw):
    (f,) = dx.mapa_de_folhas(_doc(**kw), False, liga)["folhas"]
    return f


def test_chave_em_0_a_planta_segue_vista_e_so_anota():
    f = _folha(False)
    assert f["tipo"] == "vista" and f["titulo"] == "CORTE PARCIAL 03", f
    assert f["marca_no_atributo"] == "liga=0 " + _RESUMO, f
    assert not f.get("marca_aplicada") and not f.get("sem_titulo_de_proposito"), f
    # o padrão do parâmetro é DESLIGADO
    (g,) = dx.mapa_de_folhas(_doc())["folhas"]
    assert g["tipo"] == "vista" and g["marca_no_atributo"].startswith("liga=0 "), g


def test_chave_em_1_a_planta_fica_sem_tipo():
    f = _folha(True)
    assert f["tipo"] == "" and f["titulo"] == "", f
    assert f["marca_no_atributo"] == "liga=1 " + _RESUMO, f
    assert f.get("marca_aplicada"), f
    # 🪤 não é "sem título de propósito": isso calaria o papel (ver abaixo)
    assert not f.get("sem_titulo_de_proposito"), f


def test_chave_em_1_duas_marcas_citando_folha_tambem_saem():
    f = _folha(True, marcas=(_MARCA, ("CORTE PARCIAL 04", "FL. 0908")))
    assert f["tipo"] == "" and f.get("marca_aplicada"), f


def test_CONTROLE_corte_de_verdade_com_ambientes_segue_vista_com_a_chave():
    # o título do corte não cita folha: nome de ambiente sozinho não separa
    f = _folha(True, marcas=(_CORTE_DE_VERDADE,))
    assert f["tipo"] == "vista" and f["titulo"] == "CORTE AA", f
    assert f["marca_no_atributo"] == "liga=1 nao-aplica CORTE AA (sem folha) · 5 ambientes", f
    assert not f.get("marca_aplicada"), f


def test_CONTROLE_marca_junto_de_titulo_que_nao_cita_folha_segue_vista_com_a_chave():
    f = _folha(True, marcas=(_MARCA, _CORTE_DE_VERDADE))
    assert f["tipo"] == "vista" and not f.get("marca_aplicada"), f
    assert f["marca_no_atributo"].startswith("liga=1 nao-aplica "), f


def test_CONTROLE_corte_sem_ambientes_segue_vista_com_a_chave_e_nem_anota():
    f = _folha(True, ambientes=("HALL", "COPA"))
    assert f["tipo"] == "vista" and not f.get("marca_no_atributo"), f


def test_CONTROLE_ambiente_fora_da_janela_nao_conta():
    # 🧬 mutante vivo em 16/12: contava os ambientes do arquivo inteiro. Os
    # cinco nomes existem, mas acima da janela (ela vai de 0 a 15).
    f = _folha(True, y_dos_ambientes=40)
    assert f["tipo"] == "vista" and not f.get("marca_no_atributo"), f


def test_CONTROLE_outro_atributo_do_simbolo_que_nao_cita_folha_nao_vale_por_folha():
    # 🧬 mutante vivo em 16/12: qualquer outro atributo do símbolo valia por
    # folha. O título de corte com a ESCALA ao lado segue sendo título.
    f = _folha(True, marcas=(_CORTE_DE_VERDADE,), escala="ESC. 1:50")
    assert f["tipo"] == "vista" and not f.get("marca_aplicada"), f
    assert f["marca_no_atributo"] == "liga=1 nao-aplica CORTE AA (sem folha) · 5 ambientes", f
    # 🧪 e o MESMO símbolo com a folha DEPOIS da escala é marca
    g = _folha(True, escala="ESC. 1:50")
    assert g["tipo"] == "" and g.get("marca_aplicada"), g
    assert g["marca_no_atributo"] == "liga=1 " + _RESUMO, g


def test_com_a_chave_a_janela_cai_na_busca_pelo_titulo_como_a_que_nao_tem_titulo(monkeypatch):
    # A busca pelo título no modelo só lê TEXTO: não reencontra a marca, que é
    # atributo. Por isso (ao contrário da chamada de detalhe) ela NÃO é pulada:
    # a janela fica igual à que nunca teve título de atributo.
    vezes = []

    def _espia(msp, caixa=None):
        vezes.append(caixa)
        return []

    monkeypatch.setattr(dx, "_desenhos_no_modelo", _espia)
    (f,) = dx.mapa_de_folhas(_doc(), False, True)["folhas"]
    assert len(vezes) == 1 and f["tipo"] == "", (vezes, f)
    # 🧪 CONTROLE do espião: com a chave em 0 a janela tem título e não se procura
    dx.mapa_de_folhas(_doc(), False, False)
    assert len(vezes) == 1, vezes


@pytest.mark.parametrize("titulo,tipo", [("PLANTA BAIXA 5º PAVIMENTO", "planta"), ("DETALHE DA BANCADA", "fora")])
def test_CONTROLE_planta_e_detalhe_titulados_por_atributo_nao_mudam(titulo, tipo):
    for liga in (False, True):
        f = _folha(liga, marcas=((titulo, "FL. 0907"),))
        assert f["tipo"] == tipo and not f.get("marca_no_atributo"), (liga, f)


def test_CONTROLE_marca_e_titulo_de_planta_juntos_ja_ficavam_sem_tipo():
    # os dois títulos discordam: a janela nunca foi 'vista', e a regra não entra
    for liga in (False, True):
        f = _folha(liga, marcas=(_MARCA, ("PLANTA BAIXA 5º PAVIMENTO", "")))
        assert f["tipo"] == "" and not f.get("marca_no_atributo"), (liga, f)


# ── o título do PAPEL segue valendo ───────────────────────────────────────────

def _com_papel(titulo_no_papel, liga):
    """A planta com a marca e um título escrito no papel, logo abaixo da janela."""
    doc = _doc()
    doc.layouts.get("F1").add_text(titulo_no_papel, dxfattribs={"height": 5, "insert": (105, 65)})
    (f,) = dx.mapa_de_folhas(doc, False, liga)["folhas"]
    return f


def test_com_a_chave_o_papel_diz_que_e_planta_e_quantos_andares():
    f = _com_papel("PLANTA BAIXA 2º AO 5º PAVIMENTO", True)
    assert f["tipo"] == "planta" and f.get("titulo_no_papel"), f
    assert f["andares"] == 4, f
    assert f["marca_no_atributo"].startswith("liga=1 "), f
    # 🧪 CONTROLE: com a chave em 0 a MESMA folha segue vista, pela marca
    g = _com_papel("PLANTA BAIXA 2º AO 5º PAVIMENTO", False)
    assert g["tipo"] == "vista" and not g.get("titulo_no_papel"), g


def test_CONTROLE_com_a_chave_o_papel_que_diz_corte_mantem_a_janela_vista():
    f = _com_papel("CORTE LONGITUDINAL", True)
    assert f["tipo"] == "vista" and f["titulo"] == "CORTE LONGITUDINAL", f


# ── no extrator inteiro ───────────────────────────────────────────────────────

def _arquivo(tmp_path, **kw):
    caminho = os.path.join(str(tmp_path), "pavimento.dxf")
    _doc(**kw).saveas(caminho)
    return caminho


def _metros(ex):
    return round(sum(float(w.length) for w in ex.walls), 1)


def test_chave_em_0_a_planta_perde_o_comprimento_como_hoje_e_o_log_diz(tmp_path, monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert ex.folhas.get("aplicada"), ex.folhas
    assert _metros(ex) == 0.0, [(w.layer, w.length) for w in ex.walls]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "vista" and d["marca"] == "liga=0 " + _RESUMO, d
    import main
    linha = main._leitura_por_folha_resumo(ex)
    # o tipo que a janela teve vai na frente: "vista:" é o alcance da chave
    assert "marca_no_atributo=[vista:liga=0 " + _RESUMO + "]" in linha, linha
    # o registro não vai pro prompt
    p = ex.to_structured_prompt()
    assert "liga=0" not in p and "· 5 ambientes" not in p


def test_chave_em_1_a_planta_fica_na_conta(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert _metros(ex) == 36.0, [(w.layer, w.length) for w in ex.walls]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "" and d["marca"] == "liga=1 " + _RESUMO, d
    import main
    assert "marca_no_atributo=[-:liga=1 " + _RESUMO + "]" in main._leitura_por_folha_resumo(ex)


def test_CONTROLE_corte_de_verdade_perde_o_comprimento_com_ou_sem_a_chave(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        monkeypatch.setenv(CHAVE, valor)
        ex = dx.extract_dxf(_arquivo(tmp_path, marcas=(_CORTE_DE_VERDADE,)))
        assert _metros(ex) == 0.0, valor
        (d,) = ex.folhas["desenhos_lista"]
        assert d["tipo"] == "vista", (valor, d)
        assert d["marca"] == "liga=%s nao-aplica CORTE AA (sem folha) · 5 ambientes" % valor, (valor, d)
        import main
        assert "marca_no_atributo=[vista:liga=%s nao-aplica " % valor in main._leitura_por_folha_resumo(ex), valor


def test_CONTROLE_corte_sem_ambientes_nem_aparece_no_log(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        monkeypatch.setenv(CHAVE, valor)
        ex = dx.extract_dxf(_arquivo(tmp_path, ambientes=("HALL",)))
        (d,) = ex.folhas["desenhos_lista"]
        assert d["tipo"] == "vista" and "marca" not in d, (valor, d)
        import main
        assert "marca_no_atributo" not in main._leitura_por_folha_resumo(ex), valor


def test_a_chave_nasce_desligada_e_e_avaliavel():
    import main
    with open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8") as f:
        src = f.read()
    assert 'os.environ.get("%s", "0") == "1"' % CHAVE in src
    assert CHAVE in main._CHAVES_AVALIAVEIS
