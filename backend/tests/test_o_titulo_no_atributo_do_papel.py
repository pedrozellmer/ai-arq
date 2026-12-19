# -*- coding: utf-8 -*-
"""O nome do desenho no atributo de bloco do PAPEL diz que a janela é corte.

🩸 18/12/2026 — um edifício exportado do ArchiCAD: as pranchas de corte e de
elevação passaram como planta e 14 linhas saíram MEDIDAS somando o traço do
desenho em vista. O título de cada desenho existia, mas num lugar que o motor
não lia: no papel, num bloco com o atributo de tag `AC_DrawingName`, ancorado
logo abaixo da janela (alinhado à direita, na borda direita dela). Sem título,
a janela do corte ficava com o nome do andar escrito no desenho → 'planta'.

🔑 Só o nome que diz que o desenho NÃO é planta ('vista' ou 'fora') muda a
janela. O nome que diz 'planta' só vai pro registro. Nasce DESLIGADA
(TITULO_NO_ATRIBUTO_DO_PAPEL): em 0 só anota.

O que NÃO pode mudar: a janela sem nome embaixo, o atributo de outro tag, o
nome longe da janela, a planta com marca de corte, a janela que já era vista.
"""
import os
import sys

import ezdxf
import pytest
from ezdxf.enums import TextEntityAlignment

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import titulos_no_atributo_do_papel  # noqa: E402
from engine_rules import parece_titulo_de_desenho, tipo_do_desenho  # noqa: E402
from test_a_leitura_por_folha import _viewport  # noqa: E402

CHAVE = "TITULO_NO_ATRIBUTO_DO_PAPEL"
TAG = "AC_DrawingName"
#: a janela dos testes NO PAPEL (o `_viewport` centra em (200, 150), 10 un/m)
JANELA = (100.0, 75.0, 300.0, 225.0)
#: onde o nome foi medido: âncora na borda direita, 0,75 altura de letra abaixo
ANCORA = (300.0, 72.0)
ALTURA = 4.0


# ── a régua ──────────────────────────────────────────────────────────────────
def _nome(texto="CORTE B", x=ANCORA[0], y=ANCORA[1], alt=ALTURA):
    return (texto, x, y, alt)


def test_o_nome_ancorado_logo_abaixo_da_janela_e_dela():
    assert titulos_no_atributo_do_papel([JANELA], [_nome()]) == {0: "CORTE B"}


@pytest.mark.parametrize("x", [100.0, 150.0, 200.0, 300.0, 96.5, 303.5])
def test_em_qualquer_ponto_da_largura_da_janela(x):
    # alinhado à direita (medido), à esquerda ou centrado: a âncora cai na largura
    assert titulos_no_atributo_do_papel([JANELA], [_nome(x=x)]) == {0: "CORTE B"}, x


@pytest.mark.parametrize("x", [90.0, 310.0, 20.0, 500.0])
def test_CONTROLE_fora_da_largura_nao_e_dela(x):
    assert titulos_no_atributo_do_papel([JANELA], [_nome(x=x)]) == {}, x


@pytest.mark.parametrize("y", [74.0, 72.0, 70.0, 60.0, 59.5, 75.0, 76.5])
def test_a_faixa_logo_abaixo_da_borda(y):
    # de 4 alturas de letra abaixo da borda (75) até meia altura dentro da janela
    assert titulos_no_atributo_do_papel([JANELA], [_nome(y=y)]) == {0: "CORTE B"}, y


@pytest.mark.parametrize("y", [58.0, 40.0, 78.0, 150.0, 225.0, 228.0])
def test_CONTROLE_longe_dentro_ou_em_cima_da_janela_nao_vale(y):
    # 228 = logo ACIMA do topo: o nome em cima da janela não foi medido, não vale
    assert titulos_no_atributo_do_papel([JANELA], [_nome(y=y)]) == {}, y


def test_a_faixa_mede_em_alturas_da_letra_do_nome():
    # 🧪 a MESMA distância (9 abaixo): cabe com letra 4, não cabe com letra 2
    assert titulos_no_atributo_do_papel([JANELA], [_nome(y=66.0, alt=4.0)]) == {0: "CORTE B"}
    assert titulos_no_atributo_do_papel([JANELA], [_nome(y=66.0, alt=2.0)]) == {}


