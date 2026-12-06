# -*- coding: utf-8 -*-
"""A mesma peça desenhada em duas VISTAS do export do Revit.

🩸 06/12/2026. A folha de elétrica de uma casa trazia o térreo em duas vistas
lado a lado — fiação de iluminação e fiação de tomada — e cada tomada,
interruptor e ponto de luz aparecia nas duas, com a mesma contagem. A folha
saiu no dobro, com selo. A sombra das cópias (28/09) não via: o Revit dá ao
bloco um nome POR VISTA ("FAMÍLIA - TIPO-<número>-<VISTA>") e ela casa por nome.

Chave COPIA_ENTRE_VISTAS_DO_REVIT, nasce em 0: com ela desligada NADA muda —
só o registro `copias_entre_vistas`, que vira a linha `motor:copia-entre-vistas`
do log. Cada trava tem aqui um controle que reprova sem ela.
"""
import os
import sys

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))

import dwg_extractor as dx  # noqa: E402
from dwg_extractor import (  # noqa: E402
    BlockCount, copias_com_as_vistas_do_revit, copias_em_sombra,
    familia_do_bloco, familia_entre_vistas)
from engine_rules import (  # noqa: E402
    ressalva_da_planta_repetida, selo_apos_planta_repetida)

# uma "planta": 6 tipos, cada um com 2 a 4 peças espalhadas em ~12 × 10 m
PLANTA = {
    "Tomada - 2P+T 10A": [(1.0, 1.0), (4.0, 2.5), (9.5, 7.0), (11.0, 3.0)],
    "Interruptor - Simples": [(0.5, 6.0), (7.0, 9.0)],
    "Luminaria - Plafon": [(3.0, 3.0), (6.0, 3.0), (9.0, 8.0)],
    "Ar condicionado - Split": [(2.0, 9.5), (10.5, 9.5)],
    "Quadro - Distribuicao": [(0.2, 0.2), (5.5, 8.5)],
    "Ponto - TV": [(8.0, 1.5), (2.5, 5.0), (11.5, 6.0)],
}
ILUMINACAO = "PAVIMENTO TÉRREO - FIAÇÃO ILUMINAÇÃO"
TOMADA = "PAVIMENTO TÉRREO - FIAÇÃO TOMADA"


def _vistas(vistas, planta=None, assin=False):
    """`vistas` = [(nome da vista, dx, dy)]: a planta inteira em cada uma, com o
    nome de bloco que o Revit exporta (um por vista). `assin`: cada tipo com a
    assinatura da definição dele (é com ela que o prompt junta os nomes)."""
    out = []
    for vista, vx, vy in vistas:
        for i, (tipo, ps) in enumerate((planta or PLANTA).items()):
            pos = [(x + vx, y + vy) for x, y in ps]
            out.append(BlockCount(name="%s-%d-%s" % (tipo, 6674000 + i, vista),
                                  count=len(pos), layer="0", positions=pos,
                                  assinatura=("s%d" % i) if assin else ""))
    return out


DUAS_VISTAS = [(ILUMINACAO, 0.0, 0.0), (TOMADA, 34.75, 0.0)]


# ── a família ────────────────────────────────────────────────────────────────

def test_a_familia_tira_o_numero_e_a_vista_e_guarda_o_andar():
    a = familia_entre_vistas("Tomada - 2P+T 10A-6674085-" + ILUMINACAO)
    b = familia_entre_vistas("Tomada - 2P+T 10A-6674085-" + TOMADA)
    assert a == b and a.startswith("Tomada - 2P+T 10A @ ") and "terreo" in a, (a, b)


def test_andar_diferente_nunca_e_a_mesma_familia():
    t = familia_entre_vistas("Tomada - 2P+T 10A-6674085-PAVIMENTO TÉRREO - FIAÇÃO TOMADA")
    s = familia_entre_vistas("Tomada - 2P+T 10A-6674085-PAVIMENTO SUPERIOR - FIAÇÃO TOMADA")
    assert t != s, (t, s)


def test_o_numero_da_vista_separa_o_andar_que_a_regua_nao_le():
    for a, b in (("Level 1", "Level 2"), ("Piso 1 - Tomadas", "Piso 2 - Tomadas"),
                 ("Subsolo 1", "Subsolo 2")):
        fa = familia_entre_vistas("Tomada - 2P+T 10A-6674085-" + a)
        fb = familia_entre_vistas("Tomada - 2P+T 10A-6674085-" + b)
        assert fa != fb, (a, b, fa)


