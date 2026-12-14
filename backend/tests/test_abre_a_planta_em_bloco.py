# -*- coding: utf-8 -*-
"""A planta inteira num bloco só: abrir, nível por nível (14/12/2026).

🩸 Um cliente novo enviou 16 DWG em que o desenho todo estava num bloco só, uma
referência externa incorporada ao arquivo. O motor lê o que está solto no
modelo: 202 de 230 linhas saíram em branco. Aberto à mão, o 1º nível traz as
cotas e os textos e ainda sobra um bloco com a arquitetura; no 2º o motor mede.
📏 90 d: 5 de 253 projetos de CAD, de 5 clientes.

🔑 Chave ABRIR_PLANTA_EM_BLOCO (nasce 0). Com 0 só sai a conta do que abrir
traria (log `motor:planta-em-bloco`), sem tocar no desenho nem no texto que a
IA lê. 🚫 O cuidado de 30/10 continua: base do prédio + obra solta não abre, e o
registro diz em quantas pranchas o MESMO bloco aparece.
"""
import io
import os
import sys

import ezdxf
import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
import main  # noqa: E402

CHAVE = "ABRIR_PLANTA_EM_BLOCO"
REGISTRO = "planta_em_bloco_aberta"
PRANCHA, BASE, PORTA = "PRANCHA-01", "ARQ-TERREO", "ARQ-TERREO$0$P80"


def _doc(n=6000, layers=25, anotacoes=100, soltas=0, portas=3, vezes=1, desloca=(1000.0, 0.0)):
    """Prancha em dois níveis (cm): no modelo, UM bloco; dentro dele as anotações
    e o bloco da arquitetura; dentro deste as paredes e as portas, com o nome que
    a referência incorporada deixa (`arquivo$0$P80`)."""
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 5
    porta = doc.blocks.new(PORTA)
    porta.add_line((0, 0), (80, 0), dxfattribs={"layer": "ARQ-TERREO$0$ESQ"})
    base = doc.blocks.new(BASE)
    for i in range(n):
        base.add_line((i, 0), (i, 300), dxfattribs={"layer": "ARQ-TERREO$0$L%d" % (i % layers)})
    for i in range(portas):
        base.add_blockref(PORTA, (i * 500, 900))
    prancha = doc.blocks.new(PRANCHA)
    for i in range(anotacoes):
        prancha.add_line((i, -50), (i, -40), dxfattribs={"layer": "ANOTACAO"})
    prancha.add_blockref(BASE, (0, 500))
    msp = doc.modelspace()
    for v in range(vezes):
        msp.add_blockref(PRANCHA, (desloca[0] + v * 100000, desloca[1]))
    for i in range(soltas):
        msp.add_line((i, 5000), (i, 5300), dxfattribs={"layer": "A-CONSTRUIR"})
    return doc


def _soltas(doc, tipo="LINE"):
    return [e for e in doc.modelspace() if e.dxftype() == tipo]


def _ler(tmp_path, doc, nome="p.dxf"):
    p = str(tmp_path / nome)
    doc.saveas(p)
    return dx.extract_dxf(p)


