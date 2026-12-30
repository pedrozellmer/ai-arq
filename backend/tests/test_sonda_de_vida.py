# -*- coding: utf-8 -*-
"""A sonda de vida do Render não pode depender de terceiro.

🔎 26/08/2026, primeira leitura do Render pelo conector. O serviço está com
`healthCheckPath` **VAZIO**: a plataforma não tem como saber se o processo
travou, e o deploy troca a instância sem esperar o app subir. E o log já
mostrava `GET /health → 404 Not Found` repetido — alguma coisa sonda esse
caminho e leva 404 desde sempre.

🚨 A armadilha que este guarda protege: usar o `/api/health` como sonda. Ele
consulta o Supabase (`projects?select=id&created_at=gte...`) pra contar
projetos do dia. Se o Supabase oscilar e essa rota falhar, o Render entra em
**laço de restart** — e um problema de terceiro vira queda nossa, derrubando
todo job em andamento.

🔑 Sonda de vida responde UMA pergunta: "o processo está de pé?". Quem quiser
diagnóstico usa `/api/health`.

📌 Contexto de por que restart importa aqui: em 26/08 a instância reiniciou por
memória às 10:19 e matou os dois jobs da cliente-16 no meio
([[test_envio_em_dobro]]). Restart não é evento inofensivo neste produto.
"""
import io
import os
import re
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

_FONTE = io.open(os.path.join(_BACKEND, "main.py"), encoding="utf-8").read()

import main as M  # noqa: E402


def _corpo_da_sonda():
    i = _FONTE.find('@app.get("/health")')
    assert i > 0, "a sonda de vida /health não existe"
    fim = _FONTE.find("@app.", i + 10)
    return _FONTE[i:fim if fim > i else i + 2000]


def _cliente():
    """Fala com o app pelo MESMO caminho do Render: uma requisicao HTTP.

    SEM `with`: o context manager dispara os eventos de startup, que tocam
    banco. Quem sonda o Render nao roda startup nenhum.
    """
    from fastapi.testclient import TestClient
    return TestClient(M.app, raise_server_exceptions=False)


def test_a_sonda_existe():
    """EXECUTA a sonda pelo caminho do Render: um GET /health."""
    r = _cliente().get("/health")
    assert r.status_code == 200, (
        "GET /health respondeu %s — e este 404 que enche o log do Render e "
        "deixa a plataforma sem saber se o processo travou" % r.status_code)
    assert r.json() == {"ok": True}, r.text


class _Pisadas(list):
    """As pisadas da REQUISIÇÃO — o custo da sonda. `alheias` guarda as das
    threads de fundo: também barradas, mas não cobradas da sonda."""

    def __init__(self):
        super().__init__()
        self.alheias = []


def _pool_do_starlette():
    """O módulo de onde o Starlette tira o `run_sync` das rotas `def`
    (`starlette.concurrency.run_in_threadpool` chama `anyio.to_thread.run_sync`).
    Lido do próprio Starlette, que é dependência declarada."""
    import starlette.concurrency as _concorrencia
    return _concorrencia.anyio.to_thread


