# -*- coding: utf-8 -*-
"""SOMBRA do perímetro por ambiente: a face em volta da área escrita bate com ela? (06/12/2026)

🩸 Rodapé, pintura e revestimento saem em branco porque o motor não tem o
perímetro de cada ambiente. A sombra de cômodos que existe acorda depois do job
e em 30 dias achou o arquivo já apagado em 100 de 109 projetos — e não compara
com a área escrita.

🔑 Esta roda DENTRO da extração e SÓ registra (log `motor:perimetro-em-sombra`):
quantas áreas escritas, em quantas há face fechada em volta, em quantas a área
bate (±3 %). Nada vai pro prompt nem pra planilha. PERIMETRO_EM_SOMBRA=0 desliga.

🪤 Nomes e layers FICTÍCIOS (repositório público, regra nº6).
"""
import os
import sys

import ezdxf

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
import dxf_perimetro_sombra as ps  # noqa: E402

T = dx.TextAnnotation


def _ret(x0, y0, w, h):
    """Os 4 lados de um retângulo, como LINEs soltas (é assim que parede é desenhada)."""
    a, b, c, d = (x0, y0), (x0 + w, y0), (x0 + w, y0 + h), (x0, y0 + h)
    return [(a, b), (b, c), (c, d), (d, a)]


def _sala(x0=0.0, y0=0.0, w=4.0, h=3.0):
    return _ret(x0, y0, w, h)


# ── a régua: face × área escrita ─────────────────────────────────────────────

def test_a_face_que_bate_com_a_area_escrita_da_o_perimetro():
    r = ps.medir(_sala(), [(12.0, 2.0, 1.5)])
    assert (r["com_face"], r["bate3"], r["bate3_cheia"]) == (1, 1, 1)
    assert r["perimetro_m"] == 14.0 and r["area_m2"] == 12.0 and r["razoes"] == [1.0]


def test_CONTROLE_area_escrita_diferente_nao_bate_e_nao_da_perimetro():
    r = ps.medir(_sala(), [(20.0, 2.0, 1.5)])
    assert r["com_face"] == 1 and r["bate3"] == r["bate3_cheia"] == r["bate10"] == 0
    assert r["perimetro_m"] == 0.0 and r["razoes"] == [0.6]


def test_a_folga_e_de_tres_por_cento():
    assert ps.medir(_sala(), [(12.0 / 1.029, 2.0, 1.5)])["bate3"] == 1
    r = ps.medir(_sala(), [(12.0 / 1.05, 2.0, 1.5)])
    assert r["bate3"] == 0 and r["bate10"] == 1 and r["perimetro_m"] == 0.0


def test_o_movel_fechado_dentro_do_comodo_nao_estraga_o_contorno():
    """A face do cômodo ganha um buraco; o contorno de fora continua o do cômodo."""
    segs = _sala() + _ret(0.5, 0.5, 1.5, 1.0)                  # um móvel de 1,5 m²
    r = ps.medir(segs, [(12.0, 3.0, 2.0)])
    assert r["com_face"] == 1 and r["bate3"] == 0 and r["bate3_cheia"] == 1
    assert r["perimetro_m"] == 14.0


def test_a_etiqueta_em_cima_do_movel_cai_na_face_do_movel_e_nao_bate():
    segs = _sala() + _ret(0.5, 0.5, 1.5, 1.0)
    r = ps.medir(segs, [(12.0, 1.0, 1.0)])
    assert r["com_face"] == 1 and r["bate3_cheia"] == 0 and r["razoes"] == [0.12]


def test_o_traco_que_corta_o_comodo_ao_meio_faz_a_area_nao_bater():
    """Limite conhecido do método: paginação de piso, projeção, eixo."""
    segs = _sala() + [((2.0, 0.0), (2.0, 3.0))]
    r = ps.medir(segs, [(12.0, 1.0, 1.5)])
    assert r["com_face"] == 1 and r["bate3_cheia"] == 0 and r["razoes"] == [0.5]


