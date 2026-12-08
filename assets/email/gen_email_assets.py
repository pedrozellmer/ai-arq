# -*- coding: utf-8 -*-
"""Gera as imagens do e-mail de boas-vindas (02/08/2026).

Rode da raiz do repo:  python assets/email/gen_email_assets.py
Saída: assets/email/*.png (deploy do Pages serve em ai.arq.br/assets/email/).
O deploy varre .py do _site — este script pode viver no repo sem ir pro ar.

Identidade: Indigo #4F46E5 · Cyan #22D3EE · Slate #0F172A · Montserrat.
Regra dura nº1 nas artes: linhas BRANCAS = medido, LARANJA = estimativa.
Imagens @2x da largura de exibição (~460px no card → 920-1200px).
"""

from PIL import Image, ImageDraw, ImageFont

FONTS = "backend/assets/fonts"
OUT = "assets/email"

INDIGO = (79, 70, 229)
CYAN = (34, 211, 238)
SLATE = (15, 23, 42)
CINZA_TXT = (71, 85, 105)
CINZA_CLARO = (226, 232, 240)
LARANJA_BG = (255, 214, 153)
LARANJA_TX = (180, 91, 9)
VERDE = (21, 128, 61)
BRANCO = (255, 255, 255)
FUNDO_CLARO = (248, 250, 252)
VERMELHO = (185, 28, 28)
VIOLETA = (124, 58, 237)


def F(nome, tam):
    return ImageFont.truetype(f"{FONTS}/Montserrat-{nome}.ttf", tam)


