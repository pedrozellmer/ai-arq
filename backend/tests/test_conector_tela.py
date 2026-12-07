# -*- coding: utf-8 -*-
"""A TELA do conector no site (conectar.html) — Fase 1, 06/12/2026.

É a página que decide quem entra na conta. O servidor não confia em nada do
que passa por ela (os guardas disso estão em test_conector.py); estes aqui
seguram o que só a página pode fazer: não se deixar emoldurar, não guardar o
pedido onde a próxima pessoa do navegador o encontre, só falar com os nossos
servidores e só navegar de volta pro Claude.

🪤 Arquivo certo não é tela certa: estes guardas leem o fonte. O comportamento
foi conferido no navegador antes do commit.
"""
import os
import re
import sys

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import conector as ct  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(_AQUI))
PAGINA = os.path.join(RAIZ, "conectar.html")


def _fonte():
    return open(PAGINA, encoding="utf-8").read()


def _lista_js(fonte, nome):
    """Os textos entre aspas simples de `const NOME = [ ... ];`."""
    m = re.search(r"const %s = \[(.*?)\];" % nome, fonte, re.S)
    assert m, nome
    return re.findall(r"'([^']*)'", m.group(1))


def test_a_pagina_e_a_que_o_servidor_anuncia():
    assert ct.TELA == "https://ai.arq.br/conectar.html" and os.path.isfile(PAGINA)


def test_a_trava_de_moldura_vem_antes_de_tudo():
    """Página estática não manda X-Frame-Options: a trava é o 1º script, antes
    de qualquer outro carregar, e o resto da página obedece."""
    f = _fonte()
    primeiro = f.index("<script")
    trava = f.index("window.top !== window.self")
    assert primeiro < trava < f.index("<script", primeiro + 1), "tem script antes da trava"
    assert "AIARQ_EMOLDURADA = true" in f and "style.display = 'none'" in f
    assert "if (window.AIARQ_EMOLDURADA) return;" in f


def test_CONTROLE_a_trava_esta_no_head():
    f = _fonte()
    assert f.index("window.top !== window.self") < f.index("</head>")


def test_os_campos_do_pedido_sao_os_do_servidor():
    assert tuple(_lista_js(_fonte(), "CAMPOS")) == ct._CAMPOS_AUTORIZAR


def test_a_tela_so_fala_com_os_nossos_servidores():
    f = _fonte()
    assert tuple(_lista_js(f, "SERVIDORES")) == ct.HOSTS
    assert "SERVIDORES.indexOf(PEDIDO.host) < 0" in f
    assert f.count("fetch(") == 2, "chamada nova: confira pra onde vai"
    assert "fetch(API + rota" in f and "fetch(window.API_BASE + rota" in f
    assert "API = 'https://' + PEDIDO.host;" in f


def test_a_tela_so_navega_de_volta_pro_claude():
    """A 2ª trava (a 1ª é do servidor): o destino final tem que casar com a
    lista de retornos do Claude — a mesma do servidor."""
    f = _fonte()
    m = re.search(r"const VOLTAS = \[(.*?)\];", f, re.S)
    padroes = [re.compile(p.replace("\\/", "/")) for p in re.findall(r"/(\^.*?\\\?)/", m.group(1))]
    assert len(padroes) == 3
    for uri in ct.RETORNOS_CLAUDE + ("http://localhost:51234/callback", "http://127.0.0.1/callback"):
        assert any(p.match(uri + "?code=x") for p in padroes), uri
    for ruim in ("https://atacante.example/api/mcp/auth_callback?code=x",
                 "https://claude.ai.atacante.example/api/mcp/auth_callback?code=x",
                 "https://claude.ai/api/mcp/auth_callback.atacante.example?code=x",
                 "javascript:alert(1)//https://claude.ai/api/mcp/auth_callback?",
                 "http://localhost.atacante.example/callback?code=x",
                 "https://claude.ai/outra?code=x"):
        assert not any(p.match(ruim) for p in padroes), ruim
    assert f.count("location.replace(") == 1 and "VOLTAS.some(" in f


def test_o_pedido_fica_so_na_aba_e_some_da_barra_de_endereco():
    f = _fonte()
    assert "sessionStorage.setItem(GUARDA" in f and "history.replaceState(null, '', location.pathname)" in f
    # 🪤 a palavra aparece no comentário que explica; o que não pode é o USO
    assert "localStorage." not in f and "localStorage[" not in f, "o pedido passaria pra próxima pessoa do navegador"
    assert "location.hash" in f and "location.search" not in f, "o pedido vem no fragmento"


def test_quem_permite_e_a_sessao_do_site_no_cabecalho():
    f = _fonte()
    assert "h['Authorization'] = 'Bearer ' + sessao.access_token" in f
    assert "chamar('/conector/permitir', s)" in f
    assert "chamar('/conector/conferir', null)" in f and "chamar('/conector/negar', null)" in f
    assert "access_token" not in f.split("function chamar(")[0], "a sessão não vai pra lugar nenhum antes do Permitir"


def test_a_volta_do_login_passa_na_regra_do_login():
    """login.html só aceita `pagina.html` no ?redirect= (regex de 23/08)."""
    f = _fonte()
    destinos = set(re.findall(r"login\.html\?redirect=([^'\"&]+)", f))
    assert destinos == {"conectar.html"}
    login = open(os.path.join(RAIZ, "login.html"), encoding="utf-8").read()
    m = re.search(r"_r && /(\^.*?\$)/i\.test\(_r\)", login)
    assert m and re.match(m.group(1).replace("\\/", "/"), "conectar.html", re.I)


def test_nada_do_servidor_entra_como_html():
    f = _fonte()
    assert "innerHTML" not in f and "insertAdjacentHTML" not in f and "document.write" not in f


def test_a_pagina_nao_e_indexada_nem_vaza_o_endereco():
    f = _fonte()
    assert '<meta name="robots" content="noindex,nofollow">' in f
    assert '<meta name="referrer" content="no-referrer">' in f


def test_a_tela_nao_promete_o_que_a_fase_nao_faz():
    """Regra nº1 no texto: nesta fase o conector só confere a conexão."""
    f = _fonte()
    assert "ainda não lê" in f
    for promessa in ("lê seus projetos", "ler seus projetos", "orçamento", "SINAPI"):
        assert promessa not in f.replace("ainda não lê</b> seus projetos", ""), promessa
    assert "ai.arq.br/conectar.html" in f, "onde desliga tem que estar dito — e existir"
    assert "/api/conector/desconectar" in f and "/api/conector/conexoes" in f