def _minar_todas_as_saidas(monkeypatch):
    """Mina TODA porta que sai do processo — e devolve a lista de pisadas.

    🪤 07/09/2026 — a versão anterior deste campo minado era uma LISTA FIXA de
    11 portas (urlopen, socket.create_connection, subprocess.Popen,
    psutil.virtual_memory e 7 helpers `_supa_*` escritos à mão). `requests` e
    `httpx` estão instalados no projeto e passavam batido; um helper `_supa_*`
    novo nasceria fora da lista. Agora:

      · a rede é minada EMBAIXO de todas as bibliotecas (`socket.socket.connect`
        e o DNS), além de cada biblioteca por cima;
      · os helpers de banco são varridos por PREFIXO no módulo, não listados;
      · disco (`open`), relógio (`sleep`) e leitura de processo (`psutil`)
        entram, porque custo também derruba sonda.
    """
    import builtins
    import http.client
    import io as _io
    import socket
    import subprocess
    import time
    import urllib.request
    # 🩸 22/09/2026 — o `import psutil` morava lá embaixo, DEPOIS da mina do
    # disco. O main só importa o psutil dentro do /api/health; num worker do
    # `-n auto` em que nenhum teste anterior chamou o /api/health, o import
    # acontecia AQUI, minado — e o psutil 5.9.8 lê /proc/stat ao ser importado
    # no Linux. A bancada do CI ficou vermelha acusando a sonda, que nem sabe
    # que o psutil existe. Quem arma a mina carrega o que vai minar ANTES.
    try:
        import psutil
    except ImportError:
        psutil = None
    import threading

    # 🩸 27/09/2026 — a bancada do CI no ce156b4 (commit que só mexia no SITE)
    # acusou a sonda de pagar por `urllib.request.urlopen, main._supabase_insert()`;
    # o commit seguinte, com o MESMO backend, passou. A mina registrava QUALQUER
    # thread do processo, e uma thread de FUNDO deixada por outro teste do mesmo
    # worker do `-n auto` pisou nela durante a medição. Reproduzido com uma
    # thread artificial: a mensagem sai idêntica à do CI.
    # 🔑 A sonda não é "a função liveness" (filtrar por ela esconderia custo de
    # middleware): é a REQUISIÇÃO, e a requisição tem linhagem. No TestClient,
    # cada GET abre uma thread de portal NOVA a partir da thread do teste;
    # middleware e rota async rodam nela, rota `def` roda numa worker thread
    # aberta pelo portal. Conta como custo da sonda a thread do teste e toda
    # thread aberta por ela, direta ou indiretamente, depois de armar. Thread
    # que já existia (e as filhas dela) continua minada, sem rede de verdade,
    # mas vai pra `pisadas.alheias`, não pra conta da sonda.
    # 🪤 O que isto NÃO atribui à sonda: trabalho entregue a uma thread que JÁ
    # existia por OUTRA porta que não o pool do anyio (fila própria, executor
    # global). Nenhum middleware de hoje faz isso; se um fizer, o custo sai
    # desta conta. O pool do anyio é seguido — ver o 🩸 de 29/12 abaixo.
    dona = threading.current_thread()
    pais = {}
    _start_original = threading.Thread.start

    def _start_com_pai(self, *a, **k):
        pais[self] = threading.current_thread()
        return _start_original(self, *a, **k)

    monkeypatch.setattr(threading.Thread, "start", _start_com_pai)

    # 🩸 29/12/2026 — a bancada do CI no 7249be56 (commit que só trazia imagem
    # e post de blog) reprovou os dois controles de "rota def": DID NOT RAISE.
    # Entre a bancada verde do commit anterior e essa saiu o anyio 4.17.0, que o
    # CI instala sem versão presa. Reproduzido aqui: 4.13.0 passa, 4.17.0
    # reprova os mesmos dois. O que mudou: até a 4.16 cada laço de eventos
    # abria as próprias worker threads (a requisição medida abria uma NOVA,
    # filha do portal); a 4.17 tem UM pool do processo e reaproveita a thread
    # ociosa por 10 s. A worker que o aquecimento abriu ANTES das minas atende
    # a requisição medida, não tem linhagem até o teste, e o custo de uma rota
    # `def` ia pra `alheias` — o guarda passava verde com a sonda pagando banco.
    # 🔑 Linhagem de THREAD não basta quando o trabalho é ENTREGUE a uma thread
    # que já existia. Para o pool do anyio (é por ele que o Starlette roda rota
    # `def` e dependência síncrona), a função entregue passa a carregar quem
    # pediu: enquanto ela roda, a worker é filha de quem entregou.
    # 🩸 30/12/2026 — a 1ª versão fazia `import anyio.to_thread` aqui, e a
    # bancada do CI (422d7ccb) reprovou no `test_dependencia_de_teste_declarada`:
    # o anyio vem de carona com o Starlette, ninguém o declara. E o import
    # estava num `try/except ImportError` — faltando a biblioteca, o guarda
    # perderia a adoção CALADO. O que interessa é "o pool por onde o Starlette
    # roda a rota `def`", então a porta é o próprio Starlette: o módulo que ele
    # importou. Se um dia ele trocar o jeito de importar, isto quebra ALTO
    # (AttributeError), que é o que um guarda deve fazer.
    adotadas = {}
    _para_thread = _pool_do_starlette()
    _run_sync_original = _para_thread.run_sync

    async def _run_sync_com_pai(func, *args, **kwargs):
        quem_pediu = threading.current_thread()

        def _com_pai(*a):
            eu = threading.current_thread()
            tinha = adotadas.get(eu)
            adotadas[eu] = quem_pediu
            try:
                return func(*a)
            finally:
                if tinha is None:
                    adotadas.pop(eu, None)
                else:
                    adotadas[eu] = tinha

        return await _run_sync_original(_com_pai, *args, **kwargs)

    monkeypatch.setattr(_para_thread, "run_sync", _run_sync_com_pai)

    def _da_requisicao():
        t, vistos = threading.current_thread(), set()
        while t is not None and t not in vistos:
            if t is dona:
                return True
            vistos.add(t)
            t = adotadas.get(t) or pais.get(t)
        return False

    pisadas = _Pisadas()

    def _pisar(o_que):
        if _da_requisicao():
            pisadas.append(o_que)
        else:
            pisadas.alheias.append("%s [thread de fundo: %s]"
                                   % (o_que, threading.current_thread().name))

    def _mina(nome):
        def _explode(*a, **k):
            _pisar(nome)
            raise AssertionError("a sonda de vida tocou em %s" % nome)
        return _explode

    def _armar(obj, attr, nome):
        if obj is not None and hasattr(obj, attr):
            monkeypatch.setattr(obj, attr, _mina(nome), raising=False)

    # ── rede: a camada de baixo (pega requests, httpx, urllib, supabase-py…)
    #    🪤 `socket.socket.connect` NÃO pode explodir sem olhar o destino: no
    #    Windows o próprio laço de eventos do asyncio abre um par de sockets em
    #    127.0.0.1 pra acordar a si mesmo. A mina deixa a volta local passar e
    #    só denuncia quem sai da máquina — que é o caso perigoso.
    _LOCAIS = ("127.0.0.1", "::1", "localhost", "0.0.0.0", "")

    def _mina_de_saida(orig, nome):
        def _talvez(self, endereco, *a, **k):
            destino = endereco[0] if isinstance(endereco, tuple) else endereco
            if str(destino) not in _LOCAIS:
                _pisar("%s -> %s" % (nome, destino))
                raise AssertionError("a sonda de vida abriu socket pra %s"
                                     % (destino,))
            return orig(self, endereco, *a, **k)
        return _talvez

    for _met in ("connect", "connect_ex"):
        monkeypatch.setattr(
            socket.socket, _met,
            _mina_de_saida(getattr(socket.socket, _met),
                           "socket.socket.%s" % _met))
    _armar(socket, "create_connection", "socket.create_connection")
    _armar(socket, "getaddrinfo", "DNS (socket.getaddrinfo)")
    _armar(socket, "gethostbyname", "DNS (socket.gethostbyname)")
    # ── rede: e cada biblioteca por cima, pra a mensagem dizer QUEM tentou
    _armar(urllib.request, "urlopen", "urllib.request.urlopen")
    _armar(http.client.HTTPConnection, "request", "http.client.HTTPConnection")
    # 🪤 `httpx.Client.send` NÃO pode ser minado: o TestClient do Starlette É um
    #    `httpx.Client` (com transporte ASGI em memória) — minar ali explode o
    #    próprio guarda, não a sonda. A porta certa é o transporte de REDE do
    #    httpx, que o TestClient nunca usa.
    for _mod, _cls, _met in (("requests", "Session", "request"),
                             ("requests", "api", "request"),
                             ("httpx", "HTTPTransport", "handle_request"),
                             ("httpx", "AsyncHTTPTransport", "handle_async_request")):
        try:
            _lib = __import__(_mod)
            _armar(getattr(_lib, _cls, None), _met, "%s.%s.%s" % (_mod, _cls, _met))
        except ImportError:
            pass
    # ── banco: TODO helper do main que fala com o Supabase, por prefixo
    for _nome in dir(M):
        if _nome.startswith("_supa"):
            _armar(M, _nome, "main.%s()" % _nome)
    # ── subprocesso, disco, relógio e leitura de processo: CUSTO
    _armar(subprocess, "Popen", "subprocess.Popen")
    _armar(subprocess, "run", "subprocess.run")
    _armar(os, "system", "os.system")
    # 🪤 18/09/2026 — a mina do disco dizia só "open() em disco", três vezes, e
    # eu passei um tempo ADIVINHANDO de longe qual arquivo era (o CI é Linux, a
    # minha máquina é Windows, e o defeito só aparecia lá). Mina que não diz o
    # nome da vítima obriga quem lê a teorizar — e teoria não conserta bancada.
    # Agora ela grava o CAMINHO.
    # 🩸 18/09 — e o CAMINHO sozinho ainda não bastou. A mina disse
    # "/proc/stat" (arquivo que só existe no Linux) e eu queimei QUATRO
    # hipóteses erradas tentando descobrir QUEM lia: o cgroup do commit da
    # manhã, o `startup` rodando dentro do request, o aquecimento da biblioteca
    # HTTP, o `psutil` do `/api/health`. Todas caíram contra os dados, e nenhuma
    # era reproduzível na minha máquina (Windows não tem /proc). Guarda que
    # falha em OUTRO sistema operacional precisa dizer quem chamou — senão quem
    # conserta adivinha de longe, que foi o que eu fiz a tarde inteira.
    import traceback as _tb

    # 🩸 22/09 — e o QUEM CHAMOU ainda escondia o culpado: o filtro tirava as
    # linhas deste arquivo, e o culpado era uma linha deste arquivo. A pilha
    # mostrava só o miolo do psutil. Agora a mina diz também a linha mais
    # funda do NOSSO código (backend/, fora das bibliotecas) — é ela que
    # alguém vai abrir pra consertar.
    def _nosso(quadro):
        caminho = os.path.abspath(quadro.filename)
        return caminho.startswith(_BACKEND) and "site-packages" not in caminho

    def _mina_de_disco(nome):
        def _explode(arquivo, *a, **k):
            _quem = [l.strip().replace("\n", " ")
                     for l in _tb.format_stack()[:-1]
                     if "test_sonda_de_vida" not in l][-3:]
            _meus = [q for q in _tb.extract_stack()[:-1] if _nosso(q)]
            _de_onde = ("%s:%d em %s(): %s" % (
                os.path.basename(_meus[-1].filename), _meus[-1].lineno,
                _meus[-1].name, (_meus[-1].line or "").strip())) if _meus else "?"
            _pisar("%s (%s) [nosso código: %s] <- %s"
                   % (nome, str(arquivo)[:70], _de_onde[:160],
                      " | ".join(_quem)[:300]))
            raise AssertionError("a sonda de vida abriu %s" % (arquivo,))
        return _explode

    monkeypatch.setattr(builtins, "open", _mina_de_disco("open() em disco"),
                        raising=False)
    monkeypatch.setattr(_io, "open", _mina_de_disco("io.open() em disco"),
                        raising=False)
    _armar(time, "sleep", "time.sleep")
    _armar(os, "statvfs", "os.statvfs")
    if psutil is not None:
        for _at in ("virtual_memory", "Process", "cpu_percent", "disk_usage"):
            _armar(psutil, _at, "psutil.%s" % _at)
    return pisadas


