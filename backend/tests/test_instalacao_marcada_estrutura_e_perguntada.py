# -*- coding: utf-8 -*-
"""INSTALAÇÕES marcadas como Estrutura são perguntadas ANTES do envio, com um
texto que diz onde instalação entra.

🩸 06/12/2026. Seis DWG de hidráulica ("…-HID-…") enviados no tipo Estrutura. A
tela perguntou com o texto geral — "se o arquivo é planta baixa ou projeto de
arquitetura, leia como Arquitetura" —, e hidráulica não é nenhum dos dois: a
pessoa manteve Estrutura e recebeu 17 linhas de estrutura, nenhuma medida. Lido
como Arquitetura, o mesmo envio deu 297 linhas de hidráulica. Nem a escolha do
tipo nem a pergunta diziam onde instalação entra.
📏 120 dias, projetos enviados como Estrutura: 4 de 54 (4 clientes) com a
maioria dos nomes de instalações.

🔑 Mesma forma dos irmãos: a régua mora no SERVIDOR (`_nome_parece_instalacao`),
a estimativa devolve um booleano por arquivo e a tela só pergunta.
🚨 Os guardas CHAMAM o código: a rota pelo TestClient, a tela num motor JS.
🧪 Controles: nome que também é de estrutura não conta; "vigas" não vira
"gás"; código só em maiúsculo; minoria no meio da estrutura não pergunta;
maioria de ARQUITETURA segue com o texto dela; "Manter Estrutura" não troca.
"""
import json
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

from _jsbancada import fonte_html, rodar  # noqa: E402
import test_o_tipo_arquitetura_e_perguntado_antes as _arq  # noqa: E402
import test_o_tipo_estrutural_e_perguntado_antes as _irmao  # noqa: E402

_SRC = fonte_html("dashboard.html")

# nomes SINTÉTICOS no formato dos casos reais (nada de nome de cliente aqui)
_INST = ["XYZ-HID-CO-01-TERREO-R03.dwg", "XYZ-HID-CO-02-TIPO-R03.dwg",
         "OBRA TESTE ELETRICA 3.dxf"]
_EST = _arq._EST
_NEUTRO = _arq._NEUTRO


# ══════════════════════════════════════════════════════════════════════════
#  A RÉGUA (servidor)
# ══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("nome", _INST + [
    "ABC-P192-B15-PCI-01.06 INC.dwg",
    "CASA - HID - PISCINA - PE - R04 - Folha - 01.dwg",
    "BLOCO B-ESG-R00.dwg", "BLOCO B-DRE-R00.dwg", "BLOCO B-INC-R00.dwg",
    "Projeto Hidrossanitário.pdf", "PROJETO HIDRAULICO.pdf",
    "instalações elétricas - térreo.pdf", "Elétrico.dwg",
    "PREVENCAO DE INCENDIO.pdf", "esgoto e pluvial.dwg",
    "AR-CONDICIONADO.dwg", "ar condicionado.pdf", "CLIMATIZACAO.dwg",
    "SPDA.dwg", "spda cobertura.pdf", "Luminotecnico.pdf", "GÁS.pdf", "gas.dwg",
    "CABEAMENTO ESTRUTURADO.dwg",        # rede de dados: instalação, não estrutura
    "P-ELET-01.dwg", "P-HIDRO-02.dwg", "HID01.dwg",
])
def test_nome_de_instalacao_e_reconhecido(nome):
    import main as _m
    assert _m._nome_parece_instalacao(nome), nome


@pytest.mark.parametrize("nome", _EST + _NEUTRO + _arq._ARQ + [
    "VIGAS.dwg",                         # "gas" dentro de vi-GAS
    "FORMA DAS VIGAS E LAJES.dwg",
    "Empresa Inc.dwg", "obra inc.pdf",   # o código é só MAIÚSCULO
    "ele mandou.pdf", "hid.dwg",
    "ELEVACAO 01.dwg", "ELEVADOR.dwg",   # "ELE" dentro de outra palavra
    "INCORPORACAO.pdf", "GASTOS.pdf", "HIDRATACAO.pdf",
    "Planta-Forro-Iluminacao-Geral-R01.pdf",   # iluminação vem em prancha de forro
    "SEM ELETRICA.pdf", "s/ hidraulica.dwg",   # negada (a mesma negação do espelho)
    "100-EST-FUROS-HID-R00.dwg",         # tem cara dos DOIS: a dúvida não é desta régua
    "FUNDACAO DA CASA DE GAS.dwg",
    "",
    None,
])
def test_CONTROLE_o_que_nao_e_nome_de_instalacao(nome):
    import main as _m
    assert not _m._nome_parece_instalacao(nome), nome


