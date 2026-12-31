# -*- coding: utf-8 -*-
"""Duas leituras de projeto de INFRAESTRUTURA no DXF (31/12/2026).

POR QUE EXISTE
--------------
O motor nasceu lendo edificação. Em projeto de drenagem e de estrada ele mede o
layer inteiro e para aí, e o que o orçamento precisa está escrito ao lado:

1. COMPRIMENTO POR DIÂMETRO. A planta de drenagem escreve, ao lado de cada
   trecho da galeria, o rótulo "Ø 450mm i= 0.010m/m 15.00m". A planilha saía
   com UMA linha, "galeria Ø450 = total do layer", que soma trecho sem rótulo
   nenhum e não separa os diâmetros (job 7feb3e3f: 199,4 m numa linha; pelos
   rótulos, 176,06 m de Ø450 em 11 trechos e 23,34 m sem diâmetro escrito).
   A PROVA de que o rótulo é daquele trecho: o comprimento ESCRITO nele bate
   com o comprimento MEDIDO do trecho (no arquivo medido, até 0,50 m de
   diferença: o projetista arredonda pro metro).

2. VOLUME DE CORTE E ATERRO PELAS SEÇÕES. A folha de seções transversais traz
   uma moldura por seção, o título com a posição no eixo ("95+460.00") e a
   hachura de corte e de aterro. A planilha saía com um volume só, estimado
   por área média × extensão (job ba56dfbd). Volume de terraplenagem se mede
   pela semi-soma das áreas de duas seções vizinhas × a distância entre elas.
   A PROVA da escala de cada seção: os rótulos "DIST: x COTA: y" que o Civil
   3D põe em cada ponto do terreno — a distância escrita entre dois pontos
   tem que ser a distância desenhada.

POR QUE NASCE DESLIGADO
-----------------------
Regra dura nº1 e seção nova pra IA: com as chaves COMPRIMENTO_POR_DIAMETRO e
VOLUME_POR_SECOES em 0, o extrator só grava o registro que vira os logs
`motor:comprimento-por-diametro` e `motor:volume-por-secoes` — fora do prompt e
da planilha. Em 1 o registro vira uma seção do prompt (`DXFExtraction`).

CUSTO
-----
A 1ª só roda com rótulo de diâmetro E comprimento no arquivo; a 2ª, com 3 ou
mais hachuras em layer de corte ou de aterro. Sem isso, custo zero.

🪤 Nada aqui levanta pro extrator: quem chama tem `try` próprio.
"""
from __future__ import annotations

import bisect
import math
import re
import unicodedata
from collections import Counter

# ─────────────────────────────────────────────────────────────────────────────
#  1) COMPRIMENTO POR DIÂMETRO
# ─────────────────────────────────────────────────────────────────────────────
#: faixa de diâmetro de rede (mm): abaixo é bitola de barra, acima é cota
DIAM_MM = (40, 3000)
#: o comprimento escrito bate com o medido até isto (o maior dos dois). 0,75 m:
#: o projetista arredonda pro metro inteiro (até 0,50 m) e o trecho medido para
#: na borda do poço de visita.
TOL_ABS_M = 0.75
TOL_REL = 0.05
#: o rótulo fica ao lado do trecho: no máximo a esta fração do comprimento escrito
ALCANCE = 0.5
#: dois trechos que servem, quase à mesma distância do rótulo: não decide
RAZAO_AMBIGUO = 1.5
FOLGA_M = 0.05
#: um layer só é de rede rotulada com 2+ trechos amarrados que somem a maior
#: parte dele — um rótulo que casou com uma guia de 15 m não faz da guia um tubo
MIN_AMARRADOS = 2
FRACAO_MIN = 0.5
#: comprimento escrito menor que isto é altura de caixa ou de poço, não trecho
MIN_COMPRIMENTO_M = 2.0
MAX_ROTULOS = 5000
#: teto de comparações rótulo × trecho; acima disso desiste (`estouro`)
MAX_COMPARACOES = 4_000_000

_RE_DIAMETRO = re.compile(r"(?:[øØ∅⌀]|%%c|\bDN)\s*\.?\s*(\d{2,4})(?!\d|[.,]\d)", re.IGNORECASE)
#: "15.00m", "48,00 m" — não "450mm", "0.010m/m", "12 m²"
_RE_METROS = re.compile(r"(?<![\d.,])(\d{1,5}(?:[.,]\d{1,3})?)\s*m(?![a-zA-Z0-9²³/])")
_RE_L_IGUAL = re.compile(r"(?<![A-Za-z])[Ll]\s*=\s*(\d{1,5}(?:[.,]\d{1,3})?)")
#: "(Ø600) h=2.26m" é a profundidade do poço de visita, não um trecho
_RE_ALTURA_ANTES = re.compile(r"(?:(?<![A-Za-z])[hH]\s*[=:]|prof\.?\s*[=:]?)\s*$", re.IGNORECASE)


def _num(s):
    try:
        return float(str(s).replace(",", "."))
    except (TypeError, ValueError):
        return None


def rotulo_de_trecho(texto):
    """(diâmetro em mm, comprimento escrito em m ou None) do rótulo de um trecho
    de rede, ou None quando o texto não traz diâmetro de rede.

    O comprimento é o "L=…" ou, sem ele, o ÚLTIMO número em metro do texto que
    não seja declividade ("0.010m/m"), área, volume nem altura ("h=2.26m")."""
    t = " ".join(str(texto or "").replace("\\P", " ").split())
    if not t:
        return None
    md = _RE_DIAMETRO.search(t)
    if not md:
        return None
    try:
        d = int(md.group(1))
    except ValueError:
        return None
    if not DIAM_MM[0] <= d <= DIAM_MM[1]:
        return None
    comp = None
    ml = _RE_L_IGUAL.search(t)
    if ml:
        comp = _num(ml.group(1))
    else:
        for m in _RE_METROS.finditer(t):
            if _RE_ALTURA_ANTES.search(t[:m.start()]):
                continue
            comp = _num(m.group(1))
    if comp is not None and comp < MIN_COMPRIMENTO_M:
        comp = None
    return d, comp


