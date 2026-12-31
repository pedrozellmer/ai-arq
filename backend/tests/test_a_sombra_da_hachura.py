# -*- coding: utf-8 -*-
"""A SOMBRA da área da hachura com mais de um contorno (31/12/2026).

`dwg_extractor._hatch_area` soma os contornos COM SINAL: o furo desenhado no
mesmo sentido do contorno entra somando, e duas ilhas em sentidos opostos se
descontam. `dxf_hachura_sombra` compara, hachura a hachura, a área de hoje com a
par-ímpar e SÓ REGISTRA (log `motor:hachura-par-impar`) — a medição não muda.

Desenhos sintéticos; nenhum nome de layer vem de arquivo de cliente.
"""
import os
import sys

import ezdxf

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
import dxf_hachura_sombra as hs  # noqa: E402


def _quadrado(x0, y0, lado, horario=False):
    pts = [(x0, y0), (x0 + lado, y0), (x0 + lado, y0 + lado), (x0, y0 + lado)]
    return pts[::-1] if horario else pts


def _hachura(msp, contornos, layer="PISO-HACH"):
    h = msp.add_hatch(dxfattribs={"layer": layer})
    for pts in contornos:
        h.paths.add_polyline_path(pts, is_closed=True)
    return h


#: piso de 10 × 10 com um furo de 2 × 2 desenhado no MESMO sentido: hoje 104, certo 96
_COM_FURO = (_quadrado(0, 0, 10), _quadrado(4, 4, 2))
#: o mesmo furo no sentido contrário: hoje já dá 96
_FURO_AO_CONTRARIO = (_quadrado(0, 0, 10), _quadrado(4, 4, 2, horario=True))
#: duas ilhas, 10 × 10 e 6 × 6, em sentidos opostos: hoje 64, certo 136
_ILHAS_OPOSTAS = (_quadrado(0, 0, 10), _quadrado(20, 0, 6, horario=True))
#: as mesmas no mesmo sentido: hoje já dá 136
_ILHAS = (_quadrado(0, 0, 10), _quadrado(20, 0, 6))


def _msp():
    return ezdxf.new("R2018").modelspace()


def _olha(contornos_de_cada, fator=1.0, **kw):
    msp = _msp()
    s = hs.SombraDaHachura(fator, **kw)
    for contornos in contornos_de_cada:
        h = _hachura(msp, contornos)
        s.olha(h, dx._hatch_area(h))
    return s.registro()


# ── as duas medições, nas formas que diferem e nas que não ────────────────────

def test_o_defeito_que_a_sombra_mede_existe():
    # 🧪 se `_hatch_area` for consertada um dia, este teste avisa que a sombra
    # perdeu o motivo
    msp = _msp()
    assert round(dx._hatch_area(_hachura(msp, _COM_FURO)), 6) == 104.0
    assert round(dx._hatch_area(_hachura(msp, _ILHAS_OPOSTAS)), 6) == 64.0
    assert round(dx._hatch_area(_hachura(msp, _FURO_AO_CONTRARIO)), 6) == 96.0
    assert round(dx._hatch_area(_hachura(msp, _ILHAS)), 6) == 136.0


def test_o_furo_no_mesmo_sentido_sai_a_mais():
    assert _olha([_COM_FURO]) == {
        "simples": 0, "compostas": 1, "diferem": 1, "a_mais": 1, "a_menos": 0,
        "m2_hoje": 104.0, "m2_par_impar": 96.0, "zeradas": 0, "falhas": 0, "cortadas": 0,
        "grandes": 0, "layers": [["PISO-HACH", 1, 104.0, 96.0]]}


def test_as_ilhas_em_sentidos_opostos_saem_a_menos():
    r = _olha([_ILHAS_OPOSTAS])
    assert (r["diferem"], r["a_mais"], r["a_menos"]) == (1, 0, 1)
    assert (r["m2_hoje"], r["m2_par_impar"]) == (64.0, 136.0)


def test_CONTROLE_as_formas_que_hoje_ja_medem_certo_nao_diferem():
    r = _olha([_FURO_AO_CONTRARIO, _ILHAS])
    assert (r["compostas"], r["diferem"], r["m2_hoje"], r["m2_par_impar"], r["layers"]) == (
        2, 0, 0.0, 0.0, [])


def test_hachura_de_um_contorno_so_nao_e_medida_de_novo():
    medidas = []

    def medir(h):
        medidas.append(1)
        return 100.0, (0, 0, 10, 10)
    assert _olha([(_quadrado(0, 0, 10),)] * 5, medir=medir) == {}
    assert medidas == []
    # 🧪 CONTROLE: com uma composta no meio, as simples são contadas
    r = _olha([(_quadrado(0, 0, 10),)] * 5 + [_COM_FURO])
    assert (r["simples"], r["compostas"]) == (5, 1)


