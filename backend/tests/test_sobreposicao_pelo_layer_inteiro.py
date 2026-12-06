# -*- coding: utf-8 -*-
"""O aviso de sobreposição compara o nome INTEIRO do layer (06/12/2026).

🩸 A régua que lê o layer da observação para no primeiro espaço, ponto, "$" ou
acento. 'ARQ_PAG.PISO_A' e 'ARQ_PAG.PISO_B' viram os dois 'ARQ_PAG', e a regra
avisa "possível sobreposição" entre dois pisos de layers DIFERENTES, rebaixando
o menor. 📏 30 dias: 861 linhas com o aviso em 56 projetos; das 247 que citam o
layer entre aspas, 142 têm o nome cortado.

🔑 Chave SOBREPOSICAO_PELO_LAYER_INTEIRO, nasce em 0: sem ela a regra junta como
sempre e o registro diz quantos avisos sairiam.

🪤 Nomes e layers FICTÍCIOS (repositório público, regra nº6).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main  # noqa: E402


class _Item:
    def __init__(self, desc, unit, qty, obs, conf="confirmado"):
        self.description = desc
        self.unit = unit
        self.quantity = qty
        self.observations = obs
        self.confidence = conf
        self.origem = ""
        self.discipline = ""


def _cita(layer):
    return "Fonte: hatch do layer '%s'." % layer


def _selo(it):
    return str(getattr(it.confidence, "value", it.confidence))


def _tem_aviso(it):
    return "sobreposi" in (it.observations or "").lower()


def _dois_pisos(a="ARQ_PAG.PISO_A", b="ARQ_PAG.PISO_B"):
    return [_Item("Piso elevado", "m²", 30, _cita(a)),
            _Item("Piso cerâmico", "m²", 12, _cita(b))]


# ── a chave nasce em 0: a regra de hoje, intocada ────────────────────────────

def test_CONTROLE_sem_a_chave_o_nome_cortado_ainda_junta():
    """O defeito existe e fica como está até a chave ligar."""
    itens = _dois_pisos()
    main._apply_post_consolidation_rules(itens)
    assert _tem_aviso(itens[0]) and _tem_aviso(itens[1])
    assert _selo(itens[1]) == "estimado" and "layer 'ARQ_PAG'" in itens[1].observations


def test_a_leitura_do_layer_das_outras_travas_nao_mudou():
    """`_LAYER_RE` serve as travas de anotação e de carimbo: fica como é."""
    assert main._extract_layer_from_obs(_cita("ARQ_PAG.PISO_A")) == "ARQ_PAG"
    assert main._layers_da_obs(_cita("PISO CERAMICO")) == ["PISO"]


# ── com a chave ──────────────────────────────────────────────────────────────

def test_layers_diferentes_com_o_mesmo_comeco_nao_levam_aviso():
    for a, b in (("ARQ_PAG.PISO_A", "ARQ_PAG.PISO_B"),
                 ("PISO CERAMICO", "PISO VINILICO"),
                 ("Padrão de superfície", "Padrão de parede"),
                 ("XR-Base$0$ARQ-PISO", "XR-Base$0$ARQ-FORRO")):
        itens = _dois_pisos(a, b)
        _saida, n = main._apply_post_consolidation_rules(itens, layer_inteiro=True)
        assert not any(_tem_aviso(i) for i in itens), (a, b)
        assert [_selo(i) for i in itens] == ["confirmado", "confirmado"] and n == 0


def test_CONTROLE_o_mesmo_layer_inteiro_continua_avisando():
    """O conserto não pode virar 'desligar a regra'."""
    itens = _dois_pisos("ARQ_PAG.PISO_A", "ARQ_PAG.PISO_A")
    _saida, n = main._apply_post_consolidation_rules(itens, layer_inteiro=True)
    assert n == 1 and _selo(itens[1]) == "estimado" and _selo(itens[0]) == "confirmado"
    assert "layer 'ARQ_PAG.PISO_A'" in itens[1].observations     # o aviso diz o nome inteiro


def test_CONTROLE_o_layer_que_ja_vinha_inteiro_avisa_igual_com_e_sem_a_chave():
    for liga in (False, True):
        itens = _dois_pisos("ARQ-ALV", "ARQ-ALV")
        main._apply_post_consolidation_rules(itens, layer_inteiro=liga)
        assert _tem_aviso(itens[0]) and _selo(itens[1]) == "estimado", liga


def test_sem_aspas_vale_o_maior_nome_que_outra_linha_citou():
    itens = [_Item("Piso cerâmico", "m²", 30, _cita("PISO CERAMICO")),
             _Item("Rodapé cerâmico", "m²", 4, "Área medida no layer PISO CERAMICO. Conferir."),
             _Item("Piso vinílico", "m²", 18, _cita("PISO VINILICO"))]
    main._apply_post_consolidation_rules(itens, layer_inteiro=True)
    assert _tem_aviso(itens[0]) and _tem_aviso(itens[1])      # os dois do cerâmico
    assert not _tem_aviso(itens[2])                             # o vinílico fica de fora


def test_o_nome_conhecido_so_vale_inteiro():
    """'PISO CERAMICO' conhecido não estica 'PISO CERAMICO_2' nem 'PISO CERAMICO.A'."""
    con = {"PISO CERAMICO"}
    assert main._layer_inteiro_da_obs("no layer PISO CERAMICO, hatch", con) == "PISO CERAMICO"
    assert main._layer_inteiro_da_obs("no layer PISO CERAMICO.", con) == "PISO CERAMICO"
    assert main._layer_inteiro_da_obs("no layer PISO CERAMICO_2", con) == "PISO"
    assert main._layer_inteiro_da_obs("no layer PISO CERAMICO.A", con) == "PISO"
    assert main._layer_inteiro_da_obs("no layer PISO de madeira", con) == "PISO"


def test_sem_citacao_que_a_regua_de_hoje_ache_nao_ha_layer():
    for obs in ("", "sem camada nenhuma", "layer de anotação ARQ-TEXTO", "layer 04"):
        assert main._layer_inteiro_da_obs(obs) == main._extract_layer_from_obs(obs) == ""


def test_sem_aspas_e_sem_nome_conhecido_e_o_pedaco_de_hoje():
    """Inclusive onde a régua de hoje lê prosa como layer: isso não muda aqui."""
    for obs in ("medido no layer ARQ-PISO da planta", "sem layer nenhum",
                "layer PISO CERAMICO esmaltado"):
        assert main._layer_inteiro_da_obs(obs) == main._extract_layer_from_obs(obs) != ""


def test_aspas_sem_fechar_caem_no_pedaco_de_hoje():
    assert main._layer_inteiro_da_obs("layer 'ARQ-PISO sem fechar") == "ARQ-PISO"
    longo = "layer 'ARQ-PISO " + "x" * 200 + "'"
    assert main._layer_inteiro_da_obs(longo) == "ARQ-PISO"


def test_o_layer_de_anotacao_e_reconhecido_pelo_nome_inteiro():
    """'ANT - Texto & Cota' cortado vira 'ANT', que não parece anotação; inteiro, parece."""
    itens = _dois_pisos("ANT - Texto & Cota", "ANT - Texto & Cota")
    main._apply_post_consolidation_rules(itens)
    assert _tem_aviso(itens[1])                                 # hoje: acusa
    itens = _dois_pisos("ANT - Texto & Cota", "ANT - Texto & Cota")
    main._apply_post_consolidation_rules(itens, layer_inteiro=True)
    assert not any(_tem_aviso(i) for i in itens)


def test_so_area_e_volume_entram_como_hoje():
    itens = [_Item("Rodapé", "m", 30, _cita("ARQ-RODAPE")),
             _Item("Rodapé 2", "m", 12, _cita("ARQ-RODAPE"))]
    main._apply_post_consolidation_rules(itens, layer_inteiro=True)
    assert not any(_tem_aviso(i) for i in itens)


# ── o registro (o alcance, antes de ligar) ───────────────────────────────────

def test_o_registro_diz_quantos_avisos_sairiam_sem_mudar_nada():
    itens = _dois_pisos() + _dois_pisos("ARQ-ALV", "ARQ-ALV")
    reg = {}
    main._apply_post_consolidation_rules(itens, registro=reg)
    assert reg["liga"] is False
    assert (reg["avisos_hoje"], reg["avisos_inteiro"]) == (2, 1)
    assert (reg["grupos_hoje"], reg["grupos_inteiro"]) == (2, 1)
    assert reg["cortados"] == 2 and "ARQ_PAG>ARQ_PAG.PISO_A" in reg["exemplos"]
    assert sum(_tem_aviso(i) for i in itens) == 4, "com a chave em 0 a regra é a de hoje"


def test_o_registro_e_tirado_antes_de_o_aviso_ser_escrito():
    """O aviso cita o layer entre aspas; contado depois, ele entraria na conta."""
    itens = _dois_pisos()
    reg = {}
    main._apply_post_consolidation_rules(itens, layer_inteiro=True, registro=reg)
    assert reg["liga"] is True and (reg["avisos_hoje"], reg["avisos_inteiro"]) == (1, 0)


def test_sem_registro_pedido_a_assinatura_antiga_segue_valendo():
    itens = _dois_pisos()
    saida, n = main._apply_post_consolidation_rules(itens)
    assert saida is itens and n == 1


def test_a_chave_e_o_log_estao_registrados():
    assert "SOBREPOSICAO_PELO_LAYER_INTEIRO" in main._CHAVES_AVALIAVEIS
    assert "motor:sobreposicao-layer-inteiro" in main._STAGES_DIAGNOSTICO
