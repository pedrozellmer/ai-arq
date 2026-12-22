# -*- coding: utf-8 -*-
"""Quem JÁ informou a área no envio não lê "informe a área no upload".

🩸 22/12/2026 — job `11d81972` (1 PDF, 0 linha medida). O cliente informou a
área total no envio. As linhas de piso chegaram da leitura com um número
estimado, e aí:

  1. a área informada não entra em linha que já tem número (trava `q == 0`
     de `_apply_area_honesty`, de 31/08);
  2. o número da leitura é zerado, porque não tem procedência;
  3. a linha zerada ganhava a frase "Área NÃO medida … preencha a metragem,
     informe a área no upload ou envie o DXF pra medir".

O cliente já tinha feito o que a frase pedia. Informar de novo dá no mesmo.

📏 Alcance (90 dias, sem avaliação, pelo texto do aviso de projeto): 145
projetos com área informada; 3 com linha de piso em branco convidando a
informar — 34 linhas.

🚫 O QUE ESTE CONSERTO NÃO FAZ: preencher. O projeto tinha três acabamentos
de piso; a área total iria inteira pra primeira linha da lista. O número
continua em branco. O que muda é a frase.
"""
import os
import sys

_BACKEND = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, _BACKEND)

import main  # noqa: E402
from models import BudgetItem, Confidence  # noqa: E402

_CONVITE = "informe a área no upload"
_FRASE_SEM_CONVITE = ("Área NÃO medida (lida de PDF por IA, não da geometria) — "
                      "preencha a metragem ou envie o DXF pra medir.")
_FRASE_COM_CONVITE = ("Área NÃO medida (lida de PDF por IA, não da geometria) — "
                      "preencha a metragem, informe a área no upload ou envie o "
                      "DXF pra medir.")

_PISO_A = "Piso em concreto desempenado — áreas externas"
_PISO_B = "Piso em granilite — circulações"
_PISO_C = "Piso em porcelanato técnico polido — salas"
_PAREDE = "Pintura acrílica em paredes internas, 2 demãos"


def _item(desc, q, obs="Área estimada para os ambientes identificados na planta."):
    return BudgetItem(item_num="1", description=desc, unit="m²", quantity=q,
                      observations=obs, confidence=Confidence.ESTIMADO,
                      origem="vision_pdf", ref_sheet="planta (térreo)")


def _roda(itens, total=5843.21, fonte="informado", **kw):
    return main._apply_area_honesty(itens, total, fonte, pdfvec_m2=0, **kw)


# ── O defeito ───────────────────────────────────────────────────────────────
def test_o_caso_piso_com_numero_da_leitura_e_area_informada():
    """🩸 Os três pisos do caso: zerados, e sem o convite."""
    itens = [_item(_PISO_A, 900.0), _item(_PISO_B, 1200.0), _item(_PISO_C, 2500.0)]
    preenchidos, zerados = _roda(itens)
    assert (preenchidos, zerados) == (0, 3), (
        "o teste não está no ramo do caso (nada preenchido, três zerados): %r"
        % ((preenchidos, zerados),))
    for it in itens:
        assert it.quantity == 0
        assert _CONVITE not in (it.observations or ""), (
            "a linha convida a informar a área a quem já informou:\n  "
            + (it.observations or ""))


def test_a_frase_que_sobra_e_a_combinada():
    it = _item(_PISO_C, 2500.0)
    _roda([it])
    assert (it.observations or "").endswith(_FRASE_SEM_CONVITE), it.observations


def test_o_que_sobra_continua_servindo():
    it = _item(_PISO_C, 2500.0)
    _roda([it])
    obs = it.observations or ""
    assert "Área NÃO medida" in obs
    assert "preencha a metragem" in obs and "envie o DXF pra medir" in obs


def test_o_conserto_nao_cria_numero():
    """🚫 A área informada NÃO passa a entrar em linha que veio com número."""
    itens = [_item(_PISO_A, 900.0), _item(_PISO_B, 1200.0)]
    _roda(itens)
    assert [it.quantity for it in itens] == [0, 0]


# ── 🧪 CONTROLES POSITIVOS ──────────────────────────────────────────────────
def test_CONTROLE_quem_NAO_informou_continua_convidado():
    it = _item(_PISO_C, 2500.0)
    _roda([it], total=0, fonte="")
    assert it.quantity == 0
    assert (it.observations or "").endswith(_FRASE_COM_CONVITE), it.observations


def test_CONTROLE_area_que_veio_do_desenho_nao_e_area_informada():
    """A área total lida da prancha não é declaração do cliente: ele ainda
    pode informar, e o convite fica."""
    it = _item(_PISO_C, 2500.0)
    _roda([it], total=5843.21, fonte="consenso")
    assert _CONVITE in (it.observations or ""), it.observations


def test_CONTROLE_fonte_informado_sem_area_nao_conta_como_informado():
    it = _item(_PISO_C, 2500.0)
    _roda([it], total=0, fonte="informado")
    assert _CONVITE in (it.observations or ""), it.observations


def test_CONTROLE_piso_que_chega_vazio_continua_recebendo_a_area():
    """O ramo que PREENCHE usa a mesma régua e não mudou."""
    it = _item(_PISO_C, 0, obs="")
    preenchidos, _ = _roda([it])
    assert preenchidos == 1
    assert it.quantity == 5843.21
    assert "Área informada por você" in (it.observations or "")


def test_CONTROLE_mistura_um_vazio_recebe_o_outro_fica_sem_convite():
    vazio, com_numero = _item(_PISO_A, 0, obs=""), _item(_PISO_B, 1200.0)
    preenchidos, zerados = _roda([vazio, com_numero])
    assert (preenchidos, zerados) == (1, 1)
    assert vazio.quantity == 5843.21
    assert com_numero.quantity == 0
    assert _CONVITE not in (com_numero.observations or "")


def test_CONTROLE_parede_nunca_foi_convidada_e_segue_assim():
    for total, fonte in ((5843.21, "informado"), (0, "")):
        it = _item(_PAREDE, 700.0)
        _roda([it], total=total, fonte=fonte)
        assert it.quantity == 0
        assert (it.observations or "").endswith(_FRASE_SEM_CONVITE), it.observations
