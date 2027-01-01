# -*- coding: utf-8 -*-
"""O SELO do volume de corte e de aterro pelas seções transversais.

🩸 31/12/2026 — folha de seções de estrada (job ba56dfbd), com VOLUME_POR_SECOES
ligada: o corte e o aterro saíram com o número certo e em LARANJA. Três coisas
seguravam o selo, nenhuma sobre o número:
  · a chave do selo não prova m³ (`_PROVA_POR_UNIDADE` deixa o volume de fora,
    porque volume era sempre área × espessura lida de texto);
  · a trava de procedência marcou as duas linhas com "extração com ressalva" —
    a ressalva era "unidade suspeita: maior elemento mede mais de 500 m", e uma
    estrada mede; a leitura das seções prova a escala de cada seção;
  · as duas linhas citaram o layer do eixo, e a regra da sobreposição acusou o
    aterro de duplicar o corte.

🔑 VOLUME_DAS_SECOES_LEVA_SELO nasce DESLIGADA. Em 0 nada muda (prompt, marcas e
selo como estavam) e o log `motor:selo-do-volume-por-secoes` conta o alcance.
Em 1: o prompt dá a observação pronta, as duas linhas ficam fora da trava de
procedência (sem a marca) e da sobreposição, e a porta do selo promove.

🪤 A distância entre seções vem da posição ESCRITA no título de cada uma — a
prova não é só geometria, e o motivo gravado na observação diz isso.
🪤 Nomes de layer FICTÍCIOS (repositório público).
"""
import os
import sys
import textwrap
from types import SimpleNamespace

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import dxf_infra as inf  # noqa: E402
import engine_rules as er  # noqa: E402
import main  # noqa: E402

CHAVE = "VOLUME_DAS_SECOES_LEVA_SELO"
_STAGE = "motor:selo-do-volume-por-secoes"
_REG = {"secoes": 6, "provadas": 6, "formato": "estaca", "inicio_m": 0.0, "fim_m": 100.0,
        "extensao_m": 100.0, "passo_m": 20.0, "saltos": 0, "corte_m2": 80.0, "aterro_m2": 20.0,
        "corte_m3": 1500.0, "aterro_m3": 400.0, "hachuras": 7, "fora": 0, "amostras": 0,
        "titulo_duplo": 0, "sem_titulo": 0, "repetidas": 0, "incerteza_corte_m3": 0.0,
        "incerteza_aterro_m3": 0.0, "escala_h": 1.0, "escala_v": 1.0, "liga": 1}
_VOLS = [("corte", 1500.0, "6 seções"), ("aterro", 400.0, "6 seções")]
_F_CORTE = "Fonte: volume pelas seções transversais, CORTE = 1500 m³ (6 seções)"
_F_ATERRO = "Fonte: volume pelas seções transversais, ATERRO = 400 m³ (6 seções)"


# ── o que prova (dxf_infra) ─────────────────────────────────────────────────

def test_a_leitura_fechada_prova_os_dois_volumes():
    assert inf.provas_do_volume_por_secoes(_REG) == _VOLS


@pytest.mark.parametrize("muda", [
    {"liga": 0}, {"provadas": 5}, {"saltos": 1}, {"sem_titulo": 1}, {"titulo_duplo": 1},
    {"secoes": 2, "provadas": 2},
])
def test_CONTROLE_a_leitura_que_nao_fecha_ou_desligada_nao_prova(muda):
    assert inf.provas_do_volume_por_secoes(dict(_REG, **muda)) == []


def test_registro_ausente_nao_prova():
    assert inf.provas_do_volume_por_secoes(None) == []
    assert inf.provas_do_volume_por_secoes({}) == []


def test_volume_zero_nao_prova_nada():
    assert inf.provas_do_volume_por_secoes(dict(_REG, aterro_m3=0.0)) == [
        ("corte", 1500.0, "6 seções")]