def test_letra_sem_altura_usa_um_centesimo_da_janela():
    # janela de 150 de altura → letra 1,5 → faixa de 6 abaixo
    assert titulos_no_atributo_do_papel([JANELA], [_nome(y=70.0, alt=0)]) == {0: "CORTE B"}
    assert titulos_no_atributo_do_papel([JANELA], [_nome(y=68.0, alt=0)]) == {}


def test_duas_janelas_lado_a_lado_cada_uma_com_o_seu_nome():
    outra = (320.0, 75.0, 420.0, 225.0)
    nomes = [_nome("CORTE B"), _nome("ELEVAÇÃO 4", x=420.0)]
    assert titulos_no_atributo_do_papel([JANELA, outra], nomes) == {0: "CORTE B", 1: "ELEVAÇÃO 4"}


def test_janelas_empilhadas_o_nome_do_vao_e_da_de_cima():
    # o corte partido em duas janelas (medido): a de baixo tem o nome embaixo,
    # a de cima (a continuação) não tem nome nenhum
    de_cima = (100.0, 228.0, 300.0, 380.0)
    assert titulos_no_atributo_do_papel([JANELA, de_cima], [_nome()]) == {0: "CORTE B"}
    # e o nome escrito no vão entre as duas é da de CIMA (está abaixo dela)
    assert titulos_no_atributo_do_papel([JANELA, de_cima], [_nome(y=226.0)]) == {1: "CORTE B"}


def test_cada_nome_serve_a_uma_janela_so_a_de_borda_mais_proxima():
    # a janela pequena encostada no pé da grande: o nome fica com a mais próxima
    pequena = (250.0, 76.0, 300.0, 120.0)
    assert titulos_no_atributo_do_papel([JANELA, pequena], [_nome(y=74.0)]) == {0: "CORTE B"}
    assert titulos_no_atributo_do_papel([JANELA, pequena], [_nome(y=75.6)]) == {1: "CORTE B"}
    # 🧪 empate de distância: fica com a mais estreita
    gemea = (250.0, 75.0, 300.0, 120.0)
    assert titulos_no_atributo_do_papel([JANELA, gemea], [_nome()]) == {1: "CORTE B"}


def test_dois_nomes_sob_a_mesma_janela_vale_o_mais_proximo():
    nomes = [_nome("LEGENDA", y=64.0), _nome("CORTE B", y=72.0)]
    assert titulos_no_atributo_do_papel([JANELA], nomes) == {0: "CORTE B"}


def test_CONTROLE_dois_nomes_diferentes_a_mesma_distancia_nao_decidem():
    nomes = [_nome("CORTE B", x=300.0), _nome("PLANTA CHAVE", x=120.0)]
    assert titulos_no_atributo_do_papel([JANELA], nomes) == {}
    # 🧪 o MESMO nome repetido decide
    assert titulos_no_atributo_do_papel([JANELA], [_nome(x=300.0), _nome(x=120.0)]) == {0: "CORTE B"}


@pytest.mark.parametrize("texto", ["1:50", "ESC. 1:100", "ESCALA 1/25", "7", "", "   ", "X" * 91])
def test_CONTROLE_escala_numero_vazio_e_texto_comprido_nao_sao_nome(texto):
    assert titulos_no_atributo_do_papel([JANELA], [_nome(texto)]) == {}, texto


def test_o_nome_sai_com_os_espacos_juntos():
    assert titulos_no_atributo_do_papel([JANELA], [_nome("  CORTE    B ")]) == {0: "CORTE B"}


@pytest.mark.parametrize("janelas, nomes", [
    (None, None), ([], []), ([None], [_nome()]), ([JANELA], None), ([JANELA], [None]),
    ([JANELA], [("CORTE B", "x", 72.0, 4.0)]), ([(300.0, 75.0, 100.0, 225.0)], [_nome()]),
    ([(100.0, 225.0, 300.0, 75.0)], [_nome()])])
def test_entrada_torta_nao_quebra(janelas, nomes):
    assert titulos_no_atributo_do_papel(janelas, nomes) == {}


