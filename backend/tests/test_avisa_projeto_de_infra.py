# -*- coding: utf-8 -*-
"""Projeto de infraestrutura ou de terreno ganha o aviso do alcance do produto.

🩸 30/12/2026 — job f686a51a: um levantamento topográfico de lote entrou como
projeto de arquitetura. Saíram 10 linhas, 3 medidas, e nenhuma palavra dizendo
que o produto foi feito pra edificação.

🔑 AVISA_PROJETO_DE_INFRA=1 põe o aviso nos avisos do projeto quando 40% ou
mais das linhas (e pelo menos 3) falam de pavimentação, drenagem pluvial,
terraplenagem ou topografia; com 0 só registra (`motor:projeto-de-infra`).
Entre 20% e 40% o caso é só registrado, com a chave ligada ou não. Nenhuma
linha da planilha muda.

📏 571 projetos de cliente concluídos com itens (21/04 a 30/12/2026): seis
ficam entre 50% e 81% e são os seis de infraestrutura ou de terreno; o
seguinte com 3 linhas ou mais tem 24%, depois 15%.
🪤 Executa o trecho do `process_job` recortado do fonte (não reimplementa).
"""
import os
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules  # noqa: E402
import main  # noqa: E402

_CHAVE = "AVISA_PROJETO_DE_INFRA"
_STAGE = "motor:projeto-de-infra"
_regua = engine_rules.projeto_de_infra_ou_terreno
_frase = engine_rules.aviso_de_projeto_de_infra

_INFRA = [
    "Remoção de capa asfáltica existente",
    "Sub-leito regularizado e compactado",
    "Bica corrida, camada de base",
    "Imprimação impermeabilizante da base",
    "CBUQ, faixa de rolamento",
    "Meio-fio de concreto pré-moldado",
    "Boca de lobo simples com grelha",
    "Poço de visita de concreto",
    "Galeria de águas pluviais Ø450 mm",
    "Levantamento topográfico planialtimétrico",
    "Terraplenagem: corte e aterro compensado",
    "Sarjeta de concreto moldada no local",
    "Pavimentação em bloco intertravado",
    "Regularização de talude",
    "Fresagem do pavimento existente",
    "Transporte de material para bota-fora",
    "Sub-base de brita graduada",
    "Locação das curvas de nível",
    "Guia de concreto padrão municipal",
]
_PREDIO = [
    "Alvenaria de bloco cerâmico",
    "Pintura acrílica em parede",
    "Porta de madeira 80 × 210",
    "Forro de gesso acartonado",
    "Piso porcelanato 60 × 60",
    "Rodapé de poliestireno",
    "Tomada 2P+T",
    "Luminária de embutir",
    "Bancada de granito",
    "Louça sanitária",
]


def _planilha(de_infra, total):
    """`de_infra` linhas de infraestrutura numa planilha de `total` linhas."""
    assert de_infra <= len(_INFRA)
    resto = [_PREDIO[i % len(_PREDIO)] + " (%d)" % i for i in range(total - de_infra)]
    return _INFRA[:de_infra] + resto


_AVISO_5_DE_10 = (
    "Este projeto parece ser de infraestrutura ou de terreno: 5 das 10 linhas são de "
    "pavimentação, drenagem, terraplenagem ou topografia. O AI.arq foi feito pra "
    "arquitetura e interiores. Ele mede comprimento, área e contagem no desenho, mas "
    "não calcula volume de terra (corte e aterro) nem espessura de camada: confira "
    "essas linhas e preencha as que saíram em branco.")


# ───────────────────────── a régua ─────────────────────────

def test_cada_linha_de_infra_da_bancada_casa_com_a_lista():
    assert all(engine_rules.RX_LINHA_DE_INFRA.search(d) for d in _INFRA)


def test_CONTROLE_nenhuma_linha_de_predio_da_bancada_casa():
    assert not any(engine_rules.RX_LINHA_DE_INFRA.search(d) for d in _PREDIO)


@pytest.mark.parametrize("de_infra, total", [(17, 21), (19, 25), (13, 20), (12, 19),
                                             (10, 19), (5, 10)])
def test_os_seis_da_historia_sao_caso_de_aviso(de_infra, total):
    r = _regua(_planilha(de_infra, total))
    assert r == {"linhas": total, "de_infra": de_infra,
                 "fracao": pytest.approx(de_infra / total), "avisa": True}


def test_CONTROLE_o_seguinte_da_historia_e_so_registrado():
    """8 de 33 (24%): prédio com obra externa. Registra, não avisa."""
    r = _regua(_planilha(8, 33))
    assert r["de_infra"] == 8 and r["avisa"] is False


@pytest.mark.parametrize("de_infra, total", [(6, 40), (18, 124), (5, 37), (3, 16)])
def test_CONTROLE_abaixo_de_20_por_cento_nao_e_caso(de_infra, total):
    assert _regua(_planilha(de_infra, total)) is None


