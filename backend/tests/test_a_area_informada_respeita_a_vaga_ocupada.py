# -*- coding: utf-8 -*-
"""A área TOTAL informada não entra onde outro acabamento do mesmo tipo já tem número.

🩸 15/12/2026 (job f16acc83): planta de uma casa em PDF. Os pisos saíram por
ambiente, nove deles com número, e o da cozinha em branco. Quando a área da casa
foi informada depois, ela foi inteira pro piso da cozinha. O passo 7 já recusa
isso pra área MEDIDA da prancha (decisão de 15/09: outro acabamento com número
ocupa a vaga, camada não ocupa); a área INFORMADA não tinha a mesma trava.
🔑 AREA_INFORMADA_RESPEITA_VAGA_OCUPADA=1 desfaz; com 0 o motor só conta.
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules as er  # noqa: E402
import main  # noqa: E402

_CHAVE = "AREA_INFORMADA_RESPEITA_VAGA_OCUPADA"
_ETAPA = "motor:area-informada-vaga-ocupada"
_NAO_MEDIDA = ("Área estimada com base na planta. | Área NÃO medida (lida de PDF por IA, "
               "não da geometria) — preencha a metragem ou envie o DXF pra medir.")


class _Item:
    def __init__(self, desc, obs="", qty=0, unit="m²"):
        self.description = desc
        self.unit = unit
        self.quantity = qty
        self.ref_sheet = "planta cliente-nn.pdf"
        self.observations = obs
        self.origem = ""
        self.confidence = "estimado"


def _casa():
    """Os pisos por ambiente, como a leitura entregou: dois com número, um vazio."""
    sala = _Item("Piso em porcelanato — Sala de Estar/Jantar", "Área estimada: 3,05m × 9,35m.", 28.5)
    dorm = _Item("Piso em porcelanato — Dormitório 1", "Área estimada: 3,05m × 3,50m.", 10.7)
    coz = _Item("Piso em porcelanato — Cozinha", _NAO_MEDIDA)
    return sala, dorm, coz


def _roda(itens, apenas=True, area=145.7):
    cheios, _ = main._apply_area_honesty(itens, total_area=area, total_area_source="informado",
                                         apenas_preencher=apenas, job_id="job-de-teste")
    return cheios, main._apply_area_honesty.ultimo_vaga_da_informada


def test_com_a_chave_em_0_preenche_como_antes_e_conta(monkeypatch):
    monkeypatch.setenv(_CHAVE, "0")
    sala, dorm, coz = _casa()
    cheios, (vistas, liga) = _roda([sala, dorm, coz])
    assert coz.quantity == 145.7 and cheios == 1 and liga is False
    assert vistas == ["Piso em porcelanato — Cozinha (já tem número: "
                      "Piso em porcelanato — Sala de Estar/Jant)"]
    assert "assumido = área total do projeto" in coz.observations


def test_com_a_chave_em_1_a_linha_volta_a_ficar_em_branco_com_o_aviso(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    sala, dorm, coz = _casa()
    cheios, (vistas, liga) = _roda([sala, dorm, coz])
    assert coz.quantity == 0 and cheios == 0 and liga is True and len(vistas) == 1
    assert (sala.quantity, dorm.quantity) == (28.5, 10.7)
    # a observação de antes volta inteira, e o aviso diz quem ocupa e qual era a área
    assert coz.observations.startswith(_NAO_MEDIDA + " | ⚠ " + er.MARCA_EM_BRANCO_DE_PROPOSITO)
    assert "Sala de Estar/Jantar" in coz.observations and "145.70 m²" in coz.observations
    assert "assumido = área total do projeto" not in coz.observations


def test_sem_a_variavel_no_ambiente_a_regra_fica_desligada(monkeypatch):
    """Nasce desligada: sem a chave no servidor, preenche como antes e só conta."""
    monkeypatch.delenv(_CHAVE, raising=False)
    sala, dorm, coz = _casa()
    cheios, (vistas, liga) = _roda([sala, dorm, coz])
    assert coz.quantity == 145.7 and cheios == 1 and liga is False and len(vistas) == 1


def test_rodar_de_novo_nao_repete_o_aviso(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    sala, dorm, coz = _casa()
    _roda([sala, dorm, coz])
    primeira = coz.observations
    _roda([sala, dorm, coz])
    assert coz.quantity == 0 and coz.observations == primeira
    assert coz.observations.count(er.MARCA_EM_BRANCO_DE_PROPOSITO) == 1


@pytest.mark.parametrize("chave", ["0", "1"])
def test_camada_e_pintura_nao_ocupam_a_vaga(monkeypatch, chave):
    """Controle (decisão de 15/09): contrapiso e pintura de forro com número não
    impedem o acabamento vazio de receber a área."""
    monkeypatch.setenv(_CHAVE, chave)
    contrapiso = _Item("Contrapiso de regularização", "", 100)
    pintura = _Item("Pintura de forro", "", 98)
    piso = _Item("Piso em porcelanato dos ambientes")
    forro = _Item("Forro de gesso liso")
    cheios, (vistas, _) = _roda([contrapiso, pintura, piso, forro])
    assert (piso.quantity, forro.quantity) == (145.7, 145.7) and cheios == 2
    assert vistas == []


@pytest.mark.parametrize("chave", ["0", "1"])
def test_a_familia_e_separada_piso_com_numero_nao_ocupa_o_forro(monkeypatch, chave):
    monkeypatch.setenv(_CHAVE, chave)
    sala = _Item("Piso em porcelanato — Sala", "", 28.5)
    forro = _Item("Forro de gesso liso")
    _, (vistas, _) = _roda([sala, forro])
    assert forro.quantity == 145.7 and vistas == []


def test_dois_forros_o_que_tem_numero_ocupa(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    circ = _Item("Forro em gesso acartonado — circulação", "", 20)
    seco = _Item("Forro de gesso liso — áreas secas")
    _, (vistas, _) = _roda([seco, circ])
    assert seco.quantity == 0 and circ.quantity == 20 and len(vistas) == 1


@pytest.mark.parametrize("chave", ["0", "1"])
def test_limite_conhecido_linha_de_area_molhada_nao_ocupa(monkeypatch, chave):
    """A régua de quem ocupa é a mesma do passo 7 (`e_acabamento_de_superficie`),
    e ela não conta linha de banheiro ou área molhada como superfície. Na
    dúvida, não ocupa: o comportamento fica igual ao de antes."""
    monkeypatch.setenv(_CHAVE, chave)
    assert not er.e_acabamento_de_superficie("Forro de gesso liso — áreas molhadas")
    molhado = _Item("Forro de gesso liso — áreas molhadas", "", 20)
    seco = _Item("Forro de gesso liso — áreas secas")
    _, (vistas, _) = _roda([seco, molhado])
    assert seco.quantity == 145.7 and vistas == []


@pytest.mark.parametrize("chave", ["0", "1"])
def test_outra_unidade_nao_ocupa(monkeypatch, chave):
    """Controle: rodapé em metro e soleira em unidade não são a superfície."""
    monkeypatch.setenv(_CHAVE, chave)
    rodape = _Item("Piso — rodapé cerâmico", "", 94, unit="m")
    soleira = _Item("Piso — soleira de granito", "", 6, unit="un")
    piso = _Item("Piso em porcelanato dos ambientes")
    _, (vistas, _) = _roda([rodape, soleira, piso])
    assert piso.quantity == 145.7 and vistas == []


@pytest.mark.parametrize("chave", ["0", "1"])
def test_numero_que_o_proprio_laco_zerou_nao_ocupa(monkeypatch, chave):
    """No envio completo, piso sem procedência é zerado pelo laço. Zerado não
    ocupa vaga: senão a família ficava sem número nenhum."""
    monkeypatch.setenv(_CHAVE, chave)
    sala, dorm, coz = _casa()
    _, (vistas, _) = _roda([sala, dorm, coz], apenas=False)
    assert (sala.quantity, dorm.quantity, coz.quantity) == (0, 0, 145.7)
    assert vistas == []


def test_sem_area_informada_nada_e_visto(monkeypatch):
    monkeypatch.setenv(_CHAVE, "1")
    sala, dorm, coz = _casa()
    main._apply_area_honesty([sala, dorm, coz], total_area=0, total_area_source="",
                             apenas_preencher=True, job_id="job-de-teste")
    assert main._apply_area_honesty.ultimo_vaga_da_informada == ([], True)
    assert coz.quantity == 0 and coz.observations == _NAO_MEDIDA


@pytest.mark.parametrize("chave", ["0", "1"])
def test_falha_da_conferencia_nao_derruba_e_o_preenchimento_fica(monkeypatch, chave):
    monkeypatch.setenv(_CHAVE, chave)

    def _quebra(_desc):
        raise RuntimeError("régua fora do ar")
    monkeypatch.setattr(er, "e_acabamento_de_superficie", _quebra)
    sala, dorm, coz = _casa()
    cheios, (vistas, _) = _roda([sala, dorm, coz])
    assert coz.quantity == 145.7 and cheios == 1 and vistas == []


def _prepara_log(monkeypatch):
    logs = []
    monkeypatch.setattr(main, "_log_error", lambda *a, **k: logs.append(a))
    return logs


def test_o_registro_conta_e_leva_no_maximo_6(monkeypatch):
    logs = _prepara_log(monkeypatch)
    main._registra_vaga_da_informada("j", (["l%d (x)" % i for i in range(8)], False))
    assert logs[0][0] == _ETAPA
    assert logs[0][1].startswith("linhas=8 liga=0 | l0 (x)") and "l6" not in logs[0][1]


def test_sem_linha_vista_nao_registra(monkeypatch):
    logs = _prepara_log(monkeypatch)
    main._registra_vaga_da_informada("j", ([], True))
    assert logs == []


def test_falha_do_registro_nao_derruba(monkeypatch):
    logs = _prepara_log(monkeypatch)
    main._registra_vaga_da_informada("j", None)
    assert logs[0][0] == _ETAPA and logs[0][1].startswith("FALHOU")


def test_os_dois_caminhos_registram():
    with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                           "main.py"), encoding="utf-8") as f:
        fonte = f.read().replace("\r\n", "\n")
    assert fonte.count("_registra_vaga_da_informada(") == 3   # a def + 2 chamadas
    assert ("    _registra_vaga_da_informada(job_id, "
            "_apply_area_honesty.ultimo_vaga_da_informada)\n") in fonte
    assert ('_registra_vaga_da_informada(\n            job_id, getattr(_apply_area_honesty, '
            '"ultimo_vaga_da_informada", ([], False)))') in fonte


def test_chave_avaliavel_etapa_de_diagnostico_e_nasce_desligada():
    assert _CHAVE in main._CHAVES_AVALIAVEIS
    assert _ETAPA in main._STAGES_DIAGNOSTICO
    assert main._chave_do_job("job-sem-avaliacao", _CHAVE) == "0"