def test_vista_de_corte_fica_com_o_nome_dela():
    n = "Tomada - 2P+T 10A-6674085-CORTE AA"
    assert familia_entre_vistas(n) == familia_do_bloco(n) == n


def test_nome_que_nao_e_do_revit_fica_como_a_familia_de_sempre():
    for n in ("TOMADA", "PORTA_1", "Lavatório[16]_3", "TOMADA-2P", "P1 - 80x210"):
        assert familia_entre_vistas(n) == familia_do_bloco(n), n


# ── a detecção ───────────────────────────────────────────────────────────────

def test_controle_a_sombra_de_sempre_nao_ve_as_duas_vistas():
    # é o defeito: um nome por vista, nenhum nome com 2 posições casadas
    assert not copias_em_sombra(_vistas(DUAS_VISTAS), 1.0)


def test_com_a_familia_entre_vistas_a_sombra_acha_a_copia():
    c = copias_em_sombra(_vistas(DUAS_VISTAS), 1.0, familia=familia_entre_vistas)
    assert c and c["pecas"] == 16, c
    assert [v[:2] for v in c["vetores"]] == [[34.75, 0.0]], c
    assert len(c["familias"]) == 6, c


def test_sem_familia_a_sombra_devolve_o_mesmo_de_antes():
    # blocos comuns (sem nome do Revit): o parâmetro novo não mexe em nada
    comuns = [BlockCount(name=n.split(" - ")[0].upper(), count=2 * len(ps), layer="0",
                         positions=ps + [(x, y - 60) for x, y in ps])
              for n, ps in PLANTA.items()]
    c = copias_em_sombra(comuns, 1.0)
    assert c and c["pecas"] == 16 and "familias" not in c, c
    assert copias_com_as_vistas_do_revit(comuns, 1.0, True) == (c, {})
    assert copias_com_as_vistas_do_revit(comuns, 1.0, False) == (c, {})


def test_chave_em_0_nada_muda_e_o_registro_conta():
    cop, reg = copias_com_as_vistas_do_revit(_vistas(DUAS_VISTAS), 1.0, False)
    assert not cop, cop                                  # como é hoje: nenhuma cópia
    assert reg["liga"] is False and reg["pecas"] == 16 and reg["pecas_antes"] == 0, reg
    assert [v[:2] for v in reg["vetores"]] == [[34.75, 0.0]], reg
    assert all(len(v) == 4 for v in reg["vetores"]), reg  # sem a lista de nomes do vetor


def test_chave_em_1_as_copias_trazem_o_nome_real_das_duas_vistas():
    blocos = _vistas(DUAS_VISTAS)
    cop, reg = copias_com_as_vistas_do_revit(blocos, 1.0, True)
    assert reg["liga"] is True and cop["entre_vistas"] is True and cop["pecas"] == 16
    assert set(cop["blocos"]) == {b.name for b in blocos}, cop["blocos"]
    assert cop["blocos"]["Tomada - 2P+T 10A-6674000-" + ILUMINACAO] == 4
    assert ressalva_da_planta_repetida(cop)


def test_terreo_e_superior_nunca_casam_nem_com_a_chave():
    # a mesma planta nos dois andares, um nome por vista: é quantidade
    blocos = _vistas([("PAVIMENTO TÉRREO - FIAÇÃO TOMADA", 0.0, 0.0),
                      ("PAVIMENTO SUPERIOR - FIAÇÃO TOMADA", 34.75, 0.0)])
    assert copias_com_as_vistas_do_revit(blocos, 1.0, True) == ({}, {})


def test_planta_e_corte_nunca_casam_nem_com_a_chave():
    blocos = _vistas([("PAVIMENTO TÉRREO - FIAÇÃO TOMADA", 0.0, 0.0), ("CORTE AA", 34.75, 0.0)])
    assert copias_com_as_vistas_do_revit(blocos, 1.0, True) == ({}, {})


def test_vista_unica_nao_gera_registro():
    assert copias_com_as_vistas_do_revit(_vistas([(TOMADA, 0.0, 0.0)]), 1.0, True) == ({}, {})


def test_o_que_a_sombra_ja_achava_fica_quando_a_familia_nova_nao_acha_mais():
    # a base copiada com o MESMO nome (como a sombra já lê) + nomes do Revit numa
    # vista só: a família nova não acha mais nada → vale a detecção de sempre
    comuns = [BlockCount(name=n.split(" - ")[0].upper(), count=2 * len(ps), layer="0",
                         positions=ps + [(x, y - 60) for x, y in ps])
              for n, ps in PLANTA.items()]
    blocos = comuns + _vistas([(TOMADA, 200.0, 0.0)])
    antes = copias_em_sombra(blocos, 1.0)
    assert antes and antes["pecas"] == 16
    assert copias_com_as_vistas_do_revit(blocos, 1.0, True) == (antes, {})


