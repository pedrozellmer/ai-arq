# -*- coding: utf-8 -*-
"""Selo da tabela impressa só em quem LEU a quantidade na tabela.

🩸 07/12/2026: PDF de uma casa térrea. 16 linhas de porta e janela saíram com
"MEDIDO da tabela impressa — … A contagem é do PROJETISTA; nós conferimos o
número", e a nota de cada uma dizia "Contagem visual … Confirmar com quadro de
esquadrias". A prancha nem tinha quadro. A régua aceitava a palavra solta
(tabela, legenda, quadro…), e número pequeno sempre está no texto de um PDF.

📏 Alcance medido antes, de graça, nas linhas gravadas em 90 dias: 205 com
este selo em 17 projetos; a régua de hoje refeita devolve 204 (controle) e a
nova não mantém NENHUMA — 129 dizem "contagem visual", 52 só citam a tabela
como pendência, 9 dizem "quantidade estimada", 3 só têm "quadro" no nome da
peça e 11 são leitura numa prancha que fica sem as três provas.

🔑 SELO_DA_TABELA_SO_COM_LEITURA: em 0 o motor promove como sempre e conta no
log quantas sairiam; em 1 só promove quem leu.
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import engine_rules as er  # noqa: E402
import main  # noqa: E402
from engine_rules import (  # noqa: E402
    afirma_tabela_impressa,
    motivo_de_nao_ser_leitura_de_tabela as motivo,
    selo_da_tabela_impressa as promove,
)

CHAVE = "SELO_DA_TABELA_SO_COM_LEITURA"
STAGE = "motor:selo-da-tabela-sem-leitura"
_PRANCHA = ("planta-baixa.pdf", 0)

# ── Frases do formato das linhas gravadas (códigos e nomes genéricos) ───────
_CITA_SEM_LER = [
    # (observação, nome do item, motivo)
    ("Contagem visual: 2 símbolos P1. Confirmar com quadro de esquadrias.",
     "Porta P1", "contagem_visual"),
    ("Contagem visual estimada: 5 unidades. Símbolo identificado na legenda.",
     "Ponto de tomada", "contagem_visual"),
    ("3 ocorrências do código J1 identificadas na planta (contagem visual).",
     "Janela J1 — conforme especificação do quadro de esquadrias",
     "contagem_visual"),
    ("Portas contadas visualmente na planta. Ver quadro de esquadrias.",
     "Porta P2", "contagem_visual"),
    ("Contagem visual do quadro de pilares: P1, P2 e outros com seção 20x40 cm.",
     "Pilar — conforme quadro de pilares da prancha", "contagem_visual"),
    ("Tabela parcialmente visível. Código P3 identificado. Quantidade estimada "
     "— confirmar com tabela completa.", "Porta P3", "quantidade_estimada"),
    ("1 conjunto por porta. Total estimado: P1 (5un) + P2 (3un) = 8 conjuntos. "
     "Confirmar após definição do quadro de esquadrias.",
     "Conjunto de ferragens", "quantidade_estimada"),
    ("P2 (0,80×2,10) identificada na planta. Confirmar com quadro de esquadrias.",
     "Porta P2", "tabela_a_conferir"),
    ("Dimensão '1.20x1.00x1.10' identificada na planta baixa. Confirmar com "
     "quadro de esquadrias.", "Janela de alumínio", "tabela_a_conferir"),
    ("Símbolo '4.T1' identificado na circulação. Confirmar com quadro de cargas "
     "QD1-AR.", "Ponto de tomada", "tabela_a_conferir"),
    ("1 ocorrência do código PA-1 identificada na planta. Confirmar dimensões e "
     "especificação completa no quadro de esquadrias.", "Porta tipo PA-1",
     "tabela_a_conferir"),
    ("Para o lavabo. Ver legenda do projeto pra especificações individuais.",
     "Louça sanitária", "tabela_a_conferir"),
    ("Identificada na planta.",
     "Janela J2 — 1,20 × 1,00m — tipo e material a confirmar em quadro de "
     "esquadrias", "tabela_a_conferir"),
    ("Verba para quadro de distribuição residencial.",
     "Instalações elétricas", "so_o_nome"),
    ("Símbolo de quadro geral identificado na planta.",
     "Quadro geral de luz e força", "so_o_nome"),
    ("Referência 'QD1' identificada na planta.",
     "Quadro de distribuição QD1 — quadro elétrico dedicado", "so_o_nome"),
    ("Consolidado de 2 entradas com mesma família (quadro) — soma: 2.0 un.",
     "Caixa de passagem", "so_o_nome"),
    ("Identificada na planta.",
     "Porta tipo P4 — porta de abrir, conforme especificação do quadro de "
     "esquadrias", "so_o_nome"),
    # 🪤 o ponto de "1.20x2.10" não é fim de frase: o "confirmar" ainda vale
    ("Identificada na planta. Confirmar a dimensão 1.20x2.10 com quadro de "
     "esquadrias.", "Porta P5", "tabela_a_conferir"),
]

_LEU_NA_TABELA = [
    ("Quantidade conforme tabela de equipamentos da prancha.", "Item"),
    ("Lido no quadro de esquadrias.", "Porta P1"),
    ("Consta na lista de equipamentos.", "Bomba"),
    ("Quantidade confirmada pelo quadro de esquadrias (coluna QNT = 2).",
     "Janela J1"),
    ("Quadro de esquadrias indica dimensão 1,20×1,00m.", "Janela J1"),
    ("Tabela de sumidouro na prancha indica: até 6 pessoas, 1 sumidouro. "
     "Confirmar tipo de solo.", "Sumidouro"),
    ("Quadro geral de esquadrias indica 4 unidades.", "Porta P1"),
    ("Conferir a cor com o cliente — quantidade conforme tabela de esquadrias.",
     "Porta P1"),
    ("Dimensão 1.20x2.10. Conforme quadro de esquadrias.", "Porta P1"),
    ("Símbolo identificado na legenda.", "Ponto de água quente"),
    ("Especificação por definir.",
     "Ponto de TV — conforme legenda de pontos elétricos da prancha"),
]


def _cent(*valores):
    return frozenset(int(round(v * 100)) for v in valores)


def _l(q, obs, desc="Item", unidade="un"):
    return {"arquivo": _PRANCHA[0], "pagina": _PRANCHA[1], "unidade": unidade,
            "quantidade": q, "texto": obs, "descricao": desc,
            "selo": "estimado", "origem": "vision_pdf"}


def _mapa(*valores):
    return {_PRANCHA: _cent(*valores)}


# ══════════════════════════════════════════════════════════════════════════
#  O MOTIVO
# ══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("obs, desc, esperado", _CITA_SEM_LER)
def test_citar_a_tabela_nao_e_ler_a_quantidade_nela(obs, desc, esperado):
    assert motivo(obs, desc) == esperado


@pytest.mark.parametrize("obs, desc, esperado", _CITA_SEM_LER)
def test_CONTROLE_a_regua_de_hoje_aceitava_todas(obs, desc, esperado):
    """Sem isto o teste de cima passaria com frases que já não subiam."""
    assert afirma_tabela_impressa(obs) or afirma_tabela_impressa(desc)
    assert not er._RE_ADOCAO.search(obs)


@pytest.mark.parametrize("obs, desc", _LEU_NA_TABELA)
def test_quem_leu_na_tabela_continua_valendo(obs, desc):
    assert motivo(obs, desc) == ""


def test_aguenta_None_e_vazio():
    assert motivo(None, None) == "so_o_nome"
    assert motivo("", "") == "so_o_nome"


def test_o_aviso_do_motor_com_ESTIMADO_na_frente_nao_conta_como_estimada():
    """Essa linha é justamente a que a porta da tabela existe pra promover."""
    obs = (er.MARCA_LIDO_DE_TEXTO + ". Quantidade conforme tabela de "
           "equipamentos da prancha.")
    assert motivo(obs, "Item") == ""


# ══════════════════════════════════════════════════════════════════════════
#  A PORTA
# ══════════════════════════════════════════════════════════════════════════
def test_tres_leituras_de_verdade_sobem_igual_nos_dois_modos():
    linhas = [_l(76, _LEU_NA_TABELA[0][0]), _l(9, _LEU_NA_TABELA[1][0]),
              _l(8, _LEU_NA_TABELA[2][0])]
    solto = promove(linhas, _mapa(76, 9, 8))
    assert len(solto) == 3
    assert promove(linhas, _mapa(76, 9, 8), so_leitura=True) == solto


def test_o_caso_contagem_visual_com_quadro_a_confirmar_nao_sobe():
    linhas = [_l(1, _CITA_SEM_LER[0][0], "Porta P1"),
              _l(2, _CITA_SEM_LER[7][0], "Porta P2"),
              _l(3, _CITA_SEM_LER[8][0], "Janela J1"),
              _l(4, _CITA_SEM_LER[13][0], "Instalações elétricas")]
    assert promove(linhas, _mapa(1, 2, 3, 4), so_leitura=True) == []


def test_CONTROLE_sem_o_modo_novo_as_mesmas_linhas_sobem():
    linhas = [_l(1, _CITA_SEM_LER[0][0], "Porta P1"),
              _l(2, _CITA_SEM_LER[7][0], "Porta P2"),
              _l(3, _CITA_SEM_LER[8][0], "Janela J1"),
              _l(4, _CITA_SEM_LER[13][0], "Instalações elétricas")]
    assert len(promove(linhas, _mapa(1, 2, 3, 4))) == 4


def test_a_trava_das_tres_provas_conta_so_quem_leu():
    """Duas leituras de verdade mais duas citações: antes eram 4 provas; agora
    são 2, e duas não provam que a prancha tem tabela."""
    linhas = [_l(76, _LEU_NA_TABELA[0][0]), _l(9, _LEU_NA_TABELA[1][0]),
              _l(2, _CITA_SEM_LER[7][0]), _l(3, _CITA_SEM_LER[8][0])]
    assert len(promove(linhas, _mapa(76, 9, 2, 3))) == 4
    assert promove(linhas, _mapa(76, 9, 2, 3), so_leitura=True) == []


def test_tres_leituras_e_duas_citacoes_so_as_tres_sobem():
    linhas = [_l(76, _LEU_NA_TABELA[0][0]), _l(2, _CITA_SEM_LER[7][0]),
              _l(9, _LEU_NA_TABELA[1][0]), _l(3, _CITA_SEM_LER[0][0]),
              _l(8, _LEU_NA_TABELA[2][0])]
    achados = promove(linhas, _mapa(76, 2, 9, 3, 8), so_leitura=True)
    assert [a["indice"] for a in achados] == [0, 2, 4]
    assert all("outras 2 leituras" in a["motivo"] for a in achados)


def test_o_modo_novo_nunca_promove_o_que_o_de_hoje_nao_promove():
    todas = [o for o, _d, _m in _CITA_SEM_LER] + [o for o, _d in _LEU_NA_TABELA]
    linhas = [_l(i + 1, o) for i, o in enumerate(todas)]
    mapa = _mapa(*range(1, len(todas) + 1))
    solto = {a["indice"] for a in promove(linhas, mapa)}
    estrito = {a["indice"] for a in promove(linhas, mapa, so_leitura=True)}
    assert estrito and estrito < solto


# ══════════════════════════════════════════════════════════════════════════
#  A CHAVE
# ══════════════════════════════════════════════════════════════════════════
def _prepara(monkeypatch, valor):
    logs = []
    monkeypatch.setattr(main, "_chave_do_job",
                        lambda j, n, p="0": valor if n == CHAVE else "x")
    monkeypatch.setattr(main, "_log_error", lambda *a, **k: logs.append((a, k)))
    return logs


def _cenario():
    linhas = [_l(76, _LEU_NA_TABELA[0][0], "Bomba"),
              _l(2, _CITA_SEM_LER[7][0], "Porta P2"),
              _l(9, _LEU_NA_TABELA[1][0], "Porta P1"),
              _l(3, _CITA_SEM_LER[0][0], "Porta P3"),
              _l(8, _LEU_NA_TABELA[2][0], "Filtro")]
    mapa = _mapa(76, 2, 9, 3, 8)
    return linhas, mapa, promove(linhas, mapa)


def test_com_a_chave_em_0_nada_muda_e_o_alcance_e_contado(monkeypatch):
    logs = _prepara(monkeypatch, "0")
    linhas, mapa, promovidos = _cenario()
    assert len(promovidos) == 5
    assert main._so_selo_de_tabela_com_leitura("j", linhas, mapa, promovidos) == promovidos
    assert len(logs) == 1
    (stage, msg, job), extra = logs[0]
    assert stage == STAGE and job == "j" and extra == {"severity": "info"}
    assert "promovidas=5 sem_leitura=2 tirou=0" in msg
    assert "contagem_visual=1" in msg and "tabela_a_conferir=1" in msg
    assert "Porta P2" in msg and "Porta P3" in msg


def test_com_a_chave_em_1_so_quem_leu_fica(monkeypatch):
    logs = _prepara(monkeypatch, "1")
    linhas, mapa, promovidos = _cenario()
    ficou = main._so_selo_de_tabela_com_leitura("j", linhas, mapa, promovidos)
    assert [p["indice"] for p in ficou] == [0, 2, 4]
    assert all("outras 2 leituras" in p["motivo"] for p in ficou)
    assert "sem_leitura=2 tirou=1" in logs[0][0][1]


def test_a_linha_que_cai_pela_trava_entra_no_log_com_o_motivo_dela(monkeypatch):
    logs = _prepara(monkeypatch, "1")
    linhas = [_l(76, _LEU_NA_TABELA[0][0]), _l(9, _LEU_NA_TABELA[1][0]),
              _l(2, _CITA_SEM_LER[7][0]), _l(3, _CITA_SEM_LER[8][0])]
    mapa = _mapa(76, 9, 2, 3)
    assert main._so_selo_de_tabela_com_leitura(
        "j", linhas, mapa, promove(linhas, mapa)) == []
    msg = logs[0][0][1]
    assert "sem_leitura=4" in msg
    assert "menos_de_3_na_prancha=2" in msg and "tabela_a_conferir=2" in msg


def test_sem_nada_pra_tirar_nao_registra(monkeypatch):
    logs = _prepara(monkeypatch, "1")
    linhas = [_l(76, _LEU_NA_TABELA[0][0]), _l(9, _LEU_NA_TABELA[1][0]),
              _l(8, _LEU_NA_TABELA[2][0])]
    promovidos = promove(linhas, _mapa(76, 9, 8))
    assert main._so_selo_de_tabela_com_leitura(
        "j", linhas, _mapa(76, 9, 8), promovidos) == promovidos
    assert logs == []


def test_falha_la_dentro_nao_derruba_o_job_e_fica_registrada(monkeypatch):
    logs = _prepara(monkeypatch, "1")
    linhas, mapa, promovidos = _cenario()

    def _quebra(*a, **k):
        raise RuntimeError("quebrou de propósito")

    monkeypatch.setattr(er, "selo_da_tabela_impressa", _quebra)
    assert main._so_selo_de_tabela_com_leitura("j", linhas, mapa, promovidos) == promovidos
    assert len(logs) == 1 and logs[0][0][0] == STAGE
    assert "FALHOU: quebrou de propósito" in logs[0][0][1]


def test_chave_avaliavel_etapa_de_diagnostico_e_nasce_desligada():
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert STAGE in main._STAGES_DIAGNOSTICO
    assert main._chave_do_job("job-sem-avaliacao", CHAVE) == "0"


def test_o_motor_chama_o_filtro_entre_a_regua_e_a_gravacao_do_selo():
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        src = f.read()
    regua = "                _prom_tab = _chave_tabela(_linhas_tab, _nums_tab)\n"
    filtro = ("                _prom_tab = _so_selo_de_tabela_com_leitura(\n"
              "                    job_id, _linhas_tab, _nums_tab, _prom_tab)\n")
    grava = "                for _pt in _prom_tab:\n"
    assert src.count(regua) == 1 and src.count(filtro) == 1 and src.count(grava) == 1
    assert src.index(regua) < src.index(filtro) < src.index(grava)
