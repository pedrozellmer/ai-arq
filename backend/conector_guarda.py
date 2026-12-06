# -*- coding: utf-8 -*-
"""A GUARDA das conexões do conector (Fase 1): quem permitiu, pra qual cliente,
com que chave — no banco, só em HASH.

Uma linha por "Permitir" (a CONCESSÃO) na tabela `conector_concessoes`:
  · a chave de acesso atual (vale 1 h) e a anterior (até vencer sozinha: a
    chamada que estava no ar quando a renovação chegou não leva 401);
  · a renovação atual (30 dias, anda a cada troca) e a anterior (só pra
    reconhecer a repetição);
  · quando foi usada por último e se foi desligada (pelo dono, na Minha Conta,
    ou por nós, quando um papel já trocado reaparece).

🔒 O banco nunca vê chave nem renovação: só o sha256 delas. Quem copiar a
tabela não conecta em nada. A tabela tem RLS ligado e NENHUMA política: só o
servidor (service role) lê e escreve.

🚨 "Não consegui perguntar ao banco" NÃO é "a chave é ruim" (lição de
23/08/2026): toda falha de banco sobe como `Indisponivel`, e quem chama
responde 503 (tente de novo), nunca 401 (o Claude apagaria a conexão boa).

O módulo não importa o servidor: recebe o banco pronto (`BancoRest` em
produção, um dublê nos testes).
"""
from __future__ import annotations

import hashlib
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

TABELA = "conector_concessoes"
VIDA_CHAVE = 3600                 # 1 h
VIDA_RENOVACAO = 30 * 86400       # 30 dias, contados da última troca
JANELA_REPETICAO = 60             # a mesma renovação repetida em 60 s devolve o mesmo par
TETO_POR_CONTA = 20               # conexões vivas por conta; cheio RECUSA a nova
TOCAR_A_CADA = 600                # "usada por último": uma gravação a cada 10 min, no máximo
TETO_REPETICOES = 5000
ESCOPO = "ler"


class Indisponivel(Exception):
    """O banco não respondeu (ou respondeu torto). Vira 503, nunca 401."""


class Cheio(Exception):
    """A conta já tem o teto de conexões vivas."""


def _h(segredo: str) -> str:
    return hashlib.sha256(segredo.encode("utf-8")).hexdigest()


def _agora() -> int:
    return int(time.time())


# ═════════════════════════════ o banco de verdade ═════════════════════════════

class BancoRest:
    """As cinco perguntas que a guarda faz, pelo REST do Supabase com a chave de
    serviço. Qualquer falha → `Indisponivel`."""

    def __init__(self, url: str, apikey: str, chave_servico: str, espera: float = 10.0):
        self._base = url.rstrip("/") + "/rest/v1/" + TABELA
        self._apikey = apikey
        self._servico = chave_servico
        self._espera = espera

    def _pedir(self, metodo: str, consulta: str = "", corpo=None) -> list:
        try:
            req = urllib.request.Request(
                self._base + (("?" + consulta) if consulta else ""),
                data=(json.dumps(corpo).encode("utf-8") if corpo is not None else None),
                method=metodo)
            req.add_header("apikey", self._apikey)
            req.add_header("Authorization", "Bearer " + self._servico)
            req.add_header("Content-Type", "application/json")
            req.add_header("Prefer", "return=representation")
            with urllib.request.urlopen(req, timeout=self._espera) as resp:
                dados = json.loads(resp.read().decode("utf-8") or "[]")
        except Exception as e:                       # rede, 4xx/5xx, JSON torto
            raise Indisponivel(type(e).__name__) from None
        if not isinstance(dados, list):
            raise Indisponivel("resposta sem lista")
        return dados

    @staticmethod
    def _eq(valor) -> str:
        return "is.null" if valor is None else "eq." + urllib.parse.quote(str(valor), safe="")

    def por_chave(self, h: str) -> list:
        return self._pedir("GET", "or=(chave_hash.eq.%s,chave_anterior_hash.eq.%s)&limit=2" % (h, h))

    def por_renovacao(self, h: str) -> list:
        return self._pedir("GET", "or=(renovacao_hash.eq.%s,renovacao_anterior_hash.eq.%s)&limit=2" % (h, h))

    def da_conta(self, user_id: str) -> list:
        return self._pedir("GET", "user_id=%s&order=criado_em.desc&limit=200" % self._eq(user_id))

    def inserir(self, linha: dict) -> list:
        return self._pedir("POST", "", linha)

    def trocar(self, id_: str, se: dict, campos: dict) -> list:
        """UPDATE … WHERE id = … AND cada `se` — num passo só (é a trava da troca)."""
        filtros = ["id=" + self._eq(id_)] + ["%s=%s" % (k, self._eq(v)) for k, v in sorted(se.items())]
        return self._pedir("PATCH", "&".join(filtros), campos)


