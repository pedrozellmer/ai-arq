# -*- coding: utf-8 -*-
"""A pergunta de antes do envio ABRIU? Até 30/12 não dava pra saber.

🩸 Entre o clique em "Processar Projeto" (`clique:processar-projeto`) e o
`start_project`, a tela de envio pode abrir cinco perguntas: anexar ao projeto
anterior, as duas do tipo (Arquitetura × Estrutura), só PDF, e pé-direito e
área em branco. As duas do tipo só gravavam evento DEPOIS da resposta; as
outras três não gravavam nada. Quem clicava em Processar e sumia — sem
`start_project`, sem upload, sem projeto — lia igual a quem fechou a aba.

Agora cada pergunta grava `pergunta-pre-envio:*` quando ABRE (o denominador)
e `aviso-pre-envio:*` quando é respondida, com a escolha em `type`.

🚨 Este guarda RODA o JavaScript da tela num motor JS — não procura texto.
🧪 Controles: pergunta que não abre não grava nada; sem o toast da casa não
há pergunta nem evento; evento que quebra não muda a resposta nem segura o
envio; e todo nome que a tela dispara é aceito pelo /api/track (evento fora
da lista responde 200 "ignored" e some calado — o defeito de 03/09).
"""
import json
import os
import re
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, _AQUI)
sys.path.insert(0, os.path.dirname(_AQUI))

from _jsbancada import fonte_html, funcao_js, motor  # noqa: E402

_SRC = fonte_html("dashboard.html")
NL = chr(10)
_JOB = "ab12cd34"


def _arquivos(nomes):
    return "var selectedFiles = [%s];" % ", ".join(
        "{name: %s, size: 10, lastModified: 1}" % json.dumps(n) for n in nomes)


def _comum(resposta, com_toast=True, evento_quebra=False):
    """O toast da casa e o `trackEvent`, encenados.

    `resposta`: "true"/"false" = o botão que a pessoa clicou; "parada" = a
    pergunta está na tela e ninguém respondeu (a promessa não termina).
    """
    partes = [
        "var __ev = [], __msg = null, __confirmou = 0, __pd = 0;",
        "var confirm = function (m) { __confirmou++; return true; };",
        "var aplicarTextoDoPeDireito = function () { __pd++; };",
        "var window = {};",
    ]
    if evento_quebra:
        partes.append("var trackEvent = function (nome, meta) {"
                      " __ev.push([nome, meta || {}]); throw new Error('rede'); };")
    else:
        partes.append("var trackEvent = function (nome, meta) {"
                      " __ev.push([nome, meta || {}]); };")
    if com_toast:
        if resposta == "parada":
            partes.append("window.toast = { confirm: function (msg, op) { __msg = msg;"
                          " return new Promise(function () {}); } };")
        else:
            partes.append("window.toast = { confirm: function (msg, op) { __msg = msg;"
                          " return Promise.resolve(%s); } };" % resposta)
    return partes


def _tipo(valor):
    return ["var __sel = {value: %s, dataset: {}};" % json.dumps(valor),
            "var document = {getElementById: function (id) {"
            " return id === 'project-type' ? __sel : null; }};"]


def _mapas(estrutura=(), arquitetura=(), instalacao=()):
    partes = ["var _efKey = function (f) { return f.name + ':' + f.size + ':' + f.lastModified; };",
              "var _nomeEstrutural = new Map();",
              "var _nomeArquitetura = new Map();",
              "var _nomeInstalacao = new Map();"]
    for mapa, nomes in (("_nomeEstrutural", estrutura), ("_nomeArquitetura", arquitetura),
                        ("_nomeInstalacao", instalacao)):
        for n in nomes:
            partes.append("%s.set(%s + ':10:1', true);" % (mapa, json.dumps(n)))
    return partes


def _funcoes(*nomes):
    return [funcao_js(n, "dashboard.html", _SRC) for n in nomes]


_TRES = ["prancha-01.dwg", "prancha-02.dwg", "prancha-03.dwg"]
_FUNCOES_DO_TIPO = ("_arquivosComCaraDeEstrutura", "_arquivosComCaraDeArquitetura",
                    "_arquivosComCaraDeInstalacao", "_confirmarTipoEstrutural",
                    "_confirmarTipoArquitetura")