def check(d, x, y, cor=VERDE, t=4, s_=11):
    # ✓ desenhado na mão — Montserrat não tem o glifo (virava tofu)
    d.line((x, y + s_ // 2, x + s_ // 2, y + s_), fill=cor, width=t)
    d.line((x + s_ // 2, y + s_, x + s_ + s_ // 2, y - 2), fill=cor, width=t)


def warn(d, x, y, r=12):
    # círculo laranja com ! central
    d.ellipse((x, y, x + 2 * r, y + 2 * r), fill=(245, 158, 11))
    d.rectangle((x + r - 2, y + 5, x + r + 2, y + r + 3), fill=BRANCO)
    d.ellipse((x + r - 3, y + r + 7, x + r + 3, y + r + 13), fill=BRANCO)


def gradiente_h(draw, x0, y0, x1, y1, c0, c1):
    w = max(1, x1 - x0)
    for i in range(w):
        t = i / w
        c = tuple(int(c0[k] + (c1[k] - c0[k]) * t) for k in range(3))
        draw.line([(x0 + i, y0), (x0 + i, y1)], fill=c)


def rr(draw, box, r, **kw):
    draw.rounded_rectangle(box, radius=r, **kw)


# ── HERO: planilha medida saindo do CAD ─────────────────────────
def hero():
    W, H = 1200, 660
    img = Image.new("RGB", (W, H), SLATE)
    d = ImageDraw.Draw(img)
    gradiente_h(d, 0, 0, W, 10, INDIGO, CYAN)
    d.text((70, 64), "Seu CAD vira", font=F("Bold", 58), fill=BRANCO)
    d.text((70, 134), "planilha medida", font=F("Bold", 58), fill=(167, 175, 255))
    d.text((70, 224), "Quantitativo por disciplina, em minutos —", font=F("Regular", 30), fill=(203, 213, 225))
    d.text((70, 264), "medido da geometria do seu arquivo.", font=F("Regular", 30), fill=(203, 213, 225))

    # Mock de planilha: 3 linhas medidas (brancas) + 2 estimativas (laranja)
    px, py, pw = 70, 340, W - 140
    rr(d, (px, py, px + pw, py + 252), 18, fill=BRANCO)
    rr(d, (px, py, px + pw, py + 46), 18, fill=(238, 242, 255))
    d.rectangle((px, py + 24, px + pw, py + 46), fill=(238, 242, 255))
    d.text((px + 24, py + 12), "Item", font=F("SemiBold", 22), fill=SLATE)
    d.text((px + pw - 330, py + 12), "Qtd", font=F("SemiBold", 22), fill=SLATE)
    d.text((px + pw - 180, py + 12), "Origem", font=F("SemiBold", 22), fill=SLATE)
    linhas = [
        ("Alvenaria de vedação 14 cm", "128,4 m²", "medido", True),
        ("Piso porcelanato 60×60", "86,2 m²", "medido", True),
        ("Porta de madeira 80×210", "12 un", "medido", True),
        ("Luminária de embutir", "34 un", "estimativa", False),
        ("Pintura látex 2 demãos", "213 m²", "estimativa", False),
    ]
    y = py + 46
    for txt, qtd, origem, medido in linhas:
        alt = 38
        if not medido:
            d.rectangle((px + 1, y, px + pw - 1, y + alt), fill=(255, 247, 237))
        d.text((px + 24, y + 7), txt, font=F("Regular", 21), fill=CINZA_TXT)
        d.text((px + pw - 330, y + 7), qtd, font=F("SemiBold", 21), fill=SLATE)
        if medido:
            check(d, px + pw - 180, y + 12, t=4, s_=10)
            d.text((px + pw - 150, y + 7), origem, font=F("SemiBold", 20), fill=VERDE)
        else:
            warn(d, px + pw - 182, y + 7, r=11)
            d.text((px + pw - 150, y + 7), origem, font=F("SemiBold", 20), fill=LARANJA_TX)
        y += alt
        d.line((px + 16, y, px + pw - 16, y), fill=CINZA_CLARO, width=1)
    img.save(f"{OUT}/welcome-hero.png", optimize=True)


# ── CRONOGRAMA: mini Gantt + curva S ────────────────────────────
def cronograma():
    W, H = 1200, 430
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (8, 145, 178), CYAN)
    # Barras do Gantt (esquerda)
    cores = [INDIGO, (8, 145, 178), (16, 185, 129), (245, 158, 11), VIOLETA]
    labels = ["Estrutura", "Alvenaria", "Elétrica", "Revestimentos", "Pintura"]
    y = 78
    for i, (c, lb) in enumerate(zip(cores, labels)):
        d.text((64, y + 2), lb, font=F("Medium", 22), fill=CINZA_TXT)
        x0 = 280 + i * 55
        rr(d, (x0, y, x0 + 190 - i * 12, y + 26), 8, fill=c)
        y += 62
    # Curva S (direita)
    cx, cy, cw, ch = 720, 70, 400, 290
    d.line((cx, cy + ch, cx + cw, cy + ch), fill=CINZA_CLARO, width=3)
    d.line((cx, cy, cx, cy + ch), fill=CINZA_CLARO, width=3)
    pts = []
    import math
    for i in range(41):
        t = i / 40
        v = 1 / (1 + math.exp(-8 * (t - 0.5)))
        pts.append((cx + t * cw, cy + ch - v * (ch - 16)))
    d.line(pts, fill=INDIGO, width=6, joint="curve")
    d.text((cx + 130, cy + ch + 10), "curva de avanço", font=F("Medium", 20), fill=CINZA_TXT)
    img.save(f"{OUT}/welcome-cronograma.png", optimize=True)


# ── MEMORIAL: página com carimbo e [A PREENCHER] ────────────────
def memorial():
    W, H = 1200, 430
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, VIOLETA, (139, 92, 246))
    # Página do documento
    px, py, pw, ph = 90, 70, 480, 300
    rr(d, (px, py, px + pw, py + ph), 10, fill=BRANCO, outline=(203, 213, 225), width=2)
    d.text((px + 30, py + 22), "MEMORIAL DESCRITIVO", font=F("Bold", 26), fill=SLATE)
    for i, wl in enumerate([380, 420, 340, 400, 300]):
        d.rectangle((px + 30, py + 78 + i * 30, px + 30 + wl, py + 90 + i * 30), fill=CINZA_CLARO)
    rr(d, (px + 30, py + 236, px + 410, py + 272), 8, fill=(255, 247, 237), outline=(253, 186, 116), width=2)
    d.text((px + 44, py + 242), "[A PREENCHER pelo RT]", font=F("SemiBold", 22), fill=LARANJA_TX)
    # Carimbo RASCUNHO
    stamp = Image.new("RGBA", (330, 90), (0, 0, 0, 0))
    sd = ImageDraw.Draw(stamp)
    rr(sd, (4, 4, 326, 86), 14, outline=VERMELHO + (230,), width=6)
    sd.text((38, 26), "RASCUNHO", font=F("Bold", 38), fill=VERMELHO + (230,))
    stamp = stamp.rotate(9, expand=True, resample=Image.BICUBIC)
    img.paste(stamp, (300, 205), stamp)
    # Texto à direita
    d.text((660, 120), "Escrito a partir dos", font=F("Medium", 30), fill=CINZA_TXT)
    d.text((660, 162), "itens medidos do", font=F("Medium", 30), fill=CINZA_TXT)
    d.text((660, 204), "seu projeto.", font=F("Medium", 30), fill=CINZA_TXT)
    d.text((660, 262), "Editável na tela ·", font=F("SemiBold", 28), fill=VIOLETA)
    d.text((660, 300), "sai em Word ou PDF", font=F("SemiBold", 28), fill=VIOLETA)
    img.save(f"{OUT}/welcome-memorial.png", optimize=True)


# ── COMPARATIVO: cotações lado a lado ───────────────────────────
def comparativo():
    W, H = 1200, 430
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (5, 150, 105), (52, 211, 153))
    base_y = 330
    forn = [("Fornecedor A", 200, (148, 163, 184)), ("Fornecedor B", 150, (16, 185, 129)),
            ("Fornecedor C", 235, (148, 163, 184))]
    x = 120
    for nome, alt, cor in forn:
        rr(d, (x, base_y - alt, x + 150, base_y), 10, fill=cor)
        d.text((x + 8, base_y + 14), nome, font=F("Medium", 22), fill=CINZA_TXT)
        if cor == (16, 185, 129):
            check(d, x + 58, base_y - alt - 46, t=6, s_=18)
        x += 240
    d.text((830, 130), "Cotações lado a lado,", font=F("Medium", 28), fill=CINZA_TXT)
    d.text((830, 170), "comparação justa", font=F("Medium", 28), fill=CINZA_TXT)
    d.text((830, 210), "(itens pareados) e", font=F("Medium", 28), fill=CINZA_TXT)
    d.text((830, 250), "quem esqueceu o quê.", font=F("Medium", 28), fill=CINZA_TXT)
    img.save(f"{OUT}/welcome-comparativo.png", optimize=True)




# ── PLANILHA PRONTA: check + planilha saindo ────────────────────
def pronta():
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (5, 150, 105), (52, 211, 153))
    # círculo com check grande
    d.ellipse((80, 110, 220, 250), fill=(220, 252, 231))
    check(d, 118, 168, cor=VERDE, t=12, s_=40)
    d.text((280, 120), "Planilha pronta", font=F("Bold", 44), fill=SLATE)
    d.text((280, 185), "Quantitativo por disciplina, com cada item", font=F("Regular", 26), fill=CINZA_TXT)
    d.text((280, 222), "rotulado: medido ou estimativa.", font=F("Regular", 26), fill=CINZA_TXT)
    img.save(f"{OUT}/pronta-hero.png", optimize=True)


