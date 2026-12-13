# -*- coding: utf-8 -*-
"""Medição Vetorial de PDF — SHADOW MODE v1.

Mede a geometria vetorial das pranchas PDF (escala do carimbo via Vision +
view principal + ambientes/paredes via shapely) e LOGA o resultado no
error_log (stage 'pdfvec:shadow', severity 'info') pra comparação offline
com o que o Vision extraiu. NÃO altera nada visível pro usuário.

Validado offline (06-07/07/2026) contra o orçamento humano real de um
projeto de cliente (14º pavimento): envoltória ±1% entre pranchas
independentes, paredes ±2% em 4 pranchas.
Detalhes: memória project_spike_pdf_vetorial_20260706 + docs/ do repo.

Regras de segurança:
- Roda DEPOIS do job estar 'done', em thread daemon — nunca atrasa o cliente.
- Budget duro de tempo total; caps de segmentos nos módulos; try/except em
  cada etapa (resultado parcial ainda é logado).
- PDFVEC_SHADOW=0 no ambiente desliga tudo.
- Escala "INDICADAS"/ausente → pula a página (nunca chuta — regra nº 1).
"""
from __future__ import annotations

import json
import os
import threading
import time

import filho_protegido

# 🚨 Conserto 3 de 15/08 (feito 30/08): era 3 FIXO e cortava CALADO —
# dois jobs de 43 páginas viraram 3 e o relatório dizia só "medi 3".
# Teto agora é env e o resumo diz "n de m" (o BUDGET_S continua sendo
# o freio de custo real: estourou o tempo, para e REGISTRA).
MAX_PAGES = int(os.environ.get("PDFVEC_MAX_PAGES", "8"))
BUDGET_S = 180.0       # teto de tempo total do shadow por job
# 🩸 09/09/2026 — ESTE TETO NÃO PROTEGE NADA, e o próprio código já dizia.
# O comentário do filho da produção (main.py, 03/09) registra: um PDF de
# 2,63 MB virou ~2,7 GB de RAM (≈500×) e o serviço ficou com ZERO instância
# por 2 minutos. "Memória não é proporcional a bytes, é proporcional a quantos
# elementos vetoriais a prancha tem — e o teto de 12 MB não protege nada (este
# PDF tem 4,6× menos que ele)."
#
# 🚨 A produção foi consertada naquele dia (RLIMIT_AS de 2 GB num processo
# FILHO). A SOMBRA não recebeu o conserto: ela chamava `_measure_page` DENTRO
# do servidor, numa thread — sem filho, sem RLIMIT — protegida só por este
# teto que a casa já sabia ser inútil. Mesmo risco da queda de 03/09, aberto.
#
# ✅ Agora a sombra roda no MESMO tipo de filho protegido. O teto continua,
# mas como FREIO DE CUSTO grosseiro (não abrir arquivo absurdo à toa), não
# como proteção de memória — quem protege memória é o RLIMIT.
# 📏 Subiu de 12 pra 80 MB porque 12 excluía 32 páginas em 6 jobs (16% das
# páginas da sombra), enviesando TODA medição de cobertura de escala pro
# subconjunto de arquivos pequenos.
MAX_FILE_MB = int(os.environ.get("PDFVEC_MAX_FILE_MB", "80"))

#: Teto de endereço do filho da sombra. O MESMO da produção (main.py): 2 GB
#: impediria as duas quedas de 03/09 e deixa folga. 📏 Medido em 120 dias, 41
#: medições: mediana 270 MB, p90 1.252 MB, p95 1.544 MB, máximo 1.573 MB.
#: 🔑 Apelido do teto único, não uma segunda constante: dois números iguais em
#: dois arquivos divergem no dia em que alguém muda um só.
SHADOW_RLIMIT_BYTES = filho_protegido.RLIMIT_BYTES
#: Cronômetro do filho da sombra. 🚨 TEM QUE SER MAIOR que os 75 s do filho da
#: promoção (main.py). Com 75 aqui, a sombra vira uma cópia mais lenta dela e a
#: página perdida por TEMPO deixa de ser medida em qualquer lugar — e é a única
#: coisa que a sombra media a mais. O contrato está vivo em dois pontos:
#: `_pular_sombra` (main.py) só barra 'processo'/'memoria' e DEIXA a perda por
#: tempo vir pra cá, e a bancada afirma o porquê.
#: 📏 Medido depois do parse único (05/09): CPQ11 112 s, FORRO 83 s, LAYOUT
#: 74 s — as três passam de 75 s. Em produção a sombra já mediu uma página em
#: 108 s que a promoção tinha perdido no cronômetro.
SHADOW_TIMEOUT_S = 170


def _parse_proc_status(texto: str) -> dict:
    """Tira de /proc/self/status os campos de memória, em kB. Tolerante a lixo."""
    m: dict = {}
    for ln in (texto or "").splitlines():
        k, _, v = ln.partition(":")
        if k in ("VmPeak", "VmHWM", "VmRSS", "VmSize", "VmData"):
            try:
                m[k] = int(v.strip().split()[0])
            except (ValueError, IndexError):
                pass
    return m


def _mem_kb() -> dict:
    """Memória do PRÓPRIO processo, em kB — a régua que o teto usa.

    🔬 05/09/2026, PASSO 3 do estudo do teto. O RLIMIT_AS cobra endereço
    VIRTUAL (VmPeak); tudo que a gente tinha medido era RESIDENTE (VmHWM, o
    que o Render mostra). O filho do cliente-39 morreu com ≤ ~1,06 GB residentes
    quando o kernel cobrou 2 GB virtuais — a diferença entre os dois é a
    incógnita que decide o valor do teto, e nunca foi medida em produção.
    Devolve {} onde não existe /proc (Windows). Nunca levanta: é observação.
    """
    m: dict = {}
    try:
        with open("/proc/self/status", encoding="ascii", errors="ignore") as f:
            m = _parse_proc_status(f.read())
    except Exception:
        pass
    try:
        import resource
        m["ru_maxrss"] = int(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)
    except Exception:
        pass
    return m


def soma_perimetros(rooms: list) -> float:
    """Σ dos perímetros dos ambientes, em metros.

    🔑 Função de módulo — e não uma linha solta lá dentro — pra o guarda CHAMAR
    em vez de ler o fonte. Um erro aqui (somar errado, ler a chave errada,
    pegar o MAIOR em vez da soma) não quebra nada e não aparece: só produz um
    número plausível e errado no log `pdfvec:por-prancha`, que é justamente o
    número em cima do qual a decisão da pintura de parede vai ser tomada.

    🪤 Soma mesmo, não média nem máximo: parede de cômodo é pintada cômodo a
    cômodo. E cada perímetro já conta a face que dá pro seu próprio cômodo, de
    modo que duas faces de uma parede compartilhada entram uma em cada — é por
    isso que NÃO existe "×2" nesta conta.
    """
    return round(sum(float(r.get("perimetro_m") or 0) for r in rooms or []), 1)


