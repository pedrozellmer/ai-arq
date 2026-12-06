# -*- coding: utf-8 -*-
"""A regra da soma rebaixava linha que não somou nada (06/12/2026).

Medido nas 1.189 linhas com a marca de soma em 90 dias:

  · o "+" faz parte do NOME do bloco ('Tq02+ct25_p', "TOMADA DUPLA 2P+T10A…")
    — 7 linhas em 5 projetos, todas contagem direta de um bloco só;
  · a nota CONFERE um total com rótulo do qual a linha é só uma parcela
    ("os blocos somam 9 (TIPO A) + 3 (tipo2) = 12", na linha de 9) — 1 linha;
  · a palavra "soma" fala dos nomes que o CONVERSOR deu à mesma peça — e quem
    juntou foi o extrator, que imprime "[2 nomes do conversor, mesma peca]" na
    CONTAGEM DE BLOCOS. 60 linhas rebaixadas contra 246 com selo: sorteio de
    redação da IA sobre o mesmo fato.

🔑 Chave SOMA_POUPA_NOME_E_CONVERSOR, nasce em 0: com 0 só ANOTA em
`motor:soma-poupada`; com 1 a linha deixa de ser rebaixada. Só poupa — nunca
promove linha que chegou estimada.

Os controles valem tanto quanto os casos: toda soma de verdade vista na mesma
medição tem de continuar caindo COM a chave ligada.
"""
import ast
import os
import re
import sys

import pytest

_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _BACKEND)

from engine_rules import (   # noqa: E402
    MARCA_SOMA,
    a_fonte_declarada_e_uma_soma as fonte_e_soma,
    contagens_juntadas_do_conversor,
    selo_apos_regra_da_soma as aplicar,
)


def _poupa(liga, grupos=()):
    return {"liga": liga, "grupos": set(grupos), "achados": []}


# ───────────── os três casos, com a redação medida (nomes trocados) ─────────────

NOME = [
    ("Fonte: 2 INSERTs do bloco 'Tq02+ct25_p' (CONTAGEM DE BLOCOS). Nome sugere "
     "tanque (Tq02) com cuba (ct25). Confirmar com memorial.", 2),
    ("Fonte: 1 INSERT do bloco 'L510+c510_p' (CONTAGEM DE BLOCOS).", 1),
    ("Fonte: 2 INSERTs do bloco 'L51+cs1v_p' (CONTAGEM DE BLOCOS).", 2),
    ("Fonte: 1 INSERT do bloco 'TOMADA DUPLA 2P+T10A-250V EMBUTIDA NA PAREDE "
     "H110cm EM CAIXA 4X2 PVC' (CONTAGEM DE BLOCOS).", 1),
    ('Fonte: 3 INSERTs do bloco "Lv40+c40_p" no layer LOUCAS.', 3),
]

CONFERENCIA = [
    ("Fonte: 9 INSERTs do bloco 'CAMERA TIPO A'. Atenção: a legenda lista 29 "
     "etiquetas; os blocos inseridos somam apenas 9 (TIPO A M31-LVE) + 3 (tipo2) "
     "= 12. Divergência de 17 câmeras — confirmar.", 9),
    ("Fonte: 3 INSERTs do bloco 'tipo2'. Os blocos inseridos dão 9 (TIPO A1) + "
     "3 (tipo2) = 12.", 3),
    ("Fonte: 4 un do bloco 'X'. Conferência: 4 un (pav. 1) + 6 un (pav. 2) = 10.", 4),
    ("Fonte: 6 un do bloco 'X'. Conferência: 4 un (1º pav) + 6 un (2º pav) = 10.", 6),
]
# 🪤 Sem dígito no fim do rótulo a regra velha nem rebaixa ("9 (TIPO A) + 3"):
# o caso medido só caía porque o rótulo era um modelo com número.