# ── FALHA: arquivo com aviso + caminho DXF ──────────────────────
def falha():
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (245, 158, 11), (253, 186, 116))
    # arquivo com aviso
    rr(d, (110, 80, 330, 300), 14, fill=FUNDO_CLARO, outline=(203, 213, 225), width=3)
    d.text((140, 108), "DWG", font=F("Bold", 40), fill=(148, 163, 184))
    warn(d, 250, 200, r=34)
    # seta
    d.line((380, 190, 520, 190), fill=CINZA_TXT, width=8)
    d.polygon([(520, 172), (556, 190), (520, 208)], fill=CINZA_TXT)
    # destino DXF
    rr(d, (600, 80, 820, 300), 14, fill=(238, 242, 255), outline=INDIGO, width=3)
    d.text((640, 108), "DXF", font=F("Bold", 40), fill=INDIGO)
    check(d, 680, 210, cor=VERDE, t=9, s_=28)
    d.text((870, 150), "Um ajuste no", font=F("Medium", 30), fill=CINZA_TXT)
    d.text((870, 192), "arquivo resolve —", font=F("Medium", 30), fill=CINZA_TXT)
    d.text((870, 234), "te mostramos como.", font=F("Medium", 30), fill=CINZA_TXT)
    img.save(f"{OUT}/falha-arquivo.png", optimize=True)


# ── CHECK-IN: gantt com avanço parcial ──────────────────────────
def checkin():
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (8, 145, 178), CYAN)
    dados = [("Estrutura", 1.0, INDIGO), ("Alvenaria", 0.7, (8, 145, 178)),
             ("Elétrica", 0.35, (16, 185, 129)), ("Revestimentos", 0.0, (245, 158, 11))]
    y = 78
    for lb, prog, cor in dados:
        d.text((64, y + 2), lb, font=F("Medium", 22), fill=CINZA_TXT)
        x0, larg = 300, 560
        rr(d, (x0, y, x0 + larg, y + 28), 9, fill=(237, 242, 247))
        if prog > 0:
            rr(d, (x0, y, x0 + int(larg * prog), y + 28), 9, fill=cor)
        pct = f"{int(prog * 100)}%"
        d.text((x0 + larg + 24, y + 2), pct, font=F("SemiBold", 22),
               fill=VERDE if prog == 1 else CINZA_TXT)
        y += 62
    d.text((950, 140), "% executado", font=F("Medium", 24), fill=CINZA_TXT)
    d.text((950, 175), "em 1 minuto", font=F("Medium", 24), fill=CINZA_TXT)
    img.save(f"{OUT}/checkin-gantt.png", optimize=True)


