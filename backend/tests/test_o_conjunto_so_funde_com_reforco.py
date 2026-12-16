# -*- coding: utf-8 -*-
"""O conjunto (cj) só funde por família com o reforço que a unidade já pede.

🩸 16/12/2026 (job 3da2ce58) — projeto de incêndio em PDF. A planilha trouxe
"Conjunto motobomba de incêndio — 2 variantes consolidadas", 2 cj, e a própria
observação dizia de onde veio: 1 conjunto de mangueira do hidrante de passeio +
1 conjunto motobomba. A passada 3 do consolidador agrupa por (disciplina,
primeiro substantivo, unidade); em "Conjunto de X" o substantivo é a palavra
"conjunto", e para `cj` bastavam 2 linhas no mesmo balde — a unidade (`un`) pede
3+ linhas E a mesma abertura, ou marca de legenda.

📏 Medido no banco (90 dias, projetos de cliente): 31 linhas de conjunto
consolidadas assim em 22 projetos. Remontando as 28 do formato novo com a função
de verdade: as 28 voltam a fundir hoje; 13 não têm reforço (até 16, contando as
três em que a marca saiu da citação) — câmaras frias de usos diferentes, válvula
de retenção + motobomba, conexões de dois materiais.
🪤 O que esta regra NÃO separa: conjuntos de mesma abertura com TAG diferente
(seis fan coils de modelos diferentes seguem numa linha) — é guarda de atributo,
outro conserto.

🛑 Nasce em registro: sem a chave CONJUNTO_SO_FUNDE_COM_REFORCO a fusão segue
igual e o grupo sem reforço só é contado em `motor:conjunto-sem-reforco`.

Estes guardas CHAMAM `_consolidate_items`.
"""
import ast
import inspect
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402
from main import _consolidate_items, _resumo_de_conjuntos_sem_reforco  # noqa: E402
from models import BudgetItem, Confidence  # noqa: E402

_DISC = "Incêndio e Segurança"
_MANGUEIRA = ("Conjunto de mangueira de incêndio — mangueira 15m com esguicho, suporte "
              "e abrigo — para hidrante de passeio")
_MOTOBOMBA = ("Conjunto motobomba de incêndio — bomba centrífuga com motor elétrico "
              "para pressurização do sistema de hidrantes")


def mk(desc, qty, unit="cj", disc=_DISC, num="", obs="", prancha="p1.pdf"):
    return BudgetItem(item_num=num, description=desc, unit=unit, quantity=qty,
                      observations=obs, ref_sheet=prancha,
                      confidence=Confidence("estimado"), discipline=disc)


def _dois_conjuntos():
    return [mk(_MANGUEIRA, 1, num="1", prancha="p6.pdf"),
            mk(_MOTOBOMBA, 1, num="2", prancha="p3.pdf")]


def _fundidas(out):
    return [it for it in out if "variantes consolidadas" in (it.description or "")]


def _roda(itens, liga):
    soltos = []
    out = _consolidate_items(itens, registro=[], conjunto_pede_reforco=liga,
                             conjuntos_sem_reforco=soltos)
    return out, soltos


# ── sem a chave nada muda ────────────────────────────────────────────────────

def test_sem_a_chave_a_fusao_segue_como_era():
    out = _consolidate_items(_dois_conjuntos())
    assert len(out) == 1 and len(_fundidas(out)) == 1
    assert out[0].quantity == 2 and out[0].unit == "cj"
    assert "mesma família (conjunto)" in out[0].observations


def test_sem_a_chave_o_grupo_sem_reforco_e_contado():
    out, soltos = _roda(_dois_conjuntos(), liga=False)
    assert len(out) == 1 and len(_fundidas(out)) == 1
    assert len(soltos) == 1
    r = soltos[0]
    assert r["coisa"] == "conjunto" and r["n"] == 2 and r["qty"] == 2
    assert r["disciplina"] == _DISC[:20]
    assert r["aberturas"] == ["conjunto incendio mangueira", "conjunto incendio motobomba"]


def test_o_padrao_do_parametro_e_desligado():
    p = inspect.signature(_consolidate_items).parameters
    assert p["conjunto_pede_reforco"].default is False
    assert p["conjuntos_sem_reforco"].default is None
    assert p["registro"].default is None


# ── com a chave, o grupo sem reforço fica como veio ──────────────────────────

def test_com_a_chave_mangueira_e_motobomba_ficam_em_duas_linhas():
    out, soltos = _roda(_dois_conjuntos(), liga=True)
    assert not _fundidas(out)
    assert sorted(it.description for it in out) == sorted([_MANGUEIRA, _MOTOBOMBA])
    assert [it.quantity for it in out] == [1, 1]
    assert len(soltos) == 1 and soltos[0]["n"] == 2


