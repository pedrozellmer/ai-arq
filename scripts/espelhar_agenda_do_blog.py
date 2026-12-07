#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Atualiza backend/blog_agenda.json a partir de blog/posts.json.

Rode depois de mexer em blog/posts.json e commite os dois arquivos. Sem isso o
Calendário de Conteúdo do painel mostra a agenda velha — e a bancada reprova
(tests/test_agenda_do_blog_espelhada.py).

Uso:
    python scripts/espelhar_agenda_do_blog.py           # grava
    python scripts/espelhar_agenda_do_blog.py --conferir  # só diz se está em dia (saída 1 se não)
"""
import json
import os
import sys

_RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(_RAIZ, "backend"))

import blog_agenda as ba  # noqa: E402


def main():
    with open(ba.FONTE, "r", encoding="utf-8") as f:
        raw = json.load(f)
    novo = ba.resumir(raw)
    try:
        with open(ba.ESPELHO, "r", encoding="utf-8") as f:
            atual = ba.resumir(json.load(f))
    except Exception:
        atual = None
    if atual == novo:
        print("espelho em dia (%d posts)" % len(novo))
        return 0
    if "--conferir" in sys.argv[1:]:
        print("espelho DESATUALIZADO: rode python scripts/espelhar_agenda_do_blog.py")
        return 1
    texto = ba.texto_do_espelho(raw)   # antes de abrir: abrir em "w" já apaga o arquivo
    # newline="\n": o arquivo sai igual em qualquer máquina; o git cuida do resto
    with open(ba.ESPELHO, "w", encoding="utf-8", newline="\n") as f:
        f.write(texto)
    print("espelho gravado (%d posts) em %s" % (len(novo), os.path.relpath(ba.ESPELHO, _RAIZ)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
