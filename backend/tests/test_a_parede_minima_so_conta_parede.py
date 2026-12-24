# -*- coding: utf-8 -*-
"""O aviso de PAREDE INCOMPLETA não compara com o mínimo a metragem de uma linha
que não é parede.

🩸 24/12/2026 (job 9c73b0c3 — planta de pavimento tipo em PDF). O topo do
projeto dizia "PAREDE INCOMPLETA: a leitura achou 48,0 m de parede". Os 48 m
eram a linha de GUARDA-CORPO, a única em metro de Fechamentos Verticais; as
paredes estavam em m², em branco. A marca "trate este número como piso" foi
carimbada no guarda-corpo e nas duas alvenarias.

📏 90 dias: 35 projetos de cliente com o alarme; em 23 a metragem veio SÓ de
linha que não é parede do prédio (platibanda, muro, guarda-corpo, gradil,
mureta, cobogó, escada, brise, pingadeira, verga, baldrame, pilar…).

🛑 PAREDE_MINIMO_SO_CONTA_PAREDE nasce em 0: só registra
(`motor:parede-minimo-so-parede`, com `calaria=`). Com 1, e só quando o alarme
de hoje dispararia, a conta usa as fontes de PAREDE; sem nenhuma, cala.
Nunca cria alarme.

Os testes rodam o BLOCO REAL do motor — de `_paredes_ml = [` até o fim do
alarme —, não uma cópia da regra.
"""
import io
import os
import sys
import textwrap
from types import SimpleNamespace as _It

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)

import engine_rules as er  # noqa: E402
import main  # noqa: E402
from models import Confidence  # noqa: E402

CHAVE = "PAREDE_MINIMO_SO_CONTA_PAREDE"
ETAPA = "motor:parede-minimo-so-parede"
ALARME = "motor:parede-abaixo-do-minimo"
_FONTE = io.open(os.path.join(_BACKEND, "main.py"), encoding="utf-8").read().replace("\r\n", "\n")
FV = "Fechamentos Verticais"


def _it(unit, qtd, desc, obs="", disc=FV, conf="estimado"):
    return _It(discipline=disc, unit=unit, quantity=qtd, description=desc,
               observations=obs, confidence=conf)


def _bloco():
    i = _FONTE.index("_paredes_ml = [")
    i = _FONTE.rindex("\n", 0, i) + 1
    j = _FONTE.index('        except Exception as _epm:\n            print(f"[parede-minimo]', i)
    return textwrap.dedent(_FONTE[i:j])


def _roda(monkeypatch, itens, area, liga, bloco=None, valor=None):
    if valor is not None:
        monkeypatch.setenv(CHAVE, valor)
    elif liga:
        monkeypatch.setenv(CHAVE, "1")
    else:
        monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.delenv("PAREDE_MINIMO_LE_LINHA_M2", raising=False)
    logs = []
    projeto = _It(warnings=[])
    ns = {"all_items": itens, "_area_ref": area, "job_id": "teste", "os": os,
          "_compr_obs": er.comprimento_de_parede_na_observacao,
          "_par_min": er.parede_abaixo_do_minimo,
          "_e_escala_p": er.item_e_de_escala, "_CfP": Confidence,
          "_observacao_que_cabe": main._observacao_que_cabe,
          "_MARCA_MENOS_PAREDE": er.MARCA_MENOS_PAREDE,
          "project_data": projeto,
          "_log_error": lambda etapa, msg, job, severity=None: logs.append((etapa, msg))}
    exec(compile(bloco or _bloco(), "<parede-so-parede>", "exec"), ns)
    return ns["_impossivel"], logs, projeto.warnings


def _so(logs):
    return [m for e, m in logs if e == ETAPA]


# ───────────────────── quem não é parede ─────────────────────