def _grupos_por_proximidade_pdf(rooms: list, den: float, gap_m: float = 1.0) -> dict:
    """Agrupa cômodos que se tocam — cada grupo ≈ uma VISTA da folha.

    Gêmea de `_grupos_por_proximidade` do dxf_rooms_shadow (31/07/2026), que
    resolveu a área total no DXF: numa prancha convivem planta, cortes,
    fachadas e detalhes, e somar tudo conta o mesmo prédio várias vezes. As
    formas da mesma vista estão coladas; vistas diferentes ficam separadas por
    branco. Buffer + união revela os agrupamentos, e o MAIOR grupo é a planta.

    Aqui a entrada são bboxes de cômodo em PONTOS (detect_rooms), então o gap
    é convertido pra pontos pela escala. Só MEDE — não altera rooms_m2.
    Best-effort: qualquer erro devolve {} e a sombra segue sem isso.
    """
    try:
        from shapely.geometry import box as _box
        from shapely.ops import unary_union
        from shapely.strtree import STRtree
        from pdfvec_rooms import PT_TO_M as _PT_TO_M
        if not rooms or len(rooms) > 4000 or not den:
            return {}
        gap_pt = gap_m / (_PT_TO_M * float(den))
        formas, areas = [], []
        for r in rooms:
            try:
                x0, y0, x1, y1 = r["bbox"]
                formas.append(_box(float(x0), float(y0), float(x1), float(y1)))
                areas.append(float(r["area_m2"]))
            except (KeyError, TypeError, ValueError):
                continue
        if not formas:
            return {}
        uni = unary_union([f.buffer(gap_pt) for f in formas])
        comps = list(getattr(uni, "geoms", [uni]))
        if len(comps) <= 1:
            return {"n_grupos": 1, "grupo_maior_m2": round(sum(areas), 1),
                    "grupo_maior_comodos": len(areas)}
        tree = STRtree(comps)
        soma = [0.0] * len(comps)
        cont = [0] * len(comps)
        for f, a in zip(formas, areas):
            try:
                c = f.representative_point()
                for idx in tree.query(c):
                    if comps[idx].contains(c):
                        soma[idx] += a
                        cont[idx] += 1
                        break
            except Exception:
                continue
        i = max(range(len(comps)), key=lambda k: soma[k])
        return {"n_grupos": len(comps),
                "grupo_maior_m2": round(soma[i], 1),
                "grupo_maior_comodos": cont[i]}
    except Exception:
        return {}


