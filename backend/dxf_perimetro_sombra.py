# -*- coding: utf-8 -*-
"""SOMBRA: o cômodo montado pela geometria bate com a ÁREA ESCRITA nele? (06/12/2026)

POR QUE EXISTE
--------------
Rodapé, pintura e revestimento de parede saem em branco porque o motor não tem
o PERÍMETRO de cada ambiente (30 dias, 93 projetos de CAD: 326 linhas de m/m²
em branco são serviço que deriva de outra medida). Perímetro só pode ir pra
planilha — e em laranja, como sugestão — se houver prova de que o cômodo
montado é o cômodo de verdade.

A PROVA possível, por cômodo: a planta traz a área ESCRITA dentro dele
("12,50 m²"). Se a face fechada em volta da etiqueta tem essa área (±3 %), a
face é o cômodo, e o contorno dela é o perímetro.

POR QUE É SOMBRA
----------------
Regra dura nº1, e porque ninguém mediu: a sombra de cômodos que existe
(`dxf_rooms_shadow`) acorda depois do job e em 30 dias achou o arquivo já
apagado em 100 de 109 projetos; e ela não compara com a área escrita. Esta
roda DENTRO da extração (o arquivo está aberto) e só grava um registro:
quantas etiquetas de área, em quantas há face fechada em volta, em quantas a
área bate. Nada vai pro prompt nem pra planilha.

CUSTO
-----
Só roda com 3 ou mais etiquetas de área de ambiente no arquivo (sem isso, custo
zero). Só os traços em volta das etiquetas (15 m de margem), e desiste acima de
`MAX_SEGS` (20 mil). Medido na sombra antiga, com teto de 40 mil e uma passada:
mediana 1,2 s, máximo 26 s. Aqui são duas passadas; a 2ª não roda se a 1ª
passou de 8 s.

🪤 Desligar: PERIMETRO_EM_SOMBRA=0 no Render.
"""
from __future__ import annotations

import os
import time

MAX_SEGS = int(os.environ.get("PERIMETRO_SOMBRA_MAX_SEGS", "20000"))
#: abaixo disto não há o que provar (1 ou 2 áreas escritas costumam ser o quadro
#: de áreas ou o carimbo, não etiqueta de cômodo)
MIN_ROTULOS = 3
MARGEM_M = 15.0
SNAP_M = 0.01      # cola pontas que quase se encontram (grade de 1 cm)
PONTE_PORTA_M = 1.20       # a 2ª passada: liga pontas soltas a até isto (vão de porta)
PORTA_SO_SE_ATE_S = 8.0    # a 2ª passada só roda se a 1ª custou até isto
_CM = 100.0                # a conta é em centímetro (ver `medir`)
_CM2 = _CM * _CM
TOL_BATE = 0.03
TOL_PERTO = 0.10
MIN_FACE_M2 = 0.5


def rotulos_de_ambiente(texts, fator) -> tuple:
    """([(m2, x_m, y_m)], n_totais): as áreas escritas de AMBIENTE, em metros.
    Total/resumo ("ÁREA TOTAL") fica de fora e é só contado."""
    import engine_rules as er
    pares, sem_nome = er.ambientes_com_area_escrita(texts)
    rot, totais = [], 0
    for a in pares:
        if a.get("resumo"):
            totais += 1
            continue
        rot.append((float(a["m2"]), float(a["x"]) * fator, float(a["y"]) * fator))
    for a in sem_nome:
        rot.append((float(a["m2"]), float(a["x"]) * fator, float(a["y"]) * fator))
    return rot, totais