def test_comodo_aberto_nao_tem_face():
    segs = [s for s in _sala()][:3] + [((0.0, 3.0), (0.0, 1.5))]   # falta 1,5 m de parede
    r = ps.medir(segs, [(12.0, 2.0, 1.5)])
    assert r["com_face"] == 0 and r["faces"] == 0


def _sala_com_vao(vao):
    """4 × 3 com um vão de `vao` metros na parede de baixo (a porta)."""
    return [((0.0, 0.0), (1.0, 0.0)), ((1.0 + vao, 0.0), (4.0, 0.0)),
            ((4.0, 0.0), (4.0, 3.0)), ((4.0, 3.0), (0.0, 3.0)), ((0.0, 3.0), (0.0, 0.0))]


def test_o_vao_da_porta_so_fecha_na_passada_da_porta():
    r = ps.medir(_sala_com_vao(0.9), [(12.0, 2.0, 1.5)])
    assert (r["com_face"], r["bate3"], r["perimetro_m"]) == (0, 0, 0.0)
    assert (r["porta_com_face"], r["porta_bate3"], r["porta_perimetro_m"]) == (1, 1, 14.0)
    assert r["porta_area_m2"] == 12.0


def test_CONTROLE_vao_maior_que_porta_nao_fecha_em_nenhuma():
    r = ps.medir(_sala_com_vao(1.5), [(12.0, 2.0, 1.5)])
    assert r["com_face"] == 0 and r["porta_com_face"] == 0


def test_a_conta_e_em_centimetro_vao_de_quarenta_nao_fecha_como_desenhado():
    """🪤 Em metro, a régua de ponta solta do montador (grade de 0,5) juntava
    pontas a 40 cm e a sala fechava sem ninguém ter mandado."""
    r = ps.medir(_sala_com_vao(0.4), [(12.0, 2.0, 1.5)])
    assert r["com_face"] == 0 and r["porta_bate3"] == 1


def test_o_residuo_de_meio_centimetro_fecha_como_desenhado():
    r = ps.medir(_sala_com_vao(0.004), [(12.0, 2.0, 1.5)])
    assert r["bate3"] == 1 and r["perimetro_m"] == 14.0


def test_a_segunda_passada_nao_roda_se_a_primeira_foi_cara(monkeypatch):
    monkeypatch.setattr(ps, "PORTA_SO_SE_ATE_S", -1.0)
    r = ps.medir(_sala(), [(12.0, 2.0, 1.5)])
    assert r["bate3"] == 1 and r["porta_pulou"] == 1 and "porta_bate3" not in r
    assert " porta=pulou " in ps.resumo_do_registro(dict(r, rotulos=3, totais=0, segs=4, secs=9.1))


def test_etiqueta_fora_de_qualquer_face_nao_conta():
    r = ps.medir(_sala(), [(12.0, 9.0, 9.0), (0.0, 2.0, 1.5)])
    assert r["com_face"] == 0 and r["faces"] == 1


def test_duas_salas_vizinhas_cada_etiqueta_com_a_sua():
    segs = _sala(0, 0, 4, 3) + _sala(4, 0, 2, 3)
    r = ps.medir(segs, [(12.0, 2.0, 1.5), (6.0, 5.0, 1.5)])
    assert r["bate3"] == 2 and r["perimetro_m"] == 24.0 and r["area_m2"] == 18.0


def test_sem_traco_nenhum_devolve_zeros():
    r = ps.medir([], [(12.0, 2.0, 1.5)])
    assert r["faces"] == 0 and r["com_face"] == 0


# ── as etiquetas ─────────────────────────────────────────────────────────────

def _etiquetas(salas, fator=1.0, total=False):
    """Nome em cima, área embaixo, no meio de cada sala (em unidades do desenho)."""
    ts = []
    for n, (x0, y0, w, h) in enumerate(salas):
        cx, cy = (x0 + w / 2) / fator, (y0 + h / 2) / fator
        ts.append(T("ARQ-TXT", "SALA %d" % (n + 1), (cx, cy + 0.35 / fator), 0.2 / fator))
        ts.append(T("ARQ-TXT", ("%.2f m²" % (w * h)).replace(".", ","), (cx, cy), 0.2 / fator))
    if total:
        ts.append(T("ARQ-TXT", "ÁREA TOTAL", (50 / fator, 50.35 / fator), 0.2 / fator))
        ts.append(T("ARQ-TXT", "999,00 m²", (50 / fator, 50 / fator), 0.2 / fator))
    return ts


