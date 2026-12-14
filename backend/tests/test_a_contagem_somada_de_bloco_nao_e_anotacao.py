# -*- coding: utf-8 -*-
"""A contagem da FAMÍLIA de blocos não sai marcada como anotação.

🩸 14/12/2026 — planta de alvenaria exportada do Revit. A IA escreveu "Fonte:
contagem de INSERTs dos blocos <família>. Soma: tipo 1 = 851 un + tipo 2 = 257
un + … = 1.130 un. Especificação confirmada pelo texto … (layer de texto)". O
número é a soma das linhas "família (tipo N)" da CONTAGEM DE BLOCOS; o único
layer citado é o do texto. A trava de anotação marcou cinco linhas de bloco
contado com "a linha vem de uma anotação do desenho, não de medição": a prova
que existia procura o nome REAL do bloco, que a IA não vê, e um número só.

🔑 A prova nova é o mesmo par (nome fonte + número exato), com o nome que o
prompt mostra: um grupo da família, ou a soma de todos.
🛑 Chave CONTAGEM_SOMADA_NAO_E_ANOTACAO em 0: só anota
(`motor:contagem-somada-de-bloco`).
"""
import ast
import os
import re
import sys
from types import SimpleNamespace

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

from engine_rules import (  # noqa: E402
    contagem_de_bloco_citada,
    contagem_somada_de_bloco_citada as prova,
    contagem_somada_livra_da_anotacao as livra,
    grupos_da_contagem_de_blocos,
)

GRUPOS = {
    "Bloco Inteiro": [851, 257, 13, 4, 2, 2, 1],
    "Meio Bloco": [94, 80, 2],
    "Bloco de Topo": [21],
    "P1": [3, 2],
}
REAIS = {
    "Bloco Inteiro - EST 14x19x39-5501-Planta 1": 864,
    "Bloco Inteiro - VED 09x19x39-5502-Planta 1": 258,
    "Bloco Inteiro - VED 14x19x39-5503-Planta 1": 8,
    "Bloco de Topo - Tipo-5510-Corte": 21,
    "Pulsador": 4,
}
OBS_SOMA = ("Fonte: contagem de INSERTs dos blocos Bloco Inteiro no DXF. Soma: "
            "tipo 1 = 851 un + tipo 2 = 257 un + tipo 3 = 13 un + tipo 4 = 4 un + "
            "tipo 5 = 2 un + tipo 6 = 2 un + tipo 7 = 1 un = 1.130 un. Especificação "
            "confirmada pelo texto 'Bloco de 14x19x39' na prancha (layer G-ANNO-TEXT).")
OBS_TOPO = ("Fonte: contagem de INSERTs do bloco 'Bloco de Topo' no DXF = 21 un. "
            "Texto 'BLOCO ESPECIAL' identificado na prancha (layer G-ANNO-TEXT).")


# ── o caso ───────────────────────────────────────────────────────────────────
def test_o_caso_a_soma_de_todos_os_tipos_da_familia_tem_prova():
    assert prova(OBS_SOMA, 1130, "un", GRUPOS, todos=REAIS) == ("Bloco Inteiro", "total")


def test_o_caso_a_prova_antiga_nao_livrava():
    """O controle do defeito: com os nomes reais, a régua de 24/09 diz não."""
    assert contagem_de_bloco_citada(OBS_SOMA, 1130, "un", REAIS) == ""
    assert contagem_de_bloco_citada(OBS_TOPO, 21, "un", REAIS) == ""


def test_a_familia_de_um_grupo_so_com_o_numero_dele():
    assert prova(OBS_TOPO, 21, "un", GRUPOS, todos=REAIS) == ("Bloco de Topo", "grupo")


def test_um_dos_tipos_da_familia():
    obs = "Fonte: 257 INSERTs do bloco 'Bloco Inteiro (tipo 2)' (CONTAGEM DE BLOCOS)."
    assert prova(obs, 257, "un", GRUPOS, todos=REAIS) == ("Bloco Inteiro", "grupo")


def test_a_soma_de_tres_tipos_que_sao_todos():
    obs = ("Fonte: contagem de INSERTs dos blocos Meio Bloco. Soma: tipo 1 = 94 un "
           "+ tipo 2 = 80 un + tipo 3 = 2 un = 176 un.")
    assert prova(obs, 176.0, "pç", GRUPOS) == ("Meio Bloco", "total")


# ── controles: o que NÃO prova ───────────────────────────────────────────────
def test_CONTROLE_soma_de_parte_dos_tipos_nao_prova_e_e_contada():
    obs = "Fonte: INSERTs dos blocos Bloco Inteiro: tipo 1 = 851 un + tipo 2 = 257 un = 1.108 un."
    assert prova(obs, 1108, "un", GRUPOS, todos=REAIS) == ("", "outro_numero")