def test_a_sonda_NAO_toca_em_banco_nem_rede(monkeypatch):
    """🚨 O guarda que importa. Uma consulta aqui transforma oscilação do
    Supabase em laço de restart.

    🪤 A 1ª versão lia o FONTE e proibia substrings ("urllib", "requests"…).
    Um helper com outro nome, ou uma chamada indireta, passava verde. Agora a
    sonda roda com o campo minado ARMADO — se ela sair do processo por
    qualquer caminho, a mina registra QUEM foi.

    🩸 18/09/2026 — ESTE GUARDA PISCAVA, e a piscada era do teste, não da
    sonda. Ele armava a mina no PRIMEIRO request da vida do cliente HTTP, e o
    primeiro request carrega o que a biblioteca precisa uma vez só (CA, locale,
    mimetypes) — no Linux isso é `open()` em disco; no Windows, não. Resultado:
    verde na minha máquina, e no CI dependia de outro teste do mesmo worker já
    ter aquecido. Um arquivo de teste NOVO mudou a distribuição do `-n auto`, a
    sorte acabou, e a bancada ficou vermelha sem ninguém ter tocado na sonda.

    🔑 O aquecimento NÃO afrouxa o guarda: em produção a sonda responde a cada
    30 s, sempre quente, e é esse estado que importa. O teste irmão
    (`test_a_sonda_e_TRIVIAL`) já fazia exatamente isto desde 07/09 — eu só
    estava cobrando de um o que o outro já sabia.
    """
    cliente = _cliente()          # constrói ANTES de armar as minas
    cliente.get("/health")        # aquece a biblioteca, fora da medição
    pisadas = _minar_todas_as_saidas(monkeypatch)
    r = cliente.get("/health")
    assert pisadas == [], (
        "a sonda de vida saiu do processo por %s — se isso falhar, o Render "
        "reinicia o serviço em laço e derruba job de cliente no meio"
        % ", ".join(pisadas))
    assert r.status_code == 200, r.text
    assert r.json() == {"ok": True}, r.text


