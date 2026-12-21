# -*- coding: utf-8 -*-
"""O cliente informa o pé-direito, a pintura NÃO sai, e a rota dizia que saiu.

🩸 21/12/2026. Um cliente voltou pelo e-mail da planilha pronta, viu o convite
"A pintura de parede ficou em branco", informou 2,66 m e clicou em "Completar a
pintura". A tela respondeu "Não consegui completar agora. Tenta de novo." — duas
vezes. Lido no log e no código de `/api/project/{job}/inform-area`:

  1. O servidor CONCLUIU as duas vezes, em 2min47 e 2min53 (626 linhas, quase
     tudo refazendo a referência SINAPI). A tela desistiu aos ~2min05.
  2. A derivação da pintura RECUSOU ("já existe pintura com número": duas linhas
     em unidade com "pintura" no nome). Nenhuma linha mudou — a rota refez a
     planilha inteira pra gravar a mesma planilha.
  3. Mesmo assim o aviso gravado no projeto dizia "Com ele fechamos a pintura
     de parede em m²". A frase saía sem olhar o contador.
  4. O motivo da recusa não ia pro log: só `pintura_derivada=0`.

📏 Alcance, desde 15/09: 8 usos do pé-direito em 5 projetos, pintura derivada
em ZERO deles. Os cinco têm hoje linha de pintura com número.

O que este arquivo guarda:
  - o aviso só afirma a pintura quando ela saiu (e continua começando por
    "Pé-direito de", que é o que a tela lê pra calar o convite);
  - quem informou só o pé-direito e não mudou linha nenhuma NÃO refaz SINAPI,
    planilha nem itens — e o pé-direito fica gravado do mesmo jeito;
  - o log de conclusão diz se refez e por que a pintura não saiu.

🔑 Cada guarda tem o seu controle: o caso em que a pintura SAI segue dizendo
"fechamos", refazendo a planilha e gravando `refez=sim`.
"""
import io
import json
import os
import re
import sys
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_RAIZ = os.path.dirname(_BACKEND)

import main  # noqa: E402

JOB = "job-pd-sem-pintura-01"


class _RespRPC:
    def __init__(self, payload):
        self._b = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._b

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _parede():
    return {"item_num": "1.1",
            "description": "Parede de alvenaria de blocos ceramicos e=14cm",
            "unit": "m", "quantity": 100.0, "confidence": "confirmado",
            "observations": "Fonte: comprimento total do layer A-WALL = 100,00 m",
            "ref_sheet": "PRANCHA-01", "origem": "cad", "discipline": "Arquitetura"}


def _pintura_em_branco():
    return {"item_num": "1.2",
            "description": "Pintura latex acrilica em paredes internas",
            "unit": "m2", "quantity": 0.0, "confidence": "estimado",
            "observations": "requer pe-direito", "ref_sheet": "", "origem": "",
            "discipline": "Arquitetura"}


def _porta_pintada():
    """A linha que trava a derivação: está em UNIDADE, tem "pintura" no nome e
    tem número. É o caso real de 21/12."""
    return {"item_num": "1.3",
            "description": "Porta de madeira 80x210 com pintura esmalte",
            "unit": "un", "quantity": 9.0, "confidence": "confirmado",
            "observations": "", "ref_sheet": "PRANCHA-01", "origem": "cad",
            "discipline": "Arquitetura"}


def _linhas_que_recusam():
    return [_parede(), _pintura_em_branco(), _porta_pintada()]


def _linhas_que_fecham():
    return [_parede(), _pintura_em_branco()]


def _projeto():
    return {"job_id": JOB, "project_name": "Projeto cliente-NN",
            "typology": "office", "total_area": 300.0,
            "total_area_source": "medido", "warnings": [], "user_pe_direito": 0,
            "layout_area": 0, "address": "", "user_total_area": 0}


