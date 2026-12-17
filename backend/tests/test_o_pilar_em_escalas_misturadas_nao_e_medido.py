# -*- coding: utf-8 -*-
"""Com desenhos em ESCALAS DIFERENTES no mesmo modelo e a unidade sem prova, a
contagem e a seção do pilar não saem como medidas.

🩸 17/12/2026 — job ec5a085b (estrutura de galpão num DWG só). O cabeçalho
declara polegada, a nota da prancha diz centímetro, e o modelo junta a planta
de fôrma com os detalhes desenhados no dobro do tamanho: 218 cotas com DIMLFAC
0,5 e 26 com 1. A régua das cotas não decidiu, ficou a polegada, e a planilha
saiu com "Pilar — seção 102×203 cm, 23 un" com selo de confirmado: é o pilar de
20×40 (40×80 no desenho × 2,54). Os de 35×35 caíram no filtro de tamanho.

🔑 Dois ou mais fatores de cota, cada um com 3 cotas ou mais, são desenhos em
escalas diferentes: nenhum fator único dá a seção, e a contagem soma planta e
detalhe. Só marca quando as cotas NÃO provaram a unidade. Nasce DESLIGADA
(PILAR_EM_ESCALA_MISTURADA_NAO_E_MEDIDO): em 0 só anota, pro log
`motor:escalas-misturadas`.

O que NÃO pode mudar: o arquivo de um fator só, o de unidade provada pelas
cotas, a folha de papel de 26/09 (a contagem dela segue medida) e todo o resto
do arquivo (comprimento, área, textos, blocos).

Os arquivos do cliente NÃO entram aqui: cada DXF é montado em memória.
"""
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
import structural_extractor as se  # noqa: E402
from dwg_extractor import escalas_misturadas  # noqa: E402

CHAVE = "PILAR_EM_ESCALA_MISTURADA_NAO_E_MEDIDO"
CASO = {0.5: 218, 1.0: 26}
TEXTO_DO_CASO = "0,5 (218 cotas), 1 (26 cotas)"


# ── a régua ──────────────────────────────────────────────────────────────────

def test_o_caso_dois_fatores_de_cota_e_a_unidade_sem_prova():
    assert escalas_misturadas(CASO, None) == {
        "fatores": [(0.5, 218), (1.0, 26)], "texto": TEXTO_DO_CASO}


@pytest.mark.parametrize("status", [None, "", "ambigua", "corrigida_plausibilidade"])
def test_sem_prova_pelas_cotas_marca(status):
    assert escalas_misturadas(CASO, status)["texto"] == TEXTO_DO_CASO


@pytest.mark.parametrize("status", ["validada", "corrigida", "corrigida_lfac",
                                    "provada_por_rotulo"])
def test_CONTROLE_unidade_provada_nao_marca(status):
    assert escalas_misturadas(CASO, status) == {}


@pytest.mark.parametrize("hist", [{0.5: 300}, {1.0: 300}, {}, None])
def test_CONTROLE_um_fator_so_nao_e_mistura(hist):
    assert escalas_misturadas(hist, None) == {}


def test_cada_fator_precisa_de_3_cotas():
    assert escalas_misturadas({0.5: 218, 1.0: 2}, None) == {}
    assert escalas_misturadas({0.5: 218, 1.0: 3}, None)["fatores"] == [(0.5, 218), (1.0, 3)]
    assert escalas_misturadas({0.5: 2, 1.0: 2, 2.5: 2}, None) == {}


def test_o_mesmo_fator_com_outro_arredondamento_nao_e_outra_escala():
    assert escalas_misturadas({0.5: 218, 0.51: 26}, None) == {}            # 2% de diferença
    assert escalas_misturadas({0.5: 218, 0.52: 26}, None)["fatores"] == [(0.5, 218), (0.52, 26)]


def test_fator_zero_ou_negativo_nao_conta():
    assert escalas_misturadas({0.5: 218, 0.0: 26, -1.0: 30}, None) == {}