def test_CONTROLE_a_mina_de_disco_DIZ_qual_arquivo(monkeypatch):
    """Controle positivo da mina: ela tem que nomear a vítima.

    🩸 18/09/2026 — a mensagem antiga era "open() em disco, open() em disco,
    open() em disco". Com o CI em Linux e a minha máquina em Windows, isso me
    deixou adivinhando de longe qual arquivo era. Este controle garante que a
    próxima falha venha com o caminho junto."""
    _minar_todas_as_saidas(monkeypatch)
    import builtins
    try:
        builtins.open("/tmp/um-arquivo-que-nao-existe-de-proposito.txt")
    except AssertionError:
        pass
    # a lista de pisadas é interna ao helper; o que dá pra checar aqui é que a
    # mina levanta com o CAMINHO na mensagem — que é o que faltava.
    try:
        builtins.open("/tmp/outro.txt")
        raise AssertionError("a mina não armou")
    except AssertionError as e:
        assert "/tmp/outro.txt" in str(e), \
            "a mina explodiu sem dizer qual arquivo foi aberto: %s" % e


class _PsutilDeMentira:
    """Biblioteca que lê disco ao ser IMPORTADA — como o psutil 5.9.8 no
    Linux (`set_scputimes_ntuple("/proc")` abre /proc/stat no import). No
    Windows o psutil de verdade não faz isso, e o defeito só aparecia no CI."""

    def find_spec(self, nome, caminho=None, alvo=None):
        import importlib.util
        return importlib.util.spec_from_loader(nome, self) if nome == "psutil" else None

    def create_module(self, spec):
        return None

    def exec_module(self, modulo):
        with open(os.devnull, "rb"):
            pass
        modulo.virtual_memory = lambda: None


