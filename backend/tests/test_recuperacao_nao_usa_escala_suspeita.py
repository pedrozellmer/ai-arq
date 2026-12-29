# -*- coding: utf-8 -*-
"""A recuperação de comprimento não preenche linha com medida de escala sem prova.

🩸 29/12/2026 — job de cliente (DWG de rede de esgoto): o arquivo declara
milímetros, a unidade foi corrigida pra metros por PLAUSIBILIDADE (sem prova)
e o layer de tubo somou 1.139.321,79 m. A IA deixou a linha em branco dizendo
"valor impossível"; o passo que recupera comprimento copiou o número pra linha
e o cliente baixou a planilha assim.

🔑 RECUPERACAO_NAO_USA_ESCALA_SUSPEITA=1 deixa a linha em branco e diz, na
frente da observação, quanto o motor mediu e por que não entrou; com 0 só
registra (`motor:recuperacao-em-escala-suspeita`).
🪤 Executa o laço do `process_job` recortado do fonte, como o vizinho
`test_recuperacao_nao_repete_numero` (não reimplementa a régua).
"""
import os
import sys
import textwrap

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules  # noqa: E402
import main  # noqa: E402

_CHAVE = "RECUPERACAO_NAO_USA_ESCALA_SUSPEITA"
_STAGE = "motor:recuperacao-em-escala-suspeita"
_ARQ = "rede-de-esgoto.dxf"
_OUTRO = "planta-baixa.dxf"
_OBS = ("Comprimento total do layer ESG-TUBO = 1.139.321,79 m. Valor impossível "
        "para a obra; arquivo em mm interpretado como m.")
_OBS_OK = "Comprimento total do layer ARQ-RODAPE = 48,30 m."


class _It:
    def __init__(self, desc, unit, qty, obs, ref=_ARQ):
        self.description, self.unit, self.quantity = desc, unit, qty
        self.observations = obs
        self.ref_sheet = ref
        self.confidence = "estimado"


def _roda(itens, suspeitos=(_ARQ,), job_id=None, sem_cofre=False):
    """Recorta e EXECUTA o laço que recupera comprimento, como no motor."""
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("_fix = _corrigir_comprimento_medido(")
    ini = src.rindex(chr(10), 0, src.rindex("_cita = {}", 0, i)) + 1
    fim = src.index('except Exception as _ecm:', i)
    codigo = textwrap.dedent(src[ini:src.rindex(chr(10), 0, fim) + 1])
    logs = []
    ns = {
        "all_items": itens,
        "_corrigir_comprimento_medido": main._corrigir_comprimento_medido,
        "_limpa_aviso_nao_medida": main._limpa_aviso_nao_medida,
        "_medida_comprimento_obs": main._medida_comprimento_obs,
        "_medida_e_base_de_calculo": main._medida_e_base_de_calculo,
        "_Conf2": type("C", (), {"ESTIMADO": "estimado"}),
        "_n_uni": 0, "_n_rec": 0, "_n_ambiguo": 0,
        "_tem_cad_compr": True,
        "_texto_veio_da_leitura_de_pdf": main._texto_veio_da_leitura_de_pdf,
        "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, kw)),
        "job_id": job_id or "jobteste",
    }
    if not sem_cofre:
        ns["_arquivos_de_escala_suspeita"] = {s.lower() for s in suspeitos}
    if job_id is not None:          # caminho de produção: a chave POR JOB
        ns["_chave_do_job"] = main._chave_do_job
    exec(compile(codigo, "laco-do-comprimento", "exec"), ns)
    ns["_logs"] = logs
    return ns


def _do_stage(ns):
    return [m for s, m, _ in ns["_logs"] if s == _STAGE]


def _tubo(ref=_ARQ):
    return _It("Tubulação PVC série normal Ø50 mm para esgoto", "ml", 0, _OBS, ref)


# ───────────────────────── desligada: nada muda, só registra ─────────────────────────

