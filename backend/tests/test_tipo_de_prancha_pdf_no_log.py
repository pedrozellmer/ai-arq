# -*- coding: utf-8 -*-
"""O tipo com que cada página de PDF vai pra IA fica no log (06/12/2026).

📏 30 dias: 36 projetos só de PDF, 80 % das linhas de m/m² em branco — e nenhum
log dizia com que tipo a prancha foi lida. O tipo escolhe o prompt e os
recortes, e a chave da grade só vale no layout novo. Só registro: não decide nada.

🪤 Nomes de arquivo FICTÍCIOS (repositório público, regra nº6).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402
from models import SheetType  # noqa: E402


def _ambiente(nome):
    return "banheiro" if "banh" in nome.lower() else ""


def _paginas():
    return [("/t/a.pdf", "a.pdf", SheetType.LAYOUT_NOVO, 0, 2),
            ("/t/a.pdf", "a.pdf", SheetType.LAYOUT_NOVO, 1, 2),
            ("/t/b.pdf", "DET BANHO.pdf", SheetType.DESCONHECIDO, 0, 1),
            ("/t/c.pdf", "prancha 3.pdf", SheetType.DESCONHECIDO, 0, 1),
            ("/t/d.pdf", "forro.pdf", SheetType.FORRO, 0, 1)]


def test_o_retrato_conta_paginas_por_tipo_e_origem():
    r = main._retrato_dos_tipos_de_prancha(_paginas(), {"/t/a.pdf": "layout_novo"}, _ambiente)
    assert r == ("pdfs=4 paginas=5 | layout_novo=2(escolha=2) arquitetura=1(generico=1) "
                 "detalhe_ambiente=1(ambiente-no-nome=1) forro=1(nome=1)")


def test_o_tipo_nao_reconhecido_aparece_como_o_motor_vai_ler():
    """Sem tipo: com ambiente no nome vai como detalhe; sem nada, como arquitetura."""
    r = main._retrato_dos_tipos_de_prancha(_paginas()[2:4], {}, _ambiente)
    assert "detalhe_ambiente=1(ambiente-no-nome=1)" in r and "arquitetura=1(generico=1)" in r
    assert "desconhecido" not in r


def test_a_escolha_do_cliente_so_conta_quando_foi_ela_que_valeu():
    pag = [("/t/a.pdf", "layout.pdf", SheetType.LAYOUT_NOVO, 0, 1),
           ("/t/b.pdf", "forro.pdf", SheetType.FORRO, 0, 1)]
    # a escolha inválida cai no nome do arquivo; a de outro arquivo não vale pra este
    r = main._retrato_dos_tipos_de_prancha(pag, {"/t/a.pdf": "tipo-que-nao-existe"}, _ambiente)
    assert "layout_novo=1(nome=1)" in r and "forro=1(nome=1)" in r
    r = main._retrato_dos_tipos_de_prancha(pag, {"/t/b.pdf": "forro"}, _ambiente)
    assert "layout_novo=1(nome=1)" in r and "forro=1(escolha=1)" in r


def test_o_mesmo_tipo_por_duas_origens_vem_somado_e_aberto():
    pag = [("/t/a.pdf", "layout.pdf", SheetType.ARQUITETURA, 0, 1),
           ("/t/b.pdf", "x.pdf", SheetType.ARQUITETURA, 0, 1),
           ("/t/c.pdf", "y.pdf", SheetType.DESCONHECIDO, 0, 1)]
    r = main._retrato_dos_tipos_de_prancha(pag, {"/t/b.pdf": "arquitetura"}, _ambiente)
    assert r == "pdfs=3 paginas=3 | arquitetura=3(escolha=1,generico=1,nome=1)"


def test_nao_levanta_sem_dados_nem_com_o_leitor_de_ambiente_quebrado():
    assert main._retrato_dos_tipos_de_prancha([], {}, _ambiente) == "pdfs=0 paginas=0 | "
    assert main._retrato_dos_tipos_de_prancha(None, None).startswith("pdfs=0")

    def _quebra(_nome):
        raise RuntimeError("x")
    r = main._retrato_dos_tipos_de_prancha(_paginas()[2:3], None, _quebra)
    assert r == "pdfs=1 paginas=1 | arquitetura=1(generico=1)"


def test_aceita_o_tipo_como_texto():
    r = main._retrato_dos_tipos_de_prancha([("/t/a.pdf", "a.pdf", "piso", 0, 1)], {}, _ambiente)
    assert r == "pdfs=1 paginas=1 | piso=1(nome=1)"


def test_o_log_esta_registrado():
    assert "motor:tipo-de-prancha-pdf" in main._STAGES_DIAGNOSTICO
