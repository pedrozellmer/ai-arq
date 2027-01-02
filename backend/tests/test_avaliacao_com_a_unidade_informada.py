# -*- coding: utf-8 -*-
"""A avaliação isolada pode rodar com a unidade informada (`?unidade=m|cm|mm`).

🩸 02/01/2027: um DWG declara milímetro e, nessa unidade, a parede tem 1,5 cm
(15,5 cm em centímetro). O motor não decide, nada sai medido, e a tela só
pergunta a unidade quando o motor CHUTOU — ali ele manteve a declarada. A
avaliação do administrador não tinha como rodar "em centímetros": só o
reprocesso do próprio cliente leva a unidade.

🔑 A opção usa o MESMO caminho da resposta do cliente (o dicionário em memória
que o `_env_da_extracao` lê). Estes testes:
  * rodam a ROTA de verdade e olham o ambiente que o extrator receberia;
  * rodam o leitor do nome e a retomada (a avaliação que atravessa um reinício
    volta com a unidade — ou não parece ter rodado com ela);
  * e provam o lado que não pode mudar: sem a opção, tudo como antes.
"""
import os
import sys
import urllib.request

import pytest
from fastapi import HTTPException

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)
sys.path.insert(0, _AQUI)

import main  # noqa: E402
from test_avaliacao_com_parte_dos_arquivos import DWG, PDF1, PDF2, _rodar  # noqa: E402

CHAVES = "SIMBOLO_DE_NIVEL_E_ANOTACAO=1"


@pytest.fixture(autouse=True)
def _memoria_zerada(monkeypatch):
    monkeypatch.setattr(main, "_UNIDADE_DO_CLIENTE_DO_JOB", {})
    monkeypatch.delenv("UNIDADE_DO_CLIENTE", raising=False)


# ══════════════════════════════════════════════════════════════════════════
#  1. A rota
# ══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("pedida, fator", [("cm", 0.01), ("m", 1.0), ("mm", 0.001),
                                           (" CM ", 0.01)])
def test_a_unidade_chega_ao_extrator_pelo_caminho_da_resposta_do_cliente(monkeypatch, tmp_path,
                                                                         pedida, fator):
    r, baixados, disparos, inseridas, registros, _, _ = _rodar(monkeypatch, tmp_path, unidade=pedida)
    ev = r["eval_job_id"]
    un = pedida.strip().lower()
    assert r["unidade"] == un
    assert main._UNIDADE_DO_CLIENTE_DO_JOB == {ev: fator}
    env = main._env_da_extracao(ev)
    assert env is not None and float(env["UNIDADE_DO_CLIENTE"]) == fator
    assert inseridas[0]["project_name"].endswith(" — avaliação [unidade=%s]" % un)
    (reg,) = [x for x in registros if "unidade informada" in x[1]]
    assert reg[0] == "admin:filhote-inicio" and reg[2] == ev and un in reg[1]
    assert baixados == [DWG, PDF1, PDF2], "a unidade não mexe nos arquivos"
    assert r["sem_sinapi"] is False, "sozinha, roda inteira: pode ser liberada"


def test_CONTROLE_sem_a_opcao_nada_de_unidade(monkeypatch, tmp_path):
    r, _, _, inseridas, registros, _, _ = _rodar(monkeypatch, tmp_path)
    assert r["unidade"] == "" and main._UNIDADE_DO_CLIENTE_DO_JOB == {}
    assert main._env_da_extracao(r["eval_job_id"]) is None
    assert inseridas[0]["project_name"].endswith(" — avaliação")
    assert "unidade" not in inseridas[0]["project_name"]
    assert not [x for x in registros if "unidade informada" in x[1]]


def test_a_unidade_e_so_da_avaliacao_que_pediu(monkeypatch, tmp_path):
    r, *_ = _rodar(monkeypatch, tmp_path, unidade="cm")
    assert main._env_da_extracao("evoutra1") is None
    assert main._env_da_extracao("job-orig") is None, "o projeto do cliente não ganha a unidade"
    assert list(main._UNIDADE_DO_CLIENTE_DO_JOB) == [r["eval_job_id"]]


