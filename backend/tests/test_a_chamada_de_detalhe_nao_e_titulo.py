# -*- coding: utf-8 -*-
"""A CHAMADA de detalhe escrita sobre a planta não é o título da planta.

🩸 08/12/2026 — projeto de elétrica e iluminação de um prédio, exportado do
ArchiCAD: cada planta de pavimento traz as chamadas "DET. 01", "DET. 04"…
repetidas dezenas de vezes (uma por cômodo-tipo), e todo texto do arquivo tem a
MESMA altura. As chamadas eram os únicos "títulos com tipo" da janela: ela virou
'fora' e a planta inteira saiu da conta — de 3.051 blocos sobraram 73, e os
pontos elétricos, interruptores e luminárias foram junto.

🔑 Título se escreve uma vez; chamada se repete. A regra só vale quando TODOS os
candidatos a título são marca curta de detalhe e a mesma marca aparece 3 vezes
ou mais. Nasce DESLIGADA (CHAMADA_DE_DETALHE_NAO_E_TITULO): em 0 só anota.

A chamada sai do título e SÓ: a janela fica como a que não tem título no modelo,
e o título do PAPEL segue dizendo o que ela é (planta, com os andares; ou
detalhe, e aí ela sai mesmo).

O que NÃO pode mudar: a folha de detalhes de verdade (uma marca por desenho), a
janela de título descritivo e a que mistura os dois.
"""
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import chamadas_de_detalhe  # noqa: E402
from test_a_leitura_por_folha import _viewport  # noqa: E402

CHAVE = "CHAMADA_DE_DETALHE_NAO_E_TITULO"
_PLANTA_COM_CHAMADAS = ["DET. 01"] * 5 + ["DET. 04"] * 2
_FOLHA_DE_DETALHES = ["DET. 01", "DET. 02", "DET. 03"]


# ── a régua ──────────────────────────────────────────────────────────────────

def test_a_chamada_repetida_e_resumida_da_mais_repetida_pra_menos():
    assert chamadas_de_detalhe(_PLANTA_COM_CHAMADAS) == "DET. 01×5 | DET. 04×2"


@pytest.mark.parametrize("marca", ["DET. 01", "det.03", "DETALHE 4", "Det. A", "DET 12B", "DET-7", "DET. Nº 3"])
def test_as_formas_de_marca_curta(marca):
    assert chamadas_de_detalhe([marca] * 3), marca


def test_CONTROLE_folha_de_detalhes_uma_marca_por_desenho_nao_e_chamada():
    assert chamadas_de_detalhe(_FOLHA_DE_DETALHES) == ""
    assert chamadas_de_detalhe(["DET. 01", "DET. 01", "DET. 02"]) == ""     # 2× ainda é pouco
    # 🧪 e a mesma lista com a 3ª repetição passa (a régua mede a repetição)
    assert chamadas_de_detalhe(["DET. 01", "DET. 01", "DET. 01", "DET. 02"])


@pytest.mark.parametrize("titulo", ["DETALHE DA BANCADA", "DETALHES", "DETALHAMENTO", "DET. BANHEIRO 01",
                                    "ESQUEMA VERTICAL", "DETALHE 1234"])
def test_CONTROLE_titulo_descritivo_nunca_e_chamada(titulo):
    assert chamadas_de_detalhe([titulo] * 5) == "", titulo
    # e UM descritivo no meio das chamadas desarma tudo: a janela tem título
    assert chamadas_de_detalhe(_PLANTA_COM_CHAMADAS + [titulo]) == "", titulo


def test_vazio_nao_quebra():
    assert chamadas_de_detalhe([]) == "" and chamadas_de_detalhe(None) == ""


# ── na janela ────────────────────────────────────────────────────────────────