# ── CALIBRAÇÃO: correção laranja → verde ────────────────────────
def calibracao():
    W, H = 1200, 320
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, INDIGO, CYAN)
    # antes (estimativa laranja)
    rr(d, (90, 110, 470, 190), 12, fill=(255, 247, 237), outline=(253, 186, 116), width=2)
    d.text((120, 128), "Luminárias", font=F("Medium", 26), fill=CINZA_TXT)
    d.text((320, 128), "34 un", font=F("SemiBold", 26), fill=LARANJA_TX)
    warn(d, 420, 128, r=14)
    # seta
    d.line((500, 150, 590, 150), fill=CINZA_TXT, width=7)
    d.polygon([(590, 134), (622, 150), (590, 166)], fill=CINZA_TXT)
    # depois (corrigido)
    rr(d, (650, 110, 1030, 190), 12, fill=(240, 253, 244), outline=(134, 239, 172), width=2)
    d.text((680, 128), "Luminárias", font=F("Medium", 26), fill=CINZA_TXT)
    d.text((880, 128), "38 un", font=F("SemiBold", 26), fill=VERDE)
    check(d, 980, 138, cor=VERDE, t=6, s_=20)
    d.text((90, 232), "Sua correção afina o motor — o próximo projeto sai medindo melhor.",
           font=F("Medium", 24), fill=CINZA_TXT)
    img.save(f"{OUT}/calibracao-art.png", optimize=True)


# ── Recortes de foto (cada e-mail com uma foto diferente) ───────
def fotos():
    cortes = [
        ("building.jpg", "nudge-foto.jpg", 0.30),
        ("workspace.jpg", "feedback-foto.jpg", 0.30),
        ("interior.jpg", "retorno-foto.jpg", 0.35),
        ("office_modern.jpg", "proximo-foto.jpg", 0.30),
        # 31/08: pesquisa de NPS (relacional, a cada 6 meses). blueprint era a
        # unica foto do acervo ainda sem uso — e prancha combina com a pergunta
        # "voce indicaria a AI.arq?".
        ("blueprint.jpg", "nps-foto.jpg", 0.28),
    ]
    for origem, destino, frac_topo in cortes:
        ph = Image.open(f"backend/assets/photos/{origem}")
        w, h = ph.size
        alvo_w, alvo_h = 1200, 360
        esc = alvo_w / w
        nh = int(h * esc)
        ph = ph.resize((alvo_w, nh), Image.LANCZOS)
        topo = max(0, min(int(nh * frac_topo), nh - alvo_h))
        ph = ph.crop((0, topo, alvo_w, topo + alvo_h))
        ph.save(f"{OUT}/{destino}", quality=80, optimize=True)



# ── FALHA REPROCESSÁVEL: setas circulares "tentar de novo resolve" ──
def falha_retry():
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (245, 158, 11), (16, 185, 129))
    # círculo de setas (retry) — dois arcos com pontas
    cx, cy, r = 230, 190, 85
    d.arc((cx - r, cy - r, cx + r, cy + r), start=300, end=120, fill=INDIGO, width=16)
    d.arc((cx - r, cy - r, cx + r, cy + r), start=130, end=290, fill=INDIGO, width=16)
    import math
    for ang, rot in ((120, 30), (290, 210)):
        a = math.radians(ang)
        px_, py_ = cx + r * math.cos(a), cy - r * math.sin(a)
        b = math.radians(rot)
        pts = [(px_ + 30 * math.cos(b), py_ - 30 * math.sin(b)),
               (px_ + 30 * math.cos(b + 2.4), py_ - 30 * math.sin(b + 2.4)),
               (px_ + 30 * math.cos(b - 2.4), py_ - 30 * math.sin(b - 2.4))]
        d.polygon(pts, fill=INDIGO)
    check(d, cx - 22, cy - 8, cor=VERDE, t=9, s_=28)
    d.text((420, 110), "Foi um tropeço passageiro.", font=F("Bold", 38), fill=SLATE)
    d.text((420, 175), "Reprocessar quase sempre resolve —", font=F("Regular", 28), fill=CINZA_TXT)
    d.text((420, 215), "é um clique, e é grátis.", font=F("Regular", 28), fill=CINZA_TXT)
    img.save(f"{OUT}/falha-retry.png", optimize=True)


# ── NEWSLETTER: banner de cabeçalho ─────────────────────────────
def news_banner():
    W, H = 1120, 280
    img = Image.new("RGB", (W, H), SLATE)
    d = ImageDraw.Draw(img)
    gradiente_h(d, 0, 0, W, 8, INDIGO, CYAN)
    d.text((60, 70), "News do AI.arq", font=F("Bold", 62), fill=BRANCO)
    d.text((60, 158), "Uma vez por mês: uma ideia útil", font=F("Regular", 28), fill=(203, 213, 225))
    d.text((60, 198), "e o que mudou por aqui.", font=F("Regular", 28), fill=(203, 213, 225))
    # mini planilha decorativa à direita
    px, py = 820, 60
    rr(d, (px, py, px + 240, py + 160), 12, fill=BRANCO)
    for i, (larg, laranja) in enumerate([(180, False), (150, False), (190, True), (120, False)]):
        y = py + 22 + i * 34
        if laranja:
            d.rectangle((px + 8, y - 8, px + 232, y + 20), fill=(255, 247, 237))
        d.rectangle((px + 20, y, px + 20 + larg, y + 12), fill=(226, 232, 240) if not laranja else LARANJA_BG)
    img.save(f"{OUT}/news-banner.png", optimize=True)


