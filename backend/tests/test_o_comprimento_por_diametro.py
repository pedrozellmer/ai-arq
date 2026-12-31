# -*- coding: utf-8 -*-
"""O comprimento da rede separado pelo DIÂMETRO escrito ao lado de cada trecho.

🩸 31/12/2026 — planta de drenagem (job 7feb3e3f): ao lado de cada trecho da
galeria o projeto escreve "Ø 450mm i= 0.010m/m 15.00m". A planilha saiu com UMA
linha, "galeria Ø450 = 199,4 m", o layer inteiro: 23,34 m dele não têm diâmetro
escrito nenhum, e os diâmetros não vêm separados.

🔑 A prova de que o rótulo é daquele trecho: o comprimento ESCRITO nele bate com
o comprimento MEDIDO do trecho (até 0,75 m ou 5%: o projetista arredonda pro
metro). Nasce DESLIGADA (COMPRIMENTO_POR_DIAMETRO): em 0 só o registro do log
`motor:comprimento-por-diametro`; em 1 o registro vira uma seção do prompt.

O que NÃO pode acontecer: a altura do poço de visita ("(Ø600) h=2.26m") virar
trecho; a guia ao lado virar tubo porque um rótulo caiu perto; o rótulo decidir
entre dois trechos iguais; e o resto do arquivo mudar.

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

CHAVE = "COMPRIMENTO_POR_DIAMETRO"


# ── o rótulo ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("texto, esperado", [
    ("Ø 450mm i= 0.010m/m 15.00m", (450, 15.0)),
    ("Ø600 - 48,00 m - i=1,3%", (600, 48.0)),
    # a quebra de linha do texto de chamada
    ("Ø 600mm i= 0.0130m/m \\P48.00m", (600, 48.0)),
    ("Ø 600mm i= 0.0130m/m\n83.00m", (600, 83.0)),
    ("DN 400 L=35,20", (400, 35.2)),
    ("PVC ø150 L = 12.5 m", (150, 12.5)),
    ("%%c300 22,00m", (300, 22.0)),
    ("tubo de concreto ∅ 1200 mm - 31,5 m", (1200, 31.5)),
    # só diâmetro: é rótulo, sem comprimento
    ("Ø100", (100, None)),
    ("PVC Ø 75mm", (75, None)),
    # a altura do poço de visita e a profundidade não são comprimento de trecho
    ("(Ø600) h=2.26m", (600, None)),
    ("Ø800 H: 2,80m", (800, None)),
    ("ø 200 prof. 3,10 m", (200, None)),
    # comprimento menor que 2 m não é trecho
    ("Ø 450mm 1,50 m", (450, None)),
    # área e volume não são comprimento
    ("Ø400 12,00 m²", (400, None)),
    ("Ø400 12,00 m3", (400, None)),
])
def test_o_rotulo_de_trecho(texto, esperado):
    assert inf.rotulo_de_trecho(texto) == esperado


@pytest.mark.parametrize("texto", [
    "", None, 0, "15.00m", "GALERIA", "DNIT 031", "i= 0.010m/m",
    # bitola de barra e espaçamento
    "Ø 8 c/15", "Ø 10 c/ 20", "ø12.5 c/10", "2 Ø 16",
    # diâmetro em metro e número grande demais
    "Ø 0.60 m", "ø5000", "Ø 12345",
])
def test_CONTROLE_o_que_nao_e_rotulo_de_rede(texto):
    assert inf.rotulo_de_trecho(texto) is None


# ── a régua ───────────────────────────────────────────────────────────────────

def _rede(escala=1.0):
    """Galeria em 4 trechos (15,0 / 14,6 / 24,7 / 8,3 m) e duas guias de 80 m."""
    e = escala
    return [
        ("REDE", ((0, 0), (15 * e, 0)), 15.0),
        ("REDE", ((16 * e, 0), (30.6 * e, 0)), 14.6),
        ("REDE", ((32 * e, 0), (56.7 * e, 0)), 24.7),
        ("REDE", ((58 * e, 0), (66.3 * e, 0)), 8.3),
        ("GUIA", ((0, 6 * e), (80 * e, 6 * e)), 80.0),
        ("GUIA", ((0, -6 * e), (80 * e, -6 * e)), 80.0),
    ]


def _rotulos(escala=1.0):
    e = escala
    return [(7 * e, 1 * e, 400, 15.0), (22 * e, 1 * e, 400, 15.0), (44 * e, 1 * e, 600, 25.0),
            (31 * e, -1.5 * e, 600, None)]


_REDE = {"total_m": 62.6, "por_diametro": {"400": 29.6, "600": 24.7},
         "trechos": {"400": 2, "600": 1}, "sem_rotulo_m": 8.3, "sem_rotulo_trechos": 1}
_CONT = {"rotulos": 4, "so_diametro": 1, "amarrados": 3, "sem_trecho": 0, "ambiguo": 0,
         "desempate": 0, "conflito": 0, "fora": 0, "estouro": 0}


def test_separa_o_comprimento_pelo_diametro_do_rotulo():
    assert inf.comprimento_por_diametro(_rede(), _rotulos()) == dict(_CONT, layers={"REDE": _REDE})


def test_o_desenho_em_centimetro_da_o_mesmo():
    assert inf.comprimento_por_diametro(_rede(100.0), _rotulos(100.0), 0.01) == dict(
        _CONT, layers={"REDE": _REDE})
    # 🧪 CONTROLE: com o fator errado o rótulo fica longe demais e nada amarra
    r = inf.comprimento_por_diametro(_rede(100.0), _rotulos(100.0), 1.0)
    assert r["layers"] == {} and r["sem_trecho"] == 3


def test_o_comprimento_escrito_tem_que_bater_com_o_medido():
    # ao lado do trecho de 15 m, um rótulo que diz 40 m: não é dele
    r = inf.comprimento_por_diametro(_rede(), [(7, 1, 400, 40.0), (22, 1, 400, 15.0),
                                                (44, 1, 600, 25.0)])
    assert r["sem_trecho"] == 1 and r["amarrados"] == 2
    assert r["layers"]["REDE"]["por_diametro"] == {"400": 14.6, "600": 24.7}
    assert r["layers"]["REDE"]["sem_rotulo_m"] == 23.3
    # no limite: 15,00 escrito × 14,25 medido bate (0,75 m); 14,20 não
    for medido, bate in ((14.25, True), (14.2, False), (15.75, True), (15.8, False)):
        tr = [("REDE", ((0, 0), (medido, 0)), medido), ("REDE", ((0, 9), (20, 9)), 20.0)]
        r = inf.comprimento_por_diametro(tr, [(7, 1, 400, 15.0), (10, 10, 400, 20.0)])
        assert (r["amarrados"] == 2) is bate, medido
    # trecho longo: vale 5% (83 m escrito × 86,9 medido bate; 87,3 não)
    for medido, bate in ((86.9, True), (87.3, False)):
        tr = [("REDE", ((0, 0), (medido, 0)), medido), ("REDE", ((0, 60), (20, 60)), 20.0)]
        r = inf.comprimento_por_diametro(tr, [(40, 1, 600, 83.0), (10, 61, 400, 20.0)])
        assert (r["amarrados"] == 2) is bate, medido


def test_o_rotulo_longe_do_trecho_nao_amarra():
    # a 7,5 m (metade de 15 m) ainda é dele; a 7,6 m não
    for dist, amarra in ((7.5, True), (7.6, False)):
        tr = [("REDE", ((0, 0), (15, 0)), 15.0), ("REDE", ((0, 50), (20, 50)), 20.0)]
        r = inf.comprimento_por_diametro(tr, [(7, dist, 400, 15.0), (10, 51, 400, 20.0)])
        assert (r["sem_trecho"] == 0) is amarra, dist


def test_entre_dois_trechos_iguais_o_rotulo_nao_decide():
    tr = [("REDE", ((0, 0), (15, 0)), 15.0), ("REDE", ((0, 2.4), (15, 2.4)), 15.0),
          ("REDE", ((0, 50), (20, 50)), 20.0), ("REDE", ((0, 60), (30, 60)), 30.0)]
    rot = [(7, 1.0, 400, 15.0), (10, 51, 400, 20.0), (15, 61, 600, 30.0)]
    r = inf.comprimento_por_diametro(tr, rot)
    assert r["ambiguo"] == 1 and r["amarrados"] == 2
    assert r["layers"]["REDE"]["sem_rotulo_trechos"] == 2
    # 🧪 CONTROLE: com o segundo trecho bem mais longe (1,5× + folga), decide
    tr[1] = ("REDE", ((0, 2.6), (15, 2.6)), 15.0)
    r = inf.comprimento_por_diametro(tr, rot)
    assert r["ambiguo"] == 0 and r["amarrados"] == 3


def test_na_disputa_com_a_linha_de_outro_layer_o_rotulo_fica_com_a_rede_ja_provada():
    # ao lado do 1º trecho da galeria há uma linha de 15 m de OUTRO layer, à
    # mesma distância do rótulo: sozinho, o rótulo não decide
    tr = _rede() + [("EIXO-DA-RUA", ((0, 2), (15, 2)), 15.0)]
    r = inf.comprimento_por_diametro(tr, _rotulos())
    # os outros dois rótulos provam que REDE é a rede: o da disputa é dela
    assert r == dict(_CONT, desempate=1, layers={"REDE": _REDE})
    # 🧪 CONTROLE 1: sem os outros rótulos não há rede provada — fica ambíguo
    r = inf.comprimento_por_diametro(tr, _rotulos()[:1])
    assert (r["ambiguo"], r["desempate"], r["layers"]) == (1, 0, {})
    assert r["ambiguos_ex"] == ["EIXO-DA-RUA|REDE"]
    # 🧪 CONTROLE 2: a disputa entre DOIS trechos da própria rede continua ambígua
    tr = _rede() + [("REDE", ((0, 2), (15, 2)), 15.0)]
    r = inf.comprimento_por_diametro(tr, _rotulos())
    assert (r["ambiguo"], r["desempate"], r["amarrados"]) == (1, 0, 2)
    assert r["ambiguos_ex"] == ["REDE"]
    # 🧪 CONTROLE 3: nem quando os dois layers em disputa são rede provada
    tr = _rede() + [("OUTRA", ((0, 2), (15, 2)), 15.0), ("OUTRA", ((0, 90), (20, 90)), 20.0),
                    ("OUTRA", ((30, 90), (60, 90)), 30.0)]
    rot = _rotulos() + [(10, 91, 300, 20.0), (45, 91, 300, 30.0)]
    r = inf.comprimento_por_diametro(tr, rot)
    assert (r["ambiguo"], r["desempate"]) == (1, 0)
    assert r["layers"]["OUTRA"]["por_diametro"] == {"300": 50.0}
    assert r["layers"]["REDE"]["por_diametro"] == {"400": 14.6, "600": 24.7}


def test_trecho_com_dois_diametros_nao_e_de_nenhum():
    tr = [("REDE", ((0, 0), (15, 0)), 15.0), ("REDE", ((0, 50), (20, 50)), 20.0),
          ("REDE", ((0, 60), (30, 60)), 30.0)]
    rot = [(5, 1, 400, 15.0), (10, -1, 600, 15.0), (10, 51, 400, 20.0), (15, 61, 600, 30.0)]
    r = inf.comprimento_por_diametro(tr, rot)
    assert r["conflito"] == 2 and r["amarrados"] == 2
    assert r["layers"]["REDE"] == {"total_m": 65.0, "por_diametro": {"400": 20.0, "600": 30.0},
                                   "trechos": {"400": 1, "600": 1},
                                   "sem_rotulo_m": 15.0, "sem_rotulo_trechos": 1}
    # 🧪 CONTROLE: dois rótulos do MESMO diâmetro no trecho contam um trecho só
    rot[1] = (10, -1, 400, 15.0)
    r = inf.comprimento_por_diametro(tr, rot)
    assert r["conflito"] == 0 and r["amarrados"] == 4
    assert r["layers"]["REDE"]["trechos"] == {"400": 2, "600": 1}
    assert r["layers"]["REDE"]["por_diametro"] == {"400": 35.0, "600": 30.0}


def test_um_rotulo_que_casou_com_a_guia_nao_faz_dela_um_tubo():
    # só UM trecho amarrado no layer (e ele é a maior parte do layer): fora
    tr = [("GUIA", ((0, 0), (15, 0)), 15.0), ("GUIA", ((0, 6), (9, 6)), 9.0)]
    r = inf.comprimento_por_diametro(tr, [(7, -1, 400, 15.0)])
    assert r["layers"] == {} and r["fora"] == 1 and r["amarrados"] == 0
    # dois amarrados que somam menos da metade do layer: fora
    tr = [("GUIA", ((0, 0), (15, 0)), 15.0), ("GUIA", ((20, 0), (40, 0)), 20.0),
          ("GUIA", ((0, 30), (300, 30)), 300.0)]
    rot = [(7, 1, 400, 15.0), (30, 1, 400, 20.0)]
    r = inf.comprimento_por_diametro(tr, rot)
    assert r["layers"] == {} and r["fora"] == 2
    # 🧪 CONTROLE: sem a linha comprida os mesmos dois fazem a rede
    r = inf.comprimento_por_diametro(tr[:2], rot)
    assert r["layers"]["GUIA"]["por_diametro"] == {"400": 35.0} and r["fora"] == 0


def test_so_rotulo_de_diametro_sem_comprimento_nao_ha_registro():
    assert inf.comprimento_por_diametro(_rede(), [(7, 1, 400, None), (22, 1, 400, 0)]) == {}
    assert inf.comprimento_por_diametro(_rede(), []) == {}
    assert inf.comprimento_por_diametro([], _rotulos())["layers"] == {}


def test_o_peso_da_planta_tipo_multiplica_a_soma_e_nao_a_prova():
    tr = [(lay, pts, comp, 3.0) for lay, pts, comp in _rede()]
    r = inf.comprimento_por_diametro(tr, _rotulos())
    assert r["layers"]["REDE"] == {"total_m": 187.8, "por_diametro": {"400": 88.8, "600": 74.1},
                                   "trechos": {"400": 2, "600": 1},
                                   "sem_rotulo_m": 24.9, "sem_rotulo_trechos": 1}


def test_arquivo_grande_demais_a_regua_desiste_e_diz(monkeypatch):
    # 5 contas: 2 trechos na faixa de cada rótulo de 15 m, 1 na do de 25 m
    monkeypatch.setattr(inf, "MAX_COMPARACOES", 4)
    r = inf.comprimento_por_diametro(_rede(), _rotulos())
    assert r["estouro"] == 1 and r["layers"] == {}
    # 🧪 CONTROLE: com o teto uma conta acima, mede
    monkeypatch.setattr(inf, "MAX_COMPARACOES", 5)
    assert inf.comprimento_por_diametro(_rede(), _rotulos()) == dict(_CONT, layers={"REDE": _REDE})


def test_sem_rotulo_com_comprimento_os_trechos_nem_sao_montados():
    class _T:
        def __init__(self, text, position):
            self.text, self.position = text, position

    class _W:
        layer, length, start, end, pontos, peso = "REDE", 15.0, (0, 0), (15, 0), (), 1.0

    # só diâmetro: o custo de montar os trechos não é pago
    tr, rot = inf.trechos_e_rotulos([_W()], [_T("Ø100", (1, 1)), _T("PVC Ø 75mm", (2, 2))])
    assert tr == [] and rot == [(1.0, 1.0, 100, None), (2.0, 2.0, 75, None)]
    # 🧪 CONTROLE: com um rótulo de comprimento, monta
    tr, rot = inf.trechos_e_rotulos([_W()], [_T("Ø100", (1, 1)), _T("Ø 400mm 15.00m", (7, 1))])
    assert tr == [("REDE", ((0, 0), (15, 0)), 15.0, 1.0)] and len(rot) == 2


def test_nunca_levanta():
    assert inf.comprimento_por_diametro(None, None) == {}
    assert inf.comprimento_por_diametro([("X",), None, ("Y", "abc", 3)], [(1,), None, "x"]) == {}
    r = inf.comprimento_por_diametro([("X", ((0, 0),), 5.0), ("X", ((0, 0), (1, "a")), 5.0)],
                                     [(0, 0, 400, 15.0)], 0)
    assert r["layers"] == {} and r["sem_trecho"] == 1
    assert inf.trechos_e_rotulos(None, None) == ([], [])
    assert inf.trechos_e_rotulos([object()], [object()]) == ([], [])
    assert inf.linhas_do_comprimento_por_diametro(None) == []
    assert inf.linhas_do_comprimento_por_diametro({"layers": {}}) == []


# ── no extrator inteiro ───────────────────────────────────────────────────────

def _doc(com_rotulos=True, e=1.0):
    """Planta de drenagem: a galeria em 4 trechos entre poços, as duas guias da
    rua e, com `com_rotulos`, o rótulo de 3 trechos e a altura de um poço.
    `e` = unidades do desenho por metro (1 = metros; 100 = centímetros)."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6 if e == 1.0 else 5
    msp = doc.modelspace()
    for lay, pts, _comp in _rede(e):
        if lay == "REDE":
            msp.add_lwpolyline(list(pts), dxfattribs={"layer": "REDE-PLUVIAL"})
        else:
            msp.add_line(pts[0], pts[1], dxfattribs={"layer": "GUIA"})
    if com_rotulos:
        for x, y, texto in ((7, 1, "Ø 400mm i= 0.010m/m 15.00m"),
                            (22, 1, "Ø 400mm i= 0.010m/m 15.00m"),
                            (44, 1, "Ø 600mm i= 0.020m/m 25.00m"),
                            (31, -1.5, "(Ø600) h=2.26m")):
            msp.add_mtext(texto, dxfattribs={"layer": "REDE-TEXTO", "char_height": 0.3 * e,
                                             "insert": (x * e, y * e)})
    return doc