def _measure_page(pdf_path: str, page_index: int, api_key: str) -> dict:
    """Mede UMA página. Cada etapa é best-effort; devolve o que conseguiu."""
    out: dict = {"file": os.path.basename(pdf_path)[:60], "page": page_index}
    t0 = time.time()
    # PASSO 3 (05/09): tempo e memória POR ETAPA, devolvidos no mesmo JSON.
    out["mem_kb_inicio"] = _mem_kb()
    _etapas: dict = {}
    _mem_et: dict = {}

    def _marca(nome: str, t_ini: float) -> None:
        _etapas[nome] = round(time.time() - t_ini, 1)
        _m = _mem_kb()
        if _m:
            # 🩸 10/09/2026: [VmRSS, VmHWM] são RESIDENTES — e o RLIMIT_AS cobra
            # ENDEREÇO. Só com esses dois não dava pra dizer em que etapa o
            # endereço sobe, que é a pergunta de qualquer mexida no teto.
            # VmSize (endereço agora) e VmPeak (maior endereço até aqui) vão
            # ACRESCENTADOS no fim: quem lê [0] e [1] continua lendo o mesmo.
            _mem_et[nome] = [_m.get("VmRSS"), _m.get("VmHWM"),
                             _m.get("VmSize"), _m.get("VmPeak")]
        # 🩸 10/09/2026 — FOTO POR ETAPA: até onde o filho chegou, com flush.
        # Só telemetria (nada disto vira medição). O env é conferido ANTES de
        # montar a foto e a montagem mora no try: foto nunca derruba medição.
        if os.environ.get("FILHO_IMPRIME_FOTO") == "1":
            try:
                filho_protegido.imprimir_foto({
                    "etapa": nome,
                    "t": round(time.time() - t0, 1),
                    "vmpeak_mb": int((_m or {}).get("VmPeak") or 0) // 1024,
                    "vmhwm_mb": int((_m or {}).get("VmHWM") or 0) // 1024,
                })
            except Exception:
                pass

    # 1) ESCALA — fonte primária: viewport embutido no PDF (exato, R$0, resolve
    # "INDICADAS"). Fallback: carimbo via Vision. (Achado #2 do estudo 07/07.)
    den = None
    bbox = None
    alt_viewports: list = []      # demais viewports do /VP (fallback de salas)
    vp_page_area = None
    _t_et = time.time()
    try:
        from pdfvec_layers import scale_from_viewport
        vp = scale_from_viewport(pdf_path, page_index)
        if vp.get("main_scale"):
            den = vp["main_scale"]
            bbox = vp.get("main_bbox")  # bbox exato da view principal (melhor que clustering)
            out["scale_src"] = "viewport"
            out["scale_snapped"] = vp.get("snapped")
            # 🩸 14/09: sem isto não dá pra responder "quantas pranchas o
            # conserto da polegada pegou?", que é a pergunta que diz se ele
            # foi bom. Viaja junto da medição e sai nos logs da prancha.
            out["scale_unidade"] = vp.get("unidade") or "cm"
            out["n_viewports"] = len(vp.get("viewports", []))
            alt_viewports = [v for v in vp.get("viewports", [])
                             if v.get("bbox") != bbox]
            pw, ph = vp.get("page_size", (0.0, 0.0))
            vp_page_area = (pw * ph) or None
    except Exception as e:
        out["err_viewport"] = f"{type(e).__name__}: {e}"[:120]
    _marca("viewport", _t_et)

    if not den:  # fallback: carimbo Vision
        _t_et = time.time()
        try:
            from pdfvec_carimbo import read_carimbo_scale
            car = read_carimbo_scale(pdf_path, page_index)
            out["declared"] = car.get("declared_scales")
            out["indicadas"] = bool(car.get("indicadas"))
            den = car.get("main_scale")
            if den:
                out["scale_src"] = "carimbo"
        except Exception as e:
            out["err_carimbo"] = f"{type(e).__name__}: {e}"[:120]
        _marca("carimbo", _t_et)

    if not den and out.get("indicadas"):
        # 🔑 3ª fonte (09/09/2026): a escala AO LADO DE CADA VISTA.
        #
        # `indicadas` NÃO é falha do carimbo — é o carimbo DIZENDO onde
        # procurar. Medido no arquivo real de um cliente (job aec7cac2): o
        # carimbo trazia "Como se indica" ("escalas indicadas", em português de
        # Portugal) e o campo Escala dizia "A3 - A1", porque a folha imprime em
        # DOIS tamanhos — pôr uma razão ali seria mentira.
        # 📏 E as razões existiam: `1:100`, `1:50`, `1:50`, todas em x=5% da
        # largura, na margem ESQUERDA, uma por vista. O carimbo é lido nos 18%
        # da DIREITA: nunca ia achar.
        #
        # 🚫 Só roda com `indicadas` verdadeiro — não é varredura cega. Sem esse
        # gatilho seria uma chamada de Vision a mais em toda prancha sem escala,
        # inclusive nas que não têm rótulo nenhum.
        _t_et = time.time()
        try:
            from pdfvec_escala_por_vista import read_view_scales
            _pv = read_view_scales(pdf_path, page_index)
            out["escala_por_vista"] = {
                "por_vista": _pv.get("por_vista"),
                "n_vistas": _pv.get("n_vistas"),
                "bboxes": _pv.get("bboxes"),
                # 🔑 23/09/2026 — DE ONDE veio cada escala ("esc"/"solta" = do
                # TEXTO do PDF, de graça; "vision" = imagem paga) e quantas
                # vistas ainda precisaram do modelo. É o que torna a economia
                # MENSURÁVEL em produção, em vez de suposta: sem isto, "o
                # texto resolveu" seria mais uma afirmação sem consulta.
                "fonte": _pv.get("fonte_da_escala"),
                "vision_pediu": _pv.get("vision_pediu"),
            }
            if _pv.get("erro"):
                out["err_escala_vista"] = _pv["erro"]
            if _pv.get("main_scale"):
                den = _pv["main_scale"]
                out["scale_src"] = "vista"
            else:
                # 📏 13/12/2026 — SÓ REGISTRO. A busca olha DENTRO do recorte
                # de cada vista; quando volta vazia, o log não dizia se a
                # folha não tem rótulo ou se ele está fora do recorte. Aqui
                # vão os rótulos "ESC 1:N" do texto da página INTEIRA. Não
                # escolhe escala: `den` continua vazio.
                try:
                    import pypdfium2 as _pdfium_rot
                    from pdfvec_escala_por_vista import rotulos_de_escala
                    _doc_rot = _pdfium_rot.PdfDocument(pdf_path)
                    try:
                        _texto_rot = _doc_rot[page_index].get_textpage().get_text_range()
                    finally:
                        _doc_rot.close()
                    out["escala_por_vista"]["rotulos_na_pagina"] = rotulos_de_escala(_texto_rot)
                except Exception:
                    pass
        except Exception as e:
            out["err_escala_vista"] = f"{type(e).__name__}: {e}"[:120]
        _marca("escala_vista", _t_et)

    if not den and not out.get("indicadas"):
        # 📄 25/09/2026 — a escala ESCRITA na folha, lida do TEXTO (de graça).
        # Job `87adfbde` (projeto de interiores, 2 PDF): "ESCALA 1 : 75" logo
        # abaixo do título da planta, e o log dizia "sem escala". A leitura ao
        # lado da vista (acima) só roda quando o carimbo diz "indicadas" — o
        # gatilho é de quando isso custava uma chamada de Vision; o carimbo
        # desta folha nem tinha campo de escala. Medido numa amostra de 131
        # páginas mortas "sem escala": 18 (de 5 clientes) traziam "ESC… 1:N"
        # escrito. 🔒 Só o rótulo COM a palavra ("esc"); a razão solta (1:100
        # sem "ESC") fica de fora — proporção de armadura e referência de
        # detalhe também têm "a:b". E continua sem prova por medida: entra
        # como estimado, igual ao carimbo.
        _t_et = time.time()
        try:
            # 🩸 1ª versão (b940850) lia com `fitz` (PyMuPDF), que NÃO está no
            # requirements: na produção o import falhava, o except engolia e o
            # conserto não fazia nada. A bancada do CI pegou (o teste pulava
            # inteiro sem `fitz`). O motor lê PDF com pypdfium2 — o mesmo que
            # `pdfvec_escala_por_vista.escalas_do_texto` já usa.
            import pypdfium2 as _pdfium_esc
            from pdfvec_escala_por_vista import escala_do_rotulo
            _doc_esc = _pdfium_esc.PdfDocument(pdf_path)
            try:
                _texto_folha = _doc_esc[page_index].get_textpage().get_text_range()
            finally:
                _doc_esc.close()
            _den_txt, _fonte_txt = escala_do_rotulo(_texto_folha)
            if _den_txt and _fonte_txt == "esc":
                den = float(_den_txt)
                out["scale_src"] = "texto"
        except Exception as e:
            out["err_escala_texto"] = f"{type(e).__name__}: {e}"[:120]
        _marca("escala_texto", _t_et)

    if not den:
        # 4ª fonte: DERIVAR a escala das cotas escritas (01/08/2026).
        # Medido nas 30 pranchas da sombra: 47% morriam aqui, mesmo tendo cota
        # desenhada — uma delas trazia 122 cotas. A cota até então só validava
        # uma escala já conhecida; agora ela também descobre.
        # Roda por último e só quando as outras duas falham: não pode regredir
        # nada que hoje funciona.
        _t_et = time.time()
        try:
            from pdfvec_cotas import derive_scale_from_cotas
            from pdfvec_walls import detect_walls
            # 🪤 Sondagem PERMISSIVA. O filtro de espessura do detect_walls é em
            # METROS, então depende da escala — que é justamente o que não
            # sabemos. Assumir 1:1 não acha parede nenhuma. Solução: sondar com
            # 1:100 e abrir a faixa de espessura (0,02–1,0 m ⇒ ~0,6 a 28 pt),
            # o que cobre parede desenhada de 1:20 a 1:200. Só os COMPRIMENTOS
            # EM PONTOS (span_pt) são usados na votação, e esses não dependem
            # da escala — o palpite de 1:100 só define o que passa no filtro.
            _w = detect_walls(pdf_path, page_index, scale_denominator=100,
                              region_bbox=None, thickness_range_m=(0.02, 1.0))
            _cot = derive_scale_from_cotas(pdf_path, page_index, None,
                                           walls=(_w or {}).get("walls"),
                                           rooms_pt=None)
            # 🔬 07/09/2026 — a sondagem viaja junto. Os cinco primeiros já
            # existiam; os quatro de baixo respondem, NA PRANCHA REAL que morre
            # sem escala, se o conserto candidato (voto por valor distinto, em
            # vez de por token) desempataria — e se o corte do MAX_PONTAS jogou
            # fora parte da folha. Nada disto muda a decisão: `_cot["scale"]`
            # continua sendo o único que decide. Custo zero: os números já
            # estavam calculados e eram descartados.
            out["cotas_derivacao"] = {k: _cot.get(k) for k in
                                      ("votos", "segundo_lugar", "total_pares",
                                       "n_cotas", "confianca",
                                       "candidatas", "valores_distintos",
                                       "por_valor", "por_par", "corte_eixo_pct")
                                      if _cot.get(k) is not None}
            if _cot.get("scale"):
                den = float(_cot["scale"])
                out["scale_src"] = "cotas"
                out["scale_derivada_por_cota"] = True
        except Exception as e:
            out["err_cotas_derive"] = f"{type(e).__name__}: {e}"[:120]
        _marca("cotas_derivacao", _t_et)

    if not den:
        out["skip"] = "sem escala (viewport, carimbo nem cota)"
        out["secs"] = round(time.time() - t0, 1)
        out["etapas"] = _etapas
        out["mem_etapas"] = _mem_et
        out["mem_kb"] = _mem_kb()
        return out
    out["scale"] = den

    # ── PASSO 13 (05/09/2026): LER A PÁGINA UMA VEZ ─────────────────────────
    # detect_views, detect_rooms e a envoltória chamavam a MESMA coleta
    # (pdfvec_rooms._collect_raw_segments) três vezes na mesma página — e o
    # parse do pdfminer é ~85% do tempo de cada etapa (medido: HNSC 31+33+32 s;
    # CPQ11 50+74+92 s) e três picos de memória empilhados em vez de um. A
    # coleta é função determinística da página e nenhum consumidor muta a
    # lista, então servir a mesma lista aos três não muda um número — o A/B
    # local em 11 pranchas e os filhotes em produção conferem isso.
    # 🪤 Interruptor: PDFVEC_PARSE_UNICO=0 no env volta ao parse por etapa sem
    # deploy. Qualquer falha na coleta única cai em None = comportamento antigo.
    _segs = None
    if os.environ.get("PDFVEC_PARSE_UNICO", "1") != "0":
        _t_et = time.time()
        try:
            import pdfplumber
            from pdfvec_rooms import _collect_raw_segments, _collect_raw_segments_rapido
            with pdfplumber.open(pdf_path) as _pdf:
                _pg = _pdf.pages[page_index]
                _raw = None
                # 🩸 10/09/2026 — LEITOR RÁPIDO. O parse pelo layout do pdfminer
                # é ~40% do tempo da medição (p90 24,5 s em produção) e foi onde
                # a página de 234 ambientes morreu (62 s, teto de 2 GB). O leitor
                # do content stream dá a MESMA coleta e as MESMAS salas, vistas e
                # envoltória (A/B nas 7 pranchas de teste), 8–10× mais rápido e com
                # 51–75% menos memória.
                # 🪤 Interruptor PDFVEC_PARSE_RAPIDO=0 volta ao pdfminer sem deploy.
                # Falha do leitor rápido cai no pdfminer, registrada — MENOS falta
                # de memória, que sobe como `err_parse_unico` (igual a antes): o
                # pdfminer gasta o dobro, não adianta tentá-lo aqui. 🪤 O caminho
                # antigo por etapa, logo abaixo, ainda reparseia com o pdfminer
                # nesse caso — era assim antes do leitor rápido e segue igual.
                if os.environ.get("PDFVEC_PARSE_RAPIDO", "1") != "0":
                    try:
                        _raw = _collect_raw_segments_rapido(_pg)
                        out["parse_leitor"] = "rapido"
                    except Exception as _er:
                        import filho_protegido as _fpr
                        if _fpr.e_falta_de_memoria(_er):
                            raise
                        out["err_parse_rapido"] = f"{type(_er).__name__}: {_er}"[:120]
                if _raw is None:
                    _raw = _collect_raw_segments(_pg)
                    out["parse_leitor"] = "pdfminer"
                _segs = (_raw, float(_pg.width), float(_pg.height))
            out["parse_unico"] = len(_segs[0])
        except Exception as e:
            out["err_parse_unico"] = f"{type(e).__name__}: {e}"[:120]
            _segs = None
        _marca("parse", _t_et)

    # 2) view principal — se o viewport não deu o bbox, cai pro clustering
    if bbox is None:
        _t_et = time.time()
        try:
            from pdfvec_views import detect_views
            views = detect_views(pdf_path, page_index, _segments=_segs)
            out["n_views"] = len(views)
            main = next((v for v in views if v.get("is_main")), None)
            if main:
                bbox = main["bbox"]
        except Exception as e:
            out["err_views"] = f"{type(e).__name__}: {e}"[:120]
        _marca("views", _t_et)

    # 3) ambientes (banda de sala) + envoltória (banda alta, ponte proporcional)
    room_den, room_bbox = den, bbox   # viewport que efetivamente mediu salas
    rooms_ok: list = []               # salas finais (consumidas pela validação por cota)
    walls_ok: list = []               # paredes finais (idem)
    _t_et = time.time()
    try:
        from pdfvec_rooms import PT_TO_M, detect_rooms
        # bridge_gaps_m=1.2: se a geometria pura fechar quase nada, refaz com
        # ponte de vão de porta (até 1,2 m reais, proporcional à escala) e
        # adota só se medir mais. Sala que dependa de ponte demais é
        # descartada lá dentro (regra nº 1).
        rooms, rmeta = detect_rooms(pdf_path, page_index, den, bbox,
                                    bridge_gaps_m=1.2, return_meta=True,
                                    _segments=_segs)
        # fallback multi-viewport: em prancha de DETALHE a viewport principal
        # (maior área) pode ser uma VISTA/elevação — 0 salas ali é honesto,
        # mas a PLANTA mora numa viewport irmã. Cada viewport do /VP traz a
        # própria escala exata (zero chute); tenta as irmãs e fica com a que
        # mais mede. Viewports < 5% da folha (miniatura/keyplan) ficam fora:
        # planta inteira espremida + ponte = "sala" falsa.
        if not rooms and alt_viewports:
            best = None
            tried = 0
            for v in sorted(alt_viewports, key=lambda v: -abs(
                    (v["bbox"][2] - v["bbox"][0]) * (v["bbox"][3] - v["bbox"][1]))):
                vb = v["bbox"]
                va = abs((vb[2] - vb[0]) * (vb[3] - vb[1]))
                if vp_page_area and va < 0.05 * vp_page_area:
                    continue
                if tried >= 5 or time.time() - t0 > 120:
                    break
                tried += 1
                r2, m2 = detect_rooms(pdf_path, page_index, v["scale"],
                                      tuple(vb), bridge_gaps_m=1.2,
                                      return_meta=True, _segments=_segs)
                tot2 = sum(x["area_m2"] for x in r2)
                if r2 and (best is None or tot2 > best[0]):
                    best = (tot2, r2, m2, v)
            if best:
                _tot, rooms, rmeta, v = best
                room_den, room_bbox = v["scale"], tuple(v["bbox"])
                out["rooms_viewport"] = {"scale": v["scale"],
                                         "bbox": [round(x, 1) for x in v["bbox"]]}
        rooms_ok = rooms
        areas = sorted((r["area_m2"] for r in rooms), reverse=True)
        out["n_rooms"] = len(areas)
        out["rooms_m2"] = round(sum(areas), 1)
        # 16/09: passo 1 do conserto da pintura de parede — só REGISTRAR. A
        # soma dos perímetros dos ambientes é a base honesta pra
        # Σ(perímetro) × pé-direito; fica duas semanas sendo lida antes de
        # qualquer conta mudar de valor na planilha do cliente.
        out["rooms_perim_m"] = soma_perimetros(rooms)
        out["top_rooms"] = [round(a, 1) for a in areas[:5]]
        # Maior grupo conectado — mesma regra que resolveu a área total no DXF
        # em 31/07. A soma de TODOS os cômodos conta o prédio várias vezes
        # quando a folha traz planta + cortes + fachadas juntos. Sintoma visto
        # no log: prancha elétrica devolveu 162 "cômodos" e 1.394 m².
        # Aqui só MEDE (segue sombra) — quem decidir promover compara depois.
        _g = _grupos_por_proximidade_pdf(rooms, den)
        if _g:
            out.update(_g)
        if rooms and rmeta.get("stage") == "ponte_porta":
            out["rooms_stage"] = rmeta["stage"]           # transparência no log
            out["rooms_bridges"] = rmeta.get("n_bridges")
        # envoltória: ponte proporcional à escala (1,2 m reais). Antes era 12pt
        # fixo — batia com 1,2 m só em 1:100; em 1:50 fechava apenas 0,6 m.
        _marca("rooms", _t_et)
        # 🩸 10/09/2026 — A PROMOÇÃO NÃO CALCULA A ENVOLTÓRIA. Ninguém no
        # main.py lê `envelope_*` (só a keep-list da sombra), e ela chama as
        # MESMAS funções de sala que passaram a acusar falta de memória: uma
        # falha AQUI marcaria como incompleta uma prancha cujas salas saíram
        # perfeitas (achado da revisão adversarial). Interruptor no molde do
        # PDFVEC_CAMADAS; a sombra segue calculando.
        if os.environ.get("PDFVEC_ENVOLTORIA", "1") != "0":
            _t_et = time.time()
            env_gap_pt = 1.2 / (PT_TO_M * den)
            # 🪤 O piso de 400 m² é arbitrário e estava DESCARTANDO setor real: no
            # projeto de teste o setor "área sem intervenção" tem 380,9 m² e ficava
            # de fora — por isso a envoltória não saía em 5 das 7 pranchas. Agora a
            # busca desce a 150 m² e registramos AS DUAS leituras (a de 400, que é o
            # comportamento atual, e a mais baixa) pra decidir o piso com dado real.
            # Mesmo custo: continua UMA passada. 30/07/2026.
            env = detect_rooms(pdf_path, page_index, den, bbox,
                               min_m2=150, max_m2=5000, bridge_gaps_pt=env_gap_pt,
                               _segments=_segs)
            _env_areas = sorted((r["area_m2"] for r in env), reverse=True)
            out["envelope_m2"] = round(max((a for a in _env_areas if a >= 400), default=0), 1) or None
            out["envelope_m2_150"] = round(_env_areas[0], 1) if _env_areas else None
            out["envelope_top"] = [round(a, 1) for a in _env_areas[:4]]
            _marca("envoltoria", _t_et)
        else:
            out["envoltoria"] = "pulada: a promoção não lê"
    except Exception as e:
        out["err_rooms"] = f"{type(e).__name__}: {e}"[:120]
        _marca("envoltoria" if "rooms" in _etapas else "rooms", _t_et)

    # 4) paredes/divisórias (medição por pares de paralelas na sopa) — na
    # MESMA viewport/escala que mediu as salas (numa prancha de detalhe, medir
    # parede da elevação seria ruído)
    _t_et = time.time()
    try:
        from pdfvec_walls import detect_walls
        w = detect_walls(pdf_path, page_index, room_den, room_bbox)
        walls_ok = w.get("walls", [])
        out["walls_m"] = round(w.get("total_length_m", 0.0), 1)
        out["n_walls"] = len(walls_ok)
    except Exception as e:
        out["err_walls"] = f"{type(e).__name__}: {e}"[:120]
    _marca("walls", _t_et)

    # 4.5) VALIDAÇÃO POR COTA (pdfvec_cotas): cruza as cotas ESCRITAS na view
    # medida com paredes/arestas de sala MEDIDAS. >= 2 cotas independentes
    # batendo em ±2% => escala validada por duas fontes. É só EVIDÊNCIA — a
    # promoção pra planilha é decisão de outra etapa. Multi-escala (2+
    # viewports com escalas distintas): a validação usa apenas tokens dentro
    # do bbox da view medida, então "escala_validada" vale SÓ pra ela —
    # "cotas_escopo" marca isso no log.
    _t_et = time.time()
    # 🔬 12/10/2026 — SOMBRA (fila de 07/10, item n): os tokens de cota da FOLHA
    # INTEIRA, guardados na mesma passada de leitura da validação (ver abaixo).
    # 🪤 Interruptor PDFVEC_GRUPO_DE_COTAS=0: a chamada volta a ser a de sempre.
    _sombra_cotas = _segs is not None and os.environ.get("PDFVEC_GRUPO_DE_COTAS", "1") != "0"
    _cotas_folha: list = []
    try:
        from pdfvec_cotas import validate_scale
        cot = validate_scale(pdf_path, page_index, room_den, room_bbox,
                             walls=walls_ok, rooms=rooms_ok,
                             **({"_todos": _cotas_folha} if _sombra_cotas else {}))
        out["cotas_encontradas"] = cot["n_cotas"]
        out["cotas_batem"] = cot["n_matches"]
        out["escala_validada"] = bool(cot["validada"])
        if out["escala_validada"] and _segs is not None:
            # 🩸 02/10/2026 (H87) — PROVA POR COINCIDÊNCIA. Planta em 1:40 saiu
            # "1:50 PROVADA por 3 cota(s)": 2 pares a ±2 % passam por acaso.
            # O juiz mede cada cota contra a PRÓPRIA linha de cota, na mesma
            # região; se elas sustentam com folga outra escala, a prova cai
            # (vira declaração). A escala não muda. Erro no juiz não derruba
            # a validação: ela fica como estava.
            try:
                from pdfvec_cotas import prova_desmentida_pela_linha_de_cota
                _desm = prova_desmentida_pela_linha_de_cota(
                    pdf_path, page_index, room_den, room_bbox, _segs[0])
                if _desm:
                    out["escala_validada"] = False
                    out["prova_desmentida"] = _desm
            except Exception as e:
                out["err_prova_juiz"] = f"{type(e).__name__}: {e}"[:120]
        # 28/09 (D7b, SOMBRA): a melhor OUTRA escala nos mesmos elementos. Não
        # decide nada — é o dado pra calibrar a dominância antes de ligá-la
        if cot.get("segunda"):
            out["cotas_segunda"] = cot["segunda"]
        if cot["n_matches"]:
            out["cotas_exemplos"] = cot["exemplos"]
        distinct = {room_den, den} | {v.get("scale") for v in alt_viewports}
        if len({s for s in distinct if s}) > 1:
            out["cotas_escopo"] = "view_principal"
    except Exception as e:
        out["err_cotas"] = f"{type(e).__name__}: {e}"[:120]
    if _sombra_cotas and _cotas_folha:
        # 🔬 12/10/2026 — SOMBRA: o grupo mais forte das cotas da folha contra
        # a própria linha de cota, pra ir ao log ao lado da escala em uso (o
        # main grava `pdfvec:cotas-x-escala`). A escala declarada entra sem juiz
        # nenhum, e a regra que a julgaria não se sustentou no acervo — falta
        # número de produção. 🚫 NÃO decide nada: escala, validação e medidas
        # ficam como estão.
        # 🪤 O erro NÃO vai numa chave `err_*`: o main lê todo `err_*` com cara
        # de falta de memória como prancha não medida e avisa o cliente.
        try:
            from pdfvec_cotas import pares_cota_linha, resumo_do_grupo_forte
            _gr = resumo_do_grupo_forte(pares_cota_linha(_cotas_folha, _segs[0]))
            if _gr:
                out["cotas_grupo"] = _gr
        except Exception as e:
            out["cotas_grupo_erro"] = f"{type(e).__name__}: {e}"[:120]
    _marca("cotas", _t_et)

    # 5) POR LAYER (descoberta 07/07: OCG preserva os layers do CAD no PDF) —
    # parede só do layer de alvenaria/divisória (sem contaminação) + inventário
    # de símbolos (IND-*/LUM-*). Determinístico, sem IA. Coleta pra calibrar.
    # 🩸 10/09/2026 — A PROMOÇÃO NÃO CALCULA MAIS CAMADAS. Ninguém lê
    # `out["layers"]`: nem o índice por prancha da promoção nem a keep-list da
    # sombra. E ele é caro onde dói: no reprocesso interno do job 5f28b6ab a
    # prancha mais pesada foi de 1.051 MB (depois das cotas) a 1.680 MB SÓ
    # nesta etapa (+629 MB), perto do teto de 1.907 MiB, e comeu 6,4 s dos 75
    # do relógio. Foi também o único MemoryError desde 02/09 (aec7cac2 p27).
    # 🔑 Interruptor por env, no molde do PDFVEC_PARSE_UNICO: a promoção manda
    # PDFVEC_CAMADAS=0; a sombra e quem roda direto seguem calculando.
    if os.environ.get("PDFVEC_CAMADAS", "1") != "0":
        _t_et = time.time()
        try:
            from pdfvec_layers import summarize_layers
            out["layers"] = summarize_layers(pdf_path, page_index, room_den, room_bbox)
        except Exception as e:
            out["err_layers"] = f"{type(e).__name__}: {e}"[:120]
        _marca("layers", _t_et)
    else:
        out["camadas"] = "puladas: a promoção não lê"

    out["secs"] = round(time.time() - t0, 1)
    out["etapas"] = _etapas
    out["mem_etapas"] = _mem_et
    out["mem_kb"] = _mem_kb()
    return out