def _dist_ponto_segmento(p, a, b) -> float:
    vx, vy = b[0] - a[0], b[1] - a[1]
    l2 = vx * vx + vy * vy
    if l2 <= 0:
        return math.hypot(p[0] - a[0], p[1] - a[1])
    t = max(0.0, min(1.0, ((p[0] - a[0]) * vx + (p[1] - a[1]) * vy) / l2))
    return math.hypot(p[0] - a[0] - t * vx, p[1] - a[1] - t * vy)


def _dist_ponto_poligonal(p, pts) -> float:
    return min(_dist_ponto_segmento(p, a, b) for a, b in zip(pts, pts[1:]))


def comprimento_por_diametro(trechos, rotulos, fator=1.0) -> dict:
    """O comprimento de cada layer de rede separado pelo diâmetro do rótulo.

    `trechos`: [(layer, ((x, y), …), comprimento em m[, peso])] — um por linha
    ou polilinha, pontos na unidade do desenho. `rotulos`: [(x, y, diâmetro em
    mm, comprimento escrito em m ou None)]. `fator`: metros por unidade.

    Cada rótulo COM comprimento amarra no trecho mais perto dele cujo
    comprimento medido bate com o escrito (`TOL_ABS_M`/`TOL_REL`), a até
    `ALCANCE` × o comprimento escrito. Dois trechos que servem quase à mesma
    distância: não decide. Trecho com dois diâmetros: sai dos dois. E o layer
    só entra com `MIN_AMARRADOS` trechos amarrados somando `FRACAO_MIN` dele.

    Devolve {} sem rótulo com comprimento; senão o registro: `layers` =
    {layer: {total_m, por_diametro {mm: m}, trechos {mm: n}, sem_rotulo_m,
    sem_rotulo_trechos}} e os contadores (rotulos, so_diametro, amarrados,
    sem_trecho, ambiguo, desempate, conflito, fora, estouro; e `ambiguos_ex`,
    os layers em disputa, quando sobra rótulo ambíguo). `desempate` = rótulos
    em disputa que ficaram com o único trecho de rede já provada (ver abaixo);
    `estouro` = 1 quando o
    arquivo pede mais de `MAX_COMPARACOES` contas: aí não há layer nenhum."""
    uf = float(fator or 0) or 1.0
    cont = {"rotulos": 0, "so_diametro": 0, "amarrados": 0, "sem_trecho": 0,
            "ambiguo": 0, "desempate": 0, "conflito": 0, "fora": 0, "estouro": 0}
    tr = []
    for t in trechos or ():
        try:
            pts = tuple((float(p[0]), float(p[1])) for p in t[1])
            comp = float(t[2] or 0)
            peso = float(t[3]) if len(t) > 3 and t[3] else 1.0
        except (TypeError, ValueError, IndexError):
            continue
        if comp > 0 and len(pts) >= 2:
            tr.append((str(t[0] or ""), pts, comp, peso))
    ordem = sorted(range(len(tr)), key=lambda i: tr[i][2])
    comps = [tr[i][2] for i in ordem]
    caixas = [(min(q[0] for q in t[1]), min(q[1] for q in t[1]),
               max(q[0] for q in t[1]), max(q[1] for q in t[1])) for t in tr]
    contas = 0
    dono: dict = {}
    pendentes = []
    for r in list(rotulos or ())[:MAX_ROTULOS]:
        try:
            x, y, d, comp = float(r[0]), float(r[1]), int(r[2]), r[3]
        except (TypeError, ValueError, IndexError):
            continue
        cont["rotulos"] += 1
        if not comp:
            cont["so_diametro"] += 1
            continue
        comp = float(comp)
        tol = max(TOL_ABS_M, TOL_REL * comp)
        alc = ALCANCE * comp
        cands = []
        k0, k1 = bisect.bisect_left(comps, comp - tol), bisect.bisect_right(comps, comp + tol)
        contas += k1 - k0
        if contas > MAX_COMPARACOES:
            return dict(cont, estouro=1, layers={})
        alc_u = alc / uf
        for k in range(k0, k1):
            i = ordem[k]
            cx = caixas[i]
            if (x < cx[0] - alc_u or x > cx[2] + alc_u or y < cx[1] - alc_u or y > cx[3] + alc_u):
                continue
            dist = _dist_ponto_poligonal((x, y), tr[i][1]) * uf
            if dist <= alc:
                cands.append((dist, i))
        if not cands:
            cont["sem_trecho"] += 1
            continue
        cands.sort()
        if len(cands) > 1 and cands[1][0] < RAZAO_AMBIGUO * cands[0][0] + FOLGA_M:
            _lim = RAZAO_AMBIGUO * cands[0][0] + FOLGA_M
            pendentes.append((d, [i for dist, i in cands if dist < _lim]))
            continue
        dono.setdefault(cands[0][1], []).append(d)
    if cont["rotulos"] - cont["so_diametro"] <= 0:
        return {}
    # 🩸 31/12 (avaliação no arquivo real, job 7feb3e3f): um rótulo ficou entre o
    # trecho da galeria e uma linha do MESMO comprimento num layer vizinho. O
    # desempate é a própria rede: se, dos trechos em disputa, UM SÓ está num
    # layer que os rótulos sem disputa já provaram ser rede, o rótulo é dele.
    if pendentes:
        redes = set(_redes_dos_donos(tr, dono)[0])
        amb_ex = []
        for d, disputa in pendentes:
            da_rede = [i for i in disputa if tr[i][0] in redes]
            if len(da_rede) == 1:
                dono.setdefault(da_rede[0], []).append(d)
                cont["desempate"] += 1
            else:
                cont["ambiguo"] += 1
                if len(amb_ex) < 3:
                    amb_ex.append("|".join(sorted({tr[i][0] for i in disputa}))[:80])
        if amb_ex:
            cont["ambiguos_ex"] = amb_ex
    layers, conflito, fora, amarrados = _redes_dos_donos(tr, dono)
    cont["conflito"], cont["fora"], cont["amarrados"] = conflito, fora, amarrados
    return dict(cont, layers=layers)


