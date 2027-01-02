# -*- coding: utf-8 -*-
"""O chat só explica o que leu (chave CHAT_SO_EXPLICA_O_QUE_LEU).

🩸 02/01/2027 — auditoria das 36 conversas de 60 dias (17 projetos). Em 8
projetos o chat explicou uma falta com mecanismo que não leu em lugar nenhum,
ensinou o cliente a redesenhar o projeto, disse que o laranja é "referência de
mercado", fez conta própria (área × número de unidades) e mandou "inserir
manualmente" item numa tela que não tem adicionar linha.

🛑 Texto que orienta a IA nasce desligado. Estes testes provam o encanamento
(nasce em 0, só "1" liga, entra uma vez, a rota de prova liga sem a chave) e
que o que o trecho AFIRMA da tela de revisão é o que a tela tem. O que a IA faz
com o texto, teste nenhum mede: só a resposta de verdade, pela rota de prova.
"""
import os
import sys
import types

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)

import agent  # noqa: E402

CHAVE = "CHAT_SO_EXPLICA_O_QUE_LEU"
CHAVE_DA_AREA = "CHAT_AREA_TOTAL_SO_EM_BRANCO"
TITULO = "O QUE VOCÊ NÃO LEU, NÃO EXPLIQUE:"
TIPOS = {"pdf": 0, "dwg": 1, "dxf": 0}


def _rodar(monkeypatch, **kw):
    """Roda o `ask` sem rede e devolve as instruções que o modelo recebeu."""
    import llm_retry
    vistos = []
    monkeypatch.setattr(agent, "_log_conversation", lambda *a, **k: None)
    monkeypatch.setattr(agent, "area_informada_do_projeto", lambda job_id: 109.22)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "teste-sem-rede")
    monkeypatch.setitem(sys.modules, "anthropic",
                        types.SimpleNamespace(Anthropic=lambda **k: object()))

    def _falso(client, **k):
        vistos.append(k)
        fim = types.SimpleNamespace(type="text", text="ok")
        return types.SimpleNamespace(content=[fim], stop_reason="end_turn")

    monkeypatch.setattr(llm_retry, "call_with_retry", _falso)
    agent.ask("ele01", "por que faltou o rodapé?", tipos_de_arquivo=TIPOS, **kw)
    assert vistos, "o modelo nem foi chamado"
    return vistos[0]["system"]


# ───────────────────────── nasce desligado ─────────────────────────

@pytest.mark.parametrize("area_ligada", [False, True])
def test_NASCE_DESLIGADO_as_instrucoes_sao_exatamente_as_de_antes(monkeypatch, area_ligada):
    monkeypatch.delenv(CHAVE, raising=False)
    if area_ligada:
        monkeypatch.setenv(CHAVE_DA_AREA, "1")
    else:
        monkeypatch.delenv(CHAVE_DA_AREA, raising=False)
    system = _rodar(monkeypatch)
    assert TITULO not in system
    esperado = agent.SYSTEM_PROMPT.format(job_id="ele01") + agent.contexto_dos_arquivos(TIPOS)
    if area_ligada:
        esperado += agent.contexto_da_area_informada(109.22) + agent.REGRA_DA_AREA_TOTAL
    assert system == esperado


