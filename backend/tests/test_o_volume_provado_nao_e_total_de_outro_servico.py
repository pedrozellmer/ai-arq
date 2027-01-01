"""O volume que a leitura das seções provou não é "total" de outro serviço.

🩸 31/12/2026 (avaliação do selo do volume, rodovia): com a chave do selo
ligada, a IA escreveu "total" na descrição do corte e criou ao lado, na mesma
disciplina, o transporte do excedente (corte − aterro). A regra dos 100%
(`linhas_pai_e_filho`: palavra "total" + irmãs da mesma unidade e disciplina
dentro de 35%) carimbou no corte "⚠ NÃO SOME COM AS DE BAIXO: … TOTAL de 1
linha(s)" — de uma linha que é OUTRO serviço — e a porta do selo, que roda
depois, promoveu a linha por cima do aviso: saiu "✓ MEDIDO — … ⚠ NÃO SOME…".

Dois consertos, os dois presos à chave VOLUME_DAS_SECOES_LEVA_SELO:
1. o volume provado só é total das irmãs se elas somam ELE (0,5%, a folga da
   prova). Em 0 o aviso entra como sempre e o log
   `motor:total-de-volume-provado` só conta;
2. a porta do selo não promove a linha que ficou com o aviso de total.

🪤 Nomes e números FICTÍCIOS (repositório público).
"""
import os
import sys
import textwrap
from types import SimpleNamespace

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import engine_rules as er  # noqa: E402
import main  # noqa: E402
from models import Confidence  # noqa: E402

CHAVE = "VOLUME_DAS_SECOES_LEVA_SELO"
_STAGE = "motor:total-de-volume-provado"
_VOLS = [("corte", 1500.0, "6 seções"), ("aterro", 400.0, "6 seções")]
_F_CORTE = "Fonte: volume pelas seções transversais, CORTE = 1500 m³ (6 seções)"
_F_ATERRO = "Fonte: volume pelas seções transversais, ATERRO = 400 m³ (6 seções)"
_TERRA = "Movimento de Terra"


def _it(descricao, q, obs="", unit="m³", disc=_TERRA, selo=Confidence.ESTIMADO, ref="P1"):
    return SimpleNamespace(description=descricao, unit=unit, quantity=q, observations=obs,
                           confidence=selo, origem="dxf_geom", discipline=disc, ref_sheet=ref)


def _corte(q=1500, obs=_F_CORTE, **kw):
    return _it("Escavação em corte — volume total", q, obs, **kw)


def _caso():
    """O da avaliação: o corte "total", o transporte do excedente e o aterro."""
    return [_corte(),
            _it("Transporte de material excedente a bota-fora", 1100, "corte − aterro"),
            _it("Aterro compactado", 400, _F_ATERRO, disc="Serviços Preliminares")]


def _do_total():
    """O total de verdade: o corte e os dois trechos que somam ele."""
    return [_corte(), _it("Corte — trecho 1", 900), _it("Corte — trecho 2", 600)]


def _poupa(itens, volumes=_VOLS):
    return er.totais_que_sao_volume_provado(er.linhas_pai_e_filho(itens), itens, volumes)


# ── quem não é total (engine_rules) ──────────────────────────────────────────

def test_CONTROLE_a_regra_dos_100_toma_o_corte_por_total_do_transporte():
    achados = er.linhas_pai_e_filho(_caso())
    assert [(a["indice"], a["n_partes"], a["soma_partes"], a["fecha"]) for a in achados] == [
        (0, 1, 1100.0, True)]


def test_o_volume_provado_com_irma_que_nao_soma_ele_sai_dos_achados():
    assert _poupa(_caso()) == [0]


def test_as_irmas_que_somam_o_volume_sao_as_partes_dele_e_o_aviso_fica():
    assert len(er.linhas_pai_e_filho(_do_total())) == 1
    assert _poupa(_do_total()) == []


@pytest.mark.parametrize("trecho_2, poupa", [
    (595, []), (593, []), (592, [0]), (590, [0]), (608, [0]), (610, [0])])
def test_a_folga_e_a_da_prova_meio_por_cento(trecho_2, poupa):
    # 1495 e 1493 ficam a menos de 0,5% de 1500; 1492 (0,53%), 1490, 1508 (0,53%) e 1510 passam
    itens = [_corte(), _it("Corte — trecho 1", 900), _it("Corte — trecho 2", trecho_2)]
    assert _poupa(itens) == poupa