#: (observação, quantidade, N de nomes) — as seis redações vistas no acervo
CONVERSOR = [
    ("Fonte: 27 INSERTs do bloco 'XX-JE_90_PVC' na prancha (2 nomes do conversor "
     "somados pois geometria idêntica, conforme metadados). Diâmetro a confirmar.", 27, 2),
    ("Fonte: 12 INSERTs do bloco 'XX-TERMINAL_VENT' (soma de 2 nomes do conversor, "
     "mesma peça conforme nota DXF). Bloco NÃO consta na planta repetida.", 12, 2),
    ("Fonte: 2 INSERTs do bloco 'XX-CX_DERIVACAO' (CONTAGEM DE BLOCOS — 2 nomes do "
     "conversor, mesma peça, já somados pelo extrator).", 2, 2),
    ("Fonte: 2 INSERTs do bloco 'CONTAINER' (seção CONTAGEM DE BLOCOS, 2 nomes do "
     "conversor somados por geometria idêntica). Texto confirma função.", 2, 2),
    ("Fonte: CONTAGEM DE BLOCOS — 'CHURRASQUEIRA-R02': soma de 6 nomes do "
     "conversor = 17 un. Distribuídas pelos pavimentos.", 17, 6),
    ("Fonte: bloco 'Pingadeira para Esquadrias' — 2 un (2 nomes do conversor "
     "somados). Confirmar material.", 2, 2),
    ("Fonte: 6 INSERTs do bloco 'Uniao - Rosca - L02' (3 nomes do conversor "
     "somados, mesma peça). Inclui 1 unidade espelhada.", 6, 3),
]

TODOS = ([(o, q, ()) for o, q in NOME] + [(o, q, ()) for o, q in CONFERENCIA]
         + [(o, q, {(q, n)}) for o, q, n in CONVERSOR])


@pytest.mark.parametrize("obs,q,grupos", TODOS)
def test_sem_a_chave_a_regra_e_a_de_antes(obs, q, grupos):
    """O defeito existe (controle do próprio teste) e a função sem `poupa` não
    mudou: os três casos seguem rebaixados."""
    assert fonte_e_soma(obs, q)
    conf, nova, somou = aplicar("confirmado", obs, q)
    assert (conf, somou) == ("estimado", True)
    assert nova.startswith(MARCA_SOMA)


@pytest.mark.parametrize("obs,q,grupos", TODOS)
def test_com_a_chave_em_0_so_anota(obs, q, grupos):
    p = _poupa(False, grupos)
    conf, nova, somou = aplicar("confirmado", obs, q, p)
    assert (conf, somou) == ("estimado", True), "chave em 0 mudou a planilha"
    assert nova.startswith(MARCA_SOMA)
    assert len(p["achados"]) == 1, p["achados"]


@pytest.mark.parametrize("obs,q,grupos", TODOS)
def test_com_a_chave_em_1_a_linha_fica_com_o_selo(obs, q, grupos):
    p = _poupa(True, grupos)
    conf, nova, somou = aplicar("confirmado", obs, q, p)
    assert (conf, nova, somou) == ("confirmado", obs, False)
    assert len(p["achados"]) == 1


def test_o_motivo_anotado_diz_qual_dos_tres():
    for casos, motivo in ((NOME, "nome"), (CONFERENCIA, "conferencia")):
        for obs, q in casos:
            p = _poupa(False)
            aplicar("confirmado", obs, q, p)
            assert p["achados"][0].startswith(motivo + " ("), p["achados"]
    for obs, q, n in CONVERSOR:
        p = _poupa(False, {(q, n)})
        aplicar("confirmado", obs, q, p)
        assert p["achados"][0].startswith("conversor ("), p["achados"]


# ───────────── controles: soma de verdade cai COM a chave ligada ─────────────