def test_com_a_chave_tres_conjuntos_de_usos_diferentes_ficam_em_tres_linhas():
    itens = [mk("Câmara fria para carnes — câmara frigorífica completa", 1, disc="Ar-Condicionado", num="1"),
             mk("Câmara fria para congelados — câmara frigorífica completa", 1, disc="Ar-Condicionado", num="2"),
             mk("Câmara fria para hortifruti — câmara frigorífica completa", 1, disc="Ar-Condicionado", num="3")]
    antes, _ = _roda(list(itens), liga=False)
    assert len(antes) == 1 and antes[0].quantity == 3          # controle: hoje soma
    out, soltos = _roda(list(itens), liga=True)
    assert len(out) == 3 and not _fundidas(out)
    assert len(soltos) == 1 and soltos[0]["coisa"] == "camara" and soltos[0]["n"] == 3


def test_com_a_chave_um_diferente_no_grupo_deixa_o_grupo_inteiro_como_veio():
    # a régua é do grupo (todas com a mesma abertura): não funde parte dele
    itens = [mk("Conjunto de ferragens para porta — dobradiças e fechadura", 1, num="1"),
             mk("Conjunto de ferragens para porta — fechadura e dobradiças de aço", 2, num="2"),
             mk(_MOTOBOMBA, 1, num="3")]
    out, soltos = _roda(itens, liga=True)
    assert len(out) == 3 and not _fundidas(out)
    assert len(soltos) == 1 and soltos[0]["n"] == 3


# ── com reforço a fusão continua, com ou sem a chave ─────────────────────────

def _mesma_abertura():
    # 🪤 quantidades diferentes: com a mesma, a passada 1 fica com uma só linha
    return [mk("Conjunto de ferragens para porta — dobradiças e fechadura", 1, num="1"),
            mk("Conjunto de ferragens para porta — fechadura e dobradiças de aço", 2, num="2")]


def test_a_mesma_abertura_continua_fundindo_com_a_chave():
    for liga in (False, True):
        out, soltos = _roda(_mesma_abertura(), liga)
        assert len(out) == 1 and len(_fundidas(out)) == 1, liga
        assert out[0].quantity == 3
        assert soltos == []


def test_a_variante_de_legenda_continua_fundindo_com_a_chave():
    itens = [mk("Louças do lavabo — conjunto conforme especificação do arquiteto", 1,
                disc="Instalações Hidráulicas", num="1"),
             mk("Louças e metais do banho — conjunto conforme especificação do arquiteto", 1,
                disc="Instalações Hidráulicas", num="2")]
    for liga in (False, True):
        out, soltos = _roda(list(itens), liga)
        assert len(_fundidas(out)) == 1 and len(out) == 1, liga
        assert soltos == []


# ── o que a regra não toca ───────────────────────────────────────────────────

def test_o_que_o_guarda_de_atributo_ja_separa_nao_entra_na_contagem():
    itens = [mk("Conjunto de mangueira — abrigo 60 × 60 cm", 1, num="1"),
             mk("Conjunto motobomba — base 90 × 120 cm", 1, num="2")]
    for liga in (False, True):
        out, soltos = _roda(list(itens), liga)
        assert len(out) == 2 and not _fundidas(out), liga
        assert soltos == []


def test_a_verba_repetida_continua_virando_uma_com_a_chave():
    itens = [mk("Mobilização de canteiro", 1, unit="vb", disc="Serviços Preliminares", num="1"),
             mk("Mobilização e desmobilização de equipe", 1, unit="vb",
                disc="Serviços Preliminares", num="2")]
    out, soltos = _roda(itens, liga=True)
    assert len(out) == 1 and out[0].unit == "vb" and out[0].quantity == 1
    assert soltos == []


def test_a_unidade_segue_a_regra_dela_com_a_chave():
    itens = [mk("Hidrante de parede com abrigo", 1, unit="un", num="1"),
             mk("Hidrante de recalque no passeio", 1, unit="un", num="2")]
    for liga in (False, True):
        out, soltos = _roda(list(itens), liga)
        assert len(out) == 2 and soltos == [], liga


# ── a passada 5 não engole o conjunto que voltou a ter 1 cj ──────────────────

_VAGO = "Fabricante e modelo a definir."


def _vagos():
    # 🪤 o "a definir" vai na OBSERVAÇÃO: na descrição ele é marca de legenda, e
    # marca de legenda nas duas linhas é reforço — o grupo fundiria (a 1ª versão
    # deste teste caiu nisso). A passada 5 lê descrição + observação.
    return [mk(_MANGUEIRA, 1, num="1", obs=_VAGO),
            mk(_MOTOBOMBA, 1, num="2", obs=_VAGO),
            mk("Central de alarme", 1, unit="un", num="3", obs=_VAGO),
            mk("Painel repetidor", 1, unit="un", num="4", obs=_VAGO)]


def _verba_generica(out):
    return [it for it in out if "a especificar em projeto executivo" in (it.description or "")]


def test_o_conjunto_separado_nao_vira_itens_a_especificar():
    out, _ = _roda(_vagos(), liga=True)
    descs = [it.description for it in out]
    assert any(d.startswith("Conjunto de mangueira") for d in descs), descs
    assert any(d.startswith("Conjunto motobomba") for d in descs), descs
    # controle: a passada 5 está viva nesta lista — os dois itens em unidade,
    # que ninguém protegeu, viram a linha genérica
    assert len(_verba_generica(out)) == 1
    assert not any(d.startswith("Central de alarme") for d in descs)


