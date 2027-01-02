# -*- coding: utf-8 -*-
"""O chat não oferece o campo "Área total" pra serviço que não tem linha.

🩸 01/01/2027 (job aa8a6127) — o cliente pediu a demolição de piso. A planilha
não tinha linha de demolição (o desenho não trazia marcação dela), e o chat
respondeu que o campo "Área total" da revisão geraria a linha. Não gera: o
campo só preenche linha de m² que JÁ EXISTE e está em branco. E o cliente já
tinha informado a área no envio — as instruções do chat nunca diziam isso.

Duas coisas, as duas atrás da chave que já existia e está em 0
(CHAT_AREA_TOTAL_SO_EM_BRANCO — texto pra IA nasce desligado):
  · um item a mais no trecho REGRA_DA_AREA_TOTAL (serviço sem linha);
  · a área já informada entra nas instruções (`contexto_da_area_informada`).

E o jeito de provar antes de ligar: `ask(em_prova=True)`, só pela rota do
administrador, roda o trecho com a chave em 0 e não grava a conversa.
"""
import asyncio
import os
import sys
import types

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import agent  # noqa: E402
import main  # noqa: E402
from test_medicao_da_propria_prancha import _Item  # noqa: E402

CHAVE = "CHAT_AREA_TOTAL_SO_EM_BRANCO"
TIPOS = {"pdf": 0, "dxf": 0, "dwg": 1}
ITEM_NOVO = "Quando a busca não achar NENHUMA linha do serviço"
AREA_DITA = "ÁREA TOTAL JÁ INFORMADA"


def _fonte(nome):
    with open(os.path.join(os.path.dirname(_AQUI), nome), encoding="utf-8") as f:
        return f.read()


def _rodar(monkeypatch, area=None, **kw):
    """Roda o `ask` sem rede. Devolve (instruções, gravações, leituras da área)."""
    import llm_retry
    gravadas, lidas, vistos = [], [], []
    monkeypatch.setattr(agent, "_log_conversation", lambda *a, **k: gravadas.append(a))

    def _area(job_id):
        lidas.append(job_id)
        return area

    monkeypatch.setattr(agent, "area_informada_do_projeto", _area)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "teste-sem-rede")
    monkeypatch.setitem(sys.modules, "anthropic",
                        types.SimpleNamespace(Anthropic=lambda **k: object()))

    def _falso(client, **k):
        vistos.append(k)
        fim = types.SimpleNamespace(type="text", text="ok")
        return types.SimpleNamespace(content=[fim], stop_reason="end_turn")

    monkeypatch.setattr(llm_retry, "call_with_retry", _falso)
    agent.ask("ele01", "foque na demolição do piso", tipos_de_arquivo=TIPOS, **kw)
    assert vistos, "o modelo nem foi chamado"
    return vistos[0]["system"], gravadas, lidas


# ───────────────────────── nasce desligado ─────────────────────────

