"""O "total" que não é das irmãs não leva o aviso "NÃO SOME COM AS DE BAIXO".

📏 01/01/2027, 90 dias de cliente: 182 linhas com o aviso da regra dos 100%
(`linhas_pai_e_filho`: palavra "total" + irmãs da mesma unidade e disciplina
dentro de 35%). As de aço estão certas; nas outras, perto de metade é falsa —
o "total" fala de outra grandeza ("área total" numa linha de contagem) ou é a
medida do próprio item ao lado de OUTRO serviço, e a soma fecha por acaso.

A regra nova só aponta quem sai (`engine_rules.totais_que_nao_sao_das_irmas`);
quem tira é a chave AVISO_DE_TOTAL_SO_DAS_IRMAS, que nasce em 0: em 0 o aviso
entra como sempre e o log `motor:total-que-nao-e-das-irmas` só conta.

🪤 Nomes e números FICTÍCIOS (repositório público).
"""
import os
import sys
import textwrap
from types import SimpleNamespace

import pytest

_AQUI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(_AQUI))
sys.path.insert(0, _AQUI)

import engine_rules as er  # noqa: E402
import main  # noqa: E402
from models import Confidence  # noqa: E402

CHAVE = "AVISO_DE_TOTAL_SO_DAS_IRMAS"
_STAGE = "motor:total-que-nao-e-das-irmas"
OUTRA, SEM_NOME = "outra_grandeza", "sem_mesmo_nome"


def _it(descricao, q, unit="un", disc="Arquitetura", ref="P1", selo=Confidence.ESTIMADO, obs=""):
    return SimpleNamespace(description=descricao, unit=unit, quantity=q, observations=obs,
                           confidence=selo, origem="dxf_geom", discipline=disc, ref_sheet=ref)


def _fora(itens):
    return er.totais_que_nao_sao_das_irmas(er.linhas_pai_e_filho(itens), itens)


def _um(total, unit, *partes):
    """A linha-total e as irmãs; confere que a regra dos 100% acha a linha 0."""
    itens = [_it(total[0], total[1], unit)] + [_it(d, q, unit) for d, q in partes]
    achados = er.linhas_pai_e_filho(itens)
    assert [a["indice"] for a in achados] == [0], "CONTROLE: a regra dos 100% tem de achar"
    return er.totais_que_nao_sao_das_irmas(achados, itens)


# ── 1. o "total" de outra grandeza ───────────────────────────────────────────

@pytest.mark.parametrize("descricao, unit", [
    ("Porta PX — giro — 0,80 × 2,10 m (L × A) — área total 5,04 m²", "un"),
    ("Porta PX — giro, área 5,04 m² total — material a definir", "un"),
    ("Reservatório superior — capacidade 2x1000L (total 2.000L) — conforme projeto", "un"),
    ("Caixa d'água — 3 unidades — volume total 1.500 litros", "un"),
    ("Bancada de apoio — dimensões: comprimento total 2,40m, largura 0,55 m", "un"),
    ("Nicho em parede — 0,90 m + 0,70 m = total ~1,60 m de altura", "un"),
    ("Esquadria de correr — duas folhas, largura total ~3,20m", "un"),
    ("Luminária linear — comprimento linear total 12 m", "un"),
    ("Reboco interno — paredes (espessura total ~3 cm)", "m²"),
    ("Paredes — alvenaria — comprimento total pelo eixo 120 m × pé-direito", "m²"),
    ("Forro de gesso — altura total 2,70 m", "m²"),
    ("Rodapé — área total 12 m² de piso atendido", "ml"),
    ("Bancada — largura total 0,60 m", "ml"),
    ("Reservatório enterrado — área total 20 m² de base", "m³"),
    ("Sapatas — peso total 300 kg de aço", "m³"),
    # só a palavra, sem número ao lado
    ("Porta PX — area total a confirmar", "un"),
    ("Reservatório — capacidade total a confirmar", "un"),
    ("Prateleira — altura total a confirmar", "un"),
    ("Forro — perímetro total a confirmar", "m²"),
    ("Piso — extensão total a confirmar", "m²"),
    ("Forro — altura total a confirmar", "m²"),
    ("Reboco — espessura total a confirmar", "m²"),
    ("Vala — profundidade total a confirmar", "ml"),
])
def test_o_total_de_outra_grandeza_sai(descricao, unit):
    assert _um((descricao, 10), unit, ("Outro item A", 6), ("Outro item B", 5)) == {0: OUTRA}