# ── o que a chave ligada faz com a linha ─────────────────────────────────────

def _resumo(blocos):
    return {b.name: b.count for b in blocos}


def test_chave_em_1_a_contagem_somada_das_duas_vistas_perde_o_selo():
    blocos = _vistas(DUAS_VISTAS)
    cop, _ = copias_com_as_vistas_do_revit(blocos, 1.0, True)
    obs = "Contagem do bloco 'Tomada - 2P+T 10A': 8 un."
    conf, obs2, rebaixou = selo_apos_planta_repetida(
        "confirmado", obs, 8, "un", set(cop["blocos"]), _resumo(blocos))
    assert (conf, rebaixou) == ("estimado", True), obs2
    assert "Confirme a quantidade" in obs2


def test_chave_em_0_a_mesma_linha_fica_com_o_selo():
    blocos = _vistas(DUAS_VISTAS)
    cop, _ = copias_com_as_vistas_do_revit(blocos, 1.0, False)
    obs = "Contagem do bloco 'Tomada - 2P+T 10A': 8 un."
    conf, obs2, rebaixou = selo_apos_planta_repetida(
        "confirmado", obs, 8, "un", set((cop or {}).get("blocos") or {}), _resumo(blocos))
    assert (conf, obs2, rebaixou) == ("confirmado", obs, False)


def test_o_tipo_que_mora_numa_vista_so_fica_com_o_selo():
    # o chuveiro só existe na vista de tomada: não é cópia
    blocos = _vistas(DUAS_VISTAS) + [BlockCount(
        name="Chuveiro - Eletrico-6674900-" + TOMADA, count=3, layer="0",
        positions=[(36.0, 1.0), (40.0, 4.0), (44.0, 8.0)])]
    cop, _ = copias_com_as_vistas_do_revit(blocos, 1.0, True)
    assert "Chuveiro - Eletrico-6674900-" + TOMADA not in cop["blocos"], cop["blocos"]
    obs = "Contagem do bloco 'Chuveiro - Eletrico': 3 un."
    conf, _o, rebaixou = selo_apos_planta_repetida(
        "confirmado", obs, 3, "un", set(cop["blocos"]), _resumo(blocos))
    assert (conf, rebaixou) == ("confirmado", False)


# ── a linha como a IA escreve: a raiz e o número do GRUPO do prompt ──────────
# 🩸 medido nas linhas da planilha do caso: a IA nunca cita o nome real do
# bloco do Revit. Ela cita "raiz (tipo 1)" com o número do grupo que a
# CONTAGEM DE BLOCOS mostra, ou a raiz com o total.

# a raiz "Tomada" com DOIS tipos (duas definições): 10A, 4 por vista; 20A, 2
PLANTA_2_TIPOS = dict(PLANTA)
PLANTA_2_TIPOS["Tomada - 2P+T 20A"] = [(1.5, 8.0), (6.5, 6.5)]


def _caso_com_grupos():
    blocos = _vistas(DUAS_VISTAS, PLANTA_2_TIPOS, assin=True)
    # um 3º tipo da mesma raiz que só existe na vista de tomada: não é cópia
    blocos.append(BlockCount(name="Tomada - Piso-6674900-" + TOMADA, count=3, layer="0",
                             positions=[(36.0, 1.0), (40.0, 4.0), (44.0, 8.0)],
                             assinatura="s9"))
    cop, _ = copias_com_as_vistas_do_revit(blocos, 1.0, True)
    return blocos, cop


def test_as_contagens_sao_as_do_grupo_em_copia_e_o_total_da_raiz():
    _b, cop = _caso_com_grupos()
    # 10A: 4 + 4 = 8 · 20A: 2 + 2 = 4 · total da raiz: 8 + 4 + 3 = 15
    # (o 3 do tipo que mora numa vista só NÃO entra)
    assert cop["contagens"]["Tomada"] == [4, 8, 15], cop["contagens"]