@pytest.mark.parametrize("desc", [
    "Guarda-corpo em alvenaria H=1,10 m — sacadas e áreas externas",
    "Guardacorpo em alvenaria H: 110 cm",
    "Guarda corpo metálico",
    "Platibanda em alvenaria — altura 0,98 m",
    "Muro de divisa em alvenaria estrutural",
    "Muros de divisa",
    "Muro de arrimo — estrutura de contenção",
    "Mureta H: 10 cm — contenção de laje",
    "Gradil metálico H=1,80 m — muro de divisa",
    "Fechamento em gradil metálico h=1,53 m",
    "Parapeito em alvenaria de bloco cerâmico",
    "Cobogó em concreto 40×40 cm — H=1,20 m",
    "Escada de concreto armado — degraus, espelho e patamares",
    "Brise sobre viga ressaltada",
    "Pingadeira em concreto pré-moldado",
    "Verga e contraverga de concreto armado",
    "Embasamento/baldrame aparente com revestimento",
    "Execução de pilares em concreto armado",
    "Viga de concreto armado — respaldo da alvenaria",
    "Terça metálica nova — Perfil U",
    "Fornecimento e montagem de estrutura metálica",
    "Shaft / duto vertical de fachada",
    "Base em alvenaria com 10 cm de altura",
    "Construção de alvenaria baixa (meia parede)",
    "Parede baixa nova a construir",
])
def test_linha_que_nao_e_parede(desc):
    assert er.linha_em_metro_nao_e_parede(desc)


@pytest.mark.parametrize("desc", [
    "Alvenaria de vedação — bloco/tijolo, e=14 cm",
    "Paredes — alvenaria ou fechamento vertical",
    "Divisória em drywall — fornecimento e instalação",
    "Fechamento em chapa — fornecimento e instalação",
    "Fechamento acústico",
    "Parede nova a construir — alvenaria",
    "Alvenaria de meia vez — tijolo cerâmico",
    "Alvenaria de vedação sob viga",
    # o que vem PRIMEIRO manda: é parede, e cita o outro elemento depois
    "Alvenaria de vedação junto à escada",
    "Parede de alvenaria — edificações internas ao muro",
    "Divisória em drywall até a platibanda",
    # na dúvida é parede (o guarda continua como hoje)
    "Parede de sustentação de vidro (claraboia)",
    "Divisão entre área existente e área ampliada",
    # a palavra tem de estar inteira
    "Vergalhão CA-50",
    "Murada de pedra",
    "", None,
])
def test_CONTROLE_o_que_continua_contando_como_parede(desc):
    assert not er.linha_em_metro_nao_e_parede(desc)


# ───────────────────── o caso que motivou ─────────────────────

def _pavimento_tipo():
    return [
        _it("m²", 0, "Alvenaria de vedação em bloco cerâmico vazado 14×19×29 cm",
            "Calculado a partir de paredes medidas no desenho × pé-direito estimado."),
        _it("m²", 0, "Alvenaria de vedação em bloco cerâmico vazado 9×19×29 cm"),
        _it("ml", 48.0, "Guarda-corpo em alvenaria H=1,10 m — sacadas e áreas externas",
            "Comprimento estimado somando perímetros de sacadas visíveis."),
    ]


def test_DESLIGADA_o_alarme_sai_como_hoje_e_o_log_diz_que_calaria(monkeypatch):
    itens = _pavimento_tipo()
    imp, logs, avisos = _roda(monkeypatch, itens, 540.0, liga=False)
    assert imp, "com a chave em 0 nada pode mudar"
    assert len(avisos) == 1 and "a leitura achou 48.0 m de parede" in avisos[0]
    assert [e for e, _ in logs if e == ALARME], "o alarme de hoje sumiu"
    assert er.MARCA_MENOS_PAREDE in itens[2].observations
    so = _so(logs)
    assert len(so) == 1
    assert "hoje=48.00 m so_parede=0.00 m" in so[0]
    assert "calaria=1 liga=0" in so[0]
    assert "Guarda-corpo em alvenaria H=1,10 m" in so[0] and "=48.00" in so[0]


def test_LIGADA_o_guarda_corpo_nao_vira_parede_incompleta(monkeypatch):
    itens = _pavimento_tipo()
    obs_antes = [i.observations for i in itens]
    imp, logs, avisos = _roda(monkeypatch, itens, 540.0, liga=True)
    assert not imp
    assert avisos == [], "o aviso PAREDE INCOMPLETA saiu sem nenhuma parede na conta"
    assert not [e for e, _ in logs if e == ALARME]
    assert [i.observations for i in itens] == obs_antes, "a marca 'trate como piso' foi carimbada"
    so = _so(logs)
    assert len(so) == 1 and "calaria=1 liga=1" in so[0]


@pytest.mark.parametrize("valor", ["0", "", "true", "sim", "2"])
def test_CONTROLE_so_o_valor_1_liga(monkeypatch, valor):
    imp, logs, avisos = _roda(monkeypatch, _pavimento_tipo(), 540.0, liga=False, valor=valor)
    assert imp and len(avisos) == 1
    assert "liga=0" in _so(logs)[0]


