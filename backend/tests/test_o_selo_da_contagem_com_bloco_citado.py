# -*- coding: utf-8 -*-
"""O selo da contagem com o bloco fonte citado no mesmo número
(chave CONTAGEM_COM_BLOCO_CITADO_LEVA_SELO, nasce desligada).

🩸 02/01/2027: 29 contagens de um DWG, todas laranja, 10 delas citando o bloco
que o motor contou com exatamente aquele número. A chave do selo não promove
contagem desde 23/09 (bastava o número bater com QUALQUER bloco, e inteiro
pequeno sempre bate). Aqui a prova é o par: o bloco FONTE da linha e o número.

🔑 Estes testes rodam a REGRA e a PORTA do `process_job` (o trecho de verdade,
recortado do fonte): desligada, ninguém sobe e o log conta; ligada, só sobe
quem passa em todas as travas — e cada trava tem o seu lado que segura.
"""
import os
import sys
import textwrap
from types import SimpleNamespace

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)
sys.path.insert(0, _AQUI)

import engine_rules as er  # noqa: E402
import main  # noqa: E402

CHAVE = "CONTAGEM_COM_BLOCO_CITADO_LEVA_SELO"
_STAGE = "motor:selo-da-contagem-com-bloco"
_IDX = {"contagem": [("LUMINARIA EMBUTIR", 12), ("TOMADA BAIXA", 7), ("TOMADA", 30),
                     ("PORTA P1", 2), ("AB", 9), ("COTA NIVEL", 5), ("CADEIRA", 4)],
        "comprimento": [], "area": []}
_OBS = "Fonte: 12 INSERTs do bloco 'LUMINARIA EMBUTIR' no layer de iluminação."


def _it(q=12, obs=_OBS, selo="estimado", unit="un", origem="dxf_geom", desc="Luminária de embutir"):
    return SimpleNamespace(quantity=q, unit=unit, observations=obs, confidence=selo,
                           origem=origem, description=desc)


def _r(itens, idx=None):
    return er.selo_da_contagem_com_bloco_citado(itens, _IDX if idx is None else idx)


# ══════════════════════════════════════════════════════════════════════════
#  1. A regra
# ══════════════════════════════════════════════════════════════════════════
def test_a_linha_laranja_com_o_bloco_fonte_no_mesmo_numero_sobe_e_nada_e_alterado():
    it = _it()
    r = _r([it])
    assert r["promovidos"] == [{"indice": 0, "descricao": "Luminária de embutir", "unidade": "un",
                                "motivo": "contagem do bloco 'LUMINARIA EMBUTIR' = 12",
                                "diz_estimado": False}]
    assert (r["linhas"], r["laranjas"], r["citam_bloco"], r["provadas"]) == (1, 1, 1, 1)
    assert it.confidence == "estimado" and it.observations == _OBS, "a regra não mexe no item"


def test_aceita_item_em_dicionario():
    r = _r([{"quantity": 12, "unit": "un", "observations": _OBS, "confidence": "estimado",
             "origem": "dxf_geom", "description": "Luminária"}])
    assert len(r["promovidos"]) == 1


@pytest.mark.parametrize("muda, contador", [
    (dict(q=13), "outro_numero"),                                   # o bloco tem 12
    (dict(q=2, obs="Fonte: 2 INSERTs do bloco 'PORTA P1'."), "ate_2"),
    (dict(q=9, obs="Fonte: 9 INSERTs do bloco 'AB'."), "nome_curto"),
    (dict(q=5, obs="Fonte: 5 INSERTs do bloco 'COTA NIVEL'."), "anotacao"),
    (dict(obs=_OBS + " ⚠ %s: esta linha parece ser o TOTAL." % er.MARCA_TOTAL_DAS_PARTES), "com_total"),
    (dict(obs="Fonte: 12 INSERTs do bloco 'PLAFON REVIT (tipo 1)'. O bloco 'LUMINARIA EMBUTIR' "
              "também tem 12."), "outra_antes"),
    (dict(obs="Fonte: 12 INSERTs do bloco 'NAO EXISTE NO ARQUIVO'."), "sem_fonte"),
    (dict(obs=_OBS + " Plantas sobrepostas no modelo: pode estar multiplicado."), "com_marca"),
    (dict(obs=_OBS + " " + er.MARCA_QUANTIDADE_RECUPERADA), "com_marca"),
    (dict(obs=_OBS + " " + er.MARCA_ESCALA_DIVERGENTE), "com_marca"),
    (dict(obs=_OBS + " " + er.MARCAS_DE_REBAIXAMENTO[0]), "com_marca"),
    # 🩸 02/01: a identidade da linha é só o nome do bloco — a contagem prova N, não O QUÊ
    (dict(desc="Bloco genérico COD000 — elemento não identificado"), "sem_identidade"),
    (dict(obs="⚠ A CONTAGEM é do desenho, mas não sabemos o que é este elemento. " + _OBS),
     "sem_identidade"),
    (dict(obs=er.MARCA_IDENTIDADE_PALPITE + " — confirme antes de usar. " + _OBS), "com_marca"),
    (dict(obs=_OBS + " Identificado pelo nome do bloco 'LUMINARIA EMBUTIR'; o nome do bloco "
              "sugere luminária, não há legenda."), "sem_identidade"),
])
def test_CONTROLE_cada_trava_segura_a_linha_e_conta(muda, contador):
    r = _r([_it(**muda)])
    assert r["promovidos"] == [] and r[contador] == 1, r