def test_o_tag_e_o_do_nome_do_desenho_e_so_ele():
    for tag in ("AC_DrawingName", "ac_drawingname", "AC_DRAWINGNAME"):
        assert dx._RE_TAG_NOME_DO_DESENHO.match(tag), tag
    for tag in ("AC_DrawingName2", "XAC_DrawingName", "AC_DrawingScale", "gs_drawing_scale_prefix",
                "TITULO", "TITLE", "NOME", ""):
        assert not dx._RE_TAG_NOME_DO_DESENHO.match(tag), tag


# ── na janela ────────────────────────────────────────────────────────────────
_AMBIENTES = ("HALL", "TERRAÇO", "SALA TÉCNICA", "COPA", "DEPÓSITO")


def _doc(nome="CORTE B", tag=TAG, no_modelo="TÉRREO", ancora=ANCORA, alinhado=True,
         insercao=(20.0, 68.0), ambientes=(), texto_no_papel=""):
    """Uma folha com UMA janela (0..20 × 0..15 no modelo; `JANELA` no papel): o
    desenho com duas linhas de 18 m e, escrito nele com a letra maior, o nome
    de um andar. O nome do desenho é um bloco no PAPEL com um atributo.
    `alinhado`: o atributo é alinhado pelo topo-direita em `ancora` e o ponto
    de inserção (o canto calculado da letra) fica em `insercao`, FORA da
    largura da janela — como no arquivo real, só a âncora diz de quem ele é.
    """
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    if no_modelo:
        msp.add_text(no_modelo, dxfattribs={"height": 0.5, "insert": (2, 7)})
    for i, t in enumerate(ambientes):
        msp.add_text(t, dxfattribs={"height": 0.25, "insert": (1 + 3.5 * i, 4)})
    msp.add_line((1, 13), (19, 13), dxfattribs={"layer": "PAREDE"})
    msp.add_line((1, 1), (19, 1), dxfattribs={"layer": "PAREDE"})
    lay = doc.layouts.new("F1")
    _viewport(lay, (0, 0, 20, 15))
    if nome:
        bloco = doc.blocks.new("NOME_DO_DESENHO")
        bloco.add_attdef(tag, (0, 0), dxfattribs={"height": ALTURA})
        ref = lay.add_blockref("NOME_DO_DESENHO", insercao)
        at = ref.add_attrib(tag, nome, insercao, dxfattribs={"height": ALTURA})
        if alinhado:
            at.set_placement(ancora, align=TextEntityAlignment.TOP_RIGHT)
            at.dxf.insert = insercao
    if texto_no_papel:
        lay.add_text(texto_no_papel, dxfattribs={"height": 5, "insert": (105, 65)})
    return doc


def _folha(liga, **kw):
    (f,) = dx.mapa_de_folhas(_doc(**kw), False, False, liga)["folhas"]
    return f


def test_CONTROLE_o_cenario_e_o_medido_a_janela_do_corte_sai_planta_pelo_andar():
    assert parece_titulo_de_desenho("TÉRREO") and tipo_do_desenho("TÉRREO") == "planta"
    assert tipo_do_desenho("CORTE B") == "vista" and tipo_do_desenho("ELEVAÇÃO 4") == "vista"
    f = _folha(False, nome="")
    assert f["tipo"] == "planta" and f["titulo"] == "TÉRREO", f
    assert tuple(round(v, 1) for v in f["papel"]) == JANELA, f["papel"]
    assert "atributo_do_papel" not in f


def test_chave_em_0_a_janela_segue_planta_e_so_anota():
    f = _folha(False)
    assert f["tipo"] == "planta" and f["titulo"] == "TÉRREO", f
    assert f["atributo_do_papel"] == "liga=0 vista CORTE B", f
    assert not f.get("atributo_aplicado") and not f.get("titulo_no_papel"), f
    # o padrão do parâmetro é DESLIGADO
    (g,) = dx.mapa_de_folhas(_doc())["folhas"]
    assert g["tipo"] == "planta" and g["atributo_do_papel"] == "liga=0 vista CORTE B", g


def test_chave_em_1_o_nome_do_papel_vence_o_andar_escrito_no_desenho():
    f = _folha(True)
    assert f["tipo"] == "vista" and f["titulo"] == "CORTE B", f
    assert f["atributo_do_papel"] == "liga=1 vista CORTE B", f
    assert f.get("atributo_aplicado") and f.get("titulo_no_papel"), f
    assert f["papel_venceu_modelo"] == "TÉRREO", f
    assert (f["andares"], f["como"]) == (1, ""), f