@pytest.mark.parametrize("descricao, unit", [
    ("Piso — área total do pavimento", "m²"),
    ("Piso — total 10 m² medidos na planta", "m²"),
    ("Parede — comprimento total pelo eixo", "ml"),
    ("Cobertura — perímetro total das águas", "ml"),
    ("Rodapé — extensão total 10 m", "m"),
    ("Escavação — volume total", "m³"),
    ("Reservatório — capacidade total 10 m³", "m³"),
    ("Vaga de estacionamento — total de vagas comuns", "un"),
    ("Luminária — bloco LX — total 10 un", "un"),
    ("Faixa antiderrapante — total de 10 inserções", "un"),
    ("Placa — total 10 x 2 peças", "un"),
])
def test_CONTROLE_o_total_da_propria_grandeza_nao_sai_por_ela(descricao, unit):
    # as irmãs começam pela mesma palavra: a 2ª pergunta também deixa ficar
    nome = descricao.split(" ")[0]
    assert _um((descricao, 10), unit, (nome + " — tipo A", 6), (nome + " — tipo B", 5)) == {}


def test_com_dois_totais_basta_um_ser_da_propria_grandeza():
    d = "Piso — largura total 2 m — área total do pavimento"
    assert _um((d, 10), "m²", ("Piso — sala", 6), ("Piso — quarto", 5)) == {}
    d = "Porta — área total 5 m² — largura total 0,80 m"
    assert _um((d, 10), "un", ("Porta — tipo A", 6), ("Porta — tipo B", 5)) == {0: OUTRA}


@pytest.mark.parametrize("texto, grandeza, sobra", [
    ("total 12 m² de piso", "comprimento", False),
    ("total 12 m² de piso", "area", True),
    ("total 12 m de rodapé", "area", False),
    ("total 12 m de rodapé", "comprimento", True),
    ("total 12 ml", "comprimento", True),
    ("total 12 cm", "", False),
    ("total: 12 kg", "volume", False),
    ("total = 2.000 litros", "", False),
    ("total de 12 m³", "area", False),
    ("total de 12 m³", "volume", True),
    ("total (12 m2)", "comprimento", False),
    ("total 12 lâmpadas", "", True),            # "l" de litro não casa com palavra
    ("total 12 metros", "", True),              # nem "m" com "metros"
    ("total 12 m2a", "comprimento", True),
    ("total 12 m2 de piso", "area", True),      # o "m" de metro não casa com "m2"
    ("total 12 m3", "volume", True),
    ("contrapeso total", "", True),             # "peso" dentro de outra palavra
    ("área útil total", "comprimento", False),
    ("comprimento linear total", "area", False),
    ("áreas totais", "", True),                 # só a palavra inteira
    ("subtotal de área", "", True),
])
def test_o_recorte_do_total_de_outra_grandeza(texto, grandeza, sobra):
    resto = er._re_total_de_outra_grandeza(grandeza).sub(" ", texto)
    assert bool(er._RE_LINHA_TOTAL.search(resto)) is sobra


@pytest.mark.parametrize("unit, grandeza", [
    ("m²", "area"), ("M2", "area"), (" ml ", "comprimento"), ("m", "comprimento"),
    ("m³", "volume"), ("m3", "volume"), ("un", ""), ("pç", ""), ("", ""), (None, "")])