def _extrai(tmp_path, monkeypatch, valor, **kw):
    if valor is None:
        monkeypatch.delenv(CHAVE, raising=False)
    else:
        monkeypatch.setenv(CHAVE, valor)
    caminho = os.path.join(str(tmp_path), "drenagem.dxf")
    _doc(**kw).saveas(caminho)
    return dx.extract_dxf(caminho)


def _resto(ex):
    return (sorted((w.layer, round(float(w.length), 2)) for w in ex.walls),
            sorted(t.text for t in ex.texts), len(ex.hatches), len(ex.blocks))


_REGISTRO = dict(_CONT, layers={"REDE-PLUVIAL": _REDE})
_TITULO = "COMPRIMENTO POR DIÂMETRO"


@pytest.mark.parametrize("valor", [None, "0", "", "sim", "true"])
def test_chave_em_0_so_o_registro(tmp_path, monkeypatch, valor):
    ex = _extrai(tmp_path, monkeypatch, valor)
    assert ex.metadata["comprimento_por_diametro"] == dict(_REGISTRO, liga=0)
    p = ex.to_structured_prompt()
    assert _TITULO not in p and "comprimento_por_diametro" not in p
    # o prompt é o mesmo do arquivo sem a régua (com ela quebrada de propósito)
    monkeypatch.setattr(inf, "trechos_e_rotulos", lambda walls, texts: ([], []))
    sem = _extrai(tmp_path, monkeypatch, valor)
    assert "comprimento_por_diametro" not in sem.metadata
    assert sem.to_structured_prompt() == p


