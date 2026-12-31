# -*- coding: utf-8 -*-
"""A coluna REF. da planilha não perde o fim do nome do arquivo nem a página.

🩸 31/12/2026. A coluna cortava o `ref_sheet` nos 35 primeiros caracteres e
punha "...". O fim do nome é onde costuma estar a revisão e a extensão; e o
complemento entre parênteses (`analyzer.monta_ref_sheet`) leva a página do PDF
de várias páginas. Medido no banco antes de escrever (projetos de cliente de
dezembro/2026, sem avaliação): 14.241 linhas com a prancha gravada; em 7.400
delas (48 projetos) o nome do arquivo sozinho passa de 35 caracteres; em 2.301
o complemento sumia inteiro.

🔑 A regra (`spreadsheet.nome_da_prancha_na_ref`): nome inteiro até 60
caracteres; acima disso corta o MEIO e guarda começo e fim; a página fica
sempre; a dica da prancha fica até 30 caracteres.

🚫 O que NÃO cobre: a tela (já mostra o nome inteiro) e o que se grava no
banco. Nomes dos testes são inventados.
"""
import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import spreadsheet as sp  # noqa: E402
from analyzer import monta_ref_sheet  # noqa: E402

_N45 = "ARQ-EXE-PLANTA-BAIXA-PAVIMENTO-TERREO-R03.dwg"
_N74 = "EMPREENDIMENTO-MODELO-ARQ-EXE-PLANTA-BAIXA-PAVIMENTO-TERREO-LAYOUT-R03.dwg"
_PDF = "CADERNO-DE-PRANCHAS-EXECUTIVO-HIDRAULICA-COMPLETO-R02.pdf"
_DICA_LONGA = "HID-03 Planta de água fria do pavimento térreo e cobertura"


def test_os_nomes_de_exemplo_tem_o_tamanho_que_o_teste_diz():
    assert (len(_N45), len(_N74), len(_PDF)) == (45, 74, 57)
    assert len(_DICA_LONGA) > sp.REF_DICA_MAX


# ── o nome do arquivo ───────────────────────────────────────────────────────

def test_o_nome_que_passava_de_35_sai_inteiro_com_a_revisao():
    assert sp.nome_da_prancha_na_ref(_N45) == _N45


@pytest.mark.parametrize("tamanho", [1, 35, 36, 59, 60])
def test_ate_o_limite_o_nome_sai_inteiro(tamanho):
    nome = ("A" * 200)[:tamanho - 4] + ".dwg" if tamanho > 4 else "a"
    assert sp.nome_da_prancha_na_ref(nome) == nome


def test_acima_do_limite_corta_o_meio_e_guarda_comeco_e_fim():
    saida = sp.nome_da_prancha_na_ref(_N74)
    assert saida == "EMPREENDIMENTO-MODELO-ARQ-EXE…AVIMENTO-TERREO-LAYOUT-R03.dwg"
    assert len(saida) == sp.REF_NOME_MAX == 60
    assert saida.startswith(_N74[:29]) and saida.endswith(_N74[-sp.REF_NOME_FIM:])
    assert saida.endswith("-R03.dwg")


def test_o_primeiro_nome_acima_do_limite_ja_corta():
    nome = "B" * 57 + ".dwg"                    # 61 caracteres
    saida = sp.nome_da_prancha_na_ref(nome)
    assert saida == "B" * 29 + "…" + "B" * 26 + ".dwg"
    assert len(saida) == 60


def test_o_corte_antigo_nao_volta():
    for nome in (_N45, _N74, _PDF, monta_ref_sheet(_PDF, 2, 9, _DICA_LONGA)):
        saida = sp.nome_da_prancha_na_ref(nome)
        assert "..." not in saida, saida
        assert saida != nome[:35] + "..."


def test_dois_arquivos_que_so_diferem_na_revisao_saem_diferentes():
    a, b = _N74, _N74.replace("-R03.dwg", "-R04.dwg")
    assert a[:35] == b[:35]                     # no corte antigo eram iguais
    assert sp.nome_da_prancha_na_ref(a) != sp.nome_da_prancha_na_ref(b)


@pytest.mark.parametrize("vazio", ["", None, "   "])
def test_sem_prancha_nao_sai_nada(vazio):
    assert sp.nome_da_prancha_na_ref(vazio) == ""


# ── o complemento: página e dica ────────────────────────────────────────────

