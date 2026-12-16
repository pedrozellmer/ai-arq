# -*- coding: utf-8 -*-
"""A peça da referência colada, contada de novo em cada prancha, entra em registro.

🩸 16/12/2026 (job e33d2e6f): três pranchas com a mesma base colada como
referência; a peça de dentro dela saiu em três linhas (236, 236 e 708), uma com
selo. O extrator lê um arquivo por vez; só no fim do job o projeto inteiro existe.
🛑 Nasce desligada: BASE_DE_REFERENCIA_REPETIDA_REBAIXA=1 tira o selo e avisa;
com 0 só conta (`motor:base-de-referencia-repetida`). Não mexe na quantidade.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules as er  # noqa: E402
import main  # noqa: E402
from models import Confidence  # noqa: E402

_CHAVE = "BASE_DE_REFERENCIA_REPETIDA_REBAIXA"
_ETAPA = "motor:base-de-referencia-repetida"
_PECA = "BASE-ARQ$0$GUARDA-CORPO TIPO 1"
_OBS = ("Fonte: 236 INSERTs do bloco aninhado '%s' (procedência_blocos do DXF). "
        "Contagem literal." % _PECA)


def _arq(nome, **aninhados):
    return {"nome": nome, "status": "cotas", "aninhados": aninhados}


def _tres_pranchas():
    """A base colada nas três; na terceira ela entra 3 vezes."""
    return [_arq("p1", **{"BASE-ARQ": {_PECA: 236, "BASE-ARQ$0$PILAR": 40}}),
            _arq("p2", **{"BASE-ARQ": {_PECA: 236, "BASE-ARQ$0$PILAR": 41}}),
            _arq("p3", **{"BASE-ARQ": {_PECA: 708}})]


# ── as peças repetidas ──────────────────────────────────────────────────────
def test_a_mesma_contagem_em_duas_pranchas_e_repeticao():
    rep = er.pecas_de_referencia_repetidas(_tres_pranchas())
    assert list(rep) == [_PECA.lower()]
    assert rep[_PECA.lower()] == {"nome": _PECA, "contagens": [236, 236, 708],
                                  "arquivos": 3, "iguais": 2}


def test_quantidade_que_muda_de_prancha_pra_prancha_nao_e_repeticao():
    """Pavimentos diferentes: 40 pilares numa, 41 na outra."""
    rep = er.pecas_de_referencia_repetidas(_tres_pranchas())
    assert "base-arq$0$pilar" not in rep


def test_peca_que_nao_veio_de_referencia_colada_nao_entra():
    """Sem "$0$" no nome, a mesma contagem em duas pranchas é o caso medido das
    pranchas diferentes (assentos, portas): fora da régua."""
    arqs = [_arq("p1", **{"SALA": {"CADEIRA": 18}}), _arq("p2", **{"SALA": {"CADEIRA": 18}})]
    assert er.pecas_de_referencia_repetidas(arqs) == {}


def test_uma_prancha_so_nao_e_repeticao():
    assert er.pecas_de_referencia_repetidas([_tres_pranchas()[0]]) == {}


def test_a_peca_em_dois_pais_do_mesmo_arquivo_soma_e_o_layer_desligado_e_a_mesma_peca():
    arqs = [_arq("p1", **{"A": {_PECA: 100}, "B": {_PECA + " (desl)": 136}}),
            _arq("p2", **{"A": {_PECA: 236}})]
    assert er.pecas_de_referencia_repetidas(arqs)[_PECA.lower()]["contagens"] == [236, 236]


@pytest.mark.parametrize("arqs", [
    None, [], [None, "x", {}], [{"aninhados": None}], [{"aninhados": {"A": None}}],
    [{"aninhados": {"A": {_PECA: "muitas"}}}, {"aninhados": {"A": {_PECA: 0}}}],
])
def test_entrada_torta_nao_derruba(arqs):
    assert er.pecas_de_referencia_repetidas(arqs) == {}


# ── a linha ─────────────────────────────────────────────────────────────────
def _rep():
    return er.pecas_de_referencia_repetidas(_tres_pranchas())


def test_a_linha_com_a_contagem_da_peca_leva_o_aviso():
    aviso = er.linha_da_base_de_referencia_repetida(_OBS, 236, "un", _rep())
    assert aviso.startswith(er.MARCA_BASE_DE_REFERENCIA_REPETIDA +
                            ": a peça '%s' aparece com 236 un em 2 arquivos" % _PECA)
    assert "confira antes de somar" in aviso


@pytest.mark.parametrize("qtd", [708, 1180])
def test_a_contagem_da_terceira_prancha_e_a_soma_de_todas_tambem(qtd):
    aviso = er.linha_da_base_de_referencia_repetida(_OBS, qtd, "un", _rep())
    assert "aparece com 236 un em 2 arquivos" in aviso


@pytest.mark.parametrize("obs,qtd,un", [
    (_OBS, 235, "un"),                       # número que não é o de nenhuma prancha
    (_OBS, 236, "m"),                        # não é contagem
    (_OBS, 236.5, "un"),
    (_OBS, 0, "un"),
    (_OBS, "muitas", "un"),
    ("Fonte: 236 INSERTs do bloco 'GUARDA-CORPO'.", 236, "un"),   # outra peça
    ("", 236, "un"),
])
def test_o_que_nao_e_a_contagem_da_peca_fica_sem_aviso(obs, qtd, un):
    assert er.linha_da_base_de_referencia_repetida(obs, qtd, un, _rep()) == ""


def test_a_peca_citada_de_passagem_nao_decide():
    obs = ("Fonte: 236 INSERTs do bloco 'BASE-ARQ$0$GRADIL'. O bloco '%s' (236) "
           "é outro item." % _PECA)
    nomes = ["BASE-ARQ$0$GRADIL", _PECA]
    assert er.linha_da_base_de_referencia_repetida(obs, 236, "un", _rep(), nomes) == ""
    # 🪤 sem a lista inteira, a citada de passagem vira a fonte (armadilha de 29/09)
    assert er.linha_da_base_de_referencia_repetida(obs, 236, "un", _rep()) != ""


def test_os_nomes_sao_todas_as_pecas_de_dentro_dos_blocos_sem_os_pais():
    arqs = _tres_pranchas() + [_arq("p4", **{"SALA": {"CADEIRA (desl)": 18}}), None, {}]
    assert er.nomes_das_pecas_aninhadas(arqs) == [_PECA, "BASE-ARQ$0$PILAR", "CADEIRA"]
    assert er.nomes_das_pecas_aninhadas(None) == []


def test_o_pai_citado_antes_da_peca_nao_tira_o_aviso():
    obs = "Fonte: xref BASE-ARQ, bloco aninhado '%s' = 236 inserções." % _PECA
    nomes = er.nomes_das_pecas_aninhadas(_tres_pranchas())
    assert er.linha_da_base_de_referencia_repetida(obs, 236, "un", _rep(), nomes) != ""


def test_nome_que_e_o_comeco_de_outro_nao_se_confunde():
    arqs = [_arq("p1", **{"R": {"R$0$X-FF": 321, "R$0$X-FFT": 160}}),
            _arq("p2", **{"R": {"R$0$X-FF": 321, "R$0$X-FFT": 165}})]
    rep = er.pecas_de_referencia_repetidas(arqs)
    assert list(rep) == ["r$0$x-ff"]
    obs = "Fonte: 160 INSERTs do bloco aninhado 'R$0$X-FFT'."
    assert er.linha_da_base_de_referencia_repetida(obs, 160, "un", rep) == ""


def test_sem_peca_repetida_nao_ha_aviso():
    assert er.linha_da_base_de_referencia_repetida(_OBS, 236, "un", {}) == ""


def test_a_marca_e_de_rebaixamento_e_nao_colide():
    """Senão a chave do selo promove de novo a linha que a regra rebaixou."""
    m = er.MARCA_BASE_DE_REFERENCIA_REPETIDA
    assert m in er.MARCAS_DE_REBAIXAMENTO
    aviso = er.linha_da_base_de_referencia_repetida(_OBS, 236, "un", _rep())
    assert er.marca_de_rebaixamento(aviso + _OBS) == m
    assert not any(m in o or o in m for o in er.MARCAS_DE_REBAIXAMENTO if o != m)


# ── o registro do motor ─────────────────────────────────────────────────────
class _Item:
    def __init__(self, desc, qty, obs=_OBS, unit="un", conf=Confidence.CONFIRMADO):
        self.description = desc
        self.unit = unit
        self.quantity = qty
        self.observations = obs
        self.confidence = conf


def _itens():
    return [_Item("Guarda-corpo metálico", 236),
            _Item("Guarda-corpo metálico (prancha 2)", 236, conf=Confidence.ESTIMADO),
            _Item("Guarda-corpo metálico (prancha 3)", 708),
            _Item("Piso cerâmico", 120.5, obs="Fonte: layer PISO.", unit="m²")]


def test_no_registro_a_peca_citada_de_passagem_nao_entra(monkeypatch):
    """O registro passa a lista inteira das peças do envio."""
    logs = _prepara_log(monkeypatch)
    it = _Item("Pilar metálico", 236,
               obs="Fonte: 236 INSERTs do bloco 'BASE-ARQ$0$PILAR'. Igual a '%s'." % _PECA)
    main._registra_base_de_referencia_repetida("j", [it], _tres_pranchas())
    assert " linhas=0 " in logs[0][0][1]


def _prepara_log(monkeypatch):
    logs = []
    monkeypatch.setattr(main, "_log_error", lambda *a, **k: logs.append((a, k)))
    return logs


def test_desligada_so_conta_e_nao_toca_em_linha_nenhuma(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    logs = _prepara_log(monkeypatch)
    itens = _itens()
    main._registra_base_de_referencia_repetida("j", itens, _tres_pranchas())
    assert len(logs) == 1 and logs[0][0][0] == _ETAPA and logs[0][1] == {"severity": "info"}
    assert logs[0][0][1].startswith(
        "liga=0 arquivos=3 pecas=1 linhas=3 com_selo=2 rebaixadas=0 | "
        "pecas: %s=236+236+708 | linhas: Guarda-corpo metálico=236 · " % _PECA)
    assert [i.confidence for i in itens[:3]] == [
        Confidence.CONFIRMADO, Confidence.ESTIMADO, Confidence.CONFIRMADO]
    assert all(i.observations == _OBS for i in itens[:3])
    assert [i.quantity for i in itens] == [236, 236, 708, 120.5]


def test_ligada_tira_o_selo_avisa_e_nao_mexe_na_quantidade(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    logs = _prepara_log(monkeypatch)
    itens = _itens()
    main._registra_base_de_referencia_repetida("j", itens, _tres_pranchas())
    assert logs[0][0][1].startswith("liga=1 arquivos=3 pecas=1 linhas=3 com_selo=2 rebaixadas=2 |")
    assert all(i.confidence == Confidence.ESTIMADO for i in itens[:3])
    assert all(i.observations.startswith(er.MARCA_BASE_DE_REFERENCIA_REPETIDA) and
               i.observations.endswith(_OBS) for i in itens[:3])
    assert [i.quantity for i in itens] == [236, 236, 708, 120.5]
    # a linha que não é da peça fica como estava
    assert itens[3].observations == "Fonte: layer PISO." and \
        itens[3].confidence == Confidence.CONFIRMADO


def test_ligada_no_reprocesso_o_aviso_nao_repete(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    _prepara_log(monkeypatch)
    itens = _itens()
    main._registra_base_de_referencia_repetida("j", itens, _tres_pranchas())
    antes = itens[0].observations
    main._registra_base_de_referencia_repetida("j", itens, _tres_pranchas())
    assert itens[0].observations == antes
    assert antes.count(er.MARCA_BASE_DE_REFERENCIA_REPETIDA) == 1


def test_peca_repetida_sem_linha_que_a_conte_ainda_registra(monkeypatch):
    logs = _prepara_log(monkeypatch)
    main._registra_base_de_referencia_repetida("j", [_itens()[3]], _tres_pranchas())
    assert logs[0][0][1].startswith("liga=0 arquivos=3 pecas=1 linhas=0 com_selo=0 rebaixadas=0 |")
    assert logs[0][0][1].endswith("| linhas: -")


@pytest.mark.parametrize("arqs", [None, [], [{"nome": "p1"}], [_arq("p1", **{"A": {_PECA: 9}})]])
def test_sem_peca_repetida_nao_registra_nem_le_a_chave(monkeypatch, arqs):
    logs = _prepara_log(monkeypatch)

    def _nao_chame(*_a, **_k):
        raise AssertionError("a chave só é lida quando o caso existe")
    monkeypatch.setattr(main, "_chave_do_job", _nao_chame)
    main._registra_base_de_referencia_repetida("j", _itens(), arqs)
    assert logs == []


def test_falha_do_registro_nao_derruba(monkeypatch):
    logs = _prepara_log(monkeypatch)

    def _quebra(_arqs):
        raise RuntimeError("régua fora do ar")
    monkeypatch.setattr(er, "pecas_de_referencia_repetidas", _quebra)
    main._registra_base_de_referencia_repetida("j", _itens(), _tres_pranchas())
    assert logs[0][0][0] == _ETAPA and logs[0][0][1].startswith("FALHOU: régua fora do ar")
    assert logs[0][1] == {"severity": "warning"}


# ── a ligação no motor ──────────────────────────────────────────────────────
def _fonte():
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "main.py"), encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def test_cada_arquivo_leva_as_pecas_de_dentro_dos_blocos_pro_fim_do_job():
    fonte = _fonte()
    i = fonte.index('_an_u = (_md_u.get("procedencia_blocos") or {}).get("aninhados")')
    trecho = fonte[i:i + 400]
    assert 'if _an_u:\n                                _res_esc["aninhados"] = _an_u' in trecho
    assert fonte.index("_escala_arqs.append(_res_esc)") > i


def test_o_motor_chama_uma_vez_antes_da_rede_do_selo_e_job_sem_cad_passa():
    fonte = _fonte()
    assert fonte.count("_registra_base_de_referencia_repetida(") == 2   # a def + 1 chamada
    i = fonte.index("            _registra_base_de_referencia_repetida(job_id, all_items, _escala_arqs)")
    j = fonte.index("from engine_rules import selos_sem_geometria as _ssg")
    assert 0 < j - i < 400
    assert "except NameError:" in fonte[i:j]


def test_chave_avaliavel_etapa_de_diagnostico_e_nasce_desligada(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    assert _CHAVE in main._CHAVES_AVALIAVEIS
    assert _ETAPA in main._STAGES_DIAGNOSTICO
    assert main._chave_do_job("job-sem-avaliacao", _CHAVE) == "0"