def _doc(titulos, soltos=("TOMADA 20A", "h=1,10m", "ELEVADOR"), pecas=6, h=0.25):
    """Uma folha com UMA janela (0..20 × 0..15). Todo texto com a MESMA altura,
    como no arquivo do caso; `pecas` blocos e uma parede dentro da janela."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i, t in enumerate(list(titulos) + list(soltos)):
        msp.add_text(t, dxfattribs={"height": h, "insert": (1 + 2.3 * (i % 8), 2 + 2.5 * (i // 8))})
    blk = doc.blocks.new("PONTO")
    blk.add_circle((0, 0), 0.05)
    for k in range(pecas):
        msp.add_blockref("PONTO", (2 + 2.5 * k, 11), dxfattribs={"layer": "PTO-ELETRICA"})
    msp.add_line((1, 13), (19, 13), dxfattribs={"layer": "PAREDE"})
    _viewport(doc.layouts.new("F1"), (0, 0, 20, 15))
    return doc


def _folha(titulos, liga, **kw):
    (f,) = dx.mapa_de_folhas(_doc(titulos, **kw), liga)["folhas"]
    return f


def test_chave_em_0_a_janela_segue_fora_e_so_anota():
    f = _folha(_PLANTA_COM_CHAMADAS, False)
    assert f["tipo"] == "fora", f
    assert f["chamada_de_detalhe"] == "liga=0 DET. 01×5 | DET. 04×2", f
    assert not f.get("chamada_aplicada") and not f.get("sem_titulo_de_proposito"), f
    # o padrão do parâmetro é DESLIGADO
    (g,) = dx.mapa_de_folhas(_doc(_PLANTA_COM_CHAMADAS))["folhas"]
    assert g["tipo"] == "fora" and g["chamada_de_detalhe"].startswith("liga=0 "), g


def test_chave_em_1_a_planta_fica_sem_tipo():
    f = _folha(_PLANTA_COM_CHAMADAS, True)
    assert f["tipo"] == "" and f["titulo"] == "", f
    assert f["chamada_de_detalhe"] == "liga=1 DET. 01×5 | DET. 04×2", f
    assert f.get("chamada_aplicada"), f
    # 🪤 não é "sem título de propósito": isso calaria o papel (ver abaixo)
    assert not f.get("sem_titulo_de_proposito"), f


def test_CONTROLE_folha_de_detalhes_segue_fora_com_a_chave():
    f = _folha(_FOLHA_DE_DETALHES, True)
    assert f["tipo"] == "fora" and not f.get("chamada_de_detalhe"), f


def test_CONTROLE_titulo_descritivo_com_chamadas_segue_fora_com_a_chave():
    f = _folha(["DETALHE DA BANCADA"] + _PLANTA_COM_CHAMADAS, True)
    assert f["tipo"] == "fora" and not f.get("chamada_de_detalhe"), f


def test_CONTROLE_chamada_em_letra_pequena_nunca_foi_titulo():
    # a legenda com letra maior que a chamada: a chamada nem é candidata
    doc = _doc(_PLANTA_COM_CHAMADAS, h=0.1)
    doc.modelspace().add_text("OBSERVAÇÕES GERAIS", dxfattribs={"height": 0.3, "insert": (3, 9)})
    (f,) = dx.mapa_de_folhas(doc, True)["folhas"]
    assert f["tipo"] == "" and not f.get("chamada_de_detalhe"), f


def test_com_a_chave_a_busca_pelo_titulo_no_modelo_nao_roda(monkeypatch):
    # 🪤 sem tipo em janela nenhuma, o plano B procura os desenhos pelo título no
    # modelo — e acharia as MESMAS chamadas, recortando a planta em volta delas
    chamadas = []

    def _espia(msp, caixa=None):
        chamadas.append(caixa)
        return [{"folha": "modelo", "titulo": "DET. 01", "tipo": "fora", "andares": 1,
                 "como": "", "caixa": (0, 0, 5, 5)}]

    monkeypatch.setattr(dx, "_desenhos_no_modelo", _espia)
    m = dx.mapa_de_folhas(_doc(_PLANTA_COM_CHAMADAS), True)
    assert not chamadas and m.get("origem", "") != "modelo", (chamadas, m.get("origem"))
    assert [f["tipo"] for f in m["folhas"]] == [""], m["folhas"]
    # 🧪 CONTROLE do espião: a janela sem título nenhum CAI no plano B
    m2 = dx.mapa_de_folhas(_doc([]), True)
    assert len(chamadas) == 1 and m2.get("origem") == "modelo", (chamadas, m2.get("origem"))


# ── o título do PAPEL segue valendo ──────────────────────────────────────────

def _com_papel(titulo_no_papel, liga):
    """A janela de chamadas com um título escrito no papel, logo abaixo dela."""
    doc = _doc(_PLANTA_COM_CHAMADAS)
    doc.layouts.get("F1").add_text(titulo_no_papel, dxfattribs={"height": 5, "insert": (105, 65)})
    (f,) = dx.mapa_de_folhas(doc, liga)["folhas"]
    return f


def test_com_a_chave_o_papel_diz_que_e_planta_e_quantos_andares():
    f = _com_papel("PLANTA BAIXA 2º AO 5º PAVIMENTO", True)
    assert f["tipo"] == "planta" and f.get("titulo_no_papel"), f
    assert f["andares"] == 4, f
    assert f["chamada_de_detalhe"].startswith("liga=1 "), f
    # 🧪 CONTROLE: com a chave em 0 a MESMA folha segue fora, pela chamada
    g = _com_papel("PLANTA BAIXA 2º AO 5º PAVIMENTO", False)
    assert g["tipo"] == "fora" and not g.get("titulo_no_papel"), g


def test_CONTROLE_com_a_chave_o_papel_que_diz_detalhe_mantem_a_janela_fora():
    f = _com_papel("DETALHES GERAIS", True)
    assert f["tipo"] == "fora" and f["titulo"] == "DETALHES GERAIS", f


def _quatro_janelas(liga):
    """Folha com convenção (3 cortes titulados embaixo): a 1ª janela é a planta
    de chamadas, com "PLANTA BAIXA - TÉRREO" no papel."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    lay = doc.layouts.new("F1")
    for k in range(4):
        x0 = 40.0 * k
        if k == 0:
            for i, t in enumerate(_PLANTA_COM_CHAMADAS):
                msp.add_text(t, dxfattribs={"height": 0.25, "insert": (x0 + 1 + 2.3 * i, 2)})
        msp.add_line((x0 + 1, 1), (x0 + 18, 1))
        cx = 150 + 250 * k
        _viewport(lay, (x0, 0, x0 + 20, 15), centro_papel=(cx, 150))
        lay.add_text("PLANTA BAIXA - TÉRREO" if k == 0 else "CORTE %s" % ("AA", "BB", "CC")[k - 1],
                     dxfattribs={"height": 5, "insert": (cx - 95, 65)})
    return sorted(dx.mapa_de_folhas(doc, liga)["folhas"], key=lambda f: f["caixa"][0])[0]


