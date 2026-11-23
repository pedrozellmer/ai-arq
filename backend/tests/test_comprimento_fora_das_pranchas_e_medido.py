# -*- coding: utf-8 -*-
"""O comprimento e a área de cada layer que estão FORA das pranchas — só medidos.

📏 22/11/2026 — DWG de reforma com 66 % do comprimento fora de toda janela das
pranchas. A contagem de bloco já tem regra (`blocos_fora_das_pranchas`), mas o
layer de parede nova saiu 101,83 m na planilha e só 34,46 m dele estava na
planta das pranchas. O banco não guarda geometria: sem um registro POR LAYER
não dá pra saber quantas linhas de m/m² com selo de medido somam desenho de fora.

🔑 SÓ MEDE: nenhuma linha muda de selo ou de número, e o registro não vai pro
prompt (chave nova no metadata sai crua pra IA). Dados sintéticos, na FORMA do caso.
"""
import os
import sys
import textwrap
from types import SimpleNamespace

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
import engine_rules as er  # noqa: E402
import main  # noqa: E402
from dwg_extractor import medida_fora_por_layer  # noqa: E402

_MAPA = {"folhas": [{"caixa": (0, 0, 40, 30), "tipo": "planta"}], "gerais": 0, "sem_janela": 0}


def _w(layer, x0, y, comp, peso=1.0):
    return SimpleNamespace(layer=layer, start=(x0, y), end=(x0 + comp, y), length=comp, peso=peso)


def _h(layer, cx, cy, area, bbox=True):
    bb = (cx - 1, cy - 1, cx + 1, cy + 1) if bbox else ()
    return SimpleNamespace(layer=layer, area=area, bbox=bb, peso=1.0)


# ══════════════════════════════════════════════════════════════════════════
#  1. A medida por layer
# ══════════════════════════════════════════════════════════════════════════
def test_o_layer_com_copia_fora_entra_com_fora_e_total():
    walls = [_w("Construir", 5, 10, 20), _w("Construir", 205, 10, 20), _w("Construir", 205, 15, 20),
             _w("PAREDE", 5, 20, 30)]
    r = medida_fora_por_layer(walls, [], [], _MAPA)
    assert r == {"m": {"CONSTRUIR": [40.0, 60.0]}, "m2": {}}


def test_CONTROLE_o_layer_todo_dentro_nao_entra():
    """Mutação natural: sem o mínimo de 1 m fora, PAREDE entraria com [0, 30]."""
    r = medida_fora_por_layer([_w("PAREDE", 5, 20, 30), _w("X", 205, 5, 3)], [], [], _MAPA)
    assert "PAREDE" not in r["m"] and r["m"] == {"X": [3.0, 3.0]}


def test_a_area_conta_pelo_centro_da_caixa():
    r = medida_fora_por_layer([], [_h("PISO", 10, 10, 50), _h("PISO", 210, 10, 150)], [], _MAPA)
    assert r == {"m": {}, "m2": {"PISO": [150.0, 200.0]}}


def test_o_peso_da_leitura_por_folha_vale_no_total():
    """O total é o que a planilha vê: a planta de 3 andares pesa 3."""
    r = medida_fora_por_layer([_w("A", 5, 10, 10, peso=3.0), _w("A", 205, 10, 10)], [], [], _MAPA)
    assert r["m"]["A"] == [10.0, 40.0]


def test_sem_posicao_conta_no_total_e_nunca_fora():
    sem = SimpleNamespace(layer="A", start=(0, 0), end=(0, 0), length=50.0, peso=1.0)
    r = medida_fora_por_layer([sem, _w("A", 205, 10, 10)], [_h("B", 0, 0, 9, bbox=False)], [], _MAPA)
    assert r == {"m": {"A": [10.0, 60.0]}, "m2": {}}


@pytest.mark.parametrize("mapa", [
    {"folhas": []},
    {"folhas": [{"caixa": (0, 0, 40, 30), "tipo": "planta"}], "origem": "modelo"},
    None,
])
def test_CONTROLE_sem_janela_do_papel_nao_ha_fora(mapa):
    assert medida_fora_por_layer([_w("A", 205, 10, 10)], [], [], mapa) == {}


def test_nunca_levanta():
    assert medida_fora_por_layer([object()], [], [], _MAPA) == {}


# ══════════════════════════════════════════════════════════════════════════
#  2. A linha: qual layer citado tem mais coisa fora
# ══════════════════════════════════════════════════════════════════════════
FORA = {"m": {"FA-CONSTRUIR": [67.4, 101.8], "FA-DEMOLIR": [4.0, 101.4]},
        "m2": {"FA-PISO": [100.0, 147.5]}}


def test_a_linha_de_parede_nova_passa_com_a_conta():
    assert er.fora_das_pranchas_da_linha("m²", ["FA-PISO"], FORA) == (True, "FA-PISO", 100.0, 147.5)
    assert er.fora_das_pranchas_da_linha("ml", ["fa-construir"], FORA) == \
        (True, "FA-CONSTRUIR", 67.4, 101.8)


def test_vale_o_layer_citado_de_maior_fracao():
    assert er.fora_das_pranchas_da_linha("m", ["FA-DEMOLIR", "FA-CONSTRUIR"], FORA)[1] == "FA-CONSTRUIR"


def test_CONTROLE_pouco_fora_e_testada_mas_nao_passa():
    """Mutação natural: sem a régua dos 20 %, a demolição (4 %) passaria."""
    r = er.fora_das_pranchas_da_linha("m", ["FA-DEMOLIR"], FORA)
    assert r is not None and r[0] is False


def test_layer_fora_do_registro_e_testada_e_nao_passa():
    assert er.fora_das_pranchas_da_linha("m", ["PAREDE"], FORA) == (False, "", 0.0, 0.0)