def test_chave_em_1_a_secao_entra_no_prompt_e_o_resto_fica_igual(tmp_path, monkeypatch):
    antes = _extrai(tmp_path, monkeypatch, "0")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert ex.metadata["comprimento_por_diametro"] == dict(_REGISTRO, liga=1)
    assert _resto(ex) == _resto(antes)
    p, p0 = ex.to_structured_prompt(), antes.to_structured_prompt()
    assert ("    Ø400 = 29.60 m (2 trecho(s)) — observação da linha: \"Fonte: comprimento por "
            "diâmetro, Ø400 no layer 'REDE-PLUVIAL' = 29,60 m\"") in p
    assert ("    Ø600 = 24.70 m (1 trecho(s)) — observação da linha: \"Fonte: comprimento por "
            "diâmetro, Ø600 no layer 'REDE-PLUVIAL' = 24,70 m\"") in p
    assert ("    sem rótulo de diâmetro = 8.30 m (1 trecho(s)) — linha própria, sem diâmetro, "
            "ESTIMADO") in p
    assert p.count(_TITULO) == 1
    # a seção é a única diferença, e fica logo depois dos comprimentos
    novas = [ln for ln in p.split("\n") if ln not in p0.split("\n")]
    assert len(novas) == 6 and novas[0].startswith(_TITULO)
    assert novas[1] == "  REDE-PLUVIAL:"
    assert "comece a observação pela frase dada" in novas[5]
    assert p.index("COMPRIMENTOS POR LAYER:") < p.index(_TITULO)
    # 🪤 depois da palavra "layer" só vem o nome real (a régua da observação lê
    # a palavra que vier ali como nome de layer)
    import main
    assert {m.upper() for ln in novas for m in main._LAYER_RE.findall(ln)} == {"REDE-PLUVIAL"}