# ───────────────────── parede junto com o que não é ─────────────────────

def _muro_e_parede():
    return [
        _it("ml", 300.0, "Muro de fechamento perimetral — alvenaria"),
        _it("ml", 20.0, "Parede de alvenaria — edificações internas"),
    ]


def test_DESLIGADA_o_alarme_fala_do_muro(monkeypatch):
    imp, logs, avisos = _roda(monkeypatch, _muro_e_parede(), 10000.0, liga=False)
    assert imp and "a leitura achou 300.0 m de parede" in avisos[0]
    assert "hoje=300.00 m so_parede=20.00 m" in _so(logs)[0]
    assert "calaria=0 liga=0" in _so(logs)[0]


def test_LIGADA_o_alarme_continua_e_fala_da_parede(monkeypatch):
    """Parede curta de verdade: o alarme NÃO cala — só para de citar o muro."""
    imp, logs, avisos = _roda(monkeypatch, _muro_e_parede(), 10000.0, liga=True)
    assert imp
    assert "a leitura achou 20.0 m de parede" in avisos[0]
    assert "parede=20.00 m" in [m for e, m in logs if e == ALARME][0]
    assert "calaria=0 liga=1" in _so(logs)[0]


@pytest.mark.parametrize("liga", [False, True])
def test_NUNCA_CRIA_alarme(monkeypatch, liga):
    """Hoje o muro de 1.000 m cobre o mínimo e o alarme não sai. A chave não
    pode passar a acusar a parede de 20 m: ela só age quando hoje já acusaria."""
    itens = [_it("ml", 1000.0, "Muro de fechamento perimetral — alvenaria"),
             _it("ml", 20.0, "Parede de alvenaria — edificações internas")]
    imp, logs, avisos = _roda(monkeypatch, itens, 10000.0, liga=liga)
    assert not imp and avisos == [] and logs == []


@pytest.mark.parametrize("liga", [False, True])
def test_CONTROLE_alarme_verdadeiro_so_de_parede_nao_muda(monkeypatch, liga):
    itens = [_it("ml", 17.18, "Alvenaria de vedação",
                 "comprimento total do layer PAREDES = 17,18 m (confirmado)")]
    imp, logs, avisos = _roda(monkeypatch, itens, 46.79, liga=liga)
    assert imp and "a leitura achou 17.2 m de parede" in avisos[0]
    assert _so(logs) == [], "sem linha fora da conta não há o que registrar"


@pytest.mark.parametrize("liga", [False, True])
def test_CONTROLE_sem_alarme_nao_ha_registro(monkeypatch, liga):
    itens = [_it("ml", 400.0, "Alvenaria de vedação"),
             _it("ml", 30.0, "Platibanda em alvenaria")]
    imp, logs, avisos = _roda(monkeypatch, itens, 500.0, liga=liga)
    assert not imp and logs == [] and avisos == []


# ───────────────────── as outras duas fontes ─────────────────────

def test_a_frase_da_observacao_de_linha_que_nao_e_parede(monkeypatch):
    """A segunda fonte do guarda é a frase "comprimento total do layer X = N m"
    na observação — e ela também aparece em linha de muro."""
    def itens():
        return [_it("m²", 60.0, "Muro de divisa em alvenaria",
                    "comprimento total do layer MURO = 30,00 m (confirmado) × 2,00 m")]
    imp, logs, _ = _roda(monkeypatch, itens(), 500.0, liga=False)
    assert imp and "hoje=30.00 m so_parede=0.00 m" in _so(logs)[0]
    imp, logs, avisos = _roda(monkeypatch, itens(), 500.0, liga=True)
    assert not imp and avisos == []


def test_a_soma_por_layer_so_das_paredes(monkeypatch):
    """Terceira fonte: a soma de layers diferentes. Com a chave, a soma que vale
    é a das linhas de parede (30 + 25 = 55 m), não a que junta o muro (115 m)."""
    def itens():
        return [
            _it("ml", 30.0, "Parede de alvenaria — tipo A", "comprimento do layer 'PAR-A' = 30 m"),
            _it("ml", 25.0, "Parede de alvenaria — tipo B", "comprimento do layer 'PAR-B' = 25 m"),
            _it("ml", 60.0, "Muro de divisa", "comprimento do layer 'MURO' = 60 m"),
        ]
    imp, logs, avisos = _roda(monkeypatch, itens(), 10000.0, liga=False)
    assert imp and "a leitura achou 115.0 m de parede" in avisos[0]
    assert "hoje=115.00 m so_parede=55.00 m" in _so(logs)[0]
    imp, logs, avisos = _roda(monkeypatch, itens(), 10000.0, liga=True)
    assert imp and "a leitura achou 55.0 m de parede" in avisos[0]


