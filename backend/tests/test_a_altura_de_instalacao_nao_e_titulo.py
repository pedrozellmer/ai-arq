# -*- coding: utf-8 -*-
"""A altura de instalação escrita no desenho não é o título da janela.

🩸 23/12/2026 (job 177a18c2) — uma planta de elétrica: ao lado de cada trecho
de eletrocalha vinha a altura em que ela corre ("Elev. 2,80 m"), 15 vezes, na
maior letra do desenho. Todo texto começava por "Elev.", que passa por começo
de título, e o tipo que sai dele é 'vista': a planta foi lida como elevação,
perdeu o comprimento inteiro (1.392,6 m) e as três linhas de eletrocalha e de
eletroduto saíram em branco com a observação "prancha de corte".

🔑 Título de elevação não traz medida. A etiqueta é "Elev." + número + UNIDADE
e mais nada. Só vale quando TODOS os candidatos a título da janela são etiqueta
dessas. Nasce DESLIGADA (ALTURA_DE_INSTALACAO_NAO_E_TITULO): em 0 só anota.

O que NÃO pode mudar: a elevação de verdade ("ELEVAÇÃO 1"), a janela que
mistura a etiqueta com um título, a etiqueta em letra menor que o título, o
número sem unidade.
"""
import inspect
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import alturas_de_instalacao  # noqa: E402
from engine_rules import parece_titulo_de_desenho, tipo_do_desenho  # noqa: E402
from test_a_leitura_por_folha import _viewport  # noqa: E402

CHAVE = "ALTURA_DE_INSTALACAO_NAO_E_TITULO"
#: as etiquetas do cenário: 3 vezes a mesma altura e uma diferente
ALTURAS = ("Elev. 2,80 m", "Elev. 2,80 m", "Elev. 2,80 m", "Elev.0,30 m")
RESUMO = "4 de 4: Elev. 2,80 m | Elev.0,30 m"
TITULO_HOJE = "Elev. 2,80 m | Elev.0,30 m"


# ── a régua ──────────────────────────────────────────────────────────────────
def test_CONTROLE_o_cenario_e_o_medido_a_etiqueta_passa_por_titulo_de_vista():
    for t in ("Elev. 2,80 m", "Elev.0,30 m"):
        assert parece_titulo_de_desenho(t) and tipo_do_desenho(t) == "vista", t


def test_todas_as_etiquetas_o_resumo_conta_e_diz_que_sao_todas():
    assert alturas_de_instalacao(list(ALTURAS)) == (RESUMO, True)


@pytest.mark.parametrize("texto", [
    "Elev. 2,80 m", "Elev.0,30 m", "ELEV. 3 M", "Elevação 2,80m", "ELEVAÇÃO: 120 cm",
    "elev = +2,80 m", "Elev. -0,30 m", "ELEV 2800 mm", "elevacao 2.80 m", "Elev. 2,80 m.",
    "  Elev.   2,80   m  ", "%%UElev. 2,80 m"])
def test_o_que_e_altura_de_instalacao(texto):
    resumo, todas = alturas_de_instalacao([texto])
    assert resumo.startswith("1 de 1: ") and todas is True, texto


@pytest.mark.parametrize("texto", [
    # nome de desenho: sem medida, ou com número e SEM unidade
    "ELEVAÇÃO 1", "ELEV. A", "ELEVAÇÃO 2", "ELEV. 2.1", "ELEVAÇÃO 2,80", "ELEVAÇÃO",
    "ELEVAÇÃO 1 MURO", "ELEVAÇÃO 3 M2", "ELEVAÇÃO FRONTAL", "ELEVAÇÃO 01 - ESC. 1:50",
    # a medida com mais texto depois não é só a etiqueta
    "Elev. 2,80 m do piso", "Elev. 2,80 m - ELETROCALHA",
    # outras palavras de vista não são altura
    "CORTE 2,80 m", "VISTA 1", "FACHADA 12 m", "PLANTA BAIXA", "NIVEL 2,80 m",
    # número fora do que é altura
    "Elev. 12345 m", "Elev. m", "Elev. 2,8000 m"])
def test_CONTROLE_o_que_nao_e_altura_de_instalacao(texto):
    assert alturas_de_instalacao([texto]) == ("", False), texto


def test_a_janela_que_mistura_altura_e_titulo_nao_sao_todas():
    assert alturas_de_instalacao(["Elev. 2,80 m", "ELEVAÇÃO 1"]) == ("1 de 2: Elev. 2,80 m", False)
    assert alturas_de_instalacao(["PLANTA BAIXA", "Elev. 2,80 m", "Elev. 2,80 m"]) == (
        "2 de 3: Elev. 2,80 m", False)


