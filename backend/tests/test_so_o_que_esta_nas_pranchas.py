# -*- coding: utf-8 -*-
"""A opção de medir SÓ o que está nas pranchas (chave SO_O_QUE_ESTA_NAS_PRANCHAS).

🩸 18/10/2026 — revisão da semana: 22 de 59 projetos em CAD (90 dias) tinham
mais de 20 % do comprimento no modelo fora de todas as janelas das pranchas, e
o motor só AVISA. Num elétrico, metade das luminárias e tomadas estava em duas
plantas que nenhuma folha mostra (249 → 135 luminárias, 130 → 62 tomadas). Se
aquilo é versão antiga ou outro pavimento, só o cliente sabe — a régua
automática foi medida em 10/10 e não serve. Por isso: OPÇÃO por projeto,
padrão desligada, ligada pela avaliação isolada quando o cliente confirma.
"""
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
import main  # noqa: E402

CHAVE = "SO_O_QUE_ESTA_NAS_PRANCHAS"


@pytest.fixture(autouse=True)
def _ambiente(monkeypatch):
    monkeypatch.delenv("LEITURA_POR_FOLHA", raising=False)
    monkeypatch.delenv(CHAVE, raising=False)


def _viewport(lay, janela, centro_papel=(200, 150)):
    x0, y0, x1, y1 = janela
    esc = 10.0
    return lay.add_viewport(center=centro_papel, size=((x1 - x0) * esc, (y1 - y0) * esc),
                            view_center_point=((x0 + x1) / 2, (y0 + y1) / 2), view_height=(y1 - y0))


def _desenho(msp, doc, x, comprimento, largura_hachura, n_lum):
    """4 linhas de `comprimento`, uma hachura 10 × `largura_hachura` e `n_lum` luminárias, a partir de x."""
    for y in (5, 10, 15, 20):
        msp.add_line((x + 5, y), (x + 5 + comprimento, y), dxfattribs={"layer": "ELE-ELETROCALHA"})
    h = msp.add_hatch(dxfattribs={"layer": "PISO-CERAMICO"})
    h.paths.add_polyline_path([(x + 5, 22), (x + 15, 22), (x + 15, 22 + largura_hachura),
                               (x + 5, 22 + largura_hachura)], is_closed=True)
    if "LUMINARIA EMBUTIR" not in doc.blocks:
        b = doc.blocks.new("LUMINARIA EMBUTIR")
        b.add_circle((0, 0), 0.3)
    for k in range(n_lum):
        msp.add_blockref("LUMINARIA EMBUTIR", (x + 6 + 2 * k, 3), dxfattribs={"layer": "ELE-ILUMINACAO"})


def _arquivo(tmp_path, fora=True, folhas=True, janela=(0, 0, 40, 30), nome="ele.dxf"):
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6                  # metros
    msp = doc.modelspace()
    _desenho(msp, doc, 0, 25, 6, 10)             # na prancha: 100 m, 60 m², 10 luminárias
    if fora:
        _desenho(msp, doc, 200, 20, 7, 8)        # no modelo, fora: 80 m, 70 m², 8 luminárias
    if folhas:
        _viewport(doc.layouts.new("ILUMINACAO"), janela)
    p = str(tmp_path / nome)
    doc.saveas(p)
    return p


def _lum(ex):
    return {b.name: b.count for b in ex.blocks}.get("LUMINARIA EMBUTIR", 0)


def test_CONTROLE_com_a_chave_desligada_e_como_era(tmp_path):
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert _lum(ex) == 18
    assert ex.get_walls_by_layer().get("ELE-ELETROCALHA") == pytest.approx(180.0)
    assert ex.get_areas_by_layer().get("PISO-CERAMICO") == pytest.approx(130.0)
    assert "so_nas_pranchas" not in ex.metadata
    assert ex.metadata.get("fora_das_pranchas")                 # o aviso de sempre


def test_o_caso_com_a_chave_ligada_so_conta_o_que_esta_nas_pranchas(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert _lum(ex) == 10
    assert ex.get_walls_by_layer().get("ELE-ELETROCALHA") == pytest.approx(100.0)
    assert ex.get_areas_by_layer().get("PISO-CERAMICO") == pytest.approx(60.0)
    s = ex.metadata["so_nas_pranchas"]
    assert s["aplicada"] is True and s["blocos"] == 8
    assert s["m"] == pytest.approx(80.0) and s["m2"] == pytest.approx(70.0)
    # o que ficou fora não entrou na conta: o aviso de "entrou na conta" não vale mais
    assert "fora_das_pranchas" not in ex.metadata


def test_o_registro_nao_vai_cru_pro_prompt(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path))
    assert "so_nas_pranchas" not in ex.to_structured_prompt()


