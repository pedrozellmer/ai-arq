# -*- coding: utf-8 -*-
"""O arquivo que o NOME diz ser de corte ou elevação — registro que só MEDE.

🩸 13/12/2026. Uma escola veio em 8 DXF exportados do Revit: 2 plantas, 5 cortes
e as elevações, um arquivo cada. As esquadrias contadas em cada corte e nas
elevações viraram linha com selo, ao lado das mesmas peças nas plantas.

O registro `motor:vistas-do-revit` não viu: ele lê o nome da vista dentro do
nome do bloco, e ali a vista se chama só "dd", "ee" — a palavra "corte" está no
nome do ARQUIVO. E a régua que tira do corte a família que a planta já conta
compara dentro do arquivo; aqui a planta era outro arquivo do projeto.

→ `motor:corte-entre-arquivos`: nos arquivos de corte pelo nome, quantas peças
são de família que os outros arquivos de CAD do projeto também contam, e
quantas linhas de contagem da planilha vieram deles.

🔑 O que este arquivo guarda: a régua do nome, a conta, os casos em que ela se
cala, e as amarras (só mede, stage de diagnóstico, try próprio).
"""
import os
import sys

import ezdxf

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import BlockCount, familias_na_conta  # noqa: E402
from engine_rules import (arquivo_de_corte_pelo_nome, corte_entre_arquivos,  # noqa: E402
                          linhas_de_arquivo_de_corte)


def _fonte(nome):
    with open(os.path.join(os.path.dirname(_AQUI), nome), encoding="utf-8") as f:
        return f.read()


def _b(tipo, vista, n, numero=7613000):
    return BlockCount(name="%s-%d-%s" % (tipo, numero, vista), count=n, layer="0",
                      positions=[(float(i), 0.0) for i in range(n)])


# ── 1. a régua do nome ───────────────────────────────────────────────────────

def test_o_nome_do_arquivo_diz_que_e_corte_elevacao_ou_fachada():
    for nome in ["corte dd.dxf", "CORTE_AA.dxf", "corte1.dxf", "Cortes.dwg",
                 "elevacoes.dxf", "Elevações.dxf", "ELEV-01.dxf", "FACHADA FRONTAL.dxf",
                 "fachadas_libredwg.dxf", "corte bb.slim.dxf", "seção transversal.dxf",
                 "pasta/do/envio/corte cc.dxf",
                 # o ref_sheet da linha: o arquivo e a dica da leitura
                 "corte dd.dxf (Esquadrias – caixilhos)"]:
        assert arquivo_de_corte_pelo_nome(nome), nome


def test_planta_vista_e_palavra_parecida_nao_sao_corte():
    for nome in ["planta terreo.dxf", "planta superior.dxf", "arquitetura.dxf",
                 # 🪤 no Revit "vista" também é nome de vista de planta
                 "Vista 7 pavto.dxf", "vistas.dxf",
                 # diz planta junto: fica do lado dos outros
                 "PLANTA E CORTES.dxf", "corte aa - cobertura.dxf", "fachada e terreo.dxf",
                 # letra colada não é a palavra
                 "recorte.dxf", "cortesia.dxf", "escorte.dxf", "elevador.dxf",
                 "", None]:
        assert not arquivo_de_corte_pelo_nome(nome), nome


# ── 2. a conta entre os arquivos ─────────────────────────────────────────────

PLANTAS = {
    "planta terreo.dxf": {"Janela - 120x100": 10, "Porta - 80x210": 6, "Carimbo": 1},
    "planta superior.dxf": {"Janela - 120x100": 8, "Porta - 80x210": 5},
}
CORTES = {
    # as 4 janelas que o corte atravessa, e as terças que só ele mostra
    "corte aa.dxf": {"Janela - 120x100": 4, "Terça - 6x12": 118, "Carimbo": 1},
    # a elevação mostra MAIS portas do que as plantas contam (11): é o único
    # registro das outras — entra em na_planta, não em cabe
    "elevacoes.dxf": {"Janela - 120x100": 18, "Porta - 80x210": 12, "Brise - 30": 40},
}


def test_o_registro_diz_o_que_o_corte_repete_dos_outros_arquivos():
    r = corte_entre_arquivos({**PLANTAS, **CORTES})
    assert r["cortes"] == 2 and r["outros"] == 2, r
    assert r["pecas"] == (4 + 118 + 1) + (18 + 12 + 40), r
    # janela 4 + carimbo 1 | janela 18 + porta 12
    assert r["na_planta"] == 5 + 30, r
    # a porta da elevação (12) passa do que as plantas contam (6 + 5): não cabe
    assert r["cabe"] == 5 + 18, r
    assert r["so_no_corte"] == 118 + 40, r
    assert r["arquivos"] == {"corte aa.dxf": [123, 5, 5], "elevacoes.dxf": [70, 30, 18]}, r
    # [nos cortes, nos outros], a que mais repete primeiro
    assert list(r["familias"].items()) == [
        ("Janela - 120x100", [22, 18]), ("Porta - 80x210", [12, 11]), ("Carimbo", [1, 1])], r