def test_a_estimativa_devolve_um_booleano_por_arquivo_NA_ORDEM(monkeypatch):
    nomes = [_EST[0], _INST[0], _NEUTRO[0], _INST[2]]
    d = _irmao._estima(monkeypatch, nomes)
    assert d.get("nomes_instalacao") == [False, True, False, True], d
    # e os irmãos seguem iguais na mesma resposta
    assert d.get("nomes_estruturais") == [True, False, False, False], d
    assert d.get("nomes_arquitetura") == [False, False, False, False], d


def test_CONTROLE_so_reprecificar_sem_arquivo_devolve_lista_vazia(monkeypatch):
    cli = _irmao._cliente(monkeypatch)
    r = cli.post("/api/estimate-price", data={"known_pranchas": "4"})
    assert r.status_code == 200, r.text[:300]
    assert r.json().get("nomes_instalacao") == []


def test_o_evento_da_pergunta_e_aceito_pelo_track():
    import main as _m
    assert _m._track_evento_aceito("aviso-pre-envio:instalacao")


# ══════════════════════════════════════════════════════════════════════════
#  A TELA: a pergunta, rodando de verdade
# ══════════════════════════════════════════════════════════════════════════
def _resp(nomes, instalacoes, marcados=(), **kw):
    return _arq._resp(nomes, list(marcados), instalacoes=instalacoes, **kw)


def _eventos(js):
    return json.loads(js.evaljs("JSON.stringify(__ev)"))


def test_todos_com_cara_de_instalacao_PERGUNTA_com_o_texto_de_instalacoes():
    js, r = _resp(_INST, _INST)
    assert r.get("ok"), r
    assert r["valor"] == "trocou"
    assert js.evaljs("__sel.value") == "arquitetura", "a resposta não trocou o tipo"
    assert js.evaljs("__sel.dataset.escolhidoAMao") == "1"
    assert js.evaljs("__pd") == 1, "o texto do pé-direito não acompanhou o tipo"
    msg = js.evaljs("__msg")
    assert "Os 3 arquivos parecem de projeto de INSTALAÇÕES" in msg, msg
    assert _INST[0] in msg, msg
    assert "não levanta tubos, conexões, pontos nem cabos" in msg, msg
    assert "são lidas no tipo Arquitetura" in msg, msg
    assert "planta baixa" not in msg, "voltou o texto que não falava de instalação"
    assert js.evaljs("__op.ok") == "Ler como Arquitetura"
    assert js.evaljs("__op.cancel") == "Manter Estrutura"


def test_o_placar_e_um_evento_PROPRIO_com_a_escolha():
    js, _ = _resp(_INST, _INST)
    # 30/12: a exibição sai antes (`pergunta-pre-envio:*`), a resposta depois
    assert _eventos(js) == [["pergunta-pre-envio:instalacao", {"n": 3, "tela": "envio"}],
                            ["aviso-pre-envio:instalacao",
                             {"type": "arquitetura", "n": 3, "tela": "envio"}]]


def test_MANTER_estrutura_nao_troca_nada_e_segue():
    js, r = _resp(_INST, _INST, escolha=False)
    assert r["valor"] == "seguir"
    assert js.evaljs("__sel.value") == "estrutura"
    assert js.evaljs("__sel.dataset.escolhidoAMao") is None
    assert _eventos(js) == [["pergunta-pre-envio:instalacao", {"n": 3, "tela": "envio"}],
                            ["aviso-pre-envio:instalacao",
                             {"type": "estrutura", "n": 3, "tela": "envio"}]]


def test_um_arquivo_so():
    js, r = _resp([_INST[0]], [_INST[0]])
    assert r["valor"] == "trocou"
    assert js.evaljs("__msg").startswith("O arquivo parece de projeto de INSTALAÇÕES")


def test_metade_com_nome_neutro_tambem_pergunta():
    """1 de 2 com cara de instalação e o outro neutro: é o caso medido."""
    js, r = _resp([_INST[2], _NEUTRO[0]], [_INST[2]])
    assert r["valor"] == "trocou"
    assert "1 dos 2 arquivos parecem de projeto de INSTALAÇÕES" in js.evaljs("__msg")


def test_quem_confirmou_estrutura_no_botao_do_anexo_AINDA_e_perguntado():
    """A confirmação do anexo só dispensa o texto geral; nome que afirma outra
    disciplina continua perguntando (como o de arquitetura)."""
    js = _arq.motor(_arq._preludio(_INST, [], instalacoes=_INST))
    js.evaljs("__sel.dataset.tipoConfirmado = '1'; 1;")
    assert rodar(js, "_confirmarTipoArquitetura()")["valor"] == "trocou"


def test_CONTROLE_tipo_ja_ARQUITETURA_nao_pergunta():
    js, r = _resp(_INST, _INST, tipo="arquitetura")
    assert r["valor"] == "seguir"
    assert js.evaljs("__msg") is None