def test_a_grandeza_vem_da_unidade_da_linha(unit, grandeza):
    proprio = {"area": "área total", "comprimento": "comprimento total",
               "volume": "volume total", "": "total de peças"}[grandeza]
    assert er._RE_LINHA_TOTAL.search(er._sem_o_total_de_outra_grandeza(proprio, unit))
    alheio = "peso total" if grandeza else "área total"
    assert not er._RE_LINHA_TOTAL.search(er._sem_o_total_de_outra_grandeza(alheio, unit))


def test_o_total_de_outra_grandeza_sai_mesmo_quando_os_numeros_nao_fecham():
    itens = [_it("Janela JX — fixa — área total 30 m²", 80), _it("Janela JX — fixa", 1)]
    achados = er.linhas_pai_e_filho(itens)
    assert [a["fecha"] for a in achados] == [False]
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {0: OUTRA}


# ── 2. sem irmã que comece pela mesma palavra ────────────────────────────────

@pytest.mark.parametrize("total, unit, partes", [
    (("Viga de concreto — comprimento total do layer", 500), "ml",
     [("Alvenaria de bloco — parede A", 300), ("Alvenaria de bloco — parede B", 230)]),
    (("Revestimento de fachada — área total de parede", 200), "m²",
     [("Pintura de fachada — paredes externas", 200)]),
    (("Forro — tipo a definir — área total do pavimento", 150), "m²",
     [("Pintura de forro — tinta acrílica", 150)]),
    (("Cobertura — estrutura — perímetro total das águas", 120), "ml",
     [("Calha de cobertura", 120), ("Rampa de acesso", 30)]),
    (("Vaga de garagem — bloco VG — total de vagas", 50), "un",
     [("Pilar de concreto — seção A", 20), ("Pilar de concreto — seção B", 26)]),
    (("Condutor — total medido no layer", 90), "ml",
     [("Eletroduto rígido", 60), ("Eletrocalha", 35)]),
    (("Terreno — área total do lote", 800), "m²", [("Terraplenagem do terreno", 800)]),
])
def test_o_total_sem_irma_de_mesmo_nome_sai(total, unit, partes):
    assert _um(total, unit, *partes) == {0: SEM_NOME}


@pytest.mark.parametrize("total, unit, partes", [
    (("Piso — revestimento a confirmar — área total da planta", 400), "m²",
     [("Piso da sala — porcelanato", 200), ("Piso do hall — granito", 150)]),
    (("Parede/fechamento vertical — comprimento total de paredes", 500), "ml",
     [("Execução de paredes em alvenaria", 380), ("Divisória leve", 100)]),
    (("Alvenaria de vedação em bloco — comprimento linear total", 600), "ml",
     [("Alvenaria — parede alta", 280), ("Mureta baixa", 240)]),
    (("Bancadas e gabinetes — comprimento total das peças", 70), "ml",
     [("Bancada de marcenaria", 65), ("Peças de gabinete", 12)]),
    (("Forro — área total do pavimento", 100), "m²", [("FORRO — gesso liso", 104)]),
    (("Piso — área total", 100), "m²", [("Contrapiso", 50), ("Piso da sala", 48)]),
    (("Fornecimento e instalação de piso — área total", 100), "m²",
     [("Piso vinílico", 60), ("Assentamento de pisos cerâmicos", 45)]),
])
def test_CONTROLE_com_irma_que_comeca_pela_mesma_palavra_o_aviso_fica(total, unit, partes):
    assert _um(total, unit, *partes) == {}


def test_a_palavra_tem_de_estar_entre_as_PARTES_do_achado_nao_na_lista():
    # a irmã de mesmo nome está em outra prancha; as partes do achado são as da prancha
    itens = [_it("Piso — área total", 100, "m²", ref="P1"),
             _it("Contrapiso", 100, "m²", ref="P1"),
             _it("Piso da sala", 100, "m²", ref="P2")]
    achados = er.linhas_pai_e_filho(itens)
    assert [a["indices_partes"] for a in achados] == [[1]]
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {0: SEM_NOME}


