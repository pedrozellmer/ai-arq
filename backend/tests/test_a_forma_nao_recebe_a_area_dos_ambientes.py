# -*- coding: utf-8 -*-
"""A linha de FÔRMA não recebe a área das regiões fechadas da prancha — e o chat
não manda informar a "Área total" pra mudar uma linha que já tem número.

🩸 24/12/2026 (job f91197e7 — planta de fôrma em PDF, enviada como estrutura).
A única linha com número foi a de fôrma de laje: o passo 7 de
`_apply_area_honesty` deu a ela a soma das regiões fechadas da prancha, porque
"laje" é palavra de superfície horizontal. A observação saiu "Área dos ambientes
MEDIDOS nesta prancha" numa prancha sem ambiente. O cliente escreveu no chat que
achou pouco, e o chat respondeu DUAS vezes "informe a Área total na revisão e a
planilha atualiza na hora" — o que não muda linha que já tem número.

📏 90 dias: 10 linhas de fôrma com essa frase em 8 projetos de cliente.

🛑 As duas mudanças NASCEM DESLIGADAS:
  · FORMA_NAO_RECEBE_AREA_DE_AMBIENTE=1 — a linha de fôrma fica em branco;
    com 0 só registra quem recebeu (`motor:forma-nao-e-ambiente`);
  · CHAT_AREA_TOTAL_SO_EM_BRANCO=1 — acrescenta um trecho às instruções do chat.
    É texto que orienta a IA: estes testes provam que o trecho entra e sai,
    NÃO o que a IA faz com ele.
"""
import os
import sys

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import agent  # noqa: E402
import engine_rules as er  # noqa: E402
import main  # noqa: E402
from test_medicao_da_propria_prancha import _Item, _prancha  # noqa: E402
from test_o_chat_acha_o_item_pelas_palavras import _rodar_ask  # noqa: E402

CHAVE = "FORMA_NAO_RECEBE_AREA_DE_AMBIENTE"
CHAVE_DO_CHAT = "CHAT_AREA_TOTAL_SO_EM_BRANCO"
ARQ = "EST_forma_pavimento_tipo.pdf"
PP = {"est_p0": _prancha(ARQ, 80.5)}
FORMA = "Fôrma (madeira/compensado) — Laje — Pavimento Tipo"
FRASE = "Área dos ambientes MEDIDOS nesta prancha"


def _fonte(nome):
    with open(os.path.join(os.path.dirname(_AQUI), nome), encoding="utf-8") as f:
        return f.read()


# ───────────────────── quem é linha de fôrma ─────────────────────

@pytest.mark.parametrize("desc", [
    FORMA,
    "Fôrma – Laje/Vigas – Cobertura",
    "Fôrma — laje (área)",
    "Fôrma (compensado/madeira) — lajes, vigas e pilares",
    "Fôrma de borda/lateral – Lajes pré-moldadas",
    "Laje maciça e=14cm - Pavimento Térreo - FÔRMA (fundo)",
    "Fôrmas de laje",
    "Forma de madeira compensada resinada para lajes — fornecimento e montagem",
    "FORMAS para laje do térreo",
    "Montagem de forma para laje",
    "Laje nervurada com forma plastificada",
    "Desforma de laje",
    # sem acento e sem o material logo depois: vale porque ABRE a descrição
    "Forma — Laje — Pavimento Tipo",
    "Formas (chapa compensada) - lajes do térreo",
])
def test_linha_de_forma(desc):
    assert er.linha_de_forma(desc)


@pytest.mark.parametrize("desc", [
    "Piso cerâmico",
    "Regularização de laje",
    "Contrapiso armado",
    "Laje de cobertura — teto do reservatório",
    "Pintura acrílica em laje",
    # "forma", sem acento, em outro sentido
    "Piso de madeira assentado em forma de espinha de peixe",
    "Laje impermeabilizada de forma contínua",
    "Forro em forma de L",
    "Piso formado por placas de 60x60",
    # a palavra tem de estar inteira
    "Piso da plataforma elevatória",
    "Laje conforme projeto estrutural",
    "Forro uniforme em gesso",
    "", None,
])
def test_CONTROLE_o_que_nao_e_linha_de_forma(desc):
    assert not er.linha_de_forma(desc)


# ───────────────────── a chave, no passo 7 de verdade ─────────────────────

def _roda(monkeypatch, ligada, itens):
    if ligada:
        monkeypatch.setenv(CHAVE, "1")
    else:
        monkeypatch.delenv(CHAVE, raising=False)
    main._apply_area_honesty(itens, pdfvec_por_prancha=PP)
    return main._apply_area_honesty.ultimo_forma_nao_e_ambiente


