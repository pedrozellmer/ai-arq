# -*- coding: utf-8 -*-
"""A conta de peso escrita por inteiro na observação do aço confere a coluna.

🩸 28/12/2026 — job 7489f154 (PDF de estrutura): a observação traz a conta
passo a passo ("241,4 × 0,395 = 95,4 kg") e a coluna saiu com 47,43 kg — os
dois números vieram da mesma leitura. Quatro linhas assim no projeto. A
conferência da massa nominal (22/09) não age: ela procura "comprimento total
= N m", e aqui a frase é outra.

🔑 ACO_CONFERE_A_CONTA_ESCRITA=1 põe o alerta na frente da linha cuja coluna
é MENOR que a própria conta; o número não muda (não dá pra saber daqui qual
dos dois a leitura errou). Com 0 só registra (`motor:aco-conta-escrita`).

📏 120 dias, kg fora do CAD: 148 linhas com UMA conta que fecha e nenhum outro
peso escrito; 144 batem com a coluna, 4 não (as do caso). A régua é estreita
de propósito — os CONTROLES abaixo são as formas que, lidas uma a uma no
acervo, estavam certas: conta de uma peça multiplicada, total escrito depois,
exemplo entre vários.
"""
import os
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules  # noqa: E402
import main  # noqa: E402

_CHAVE = "ACO_CONFERE_A_CONTA_ESCRITA"
_STAGE = "motor:aco-conta-escrita"
_CASO = ("Calculado: 60N3×1,50 m×1 + 60N4×2,52 m×1 = 90,0+151,4 = 241,4 m; "
         "241,4 × 0,395 = 95,4 kg. Comprimentos lidos: 60N3-ø8-150 c.10 e "
         "60N4-ø8-252 c.10 (Corte A-A).")
_CASO_COM_MASSA_DITA = ("Estimado. 43N2 c.15; comprimento por estribo 1,40 m. Total: "
                        "43 × 1,40 = 60,2 m. Massa linear 0,245 kg/m. Peso: 60,2 × "
                        "0,245 = 14,7 kg. Nota: o segundo trecho está em outra prancha.")
_confere = engine_rules.conferencia_da_conta_escrita_de_aco


class _Item:
    def __init__(self, qty, obs, unit="kg", origem="vision_pdf"):
        self.description = "Armadura CA-60 ø8 – estribos – pilar (1 un)"
        self.unit, self.quantity, self.observations = unit, qty, obs
        self.origem = origem
        self.confidence = "estimado"


# ───────────────────────── a régua ─────────────────────────

def test_o_caso_a_coluna_e_metade_da_conta():
    c = _confere(_CASO, 47.43)
    assert c and abs(c["calculado"] - 95.4) < 1e-9 and abs(c["comprimento_m"] - 241.4) < 1e-9
    assert abs(c["massa_kg_m"] - 0.395) < 1e-9 and abs(c["razao"] - 0.497) < 0.001


def test_a_massa_dita_em_kg_por_metro_nao_conta_como_peso():
    c = _confere(_CASO_COM_MASSA_DITA, 7.4)
    assert c and abs(c["calculado"] - 14.7) < 1e-9, c


def test_bitola_grossa_tem_massa_acima_de_um():
    c = _confere("Total = 86,77 m × 1,578 kg/m = 136,93 kg.", 60)
    assert c and abs(c["massa_kg_m"] - 1.578) < 1e-9


def test_milhar_com_ponto_e_lido():
    c = _confere("Soma: 1.473,3 × 0,395 = 582,0 kg.", 58)
    assert c and abs(c["comprimento_m"] - 1473.3) < 1e-9 and abs(c["calculado"] - 582.0) < 1e-9


@pytest.mark.parametrize("coluna", [95.4, 95.0, 104.9, 67.0, 160.0])
def test_CONTROLE_coluna_dentro_da_faixa_nao_e_divergencia(coluna):
    """0,70–1,70: cabe o arredondamento e o acréscimo de perdas dos quadros."""
    assert _confere(_CASO, coluna) is None


def test_CONTROLE_dois_pesos_escritos_nao_ha_a_quem_comparar():
    obs = ("Por bloco: 36,56 m × 0,395 = 14,44 kg. Total 2 blocos = 28,88 kg. "
           "Lido do detalhe.")
    assert _confere(obs, 57.17) is None