def test_CONTROLE_MINORIA_de_instalacao_no_meio_da_estrutura_nao_pergunta():
    """Estrutura de verdade com uma prancha de hidráulica junto (medido: 4 de
    18) não ganha um clique a mais."""
    est = ["100-EST-EX-%04d-FOR-R00.dwg" % i for i in range(9)]
    js, r = _resp([_INST[0]] + est, [_INST[0]], estruturais=est)
    assert r["valor"] == "seguir"
    assert js.evaljs("__msg") is None
    assert js.evaljs("__sel.value") == "estrutura"


def test_CONTROLE_maioria_de_ARQUITETURA_segue_com_o_texto_e_o_evento_dela():
    nomes = _arq._ARQ + [_INST[0]]
    js, r = _resp(nomes, [_INST[0]], marcados=_arq._ARQ)
    assert r["valor"] == "trocou"
    msg = js.evaljs("__msg")
    assert "de projeto de ARQUITETURA" in msg and "INSTALAÇÕES" not in msg, msg
    assert _eventos(js) == [["pergunta-pre-envio:arquitetura", {"n": 3, "tela": "envio"}],
                            ["aviso-pre-envio:arquitetura",
                             {"type": "arquitetura", "n": 3, "tela": "envio"}]]


def test_CONTROLE_sem_resposta_do_servidor_cai_no_texto_geral_que_cita_instalacoes():
    """Servidor mudo (ou nome que a régua não conhece): o texto geral não afirma
    nada sobre o nome, e agora diz onde instalação entra."""
    js, r = _resp(_INST, [])
    assert r["valor"] == "trocou"
    msg = js.evaljs("__msg")
    assert msg.startswith("Você escolheu o tipo Estrutura"), msg
    assert "ou de instalações (hidráulica, elétrica, incêndio), leia como Arquitetura" in msg, msg
    assert "pelo nome" not in msg
    assert [e[0] for e in _eventos(js)] == ["pergunta-pre-envio:arquitetura",
                                            "aviso-pre-envio:arquitetura"]


def test_CONTROLE_sem_o_toast_NAO_cai_no_confirm_nativo():
    js, r = _resp(_INST, _INST, com_toast=False)
    assert r["valor"] == "seguir"
    assert js.evaljs("__confirmou") == 0, "caiu no confirm() nativo (trava a aba)"
    assert js.evaljs("__sel.value") == "estrutura"


# ══════════════════════════════════════════════════════════════════════════
#  A TELA guarda o que o servidor respondeu
# ══════════════════════════════════════════════════════════════════════════
def _preludio_estimativa(resposta):
    return _irmao._preludio_estimativa(resposta).replace(
        "var _nomeEstrutural = new Map();",
        "var _nomeEstrutural = new Map(); var _nomeArquitetura = new Map();"
        " var _nomeInstalacao = new Map();", 1)


def test_a_tela_GUARDA_o_booleano_de_cada_arquivo():
    nomes = [_EST[0], _INST[0]]
    js = _arq.motor(_preludio_estimativa({
        "total_pranchas": 2, "price_brl": 97, "breakdown": [], "warnings": [],
        "nomes_estruturais": [True, False], "nomes_arquitetura": [False, False],
        "nomes_instalacao": [False, True]}))
    r = rodar(js, "_estimatePriceNow(%s)" % _irmao._arqs_js(nomes))
    assert r.get("ok"), r
    assert js.evaljs("_nomeInstalacao.get(%s)" % json.dumps(_INST[0] + ":10:1")) is True
    assert js.evaljs("_nomeInstalacao.get(%s)" % json.dumps(_EST[0] + ":10:1")) is False


def test_CONTROLE_servidor_antigo_sem_o_campo_nao_quebra_a_estimativa():
    js = _arq.motor(_preludio_estimativa({
        "total_pranchas": 1, "price_brl": 97, "breakdown": [], "warnings": [],
        "nomes_estruturais": [False], "nomes_arquitetura": [False]}))
    r = rodar(js, "_estimatePriceNow(%s)" % _irmao._arqs_js([_INST[0]]))
    assert r.get("ok"), r
    assert js.evaljs("__render") == 1, "a estimativa parou de desenhar o preço"
    assert js.evaljs("_nomeInstalacao.size") == 0


# ══════════════════════════════════════════════════════════════════════════
#  A ESCOLHA DO TIPO diz onde instalação entra
# ══════════════════════════════════════════════════════════════════════════
def test_a_opcao_e_a_ajuda_do_tipo_citam_instalacoes():
    i = _SRC.index('<select id="project-type"')
    bloco = _SRC[i:_SRC.index("</div>", i)]
    assert "Arquitetura / Interiores / Instala&ccedil;&otilde;es</option>" in bloco, bloco[:400]
    assert "hidr&aacute;ulica, el&eacute;trica, inc&ecirc;ndio" in bloco, bloco[-600:]