@pytest.mark.parametrize("descricao, palavra", [
    ("Execução de paredes em alvenaria", "parede"),
    ("Fornecimento e instalação de luminárias", "luminária"),
    ("Parede/fechamento vertical", "parede"),
    ("1º pavimento — piso", "pavimento"),
    ("PISO — área", "piso"),
    ("Gás — rede", "gás"),                      # 3 letras: o "s" não é plural
    ("Vigas de concreto", "viga"),
    ("Pias de granito", "pia"),
    ("Assentamento em piso cerâmico", "piso"),
    ("Fornecimento para o piso", "piso"),
    ("Aplicação com a tinta", "tinta"),
    ("Montagem das portas", "porta"),
    ("Execução do forro", "forro"),
    ("Instalação da bancada e dos armários", "bancada"),
    ("Aço CA-50", "aço"),
    ("Montagem e assentamento de", ""),
    ("— 12,5 —", ""), ("", ""), (None, ""),
])
def test_a_primeira_palavra_do_nome(descricao, palavra):
    assert er._primeira_palavra_do_nome(descricao) == palavra


def test_a_palavra_do_item_e_a_do_comeco_da_descricao_nao_a_do_fim():
    # "rodapé" aparece nas duas, mas o item é uma soleira
    itens = [_it("Soleira — comprimento total, junto ao rodapé", 100, "ml"), _it("Rodapé", 95, "ml")]
    achados = er.linhas_pai_e_filho(itens)
    assert len(achados) == 1
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {0: SEM_NOME}
    itens[1].description = "Piso e soleira"                 # nem a da parte
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {0: SEM_NOME}
    itens[1].description = "Soleiras de granito"
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {}


# ── 3. quem fica como está ───────────────────────────────────────────────────

@pytest.mark.parametrize("total, unit", [
    (("Armadura — total", 300), "kg"),
    (("Armadura — área total de aço 3 cm²", 300), "kg"),
    (("Eletroduto — total geral do pavimento", 300), "ml"),
    (("Interruptor — total declarado na legenda", 300), "un"),
    (("Interruptor — totais declarados — área total 2 m²", 300), "un"),
    (("Sapatas — subtotal", 300), "m³"),
    (("Sapatas — sub-total — peso total 30 kg", 300), "m³"),
    (("Blocos — soma de todos os tipos", 300), "un"),
    (("Blocos — soma das fiadas", 300), "un"),
    (("Piso — somatório das salas", 300), "m²"),
    (("Piso — área total de todos os apartamentos", 300), "m²"),
    (("Piso — área total de todas as salas", 300), "m²"),
    (("Área total do pavimento — conforme memorial", 300), "m²"),
    (("Comprimento total de rodapé", 300), "ml"),
])
def test_aco_total_declarado_e_total_no_nome_ficam(total, unit):
    assert _um(total, unit, ("Coisa diferente A", 180), ("Coisa diferente B", 110)) == {}


def test_o_total_no_nome_de_outra_grandeza_sai():
    assert _um(("Área total 5 m² — porta PX", 10), "un", ("Janela", 9)) == {0: OUTRA}


def test_o_achado_que_nao_fecha_fica_mesmo_sem_a_pergunta_do_nome():
    # a regra dos 100% já exigiu o mesmo nome antes do travessão e a mesma prancha
    itens = [_it("Piso — área total do pavimento", 500, "m²"), _it("Piso — sala", 60, "m²")]
    achados = er.linhas_pai_e_filho(itens)
    assert [a["fecha"] for a in achados] == [False]
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {}
    # nem quando a parte tem outro nome: a 2ª pergunta é só do que fecha
    itens[1].description = "Contrapiso — sala"
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {}
    # CONTROLE: o mesmo achado, se fechasse, sairia; sem o campo, vale como o que fecha
    achados[0]["fecha"] = True
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {0: SEM_NOME}
    del achados[0]["fecha"]
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {0: SEM_NOME}
    achados[0]["fecha"] = None
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {0: SEM_NOME}