# ── CONVIDADO: uma conta, dois lugares (24/09/2026) ─────────────
# Quem entrou por convite do Escritório: à esquerda o quadro do projeto da
# equipe, à direita a área própria (CAD → planilha). Sem nome de ninguém.
def convidado():
    W, H = 1200, 400
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, INDIGO, CYAN)
    d.text((64, 58), "Uma conta, dois lugares", font=F("Bold", 40), fill=SLATE)
    # esquerda: o projeto da equipe (quadro de tarefas)
    rr(d, (64, 132, 560, 346), 16, fill=(238, 242, 255))
    d.text((88, 148), "Projeto da equipe", font=F("SemiBold", 24), fill=INDIGO)
    cores = [(148, 163, 184), INDIGO, (16, 185, 129)]
    for i, x in enumerate((88, 240, 392)):
        rr(d, (x, 192, x + 136, 330), 10, fill=BRANCO)
        d.ellipse((x + 12, 204, x + 24, 216), fill=cores[i])
        for j in range(2 if i != 1 else 3):
            y = 226 + j * 34
            rr(d, (x + 10, y, x + 126, y + 26), 7, fill=(241, 245, 249))
            d.ellipse((x + 102, y + 5, x + 118, y + 21), fill=(199, 210, 254))
    # o "+"
    d.line((580, 239, 620, 239), fill=CINZA_TXT, width=7)
    d.line((600, 219, 600, 259), fill=CINZA_TXT, width=7)
    # direita: a área própria (CAD vira planilha)
    rr(d, (640, 132, 1136, 346), 16, fill=(236, 254, 255))
    d.text((664, 148), "Seus projetos", font=F("SemiBold", 24), fill=(8, 145, 178))
    rr(d, (664, 198, 780, 322), 12, fill=BRANCO, outline=(203, 213, 225), width=3)
    d.text((684, 240), "DWG", font=F("Bold", 32), fill=(148, 163, 184))
    d.line((800, 260, 868, 260), fill=CINZA_TXT, width=6)
    d.polygon([(868, 246), (894, 260), (868, 274)], fill=CINZA_TXT)
    rr(d, (910, 192, 1112, 328), 12, fill=BRANCO, outline=(203, 213, 225), width=2)
    for j in range(4):
        y = 210 + j * 28
        d.line((930, y + 8, 1040, y + 8), fill=(203, 213, 225), width=8)
        check(d, 1060, y + 1, cor=VERDE, t=4, s_=11)
    img.save(f"{OUT}/convidado-area.png", optimize=True)

# ── CATÁLOGO DE FALHAS (25/09/2026) ─────────────────────────────
# Três artes novas pro catálogo de falhas (backend/falhas.py). Voz do Pedro:
# problema NOSSO acalma e promete ("já estamos resolvendo"); problema do
# CLIENTE aponta o caminho — nunca alarme vermelho.
def _engrenagem(d, cx, cy, r, dentes=8, cor=INDIGO):
    import math
    pts = []
    for i in range(dentes * 2):
        ang = math.pi * i / dentes
        rr_ = r + 18 if i % 2 == 0 else r
        for da in (-0.16, 0.16):
            a = ang + da
            pts.append((cx + rr_ * math.cos(a), cy + rr_ * math.sin(a)))
    d.polygon(pts, fill=cor)
    d.ellipse((cx - r + 14, cy - r + 14, cx + r - 14, cy + r - 14), fill=BRANCO)


def falha_nossa():
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, INDIGO, CYAN)
    _engrenagem(d, 230, 185, 78)
    check(d, 206, 176, cor=VERDE, t=10, s_=30)
    d.text((420, 105), "O problema foi nosso.", font=F("Bold", 38), fill=SLATE)
    d.text((420, 170), "Já estamos resolvendo — você recebe", font=F("Regular", 28),
           fill=CINZA_TXT)
    d.text((420, 210), "o projeto reprocessado por e-mail.", font=F("Regular", 28),
           fill=CINZA_TXT)
    img.save(f"{OUT}/falha-nossa.png", optimize=True)


