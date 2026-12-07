# -*- coding: utf-8 -*-
"""O vigia do CI com o repositório fechado — 07/12/2026.

Com o repositório aberto, `scripts/vigia_ci.py` pergunta ao GitHub sem chave.
Fechado, o GitHub responde 404 a quem pergunta sem chave. Estes guardas seguram:
a chave de leitura vai no cabeçalho quando existe, NUNCA aparece na saída, e
recusa do GitHub vira "não sei" na hora — não quinze minutos tentando, e jamais
"passou".
"""
import importlib.util
import io
import os
import urllib.error

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(_AQUI))
SHA = "a" * 40
SEGREDO = "chave-de-mentira-9f3k"


@pytest.fixture()
def vg(monkeypatch):
    spec = importlib.util.spec_from_file_location(
        "vigia_ci_sob_teste", os.path.join(RAIZ, "scripts", "vigia_ci.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    # nenhum teste lê a chave de verdade do PC nem sai pra rede
    monkeypatch.delenv(m.CHAVE_ENV, raising=False)
    monkeypatch.setattr(m, "_chave_do_registro", lambda: "")
    monkeypatch.setattr(m.urllib.request, "urlopen",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("rede no teste")))
    monkeypatch.setattr(m.subprocess, "check_output", lambda *a, **k: SHA + "\n")
    monkeypatch.setattr(m.sys, "argv", ["vigia_ci.py", SHA])
    return m


def _recusa(codigo):
    return urllib.error.HTTPError("https://api.github.com/x", codigo, "recusado", {}, io.BytesIO(b""))


def _run(nome, conclusao="success"):
    return {"name": nome, "status": "completed", "conclusion": conclusao}


def test_sem_chave_o_pedido_sai_como_sempre_saiu(vg):
    h = vg._cabecalhos({"User-Agent": "x"})
    assert h == {"User-Agent": "x"}


def test_com_a_chave_no_ambiente_ela_vai_no_cabecalho(vg, monkeypatch):
    monkeypatch.setenv(vg.CHAVE_ENV, "  " + SEGREDO + "\n")
    monkeypatch.setattr(vg, "_chave_do_registro",
                        lambda: (_ for _ in ()).throw(AssertionError("o ambiente basta")))
    assert vg._cabecalhos({"User-Agent": "x"}) == {"User-Agent": "x", "Authorization": "Bearer " + SEGREDO}


def test_sem_a_variavel_no_processo_vale_a_do_registro_do_usuario(vg, monkeypatch):
    """`setx` só vale pra programa aberto depois dele; o vigia roda dentro de um
    app que já estava aberto."""
    monkeypatch.setattr(vg, "_chave_do_registro", lambda: SEGREDO)
    assert vg._cabecalhos({})["Authorization"] == "Bearer " + SEGREDO


def test_CONTROLE_o_pedido_de_verdade_usa_esses_cabecalhos(vg, monkeypatch):
    monkeypatch.setenv(vg.CHAVE_ENV, SEGREDO)
    visto = {}

    class _Resposta:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            return b'{"workflow_runs": [{"name": "x"}]}'

    def abre(req, timeout=None):
        visto["url"], visto["auth"] = req.full_url, req.get_header("Authorization")
        return _Resposta()

    monkeypatch.setattr(vg.urllib.request, "urlopen", abre)
    assert vg._runs(SHA) == [{"name": "x"}]
    assert visto["auth"] == "Bearer " + SEGREDO
    assert visto["url"] == "https://api.github.com/repos/%s/actions/runs?head_sha=%s" % (vg.REPO, SHA)


@pytest.mark.parametrize("codigo,com_chave,pedaco", [
    (404, False, "não há chave"),
    (404, True, "não tem"),
    (401, True, "venceu ou foi"),
])
def test_recusa_do_github_e_nao_sei_na_hora_e_sem_a_chave_no_texto(vg, monkeypatch, capsys, codigo, com_chave, pedaco):
    if com_chave:
        monkeypatch.setenv(vg.CHAVE_ENV, SEGREDO)
    monkeypatch.setattr(vg, "_runs", lambda sha: (_ for _ in ()).throw(_recusa(codigo)))
    monkeypatch.setattr(vg.time, "sleep",
                        lambda s: (_ for _ in ()).throw(AssertionError("recusa não melhora esperando")))
    assert vg.main() == 2
    saida = capsys.readouterr().out
    assert "NAO SEI" in saida and pedaco in saida and vg.CHAVE_ENV in saida
    assert SEGREDO not in saida and "CI verde" not in saida


def test_erro_passageiro_do_github_continua_tentando(vg, monkeypatch, capsys):
    respostas = [_recusa(502), [_run(n) for n in sorted(vg.ESPERADOS)]]
    sonos = []

    def runs(sha):
        r = respostas.pop(0)
        if isinstance(r, Exception):
            raise r
        return r

    monkeypatch.setattr(vg, "_runs", runs)
    monkeypatch.setattr(vg.time, "sleep", sonos.append)
    assert vg.main() == 0
    assert len(sonos) == 1 and "HTTP 502" in capsys.readouterr().out


def test_CONTROLE_vermelho_continua_vermelho(vg, monkeypatch):
    nomes = sorted(vg.ESPERADOS)
    monkeypatch.setattr(vg, "_runs", lambda sha: [_run(nomes[0], "failure"), _run(nomes[1])])
    assert vg.main() == 1
