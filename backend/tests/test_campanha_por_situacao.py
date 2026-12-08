# -*- coding: utf-8 -*-
"""Campanha de e-mail por situação da conta: quem recebe, o que recebe e o que nunca sai.

08/12/2026. Quatro e-mails de marketing, um por situação (conta sem projeto · um
projeto em CAD com medida · um projeto só em PDF · um projeto em CAD sem medida).

O que estes testes seguram:
  1. só recebe quem marcou o aceite de marketing, e `True` é o único "sim";
  2. descadastro, conta da casa, quem já recebeu a campanha e quem recebeu
     qualquer e-mail na semana ficam de fora, cada um com o motivo contado;
  3. conta e projeto recentes esperam (ainda estão nos lembretes automáticos);
  4. projeto sem contagem de medidas não é suposto "sem medida";
  5. leitura do banco que falha = ninguém recebe (falha fechada);
  6. cada e-mail sai com a etiqueta do segmento, link de saída e entra na conta
     do "um automático por semana";
  7. os quatro têm ficha e prévia na Central, pelo mesmo builder do envio.
🧪 Controles positivos no fim: o classificador de fato barra e de fato deixa passar.
"""
import os
import re
import sys
from datetime import datetime, timedelta, timezone

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
_BACKEND = os.path.dirname(_AQUI)
sys.path.insert(0, _BACKEND)
sys.path.insert(0, _AQUI)

import campanha_segmentada as camp  # noqa: E402
import main  # noqa: E402

AGORA = datetime(2026, 12, 15, 13, 0, tzinfo=timezone.utc)


def _ha(dias):
    return (AGORA - timedelta(days=dias)).isoformat()


def _perfil(n, aceite=True, criado=60, nome="Fulana de Tal"):
    return {"user_id": "u%d" % n, "email": "pessoa%d@exemplo.com" % n, "full_name": nome,
            "accept_marketing": aceite, "created_at": _ha(criado)}


def _projeto(n, dwg=1, dxf=0, pdf=0, medidas=5, status="done", feito=40, **mais):
    p = {"id": "p%d" % n, "user_id": "u%d" % n, "project_name": "Projeto %d" % n,
         "job_id": "job%d" % n, "status": status,
         "file_types": {"dwg": dwg, "dxf": dxf, "pdf": pdf},
         "linhas_medidas": medidas, "parent_job_id": None, "is_eval": False,
         "created_at": _ha(feito)}
    p.update(mais)
    return p


def _classifica(perfis, projetos, descad=(), recentes=(), ja=(), casa=lambda e: False):
    return camp.classificar(perfis, projetos, descad, recentes, ja, AGORA, eh_da_casa=casa)


def _emails(listas, seg):
    return [d["email"] for d in listas[seg]]


# ─────────────────────────── quem recebe o quê ───────────────────────────

def test_cada_situacao_cai_no_seu_email():
    perfis = [_perfil(1), _perfil(2), _perfil(3), _perfil(4)]
    projetos = [_projeto(2, medidas=12),
                _projeto(3, dwg=0, pdf=2, medidas=0),
                _projeto(4, dwg=0, dxf=1, medidas=0)]
    listas, fora = _classifica(perfis, projetos)
    assert _emails(listas, "mkt_sem_projeto") == ["pessoa1@exemplo.com"]
    assert _emails(listas, "mkt_cad_medido") == ["pessoa2@exemplo.com"]
    assert _emails(listas, "mkt_so_pdf") == ["pessoa3@exemplo.com"]
    assert _emails(listas, "mkt_cad_sem_medida") == ["pessoa4@exemplo.com"]
    assert fora == {}


def test_o_email_de_quem_tem_projeto_leva_o_nome_e_o_job_do_projeto():
    listas, _ = _classifica([_perfil(2)], [_projeto(2)])
    d = listas["mkt_cad_medido"][0]
    assert d["projeto"] == "Projeto 2" and d["job_id"] == "job2" and d["nome"] == "Fulana de Tal"


@pytest.mark.parametrize("aceite", [False, None, "true", 1, "", "sim"])
def test_so_True_e_aceite_de_marketing(aceite):
    listas, fora = _classifica([_perfil(1, aceite=aceite)], [])
    assert all(not listas[s] for s in camp.SEGMENTOS), listas
    assert fora == {camp.MOTIVO_RECUSOU: 1}