def test_CONTROLE_janela_que_mostra_pouco_nao_tira_nada(tmp_path, monkeypatch):
    """O projetista que plota do modelo: a janela pega um canto — tirar zeraria."""
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path, janela=(0, 0, 4, 2)))
    s = ex.metadata["so_nas_pranchas"]
    assert s["aplicada"] is False and "pouco" in s["motivo"], s
    assert _lum(ex) == 18
    assert ex.get_walls_by_layer().get("ELE-ELETROCALHA") == pytest.approx(180.0)


def test_CONTROLE_sem_prancha_nao_ha_o_que_tirar(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path, folhas=False))
    assert _lum(ex) == 18
    assert not (ex.metadata.get("so_nas_pranchas") or {}).get("aplicada")


def test_CONTROLE_tudo_dentro_nada_muda(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path, fora=False))
    assert _lum(ex) == 10
    assert ex.get_walls_by_layer().get("ELE-ELETROCALHA") == pytest.approx(100.0)
    s = ex.metadata["so_nas_pranchas"]
    assert s["aplicada"] is True and s["blocos"] == 0 and s["m"] == 0


@pytest.mark.parametrize("fracao_m,fracao_bl,age", [
    (0.25, 0.0, True), (0.0, 0.25, True), (0.15, 0.15, False),
])
def test_a_trava_olha_comprimento_OU_blocos(fracao_m, fracao_bl, age):
    folhas = {"folhas": [{"folha": "A", "tipo": "", "caixa": (0, 0, 10, 10)}], "origem": ""}
    walls = [dx.WallSegment(layer="L", length=100 * fracao_m, start=(1, 1), end=(2, 1)),
             dx.WallSegment(layer="L", length=100 * (1 - fracao_m), start=(50, 1), end=(51, 1))]
    n_dentro = int(round(100 * fracao_bl))
    b = dx.BlockCount(name="B", count=100, layer="L",
                      positions=[(5, 5)] * n_dentro + [(50, 50)] * (100 - n_dentro))
    res = dx.tirar_o_que_nao_esta_nas_pranchas(walls, [], [], [b], folhas)
    assert res["aplicada"] is age, res


def test_CONTROLE_desenhos_achados_no_modelo_nao_sao_pranchas():
    """Mapa de `origem` "modelo"/"prefixo dos layers": fora deles não é fora das pranchas."""
    def _ws():
        return [dx.WallSegment(layer="L", length=90, start=(1, 1), end=(9, 1)),      # dentro
                dx.WallSegment(layer="L", length=10, start=(50, 1), end=(60, 1))]    # fora
    walls = _ws()
    res = dx.tirar_o_que_nao_esta_nas_pranchas(
        walls, [], [], [], {"folhas": [{"caixa": (0, 0, 10, 10)}], "origem": "modelo"})
    assert res["aplicada"] is False and len(walls) == 2
    # a mesma geometria com janelas do papel: tira o de fora (a trava não é o que segurou acima)
    walls = _ws()
    res = dx.tirar_o_que_nao_esta_nas_pranchas(
        walls, [], [], [], {"folhas": [{"caixa": (0, 0, 10, 10)}], "origem": ""})
    assert res["aplicada"] is True and len(walls) == 1


def test_a_chave_e_avaliavel_e_lida_no_extrator():
    assert CHAVE in main._CHAVES_AVALIAVEIS
    with open(dx.__file__, encoding="utf-8") as f:
        src = f.read()
    assert 'os.environ.get("%s", "0") == "1"' % CHAVE in src     # padrão: desligada


def test_a_planilha_diz_o_que_saiu():
    arqs = [{"nome": "ELE-02", "so_nas_pranchas": {"aplicada": True, "m": 4834.3, "m2": 37.1, "blocos": 774}}]
    linhas = main._linhas_fora_das_pranchas(arqs)
    assert len(linhas) == 1 and linhas[0].startswith("📐 Medimos só o que está nas pranchas"), linhas
    assert "4.834 m" in linhas[0] and "774 peça(s)" in linhas[0], linhas


def test_a_planilha_diz_quando_a_opcao_nao_agiu():
    arqs = [{"nome": "PSG-01", "so_nas_pranchas": {"aplicada": False,
                                                   "motivo": "as janelas mostram pouco do desenho"}}]
    linhas = main._linhas_fora_das_pranchas(arqs)
    assert len(linhas) == 1 and "ficou como estava" in linhas[0] and "PSG-01" in linhas[0], linhas


