# -*- coding: utf-8 -*-
"""A avaliação isolada pode rodar com parte dos arquivos do projeto.

🩸 02/01/2027: a avaliação refaz o projeto com TUDO que está na pasta dele. Um
cliente tinha mandado 1 DWG e, 36 minutos depois, anexado 3 PDF — que o anexo
deixa de fora (projeto com CAD). Na avaliação os 3 entraram como se fossem do
envio inicial: a IA leu os três e a planilha de teste veio com dezenas de linhas
que a do cliente não tem.

🔑 `?arquivos=inicial|cad|pdf` na rota do administrador. Estes testes:
  * provam a régua pura (`engine_rules.arquivos_da_avaliacao`);
  * rodam a ROTA de verdade e olham que arquivos ela baixa e entrega ao motor;
  * e provam o lado que não pode mudar: sem a opção, a avaliação é a de sempre.
"""
import os
import sys
import urllib.parse
import urllib.request

import pytest
from fastapi import HTTPException

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)
sys.path.insert(0, _AQUI)

import engine_rules  # noqa: E402
import main  # noqa: E402
from engine_rules import arquivos_da_avaliacao  # noqa: E402
from test_a_retomada_nao_apaga_o_anexo import _json  # noqa: E402

#: nomes fictícios — o repositório é público.
DWG, DXF = "planta nn.dwg", "corte nn.DXF"
PDF1, PDF2, PDF3 = "folha 1.pdf", "folha 2.PDF", "folha 3.pdf"
T0 = "2027-01-01T22:07:00.000Z"