def test_a_unidade_convive_com_chaves_arquivos_e_sem_sinapi(monkeypatch, tmp_path):
    r, baixados, _, inseridas, _, sem, _ = _rodar(
        monkeypatch, tmp_path, unidade="cm", chaves=CHAVES, arquivos="cad")
    ev = r["eval_job_id"]
    assert baixados == [DWG] and r["arquivos"] == "cad" and r["unidade"] == "cm"
    env = main._env_da_extracao(ev)
    assert env["SIMBOLO_DE_NIVEL_E_ANOTACAO"] == "1" and float(env["UNIDADE_DO_CLIENTE"]) == 0.01
    assert ev in sem
    nome = inseridas[0]["project_name"]
    assert nome.endswith(" — avaliação [SIMBOLO_DE_NIVEL_E_ANOTACAO=1] [sem SINAPI] [unidade=cm]")
    # o leitor de sempre relê o resto como antes, com a marca da unidade no fim
    assert main._pedido_no_nome_da_avaliacao(nome) == ({"SIMBOLO_DE_NIVEL_E_ANOTACAO": "1"}, True)


@pytest.mark.parametrize("torta", ["dm", "centimetros", "0.01", "cm,mm", "pol", "1"])
def test_unidade_digitada_errado_recusa_antes_de_qualquer_pedido(monkeypatch, torta):
    """Avaliação com a unidade errada rodaria como o original e pareceria ter
    rodado com ela."""
    pedidos, inseridas = [], []
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda *a, **k: pedidos.append(a) or (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(main, "_require_admin", lambda *a, **k: {"email": "x"})
    monkeypatch.setattr(main, "_supabase_insert", lambda t, l: inseridas.append(l))
    with pytest.raises(HTTPException) as e:
        main.admin_eval_reprocess("job-orig", request=None, unidade=torta)
    assert e.value.status_code == 400 and "m, cm, mm" in e.value.detail
    assert not pedidos and not inseridas and main._UNIDADE_DO_CLIENTE_DO_JOB == {}


# ══════════════════════════════════════════════════════════════════════════
#  2. O leitor do nome
# ══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("nome, esperado", [
    ("Obra nn — avaliação [unidade=cm]", ("Obra nn — avaliação", "cm")),
    ("Obra nn — avaliação [A=1] [sem SINAPI] [unidade=mm]", ("Obra nn — avaliação [A=1] [sem SINAPI]", "mm")),
    ("Obra nn — avaliação [unidade=m]", ("Obra nn — avaliação", "m")),
    ("Obra nn — avaliação", ("Obra nn — avaliação", None)),
    ("Obra nn — avaliação [unidade=dm]", ("Obra nn — avaliação [unidade=dm]", None)),
    ("Obra nn — avaliação [unidade=cm] ", ("Obra nn — avaliação [unidade=cm] ", None)),
    ("Obra [unidade=cm] nn — avaliação", ("Obra [unidade=cm] nn — avaliação", None)),   # só o FIM conta
    ("", ("", None)), (None, ("", None)),
])
def test_o_leitor_da_unidade_no_nome(nome, esperado):
    assert main._unidade_no_nome_da_avaliacao(nome) == esperado


@pytest.mark.parametrize("fim, esperado", [
    (" — avaliação", ({}, False)),
    (" — avaliação [sem SINAPI]", ({}, True)),
    (" — avaliação [SIMBOLO_DE_NIVEL_E_ANOTACAO=1]", ({"SIMBOLO_DE_NIVEL_E_ANOTACAO": "1"}, False)),
])
def test_a_marca_da_unidade_nao_atrapalha_o_leitor_do_pedido(fim, esperado):
    assert main._pedido_no_nome_da_avaliacao("Obra nn" + fim) == esperado          # CONTROLE
    assert main._pedido_no_nome_da_avaliacao("Obra nn" + fim + " [unidade=cm]") == esperado


def test_unidade_que_nao_existe_no_fim_do_nome_nao_da_pra_reler():
    """Colchete a mais que não é a marca: o leitor estrito recusa, como sempre."""
    assert main._pedido_no_nome_da_avaliacao("Obra nn — avaliação [unidade=dm]") is None


@pytest.mark.parametrize("entrada, esperado", [(None, ""), ("", ""), ("  ", ""), ("cm", "cm"),
                                               ("MM", "mm"), (" m ", "m")])
def test_o_conferente_da_opcao(entrada, esperado):
    assert main._unidade_da_avaliacao(entrada) == esperado


