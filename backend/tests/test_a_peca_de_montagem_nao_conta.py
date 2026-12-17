# -*- coding: utf-8 -*-
"""A PEÇA DE MONTAGEM não entra na contagem de blocos.

🩸 16/12/2026 — planta de pavimento de projeto executivo com o caixilho
desenhado peça por peça, em tamanho real: perfil, guarnição e parafuso, cada um
um bloco, um encostado no outro. 11 tipos e 280 inserções de 1,3 a 8,6 cm
entraram na contagem; a planilha saiu com "parafuso estrutural, 24 un" e uma
porta de 1,3 cm, com selo de confirmado.

🔑 Tamanho sozinho não separa: o ralo de 75 mm é menor que o perfil de 86 mm.
Quem separa é o ENCOSTO. A peça de obra (ralo, luminária, fechadura) fica solta
no desenho; a de montagem só existe junto das outras. A regra olha o TIPO: sai o
bloco em que mais da metade das inserções é miúda (maior lado < 10 cm) e encosta
em inserção miúda de OUTRO tipo. Nasce DESLIGADA (PECA_DE_MONTAGEM_NAO_CONTA):
em 0 só anota, pro log `motor:peca-de-montagem`.

O que NÃO pode mudar: a peça miúda solta, a peça grande encostada na miúda, a
peça repetida lado a lado, o tipo que encosta só de vez em quando, e todo o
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
from dwg_extractor import pecas_de_montagem  # noqa: E402

CHAVE = "PECA_DE_MONTAGEM_NAO_CONTA"
_VAZIO = {"tipos": {}, "minoria": 0}


def _cx(x, y, larg, alt):
    return (x, y, x + larg, y + alt)


def _ins(nome, x, y, larg, alt):
    return (nome, _cx(x, y, larg, alt), (x, y))


def _conjunto(x, y):
    """Perfil 4×3 cm, guarnição 2×2 cm colada à direita e parafuso 8×1 cm em cima."""
    return [_ins("PERFIL", x, y, 0.04, 0.03),
            _ins("GUARNICAO", x + 0.04, y, 0.02, 0.02),
            _ins("PARAFUSO", x + 0.01, y + 0.03, 0.08, 0.01)]


# ── a régua ────────────────────────────────────────�

def test_perfil_guarnicao_e_parafuso_encostados_sao_peca_de_montagem():
    ins = [i for k in range(6) for i in _conjunto(2 + 2 * k, 5)]
    assert pecas_de_montagem(ins, 1.0) == {
        "tipos": {"PERFIL": (6, 6), "GUARNICAO": (6, 6), "PARAFUSO": (6, 6)}, "minoria": 0}


def test_CONTROLE_peca_miuda_solta_fica():
    ralos = [_ins("RALO", 3 + 2 * k, 9, 0.075, 0.075) for k in range(4)]
    ins = [i for k in range(6) for i in _conjunto(2 + 2 * k, 5)] + ralos
    assert "RALO" not in pecas_de_montagem(ins, 1.0)["tipos"]
    # 🧪 e os MESMOS ralos, postos em cima do perfil, passam a ser do conjunto
    em_cima = [_ins("RALO", 2 + 2 * k, 5, 0.075, 0.075) for k in range(4)]
    assert pecas_de_montagem([i for k in range(6) for i in _conjunto(2 + 2 * k, 5)] + em_cima,
                             1.0)["tipos"]["RALO"] == (4, 4)


def test_CONTROLE_peca_grande_encostada_na_miuda_nao_e_montagem():
    # a cuba de 44 cm com a torneira de 9 cm em cima: nenhuma das duas sai
    ins = []
    for k in range(5):
        ins.append(_ins("CUBA", 3 * k, 0, 0.44, 0.44))
        ins.append(_ins("TORNEIRA", 3 * k + 0.2, 0.40, 0.09, 0.04))
    assert pecas_de_montagem(ins, 1.0) == _VAZIO
    # 🧪 a régua mede o TAMANHO: a mesma cuba com 9 cm sai junto com a torneira
    ins = []
    for k in range(5):
        ins.append(_ins("CUBA", 3 * k, 0, 0.09, 0.09))
        ins.append(_ins("TORNEIRA", 3 * k + 0.02, 0.08, 0.09, 0.04))
    assert set(pecas_de_montagem(ins, 1.0)["tipos"]) == {"CUBA", "TORNEIRA"}


def test_o_limite_do_tamanho_e_o_maior_lado_abaixo_de_10_cm():
    def par(lado):
        return [_ins("A", 0, 0, lado, 0.02), _ins("B", 0, 0.02, 0.03, 0.03)]
    assert set(pecas_de_montagem(par(0.099), 1.0)["tipos"]) == {"A", "B"}
    # com 10 cm cravados "A" já não é miúda — e "B" fica sem em quem encostar
    assert pecas_de_montagem(par(0.10), 1.0) == _VAZIO


def test_CONTROLE_a_mesma_peca_lado_a_lado_nao_e_montagem():
    # dicroicas em fila, coladas: é a MESMA peça repetida, não um conjunto
    ins = [_ins("DICROICA", 0.08 * k, 0, 0.08, 0.08) for k in range(10)]
    assert pecas_de_montagem(ins, 1.0) == _VAZIO


def test_decide_por_tipo_e_pela_maioria():
    def caso(encostados, total):
        ins = [_ins("SPOT", 5 * k, 0, 0.07, 0.07) for k in range(total)]
        ins += [_ins("SENSOR", 5 * k + 0.07, 0, 0.03, 0.03) for k in range(encostados)]
        return pecas_de_montagem(ins, 1.0)

    # 1 de 3 spots com um sensor colado: coincidência, o spot fica (e conta na minoria)
    r = caso(1, 3)
    assert "SPOT" not in r["tipos"] and r["tipos"]["SENSOR"] == (1, 1) and r["minoria"] == 1
    # metade exata não é maioria
    assert "SPOT" not in caso(2, 4)["tipos"]
    # 2 de 3: maioria
    assert caso(2, 3)["tipos"]["SPOT"] == (2, 3)


def test_a_maioria_e_sobre_todas_as_insercoes_do_tipo_nao_so_as_miudas():
    # o mesmo bloco em dois tamanhos: 2 pequenos com um sensor colado, 3 grandes soltos
    ins = [_ins("SPOT", 5 * k, 0, 0.07, 0.07) for k in range(2)]
    ins += [_ins("SENSOR", 5 * k + 0.07, 0, 0.03, 0.03) for k in range(2)]
    ins += [_ins("SPOT", 5 * k, 9, 0.50, 0.50) for k in range(3)]
    r = pecas_de_montagem(ins, 1.0)
    assert "SPOT" not in r["tipos"] and r["minoria"] == 1, r
    # 🧪 CONTROLE: com um grande só, os 2 pequenos são a maioria de 3
    assert pecas_de_montagem(ins[:5], 1.0)["tipos"]["SPOT"] == (2, 3)


def test_quem_encosta_sem_chegar_a_metade_so_conta_na_minoria():
    # 3 spots e 3 sensores, UM par colado: nenhum dos dois tipos sai
    ins = [_ins("SPOT", 5 * k, 0, 0.07, 0.07) for k in range(3)]
    ins += [_ins("SENSOR", 5 * k + (0.07 if k == 0 else 1), 0, 0.03, 0.03) for k in range(3)]
    assert pecas_de_montagem(ins, 1.0) == {"tipos": {}, "minoria": 2}


def test_a_folga_do_encosto_e_de_1_cm():
    def par(vao):
        return [_ins("A", 0, 0, 0.04, 0.04), _ins("B", 0.04 + vao, 0, 0.04, 0.04)]
    assert set(pecas_de_montagem(par(0.005), 1.0)["tipos"]) == {"A", "B"}
    assert pecas_de_montagem(par(0.02), 1.0) == _VAZIO
    # na vertical também
    alto = [_ins("A", 0, 0, 0.04, 0.04), _ins("B", 0, 0.045, 0.04, 0.04)]
    assert set(pecas_de_montagem(alto, 1.0)["tipos"]) == {"A", "B"}
    assert pecas_de_montagem([_ins("A", 0, 0, 0.04, 0.04), _ins("B", 0, 0.07, 0.04, 0.04)], 1.0) == _VAZIO
    # encostar num eixo só não basta: alinhadas em x, longe em y
    assert pecas_de_montagem([_ins("A", 0, 0, 0.04, 0.04), _ins("B", 0, 3, 0.04, 0.04)], 1.0) == _VAZIO
    assert pecas_de_montagem([_ins("A", 0, 0, 0.04, 0.04), _ins("B", 3, 0, 0.04, 0.04)], 1.0) == _VAZIO


def test_a_medida_e_em_metros_pelo_fator_do_desenho():
    # o mesmo conjunto desenhado em centímetros
    em_cm = [(n, tuple(v * 100 for v in cx), p) for n, cx, p in _conjunto(2, 5) * 1]
    assert set(pecas_de_montagem(em_cm, 0.01)["tipos"]) == {"PERFIL", "GUARNICAO", "PARAFUSO"}
    # 🧪 lido como metros, o perfil teria 4 m: nada é miúdo
    assert pecas_de_montagem(em_cm, 1.0) == _VAZIO


@pytest.mark.parametrize("x, y", [(0.199, 0.199), (-0.03, -0.02), (-5.21, 7.39), (1234.56, -987.65)])
def test_o_encosto_vale_dos_dois_lados_da_grade_e_em_coordenada_negativa(x, y):
    assert set(pecas_de_montagem(_conjunto(x, y), 1.0)["tipos"]) == {"PERFIL", "GUARNICAO", "PARAFUSO"}


def test_caixa_sem_tamanho_nao_e_peca():
    ins = [_ins("PONTO", 0, 0, 0, 0), _ins("B", 0, 0, 0.03, 0.03)]
    assert pecas_de_montagem(ins, 1.0) == _VAZIO


@pytest.mark.parametrize("fator", [0, None, -1, "x"])
def test_sem_fator_de_unidade_nao_decide_nada(fator):
    assert pecas_de_montagem(_conjunto(0, 0), fator) == _VAZIO


def test_nunca_levanta():
    assert pecas_de_montagem([("A", None, None)], 1.0) == _VAZIO
    assert pecas_de_montagem(None, 1.0) == _VAZIO
    assert pecas_de_montagem([], 1.0) == _VAZIO


# ── no extrator inteiro ────────────────────────────────────────�

def _bloco_retangulo(doc, nome, larg, alt):
    b = doc.blocks.new(nome)
    b.add_lwpolyline([(0, 0), (larg, 0), (larg, alt), (0, alt)], close=True)
    return b


def _doc(com_conjunto=True, prefixo=""):
    """Planta em metros: duas paredes de 18 m, 4 ralos de 7,5 cm soltos, 3 cubas
    de 44 cm e, com `com_conjunto`, 6 conjuntos de perfil + guarnição + parafuso
    (o 1º perfil espelhado). `prefixo` = nome de referência na frente do bloco."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_line((1, 13), (19, 13), dxfattribs={"layer": "PAREDE"})
    msp.add_line((1, 1), (19, 1), dxfattribs={"layer": "PAREDE"})
    _bloco_retangulo(doc, prefixo + "RALO", 0.075, 0.075)
    _bloco_retangulo(doc, prefixo + "CUBA", 0.44, 0.44)
    for k in range(4):
        msp.add_blockref(prefixo + "RALO", (3 + 2 * k, 9), dxfattribs={"layer": "HIDRAULICA"})
    for k in range(3):
        msp.add_blockref(prefixo + "CUBA", (3 + 3 * k, 11), dxfattribs={"layer": "LOUCA"})
    if com_conjunto:
        _bloco_retangulo(doc, prefixo + "PERFIL", 0.04, 0.03)
        _bloco_retangulo(doc, prefixo + "GUARNICAO", 0.02, 0.02)
        _bloco_retangulo(doc, prefixo + "PARAFUSO", 0.08, 0.01)
        for k in range(6):
            x = 2 + 2 * k
            if k == 0:
                # espelhado (extrusão z<0): no OCS o x troca de sinal
                msp.add_blockref(prefixo + "PERFIL", (-(x + 0.04), 5),
                                 dxfattribs={"layer": "CAIXILHO", "extrusion": (0, 0, -1)})
            else:
                msp.add_blockref(prefixo + "PERFIL", (x, 5), dxfattribs={"layer": "CAIXILHO"})
            msp.add_blockref(prefixo + "GUARNICAO", (x + 0.04, 5), dxfattribs={"layer": "CAIXILHO"})
            msp.add_blockref(prefixo + "PARAFUSO", (x + 0.01, 5.03), dxfattribs={"layer": "CAIXILHO"})
    return doc


