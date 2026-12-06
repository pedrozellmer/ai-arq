# -*- coding: utf-8 -*-
"""Censo de códigos × quadro/legenda, casado pela posição do texto (06/12/2026).

🩸 Num projeto de cliente o quadro de esquadrias era uma legenda no modelo: a
planilha saiu com a dimensão da linha VIZINHA em 4 códigos e o aviso disse que
o quadro "não veio". Quem casava o código com a linha era a IA, por textos soltos.

🔑 Código em COLUNA (≥ 3 distintos, um embaixo do outro) é linha de quadro; o
que está na MESMA linha é a linha dele; código fora de coluna é etiqueta.
📏 A régua vem de desenho real: passo de 3,0 a 5,7 alturas, célula de −0,6 a
+0,8 da linha do código, 2ª coluna de códigos no mesmo quadro.

🔑 Chave CENSO_DE_CODIGOS, nasce em 0: sem ela o prompt e os metadados são os
de hoje e só o log `motor:censo-de-codigos` conta o alcance.

🪤 Nomes, códigos e layers FICTÍCIOS (repositório público, regra nº6).
"""
import os
import sys

import ezdxf

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402

T = dx.TextAnnotation
TITULO = "CENSO DE CÓDIGOS × QUADRO/LEGENDA"
H = 0.2          # altura do texto
PASSO = 4 * H    # entre linhas do quadro (medido: 3,0 a 5,7 alturas)


def _t(texto, x, y, h=H, rot=0.0, layer="ARQ-TXT", **kw):
    t = T(layer, texto, (x, y), h, rot)
    for k, v in kw.items():
        setattr(t, k, v)
    return t


def _quadro(x0=100.0, y0=50.0, linhas=None, passo=PASSO):
    """Uma legenda: o código na coluna, a descrição e a dimensão na mesma linha."""
    linhas = linhas or [("J1", "JANELA DE CORRER", "100x120"), ("J2", "JANELA MAXIM-AR", "60x60"),
                        ("J3", "JANELA BASCULANTE", "80x40"), ("J4", "JANELA FIXA", "150x50")]
    ts = []
    for n, cel in enumerate(linhas):
        y = y0 - n * passo
        ts.append(_t(cel[0], x0, y))
        for k, c in enumerate(cel[1:]):
            ts.append(_t(c, x0 + 3 + 6 * k, y))
    return ts


def _planta(pares, x0=0.0):
    """As etiquetas espalhadas pela planta (longe do quadro e umas das outras)."""
    ts, n = [], 0
    for cod, vezes in pares:
        for _ in range(vezes):
            ts.append(_t(cod, x0 + 7.3 * n, 3.1 * (n % 5)))
            n += 1
    return ts


def _por_cod(censo):
    return {l["cod"]: l for l in censo["linhas"]}


# ── a régua da coluna ────────────────────────────────────────────────────────

def test_cada_codigo_leva_a_linha_dele_e_nao_a_da_vizinha():
    """O defeito que motivou: a dimensão de J2 na linha de J1."""
    c = dx.censo_de_codigos(_quadro() + _planta([("J1", 3), ("J2", 1), ("J4", 2)]))
    q = _por_cod(c)
    assert q["J1"]["celulas"] == ["JANELA DE CORRER", "100x120"]
    assert q["J2"]["celulas"] == ["JANELA MAXIM-AR", "60x60"]
    assert q["J3"]["celulas"] == ["JANELA BASCULANTE", "80x40"]
    assert q["J4"]["celulas"] == ["JANELA FIXA", "150x50"]
    assert [l["cod"] for l in c["linhas"]] == ["J1", "J2", "J3", "J4"]      # de cima pra baixo


def test_a_etiqueta_da_planta_e_contada_fora_do_quadro():
    c = dx.censo_de_codigos(_quadro() + _planta([("J1", 3), ("J2", 1), ("J4", 2)]))
    q = _por_cod(c)
    assert q["J1"]["planta"] == [("J1", 3)]      # a célula do quadro NÃO entra na conta
    assert q["J2"]["planta"] == [("J2", 1)]
    assert q["J3"]["planta"] == []               # não vista: lista vazia, nunca zero inventado
    assert c["resumo"]["colunas"] == 1 and c["resumo"]["linhas"] == 4
    assert c["resumo"]["com_etiqueta"] == 3 and c["resumo"]["na_planta"] == 6