# ══════════════════════════════════════════════════════════════════════════
#  3. A retomada
# ══════════════════════════════════════════════════════════════════════════
@pytest.fixture
def _retomada(monkeypatch):
    registros = []
    monkeypatch.setattr(main, "_CHAVES_DA_AVALIACAO", {})
    monkeypatch.setattr(main, "_SEM_SINAPI_DA_AVALIACAO", set())
    monkeypatch.setattr(main, "_log_error",
                        lambda etapa, msg, job=None, severity="error", **k: registros.append(
                            (etapa, msg, job)))
    return registros


def test_a_avaliacao_retomada_volta_com_a_unidade(_retomada):
    assert main._avaliacao_retomada_com_o_pedido("ev0a1b2c", "Obra nn — avaliação [unidade=cm]") is True
    assert main._UNIDADE_DO_CLIENTE_DO_JOB == {"ev0a1b2c": 0.01}
    assert float(main._env_da_extracao("ev0a1b2c")["UNIDADE_DO_CLIENTE"]) == 0.01
    (reg,) = _retomada
    assert reg[0] == main._ETAPA_RETOMADA_DA_AVALIACAO and "[unidade=cm]" in reg[1]


def test_a_retomada_devolve_chaves_sinapi_e_unidade_juntos(_retomada):
    nome = "Obra nn — avaliação [SIMBOLO_DE_NIVEL_E_ANOTACAO=1] [sem SINAPI] [unidade=mm]"
    assert main._avaliacao_retomada_com_o_pedido("ev0a1b2c", nome) is True
    assert main._CHAVES_DA_AVALIACAO == {"ev0a1b2c": {"SIMBOLO_DE_NIVEL_E_ANOTACAO": "1"}}
    assert main._SEM_SINAPI_DA_AVALIACAO == {"ev0a1b2c"}
    assert main._UNIDADE_DO_CLIENTE_DO_JOB == {"ev0a1b2c": 0.001}


def test_CONTROLE_retomada_sem_unidade_no_nome_nao_inventa_unidade(_retomada):
    assert main._avaliacao_retomada_com_o_pedido("ev0a1b2c", "Obra nn — avaliação [sem SINAPI]") is True
    assert main._UNIDADE_DO_CLIENTE_DO_JOB == {}
    assert main._avaliacao_retomada_com_o_pedido("evffffff", "Obra nn — avaliação") is True
    assert main._UNIDADE_DO_CLIENTE_DO_JOB == {} and len(_retomada) == 1


def test_CONTROLE_job_de_cliente_com_a_marca_no_nome_nunca_ganha_unidade(_retomada):
    """O cliente pode chamar o projeto dele do que quiser."""
    assert main._avaliacao_retomada_com_o_pedido("a1b2c3d4", "Obra nn — avaliação [unidade=cm]") is True
    assert main._UNIDADE_DO_CLIENTE_DO_JOB == {} and not _retomada


def test_quem_ja_tem_a_unidade_na_memoria_nao_e_relido(_retomada):
    main._UNIDADE_DO_CLIENTE_DO_JOB["ev0a1b2c"] = 0.01
    assert main._avaliacao_retomada_com_o_pedido("ev0a1b2c", "nome que não dá pra reler [x] [sem SINAPI]") is True
    assert main._UNIDADE_DO_CLIENTE_DO_JOB == {"ev0a1b2c": 0.01} and not _retomada


def test_a_rota_escreve_o_que_a_retomada_rele(monkeypatch, tmp_path, _retomada):
    """A forma que o leitor espera é a que a rota escreve, não uma cópia dela aqui."""
    r, _, _, inseridas, _, _, _ = _rodar(monkeypatch, tmp_path, unidade="cm", chaves=CHAVES)
    ev, nome = r["eval_job_id"], inseridas[0]["project_name"]
    # o servidor reinicia: nada na memória
    monkeypatch.setattr(main, "_UNIDADE_DO_CLIENTE_DO_JOB", {})
    monkeypatch.setattr(main, "_CHAVES_DA_AVALIACAO", {})
    monkeypatch.setattr(main, "_SEM_SINAPI_DA_AVALIACAO", set())
    assert main._avaliacao_retomada_com_o_pedido(ev, nome) is True
    assert main._UNIDADE_DO_CLIENTE_DO_JOB == {ev: 0.01}
    assert main._CHAVES_DA_AVALIACAO == {ev: {"SIMBOLO_DE_NIVEL_E_ANOTACAO": "1"}}
    assert ev in main._SEM_SINAPI_DA_AVALIACAO
