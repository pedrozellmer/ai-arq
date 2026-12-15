# -*- coding: utf-8 -*-
"""A linha em branco cuja observação traz a conta pronta entra em registro.

🩸 15/12/2026 (job f16acc83): alvenaria e reboco saíram em branco, com a conta
escrita na observação a partir de "194,0m de paredes medido vetorialmente". Quem
revisou copiou os dois resultados pra coluna de quantidade. O comprimento era o
do terreno inteiro, não o da casa.
🚫 Só conta (`motor:conta-em-linha-em-branco`). Não muda linha nenhuma.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules as er  # noqa: E402
import main  # noqa: E402

_ETAPA = "motor:conta-em-linha-em-branco"


class _Item:
    def __init__(self, desc, obs="", qty=0, unit="m²"):
        self.description = desc
        self.unit = unit
        self.quantity = qty
        self.observations = obs


@pytest.mark.parametrize("obs,un,tipo", [
    ("Comprimento total de paredes medido vetorialmente: 194,0m (99 segmentos). "
     "Área calculada: 194,0m × 2,70m = 523,8m² bruto.", "m²", "vetor"),
    ("Perímetro total de paredes medido vetorialmente (38,8 m).", "ml", "vetor"),
    ("38,8 m de paredes medidas VETORIALMENTE × pé-direito.", "m", "vetor"),
    ("Área estimada: perímetro ~6,0m × 2,70m = ~16,2m². Confirmar.", "m²", "conta"),
    ("Soma dos ambientes ≈ 238m² descontando vãos.", "m²", "conta"),
    ("Adotado 280m² bruto para referência.", "m2", "conta"),
    ("Estimativa de perímetro = ~97m, descontando vãos.", "m", "conta"),
    ("Total = 1.047,5 m² bruto.", "m²", "conta"),
])
def test_a_observacao_oferece_numero_pronto(obs, un, tipo):
    assert er.conta_em_linha_em_branco(obs, un, 0) == tipo


@pytest.mark.parametrize("obs,un,qtd", [
    # linha com número não está em branco
    ("Comprimento medido vetorialmente: 194,0m.", "m", 194.0),
    ("Área = ~16,2m².", "m²", 16.2),
    # unidade que não é área nem comprimento
    ("Conta: 2 por banheiro = 4 un; 194,0m medido vetorialmente.", "un", 0),
    ("Verba = ~16,2m² de referência.", "vb", 0),
    # sem número pronto
    ("Área NÃO medida (lida de PDF por IA, não da geometria) — preencha a metragem.", "m²", 0),
    ("Medição vetorial indisponível nesta prancha.", "m²", 0),
    ("Cotas 305 e 300 visíveis na planta.", "m²", 0),
    # número com unidade, mas sem resultado de conta
    ("Barra de 6 m cortada na obra; pé-direito de 2,70m.", "m", 0),
    ("Peça de 60x60 cm = 4 peças por m.", "m²", 0),
    ("", "m²", 0),
    (None, "m²", 0),
    # quantidade que não é número: não acusa
    ("Área = ~16,2m².", "m²", "x"),
])
def test_controle_nao_acusa(obs, un, qtd):
    assert er.conta_em_linha_em_branco(obs, un, qtd) == ""


def test_o_retrato_conta_as_brancas_e_separa_as_que_citam_o_vetor():
    itens = [
        _Item("Alvenaria de vedação", "Paredes medido vetorialmente: 194,0m. = 523,8m² bruto."),
        _Item("Reboco paulista", "194m × 2,70m × 2 faces = ~1.047m² bruto."),
        _Item("Pintura látex", "Área NÃO medida."),
        _Item("Piso da sala", "Área = 28,5 m².", 28.5),
        _Item("Porta interna", "= ~9m de batente", 0, unit="un"),
        _Item("Rodapé", "Perímetro = ~97m.", 0, unit="ml"),
    ]
    r = er.contas_em_linhas_em_branco(itens)
    assert (r["brancas"], r["com_conta"], r["cita_vetor"]) == (4, 3, 1)
    assert r["exemplos"] == ["Alvenaria de vedação (vetor)", "Reboco paulista (conta)",
                             "Rodapé (conta)"]


def test_o_retrato_leva_no_maximo_4_exemplos_e_aguenta_lista_vazia():
    itens = [_Item("Linha %d" % i, "Área = ~10m².") for i in range(7)]
    r = er.contas_em_linhas_em_branco(itens)
    assert r["com_conta"] == 7 and len(r["exemplos"]) == 4
    assert er.contas_em_linhas_em_branco(None) == {
        "brancas": 0, "com_conta": 0, "cita_vetor": 0, "exemplos": []}


def test_o_retrato_nao_muda_linha_nenhuma():
    it = _Item("Alvenaria", "Paredes medido vetorialmente: 194,0m.")
    antes = (it.description, it.unit, it.quantity, it.observations)
    er.contas_em_linhas_em_branco([it])
    assert (it.description, it.unit, it.quantity, it.observations) == antes


def test_quantidade_invalida_no_item_e_pulada():
    it = _Item("Alvenaria", "= ~10m²", qty="x")
    assert er.contas_em_linhas_em_branco([it])["brancas"] == 0


def _fonte():
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "main.py"), encoding="utf-8") as f:
        return f.read().replace("\r\n", "\n")


def test_o_motor_registra_junto_do_retrato_do_selo_e_so_quando_ha_conta():
    fonte = _fonte()
    i = fonte.index("from engine_rules import contas_em_linhas_em_branco as _contas_br")
    j = fonte.index("# ── RETRATO DO SELO (instrumento, não conserto)")
    assert 0 < j - i < 1200
    trecho = fonte[i:j]
    assert "_cbr = _contas_br(all_items)" in trecho
    assert 'if _cbr["com_conta"]:' in trecho
    assert '_log_error("%s",' % _ETAPA in trecho
    assert '"brancas=%d com_conta=%d cita_vetor=%d | %s"' in trecho
    # try próprio: a falha do instrumento não derruba o job
    assert "except Exception as _ecbr:" in trecho
    # só lê: nada no trecho escreve em item
    assert ".quantity =" not in trecho and ".observations =" not in trecho


def test_a_etapa_e_de_diagnostico():
    assert _ETAPA in main._STAGES_DIAGNOSTICO