def test_a_ordem_e_do_fator_mais_comum_pro_menos_e_o_empate_pelo_menor():
    r = escalas_misturadas({1.0: 26, 0.5: 218, 2.5: 40, 5.0: 40}, None)
    assert r["fatores"] == [(0.5, 218), (2.5, 40), (5.0, 40), (1.0, 26)]
    assert r["texto"] == "0,5 (218 cotas), 2,5 (40 cotas), 5 (40 cotas), 1 (26 cotas)"


def test_o_texto_mostra_ate_6_fatores_e_a_lista_traz_todos():
    hist = {float(2 ** k): 100 - k for k in range(8)}
    r = escalas_misturadas(hist, None)
    assert len(r["fatores"]) == 8
    assert r["texto"].count("cotas)") == 6 and r["texto"].startswith("1 (100 cotas), 2 (99 cotas)")


@pytest.mark.parametrize("hist,status", [({"a": "b"}, None), ([1, 2], None), (CASO, object()),
                                         ({0.5: "x", 1.0: 9}, None)])
def test_nunca_levanta(hist, status):
    r = escalas_misturadas(hist, status)
    assert r == {} or r["texto"] == TEXTO_DO_CASO          # status estranho não é prova


# ── o texto que vai pra IA ───────────────────────────────────────────────────

def _pilares(mist=None, papel=None, repetido=False, blocos=()):
    secs = [{"secao_cm": "102x203 cm", "qtd": 23, "nomes": []},
            {"secao_cm": "25x25 cm", "qtd": 36, "nomes": ["P1"]}]
    if repetido:
        secs[1].update(repetidos=["P1"], distintos=35)
    pil = {"rects_qtd": 59, "layers": ["PILAR"], "por_secao": secs, "blocos": list(blocos)}
    if mist:
        pil["escalas_misturadas"] = mist
    if papel:
        pil["escala_de_papel"] = papel
    return {"pilares": pil}


def _bloco_de_pilar(txt):
    return txt[txt.index("PILARES ("):]


def test_com_a_marca_nem_a_secao_nem_a_contagem_saem_medidas():
    txt = se.structural_prompt_section(_pilares(TEXTO_DO_CASO))
    assert "[MEDIDO]" not in _bloco_de_pilar(txt), txt
    assert "[REFERÊNCIA] 59 pilares contados" in txt, txt
    assert "[REFERÊNCIA] desenho ≈ 102x203 cm (seção NÃO medida): 23 desenhos de pilar\n" in txt, txt
    assert "[REFERÊNCIA] desenho ≈ 25x25 cm (seção NÃO medida): 36 desenhos de pilar (P1)\n" in txt, txt
    assert "A seção veio da geometria (medida)" not in txt, txt
    assert ('quantidade literal, SEMPRE confidence="estimado". A contagem é de DESENHOS de '
            'pilar; a seção, do texto da prancha.') in txt, txt
    assert "ESCALAS DIFERENTES" in txt and "(fatores de cota: %s)" % TEXTO_DO_CASO in txt, txt
    assert "'seção a confirmar'. NUNCA a do '≈'." in txt, txt
    assert "ESCALA DE PAPEL" not in txt, txt


def test_CONTROLE_sem_a_marca_o_prompt_e_o_de_antes():
    txt = se.structural_prompt_section(_pilares())
    assert "[MEDIDO] 59 pilares contados" in txt, txt
    assert "[MEDIDO] seção 102x203 cm: 23 un\n" in txt, txt
    assert "quantidade literal, confirmado. A seção veio da geometria (medida)." in txt, txt
    assert "ESCALAS DIFERENTES" not in txt and "≈" not in txt, txt


def test_com_rotulo_repetido_a_linha_segue_dizendo_os_dois_numeros():
    txt = se.structural_prompt_section(_pilares(TEXTO_DO_CASO, repetido=True))
    assert ("[REFERÊNCIA] desenho ≈ 25x25 cm (seção NÃO medida): 36 desenhos de pilar (P1)"
            " — mas P1 aparece(m) em mais de um desenho: 35 pilares distintos") in txt, txt
    assert 'quantidade literal, SEMPRE confidence="estimado".' in txt, txt
    assert "[MEDIDO] = confirmado" not in _bloco_de_pilar(txt), txt