def test_o_resumo_mostra_ate_quatro_textos_diferentes_e_cabe_em_cem():
    seis = ["Elev. %d,10 m" % i for i in range(1, 7)]
    resumo, todas = alturas_de_instalacao(seis + seis)
    assert todas is True
    assert resumo == "12 de 12: Elev. 1,10 m | Elev. 2,10 m | Elev. 3,10 m | Elev. 4,10 m"
    longo, _ = alturas_de_instalacao(["Elevação: +%d,123 mm" % i for i in range(1000, 1004)])
    assert len(longo) == 100 and longo.startswith("4 de 4: Elevação: +1000,123 mm")


@pytest.mark.parametrize("entrada", [None, [], [None], ["", "   "], [None, ""]])
def test_entrada_vazia_ou_torta_nao_quebra(entrada):
    assert alturas_de_instalacao(entrada) == ("", False)


def test_vazio_no_meio_nao_conta_como_candidato():
    assert alturas_de_instalacao(["Elev. 2,80 m", "", None]) == ("1 de 1: Elev. 2,80 m", True)


def test_CONTROLE_nao_e_a_etiqueta_de_nivel_solta_que_ja_existia():
    # o símbolo de nível "+3,15" (sem a palavra) é de outra régua, e vice-versa
    assert dx._RE_ETIQUETA_DE_NIVEL.match("+3,15") and not dx._RE_ALTURA_DE_INSTALACAO.match("+3,15")
    assert dx._RE_ALTURA_DE_INSTALACAO.match("Elev. 2,80 m")
    assert not dx._RE_ETIQUETA_DE_NIVEL.match("Elev. 2,80 m")