SALAS = [(0, 0, 4, 3), (4, 0, 2, 3), (0, 3, 6, 2)]


def test_as_etiquetas_vem_em_metros_e_o_total_fica_de_fora():
    rot, totais = ps.rotulos_de_ambiente(_etiquetas(SALAS, total=True), 1.0)
    assert sorted(r[0] for r in rot) == [6.0, 12.0, 12.0] and totais == 1
    rot_cm, _t = ps.rotulos_de_ambiente(_etiquetas(SALAS, fator=0.01), 0.01)
    assert sorted((round(r[1], 2), round(r[2], 2)) for r in rot_cm) == sorted(
        (round(r[1], 2), round(r[2], 2)) for r in rot)


# ── o arquivo inteiro ────────────────────────────────────────────────────────

def _modelo(salas=SALAS, fator=1.0, extra=None):
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()
    for x0, y0, w, h in salas:
        for a, b in _ret(x0 / fator, y0 / fator, w / fator, h / fator):
            msp.add_line(a, b, dxfattribs={"layer": "ARQ-PAREDE"})
    if extra:
        extra(msp)
    return msp


def test_o_registro_do_arquivo_com_tres_ambientes():
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert (reg["rotulos"], reg["totais"], reg["com_face"], reg["bate3"]) == (3, 0, 3, 3)
    assert reg["perimetro_m"] == 14.0 + 10.0 + 16.0 and reg["segs"] == 12 and "pulou" not in reg


def test_em_centimetro_o_fator_leva_tudo_pra_metro():
    reg = ps.perimetro_em_sombra(_modelo(fator=0.01), _etiquetas(SALAS, fator=0.01), 0.01)
    assert reg["bate3"] == 3 and reg["perimetro_m"] == 40.0


def test_polilinha_fechada_tambem_e_parede():
    def _poli(msp):
        msp.add_lwpolyline([(10, 0), (13, 0), (13, 3), (10, 3)], close=True, dxfattribs={"layer": "ARQ-PAREDE"})
    salas = SALAS[:2]
    ts = _etiquetas(salas + [(10, 0, 3, 3)])
    reg = ps.perimetro_em_sombra(_modelo(salas, extra=_poli), ts, 1.0)
    assert reg["bate3"] == 3 and reg["perimetro_m"] == 14.0 + 10.0 + 12.0


def test_CONTROLE_com_menos_de_tres_areas_escritas_nao_roda():
    assert ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS[:2]), 1.0) == {}
    assert ps.perimetro_em_sombra(_modelo(), [], 1.0) == {}


def test_sem_fator_nao_roda():
    for f in (0, None, "", -1, "x"):
        r = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), f)
        assert r == {} or r.get("pulou") == "erro", f
    assert ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 0) == {}


def test_o_traco_longe_das_etiquetas_nao_e_lido():
    def _longe(msp):
        for a, b in _ret(500, 500, 4, 3):
            msp.add_line(a, b, dxfattribs={"layer": "ARQ-PAREDE"})
    reg = ps.perimetro_em_sombra(_modelo(extra=_longe), _etiquetas(SALAS), 1.0)
    assert reg["segs"] == 12 and reg["bate3"] == 3


def test_arquivo_grande_demais_desiste_e_diz(monkeypatch):
    monkeypatch.setattr(ps, "MAX_SEGS", 5)
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert reg["pulou"] == "segmentos-demais" and reg["rotulos"] == 3 and "bate3" not in reg


def test_se_a_montagem_quebrar_o_registro_diz_e_nao_levanta(monkeypatch):
    def _quebra(*_a, **_k):
        raise MemoryError("sem memória")
    monkeypatch.setattr(ps, "medir", _quebra)
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert reg["pulou"] == "erro" and reg["erro"].startswith("MemoryError")


# ── a linha do log ───────────────────────────────────────────────────────────

