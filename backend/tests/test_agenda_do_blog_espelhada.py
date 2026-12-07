# -*- coding: utf-8 -*-
"""O espelho da agenda do blog — 07/12/2026.

O painel lê a agenda do blog pelo servidor, e o servidor não tem
`blog/posts.json` (o container leva só `backend/`). O que ele tem é o espelho
`backend/blog_agenda.json`. Estes guardas seguram as duas pontas: o espelho é
igual à fonte, e a rota chega nele sem depender de endereço de fora.

🪤 Espelho velho é o alarme falso de 31/07 de volta ("a fila secou" com post
agendado). Por isso o primeiro guarda reprova qualquer diferença — e diz o
comando que conserta.
"""
import json
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import blog_agenda as ba  # noqa: E402

RAIZ = os.path.dirname(os.path.dirname(_AQUI))


def _json(caminho):
    with open(caminho, encoding="utf-8") as f:
        return json.load(f)


def test_o_espelho_esta_igual_a_fonte():
    fonte = ba.resumir(_json(ba.FONTE))
    espelho = _json(ba.ESPELHO)
    assert espelho == {"posts": fonte}, (
        "blog/posts.json mudou e backend/blog_agenda.json não acompanhou. "
        "Rode: python scripts/espelhar_agenda_do_blog.py — e commite os dois arquivos.")


def test_CONTROLE_a_fonte_tem_post_e_o_guarda_acima_compara_de_verdade():
    fonte = ba.resumir(_json(ba.FONTE))
    assert len(fonte) >= 10 and all(p["slug"] and p["publish_date"] for p in fonte)
    mexido = [dict(p) for p in fonte]
    mexido[-1]["publish_date"] = "2099-01-01"
    assert _json(ba.ESPELHO) != {"posts": mexido}


def test_o_espelho_nunca_leva_o_corpo_dos_posts():
    for p in _json(ba.ESPELHO)["posts"]:
        assert sorted(p) == sorted(ba.CAMPOS), p
    cheio = {"posts": [{"slug": "a", "title": "A", "publish_date": "2027-01-05",
                        "sections": ["corpo"], "intro": "corpo", "keywords": ["k"]}]}
    assert ba.resumir(cheio) == [{"slug": "a", "title": "A", "publish_date": "2027-01-05"}]
    assert "corpo" not in ba.texto_do_espelho(cheio)


def test_o_texto_gravado_e_o_que_se_le_de_volta():
    raw = _json(ba.FONTE)
    assert json.loads(ba.texto_do_espelho(raw)) == {"posts": ba.resumir(raw)}
    # acento sai como acento (ensure_ascii=False), uma linha por post
    t = ba.texto_do_espelho([{"slug": "x", "title": "Medição", "publish_date": "2027-01-05"}])
    assert "Medição" in t and t.count("\n") == 3


def test_resumir_aceita_lista_dicionario_e_lixo():
    um = {"slug": "s", "title": "T", "publish_date": "2027-02-01"}
    assert ba.resumir([um]) == ba.resumir({"posts": [um]}) == [um]
    assert ba.resumir({"posts": [um, "lixo", None, 3]}) == [um]
    assert ba.resumir(None) == [] and ba.resumir({}) == []
    # sem título, o slug faz as vezes; campo nulo vira texto vazio
    assert ba.resumir([{"slug": "s", "title": None, "publish_date": None}]) == [
        {"slug": "s", "title": "s", "publish_date": ""}]


# ── de onde a rota lê ────────────────────────────────────────────────────────

def _grava(tmp_path, nome, conteudo):
    p = tmp_path / nome
    p.write_text(json.dumps(conteudo), encoding="utf-8")
    return str(p)


POST_A = {"slug": "a", "title": "A", "publish_date": "2027-01-05"}
POST_B = {"slug": "b", "title": "B", "publish_date": "2027-01-12"}


