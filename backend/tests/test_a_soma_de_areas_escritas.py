# -*- coding: utf-8 -*-
"""A soma de ÁREAS escritas na prancha (31/12/2026) — só registro.

Em PDF a área de uma linha costuma ser a soma das áreas escritas na prancha
("12,50 + 8,30 + 4,20 = 25,00 m²"). O registro `motor:soma-de-areas-escritas`
conta, por projeto, quantas dessas linhas têm TODAS as parcelas no texto do PDF
daquela prancha, quantas têm só algumas e quantas não têm nenhuma. Nada muda na
linha: nem número, nem selo, nem observação.
"""
import os
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules  # noqa: E402

_STAGE = "motor:soma-de-areas-escritas"
_OBS = "Soma das áreas escritas na planta: SALA 12,50 + COZINHA 8,30 + BANHO 4,20 = 25,00 m²."
_conta = engine_rules.soma_de_areas_escritas_na_prancha
_resumo = engine_rules.resumo_da_soma_de_areas_escritas


def _nums(*valores):
    return frozenset(int(round(v * 100)) for v in valores)


def _linha(qtd=25.0, obs=_OBS, un="m²", arquivo="planta.pdf", pagina=0, selo="estimado",
           origem="vision_pdf"):
    return {"arquivo": arquivo, "pagina": pagina, "unidade": un, "quantidade": qtd,
            "texto": obs, "selo": selo, "origem": origem}


_PRANCHA = {("planta.pdf", 0): _nums(12.5, 8.3, 4.2, 25.0, 2.6)}


# ───────────────────────── a conta ─────────────────────────

def test_todas_as_parcelas_e_o_total_estao_na_prancha():
    assert _conta([_linha()], _PRANCHA) == {
        "linhas": 1, "todas": 1, "total_escrito": 1, "parcial": 0, "nenhuma": 0,
        "sem_texto": 0, "com_selo": 0, "ex": ["3/3+T"]}


def test_o_total_nao_escrito_e_contado_a_parte():
    r = _conta([_linha()], {("planta.pdf", 0): _nums(12.5, 8.3, 4.2)})
    assert (r["todas"], r["total_escrito"], r["ex"]) == (1, 0, ["3/3"])


def test_so_algumas_parcelas_na_prancha_e_parcial():
    r = _conta([_linha()], {("planta.pdf", 0): _nums(12.5, 8.3, 25.0)})
    assert (r["todas"], r["parcial"], r["nenhuma"], r["ex"]) == (0, 1, 0, ["2/3+T"])


def test_divisao_que_nao_esta_no_desenho_nao_tem_parcela_nenhuma():
    """A IA pode escrever uma divisão coerente que não está na prancha."""
    r = _conta([_linha()], {("planta.pdf", 0): _nums(25.0, 9.99)})
    assert (r["todas"], r["parcial"], r["nenhuma"], r["ex"]) == (0, 0, 1, ["0/3+T"])


def test_a_prancha_e_a_da_linha_e_nao_outra():
    outra = {("planta.pdf", 1): _nums(12.5, 8.3, 4.2, 25.0), ("planta.pdf", 0): _nums(1.11)}
    assert _conta([_linha(pagina=0)], outra)["nenhuma"] == 1
    assert _conta([_linha(pagina=1)], outra)["todas"] == 1


def test_sem_pagina_vale_o_arquivo_de_uma_prancha_so():
    assert _conta([_linha(pagina=None)], _PRANCHA)["todas"] == 1
    duas = dict(_PRANCHA)
    duas[("planta.pdf", 1)] = _nums(3.33)
    assert _conta([_linha(pagina=None)], duas)["sem_texto"] == 1


def test_o_nome_do_arquivo_nao_depende_de_caixa():
    assert _conta([_linha(arquivo="PLANTA.PDF")], _PRANCHA)["todas"] == 1
    assert _conta([_linha()], {(" Planta.PDF ", 0): _PRANCHA[("planta.pdf", 0)]})["todas"] == 1


@pytest.mark.parametrize("linha", [
    _linha(arquivo="outra.pdf"), _linha(arquivo=""),
])
def test_prancha_sem_texto_guardado_fica_em_sem_texto(linha):
    r = _conta([linha], _PRANCHA)
    assert (r["linhas"], r["sem_texto"], r["todas"], r["ex"]) == (1, 1, 0, [])


def test_o_selo_da_linha_e_contado():
    assert _conta([_linha(selo="confirmado"), _linha()], _PRANCHA)["com_selo"] == 1


def test_guarda_ate_quatro_exemplos():
    r = _conta([_linha() for _ in range(6)], _PRANCHA)
    assert r["linhas"] == 6 and r["ex"] == ["3/3+T"] * 4