def test_a_secao_repetida_prova_ate_meio_por_cento_e_diz_a_folga():
    # 0,5% de 1500 = 7,5
    r = dict(_REG, repetidas=2, incerteza_corte_m3=7.5)
    assert inf.provas_do_volume_por_secoes(r) == [
        ("corte", 1500.0, "6 seções; ± 8 m³"), ("aterro", 400.0, "6 seções")]
    r = dict(_REG, repetidas=2, incerteza_corte_m3=7.6)
    assert inf.provas_do_volume_por_secoes(r) == [("aterro", 400.0, "6 seções")]
    # a folga do ATERRO é a dele: 0,5% de 400 = 2
    r = dict(_REG, repetidas=2, incerteza_aterro_m3=2.1)
    assert inf.provas_do_volume_por_secoes(r) == [("corte", 1500.0, "6 seções")]


def test_CONTROLE_entre_meio_e_um_por_cento_o_prompt_recebe_e_o_selo_nao():
    r = dict(_REG, repetidas=2, incerteza_corte_m3=12.0)
    assert len(inf.linhas_do_volume_por_secoes(r)) == 3
    assert [t for t, _v, _d in inf.provas_do_volume_por_secoes(r)] == ["aterro"]


def test_repetida_sem_a_incerteza_medida_nao_prova():
    r = {k: v for k, v in dict(_REG, repetidas=1).items() if not k.startswith("incerteza")}
    assert inf.provas_do_volume_por_secoes(r) == []


def test_a_frase_pronta():
    assert inf.frase_da_prova_do_volume("corte", 1500.4, 6) == _F_CORTE
    assert inf.frase_da_prova_do_volume("aterro", 400.0, 6, 0.0, 2) == _F_ATERRO
    assert inf.frase_da_prova_do_volume("corte", 1500.0, 6, 7.0, 2) == (
        "Fonte: volume pelas seções transversais, CORTE = 1500 m³ "
        "(6 seções; ± 7 m³, 2 seção(ões) desenhada(s) duas vezes)")


@pytest.mark.parametrize("frase", [
    _F_CORTE, _F_ATERRO, inf.frase_da_prova_do_volume("corte", 1500.0, 6, 7.0, 2)])
def test_a_frase_pronta_nao_tem_palavra_que_o_selo_le_como_duvida(frase):
    assert er.ressalva_do_numero(frase) == ""
    assert er.ressalva_da_peca(frase) == ""
    assert er.marca_de_rebaixamento(frase) == ""
    assert not er._RE_ADOCAO.search(frase)
    assert not main._extract_layer_from_obs(frase)       # e não cita layer
    assert er.prova_do_volume_por_secoes(
        1500 if "CORTE" in frase else 400, "m³", frase, _VOLS)


# ── o prompt ────────────────────────────────────────────────────────────────

def _sem(r, *chaves):
    return {k: v for k, v in r.items() if k not in chaves}


def test_sem_a_chave_o_prompt_e_o_de_sempre():
    de_sempre = inf.linhas_do_volume_por_secoes(_sem(_REG, "selo"))
    assert len(de_sempre) == 3
    assert de_sempre[1] == "  6 seções em 100.00 m: CORTE = 1500 m³; ATERRO = 400 m³"
    assert inf.linhas_do_volume_por_secoes(dict(_REG, selo=0)) == de_sempre
    assert not any("Fonte: volume pelas seções" in ln for ln in de_sempre)


def test_com_a_chave_o_prompt_da_a_observacao_pronta_de_cada_linha():
    linhas = inf.linhas_do_volume_por_secoes(dict(_REG, selo=1))
    assert linhas[:3] == inf.linhas_do_volume_por_secoes(_REG)
    assert len(linhas) == 5
    assert linhas[3].startswith("  → observação da linha de CORTE, copiada como está")
    assert linhas[3].endswith('"%s"' % _F_CORTE)
    assert linhas[4].startswith("  → observação da linha de ATERRO, copiada como está")
    assert linhas[4].endswith('"%s"' % _F_ATERRO)
    assert "sem citar layer" in linhas[3] and "sem acrescentar ressalva" in linhas[3]