def segmentos_do_modelo(msp, fator, caixa, teto) -> list:
    """Os trechos retos de LINE e LWPOLYLINE do modelo, em METROS, que tocam a
    `caixa` (x0, y0, x1, y1). Para de ler ao passar de `teto` (o chamador vê pelo
    tamanho). O arco fica de fora, como na sombra de cômodos."""
    x0, y0, x1, y1 = caixa
    segs = []

    def _entra(a, b):
        return not (max(a[0], b[0]) < x0 or min(a[0], b[0]) > x1
                    or max(a[1], b[1]) < y0 or min(a[1], b[1]) > y1)

    for e in msp.query("LINE LWPOLYLINE"):
        if len(segs) > teto:
            break
        try:
            if e.dxftype() == "LINE":
                pts = [(e.dxf.start[0] * fator, e.dxf.start[1] * fator),
                       (e.dxf.end[0] * fator, e.dxf.end[1] * fator)]
            else:
                pts = [(p[0] * fator, p[1] * fator) for p in e.get_points("xy")]
                if getattr(e, "closed", False) and len(pts) > 2:
                    pts.append(pts[0])
        except Exception:
            continue
        for a, b in zip(pts, pts[1:]):
            if a != b and _entra(a, b):
                segs.append((a, b))
    return segs


def _comparar(faces, rotulos) -> dict:
    """Etiqueta a etiqueta: a MENOR face que contém o ponto × a área escrita.
    `faces` em cm² (ver `medir`); devolve em metro."""
    from shapely.geometry import Point, Polygon
    from shapely.strtree import STRtree

    out = {"faces": len(faces), "com_face": 0, "bate3": 0, "bate3_cheia": 0, "bate10": 0,
           "bate10_cheia": 0, "perimetro_m": 0.0, "area_m2": 0.0, "razoes": []}
    if not faces:
        return out
    tree = STRtree(faces)
    for m2, x, y in rotulos:
        if m2 <= 0:
            continue
        pt = Point(x * _CM, y * _CM)
        dentro = [faces[int(i)] for i in tree.query(pt) if faces[int(i)].contains(pt)]
        if not dentro:
            continue
        out["com_face"] += 1
        f = min(dentro, key=lambda g: g.area)
        cheia = Polygon(f.exterior)
        r, rc = f.area / _CM2 / m2, cheia.area / _CM2 / m2
        out["razoes"].append(round(rc, 2))
        b3, b3c = abs(r - 1) <= TOL_BATE, abs(rc - 1) <= TOL_BATE
        out["bate3"] += int(b3)
        out["bate3_cheia"] += int(b3c)
        out["bate10"] += int(abs(r - 1) <= TOL_PERTO)
        out["bate10_cheia"] += int(abs(rc - 1) <= TOL_PERTO)
        if b3 or b3c:
            out["perimetro_m"] += cheia.exterior.length / _CM
            out["area_m2"] += m2
    out["perimetro_m"] = round(out["perimetro_m"], 2)
    out["area_m2"] = round(out["area_m2"], 2)
    out["razoes"] = sorted(out["razoes"])[:40]
    return out


def medir(segs, rotulos) -> dict:
    """Monta as faces e compara, etiqueta a etiqueta. Pura sobre o que recebe.

    Pra cada área escrita: a MENOR face fechada que contém o ponto da etiqueta.
    Duas áreas da face: a dela (`face`, sem os miolos — móvel fechado dentro do
    cômodo vira buraco) e a do contorno de fora (`cheia`). O perímetro é o do
    contorno de fora.

    DUAS passadas, porque é essa a pergunta de projeto:
      - como desenhado: só cola resíduo (pontas a até 1 cm);
      - `porta_*`: liga pontas soltas a até 1,20 m (o vão da porta abre o
        contorno do cômodo). Pode fechar o que não é cômodo — o registro diz.

    🪤 O montador vem do leitor de PDF e as réguas dele são em PONTO de papel
    (grade de 0,5 pra achar ponta solta, micro-ponte de 1,0). Em METRO isso
    juntava pontas a 50 cm e fechava vão de 1 m calado. Por isso a conta aqui é
    em CENTÍMETRO: 0,5 e 1,0 viram meio centímetro e um centímetro."""
    from shapely.geometry import LineString
    from pdfvec_rooms import _polygonize_faces, _snap_endpoints

    ls = _snap_endpoints([LineString([(a[0] * _CM, a[1] * _CM), (b[0] * _CM, b[1] * _CM)])
                          for a, b in segs], SNAP_M * _CM)

    def _passada(ponte_m):
        faces, _pontes = _polygonize_faces(ls, ponte_m * _CM)
        return _comparar([f for f in faces if f.area >= MIN_FACE_M2 * _CM2], rotulos)

    t0 = time.time()
    out = _passada(0.0)
    if time.time() - t0 > PORTA_SO_SE_ATE_S:        # a 1ª já foi cara: não dobra o custo
        out["porta_pulou"] = 1
        return out
    porta = _passada(PONTE_PORTA_M)
    for k in ("faces", "com_face", "bate3", "bate3_cheia", "bate10_cheia", "perimetro_m", "area_m2"):
        out["porta_" + k] = porta[k]
    return out