def test_chave_em_1_a_janela_sem_titulo_nenhum_tambem_vira_vista():
    f = _folha(True, no_modelo="")
    assert f["tipo"] == "vista" and f["titulo"] == "CORTE B" and f.get("atributo_aplicado"), f
    assert "papel_venceu_modelo" not in f, f
    # 🧪 CONTROLE: com a chave em 0 a mesma janela fica sem tipo
    g = _folha(False, no_modelo="")
    assert g["tipo"] == "" and g["atributo_do_papel"] == "liga=0 vista CORTE B", g


@pytest.mark.parametrize("nome", ["DETALHE DA ESCADA", "ESQUEMA VERTICAL"])
def test_chave_em_1_o_nome_que_diz_fora_tira_a_janela_da_soma(nome):
    assert tipo_do_desenho(nome) == "fora"
    f = _folha(True, nome=nome)
    assert f["tipo"] == "fora" and f["titulo"] == nome and f.get("atributo_aplicado"), f
    assert f["atributo_do_papel"] == "liga=1 fora " + nome, f
    # 🧪 CONTROLE: em 0 segue planta
    assert _folha(False, nome=nome)["tipo"] == "planta"


def test_CONTROLE_o_nome_que_diz_planta_so_vai_pro_registro():
    nome = "PLANTA BAIXA 2º AO 5º PAVIMENTO"
    assert tipo_do_desenho(nome) == "planta"
    for liga in (False, True):
        f = _folha(liga, nome=nome)
        # a janela segue com o título e a conta de andares que tinha: 1
        assert f["tipo"] == "planta" and f["titulo"] == "TÉRREO" and f["andares"] == 1, (liga, f)
        assert f["atributo_do_papel"] == "liga=%d planta %s" % (liga, nome), (liga, f)
        assert not f.get("atributo_aplicado"), (liga, f)


def test_CONTROLE_o_nome_que_diz_planta_nao_da_tipo_nem_andares_a_janela_sem_titulo():
    # 🧬 mutante vivo em 18/12: com o nome 'planta' aplicando, a janela que hoje
    # conta UMA vez passaria a valer por quatro andares. Isso não foi medido.
    nome = "PLANTA BAIXA 2º AO 5º PAVIMENTO"
    for liga in (False, True):
        f = _folha(liga, nome=nome, no_modelo="")
        assert f["tipo"] == "" and f["titulo"] == "" and f["andares"] == 1, (liga, f)
        assert f["atributo_do_papel"] == "liga=%d planta %s" % (liga, nome), (liga, f)
        assert not f.get("atributo_aplicado") and not f.get("titulo_no_papel"), (liga, f)


def test_CONTROLE_o_nome_que_nao_diz_tipo_so_vai_pro_registro():
    assert tipo_do_desenho("LEGENDA") == ""
    for liga in (False, True):
        f = _folha(liga, nome="LEGENDA")
        assert f["tipo"] == "planta" and not f.get("atributo_aplicado"), (liga, f)
        assert f["atributo_do_papel"] == "liga=%d - LEGENDA" % liga, (liga, f)


@pytest.mark.parametrize("tag", ["TITULO", "AC_DrawingScale", "gs_drawing_scale_prefix", "NOME"])
def test_CONTROLE_atributo_de_outro_tag_no_papel_nao_e_nome_do_desenho(tag):
    for liga in (False, True):
        f = _folha(liga, tag=tag)
        assert f["tipo"] == "planta" and "atributo_do_papel" not in f, (liga, tag, f)


def test_vale_a_ancora_do_alinhamento_nao_o_ponto_de_insercao():
    # o cenário padrão já tem a inserção FORA da largura (x=20) e a âncora na
    # borda direita: só a âncora casa
    assert _folha(True)["tipo"] == "vista"
    # 🧪 CONTROLE: sem alinhamento, o que vale é a inserção — fora da largura, não casa
    f = _folha(True, alinhado=False)
    assert f["tipo"] == "planta" and "atributo_do_papel" not in f, f
    # 🧪 e sem alinhamento com a inserção sob a janela, casa
    g = _folha(True, alinhado=False, insercao=(110.0, 70.0))
    assert g["tipo"] == "vista" and g.get("atributo_aplicado"), g