def _extrai(tmp_path, monkeypatch, valor, **kw):
    if valor is None:
        monkeypatch.delenv(CHAVE, raising=False)
    else:
        monkeypatch.setenv(CHAVE, valor)
    caminho = os.path.join(str(tmp_path), "pavimento.dxf")
    _doc(**kw).saveas(caminho)
    return dx.extract_dxf(caminho)


def _contagem(ex):
    return {b.name: b.count for b in ex.blocks}


def _resto(ex):
    return (round(sum(float(w.length) for w in ex.walls), 2), len(ex.texts),
            round(sum(float(h.area) for h in ex.hatches), 2))


_REGISTRO = {"tipos": 3, "insercoes": 18, "minoria": 0,
             "ex": ["GUARNICAO=6/6", "PARAFUSO=6/6", "PERFIL=6/6"]}


@pytest.mark.parametrize("valor", [None, "0", "", "sim"])
def test_chave_em_0_as_pecas_seguem_contadas_e_o_registro_diz(tmp_path, monkeypatch, valor):
    ex = _extrai(tmp_path, monkeypatch, valor)
    assert _contagem(ex) == {"RALO": 4, "CUBA": 3, "PERFIL": 6, "GUARNICAO": 6, "PARAFUSO": 6}
    assert ex.metadata["pecas_de_montagem"] == dict(_REGISTRO, liga=0)
    assert "montagem" not in ex.blocos_descartados
    assert ex.metadata["procedencia_blocos"]["espelhados"] == {"PERFIL": 1}