def test_CONTROLE_biblioteca_que_le_disco_no_IMPORT_nao_vira_pisada(monkeypatch):
    """🩸 22/09/2026 — a bancada do CI (commit 2f66c1f) acusou a sonda de ler
    /proc/stat. Quem lia era o PRÓPRIO guarda: importava o psutil depois de
    minar o disco. Aqui o import do psutil é forçado a acontecer dentro do
    helper, com um psutil que lê disco no import — como o de verdade no Linux.
    Com o import depois da mina, isto explode; com ele antes, fica limpo."""
    monkeypatch.setitem(sys.modules, "psutil", None)
    del sys.modules["psutil"]
    monkeypatch.setattr(sys, "meta_path", [_PsutilDeMentira()] + sys.meta_path)
    pisadas = _minar_todas_as_saidas(monkeypatch)
    assert pisadas == [], (
        "o guarda pisou na própria mina ao importar o psutil: %s" % pisadas)
    import psutil
    try:
        psutil.virtual_memory()
        raise AssertionError("a mina do psutil não armou")
    except AssertionError as e:
        assert "tocou em psutil.virtual_memory" in str(e), e


def _abre_um_arquivo_de_proposito():
    # por dentro de uma BIBLIOTECA (o pathlib chama o io.open), como o psutil:
    # a linha que interessa é esta, não a de dentro da biblioteca
    import pathlib
    pathlib.Path("/tmp/um-arquivo-que-nao-existe-de-proposito.txt").read_text()


