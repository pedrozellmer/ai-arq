# -*- coding: utf-8 -*-
"""A GUARDA das conexões do conector (Fase 1, 06/12/2026).

🔒 O banco só vê hash. 🚨 Banco fora do ar é `Indisponivel` (503), nunca "chave
ruim" (401): o Claude apagaria uma conexão boa. A renovação é de um uso, com
janela de 60 s pra o retry de rede; fora dela, papel repetido desliga a conexão.

Contas e endereços FICTÍCIOS.
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import conector_guarda as cg  # noqa: E402

ANA, BIA = "11111111-1111-1111-1111-111111111111", "22222222-2222-2222-2222-222222222222"
CLIENTE = "https://claude.ai/oauth/claude-code-client-metadata"
RECURSO = "https://api.exemplo.test/mcp"
T0 = 1_800_000_000


class Dublê:
    """O banco, na memória, com as mesmas cinco perguntas do `BancoRest`."""

    def __init__(self):
        self.linhas, self.n, self.fora, self.trocas = [], 0, False, 0

    def _vivo(self):
        if self.fora:
            raise cg.Indisponivel("fora")

    def por_chave(self, h):
        self._vivo()
        return [dict(l) for l in self.linhas if h in (l.get("chave_hash"), l.get("chave_anterior_hash"))]

    def por_renovacao(self, h):
        self._vivo()
        return [dict(l) for l in self.linhas if h in (l.get("renovacao_hash"), l.get("renovacao_anterior_hash"))]

    def da_conta(self, user_id):
        self._vivo()
        return [dict(l) for l in self.linhas if l["user_id"] == user_id]

    def inserir(self, linha):
        self._vivo()
        self.n += 1
        nova = dict({"id": "c%d" % self.n, "criado_em": "2027-01-15T12:00:00+00:00", "revogado": None,
                     "ultimo_uso": None, "chave_anterior_hash": None, "chave_anterior_vence": None,
                     "renovacao_anterior_hash": None, "renovacao_trocada": None}, **linha)
        self.linhas.append(nova)
        return [dict(nova)]

    def trocar(self, id_, se, campos):
        self._vivo()
        self.trocas += 1
        feitas = []
        for l in self.linhas:
            if l["id"] == id_ and all(l.get(k) == v for k, v in se.items()):
                l.update(campos)
                feitas.append(dict(l))
        return feitas


@pytest.fixture(autouse=True)
def _sem_repeticao_de_outro_teste():
    cg._REPETICOES.clear()
    yield
    cg._REPETICOES.clear()


@pytest.fixture
def banco():
    return Dublê()


def _emitir(banco, quem=ANA, agora=T0):
    return cg.emitir(banco, quem, CLIENTE, "Claude", RECURSO, agora)


# ── emitir ───────────────────────────────────────────────────────────────────

def test_o_banco_so_guarda_hash(banco):
    par = _emitir(banco)
    guardado = repr(banco.linhas)
    assert par["access_token"] not in guardado and par["refresh_token"] not in guardado
    assert banco.linhas[0]["chave_hash"] == cg._h(par["access_token"])
    assert banco.linhas[0]["renovacao_hash"] == cg._h(par["refresh_token"])
    assert len(par["access_token"]) == 43 and par["access_token"] != par["refresh_token"]


def test_o_par_tem_a_forma_do_oauth_e_o_id_da_concessao(banco):
    par = _emitir(banco)
    assert par["token_type"] == "Bearer" and par["expires_in"] == 3600 and par["scope"] == "ler"
    assert par["_concessao"] == "c1"
    assert banco.linhas[0]["chave_vence"] == T0 + 3600
    assert banco.linhas[0]["renovacao_vence"] == T0 + 30 * 86400


def test_conta_cheia_recusa_a_nova_e_nao_despeja_a_velha(banco, monkeypatch):
    monkeypatch.setattr(cg, "TETO_POR_CONTA", 2)
    _emitir(banco), _emitir(banco)
    with pytest.raises(cg.Cheio):
        _emitir(banco)
    assert len(banco.linhas) == 2
    _emitir(banco, BIA)                                    # o teto é por conta


def test_conexao_desligada_ou_vencida_nao_ocupa_vaga(banco, monkeypatch):
    monkeypatch.setattr(cg, "TETO_POR_CONTA", 2)
    a = _emitir(banco)
    _emitir(banco)
    assert cg.desconectar(banco, ANA, a["_concessao"], T0 + 5)
    _emitir(banco, agora=T0 + 10)
    with pytest.raises(cg.Cheio):
        _emitir(banco, agora=T0 + 20)
    _emitir(banco, agora=T0 + 31 * 86400)                  # as outras venceram


# ── validar ──────────────────────────────────────────────────────────────────

def test_a_chave_boa_diz_de_quem_e(banco):
    par = _emitir(banco)
    estado, d = cg.validar(banco, par["access_token"], RECURSO, T0 + 10)
    assert estado == "ok" and d == {"concessao": "c1", "user_id": ANA, "client_id": CLIENTE, "geracao": 1}


def test_CONTROLE_chave_inventada_e_a_renovacao_nao_abrem(banco):
    par = _emitir(banco)
    assert cg.validar(banco, "x" * 43, RECURSO, T0 + 10) == ("invalida", None)
    assert cg.validar(banco, par["refresh_token"], RECURSO, T0 + 10) == ("invalida", None)
    assert cg.validar(banco, cg._h(par["access_token"]), RECURSO, T0 + 10) == ("invalida", None)   # o hash não é chave


def test_a_chave_vence_em_uma_hora(banco):
    par = _emitir(banco)
    assert cg.validar(banco, par["access_token"], RECURSO, T0 + 3600)[0] == "ok"
    assert cg.validar(banco, par["access_token"], RECURSO, T0 + 3601) == ("vencida", None)


def test_a_chave_e_presa_ao_endereco_que_a_pediu(banco):
    par = _emitir(banco)
    assert cg.validar(banco, par["access_token"], "https://outro.exemplo.test/mcp", T0 + 10) == ("outro-recurso", None)


def test_banco_fora_do_ar_nao_e_chave_ruim(banco):
    par = _emitir(banco)
    banco.fora = True
    with pytest.raises(cg.Indisponivel):
        cg.validar(banco, par["access_token"], RECURSO, T0 + 10)
    with pytest.raises(cg.Indisponivel):
        cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 10)
    with pytest.raises(cg.Indisponivel):
        _emitir(banco)
    with pytest.raises(cg.Indisponivel):
        cg.listar(banco, ANA, T0)


def test_o_ultimo_uso_e_gravado_no_maximo_a_cada_dez_minutos(banco):
    par = _emitir(banco)
    for seg in (10, 20, 300, 599):
        cg.validar(banco, par["access_token"], RECURSO, T0 + seg)
    assert banco.trocas == 1 and banco.linhas[0]["ultimo_uso"] == T0 + 10
    cg.validar(banco, par["access_token"], RECURSO, T0 + 10 + 600)
    assert banco.trocas == 2 and banco.linhas[0]["ultimo_uso"] == T0 + 610


def test_falha_ao_gravar_o_ultimo_uso_nao_derruba_a_chamada(banco, monkeypatch):
    par = _emitir(banco)

    def _quebra(*_a, **_k):
        raise cg.Indisponivel("fora")
    monkeypatch.setattr(banco, "trocar", _quebra)
    assert cg.validar(banco, par["access_token"], RECURSO, T0 + 10)[0] == "ok"


# ── renovar ──────────────────────────────────────────────────────────────────

def test_a_renovacao_da_um_par_novo_e_anda_a_geracao(banco):
    par = _emitir(banco)
    novo = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 1800)
    assert novo["_log"] == {"geracao": 2, "repetida": False}
    assert novo["access_token"] != par["access_token"] and novo["refresh_token"] != par["refresh_token"]
    assert cg.validar(banco, novo["access_token"], RECURSO, T0 + 1801)[1]["geracao"] == 2
    assert banco.linhas[0]["renovacao_vence"] == T0 + 1800 + 30 * 86400      # os 30 dias andam
    assert novo["refresh_token"] not in repr(banco.linhas) and novo["access_token"] not in repr(banco.linhas)


def test_a_chave_anterior_vale_ate_vencer_sozinha(banco):
    """A chamada que estava no ar quando a renovação chegou não leva 401."""
    par = _emitir(banco)
    cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 1800)
    assert cg.validar(banco, par["access_token"], RECURSO, T0 + 3600)[0] == "ok"
    assert cg.validar(banco, par["access_token"], RECURSO, T0 + 3601) == ("vencida", None)


def test_a_mesma_renovacao_repetida_na_janela_devolve_o_mesmo_par(banco):
    par = _emitir(banco)
    um = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 100)
    dois = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 160)
    assert dois["_log"] == {"geracao": 2, "repetida": True}
    assert (dois["access_token"], dois["refresh_token"]) == (um["access_token"], um["refresh_token"])
    assert not banco.linhas[0]["revogado"]


def test_renovacao_reaproveitada_fora_da_janela_desliga_a_conexao(banco):
    par = _emitir(banco)
    novo = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 100)
    r = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 161)
    assert r == ("invalid_grant", "renovação reaproveitada — conexão revogada")
    assert banco.linhas[0]["revogado"] == T0 + 161 and banco.linhas[0]["motivo_revogacao"] == "renovacao-reaproveitada"
    assert cg.validar(banco, novo["access_token"], RECURSO, T0 + 162) == ("revogada", None)
    assert cg.renovar(banco, novo["refresh_token"], CLIENTE, RECURSO, T0 + 163) == ("invalid_grant", "conexão revogada")


def test_repetida_na_janela_depois_de_um_reinicio_nega_sem_desligar(banco):
    """O par em claro só vive na memória: sem ele não dá pra repetir a resposta,
    e não dá pra distinguir retry de cópia — nega, e a conexão segue."""
    par = _emitir(banco)
    novo = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 100)
    cg._REPETICOES.clear()                                 # o processo reiniciou
    r = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 130)
    assert r == ("invalid_grant", "renovação já trocada — tente de novo")
    assert not banco.linhas[0]["revogado"]
    assert cg.validar(banco, novo["access_token"], RECURSO, T0 + 131)[0] == "ok"


def test_renovacao_vence_em_trinta_dias_sem_uso(banco):
    par = _emitir(banco)
    r = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 30 * 86400 + 1)
    assert r == ("invalid_grant", "renovação inválida ou vencida")


def test_renovacao_recusas(banco):
    par = _emitir(banco)
    ruim = ("invalid_grant", "renovação inválida ou vencida")
    assert cg.renovar(banco, "x" * 43, CLIENTE, RECURSO, T0 + 10) == ruim
    assert cg.renovar(banco, par["access_token"], CLIENTE, RECURSO, T0 + 10) == ruim      # chave não renova
    assert cg.renovar(banco, par["refresh_token"], "https://outro.exemplo.test/c", RECURSO, T0 + 10)[1] == "client_id diferente"
    assert cg.renovar(banco, par["refresh_token"], CLIENTE, "https://outro.exemplo.test/mcp", T0 + 10)[1] == "renovação de outro endereço"
    assert banco.linhas[0]["geracao"] == 1 and not banco.linhas[0]["revogado"]
    assert cg.renovar(banco, par["refresh_token"], "", RECURSO, T0 + 10)["_log"]["geracao"] == 2   # client_id é opcional


def test_a_troca_e_condicional_quem_perde_a_corrida_nao_ganha_par(banco, monkeypatch):
    par = _emitir(banco)
    de_verdade = banco.trocar

    def _alguem_trocou_antes(id_, se, campos):
        banco.linhas[0]["renovacao_hash"] = "outro"
        return de_verdade(id_, se, campos)
    monkeypatch.setattr(banco, "trocar", _alguem_trocou_antes)
    r = cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 10)
    assert r == ("invalid_grant", "renovação já trocada — tente de novo")
    assert banco.linhas[0]["geracao"] == 1


# ── Minha Conta ──────────────────────────────────────────────────────────────

def test_a_lista_so_tem_as_vivas_da_conta_e_nenhum_hash(banco):
    a = _emitir(banco)
    _emitir(banco, BIA)
    b = _emitir(banco, agora=T0 + 50)
    cg.desconectar(banco, ANA, a["_concessao"], T0 + 60)
    lista = cg.listar(banco, ANA, T0 + 70)
    assert [c["id"] for c in lista] == [b["_concessao"]]
    assert set(lista[0]) == {"id", "cliente", "criada_em", "ultimo_uso"} and lista[0]["cliente"] == "Claude"
    assert cg.listar(banco, ANA, T0 + 50 + 30 * 86400 + 1) == []


def test_desconectar_mata_a_chave_e_a_renovacao(banco):
    par = _emitir(banco)
    assert cg.desconectar(banco, ANA, par["_concessao"], T0 + 5) is True
    assert cg.validar(banco, par["access_token"], RECURSO, T0 + 6) == ("revogada", None)
    assert cg.renovar(banco, par["refresh_token"], CLIENTE, RECURSO, T0 + 6) == ("invalid_grant", "conexão revogada")
    assert banco.linhas[0]["motivo_revogacao"] == "dono"
    assert cg.desconectar(banco, ANA, par["_concessao"], T0 + 7) is False       # já estava


def test_CONTROLE_ninguem_desliga_a_conexao_de_outra_conta(banco):
    par = _emitir(banco)
    assert cg.desconectar(banco, BIA, par["_concessao"], T0 + 5) is False
    assert cg.desconectar(banco, ANA, "c999", T0 + 5) is False
    assert cg.validar(banco, par["access_token"], RECURSO, T0 + 6)[0] == "ok"


def test_revogar_pelo_servidor_guarda_o_motivo(banco):
    par = _emitir(banco)
    assert cg.revogar(banco, par["_concessao"], "codigo-reusado", T0 + 3) is True
    assert banco.linhas[0]["motivo_revogacao"] == "codigo-reusado"
    assert cg.validar(banco, par["access_token"], RECURSO, T0 + 4) == ("revogada", None)


# ── o banco de verdade (sem rede) ────────────────────────────────────────────

class _Resposta:
    def __init__(self, corpo):
        self._c = corpo

    def read(self):
        return self._c

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


def _rest(monkeypatch, corpo=b"[]", erro=None):
    pedidos = []

    def _abre(req, timeout=None):
        pedidos.append((req.get_method(), req.full_url, req.data, dict(req.header_items())))
        if erro:
            raise erro
        return _Resposta(corpo)
    monkeypatch.setattr(cg.urllib.request, "urlopen", _abre)
    return cg.BancoRest("https://banco.exemplo.test/", "chave-publica", "chave-de-servico"), pedidos


def test_o_rest_pergunta_pela_tabela_com_a_chave_de_servico(monkeypatch):
    b, pedidos = _rest(monkeypatch)
    b.por_chave("abc")
    b.por_renovacao("def")
    b.da_conta(ANA)
    metodo, url, _dado, cab = pedidos[0]
    assert metodo == "GET" and url == ("https://banco.exemplo.test/rest/v1/conector_concessoes"
                                       "?or=(chave_hash.eq.abc,chave_anterior_hash.eq.abc)&limit=2")
    assert cab["Authorization"] == "Bearer chave-de-servico" and cab["Apikey"] == "chave-publica"
    assert "renovacao_hash.eq.def,renovacao_anterior_hash.eq.def" in pedidos[1][1]
    assert "user_id=eq." + ANA in pedidos[2][1]


def test_a_troca_do_rest_leva_as_condicoes_no_filtro(monkeypatch):
    b, pedidos = _rest(monkeypatch, b'[{"id": "c1"}]')
    assert b.trocar("c1", {"renovacao_hash": "abc", "revogado": None}, {"geracao": 2}) == [{"id": "c1"}]
    metodo, url, dado, cab = pedidos[0]
    assert metodo == "PATCH" and url.endswith("?id=eq.c1&renovacao_hash=eq.abc&revogado=is.null")
    assert dado == b'{"geracao": 2}' and cab["Prefer"] == "return=representation"


def test_o_valor_do_filtro_vai_escapado(monkeypatch):
    b, pedidos = _rest(monkeypatch)
    b.trocar("c1&revogado=is.null", {"user_id": "a,b)&x=1"}, {})
    assert pedidos[0][1].endswith("?id=eq.c1%26revogado%3Dis.null&user_id=eq.a%2Cb%29%26x%3D1")


@pytest.mark.parametrize("erro", [TimeoutError("lento"), OSError("rede"), ValueError("torto")])
def test_qualquer_falha_do_rest_e_indisponivel(monkeypatch, erro):
    b, _p = _rest(monkeypatch, erro=erro)
    with pytest.raises(cg.Indisponivel):
        b.por_chave("abc")


def test_resposta_que_nao_e_lista_e_indisponivel(monkeypatch):
    for corpo in (b'{"message": "erro"}', b"nao e json", b"null"):
        b, _p = _rest(monkeypatch, corpo)
        with pytest.raises(cg.Indisponivel):
            b.por_renovacao("abc")


def test_a_guarda_nao_importa_o_servidor():
    fonte = open(cg.__file__, encoding="utf-8").read()
    for proibido in ("import main", "from main", "SUPABASE_", "os.environ"):
        assert proibido not in fonte, proibido
