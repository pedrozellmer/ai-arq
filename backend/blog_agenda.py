# -*- coding: utf-8 -*-
"""A agenda do blog que o servidor consegue ler — 07/12/2026.

O Calendário de Conteúdo do painel precisa de slug, título e data de cada post,
inclusive dos que ainda não saíram. A fonte é `blog/posts.json`, na raiz do
repositório — e o container do servidor é montado SÓ com a pasta `backend/`,
então esse arquivo não existe lá. Até hoje a rota ia buscá-lo no endereço
público do repositório. Isso amarra o painel a o repositório ser aberto: no dia
em que ele fechar, o endereço responde 404 e o painel volta a dizer "a fila
secou" com post agendado (o alarme falso de 31/07).

Daí o ESPELHO: `backend/blog_agenda.json` guarda só os três campos, vai junto
no container e é mantido igual à fonte por um guarda da bancada
(tests/test_agenda_do_blog_espelhada.py). Quem mexe em `blog/posts.json` roda

    python scripts/espelhar_agenda_do_blog.py

e commita os dois arquivos. O espelho nunca leva o corpo dos posts.
"""
import json
import os

_AQUI = os.path.dirname(os.path.abspath(__file__))
FONTE = os.path.join(os.path.dirname(_AQUI), "blog", "posts.json")
ESPELHO = os.path.join(_AQUI, "blog_agenda.json")
CAMPOS = ("slug", "title", "publish_date")


class SemAgenda(RuntimeError):
    """Nenhuma das fontes deu certo. `motivos` traz só "fonte: TipoDoErro" —
    nunca o texto da exceção, que pode ter caminho de arquivo ou endereço
    interno e vai parar na tela do painel."""

    def __init__(self, motivos):
        self.motivos = list(motivos)
        super().__init__("; ".join(self.motivos))


def resumir(raw):
    """Do conteúdo de posts.json (lista, ou dicionário com "posts") para a lista
    de {slug, title, publish_date}, na ordem da fonte. Item que não é post
    (não é dicionário) fica de fora."""
    posts = raw.get("posts", raw) if isinstance(raw, dict) else raw
    saida = []
    for p in (posts or []):
        if not isinstance(p, dict):
            continue
        saida.append({
            "slug": p.get("slug", "") or "",
            "title": p.get("title", "") or p.get("slug", "") or "",
            "publish_date": p.get("publish_date", "") or "",
        })
    return saida


def texto_do_espelho(raw):
    """O texto exato que vai pro arquivo do espelho (uma linha por post, pra o
    diff de um post novo ser uma linha)."""
    linhas = [json.dumps(p, ensure_ascii=False, sort_keys=True) for p in resumir(raw)]
    return '{"posts": [\n' + ",\n".join(linhas) + "\n]}\n"


def _ler_json(caminho):
    with open(caminho, "r", encoding="utf-8") as f:
        return json.load(f)


def carregar(fonte=None, espelho=None, baixar=None):
    """Devolve (lista resumida, de onde veio). Ordem: a fonte em disco (só
    existe no desenvolvimento) → o espelho (produção) → `baixar()`, se vier
    (o endereço do repositório, enquanto ele for aberto).

    Se nada der certo, levanta SemAgenda com o motivo de cada tentativa: o
    painel PRECISA distinguir "não consegui ler" de "não há nada agendado".
    """
    erros = []
    for nome, caminho in (("local", fonte or FONTE), ("espelho", espelho or ESPELHO)):
        try:
            return resumir(_ler_json(caminho)), nome
        except Exception as e:
            erros.append("%s: %s" % (nome, type(e).__name__))
    if baixar is not None:
        try:
            return resumir(baixar()), "repo"
        except Exception as e:
            erros.append("repo: %s" % type(e).__name__)
    raise SemAgenda(erros)