def falha_pdf():
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (245, 158, 11), (253, 186, 116))
    # a imagem escaneada: folha cinza com linhas tortas de "scan"
    rr(d, (110, 80, 330, 300), 14, fill=FUNDO_CLARO, outline=(203, 213, 225), width=3)
    d.text((140, 104), "PDF", font=F("Bold", 40), fill=(148, 163, 184))
    for i, y in enumerate(range(170, 260, 18)):
        d.line((140, y + (i % 2) * 3, 300 - (i % 3) * 22, y + ((i + 1) % 2) * 3),
               fill=(203, 213, 225), width=6)
    warn(d, 262, 222, r=30)
    d.line((380, 190, 520, 190), fill=CINZA_TXT, width=8)
    d.polygon([(520, 172), (556, 190), (520, 208)], fill=CINZA_TXT)
    # o desenho: DXF com traço limpo
    rr(d, (600, 80, 820, 300), 14, fill=(238, 242, 255), outline=INDIGO, width=3)
    d.text((640, 104), "DXF", font=F("Bold", 40), fill=INDIGO)
    d.rectangle((640, 175, 780, 255), outline=INDIGO, width=4)
    d.line((710, 175, 710, 255), fill=INDIGO, width=4)
    check(d, 742, 212, cor=VERDE, t=8, s_=22)
    d.text((860, 150), "É do desenho", font=F("Medium", 28), fill=CINZA_TXT)
    d.text((860, 190), "que sai a medida.", font=F("Medium", 28), fill=CINZA_TXT)
    d.text((860, 230), "Veja como mandar.", font=F("Medium", 28), fill=CINZA_TXT)
    img.save(f"{OUT}/falha-pdf.png", optimize=True)


def falha_tipo():
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (245, 158, 11), INDIGO)
    rr(d, (90, 150, 330, 230), 40, fill=FUNDO_CLARO, outline=(203, 213, 225), width=3)
    d.text((128, 170), "Estrutura", font=F("SemiBold", 32), fill=(148, 163, 184))
    d.line((370, 190, 470, 190), fill=CINZA_TXT, width=8)
    d.polygon([(470, 172), (506, 190), (470, 208)], fill=CINZA_TXT)
    rr(d, (540, 150, 870, 230), 40, fill=(238, 242, 255), outline=INDIGO, width=3)
    d.text((578, 170), "Arquitetura", font=F("SemiBold", 32), fill=INDIGO)
    check(d, 812, 184, cor=VERDE, t=7, s_=20)
    d.text((905, 150), "É só trocar", font=F("Medium", 28), fill=CINZA_TXT)
    d.text((905, 190), "o tipo e enviar", font=F("Medium", 28), fill=CINZA_TXT)
    d.text((905, 230), "de novo.", font=F("Medium", 28), fill=CINZA_TXT)
    img.save(f"{OUT}/falha-tipo.png", optimize=True)


# ── ARQUIVO GRANDE DEMAIS (27/11/2026) ──────────────────────────
# O arquivo inteiro (grande, com aviso) vira um arquivo só com as plantas
# (pequeno, com ✓). Sem "DXF" na arte: aqui reexportar em DXF não resolve.
def falha_tamanho():
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, (245, 158, 11), (253, 186, 116))
    # o arquivo inteiro: grande, cheio, com aviso
    rr(d, (90, 66, 350, 314), 14, fill=FUNDO_CLARO, outline=(203, 213, 225), width=3)
    d.text((118, 88), "DWG", font=F("Bold", 40), fill=(148, 163, 184))
    for i, y in enumerate(range(158, 290, 22)):
        d.line((118, y, 322 - (i % 3) * 26, y), fill=(203, 213, 225), width=8)
    warn(d, 270, 232, r=30)
    # seta
    d.line((400, 190, 520, 190), fill=CINZA_TXT, width=8)
    d.polygon([(520, 172), (556, 190), (520, 208)], fill=CINZA_TXT)
    # só as plantas: arquivo menor, com um desenho de planta e ✓
    rr(d, (610, 110, 790, 270), 14, fill=(238, 242, 255), outline=INDIGO, width=3)
    d.rectangle((640, 142, 760, 222), outline=INDIGO, width=4)
    d.line((700, 142, 700, 222), fill=INDIGO, width=4)
    d.line((640, 186, 700, 186), fill=INDIGO, width=4)
    check(d, 716, 232, cor=VERDE, t=7, s_=20)
    d.text((840, 150), "Envie só as", font=F("Medium", 30), fill=CINZA_TXT)
    d.text((840, 192), "plantas que você", font=F("Medium", 30), fill=CINZA_TXT)
    d.text((840, 234), "precisa medir.", font=F("Medium", 30), fill=CINZA_TXT)
    img.save(f"{OUT}/falha-tamanho.png", optimize=True)


# ── CAMPANHA POR SITUAÇÃO DA CONTA (dez/2026): uma arte por e-mail ──
MKT_CINZA_MEDIO = (148, 163, 184)
MKT_CINZA_BORDA = (203, 213, 225)
MKT_VERDE_BG = (220, 252, 231)
MKT_LARANJA_BG = (254, 243, 199)
MKT_LARANJA_TX = (180, 83, 9)
MKT_LILAS_BG = (238, 242, 255)


