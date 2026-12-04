# -*- coding: utf-8 -*-
"""A unidade que o cliente confirma na tela só vira medida se o desenho fechar.

📏 04/12/2026 — em 90 dias, 66 projetos de cliente tiveram a unidade decidida
por PALPITE (plausibilidade): nada daquelas pranchas sai medido, e reenviar
com a unidade corrigida no CAD deu certo em 1 de 8. A tela passa a perguntar
"em que unidade você desenhou?" e reprocessa com a resposta.

🔑 Decisão do Pedro (04/12): a resposta não é prova sozinha. A prancha só
sai sem a ressalva de escala se, NA UNIDADE DITA, a parede (espessura 5–35 cm)
E o texto (letra de 5 cm a 1 m) fecharem. Medido em 49 arquivos de cliente:
16 passariam. Senão segue estimado e o alerta diz o que não fechou.
Chave da tela/rota: PERGUNTA_UNIDADE_NA_TELA (nasce 0).
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import WallSegment  # noqa: E402
from engine_rules import extraction_has_quality_caveat  # noqa: E402


@pytest.fixture(autouse=True)
def _sem_resposta(monkeypatch):
    monkeypatch.delenv("UNIDADE_DO_CLIENTE", raising=False)
    monkeypatch.delenv("PERGUNTA_UNIDADE_NA_TELA", raising=False)


# ── a resposta que chega ao extrator ─────────────────────────────────────────
@pytest.mark.parametrize("valor, fator", [
    ("1", 1.0), ("1.0", 1.0), (" 0.01 ", 0.01), ("0.001", 0.001), ("0.1", 0.1),
    ("", None), ("0", None), ("0.5", None), ("abc", None), ("0.0254", None)])
def test_so_metro_dm_cm_mm_valem(monkeypatch, valor, fator):
    monkeypatch.setenv("UNIDADE_DO_CLIENTE", valor)
    assert dx.unidade_do_cliente() == fator


# ── a conferência física ─────────────────────────────────────────────────────
def _paredes(esp, n=30):
    ws = []
    for i in range(n):
        y = i * 4.0
        ws.append(WallSegment(layer="PAREDE", length=4.0, start=(0, y), end=(4.0, y)))
        ws.append(WallSegment(layer="PAREDE", length=4.0, start=(0, y + esp), end=(4.0, y + esp)))
    return ws


def test_parede_e_texto_fecham_em_metro():
    c = dx.conferencia_fisica_da_unidade(_paredes(0.15), 1.0, (100, 0.15))
    assert c["ok"] and c["parede_ok"] and c["texto_ok"]


def test_CONTROLE_o_mesmo_desenho_em_centimetro_nao_fecha():
    c = dx.conferencia_fisica_da_unidade(_paredes(0.15), 0.01, (100, 0.15))
    assert not c["ok"] and not c["parede_ok"] and not c["texto_ok"]
    assert "5 e 35 cm" in c["porque"] and "letra" in c["porque"]


def test_sem_parede_nao_confirma_mesmo_com_texto_bom():
    # regra rígida (Pedro, 04/12): o texto sozinho não basta
    c = dx.conferencia_fisica_da_unidade([], 1.0, (100, 0.15))
    assert c["texto_ok"] and not c["ok"]
    assert "não tem parede" in c["porque"]


def test_sem_texto_nao_confirma_mesmo_com_parede_boa():
    c = dx.conferencia_fisica_da_unidade(_paredes(0.15), 1.0, (3, 0.15))
    assert c["parede_ok"] and not c["ok"]
    assert "pouco texto" in c["porque"]


def test_parede_fina_demais_nao_confirma():
    c = dx.conferencia_fisica_da_unidade(_paredes(0.015), 1.0, (100, 0.15))
    assert not c["parede_ok"] and not c["ok"]


# ── a prancha inteira ────────────────────────────────────────────────────────
def _desenho(tmp_path, insunits=4, n_textos=40, nome="d.dxf", linha_longa=0.0):
    """Cabeçalho em mm, desenho em metro: a plausibilidade chuta metro."""
    import ezdxf
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = insunits
    doc.layers.add("PAREDE")
    msp = doc.modelspace()
    for i in range(6):
        for j in range(5):
            x, y = i * 5.0, j * 4.0
            for a, b in (((x, y), (x + 4.0, y)), ((x, y + .15), (x + 4.0, y + .15)),
                         ((x, y), (x, y + 3.0)), ((x + .15, y), (x + .15, y + 3.0))):
                msp.add_line(a, b, dxfattribs={"layer": "PAREDE"})
    for k in range(n_textos):
        msp.add_text("SALA %d" % k, height=0.15,
                     dxfattribs={"insert": (1 + (k % 6) * 5, 1 + (k // 6) * 4)})
    if linha_longa:
        msp.add_line((0, -10), (linha_longa, -10))
    p = str(tmp_path / nome)
    doc.saveas(p)
    return p


def test_CONTROLE_sem_resposta_fica_o_palpite_com_ressalva(tmp_path):
    md = dx.extract_dxf(_desenho(tmp_path)).metadata
    assert md.get("unidade_corrigida_por_plausibilidade")
    assert md.get("alerta_unidade") and extraction_has_quality_caveat(md)
    assert "unidade_do_cliente" not in md


def test_cliente_diz_metro_e_o_desenho_fecha(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIDADE_DO_CLIENTE", "1")
    md = dx.extract_dxf(_desenho(tmp_path)).metadata
    assert not md.get("alerta_unidade") and not md.get("unidade_suspeita")
    assert "metro" in md["unidade_confirmada_pelo_cliente"]
    assert "ok=1" in md["unidade_do_cliente"]
    assert not extraction_has_quality_caveat(md)


def test_cliente_diz_centimetro_e_o_desenho_nao_fecha(tmp_path, monkeypatch):
    monkeypatch.setenv("UNIDADE_DO_CLIENTE", "0.01")
    e = dx.extract_dxf(_desenho(tmp_path))
    md = e.metadata
    assert md.get("fator_para_metros") == "0.01"          # leu na unidade dita...
    assert "você confirmou centímetro" in md["alerta_unidade"]   # ...e diz o que não fechou
    assert "ok=0" in md["unidade_do_cliente"]
    assert not md.get("unidade_confirmada_pelo_cliente")
    assert extraction_has_quality_caveat(md)


def test_parede_e_texto_fecham_mas_o_tamanho_do_desenho_nao(tmp_path, monkeypatch):
    # um traço de 6 km na unidade dita: a extensão desmente, a ressalva fica
    monkeypatch.setenv("UNIDADE_DO_CLIENTE", "1")
    md = dx.extract_dxf(_desenho(tmp_path, linha_longa=6000.0)).metadata
    assert md.get("unidade_corrigida_por_plausibilidade"), "o caso precisa do palpite"
    assert "ok=0" in md["unidade_do_cliente"]
    assert "tamanho do desenho" in md["alerta_unidade"]
    assert extraction_has_quality_caveat(md)


def test_CONTROLE_prancha_com_cabecalho_firme_nao_e_tocada(tmp_path, monkeypatch):
    # declara METRO e o desenho é metro: a resposta "mm" de outro arquivo do
    # mesmo projeto não pode multiplicar esta prancha
    monkeypatch.setenv("UNIDADE_DO_CLIENTE", "0.001")
    md = dx.extract_dxf(_desenho(tmp_path, insunits=6)).metadata
    assert md.get("fator_para_metros") == "1.0"
    assert "unidade_do_cliente" not in md


# ── o servidor ───────────────────────────────────────────────────────────────
@pytest.fixture
def main_mod():
    import main
    return main


LOG_PALPITE = ("arq=x.dxf declarada=Milímetros fator=1.0 cotas=- regua=corrigida_plausibilidade "
               "utilizaveis=- alerta=unidade corrigida por PLAUSIBILIDADE ressalva=True lfac=- cliente=-")
LOG_PROVADA = "arq=y.dxf declarada=Metros fator=1.0 cotas=12 regua=validada alerta=- cliente=-"


def test_a_tela_pergunta_so_quando_houve_palpite(main_mod):
    f = main_mod._pergunta_unidade_do_log
    assert f([LOG_PROVADA]) == {"perguntar": False}
    r = f([LOG_PROVADA, LOG_PALPITE])
    assert r["perguntar"] and r["palpite"] == "metros" and r["n_pranchas"] == 1


def test_a_tela_nao_pergunta_de_novo_depois_da_resposta(main_mod):
    ja = LOG_PALPITE.replace("cliente=-", "cliente=fator=1 palpite=1 ok=0 parede={} texto_m=0.15")
    assert main_mod._pergunta_unidade_do_log([ja]) == {"perguntar": False}


def test_a_resposta_vai_so_pro_filho_do_job_dela(main_mod, monkeypatch):
    monkeypatch.setitem(main_mod._UNIDADE_DO_CLIENTE_DO_JOB, "abc12345", 0.01)
    env = main_mod._env_da_extracao("abc12345")
    assert env["UNIDADE_DO_CLIENTE"] == "0.01"
    assert main_mod._env_da_extracao("outro999") is None        # job de outro cliente


def test_o_resumo_diz_que_foi_o_cliente_e_o_desenho(main_mod):
    md = {"unidade_corrigida_por_plausibilidade": "x",
          "unidade_confirmada_pelo_cliente": "unidade confirmada por você (metro)",
          "unidade_do_cliente": "fator=1 palpite=0.001 ok=1 parede={} texto_m=0.15"}
    r = main_mod._resumo_escala_arquivo("/tmp/planta.dxf", md)
    assert r["status"] == "cliente" and r["unidade"] == "metro"
    linhas = main_mod._linhas_escala_projeto([r])
    assert linhas and linhas[0].startswith("✅") and "você confirmou metro" in linhas[0]


def test_CONTROLE_a_resposta_que_nao_fechou_continua_alerta(main_mod):
    md = {"unidade_corrigida_por_plausibilidade": "x",
          "alerta_unidade": "você confirmou centímetro, mas o desenho não deu pra conferir",
          "unidade_do_cliente": "fator=0.01 palpite=1 ok=0 parede={} texto_m=0.002"}
    assert main_mod._resumo_escala_arquivo("/tmp/planta.dxf", md)["status"] == "alerta"


def test_a_chave_e_avaliavel_e_a_rota_nasce_desligada():
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        fonte = f.read()
    ini = fonte.index("_CHAVES_AVALIAVEIS = frozenset({")
    assert '"UNIDADE_DO_CLIENTE"' in fonte[ini:fonte.index("})", ini)]
    assert fonte.count('os.environ.get("PERGUNTA_UNIDADE_NA_TELA", "0")') == 2