@pytest.mark.parametrize("ancora", [(300.0, 40.0), (340.0, 72.0), (300.0, 229.0)])
def test_CONTROLE_o_nome_longe_ao_lado_ou_em_cima_da_janela_nao_muda_nada(ancora):
    for liga in (False, True):
        f = _folha(liga, ancora=ancora)
        assert f["tipo"] == "planta" and "atributo_do_papel" not in f, (liga, ancora, f)


def test_CONTROLE_a_janela_que_ja_era_vista_fica_com_o_titulo_que_tinha():
    for liga in (False, True):
        f = _folha(liga, no_modelo="CORTE LONGITUDINAL")
        assert f["tipo"] == "vista" and f["titulo"] == "CORTE LONGITUDINAL", (liga, f)
        assert not f.get("atributo_aplicado"), (liga, f)
        assert f["atributo_do_papel"] == "liga=%d vista CORTE B" % liga, (liga, f)


def test_CONTROLE_a_planta_com_marca_de_corte_fica_sem_titulo_de_proposito():
    # a marca "CORTE AA" sobre a planta com 5 ambientes: é a planta, e nem o
    # papel diz qual. O nome do atributo também não a transforma em corte.
    for liga in (False, True):
        f = _folha(liga, no_modelo="CORTE AA", ambientes=_AMBIENTES)
        assert f.get("sem_titulo_de_proposito") and f["tipo"] == "", (liga, f)
        assert not f.get("atributo_aplicado"), (liga, f)
        assert f["atributo_do_papel"] == "liga=%d vista CORTE B" % liga, (liga, f)


def test_o_texto_do_papel_e_o_atributo_juntos():
    # o texto do papel já dizia corte: nada a vencer, a janela segue com ele
    f = _folha(True, no_modelo="", texto_no_papel="CORTE LONGITUDINAL")
    assert f["tipo"] == "vista" and f["titulo"] == "CORTE LONGITUDINAL", f
    assert not f.get("atributo_aplicado"), f
    # o texto do papel dizia planta e o nome do desenho diz corte: vence o nome
    g = _folha(True, no_modelo="", texto_no_papel="PLANTA BAIXA TÉRREO")
    assert g["tipo"] == "vista" and g["titulo"] == "CORTE B" and g.get("atributo_aplicado"), g
    # 🧪 CONTROLE: em 0 a mesma folha segue planta, pelo texto do papel
    h = _folha(False, no_modelo="", texto_no_papel="PLANTA BAIXA TÉRREO")
    assert h["tipo"] == "planta" and not h.get("atributo_aplicado"), h


def test_a_folha_diz_quantos_nomes_tem_e_quantos_casaram():
    assert dx.mapa_de_folhas(_doc())["atributos_do_papel"] == {"n": 1, "casados": 1}
    assert dx.mapa_de_folhas(_doc(ancora=(300.0, 40.0)))["atributos_do_papel"] == {"n": 1, "casados": 0}
    assert "atributos_do_papel" not in dx.mapa_de_folhas(_doc(nome=""))
    assert "atributos_do_papel" not in dx.mapa_de_folhas(_doc(tag="TITULO"))


def test_duas_janelas_na_folha_so_a_que_tem_nome_muda():
    doc = _doc()
    msp, lay = doc.modelspace(), doc.layouts.get("F1")
    # a continuação do corte: outra janela, em cima, com outro nome de andar e SEM nome embaixo
    msp.add_text("COBERTURA", dxfattribs={"height": 0.5, "insert": (2, 37)})
    msp.add_line((1, 43), (19, 43), dxfattribs={"layer": "PAREDE"})
    _viewport(lay, (0, 30, 20, 45), centro_papel=(200, 310))
    folhas = dx.mapa_de_folhas(doc, False, False, True)["folhas"]
    por_titulo = {f["titulo"]: f for f in folhas}
    assert set(por_titulo) == {"CORTE B", "COBERTURA"}, folhas
    assert por_titulo["CORTE B"]["tipo"] == "vista" and por_titulo["CORTE B"].get("atributo_aplicado")
    # 🪤 limite conhecido (medido no arquivo real): a continuação segue planta
    assert por_titulo["COBERTURA"]["tipo"] == "planta"
    assert "atributo_do_papel" not in por_titulo["COBERTURA"]