def _mkt_base(c0=INDIGO, c1=CYAN):
    W, H = 1200, 360
    img = Image.new("RGB", (W, H), FUNDO_CLARO)
    d = ImageDraw.Draw(img)
    rr(d, (24, 24, W - 24, H - 24), 20, fill=BRANCO, outline=CINZA_CLARO, width=2)
    gradiente_h(d, 24, 24, W - 24, 30, c0, c1)
    return img, d


def mkt_exemplo():
    """A: os três estados de uma linha da planilha."""
    img, d = _mkt_base()
    linhas = [("Piso porcelanato 60×60", "86,2 m²", "medido", MKT_VERDE_BG, VERDE, "check"),
              ("Pintura látex 2 demãos", "213 m²", "estimado, com a conta", MKT_LARANJA_BG, MKT_LARANJA_TX, "warn"),
              ("Rodapé de madeira", "", "em branco", (241, 245, 249), CINZA_TXT, "traco")]
    y = 78
    for nome, qtd, selo, bg, tx, ic in linhas:
        rr(d, (60, y, 730, y + 62), 12, fill=FUNDO_CLARO, outline=CINZA_CLARO, width=2)
        d.text((80, y + 19), nome, font=F("Medium", 20), fill=SLATE)
        if qtd:
            d.text((348, y + 19), qtd, font=F("Bold", 20), fill=SLATE)
        else:
            d.line((348, y + 32, 408, y + 32), fill=MKT_CINZA_MEDIO, width=4)
        rr(d, (462, y + 12, 716, y + 50), 19, fill=bg)
        if ic == "check":
            check(d, 480, y + 22, cor=tx, t=4, s_=11)
        elif ic == "warn":
            warn(d, 476, y + 19, r=11)
        else:
            d.line((480, y + 31, 498, y + 31), fill=tx, width=4)
        fonte = F("Bold", 16 if len(selo) > 12 else 18)
        d.text((512, y + (21 if len(selo) > 12 else 19)), selo, font=fonte, fill=tx)
        y += 76
    d.text((772, 108), "Um quantitativo", font=F("Bold", 30), fill=SLATE)
    d.text((772, 148), "aberto, linha por linha", font=F("Bold", 30), fill=INDIGO)
    d.text((772, 208), "Cada número diz", font=F("Regular", 24), fill=CINZA_TXT)
    d.text((772, 240), "de onde saiu.", font=F("Regular", 24), fill=CINZA_TXT)
    img.save(f"{OUT}/mkt-exemplo.png", optimize=True)


def mkt_mudou():
    """B1: quatro mudanças, um quadro para cada."""
    img, d = _mkt_base()
    quadros = [("Unidade do", "desenho", "un"), ("Avisos", "no topo", "av"),
               ("Revisão", "no celular", "cel"), ("Esquadria", "repetida", "esq")]
    x = 70
    for l1, l2, ic in quadros:
        rr(d, (x, 70, x + 245, 290), 16, fill=MKT_LILAS_BG, outline=INDIGO, width=2)
        cx = x + 122
        if ic == "un":
            for i, t in enumerate(("mm", "cm", "m")):
                bx = x + 28 + i * 66
                rr(d, (bx, 100, bx + 58, 146), 10, fill=BRANCO if i else INDIGO, outline=INDIGO, width=2)
                f = F("Bold", 20)
                d.text((bx + 29 - d.textlength(t, font=f) / 2, 111), t, font=f, fill=INDIGO if i else BRANCO)
        elif ic == "av":
            rr(d, (x + 40, 96, x + 205, 126), 8, fill=MKT_LARANJA_BG, outline=(245, 158, 11), width=2)
            warn(d, x + 48, 100, r=10)
            d.line((x + 80, 111, x + 190, 111), fill=MKT_LARANJA_TX, width=4)
            for k in range(2):
                d.line((x + 40, 140 + k * 12, x + 205 - k * 40, 140 + k * 12), fill=MKT_CINZA_BORDA, width=5)
        elif ic == "cel":
            rr(d, (cx - 30, 90, cx + 30, 160), 10, fill=BRANCO, outline=INDIGO, width=3)
            for k in range(3):
                d.line((cx - 18, 106 + k * 14, cx + 4, 106 + k * 14), fill=MKT_CINZA_BORDA, width=4)
                check(d, cx + 8, 101 + k * 14, cor=VERDE, t=3, s_=7)
        else:
            for k, dx in enumerate((-48, 12)):
                rr(d, (cx + dx, 92, cx + dx + 40, 158), 4, fill=BRANCO, outline=INDIGO, width=3)
                d.ellipse((cx + dx + 27, 122, cx + dx + 34, 129), fill=INDIGO)
            warn(d, cx - 12, 113, r=11)
        for k, t in enumerate((l1, l2)):
            f = F("Bold", 24)
            d.text((cx - d.textlength(t, font=f) / 2, 190 + k * 34), t, font=f, fill=SLATE)
        x += 272
    img.save(f"{OUT}/mkt-mudou.png", optimize=True)