@pytest.mark.parametrize("de_infra, total", [(2, 7), (2, 2), (1, 1), (0, 12)])
def test_CONTROLE_menos_de_3_linhas_nao_dizem_de_que_e_o_projeto(de_infra, total):
    assert _regua(_planilha(de_infra, total)) is None


def test_no_corte_exato_avisa_e_logo_abaixo_nao():
    assert _regua(_planilha(4, 10))["avisa"] is True
    assert _regua(_planilha(7, 18))["avisa"] is False      # 38,9%
    assert _regua(_planilha(3, 15))["avisa"] is False      # 20%: registra
    assert _regua(_planilha(3, 16)) is None                # 18,75%


def test_CONTROLE_palavra_solta_de_obra_de_predio_nao_decide():
    """'guia' é perfil de drywall, 'imprimação asfáltica' é impermeabilização e
    'aterro' é contrapiso: três linhas num prédio de 20 não fazem infraestrutura."""
    predio = ["Guia 48 mm para drywall", "Imprimação asfáltica para impermeabilização",
              "Aterro interno para contrapiso"] + _planilha(0, 17)
    assert all(engine_rules.RX_LINHA_DE_INFRA.search(d) for d in predio[:3])
    assert _regua(predio) is None


def test_guia_so_casa_como_palavra_inteira():
    rx = engine_rules.RX_LINHA_DE_INFRA
    assert rx.search("Guia de concreto") and rx.search("assentamento de guia e sarjeta")
    assert not rx.search("Guias de correr para gaveta")
    assert not rx.search("Perfil que seguia a parede")


def test_maiuscula_e_acento_nao_mudam_a_contagem():
    assert _regua(["TERRAPLENAGEM", "PAVIMENTAÇÃO ASFÁLTICA", "POÇO DE VISITA",
                   "Pintura"])["de_infra"] == 3
    assert _regua(["terraplenagem", "pavimentacao asfaltica", "poco de visita",
                   "Pintura"])["de_infra"] == 3


@pytest.mark.parametrize("descricoes", [None, [], [None, "", "   "], ()])
def test_CONTROLE_sem_linha_nao_ha_o_que_dizer(descricoes):
    assert _regua(descricoes) is None


def test_linha_vazia_nao_entra_no_total():
    r = _regua(_INFRA[:3] + ["", None, "  "] + ["Pintura acrílica"])
    assert r["linhas"] == 4 and r["de_infra"] == 3


def test_os_tres_cortes_estao_em_ordem():
    assert engine_rules.MIN_LINHAS_DE_INFRA == 3
    assert 0.15 < engine_rules.FRACAO_DE_INFRA_REGISTRADA < 0.24
    assert 0.24 < engine_rules.FRACAO_DE_INFRA < 0.50, "o corte fica dentro do vão medido"


# ───────────────────────── a frase ─────────────────────────

def test_a_frase_do_caso():
    assert _frase(_regua(_planilha(5, 10))) == _AVISO_5_DE_10


def test_a_frase_usa_os_numeros_do_projeto():
    assert "17 das 21 linhas são de pavimentação" in _frase(_regua(_planilha(17, 21)))


@pytest.mark.parametrize("info", [None, {}, {"linhas": 33, "de_infra": 8, "fracao": 0.24,
                                             "avisa": False}])
def test_CONTROLE_sem_caso_de_aviso_nao_ha_frase(info):
    assert _frase(info) == ""


def test_a_frase_nao_promete_medida_que_o_motor_nao_faz():
    for promessa in ("volume medido", "calculamos o volume", "MEDIDO"):
        assert promessa not in _AVISO_5_DE_10


# ───────────────────────── o trecho do process_job ─────────────────────────

class _Linha:
    def __init__(self, descricao):
        self.description = descricao
        self.quantity = 1.0
        self.observations = ""


class _Projeto:
    def __init__(self, avisos=None):
        self.warnings = avisos


def _roda(descricoes, job_id=None, sem_chave_do_job=False, avisos=None):
    """Recorta e EXECUTA o trecho 'projeto de infraestrutura ou de terreno'."""
    from _corpo import fonte
    src = fonte("main.py")
    ini = src.index("        # ── 30/12: PROJETO DE INFRAESTRUTURA OU DE TERRENO")
    fim = src.index("        # ── PAREDE MENOR QUE O PERÍMETRO POSSÍVEL", ini)
    codigo = textwrap.dedent(src[ini:fim])
    assert "AVISA_PROJETO_DE_INFRA" in codigo and "_log_error" in codigo
    logs = []
    pd = _Projeto(avisos)
    itens = [_Linha(d) for d in descricoes]
    ns = {
        "project_data": pd, "all_items": itens,
        "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, kw)),
        "job_id": job_id or "jobteste",
    }
    if not sem_chave_do_job:
        ns["_chave_do_job"] = main._chave_do_job
    exec(compile(codigo, "trecho-do-projeto-de-infra", "exec"), ns)
    return pd, logs, itens