def test_a_fronteira_do_cabe_e_no_maximo_o_que_os_outros_contam():
    base = {"planta.dxf": {"Janela": 10}}
    assert corte_entre_arquivos({**base, "corte aa.dxf": {"Janela": 10}})["cabe"] == 10
    assert corte_entre_arquivos({**base, "corte aa.dxf": {"Janela": 11}})["cabe"] == 0
    # cada arquivo de corte é medido sozinho contra os outros: dois cortes de 6
    # cabem os dois (o mesmo trecho visto de dois lados), embora somem 12
    r = corte_entre_arquivos({**base, "corte aa.dxf": {"Janela": 6}, "corte bb.dxf": {"Janela": 6}})
    assert r["cabe"] == 12 and r["familias"] == {"Janela": [12, 10]}, r


def test_o_arquivo_de_corte_nao_conta_como_planta_de_outro_corte():
    # família que só os cortes têm não está "na planta"
    r = corte_entre_arquivos({"planta.dxf": {"Porta": 3},
                              "corte aa.dxf": {"Terça": 9}, "corte bb.dxf": {"Terça": 9}})
    assert r["na_planta"] == 0 and r["so_no_corte"] == 18 and r["familias"] == {}, r


def test_calado_sem_corte_sem_outro_arquivo_ou_sem_peca():
    assert corte_entre_arquivos(None) == {}
    assert corte_entre_arquivos({}) == {}
    assert corte_entre_arquivos(PLANTAS) == {}                  # nenhum corte pelo nome
    assert corte_entre_arquivos(CORTES) == {}                   # só cortes: sem com quem comparar
    # arquivo sem peça na conta não é "outro arquivo"
    assert corte_entre_arquivos({"planta.dxf": {}, "corte aa.dxf": {"Janela": 2}}) == {}
    assert corte_entre_arquivos({"planta.dxf": {"Janela": 0}, "corte aa.dxf": {"Janela": 2}}) == {}
    # valor estragado não derruba a conta
    r = corte_entre_arquivos({"planta.dxf": {"Janela": 4, "Porta": "x"},
                              "corte aa.dxf": {"Janela": 2, "": 7, "Porta": None}})
    assert r["pecas"] == 2 and r["na_planta"] == 2, r


def test_so_mede_nao_mexe_na_entrada():
    entrada = {a: dict(d) for a, d in {**PLANTAS, **CORTES}.items()}
    copia = {a: dict(d) for a, d in entrada.items()}
    corte_entre_arquivos(entrada)
    assert entrada == copia


# ── 3. as famílias na conta de um arquivo ────────────────────────────────────

def test_a_familia_do_revit_e_a_mesma_em_qualquer_vista():
    blocos = [_b("Janela - 120x100", "dd", 3, numero=7613001),
              _b("Janela - 120x100", "ee", 2, numero=7613002),
              _b("Porta - 80x210", "PLANTA TÉRREO", 6),
              _b("Porta - 80x210", "dd", 0),                       # zerada: fora
              BlockCount(name="*U12", count=9, layer="0", positions=[]),   # anônimo: fora
              BlockCount(name="PORTA_80", count=4, layer="0", positions=[]),
              BlockCount(name="Lavatório[16]_3", count=1, layer="0", positions=[]),
              BlockCount(name="Lavatório", count=1, layer="0", positions=[])]
    antes = [(b.name, b.count, list(b.positions)) for b in blocos]
    f = familias_na_conta(blocos)
    assert f == {"Porta - 80x210": 6, "Janela - 120x100": 5, "PORTA_80": 4, "Lavatório": 2}, f
    assert list(f)[0] == "Porta - 80x210"                       # as de mais peças primeiro
    assert [(b.name, b.count, list(b.positions)) for b in blocos] == antes
    assert familias_na_conta([]) == {} and familias_na_conta(None) == {}


def test_no_maximo_400_familias_as_de_mais_pecas():
    blocos = [BlockCount(name="B%03d" % i, count=i + 1, layer="0", positions=[])
              for i in range(450)]
    f = familias_na_conta(blocos)
    assert len(f) == 400 and "B449" in f and "B049" not in f and "B050" in f