def rastro_da_escala_por_vista(r) -> dict:
    """O que a busca da escala AO LADO DA VISTA achou, em forma curta.

    🩸 10/09/2026 — MEDIDO E DESCARTADO, dentro do próprio instrumento. O
    reprocesso interno do job 135fdfac saiu "sem escala" com o carimbo dizendo
    `indicadas` — exatamente o gatilho da busca por vista. `_measure_page`
    guardava o resultado em `escala_por_vista`, e ele não entrava nem no log
    `pdfvec:sem-escala` nem no resumo da sombra. Impossível dizer se a busca
    recortou as vistas e não leu rótulo nenhum, ou se nem achou vista.

    🔑 Curto de propósito: `n` vistas recortadas e a escala lida em cada uma
    (None = sem rótulo legível). `bboxes` fica de fora: é longo e só serve pra
    depurar à mão.
    🔑 UMA decisão, dois consumidores: o resumo da sombra (`_run`) e o detalhe
    do log `pdfvec:sem-escala` (`main._saida_do_filho_pdfvec`). Resumir de novo
    em cada lado é o lado morto que esta casa persegue.

    Devolve None quando a busca não rodou (carimbo sem `indicadas`).
    """
    if not isinstance(r, dict):
        return None
    pv = r.get("escala_por_vista")
    err = r.get("err_escala_vista")
    if not isinstance(pv, dict) and not err:
        return None
    saida = {}
    if isinstance(pv, dict):
        saida["n"] = pv.get("n_vistas")
        saida["lidas"] = list(pv.get("por_vista") or [])[:12]
        # 23/09: a FONTE viaja junto. Uma prancha que lê tudo do texto sai com
        # `fonte=['esc','esc'] pagou=0` — e aí dá pra contar, no acervo, quanto
        # Vision a leitura do texto deixou de gastar.
        _f = pv.get("fonte")
        if _f:
            saida["fonte"] = list(_f)[:12]
        if pv.get("vision_pediu") is not None:
            saida["pagou"] = pv.get("vision_pediu")
        # 13/12: os rótulos "ESC 1:N" do texto da página inteira, quando a
        # busca por vista voltou vazia ({} = procurou e a folha não tem).
        _rot = pv.get("rotulos_na_pagina")
        if isinstance(_rot, dict):
            saida["rotulos"] = dict(list(_rot.items())[:4])
    if err:
        saida["erro"] = str(err)[:120]
    return saida