def test_NASCE_DESLIGADA_a_forma_recebe_como_hoje_e_isso_fica_registrado(monkeypatch):
    it = _Item(FORMA, "m²", 0, ref_sheet=ARQ)
    vistos, liga = _roda(monkeypatch, False, [it])
    assert it.quantity == 80.5 and FRASE in it.observations, "desligada = produção de hoje"
    assert liga is False
    assert vistos == [(80.5, FORMA[:60])]


def test_chave_em_zero_e_o_mesmo_que_sem_chave(monkeypatch):
    monkeypatch.setenv(CHAVE, "0")
    it = _Item(FORMA, "m²", 0, ref_sheet=ARQ)
    main._apply_area_honesty([it], pdfvec_por_prancha=PP)
    assert it.quantity == 80.5
    assert main._apply_area_honesty.ultimo_forma_nao_e_ambiente[1] is False


def test_LIGADA_a_forma_fica_em_branco(monkeypatch):
    it = _Item(FORMA, "m²", 0, ref_sheet=ARQ, obs="Quantity=0 até levantamento.")
    vistos, liga = _roda(monkeypatch, True, [it])
    assert it.quantity == 0
    assert FRASE not in (it.observations or "")
    assert liga is True
    assert vistos == [(80.5, FORMA[:60])]
    assert main._apply_area_honesty.ultimo_criados_prancha == 0


@pytest.mark.parametrize("desc", [
    "Fôrma (compensado/madeira) — lajes, vigas e pilares",
    "Forma de madeira compensada resinada para lajes",
    "Laje maciça e=14cm - Pavimento Térreo - FÔRMA (fundo)",
])
def test_LIGADA_vale_pra_toda_grafia_de_forma(monkeypatch, desc):
    it = _Item(desc, "m²", 0, ref_sheet=ARQ)
    _roda(monkeypatch, True, [it])
    assert it.quantity == 0


@pytest.mark.parametrize("desc", [
    "Piso cerâmico", "Regularização de laje", "Laje impermeabilizada de forma contínua",
])
def test_CONTROLE_ligada_quem_nao_e_forma_continua_recebendo(monkeypatch, desc):
    it = _Item(desc, "m²", 0, ref_sheet=ARQ)
    vistos, _ = _roda(monkeypatch, True, [it])
    assert it.quantity == 80.5 and FRASE in it.observations
    assert vistos == []


@pytest.mark.parametrize("ligada", [False, True])
def test_a_forma_continua_ocupando_a_vaga_da_familia(monkeypatch, ligada):
    """A chave tira o número da linha de fôrma e SÓ isso: a outra linha da mesma
    família, que hoje fica em branco por ambiguidade, não ganha número por causa
    dela (o passo 7 erra pra menos)."""
    forma = _Item(FORMA, "m²", 0, ref_sheet=ARQ)
    piso = _Item("Regularização de laje", "m²", 0, ref_sheet=ARQ)
    vistos, _ = _roda(monkeypatch, ligada, [forma, piso])
    assert forma.quantity == 0 and piso.quantity == 0
    assert vistos == [], "nenhuma das duas era a única candidata: nada a registrar"


def test_LIGADA_nao_encosta_em_forma_que_ja_tem_numero(monkeypatch):
    it = _Item(FORMA, "m²", 123.4, ref_sheet=ARQ, obs="Área do quadro de fôrmas: 123,40 m².",
               origem="dxf_geom", conf="confirmado")
    vistos, _ = _roda(monkeypatch, True, [it])
    assert it.quantity == 123.4
    assert vistos == []


def test_DESLIGADA_forma_que_perdeu_o_numero_pra_vaga_ocupada_nao_entra_na_lista(monkeypatch):
    """O passo 7 preenche e a trava da vaga DESFAZ quando outro acabamento da
    prancha já tem número medido: a linha terminou em branco, não "recebeu"."""
    forma = _Item(FORMA, "m²", 0, ref_sheet=ARQ)
    piso = _Item("Piso cerâmico 60x60", "m²", 50.0, ref_sheet=ARQ,
                 obs="A-FLOR = 50,00 m²", origem="dxf_geom")
    vistos, _ = _roda(monkeypatch, False, [forma, piso])
    assert forma.quantity == 0 and piso.quantity == 50.0
    assert vistos == [], "com a chave em 0 a lista é de quem FICOU com o número"


def test_LIGADA_forma_de_outra_prancha_nao_entra_na_lista(monkeypatch):
    it = _Item(FORMA, "m²", 0, ref_sheet="outra_prancha_sem_medicao.pdf")
    vistos, _ = _roda(monkeypatch, True, [it])
    assert it.quantity == 0 and vistos == []