def _bancada(monkeypatch, tmp_path, rows, proj=None):
    """A rota REAL; só rede, banco e disco são dublados. Devolve o que ela fez."""
    proj = _projeto() if proj is None else proj
    reg = {"planilha": [], "persist": [], "update": [], "patch": [], "log": [],
           "sinapi": [], "storage": [], "religou": [], "carimbou": []}

    monkeypatch.setattr(main, "_require_project_owner", lambda *a, **k: None)
    monkeypatch.setattr(main, "_log_error",
                        lambda stage, msg, job=None, **k: reg["log"].append((stage, msg)))
    monkeypatch.setattr(main, "_supa_rest_as_user", lambda *a, **k: (200, [dict(proj)]))
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: _RespRPC(rows))
    monkeypatch.setattr(
        main, "_referencia_sinapi_na_remontagem",
        lambda job, items, qual: reg["sinapi"].append(len(items)))
    import spreadsheet
    monkeypatch.setattr(
        spreadsheet, "generate_spreadsheet",
        lambda pd, items, path, **k: (reg["planilha"].append((pd, list(items))),
                                      io.open(path, "wb").write(b"xlsx"))[0])
    monkeypatch.setattr(main, "_supabase_storage_upload",
                        lambda *a, **k: (reg["storage"].append(a), True)[1])
    monkeypatch.setattr(
        main, "_persist_items_to_supabase",
        lambda job, items: (reg["persist"].append(list(items)), len(items))[1])
    monkeypatch.setattr(main, "_revisoes_por_linha_antes_do_swap", lambda job: {})
    monkeypatch.setattr(main, "_religar_revisoes_apos_swap",
                        lambda job, revs: reg["religou"].append(job))
    monkeypatch.setattr(main, "_carimbar_planilha",
                        lambda *a, **k: reg["carimbou"].append(a))
    monkeypatch.setattr(main, "_supabase_update",
                        lambda t, f, v, data: reg["update"].append(dict(data)))
    monkeypatch.setattr(main, "_projeto_patch",
                        lambda job, campos: (reg["patch"].append(dict(campos)), True)[1])
    monkeypatch.setattr(main, "WORK_DIR", str(tmp_path))
    return reg


def _informar(monkeypatch, tmp_path, rows, area=0, pe=0, proj=None):
    reg = _bancada(monkeypatch, tmp_path, rows, proj=proj)
    r = main.inform_project_area(
        JOB, main.InformAreaPayload(area=area, pe_direito=pe), request=None)
    return r, reg


def _avisos(reg):
    assert reg["update"], "a rota não atualizou o projeto"
    return list(reg["update"][-1].get("warnings") or [])


def _conclusao(reg):
    linhas = [m for s, m in reg["log"]
              if s == "motor:informou-depois" and str(m).startswith("concluiu ")]
    assert len(linhas) == 1, "esperava UMA linha de conclusão: %r" % (reg["log"],)
    return str(linhas[0])


def _refez(reg):
    return {"sinapi": len(reg["sinapi"]), "planilha": len(reg["planilha"]),
            "storage": len(reg["storage"]), "persist": len(reg["persist"]),
            "religou": len(reg["religou"]), "carimbou": len(reg["carimbou"])}


_NAO_REFEZ = {"sinapi": 0, "planilha": 0, "storage": 0, "persist": 0,
              "religou": 0, "carimbou": 0}
_REFEZ = {"sinapi": 1, "planilha": 1, "storage": 1, "persist": 1,
          "religou": 1, "carimbou": 1}


# ══════════════════════════════════════════════════════════════════════════
#  1. O AVISO
# ══════════════════════════════════════════════════════════════════════════
def test_a_bancada_reproduz_a_recusa(monkeypatch, tmp_path):
    """Antes de tudo: o caso montado aqui É o caso real — parede medida, pintura
    de parede em branco e a derivação recusando por causa da linha em unidade."""
    r, _ = _informar(monkeypatch, tmp_path, _linhas_que_recusam(), pe=2.66)
    assert r["status"] == "ok" and r["pintura_derivada"] == 0, r
    assert (main._derive_pintura_pe_direito.ultimo_motivo
            == "já existe pintura com número"), (
        main._derive_pintura_pe_direito.ultimo_motivo)


def test_pintura_recusada_o_aviso_nao_diz_que_fechou(monkeypatch, tmp_path):
    _, reg = _informar(monkeypatch, tmp_path, _linhas_que_recusam(), pe=2.66)
    avisos = _avisos(reg)
    do_pd = [a for a in avisos if a.startswith("Pé-direito de")]
    assert len(do_pd) == 1, avisos
    assert "fechamos" not in do_pd[0], (
        "a pintura NÃO foi derivada e o aviso do projeto afirma que foi: %r"
        % (do_pd[0],))
    assert "NÃO foi calculada" in do_pd[0], do_pd[0]
    assert "2.66 m INFORMADO POR VOCÊ" in do_pd[0], (
        "o aviso deixou de dizer o valor que o cliente informou: %r" % (do_pd[0],))


