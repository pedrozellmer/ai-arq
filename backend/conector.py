# -*- coding: utf-8 -*-
"""O CONECTOR do AI.arq no Claude — Fase 1: login de verdade (06/12/2026).

Um servidor MCP em `/mcp`, com o emissor OAuth na RAIZ do host. Nasceu da prova
de setembro (`/mcp-teste`, apagada neste mesmo commit), que respondeu com o
Claude de verdade: a chave chega em toda chamada, o protocolo é 2025-11-25, o
cliente se apresenta por documento (CIMD) e a renovação rotativa funciona.

O que muda da prova:
  · QUEM permite é uma conta do site. `/authorize` confere o pedido e manda o
    navegador pra `ai.arq.br/conectar.html` (os parâmetros vão no FRAGMENTO:
    não chegam ao servidor do site). A página exige o login do site, mostra
    quem pede e pra onde o acesso volta, e chama `/conector/permitir` com a
    sessão do site no cabeçalho. O servidor REVALIDA tudo o que a página manda;
  · o documento do cliente é EXIGIDO (200, `client_id` igual à URL, retorno
    dentro de `redirect_uris`). Na prova era só anotado;
  · a conexão mora no banco, só em hash (`conector_guarda`): sobrevive a
    deploy, aparece na Minha Conta e o dono desliga quando quiser;
  · banco fora do ar é 503 (tente de novo), nunca 401 (o Claude apagaria a
    conexão boa).

🔒 O que a chave do conector abre: só `/mcp`. Ela é um sorteio nosso, não é a
sessão do site — não vale em nenhuma rota `/api`, e a sessão do site não vale
em `/mcp`. Nesta fase a única ferramenta só confere a conexão; ler projeto é a
Fase 2.

🚦 Nasce DESLIGADO: sem `CONECTOR=1` tudo aqui responde 404. E, até o piloto,
só permite conta que esteja em `CONECTOR_CONTAS` (e-mails separados por
vírgula; `*` = todas).

Tudo o que acontece vai pro error_log com stage `conector:*` (severity
"info"), por uma fila com teto. Nunca vai chave, código, verificador nem IP.

🔑 Dois endereços, como na prova: `api.ai.arq.br` e `ai-arq.onrender.com`. Cada
um tem emissor, chaves e descoberta próprios (a chave de um não vale no outro).
Emissor SEM caminho, com /authorize e /token na raiz: há issues do Claude
ignorando os endpoints anunciados e indo direto em `<origem>/authorize`.
"""
import asyncio
import base64
import collections
import hashlib
import html
import ipaddress
import json
import os
import queue
import re
import secrets
import threading
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

import conector_guarda as guarda

router = APIRouter(tags=["Conector"])

#: os ÚNICOS hosts servidos. O endereço anunciado sai desta lista, nunca do
#: cabeçalho Host cru: um Host forjado não pode mudar pra onde a chave é
#: anunciada nem o que o PRM declara (tem que bater BYTE A BYTE com a URL que
#: a pessoa cola no Claude).
HOSTS = ("api.ai.arq.br", "ai-arq.onrender.com")
HOST_PADRAO = HOSTS[0]
CAMINHO_MCP = "/mcp"
NOME = "AI.arq"
ESCOPO = guarda.ESCOPO
VIDA_CHAVE = guarda.VIDA_CHAVE
JANELA_REPETICAO = guarda.JANELA_REPETICAO

SOBRE = ("Quantitativo de obra a partir de PDF, DWG e DXF. Nesta fase o conector so "
         "confere a conexao com a sua conta: ainda nao le projetos.")

#: a tela de permissão mora no SITE (é lá que a pessoa está logada)
TELA = "https://ai.arq.br/conectar.html"

# 23/09: o Claude mostrava o conector com um icone generico. O nosso mora
# em ai.arq.br (GitHub Pages) e o host do backend nao serve favicon; pior,
# a zona ai.arq.br bloqueia crawler de TREINO. A spec 2025-11-25 resolve
# pelo caminho certo: `Implementation extends BaseMetadata, Icons`, entao o
# serverInfo anuncia `icons` -- e `src` aceita `data:` URI, que nao depende
# de rota nova, de DNS nem de passar pelo Cloudflare.
#
# 🎨 Desenho pedido pelo Pedro: "AI" grande e "AI.Arq" pequeno embaixo.
# 🪤 O nome SO entra no 128: em 32x32 ele teria ~4 px de altura e viraria
# uma mancha. Cada tamanho mostra o que cabe -- por isso sao DOIS icones,
# e o cliente escolhe pelo `sizes`.
_ICONE_B64 = (
    "iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAYAAABzenr0AAACXElEQVR4nGNkwAK8A5/+/8/E"
    "wPCfiZGBgRlEQzAyG10OVR673JF6CUZ0uxiROT7+MIupbzlMDkQfrxSH28tEb8tBfIuel/9R"
    "HOBDR8thcuYTIY5gAhH0thzGBqcBWiU4QpbD5JgG0nIQn2kgLQeHwEBajhQFA2M5CLOQYjkX"
    "FxPD+jpRBjYWSDlSt+ojw/4bP1As6A8XYDBXZGO4/foPQ+zyd3gtB6cBUnzuZMgBtxwE3A04"
    "MCyAl62M+H0O4TMiooCYYHc35gSbffruLzBtrsLOwMfDjKoWqXAnZDnObIjNcilRZgYdOVaw"
    "wQuPfGX4/fc/AwsTA4OLNjtqnCMBQpZjzYa4EpyHEcT3rz/9Zbjw+BfDhUe/IdGgA4sGzCgg"
    "ZDlGNsRlOYh2M+AAm3vk9i+w3FFoNGhLsjLICjOjFK/IIYDPcpRsiC+rGSixMUgIgLzHwHD0"
    "zk+w2JH7P+EWeWghJUZoCIBoQpbDsyGhfO5hCPE9CPSEC6C3KRg8NDgYZpz5BjEHJRHitxya"
    "BvBbzsHByOCgiXAANiDFx8ygJ8UKSQPIgIDlIDkWQiWcvTY7AycbxFvduz8zrLv0HS6nJcnK"
    "MC9UECznpc7BcOHtb7RygArZ0FMPkvq///7PsBNa6sHkrrz+w3DrzR+wvIsSOwMLC64owG45"
    "CDPal774T82ynZhgR0kDDANoOd5sSA/LURwwEJZjzYb0tBxcGw6k5eBcAMouVq0v/w+E5bct"
    "hRnB1cdAWA7mMyAVG6DuEj0tv2MuzIjROQV1l+hpOYYDYMBk+iscpSPlcY5uFwBHMt3pEFUB"
    "9gAAAABJRU5ErkJggg=="
)
_ICONE_128_B64 = (
    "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"
)
_ICONES = [{"src": "data:image/png;base64," + _ICONE_B64,
            "mimeType": "image/png", "sizes": ["32x32"]},
           {"src": "data:image/png;base64," + _ICONE_128_B64,
            "mimeType": "image/png", "sizes": ["128x128"]}]