def test_CONTROLE_a_folha_de_papel_segue_com_a_contagem_medida():
    txt = se.structural_prompt_section(_pilares(papel="1:125 (54 cotas)"))
    assert "[MEDIDO] 59 pilares contados" in txt, txt
    assert "[MEDIDO] desenho ≈ 102x203 cm (seção NÃO medida): 23 un\n" in txt, txt
    assert "A CONTAGEM veio da geometria; a seção, do texto da prancha." in txt, txt
    assert "ESCALAS DIFERENTES" not in txt, txt


def test_o_bloco_inserido_em_layer_de_pilar_segue_contado():
    """Contar INSERT não depende de escala: a linha do bloco não muda."""
    txt = se.structural_prompt_section(
        _pilares(TEXTO_DO_CASO, blocos=[{"nome": "PILAR-TIPO", "qtd": 4}]))
    assert "[MEDIDO] bloco 'PILAR-TIPO': 4 un (INSERT em layer de pilar)" in txt, txt


# ── do registro da extração pro pilar ────────────────────────────────────────

class _Extracao:
    def __init__(self, metadata):
        self.struct_rects = [se.StructRect(layer="PILAR", w_m=1.016, h_m=2.032, w_raw=40.0,
                                           h_raw=80.0, cx=300.0 * k, cy=0.0) for k in range(3)]
        self.texts, self.blocks, self.walls, self.polygon_areas = [], [], [], []
        self.metadata = metadata


def _registro(liga=1, texto="0,5 (6 cotas), 1 (4 cotas)"):
    return {"escalas_misturadas": {"liga": liga, "texto": texto, "regua": "nao-decidiu"}}


def test_a_chave_ligada_no_registro_leva_a_marca_pro_pilar():
    st = se.extract_structural_measurements(_Extracao(_registro()))
    assert st["pilares"]["escalas_misturadas"] == "0,5 (6 cotas), 1 (4 cotas)"
    assert "[REFERÊNCIA] desenho ≈ 102x203 cm (seção NÃO medida): 3 desenhos de pilar" in \
        se.structural_prompt_section(st)


def test_CONTROLE_chave_desligada_o_resultado_e_o_de_sem_registro():
    a = se.extract_structural_measurements(_Extracao({}))
    b = se.extract_structural_measurements(_Extracao(_registro(liga=0)))
    assert a == b and "escalas_misturadas" not in b["pilares"]
    assert se.structural_prompt_section(a) == se.structural_prompt_section(b)
    assert "[MEDIDO] seção 102x203 cm: 3 un" in se.structural_prompt_section(b)


def test_a_folha_de_papel_vence_a_mistura():
    md = dict(_registro(), escala_por_vista="1:125 (54 cotas)")
    pil = se.extract_structural_measurements(_Extracao(md))["pilares"]
    assert pil["escala_de_papel"] == "1:125 (54 cotas)" and "escalas_misturadas" not in pil


@pytest.mark.parametrize("registro", ["0,5 (6 cotas)", ["x"], {"liga": 1}, {"liga": 1, "texto": ""},
                                      {"texto": "x"}, {"liga": 0, "texto": "x"}, None])
def test_registro_torto_ou_desligado_nao_marca(registro):
    pil = se.extract_structural_measurements(_Extracao({"escalas_misturadas": registro}))["pilares"]
    assert "escalas_misturadas" not in pil


# ── o arquivo inteiro ────────────────────────────────────────────────────────

def _comodos_com_rotulo(msp):
    """Dois cômodos cuja área ESCRITA bate com a medida em polegada: 200×300
    unidades = 5,08 × 7,62 m = 38,71 m²; 300×300 = 58,06 m²."""
    for x, lado, rot in ((5000.0, 200.0, "38,71 m²"), (6000.0, 300.0, "58,06 m²")):
        msp.add_lwpolyline([(x, 0), (x + lado, 0), (x + lado, 300), (x, 300)], close=True,
                           dxfattribs={"layer": "PISO"})
        msp.add_text(rot, dxfattribs={"height": 5, "insert": (x + lado / 2, 150),
                                      "layer": "TEXTO"})