def test_CONTROLE_a_mina_de_disco_DIZ_a_linha_do_nosso_codigo(monkeypatch):
    """🩸 22/09 — a pilha que a mina gravava mostrava só o miolo do psutil: o
    filtro tirava as linhas deste arquivo, e o culpado estava neste arquivo.
    A pisada tem que dizer a linha mais funda do NOSSO código."""
    pisadas = _minar_todas_as_saidas(monkeypatch)
    try:
        _abre_um_arquivo_de_proposito()
    except AssertionError:
        pass
    assert len(pisadas) == 1, pisadas
    assert "[nosso código: test_sonda_de_vida.py:" in pisadas[0], pisadas[0]
    assert "_abre_um_arquivo_de_proposito()" in pisadas[0], pisadas[0]
    assert "read_text()" in pisadas[0], pisadas[0]


def test_a_sonda_e_TRIVIAL(monkeypatch):
    """A sonda tem que ser BARATA, não só limpa: ela responde a cada 30 s e é
    ela que decide se o Render mata a instância.

    🪤 07/09/2026 — a versão anterior dizia medir CUSTO e media uma lista de
    nomes proibidos. Custo por qualquer outra porta (`psutil.Process`, `open()`,
    `time.sleep`, DNS) passava batido contanto que a resposta continuasse
    `{"ok": True}` — e sonda que se auto-derruba sob pressão é a doença
    inteira de volta (o restart de 26/08 10:19 matou os dois jobs da
    cliente-16). Agora o guarda cobra TEMPO, medido.
    """
    import time as _t
    cliente = _cliente()
    cliente.get("/health")        # aquece import/rota, fora da medição
    pisadas = _minar_todas_as_saidas(monkeypatch)

    tempos = []
    for _ in range(10):
        _t0 = _t.perf_counter()
        r = cliente.get("/health")
        tempos.append((_t.perf_counter() - _t0) * 1000.0)
        assert r.status_code == 200 and r.json() == {"ok": True}, r.text
    assert pisadas == [], "a sonda pagou por %s" % ", ".join(pisadas)

    melhor = min(tempos)
    # 🪤 Teto FROUXO de propósito: máquina de bancada tem ruído, e o guarda não
    # pode ficar vermelho por isso. Qualquer coisa que consulte banco, leia
    # /proc ou durma passa MUITO disso — é esse o defeito que ele pega.
    assert melhor < 50.0, (
        "a sonda mais rápida de 10 levou %.1f ms — ela responde a cada 30 s e "
        "decide se o Render mata a instância; alguém pôs trabalho dentro dela"
        % melhor)


_OS_DOIS_GUARDAS = pytest.mark.parametrize(
    "guarda", [test_a_sonda_e_TRIVIAL, test_a_sonda_NAO_toca_em_banco_nem_rede],
    ids=["TRIVIAL", "NAO_toca"])


def _paga_o_banco():
    """O custo que a sonda não pode ter: gravar no Supabase. Best-effort, como
    o `_log_error` de verdade — a resposta segue 200 e só a mina denuncia."""
    try:
        M._supabase_insert("error_log", {"stage": "controle-da-sonda"})
    except Exception:
        pass


def _thread_de_fundo(pode_ir, terminou):
    """Imita a thread que outro teste do mesmo worker deixou rodando: um envio
    que falha e grava no error_log (urlopen, depois _supabase_insert) e que
    ainda abre uma filha que faz o mesmo. Nasce ANTES das minas."""
    import threading
    import urllib.request

    def _envio_que_falha():
        try:
            urllib.request.urlopen("https://exemplo.invalid/", timeout=1)
        except Exception:
            _paga_o_banco()

    def _corre():
        if not pode_ir.wait(10):
            return          # sem mina armada, nada de rede de verdade
        _envio_que_falha()
        filha = threading.Thread(target=_envio_que_falha, name="filha-do-fundo")
        filha.start()
        filha.join(10)
        terminou.set()

    fundo = threading.Thread(target=_corre, name="fundo-de-outro-teste",
                             daemon=True)
    fundo.start()
    return fundo