SOMAS_DE_VERDADE = [
    # nomes somados, cada um com sua contagem
    ("Fonte: INSERTs dos blocos 'Pendente - SOL P-96' (1 un) + 'Pendente - SOL "
     "PP-10' (1 un) + '-11' (1 un) = 3 un (CONTAGEM DE BLOCOS).", 3, ()),
    ("Fonte: CONTAGEM DE BLOCOS — 'bomba (tipo 1)': 3 un + 'bomba (tipo 2)': 1 un "
     "= 4 un total.", 4, ()),
    # ids de instância colados, FORA das aspas
    ("Fonte: contagem de blocos 'Function__ - 50 x 140mm' na seção ESQUADRIAS: "
     "10435462+10435463+V751+V752 = 4 un.", 4, ()),
    ("Fonte: contagem de blocos 'Luminária Quadrada 62x62': 1236620+V209 = 2 un.", 2, ()),
    # dígito dos dois lados, mesmo dentro de aspas, segue sendo conta
    ("Fonte: blocos 'LAA03' tipos 1+2 somados (2+2 = 4 INSERTs).", 4, ()),
    ("Fonte: área lida do texto 'PAINEL 12MM (6+6MM)' — 18 m².", 18, ()),
    # conta entre dois nomes: o vão entre as aspas não é nome
    ("Fonte: 2 INSERTs 'X (tipo 3)' + 3 INSERTs '(tipo 4)' + 2+2+1 INSERTs 'Y'.", 10, ()),
    # aspa solta antes desloca o par — o vão começa com espaço e não é nome
    ("Fonte: caixa d'agua 'A' V1+V2 'B' = 2 un.", 2, ()),
    # a conferência rotulada: a linha É o total
    ("Fonte: blocos inseridos somam 9 (TIPO A1) + 3 (tipo2) = 12.", 12, ()),
    ("Fonte: 12 un. Os blocos dão 9 (TIPO A1) + 3 (tipo2) = 12.", 12, ()),
    # … a linha é o total e ainda "bate" com uma parcela na tolerância
    ("Fonte: os blocos dão 1190 (TIPO A1) + 3 (tipo2) + 2 (tipo3) = 1195.", 1195, ()),
    # … a conta não fecha
    ("Fonte: 9 un. Os blocos dão 9 (TIPO A1) + 3 (tipo2) = 13.", 9, ()),
    # … a linha nem é parcela
    ("Fonte: 5 un. Os blocos dão 9 (TIPO A1) + 3 (tipo2) = 12.", 5, ()),
    # o parêntese traz a QUANTIDADE, não um rótulo
    ("Fonte: Railing: tipo 1 (13) + tipo 2 (5) = 18 un.", 13, ()),
    # nomes do conversor citados numa soma de GRUPOS diferentes
    ("Fonte: bloco 'Arruela para Eletroduto' (2 un) + bloco 'Arruela Lisa' (8 un, "
     "2 nomes do conversor somados) = 10 un.", 10, {(8, 2), (10, 2)}),
    ("Fonte: soma de todos os blocos 'Suporte Tipo Gota': tipo 1 (27 un, agrupados "
     "de 13 nomes do conversor) + tipo 2 (6 un, agrupados de 5 nomes) = 33 un.",
     33, {(27, 13), (33, 13)}),
    ("Fonte: contagem de blocos 'Tall Cabinet' — tipo 1=3 un (3 nomes do conversor) "
     "+ tipo 2=2 un + tipo 3=2 un = 7 un confirmadas.", 7, {(3, 3), (7, 3)}),
    # … e a coincidência: a prancha TEM um grupo de 10 un com 2 nomes
    ("Fonte: 'Arruela A' (2 un) e 'Arruela Lisa' (8 un, 2 nomes do conversor "
     "somados), 10 un.", 10, {(10, 2)}),
    # a frase do conversor SEM a prova na extração
    (CONVERSOR[0][0], 27, ()),
    (CONVERSOR[0][0], 27, {(27, 3)}),        # outro tanto de nomes
    (CONVERSOR[0][0], 27, {(26, 2)}),        # outra contagem
    (CONVERSOR[4][0], 17, {(3, 6)}),
    # a palavra de soma longe da frase do conversor
    ("Fonte: soma dos tipos 1 e 2 do bloco 'X' (2 nomes do conversor).", 5, {(5, 2)}),
    # as somas de sempre
    ("Fonte: soma de todos os tipos de 'Montante retangular' = 6 un.", 6, ()),
    ("ESTAR 18,65 + 20,10 + 12,30 = 51,05 m²", 51.05, ()),
    ("Fonte: tipo1=5 + tipo2=1 = 6 un.", 6, ()),
]