def test_a_linha_do_log_tem_os_numeros_que_decidem():
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    ln = ps.resumo_do_registro(reg)
    assert ln.startswith("rotulos=3 totais=0 com_face=3 bate3=3 bate3_cheia=3 bate10=3 bate10_cheia=3 "
                         "perimetro_m=40.0 area_m2=30.0 porta_com_face=3 porta_bate3=3 porta_bate3_cheia=3 "
                         "porta_bate10_cheia=3 porta_perimetro_m=40.0 porta_area_m2=30.0 porta_faces=3 "
                         "segs=12 faces=3 secs=")
    assert ln.endswith("razoes=[1.00,1.00,1.00]")
    assert ps.resumo_do_registro({}) == "" and ps.resumo_do_registro(None) == ""


def test_a_linha_do_log_de_quem_pulou_diz_o_motivo():
    ln = ps.resumo_do_registro({"rotulos": 7, "totais": 1, "segs": 30001, "pulou": "segmentos-demais", "secs": 0.4})
    assert ln == "rotulos=7 totais=1 segs=30001 pulou=segmentos-demais  secs=0.4"


# ── a leitura só com os layers de parede (01/01/2027) ────────────────────────
# 🩸 Três semanas de registro: a área bate em 1 de cada 10 etiquetas, e o erro
# mais comum é a face MENOR que o cômodo. A leitura repete a conta só com o
# traço dos layers de parede e grava ao lado (`parede_*`). Só registro.

def _corta_a_sala_1(layer):
    """Um traço de fora a fora na SALA 1 (4 × 3), a 1 m da parede, no layer dado:
    a etiqueta (no meio da sala) fica na face de 9 m²."""
    def _f(msp):
        msp.add_line((1.0, 0.0), (1.0, 3.0), dxfattribs={"layer": layer})
    return _f


def test_o_traco_do_movel_corta_a_face_e_a_leitura_so_de_parede_fecha():
    reg = ps.perimetro_em_sombra(_modelo(extra=_corta_a_sala_1("ARQ-MOBILIARIO")),
                                 _etiquetas(SALAS), 1.0)
    assert (reg["com_face"], reg["bate3_cheia"], reg["menor"], reg["maior"]) == (3, 2, 1, 0)
    assert (reg["parede_com_face"], reg["parede_bate3_cheia"], reg["parede_menor"]) == (3, 3, 0)
    assert reg["perimetro_m"] == 10.0 + 16.0 and reg["parede_perimetro_m"] == 40.0
    assert (reg["segs"], reg["parede_segs"]) == (13, 12)
    assert reg["parede_porta_bate3_cheia"] == 3


def test_CONTROLE_o_traco_no_layer_da_parede_corta_as_duas_leituras():
    reg = ps.perimetro_em_sombra(_modelo(extra=_corta_a_sala_1("ARQ-PAREDE")),
                                 _etiquetas(SALAS), 1.0)
    assert reg["bate3_cheia"] == 2 and reg["parede_bate3_cheia"] == 2
    assert reg["parede_menor"] == 1 and reg["parede_segs"] == 13


def test_a_hachura_da_parede_nao_entra_na_leitura_de_parede():
    """O layer do preenchimento mora junto da parede e não é o traço dela."""
    reg = ps.perimetro_em_sombra(_modelo(extra=_corta_a_sala_1("ARQ-PAREDE-HACHURA")),
                                 _etiquetas(SALAS), 1.0)
    assert reg["bate3_cheia"] == 2 and reg["parede_bate3_cheia"] == 3 and reg["parede_segs"] == 12


def test_sem_layer_com_nome_de_parede_a_leitura_diz_que_nao_ha_traco():
    doc = ezdxf.new("R2018")
    msp = doc.modelspace()
    for x0, y0, w, h in SALAS:
        for a, b in _ret(x0, y0, w, h):
            msp.add_line(a, b, dxfattribs={"layer": "0"})
    reg = ps.perimetro_em_sombra(msp, _etiquetas(SALAS), 1.0)
    assert reg["bate3"] == 3 and reg["perimetro_m"] == 40.0
    assert reg["parede_pulou"] == "sem-traco" and reg["parede_segs"] == 0
    assert "parede_com_face" not in reg
    assert " parede=pulou:sem-traco parede_segs=0 razoes=" in ps.resumo_do_registro(reg)