@pytest.mark.parametrize("muda", [
    dict(origem="pdf"), dict(origem=""), dict(unit="m"), dict(unit="m²"), dict(q=0),
    dict(q=12.5), dict(q="x"), dict(selo="confirmado"), dict(selo="verificar"),
    dict(obs="Contagem de luminárias na planta: 12."),             # não cita bloco
])
def test_CONTROLE_quem_nem_entra_na_conta(muda):
    assert _r([_it(**muda)])["promovidos"] == []


def test_a_frase_da_trava_e_a_que_o_rebaixamento_escreve():
    """A trava procura a frase que `rebaixar_itens_sem_identidade` grava: se
    a frase mudar lá, este guarda cai antes de a regra voltar a promover."""
    item = _it(desc="Bloco genérico COD000 — elemento não identificado", selo="confirmado")
    assert main.rebaixar_itens_sem_identidade([item]) == 1
    assert er._FRASE_NAO_SABEMOS_O_QUE_E in item.observations
    r = _r([item])
    assert r["promovidos"] == [] and r["sem_identidade"] == 1


def test_o_numero_minimo_e_tres():
    assert er.CONTAGEM_MINIMA_COM_SELO == 3
    tres = _it(q=3, obs="Fonte: 3 INSERTs do bloco 'MESA REUNIAO'.")
    assert len(_r([tres], {"contagem": [("MESA REUNIAO", 3)]})["promovidos"]) == 1


def test_sem_fonte_dita_vale_o_primeiro_bloco_citado():
    r = _r([_it(q=7, obs="7 INSERTs do bloco 'TOMADA BAIXA' contados no pavimento.")])
    assert r["promovidos"][0]["motivo"] == "contagem do bloco 'TOMADA BAIXA' = 7"


def test_o_nome_mais_longo_ganha_do_nome_que_mora_dentro_dele():
    """'TOMADA' (30) mora dentro de 'TOMADA BAIXA' (7): a linha de 30 que cita
    'TOMADA BAIXA' não tem prova."""
    r = _r([_it(q=30, obs="Fonte: 30 INSERTs do bloco 'TOMADA BAIXA'.")])
    assert r["promovidos"] == [] and r["outro_numero"] == 1


def test_outro_bloco_citado_DEPOIS_da_fonte_e_comparacao_e_nao_segura():
    r = _r([_it(obs=_OBS + " O bloco 'CADEIRA' (4 inserções) é mobiliário e ficou de fora.")])
    assert len(r["promovidos"]) == 1 and r["outra_antes"] == 0


def test_bloco_citado_antes_da_palavra_fonte_nao_conta_como_citado_antes():
    """A procura parte de "Fonte:", como em `bloco_fonte_da_linha`."""
    r = _r([_it(obs="O bloco 'CADEIRA' aparece na planta. " + _OBS)])
    assert len(r["promovidos"]) == 1


def test_um_bloco_um_numero_uma_linha():
    a, b = _it(desc="Luminária sala"), _it(desc="Luminária copa")
    r = _r([a, b])
    assert r["promovidos"] == [] and r["repetidas"] == 2 and r["provadas"] == 2


@pytest.mark.parametrize("copia", [dict(selo="confirmado"),
                                   dict(obs=_OBS + " " + er.MARCAS_DE_REBAIXAMENTO[0])])
def test_a_copia_branca_ou_com_marca_tambem_segura_a_laranja(copia):
    r = _r([_it(), _it(**copia)])
    assert r["promovidos"] == [] and r["repetidas"] == 1