def test_a_folga_das_repetidas_vai_na_frase_e_sai_do_resumo():
    r = dict(_REG, repetidas=2, incerteza_corte_m3=7.0, incerteza_aterro_m3=1.0)
    sem = inf.linhas_do_volume_por_secoes(r)
    assert "aparecem duas vezes" in sem[1]                 # CONTROLE: sem a chave fica
    com = inf.linhas_do_volume_por_secoes(dict(r, selo=1))
    assert com[1] == "  6 seções em 100.00 m: CORTE = 1500 m³; ATERRO = 400 m³"
    assert com[3].endswith('(6 seções; ± 7 m³, 2 seção(ões) desenhada(s) duas vezes)"')
    assert com[4].endswith('(6 seções; ± 1 m³, 2 seção(ões) desenhada(s) duas vezes)"')


def test_o_volume_que_nao_prova_nao_ganha_frase_e_a_ressalva_fica_no_resumo():
    r = dict(_REG, repetidas=2, incerteza_corte_m3=12.0, selo=1)
    linhas = inf.linhas_do_volume_por_secoes(r)
    assert len(linhas) == 4
    assert "aparecem duas vezes" in linhas[1]
    assert "linha de ATERRO" in linhas[3] and "CORTE" not in linhas[3].split('"')[1]


def test_com_a_chave_e_volume_zero_so_o_outro_ganha_frase_e_nao_ha_ressalva_pendente():
    r = dict(_REG, aterro_m3=0.0, repetidas=2, incerteza_corte_m3=7.0, selo=1)
    linhas = inf.linhas_do_volume_por_secoes(r)
    assert len(linhas) == 4 and "aparecem duas vezes" not in linhas[1]


def test_a_chave_nao_faz_entrar_a_leitura_que_nao_fecha():
    assert inf.linhas_do_volume_por_secoes(dict(_REG, selo=1, saltos=1)) == []


def test_a_chave_e_lida_no_extrator_e_viaja_no_registro(tmp_path, monkeypatch):
    from test_o_volume_pelas_secoes import _extrai
    monkeypatch.setenv(CHAVE, "1")
    ex = _extrai(tmp_path, monkeypatch, "1")
    assert ex.metadata["volumes_por_secoes"]["selo"] == 1
    p = ex.to_structured_prompt()
    assert _F_CORTE in p and _F_ATERRO in p
    for valor in (None, "0", "", "sim", "true"):
        if valor is None:
            monkeypatch.delenv(CHAVE, raising=False)
        else:
            monkeypatch.setenv(CHAVE, valor)
        ex = _extrai(tmp_path, monkeypatch, "1")
        assert ex.metadata["volumes_por_secoes"]["selo"] == 0
        assert "Fonte: volume pelas seções transversais" not in ex.to_structured_prompt()


def test_com_a_leitura_desligada_a_chave_do_selo_nao_poe_nada_no_prompt(tmp_path, monkeypatch):
    from test_o_volume_pelas_secoes import _extrai
    monkeypatch.setenv(CHAVE, "1")
    ex = _extrai(tmp_path, monkeypatch, "0")
    assert ex.metadata["volumes_por_secoes"]["selo"] == 1
    assert "seções transversais" not in ex.to_structured_prompt().lower()
    assert main._volumes_provados_do_arquivo(ex) == []


# ── a prova da linha (engine_rules) ─────────────────────────────────────────

def test_a_linha_que_cita_as_secoes_e_bate_com_um_volume_tem_prova():
    assert er.prova_do_volume_por_secoes(1500, "m³", _F_CORTE, _VOLS) == (
        "volume de corte pelas seções transversais = 1500 m³ (6 seções; a área de cada seção "
        "medida na hachura, a distância entre seções pela posição escrita em cada uma)")
    assert er.prova_do_volume_por_secoes("400", "M3", _F_ATERRO, _VOLS).startswith(
        "volume de aterro pelas seções transversais = 400 m³ (6 seções;")


def test_a_prova_aceita_o_texto_que_a_ia_escreve_sem_a_frase_pronta():
    obs = "Volume calculado pelo método das seções transversais (semi-soma de áreas)."
    assert er.prova_do_volume_por_secoes(1500, "m³", obs, _VOLS)