def test_sem_prancha_medida_a_lista_sai_vazia(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    it = _Item(FORMA, "m²", 0, ref_sheet=ARQ)
    main._apply_area_honesty([it])
    assert main._apply_area_honesty.ultimo_forma_nao_e_ambiente == ([], False)


# ───────────────────── registro e log ─────────────────────

def test_a_chave_e_avaliavel_e_o_log_e_de_diagnostico():
    assert CHAVE in main._CHAVES_AVALIAVEIS
    assert "motor:forma-nao-e-ambiente" in main._STAGES_DIAGNOSTICO


def test_a_chave_nasce_em_zero_no_fonte():
    src = _fonte("main.py")
    assert 'environ.get("%s", "0") == "1"' % CHAVE in src
    assert '_chave_do_job(job_id, "%s") == "1"' % CHAVE in src


def test_o_log_diz_se_a_chave_estava_ligada():
    src = _fonte("main.py")
    i = src.index('_log_error("motor:forma-nao-e-ambiente"')
    trecho = src[i:i + 400]
    assert "liga={int(_forma_lig)}" in trecho and "linhas={len(_formas)}" in trecho
    assert 'severity="info"' in trecho


# ───────────────────── o chat e o campo "Área total" ─────────────────────

def test_NASCE_DESLIGADO_o_chat_de_hoje_nao_muda(monkeypatch):
    monkeypatch.delenv(CHAVE_DO_CHAT, raising=False)
    assert agent.regra_da_area_total() == ""
    system, _ = _rodar_ask(monkeypatch, {"pdf": 1, "dxf": 0, "dwg": 0})
    assert "SÓ PREENCHE LINHA EM BRANCO" not in system


@pytest.mark.parametrize("valor", ["0", "", "true", "sim", "2"])
def test_CONTROLE_so_o_valor_1_liga(monkeypatch, valor):
    monkeypatch.setenv(CHAVE_DO_CHAT, valor)
    assert agent.regra_da_area_total() == ""


def test_LIGADO_o_trecho_entra_nas_instrucoes_do_chat(monkeypatch):
    monkeypatch.setenv(CHAVE_DO_CHAT, "1")
    system, _ = _rodar_ask(monkeypatch, {"pdf": 1, "dxf": 0, "dwg": 0})
    assert system.endswith(agent.REGRA_DA_AREA_TOTAL)
    assert system.count("SÓ PREENCHE LINHA EM BRANCO") == 1


def test_o_trecho_diz_primeiro_o_que_fazer():
    """Texto pra IA diz o que FAZER antes das ressalvas (11/10: a seção que só
    dizia o que o total NÃO era virou uma linha de 491 m²)."""
    t = agent.REGRA_DA_AREA_TOTAL
    assert t.index("leia nas ferramentas a QUANTIDADE") < t.index("NÃO ofereça o campo")
    assert "corrige a quantidade DAQUELA linha" in t
    assert "Não prometa que o reenvio preenche a linha" in t
    assert "{" not in t and "}" not in t, "o SYSTEM_PROMPT passa por .format()"


def test_o_que_o_trecho_manda_fazer_existe_na_tela_de_revisao():
    """O chat não pode citar controle que a tela não tem."""
    tela = _fonte(os.path.join("..", "revisao.html"))
    assert 'id="edit-qty"' in tela, "a edição da quantidade do item sumiu da revisão"
    assert ">Editar</span>" in tela and "clique direto no número" in tela
    assert 'a ação "Editar" do item, ou clicando no número' in agent.REGRA_DA_AREA_TOTAL


def test_a_rota_de_informar_a_area_continua_so_preenchendo(monkeypatch):
    """A premissa do trecho: informar a área depois NÃO muda linha com número.
    Se um dia mudar, o trecho do chat passa a mentir — este teste avisa."""
    monkeypatch.delenv(CHAVE, raising=False)
    com_numero = _Item("Piso cerâmico — sala", "m²", 12.0, obs="estimativa da leitura")
    em_branco = _Item("Contrapiso", "m²", 0)
    main._apply_area_honesty([com_numero, em_branco], 200.0, "informado",
                             apenas_preencher=True)
    assert com_numero.quantity == 12.0
    assert em_branco.quantity == 200.0
    src = _fonte("main.py")
    i = src.index("def inform_project_area(")
    rota = src[i:src.index("\n@app.", i)]
    assert rota.count("_apply_area_honesty(") == 1
    assert "apenas_preencher=True" in rota, (
        "a rota de informar a área passou a mexer em linha com número: "
        "o trecho do chat (REGRA_DA_AREA_TOTAL) precisa ser revisto")