def test_a_linha_do_grupo_perde_o_selo_so_com_as_contagens():
    blocos, cop = _caso_com_grupos()
    tc, resumo = set(cop["blocos"]), _resumo(blocos)
    obs = "Fonte: 8 INSERTs do bloco 'Tomada (tipo 1)'. Bloco agrupa 2 variantes de nome."
    # controle: sem as contagens a linha ficava com o selo (o furo)
    assert selo_apos_planta_repetida("confirmado", obs, 8, "un", tc, resumo)[2] is False
    conf, _o, rebaixou = selo_apos_planta_repetida(
        "confirmado", obs, 8, "un", tc, resumo, contagens=cop["contagens"])
    assert (conf, rebaixou) == ("estimado", True)


def test_o_total_da_raiz_perde_o_selo():
    blocos, cop = _caso_com_grupos()
    obs = "Fonte: soma dos blocos 'Tomada' tipos 1 a 3: 8+4+3 = 15 un."
    assert selo_apos_planta_repetida("confirmado", obs, 15, "un", set(cop["blocos"]),
                                     _resumo(blocos), contagens=cop["contagens"])[2] is True


def test_o_grupo_que_mora_numa_vista_so_fica_com_o_selo():
    blocos, cop = _caso_com_grupos()
    obs = "Fonte: 3 INSERTs do bloco 'Tomada (tipo 3)'."
    assert selo_apos_planta_repetida("confirmado", obs, 3, "un", set(cop["blocos"]),
                                     _resumo(blocos), contagens=cop["contagens"]) == (
        "confirmado", obs, False)


def test_numero_que_nao_e_de_grupo_nenhum_fica_com_o_selo():
    blocos, cop = _caso_com_grupos()
    obs = "Fonte: 5 INSERTs do bloco 'Tomada (tipo 1)'."
    assert selo_apos_planta_repetida("confirmado", obs, 5, "un", set(cop["blocos"]),
                                     _resumo(blocos), contagens=cop["contagens"])[2] is False


def test_as_contagens_nao_valem_pra_bloco_citado_de_passagem():
    # o número é do quadro; a tomada é citada depois, como comparação
    blocos, cop = _caso_com_grupos()
    obs = "Fonte: 8 INSERTs do bloco 'Quadro'. Confere com o bloco 'Tomada' da planta."
    conf, _o, rebaixou = selo_apos_planta_repetida(
        "confirmado", obs, 8, "un", set(cop["blocos"]), _resumo(blocos),
        contagens={"Tomada": [8]})
    assert (conf, rebaixou) == ("confirmado", False)


def test_chave_em_0_nao_ha_contagens():
    cop, _ = copias_com_as_vistas_do_revit(_vistas(DUAS_VISTAS, PLANTA_2_TIPOS, assin=True), 1.0, False)
    assert not cop


def test_o_motor_entrega_as_contagens_ao_selo():
    src = _fonte("main.py")
    assert src.count('_contagens_copia = dict(_cop_md.get("contagens") or {})') == 1
    assert src.count("_blocos_n, contagens=_contagens_copia)") == 1


# ── as amarras ───────────────────────────────────────────────────────────────

def _fonte(nome):
    with open(os.path.join(os.path.dirname(_AQUI), nome), encoding="utf-8") as f:
        return f.read()


def test_o_registro_nao_vai_cru_pro_prompt():
    # 🪤 chave nova no metadata sai crua no prompt se não estiver nesta lista
    src = _fonte("dwg_extractor.py")
    ini = src.index("_METADADOS_FORA_DO_PROMPT = frozenset({")
    assert '"copias_entre_vistas"' in src[ini:src.index("})", ini)]


def test_a_chave_nasce_desligada_e_e_avaliavel():
    src = _fonte("dwg_extractor.py")
    assert 'os.environ.get("COPIA_ENTRE_VISTAS_DO_REVIT", "0") == "1"' in src
    import main
    assert "COPIA_ENTRE_VISTAS_DO_REVIT" in main._CHAVES_AVALIAVEIS
    assert "motor:copia-entre-vistas" in main._STAGES_DIAGNOSTICO


def test_o_log_tem_o_try_dele():
    # 🪤 06/12: log novo dentro do try de outro log come a linha do vizinho
    src = _fonte("main.py")
    i = src.index('"motor:copia-entre-vistas",\n', src.index("_ev = dict((extraction.metadata"))
    antes = src[:i]
    assert antes.rindex("try:") > antes.rindex("[leitura-por-folha] log falhou"), "fora do try próprio"


def test_a_extracao_usa_a_funcao_que_decide():
    src = _fonte("dwg_extractor.py")
    assert src.count("_cop, _ev = copias_com_as_vistas_do_revit(") == 1
    assert '_tc = dict(_cop.get("blocos") or _cop.get("nomes") or {})' in src
    assert callable(dx.copias_com_as_vistas_do_revit)