@pytest.mark.parametrize("q, unidade, obs", [
    (1500, "m²", _F_CORTE),                                  # não é volume
    (1500, "m", _F_CORTE),
    (1500, "m³", "Volume de escavação conforme memorial."),  # não cita a fonte
    (1500, "m³", "Volume das 6 seções de sapata."),          # "seções" de outra coisa
    (1500, "m³", "Seções tipo do pavimento, 6 seções."),
    (1508, "m³", _F_CORTE),                                  # fora de 0,5%
    (0, "m³", _F_CORTE),
    ("muito", "m³", _F_CORTE),
    (1500, "m³", _F_CORTE + " Valor aproximado."),           # a IA confessa adoção
    (1500, "m³", _F_CORTE + " Empolamento adotado de 25%."),
])
def test_CONTROLE_o_que_nao_tem_prova(q, unidade, obs):
    assert er.prova_do_volume_por_secoes(q, unidade, obs, _VOLS) == ""


def test_a_folga_e_a_da_chave_do_selo():
    assert er.prova_do_volume_por_secoes(1507, "m³", _F_CORTE, _VOLS)     # 0,46%
    assert er.prova_do_volume_por_secoes(1493, "m³", _F_CORTE, _VOLS)


def test_corte_igual_ao_aterro_nao_diz_qual_dos_dois_a_linha_e():
    iguais = [("corte", 900.0, "6 seções"), ("aterro", 900.0, "6 seções")]
    assert er.prova_do_volume_por_secoes(900, "m³", _F_CORTE, iguais) == ""


def test_o_mesmo_volume_em_dois_arquivos_iguais_continua_sendo_um():
    assert er.prova_do_volume_por_secoes(1500, "m³", _F_CORTE, _VOLS + _VOLS)


@pytest.mark.parametrize("volumes", [None, [], [("corte",)], [("corte", "x", "6 seções")]])
def test_sem_volume_provado_ou_com_lista_estranha_nao_ha_prova(volumes):
    assert er.prova_do_volume_por_secoes(1500, "m³", _F_CORTE, volumes) == ""


# ── quem sobe (engine_rules) ────────────────────────────────────────────────

def _it(q=1500, obs=_F_CORTE, selo="estimado", unit="m³", origem="dxf_geom",
        descricao="Escavação em corte"):
    return SimpleNamespace(description=descricao, unit=unit, quantity=q, observations=obs,
                           confidence=selo, origem=origem, discipline="Movimento de Terra")


def _par():
    return [_it(), _it(400, _F_ATERRO, descricao="Aterro compactado")]


def test_as_duas_linhas_laranja_sobem_e_a_funcao_nao_mexe_em_nada():
    itens = _par() + [_it(12, "Fonte: layer 'REDE-A' = 12,00 m", unit="m")]
    antes = [dict(vars(i)) for i in itens]
    r = er.selo_do_volume_por_secoes(itens, _VOLS)
    assert [dict(vars(i)) for i in itens] == antes
    assert (r["casam"], r["ja_brancas"], r["com_marca"], r["com_ressalva"], r["repetidas"]) == (
        2, 0, 0, 0, 0)
    assert [(p["indice"], p["unidade"], p["descricao"]) for p in r["promovidos"]] == [
        (0, "m³", "Escavação em corte"), (1, "m³", "Aterro compactado")]
    assert r["promovidos"][0]["motivo"].startswith("volume de corte pelas seções")
    assert r["promovidos"][1]["motivo"].startswith("volume de aterro pelas seções")


def test_aceita_item_em_dicionario():
    itens = [{"description": "Corte", "unit": "m³", "quantity": 1500, "observations": _F_CORTE,
              "confidence": "estimado", "origem": "dxf_geom"}]
    assert len(er.selo_do_volume_por_secoes(itens, _VOLS)["promovidos"]) == 1


def test_CONTROLE_linha_de_pdf_ou_sem_numero_nem_entra_na_conta():
    itens = [_it(origem="vision_pdf"), _it(0), _it("x")]
    r = er.selo_do_volume_por_secoes(itens, _VOLS)
    assert r["casam"] == 0 and r["promovidos"] == []