def test_CONTROLE_peso_citado_sem_conta_tambem_conta_como_segundo_peso():
    obs = ("Exemplo: 29,36 m × 0,617 = 18,12 kg. O cálculo de todos os pilares "
           "visíveis resulta em estimativa de ~380 kg.")
    assert _confere(obs, 380) is None


def test_CONTROLE_conta_de_uma_peca_multiplicada_nao_fecha_e_nao_confere():
    """'4×1,92 m × 0,245 = 1,88 kg': o comprimento ao lado da massa é de UMA barra."""
    assert _confere("Pele: 2×2×N9 C=192 cm = 4×1,92 m × 0,245 = 1,88 kg.", 0.5) is None


def test_CONTROLE_massa_que_nao_e_de_bitola_nao_e_conta_de_aco():
    assert _confere("Tela: 241,4 × 0,500 = 120,7 kg.", 47.43) is None


def test_CONTROLE_multiplicacao_que_nao_fecha_nao_confere():
    assert _confere("241,4 × 0,395 = 59,4 kg.", 20) is None


@pytest.mark.parametrize("qtd", [0, None, "", "abc", -3])
def test_CONTROLE_sem_quantidade_nao_ha_o_que_conferir(qtd):
    assert _confere(_CASO, qtd) is None


def test_CONTROLE_observacao_vazia():
    assert _confere("", 47.43) is None and _confere(None, 47.43) is None


# ───────────────────────── o passo do motor ─────────────────────────

def test_desligada_so_conta_e_a_linha_nao_muda():
    it = _Item(47.43, _CASO)
    n, al, ex = main._confere_conta_escrita_de_aco([it])
    assert (n, al) == (1, 0) and ex == ["47,43/95,40=0.50"], ex
    assert it.observations == _CASO and it.quantity == 47.43


def test_ligada_o_alerta_vai_na_frente_e_o_numero_fica():
    it = _Item(47.43, _CASO)
    assert main._confere_conta_escrita_de_aco([it], so_conta=False)[:2] == (1, 1)
    assert it.quantity == 47.43 and it.confidence == "estimado"
    assert it.observations.startswith(
        "⚠ CONFERIR: a conta desta linha dá 95,40 kg (241,40 m × 0,395 kg/m) e a "
        "coluna diz 47,43 kg — não bate. Confira bitola, comprimento e peso no "
        "quadro de ferros. | Calculado: 60N3"), it.observations[:200]
    assert it.observations.endswith(_CASO), "o texto da leitura fica inteiro"


def test_ligada_rodar_de_novo_nao_alerta_de_novo():
    it = _Item(47.43, _CASO)
    main._confere_conta_escrita_de_aco([it], so_conta=False)
    antes = it.observations
    assert main._confere_conta_escrita_de_aco([it], so_conta=False) == (0, 0, [])
    assert it.observations == antes


def test_ligada_coluna_MAIOR_que_a_conta_fica_so_no_registro():
    """Forma de quem multiplica a conta de uma peça — nenhum caso medido de erro."""
    it = _Item(381.6, _CASO)
    assert main._confere_conta_escrita_de_aco([it], so_conta=False)[:2] == (1, 0)
    assert it.observations == _CASO


@pytest.mark.parametrize("origem", ["dxf_geom", "revisao_cliente"])
def test_CONTROLE_ligada_cad_e_numero_do_cliente_nao_se_tocam(origem):
    it = _Item(47.43, _CASO, origem=origem)
    assert main._confere_conta_escrita_de_aco([it], so_conta=False) == (0, 0, [])
    assert it.observations == _CASO


def test_CONTROLE_ligada_linha_que_nao_e_em_kg_nao_se_toca():
    it = _Item(47.43, _CASO, unit="m")
    assert main._confere_conta_escrita_de_aco([it], so_conta=False) == (0, 0, [])


def test_ligada_quem_ja_levou_o_alerta_da_massa_nominal_nao_leva_dois():
    obs = "Comprimento total = 241,4 m de ø8; 241,4 × 0,395 = 95,4 kg."
    it = _Item(47.0, obs)
    assert main._confere_peso_de_aco([it]) == (0, 1)
    com_um = it.observations
    assert main._confere_conta_escrita_de_aco([it], so_conta=False) == (0, 0, [])
    assert it.observations == com_um and com_um.count("⚠ CONFERIR") == 1


def test_ligada_linha_recalculada_pelo_digito_perdido_nao_e_tocada():
    obs = "Comprimento total = 1.473,3 m de ø8; 1.473,3 × 0,395 = 582,0 kg."
    it = _Item(58, obs)
    assert main._confere_peso_de_aco([it]) == (1, 0)
    depois = it.observations
    assert main._confere_conta_escrita_de_aco([it], so_conta=False) == (0, 0, [])
    assert it.observations == depois


