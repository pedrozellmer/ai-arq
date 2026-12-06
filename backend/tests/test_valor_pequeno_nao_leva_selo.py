# -*- coding: utf-8 -*-
"""Linha que diz que o próprio valor é pequeno demais não leva selo de medido.

🩸 06/12/2026: uma escola com 29 portas saiu com "Soleira 0,12 ml" e ✓ MEDIDO,
e a nota da mesma linha dizia "Valor muito pequeno — provável que apenas 1
soleira foi desenhada". O selo veio da IA; a dúvida que ela escreveu só era
conferida na porta de promoção. E um conduíte de 0,90 m, rebaixado por medir só
parte do item, ganhou o ✓ de volta da chave do selo logo depois.
📏 Alcance medido antes (m/m² com selo, clientes, desde 28/09): 8 em 490 linhas.
🔑 VALOR_PEQUENO_NAO_LEVA_SELO: em 0 o motor só conta; em 1 rebaixa e não promove.
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import engine_rules as er  # noqa: E402
import main  # noqa: E402
from models import Confidence  # noqa: E402

CHAVE = "VALOR_PEQUENO_NAO_LEVA_SELO"

# ── Frases REAIS de linhas com selo (layer trocado por nome genérico) ───────
_DIZ_QUE_E_PEQUENO = [
    "Fonte: comprimento do layer 'SOLEIRAS' = 0,12 m. Valor muito pequeno — "
    "provável que apenas 1 soleira foi desenhada nesta prancha.",
    "Fonte: comprimento do layer 'SOLEIRAS' = 0.12 m. Valor muito baixo — "
    "possivelmente fragmento residual no arquivo.",
    "Fonte: comprimento medido no layer 'EL-TUBULACAO' = 0,27 m. Valor muito "
    "pequeno — provavelmente fragmento ou trecho de detalhe.",
    "Fonte: comprimento medido no layer 'EL-TUBULACAO' = 0,27 m. ATENÇÃO: valor "
    "muito baixo — provável trecho de detalhe ou conexão pontual desta prancha.",
    "Fonte: comprimento do layer 'ELETRODUTO_PISO' = 0,83 m. Valor reduzido — "
    "possivelmente trecho de passagem localizado.",
    "Fonte: comprimento total do layer 'CONDUITES' = 0.90 m. Comprimento muito "
    "reduzido — provavelmente trecho de conexão pontual.",
    "Fonte: comprimento do layer 'MURO' = 5,86 m. Comprimento muito curto — pode "
    "ser apenas um trecho de muro visível na implantação.",
    "Fonte: comprimento layer ALV = 2,75 m (COMPRIMENTOS POR LAYER). Quantidade "
    "muito reduzida — pode ser elemento residual ou detalhe.",
    "Fonte: comprimento do layer 'ELETRICO' = 2.75 m. Layer secundário de "
    "circuitos. Valor baixo — pode ser trecho específico.",
    "Fonte: hachura do layer 'PISO' = 0,40 m². Área muito pequena para o "
    "ambiente inteiro.",
]

# ── O que a lista inteira de dúvidas pegaria e NÃO é dúvida do valor ────────
_NAO_DIZ = [
    "",
    "Fonte: comprimento do layer 'ALV' = 393,40 m (medição de linha dupla pelo "
    "eixo, já deduzida dupla contagem).",
    "Fonte: layer 'LEITOS' = 395.53 m (medido pelo eixo, bordas não duplicadas).",
    "⚠ 4 outros itens m² do mesmo layer 'PISO' marcados como estimado (possível "
    "sobreposição: 186.84 m²; 175.01 m²).",
    "Fonte: comprimento do layer 'A-CONSTRUIR' = 62,19 m. Layer genérico; pode "
    "incluir paredes de alvenaria e muretas.",
    "Fonte: comprimento do layer 'DUTO' = 3,93 m. Trecho curto de ligação ao "
    "equipamento.",
    "Fonte: hachura do layer 'PISO' = 3,20 m². Área pequena do lavabo.",
    "Fonte: comprimento do layer 'RODAPE' = 48,10 m. O valor não é pequeno: "
    "fecha com o perímetro dos ambientes.",
    "Fonte: comprimento do layer 'RODAPE' = 48,10 m. Peça de seção muito "
    "reduzida, conforme detalhe.",
]


@pytest.mark.parametrize("unidade", ["ml", "m", "m²", " M2 "])
@pytest.mark.parametrize("nota", _DIZ_QUE_E_PEQUENO)
def test_a_frase_sobre_o_valor_e_lida(nota, unidade):
    assert er.numero_declarado_pequeno_demais(nota, unidade)


@pytest.mark.parametrize("nota", _NAO_DIZ)
def test_o_que_nao_fala_do_valor_fica_de_fora(nota):
    assert er.numero_declarado_pequeno_demais(nota, "ml") == ""


# 🪤 A única linha de CONTAGEM que a frase pegava: a dúvida é do tamanho do
# bloco, e a porta é 1 mesmo.
_PORTA_DE_BBOX_PEQUENO = ("Fonte: bloco 'PORTA-VENEZIANA' na fachada: 1 un. Dimensão "
                          "~0,34×0,25m (área muito pequena — confirmar se dimensão "
                          "do bbox está correta).")


@pytest.mark.parametrize("unidade", ["un", "cj", "vb", "pç", "kg", "", None])
def test_em_contagem_a_frase_fala_da_peca_e_nao_vale(unidade):
    assert er.numero_declarado_pequeno_demais(_PORTA_DE_BBOX_PEQUENO, unidade) == ""
    assert er.numero_declarado_pequeno_demais(_DIZ_QUE_E_PEQUENO[0], unidade) == ""


def test_controle_a_mesma_frase_em_linha_de_area_vale():
    assert er.numero_declarado_pequeno_demais(_PORTA_DE_BBOX_PEQUENO, "m²")


def test_aguenta_None():
    assert er.numero_declarado_pequeno_demais(None, "ml") == ""


# ══════════════════════════════════════════════════════════════════════════
#  A LINHA QUE JÁ CHEGA COM SELO
# ══════════════════════════════════════════════════════════════════════════
class _Item:
    def __init__(self, desc, selo, obs, qtd=0.12, unit="ml"):
        self.unit = unit
        self.description = desc
        self.confidence = selo
        self.observations = obs
        self.quantity = qtd


def _prepara(monkeypatch, valor):
    logs = []
    monkeypatch.setattr(main, "_chave_do_job",
                        lambda j, n, p="0": valor if n == CHAVE else "x")
    monkeypatch.setattr(main, "_log_error", lambda *a, **k: logs.append(a))
    return logs


def _itens():
    return [
        _Item("Soleira", Confidence.CONFIRMADO, _DIZ_QUE_E_PEQUENO[0]),
        _Item("Rodapé", Confidence.CONFIRMADO, _NAO_DIZ[1], 393.4),
        _Item("Eletroduto", Confidence.ESTIMADO, _DIZ_QUE_E_PEQUENO[2], 0.27),
        _Item("Porta veneziana", Confidence.CONFIRMADO, _PORTA_DE_BBOX_PEQUENO, 1, "un"),
    ]


def test_com_a_chave_em_0_nada_muda_e_o_alcance_e_contado(monkeypatch):
    logs = _prepara(monkeypatch, "0")
    itens = _itens()
    antes = [(i.confidence, i.observations, i.quantity) for i in itens]
    assert main._rebaixa_selo_de_valor_pequeno("j", itens) == 1
    assert [(i.confidence, i.observations, i.quantity) for i in itens] == antes
    assert logs == [("motor:selo-valor-pequeno",
                     "linhas=1 rebaixou=0 | Soleira (Valor muito pequeno)", "j")]


def test_com_a_chave_em_1_so_a_linha_com_selo_e_frase_cai(monkeypatch):
    logs = _prepara(monkeypatch, "1")
    itens = _itens()
    assert main._rebaixa_selo_de_valor_pequeno("j", itens) == 1
    soleira, rodape, eletroduto, porta = itens
    # contagem com a frase sobre o tamanho do bloco: fica com o selo
    assert porta.confidence == Confidence.CONFIRMADO
    assert porta.observations == _PORTA_DE_BBOX_PEQUENO
    assert soleira.confidence == Confidence.ESTIMADO
    assert soleira.observations.startswith(main._AVISO_VALOR_PEQUENO)
    # o número não muda e a nota original continua inteira na linha
    assert soleira.quantity == 0.12
    assert _DIZ_QUE_E_PEQUENO[0] in soleira.observations
    # controle: selo sem a frase fica; estimado com a frase não ganha aviso
    assert rodape.confidence == Confidence.CONFIRMADO
    assert rodape.observations == _NAO_DIZ[1]
    assert eletroduto.confidence == Confidence.ESTIMADO
    assert eletroduto.observations == _DIZ_QUE_E_PEQUENO[2]
    assert logs[0][1].startswith("linhas=1 rebaixou=1 |")


def test_rodar_duas_vezes_nao_repete_o_aviso(monkeypatch):
    _prepara(monkeypatch, "1")
    itens = _itens()
    main._rebaixa_selo_de_valor_pequeno("j", itens)
    itens[0].confidence = Confidence.CONFIRMADO      # alguém devolveu o selo
    main._rebaixa_selo_de_valor_pequeno("j", itens)
    assert itens[0].confidence == Confidence.ESTIMADO
    assert itens[0].observations.count(main._AVISO_VALOR_PEQUENO) == 1


def test_sem_linha_pequena_nao_registra(monkeypatch):
    logs = _prepara(monkeypatch, "1")
    assert main._rebaixa_selo_de_valor_pequeno("j", [_itens()[1]]) == 0
    assert logs == []


def test_falha_la_dentro_nao_derruba_o_job_e_fica_registrada(monkeypatch):
    logs = _prepara(monkeypatch, "1")

    class _Quebra:
        confidence = Confidence.CONFIRMADO
        description = "x"
        unit = "ml"

        @property
        def observations(self):
            raise RuntimeError("pane")

    assert main._rebaixa_selo_de_valor_pequeno("j", [_Quebra()]) == 0
    assert logs[0][0] == "motor:selo-valor-pequeno" and "FALHOU" in logs[0][1]


# ══════════════════════════════════════════════════════════════════════════
#  A PORTA DE PROMOÇÃO
# ══════════════════════════════════════════════════════════════════════════
_INDICE = {"comprimento": [("CONDUITES", 0.90), ("RODAPE", 48.10)],
           "area": [], "contagem": []}
_AVISO_PARCIAL = ("⚠ O número mede só PARTE deste item — o próprio levantamento "
                  "diz isso na observação abaixo. Não leve como quantidade "
                  "fechada: cobre só parte do que existe. ")


def _linha(layer, qtd, nota):
    return {"description": "Conduíte", "unit": "ml", "quantity": qtd,
            "confidence": "estimado", "origem": "dxf_geom",
            "observations": "Fonte: comprimento total do layer '%s' = %.2f m. %s"
                            % (layer, qtd, nota)}


def test_a_porta_marca_a_linha_que_diz_que_o_valor_e_reduzido():
    prom = er.selo_com_prova_da_geometria(
        [_linha("CONDUITES", 0.90, "Comprimento muito reduzido — provavelmente "
                                   "trecho de conexão pontual.")], _INDICE)
    assert len(prom) == 1 and prom[0]["numero_pequeno_ou_parcial"]


def test_a_porta_marca_a_linha_que_o_parcial_acabou_de_rebaixar():
    linha = _linha("CONDUITES", 0.90, "Trecho parcial representado nesta prancha.")
    linha["observations"] = _AVISO_PARCIAL + linha["observations"]
    prom = er.selo_com_prova_da_geometria([linha], _INDICE)
    assert len(prom) == 1 and prom[0]["numero_pequeno_ou_parcial"] == "mede só parte"


def test_controle_linha_limpa_passa_pela_porta_sem_marca():
    prom = er.selo_com_prova_da_geometria(
        [_linha("RODAPE", 48.10, "Confirmar material no memorial.")], _INDICE)
    assert len(prom) == 1 and prom[0]["numero_pequeno_ou_parcial"] == ""


def _promovidos():
    return [{"indice": 0, "descricao": "Conduíte", "ressalva_da_peca": "",
             "numero_pequeno_ou_parcial": "Comprimento muito reduzido"},
            {"indice": 1, "descricao": "Rodapé", "ressalva_da_peca": "",
             "numero_pequeno_ou_parcial": ""}]


def test_porta_com_a_chave_em_0_promove_e_conta(monkeypatch):
    logs = _prepara(monkeypatch, "0")
    assert main._tira_promocao_de_valor_pequeno("j", _promovidos()) == _promovidos()
    assert logs == [("motor:selo-valor-pequeno",
                     "porta linhas=1 tirou=0 | Conduíte (Comprimento muito reduzido)", "j")]


def test_porta_com_a_chave_em_1_so_a_linha_marcada_sai(monkeypatch):
    logs = _prepara(monkeypatch, "1")
    assert [p["indice"] for p in
            main._tira_promocao_de_valor_pequeno("j", _promovidos())] == [1]
    assert logs[0][1].startswith("porta linhas=1 tirou=1 |")


def test_o_filtro_da_porta_que_o_motor_chama_passa_por_este(monkeypatch):
    """O process_job chama `_tira_promocao_com_ressalva`; é ele que encadeia."""
    _prepara(monkeypatch, "1")
    assert [p["indice"] for p in
            main._tira_promocao_com_ressalva("j", _promovidos())] == [1]


# ══════════════════════════════════════════════════════════════════════════
#  A CHAVE E O LUGAR NA FILA
# ══════════════════════════════════════════════════════════════════════════
def test_chave_avaliavel_etapa_de_diagnostico_e_nasce_desligada():
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert "motor:selo-valor-pequeno" in main._STAGES_DIAGNOSTICO
    assert main._chave_do_job("job-sem-avaliacao", CHAVE) == "0"


def test_o_motor_chama_a_trava_depois_do_parcial_e_antes_da_chave_do_selo():
    with open(os.path.join(os.path.dirname(_AQUI), "main.py"), encoding="utf-8") as f:
        src = f.read()
    chamada = "            _rebaixa_selo_de_valor_pequeno(job_id, all_items)\n"
    assert src.count(chamada) == 1
    aqui = src.index(chamada)
    assert src.index("from engine_rules import numero_declarado_parcial") < aqui
    assert aqui < src.index("from engine_rules import (selo_com_prova_da_geometria")
    assert aqui < src.index("        # 🚨 AQUI é o fim da fila de quem rebaixa selo")