def test_a_linha_que_ja_esta_branca_fica_como_esta():
    r = er.selo_do_volume_por_secoes([_it(selo="confirmado")], _VOLS)
    assert (r["casam"], r["ja_brancas"], r["promovidos"]) == (1, 1, [])


def test_selo_que_nao_e_estimado_nem_confirmado_nao_sobe():
    r = er.selo_do_volume_por_secoes([_it(selo="verificar")], _VOLS)
    assert (r["casam"], r["ja_brancas"], r["com_marca"], r["promovidos"]) == (1, 0, 0, [])


def test_a_marca_de_rebaixamento_segura_a_linha():
    obs = _F_CORTE + " | %s (estéril/unidade/xref) — quantidade não confirmada" % (
        er.MARCA_EXTRACAO_COM_RESSALVA)
    r = er.selo_do_volume_por_secoes([_it(obs=obs)], _VOLS)
    assert (r["casam"], r["com_marca"], r["promovidos"]) == (1, 1, [])


@pytest.mark.parametrize("duvida", [
    " | ⚠ Possível sobreposição: outro item (400.0 m³) compartilha o mesmo layer 'EIXO-A'.",
    " Margem de variação por 2 seções duplicadas no desenho.",
    " Confirmar a escala das seções.",
])
def test_a_duvida_do_numero_na_observacao_segura_a_linha(duvida):
    r = er.selo_do_volume_por_secoes([_it(obs=_F_CORTE + duvida)], _VOLS)
    assert (r["casam"], r["com_ressalva"], r["promovidos"]) == (1, 1, [])


def test_um_volume_uma_linha_o_total_repetido_em_duas_nao_sobe():
    itens = [_it(descricao="Escavação de 1ª categoria"),
             _it(descricao="Escavação de 2ª categoria"),
             _it(400, _F_ATERRO, descricao="Aterro")]
    r = er.selo_do_volume_por_secoes(itens, _VOLS)
    assert r["repetidas"] == 2
    assert [p["indice"] for p in r["promovidos"]] == [2]


def test_a_copia_branca_do_mesmo_volume_tambem_segura_a_laranja():
    r = er.selo_do_volume_por_secoes([_it(selo="confirmado"), _it()], _VOLS)
    assert (r["ja_brancas"], r["repetidas"], r["promovidos"]) == (1, 1, [])


def test_a_copia_com_marca_tambem_conta_como_repeticao():
    marcada = _it(obs=_F_CORTE + " | " + er.MARCA_EXTRACAO_COM_RESSALVA)
    r = er.selo_do_volume_por_secoes([marcada, _it()], _VOLS)
    assert (r["com_marca"], r["repetidas"], r["promovidos"]) == (1, 1, [])


def test_sem_volume_provado_ninguem_sobe():
    r = er.selo_do_volume_por_secoes(_par(), [])
    assert r["casam"] == 0 and r["promovidos"] == []
    assert er.selo_do_volume_por_secoes(None, _VOLS)["promovidos"] == []


def test_CONTROLE_a_chave_do_selo_da_geometria_continua_sem_provar_volume():
    indice = {"comprimento": [("EIXO-A", 1500.0)], "area": [("EIXO-A", 1500.0)],
              "contagem": [], "volume": list(_VOLS)}
    itens = [_it(obs="Fonte: layer 'EIXO-A' = 1500,00 m³ pelas seções transversais")]
    assert er.selo_com_prova_da_geometria(itens, indice) == []


# ── os volumes do arquivo e a ressalva (main) ───────────────────────────────

def _ex(**md):
    return SimpleNamespace(metadata=dict({"volumes_por_secoes": dict(_REG)}, **md))


def test_a_ressalva_de_escala_do_arquivo_nao_tira_a_prova():
    assert main._volumes_provados_do_arquivo(_ex()) == _VOLS
    for chave in ("unidade_suspeita", "alerta_unidade", "escala_por_vista"):
        assert main._volumes_provados_do_arquivo(_ex(**{chave: True})) == _VOLS


@pytest.mark.parametrize("chave", ["extracao_esteril", "xref_nao_resolvido"])
def test_a_extracao_esteril_e_o_xref_tiram_a_prova(chave):
    assert main._volumes_provados_do_arquivo(_ex(**{chave: True})) == []