def _cena(qual, abre=True, **kw):
    """(prelúdio, chamada) de cada pergunta — aberta ou, com `abre=False`, na
    situação em que ela NÃO deve abrir."""
    if qual == "premissas":
        campos = ("", "") if abre else ("2,80", "")
        partes = _comum(**kw) + [
            "var __campos = {'project-pe-direito': %r, 'project-area': %r};" % campos,
            "var document = { getElementById: function (id) {"
            " return (id in __campos) ? { value: __campos[id] } : null; } };",
        ] + _funcoes("_premissasEmBranco", "_confirmarPremissasVazias")
        return NL.join(partes), "_confirmarPremissasVazias()"
    if qual == "so-pdf":
        nomes = ["a.pdf", "b.pdf"] if abre else ["a.pdf", "b.dwg"]
        partes = _comum(**kw) + [
            _arquivos(nomes),
            "var _ehPdf = function (f) { return /[.]pdf$/i.test((f && f.name) || ''); };",
        ] + _funcoes("_soPdfNoEnvio", "_confirmarSoPdf")
        return NL.join(partes), "_confirmarSoPdf()"
    if qual == "estrutural":
        partes = (_comum(**kw) + [_arquivos(_TRES)]
                  + _mapas(estrutura=_TRES if abre else ())
                  + _tipo("arquitetura") + _funcoes(*_FUNCOES_DO_TIPO))
        return NL.join(partes), "_confirmarTipoEstrutural()"
    if qual in ("arquitetura", "instalacao"):
        marc = {qual: _TRES}
        partes = (_comum(**kw) + [_arquivos(_TRES)] + _mapas(**marc)
                  + _tipo("estrutura" if abre else "arquitetura")
                  + _funcoes(*_FUNCOES_DO_TIPO))
        return NL.join(partes), "_confirmarTipoArquitetura()"
    if qual == "anexo":
        assert abre, "a pergunta do anexo não tem porteiro próprio"
        partes = _comum(**kw) + [
            "var __irmao = {job_id: %s, project_name: 'Projeto de teste', created_at: '',"
            " comuns: ['prancha-01.dwg'], porConteudo: false};" % json.dumps(_JOB),
        ] + _funcoes("_perguntarAnexo")
        return NL.join(partes), "_perguntarAnexo(__irmao)"
    raise AssertionError(qual)


def _rodar(qual, **kw):
    """Roda a pergunta e devolve (eventos, resultado, mensagem mostrada).

    `resultado` fica `{"pendente": True}` quando a pergunta segue aberta."""
    pre, chamada = _cena(qual, **kw)
    js = motor(pre)
    js.evaljs("var __R = {pendente: true};")
    js.evaljs("Promise.resolve().then(function () { return %s; })"
              ".then(function (v) { __R = {ok: true, valor: v === undefined ? null : v}; },"
              " function (e) { __R = {erro: String((e && e.message) || e)}; });" % chamada)
    resultado = json.loads(js.evaljs("JSON.stringify(__R)"))
    eventos = json.loads(js.evaljs("JSON.stringify(__ev)"))
    return eventos, resultado, js.evaljs("__msg")


# qual → (meta da exibição, resposta "sim": (type, o que a função devolve),
#         resposta "não": (type, o que a função devolve), meta extra da resposta)
_ENVIO = {"tela": "envio"}
_ESPERADO = {
    "premissas": ({}, ("informar", "informar"), ("seguir", "seguir"), {}),
    "so-pdf": ({"n": 2}, ("seguir", "seguir"), ("buscar", "buscar"), {}),
    "estrutural": ({"n": 3}, ("estrutura", "trocou"), ("arquitetura", "seguir"), {"n": 3}),
    "arquitetura": ({"n": 3}, ("arquitetura", "trocou"), ("estrutura", "seguir"), {"n": 3}),
    "instalacao": ({"n": 3}, ("arquitetura", "trocou"), ("estrutura", "seguir"), {"n": 3}),
    "anexo": ({"job_id": _JOB}, ("anexar", True), ("novo", False), {"job_id": _JOB}),
}
_TODAS = sorted(_ESPERADO)
_COM_PORTEIRO = [q for q in _TODAS if q != "anexo"]


