# -*- coding: utf-8 -*-
"""O CONECTOR do AI.arq no Claude — Fase 1, login de verdade (06/12/2026).

Nasceu dos guardas da prova de setembro (Fase 0), que saiu neste commit. Eles
EXECUTAM as rotas de verdade pelo `main.app` (TestClient, sem o startup) e
fazem o caminho inteiro de um cliente OAuth: descoberta → /authorize → tela do
site → permitir (com a sessão do site) → código → chave → chamada MCP →
renovação. O banco é um dublê na memória (o de `test_conector_guarda`); a
sessão do site é um dublê que só conhece duas contas FICTÍCIAS.

O que a Fase 1 tem que recusar está aqui: quem não está logado, conta fora da
lista, documento do cliente que não confere, código reusado, verificador
errado, retorno fora da lista, chave inventada, sessão do site no /mcp, chave
do conector no /api, banco fora do ar virando "chave ruim".
"""
import base64
import hashlib
import os
import sys
import urllib.parse

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import main  # noqa: E402
import conector as ct  # noqa: E402
import conector_guarda as cg  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from test_conector_guarda import Dublê  # noqa: E402

CLAUDE = "https://claude.ai/api/mcp/auth_callback"
RECURSO = "https://api.ai.arq.br/mcp"
EMISSOR = "https://api.ai.arq.br"
URL_PRM = "https://api.ai.arq.br/.well-known/oauth-protected-resource/mcp"
CID = "https://claude.ai/oauth/mcp-oauth-client-metadata"
VERIF = "verificador-de-teste-" + "x" * 40
ANA = {"id": "11111111-1111-1111-1111-111111111111", "email": "ana@exemplo.test"}
BIA = {"id": "22222222-2222-2222-2222-222222222222", "email": "bia@exemplo.test"}
SESSOES = {"sessao-da-ana": ANA, "sessao-da-bia": BIA}
DOC = {"buscado": True, "http": 200, "client_id_confere": True, "client_name": "Claude",
       "redirect_uris": [CLAUDE, "https://claude.com/api/mcp/auth_callback",
                         "http://localhost/callback", "http://127.0.0.1/callback"],
       "auth_method": "none"}


def _desafio(v=VERIF):
    return base64.urlsafe_b64encode(hashlib.sha256(v.encode("ascii")).digest()).rstrip(b"=").decode()


class Banco(Dublê):
    """O dublê da guarda, com id em forma de uuid (a rota de desligar confere)."""

    def inserir(self, linha):
        feitas = super().inserir(linha)
        novo = "00000000-0000-4000-8000-%012d" % self.n
        self.linhas[-1]["id"] = feitas[0]["id"] = novo
        return feitas


def _sessao(request):
    a = request.headers.get("authorization") or ""
    return SESSOES.get(a[7:]) if a.lower().startswith("bearer ") else None


@pytest.fixture
def cli(monkeypatch):
    logs = []
    monkeypatch.setattr(ct, "_REGISTRAR", lambda *a: logs.append(a))
    # a fila de log roda em thread; aqui síncrono, pra o teste ler na hora
    monkeypatch.setattr(ct, "_registrar",
                        lambda etapa, dados, *a, **k: logs.append(("conector:" + etapa, dict(dados))))
    buscas = []
    monkeypatch.setattr(ct, "_buscar_cimd", lambda cid: buscas.append(cid) or dict(DOC))
    for guardado in (ct._CODIGOS, ct._CIMD_CACHE, ct._ULTIMA_CHAVE_EMITIDA, ct._FREIOS, cg._REPETICOES):
        guardado.clear()
    banco = Banco()
    monkeypatch.setattr(ct, "_BANCO", banco)
    monkeypatch.setattr(ct, "_QUEM_E", _sessao)
    monkeypatch.setenv("CONECTOR", "1")
    monkeypatch.setenv("CONECTOR_CONTAS", "ana@exemplo.test")
    c = TestClient(main.app, base_url="https://api.ai.arq.br")
    c.logs, c.buscas, c.banco = logs, buscas, banco
    return c


def _pedido(**troca):
    q = {"response_type": "code", "client_id": CID, "redirect_uri": CLAUDE, "state": "estado-1",
         "scope": "ler", "code_challenge": _desafio(), "code_challenge_method": "S256",
         "resource": RECURSO}
    q.update(troca)
    return q


def _permitir(cli, q, sessao="sessao-da-ana"):
    h = {"Authorization": "Bearer " + sessao} if sessao else {}
    return cli.post("/conector/permitir", json=q, headers=h)


def _codigo(cli, **troca):
    q = _pedido(**troca)
    r = _permitir(cli, q)
    assert r.status_code == 200, r.text
    loc = urllib.parse.urlsplit(r.json()["ir_para"])
    return q, urllib.parse.parse_qs(loc.query), loc


def _chave(cli):
    q, qs, _ = _codigo(cli)
    r = cli.post("/token", data={
        "grant_type": "authorization_code", "code": qs["code"][0], "client_id": CID,
        "redirect_uri": CLAUDE, "code_verifier": VERIF, "resource": RECURSO})
    assert r.status_code == 200, r.text
    return r.json()


def _mcp(cli, corpo, chave=None, **cab):
    h = dict(cab)
    if chave:
        h["Authorization"] = "Bearer " + chave
    return cli.post("/mcp", json=corpo, headers=h)


def _init(versao="2025-06-18"):
    return {"jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {"protocolVersion": versao, "capabilities": {},
                       "clientInfo": {"name": "claude-ai", "version": "0.1.0"}}}


# ══════════════════════════════════════════════════════════════════════════
#  1 · o caminho que o Claude faz, do começo ao fim
# ══════════════════════════════════════════════════════════════════════════
def test_CONTROLE_o_caminho_inteiro_do_claude(cli):
    r = _mcp(cli, _init())
    assert r.status_code == 401
    www = r.headers["www-authenticate"]
    assert www.startswith("Bearer ") and f'resource_metadata="{URL_PRM}"' in www

    prm = cli.get("/.well-known/oauth-protected-resource/mcp").json()
    assert prm["resource"] == "https://api.ai.arq.br/mcp", "tem que bater BYTE A BYTE com a URL colada"
    assert prm["authorization_servers"] == [EMISSOR]

    meta = cli.get("/.well-known/oauth-authorization-server").json()
    assert meta["issuer"] == EMISSOR, "issuer tem que ser idêntico ao anunciado no PRM"
    assert meta["client_id_metadata_document_supported"] is True
    assert "none" in meta["token_endpoint_auth_methods_supported"], "sem 'none' o Claude não usa CIMD"
    assert meta["code_challenge_methods_supported"] == ["S256"], "sem isto o cliente MCP recusa"
    assert "registration_endpoint" not in meta, "DCR fica de fora: CIMD primeiro (decisão de 21/09)"

    ida = cli.get("/authorize", params=_pedido(), follow_redirects=False)
    assert ida.status_code == 302 and ida.headers["location"].startswith("https://ai.arq.br/conectar.html#")
    assert cli.post("/conector/conferir", json=_pedido()).json()["ok"] is True

    q, qs, loc = _codigo(cli)
    assert f"{loc.scheme}://{loc.netloc}{loc.path}" == CLAUDE
    assert qs["state"] == ["estado-1"] and qs["iss"] == [EMISSOR]

    tok = cli.post("/token", data={
        "grant_type": "authorization_code", "code": qs["code"][0], "client_id": CID,
        "redirect_uri": CLAUDE, "code_verifier": VERIF, "resource": RECURSO})
    assert tok.status_code == 200
    assert tok.headers["cache-control"] == "no-store"
    t = tok.json()
    assert t["token_type"] == "Bearer" and t["expires_in"] == ct.VIDA_CHAVE and t["refresh_token"]

    r = _mcp(cli, _init(), t["access_token"])
    assert r.status_code == 200 and r.json()["result"]["protocolVersion"] == "2025-06-18"
    assert r.json()["result"]["capabilities"] == {"tools": {"listChanged": False}}
    assert _mcp(cli, {"jsonrpc": "2.0", "method": "notifications/initialized"},
                t["access_token"]).status_code == 202
    ferr = _mcp(cli, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}, t["access_token"],
                **{"MCP-Protocol-Version": "2025-06-18"}).json()["result"]["tools"]
    assert [f["name"] for f in ferr] == ["teste_de_conexao"]
    assert ferr[0]["annotations"]["readOnlyHint"] is True
    res = _mcp(cli, {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                     "params": {"name": "teste_de_conexao", "arguments": {}}},
               t["access_token"], **{"MCP-Protocol-Version": "2025-06-18"}).json()["result"]
    assert res["isError"] is False
    assert "Conectado" in res["content"][0]["text"] and "2025-06-18" in res["content"][0]["text"]