def test_descadastro_conta_da_casa_ja_recebeu_e_email_na_semana_ficam_de_fora():
    perfis = [_perfil(n) for n in (1, 2, 3, 4, 5)]
    perfis[4]["email"] = "pessoa5+teste@exemplo.com"
    listas, fora = _classifica(
        perfis, [],
        descad=["PESSOA1@exemplo.com "], recentes=["pessoa2@exemplo.com"],
        ja=["pessoa3@exemplo.com"], casa=lambda e: e == "pessoa4@exemplo.com")
    assert all(not listas[s] for s in camp.SEGMENTOS), listas
    assert fora == {camp.MOTIVO_DESCADASTROU: 1, camp.MOTIVO_EMAIL_RECENTE: 1,
                    camp.MOTIVO_JA_RECEBEU: 1, camp.MOTIVO_DA_CASA: 2}


def test_conta_recente_e_projeto_recente_esperam():
    perfis = [_perfil(1, criado=camp.DIAS_DE_CONTA_SEM_PROJETO - 1), _perfil(2)]
    projetos = [_projeto(2, feito=camp.DIAS_DESDE_O_PROJETO - 1)]
    listas, fora = _classifica(perfis, projetos)
    assert all(not listas[s] for s in camp.SEGMENTOS), listas
    assert fora == {camp.MOTIVO_CONTA_RECENTE: 1, camp.MOTIVO_PROJETO_RECENTE: 1}


def test_dois_projetos_erro_e_projeto_em_curso_nao_entram():
    perfis = [_perfil(1), _perfil(2), _perfil(3)]
    projetos = [_projeto(1), dict(_projeto(1), id="p1b", job_id="job1b"),
                _projeto(2, status="error"), _projeto(3, status="processing")]
    listas, fora = _classifica(perfis, projetos)
    assert all(not listas[s] for s in camp.SEGMENTOS), listas
    assert fora == {camp.MOTIVO_VARIOS_PROJETOS: 1, camp.MOTIVO_PROJETO_NAO_CONCLUIU: 2}


def test_reprocesso_e_avaliacao_nossa_nao_contam_como_segundo_projeto():
    projetos = [_projeto(1, medidas=3),
                dict(_projeto(1), id="filho", job_id="job1f", parent_job_id="job1"),
                dict(_projeto(1), id="eval", job_id="job1e", is_eval=True)]
    listas, fora = _classifica([_perfil(1)], projetos)
    assert _emails(listas, "mkt_cad_medido") == ["pessoa1@exemplo.com"] and fora == {}


def test_projeto_sem_contagem_de_medidas_nao_vira_sem_medida():
    """Projeto de antes da contagem existir tem `linhas_medidas` nulo. Dizer a essa
    pessoa "seu desenho voltou sem medida" seria afirmar o que ninguém mediu."""
    listas, fora = _classifica([_perfil(1)], [_projeto(1, medidas=None)])
    assert not listas["mkt_cad_sem_medida"] and not listas["mkt_cad_medido"]
    assert fora == {camp.MOTIVO_SEM_CONTAGEM: 1}


def test_so_pdf_nao_depende_da_contagem_de_medidas():
    listas, _ = _classifica([_perfil(1), _perfil(2)],
                            [_projeto(1, dwg=0, pdf=1, medidas=None),
                             _projeto(2, dwg=0, pdf=3, medidas=10)])
    assert _emails(listas, "mkt_so_pdf") == ["pessoa1@exemplo.com", "pessoa2@exemplo.com"]


def test_tipo_de_arquivo_em_texto_json_tambem_e_lido():
    listas, _ = _classifica([_perfil(1)], [_projeto(1, file_types='{"dwg": 0, "dxf": 0, "pdf": 1}')])
    assert _emails(listas, "mkt_so_pdf") == ["pessoa1@exemplo.com"]


def test_a_mesma_pessoa_nao_entra_duas_vezes():
    perfis = [_perfil(1), dict(_perfil(1), user_id="outro")]
    listas, _ = _classifica(perfis, [])
    assert _emails(listas, "mkt_sem_projeto") == ["pessoa1@exemplo.com"]


# ─────────────────────────── os textos ───────────────────────────

def _monta(seg, projeto="Casa <b>Verde</b>"):
    return main._campanha_email(seg, "Marina Souza", projeto, "pessoa1@exemplo.com")


@pytest.mark.parametrize("seg", camp.SEGMENTOS)
def test_todo_email_tem_saida_de_um_clique_nome_e_o_molde_da_casa(seg):
    assunto, html = _monta(seg)
    assert assunto and "<" not in assunto
    # dentro do href o "&" vai escapado; o cliente de e-mail desfaz ao abrir
    assert "/api/newsletter/unsub?e=pessoa1%40exemplo.com&amp;t=" in html, "sem link de saída"
    assert "Marina," in html, "sem o nome na saudação"
    assert "email-logo.png" in html and "Um abraço," in html, "fora do molde da casa"
    assert "aceita receber novidades" in html
    assert re.search(r"assets/email/mkt-[a-z-]+\.png", html), "sem a arte do segmento"