def perimetro_em_sombra(msp, texts, fator) -> dict:
    """O registro deste arquivo, ou {} quando não há o que medir (menos de 3
    áreas escritas de ambiente, ou sem fator). Nunca levanta."""
    t0 = time.time()
    try:
        fator = float(fator or 0)
        if fator <= 0:
            return {}
        rot, totais = rotulos_de_ambiente(texts, fator)
        if len(rot) < MIN_ROTULOS:
            return {}
        out = {"rotulos": len(rot), "totais": totais}
        caixa = (min(r[1] for r in rot) - MARGEM_M, min(r[2] for r in rot) - MARGEM_M,
                 max(r[1] for r in rot) + MARGEM_M, max(r[2] for r in rot) + MARGEM_M)
        segs = segmentos_do_modelo(msp, fator, caixa, MAX_SEGS)
        out["segs"] = len(segs)
        if len(segs) > MAX_SEGS:
            out["pulou"] = "segmentos-demais"
        elif len(segs) < 4:
            out["pulou"] = "sem-traco"
        else:
            out.update(medir(segs, rot))
        out["secs"] = round(time.time() - t0, 1)
        return out
    except Exception as e:                          # a sombra nunca derruba a extração
        return {"pulou": "erro", "erro": ("%s: %s" % (type(e).__name__, e))[:120],
                "secs": round(time.time() - t0, 1)}


def resumo_do_registro(reg) -> str:
    """A linha do log `motor:perimetro-em-sombra` ("" sem registro)."""
    if not reg:
        return ""
    if reg.get("pulou"):
        return "rotulos=%s totais=%s segs=%s pulou=%s %s secs=%s" % (
            reg.get("rotulos", "-"), reg.get("totais", "-"), reg.get("segs", "-"), reg["pulou"],
            reg.get("erro", ""), reg.get("secs", "-"))
    if reg.get("porta_pulou"):
        porta = "porta=pulou"
    else:
        porta = ("porta_com_face=%d porta_bate3=%d porta_bate3_cheia=%d porta_bate10_cheia=%d "
                 "porta_perimetro_m=%s porta_area_m2=%s porta_faces=%d" % (
                     reg.get("porta_com_face", 0), reg.get("porta_bate3", 0),
                     reg.get("porta_bate3_cheia", 0), reg.get("porta_bate10_cheia", 0),
                     reg.get("porta_perimetro_m", 0), reg.get("porta_area_m2", 0),
                     reg.get("porta_faces", 0)))
    return ("rotulos=%d totais=%d com_face=%d bate3=%d bate3_cheia=%d bate10=%d bate10_cheia=%d "
            "perimetro_m=%s area_m2=%s %s segs=%d faces=%d secs=%s razoes=[%s]" % (
                reg.get("rotulos", 0), reg.get("totais", 0), reg.get("com_face", 0), reg.get("bate3", 0),
                reg.get("bate3_cheia", 0), reg.get("bate10", 0), reg.get("bate10_cheia", 0),
                reg.get("perimetro_m", 0), reg.get("area_m2", 0), porta, reg.get("segs", 0),
                reg.get("faces", 0), reg.get("secs", "-"),
                ",".join("%.2f" % r for r in (reg.get("razoes") or [])[:24])))