def test_CONTROLE_pintura_derivada_o_aviso_continua_dizendo_que_fechou(
        monkeypatch, tmp_path):
    """🚨 Sem este, um guarda que só proíbe a palavra ficaria verde se o aviso
    do caso bom também tivesse sumido."""
    r, reg = _informar(monkeypatch, tmp_path, _linhas_que_fecham(), pe=2.7)
    assert r["pintura_derivada"] == 1, r
    do_pd = [a for a in _avisos(reg) if a.startswith("Pé-direito de")]
    assert len(do_pd) == 1, _avisos(reg)
    assert "fechamos a pintura de parede em m²" in do_pd[0], do_pd[0]
    assert "NÃO foi calculada" not in do_pd[0], do_pd[0]
    assert "NÃO foram descontados" in do_pd[0], (
        "o aviso do caso bom perdeu a ressalva dos vãos: %r" % (do_pd[0],))


def test_os_dois_avisos_calam_o_convite_da_tela(monkeypatch, tmp_path):
    """A tela decide não mostrar o convite de novo procurando 'pé-direito de'
    nos avisos do projeto. O aviso novo tem que continuar sendo achado — senão
    o cliente que já informou vê o convite pra sempre."""
    proj = io.open(os.path.join(_RAIZ, "projeto.html"), encoding="utf-8").read()
    i = proj.find("function maybeShowPeDireitoPrompt")
    assert i != -1
    assert ".toLowerCase().includes('pé-direito de')" in proj[i:i + 600], (
        "a tela mudou o jeito de reconhecer quem já informou — este guarda "
        "precisa acompanhar")
    for rows, pe in ((_linhas_que_recusam(), 2.66), (_linhas_que_fecham(), 2.7)):
        _, reg = _informar(monkeypatch, tmp_path, rows, pe=pe)
        assert any("pé-direito de" in a.lower() for a in _avisos(reg)), _avisos(reg)


def test_informar_de_novo_nao_empilha_avisos(monkeypatch, tmp_path):
    """Quem tenta de novo (foi o que o cliente fez) não pode juntar dois avisos
    de pé-direito, nem ficar com o falso da vez anterior."""
    velho = ("Pé-direito de 2.66 m INFORMADO POR VOCÊ. Com ele fechamos a "
             "pintura de parede em m² (comprimento medido × altura × 2 faces) — "
             "vãos de portas e janelas NÃO foram descontados. É estimativa com a "
             "conta escrita, não medição do desenho.")
    proj = dict(_projeto(), warnings=["outro aviso qualquer", velho],
                user_pe_direito=2.66)
    _, reg = _informar(monkeypatch, tmp_path, _linhas_que_recusam(), pe=2.66,
                       proj=proj)
    avisos = _avisos(reg)
    assert "outro aviso qualquer" in avisos, avisos
    do_pd = [a for a in avisos if "pé-direito de" in a.lower()]
    assert len(do_pd) == 1 and "fechamos" not in do_pd[0], avisos


# ══════════════════════════════════════════════════════════════════════════
#  2. NADA MUDOU → NÃO REFAZ
# ══════════════════════════════════════════════════════════════════════════
def test_so_pe_direito_e_nada_mudou_nao_refaz(monkeypatch, tmp_path):
    r, reg = _informar(monkeypatch, tmp_path, _linhas_que_recusam(), pe=2.66)
    assert _refez(reg) == _NAO_REFEZ, (
        "nenhuma linha mudou e a rota refez mesmo assim (SINAPI, planilha, "
        "itens): %r — foi isso que levou quase 3 minutos e derrubou a tela"
        % (_refez(reg),))
    # e o que o cliente informou NÃO se perde por causa do atalho
    assert r["status"] == "ok" and r["pe_direito"] == 2.66, r
    assert r["items_count"] == 3 and r["filled_count"] == 0, r
    assert r["download_url"] == "/api/download/%s" % JOB, r
    assert [p for p in reg["patch"] if p.get("user_pe_direito") == 2.66], (
        "o atalho pulou a gravação do pé-direito: %r" % (reg["patch"],))
    assert "total_area" not in reg["update"][-1], reg["update"]


def test_CONTROLE_pintura_derivada_refaz_tudo(monkeypatch, tmp_path):
    """🚨 O atalho não pode engolir o caso bom: linha mudou, planilha e itens
    têm que ser regravados com ela."""
    _, reg = _informar(monkeypatch, tmp_path, _linhas_que_fecham(), pe=2.7)
    assert _refez(reg) == _REFEZ, _refez(reg)
    pintura = next(i for i in reg["persist"][0]
                   if "pintura" in (i.description or "").lower())
    assert abs(pintura.quantity - 540.0) < 1.0, pintura.quantity


