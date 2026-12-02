# -*- coding: utf-8 -*-
"""A planilha tem botao de baixar na vista em que projeto.html ABRE (01/12/2026).

O BURACO: o XLSX so existia em #entregas-section, dentro de
<div class="vista" data-vista="quantitativo" hidden>, e a pagina abre na vista
"visao". Um cliente avaliou com "onde esta a planilha?" e nunca baixou; em 30
dias, 27 de 66 projetos abertos depois de prontos tinham dono que nunca baixou.

O guarda le a ARVORE do HTML (mesmo parser do test_pedido_de_avaliacao_aparece),
nao o texto — comentario que cita o id nao conta.
"""
import io
import os
import re

from test_pedido_de_avaliacao_aparece import _arvore, _vista_de

RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
PAGINA = os.path.join(RAIZ, "projeto.html")


def _fonte():
    return io.open(PAGINA, encoding="utf-8").read()


def test_o_botao_existe_na_vista_que_abre_e_ela_nao_nasce_fechada():
    a = _arvore().ancestrais
    assert "btn-download-visao" in a, "sumiu o #btn-download-visao de projeto.html"
    vista, fechada = _vista_de(a["btn-download-visao"])
    assert vista == "visao", "o botao de baixar saiu da vista 'visao' (esta em %r)" % vista
    assert not fechada, "a vista do botao nasce hidden"


def test_o_botao_baixa_o_xlsx_pelo_fetch_com_sessao():
    # <a href> nao manda Authorization -> 401; tem que ser downloadProtected.
    src = _fonte()
    m = re.search(r"getElementById\('btn-download-visao'\)(.{0,1200})", src, re.S)
    assert m, "o botao nao e ligado no JS"
    trecho = m.group(1)
    assert "downloadProtected(" in trecho and "/api/download/" in trecho, \
        "o botao da Visao geral nao chama downloadProtected em /api/download/"


def test_quem_nao_pode_baixar_nao_ve_o_atalho():
    src = _fonte()
    assert re.search(r"\.sem-baixar\s+#btn-download-visao", src), \
        "a regra .sem-baixar nao esconde o atalho da Visao geral"
