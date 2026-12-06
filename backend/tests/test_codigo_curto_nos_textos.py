# -*- coding: utf-8 -*-
"""O código de 2 caracteres ("J1", "P1") entre os TEXTOS do prompt (06/12/2026).

🩸 A seção TEXTOS/LEGENDAS só lista texto de 3 caracteres ou mais. Num projeto
de cliente o quadro de esquadrias era uma legenda no modelo com J1 a J19: a IA
recebeu do J10 em diante e nenhum dos nove primeiros, e a planilha saiu sem eles.

🔑 Chave CODIGO_CURTO_NOS_TEXTOS, nasce em 0: com 0 o prompt e os metadados são
os de hoje, e só o registro (log `motor:codigo-curto`) conta o que ficou de fora.

🪤 Nomes e layers FICTÍCIOS (repositório público, regra nº6).
"""
import os
import sys

import ezdxf

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402

T = dx.TextAnnotation
LINHA = "códigos curtos (2 caracteres"


def _arquivo(tmp_path, monta=None):
    """Uma planta com a legenda de esquadrias em TEXT: J1 três vezes, J2, P1 e J10."""
    doc = ezdxf.new("R2018")
    doc.header["$INSUNITS"] = 6
    msp = doc.modelspace()
    msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "ARQ-PAREDE"})
    for i, t in enumerate(["J1", "J1", "J1", "J2", "P1", "J10", "JANELA DE CORRER"]):
        msp.add_text(t, dxfattribs={"height": 0.2, "layer": "ARQ-ESQUADRIA",
                                    "insert": (1 + i, 2)})
    # camada que só tem código curto: hoje nem aparece na seção
    msp.add_text("V3", dxfattribs={"height": 0.2, "layer": "EST-VIGA", "insert": (1, 5)})
    msp.add_text("V3", dxfattribs={"height": 0.2, "layer": "EST-VIGA", "insert": (4, 5)})
    if monta:
        monta(doc, msp)
    p = str(tmp_path / "planta.dxf")
    doc.saveas(p)
    return p


def _prompt(tmp_path, monkeypatch, chave, monta=None):
    if chave is None:
        monkeypatch.delenv("CODIGO_CURTO_NOS_TEXTOS", raising=False)
    else:
        monkeypatch.setenv("CODIGO_CURTO_NOS_TEXTOS", chave)
    ex = dx.extract_dxf(_arquivo(tmp_path, monta))
    return ex, ex.to_structured_prompt()


# ── a régua ──────────────────────────────────────────────────────────────────

def test_so_letra_mais_digito_e_codigo_curto():
    tx = ([T("ARQ-ESQ", "J1")] * 3
          + [T("ARQ-ESQ", "j1"), T("ARQ-ESQ", "J2"), T("ARQ-ESQ", "P1"),
             T("ARQ-ESQ", "TH"), T("ARQ-ESQ", "00"), T("ARQ-ESQ", "A."), T("ARQ-ESQ", "1A"),
             T("ARQ-ESQ", "J10"), T("ARQ-ESQ", "J"), T("EST-VIGA", "V3")])
    codigos, reg = dx.codigos_curtos_dos_textos(tx)
    assert codigos == {"ARQ-ESQ": [("J1", 4), ("J2", 1), ("P1", 1)], "EST-VIGA": [("V3", 1)]}
    assert reg["codigos"] == 4 and reg["ocorrencias"] == 7 and reg["camadas"] == 2
    # "TH", "00", "A." e "1A" têm 2 caracteres e seguem de fora — o registro conta
    assert reg["outros_2"] == 4
    assert reg["exemplos"][0] == "J1×4"


def test_texto_de_vista_e_etiqueta_solta_nao_entram():
    """Os dois têm bloco próprio no prompt; a etiqueta solta já passa com 2."""
    vista, tag = T("ARQ-ESQ", "J1"), T("ARQ-ESQ", "J2")
    vista.fora_da_contagem = True
    tag.de_attdef = True
    codigos, reg = dx.codigos_curtos_dos_textos([vista, tag, T("ARQ-ESQ", "P1")])
    assert codigos == {"ARQ-ESQ": [("P1", 1)]} and reg["outros_2"] == 0


def test_sem_texto_nenhum_o_registro_vem_zerado():
    codigos, reg = dx.codigos_curtos_dos_textos([])
    assert codigos == {} and reg["codigos"] == 0 and reg["exemplos"] == []
    assert dx.codigos_curtos_dos_textos(None)[0] == {}


# ── a chave nasce em 0 ───────────────────────────────────────────────────────

