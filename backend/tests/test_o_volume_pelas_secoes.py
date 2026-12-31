# -*- coding: utf-8 -*-
"""O volume de corte e de aterro pela semi-soma das SEÇÕES TRANSVERSAIS.

🩸 31/12/2026 — folha de seções de estrada (job ba56dfbd): 540 seções, cada uma
numa moldura com o título da posição no eixo e a hachura de corte e de aterro.
A planilha saiu com um volume só, estimado por área média × extensão. Volume de
terraplenagem se mede pela semi-soma das áreas de duas seções vizinhas × a
distância entre elas, corte e aterro separados.

🔑 A prova da escala de cada seção são os rótulos "DIST: x COTA: y" dos pontos
do terreno: a distância escrita entre dois pontos tem que ser a desenhada (na
horizontal e na vertical — seção com exagero vertical tem a área corrigida).
Nasce DESLIGADA (VOLUME_POR_SECOES): em 0 só o registro do log
`motor:volume-por-secoes`; em 1, e só com TODAS as seções provadas e sem seção
faltando, o registro vira uma seção do prompt.

🪤 Nomes de layer FICTÍCIOS (repositório público).
"""
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
import dxf_infra as inf  # noqa: E402

CHAVE = "VOLUME_POR_SECOES"
_CORTE = (10, 20, 30, 20, 0, 0)
_ATERRO = (0, 0, 5, 5, 10, 0)
#: (distância, cota) dos pontos rotulados de cada seção
_PONTOS = ((-10.0, 100.0), (0.0, 101.2), (10.0, 100.5), (20.0, 102.0))


# ── o título e o layer ────────────────────────────────────────────────────────

@pytest.mark.parametrize("texto, esperado", [
    ("95+460.00", (95, 460.0)), ("4772+16,19", (4772, 16.19)), ("0+000", (0, 0.0)),
    ("EST. 12+10,50", (12, 10.5)), ("Estaca 3 + 5.00", (3, 5.0)), ("km 3+200", (3, 200.0)),
    ("  7+0.00 m ", (7, 0.0)),
])
def test_o_titulo_da_secao(texto, esperado):
    assert inf.posicao_da_secao(texto) == esperado


@pytest.mark.parametrize("texto", [
    "", None, "12", "A+B", "95+460.00 LD", "1+2+3", "ESTACA", "PIV= EST.0+0,000", "3+5000"])
def test_CONTROLE_o_que_nao_e_titulo_de_secao(texto):
    assert inf.posicao_da_secao(texto) is None


@pytest.mark.parametrize("layer, tipo", [
    ("ST-HACHURA (corte)", "corte"), ("X-ATERRO", "aterro"), ("Área de Aterro", "aterro"),
    ("CORTE", "corte"), ("x_corte_2", "corte"), ("CORTES", "corte"), ("ATERROS", "aterro"),
    # 🧪 CONTROLE
    ("RECORTE", ""), ("RECORTES", ""), ("CORTEX", ""), ("ATERRAMENTO", ""), ("PISO", ""),
    ("", ""), (None, ""),
])
def test_o_layer_da_hachura(layer, tipo):
    assert inf.tipo_de_terraplenagem(layer) == tipo


# ── a régua ───────────────────────────────────────────────────────────────────

def _dados(corte=_CORTE, aterro=_ATERRO, e=1.0, ev=1.0, titulo="%d+0.00", com_pontos=True):
    """Folha de 6 seções lado a lado (moldura de 50 × 16, uma a cada 60): em cada
    uma o título colado em cima, a hachura de corte e a de aterro, e 4 pontos
    rotulados. `e` = unidades do desenho por metro; `ev` = exagero vertical."""
    molduras, titulos, hach, pontos = [], [], [], []
    for i, (c, a) in enumerate(zip(corte, aterro)):
        x0 = 60.0 * i * e
        molduras.append((x0, 0.0, x0 + 50 * e, 16 * e))
        ab = inf.posicao_da_secao(titulo % i)
        titulos.append((x0 + 20 * e, 16.2 * e, ab[0], ab[1]))
        if c:
            hach.append(("corte", x0 + 8 * e, 4 * e, c * e * e * ev))
        if a:
            hach.append(("aterro", x0 + 35 * e, 4 * e, a * e * e * ev))
        if com_pontos:
            for dist, cota in _PONTOS:
                pontos.append((x0 + (25 + dist) * e, (2 + (cota - 100.0) * ev) * e, dist, cota))
    return molduras, titulos, hach, pontos