@pytest.mark.parametrize("seg", camp.SEGMENTOS)
def test_nenhum_email_promete_preco_prazo_ou_precisao(seg):
    _, html = _monta(seg)
    texto = re.sub(r"<[^>]+>", " ", html).lower()
    for proibido in ("grátis", "gratis", "desconto", "em minutos", "100%", "precisão de", "sem erro"):
        assert proibido not in texto, "o e-mail %s promete %r" % (seg, proibido)


def test_o_nome_do_projeto_entra_escapado():
    for seg in ("mkt_cad_medido", "mkt_so_pdf", "mkt_cad_sem_medida"):
        _, html = _monta(seg)
        assert "Casa &lt;b&gt;Verde&lt;/b&gt;" in html and "Casa <b>Verde</b>" not in html, seg


def test_quem_nunca_enviou_ve_o_exemplo_e_nao_e_cobrado_a_enviar():
    """Essa lista já recebeu o lembrete de subir a primeira prancha e não subiu."""
    _, html = _monta("mkt_sem_projeto", "")
    assert 'href="https://ai.arq.br/exemplo.html"' in html
    assert "dashboard.html" not in html
    assert "Não precisa enviar nada pra olhar" in html


def test_o_email_do_pdf_nao_garante_que_o_cad_sai_todo_medido():
    """08/12: de 10 projetos de cliente com CAD anexado em 45 dias, 2 saíram sem linha
    medida. O texto diz o que o sistema faz com o CAD, sem prometer o resultado."""
    _, html = _monta("mkt_so_pdf")
    assert "o que ele consegue medir sai marcado como medido" in html
    assert "o resto continua como estimativa" in html
    assert "mede a geometria do desenho, e as linhas medidas" not in html


def test_os_arquivos_de_arte_existem_no_repo():
    raiz = os.path.dirname(_BACKEND)
    for seg in camp.SEGMENTOS:
        _, html = _monta(seg)
        arq = re.search(r"assets/email/(mkt-[a-z-]+\.png)", html).group(1)
        assert os.path.isfile(os.path.join(raiz, "assets", "email", arq)), arq


def test_segmento_desconhecido_nao_monta():
    with pytest.raises(KeyError):
        camp.montar("mkt_outro", "Olá,", "", "https://x", main._email_wrap, main._email_img)


# ─────────────────────────── a Central de E-mails ───────────────────────────

@pytest.mark.parametrize("seg", camp.SEGMENTOS)
def test_os_quatro_tem_ficha_e_previa_pelo_builder_do_envio(seg):
    assert seg in {c["key"] for c in main._EMAIL_CATALOG}
    assunto, html = main._render_email_by_type(seg)
    assert assunto == _monta(seg)[0]
    assert "assets/email/mkt-" in html


# ─────────────────────────── leitura e envio ───────────────────────────

def _tabelas(perfis, projetos, descad=(), recentes=(), ja=()):
    def _dubla(path, params=None, pagina=1000, teto=100000, ordem="id.asc", timeout=15):
        params = params or {}
        if path == "/profiles":
            assert ordem == "user_id.asc", "profiles não tem coluna id"
            return 200, list(perfis)
        if path == "/projects":
            return 200, list(projetos)
        if path == "/newsletter_optout":
            return 200, [{"email": e} for e in descad]
        if path == "/email_sent_log" and "sent_at" in params:
            assert params["sent_at"].startswith("gte."), params
            return 200, [{"email": e} for e in recentes]
        if path == "/email_sent_log" and "kind" in params:
            assert all(s in params["kind"] for s in camp.SEGMENTOS), params
            return 200, [{"email": e} for e in ja]
        raise AssertionError("leitura que eu não esperava: %s %s" % (path, params))
    return _dubla


def _perfil_de_hoje(n):
    hoje = datetime.now(timezone.utc)
    return dict(_perfil(n), created_at=(hoje - timedelta(days=60)).isoformat())


def test_a_leitura_junta_as_cinco_tabelas(monkeypatch):
    monkeypatch.setattr(main, "_supa_rest_tudo",
                        _tabelas([_perfil_de_hoje(1), _perfil_de_hoje(2), _perfil_de_hoje(3)], [],
                                 recentes=["pessoa2@exemplo.com"], ja=["pessoa3@exemplo.com"]))
    listas, fora = main._campanha_ler_listas()
    assert _emails(listas, "mkt_sem_projeto") == ["pessoa1@exemplo.com"]
    assert fora == {camp.MOTIVO_EMAIL_RECENTE: 1, camp.MOTIVO_JA_RECEBEU: 1}


