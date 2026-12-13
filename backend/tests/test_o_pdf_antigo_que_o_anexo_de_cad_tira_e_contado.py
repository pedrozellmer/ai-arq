# -*- coding: utf-8 -*-
"""Os PDF que já estavam no projeto e o CAD anexado tira — registro que só MEDE.

🩸 13/12/2026 — reforma de um apartamento: o projeto tinha 4 PDF (marmoraria,
gesso, piso, pranchas da reforma) e 206 linhas. A pessoa anexou o DWG da planta
do andar; o anexo lê só o CAD, e a planilha voltou com 47. Os PDF não eram "a
mesma prancha em estimativa": eram outros desenhos.

O PDF antigo que o CAD anexado tira sai calado de propósito (no caso comum é o
descarte desejado — ver `test_o_pdf_anexado_que_nao_e_lido_e_avisado.py`), e
por isso não dava pra contar no banco quantas linhas cada anexo leva embora.

→ `anexo:pdf-antigo-fora`: quantas linhas da planilha de agora vieram dos PDF
que vão ficar de fora, quantas com selo, e se o nome de algum bate com um CAD.

🔑 Só mede: nenhum arquivo entra ou sai por causa do registro. Os testes da
rota rodam o TRECHO REAL, não uma cópia.
"""
import asyncio
import io
import os
import textwrap

from engine_rules import linhas_dos_pdfs_que_o_anexo_tira

_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_FONTE = io.open(os.path.join(_BACKEND, "main.py"), encoding="utf-8").read()

_INI = "# 📏 13/12/2026 — OS PDF QUE JÁ ESTAVAM NO PROJETO E O CAD ANEXADO TIRA."
_FIM = "# 🩸 13/11/2026 — os PDF que a pessoa anexou AGORA e ficam de fora"


def _trecho():
    i = _FONTE.index(_INI)
    i = _FONTE.rindex("\n", 0, i) + 1
    return textwrap.dedent(_FONTE[i:_FONTE.index(_FIM, i)])


def _roda(file_paths, enviados, cads, base, pdfs_ficam=()):
    """Roda o trecho da rota. `base` = o que a leitura das linhas devolve (ou
    uma exceção, pra leitura que estoura)."""
    logs, lidos = [], []

    def _le(job):
        lidos.append(job)
        if isinstance(base, Exception):
            raise base
        return base

    async def _fora_do_laco(f, *a):
        return f(*a)

    ns = {"os": os, "file_paths": list(file_paths), "_enviados": list(enviados),
          "_pdfs_ficam": list(pdfs_ficam), "_cads": list(cads), "job_id": "teste",
          "_linhas_da_base_do_anexo": _le, "run_in_threadpool": _fora_do_laco,
          "_log_error": lambda etapa, msg, job, severity=None: logs.append((etapa, msg))}
    exec(compile("async def _t():\n" + textwrap.indent(_trecho(), "    "),
                 "<anexo-pdf-antigo>", "exec"), ns)
    antes = (list(ns["file_paths"]), list(ns["_cads"]), list(ns["_pdfs_ficam"]))
    asyncio.run(ns["_t"]())
    assert (ns["file_paths"], ns["_cads"], ns["_pdfs_ficam"]) == antes, "o registro mexeu nos arquivos"
    return logs, lidos


_W = "/tmp/aiarq_jobs/j"
_PDFS = ["Marmoraria.pdf", "Pranchas da reforma.pdf", "GESSO.pdf", "Piso vinilico.pdf"]


def _linha(ref, selo="estimado"):
    return {"ref_sheet": ref, "confidence": selo}


def _base_do_caso():
    return ([_linha("Marmoraria.pdf (p%d · Bancada)" % (1 + i % 6)) for i in range(83)]
            + [_linha("Pranchas da reforma.pdf (p2)") for _ in range(70)]
            + [_linha("GESSO.pdf (p1 · Forro)") for _ in range(38)]
            + [_linha("Piso vinilico.pdf") for _ in range(15)])


# ── a conta ──────────────────────────────────────────────────────────────────