# ═════════════════════════════════ a guarda ═══════════════════════════════════

_TRAVA = threading.Lock()         # um processo só (`--workers 1`): a troca é serial
_REPETICOES: dict = {}            # sha256(renovação trocada) -> (até quando, par em claro)


def _par(chave: str, renov: str) -> dict:
    return {"access_token": chave, "token_type": "Bearer", "expires_in": VIDA_CHAVE,
            "refresh_token": renov, "scope": ESCOPO}


def _viva(c: dict, agora: int) -> bool:
    return not c.get("revogado") and int(c.get("renovacao_vence") or 0) >= agora


def emitir(banco, user_id: str, client_id: str, cliente_nome: str, recurso: str, agora: int = None) -> dict:
    """A 1ª chave de uma concessão nova (o código de autorização acabou de ser
    trocado). Devolve o par em claro e o id (`_concessao`)."""
    agora = _agora() if agora is None else agora
    if sum(1 for c in banco.da_conta(user_id) if _viva(c, agora)) >= TETO_POR_CONTA:
        raise Cheio()
    chave, renov = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    feitas = banco.inserir({
        "user_id": user_id, "client_id": client_id[:512], "cliente_nome": (cliente_nome or "")[:80],
        "recurso": recurso, "escopo": ESCOPO, "geracao": 1,
        "chave_hash": _h(chave), "chave_vence": agora + VIDA_CHAVE,
        "renovacao_hash": _h(renov), "renovacao_vence": agora + VIDA_RENOVACAO,
    })
    if len(feitas) != 1 or not feitas[0].get("id"):
        raise Indisponivel("a gravação não devolveu a linha")
    par = _par(chave, renov)
    par["_concessao"] = feitas[0]["id"]
    return par


def validar(banco, chave: str, recurso: str, agora: int = None):
    """(estado, dados): estado ∈ invalida | revogada | vencida | outro-recurso | ok.
    `Indisponivel` quando o banco não respondeu."""
    agora = _agora() if agora is None else agora
    h = _h(chave)
    linhas = banco.por_chave(h)
    if not linhas:
        return "invalida", None
    c = linhas[0]
    if c.get("revogado"):
        return "revogada", None
    vence = c.get("chave_vence") if c.get("chave_hash") == h else c.get("chave_anterior_vence")
    if int(vence or 0) < agora:
        return "vencida", None
    if c.get("recurso") != recurso:
        return "outro-recurso", None       # a chave é presa ao endereço que a pediu
    if int(c.get("ultimo_uso") or 0) + TOCAR_A_CADA <= agora:
        try:                               # bônus: nunca derruba a chamada
            banco.trocar(c["id"], {}, {"ultimo_uso": agora})
        except Exception:
            pass
    return "ok", {"concessao": c["id"], "user_id": c["user_id"], "client_id": c.get("client_id", ""),
                  "geracao": c.get("geracao", 0)}


def _revogar(banco, id_: str, motivo: str, agora: int) -> bool:
    return bool(banco.trocar(id_, {"revogado": None}, {"revogado": agora, "motivo_revogacao": motivo}))