def test_ligada_duas_linhas_contam_duas_e_o_registro_guarda_ate_quatro_exemplos():
    itens = [_Item(47.43, _CASO) for _ in range(6)]
    n, al, ex = main._confere_conta_escrita_de_aco(itens, so_conta=False)
    assert (n, al) == (6, 6) and len(ex) == 4


# ───────────────────────── a chave, no process_job ─────────────────────────

def _roda(itens, job_id=None, sem_chave_do_job=False):
    """Recorta e EXECUTA o trecho do `process_job` que chama o passo."""
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("# 🛑 ACO_CONFERE_A_CONTA_ESCRITA NASCE DESLIGADA")
    ini = src.rindex(chr(10), 0, i) + 1
    fim = src.index("# 🩸 02/09 — O DESTINO DA ÁREA INFORMADA", i)
    codigo = textwrap.dedent(src[ini:src.rindex(chr(10), 0, fim) + 1])
    logs = []
    ns = {
        "all_items": itens,
        "_confere_conta_escrita_de_aco": main._confere_conta_escrita_de_aco,
        "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, kw)),
        "job_id": job_id or "jobteste",
    }
    if not sem_chave_do_job:
        ns["_chave_do_job"] = main._chave_do_job
    exec(compile(codigo, "passo-da-conta-escrita", "exec"), ns)
    return logs


def test_CONTROLE_desligada_registra_e_nao_muda_a_linha(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    it = _Item(47.43, _CASO)
    logs = _roda([it])
    assert it.observations == _CASO
    assert logs == [(_STAGE, "linhas=1 alertadas=0 liga=0 coluna/conta=47,43/95,40=0.50",
                     {"severity": "info"})], logs


def test_ligada_alerta_e_registra(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    it = _Item(47.43, _CASO)
    logs = _roda([it])
    assert it.observations.startswith(main.MARCA_CONTA_ESCRITA_DE_ACO)
    assert logs[0][1].startswith("linhas=1 alertadas=1 liga=1 "), logs


def test_CONTROLE_sem_linha_divergente_nao_ha_registro(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    assert _roda([_Item(95.4, _CASO)]) == []


def test_ligada_sem_a_funcao_da_chave_por_job_le_o_ambiente(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    it = _Item(47.43, _CASO)
    _roda([it], sem_chave_do_job=True)
    assert it.observations.startswith(main.MARCA_CONTA_ESCRITA_DE_ACO)


def test_a_avaliacao_liga_so_para_ela(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evaco001", {_CHAVE: "1"})
    da_avaliacao, do_cliente = _Item(47.43, _CASO), _Item(47.43, _CASO)
    _roda([da_avaliacao], job_id="evaco001")
    _roda([do_cliente], job_id="cliente01")
    assert da_avaliacao.observations.startswith(main.MARCA_CONTA_ESCRITA_DE_ACO)
    assert do_cliente.observations == _CASO


@pytest.mark.parametrize("valor", ["", "0", "true", "sim", "2"])
def test_CONTROLE_a_chave_so_liga_com_1(monkeypatch, valor):
    monkeypatch.setenv(_CHAVE, valor)
    it = _Item(47.43, _CASO)
    _roda([it])
    assert it.observations == _CASO


def test_a_chave_pode_ser_pedida_numa_avaliacao():
    assert _CHAVE in main._CHAVES_AVALIAVEIS


def test_um_erro_no_passo_nao_derruba_o_job(monkeypatch):
    def _quebra(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(main, "_confere_conta_escrita_de_aco", _quebra)
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("# 🛑 ACO_CONFERE_A_CONTA_ESCRITA NASCE DESLIGADA")
    fim = src.index("# 🩸 02/09 — O DESTINO DA ÁREA INFORMADA", i)
    codigo = textwrap.dedent(src[src.rindex(chr(10), 0, i) + 1:src.rindex(chr(10), 0, fim) + 1])
    logs = []
    exec(compile(codigo, "passo-da-conta-escrita", "exec"), {
        "all_items": [], "_confere_conta_escrita_de_aco": _quebra, "job_id": "j",
        "_chave_do_job": main._chave_do_job,
        "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, kw))})
    assert logs == [(_STAGE, "FALHOU: boom", {"severity": "warning"})], logs