def mkt_pdf_dwg():
    """B2: PDF sai como estimativa; DWG/DXF é medido."""
    img, d = _mkt_base((245, 158, 11), INDIGO)
    rr(d, (80, 76, 400, 290), 16, fill=FUNDO_CLARO, outline=MKT_CINZA_BORDA, width=3)
    d.text((108, 98), "PDF", font=F("Bold", 40), fill=MKT_CINZA_MEDIO)
    for i, y in enumerate(range(166, 220, 18)):
        d.line((108, y, 372 - (i % 3) * 40, y), fill=MKT_CINZA_BORDA, width=6)
    rr(d, (108, 232, 300, 272), 20, fill=MKT_LARANJA_BG)
    warn(d, 118, 240, r=12)
    d.text((152, 241), "estimativa", font=F("Bold", 20), fill=MKT_LARANJA_TX)
    rr(d, (450, 76, 770, 290), 16, fill=MKT_LILAS_BG, outline=INDIGO, width=3)
    d.text((478, 98), "DWG · DXF", font=F("Bold", 40), fill=INDIGO)
    d.rectangle((478, 162, 640, 218), outline=INDIGO, width=4)
    d.line((560, 162, 560, 218), fill=INDIGO, width=4)
    d.line((660, 162, 660, 218), fill=INDIGO, width=2)
    d.line((652, 162, 668, 162), fill=INDIGO, width=2)
    d.line((652, 218, 668, 218), fill=INDIGO, width=2)
    rr(d, (478, 232, 630, 272), 20, fill=MKT_VERDE_BG)
    check(d, 494, 244, cor=VERDE, t=4, s_=12)
    d.text((526, 241), "medido", font=F("Bold", 20), fill=VERDE)
    d.text((815, 128), "Do desenho", font=F("Bold", 34), fill=SLATE)
    d.text((815, 172), "sai a medida.", font=F("Bold", 34), fill=INDIGO)
    d.text((815, 232), "Da imagem,", font=F("Regular", 24), fill=CINZA_TXT)
    d.text((815, 264), "a estimativa.", font=F("Regular", 24), fill=CINZA_TXT)
    img.save(f"{OUT}/mkt-pdf-dwg.png", optimize=True)


def mkt_unidade():
    """B3: meça uma porta para saber a unidade do desenho."""
    img, d = _mkt_base()
    # porta em planta: vão na parede, folha e arco
    d.line((90, 250, 170, 250), fill=SLATE, width=10)
    d.line((330, 250, 410, 250), fill=SLATE, width=10)
    d.line((170, 250, 170, 92), fill=INDIGO, width=5)
    d.arc((10, 90, 330, 410), start=270, end=360, fill=INDIGO, width=3)
    # cota do vão
    d.line((170, 286, 330, 286), fill=CINZA_TXT, width=3)
    d.line((170, 276, 170, 296), fill=CINZA_TXT, width=3)
    d.line((330, 276, 330, 296), fill=CINZA_TXT, width=3)
    d.text((216, 296), "80 cm", font=F("Bold", 22), fill=CINZA_TXT)
    # as três leituras possíveis
    x = 470
    for valor, un in (("800", "mm"), ("80", "cm"), ("0,80", "m")):
        rr(d, (x, 196, x + 200, 290), 14, fill=MKT_LILAS_BG, outline=INDIGO, width=2)
        f = F("Bold", 34)
        d.text((x + 100 - d.textlength(valor, font=f) / 2, 206), valor, font=f, fill=SLATE)
        f2 = F("Medium", 19)
        t = "desenho em " + un
        d.text((x + 100 - d.textlength(t, font=f2) / 2, 252), t, font=f2, fill=INDIGO)
        x += 222
    d.text((470, 82), "Meça uma porta.", font=F("Bold", 38), fill=SLATE)
    d.text((470, 134), "O número diz a unidade do desenho.", font=F("Regular", 26), fill=CINZA_TXT)
    img.save(f"{OUT}/mkt-unidade.png", optimize=True)


if __name__ == "__main__":
    import os
    os.makedirs(OUT, exist_ok=True)
    hero()
    cronograma()
    memorial()
    comparativo()
    pronta()
    falha()
    checkin()
    calibracao()
    falha_retry()
    news_banner()
    convidado()
    mkt_exemplo()
    mkt_mudou()
    mkt_pdf_dwg()
    mkt_unidade()
    fotos()
    for f in sorted(os.listdir(OUT)):
        if f.endswith(".png"):
            print(f, os.path.getsize(f"{OUT}/{f}") // 1024, "KB")
