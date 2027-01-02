# -*- coding: utf-8 -*-
"""O arquivo traz bem mais do que o projeto.

🩸 01/01/2027 (job aa8a6127) — o cliente informou 109 m² e enviou um DWG em que
as pranchas mostram 4 % do comprimento desenhado. A planilha somou o arquivo
inteiro (~4.900 m² de parede) e nada dizia isso a ele: o aviso "Parte do
desenho está FORA das pranchas" cala de 90 % pra cima de propósito.

Duas provas, as duas exigidas:
  (1) ≥ 90 % do comprimento fora das janelas das pranchas (≥ 50 m fora E dentro);
  (2) a parede da planilha ≥ 10× a área que o cliente informou.

Chave AVISA_ARQUIVO_MAIOR_QUE_O_PROJETO, nasce em 0: só o registro
`motor:arquivo-maior-que-o-projeto` (que conta também o caso "só pela parede").
"""
import os
import sys
import types

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import engine_rules as er  # noqa: E402
import main  # noqa: E402

CHAVE = "AVISA_ARQUIVO_MAIOR_QUE_O_PROJETO"
ETAPA = "motor:arquivo-maior-que-o-projeto"


def _fonte(nome):
    with open(os.path.join(os.path.dirname(_AQUI), nome), encoding="utf-8") as f:
        return f.read()


def _linha(desc, un, qtd):
    return types.SimpleNamespace(description=desc, unit=un, quantity=qtd)


def _arq(fora, total, nome="planta.dxf"):
    return {"nome": nome, "fora_das_pranchas": {"m": fora, "total_m": total}}


# os números do caso, como o registro de produção os deu
CASO = dict(area=109.22, parede=4944.0, fora=41577.1, total=43272.0)
PLANILHA = [
    _linha("Divisória em gesso acartonado (drywall)", "m²", 2226.9),
    _linha("Parede de alvenaria de vedação — bloco cerâmico", "m²", 2717.1),
    _linha("Pintura látex em paredes", "m²", 3007.0),
    _linha("Porta de madeira 90 cm", "un", 74),
]


# ───────────────────── a parede da planilha ─────────────────────

def test_soma_so_as_linhas_de_parede_em_m2_com_numero():
    assert er.parede_em_m2_da_planilha(PLANILHA) == pytest.approx(4944.0)


@pytest.mark.parametrize("desc", [
    "Pintura látex em paredes", "Chapisco em paredes", "Emboço de paredes internas",
    "Revestimento cerâmico de parede", "Massa corrida em paredes",
    "Demolição de alvenaria", "Forro de gesso", "Piso vinílico",
    "Impermeabilização de parede",
])
def test_acabamento_demolicao_e_outra_superficie_nao_sao_parede(desc):
    assert er.parede_em_m2_da_planilha([_linha(desc, "m²", 500.0)]) == 0.0


@pytest.mark.parametrize("un,qtd,esperado", [
    ("m²", 120.0, 120.0), ("m2", 120.0, 120.0), (" M² ", 120.0, 120.0),
    ("m", 120.0, 0.0), ("ml", 120.0, 0.0), ("un", 120.0, 0.0), ("m³", 120.0, 0.0),
    ("", 120.0, 0.0), (None, 120.0, 0.0),
    ("m²", 0, 0.0), ("m²", None, 0.0), ("m²", -5, 0.0), ("m²", "abc", 0.0),
    ("m²", float("nan"), 0.0), ("m²", float("inf"), 0.0), ("m²", "12.5", 12.5),
])
def test_so_entra_m2_com_numero_de_verdade(un, qtd, esperado):
    assert er.parede_em_m2_da_planilha([_linha("Alvenaria de vedação", un, qtd)]) == esperado


def test_aceita_linha_em_dicionario_e_lista_vazia():
    assert er.parede_em_m2_da_planilha(
        [{"description": "Alvenaria de vedação", "unit": "m²", "quantity": 40}]) == 40.0
    assert er.parede_em_m2_da_planilha([]) == 0.0
    assert er.parede_em_m2_da_planilha(None) == 0.0


# ───────────────────── as duas provas ─────────────────────