def medir_pagina_em_filho(pdf_path: str, page_index: int,
                         timeout_s: float = SHADOW_TIMEOUT_S) -> dict:
    """`_measure_page` num processo FILHO com teto de memória do kernel.

    🩸 Existe porque a sombra rodava a medição DENTRO do servidor. Um
    cronômetro não limita memória; só o kernel limita — foi a lição da queda de
    03/09, que a produção aprendeu e a sombra não.

    🔑 A RECEITA (teto, env, contrato de "sempre devolve dict", argumentos por
    argv) mora em `filho_protegido`. Em 09/09 eu escrevi aqui uma SEGUNDA cópia
    dela e horas depois a auditoria achou uma TERCEIRA porta com o mesmo risco,
    pública. Três cópias da mesma decisão é a doença da casa; aqui sobrou só o
    que é específico da sombra — o que rodar e por quanto tempo.
    """
    return filho_protegido.rodar(
        corpo=[
            "import sys, json",
            "sys.path.insert(0, sys.argv[1])",
            "from pdf_vector import _measure_page",
            "print(json.dumps(_measure_page(sys.argv[2], int(sys.argv[3]), '')))",
        ],
        argv=[os.path.dirname(os.path.abspath(__file__)),
              str(pdf_path), int(page_index)],
        timeout_s=timeout_s,
        rlimit_bytes=SHADOW_RLIMIT_BYTES,
        rotulo="filho da sombra")


