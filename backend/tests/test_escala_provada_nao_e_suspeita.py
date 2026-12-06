# -*- coding: utf-8 -*-
"""Prancha que provou a própria escala por cota não é suspeita (06/12/2026).

Um projeto de casa com 7 DWG: instalações em milímetros, arquitetura em
centímetros. Quatro pranchas tiveram a escala conferida pelas cotas do próprio
desenho — duas em mm e duas em cm. A trava de escala divergente, ao ver duas
"verdades" provadas, caía no ramo "sem árbitro":

  · o aviso dizia "nenhuma prancha provou a escala por cota", logo acima do
    aviso "✅ Escala conferida pelo próprio desenho" das mesmas pranchas;
  · e "um projeto tem uma unidade só, então alguma dessas leituras está errada";
  · TODAS as pranchas viravam suspeitas: 2 das 5 linhas rebaixadas eram de
    prancha com a escala provada.

📏 3 de 21 projetos com escala divergente em 90 dias.

🔑 Chave ESCALA_PROVADA_NAO_E_SUSPEITA, nasce em 0: com 0 só conta em
`motor:escala-provadas-discordam`; com 1 só a prancha SEM prova é suspeita e o
aviso diz o que houve. Só rebaixa menos — nunca promove.
"""
import os
import sys
import types

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
if _AQUI not in sys.path:
    sys.path.insert(0, _AQUI)

import _executa  # noqa: E402
from engine_rules import (  # noqa: E402
    MARCA_ESCALA_DIVERGENTE,
    escala_das_provadas,
    escala_divergente,
)


def _p(prancha, fator, regua="nao-decidiu"):
    return {"prancha": prancha, "fator": fator, "regua": regua, "unidade": "?"}


def _casa():
    """A anatomia medida: 4 provadas (2 em mm, 2 em cm) e 3 sem cota utilizável."""
    return [_p("hid-01.dxf", 0.001), _p("hid-02.dxf", 0.001, "validada"),
            _p("ele-01.dxf", 0.001, "validada"), _p("ele-02.dxf", 0.001),
            _p("ele-03.dxf", 0.001),
            _p("arq-01.dxf", 0.01, "validada"), _p("arq-02.dxf", 0.01, "validada")]


_SEM_PROVA = {"hid-01.dxf", "ele-02.dxf", "ele-03.dxf"}


# ───────────── a régua ─────────────

def test_CONTROLE_o_defeito_existe_na_regua_de_antes():
    div, susp, resumo = escala_divergente(_casa())
    assert div is True and len(susp) == 7
    assert "nenhuma prancha provou a escala por cota" in resumo


def test_so_a_prancha_sem_prova_e_suspeita():
    r = escala_das_provadas(_casa())
    assert r["suspeitas"] == _SEM_PROVA
    assert r["provadas"] == 4
    assert "nenhuma prancha provou" not in r["resumo"]
    assert "4 tiveram a escala conferida" in r["resumo"]
    assert "em 3 nenhuma cota conferiu a unidade" in r["resumo"]
    for nome in _SEM_PROVA:
        assert nome in r["resumo"]


def test_todas_provadas_nao_ha_suspeita():
    r = escala_das_provadas([_p("a.dxf", 0.001, "validada"), _p("b.dxf", 0.01, "corrigida")])
    assert r["suspeitas"] == set() and r["provadas"] == 2
    assert r["resumo"].endswith("valem como estão.")


def test_mais_de_quatro_sem_prova_o_resumo_nao_lista_todas():
    esc = _casa() + [_p("x-%d.dxf" % i, 0.001) for i in range(4)]
    r = escala_das_provadas(esc)
    assert len(r["suspeitas"]) == 7
    assert "e mais 3" in r["resumo"]


def test_CONTROLE_fora_do_caso_devolve_None():
    # não diverge
    assert escala_das_provadas([_p("a", 0.001, "validada"), _p("b", 0.001)]) is None
    # diverge e NENHUMA provou: segue sem árbitro, com a régua de antes
    assert escala_das_provadas([_p("a", 0.001), _p("b", 0.01)]) is None
    # diverge e as provadas CONCORDAM: a régua de antes já tem árbitro
    assert escala_das_provadas([_p("a", 0.001, "validada"), _p("b", 0.001, "validada"),
                                _p("c", 1.0)]) is None
    # régua que não prova (plausibilidade) não conta como provada
    assert escala_das_provadas([_p("a", 0.001, "validada"),
                                _p("b", 0.01, "corrigida_plausibilidade")]) is None
    # diferença abaixo de 10× não é divergência
    assert escala_das_provadas([_p("a", 1.0, "validada"), _p("b", 1.05, "validada")]) is None
    assert escala_das_provadas([]) is None and escala_das_provadas(None) is None


# ───────────── o bloco REAL do process_job ─────────────

def _item(prancha, unit="m", q=42.3):
    from models import BudgetItem, Confidence
    return BudgetItem(item_num="1", description="Tubulação — comprimento",
                      unit=unit, quantity=q, observations="Fonte: layer P-PIPE.",
                      ref_sheet=prancha, confidence=Confidence.CONFIRMADO,
                      origem="dxf_geom")


def _selo(it):
    return str(getattr(it.confidence, "value", it.confidence))