@pytest.mark.parametrize("quebra", ["/profiles", "/projects", "/newsletter_optout", "sent_at", "kind"])
def test_leitura_que_falha_nao_manda_pra_ninguem(monkeypatch, quebra):
    boa = _tabelas([_perfil_de_hoje(1)], [])

    def _dubla(path, params=None, pagina=1000, teto=100000, ordem="id.asc", timeout=15):
        if path == quebra or quebra in (params or {}):
            return 500, []
        return boa(path, params, pagina, teto, ordem, timeout)
    monkeypatch.setattr(main, "_supa_rest_tudo", _dubla)
    with pytest.raises(RuntimeError):
        main._campanha_ler_listas()


def test_o_envio_etiqueta_registra_e_solta_a_trava(monkeypatch):
    saidas, registros, logs = [], [], []

    def _envia(to_email, subject, html_body, text_body="", log_kind="email", job_id="", **k):
        saidas.append((to_email, log_kind, job_id, subject))
        return to_email != "falha@exemplo.com"
    monkeypatch.setattr(main, "_send_email_smtp", _envia)
    monkeypatch.setattr(main, "_email_auto_registrar",
                        lambda email, kind, ref="": registros.append((email, kind, ref)))
    monkeypatch.setattr(main, "_log_error",
                        lambda stage, message, job_id=None, severity="error": logs.append((stage, message)))
    monkeypatch.setattr(main, "_NEWSLETTER_PAUSA_S", 0)
    listas = {s: [] for s in camp.SEGMENTOS}
    listas["mkt_sem_projeto"] = [{"email": "a@exemplo.com", "nome": "Ana", "projeto": "", "job_id": ""}]
    listas["mkt_so_pdf"] = [{"email": "b@exemplo.com", "nome": "Bia", "projeto": "Casa", "job_id": "j9"},
                            {"email": "falha@exemplo.com", "nome": "", "projeto": "Loja", "job_id": "j8"}]
    assert main._NEWSLETTER_TRAVA.acquire(blocking=False), "outra coisa segurava a trava"
    main._campanha_disparar(listas)
    assert main._NEWSLETTER_TRAVA.acquire(blocking=False), "o envio não soltou a trava"
    main._NEWSLETTER_TRAVA.release()
    assert [(e, k, j) for e, k, j, _ in saidas] == [
        ("a@exemplo.com", "mkt_sem_projeto", ""), ("b@exemplo.com", "mkt_so_pdf", "j9"),
        ("falha@exemplo.com", "mkt_so_pdf", "j8")]
    assert registros == [("a@exemplo.com", "mkt_sem_projeto", camp.REF_DA_CAMPANHA),
                         ("b@exemplo.com", "mkt_so_pdf", camp.REF_DA_CAMPANHA)], \
        "só o que SAIU entra na conta da semana"
    assert len(logs) == 1 and logs[0][0] == "campanha:disparo"
    assert "mkt_sem_projeto=1/1" in logs[0][1] and "mkt_so_pdf=1/2" in logs[0][1] and "falhas=1" in logs[0][1]
    assert "@" not in logs[0][1], "o registro do disparo não leva endereço"


def test_o_envio_que_quebra_tambem_solta_a_trava(monkeypatch):
    monkeypatch.setattr(main, "_log_error", lambda *a, **k: None)
    monkeypatch.setattr(main, "_NEWSLETTER_PAUSA_S", 0)
    assert main._NEWSLETTER_TRAVA.acquire(blocking=False)
    main._campanha_disparar(None)          # lista inválida: quebra logo de cara
    assert main._NEWSLETTER_TRAVA.acquire(blocking=False), "trava presa depois de um envio que quebrou"
    main._NEWSLETTER_TRAVA.release()


def test_o_botao_do_admin_conta_antes_e_pede_confirmacao():
    html = open(os.path.join(os.path.dirname(_BACKEND), "admin.html"), encoding="utf-8").read()
    ini = html.index("async function sendCampanha(")
    corpo = html[ini:html.index("async function scheduleNewsletter(", ini)]
    assert "loadCampanhaPublico()" in corpo and "_confirmaOuAvisa(" in corpo
    assert "/api/admin/campanha/send" in corpo and "confirm(" not in corpo.replace("_confirmaOuAvisa(", "")


# ─────────────────────────── controles positivos ───────────────────────────

def test_CONTROLE_o_classificador_deixa_passar_quem_deve():
    listas, fora = _classifica([_perfil(1)], [])
    assert _emails(listas, "mkt_sem_projeto") == ["pessoa1@exemplo.com"] and fora == {}


def test_CONTROLE_a_mesma_pessoa_e_barrada_quando_recusa():
    listas, fora = _classifica([_perfil(1, aceite=False)], [])
    assert not listas["mkt_sem_projeto"] and fora == {camp.MOTIVO_RECUSOU: 1}