def test_CONTROLE_sem_a_opcao_a_linha_de_sempre():
    arqs = [{"nome": "A", "fora_das_pranchas": {"m": 80, "total_m": 180, "m2": 0, "total_m2": 0}}]
    linhas = main._linhas_fora_das_pranchas(arqs)
    assert len(linhas) == 1 and linhas[0].startswith("⚠ Parte do desenho está FORA"), linhas


# ══════════════════════════════════════════════════════════════════════════
#  02/01/2027 — a exceção do piso de 20 %, com chave própria
# ══════════════════════════════════════════════════════════════════════════
# 🩸 Um DWG em que a única prancha mostra 4 % do comprimento e 2 % dos blocos:
# o cliente informou a área, a planilha somou 39× isso em parede, e a opção se
# recusava a agir. A chave nova só vale JUNTO com a de cima, por avaliação.
CHAVE_POUCO = "SO_AS_PRANCHAS_MESMO_MOSTRANDO_POUCO"


def _arquivo_maior(m_dentro, n_dentro=2):
    """Uma prancha (0..10) com `m_dentro` m e `n_dentro` peças; fora, 9.000 m e 98 peças."""
    folhas = {"folhas": [{"folha": "A", "tipo": "", "caixa": (0, 0, 10, 10)}], "origem": ""}
    walls = [dx.WallSegment(layer="PAREDE", length=m_dentro, start=(1, 1), end=(2, 1)),
             dx.WallSegment(layer="PAREDE", length=9000.0, start=(50, 1), end=(51, 1))]
    b = dx.BlockCount(name="B", count=n_dentro + 98, layer="L",
                      positions=[(5, 5)] * n_dentro + [(50, 50)] * 98)
    return walls, [b], folhas


def test_CONTROLE_sem_a_chave_nova_o_piso_segura_como_sempre():
    walls, blocos, folhas = _arquivo_maior(360.0)            # 3,8 % do comprimento, 2 % das peças
    res = dx.tirar_o_que_nao_esta_nas_pranchas(walls, [], [], blocos, folhas)
    assert res["aplicada"] is False and "pouco" in res["motivo"] and "mostrava_pouco" not in res
    assert len(walls) == 2 and blocos[0].count == 100


def test_com_a_chave_nova_mede_so_a_prancha_mesmo_mostrando_pouco():
    walls, blocos, folhas = _arquivo_maior(360.0)
    res = dx.tirar_o_que_nao_esta_nas_pranchas(walls, [], [], blocos, folhas,
                                               mesmo_mostrando_pouco=True)
    assert res["aplicada"] is True and res["mostrava_pouco"] is True
    assert res["m"] == 9000.0 and res["blocos"] == 98
    assert [w.length for w in walls] == [360.0] and blocos[0].count == 2


@pytest.mark.parametrize("m_dentro, age", [(49.9, False), (50.0, True), (50.1, True), (0.0, False)])
def test_a_chave_nova_nao_zera_arquivo_precisa_sobrar_50_m_dentro(m_dentro, age):
    assert dx._MINIMO_DENTRO_SEM_O_PISO_M == 50.0
    walls, blocos, folhas = _arquivo_maior(m_dentro)
    res = dx.tirar_o_que_nao_esta_nas_pranchas(walls, [], [], blocos, folhas,
                                               mesmo_mostrando_pouco=True)
    assert res["aplicada"] is age, res
    if not age:
        assert "quase nada" in res["motivo"] and "ficou como estava" in res["motivo"]
        assert len(walls) == 2 and blocos[0].count == 100, "recusou: nada sai"


def test_CONTROLE_acima_do_piso_a_chave_nova_nao_muda_nada():
    """Janela que mostra 25 % do comprimento: age com ou sem ela, sem a marca."""
    for liga in (False, True):
        walls = [dx.WallSegment(layer="L", length=25.0, start=(1, 1), end=(2, 1)),
                 dx.WallSegment(layer="L", length=75.0, start=(50, 1), end=(51, 1))]
        res = dx.tirar_o_que_nao_esta_nas_pranchas(
            walls, [], [], [], {"folhas": [{"caixa": (0, 0, 10, 10)}], "origem": ""},
            mesmo_mostrando_pouco=liga)
        assert res["aplicada"] is True and "mostrava_pouco" not in res and len(walls) == 1


