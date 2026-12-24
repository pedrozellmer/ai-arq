# -*- coding: utf-8 -*-
"""A publicação do site tenta uma segunda vez sozinha.

🩸 23/12/2026 — o passo "Deploy to GitHub Pages" falha de vez em quando logo
depois de o pacote do site subir ("No artifacts named github-pages were found
for this workflow run … re-run the deployment at a later time"). É do lado do
GitHub, o pacote existe, e refazer a rodada resolve — mas alguém tinha de
clicar. Pelo menos 5 vezes desde 07/12.

O que este guarda segura (lendo o .yml, sem rodar nada):
- a 1ª tentativa não derruba a rodada (continue-on-error);
- a 2ª só roda se a 1ª falhou de verdade (`outcome`, não `conclusion`), depois
  de uma espera, com a MESMA action na MESMA versão e o MESMO pacote;
- a 2ª NÃO tem continue-on-error: se ela também falhar, a rodada fica vermelha
  (senão o site ficaria velho com a rodada verde);
- o aviso ao IndexNow continua depois das duas.
"""
import io
import os
import re

import pytest

_RAIZ = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_YML = os.path.join(_RAIZ, ".github", "workflows", "deploy-pages.yml")

PRIMEIRA = "Deploy to GitHub Pages"
ESPERA = "Esperar antes da segunda tentativa"
SEGUNDA = "Deploy to GitHub Pages (segunda tentativa)"
SO_SE_FALHOU = "if: steps.deployment.outcome == 'failure'"
ESPERA_MINIMA_S = 30


def _ler():
    return io.open(_YML, encoding="utf-8").read().replace("\r\n", "\n")


def _sem_comentarios(yml):
    return "\n".join(l for l in yml.splitlines() if not l.lstrip().startswith("#"))


def _passos(yml):
    """(nome, bloco de texto) de cada passo do job, na ordem."""
    partes = re.split(r"\n      - name: ", _sem_comentarios(yml))
    return [(p.split("\n", 1)[0].strip(), p) for p in partes[1:]]


def _action(bloco):
    m = re.search(r"^\s+uses:\s*(\S+)\s*$", bloco, re.M)
    return m.group(1) if m else ""


def defeitos(yml):
    """Lista do que está errado na segunda tentativa; [] = tudo certo."""
    out = []
    passos = _passos(yml)
    nomes = [n for n, _ in passos]
    for nome in (PRIMEIRA, ESPERA, SEGUNDA):
        if nomes.count(nome) != 1:
            out.append("passo %r aparece %d vez(es), tinha de ser 1" % (nome, nomes.count(nome)))
    if out:
        return out
    blocos = dict(passos)
    i1, ie, i2 = nomes.index(PRIMEIRA), nomes.index(ESPERA), nomes.index(SEGUNDA)
    if not (i1 < ie < i2):
        out.append("a ordem tem de ser 1ª tentativa, espera, 2ª tentativa")
    if (i1 + 1, ie + 1) != (ie, i2):
        out.append("tem passo no meio das tentativas")
    b1, be, b2 = blocos[PRIMEIRA], blocos[ESPERA], blocos[SEGUNDA]
    # 1ª tentativa
    if not re.search(r"^\s+id:\s*deployment\s*$", b1, re.M):
        out.append("a 1ª tentativa perdeu o id 'deployment'")
    if not re.search(r"^\s+continue-on-error:\s*true\s*$", b1, re.M):
        out.append("a 1ª tentativa derruba a rodada (falta continue-on-error: true)")
    if not _action(b1).startswith("actions/deploy-pages@"):
        out.append("a 1ª tentativa não usa actions/deploy-pages")
    if re.search(r"^\s+if:", b1, re.M):
        out.append("a 1ª tentativa ganhou uma condição")
    # espera
    if SO_SE_FALHOU not in be:
        out.append("a espera não está presa à falha da 1ª tentativa (outcome)")
    m = re.search(r"^\s+sleep\s+(\d+)\s*$", be, re.M)
    if not m or int(m.group(1)) < ESPERA_MINIMA_S:
        out.append("a espera tem menos de %d s (ou sumiu)" % ESPERA_MINIMA_S)
    # 2ª tentativa
    if SO_SE_FALHOU not in b2:
        out.append("a 2ª tentativa não está presa à falha da 1ª (outcome)")
    if "continue-on-error" in b2:
        out.append("a 2ª tentativa não pode ter continue-on-error: a rodada ficaria verde com o site velho")
    if _action(b2) != _action(b1):
        out.append("a 2ª tentativa usa outra action/versão: %r × %r" % (_action(b2), _action(b1)))
    if not re.search(r"^\s+id:\s*deployment2\s*$", b2, re.M):
        out.append("a 2ª tentativa perdeu o id 'deployment2'")
    if re.search(r"^\s+with:", b2, re.M) or re.search(r"^\s+with:", b1, re.M):
        out.append("uma das tentativas ganhou parâmetros: as duas publicam o mesmo pacote, do mesmo jeito")
    # a condição olha o resultado de verdade
    if re.search(r"steps\.deployment\.conclusion", _sem_comentarios(yml)):
        out.append("condição com `conclusion`: com continue-on-error ele é sempre 'success'")
    # um pacote só, antes das duas
    envios = [i for i, (_, b) in enumerate(passos) if _action(b).startswith("actions/upload-pages-artifact@")]
    if len(envios) != 1 or envios[0] > i1:
        out.append("o pacote do site tem de subir UMA vez, antes da 1ª tentativa")
    # o endereço do ambiente vem de quem publicou
    if not re.search(r"url:\s*\$\{\{\s*steps\.deployment\.outputs\.page_url\s*\|\|\s*"
                     r"steps\.deployment2\.outputs\.page_url\s*\}\}", yml):
        out.append("o endereço do ambiente não considera a 2ª tentativa")
    # o IndexNow segue depois das duas
    aviso = [i for i, (_, b) in enumerate(passos) if "scripts/indexnow.py" in b]
    if len(aviso) != 1 or aviso[0] < i2:
        out.append("o aviso ao IndexNow tem de vir depois da 2ª tentativa")
    return out