_REG = {"secoes": 6, "provadas": 6, "formato": "estaca", "inicio_m": 0.0, "fim_m": 100.0,
        "extensao_m": 100.0, "passo_m": 20.0, "saltos": 0, "corte_m2": 80.0, "aterro_m2": 20.0,
        "corte_m3": 1500.0, "aterro_m3": 400.0, "hachuras": 7, "fora": 0, "titulo_duplo": 0,
        "sem_titulo": 0, "repetidas": 0, "escala_h": 1.0, "escala_v": 1.0}


def test_a_semi_soma_das_secoes():
    # corte: (10+20)/2·20 + (20+30)/2·20 + (30+20)/2·20 + (20+0)/2·20 = 1500
    # aterro: 0 + (0+5)/2·20 + (5+5)/2·20 + (5+10)/2·20 + (10+0)/2·20 = 400
    assert inf.volumes_por_secoes(*_dados()) == _REG


def test_sem_rotulo_de_ponto_a_secao_nao_e_provada():
    m, t, h, _p = _dados(com_pontos=False)
    r = inf.volumes_por_secoes(m, t, h)
    assert r == dict(_REG, provadas=0, escala_h=None, escala_v=None)
    assert inf.linhas_do_volume_por_secoes(dict(r, liga=1)) == []
    # dois pontos por seção não provam (uma distância só não faz mediana)
    m, t, h, p = _dados()
    r = inf.volumes_por_secoes(m, t, h, [q for q in p if q[2] <= 0.0])
    assert r["provadas"] == 0


def test_o_desenho_em_centimetro_e_o_exagero_vertical_dao_o_mesmo_volume():
    # em centímetro, com prova: a área é a desenhada ÷ (100 × 100)
    r = inf.volumes_por_secoes(*_dados(e=100.0), fator=0.01)
    assert r == _REG
    # em centímetro, sem prova: vale o fator do arquivo
    m, t, h, _p = _dados(e=100.0, com_pontos=False)
    r = inf.volumes_por_secoes(m, t, h, (), 0.01)
    assert (r["corte_m3"], r["aterro_m3"], r["provadas"]) == (1500.0, 400.0, 0)
    # exagero vertical de 10×: a hachura desenhada tem 10× a área, a prova desfaz
    r = inf.volumes_por_secoes(*_dados(ev=10.0))
    assert r == dict(_REG, escala_v=10.0)
    # 🧪 CONTROLE: o mesmo desenho sem os pontos sai 10× maior — e não provado
    m, t, h, _p = _dados(ev=10.0, com_pontos=False)
    r = inf.volumes_por_secoes(m, t, h)
    assert (r["corte_m3"], r["provadas"]) == (15000.0, 0)


def test_a_posicao_em_quilometro_e_em_estaca():
    # "95+460.00", "95+480.00"… é quilômetro + metros: o passo é 20 m
    r = inf.volumes_por_secoes(*_dados(titulo="95+%d00.00"))
    assert (r["formato"], r["inicio_m"], r["fim_m"], r["passo_m"]) == ("km", 95000.0, 95500.0, 100.0)
    assert (r["corte_m3"], r["aterro_m3"]) == (7500.0, 2000.0)
    # "0+0.00", "1+0.00"… é estaca de 20 m
    r = inf.volumes_por_secoes(*_dados(titulo="%d+0.00"))
    assert (r["formato"], r["fim_m"]) == ("estaca", 100.0)
    # estaca com fração ("3+10.00"): continua estaca, a fração é menor que 20
    r = inf.volumes_por_secoes(*_dados(titulo="%d+10.00"))
    assert (r["formato"], r["inicio_m"], r["fim_m"]) == ("estaca", 10.0, 110.0)