def test_arquivo_sem_a_leitura_ou_estranho_nao_tem_volume_provado():
    assert main._volumes_provados_do_arquivo(SimpleNamespace(metadata=None)) == []
    assert main._volumes_provados_do_arquivo(SimpleNamespace(metadata={})) == []
    assert main._volumes_provados_do_arquivo(None) == []
    assert main._volumes_provados_do_arquivo(
        SimpleNamespace(metadata={"volumes_por_secoes": "x"})) == []


# ── a trava de procedência ──────────────────────────────────────────────────

_DADO = {"quantity": 1500, "unit": "m³", "observations": _F_CORTE}


def test_com_a_chave_em_0_a_trava_marca_como_sempre(monkeypatch):
    for valor in (None, "0", "", "sim"):
        if valor is None:
            monkeypatch.delenv(CHAVE, raising=False)
        else:
            monkeypatch.setenv(CHAVE, valor)
        assert main._volume_das_secoes_sem_marca("jobteste", _ex(), dict(_DADO)) is False


def test_com_a_chave_em_1_o_volume_provado_fica_sem_a_marca(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    assert main._volume_das_secoes_sem_marca("jobteste", _ex(unidade_suspeita=True), dict(_DADO))


@pytest.mark.parametrize("dado, md", [
    (dict(_DADO, quantity=1600), {}),                         # outro número
    (dict(_DADO, unit="m²"), {}),
    (dict(_DADO, observations="Volume conforme memorial"), {}),
    (_DADO, {"xref_nao_resolvido": True}),                    # ressalva que vale
    (_DADO, {"volumes_por_secoes": dict(_REG, liga=0)}),
    (_DADO, {"volumes_por_secoes": dict(_REG, saltos=1)}),
])
def test_CONTROLE_com_a_chave_em_1_o_resto_continua_marcado(monkeypatch, dado, md):
    monkeypatch.setenv(CHAVE, "1")
    assert main._volume_das_secoes_sem_marca("jobteste", _ex(**md), dict(dado)) is False


def test_a_avaliacao_liga_a_chave_so_no_filhote(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evteste1", {CHAVE: "1"})
    assert main._volume_das_secoes_sem_marca("evteste1", _ex(), dict(_DADO))
    assert main._volume_das_secoes_sem_marca("jobteste", _ex(), dict(_DADO)) is False


def test_a_trava_chama_a_excecao_no_lugar_certo():
    from _corpo import fonte
    src = fonte("main.py")
    trecho = ('                                if _ressalva_atinge and conf == "confirmado" '
              'and not _e_kg_quadro:\n'
              '                                    conf = "estimado"\n')
    i = src.index(trecho)
    resto = src[i + len(trecho):i + len(trecho) + 600]
    assert ('if not _volume_das_secoes_sem_marca(job_id, extraction, item_data):\n'
            '                                        item_data["_procedencia_rebaixada"] = True'
            ) in resto
    # a linha fica ESTIMADA de qualquer jeito: só a marca muda
    assert src.count('item_data["_procedencia_rebaixada"] = True') == 1


def test_o_indice_recebe_os_volumes_fora_do_se_da_ressalva_de_escala():
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index('if not _caveat_atinge_unidade(extraction.metadata, "m"):')
    j = src.index("_vols_ig = _volumes_provados_do_arquivo(extraction)", i)
    linha = src[src.rindex("\n", 0, j) + 1:j]
    se = src[src.rindex("\n", 0, i) + 1:i]
    assert len(linha) == len(se)          # mesmo recuo do `if`: não está dentro dele
    assert '_indice_geom.setdefault("volume", []).extend(_vols_ig)' in src[j:j + 200]


# ── a regra da sobreposição ─────────────────────────────────────────────────

def _cita(q, descricao, obs_extra=""):
    return SimpleNamespace(
        description=descricao, unit="m³", quantity=q, confidence="estimado",
        origem="dxf_geom",
        observations="Fonte: volume pelas seções transversais sobre o layer 'EIXO-GERAL'"
                     + obs_extra)


def test_CONTROLE_sem_a_chave_o_aterro_e_acusado_de_duplicar_o_corte(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    assert main._fora_da_sobreposicao("jobteste", _VOLS) is None
    itens = [_cita(1500, "Corte"), _cita(400, "Aterro")]
    main._apply_post_consolidation_rules(itens)
    assert "Possível sobreposição" in itens[1].observations


def test_com_a_chave_corte_e_aterro_ficam_fora_da_sobreposicao(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    fora = main._fora_da_sobreposicao("jobteste", _VOLS)
    itens = [_cita(1500, "Corte"), _cita(400, "Aterro")]
    antes = [i.observations for i in itens]
    _itens, n = main._apply_post_consolidation_rules(itens, fora=fora)
    assert [i.observations for i in itens] == antes and n == 0


def test_com_a_chave_as_outras_linhas_do_mesmo_layer_continuam_na_regra(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    fora = main._fora_da_sobreposicao("jobteste", _VOLS)
    itens = [_cita(1500, "Corte"), _cita(400, "Aterro"),
             _cita(900, "Remoção de solo mole"), _cita(300, "Camada drenante")]
    main._apply_post_consolidation_rules(itens, fora=fora)
    assert "sobreposição" not in itens[0].observations
    assert "sobreposição" not in itens[1].observations
    assert "outros itens m² do mesmo layer 'EIXO-GERAL'" in itens[2].observations
    assert "Possível sobreposição: outro item (900.0 m³)" in itens[3].observations


def test_sem_volume_provado_ou_sem_a_chave_ninguem_fica_de_fora(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    assert main._fora_da_sobreposicao("jobteste", []) is None
    assert main._fora_da_sobreposicao("jobteste", None) is None
    monkeypatch.setenv(CHAVE, "0")
    assert main._fora_da_sobreposicao("jobteste", _VOLS) is None


def _chamada_da_sobreposicao(indice, job_id="jobteste"):
    """Recorta e EXECUTA a chamada da regra 🅑 no `process_job`."""
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("        # 31/12: 🔑 VOLUME_DAS_SECOES_LEVA_SELO — em 1, corte e aterro do volume\n")
    fim = src.index("registro=_reg_sob, **_kw_sob)\n", i) + len("registro=_reg_sob, **_kw_sob)\n")
    visto = {}

    def _regra(itens, **kw):
        visto.update(kw)
        return itens, 0
    ns = {"all_items": [], "job_id": job_id, "_liga_sob": False, "_reg_sob": {},
          "_fora_da_sobreposicao": main._fora_da_sobreposicao,
          "_apply_post_consolidation_rules": _regra}
    if indice is not None:
        ns["_indice_geom"] = indice
    exec(compile(textwrap.dedent(src[i:fim]), "chamada-da-sobreposicao", "exec"), ns)
    return visto


def test_no_process_job_a_chave_em_0_chama_a_regra_como_sempre(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    assert _chamada_da_sobreposicao({"volume": list(_VOLS)}) == {
        "layer_inteiro": False, "registro": {}}


def test_no_process_job_a_chave_em_1_passa_quem_fica_de_fora(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    visto = _chamada_da_sobreposicao({"volume": list(_VOLS)})
    assert visto["fora"](_cita(1500, "Corte")) and not visto["fora"](_cita(900, "Outro"))
    # job sem CAD (não há índice) e índice sem volume: a chamada de sempre
    assert "fora" not in _chamada_da_sobreposicao(None)
    assert "fora" not in _chamada_da_sobreposicao({"comprimento": []})


# ── a porta do selo, no process_job ─────────────────────────────────────────

def _porta(itens, indice, quebra=False, job_id="jobteste"):
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("        # 31/12/2026 — O SELO DO VOLUME PELAS SEÇÕES (ver\n")
    fim = src.index("        # 🔑 A TABELA IMPRESSA (22/09/2026)", i)
    linhas = src[i:fim].splitlines()
    while linhas and (not linhas[-1].strip() or linhas[-1].strip().startswith("# ──")):
        linhas.pop()
    logs = []
    ns = {"all_items": itens, "job_id": job_id, "_chave_do_job": main._chave_do_job,
          "_selo_medido_com_prova": main._selo_medido_com_prova,
          "_log_error": lambda stage, msg, job=None, **kw: logs.append((stage, msg, job, kw))}
    if indice is not None:
        ns["_indice_geom"] = indice
    if quebra:
        import builtins
        real = builtins.__import__

        def _imp(nome, *a, **k):
            if nome == "engine_rules":
                raise RuntimeError("boom")
            return real(nome, *a, **k)
        ns["__builtins__"] = dict(vars(builtins), __import__=_imp)
    exec(compile(textwrap.dedent("\n".join(linhas) + "\n"), "porta-do-volume", "exec"), ns)
    return logs


def _selo(it):
    return str(getattr(it.confidence, "value", it.confidence))


def test_com_a_chave_em_0_a_porta_so_conta(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    itens = _par()
    logs = _porta(itens, {"volume": list(_VOLS)})
    assert [_selo(i) for i in itens] == ["estimado", "estimado"]
    assert [i.observations for i in itens] == [_F_CORTE, _F_ATERRO]
    assert logs == [(_STAGE, "volumes=2 casam=2 ja_brancas=0 com_total=0 com_marca=0 "
                             "com_ressalva=0 repetidas=0 provadas=2 liga=0", "jobteste",
                     {"severity": "info"})]


@pytest.mark.parametrize("valor", ["0", "2", "sim", "true", "on"])
def test_so_o_valor_1_liga_a_porta(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    itens = _par()
    logs = _porta(itens, {"volume": list(_VOLS)})
    assert [_selo(i) for i in itens] == ["estimado", "estimado"]
    assert [i.observations for i in itens] == [_F_CORTE, _F_ATERRO]
    assert logs[0][1].endswith("provadas=2 liga=0")


def test_com_a_chave_em_1_as_duas_linhas_ganham_o_selo_pela_porta(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    itens = _par() + [_it(900, "Fonte: volume pelas seções transversais, outro")]
    logs = _porta(itens, {"volume": list(_VOLS)})
    assert [_selo(i) for i in itens] == ["confirmado", "confirmado", "estimado"]
    assert itens[0].observations == (
        "✓ MEDIDO — volume de corte pelas seções transversais = 1500 m³ (6 seções; a área de "
        "cada seção medida na hachura, a distância entre seções pela posição escrita em cada "
        "uma). " + _F_CORTE)
    assert itens[1].observations.startswith(
        er.PREFIXO_SELO_DA_CHAVE + "volume de aterro pelas seções transversais = 400 m³")
    assert er.promovida_por_uma_porta(itens[0].observations)
    assert itens[2].observations == "Fonte: volume pelas seções transversais, outro"
    assert logs[0][1].endswith("provadas=2 liga=1")


def test_com_a_chave_em_1_a_linha_com_marca_continua_laranja(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    marcada = _it(obs=_F_CORTE + " | " + er.MARCA_EXTRACAO_COM_RESSALVA)
    logs = _porta([marcada], {"volume": list(_VOLS)})
    assert _selo(marcada) == "estimado" and not marcada.observations.startswith("✓")
    assert ("casam=1 ja_brancas=0 com_total=0 com_marca=1 com_ressalva=0 repetidas=0 "
            "provadas=0 liga=1") in logs[0][1]


def test_sem_volume_provado_a_porta_nao_roda_nem_grava_log(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    for indice in (None, {}, {"volume": []}, {"comprimento": [("EIXO-A", 1500.0)]}):
        itens = _par()
        assert _porta(itens, indice) == []
        assert [_selo(i) for i in itens] == ["estimado", "estimado"]


def test_a_porta_que_falha_nao_derruba_o_job_e_deixa_dito(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    itens = _par()
    logs = _porta(itens, {"volume": list(_VOLS)}, quebra=True)
    assert [_selo(i) for i in itens] == ["estimado", "estimado"]
    assert logs == [(_STAGE, "FALHOU: boom", "jobteste", {"severity": "warning"})]


def test_a_chave_e_avaliavel_e_o_log_e_de_diagnostico():
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert _STAGE in main._STAGES_DIAGNOSTICO
