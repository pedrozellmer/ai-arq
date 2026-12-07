# -*- coding: utf-8 -*-
"""A pergunta "Em que unidade você desenhou?" tem de existir onde o cliente está.

🩸 07/12/2026. A pergunta nasceu em `projeto.html` (04/12) e foi ligada em 05/12.
Dois dias depois, um DWG desenhado em metro e declarado em milímetro saiu lido em
decímetro: comprimentos 10× menores, áreas 100× menores. O servidor respondia
`perguntar: true` pra esse projeto — e a cliente nunca viu a pergunta, porque
recebeu a planilha, conversou com o chat e baixou o arquivo sem sair do painel.

📏 Medido no banco em 07/12: desde 05/12, 2 eventos em `projeto.html` contra 90
em `dashboard.html`, e ZERO `unidade_pergunta_vista`.

É o mesmo defeito de 02/09 (ver `test_o_convite_vai_pra_tela_da_revisao.py`): o
convite morava numa página que o caminho principal desvia.

🔑 O que este arquivo guarda:
  · o cartão existe no estado "Planilha pronta" do painel, antes dos botões;
  · quem decide se ele aparece continua sendo o SERVIDOR (a mesma rota);
  · o texto é o MESMO da página do projeto, e não promete medir;
  · a tela do painel é reaproveitada a cada projeto: o cartão se esconde e os
    botões são rearmados a cada chamada, sem empilhar ouvinte.
"""
import os
import re

import pytest

_RAIZ = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))


def _ler(nome):
    with open(os.path.join(_RAIZ, nome), encoding="utf-8") as f:
        return f.read()


@pytest.fixture(scope="module")
def painel():
    return _ler("dashboard.html")


@pytest.fixture(scope="module")
def projeto():
    return _ler("projeto.html")


def _funcao(fonte, nome):
    """O corpo de `async function <nome>` até a próxima função do mesmo nível."""
    m = re.search(r"\n( *)async function %s\(" % re.escape(nome), fonte)
    assert m, "não achei a função %s" % nome
    recuo = m.group(1)
    fim = re.search(r"\n%s\}\r?\n" % re.escape(recuo), fonte[m.end():])
    assert fim, "não achei o fim de %s" % nome
    return fonte[m.start():m.end() + fim.end()]


def test_o_cartao_fica_no_estado_planilha_pronta_antes_dos_botoes(painel):
    ini = painel.index('id="state-done"')
    cartao = painel.index('id="dn-unidade"')
    baixar = painel.index('id="btn-download"')
    assert ini < cartao < baixar
    # nasce escondido: só o servidor manda mostrar
    tag = painel[painel.rindex("<div", 0, cartao):painel.index(">", cartao)]
    assert "hidden" in tag


def test_as_tres_unidades_da_rota_estao_no_cartao(painel):
    for un in ("m", "cm", "mm"):
        assert 'data-unidade="%s" class="dn-unidade-opcao' % un in painel


def test_quem_decide_e_o_servidor_e_a_resposta_vai_pro_reprocesso(painel):
    f = _funcao(painel, "perguntarUnidadeNoPainel")
    assert "/unidade-a-confirmar" in f
    assert "d.perguntar" in f
    assert "/reprocess" in f and "JSON.stringify({ unidade: un })" in f


def test_a_pergunta_e_chamada_quando_a_planilha_fica_pronta(painel):
    m = re.search(r"renderDoneRaiox\(currentJobId\);\s*perguntarUnidadeNoPainel\(currentJobId\);", painel)
    assert m, "a chamada tem de vir logo depois do raio-X, no estado 'pronto'"


def test_o_texto_e_o_mesmo_da_pagina_do_projeto_e_nao_promete_medir(painel, projeto):
    f = _funcao(painel, "perguntarUnidadeNoPainel")
    g = _funcao(projeto, "maybeShowUnidadePrompt")
    frases = (
        "O arquivo não diz com prova em que unidade o desenho foi feito (nenhuma cota confirmou).",
        "Se a espessura das paredes e o tamanho do texto do desenho fecharem",
        "se não fecharem, continuam estimadas",
        "Grátis no beta.",
        "A planilha atual será substituída.",
    )
    for frase in frases:
        assert frase in g, "CONTROLE: a frase saiu da página do projeto: %r" % frase
        assert frase in f, "o painel diz outra coisa: %r" % frase


def test_a_tela_reaproveitada_esconde_o_cartao_e_rearma_os_botoes(painel):
    f = _funcao(painel, "perguntarUnidadeNoPainel")
    # esconde ANTES de perguntar ao servidor: o cartão do projeto anterior não fica
    assert f.index("card.classList.add('hidden')") < f.index("/unidade-a-confirmar")
    # resposta atrasada de outro projeto é descartada
    assert "jobId !== currentJobId" in f
    # um ouvinte por botão, trocado a cada chamada (addEventListener empilharia)
    assert "btn.onclick = " in f and "addEventListener" not in f
    assert "btn.disabled = false" in f


def test_o_painel_diz_onde_a_pergunta_foi_vista(painel):
    f = _funcao(painel, "perguntarUnidadeNoPainel")
    assert "trackEvent('unidade_pergunta_vista', { job_id: jobId, origem: 'painel' })" in f
    assert "trackEvent('unidade_confirmada', { job_id: jobId, unidade: un, origem: 'painel' })" in f
    # só conta como vista depois de aparecer
    assert f.index("card.classList.remove('hidden')") < f.index("'unidade_pergunta_vista'")


def test_CONTROLE_o_extrator_de_funcao_nao_devolve_o_arquivo_inteiro(painel):
    f = _funcao(painel, "perguntarUnidadeNoPainel")
    assert 200 < len(f) < 6000
    assert "renderDoneRaiox" not in f