@pytest.mark.parametrize("corte", [
    _corte(obs="Fonte: layer 'EIXO-A'"),             # não cita as seções
    _corte(q=1400),                                  # não é um dos volumes
    _corte(unit="m²"),                               # não é volume
    _corte(obs=_F_CORTE + " Adotado 1500 m³."),      # a IA adotou o número
])
def test_CONTROLE_sem_a_prova_das_secoes_o_aviso_fica(corte):
    itens = [corte, _it("Transporte de excedente", 1100, unit=corte.unit)]
    assert len(er.linhas_pai_e_filho(itens)) == 1
    assert _poupa(itens) == []


@pytest.mark.parametrize("volumes", [None, [], [("corte", 900.0, "6 seções")]])
def test_sem_o_volume_provado_ninguem_sai(volumes):
    assert _poupa(_caso(), volumes) == []


def test_o_total_que_nao_fecha_com_as_partes_de_mesmo_nome_tambem_sai():
    itens = [_it("Corte — volume total", 1500, _F_CORTE), _it("Corte — trecho 1", 500)]
    achados = er.linhas_pai_e_filho(itens)
    assert [a["fecha"] for a in achados] == [False]
    assert er.totais_que_sao_volume_provado(achados, itens, _VOLS) == [0]


def test_so_sai_o_volume_o_outro_total_da_lista_fica():
    itens = _caso() + [_it("Armadura — total", 300, unit="kg", disc="Estrutura"),
                       _it("Armadura ø10", 310, unit="kg", disc="Estrutura")]
    achados = er.linhas_pai_e_filho(itens)
    assert [a["indice"] for a in achados] == [0, 3]
    assert er.totais_que_sao_volume_provado(achados, itens, _VOLS) == [0]


def test_devolve_a_POSICAO_no_achado_nao_o_indice_da_linha():
    itens = [_it("Armadura — total", 300, unit="kg", disc="Estrutura"),
             _it("Armadura ø10", 310, unit="kg", disc="Estrutura")] + _caso()
    achados = er.linhas_pai_e_filho(itens)
    assert [a["indice"] for a in achados] == [0, 2]
    assert er.totais_que_sao_volume_provado(achados, itens, _VOLS) == [1]


def test_corte_e_aterro_com_falso_total_saem_os_dois():
    itens = [_corte(), _it("Transporte de material excedente a bota-fora", 1100),
             _it("Aterro compactado — volume total", 400, _F_ATERRO, disc="Serviços Preliminares"),
             _it("Material de empréstimo", 300, disc="Serviços Preliminares")]
    achados = er.linhas_pai_e_filho(itens)
    assert [a["indice"] for a in achados] == [0, 2]
    assert er.totais_que_sao_volume_provado(achados, itens, _VOLS) == [0, 1]


def test_aceita_item_em_dicionario_e_nao_mexe_em_nada():
    itens = [dict(vars(i)) for i in _caso()]
    antes = [dict(i) for i in itens]
    assert _poupa(itens) == [0]
    assert itens == antes


@pytest.mark.parametrize("achados", [
    None, [], [{"indice": 9, "soma_partes": 1100.0, "quantidade": 1500}],
    [{"soma_partes": 1100.0, "quantidade": 1500}], ["x"], [{"indice": "a"}],
])
def test_achado_estranho_nao_derruba(achados):
    assert er.totais_que_sao_volume_provado(achados, _caso(), _VOLS) == []


# ── a chave (main) ───────────────────────────────────────────────────────────

@pytest.fixture
def logs(monkeypatch):
    visto = []
    monkeypatch.setattr(main, "_log_error",
                        lambda stage, msg, job=None, **kw: visto.append((stage, msg, job, kw)))
    return visto


def _filtra(itens, volumes=_VOLS, job="jobteste"):
    achados = er.linhas_pai_e_filho(itens)
    return achados, main._total_sem_o_volume_provado(job, achados, itens, volumes)


def test_com_a_chave_em_0_a_lista_volta_como_veio_e_o_log_conta(monkeypatch, logs):
    monkeypatch.delenv(CHAVE, raising=False)
    achados, ficam = _filtra(_caso())
    assert ficam is achados and len(ficam) == 1
    assert logs == [(_STAGE, "totais=1 poupados=1 liga=0", "jobteste", {"severity": "info"})]