def _moveis(n):
    def _f(msp):
        for i in range(n):
            msp.add_line((0.2 + i * 0.1, 0.2), (0.2 + i * 0.1, 0.4), dxfattribs={"layer": "ARQ-MOBILIARIO"})
    return _f


def test_o_arquivo_que_passa_do_teto_ainda_ganha_a_leitura_de_parede(monkeypatch):
    """Traço demais no desenho inteiro, e o da parede cabe."""
    monkeypatch.setattr(ps, "MAX_SEGS", 14)
    reg = ps.perimetro_em_sombra(_modelo(extra=_moveis(10)), _etiquetas(SALAS), 1.0)
    assert reg["pulou"] == "segmentos-demais" and "bate3" not in reg
    assert (reg["parede_segs"], reg["parede_bate3_cheia"], reg["parede_perimetro_m"]) == (12, 3, 40.0)
    ln = ps.resumo_do_registro(reg)
    assert " pulou=segmentos-demais " in ln and " parede_bate3_cheia=3 " in ln


def test_CONTROLE_a_parede_tem_teto_proprio_e_diz_quando_passa(monkeypatch):
    """O teto da parede é menor que o da leitura inteira: é custo que se soma."""
    assert ps.PAREDE_MAX_SEGS < ps.MAX_SEGS
    monkeypatch.setattr(ps, "PAREDE_MAX_SEGS", 5)
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert reg["bate3"] == 3 and "pulou" not in reg                  # a inteira mediu
    assert reg["parede_pulou"] == "segmentos-demais" and reg["parede_segs"] == 6
    assert "parede_com_face" not in reg
    assert " parede=pulou:segmentos-demais parede_segs=6 razoes=" in ps.resumo_do_registro(reg)


def test_as_duas_passam_do_teto_e_a_linha_diz_as_duas(monkeypatch):
    monkeypatch.setattr(ps, "MAX_SEGS", 5)
    monkeypatch.setattr(ps, "PAREDE_MAX_SEGS", 5)
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert reg["pulou"] == "segmentos-demais" and reg["parede_pulou"] == "segmentos-demais"
    assert ps.resumo_do_registro(reg).endswith(" parede=pulou:segmentos-demais parede_segs=6")


def test_a_leitura_de_parede_se_desliga_sozinha(monkeypatch):
    com = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    monkeypatch.setenv("PERIMETRO_SOMBRA_SO_PAREDE", "0")
    sem = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert [k for k in com if k.startswith("parede_")] and not [k for k in sem if k.startswith("parede_")]
    assert {k: v for k, v in com.items() if not k.startswith("parede_") and k != "secs"} == {
        k: v for k, v in sem.items() if k != "secs"}
    assert "parede" not in ps.resumo_do_registro(sem)


def test_a_leitura_de_parede_nao_roda_se_o_arquivo_ja_foi_caro(monkeypatch):
    monkeypatch.setattr(ps, "PAREDE_SO_SE_ATE_S", -1.0)
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert reg["bate3"] == 3 and reg["parede_pulou"] == "tempo" and "parede_segs" not in reg
    assert " parede=pulou:tempo parede_segs=- razoes=" in ps.resumo_do_registro(reg)


def test_se_a_leitura_de_parede_quebrar_o_registro_da_inteira_fica(monkeypatch):
    de_verdade = ps.segmentos_do_modelo

    def _quebra_na_parede(msp, fator, caixa, teto, so_layer=None):
        if so_layer is not None:
            raise MemoryError("sem memória")
        return de_verdade(msp, fator, caixa, teto)
    monkeypatch.setattr(ps, "segmentos_do_modelo", _quebra_na_parede)
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert (reg["bate3"], reg["perimetro_m"]) == (3, 40.0) and "pulou" not in reg
    assert reg["parede_pulou"] == "erro" and reg["parede_erro"].startswith("MemoryError")
    assert " parede=pulou:erro parede_segs=- parede_erro=MemoryError: " in ps.resumo_do_registro(reg)