def test_CONTROLE_numero_que_nao_e_grupo_nem_total():
    assert prova(OBS_SOMA, 1131, "un", GRUPOS, todos=REAIS) == ("", "outro_numero")
    assert prova(OBS_TOPO, 22, "un", GRUPOS, todos=REAIS) == ("", "outro_numero")


def test_CONTROLE_familia_de_um_grupo_nao_tem_total():
    """Com um grupo só, "total" seria o mesmo número: só vale como grupo."""
    assert prova(OBS_TOPO, 21, "un", {"Bloco de Topo": [21]})[1] == "grupo"
    assert prova(OBS_TOPO, 42, "un", {"Bloco de Topo": [21]}) == ("", "outro_numero")


def test_CONTROLE_sem_a_palavra_bloco_nao_prova():
    obs = "Texto layer G-ANNO-TEXT: Bloco Inteiro aparece 1.130 vezes"
    assert prova(obs.replace("Bloco Inteiro", "Inteiro"), 1130, "un",
                 {"Inteiro": GRUPOS["Bloco Inteiro"]}) == ("", "")


@pytest.mark.parametrize("unit", ["m", "m²", "ml", "kg", "vb", "", None])
def test_CONTROLE_so_vale_pra_CONTAGEM(unit):
    assert prova(OBS_SOMA, 1130, unit, GRUPOS, todos=REAIS) == ("", "")


@pytest.mark.parametrize("q", [0, -1, 1130.5, None, "x"])
def test_CONTROLE_quantidade_que_nao_e_contagem(q):
    assert prova(OBS_SOMA, q, "un", GRUPOS, todos=REAIS) == ("", "")


def test_CONTROLE_o_bloco_FONTE_e_outro():
    """A família citada de passagem com o mesmo número não é a fonte (29/09)."""
    obs = ("Fonte: 4 INSERTs do bloco 'Pulsador' menos a legenda. O bloco "
           "'Bloco de Topo' (21 un) fica em outra linha.")
    assert prova(obs, 21, "un", GRUPOS, todos=REAIS) == ("", "")


def test_CONTROLE_nome_de_duas_letras_nao_e_identidade():
    obs = "Fonte: INSERTs dos blocos P1: tipo 1 = 3 un + tipo 2 = 2 un = 5 un."
    assert prova(obs, 5, "un", GRUPOS) == ("", "")
    assert prova(obs, 3, "un", GRUPOS) == ("", "")


def test_CONTROLE_nome_por_prefixo_nao_casa():
    obs = "Fonte: 21 INSERTs do bloco 'Bloco de Topo-2'."
    assert prova(obs, 21, "un", GRUPOS) == ("", "")


def test_sem_grupos_nao_prova():
    assert prova(OBS_SOMA, 1130, "un", {}) == ("", "")
    assert prova(OBS_SOMA, 1130, "un", None) == ("", "")


# ── a decisão: desligada só anota ────────────────────────────────────────────
def _estado(liga):
    return {"liga": liga, "grupos": GRUPOS, "achados": [], "outro": 0}


def test_desligada_anota_e_responde_nao():
    e = _estado(False)
    assert livra(OBS_SOMA, 1130, "un", e, todos=REAIS) is False
    assert livra(OBS_TOPO, 21, "un", e, todos=REAIS) is False
    assert e["achados"] == ["total:Bloco Inteiro=1130", "grupo:Bloco de Topo=21"]
    assert e["outro"] == 0


def test_ligada_livra_a_linha_provada_e_so_ela():
    e = _estado(True)
    assert livra(OBS_SOMA, 1130, "un", e, todos=REAIS) is True
    assert livra(OBS_SOMA, 1131, "un", e, todos=REAIS) is False
    assert livra("Texto 'Bloco de 14x19x39' (layer G-ANNO-TEXT)", 1130, "un", e) is False
    assert e["achados"] == ["total:Bloco Inteiro=1130"]
    assert e["outro"] == 1


@pytest.mark.parametrize("estado", [None, {}, {"liga": True}, {"liga": True, "grupos": None}])
def test_estado_vazio_nao_livra_nem_quebra(estado):
    assert livra(OBS_SOMA, 1130, "un", estado) is False


# ── os grupos são os que o prompt mostra ─────────────────────────────────────
def _b(name, count, assinatura="", width_m=0.0):
    return SimpleNamespace(name=name, count=count, assinatura=assinatura, width_m=width_m)


def test_os_grupos_juntam_pela_raiz_e_pela_definicao():
    blocos = [
        _b("Bloco Inteiro - EST-5501-Planta 1", 851, "A"),
        _b("Bloco Inteiro - EST-5502-Planta 1", 13, "A"),
        _b("Bloco Inteiro - VED-5503-Planta 1", 257, "B"),
        _b("Viga_1_1", 2, "V"), _b("Viga_2_1", 3, "V"),
        _b("SEM-ASSINATURA_1", 7, ""),
        _b("Porta 80", 9, "P", width_m=0.8),
    ]
    assert grupos_da_contagem_de_blocos(blocos) == {
        "Bloco Inteiro": [864, 257],
        "Viga": [5],
        "SEM-ASSINATURA_1": [7],
    }