def test_a_hachura_vai_pra_menor_moldura_e_a_de_fora_e_contada():
    m, t, h, p = _dados()
    # a moldura da folha em volta de tudo não rouba hachura nem título
    m.append((-10.0, -10.0, 400.0, 30.0))
    h.append(("corte", 500.0, 4.0, 99.0))            # fora de qualquer moldura
    h.append(("piso", 8.0, 4.0, 99.0))               # outro tipo não entra
    h.append(("corte", 8.0, 4.0, 0.0))               # área zero não entra
    assert inf.volumes_por_secoes(m, t, h, p) == dict(_REG, fora=1)
    # só a moldura da folha: tudo cai nela, e ela não é uma seção
    assert inf.volumes_por_secoes([(-10.0, -10.0, 400.0, 30.0)] * 3, t, h, p) == {}


def test_moldura_com_duas_posicoes_sai_e_o_titulo_entre_duas_nao_e_de_nenhuma():
    m, t, h, p = _dados()
    t.append((m[2][0] + 5, 16.2, 9, 0.0))            # 2ª posição na seção 2
    r = inf.volumes_por_secoes(m, t, h, p)
    assert (r["secoes"], r["titulo_duplo"], r["sem_titulo"]) == (5, 1, 0)
    assert inf.linhas_do_volume_por_secoes(dict(r, liga=1)) == []
    # sem a seção 2 (a de 30 m² de corte): (20+20)/2·40 no lugar dos dois trechos
    assert r["corte_m3"] == 300 + 800 + 200
    # a mesma posição escrita duas vezes na moldura não é duplo
    m, t, h, p = _dados()
    t.append((m[2][0] + 5, 16.2, 2, 0.0))
    assert inf.volumes_por_secoes(m, t, h, p) == _REG
    # título no meio do vão entre duas linhas de molduras: de nenhuma
    m, t, h, p = _dados()
    m2 = [(x0, y0 + 20.0, x1, y1 + 20.0) for x0, y0, x1, y1 in m]
    t2 = [(x, 18.0, a + 10, b) for x, _y, a, b in t]
    r = inf.volumes_por_secoes(m + m2, t + t2, h, p)
    assert r["secoes"] == 6 and r["fim_m"] == 100.0


def test_o_titulo_e_da_moldura_mais_perto_e_a_secao_sem_titulo_e_contada():
    # duas fileiras de molduras com 1 de vão; o título fica 0,2 acima da sua
    # (e a 0,8 da de cima): é da de baixo
    m, t, h, p = _dados()
    m2 = [(x0, y0 + 17.0, x1, y1 + 17.0) for x0, y0, x1, y1 in m]
    assert inf.volumes_por_secoes(m + m2, t, h, p) == _REG
    # 🧪 CONTROLE: a 0,45 de uma e 0,55 da outra (menos de 1,5×), de nenhuma
    t2 = [(x, 16.45, a, b) for x, _y, a, b in t]
    assert inf.volumes_por_secoes(m + m2, t2, h, p) == {}
    # o título tem que estar colado: a 3,9 da moldura (¼ da altura é 4) ainda é
    # dela; a 4,1 não é de nenhuma
    m, t, h, p = _dados()
    perto = [(x, 19.9, a, b) for x, _y, a, b in t]
    assert inf.volumes_por_secoes(m, perto, h, p) == _REG
    longe = [(x, 20.1, a, b) for x, _y, a, b in t]
    assert inf.volumes_por_secoes(m, longe, h, p) == {}
    # moldura com hachura e sem título: fica fora, é contada e o prompt não recebe
    m, t, h, p = _dados()
    r = inf.volumes_por_secoes(m, t[:2] + t[3:], h, p)
    assert (r["secoes"], r["sem_titulo"], r["titulo_duplo"]) == (5, 1, 0)
    assert inf.linhas_do_volume_por_secoes(dict(r, liga=1)) == []
    # 🧪 CONTROLE: a mesma folha com todos os títulos vai pro prompt
    assert len(inf.linhas_do_volume_por_secoes(dict(_REG, liga=1))) == 3