def test_sem_traco_nenhum_a_leitura_de_parede_nem_roda():
    doc = ezdxf.new("R2018")
    reg = ps.perimetro_em_sombra(doc.modelspace(), _etiquetas(SALAS), 1.0)
    assert reg["pulou"] == "sem-traco" and not [k for k in reg if k.startswith("parede_")]


def test_o_leitor_de_trechos_so_filtra_quando_mandam():
    msp = _modelo(extra=_corta_a_sala_1("ARQ-MOBILIARIO"))
    caixa = (-1, -1, 10, 10)
    perguntas = []

    def _so_parede(nome):
        perguntas.append(nome)
        return nome == "ARQ-PAREDE"
    assert len(ps.segmentos_do_modelo(msp, 1.0, caixa, 99)) == 13
    assert len(ps.segmentos_do_modelo(msp, 1.0, caixa, 99, so_layer=_so_parede)) == 12
    assert sorted(perguntas) == ["ARQ-MOBILIARIO", "ARQ-PAREDE"]      # uma pergunta por layer


def test_a_regua_conta_para_que_lado_a_face_erra():
    cortada = ps.medir(_sala() + [((2.0, 0.0), (2.0, 3.0))], [(12.0, 1.0, 1.5)])
    assert (cortada["menor"], cortada["maior"]) == (1, 0)
    grande = ps.medir(_sala(), [(6.0, 2.0, 1.5)])               # a face é o dobro do escrito
    assert (grande["menor"], grande["maior"]) == (0, 1)
    certa = ps.medir(_sala(), [(12.0 / 1.05, 2.0, 1.5)])        # dentro dos 10 %
    assert (certa["menor"], certa["maior"]) == (0, 0)


def test_a_linha_do_log_traz_o_lado_do_erro_e_a_parede_antes_das_razoes():
    reg = ps.perimetro_em_sombra(_modelo(extra=_corta_a_sala_1("ARQ-MOBILIARIO")),
                                 _etiquetas(SALAS), 1.0)
    ln = ps.resumo_do_registro(reg)
    meio = ln[ln.index(" secs="):ln.index(" razoes=[")]
    assert " menor=1 maior=0 parede_segs=12 parede_com_face=3 parede_bate3_cheia=3 " in meio
    assert (" parede_bate10_cheia=3 parede_menor=0 parede_maior=0 parede_perimetro_m=40.0 "
            "parede_porta_com_face=3 parede_porta_bate3_cheia=3 parede_porta_bate10_cheia=3 "
            "parede_porta_perimetro_m=40.0 parede_secs=") in meio
    assert len(ln) < 900                                       # o log guarda 2000


def test_na_parede_o_como_desenhado_e_a_porta_ficam_cada_um_no_seu_campo():
    """A SALA 1 com o vão da porta aberto: como desenhado não fecha; com a
    ponte da porta fecha. Os dois números da parede não se misturam."""
    def _sala_aberta(msp):
        for a, b in _sala_com_vao(0.9):
            msp.add_line(a, b, dxfattribs={"layer": "ARQ-PAREDE"})
    reg = ps.perimetro_em_sombra(_modelo(SALAS[1:], extra=_sala_aberta), _etiquetas(SALAS), 1.0)
    assert (reg["com_face"], reg["porta_com_face"]) == (2, 3)
    assert (reg["parede_com_face"], reg["parede_bate3_cheia"], reg["parede_bate10_cheia"]) == (2, 2, 2)
    assert (reg["parede_perimetro_m"], reg["parede_area_m2"]) == (10.0 + 16.0, 18.0)
    assert (reg["parede_porta_com_face"], reg["parede_porta_bate3_cheia"],
            reg["parede_porta_bate10_cheia"], reg["parede_porta_perimetro_m"]) == (3, 3, 3, 40.0)
    ln = ps.resumo_do_registro(reg)
    assert " parede_com_face=2 parede_bate3_cheia=2 " in ln and " parede_perimetro_m=26.0 " in ln
    assert " parede_porta_com_face=3 parede_porta_bate3_cheia=3 " in ln
    assert " parede_porta_perimetro_m=40.0 " in ln