def test_chave_em_1_as_pecas_saem_e_o_resto_fica_igual(tmp_path, monkeypatch):
    antes = _extrai(tmp_path, monkeypatch, "0")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert _contagem(ex) == {"RALO": 4, "CUBA": 3}
    assert ex.metadata["pecas_de_montagem"] == dict(_REGISTRO, liga=1)
    assert ex.blocos_descartados["montagem"] == 18
    # o que não é bloco não muda
    assert _resto(ex) == _resto(antes) == (36.0, 0, 0.0)
    # e o nome que saiu não fica nos registros que o prompt lê
    assert "espelhados" not in (ex.metadata.get("procedencia_blocos") or {})
    p = ex.to_structured_prompt()
    assert "RALO" in p and "CUBA" in p
    for nome in ("PERFIL", "GUARNICAO", "PARAFUSO"):
        assert nome not in p, nome
    # 🧪 CONTROLE: com a chave em 0 os três estão lá
    p0 = antes.to_structured_prompt()
    assert all(nome in p0 for nome in ("PERFIL", "GUARNICAO", "PARAFUSO"))


def test_CONTROLE_arquivo_sem_conjunto_nao_muda_nem_ganha_registro(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        ex = _extrai(tmp_path, monkeypatch, valor, com_conjunto=False)
        assert _contagem(ex) == {"RALO": 4, "CUBA": 3}, valor
        assert "pecas_de_montagem" not in ex.metadata, valor
        assert "montagem" not in ex.blocos_descartados, valor


def test_so_minoria_o_registro_sai_e_nada_e_tirado(tmp_path, monkeypatch):
    def doc():
        d = _doc(com_conjunto=False)
        _bloco_retangulo(d, "SENSOR", 0.03, 0.03)
        # um sensor colado no 1º dos 4 ralos, outros dois soltos
        for x, y in ((3.075, 9), (15, 5), (17, 5)):
            d.modelspace().add_blockref("SENSOR", (x, y), dxfattribs={"layer": "ELETRICA"})
        return d

    for valor in ("0", "1"):
        monkeypatch.setenv(CHAVE, valor)
        caminho = os.path.join(str(tmp_path), "minoria.dxf")
        doc().saveas(caminho)
        ex = dx.extract_dxf(caminho)
        assert _contagem(ex) == {"RALO": 4, "CUBA": 3, "SENSOR": 3}, valor
        assert ex.metadata["pecas_de_montagem"] == {
            "liga": int(valor), "tipos": 0, "insercoes": 0, "minoria": 2, "ex": []}, valor
        assert "montagem" not in ex.blocos_descartados, valor


def test_o_registro_nao_vai_cru_pro_prompt(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        ex = _extrai(tmp_path, monkeypatch, valor)
        assert "pecas_de_montagem" not in ex.to_structured_prompt(), valor
    # 🧪 CONTROLE: sem a lista que tira o registro do prompt, ele aparece
    monkeypatch.setattr(dx.DXFExtraction, "_METADADOS_FORA_DO_PROMPT", frozenset())
    assert "pecas_de_montagem" in ex.to_structured_prompt()


def test_a_peca_que_veio_de_dentro_da_planta_aberta_sai_tambem_do_registro_de_contados(tmp_path, monkeypatch):
    # com a planta aberta o bloco conta pelo nome sem o prefixo da referência
    monkeypatch.setattr(dx, "abrir_planta_em_bloco", lambda doc: {"liga": 1, "abertos": 1})
    antes = _extrai(tmp_path, monkeypatch, "0", prefixo="base$0$")
    assert _contagem(antes) == {"RALO": 4, "CUBA": 3, "PERFIL": 6, "GUARNICAO": 6, "PARAFUSO": 6}
    assert set(antes.metadata["dinamicos_contados"]) == {"RALO", "CUBA", "PERFIL", "GUARNICAO", "PARAFUSO"}
    ex = _extrai(tmp_path, monkeypatch, "1", prefixo="base$0$")
    assert _contagem(ex) == {"RALO": 4, "CUBA": 3}
    assert set(ex.metadata["dinamicos_contados"]) == {"RALO", "CUBA"}


# ── no log e na avaliação ────────────────────────────────────────

def test_a_linha_do_log(tmp_path, monkeypatch):
    import main
    ex = _extrai(tmp_path, monkeypatch, "0")
    assert main._peca_de_montagem_resumo(ex) == (
        "liga=0 tipos=3 insercoes=18 minoria=0 ex=[GUARNICAO=6/6; PARAFUSO=6/6; PERFIL=6/6]")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert main._peca_de_montagem_resumo(ex).startswith("liga=1 tipos=3 insercoes=18 ")
    # sem o caso não há linha
    assert main._peca_de_montagem_resumo(_extrai(tmp_path, monkeypatch, "0", com_conjunto=False)) == ""
    assert main._peca_de_montagem_resumo(None) == ""
    assert main._peca_de_montagem_resumo(object()) == ""


def test_a_chave_nasce_desligada_e_e_avaliavel_e_a_etapa_e_diagnostico():
    import main
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert "motor:peca-de-montagem" in main._STAGES_DIAGNOSTICO
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        fonte = f.read()
    assert fonte.count('"motor:peca-de-montagem",') == 2, "um no conjunto de stages, um no log"
    assert fonte.count("_peca_de_montagem_resumo(extraction)") == 2, "a função e a chamada no log"
    assert os.environ.get(CHAVE, "0") in ("0", "")