def test_sem_blocos_nao_ha_grupos():
    assert grupos_da_contagem_de_blocos(None) == {}
    assert grupos_da_contagem_de_blocos([]) == {}


ezdxf = pytest.importorskip("ezdxf")


@pytest.fixture
def dxf_do_revit(tmp_path):
    """Família com 3 nomes do export: dois de definição igual (3 + 2
    inserções) e um de definição diferente (4); e um bloco sozinho."""
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for i, n in ((1, 3), (2, 2)):
        b = doc.blocks.new(name="Bloco Inteiro - EST-550%d-Planta 1" % i)
        b.add_line((0, 0), (0.39, 0))
        b.add_line((0, 0), (0, 0.14))
        for k in range(n):
            msp.add_blockref(b.name, (i * 10 + k, 0), dxfattribs={"layer": "S-BLOC"})
    v = doc.blocks.new(name="Bloco Inteiro - VED-5503-Planta 1")
    v.add_line((0, 0), (0.39, 0))
    v.add_line((0, 0), (0, 0.09))
    v.add_line((0.39, 0), (0.39, 0.09))
    for k in range(4):
        msp.add_blockref(v.name, (50 + k, 0), dxfattribs={"layer": "S-BLOC"})
    g = doc.blocks.new(name="Graute")
    g.add_circle((0, 0), 0.05)
    msp.add_blockref("Graute", (0, 30), dxfattribs={"layer": "S-BLOC"})
    caminho = str(tmp_path / "revit.dxf")
    doc.saveas(caminho)
    return caminho


def test_os_grupos_sao_exatamente_o_que_a_contagem_de_blocos_imprime(dxf_do_revit):
    """🍽️ Guarda de deriva: a prova usa os nomes e os números que a IA leu."""
    from dwg_extractor import extract_from_file
    ext = extract_from_file(dxf_do_revit)
    texto = ext.to_structured_prompt()
    ini = texto.index("CONTAGEM DE BLOCOS")
    impresso = {}
    for linha in texto[ini:].splitlines()[1:]:
        m = re.match(r"^  (.+?)(?: \(tipo \d+\))?: (\d+) un\b", linha)
        if not m:
            if not linha.strip():
                break
            continue
        impresso.setdefault(m.group(1), []).append(int(m.group(2)))
    impresso = {k: sorted(v, reverse=True) for k, v in impresso.items()}
    assert impresso == {"Bloco Inteiro": [5, 4], "Graute": [1]}, texto[ini:][:600]
    assert grupos_da_contagem_de_blocos(ext.blocks) == impresso


def test_a_linha_da_ia_sobre_o_arquivo_de_verdade(dxf_do_revit):
    from dwg_extractor import extract_from_file
    ext = extract_from_file(dxf_do_revit)
    e = {"liga": True, "grupos": grupos_da_contagem_de_blocos(ext.blocks),
         "achados": [], "outro": 0}
    reais = ext.get_block_summary()
    obs = ("Fonte: contagem de INSERTs dos blocos Bloco Inteiro. Soma: tipo 1 = 5 un "
           "+ tipo 2 = 4 un = 9 un. Texto 'Bloco de 14x19x39' (layer G-ANNO-TEXT).")
    assert contagem_de_bloco_citada(obs, 9, "un", reais) == ""
    assert livra(obs, 9, "un", e, todos=reais) is True
    assert e["achados"] == ["total:Bloco Inteiro=9"]


# ── o laço de produção ───────────────────────────────────────────────────────
_MARCA_ANOTACAO = "FONTE = ANOTAÇÃO DO DESENHO"


def _no_laco(liga, obs=OBS_SOMA, qty=1130):
    from test_medicao_estava_na_observacao import _laco_de_itens_de_producao
    estado = {"liga": liga, "grupos": dict(GRUPOS), "achados": [], "outro": 0}
    item = {"item_num": "1", "description": "Bloco estrutural 14x19x39", "unit": "un",
            "quantity": qty, "confidence": "estimado", "observations": obs}
    itens, _esc, _ = _laco_de_itens_de_producao(
        [item], areas={}, compr={}, extra={"_soma_bl": estado, "_blocos_n": dict(REAIS)})
    return itens[0], estado


def test_no_laco_desligada_a_marca_segue_e_a_linha_e_anotada():
    item, estado = _no_laco(False)
    assert _MARCA_ANOTACAO in item.observations
    assert estado["achados"] == ["total:Bloco Inteiro=1130"]
    assert item.quantity == 1130


