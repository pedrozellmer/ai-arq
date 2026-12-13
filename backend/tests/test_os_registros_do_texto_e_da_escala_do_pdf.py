# -*- coding: utf-8 -*-
"""Dois registros de PDF, só log (13/12/2026).

1. `motor:texto-alem-do-corte` — o leitor de PDF manda para a IA os primeiros
   3.000 caracteres do texto da página. Numa prancha de fundação com 11.201
   caracteres a legenda de quantidades ficava perto do fim. O registro diz
   quanto ficou de fora e o que há nesse resto.
2. `pdfvec:sem-escala` — quando o carimbo diz "escalas indicadas" e a busca ao
   lado de cada vista volta vazia, a linha do log passa a levar de onde veio
   cada leitura, quantas vistas foram ao modelo e os rótulos "ESC 1:N" do
   texto da página inteira.

Nenhum dos dois muda o que a IA recebe nem a escala que o motor adota — é o
que a segunda metade deste arquivo prova.
"""
import ast
import io
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)

import engine_rules as er  # noqa: E402
import pdf_vector  # noqa: E402
import pdfvec_escala_por_vista as epv  # noqa: E402


def _fonte(nome):
    return io.open(os.path.join(_BACKEND, nome), encoding="utf-8").read()


# ── 1. o texto além do corte ──────────────────────────────────────────────
def test_texto_que_cabe_nao_registra():
    assert er.texto_alem_do_corte("") is None
    assert er.texto_alem_do_corte(None) is None
    assert er.texto_alem_do_corte("x" * 3000) is None


def test_o_que_ficou_de_fora_e_contado():
    corpo = "PLANTA DE FUNDACAO " * 200                       # 3.800 caracteres
    resto = ("\nLEGENDA\nESTACA HELICE D=40 QUANT. 75\nESTACA HELICE D=50 QTD 12\n"
             "TOTAL 87\nQUADRO DE AREAS 123,45 m²\n")
    r = er.texto_alem_do_corte(corpo[:3000] + resto)
    assert r["total"] == 3000 + len(resto) and r["alem"] == len(resto)
    assert r["palavras"] == {"legenda": 1, "quant": 2, "total": 1, "quadro": 1, "m2": 1}
    # 40, 75, 50, 12, 87 e 123,45 — o número com vírgula conta uma vez
    assert r["numeros"] == 6


def test_so_conta_o_que_esta_depois_do_corte():
    antes = ("LEGENDA QUANT. 75 TOTAL " * 200)[:3000]
    r = er.texto_alem_do_corte(antes + " cotas sem nada disso " * 4)
    assert r["palavras"] == {} and r["numeros"] == 0


def test_o_corte_do_registro_e_o_corte_que_o_leitor_usa():
    """O registro só diz a verdade enquanto o número for o do leitor."""
    assert er.CORTE_DO_TEXTO_DA_PAGINA_PARA_A_IA == 3000
    analyzer = _fonte("analyzer.py")
    assert analyzer.count("{_corpo[:3000]}{_medicao}") == 1, (
        "o corte do texto da página mudou no leitor: acerte "
        "CORTE_DO_TEXTO_DA_PAGINA_PARA_A_IA junto")


def test_CONTROLE_outro_corte_muda_a_conta():
    t = "a" * 100 + " QUANT 5 " + "b" * 100
    assert er.texto_alem_do_corte(t, corte=50)["palavras"] == {"quant": 1}
    assert er.texto_alem_do_corte(t, corte=150)["palavras"] == {}


# ── 2. os rótulos de escala da página ─────────────────────────────────────
def test_rotulos_com_a_palavra_os_mais_frequentes_primeiro():
    texto = "ESC/ 1:50 viga V1 ESC/ 1:25 ESC. 1:50 ESCALA 1/100 esc 1:50 3:1 1:20"
    assert epv.rotulos_de_escala(texto) == {50: 3, 25: 1, 100: 1}
    assert list(epv.rotulos_de_escala(texto)) == [50, 25, 100]


def test_razao_solta_nao_e_rotulo_e_texto_vazio_da_vazio():
    assert epv.rotulos_de_escala("traço 1:3 e detalhe 1:20") == {}
    assert epv.rotulos_de_escala("") == {} and epv.rotulos_de_escala(None) == {}


def test_os_rotulos_cabem_em_quatro():
    texto = " ".join("ESC 1:%d" % d for d in (10, 20, 25, 50, 75, 100, 200))
    assert len(epv.rotulos_de_escala(texto)) == 4


