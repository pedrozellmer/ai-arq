# -*- coding: utf-8 -*-
"""Três registros que só MEDEM: nada aqui muda planilha, prompt ou selo.

🩸 07–08/12/2026. Dois projetos seguidos saíram com medida a mais, e nos dois o
arquivo é apagado depois do job e o log não guardava o dado que diria por quê:

1. PDF de uma casa: a folha só de cortes e fachadas teve os retângulos dos
   cortes lidos como cômodos (15 "ambientes", 83 m²) e a medida foi pro piso.
   → `pdfvec:desenhos-da-pagina`: os títulos de desenho que o TEXTO da página
   medida traz, ao lado do que a medição achou.
2. Hidráulica exportada do Revit: a cozinha e um banheiro desenhados de novo em
   detalhe 3D, numa vista sem título na folha, ficaram na contagem com selo
   (joelho de esgoto 48 contra 38 na planta).
   → `motor:vistas-do-revit`: por vista dita no nome do bloco, as peças que
   ficaram na conta e quantas são de família que o resto do arquivo já tem.
   → `motor:leitura-por-folha` ganha `neutro_titulos=[…]`: o título de cada
   desenho que ficou sem tipo.

🔑 O que este arquivo guarda: as três contas, os casos em que elas se calam, e
as amarras (fora do prompt, stage de diagnóstico, try próprio de cada log).
"""
import os
import sys
import types

import ezdxf

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import BlockCount, vistas_do_revit  # noqa: E402
from engine_rules import desenhos_ditos_no_texto  # noqa: E402


def _fonte(nome):
    with open(os.path.join(os.path.dirname(_AQUI), nome), encoding="utf-8") as f:
        return f.read()


# ── 1. os desenhos que o texto da página diz ter ─────────────────────────────

FOLHA_DE_CORTES = "\r\n".join([
    "CORTE AA", "ESC 1:75", "CORTE BB", "FACHADA FRONTAL", "FACHADA POSTERIOR",
    "FACHADA LATERAL DIREITA", "FACHADA LATERAL ESQUERDA", "SALA", "COZINHA", "+3,15"])
FOLHA_DE_PLANTA = "\r\n".join([
    "PLANTA BAIXA - TÉRREO", "ESC 1:50", "SUÍTE", "A=14,20m²",
    "DETALHE 01 - BANCADA", "projeção do corte AA na cobertura"])


def test_a_folha_so_de_cortes_e_fachadas_nao_tem_planta():
    d = desenhos_ditos_no_texto(FOLHA_DE_CORTES)
    assert d == {"planta": 0, "vista": 6, "corte": 2, "fora": 0}, d


def test_a_folha_de_planta_conta_a_planta_e_o_detalhe():
    d = desenhos_ditos_no_texto(FOLHA_DE_PLANTA)
    # "projeção do corte AA…" não COMEÇA pelo tipo: não é título
    assert d == {"planta": 1, "vista": 0, "corte": 0, "fora": 1}, d


def test_frase_de_nota_nao_e_titulo():
    nota = "Detalhe das esquadrias conforme caderno de especificações do fabricante, ver folha 12"
    assert len(nota) > 60
    assert desenhos_ditos_no_texto(nota) == {"planta": 0, "vista": 0, "corte": 0, "fora": 0}
    # CONTROLE: a mesma palavra, curta, é título
    assert desenhos_ditos_no_texto("Detalhe das esquadrias")["fora"] == 1


def test_texto_vazio_ou_de_erro_da_zero_sem_quebrar():
    zero = {"planta": 0, "vista": 0, "corte": 0, "fora": 0}
    assert desenhos_ditos_no_texto("") == zero
    assert desenhos_ditos_no_texto(None) == zero
    assert desenhos_ditos_no_texto("[Erro ao extrair texto: x]") == zero