def test_o_fator_de_area_vai_pros_m2():
    # desenho em centímetro: 1 unidade² = 0,0001 m²
    r = _olha([_COM_FURO], fator=0.0001)
    assert (r["m2_hoje"], r["m2_par_impar"]) == (0.01, 0.01)
    r = _olha([[[(x * 100, y * 100) for x, y in c] for c in _COM_FURO]], fator=0.0001)
    assert (r["m2_hoje"], r["m2_par_impar"], r["layers"]) == (
        104.0, 96.0, [["PISO-HACH", 1, 104.0, 96.0]])
    # fator inválido não zera a conta
    assert _olha([_COM_FURO], fator=None)["m2_hoje"] == 104.0


def test_a_tolerancia_e_de_um_por_cento():
    # furo de 0,9 × 0,9 num piso de 10 × 10: 100,81 × 99,19 — 1,6%: difere
    assert _olha([(_quadrado(0, 0, 10), _quadrado(4, 4, 0.9))])["diferem"] == 1
    # furo de 0,5 × 0,5: 100,25 × 99,75 — 0,5%: não difere
    assert _olha([(_quadrado(0, 0, 10), _quadrado(4, 4, 0.5))])["diferem"] == 0


def test_a_hachura_que_hoje_some_da_medicao_e_contada():
    msp = _msp()
    s = hs.SombraDaHachura(1.0)
    s.olha(_hachura(msp, _ILHAS), 0.0)
    r = s.registro()
    assert (r["zeradas"], r["diferem"], r["falhas"]) == (1, 0, 0)
    # as duas em zero é falha de leitura, não diferença
    s = hs.SombraDaHachura(1.0, medir=lambda h: (0.0, ()))
    s.olha(_hachura(msp, _ILHAS), 0.0)
    assert (s.registro()["zeradas"], s.registro()["falhas"]) == (0, 1)


def test_os_layers_vem_pela_maior_diferenca_e_sao_cinco():
    msp = _msp()
    s = hs.SombraDaHachura(1.0)
    for i in range(7):
        for _ in range(i + 1):
            h = _hachura(msp, _COM_FURO, layer="L%d" % i)
            s.olha(h, dx._hatch_area(h))
    r = s.registro()
    assert [v[0] for v in r["layers"]] == ["L6", "L5", "L4", "L3", "L2"]
    assert r["layers"][0] == ["L6", 7, 728.0, 672.0]
    assert (r["diferem"], r["m2_hoje"], r["m2_par_impar"]) == (28, 2912.0, 2688.0)


# ── os tetos ──────────────────────────────────────────────────────────────────

def test_teto_de_hachuras(monkeypatch):
    monkeypatch.setattr(hs, "MAX_HACHURAS", 3)
    r = _olha([_COM_FURO] * 5)
    assert (r["compostas"], r["diferem"], r["cortadas"]) == (3, 3, 2)


def test_teto_de_contornos(monkeypatch):
    monkeypatch.setattr(hs, "MAX_CONTORNOS", 2)
    tres = (_quadrado(0, 0, 10), _quadrado(4, 4, 2), _quadrado(7, 7, 1))
    r = _olha([tres, _COM_FURO])
    assert (r["grandes"], r["compostas"], r["diferem"]) == (1, 1, 1)
    # só a grande: o registro existe e diz que ela ficou de fora
    assert _olha([tres]) == {
        "simples": 0, "compostas": 0, "diferem": 0, "a_mais": 0, "a_menos": 0, "m2_hoje": 0.0,
        "m2_par_impar": 0.0, "zeradas": 0, "falhas": 0, "cortadas": 0, "grandes": 1, "layers": []}


def test_teto_de_tempo():
    agora = [0.0]

    def relogio():
        agora[0] += 1.5                               # cada olhada "gasta" 1,5 s
        return agora[0]
    r = _olha([_COM_FURO] * 6, relogio=relogio)
    # a 1ª marca o zero (1,5) e mede (3,0); a 2ª mede em 4,5; a 3ª, em 6,0, passa de 4 s
    assert (r["compostas"], r["cortadas"]) == (2, 4)


def test_nunca_levanta():
    def quebra(_h):
        raise RuntimeError("de propósito")
    r = _olha([_COM_FURO, _ILHAS], medir=quebra)
    assert (r["compostas"], r["falhas"], r["diferem"]) == (2, 2, 0)
    s = hs.SombraDaHachura(1.0)
    s.olha(None, 1.0)
    s.olha(object(), 1.0)
    assert s.registro() == {}
    msp = _msp()
    s.olha(_hachura(msp, _COM_FURO), "x")
    assert s.registro()["falhas"] == 1


# ── no extrator inteiro ───────────────────────────────────────────────────────