def test_a_frase_pronta_passa_nas_reguas_do_selo(tmp_path, monkeypatch):
    import engine_rules as er
    frase = inf.frase_da_prova_por_diametro("REDE-PLUVIAL", "400", 29.6)
    assert frase == "Fonte: comprimento por diâmetro, Ø400 no layer 'REDE-PLUVIAL' = 29,60 m"

    def linha(obs, selo="confirmado"):
        return {"description": "Galeria Ø400", "unit": "m", "quantity": 29.6, "confidence": selo,
                "origem": "dxf_geom", "observations": obs}
    # a rede da procedência não rebaixa a linha que traz a frase — mesmo com a IA
    # citando, depois, os textos de declividade
    resto = " (2 trechos). Declividades conforme textos da prancha: i=0,010 m/m."
    assert er.selos_sem_geometria([linha(frase + resto)]) == []
    # e, se a IA deixou a linha estimada, a chave do selo promove pelo índice
    provas = [("REDE-PLUVIAL", 29.6), ("REDE-PLUVIAL", 24.7)]
    assert [x["indice"] for x in er.selo_com_prova_da_geometria(
        [linha(frase + resto, "estimado")], {"comprimento": provas})] == [0]
    # 🧪 CONTROLE: a observação que a IA escreveu sozinha na avaliação real é rebaixada
    da_ia = ("Fonte: layer 'REDE-PLUVIAL', comprimento medido por rótulo de diâmetro Ø400 = "
             "29,60 m (2 trechos). Declividades conforme textos da prancha: i=0,010 m/m.")
    assert [x["indice"] for x in er.selos_sem_geometria([linha(da_ia)])] == [0]
    # 🧪 CONTROLE: sem o comprimento do diâmetro no índice, a chave não promove
    assert er.selo_com_prova_da_geometria(
        [linha(frase + resto, "estimado")], {"comprimento": [("REDE-PLUVIAL", 62.6)]}) == []