def test_CONTROLE_desligada_recupera_como_antes_e_registra(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    it = _tubo()
    ns = _roda([it])
    assert ns["_n_rec"] == 1 and float(it.quantity) == 1139321.79, "o cenário não recuperou — não prova nada"
    assert "QUANTIDADE RECUPERADA" in it.observations
    msgs = _do_stage(ns)
    assert len(msgs) == 1 and msgs[0].startswith("linhas=1 liga=0 | "), msgs
    assert "1139321.79 ml Tubulação PVC" in msgs[0]


def test_o_registro_sai_como_info(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    ns = _roda([_tubo()])
    kw = [k for s, _, k in ns["_logs"] if s == _STAGE][0]
    assert kw.get("severity") == "info"
    assert _STAGE in main._STAGES_DIAGNOSTICO


# ───────────────────────── ligada ─────────────────────────

def test_ligada_a_linha_fica_em_branco_e_diz_por_que(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    it = _tubo()
    ns = _roda([it])
    assert float(it.quantity or 0) == 0, "preencheu com a medida de escala sem prova"
    assert ns["_n_rec"] == 0
    assert it.observations.startswith(engine_rules.MARCA_COMPRIMENTO_DE_ESCALA_NAO_PROVADA), it.observations
    assert "1.139.321,79 m" in it.observations[:110], "o número medido tem que caber no que a revisão mostra"
    assert it.observations.endswith(_OBS), "apagou o que a IA tinha escrito"
    assert "QUANTIDADE RECUPERADA" not in it.observations
    assert _do_stage(ns)[0].startswith("linhas=1 liga=1 | ")


def test_ligada_a_linha_de_OUTRO_arquivo_segue_recuperando(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    a = _tubo()
    b = _It("Rodapé cerâmico h=10 cm", "m", 0, _OBS_OK, _OUTRO)
    ns = _roda([a, b])
    assert float(a.quantity or 0) == 0
    assert float(b.quantity) == 48.30 and ns["_n_rec"] == 1
    assert "QUANTIDADE RECUPERADA" in b.observations
    assert _do_stage(ns)[0].startswith("linhas=1 liga=1 | ")


def test_CONTROLE_ligada_sem_arquivo_suspeito_recupera_e_nao_registra(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    it = _tubo()
    ns = _roda([it], suspeitos=())
    assert float(it.quantity) == 1139321.79 and ns["_n_rec"] == 1
    assert _do_stage(ns) == []


def test_ligada_sem_o_cofre_do_job_nao_quebra(monkeypatch):
    """Job sem CAD nunca cria o cofre: o laço segue como antes."""
    monkeypatch.setenv(_CHAVE, "1")
    it = _tubo()
    ns = _roda([it], sem_cofre=True)
    assert float(it.quantity) == 1139321.79 and ns["_n_rec"] == 1
    assert _do_stage(ns) == []


def test_ligada_linha_sem_arquivo_de_origem_nao_e_tocada(monkeypatch):
    """Sem `ref_sheet` não dá pra dizer de que arquivo veio: na dúvida, recupera."""
    monkeypatch.setenv(_CHAVE, "1")
    it = _tubo(ref="")
    ns = _roda([it])
    assert float(it.quantity) == 1139321.79
    assert _do_stage(ns) == []


@pytest.mark.parametrize("ref", [_ARQ.upper(), "  " + _ARQ + " ", _ARQ + " · " + _OUTRO])
def test_ligada_o_nome_do_arquivo_casa_sem_depender_de_caixa_nem_de_lista(monkeypatch, ref):
    monkeypatch.setenv(_CHAVE, "1")
    it = _tubo(ref=ref)
    ns = _roda([it])
    assert float(it.quantity or 0) == 0, ref
    assert len(_do_stage(ns)) == 1


def test_ligada_a_linha_que_JA_tem_quantidade_nao_e_tocada(monkeypatch):
    """A trava só segura o que a recuperação ia ESCREVER."""
    monkeypatch.setenv(_CHAVE, "1")
    it = _It("Tubulação PVC Ø100 mm", "ml", 1139.0, _OBS)
    ns = _roda([it])
    assert float(it.quantity) == 1139.0 and it.observations == _OBS
    assert _do_stage(ns) == []


def test_ligada_so_troca_de_rotulo_nao_e_segurada(monkeypatch):
    """Linha em m² com número, cuja medida é comprimento: a regra corrige a
    UNIDADE, não escreve quantidade — fica fora desta trava."""
    monkeypatch.setenv(_CHAVE, "1")
    it = _It("Eletroduto PVC rígido", "m²", 398.23,
             "Comprimento total do layer ELE-DUTO = 398,23 m.")
    antes = main._corrigir_comprimento_medido(it.description, it.unit, it.quantity, it.observations)
    assert antes and "quantity" not in antes, "o cenário mudou — este controle não prova mais nada"
    ns = _roda([it])
    assert ns["_n_uni"] == 1 and float(it.quantity) == 398.23
    assert _do_stage(ns) == []


def test_ligada_segunda_passada_nao_recupera_a_linha_marcada(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    it = _tubo()
    _roda([it])
    obs1 = it.observations
    ns = _roda([it], suspeitos=())       # mesmo sem o cofre dizer nada
    assert float(it.quantity or 0) == 0 and it.observations == obs1
    assert ns["_n_rec"] == 0


def test_ligada_duas_linhas_seguradas_contam_duas(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    a = _tubo()
    b = _It("Eletroduto PVC rígido leve ø1\"", "ml", 0,
            "Comprimento total do layer ELE-DUTO = 398,23 m.")
    ns = _roda([a, b])
    assert float(a.quantity or 0) == 0 and float(b.quantity or 0) == 0
    msg = _do_stage(ns)[0]
    assert msg.startswith("linhas=2 liga=1 | ") and "398.23 ml Eletroduto" in msg


def test_ligada_a_trava_de_rateio_continua_na_frente(monkeypatch):
    """Duas linhas zeradas citando o MESMO total: quem fala é o aviso de medição
    compartilhada, como sempre — esta trava não conta."""
    monkeypatch.setenv(_CHAVE, "1")
    a, b = _tubo(), _It("Tubulação PVC Ø100 mm", "ml", 0, _OBS)
    ns = _roda([a, b])
    assert ns["_n_ambiguo"] == 2
    assert a.observations.startswith("⚠ MEDIÇÃO COMPARTILHADA")
    assert _do_stage(ns) == []


# ───────────────────────── a chave ─────────────────────────

def test_a_avaliacao_liga_so_para_ela(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evsusp01", {_CHAVE: "1"})
    it = _tubo()
    _roda([it], job_id="evsusp01")
    assert float(it.quantity or 0) == 0
    outro = _tubo()
    _roda([outro], job_id="cliente01")
    assert float(outro.quantity) == 1139321.79, "a chave da avaliação vazou pra outro job"


@pytest.mark.parametrize("valor", ["0", "", "2", "sim", "true", "on", " 1"])
def test_CONTROLE_a_chave_so_liga_com_1(monkeypatch, valor):
    """Como as vizinhas: qualquer outro valor é desligada (recupera e só registra)."""
    monkeypatch.setenv(_CHAVE, valor)
    it = _tubo()
    ns = _roda([it])
    assert float(it.quantity) == 1139321.79, valor
    assert _do_stage(ns)[0].startswith("linhas=1 liga=0 | "), valor


def test_a_chave_e_avaliavel_e_nasce_desligada(monkeypatch):
    monkeypatch.delenv(_CHAVE, raising=False)
    assert _CHAVE in main._CHAVES_AVALIAVEIS
    assert main._chave_do_job("cliente01", _CHAVE) != "1"


# ───────────────────────── as peças do engine_rules ─────────────────────────

@pytest.mark.parametrize("chave", list(engine_rules._RESSALVAS_SO_DE_ESCALA))
def test_toda_ressalva_de_escala_conta(chave):
    assert engine_rules.ressalva_de_escala({chave: "x"}) is True


@pytest.mark.parametrize("meta", [None, {}, {"duto_medicao_suspeita": True},
                                  {"extracao_esteril": True}, {"xref_nao_resolvido": True},
                                  {"alerta_unidade": ""}])
def test_CONTROLE_o_que_nao_e_ressalva_de_escala(meta):
    assert engine_rules.ressalva_de_escala(meta) is False


def test_xref_junto_com_unidade_suspeita_ainda_e_escala():
    assert engine_rules.ressalva_de_escala({"xref_nao_resolvido": True, "unidade_cega": "mm"}) is True


def test_a_frase_nao_e_lida_como_medida_nem_como_recuperacao():
    frase = engine_rules.frase_do_comprimento_de_escala_nao_provada(1139321.79)
    assert engine_rules.MARCA_QUANTIDADE_RECUPERADA not in frase
    assert main._corrigir_comprimento_medido("Tubo", "ml", 0, frase + " | " + _OBS) == {}
    assert main._corrigir_comprimento_medido("Tubo", "ml", 0, _OBS).get("quantity") == 1139321.79, \
        "controle: sem a marca a regra recupera"


# ───────────────────────── o cofre no laço dos arquivos ─────────────────────────

def test_o_laco_dos_arquivos_alimenta_o_cofre_pela_lista_da_regua():
    from _corpo import fonte
    src = fonte("main.py")
    cria = src.index("_arquivos_de_escala_suspeita = set()")
    poe = src.index("if _ressalva_de_escala(extraction.metadata):")
    usa = src.index("_arqs_susp = {_a for _a in _arquivos_de_escala_suspeita if _a}")
    assert cria < poe < usa
    trecho = src[poe:poe + 260]
    assert "_arquivos_de_escala_suspeita.add(" in trecho and "_dxf_nome" in trecho


def test_a_retomada_devolve_a_ressalva_do_arquivo():
    from _corpo import fonte
    src = fonte("main.py")
    grava = src.index('"escala_suspeita": (str(_dxf_nome or "").strip().lower()')
    le = src.index('if _cp.get("escala_suspeita"):')
    assert le < grava, "a leitura do checkpoint vem antes da gravação no laço"
    assert "_arquivos_de_escala_suspeita.add(" in src[le:le + 200]
    assert "in _arquivos_de_escala_suspeita)" in src[grava:grava + 160]