# ── na janela ────────────────────────────────────────────────────────────────
def _doc(alturas=ALTURAS, altura_da_etiqueta=0.5, outros=(), texto_no_papel=""):
    """Uma folha com UMA janela (0..20 × 0..15 no modelo): a planta com duas
    linhas de 18 m e, escritas sobre ela, as alturas de instalação.
    `outros`: [(texto, altura da letra)] escritos no mesmo desenho.
    `texto_no_papel`: o título que a folha escreve logo abaixo da janela."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i, t in enumerate(alturas):
        msp.add_text(t, dxfattribs={"height": altura_da_etiqueta, "insert": (1 + 4.5 * i, 9)})
    for i, (t, h) in enumerate(outros):
        msp.add_text(t, dxfattribs={"height": h, "insert": (2 + 6 * i, 5)})
    msp.add_line((1, 13), (19, 13), dxfattribs={"layer": "LEITO"})
    msp.add_line((1, 1), (19, 1), dxfattribs={"layer": "LEITO"})
    lay = doc.layouts.new("F1")
    _viewport(lay, (0, 0, 20, 15))
    if texto_no_papel:
        lay.add_text(texto_no_papel, dxfattribs={"height": 5, "insert": (105, 65)})
    return doc


def _folha(liga, **kw):
    (f,) = dx.mapa_de_folhas(_doc(**kw), False, False, False, liga)["folhas"]
    return f


def test_chave_em_0_a_planta_segue_lida_como_vista_e_so_anota():
    f = _folha(False)
    assert f["tipo"] == "vista" and f["titulo"] == TITULO_HOJE, f
    assert f["altura_no_titulo"] == "liga=0 " + RESUMO, f
    assert not f.get("altura_aplicada"), f
    # o padrão do parâmetro é DESLIGADO
    (g,) = dx.mapa_de_folhas(_doc())["folhas"]
    assert g["tipo"] == "vista" and g["altura_no_titulo"] == "liga=0 " + RESUMO, g


def test_chave_em_1_a_janela_fica_sem_titulo_e_sem_tipo():
    f = _folha(True)
    assert f["tipo"] == "" and f["titulo"] == "", f
    assert f["altura_no_titulo"] == "liga=1 " + RESUMO and f.get("altura_aplicada"), f
    assert (f["andares"], f["como"]) == (1, ""), f


def test_chave_em_1_o_papel_diz_o_que_a_janela_e():
    f = _folha(True, texto_no_papel="PLANTA BAIXA TÉRREO")
    assert f["tipo"] == "planta" and f["titulo"] == "PLANTA BAIXA TÉRREO", f
    assert f.get("titulo_no_papel") and f.get("altura_aplicada"), f
    # 🧪 CONTROLE: em 0 a mesma folha segue vista, pelas etiquetas do desenho
    g = _folha(False, texto_no_papel="PLANTA BAIXA TÉRREO")
    assert g["tipo"] == "vista" and g["titulo"] == TITULO_HOJE and not g.get("altura_aplicada"), g


def test_chave_em_1_o_papel_que_diz_elevacao_segue_valendo():
    # tirar a etiqueta não faz da janela uma planta: se a folha diz elevação, é
    f = _folha(True, texto_no_papel="ELEVAÇÃO 1")
    assert f["tipo"] == "vista" and f["titulo"] == "ELEVAÇÃO 1" and f.get("altura_aplicada"), f


@pytest.mark.parametrize("liga", [False, True])
def test_CONTROLE_a_elevacao_de_verdade_com_etiquetas_segue_vista(liga):
    # o título e as etiquetas na MESMA letra: a janela mistura, fica como está
    f = _folha(liga, outros=(("ELEVAÇÃO 1", 0.5),))
    assert f["tipo"] == "vista", (liga, f)
    assert "ELEVAÇÃO 1" in f["titulo"] and "Elev. 2,80 m" in f["titulo"], (liga, f)
    assert f["altura_no_titulo"] == "liga=%d nao-aplica 4 de 5: Elev. 2,80 m | Elev.0,30 m" % liga, f
    assert not f.get("altura_aplicada"), (liga, f)


@pytest.mark.parametrize("liga", [False, True])
def test_CONTROLE_a_planta_com_titulo_e_etiquetas_na_mesma_letra_nao_muda(liga):
    # 🪤 hoje fica SEM tipo (planta × vista não decidem) e a chave não mexe nisso
    f = _folha(liga, outros=(("PLANTA BAIXA", 0.5),))
    assert f["tipo"] == "" and "PLANTA BAIXA" in f["titulo"], (liga, f)
    assert f["altura_no_titulo"].startswith("liga=%d nao-aplica 4 de 5: " % liga), (liga, f)
    assert not f.get("altura_aplicada"), (liga, f)


@pytest.mark.parametrize("liga", [False, True])
def test_CONTROLE_a_etiqueta_em_letra_menor_que_o_titulo_nem_e_candidata(liga):
    f = _folha(liga, altura_da_etiqueta=0.2, outros=(("PLANTA BAIXA", 0.5),))
    assert f["tipo"] == "planta" and f["titulo"] == "PLANTA BAIXA", (liga, f)
    assert "altura_no_titulo" not in f and not f.get("altura_aplicada"), (liga, f)


@pytest.mark.parametrize("liga", [False, True])
def test_CONTROLE_a_elevacao_so_com_o_titulo_nao_ganha_registro(liga):
    f = _folha(liga, alturas=(), outros=(("ELEVAÇÃO 1", 0.5),))
    assert f["tipo"] == "vista" and f["titulo"] == "ELEVAÇÃO 1", (liga, f)
    assert "altura_no_titulo" not in f, (liga, f)


@pytest.mark.parametrize("liga", [False, True])
def test_CONTROLE_o_numero_sem_unidade_e_nome_de_desenho(liga):
    f = _folha(liga, alturas=("ELEVAÇÃO 2", "ELEV. 2.1"))
    assert f["tipo"] == "vista" and "altura_no_titulo" not in f, (liga, f)


def test_com_a_chave_a_busca_pelo_titulo_no_modelo_nao_roda(monkeypatch):
    # 🪤 sem tipo em janela nenhuma, o plano B procura os desenhos pelo título no
    # modelo — e acharia as MESMAS etiquetas, tirando a planta em volta delas
    buscas = []

    def _espia(msp, caixa=None):
        buscas.append(caixa)
        return [{"folha": "modelo", "titulo": "Elev. 2,80 m", "tipo": "vista", "andares": 1,
                 "como": "", "caixa": (0, 0, 5, 5)}]

    monkeypatch.setattr(dx, "_desenhos_no_modelo", _espia)
    m = dx.mapa_de_folhas(_doc(), False, False, False, True)
    assert not buscas and m.get("origem", "") != "modelo", (buscas, m.get("origem"))
    assert [f["tipo"] for f in m["folhas"]] == [""], m["folhas"]
    # 🧪 CONTROLE do espião: a janela sem título nenhum CAI no plano B
    m2 = dx.mapa_de_folhas(_doc(alturas=()), False, False, False, True)
    assert len(buscas) == 1 and m2.get("origem") == "modelo", (buscas, m2.get("origem"))
    # 🧪 CONTROLE: a janela que MISTURA (a chave não aplicou) não trava a busca
    buscas.clear()
    dx.mapa_de_folhas(_doc(outros=(("PLANTA BAIXA", 0.5),)), False, False, False, True)
    assert len(buscas) == 1, buscas


def test_CONTROLE_as_outras_chaves_de_titulo_nao_ligam_esta():
    (f,) = dx.mapa_de_folhas(_doc(), True, True, True)["folhas"]
    assert f["tipo"] == "vista" and f["altura_no_titulo"] == "liga=0 " + RESUMO, f


# ── no extrator inteiro ──────────────────────────────────────────────────────
def _arquivo(tmp_path, **kw):
    caminho = os.path.join(str(tmp_path), "prancha.dxf")
    _doc(**kw).saveas(caminho)
    return caminho


def _metros(ex):
    return round(sum(float(w.length) for w in ex.walls), 1)


def test_chave_em_0_o_comprimento_da_planta_sai_como_hoje_e_o_log_diz(tmp_path, monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert _metros(ex) == 0.0, [(w.layer, w.length) for w in ex.walls]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "vista" and d["altura_no_titulo"] == "liga=0 " + RESUMO, d
    import main
    linha = main._leitura_por_folha_resumo(ex)
    # o tipo que a janela teve vai na frente: "vista:" é o alcance da chave
    assert "altura_no_titulo=[vista:liga=0 %s]" % RESUMO in linha, linha
    # e o título com que a janela virou vista passa a ficar no registro
    assert "vista_titulos=[%s]" % TITULO_HOJE in linha, linha
    # o registro não vai pro prompt
    p = ex.to_structured_prompt()
    assert "liga=0" not in p and "altura_no_titulo" not in p


def test_chave_em_1_o_comprimento_da_planta_volta_pra_conta(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path, texto_no_papel="PLANTA BAIXA TÉRREO"))
    assert _metros(ex) == 36.0, [(w.layer, w.length) for w in ex.walls]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "planta" and d["titulo"] == "PLANTA BAIXA TÉRREO", d
    assert d["altura_no_titulo"] == "liga=1 " + RESUMO, d
    import main
    linha = main._leitura_por_folha_resumo(ex)
    assert "altura_no_titulo=[planta:liga=1 %s]" % RESUMO in linha, linha
    assert "vista_titulos" not in linha, linha
    p = ex.to_structured_prompt()
    assert "liga=1" not in p and "altura_no_titulo" not in p


def test_chave_em_1_sem_titulo_no_papel_o_comprimento_tambem_volta(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert _metros(ex) == 36.0, [(w.layer, w.length) for w in ex.walls]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "" and d["altura_no_titulo"] == "liga=1 " + RESUMO, d
    import main
    assert "altura_no_titulo=[-:liga=1 %s]" % RESUMO in main._leitura_por_folha_resumo(ex)


@pytest.mark.parametrize("valor", ["0", "1"])
def test_CONTROLE_a_elevacao_de_verdade_perde_o_comprimento_com_ou_sem_a_chave(
        tmp_path, monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    ex = dx.extract_dxf(_arquivo(tmp_path, alturas=(), outros=(("ELEVAÇÃO 1", 0.5),)))
    assert _metros(ex) == 0.0, valor
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "vista" and "altura_no_titulo" not in d, (valor, d)
    import main
    linha = main._leitura_por_folha_resumo(ex)
    assert "altura_no_titulo" not in linha and "vista_titulos=[ELEVAÇÃO 1]" in linha, (valor, linha)


@pytest.mark.parametrize("valor", ["0", "1"])
def test_CONTROLE_a_planta_sem_etiqueta_nao_muda_e_o_log_nao_ganha_nada(
        tmp_path, monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    ex = dx.extract_dxf(_arquivo(tmp_path, alturas=(), outros=(("PLANTA BAIXA", 0.5),)))
    assert _metros(ex) == 36.0, valor
    import main
    linha = main._leitura_por_folha_resumo(ex)
    assert "altura_no_titulo" not in linha and "vista_titulos" not in linha, (valor, linha)


def test_a_chave_nasce_desligada_e_e_avaliavel():
    import main
    with open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8") as f:
        src = f.read()
    assert src.count('os.environ.get("%s", "0") == "1"' % CHAVE) == 1
    assert CHAVE in main._CHAVES_AVALIAVEIS
    # o parâmetro nasce desligado na assinatura, e é o ÚLTIMO (quem chama por posição não muda)
    params = inspect.signature(dx.mapa_de_folhas).parameters
    assert params["altura_de_instalacao_nao_e_titulo"].default is False
    assert list(params)[-1] == "altura_de_instalacao_nao_e_titulo"