def _roda(itens, escalas, chave):
    import main
    logs = []
    pd = types.SimpleNamespace(warnings=[])
    lidas = []

    def _chave(job_id, nome, padrao="0"):
        lidas.append(nome)
        return chave if nome == "ESCALA_PROVADA_NAO_E_SUSPEITA" else padrao

    escopo = dict(vars(main))
    escopo.update(_escala_por_prancha=escalas, all_items=itens, project_data=pd,
                  job_id="job-teste", _chave_do_job=_chave,
                  _log_error=lambda stage, msg, *a, **k: logs.append((stage, msg)))
    _executa.roda("process_job", "_esc_div(_escala_por_prancha)", escopo, tamanho=1)
    return pd.warnings, logs, lidas


def _itens_da_casa():
    return {n: _item(n) for n in ("hid-01.dxf", "hid-02.dxf", "ele-02.dxf", "arq-01.dxf")}


def test_com_a_chave_em_0_nada_muda_e_o_alcance_vai_pro_log():
    its = _itens_da_casa()
    avisos, logs, _ = _roda(list(its.values()), _casa(), "0")
    assert all(_selo(i) == "estimado" for i in its.values()), "chave em 0 mudou a planilha"
    assert len(avisos) == 1 and "nenhuma prancha provou a escala por cota" in avisos[0]
    assert "Um projeto tem uma unidade só" in avisos[0]
    conta = [m for e, m in logs if e == "motor:escala-provadas-discordam"]
    assert len(conta) == 1
    assert "liga=0 provadas=4 suspeitas_sem_a_chave=7 suspeitas_com_a_chave=3" in conta[0]


def test_com_a_chave_em_1_a_prancha_provada_fica_com_o_selo():
    its = _itens_da_casa()
    avisos, logs, _ = _roda(list(its.values()), _casa(), "1")
    assert _selo(its["hid-02.dxf"]) == "confirmado"
    assert _selo(its["arq-01.dxf"]) == "confirmado"
    assert MARCA_ESCALA_DIVERGENTE not in its["hid-02.dxf"].observations
    # a prancha sem cota conferida segue rebaixada, com a marca que a chave do selo respeita
    for nome in ("hid-01.dxf", "ele-02.dxf"):
        assert _selo(its[nome]) == "estimado", nome
        assert its[nome].observations.startswith(MARCA_ESCALA_DIVERGENTE)
    assert len(avisos) == 1
    aviso = avisos[0]
    assert aviso.startswith("⚠ ESCALA: As pranchas deste projeto estão em unidades diferentes")
    assert "nenhuma prancha provou" not in aviso
    assert "Um projeto tem uma unidade só" not in aviso
    assert "(2 item(ns) rebaixados)" in aviso
    assert any("liga=1" in m for e, m in logs if e == "motor:escala-provadas-discordam")
    assert any(e == "motor:escala-divergente" and "rebaixei=2" in m for e, m in logs)


def test_com_a_chave_em_1_e_todas_provadas_nao_ha_aviso_nem_rebaixamento():
    esc = [_p("a.dxf", 0.001, "validada"), _p("b.dxf", 0.01, "validada")]
    a, b = _item("a.dxf"), _item("b.dxf")
    avisos, logs, _ = _roda([a, b], esc, "1")
    assert _selo(a) == _selo(b) == "confirmado"
    assert avisos == []
    assert not any(e == "motor:escala-divergente" for e, _ in logs)
    # CONTROLE: a mesma entrada com a chave em 0 rebaixa as duas e avisa
    a, b = _item("a.dxf"), _item("b.dxf")
    avisos, _, _ = _roda([a, b], esc, "0")
    assert _selo(a) == _selo(b) == "estimado" and len(avisos) == 1


def test_contagem_nao_entra_de_nenhum_jeito():
    for chave in ("0", "1"):
        it = _item("hid-01.dxf", unit="un", q=3)
        _roda([it], _casa(), chave)
        assert _selo(it) == "confirmado"


def test_a_chave_nunca_promove():
    from models import Confidence
    it = _item("hid-02.dxf")
    it.confidence = Confidence.ESTIMADO
    _roda([it], _casa(), "1")
    assert _selo(it) == "estimado"


def test_fora_do_caso_a_chave_nem_e_lida_e_a_trava_e_a_de_antes():
    """Uma só provada (árbitro) e nenhuma provada: a chave ligada não muda nada."""
    for esc, espera in (
            ([_p("a.dxf", 1.0, "validada"), _p("b.dxf", 0.001)],
             {"a.dxf": "confirmado", "b.dxf": "estimado"}),
            ([_p("a.dxf", 1.0), _p("b.dxf", 0.001)],
             {"a.dxf": "estimado", "b.dxf": "estimado"})):
        its = {n: _item(n) for n in espera}
        avisos, logs, lidas = _roda(list(its.values()), esc, "1")
        assert {n: _selo(i) for n, i in its.items()} == espera
        assert "ESCALA_PROVADA_NAO_E_SUSPEITA" not in lidas
        assert not any(e == "motor:escala-provadas-discordam" for e, _ in logs)
        assert len(avisos) == 1 and "Um projeto tem uma unidade só" in avisos[0]


def test_a_chave_nasce_em_0_e_o_log_e_diagnostico():
    import main
    assert "ESCALA_PROVADA_NAO_E_SUSPEITA" in main._CHAVES_AVALIAVEIS
    assert "motor:escala-provadas-discordam" in main._STAGES_DIAGNOSTICO
    assert os.environ.get("ESCALA_PROVADA_NAO_E_SUSPEITA") in (None, "0")
    assert main._chave_do_job("job-qualquer", "ESCALA_PROVADA_NAO_E_SUSPEITA") == "0"