def test_a_linha_do_log_so_sai_pra_pagina_medida():
    import main
    f = main._linha_dos_desenhos_da_pagina
    d = desenhos_ditos_no_texto(FOLHA_DE_CORTES)
    medida = {"n_rooms": 15, "rooms_m2": 83.1, "walls_m": 120.5, "escala_validada": True}
    linha = f("casa_p2", d, medida)
    assert linha == ("casa_p2: planta=0 vista=6 corte=2 fora=0 | provada=1 ambientes=15 "
                     "m2=83.1 paredes_m=120.5"), linha
    assert f("casa_p2", d, None) == ""                       # página sem medição injetada
    assert f("casa_p2", d, {"n_rooms": 0, "walls_m": 0}) == ""  # mediu nada
    assert f("casa_p2", {}, medida) == ""                    # texto não lido (retomada)
    # só parede medida também conta, e a escala só declarada fica dita
    so_parede = f("casa_p0", d, {"n_rooms": 0, "walls_m": 44.9, "escala_validada": False})
    assert "provada=0 ambientes=0 m2=0 paredes_m=44.9" in so_parede, so_parede


# ── 2. as vistas do export do Revit ──────────────────────────────────────────

PLANTA_AGUA = "HIDRÁULICO PAV_ TÉRREO"
PLANTA_ESGOTO = "SANITÁRIO PAV_ TÉRREO"


def _b(tipo, vista, n, numero=7613000, variante=False):
    meio = "V%d" % (numero % 100) if variante else str(numero)
    return BlockCount(name="%s-%s-%s" % (tipo, meio, vista), count=n, layer="0",
                      positions=[(float(i), 0.0) for i in range(n)])


def _caso(det_na_conta=0):
    """As duas plantas do térreo, a cozinha e o banheiro em detalhe em planta
    ("DET_ …", que a leitura por folha tira: count 0) e em detalhe 3D (a vista
    com o nome do cômodo, que fica)."""
    return [
        _b("Joelho 90 - Agua Fria", PLANTA_AGUA, 13),
        _b("Registro de Gaveta - 25mm", PLANTA_AGUA, 4),
        _b("Joelho 45_90 - Esgoto", PLANTA_ESGOTO, 38),
        _b("Ralo Seco - 100mm", PLANTA_ESGOTO, 2),
        _b("Joelho 90 - Agua Fria", "DET_ COZINHA", det_na_conta),
        _b("Joelho 45_90 - Esgoto", "DET_ COZINHA", det_na_conta),
        _b("Joelho 90 - Agua Fria", "COZINHA", 2),
        _b("Joelho 45_90 - Esgoto", "COZINHA", 2, variante=True),
        _b("Registro de Gaveta - 25mm", "COZINHA", 1),
        _b("Joelho 45_90 - Esgoto", "DET_ BANHEIRO 01", det_na_conta),
        _b("Joelho 45_90 - Esgoto", "BANHEIRO 01", 9),
        _b("Ralo Seco - 100mm", "BANHEIRO 01", 1),
        # peça acima do corte da planta: só o detalhe 3D mostra
        _b("Ponto de Consumo - Chuveiro", "BANHEIRO 01", 1),
        BlockCount(name="Carimbo A1", count=1, layer="0", positions=[(0.0, 0.0)]),
    ]


def test_a_vista_com_o_nome_do_detalhe_e_irma_e_o_registro_diz_quanto_repete():
    r = vistas_do_revit(_caso())
    assert r["vistas"] == 6 and r["plantas"] == 2 and r["cortes"] == 0, r
    # [peças que ficaram na conta, peças de família que as plantas já têm]
    assert r["irmas"] == {"cozinha": [5, 5], "banheiro 01": [11, 10]}, r["irmas"]
    assert r["fora"] == {} and r["sem_tipo"] == {}, r      # os "DET_" saíram (count 0)
    assert r["pecas"] == 13 + 4 + 38 + 2 + 5 + 11, r["pecas"]