def test_a_linha_que_so_nomeia_o_bloco_com_o_mesmo_numero_nao_sobe_e_segura_a_outra():
    """Sem a palavra "bloco" a linha não tem prova — mas é cópia provável da
    que tem: na dúvida, nenhuma das duas."""
    solta = _it(obs="12 peças LUMINARIA EMBUTIR levantadas na planta do pavimento.")
    r = _r([_it(), solta])
    assert r["promovidos"] == [] and r["repetidas"] == 1 and r["citam_bloco"] == 1
    assert _r([solta])["promovidos"] == []                       # sozinha também não sobe
    assert len(_r([_it(), _it(q=12, obs="12 cadeiras na sala.")])["promovidos"]) == 1   # CONTROLE


def test_CONTROLE_o_mesmo_bloco_com_outro_numero_nao_e_repeticao():
    r = _r([_it(), _it(q=7, obs="Fonte: 7 INSERTs do bloco 'TOMADA BAIXA'.")])
    assert [p["indice"] for p in r["promovidos"]] == [0, 1]


def test_o_bloco_contado_em_dois_arquivos_vale_com_qualquer_dos_dois_numeros():
    idx = {"contagem": [("LUMINARIA EMBUTIR", 12), ("LUMINARIA EMBUTIR", 20)]}
    assert len(_r([_it()], idx)["promovidos"]) == 1
    assert len(_r([_it(q=20, obs="Fonte: 20 INSERTs do bloco 'LUMINARIA EMBUTIR'.")], idx)["promovidos"]) == 1
    assert _r([_it(q=32, obs="Fonte: 32 INSERTs do bloco 'LUMINARIA EMBUTIR'.")], idx)["promovidos"] == []


@pytest.mark.parametrize("nota, esperado", [
    ("Estimado conforme benchmark de contagem visual. " + _OBS, True),
    (_OBS + " Quantidade estimada.", True),
    (_OBS, False),
])
def test_a_nota_que_diz_estimado_nao_segura_mas_avisa_a_porta(nota, esperado):
    (p,) = _r([_it(obs=nota)])["promovidos"]
    assert p["diz_estimado"] is esperado


@pytest.mark.parametrize("idx", [None, {}, {"contagem": []}, {"contagem": None},
                                 {"contagem": [("LUMINARIA EMBUTIR", "x")]}])
def test_sem_bloco_contado_ninguem_sobe(idx):
    assert er.selo_da_contagem_com_bloco_citado([_it()], idx)["promovidos"] == []


def test_a_conta_das_provadas_e_a_mesma_do_contador_em_sombra():
    itens = [_it(), _it(q=2, obs="Fonte: 2 INSERTs do bloco 'PORTA P1'."),
             _it(q=9, obs="Fonte: 9 INSERTs do bloco 'AB'."), _it(q=13),
             _it(q=7, obs="Fonte: 7 INSERTs do bloco 'TOMADA BAIXA'.", selo="confirmado"),
             _it(obs=_OBS + " Plantas sobrepostas: pode estar multiplicado.")]
    novo, sombra = _r(itens), er.contagem_com_bloco_citado(itens, _IDX)
    for a, b in (("linhas", "linhas"), ("laranjas", "laranjas"), ("com_marca", "com_marca"),
                 ("citam_bloco", "citam_bloco"), ("provadas", "provadas"),
                 ("outro_numero", "outro_numero"), ("sem_fonte", "sem_fonte"),
                 ("ate_2", "provadas_ate_2")):
        assert novo[a] == sombra[b], (a, novo[a], sombra[b])


def test_CONTROLE_a_chave_do_selo_da_geometria_continua_sem_provar_contagem():
    assert er.selo_com_prova_da_geometria([_it()], _IDX) == []


# ══════════════════════════════════════════════════════════════════════════
#  2. A porta, no process_job
# ══════════════════════════════════════════════════════════════════════════
def _porta(itens, indice, quebra=False, job_id="jobteste"):
    from _corpo import fonte
    src = fonte("main.py")
    i = src.index("        # 02/01/2027 — O SELO DA CONTAGEM COM O BLOCO CITADO (ver\n")
    fim = src.index("        # 31/12/2026 — O SELO DO VOLUME PELAS SEÇÕES (ver\n", i)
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
    exec(compile(textwrap.dedent(src[i:fim]), "porta-da-contagem", "exec"), ns)
    return logs


