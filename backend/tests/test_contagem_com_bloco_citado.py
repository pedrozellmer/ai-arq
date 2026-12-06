# -*- coding: utf-8 -*-
"""A contagem laranja cujo bloco FONTE tem o mesmo número — só medida (06/12/2026).

📏 30 dias: 4.461 linhas de contagem do CAD com número e sem selo; 2.694 sem
marca de rebaixamento; 766 citando bloco. A chave do selo não promove contagem
desde 23/09 (inteiro pequeno bate com qualquer bloco por acaso). Este contador
diz quantas passariam numa régua estrita — o bloco fonte da própria linha, com
o número exato — e quantas dessas são 1 ou 2. NÃO promove nada.

🪤 Nomes de bloco FICTÍCIOS (repositório público, regra nº6).
"""
import copy
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import engine_rules as er  # noqa: E402

INDICE = {"comprimento": [("ARQ-PAREDE", 120.0)], "area": [],
          "contagem": [("TOMADA BAIXA", 14), ("TOMADA", 3), ("P1", 2),
                       ("LUMINARIA LED", 20), ("LUMINARIA LED", 6)]}


def _linha(qty, obs, conf="estimado", unit="un", origem="dxf_geom"):
    return {"description": "item", "unit": unit, "quantity": qty, "observations": obs,
            "confidence": conf, "origem": origem}


def _conta(*linhas, indice=INDICE):
    return er.contagem_com_bloco_citado(list(linhas), indice)


def test_o_bloco_fonte_com_o_numero_exato_e_prova():
    r = _conta(_linha(14, "Fonte: 14 INSERTs do bloco 'TOMADA BAIXA'."))
    assert (r["linhas"], r["laranjas"], r["citam_bloco"], r["provadas"]) == (1, 1, 1, 1)
    assert r["provadas_ate_2"] == 0 and r["provadas_nome_curto"] == 0


def test_o_mesmo_bloco_em_dois_arquivos_vale_com_qualquer_das_contagens():
    r = _conta(_linha(20, "Contagem do bloco LUMINARIA LED: 20 un."),
               _linha(6, "Contagem do bloco LUMINARIA LED: 6 un."))
    assert r["provadas"] == 2


def test_o_bloco_fonte_com_outro_numero_nao_e_prova():
    r = _conta(_linha(5, "Fonte: bloco 'TOMADA BAIXA' menos os da legenda."))
    assert r["provadas"] == 0 and r["outro_numero"] == 1


def test_o_bloco_citado_de_passagem_com_o_mesmo_numero_nao_e_prova():
    """A fonte é a TOMADA BAIXA (14); a TOMADA (3) é citada depois, de passagem."""
    r = _conta(_linha(3, "Fonte: bloco 'TOMADA BAIXA', só as do balcão. "
                         "O bloco 'TOMADA' também tem 3."))
    assert r["provadas"] == 0 and r["outro_numero"] == 1


def test_linha_que_fala_em_bloco_sem_nome_do_indice_fica_sem_fonte():
    r = _conta(_linha(7, "Contado na planta, sem bloco."),
               _linha(4, "Bloco 'FAMILIA GENERICA (tipo 1)': 4 un."))
    assert r["citam_bloco"] == 2 and r["sem_fonte"] == 2 and r["provadas"] == 0


def test_o_inteiro_pequeno_e_o_nome_curto_vem_contados_a_parte():
    """É onde o acaso mora: quem decidir promover precisa ver quantas são."""
    r = _conta(_linha(2, "Bloco P1: 2 un."))
    assert r["provadas"] == 1 and r["provadas_ate_2"] == 1 and r["provadas_nome_curto"] == 1


def test_a_linha_com_marca_de_rebaixamento_ou_ressalva_fica_de_fora():
    marca = er.MARCAS_DE_REBAIXAMENTO[0]
    r = _conta(_linha(14, marca + " Fonte: bloco 'TOMADA BAIXA', 14 un."),
               _linha(14, er.MARCA_QUANTIDADE_RECUPERADA + " bloco 'TOMADA BAIXA' 14"),
               _linha(14, er.MARCA_ESCALA_DIVERGENTE + " bloco 'TOMADA BAIXA' 14"))
    assert r["laranjas"] == 3 and r["com_marca"] == 3 and r["citam_bloco"] == 0


def test_o_que_nao_e_contagem_laranja_do_cad_nao_entra():
    r = _conta(
        _linha(14, "Fonte: bloco 'TOMADA BAIXA'.", conf="confirmado"),      # já tem selo
        _linha(14, "Fonte: bloco 'TOMADA BAIXA'.", origem="vision_pdf"),    # PDF
        _linha(14, "Fonte: bloco 'TOMADA BAIXA'.", unit="m"),               # não é contagem
        _linha(0, "Fonte: bloco 'TOMADA BAIXA'."),                          # em branco
        _linha(2.5, "Fonte: bloco 'TOMADA BAIXA'."),                        # não é inteiro
        _linha(14, "Fonte: bloco 'TOMADA BAIXA'.", conf="verificar"))
    assert r["linhas"] == 2 and r["brancas"] == 1 and r["laranjas"] == 0
    assert r["citam_bloco"] == 0 and r["provadas"] == 0


def test_a_conta_fecha():
    r = _conta(_linha(14, "Fonte: 14 INSERTs do bloco 'TOMADA BAIXA'."),
               _linha(5, "Fonte: bloco 'TOMADA BAIXA' menos os da legenda."),
               _linha(7, "Contado na planta, sem bloco."),
               _linha(9, "Contagem manual dos símbolos."),
               _linha(20, "bloco LUMINARIA LED", conf="confirmado"))
    assert r["citam_bloco"] == r["provadas"] + r["outro_numero"] + r["sem_fonte"] == 3
    assert r["linhas"] == r["brancas"] + r["laranjas"] == 5


def test_so_conta_nao_altera_item_nenhum():
    linhas = [_linha(14, "Fonte: 14 INSERTs do bloco 'TOMADA BAIXA'."),
              _linha(2, "Bloco P1: 2 un.")]
    antes = copy.deepcopy(linhas)
    er.contagem_com_bloco_citado(linhas, INDICE)
    assert linhas == antes


def test_a_chave_do_selo_segue_sem_promover_contagem():
    """🧪 O contador mede; a única régua que promove continua fora de contagem."""
    linhas = [_linha(14, "Fonte: 14 INSERTs do bloco 'TOMADA BAIXA'.")]
    assert er.contagem_com_bloco_citado(linhas, INDICE)["provadas"] == 1
    assert er.selo_com_prova_da_geometria(linhas, INDICE) == []


def test_sem_indice_ou_sem_itens_tudo_zero():
    for itens, indice in (([], INDICE), (None, INDICE),
                          ([_linha(14, "bloco 'TOMADA BAIXA'")], None),
                          ([_linha(14, "bloco 'TOMADA BAIXA'")], {})):
        r = er.contagem_com_bloco_citado(itens, indice)
        assert r["provadas"] == 0 and r["outro_numero"] == 0


def test_le_objeto_e_dicionario_do_mesmo_jeito():
    class _Obj:
        description, unit, quantity, origem = "item", "un", 14, "dxf_geom"
        observations, confidence = "Fonte: 14 INSERTs do bloco 'TOMADA BAIXA'.", "estimado"
    assert er.contagem_com_bloco_citado([_Obj()], INDICE)["provadas"] == 1


def test_o_log_esta_registrado():
    import main
    assert "motor:contagem-com-bloco-citado" in main._STAGES_DIAGNOSTICO