def test_CONTROLE_area_informada_refaz_mesmo_sem_preencher(monkeypatch, tmp_path):
    """Área informada muda a CAPA da planilha mesmo quando nenhuma linha recebe
    número. O atalho vale só pra quem informou só o pé-direito."""
    proj = dict(_projeto(), total_area=0, total_area_source="")
    r, reg = _informar(monkeypatch, tmp_path, _linhas_que_recusam(), area=250,
                       proj=proj)
    assert r["status"] == "ok" and r["filled_count"] == 0, r
    assert _refez(reg) == _REFEZ, (
        "informou a área e a planilha não foi refeita — a capa ficou com a "
        "área velha: %r" % (_refez(reg),))
    assert reg["update"][-1].get("total_area") == 250, reg["update"]


def test_CONTROLE_linha_mexida_sem_contar_refaz(monkeypatch, tmp_path):
    """🪤 A prova de que nada mudou é o retrato das linhas, não os contadores.
    Se a honestidade da área mexer numa linha e devolver 0 preenchidos, a
    planilha tem que ser refeita."""
    def _mexe_sem_contar(items, *a, **k):
        items[0].observations = (items[0].observations or "") + " | mexida"
        return 0, None
    _mexe_sem_contar.ultimo_recusa_informada = None
    _mexe_sem_contar.ultimo_vaga_da_informada = None

    reg = _bancada(monkeypatch, tmp_path, _linhas_que_recusam())
    monkeypatch.setattr(main, "_apply_area_honesty", _mexe_sem_contar)
    monkeypatch.setattr(main, "_registra_recusa_da_informada", lambda *a, **k: None)
    monkeypatch.setattr(main, "_registra_vaga_da_informada", lambda *a, **k: None)
    r = main.inform_project_area(
        JOB, main.InformAreaPayload(area=0, pe_direito=2.66), request=None)
    assert r["status"] == "ok", r
    assert _refez(reg) == _REFEZ, _refez(reg)
    assert "mexida" in (reg["persist"][0][0].observations or "")


# ══════════════════════════════════════════════════════════════════════════
#  3. O LOG
# ══════════════════════════════════════════════════════════════════════════
def test_o_log_diz_que_nao_refez_e_por_que_a_pintura_nao_saiu(monkeypatch, tmp_path):
    _, reg = _informar(monkeypatch, tmp_path, _linhas_que_recusam(), pe=2.66)
    linha = _conclusao(reg)
    assert " refez=nao " in linha, linha
    assert "motivo_pintura='já existe pintura com número'" in linha, linha


def test_CONTROLE_o_log_do_caso_bom(monkeypatch, tmp_path):
    _, reg = _informar(monkeypatch, tmp_path, _linhas_que_fecham(), pe=2.7)
    linha = _conclusao(reg)
    assert " refez=sim " in linha, linha
    assert linha.endswith("motivo_pintura=''"), linha


def test_os_campos_antigos_do_log_ficam_onde_estavam(monkeypatch, tmp_path):
    """As consultas que contam o uso da rota leem `preenchidos=`, `pintura_derivada=`
    e `itens=` nesta ordem. Os campos novos entram DEPOIS."""
    _, reg = _informar(monkeypatch, tmp_path, _linhas_que_recusam(), pe=2.66)
    linha = _conclusao(reg)
    assert re.match(r"^concluiu area=0(\.0)? pe_direito=2\.66 preenchidos=0 "
                    r"pintura_derivada=0 itens=3 refez=", linha), linha


def test_sem_pe_direito_o_motivo_fica_vazio(monkeypatch, tmp_path):
    """Quem informou só a área não tentou derivar pintura: o log não inventa
    um motivo de recusa."""
    proj = dict(_projeto(), total_area=0, total_area_source="")
    _, reg = _informar(monkeypatch, tmp_path, _linhas_que_recusam(), area=250,
                       proj=proj)
    linha = _conclusao(reg)
    assert linha.endswith("motivo_pintura=''"), linha
    assert not [a for a in _avisos(reg) if a.startswith("Pé-direito de")], (
        "não informou pé-direito e ganhou aviso de pé-direito: %r" % (_avisos(reg),))