#: versões da era 2025 (com initialize). 2025-03-26 fica de fora: aceitá-la
#: traz junto a obrigação de aceitar lote JSON-RPC (removido na 2025-06-18).
VERSOES = ("2025-11-25", "2025-06-18")
VERSAO_PADRAO = VERSOES[0]

#: onde o Claude recebe o código. Web, desktop e celular usam o 1º (é o que
#: está no documento CIMD publicado em claude.ai/oauth/mcp-oauth-client-metadata,
#: lido em 21/09); o Claude Code usa loopback de porta aleatória (RFC 8252).
RETORNOS_CLAUDE = ("https://claude.ai/api/mcp/auth_callback",
                   "https://claude.com/api/mcp/auth_callback")
_RE_LOOPBACK = re.compile(r"http://(localhost|127\.0\.0\.1)(:\d{1,5})?/callback")
#: só buscamos documento CIMD nestes hosts e sob /oauth/ (URL qualquer = SSRF)
HOSTS_CIMD = ("claude.ai", "claude.com")
#: faixa de saída do Claude (claude.com/docs/connectors/building/authentication)
FAIXA_CLAUDE = ipaddress.ip_network("160.79.104.0/21")

VIDA_CODIGO = 600            # 10 min
#: teto de QUANTIDADE (o de TAMANHO é o formato: client_id ≤ 512, desafio = 43)
TETO_GUARDADOS = 20000
TAM_CLIENT_ID = 512
_RE_DESAFIO = re.compile(r"[A-Za-z0-9_-]{43}")               # S256 sempre dá 43
_RE_VERIFICADOR = re.compile(r"[A-Za-z0-9._~-]{43,128}")      # RFC 7636 §4.1
_RE_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
TETO_CORPO_TOKEN = 16384
TETO_CORPO_MCP = 262144
TETO_CORPO_TELA = 32768      # o state do Claude volta no corpo: não pode ser apertado demais
#: freios por IP (o IP só vive na memória, nunca no log). NUNCA no /token nem
#: no /mcp: todo o Claude sai da mesma faixa 160.79.104.0/21.
CODIGOS_POR_IP = (20, 600)   # /conector/permitir: 20 a cada 10 min (é o navegador da pessoa)
LOG_POR_IP = (60, 600)       # linhas de log de quem NÃO vem da faixa do Claude
FILA_LOG = 500
#: quanto uma rota espera o banco (ou o login do site). Passou, é 503.
ESPERA_BANCO = 8.0
ESPERA_LOGIN = 12.0

_PROCESSO_DESDE = time.time()

# ── ganchos (o main.py liga) ─────────────────────────────────────────────────
_REGISTRAR = None            # `_log_error` do main — best-effort, nunca levanta
_BANCO = None                # `conector_guarda.BancoRest`
_QUEM_E = None               # request -> {"id", "email", ...} | None (sessão do SITE)
_EXEC_REDE = ThreadPoolExecutor(max_workers=2, thread_name_prefix="conector-rede")
_SEMAFORO_REDE = threading.BoundedSemaphore(2)   # cheio = não espera, anota "fila cheia"
_EXEC_BANCO = ThreadPoolExecutor(max_workers=4, thread_name_prefix="conector-banco")


def configurar(registrar=None, banco=None, quem_e=None):
    global _REGISTRAR, _BANCO, _QUEM_E
    _REGISTRAR, _BANCO, _QUEM_E = registrar, banco, quem_e


def _agora() -> float:
    return time.time()


def ligado() -> bool:
    """Nasce DESLIGADO: só existe com CONECTOR=1 e com o banco e o login ligados."""
    return os.environ.get("CONECTOR", "0") == "1" and _BANCO is not None and _QUEM_E is not None


def _conta_liberada(user: dict) -> bool:
    """Até o piloto, só as contas de CONECTOR_CONTAS (e-mails separados por
    vírgula). Vazia = ninguém; `*` = todas."""
    lista = [x.strip().lower() for x in os.environ.get("CONECTOR_CONTAS", "").split(",") if x.strip()]
    return "*" in lista or (bool(user.get("email")) and str(user["email"]).lower() in lista)


async def _no_banco(fn, *args):
    """A pergunta ao banco FORA do laço de eventos (rede no laço = o site inteiro
    parado, 27/08), com teto. Lento ou fora do ar = `Indisponivel`."""
    try:
        return await asyncio.wait_for(
            asyncio.get_running_loop().run_in_executor(_EXEC_BANCO, fn, _BANCO, *args), ESPERA_BANCO)
    except asyncio.TimeoutError:
        raise guarda.Indisponivel("passou do teto") from None


async def _usuario(request: Request):
    """A conta do SITE que fez a chamada (ou None). Mesma regra do resto do
    site: "não consegui confirmar" sobe como 503 de quem confirma, não vira
    "você não está logado"."""
    try:
        return await asyncio.wait_for(
            asyncio.get_running_loop().run_in_executor(_EXEC_BANCO, _QUEM_E, request), ESPERA_LOGIN)
    except asyncio.TimeoutError:
        raise guarda.Indisponivel("login passou do teto") from None


def _fora_do_ar() -> Response:
    r = JSONResponse({"detail": "Não consegui confirmar agora. Tente de novo em instantes."},
                     status_code=503)
    r.headers["Retry-After"] = "5"
    return _sem_cache(r)


# ── freio por chave (memória limitada) ─────────────────────────────────────
_FREIOS: "collections.OrderedDict" = collections.OrderedDict()
_TRAVA_FREIO = threading.Lock()


def _passa(chave: str, limite: tuple) -> bool:
    """True se ainda cabe na janela. Guarda no máximo 5000 chaves."""
    n, janela = limite
    agora = _agora()
    with _TRAVA_FREIO:
        fila = _FREIOS.get(chave)
        if fila is None:
            fila = _FREIOS[chave] = collections.deque()
            while len(_FREIOS) > 5000:
                _FREIOS.popitem(last=False)
        while fila and fila[0] < agora - janela:
            fila.popleft()
        if len(fila) >= n:
            return False
        fila.append(agora)
        return True


# ── o log: fila com teto, 1 thread, descarte CONTADO ───────────────────────
_FILA: "queue.Queue" = queue.Queue(maxsize=FILA_LOG)
_DESCARTADOS = {"n": 0}
_TRAVA_LOG = threading.Lock()
_CONSUMIDOR = {"thread": None}


