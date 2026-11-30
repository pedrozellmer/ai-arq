# -*- coding: utf-8 -*-
"""A newsletter espaça os envios e a edição do mês não chama pra conversa fora do e-mail.

🩸 30/10/2026 — a edição de outubro parou no 231º e-mail: cada envio abre conexão e
login novos no Google e, a ~35 por minuto, o Google derrubou o SMTP em ondas (e uma
boas-vindas caiu junto). A pausa entre mensagens baixa o ritmo.

🔑 27/11/2026 — o contato com cliente é só por e-mail: a edição não leva botão nem
link de WhatsApp; a dúvida vai por resposta ao e-mail.
"""
import main


def _envios(monkeypatch, pausa, n):
    dormiu = []
    enviados = []
    monkeypatch.setattr(main, "_NEWSLETTER_PAUSA_S", pausa)
    monkeypatch.setattr(main.time, "sleep", lambda s: dormiu.append(s))
    monkeypatch.setattr(main, "_send_email_smtp", lambda *a, **k: enviados.append(a[0]) or True)
    base = [("p%d@x.com" % i, "P%d" % i) for i in range(n)]
    r = main._newsletter_blast("x", "<p>{{SAUDACAO}}</p>", base, pular_quem_ja_recebeu=False)
    return r, dormiu, enviados


def test_pausa_entre_uma_mensagem_e_a_seguinte(monkeypatch):
    r, dormiu, enviados = _envios(monkeypatch, 3.0, 4)
    assert r == (4, 0)
    assert len(enviados) == 4
    assert dormiu == [3.0, 3.0, 3.0], dormiu


def test_teste_pro_admin_um_destinatario_nao_espera(monkeypatch):
    r, dormiu, _ = _envios(monkeypatch, 3.0, 1)
    assert r == (1, 0)
    assert dormiu == [], dormiu


def test_CONTROLE_sem_pausa_nao_dorme(monkeypatch):
    """Prova que o guarda de cima mede a pausa: com ela em 0, nada espera."""
    _r, dormiu, _ = _envios(monkeypatch, 0, 4)
    assert dormiu == []


def test_a_pausa_padrao_baixa_o_ritmo_de_outubro():
    # outubro: ~35 por minuto e o Google cortou; 88 de uma vez passou
    assert main._NEWSLETTER_PAUSA_S >= 2.0


def test_edicao_sem_whatsapp_e_com_a_marca_do_mes():
    html = main._NEWSLETTER_HTML
    assert "{{WPP}}" not in html and "whatsapp" not in html.lower()
    assert "responder este e-mail" in html
    assert "{{UNSUB}}" in html and "{{SAUDACAO}}" in html
    assert "utm_campaign=out26" not in html
    assert "utm_campaign=nov26" in html
    assert len(main._NEWSLETTER_SUBJECT) <= 52