def test_a_area_da_hachura_e_par_impar_ilha_soma_e_furo_desconta():
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()
    a = [(0, 0), (10, 0), (10, 10), (0, 10)]              # 100
    b = [(20, 0), (26, 0), (26, 10), (20, 10)]            # 60, ao lado
    f = [(2, 2), (4, 2), (4, 4), (2, 4)]                  # 4, dentro de `a`
    casos = (([a], 100.0), ([a, b], 160.0), ([a, list(reversed(b))], 160.0),
             ([a, f], 96.0), ([a, list(reversed(f))], 96.0),
             ([a, b, f], 156.0), ([list(reversed(a)), b, f], 156.0))
    for contornos, area in casos:
        for em_arestas in (False, True):
            e = msp.add_hatch()
            for pts in contornos:
                if em_arestas:
                    ep = e.paths.add_edge_path()
                    for p, q in zip(pts, pts[1:] + pts[:1]):
                        ep.add_line(p, q)
                else:
                    e.paths.add_polyline_path(pts, is_closed=True)
            medida, caixa = inf.area_e_caixa_da_hachura(e)
            assert round(medida, 6) == area, (contornos, em_arestas)
            assert caixa[:2] == (0.0, 0.0) and caixa[3] == 10.0
    # hachura sem contorno
    assert inf.area_e_caixa_da_hachura(msp.add_hatch()) == (0.0, ())


def test_dois_eixos_na_mesma_folha_o_registro_diz_e_o_prompt_nao_recebe():
    # a 2ª fileira repete as posições da 1ª (outro eixo): a semi-soma misturaria
    m, t, h, p = _dados()
    sobe = 40.0
    m2 = [(x0, y0 + sobe, x1, y1 + sobe) for x0, y0, x1, y1 in m]
    t2 = [(x, y + sobe, a, b) for x, y, a, b in t]
    h2 = [(tipo, x, y + sobe, a) for tipo, x, y, a in h]
    p2 = [(x, y + sobe, d, c) for x, y, d, c in p]
    r = inf.volumes_por_secoes(m + m2, t + t2, h + h2, p + p2)
    assert (r["secoes"], r["provadas"], r["repetidas"]) == (12, 12, 6)
    assert inf.linhas_do_volume_por_secoes(dict(r, liga=1)) == []
    # 🧪 CONTROLE: com as posições da 2ª fileira em sequência, é um eixo só
    t3 = [(x, y, a + 6, b) for x, y, a, b in t2]
    r = inf.volumes_por_secoes(m + m2, t + t3, h + h2, p + p2)
    assert (r["secoes"], r["repetidas"], r["fim_m"]) == (12, 0, 220.0)
    assert len(inf.linhas_do_volume_por_secoes(dict(r, liga=1))) == 3


def test_secao_faltando_no_meio_nao_e_integrada():
    corte = (10,) * 12
    aterro = (0,) * 12
    m, t, h, p = _dados(corte, aterro)
    r = inf.volumes_por_secoes(m, t, h, p)
    assert (r["secoes"], r["saltos"], r["extensao_m"], r["corte_m3"]) == (12, 0, 220.0, 2200.0)
    # tirando 5 seções do meio (de 60 a 140 m): o intervalo de 120 m não entra
    fica = [i for i in range(12) if not 3 <= i <= 7]
    m, t = [m[i] for i in fica], [t[i] for i in fica]
    r = inf.volumes_por_secoes(m, t, h, p)
    assert (r["secoes"], r["saltos"], r["extensao_m"], r["corte_m3"]) == (7, 1, 100.0, 1000.0)
    assert inf.linhas_do_volume_por_secoes(dict(r, liga=1)) == []
    # 🧪 CONTROLE: faltando uma só (40 m, até 5× o passo), integra direto
    m, t, h, p = _dados(corte, aterro)
    r = inf.volumes_por_secoes(m[:5] + m[6:], t[:5] + t[6:], h, p)
    assert (r["secoes"], r["saltos"], r["extensao_m"]) == (11, 0, 220.0)


def test_menos_de_tres_secoes_nao_ha_registro():
    m, t, h, p = _dados()
    assert inf.volumes_por_secoes(m[:2], t[:2], h, p) == {}
    assert inf.volumes_por_secoes(m, t[:2], h, p) == {}
    assert inf.volumes_por_secoes(m, t, h[:2], p) == {}
    assert inf.volumes_por_secoes(m, t, [], p) == {}
    assert inf.volumes_por_secoes(m, [], h, p) == {}
    assert inf.volumes_por_secoes([], t, h, p) == {}


