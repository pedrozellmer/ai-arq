# -*- coding: utf-8 -*-
"""A linha marcada como TOTAL das de baixo não volta a ✓ MEDIDO na chave do selo.

🩸 01/01/2027: em 90 dias de cliente, 10 linhas de 6 projetos saíram com
"✓ MEDIDO … (conferido contra a geometria do arquivo)" e, na mesma observação,
"⚠ NÃO SOME COM AS DE BAIXO". A regra dos 100% rebaixa o total de propósito; a
chave do selo roda depois e devolvia o selo porque o número bate com o layer.
🔑 TOTAL_DAS_PARTES_NAO_LEVA_SELO=1 deixa a linha estimada; com 0 o motor só conta.
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import engine_rules as er  # noqa: E402
import main  # noqa: E402

_INDICE = {"comprimento": [("ALV", 40.0), ("RODA", 12.5)], "area": [], "contagem": []}

_AVISO_FECHA = ("⚠ NÃO SOME COM AS DE BAIXO: esta linha parece ser o TOTAL de 2 linha(s) "
                "da mesma disciplina, que somam 38.00 ml. Some uma OU outra, nunca as duas. ")
_AVISO_NAO_FECHA = ("⚠ NÃO SOME COM AS DE BAIXO: esta linha parece ser o TOTAL de 2 linha(s) "
                    "com o mesmo nome, mas elas somam 10.00 ml e o total diz 40 — os números "
                    "não fecham. Some uma OU outra, nunca as duas, e confira qual está certa "
                    "no desenho. ")
_AVISO_REDE = ("⚠ NÃO SOME COM AS DE BAIXO: esta linha é a REDE INTEIRA, e 3 linha(s) do "
               "mesmo sistema já trazem o tubo por diâmetro (38.00 ml). Some uma OU outra, "
               "nunca as duas. ")


def _linha(aviso="", layer="ALV", q=40.0, depois=""):
    return {"description": "Parede — comprimento total", "unit": "ml", "quantity": q,
            "confidence": "estimado", "origem": "dxf_geom",
            "observations": "%sFonte: comprimento do layer %s = %.2f m. %s" % (
                aviso, layer, q, depois)}


# ─────────────────────────── a porta anota a marca ───────────────────────────

@pytest.mark.parametrize("aviso", [_AVISO_FECHA, _AVISO_NAO_FECHA, _AVISO_REDE])
def test_a_promocao_da_linha_marcada_sai_anotada(aviso):
    # 🪤 nem o texto "os números não fecham … confira qual está certa" segurava
    # o selo: nenhuma das travas antigas da porta lê esse aviso.
    prom = er.selo_com_prova_da_geometria([_linha(aviso)], _INDICE)
    assert [p["indice"] for p in prom] == [0]          # CONTROLE: a prova existe
    assert prom[0]["total_das_partes"] is True


def test_a_marca_vale_em_qualquer_ponto_da_observacao():
    prom = er.selo_com_prova_da_geometria([_linha(depois=_AVISO_FECHA)], _INDICE)
    assert len(prom) == 1 and prom[0]["total_das_partes"] is True


@pytest.mark.parametrize("depois", [
    "",
    "Não some com as de baixo.",                 # a frase em minúsculas não é a marca
    "Comprimento total das paredes do pavimento.",
    "NAO SOME COM AS DE BAIXO.",                 # sem o til também não
])
def test_sem_a_marca_a_promocao_segue_limpa(depois):
    prom = er.selo_com_prova_da_geometria([_linha(depois=depois)], _INDICE)
    assert len(prom) == 1 and prom[0]["total_das_partes"] is False


def test_a_marca_e_a_mesma_que_o_main_escreve():
    assert er.MARCA_TOTAL_DAS_PARTES == "NÃO SOME COM AS DE BAIXO"
    assert er.MARCA_TOTAL_DAS_PARTES in _AVISO_FECHA and er.MARCA_TOTAL_DAS_PARTES in _AVISO_REDE
    fonte = open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8").read()
    # os três textos que o main monta começam pela marca
    assert fonte.count('f"⚠ %s: esta linha' % er.MARCA_TOTAL_DAS_PARTES) == 3


def test_cada_linha_e_anotada_por_si():
    itens = [_linha(_AVISO_FECHA), _linha(layer="RODA", q=12.5)]
    prom = er.selo_com_prova_da_geometria(itens, _INDICE)
    assert [(p["indice"], p["total_das_partes"]) for p in prom] == [(0, True), (1, False)]


# ───────────────────────────── a chave, no main ──────────────────────────────

def _promovidos():
    return [{"indice": 0, "descricao": "Parede — total", "total_das_partes": True},
            {"indice": 1, "descricao": "Rodapé", "total_das_partes": False},
            {"indice": 2, "descricao": "Soleira"}]


def _prepara(monkeypatch, valor):
    logs = []
    monkeypatch.setattr(
        main, "_chave_do_job",
        lambda j, n, p="0": valor if n == "TOTAL_DAS_PARTES_NAO_LEVA_SELO" else "x")
    monkeypatch.setattr(main, "_log_error", lambda *a, **k: logs.append((a, k)))
    return logs


def test_com_a_chave_em_0_nada_muda_e_o_alcance_e_contado(monkeypatch):
    logs = _prepara(monkeypatch, "0")
    assert main._tira_promocao_de_total("j", _promovidos()) == _promovidos()
    assert logs == [(("motor:selo-em-total-das-partes",
                      "promovidas=3 totais=1 tirou=0", "j"), {"severity": "info"})]


def test_com_a_chave_em_1_so_a_linha_marcada_sai(monkeypatch):
    logs = _prepara(monkeypatch, "1")
    assert [p["indice"] for p in main._tira_promocao_de_total("j", _promovidos())] == [1, 2]
    assert logs == [(("motor:selo-em-total-das-partes",
                      "promovidas=3 totais=1 tirou=1", "j"), {"severity": "info"})]


@pytest.mark.parametrize("valor", ["0", "1"])
def test_sem_linha_marcada_nao_registra_e_devolve_a_mesma_lista(monkeypatch, valor):
    logs = _prepara(monkeypatch, valor)
    limpos = _promovidos()[1:]
    assert main._tira_promocao_de_total("j", limpos) is limpos
    assert main._tira_promocao_de_total("j", []) == []
    assert logs == []


@pytest.mark.parametrize("valor", ["", "x", "true", "2", "01"])
def test_so_o_valor_1_liga(monkeypatch, valor):
    _prepara(monkeypatch, valor)
    assert main._tira_promocao_de_total("j", _promovidos()) == _promovidos()


def test_o_registro_conta_as_linhas_e_nao_leva_texto_do_cliente(monkeypatch):
    logs = _prepara(monkeypatch, "0")
    muitos = [dict(_promovidos()[0], indice=i) for i in range(7)] + _promovidos()[1:]
    main._tira_promocao_de_total("j", muitos)
    assert logs[0][0][1] == "promovidas=9 totais=7 tirou=0"


def test_o_filtro_da_porta_encadeia_o_do_total(monkeypatch):
    """O process_job chama `_tira_promocao_com_ressalva`; é ele que encadeia."""
    logs = _prepara(monkeypatch, "1")
    assert [p["indice"] for p in main._tira_promocao_com_ressalva("j", _promovidos())] == [1, 2]
    assert [a[0][0] for a in logs] == ["motor:selo-em-total-das-partes"]


def test_chave_avaliavel_etapa_de_diagnostico_e_nasce_desligada():
    assert "TOTAL_DAS_PARTES_NAO_LEVA_SELO" in main._CHAVES_AVALIAVEIS
    assert "motor:selo-em-total-das-partes" in main._STAGES_DIAGNOSTICO
    assert main._chave_do_job("job-sem-avaliacao", "TOTAL_DAS_PARTES_NAO_LEVA_SELO") == "0"


# ───────────────────── de ponta a ponta: a porta e a chave ────────────────────

def _passa_pela_porta(monkeypatch, valor, itens):
    logs = []
    monkeypatch.setattr(
        main, "_chave_do_job",
        lambda j, n, p="0": valor if n == "TOTAL_DAS_PARTES_NAO_LEVA_SELO" else "0")
    monkeypatch.setattr(main, "_log_error", lambda *a, **k: logs.append(a))
    prom = main._tira_promocao_com_ressalva(
        "j", er.selo_com_prova_da_geometria(itens, _INDICE))
    return [p["indice"] for p in prom], logs


def test_com_a_chave_ligada_o_total_fica_laranja_e_a_vizinha_sobe(monkeypatch):
    itens = [_linha(_AVISO_FECHA), _linha(layer="RODA", q=12.5), _linha(_AVISO_REDE),
             _linha(_AVISO_NAO_FECHA)]
    sobem, logs = _passa_pela_porta(monkeypatch, "1", itens)
    assert sobem == [1]
    assert logs == [("motor:selo-em-total-das-partes", "promovidas=4 totais=3 tirou=1", "j")]


def test_com_a_chave_desligada_o_total_sobe_como_sempre(monkeypatch):
    itens = [_linha(_AVISO_FECHA), _linha(layer="RODA", q=12.5)]
    sobem, logs = _passa_pela_porta(monkeypatch, "0", itens)
    assert sobem == [0, 1]
    assert logs == [("motor:selo-em-total-das-partes", "promovidas=2 totais=1 tirou=0", "j")]