def _redes_dos_donos(tr, dono) -> tuple:
    """(layers, conflito, fora, amarrados) de `comprimento_por_diametro`, dado
    `dono` = {índice do trecho: [diâmetros dos rótulos amarrados nele]}."""
    conflito = fora = amarrados = 0
    # trecho com dois diâmetros diferentes não é de nenhum
    diam_do_trecho = {}
    for i, ds in dono.items():
        if len(set(ds)) > 1:
            conflito += len(ds)
        else:
            diam_do_trecho[i] = (ds[0], len(ds))
    por_layer: dict = {}
    for i, (lay, _pts, comp, peso) in enumerate(tr):
        reg = por_layer.setdefault(lay, {"total_m": 0.0, "amarrado_m": 0.0, "n": 0, "rot": 0,
                                         "por_diametro": {}, "trechos": {},
                                         "sem_rotulo_m": 0.0, "sem_rotulo_trechos": 0})
        reg["total_m"] += comp * peso
        if i in diam_do_trecho:
            d, n_rot = diam_do_trecho[i]
            reg["amarrado_m"] += comp * peso
            reg["n"] += 1
            reg["rot"] += n_rot
            reg["por_diametro"][d] = reg["por_diametro"].get(d, 0.0) + comp * peso
            reg["trechos"][d] = reg["trechos"].get(d, 0) + 1
        else:
            reg["sem_rotulo_m"] += comp * peso
            reg["sem_rotulo_trechos"] += 1
    layers = {}
    for lay, reg in por_layer.items():
        if not reg["n"]:
            continue
        if reg["n"] < MIN_AMARRADOS or reg["amarrado_m"] < FRACAO_MIN * reg["total_m"]:
            fora += reg["rot"]
            continue
        amarrados += reg["rot"]
        layers[lay] = {
            "total_m": round(reg["total_m"], 2),
            "por_diametro": {str(d): round(v, 2) for d, v in sorted(reg["por_diametro"].items())},
            "trechos": {str(d): n for d, n in sorted(reg["trechos"].items())},
            "sem_rotulo_m": round(reg["sem_rotulo_m"], 2),
            "sem_rotulo_trechos": reg["sem_rotulo_trechos"],
        }
    return layers, conflito, fora, amarrados


def trechos_e_rotulos(walls, texts) -> tuple:
    """(trechos, rótulos) de `comprimento_por_diametro`, tirados do que o
    extrator já leu. Sem rótulo com comprimento não monta os trechos."""
    rot = []
    for t in texts or ():
        r = rotulo_de_trecho(getattr(t, "text", ""))
        if r is None:
            continue
        pos = getattr(t, "position", None) or (0, 0)
        try:
            rot.append((float(pos[0]), float(pos[1]), r[0], r[1]))
        except (TypeError, ValueError, IndexError):
            continue
    if not any(r[3] for r in rot):
        return [], rot
    tr = []
    for w in walls or ():
        try:
            comp = float(getattr(w, "length", 0) or 0)
            pts = getattr(w, "pontos", ()) or ()
            if len(pts) >= 2:
                p = tuple((q[0], q[1]) for q in pts)
            else:
                p = (tuple(w.start)[:2], tuple(w.end)[:2])
            tr.append((str(getattr(w, "layer", "") or ""), p, comp,
                       float(getattr(w, "peso", 1.0) or 1.0)))
        except (TypeError, ValueError, IndexError, AttributeError):
            continue
    return tr, rot


def provas_do_comprimento_por_diametro(reg) -> list:
    """[(layer, metros)] que a chave do selo aceita como MEDIDOS: o comprimento
    de cada diâmetro de cada rede. [] com a chave desligada.

    🔑 A chave do selo só promove a linha cuja quantidade é um número que o
    motor mediu NO layer que a linha cita — e até aqui o único número do layer
    era o total. Sem isto a linha "por diâmetro" nunca bateria e sairia sempre
    estimada. O comprimento SEM rótulo não entra: esse fica estimado."""
    r = dict(reg or {})
    if not r.get("liga"):
        return []
    out = []
    for lay, d in dict(r.get("layers") or {}).items():
        for _diam, v in dict(dict(d or {}).get("por_diametro") or {}).items():
            try:
                v = float(v)
            except (TypeError, ValueError):
                continue
            if v > 0:
                out.append((str(lay), round(v, 2)))
    return out


def frase_da_prova_por_diametro(layer, diametro, metros) -> str:
    """A observação que a linha "por diâmetro" leva — a forma que as réguas do
    selo reconhecem como MEDIÇÃO ("layer 'X' = N m") e que cita o layer.

    🩸 31/12 (avaliação no arquivo real, job 7feb3e3f): a IA abriu a linha certa
    ("Ø450 = 159,96 m, 10 trechos") com a observação nas palavras dela ("layer
    'X', comprimento medido por rótulo de diâmetro … conforme textos …") — e a
    rede da procedência rebaixou a linha como "número LIDO de um texto". A frase
    vai PRONTA no prompt, uma por diâmetro, pra ser copiada."""
    return "Fonte: comprimento por diâmetro, Ø%s no layer '%s' = %s m" % (
        diametro, layer, ("%.2f" % float(metros)).replace(".", ","))


def linhas_do_comprimento_por_diametro(reg) -> list:
    """A seção do prompt (só com a chave ligada), ou [] sem layer amarrado."""
    layers = dict((reg or {}).get("layers") or {})
    if not layers:
        return []
    out = ["COMPRIMENTO POR DIÂMETRO (o rótulo \"Ø… comprimento\" escrito ao lado de cada "
           "trecho; o comprimento escrito confere com o medido):"]
    for lay in sorted(layers):
        r = layers[lay]
        out.append("  %s:" % lay)
        for d, v in (r.get("por_diametro") or {}).items():
            # 🪤 depois da palavra "layer" vem SEMPRE o nome real, entre aspas: a
            # régua que lê a observação da linha (`_LAYER_RE`, main.py) toma por
            # nome de layer a palavra que vier ali
            out.append("    Ø%s = %.2f m (%s trecho(s)) — observação da linha: \"%s\"" % (
                d, float(v), (r.get("trechos") or {}).get(d, "?"),
                frase_da_prova_por_diametro(lay, d, v)))
        if float(r.get("sem_rotulo_m") or 0) > 0:
            out.append("    sem rótulo de diâmetro = %.2f m (%s trecho(s)) — linha própria, sem "
                       "diâmetro, ESTIMADO" % (float(r["sem_rotulo_m"]),
                                               r.get("sem_rotulo_trechos", "?")))
    out.append("  → para estas redes abra UMA LINHA POR DIÂMETRO com o comprimento acima (MEDIDO), em "
               "vez de uma linha só com o total, e comece a observação pela frase dada, copiada "
               "como está, sem mudar o número.")
    return out