def test_o_detalhe_que_a_folha_nao_tirou_aparece_em_fora():
    r = vistas_do_revit(_caso(det_na_conta=3))
    assert r["fora"] == {"det cozinha": [6, 6], "det banheiro 01": [3, 3]}, r["fora"]
    # as irmãs continuam irmãs: a régua é o NOME, não o que saiu
    assert set(r["irmas"]) == {"cozinha", "banheiro 01"}


def test_planta_nunca_e_irma_de_detalhe():
    # "DET_ TÉRREO" ao lado da planta "TÉRREO": a planta tem tipo, não é irmã
    blocos = [_b("Tomada", "TÉRREO", 10), _b("Tomada", "DET_ TÉRREO", 2),
              _b("Tomada", "SALA TÉCNICA", 3)]
    r = vistas_do_revit(blocos)
    assert r["irmas"] == {}, r
    assert r["plantas"] == 1 and r["fora"] == {"det terreo": [2, 2]}, r
    # vista sem tipo que não é irmã de ninguém fica dita à parte
    assert r["sem_tipo"] == {"sala tecnica": 3}, r


def test_vista_de_corte_conta_como_corte_e_nao_entra_no_resto():
    blocos = [_b("Janela", "PLANTA BAIXA", 4), _b("Janela", "CORTE AA", 2),
              _b("Janela", "DET_ SALA", 1), _b("Janela", "SALA", 1), _b("Porta", "SALA", 1)]
    r = vistas_do_revit(blocos)
    assert r["cortes"] == 1 and r["plantas"] == 1, r
    assert r["irmas"] == {"sala": [2, 1]}, r     # a porta só existe na irmã


def test_calado_sem_duas_vistas_e_sem_nome_do_revit():
    assert vistas_do_revit([]) == {}
    assert vistas_do_revit(None) == {}
    assert vistas_do_revit([_b("Tomada", "TÉRREO", 10)]) == {}
    comuns = [BlockCount(name="PORTA_80", count=6, layer="0", positions=[]),
              BlockCount(name="JANELA-120x100", count=4, layer="0", positions=[])]
    assert vistas_do_revit(comuns) == {}


def test_so_mede_nao_mexe_nos_blocos():
    blocos = _caso()
    antes = [(b.name, b.count, list(b.positions)) for b in blocos]
    vistas_do_revit(blocos)
    assert [(b.name, b.count, list(b.positions)) for b in blocos] == antes


# ── 3. o título dos desenhos sem tipo no log da leitura por folha ────────────

def _ex(aplicada, lista):
    f = {"aplicada": aplicada, "motivo": "só plantas de um andar — nada muda",
         "desenhos_lista": lista, "medida": {"neutro": {"m": 297.0, "m2": 2.4, "blocos": 118}},
         "antes": {"comprimento": 10, "area": 1, "blocos": 5},
         "depois": {"comprimento": 8, "area": 1, "blocos": 4}}
    return types.SimpleNamespace(folhas=f)


LISTA = [{"folha": "Layout1", "titulo": "DET. COZINHA", "tipo": "fora", "andares": 1},
         {"folha": "Layout1", "titulo": "PLANTA BAIXA", "tipo": "planta", "andares": 1},
         {"folha": "Layout1", "titulo": "", "tipo": "", "andares": 1},
         {"folha": "Layout1", "titulo": "LEGENDA DE TUBOS", "tipo": "", "andares": 1}]


def test_o_log_da_folha_diz_o_titulo_de_cada_desenho_sem_tipo():
    import main
    linha = main._leitura_por_folha_resumo(_ex(True, LISTA))
    assert "neutros=2" in linha and "neutro_titulos=[—|LEGENDA DE TUBOS]" in linha, linha
    nao = main._leitura_por_folha_resumo(_ex(False, LISTA))
    assert "aplicada=nao" in nao and "neutro_titulos=[—|LEGENDA DE TUBOS]" in nao, nao


def test_sem_desenho_sem_tipo_o_log_nao_ganha_nada():
    import main
    linha = main._leitura_por_folha_resumo(_ex(True, LISTA[:2]))
    assert "neutro_titulos" not in linha, linha


# ── as amarras ───────────────────────────────────────────────────────────────