def test_escada_e_guarda_corpo_somados_por_layer(monkeypatch):
    """O caso de 12/11: 22,72 m de escada + 9,31 m de guarda-corpo viravam
    32,03 m de "parede"."""
    def itens():
        return [
            _it("ml", 22.72, "Escada de concreto armado — degraus e patamares",
                "comprimento do layer S-STRS = 22.72 m"),
            _it("ml", 9.31, "Guarda-corpo de escada — estrutura e montantes",
                "comprimento do layer S-STRS-MBND = 9.31 m"),
        ]
    imp, logs, avisos = _roda(monkeypatch, itens(), 1348.44, liga=False)
    assert imp and "a leitura achou 32.0 m de parede" in avisos[0]
    assert "calaria=1" in _so(logs)[0]
    imp, logs, avisos = _roda(monkeypatch, itens(), 1348.44, liga=True)
    assert not imp and avisos == []


def test_a_frase_da_observacao_da_PAREDE_continua_valendo(monkeypatch):
    """A parede em m² declara 17,18 m na observação e há um muro em metro: com
    a chave, o alarme (verdadeiro) continua, com a metragem da parede."""
    def itens():
        return [_it("m²", 44.67, "Alvenaria de vedação",
                    "comprimento total do layer PAREDES = 17,18 m (confirmado) × 2,60 m"),
                _it("ml", 10.0, "Muro de divisa em alvenaria")]
    imp, logs, _ = _roda(monkeypatch, itens(), 46.79, liga=False)
    assert imp and "hoje=17.18 m so_parede=17.18 m" in _so(logs)[0]
    assert "calaria=0" in _so(logs)[0]
    imp, logs, avisos = _roda(monkeypatch, itens(), 46.79, liga=True)
    assert imp and "a leitura achou 17.2 m de parede" in avisos[0]


def test_outra_disciplina_nao_entra_na_conta(monkeypatch):
    """Guarda-corpo de serralheria e parede de outra disciplina não são fonte
    do guarda hoje — e não passam a ser, nem na lista de fora nem na de parede."""
    itens = _pavimento_tipo() + [
        _it("ml", 80.0, "Guarda-corpo metálico da escada", disc="Serralheria"),
        _it("ml", 500.0, "Parede de gesso acartonado", disc="Forros"),
    ]
    imp, logs, _ = _roda(monkeypatch, itens, 540.0, liga=False)
    assert imp
    assert "=80.00" not in _so(logs)[0] and "so_parede=0.00 m" in _so(logs)[0]
    imp, logs, avisos = _roda(monkeypatch, itens, 540.0, liga=True)
    assert not imp and avisos == []


def test_o_registro_lista_no_maximo_doze(monkeypatch):
    itens = [_it("ml", 1.0 + n, "Mureta de concreto H=1,10 m — trecho %02d" % n) for n in range(20)]
    _, logs, _ = _roda(monkeypatch, itens, 10000.0, liga=False)
    assert _so(logs)[0].count("Mureta de concreto") == 12


# ───────────────────── registro ─────────────────────

def test_a_etapa_e_de_diagnostico_e_a_chave_nasce_em_zero():
    assert ETAPA in main._STAGES_DIAGNOSTICO
    assert 'os.environ.get("%s", "0") == "1"' % CHAVE in _FONTE


def test_o_trecho_antigo_dos_outros_testes_continua_sem_o_registro_novo():
    """Os testes de 13/11 rodam o trecho até `if _impossivel:` e contam os logs:
    o registro novo fica DEPOIS desse ponto."""
    i = _FONTE.index("_paredes_ml = [")
    j = _FONTE.index("            if _impossivel:\n                _maior = max(_paredes_ml)", i)
    assert '_log_error("%s"' % ETAPA not in _FONTE[i:j]
    assert _FONTE.count('_log_error("%s"' % ETAPA) == 2