@pytest.mark.parametrize("valor", ["0", "", "true", "sim", "2", " 1"])
def test_CONTROLE_so_o_valor_1_liga(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    assert agent.regra_do_que_o_chat_nao_leu() == ""
    assert TITULO not in _rodar(monkeypatch)


# ───────────────────────── ligado ─────────────────────────

def test_LIGADO_o_trecho_entra_uma_vez_e_a_regra_da_area_continua_fechando(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    monkeypatch.setenv(CHAVE_DA_AREA, "1")
    system = _rodar(monkeypatch)
    assert system.count(TITULO) == 1
    assert system.count(agent.REGRA_DO_QUE_O_CHAT_NAO_LEU) == 1
    assert system.index(TITULO) < system.index("ÁREA TOTAL JÁ INFORMADA")
    assert system.endswith(agent.REGRA_DA_AREA_TOTAL)
    # e vem DEPOIS das instruções de sempre e do que o cliente enviou
    assert system.index(TITULO) > len(agent.SYSTEM_PROMPT.format(job_id="ele01"))


def test_LIGADO_sozinho_nao_liga_a_regra_da_area(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    monkeypatch.delenv(CHAVE_DA_AREA, raising=False)
    system = _rodar(monkeypatch)
    assert system.endswith(agent.REGRA_DO_QUE_O_CHAT_NAO_LEU)
    assert "SÓ PREENCHE LINHA EM BRANCO" not in system


def test_EM_PROVA_o_trecho_roda_com_a_chave_em_0(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.delenv(CHAVE_DA_AREA, raising=False)
    assert agent.regra_do_que_o_chat_nao_leu(em_prova=True) == agent.REGRA_DO_QUE_O_CHAT_NAO_LEU
    system = _rodar(monkeypatch, em_prova=True)
    assert system.count(TITULO) == 1 and system.endswith(agent.REGRA_DA_AREA_TOTAL)


# ───────────────────────── o que o trecho diz ─────────────────────────

def test_o_trecho_cobre_os_cinco_achados_da_auditoria():
    t = agent.REGRA_DO_QUE_O_CHAT_NAO_LEU
    assert t.count("\n- ") == 5
    for frase in (
            'Você não conhece o funcionamento interno da leitura',
            '"a planilha não registra o motivo"',
            "NÃO ensine o cliente a redesenhar o projeto",
            "não redija mensagem pro projetista",
            "NÃO é índice de mercado",
            "NÃO FAÇA CONTA PRÓPRIA",
            "não multiplique pelo número de unidades",
            "NÃO existe adicionar linha nova",
    ):
        assert t.count(frase) == 1, frase
    assert "{" not in t and "}" not in t, "instrução com chave quebra quem formatar o texto"
    assert t.startswith("\n\n") and t.endswith("\n"), "cola nas instruções sem emendar linha"


def test_o_trecho_nao_desmente_o_que_as_instrucoes_de_sempre_ja_dizem():
    """As duas saídas que o trecho oferece são as que o resto das instruções
    já oferece — não nasce um terceiro caminho."""
    t = agent.REGRA_DO_QUE_O_CHAT_NAO_LEU
    assert "corrigir a quantidade da linha na revisão ou reenviar a prancha em DWG/DXF" in t
    assert "editar a quantidade da linha na revisão ou reenviar a prancha em DWG/DXF" in agent.REGRA_DA_AREA_TOTAL
    # e não cita o campo "Área total": esse assunto é do outro trecho
    assert "Área total" not in t


def _revisao():
    with open(os.path.join(os.path.dirname(_BACKEND), "revisao.html"), encoding="utf-8") as f:
        return f.read()


def test_o_que_o_trecho_diz_da_tela_de_revisao_e_o_que_a_tela_tem():
    """🪤 Texto que promete controle que a tela não tem é o defeito que este
    trecho veio consertar. Mudou a tela, este teste cai — e o texto muda junto."""
    t, tela = agent.REGRA_DO_QUE_O_CHAT_NAO_LEU, _revisao()
    assert "confirmar, corrigir (quantidade, unidade ou descrição) e excluir" in t
    assert "Corrigir quantidade, unidade ou descrição" in tela
    assert "Confirmar" in tela and "Excluir item" in tela
    assert "exporta a planilha em .xlsx" in t and "Exportar .xlsx" in tela
    baixo = tela.lower()
    for controle in ("adicionar item", "adicionar linha", "novo item", "nova linha",
                     "incluir item", "inserir item"):
        assert controle not in baixo, "a tela ganhou %r: o trecho diz que não existe" % controle


def test_o_laranja_do_trecho_nao_desmente_o_da_pagina_de_perguntas():
    with open(os.path.join(os.path.dirname(_BACKEND), "faq.html"), encoding="utf-8") as f:
        faq = f.read()
    assert "quantidade sugerida pela IA (fórmula ou inferência da legenda)" in faq
    t = agent.REGRA_DO_QUE_O_CHAT_NAO_LEU
    assert "veio da leitura da prancha pela IA (fórmula ou legenda)" in t
    for palavra in ("mercado", "tipologia"):
        assert palavra not in faq[faq.index("Laranja — ESTIMADO"):][:400].lower()


def test_a_rota_do_cliente_nao_liga_o_trecho_por_conta_propria():
    with open(os.path.join(_BACKEND, "main.py"), encoding="utf-8") as f:
        src = f.read()
    assert src.count("em_prova=True") == 1, "só a rota de prova do administrador"
    assert CHAVE not in src, "a chave mora só no agent.py: não é chave de avaliação do motor"