def _arquivo(tmp_path, cotas=((0.5, 6), (1.0, 4)), extra=None):
    """5 pilares de 40×80 unidades em layer de pilar, cabeçalho em polegada e
    cotas automáticas em dois estilos: `cotas` = [(DIMLFAC, quantas)]."""
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 1
    doc.layers.add("PILAR")
    msp = doc.modelspace()
    if extra:
        extra(msp)
    for k in range(5):
        x = 300.0 * k
        msp.add_lwpolyline([(x, 0), (x + 40, 0), (x + 40, 80), (x, 80)], close=True,
                           dxfattribs={"layer": "PILAR"})
    y = 200.0
    for lf, n in cotas:
        nome = "E%g" % lf
        doc.dimstyles.new(nome, dxfattribs={"dimlfac": lf})
        for k in range(n):
            x0 = 60.0 * k
            msp.add_linear_dim(base=(x0, y + 8), p1=(x0, y), p2=(x0 + 40, y),
                               dimstyle=nome).render()
        y += 40.0
    cam = str(tmp_path / "forma.dxf")
    doc.saveas(cam)
    return cam


def _extrai(tmp_path, monkeypatch, valor, **kw):
    if valor is None:
        monkeypatch.delenv(CHAVE, raising=False)
    else:
        monkeypatch.setenv(CHAVE, valor)
    return dx.extract_dxf(_arquivo(tmp_path, **kw))


def _retrato(ex):
    return (len(ex.walls), round(sum(float(w.length) for w in ex.walls), 3),
            round(sum(float(h.area) for h in ex.hatches), 3), len(ex.texts),
            {b.name: b.count for b in ex.blocks}, len(ex.struct_rects))


@pytest.mark.parametrize("valor", [None, "0", "", "sim"])
def test_chave_em_0_o_pilar_segue_medido_e_o_registro_diz(tmp_path, monkeypatch, valor):
    ex = _extrai(tmp_path, monkeypatch, valor)
    reg = ex.metadata["escalas_misturadas"]
    assert reg["liga"] == 0 and reg["texto"] == "0,5 (6 cotas), 1 (4 cotas)", reg
    assert reg["regua"] == "nao-decidiu" and reg["regua"] not in dx._REGUA_QUE_PROVA, reg
    p = ex.to_structured_prompt()
    assert "[MEDIDO] seção 102x203 cm: 5 un" in p and "ESCALAS DIFERENTES" not in p, p


def test_chave_em_1_o_pilar_deixa_de_sair_medido_e_o_resto_fica_igual(tmp_path, monkeypatch):
    a = _extrai(tmp_path, monkeypatch, "0")
    b = _extrai(tmp_path, monkeypatch, "1")
    assert b.metadata["escalas_misturadas"]["liga"] == 1
    assert _retrato(a) == _retrato(b)
    pa, pb = a.to_structured_prompt(), b.to_structured_prompt()
    assert "[REFERÊNCIA] desenho ≈ 102x203 cm (seção NÃO medida): 5 desenhos de pilar" in pb, pb
    assert "[MEDIDO] seção 102x203 cm" not in pb, pb
    # fora do bloco de pilar o prompt é o mesmo
    ia, ib = pa.index("PILARES ("), pb.index("PILARES (")
    assert pa[:ia] == pb[:ib]


def test_CONTROLE_arquivo_de_um_fator_so_nao_muda_nem_ganha_registro(tmp_path, monkeypatch):
    a = _extrai(tmp_path, monkeypatch, "0", cotas=((0.5, 10),))
    b = _extrai(tmp_path, monkeypatch, "1", cotas=((0.5, 10),))
    assert "escalas_misturadas" not in a.metadata and "escalas_misturadas" not in b.metadata
    assert a.to_structured_prompt() == b.to_structured_prompt()
    assert "[MEDIDO] seção" in b.to_structured_prompt()