@pytest.mark.parametrize("unit,layers", [("un", ["FA-CONSTRUIR"]), ("vb", ["FA-PISO"]),
                                          ("m", []), ("m²", None)])
def test_o_que_nao_e_metro_nem_area_nem_cita_layer_nao_conta(unit, layers):
    assert er.fora_das_pranchas_da_linha(unit, layers, FORA) is None


# ══════════════════════════════════════════════════════════════════════════
#  3. De ponta a ponta no extrator: chave PRÓPRIA, fora do prompt
# ══════════════════════════════════════════════════════════════════════════
def _arquivo(tmp_path, folhas=True):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6                  # metros
    msp = doc.modelspace()
    for x0 in (0, 200):                          # a planta e a cópia de trabalho
        for y in (5, 10, 15, 20):
            msp.add_line((x0 + 5, y), (x0 + 30, y), dxfattribs={"layer": "CONSTRUIR"})
    for y in (8, 12):                            # só na planta
        msp.add_line((5, y), (25, y), dxfattribs={"layer": "DEMOLIR"})
    if folhas:
        lay = doc.layouts.new("A1 TERREO")
        lay.add_viewport(center=(200, 150), size=(400, 300),
                         view_center_point=(20, 15), view_height=30)
    p = str(tmp_path / "planta.dxf")
    doc.saveas(p)
    return p


def test_o_extrator_guarda_o_registro_numa_chave_propria(tmp_path, monkeypatch):
    monkeypatch.delenv("LEITURA_POR_FOLHA", raising=False)
    monkeypatch.delenv("SO_O_QUE_ESTA_NAS_PRANCHAS", raising=False)
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert ex.metadata.get("fora_das_pranchas"), "o aviso do arquivo tem de continuar"
    r = ex.metadata.get("medida_fora_por_layer") or {}
    assert r.get("m", {}).get("CONSTRUIR") == [100.0, 200.0]
    assert "DEMOLIR" not in r.get("m", {}), "o layer todo na prancha não entra"
    # só mede: o comprimento do layer não muda
    assert round(sum(w.length for w in ex.walls if w.layer == "CONSTRUIR"), 1) == 200.0


def test_o_registro_nao_vai_pro_prompt(tmp_path, monkeypatch):
    """🪤 Chave nova no metadata sai crua no prompt."""
    monkeypatch.delenv("LEITURA_POR_FOLHA", raising=False)
    monkeypatch.delenv("SO_O_QUE_ESTA_NAS_PRANCHAS", raising=False)
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert ex.metadata.get("medida_fora_por_layer")
    assert "medida_fora_por_layer" not in ex.to_structured_prompt()
    assert "medida_fora_por_layer" in dx.DXFExtraction._METADADOS_FORA_DO_PROMPT


def test_CONTROLE_sem_prancha_nao_ha_registro(tmp_path, monkeypatch):
    monkeypatch.delenv("LEITURA_POR_FOLHA", raising=False)
    ex = dx.extract_dxf(_arquivo(tmp_path, folhas=False))
    assert not ex.metadata.get("medida_fora_por_layer")


# ══════════════════════════════════════════════════════════════════════════
#  4. O trecho do process_job, executado de verdade — e não mexe no selo
# ══════════════════════════════════════════════════════════════════════════
_INICIO = "                                try:\n                                    if _fora_ly and qty > 0:\n"
_FIM = "                                item = BudgetItem("


def _bloco():
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        src = f.read().replace("\r\n", "\n")
    i = src.index(_INICIO)
    return textwrap.dedent(src[i:src.index(_FIM, i)])


def _rodar(unit="ml", obs="Fonte: comprimento do layer FA-CONSTRUIR = 101.83 m.", qty=101.83,
           fora=None):
    ns = {"_fora_ly": FORA if fora is None else fora, "_linhas_fora_ly": [],
          "_n_testadas_fora_ly": 0, "_layers_da_obs": main._layers_da_obs,
          "conf": "confirmado", "obs_raw": obs, "qty": qty, "normalized_unit": unit,
          "desc": "Execução de paredes novas"}
    exec(_bloco(), ns)
    return ns


def test_a_linha_com_layer_de_fora_entra_no_log_e_o_selo_fica():
    ns = _rodar()
    assert ns["_n_testadas_fora_ly"] == 1
    assert ns["_linhas_fora_ly"] == ["Execução de paredes novas=101.83 conf FA-CONSTRUIR 67.4/101.8"]
    assert ns["conf"] == "confirmado" and ns["qty"] == 101.83
    assert ns["obs_raw"] == "Fonte: comprimento do layer FA-CONSTRUIR = 101.83 m."


def test_CONTROLE_contagem_nao_e_testada():
    ns = _rodar(unit="un", qty=8)
    assert ns["_n_testadas_fora_ly"] == 0 and ns["_linhas_fora_ly"] == []


def test_CONTROLE_sem_registro_nao_roda():
    ns = _rodar(fora={})
    assert ns["_n_testadas_fora_ly"] == 0 and ns["_linhas_fora_ly"] == []


def test_um_nome_que_falte_nao_mata_o_item():
    """🪤 1ª versão: o `if` fora do try — os laços de produção dos testes que
    não conheciam `_fora_ly` perderam o item (motor:item-perdido)."""
    ns = {"conf": "confirmado", "obs_raw": "x", "qty": 5.0, "normalized_unit": "ml",
          "desc": "Parede"}
    exec(_bloco(), ns)                    # sem `_fora_ly`: não levanta
    assert ns["conf"] == "confirmado"


def test_o_log_esta_na_lista_do_diagnostico():
    assert "motor:comprimento-fora-das-pranchas" in main._STAGES_DIAGNOSTICO