def test_com_a_chave_em_1_o_volume_provado_sai(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")
    _, ficam = _filtra(_caso())
    assert ficam == []
    assert logs == [(_STAGE, "totais=1 poupados=1 liga=1", "jobteste", {"severity": "info"})]


@pytest.mark.parametrize("valor", ["0", "2", "sim", "true", "on"])
def test_so_o_valor_1_liga(monkeypatch, logs, valor):
    monkeypatch.setenv(CHAVE, valor)
    achados, ficam = _filtra(_caso())
    assert ficam is achados
    assert logs[0][1].endswith("liga=0")


def test_com_a_chave_em_1_o_outro_total_continua(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")
    aco = [_it("Armadura — total", 300, unit="kg", disc="Estrutura"),
           _it("Armadura ø10", 310, unit="kg", disc="Estrutura")]
    _, ficam = _filtra(_caso() + aco)
    assert [a["indice"] for a in ficam] == [3]
    _, ficam = _filtra(aco + _caso())           # o volume não é o primeiro achado
    assert [a["indice"] for a in ficam] == [0]
    assert [m for _, m, _, _ in logs] == ["totais=2 poupados=1 liga=1"] * 2


def test_o_total_de_verdade_fica_e_nao_ha_log(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")
    achados, ficam = _filtra(_do_total())
    assert ficam is achados and len(ficam) == 1
    assert logs == []


@pytest.mark.parametrize("volumes", [None, []])
def test_sem_volume_ou_sem_achado_nem_olha(monkeypatch, logs, volumes):
    monkeypatch.setenv(CHAVE, "1")
    achados, ficam = _filtra(_caso(), volumes)
    assert ficam is achados
    assert main._total_sem_o_volume_provado("jobteste", [], _caso(), _VOLS) == []
    assert logs == []


def test_sem_volume_ou_sem_achado_a_conta_nem_e_chamada(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")
    chamadas = []
    monkeypatch.setattr(er, "totais_que_sao_volume_provado",
                        lambda *a, **k: chamadas.append(a) or [])
    achados = er.linhas_pai_e_filho(_caso())
    for a, v in ((achados, None), (achados, []), ([], _VOLS), (None, _VOLS)):
        assert main._total_sem_o_volume_provado("jobteste", a, _caso(), v) is a
    assert chamadas == [] and logs == []
    main._total_sem_o_volume_provado("jobteste", achados, _caso(), _VOLS)
    assert len(chamadas) == 1                   # CONTROLE: com os dois, chama


def test_a_conta_que_falha_devolve_a_lista_como_veio(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")

    def _boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(er, "totais_que_sao_volume_provado", _boom)
    achados, ficam = _filtra(_caso())
    assert ficam is achados and logs == []


def test_a_avaliacao_liga_a_chave_so_no_filhote(monkeypatch, logs):
    monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evteste1", {CHAVE: "1"})
    assert _filtra(_caso(), job="evteste1")[1] == []
    assert len(_filtra(_caso(), job="jobteste")[1]) == 1


def test_o_log_e_de_diagnostico():
    assert _STAGE in main._STAGES_DIAGNOSTICO


# ── no process_job: a regra dos 100% e, depois, a porta do selo ──────────────

def _trecho(ini, fim_txt, inclui_fim=True):
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index(ini)
    f = src.index(fim_txt, i) + (len(fim_txt) if inclui_fim else 0)
    linhas = src[i:f].splitlines()
    while linhas and (not linhas[-1].strip() or linhas[-1].strip().startswith("# ──")):
        linhas.pop()
    return textwrap.dedent("\n".join(linhas) + "\n")


def _bloco_dos_100():
    return _trecho("        try:\n            from models import Confidence as _Conf\n"
                   "            _paifilho = _linhas_pai_e_filho(all_items)\n",
                   '            _log_error("motor:pai-e-filho", f"FALHOU: {_epf}", job_id)\n')


def _roda(itens, indice, porta=True, job_id="jobteste"):
    """Recorta e EXECUTA, na ordem do `process_job`, a regra dos 100% e a porta
    do selo do volume. Devolve (avisos do projeto, logs)."""
    logs = []

    def _log(stage, msg, job=None, **kw):
        logs.append((stage, msg))
    projeto = SimpleNamespace(warnings=[])
    ns = {"all_items": itens, "job_id": job_id, "project_data": projeto,
          "_linhas_pai_e_filho": er.linhas_pai_e_filho, "_log_error": _log,
          "_total_sem_o_volume_provado": main._total_sem_o_volume_provado,
          "_total_so_das_irmas": main._total_so_das_irmas,
          "_chave_do_job": main._chave_do_job,
          "_selo_medido_com_prova": main._selo_medido_com_prova}
    if indice is not None:
        ns["_indice_geom"] = indice
    real = main._log_error
    main._log_error = _log
    try:
        exec(compile(_bloco_dos_100(), "regra-dos-100", "exec"), ns)
        if porta:
            exec(compile(_trecho("        # 31/12/2026 — O SELO DO VOLUME PELAS SEÇÕES (ver\n",
                                 "        # 🔑 A TABELA IMPRESSA (22/09/2026)", inclui_fim=False),
                         "porta-do-volume", "exec"), ns)
    finally:
        main._log_error = real
    return projeto.warnings, logs


def _selo(it):
    return str(getattr(it.confidence, "value", it.confidence))


def test_a_ordem_no_process_job_e_a_regra_dos_100_antes_da_porta():
    from _corpo import fonte
    src = fonte("main.py")
    assert src.index("            _paifilho = _linhas_pai_e_filho(all_items)\n") < src.index(
        "        # 31/12/2026 — O SELO DO VOLUME PELAS SEÇÕES (ver\n")


def test_o_aviso_que_o_main_escreve_e_a_marca_que_a_porta_procura():
    bloco = _bloco_dos_100()
    assert bloco.count('f"⚠ %s: esta linha parece ser o TOTAL "' % er.MARCA_TOTAL_DAS_PARTES) == 2
    assert bloco.count("NÃO SOME") == 2


def test_CONTROLE_com_a_chave_em_0_o_corte_leva_o_aviso_e_fica_laranja(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    itens = _caso()
    itens[0].confidence = Confidence.CONFIRMADO
    avisos, logs = _roda(itens, {"volume": list(_VOLS)})
    assert itens[0].observations.startswith("⚠ NÃO SOME COM AS DE BAIXO: esta linha parece ser "
                                            "o TOTAL de 1 linha(s)")
    assert [_selo(i) for i in itens] == ["estimado", "estimado", "estimado"]
    assert len(avisos) == 1
    # 01/01: o corte ao lado do transporte também não tem irmã de mesmo nome (só conta)
    assert [s for s, _ in logs] == [_STAGE, "motor:total-que-nao-e-das-irmas", "motor:pai-e-filho",
                                    "motor:selo-do-volume-por-secoes"]
    assert logs[0][1] == "totais=1 poupados=1 liga=0"
    assert logs[1][1] == "totais=1 outra_grandeza=0 sem_mesmo_nome=1 liga=0"
    assert logs[3][1] == ("volumes=2 casam=2 ja_brancas=0 com_total=1 com_marca=0 com_ressalva=0 "
                          "repetidas=0 provadas=1 liga=0")


def test_com_a_chave_em_1_o_corte_sai_medido_e_sem_o_aviso(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    itens = _caso()
    avisos, logs = _roda(itens, {"volume": list(_VOLS)})
    assert [_selo(i) for i in itens] == ["confirmado", "estimado", "confirmado"]
    assert itens[0].observations.startswith("✓ MEDIDO — volume de corte pelas seções")
    assert itens[0].observations.endswith(_F_CORTE)
    assert not any("NÃO SOME" in i.observations for i in itens)
    assert itens[1].observations == "corte − aterro"
    assert avisos == []
    assert logs == [(_STAGE, "totais=1 poupados=1 liga=1"),
                    ("motor:selo-do-volume-por-secoes",
                     "volumes=2 casam=2 ja_brancas=0 com_total=0 com_marca=0 com_ressalva=0 "
                     "repetidas=0 provadas=2 liga=1")]


def test_no_process_job_a_chave_da_avaliacao_vale_so_pro_filhote(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evteste1", {CHAVE: "1"})
    itens = _caso()
    _roda(itens, {"volume": list(_VOLS)}, job_id="evteste1")
    assert [_selo(i) for i in itens] == ["confirmado", "estimado", "confirmado"]
    assert not any("NÃO SOME" in i.observations for i in itens)
    itens = _caso()
    _roda(itens, {"volume": list(_VOLS)}, job_id="jobteste")
    assert itens[0].observations.startswith("⚠ NÃO SOME COM AS DE BAIXO")
    assert [_selo(i) for i in itens] == ["estimado", "estimado", "estimado"]


def test_com_a_chave_em_1_o_total_de_verdade_leva_o_aviso_e_a_porta_nao_promove(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    itens = _do_total() + [_it("Aterro compactado", 400, _F_ATERRO, disc="Serviços Preliminares")]
    avisos, logs = _roda(itens, {"volume": list(_VOLS)})
    assert itens[0].observations.startswith("⚠ NÃO SOME COM AS DE BAIXO: esta linha parece ser "
                                            "o TOTAL de 2 linha(s)")
    assert [_selo(i) for i in itens] == ["estimado", "estimado", "estimado", "confirmado"]
    assert len(avisos) == 1
    assert logs[-1] == ("motor:selo-do-volume-por-secoes",
                        "volumes=2 casam=2 ja_brancas=0 com_total=1 com_marca=0 com_ressalva=0 "
                        "repetidas=0 provadas=1 liga=1")


def test_job_sem_cad_a_regra_dos_100_roda_como_sempre(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    for indice in (None, {}, {"comprimento": []}):
        itens = _caso()
        avisos, logs = _roda(itens, indice, porta=False)
        assert itens[0].observations.startswith("⚠ NÃO SOME COM AS DE BAIXO")
        assert len(avisos) == 1 and [s for s, _ in logs] == [
            "motor:total-que-nao-e-das-irmas", "motor:pai-e-filho"]


# ── a porta sozinha (engine_rules) ───────────────────────────────────────────

def test_a_linha_com_o_aviso_de_total_nao_sobe_e_e_contada():
    marcada = _corte(obs="⚠ %s: esta linha parece ser o TOTAL de 2 linha(s). %s" % (
        er.MARCA_TOTAL_DAS_PARTES, _F_CORTE))
    r = er.selo_do_volume_por_secoes([marcada, _it("Aterro compactado", 400, _F_ATERRO)], _VOLS)
    assert (r["casam"], r["com_total"], r["com_marca"], r["com_ressalva"], r["repetidas"]) == (
        2, 1, 0, 0, 0)
    assert [p["indice"] for p in r["promovidos"]] == [1]


def test_o_aviso_vale_em_qualquer_lugar_da_observacao():
    # outro passo pode escrever na frente do aviso antes de a porta rodar
    marcada = _corte(obs="⚠ outra nota. ⚠ %s: esta linha parece ser o TOTAL. %s" % (
        er.MARCA_TOTAL_DAS_PARTES, _F_CORTE))
    r = er.selo_do_volume_por_secoes([marcada], _VOLS)
    assert (r["com_total"], r["promovidos"]) == (1, [])


def test_o_aviso_so_e_contado_na_linha_laranja():
    marcada = _corte(obs="⚠ %s. %s" % (er.MARCA_TOTAL_DAS_PARTES, _F_CORTE), selo="verificar")
    r = er.selo_do_volume_por_secoes([marcada], _VOLS)
    assert (r["casam"], r["com_total"], r["promovidos"]) == (1, 0, [])


def test_CONTROLE_sem_o_aviso_a_mesma_linha_sobe():
    r = er.selo_do_volume_por_secoes([_corte()], _VOLS)
    assert (r["com_total"], [p["indice"] for p in r["promovidos"]]) == (0, [0])


def test_a_linha_branca_com_o_aviso_conta_como_ja_branca():
    # a regra dos 100% rebaixa antes; se chegar branca, a porta não mexe
    marcada = _corte(obs="⚠ %s. %s" % (er.MARCA_TOTAL_DAS_PARTES, _F_CORTE),
                     selo=Confidence.CONFIRMADO)
    r = er.selo_do_volume_por_secoes([marcada], _VOLS)
    assert (r["ja_brancas"], r["com_total"], r["promovidos"]) == (1, 0, [])