@pytest.mark.parametrize("linha", [
    _linha(un="m"), _linha(un="un"), _linha(un=""),                  # não é área
    _linha(origem="revisao_cliente"),                                # número do cliente
    _linha(qtd=30.0),                                                # o total não é a linha
    _linha(obs="Área lida do quadro: 25,00 m²."),                    # sem soma
    _linha(obs="SALA 12,50 + COZINHA 8,30 + BANHO 4,00 = 25,00 m²"),  # não fecha: outra régua
    _linha(obs="(2 × 6,25) + 8,30 + 4,20 = 25,00 m²"),               # parcela com conta
    _linha(obs=None), _linha(qtd=None), _linha(qtd="x"),
])
def test_CONTROLE_linha_que_nao_entra(linha):
    assert _conta([linha], _PRANCHA) == {}


def test_CONTROLE_sem_linhas_ou_sem_numeros():
    assert _conta([], _PRANCHA) == {} and _conta(None, None) == {}
    assert _conta([_linha()], None)["sem_texto"] == 1


def test_a_linha_nao_muda():
    l = _linha()
    antes = dict(l)
    _conta([l], _PRANCHA)
    assert l == antes


def test_o_resumo():
    assert _resumo(_conta([_linha(), _linha(selo="confirmado", arquivo="x.pdf")], _PRANCHA)) == (
        "linhas=2 todas=1 total_escrito=1 parcial=0 nenhuma=0 sem_texto=1 com_selo=1 ex=[3/3+T]")


# ─────────── a régua de 12/10 segue a mesma (ela passou a usar o mesmo leitor) ───────────

def test_a_soma_que_nao_fecha_segue_avisando():
    assert engine_rules.soma_escrita_que_nao_fecha(
        "SALA 12,50 + COZINHA 8,30 + BANHO 4,00 = 25,00 m²", 25.0) == (24.8, 25.0, 3)
    assert engine_rules.soma_escrita_que_nao_fecha(_OBS, 25.0) is None
    assert engine_rules.soma_escrita_que_nao_fecha(_OBS, "x") is None


# ───────────────────────── no process_job ─────────────────────────

class _Item:
    def __init__(self, qty=25.0, obs=_OBS, unit="m²", ref="planta.pdf (p1 · Planta baixa)"):
        self.unit, self.quantity, self.observations = unit, qty, obs
        self.ref_sheet, self.confidence, self.origem = ref, "estimado", "vision_pdf"


def _roda(itens, numeros="tem", funcao=None):
    """Recorta e EXECUTA o trecho do `process_job` que chama o passo."""
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("# 31/12: a soma de ÁREAS escritas na prancha")
    ini = src.rindex(chr(10), 0, i) + 1
    fim = src.index("# 🩸 A MESMA PEÇA COM SELO EM VÁRIAS PRANCHAS", i)
    fim = src.rindex("# ───", 0, fim)
    codigo = textwrap.dedent(src[ini:src.rindex(chr(10), 0, fim) + 1])
    logs = []
    ns = {"all_items": itens, "job_id": "jobteste",
          "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, job, kw))}
    if numeros == "tem":
        ns["_numeros_do_texto_por_prancha"] = dict(_PRANCHA)
    elif numeros == "vazio":
        ns["_numeros_do_texto_por_prancha"] = {}
    if funcao:
        import builtins
        real = builtins.__import__

        def _imp(nome, *a, **k):
            if nome == "engine_rules":
                raise RuntimeError("boom")
            return real(nome, *a, **k)
        ns["__builtins__"] = dict(vars(builtins), __import__=_imp)
    exec(compile(codigo, "passo-da-soma-de-areas", "exec"), ns)
    return logs


def test_o_log_e_gravado_e_a_linha_fica_igual():
    it = _Item()
    assert _roda([it]) == [(_STAGE, "linhas=1 todas=1 total_escrito=1 parcial=0 nenhuma=0 "
                                    "sem_texto=0 com_selo=0 ex=[3/3+T]", "jobteste",
                            {"severity": "info"})]
    assert (it.quantity, it.observations, it.confidence) == (25.0, _OBS, "estimado")


def test_a_pagina_vem_do_ref_sheet():
    assert "sem_texto=0" in _roda([_Item(ref="planta.pdf (p1)")])[0][1]
    assert "nenhuma=0 sem_texto=1" in _roda([_Item(ref="planta.pdf (p2)")])[0][1]


@pytest.mark.parametrize("numeros", ["vazio", "nao-existe"])
def test_CONTROLE_projeto_sem_texto_de_pdf_nao_grava_nada(numeros):
    assert _roda([_Item()], numeros=numeros) == []


def test_CONTROLE_sem_linha_com_soma_nao_ha_registro():
    assert _roda([_Item(obs="Área lida do quadro: 25,00 m².")]) == []


def test_um_erro_no_passo_nao_derruba_o_job():
    assert _roda([_Item()], funcao="quebra") == [
        (_STAGE, "FALHOU: boom", "jobteste", {"severity": "warning"})]