# ── 4. a forma do retorno ────────────────────────────────────────────────────

def _lista_mista():
    return [_it("Armadura — total", 300, "kg", disc="Estrutura"),
            _it("Barra ø10", 310, "kg", disc="Estrutura"),
            _it("Viga — comprimento total do layer", 500, "ml"),
            _it("Alvenaria de bloco", 520, "ml"),
            _it("Porta PX — área total 5 m²", 4),
            _it("Janela JY", 5),
            _it("Piso — área total", 100, "m²"),
            _it("Piso da sala", 95, "m²")]


def test_devolve_a_POSICAO_no_achado_e_o_motivo_de_cada_um():
    itens = _lista_mista()
    achados = er.linhas_pai_e_filho(itens)
    assert [a["indice"] for a in achados] == [0, 2, 4, 6]
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {1: SEM_NOME, 2: OUTRA}


def test_aceita_item_em_dicionario_e_nao_mexe_em_nada():
    itens = [dict(vars(i)) for i in _lista_mista()]
    antes = [dict(i) for i in itens]
    achados = er.linhas_pai_e_filho(itens)
    copia = [dict(a) for a in achados]
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {1: SEM_NOME, 2: OUTRA}
    assert itens == antes and achados == copia


@pytest.mark.parametrize("achados", [
    None, [], ["x"], [None], [{"indice": "a", "indices_partes": [1]}],
    [{"indice": 99, "indices_partes": [1]}], [{"indice": 2, "indices_partes": [99]}],
    [{"indice": 2}], [{"indices_partes": [3]}], [{"indice": 2, "indices_partes": None}],
])
def test_achado_estranho_nao_derruba(achados):
    assert er.totais_que_nao_sao_das_irmas(achados, _lista_mista()) == {}


def test_o_achado_estranho_nao_esconde_o_bom():
    itens = _lista_mista()
    achados = ["x"] + er.linhas_pai_e_filho(itens)
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {2: SEM_NOME, 3: OUTRA}


def test_descricao_ou_unidade_vazia_nao_derruba():
    itens = [_it(None, 10, None), _it("Viga — total de peças", 10, None), _it("Pilar", 9, None)]
    achados = [{"indice": 0, "indices_partes": [2], "fecha": True},
               {"indice": 1, "indices_partes": [0, 2], "fecha": True}]
    # a linha sem descrição não tem "total" pra sobrar; a outra não tem irmã "viga"
    assert er.totais_que_nao_sao_das_irmas(achados, itens) == {0: OUTRA, 1: SEM_NOME}


# ── 5. a chave (main) ────────────────────────────────────────────────────────

@pytest.fixture
def logs(monkeypatch):
    visto = []
    monkeypatch.setattr(main, "_log_error",
                        lambda stage, msg, job=None, **kw: visto.append((stage, msg, job, kw)))
    return visto


def _filtra(itens, job="jobteste"):
    achados = er.linhas_pai_e_filho(itens)
    return achados, main._total_so_das_irmas(job, achados, itens)


def test_com_a_chave_em_0_a_lista_volta_como_veio_e_o_log_conta(monkeypatch, logs):
    monkeypatch.delenv(CHAVE, raising=False)
    achados, ficam = _filtra(_lista_mista())
    assert ficam is achados and len(ficam) == 4
    assert logs == [(_STAGE, "totais=4 outra_grandeza=1 sem_mesmo_nome=1 liga=0", "jobteste",
                     {"severity": "info"})]