def test_o_caso_as_206_linhas_sao_dos_pdf_que_saem():
    r = linhas_dos_pdfs_que_o_anexo_tira(_PDFS, ["planta do andar.dwg"], _base_do_caso())
    assert r["pdfs"] == 4 and r["cads"] == 1, r
    assert r["linhas_da_base"] == 206 and r["dos_pdfs"] == 206 and r["com_selo"] == 0, r
    assert r["casam"] == 0, r                                 # nenhum nome bate com o do CAD
    assert list(r["por_pdf"].items()) == [
        ("Marmoraria.pdf", 83), ("Pranchas da reforma.pdf", 70),
        ("GESSO.pdf", 38), ("Piso vinilico.pdf", 15)], r


def test_o_caso_comum_o_pdf_e_a_folha_do_cad():
    base = [_linha("PRJ-ARQ-R00-F01.pdf") for _ in range(20)] + [
        _linha("PRJ-ARQ-R00-F02.pdf", "confirmado") for _ in range(3)]
    r = linhas_dos_pdfs_que_o_anexo_tira(
        ["PRJ-ARQ-R00-F01.pdf", "PRJ-ARQ-R00-F02.pdf"], ["PRJ-ARQ-R00.dwg"], base)
    assert r["casam"] == 2 and r["dos_pdfs"] == 23 and r["com_selo"] == 3, r


def test_o_nome_bate_igual_com_copia_e_pelo_comeco():
    f = lambda p, c: linhas_dos_pdfs_que_o_anexo_tira([p], [c], [])["casam"]  # noqa: E731
    assert f("Planta Baixa.pdf", "planta baixa.dwg") == 1
    assert f("Planta Baixa (1).pdf", "PLANTA BAIXA.dxf") == 1          # cópia do navegador
    assert f("Térreo_libredwg.pdf", "terreo.dwg") == 1
    assert f("PROJETO 01 - folha 03.pdf", "PROJETO 01.dwg") == 1       # um começa pelo outro
    # começo curto demais não é o mesmo nome ("A1.dwg" × "A1 gesso.pdf")
    assert f("A1 gesso.pdf", "A1.dwg") == 0
    assert f("GESSO.pdf", "planta do andar.dwg") == 0
    assert f("Folha 03.pdf", "PROJETO 01.dwg") == 0                    # 🪤 e é a mesma obra


def test_a_linha_do_cad_de_mesmo_nome_nao_e_do_pdf():
    base = [_linha("planta.pdf (p1)"), _linha("planta.dxf (Layout)", "confirmado"),
            _linha("outra.pdf"), _linha(""), _linha(None)]
    r = linhas_dos_pdfs_que_o_anexo_tira(["planta.pdf"], ["planta.dwg"], base)
    assert r["linhas_da_base"] == 5 and r["dos_pdfs"] == 1 and r["com_selo"] == 0, r
    assert r["por_pdf"] == {"planta.pdf": 1}, r


def test_calado_sem_pdf_e_menos_um_quando_a_base_nao_foi_lida():
    assert linhas_dos_pdfs_que_o_anexo_tira([], ["a.dwg"], _base_do_caso()) == {}
    assert linhas_dos_pdfs_que_o_anexo_tira(None, None, None) == {}
    r = linhas_dos_pdfs_que_o_anexo_tira(_PDFS, ["planta do andar.dwg"], None)
    assert (r["linhas_da_base"], r["dos_pdfs"], r["com_selo"]) == (-1, -1, -1), r
    assert r["pdfs"] == 4 and r["casam"] == 0 and r["por_pdf"] == {}, r
    # base lida e vazia é zero, não "não sei"
    r0 = linhas_dos_pdfs_que_o_anexo_tira(_PDFS, [], [])
    assert (r0["linhas_da_base"], r0["dos_pdfs"], r0["com_selo"]) == (0, 0, 0), r0


def test_so_mede_nao_mexe_nas_linhas():
    base = _base_do_caso()
    copia = [dict(i) for i in base]
    linhas_dos_pdfs_que_o_anexo_tira(_PDFS, ["planta do andar.dwg"], base)
    assert base == copia