def _dxf_do_revit(tmp_path):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i, (tipo, vista, n) in enumerate([
            ("Joelho 45_90 - Esgoto", PLANTA_ESGOTO, 6), ("Ralo Seco - 100mm", PLANTA_ESGOTO, 2),
            ("Joelho 45_90 - Esgoto", "DET_ COZINHA", 2), ("Joelho 45_90 - Esgoto", "COZINHA", 2)]):
        nome = "%s-%d-%s" % (tipo, 7613000 + i, vista)
        blk = doc.blocks.new(name=nome)
        blk.add_line((0, 0), (0.1, 0.1))
        for k in range(n):
            msp.add_blockref(nome, (i * 12.0 + k, 0.0))
    msp.add_line((0, 5), (20, 5), dxfattribs={"layer": "PAREDE"})
    caminho = os.path.join(str(tmp_path), "folha.dxf")
    doc.saveas(caminho)
    return caminho


def test_a_extracao_guarda_o_registro_e_ele_nao_vai_pro_prompt(tmp_path):
    ex = dx.extract_dxf(_dxf_do_revit(tmp_path))
    reg = (ex.metadata or {}).get("vistas_do_revit")
    assert reg and reg["vistas"] == 3 and reg["irmas"] == {"cozinha": [2, 2]}, reg
    prompt = ex.to_structured_prompt()
    # 🪤 chave nova no metadata sai crua no prompt se não estiver na lista
    assert "vistas_do_revit" not in prompt and "irmas" not in prompt
    src = _fonte("dwg_extractor.py")
    ini = src.index("_METADADOS_FORA_DO_PROMPT = frozenset({")
    assert '"vistas_do_revit"' in src[ini:src.index("})", ini)]


def test_arquivo_sem_nome_do_revit_nao_ganha_registro(tmp_path):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    blk = doc.blocks.new(name="PORTA_80")
    blk.add_line((0, 0), (0.8, 0))
    for k in range(3):
        doc.modelspace().add_blockref("PORTA_80", (k * 3.0, 0.0))
    caminho = os.path.join(str(tmp_path), "comum.dxf")
    doc.saveas(caminho)
    assert "vistas_do_revit" not in (dx.extract_dxf(caminho).metadata or {})


def test_os_dois_stages_sao_de_diagnostico():
    import main
    assert "motor:vistas-do-revit" in main._STAGES_DIAGNOSTICO
    assert "pdfvec:desenhos-da-pagina" in main._STAGES_DIAGNOSTICO


def test_cada_log_tem_o_try_dele():
    # 🪤 06/12: log novo dentro do try de outro log come a linha do vizinho
    src = _fonte("main.py")
    i = src.index('"motor:vistas-do-revit",\n', src.index('_vr = dict((extraction.metadata'))
    antes = src[:i]
    assert antes.rindex("try:") > antes.rindex("[copia-entre-vistas] log falhou"), "fora do try próprio"
    j = src.index('_log_error("pdfvec:desenhos-da-pagina"')
    antes = src[:j]
    # depois do bloco inteiro da medição (o except dela), e antes da IA
    assert antes.rindex("try:") > antes.rindex('_log_error("pdfvec:promo-falhou"'), "dentro do try da medição"
    assert j < src.index("# 3. Analisar com IA", j)


def test_o_texto_e_lido_antes_de_ser_apagado_e_a_retomada_fica_vazia():
    src = _fonte("main.py")
    le = src.index("_desenhos_da_pagina = _desenhos_ditos_no_texto(_texto_inteiro)")
    assert src.rindex("extract_text(pdf_path, page_index", 0, le) < le < src.index("del _texto_inteiro", le)
    # nasce vazio a cada página: a retomada (que não relê o texto) não herda a anterior
    zera = src.index("_desenhos_da_pagina = {}")
    assert src.rindex("_stem = f\"{os.path.splitext(os.path.basename(pdf_path))[0]}_p{page_index}\"", 0, zera) > 0
    assert zera < le