def revogar(banco, id_: str, motivo: str, agora: int = None) -> bool:
    """Desliga a concessão inteira (ex.: o código de autorização reapareceu)."""
    return _revogar(banco, id_, motivo, _agora() if agora is None else agora)


def renovar(banco, renov: str, client_id: str, recurso: str, agora: int = None):
    """Troca a renovação por um par novo. Devolve o par (com `_log`) ou
    (erro OAuth, descrição). A renovação é de UM uso:
      · repetida em até 60 s (retry de rede) → o mesmo par, se este processo
        ainda o tem; se não tem (reinício), nega SEM desligar;
      · repetida depois disso → alguém tem uma cópia: a conexão morre."""
    agora = _agora() if agora is None else agora
    h = _h(renov)
    with _TRAVA:
        for k in [k for k, v in _REPETICOES.items() if v[0] < agora]:
            del _REPETICOES[k]
        linhas = banco.por_renovacao(h)
        if not linhas:
            return ("invalid_grant", "renovação inválida ou vencida")
        c = linhas[0]
        if c.get("revogado"):
            return ("invalid_grant", "conexão revogada")
        if c.get("recurso") != recurso:
            return ("invalid_grant", "renovação de outro endereço")
        if client_id and client_id != c.get("client_id"):
            return ("invalid_grant", "client_id diferente")
        if c.get("renovacao_hash") != h:
            rep = _REPETICOES.get(h)
            if rep:
                return dict(rep[1], _log={"geracao": c.get("geracao", 0), "repetida": True})
            if int(c.get("renovacao_trocada") or 0) + JANELA_REPETICAO >= agora:
                return ("invalid_grant", "renovação já trocada — tente de novo")
            _revogar(banco, c["id"], "renovacao-reaproveitada", agora)
            return ("invalid_grant", "renovação reaproveitada — conexão revogada")
        if int(c.get("renovacao_vence") or 0) < agora:
            return ("invalid_grant", "renovação inválida ou vencida")
        chave, nova = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        geracao = int(c.get("geracao") or 0) + 1
        trocadas = banco.trocar(c["id"], {"renovacao_hash": h, "revogado": None}, {
            "geracao": geracao,
            "chave_anterior_hash": c.get("chave_hash"), "chave_anterior_vence": c.get("chave_vence"),
            "chave_hash": _h(chave), "chave_vence": agora + VIDA_CHAVE,
            "renovacao_anterior_hash": h, "renovacao_trocada": agora,
            "renovacao_hash": _h(nova), "renovacao_vence": agora + VIDA_RENOVACAO,
        })
        if not trocadas:                   # mudou entre a leitura e a troca
            return ("invalid_grant", "renovação já trocada — tente de novo")
        par = _par(chave, nova)
        if len(_REPETICOES) < TETO_REPETICOES:
            _REPETICOES[h] = (agora + JANELA_REPETICAO, dict(par))
        par["_log"] = {"geracao": geracao, "repetida": False}
        return par


def listar(banco, user_id: str, agora: int = None) -> list:
    """As conexões vivas da conta, pra Minha Conta. Sem hash nenhum."""
    agora = _agora() if agora is None else agora
    return [{"id": c["id"], "cliente": c.get("cliente_nome") or "Claude",
             "criada_em": c.get("criado_em"), "ultimo_uso": c.get("ultimo_uso")}
            for c in banco.da_conta(user_id) if _viva(c, agora)]


def desconectar(banco, user_id: str, id_: str, agora: int = None) -> bool:
    """O dono desliga uma conexão dele. A conta é conferida NA troca: o id de
    outra conta não desliga nada (e a resposta é a mesma de "não existe")."""
    agora = _agora() if agora is None else agora
    return bool(banco.trocar(id_, {"user_id": user_id, "revogado": None},
                             {"revogado": agora, "motivo_revogacao": "dono"}))