def test_ping_e_versao_desconhecida_no_initialize(cli):
    t = _chave(cli)
    assert _mcp(cli, {"jsonrpc": "2.0", "id": 9, "method": "ping"}, t["access_token"]).json() == {
        "jsonrpc": "2.0", "id": 9, "result": {}}
    r = _mcp(cli, _init("1999-01-01"), t["access_token"]).json()
    assert r["result"]["protocolVersion"] in ct.VERSOES, "versão que não atendemos: responde a nossa"


# ══════════════════════════════════════════════════════════════════════════
#  2 · o que a prova tem que recusar (a Fase 1 herda este código)
# ══════════════════════════════════════════════════════════════════════════
def test_codigo_nao_serve_duas_vezes(cli):
    q, qs, _ = _codigo(cli)
    dados = {"grant_type": "authorization_code", "code": qs["code"][0], "client_id": CID,
             "redirect_uri": CLAUDE, "code_verifier": VERIF}
    assert cli.post("/token", data=dados).status_code == 200
    r = cli.post("/token", data=dados)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


@pytest.mark.parametrize("campo,valor", [
    ("code_verifier", "outro-verificador-" + "y" * 40),
    ("redirect_uri", "https://claude.com/api/mcp/auth_callback"),
    ("client_id", "https://claude.ai/oauth/outro"),
    ("resource", "https://api.ai.arq.br/outro"),
])
def test_token_recusa_o_que_nao_confere(cli, campo, valor):
    q, qs, _ = _codigo(cli)
    dados = {"grant_type": "authorization_code", "code": qs["code"][0], "client_id": CID,
             "redirect_uri": CLAUDE, "code_verifier": VERIF, "resource": RECURSO}
    dados[campo] = valor
    r = cli.post("/token", data=dados)
    assert r.status_code == 400 and r.json()["error"] in ("invalid_grant", "invalid_target"), r.text
    assert "access_token" not in r.text


def test_codigo_vencido_nao_vale(cli, monkeypatch):
    q, qs, _ = _codigo(cli)
    agora = ct._agora()
    monkeypatch.setattr(ct, "_agora", lambda: agora + ct.VIDA_CODIGO + 1)
    r = cli.post("/token", data={
        "grant_type": "authorization_code", "code": qs["code"][0], "client_id": CID,
        "redirect_uri": CLAUDE, "code_verifier": VERIF})
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


@pytest.mark.parametrize("troca", [
    {"redirect_uri": "https://atacante.example/callback"},
    {"redirect_uri": "http://claude.ai/api/mcp/auth_callback"},
    {"redirect_uri": "https://claude.ai/api/mcp/auth_callback/../../x"},
    {"redirect_uri": ""},
    {"client_id": ""},
])
def test_cliente_ou_retorno_ruim_para_na_TELA_sem_redirect(cli, troca):
    """Retorno não conferido: o erro NUNCA redireciona (redirect aberto) — nem
    no /authorize, nem no permitir, nem no cancelar."""
    q = _pedido(**troca)
    tela = cli.get("/authorize", params=q, follow_redirects=False)
    assert tela.status_code == 400 and "location" not in tela.headers
    for rota in ("/conector/permitir", "/conector/negar", "/conector/conferir"):
        r = cli.post(rota, json=q, headers={"Authorization": "Bearer sessao-da-ana"})
        assert r.status_code == 400 and r.json()["ok"] is False and "ir_para" not in r.text, rota
    assert not ct._CODIGOS


@pytest.mark.parametrize("troca,erro", [
    ({"code_challenge_method": "plain"}, "invalid_request"),
    ({"code_challenge": ""}, "invalid_request"),
    ({"code_challenge_method": ""}, "invalid_request"),
    ({"response_type": "token"}, "unsupported_response_type"),
    ({"resource": "https://outro.example/mcp"}, "invalid_target"),
])
def test_resto_ruim_VOLTA_pro_claude_com_o_erro(cli, troca, erro):
    """Com o retorno conferido, o erro do /authorize volta por redirect com
    state e iss (OAuth 2.1 §4.1.2.1) — e nenhum código nasce, nem pela tela."""
    q = _pedido(**troca)
    r = cli.get("/authorize", params=q, follow_redirects=False)
    assert r.status_code == 302, r.text
    loc = urllib.parse.urlsplit(r.headers["location"])
    qs = urllib.parse.parse_qs(loc.query)
    assert f"{loc.scheme}://{loc.netloc}{loc.path}" == CLAUDE
    assert qs["error"] == [erro] and qs["state"] == ["estado-1"] and qs["iss"] == [EMISSOR]
    assert "code" not in qs
    p = _permitir(cli, q)
    assert p.status_code == 400 and p.json()["ok"] is False and "ir_para" not in p.text
    assert not ct._CODIGOS


def test_loopback_do_claude_code_e_aceito(cli):
    q, qs, loc = _codigo(cli, redirect_uri="http://localhost:53682/callback",
                         client_id="https://claude.ai/oauth/claude-code-client-metadata")
    assert loc.netloc == "localhost:53682" and qs["code"]


def test_barra_final_no_resource_passa(cli):
    q, qs, _ = _codigo(cli, resource=RECURSO + "/")
    assert qs["code"]


@pytest.mark.parametrize("cab", [
    None, "Bearer inventada", "Basic dXNlcjpzZW5oYQ==", "Bearer ",
])
def test_mcp_sem_chave_valida_pede_login(cli, cab):
    h = {"Authorization": cab} if cab is not None else {}
    r = cli.post("/mcp", json=_init(), headers=h)
    assert r.status_code == 401
    assert f'resource_metadata="{URL_PRM}"' in r.headers["www-authenticate"]
    assert "result" not in r.json()


def test_chave_vencida_pede_login_com_invalid_token(cli, monkeypatch):
    t = _chave(cli)
    agora = ct._agora()
    monkeypatch.setattr(ct, "_agora", lambda: agora + ct.VIDA_CHAVE + 1)
    r = _mcp(cli, _init(), t["access_token"])
    assert r.status_code == 401 and 'error="invalid_token"' in r.headers["www-authenticate"]


def test_jwt_do_site_nao_abre_o_mcp(cli):
    """A chave do conector é um sorteio em memória; um JWT do Supabase (o login
    do site) não pode valer aqui."""
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4Iiwicm9sZSI6ImF1dGhlbnRpY2F0ZWQifQ.assinatura"
    assert _mcp(cli, _init(), jwt).status_code == 401


# ══════════════════════════════════════════════════════════════════════════
#  3 · renovação (pergunta 5)
# ══════════════════════════════════════════════════════════════════════════
def _renovar(cli, renov):
    return cli.post("/token", data={"grant_type": "refresh_token",
                                                 "refresh_token": renov, "client_id": CID})


def test_renovacao_troca_o_par_e_a_velha_morre(cli, monkeypatch):
    t = _chave(cli)
    r1 = _renovar(cli, t["refresh_token"])
    assert r1.status_code == 200
    n = r1.json()
    assert n["access_token"] != t["access_token"] and n["refresh_token"] != t["refresh_token"]
    assert _mcp(cli, _init(), n["access_token"]).status_code == 200
    # retry de rede dentro da janela: o MESMO par, não um terceiro
    assert _renovar(cli, t["refresh_token"]).json() == n
    agora = ct._agora()
    monkeypatch.setattr(ct, "_agora", lambda: agora + ct.JANELA_REPETICAO + 1)
    r3 = _renovar(cli, t["refresh_token"])
    assert r3.status_code == 400 and r3.json()["error"] == "invalid_grant"