def test_o_rastro_leva_os_rotulos_so_quando_foram_procurados():
    base = {"indicadas": True, "escala_por_vista": {"por_vista": [None, None], "n_vistas": 2}}
    assert pdf_vector.rastro_da_escala_por_vista(base) == {"n": 2, "lidas": [None, None]}
    com = {"indicadas": True, "escala_por_vista": {
        "por_vista": [None, None], "n_vistas": 2, "fonte": [None, None],
        "vision_pediu": 2, "rotulos_na_pagina": {50: 12, 25: 3}}}
    assert pdf_vector.rastro_da_escala_por_vista(com) == {
        "n": 2, "lidas": [None, None], "fonte": [None, None], "pagou": 2,
        "rotulos": {50: 12, 25: 3}}
    # procurou e a folha não tem rótulo: o vazio também é resposta
    com["escala_por_vista"]["rotulos_na_pagina"] = {}
    assert pdf_vector.rastro_da_escala_por_vista(com)["rotulos"] == {}


def test_a_linha_do_log_leva_fonte_pagou_e_rotulos_antes_das_cotas():
    import main
    vm = {"skip": "sem escala (viewport, carimbo nem cota)", "indicadas": True,
          "escala_por_vista": {"por_vista": [None, None], "n_vistas": 2,
                               "fonte": [None, None], "vision_pediu": 2,
                               "rotulos_na_pagina": {50: 12, 25: 3}},
          "cotas_derivacao": {"votos": 14, "confianca": 0.29}, "secs": 3.1}
    tipo, det = main._saida_do_filho_pdfvec(0, vm)
    assert tipo == "sem_escala"
    assert ("vista=n=2 lidas=[None, None] fonte=[None, None] pagou=2 "
            "rotulos={50: 12, 25: 3} cotas=") in det, det


def test_CONTROLE_sem_os_campos_a_linha_do_log_e_a_de_antes():
    import main
    vm = {"skip": "sem escala (viewport, carimbo nem cota)", "indicadas": True,
          "escala_por_vista": {"por_vista": [None], "n_vistas": 1},
          "secs": 1.0}
    _tipo, det = main._saida_do_filho_pdfvec(0, vm)
    assert "vista=n=1 lidas=[None] cotas=-" in det, det


# ── nada muda: nem a escala, nem o que a IA recebe ────────────────────────
def _corpo_da_funcao(fonte, nome):
    arvore = ast.parse(fonte)
    for no in ast.walk(arvore):
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) and no.name == nome:
            return ast.get_source_segment(fonte, no)
    raise AssertionError("não achei " + nome)


def test_os_rotulos_da_pagina_nao_escolhem_escala():
    """O bloco do registro mora no `else` de "achou escala pela vista" e não
    atribui `den` nem `scale_src`."""
    fonte = _fonte("pdf_vector.py")
    i = fonte.index("rotulos_na_pagina\"] = rotulos_de_escala(")
    ini = fonte.rindex("            else:", 0, i)
    fim = fonte.index("        except Exception as e:", i)
    bloco = fonte[ini:fim]
    assert "den =" not in bloco and "scale_src" not in bloco, bloco
    assert fonte[:ini].rstrip().endswith('out["scale_src"] = "vista"')


def test_o_leitor_de_pdf_nao_usa_o_registro():
    """`texto_alem_do_corte` e os rótulos não entram no leitor que monta o
    pedido para a IA."""
    analyzer = _fonte("analyzer.py")
    for nome in ("texto_alem_do_corte", "rotulos_de_escala", "rotulos_na_pagina",
                 "texto-alem-do-corte"):
        assert nome not in analyzer, nome
    main = _fonte("main.py")
    assert main.count("texto_alem_do_corte(") == 1
    assert main.count("rotulos_na_pagina") == 0
    # o texto que segue para a IA continua sendo o de antes
    assert main.count("text = _texto_inteiro[:6000]") == 1
    assert main.count("text_content=text[:5000] + _vet_secao") == 1


def test_o_registro_esta_na_lista_de_diagnostico():
    main = _fonte("main.py")
    i = main.index("_STAGES_DIAGNOSTICO = frozenset({")
    assert '"motor:texto-alem-do-corte"' in main[i:main.index("})", i)]
    assert main.count('"motor:texto-alem-do-corte"') == 2          # a lista e o log