@pytest.mark.parametrize("obs,q,grupos", SOMAS_DE_VERDADE)
def test_soma_de_verdade_continua_caindo_com_a_chave_ligada(obs, q, grupos):
    assert aplicar("confirmado", obs, q)[0] == "estimado", (
        "controle mal formado: a regra de antes nem rebaixa %r" % obs)
    p = _poupa(True, grupos)
    conf, nova, somou = aplicar("confirmado", obs, q, p)
    assert (conf, somou) == ("estimado", True), (
        "a variante poupou uma soma de verdade: %r" % obs)
    assert nova.startswith(MARCA_SOMA)
    assert not p["achados"], p["achados"]


def test_nunca_promove_linha_estimada():
    for obs, q, grupos in TODOS:
        p = _poupa(True, grupos)
        assert aplicar("estimado", obs, q, p) == ("estimado", obs, False)
        assert not p["achados"]


def test_o_que_ja_passava_continua_passando_e_nao_e_anotado():
    """Linha que a regra velha nem rebaixava não entra na conta da chave."""
    for obs, q in (("Fonte: 1 INSERT do bloco '1 tomada monofásica 2P+T 10A (piso)'.", 1),
                   ("Fonte: 4 INSERTs do bloco 'sanit+barras'.", 4),
                   ("Fonte: bloco INSERT 'Janela Maximar': 4 un (2 nomes do conversor, "
                    "mesma peça).", 4)):
        p = _poupa(True, {(4, 2)})
        assert aplicar("confirmado", obs, q, p) == ("confirmado", obs, False)
        assert not p["achados"]


# ───────────── a prova do conversor é a MESMA receita do extrator ─────────────

ezdxf = pytest.importorskip("ezdxf")


@pytest.fixture
def dxf_renomeado(tmp_path):
    """`Viga_1_1`..`Viga_4_1` idênticas (2 inserções na 1ª) → "Viga: 5 un [4
    nomes]"; `Parede_1_1` e `Parede_2_1` diferentes → não juntam; `Pilar` só."""
    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for i in range(1, 5):
        b = doc.blocks.new(name="Viga_%d_1" % i)
        b.add_line((0, 0), (3, 0))
        b.add_line((0, 0), (1, 0))
        msp.add_blockref("Viga_%d_1" % i, (i * 10, 0), dxfattribs={"layer": "EST"})
    msp.add_blockref("Viga_1_1", (70, 0), dxfattribs={"layer": "EST"})
    p1 = doc.blocks.new(name="Parede_1_1")
    p1.add_line((0, 0), (5, 0))
    msp.add_blockref("Parede_1_1", (0, 50), dxfattribs={"layer": "ARQ"})
    p2 = doc.blocks.new(name="Parede_2_1")
    for c in (5.0, 2.0, 2.0):
        p2.add_line((0, 0), (c, 0))
    msp.add_blockref("Parede_2_1", (20, 50), dxfattribs={"layer": "ARQ"})
    pil = doc.blocks.new(name="Pilar")
    pil.add_line((0, 0), (0.4, 0))
    msp.add_blockref("Pilar", (0, 90), dxfattribs={"layer": "EST"})
    caminho = str(tmp_path / "renomeado.dxf")
    doc.saveas(caminho)
    return caminho


def test_a_prova_e_exatamente_o_que_a_contagem_de_blocos_imprime(dxf_renomeado):
    """🍽️ Guarda de deriva: o conjunto que a regra usa como prova tem de ser o
    que o extrator escreve com "[N nomes do conversor" — nem mais, nem menos."""
    from dwg_extractor import extract_from_file
    ext = extract_from_file(dxf_renomeado)
    texto = ext.to_structured_prompt()
    impresso = {(int(c), int(n)) for c, n in re.findall(
        r":\s*(\d+) un\s+\[(\d+) nomes do conversor, mesma peca\]", texto)}
    assert impresso == {(5, 4)}, texto[texto.find("CONTAGEM DE BLOCOS"):][:600]
    assert contagens_juntadas_do_conversor(ext.blocks) == impresso