def test_renovacao_inventada_ou_de_outro_cliente(cli):
    assert _renovar(cli, "inventada").json()["error"] == "invalid_grant"
    t = _chave(cli)
    r = cli.post("/token", data={"grant_type": "refresh_token",
                                              "refresh_token": t["refresh_token"],
                                              "client_id": "https://claude.ai/oauth/outro"})
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def test_token_so_aceita_formulario(cli):
    r = cli.post("/token", json={"grant_type": "refresh_token", "refresh_token": "x"})
    assert r.status_code == 400 and r.json()["error"] == "invalid_request"
    r = cli.post("/token", data={"grant_type": "password"})
    assert r.json()["error"] == "unsupported_grant_type"


# ══════════════════════════════════════════════════════════════════════════
#  4 · transporte
# ══════════════════════════════════════════════════════════════════════════
def test_get_e_delete_no_mcp_sao_405(cli):
    for metodo in ("GET", "DELETE"):
        r = cli.request(metodo, "/mcp")
        assert r.status_code == 405 and r.headers["allow"] == "POST"


def test_metodo_e_ferramenta_desconhecidos(cli):
    t = _chave(cli)["access_token"]
    assert _mcp(cli, {"jsonrpc": "2.0", "id": 5, "method": "resources/list"}, t).json()["error"]["code"] == -32601
    r = _mcp(cli, {"jsonrpc": "2.0", "id": 6, "method": "tools/call",
                   "params": {"name": "apagar_tudo", "arguments": {}}}, t).json()
    assert r["error"]["code"] == -32602