def test_o_deploy_tenta_de_novo_sozinho():
    assert defeitos(_ler()) == []


def test_o_arquivo_segue_sendo_yaml_valido_e_com_os_passos_na_ordem():
    yaml = pytest.importorskip("yaml")
    doc = yaml.safe_load(_ler())
    passos = doc["jobs"]["deploy"]["steps"]
    nomes = [p.get("name") for p in passos]
    i = nomes.index(PRIMEIRA)
    assert nomes[i:i + 3] == [PRIMEIRA, ESPERA, SEGUNDA], nomes
    p1, pe, p2 = passos[i:i + 3]
    assert p1["continue-on-error"] is True and p1["id"] == "deployment"
    assert pe["if"] == p2["if"] == "steps.deployment.outcome == 'failure'"
    assert "continue-on-error" not in p2 and p2["id"] == "deployment2"
    assert p1["uses"] == p2["uses"]
    # ids não se repetem (id repetido invalida o arquivo inteiro no GitHub)
    ids = [p["id"] for p in passos if "id" in p]
    assert len(ids) == len(set(ids)), ids


# ── 🧪 o guarda prova que reprova ────────────────────────────────────────────
def _troca(de, para, n=1):
    yml = _ler()
    assert yml.count(de) == n, (de, yml.count(de))
    return yml.replace(de, para)


_BLOCO_DA_SEGUNDA = (
    "      - name: Deploy to GitHub Pages (segunda tentativa)\n"
    "        id: deployment2\n"
    "        if: steps.deployment.outcome == 'failure'\n"
    "        uses: actions/deploy-pages@v4\n")


@pytest.mark.parametrize("nome,de,para,n", [
    ("1ª tentativa volta a derrubar a rodada",
     "        continue-on-error: true\n        uses: actions/deploy-pages@v4\n",
     "        uses: actions/deploy-pages@v4\n", 1),
    ("2ª tentativa some", _BLOCO_DA_SEGUNDA, "", 1),
    ("2ª tentativa engole a falha",
     _BLOCO_DA_SEGUNDA, _BLOCO_DA_SEGUNDA + "        continue-on-error: true\n", 1),
    ("2ª tentativa roda sempre",
     "        id: deployment2\n        if: steps.deployment.outcome == 'failure'\n",
     "        id: deployment2\n", 1),
    ("condição com conclusion",
     "steps.deployment.outcome == 'failure'", "steps.deployment.conclusion == 'failure'", 2),
    ("2ª tentativa em outra versão",
     "        if: steps.deployment.outcome == 'failure'\n        uses: actions/deploy-pages@v4\n",
     "        if: steps.deployment.outcome == 'failure'\n        uses: actions/deploy-pages@v5\n", 1),
    ("espera curta demais", "          sleep 45\n", "          sleep 5\n", 1),
    ("espera sem condição",
     "      - name: Esperar antes da segunda tentativa\n        if: steps.deployment.outcome == 'failure'\n",
     "      - name: Esperar antes da segunda tentativa\n", 1),
    ("endereço só da 1ª tentativa",
     "steps.deployment.outputs.page_url || steps.deployment2.outputs.page_url",
     "steps.deployment.outputs.page_url", 1),
    ("2ª tentativa com outro pacote",
     _BLOCO_DA_SEGUNDA, _BLOCO_DA_SEGUNDA + "        with:\n          artifact_name: outro\n", 1),
])
def test_CONTROLE_o_guarda_reprova(nome, de, para, n):
    assert defeitos(_troca(de, para, n)), nome


def test_CONTROLE_o_fluxo_de_antes_do_conserto_reprova():
    # como estava em 23/12: uma tentativa só, sem continue-on-error
    antes = _ler()
    i = antes.index("      - name: Esperar antes da segunda tentativa")
    j = antes.index("      - name: Avisar o IndexNow")
    antes = (antes[:i] + antes[j:]).replace(
        "        continue-on-error: true\n        uses: actions/deploy-pages@v4\n",
        "        uses: actions/deploy-pages@v4\n")
    assert PRIMEIRA in antes and SEGUNDA not in _sem_comentarios(antes)
    assert defeitos(antes)