def _t(minutos):
    """Data do Storage `minutos` depois de T0."""
    seg = int(round(minutos * 60))
    return "2027-01-01T22:%02d:%02d.000Z" % (7 + seg // 60, seg % 60)


# ══════════════════════════════════════════════════════════════════════════
#  1. A régua pura
# ══════════════════════════════════════════════════════════════════════════
def test_sem_modo_ficam_todos_na_ordem_recebida():
    objetos = [(PDF1, None), (DWG, "torto"), (PDF2, T0)]
    for modo in (None, "", "   "):
        assert arquivos_da_avaliacao(objetos, modo) == ([PDF1, DWG, PDF2], [])


def test_o_caso_que_motivou_um_DWG_e_tres_PDF_anexados_36_minutos_depois():
    objetos = [(DWG, _t(0)), (PDF1, _t(36)), (PDF2, _t(36.1)), (PDF3, _t(36.2))]
    assert arquivos_da_avaliacao(objetos, "inicial") == ([DWG], [PDF1, PDF2, PDF3])


def test_inicial_e_a_fila_ate_o_primeiro_salto_e_nao_uma_janela_fixa():
    """Envio grande sobe em fila: 6 arquivos com 2 min entre um e outro passam de
    10 min no total e são TODOS do envio inicial."""
    fila = [("f%d.pdf" % i, _t(2 * i)) for i in range(6)]
    assert arquivos_da_avaliacao(fila, "inicial") == ([n for n, _ in fila], [])
    # e o anexo que chega 3,5 min depois do último sai, mesmo "cedo"
    com_anexo = fila + [(DWG, _t(10 + 3.5))]
    assert arquivos_da_avaliacao(com_anexo, "inicial") == ([n for n, _ in fila], [DWG])


@pytest.mark.parametrize("salto, e_anexo", [(2.0, False), (2.99, False), (3.0, False),
                                            (3.02, True), (3.5, True), (17.0, True)])
def test_a_fronteira_do_salto(salto, e_anexo):
    """📏 90 dias: o maior intervalo dentro de um envio foi 2,0 min e o menor
    de um anexo, 3,5. A régua corta ACIMA de 3."""
    assert engine_rules.SALTO_DO_ANEXO_MIN == 3.0
    ficam, fora = arquivos_da_avaliacao([(DWG, _t(0)), (PDF1, _t(salto))], "inicial")
    assert (fora == [PDF1]) is e_anexo and DWG in ficam


def test_depois_do_primeiro_salto_ninguem_volta():
    """Dois anexos em momentos diferentes: os dois ficam fora, mesmo que o
    segundo venha colado no primeiro."""
    objetos = [(DWG, _t(0)), (PDF1, _t(20)), (PDF2, _t(20.5)), (PDF3, _t(50))]
    assert arquivos_da_avaliacao(objetos, "inicial") == ([DWG], [PDF1, PDF2, PDF3])


def test_inicial_olha_a_data_e_nao_a_ordem_da_lista():
    """O Storage lista por nome, não por data."""
    objetos = [(PDF1, _t(40)), (DWG, _t(0.2)), (PDF2, _t(0))]
    ficam, fora = arquivos_da_avaliacao(objetos, "inicial")
    assert ficam == [DWG, PDF2], "a ordem devolvida é a recebida"
    assert fora == [PDF1]


@pytest.mark.parametrize("data", [None, "", "ontem", 12345, "2027-13-45T99:00:00Z"])
def test_inicial_sem_data_legivel_recusa_em_vez_de_avaliar_tudo(data):
    with pytest.raises(ValueError) as e:
        arquivos_da_avaliacao([(DWG, _t(0)), (PDF1, data)], "inicial")
    assert "sem data" in str(e.value) and "1 de 2" in str(e.value)


@pytest.mark.parametrize("data", ["2027-01-01T22:07:00Z", "2027-01-01T22:07:00.123456+00:00",
                                  "2027-01-01T19:07:00-03:00", "2027-01-01 22:07:00"])
def test_as_formas_de_data_que_o_storage_usa_sao_lidas(data):
    ficam, fora = arquivos_da_avaliacao([(DWG, data), (PDF1, _t(30))], "inicial")
    assert (ficam, fora) == ([DWG], [PDF1])


def test_fuso_diferente_nao_vira_salto():
    """19:07 de Brasília é 22:07 UTC: o mesmo instante, nenhum anexo."""
    ficam, fora = arquivos_da_avaliacao(
        [(DWG, "2027-01-01T19:07:00-03:00"), (PDF1, "2027-01-01T22:07:30Z")], "inicial")
    assert (ficam, fora) == ([DWG, PDF1], [])


def test_cad_e_pdf_separam_pela_extensao_sem_olhar_data():
    objetos = [(PDF1, None), (DWG, None), (PDF2, None), (DXF, None)]
    assert arquivos_da_avaliacao(objetos, "cad") == ([DWG, DXF], [PDF1, PDF2])
    assert arquivos_da_avaliacao(objetos, "pdf") == ([PDF1, PDF2], [DWG, DXF])
    assert arquivos_da_avaliacao(objetos, " CAD ") == ([DWG, DXF], [PDF1, PDF2])


def test_o_modo_pode_nao_deixar_nada_e_quem_chama_decide():
    assert arquivos_da_avaliacao([(PDF1, T0)], "cad") == ([], [PDF1])


@pytest.mark.parametrize("modo", ["iniciais", "dwg", "tudo", "cad,pdf", "1"])
def test_modo_desconhecido_levanta(modo):
    with pytest.raises(ValueError) as e:
        arquivos_da_avaliacao([(DWG, T0)], modo)
    assert "inicial, cad, pdf" in str(e.value)


def test_um_arquivo_so_e_sempre_o_envio_inicial():
    assert arquivos_da_avaliacao([(PDF1, T0)], "inicial") == ([PDF1], [])
    assert arquivos_da_avaliacao([], "inicial") == ([], [])


# ══════════════════════════════════════════════════════════════════════════
#  2. A rota de verdade
# ══════════════════════════════════════════════════════════════════════════
PASTA = [{"name": DWG, "created_at": _t(0)},
         {"name": PDF1, "created_at": _t(36)},
         {"name": PDF2, "created_at": _t(36.1)},
         {"name": "foto.png", "created_at": _t(40)}]


def _rodar(monkeypatch, tmp_path, pasta=PASTA, **pedido):
    """`admin_eval_reprocess` de verdade. Devolve (resposta, baixados, caminhos
    entregues ao motor, linha inserida, registros, marcados sem SINAPI)."""
    original = {"job_id": "job-orig", "is_eval": False, "typology": "office",
                "project_type": "arquitetura", "status": "done",
                "user_total_area": 109.22, "user_pe_direito": 0,
                "user_email": "cliente-nn@example.com", "project_name": "Obra nn"}
    pedidos = []

    def _urlopen(req, *a, **k):
        url = req.full_url if hasattr(req, "full_url") else str(req)
        pedidos.append(url)
        if "/storage/v1/object/list/" in url:
            return _json([dict(o) for o in pasta])
        if "/rest/v1/projects" in url and "job-orig" in urllib.parse.unquote(url):
            return _json([original])
        raise AssertionError("pedido inesperado da rota: %s" % url)

    baixados, inseridas, disparos, registros = [], [], [], []
    sem_sinapi = set()
    monkeypatch.setattr(urllib.request, "urlopen", _urlopen)
    monkeypatch.setattr(main, "SUPABASE_URL", "https://banco-de-mentira.example")
    monkeypatch.setattr(main, "_require_admin", lambda *a, **k: {"email": "x"})
    monkeypatch.setattr(main, "WORK_DIR", str(tmp_path / "work"))
    monkeypatch.setattr(main, "JOBS_FILE", str(tmp_path / "_jobs.json"))
    monkeypatch.setattr(main, "_CHAVES_DA_AVALIACAO", {})
    monkeypatch.setattr(main, "_SEM_SINAPI_DA_AVALIACAO", sem_sinapi)
    monkeypatch.setattr(main, "_supabase_storage_download_prancha",
                        lambda job, nome, *a, **k: (baixados.append(nome) or b"conteudo"))
    monkeypatch.setattr(main, "_supabase_insert", lambda tabela, linha: inseridas.append(linha))

    class _FioNaHora:
        def __init__(self, target=None, args=(), kwargs=None, daemon=None):
            self._t, self._a, self._k = target, args, kwargs or {}

        def start(self):
            self._t(*self._a, **self._k)

    import threading
    monkeypatch.setattr(threading, "Thread", _FioNaHora)
    monkeypatch.setattr(main, "_process_job_throttled",
                        lambda job, caminhos, pasta_, **k: disparos.append((job, list(caminhos), k)))
    monkeypatch.setattr(main, "_log_error",
                        lambda etapa, msg, job=None, severity="error", **k: registros.append(
                            (etapa, msg, job, severity)))
    monkeypatch.delenv("AUTO_LIBERAR_FILHOTE", raising=False)
    resposta = main.admin_eval_reprocess("job-orig", request=None, **pedido)
    return resposta, baixados, disparos, inseridas, registros, sem_sinapi, pedidos


def test_CONTROLE_sem_a_opcao_a_avaliacao_e_a_de_sempre(monkeypatch, tmp_path):
    r, baixados, disparos, inseridas, registros, sem, _ = _rodar(monkeypatch, tmp_path)
    assert baixados == [DWG, PDF1, PDF2], "tudo da pasta, menos o que não é prancha"
    assert [os.path.basename(p) for p in disparos[0][1]] == [DWG, PDF1, PDF2]
    assert r["arquivos"] == "todos" and r["arquivos_fora"] == 0
    assert r["sem_sinapi"] is False and not sem
    assert inseridas[0]["file_types"] == {"pdf": 2, "dwg": 1, "dxf": 0}
    assert not [x for x in registros if "parte dos arquivos" in x[1]]
    # a pasta sem data nenhuma (projeto antigo, dublês dos outros testes) segue valendo
    r2, baixados2, *_ = _rodar(monkeypatch, tmp_path, pasta=[{"name": PDF1}])
    assert baixados2 == [PDF1] and r2["arquivos"] == "todos"


def test_inicial_baixa_e_entrega_ao_motor_so_o_envio_inicial(monkeypatch, tmp_path):
    r, baixados, disparos, inseridas, registros, sem, _ = _rodar(
        monkeypatch, tmp_path, arquivos="inicial")
    assert baixados == [DWG], "o que fica de fora nem é baixado"
    (job, caminhos, kwargs), = disparos
    assert [os.path.basename(p) for p in caminhos] == [DWG]
    assert all(os.path.exists(p) for p in caminhos)
    assert kwargs["user_total_area"] == 109.22, "o que o cliente informou segue junto"
    assert r["arquivos"] == "inicial" and r["arquivos_fora"] == 2 and r["files_count"] == 1
    assert inseridas[0]["files_count"] == 1
    assert inseridas[0]["file_types"] == {"pdf": 0, "dwg": 1, "dxf": 0}
    (reg,) = [x for x in registros if "parte dos arquivos" in x[1]]
    assert reg[0] == "admin:filhote-inicio" and reg[2] == job and reg[3] == "info"
    assert "arquivos=inicial" in reg[1] and "ficam=1 fora=2 (2 PDF)" in reg[1]
    assert "folha" not in reg[1] and "planta" not in reg[1], "nome de arquivo é do cliente"


def test_cad_e_pdf_na_rota(monkeypatch, tmp_path):
    r, baixados, *_ = _rodar(monkeypatch, tmp_path, arquivos="cad")
    assert baixados == [DWG] and r["arquivos_fora"] == 2
    r, baixados, _, inseridas, registros, *_ = _rodar(monkeypatch, tmp_path, arquivos="PDF")
    assert baixados == [PDF1, PDF2] and r["arquivos"] == "pdf" and r["arquivos_fora"] == 1
    assert inseridas[0]["file_types"] == {"pdf": 2, "dwg": 0, "dxf": 0}
    assert "fora=1 (1 DWG)" in [x for x in registros if "parte dos arquivos" in x[1]][0][1]


@pytest.mark.parametrize("pedido", [{}, {"chaves": "SO_O_QUE_ESTA_NAS_PRANCHAS=1"},
                                    {"sem_sinapi": "1"}])
def test_avaliacao_parcial_pula_o_sinapi_por_padrao_e_nao_pode_ser_liberada(monkeypatch, tmp_path, pedido):
    """É teste barato, como a avaliação de chave: a trava de liberação que já
    existe (a marca do SINAPI pulado) segura."""
    r, _, _, inseridas, registros, sem, _ = _rodar(monkeypatch, tmp_path, arquivos="inicial", **pedido)
    assert r["sem_sinapi"] is True
    assert r["eval_job_id"] in sem
    assert inseridas[0]["project_name"].endswith(" [sem SINAPI]")
    assert [x for x in registros if "não pode ser liberada" in x[1]]
    # e o nome continua na forma que a retomada relê (nada novo no fim)
    assert main._pedido_no_nome_da_avaliacao(inseridas[0]["project_name"]) is not None


@pytest.mark.parametrize("pedido", [{"com_sinapi": "1"}, {"sem_sinapi": "0"},
                                    {"com_sinapi": "1", "chaves": "SO_O_QUE_ESTA_NAS_PRANCHAS=1"}])
def test_pedida_com_sinapi_a_avaliacao_parcial_roda_inteira_pra_poder_liberar(monkeypatch, tmp_path, pedido):
    """Projeto com CAD em que o anexo deixou os PDF de fora: a planilha do
    cliente É a do envio inicial — "tudo da pasta" é que não é o projeto dele."""
    r, baixados, _, inseridas, registros, sem, _ = _rodar(monkeypatch, tmp_path, arquivos="inicial", **pedido)
    assert baixados == [DWG] and r["arquivos"] == "inicial"
    assert r["sem_sinapi"] is False and r["eval_job_id"] not in sem
    assert "[sem SINAPI]" not in inseridas[0]["project_name"]
    assert not [x for x in registros if "não pode ser liberada" in x[1]]


@pytest.mark.parametrize("modo, ja_pula, sem, com, esperado", [
    ("", False, None, None, False), ("", True, None, None, True),      # sem a opção: o de sempre
    ("inicial", False, None, None, True),                                 # padrão: pula
    ("cad", True, None, None, True),
    ("inicial", False, None, "1", False), ("pdf", False, "0", None, False),
    ("inicial", True, "1", None, True),
])
def test_quem_decide_o_sinapi_da_avaliacao_parcial(modo, ja_pula, sem, com, esperado):
    assert main._avaliacao_parcial_pula_sinapi(modo, ja_pula, sem, com) is esperado


@pytest.mark.parametrize("modo", ["iniciais", "so-cad", "todos"])
def test_modo_digitado_errado_recusa_sem_criar_avaliacao(monkeypatch, tmp_path, modo):
    """Avaliação com a opção digitada errado rodaria com TUDO e pareceria ter
    rodado com parte."""
    pedidos = []
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda *a, **k: pedidos.append(a) or (_ for _ in ()).throw(AssertionError))
    monkeypatch.setattr(main, "_require_admin", lambda *a, **k: {"email": "x"})
    inseridas = []
    monkeypatch.setattr(main, "_supabase_insert", lambda t, l: inseridas.append(l))
    with pytest.raises(HTTPException) as e:
        main.admin_eval_reprocess("job-orig", request=None, arquivos=modo)
    assert e.value.status_code == 400 and "inicial, cad, pdf" in e.value.detail
    assert not pedidos and not inseridas