def test_com_a_chave_ligada_o_comprimento_de_cada_diametro_prova_o_selo(tmp_path, monkeypatch):
    import engine_rules as er
    ex = _extrai(tmp_path, monkeypatch, "1")
    provas = inf.provas_do_comprimento_por_diametro(ex.metadata["comprimento_por_diametro"])
    assert provas == [("REDE-PLUVIAL", 29.6), ("REDE-PLUVIAL", 24.7)]
    obs = "Comprimento por diâmetro, rede REDE-PLUVIAL, Ø400 (2 trechos)"
    assert er.prova_da_geometria(29.6, "m", obs, {"comprimento": provas})
    assert er.prova_da_geometria(24.7, "m", obs, {"comprimento": provas})
    # o comprimento sem rótulo e o total do layer não provam por aqui
    assert not er.prova_da_geometria(8.3, "m", obs, {"comprimento": provas})
    assert not er.prova_da_geometria(62.6, "m", obs, {"comprimento": provas})
    # nem a linha que não cita a rede
    assert not er.prova_da_geometria(29.6, "m", "Ø400, 2 trechos", {"comprimento": provas})
    # 🧪 CONTROLE: com a chave em 0 nada entra no índice
    ex0 = _extrai(tmp_path, monkeypatch, "0")
    assert inf.provas_do_comprimento_por_diametro(ex0.metadata["comprimento_por_diametro"]) == []
    assert inf.provas_do_comprimento_por_diametro(None) == []
    assert inf.provas_do_comprimento_por_diametro({"liga": 1, "layers": {"X": {"por_diametro": {"1": "a"}}}}) == []
    # e o motor põe no índice da chave do selo, uma vez só, respeitando as
    # mesmas exclusões do total do layer
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        fonte = f.read()
    assert fonte.count("in _provas_cpd(") == 1
    trecho = fonte[fonte.index("in _provas_cpd("):][:700]
    assert "_cinza_ig" in trecho and "_nao_prova_ig" in trecho and "_layer_sem_nome(_lyr)" in trecho
    assert '_indice_geom["comprimento"].append' in trecho