def test_corpo_ilegivel_e_400(cli):
    t = _chave(cli)["access_token"]
    r = cli.post("/mcp", content=b"{nao e json", headers={
        "Authorization": "Bearer " + t, "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32700


def test_lote_e_recusado(cli):
    """Lote JSON-RPC saiu na 2025-06-18 e não negociamos a 2025-03-26."""
    t = _chave(cli)["access_token"]
    r = _mcp(cli, [{"jsonrpc": "2.0", "id": 1, "method": "ping"},
                   {"jsonrpc": "2.0", "id": 2, "method": "tools/list"}], t)
    assert r.status_code == 400 and r.json()["error"]["code"] == -32600


def test_id_volta_com_o_mesmo_tipo(cli):
    t = _chave(cli)["access_token"]
    assert _mcp(cli, {"jsonrpc": "2.0", "id": "123", "method": "ping"}, t).json()["id"] == "123"
    assert _mcp(cli, {"jsonrpc": "2.0", "id": 7, "method": "ping"}, t).json()["id"] == 7


# ══════════════════════════════════════════════════════════════════════════
#  4b · o cliente da spec 2026-07-28 tem que VOLTAR ao initialize
# ══════════════════════════════════════════════════════════════════════════
_META = {"io.modelcontextprotocol/protocolVersion": "2026-07-28",
         "io.modelcontextprotocol/clientCapabilities": {}}


@pytest.mark.parametrize("corpo,cab", [
    ({"jsonrpc": "2.0", "id": 1, "method": "server/discover", "params": {"_meta": _META}},
     {"MCP-Protocol-Version": "2026-07-28", "Mcp-Method": "server/discover"}),
    ({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {"_meta": _META}}, {}),
    ({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}, {"MCP-Protocol-Version": "2026-07-28"}),
    ({"jsonrpc": "2.0", "id": 5, "method": "server/discover"}, {}),
    ({"jsonrpc": "2.0", "id": 4, "method": "tools/call",
      "params": {"name": "teste_de_conexao", "arguments": {}}}, {"MCP-Protocol-Version": "2099-01-01"}),
])
def test_pedido_moderno_recebe_400_de_corpo_VAZIO(cli, corpo, cab):
    """🔑 Corpo vazio é o único sinal sem ambiguidade (spec 2026-07-28,
    Backward Compatibility). Com -32022/-32020/-32601 o cliente conclui que o
    servidor é moderno e NÃO volta — e a prova morreria calada."""
    t = _chave(cli)["access_token"]
    r = _mcp(cli, corpo, t, **cab)
    assert r.status_code == 400
    assert r.content == b"", r.content
    assert "mcp-session-id" not in {k.lower() for k in r.headers}


def test_depois_da_recusa_o_initialize_funciona(cli):
    t = _chave(cli)["access_token"]
    assert _mcp(cli, {"jsonrpc": "2.0", "id": 1, "method": "server/discover",
                      "params": {"_meta": _META}}, t,
                **{"MCP-Protocol-Version": "2026-07-28"}).status_code == 400
    r = _mcp(cli, _init("2025-11-25"), t)
    assert r.status_code == 200 and r.json()["result"]["protocolVersion"] == "2025-11-25"


def test_initialize_nunca_e_recusado_pela_versao(cli):
    """No initialize, 400/404/405 faz o cliente 2025 tentar o transporte antigo
    (GET de SSE) — e o nosso GET é 405. Versão estranha no initialize = a nossa."""
    t = _chave(cli)["access_token"]
    for v in ("2026-07-28", "2025-03-26", ""):
        r = _mcp(cli, _init(v), t, **{"MCP-Protocol-Version": "2026-07-28"})
        assert r.status_code == 200 and r.json()["result"]["protocolVersion"] == ct.VERSAO_PADRAO


def test_CONTROLE_versao_de_2025_no_cabecalho_passa(cli):
    t = _chave(cli)["access_token"]
    for v in ct.VERSOES + ("",):
        h = {"MCP-Protocol-Version": v} if v else {}
        assert _mcp(cli, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}, t, **h).status_code == 200


# ══════════════════════════════════════════════════════════════════════════
#  4c · dois endereços, chaves que não se misturam
# ══════════════════════════════════════════════════════════════════════════
@pytest.fixture
def direto(cli):
    c = TestClient(main.app, base_url="https://ai-arq.onrender.com")
    c.logs = cli.logs
    return c


def test_o_endereco_direto_anuncia_ele_mesmo(direto):
    prm = direto.get("/.well-known/oauth-protected-resource/mcp").json()
    assert prm["resource"] == "https://ai-arq.onrender.com/mcp"
    assert prm["authorization_servers"] == ["https://ai-arq.onrender.com"]
    meta = direto.get("/.well-known/oauth-authorization-server").json()
    assert meta["issuer"] == "https://ai-arq.onrender.com"
    assert meta["token_endpoint"] == "https://ai-arq.onrender.com/token"


def test_host_forjado_nao_muda_o_que_e_anunciado(cli):
    r = cli.get("/.well-known/oauth-protected-resource/mcp", headers={"Host": "atacante.example"})
    assert r.json()["resource"] == RECURSO
    r = cli.get("/.well-known/oauth-authorization-server", headers={"Host": "atacante.example"})
    assert r.json()["issuer"] == EMISSOR


def test_chave_de_um_endereco_nao_abre_o_outro(cli, direto):
    t = _chave(cli)["access_token"]
    r = direto.post("/mcp", json=_init(), headers={"Authorization": "Bearer " + t})
    assert r.status_code == 401 and 'error="invalid_token"' in r.headers["www-authenticate"]
    assert "ai-arq.onrender.com/.well-known" in r.headers["www-authenticate"]


def test_codigo_de_um_endereco_nao_troca_no_outro(cli, direto):
    q, qs, _ = _codigo(cli)
    r = direto.post("/token", data={"grant_type": "authorization_code", "code": qs["code"][0],
                                    "client_id": CID, "redirect_uri": CLAUDE, "code_verifier": VERIF})
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def test_prm_e_emissor_tambem_nos_caminhos_de_reserva(cli):
    """O Claude cai pra raiz do PRM e pro openid-configuration; o mesmo JSON."""
    a = cli.get("/.well-known/oauth-protected-resource/mcp").json()
    assert cli.get("/.well-known/oauth-protected-resource").json() == a
    b = cli.get("/.well-known/oauth-authorization-server").json()
    assert cli.get("/.well-known/openid-configuration").json() == b


def test_401_tem_a_forma_que_o_claude_espera(cli):
    r = _mcp(cli, _init())
    assert r.status_code == 401 and r.json()["error"] == "invalid_token"
    assert 'error="invalid_token"' not in r.headers["www-authenticate"], (
        "sem chave nenhuma não é chave inválida")


def test_a_tela_mostra_quem_pede(cli):
    """Quem diz à tela o que mostrar é o SERVIDOR, e pelos hosts: o nome que
    está no documento quem escreve é o próprio cliente."""
    assert cli.post("/conector/conferir", json=_pedido()).json() == {
        "ok": True, "cliente": "claude.ai", "volta": "claude.ai"}
    local = cli.post("/conector/conferir", json=_pedido(redirect_uri="http://localhost:51234/callback")).json()
    assert local["volta"] == "este computador (localhost)"


def test_o_ip_nunca_vai_pro_log(cli):
    t = _chave(cli)
    _mcp(cli, _init(), t["access_token"], **{"CF-Connecting-IP": "160.79.105.7", "CF-Ray": "abc123-GRU"})
    cli.get("/authorize", params=_pedido(), headers={"CF-Connecting-IP": "200.10.20.30"})
    tudo = repr(cli.logs)
    assert "160.79.105.7" not in tudo and "200.10.20.30" not in tudo
    ultimo = [d for e, d in cli.logs if e == "conector:mcp"][-1]
    assert ultimo["cf_ray"] == "abc123-GRU" and ultimo["zona_ai_arq"] is True


# ══════════════════════════════════════════════════════════════════════════
#  5 · o que a prova precisa ANOTAR — e o que nunca pode anotar
# ══════════════════════════════════════════════════════════════════════════
def test_o_log_responde_as_perguntas_e_nunca_leva_segredo(cli):
    t = _chave(cli)
    _mcp(cli, _init(), t["access_token"], **{"CF-Connecting-IP": "160.79.105.7",
                                              "Origin": "https://claude.ai"})
    etapas = [e for e, _ in cli.logs]
    for e in ("conector:permitiu", "conector:token", "conector:mcp"):
        assert e in etapas, etapas
    ultimo = [d for e, d in cli.logs if e == "conector:mcp"][-1]
    assert ultimo["faixa_claude"] is True, "pergunta 4: veio da faixa do Claude?"
    assert ultimo["origin"] == "https://claude.ai", "pergunta 6"
    assert ultimo["versao_pedida"] == "2025-06-18", "pergunta 2"
    assert ultimo["chave"] == "ok", "pergunta 1"
    tudo = repr(cli.logs)
    for segredo in (t["access_token"], t["refresh_token"], VERIF):
        assert segredo not in tudo, "segredo no error_log"
    assert not any("code=" in repr(d) for _, d in cli.logs)


def test_a_assinatura_da_1038_fica_marcada(cli):
    """Chave emitida e, logo depois, chamada SEM ela: é o que a prova caça."""
    _chave(cli)
    _mcp(cli, {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
         **{"CF-Connecting-IP": "160.79.104.1", "User-Agent": "Claude-User"})
    d = [d for e, d in cli.logs if e == "conector:mcp-sem-chave"][-1]
    assert d["seg_desde_ultima_chave_deste_host"] is not None and d["seg_desde_ultima_chave_deste_host"] < 5
    assert d["suspeita_1038"] is True


def test_a_sonda_de_cadastro_nao_e_a_assinatura(cli, direto):
    """A sonda do Claude ao adicionar o conector (initialize via python-httpx,
    sem chave) é legítima; e a chave emitida no OUTRO host não conta."""
    _chave(cli)
    _mcp(cli, _init("2025-11-25"), **{"User-Agent": "python-httpx/0.28.1"})
    d = [d for e, d in cli.logs if e == "conector:mcp-sem-chave"][-1]
    assert d["suspeita_1038"] is False
    direto.post("/mcp", json=_init(), headers={"User-Agent": "Claude-User"})
    d = [d for e, d in cli.logs if e == "conector:mcp-sem-chave"][-1]
    assert d["host"] == "ai-arq.onrender.com" and d["seg_desde_ultima_chave_deste_host"] is None
    assert d["suspeita_1038"] is False


def test_cimd_so_e_buscado_em_host_do_claude():
    """O documento CIMD é buscado pelo servidor: URL qualquer = SSRF."""
    assert ct._buscar_cimd("https://169.254.169.254/latest/meta-data") == {
        "buscado": False, "motivo": "host fora da lista"}
    assert ct._buscar_cimd("http://claude.ai/oauth/x")["buscado"] is False
    assert ct._buscar_cimd("https://claude.ai.atacante.example/x")["buscado"] is False


def test_a_tela_busca_o_cimd_do_claude(cli):
    cli.get("/authorize", params=_pedido(), follow_redirects=False)
    assert cli.buscas == [CID]
    info = [d for e, d in cli.logs if e == "conector:autorizar"][-1]
    assert info["cimd"] == DOC and info["recusado"] == ""


def test_a_tela_nao_pode_ser_emoldurada(cli):
    """A única página que o SERVIDOR ainda desenha é a de recusa."""
    tela = cli.get("/authorize", params=_pedido(redirect_uri="https://atacante.example/c"), follow_redirects=False)
    assert tela.status_code == 400
    assert tela.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in tela.headers["content-security-policy"]


def test_campo_malicioso_na_tela_vai_escapado(cli):
    tela = cli.get("/authorize", params=_pedido(state="\"'><script>alert(1)</script>"))
    assert "<script>alert(1)" not in tela.text


# ══════════════════════════════════════════════════════════════════════════
#  6 · a prova se desliga
# ══════════════════════════════════════════════════════════════════════════
ROTAS = [("GET", "/.well-known/oauth-protected-resource/mcp"),
         ("GET", "/.well-known/oauth-authorization-server"),
         ("GET", "/authorize"), ("POST", "/conector/conferir"), ("POST", "/conector/permitir"),
         ("POST", "/conector/negar"), ("POST", "/token"), ("POST", "/mcp"), ("GET", "/mcp"),
         ("GET", "/api/conector/conexoes"), ("POST", "/api/conector/desconectar")]


def test_desligada_pelo_ambiente_tudo_some(cli, monkeypatch):
    monkeypatch.setenv("CONECTOR", "0")
    for m, p in ROTAS:
        assert cli.request(m, p).status_code == 404, p


def test_NASCE_desligado_sem_a_chave_tudo_some(cli, monkeypatch):
    monkeypatch.delenv("CONECTOR", raising=False)
    for m, p in ROTAS:
        assert cli.request(m, p).status_code == 404, p


def test_CONTROLE_ligado_responde(cli):
    assert cli.get("/.well-known/oauth-protected-resource/mcp").status_code == 200


@pytest.mark.parametrize("gancho", ["_BANCO", "_QUEM_E"])
def test_sem_banco_ou_sem_login_do_site_nao_liga(cli, monkeypatch, gancho):
    """Sem a chave de serviço o main não entrega o banco: o conector não pode
    responder pela metade."""
    monkeypatch.setattr(ct, gancho, None)
    for m, p in ROTAS:
        assert cli.request(m, p).status_code == 404, p


def test_a_prova_saiu_junto():
    """A prova de setembro morava na RAIZ do host (as mesmas rotas): não pode
    sobrar nada dela respondendo."""
    assert not os.path.exists(os.path.join(os.path.dirname(_AQUI), "conector_teste.py"))
    caminhos = {getattr(r, "path", "") for r in main.app.routes}
    assert "/mcp" in caminhos and "/mcp-teste" not in caminhos
    assert not any(c == "/authorize" and "POST" in getattr(r, "methods", ())
                   for r in main.app.routes for c in [getattr(r, "path", "")]), "o Permitir sem conta"


def test_as_rotas_nao_bloqueiam_o_laco(cli):
    """Rota async com rede dentro congela o site (27/08). Aqui a rede (o
    documento do cliente, o banco, o login do site e o log) vai por fila
    própria de threads, com teto de espera."""
    import inspect
    for nome in ("metadados_do_recurso", "metadados_do_emissor", "autorizar", "tela_conferir",
                 "tela_permitir", "tela_negar", "token", "_trocar_codigo", "_renovar",
                 "_chave_valida", "mcp", "mcp_sem_post", "conexoes", "desconectar"):
        fonte = inspect.getsource(getattr(ct, nome))
        for proibido in ("urlopen(", ".open(", "_supabase_insert", "requests.", "_REGISTRAR(",
                         "_BANCO", "_QUEM_E", "guarda.validar(", "guarda.emitir(", "guarda.renovar(",
                         "guarda.listar(", "guarda.desconectar(", "guarda.revogar("):
            assert proibido not in fonte, (nome, proibido)
    assert "_cimd_sem_prender_a_tela" in inspect.getsource(ct._conferir)
    assert "_EXEC_REDE" in inspect.getsource(ct._cimd_sem_prender_a_tela)
    for nome in ("_no_banco", "_usuario"):
        fonte = inspect.getsource(getattr(ct, nome))
        assert "_EXEC_BANCO" in fonte and "wait_for(" in fonte, nome
    assert inspect.getsource(ct).count("_SEM_REDIRECT.open(") == 1, "rede nova fora da fila própria"
    assert "urlopen(" not in inspect.getsource(ct)


# ══════════════════════════════════════════════════════════════════════════
#  7 · o que a revisão da casa pede de um servidor de login (Fase 1 herda)
# ══════════════════════════════════════════════════════════════════════════
def _troca(cli, qs, **extra):
    d = {"grant_type": "authorization_code", "code": qs["code"][0], "client_id": CID,
         "redirect_uri": CLAUDE, "code_verifier": VERIF}
    d.update(extra)
    return cli.post("/token", data=d)


def test_codigo_reusado_VALIDO_derruba_as_chaves_que_ele_rendeu(cli):
    q, qs, _ = _codigo(cli)
    t = _troca(cli, qs).json()
    assert _mcp(cli, _init(), t["access_token"]).status_code == 200
    assert _troca(cli, qs).json()["error"] == "invalid_grant"
    assert _mcp(cli, _init(), t["access_token"]).status_code == 401, "a chave do código roubado sobreviveu"
    assert _renovar(cli, t["refresh_token"]).json()["error"] == "invalid_grant"


def test_CONTROLE_replay_com_parametro_errado_nao_revoga(cli):
    q, qs, _ = _codigo(cli)
    t = _troca(cli, qs).json()
    assert _troca(cli, qs, code_verifier="z" * 50).json()["error"] == "invalid_grant"
    assert _mcp(cli, _init(), t["access_token"]).status_code == 200


def test_renovacao_reaproveitada_depois_da_janela_derruba_a_conexao(cli, monkeypatch):
    t = _chave(cli)
    n = _renovar(cli, t["refresh_token"]).json()
    agora = ct._agora()
    monkeypatch.setattr(ct, "_agora", lambda: agora + ct.JANELA_REPETICAO + 5)
    assert _renovar(cli, t["refresh_token"]).json()["error"] == "invalid_grant"
    assert _mcp(cli, _init(), n["access_token"]).status_code == 401, "par novo sobreviveu ao reuso"
    assert _renovar(cli, n["refresh_token"]).json()["error"] == "invalid_grant"


@pytest.mark.parametrize("verif", ["curto", "x" * 129, "com espaco " + "x" * 40])
def test_verificador_fora_do_formato(cli, verif):
    """O desafio é calculado do PRÓPRIO verificador ruim: sem a checagem de
    formato (43–128, RFC 7636 §4.1), o PKCE bateria e a chave sairia."""
    q, qs, _ = _codigo(cli, code_challenge=_desafio(verif))
    assert _troca(cli, qs, code_verifier=verif).json()["error"] == "invalid_grant"


def test_CONTROLE_verificador_no_formato_com_o_proprio_desafio(cli):
    v = "a" * 43
    q, qs, _ = _codigo(cli, code_challenge=_desafio(v))
    assert _troca(cli, qs, code_verifier=v).status_code == 200


def test_renovacao_de_um_endereco_nao_vale_no_outro(cli, direto):
    t = _chave(cli)
    r = direto.post("/token", data={"grant_type": "refresh_token",
                                    "refresh_token": t["refresh_token"], "client_id": CID})
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant"


def test_parametro_repetido_e_invalid_request(cli):
    q, qs, _ = _codigo(cli)
    corpo = ("grant_type=authorization_code&code=" + urllib.parse.quote(qs["code"][0])
             + "&code=outro&client_id=" + urllib.parse.quote(CID, safe="")
             + "&code_verifier=" + VERIF)
    r = cli.post("/token", content=corpo, headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 400 and r.json()["error"] == "invalid_request"


def test_token_sem_redirect_uri_e_aceito(cli):
    """O OAuth 2.1 tirou o redirect_uri do /token; se vier, tem que bater."""
    q, qs, _ = _codigo(cli)
    r = cli.post("/token", data={"grant_type": "authorization_code", "code": qs["code"][0],
                                 "client_id": CID, "code_verifier": VERIF})
    assert r.status_code == 200 and r.json()["access_token"]


class _RespFalsa:
    def __init__(self, status, corpo):
        self.status, self._c = status, corpo

    def read(self, n):
        return self._c[:n]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _cimd_com(monkeypatch, status, corpo):
    import json as _json
    abertos = []

    class _Abridor:
        def open(self, req, timeout=None):
            abertos.append(req.full_url)
            return _RespFalsa(status, corpo if isinstance(corpo, bytes) else _json.dumps(corpo).encode())

    monkeypatch.setattr(ct, "_SEM_REDIRECT", _Abridor())
    ct._CIMD_CACHE.clear()
    return abertos


def test_cimd_le_o_documento_do_claude(monkeypatch):
    abertos = _cimd_com(monkeypatch, 200, {"client_id": CID, "client_name": "Claude",
                                           "redirect_uris": [CLAUDE],
                                           "token_endpoint_auth_method": "none"})
    r = ct._buscar_cimd(CID)
    assert abertos == [CID]
    assert r["client_id_confere"] is True and r["redirect_uris"] == [CLAUDE]


def test_cimd_documento_grande_ou_status_estranho_vira_erro(monkeypatch):
    _cimd_com(monkeypatch, 200, b"x" * 9000)
    assert "8 KB" in ct._buscar_cimd(CID)["erro"]
    _cimd_com(monkeypatch, 204, b"")
    assert "204" in ct._buscar_cimd(CID)["erro"]


def test_cimd_nao_segue_redirecionamento():
    assert ct._NaoSegue().redirect_request(None, None, 302, "Found", {}, "https://x/") is None
    assert any(isinstance(h, ct._NaoSegue) for h in ct._SEM_REDIRECT.handlers)


# ══════════════════════════════════════════════════════════════════════════
#  8 · a revisão de 21/09: memória, fila de log, CIMD, rótulos, barra final
# ══════════════════════════════════════════════════════════════════════════
def test_client_id_gigante_para_na_tela(cli):
    q = _pedido(client_id="https://claude.ai/oauth/" + "x" * 600)
    assert _permitir(cli, q).status_code == 400
    assert cli.get("/authorize", params=q, follow_redirects=False).status_code == 400
    assert not ct._CODIGOS and cli.buscas == [], "nem busca o documento de quem não passou"


@pytest.mark.parametrize("desafio", ["a" * 42, "a" * 44, "a" * 200000, "=" * 43],
                         ids=["42", "44", "gigante", "sinal-de-igual"])
def test_desafio_fora_do_formato_S256_nao_e_guardado(cli, desafio):
    """🩸 revisão da prova: client_id e desafio de ~1 MB cada ficavam 10 min na
    memória; ~1000 pedidos derrubariam o processo único. O S256 sempre tem 43."""
    r = _permitir(cli, _pedido(code_challenge=desafio))
    assert r.status_code == 400 and "ir_para" not in r.text
    assert not ct._CODIGOS


def test_pedido_da_tela_grande_demais_e_recusado(cli):
    assert _permitir(cli, _pedido(state="s" * 40000)).status_code == 400
    assert not ct._CODIGOS
    assert _permitir(cli, _pedido(state="s" * 8000)).status_code == 200, "o state do Claude é longo"


@pytest.mark.parametrize("corpo", [b"", b"nao e json", b"[1, 2]", b'"texto"', b"null"])
def test_pedido_da_tela_ilegivel_e_400(cli, corpo):
    h = {"Authorization": "Bearer sessao-da-ana", "Content-Type": "application/json"}
    for rota in ("/conector/permitir", "/conector/negar", "/conector/conferir"):
        r = cli.post(rota, content=corpo, headers=h)
        assert r.status_code == 400 and r.json()["ok"] is False, rota


def test_campo_que_nao_e_texto_conta_como_vazio(cli):
    r = _permitir(cli, dict(_pedido(), redirect_uri=[CLAUDE], state={"a": 1}))
    assert r.status_code == 400 and not ct._CODIGOS


def test_o_permitir_tem_freio_por_IP(cli):
    h = {"CF-Connecting-IP": "200.1.2.3", "Authorization": "Bearer sessao-da-ana"}
    for _ in range(ct.CODIGOS_POR_IP[0]):
        assert cli.post("/conector/permitir", json=_pedido(), headers=h).status_code == 200
    assert cli.post("/conector/permitir", json=_pedido(), headers=h).status_code == 429
    outro = cli.post("/conector/permitir", json=_pedido(),
                     headers=dict(h, **{"CF-Connecting-IP": "200.9.9.9"}))
    assert outro.status_code == 200, "o freio é por IP, não geral"


def test_cheio_RECUSA_o_novo_e_nao_despeja_a_chave_que_vale(cli, monkeypatch):
    """🩸 revisão da prova: despejar o mais antigo deixava qualquer um derrubar a
    conexão de outro cunhando pares. Aqui o teto é por CONTA, e cheio recusa."""
    t = _chave(cli)
    q, qs, _ = _codigo(cli, state="x")
    monkeypatch.setattr(cg, "TETO_POR_CONTA", 1)
    r = _troca(cli, qs)
    assert r.status_code == 400 and r.json()["error"] == "invalid_grant" and "conectar.html" in r.text
    assert len(cli.banco.linhas) == 1
    assert _mcp(cli, _init(), t["access_token"]).status_code == 200, "a chave que valia foi despejada"


def test_teto_de_codigos_recusa_com_503(cli, monkeypatch):
    _codigo(cli)
    monkeypatch.setattr(ct, "TETO_GUARDADOS", 1)
    r = _permitir(cli, _pedido(state="outro"))
    assert r.status_code == 503 and len(ct._CODIGOS) == 1


def test_corpo_grande_demais_e_413_sem_ler_tudo(cli):
    r = cli.post("/token", content=b"a=" + b"x" * (ct.TETO_CORPO_TOKEN + 10),
                 headers={"Content-Type": "application/x-www-form-urlencoded"})
    assert r.status_code == 413
    t = _chave(cli)["access_token"]
    r = cli.post("/mcp", content=b"{" + b" " * (ct.TETO_CORPO_MCP + 10) + b"}",
                 headers={"Authorization": "Bearer " + t, "Content-Type": "application/json"})
    assert r.status_code == 413


def test_json_fundo_demais_nao_vira_500(cli):
    """RecursionError não é ValueError: virava 500 antes até da chave."""
    fundo = b"[" * 100000
    r = cli.post("/mcp", content=fundo, headers={"Content-Type": "application/json"})
    assert r.status_code == 401
    t = _chave(cli)["access_token"]
    r = cli.post("/mcp", content=fundo, headers={"Authorization": "Bearer " + t,
                                                        "Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == -32700


def test_barra_final_no_mcp_nao_redireciona(cli):
    """307 pra outra URL e o Claude perde a chave (#1056)."""
    r = cli.post("/mcp/", json=_init(), follow_redirects=False)
    assert r.status_code == 401
    t = _chave(cli)["access_token"]
    r = cli.post("/mcp/", json=_init(), headers={"Authorization": "Bearer " + t},
                 follow_redirects=False)
    assert r.status_code == 200
    assert [d for e, d in cli.logs if e == "conector:mcp"][-1]["barra"] is True
    assert cli.get("/mcp/", follow_redirects=False).status_code == 405


@pytest.mark.parametrize("cab,forma", [
    ("Bearer undefined", "palavra"), ("Bearer null", "palavra"),
    ("Bearer a.b.c", "jwt"), ("Bearer " + "Z" * 43, "nossa"), ("Bearer x", "outra"),
])
def test_o_log_diz_a_CARA_da_chave_recusada(cli, cab, forma):
    """A #1038 pode chegar como "Bearer undefined" — tem que se distinguir de
    chave velha, sem gravar o segredo."""
    cli.post("/mcp", json=_init(), headers={"Authorization": cab})
    d = [d for e, d in cli.logs if e == "conector:mcp-chave-recusada"][-1]
    assert d["forma"] == forma and d["chave"] == "invalida"
    if forma in ("nossa", "jwt"):
        assert cab.split(" ", 1)[1] not in repr(d), "segredo no log"


def test_renovacao_usada_como_chave_nao_abre(cli):
    t = _chave(cli)
    assert _mcp(cli, _init(), t["refresh_token"]).status_code == 401
    d = [d for e, d in cli.logs if e == "conector:mcp-chave-recusada"][-1]
    assert d["chave"] == "invalida" and d["forma"] == "nossa"


def test_chave_vencida_continua_dizendo_vencida_depois_de_outra_emissao(cli, monkeypatch):
    t = _chave(cli)
    agora = ct._agora()
    monkeypatch.setattr(ct, "_agora", lambda: agora + ct.VIDA_CHAVE + 5)
    _chave(cli)
    _mcp(cli, _init(), t["access_token"])
    d = [d for e, d in cli.logs if e == "conector:mcp-chave-recusada"][-1]
    assert d["chave"] == "vencida"


def test_log_separa_rotacao_de_repeticao_e_conta_geracao(cli):
    t = _chave(cli)
    n = _renovar(cli, t["refresh_token"]).json()
    _renovar(cli, t["refresh_token"])
    toks = [d for e, d in cli.logs if e == "conector:token" and d.get("ok")]
    assert [(d["geracao"], d["repetida"]) for d in toks] == [(1, False), (2, False), (2, True)]
    _mcp(cli, _init(), n["access_token"])
    d = [d for e, d in cli.logs if e == "conector:mcp"][-1]
    assert d["geracao"] == 2 and d["chave"] == "ok"


def test_o_par_em_claro_some_depois_da_janela(cli, monkeypatch):
    t = _chave(cli)
    _renovar(cli, t["refresh_token"])
    assert len(cg._REPETICOES) == 1
    agora = ct._agora()
    monkeypatch.setattr(ct, "_agora", lambda: agora + ct.JANELA_REPETICAO + 5)
    _renovar(cli, "x" * 43)
    assert cg._REPETICOES == {}, "par válido em claro sobreviveu à janela"


def test_o_GET_anota_se_veio_chave_sem_ir_ao_banco(cli):
    t = _chave(cli)["access_token"]
    cli.banco.fora = True
    assert cli.get("/mcp", headers={"Authorization": "Bearer " + t}).status_code == 405
    d = [d for e, d in cli.logs if e == "conector:mcp-get"][-1]
    assert d["tem_chave"] is True


def test_cimd_so_e_buscado_depois_do_pedido_passar(cli):
    cli.get("/authorize", params=_pedido(redirect_uri="https://atacante.example/cb"))
    cli.get("/authorize", params=_pedido(code_challenge="curto"))
    assert cli.buscas == [], "buscou o CIMD de pedido recusado"
    cli.get("/authorize", params=_pedido())
    assert cli.buscas == [CID]


def test_cimd_so_sob_oauth_e_sem_usuario_na_url():
    for cid in ("https://claude.ai/qualquer/caminho", "https://claude.ai@atacante.example/oauth/x",
                "https://x:y@claude.ai/oauth/x", "https://claude.ai:8443/oauth/x"):
        assert ct._buscar_cimd(cid)["buscado"] is False, cid


def test_cimd_sem_vaga_nao_espera(monkeypatch):
    abertos = _cimd_com(monkeypatch, 200, {"client_id": CID})
    assert ct._SEMAFORO_REDE.acquire(blocking=False) and ct._SEMAFORO_REDE.acquire(blocking=False)
    try:
        assert ct._buscar_cimd_com_vaga(CID) == {"buscado": False, "motivo": "fila cheia"}
    finally:
        ct._SEMAFORO_REDE.release()
        ct._SEMAFORO_REDE.release()
    assert abertos == []


def test_cimd_com_erro_nao_fica_no_cache(monkeypatch):
    _cimd_com(monkeypatch, 500, b"")
    ct._buscar_cimd(CID)
    assert CID not in ct._CIMD_CACHE


class _Grava:
    def __init__(self):
        self.linhas = []

    def __call__(self, stage, msg, *a, **k):
        self.linhas.append((stage, msg))


def test_a_fila_de_log_tem_teto_e_o_descarte_e_CONTADO(monkeypatch):
    """🩸 revisão: fila sem teto, 1 insert por pedido anônimo — uma rajada
    enchia a memória e o error_log por horas."""
    import queue as _q
    g = _Grava()
    monkeypatch.setattr(ct, "_REGISTRAR", g)
    monkeypatch.setattr(ct, "_FILA", _q.Queue(maxsize=5))
    monkeypatch.setattr(ct, "_garantir_consumidor", lambda: None)
    monkeypatch.setitem(ct._DESCARTADOS, "n", 0)
    for i in range(8):
        ct._registrar("descoberta-recurso", {"faixa_claude": True, "i": i}, "160.79.104.9")
    assert ct._FILA.qsize() == 5 and ct._DESCARTADOS["n"] == 3
    ct._gravar(ct._FILA.get())
    assert g.linhas[0] == ("conector:descartados", '{"n": 3}'), "descarte calado"
    assert g.linhas[1][0] == "conector:descoberta-recurso"
    assert '"t":' in g.linhas[1][1]


def test_freio_de_log_por_IP_so_pra_quem_nao_e_o_claude(monkeypatch):
    import queue as _q
    monkeypatch.setattr(ct, "_REGISTRAR", _Grava())
    monkeypatch.setattr(ct, "_FILA", _q.Queue(maxsize=1000))
    monkeypatch.setattr(ct, "_garantir_consumidor", lambda: None)
    monkeypatch.setitem(ct._DESCARTADOS, "n", 0)
    ct._FREIOS.clear()
    for _ in range(ct.LOG_POR_IP[0] + 10):
        ct._registrar("descoberta-recurso", {"faixa_claude": False}, "200.1.2.3")
    assert ct._FILA.qsize() == ct.LOG_POR_IP[0] and ct._DESCARTADOS["n"] == 10
    for _ in range(ct.LOG_POR_IP[0] + 10):
        ct._registrar("mcp", {"faixa_claude": True}, "160.79.104.9")
    assert ct._FILA.qsize() == 2 * ct.LOG_POR_IP[0] + 10, "a linha do Claude não pode ser freada"


def test_o_consumidor_de_log_e_daemon(monkeypatch):
    """Um deploy não pode esperar a fila de log esvaziar."""
    monkeypatch.setattr(ct, "_REGISTRAR", _Grava())
    ct._garantir_consumidor()
    assert ct._CONSUMIDOR["thread"].daemon is True


# ══════════════════════════════════════════════════════════════════════════
#  FASE 1 · quem permite é uma conta do site
# ══════════════════════════════════════════════════════════════════════════
def test_o_authorize_manda_pra_tela_do_site_com_o_pedido_no_fragmento(cli):
    ida = cli.get("/authorize", params=_pedido(), follow_redirects=False)
    assert ida.status_code == 302 and ida.headers["cache-control"] == "no-store"
    tela, _, frag = ida.headers["location"].partition("#")
    assert tela == "https://ai.arq.br/conectar.html", "nada do pedido vai na parte que o servidor do site vê"
    volta = dict(urllib.parse.parse_qsl(frag))
    assert volta.pop("host") == "api.ai.arq.br" and volta == _pedido(), "a tela devolve o pedido inteiro"
    assert not ct._CODIGOS, "abrir a tela não rende código"


@pytest.mark.parametrize("sessao", [None, "sessao-inventada", ""])
def test_sem_login_do_site_ninguem_permite(cli, sessao):
    r = _permitir(cli, _pedido(), sessao)
    assert r.status_code == 401 and r.json()["ok"] is False and "ir_para" not in r.text
    assert not ct._CODIGOS


def test_a_conexao_e_da_conta_que_permitiu(cli):
    t = _chave(cli)
    linha = cli.banco.linhas[0]
    assert linha["user_id"] == ANA["id"] and linha["cliente_nome"] == "Claude"
    assert linha["client_id"] == CID and linha["recurso"] == RECURSO
    guardado = repr(cli.banco.linhas)
    assert t["access_token"] not in guardado and t["refresh_token"] not in guardado
    assert "_concessao" not in t and "_log" not in t, "campo interno vazou na resposta do /token"


def test_conta_fora_da_lista_nao_conecta(cli, monkeypatch):
    r = _permitir(cli, _pedido(), "sessao-da-bia")
    assert r.status_code == 403 and "liberado" in r.json()["detail"] and not ct._CODIGOS
    monkeypatch.setenv("CONECTOR_CONTAS", "")
    assert _permitir(cli, _pedido()).status_code == 403, "lista vazia = ninguém"
    monkeypatch.setenv("CONECTOR_CONTAS", " Bia@Exemplo.test , outra@exemplo.test")
    assert _permitir(cli, _pedido(), "sessao-da-bia").status_code == 200
    monkeypatch.setenv("CONECTOR_CONTAS", "*")
    assert _permitir(cli, _pedido()).status_code == 200


@pytest.mark.parametrize("doc,dito", [
    ({"buscado": False, "motivo": "host fora da lista"}, "não se identificou"),
    ({"buscado": True, "erro": "status 500"}, "não consegui ler"),
    ({"buscado": True, "erro": "passou de 3 s — a tela não esperou"}, "não consegui ler"),
    (dict(DOC, client_id_confere=False), "não confere"),
    (dict(DOC, redirect_uris=["https://claude.ai/outro"]), "não está no documento"),
    (dict(DOC, redirect_uris=[]), "não está no documento"),
    ({"buscado": True, "http": 200}, "não confere"),
])
def test_o_documento_do_cliente_e_EXIGIDO(cli, monkeypatch, doc, dito):
    """Na prova era só anotado. Sem ele não há como saber que quem pede é o
    Claude nem pra onde ele aceita receber o código."""
    monkeypatch.setattr(ct, "_buscar_cimd", lambda cid: dict(doc))
    tela = cli.get("/authorize", params=_pedido(), follow_redirects=False)
    assert tela.status_code == 400 and "location" not in tela.headers and dito in tela.text
    r = _permitir(cli, _pedido())
    assert r.status_code == 400 and dito in r.json()["detail"]
    assert not ct._CODIGOS


def test_cliente_sem_documento_nem_e_buscado(cli):
    r = _permitir(cli, _pedido(client_id="um-cliente-qualquer"))
    assert r.status_code == 400 and "não se identificou" in r.json()["detail"]
    assert cli.buscas == [] and not ct._CODIGOS


def test_no_loopback_a_porta_e_livre_mas_o_caminho_nao(cli, monkeypatch):
    assert _permitir(cli, _pedido(redirect_uri="http://127.0.0.1:40001/callback")).status_code == 200
    monkeypatch.setattr(ct, "_buscar_cimd", lambda cid: dict(DOC, redirect_uris=[CLAUDE]))
    r = _permitir(cli, _pedido(redirect_uri="http://localhost:40001/callback"))
    assert r.status_code == 400, "loopback que o documento não lista"


def test_cancelar_volta_pro_claude_dizendo_que_nao(cli):
    r = cli.post("/conector/negar", json=_pedido())
    loc = urllib.parse.urlsplit(r.json()["ir_para"])
    qs = urllib.parse.parse_qs(loc.query)
    assert f"{loc.scheme}://{loc.netloc}{loc.path}" == CLAUDE
    assert qs["error"] == ["access_denied"] and qs["state"] == ["estado-1"] and qs["iss"] == [EMISSOR]
    assert "code" not in qs and not ct._CODIGOS


def test_o_conferir_tem_freio_por_IP(cli):
    h = {"CF-Connecting-IP": "200.1.2.3"}
    for _ in range(60):
        assert cli.post("/conector/conferir", json=_pedido(), headers=h).status_code == 200
    assert cli.post("/conector/conferir", json=_pedido(), headers=h).status_code == 429


# ══════════════════════════════════════════════════════════════════════════
#  FASE 1 · banco fora do ar NÃO é chave ruim
# ══════════════════════════════════════════════════════════════════════════
def test_banco_fora_no_mcp_e_503_e_nunca_401(cli):
    t = _chave(cli)
    cli.banco.fora = True
    r = _mcp(cli, _init(), t["access_token"])
    assert r.status_code == 503 and "www-authenticate" not in r.headers and r.headers["retry-after"] == "5"
    assert [e for e, d in cli.logs][-1] == "conector:mcp-banco-fora"
    cli.banco.fora = False
    assert _mcp(cli, _init(), t["access_token"]).status_code == 200, "a conexão boa sobrevive ao soluço"


def test_banco_fora_na_renovacao_e_503_e_a_renovacao_segue_valendo(cli):
    t = _chave(cli)
    cli.banco.fora = True
    r = _renovar(cli, t["refresh_token"])
    assert r.status_code == 503 and r.json()["error"] == "temporarily_unavailable"
    cli.banco.fora = False
    assert _renovar(cli, t["refresh_token"]).status_code == 200


def test_banco_fora_na_troca_do_codigo_deixa_tentar_de_novo(cli):
    """Nada foi emitido: o MESMO código tem que poder trocar quando o banco
    voltar — e sem ser tomado por código reusado."""
    q, qs, _ = _codigo(cli)
    cli.banco.fora = True
    assert _troca(cli, qs).status_code == 503
    cli.banco.fora = False
    t = _troca(cli, qs)
    assert t.status_code == 200 and len(cli.banco.linhas) == 1
    assert _mcp(cli, _init(), t.json()["access_token"]).status_code == 200


def test_banco_lento_demais_tambem_e_503(cli, monkeypatch):
    import time as _time
    t = _chave(cli)
    monkeypatch.setattr(ct, "ESPERA_BANCO", 0.05)
    de_verdade = cli.banco.por_chave

    def _lento(h):
        _time.sleep(0.4)
        return de_verdade(h)
    monkeypatch.setattr(cli.banco, "por_chave", _lento)
    assert _mcp(cli, _init(), t["access_token"]).status_code == 503


def test_login_do_site_fora_do_ar_e_503(cli, monkeypatch):
    from fastapi import HTTPException

    def _fora(_request):
        raise HTTPException(status_code=503, detail="Não consegui confirmar seu login agora.")
    monkeypatch.setattr(ct, "_QUEM_E", _fora)
    assert _permitir(cli, _pedido()).status_code == 503
    assert cli.get("/api/conector/conexoes", headers={"Authorization": "Bearer sessao-da-ana"}).status_code == 503
    assert not ct._CODIGOS


# ══════════════════════════════════════════════════════════════════════════
#  FASE 1 · as duas chaves não se misturam
# ══════════════════════════════════════════════════════════════════════════
def test_a_sessao_do_site_nem_chega_ao_banco_no_mcp(cli):
    jwt = "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJ4Iiwicm9sZSI6ImF1dGhlbnRpY2F0ZWQifQ.assinatura"
    cli.banco.fora = True                     # se perguntasse ao banco, seria 503
    for valor in (jwt, "sessao-da-ana", "undefined"):
        assert _mcp(cli, _init(), valor).status_code == 401, valor


def test_a_chave_do_conector_nao_e_sessao_do_site(cli):
    """Nas rotas que pedem a sessão do site, a chave do conector não é ninguém;
    e nenhuma rota fora deste módulo sabe conferir chave do conector."""
    t = _chave(cli)
    h = {"Authorization": "Bearer " + t["access_token"]}
    assert cli.get("/api/conector/conexoes", headers=h).status_code == 401
    assert cli.post("/conector/permitir", json=_pedido(), headers=h).status_code == 401
    fonte_main = open(main.__file__, encoding="utf-8").read()
    assert "guarda.validar" not in fonte_main and "conector_guarda" not in fonte_main
    assert fonte_main.count("_conector.") == 3, "o main só inclui as rotas e entrega os ganchos"


# ══════════════════════════════════════════════════════════════════════════
#  FASE 1 · Minha Conta: ver e desligar
# ══════════════════════════════════════════════════════════════════════════
def _da(sessao):
    return {"Authorization": "Bearer " + sessao}


def test_a_lista_e_so_da_conta_logada_e_sem_hash(cli, monkeypatch):
    monkeypatch.setenv("CONECTOR_CONTAS", "*")
    _chave(cli)
    assert cli.get("/api/conector/conexoes").status_code == 401
    da_ana = cli.get("/api/conector/conexoes", headers=_da("sessao-da-ana")).json()
    assert da_ana["ok"] is True and len(da_ana["conexoes"]) == 1
    assert set(da_ana["conexoes"][0]) == {"id", "cliente", "criada_em", "ultimo_uso"}
    assert cli.get("/api/conector/conexoes", headers=_da("sessao-da-bia")).json()["conexoes"] == []


def test_desligar_na_minha_conta_derruba_a_chave_e_a_renovacao(cli):
    t = _chave(cli)
    id_ = cli.get("/api/conector/conexoes", headers=_da("sessao-da-ana")).json()["conexoes"][0]["id"]
    r = cli.post("/api/conector/desconectar", json={"id": id_}, headers=_da("sessao-da-ana"))
    assert r.json() == {"ok": True, "desligada": True}
    assert _mcp(cli, _init(), t["access_token"]).status_code == 401
    assert _renovar(cli, t["refresh_token"]).json()["error"] == "invalid_grant"
    assert cli.get("/api/conector/conexoes", headers=_da("sessao-da-ana")).json()["conexoes"] == []


def test_CONTROLE_ninguem_desliga_a_conexao_de_outra_conta(cli):
    t = _chave(cli)
    id_ = cli.banco.linhas[0]["id"]
    r = cli.post("/api/conector/desconectar", json={"id": id_}, headers=_da("sessao-da-bia"))
    assert r.json() == {"ok": True, "desligada": False}
    assert cli.post("/api/conector/desconectar", json={"id": id_}).status_code == 401
    assert _mcp(cli, _init(), t["access_token"]).status_code == 200


@pytest.mark.parametrize("corpo", [{}, {"id": 7}, {"id": "c1"}, {"id": "x' or 1=1"}, [1], "texto"])
def test_desligar_sem_id_valido_e_400_sem_tocar_no_banco(cli, corpo):
    cli.banco.fora = True
    r = cli.post("/api/conector/desconectar", json=corpo, headers=_da("sessao-da-ana"))
    assert r.status_code == 400


def test_minha_conta_com_banco_fora_e_503(cli):
    _chave(cli)
    cli.banco.fora = True
    assert cli.get("/api/conector/conexoes", headers=_da("sessao-da-ana")).status_code == 503
    r = cli.post("/api/conector/desconectar", json={"id": cli.banco.linhas[0]["id"]}, headers=_da("sessao-da-ana"))
    assert r.status_code == 503


def test_o_log_nao_leva_conta_sessao_nem_chave(cli):
    t = _chave(cli)
    _mcp(cli, _init(), t["access_token"])
    _renovar(cli, t["refresh_token"])
    cli.get("/api/conector/conexoes", headers=_da("sessao-da-ana"))
    cli.post("/api/conector/desconectar", json={"id": cli.banco.linhas[0]["id"]}, headers=_da("sessao-da-ana"))
    tudo = repr(cli.logs)
    for segredo in (t["access_token"], t["refresh_token"], "sessao-da-ana", ANA["email"], ANA["id"], VERIF):
        assert segredo not in tudo, segredo
    assert {e for e, _d in cli.logs} >= {"conector:permitiu", "conector:token", "conector:mcp", "conector:desconectou"}