def test_com_a_chave_em_1_saem_os_dois_e_ficam_o_aco_e_o_piso(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")
    _, ficam = _filtra(_lista_mista())
    assert [a["indice"] for a in ficam] == [0, 6]
    assert logs == [(_STAGE, "totais=4 outra_grandeza=1 sem_mesmo_nome=1 liga=1", "jobteste",
                     {"severity": "info"})]


def test_o_log_conta_cada_motivo_no_seu_campo(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")
    itens = _lista_mista()[2:4] + [_it("Pilar — comprimento total", 300, "ml", disc="Estrutura"),
                                   _it("Estaca", 290, "ml", disc="Estrutura")]
    _, ficam = _filtra(itens)
    assert ficam == []
    assert logs[0][1] == "totais=2 outra_grandeza=0 sem_mesmo_nome=2 liga=1"


@pytest.mark.parametrize("valor", ["0", "2", "sim", "true", "on", ""])
def test_so_o_valor_1_liga(monkeypatch, logs, valor):
    monkeypatch.setenv(CHAVE, valor)
    achados, ficam = _filtra(_lista_mista())
    assert ficam is achados
    assert logs[0][1].endswith("liga=0")


def test_quando_ninguem_sai_nao_ha_log(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")
    itens = _lista_mista()[:2] + _lista_mista()[6:]
    achados, ficam = _filtra(itens)
    assert ficam is achados and len(ficam) == 2
    assert logs == []


def test_sem_achado_a_conta_nem_e_chamada(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")
    chamadas = []
    monkeypatch.setattr(er, "totais_que_nao_sao_das_irmas",
                        lambda *a, **k: chamadas.append(a) or {})
    for a in ([], None):
        assert main._total_so_das_irmas("jobteste", a, _lista_mista()) is a
    assert chamadas == [] and logs == []
    main._total_so_das_irmas("jobteste", er.linhas_pai_e_filho(_lista_mista()), _lista_mista())
    assert len(chamadas) == 1                   # CONTROLE: com achado, chama


def test_a_conta_que_falha_devolve_a_lista_como_veio(monkeypatch, logs):
    monkeypatch.setenv(CHAVE, "1")

    def _boom(*a, **k):
        raise RuntimeError("boom")
    monkeypatch.setattr(er, "totais_que_nao_sao_das_irmas", _boom)
    achados, ficam = _filtra(_lista_mista())
    assert ficam is achados and logs == []


def test_a_avaliacao_liga_a_chave_so_no_filhote(monkeypatch, logs):
    monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evteste1", {CHAVE: "1"})
    assert len(_filtra(_lista_mista(), job="evteste1")[1]) == 2
    assert len(_filtra(_lista_mista(), job="jobteste")[1]) == 4


def test_a_chave_e_o_log_estao_registrados():
    # 🪤 01/01: a 1ª versão exigia a chave como ÚLTIMA da lista no fonte, e a
    # chave seguinte que entrou depois dela derrubou este teste sem mexer na regra.
    assert CHAVE in main._CHAVES_AVALIAVEIS                 # na lista que a avaliação aceita
    assert _STAGE in main._STAGES_DIAGNOSTICO


# ── 6. no process_job ────────────────────────────────────────────────────────

def _bloco_dos_100():
    from _corpo import fonte
    src = fonte("main.py")
    ini = ("        try:\n            from models import Confidence as _Conf\n"
           "            _paifilho = _linhas_pai_e_filho(all_items)\n")
    fim = '            _log_error("motor:pai-e-filho", f"FALHOU: {_epf}", job_id)\n'
    i = src.index(ini)
    return textwrap.dedent(src[i:src.index(fim, i) + len(fim)])


def _roda(itens, job_id="jobteste"):
    """Recorta e EXECUTA o bloco da regra dos 100% do `process_job`.
    Devolve (avisos do projeto, logs)."""
    logs = []

    def _log(stage, msg, job=None, **kw):
        logs.append((stage, msg))
    projeto = SimpleNamespace(warnings=[])
    ns = {"all_items": itens, "job_id": job_id, "project_data": projeto,
          "_linhas_pai_e_filho": er.linhas_pai_e_filho, "_log_error": _log,
          "_total_sem_o_volume_provado": main._total_sem_o_volume_provado,
          "_total_so_das_irmas": main._total_so_das_irmas}
    real = main._log_error
    main._log_error = _log
    try:
        exec(compile(_bloco_dos_100(), "regra-dos-100", "exec"), ns)
    finally:
        main._log_error = real
    return projeto.warnings, logs


def _selo(it):
    return str(getattr(it.confidence, "value", it.confidence))


def _brancas():
    itens = _lista_mista()
    for i in itens:
        i.confidence = Confidence.CONFIRMADO
    return itens


def test_o_filtro_roda_antes_de_o_aviso_ser_escrito():
    bloco = _bloco_dos_100()
    assert bloco.count("_paifilho = _total_so_das_irmas(job_id, _paifilho, all_items)\n") == 1
    assert bloco.index("_paifilho = _total_sem_o_volume_provado(") < bloco.index(
        "_paifilho = _total_so_das_irmas(") < bloco.index("for _a in _paifilho:")


def test_CONTROLE_com_a_chave_em_0_as_quatro_levam_o_aviso(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    itens = _brancas()
    avisos, logs = _roda(itens)
    assert [i.observations.startswith("⚠ NÃO SOME COM AS DE BAIXO") for i in itens] == [
        True, False, True, False, True, False, True, False]
    assert [_selo(i) for i in itens] == ["estimado", "confirmado"] * 4
    assert len(avisos) == 1 and avisos[0].startswith("4 linha(s)")
    assert [s for s, _ in logs] == [_STAGE, "motor:pai-e-filho"]
    assert logs[0][1] == "totais=4 outra_grandeza=1 sem_mesmo_nome=1 liga=0"
    assert logs[1][1].startswith("n=4 ")


def test_com_a_chave_em_1_a_viga_e_a_porta_ficam_como_estavam(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    itens = _brancas()
    avisos, logs = _roda(itens)
    assert [i.observations.startswith("⚠ NÃO SOME COM AS DE BAIXO") for i in itens] == [
        True, False, False, False, False, False, True, False]
    assert [i.observations for i in itens[2:6]] == [""] * 4
    assert [_selo(i) for i in itens] == ["estimado"] + ["confirmado"] * 5 + ["estimado", "confirmado"]
    assert len(avisos) == 1 and avisos[0].startswith("2 linha(s)")
    assert logs[0] == (_STAGE, "totais=4 outra_grandeza=1 sem_mesmo_nome=1 liga=1")
    assert logs[1][1].startswith("n=2 ")


def test_com_a_chave_em_1_e_so_falsos_nao_ha_aviso_nem_no_projeto(monkeypatch):
    monkeypatch.setenv(CHAVE, "1")
    itens = _brancas()[2:6]
    avisos, logs = _roda(itens)
    assert [i.observations for i in itens] == [""] * 4
    assert [_selo(i) for i in itens] == ["confirmado"] * 4
    assert avisos == []
    assert logs == [(_STAGE, "totais=2 outra_grandeza=1 sem_mesmo_nome=1 liga=1")]


def test_no_process_job_a_chave_da_avaliacao_vale_so_pro_filhote(monkeypatch):
    monkeypatch.delenv(CHAVE, raising=False)
    monkeypatch.setitem(main._CHAVES_DA_AVALIACAO, "evteste1", {CHAVE: "1"})
    itens = _brancas()
    _roda(itens, job_id="evteste1")
    assert sum(i.observations.startswith("⚠ NÃO SOME") for i in itens) == 2
    itens = _brancas()
    _roda(itens, job_id="jobteste")
    assert sum(i.observations.startswith("⚠ NÃO SOME") for i in itens) == 4