def test_a_pagina_sobrevive_ao_nome_comprido():
    assert sp.nome_da_prancha_na_ref(monta_ref_sheet(_PDF, 2, 9, "")) == _PDF + " (p3)"
    assert sp.nome_da_prancha_na_ref(monta_ref_sheet(_N74[:-4] + ".pdf", 11, 12, "")).endswith("-R03.pdf (p12)")


def test_a_pagina_fica_e_a_dica_comprida_e_cortada_no_fim():
    saida = sp.nome_da_prancha_na_ref(monta_ref_sheet(_PDF, 2, 9, _DICA_LONGA))
    assert saida == _PDF + " (p3 · HID-03 Planta de água fria do…)"


def test_a_dica_curta_sai_inteira_com_ou_sem_pagina():
    assert sp.nome_da_prancha_na_ref(monta_ref_sheet(_PDF, 0, 9, "HID-01")) == _PDF + " (p1 · HID-01)"
    assert sp.nome_da_prancha_na_ref(monta_ref_sheet("planta.dwg", 0, 1, "ARQ-02 Layout")) == "planta.dwg (ARQ-02 Layout)"


def test_a_dica_no_limite_sai_inteira_e_uma_letra_a_mais_corta():
    no_limite = "D" * sp.REF_DICA_MAX
    assert sp.nome_da_prancha_na_ref("planta.dwg (%s)" % no_limite) == "planta.dwg (%s)" % no_limite
    assert sp.nome_da_prancha_na_ref("planta.dwg (%sX)" % no_limite) == "planta.dwg (%s…)" % no_limite


def test_os_tres_limites_sao_os_medidos():
    assert (sp.REF_NOME_MAX, sp.REF_NOME_FIM, sp.REF_DICA_MAX) == (60, 30, 30)
    assert sp.nome_da_prancha_na_ref("planta.dwg (%s)" % ("D" * 31)) == "planta.dwg (%s…)" % ("D" * 30)


def test_a_pagina_de_dois_digitos_fica_e_a_dica_comprida_e_cortada():
    saida = sp.nome_da_prancha_na_ref(monta_ref_sheet(_PDF, 11, 12, _DICA_LONGA))
    assert saida == _PDF + " (p12 · HID-03 Planta de água fria do…)"


def test_p0_com_dica_e_tudo_dica_e_o_corte_conta_desde_o_comeco():
    saida = sp.nome_da_prancha_na_ref("planta.pdf (p0 · %s)" % ("D" * 40))
    assert saida == "planta.pdf (p0 · %s…)" % ("D" * 25)


def test_o_nome_vai_ate_a_ULTIMA_extensao_antes_do_complemento():
    """🧬 Nome com ".rev (1)" no meio: o arquivo é a cadeia inteira até o
    último ".dwg (". Parando na primeira, a página virava dica e era cortada."""
    arq = "planta.rev (1) " + "C" * 60 + ".dwg"
    saida = sp.nome_da_prancha_na_ref(arq + " (p2)")
    assert saida == arq[:29] + "…" + arq[-30:] + " (p2)"


def test_a_dica_que_so_parece_pagina_nao_vira_pagina():
    # "p0" e "p3x" não são o marcador que `monta_ref_sheet` escreve.
    assert sp.nome_da_prancha_na_ref("planta.pdf (p0)") == "planta.pdf (p0)"
    assert sp.nome_da_prancha_na_ref("planta.pdf (p3x · folha)") == "planta.pdf (p3x · folha)"


def test_parenteses_dentro_do_nome_do_arquivo_continuam_sendo_nome():
    assert sp.nome_da_prancha_na_ref("planta (1).dwg") == "planta (1).dwg"
    assert sp.nome_da_prancha_na_ref("planta (1).dwg (p2)") == "planta (1).dwg (p2)"
    comprido = "C" * 60 + " (2).dwg"
    assert sp.nome_da_prancha_na_ref(comprido + " (p4)") == "C" * 29 + "…" + comprido[-30:] + " (p4)"


def test_nome_sem_extensao_e_tratado_como_nome_inteiro():
    assert sp.nome_da_prancha_na_ref("PRANCHA 01 (planta baixa)") == "PRANCHA 01 (planta baixa)"
    sem_ext = "E" * 70 + " (planta baixa do térreo)"
    saida = sp.nome_da_prancha_na_ref(sem_ext)
    assert len(saida) == 60 and saida.endswith("(planta baixa do térreo)")