def _gravar(item) -> None:
    fn = _REGISTRAR
    if fn is None:
        return
    with _TRAVA_LOG:
        n, _DESCARTADOS["n"] = _DESCARTADOS["n"], 0
    try:
        if n:
            fn("conector:descartados", json.dumps({"n": n}), None, "info")
        fn(item[0], item[1], None, "info")
    except Exception:
        pass


def _consumir() -> None:
    while True:
        _gravar(_FILA.get())


def _garantir_consumidor() -> None:
    # daemon: um deploy não espera a fila (é log, não dado)
    with _TRAVA_LOG:
        t = _CONSUMIDOR["thread"]
        if t is None or not t.is_alive():
            t = threading.Thread(target=_consumir, name="conector-log", daemon=True)
            _CONSUMIDOR["thread"] = t
            t.start()


def _registrar(etapa: str, dados: dict, ip: str = "") -> None:
    """Nunca espera rede (rota async no laço de eventos = site inteiro, 27/08).
    Quem não vem da faixa do Claude tem freio por IP; fila cheia descarta e
    CONTA — a próxima linha gravada diz quantas se perderam."""
    if _REGISTRAR is None:
        return
    if dados.get("faixa_claude") is not True and ip and not _passa("log:" + ip, LOG_POR_IP):
        with _TRAVA_LOG:
            _DESCARTADOS["n"] += 1
        return
    dados = dict(dados, t=int(_agora()))
    item = ("conector:" + etapa, json.dumps(dados, ensure_ascii=False, sort_keys=True)[:1900])
    try:
        _FILA.put_nowait(item)
    except queue.Full:
        with _TRAVA_LOG:
            _DESCARTADOS["n"] += 1
        return
    _garantir_consumidor()


# ── endereços, por host ──────────────────────────────────────────────────────
def _host(request: Request) -> str:
    h = (request.headers.get("host") or "").split(":")[0].strip().lower()
    return h if h in HOSTS else HOST_PADRAO


def _base(host: str) -> str:
    return "https://" + host


def _recurso(host: str) -> str:
    return _base(host) + CAMINHO_MCP


def _url_prm(host: str) -> str:
    return _base(host) + "/.well-known/oauth-protected-resource" + CAMINHO_MCP


# ── guardados na memória do processo (curtos; a conexão mora no banco) ───────
_TRAVA = threading.Lock()
_CODIGOS: dict = {}          # código -> pedido permitido (10 min, um uso)
_CIMD_CACHE: dict = {}       # client_id -> (quando, resultado) — só sucesso
_ULTIMA_CHAVE_EMITIDA: dict = {}   # host -> quando (a assinatura da #1038 é POR host)


def _h(segredo: str) -> str:
    return hashlib.sha256(segredo.encode("utf-8")).hexdigest()


def _podar(guardado: dict, limite: float) -> None:
    """Tira SÓ o que venceu antes de `limite`. Nunca despeja o que ainda vale:
    cheio, quem chama RECUSA o novo (revisão de 21/09 — despejar o mais antigo
    deixava qualquer um derrubar a chave do Pedro cunhando 2001 pares)."""
    for k in [k for k, v in guardado.items() if v.get("exp", 0) < limite]:
        guardado.pop(k, None)


def _pkce_s256(verificador: str) -> str:
    d = hashlib.sha256(verificador.encode("ascii", "replace")).digest()
    return base64.urlsafe_b64encode(d).rstrip(b"=").decode("ascii")


def _mesmo_recurso(r: str, host: str) -> str:
    """"exato" | "barra" (só a barra final difere) | "" (outro recurso)."""
    if r == _recurso(host):
        return "exato"
    if r.rstrip("/") == _recurso(host):
        return "barra"
    return ""


def _retorno_permitido(uri: str) -> bool:
    return uri in RETORNOS_CLAUDE or bool(_RE_LOOPBACK.fullmatch(uri or ""))


def _ip(request: Request) -> str:
    return (request.headers.get("cf-connecting-ip")
            or (request.headers.get("x-forwarded-for") or "").split(",")[0].strip()
            or (request.client.host if request.client else ""))


def _quem(request: Request) -> dict:
    """De onde veio a chamada — perguntas 4 e 6. O IP NÃO vai pro log (o do
    Pedro abrindo a tela é dado pessoal); vai só se está na faixa do Claude.
    `cf_ray` é pra cruzar com os Security Events do Cloudflare; ele aparece nos
    DOIS hosts (o Render também passa por um Cloudflare), então quem diz se
    passou pelas NOSSAS regras é `zona_ai_arq`."""
    try:
        na_faixa = ipaddress.ip_address(_ip(request)) in FAIXA_CLAUDE
    except ValueError:
        na_faixa = None
    host = _host(request)
    return {"host": host,
            "zona_ai_arq": host == "api.ai.arq.br",
            "cf_ray": (request.headers.get("cf-ray") or "")[:40],
            "faixa_claude": na_faixa,
            "ua": (request.headers.get("user-agent") or "")[:120],
            "origin": (request.headers.get("origin") or "")[:120],
            "barra": request.url.path.endswith("/") and request.url.path != "/"}


def _sem_cache(resp: Response) -> Response:
    resp.headers["Cache-Control"] = "no-store"
    resp.headers["Pragma"] = "no-cache"
    return resp


def _nao_existe():
    return JSONResponse({"detail": "Not Found"}, status_code=404)


async def _corpo_limitado(request: Request, teto: int):
    """Lê o corpo contando os bytes ENQUANTO chegam; passou do teto, para e
    devolve None (o `[:N]` depois de `body()` já tinha o corpo inteiro na RAM)."""
    partes, n = [], 0
    async for pedaco in request.stream():
        n += len(pedaco)
        if n > teto:
            return None
        partes.append(pedaco)
    return b"".join(partes)


# ═══════════════════════════════ descoberta ═════════════════════════════════
def _prm(host: str) -> dict:
    return {"resource": _recurso(host),
            "authorization_servers": [_base(host)],
            "scopes_supported": [ESCOPO],
            "bearer_methods_supported": ["header"],
            "resource_name": NOME}


# O Claude tenta primeiro o PRM com o caminho do recurso e cai pra raiz.
@router.get("/.well-known/oauth-protected-resource" + CAMINHO_MCP)
@router.get("/.well-known/oauth-protected-resource")
async def metadados_do_recurso(request: Request):
    if not ligado():
        return _nao_existe()
    _registrar("descoberta-recurso", dict(_quem(request), caminho=request.url.path), _ip(request))
    return JSONResponse(_prm(_host(request)))