def test_O_CASO_as_duas_provas_juntas_avisam():
    v = er.arquivo_maior_que_o_projeto(CASO["area"], CASO["parede"],
                                       [_arq(CASO["fora"], CASO["total"])])
    assert v["avisa"] and v["pela_parede"] and v["pelas_pranchas"]
    assert v["razao"] == pytest.approx(45.27, abs=0.01)
    assert v["fracao"] == pytest.approx(0.9608, abs=0.0001)
    assert (v["fora_m"], v["total_m"]) == (CASO["fora"], CASO["total"])


@pytest.mark.parametrize("area,parede,fora,total,pela_parede,pelas_pranchas", [
    (110, 3906, 9910, 10669, True, True),      # o outro projeto do mesmo cliente
    (528, 3180, 23567, 25831, False, True),    # 6× a área: só as pranchas
    (50, 1837, 3400, 5000, True, False),       # 68 % fora: só a parede
    (120, 250, 300, 3000, False, False),       # projeto comum
])
def test_cada_prova_sozinha_nao_avisa(area, parede, fora, total, pela_parede, pelas_pranchas):
    v = er.arquivo_maior_que_o_projeto(area, parede, [_arq(fora, total)])
    assert (v["pela_parede"], v["pelas_pranchas"]) == (pela_parede, pelas_pranchas)
    assert v["avisa"] is (pela_parede and pelas_pranchas)
    assert bool(er.aviso_arquivo_maior_que_o_projeto(v)) is v["avisa"]


@pytest.mark.parametrize("razao,esperado", [(9.99, False), (10.0, True), (10.01, True), (2.1, False)])
def test_FRONTEIRA_da_parede_e_10_vezes_a_area(razao, esperado):
    v = er.arquivo_maior_que_o_projeto(100.0, 100.0 * razao, [_arq(9600, 10000)])
    assert v["pela_parede"] is esperado and v["avisa"] is esperado


@pytest.mark.parametrize("fora,total,esperado", [
    (8999, 10000, False), (9000, 10000, True), (9001, 10000, True), (5000, 10000, False),
    (9951, 10000, False),      # só 49 m dentro: as janelas não mostram desenho
    (9950, 10000, True),       # 50 m dentro
    (49, 50, False),           # 49 m fora: ruído
    (0, 10000, False), (10000, 10000, False), (100, 0, False),
])
def test_FRONTEIRA_das_pranchas_e_90_por_cento_com_50_m_de_cada_lado(fora, total, esperado):
    v = er.arquivo_maior_que_o_projeto(100.0, 5000.0, [_arq(fora, total)])
    assert v["pelas_pranchas"] is esperado and v["avisa"] is esperado


@pytest.mark.parametrize("area,parede", [
    (None, 5000), (0, 5000), (-3, 5000), ("", 5000), ("abc", 5000), (float("nan"), 5000),
    (float("inf"), 5000), (100, 0), (100, None), (100, -1), (100, float("nan")),
    (100, float("inf")),
])
def test_sem_area_informada_ou_sem_parede_nao_ha_o_que_comparar(area, parede):
    assert er.arquivo_maior_que_o_projeto(area, parede, [_arq(9600, 10000)]) is None


@pytest.mark.parametrize("arqs", [
    None, [], [None], ["x"], [{}], [{"fora_das_pranchas": None}], [{"fora_das_pranchas": "x"}],
    [{"fora_das_pranchas": {}}], [{"fora_das_pranchas": {"m": "abc", "total_m": 10}}],
    [{"fora_das_pranchas": {"m": float("nan"), "total_m": 10000}}],
    [{"fora_das_pranchas": {"m": 9600}}],
])
def test_arquivo_sem_leitura_das_pranchas_nao_prova_nada(arqs):
    v = er.arquivo_maior_que_o_projeto(100.0, 5000.0, arqs)
    assert v["pela_parede"] and not v["pelas_pranchas"] and not v["avisa"]
    assert v["fracao"] is None and v["fora_m"] is None and v["total_m"] is None


def test_com_varios_arquivos_vale_o_que_tem_mais_metro_fora():
    v = er.arquivo_maior_que_o_projeto(100.0, 5000.0, [
        _arq(950, 1000, "a.dxf"), _arq(19000, 20000, "b.dxf"), _arq(40000, 90000, "c.dxf")])
    assert (v["fora_m"], v["total_m"]) == (19000, 20000)      # c.dxf tem 44 %: não prova
    assert v["fracao"] == pytest.approx(0.95)


# ───────────────────── o aviso ─────────────────────