def _selo(it):
    return str(getattr(it.confidence, "value", it.confidence))


def test_desligada_ninguem_sobe_e_o_log_conta(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    it = _it()
    ((stage, msg, job, kw),) = _porta([it], _IDX)
    assert _selo(it) == "estimado" and it.observations == _OBS
    assert stage == _STAGE and job == "jobteste" and kw == {"severity": "info"}
    assert "provadas=1" in msg and "promoveria=1" in msg and msg.endswith("liga=0")


@pytest.mark.parametrize("valor", ["0", "", "true", "2"])
def test_so_o_1_liga(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    it = _it()
    _porta([it], _IDX)
    assert _selo(it) == "estimado"


def test_ligada_a_linha_sobe_pela_porta_com_o_rastro(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    it, outra = _it(), _it(q=13)
    ((_, msg, _, _),) = _porta([it, outra], _IDX)
    assert _selo(it) == "confirmado" and _selo(outra) == "estimado"
    assert it.observations == (
        er.PREFIXO_SELO_DA_CHAVE + "contagem do bloco 'LUMINARIA EMBUTIR' = 12 "
        "(conferido contra os blocos contados no arquivo). " + _OBS)
    assert outra.observations == _OBS
    assert "promoveria=1" in msg and "outro_numero=1" in msg and msg.endswith("liga=1")


def test_ligada_a_nota_que_diz_estimado_ganha_o_aviso_de_que_e_anterior(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    nota = "Estimado conforme benchmark de contagem visual. " + _OBS
    it = _it(obs=nota)
    ((_, msg, _, _),) = _porta([it], _IDX)
    assert _selo(it) == "confirmado"
    assert it.observations.startswith(
        er.PREFIXO_SELO_DA_CHAVE + "contagem do bloco 'LUMINARIA EMBUTIR' = 12 (conferido contra "
        "os blocos contados no arquivo; a nota a seguir é anterior a esta conferência). ")
    assert it.observations.endswith(nota) and "diz_estimado=1" in msg


def test_o_rastro_nao_tem_palavra_que_o_selo_le_como_duvida():
    frase = ("contagem do bloco 'LUMINARIA EMBUTIR' = 12 (conferido contra os blocos contados "
             "no arquivo; a nota a seguir é anterior a esta conferência). ")
    assert not er.ressalva_do_numero(frase) and not er.marca_de_rebaixamento(frase)
    assert not er.ressalva_da_peca(frase)


@pytest.mark.parametrize("indice", [None, {}, {"contagem": []}, {"comprimento": [("X", 1.0)]}])
def test_job_sem_cad_ou_sem_bloco_contado_nao_roda_nem_loga(monkeypatch, indice):
    monkeypatch.setenv(CHAVE, "1")
    it = _it()
    assert _porta([it], indice) == [] and _selo(it) == "estimado"


def test_a_porta_que_quebra_nao_derruba_o_job_e_avisa(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    it = _it()
    ((stage, msg, _, kw),) = _porta([it], _IDX, quebra=True)
    assert stage == _STAGE and msg.startswith("FALHOU: ") and kw == {"severity": "warning"}
    assert _selo(it) == "estimado"


def test_a_chave_por_avaliacao_liga_so_no_filhote(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.setattr(main, "_CHAVES_DA_AVALIACAO", {"ev0a1b2c": {CHAVE: "1"}})
    a, b = _it(), _it()
    _porta([a], _IDX, job_id="ev0a1b2c")
    _porta([b], _IDX, job_id="a1b2c3d4")
    assert _selo(a) == "confirmado" and _selo(b) == "estimado"


# ══════════════════════════════════════════════════════════════════════════
#  3. A chave, a etapa e a ordem
# ══════════════════════════════════════════════════════════════════════════
def test_a_chave_e_avaliavel_e_a_etapa_e_de_diagnostico():
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert _STAGE in main._STAGES_DIAGNOSTICO


def test_a_porta_vem_depois_da_chave_do_selo_e_antes_do_selo_do_volume():
    from _corpo import fonte
    src = fonte("main.py")
    chave = src.index("_chave_selo(all_items, _idx_selo)")
    porta = src.index("        # 02/01/2027 — O SELO DA CONTAGEM COM O BLOCO CITADO (ver\n")
    volume = src.index("        # 31/12/2026 — O SELO DO VOLUME PELAS SEÇÕES (ver\n")
    sombra = src.index('"motor:contagem-com-bloco-citado"', volume)
    assert chave < porta < volume < sombra