def test_o_registro_tem_try_proprio_no_laco_de_pdf():
    main = _fonte("main.py")
    i = main.index("_alem = texto_alem_do_corte(_texto_inteiro)")
    depois = main[i:i + 2500]
    assert "try:" in main[i - 200:i], main[i - 200:i]
    assert "except Exception as _ealem:" in depois
    assert depois.index("except Exception as _ealem:") < depois.index("del _texto_inteiro")


@pytest.mark.parametrize("texto, esperado", [
    ("12 estacas", 1), ("D=40cm", 0), ("1.234,56 m²", 1), ("V12a", 0), ("3 x 4", 2),
])
def test_o_que_conta_como_numero(texto, esperado):
    assert len(er._RE_NUMERO_NO_TEXTO.findall(texto)) == esperado


# ── a página de verdade: o registro entra e a escala não muda ─────────────
def _pdf(tmp_path, rotulos=("ESCALA 1 : 75",)):
    """Folha A3 com uma planta de linhas, título e os rótulos embaixo (pikepdf,
    como nos outros guardas de PDF)."""
    pikepdf = pytest.importorskip("pikepdf")
    pdf = pikepdf.Pdf.new()
    pg = pdf.add_blank_page(page_size=(1191, 842))
    pg.Resources = pikepdf.Dictionary(Font=pikepdf.Dictionary(F1=pikepdf.Dictionary(
        Type=pikepdf.Name.Font, Subtype=pikepdf.Name.Type1, BaseFont=pikepdf.Name.Helvetica)))
    conteudo = (b"2 w 200 342 m 700 342 l S 700 342 m 700 642 l S 700 642 m 200 642 l S "
                b"200 642 m 200 342 l S 450 342 m 450 642 l S "
                b"BT /F1 12 Tf 300 302 Td (PLANTA DO APARTAMENTO) Tj ET ")
    for i, r in enumerate(rotulos):
        conteudo += (b"BT /F1 9 Tf 320 %d Td (" % (282 - 14 * i)) + r.encode("latin-1") + b") Tj ET "
    pg.Contents = pdf.make_stream(conteudo)
    p = str(tmp_path / "folha.pdf")
    pdf.save(p)
    return p


def _indicadas(monkeypatch, da_vista):
    import pdfvec_carimbo
    monkeypatch.setattr(pdfvec_carimbo, "read_carimbo_scale",
                        lambda *a, **k: {"main_scale": None, "declared_scales": [], "indicadas": True})
    monkeypatch.setattr(epv, "read_view_scales", lambda *a, **k: dict(da_vista))
    monkeypatch.setitem(sys.modules, "fitz", None)


def test_a_busca_vazia_grava_os_rotulos_da_pagina_e_segue_sem_escala(tmp_path, monkeypatch):
    _indicadas(monkeypatch, {"main_scale": None, "por_vista": [None], "n_vistas": 1,
                             "fonte_da_escala": [None], "vision_pediu": 1})
    out = pdf_vector._measure_page(
        _pdf(tmp_path, ("ESCALA 1 : 75", "ESC. 1:25", "ESCALA 1:75")), 0, "sem-chave")
    assert out["escala_por_vista"]["rotulos_na_pagina"] == {75: 2, 25: 1}, out.get("escala_por_vista")
    assert out.get("scale") is None and out.get("scale_src") is None, (
        "o registro não pode escolher a escala")
    assert pdf_vector.rastro_da_escala_por_vista(out) == {
        "n": 1, "lidas": [None], "fonte": [None], "pagou": 1, "rotulos": {75: 2, 25: 1}}


def test_folha_sem_rotulo_grava_o_vazio(tmp_path, monkeypatch):
    _indicadas(monkeypatch, {"main_scale": None, "por_vista": [None], "n_vistas": 1})
    out = pdf_vector._measure_page(_pdf(tmp_path, ()), 0, "sem-chave")
    assert out["escala_por_vista"]["rotulos_na_pagina"] == {}
    assert out.get("scale") is None


def test_CONTROLE_quando_a_vista_le_a_escala_nao_ha_registro(tmp_path, monkeypatch):
    _indicadas(monkeypatch, {"main_scale": 50, "por_vista": [50], "n_vistas": 1})
    out = pdf_vector._measure_page(_pdf(tmp_path), 0, "sem-chave")
    assert out.get("scale_src") == "vista" and out.get("scale") == 50
    assert "rotulos_na_pagina" not in out["escala_por_vista"]