def test_CONTROLE_dois_codigos_alinhados_nao_sao_quadro():
    c = dx.censo_de_codigos(_quadro(linhas=[("J1", "JANELA", "100x120"), ("J2", "JANELA", "60x60")]))
    assert c["linhas"] == [] and c["resumo"]["colunas"] == 0
    assert dx._linhas_do_censo(c) == []


def test_CONTROLE_o_mesmo_codigo_tres_vezes_alinhado_nao_e_quadro():
    """Três portas iguais numa parede: uma coluna de UM código só."""
    c = dx.censo_de_codigos([_t("P1", 10, 5), _t("P1", 10, 5 - PASSO), _t("P1", 10, 5 - 2 * PASSO)])
    assert c["linhas"] == [] and c["resumo"]["na_planta"] == 3


def test_CONTROLE_codigos_alinhados_longe_um_do_outro_nao_sao_quadro():
    """Pilares numa malha: alinhados em x, a metros um do outro."""
    c = dx.censo_de_codigos([_t("P%d" % n, 10, 40 - 20 * H * n) for n in range(1, 6)])
    assert c["linhas"] == [] and c["resumo"]["na_planta"] == 5


def test_o_passo_medido_de_quase_seis_alturas_ainda_e_quadro():
    c = dx.censo_de_codigos(_quadro(passo=5.7 * H))
    assert c["resumo"]["colunas"] == 1 and c["resumo"]["linhas"] == 4


def test_etiqueta_girada_nao_forma_coluna_e_conta_na_planta():
    """Junto de parede vertical a etiqueta vem a 90°: alinhada, mas não é quadro."""
    ts = [_t("J%d" % n, 30, 20 - PASSO * n, rot=90.0) for n in range(1, 5)]
    c = dx.censo_de_codigos(ts)
    assert c["linhas"] == [] and c["resumo"]["na_planta"] == 4


def test_coluna_fora_de_alinhamento_nao_e_quadro():
    ts = [_t("J1", 10, 5), _t("J2", 10 + 0.6 * H, 5 - PASSO), _t("J3", 10 + 1.2 * H, 5 - 2 * PASSO)]
    # cada um a mais de meia altura do anterior: três "colunas" de um código
    assert dx.censo_de_codigos(ts)["linhas"] == []


# ── a régua da linha ─────────────────────────────────────────────────────────

def test_a_celula_um_pouco_acima_ou_abaixo_ainda_e_da_linha():
    """Medido: a célula fica de 0,6 abaixo a 0,8 acima da linha do código."""
    ts = _quadro(linhas=[("J1",), ("J2", "B1", "B2"), ("J3",)])
    ts += [_t("ACIMA", 103, 50 + 0.8 * H), _t("ABAIXO", 109, 50 - 0.6 * H)]
    assert _por_cod(dx.censo_de_codigos(ts))["J1"]["celulas"] == ["ACIMA", "ABAIXO"]


def test_o_texto_a_quase_duas_alturas_nao_entra_em_linha_nenhuma():
    ts = _quadro(linhas=[("J1",), ("J2", "B"), ("J3", "C")]) + [_t("LONGE", 103, 50 - 1.7 * H)]
    q = _por_cod(dx.censo_de_codigos(ts))
    assert q["J1"]["celulas"] == [] and q["J2"]["celulas"] == ["B"]


def test_em_quadro_apertado_a_folga_nao_invade_a_linha_vizinha():
    """Passo de 1,6 altura: o texto 0,9 abaixo de J1 está mais perto de J2 e é de J2."""
    passo = 1.6 * H
    ts = _quadro(linhas=[("J1",), ("J2",), ("J3", "C")], passo=passo)
    ts.append(_t("É DA DE BAIXO", 103, 50 - 0.9 * H))
    q = _por_cod(dx.censo_de_codigos(ts))
    assert q["J1"]["celulas"] == []
    assert q["J2"]["celulas"] == ["É DA DE BAIXO"]


def test_texto_a_esquerda_do_codigo_e_texto_longe_demais_ficam_de_fora():
    ts = _quadro(linhas=[("J1",), ("J2",), ("J3",)])
    ts += [_t("ANTES", 97, 50), _t("LONGE", 100 + 130 * H, 50), _t("PERTO", 100 + 110 * H, 50)]
    ts += [_t("B0", 97, 50 - PASSO), _t("B1", 100 + 130 * H, 50 - PASSO), _t("B2", 100 + 110 * H, 50 - PASSO)]
    assert _por_cod(dx.censo_de_codigos(ts))["J1"]["celulas"] == ["PERTO"]


