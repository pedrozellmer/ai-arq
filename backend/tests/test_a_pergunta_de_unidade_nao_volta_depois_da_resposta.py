# -*- coding: utf-8 -*-
"""A pergunta "em que unidade você desenhou?" não volta depois de respondida.

🩸 18/12/2026 — a resposta do cliente roda num job NOVO (o reprocesso). A rota
`/unidade-a-confirmar` só olhava o log de pranchas (`motor:unidade`) do projeto
aberto, à procura de `cliente=fator=`: o projeto de ORIGEM nunca ganha essa
marca, segue na lista do cliente e segue perguntando. Um cliente respondeu
"metros", abriu o projeto de origem três horas depois, viu a mesma pergunta e
respondeu de novo: três processamentos dos mesmos 7 arquivos.

O rastro já existia: a rota de reprocesso grava no projeto de origem a etapa
`motor:unidade-do-cliente`. Quem tem essa linha já respondeu.
"""
import asyncio
import inspect
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

LOG_PALPITE = ("arq=x.dxf declarada=Sem unidade fator=1.0 cotas=- regua=corrigida_plausibilidade "
               "utilizaveis=- alerta=unidade corrigida por PLAUSIBILIDADE ressalva=True lfac=- cliente=-")
LOG_PROVADA = "arq=y.dxf declarada=Metros fator=1.0 cotas=12 regua=validada alerta=- cliente=-"
RESPOSTA = "cliente confirmou a unidade 'm' (fator 1.0) -> novo job abc12345"


@pytest.fixture
def main_mod():
    import main
    return main


def _prancha(msg):
    return {"stage": "motor:unidade", "message": msg}


def _resposta(main_mod):
    return {"stage": main_mod._STAGE_DA_RESPOSTA_DE_UNIDADE, "message": RESPOSTA}


# ── a função pura ────────────────────────────────────────────────────────────
def test_CONTROLE_sem_resposta_o_palpite_ainda_pergunta(main_mod):
    r = main_mod._pergunta_unidade_das_linhas([_prancha(LOG_PROVADA), _prancha(LOG_PALPITE)])
    assert r["perguntar"] is True and r["palpite"] == "metros" and r["n_pranchas"] == 1


def test_o_projeto_de_origem_para_de_perguntar_depois_da_resposta(main_mod):
    linhas = [_resposta(main_mod), _prancha(LOG_PROVADA), _prancha(LOG_PALPITE)]
    assert main_mod._pergunta_unidade_das_linhas(linhas) == {"perguntar": False, "respondida": True}


def test_a_ordem_das_linhas_nao_muda_a_resposta(main_mod):
    linhas = [_prancha(LOG_PALPITE), _prancha(LOG_PALPITE), _resposta(main_mod)]
    assert main_mod._pergunta_unidade_das_linhas(linhas)["perguntar"] is False


def test_duas_respostas_no_mesmo_projeto_tambem_calam(main_mod):
    linhas = [_resposta(main_mod), _resposta(main_mod), _prancha(LOG_PALPITE)]
    assert main_mod._pergunta_unidade_das_linhas(linhas) == {"perguntar": False, "respondida": True}


def test_CONTROLE_o_texto_da_resposta_noutra_etapa_nao_cala(main_mod):
    # só a ETAPA diz que houve resposta: a mesma frase num log de prancha não vale
    linhas = [_prancha(LOG_PALPITE), {"stage": "motor:unidade", "message": RESPOSTA}]
    assert main_mod._pergunta_unidade_das_linhas(linhas)["perguntar"] is True


def test_CONTROLE_outra_etapa_qualquer_nao_cala_nem_entra_na_conta(main_mod):
    linhas = [_prancha(LOG_PALPITE),
              {"stage": "motor:escala-aviso", "message": "regua=corrigida_plausibilidade fator=0.01 "}]
    r = main_mod._pergunta_unidade_das_linhas(linhas)
    assert r["perguntar"] is True and r["n_pranchas"] == 1 and r["palpite"] == "metros"


def test_a_marca_do_job_novo_continua_calando_o_job_novo(main_mod):
    ja = LOG_PALPITE.replace("cliente=-", "cliente=fator=1 palpite=1 ok=0 parede={} texto_m=0.15")
    assert main_mod._pergunta_unidade_das_linhas([_prancha(ja)]) == {"perguntar": False}


def test_linha_sem_etapa_vale_como_prancha(main_mod):
    # o formato de antes (só `message`): nada muda pra quem ainda o entrega
    assert main_mod._pergunta_unidade_das_linhas([{"message": LOG_PALPITE}])["perguntar"] is True


@pytest.mark.parametrize("linhas", [None, [], [None], ["texto solto"], [{}], [{"stage": None, "message": None}]])
def test_entrada_torta_nao_pergunta_nem_quebra(main_mod, linhas):
    assert main_mod._pergunta_unidade_das_linhas(linhas) == {"perguntar": False}