@_OS_DOIS_GUARDAS
def test_CONTROLE_thread_de_fundo_NAO_e_custo_da_sonda(monkeypatch, guarda):
    """🩸 27/09/2026 — o falso vermelho do ce156b4, reproduzido: a thread de
    fundo pisa nas minas DEPOIS de armadas e ANTES da medição (sem corrida:
    o guarda só segue quando ela terminou). O guarda tem que passar, e as
    pisadas dela têm que ter sido barradas e anotadas como alheias — senão
    este controle passaria sem a thread ter pisado em nada."""
    import threading
    pode_ir, terminou = threading.Event(), threading.Event()
    fundo = _thread_de_fundo(pode_ir, terminou)
    _minar_de_verdade = _minar_todas_as_saidas
    armadas = []

    def _minar_e_soltar_o_fundo(mp):
        pisadas = _minar_de_verdade(mp)
        armadas.append(pisadas)
        pode_ir.set()
        assert terminou.wait(10), "a thread de fundo não terminou de pisar"
        return pisadas

    monkeypatch.setattr(sys.modules[__name__], "_minar_todas_as_saidas",
                        _minar_e_soltar_o_fundo)
    try:
        guarda(monkeypatch)
    finally:
        pode_ir.set()
        fundo.join(10)
    alheias = armadas[0].alheias
    for esperada in ("urllib.request.urlopen [thread de fundo: fundo-de-outro-teste]",
                     "main._supabase_insert() [thread de fundo: fundo-de-outro-teste]",
                     "urllib.request.urlopen [thread de fundo: filha-do-fundo]",
                     "main._supabase_insert() [thread de fundo: filha-do-fundo]"):
        assert esperada in alheias, (esperada, alheias)


def _pool_que_ja_existia(monkeypatch):
    """Faz `anyio.to_thread.run_sync` entregar o trabalho a UMA thread aberta
    aqui, antes das minas — o que o anyio 4.17.0 faz com o pool do processo,
    reproduzido sem depender da versão instalada. A thread sai sozinha depois
    de 5 s sem trabalho: não fica de fundo pro teste seguinte do worker."""
    import asyncio
    import queue
    import threading

    fila = queue.Queue()

    def _operario():
        while True:
            try:
                laco, futuro, func, args = fila.get(timeout=5)
            except queue.Empty:
                return
            try:
                resultado = func(*args)
            except BaseException as e:      # devolve pro laço que pediu
                laco.call_soon_threadsafe(futuro.set_exception, e)
            else:
                laco.call_soon_threadsafe(futuro.set_result, resultado)

    threading.Thread(target=_operario, name="pool-que-ja-existia",
                     daemon=True).start()

    async def _run_sync_no_pool(func, *args, **kwargs):
        laco = asyncio.get_running_loop()
        futuro = laco.create_future()
        fila.put((laco, futuro, func, args))
        return await futuro

    monkeypatch.setattr(_pool_do_starlette(), "run_sync", _run_sync_no_pool)


def _custo_dentro_da_requisicao(monkeypatch, onde):
    """Põe `_paga_o_banco` DENTRO da requisição do /health, no app de verdade.
    Antes das minas o banco é um dublê mudo: o aquecimento não sai pra rede."""
    import threading
    from fastapi.routing import APIRoute
    from starlette.middleware import Middleware
    from starlette.middleware.base import BaseHTTPMiddleware

    monkeypatch.setattr(M, "_supabase_insert", lambda *a, **k: False)
    if onde == "rota def em pool que já existia":
        _pool_que_ja_existia(monkeypatch)
        onde = "rota def"
    if onde == "middleware":
        async def _middleware_que_paga(request, call_next):
            _paga_o_banco()
            return await call_next(request)
        monkeypatch.setattr(M.app, "user_middleware", [
            Middleware(BaseHTTPMiddleware, dispatch=_middleware_que_paga)]
            + list(M.app.user_middleware))
        monkeypatch.setattr(M.app, "middleware_stack", None)   # remonta
        return
    if onde == "rota async":
        async def liveness():
            _paga_o_banco()
            return {"ok": True}
    elif onde == "rota def":          # roda numa worker thread, não no portal
        def liveness():
            _paga_o_banco()
            return {"ok": True}
    else:                             # thread aberta pela própria rota
        async def liveness():
            t = threading.Thread(target=_paga_o_banco)
            t.start()
            t.join()
            return {"ok": True}
    outras = [r for r in M.app.router.routes
              if getattr(r, "path", None) != "/health"]
    monkeypatch.setattr(M.app.router, "routes",
                        [APIRoute("/health", liveness, methods=["GET"])] + outras)