def test_a_parede_sem_a_passada_da_porta_diz_que_pulou(monkeypatch):
    monkeypatch.setattr(ps, "PORTA_SO_SE_ATE_S", -1.0)
    reg = ps.perimetro_em_sombra(_modelo(), _etiquetas(SALAS), 1.0)
    assert reg["parede_bate3_cheia"] == 3 and "parede_porta_com_face" not in reg
    assert " parede_porta=pulou parede_secs=" in ps.resumo_do_registro(reg)


# ── ligado na extração e no log ──────────────────────────────────────────────

def _dxf_tres_salas(tmp_path):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    for n, (x0, y0, w, h) in enumerate(SALAS):
        for a, b in _ret(x0, y0, w, h):
            msp.add_line(a, b, dxfattribs={"layer": "ARQ-PAREDE"})
        cx, cy = x0 + w / 2, y0 + h / 2
        msp.add_text("SALA %d" % (n + 1), dxfattribs={"height": 0.2, "layer": "ARQ-TXT", "insert": (cx, cy + 0.35)})
        msp.add_text(("%.2f m²" % (w * h)).replace(".", ","),
                     dxfattribs={"height": 0.2, "layer": "ARQ-TXT", "insert": (cx, cy)})
    p = str(tmp_path / "planta.dxf")
    doc.saveas(p)
    return p


def test_a_extracao_guarda_o_registro_e_o_prompt_nao_muda(tmp_path, monkeypatch):
    arq = _dxf_tres_salas(tmp_path)
    monkeypatch.delenv("PERIMETRO_EM_SOMBRA", raising=False)
    ex = dx.extract_dxf(arq)
    reg = ex.metadata["perimetro_em_sombra"]
    assert (reg["rotulos"], reg["bate3"], reg["perimetro_m"]) == (3, 3, 40.0)
    com = ex.to_structured_prompt()
    assert "perimetro_em_sombra" not in com and "perimetro" not in com.lower()
    monkeypatch.setenv("PERIMETRO_EM_SOMBRA", "0")
    ex0 = dx.extract_dxf(arq)
    assert "perimetro_em_sombra" not in ex0.metadata
    assert ex0.to_structured_prompt() == com
    sem = dict(ex.metadata)
    sem.pop("perimetro_em_sombra")
    assert sem == ex0.metadata


def test_CONTROLE_arquivo_sem_area_escrita_nao_ganha_registro(tmp_path, monkeypatch):
    monkeypatch.delenv("PERIMETRO_EM_SOMBRA", raising=False)
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    for a, b in _ret(0, 0, 4, 3):
        doc.modelspace().add_line(a, b, dxfattribs={"layer": "ARQ-PAREDE"})
    p = str(tmp_path / "sem.dxf")
    doc.saveas(p)
    assert "perimetro_em_sombra" not in dx.extract_dxf(p).metadata


def test_se_a_sombra_quebrar_a_extracao_segue(tmp_path, monkeypatch):
    monkeypatch.delenv("PERIMETRO_EM_SOMBRA", raising=False)

    def _quebra(*_a, **_k):
        raise RuntimeError("x")
    monkeypatch.setattr(ps, "perimetro_em_sombra", _quebra)
    ex = dx.extract_dxf(_dxf_tres_salas(tmp_path))
    assert "perimetro_em_sombra" not in ex.metadata and len(ex.texts) == 6


def test_o_registro_e_o_log_estao_registrados():
    import main
    assert "perimetro_em_sombra" in dx.DXFExtraction._METADADOS_FORA_DO_PROMPT
    assert "motor:perimetro-em-sombra" in main._STAGES_DIAGNOSTICO


def test_o_modulo_nao_abre_arquivo_nem_chama_o_motor():
    """Recebe o modelo já aberto; não importa o servidor nem a IA."""
    fonte = open(ps.__file__, encoding="utf-8").read()
    for proibido in ("import main", "from main", "anthropic", "readfile(", "abrir_dxf"):
        assert proibido not in fonte, proibido
