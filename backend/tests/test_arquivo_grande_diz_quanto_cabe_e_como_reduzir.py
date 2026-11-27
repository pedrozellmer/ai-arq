# -*- coding: utf-8 -*-
"""Arquivo grande demais: a mensagem diz QUANTO cabe e COMO reduzir — e não promete.

🩸 27/11/2026. Um cliente mandou um DWG de 101 MB. A tela disse "grande demais
(101 MB) — o que resolve é um PURGE no desenho", sem dizer quanto cabe. Ele fez
o PURGE, o arquivo foi pra 84 MB e bateu de novo. Quando o projeto inteiro
falhou, o e-mail disse "você não precisa fazer nada, você recebe o projeto
reprocessado" e, no atalho, "limpe com o PURGE". Foram seis envios na mesma
tarde.

🔑 O PURGE só tira o que NÃO está em uso. Abrindo o arquivo: as plantas eram
menos de 1% do peso; quase metade era imagem colada, e o resto bloco muito
detalhado — tudo em uso. Mesma causa de um caso de 22/10.

Três coisas travadas aqui:
  1. o tipo `limite-prancha-grande` é passo a passo (decisão do Pedro: "tirar
     só neste tipo") — sem a promessa de reprocesso, nem no texto nem na ARTE;
  2. o aviso da falha parcial diz o teto quando quem recusou foi o tamanho do
     DWG, e NÃO diz número quando a recusa veio do DXF (ali o DWG pode ser
     pequeno, e "lemos DWG de até N MB" não explicaria nada);
  3. o conselho é salvar só as plantas; o PURGE aparece como ajuda, com o
     limite dele dito.
"""
import os
import sys

import pytest

_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _BACKEND)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import falhas                                              # noqa: E402
import main                                                # noqa: E402
import test_avisos_de_falha_parcial_dizem_a_verdade as _parcial   # noqa: E402

_TIPO = "limite-prancha-grande"


def _email(tipo=_TIPO):
    assunto, html = main._build_email_de_falha(tipo, "Fulano", "Obra Exemplo",
                                               arquivo="Planta.dwg", job_id="abc12345")
    return assunto, falhas._sem_tags(html), html


# ── 1. o tipo virou passo a passo ───────────────────────────────────────────
def test_o_email_de_arquivo_grande_nao_promete_reprocesso():
    assunto, txt, html = _email()
    for frase in ("você recebe o projeto reprocessado", "você não precisa fazer nada",
                  "Já estamos resolvendo"):
        assert frase not in txt, (
            "o e-mail de arquivo grande voltou a prometer (%r) — e a casa não "
            "tem caminho testado pra reprocessar esse arquivo" % frase)
    assert "problema do nosso lado" not in assunto.lower()
    assert "passou do tamanho" in assunto


def test_a_ARTE_do_email_tambem_nao_promete_nem_manda_pro_DXF():
    """A promessa mora ESCRITA na `falha-nossa.png`, e a `falha-arquivo.png`
    desenha "DWG → DXF". Trocar o texto e deixar a arte era entregar as duas
    histórias no mesmo e-mail."""
    arte = falhas.TIPOS[_TIPO]["arte"]
    assert arte not in ("falha-nossa.png", "falha-arquivo.png"), arte
    _, _, html = _email()
    assert arte in html and "falha-nossa.png" not in html


def test_o_limite_continua_sendo_dito_como_NOSSO():
    """Tirar a promessa não é virar a culpa pro cliente."""
    _, txt, _ = _email()
    assert "O desenho não tem defeito: o limite é nosso." in txt


def test_os_passos_dizem_como_reduzir_e_o_que_o_PURGE_nao_faz():
    _, txt, _ = _email()
    assert "WBLOCK" in txt, "sumiu o caminho que de fato reduz: salvar só as plantas"
    assert "O PURGE sozinho não tira o que está em uso" in txt
    assert "Não adianta reexportar em DXF" in txt