def _exibicao(qual):
    return ["pergunta-pre-envio:" + qual, dict(_ESPERADO[qual][0], **_ENVIO)]


def _resposta(qual, sim):
    tipo = _ESPERADO[qual][1 if sim else 2][0]
    return ["aviso-pre-envio:" + qual, dict(_ESPERADO[qual][3], type=tipo, **_ENVIO)]


# ── o caso que motivou: a pergunta aberta e ninguém respondeu ──────────────
@pytest.mark.parametrize("qual", _TODAS)
def test_pergunta_ABERTA_e_sem_resposta_ja_deixou_rastro(qual):
    ev, r, msg = _rodar(qual, resposta="parada")
    assert msg, "a pergunta %r não abriu na cena" % qual
    assert r == {"pendente": True}, r
    assert ev == [_exibicao(qual)], (
        "a pergunta %r está na tela e o banco não sabe: %r" % (qual, ev))


@pytest.mark.parametrize("qual", _TODAS)
@pytest.mark.parametrize("sim", [True, False])
def test_a_resposta_sai_DEPOIS_da_exibicao_e_diz_a_escolha(qual, sim):
    ev, r, _ = _rodar(qual, resposta="true" if sim else "false")
    assert r.get("ok"), r
    assert r["valor"] == _ESPERADO[qual][1 if sim else 2][1], (
        "gravar o evento mudou o que a pergunta devolve: %r" % r)
    assert ev == [_exibicao(qual), _resposta(qual, sim)], ev


# ── controles ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize("qual", _COM_PORTEIRO)
def test_CONTROLE_pergunta_que_NAO_abre_nao_grava_nada(qual):
    ev, r, msg = _rodar(qual, abre=False, resposta="true")
    assert r.get("ok") and r["valor"] == "seguir", r
    assert msg is None, "a pergunta %r abriu à toa" % qual
    assert ev == [], "evento de exibição sem pergunta na tela — denominador falso: %r" % ev


@pytest.mark.parametrize("qual", _COM_PORTEIRO)
def test_CONTROLE_sem_o_toast_nao_ha_pergunta_nem_evento(qual):
    ev, r, msg = _rodar(qual, resposta="true", com_toast=False)
    assert r.get("ok") and r["valor"] == "seguir", r
    assert msg is None
    assert ev == [], ev


@pytest.mark.parametrize("qual", _TODAS)
@pytest.mark.parametrize("sim", [True, False])
def test_CONTROLE_evento_que_QUEBRA_nao_muda_a_resposta(qual, sim):
    """Telemetria é acessório: se o `trackEvent` lança, a pergunta abre do
    mesmo jeito e a escolha da pessoa vale."""
    ev, r, msg = _rodar(qual, resposta="true" if sim else "false", evento_quebra=True)
    assert msg, "o evento quebrou e a pergunta %r nem abriu" % qual
    assert r.get("ok"), r
    assert r["valor"] == _ESPERADO[qual][1 if sim else 2][1], r
    assert [e[0] for e in ev] == ["pergunta-pre-envio:" + qual,
                                  "aviso-pre-envio:" + qual], ev


# ── o servidor grava o que a tela dispara ──────────────────────────────────
def test_todo_evento_das_perguntas_e_aceito_pelo_track():
    """🩸 03/09: evento fora da lista responde 200 "ignored" e some calado."""
    import main as _m
    na_tela = set(re.findall(r"'((?:pergunta|aviso)-pre-envio:[a-z-]+)'", _SRC))
    esperados = {p + q for q in _TODAS for p in ("pergunta-pre-envio:", "aviso-pre-envio:")}
    assert na_tela == esperados, (
        "a tela e este guarda discordam sobre as perguntas do envio: %r"
        % sorted(na_tela ^ esperados))
    recusados = sorted(n for n in na_tela if not _m._track_evento_aceito(n))
    assert not recusados, "o /api/track joga fora: %r" % recusados