def _run(page_units: list, job_id: str, api_key: str, log_fn, pular=None) -> None:
    # respiro pro fluxo pós-done (email/DB) terminar antes do trabalho pesado
    time.sleep(8)
    deadline = time.time() + BUDGET_S
    results: list[dict] = []
    seen: set[tuple] = set()
    _medidas = 0
    for unit in page_units:
        try:
            pdf_path, filename, _st, page_index = unit[0], unit[1], unit[2], unit[3]
        except Exception:
            continue
        k = (pdf_path, page_index)
        if k in seen:
            continue
        seen.add(k)
        # 🪤 O teto conta MEDIÇÃO, não linha gravada. Contando linha, um job em
        # que os 8 primeiros filhos da promoção morreram fecha com 8 recusas e
        # ZERO medição, sem nunca olhar as páginas 9 em diante — que podiam
        # medir perfeitamente. Skip continua sendo gravado (recusa registrada
        # não é silêncio), só não consome a cota.
        if _medidas >= MAX_PAGES:
            break
        if time.time() > deadline:
            results.append({"file": filename[:60], "page": page_index, "skip": "budget de tempo"})
            break
        # PASSO 7 (05/09), motivo ATUALIZADO em 09/09: a sombra não mede mais
        # "no servidor, sem teto" — ela usa o mesmo filho com RLIMIT de 2 GB da
        # promoção. A regra continua valendo por OUTRO motivo: a página que
        # estourou 2 GB lá vai estourar aqui também, e rodar é gastar o
        # cronômetro pra chegar no mesmo caixão. O skip fica REGISTRADO —
        # recusa de propósito não é silêncio.
        if k in (pular or ()):
            results.append({"file": filename[:60], "page": page_index,
                            "skip": "estourou 2 GB no filho da promoção — mesmo teto aqui"})
            continue
        try:
            if os.path.getsize(pdf_path) > MAX_FILE_MB * 1024 * 1024:
                results.append({"file": filename[:60], "page": page_index, "skip": "arquivo grande"})
                continue
        except OSError:
            results.append({"file": filename[:60], "page": page_index, "skip": "arquivo sumiu"})
            continue
        try:
            # o filho não conhece o `deadline` do laço; sem passar o resto do
            # orçamento, a thread vive BUDGET_S + SHADOW_TIMEOUT_S.
            _sobra = max(30.0, deadline - time.time())
            _r = medir_pagina_em_filho(pdf_path, page_index,
                                       timeout_s=min(SHADOW_TIMEOUT_S, _sobra))
            _r.setdefault("file", filename[:60])
            _r.setdefault("page", page_index)
            if not _r.get("skip"):
                _medidas += 1
            results.append(_r)
        except Exception as e:  # nunca derrubar o processo por causa do shadow
            results.append({"file": filename[:60], "page": page_index,
                            "err": f"{type(e).__name__}: {e}"[:120]})

    if not results:
        # 🚨 Sair calado aqui é indistinguível de "a sombra nem rodou". Medido
        # em 12/08 no job de cliente-NN (428d2688, 3 PDFs): ZERO evento pdfvec no
        # banco, e não dava pra saber qual das seis saídas mudas tinha disparado.
        # PDF é o caminho mais cego que temos — 38 envios, 27 sem medir nada.
        try:
            log_fn("pdfvec:shadow", json.dumps(
                {"v": 2, "n": 0, "skip": "nenhuma página processada",
                 "recebidas": len(page_units)}, ensure_ascii=False),
                job_id, severity="info")
        except Exception:
            pass
        return
    try:
        # 🪤 A coluna do log corta em 2.000 caracteres. Despejar o dict inteiro
        # (que traz nomes de camada, contagens etc.) fazia justamente os projetos
        # GRANDES — mais páginas, JSON mais longo — serem truncados. E são eles a
        # evidência que interessa: em 30/07 os 3 jobs do cliente cliente-30, os únicos
        # com CAD do MESMO projeto pra comparar, estavam todos cortados em 2000.
        # Agora grava só o que decide se o leitor vetorial sai da sombra.
        def _resumo(r: dict) -> dict:
            # 🚨 Conserto 2 de 15/08 (feito 30/08): `cotas_derivacao` era
            # CALCULADO e jogado fora aqui — a 3ª fonte falhou 40 vezes e
            # ninguém soube por quê. Keep-list que descarta evidência é o
            # mesmo vício da keep-list de `meta` da auditoria de 27/08.
            # 🩸 09/09/2026 — A PAREDE ERA MEDIDA E JOGADA FORA AQUI.
            # `_measure_page` roda `detect_walls` e devolve `walls_m`, `n_walls`
            # e `err_walls` — e nenhum dos três estava nesta lista. Resultado:
            # **ZERO página** com `walls_m` no banco, em todos os dias.
            # 🪤 E o custo não é só perder o número: eu passei a ler a AUSÊNCIA
            # DE REGISTRO como ausência de MEDIÇÃO, e quase concluí "o motor
            # acha ambiente e não acha parede em 78% das páginas" — afirmação
            # que o dado não sustenta. É o mesmo erro do `poligonos=0`, que eu
            # tinha apontado poucas horas antes, no mesmo dia.
            # 🔑 Isso importa porque a parede é o gargalo do PDF: as linhas em
            # `ml` saem 83,3% zeradas, e os 789 m² de parede zerados (86,8% de
            # todo o m² perdido no PDF) dependem de comprimento × pé-direito.
            # Sem `walls_m` no log não dá pra saber se falta MEDIR ou falta
            # ENTREGAR — e são consertos completamente diferentes.
            keep = ("file", "page", "scale", "scale_src", "n_rooms",
                    "rooms_m2", "rooms_perim_m",
                    "n_grupos", "grupo_maior_m2", "grupo_maior_comodos",
                    "envelope_m2", "envelope_m2_150", "envelope_top",
                    "cotas_derivacao", "err_cotas_derive", "err_cotas",
                    "scale_derivada_por_cota", "skip", "err",
                    "walls_m", "n_walls", "err_walls",
                    # 🩸 10/09/2026 — MEDI A LACUNA INTEIRA em vez de tapar
                    # buraco a buraco: `_measure_page` produz 44 campos e esta
                    # lista gravava 21. Três vezes num dia eu quis decidir algo
                    # e o campo não estava aqui (parede, polígono, viewport).
                    # 🔑 Entram os que RESPONDEM uma pergunta que eu já tive:
                    #  • escala foi PROVADA por cota, ou é declaração?
                    #  • havia outro viewport pra escolher, ou só o de detalhe?
                    #  • a escala é exata ou aproximada?
                    #  • o carimbo disse "indicadas"?
                    #  • por que o passo falhou?
                    # 🚫 NÃO entram os de memória/tempo: eles já têm log próprio
                    # (`pdfvec:memoria`) e aqui só gastariam orçamento.
                    "escala_validada", "cotas_batem", "cotas_encontradas",
                    "cotas_segunda",
                    "n_viewports", "n_views", "scale_snapped", "indicadas",
                    "err_rooms", "err_viewport", "err_carimbo", "err_views",
                    "err_escala_vista",
                    # 02/10/2026 (H87): a linha de cota desmentiu a prova?
                    "prova_desmentida", "err_prova_juiz",
                    # 🩸 10/09/2026: qual leitor fez o parse (rápido ou pdfminer)
                    "parse_leitor", "err_parse_rapido")
            d = {k: r[k] for k in keep if r.get(k) is not None}
            if isinstance(d.get("file"), str):
                d["file"] = d["file"][:34]
            # 🚨 O `err` do filho morto traz até 400 chars de stderr. Com 8
            # páginas mortas isso passa dos 2.000 da coluna e o corte parte o
            # JSON no meio — a linha inteira vira ilegível e leva junto as
            # páginas que mediram bem. É a reabertura literal do incidente de
            # 30/07 que o comentário acima registra.
            # 🪤 TODO campo de erro truncado, por PREFIXO — não por lista.
            # Lista de exceção envelhece: `err_walls` entrou ontem e eu tive
            # que lembrar de acrescentá-lo aqui. O próximo `err_*` já nasce
            # cortado.
            for _k in list(d):
                if _k.startswith("err") and isinstance(d.get(_k), str):
                    d[_k] = d[_k][:120]
            # 🩸 10/09/2026: o que a busca da escala ao lado da vista achou —
            # calculado pelo filho e descartado aqui até hoje. Forma curta e
            # decisão única em `rastro_da_escala_por_vista`.
            _pv = rastro_da_escala_por_vista(r)
            if _pv:
                d["escala_por_vista"] = _pv
            # 🩸 10/09/2026: filho que morreu ou estourou o tempo diz até onde
            # chegou (foto por etapa). Curto: só a etapa e o tempo.
            _ft = r.get("foto")
            if isinstance(_ft, dict) and _ft.get("etapa"):
                d["foto_etapa"] = str(_ft.get("etapa"))[:20]
                if _ft.get("t") is not None:
                    d["foto_t"] = _ft.get("t")
            return d

        _tot = 0.0
        for r in results:
            try:
                _tot += float(r.get("rooms_m2") or 0)
            except (TypeError, ValueError):
                pass
        _unicas = len({(x[0], x[3]) for x in page_units if len(x) > 3})
        # 🚨 `n` é MEDIÇÃO. Contando toda linha, 8 filhos mortos viravam
        # "8 de 8 página(s) medida(s)" — zero medição registrada como cobertura
        # de 100%, no instrumento com que eu decido se o leitor vetorial sai da
        # sombra. `tentadas` guarda o outro número.
        _n_medidas = sum(1 for r in results if not r.get("skip"))

        # 🚨 O PAYLOAD PASSA A CABER POR CONSTRUÇÃO, não por corte cego.
        # 🩸 A coluna do error_log corta em 2.000 caracteres. Cortar no fim
        # parte o JSON no meio e a linha inteira vira ilegível — leva junto as
        # páginas que mediram bem. Já aconteceu (30/07) e voltou a acontecer
        # quando o `err` do filho morto entrou com 400 chars.
        # 🔑 Agora as páginas entram enquanto couberem e o resumo DIZ quantas
        # ficaram de fora. Sem isto, cada campo novo na keep-list é uma roleta:
        # o log some em silêncio no dia em que o job tiver páginas demais.
        _TETO = 1900
        def _monta(pgs, cortadas):
            base = {"v": 2, "n": _n_medidas, "de": _unicas,
                    "tentadas": len(results),
                    "rooms_m2_total": round(_tot, 1), "pages": pgs}
            if cortadas:
                base["cortadas"] = cortadas
            return json.dumps(base, ensure_ascii=False)

        _resumos = [_resumo(r) for r in results]
        _cabem = list(_resumos)
        payload = _monta(_cabem, 0)
        while len(payload) > _TETO and _cabem:
            _cabem.pop()
            payload = _monta(_cabem, len(_resumos) - len(_cabem))
        log_fn("pdfvec:shadow", payload[:2000], job_id, severity="info")
        print(f"[pdfvec] shadow {job_id}: {_n_medidas} medida(s), "
              f"{len(results) - _n_medidas} pulada(s), de {_unicas}")
    except Exception as e:
        print(f"[pdfvec] shadow log falhou: {e}")