# ── o trecho da rota ─────────────────────────────────────────────────────────

def _caso():
    paths = [_W + "/" + p for p in _PDFS] + [_W + "/planta do andar.dwg"]
    return paths, ["planta do andar.dwg"], [_W + "/planta do andar.dxf"]


def test_o_cad_anexado_sobre_os_pdf_antigos_deixa_o_registro():
    paths, env, cads = _caso()
    logs, lidos = _roda(paths, env, cads, _base_do_caso())
    assert [e for e, _ in logs] == ["anexo:pdf-antigo-fora"] and lidos == ["teste"]
    msg = logs[0][1]
    assert msg.startswith("pdfs=4 cads=1 linhas_da_base=206 dos_pdfs=206 com_selo=0 "
                          "casam_pelo_nome=0 | pdfs=[Marmoraria.pdf:83; "), msg
    assert msg.endswith("cads=[planta do andar.dxf]"), msg


def test_o_pdf_anexado_agora_nao_e_pdf_antigo():
    # é o caso do outro registro (`anexo:pdf-nao-lido`): aqui nada, nem a leitura
    paths = [_W + "/projeto.dwg", _W + "/folha 01.pdf"]
    logs, lidos = _roda(paths, ["folha 01.pdf"], [_W + "/projeto.dwg"], _base_do_caso())
    assert logs == [] and lidos == []


def test_o_pdf_de_outra_disciplina_que_fica_nao_entra():
    paths = [_W + "/PRJ-ELE-01.pdf", _W + "/PRJ-HID-01.dwg"]
    logs, lidos = _roda(paths, ["PRJ-HID-01.dwg"], [_W + "/PRJ-HID-01.dwg"], [],
                        pdfs_ficam=[_W + "/PRJ-ELE-01.pdf"])
    assert logs == [] and lidos == []


def test_a_leitura_da_base_que_falha_nao_derruba_o_anexo():
    paths, env, cads = _caso()
    logs, _ = _roda(paths, env, cads, None)                  # a leitura devolveu "não sei"
    assert "linhas_da_base=-1 dos_pdfs=-1 com_selo=-1" in logs[0][1], logs
    logs, _ = _roda(paths, env, cads, RuntimeError("banco fora"))   # e a que estoura
    assert logs == []


def test_a_mensagem_cabe_em_500_letras():
    pdfs = ["PRANCHA %02d DE DETALHAMENTO DE MARCENARIA E GESSO.pdf" % i for i in range(30)]
    paths = [_W + "/" + p for p in pdfs] + [_W + "/x.dwg"]
    logs, _ = _roda(paths, ["x.dwg"], [_W + "/x.dwg"], [_linha(p) for p in pdfs])
    assert len(logs[0][1]) <= 500 and logs[0][1].startswith("pdfs=30 cads=1 linhas_da_base=30")


# ── as amarras ───────────────────────────────────────────────────────────────

def test_o_registro_nao_decide_nada_e_fica_antes_da_troca_dos_arquivos():
    t = _trecho()
    assert t.lstrip().startswith("# 📏 13/12/2026") and "try:" in t and "except Exception" in t
    for proibido in ("file_paths =", "_cads =", "_pdfs_ficam =", "_avisos_ext", "_supabase_update",
                     "raise "):
        assert proibido not in t, proibido
    i = _FONTE.index(_INI)
    assert i < _FONTE.index("_enviados_set = set(_enviados)", i) < _FONTE.index(
        "file_paths = _cads + _pdfs_ficam", i)


def test_a_leitura_da_base_devolve_none_quando_falha(monkeypatch):
    import main
    import urllib.request

    def _estoura(*a, **k):
        raise OSError("sem rede")

    monkeypatch.setattr(urllib.request, "urlopen", _estoura)
    assert main._linhas_da_base_do_anexo("teste") is None


def test_a_etapa_e_diagnostico_nao_erro():
    import main
    assert "anexo:pdf-antigo-fora" in main._STAGES_DIAGNOSTICO