def _dxf(tmp_path, nome, pecas):
    """Um DXF com blocos de nome do Revit: [(família - tipo, vista, quantas)]."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for i, (tipo, vista, n) in enumerate(pecas):
        bloco = "%s-%d-%s" % (tipo, 7613000 + i, vista)
        blk = doc.blocks.new(name=bloco)
        blk.add_line((0, 0), (0.1, 0.1))
        for k in range(n):
            msp.add_blockref(bloco, (i * 12.0 + k, 0.0))
    msp.add_line((0, 5), (20, 5), dxfattribs={"layer": "PAREDE"})
    caminho = os.path.join(str(tmp_path), nome)
    doc.saveas(caminho)
    return caminho


def test_pela_extracao_o_corte_de_vista_sem_nome_aparece_no_registro(tmp_path):
    # o caso: a vista se chama só "dd" / "ee"; quem diz corte é o arquivo
    planta = dx.extract_dxf(_dxf(tmp_path, "planta terreo.dxf", [
        ("Caixilho Maxim-ar - 75x100", "TÉRREO", 6), ("Porta - 80x210", "TÉRREO", 4)]))
    corte = dx.extract_dxf(_dxf(tmp_path, "corte dd.dxf", [
        ("Caixilho Maxim-ar - 75x100", "dd", 2), ("Caixilho Maxim-ar - 75x100", "ee", 3),
        ("Terça - 6x12", "dd", 7)]))
    # o registro antigo não reconhece o corte (é o defeito que motivou este)
    assert (corte.metadata or {}).get("vistas_do_revit", {}).get("cortes") == 0
    r = corte_entre_arquivos({"planta terreo.dxf": familias_na_conta(planta.blocks),
                              "corte dd.dxf": familias_na_conta(corte.blocks)})
    assert r["arquivos"] == {"corte dd.dxf": [12, 5, 5]}, r
    assert r["familias"] == {"Caixilho Maxim-ar - 75x100": [5, 6]}, r
    # nada novo vai pro prompt: o registro não mora no metadata
    for ex in (planta, corte):
        assert "familias_na_conta" not in (ex.metadata or {})
        assert "familias_na_conta" not in ex.to_structured_prompt()


# ── 4. as linhas da planilha que vieram do arquivo de corte ──────────────────

def _linha(ref, un="un", q=3, selo="confirmado", obs=""):
    return {"description": "Caixilho maxim-ar", "unit": un, "quantity": q,
            "confidence": selo, "ref_sheet": ref, "observations": obs}


def test_conta_as_linhas_de_contagem_do_arquivo_de_corte():
    from engine_rules import MARCA_MESMA_ESQUADRIA
    itens = [
        _linha("corte dd.dxf", q=5, obs="⚠ Este serviço aparece em 7 pranchas do projeto (…)"),
        _linha("elevacoes.dxf (Fachada norte)", q=8, obs=MARCA_MESMA_ESQUADRIA + ": o código JA4…"),
        _linha("corte dd.dxf", q=2),                              # com selo, sem aviso
        _linha("corte ee.dxf", q=4, selo="estimado"),             # sem selo
        _linha("corte dd.dxf", un="m²", q=31.0),                  # não é contagem
        _linha("corte dd.dxf", q=0),                              # zerada
        _linha("planta terreo.dxf", q=10),                        # planta
        _linha("", q=1),
    ]
    antes = [dict(i) for i in itens]
    r = linhas_de_arquivo_de_corte(itens)
    assert r == {"linhas": 4, "com_selo": 3, "un_com_selo": 15, "com_aviso": 2}, r
    assert itens == antes
    assert linhas_de_arquivo_de_corte(None) == {
        "linhas": 0, "com_selo": 0, "un_com_selo": 0, "com_aviso": 0}


def test_le_o_selo_do_objeto_da_planilha():
    import types
    selo = types.SimpleNamespace(value="confirmado")
    it = types.SimpleNamespace(description="Janela", unit="UN", quantity="6",
                               confidence=selo, ref_sheet="Elevações.dxf", observations=None)
    assert linhas_de_arquivo_de_corte([it]) == {
        "linhas": 1, "com_selo": 1, "un_com_selo": 6, "com_aviso": 0}


# ── as amarras ───────────────────────────────────────────────────────────────

def test_o_stage_e_de_diagnostico():
    import main
    assert "motor:corte-entre-arquivos" in main._STAGES_DIAGNOSTICO


def test_o_log_so_mede_e_tem_o_try_dele():
    src = _fonte("main.py")
    i = src.index('"motor:corte-entre-arquivos",\n', src.index("_ca = _corte_arqs(_fpa)"))
    antes = src[:i]
    # 🪤 06/12: log novo dentro do try de outro log come a linha do vizinho
    assert antes.rindex("try:") > antes.rindex("[bloco-sem-linha] nao-fatal"), "fora do try próprio"
    fim = src.index("[corte-entre-arquivos] log falhou", i)
    bloco = src[antes.rindex("# 📏 13/12/2026"):fim]
    # só lê `all_items`: nenhuma atribuição a linha, selo ou aviso do projeto
    for proibido in (".confidence =", ".quantity =", ".observations =", "all_items =",
                     "all_items.", "project_data"):
        assert proibido not in bloco, proibido
    # e sai antes de a planilha ser escrita
    assert fim < src.index("generate_spreadsheet(project_data, all_items, output_path", fim)


def test_cada_arquivo_guarda_as_familias_no_try_dele():
    src = _fonte("main.py")
    i = src.index("_familias_por_arquivo[_dxf_nome] = _fam_conta(")
    antes = src[:i]
    assert antes.rindex("try:") > antes.rindex("[bloco-sem-linha] {os.path.basename(dxf_path)}")
    # o cofre nasce antes do laço dos arquivos
    assert src.index("_familias_por_arquivo = {}") < src.index(
        "for idx, dxf_path in enumerate(dxf_paths):")