def test_modo_que_nao_deixa_arquivo_recusa_sem_criar_avaliacao(monkeypatch, tmp_path):
    so_pdf = [{"name": PDF1, "created_at": _t(0)}]
    with pytest.raises(HTTPException) as e:
        _rodar(monkeypatch, tmp_path, pasta=so_pdf, arquivos="cad")
    assert e.value.status_code == 400 and "nenhum arquivo" in e.value.detail
    assert not os.path.isdir(str(tmp_path / "work")) or not os.listdir(str(tmp_path / "work"))


def test_inicial_com_pasta_sem_data_recusa_sem_criar_avaliacao(monkeypatch, tmp_path):
    sem_data = [{"name": DWG, "created_at": _t(0)}, {"name": PDF1}]
    with pytest.raises(HTTPException) as e:
        _rodar(monkeypatch, tmp_path, pasta=sem_data, arquivos="inicial")
    assert e.value.status_code == 400 and "sem data" in e.value.detail
    assert not os.path.isdir(str(tmp_path / "work")) or not os.listdir(str(tmp_path / "work"))


def test_a_rota_exige_administrador_antes_de_tudo(monkeypatch):
    def _nega(*a, **k):
        raise HTTPException(403, "só admin")
    monkeypatch.setattr(main, "_require_admin", _nega)
    monkeypatch.setattr(urllib.request, "urlopen",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("foi à rede")))
    with pytest.raises(HTTPException) as e:
        main.admin_eval_reprocess("job-orig", request=None, arquivos="inicial")
    assert e.value.status_code == 403