def test_nunca_levanta():
    assert inf.volumes_por_secoes(None, None, None) == {}
    m, t, h, p = _dados()
    lixo = [None, (1,), ("a", "b", "c", "d"), (5, 5, 1, 1)]
    assert inf.volumes_por_secoes(m + lixo, t + [None, ("x",)], h + [None, ("corte",)],
                                  p + [None, ("x", 1, 2, 3)]) == _REG
    assert inf.linhas_do_volume_por_secoes(None) == []
    assert inf.linhas_do_volume_por_secoes({}) == []


def test_retangulo_de_quatro_linhas():
    ret = [(0, 0, 50, 0), (50, 0, 50, 16), (50, 16, 0, 16), (0, 16, 0, 0)]
    assert inf._retangulos_de_linhas(ret) == [(0.0, 0.0, 50.0, 16.0)]
    # a malha de dentro (linhas que só ENCOSTAM nos lados) não desfaz a moldura
    malha = [(0, 8, 50, 8), (25, 0, 25, 16)]
    assert inf._retangulos_de_linhas(ret + malha) == [(0, 0, 50, 16)]
    # 🧪 CONTROLES: três lados, cinco linhas, um "L" e uma tabela (lados quebrados
    # em cada nó) não são moldura
    assert inf._retangulos_de_linhas(ret[:3]) == []
    assert inf._retangulos_de_linhas(ret + [(50, 16, 80, 16)]) == []
    assert inf._retangulos_de_linhas([(0, 0, 50, 0), (50, 0, 50, 16), (50, 16, 90, 16),
                                      (90, 16, 90, 40)]) == []
    tabela = ([(x, y, x + 25, y) for y in (0, 8, 16) for x in (0, 25)]
              + [(x, y, x, y + 8) for x in (0, 25, 50) for y in (0, 8)])
    assert inf._retangulos_de_linhas(tabela) == []


# ── no extrator inteiro ───────────────────────────────────────────────────────