def _metadados_emissor(host: str) -> dict:
    b = _base(host)
    return {
        "issuer": b,
        "authorization_endpoint": b + "/authorize",
        "token_endpoint": b + "/token",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "code_challenge_methods_supported": ["S256"],
        # as DUAS marcas: sem qualquer uma o Claude cai pro DCR, que nem
        # anunciamos (o erro fica à vista em vez de um 2º caminho calado)
        "token_endpoint_auth_methods_supported": ["none"],
        "client_id_metadata_document_supported": True,
        "scopes_supported": [ESCOPO, "offline_access"],
        "authorization_response_iss_parameter_supported": True,
    }


@router.get("/.well-known/oauth-authorization-server")
@router.get("/.well-known/openid-configuration")
async def metadados_do_emissor(request: Request):
    if not ligado():
        return _nao_existe()
    _registrar("descoberta-emissor", dict(_quem(request), caminho=request.url.path), _ip(request))
    return JSONResponse(_metadados_emissor(_host(request)))


# ═══════════════════════════ o documento do cliente (CIMD) ═══════════════════
class _NaoSegue(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None           # o 3xx volta como HTTPError e vira "erro" no log


_SEM_REDIRECT = urllib.request.build_opener(_NaoSegue)


def _cimd_buscavel(client_id: str) -> str:
    """"" se pode buscar; senão o motivo."""
    try:
        u = urllib.parse.urlsplit(client_id)
        porta = u.port
    except ValueError:
        return "client_id ilegível"
    if (u.scheme != "https" or (u.hostname or "") not in HOSTS_CIMD or porta not in (None, 443)
            or u.username or u.password or not u.path.startswith("/oauth/")):
        return "host fora da lista"
    return ""


def _buscar_cimd(client_id: str) -> dict:
    """Busca o documento CIMD — SÓ em claude.ai/claude.com sob /oauth/, sem
    seguir redirect, com teto de tempo e de tamanho. Devolve o que achou, sem
    levantar. Quem decide se o documento vale é `_cimd_recusa`."""
    motivo = _cimd_buscavel(client_id)
    if motivo:
        return {"buscado": False, "motivo": motivo}
    with _TRAVA:
        em_cache = _CIMD_CACHE.get(client_id)
    if em_cache and _agora() - em_cache[0] < 300:       # o documento vem com max-age=300
        return em_cache[1]
    r = {"buscado": True}
    try:
        req = urllib.request.Request(client_id, headers={"Accept": "application/json",
                                                         "User-Agent": "AI.arq-conector"})
        with _SEM_REDIRECT.open(req, timeout=5) as resp:
            r["http"] = resp.status
            bruto = resp.read(8193)
        if r["http"] != 200:
            r["erro"] = "status %s" % r["http"]
        elif len(bruto) > 8192:
            r["erro"] = "documento maior que 8 KB"
        else:
            doc = json.loads(bruto.decode("utf-8"))
            r["client_id_confere"] = doc.get("client_id") == client_id
            r["client_name"] = str(doc.get("client_name") or "")[:80]
            r["redirect_uris"] = [str(x)[:120] for x in (doc.get("redirect_uris") or [])][:10]
            r["auth_method"] = str(doc.get("token_endpoint_auth_method") or "")[:40]
    except Exception as e:
        r["erro"] = type(e).__name__ + ": " + str(e)[:160]
    if "erro" not in r:                                   # erro não vai pro cache
        with _TRAVA:
            _CIMD_CACHE[client_id] = (_agora(), r)
            while len(_CIMD_CACHE) > 50:
                _CIMD_CACHE.pop(next(iter(_CIMD_CACHE)))
    return r


def _buscar_cimd_com_vaga(client_id: str) -> dict:
    """Roda na thread de rede. Sem vaga, NÃO espera: anota "fila cheia"."""
    if not _SEMAFORO_REDE.acquire(blocking=False):
        return {"buscado": False, "motivo": "fila cheia"}
    try:
        return _buscar_cimd(client_id)
    finally:
        _SEMAFORO_REDE.release()


async def _cimd_sem_prender_a_tela(client_id: str) -> dict:
    try:
        return await asyncio.wait_for(
            asyncio.get_running_loop().run_in_executor(_EXEC_REDE, _buscar_cimd_com_vaga, client_id), 3)
    except asyncio.TimeoutError:
        return {"buscado": True, "erro": "passou de 3 s — a tela não esperou"}


# ═════════════════════════════════ autorizar ═════════════════════════════════
_CAMPOS_AUTORIZAR = ("response_type", "client_id", "redirect_uri", "state", "scope",
                     "code_challenge", "code_challenge_method", "resource")


def _pagina(titulo: str, corpo_html: str, status: int = 200) -> HTMLResponse:
    r = HTMLResponse(
        "<!doctype html><html lang='pt-BR'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>{html.escape(titulo)}</title>"
        "<style>body{font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;"
        "background:#f5f6fb;color:#0f172a;margin:0;padding:24px 16px}"
        "main{max-width:440px;margin:40px auto;background:#fff;border:1px solid #e2e5f0;"
        "border-radius:12px;padding:24px}h1{font-size:20px;margin:0 0 12px}"
        "p{line-height:1.5;margin:0 0 12px}.t{font-size:13px;color:#475569}"
        "button{background:#4f46e5;color:#fff;border:0;border-radius:8px;padding:12px 18px;"
        "font-size:16px;cursor:pointer;width:100%}button:focus-visible{outline:3px solid #22d3ee}"
        "</style></head><body><main>" + corpo_html + "</main></body></html>",
        status_code=status)
    r.headers["X-Frame-Options"] = "DENY"
    r.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
    return _sem_cache(r)


def _validar_cliente(p: dict) -> str:
    """1º portão: client_id e retorno. Falhou aqui, o erro fica na TELA e
    nunca redireciona — mandar erro pra um redirect_uri não conferido é
    redirecionamento aberto (OAuth 2.1 §4.1.2.1)."""
    if not p.get("client_id"):
        return "client_id ausente"
    if len(p["client_id"]) > TAM_CLIENT_ID:
        return "client_id longo demais"
    if not _retorno_permitido(p.get("redirect_uri", "")):
        return "endereço de retorno fora da lista do Claude"
    return ""


def _validar_resto(p: dict, host: str):
    """2º portão, com o retorno já conferido: o erro VOLTA pro Claude por
    redirect (error, state, iss). Devolve (código, motivo) ou None."""
    if p.get("response_type") != "code":
        return ("unsupported_response_type", "response_type tem que ser code")
    if p.get("code_challenge_method") != "S256" or not _RE_DESAFIO.fullmatch(p.get("code_challenge") or ""):
        return ("invalid_request", "PKCE S256 é obrigatório")
    if p.get("resource") and not _mesmo_recurso(p["resource"], host):
        return ("invalid_target", "resource aponta pra outro servidor")
    return None


def _volta_com_erro(p: dict, host: str, erro: tuple) -> Response:
    q = {"error": erro[0], "error_description": erro[1], "iss": _base(host)}
    if p.get("state"):
        q["state"] = p["state"]
    sep = "&" if "?" in p["redirect_uri"] else "?"
    return _sem_cache(RedirectResponse(p["redirect_uri"] + sep + urllib.parse.urlencode(q),
                                       status_code=302))


def _host_de(url: str) -> str:
    """O HOST de uma URL, que é o que a tela mostra (o nome no documento CIMD
    quem escreve é o próprio cliente)."""
    try:
        return urllib.parse.urlsplit(url).hostname or "(desconhecido)"
    except ValueError:
        return "(desconhecido)"


def _sem_porta(uri: str) -> str:
    return re.sub(r"(?<=[a-z0-9])(:\d{1,5})(?=/)", "", uri, count=1)


def _cimd_recusa(c: dict, redirect_uri: str) -> str:
    """"" se o documento do cliente vale pra este pedido; senão o motivo. Na
    prova isto era só anotado; aqui é EXIGIDO: é o documento que diz que quem
    pede é mesmo o Claude e pra onde ele aceita receber o código."""
    if not c.get("buscado"):
        return "o cliente não se identificou por documento"
    if c.get("erro"):
        return "não consegui ler o documento do cliente — tente de novo em instantes"
    if c.get("client_id_confere") is not True:
        return "o documento do cliente não confere com quem pediu"
    uris = [u for u in (c.get("redirect_uris") or []) if isinstance(u, str)]
    if redirect_uri in uris:
        return ""
    # no loopback a porta é livre (RFC 8252 §7.3): compara sem ela
    if _RE_LOOPBACK.fullmatch(redirect_uri) and any(
            _RE_LOOPBACK.fullmatch(u) and _sem_porta(u) == _sem_porta(redirect_uri) for u in uris):
        return ""
    return "o endereço de retorno não está no documento do cliente"


async def _conferir(p: dict, host: str):
    """Os três portões do pedido. Devolve (motivo, resto, cimd): `motivo` fica
    na TELA e nunca redireciona; `resto` volta pro cliente por redirect."""
    motivo = _validar_cliente(p)
    if not motivo and not p["client_id"].startswith("https://"):
        motivo = "o cliente não se identificou por documento"
    resto = None if motivo else _validar_resto(p, host)
    cimd = None
    # só busca o documento de pedido que PASSOU nos outros dois portões
    if not motivo and not resto:
        cimd = await _cimd_sem_prender_a_tela(p["client_id"])
        motivo = _cimd_recusa(cimd, p["redirect_uri"])
    return motivo, resto, cimd


def _volta_de(p: dict) -> str:
    return ("este computador (localhost)" if _RE_LOOPBACK.fullmatch(p["redirect_uri"])
            else _host_de(p["redirect_uri"]))


@router.get("/authorize")
async def autorizar(request: Request):
    """Confere o pedido e manda o navegador pra tela do SITE. Os parâmetros vão
    no FRAGMENTO: não chegam ao servidor do site nem ao log dele. A tela devolve
    tudo em `/conector/permitir`, que confere de novo — nada do que passa pelo
    navegador é confiado."""
    if not ligado():
        return _nao_existe()
    host = _host(request)
    p = {k: request.query_params.get(k, "") for k in _CAMPOS_AUTORIZAR}
    motivo, resto, cimd = await _conferir(p, host)
    info = dict(_quem(request), client_id=p["client_id"][:200],
                retorno=_host_de(p["redirect_uri"])[:80],
                tem_resource=bool(p["resource"]),
                resource=_mesmo_recurso(p["resource"], host) if p["resource"] else "",
                escopo=p["scope"][:80], tem_state=bool(p["state"]),
                recusado=motivo or (resto[1] if resto else ""))
    if cimd is not None:
        info["cimd"] = cimd
    _registrar("autorizar", info, _ip(request))
    if motivo:
        return _pagina("Pedido recusado", f"<h1>Pedido recusado</h1><p>{html.escape(motivo)}.</p>", 400)
    if resto:
        return _volta_com_erro(p, host, resto)
    frag = urllib.parse.urlencode(dict({k: p[k] for k in _CAMPOS_AUTORIZAR if p[k]}, host=host))
    # 302 (nunca 307): é a navegação do navegador indo pra tela
    return _sem_cache(RedirectResponse(TELA + "#" + frag, status_code=302))


# ═══════════════════════ a tela do site fala com o servidor ══════════════════
async def _pedido_da_tela(request: Request):
    """O pedido que a tela devolve, em JSON. Só texto, só os campos conhecidos."""
    bruto = await _corpo_limitado(request, TETO_CORPO_TELA)
    try:
        corpo = json.loads(bruto) if bruto else None
    except (ValueError, RecursionError):
        corpo = None
    if not isinstance(corpo, dict):
        return None
    return {k: (corpo.get(k) if isinstance(corpo.get(k), str) else "") for k in _CAMPOS_AUTORIZAR}


def _recusa_tela(texto: str, status: int = 400) -> Response:
    return _sem_cache(JSONResponse({"ok": False, "detail": texto}, status_code=status))


@router.post("/conector/conferir")
async def tela_conferir(request: Request):
    """O que a tela mostra, dito pelo SERVIDOR: quem pede e pra onde o acesso
    volta, pelos HOSTS (o nome no documento quem escreve é o próprio cliente)."""
    if not ligado():
        return _nao_existe()
    ip = _ip(request)
    if ip and not _passa("conferir:" + ip, (60, 600)):
        return _recusa_tela("Muitas tentativas. Espere alguns minutos.", 429)
    p = await _pedido_da_tela(request)
    if p is None:
        return _recusa_tela("pedido ilegível")
    motivo, resto, _cimd = await _conferir(p, _host(request))
    if motivo or resto:
        return _recusa_tela(motivo or resto[1])
    return _sem_cache(JSONResponse({"ok": True, "cliente": _host_de(p["client_id"]), "volta": _volta_de(p)}))


@router.post("/conector/permitir")
async def tela_permitir(request: Request):
    """O "Permitir" da tela. Quem permite é a conta do SITE que vem no
    cabeçalho (não cookie: outra página não consegue forjar a chamada). Devolve
    pra onde o navegador vai — a volta pro Claude com o código."""
    if not ligado():
        return _nao_existe()
    host, ip = _host(request), _ip(request)
    try:
        user = await _usuario(request)
    except guarda.Indisponivel:
        return _fora_do_ar()
    if not user or not user.get("id"):
        return _recusa_tela("Entre na sua conta do AI.arq para continuar.", 401)
    p = await _pedido_da_tela(request)
    if p is None:
        return _recusa_tela("pedido ilegível")
    motivo, resto, cimd = await _conferir(p, host)
    if motivo or resto:
        _registrar("permitir-recusado", dict(_quem(request), motivo=motivo or resto[1]), ip)
        return _recusa_tela(motivo or resto[1])
    if not _conta_liberada(user):
        _registrar("permitir-recusado", dict(_quem(request), motivo="conta fora da lista"), ip)
        return _recusa_tela("O conector ainda não está liberado para a sua conta.", 403)
    if ip and not _passa("codigo:" + ip, CODIGOS_POR_IP):
        _registrar("permitir-recusado", dict(_quem(request), motivo="muitos pedidos deste IP"), ip)
        return _recusa_tela("Muitas tentativas. Espere alguns minutos e tente de novo.", 429)
    codigo = secrets.token_urlsafe(32)
    agora = _agora()
    with _TRAVA:
        _podar(_CODIGOS, agora)
        cheio = len(_CODIGOS) >= TETO_GUARDADOS
        if not cheio:
            _CODIGOS[codigo] = {"exp": agora + VIDA_CODIGO, "client_id": p["client_id"],
                                "redirect_uri": p["redirect_uri"], "desafio": p["code_challenge"],
                                "host": host, "usado": False, "concessao": None,
                                "user_id": str(user["id"]),
                                "cliente_nome": str((cimd or {}).get("client_name") or "Claude")[:80]}
    if cheio:
        _registrar("permitir-recusado", dict(_quem(request), motivo="teto de códigos"), ip)
        return _fora_do_ar()
    _registrar("permitiu", dict(_quem(request), client_id=p["client_id"][:200]), ip)
    q = {"code": codigo, "iss": _base(host)}
    if p["state"]:
        q["state"] = p["state"]
    sep = "&" if "?" in p["redirect_uri"] else "?"
    return _sem_cache(JSONResponse({"ok": True, "ir_para": p["redirect_uri"] + sep + urllib.parse.urlencode(q)}))


@router.post("/conector/negar")
async def tela_negar(request: Request):
    """O "Cancelar" da tela: a volta pro Claude dizendo que a pessoa não quis.
    Só com o retorno conferido — erro mandado pra endereço qualquer é
    redirecionamento aberto."""
    if not ligado():
        return _nao_existe()
    p = await _pedido_da_tela(request)
    if p is None:
        return _recusa_tela("pedido ilegível")
    motivo = _validar_cliente(p)
    if motivo:
        return _recusa_tela(motivo)
    host = _host(request)
    _registrar("negou", dict(_quem(request), client_id=p["client_id"][:200]), _ip(request))
    q = {"error": "access_denied", "error_description": "a pessoa não permitiu", "iss": _base(host)}
    if p["state"]:
        q["state"] = p["state"]
    sep = "&" if "?" in p["redirect_uri"] else "?"
    return _sem_cache(JSONResponse({"ok": True, "ir_para": p["redirect_uri"] + sep + urllib.parse.urlencode(q)}))


# ═══════════════════════════════════ token ═══════════════════════════════════
def _erro_oauth(erro: str, descricao: str, status: int = 400) -> Response:
    return _sem_cache(JSONResponse({"error": erro, "error_description": descricao},
                                   status_code=status))


@router.post("/token")
async def token(request: Request):
    if not ligado():
        return _nao_existe()
    host = _host(request)
    quem = _quem(request)
    ip = _ip(request)
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype != "application/x-www-form-urlencoded":
        _registrar("token", dict(quem, ok=False, motivo="content-type " + ctype[:60]), ip)
        return _erro_oauth("invalid_request", "use application/x-www-form-urlencoded")
    corpo = await _corpo_limitado(request, TETO_CORPO_TOKEN)
    if corpo is None:
        _registrar("token", dict(quem, ok=False, motivo="corpo grande demais"), ip)
        return _erro_oauth("invalid_request", "corpo grande demais", 413)
    listas = urllib.parse.parse_qs(corpo.decode("utf-8", "replace"), keep_blank_values=True)
    if any(len(v) > 1 for v in listas.values()):
        # parâmetro repetido = invalid_request (OAuth 2.1 §3.2)
        _registrar("token", dict(quem, ok=False, motivo="parâmetro repetido"), ip)
        return _erro_oauth("invalid_request", "parâmetro repetido")
    # parâmetro vazio conta como ausente
    f = {k: v[0] for k, v in listas.items() if v[0] != ""}
    tipo = f.get("grant_type", "")
    try:
        if tipo == "authorization_code":
            r = await _trocar_codigo(f, host)
        elif tipo == "refresh_token":
            r = await _renovar(f, host)
        else:
            r = ("unsupported_grant_type", "grant_type não suportado")
    except guarda.Indisponivel:
        # 🚨 banco fora do ar NÃO é "papel ruim": 503, e o Claude tenta de novo
        r = ("temporarily_unavailable", "tente de novo em instantes")
    if isinstance(r, tuple):
        _registrar("token", dict(quem, grant=tipo[:30], ok=False, motivo=r[1]), ip)
        if r[0] == "temporarily_unavailable":
            resp = _erro_oauth(r[0], r[1], 503)
            resp.headers["Retry-After"] = "5"
            return resp
        return _erro_oauth(r[0], r[1])
    info = r.pop("_log")
    r.pop("_concessao", None)
    _ULTIMA_CHAVE_EMITIDA[host] = _agora()
    _registrar("token", dict(quem, grant=tipo, ok=True, expires_in=r["expires_in"],
                             client_id=f.get("client_id", "")[:200],
                             tem_resource=bool(f.get("resource")),
                             escopo_pedido=f.get("scope", "")[:80], **info), ip)
    return _sem_cache(JSONResponse(r))


async def _trocar_codigo(f: dict, host: str):
    codigo = f.get("code", "")
    agora = _agora()
    with _TRAVA:
        c = _CODIGOS.get(codigo)
        if not c or c["exp"] < agora:
            return ("invalid_grant", "código inválido ou vencido")
        # os parâmetros são conferidos ANTES de olhar se o código já foi usado:
        # replay com parâmetro errado só é negado; replay VÁLIDO revoga tudo
        if c["host"] != host:
            return ("invalid_grant", "código emitido por outro endereço")
        if f.get("client_id", "") != c["client_id"]:
            return ("invalid_grant", "client_id diferente do pedido")
        if "redirect_uri" in f and f["redirect_uri"] != c["redirect_uri"]:
            return ("invalid_grant", "redirect_uri diferente do pedido")
        v = f.get("code_verifier", "")
        if not _RE_VERIFICADOR.fullmatch(v) or _pkce_s256(v) != c["desafio"]:
            return ("invalid_grant", "verificador PKCE não confere")
        if f.get("resource") and not _mesmo_recurso(f["resource"], host):
            return ("invalid_target", "resource aponta pra outro servidor")
        ja_usado, concessao = c["usado"], c["concessao"]
        # marcado ANTES de ir ao banco: duas trocas ao mesmo tempo não rendem dois pares
        c["usado"] = True
    if ja_usado:
        # o MESMO código, válido, pela 2ª vez: alguém tem uma cópia dele. A
        # conexão que ele já rendeu morre junto (OAuth 2.1 §4.1.3).
        if concessao:
            await _no_banco(guarda.revogar, concessao, "codigo-reusado", int(agora))
        return ("invalid_grant", "código já usado — conexão revogada")
    try:
        novo = await _no_banco(guarda.emitir, c["user_id"], c["client_id"], c["cliente_nome"],
                               _recurso(host), int(agora))
    except guarda.Cheio:
        return ("invalid_grant", "esta conta já tem conexões demais — desligue uma em ai.arq.br/conectar.html")
    except guarda.Indisponivel:
        with _TRAVA:
            c["usado"] = False          # nada foi emitido: o mesmo código pode tentar de novo
        raise
    with _TRAVA:
        c["concessao"] = novo["_concessao"]
    novo["_log"] = {"geracao": 1, "repetida": False}
    return novo


async def _renovar(f: dict, host: str):
    # o pedido de renovação pode vir sem scope ou com escopos OIDC (#840):
    # não se exige nem se confere scope aqui
    return await _no_banco(guarda.renovar, f.get("refresh_token", ""), f.get("client_id", ""),
                           _recurso(host), int(_agora()))


# ═══════════════════════════════ o servidor MCP ══════════════════════════════
def _forma(valor: str) -> str:
    """Que CARA tem a credencial que não valeu — sem o segredo (a #1038 pode
    chegar como "Bearer undefined", e isso tem que se distinguir de chave velha)."""
    v = valor.strip()
    if v.lower() in ("", "undefined", "null", "none"):
        return "palavra"
    if v.count(".") == 2:
        return "jwt"
    if re.fullmatch(r"[A-Za-z0-9_-]{43}", v):
        return "nossa"
    return "outra"


async def _chave_valida(request: Request, host: str):
    """(estado, dados, detalhe): estado ∈ sem-cabecalho | outro-esquema | invalida |
    revogada | vencida | outro-recurso | indisponivel | ok.
    🔒 Só o que tem a CARA da nossa chave chega ao banco: a sessão do site (um
    JWT) mandada aqui é recusada sem pergunta nenhuma."""
    a = request.headers.get("authorization") or ""
    if not a:
        return "sem-cabecalho", None, {}
    esquema, _, valor = a.partition(" ")
    detalhe = {"forma": _forma(valor), "tam": len(valor.strip())}
    if esquema.lower() != "bearer" or not valor.strip():
        return "outro-esquema", None, detalhe
    if detalhe["forma"] != "nossa":
        return "invalida", None, detalhe
    try:
        estado, d = await _no_banco(guarda.validar, valor.strip(), _recurso(host), int(_agora()))
    except guarda.Indisponivel:
        return "indisponivel", None, detalhe
    return estado, d, detalhe


def _pede_chave(estado: str, host: str) -> Response:
    """401 SEMPRE (403 comum é erro terminal pro Claude — #430), com o
    WWW-Authenticate que aponta a descoberta. O corpo é só informativo.
    🚨 Menos quando foi o BANCO que não respondeu: aí é 503, sem
    WWW-Authenticate — 401 faria o Claude jogar fora uma conexão boa."""
    if estado == "indisponivel":
        r = JSONResponse({"error": "temporarily_unavailable",
                          "error_description": "Tente de novo em instantes"}, status_code=503)
        r.headers["Retry-After"] = "5"
        return r
    www = f'Bearer resource_metadata="{_url_prm(host)}", scope="{ESCOPO}"'
    if estado not in ("sem-cabecalho",):
        www += ', error="invalid_token"'
    r = JSONResponse({"error": "invalid_token",
                      "error_description": "Autenticação necessária"}, status_code=401)
    r.headers["WWW-Authenticate"] = www
    return r


def _ferramenta():
    return {
        "name": "teste_de_conexao",
        "title": "Teste de conexão do AI.arq",
        "description": ("Confere se a conexão com a sua conta do AI.arq funciona. "
                        "Nesta fase não lê projetos."),
        "inputSchema": {"type": "object", "additionalProperties": False},
        # destructiveHint e openWorldHint valem TRUE se omitidos: explícitos
        "annotations": {"title": "Teste de conexão do AI.arq", "readOnlyHint": True,
                        "destructiveHint": False, "idempotentHint": True,
                        "openWorldHint": False},
    }


def _responder(msg: dict, chave: dict, versao: str):
    """Uma mensagem JSON-RPC -> resposta (ou None se for notificação ou
    resposta do cliente). O `id` volta com o MESMO tipo que chegou."""
    metodo = msg.get("method")
    if not isinstance(metodo, str) or "id" not in msg:
        return None
    mid = msg.get("id")

    def ok(res):
        return {"jsonrpc": "2.0", "id": mid, "result": res}

    def erro(cod, texto):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": cod, "message": texto}}

    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    if metodo == "initialize":
        # versão que não atendemos NÃO é erro: responde a nossa (lifecycle)
        pedida = str(params.get("protocolVersion") or "")
        return ok({"protocolVersion": pedida if pedida in VERSOES else VERSAO_PADRAO,
                   "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": "aiarq", "title": NOME,
                                  "version": "1.0.0",
                                  "description": SOBRE,
                                  "websiteUrl": "https://ai.arq.br",
                                  "icons": _ICONES}})
    if metodo == "ping":
        return ok({})
    if metodo == "tools/list":
        return ok({"tools": [_ferramenta()]})
    if metodo == "tools/call":
        nome = str(params.get("name") or "")
        if nome != "teste_de_conexao":
            return erro(-32602, "Unknown tool: " + nome[:64])
        texto = ("✅ Conectado à sua conta do AI.arq.\n"
                 f"Protocolo em uso: {versao or 'não informado'}.\n"
                 "Nesta fase o conector só confere a conexão: ele ainda não lê projetos.")
        return ok({"content": [{"type": "text", "text": texto}], "isError": False})
    # na era 2025, método desconhecido = HTTP 200 com -32601 (404 seria "sessão encerrada")
    return erro(-32601, "Method not found")