def test_a_etiqueta_da_planta_que_calha_na_linha_do_quadro_nao_vira_celula():
    """Na linha de J1, sem célula de outra linha naquele x: é etiqueta, e conta na planta."""
    ts = _quadro() + [_t("J2", 115, 50), _t("COZINHA", 118, 50 - PASSO)]
    q = _por_cod(dx.censo_de_codigos(ts))
    assert q["J1"]["celulas"] == ["JANELA DE CORRER", "100x120"]
    assert q["J2"]["celulas"] == ["JANELA MAXIM-AR", "60x60"]
    assert q["J2"]["planta"] == [("J2", 1)]


def test_CONTROLE_o_que_se_alinha_com_outra_linha_e_celula():
    ts = _quadro() + [_t("VIDRO 6 mm", 115, 50), _t("VIDRO 8 mm", 115 + 1.8 * H, 50 - PASSO)]
    q = _por_cod(dx.censo_de_codigos(ts))
    assert q["J1"]["celulas"] == ["JANELA DE CORRER", "100x120", "VIDRO 6 mm"]
    assert q["J2"]["celulas"] == ["JANELA MAXIM-AR", "60x60", "VIDRO 8 mm"]


def test_a_linha_com_celula_vazia_nao_perde_o_resto():
    """Medido num quadro real: a linha sem as duas primeiras células (buraco de 30 alturas)."""
    ts = _quadro(linhas=[("J1", "JANELA", "100x120"), ("J2", "JANELA", "60x60"), ("J3",)])
    ts.append(_t("VER DETALHE", 100 + 3 + 6, 50 - 2 * PASSO))        # só a célula da 2ª coluna
    assert _por_cod(dx.censo_de_codigos(ts))["J3"]["celulas"] == ["VER DETALHE"]


def test_a_linha_guarda_no_maximo_cinco_celulas_cortadas_em_sessenta_letras():
    ts = _quadro(linhas=[("J1",), ("J2",), ("J3",)])
    ts += [_t("C%d %s" % (k, "x" * 80), 102 + 2 * k, 50) for k in range(7)]
    ts += [_t("D%d" % k, 102 + 2 * k, 50 - PASSO) for k in range(7)]
    cel = _por_cod(dx.censo_de_codigos(ts))["J1"]["celulas"]
    assert len(cel) == 5 and all(len(x) == 60 for x in cel)


# ── a segunda coluna de códigos e o quadro ao lado ───────────────────────────

def test_a_segunda_coluna_de_codigos_do_mesmo_quadro_entra_na_linha():
    """Número | modelo | descrição: a etiqueta da planta traz o MODELO."""
    ts = _quadro(linhas=[("LX 01", "R4", "PLAFON"), ("LX 02", "A3", "SPOT"), ("LX 03", "D8", "PENDENTE")])
    ts += _planta([("A3", 3), ("R4", 1)])
    c = dx.censo_de_codigos(ts)
    q = _por_cod(c)
    assert [l["cod"] for l in c["linhas"]] == ["LX 01", "LX 02", "LX 03"]   # a 2ª coluna não lidera
    assert q["LX 02"]["celulas"] == ["A3", "SPOT"] and q["LX 02"]["planta"] == [("A3", 3)]
    assert q["LX 01"]["planta"] == [("R4", 1)] and q["LX 03"]["planta"] == []
    assert c["so_planta"] == []


def test_o_quadro_ao_lado_e_outro_quadro():
    """Coluna de códigos DEPOIS de texto: a linha para ali e o outro quadro lidera as dele."""
    esq = _quadro(x0=100)
    dir_ = _quadro(x0=100 + 60 * H, linhas=[("P1", "PORTA DE ABRIR", "80x210"), ("P2", "PORTA DE CORRER", "90x210"),
                                             ("P3", "PORTA CAMARÃO", "70x210"), ("P4", "PORTÃO", "300x220")])
    c = dx.censo_de_codigos(esq + dir_)
    q = _por_cod(c)
    assert c["resumo"]["colunas"] == 2 and len(c["linhas"]) == 8
    assert q["J1"]["celulas"] == ["JANELA DE CORRER", "100x120"]
    assert q["P1"]["celulas"] == ["PORTA DE ABRIR", "80x210"]


# ── o código na frente do texto ──────────────────────────────────────────────

