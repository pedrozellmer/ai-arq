#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Vigia o CI de um commit e diz, sem rodeio, se passou.

Pedro, 29/08/2026: *"Vc tem que ficar de olhos nesses erros, pra eu nao
precisar ficar te mandando"*. O CI vermelho e MEU de achar.

Por que virou script: em 31/08 eu vigiei com um laco de shell improvisado. Ele
saiu na PRIMEIRA volta, sem resultado nenhum, e **terminou com codigo 0** — do
lado de fora isso e indistinguivel de "passou". Guarda que falha calado e o
defeito que a casa inteira persegue; nao da pra ter um no vigia.

Armadilhas ja pagas, todas cobertas aqui:
  - `gh` NAO existe nesta maquina (nem no bash nem no PowerShell). Usa a API
    do GitHub: sem chave enquanto o repositorio for aberto; fechado, manda a
    chave de LEITURA que estiver em AIARQ_GH_TOKEN (07/12/2026).
  - Recusa do GitHub (401/404) nao melhora esperando: sai na hora com saida 2
    e diz o que falta, em vez de tentar por 15 minutos.
  - `?branch=main` devolve ordem que NAO e a do push: em 31/08 trouxe um commit
    antigo no topo e eu quase li como se fosse o meu. Consulta sempre por
    `head_sha` do commit exato.
  - Run que ainda nao registrou devolve lista VAZIA — isso e "nao sei", nunca
    "passou". Sem veredito ate o fim = saida 2.

Uso:
    python scripts/vigia_ci.py              # HEAD local
    python scripts/vigia_ci.py <sha>
Saida: 0 tudo verde | 1 algum vermelho | 2 nao consegui saber (trate como 1).
"""
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = "pedrozellmer/ai-arq"
ESPERADOS = {"Bancada (pytest)", "Deploy site to GitHub Pages"}
LIMITE_S = int(os.environ.get("AIARQ_VIGIA_LIMITE_S", "900"))   # 15 min
                        # (env so pra testar o caminho "nao sei" sem esperar)
INTERVALO_S = 20

for _s in (sys.stdout, sys.stderr):
    try:
        _s.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


CHAVE_ENV = "AIARQ_GH_TOKEN"


def _chave_do_registro():
    """A variável do usuário no Windows, lida direto: `setx` só vale pra programa
    aberto DEPOIS dele, e o vigia roda de dentro de um app que já estava aberto."""
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as k:
            return str(winreg.QueryValueEx(k, CHAVE_ENV)[0] or "")
    except Exception:
        return ""


def _chave():
    """A chave de LEITURA do GitHub, se o dono do repositório criou uma. Só é
    preciso com o repositório fechado. 🔒 Nunca é impressa nem gravada."""
    return (os.environ.get(CHAVE_ENV) or _chave_do_registro()).strip()


def _cabecalhos(base):
    h = dict(base)
    chave = _chave()
    if chave:
        h["Authorization"] = "Bearer " + chave
    return h


def _sem_acesso(codigo):
    """O recado de quando o GitHub recusa — sem a chave no texto."""
    if codigo == 401:
        return (f"chave recusada pelo GitHub (HTTP 401): a {CHAVE_ENV} venceu ou foi "
                f"apagada. O dono do repositório cria outra.")
    if _chave():
        return (f"o GitHub respondeu 404 mesmo com a chave: a {CHAVE_ENV} não tem "
                f"leitura de Actions neste repositório.")
    return (f"o GitHub respondeu 404 e não há chave: com o repositório fechado, o "
            f"vigia precisa da {CHAVE_ENV} (chave só de leitura) no PC.")


def _runs(sha):
    url = f"https://api.github.com/repos/{REPO}/actions/runs?head_sha={sha}"
    req = urllib.request.Request(url, headers=_cabecalhos({
        "User-Agent": "aiarq-vigia-ci", "Accept": "application/vnd.github+json"}))
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8")).get("workflow_runs", [])


def main():
    sha = sys.argv[1] if len(sys.argv) > 1 else None
    if not sha:
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    sha = subprocess.check_output(["git", "rev-parse", sha], text=True).strip()
    print(f"vigiando {sha[:7]} …")

    fim = time.monotonic() + LIMITE_S
    ultimo = {}
    while time.monotonic() < fim:
        try:
            rs = _runs(sha)
        except urllib.error.HTTPError as e:
            if e.code in (401, 404):
                print(f"\n🚦 NAO SEI se o CI passou em {sha[:7]}: {_sem_acesso(e.code)}")
                return 2
            print(f"  (API falhou: HTTP {e.code}; tento de novo)")
            time.sleep(INTERVALO_S)
            continue
        except Exception as e:
            print(f"  (API falhou: {e}; tento de novo)")
            time.sleep(INTERVALO_S)
            continue
        # ultimo run de cada workflow (a API devolve o mais novo primeiro)
        ultimo = {}
        for r in rs:
            ultimo.setdefault(r["name"], r)
        pendente = [n for n, r in ultimo.items() if r["status"] != "completed"]
        faltando = ESPERADOS - set(ultimo)
        if not pendente and not faltando:
            break
        time.sleep(INTERVALO_S)

    if not ultimo:
        print(f"\n🚦 NAO SEI se o CI passou em {sha[:7]}: nenhum run registrado "
              f"em {LIMITE_S//60} min. Isso NAO e 'passou'.")
        return 2
    faltando = ESPERADOS - set(ultimo)
    ruins, abertos = [], []
    for nome, r in sorted(ultimo.items()):
        st, cc = r["status"], r.get("conclusion")
        marca = "✓" if cc == "success" else ("…" if st != "completed" else "✗")
        print(f"  {marca} {nome}: {cc or st}")
        if st != "completed":
            abertos.append(nome)
        elif cc != "success":
            ruins.append(nome)
    if faltando:
        print(f"\n🚦 workflow esperado que nem apareceu: {', '.join(sorted(faltando))}")
    if ruins:
        print(f"\n🚨 CI VERMELHO em {sha[:7]}: {', '.join(ruins)}")
        print(f"   https://github.com/{REPO}/actions")
        return 1
    if abertos or faltando:
        print(f"\n🚦 sem veredito ({', '.join(abertos + sorted(faltando))}). Trate como vermelho.")
        return 2
    print(f"\n✓ CI verde em {sha[:7]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