# ── a chave nasce desligada ─────────────────────────────────────────────────
def test_sem_chave_e_desligada_e_o_desenho_nao_e_tocado(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    doc = _doc()
    antes = [e.dxftype() for e in doc.modelspace()]
    r = dx.abrir_planta_em_bloco(doc)
    assert r["liga"] == 0 and r["abertos"] == 0, "a regra nasceu LIGADA"
    assert [e.dxftype() for e in doc.modelspace()] == antes, "abriu com a chave desligada"
    assert dx.planta_dentro_de_bloco(doc)["bloco"] == PRANCHA, "o aviso de hoje tem de continuar"


def test_chave_em_0_so_faz_a_conta(monkeypatch):
    monkeypatch.setenv(CHAVE, "0")
    doc = _doc()
    r = dx.abrir_planta_em_bloco(doc)
    assert r["liga"] == 0 and r["niveis"] == 2, r
    assert r["insercoes"] == 2 and r["base"] == BASE
    assert r["entidades"] == (100 + 1) + (6000 + 3), "1º nível: anotações + o bloco; 2º: paredes + portas"
    assert r["fundo"] == 6003 and r["layers"] >= 25
    assert r["blocos_de_referencia"] == 3, "as portas `arquivo$0$P80` que ficariam soltas"
    assert not _soltas(doc)


@pytest.mark.parametrize("valor", ["", "2", "sim", "true", " 0 "])
def test_CONTROLE_so_o_valor_1_liga(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    doc = _doc()
    assert dx.abrir_planta_em_bloco(doc)["liga"] == 0
    assert not _soltas(doc)


# ── a chave ligada abre ─────────────────────────────────────────────────────
def test_chave_em_1_abre_os_dois_niveis(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    doc = _doc()
    r = dx.abrir_planta_em_bloco(doc)
    assert r["liga"] == 1 and r["abertos"] == 2 and r["niveis"] == 2 and r["falhas"] == 0, r
    assert len(_soltas(doc)) == 6000 + 100, "paredes + anotações soltas no modelo"
    assert dx.planta_dentro_de_bloco(doc) == {}, "aberto, o motor não aponta mais bloco"
    nomes = sorted(e.dxf.name for e in _soltas(doc, "INSERT"))
    assert nomes == [PORTA] * 3, "a porta continua INSERT: é assim que ela é contada"


def test_a_conta_com_0_e_o_que_a_chave_faz_com_1(monkeypatch):
    monkeypatch.setenv(CHAVE, "0")
    conta = dx.abrir_planta_em_bloco(_doc())
    monkeypatch.setenv(CHAVE, "1")
    feito = dx.abrir_planta_em_bloco(_doc())
    for k in ("niveis", "insercoes", "entidades", "base", "fundo", "layers",
              "blocos_de_referencia", "soltas"):
        assert conta[k] == feito[k], (k, conta[k], feito[k])


def test_o_que_e_aberto_vai_pro_lugar_certo(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    doc = _doc(desloca=(1000.0, 200.0))
    dx.abrir_planta_em_bloco(doc)
    parede = [e for e in _soltas(doc) if e.dxf.layer == "ARQ-TERREO$0$L7"]
    xs = sorted(round(e.dxf.start[0], 3) for e in parede)
    assert xs[0] == 1007.0, "x = 7 dentro do bloco + 1000 da inserção da prancha"
    assert {round(e.dxf.start[1], 3) for e in parede} == {700.0}, "y = 0 + 500 + 200"


def test_bloco_inserido_duas_vezes_abre_as_duas(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    doc = _doc(vezes=2, anotacoes=50)       # 2 × 50 soltas depois do 1º nível: 6003 ≥ 50 × 100
    r = dx.abrir_planta_em_bloco(doc)
    assert r["insercoes"] == 4 and r["abertos"] == 4, r
    assert len(_soltas(doc)) == 2 * (6000 + 50)


# ── os controles: o que NÃO abre ────────────────────────────────────────────
@pytest.mark.parametrize("valor", ["0", "1"])
def test_CONTROLE_base_do_predio_com_a_obra_solta_nao_abre(monkeypatch, valor):
    # o caso de 30/10: a base num bloco e a obra desenhada solta — o motor mede a obra
    monkeypatch.setenv(CHAVE, valor)
    doc = _doc(soltas=200)
    assert dx.abrir_planta_em_bloco(doc) == {}
    assert len(_soltas(doc)) == 200, "abriu a base do prédio"


@pytest.mark.parametrize("valor", ["0", "1"])
def test_CONTROLE_bloco_pequeno_ou_de_poucos_layers_nao_abre(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    for doc in (_doc(n=4000), _doc(layers=10)):
        assert dx.abrir_planta_em_bloco(doc) == {}
        assert not _soltas(doc)


def test_CONTROLE_o_segundo_nivel_so_abre_se_ainda_for_a_planta(monkeypatch):
    # 1º nível aberto, sobram 200 anotações soltas: 6003 < 50 × 200, o 2º fica fechado
    monkeypatch.setenv(CHAVE, "1")
    doc = _doc(anotacoes=200)
    r = dx.abrir_planta_em_bloco(doc)
    assert r["niveis"] == 1 and r["abertos"] == 1 and r["base"] == PRANCHA, r
    assert [e.dxf.name for e in _soltas(doc, "INSERT")] == [BASE]
    monkeypatch.setenv(CHAVE, "0")
    assert dx.abrir_planta_em_bloco(_doc(anotacoes=200))["niveis"] == 1


@pytest.mark.parametrize("valor", ["0", "1"])
def test_o_teto_de_entidades_segura(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    monkeypatch.setattr(dx, "_MAX_ENTIDADES_COLADAS", 3000)
    doc = _doc()
    r = dx.abrir_planta_em_bloco(doc)
    assert r["teto"] is True and r["niveis"] == 1, "o 1º nível cabe (101), o 2º não (6003)"
    assert len(_soltas(doc)) == (100 if valor == "1" else 0)


@pytest.mark.parametrize("valor", ["0", "1"])
def test_bloco_que_se_referencia_nao_trava(monkeypatch, valor):
    monkeypatch.setenv(CHAVE, valor)
    doc = _doc()
    a, b = doc.blocks.new("A"), doc.blocks.new("B")
    a.add_blockref("B", (0, 0))
    b.add_blockref("A", (0, 0))
    doc.modelspace().add_blockref("A", (0, 0))
    assert dx.abrir_planta_em_bloco(doc)["niveis"] == 2


def test_nunca_levanta(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    assert dx.abrir_planta_em_bloco(None) == {}
    assert dx.abrir_planta_em_bloco(ezdxf.new()) == {}


# ── o nome que a referência incorporada deixa ───────────────────────────────
@pytest.mark.parametrize("nome, esperado", [
    ("ARQ-TERREO$0$P80", "P80"),
    ("PRANCHA$0$ARQ-TERREO$0$P80", "P80"),
    ("ARQ$12$Vaso Sanitário", "Vaso Sanitário"),
    ("P80", ""),                            # sem prefixo: não é referência
    ("A$C1F2B3", ""),                       # colado como bloco: outra regra
    ("ARQ$0$", ""),                         # nada sobra
    ("ARQ$0$*U5", ""),                      # sobra nome de máquina
    ("ARQ$0$X$Y", ""),                      # sobra `$`
    ("", ""), (None, ""),
])
def test_nome_sem_prefixo_de_referencia(nome, esperado):
    assert dx.nome_sem_prefixo_de_referencia(nome) == esperado


# ── ponta a ponta, pela extração ────────────────────────────────────────────
def test_com_a_chave_em_0_a_extracao_registra_e_avisa_como_hoje(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "0")
    ex = _ler(tmp_path, _doc())
    assert ex.metadata["planta_em_bloco"]["bloco"] == PRANCHA, "o aviso de hoje"
    r = ex.metadata[REGISTRO]
    assert r["liga"] == 0 and r["niveis"] == 2 and r["base"] == BASE
    assert not ex.get_walls_by_layer(), "mediu com a chave em 0"
    assert "P80" not in ex.get_block_summary()


def test_o_registro_nao_muda_o_texto_que_a_ia_le(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "0")
    com = _ler(tmp_path, _doc(), "com.dxf")
    assert REGISTRO in com.metadata
    monkeypatch.setattr(dx, "abrir_planta_em_bloco", lambda _doc: {})
    sem = _ler(tmp_path, _doc(), "sem.dxf")
    assert REGISTRO not in sem.metadata
    assert (com.to_structured_prompt().replace("com.dxf", "X")
            == sem.to_structured_prompt().replace("sem.dxf", "X"))
    assert REGISTRO not in com.to_structured_prompt()
    assert REGISTRO in dx.DXFExtraction._METADADOS_FORA_DO_PROMPT


def test_com_a_chave_em_1_a_extracao_mede_e_conta(tmp_path, monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    ex = _ler(tmp_path, _doc())
    assert "planta_em_bloco" not in ex.metadata, "aberto, não há mais o que avisar"
    r = ex.metadata[REGISTRO]
    assert r["liga"] == 1 and r["abertos"] == 2
    por_layer = ex.get_walls_by_layer()
    assert sum(por_layer.values()) > 0, "as paredes de dentro do bloco não foram medidas"
    assert ex.get_block_summary().get("P80") == 3, "a porta conta pelo nome dela, sem o prefixo"


def test_CONTROLE_o_prefixo_so_sai_no_arquivo_que_foi_aberto(tmp_path, monkeypatch):
    # desenho solto com um bloco `arquivo$0$P80`: segue descartado, como antes, com a chave ligada
    monkeypatch.setenv(CHAVE, "1")
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 5
    porta = doc.blocks.new(PORTA)
    porta.add_line((0, 0), (80, 0))
    msp = doc.modelspace()
    for i in range(40):
        msp.add_line((i * 100, 0), (i * 100, 300), dxfattribs={"layer": "PAREDE"})
    for i in range(3):
        msp.add_blockref(PORTA, (i * 500, 900))
    ex = _ler(tmp_path, doc)
    assert REGISTRO not in ex.metadata
    assert "P80" not in ex.get_block_summary()


# ── o que o main diz e registra ─────────────────────────────────────────────
def _arq(nome, base="ARQ-TERREO", fundo=6003, liga=0, abertos=0, **mais):
    d = {"liga": liga, "niveis": 2, "insercoes": 2, "entidades": 6104, "abertos": abertos,
         "falhas": 0, "soltas": 0, "base": base, "fundo": fundo, "layers": 26,
         "blocos_de_referencia": 3, "teto": False}
    d.update(mais)
    return {"nome": nome, "planta_em_bloco_aberta": d}


def test_o_resumo_do_projeto_ve_a_mesma_base_em_mais_de_uma_prancha():
    arqs = [_arq("P1"), _arq("P2"), _arq("P3", base="ARQ-SUBSOLO", fundo=9000), {"nome": "P4"}]
    r = main._resumo_planta_em_bloco_aberta(arqs)
    assert r["arquivos"] == 4 and r["com_bloco"] == 3 and r["bases"] == 2
    assert r["repetidas"] == 2, "P1 e P2 trazem o MESMO bloco de fundo"
    assert r["liga"] == 0 and r["abertas"] == [] and r["entidades"] == 3 * 6104
    assert r["blocos_de_referencia"] == 9 and r["teto"] is False


def test_CONTROLE_mesmo_nome_com_outro_tamanho_nao_e_a_mesma_base():
    r = main._resumo_planta_em_bloco_aberta([_arq("P1"), _arq("P2", fundo=7000)])
    assert r["bases"] == 2 and r["repetidas"] == 0


def test_CONTROLE_projeto_sem_o_caso_nao_tem_resumo():
    assert main._resumo_planta_em_bloco_aberta([{"nome": "A"}, None]) == {}
    assert main._resumo_planta_em_bloco_aberta([]) == {}
    assert main._resumo_planta_em_bloco_aberta(None) == {}


def test_com_a_chave_em_0_nao_ha_linha_nova_na_planilha():
    assert main._linhas_planta_em_bloco_aberta([_arq("P1"), _arq("P2")]) == []
    assert main._linhas_planta_em_bloco_aberta([{"nome": "A"}]) == []


def test_aberto_a_planilha_diz_que_abriu_e_o_que_conferir():
    arqs = [_arq("P1", liga=1, abertos=2), _arq("P2", base="ARQ-SUBSOLO", liga=1, abertos=2),
            {"nome": "P3"}]
    linhas = main._linhas_planta_em_bloco_aberta(arqs)
    assert len(linhas) == 1 and linhas[0].startswith(main.MARCA_PLANTA_EM_BLOCO_ABERTA)
    assert "2 de 3 prancha(s)" in linhas[0] and "P1, P2" in linhas[0]
    assert "base do prédio" in linhas[0] and "confira" in linhas[0]
    assert "mais de uma vez" not in linhas[0], "bases diferentes: não há repetição a dizer"
    assert not linhas[0].startswith(main.MARCA_PLANTA_EM_BLOCO), "a página reconhece o OUTRO aviso por essa marca"


def test_aberta_a_mesma_base_em_duas_pranchas_a_planilha_diz():
    linhas = main._linhas_planta_em_bloco_aberta(
        [_arq("P1", liga=1, abertos=2), _arq("P2", liga=1, abertos=2)])
    assert "O mesmo bloco aparece em 2 pranchas" in linhas[0] and "mais de uma vez" in linhas[0]


def test_lista_longa_e_cortada():
    arqs = [_arq("P%d" % i, base="B%d" % i, liga=1, abertos=1) for i in range(6)]
    assert "P3 e mais 2" in main._linhas_planta_em_bloco_aberta(arqs)[0]


# ── a fiação ────────────────────────────────────────────────────────────────
def test_a_chave_e_avaliavel_e_o_log_e_de_diagnostico():
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert "motor:planta-em-bloco" in main._STAGES_DIAGNOSTICO


def test_o_fonte_le_a_chave_com_padrao_0_e_o_main_registra():
    fonte = io.open(os.path.join(os.path.dirname(_AQUI), "dwg_extractor.py"), encoding="utf-8").read()
    assert 'os.environ.get("%s", "0")' % CHAVE in fonte
    assert fonte.index("_planta_aberta = abrir_planta_em_bloco(doc)") \
        < fonte.index("_planta_em_bloco = planta_dentro_de_bloco(doc)"), \
        "abrir vem ANTES do aviso: o aviso tem de ver o desenho como ficou"
    fonte_main = io.open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8").read()
    assert fonte_main.count('"motor:planta-em-bloco",') == 2, "um no conjunto de stages, um no log"
    assert '_res_esc["planta_em_bloco_aberta"]' in fonte_main