# ─────────────────────────────────────────────────────────────────────────────
#  2) VOLUME DE CORTE E ATERRO PELAS SEÇÕES TRANSVERSAIS
# ─────────────────────────────────────────────────────────────────────────────
MIN_SECOES = 3
MAX_HACHURAS = 60000
MAX_LINHAS = 400000
MAX_PONTOS_POR_SECAO = 60
#: teto de comparações ponto × retângulo fora da grade (ver `_Grade`)
MAX_CONTAS = 20_000_000
#: o título fica colado na moldura: a até esta fração da altura dela
TITULO_ATE = 0.25
#: e a 2ª moldura mais perto tem que estar a mais que isto × a distância da 1ª
RAZAO_TITULO = 1.5
#: intervalo maior que isto × o passo mais comum é seção faltando: não integra
SALTO = 5.0
#: a hachura que cobre a moldura inteira é amostra de legenda, não seção
AMOSTRA_COBRE = 0.9
#: posição repetida em duas molduras: a seção do prompt só sai se a diferença
#: possível no volume ficar abaixo desta fração dele
TOL_REPETIDA = 0.01
#: par de pontos só serve de prova com esta distância escrita entre eles (m)
MIN_DELTA_DIST_M = 1.0
MIN_DELTA_COTA_M = 0.3

_RE_POSICAO = re.compile(
    r"^(?:est(?:aca)?\.?|km)?\s*(\d{1,6})\s*\+\s*(\d{1,3}(?:[.,]\d{1,3})?)\s*m?$", re.IGNORECASE)
_RE_DIST_COTA = re.compile(
    r"DIST\w*\.?\s*[:=]\s*(-?\d+(?:[.,]\d+)?)\D{0,12}?COTA\s*[:=]\s*(-?\d+(?:[.,]\d+)?)",
    re.IGNORECASE)
_RE_CORTE_ATERRO = re.compile(r"(?<![a-z])(corte|aterro)s?(?![a-z])")


def _sem_acento(s) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s or "").lower())
                   if unicodedata.category(c) != "Mn")


def tipo_de_terraplenagem(layer) -> str:
    """'corte', 'aterro' ou '' pelo nome do layer da hachura. 🪤 "RECORTE" não é
    corte; e layer de corte de edificação só vira seção com moldura, título de
    posição e as outras provas de `volumes_por_secoes`."""
    m = _RE_CORTE_ATERRO.search(_sem_acento(layer))
    return m.group(1) if m else ""


def posicao_da_secao(texto):
    """(inteiro, fração) do título de uma seção — "95+460.00", "EST. 12+10,50" —
    ou None. O texto INTEIRO tem que ser a posição."""
    m = _RE_POSICAO.match(" ".join(str(texto or "").split()))
    if not m:
        return None
    b = _num(m.group(2))
    return (int(m.group(1)), b) if b is not None else None


def _mediana(v):
    s = sorted(v)
    n = len(s)
    if not n:
        return None
    return s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2.0


def _inclinacao_mediana(pares, minimo):
    """Mediana de Δy/Δx entre todos os pares (x, y) com |Δx| ≥ `minimo`, ou None
    com menos de 3 pares. 🪤 Mediana par a par, não regressão: um rótulo
    amarrado na linha de chamada errada entorta a reta e não mexe na mediana."""
    s = []
    for i, p in enumerate(pares):
        for q in pares[i + 1:]:
            dx = q[0] - p[0]
            if abs(dx) >= minimo:
                s.append((q[1] - p[1]) / dx)
    return _mediana(s) if len(s) >= 3 else None


def _dist_ponto_retangulo(p, r) -> float:
    dx = max(r[0] - p[0], 0.0, p[0] - r[2])
    dy = max(r[1] - p[1], 0.0, p[1] - r[3])
    return math.hypot(dx, dy)