def test_CONTROLE_na_folha_com_convencao_o_papel_ja_vencia_e_a_chave_nao_piora():
    # 🩸 a 1ª versão deste conserto calava o papel com a chave ligada: esta
    # janela, que HOJE é planta, ficaria sem tipo
    hoje, ligada = _quatro_janelas(False), _quatro_janelas(True)
    assert hoje["tipo"] == "planta" and hoje.get("papel_venceu_modelo"), hoje
    assert ligada["tipo"] == "planta" and ligada.get("titulo_no_papel"), ligada
    assert hoje["titulo"] == ligada["titulo"] == "PLANTA BAIXA - TÉRREO", (hoje, ligada)
    # e a anotação existe nos dois: é o TIPO ao lado dela que diz o alcance
    assert hoje["chamada_de_detalhe"].startswith("liga=0 "), hoje


# ── no extrator inteiro ──────────────────────────────────────────────────────

def _arquivo(tmp_path, titulos=_PLANTA_COM_CHAMADAS):
    caminho = os.path.join(str(tmp_path), "pavimento.dxf")
    _doc(titulos).saveas(caminho)
    return caminho


def test_chave_em_0_a_planta_sai_da_conta_como_hoje_e_o_log_diz(tmp_path, monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert ex.folhas.get("aplicada"), ex.folhas
    assert sum(b.count for b in ex.blocks if b.name == "PONTO") == 0, [(b.name, b.count) for b in ex.blocks]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "fora" and d["chamada"] == "liga=0 DET. 01×5 | DET. 04×2", d
    import main
    linha = main._leitura_por_folha_resumo(ex)
    # o tipo que a janela teve vai na frente: "fora:" é o alcance da chave
    assert "chamada_de_detalhe=[fora:liga=0 DET. 01×5 | DET. 04×2]" in linha, linha
    # o registro não vai pro prompt
    p = ex.to_structured_prompt()
    assert "liga=0" not in p and "×5" not in p


def test_chave_em_1_a_planta_fica_na_conta(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert not ex.folhas.get("aplicada"), ex.folhas
    assert sum(b.count for b in ex.blocks if b.name == "PONTO") == 6, [(b.name, b.count) for b in ex.blocks]
    (d,) = ex.folhas["desenhos_lista"]
    assert d["tipo"] == "" and d["chamada"].startswith("liga=1 DET. 01×5"), d
    import main
    assert "chamada_de_detalhe=[-:liga=1 DET. 01×5" in main._leitura_por_folha_resumo(ex)


def test_CONTROLE_folha_de_detalhes_sai_da_conta_com_ou_sem_a_chave(tmp_path, monkeypatch):
    for valor in ("0", "1"):
        monkeypatch.setenv(CHAVE, valor)
        ex = dx.extract_dxf(_arquivo(tmp_path, _FOLHA_DE_DETALHES))
        assert sum(b.count for b in ex.blocks if b.name == "PONTO") == 0, valor
        (d,) = ex.folhas["desenhos_lista"]
        assert d["tipo"] == "fora" and "chamada" not in d, (valor, d)
        import main
        assert "chamada_de_detalhe" not in main._leitura_por_folha_resumo(ex), valor


def test_a_chave_nasce_desligada_e_e_avaliavel():
    import main
    with open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8") as f:
        src = f.read()
    assert 'os.environ.get("%s", "0") == "1"' % CHAVE in src
    assert CHAVE in main._CHAVES_AVALIAVEIS