def test_no_laco_ligada_a_linha_provada_sai_sem_a_marca_e_nao_ganha_selo():
    item, estado = _no_laco(True)
    assert _MARCA_ANOTACAO not in item.observations, item.observations
    assert estado["achados"] == ["total:Bloco Inteiro=1130"]
    assert item.quantity == 1130
    assert item.confidence.value == "estimado", "a regra não promove"


def test_CONTROLE_no_laco_ligada_o_numero_que_nao_bate_segue_marcado():
    item, estado = _no_laco(True, qty=1131)
    assert _MARCA_ANOTACAO in item.observations
    assert estado["achados"] == [] and estado["outro"] == 1


def test_CONTROLE_no_laco_ligada_a_linha_so_de_texto_segue_marcada():
    obs = "Texto 'Bloco de 14x19x39' lido 1.130 vezes na prancha (layer G-ANNO-TEXT)."
    item, estado = _no_laco(True, obs=obs)
    assert _MARCA_ANOTACAO in item.observations
    assert estado["achados"] == []


# ── a trava de anotação CHAMA a régua nova, depois da antiga ────────────────
# ── a trava de anotação CHAMA a régua nova, depois da antiga ────────────────
_MAIN = os.path.join(os.path.dirname(_AQUI), "main.py")


def _fonte():
    with open(_MAIN, encoding="utf-8") as f:
        return f.read()


def test_a_trava_de_anotacao_consulta_a_contagem_somada_depois_da_antiga():
    achou = False
    for n in ast.walk(ast.parse(_fonte())):
        if not isinstance(n, ast.If):
            continue
        chamadas = [getattr(c.func, "id", None) for c in ast.walk(n.test)
                    if isinstance(c, ast.Call)]
        if "_layer_is_anotacao" in chamadas and "_soma_livra_da_anotacao" in chamadas:
            assert "_contagem_de_bloco_citada" in chamadas
            # a condição é um `and` só: a ordem dos operandos é a da avaliação
            assert isinstance(n.test, ast.BoolOp) and isinstance(n.test.op, ast.And)
            ordem = [getattr(getattr(v, "operand", v), "func", None) for v in n.test.values]
            ordem = [getattr(f, "id", None) for f in ordem]
            assert ordem.index("_contagem_de_bloco_citada") < ordem.index("_soma_livra_da_anotacao")
            # a régua nova recebe o estado do arquivo e os nomes REAIS: sem
            # eles, a família citada de passagem viraria a fonte da linha
            nova = [c for c in ast.walk(n.test) if isinstance(c, ast.Call)
                    and getattr(c.func, "id", None) == "_soma_livra_da_anotacao"]
            assert len(nova) == 1
            assert [getattr(a, "id", None) for a in nova[0].args][3] == "_soma_bl"
            assert {k.arg: getattr(k.value, "id", None)
                    for k in nova[0].keywords} == {"todos": "_blocos_n"}
            achou = True
    assert achou, "a trava de anotação não consulta a contagem somada"


def test_a_regra_nova_so_e_chamada_na_trava_de_anotacao():
    assert _fonte().count("_soma_livra_da_anotacao(") == 1


def test_a_chave_nasce_desligada_e_o_estado_vem_da_extracao():
    fonte = _fonte()
    assert '_chave_do_job(job_id, "CONTAGEM_SOMADA_NAO_E_ANOTACAO") == "1"' in fonte
    assert '_soma_bl["grupos"] = _grupos_cb(extraction.blocks)' in fonte
    assert '_soma_bl = {"liga": False, "grupos": {}, "achados": [], "outro": 0}' in fonte
    # nenhum padrão "1" pra chave nova
    assert not re.search(r'CONTAGEM_SOMADA_NAO_E_ANOTACAO"\s*,\s*"1"', fonte)


def test_a_chave_esta_na_lista_das_que_a_avaliacao_aceita():
    fonte = _fonte()
    i = fonte.index('"CONTAGEM_DE_BLOCO_FICA_EM_UNIDADE",')
    assert '"CONTAGEM_SOMADA_NAO_E_ANOTACAO",' in fonte[i:fonte.index("})", i)]


def test_o_registro_esta_na_lista_de_diagnostico_e_sai_com_a_chave_desligada():
    fonte = _fonte()
    i = fonte.index("_STAGES_DIAGNOSTICO = frozenset({")
    assert '"motor:contagem-somada-de-bloco"' in fonte[i:fonte.index("})", i)]
    assert fonte.count('"motor:contagem-somada-de-bloco"') == 2
    j = fonte.index('_log_error("motor:contagem-somada-de-bloco"')
    antes = fonte[j - 400:j]
    assert 'if _soma_bl.get("achados") or _soma_bl.get("outro"):' in antes
    assert "liga" not in antes.split("if _soma_bl.get(")[1]