def test_CONTROLE_os_outros_problemas_nossos_continuam_prometendo():
    """🧪 Sem isto, um conserto que apagasse a promessa de TODO tipo passaria
    nos testes de cima. A regra de 25/09 vale pros outros."""
    for outro in ("limite-arquivo-grande", "limite-memoria", "erro-no-sistema"):
        assunto, txt, html = _email(outro)
        assert "você recebe o projeto reprocessado" in txt, outro
        assert "falha-nossa.png" in html, outro


def test_o_aviso_pro_Pedro_nao_manda_reprocessar_o_que_ninguem_prometeu():
    aviso = falhas.TIPOS[_TIPO]["aviso"].lower()
    assert "reprocessar" not in aviso
    assert "passo a passo" in aviso


# ── 2 e 3. o aviso da falha parcial ─────────────────────────────────────────
def _produtores():
    """(linha, mensagem) dos três produtores REAIS, avaliados do main.py."""
    return list(_parcial._PRODUTORES)


def _do_dwg(msg):
    return "hoje lemos DWG de até " in msg


def test_so_UM_produtor_sabe_o_teto_do_DWG():
    """A recusa pelo tamanho do DWG é a única que conhece o número. As outras
    duas recusam pelo DXF já convertido."""
    com = [l for l, m in _produtores() if _do_dwg(m)]
    assert len(com) == 1, (
        "esperava UM produtor dizendo o teto do DWG, achei %d (linhas %s)"
        % (len(com), com))


@pytest.mark.parametrize("linha,msg", _produtores(), ids=[str(l) for l, _ in _produtores()])
def test_o_aviso_manda_salvar_so_as_plantas(linha, msg):
    (aviso,) = _parcial._conselho(dxf_errors=[msg])
    assert "salve só as plantas que você precisa medir" in aviso, (linha, aviso)
    assert "WBLOCK" in aviso, (linha, aviso)
    assert "não tira imagem colada nem bloco em uso" in aviso, (
        "o PURGE voltou a aparecer sem o limite dele (main.py:%d): %r" % (linha, aviso))
    assert "um PURGE no desenho" not in aviso, (
        "voltou a receita antiga, que não resolve arquivo pesado por imagem "
        "colada (main.py:%d): %r" % (linha, aviso))


@pytest.mark.parametrize("linha,msg", _produtores(), ids=[str(l) for l, _ in _produtores()])
def test_o_aviso_diz_quanto_cabe_SO_quando_a_recusa_foi_pelo_DWG(linha, msg):
    (aviso,) = _parcial._conselho(dxf_errors=[msg])
    if _do_dwg(msg):
        assert "hoje lemos DWG de até " in aviso and " MB)" in aviso, (
            "a recusa pelo tamanho do DWG (main.py:%d) não disse quanto cabe: "
            "%r" % (linha, aviso))
    else:
        assert "lemos DWG de até" not in aviso, (
            "a recusa pelo DXF (main.py:%d) ganhou um teto de DWG que não é o "
            "motivo dela: %r" % (linha, aviso))


def test_o_numero_do_aviso_e_o_do_produtor_e_nao_um_numero_fixo():
    """🪤 Número escrito à mão no aviso envelhece calado quando o teto muda."""
    msg = "P.dwg: essa prancha é grande demais pro nosso limite de memória de hoje " \
          "(300 MB; hoje lemos DWG de até 137 MB) — o arquivo não tem defeito"
    (aviso,) = _parcial._conselho(dxf_errors=[msg])
    assert "(hoje lemos DWG de até 137 MB)" in aviso, aviso


def test_o_teto_do_produtor_e_o_do_extrator():
    import dwg_extractor
    fonte = _parcial._FONTE
    i = fonte.index("hoje lemos DWG de até {_TETO_DWG // 1048576} MB")
    antes = fonte[max(0, i - 2500):i]
    assert "from dwg_extractor import _MAX_DWG_BYTES as _TETO_DWG" in antes, (
        "o número que o cliente lê não vem mais do teto que o extrator aplica")
    assert dwg_extractor._MAX_DWG_BYTES > 0


def test_CONTROLE_prancha_de_soluco_nao_ganha_receita_de_arquivo_grande():
    (aviso,) = _parcial._conselho(dxf_errors=[_parcial._SOLUCO])
    assert "WBLOCK" not in aviso and "lemos DWG" not in aviso, aviso
