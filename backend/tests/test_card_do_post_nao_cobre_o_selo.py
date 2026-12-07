# -*- coding: utf-8 -*-
"""O cartão de compartilhamento do post: o título não passa por cima do selo.

07/12/2026. A régua do cartão só contava linhas: título de 4 linhas a 72 px
descia até 580 e cobria o "ai.arq.br/blog" do rodapé, que fica em 500. Doze
posts no ar tinham o cartão assim e ninguém via, porque o cartão só aparece
pra quem recebe o link.
"""
import importlib.util
import io
import json
import os

import pytest
from PIL import Image, ImageDraw

_AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(os.path.dirname(_AQUI))
LONGO = "Antes de levantar o quantitativo: 10 conferências no DWG e no DXF"


@pytest.fixture(scope="module")
def og():
    spec = importlib.util.spec_from_file_location(
        "gen_og_sob_teste", os.path.join(RAIZ, "blog", "downloads", "gen_og_images.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


@pytest.fixture(scope="module")
def pincel(og):
    return ImageDraw.Draw(Image.new("RGB", (og.L, og.A)))


def _fundo(og, tam, linhas, alt):
    """Onde termina a última linha do título (sem contar a perna do g e do q)."""
    return og.Y_TITULO + (len(linhas) - 1) * alt + tam


def test_nenhum_titulo_do_blog_desce_ate_o_selo(og, pincel):
    posts = json.load(io.open(os.path.join(RAIZ, "blog", "posts.json"), encoding="utf-8"))["posts"]
    assert len(posts) >= 30
    for p in posts:
        tam, linhas, alt = og.titulo_que_cabe(pincel, p["title"])
        assert 1 <= len(linhas) <= 4, p["slug"]
        assert " ".join(linhas) == " ".join(p["title"].split()), p["slug"]   # nada cortado
        assert _fundo(og, tam, linhas, alt) < og.Y_SELO, p["slug"]


def test_CONTROLE_a_regua_antiga_cobria_o_selo(og, pincel):
    """O mesmo título, do jeito que a régua de antes aceitava: 4 linhas a 72 px."""
    maior = og.TAMANHOS_DO_TITULO[0]
    linhas = og._quebra(pincel, LONGO, og._fonte("Montserrat-Bold.ttf", maior), og.L - 220)
    assert len(linhas) == 4
    assert _fundo(og, maior, linhas, int(maior * 1.22)) > og.Y_SELO

    tam, linhas, alt = og.titulo_que_cabe(pincel, LONGO)
    assert tam < maior
    assert _fundo(og, tam, linhas, alt) < og.Y_SELO


def test_titulo_curto_continua_no_tamanho_maior(og, pincel):
    tam, linhas, _ = og.titulo_que_cabe(pincel, "BDI em obra")
    assert tam == og.TAMANHOS_DO_TITULO[0] and linhas == ["BDI em obra"]