def test_o_desenho_em_centimetro_passa_pelo_extrator_com_o_fator_dele(tmp_path, monkeypatch):
    ex = _extrai(tmp_path, monkeypatch, "0", e=100.0)
    assert float(ex.metadata["fator_para_metros"]) == 0.01
    assert ex.metadata["comprimento_por_diametro"] == dict(_REGISTRO, liga=0)


def test_CONTROLE_sem_rotulo_com_comprimento_nao_ha_registro_nem_secao(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        ex = _extrai(tmp_path, monkeypatch, valor, com_rotulos=False)
        assert "comprimento_por_diametro" not in ex.metadata, valor
        assert _TITULO not in ex.to_structured_prompt(), valor


def test_a_regua_que_falha_nao_derruba_a_extracao(tmp_path, monkeypatch):
    def quebra(*_a, **_k):
        raise RuntimeError("de propósito")
    monkeypatch.setattr(inf, "comprimento_por_diametro", quebra)
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert "comprimento_por_diametro" not in ex.metadata
    assert len(ex.walls) == 6 and len(ex.texts) == 4
    # e a seção que falha não derruba o prompt
    monkeypatch.undo()
    ex = _extrai(tmp_path, monkeypatch, "1")
    monkeypatch.setattr(inf, "linhas_do_comprimento_por_diametro", quebra)
    assert "COMPRIMENTOS POR LAYER:" in ex.to_structured_prompt()


# ── no log e na avaliação ─────────────────────────────────────────────────────

def test_a_linha_do_log(tmp_path, monkeypatch):
    import main
    ex = _extrai(tmp_path, monkeypatch, "0")
    assert main._comprimento_por_diametro_resumo(ex) == (
        "liga=0 rotulos=4 so_diametro=1 amarrados=3 sem_trecho=0 ambiguo=0 desempate=0 conflito=0 "
        "fora=0 estouro=0 redes=1 ex=[REDE-PLUVIAL: ø400=29.6,ø600=24.7 sem=8.3 m/1 de 62.6 m] amb=[]")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert main._comprimento_por_diametro_resumo(ex).startswith("liga=1 rotulos=4 ")
    assert main._comprimento_por_diametro_resumo(
        _extrai(tmp_path, monkeypatch, "0", com_rotulos=False)) == ""
    assert main._comprimento_por_diametro_resumo(None) == ""
    assert main._comprimento_por_diametro_resumo(object()) == ""


def test_a_chave_nasce_desligada_e_e_avaliavel_e_a_etapa_e_diagnostico():
    import main
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert "motor:comprimento-por-diametro" in main._STAGES_DIAGNOSTICO
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        fonte = f.read()
    assert fonte.count('"motor:comprimento-por-diametro",') == 2, "um no conjunto, um no log"
    assert fonte.count("_comprimento_por_diametro_resumo(extraction)") == 2
    assert os.environ.get(CHAVE, "0") in ("0", "")
    with open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8") as f:
        fonte_dx = f.read()
    assert fonte_dx.count('os.environ.get("%s", "0").strip() == "1"' % CHAVE) == 1