def test_CONTROLE_com_a_unidade_provada_pelas_cotas_o_arquivo_nao_ganha_registro(tmp_path, monkeypatch):
    monkeypatch.setattr(dx, "_validate_unit_by_dimensions", lambda doc, uf: {
        "status": "validada", "n_cotas": 30, "unidade_nome": "polegada"})
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert ex.metadata.get("regua_cotas_status") == "validada", ex.metadata.get("regua_cotas_status")
    assert "escalas_misturadas" not in ex.metadata
    assert "[MEDIDO] seção 102x203 cm: 5 un" in ex.to_structured_prompt()


def test_CONTROLE_o_rotulo_de_area_que_prova_a_unidade_desliga_a_marca(tmp_path, monkeypatch):
    ex = _extrai(tmp_path, monkeypatch, "1", extra=_comodos_com_rotulo)
    assert ex.metadata.get("unidade_provada_por_rotulo"), sorted(ex.metadata)
    assert ex.metadata["escalas_misturadas"] == {
        "liga": 0, "texto": "0,5 (6 cotas), 1 (4 cotas)", "regua": "provada_por_rotulo"}
    p = ex.to_structured_prompt()
    assert "[MEDIDO] seção 102x203 cm: 5 un" in p and "ESCALAS DIFERENTES" not in p, p
    # 🧪 o mesmo arquivo sem os rótulos segue marcado (é o rótulo que desliga)
    assert _extrai(tmp_path, monkeypatch, "1").metadata["escalas_misturadas"]["liga"] == 1


def test_o_registro_nao_vai_cru_pro_prompt(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        p = _extrai(tmp_path, monkeypatch, valor).to_structured_prompt()
        assert "escalas_misturadas" not in p and "'liga'" not in p and "'regua'" not in p, p


# ── o log, a chave e o selo ──────────────────────────────────────────────────

def test_a_linha_do_log(tmp_path, monkeypatch):
    import main
    ex = _extrai(tmp_path, monkeypatch, "0")
    regua = ex.metadata["escalas_misturadas"]["regua"]
    assert main._escalas_misturadas_resumo(ex) == (
        "liga=0 regua=%s pilares=5 fatores=[0,5 (6 cotas), 1 (4 cotas)]" % regua)
    assert main._escalas_misturadas_resumo(_extrai(tmp_path, monkeypatch, "1")).startswith(
        "liga=1 regua=%s pilares=5 " % regua)
    assert main._escalas_misturadas_resumo(
        _extrai(tmp_path, monkeypatch, "0", cotas=((0.5, 10),))) == ""
    assert main._escalas_misturadas_resumo(None) == ""
    assert main._escalas_misturadas_resumo(object()) == ""


def test_com_a_chave_ligada_a_contagem_nao_serve_de_prova_pro_selo(tmp_path, monkeypatch):
    import main
    assert main._pilares_por_secao(_extrai(tmp_path, monkeypatch, "0")) == {"102x203 cm": 5}
    assert main._pilares_por_secao(_extrai(tmp_path, monkeypatch, "1")) == {}
    # 🧪 CONTROLE: sem mistura, a chave ligada não tira a prova de ninguém
    assert main._pilares_por_secao(
        _extrai(tmp_path, monkeypatch, "1", cotas=((0.5, 10),))) == {"102x203 cm": 5}


def test_a_chave_nasce_desligada_e_e_avaliavel_e_a_etapa_e_diagnostico():
    import main
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert "motor:escalas-misturadas" in main._STAGES_DIAGNOSTICO
    with open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8") as f:
        fonte = f.read()
    assert fonte.count('os.environ.get("%s", "0").strip() == "1"' % CHAVE) == 1
    assert fonte.count(CHAVE) == 2            # a leitura e o comentário que a explica
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        fonte = f.read()
    assert fonte.count('"motor:escalas-misturadas",') == 2, "um no conjunto de stages, um no log"
    assert fonte.count("_escalas_misturadas_resumo(extraction)") == 2, "a função e a chamada no log"
    assert os.environ.get(CHAVE, "0") in ("0", "")