def test_codigo_e_descricao_no_mesmo_texto_empilhados():
    ts = [_t("J1 = 100x120", 10, 5), _t("J2 = 60x60", 10, 5 - PASSO), _t("J3 - JANELA FIXA", 10, 5 - 2 * PASSO)]
    ts += _planta([("J2", 2)])
    q = _por_cod(dx.censo_de_codigos(ts))
    assert q["J1"]["celulas"] == ["100x120"] and q["J3"]["celulas"] == ["JANELA FIXA"]
    assert q["J2"]["planta"] == [("J2", 2)]


def test_um_texto_de_varias_linhas_que_e_o_quadro_inteiro():
    ts = [_t("P1 - PORTA DE ABRIR 80x210\nP2 - PORTA DE CORRER 90x210\nP3: PORTÃO 300x220", 10, 5)]
    ts += _planta([("P1", 4)])
    c = dx.censo_de_codigos(ts)
    q = _por_cod(c)
    assert q["P1"]["celulas"] == ["PORTA DE ABRIR 80x210"] and q["P1"]["planta"] == [("P1", 4)]
    assert q["P3"]["celulas"] == ["PORTÃO 300x220"] and c["resumo"]["colunas"] == 1


def test_CONTROLE_texto_de_varias_linhas_com_dois_codigos_nao_e_quadro():
    c = dx.censo_de_codigos([_t("P1 - PORTA DE ABRIR\nP2 - PORTA DE CORRER\nVER DETALHE", 10, 5)])
    assert c["linhas"] == []


# ── o que é o mesmo código ───────────────────────────────────────────────────

def test_zero_a_esquerda_traco_e_caixa_nao_separam_o_codigo():
    ts = _quadro(linhas=[("JA-09", "JANELA"), ("JA-10", "JANELA"), ("JA-11", "JANELA")])
    ts += _planta([("JA9", 2), ("ja 09", 1), ("JA10", 1)])
    q = _por_cod(dx.censo_de_codigos(ts))
    assert q["JA-09"]["planta"] == [("JA-09", 3)]
    assert q["JA-10"]["planta"] == [("JA-10", 1)]


def test_unidade_solta_e_texto_comum_nao_sao_codigo():
    for s in ("m2", "M3", "cm2", "18W", "SALA", "J", "12", "ABCD1", "J1234", "J1 ", "A1B2"):
        assert dx._chave_do_codigo(" ".join(s.split())) is None or s.strip() == "J1", s
    assert dx._chave_do_codigo("J1") == ("J1", "J") and dx._chave_do_codigo("pm-04a") == ("PM4A", "PM")


def test_texto_de_corte_ou_detalhe_nao_conta_na_planta():
    ts = _quadro() + [_t("J1", 5, 5), _t("J1", 9, 9, fora_da_contagem=True)]
    assert _por_cod(dx.censo_de_codigos(ts))["J1"]["planta"] == [("J1", 1)]


def test_a_nota_que_comeca_pelo_codigo_nao_e_etiqueta():
    """Fora do quadro, "J1 - ver detalhe 3" é nota: não soma na contagem de J1."""
    ts = _quadro() + _planta([("J1", 2)]) + [_t("J1 - ver detalhe 3", 30.0, 9.0), _t("J2 = conferir vão", 33.0, 12.5)]
    q = _por_cod(dx.censo_de_codigos(ts))
    assert q["J1"]["planta"] == [("J1", 2)] and q["J2"]["planta"] == []
    assert q["J1"]["celulas"] == ["JANELA DE CORRER", "100x120"]


def test_a_etiqueta_solta_do_cad_conta_na_planta():
    ts = _quadro() + [_t("J1", 5, 5, de_attdef=True), _t("J1", 9, 9)]
    assert _por_cod(dx.censo_de_codigos(ts))["J1"]["planta"] == [("J1", 2)]


def test_o_atributo_de_bloco_com_o_codigo_vem_a_parte():
    atr = [{"bloco": "TAG_PORTA", "layer": "ARQ", "campos": {"COD": "J1"}},
           {"bloco": "TAG_PORTA", "layer": "ARQ", "campos": {"COD": "J1", "OBS": "ver nota"}},
           {"bloco": "CARIMBO", "layer": "0", "campos": {"FOLHA": "A1"}}, None, {"campos": None}]
    c = dx.censo_de_codigos(_quadro(), atr)
    assert _por_cod(c)["J1"]["atributo"] == 2 and _por_cod(c)["J2"]["atributo"] == 0
    assert c["resumo"]["atributos"] == 3


def test_codigo_da_mesma_letra_sem_linha_no_quadro_e_dito():
    c = dx.censo_de_codigos(_quadro() + _planta([("J9", 2), ("J1", 1), ("X7", 5)]))
    assert c["so_planta"] == [("J9", 2)]          # X7 é de outra letra: não é assunto deste quadro