def _pedido_de_2026(msg: dict, versao_cab: str) -> bool:
    """Pedido da spec 2026-07-28 (sem initialize). Qualquer método pode ser o
    1º: server/discover é opcional no HTTP. O initialize negocia pelo corpo,
    não pelo cabeçalho (que ele nem precisa mandar)."""
    if msg.get("method") == "initialize":
        return False
    if msg.get("method") == "server/discover":
        return True
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
    if "io.modelcontextprotocol/protocolVersion" in meta:
        return True
    return bool(versao_cab) and versao_cab not in VERSOES


@router.post(CAMINHO_MCP)
@router.post(CAMINHO_MCP + "/")     # sem 307: o Claude segue o 3xx e perde a chave (#1056)
async def mcp(request: Request):
    if not ligado():
        return _nao_existe()
    host = _host(request)
    quem = _quem(request)
    ip = _ip(request)
    versao_cab = (request.headers.get("mcp-protocol-version") or "")[:40]
    estado, chave, detalhe = await _chave_valida(request, host)
    bruto = await _corpo_limitado(request, TETO_CORPO_MCP)
    try:
        corpo = json.loads(bruto or b"null") if bruto is not None else None
    except (ValueError, RecursionError):       # JSON fundo demais não vira 500
        corpo = None
    msg = corpo if isinstance(corpo, dict) else {}
    params = msg.get("params") if isinstance(msg.get("params"), dict) else {}
    info_cli = params.get("clientInfo") if isinstance(params.get("clientInfo"), dict) else {}
    base_log = dict(quem, metodo=str(msg.get("method") or "")[:40],
                    versao_cabecalho=versao_cab,
                    versao_pedida=str(params.get("protocolVersion") or "")[:40] if msg.get("method") == "initialize" else "",
                    cliente=(str(info_cli.get("name") or "")[:40] + " " + str(info_cli.get("version") or "")[:20]).strip(),
                    tem_meta=isinstance(params.get("_meta"), dict),
                    mcp_method=(request.headers.get("mcp-method") or "")[:40],
                    tem_sessao=bool(request.headers.get("mcp-session-id")),
                    chave=estado, **detalhe)
    if estado != "ok":
        # 🚨 a assinatura da #1038: chave emitida há pouco NESTE host e a chamada
        # chega sem ela. A sonda de cadastro (initialize via python-httpx, antes
        # do login) é legítima e não conta.
        t = _ULTIMA_CHAVE_EMITIDA.get(host)
        seg = int(_agora() - t) if t else None
        base_log["seg_desde_ultima_chave_deste_host"] = seg
        base_log["processo_desde_seg"] = int(_agora() - _PROCESSO_DESDE)
        base_log["suspeita_1038"] = bool(estado != "indisponivel" and seg is not None and seg < 1800
                                         and not quem["ua"].lower().startswith("python-httpx"))
        _registrar({"sem-cabecalho": "mcp-sem-chave", "indisponivel": "mcp-banco-fora"}.get(
            estado, "mcp-chave-recusada"), base_log, ip)
        return _pede_chave(estado, host)
    base_log["geracao"] = chave.get("geracao")
    if bruto is None:
        _registrar("mcp", dict(base_log, http=413, motivo="corpo grande demais"), ip)
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32600, "message": "Request too large"}}, status_code=413)
    if isinstance(corpo, list):
        # lote saiu na 2025-06-18; não negociamos a 2025-03-26
        _registrar("mcp", dict(base_log, http=400, motivo="lote"), ip)
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32600, "message": "Batch not supported"}},
                            status_code=400)
    if not isinstance(corpo, dict):
        _registrar("mcp", dict(base_log, http=400, motivo="corpo ilegível"), ip)
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "Parse error"}}, status_code=400)
    if _pedido_de_2026(msg, versao_cab):
        # 🔑 400 com corpo VAZIO: é o sinal sem ambiguidade pra o cliente 2026
        # voltar ao initialize. Corpo com -32022/-32020/-32601 faz ele concluir
        # que o servidor é moderno e NÃO voltar (spec 2026-07-28, streamable-http,
        # "Backward Compatibility"). E nunca Mcp-Session-Id aqui.
        _registrar("mcp", dict(base_log, http=400, motivo="era 2026 — pedindo a volta"), ip)
        return Response(status_code=400)
    resposta = _responder(msg, chave, versao_cab or base_log["versao_pedida"])
    _registrar("mcp", dict(base_log, http=200 if resposta else 202), ip)
    if resposta is None:
        return Response(status_code=202)       # notificação: 202 SEM corpo
    return JSONResponse(resposta)