def test_O_AVISO_diz_os_numeros_do_caso():
    v = er.arquivo_maior_que_o_projeto(CASO["area"], CASO["parede"],
                                       [_arq(CASO["fora"], CASO["total"])])
    t = er.aviso_arquivo_maior_que_o_projeto(v)
    assert t.startswith("⚠ Este arquivo parece trazer bem mais do que o seu projeto.")
    assert "Você informou 109 m² de área" in t
    assert "as paredes desta planilha somam 4.944 m² (45 vezes a área)" in t
    assert "As pranchas do arquivo mostram só 4 % do que está desenhado" in t
    assert t.endswith("envie um DWG ou DXF que tenha só a área dele.")
    assert "%" in t and "%%" not in t and "None" not in t


@pytest.mark.parametrize("fora,total,trecho", [
    (9000, 10000, "mostram só 10 % do que"), (9890, 10000, "mostram só 1 % do que"),
    (9949, 10000, "mostram menos de 1 % do que"),
    (99940, 100000, "mostram menos de 1 % do que"),
])
def test_o_aviso_diz_quanto_as_pranchas_mostram(fora, total, trecho):
    v = er.arquivo_maior_que_o_projeto(100.0, 5000.0, [_arq(fora, total)])
    assert v["avisa"] and trecho in er.aviso_arquivo_maior_que_o_projeto(v)


@pytest.mark.parametrize("v", [None, {}, "x", {"avisa": False}, {"avisa": 0, "fracao": 0.95}])
def test_sem_as_duas_provas_nao_ha_aviso(v):
    assert er.aviso_arquivo_maior_que_o_projeto(v) == ""


# ───────────────────── a fronteira com o aviso vizinho ─────────────────────

def test_a_fronteira_e_a_do_aviso_de_fora_das_pranchas():
    """O aviso vizinho vale de 20 % até 90 %; este, de 90 % pra cima. Se a
    fronteira de lá mudar, esta muda junto — senão um trecho fica com os dois
    avisos, ou sem nenhum."""
    assert er.ARQUIVO_MAIOR_FRACAO_FORA == main._FORA_PRANCHA_FAIXA[1]
    assert er.ARQUIVO_MAIOR_MIN_M == main._FORA_PRANCHA_MIN


@pytest.mark.parametrize("fora,total,vizinho,este", [
    (5000, 10000, True, False), (8999, 10000, True, False),
    (9000, 10000, False, True), (9600, 10000, False, True),
])
def test_os_dois_avisos_nunca_saem_pro_mesmo_trecho(fora, total, vizinho, este):
    arqs = [{"nome": "planta.dxf",
             "fora_das_pranchas": {"m": fora, "total_m": total, "m2": 0, "total_m2": 0}}]
    linhas = main._linhas_fora_das_pranchas(arqs)
    assert any("FORA das pranchas" in l for l in linhas) is vizinho
    assert er.arquivo_maior_que_o_projeto(100.0, 5000.0, arqs)["avisa"] is este


# ───────────────────── a chave e o registro ─────────────────────

def _rodar(monkeypatch, area=CASO["area"], itens=PLANILHA, arqs=None, job="ele01", avisos=None):
    logs = []
    monkeypatch.setattr(main, "_log_error",
                        lambda etapa, msg, job_id=None, severity="error": logs.append(
                            (etapa, msg, job_id, severity)))
    pd = types.SimpleNamespace(warnings=avisos)
    main._avisar_arquivo_maior_que_o_projeto(
        job, pd, area, itens, [_arq(CASO["fora"], CASO["total"])] if arqs is None else arqs)
    return pd, logs