def test_NASCE_DESLIGADO_nada_muda_e_nao_ha_leitura_nova(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    system, gravadas, lidas = _rodar(monkeypatch, area=109.22)
    assert ITEM_NOVO not in system and AREA_DITA not in system
    assert lidas == [], "com a chave em 0 não pode haver leitura de rede nova"
    assert len(gravadas) == 1, "a conversa do cliente continua sendo gravada"


@pytest.mark.parametrize("valor", ["0", "", "true", "sim", "2"])
def test_CONTROLE_so_o_valor_1_liga(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    system, _, lidas = _rodar(monkeypatch, area=109.22)
    assert ITEM_NOVO not in system and AREA_DITA not in system and lidas == []


# ───────────────────────── ligado ─────────────────────────

def test_LIGADO_entram_o_item_novo_e_a_area_que_o_cliente_informou(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    system, _, lidas = _rodar(monkeypatch, area=109.22)
    assert lidas == ["ele01"]
    assert system.count(ITEM_NOVO) == 1
    assert system.count(AREA_DITA) == 1
    assert "o cliente informou 109,22 m² de área total" in system
    # o fato vem antes da regra, e a regra continua fechando as instruções
    assert system.index(AREA_DITA) < system.index("SÓ PREENCHE LINHA EM BRANCO")
    assert system.endswith(agent.REGRA_DA_AREA_TOTAL)


def test_LIGADO_sem_area_informada_so_entra_a_regra(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    system, _, lidas = _rodar(monkeypatch, area=None)
    assert lidas == ["ele01"]
    assert AREA_DITA not in system and system.count(ITEM_NOVO) == 1


# ───────────────────────── a área informada ─────────────────────────

@pytest.mark.parametrize("area", [None, "", "abc", 0, 0.0, -5, "-3", float("nan"),
                                  float("inf"), [], {}])
def test_sem_area_valida_nao_ha_o_que_dizer(area):
    assert agent.contexto_da_area_informada(area) == ""


@pytest.mark.parametrize("area,texto", [
    (109.22, "109,22 m²"), (109.0, "109 m²"), ("109.5", "109,5 m²"),
    (1234.567, "1234,57 m²"), (0.4, "0,4 m²"), (100, "100 m²"), (120.10, "120,1 m²"),
])
def test_a_area_sai_como_o_cliente_le(area, texto):
    t = agent.contexto_da_area_informada(area)
    assert "informou %s de área total" % texto in t
    assert t.startswith("\n\n") and "{" not in t and "}" not in t


def test_a_leitura_da_area_nunca_levanta(monkeypatch):
    def _quebra(*a, **k):
        raise OSError("sem rede")
    monkeypatch.setattr(agent, "_pedir_json_ao_supabase", _quebra)
    assert agent.area_informada_do_projeto("ele01") is None
    monkeypatch.setattr(agent, "_pedir_json_ao_supabase", lambda *a, **k: [])
    assert agent.area_informada_do_projeto("ele01") is None
    pedidos = []

    def _ok(url, *a, **k):
        pedidos.append(url)
        return [{"user_total_area": 87.5}]
    monkeypatch.setattr(agent, "_pedir_json_ao_supabase", _ok)
    assert agent.area_informada_do_projeto("ele 01&x=1") == 87.5
    assert "select=user_total_area" in pedidos[0]
    assert "job_id=eq.ele%2001%26x%3D1" in pedidos[0], "o job vai escapado na URL"


# ───────────────────────── o texto do item novo ─────────────────────────

def test_o_item_novo_diz_primeiro_o_que_fazer():
    t = agent.REGRA_DA_AREA_TOTAL
    i = t.index(ITEM_NOVO)
    item = t[i:]
    assert item.index("diga que a planilha não tem linha desse serviço") < item.index(
        'NÃO ofereça o campo "Área total" nesse caso')
    assert "enviar a prancha em que o serviço aparece marcado" in item
    assert "não cria linha nova" in item
    # 02/01/2027, prova em produção: sem esta frase a resposta terminava em
    # "com a prancha correta, o motor cria a linha e mede a área" — promessa
    # que a leitura não garante (só mede o que estiver marcado).
    promessa = "Não prometa que a linha vai ser criada nem que a quantidade vai ser medida"
    assert promessa in item
    assert item.index("enviar a prancha em que o serviço aparece marcado") < item.index(promessa)
    assert "só mede o que estiver marcado no desenho" in item
    assert "{" not in t and "}" not in t, "o SYSTEM_PROMPT passa por .format()"
    # um item por linha, como os outros do trecho
    assert t.count("\n- ") == 4


def test_PREMISSA_informar_a_area_nao_cria_linha():
    """O item novo afirma que o campo não cria linha. Se um dia criar, o chat
    passa a mentir — este teste avisa."""
    itens = [_Item("Piso cerâmico — sala", "m²", 0),
             _Item("Parede de alvenaria", "m²", 40.0, obs="medido")]
    main._apply_area_honesty(itens, 109.22, "informado", apenas_preencher=True)
    assert len(itens) == 2
    assert not any("demoli" in (i.description or "").lower() for i in itens)


def test_PREMISSA_o_pdf_anexado_a_projeto_com_cad_fica_fora():
    """O item novo diz que o PDF anexado depois a um projeto com CAD normalmente
    não é lido. É o que a rota do anexo faz (a exceção é o PDF de outra
    disciplina, por isso o "normalmente")."""
    src = _fonte("main.py")
    i = src.index("Se há CAD (dwg/dxf), processa SÓ o CAD e descarta os PDFs")
    trecho = src[i:i + 9000]
    assert "file_paths = _cads + _pdfs_ficam" in trecho
    assert "pdfs_de_outra_disciplina" in trecho
    assert "normalmente" in agent.REGRA_DA_AREA_TOTAL[agent.REGRA_DA_AREA_TOTAL.index(ITEM_NOVO):]


# ───────────────────────── o modo de prova ─────────────────────────

def test_EM_PROVA_o_trecho_roda_com_a_chave_em_0_e_a_conversa_nao_e_gravada(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    system, gravadas, lidas = _rodar(monkeypatch, area=109.22, em_prova=True)
    assert system.count(ITEM_NOVO) == 1 and system.count(AREA_DITA) == 1
    assert lidas == ["ele01"]
    assert gravadas == [], "pergunta de prova não pode aparecer na conversa do cliente"


def test_EM_PROVA_nem_o_erro_e_gravado(monkeypatch):
    gravadas = []
    monkeypatch.setattr(agent, "_log_conversation", lambda *a, **k: gravadas.append(a))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    r = agent.ask("ele01", "pergunta", tipos_de_arquivo=TIPOS, em_prova=True)
    assert r["answer"] == "API key não configurada." and gravadas == []
    agent.ask("ele01", "pergunta", tipos_de_arquivo=TIPOS)
    assert len(gravadas) == 1, "CONTROLE: fora da prova o erro é gravado"


def test_o_alerta_de_lacuna_mora_dentro_do_registro_da_conversa():
    """Premissa do modo de prova: não gravar a conversa também cala o alerta
    ao dono. Se o alerta sair de dentro do registro, a prova passa a alarmar."""
    src = _fonte("agent.py")
    i = src.index("def _log_conversation(")
    corpo = src[i:src.index("\ndef ", i + 10)]
    assert "_alerta_lacuna(job_id, question)" in corpo
    assert src.count("_alerta_lacuna(job_id, question)") == 1


class _Pedido:
    def __init__(self, corpo):
        self._corpo = corpo

    async def body(self):
        return self._corpo


def _chamar_a_rota(monkeypatch, corpo, admin=True):
    chamadas = []

    def _admin(request):
        if not admin:
            raise main.HTTPException(403, "só admin")

    def _ask(**kw):
        chamadas.append(kw)
        return {"answer": "resposta", "tool_calls": [], "iterations": 1}

    monkeypatch.setattr(main, "_require_admin", _admin)
    monkeypatch.setattr(agent, "ask", _ask)
    monkeypatch.setattr(agent, "tipos_de_arquivo_do_projeto", lambda j: TIPOS)
    try:
        r = asyncio.run(main.admin_chat_prova("ele01", _Pedido(corpo)))
    except main.HTTPException as e:
        return e, chamadas
    return r, chamadas


def test_a_rota_de_prova_roda_em_prova_e_sem_historia(monkeypatch):
    r, chamadas = _chamar_a_rota(monkeypatch, '{"question": "  e a demolição?  "}'.encode("utf-8"))
    assert r["status"] == "ok" and r["em_prova"] is True and r["answer"] == "resposta"
    assert chamadas == [{"job_id": "ele01", "question": "e a demolição?", "history": None,
                         "tipos_de_arquivo": TIPOS, "em_prova": True}]


def test_a_rota_de_prova_e_so_do_administrador(monkeypatch):
    e, chamadas = _chamar_a_rota(monkeypatch, b'{"question": "oi?"}', admin=False)
    assert getattr(e, "status_code", None) == 403 and chamadas == []


@pytest.mark.parametrize("corpo", [b"", b"{}", b'{"question": " "}', b'{"question": 5}',
                                   b"nao e json", b'["question"]'])
def test_a_rota_de_prova_recusa_pergunta_vazia(monkeypatch, corpo):
    e, chamadas = _chamar_a_rota(monkeypatch, corpo)
    assert getattr(e, "status_code", None) == 400 and chamadas == []


def test_a_rota_do_CLIENTE_nunca_roda_em_prova():
    src = _fonte("main.py")
    i = src.index('@app.post("/api/agent/ask")')
    rota = src[i:src.index("\n@app.", i + 10)]
    assert "em_prova" not in rota
    j = src.index('@app.post("/api/admin/chat-prova/{job_id}")')
    prova = src[j:src.index("\n@app.", j + 10)]
    assert prova.index("_require_admin(request)") < prova.index("request.body()")
    assert "run_in_threadpool(\n            ask," in prova and "em_prova=True" in prova
    assert src.count("em_prova=True") == 1