def test_sem_a_chave_a_soma_segue_escapando_da_passada_5():
    out, _ = _roda(_vagos(), liga=False)
    assert len(_fundidas(out)) == 1 and _fundidas(out)[0].quantity == 2


# ── o registro ───────────────────────────────────────────────────────────────

def test_sem_lista_de_registro_a_chave_funciona_igual():
    out = _consolidate_items(_dois_conjuntos(), conjunto_pede_reforco=True)
    assert len(out) == 2 and not _fundidas(out)


def test_o_resumo_do_log():
    assert _resumo_de_conjuntos_sem_reforco([], False) == ""
    assert _resumo_de_conjuntos_sem_reforco(None, True) == ""
    _, soltos = _roda(_dois_conjuntos(), liga=False)
    txt = _resumo_de_conjuntos_sem_reforco(soltos, False)
    assert txt.startswith("liga=0 grupos=1 linhas=2 separados=0 | ")
    assert "conjunto[Incêndio e Segurança] n=2 q=2: " in txt
    assert "conjunto incendio mangueira / conjunto incendio motobomba" in txt
    assert _resumo_de_conjuntos_sem_reforco(soltos, True).startswith(
        "liga=1 grupos=1 linhas=2 separados=1 | ")


def test_o_resumo_mostra_so_os_seis_maiores():
    soltos = [{"coisa": "c%d" % k, "disciplina": "D", "n": 2 + k, "qty": 2.0 + k,
               "aberturas": ["a", "b"]} for k in range(8)]
    txt = _resumo_de_conjuntos_sem_reforco(soltos, False)
    assert txt.startswith("liga=0 grupos=8 linhas=%d separados=0" % sum(2 + k for k in range(8)))
    assert txt.count(" · ") == 5
    assert "c7[D] n=9" in txt and "c0[D]" not in txt and "c1[D]" not in txt


def test_o_registro_nao_leva_nome_de_prancha():
    _, soltos = _roda(_dois_conjuntos(), liga=False)
    assert set(soltos[0]) == {"coisa", "disciplina", "n", "qty", "aberturas"}
    assert "p6.pdf" not in _resumo_de_conjuntos_sem_reforco(soltos, False)


# ── a ligação no motor ───────────────────────────────────────────────────────

def test_a_chave_e_a_etapa_estao_registradas():
    assert "CONJUNTO_SO_FUNDE_COM_REFORCO" in main._CHAVES_AVALIAVEIS
    assert "motor:conjunto-sem-reforco" in main._STAGES_DIAGNOSTICO


def _process_job():
    fonte = open(os.path.join(os.path.dirname(os.path.abspath(main.__file__)), "main.py"),
                 encoding="utf-8").read()
    return next(n for n in ast.walk(ast.parse(fonte))
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                and n.name == "process_job")


def test_o_motor_passa_a_chave_e_a_lista_pra_consolidacao():
    fn = _process_job()
    chamadas = [c for c in ast.walk(fn) if isinstance(c, ast.Call)
                and getattr(c.func, "id", None) == "_consolidate_items"]
    assert len(chamadas) == 1
    nomes = {k.arg: k.value for k in chamadas[0].keywords}
    assert {"registro", "conjunto_pede_reforco", "conjuntos_sem_reforco"} <= set(nomes)
    liga, lista = nomes["conjunto_pede_reforco"].id, nomes["conjuntos_sem_reforco"].id
    # a variável da chave vem de `_chave_do_job(job_id, "CONJUNTO_…") == "1"`
    atribs = [a for a in ast.walk(fn) if isinstance(a, ast.Assign)
              and any(getattr(t, "id", None) == liga for t in a.targets)]
    assert len(atribs) == 1
    comp = atribs[0].value
    assert isinstance(comp, ast.Compare) and isinstance(comp.ops[0], ast.Eq)
    assert comp.comparators[0].value == "1"
    assert comp.left.func.id == "_chave_do_job"
    assert comp.left.args[1].value == "CONJUNTO_SO_FUNDE_COM_REFORCO"
    # e o log usa a mesma lista e a mesma chave
    logs = [c for c in ast.walk(fn) if isinstance(c, ast.Call)
            and getattr(c.func, "id", None) == "_log_error" and c.args
            and getattr(c.args[0], "value", None) == "motor:conjunto-sem-reforco"]
    assert len(logs) == 1
    resumo = logs[0].args[1]
    assert resumo.func.id == "_resumo_de_conjuntos_sem_reforco"
    assert [a.id for a in resumo.args] == [lista, liga]


def test_a_chave_do_ambiente_liga_e_a_falta_dela_desliga(monkeypatch):
    monkeypatch.delenv("CONJUNTO_SO_FUNDE_COM_REFORCO", raising=False)
    assert main._chave_do_job("abc12345", "CONJUNTO_SO_FUNDE_COM_REFORCO") == "0"
    monkeypatch.setenv("CONJUNTO_SO_FUNDE_COM_REFORCO", "1")
    assert main._chave_do_job("abc12345", "CONJUNTO_SO_FUNDE_COM_REFORCO") == "1"