def _doc(com_hachura=True, com_pontos=True, layer_da_chamada="ST-PONTO", e=1.0):
    """A folha de `_dados` desenhada: molduras em 4 linhas, a malha dentro delas,
    a moldura da folha em polilinha fechada, os títulos, as hachuras e os rótulos
    de ponto com a linha de chamada."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6 if e == 1.0 else 5    # `e` = 100: centímetros
    msp = doc.modelspace()
    molduras, titulos, hach, pontos = _dados(e=e)
    msp.add_lwpolyline([(-10 * e, -10 * e), (400 * e, -10 * e), (400 * e, 30 * e), (-10 * e, 30 * e)],
                       close=True, dxfattribs={"layer": "FOLHA"})
    for i, (x0, y0, x1, y1) in enumerate(molduras):
        for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)),
                     ((x0, y1), (x0, y0))):
            msp.add_line(a, b, dxfattribs={"layer": "ST-MOLDURA"})
        for y in (4, 8, 12):
            msp.add_line((x0, y * e), (x1, y * e), dxfattribs={"layer": "ST-MALHA"})
        msp.add_mtext("%d+0.00" % i, dxfattribs={"layer": "ST-TITULO", "char_height": 0.4 * e,
                                                 "insert": (titulos[i][0], titulos[i][1])})
    if com_hachura:
        for tipo, cx, cy, area in hach:
            meia = area / (4.0 * e)                     # retângulo de altura 2 (m)
            h = msp.add_hatch(dxfattribs={"layer": "ST-HACHURA (%s)" % tipo})
            h.paths.add_polyline_path([(cx - meia, cy - e), (cx + meia, cy - e),
                                       (cx + meia, cy + e), (cx - meia, cy + e)], is_closed=True)
    if com_pontos:
        for x, y, dist, cota in pontos:
            msp.add_mtext("DIST:%.3f COTA:%.3f" % (dist, cota),
                          dxfattribs={"layer": "ST-PONTO", "char_height": 0.4 * e,
                                      "insert": (x + 1.0 * e, y + 1.5 * e)})
            msp.add_line((x + 0.9 * e, y + 1.4 * e), (x, y), dxfattribs={"layer": layer_da_chamada})
    return doc


def _extrai(tmp_path, monkeypatch, valor, **kw):
    if valor is None:
        monkeypatch.delenv(CHAVE, raising=False)
    else:
        monkeypatch.setenv(CHAVE, valor)
    caminho = os.path.join(str(tmp_path), "secoes.dxf")
    _doc(**kw).saveas(caminho)
    return dx.extract_dxf(caminho)


def _resto(ex):
    return (round(sum(float(w.length) for w in ex.walls), 2), len(ex.texts),
            round(sum(float(h.area) for h in ex.hatches), 2), len(ex.blocks))


_TITULO = "VOLUME DE TERRAPLENAGEM PELAS SEÇÕES TRANSVERSAIS"


@pytest.mark.parametrize("valor", [None, "0", "", "sim", "true"])
def test_chave_em_0_so_o_registro(tmp_path, monkeypatch, valor):
    ex = _extrai(tmp_path, monkeypatch, valor)
    assert ex.metadata["volumes_por_secoes"] == dict(_REG, liga=0)
    p = ex.to_structured_prompt()
    assert _TITULO not in p and "volumes_por_secoes" not in p
    # o prompt é o mesmo do arquivo sem a régua
    monkeypatch.setattr(inf, "secoes_do_modelo", lambda *a, **k: {})
    sem = _extrai(tmp_path, monkeypatch, valor)
    assert "volumes_por_secoes" not in sem.metadata
    assert sem.to_structured_prompt() == p


def test_chave_em_1_a_secao_entra_no_prompt_e_o_resto_fica_igual(tmp_path, monkeypatch):
    antes = _extrai(tmp_path, monkeypatch, "0")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert ex.metadata["volumes_por_secoes"] == dict(_REG, liga=1)
    assert _resto(ex) == _resto(antes)
    p, p0 = ex.to_structured_prompt(), antes.to_structured_prompt()
    assert "  6 seções em 100.00 m: CORTE = 1500 m³; ATERRO = 400 m³" in p
    novas = [ln for ln in p.split("\n") if ln not in p0.split("\n")]
    assert len(novas) == 3 and novas[0].startswith(_TITULO)
    assert not any("layer" in ln.lower() for ln in novas)


def test_sem_a_prova_da_escala_o_registro_diz_e_o_prompt_nao_recebe(tmp_path, monkeypatch):
    ex = _extrai(tmp_path, monkeypatch, "1", com_pontos=False)
    assert ex.metadata["volumes_por_secoes"] == dict(
        _REG, liga=1, provadas=0, escala_h=None, escala_v=None)
    assert _TITULO not in ex.to_structured_prompt()


def test_a_linha_de_chamada_num_layer_irmao_do_texto_tambem_prova(tmp_path, monkeypatch):
    ex = _extrai(tmp_path, monkeypatch, "0", layer_da_chamada="ST-PONTO-LINHA")
    assert ex.metadata["volumes_por_secoes"] == dict(_REG, liga=0)
    # 🧪 CONTROLE: num layer sem parentesco a linha não é chamada de rótulo
    ex = _extrai(tmp_path, monkeypatch, "0", layer_da_chamada="OUTRA-COISA")
    assert ex.metadata["volumes_por_secoes"]["provadas"] == 0


def test_o_desenho_em_centimetro_passa_pelo_extrator_com_o_fator_dele(tmp_path, monkeypatch):
    # com os pontos, a prova da escala dá o mesmo registro do desenho em metros
    ex = _extrai(tmp_path, monkeypatch, "0", e=100.0)
    assert float(ex.metadata["fator_para_metros"]) == 0.01
    assert ex.metadata["volumes_por_secoes"] == dict(_REG, liga=0)
    # sem os pontos vale o fator do arquivo: o volume é o mesmo, não provado
    ex = _extrai(tmp_path, monkeypatch, "0", e=100.0, com_pontos=False)
    r = ex.metadata["volumes_por_secoes"]
    assert (r["corte_m3"], r["aterro_m3"], r["provadas"]) == (1500.0, 400.0, 0)


def test_cada_secao_do_prompt_obedece_a_sua_chave(tmp_path, monkeypatch):
    rede = {"liga": 0, "layers": {"REDE": {"total_m": 60.0, "por_diametro": {"400": 40.0},
                                           "trechos": {"400": 2}, "sem_rotulo_m": 20.0,
                                           "sem_rotulo_trechos": 1}}}
    # volume ligado, comprimento desligado: só a seção do volume
    ex = _extrai(tmp_path, monkeypatch, "1")
    ex.metadata["comprimento_por_diametro"] = dict(rede)
    p = ex.to_structured_prompt()
    assert _TITULO in p and "COMPRIMENTO POR DIÂMETRO" not in p
    # comprimento ligado, volume desligado: só a do comprimento
    ex = _extrai(tmp_path, monkeypatch, "0")
    ex.metadata["comprimento_por_diametro"] = dict(rede, liga=1)
    p = ex.to_structured_prompt()
    assert _TITULO not in p and "COMPRIMENTO POR DIÂMETRO" in p
    # 🧪 CONTROLE: as duas ligadas, as duas seções
    ex = _extrai(tmp_path, monkeypatch, "1")
    ex.metadata["comprimento_por_diametro"] = dict(rede, liga=1)
    p = ex.to_structured_prompt()
    assert _TITULO in p and "COMPRIMENTO POR DIÂMETRO" in p


def test_arquivo_sem_hachura_de_corte_ou_aterro_nao_paga_a_leitura_dos_textos(tmp_path, monkeypatch):
    lidos = []
    original = inf._texto_e_posicao

    def conta(e):
        lidos.append(1)
        return original(e)
    monkeypatch.setattr(inf, "_texto_e_posicao", conta)
    _extrai(tmp_path, monkeypatch, "0", com_hachura=False)
    assert lidos == []
    # 🧪 CONTROLE: com as hachuras, os 30 textos da folha são lidos
    _extrai(tmp_path, monkeypatch, "0")
    assert len(lidos) == 30


def test_CONTROLE_folha_sem_hachura_de_corte_ou_aterro_nao_tem_registro(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        ex = _extrai(tmp_path, monkeypatch, valor, com_hachura=False)
        assert "volumes_por_secoes" not in ex.metadata, valor
        assert _TITULO not in ex.to_structured_prompt(), valor


def test_a_regua_que_falha_nao_derruba_a_extracao(tmp_path, monkeypatch):
    def quebra(*_a, **_k):
        raise RuntimeError("de propósito")
    monkeypatch.setattr(inf, "volumes_por_secoes", quebra)
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert "volumes_por_secoes" not in ex.metadata
    assert len(ex.texts) == 30 and len(ex.walls) > 40


# ── no log e na avaliação ─────────────────────────────────────────────────────

def test_a_linha_do_log(tmp_path, monkeypatch):
    import main
    ex = _extrai(tmp_path, monkeypatch, "0")
    assert main._volume_por_secoes_resumo(ex) == (
        "liga=0 secoes=6 provadas=6 formato=estaca extensao_m=100.0 passo_m=20.0 saltos=0 "
        "corte_m3=1500.0 aterro_m3=400.0 corte_m2=80.0 aterro_m2=20.0 hachuras=7 fora=0 "
        "titulo_duplo=0 sem_titulo=0 repetidas=0 escala_h=1.0 escala_v=1.0")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert main._volume_por_secoes_resumo(ex).startswith("liga=1 secoes=6 provadas=6 ")
    assert main._volume_por_secoes_resumo(
        _extrai(tmp_path, monkeypatch, "0", com_hachura=False)) == ""
    assert main._volume_por_secoes_resumo(None) == ""
    assert main._volume_por_secoes_resumo(object()) == ""


def test_a_chave_nasce_desligada_e_e_avaliavel_e_a_etapa_e_diagnostico():
    import main
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert "motor:volume-por-secoes" in main._STAGES_DIAGNOSTICO
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        fonte = f.read()
    assert fonte.count('"motor:volume-por-secoes",') == 2, "um no conjunto, um no log"
    assert fonte.count("_volume_por_secoes_resumo(extraction)") == 2
    assert os.environ.get(CHAVE, "0") in ("0", "")
    with open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8") as f:
        fonte_dx = f.read()
    assert fonte_dx.count('os.environ.get("%s", "0").strip() == "1"' % CHAVE) == 1