def test_CONTROLE_desligada_registra_e_nao_avisa(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    pd, logs, _ = _roda(_planilha(5, 10))
    assert not pd.warnings
    assert logs == [(_STAGE, "linhas=10 de_infra=5 fracao=0.50 avisa=1 liga=0",
                     {"severity": "info"})], logs


def test_ligada_o_aviso_entra_e_nenhuma_linha_muda(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    antes = _planilha(5, 10)
    pd, logs, itens = _roda(antes)
    assert pd.warnings == [_AVISO_5_DE_10]
    assert [i.description for i in itens] == antes
    assert all(i.quantity == 1.0 and i.observations == "" for i in itens)
    assert logs == [(_STAGE, "linhas=10 de_infra=5 fracao=0.50 avisa=1 liga=1",
                     {"severity": "info"})], logs


def test_ligada_os_avisos_que_ja_existiam_ficam(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    pd, _, _ = _roda(_planilha(5, 10), avisos=["um aviso de antes"])
    assert pd.warnings == ["um aviso de antes", _AVISO_5_DE_10]


def test_CONTROLE_ligada_entre_20_e_40_por_cento_so_registra(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    pd, logs, _ = _roda(_planilha(8, 33))
    assert not pd.warnings
    assert logs == [(_STAGE, "linhas=33 de_infra=8 fracao=0.24 avisa=0 liga=1",
                     {"severity": "info"})], logs


@pytest.mark.parametrize("de_infra, total", [(0, 12), (2, 7), (6, 40)])
def test_CONTROLE_ligada_projeto_de_predio_nada_acontece(monkeypatch, de_infra, total):
    monkeypatch.setenv(_CHAVE, "1")
    pd, logs, _ = _roda(_planilha(de_infra, total))
    assert not pd.warnings and logs == []


def test_ligada_sem_a_funcao_da_chave_por_job_le_o_ambiente(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    pd, _, _ = _roda(_planilha(5, 10), sem_chave_do_job=True)
    assert pd.warnings == [_AVISO_5_DE_10]


def test_a_avaliacao_liga_so_para_ela(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evinfra1", {_CHAVE: "1"})
    da_avaliacao, _, _ = _roda(_planilha(5, 10), job_id="evinfra1")
    do_cliente, _, _ = _roda(_planilha(5, 10), job_id="cliente01")
    assert da_avaliacao.warnings == [_AVISO_5_DE_10] and not do_cliente.warnings


@pytest.mark.parametrize("valor", ["", "0", "true", "sim", "2"])
def test_CONTROLE_a_chave_so_liga_com_1(monkeypatch, valor):
    monkeypatch.setenv(_CHAVE, valor)
    pd, logs, _ = _roda(_planilha(5, 10))
    assert not pd.warnings and logs[0][1].endswith("liga=0")


def test_a_chave_pode_ser_pedida_numa_avaliacao():
    assert _CHAVE in main._CHAVES_AVALIAVEIS


def test_um_erro_na_regua_nao_derruba_o_job(monkeypatch):
    def _quebra(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(engine_rules, "projeto_de_infra_ou_terreno", _quebra)
    monkeypatch.setenv(_CHAVE, "1")
    pd, logs, _ = _roda(_planilha(5, 10))
    assert not pd.warnings
    assert logs == [(_STAGE, "FALHOU: boom", {"severity": "warning"})], logs


def test_linha_sem_descricao_nao_derruba_o_trecho(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")

    class _SemDescricao:
        pass

    from _corpo import fonte
    src = fonte("main.py")
    ini = src.index("        # ── 30/12: PROJETO DE INFRAESTRUTURA OU DE TERRENO")
    fim = src.index("        # ── PAREDE MENOR QUE O PERÍMETRO POSSÍVEL", ini)
    logs = []
    pd = _Projeto()
    ns = {"project_data": pd,
          "all_items": [_SemDescricao()] + [_Linha(d) for d in _INFRA[:3]],
          "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, kw)),
          "job_id": "jobteste", "_chave_do_job": main._chave_do_job}
    exec(compile(textwrap.dedent(src[ini:fim]), "trecho-do-projeto-de-infra", "exec"), ns)
    assert pd.warnings and logs[0][1].startswith("linhas=3 de_infra=3 fracao=1.00")


def test_o_trecho_nao_reusa_nome_de_variavel_do_process_job():
    """`_pi` já é o índice de página no mesmo `process_job`: o trecho usa nomes
    próprios pra não trocar o valor de ninguém."""
    from _corpo import fonte
    src = fonte("main.py")
    ini = src.index("        # ── 30/12: PROJETO DE INFRAESTRUTURA OU DE TERRENO")
    fim = src.index("        # ── PAREDE MENOR QUE O PERÍMETRO POSSÍVEL", ini)
    trecho = src[ini:fim]
    assert "_pi " not in trecho and "_pi=" not in trecho and "_pi[" not in trecho
    resto = src[:ini] + src[fim:]
    for nome in ("_pinf", "_pinf_liga", "_proj_infra", "_aviso_infra", "_epinf", "_it_pinf"):
        assert nome in trecho and nome not in resto, nome