def test_o_quadro_desenhado_duas_vezes_avisa_que_e_uma_vez_so():
    c = dx.censo_de_codigos(_quadro() + _quadro(x0=400) + _planta([("J1", 3)]))
    assert c["resumo"]["colunas"] == 2 and c["resumo"]["repetidas"] == 8
    assert all(l["repetida"] for l in c["linhas"])
    assert sum("conte UMA vez" in ln for ln in dx._linhas_do_censo(c)) == 8


def test_o_mesmo_codigo_escrito_duas_vezes_no_mesmo_lugar_e_uma_linha():
    ts = _quadro() + [_t("J2", 100.0, 50.0 - PASSO)]           # J2 em cima de J2
    c = dx.censo_de_codigos(ts)
    assert [l["cod"] for l in c["linhas"]] == ["J1", "J2", "J3", "J4"]
    assert _por_cod(c)["J2"]["planta"] == []


def test_nao_levanta_com_texto_torto():
    class _Torto:
        text, position, height, rotation, layer = None, None, "x", None, None
    ts = _quadro() + [_Torto(), T("L", "", (0, 0), 0), T("L", "J1", ("a", "b"), 0.2)]
    assert len(dx.censo_de_codigos(ts)["linhas"]) == 4
    vazio = dx.censo_de_codigos(None)
    assert vazio["linhas"] == [] and vazio["so_planta"] == [] and vazio["resumo"]["codigos"] == 0


def test_texto_sem_altura_usa_a_mediana_do_arquivo():
    ts = _quadro()
    for t in ts[:3]:
        t.height = 0
    assert len(dx.censo_de_codigos(ts)["linhas"]) == 4


# ── a seção do prompt ────────────────────────────────────────────────────────

def test_a_secao_diz_primeiro_o_que_fazer_e_lista_linha_a_linha():
    ls = dx._linhas_do_censo(dx.censo_de_codigos(_quadro() + _planta([("J1", 3), ("J9", 2)])))
    txt = "\n".join(ls)
    assert ls[0].startswith(TITULO) and ls[-1] == ""
    assert txt.index("COMO USAR") < txt.index("⚠")
    assert "  J1 — quadro: «JANELA DE CORRER | 100x120» — na planta: J1 ×3" in ls
    assert "  J3 — quadro: «JANELA BASCULANTE | 80x40» — na planta: nenhuma etiqueta vista neste arquivo" in ls
    assert any(l.startswith("  códigos da mesma letra SEM linha em quadro") and "J9 ×2" in l for l in ls)
    assert "QUADRO COM QUANTIDADE" not in txt


def test_nao_vista_nunca_e_dita_como_zero():
    txt = "\n".join(dx._linhas_do_censo(dx.censo_de_codigos(_quadro())))
    assert "×0" not in txt and "NÃO quer dizer que a peça não existe" in txt


def test_a_ressalva_do_quadro_com_quantidade_so_vem_quando_ha_um():
    c = dx.censo_de_codigos(_quadro())
    assert any("QUADRO COM QUANTIDADE" in l for l in dx._linhas_do_censo(c, True))
    assert not any("QUADRO COM QUANTIDADE" in l for l in dx._linhas_do_censo(c, False))


def test_linha_sem_nada_ao_lado_e_dita_assim():
    ls = dx._linhas_do_censo(dx.censo_de_codigos(_quadro(linhas=[("J1",), ("J2",), ("J3",)])))
    assert sum("«(nada escrito na mesma linha)»" in l for l in ls) == 3


def test_a_lista_cortada_diz_quantas_linhas_ficaram_de_fora():
    linhas = [("J%d" % n, "JANELA %d" % n) for n in range(1, 76)]
    ls = dx._linhas_do_censo(dx.censo_de_codigos(_quadro(linhas=linhas)))
    assert sum(" — quadro: «" in l for l in ls) == 60
    assert "  (+15 linha(s) de quadro não listada(s))" in ls


def test_o_atributo_aparece_na_linha():
    atr = [{"bloco": "TAG", "layer": "ARQ", "campos": {"COD": "J2"}}] * 4
    ls = dx._linhas_do_censo(dx.censo_de_codigos(_quadro(), atr))
    assert any(l.startswith("  J2 — ") and "(+4 em atributo de bloco)" in l for l in ls)


# ── a chave: nasce em 0 ──────────────────────────────────────────────────────