def test_complemento_vazio_nao_deixa_parenteses_soltos():
    assert sp.nome_da_prancha_na_ref("planta.dwg ()") == "planta.dwg"
    assert sp.nome_da_prancha_na_ref("planta.dwg (   )") == "planta.dwg"


def test_o_contrato_com_quem_escreve_o_complemento():
    """🧬 A página e o separador são os de `analyzer.monta_ref_sheet`. Se um
    lado mudar o formato, a página volta a sumir calada: este guarda acusa."""
    for pagina in (0, 1, 8, 119):
        ref = monta_ref_sheet(_N74[:-4] + ".pdf", pagina, 200, _DICA_LONGA)
        assert " (p%d · " % (pagina + 1) in sp.nome_da_prancha_na_ref(ref), ref


# ── a coluna inteira (SINAPI + nome) ────────────────────────────────────────

class _Item:
    def __init__(self, ref_sheet, sinapi=None, unit="m2"):
        self.ref_sheet = ref_sheet
        self.sinapi_matches = sinapi or []
        self.unit = unit


def test_a_coluna_traz_o_nome_inteiro_depois_da_referencia_de_preco():
    forte = [{"codigo": "87879", "similarity": 0.9, "unidade": "m2"}]
    assert sp._build_ref_text(_Item(_N45, forte)) == "SINAPI 87879 (conf. alta) · " + _N45
    assert sp._build_ref_text(_Item(_N45)) == _N45


def test_o_sufixo_do_conversor_sai_antes_do_corte():
    sujo = _N74[:-4] + "_libredwg.dxf"
    assert sp._build_ref_text(_Item(sujo)) == sp.nome_da_prancha_na_ref(_N74)
    assert sp._build_ref_text(_Item(sujo + " (p2)")).endswith("-R03.dwg (p2)")


@pytest.mark.parametrize("vazio", ["", None])
def test_sem_prancha_a_coluna_fica_so_com_a_referencia_ou_vazia(vazio):
    assert sp._build_ref_text(_Item(vazio)) == ""
    forte = [{"codigo": "87879", "similarity": 0.9, "unidade": "m2"}]
    assert sp._build_ref_text(_Item(vazio, forte)) == "SINAPI 87879 (conf. alta)"


def test_prancha_so_de_espacos_nao_deixa_separador_solto():
    forte = [{"codigo": "87879", "similarity": 0.9, "unidade": "m2"}]
    assert sp._build_ref_text(_Item("   ", forte)) == "SINAPI 87879 (conf. alta)"
    assert sp._build_ref_text(_Item("   ")) == ""


# ── a planilha REAL ─────────────────────────────────────────────────────────

def _ref_da_planilha(ref_sheet):
    from models import BudgetItem, Confidence, ProjectData
    from openpyxl import load_workbook
    it = BudgetItem(item_num="1.1", description="Alvenaria de vedação",
                    unit="m2", quantity=12.0, ref_sheet=ref_sheet,
                    confidence=Confidence.ESTIMADO, discipline="Paredes")
    out = os.path.join(tempfile.mkdtemp(prefix="ref_nome_"), "p.xlsx")
    sp.generate_spreadsheet(ProjectData(name="projeto de teste"), [it], out)
    ws = load_workbook(out)["Orçamento"]
    col = None
    for row in ws.iter_rows(min_row=1, max_row=40):
        for c in row:
            if str(c.value or "").strip().upper().rstrip(".") == "REF":
                col = c.column
    assert col, "não achei a coluna REF. no cabeçalho da planilha"
    achadas = [str(ws.cell(row=r, column=col).value or "") for r in range(1, ws.max_row + 1)
               if str(ws.cell(row=r, column=1).value or "").strip() == "1.1"]
    assert len(achadas) == 1, achadas
    return achadas[0]


def test_na_planilha_gerada_a_linha_traz_a_revisao_e_a_extensao():
    assert _ref_da_planilha(_N45) == _N45


def test_na_planilha_gerada_a_pagina_do_pdf_aparece():
    assert _ref_da_planilha(monta_ref_sheet(_PDF, 2, 9, "")) == _PDF + " (p3)"


def test_CONTROLE_nome_curto_sai_como_sempre_saiu():
    assert _ref_da_planilha("planta baixa.pdf") == "planta baixa.pdf"
    assert _ref_da_planilha("planta.dwg (ARQ-02)") == "planta.dwg (ARQ-02)"