@pytest.mark.parametrize("onde", ["middleware", "rota async", "rota def",
                                  "thread aberta pela rota",
                                  "rota def em pool que já existia"])
@_OS_DOIS_GUARDAS
def test_CONTROLE_custo_na_requisicao_CONTINUA_reprovando(monkeypatch, guarda,
                                                          onde):
    """O outro lado do conserto de 27/09: separar a thread de fundo não pode
    esconder custo da REQUISIÇÃO — nem no middleware, nem na rota rodando em
    worker thread, nem numa thread que a rota abre, nem (29/12) quando a
    worker thread é de um pool que já existia antes das minas."""
    _custo_dentro_da_requisicao(monkeypatch, onde)
    with pytest.raises(AssertionError, match=r"(pagou|saiu do processo) por "
                                             r"main\._supabase_insert\(\)"):
        guarda(monkeypatch)


def test_a_sonda_e_UMA_INSTRUCAO():
    """Poucas INSTRUÇÕES de verdade. Se crescer, alguém pôs lógica nela.

    🪤 A 1ª versão deste teste contava LINHAS de texto e reprovava por causa da
    própria docstring — comentário não é código. Contar com o parser do Python
    mede o que importa.
    """
    import ast
    arvore = ast.parse(_FONTE)
    alvo = None
    for no in ast.walk(arvore):
        if isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) \
                and no.name == "liveness":
            alvo = no
            break
    assert alvo is not None, "não achei a função da sonda"
    corpo = [n for n in alvo.body
             if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)
                     and isinstance(n.value.value, str))]   # tira a docstring
    # 🪤 Era `<= 2`, o que deixava passar um `import` antes do return — e foi
    # exatamente assim que a sabotagem escapou. Sonda de vida é UMA instrução.
    assert len(corpo) == 1, (
        "a sonda tem %d instruções — sonda de vida é UM return, mais nada"
        % len(corpo))
    assert isinstance(corpo[-1], ast.Return), "a sonda não devolve nada"


def test_o_api_health_CONTINUA_rico():
    """A sonda não substitui o diagnóstico — os dois têm papéis diferentes.
    Se alguém 'simplificar' o /api/health achando que virou redundante, a gente
    perde a leitura de memória que resolveu o caso da cliente-16 hoje."""
    i = _FONTE.find('@app.get("/api/health")')
    assert i > 0, "o /api/health sumiu"
    trecho = _FONTE[i:i + 2500]
    assert "psutil" in trecho, (
        "o /api/health perdeu a métrica de memória — foi ela que explicou o "
        "restart de 10:19")


def test_as_DUAS_rotas_sao_distintas():
    """🪤 Nome parecido, papel oposto. Se virarem a mesma coisa, ou a sonda
    fica pesada ou o diagnóstico fica pobre."""
    assert _FONTE.count('@app.get("/health")') == 1
    assert _FONTE.count('@app.get("/api/health")') == 1
    i_sonda = _FONTE.find('@app.get("/health")')
    i_diag = _FONTE.find('@app.get("/api/health")')
    assert i_sonda != i_diag


def test_a_sonda_responde_de_verdade():
    """Controle positivo: chama a função e confere a resposta."""
    import asyncio
    import main as M
    r = asyncio.get_event_loop().run_until_complete(M.liveness()) \
        if not asyncio.iscoroutinefunction(M.liveness) else \
        asyncio.new_event_loop().run_until_complete(M.liveness())
    assert isinstance(r, dict) and r.get("ok") is True, r