def test_CONTROLE_a_chave_nova_nao_vale_sem_janela_do_papel():
    walls, blocos, _ = _arquivo_maior(360.0)
    res = dx.tirar_o_que_nao_esta_nas_pranchas(
        walls, [], [], blocos, {"folhas": [{"caixa": (0, 0, 10, 10)}], "origem": "modelo"},
        mesmo_mostrando_pouco=True)
    assert res["aplicada"] is False and len(walls) == 2


def test_a_chave_nova_sozinha_nao_faz_nada_no_arquivo_de_verdade(tmp_path, monkeypatch):
    """Sem SO_O_QUE_ESTA_NAS_PRANCHAS a opção nem roda."""
    monkeypatch.setenv(CHAVE_POUCO, "1")
    ex = dx.extract_dxf(_arquivo(tmp_path, janela=(0, 0, 4, 2)))
    assert "so_nas_pranchas" not in ex.metadata
    assert _lum(ex) == 18
    assert ex.get_walls_by_layer().get("ELE-ELETROCALHA") == pytest.approx(180.0)


def _arquivo_com_prancha_pequena(tmp_path):
    """A prancha mostra um desenho de 60 m e 2 peças; fora dela, 40 cópias
    (cada uma com 80 m e 8 peças): 1,8 % do comprimento e 0,6 % das peças."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    _desenho(msp, doc, 0, 15, 6, 2)
    for k in range(40):
        _desenho(msp, doc, 200 + 60 * k, 20, 7, 8)
    _viewport(doc.layouts.new("PLANTA"), (0, 0, 40, 30))
    p = str(tmp_path / "maior.dxf")
    doc.saveas(p)
    return p


def test_no_arquivo_de_verdade_so_as_duas_chaves_juntas_medem_a_prancha(tmp_path, monkeypatch):
    p = _arquivo_com_prancha_pequena(tmp_path)
    monkeypatch.setenv(CHAVE, "1")
    ex = dx.extract_dxf(p)
    s = ex.metadata["so_nas_pranchas"]
    assert s["aplicada"] is False and "pouco" in s["motivo"], s
    assert _lum(ex) == 2 + 40 * 8
    assert "fora_das_pranchas" in ex.metadata, "recusou: o aviso de sempre continua"

    monkeypatch.setenv(CHAVE_POUCO, "1")
    ex = dx.extract_dxf(p)
    s = ex.metadata["so_nas_pranchas"]
    assert s["aplicada"] is True and s["mostrava_pouco"] is True, s
    assert _lum(ex) == 2
    assert ex.get_walls_by_layer().get("ELE-ELETROCALHA") == pytest.approx(60.0)
    assert s["blocos"] == 320 and s["m"] == pytest.approx(3200.0)
    assert "fora_das_pranchas" not in ex.metadata, "aplicada: o aviso de fora não vale mais"
    assert "so_nas_pranchas" not in ex.to_structured_prompt()
    assert "mostrava_pouco" not in ex.to_structured_prompt()


def test_a_chave_nova_e_avaliavel_nasce_desligada_e_vem_depois_da_que_ela_completa():
    assert CHAVE_POUCO in main._CHAVES_AVALIAVEIS
    assert main._chaves_pedidas("%s=1,%s=1" % (CHAVE, CHAVE_POUCO)) == {CHAVE: "1", CHAVE_POUCO: "1"}
    with open(dx.__file__, encoding="utf-8") as f:
        src = f.read()
    assert src.count(CHAVE_POUCO) >= 2
    assert '"%s", "0") == "1"' % CHAVE_POUCO in src     # padrão: desligada
    with open(main.__file__, encoding="utf-8") as f:
        m = f.read()
    lista = m[m.index("_CHAVES_AVALIAVEIS = frozenset({"):]
    lista = lista[:lista.index("})")]
    # 🪤 02/01: este teste exigia a chave no FIM da lista — e quebrou na chave
    # seguinte. O que importa é estar na lista, depois da que ela completa.
    assert 0 <= lista.index('"%s",' % CHAVE) < lista.index('"%s",' % CHAVE_POUCO)


def test_a_planilha_diz_o_que_saiu_tambem_na_excecao():
    arqs = [{"nome": "ARQ-01", "so_nas_pranchas": {"aplicada": True, "mostrava_pouco": True,
                                                   "m": 41577.0, "m2": 0.0, "blocos": 350}}]
    linhas = main._linhas_fora_das_pranchas(arqs)
    assert len(linhas) == 1 and linhas[0].startswith("📐 Medimos só o que está nas pranchas"), linhas
    assert "41.577 m" in linhas[0] and "350 peça(s)" in linhas[0], linhas