def test_sem_a_chave_o_prompt_e_os_metadados_sao_os_de_hoje(tmp_path, monkeypatch):
    ex, p = _prompt(tmp_path, monkeypatch, None)
    assert LINHA not in p
    assert "codigos_curtos_no_prompt" not in (ex.metadata or {})
    linhas = [ln.strip() for ln in p.splitlines()]
    assert "J10" in linhas and "JANELA DE CORRER" in linhas     # o que já passava, passa
    assert not any(ln.split("   ")[0] in ("J1", "J2", "P1", "V3") for ln in linhas)
    assert "[EST-VIGA]:" not in linhas


def test_chave_em_zero_e_igual_a_sem_chave(tmp_path, monkeypatch):
    _ex, sem = _prompt(tmp_path, monkeypatch, None)
    ex0, zero = _prompt(tmp_path, monkeypatch, "0")
    assert zero == sem and "codigos_curtos_no_prompt" not in (ex0.metadata or {})


# ── com a chave ──────────────────────────────────────────────────────────────

def test_com_a_chave_o_codigo_vem_numa_linha_a_parte(tmp_path, monkeypatch):
    _ex, p = _prompt(tmp_path, monkeypatch, "1")
    cod = [ln.strip() for ln in p.splitlines() if LINHA in ln]
    assert len(cod) == 2, cod
    esq = next(ln for ln in cod if "J1" in ln)
    assert esq.endswith("J1 ×3; J2; P1"), esq
    assert next(ln for ln in cod if "V3" in ln).endswith("V3 ×2")


def test_a_camada_que_so_tem_codigo_curto_passa_a_aparecer(tmp_path, monkeypatch):
    _ex, p = _prompt(tmp_path, monkeypatch, "1")
    linhas = [ln.strip() for ln in p.splitlines()]
    i = linhas.index("[EST-VIGA]:")
    assert LINHA in linhas[i + 1]


def test_com_a_chave_nada_do_prompt_de_hoje_some(tmp_path, monkeypatch):
    """O código não disputa o teto de 50 da camada: o prompt com a chave é o de
    hoje MAIS as linhas novas, na mesma ordem."""
    def monta(doc, msp):
        for i in range(60):       # estoura o teto da camada
            msp.add_text("AMBIENTE %02d" % i, dxfattribs={"height": 0.2, "layer": "ARQ-ESQUADRIA",
                                                         "insert": (i, 9)})
    _ex, sem = _prompt(tmp_path, monkeypatch, None, monta)
    _ex1, com = _prompt(tmp_path, monkeypatch, "1", monta)
    resto = iter(com.splitlines())
    faltou = [ln for ln in sem.splitlines() if not any(ln == x for x in resto)]
    assert not faltou, faltou[:5]
    novas = [ln for ln in com.splitlines() if ln not in sem.splitlines()]
    assert novas and all(LINHA in ln or ln.strip() == "[EST-VIGA]:" for ln in novas), novas


def test_a_chave_e_lida_na_extracao_e_viaja_nos_metadados(tmp_path, monkeypatch):
    """O prompt é refeito no servidor, que não tem a chave da avaliação: a
    decisão viaja com a extração e não sai crua no prompt."""
    ex, p = _prompt(tmp_path, monkeypatch, "1")
    assert (ex.metadata or {}).get("codigos_curtos_no_prompt") is True
    assert "codigos_curtos_no_prompt" in dx.DXFExtraction._METADADOS_FORA_DO_PROMPT
    assert "codigos_curtos_no_prompt" not in p
    monkeypatch.delenv("CODIGO_CURTO_NOS_TEXTOS", raising=False)
    assert ex.to_structured_prompt() == p, "refeito sem a chave no ambiente, o prompt mudou"


def test_a_etiqueta_solta_segue_no_bloco_dela(tmp_path, monkeypatch):
    def monta(doc, msp):
        for i in range(2):
            msp.add_attdef("P7", (1 + i, 7), dxfattribs={"height": 0.2, "layer": "ARQ-SIMB"})
    _ex, p = _prompt(tmp_path, monkeypatch, "1", monta)
    assert not any(LINHA in ln and "P7" in ln for ln in p.splitlines())
    assert "ETIQUETAS SOLTAS NO DESENHO" in p


# ── o registro ───────────────────────────────────────────────────────────────

def test_a_chave_e_o_log_estao_registrados():
    import main
    assert "CODIGO_CURTO_NOS_TEXTOS" in main._CHAVES_AVALIAVEIS
    assert "motor:codigo-curto" in main._STAGES_DIAGNOSTICO