def test_o_nome_de_uma_folha_nao_vale_pra_janela_de_outra():
    doc = _doc()
    msp = doc.modelspace()
    msp.add_text("COBERTURA", dxfattribs={"height": 0.5, "insert": (2, 37)})
    msp.add_line((1, 43), (19, 43), dxfattribs={"layer": "PAREDE"})
    # outra folha, com a janela NA MESMA posição do papel, e sem nome nenhum
    _viewport(doc.layouts.new("F2"), (0, 30, 20, 45))
    mapa = dx.mapa_de_folhas(doc, False, False, True)
    por_folha = {f["folha"]: f for f in mapa["folhas"]}
    assert por_folha["F1"]["tipo"] == "vista" and por_folha["F1"].get("atributo_aplicado"), por_folha
    assert por_folha["F2"]["tipo"] == "planta" and "atributo_do_papel" not in por_folha["F2"], por_folha
    assert mapa["atributos_do_papel"] == {"n": 1, "casados": 1}


# ── no extrator inteiro ──────────────────────────────────────────────────────
def _arquivo(tmp_path, **kw):
    caminho = os.path.join(str(tmp_path), "prancha.dxf")
    _doc(**kw).saveas(caminho)
    return caminho


def _metros(ex):
    return round(sum(float(w.length) for w in ex.walls), 1)


def test_chave_em_0_o_corte_fica_na_conta_como_hoje_e_o_log_diz(tmp_path, monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert _metros(ex) == 36.0, [(w.layer, w.length) for w in ex.walls]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "planta" and d["atributo"] == "liga=0 vista CORTE B", d
    assert ex.folhas["atributos_do_papel"] == {"n": 1, "casados": 1}
    import main
    linha = main._leitura_por_folha_resumo(ex)
    # o tipo que a janela teve vai na frente: "planta:" é o alcance da chave
    assert "atributo_do_papel=1/1[planta:liga=0 vista CORTE B]" in linha, linha
    # o registro não vai pro prompt
    p = ex.to_structured_prompt()
    assert "liga=0" not in p and TAG not in p


def test_chave_em_1_o_comprimento_do_corte_sai_da_conta(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert ex.folhas.get("aplicada"), ex.folhas
    assert _metros(ex) == 0.0, [(w.layer, w.length) for w in ex.walls]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "vista" and d["titulo"] == "CORTE B", d
    assert d["atributo"] == "liga=1 vista CORTE B", d
    import main
    assert "atributo_do_papel=1/1[vista:liga=1 vista CORTE B]" in main._leitura_por_folha_resumo(ex)


@pytest.mark.parametrize("valor", ["0", "1"])
def test_CONTROLE_sem_nome_no_papel_a_chave_nao_muda_nada_nem_aparece_no_log(tmp_path, monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    ex = dx.extract_dxf(_arquivo(tmp_path, nome=""))
    assert _metros(ex) == 36.0, valor
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "planta" and "atributo" not in d, (valor, d)
    assert "atributos_do_papel" not in ex.folhas
    import main
    assert "atributo_do_papel" not in main._leitura_por_folha_resumo(ex), valor


@pytest.mark.parametrize("valor", ["0", "1"])
def test_CONTROLE_o_nome_que_diz_planta_nao_muda_a_medida_e_o_log_conta(tmp_path, monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    ex = dx.extract_dxf(_arquivo(tmp_path, nome="PLANTA BAIXA TÉRREO"))
    assert _metros(ex) == 36.0, valor
    import main
    assert ("atributo_do_papel=1/1[planta:liga=%s planta PLANTA BAIXA TÉRREO]" % valor
            in main._leitura_por_folha_resumo(ex)), valor


def test_o_nome_que_nao_casou_com_janela_aparece_so_na_contagem(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path, ancora=(300.0, 40.0)))
    assert _metros(ex) == 36.0
    import main
    assert "atributo_do_papel=0/1[]" in main._leitura_por_folha_resumo(ex)


def test_a_chave_nasce_desligada_e_e_avaliavel():
    import main
    with open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8") as f:
        src = f.read()
    assert src.count('os.environ.get("%s", "0") == "1"' % CHAVE) == 1
    assert CHAVE in main._CHAVES_AVALIAVEIS
    # o parâmetro nasce desligado na assinatura
    import inspect
    assert inspect.signature(dx.mapa_de_folhas).parameters["titulo_no_atributo_do_papel"].default is False