@router.get(CAMINHO_MCP)
@router.get(CAMINHO_MCP + "/")
@router.delete(CAMINHO_MCP)
@router.delete(CAMINHO_MCP + "/")
async def mcp_sem_post(request: Request):
    if not ligado():
        return _nao_existe()
    # o Claude abre um GET de SSE depois do initialized e segue com 405 (#1013).
    # Sem ir ao banco: a resposta é a mesma com ou sem chave.
    _registrar("mcp-get", dict(_quem(request), metodo_http=request.method,
                               tem_chave=bool(request.headers.get("authorization"))), _ip(request))
    r = Response(status_code=405)
    r.headers["Allow"] = "POST"
    return r


# ═══════════════════════════ Minha Conta (sessão do SITE) ════════════════════
@router.get("/api/conector/conexoes")
async def conexoes(request: Request):
    """As conexões vivas da conta logada no site. Nenhum hash sai daqui."""
    if not ligado():
        return _nao_existe()
    try:
        user = await _usuario(request)
        if not user or not user.get("id"):
            return _recusa_tela("Entre na sua conta do AI.arq.", 401)
        lista = await _no_banco(guarda.listar, str(user["id"]), int(_agora()))
    except guarda.Indisponivel:
        return _fora_do_ar()
    return _sem_cache(JSONResponse({"ok": True, "conexoes": lista}))


@router.post("/api/conector/desconectar")
async def desconectar(request: Request):
    """O dono desliga uma conexão dele. A conta é conferida NA gravação: o id
    de outra conta não desliga nada, e a resposta é a mesma de "não existe"."""
    if not ligado():
        return _nao_existe()
    bruto = await _corpo_limitado(request, 1024)
    try:
        corpo = json.loads(bruto) if bruto else None
    except (ValueError, RecursionError):
        corpo = None
    id_ = corpo.get("id") if isinstance(corpo, dict) else None
    if not isinstance(id_, str) or not _RE_UUID.fullmatch(id_):
        return _recusa_tela("conexão não informada")
    try:
        user = await _usuario(request)
        if not user or not user.get("id"):
            return _recusa_tela("Entre na sua conta do AI.arq.", 401)
        feito = await _no_banco(guarda.desconectar, str(user["id"]), id_, int(_agora()))
    except guarda.Indisponivel:
        return _fora_do_ar()
    _registrar("desconectou", dict(_quem(request), feito=bool(feito)), _ip(request))
    return _sem_cache(JSONResponse({"ok": True, "desligada": bool(feito)}))