def test_a_prova_poupa_a_linha_do_grupo_e_so_ela(dxf_renomeado):
    from dwg_extractor import extract_from_file
    grupos = contagens_juntadas_do_conversor(extract_from_file(dxf_renomeado).blocks)
    obs = "Fonte: %d INSERTs do bloco 'Viga' (%d nomes do conversor somados, mesma peça)."
    p = _poupa(True, grupos)
    assert aplicar("confirmado", obs % (5, 4), 5, p)[0] == "confirmado"
    # a IA "arredonda" a contagem ou o tanto de nomes: sem prova, cai
    assert aplicar("confirmado", obs % (6, 4), 6, _poupa(True, grupos))[0] == "estimado"
    assert aplicar("confirmado", obs % (5, 2), 5, _poupa(True, grupos))[0] == "estimado"


def test_sem_blocos_nao_ha_prova():
    assert contagens_juntadas_do_conversor(None) == set()
    assert contagens_juntadas_do_conversor([]) == set()


# ───────────── a ligação no motor ─────────────

def _main():
    with open(os.path.join(_BACKEND, "main.py"), encoding="utf-8") as f:
        return f.read()


def test_a_chave_nasce_em_0_e_e_avaliavel():
    fonte = _main()
    arv = ast.parse(fonte)
    chaves = next(n.value for n in ast.walk(arv) if isinstance(n, ast.Assign)
                  and any(getattr(t, "id", "") == "_CHAVES_AVALIAVEIS" for t in n.targets))
    assert "SOMA_POUPA_NOME_E_CONVERSOR" in {
        c.value for c in ast.walk(chaves) if isinstance(c, ast.Constant)}
    # lida pelo `_chave_do_job` SEM padrão próprio (o padrão dele é "0") e
    # comparada com "1"
    leituras = [n for n in ast.walk(arv) if isinstance(n, ast.Compare)
                and isinstance(n.left, ast.Call)
                and getattr(n.left.func, "id", "") == "_chave_do_job"
                and any(isinstance(a, ast.Constant)
                        and a.value == "SOMA_POUPA_NOME_E_CONVERSOR" for a in n.left.args)]
    assert len(leituras) == 1
    assert len(leituras[0].left.args) == 2 and not leituras[0].left.keywords
    assert isinstance(leituras[0].ops[0], ast.Eq)
    assert leituras[0].comparators[0].value == "1"


def test_a_trava_recebe_o_dicionario_e_o_alcance_vai_pro_log():
    fonte = _main()
    arv = ast.parse(fonte)
    chamadas = [n for n in ast.walk(arv) if isinstance(n, ast.Call)
                and getattr(n.func, "id", "") == "_regra_soma"]
    assert len(chamadas) == 1
    assert [getattr(a, "id", "") for a in chamadas[0].args] == ["conf", "obs_raw", "qty"]
    assert [(k.arg, getattr(k.value, "id", "")) for k in chamadas[0].keywords] == [
        ("poupa", "_poupa_soma")]
    stages = next(n.value for n in ast.walk(arv) if isinstance(n, ast.Assign)
                  and any(getattr(t, "id", "") == "_STAGES_DIAGNOSTICO" for t in n.targets))
    assert "motor:soma-poupada" in {
        c.value for c in ast.walk(stages) if isinstance(c, ast.Constant)}
    logs = [n for n in ast.walk(arv) if isinstance(n, ast.Call)
            and getattr(n.func, "id", "") == "_log_error" and n.args
            and isinstance(n.args[0], ast.Constant)
            and n.args[0].value == "motor:soma-poupada"]
    assert len(logs) == 1
    assert any(k.arg == "severity" and getattr(k.value, "value", "") == "info"
               for k in logs[0].keywords)