def _extrai(tmp_path, contornos_de_cada, nome="hach.dxf"):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (30, 0), (30, 12), (0, 12)], close=True,
                       dxfattribs={"layer": "PAREDE"})
    for contornos in contornos_de_cada:
        _hachura(msp, contornos)
    caminho = os.path.join(str(tmp_path), nome)
    doc.saveas(caminho)
    return dx.extract_dxf(caminho)


def test_o_registro_sai_no_metadata_e_a_medicao_nao_muda(tmp_path, monkeypatch):
    ex = _extrai(tmp_path, [_COM_FURO, _ILHAS_OPOSTAS, (_quadrado(40, 0, 3),)])
    assert ex.metadata["hachura_par_impar_sombra"] == {
        "simples": 1, "compostas": 2, "diferem": 2, "a_mais": 1, "a_menos": 1,
        "m2_hoje": 168.0, "m2_par_impar": 232.0, "zeradas": 0, "falhas": 0, "cortadas": 0,
        "grandes": 0, "layers": [["PISO-HACH", 2, 168.0, 232.0]]}
    # SÓ REGISTRO: a área que o extrator entrega é a de hoje (104 + 64 + 9)
    assert round(sum(float(h.area) for h in ex.hatches), 2) == 177.0
    p = ex.to_structured_prompt()
    assert "hachura_par_impar" not in p and "par-ímpar" not in p and "par_impar" not in p
    # 🧪 CONTROLE: sem a sombra, as hachuras, o prompt e o resto do metadata são os mesmos
    monkeypatch.setattr(hs.SombraDaHachura, "olha", lambda self, h, a: None)
    sem = _extrai(tmp_path, [_COM_FURO, _ILHAS_OPOSTAS, (_quadrado(40, 0, 3),)])
    assert "hachura_par_impar_sombra" not in sem.metadata
    assert [(h.layer, round(float(h.area), 4)) for h in sem.hatches] == \
        [(h.layer, round(float(h.area), 4)) for h in ex.hatches]
    assert sem.to_structured_prompt() == p
    assert {k: v for k, v in ex.metadata.items() if k != "hachura_par_impar_sombra"} == sem.metadata


def test_arquivo_so_com_hachura_simples_nao_tem_registro(tmp_path):
    ex = _extrai(tmp_path, [(_quadrado(0, 0, 10),), (_quadrado(20, 0, 5),)])
    assert "hachura_par_impar_sombra" not in ex.metadata
    assert round(sum(float(h.area) for h in ex.hatches), 2) == 125.0


def test_a_sombra_que_falha_nao_derruba_a_extracao(tmp_path, monkeypatch):
    def quebra(self, *_a, **_k):
        raise RuntimeError("de propósito")
    monkeypatch.setattr(hs.SombraDaHachura, "registro", quebra)
    ex = _extrai(tmp_path, [_COM_FURO])
    assert "hachura_par_impar_sombra" not in ex.metadata
    assert round(sum(float(h.area) for h in ex.hatches), 2) == 104.0
    # nem quando ela não monta
    monkeypatch.setattr(hs, "SombraDaHachura", None)
    ex = _extrai(tmp_path, [_COM_FURO])
    assert "hachura_par_impar_sombra" not in ex.metadata
    assert round(sum(float(h.area) for h in ex.hatches), 2) == 104.0


# ── no log ────────────────────────────────────────────────────────────────────

def test_a_linha_do_log():
    assert hs.resumo_do_registro(_olha([_COM_FURO, _ILHAS_OPOSTAS, (_quadrado(40, 0, 3),)])) == (
        "simples=1 compostas=2 diferem=2 a_mais=1 a_menos=1 m2_hoje=168.0 m2_par_impar=232.0 "
        "zeradas=0 falhas=0 cortadas=0 grandes=0 ex=[PISO-HACH: n=2 hoje=168.0 par_impar=232.0]")
    assert hs.resumo_do_registro({}) == ""
    assert hs.resumo_do_registro(None) == ""
    # nome de layer comprido é cortado, e a linha toda cabe em 600
    longo = hs.resumo_do_registro(dict(_olha([_COM_FURO]), layers=[["L" * 90, 1, 2.0, 1.0]] * 5))
    assert "L" * 28 + ": n=1" in longo and "L" * 29 not in longo
    assert len(hs.resumo_do_registro(
        dict(_olha([_COM_FURO]), layers=[["L" * 90, 10 ** 9, 1e12, 1e12]] * 40))) <= 600


def test_o_estagio_e_de_diagnostico_e_o_log_e_gravado():
    import main
    assert "motor:hachura-par-impar" in main._STAGES_DIAGNOSTICO
    fonte = open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8").read()
    i = fonte.index('"motor:hachura-par-impar",\n                                    "arq=%s %s"')
    trecho = fonte[i - 600:i + 400]
    assert 'get("hachura_par_impar_sombra")' in trecho and 'severity="info"' in trecho