def shadow_measure_async(page_units: list, job_id: str, api_key: str, log_fn, pular=None) -> None:
    """Dispara o shadow em thread daemon. page_units = lista de tuplas
    (pdf_path, filename, sheet_type, page_index, ...) do process_job."""
    # 🪤 As duas saídas abaixo eram MUDAS. "Desligado por env" e "sem páginas"
    # são diagnósticos OPOSTOS e viravam a mesma ausência no banco — o mesmo
    # vício que fez o preview de prancha ficar 100% quebrado por meses sem
    # ninguém notar. Agora cada uma diz seu nome.
    def _av(motivo, extra=None):
        try:
            log_fn("pdfvec:shadow", json.dumps(
                {"v": 2, "n": 0, "skip": motivo, **(extra or {})},
                ensure_ascii=False), job_id, severity="info")
        except Exception:
            pass

    if os.environ.get("PDFVEC_SHADOW", "1") == "0":
        _av("desligado por PDFVEC_SHADOW=0")
        return
    if not page_units:
        _av("nenhuma página de PDF chegou ao shadow")
        return
    # 🚨 A SÉTIMA SAÍDA MUDA (12/08/2026). Instrumentei seis e o caminho AINDA
    # ficou calado no job do Hospital 2 de julho (70556e26, 1 PDF): nenhum
    # evento pdfvec, com o código já no ar desde as 09:40 (conferido no stage
    # `boot`, v 044eee9e).
    # Motivo: os seis avisos moram DENTRO da thread — e ela é daemon, dorme 8s
    # antes de começar e trabalha por minutos. Se o processo reinicia nesse
    # meio (o Render reinicia sozinho), ela morre sem executar UMA linha de
    # registro, e "não disparou" fica idêntico a "disparou e não achou".
    # Este log sai ANTES, no fluxo síncrono do job: se ele existe e o resultado
    # não, a thread morreu no caminho — que é uma resposta, não um silêncio.
    try:
        log_fn("pdfvec:shadow", json.dumps(
            {"v": 2, "fase": "disparado", "paginas": len(page_units)},
            ensure_ascii=False), job_id, severity="info")
    except Exception:
        pass
    try:
        t = threading.Thread(target=_run,
                             args=(list(page_units), job_id, api_key, log_fn, set(pular or ())),
                             daemon=True, name=f"pdfvec-shadow-{job_id}")
        t.start()
    except Exception as e:
        _av(f"thread não iniciou: {type(e).__name__}: {e}"[:120])