# ── a rota ───────────────────────────────────────────────────────────────────
class _Banco:
    """Dublê do `_supa_rest_service` com a MESMA assinatura; guarda o que pediram."""

    def __init__(self, status=200, linhas=None, levanta=False):
        self.status, self.linhas, self.levanta, self.pedidos = status, linhas, levanta, []

    def __call__(self, method: str, path: str, body=None, params=None,
                 prefer: str = None, timeout: int = 15):
        self.pedidos.append((method, path, dict(params or {})))
        if self.levanta:
            raise RuntimeError("banco fora")
        return self.status, self.linhas


def _chama(main_mod, monkeypatch, banco, chave="1"):
    assert (inspect.signature(banco.__call__).parameters.keys()
            == inspect.signature(main_mod._supa_rest_service).parameters.keys())
    monkeypatch.setattr(main_mod, "_supa_rest_service", banco)
    monkeypatch.setattr(main_mod, "_require_project_owner", lambda request, job_id: "dono")
    if chave is None:
        monkeypatch.delenv("PERGUNTA_UNIDADE_NA_TELA", raising=False)
    else:
        monkeypatch.setenv("PERGUNTA_UNIDADE_NA_TELA", chave)
    return asyncio.run(main_mod.unidade_a_confirmar("job00001", object()))


def test_a_rota_pede_as_pranchas_E_a_resposta_com_a_resposta_na_frente(main_mod, monkeypatch):
    banco = _Banco(linhas=[_prancha(LOG_PALPITE)])
    assert _chama(main_mod, monkeypatch, banco)["perguntar"] is True
    (metodo, caminho, params), = banco.pedidos
    assert (metodo, caminho) == ("GET", "error_log")
    assert params["job_id"] == "eq.job00001"
    assert params["stage"] == 'in.("motor:unidade","motor:unidade-do-cliente")'
    assert "stage" in params["select"].split(",") and "message" in params["select"].split(",")
    # a resposta ordena antes das pranchas: o limite não a corta
    assert params["order"] == "stage.desc"
    assert sorted(["motor:unidade", "motor:unidade-do-cliente"], reverse=True)[0] == "motor:unidade-do-cliente"


def test_a_rota_cala_o_projeto_que_ja_tem_resposta(main_mod, monkeypatch):
    banco = _Banco(linhas=[_resposta(main_mod), _prancha(LOG_PALPITE)])
    assert _chama(main_mod, monkeypatch, banco) == {"perguntar": False, "respondida": True}


def test_CONTROLE_a_rota_desligada_nem_vai_ao_banco(main_mod, monkeypatch):
    for chave in (None, "0", ""):
        banco = _Banco(linhas=[_prancha(LOG_PALPITE)])
        assert _chama(main_mod, monkeypatch, banco, chave=chave) == {"perguntar": False}
        assert banco.pedidos == []


def test_banco_fora_ou_recusando_nao_pergunta(main_mod, monkeypatch):
    assert _chama(main_mod, monkeypatch, _Banco(levanta=True)) == {"perguntar": False}
    assert _chama(main_mod, monkeypatch, _Banco(status=500, linhas=None)) == {"perguntar": False}
    assert _chama(main_mod, monkeypatch, _Banco(status=200, linhas=None)) == {"perguntar": False}


# ── quem grava e quem lê usam a MESMA etapa ──────────────────────────────────
def test_o_reprocesso_grava_a_resposta_pela_mesma_constante(main_mod):
    assert main_mod._STAGE_DA_RESPOSTA_DE_UNIDADE == "motor:unidade-do-cliente"
    fonte = inspect.getsource(main_mod.reprocess_project)
    assert fonte.count("_log_error(_STAGE_DA_RESPOSTA_DE_UNIDADE,") == 1
    assert '"motor:unidade-do-cliente"' not in fonte
    # e grava no projeto de ORIGEM (`job_id`), não no job novo
    trecho = fonte[fonte.index("_log_error(_STAGE_DA_RESPOSTA_DE_UNIDADE,"):]
    trecho = trecho[:trecho.index('severity="info"')]
    assert "new_job_id}\"," in trecho and trecho.rstrip().endswith("job_id,")


def test_as_duas_telas_so_obedecem_ao_perguntar_do_servidor():
    raiz = os.path.dirname(os.path.dirname(_AQUI))
    for nome in ("projeto.html", "dashboard.html"):
        with open(os.path.join(raiz, nome), encoding="utf-8") as f:
            html = f.read()
        # a CHAMADA (o comentário da página também cita a rota)
        assert html.count("/unidade-a-confirmar`);") == 1, nome
        ini = html.index("/unidade-a-confirmar`);")
        assert "!d.perguntar" in html[ini:ini + 200], nome