def test_NASCE_DESLIGADA_so_registra(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    pd, logs = _rodar(monkeypatch, avisos=["aviso de antes"])
    assert pd.warnings == ["aviso de antes"], "com a chave em 0 o aviso não pode entrar"
    assert logs == [(ETAPA, "liga=0 avisa=1 area=109.2 parede_m2=4944.0 razao=45.3 pranchas=1 "
                            "fracao=0.961 fora_m=41577 total_m=43272", "ele01", "info")]


@pytest.mark.parametrize("valor", ["0", "", "true", "sim", "2"])
def test_CONTROLE_so_o_valor_1_liga(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    pd, logs = _rodar(monkeypatch)
    assert not pd.warnings and logs[0][1].startswith("liga=0 avisa=1 ")


def test_LIGADA_o_aviso_entra_depois_dos_que_ja_estavam(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    pd, logs = _rodar(monkeypatch, avisos=["aviso de antes"])
    assert len(pd.warnings) == 2 and pd.warnings[0] == "aviso de antes"
    assert pd.warnings[1].startswith("⚠ Este arquivo parece trazer bem mais do que o seu projeto.")
    assert logs[0][1].startswith("liga=1 avisa=1 ")
    pd2, _ = _rodar(monkeypatch, avisos=None)
    assert len(pd2.warnings) == 1


def test_LIGADA_so_pela_parede_registra_e_nao_avisa(monkeypatch):
    """O alcance da regra mais larga fica no registro; o cliente não é avisado."""
    monkeypatch.setenv(CHAVE, "1")
    pd, logs = _rodar(monkeypatch, arqs=[_arq(3400, 5000)])
    assert not pd.warnings
    assert logs == [(ETAPA, "liga=1 avisa=0 area=109.2 parede_m2=4944.0 razao=45.3 pranchas=0 "
                            "fracao=- fora_m=- total_m=-", "ele01", "info")]
    pd, logs = _rodar(monkeypatch, arqs=[])          # projeto só de PDF
    assert not pd.warnings and " pranchas=0 " in logs[0][1]


@pytest.mark.parametrize("area,itens", [
    (None, PLANILHA), (0, PLANILHA), (109.22, []), (109.22, None),
    (109.22, [_linha("Alvenaria de vedação", "m²", 300.0)]),       # 2,7× a área
    (2000.0, PLANILHA),                                            # 2,5× a área
])
def test_projeto_comum_nao_deixa_nem_registro(monkeypatch, area, itens):
    monkeypatch.setenv(CHAVE, "1")
    pd, logs = _rodar(monkeypatch, area=area, itens=itens)
    assert not pd.warnings and logs == []


def test_na_avaliacao_a_chave_pedida_manda(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "ev000001", {CHAVE: "1"})
    pd, logs = _rodar(monkeypatch, job="ev000001")
    assert len(pd.warnings or []) == 1 and logs[0][1].startswith("liga=1 avisa=1 ")
    pd, logs = _rodar(monkeypatch, job="ele01")      # CONTROLE: projeto de cliente segue em 0
    assert not pd.warnings and logs[0][1].startswith("liga=0 ")


def test_NUNCA_LEVANTA_e_a_falha_fica_registrada(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    logs = []
    monkeypatch.setattr(main, "_log_error",
                        lambda etapa, msg, job_id=None, severity="error": logs.append(
                            (etapa, msg, severity)))

    class _Quebra:
        @property
        def warnings(self):
            raise RuntimeError("quebrou")

    main._avisar_arquivo_maior_que_o_projeto(
        "ele01", _Quebra(), CASO["area"], PLANILHA, [_arq(CASO["fora"], CASO["total"])])
    assert logs == [(ETAPA, "FALHOU: quebrou", "warning")]

    def _log_quebrado(*a, **k):
        raise OSError("sem rede")
    monkeypatch.setattr(main, "_log_error", _log_quebrado)
    main._avisar_arquivo_maior_que_o_projeto(
        "ele01", types.SimpleNamespace(warnings=None), CASO["area"], PLANILHA,
        [_arq(CASO["fora"], CASO["total"])])


def test_a_chave_e_a_etapa_estao_cadastradas_e_a_chamada_esta_no_motor():
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert ETAPA in main._STAGES_DIAGNOSTICO
    src = _fonte("main.py")
    i = src.index("async def process_job(") if "async def process_job(" in src else src.index(
        "def process_job(")
    corpo = src[i:]
    assert corpo.count("_avisar_arquivo_maior_que_o_projeto(job_id, project_data, user_total_area,") == 1
    j = corpo.index("_avisar_arquivo_maior_que_o_projeto(job_id, project_data, user_total_area,")
    antes = corpo[j - 400:j]
    assert "_arqs_am = _escala_arqs" in antes and "except NameError:" in antes, (
        "projeto só de PDF não tem `_escala_arqs`: a chamada precisa do NameError")
    # depois das linhas de escala, que é onde os avisos de arquivo entram
    assert corpo.index('_log_error("motor:escala-aviso"') < j