def test_no_desenvolvimento_vale_a_fonte(tmp_path):
    fonte = _grava(tmp_path, "posts.json", {"posts": [POST_A]})
    espelho = _grava(tmp_path, "espelho.json", {"posts": [POST_B]})
    assert ba.carregar(fonte, espelho) == ([POST_A], "local")


def test_na_producao_sem_a_fonte_vale_o_espelho_e_ninguem_sai_pra_rede(tmp_path):
    espelho = _grava(tmp_path, "espelho.json", {"posts": [POST_B]})

    def baixar():
        raise AssertionError("com o espelho em disco, a rede não é chamada")

    assert ba.carregar(str(tmp_path / "nao_existe.json"), espelho, baixar) == ([POST_B], "espelho")


def test_sem_fonte_e_sem_espelho_o_repositorio_ainda_serve(tmp_path):
    nada = str(tmp_path / "nao_existe.json")
    assert ba.carregar(nada, nada, lambda: [POST_A]) == ([POST_A], "repo")


def test_espelho_quebrado_nao_vira_agenda_vazia(tmp_path):
    """Arquivo ilegível é "não consegui ler", nunca "não há nada agendado"."""
    ruim = tmp_path / "espelho.json"
    ruim.write_text("{ isto não é json", encoding="utf-8")
    nada = str(tmp_path / "nao_existe.json")

    def fora_do_ar():
        raise OSError("404")

    def fora_do_ar_com_segredo():
        raise OSError("https://interno.exemplo/caminho/secreto")

    with pytest.raises(ba.SemAgenda) as e:
        ba.carregar(nada, str(ruim), fora_do_ar)
    assert e.value.motivos == ["local: FileNotFoundError", "espelho: JSONDecodeError", "repo: OSError"]
    # o que vai pra tela é só o tipo do erro, nunca o texto dele
    with pytest.raises(ba.SemAgenda) as e2:
        ba.carregar(nada, str(ruim), fora_do_ar_com_segredo)
    assert "interno.exemplo" not in "; ".join(e2.value.motivos) and "interno.exemplo" not in str(e2.value)
    with pytest.raises(ba.SemAgenda):
        ba.carregar(nada, str(ruim))       # sem `baixar`, também não inventa lista


def test_a_rota_do_painel_usa_o_espelho():
    """A rota chama `carregar` — e é o único lugar do servidor que ainda cita o
    endereço público do repositório, só como última tentativa."""
    fonte = open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8").read()
    rota = fonte.split("def admin_blog_agenda(")[1].split("\n@app.")[0]
    assert "_blog_agenda.carregar(baixar=_do_repositorio)" in rota
    assert "raise HTTPException(503" in rota and "_require_admin(request)" in rota
    assert 'except _blog_agenda.SemAgenda as _sem:' in rota and '"; ".join(_sem.motivos)' in rota
    assert rota.index("_require_admin(request)") < rota.index("_blog_agenda.carregar(")
    assert '_log_error("admin:blog-agenda", "fonte=%s posts=%d" % (_de_onde, len(_out)), severity="info")' in rota
    assert fonte.count("raw.githubusercontent.com") == 1, "endereço público do repositório em lugar novo"


def test_o_espelho_vai_no_container_e_nao_vai_pro_site():
    """O container copia `backend/` inteiro; o site não copia `backend/` — o
    espelho tem post que ainda não saiu e não pode ir pro ar."""
    assert os.path.dirname(ba.ESPELHO) == os.path.dirname(_AQUI)
    assert not os.path.exists(os.path.join(os.path.dirname(_AQUI), ".dockerignore")), (
        "apareceu um .dockerignore: confira se blog_agenda.json continua indo no container")
    deploy = open(os.path.join(RAIZ, ".github", "workflows", "deploy-pages.yml"), encoding="utf-8").read()
    pastas = deploy.split("for d in ")[1].split(";")[0].split()
    assert "backend" not in pastas and "blog" in pastas
    assert "rm -f _site/blog/generate.py _site/blog/posts.json" in deploy