def _arquivo(tmp_path):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "ARQ-PAREDE"})
    for n, (cod, desc) in enumerate([("J10", "JANELA DE CORRER 100x120"), ("J11", "JANELA MAXIM-AR 60x60"),
                                     ("J12", "JANELA FIXA 150x50")]):
        msp.add_text(cod, dxfattribs={"height": H, "layer": "ARQ-QUADRO", "insert": (40, 20 - n * PASSO)})
        msp.add_text(desc, dxfattribs={"height": H, "layer": "ARQ-QUADRO", "insert": (42, 20 - n * PASSO)})
    for n in range(3):
        msp.add_text("J10", dxfattribs={"height": H, "layer": "ARQ-ESQUADRIA", "insert": (1 + 2.7 * n, 3 + n)})
    p = str(tmp_path / "planta.dxf")
    doc.saveas(p)
    return p


def _prompt(tmp_path, monkeypatch, chave):
    if chave is None:
        monkeypatch.delenv("CENSO_DE_CODIGOS", raising=False)
    else:
        monkeypatch.setenv("CENSO_DE_CODIGOS", chave)
    ex = dx.extract_dxf(_arquivo(tmp_path))
    return ex, ex.to_structured_prompt()


def test_sem_a_chave_o_prompt_e_os_metadados_sao_os_de_hoje(tmp_path, monkeypatch):
    ex, p = _prompt(tmp_path, monkeypatch, None)
    assert TITULO not in p and "censo_de_codigos_no_prompt" not in (ex.metadata or {})


def test_chave_em_zero_e_igual_a_sem_chave(tmp_path, monkeypatch):
    _ex, sem = _prompt(tmp_path, monkeypatch, None)
    ex0, zero = _prompt(tmp_path, monkeypatch, "0")
    assert zero == sem and "censo_de_codigos_no_prompt" not in (ex0.metadata or {})


def test_com_a_chave_a_secao_entra_e_nada_do_prompt_de_hoje_some(tmp_path, monkeypatch):
    _ex, sem = _prompt(tmp_path, monkeypatch, None)
    ex1, com = _prompt(tmp_path, monkeypatch, "1")
    assert ex1.metadata.get("censo_de_codigos_no_prompt") is True
    assert "  J10 — quadro: «JANELA DE CORRER 100x120» — na planta: J10 ×3" in com.splitlines()
    assert "  J12 — quadro: «JANELA FIXA 150x50» — na planta: nenhuma etiqueta vista neste arquivo" in com.splitlines()
    faltam = [l for l in sem.splitlines() if l not in com.splitlines()]
    assert faltam == [], faltam[:5]


def test_a_chave_viaja_nos_metadados_e_nao_sai_crua_no_prompt(tmp_path, monkeypatch):
    """O prompt é refeito no servidor, que não tem a chave: quem manda é o metadado."""
    ex, p = _prompt(tmp_path, monkeypatch, "1")
    assert "censo_de_codigos_no_prompt" in dx.DXFExtraction._METADADOS_FORA_DO_PROMPT
    assert "censo_de_codigos_no_prompt" not in p
    monkeypatch.delenv("CENSO_DE_CODIGOS", raising=False)
    assert TITULO in ex.to_structured_prompt()
    ex.metadata.pop("censo_de_codigos_no_prompt")
    assert TITULO not in ex.to_structured_prompt()


def test_com_a_chave_e_sem_quadro_no_arquivo_a_secao_nao_existe(monkeypatch):
    ex = dx.DXFExtraction(filename="planta.dxf", blocks=[], walls=[], hatches=[],
                          texts=_planta([("J1", 3), ("P2", 2)]), layers=[], dimensions=[],
                          metadata={"censo_de_codigos_no_prompt": True})
    assert TITULO not in ex.to_structured_prompt()


def test_se_o_censo_quebrar_o_prompt_sai_sem_a_secao(tmp_path, monkeypatch):
    ex, com = _prompt(tmp_path, monkeypatch, "1")

    def _quebra(*_a, **_k):
        raise RuntimeError("x")
    monkeypatch.setattr(dx, "censo_de_codigos", _quebra)
    p = ex.to_structured_prompt()
    assert TITULO not in p and "TEXTOS/LEGENDAS:" in p


def test_a_chave_e_o_log_estao_registrados():
    import main
    assert "CENSO_DE_CODIGOS" in main._CHAVES_AVALIAVEIS
    assert "motor:censo-de-codigos" in main._STAGES_DIAGNOSTICO