class _Grade:
    """Índice de retângulos por célula: quem contém (ou fica perto de) um ponto."""

    def __init__(self, rets):
        self.rets = rets
        # célula do tamanho dos retângulos GRANDES (3º quartil): a moldura de
        # seção é o que interessa, e célula miúda (de célula de tabela) jogaria
        # todas elas na lista `grandes`, que é olhada a cada ponto
        ws = sorted(r[2] - r[0] for r in rets)
        hs = sorted(r[3] - r[1] for r in rets)
        self.cx = max(ws[(3 * len(ws)) // 4] if ws else 1.0, 1e-9)
        self.cy = max(hs[(3 * len(hs)) // 4] if hs else 1.0, 1e-9)
        self.cel: dict = {}
        self.grandes = []
        for k, r in enumerate(rets):
            ix0, ix1 = int(r[0] // self.cx) - 1, int(r[2] // self.cx) + 1
            iy0, iy1 = int(r[1] // self.cy) - 1, int(r[3] // self.cy) + 1
            if (ix1 - ix0 + 1) * (iy1 - iy0 + 1) > 400:
                self.grandes.append(k)
                continue
            for ix in range(ix0, ix1 + 1):
                for iy in range(iy0, iy1 + 1):
                    self.cel.setdefault((ix, iy), []).append(k)

    def perto(self, p):
        return list(self.cel.get((int(p[0] // self.cx), int(p[1] // self.cy)), ())) + self.grandes

    def menor_que_contem(self, p):
        melhor = None
        for k in self.perto(p):
            r = self.rets[k]
            if r[0] <= p[0] <= r[2] and r[1] <= p[1] <= r[3]:
                a = (r[2] - r[0]) * (r[3] - r[1])
                if melhor is None or a < melhor[0]:
                    melhor = (a, k)
        return None if melhor is None else melhor[1]


def volumes_por_secoes(molduras, titulos, hachuras, pontos=(), fator=1.0) -> dict:
    """O volume de corte e de aterro pela semi-soma das seções transversais.

    `molduras`: [(x0, y0, x1, y1)] dos retângulos do desenho. `titulos`: [(x, y,
    inteiro, fração)] dos textos de posição. `hachuras`: [('corte' | 'aterro',
    cx, cy, área na unidade do desenho²)]. `pontos`: [(x, y, distância escrita
    em m, cota escrita em m)] dos rótulos de ponto. `fator`: metros por unidade.

    Cada hachura vai pra MENOR moldura que contém o centro dela; cada título,
    pra moldura mais perto (a até `TITULO_ATE` × a altura), e moldura com duas
    posições diferentes sai. Moldura que a hachura cobre inteira é
    amostra de legenda (`amostras`) e não conta. A posição que aparece em duas
    molduras (`repetidas`) entra pelo meio das duas áreas, e o quanto isso pode
    mexer no volume vai em `incerteza_corte_m3` e `incerteza_aterro_m3`. Seção sem hachura (terreno no greide) entra com
    área zero quando tem o tamanho das outras; moldura com hachura e sem título
    é contada em `sem_titulo` e fica fora. A escala de cada seção sai dos
    `pontos` dentro dela (ver `_inclinacao_mediana`): com prova, a área é a
    desenhada ÷ (escala horizontal × vertical); sem prova, a desenhada × fator²
    e a seção conta como não provada. Intervalo maior que `SALTO` × o passo
    mais comum não é integrado (`saltos`).

    Devolve {} com menos de `MIN_SECOES` seções; senão o registro."""
    uf = float(fator or 0) or 1.0
    rets = []
    # 🩸 31/12 (arquivo real, job ba56dfbd): a moldura de cada seção vinha
    # desenhada DUAS vezes, uma em cima da outra, em dois layers. O título ficava
    # à mesma distância das duas — "entre duas molduras" — e nenhuma seção ganhava
    # posição. Molduras coincidentes são uma só.
    vistas = set()
    for r in molduras or ():
        try:
            x0, y0, x1, y1 = (float(v) for v in r[:4])
        except (TypeError, ValueError):
            continue
        chave = (round(x0, 2), round(y0, 2), round(x1, 2), round(y1, 2))
        if x1 > x0 and y1 > y0 and chave not in vistas:
            vistas.add(chave)
            rets.append((x0, y0, x1, y1))
    if len(rets) < MIN_SECOES or not titulos or not hachuras:
        return {}
    grade = _Grade(rets)
    if len(grade.grandes) * (len(hachuras) + len(titulos) + len(pontos or ())) > MAX_CONTAS:
        return {}                                      # caro demais: desiste
    areas: dict = {}
    n_da_moldura: dict = {}
    n_dentro = fora = amostras = 0
    for h in hachuras:
        try:
            tipo, cx, cy, a = str(h[0]), float(h[1]), float(h[2]), float(h[3])
        except (TypeError, ValueError, IndexError):
            continue
        if tipo not in ("corte", "aterro") or a <= 0:
            continue
        k = grade.menor_que_contem((cx, cy))
        if k is None:
            fora += 1
            continue
        n_dentro += 1
        n_da_moldura[k] = n_da_moldura.get(k, 0) + 1
        reg = areas.setdefault(k, {"corte": 0.0, "aterro": 0.0})
        reg[tipo] += a
    # 🩸 31/12 (arquivo real, job ba56dfbd): o quadradinho da LEGENDA ("corte",
    # "aterro") é uma moldura com hachura e sem posição — contava como seção sem
    # título. A hachura da legenda cobre a moldura inteira; a de seção, nunca.
    for k in list(areas):
        r = rets[k]
        if areas[k]["corte"] + areas[k]["aterro"] >= AMOSTRA_COBRE * (r[2] - r[0]) * (r[3] - r[1]):
            amostras += 1
            n_dentro -= n_da_moldura.get(k, 0)
            del areas[k]
    if len(areas) < MIN_SECOES:
        return {}
    larg = _mediana([rets[k][2] - rets[k][0] for k in areas])
    alt = _mediana([rets[k][3] - rets[k][1] for k in areas])

    def _do_tamanho(k):
        r = rets[k]
        return (abs((r[2] - r[0]) - larg) <= 0.05 * larg
                and abs((r[3] - r[1]) - alt) <= 0.05 * alt)

    posicoes: dict = {}
    for t in titulos:
        try:
            p, a, b = (float(t[0]), float(t[1])), int(t[2]), float(t[3])
        except (TypeError, ValueError, IndexError):
            continue
        cands = []
        for k in grade.perto(p):
            if k not in areas and not _do_tamanho(k):
                continue
            r = rets[k]
            d = _dist_ponto_retangulo(p, r)
            if d <= TITULO_ATE * (r[3] - r[1]):
                cands.append((d, (r[2] - r[0]) * (r[3] - r[1]), k))
        if not cands:
            continue
        cands.sort()
        d1, _a1, k1 = cands[0]
        if len(cands) > 1 and cands[1][0] > 0 and cands[1][0] < RAZAO_TITULO * d1 + 1e-9:
            continue                                   # entre duas molduras
        posicoes.setdefault(k1, set()).add((a, b))
    duplo = sum(1 for v in posicoes.values() if len(v) > 1)
    unicas = {k: next(iter(v)) for k, v in posicoes.items() if len(v) == 1}
    em_km = bool(unicas) and max(b for _a, b in unicas.values()) >= 20.0
    formato = "km" if em_km else "estaca"
    secoes = {k: a * (1000.0 if em_km else 20.0) + b for k, (a, b) in unicas.items()}
    sem_titulo = sum(1 for k in areas if k not in posicoes)
    if len(secoes) < MIN_SECOES:
        return {}
    # a escala de cada seção, pelos rótulos de ponto
    por_secao: dict = {}
    for q in pontos or ():
        try:
            x, y, dist, cota = (float(v) for v in q[:4])
        except (TypeError, ValueError):
            continue
        k = grade.menor_que_contem((x, y))
        if k in secoes and len(por_secao.setdefault(k, [])) < MAX_PONTOS_POR_SECAO:
            por_secao[k].append((x, y, dist, cota))
    por_pos: dict = {}
    esc_h, esc_v = [], []
    for k, pos_m in secoes.items():
        reg = areas.get(k) or {"corte": 0.0, "aterro": 0.0}
        pts = por_secao.get(k) or []
        sh = _inclinacao_mediana([(p[2], p[0]) for p in pts], MIN_DELTA_DIST_M)
        sv = _inclinacao_mediana([(p[3], p[1]) for p in pts], MIN_DELTA_COTA_M)
        provada = bool(sh and sv and sh > 0 and sv > 0)
        if provada:
            div = sh * sv
            esc_h.append(sh * uf)
            esc_v.append(sv * uf)
        else:
            div = 1.0 / (uf * uf)
        por_pos.setdefault(pos_m, []).append((reg["corte"] / div, reg["aterro"] / div, provada))
    # 🩸 31/12 (arquivo real, job ba56dfbd): a primeira e a última seção vinham
    # desenhadas DUAS vezes, com áreas diferentes, e nada no desenho diz qual
    # vale. A posição repetida entra pelo MEIO das duas áreas, e a meia diferença
    # é integrada à parte: é o quanto o volume pode variar (`incerteza_*_m3`).
    linhas = []
    provadas = 0
    for pos_m, v in por_pos.items():
        cs, ats = [x[0] for x in v], [x[1] for x in v]
        linhas.append((pos_m, (min(cs) + max(cs)) / 2.0, (min(ats) + max(ats)) / 2.0,
                       (max(cs) - min(cs)) / 2.0, (max(ats) - min(ats)) / 2.0))
        provadas += all(x[2] for x in v)
    linhas.sort()
    repetidas = len(secoes) - len(linhas)
    passos = Counter(round(q[0] - p[0], 1) for p, q in zip(linhas, linhas[1:]) if q[0] - p[0] > 0.05)
    passo = passos.most_common(1)[0][0] if passos else 0.0
    v_corte = v_aterro = extensao = inc_corte = inc_aterro = 0.0
    saltos = 0
    for p, q in zip(linhas, linhas[1:]):
        d = q[0] - p[0]
        if d <= 0:
            continue
        if passo and d > SALTO * passo:
            saltos += 1
            continue
        extensao += d
        v_corte += (p[1] + q[1]) / 2.0 * d
        v_aterro += (p[2] + q[2]) / 2.0 * d
        inc_corte += (p[3] + q[3]) / 2.0 * d
        inc_aterro += (p[4] + q[4]) / 2.0 * d
    return {
        "secoes": len(linhas), "provadas": provadas, "formato": formato,
        "inicio_m": round(linhas[0][0], 2), "fim_m": round(linhas[-1][0], 2),
        "extensao_m": round(extensao, 2), "passo_m": passo, "saltos": saltos,
        "corte_m2": round(sum(x[1] for x in linhas), 2),
        "aterro_m2": round(sum(x[2] for x in linhas), 2),
        "corte_m3": round(v_corte, 1), "aterro_m3": round(v_aterro, 1),
        "hachuras": n_dentro, "fora": fora, "amostras": amostras,
        "titulo_duplo": duplo, "sem_titulo": sem_titulo, "repetidas": repetidas,
        "incerteza_corte_m3": round(inc_corte, 1), "incerteza_aterro_m3": round(inc_aterro, 1),
        "escala_h": round(_mediana(esc_h), 4) if esc_h else None,
        "escala_v": round(_mediana(esc_v), 4) if esc_v else None,
    }


def _retangulos_de_linhas(linhas) -> list:
    """Os retângulos desenhados com 4 LINHAS soltas (a moldura de cada seção):
    grupos de exatamente 4 linhas, ligadas pelas pontas, 2 deitadas e 2 em pé,
    fechando a caixa do grupo."""
    pai: dict = {}

    def raiz(a):
        while pai.setdefault(a, a) != a:
            pai[a] = pai[pai[a]]
            a = pai[a]
        return a

    chaves = []
    for x0, y0, x1, y1 in linhas:
        a, b = (round(x0, 2), round(y0, 2)), (round(x1, 2), round(y1, 2))
        chaves.append((a, b))
        pai[raiz(a)] = raiz(b)
    grupos: dict = {}
    for (a, b), lin in zip(chaves, linhas):
        grupos.setdefault(raiz(a), []).append((a, b, lin))
    out = []
    for g in grupos.values():
        if len(g) != 4:
            continue
        xs = [v for a, b, _l in g for v in (a[0], b[0])]
        ys = [v for a, b, _l in g for v in (a[1], b[1])]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        if x1 <= x0 or y1 <= y0:
            continue
        cantos = {(x0, y0), (x1, y0), (x1, y1), (x0, y1)}
        if all(a in cantos and b in cantos for a, b, _l in g):
            deitadas = sum(1 for a, b, _l in g if a[1] == b[1] and a[0] != b[0])
            em_pe = sum(1 for a, b, _l in g if a[0] == b[0] and a[1] != b[1])
            if deitadas == 2 and em_pe == 2:
                out.append((x0, y0, x1, y1))
    return out


def _texto_e_posicao(e):
    """(texto, x, y, altura) de um TEXT ou MTEXT, ou None."""
    try:
        if e.dxftype() == "MTEXT":
            try:
                s = e.plain_text(split=False)
            except Exception:
                s = str(e.text or "")
            alt = float(e.dxf.get("char_height", 0) or 0)
        else:
            s = str(e.dxf.text or "")
            alt = float(e.dxf.get("height", 0) or 0)
        return s, float(e.dxf.insert.x), float(e.dxf.insert.y), alt
    except Exception:
        return None


def area_e_caixa_da_hachura(entity) -> tuple:
    """(área, (x0, y0, x1, y1)) de uma hachura, na unidade do desenho, pela
    regra PAR-ÍMPAR dos contornos: duas ilhas somam, o furo desconta — qualquer
    que seja o sentido em que cada contorno foi desenhado. (0.0, ()) quando a
    geometria não lê.

    🪤 Por que não a área do extrator: ela soma os contornos COM SINAL (o furo
    desenhado no mesmo sentido do contorno entra somando; duas ilhas em sentidos
    opostos se descontam). A hachura de seção transversal tem em média mais de
    dois contornos — o corte dos dois lados da pista numa hachura só."""
    from ezdxf import path as ezdxf_path
    from shapely.geometry import Polygon
    pr = ezdxf_path.make_path(entity)
    subs = list(pr.sub_paths()) if getattr(pr, "has_sub_paths", False) else [pr]
    soma = None
    for sp in subs:
        pts = [(v.x, v.y) for v in sp.flattening(0.01)]
        if len(pts) < 3:
            continue
        g = Polygon(pts)
        if not g.is_valid:
            g = g.buffer(0)
        if g.is_empty:
            continue
        soma = g if soma is None else soma.symmetric_difference(g)
    if soma is None or soma.is_empty:
        return 0.0, ()
    return float(soma.area), tuple(soma.bounds)


def secoes_do_modelo(msp, fator, area_da_hachura=None, caixa_da_hachura=None) -> dict:
    """Lê do modelo o que `volumes_por_secoes` precisa e devolve o registro dela
    ({} quando o arquivo não é folha de seções). `area_da_hachura` e
    `caixa_da_hachura` (as do extrator) só entram quando
    `area_e_caixa_da_hachura` não consegue ler a hachura.

    A ordem é a do custo: primeiro só o LAYER das hachuras (sem 3 em layer de
    corte ou de aterro, nada mais é lido — é o caso de quase todo arquivo);
    depois os títulos; a geometria das hachuras e as linhas ficam por último."""
    hach_ent = []
    for e in msp.query("HATCH"):
        try:
            tipo = tipo_de_terraplenagem(e.dxf.layer)
        except Exception:
            continue
        if tipo:
            hach_ent.append((tipo, e))
            if len(hach_ent) >= MAX_HACHURAS:
                break
    if len(hach_ent) < MIN_SECOES:
        return {}
    titulos, rot_pt = [], []
    layers_de_ponto = set()
    for e in msp.query("TEXT MTEXT"):
        tx = _texto_e_posicao(e)
        if not tx:
            continue
        s, x, y, alt = tx
        pos = posicao_da_secao(s)
        if pos:
            titulos.append((x, y, pos[0], pos[1]))
            continue
        m = _RE_DIST_COTA.search(" ".join(s.split()))
        if m:
            dist, cota = _num(m.group(1)), _num(m.group(2))
            if dist is not None and cota is not None:
                rot_pt.append((x, y, dist, cota, alt))
                layers_de_ponto.add(e.dxf.layer)
    if len(titulos) < MIN_SECOES:
        return {}
    hach = []
    for tipo, e in hach_ent:
        try:
            try:
                a, bb = area_e_caixa_da_hachura(e)
            except Exception:
                a, bb = 0.0, ()
            if not (a > 0 and len(bb) == 4) and area_da_hachura and caixa_da_hachura:
                a, bb = float(area_da_hachura(e) or 0), caixa_da_hachura(e)
            if a > 0 and bb and len(bb) == 4:
                hach.append((tipo, (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0, a))
        except Exception:
            continue
    if len(hach) < MIN_SECOES:
        return {}
    # a linha de chamada pode estar num layer irmão do texto ("X" e "X-TXT")
    nomes_pt = {str(n).lower() for n in layers_de_ponto}

    def _layer_de_chamada(nome):
        n = str(nome).lower()
        return any(n.startswith(m) or m.startswith(n) for m in nomes_pt)

    por_layer: dict = {}
    chamadas = []
    n = 0
    for e in msp.query("LINE"):
        n += 1
        if n > MAX_LINHAS:
            break
        try:
            x0, y0, x1, y1 = e.dxf.start.x, e.dxf.start.y, e.dxf.end.x, e.dxf.end.y
        except Exception:
            continue
        if nomes_pt and _layer_de_chamada(e.dxf.layer):
            chamadas.append((x0, y0, x1, y1))
        if (abs(x0 - x1) <= 1e-6) != (abs(y0 - y1) <= 1e-6):   # deitada ou em pé (não ponto)
            por_layer.setdefault(e.dxf.layer, []).append((x0, y0, x1, y1))
    molduras = []
    for ls in por_layer.values():
        molduras.extend(_retangulos_de_linhas(ls))
    for e in msp.query("LWPOLYLINE"):
        try:
            pts = [(round(p[0], 3), round(p[1], 3)) for p in e.get_points("xy")]
            if len(pts) == 5 and pts[0] == pts[-1]:
                pts = pts[:4]
            elif not (len(pts) == 4 and e.closed):
                continue
            xs, ys = sorted({p[0] for p in pts}), sorted({p[1] for p in pts})
            if len(pts) == 4 and len(xs) == 2 and len(ys) == 2 and len(set(pts)) == 4:
                molduras.append((xs[0], ys[0], xs[1], ys[1]))
        except Exception:
            continue
    # o ponto de cada rótulo "DIST/COTA": a outra ponta da linha de chamada que
    # começa junto do texto
    pontos = []
    if rot_pt and chamadas:
        # até 6 alturas de letra do texto — ou 4% da largura da moldura, quando
        # a letra é miúda perto do desenho
        alt = _mediana([r[4] for r in rot_pt if r[4] > 0]) or 0.0
        larg = _mediana([m[2] - m[0] for m in molduras]) or 0.0
        raio = max(6.0 * alt, 0.04 * larg) or 2.0
        cel: dict = {}
        for x0, y0, x1, y1 in chamadas:
            for p, q in (((x0, y0), (x1, y1)), ((x1, y1), (x0, y0))):
                cel.setdefault((int(p[0] // raio), int(p[1] // raio)), []).append((p, q))
        for x, y, dist, cota, _alt in rot_pt:
            melhor = None
            ix, iy = int(x // raio), int(y // raio)
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    for p, q in cel.get((ix + dx, iy + dy), ()):
                        d = math.hypot(p[0] - x, p[1] - y)
                        if d <= raio and (melhor is None or d < melhor[0]):
                            melhor = (d, q)
            if melhor is not None:
                pontos.append((melhor[1][0], melhor[1][1], dist, cota))
    reg = volumes_por_secoes(molduras, titulos, hach, pontos, fator)
    # 🩸 31/12: no arquivo real a leitura desistia CALADA (sem registro, sem log)
    # e só baixando o arquivo deu pra saber por quê. O arquivo que tem hachura de
    # corte ou de aterro E título de posição e mesmo assim não fechou deixa dito
    # com quantas peças ficou.
    return reg or {"desistiu": 1, "hachuras": len(hach), "titulos": len(titulos),
                   "molduras": len(molduras), "pontos": len(pontos)}


#: 31/12: até quanto a incerteza das seções repetidas pode pesar num volume pra
#: ele ainda PROVAR o selo — a mesma folga com que a chave do selo aceita que a
#: linha e a medição são o mesmo número (`engine_rules._bate`, 0,5%). Entre isto
#: e `TOL_REPETIDA` o volume entra no prompt, mas fica estimado.
TOL_SELO_DO_VOLUME = 0.005


def _volume_que_fecha(reg):
    """(n, corte, aterro, repetidas, incerteza do corte, incerteza do aterro) do
    registro em que a leitura FECHA, ou None: todas as seções provadas, nenhuma
    faltando no meio, nenhuma moldura com hachura sem posição (sem título, ou
    com dois) e a mesma posição em duas molduras sem mexer no volume mais que
    `TOL_REPETIDA`."""
    r = dict(reg or {})
    n = int(r.get("secoes") or 0)
    if (n < MIN_SECOES or int(r.get("provadas") or 0) != n or int(r.get("saltos") or 0)
            or int(r.get("sem_titulo") or 0) or int(r.get("titulo_duplo") or 0)):
        return None
    corte, aterro = float(r.get("corte_m3") or 0), float(r.get("aterro_m3") or 0)
    rep = int(r.get("repetidas") or 0)
    ic = ia = 0.0
    if rep:
        if "incerteza_corte_m3" not in r or "incerteza_aterro_m3" not in r:
            return None
        ic, ia = float(r["incerteza_corte_m3"] or 0), float(r["incerteza_aterro_m3"] or 0)
        if ic > TOL_REPETIDA * corte or ia > TOL_REPETIDA * aterro:
            return None
    return n, corte, aterro, rep, ic, ia


def frase_da_prova_do_volume(tipo, m3, secoes, incerteza=0.0, repetidas=0) -> str:
    """A observação que a linha de corte (ou a de aterro) leva quando o volume
    pode ganhar o selo (chave VOLUME_DAS_SECOES_LEVA_SELO).

    🩸 31/12 (avaliações no arquivo real, job ba56dfbd): com as palavras dela a
    IA escreveu "margem de variação ± N m³ por seções duplicadas" e citou o
    layer do eixo nas duas linhas — "duplicadas" é palavra que a chave do selo
    lê como dúvida do número, e o layer repetido fez a regra da sobreposição
    acusar o aterro de duplicar o corte. A frase vai PRONTA: sem layer, e a
    folga das seções repetidas dita sem palavra de dúvida."""
    extra = ""
    if int(repetidas or 0) and float(incerteza or 0) > 0:
        extra = "; ± %.0f m³, %d seção(ões) desenhada(s) duas vezes" % (
            float(incerteza), int(repetidas))
    return "Fonte: volume pelas seções transversais, %s = %.0f m³ (%d seções%s)" % (
        str(tipo).upper(), float(m3), int(secoes), extra)


def provas_do_volume_por_secoes(reg) -> list:
    """[(tipo, m³, detalhe)] — os volumes que PROVAM o selo de uma linha em m³:
    a leitura ligada, fechada (`_volume_que_fecha`) e com a incerteza das seções
    repetidas dentro de `TOL_SELO_DO_VOLUME`. `tipo` é "corte" ou "aterro";
    volume zero não prova nada. [] em qualquer outro caso."""
    r = dict(reg or {})
    if not r.get("liga"):
        return []
    f = _volume_que_fecha(r)
    if not f:
        return []
    n, corte, aterro, rep, ic, ia = f
    out = []
    for tipo, v, inc in (("corte", corte, ic), ("aterro", aterro, ia)):
        if v <= 0 or inc > TOL_SELO_DO_VOLUME * v:
            continue
        det = "%d seções" % n
        if rep and inc > 0:
            det += "; ± %.0f m³" % inc
        out.append((tipo, round(v, 1), det))
    return out


def linhas_do_volume_por_secoes(reg) -> list:
    """A seção do prompt (só com a chave ligada), ou [] quando a leitura não
    fecha (`_volume_que_fecha`).

    31/12: com `selo` no registro (chave VOLUME_DAS_SECOES_LEVA_SELO, lida no
    filho como `liga`), cada volume que prova o selo leva a observação PRONTA
    (`frase_da_prova_do_volume`); a ressalva das seções repetidas só fica no
    resumo quando algum volume não prova. Sem `selo` o texto é o de sempre."""
    f = _volume_que_fecha(reg)
    if not f:
        return []
    n, corte, aterro, rep, ic, ia = f
    r = dict(reg or {})
    ressalva = ""
    if rep and (ic > 0 or ia > 0):
        ressalva = (" (%d seção(ões) aparecem duas vezes no desenho, com áreas diferentes; os "
                    "volumes usam o meio das duas e podem variar ± %.0f m³ no corte e ± %.0f "
                    "m³ no aterro)" % (rep, ic, ia))
    prontas = []
    if r.get("selo"):
        provas = provas_do_volume_por_secoes(dict(r, liga=1))
        inc = {"corte": ic, "aterro": ia}
        for tipo, v, _det in provas:
            prontas.append(
                "  → observação da linha de %s, copiada como está, sem citar layer, sem mudar o "
                "número e sem acrescentar ressalva: \"%s\"" % (
                    tipo.upper(), frase_da_prova_do_volume(tipo, v, n, inc[tipo], rep)))
        if len(provas) == sum(1 for v in (corte, aterro) if v > 0):
            ressalva = ""
    return [
        "VOLUME DE TERRAPLENAGEM PELAS SEÇÕES TRANSVERSAIS (área de corte e de aterro de cada "
        "seção × distância entre seções, pela semi-soma; a escala de cada seção foi conferida "
        "pelos rótulos de distância e cota dos pontos):",
        "  %d seções em %.2f m: CORTE = %.0f m³; ATERRO = %.0f m³%s" % (
            n, float(r.get("extensao_m") or 0), corte, aterro, ressalva),
        "  → use estes dois volumes como MEDIDOS, em linhas separadas de corte e de aterro; não "
        "estime o volume por área média × extensão.",
    ] + prontas
