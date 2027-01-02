# -*- coding: utf-8 -*-
"""Regras DETERMINÍSTICAS do motor (sem IA, sem rede, sem deps pesadas).

Extraído de main.py/analyzer.py para: (1) eliminar duplicação — o salvage de JSON
estava copiado nos dois arquivos — e (2) permitir testes automáticos (a "rede de
segurança") que rodam em segundos sem chamar a IA. Ver tests/test_engine_rules.py.

REGRA: só stdlib aqui (re, json). NUNCA importar anthropic/supabase/fastapi —
é o que deixa este módulo testável isolado e rápido.
"""
import json as _json
import re as _re
import unicodedata as _ud


def extract_balanced_obj(s, start):
    """Do índice de um '{', retorna (objeto JSON balanceado como str, índice após).
    Se não fechar (JSON truncado), retorna (None, start). Respeita strings e escapes
    (uma chave '}' dentro de uma string NÃO conta)."""
    depth = 0
    in_str = False
    esc = False
    i = start
    n = len(s)
    while i < n:
        c = s[i]
        if in_str:
            if esc:
                esc = False
            elif c == '\\':
                esc = True
            elif c == '"':
                in_str = False
        else:
            if c == '"':
                in_str = True
            elif c == '{':
                depth += 1
            elif c == '}':
                depth -= 1
                if depth == 0:
                    return s[start:i + 1], i + 1
        i += 1
    return None, start


def salvage_truncated_json(s):
    """Recupera os itens COMPLETOS de um JSON truncado (resposta da IA cortada no
    teto de tokens numa prancha grande). Em vez de perder TUDO, devolve o que deu.
    Nunca lança. Retorna {"items": [...]} e, se achar, "project_data". Caso Ademir."""
    out = {"items": []}
    try:
        pi = s.index('"project_data"')
        bstart = s.index('{', pi)
        pd_obj, _ = extract_balanced_obj(s, bstart)
        if pd_obj:
            out["project_data"] = _json.loads(pd_obj)
    except Exception:
        pass
    try:
        ii = s.index('"items"')
        astart = s.index('[', ii)
        i = astart + 1
        n = len(s)
        while i < n:
            while i < n and s[i] not in '{]':
                i += 1
            if i >= n or s[i] == ']':
                break
            obj, end = extract_balanced_obj(s, i)
            if not obj:
                break
            try:
                out["items"].append(_json.loads(obj))
            except Exception:
                pass
            i = end
    except Exception:
        pass
    return out


#: onde começa o PRÓXIMO item de uma lista de objetos: `}, {"`. É o ponto de
#: ressincronia depois de um item que não abre.
_PROXIMO_ITEM_RE = _re.compile(r'\}\s*,\s*(\{)\s*"')


def resgata_pulando_o_item_quebrado(s):
    """Como `salvage_truncated_json`, mas um item que não abre NÃO encerra a lista.

    🩸 16/11/2026 — a IA terminou a resposta normalmente (não foi corte no teto)
    e um item trazia aspas sem escape (`mínima de 2" — conforme`). O resgate
    antigo perde o fio dentro da string e larga tudo o que vem depois: 30 de 36
    itens, os 6 do fim inteiros na resposta. Aqui o item quebrado é PULADO e a
    leitura retoma no próximo `}, {"`.

    Nunca lança. Devolve `(out, pulados)`: `out` no formato do resgate antigo e
    `pulados` = quantos itens não abriram (o do fim cortado conta como um)."""
    out = {"items": []}
    pulados = 0
    try:
        pi = s.index('"project_data"')
        pd_obj, _ = extract_balanced_obj(s, s.index('{', pi))
        if pd_obj:
            out["project_data"] = _json.loads(pd_obj)
    except Exception:
        pass
    try:
        i = s.index('[', s.index('"items"')) + 1
    except Exception:
        return out, 0
    n = len(s)
    while i < n:
        while i < n and s[i] not in '{]':
            i += 1
        if i >= n or s[i] == ']':
            break
        item = None
        obj, end = extract_balanced_obj(s, i)
        if obj:
            try:
                item = _json.loads(obj)
            except Exception:
                item = None
        if isinstance(item, dict):
            out["items"].append(item)
            i = end
            continue
        pulados += 1
        prox = _PROXIMO_ITEM_RE.search(s, i + 1)
        if not prox:
            break
        i = prox.start(1)
    return out, pulados


def normalize_items_payload(parsed):
    """A IA às vezes devolve um array cru [...] em vez de {"items":[...]} (mais comum
    no prompt estrutural). Embrulha pra o caller nunca fazer .get() num list — bug
    'list object has no attribute get' que derrubou o job do cliente-88 (27/06).

    🩸 22/09/2026 (job ee801b82) — E ÀS VEZES ELA ANINHA. A prancha do poço
    de sucção voltou `{"project_data": {"kept_elements": [...], "items": [6]}}`
    e os dois laços (PDF e DXF) só leem `result["items"]` no topo: os 6 itens,
    785,7 kg de aço entre eles, sumiram sem uma linha de log. Quando o topo não
    tem item, sobe a lista de UM nível abaixo e deixa a marca
    `_items_aninhados` pra o main registrar — consertar calado esconderia que
    o formato da IA variou. O resto do objeto (project_data) fica como veio."""
    if isinstance(parsed, list):
        return {"items": parsed}
    if not isinstance(parsed, dict):
        return {"items": []}
    _topo = parsed.get("items")
    if _topo:
        return parsed
    if _topo is not None and not isinstance(_topo, list):
        # um "items" que não é lista nem nulo: fica como sempre ficou
        return parsed
    for _chave, _dentro in parsed.items():
        if not isinstance(_dentro, dict):
            continue
        _lista = _dentro.get("items")
        # 🪤 só lista com ao menos um OBJETO: lista de texto não é item, e o
        # laço do main descartaria cada um no except, calado de novo.
        if isinstance(_lista, list) and any(isinstance(x, dict) for x in _lista):
            _out = dict(parsed)
            _out["items"] = list(_lista)
            _out["_items_aninhados"] = {"de": str(_chave), "n": len(_lista)}
            return _out
    return parsed


def motivo_da_prancha_sem_item(parsed):
    """Por que a leitura (já parseada, ANTES do normalize) não trouxe item.

    None quando há item (no topo ou um nível abaixo). "items-vazio" quando a IA
    respondeu no formato pedido e disse que não há nada ("items": []). E
    "sem-chave-items" quando ela respondeu OUTRA coisa — só project_data,
    como a prancha de fundação do job ee801b82 (🩸 22/09/2026). As duas não
    são a mesma coisa: a 1ª é uma resposta, a 2ª é uma pergunta não respondida."""
    if (normalize_items_payload(parsed).get("items") or []):
        return None
    if isinstance(parsed, list):
        return "items-vazio"
    if isinstance(parsed, dict):
        if "items" in parsed:
            return "items-vazio"
        if any(isinstance(v, dict) and "items" in v for v in parsed.values()):
            return "items-vazio"
    return "sem-chave-items"


def registros_da_leitura(result, nome_prancha):
    """(stage, mensagem) pro error_log a partir das marcas que o analyzer e o
    normalize deixam no resultado da prancha.

    🩸 22/09/2026 (job ee801b82) — duas pranchas de 7 sumiram sem registro
    nenhum: uma com os itens aninhados, outra sem item e sem erro. O aviso de
    cobertura só conhecia `result["error"]`. Uma função só, chamada pelos dois
    laços do main, pra o log não depender de alguém lembrar de cada marca."""
    out = []
    if not isinstance(result, dict):
        return out
    nome = str(nome_prancha or "prancha").strip() or "prancha"
    _an = result.get("_items_aninhados")
    if isinstance(_an, dict):
        out.append(("motor:items-aninhados",
                    "%s: a IA pôs %s item(ns) dentro de '%s' em vez do topo — "
                    "lidos de lá (antes eram descartados calados)"
                    % (nome, _an.get("n"), _an.get("de"))))
    _rl = result.get("_releitura")
    if isinstance(_rl, dict):
        _msg = ("%s: 1ª leitura sem item (%s); releitura corretiva deu %s item(ns)"
                % (nome, _rl.get("motivo"), _rl.get("itens")))
        if _rl.get("falhou"):
            _msg += " — a releitura falhou: %s" % _rl.get("falhou")
        out.append(("motor:prancha-releitura", _msg))
    _si = result.get("_sem_item")
    if isinstance(_si, dict):
        out.append(("motor:prancha-sem-item",
                    "%s: lida sem erro e sem nenhum item (motivo=%s, releu=%s) — "
                    "entrou no aviso de cobertura"
                    % (nome, _si.get("motivo"), bool(_si.get("releu")))))
    return out


def aviso_de_prancha_sem_item(nomes):
    """A frase pro cliente quando prancha(s) foram lidas e não deram item.

    🩸 22/09/2026 (job ee801b82): a prancha de fundação foi lida, não gerou
    linha, e nenhum texto disse isso — o aviso de cobertura só contava erro.
    🚫 Não promete que reprocessar resolve: ninguém mediu que resolve, e o
    reprocesso gasto à toa é o erro que a casa já pagou (ver
    `aviso_de_leitura_cortada`)."""
    nomes = [str(n).strip() for n in (nomes or []) if str(n or "").strip()]
    if not nomes:
        return ""
    _lista = ", ".join(nomes)
    if len(_lista) > 280:
        _lista = _lista[:277].rstrip(", ") + "…"
    if len(nomes) == 1:
        _cab = "ℹ 1 prancha foi lida e não gerou nenhum item nesta planilha"
        _se = "Se ela tem desenho, quadro ou lista a quantificar, esses itens não estão aqui"
    else:
        _cab = ("ℹ %d pranchas foram lidas e não geraram nenhum item nesta planilha"
                % len(nomes))
        _se = ("Se alguma delas tem desenho, quadro ou lista a quantificar, esses "
               "itens não estão aqui")
    return "%s: %s. %s — confira antes de fechar o levantamento." % (_cab, _lista, _se)


_ACO_PAT = _re.compile(r'armadura|estribo|ferragem|vergalh|\baço\b', _re.IGNORECASE)
_FORMA_PAT = _re.compile(r'f[ôo]rma', _re.IGNORECASE)


#: Unidades que dizem o que o número É sem ser peso: verba, conjunto, serviço,
#: tempo, "sem unidade" declarado. Trocar o rótulo delas por kg não converte
#: nada — só inventa um peso (o forçador troca a ETIQUETA, nunca a conta).
UNIDADES_QUE_NAO_VIRAM_KG = frozenset({
    "vb", "vb.", "verba", "gl", "global", "cj", "cj.", "conj", "conjunto",
    "un.g", "sv", "serv", "serviço", "servico",
    "mês", "mes", "h", "hora", "dia",
    "—", "–", "-",
})


def should_force_steel_kg(description, unit=None):
    """Em projeto ESTRUTURAL, aço/armadura/estribo é SEMPRE kg (regra de norma,
    universal). True quando a descrição é claramente de aço E não é fôrma (m²).
    NÃO casa 'concreto armado' (concreto/fôrma) — só o aço de verdade. Caso cliente-88.

    🩸 22/09/2026 — job ee801b82: "Projeto executivo complementar (detalhamento
    de armadura…)" chegou da IA em `vb`, quantidade 1, e saiu na planilha como
    **1 kg** — o padrão casou "armadura" dentro do nome de um SERVIÇO. O
    forçador só troca o rótulo (não converte), então verba que vira kg é um
    peso inventado somado no total de aço.
    📏 Medido no llm_cache (começa em 28/08) × project_items, pela mesma
    descrição: o forçador trocou 4 rótulos, e nenhum era aço de verdade — 1
    verba (este) e 3 linhas "sem itens quantificáveis" com unidade "—". É piso:
    descrição que a consolidação reescreveu não casa.
    🔑 `unit` é opcional pra não mudar quem chama sem ela: sem unidade, vale a
    regra antiga (só a descrição).
    """
    d = description or ""
    if unit is not None and str(unit).strip().lower() in UNIDADES_QUE_NAO_VIRAM_KG:
        return False
    return bool(_ACO_PAT.search(d)) and not _FORMA_PAT.search(d)


def is_likely_wrong_type(quantities, threshold=0.75):
    """Guardrail de tipo (caso cliente-90): um projeto marcado ESTRUTURAL que sai com
    quase tudo zerado provavelmente é arquitetura marcada errada no upload. True se
    >= threshold (75%) dos itens têm quantidade 0/None. Estrutural de verdade
    (cliente-88: 44% zerado) fica abaixo do corte e NÃO dispara."""
    qs = list(quantities or [])
    if not qs:
        return False
    zeros = sum(1 for q in qs if not (q or 0))
    return zeros / len(qs) >= threshold


def detectar_laco_repeticao(texto: str, tokens_saida: int = 0) -> dict:
    """A IA entrou em laco de repeticao e queimou a resposta inteira?

    🚨 26/08/2026, caso cliente-16 (job 43a799c0). De 4 pranchas, 1 chegou na
    planilha. Duas devolveram ZERO item com stop=max_tokens -- e o log dizia
    `perdidos=0`. O que a IA escrevia:

        RACIOCINIO: Passo 1 - Inventario de layers: ... [15 mil chars corretos]
        +1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1+1
        [ate esgotar os 32.000 tokens -- nunca emite o JSON]

    Ela soma bloco por bloco porque o conversor da um nome por INSTANCIA
    (1.570 nomes pra 1.570 pecas), e `temperature=0` -- decodificacao gulosa --
    nao deixa escapar do laco.

    🔑 DOIS SINAIS, porque um so engana:
      1. DENSIDADE. "+1" e UM token de dois caracteres, entao a resposta fica
         com ~1,05 caractere por token contra 2,5 a 3,0 de texto normal.
         Medido: laco 1,03/1,05/1,06/1,08 | normal 2,46/2,47/2,53/2,57/2,64.
         A separacao e limpa e nao depende de saber QUAL padrao se repete.
      2. REPETICAO LITERAL, no fim do texto (e onde o laco mora).

    🪤 Densidade sozinha nao basta: resposta legitima cheia de numero tambem
    tokeniza denso. Repeticao sozinha tambem nao: lista JSON tem estrutura
    repetida por natureza. Exigir OS DOIS e o que separa.

    🪤 Isto NAO conserta o laco -- so o torna visivel. E o laco e NOVO: as 4
    unicas ocorrencias do acervo sao de 26/08, todas do mesmo cliente. As
    leituras de 24/08 com `stop=max_tokens` sao OUTRO defeito -- cortaram no
    teto e mesmo assim entregaram 112, 156 e 162 itens. Mesmo sintoma, causa
    diferente; por isso o detector olha densidade e repeticao, nao o stop.

    Devolve {"laco": bool, "padrao": str, "repeticoes": int, "densidade": float}.
    """
    t = texto or ""
    fora = {"laco": False, "padrao": "", "repeticoes": 0, "densidade": 0.0}
    if len(t) < 2000:
        return fora
    densidade = len(t) / float(tokens_saida) if tokens_saida else 0.0

    # maior corrida de um padrao curto NO FIM do texto (onde o laco mora)
    cauda = t[-3000:]
    melhor_pad, melhor_rep = "", 0
    for tam in range(1, 9):
        pad = cauda[-tam:]
        if not pad.strip():
            continue
        n = 0
        i = len(cauda)
        while i - tam >= 0 and cauda[i - tam:i] == pad:
            n += 1
            i -= tam
        if n > melhor_rep:
            melhor_pad, melhor_rep = pad, n

    # 60 repeticoes de um padrao de <=8 chars = ~500 chars da mesma coisa.
    # Lista JSON legitima nao faz isso: os valores mudam.
    repetindo = melhor_rep >= 60
    denso = 0 < densidade <= 1.8     # medido: laco <=1,08 | normal >=2,46

    fora.update({"laco": bool(repetindo and (denso or tokens_saida == 0)),
                 "padrao": melhor_pad, "repeticoes": melhor_rep,
                 "densidade": round(densidade, 2)})
    return fora


def response_truncated(stop_reason) -> bool:
    """#7 — resposta da IA cortada no teto de tokens = leitura possivelmente
    INCOMPLETA (disciplinas/itens podem ter ficado de fora). Sinal de 1ª classe
    pra AVISAR o cliente, independente de o JSON ter parseado ok — o pior é
    entregar planilha parcial parecendo completa (caso Ademir). Anthropic:
    Message.stop_reason == 'max_tokens'. Fonte única do 'número mágico' pra os
    dois caminhos (DXF + Vision) não divergirem."""
    return str(stop_reason or "").strip() == "max_tokens"


def extraction_has_quality_caveat(metadata) -> bool:
    """TRAVA DE PROCEDÊNCIA (regra nº1). True se a extração geométrica veio com
    RESSALVA que impede confirmar: estéril (0 medições), unidade suspeita/absurda,
    ou xref não resolvido. Nenhum item de um DXF com ressalva pode sair
    'confirmado' (branco/medido) — só REBAIXA pra estimado, nunca promove.
    Fecha o furo de a IA carimbar 'medido' num número que não dá pra confiar."""
    if not metadata:
        return False
    return bool(
        metadata.get("extracao_esteril")
        or metadata.get("unidade_suspeita")
        or metadata.get("alerta_unidade")
        or metadata.get("xref_nao_resolvido")
        # 04/08: layer de duto que é HACHURA (o comprimento todo em
        # micro-segmento), ou curva de duto que ficou fora do pareamento e
        # ainda conta as duas faces. Nos dois casos o número existe, parece
        # medição e NÃO é. Sem entrar aqui, o aviso morria no log e o item
        # saía branco na planilha. Ver _corrigir_duto_linha_dupla.
        or metadata.get("duto_medicao_suspeita")
        # 🩸 26/09 (job 32a27efc): a folha de papel inteira desenhada no
        # modelo, cada vista numa escala — nenhum fator único mede a prancha.
        or metadata.get("escala_por_vista")
        # 🩸 27/09: mais de um fator bateu com as cotas e nada desempatou.
        or metadata.get("escala_ambigua")
        # 🩸 29/09: sem unidade no cabeçalho, o fator saiu do desempate cm × m
        # pelos objetos e nenhuma cota confirmou (job 6437838e).
        or metadata.get("unidade_por_desempate")
        # 🩸 29/09: a planta aparece repetida no modelo (mesmo job).
        or metadata.get("planta_repetida")
        # 🩸 30/09: o fator é o palpite de mm e nada o provou (job 9a2c5d87).
        or metadata.get("unidade_cega")
        # 🩸 30/09 (H51): a espessura da parede desmente a unidade lida.
        or metadata.get("unidade_contradita_pela_parede")
    )


# ── ESCALA DIVERGENTE ENTRE PRANCHAS DO MESMO JOB (regra nº1) ──────────────
# Um prédio tem UMA unidade. Se as pranchas do mesmo job resolvem pra fatores
# que diferem 100× ou 1000×, pelo menos uma está errada e não se sabe qual.
# Réguas que PROVAM a escala (cota do próprio desenho, ou rótulo de área que
# bate com a geometria). Plausibilidade e DIMLFAC são inferência, não prova.
REGUAS_QUE_PROVAM = ("validada", "corrigida", "corrigida_lfac", "provada_por_rotulo")

# Abaixo disto é ruído de arredondamento; 10× já é erro de unidade inteira.
DIVERGENCIA_MINIMA = 10.0

# Unidades cujo número depende da ESCALA do desenho. Contagem ('un', 'pç') NÃO
# entra: contar bloco não depende de escala — decisão deliberada de 17/08.
UNIDADES_DE_ESCALA = ("m", "m²", "m2", "m³", "m3", "ml", "cm", "mm", "km", "m.l")

#: O começo do aviso que a trava de escala divergente (main.py) escreve na
#: linha que ela rebaixou. A chave do selo procura por ele
#: (`selo_com_prova_da_geometria`): número de prancha divergente não volta a
#: medido. 🔑 Um texto só, usado pelos dois lados — mesmo feitio de
#: `MARCA_QUANTIDADE_RECUPERADA`.
MARCA_ESCALA_DIVERGENTE = ("⚠ ESTIMADO — as pranchas deste projeto foram lidas "
                           "em escalas diferentes")


def escala_divergente(escalas):
    """As pranchas do mesmo job discordam da unidade entre si?

    `escalas`: lista de dicts {prancha, fator, regua, unidade}.
    Devolve (divergiu, pranchas_suspeitas:set, resumo:str).

    🪤 Só APONTA. Quem rebaixa selo é o chamador — e só rebaixa, nunca promove.

    Regra: se alguma prancha PROVOU a escala por cota, esse fator é a verdade e
    quem discorda dele é suspeito. Se nenhuma provou, ninguém é confiável e
    todas entram — porque aí não há árbitro.
    """
    val = [e for e in (escalas or [])
           if isinstance(e, dict) and (e.get("fator") or 0) > 0]
    if len(val) < 2:
        return (False, set(), "")
    fatores = sorted({round(float(e["fator"]), 9) for e in val})
    if len(fatores) < 2 or fatores[-1] / fatores[0] < DIVERGENCIA_MINIMA:
        return (False, set(), "")

    provadas = [e for e in val if str(e.get("regua") or "") in REGUAS_QUE_PROVAM]
    fat_provados = {round(float(e["fator"]), 9) for e in provadas}
    if len(fat_provados) == 1:
        verdade = fat_provados.pop()
        suspeitas = {e["prancha"] for e in val
                     if round(float(e["fator"]), 9) != verdade}
        motivo = ("%d prancha(s) provaram a escala por cota (fator %s) e %d "
                  "discordam" % (len(provadas), verdade, len(suspeitas)))
    else:
        # nenhuma provou, ou as provadas discordam entre si: sem árbitro
        suspeitas = {e["prancha"] for e in val}
        motivo = ("nenhuma prancha provou a escala por cota — não há como saber "
                  "qual das %d leituras está certa" % len(fatores))

    resumo = ("As pranchas deste projeto foram lidas em escalas diferentes "
              "(fatores %s — diferença de %.0f×). %s."
              % (", ".join(str(f) for f in fatores),
                 fatores[-1] / fatores[0], motivo))
    return (True, suspeitas, resumo)


def escala_das_provadas(escalas):
    """As pranchas que PROVARAM a própria escala por cota discordam entre si?

    🩸 06/12/2026: instalações em milímetros e arquitetura em centímetros, 4 de
    7 pranchas com a escala conferida por cota. `escala_divergente` cai no
    ramo "sem árbitro", diz ao cliente que "nenhuma prancha provou a escala" —
    logo acima do aviso "✅ Escala conferida" — e põe TODAS como suspeitas: 2 das
    5 linhas rebaixadas eram de prancha com a escala provada. 📏 3 projetos de
    21 com escala divergente em 90 dias.

    Devolve None quando não é o caso (não diverge, nenhuma provou, ou as
    provadas concordam — aí `escala_divergente` já tem árbitro). Senão
    {"suspeitas", "resumo", "provadas"}: suspeita é só a prancha que NÃO provou.
    🔑 Prancha sem prova segue suspeita mesmo com o fator igual ao de uma
    provada: com duas "verdades" no projeto não há árbitro pra ela.
    🪤 Só APONTA, como `escala_divergente`; quem decide usar é a chave
    ESCALA_PROVADA_NAO_E_SUSPEITA, no chamador.
    """
    if not escala_divergente(escalas)[0]:
        return None
    val = [e for e in (escalas or [])
           if isinstance(e, dict) and (e.get("fator") or 0) > 0]
    provadas = [e for e in val if str(e.get("regua") or "") in REGUAS_QUE_PROVAM]
    if len({round(float(e["fator"]), 9) for e in provadas}) < 2:
        return None
    fatores = sorted({round(float(e["fator"]), 9) for e in val})
    nomes_prov = {e["prancha"] for e in provadas}
    suspeitas = {e["prancha"] for e in val} - nomes_prov
    resumo = ("As pranchas deste projeto estão em unidades diferentes (fatores "
              "%s). %d tiveram a escala conferida pelas cotas do próprio desenho "
              "e valem como estão"
              % (", ".join(str(f) for f in fatores), len(nomes_prov)))
    if suspeitas:
        _n = sorted(suspeitas)
        resumo += ("; em %d nenhuma cota conferiu a unidade (%s%s)."
                   % (len(_n), ", ".join(_n[:4]),
                      " e mais %d" % (len(_n) - 4) if len(_n) > 4 else ""))
    else:
        resumo += "."
    return {"suspeitas": suspeitas, "resumo": resumo, "provadas": len(nomes_prov)}


def item_e_de_escala(unidade) -> bool:
    """A quantidade deste item depende da escala do desenho?"""
    u = str(unidade or "").strip().lower().replace(" ", "")
    return u in UNIDADES_DE_ESCALA


_BLOCK_NAME_RE = _re.compile(
    r"bloco(?:\s+cad)?\s*['\"‘’“”]\s*([^'\"‘’“”]+?)\s*['\"‘’“”]",
    _re.IGNORECASE,
)


def extract_block_name(description):
    """Extrai o nome do bloco CAD citado na descrição (entre aspas, após 'bloco'),
    ex: "bloco CAD 'cad-escr-02'" → 'cad-escr-02'; "bloco 'fogão'" → 'fogão'.
    Retorna None se não houver. Usado pra DEDUP: o mesmo bloco citado em itens de
    disciplinas diferentes é a MESMA contagem física (a IA às vezes duplica — 14
    cadeiras 'cad-escr-02' viravam 28). 'bloco cerâmico/de concreto' (sem aspas)
    NÃO casa, então alvenaria não é afetada."""
    if not description:
        return None
    m = _BLOCK_NAME_RE.search(description)
    if not m:
        return None
    name = (m.group(1) or "").strip().lower()
    if len(name) < 2 or name in ("cad", "x", "xx"):
        return None
    return name


_NONSENSE_PAT = _re.compile(r"se[çc][ãa]o\s+transversal|[áa]rea\s+de\s+se[çc][ãa]o|cross.?section", _re.IGNORECASE)


def is_nonsense_item(description):
    """Item-ARTEFATO que não é quantitativo real: 'área de seção transversal' de
    parede = a hachura da ESPESSURA da parede virou item de m². Ninguém compra
    'seção transversal' — é lixo de extração. Caso cliente-24 (projeto drywall)."""
    if not description:
        return False
    return bool(_NONSENSE_PAT.search(description))


_TYPE_CODE_PAT = _re.compile(r"\b(DRY|DW|DIV|PAR|PV)[\s\-]?(\d{1,3})\b", _re.IGNORECASE)


def extract_type_code(description):
    """Extrai código de TIPO de divisória/parede (DRY 07, DW-12, DIV 03...) pra
    consolidar o MESMO tipo que aparece em várias pranchas. None se não houver.
    Em projeto multi-prancha de drywall, o mesmo tipo se fragmenta em dezenas de
    linhas (caso cliente-24: 191 itens, 156 zerados)."""
    if not description:
        return None
    m = _TYPE_CODE_PAT.search(description)
    if not m:
        return None
    return f"{m.group(1).upper()} {m.group(2)}"


# ── Honestidade de área: superfície de piso x item pontual/linear/localizado ────
# Usado por _apply_area_honesty (main.py): num PDF SEM cota, quando o cliente INFORMA
# a área total, só os itens que REALMENTE cobrem o piso/forro inteiro herdam essa
# área. Contagem (interruptor, ponto), faixa/demarcação e cômodo específico (banheiro,
# cabine) NÃO — senão a área do projeto vira "quantidade" de coisa que não cobre o
# chão. Bug LAAV 27/07: cliente informou 335,4 m² e 17 itens herdaram a mesma
# metragem, vários absurdos (interruptor = 335 m², faixa de 5 cm = 335 m²).

# Unidades que a IA de Vision às vezes CHUTA num PDF sem cota (tratadas como "medida").
AREA_UNITS_HONESTY = {"m²", "m2", "m", "ml", "m³", "m3", "mts", "m2.", "m²."}
# Subconjunto: m² de superfície — candidato a receber a área INFORMADA.
FLOOR_M2_UNITS = {"m²", "m2", "m2.", "m²."}
# Subconjunto: COMPRIMENTO. Está dentro de AREA_UNITS_HONESTY (a peneira de
# honestidade vale igual pra metro linear chutado), mas NÃO é área — e a
# mensagem que o cliente recebe quando a linha é zerada precisa saber a
# diferença. 🩸 01/09/2026: 25 itens lineares do job 144c1f04 (rodapé, soleira,
# tubulação frigorígena, perfil de LED) saíram com "Área NÃO medida ... informe
# a área no upload" — substantivo errado e conselho que não resolve nada pra
# quem precisa de METRO.
# 🪤 NÃO chamar isto de LINEAR_UNITS: esse nome JÁ EXISTE mais abaixo (linha
# ~439) e é uma coisa diferente — uma tupla que inclui m², m2, m³ e m3, usada
# pela normalização de unidade. Eu tropecei nisso hoje: defini LINEAR_UNITS
# aqui, o de baixo sobrescreveu calado (mesmo módulo, quem vem depois vence), e
# item de m² passou a receber a frase de comprimento. Quem pegou foi o CONTROLE
# do teste — o que testa o caminho que estava CERTO.
UNIDADES_SO_COMPRIMENTO = {"ml", "m"}
# Superfícies HORIZONTAIS que escalam com a área de piso (o item É a superfície).
# "impermeabiliz" saiu daqui de propósito: impermeabilização é sempre localizada
# (área molhada/banheiro/laje técnica) — se for de laje, o "laje" abaixo já pega.
FLOOR_AREA_KW = ("piso", "contrapiso", "forro", "laje", "regulariz", "teto")
# Bloqueia itens que MENCIONAM piso/forro mas NÃO cobrem a área toda:
#  - contagem/pontual (a palavra "piso" é só a altura, ex "H=1,10m do piso acabado"):
#    ponto, interruptor, tomada, luminária, ralo, spot, arandela
#  - linear/faixa: faixa, demarcação, vaga, rodapé
#  - cômodo/área específica: parede, azulejo, banheiro, wc, vestiário, sanitário,
#    área molhada, cabine, nicho
FLOOR_AREA_BLOCK_KW = (
    "rodap", "parede", "azulej", "meia parede",
    "ponto", "interruptor", "tomada", "luminár", "ralo", "spot", "arandela",
    "faixa", "demarca", "vaga",
    "banheiro", "wc", "vestiár", "sanitár", "molhad", "cabine", "nicho",
    # posicionado por ALTURA ("a 1,00m do piso") ou móvel/aparelho que menciona
    # piso de raspão — pego no teste real do LAAV (bancada, bebedouro). "m do piso"
    # (não "h=") pra não bloquear contrapiso com espessura tipo "H=5cm".
    "m do piso", "bancada", "balcão", "balcao", "bebedouro", "purificador",
)

# 🩸 31/08/2026 (caso cliente-14, job f271473f): "Rasgo em laje de concreto armado
# para implantação de nova escada" herdou a ÁREA TOTAL informada pelo cliente e
# saiu com 400 m² — um vão de escada caracol. São palavras do ATO de intervenção
# parcial: o item MENCIONA laje/piso, mas cobre um recorte, não a superfície.
# 🪤 NÃO acrescentar "escada" nem "corte": `is_floor_surface("Piso da escada em
# granito")` é True e ISSO ESTÁ CERTO — piso de escada é superfície. Bloquear o
# OBJETO derrubaria o caso legítimo; bloqueia-se o ATO.
#
# 🚨 31/08, AUDITORIA DO MESMO DIA: estas palavras nasceram DENTRO de
# FLOOR_AREA_BLOCK_KW, e essa lista é compartilhada por três ramos da
# honestidade — dois que CRIAM número e um que PRESERVA medição nossa. O
# resultado foi apagar dado medido: o item real do job eva97d1d (cliente-41,
# 26/08) "Remoção de revestimento cerâmico existente em piso", 13,60 m²
# MEDIDOS da geometria do PDF, passou a sair ZERADO — e com a linha dizendo as
# duas coisas ao mesmo tempo ("Medido da GEOMETRIA do PDF" + "Área NÃO
# medida"), que é exatamente a frase falsa que o conserto de 26/08 nasceu pra
# matar. 1 dos 16 itens que aquele ramo já salvou na história.
# 🔑 A REGRA: bloquear o ato de intervenção só vale onde a gente vai INVENTAR
# um número a partir de uma declaração (área informada pelo cliente, medição da
# prancha). Onde já existe medição NOSSA, um "rasgo" de 13,6 m² medidos é
# 13,6 m² — a palavra na descrição não desmente a régua.
FLOOR_ATO_PARCIAL_KW = (
    "rasgo", "abertura", "vão", "vao", "furo", "recorte", "demoli", "remoç",
    "remoc", "shaft",
)


def is_floor_surface(desc):
    """True se a descrição é uma SUPERFÍCIE horizontal que cobre ~a área toda
    (piso/forro/laje/teto) — não um item pontual, linear ou de cômodo específico.
    Heurística por palavra-chave; a medição real só vem da geometria do CAD.
    Ver _apply_area_honesty em main.py e os testes em test_engine_rules.py."""
    d = (desc or "").lower()
    return (any(k in d for k in FLOOR_AREA_KW)
            and not any(b in d for b in FLOOR_AREA_BLOCK_KW))


def is_floor_surface_para_criar(desc):
    """Como `is_floor_surface`, MAIS a peneira do ato de intervenção parcial.

    Use esta onde o motor vai ESCREVER um número que não existia — a área que o
    cliente declarou, ou a medição da prancha atribuída a um item zerado. Um
    "rasgo em laje" não recebe a área do pavimento.

    🚫 NÃO use onde o número JÁ EXISTE e só está sendo preservado: ali a palavra
    na descrição não desmente uma medição nossa, e bloquear APAGA dado (ver o
    comentário de FLOOR_ATO_PARCIAL_KW acima).
    """
    d = (desc or "").lower()
    return is_floor_surface(d) and not any(b in d for b in FLOOR_ATO_PARCIAL_KW)


# 🩸 24/12/2026 (job f91197e7 — planta de fôrma em PDF, enviada como estrutura):
# a única linha com número foi a de fôrma de laje, e o número era a soma das
# regiões fechadas da prancha (o passo 7 de `_apply_area_honesty`), porque
# "laje" está em FLOOR_AREA_KW. A observação saiu "Área dos ambientes MEDIDOS"
# numa prancha que não tem ambiente, e o cliente escreveu no chat que achou
# pouco. 📏 90 dias: 10 linhas em 8 projetos de cliente (9 delas em estrutura);
# 6 são fôrma de laje + viga + pilar, de borda ou de escada — área de piso não
# é a medida de nenhuma dessas.
# 🛑 Quem decide é FORMA_NAO_RECEBE_AREA_DE_AMBIENTE, que NASCE DESLIGADA.
_RE_FORMA_COM_ACENTO = _re.compile(r"\bfôrmas?\b", _re.IGNORECASE)
_RE_FORMA_NO_COMECO = _re.compile(r"^\W*(?:des)?formas?\b", _re.IGNORECASE)
_RE_FORMA_DO_CONCRETO = _re.compile(
    r"\b(?:des)?formas?\s+(?:(?:de|em|para|p/|da|das|do|dos)\s+)?"
    r"(?:madeira|compensad|chapa|tabua|metalic|plastificad|resinad|laje|viga"
    r"|pilar|concreto|borda|fundo|lateral|estrutur|escada|sapata|bloco)",
    _re.IGNORECASE)


def linha_de_forma(desc) -> bool:
    """A linha é de FÔRMA — o molde do concreto?

    "Fôrma", com acento, só quer dizer isso. "Forma", sem acento, também é
    "de forma que" e "em forma de L": só vale quando abre a descrição ou quando
    vem seguida do material ou da peça ("forma de madeira", "forma para laje").
    "Plataforma" e "conforme" não casam: a palavra tem de estar inteira."""
    d = str(desc or "")
    if _RE_FORMA_COM_ACENTO.search(d):
        return True
    sem = _sem_acento(d)
    return bool(_RE_FORMA_NO_COMECO.search(sem) or _RE_FORMA_DO_CONCRETO.search(sem))


# 🩸 05/11/2026 (job 071d0e56, casa em PDF): os pisos vieram das etiquetas da
# planta ("SUÍTE A=14,20m²") e 8 ficaram; "BWC SUÍTE A=3,37m²" e "BWC SOCIAL
# A=3,64m²" saíram ZERADOS só porque "bwc" contém "wc". As palavras de CÔMODO
# de FLOOR_AREA_BLOCK_KW existem pra não dar a área do imóvel inteiro a um item
# de banheiro; não desmentem a área que a planta ESCREVEU pro próprio cômodo.
# 📏 60 dias: ~35 pisos/forros de banheiro com "A=" na linha, em 14 projetos.
FLOOR_COMODO_KW = ("banheiro", "wc", "vestiár", "sanitár", "molhad", "cabine", "nicho")
_RE_ETIQUETA_A = _re.compile(
    r"(?<![\w])A\s*=\s*(\d{1,4}(?:[.,]\d{1,2})?)\s*m(?:²|2)", _re.IGNORECASE)


def piso_de_comodo_com_etiqueta(desc, obs, q) -> bool:
    """Piso/forro de um cômodo (banheiro, WC…) cujo número É a área escrita na
    etiqueta da planta ("A=3,37m²"), na descrição ou na observação.

    Só quando a palavra de cômodo foi o ÚNICO motivo de `is_floor_surface` dizer
    não: "parede de banheiro", "rodapé do WC", "ponto no sanitário" seguem fora.
    E o número tem de ser o da etiqueta — "6 banheiros × A=3,48" com 22,72 não é."""
    d = (desc or "").lower()
    if is_floor_surface(d) or not any(k in d for k in FLOOR_AREA_KW):
        return False
    barram = [b for b in FLOOR_AREA_BLOCK_KW if b in d]
    if not barram or any(b not in FLOOR_COMODO_KW for b in barram):
        return False
    try:
        qf = float(q)
    except (TypeError, ValueError):
        return False
    if qf <= 0:
        return False
    for m in _RE_ETIQUETA_A.finditer("%s %s" % (desc or "", obs or "")):
        if abs(float(m.group(1).replace(",", ".")) - qf) < 0.005:
            return True
    return False


# 🩸 03/11/2026 (job e21652dc): a cliente confirmou 118,74 m² e a área total foi
# pra "Piso do elevador social", cuja observação dizia 18,74 m² (3 cabines). Em
# 90 dias, das 8 linhas que receberam a área informada, essa, o deck e o forro de
# madeira que NÓS tínhamos deixado em branco de propósito, e o isolamento de dutos
# "entre-forro" não eram a superfície do imóvel. Recusar devolve a linha vazia.
_NAO_E_SUPERFICIE_DO_IMOVEL = ("duto", "entre-forro", "entreforro", "entre forro")
MARCA_EM_BRANCO_DE_PROPOSITO = "Deixamos esta linha EM BRANCO de propósito"
_RE_AREA_DA_PROPRIA_LINHA = _re.compile(
    r"(\d{1,3}(?:\.\d{3})+,\d{1,2}|\d+(?:[.,]\d{1,2})?)\s*m(?:²|2)(?!\w)",
    _re.IGNORECASE)


def _numero_br(txt):
    t = str(txt)
    if "," in t:
        t = t.replace(".", "").replace(",", ".")
    return float(t)


# 🩸 17/11/2026 — medido no banco (90 dias, PDF): 112 linhas de piso em 36
# projetos saíram em branco com a observação dizendo que LEU a área do ambiente
# na planta ("Área lida diretamente da planta: 'WC 02 A=3,77m²'", "Área
# confirmada no quadro de ambientes: A: 9,26 m²"); 76 são de banheiro/WC. O ramo
# da medição vetorial só segura esse número quando a prancha foi medida e ele
# cabe nela; sem medição, zera. A prova que existe em todo PDF com camada de
# texto é outra: o número está ESCRITO no texto da própria prancha.
# 🔑 Aqui só se decide se a linha CITA a própria quantidade como área de UM
# ambiente. A prova (o número no texto da prancha) é de quem chama.
# 🪤 Não vale o número que é resultado de conta ("3,76 m² × 4 = 15,04"), o que
# vem como estimativa ("≈ 12 m²") nem o de resumo (área total, construída, do
# terreno, do pavimento): esses seguem em branco.
MARCA_AREA_DA_ETIQUETA = "📝 Área do ambiente escrita na planta"
_ETIQUETA_E_RESUMO = ("total", "constru", "privativ", "terreno", "lote", "util", "comput",
                      "pavimento", "soma", "permeav", "projec", "ocupa", "edific", "imovel")
#: o que vem logo ANTES do número e o desmente como etiqueta: ele é RESULTADO
#: ("… × 4 unidades = 15,04": o "=" depois de número, unidade ou parêntese; na
#: etiqueta "A=3,77" o "=" vem depois de letra), é FATOR ("4 × 3,20"), é parcela
#: ("… + 8,40") ou é estimativa ("≈ 12", "aprox. 12").
#: 🪤 Não procura "x" solto no trecho: "Porcelanato 90×90 cm — WC A=3,77 m²" é
#: medida da peça, e a etiqueta vale.
_RE_ETIQUETA_CONTA_ANTES = _re.compile(
    r"(?:\d|m²|m2|\)|unidades?|\bun\.?)\s*=\s*[~≈]?\s*$"
    r"|[x×*+]\s*[~≈]?\s*$|[~≈]\s*$|aprox\w*\.?\s*(?:de\s*)?$|estimad\w*\s*(?:em|de)?\s*:?\s*$")
_RE_ETIQUETA_CONTA_DEPOIS = _re.compile(
    r"^\s*\)?\s*(?:[x×*]\s*[~≈]?\s*\d|\+|cada\b|por\s+unidade|/\s*un)")
# 🩸 06/12/2026 — lido o log da chave (18/11 a 03/12, 12 linhas em 5 projetos de
# cliente): 3 não eram área de UM ambiente. Duas tinham "Área total do subsolo
# conforme indicado na prancha (ÁREA = 591,00 M²)" / "Área total do estacionamento
# explícita na planta: 'ÁREA= 1.354,29M²'" — o "total" ficava a mais de 45
# caracteres do número. A palavra de resumo vale na FRASE inteira do número.
# A terceira ("ÁREA = 1.883,00 m²", sem "total") era o pavimento inteiro, e quem
# dizia isso era OUTRA linha do projeto ("área total 1883 m² menos…"): por isso
# `areas_de_resumo_citadas`, que quem chama junta do projeto todo.
# 🪤 "regulariz" de FLOOR_AREA_KW pegava "regularização do fundo de escavação", e
# "laje" pegava impermeabilização: serviço que não é acabamento do ambiente.
_ETIQUETA_NAO_E_ACABAMENTO = ("impermeabiliz", "escava")
_RE_ETIQUETA_FIM_DE_FRASE = _re.compile(r"\.\s|;\s|\s\|\s|\n")
_ETIQUETA_FRASE_MAX = 160
_RE_ETIQUETA_TOTAL_NA_FRASE = _re.compile(
    r"\b(?:area|metragem)\s+total\b|\btotal\s+d[aeo]s?\b")


def _frase_antes(texto, pos):
    """Do começo da frase em que `pos` está até `pos` (no máximo 160 caracteres)."""
    ini = max(0, pos - _ETIQUETA_FRASE_MAX)
    trecho = texto[ini:pos]
    fim = None
    for fim in _RE_ETIQUETA_FIM_DE_FRASE.finditer(trecho):
        pass
    return trecho[fim.end():] if fim else trecho


def _numero_e_de_resumo(texto, pos):
    """O número que começa em `pos` é área de resumo? Palavra de resumo nos 45
    caracteres antes dele, ou "área total"/"total do…" em qualquer ponto da frase.
    🪤 Na frase inteira só vale a expressão: "total" solto pegaria "totalmente",
    e "pavimento" pegaria "Piso do pavimento térreo — Sala (11,27 m²)"."""
    antes = _sem_acento(texto[max(0, pos - 45):pos]).lower()
    if any(w in antes for w in _ETIQUETA_E_RESUMO):
        return True
    return bool(_RE_ETIQUETA_TOTAL_NA_FRASE.search(
        _sem_acento(_frase_antes(texto, pos)).lower()))


def areas_de_resumo_citadas(desc, obs):
    """Centésimos de toda área em m² que esta linha cita como RESUMO (área total,
    construída, do pavimento…). Serve pra recusar, em outra linha do mesmo
    projeto, o mesmo número vestido de etiqueta de ambiente."""
    texto = "%s | %s" % (desc or "", obs or "")
    achados = set()
    for m in _RE_AREA_DA_PROPRIA_LINHA.finditer(texto):
        if _numero_e_de_resumo(texto, m.start()):
            try:
                achados.add(int(round(_numero_br(m.group(1)) * 100)))
            except ValueError:
                continue
    return achados


def area_da_etiqueta_na_linha(desc, obs, q):
    """A quantidade desta linha de piso/forro/contrapiso é a área de UM ambiente,
    citada na própria linha ("WC 02 A=3,77m²", "Área indicada na planta: 10,53
    m²")? Devolve o trecho citado, ou None.

    Só superfície horizontal (`FLOOR_AREA_KW`); palavra de cômodo (banheiro, WC)
    não barra, as outras de `FLOOR_AREA_BLOCK_KW` (rodapé, parede, ponto…) barram.
    """
    d = str(desc or "").lower()
    if not any(k in d for k in FLOOR_AREA_KW):
        return None
    if any(b in d and b not in FLOOR_COMODO_KW for b in FLOOR_AREA_BLOCK_KW):
        return None
    if any(b in d for b in _ETIQUETA_NAO_E_ACABAMENTO):
        return None
    try:
        qf = float(q)
    except (TypeError, ValueError):
        return None
    if qf < 1.0:
        return None
    texto = "%s | %s" % (desc or "", obs or "")
    for m in _RE_AREA_DA_PROPRIA_LINHA.finditer(texto):
        try:
            if abs(_numero_br(m.group(1)) - qf) >= 0.005:
                continue
        except ValueError:
            continue
        antes = _sem_acento(texto[max(0, m.start() - 45):m.start()]).lower()
        if _numero_e_de_resumo(texto, m.start()):
            continue
        if _RE_ETIQUETA_CONTA_ANTES.search(antes):
            continue
        if _RE_ETIQUETA_CONTA_DEPOIS.search(texto[m.end():m.end() + 25].lower()):
            continue
        ini = max(0, m.start() - 30)
        if ini > 0 and not texto[ini - 1].isspace():
            # 🩸 18/11 (1ª avaliação): a frase saía "'ro de ambientes da planta:
            # A: 20,37 m²'" — o corte caía no meio da palavra. Começa na próxima.
            esp = texto.find(" ", ini, m.start())
            ini = esp + 1 if esp >= 0 else m.start()
        return " ".join(texto[ini:m.end()].split()).strip(" |'\"«»:—-(")
    return None


def area_informada_nao_e_desta_linha(descricao, observacao, total) -> str:
    """Por que a área TOTAL informada não pode ir pra esta linha ('' se pode)."""
    d = str(descricao or "").lower()
    o = str(observacao or "")
    if MARCA_EM_BRANCO_DE_PROPOSITO in o:
        return "em branco de propósito"
    if any(k in d for k in _NAO_E_SUPERFICIE_DO_IMOVEL):
        return "não é a superfície do imóvel"
    try:
        teto = 0.9 * float(total or 0)
    except (TypeError, ValueError):
        return ""
    for texto in (d, o):
        for m in _RE_AREA_DA_PROPRIA_LINHA.finditer(texto):
            try:
                v = _numero_br(m.group(1))
            except ValueError:
                continue
            if 0 < v < teto:
                return "a linha diz o próprio tamanho (%s m²)" % m.group(1)
    return ""


# ── A conta que ficou na observação da linha em branco (15/12/2026) ─────────
# 🩸 15/12/2026 (job f16acc83): a alvenaria e o reboco saíram em branco, mas a
# observação trazia a conta pronta a partir de "194,0m de paredes medido
# vetorialmente". Quem revisou copiou os dois resultados pra coluna de
# quantidade. O comprimento era o do terreno inteiro (muro incluído), não o da
# casa: o motor tinha recusado publicar, e a frase da leitura seguiu na linha.
# 📏 90 dias: 25 linhas em 18 projetos citam a medição vetorial na observação;
# 20 delas em branco.
# 🚫 SÓ CONTA. Não muda linha nenhuma: é o alcance, antes de qualquer regra.
_RE_CONTA_COM_RESULTADO = _re.compile(
    r"(?:=|≈|\badotad[oa]s?\b)\s*~?\s*[0-9]{1,3}(?:\.[0-9]{3})*(?:[.,][0-9]+)?"
    r"\s*(?:m²|m2|ml|m)\b", _re.IGNORECASE)
_UNIDADES_DE_MEDIDA_CONTINUA = ("m²", "m2", "m", "ml")


def conta_em_linha_em_branco(observacao, unidade, quantidade) -> str:
    """O que a observação de uma linha EM BRANCO de área ou comprimento oferece
    pra ser copiado: 'vetor' (cita a medição vetorial com número), 'conta' (traz
    o resultado de uma conta) ou '' (nada, ou a linha não está em branco)."""
    try:
        if float(quantidade or 0) > 0:
            return ""
    except (TypeError, ValueError):
        return ""
    if str(unidade or "").strip().lower() not in _UNIDADES_DE_MEDIDA_CONTINUA:
        return ""
    o = str(observacao or "")
    if "vetorial" in o.lower() and _RX_NUM_COM_UNIDADE.search(o):
        return "vetor"
    if _RE_CONTA_COM_RESULTADO.search(o):
        return "conta"
    return ""


def contas_em_linhas_em_branco(itens) -> dict:
    """Retrato das linhas em branco de área e comprimento cuja observação traz
    número pronto. `com_conta` inclui as de `cita_vetor`."""
    r = {"brancas": 0, "com_conta": 0, "cita_vetor": 0, "exemplos": []}
    for it in (itens or []):
        un = str(getattr(it, "unit", "") or "").strip().lower()
        try:
            q = float(getattr(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        if q > 0 or un not in _UNIDADES_DE_MEDIDA_CONTINUA:
            continue
        r["brancas"] += 1
        tipo = conta_em_linha_em_branco(getattr(it, "observations", ""), un, q)
        if not tipo:
            continue
        r["com_conta"] += 1
        if tipo == "vetor":
            r["cita_vetor"] += 1
        if len(r["exemplos"]) < 4:
            r["exemplos"].append("%s (%s)" % (
                str(getattr(it, "description", "") or "")[:40], tipo))
    return r


# ── Camada de base × ACABAMENTO (16/09/2026) ────────────────────────────────
# O passo 7 do `_apply_area_honesty` dá a área medida da prancha pra UMA linha
# zerada de cada família (piso, forro). A pergunta que faltava: quando OUTRA
# linha da mesma prancha e da mesma família já tem número, a vaga está ocupada?
#
# ✅ DECIDIDO (Pedro, 15/09): CAMADA NÃO OCUPA A VAGA. Contrapiso com número não
# impede o piso de acabamento vazio de receber a área — os dois cobrem o mesmo
# chão, um embaixo do outro, e camada é a forma MAIS COMUM no banco (desde
# 01/08: piso 16 grupos em 11 jobs, forro 8 em 6). Quem ocupa é só OUTRO
# ACABAMENTO do mesmo tipo: dois pisos de acabamento, dois forros. Aí a linha
# vazia fica em branco COM aviso — porque ali a área da prancha já foi falada.
#
# 🪤 A lista é NEGATIVA de propósito. Classificar errado como "camada" devolve o
# comportamento de hoje (a linha vazia recebe a área, estimada); classificar
# errado como "acabamento" APAGA um preenchimento que hoje acontece. Na dúvida,
# camada. Por isso pintura/massa/verniz entram aqui: "pintura epóxi de piso" é
# acabamento na vida real, mas tratá-la como camada não muda nada do que já sai.
# 🩸 16/09, revisão adversarial: a 1ª lista deixava "LAJE" passar como
# acabamento — e laje é a base por definição. "Laje de cobertura 120 m²" tomava
# a vaga do piso vazio da mesma prancha, que é o "camada ocupando" que a decisão
# proíbe. Junto vieram dois nomes de mercado que a lista não previa: "argamassa
# COLANTE AC-III" (a lista só tinha "de assentamento") e "manta ACÚSTICA" (só
# tinha asfáltica). Por isso as três entradas ficaram curtas: laje, argamassa,
# manta. E "tátil", que é acabamento de faixa — cobre 8 m² de 102, não a vaga.
CAMADA_DE_BASE_KW = (
    "contrapiso", "contra-piso", "contra piso", "regulariza", "lastro",
    "impermeabiliz", "nivelamento", "preparo de base", "camada de", "berço",
    "berco", "argamassa", "manta", "laje", "isolamento", "barreira de vapor",
    "pintura", "massa corrida", "massa pva", "emassamento", "selador",
    "fundo preparador", "textura", "verniz", "tátil", "tatil",
)


def e_acabamento_de_superficie(desc):
    """True quando a linha É o acabamento da superfície — o piso que se pisa, o
    forro que se vê —, e não a camada que vai embaixo nem a pintura que vai em
    cima.

    Usada pra decidir quem OCUPA a vaga do passo 7. Só acabamento ocupa.
    """
    d = (desc or "").lower()
    if any(k in d for k in CAMADA_DE_BASE_KW):
        return False
    return is_floor_surface_para_criar(d)


# ── Coerência de unidade: item CONTÁVEL não sai em metro/m² ──────────────────
# Caso cliente-40 (visto em 01/08/2026, job ed655532): "Condulete de dados —
# 155,6 ml — CONFIRMADO". Condulete é caixa: conta-se em unidade. O motor mediu
# 155,6 m de infra linear (fix do cliente-73) e a IA pendurou os metros na linha
# ERRADA — o condulete virou falso-medido e o eletroduto ficou zerado.
# A regra só REBAIXA (confirmado → estimado) e anota; nunca apaga nem move
# quantidade — mover seria adivinhar a qual linha os metros pertencem.

COUNTABLE_KW = (
    "condulete", "caixa de passagem", "caixa de piso", "caixa 4x2", "caixa 4x4",
    "tomada", "interruptor", "ponto de dados", "ponto de rede", "ponto de tv",
    "ponto de multimídia", "ponto de multimidia", "rack", "patch panel",
    "luminária", "luminaria", "spot", "arandela", "quadro de distribuição",
    "quadro de distribuicao", "disjuntor",
)

LINEAR_UNITS = ("m", "ml", "m linear", "metro", "metros", "m²", "m2", "m³", "m3")


def is_unit_mismatch_countable(desc, unit):
    """True se a descrição é de item CONTÁVEL (caixa/ponto/aparelho) mas a
    unidade veio linear/de área — quantidade não pode ser medição desse item.

    Cuidado deliberado: "eletroduto", "eletrocalha", "cabeamento" NÃO estão na
    lista — esses são lineares de verdade. A regra pega só o que jamais deveria
    sair em metros."""
    d = (desc or "").lower()
    u = (unit or "").strip().lower().replace("²", "2").replace("³", "3")
    if u not in LINEAR_UNITS:
        return False
    return any(k in d for k in COUNTABLE_KW)


# ── O motor mediu, escreveu na observação, e a linha saiu errada ─────────────
# Caso cliente-70 (03/08/2026, job 2f9f81c2 — projeto de incêndio, 112 MB):
#   "Tubulação de hidrantes"  → unidade m²  · qtd 12.642,38 · obs: "= 12.642,38 m"
#   "Tubulação de sprinklers" → unidade un  · qtd 0         · obs: "= 28.714,56 m"
#   "Conexões RetFire"        → unidade un  · qtd 0         · obs: "= 295,04 m"
# No MESMO projeto, 3 itens iguais saíram certos em `ml`. Ou seja: a extração
# mediu bem; quem erra é o rótulo que a IA pendura na linha.
#
# 12.642,38 **m²** de tubulação de aço é número absurdo que, se passar, vira
# erro caro no orçamento. E entregar 0 tendo medido 28,7 km é
# `feedback_evidencia_nao_sobrevive` na veia — o dado existe, escrito ali do lado.
#
# 🔒 A regra é CONSERVADORA de propósito. Só age quando a medida está na
# observação DO PRÓPRIO ITEM (não move nada entre linhas — essa é a diferença
# em relação ao caso cliente-40 acima, onde mover seria adivinhar) e só em dois
# casos sem ambiguidade:
#   1. quantidade == medida, mas a unidade não é de comprimento → só o rótulo
#      está errado; corrige a unidade e mantém tudo o mais.
#   2. quantidade 0/vazia, havendo medida → a medição foi descartada; recupera
#      o número e **rebaixa pra estimado**, nunca pra confirmado (soma de layer
#      pode contar linha a mais; quem valida é o cliente — regra dura nº1).
# Fora desses dois casos NÃO mexe: quantidade diferente da medida pode ser uma
# conta legítima (comprimento × largura, desconto de trecho...).

LENGTH_UNITS_OK = {"m", "ml", "metro", "metros", "m linear", "mts"}

# "= 12.642,38 m" / "= 295,04m" / "= 1.285,22 metros" — exige o 'm' isolado,
# então m² e m³ NÃO casam (senão a regra "corrigiria" uma área de verdade).
# 🪤 O vão entre "comprimento total" e o "=" NÃO pode atravessar frase. Com
# `[^=]{0,80}` a regra pescou a altura de um corrimão: a observação dizia
# "Comprimento total não calculado — confirmar com projeto. Texto ARQ_CAIXILHOS:
# 'CORRIMO-h=1,00m'", e ela pulou até o "=" da frase SEGUINTE e leu 1,00 m como
# se fosse o comprimento do guarda-corpo. Proibir '.' e '|' no vão prende a
# leitura na mesma frase — que é a única em que o "=" se refere ao comprimento.
_RE_COMPRIMENTO = _re.compile(
    r"comprimento\s+total[^=.|]{0,60}?=\s*"
    r"(\d{1,3}(?:\.\d{3})*(?:,\d+)?|\d+(?:[.,]\d+)?)\s*"
    r"(?:m|metros?|ml)\b(?![²³23])",
    _re.IGNORECASE)

# ─────────────────────────────────────────────────────────────────────────────
# 🚨 O número citado nem sempre É a resposta — muitas vezes é a BASE DE CÁLCULO.
#
# Achado em 03/08/2026 varrendo as linhas zeradas reais. Nestes 4 casos a regra
# original preencheria um número ERRADO, que é pior que deixar vazio:
#
#   "Derivado do comprimento total de paredes (layer A-WALL = 722,39 ml).
#    Quantidade de guia = 2 × comprimento linear"     → certo é 1444,78, não 722,39
#   "Comprimento por tipo não disponível"             → 965,77 é a soma de TODOS
#                                                        os tipos; a linha é UM tipo
#   "Comprimento de juntas estimado A PARTIR DO
#    comprimento total de paredes"                    → fita não mede o mesmo que parede
#   "Área de pintura não calculável ... o comprimento
#    total de paredes = ..."                          → área precisa de pé-direito
#
# Quando a própria observação diz que o número é ponto de partida, a regra sai
# de fininho. Vazio o cliente preenche; errado ele compra errado — e é a tese que
# a gente publica ("planilha honesta e incompleta é melhor que completa e errada").
_RE_BASE_DE_CALCULO = _re.compile(
    r"deriv[ao]d[ao]\s+d|"
    r"estimad[ao]\s+a\s+partir|"
    r"calculad[ao]\s+a\s+partir|"
    r"proporcional\s+a|"          # "perfis proporcional ao comprimento de paredes"
    r"sem\s+discrimina|"          # "sem discriminação de comprimento por seção"
    r"n[ãa]o\s+calcul[áa]vel|"
    r"n[ãa]o\s+[ée]\s+poss[íi]vel\s+(?:separar|discriminar|dividir)|"
    r"por\s+tipo\s+n[ãa]o\s+(?:dispon[íi]vel|discriminad|segregad)|"
    r"n[ãa]o\s+(?:segregad|discriminad)[ao]\s+(?:no|por)|"
    r"inclui\s+todos\s+os\s+tipos|"
    r"m[úu]ltiplas\s+vistas|"
    # 🚨 Termos do caso REAL que passou reto (cliente-06@, 05/08): a
    # observação avisava "inclui faces duplas ... e possíveis duplicações
    # ... dividir por 2" e a regra gravou 1960,75 ml assim mesmo. Quando o
    # próprio texto diz que o número está dobrado ou somado de mais, ele não
    # é a quantidade da linha.
    r"faces?\s+dupla|"
    r"duplica[çc]|"
    r"dividir\s+por\s*\d|"
    r"ambos\s+os\s+pavimentos|"
    r"todos\s+os\s+pavimentos|"
    r"soma\s+de\s+todas\s+as\s+linhas|"
    r"multiplicar\s+pel|"
    r"sem\s+p[ée][-\s]?direito",
    _re.IGNORECASE)


def medida_e_base_de_calculo(obs):
    """True quando a observação diz que o número citado é PONTO DE PARTIDA
    (derivação, soma de vários tipos, falta de pé-direito) e não a quantidade
    daquela linha. Nesse caso não se recupera nada."""
    return bool(obs) and bool(_RE_BASE_DE_CALCULO.search(str(obs)))


#: A ORAÇÃO DA FONTE: de "Fonte:" até o primeiro ponto final.
#: 🪤 O recorte é o conserto de um erro meu. A palavra "soma" solta aparece
#: quase sempre em RESSALVA, não como procedência — medido no acervo:
#:   "Verificar sobreposição com demais layers antes de somar ao total."
#:   "...não somado para evitar dupla contagem"
#: Essas são contagens diretas, e rebaixá-las seria roubar selo legítimo.
#: Dentro da oração da fonte, a mesma palavra é a procedência.
_RE_ORACAO_DA_FONTE = _re.compile(r"[Ff]onte\s*:[^.]{0,200}")
_RE_PALAVRA_DE_SOMA = _re.compile(r"\bsoma\w*\b|somat[óo]rio", _re.IGNORECASE)

#: 🪤 A palavra de soma NEGADA não é procedência — é ressalva. Medido no acervo:
#: "não somado para evitar dupla contagem", "verificar sobreposição antes de
#: somar", "os blocos de corte não somam ao total". Todas são contagem DIRETA,
#: e rebaixá-las seria roubar selo legítimo.
_RE_NEGACAO = _re.compile(r"\b(?:n[ãa]o|sem|evitar|antes\s+de)\b[^.]{0,22}$",
                          _re.IGNORECASE)

#: Um "+" com número dos DOIS lados, tolerando só unidade/rótulo curto no meio
#: ("2 un) + tipo 2", "18,65 + 20,10", "(40+10", "544699(4) + 547524(3)").
_RE_PARCELA_ESQ = _re.compile(r"\d[\s\w²º°)\-]{0,8}$")
#: 🪤 O lado direito tolera aspas e pontuação de NOME DE BLOCO, e olha mais
#: longe: "…(1 un) + 'PORTA - PADRÃO-2100514-FACHADA'" é um caso REAL que estava
#: em `confirmado` e a janela curta deixava passar. Formato de observação tem
#: cauda longa — cada rodada de medição contra o acervo achou um jeito novo de o
#: modelo escrever a mesma soma.
_RE_PARCELA_DIR = _re.compile(r"[\s\w²º°()'\"\-]{0,20}\d")
#: 🪤 22/09/2026 — O "+" DE UMA FÓRMULA DE DIMENSÃO NÃO É SOMA DE PARCELAS.
#: "perímetro 2×(0,18+0,40) m × 3,20 m" e "fôrma por metro = 0,14 + 2×0,40"
#: são a conta que o orçamentista faria à mão, e as parcelas são LADOS DA MESMA
#: PEÇA — não itens contados. Esta régua rebaixava as duas: a geometria
#: elementar derrubava o próprio selo. Medido no job 64fa324b (1 DWG de
#: estrutura, pé-direito informado): 24 linhas COM número, ZERO medidas; o
#: pilar detectado por retângulo fechado caía pelo "+" do perímetro.
#: 🔑 O que separa fórmula de soma é a MULTIPLICAÇÃO COLADA no termo somado.
#: Sem ela, "ESTAR 18,65 + 20,10 + 12,30" e "tipo1=5 + tipo2=1" continuam
#: sendo soma de parcelas e continuam caindo — são o controle positivo.
_RE_TERMO_MULTIPLICADO = _re.compile(r"(?:\d\s*[×x*]|[×x*]\s*[\d(])")

#: "tomada 2P+T": nome de produto, não adição.
_RE_PRODUTO_P_MAIS_T = (_re.compile(r"\dP\s*$", _re.IGNORECASE),
                        _re.compile(r"\s*T\b", _re.IGNORECASE))
#: "(CA-50 + CA-60)": nome das CLASSES de aço, não adição — mesma família do
#: "2P+T". 🩸 26/09 (job 32a27efc): "Total geral declarado: 371,11 kg (CA-50 +
#: CA-60)" rebaixava a linha de CA-60 lida do resumo do aço.
_RE_CLASSE_DE_ACO = (_re.compile(r"CA-?\s*\d{2}\s*$", _re.IGNORECASE),
                     _re.compile(r"\s*CA-?\s*\d{2}\b", _re.IGNORECASE))

#: 🩸 26/09/2026 — A CONFERÊNCIA DO TOTAL NÃO É A FONTE. Job 32a27efc: cada
#: bitola lida do RESUMO DO AÇO saía laranja porque a IA conferia o total na
#: observação — "Total declarado: 255,93 kg (42,65 + 213,28 = 255,93 ✓)" —, e
#: a linha era a de 42,65. O número da linha é PARCELA de uma conta que fecha;
#: quem somou foi a conferência, não a linha. 📏 No acervo, 7 linhas (todas
#: deste job); as 208 contagens rebaixadas e as de m²/m têm a quantidade no
#: RESULTADO, ou palavras entre os números — e continuam caindo.
#: 🔑 Estreita de propósito: só conta puramente NUMÉRICA ("a + b = c" ou
#: "c = a + b"), que FECHA, e em que a linha é uma parcela e não o total.
#: "tipo 1 = 1 un + tipo 2 = 1 un = 2 un" não casa (há palavra colada no "+"),
#: senão o "2" de "tipo 2" passaria por parcela.
_NUM_CONF = r"\d(?:[\d.,]*\d)?"
_UN_CONF = r"(?:\s*(?:kg|m²|m2|m³|m3|ml|m|un)\b)?"
_RE_CONFERENCIA = _re.compile(
    r"(?P<parc>" + _NUM_CONF + r"(?:\s*\+\s*" + _NUM_CONF + r")+)" + _UN_CONF
    + r"\s*=\s*(?P<tot>" + _NUM_CONF + r")"
    r"|(?P<tot2>" + _NUM_CONF + r")" + _UN_CONF + r"\s*=\s*(?P<parc2>"
    + _NUM_CONF + r"(?:\s*\+\s*" + _NUM_CONF + r")+)",
    _re.IGNORECASE)


def _conferencias_do_total(texto, quantidade):
    """Trechos (ini, fim) de `texto` que CONFEREM um total do qual a
    quantidade da linha é só uma parcela. Ver _RE_CONFERENCIA."""
    try:
        q = float(quantidade)
    except (TypeError, ValueError):
        return []
    if q <= 0:
        return []
    trechos = []
    for m in _RE_CONFERENCIA.finditer(texto):
        parc = m.group("parc") or m.group("parc2")
        termos = [num_br_para_float(t) for t in _re.split(r"\s*\+\s*", parc)]
        total = num_br_para_float(m.group("tot") or m.group("tot2"))
        if total is None or any(t is None for t in termos):
            continue
        # 🪤 NÃO é redundante com a de baixo: com a tolerância de _bate, a linha
        # que É o total também "bate" com uma parcela que passe de 99,5% dele
        # ("1190 + 3 + 2 = 1195" na linha de 1195). A revisão pegou quando eu a
        # tirei — e a soma de verdade saía com selo.
        if _bate(q, total):
            continue                 # a linha É o total: somou, e cai
        if not any(_bate(q, t) for t in termos):
            continue                 # a linha nem é parcela desta conta
        if not _bate(sum(termos), total):
            continue                 # a conta não fecha: não é conferência
        trechos.append(m.span())
    return trechos
#: 🪤 Aqui havia uma exceção pra "cotas +792.63, +795.57" — e a SABOTAGEM provou
#: que ela era INALCANÇÁVEL: a vírgula colada antes do "+" já reprova no lado
#: ESQUERDO, que exige dígito seguido só de letra/espaço/parêntese. Código que
#: nunca roda não é cinto de segurança: é peso morto que engana quem lê depois.
#: Foi removida, e o caso das cotas segue coberto — com teste que prova.


# ── 06/12/2026 — O QUE A REGRA DA SOMA POUPA (chave SOMA_POUPA_NOME_E_CONVERSOR)
# Três rebaixamentos em que a linha NÃO somou nada, medidos nas 1.189 linhas
# com a marca de soma em 90 dias. Tudo aqui só roda quando quem chama passa
# `motivos` (uma lista): sem ela a regra é, byte a byte, a de antes.
#   · nome        — o "+" faz parte do NOME do bloco ('Tq02+ct25_p', 'TOMADA
#                   DUPLA 2P+T10A-250V…'): 7 linhas em 5 projetos;
#   · conferencia — a nota confere um total COM RÓTULO do qual a linha é só uma
#                   parcela ("9 (AXIS M3125-LVE) + 3 (axis2) = 12" na linha de
#                   9): 1 linha;
#   · conversor   — a palavra "soma" fala dos nomes que o CONVERSOR deu à mesma
#                   peça, e quem juntou foi o extrator ("[2 nomes do conversor,
#                   mesma peca]" na CONTAGEM DE BLOCOS): 60 linhas rebaixadas
#                   contra 246 com selo — sorteio de redação.
# 🔑 Só POUPA de um rebaixamento; nunca promove linha que chegou estimada.

#: nome entre aspas, casado da esquerda pra direita (as duas aspas do MESMO tipo)
_RE_NOME_ENTRE_ASPAS = _re.compile(r"'[^'\n]{1,160}'|\"[^\"\n]{1,160}\"")


def _mais_dentro_de_nome(texto: str, i: int, nomes) -> bool:
    """O "+" da posição `i` está COLADO dentro de um nome entre aspas?

    🪤 Colado e com LETRA de um dos lados — medido: "(6+6MM)" e "2+2+1+1 INSERTs"
    também aparecem perto de aspas e são conta; e "V751+V752" (ids de instância
    somados) fica FORA das aspas. Dígito dos dois lados continua sendo soma."""
    # 🪤 nome de verdade não começa nem termina em espaço: uma aspa solta antes
    # ("caixa d'água") desloca o par, e o "nome" vira o VÃO entre dois nomes.
    if not any(a < i < b - 1 and not texto[a + 1].isspace()
               and not texto[b - 2].isspace() for a, b in nomes):
        return False
    e, d = texto[i - 1:i], texto[i + 1:i + 2]
    if not (e.isalnum() and d.isalnum()):
        return False
    return e.isalpha() or d.isalpha()


#: parcela COM RÓTULO: "9 (AXIS M3125-LVE)", "4 un (1º pav)". 🪤 "tipo 1 (13) +
#: tipo 2 (5)" não casa: ali a parcela é o parêntese, e depois do "+" vem
#: palavra, não número. (Proibir rótulo começado por dígito não guardava nada —
#: a sabotagem provou — e barrava o "(1º pav)".)
_PARC_ROT = (r"(?<![\w,.(])" + _NUM_CONF + _UN_CONF
             + r"(?:\s*\([^()+=]{1,41}\))?")
_RE_CONFERENCIA_ROTULADA = _re.compile(
    r"(?P<parc>" + _PARC_ROT + r"(?:\s*\+\s*" + _PARC_ROT + r")+)"
    r"\s*=\s*(?P<tot>" + _NUM_CONF + r")", _re.IGNORECASE)


def _conferencias_rotuladas(texto, quantidade):
    """Como `_conferencias_do_total`, pra conta em que cada parcela pode levar
    um rótulo entre parênteses. As MESMAS três exigências: a linha não é o
    total, a linha é uma parcela, e a conta fecha."""
    try:
        q = float(quantidade)
    except (TypeError, ValueError):
        return []
    if q <= 0:
        return []
    trechos = []
    for m in _RE_CONFERENCIA_ROTULADA.finditer(texto):
        if "(" not in m.group("parc"):
            continue                 # sem rótulo: é a conferência numérica de cima
        termos = []
        for pedaco in _re.split(r"\s*\+\s*", m.group("parc")):
            n = _re.match(_NUM_CONF, pedaco.strip())
            termos.append(num_br_para_float(n.group(0)) if n else None)
        total = num_br_para_float(m.group("tot"))
        if total is None or any(t is None for t in termos):
            continue
        if _bate(q, total):
            continue                 # a linha É o total: somou, e cai
        if not any(_bate(q, t) for t in termos):
            continue
        if not _bate(sum(termos), total):
            continue
        trechos.append(m.span())
    return trechos


_RE_NOMES_DO_CONVERSOR = _re.compile(r"(\d+)\s+nomes?\s+d[oe]\s+conversor",
                                     _re.IGNORECASE)
#: toda contagem escrita na oração: "27 INSERTs", "8 un"
_RE_CONTAGEM_NA_ORACAO = _re.compile(r"(?<![\w,.])(\d+)\s*(?:un\b|INSERTs?\b)",
                                     _re.IGNORECASE)


def _soma_e_a_juncao_do_conversor(oracao, m, quantidade, grupos) -> bool:
    """A palavra de soma `m` fala dos N nomes que o conversor deu à MESMA peça —
    e a quantidade da linha é a contagem que o extrator imprimiu pra um grupo
    com esses N nomes?

    🍽️ Confere o INGREDIENTE, não a frase: `grupos` vem da extração
    (`contagens_juntadas_do_conversor`). Sem o par (quantidade, N) lá, a frase
    sozinha não poupa nada — "bloco A (2 un) + bloco B (8 un, 2 nomes do
    conversor somados) = 10 un" segue caindo."""
    if not grupos:
        return False
    try:
        q = float(quantidade)
    except (TypeError, ValueError):
        return False
    if q <= 0 or q != int(q):
        return False
    # 🪤 A prova sozinha deixa passar a coincidência: "bloco A (2 un) + bloco B
    # (8 un, 2 nomes do conversor somados) = 10 un" numa prancha que também tem
    # um grupo de 10 un com 2 nomes. Na leitura direta a oração só traz UMA
    # contagem, a da linha; outra contagem ali é parcela.
    if any(int(n) != int(q) for n in _RE_CONTAGEM_NA_ORACAO.findall(oracao)):
        return False
    for c in _RE_NOMES_DO_CONVERSOR.finditer(oracao):
        if c.end() <= m.start():       # "2 nomes do conversor[, mesma peça, já] somados"
            meio = oracao[c.end():m.start()]
            colado = len(meio) <= 30 and not _re.search(r"[+=\d]", meio)
        elif m.end() <= c.start():     # "soma de 2 nomes do conversor"
            colado = bool(_re.fullmatch(r"\s+d[eo]s?\s+", oracao[m.end():c.start()]))
        else:
            colado = False
        if colado and (int(q), int(c.group(1))) in grupos:
            return True
    return False


def chave_do_grupo_de_bloco(nome, assinatura):
    """A chave com que a CONTAGEM DE BLOCOS junta os nomes do conversor: a raiz
    do nome + a assinatura da definição; sem assinatura (ou vínculo de modelo),
    o nome sozinho. 🔑 UMA receita: o extrator e a prova da regra da soma usam
    esta mesma função."""
    a = assinatura or ""
    if a and e_vinculo_de_modelo(nome):
        a = ""
    return (raiz_do_nome_do_bloco(nome), a) if a else (nome, "")


def contagens_juntadas_do_conversor(blocos) -> set:
    """{(contagem, n_nomes)} dos grupos que a seção CONTAGEM DE BLOCOS imprime
    com "[N nomes do conversor, mesma peca]" — a prova de que o número com essa
    nota é uma linha do extrator, não soma da IA."""
    soma, assin, esquadria = {}, {}, set()
    for b in (blocos or []):
        nome = getattr(b, "name", "")
        soma[nome] = soma.get(nome, 0) + (getattr(b, "count", 0) or 0)
        assin[nome] = getattr(b, "assinatura", "")
        if (getattr(b, "width_m", 0) or 0) > 0:
            esquadria.add(nome)        # sai na seção ESQUADRIAS, sem juntar
    grupos = {}
    for nome, n in soma.items():
        if nome in esquadria:
            continue
        g = grupos.setdefault(chave_do_grupo_de_bloco(nome, assin.get(nome, "")), [0, 0])
        g[0] += n
        g[1] += 1
    return {(int(c), k) for c, k in grupos.values() if k > 1}


def _tem_aritmetica_de_parcelas(texto: str, motivos=None) -> bool:
    """Varre CADA "+" com o contexto dele.

    🩸 A 1ª versão casava um padrão grande e perdia soma de verdade: num item que
    citava "tomada 2P+T" e somava tipos logo depois, o casamento do nome do
    produto ENGOLIA o trecho onde a soma estava, e a linha escapava. Varrer sinal
    a sinal é o que faz a exceção valer por OCORRÊNCIA, como ela promete.

    `motivos` (lista) liga a variante de 06/12: o "+" colado dentro de um nome
    entre aspas não conta, e o motivo é anotado nela.
    """
    _nomes = ([m.span() for m in _RE_NOME_ENTRE_ASPAS.finditer(texto)]
              if motivos is not None else ())
    for i, ch in enumerate(texto):
        if ch != "+":
            continue
        # 🪤 A JANELA e o REGEX têm que crescer JUNTOS. Alarguei o padrão da
        # direita pra 20 e esqueci a fatia, que continuava em 10 — o caso real
        # "…(1 un) + 'PORTA - PADRÃO-…'" seguiu escapando com o regex "certo".
        esq, dir_ = texto[max(0, i - 12):i], texto[i + 1:i + 25]
        if not _RE_PARCELA_ESQ.search(esq):
            continue                      # sem número à esquerda: não é adição
        if not _RE_PARCELA_DIR.match(dir_):
            continue                      # sem número à direita
        if _RE_PRODUTO_P_MAIS_T[0].search(esq) and _RE_PRODUTO_P_MAIS_T[1].match(dir_):
            continue                      # "2P+T"
        _cls = _RE_CLASSE_DE_ACO[1].match(dir_)
        if (_cls and _RE_CLASSE_DE_ACO[0].search(esq)
                and not _re.match(r"\s*\)?\s*=", dir_[_cls.end():])):
            continue                      # "CA-50 + CA-60" (sem "= total" depois)
        if (_RE_TERMO_MULTIPLICADO.search(esq)
                or _RE_TERMO_MULTIPLICADO.search(dir_)):
            continue                      # fórmula de dimensão, não parcelas
        if motivos is not None and _mais_dentro_de_nome(texto, i, _nomes):
            motivos.append("nome")
            continue                      # o "+" é do NOME do bloco
        return True
    return False


def a_fonte_declarada_e_uma_soma(obs, quantidade=None, *, motivos=None,
                                 grupos_do_conversor=()) -> bool:
    """A observação diz, ela mesma, que o número veio de somar parcelas?

    🚨 18/09/2026 — REGRA DURA Nº1, medida. O prompt manda, com todas as letras:
    *"se você multiplicou, somou ou fez qualquer cálculo além de copiar o valor,
    NÃO é confirmado"*. E o modelo, a temperature 0.7, obedece mais ou menos
    metade das vezes. Sobraram linhas dizendo "✓ MEDIDO" com a própria
    observação declarando "tipo1=5 + tipo2=1 = 6 un".

    🩸 A 1ª versão desta régua exigia a palavra GRUDADA no "Fonte:" — e a
    revisão adversarial mostrou que eu não tinha matado o sorteio, só mudado ele
    de lugar. Quem escolhe a ordem das palavras é o mesmo modelo:

        "Fonte: soma de todos os tipos de 'Montante retangular'..."     → pegava
        "Fonte: CONTAGEM DE BLOCOS — soma de todos os tipos..."         → ESCAPAVA

    Mesma peça, mesmo desenho, duas rodadas: o que decidia o selo era o modelo
    ter enfiado sete palavras entre "Fonte:" e "soma". Medido: a régua estreita
    pegava 89 e deixava passar 57 — 39% da população real, incluindo aritmética
    pura sem a palavra ("ESTAR 18,65 + 20,10 + ... = 172,10 m²", em branco).
    A régua nova pega 161. 🪤 E eu havia justificado o estreitamento com uma
    amostra de 12 que superestimou o risco em ~4× — amostra pequena não decide
    régua de produção.

    🔑 Ela olha o FATO por dois caminhos independentes: a palavra de soma dentro
    da ORAÇÃO DA FONTE, ou aritmética de parcelas em qualquer lugar. Continua
    andando só pra um lado: rebaixa, nunca promove. Não soma nada e não toca
    quantidade — por isso não esbarra no guarda da bitola, que existe pra
    impedir SOMAR.

    🪤 O que ela NÃO faz: julgar se a soma está certa. "soma de 4 INSERTs = 6 un"
    pode estar aritmeticamente perfeita — e continua não sendo leitura direta,
    que é o que o selo branco promete ao cliente.

    06/12: `motivos` (lista) liga a variante que poupa o "+" do nome do bloco,
    a conferência rotulada e a junção do conversor provada por
    `grupos_do_conversor`. Sem `motivos`, nada muda.
    """
    if not obs:
        return False
    texto = str(obs)
    oracao = _RE_ORACAO_DA_FONTE.search(texto)
    if oracao:
        _o = oracao.group(0)
        for m in _RE_PALAVRA_DE_SOMA.finditer(_o):
            # 🪤 A palavra NEGADA é ressalva, não procedência — e a oração da
            # fonte nem sempre termina antes dela: quando a observação inteira é
            # uma frase só, "não somado para evitar dupla contagem" cai DENTRO
            # do recorte. Sem esta checagem a régua rebaixava contagem direta.
            if _RE_NEGACAO.search(_o[:m.start()]):
                continue
            if motivos is not None and _soma_e_a_juncao_do_conversor(
                    _o, m, quantidade, grupos_do_conversor):
                motivos.append("conversor")
                continue
            return True
    # 🩸 26/09: a conta que só CONFERE um total do qual a linha é parcela sai
    # da varredura (em branco, pra não mexer nas posições do resto).
    for ini, fim in reversed(_conferencias_do_total(texto, quantidade)):
        texto = texto[:ini] + " " * (fim - ini) + texto[fim:]
    if motivos is not None:
        for ini, fim in reversed(_conferencias_rotuladas(texto, quantidade)):
            texto = texto[:ini] + " " * (fim - ini) + texto[fim:]
            motivos.append("conferencia")
    return _tem_aritmetica_de_parcelas(texto, motivos)


#: 🩸 27/09 (estudo, item 3): o começo do aviso de SOMA — constante, porque a
#: chave do selo e a trava final reconhecem a linha rebaixada por ele.
MARCA_SOMA = "⚠ SOMA, não leitura direta"


def selo_apos_regra_da_soma(conf, obs, quantidade=None, poupa=None):
    """Aplica a regra ao par (selo, observação). Devolve `(conf, obs, rebaixou)`.

    🚨 18/09/2026 — esta função existe por causa do SEGUNDO achado da revisão
    adversarial, e ele é de método, não de regra. A decisão morava solta dentro
    de `process_job` (3.000 linhas), e por isso NENHUM guarda conseguia
    executá-la: os seis testes do lado do motor liam o `main.py` como texto ou
    como AST. A revisão provou o buraco movendo o bloco pra DEPOIS de o item ser
    montado — código morto, e os 19 guardas seguiram verdes. É a doença da
    miniatura: cinco meses de código inalcançável atrás de um docstring que
    jurava funcionar.

    🔑 Agora o rebaixamento é uma função que o guarda CHAMA, e o que sobra no
    `main.py` é uma linha só — cuja POSIÇÃO ainda importa e é cobrada à parte.

    06/12: `poupa` é o dicionário da chave SOMA_POUPA_NOME_E_CONVERSOR —
    {"liga": bool, "grupos": {(contagem, n_nomes)}, "achados": [...]}. A linha
    que a variante pouparia é ANOTADA em "achados" sempre; só deixa de ser
    rebaixada com "liga" verdadeiro. Sem `poupa`, a regra é a de antes.
    """
    if (poupa is not None and conf == "confirmado"
            and a_fonte_declarada_e_uma_soma(obs, quantidade)):
        _mot = []
        if not a_fonte_declarada_e_uma_soma(
                obs, quantidade, motivos=_mot,
                grupos_do_conversor=poupa.get("grupos") or ()):
            poupa.setdefault("achados", []).append(
                "%s (%s)" % ("+".join(sorted(set(_mot))) or "?", str(obs)[:48]))
            if poupa.get("liga"):
                return conf, obs, False
    if conf == "confirmado" and a_fonte_declarada_e_uma_soma(obs, quantidade):
        aviso = (MARCA_SOMA + " — a quantidade veio de somar "
                 "parcelas, então não sai como medida. Confira o total antes "
                 "de orçar. ")
        return "estimado", aviso + str(obs or ""), True
    return conf, obs, False


# ══════════════════════════════════════════════════════════════════════
#  A SOMA ESCRITA TEM DE FECHAR (12/10/2026)
# ══════════════════════════════════════════════════════════════════════
#: 🩸 12/10/2026 — avaliação da seção AMBIENTE ↔ ÁREA ESCRITA: a IA fez uma linha
#: de piso com a soma de 20 ambientes, listou as 20 parcelas na observação e
#: escreveu "= 377,36 m²". As parcelas somam 367,36. A regra da soma (acima) só
#: tira o selo — diz, com todas as letras, que NÃO julga se a conta está certa.
#: 📏 No banco (60 dias de cliente): 247 somas "a + b + … = T" em 65 jobs; em 123
#: o T é a quantidade da linha, e em 5 delas (4 %) a conta não fecha — sempre
#: soma longa (13 a 22 parcelas), erro de 1 un ou de 1 a 3 m².
#: 🔑 A régua só AVISA e tira o selo: não troca a quantidade. Quando a conta não
#: fecha, não dá pra saber se o erro está no total ou numa parcela que a IA
#: esqueceu de escrever (regra dura nº1: não escolher um número).
#: 🪤 Só julga a conta que lê com certeza: cada parcela é um nome (opcional) e UM
#: número no fim; parêntese, multiplicação ou número ambíguo na cadeia → não
#: julga. Tolerância de arredondamento: 0,011 + 0,005 por parcela.
MARCA_CONTA_NAO_FECHA = "⚠ CONTA NÃO FECHA"

_RE_TOTAL_ESCRITO = _re.compile(r"=\s*(\d[\d.,]*\d|\d)")
#: o número "solto" de uma parcela — não o que está colado a letra ("Layout1")
_RE_NUMERO_SOLTO = _re.compile(r"(?<![\w.,])(\d[\d.,]*\d|\d)(?![\w]|[.,]\d)")
#: depois do número da parcela só pode vir a unidade (e a aspa que fecha a citação)
_RE_FIM_DA_PARCELA = _re.compile(
    r"^\s*(?:m²|m2|m³|m3|ml|m|un|und|unid|pç|pc|kg)?\.?\s*['\"\u2019\u201d]?\s*$", _re.IGNORECASE)
#: o que faz da parcela uma CONTA (não um número): a régua não julga
_RE_PARCELA_COM_CONTA = _re.compile(r"\d\s*[x×*/]\s*\d|[-−–]\s*\d")
_RE_PARENTESE = _re.compile(r"[()\[\]]")
#: fim de frase no meio da cadeia: não dá pra saber onde ela começa — não julga
#: (🪤 "Vest. Fem 23,70" tem ponto e espaço e NÃO é fim de frase)
_RE_QUEBRA_DE_FRASE = _re.compile(r"[.;:!?]\s|\n|\s\|\s|\s[—–]\s")
#: número que é RÓTULO da parcela ("DEFENSOR 02 8,37", "SALA 1=8,37"): inteiro curto
_RE_ROTULO_NUMERICO = _re.compile(r"^\d{1,3}$")
_CONTA_JANELA = 12            # no 1º pedaço, quanto do texto antes do número é da parcela
_CONTA_ID_MIN = 10000         # inteiro daqui pra cima, somando pra um total pequeno, é ID


def _valor_da_parcela(pedaco, primeiro):
    """(valor, tem "=") de UM pedaço da cadeia, ou None quando o pedaço não é
    "nome (opcional) + UM número". No 1º pedaço o que vem antes é a frase: vale
    só a vizinhança do último número."""
    nums = list(_RE_NUMERO_SOLTO.finditer(pedaco))
    if not nums:
        return None
    ultimo = nums[-1]
    if not _RE_FIM_DA_PARCELA.match(pedaco[ultimo.end():]):
        return None
    trecho = pedaco[max(0, ultimo.start() - _CONTA_JANELA):] if primeiro else pedaco
    if _RE_PARCELA_COM_CONTA.search(trecho):
        return None
    # parêntese: no meio da cadeia é sub-conta ("WC (2,40+8,30)"); no 1º pedaço só
    # conta o que está COLADO ao número — "(folha X): SALA 16,16" é a frase de antes
    if _RE_PARENTESE.search(pedaco[max(0, ultimo.start() - 2):] if primeiro else pedaco):
        return None
    if not primeiro:
        if _RE_QUEBRA_DE_FRASE.search(pedaco[:ultimo.start()]):
            return None
        # outro número no pedaço só pode ser rótulo ("02"): "8,30 e 2,60" é dúvida
        if any(not _RE_ROTULO_NUMERICO.match(n.group(1)) for n in nums[:-1]):
            return None
        # "=" no pedaço só como nome=valor: UM, colado ao número ("1 + 2 = 3 e 4 + 5"
        # são duas contas na mesma frase — não julga)
        ig = pedaco.rfind("=")
        if ig >= 0 and (pedaco.count("=") > 1 or pedaco[ig + 1:ultimo.start()].strip()):
            return None
    v = num_br_para_float(ultimo.group(1))
    if v is None:
        return None
    return v, "=" in trecho


def _somas_escritas_da_linha(obs, quantidade):
    """Gera (parcelas, total) de cada soma "a + b + … = T" da observação em que T
    é a quantidade da linha e a conta se lê com certeza. Não julga se fecha."""
    try:
        q = float(quantidade)
    except (TypeError, ValueError):
        return
    texto = str(obs or "")
    if "+" not in texto or "=" not in texto:
        return
    for m in _RE_TOTAL_ESCRITO.finditer(texto):
        total = num_br_para_float(m.group(1))
        if total is None or abs(total - q) >= 0.011:
            continue
        pedacos = texto[:m.start()].split("+")
        if len(pedacos) < 2:
            continue
        lidos = [_valor_da_parcela(pd, k == 0) for k, pd in enumerate(pedacos)]
        if any(x is None for x in lidos):
            continue
        # 🪤 "'SALA 1=8,37 + SALA 2=8,37'": o "=" que achamos pode ser o de DENTRO da
        # última parcela (nome=valor). Se as outras têm "=" e a última não, é esse.
        if any(ig for _v, ig in lidos[:-1]) and not lidos[-1][1]:
            continue
        # 🩸 12/10/2026, no passado (1.149 linhas do banco): "IDs 513992 + 1316622 = 2"
        # — as parcelas são IDENTIFICADORES de elemento e o "total" é quantos são. Os 2
        # únicos falsos alarmes da medida, um deles na única linha com selo.
        if total < 1000 and all(v >= _CONTA_ID_MIN and v == int(v) for v, _ig in lidos):
            continue
        yield [v for v, _ig in lidos], total


def _soma_fecha(parcelas, total):
    return abs(sum(parcelas) - total) <= 0.011 + 0.005 * len(parcelas)


def soma_escrita_que_nao_fecha(obs, quantidade):
    """(soma das parcelas, total escrito, nº de parcelas) quando a observação traz
    "a + b + … = T", T é a quantidade da linha e as parcelas NÃO somam T. None
    em todos os outros casos — inclusive quando a conta não se lê com certeza."""
    for parcelas, total in _somas_escritas_da_linha(obs, quantidade):
        if not _soma_fecha(parcelas, total):
            return round(sum(parcelas), 2), total, len(parcelas)
    return None


# ── A SOMA DE ÁREAS ESCRITAS NA PRANCHA (31/12/2026) — SÓ REGISTRO ───────────
# Estudo de infra, frente 1: em PDF a área de uma linha costuma ser a soma das
# áreas ESCRITAS na prancha ("12,50 + 8,30 + 4,20 = 25,00 m²"). A regra da soma
# tira o selo dessas linhas, e com razão: somar não é ler. O que este registro
# mede é se haveria prova barata para elas — cada parcela está no texto do PDF
# daquela prancha? e o total? — sem geometria (a produção não mede preenchimento
# de PDF). 🪤 A IA pode escrever uma divisão coerente que não está no desenho:
# por isso conta à parte quem tem TODAS as parcelas no texto, quem tem só
# algumas e quem não tem nenhuma. Nada muda na linha.
def soma_de_areas_escritas_na_prancha(linhas, numeros_por_prancha=None):
    """Conta as linhas em m² cuja observação traz uma soma que FECHA na
    quantidade, e quantas parcelas dela estão no texto da prancha.

    `linhas`: dicts com `arquivo`, `pagina`, `unidade`, `quantidade`, `texto`,
    `selo`, `origem` (o formato de `selo_da_tabela_impressa`).
    `numeros_por_prancha`: {(arquivo, pagina): frozenset de centésimos}.
    Devolve {} quando nenhuma linha tem a soma; senão
    {linhas, todas, total_escrito, parcial, nenhuma, sem_texto, com_selo, ex}.
    """
    nums = {(str(a or "").strip().lower(), p): v
            for (a, p), v in dict(numeros_por_prancha or {}).items()}
    reg = {"linhas": 0, "todas": 0, "total_escrito": 0, "parcial": 0,
           "nenhuma": 0, "sem_texto": 0, "com_selo": 0, "ex": []}
    for l in linhas or ():
        if str(l.get("origem") or "") == "revisao_cliente":
            continue
        if str(l.get("unidade") or "").strip().lower() not in FLOOR_M2_UNITS:
            continue
        soma = next((s for s in _somas_escritas_da_linha(
            l.get("texto"), l.get("quantidade")) if _soma_fecha(*s)), None)
        if not soma:
            continue
        parcelas, total = soma
        reg["linhas"] += 1
        if str(l.get("selo") or "") == "confirmado":
            reg["com_selo"] += 1
        da_prancha = _numeros_da_prancha_da_linha(nums, l)
        if da_prancha is None:
            reg["sem_texto"] += 1
            continue
        achadas = sum(1 for v in parcelas if int(round(v * 100)) in da_prancha)
        tem_total = int(round(total * 100)) in da_prancha
        if achadas == len(parcelas):
            reg["todas"] += 1
        elif achadas:
            reg["parcial"] += 1
        else:
            reg["nenhuma"] += 1
        if tem_total:
            reg["total_escrito"] += 1
        if len(reg["ex"]) < 4:
            reg["ex"].append("%d/%d%s" % (achadas, len(parcelas), "+T" if tem_total else ""))
    return reg if reg["linhas"] else {}


def _numeros_da_prancha_da_linha(nums, l):
    """Os centésimos escritos na prancha da linha `l`, ou None. `nums` já com o
    nome do arquivo em minúsculas. Sem página, só vale o arquivo de UMA prancha."""
    arq = str(l.get("arquivo") or "").strip().lower()
    if not arq:
        return None
    pg = l.get("pagina")
    if pg is not None:
        return nums.get((arq, int(pg)))
    cands = [v for (a, _p), v in nums.items() if a == arq]
    return cands[0] if len(cands) == 1 else None


# ── O COMPRIMENTO ESCRITO NA PRANCHA, EM LINHA EM BRANCO (31/12/2026) — SÓ REGISTRO
# 🩸 31/12/2026 — job 1e7e4b59 (PDF de iluminação): cinco fitas de LED saíram em
# branco com "Tamanho da fita indicado explicitamente na planta: 4,90m" na
# observação, e o cliente digitou 4,90 na revisão. O comprimento de PDF é zerado
# porque estimativa visual não é medida — mas número ESCRITO na prancha não é
# estimativa. 📏 120 dias: 17 vezes, em 8 projetos, o cliente digitou numa linha
# linear em branco o número que já estava na observação.
# Este registro mede o que falta saber antes de qualquer regra: das linhas
# lineares em branco, quantas citam UM comprimento, e em quantas esse número
# está no texto do PDF daquela prancha. Nada muda na linha.
#: "4,90m", "3,20 m", "12.5 metros" — com casa decimal (inteiro casa por acaso)
_RE_COMPRIMENTO_DITO = _re.compile(
    r"(?<![\w.,])(\d{1,4}[.,]\d{1,2})\s*(?:metros?|ml|m)(?![\w/])", _re.IGNORECASE)
#: o que faz do número outra coisa: fator de uma conta, ou altura de instalação
_RE_ANTES_NAO_E_COMPRIMENTO = _re.compile(
    r"(?:[×*/+\-]|\dx|\bh\s*=|\baltura(?:\s+de)?)\s*$", _re.IGNORECASE)
_RE_DEPOIS_NAO_E_COMPRIMENTO = _re.compile(
    r"^\s*(?:[×x*/+]|d[oa]\s+(?:piso|ch[ãa]o|forro|teto|laje)|de\s+altura|acima|abaixo)",
    _re.IGNORECASE)
_RE_DIZ_ESCRITO = _re.compile(
    r"(indicad|escrit|cotad|anotad|informad)[oa]s?\b[^.|;]{0,30}\b(planta|prancha|desenho|"
    r"projeto|legenda|detalhe)", _re.IGNORECASE)
_RE_NEGA_ESCRITO = _re.compile(r"\bn[ãa]o\s+(?:est[áa]\s+|foi\s+|h[áa]\s+)?$", _re.IGNORECASE)


def comprimentos_ditos_na_observacao(obs) -> list:
    """Os comprimentos com casa decimal que a observação cita, sem os que são
    fator de conta ("3 × 1,20 m") ou altura ("a 1,10 m do piso"). Sem repetir."""
    t = str(obs or "")
    out = []
    for m in _RE_COMPRIMENTO_DITO.finditer(t):
        if _RE_ANTES_NAO_E_COMPRIMENTO.search(t[max(0, m.start() - 14):m.start()]):
            continue
        if _RE_DEPOIS_NAO_E_COMPRIMENTO.match(t[m.end():m.end() + 16]):
            continue
        v = _decimal_do_token(m.group(1))
        if v is not None and v > 0 and v not in out:
            out.append(v)
    return out


def a_observacao_diz_que_esta_escrito(obs) -> bool:
    """"indicado explicitamente na planta", "cotado no detalhe" — e não negado."""
    t = str(obs or "")
    return any(not _RE_NEGA_ESCRITO.search(t[max(0, m.start() - 12):m.start()])
               for m in _RE_DIZ_ESCRITO.finditer(t))


def comprimento_escrito_em_linha_em_branco(linhas, numeros_por_prancha=None):
    """Conta as linhas lineares EM BRANCO e, das que citam um só comprimento,
    em quantas ele está no texto da prancha.

    `linhas` e `numeros_por_prancha` como em `soma_de_areas_escritas_na_prancha`.
    Devolve {} sem linha linear em branco que cite comprimento; senão
    {brancas, um, varios, no_texto, diz_escrito, fora_do_texto, sem_texto}:
    `um`/`varios` = citam um / mais de um comprimento; das de `um`: `no_texto`
    (o número está no texto do PDF da prancha; `diz_escrito` = e a observação
    afirma que está escrito), `fora_do_texto`, `sem_texto` (prancha sem texto).
    """
    nums = {(str(a or "").strip().lower(), p): v
            for (a, p), v in dict(numeros_por_prancha or {}).items()}
    reg = {"brancas": 0, "um": 0, "varios": 0, "no_texto": 0, "diz_escrito": 0,
           "fora_do_texto": 0, "sem_texto": 0}
    for l in linhas or ():
        if str(l.get("origem") or "") == "revisao_cliente":
            continue
        if str(l.get("unidade") or "").strip().lower() not in UNIDADES_SO_COMPRIMENTO:
            continue
        try:
            if float(l.get("quantidade") or 0) != 0:
                continue
        except (TypeError, ValueError):
            continue
        reg["brancas"] += 1
        ditos = comprimentos_ditos_na_observacao(l.get("texto"))
        if len(ditos) > 1:
            reg["varios"] += 1
        if len(ditos) != 1:
            continue
        reg["um"] += 1
        da_prancha = _numeros_da_prancha_da_linha(nums, l)
        if da_prancha is None:
            reg["sem_texto"] += 1
        elif int(round(ditos[0] * 100)) in da_prancha:
            reg["no_texto"] += 1
            if a_observacao_diz_que_esta_escrito(l.get("texto")):
                reg["diz_escrito"] += 1
        else:
            reg["fora_do_texto"] += 1
    return reg if (reg["um"] or reg["varios"]) else {}


def resumo_do_comprimento_escrito_em_branco(reg):
    """A linha do log `motor:comprimento-escrito-em-branco`."""
    return ("brancas=%d um=%d varios=%d no_texto=%d diz_escrito=%d fora_do_texto=%d "
            "sem_texto=%d" % tuple(reg.get(k, 0) for k in (
                "brancas", "um", "varios", "no_texto", "diz_escrito", "fora_do_texto",
                "sem_texto")))


# ── FITA DE LED SE MEDE EM METRO (31/12/2026) ───────────────────────────────
# 🩸 31/12/2026 — job 1e7e4b59: 16 linhas de fita de LED em metro saíram com
# "⚠ Revisar: luminárias se contam em 'un', não em metros". A regra de
# disciplina × unidade acusa QUALQUER linha de Iluminação em metro.
# 📏 120 dias: o aviso saiu 23 vezes, em 4 projetos — as 23 em fita de LED,
# onde o metro é a unidade certa. Chave AVISO_DE_UN_POUPA_FITA_DE_LED.
_RE_FITA_OU_PERFIL = _re.compile(r"\b(?:fitas?|perfil|perfis)\b", _re.IGNORECASE)
_RE_LED = _re.compile(r"\bleds?\b", _re.IGNORECASE)


def luminaria_que_se_mede_em_metro(descricao) -> bool:
    """Fita ou perfil de LED: luminária LINEAR, que se compra por metro."""
    d = str(descricao or "")
    return bool(_RE_FITA_OU_PERFIL.search(d) and _RE_LED.search(d))


def resumo_da_soma_de_areas_escritas(reg):
    """A linha do log `motor:soma-de-areas-escritas`."""
    return ("linhas=%d todas=%d total_escrito=%d parcial=%d nenhuma=%d sem_texto=%d "
            "com_selo=%d ex=[%s]" % (
                reg.get("linhas", 0), reg.get("todas", 0), reg.get("total_escrito", 0),
                reg.get("parcial", 0), reg.get("nenhuma", 0), reg.get("sem_texto", 0),
                reg.get("com_selo", 0), ";".join(reg.get("ex") or ())))


def selo_apos_soma_que_nao_fecha(conf, obs, quantidade):
    """(conf, obs, avisou) — a linha cuja quantidade é o total de uma soma escrita
    que não fecha ganha o aviso e sai sem selo. Não mexe na quantidade."""
    t = str(obs or "")
    if MARCA_CONTA_NAO_FECHA in t:
        return conf, obs, False
    achou = soma_escrita_que_nao_fecha(t, quantidade)
    if not achou:
        return conf, obs, False
    soma, total, n = achou
    aviso = ("%s — as %d parcelas escritas na observação somam %s e a linha traz %s. "
             "Confira qual dos dois vale antes de usar. "
             % (MARCA_CONTA_NAO_FECHA, n, _num_br(soma), _num_br(total)))
    return "estimado", aviso + t, True


# ══════════════════════════════════════════════════════════════════════
#  COMPRIMENTO RATEADO PELA PROPORÇÃO DE ETIQUETAS (28/10/2026)
# ══════════════════════════════════════════════════════════════════════
#: 🩸 27–28/10/2026 — dois projetos de hidráulica do mesmo cliente
#: (c6e7f0db, 58892ba1): o layer P-PIPE tem TODOS os tubos juntos, e a leitura
#: repartiu o total entre os diâmetros pela proporção das etiquetas ("31 de 188
#: etiquetas → 31/188 × 2235 ≈ 368 m de Ø300"). Saiu laranja, com número — e o
#: comprimento de um diâmetro não tem nada a ver com quantas vezes ele aparece
#: escrito. É chute (regra dura nº1). 📏 120 d de cliente: 38 linhas em 3 jobs
#: (o 3º é sprinkler: "21 rótulos '25 mm' de 50 rótulos totais × 103,59 m").
#: 🔑 A linha certa já existe no acervo (17d6e1f2): diâmetro em branco, "não
#: separável por diâmetro no layer", e o total do sistema numa linha só.
#: 🪤 Só vale a confissão de que a QUANTIDADE DESTA linha é a fatia: "N rótulos
#: … de M totais" ou "proporcional ao número de etiquetas". A linha do TOTAL que
#: diz "as quantidades por diâmetro são estimativas proporcionais" fala das
#: OUTRAS linhas — e não casa nenhuma das duas.
MARCA_RATEIO_POR_ETIQUETA = "⚠ RATEIO, NÃO MEDIDA"

_ETIQUETA = r"(?:etiquetas?|r[óo]tulos?|tags?|textos?|ocorr[êe]ncias?)"
_RE_RATEIO_POR_ETIQUETA = _re.compile(
    # "Distribuição proporcional ao número de etiquetas", "por número de rótulos"
    # (🪤 "proporcionalmente às 26 tags … de 63 tags totais" cai na forma de baixo)
    r"proporciona(?:l|lmente)\s+(?:ao|à|aos|às|por|pelo|pela)\s+"
    r"(?:n[úu]mero\s+de\s+|quantidade\s+de\s+|contagem\s+de\s+)?" + _ETIQUETA + r"\b"
    # "21 rótulos '25 mm' de 50 rótulos totais", "31 rótulos de 189 totais"
    r"|\b\d+\s+" + _ETIQUETA + r"\b[^.;|]{0,60}?\bde\s+\d+\s+(?:" + _ETIQUETA + r"\s+)?totais\b",
    _re.IGNORECASE)


def comprimento_rateado_por_etiqueta(obs, unidade):
    """True quando a linha é de COMPRIMENTO e a observação confessa que o número
    dela é a fatia de um total repartido pela proporção de etiquetas/rótulos."""
    if grandeza_da_unidade(unidade) != "comprimento":
        return False
    t = str(obs or "")
    for m in _RE_RATEIO_POR_ETIQUETA.finditer(t):
        if _RE_NEGACAO.search(t[:m.start()]):
            continue
        return True
    return False


def linha_apos_rateio_por_etiqueta(obs, unidade, quantidade):
    """(quantidade, obs, achou) — a linha de comprimento rateada por etiqueta sai em
    BRANCO, com o aviso e o número que a leitura tinha posto. Não toca linha sem
    número, nem a que já carrega o aviso."""
    t = str(obs or "")
    try:
        q = float(quantidade or 0)
    except (TypeError, ValueError):
        return quantidade, obs, False
    if q <= 0 or MARCA_RATEIO_POR_ETIQUETA in t or not comprimento_rateado_por_etiqueta(t, unidade):
        return quantidade, obs, False
    aviso = ("%s — a leitura repartiu o total do layer entre as linhas pela proporção "
             "de etiquetas e tinha posto %s %s aqui. O comprimento de um trecho não é "
             "proporcional a quantas vezes ele aparece escrito, então a linha ficou em "
             "branco: informe o comprimento deste trecho (o total do layer está na nota "
             "abaixo). " % (MARCA_RATEIO_POR_ETIQUETA, _num_br(q), str(unidade or "").strip()))
    return 0.0, aviso + t, True


def num_br_para_float(bruto):
    """'12.642,38' → 12642.38. O parser pt-BR ÚNICO do motor.

    🪤 '12.642,38' vale doze mil. Ler como float direto daria 12,64 — erro de
    1000×, a mesma armadilha do valor em R$ do cronograma (onde a regra é
    "1 parser só"). Esta lógica estava enterrada dentro de
    `medida_de_comprimento_na_observacao`; foi extraída em 08/08 pra que a
    leitura de ÁREA do quadro da prancha use exatamente ela, em vez de eu
    escrever uma segunda e as duas divergirem com o tempo.
    """
    if bruto is None:
        return None
    bruto = str(bruto).strip()
    if "," in bruto:
        bruto = bruto.replace(".", "").replace(",", ".")
    elif bruto.count(".") > 1 or (
            "." in bruto and len(bruto.rsplit(".", 1)[1]) == 3):
        bruto = bruto.replace(".", "")     # 12.642 / 1.285.220 = milhar
    try:
        v = float(bruto)
    except ValueError:
        return None
    return v if v > 0 else None


def medida_de_comprimento_na_observacao(obs):
    """Devolve o comprimento em metros citado na observação, ou None."""
    if not obs:
        return None
    m = _RE_COMPRIMENTO.search(str(obs))
    if not m:
        return None
    return num_br_para_float(m.group(1))


def _num_br(v):
    """12642.38 → '12.642,38'. Formata SÓ o número: aplicar troca de vírgula e
    ponto na frase inteira embaralha a pontuação do texto (e essa frase vai
    parar na observação que o cliente lê)."""
    return f"{v:,.2f}".replace(",", "\x00").replace(".", ",").replace("\x00", ".")


#: Área e volume: numa linha dessas, um comprimento é no máximo a BASE da conta.
_UNIDADES_DE_AREA_OU_VOLUME = {"m²", "m2", "m2.", "m².", "m³", "m3"}

#: O começo do aviso que a recuperação escreve. A chave do selo procura por ele
#: (`selo_com_prova_da_geometria`): número recuperado não sobe a medido.
MARCA_QUANTIDADE_RECUPERADA = "⚠ QUANTIDADE RECUPERADA"
#: 29/12/2026 — a linha que a recuperação deixou em branco de propósito porque
#: a unidade do arquivo não foi provada (ver `process_job`, laço do comprimento).
#: Quem a carrega não é recuperada numa segunda passada.
MARCA_COMPRIMENTO_DE_ESCALA_NAO_PROVADA = "⚠ ESCALA NÃO CONFIRMADA"


def frase_do_comprimento_de_escala_nao_provada(metros) -> str:
    """O que a linha diz quando o comprimento medido NÃO entra por causa da
    escala. Fica na FRENTE da observação (a revisão mostra os primeiros 110
    caracteres)."""
    return (f"{MARCA_COMPRIMENTO_DE_ESCALA_NAO_PROVADA}: o motor mediu "
            f"{_num_br(metros)} m neste layer, mas a unidade deste arquivo não foi "
            f"provada (veja o aviso de escala no topo do projeto) — por isso a "
            f"linha fica em branco. Confira a unidade no CAD e preencha.")


def corrigir_comprimento_medido(desc, unit, quantity, obs, texto_de_pdf=False):
    """Devolve dict de correções ({} = não mexer) pro item cuja observação traz
    um 'comprimento total = N m'. Ver o bloco de comentário acima.

    `texto_de_pdf`: o texto da observação foi escrito lendo PDF? Quem responde
    é `models.texto_veio_da_leitura_de_pdf(origem, tem_cad)`, e quem chama
    passa a resposta. 🪤 22/09 (revisão): a 1ª versão recebia a origem e a
    comparava aqui com "vision_pdf" — uma 5ª cópia, escrita à mão, da pergunta
    que `models` responde (o guarda de cópias reprovou a bancada). Este
    módulo é só stdlib e não importa `models`; por isso recebe o veredito.

    🩸 22/09/2026 — job f8d8e6d8 (só PDF): a fôrma de vigas veio da IA com
    24,3 m², a honestidade de área zerou, e ESTA regra "recuperou" 32,40 m — a
    conta da própria IA ("2×16,20=32,40m") —, trocou m² por m e escreveu "o
    motor mediu 32,40 m neste layer". Três mentiras numa linha: PDF não tem
    layer, o número é da IA, e fôrma é área.
    📏 60 d, sem avaliação: 3 recuperações em PDF (3 jobs), as 3 erradas — duas
    fôrmas de área viradas em metro e um montante de 69,1 m que vinha de uma
    escala adivinhada por votação e que a honestidade tinha zerado. Em CAD são
    19 linhas em 7 jobs, e lá o layer existe: o CAD fica como estava.
    🔑 Em texto lido de PDF a regra não recupera número nenhum (quem decide o
    número de PDF é a honestidade de área, que já passou) — nem em m² nem em
    metro: o montante de 69,1 m ESTAVA em `ml` — e não troca unidade de área
    ou volume por comprimento. `texto_de_pdf` tem default que mantém a regra
    antiga pra quem chama sem ele.
    """
    medida = medida_de_comprimento_na_observacao(obs)
    if medida is None:
        return {}
    # 🩸 23/10/2026 — a linha que a régua do LIMITE DO TERRENO zerou de
    # propósito não é "mediu e entregou zero": o comprimento é do lote.
    if MARCA_LIMITE_DO_TERRENO in str(obs or ""):
        return {}
    # 29/12: a linha deixada em branco por escala não provada continua em branco
    if MARCA_COMPRIMENTO_DE_ESCALA_NAO_PROVADA in str(obs or ""):
        return {}
    # 🚨 O número é base de cálculo, não resposta — ver _RE_BASE_DE_CALCULO.
    if medida_e_base_de_calculo(obs):
        return {}
    u = (unit or "").strip().lower()
    try:
        q = float(quantity or 0)
    except (TypeError, ValueError):
        q = 0.0

    n = _num_br(medida)
    do_pdf = bool(texto_de_pdf)

    # 1) mediu e entregou ZERO — vem primeiro, e vale mesmo com a unidade certa.
    # 🪤 Este caso passou batido na 1ª versão: eu saía cedo quando a unidade já
    # era de comprimento, achando "então está tudo certo". O 2º projeto da
    # cliente-70 (df4f00ca, 191 itens) mostrou 2 itens em `ml` com quantidade 0 —
    # rótulo certo, medição jogada fora do mesmo jeito. Unidade certa não diz
    # nada sobre a quantidade.
    if q <= 0:
        if do_pdf:
            return {}             # número da IA não volta como "o motor mediu"
        # 🩸 26/09/2026 — job 32a27efc (muro de arrimo, CAD): "Concreto armado
        # — Rampa — volume" saiu da IA em 0 m³, e a própria observação dizia que
        # os 90,85 m do layer 'Rampa' eram o CONTORNO e que o volume não sai
        # deles. Esta regra copiou os 90,85, trocou m³ por m — e a chave do selo
        # ainda promoveu a "✓ MEDIDO", porque o número batia com o layer de onde
        # veio. 🔑 Comprimento não preenche linha de VOLUME: é no máximo a base
        # da conta. A linha fica zerada, como a IA deixou.
        # 📏 Na história: 1 linha de volume em 25 recuperações — esta. O ramo 2
        # (m³ com o MESMO número do comprimento) nunca pegou volume e fica como
        # estava (o controle de 22/09 o descreve).
        if grandeza_da_unidade(unit) == "volume":
            return {}
        return {"quantity": round(medida, 2),
                "unit": unit if u in LENGTH_UNITS_OK else "m",
                "confidence": "estimado",
                # 🪤 A frase dizia "pode incluir linha que não é TUBULAÇÃO" —
                # texto fixo, colado em item de alvenaria, de peitoril e de
                # revestimento de pilar. Falar de tubulação numa linha de
                # alvenaria faz o cliente desconfiar do aviso inteiro.
                "motivo": (f"{MARCA_QUANTIDADE_RECUPERADA}: o motor mediu {n} m neste "
                           f"layer e a linha tinha saído zerada. Marcado como "
                           f"ESTIMADO — a soma do layer pode incluir traço que "
                           f"não é deste item. Confira antes de orçar.")}

    if u in LENGTH_UNITS_OK:
        return {}                                  # unidade certa e com número
    if do_pdf and u in _UNIDADES_DE_AREA_OU_VOLUME:
        return {}                                  # em PDF, área não vira metro

    # 2) mesmo número, rótulo errado (tolerância de centavo)
    if abs(q - medida) <= max(0.01, medida * 0.001):
        return {"unit": "m",
                "motivo": (f"⚠ UNIDADE CORRIGIDA: a observação mede {n} m de "
                           f"comprimento, mas o item saiu em '{unit}'. "
                           f"Comprimento não é área nem contagem.")}

    return {}


# ══════════════════════════════════════════════════════════════════════
#  LAYER DE CARIMBO ≠ DESENHO DA OBRA
# ══════════════════════════════════════════════════════════════════════
# 🪤 Caso HOTEL BRISAS (05/08/2026): o motor leu texto do layer
# "Fundo Logotipo" — o fundo do CARIMBO da prancha — e criou dois serviços
# ("Lastro de concreto magro", "Viga de baldrame"). Serviço que nasce do
# carimbo pode nem existir na obra.
#
# 🚨 "LEGENDA" NÃO ENTRA NESTA LISTA, de propósito. Legenda é conteúdo de
# engenharia legítimo e costuma ser a MELHOR fonte: os 4.638 kg de aço do
# próprio HOTEL BRISAS saíram do quadro de aço, e a potência de 1990 W do
# caso ConfortAr saiu do layer 'LCVP_LEGENDA 2'. Bloquear legenda quebraria
# medição boa. O alvo é a MOBÍLIA da prancha (selo, moldura, logotipo).
#
# Lista curta e conferida no banco: os únicos layers de carimbo que
# realmente produziram item são 'Fundo Logotipo', 'FUNDO' e 'Muldura'.
#
# 🔁 REPROPOSTO E REJEITADO DE NOVO em 09/08/2026. A auditoria do board pediu
# "observação cuja fonte é texto/legenda nunca vira confirmado". Fui conferir os
# 23 itens (de 595 confirmados, 3,9%) que declaram fonte de texto:
#   66ebe2d9  91,7 / 88,8 / 53,41 / 28,6 kg — "linha Ø8.0 da TABELA DE QUANTITATIVOS"
#   6c986633  809,55 / 806,31 / 803,07 kg  — "QUADRO/RESUMO DE AÇO lido da prancha"
#   04c3f98e  60 un                        — "'60 ESTACAS DE CONCRETO fck > 30,0 MPa'"
# É o quadro do próprio projetista.
# 🩸 CORREÇÃO 30/09/2026: a linha do 6c986633 NÃO era quadro. 803,07/806,31/
# 809,55 são NÍVEIS do topo das lajes (31× ao lado de "L5 / h=12"; sobem de
# 3,24 m) que o parser leu como kg porque uma NOTA com "PESO" virou cabeçalho.
# Consertado na fonte (`structural_extractor._e_cabecalho_de_peso`), não aqui:
# as outras duas linhas continuam sendo medição boa. A regra proposta rebaixaria TUDO isso —
# quebraria medição boa, exatamente o que o parágrafo acima já protegia.
# 🔑 E o cliente não fica no escuro: a observação começa com "Fonte: texto layer
# X", e a tela de revisão mostra os primeiros 110 caracteres — ele lê a
# procedência antes de qualquer outra coisa.
# ⚖️ O que sobra é nuance de PALAVRA, não de correção: o selo diz "MEDIDO do CAD"
# para número que veio do arquivo mas não da geometria. Resolver isso pede um
# TERCEIRO estado ("lido da prancha"), que mexe no sistema de cores inteiro —
# decisão de produto do Pedro, não conserto de motor. Não fazer por conta.
_CARIMBO_SPLIT = _re.compile(r"[-_\s./\\|:$]+")
# Prefixo só pra token longo e sem ambiguidade.
# 🪤 'LOGO' NÃO pode ser prefixo: casaria com LOGRADOURO, que é conteúdo de
# implantação. Por isso vive na lista de igualdade exata.
_CARIMBO_PREFIXO = ("CARIMB", "LOGOTIP", "MOLDUR", "MULDUR", "TIMBRE")
_CARIMBO_EXATO = {"FUNDO", "LOGO", "SELO", "MARGEM"}
#: 🩸 27/09/2026 — "SELO" também é PEÇA DA OBRA: o selo corta-fogo do shaft, o
#: selo acústico, o de vedação. O layer 'PAT-DW-SELO CORTA-FOGO' (drywall de
#: shaft) virou "⚠ FONTE = CARIMBO DA PRANCHA" em 3 linhas de 3 envios do
#: mesmo cliente — e numa delas a chave do selo pôs "✓ MEDIDO" na frente.
#: Com um destes tokens junto, SELO é da obra. 90 dias: as 4 outras linhas de
#: carimbo ('Fundo Logotipo', notas da prancha) continuam pegas.
_SELO_DE_OBRA = {"CORTA", "FOGO", "CORTAFOGO", "ACUSTICO", "ACÚSTICO",
                 "VEDACAO", "VEDAÇÃO", "VEDANTE"}


def layer_is_carimbo(layer_name) -> bool:
    """True se o layer é a MOBÍLIA da prancha (selo/moldura/logotipo).

    Compara por TOKEN, nunca por substring: 'Fachada Fundos' e 'ESCADA' não
    podem cair aqui. Quem chama nunca apaga o item — avisa e rebaixa.
    """
    if not layer_name:
        return False
    toks = [t for t in _CARIMBO_SPLIT.split(str(layer_name).upper()) if t]
    for tok in toks:
        if tok in _CARIMBO_EXATO:
            if tok == "SELO" and any(t in _SELO_DE_OBRA for t in toks):
                continue          # selo corta-fogo/acústico/vedação é obra
            return True
        if tok.startswith(_CARIMBO_PREFIXO):
            return True
    return False


#: Tokens de layer que carregam ANOTAÇÃO, não elemento construtivo.
#: 🩸 09/09/2026 — o caso que criou isto: num projeto de pórtico, `ARQ_TEX-4`
#: respondia por **3.782 m dos 4.258 m** somados como "layer de parede" (88,8%),
#: e a alvenaria de verdade (`ARQ_ALV`) somava 119 m. No arquivo vizinho o topo
#: era `ARQ_TXT-2`. O cliente recebeu linhas como *"Acabamento/textura — linear
#: layer ARQ_TEX-3, 109,40 ml"* com selo **BRANCO** — e ninguém precifica isso
#: (regra dura nº5: quem precifica é um orçamentista humano).
#: 🔑 O comprimento É medido; o que não se sustenta é o par "nome de layer na
#: descrição + selo de MEDIDO". Rebaixar é o conserto, apagar não: o nome do
#: layer no item é ponteiro DELIBERADO em outro caminho (infra linear), pra o
#: cliente reconhecer a origem e completar.
#: 📏 Medido antes de ligar, com ESTE vocabulário (remedido depois de alargar
#: o prefixo TEXT): **60 de 2.121 itens confirmados (2,8%)**, em 29 de 118
#: projetos — e **ZERO projeto perde a cobrabilidade**, porque todos têm
#: outra linha medida de verdade. A primeira medição, com o conjunto mais
#: estreito, dizia 41 em 21: alargar a régua e não remedir teria deixado um
#: número velho fingindo ser medição.
#: 🪤 `TEXT` é PREFIXO, não token exato — os nomes reais do nosso banco são
#: `TEXTOS`, `TEXTO_TABELAS`, `ELE-TEXTOS`, `G-ANNO-TEXT`, `PDF_TEXT`. Meu
#: primeiro conjunto era exato e ficou mais ESTREITO que a régua de substring
#: que já existia — a bancada pegou (guarda antigo de sobreposição). Conferido
#: no acervo: nenhum layer com "TEXTURA" tem item confirmado, então o prefixo
#: não custa nada hoje; se aparecer, `TEXTURA` é decoração de desenho e o
#: comprimento dela também não é serviço.
_ANOTACAO_PREFIXO = ("ANNO", "ANOTA", "LEGEND", "TITUL", "TITLE", "HACH",
                     "CARIMB", "CHAMAD", "TEXT", "COTA", "NOTA")
_ANOTACAO_EXATO = {"TXT", "TEX", "DIM", "DIMS", "DETL", "LEG", "TAG"}


def layer_is_anotacao(layer_name) -> bool:
    """True se o layer carrega TEXTO/COTA/LEGENDA/HACHURA — não obra.

    🪤 Compara por TOKEN, nunca por substring — a mesma trava de
    `layer_is_carimbo`. Sem isso 'ARQ_TEXTURA_PISO' e, pior, qualquer layer que
    contenha 'dim' (como 'JARDIM') cairia aqui.

    🔒 Direção segura: um falso positivo custa um selo branco; um falso
    negativo custa uma quantidade inventada com cara de medição. Na dúvida,
    rebaixa — é a regra dura nº1.
    """
    if not layer_name:
        return False
    for tok in _CARIMBO_SPLIT.split(str(layer_name).upper()):
        if not tok:
            continue
        if tok in _ANOTACAO_EXATO:
            return True
        if tok.startswith(_ANOTACAO_PREFIXO):
            return True
    return False


MARCA_FONTE_ANOTACAO = "⚠ FONTE = ANOTAÇÃO DO DESENHO (texto/cota/legenda/hachura)"


def frase_da_fonte_anotacao(unidade, quantidade=None) -> str:
    """O aviso da linha cuja fonte citada é só layer de anotação.

    🩸 13/12/2026: em metro a frase dizia "o comprimento foi medido" também
    na linha que saiu EM BRANCO, ao lado da leitura dizendo "comprimento não
    medido no DXF". 📏 90 dias: 323 linhas em 69 projetos. Com `quantidade`
    zero a frase só diz de onde a linha vem. Sem `quantidade` (None), o
    comportamento é o de antes.

    🩸 05/11/2026: a frase dizia "o comprimento foi medido, mas do desenho da
    anotação" em TODA linha — "Split a instalar 1 un" e "Envidraçamento da
    sacada 0 m²" (a fonte era a NOTA "split a instalar"), onde nada foi medido.
    📏 30 dias de cliente: 869 linhas em 56 projetos fora do metro. Em metro a
    frase é verdadeira (o comprimento do layer É somado) e fica."""
    u = str(unidade or "").strip().lower()
    if u in ("m", "ml", "m.l."):
        if quantidade is not None:
            try:
                _em_branco = float(quantidade or 0) <= 0
            except (TypeError, ValueError):
                _em_branco = False
            if _em_branco:
                return (MARCA_FONTE_ANOTACAO + ", não elemento construído — a linha "
                        "vem de uma anotação do desenho. Confirme o serviço e a "
                        "quantidade.")
        return (MARCA_FONTE_ANOTACAO + ", não elemento construído — o comprimento "
                "foi medido, mas do desenho da anotação. Confirme o serviço e a quantidade.")
    return (MARCA_FONTE_ANOTACAO + ", não elemento construído — a linha vem de uma "
            "anotação do desenho, não de medição. Confirme o serviço e a quantidade.")


def frase_da_anotacao_apos_zerar(obs, unidade, quantidade) -> str:
    """A observação de uma linha de metro que terminou EM BRANCO, sem a
    afirmação de que o comprimento foi medido. Devolve o texto (igual, se
    não há o que trocar).

    🩸 13/12/2026: a frase nasce no laço dos itens, com a quantidade daquele
    momento. Passadas posteriores zeram a linha (a honestidade do metro
    linear, por exemplo) e a frase ficava. 📏 Das 323 linhas em branco com a
    frase em 90 dias, 24 trazem a marca de uma dessas passadas e 128 não
    trazem marca nenhuma: só a passada final, com a quantidade final, cobre.
    🚫 Não mexe em número nem em selo.
    """
    t = str(obs or "")
    _com = frase_da_fonte_anotacao("ml")
    if _com not in t:
        return t
    if str(unidade or "").strip().lower() not in ("m", "ml", "m.l."):
        return t
    try:
        if float(quantidade or 0) > 0:
            return t
    except (TypeError, ValueError):
        return t
    return t.replace(_com, frase_da_fonte_anotacao("ml", 0))


def layer_sem_nome(layer_name) -> bool:
    """True se o nome do layer não tem LETRA nenhuma ("250", "218", "0").

    🩸 30/09/2026 (job 9a2c5d87): o projetista nomeava os layers pela cor
    (250, 218, 205). O comprimento deles bateu com a linha da IA ("linhas de
    modulação" — ela mesma escreveu que era inferência) e saiu "✓ MEDIDO". Um
    nome sem letra não diz o que o traço é: o número pode ser medido, mas não
    prova o serviço. 📏 90 dias: 1 projeto (este) em 50 linhas assim.
    """
    s = str(layer_name or "").strip()
    return bool(s) and not any(c.isalpha() for c in s)


#: 🩸 22/10/2026 — PERÍMETRO DE TERRENO VIROU PAREDE. Um DWG de 110 KB era só o
#: levantamento do perímetro de um largo (polígono V1…V7, 7 lados = 174,18 m, no
#: layer `CONTORNO`, sem cota nem ambiente). A planilha saiu com 522,6 m² de
#: "fechamento de parede", 522,6 m² de "revestimento de parede" e 174,2 m de
#: "rodapé" — o perímetro × 3 m de pé-direito.
#: 📏 Na história inteira, linhas de parede/revestimento/rodapé com número tiradas
#: SÓ de layer de terreno/limite: 3, todas desse caso. `IFC-Parede-Contorno`
#: (parede de verdade) não pode cair: nome com PAREDE/ALV/WALL/DRY fica de fora,
#: e `CONTORNO` só conta como nome INTEIRO (`SAP_CONTORNO`, `Contornos de Zona`
#: são outra coisa).
_TERRENO_PREFIXO = ("TERRENO", "DIVISA", "LIMITE", "PERIMETRO", "PERÍMETRO",
                    "POLIGONAL", "MATRICULA", "MATRÍCULA", "TOPOGRAF")
_TERRENO_EXATO = {"LOTE", "LOTES"}
_PAREDE_NO_NOME = ("PAREDE", "ALV", "WALL", "DRY", "DIVISOR")
#: o que é obra de verdade no limite do terreno (fica medido)
_RE_OBRA_DE_LIMITE = _re.compile(r"\b(?:muro|mureta|cerca|gradil|alambrado|port[aã]o)\b", _re.I)
_DISCIPLINAS_DE_PAREDE = frozenset({"Fechamentos Verticais", "Revestimentos", "Pisos e Rodapés"})


#: 🩸 22/10/2026 — a "pintura com número" que desligava a pintura derivada do
#: pé-direito era SINALIZAÇÃO DE PISO (faixa de pedestres 253,9 m², piso epóxi).
#: 📏 120 dias: de 34 derivações puladas por "já existe pintura com número", em 2
#: a única pintura com número era de piso/sinalização e havia parede em metro.
_RE_PINTURA_DE_PISO = _re.compile(
    r"\b(?:faixas?|demarca\w*|sinaliza\w*|setas?|vagas?|piso|pisos|pavimento\w*|"
    r"asf[aá]lt\w*|termopl[aá]st\w*|ep[oó]xi\w*|quadra|ciclovia)\b", _re.I)


#: 🩸 23/10/2026 (avaliação evf20fdf, com a chave da pintura ligada): a pintura
#: derivada saiu 400,7 m² = 71,56 m × 2,80 m × 2 — e os 71,56 m eram de
#: "meia-parede (alvenaria baixa)". Parede de meia altura não vai até o teto: o
#: pé-direito inteiro mais que dobra a pintura. 📏 120 d: 28 linhas em 20 projetos
#: com esse tipo de parede em metro (nenhuma derivação de cliente pegou — a trava
#: da pintura com número segurava quase todas).
_RE_PAREDE_DE_MEIA_ALTURA = _re.compile(
    r"\b(?:meia[\s-]?parede|alvenaria\s+baixa|parede\s+baixa|muretas?|peitoril|"
    r"guarda[\s-]?corpo|platibanda|muros?)\b", _re.I)


def parede_de_meia_altura(descricao) -> bool:
    """A linha é de parede que NÃO vai do piso ao teto? Lê a CABEÇA da descrição."""
    cabeca = str(descricao or "").split("—")[0]
    return bool(_RE_PAREDE_DE_MEIA_ALTURA.search(cabeca))


def pintura_e_de_piso_ou_sinalizacao(descricao) -> bool:
    """A linha de "pintura" é de PISO/sinalização (não de parede nem de teto)?
    Lê só a CABEÇA da descrição (antes do travessão), onde mora o que a linha é."""
    cabeca = str(descricao or "").split("—")[0]
    return bool(_RE_PINTURA_DE_PISO.search(cabeca))


def layer_e_limite_de_terreno(layer_name) -> bool:
    """True se o layer é do LIMITE do terreno (lote, divisa, perímetro,
    poligonal, topografia) — não do edifício. Compara por TOKEN."""
    nome = str(layer_name or "").strip().upper()
    if not nome:
        return False
    toks = [t for t in _CARIMBO_SPLIT.split(nome) if t]
    if any(t.startswith(_PAREDE_NO_NOME) for t in toks):
        return False
    if nome == "CONTORNO":
        return True
    return any(t in _TERRENO_EXATO or t.startswith(_TERRENO_PREFIXO) for t in toks)


#: o aviso que a linha ganha — e que a RECUPERAÇÃO de comprimento respeita
#: (`corrigir_comprimento_medido`): sem isso, o rodapé zerado aqui voltava com o
#: mesmo perímetro ("mediu e entregou zero"), medido na avaliação de 23/10.
MARCA_LIMITE_DO_TERRENO = "⚠ FONTE = LIMITE DO TERRENO"


def _nome_de_parede(layer_name) -> bool:
    toks = [t for t in _CARIMBO_SPLIT.split(str(layer_name or "").upper()) if t]
    return any(t.startswith(_PAREDE_NO_NOME) for t in toks)


def parede_tirada_do_limite_do_terreno(disciplina, descricao, layers) -> bool:
    """A linha de parede/revestimento/rodapé tirou o comprimento de layer de
    limite do terreno (e de nenhum layer de parede)? Muro, cerca, gradil e
    portão de divisa são obra — ficam. Em Pisos e Rodapés, só o RODAPÉ: piso de
    lote inteiro pode ser pavimentação de verdade.

    🩸 23/10 (avaliação): a linha de parede citava DOIS layers — `CONTORNO` e
    `MEDIDAS` (as cotas que somam o perímetro) — e o "todos de terreno" a
    deixava passar com 522,6 m². Basta UM de terreno, desde que nenhum citado
    tenha nome de parede."""
    disc = str(disciplina or "")
    if disc not in _DISCIPLINAS_DE_PAREDE:
        return False
    desc = str(descricao or "")
    if disc == "Pisos e Rodapés" and "rodap" not in desc.lower():
        return False
    if _RE_OBRA_DE_LIMITE.search(desc):
        return False
    lys = [l for l in (layers or []) if l]
    if not lys or any(_nome_de_parede(l) for l in lys):
        return False
    return any(layer_e_limite_de_terreno(l) for l in lys)


def layers_que_nao_provam(metadata) -> set:
    """Layers (em MAIÚSCULAS) cujo comprimento não prova quantidade, pela prova
    do próprio desenho: os de COTA explodida e os que são só a BORDA de peças
    repetidas (`dwg_extractor.layers_de_cota_explodida` /
    `layers_de_borda_de_objeto`). 🩸 30/09 (job 9a2c5d87)."""
    md = metadata or {}
    out = set()
    # 30/09 (H34): o tubo em face dupla — a soma é das duas paredes
    # 01/10 (H76): o layer de conexão cujo metro é o contorno das peças
    # 04/10 (E12): a parede de mais de 40 cm somada pelas duas faces
    # 04/10 (E14): o layer cujo metro é a grade de uma tabela desenhada
    # 19/10: o layer DESLIGADO ou CONGELADO no desenho (não sai na prancha)
    for k in ("layers_de_cota", "layers_de_borda", "tubos_em_face_dupla",
              "layers_contorno_de_peca", "layers_moldura_ou_limite",
              "layers_esteira_por_travessa", "parede_espessa_pelas_faces",
              "layers_grade_de_tabela", "layers_em_faixa", "layers_desligados_medidos"):
        for ly in (md.get(k) or {}):
            out.add(str(ly).strip().upper())
    return out


# ─── Área total lida do QUADRO DE ÁREAS, por regra (08/08/2026) ──────────────
# 🚨 POR QUE existe: a área total do projeto sai HOJE só da IA lendo o quadro de
# áreas da prancha. Medido em 08/08 — o MESMO arquivo, rodado duas vezes no
# mesmo motor, deu **458,54 m² e 177 m²**. E a temperatura já é 0 (conferido no
# /api/health): temperatura zero é decodificação gulosa, não garantia de
# determinismo. Não existe flag que conserte.
#
# 🔑 A conclusão que isso força: número que dá pra ler por REGRA não deveria ser
# lido por modelo de linguagem. O quadro de áreas é TEXTO dentro do DXF — o
# motor já extrai esses textos e os manda pro prompt. Ler daqui é determinístico
# e de graça.
#
# ⚠️ Isto NÃO substitui a IA: entra como mais uma leitura no consenso
# (`_pick_area_consensus`), que já agrupa por ±5% e tira a moda. Se o quadro não
# existir ou não casar, nada muda — o comportamento antigo continua.
_RE_AREA_QUADRO = _re.compile(
    r"(?ix)"
    r"\b(?:a|[áa]rea)\s*\.?\s*"                       # "A." ou "ÁREA"
    r"(total|constru[íi]da|constr\.?|do\s+terreno|terreno|[úu]til|privativa)?"
    r"\s*[:=]?\s*"
    r"([0-9][0-9\.,]{1,14})"                          # o número, formato pt-BR
    r"\s*(?:m2|m²|m\^2)\b"                            # exige a unidade
)

# Rótulos que NÃO são a área do projeto — terreno é o lote, não a construção.
_AREA_ROTULO_IGNORAR = ("terreno", "do terreno")


def areas_do_texto_da_prancha_rotuladas(textos):
    """Como `areas_do_texto_da_prancha`, mas devolve (rótulo, valor).

    🚨 20/09/2026 — POR QUE O RÓTULO PRECISA SAIR DAQUI. O regex captura de
    propósito `total`, `construída`, `útil` e `privativa` (só o terreno é
    descartado), então a lista de valores mistura os AMBIENTES com as linhas de
    TOTAL do próprio quadro. Enquanto o único consumidor era o consenso de área
    total, tanto fazia. Passou a não dar: a régua do recorte de ambientes
    compara essa lista com o que a geometria recortou, e uma linha "ÁREA TOTAL
    2.350 m²" entrando como ambiente faz a soma do autor dar quase o dobro do
    próprio total — e vira "ambiente acima do teto de 500" que não existe.

    🪤 É a regra dos 100% logo abaixo, de novo: numa lista PLANA o pai não pode
    ser irmão do filho. Aqui o pai vinha sem crachá.

    Rótulo normalizado e CURTO ('', 'total', 'construida', 'util',
    'privativa'); nunca o texto que o autor escreveu — o repositório é público
    e esta lista vai pro log.
    """
    achados = []
    for t in (textos or []):
        s = str(t or "")
        if not s or "m" not in s.lower():
            continue
        for m in _RE_AREA_QUADRO.finditer(s):
            rotulo = (m.group(1) or "").strip().lower()
            if any(r in rotulo for r in _AREA_ROTULO_IGNORAR):
                continue
            v = num_br_para_float(m.group(2))
            if v and 1.0 <= v <= 1_000_000.0:
                if rotulo.startswith("constr"):
                    rotulo = "construida"
                elif rotulo.startswith(("util", "útil")):
                    rotulo = "util"
                elif rotulo.startswith("privativa"):
                    rotulo = "privativa"
                elif rotulo.startswith("total"):
                    rotulo = "total"
                else:
                    rotulo = ""
                achados.append((rotulo, v))
    return achados


def areas_do_texto_da_prancha(textos):
    """Extrai candidatos a ÁREA TOTAL do texto da prancha, sem IA.

    Recebe uma lista de strings (os TEXT/MTEXT do DXF) e devolve lista de
    floats em m², já com o parser pt-BR único (`num_br_para_float`).

    🪤 Descarta 'área do terreno' de propósito: é o lote, não a obra — usar isso
    como área do projeto infla tudo que depende dela.
    🪤 Descarta valores absurdos (>1.000.000 m²), que em prancha normalmente são
    número de cota ou coordenada capturados por engano.
    🔑 Assinatura e retorno INALTERADOS de propósito: o consenso de área e o
    ramo `len(_ar)==1` do `process_job` dependem exatamente disto. Quem precisa
    saber o que é ambiente e o que é total usa a versão rotulada acima.
    """
    return [v for _rotulo, v in areas_do_texto_da_prancha_rotuladas(textos)]


# ── Regra dos 100%: numa lista PLANA, o pai não pode ser irmão do filho ──────
#
# Princípio clássico de EAP/WBS: a soma dos filhos fecha o pai, e nenhum
# entregável aparece em dois ramos. A planilha do AI.arq é uma lista PLANA — não
# existe coluna de pai. Quando o motor entrega uma linha que É UM TOTAL ao lado
# das linhas que a compõem, quem soma a coluna conta DUAS VEZES o mesmo serviço.
#
# Medido em 08/08/2026 sobre 69 projetos reais (contas de teste fora):
#   7f7ef56a  "SUBTOTAL — Concreto C25/30 — Todas as sapatas"  12,4 m³ vs 2 sapatas  = 14,3 m³
#   66ebe2d9  "Armadura total de aço — peso total conforme"   362,7 kg vs 4 armaduras = 262,5 kg
#   1d995d72  "Quartos — área total dos quartos do pavimento" 124,4 m² vs 6 quartos   = 120,7 m²
#   d7c82c39  "Forro — ... área total"                        335,4 m² vs 1 parte     = 335,4 m² (idêntico)
#
# 🪤 Unidade "vb" fica DE FORA: verba é sempre 1, então "total=1 / parte=1" casa
#    sempre e não prova nada — eram 8 dos 17 casos brutos, todos ruído.
# 🪤 A palavra "geral" sozinha NÃO conta como total: "tomadas de uso geral" é
#    tipo de tomada, não somatório (falso positivo real, job 60837aaf).
# 🪤 Compara só entre IRMÃS de verdade — mesma unidade E mesma disciplina. Sem
#    isso, "área total" casaria com a soma de qualquer m² do projeto.
#
# A regra só APONTA. Quem aplica (main.py) rebaixa confirmado→estimado e escreve
# o aviso; NUNCA apaga, soma nem move quantidade — decidir qual das duas linhas
# fica seria adivinhar. Mesmo desenho de `is_unit_mismatch_countable`.

# 🪤 É `tota(?:l|is)`, NÃO `totais?` — "totais?" quer dizer "totai" + s opcional e
# nunca casa com "total". O teste da camada 1 pegou; a olho passaria batido.
_RE_LINHA_TOTAL = _re.compile(
    r"(?i)\b(?:sub\s*-?\s*)?tota(?:l|is)\b|\bsomat[óo]rios?\b|\bsoma\s+d[eoa]s?\b")

# Unidade sem grandeza: "1" casa com "1" e não prova nada.
UNIDADES_SEM_GRANDEZA = {"", "vb", "vb.", "verba", "cj", "cj.", "gl", "un.g"}


# ── Contagem de texto repetido: o número que a gente jogava fora ─────────────
#
# 🐛 O extrator fazia `set(textos)` antes de montar o prompt. Isso DESTRUÍA a
# contagem: se "Bebedouro" aparecia 7× na prancha, a IA via a palavra UMA vez e
# devolvia quantidade 0 — "Quantidade não indicada explicitamente".
#
# Medido em 08/08/2026 nos 69 projetos reais: **1.080 de 3.408 linhas zeradas
# (31,7%)**, e **514 delas (47,6%) já citavam a camada de origem**. Dessas, 468
# seguem exatamente este molde:
#     "Fonte: texto layer 'txt' — 'Bebedouro'. Quantidade não indicada."
# Ou seja: o motor sabia O QUÊ e ONDE, e mesmo assim entregou zero.
#
# 🔑 Regra da casa (08/08): número que dá pra CONTAR não pode depender de IA.
# Contar quantas vezes o texto aparece é determinístico — sai do arquivo.
#
# 🪤 Isto conta OCORRÊNCIA DE TEXTO, não objeto. Duas etiquetas podem apontar o
# mesmo equipamento, e um título se repete em toda prancha. Por isso entra no
# prompt como EVIDÊNCIA FORTE, nunca como verdade — a regra dura nº1 continua
# valendo: só vira "confirmado" o que foi medido na geometria.

# 🪤 Cota de nível repetida NÃO é contagem de objeto. Medido no DXF real
# AFP-AQ-LO-229 em 08/08: os 2 textos mais repetidos eram "+0,00" (×18) e
# "+0,01" (×18) — 18 marcações de nível, zero objetos. Se isso entrasse como
# evidência de quantidade, a IA criaria "18 unidades" do nada.
# 🪤 Aceita espaço NO MEIO: fragmento de cota vem como "4, 42" ou "6,28 32" e
# escapava do padrão antigo (`[\d.,]*` sem \s), casando com área de região.
_RE_SO_NUMERO = _re.compile(r"^[+\-±]?\s*\d[\d.,\s]*$")

# 🪤 Cabeçalho de quadro/legenda repete uma vez por linha da tabela e NÃO é item.
# Visto nas pranchas reais 0326.CGR e 0226.HWB em 08/08: "descrição" ×4,
# "legenda" ×4, "observações" ×4, "repr." ×4 — são as colunas do quadro.
# 🚨 Sem isto, o ×N que eu acabei de ligar PIORA o problema: antes a palavra
# aparecia solta; agora vem com "×4" do lado, parecendo quantidade.
# Só casa a palavra SOZINHA — "Descrição do forro" continua contando.
_CABECALHO_DE_QUADRO = {
    "descricao", "descricoes", "legenda", "legendas", "observacao", "observacoes",
    "obs", "repr", "representacao", "quantidade", "quant", "qtd", "qtde",
    "item", "itens", "unid", "unidade", "un", "und", "codigo", "cod",
    "referencia", "ref", "tipo", "nome", "area", "escala", "data", "folha",
    "prancha", "revisao", "rev", "total", "subtotal", "material", "acabamento",
}


def _sem_acento(s):
    _t = _ud.normalize("NFKD", str(s or ""))
    return "".join(c for c in _t if not _ud.combining(c))


def texto_conta_objeto(s):
    """False quando repetir o texto NÃO diz quantos objetos existem:
    (a) texto que é só número — cota, nível, elevação;
    (b) cabeçalho de quadro/legenda isolado — "Descrição", "Qtd", "Obs".
    True para rótulo de verdade ("LM1", "Bebedouro", "Porta PM2")."""
    t = " ".join(str(s or "").split())
    if _RE_SO_NUMERO.match(t):
        return False
    chave = _sem_acento(t).lower().strip(" .:;-–—()[]")
    return chave not in _CABECALHO_DE_QUADRO


def contar_textos_repetidos(texts, min_len=3):
    """Agrupa textos iguais (ignorando caixa e espaço repetido) e devolve
    [(forma_mais_comum, n)] ordenado por n DESC e depois alfabético.

    A ordem importa: quem corta a lista em N pega primeiro os mais repetidos —
    justamente os contáveis. Ordenar alfabeticamente (o que o código antigo
    fazia) descartava os repetidos por acaso da letra inicial.
    """
    grupos = {}
    for t in (texts or []):
        s = " ".join(str(t if t is not None else "").split())
        if len(s) < min_len:
            continue
        grupos.setdefault(s.casefold(), {})
        grupos[s.casefold()][s] = grupos[s.casefold()].get(s, 0) + 1

    saida = []
    for _k, formas in grupos.items():
        # forma mais frequente; empate resolve pela que vem antes, pra ser estável
        forma = sorted(formas.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        saida.append((forma, sum(formas.values())))
    saida.sort(key=lambda x: (-x[1], x[0].casefold()))
    return saida


# ── Unidade do item × unidade oficial do SINAPI ──────────────────────────────
#
# 🔑 A tabela `sinapi_composicao` tem 10.284 serviços com a UNIDADE OFICIAL de
# cada um, está no banco desde abril e nunca foi usada pra conferir nada. Quando
# a IA escolhe um código SINAPI cuja unidade é M2 e a nossa linha sai em `ml`,
# uma das duas está errada — e isso dá pra ver de graça.
#
# Medido em 09/08: 8,9% dos itens em m² tinham a unidade CONVERTIDA de `ml`/`un`
# pelo próprio motor ("Unidade ajustada de ml para m²"), ~6.971 m² fabricados.
#
# ⚖️ SÓ AVISA, nunca rebaixa nem corrige. Motivo: o conflito diz que UMA das
# duas está errada, não QUAL. O código SINAPI foi escolhido por IA e é o lado
# menos confiável — rebaixar puniria medição boa por causa de um match ruim.
# Mesma doutrina da calibração por densidade (regra dura nº3: ratio ALERTA).

# Grandeza de cada unidade. O que não está aqui é incomparável de propósito:
# 'vb'/'cj' (verba, conjunto) são coringas nossos, 'H'/'MES'/'CHP'/'CHI' são
# mão de obra e equipamento do SINAPI e nunca descrevem um item de prancha.
_GRANDEZA_DA_UNIDADE = {
    "m2": "area", "m²": "area", "m2.": "area", "m².": "area",
    "m3": "volume", "m³": "volume",
    "m": "comprimento", "ml": "comprimento", "mts": "comprimento",
    "metro": "comprimento", "metros": "comprimento", "m linear": "comprimento",
    "un": "contagem", "und": "contagem", "unid": "contagem", "pc": "contagem",
    "pç": "contagem", "peca": "contagem", "peça": "contagem",
    "kg": "massa", "t": "massa", "ton": "massa",
    "l": "capacidade", "lt": "capacidade", "litro": "capacidade",
}


def grandeza_da_unidade(u):
    """'m²'→'area', 'ML'→'comprimento', 'vb'→None (incomparável)."""
    return _GRANDEZA_DA_UNIDADE.get(" ".join(str(u or "").split()).lower())


# 🪤 As chaves de `_GRANDEZA_DA_UNIDADE` são identificadores internos e
# aparecem SEM acento ("area"). Esta linha vai pra observação que o cliente lê
# na planilha — nome interno na cara dele é desleixo visível.
_NOME_DA_GRANDEZA = {
    "area": "área", "volume": "volume", "comprimento": "comprimento",
    "contagem": "contagem", "massa": "massa", "capacidade": "capacidade",
}


#: 🩸 30/09/2026 (H4 do estudo do acervo): PISO TÁTIL contado em peça (bloco
#: da placa) e orçado em m² saía EM BRANCO pela régua abaixo — 41 de 50 linhas
#: de piso tátil em m² em 90 dias. Quando a descrição diz o tamanho da placa
#: ("placa 40×40 cm", "módulo 25×25cm", "20×20"), contagem × área da placa é
#: CONTA com dado do próprio projeto — sai estimada, com a conta escrita.
_RE_PISO_TATIL = _re.compile(r"t[aá]til|podot", _re.IGNORECASE)
_RE_TAMANHO_DA_PLACA = _re.compile(r"(?<![\d,.])(\d{2,3})\s*[x×X]\s*(\d{2,3})(?![\d,.])\s*(?:cm)?")
_PLACA_CM = (10, 100)


def placa_de_piso_tatil(descricao):
    """(a_cm, b_cm) da placa de PISO TÁTIL escrita na descrição, ou None."""
    d = str(descricao or "")
    if not _RE_PISO_TATIL.search(d):
        return None
    m = _RE_TAMANHO_DA_PLACA.search(d)
    if not m:
        return None
    a, b = int(m.group(1)), int(m.group(2))
    if not (_PLACA_CM[0] <= a <= _PLACA_CM[1] and _PLACA_CM[0] <= b <= _PLACA_CM[1]):
        return None
    return a, b


def quantidade_apos_troca_de_unidade(qtd, de, para, descricao=""):
    """A unidade da linha foi reescrita. O número sobrevive? Devolve (qtd, nota).

    🩸 14/09/2026 — MEDIDO na base: o motor reescreveu a unidade de **550
    linhas mudando a GRANDEZA FÍSICA**, e **235 delas saíram COM número** —
    o mesmo número, agora medindo outra coisa:

      · 1.200 m de cabo 3×2,5mm²  →  "1.200 **un**"
      · 1.634 m² de rede de sprinkler → "1.634 **un**"
      · 1.505 m de PERÍMETRO de parede → "1.505 **m²**" de revestimento
      · 1.999 kg de aço CA-50 → "1.999 **un**"

    Isto é pior que linha vazia: vazia o cliente preenche, com número ele
    ORÇA. O próprio motor já chamava o efeito pelo nome desde 09/08, na
    observação acima: *"~6.971 m² fabricados"*.

    🔑 A reescrita em si está CERTA e fica: piso se orça em m², não em ml.
    O que não pode é o número atravessar a troca. Metro não vira unidade, e
    converter exigiria um dado que a planta não deu (largura, bitola, peso
    por metro). Então a quantidade vai a ZERO — que é a pergunta honesta,
    a mesma doutrina da derivação de pintura — e o número lido fica escrito
    na observação, pra não perder o levantamento.

    🪤 Troca que NÃO muda a grandeza passa intacta: `cj`→`un`, `m`→`ml`,
    `kg`→`kg` são 138 linhas de puro rótulo e o número continua valendo.
    Unidade incomparável (`vb`, `%`, `mês`) também passa: na dúvida, cala.

    🪤 A nota vai na FRENTE: `revisao.html` mostra só os 110 primeiros
    caracteres da observação e o resto fica num hover que não existe no
    celular.
    """
    try:
        q = float(qtd or 0)
    except (TypeError, ValueError):
        return qtd, ""
    if q <= 0:
        return qtd, ""
    g_de, g_para = grandeza_da_unidade(de), grandeza_da_unidade(para)
    if g_de is None or g_para is None or g_de == g_para:
        return qtd, ""          # só rótulo, ou incomparável: o número vale
    _n = ("%g" % q) if q == int(q) else ("%.2f" % q)
    if g_de == "contagem" and g_para == "area" and q == int(q):
        _pl = placa_de_piso_tatil(descricao)
        if _pl:
            _m2 = round(q * _pl[0] * _pl[1] / 10000.0, 2)
            return _m2, (
                "⚠ CONTA, não medida: %s placas × %d × %d cm (tamanho lido na descrição) "
                "= %.2f m² — confira o tamanho e se cada peça contada é UMA placa."
                % (_n, _pl[0], _pl[1], _m2))
    return 0, (
        "⚠ QUANTIDADE EM BRANCO DE PROPÓSITO: a leitura levantou %s %s, e este "
        "item se mede em %s — %s e %s são grandezas diferentes, e converter "
        "exigiria um dado que a planta não dá. Preferimos deixar em branco a "
        "entregar um número que mede outra coisa."
        % (_n, de, para, _NOME_DA_GRANDEZA.get(g_de, g_de),
           _NOME_DA_GRANDEZA.get(g_para, g_para)))


#: O começo da nota da linha que ficou em unidade. A fusão de linhas iguais
#: procura esta marca para não trocar a unidade depois (ver `main.py`,
#: "Fundir família"): sem isso, duas linhas "Soleira — 4 un" fundidas
#: sairiam "4 ml", o número de contagem carimbado em metro.
MARCA_CONTAGEM_MANTIDA = "ℹ CONTAGEM DE PEÇAS"


def nota_da_contagem_mantida(quantidade, de, para) -> str:
    """A frase da linha que ficou em unidade (vai na FRENTE da observação)."""
    try:
        q = float(quantidade)
        _n = ("%g" % q) if q == int(q) else ("%.2f" % q)
    except (TypeError, ValueError):
        _n = str(quantidade)
    _g = _NOME_DA_GRANDEZA.get(grandeza_da_unidade(para), "medida")
    return (MARCA_CONTAGEM_MANTIDA + ", não %s: a leitura contou %s %s no desenho. "
            "Este item costuma ser orçado em %s: multiplique pelo tamanho da peça "
            "antes de precificar." % (_g, _n, str(de or "un").strip(), str(para).strip()))


def unidade_da_fusao_com_contagem_mantida(unidades, observacoes, escolhida):
    """A unidade da linha fundida. Se todas as linhas da família têm a MESMA
    unidade e alguma carrega a nota da contagem mantida, a unidade fica;
    senão vale a `escolhida` (a de antes)."""
    us = {" ".join(str(u or "").split()).lower() for u in (unidades or [])}
    if len(us) != 1:
        return escolhida
    if not any(MARCA_CONTAGEM_MANTIDA in str(o or "") for o in (observacoes or [])):
        return escolhida
    return list(unidades)[0]


def contagem_que_a_troca_de_unidade_zeraria(obs, quantidade, de, para, blocos,
                                            descricao="") -> str:
    """A linha é a CONTAGEM de um bloco que a extração também contou, e a
    troca de unidade pelo nome do item ia zerá-la? Devolve o nome do bloco,
    ou "".

    🩸 13/12/2026: "Soleira de granito — 4 un", fonte "4 INSERTs do bloco
    SOLEIRA". `_normalize_unit_for_item` troca para `ml` (soleira é palavra
    de item linear) e `quantidade_apos_troca_de_unidade` zera, porque
    contagem não é comprimento. As duas regras estão certas sozinhas; juntas
    tiram da coluna uma contagem que o desenho prova.
    📏 90 dias, CAD: 402 linhas (soleira 157 em 16 projetos, perfil 73, piso
    53, eletrocalha 31); em 393 a observação cita o bloco. O cliente editou
    9 e preencheu as 9.

    🔑 A prova é a de `contagem_de_bloco_citada`: o bloco citado existe na
    extração E a quantidade é IGUAL à contagem dele. Contar é base legítima
    de qualquer item físico (`tipo_de_conflito_de_unidade`, 04/09): a linha
    em `un` contra um serviço em metro recebe o aviso de base de medição.
    🪤 O piso tátil com a placa escrita na descrição fica de fora: ali a
    troca já vira conta (peças × placa), que é melhor que a contagem.
    """
    if grandeza_da_unidade(de) != "contagem":
        return ""
    g_para = grandeza_da_unidade(para)
    if g_para in (None, "contagem"):
        return ""
    if g_para == "area" and placa_de_piso_tatil(descricao):
        return ""
    return contagem_de_bloco_citada(obs, quantidade, de, blocos) or ""


def unidade_conflita_com_sinapi(unidade_item, unidade_sinapi):
    """True quando as duas descrevem GRANDEZAS diferentes (área × comprimento,
    contagem × área...). False quando batem, quando são a mesma grandeza, ou
    quando qualquer uma é incomparável — na dúvida, cala a boca."""
    return tipo_de_conflito_de_unidade(unidade_item, unidade_sinapi) is not None


# Grandezas em que NOSSO lado é o suspeito: medir comprimento, área ou volume
# é afirmar uma dimensão do desenho. Contar não é — contar é sempre uma base
# legítima, e o SINAPI só usa outra pra precificar.
_NOSSAS_GRANDEZAS_DIMENSIONAIS = ("comprimento", "area", "volume")


def tipo_de_conflito_de_unidade(unidade_item, unidade_sinapi):
    """Que TIPO de divergência é esta? `None` = nenhuma.

    Devolve `"base"` quando as duas medidas são plausíveis e só diferem de
    base (a gente CONTA janela, o SINAPI PRECIFICA por m²), ou `"grandeza"`
    quando o lado suspeito é o NOSSO — medimos uma dimensão que não é a do
    serviço.

    🩸 04/09/2026, do 1º projeto da cliente-22. Ela recebeu, e
    apagou em 3 minutos, uma linha com a nossa própria observação:

        "⚠ CONFERIR A UNIDADE: o serviço SINAPI 103689 é medido em M2, e
         esta linha saiu em un. Uma das duas está errada."

    🔑 MEDIDO na base: **160 itens, 39 projetos, 29 clientes** receberam esse
    aviso. E **89 deles (56%) são FALSO ALARME** — "Janela maxim-ar, 46 un"
    contra M2, "Bloco cerâmico, un" contra M2, "Estaca, 187 un" contra M.
    Contar janela está certo; a SINAPI é que precifica por área. Nenhuma das
    duas está errada, e a gente afirmava que uma estava.

    🪤 Alarme que grita 56% à toa é [[alarme sem controle]]: ensina o cliente a
    ignorar — e dilui os **27 casos reais** (11 clientes), que são justamente
    os "Ripas de madeira 1,18 ml" contra M2, onde a gente pegou o comprimento
    de um layer e chamou de item de área.

    🪤 A assimetria NÃO é "contagem nunca conflita". É quem mediu: se NÓS
    dissemos comprimento/área/volume e o serviço é de outra grandeza, o número
    é de outra coisa. Se nós CONTAMOS, contar é base legítima pra qualquer
    item físico. Conferido contra a matriz inteira do banco antes de escrever.
    """
    _a = grandeza_da_unidade(unidade_item)
    _b = grandeza_da_unidade(unidade_sinapi)
    if not _a or not _b or _a == _b:
        return None
    if _a in _NOSSAS_GRANDEZAS_DIMENSIONAIS:
        return "grandeza"
    return "base"


# ── O elo que faltava: o RÓTULO está dentro de QUAL região? ──────────────────
#
# 🔑 O motor sabia as duas metades e nunca as juntava:
#   "texto 'PISO CERÂMICO' no layer 'txt'"        → O QUÊ
#   "contorno fechado no layer 'ARQ' = 289,97 m²" → QUANTO
# Medido em 09/08: 1.080 de 3.408 linhas (31,7%) saem ZERADAS, e 514 delas já
# citam a camada de origem. O motor sabe o quê e onde, e entrega zero.
#
# É o mesmo mecanismo que os líderes chineses de 算量 usam (Glodon: 提取边线 +
# 提取标注 e cruza) e que o paper de Zhao et al. (Automation in Construction 180,
# 2025) mediu em 20.306/20.306 trechos com 1,83% de desvio.
#
# ⚖️ Aqui a regra só PROPÕE o par. Quem decide usar é o prompt — e a linha
# resultante sai `estimado`, nunca `confirmado`: o texto estar dentro da região
# é forte indício de que fala dela, não prova.

def casar_texto_com_regiao(textos, regioes, max_por_regiao=1, min_preenchimento=0.55):
    """Para cada região fechada, acha o texto que cai DENTRO dela.

    `textos`:  itens com `.position` (x, y) e `.text`/`.layer`
    `regioes`: itens com `.bbox` (x_min, y_min, x_max, y_max), `.area`, `.layer`

    Devolve [{area, layer_da_regiao, texto, layer_do_texto, na_vista}] — só os pares.
    `na_vista` é a marca da REGIÃO que casou (a leitura por folha a pôs dentro de
    um corte/elevação): quem lista o par decide o que fazer com ela.

    🪤 Casa com a MENOR região que contém o texto. Sem isso, o contorno do
    pavimento inteiro engoliria todos os rótulos e cada cômodo receberia a área
    do andar — erro pior que não medir.
    🪤 Região sem bbox fica de fora, não chuta.
    🪤 EXIGE PREENCHIMENTO (`min_preenchimento`): retângulo NÃO é a forma. Uma
    hachura em L, em anel ou espalhada tem um retângulo enorme que engole texto
    que não é dela — medido em 09/08 numa prancha real: "Nome No Carimbo" (nome no
    carimbo) casou com 982 m² e "proj. armário" com 2.768 m². Se a área real
    ocupa pouco do próprio retângulo, o retângulo não diz nada sobre o que está
    dentro. Fill = area / (largura × altura).
    🪤 Texto que não nomeia objeto (só número, cabeçalho de quadro) fica de fora
    — reusa `texto_conta_objeto`, a mesma trava da contagem de repetidos.
    """
    _regs = []
    for r in (regioes or []):
        b = getattr(r, "bbox", None) or (r.get("bbox") if isinstance(r, dict) else None)
        a = getattr(r, "area", None) if not isinstance(r, dict) else r.get("area")
        if not b or len(b) != 4 or not a or a <= 0:
            continue
        _pat = (getattr(r, "pattern", "") if not isinstance(r, dict) else r.get("pattern")) or ""
        _larg, _alt = float(b[2]) - float(b[0]), float(b[3]) - float(b[1])
        if _larg <= 0 or _alt <= 0:
            continue
        # 🪤 A trava do preenchimento: forma esparsa tem retângulo mentiroso.
        # 🚨 O valor vem PRONTO do extrator (`preenchimento`), NUNCA calculado
        # aqui: `area` está em m² e `bbox` na unidade crua do desenho — dividir
        # um pelo outro deu 0,000 em 310 de 310 hachuras reais. Se o campo não
        # existir (dado antigo/dict de teste), calcula pelo bbox assumindo que
        # as duas estão na mesma unidade.
        _fill = (getattr(r, "preenchimento", None) if not isinstance(r, dict)
                 else r.get("preenchimento"))
        if _fill is None:
            _fill = float(a) / (_larg * _alt)
        if float(_fill) < min_preenchimento:
            continue
        _regs.append((float(b[0]), float(b[1]), float(b[2]), float(b[3]), float(a),
                      (getattr(r, "layer", "") if not isinstance(r, dict) else r.get("layer")) or "",
                      "contorno fechado" if "contorno" in _pat.lower() else "hachura",
                      bool(getattr(r, "na_vista", False) if not isinstance(r, dict)
                           else r.get("na_vista"))))
    if not _regs:
        return []
    # menor primeiro: o cômodo ganha do pavimento
    _regs.sort(key=lambda z: (z[2] - z[0]) * (z[3] - z[1]))

    usados, pares = {}, []
    for t in (textos or []):
        p = getattr(t, "position", None) if not isinstance(t, dict) else t.get("position")
        s = (getattr(t, "text", "") if not isinstance(t, dict) else t.get("text")) or ""
        if not p or len(p) < 2 or not str(s).strip():
            continue
        # Só número ou cabeçalho de quadro não nomeia objeto — mesma trava da
        # contagem de repetidos. Mata par tipo "4, 42" → 31,87 m².
        if not texto_conta_objeto(s):
            continue
        x, y = float(p[0]), float(p[1])
        for i, (x0, y0, x1, y1, a, ly, orig, vista) in enumerate(_regs):
            if x0 <= x <= x1 and y0 <= y <= y1:
                if usados.get(i, 0) >= max_por_regiao:
                    break
                usados[i] = usados.get(i, 0) + 1
                pares.append({
                    "area": round(a, 2),
                    "layer_da_regiao": ly,
                    "origem": orig,
                    "texto": " ".join(str(s).split())[:80],
                    "layer_do_texto": (getattr(t, "layer", "") if not isinstance(t, dict)
                                       else t.get("layer")) or "",
                    "na_vista": vista,
                })
                break
    return pares


# ══════════════════════════════════════════════════════════════════════
#  UNIDADE IMPERIAL EM PROJETO BRASILEIRO — desconfiar, nunca corrigir
#
# Medido em 10/08/2026 no `error_log` (stage motor:unidade): 9 pranchas
# declararam Polegadas — 7 da escola pública da cliente-16 (349e75a5) e 2 de outros
# clientes. As 7 da cliente-16 são TODAS as elétricas do projeto: não é arquivo
# estragado, é o template de elétrica do projetista saindo em polegada.
# Nas nove, `cotas=-`: nenhuma tinha cota pra confirmar nem desmentir o
# cabeçalho, e nenhuma foi corrigida.
#
# Escola pública brasileira não é desenhada em polegada. Se o desenho está em
# mm e a gente aplica 0,0254, cada medida sai 25,4× maior.
#
# 🚨 SÓ AVISA. Adivinhar "deve ser mm" seria copiar valor de outro contexto
# (regra dura nº3) — e é o mesmo tipo de conserto esperto que 3 céticos
# derrubaram em 10/08 no resgate da linha zerada. Quem prova escala é a cota da
# prancha; sem ela, quem decide é o cliente.
_IMPERIAIS_INSUNITS = {
    1: ("polegadas", 0.0254),
    2: ("pés", 0.3048),
    3: ("milhas", 1609.344),
    8: ("micropolegadas", 0.0000254),
    10: ("jardas", 0.9144),
}


def aviso_unidade_imperial(insunits, dim_status=None):
    """Frase de alerta quando o cabeçalho declara unidade imperial e as cotas
    NÃO provaram a escala. Devolve None quando não há o que avisar.

    `dim_status`: resultado da validação por cotas — 'validada' ou 'corrigida'
    significam escala provada, e aí não se avisa nada.
    """
    try:
        _ins = int(insunits)
    except (TypeError, ValueError):
        return None
    if _ins not in _IMPERIAIS_INSUNITS:
        return None
    # 01/10 (H56): corrigida pela plausibilidade (a letra) ou pelo DIMLFAC, o
    # "saem cerca de 25× maiores" fica falso — quem fala é a mensagem da correção
    if dim_status in ("validada", "corrigida", "corrigida_lfac", "corrigida_plausibilidade"):
        return None
    nome, fator = _IMPERIAIS_INSUNITS[_ins]
    return (f"o cabeçalho do arquivo declara {nome} (unidade imperial) e a "
            f"prancha não tem cota que confirme a escala. Em projeto brasileiro "
            f"isso costuma ser configuração do CAD, não o desenho: se estiver "
            f"errado, as medidas desta prancha saem cerca de {fator / 0.001:.0f}× "
            f"maiores que o real. Confira a escala antes de orçar")


# ══════════════════════════════════════════════════════════════════════
#  SELO BRANCO COM QUANTIDADE ZERO — é contradição, não é medição
#
# 🚨 Regra dura nº1 pelo avesso. O BRANCO ("✓ MEDIDO do CAD") é a afirmação
# mais forte da planilha: este número saiu da geometria. Uma linha branca com
# quantidade 0 afirma duas coisas incompatíveis — que o motor mediu, e que o
# resultado é nada. O cliente lê "medido: 0" e conclui que o serviço não
# existe no projeto, quando a verdade é que a gente não conseguiu medir.
#
# Achado em 10/08/2026 no 1º projeto da cliente-16 (349e75a5, escola pública de 14
# pranchas): 4 linhas brancas com 0 — e a observação de cada uma CARREGAVA o
# número medido ("área de contorno fechado no layer ARQ-COBERTURA = 752,21
# m²"; "comprimento do layer 'EL-Condutos (Teto)' = 79,65 m"). O número se
# perdeu entre a medição e a coluna; o selo ficou para trás.
#
# 🪤 Não é só descuido do modelo. `_apply_area_honesty` (main.py:4337) zera a
# quantidade DE PROPÓSITO quando a área veio de Vision e não da geometria, e
# esse ramo não toca no selo — enquanto o ramo vizinho, que preenche, rebaixa
# pra estimado (linha 4327). Mas aquele caminho só olha unidade de ÁREA, e 3
# das 4 linhas da cliente-16 eram `ml`. Por isso a regra mora AQUI, no fim da
# esteira e valendo pra qualquer origem, em vez de remendar um por um os
# caminhos que zeram.
#
# 🚨 Esta regra NUNCA inventa número — tentar adivinhar a quantidade a partir
# da observação foi proposto em 10/08 e MORREU sob 3 céticos em dado real
# (ver `corrigir_comprimento_medido` e o bloco de _RE_BASE_DE_CALCULO). Aqui
# só se desfaz uma afirmação que o projeto não sustenta: cai o branco, a
# linha vira laranja "a confirmar", e a quantidade continua exatamente 0.
def selos_sem_medida(items):
    """Índices das linhas seladas como MEDIDAS que saíram sem quantidade.

    `items`: lista de dicts ou de objetos com confidence/quantity.
    Devolve lista de dicts {indice, descricao, unidade} — na ordem original.
    """
    achados = []
    for i, it in enumerate(items or []):
        selo = _campo_do_item(it, "confidence", "")
        selo = str(getattr(selo, "value", selo) or "").strip().lower()
        if selo != "confirmado":
            continue
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            q = 0.0
        if q > 0:
            continue
        achados.append({
            "indice": i,
            "descricao": str(_campo_do_item(it, "description", "") or "")[:60],
            "unidade": str(_campo_do_item(it, "unit", "") or "").strip(),
        })
    return achados


#: Grandezas em que dois números iguais com casas decimais quase nunca são acaso.
_UNIDADES_DE_GRANDEZA_REPETIDA = frozenset({
    "m", "ml", "m²", "m2", "m³", "m3", "kg"})
#: Palavras de abertura que não dizem o serviço ("Fornecimento e assentamento
#: de porcelanato" é porcelanato).
_ABERTURA_SEM_SERVICO = frozenset({
    "fornecimento", "instalacao", "instalação", "execucao", "execução", "e",
    "de", "do", "da", "dos", "das", "em", "assentamento", "servico", "serviço",
    "aplicacao", "aplicação", "montagem", "colocacao", "colocação"})
#: Andar, bloco ou trecho na descrição: dois pavimentos tipo com a mesma área
#: somam de verdade.
_RE_TRECHO_DA_OBRA = _re.compile(
    r"\b(pav(?:imento)?s?|andar(?:es)?|subsolo|t[ée]rreo|tipo[\s-]*\d|mezanino|"
    r"bloco\s+[a-z0-9]|torre|reservat[óo]rio|\d+\s*[ºo°]\s*(?:pav|andar))", _re.I)
#: Diâmetro ou bitola escrito na linha: Ø100 e Ø300 com o mesmo comprimento são
#: dois tubos (📏 08/11: 3 dos 20 grupos de 30 d eram isso).
_RE_DIAMETRO = _re.compile(r"(?:[øØ⌀]|\bdn|\bdi[âa]metro)\s*(\d+(?:[.,]\d+)?)", _re.I)
#: Código de peça com número (GMG-1, GMG-2): duas peças iguais somam.
#: 🩸 09/11: peça de estrutura tem UMA letra — Sapata S42, Viga V2, Pilar P1,
#: Laje L3, Escada E2. "Aço Ø12,5 das sapatas S42/S44" × "das vigas V2/V5", 140 kg
#: cada por acaso, saía avisado como o mesmo serviço (o "CA-50" das duas igualava
#: os conjuntos). 📏 30 d: 17 grupos → 14; saem S×V, escada E2×E4 e um par de
#: vigas; a posição de barra (N4, N5) NÃO entra — a mesma sapata com posições
#: diferentes continua avisada (era dobro de verdade).
_RE_CODIGO_NUMERADO = _re.compile(r"\b([A-Z]{2,5}|[SVPLE])[\s-]?(\d{1,3})\b")
#: Área do cômodo escrita na própria linha ("Varanda (A=4,60 m²)"): dois
#: cômodos podem ter a mesma área.
_RE_AREA_DO_COMODO = _re.compile(r"\b[AÁ]\s*[:=]\s*\d", _re.I)
MARCA_MESMO_NUMERO = "⚠ MESMO NÚMERO de outra linha"


# ── A MESMA ESQUADRIA CONTADA EM MAIS DE UMA PRANCHA (14/11/2026) ──────────
# 🩸 13/11, dois projetos no mesmo dia. (1) Fornecedor de esquadrias mandou
# DWG + PDF das mesmas pranchas (mapa de esquadrias, fachadas): a VZ07 saiu em
# 4 linhas — 8 (mapa DWG), 8 (mapa PDF), 8 (fachada DWG), 6 (fachada PDF).
# Somando, 30 peças onde há 8. (2) Casa em 12 PDF: cada porta P01…P11 saiu
# DUAS vezes, 1 da planta baixa e 1 do mapa de esquadrias.
# 🔑 A passada 6 da consolidação ("aparece em N pranchas") agrupa pelo
# SUBSTANTIVO ("porta"): P01…P11 caem num grupo só, `pode_fundir(P01, P02)`
# recusa e o grupo inteiro sai CALADO. Aqui o agrupamento é pelo CÓDIGO.
# 📏 90 dias: 13 projetos com o mesmo código numa planta e de novo no mapa /
# quadro / fachada / corte; 0 cliente corrigiu essas linhas.
# 🪤 Código só em PLANTAS diferentes NÃO entra: são andares, e lá somar é
# certo. Só AVISA na linha — nunca apaga, nunca soma, nunca mexe no número.
MARCA_MESMA_ESQUADRIA = "⚠ MESMA ESQUADRIA em outra linha"

#: o código da linha: P01, PM05, PCF02, JA12, VZ07, J1, V3 — começa por P/J/V
#: (MAIÚSCULA, sem IGNORECASE: "p/ 2" e "v. 3" de texto corrido não são código)
_RE_COD_ESQ_LINHA = _re.compile(r"\b([PJV][A-Z]{0,2})\s?-?(\d{1,3}[A-Z]?)\b")
#: a linha é de esquadria (descrição ou disciplina)
_RE_LINHA_DE_ESQUADRIA = _re.compile(
    r"esquadri|\bporta|\bjanela|venezian|basculant|maxim[\s-]?ar|caixilh|\bport[aã]o|"
    r"\bvisor|pele\s+de\s+vidro|\bvitr[oô]", _re.I)
#: prancha que REPETE as peças da planta: mapa/quadro/tabela de esquadrias,
#: fachada, elevação, corte, vista, detalhe, isométrica (nome ou dica da leitura)
_RE_PRANCHA_NAO_PLANTA = _re.compile(
    r"esquadri|\bmapa\b|quadro|tabela|fachad|eleva|\bcortes?\b|\bvistas?\b|detalh|"
    r"\bdet\b|\besq\b|isometr", _re.I)
#: outro serviço sobre a mesma porta (em QUALQUER lugar da linha)
_RE_NAO_E_A_MESMA_PECA = _re.compile(
    r"demol|remo[cç]|remov|retirad|retirar|existente|reaproveit", _re.I)
#: a linha É o acessório — só no COMEÇO. 🪤 "Porta P01 — …, Soleira de Pedra"
#: é a porta (a 1ª versão procurava a palavra em qualquer lugar e calava o caso
#: inteiro que motivou a regra).
_RE_ACESSORIO_NA_FRENTE = _re.compile(
    r"^\s*(?:fornecimento\s+e\s+instala[cç][aã]o\s+de\s+|conjunto\s+de\s+)?"
    r"(?:ferragen|fechadur|dobradi|puxador|ma[cç]aneta|soleira|peitoril|pintura|barra|"
    r"marco|batente|guarni[cç]|kit|mola|fecho|vidro|instala[cç][aã]o\s+de\s+(?:ferr|fech))",
    _re.I)
#: a dimensão escrita na linha: "170×240 cm", "0,80 × 2,10 m", "1530x2180mm"
_RE_DIM_ESQ = _re.compile(
    r"(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\s*[×xX]\s*(\d+(?:[.,]\d+)?)\s*(mm|cm|m)?\b")


#: o material da folha/caixilho que a linha declara
_RE_MATERIAL_ESQ = _re.compile(
    r"\b(madeira|alum[ií]nio|a[cç]o|ferro|pvc|vidro|blindex|metal|metalic)", _re.I)
_SINONIMOS_MATERIAL = {"aluminio": "aluminio", "alumínio": "aluminio", "aco": "aco",
                       "aço": "aco", "ferro": "aco", "metal": "aco", "metalic": "aco",
                       "blindex": "vidro"}


def _materiais(desc):
    out = set()
    for m in _RE_MATERIAL_ESQ.finditer(str(desc or "")):
        w = m.group(1).lower()
        out.add(_SINONIMOS_MATERIAL.get(w, _sem_acento(w)))
    return out


def _dimensao_em_cm(desc):
    """(largura, altura) em cm da 1ª dimensão escrita na linha, ou None."""
    m = _RE_DIM_ESQ.search(str(desc or ""))
    if not m:
        return None
    unid = (m.group(2) or m.group(4) or "").lower()
    out = []
    for g in (m.group(1), m.group(3)):
        try:
            v = float(g.replace(",", "."))
        except ValueError:
            return None
        if unid == "mm" or (not unid and v >= 1000):
            v /= 10.0
        elif unid == "m" or (not unid and v < 10):
            v *= 100.0
        out.append(round(v))
    return tuple(out)


_RE_REF_DE_PDF = _re.compile(r"\.pdf\b", _re.I)


def _radical_sem_copia(ref):
    """O radical da prancha sem o "(1)" que o navegador cola na cópia do arquivo."""
    return _re.sub(r"\s*\(\d+\)$", "", radical_da_prancha(ref)).strip()


def esquadria_em_varias_pranchas(items):
    """Grupos de linhas com o MESMO código de esquadria em pranchas diferentes.

    Só entra o grupo em que alguma prancha REPETE a planta (mapa/quadro,
    fachada, corte, detalhe…) ou em que o CAD e o PDF são a mesma folha.
    Devolve [{"codigo", "indices", "pranchas"}]. Função PURA.
    """
    por_cod = {}
    for i, it in enumerate(items or []):
        if str(_campo_do_item(it, "unit", "") or "").strip().lower() not in ("un", "pç", "pc", "cj"):
            continue
        try:
            if float(_campo_do_item(it, "quantity", 0) or 0) <= 0:
                continue
        except (TypeError, ValueError):
            continue
        desc = str(_campo_do_item(it, "description", "") or "")
        disc = _sem_acento(str(_campo_do_item(it, "discipline", "") or "")).lower()
        if not (_RE_LINHA_DE_ESQUADRIA.search(desc)
                or "esquadri" in disc or "portas" in disc):
            continue
        if _RE_NAO_E_A_MESMA_PECA.search(desc) or _RE_ACESSORIO_NA_FRENTE.search(desc):
            continue
        m = _RE_COD_ESQ_LINHA.search(desc)
        if not m:
            continue
        ref = str(_campo_do_item(it, "ref_sheet", "") or "").strip()
        if not ref:
            continue
        por_cod.setdefault(m.group(1) + m.group(2), []).append((i, ref))
    grupos = []
    for cod, linhas in por_cod.items():
        refs = {r for _i, r in linhas}
        if len(linhas) < 2 or len(refs) < 2:
            continue
        repete = any(_RE_PRANCHA_NAO_PLANTA.search(_sem_acento(r)) for r in refs)
        if not repete:
            # DWG/DXF e PDF da MESMA folha. 🪤 Só CAD × PDF: duas páginas do
            # mesmo PDF podem ser dois andares.
            cad = {_radical_sem_copia(r) for r in refs if not _RE_REF_DE_PDF.search(r)}
            pdf = {_radical_sem_copia(r) for r in refs if _RE_REF_DE_PDF.search(r)}
            repete = bool(cad & pdf)
        if not repete:
            continue                                         # só plantas: andares
        # 🪤 O MESMO código com medidas DIFERENTES é outra peça (dois prédios,
        # cada um com o seu quadro: P2 170×240 num, P2 0,80×2,10 no outro).
        dims = {_dimensao_em_cm(_campo_do_item(items[i], "description", ""))
                for i, _r in linhas}
        dims.discard(None)
        if len(dims) > 1:
            continue
        # …e com materiais que não se cruzam também (P1 de madeira num prédio,
        # P1 veneziana de alumínio no outro, as duas 0,80×2,10).
        mats = [_materiais(_campo_do_item(items[i], "description", "")) for i, _r in linhas]
        mats = [x for x in mats if x]
        if any(not (a & b) for k, a in enumerate(mats) for b in mats[k + 1:]):
            continue
        grupos.append({"codigo": cod, "indices": [i for i, _r in linhas],
                       "pranchas": sorted(refs)})
    return grupos


def aviso_da_mesma_esquadria(codigo, outras_pranchas):
    """O texto que entra no começo da observação da linha."""
    nomes = [str(p)[:48] for p in (outras_pranchas or [])][:3]
    onde = ", ".join(nomes) + (" e mais %d" % (len(outras_pranchas) - 3)
                               if len(outras_pranchas or []) > 3 else "")
    # 🪤 Condicional de propósito: dois prédios com o seu próprio quadro trazem
    # o mesmo código e AÍ soma (medido: 1 dos 19 projetos de 90 dias).
    return ("%s: o código %s também foi contado em %s. Se for mapa ou quadro de "
            "esquadrias, fachada ou corte, são as MESMAS peças da planta — não some; "
            "se for outro prédio ou pavimento, soma. Confira o total no quadro de "
            "esquadrias." % (MARCA_MESMA_ESQUADRIA, codigo, onde or "outra prancha"))


def _distingue_pecas(descs):
    """True quando as descrições dizem que são peças ou trechos DIFERENTES."""
    def _conj(rx, d, f=lambda m: m.group(1)):
        return frozenset(f(m).replace(",", ".") for m in rx.finditer(d))
    # 🪤 Só quando cada linha diz UM diâmetro: "Ø1", Ø1.1/4", Ø2"…" é a lista
    # de bitolas do desenho inteiro, não identifica o tubo.
    diam = [_conj(_RE_DIAMETRO, d) for d in descs]
    if all(len(x) == 1 for x in diam) and len(set(diam)) > 1:
        return True
    cods = [_conj(_RE_CODIGO_NUMERADO, d, lambda m: m.group(1) + m.group(2)) for d in descs]
    if all(cods) and len(set(cods)) > 1:
        return True
    if sum(1 for d in descs if _RE_AREA_DO_COMODO.search(d)) >= 2:
        return True
    trechos = [_RE_TRECHO_DA_OBRA.search(d) for d in descs]
    return (sum(1 for t in trechos if t) >= 2
            and len(set(d.strip().lower() for d in descs)) > 1)


def _servico_da_linha(desc):
    for p in _re.sub(r"[^\wÀ-ÿ\s]", " ", str(desc or "").lower()).split():
        if p.isalpha() and p not in _ABERTURA_SEM_SERVICO:
            return p
    return ""


def linhas_de_mesmo_numero(items):
    """Grupos de linhas que parecem o MESMO serviço repetido na planilha.

    🩸 07/11/2026 (a8688985): "Eletroduto rígido — alimentação geral" e
    "Eletroduto rígido de PVC pesado — alimentação", 123,32 ml cada; quatro
    pares assim no job. 📏 30 dias (08/11): ~35 grupos de dobro real em ~20 de
    127 jobs; o cliente apagou 0. O aviso "aparece em N pranchas" (passada 6)
    só vale ENTRE pranchas: na mesma prancha o dobro saía calado.

    Mesmo serviço = mesma unidade de grandeza, o MESMO número (≥ 100 ou com
    casas decimais: 10, 15, 20 redondos coincidem à toa) e a mesma palavra de
    serviço. Fica de fora: linha zerada, linha que já tem o aviso de N
    pranchas, e par que fala de andares ou trechos diferentes (pavimento tipo).
    🚫 Não apaga nem junta: o mesmo objeto em planta e detalhe às vezes é de
    propósito, e a regra que apagava levou um pavimento inteiro em 09/2026.

    Devolve lista de listas de índices (cada grupo com 2+). Função PURA.
    """
    chaves = {}
    for i, it in enumerate(items or []):
        un = str(_campo_do_item(it, "unit", "") or "").strip().lower()
        if un not in _UNIDADES_DE_GRANDEZA_REPETIDA:
            continue
        try:
            q = round(float(_campo_do_item(it, "quantity", 0) or 0), 2)
        except (TypeError, ValueError):
            continue
        if q <= 0 or (q == int(q) and q < 100):
            continue
        obs = str(_campo_do_item(it, "observations", "") or "")
        if "Este serviço aparece em" in obs:
            continue
        servico = _servico_da_linha(_campo_do_item(it, "description", ""))
        if servico:
            un = {"m2": "m²", "m3": "m³"}.get(un, un)
            chaves.setdefault((un, q, servico), []).append(i)
    grupos = []
    for idx in chaves.values():
        if len(idx) < 2:
            continue
        descs = [str(_campo_do_item(items[i], "description", "") or "") for i in idx]
        if _distingue_pecas(descs):
            continue                       # peças/trechos diferentes: somam
        grupos.append(idx)
    return grupos


#: Verba é um pacote de serviço: vale 1 por definição e não sai da geometria.
UNIDADES_DE_VERBA = frozenset({"vb", "vb.", "verba", "verbas", "gl", "global"})


def verbas_brancas(items):
    """Índices das linhas em VERBA com o selo de MEDIDA.

    🩸 07/11/2026 (a8688985): "Alimentador elétrico QDNTPA = 1 vb" saiu
    "✓ MEDIDO do CAD" porque a fonte citava "1 INSERT do bloco '0. ALIM.
    QDNTPA'". O `selos_sem_geometria` aceita "insert" como prova, e com razão
    pra uma contagem; mas contar a etiqueta do alimentador não mede o cabo, e
    a verba é sempre 1. Cinco linhas assim, duas delas repetidas.
    📏 90 dias: só esse job desde 24/08 (antes, 5 linhas em agosto).
    `cj`/conjunto fica FORA: "conjunto de ferragens" por porta é contagem.

    Devolve lista de dicts {indice, descricao}. Função PURA.
    """
    achados = []
    for i, it in enumerate(items or []):
        selo = _campo_do_item(it, "confidence", "")
        selo = str(getattr(selo, "value", selo) or "").strip().lower()
        if selo != "confirmado":
            continue
        un = str(_campo_do_item(it, "unit", "") or "").strip().lower()
        if un not in UNIDADES_DE_VERBA:
            continue
        achados.append({"indice": i,
                        "descricao": str(_campo_do_item(it, "description", "") or "")[:60]})
    return achados


# Provas de que a quantidade saiu da GEOMETRIA do desenho (o que autoriza o selo
# branco "✓ MEDIDO do CAD"). São as frases que o próprio motor escreve quando
# mede: hachura, INSERT de bloco, comprimento de layer, polilinha.
_PROVA_GEOMETRIA = (
    "hachura", "insert", "contagem de blocos", "polilinha", "polyline",
    "comprimento do layer", "comprimento total do layer", "somatória de linhas",
    "somatoria de linhas", "área hachurada", "area hachurada",
    # 🚨 29/08/2026 — FALTAVAM TRÊS, e o guarda acusava medição de verdade.
    #
    # Achado ao conferir os 81 que a rota `/api/admin/selo-historico` aponta:
    # "Condutos no teto — Fonte: layer 'EL-Condutos (Teto)' = 9,92 m" estava na
    # lista de acusados. Isso é comprimento de layer, é geometria pura.
    #
    # 🔑 Os nomes abaixo são os TÍTULOS DAS SEÇÕES que o próprio extrator
    # escreve no prompt (dwg_extractor.py:327, :345, :419) — é literalmente o
    # texto que a IA copia quando cita a fonte. Guarda que não conhece o
    # vocabulário do próprio motor acusa o motor de inventar.
    #
    # 🪤 Guarda que acusa errado é ignorado, e aí para de proteger. O custo do
    # falso positivo aqui não é teórico: 81 itens de 21 clientes dependem deste
    # número pra virar (ou não) uma decisão de rebaixamento retroativo.
    "comprimentos por layer", "atributo de bloco", "atributos do bloco",
    "atributos de bloco",
)

# 🪤 "layer" sozinho NÃO serve como prova: "Fonte: texto layer 'ARQ-TEXTO 1'"
# é justamente o caso de 24/08 que criou este guarda. O que prova é a forma
# de MEDIÇÃO — layer seguido de um valor com unidade:
#     "layer 'EL-Condutos (Teto)' = 9.92 m"     → mediu
#     "texto layer 'ARQ-TEXTO 1': 'AREA = ...'"  → leu texto
# 🪤 `re` NÃO existe com esse nome aqui — o módulo usa `import re as _re`.
# Escrevi `re.compile` e o pyflakes barrou. Mesma família do `re.sub` sem import
# que derrubou o deploy em 21/08 e criou a regra de rodar pyflakes antes do
# push. Terceira aparição do mesmo erro; a regra pegou nas três.
_PROVA_LAYER_MEDIDO = _re.compile(
    r"(?<!texto\s)layer\s*['\"‘’][^'\"‘’]{1,60}['\"‘’]\s*=\s*[\d.,]+\s*(m²|m2|m³|m3|ml|m\b|un\b)",
    _re.IGNORECASE)

# 🩸 11/10/2026 — A QUARTA VEZ, e desta vez MEDIDA antes de alargar. Em 120 dias
# a rede escreveu "este número foi LIDO de um texto da prancha" em 155 linhas
# com quantidade; 50 delas (15 projetos de 12 clientes, todas `dxf_geom`, só
# `un` e `ml`) eram contagem de pilar, contagem de bloco ou comprimento de
# layer — a observação citava um texto que só CONFIRMAVA a seção ou o tipo
# ("Seção confirmada pelo layer 12 (texto '100x50' ×11)", "confirmar no quadro
# de esquadrias"). As formas abaixo são as que apareceram nessas 50, e saem dos
# títulos que o próprio motor escreve no prompt:
#   • "PILARES (contagem geométrica — …)"      → contagem/medição geométrica
#   • "CONTAGEM DE BLOCOS" / "ESQUADRIAS"      → bloco 'X' = 6 un · bloco 'X': 6 un
#                                                · 7 inserções do bloco · seção
#                                                ESQUADRIAS … 16 un
#   • "COMPRIMENTOS POR LAYER"                 → comprimento [calculado do] layer
#                                                X = 174.39 m (sem aspas)
# 🪤 Toda forma de bloco e de layer exige o NÚMERO colado: "conforme blocos de
# luminária" e "seção ESQUADRIAS" sozinhos não provam nada.
_PROVA_CONTADO_NO_DESENHO = _re.compile(
    r"contagem\s+geom[ée]trica|medi[çc][ãa]o\s+geom[ée]trica|contad[oa]s?\s+geometricamente"
    r"|bloco\s*['\"‘’][^'\"‘’]{1,90}['\"‘’]\s*[=:]\s*\d{1,5}\s*un\b"
    r"|\d{1,5}\s+inser[çc](?:ão|ões|ao|oes)\s+do\s+bloco"
    r"|soma\s+de\s+todos\s+os\s+tipos\s+do\s+bloco"
    r"|se[çc][ãa]o\s+['\"‘’]?esquadrias['\"‘’]?[^|]{0,120}?\d{1,5}\s*(?:un\b|inser)"
    r"|comprimento\s+(?:calculado\s+do\s+)?layer\s+[^=|;]{1,60}?=\s*[\d.,]+\s*m\b",
    _re.IGNORECASE)

# Procedências que são LEITURA DE TEXTO — legítimas como estimativa, nunca como
# medição. O projetista escreveu um número na prancha; a gente não mediu nada.
#: 11/10/2026 — "área escrita": o título da seção AMBIENTE ↔ ÁREA ESCRITA NA
#: ETIQUETA do prompt. A linha que cita "área escrita na etiqueta: SALA = 12,30
#: m²" não tinha nenhuma das palavras de antes e passaria com selo de medido.
#: 🪤 "etiqueta" SOZINHA não entra: medido em 120 dias, 4 linhas confirmadas de
#: comprimento de layer ("… Diâmetros pelas etiquetas…") passariam a ser acusadas.
_PROCEDENCIA_TEXTO = (
    "texto", "carimbo", "legenda", "rótulo", "rotulo", "tabela", "quadro",
    "área escrita", "area escrita",
)

# 🚨 29/08/2026 — A EXCEÇÃO DO QUADRO DE AÇO, e por que ela NÃO é um furo.
#
# O caso que criou este guarda em 24/08 foi de MÁ ATRIBUIÇÃO, não de leitura:
# "AREA TOTAL CLINICA = 264,54 m²" colado na linha "Piso — revestimento". O
# número era real; a gente é que ADIVINHOU a que item ele pertencia.
#
# 🔑 A linha que separa os dois casos:
#   • TABELA COM COLUNAS ROTULADAS — o desenho diz o que cada número é. A
#     coluna BITOLA diz a bitola, a COMPR diz o comprimento, a PESO diz o peso.
#     Não há adivinhação de atribuição.
#   • TEXTO SOLTO — nós chutamos a que item a frase se refere. É o caso de 24/08.
#
# E o quadro de aço tem duas conferências que texto solto nunca tem:
#   (a) cada linha contra a massa linear da NBR 7480 (comp × kg/m ≈ peso);
#   (b) a soma das bitolas contra o TOTAL declarado na própria prancha.
#
# ⚖️ E o argumento decisivo: geometria NÃO CONSEGUE pesar armadura — a prancha
# não desenha barra por barra. Exigir geometria aqui significaria que aço NUNCA
# poderia ser medido, em nenhum projeto, nunca. O selo que a planilha promete é
# "✓ MEDIDO do CAD", e este peso veio do CAD. Chamá-lo de "⚠ ESTIMADO" seria
# MENOS honesto: não é estimativa nossa, é o número que o engenheiro calculou.
#
# 🔒 A exceção é ESTREITA de propósito: só o quadro/resumo de aço, nomeado.
# Qualquer outra procedência de texto continua sendo acusada.
_QUADRO_DE_ACO = (
    "quadro/resumo de aço", "quadro de aço", "resumo de aço",
    "quadro/resumo de aco", "quadro de aco", "resumo de aco",
    "quadro de ferragens", "quadro de ferro",
)

#: 🩸 26/09/2026 (job 32a27efc) — o MESMO quadro, escrito de dois jeitos que a
#: lista não via: com "DO" ("quadro 'RESUMO DO AÇO'", como o Eberick intitula)
#: e com o título espaçado letra a letra ("R E S U M O D O A Ç O +10%"). As
#: duas linhas de aço lidas dele saíam "LIDO de um texto" enquanto a vizinha,
#: do mesmo quadro, ficava com selo. 📏 3 linhas no acervo, todas deste job.
#: 🔑 Os dois jeitos novos valem só em linha de KG, sem negação antes ("não há
#: resumo do aço nesta prancha"), e como EXPRESSÃO: "do aço" com borda de
#: palavra (não "resumo do acompanhamento"), e o título espaçado só dentro de
#: um trecho de letras soltas (a 1ª versão juntava a observação inteira sem
#: espaço, e "quadro de a conferir" virava "quadrodeaco" — a revisão pegou).
_RE_QUADRO_DO_ACO = _re.compile(r"\b(?:quadro|resumo)\s+do\s+a[çc]o\b", _re.IGNORECASE)
_RE_LETRAS_SOLTAS = _re.compile(r"(?<!\w)(?:\w ){2,}\w(?!\w)")
_RE_QUADRO_JUNTO = _re.compile(r"(?:quadro|resumo)d[eo]a[çc]o", _re.IGNORECASE)


def _cita_o_quadro_de_aco(obs_minusculo, unidade=""):
    """A observação (já em minúsculas) nomeia o quadro/resumo de aço?"""
    if any(p in obs_minusculo for p in _QUADRO_DE_ACO):
        return True                      # a lista de sempre, como era
    if str(unidade or "").strip().lower() != "kg":
        return False
    onde = [m.start() for m in _RE_QUADRO_DO_ACO.finditer(obs_minusculo)]
    onde += [m.start() for m in _RE_LETRAS_SOLTAS.finditer(obs_minusculo)
             if _RE_QUADRO_JUNTO.search(m.group(0).replace(" ", ""))]
    return any(not _RX_NEGA_O_RESUMO.search(obs_minusculo[:i]) for i in onde)


def quantidades_da_geometria(items):
    """Quantas linhas têm QUANTIDADE que saiu da geometria do desenho.

    🩸 03/09/2026 — A DOENÇA QUE ISTO CURA, EM CINCO LUGARES DE UMA VEZ.
    O motor contava `confidence == 'confirmado'`, achava zero, e escrevia ao
    cliente que **"os números vieram de texto lido das pranchas"**. São dois
    fatos diferentes:
      • SELO zero  = nenhum item passou na conferência que libera o branco;
      • ORIGEM     = de onde a quantidade saiu.
    O job `b5ce23ff` (cliente-69, maior lead B2B) prova que dá pra ter selo zero
    com geometria medida: 90,86 m² de laje saíram de **hachura do layer LAJE**
    e 169,83 m de viga saíram do **comprimento das linhas do layer VIGA**, e
    ele leu que a planilha dele era transcrição de legenda.

    🔑 Afirmar procedência sem olhar a procedência é a regra dura nº1 pelo
    avesso: lá é "não diga MEDIDO sem medir"; aqui é "não diga QUE NÃO MEDIU
    sem olhar". Os dois erram sobre a mesma coisa — a origem do número.

    Usa o MESMO critério de `selos_sem_geometria` (`_PROVA_GEOMETRIA` e
    `_PROVA_LAYER_MEDIDO`), porque duas definições de "veio da geometria" numa
    casa só é como ter duas balanças.

    🪤 Exige `quantity > 0`. Observação que CITA hachura numa linha zerada não é
    quantidade tirada de hachura — o item "Escada — Fôrma" do mesmo job diz
    "área hachurada" e no texto seguinte "NÃO calculada".

    Devolve -1 quando não deu pra contar. Nunca 0 por engano: quem chama usa o
    -1 pra CALAR sobre origem, e calar é melhor que afirmar errado.
    """
    try:
        n = 0
        for it in (items or []):
            try:
                q = float(_campo_do_item(it, "quantity", 0) or 0)
            except (TypeError, ValueError):
                q = 0.0
            if q <= 0:
                continue
            obs = str(_campo_do_item(it, "observations", "") or "").lower()
            if (any(p in obs for p in _PROVA_GEOMETRIA) or _PROVA_LAYER_MEDIDO.search(obs)
                    or _PROVA_CONTADO_NO_DESENHO.search(obs)):
                n += 1
        return n
    except Exception:
        return -1


def selos_sem_geometria(items):
    """Índices das linhas seladas como MEDIDAS cuja procedência é só TEXTO.

    🚨 24/08/2026: medido no acervo, 61 itens em 19 projetos de 15 clientes
    saíram com "✓ MEDIDO do CAD" tendo como fonte apenas um texto lido da
    prancha — 33.962 m² entre eles. Exemplos reais entregues:
      • "Fonte: texto layer 'ARQ-TEXTO 1': 'AREA TOTAL CLINICA = 264,54 m²'"
        colado na linha "Piso — revestimento de piso interno" (o total do prédio
        virou a metragem de um acabamento);
      • "Conforme legenda código 06 — área APROXIMADA explícita" com selo de
        medido.
    Ler a quantidade da legenda é comportamento documentado e desejado; o que
    não pode é ela usar o selo que o produto reserva para a geometria.

    Só REBAIXA. Nunca promove nada — na dúvida, o item continua como está.
    Devolve [{indice, descricao, unidade, motivo}].
    """
    achados = []
    for i, it in enumerate(items or []):
        selo = _campo_do_item(it, "confidence", "")
        selo = str(getattr(selo, "value", selo) or "").strip().lower()
        if selo != "confirmado":
            continue
        obs = str(_campo_do_item(it, "observations", "") or "").lower()
        # 🚨 29/08/2026 — ESTE ATALHO DESLIGAVA O GUARDA PRA TODO O CAMINHO DXF.
        #
        # `main.py` carimbava `origem="dxf_geom"` em TODO item vindo de DXF, sem
        # olhar de onde a quantidade saiu. Como a primeira linha deste laço era
        # "origem dxf_geom fecha a questão", o guarda pulava o caminho inteiro —
        # ele só funcionava de fato para itens de PDF.
        #
        # 📊 Medido no acervo: 492 itens confirmados com esse rótulo, e 46 deles
        # com procedência SÓ de texto (38 do aço, 8 outros em 5 projetos de
        # cliente). Esses 8 eram vazamento silencioso desde 24/08.
        #
        # 🔑 Agora a origem só ABSOLVE quando o próprio texto confirma geometria.
        # Rótulo não é prova; a frase que o motor escreveu quando mediu é.
        if (str(_campo_do_item(it, "origem", "") or "").strip().lower() == "dxf_geom"
                and any(p in obs for p in _PROVA_GEOMETRIA)):
            continue
        if not obs:
            continue                     # sem procedência escrita: não acusa
        if any(p in obs for p in _PROVA_GEOMETRIA):
            continue                     # mediu de verdade
        if _PROVA_LAYER_MEDIDO.search(obs):
            continue                     # "layer 'X' = 9,92 m" é medição
        if _PROVA_CONTADO_NO_DESENHO.search(obs):
            continue                     # pilar, bloco ou layer contado/medido
        # ⚖️ Quadro de aço: tabela com colunas rotuladas, conferida contra a NBR
        # e contra o total da prancha. Ver o comentário longo em _QUADRO_DE_ACO.
        if _cita_o_quadro_de_aco(obs, _campo_do_item(it, "unit", "")):
            continue
        if not any(p in obs for p in _PROCEDENCIA_TEXTO):
            continue                     # não sabemos o que é: não acusa
        achados.append({
            "indice": i,
            "descricao": str(_campo_do_item(it, "description", "") or "")[:60],
            "unidade": str(_campo_do_item(it, "unit", "") or "").strip(),
            "motivo": "procedência é leitura de texto, não medição da geometria",
        })
    return achados


# ══════════════════════════════════════════════════════════════════════════
#  O PILAR QUE O DESENHO CONFERE NÃO PERDE O SELO PELA FRASE (19/10/2026)
# ══════════════════════════════════════════════════════════════════════════
# 🩸 19/10, avaliação de uma locação de pilares: as 6 linhas de pilar saíram
# ⚠ ESTIMADO com a quantidade CERTA (59 retangulares + 7 redondos, a contagem
# geométrica do arquivo). A IA marcou ✓ e escreveu "Fonte: MEDIÇÃO
# DETERMINÍSTICA — layer 'S-COLS-…': 8 retângulos de 25×25 cm. Textos layer
# […]: '25/25 ×8'". Nenhuma forma de `_PROVA_CONTADO_NO_DESENHO` ("contagem
# geométrica", "contados geometricamente"…) casa com essa ordem de palavras, e
# o "Textos" pôs a linha em `selos_sem_geometria`. Na mesma prancha, outra
# rodada escreveu "8 retângulos … contados geometricamente" e ficou com o selo.
# 🔑 Não é a frase que prova: é o número. A linha de pilar marcada ✓ que diz
# "N retângulos (ou círculos) de S cm", com N igual à quantidade dela E à
# contagem geométrica do arquivo dela para a mesma seção (`count_pillars`),
# recebe na frente a frase que a régua de sempre reconhece — uma balança só.
# 🛑 Estreita: só ✓ que ainda não tem prova escrita, só "pilar" na descrição
# (a estaca Ø25 da mesma prancha não), só origem `dxf_geom`, uma contagem só
# citada (a mesma repetida vale; duas diferentes, não), o arquivo dela (ou o
# único CAD do job), e UMA linha só citando aquela seção naquele arquivo (duas
# linhas com os mesmos 8 seriam 16 com selo). Nunca promove.
# 📏 120 dias: a forma derrubou o selo só nesta avaliação (5 linhas); a
# frase "medição determinística" está em 14 jobs, quase sempre com outra prova.
MARCA_PILAR_CONFERIDO = "✓ Contagem geométrica conferida no desenho"
_RE_PILAR_CONTADO_NA_LINHA = _re.compile(
    r"(?<![\d.,])(\d{1,4})\s+(ret[âa]ngulos?|c[íi]rculos?)\s+de\s+(?:se[çc][ãa]o\s+)?"
    r"(?:(?:[Øø]|di[âa]metro\s+)\s*(\d{1,3})|(\d{1,3})\s*[×xX]\s*(\d{1,3}))\s*cm\b",
    _re.IGNORECASE)


def pilares_conferidos_pela_geometria(items, pilares_por_folha):
    """[{indice, frase}] das linhas de pilar ✓ cujo número a contagem geométrica
    do arquivo confere. `pilares_por_folha` = {nome do arquivo: {"25x25 cm": 8,
    "Ø25 cm": 7, …}} (as chaves de `count_pillars`). Não altera nada."""
    mapa = {str(k): v for k, v in (pilares_por_folha or {}).items() if v}
    if not mapa:
        return []
    achados = []
    disputa: dict = {}                    # (arquivo, seção) → linhas que citam essa contagem
    for i, it in enumerate(items or []):
        if str(_campo_do_item(it, "origem", "") or "").strip().lower() != "dxf_geom":
            continue
        if str(_campo_do_item(it, "unit", "") or "").strip().lower() != "un":
            continue
        if "pilar" not in str(_campo_do_item(it, "description", "") or "").lower():
            continue
        obs = str(_campo_do_item(it, "observations", "") or "")
        citados = set()
        for n, forma, diam, a, b in _RE_PILAR_CONTADO_NA_LINHA.findall(obs):
            if forma.lower().startswith("c"):
                citados.add((int(n), "Ø%d cm" % int(diam)) if diam else None)
            else:
                citados.add((int(n), "%dx%d cm" % tuple(sorted((int(a), int(b)))))
                            if a and b else None)
        validos = {c for c in citados if c is not None}
        if not validos:
            continue
        folha = str(_campo_do_item(it, "ref_sheet", "") or "").strip()
        if folha not in mapa and len(mapa) == 1:
            folha = next(iter(mapa))
        contagem = mapa.get(folha)
        if not contagem:
            continue
        # 🩸 revisão (19/10): a mesma contagem não confere duas linhas. "Pilar
        # 25×25 — térreo" 8 e "— pavimento superior" 8, as duas citando os 8
        # retângulos do mesmo arquivo, sairiam as duas ✓: 16 na planilha, 8 no
        # desenho. Conta TODA linha de pilar que cita a seção nesse arquivo — com
        # qualquer selo, com prova escrita ou não, e também a que cita VÁRIAS
        # seções ("Pilares — todos: 8 de 25×25 e 4 de 25×60") —, e só confere se
        # for uma só.
        for _sec in {s for _n, s in validos}:
            disputa[(folha, _sec)] = disputa.get((folha, _sec), 0) + 1
        if len(citados) != 1:
            continue                      # duas contagens diferentes citadas: disputa, não é candidata
        ((n, secao),) = citados
        selo = _campo_do_item(it, "confidence", "")
        if str(getattr(selo, "value", selo) or "").strip().lower() != "confirmado":
            continue
        if _tem_prova_de_geometria(obs):
            continue                      # já tem a prova escrita
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        if not (q == n and contagem.get(secao) == n):
            continue
        achados.append({"indice": i, "par": (folha, secao), "frase": "%s: %d pilar(es) de %s." % (
            MARCA_PILAR_CONFERIDO, n, secao)})
    return [{"indice": a["indice"], "frase": a["frase"]} for a in achados if disputa[a["par"]] == 1]


def _campo_do_item(it, nome, padrao=""):
    """Lê o campo tanto de dict quanto de objeto (BudgetItem)."""
    v = it.get(nome, padrao) if isinstance(it, dict) else getattr(it, nome, padrao)
    return padrao if v is None else v


def linhas_pai_e_filho(items, tolerancia=0.35):
    """Acha a linha que é um TOTAL convivendo com as linhas que a compõem.

    `items`: lista de dicts ou de objetos com description/unit/quantity/discipline.
    Devolve lista de dicts — só os suspeitos, na ordem em que aparecem:
      {indice, descricao, unidade, quantidade, n_partes, soma_partes, folga,
       indices_partes}

    Dispara quando a soma das linhas IRMÃS (mesma unidade e mesma disciplina,
    sem a palavra "total") fica dentro de `tolerancia` do valor da linha-total.

    🩸 15/10/2026 (3cc04055): "Armadura CA-50 — Total geral" 379 kg ao lado de
    "Armadura CA-50 — Ø 8,0 mm" 316 e "— Ø 10,0 mm" 271. A leitura do quadro
    errou e a soma (587) não fecha com o total — a folga passou dos 35 % e a
    linha saiu sem marca: quem soma a coluna conta o aço duas vezes. Quando o
    total NÃO fecha, ele ainda é o total das partes se elas estão na MESMA
    prancha, têm o MESMO nome antes do " — " e nenhuma é maior que ele
    (`fecha` = False no achado). Sem o nome, "Área total dos quartos" casaria
    com "Quarto 1"; sem o "maior que cada parte", "Revestimento de piso —
    Quadra — área total da quadra" casaria com os outros pisos.
    📏 90 dias de cliente: 15 linhas em 12 projetos; os 3 falsos que o nome
    deixava passar (área/altura total do próprio item) saem pelo "maior".
    """
    norm = []
    for it in (items or []):
        desc = str(_campo_do_item(it, "description", "") or "")
        unidade = str(_campo_do_item(it, "unit", "") or "").strip().lower()
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            q = 0.0
        disc = str(_campo_do_item(it, "discipline", "") or "").strip().lower()
        prancha = str(_campo_do_item(it, "ref_sheet", "") or "").strip().lower()
        norm.append((desc, unidade, q, disc, bool(_RE_LINHA_TOTAL.search(desc)), prancha))

    achados = []
    for i, (desc, unidade, q, disc, e_total, prancha) in enumerate(norm):
        if not e_total or q <= 0 or unidade in UNIDADES_SEM_GRANDEZA:
            continue
        partes = [(j, n) for j, n in enumerate(norm)
                  if j != i and n[1] == unidade and n[3] == disc and n[2] > 0 and not n[4]]
        # 🔑 PRANCHA PRIMEIRO (16/08/2026, caso cliente-20 42c354a1): o quadro de
        # aço tem UM total POR PRANCHA, e as partes dele são as bitolas DA
        # MESMA prancha. Misturar as 12 pranchas somava tudo contra cada total
        # e a folga estourava — 0 marcados em 71 linhas de kg com totais
        # óbvios. Se a mesma prancha tem partes, compara só com elas; senão,
        # cai no comportamento antigo (total geral do projeto).
        _mesma_prancha = [(j, n) for j, n in partes if prancha and n[5] == prancha]
        if _mesma_prancha:
            partes = _mesma_prancha
        if not partes:
            continue
        soma = sum(n[2] for _, n in partes)
        if soma <= 0:
            continue
        folga = abs(soma - q) / q
        fecha = folga < tolerancia
        if not fecha:
            cab = _cabeca_do_total(desc)
            partes = [(j, n) for j, n in partes
                      if n[5] == prancha and cab and _cabeca_do_total(n[0]) == cab]
            if not partes or q <= max(n[2] for _, n in partes):
                continue
            soma = sum(n[2] for _, n in partes)
            folga = abs(soma - q) / q
        achados.append({
            "indice": i,
            "descricao": desc,
            "unidade": unidade,
            "quantidade": q,
            "n_partes": len(partes),
            "soma_partes": round(soma, 2),
            "folga": round(folga, 3),
            "indices_partes": [j for j, _ in partes],
            "fecha": fecha,
        })
    return achados


def _cabeca_do_total(desc) -> str:
    """O nome do item antes do primeiro " — " (ou " - "), em minúsculas."""
    return _re.split(r"\s[—–-]\s", str(desc or ""), maxsplit=1)[0].strip().lower()


# ══════════════════════════════════════════════════════════════════════════
#  O "TOTAL" QUE NÃO É DAS IRMÃS (01/01/2027)
# ══════════════════════════════════════════════════════════════════════════
# 📏 90 dias de cliente: 182 linhas com o aviso de `linhas_pai_e_filho` em 50
# projetos, lidas uma a uma. As 70 de aço (kg) estão certas; das outras 112,
# perto de metade é falsa. A palavra "total" está na descrição, mas fala de
# outra coisa, e a soma das irmãs cai dentro dos 35% por acaso:
#   • o "total" de OUTRA grandeza: "Porta … — área total 5,04 m²" numa linha de
#     contagem, "(total 2.000 L)", "espessura total ~3 cm" numa linha de m²;
#   • a medida DO PRÓPRIO item ("Viga — comprimento total do layer") ao lado de
#     outro serviço (alvenaria, guarda-corpo);
#   • serviços diferentes sobre a MESMA área ("Revestimento — área total" e a
#     pintura com o mesmo número): o aviso mandava não somar o que se soma.
# 🔑 Duas perguntas ao achado que não é aço nem total declarado:
#   1. tirando o "total" de outra grandeza, ainda sobra "total"? Senão, sai;
#   2. (só o que FECHA) alguma das partes começa pela mesma palavra do item?
#      Senão, sai.
# Fica como está: kg; "total geral / declarado", "subtotal", "soma de", "todos
# os"; o "total" no NOME do item (antes do " — "); e, na pergunta 2, o achado
# que não fecha, que já exige o mesmo nome e a mesma prancha.
# 📏 Nas 182: saem 50 (nenhuma das que li como total de verdade), ficam 132.
# 🪤 "Mesmo nome antes do travessão" tirava 64 e levava junto 4 totais de
# verdade ("Piso — área total" ao lado de "Piso da sala — …").
# 🛑 Aqui só se APONTA quem sai; quem tira é a chave
# AVISO_DE_TOTAL_SO_DAS_IRMAS, no main (`_total_so_das_irmas`).
_UNIDADES_DE_PESO = {"kg", "t", "ton"}
_RE_TOTAL_DECLARADO = _re.compile(
    r"(?i)\btota(?:l|is)\s+(?:geral|gerais|declarad[oa]s?)\b|\bsub\s*-?\s*tota(?:l|is)\b"
    r"|\bsomat[óo]rios?\b|\bsoma\s+d[eoa]s?\b|\btod[oa]s\s+[oa]s\b")
#: a grandeza que a unidade da linha mede; fora daqui, a linha é contagem ("")
# 🪤 NÃO é `_GRANDEZA_DA_UNIDADE` (a tabela da troca de unidade, lá em cima).
_GRANDEZA_QUE_A_UNIDADE_MEDE = {
    "m²": "area", "m2": "area", "m³": "volume", "m3": "volume",
    "m": "comprimento", "ml": "comprimento", "m.l.": "comprimento",
    "metro": "comprimento", "metros": "comprimento"}
#: (grandeza, as palavras que a nomeiam, as unidades em que ela vem escrita).
#: 🪤 largura, altura e espessura nunca são a medida da linha: grandeza "".
_GRANDEZAS_ESCRITAS = (
    ("area", r"[áa]rea", r"m²|m2"),
    ("volume", r"volume|capacidade", r"m³|m3|litros?|l"),
    ("peso", r"peso|massa", r"kg"),
    ("comprimento", r"comprimento|per[ií]metro|extens[ãa]o", r"cm|mm|ml|m"),
    ("", r"largura|altura|espessura|profundidade", r""),
)
_RE_TOTAL_DE_OUTRA = {}
_RE_PALAVRA_DO_NOME = _re.compile(r"[a-zà-ÿ]+")
#: palavras que abrem a descrição sem dizer o que o item é
_PALAVRAS_SEM_NOME = frozenset((
    "execução", "execucao", "fornecimento", "instalação", "instalacao", "montagem",
    "assentamento", "aplicação", "aplicacao",
    "e", "de", "do", "da", "dos", "das", "em", "para", "com", "a", "o"))


def _re_total_de_outra_grandeza(grandeza):
    """O "total" que fala de uma grandeza que não é a da linha: "<palavra>
    total", "total <número> <unidade>" e "<número> <unidade> total"."""
    if grandeza not in _RE_TOTAL_DE_OUTRA:
        palavras = "|".join(p for g, p, _ in _GRANDEZAS_ESCRITAS if not g or g != grandeza)
        unidades = "|".join(u for g, _, u in _GRANDEZAS_ESCRITAS if u and g != grandeza)
        _RE_TOTAL_DE_OUTRA[grandeza] = _re.compile(
            r"(?i)\b(?:%s)(?:\s+(?:linear(?:es)?|[úu]t(?:il|eis)))?\s+tota(?:l|is)\b"
            r"|\btota(?:l|is)\b\s*(?:(?:de|=|:|~|≈)\s*)*\(?\s*\d[\d.,]*\s*(?:%s)(?![a-zà-ÿ0-9²³])"
            r"|\b\d[\d.,]*\s*(?:%s)\s+tota(?:l|is)\b" % (palavras, unidades, unidades))
    return _RE_TOTAL_DE_OUTRA[grandeza]


def _sem_o_total_de_outra_grandeza(desc, unidade) -> str:
    """A descrição sem os "totais" que falam de outra grandeza."""
    grandeza = _GRANDEZA_QUE_A_UNIDADE_MEDE.get(str(unidade or "").strip().lower(), "")
    return _re_total_de_outra_grandeza(grandeza).sub(" ", str(desc or ""))


def _primeira_palavra_do_nome(desc) -> str:
    """A 1ª palavra que diz o que o item é, sem o "s" do plural: "Execução de
    paredes em alvenaria" → "parede"."""
    for p in _RE_PALAVRA_DO_NOME.findall(str(desc or "").lower()):
        if p not in _PALAVRAS_SEM_NOME:
            return p[:-1] if len(p) > 3 and p.endswith("s") else p
    return ""


def totais_que_nao_sao_das_irmas(achados, items) -> dict:
    """Quais achados de `linhas_pai_e_filho` NÃO são o total das irmãs:
    {posição no `achados`: "outra_grandeza" | "sem_mesmo_nome"}. Não mexe em
    nada; ver o quadro acima."""
    fora = {}
    for k, a in enumerate(achados or []):
        try:
            fecha = a.get("fecha") is not False
            it = items[a["indice"]]
            partes = [items[j] for j in a["indices_partes"]]
        except (IndexError, KeyError, TypeError, AttributeError):
            continue
        desc = str(_campo_do_item(it, "description", "") or "")
        unidade = str(_campo_do_item(it, "unit", "") or "").strip().lower()
        if unidade in _UNIDADES_DE_PESO or _RE_TOTAL_DECLARADO.search(desc):
            continue
        if not _RE_LINHA_TOTAL.search(_sem_o_total_de_outra_grandeza(desc, unidade)):
            fora[k] = "outra_grandeza"
            continue
        if not fecha or _RE_LINHA_TOTAL.search(_cabeca_do_total(desc)):
            continue
        nome = _primeira_palavra_do_nome(desc)
        if not any(
                _primeira_palavra_do_nome(_campo_do_item(p, "description", "")) == nome
                for p in partes):
            fora[k] = "sem_mesmo_nome"
    return fora


# ══════════════════════════════════════════════════════════════════════════
#  A REDE INTEIRA AO LADO DOS DIÂMETROS (05/11/2026)
# ══════════════════════════════════════════════════════════════════════════
# 🩸 05/11/2026 (job 4e260fd6, hidráulica de pavimento-tipo): a MESMA leitura
# trouxe a lista de materiais por diâmetro (PVC ø25 18,92 m, ø32 9,52 m…) e o
# comprimento do layer inteiro ("Rede geral de tubulação de água fria — todos os
# diâmetros" 145,57 m). Quem soma a coluna conta o tubo duas vezes, e as duas
# leituras discordam ~4×. `linhas_pai_e_filho` não via: só reconhece "total".
# 🔑 Mesma doutrina dela: só AVISA, nunca escolhe qual fica.
# 🛑 Estreita: só METRO, só "todos os diâmetros" / "rede geral", e só contra as
# linhas COM diâmetro do MESMO sistema (fria × fria, quente × quente) — sem o
# sistema, a rede de alimentação somava junto e "fechava" com a de água fria
# por acaso. Fora: "todas as bitolas" do aço (a dobra/montagem pode ser serviço
# à parte do fornecimento — avisar ali pode estar errado).
# 📏 90 dias de cliente: ~5 jobs de tubo com a rede inteira ao lado dos diâmetros.
_RE_REDE_INTEIRA = _re.compile(r"(?i)todos\s+os\s+di[âa]metros|\brede\s+geral\b")
_RE_TEM_DIAMETRO = _re.compile(
    r"(?i)[øØ⌀]\s*\d|\bdn\s*\d|\b\d{2,3}\s*mm\b|\b\d+(?:\s+\d)?/\d+\s*(?:\"|”|pol)")
_UNIDADES_DE_METRO = {"m", "ml", "m.l.", "metro", "metros"}
#: o sistema da linha; a 1ª palavra que aparece decide
_SISTEMAS_DA_REDE = (
    ("agua_quente", ("água quente", "agua quente")),
    ("agua_fria", ("água fria", "agua fria")),
    ("esgoto", ("esgoto",)),
    ("pluvial", ("pluvial", "águas pluviais", "aguas pluviais")),
    ("gas", ("gás", "gas ")),
    ("incendio", ("incêndio", "incendio", "sprinkler", "hidrante")),
    ("alimentacao", ("alimentação", "alimentacao", "recalque")),
)


def _sistema_da_rede(desc) -> str:
    d = " %s " % str(desc or "").lower()
    for nome, chaves in _SISTEMAS_DA_REDE:
        if any(k in d for k in chaves):
            return nome
    return ""


def linhas_de_rede_inteira(items, ja_marcadas=()):
    """A linha da REDE INTEIRA ("todos os diâmetros", "rede geral") convivendo com
    as linhas por diâmetro do mesmo sistema. Mesmo formato de achado de
    `linhas_pai_e_filho` (com `fecha`), sem alterar nada.

    `ja_marcadas`: índices que `linhas_pai_e_filho` já marcou (não repete)."""
    pulas = set(ja_marcadas or ())
    norm = []
    for it in (items or []):
        desc = str(_campo_do_item(it, "description", "") or "")
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            q = 0.0
        norm.append((desc,
                     str(_campo_do_item(it, "unit", "") or "").strip().lower(), q,
                     str(_campo_do_item(it, "discipline", "") or "").strip().lower(),
                     str(_campo_do_item(it, "ref_sheet", "") or "").strip().lower(),
                     bool(_RE_REDE_INTEIRA.search(desc)), _sistema_da_rede(desc)))
    achados = []
    for i, (desc, un, q, disc, prancha, inteira, sist) in enumerate(norm):
        if (i in pulas or not inteira or not sist or q <= 0
                or un not in _UNIDADES_DE_METRO or _RE_LINHA_TOTAL.search(desc)):
            continue
        partes = [j for j, n in enumerate(norm)
                  if j != i and not n[5] and n[2] > 0 and n[1] == un and n[3] == disc
                  and n[4] == prancha and n[6] == sist and _RE_TEM_DIAMETRO.search(n[0])]
        if not partes:
            continue
        soma = sum(norm[j][2] for j in partes)
        folga = abs(soma - q) / q
        achados.append({"indice": i, "descricao": desc, "unidade": un, "quantidade": q,
                        "n_partes": len(partes), "soma_partes": round(soma, 2),
                        "folga": round(folga, 3), "indices_partes": partes,
                        "fecha": folga < 0.35})
    return achados


# ══════════════════════════════════════════════════════════════════════
#  ATRIBUTO DISTINTIVO — o que NUNCA pode ser fundido (regra dura nº4)
# ══════════════════════════════════════════════════════════════════════
# 🚨 Por que existe (17/08/2026, caso cliente-20): a passada 2 do
# `_consolidate_items` funde dois itens quando as descrições têm >= 2
# palavras em comum. Em projeto ESTRUTURAL toda linha compartilha
# "armadura" + "vigas" — então Ø8, Ø12,5 e Ø16 caíam na mesma família e a
# linha fundida ficava com a quantidade de UMA só.
#
# Medido em bancada com o padrão real (12 pranchas × 6 bitolas):
#   72 linhas / 18.168 kg  ->  1 linha / 508 kg   (97% da obra evaporou)
#
# Bitola é atributo que muda a COMPRA: aço Ø8 e Ø16 são materiais
# diferentes, com preço e dobra diferentes. Fundir viola a regra dura nº4
# ("cor, PD, tipo específico nunca somem porque afetam compra real") e
# ainda entrega um número que não corresponde a nada (regra nº1).
#
# Esta função extrai os atributos que IDENTIFICAM o item dentro da
# família. Se dois itens têm atributos distintos e não-vazios, eles NÃO
# são duplicata um do outro — seja qual for a semelhança do texto.

# 🪤 1ª versão comparava por INTERSEÇÃO de todos os atributos juntos — e
# "CA-50" em comum fazia Ø8 e Ø16 parecerem o mesmo item (o teste pegou).
# O certo é comparar POR CATEGORIA: bitola com bitola, classe com classe.
# Mesma categoria + valor diferente = item diferente, ponto.
_ATRIB_POR_CATEGORIA = (
    # bitola/diâmetro — a que motivou tudo (aço Ø8 ≠ aço Ø16)
    ("bitola", (
        _re.compile(r"(?:ø|\bo\b|diam[eê]tro|diam|bitola)\s*(\d{1,3}(?:[.,]\d)?)\s*mm", _re.I),
        _re.compile(r"ø\s*(\d{1,3}(?:[.,]\d)?)", _re.I),
    )),
    # classe do aço: CA-50 ≠ CA-60 (materiais diferentes, preço diferente)
    ("classe_aco", (_re.compile(r"\bca[\s\-]?(\d{2})\b", _re.I),)),
    # resistência do concreto: fck 25 ≠ fck 30
    ("fck", (_re.compile(r"\bfck\s*(\d{2,3})\b", _re.I),)),
    # dimensão: 10x10 ≠ 25x15
    # 🩸 14/10/2026 (fc14a25f): em milímetro — "1964mm × 2882mm", "955mm × 2882mm",
    # "1534mm × 2882mm" — a 1ª não casava (4 dígitos, "mm" colado) e quatro
    # persianas de largura diferente viraram "1964mm × 2882mm — 4 variantes".
    ("dimensao", (_re.compile(r"\b(\d{1,3}(?:[.,]\d{1,2})?\s*[x×]\s*\d{1,3}(?:[.,]\d{1,2})?)\b", _re.I),
                  _re.compile(r"(?<![\d.,])(\d{1,4}(?:[.,]\d{1,2})?\s*mm\s*[x×]\s*\d{1,4}(?:[.,]\d{1,2})?"
                              r"|\d{1,4}(?:[.,]\d{1,2})?\s*[x×]\s*\d{1,4}(?:[.,]\d{1,2})?\s*mm)(?!\d)", _re.I))),
    # código de projeto/legenda: LM1 ≠ LM2, P3 ≠ P7
    # código de projeto/legenda. 🪤 Aceita HÍFEN e prefixo de 2 letras: sem
    # isso "Porta de madeira PM-01" e "Porta de vidro PV-01" fundiam numa linha
    # só — bug PRÉ-EXISTENTE que o controle negativo desta correção revelou.
    # Inclui V\d (viga) e P\d (pilar): "vigas V1 a V12" e "vigas V13 a V31" são
    # trechos DIFERENTES da obra e não devem ser deduplicados entre si.
    ("codigo", (_re.compile(
        r"\b((?:pm|pv|pe|lm|ln|lum|dry|dw|div|pd|ve|vm|p|j|v)[\s\-]?\d{1,3})\b",
        _re.I),
        # 🩸 24/09/2026 (job b6df4f3d): "LMN02"…"LMN24" — 23 luminárias
        # DIFERENTES, 1 un cada — viraram "Lum_2_PL — 23 variantes
        # consolidadas, 23 un": o prefixo de 3 letras não casava acima e a
        # trava achou que eram o mesmo item. Código de legenda colado:
        # 2–4 letras + 2–3 dígitos (+ letra de variante: LMN05A, AL004).
        _re.compile(r"\b([a-z]{2,4}\d{2,3}[a-z]?)\b", _re.I),
    )),
)


def atributos_distintivos(desc: str) -> dict:
    """{categoria: valor} dos atributos que IDENTIFICAM o item na família.

    Categorias: bitola, classe_aco, fck, dimensao, codigo. Vazio = nada
    distintivo (a fusão segue as regras antigas).
    """
    out = {}
    if not desc:
        return out
    s = str(desc)
    for cat, regexes in _ATRIB_POR_CATEGORIA:
        for rx in regexes:
            m = rx.search(s)
            if m:
                v = (m.group(1) or "").strip().lower()
                v = _re.sub(r"\s+", "", v).replace(",", ".")
                if cat == "dimensao":
                    # "1964mm×2882" = "1964 x 2882 mm" = "1964×2882"
                    v = v.replace("mm", "").replace("×", "x")
                v = v.lstrip("0") or "0"
                if v:
                    out[cat] = v
                break
    return out


def pode_fundir(desc_a: str, desc_b: str) -> bool:
    """False quando os dois itens têm a MESMA categoria com valor DIFERENTE.

    🪤 Categoria presente em só um dos dois não bloqueia: "Armadura — total"
    (sem bitola) continua fundível com qualquer irmã pelas regras antigas —
    senão isto viraria um "nunca funde" e desfaria consolidação legítima
    (réplica por departamento, variante de legenda).
    """
    a, b = atributos_distintivos(desc_a), atributos_distintivos(desc_b)
    for cat in set(a) & set(b):
        if a[cat] != b[cat]:
            return False
    return True


# ══════════════════════════════════════════════════════════════════════
#  FUSÃO POR QUANTIDADE IGUAL — só junta o que é o MESMO item
# ══════════════════════════════════════════════════════════════════════
# 🩸 22/09/2026 (jobs 844603fb e f8d8e6d8). As passadas 1 e 2 do
# `_consolidate_items` juntam linhas com a MESMA quantidade e ficam com a
# quantidade de UMA só. Existem pra tirar o dobro de verdade: o mesmo item
# lido em duas pranchas/vistas ("Forro — Varanda" e "Forro de gesso liso —
# Varanda"), ou a mesma medida que veio em unidades trocadas (m² × ml).
# Só que quantidade igual é coincidência comum, e o critério era "mesmo
# primeiro substantivo OU 2 palavras em comum":
#   - 844603fb (planta de pontos): interruptor sumiu dentro de tomada (as duas
#     dizem "simples monopolar") e o ponto de tomada a H=1,80 m dentro do de
#     H=1,30 m (a chave da passada 1 corta tudo depois do " — "). Dos 67
#     interruptores que a IA contou, a planilha ficou com 10;
#   - f8d8e6d8 (estrutura): o concreto do poço de sucção dentro do concreto do
#     poço com depósito de areia; o do radier EL.332.70 dentro do da laje
#     EL.335.60; a fôrma de um poço dentro da do outro, em pranchas diferentes.
# 🔑 Agora a fusão exige as DUAS coisas:
#   (1) nada que diferencie os dois (`motivo_para_nao_fundir`);
#   (2) prova de que é o mesmo item (`prova_de_mesmo_item`).
# 🪤 Na dúvida ficam duas linhas: duplicar é um erro que o arquiteto VÊ na
# planilha; apagar é um que ele não tem como ver (a mesma decisão que a
# passada 6 tomou em 06/09).
# 🪤 `pode_fundir`, acima, fica como estava: a passada 6 (o aviso de "aparece
# em N pranchas"), a 3 e a réplica da 1 — as que SOMAM ou só avisam — ainda
# usam só ele. Esta régua é das fusões que GUARDAM A QUANTIDADE DE UMA SÓ.

# artigo, preposição e as palavras genéricas da chave da passada 1.
# 🪤 Menos o MATERIAL ("cerâmico", "metálico"), que a chave trata como genérico:
# aqui "Piso cerâmico" × "Piso vinílico" são dois pisos.
_VAZIAS_FUSAO = frozenset((
    "a", "o", "e", "ou", "as", "os", "de", "do", "da", "dos", "das", "d",
    "para", "p", "com", "c", "em", "no", "na", "nos", "nas", "ao", "aos",
    "por", "sem", "sob", "sobre", "entre", "ate", "um", "uma", "cada",
    "nova", "novo", "novas", "novos", "existente", "existentes", "conforme",
    "especificacao", "especificacoes", "projeto", "instalacao", "execucao",
    "fornecimento", "fornecida", "fornecido", "tipo", "tipos", "cor", "modelo",
    "padrao", "altura", "comprimento", "largura", "espessura", "area", "areas",
    "m2", "m", "un", "ml",
    "incluindo", "inclui", "inclusive", "incluso", "inclusos", "total",
))

# posição na obra: guarda-corpo da fachada frontal não é o da lateral leste
_POSICOES_FUSAO = frozenset((
    "frontal", "lateral", "fundos", "posterior", "norte", "sul", "leste", "oeste",
))

# unidades que medem (comprimento/área/volume): a IA troca uma pela outra na
# MESMA medida. "6 m²" de armário × "6 un" de módulo não é troca, é outra coisa.
_UNIDADES_DE_MEDIDA_FUSAO = frozenset(("m", "ml", "m²", "m³"))

# palavras de linha VAGA: dizem o que falta na prancha, não o que o item é.
# 🔑 Sem elas "Forro — Varanda — tipo e acabamento a confirmar" (a leitura
# vaga) cabe em "Forro de gesso liso — Varanda (37,98 m²)" (a completa).
_LACUNA_FUSAO = frozenset((
    "confirmar", "confirmado", "confirmada", "definir", "definido", "definida",
    "especificado", "especificada", "especificados", "especificadas",
    "especificar", "informado", "informada", "indicado", "indicada",
    "indicados", "indicadas", "indicacao", "legenda", "prancha", "pranchas",
    "planta", "plantas", "nesta", "neste", "desta", "deste", "analisada",
    "analisadas", "memorial", "descritivo", "visivel", "identificado",
    "identificada", "identificados", "identificadas", "nao", "acabamento",
    "detalhe", "fabricante", "referencia", "estimado", "estimada", "ver",
    "mesmo", "mesma", "geral", "item", "itens",
))

# palavras de ação que vêm ANTES do item ("Assentamento de piso" é piso)
_ACOES_FUSAO = frozenset((
    "aplicacao", "assentamento", "colocacao", "montagem", "levantamento",
    "construcao", "confeccao", "implantacao", "execucao", "fornecimento",
    "instalacao", "fabricacao",
))

# pares que se EXCLUEM: parede interna não é parede externa
_OPOSTOS_FUSAO = (
    ("interna", "externa"), ("masculino", "feminino"), ("fria", "quente"),
    ("entrada", "saida"), ("superior", "inferior"), ("esquerda", "direita"),
    ("positiva", "negativa"), ("agua", "esgoto"), ("maior", "menor"),
)

# aparelhos: ponto de esgoto do mictório não é o da bacia e do lavatório.
# 🪤 Sem "banheira": na raiz ela é "banheir", a mesma de "banheiro" (ambiente).
_APARELHOS_FUSAO = frozenset((
    "bacia", "vaso", "mictorio", "lavatorio", "pia", "cuba", "tanque", "chuveiro",
    "ducha", "bebedouro", "torneira", "ralo", "filtro", "geladeira",
    "fogao", "cooktop", "forno", "microondas", "lavadora", "secadora",
))

# cor do material: "cor VERDE COLONIAL" × "cor branco neve" são duas pinturas.
# 🪤 "(cor ciano na planta)" é a cor do HACHURADO do desenho, não do material —
# sai antes de comparar.
_CORES_FUSAO = frozenset((
    "branco", "preto", "cinza", "grafite", "verde", "azul", "amarelo", "vermelho",
    "marrom", "bege", "rosa", "roxo", "laranja", "dourado", "prata", "creme",
    "terracota", "vinho", "caramelo",
))
_RX_COR_DO_DESENHO = _re.compile(
    r"(?:\bcor\s+)?[\w/\s\-]{0,40}?\s+(?:na|da|em)\s+planta\b|\bhachura\s+\w+", _re.IGNORECASE)
# "cor CAMURÇA" × "cor AREIA": o nome que vem depois de "cor" também é cor
_RX_NOME_DA_COR = _re.compile(r"\bcor(?:es)?\s*[:=]?\s+([a-z]{3,})", _re.IGNORECASE)

# elementos e superfícies da obra: radier não é laje, parede não é forro
_ELEMENTOS_FUSAO = frozenset((
    "poco", "caixa", "reservatorio", "cisterna", "tanque", "camara", "bloco",
    "laje", "radier", "sapata", "viga", "pilar", "muro", "cortina", "escada",
    "rampa", "galeria", "estaca", "tubulao", "baldrame", "marquise",
    "platibanda", "parede", "forro", "teto", "piso", "fachada", "calcada",
))

# ambientes: o piso da varanda não é o piso da sala de TV
_AMBIENTES_FUSAO = frozenset((
    "sala", "quarto", "qto", "suite", "dormitorio", "banheiro", "bwc", "wc",
    "lavabo", "cozinha", "copa", "varanda", "sacada", "terraco", "closet",
    "escritorio", "circulacao", "corredor", "hall", "deposito", "lavanderia",
    "garagem", "recepcao", "estar", "jantar", "despensa", "gourmet",
    "quiosque", "auditorio", "vestiario", "refeitorio", "almoxarifado",
    "guarita", "lixeira", "estacionamento", "mezanino", "banho",
))
# 🩸 22/09/2026 (revisão): "Ralo — Lavabo 01" × "Ralo — Banho de Serviço" fundiam — "banho"
# não era ambiente. Na raiz ele é "banh" e o banheiro é "banheir": o sinônimo junta os
# dois, senão "Banho social" × "Banheiro social" (o mesmo cômodo) viraria um conflito.
_SINONIMOS_AMBIENTE_FUSAO = {"banho": "banheiro"}

# estruturas que costumam ter NOME ("poço de sucção", "caixa de inspeção")
_NOMEADAS_FUSAO = frozenset((
    "poco", "caixa", "reservatorio", "cisterna", "tanque", "camara", "bloco",
    "laje", "casa", "galeria", "estacao", "torre", "muro", "cortina",
))
_PREP_DO_NOME = frozenset(("de", "do", "da", "dos", "das", "com", "c", "d", "para", "p"))

# rótulo: "Banheiro 01" × "Banheiro 02", "Conjunto CD" × "Conjunto CE", "Lote 01"
# 🪤 o rótulo é número ou SIGLA EM MAIÚSCULA: "casa de bombas" não tem rótulo "de"
# 🩸 22/09/2026 (revisão): "posição 1" × "posição 2" de um bloqueio de madeira fundiam
# (os números soltos dos dois lados se cancelavam) — "posição" também rotula.
_RX_ROTULO = _re.compile(
    r"(?i:\b(conjunto|lote|bloco|torre|quadra|setor|ala|trecho|etapa|fase|apto|"
    r"apartamento|sala|quarto|qto|su[ií]te|banheiro|wc|bwc|quiosque|dormit[oó]rio|"
    r"garagem|vaga|jardim|servi[cç]o|circ|circuito|posi[cç][aã]o|pos))s?\.?\s+(?:n[º°o.]\s*)?"
    r"([A-Z]{0,3}\d{1,3}(?:[.\-]\d{1,3})*|[A-Z]{1,3})\b")

# até onde vai a CABEÇA da descrição — o nome do item, antes do detalhe.
# 🪤 Inclui os cortes da chave da passada 1 (" departamento ", " sala "...): sem
# eles "Demarcação — departamento RH" e "— departamento Marketing", réplicas que a
# passada 1 SOMA de propósito, teriam nomes que se excluem.
_RX_FIM_DA_CABECA = _re.compile(
    r"\s[—–-]\s|[(,;:]|\sconforme\s|\s/\s|\s(?:departamento|deptos|do depto|da sala|sala|"
    r"para sala)\s", _re.IGNORECASE)

# 🔑 cobertura mínima: quanto do que a descrição MAIS CURTA diz tem que estar
# na outra. 📏 Replay de 22/09 (33 jobs de cliente, llm_cache de 60 d): entre
# 0,60 e 0,75 ficam duplicatas de verdade ("Piso — Garagem (17,38 m²) — a
# definir" × "Piso em concreto desempenado — Garagem"; "Transporte de material
# excedente (bota-fora)" em duas pranchas); abaixo de 0,60 começam os pares
# diferentes que nenhuma outra régua pega ("Ponto de detecção de incêndio —
# acionador manual" × "— sensor/detector", 0,57).
COBERTURA_MINIMA_FUSAO = 0.60

_NUMERO_EXTENSO = {"uma": "1", "um": "1", "duas": "2", "dois": "2", "tres": "3",
                   "quatro": "4"}


def _raiz_fusao(t: str) -> str:
    """Raiz grosseira: plural e gênero ("internas" e "internos" → "intern")."""
    if any(ch.isdigit() for ch in t):
        return _re.sub(r"(?<!\d)0+(?=\d)", "", t)          # "p09" == "p9", "100" fica
    if len(t) > 4 and t.endswith("oes"):
        t = t[:-3] + "ao"                                  # botões → botao
    elif len(t) > 5 and t.endswith(("res", "zes", "les")):
        t = t[:-2]                                         # interruptores
    elif len(t) > 4 and t.endswith("ns"):
        t = t[:-2] + "m"                                   # ferragens
    elif len(t) > 3 and t.endswith("s"):
        t = t[:-1]
    # 🪤 sem cortar o "o" de "-ão": "portao" viraria "porta"
    if len(t) >= 5 and t[-1] in "ao" and not t.endswith("ao"):
        t = t[:-1]                                         # preto/preta
    return t


# os vocabulários acima, na mesma raiz em que os tokens são comparados
_LACUNA_R = frozenset(map(_raiz_fusao, _LACUNA_FUSAO))
_ACOES_R = frozenset(map(_raiz_fusao, _ACOES_FUSAO))
_OPOSTOS_R = tuple((_raiz_fusao(x), _raiz_fusao(y)) for x, y in _OPOSTOS_FUSAO)
_ELEMENTOS_R = frozenset(map(_raiz_fusao, _ELEMENTOS_FUSAO))
_AMBIENTES_R = frozenset(map(_raiz_fusao, _AMBIENTES_FUSAO))
_SINONIMO_AMBIENTE_R = {_raiz_fusao(k): _raiz_fusao(v) for k, v in _SINONIMOS_AMBIENTE_FUSAO.items()}
_NOMEADAS_R = frozenset(map(_raiz_fusao, _NOMEADAS_FUSAO))
_POSICOES_R = frozenset(map(_raiz_fusao, _POSICOES_FUSAO))
_APARELHOS_R = frozenset(map(_raiz_fusao, _APARELHOS_FUSAO))
_CORES_R = frozenset(map(_raiz_fusao, _CORES_FUSAO))


def _texto_fusao(desc: str) -> str:
    return _sem_acento(desc or "").lower()


def _tokens_fusao(desc: str) -> list:
    """Palavras que dizem o que o item É, em ordem, já na raiz.

    Número com casa decimal ou com unidade ("37,98 m²", "3 cm") sai: é MEDIDA,
    e medida é comparada pelos atributos. Número solto fica ("Suíte 03").
    """
    s = _texto_fusao(desc)
    s = _re.sub(r"\d+[.,]\d+", " ", s)
    s = _re.sub(r"\b\d+\s*(?:mm|cm|m|m2|m3|kg|w|a|v|l|btu|mpa)\b", " ", s)
    out = []
    for t in _re.findall(r"[a-z0-9]+", s):
        if len(t) < 2 or t in _VAZIAS_FUSAO:
            continue
        out.append(_raiz_fusao(t))
    return out


def _substantivo_fusao(tokens: list) -> str:
    """O primeiro nome de coisa: "Execução de alvenaria nova" → alvenaria."""
    for t in tokens:
        if len(t) >= 3 and not any(ch.isdigit() for ch in t) \
                and t not in _ACOES_R and t not in _LACUNA_R:
            return t
    return ""


def _conjunto(regexes, s, norm) -> frozenset:
    vals = set()
    for rx in regexes:
        for m in rx.finditer(s):
            v = norm(m)
            if v:
                vals.add(v)
    return frozenset(vals)


def _num(v: str) -> float:
    return float(str(v).replace(",", "."))


def _norm_altura(m) -> str:
    """Altura em centímetros. "0,30 cm do piso" é erro de digitação de metro."""
    try:
        v = _num(m.group(1))
    except (TypeError, ValueError):
        return ""
    u = (m.group(2) or "").lower() if m.re.groups >= 2 else ""
    if u == "m" or (u == "cm" and v < 5) or (not u and v < 10):
        v *= 100
    return str(int(round(v)))


_RX_ALTURA = (
    _re.compile(r"\b[Hh]\s*[=:]\s*(\d{1,3}(?:[.,]\d{1,2})?)\s*(cm|m)?(?![a-z0-9])", _re.I),
    _re.compile(r"(\d{1,3}(?:[.,]\d{1,2})?)\s*(cm|m)\s+do\s+piso", _re.I),
    _re.compile(r"\baltura\s*(?:de\s*)?(\d{1,3}(?:[.,]\d{1,2})?)\s*(cm|m)\b", _re.I),
)
# corrente: "20A", "10 A", "2P+T-20A" — A MAIÚSCULO, senão "110 a 120" casaria
_RX_CORRENTE = (_re.compile(r"(?<![\w.,])(\d{1,3})\s?A\b"),)
_RX_TENSAO = (_re.compile(r"(?<![\w.,])(\d{2,3})\s?V(?:CA|AC)?\b"),)
_RX_POTENCIA = (_re.compile(
    r"(?<![\w.,])(\d{1,3}\.\d{3}(?:,\d)?|\d{1,4}(?:[.,]\d)?)\s?[Ww]\b"),)
_RX_BTU = (_re.compile(r"(\d{1,3}(?:[.\s]?\d{3})?)\s*btu", _re.I),)
_RX_LITROS = (_re.compile(r"(?<![\w.,])(\d{1,3}(?:[.\s]?\d{3})?)\s*(?:l|litros)\b", _re.I),)
_RX_TECLAS = (_re.compile(r"\b(\d|uma|duas|tres|tr[eê]s|quatro)\s+teclas?\b", _re.I),)
_RX_NIVEL = (
    _re.compile(r"\bel\s*\.?\s*[+\-]?\s*(\d{1,4}[.,]\d{1,3})", _re.I),
    _re.compile(r"\bn[ií]vel\s*[+\-]?\s*(\d{1,4}[.,]\d{1,3})", _re.I),
)
_RX_PAVIMENTO = (
    _re.compile(r"\b(t[eé]rreo|subsolo|mezanino)\b", _re.I),
    _re.compile(r"\bpavimento\s+(superior|\d{1,2})\b", _re.I),
    _re.compile(r"\b(\d{1,2})\s*[ºo°]\s*(?:pav|andar)", _re.I),
)
# medida: "80×80cm", "0,90 × 2,10 m", "4x2" — em qualquer ordem ("2×4" = "4×2")
_RX_MEDIDA = (_re.compile(
    r"(?<![\d.,])(\d{1,3}(?:[.,]\d{1,2})?)\s*[x×]\s*(\d{1,3}(?:[.,]\d{1,2})?)(?![\d])", _re.I),)
# 🩸 22/09/2026 (revisão): a prancha em polegada traz o métrico entre colchetes —
# "altura 2'-6\" [762mm]" × "2'-6 1/2\" [775mm]" são duas peças.
_RX_MEDIDA_MM = (_re.compile(r"\[\s*(\d{1,4}(?:[.,]\d{1,2})?)\s*mm\s*\]", _re.I),)
# bitola: "diâmetro 32mm", "ø25", "DN 50", "Ø3/4\"" (o `pode_fundir` não lê o "â")
_RX_BITOLA = (
    _re.compile(r"(?:di[aâ]metro|diam\.?|ø|⌀|\bdn)\s*(\d{1,2}\s*/\s*\d{1,2}|\d{1,3}(?:[.,]\d)?)", _re.I),
)
# código de projeto/legenda: LM05c, PM02, CP.01, EEM.03, EQc.13, P21, V3
_RX_CODIGO = (_re.compile(
    r"(?<![A-Za-z0-9.])([A-Z]{1,4}[a-z]?(?:\.[A-Za-z]{1,3})*)[.\-]?(\d{1,3}(?:[.\-]\d{1,3})*)"
    r"(?:[.\-]?([a-zA-Z]))?(?![A-Za-z0-9])"),)
_NAO_E_CODIGO = frozenset(("NBR", "ABNT", "CA", "DN", "PVC", "BTU", "IP", "AF", "EL",
                           "NR", "ISO", "UV", "LED", "KW", "A", "W", "MPA", "TR", "CPVC"))


def _norm_simples(m) -> str:
    return _re.sub(r"\s+", "", m.group(1) or "").replace(",", ".").lower()


def _norm_numero(m) -> str:
    try:
        return "%g" % _num(_re.sub(r"[\s.](?=\d{3}\b)", "", m.group(1)))
    except (TypeError, ValueError):
        return ""


def _norm_bitola(m) -> str:
    v = _re.sub(r"\s+", "", m.group(1) or "")
    if "/" in v:
        return v                                   # polegada: "3/4"
    try:
        return "%g" % _num(v)                      # "5,0" == "5"
    except (TypeError, ValueError):
        return ""


def _norm_teclas(m) -> str:
    v = _sem_acento(m.group(1) or "").lower()
    return _NUMERO_EXTENSO.get(v, v)


def _norm_nivel(m) -> str:
    try:
        return "%.2f" % _num(m.group(1))
    except (TypeError, ValueError):
        return ""


def _norm_pavimento(m) -> str:
    return _sem_acento(m.group(1) or "").lower()


def _norm_medida(m) -> str:
    try:
        a, b = sorted((_num(m.group(1)), _num(m.group(2))))
    except (TypeError, ValueError):
        return ""
    return "%gx%g" % (a, b)


def _norm_codigo(m) -> str:
    pre = m.group(1) or ""
    if pre.upper().split(".")[0] in _NAO_E_CODIGO:
        return ""
    # "QLF-10-1" × "QLF-10-2", "QTR-10-A" × "QTR-10-B", "T1.14" × "T1.15"
    num = "-".join(str(int(p)) for p in _re.split(r"[.\-]", m.group(2)))
    return "%s%s%s" % (pre.upper(), num, (m.group(3) or "").lower())


def _atributos_fusao(desc: str) -> dict:
    """{categoria: conjunto de valores} — o que muda a COMPRA do item."""
    s = str(desc or "")
    cats = {
        "altura": _conjunto(_RX_ALTURA, s, _norm_altura),
        "corrente": _conjunto(_RX_CORRENTE, s, _norm_simples),
        "tensao": _conjunto(_RX_TENSAO, s, _norm_simples),
        "potencia": _conjunto(_RX_POTENCIA, s, _norm_numero),
        "btu": _conjunto(_RX_BTU, s, _norm_numero),
        "litros": _conjunto(_RX_LITROS, s, _norm_numero),
        "teclas": _conjunto(_RX_TECLAS, s, _norm_teclas),
        "nivel": _conjunto(_RX_NIVEL, s, _norm_nivel),
        "pavimento": _conjunto(_RX_PAVIMENTO, s, _norm_pavimento),
        "medida": _conjunto(_RX_MEDIDA, s, _norm_medida),
        "medida_mm": _conjunto(_RX_MEDIDA_MM, s, _norm_numero),
        "bitola": _conjunto(_RX_BITOLA, s, _norm_bitola),
        "codigo": _conjunto(_RX_CODIGO, s, _norm_codigo),
    }
    return {k: v for k, v in cats.items() if v}


def alturas_diferentes(desc_a, desc_b) -> bool:
    """As duas descrições dizem ALTURAS de instalação diferentes?

    A mesma régua de altura da fusão (`_RX_ALTURA` + `_norm_altura`, em cm): "h=1,10",
    "110 cm do piso" e "altura 1,10 m" são a mesma altura. Altura de um lado só
    não conta.
    🩸 29/09/2026 (caso 18c57c3c): os pontos de força da condensadora a h=3,00 m,
    h=3,50 m e na fachada a h=0,80 m viraram "3 variantes consolidadas" com a
    descrição de um deles. As passadas 1 e 2 já separavam alturas (pelo
    `motivo_para_nao_fundir`); a passada 3 perguntava só ao `pode_fundir`.
    """
    ha = _atributos_fusao(desc_a).get("altura") or frozenset()
    hb = _atributos_fusao(desc_b).get("altura") or frozenset()
    return bool(ha and hb and not (ha & hb))


def assinatura_de_atributos(desc: str) -> tuple:
    """Os atributos de compra num formato que entra em CHAVE de agrupamento.

    🩸 22/09/2026 (844603fb): a chave da passada 1 corta tudo depois do " — ",
    e "Ponto de tomada — H=1,80m" e "Ponto de tomada — H=1,30m" viravam a mesma
    linha. Com a assinatura na chave, a altura não some antes de ser comparada.
    """
    _at = dict(_atributos_fusao(desc))
    _at.update({"rotulo:" + k: v for k, v in _rotulos_fusao(desc).items()})
    return tuple(sorted((k, tuple(sorted(v))) for k, v in _at.items()))


def _prancha_da_ref(ref_sheet: str) -> str:
    """Arquivo + página: "x.pdf (p3 · Planta)" → "x.pdf#p3". Vazio = sem prancha."""
    r = str(ref_sheet or "").strip()
    arq = r.split(" (")[0].strip().lower()
    m = _re.search(r"\(\s*p(\d+)\b", r)
    return arq + ("#p" + m.group(1) if m else "")


# número de REFERÊNCIA não é rótulo do item: "NBR 9050", "SINAPI AF_01/2024",
# "planta baixa 38 e fachadas 39/40", "keynote 26". Um lado citar a norma e o
# outro não, não faz deles dois itens.
_RX_NUMERO_DE_REFERENCIA = _re.compile(
    r"\b(?:nbr|abnt|sinapi|sicor|tcpo|af|ed|prancha|pranchas|folha|folhas|vista|vistas|"
    r"nota|notas|keynote|item|itens|detalhe|detalhes|corte|cortes|planta|plantas|baixa|"
    r"legenda|rev|revisao|fachada|fachadas|elevacao|elevacoes|serie|circuito|circuitos)"
    r"\b[\s._\-:ºo°n]*[\d][\d\s,e/._\-]*", _re.IGNORECASE)


# número com sufixo MINÚSCULO colado: "Comando 1a" × "Comando 1b"
_RX_NUMERO_COM_LETRA = _re.compile(r"(?<![\w.,/])(\d{1,3})([a-z])(?!\w)")


def _numeros_fusao(desc: str) -> frozenset:
    """Números soltos que ROTULAM o item ("Circulação 01", "Pl.vi.fi.02", "Comando 1a")."""
    s = _texto_fusao(desc)
    s = _RX_NUMERO_DE_REFERENCIA.sub(" ", s)
    s = _re.sub(r"\d+[.,]\d+", " ", s)
    s = _re.sub(r"\b\d+\s*(?:mm|cm|m|m2|m3|kg|w|a|v|l|btu|mpa|x)\b", " ", s)
    s = _re.sub(r"\d+\s*[x×]\s*\d+", " ", s)
    out = {str(int(n)) for n in _re.findall(r"(?<![a-z0-9])(\d{1,3})(?![a-z0-9])", s)}
    # 🩸 22/09/2026 (revisão): "Comando 1a (16S)" × "Comando 1b (6S)" de um sistema DALI
    # fundiam. Lido no texto CRU: em minúsculas o "1a" some como ampère, e o sufixo
    # MAIÚSCULO é unidade (10A, 220V) — só o minúsculo é rótulo.
    # 🪤 Sem tirar acento: o NFKD faz do ordinal "1ª categoria" um "1a", e a mesma
    # escavação lida em duas pranchas deixava de fundir (replay, c378477f).
    cru = _RX_NUMERO_DE_REFERENCIA.sub(" ", str(desc or ""))
    out.update("%d%s" % (int(n), l) for n, l in _RX_NUMERO_COM_LETRA.findall(cru))
    return frozenset(out)


# 🩸 28/09/2026 (caso 18c57c3c): a SIGLA entre parênteses é o nome do bloco/da
# legenda — "Disjuntor tripolar (DJIII)" e "Disjuntor (DJKI)" são dois símbolos
# do desenho. O `_RX_CODIGO` só reconhece código COM número (LM05, P21, PM-01), e
# a passada 2 juntou os dois pela quantidade igual (9 × 9): 9 disjuntores
# tripolares sumiram da planilha. Em 90 dias de fusões com sigla, só esse caso
# tinha as DUAS siglas e diferentes; "(PD)" × "(PD)" e "(ST)" × "(ST)" —
# réplicas de verdade — seguem juntando, e sigla de um lado só não bloqueia.
_RX_SIGLA_ENTRE_PARENTESES = _re.compile(r"\(\s*([A-Z][A-Z0-9._\-]{1,11})\s*\)")


def _siglas_fusao(desc: str) -> frozenset:
    """{"DJIII"} — a sigla EM MAIÚSCULA entre parênteses (fora as de norma/material)."""
    return frozenset(m.group(1).rstrip(".") for m in _RX_SIGLA_ENTRE_PARENTESES.finditer(str(desc or ""))
                     if m.group(1).rstrip(".") not in _NAO_E_CODIGO)


def _rotulos_fusao(desc: str) -> dict:
    """{"banheiro": {"1"}, "conjunto": {"CD"}} — o rótulo que separa gêmeos."""
    out: dict = {}
    for m in _RX_ROTULO.finditer(str(desc or "")):
        chave = _raiz_fusao(_sem_acento(m.group(1)).lower())
        v = m.group(2)
        out.setdefault(chave, set()).add(str(int(v)) if v.isdigit() else v)
    return {k: frozenset(v) for k, v in out.items()}


# 🩸 29/09/2026 (caso 18c57c3c, 2ª vez): "Disjuntor (tipo DJIII)" e "Disjuntor (tipo DJKI)",
# 9 un cada, fundiram de novo — a sigla veio com "tipo" dentro do parêntese e a
# trava da sigla (f6356df) depende da REDAÇÃO da IA. O que não depende: a
# observação de cada linha cita o bloco de onde veio a contagem ("Fonte: 9
# INSERTs do bloco 'DJIII'"). Duas linhas com blocos citados DIFERENTES (e nenhum
# em comum) são dois símbolos do desenho — dois itens.
_RX_BLOCO_CITADO = _re.compile(r"\bblocos?\s+['\"\u2018\u201c]([^'\"\u2019\u201d]{1,80})['\"\u2019\u201d]", _re.I)


def blocos_citados(obs) -> frozenset:
    """Os nomes de bloco que a observação cita como fonte (\"bloco 'X'\"), em minúsculas."""
    return frozenset(m.group(1).strip().lower() for m in _RX_BLOCO_CITADO.finditer(str(obs or ""))
                     if m.group(1).strip())


# 🩸 12/10/2026 — a seção AMBIENTE ↔ ÁREA ESCRITA faz a IA entregar uma linha por
# ambiente, e dois ambientes com a MESMA área ("ESTAGIÁRIO GRAD" e "ESTAGIÁRIO
# PÓS", 23,67 m² cada) fundiam na passada 2: o nome está no meio da descrição
# ("Piso — ESTAGIÁRIO PÓS — especificação a definir"), fora da cabeça, e o resto
# é igual. Um ambiente inteiro saía da planilha, no piso e no forro — em 2 de 3
# avaliações com a seção. O que não depende da redação: a observação cita a
# etiqueta de onde veio a área ("etiqueta de ambiente 'ESTAGIÁRIO PÓS = 23,67
# m²'"). Duas linhas que citam etiquetas de nomes DIFERENTES (e nenhum em comum)
# são dois ambientes — dois itens. A mesma régua dos blocos citados (29/09).
# 📏 No banco (45 dias de cliente, seção desligada): 34 fusões em m², lidas uma a
# uma, nenhuma de ambiente diferente — o defeito nasce com a seção ligada.
_RX_AMBIENTE_CITADO = _re.compile(
    r"['\"\u2018\u201c]\s*([^'\"\u2018\u2019\u201c\u201d=]{2,60}?)\s*=\s*\d[\d.,]*\s*m(?:²|2)\s*['\"\u2019\u201d]",
    _re.I)


def ambientes_citados(obs) -> frozenset:
    """Os nomes de ambiente que a observação cita como fonte da área
    ("'NOME = 23,67 m²'"), sem acento e em minúsculas."""
    return frozenset(" ".join(_sem_acento(m.group(1)).lower().split())
                     for m in _RX_AMBIENTE_CITADO.finditer(str(obs or ""))
                     if m.group(1).strip())


# 🩸 13/10/2026 — uma prancha de locação de fundação: "Bloco de coroamento de
# estaca — altura H.B. = 1,50 m" (3 un) absorveu "… altura H.B. = 1,30 m" (3 un).
# Três blocos sumiram da planilha. A régua da altura (`_RX_ALTURA`) lê "h=1,50",
# "altura 1,50 m" e "1,50 m do piso" — não "altura H.B. = 1,50 m": depende da
# REDAÇÃO da IA, como a da sigla dependia. O que não depende: as duas descrições
# são a MESMA frase e só um NÚMERO muda. Se a frase é igual e o número difere, o
# número é o que distingue os dois itens — sejam altura, espessura, vão ou cota.
# Número igual escrito de outro jeito ("1,5" × "1,50") não é diferença, e número
# de referência ("nota 4", "prancha 12") fica de fora, como no `_numeros_fusao`.
# 📏 No banco (90 dias de cliente): 182 fusões com "absorveu" em 25 projetos —
# com a frase igual e só o número diferente, UMA: a do caso.
_RX_NUMERO_ESCRITO_NA_FRASE = _re.compile(r"\d+(?:[.,]\d+)?")


def frase_e_numeros(desc) -> tuple:
    """(a frase sem os números, os números) — a frase em minúsculas, sem acento,
    sem espaço e com "#" no lugar de cada número; os números normalizados
    ("1,50" → "1.5"), na ordem em que aparecem."""
    s = _RX_NUMERO_DE_REFERENCIA.sub(" ", str(desc or ""))
    s = _sem_acento(s).lower()
    numeros = []
    for m in _RX_NUMERO_ESCRITO_NA_FRASE.finditer(s):
        v = m.group(0).replace(",", ".")
        if "." in v:
            v = v.rstrip("0").rstrip(".")
        numeros.append(v.lstrip("0") or "0")
    return "".join(_RX_NUMERO_ESCRITO_NA_FRASE.sub("#", s).split()), tuple(numeros)


def perfil_de_fusao(desc: str, unidade: str = "", ref_sheet: str = "", obs: str = "") -> dict:
    """Tudo o que as duas réguas abaixo comparam, calculado UMA vez por item."""
    brutos = _re.findall(r"[a-z0-9]+", _texto_fusao(desc))
    toks = _tokens_fusao(desc)
    cabeca = _RX_FIM_DA_CABECA.split(str(desc or ""), maxsplit=1)[0]
    # nome de estrutura: lido na sequência CRUA (com as preposições)
    nomes: dict = {}
    for i, t in enumerate(brutos):
        r = _raiz_fusao(t)
        if r not in _NOMEADAS_R:
            continue
        q = set()
        j = i + 1
        if j < len(brutos) and brutos[j] in _PREP_DO_NOME:
            for k in range(j + 1, min(j + 3, len(brutos))):
                w = brutos[k]
                if w in _VAZIAS_FUSAO or w in _PREP_DO_NOME:
                    continue
                rw = _raiz_fusao(w)
                if not any(ch.isdigit() for ch in w) and rw not in _LACUNA_R:
                    q.add(rw)
                break
        nomes.setdefault(r, set()).update(q)
    # ambiente com NOME: "WC Hóspedes" × "WC Bebê", "Quarto Casal" × "Quarto Bebê"
    ambientes_nomes: dict = {}
    for i, t in enumerate(brutos):
        r = _raiz_fusao(t)
        if r not in _AMBIENTES_R:
            continue
        r = _SINONIMO_AMBIENTE_R.get(r, r)
        j = i + 1
        while j < len(brutos) and brutos[j] in _PREP_DO_NOME:
            j += 1
        q = set()
        if j < len(brutos):
            w = brutos[j]
            rw = _raiz_fusao(w)
            if w.isalpha() and len(w) >= 3 and w not in _VAZIAS_FUSAO \
                    and rw not in _LACUNA_R and rw not in _ACOES_R:
                q.add(rw)
        ambientes_nomes.setdefault(r, set()).update(q)
    _sem_desenho = _RX_COR_DO_DESENHO.sub(" ", str(desc or ""))
    cores = set(t for t in _tokens_fusao(_sem_desenho) if t in _CORES_R)
    for _m in _RX_NOME_DA_COR.finditer(_sem_acento(_sem_desenho)):
        _c = _raiz_fusao(_m.group(1).lower())
        if _c not in _VAZIAS_FUSAO and _c not in _LACUNA_R:
            cores.add(_c)
    cores = frozenset(cores)
    _u = (unidade or "").strip().lower().replace("2", "²").replace("3", "³")
    return {
        "desc": desc or "",
        "unidade": _u,
        "prancha": _prancha_da_ref(ref_sheet),
        "substantivo": _substantivo_fusao(toks),
        "palavras": frozenset(t for t in toks if t not in _LACUNA_R and t not in _ACOES_R),
        "cabeca": frozenset(t for t in _tokens_fusao(cabeca)
                            if t not in _LACUNA_R and t not in _ACOES_R),
        "raizes": frozenset(toks),
        "atributos": _atributos_fusao(desc),
        "rotulos": _rotulos_fusao(desc),
        "siglas": _siglas_fusao(desc),
        # número solto que rotula o item (medida, unidade e norma já saíram)
        "numeros": _numeros_fusao(desc),
        "elementos": frozenset(t for t in toks if t in _ELEMENTOS_R),
        "ambientes": frozenset(_SINONIMO_AMBIENTE_R.get(t, t) for t in toks if t in _AMBIENTES_R),
        "ambientes_nomes": {k: frozenset(v) for k, v in ambientes_nomes.items()},
        "posicoes": frozenset(t for t in toks if t in _POSICOES_R),
        "aparelhos": frozenset(t for t in toks if t in _APARELHOS_R),
        "cores": cores,
        "nomes": {k: frozenset(v) for k, v in nomes.items()},
        # 29/09: os blocos que a OBSERVAÇÃO cita como fonte (vazio sem obs)
        "blocos": blocos_citados(obs),
        # 12/10: as etiquetas de ambiente que a OBSERVAÇÃO cita como fonte da área
        "ambientes_citados": ambientes_citados(obs),
        # 13/10: a frase sem os números, e os números (ver `frase_e_numeros`)
        "frase_e_numeros": frase_e_numeros(desc),
    }


def _perfil(x) -> dict:
    return x if isinstance(x, dict) else perfil_de_fusao(x)


def motivo_para_nao_fundir(a, b) -> str:
    """'' quando nada DIFERENCIA os dois itens; senão, o motivo em poucas palavras.

    `a` e `b` são perfis (`perfil_de_fusao`) ou descrições. Cada regra só
    bloqueia quando os DOIS lados dizem algo e o que dizem se exclui — atributo
    presente de um lado só não bloqueia (a leitura vaga não diz a altura).
    """
    a, b = _perfil(a), _perfil(b)
    if a["substantivo"] and b["substantivo"] and a["substantivo"] != b["substantivo"]:
        return "substantivo %s × %s" % (a["substantivo"], b["substantivo"])
    if not pode_fundir(a["desc"], b["desc"]):
        return "atributo (bitola/classe/fck/medida/código)"
    for cat in set(a["atributos"]) & set(b["atributos"]):
        va, vb = a["atributos"][cat], b["atributos"][cat]
        # 🪤 código: basta cada lado ter um que o outro não tem — o modelo
        # "RX-24" em comum não faz o filtro FX1 virar o FX2
        if (not (va & vb)) or (cat == "codigo" and (va - vb) and (vb - va)):
            return "%s %s × %s" % (cat, "/".join(sorted(va - vb or va))[:30],
                                   "/".join(sorted(vb - va or vb))[:30])
    # blocos citados como fonte: os dois citam e nenhum em comum → dois símbolos
    if a.get("blocos") and b.get("blocos") and not (a["blocos"] & b["blocos"]):
        return "blocos %s × %s" % ("/".join(sorted(a["blocos"]))[:30],
                                    "/".join(sorted(b["blocos"]))[:30])
    # etiquetas de ambiente citadas como fonte da área: os dois citam e nenhuma
    # em comum → dois ambientes (12/10)
    _ca, _cb = a.get("ambientes_citados"), b.get("ambientes_citados")
    if _ca and _cb and not (_ca & _cb):
        return "ambientes citados %s × %s" % ("/".join(sorted(_ca))[:30], "/".join(sorted(_cb))[:30])
    # sigla entre parênteses: como o código, basta cada lado ter uma que o outro
    # não tem ("(DJIII)" × "(DJKI)"); a mesma sigla, ou sigla de um lado só, não bloqueia
    if (a["siglas"] - b["siglas"]) and (b["siglas"] - a["siglas"]):
        return "sigla %s × %s" % ("/".join(sorted(a["siglas"] - b["siglas"]))[:20],
                                   "/".join(sorted(b["siglas"] - a["siglas"]))[:20])
    for cat in set(a["rotulos"]) & set(b["rotulos"]):
        if not (a["rotulos"][cat] & b["rotulos"][cat]):
            return "rotulo %s %s × %s" % (cat, "/".join(sorted(a["rotulos"][cat])),
                                          "/".join(sorted(b["rotulos"][cat])))
    # número: como o código, basta cada lado ter um que o outro não tem
    # ("tipo 1 — ambiente 9" × "tipo 1 — ambiente 105")
    if (a["numeros"] - b["numeros"]) and (b["numeros"] - a["numeros"]):
        return "numeros %s × %s" % ("/".join(sorted(a["numeros"] - b["numeros"]))[:20],
                                    "/".join(sorted(b["numeros"] - a["numeros"]))[:20])
    # 🔑 o NOME do item (a cabeça, antes do primeiro " — ", vírgula ou
    # parêntese): cada um tem uma palavra que o outro não tem → são dois itens
    # ("Interruptor duplo" × "Interruptor intermediário", "Portão de acesso" ×
    # "Portão de saída"). Se um nome cabe no outro, não é conflito ("Forro" ×
    # "Forro de gesso liso").
    if (a["cabeca"] - b["cabeca"]) and (b["cabeca"] - a["cabeca"]):
        return "nomes %s × %s" % ("/".join(sorted(a["cabeca"] - b["cabeca"]))[:40],
                                  "/".join(sorted(b["cabeca"] - a["cabeca"]))[:40])
    ra, rb = a["raizes"], b["raizes"]
    for x, y in _OPOSTOS_R:
        if (x in ra and y not in ra and y in rb and x not in rb) or \
                (y in ra and x not in ra and x in rb and y not in rb):
            return "lados opostos %s × %s" % (x, y)
    if a["elementos"] and b["elementos"] and not (a["elementos"] & b["elementos"]):
        return "elementos %s × %s" % ("/".join(sorted(a["elementos"])),
                                      "/".join(sorted(b["elementos"])))
    if a["ambientes"] and b["ambientes"] and not (a["ambientes"] & b["ambientes"]):
        return "ambientes %s × %s" % ("/".join(sorted(a["ambientes"])),
                                      "/".join(sorted(b["ambientes"])))
    for amb in set(a["ambientes_nomes"]) & set(b["ambientes_nomes"]):
        qa, qb = a["ambientes_nomes"][amb], b["ambientes_nomes"][amb]
        if qa and qb and not (qa & qb):
            return "ambiente %s %s × %s" % (amb, "/".join(sorted(qa)), "/".join(sorted(qb)))
    for cat in ("posicoes", "aparelhos", "cores"):
        if a[cat] and b[cat] and not (a[cat] & b[cat]):
            return "%s %s × %s" % (cat, "/".join(sorted(a[cat])), "/".join(sorted(b[cat])))
    for est in set(a["nomes"]) & set(b["nomes"]):
        qa, qb = a["nomes"][est], b["nomes"][est]
        if qa and qb and not (qa & qb):
            return "%s %s × %s" % (est, "/".join(sorted(qa)), "/".join(sorted(qb)))
    # 🔑 Em pranchas diferentes, "o poço" de uma não prova ser "o poço de
    # sucção" da outra (f8d8e6d8: a fôrma de 22 m² de dois poços).
    if a["prancha"] and b["prancha"] and a["prancha"] != b["prancha"]:
        for p, q in ((a, b), (b, a)):
            for est, nomes in p["nomes"].items():
                if nomes and not (nomes & q["raizes"]):
                    return "%s %s só numa das pranchas" % (est, "/".join(sorted(nomes)))
    # a MESMA frase com um número diferente: o número distingue os dois (13/10).
    # Por último: quando uma régua de cima sabe dizer O QUE o número é (altura,
    # bitola, dimensão), o motivo é o dela.
    (_fa, _na), (_fb, _nb) = (a.get("frase_e_numeros") or ("", ())), (b.get("frase_e_numeros") or ("", ()))
    if _fa == _fb and _na != _nb:
        return "só o número difere %s × %s" % ("/".join(_na)[:30], "/".join(_nb)[:30])
    return ""


def prova_de_mesmo_item(a, b) -> bool:
    """A mesma quantidade só junta com PROVA de que é o mesmo item:

    - a mesma medida veio em unidades diferentes (a IA errou a unidade de UM
      item: 222,11 m² e 222,11 ml da mesma linha de LED); ou
    - uma descrição CABE na outra: pelo menos `COBERTURA_MINIMA_FUSAO` do que a
      mais curta diz do item está na mais longa ("Forro — Varanda — a
      confirmar" cabe em "Forro de gesso liso — Varanda (37,98 m²)").
    """
    a, b = _perfil(a), _perfil(b)
    if " ".join(a["desc"].lower().split()) == " ".join(b["desc"].lower().split()):
        return True                                  # a mesma linha, repetida
    if a["unidade"] != b["unidade"] and {a["unidade"], b["unidade"]} <= _UNIDADES_DE_MEDIDA_FUSAO:
        return True
    return cobertura_fusao(a, b) >= COBERTURA_MINIMA_FUSAO


def cobertura_fusao(a, b) -> float:
    """Fração das palavras da descrição mais curta que a outra também tem."""
    a, b = _perfil(a), _perfil(b)
    pa, pb = a["palavras"], b["palavras"]
    menor, maior = (pa, pb) if len(pa) <= len(pb) else (pb, pa)
    if not menor:
        return 0.0
    return len(menor & maior) / len(menor)


# ══════════════════════════════════════════════════════════════════════
#  RESSALVA POR DIMENSÃO — nem toda ressalva atinge todo item
# ══════════════════════════════════════════════════════════════════════
# 🚨 Por que existe (17/08/2026): `extraction_has_quality_caveat` é
# tudo-ou-nada. Uma ressalva de UNIDADE (escala suspeita, corrigida por
# plausibilidade) rebaixa TODOS os itens do DXF pra estimado — inclusive
# CONTAGEM DE BLOCO, que não depende de escala nenhuma: 32 janelas são 32
# INSERTs contados, meça-se em milímetro ou em milha.
#
# Custo medido nos últimos 30 dias: de 1.090 linhas em `un`, só 28% saem
# medidas — e parte disso é contagem legítima rebaixada por ressalva de
# escala. No arquivo do cliente-81, as 32 janelas e as 4 geladeiras viraram
# estimado por causa do cabeçalho mentiroso, que não tem nada a ver com
# contar bloco.
#
# 🪤 As outras ressalvas CONTINUAM valendo pra tudo:
#   - extração estéril (0 medições) → nada é confiável, nem contagem;
#   - xref não resolvido → a geometria contada pode estar incompleta.
# A de UNIDADE é dimensional por natureza — e a do DUTO também (29/09): ela
# fala do comprimento de um layer desenhado em duas faces, não de quantos
# blocos o desenho tem. Aqui dizia "é sobre comprimento, mas o item é de duto";
# na prática rebaixava as tomadas e os splits do mesmo arquivo.

_UNIDADES_QUE_DEPENDEM_DE_ESCALA = {
    "m", "ml", "m²", "m2", "m³", "m3", "km", "cm", "mm",
}

# 🩸 26/09 (job 32a27efc): `escala_por_vista` — folha de papel no modelo com
# vistas em escalas diferentes. É de ESCALA: a contagem de pilares e o kg do
# quadro de aço da mesma prancha não dependem dela. 🪤 Chave própria, e não
# `alerta_unidade`: a 5ª régua (rótulo de área que bate) apaga aquela.
#: 🩸 29/09: `planta_repetida` também — o comprimento do layer e a área da
#: hachura somam as cópias; a contagem se decide por tipo (`selo_apos_planta_repetida`).
#: 🩸 30/09: `unidade_cega` — o fator é o palpite de mm; contar bloco não depende dele.
#: 🩸 30/09 (H51): `unidade_contradita_pela_parede` — idem: é o fator que está em dúvida.
_RESSALVAS_SO_DE_ESCALA = ("unidade_suspeita", "alerta_unidade", "escala_por_vista",
                           "escala_ambigua", "unidade_por_desempate", "planta_repetida",
                           "unidade_cega", "unidade_contradita_pela_parede")


def ressalva_de_escala(metadata) -> bool:
    """A extração traz ressalva de ESCALA (a unidade/fator não foi provado)?

    Olha só as chaves de `_RESSALVAS_SO_DE_ESCALA`. A de duto (fala de um layer,
    não da unidade do arquivo) e as não-dimensionais (estéril, xref) não contam —
    mas também não tiram: arquivo com xref E unidade suspeita responde True.
    """
    if not metadata:
        return False
    return any(metadata.get(k) for k in _RESSALVAS_SO_DE_ESCALA)


def caveat_atinge_unidade(metadata, unidade: str) -> bool:
    """A ressalva desta extração impede confirmar um item DESTA unidade?

    - Sem ressalva nenhuma → False.
    - Ressalva NÃO-dimensional (estéril, xref) → True pra qualquer item.
    - Ressalva SÓ de escala (ou de duto) → True apenas pra unidade que depende de escala
      (m, m², m³ e afins). Contagem (`un`), peso (`kg`), verba (`vb`) e tempo
      (`mês`) passam — não se medem com régua.
    """
    if not metadata:
        return False
    _outras = bool(
        metadata.get("extracao_esteril")
        or metadata.get("xref_nao_resolvido")
    )
    if _outras:
        return True
    # 🩸 29/09/2026 (job 6437838e): a do DUTO também é dimensional — fala do
    # comprimento de um layer. Rebaixava o desenho inteiro: 50 contagens de
    # bloco (tomadas, splits, carregadores) de um projeto elétrico, que
    # terminou com 0 linha medida de 311. Em 60 dias, 116 linhas de contagem
    # em 9 projetos. Ver tests/test_ressalva_de_duto_nao_rebaixa_contagem.py.
    _so_escala = (any(metadata.get(k) for k in _RESSALVAS_SO_DE_ESCALA)
                  or bool(metadata.get("duto_medicao_suspeita")))
    if not _so_escala:
        return False
    return (unidade or "").strip().lower() in _UNIDADES_QUE_DEPENDEM_DE_ESCALA


# ══════════════════════════════════════════════════════════════════════
#  5ª RÉGUA — o rótulo de área que BATE com a geometria prova a unidade
# ══════════════════════════════════════════════════════════════════════
# 🚨 Descoberta em 17/08/2026 no arquivo do cliente-81 (75a774af), depois de
# corrigir a unidade por plausibilidade. O pareamento rótulo↔região devolveu:
#
#     "57,16m²"  →  hachura mede  57.16 m²
#     "55,49m²"  →  hachura mede  55.49 m²
#     "62,70m²"  →  hachura mede  62.70 m²
#     "60,87m²"  →  hachura mede  60.87 m²
#
# O número que o PROJETISTA escreveu e o que a GEOMETRIA mede, batendo na
# segunda casa decimal, em quatro ambientes. Isso é a mesma natureza de prova
# da régua das cotas — dado escrito × dado medido — e é a prova mais forte de
# unidade que existe num DXF: se a escala estivesse errada por 10×, 100× ou
# 1000×, nenhum par bateria.
#
# 💰 Por que importa: medido em 30 dias, de 492 linhas em m² só 2 saíram
# MEDIDAS (0,4%). Contar bloco funciona (28%); medir superfície não. Esta é a
# única evidência que vi capaz de virar esse número — e m² é o que o
# orçamentista mais usa (piso, forro, pintura, revestimento).
#
# 🚨 Ela PROMOVE pra 'confirmado' — a direção perigosa da regra nº1. Por isso
# as travas são duras: mínimo de 2 pares independentes, tolerância apertada,
# e o rótulo tem que ser inequivocamente uma ÁREA (traz "m²" escrito).

_RE_ROTULO_AREA = _re.compile(
    r"^\s*(\d{1,5}(?:[.,]\d{1,2})?)\s*(?:m²|m2|M²|M2)\s*$")

_AREA_MIN_PARES = 2       # 1 par pode ser coincidência; 2 independentes, não
_AREA_TOL = 0.02          # ±2%, mesma régua das cotas
_AREA_MIN_M2 = 1.0        # ambiente menor que 1 m² não serve de prova


def rotulo_area_como_numero(texto: str):
    """Número (em m²) de um rótulo que é INEQUIVOCAMENTE uma área.

    Exige o "m²" escrito: "57,16m²" → 57.16. "57,16" sozinho devolve None —
    poderia ser cota, nível, código. Sem ambiguidade não há prova.
    """
    m = _RE_ROTULO_AREA.match(str(texto or ""))
    if not m:
        return None
    try:
        v = float(m.group(1).replace(",", "."))
    except ValueError:
        return None
    return v if v >= _AREA_MIN_M2 else None


#: H94 (02/10/2026) — o rótulo de área ESCRITO NO FIM do texto, depois de "=" ou
#: ":": "MODA ESPORTIVA ÁREA=9,99m²", "QUARTO 1 Ar = 12.34 m²". O
#: `_RE_ROTULO_AREA` só aceita o texto INTEIRO ("57,16 m²") e, medido no acervo,
#: recusava os 100 rótulos de uma loja e 49 de um sobrado. Milhar com ponto
#: ("1.234,56") vale. O "m²" escrito continua obrigatório.
_RE_ROTULO_AREA_NO_FIM = _re.compile(
    r"[=:]\s*(\d{1,3}(?:\.\d{3})+,\d{1,2}|\d{1,5}(?:[.,]\d{1,2})?)\s*(?:m²|m2|M²|M2)\s*$")
#: 🩸 H94 — rótulo ou contorno de LOTE não prova a unidade da PRANCHA: no acervo
#: (evaa4391, projeto de prefeitura) a implantação vinha em cm (o rótulo "ÁREA
#: REAL" no contorno da divisa) e o prédio em mm. "QUADRA" sai junto (quadra do lote; a
#: quadra de esporte perde a prova — conservador). Lido sem acento, minúsculo.
_RE_AREA_DE_LOTE = _re.compile(
    r"\blote\b|terreno|divisa|implanta|\bgleba\b|\bquadra\b|area\s*real|\bc\.?\s*p\.?\s*[=:]")


def rotulo_area_de_comodo(texto: str):
    """Número (m²) de um rótulo de área de CÔMODO — o formato puro
    (`rotulo_area_como_numero`) ou o número + "m²" no FIM, depois de "=" ou ":".
    None para rótulo de LOTE/TERRENO/DIVISA/IMPLANTAÇÃO (`_RE_AREA_DE_LOTE`).
    H94 (02/10/2026)."""
    s = str(texto or "").replace("\\U+00B2", "²").replace("%%178", "²")
    if _RE_AREA_DE_LOTE.search(_sem_acento(s).lower()):
        return None
    v = rotulo_area_como_numero(s)
    if v is not None:
        return v
    m = _RE_ROTULO_AREA_NO_FIM.search(" ".join(s.split()))
    if not m:
        return None
    n = m.group(1)
    if _re.match(r"^\d{1,3}(?:\.\d{3})+,", n):
        n = n.replace(".", "")
    try:
        v = float(n.replace(",", "."))
    except ValueError:
        return None
    return v if v >= _AREA_MIN_M2 else None


def pares_de_prova_por_rotulo(textos, regioes) -> list:
    """H94 (02/10/2026) — os pares rótulo × região que podem PROVAR a unidade.

    Difere de `casar_texto_com_regiao(textos, regioes)` em duas coisas:
    - só os RÓTULOS DE ÁREA DE CÔMODO disputam as regiões — com o nome junto,
      o nome do cômodo ocupava a região primeiro (1 texto por região) e o
      rótulo "43,11 m²" do apartamento ficava sem par (b249f3e4, no acervo);
    - região de layer de LOTE/TERRENO/DIVISA/IMPLANTAÇÃO fica de fora.
    A menor região que contém o rótulo continua ganhando (cômodo ganha do andar).
    """
    def _txt(t):
        return (getattr(t, "text", "") if not isinstance(t, dict) else t.get("text")) or ""

    def _lay(r):
        return (getattr(r, "layer", "") if not isinstance(r, dict) else r.get("layer")) or ""

    rot = [t for t in (textos or []) if rotulo_area_de_comodo(_txt(t)) is not None]
    if not rot:
        return []
    regs = [r for r in (regioes or []) if not _RE_AREA_DE_LOTE.search(_sem_acento(_lay(r)).lower())]
    return casar_texto_com_regiao(rot, regs)


def unidade_provada_por_rotulo(pares, tol: float = _AREA_TOL, leitor=None) -> dict:
    """A unidade está PROVADA pelos rótulos de área da própria prancha?

    `pares`: saída de `casar_texto_com_regiao` — [{texto, area, ...}].
    Devolve {'provada': bool, 'n_batem', 'n_rotulos_area', 'exemplos'}.
    `leitor`: como ler o número do rótulo (padrão: `rotulo_area_como_numero`;
    o H94 passa `rotulo_area_de_comodo`).

    Prova = pelo menos `_AREA_MIN_PARES` rótulos de área batendo ±tol com a
    região que rotulam. 🪤 Só conta rótulos DISTINTOS: a mesma área repetida
    em 4 ambientes iguais é uma evidência, não quatro.
    """
    leitor = leitor or rotulo_area_como_numero
    vistos = set()
    batem = []
    n_rot = 0
    for p in (pares or []):
        alvo = leitor(p.get("texto"))
        if alvo is None:
            continue
        n_rot += 1
        try:
            medida = float(p.get("area") or 0)
        except (TypeError, ValueError):
            continue
        if medida <= 0:
            continue
        if abs(medida - alvo) / alvo <= tol:
            chave = round(alvo, 2)
            if chave in vistos:
                continue
            vistos.add(chave)
            batem.append({"texto": p.get("texto"), "alvo": alvo,
                          "medida": round(medida, 2)})
    return {
        "provada": len(batem) >= _AREA_MIN_PARES,
        "n_batem": len(batem),
        "n_rotulos_area": n_rot,
        "exemplos": batem[:5],
    }


# ══════════════════════════════════════════════════════════════════════════
#  AMBIENTE ↔ ÁREA ESCRITA NA ETIQUETA
# ══════════════════════════════════════════════════════════════════════════
#
# 📏 10/10/2026 — estudo do acervo (342 DXF, 127 jobs). 56 jobs (44 %) têm
# etiqueta de área de cômodo; são 4.223 etiquetas. O prompt levava o NOME e a
# ÁREA em listas separadas de texto, com ×N: "CIRCULAÇÃO ×4" e "49,82 m² ×3" —
# e quem lia tinha de adivinhar qual área é de qual ambiente. Aqui sai o PAR.
#
# Anatomia MEDIDA da etiqueta (não a imaginada):
# - o formato mais comum traz o nome NO MESMO texto: "BANHO ÁREA=16,35m2",
#   "COZINHA Ar = 13.80 m²", "SALA 21 A=38,56 m²" (1.015 das 4.223);
# - nos outros o NOME é um texto e a ÁREA outro, mais abaixo; EMBAIXO da área
#   vem outro atributo ("PD 2.69M", "P=28,30m", "Piso Cerâmico") — por isso só
#   se olha pra CIMA da área;
# - entre o nome e a área cabem até 3 linhas que não são nome (código de
#   acabamento, "+1.00", "P.A."): o nome fica de 1,5 a 5 alturas acima;
# - o nome pode estar em OUTRO layer e ter de 0,88 a 2,2× a letra da área (os
#   atributos têm 0,53–0,67): a régua é a MAIOR das duas letras;
# - o nome pode vir em DUAS linhas ("SANITÁRIO" / "MASCULINO");
# - em cômodo estreito a etiqueta vem GIRADA 90°: "acima" se mede no eixo do
#   PRÓPRIO texto (175 das 2.695 casadas pela posição). 🪤 Adivinhar o giro
#   pela posição trocava um erro por outro; o ângulo vem do arquivo.
# Resultado no acervo: 1.015 pelo mesmo texto + 2.695 pela posição; 513 ficam
# SEM nome (e ficam mesmo: a área não pega o nome do vizinho).
_AMB_DY_MAX = 6.0           # alturas de texto acima da área
#: folga lateral fixa, em alturas… PERTO (4) é a janela medida da etiqueta comum:
#: nome em cima da área. Até 7 entra o nome escrito AO LADO da área (10 alturas
#: ao longo, meia a uma e meia acima) — mas só se nenhuma OUTRA etiqueta de área
#: estiver mais perto daquele nome. 🩸 medido no acervo: numa tabela "valor |
#: nome" com as linhas a 2,5 alturas, sem essa condição o valor casava com o nome
#: da linha de CIMA (20 pares errados em 2 arquivos). Tabela não é etiqueta.
#: E o nome ao lado tem de estar de fato ACIMA da linha da área (o caso medido:
#: meia a uma e meia alturas). O nome NA MESMA LINHA é linha de tabela — no
#: arquivo real ele casava ou não conforme o ruído da 3ª casa da coordenada.
_AMB_DX_PERTO = 4.0
_AMB_DX_BASE = 7.0
_AMB_AO_LADO_DY_MIN = 0.4
_AMB_DX_POR_LETRA = 0.5     # …mais meia altura por letra
_AMB_ALTURA_MIN = 0.8       # o nome não é bem menor que a área (atributo: 0,53–0,67)
_AMB_LETRA_MAX = 3.0        # …nem mais de 3× maior (título de prancha é bem mais)
_AMB_LINHA2_MAX = 2.2       # a 1ª linha de um nome em duas, em alturas do nome
#: letra da 1ª linha sobre a da 2ª: "REUNIÃO" (1,39×) em cima de "10 lugares",
#: "FUNCION." (1,18×) em cima de "(UNISSEX)". Acima de 1,6× é título de setor.
_AMB_LINHA1_LETRA_MAX = 1.6
_AMB_ANGULO_TOL = 15.0      # nome e área da mesma etiqueta têm o mesmo ângulo
#: largura de uma letra, em alturas — só pra achar o INÍCIO do texto alinhado ao
#: centro ou à direita. É ESTIMATIVA (a fonte muda a largura), mas medida: o TEXT
#: alinhado guarda o início e o fim, e em 10.297 textos de 109 arquivos do acervo
#: largura ÷ (caracteres × altura) tem mediana 0,85 (metade entre 0,74 e 0,93).
_AMB_LARGURA_DA_LETRA = 0.85
#: texto que já traz a própria área ("PROFESSORES 13,83M²") é uma etiqueta
#: inteira, não o nome de outra
_RE_AMB_M2_NO_TEXTO = _re.compile(r"\d[\d.,]*\s*m[²2]", _re.IGNORECASE)
#: a etiqueta inteira num texto, sem "=": o nome (começa por letra), espaço, a
#: área e o "m²" no fim
_RE_AMB_NOME_E_AREA = _re.compile(
    r"^([A-Za-zÀ-ÿ].*?)\s+(\d{1,3}(?:\.\d{3})+,\d{1,2}|\d{1,5}(?:[.,]\d{1,2})?)\s*m[²2]\.?$",
    _re.IGNORECASE)
_RE_AMB_SIGLA = _re.compile(r"^[A-Za-zÀ-ÿ]\.?\s?[A-Za-zÀ-ÿ]\.?$")
_AMB_SIGLA_LETRA_TOL = 0.10   # a sigla tem a MESMA letra da área (±10 %)
_AMB_SIGLA_E_ATRIBUTO = frozenset({"pa", "pd"})
#: as palavras que só anunciam a área (as mesmas da cauda "… A = 12,3 m²")
_AMB_PREFIXO_DA_AREA = frozenset({"a", "ar", "af", "ap", "area"})
_AMB_NOME_MAX = 60

_RE_AMB_LETRA = _re.compile(r"[A-Za-zÀ-ÿ]")
#: o que sobra antes do "=" é só um número e/ou um multiplicador — "x6",
#: "894,89x7", "A: 894,89 x 7": conta, não nome. O grupo é o número da frente.
_RE_AMB_CONTA = _re.compile(r"^(?:[A-Za-zÀ-ÿ]{1,5}\s*[:=]\s*)?([\d.,]+)?\s*[xX×*]\s*\d[\d.,]*$")
_RE_AMB_SO_NUMERO = _re.compile(r"^[\s\d.,;:xX×*/+\-=()%°ºª'\"]+$")
#: o pedaço da ÁREA no fim do texto: "… A = 12,3 m²", "… ÁREA: 12,3m2", "… Ar = 12.3 m²".
#: "AF=" e "AP=" (área de forro, área de piso) também: medido em 2 pranchas do
#: acervo, 162 etiquetas "SECRETARIA AF= 13.93m²" — o nome não leva o "AF".
_RE_AMB_CAUDA_DA_AREA = _re.compile(
    r"\s*(?:\b(?:a|á|ar|af|ap|area|área)\b\.?)?\s*[=:]\s*\d[\d.,]*\s*(?:m²|m2|M²|M2)\s*$",
    _re.IGNORECASE)
#: nome que é TOTAL/RESUMO, não cômodo — sai em lista à parte (somado aos
#: cômodos, conta duas vezes). 🪤 "ÁREA DE TRABALHO", "ÁREA SERV.", "ÁREA
#: TÉCNICA" são cômodos: começar com "área" não basta. Lido sem acento, minúsculo.
#: 🪤 "comum" sozinho também não: medido no acervo, "HALL ÁREA COMUM ESCADA E
#: ELEVADOR" (×6) e "RESÍDUOS COMUM" (×3) são cômodos; total é o nome que COMEÇA
#: por "área comum" ou fala em "uso comum".
_RE_AMB_RESUMO = _re.compile(
    r"\btotal\b|^(?:area|areas)\s+comu(?:m|ns)\b|\buso\s+comum\b|"
    r"privativ|permeav|construid|construc|edifica|\bterreno\b|\blote\b|"
    r"ocupac|computav|"
    r"\b(?:area|areas)\s+(?:util|bruta|liquida|destinada|coberta|descoberta|real|do\s+pavimento)\b|"
    r"superficie|\bpavimento\b|\bterreo\b|\bmezanino\b|\bglobal\b|\breal\b|\bcorte\b|\baterro\b|"
    # o TÍTULO da planta com a área do andar: "Planta Baixa - 1º Pavto = 1.218,90 m²"
    r"^planta\s+baixa\b|\bpavtos?\b|"
    r"\bquadro\b|\btabela\b|\bresumo\b|"
    r"residenc|apartament|\bapto\b|\bunidade\b|\btorre\b|utilizad")
#: atributo da etiqueta, não nome: "PD 2.69M", "P.D. 3,00", "H 2,10", "Pé-direito 2,70".
#: 🪤 "VAGA 2,50x5,00m" é nome — não se barra todo texto com decimal.
_RE_AMB_ATRIBUTO = _re.compile(
    r"^(?:p\.?\s?d\.?|p\.?\s?a\.?|h|pe[- ]?direito|perimetro)\s*[.:]?\s*[+\-]?\d")


def _amb_limpo(s) -> str:
    return " ".join(str(s or "").replace("\\U+00B2", "²").replace("%%178", "²").split())


def nome_do_ambiente_no_rotulo(texto):
    """"BANHO ÁREA=16,35m2" → "BANHO"; "05 A=42,70 m²" → "05"; "A= 12,3 m²" → None."""
    s = _amb_limpo(texto)
    m = _RE_AMB_CAUDA_DA_AREA.search(s)
    if not m:
        return None
    nome = s[:m.start()]
    # duas áreas no mesmo texto ("ÁREA DE CORTE= 46,72m² ÁREA DE ATERRO= 2,50m²"):
    # o nome desta área é o que vem DEPOIS da outra
    outras = list(_RE_AMB_M2_NO_TEXTO.finditer(nome))
    if outras:
        nome = nome[outras[-1].end():]
    nome = nome.strip(" -–—:/")
    # 🩸 medido no acervo (2 pranchas de aprovação): "A:426,98m²x6 = 2.561,88m²" saía
    # como um ambiente chamado "x6", e "894,89x7 = 6.264,23 m²" como "894,89x7".
    # É CONTA (área × pavimentos), não nome: a etiqueta fica sem nome no texto.
    conta = _RE_AMB_CONTA.match(nome)
    if conta and (outras or conta.group(1)):
        return None
    return nome if _re.search(r"[0-9A-Za-zÀ-ÿ]", nome) else None


def nome_de_ambiente_e_resumo(nome) -> bool:
    """O nome é de TOTAL/RESUMO ("ÁREA TOTAL", "ÁREA PRIVATIVA", "PAVIMENTO
    TÉRREO"), não de cômodo? Também o CABEÇALHO DE QUADRO sozinho ("ÁREA",
    "QUANTIDADE"): medido no acervo, o valor "399,89 m²" embaixo da coluna
    "ÁREA" de um quadro saía como um cômodo chamado ÁREA. O cabeçalho continua
    candidato a nome (senão a área pegaria o texto seguinte, mais longe); só
    não é listado como ambiente."""
    s = _sem_acento(nome).lower()
    return bool(_RE_AMB_RESUMO.search(s)) or s.strip(" .:;-–—()[]") in _CABECALHO_DE_QUADRO


def _amb_cara_de_nome(texto) -> bool:
    s = _amb_limpo(texto)
    return (3 <= len(s) <= 40 and len(_RE_AMB_LETRA.findall(s)) >= 3 and "=" not in s
            and not _RE_AMB_ATRIBUTO.match(_sem_acento(s).lower())
            and not _RE_AMB_SO_NUMERO.match(s) and rotulo_area_de_comodo(s) is None
            and not _RE_AMB_M2_NO_TEXTO.search(s))


def _amb_e_sigla(texto) -> bool:
    """Sigla de 2 letras: "A.S", "WC", "W.C.", "TI". Só vale como nome colada à
    etiqueta — mesmo layer e mesma letra da área (ver `ambientes_com_area_escrita`).
    🪤 "P.A." e "PD" são ATRIBUTO da etiqueta (piso acabado, pé-direito), a
    linha de código que fica entre o nome e a área: nunca são o nome."""
    s = _amb_limpo(texto)
    return bool(_RE_AMB_SIGLA.match(s)) and "".join(_RE_AMB_LETRA.findall(s)).lower() not in _AMB_SIGLA_E_ATRIBUTO


def nome_e_area_no_mesmo_texto(texto):
    """A etiqueta inteira num texto só, SEM "=": "COPA 2,00 m²", "SUÍTE 01
    14,44m²" (o MTEXT com o nome numa linha e a área na outra) → ("COPA", 2.0).
    "Área 35,00 m²" → (None, 35.0): etiqueta de área sem nome no próprio texto.
    None quando não é isso.

    📏 11/10/2026 — medido no acervo: 5 arquivos de 5 jobs, ~60 etiquetas (uma
    casa inteira com as 33 etiquetas nesta forma). Sem isto elas não eram lidas
    e, pior, viravam NOME da etiqueta vizinha ("PROFESSORES 13,83M² = 2,50 m²").
    🪤 O nome começa por LETRA ("137 und ou 8,56 m²" é nota de quantidade), tem
    de 3 a 40 caracteres, não traz outra área dentro e não é de lote/terreno.
    """
    s = _amb_limpo(texto)
    if "=" in s or ":" in s:
        return None                     # esses são da `rotulo_area_de_comodo`
    m = _RE_AMB_NOME_E_AREA.match(s)
    if not m:
        return None
    nome = m.group(1).strip(" -–—/")
    if _RE_AREA_DE_LOTE.search(_sem_acento(s).lower()):
        return None
    if _sem_acento(nome).lower().strip(" .") in _AMB_PREFIXO_DA_AREA:
        # "Área 35,00 m²": a palavra é o prefixo da área, não o nome — a etiqueta
        # vale, e o nome está no texto de cima (medido: 36 assim em 2 pranchas)
        nome = None
    elif not (3 <= len(nome) <= 40 and len(_RE_AMB_LETRA.findall(nome)) >= 3) \
            or _RE_AMB_M2_NO_TEXTO.search(nome):
        return None
    n = m.group(2)
    if _re.match(r"^\d{1,3}(?:\.\d{3})+,", n):
        n = n.replace(".", "")
    try:
        v = float(n.replace(",", "."))
    except ValueError:
        return None
    return (nome, v) if v >= _AREA_MIN_M2 else None


def ambientes_com_area_escrita(textos) -> tuple:
    """Os pares NOME DO AMBIENTE ↔ ÁREA ESCRITA de um desenho → (pares, sem_nome).

    `textos`: itens com `.text`, `.position` (x, y), `.height`, `.layer` e
    `.rotation` (graus; sem ele vale 0). Só lê — não muta nada.
    pares    = [{"nome", "m2", "como": "mesmo"|"acima"|"girada", "resumo", "x", "y"}]
               (x, y = a posição da etiqueta de ÁREA);
    sem_nome = [{"m2", "texto", "x", "y"}] — a etiqueta de área sem nome por perto.

    A área é a de `rotulo_area_de_comodo` (traz o "m²" escrito; a de lote/terreno
    e a menor que 1 m² ficam de fora). O nome vem do mesmo texto ou do texto
    logo ACIMA, no eixo do próprio texto. Cada área propõe SÓ o nome mais perto
    dela; se esse nome já é de uma área mais perto, ela fica SEM nome.
    """
    import bisect
    import math

    hmed = 0.0

    def _cru(t):
        return float(t.position[0]), float(t.position[1])

    def _h(t):
        return float(getattr(t, "height", 0) or 0)

    def _ang(t):
        return float(getattr(t, "rotation", 0) or 0) % 360.0

    def _xy(t):
        # o INÍCIO do texto. `ancora_dx` leva do ponto gravado ao ponto de
        # referência (a caixa do MTEXT e o alinhamento do parágrafo); no texto
        # alinhado ao centro (1) ou à direita (2) esse ponto é o meio ou o FIM
        # dele: recua pela largura ESTIMADA, que não passa da caixa.
        x, y = _cru(t)
        al = int(getattr(t, "alinhamento", 0) or 0)
        d = float(getattr(t, "ancora_dx", 0.0) or 0.0)
        if al in (1, 2):
            larg = (max((len(ln) for ln in str(t.text).split("\n")), default=0)
                    * (_h(t) or hmed) * _AMB_LARGURA_DA_LETRA)
            caixa = float(getattr(t, "largura_da_caixa", 0.0) or 0.0)
            if caixa > 0:
                larg = min(larg, caixa)
            d -= (0.5 if al == 1 else 1.0) * larg
        if not d:
            return x, y
        th = math.radians(_ang(t))
        return x + d * math.cos(th), y + d * math.sin(th)

    def _mesmo_angulo(a, b):
        d = abs(_ang(a) - _ang(b)) % 360.0
        return min(d, 360.0 - d) <= _AMB_ANGULO_TOL

    def _letras(t):
        return len(_RE_AMB_LETRA.findall(str(t.text)))

    def _no_eixo_de(ref, x, y):
        # (ao longo do texto, acima da linha) do ponto, no eixo do texto `ref`
        rx, ry = _xy(ref)
        th = math.radians(_ang(ref))
        c, s = math.cos(th), math.sin(th)
        vx, vy = x - rx, y - ry
        return vx * c + vy * s, -vx * s + vy * c

    def _vizinhos(xs, x, alc):
        return range(bisect.bisect_left(xs, x - alc), bisect.bisect_right(xs, x + alc))

    txs = []
    for t in (textos or []):
        try:
            if _amb_limpo(getattr(t, "text", "")) and len(t.position) >= 2:
                _cru(t)
                _ang(t)
                txs.append(t)
        except Exception:
            continue
    hs = sorted(_h(t) for t in txs if _h(t) > 0)
    hmed = hs[len(hs) // 2] if hs else 0.0
    pares, pendentes = [], {}
    areas = []                          # todas as etiquetas de área: (x, y, altura)
    for t in txs:
        v = rotulo_area_de_comodo(t.text)
        if v is not None:
            nome = nome_do_ambiente_no_rotulo(t.text)
        else:
            na = nome_e_area_no_mesmo_texto(t.text)     # "COPA 2,00 m²", sem "="
            if na is None:
                continue
            nome, v = na
        x, y = _xy(t)                   # a régua mede pelo INÍCIO do texto…
        cx, cy = _cru(t)                # …e o par guarda a posição gravada
        areas.append((x, y, _h(t)))
        if nome:
            pares.append({"nome": nome[:_AMB_NOME_MAX], "m2": v, "como": "mesmo",
                          "resumo": nome_de_ambiente_e_resumo(nome), "x": cx, "y": cy})
        else:
            pendentes[len(pendentes)] = (t, v, x, y, cx, cy)
    nomes = sorted((t for t in txs if _amb_cara_de_nome(t.text) or _amb_e_sigla(t.text)),
                   key=lambda t: _xy(t)[0])
    xs = [_xy(t)[0] for t in nomes]
    # 🩸 medido em arquivo de cliente: "A.S" (área de serviço) logo acima de 10
    # etiquetas, que ficavam sem nome por a sigla ter 2 letras. A sigla só vale
    # COLADA à etiqueta: mesmo layer e mesma letra da área, na janela de perto.
    sigla = [not _amb_cara_de_nome(t.text) for t in nomes]
    cands = []
    for i, (a, _v, ax, _ay, _cx, _cy) in pendentes.items():
        h = _h(a) or hmed
        if h <= 0:
            continue
        alc = (_AMB_DX_BASE + _AMB_DX_POR_LETRA * 40 + _AMB_DY_MAX) * h * _AMB_LETRA_MAX
        for j in _vizinhos(xs, ax, alc):
            n = nomes[j]
            hn = _h(n)
            if hn and (hn < _AMB_ALTURA_MIN * h or hn > _AMB_LETRA_MAX * h):
                continue
            if not _mesmo_angulo(a, n):
                continue
            if sigla[j] and not (str(n.layer) == str(a.layer) and hn
                                 and abs(hn - h) <= _AMB_SIGLA_LETRA_TOL * h):
                continue
            # a régua é a MAIOR das duas letras (área miúda + nome 2,2× maior
            # ficava a 7 "alturas da área")
            hr = max(h, hn)
            lx, ly = _no_eixo_de(a, *_xy(n))
            lx, ly = lx / hr, ly / hr
            # ACIMA da área, até _AMB_DY_MAX; o nome pode COMEÇAR bem antes da
            # área (nome comprido), mas não muito depois dela
            antes = _AMB_DX_POR_LETRA * _letras(n)
            depois = _AMB_DX_POR_LETRA * len(_amb_limpo(a.text))
            if not (0 < ly <= _AMB_DY_MAX
                    and -(_AMB_DX_BASE + antes) <= lx <= _AMB_DX_BASE + depois):
                continue
            d = math.hypot(lx, ly)
            if not -(_AMB_DX_PERTO + antes) <= lx <= _AMB_DX_PERTO + depois:
                # o nome AO LADO: acima da linha, e só se esta é a etiqueta de
                # área mais perto dele (a sigla nunca vale ao lado)
                if ly < _AMB_AO_LADO_DY_MIN or sigla[j]:
                    continue
                nx, ny = _xy(n)
                if any((ox, oy) != (ax, _ay)
                       and math.hypot(ox - nx, oy - ny) / max(oh or h, hn or h) < d
                       for ox, oy, oh in areas):
                    continue
            cands.append((d, i, j))
    cands.sort()
    proposta = {}
    for d, i, j in cands:
        if i not in proposta:
            proposta[i] = (d, j)
    # o texto que é o nome mais perto de ALGUMA área é nome dela, não a 1ª linha
    # do nome do vizinho. 🩸 medido no acervo (3 arquivos): com a 1ª linha
    # aceitando letra maior, "COPA TERCEIROS" (nome da etiqueta ao lado) virava a
    # 1ª linha de "COPA", e a etiqueta ao lado ficava sem nome.
    nome_de_alguem = {j for _d, j in proposta.values()}
    usado = set()
    for i, (_d, j) in sorted(proposta.items(), key=lambda kv: kv[1][0]):
        if j in usado:
            continue                    # o nome já é de uma área mais perto
        usado.add(j)
        a, v, _ax, _ay, ax, ay = pendentes.pop(i)
        n = nomes[j]
        nome = _amb_limpo(n.text)
        # a 1ª linha de um nome em duas: mesmo layer, mesma letra, mesmo ângulo,
        # logo acima do nome
        hn = _h(n)
        if hn > 0:
            melhor = None
            for k in _vizinhos(xs, _xy(n)[0],
                               (_AMB_DX_PERTO + _AMB_DX_POR_LETRA * 40 + _AMB_LINHA2_MAX) * hn):
                u = nomes[k]
                if (k == j or k in usado or k in nome_de_alguem or sigla[k] or sigla[j]
                        or str(u.layer) != str(n.layer) or not _h(u)
                        or not (0.9 * hn <= _h(u) <= _AMB_LINHA1_LETRA_MAX * hn)):
                    continue
                if not _mesmo_angulo(n, u):
                    continue
                lx, ly = _no_eixo_de(n, *_xy(u))
                lx, ly = lx / hn, ly / hn
                if (0 < ly <= _AMB_LINHA2_MAX
                        and abs(lx) <= _AMB_DX_PERTO + _AMB_DX_POR_LETRA * max(_letras(u), _letras(n))):
                    if melhor is None or ly < melhor[0]:
                        melhor = (ly, k)
            if melhor:
                usado.add(melhor[1])
                nome = _amb_limpo(nomes[melhor[1]].text) + " " + nome
        girada = min(_ang(a) % 180.0, 180.0 - _ang(a) % 180.0) > _AMB_ANGULO_TOL
        pares.append({"nome": nome[:_AMB_NOME_MAX], "m2": v, "como": "girada" if girada else "acima",
                      "resumo": nome_de_ambiente_e_resumo(nome), "x": ax, "y": ay})
    sem_nome = [{"m2": v, "texto": _amb_limpo(a.text)[:40], "x": ax, "y": ay}
                for a, v, _sx, _sy, ax, ay in pendentes.values()]
    return pares, sem_nome


# ── A COLUNA DE ÁREAS é célula de QUADRO, não etiqueta de cômodo ──────────────
# 🩸 12/10/2026 — avaliação de uma escola com a seção ligada: "INTERNOS ÁREA =
# 619,00 m²" e "PEITORIS E SOLEIRAS = 225,00 m²" saíram como ambientes, e o
# forro foi orçado com os 619. São células da coluna ÁREA de um quadro de
# acabamentos (DESCRIÇÃO | ÁREA): o "nome" era o título do quadro em cima do
# cabeçalho da coluna e, na linha de baixo, o título do quadro vizinho.
# 📏 Medido pelo motor nos 88 arquivos do acervo com etiqueta de área (59 jobs,
# 5.082 etiquetas — o que a seção recebe, guardado, e esta régua rodada em cima):
# - a célula é SÓ a área ("619 m²"). A etiqueta que traz o nome no próprio
#   texto existe empilhada de verdade a 2,8 alturas — layout de loja, uma
#   etiqueta por expositor — e é par certo: fica FORA da régua;
# - as células ficam uma EMBAIXO da outra: cada uma a poucas alturas da de cima
#   (de 1,4 a 6,1 nas 34 pilhas do acervo, lidas uma a uma: todas quadro) e
#   quase na mesma x — até 0,95 altura de lado dentro do mesmo quadro (número
#   centrado ou alinhado à direita, gravado pelo início). Com a folga lateral
#   de 1 a 5 alturas o acervo dá o MESMO resultado; em 10 começa a mudar;
# - o teto do vão: até 12 alturas só entra quadro; em 13 entram as salas de um
#   prédio de escritórios, empilhadas de verdade. Fica em 6,5;
# - 🪤 a régua é o ELO de cada área com a de cima, não a coluna inteira nem o
#   passo mediano: agrupar pela x primeiro encadeia etiquetas vizinhas pela
#   planta toda (com folga de 10 alturas entravam 17 salas), e pela mediana
#   uma etiqueta a 28 alturas da última célula entrava na pilha (no caso
#   medido era outra célula; um cômodo ali sairia junto com o quadro);
# - 3 ou mais: com 2 entram salas de verdade (medido); com 4 perdem-se 54 células;
# - na linha da célula há outro texto — a descrição. Não na mesma linha exata:
#   num quadro medido a descrição fica MEIA linha abaixo das áreas, noutro tem
#   duas linhas e a âncora no topo. Vale a FAIXA da linha (± meio passo), até
#   80 alturas de lado (medido: a 60; com 40 perdem-se 24 células);
# - a lista escrita nome / área / nome / área (o nome em cima de cada área,
#   nada ao lado) é par CERTO e fica: tem texto na faixa em 25–33 % das linhas
#   (os quadros, em 100 %: qualquer corte entre os dois dá o mesmo).
# Alcance: 34 pilhas em 18 arquivos de 17 jobs; saem 196 etiquetas que iam
# pra linha "SEM nome por perto" (38 % das do acervo), 20 totais com o nome do
# cabeçalho ("Área = 37,04") e 8 ambientes falsos.
# 🪤 NÃO medidos (no acervo, mexer não muda nada; estão presos por teste, pelo
# papel que têm): "ao lado" começa a 1,5 altura — é o que separa a descrição do
# NOME, que fica em cima da área; e o texto da linha tem 3 letras ou mais — a
# marca de porta e o traço de célula vazia não são descrição.
# 🪤 A prova FÍSICA (área ÷ passo²: um cômodo de 20 m² a 0,6 m do vizinho teria
# 33 m de largura) foi medida e NÃO entrou: depende do fator de unidade, e dá
# "quadro" pras salas de verdade de um arquivo com o fator fora.
_AMB_QUADRO_MIN = 3               # áreas empilhadas
_AMB_QUADRO_VAO_MAX = 6.5         # cada uma a até N alturas da de cima…
_AMB_QUADRO_DX = 2.0              # …e a até N alturas de lado dela
_AMB_QUADRO_LADO_MIN = 1.5        # o texto da linha: de 1,5…
_AMB_QUADRO_LADO_MAX = 80.0       # …a 80 alturas de lado
_AMB_QUADRO_LINHAS_COM_TEXTO = 0.8
_AMB_QUADRO_LETRAS_MIN = 3        # o texto da linha é uma descrição, não uma marca


def celulas_de_quadro_de_area(pares, sem_nome, textos) -> set:
    """As etiquetas de área que são CÉLULA DE QUADRO → {(x, y)}, o ponto gravado
    de cada uma (o "x", "y" que `ambientes_com_area_escrita` devolve).

    `pares` e `sem_nome` = o que `ambientes_com_area_escrita(textos)` devolveu.
    Célula = área SEM o nome no próprio texto e sem giro, numa pilha de 3 ou
    mais — cada uma logo embaixo de outra (até 6,5 alturas abaixo, até 2 de
    lado) — com outro texto na faixa da linha em 80 % das linhas ou mais. Só lê.
    """
    import bisect

    letra, outros = {}, []
    for t in (textos or []):
        try:
            x, y = float(t.position[0]), float(t.position[1])
            ang = float(getattr(t, "rotation", 0) or 0) % 180.0
            s = _amb_limpo(getattr(t, "text", ""))
        except Exception:
            continue
        letra[(x, y)] = (float(getattr(t, "height", 0) or 0), min(ang, 180.0 - ang))
        if (len(s) >= _AMB_QUADRO_LETRAS_MIN and rotulo_area_de_comodo(s) is None
                and nome_e_area_no_mesmo_texto(s) is None):
            outros.append((y, x))
    hs = sorted(h for h, _g in letra.values() if h > 0)
    hmed = hs[len(hs) // 2] if hs else 0.0
    areas = []                          # (x, y, altura) das que a régua olha
    for p in list(pares or []) + list(sem_nome or []):
        if p.get("como") == "mesmo":
            continue
        x, y = float(p["x"]), float(p["y"])
        h, giro = letra.get((x, y), (0.0, 0.0))
        h = h or hmed
        if h > 0 and giro <= _AMB_ANGULO_TOL:
            areas.append((x, y, h))
    areas.sort(key=lambda k: (-k[1], k[0]))             # de cima pra baixo
    hmax = max((k[2] for k in areas), default=0.0)
    # o ELO: cada área procura a de CIMA mais perto dela. O vão e a folga em
    # alturas, com 2 casas — o teto vale no valor exato (uma linha pulada de
    # 2 × 2,50 dá 5,00 e a conta em ponto flutuante, 5,0000001); vão zero é a
    # mesma etiqueta gravada duas vezes no mesmo ponto, não outra linha.
    pilha_de, pilhas, vaos = [], {}, {}
    for n, (x, y, h) in enumerate(areas):
        melhor = None
        for m in range(n - 1, -1, -1):
            px, py, ph = areas[m]
            if round((py - y) / hmax, 2) > _AMB_QUADRO_VAO_MAX:
                break                   # de cima pra baixo: daqui pra trás, só mais longe
            regua = max(h, ph)
            vao, de_lado = round((py - y) / regua, 2), round(abs(px - x) / regua, 2)
            if 0 < vao <= _AMB_QUADRO_VAO_MAX and de_lado <= _AMB_QUADRO_DX:
                if melhor is None or (vao, de_lado) < melhor[:2]:
                    melhor = (vao, de_lado, m)
        if melhor is None:
            pilha_de.append(n)
            pilhas[n], vaos[n] = [(x, y, h)], []
        else:
            dona = pilha_de[melhor[2]]
            pilha_de.append(dona)
            pilhas[dona].append((x, y, h))
            vaos[dona].append(melhor[0])
    outros.sort()
    ys = [o[0] for o in outros]

    def _meio(v):
        v = sorted(v)
        return v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2.0

    celulas = set()
    for dona, pilha in pilhas.items():
        if len(pilha) < _AMB_QUADRO_MIN:
            continue
        h = _meio([k[2] for k in pilha])
        meia = 0.5 * _meio(vaos[dona]) * h
        com_texto = 0
        for x, y, _h in pilha:
            i, j = bisect.bisect_left(ys, y - meia), bisect.bisect_right(ys, y + meia)
            if any(_AMB_QUADRO_LADO_MIN * h < abs(ox - x) <= _AMB_QUADRO_LADO_MAX * h
                   for _oy, ox in outros[i:j]):
                com_texto += 1
        if com_texto >= _AMB_QUADRO_LINHAS_COM_TEXTO * len(pilha):
            celulas.update((x, y) for x, y, _h in pilha)
    return celulas


# ══════════════════════════════════════════════
#  📋 QUADRO COM QUANTIDADE — lido pela GRADE do próprio quadro
# ══════════════════════════════════════════════
# 📏 11/10/2026 — estudo do acervo (342 DXF). O projetista escreve a quantidade
# num quadro do desenho (esquadrias, luminárias, lista de material, blocos de
# enchimento). O motor entregava cada célula como um texto solto, a IA não
# remontava as linhas e a quantidade do quadro não chegava à planilha: em 4 de 5
# jobs conferidos no banco o quadro de esquadrias sumiu ("porta … 0", e a
# contagem de bloco no lugar).
#
# 🪤 POR QUE PELA GRADE. A 1ª versão remontava o quadro só pelos textos (coluna
# = o cabeçalho de x mais próximo; linha = cada número embaixo do cabeçalho) e
# tinha três defeitos MEDIDOS:
#   • o cabeçalho centrado em cima de célula alinhada à esquerda: a descrição
#     saía com o nome da coluna vizinha ("SIMB.");
#   • a cadeia de linhas só aceitava número e parava CALADA na 1ª quantidade
#     "V" / "*ver projeto*" — um quadro de 23 linhas saía com 11, dado por lido;
#   • três quadros lado a lado emprestavam cabeçalho e célula uns aos outros.
# As linhas do próprio quadro (LINE e lados retos de polilinha) respondem os
# três: a horizontal embaixo do cabeçalho dá a largura do quadro, as verticais
# que descem dela dão as colunas, e o texto entra na coluna em que o ponto dele
# cai. O texto só refina DENTRO de uma célula da grade (quadro só com moldura,
# sub-coluna sem separador) e só quando não há dúvida.
# 🪤 A grade sozinha também não fecha (medido): quadro só com moldura, régua que
# acaba antes da borda, vertical que não sobe ao cabeçalho, quadro em grupos
# com vão entre eles. Por isso as duas juntas.
#
# Medido no acervo (73 arquivos com cabeçalho de quantidade, 142 cabeçalhos):
# 42 candidatos, 39 lidos em 23 arquivos de 17 jobs, 627 linhas com quantidade;
# os 3 não lidos estão certos (rótulo de carimbo, legenda "XX UNID.", gabarito
# todo em "00"); o quadro de AÇO fica de fora calado (tem leitor próprio).
# 🪤 Limites que ficam: o motor só lê texto de 1º nível do modelo — quadro
# DENTRO de bloco, no papel ou no objeto de tabela do CAD (ACAD_TABLE: 20
# arquivos de 13 jobs) não chega aqui; quadro girado não é lido.
_QQ_REGUA_MAX = 6.0           # a régua de baixo do cabeçalho, em alturas de letra
_QQ_CAB_TOPO_MAX = 12.0       # a horizontal de largura inteira acima do cabeçalho
_QQ_CAB_2A_LINHA = 1.6        # sem ela, o cabeçalho vai até aqui acima
_QQ_LADO_MAX = 150.0          # até onde o quadro vai pros lados
_QQ_FIM_MAX = 400.0           # ...e pra baixo
_QQ_PRIMEIRA_LINHA = 10.0     # a 1ª linha fica até aqui abaixo da régua
_QQ_SALTO = 2.5               # o passo que passa disso × a mediana é o fim do quadro
_QQ_GAP_COL = 3.0             # vão entre colunas de texto, em alturas
#: com a grade, o quadro de UMA linha é quadro (blocos de enchimento: um tipo
#: só, centenas de peças) e "DESCRIÇÃO | QUANTIDADE" também (cobertura em m² e
#: ml, luminárias)
_QQ_LINHAS_MIN = 1
_QQ_COLUNAS_MIN = 2
_QQ_NUMERO_MIN = 0.5          # ≥ metade das quantidades é número
_QQ_GIRO_MAX = 1.0            # graus
_QQ_CABECALHOS_MAX = 400      # cabeçalhos de quantidade olhados por arquivo
#: o cabeçalho é o texto que é SÓ a palavra ("QUANT.", "Qtde", "QTD (un)");
#: "QUANTITATIVO", "QTD DE FOLHAS" não são
_RE_QQ_CABECALHO = _re.compile(
    r"^(?:quant(?:idade)?s?|qtde?s?|qde|qtd|quant)\.?(?:\s*[(/]?\s*(?:un|und|unid|m|ml|m2|pc|pç)\.?\s*\)?)?$")
_RE_QQ_NUMERO = _re.compile(
    r"^\s*(?:\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d{1,6}(?:[.,]\d{1,3})?)\s*"
    r"(?:un|und|unid\.?|unidades?|pc|pç|pcs|pe[cç]as?|m|mt|mts|ml|metros?|m2|m²|m3|m³|kg|cj|conj|vb|gl|l)?"
    r"\.?\s*$", _re.IGNORECASE)
_RE_QQ_ZERO = _re.compile(r"^\s*0+(?:[.,]0+)?(?!\d)")
#: o quadro de AÇO tem coluna de BITOLA (a mesma régua do leitor de aço,
#: `structural_extractor._BITOLA_HDR_RE`) e de COMPRIMENTO, ou a coluna "AÇO" /
#: "POS". 🪤 "C.Unt." e "C.Tot." abreviados passavam pela régua de comprimento
#: do leitor de aço — 2 quadros de aço saíam como quadro de quantidade.
_RE_QQ_COMP = _re.compile(r"\bcomp|c\.?\s*tot|c\.?\s*uni?t|comprimento", _re.IGNORECASE)
_RE_QQ_COL_ACO = _re.compile(r"^(?:a[cç]o|pos\.?|posi[cç][aã]o)$", _re.IGNORECASE)


def _qq_chave(s) -> str:
    return " ".join(_sem_acento(s).lower().split())


def _qq_mediana(v):
    v = sorted(v)
    return v[len(v) // 2] if v else 0.0


def _qq_corridas(itens, tol_c, tol_gap) -> list:
    """[(coord, ini, fim)] emendando os trechos colineares (mesma coord ± tol_c,
    vão ≤ tol_gap): a régua quebrada célula a célula vira uma régua só."""
    out = []
    itens = sorted(itens)
    i = 0
    while i < len(itens):
        j = i
        grupo = []
        while j < len(itens) and itens[j][0] - itens[i][0] <= tol_c:
            grupo.append((itens[j][1], itens[j][2], itens[j][0]))
            j += 1
        grupo.sort()
        ini, fim, c = grupo[0]
        cs = [c]
        for a, b, c2 in grupo[1:]:
            if a <= fim + tol_gap:
                fim = max(fim, b)
                cs.append(c2)
            else:
                out.append((sum(cs) / len(cs), ini, fim))
                ini, fim, cs = a, b, [c2]
        out.append((sum(cs) / len(cs), ini, fim))
        i = j
    return out


def _qq_grupos_por_x(xs, gap) -> list:
    """Os x ordenados em grupos encadeados (vão ≤ gap)."""
    gs = []
    for x in sorted(xs):
        if gs and x - gs[-1][-1] <= gap:
            gs[-1].append(x)
        else:
            gs.append([x])
    return gs


def _qq_em_ordem(itens, h) -> list:
    """Os textos [(x, y, texto)] na ordem de leitura: uma lista por LINHA de
    texto, de cima pra baixo (mesma linha = y a menos de meia altura do
    anterior), cada uma da esquerda pra direita."""
    linhas = []
    for x, y, r in sorted(itens, key=lambda z: -z[1]):
        if linhas and linhas[-1][-1][1] - y <= 0.5 * h:
            linhas[-1].append((x, y, r))
        else:
            linhas.append([(x, y, r)])
    return [[r for _x, _y, r in sorted(ln)] for ln in linhas]


def _qq_celula(itens, h) -> str:
    """O texto de uma célula: os pedaços da mesma linha com espaço ("3" + "MT"),
    as linhas com " / "."""
    return " / ".join(" ".join(ln) for ln in _qq_em_ordem(itens, h))


def quadros_com_quantidade(textos, hs, vs) -> list:
    """Os QUADROS COM QUANTIDADE de um desenho, lidos pela grade de cada um.

    `textos`: itens com `.text`, `.position` (x, y), `.height`, `.layer` e, se
    houver, `.rotation` e `.ancora_dx`. `hs` = [(y, xa, xb)] e `vs` =
    [(x, ya, yb)]: os trechos retos horizontais e verticais do modelo. Só lê.

    Devolve um item por candidato: {"motivo": "" (lido) | por que não,
    "colunas": [nome], "iq": índice da coluna da quantidade, "linhas":
    [{"q": quantidade escrita | None, "cel": [célula por coluna]}], "faltam":
    [coluna com título e sem texto em linha nenhuma], "x", "y", …}. A linha de
    "q" None é a SEM quantidade (subtítulo, continuação): `cel` traz os textos
    dela, linha a linha.

    Pra cada texto que é cabeçalho de quantidade:
     1. RÉGUA: a horizontal mais alta que passa por baixo dele. O vão dela é a
        largura do quadro — o vizinho, que tem a régua dele, fica de fora. Sem
        régua não é quadro.
     2. INTERVALOS: as verticais que cruzam a régua pra baixo + as duas pontas.
     3. CABEÇALHO: os textos entre a régua e a 1ª horizontal de largura inteira
        acima. O que ocupa mais de um intervalo é título de grupo (prefixo); o
        que ocupa todos, sozinho na linha dele, é o título do quadro (fora).
        Dentro de um intervalo os textos se juntam em FOLHAS pelo x
        ("Dimensões" em cima de "(cm)" é uma folha).
     4. VIZINHO COLADO na mesma régua: o quadro acaba onde o NOME de uma coluna
        se repete; sem repetição é o mesmo quadro com duas quantidades (fica a
        da esquerda).
     5. LINHAS: todo texto da coluna da quantidade, número ou não, enquanto as
        verticais da coluna o ladeiam, o passo não salta e não aparece outro
        cabeçalho de quantidade. A faixa da linha é entre as horizontais que
        cruzam a coluna, quando há uma entre cada par de linhas; senão, meio
        passo pra cada lado (o que sobra entre duas faixas é linha SEM
        quantidade).
     6. COLUNAS: intervalo com uma folha é uma coluna. Com várias, abre em
        sub-colunas só se as células formam o mesmo número de colunas, todas
        cheias; NA DÚVIDA o intervalo sai inteiro (nomes e células na ordem do
        desenho, com " / "). Dúvida no intervalo da quantidade = quadro não lido
        — quadro lido com coluna trocada é pior que quadro não lido.
    """
    try:
        from structural_extractor import _BITOLA_HDR_RE as _re_bitola
    except Exception:                               # nunca derruba a leitura
        _re_bitola = _re.compile(r"bitola|\bbit\b|di[âa]m\.?|\bø\b|\bfi\b|gauge", _re.IGNORECASE)
    txs = []
    for t in textos or []:
        try:
            s = " ".join(str(t.text).split())
            # o texto girado não é de quadro (o quadro é lido deitado; 359,98° é −0,02°)
            giro = (float(getattr(t, "rotation", 0) or 0) + 180.0) % 360.0 - 180.0
            # 🔑 DOIS x. O do PONTO DE ALINHAMENTO diz em que intervalo da grade o
            # texto está: no MTEXT de parágrafo centrado numa caixa larga, o ponto
            # de inserção fica na célula VIZINHA (medido: 2 de 3.059 células iam
            # pra coluna errada). O de INSERÇÃO agrupa as células em colunas
            # DENTRO de um intervalo: a caixa começa no mesmo x mesmo quando uma
            # célula é centrada e a outra não (pelo alinhamento, uma coluna de um
            # quadro do acervo partia em duas).
            if s and abs(giro) <= _QQ_GIRO_MAX:
                xi = float(t.position[0])
                txs.append((xi + float(getattr(t, "ancora_dx", 0) or 0), float(t.position[1]),
                            float(getattr(t, "height", 0) or 0), _qq_chave(s), s, xi))
        except Exception:
            continue
    # texto SOBREPOSTO (o mesmo texto no mesmo ponto, comum em CAD): conta uma vez
    txs = list({(round(xi, 3), round(y, 3), r): (x, y, hh, s, r, xi) for x, y, hh, s, r, xi in txs}.values())
    hmed = _qq_mediana([t[2] for t in txs if t[2] > 0]) or 1.0
    cabecalhos = sorted((t for t in txs if _RE_QQ_CABECALHO.match(t[3])), key=lambda t: (-t[1], t[0]))
    quadros, vistos = [], set()
    for xq, yq, hq, _sq, _rq, _xqi in cabecalhos[:_QQ_CABECALHOS_MAX]:
        h = hq or hmed
        e = 0.3 * h
        bx0, bx1 = xq - _QQ_LADO_MAX * h, xq + _QQ_LADO_MAX * h
        by0, by1 = yq - _QQ_FIM_MAX * h, yq + (_QQ_CAB_TOPO_MAX + 2) * h
        H = _qq_corridas([(y, a, b) for y, a, b in hs if by0 <= y <= by1 and b >= bx0 and a <= bx1],
                         0.05 * h, 0.6 * h)
        V = _qq_corridas([(x, a, b) for x, a, b in vs if bx0 <= x <= bx1 and b >= by0 and a <= by1],
                         0.05 * h, 0.6 * h)
        perto = [t for t in txs if bx0 <= t[0] <= bx1 and by0 <= t[1] <= by1]
        # 1. a régua de baixo do cabeçalho
        embaixo = [r for r in H if r[1] - e <= xq <= r[2] + e and yq - _QQ_REGUA_MAX * h <= r[0] <= yq + 0.1 * h]
        if not embaixo:
            continue
        yb, X0, X1 = max(embaixo)
        # 2. os intervalos: as verticais que cruzam a régua pra baixo + as pontas
        # da régua (🪤 a régua acaba antes da moldura num quadro do acervo, e a
        # quantidade era a última coluna: ficava "fora das verticais")
        bordas = []
        for x in sorted(v[0] for v in V if X0 - e <= v[0] <= X1 + e and v[1] <= yb - e and v[2] >= yb - e):
            if not bordas or x - bordas[-1] > 0.5 * h:
                bordas.append(x)
        real = [True] * len(bordas)
        if not bordas or bordas[0] - X0 > 0.5 * h:
            bordas.insert(0, X0)
            real.insert(0, False)
        if X1 - bordas[-1] > 0.5 * h:
            bordas.append(X1)
            real.append(False)
        nint = len(bordas) - 1

        def intervalo(x):
            return next((i for i in range(nint) if bordas[i] - 1e-9 <= x < bordas[i + 1]), None)

        def cobre(xb, y):
            return any(abs(v[0] - xb) <= 0.5 * h and v[1] - e <= y <= v[2] + e for v in V)

        iq = intervalo(xq)
        if iq is None:
            continue
        # 3. o cabeçalho
        larg = bordas[-1] - bordas[0]
        inteiras = [r[0] for r in H if yq + 0.1 * h < r[0] <= yq + _QQ_CAB_TOPO_MAX * h
                    and min(r[2], bordas[-1]) - max(r[1], bordas[0]) >= 0.9 * larg]
        yt = min(inteiras) if inteiras else yq + _QQ_CAB_2A_LINHA * h
        do_cab = [(x, y, r, xi) for x, y, _h, _s, r, xi in perto
                  if yb < y <= yt + 0.1 * h and bordas[0] - e <= x <= bordas[-1] + e]
        folha_txt = [[] for _ in range(nint)]
        prefixo = [[] for _ in range(nint)]
        for x, y, r, xi in do_cab:
            esq = max([v[0] for v in V if v[0] <= x + 1e-9 and v[1] - e <= y <= v[2] + e and v[0] >= bordas[0] - e]
                      + [bordas[0]])
            dir_ = min([v[0] for v in V if v[0] > x + 1e-9 and v[1] - e <= y <= v[2] + e and v[0] <= bordas[-1] + e]
                       + [bordas[-1]])
            dentro = [i for i in range(nint) if bordas[i] >= esq - 0.5 * h and bordas[i + 1] <= dir_ + 0.5 * h]
            if len(dentro) == 1:
                folha_txt[dentro[0]].append((xi, y, r))
            elif 1 < len(dentro) < nint:
                for i in dentro:
                    prefixo[i].append((xi, y, r))
            elif not dentro or abs(y - yq) <= 0.6 * h \
                    or sum(1 for _x, y2, _r, _xi in do_cab if abs(y2 - y) <= 0.6 * h) >= 2:
                # entre verticais que não são borda; ou o cabeçalho sem vertical
                # nenhuma (num quadro do acervo elas param na régua): o texto da
                # linha do cabeçalho, ou de uma linha com mais textos, vale pelo
                # intervalo em que começa. O texto SOZINHO na linha dele,
                # ocupando o quadro todo, é o título e fica de fora.
                i = intervalo(min(max(x, bordas[0]), bordas[-1] - 1e-9))
                folha_txt[i].append((xi, y, r))
        folhas = []                                # por intervalo: [(x mínimo, nome)]
        for i in range(nint):
            fs = []
            for it in sorted(folha_txt[i]):
                if fs and it[0] - fs[-1][-1][0] <= _QQ_GAP_COL * h:
                    fs[-1].append(it)
                else:
                    fs.append([it])
            folhas.append([(min(x for x, _y, _r in f), " ".join(r for ln in _qq_em_ordem(f, h) for r in ln))
                           for f in fs])
        e_qtd = [[bool(_RE_QQ_CABECALHO.match(_qq_chave(nm))) for _x, nm in fs] for fs in folhas]
        nomes_cab = [nm for fs in folhas for _x, nm in fs]
        if any(_re_bitola.search(nm) for nm in nomes_cab) and any(
                _RE_QQ_COMP.search(nm) or _RE_QQ_COL_ACO.match(nm.strip()) for nm in nomes_cab):
            continue                                # quadro de AÇO: o leitor de aço cuida
        if sum(e_qtd[iq]) != 1:
            continue                                # o cabeçalho da quantidade não ficou sozinho numa folha

        def nome(i, nm):
            pre = " ".join(r for ln in _qq_em_ordem(prefixo[i], h) for r in ln)
            return (pre + " · " + nm) if (pre and nm) else (pre or nm)

        # 4. o vizinho colado na mesma régua
        lo, hi = 0, nint

        def corte(a, b):
            vistos_ = {_qq_chave(nm) for i in range(lo, a + 1) for _x, nm in folhas[i] if nm}
            for i in range(a + 1, b + 1):
                # o nome da coluna de quantidade não conta: "COD | QTD | QTD" é
                # um quadro só, com duas quantidades
                nomes_i = [_qq_chave(nm) for _x, nm in folhas[i]
                           if nm and not _RE_QQ_CABECALHO.match(_qq_chave(nm))]
                if any(nm in vistos_ for nm in nomes_i):
                    return i
                vistos_.update(nomes_i)
            return None
        segunda = False
        for j in range(nint):
            if j == iq or not any(e_qtd[j]):
                continue
            c = corte(min(iq, j), max(iq, j))
            if c is None:
                segunda = segunda or j < iq
            elif j > iq:
                hi = min(hi, c)
            else:
                lo = max(lo, c)
        if segunda:
            continue                                # 2ª quantidade do mesmo quadro: fica a da esquerda
        chave = (round(bordas[lo], 3), round(bordas[hi], 3), round(yb, 3))
        if chave in vistos:
            continue
        vistos.add(chave)
        xa_t, xb_t = bordas[lo], bordas[hi]
        q = {"x": xq, "y": yq, "motivo": "", "linhas": [], "faltam": [], "iq": None,
             "colunas": [nome(i, nm) for i in range(lo, hi) for _x, nm in (folhas[i] or [(0, "")])],
             "intervalos": hi - lo, "ponta_sem_vertical": int(not real[lo]) + int(not real[hi]),
             "por_regua": False, "juntos": 0}
        quadros.append(q)
        # a coluna da quantidade: o intervalo dela, ou — com mais folhas no
        # intervalo — até o meio do caminho pras folhas vizinhas
        xs_f = [x for x, _nm in folhas[iq]]
        kq = next(k for k, v in enumerate(e_qtd[iq]) if v)
        so_ela = len(xs_f) == 1
        if so_ela:
            qa, qb = bordas[iq], bordas[iq + 1]
        else:
            xf = xs_f[kq]
            esq_ = [xf - x for x in xs_f if x < xf - 1e-9]
            dir__ = [x - xf for x in xs_f if x > xf + 1e-9]
            qa = max(bordas[iq], xf - (max(2.0 * h, 0.5 * min(esq_)) if esq_ else (xf - bordas[iq])))
            qb = min(bordas[iq + 1], xf + (max(2.0 * h, 0.5 * min(dir__)) if dir__ else (bordas[iq + 1] - xf)))
        # 5. as linhas: TODO texto da coluna da quantidade (🪤 só o número parava
        # calado na 1ª quantidade "V" e o quadro saía pela metade)
        cand = sorted(((y, s) for x, y, _h, s, _r, xi in perto
                       if qa - 1e-9 <= (x if so_ela else xi) < qb and y < yb - 0.2 * h and intervalo(x) == iq),
                      key=lambda z: -z[0])
        ys, passos = [], []
        for y, s in cand:
            if _RE_QQ_CABECALHO.match(s):
                break                               # outro cabeçalho de quantidade: é o quadro de baixo
            if (real[iq] and not cobre(bordas[iq], y)) or (real[iq + 1] and not cobre(bordas[iq + 1], y)):
                break                               # as verticais da coluna acabaram
            if not ys:
                if yb - y > _QQ_PRIMEIRA_LINHA * h:
                    break
            else:
                p = ys[-1] - y
                if p < 0.4 * h:                     # outro texto na mesma linha (número + unidade)
                    continue
                if p > (_QQ_SALTO * _qq_mediana(passos) if len(passos) >= 2 else _QQ_PRIMEIRA_LINHA * h):
                    break
                passos.append(p)
            ys.append(y)
        if len(ys) < _QQ_LINHAS_MIN:
            q["motivo"] = "sem linha com quantidade"
            continue
        passo = _qq_mediana(passos) or 3 * h
        regras = sorted({round(r[0], 6) for r in H if r[1] <= qa + e and r[2] >= qb - e
                         and ys[-1] - 2 * passo <= r[0] < yb - e}, reverse=True)
        por_regua = all(any(ys[k + 1] < r < ys[k] for r in regras) for k in range(len(ys) - 1))
        faixas, sem_q = [], []                     # (topo, base) por linha; faixas sem quantidade
        if por_regua:
            cortes = [yb] + regras
            for y in ys:
                topo = min(c for c in cortes if c > y)
                abaixo = [c for c in cortes if c < y]
                faixas.append((topo, max(abaixo) if abaixo else y - passo / 2))
            usadas = set(faixas)
            sem_q = [(a, b) for a, b in zip(cortes, cortes[1:])
                     if (a, b) not in usadas and b >= faixas[-1][1] - 1e-9]
        else:
            for k, y in enumerate(ys):
                topo = y + min(passo, (ys[k - 1] - y) if k else 2 * (yb - y)) / 2
                base = y - min(passo, (y - ys[k + 1]) if k + 1 < len(ys) else passo) / 2
                faixas.append((topo, base))
            antes = yb
            for topo, base in faixas:
                if antes - topo > 1e-9:
                    sem_q.append((antes, topo))
                antes = base
        q["por_regua"] = por_regua
        # 6. as colunas
        cels = [[] for _ in ys]                    # por linha: (intervalo, x de inserção, y, texto)
        for x, y, _h, _s, r, xi in perto:
            if not (xa_t - e <= x <= xb_t + e):
                continue
            k = next((k for k, (topo, base) in enumerate(faixas) if base <= y < topo), None)
            if k is not None:
                cels[k].append((intervalo(min(max(x, xa_t), xb_t - 1e-9)), xi, y, r))
        col_de = {}    # intervalo → ("uma", nome, tem folha) | ("sub", [(x de, x até, nome)]) | ("junto", nome)
        for i in range(lo, hi):
            fs = folhas[i]
            if len(fs) <= 1:
                col_de[i] = ("uma", nome(i, fs[0][1] if fs else ""), bool(fs))
                continue
            apoio = {}
            for k, linha in enumerate(cels):
                for ii, x, _y, _r in linha:
                    if ii == i:
                        apoio.setdefault(x, set()).add(k)
            gs = _qq_grupos_por_x(apoio, _QQ_GAP_COL * h)
            densos = [g for g in gs if len(set().union(*(apoio[x] for x in g))) >= 0.5 * len(ys)]
            if len(densos) == len(fs) and len(densos) == len(gs):
                col_de[i] = ("sub", [(g[0], g[-1], nome(i, fs[n][1])) for n, g in enumerate(densos)])
            else:
                col_de[i] = ("junto", nome(i, " / ".join(nm for _x, nm in fs)))
                q["juntos"] += 1
        if col_de[iq][0] == "junto":
            q["motivo"] = "a coluna da quantidade não se separa das vizinhas"
            continue
        colunas, com_folha, onde = [], [], {}      # nome das colunas; (intervalo, sub) → índice
        for i in range(lo, hi):
            if col_de[i][0] == "sub":
                for n, (_a, _b, nm) in enumerate(col_de[i][1]):
                    onde[(i, n)] = len(colunas)
                    colunas.append(nm)
                    com_folha.append(True)
            else:
                onde[(i, 0)] = len(colunas)
                colunas.append(col_de[i][1])
                com_folha.append(col_de[i][0] == "uma" and col_de[i][2])
        idx_q = onde[(iq, kq if col_de[iq][0] == "sub" else 0)]
        usados = [0] * len(colunas)
        saida = []                                 # (y do meio, linha)
        for k in range(len(ys)):
            cel = [[] for _ in colunas]
            for i, x, y, r in cels[k]:
                n = 0
                if col_de[i][0] == "sub":
                    n = next(n for n, (a, b, _nm) in enumerate(col_de[i][1]) if a - 1e-9 <= x <= b + 1e-9)
                cel[onde[(i, n)]].append((x, y, r))
            cel = [_qq_celula(c, h) for c in cel]
            for n, c in enumerate(cel):
                if c and n != idx_q:
                    usados[n] += 1
            saida.append(((faixas[k][0] + faixas[k][1]) / 2, {"q": cel[idx_q], "cel": cel}))
        for a, b in sem_q:
            its = [(x, y, r) for x, y, _h, _s, r, _xi in perto if b <= y < a and xa_t - e <= x <= xb_t + e]
            if its:
                saida.append(((a + b) / 2, {"q": None, "cel": [" | ".join(ln) for ln in _qq_em_ordem(its, h)]}))
        # a coluna sem título e sem célula em linha nenhuma (o vão entre duas
        # caixas, a do símbolo sem cabeçalho) não é coluna de nada: sai
        fica = [n for n in range(len(colunas)) if n == idx_q or colunas[n] or usados[n]]
        if len(fica) < len(colunas):
            for _y, l in saida:
                if l["q"] is not None:
                    l["cel"] = [l["cel"][n] for n in fica]
            colunas, com_folha, usados = ([v[n] for n in fica] for v in (colunas, com_folha, usados))
            idx_q = fica.index(idx_q)
        q["colunas"], q["iq"] = colunas, idx_q
        q["linhas"] = [l for _y, l in sorted(saida, key=lambda z: -z[0])]
        q["faltam"] = [colunas[n] for n in range(len(colunas)) if n != idx_q and com_folha[n] and not usados[n]]
        qs_ = [l["q"] for l in q["linhas"] if l["q"] is not None]
        if all(_RE_QQ_ZERO.match(v) for v in qs_):
            q["motivo"] = "a coluna da quantidade está toda em zero"
        elif sum(1 for v in qs_ if _RE_QQ_NUMERO.match(v)) < _QQ_NUMERO_MIN * len(qs_):
            q["motivo"] = "a coluna da quantidade quase não tem número"
        elif sum(1 for c in colunas if c) < _QQ_COLUNAS_MIN:
            q["motivo"] = "menos de %d colunas com título" % _QQ_COLUNAS_MIN
    return quadros


# ══════════════════════════════════════════════════════════════════════════
#  🧬 MERGE DE LEITURAS — a melhor prancha de cada
# ══════════════════════════════════════════════════════════════════════════
#
# Pedro, 24/08/2026: *"não podemos fazer um merge entre as planilhas e unificar
# isso pelo motor tb? tipo um terceiro projeto"*.
#
# 🔑 POR QUE ISSO É PRECISO. A releitura de um projeto NÃO é superconjunto da
# leitura antiga. Caso cliente-19 (e1c48ed7 × ev597afa), medido no banco:
#   • nas 3 pranchas NOVAS (que morriam no KeyError): ganho puro, 0 → 151 itens
#   • nas 4 pranchas que JÁ iam: PERDA pura, 147 → 112 itens, 92 → 72 medidos
#   • as 38 portas dele (23 P80E + 9 P80 + 4 P60T + 1 P70 + 1 PD120, 34 MEDIDAS)
#     viraram uma linha só: "Portas internas", quantidade 0, estimado
# Escolher a melhor prancha de cada lado dá 307 itens e 179 medidos, contra 92
# do original e 151 da releitura.
#
# 🚨 A INVARIANTE QUE IMPEDE DUPLICAR: cada prancha entra INTEIRA, de UM lado só.
# Nunca se mistura leitura dentro da mesma prancha. Sem isso, o mesmo item
# apareceria duas vezes com nomes diferentes (a IA batiza diferente a cada
# leitura — ver project_nao_determinismo_e_da_ia_20260810).

_MERGE_STOP = frozenset("""
CAD LED PVC MDF LTS BTU ABNT NBR CPU USB PCD MED CAIXA PORTA PISO PAREDE FORRO
TOMADA SALA AREA ÁREA TOTAL BANCO VIDRO METAL LOGO TAG NOVO NOVA TIPO UNID
ALTURA LARGURA REF OBS GERAL EXISTENTE MANTER DEMOLIR
""".split())

_RX_MERGE_TOKEN = _re.compile(r"(?<![A-Za-zÀ-ú])([A-Z][A-Z0-9]{2,7})(?![a-z])")


def merge_tokens(descricao: str) -> set:
    """Códigos de identidade dentro da descrição: 'IVP', 'CFTV', 'P80E', 'DCAH'.

    São eles que denunciam o MESMO objeto contado em duas pranchas — a prancha
    de elétrica e a de segurança mostram o mesmo sensor.

    🪤 Palavra portuguesa em caixa alta ('CAIXA', 'PORTA') não é identidade e
    gera alarme falso; a stoplist existe pra isso e pode crescer.
    """
    achados = set()
    for t in _RX_MERGE_TOKEN.findall(str(descricao or "")):
        t = t.upper()
        if t not in _MERGE_STOP:
            achados.add(t)
    return achados


def merge_sobreposicoes(itens) -> list:
    """Mesmo código aparecendo em pranchas DIFERENTES — candidatos a dobra.

    🚨 Isto APENAS APONTA. Não soma, não apaga, não escolhe. Regra dura nº3
    (ratio só alerta) e a lição de 17/08: uma passada que "removia duplicata"
    achou que Ø8 e Ø16 eram a mesma coisa e derrubou 18.168 kg para 508 kg.

    Devolve, por (código, unidade): quanto daria SE alguém somasse, quanto é a
    maior linha sozinha, e em que pranchas está — pra decisão humana.
    """
    porto = {}
    for it in itens or []:
        d = (it or {}).get("description") or ""
        pr = str((it or {}).get("ref_sheet") or "").strip()
        un = str((it or {}).get("unit") or "").strip()
        try:
            q = float((it or {}).get("quantity") or 0)
        except Exception:
            q = 0.0
        if not pr or q <= 0:
            continue
        for t in merge_tokens(d):
            e = porto.setdefault((t, un), {"codigo": t, "unidade": un,
                                           "linhas": [], "pranchas": set()})
            e["linhas"].append({"prancha": pr, "descricao": d[:90], "quantidade": q})
            e["pranchas"].add(pr)

    saida = []
    for e in porto.values():
        if len(e["pranchas"]) < 2:
            continue          # numa prancha só não é dobra entre pranchas
        # 🚨 24/08, olhando a tela pela 1ª vez: o CFTV saía como
        #   "13 em AQ-E · 9 em EL-E · 3 em EL-E · 2 em EL-E · 1 em EL-E · ..."
        # Seis entradas da MESMA prancha — que são 6 tipos de câmera diferentes
        # (CFTV3, CFTV8, CFTV16, CFTV4, CFTV12, DOME), não duplicata entre si.
        # A pergunta é sempre ENTRE pranchas: "a prancha X e a Y estão mostrando
        # o mesmo equipamento?". Somar por prancha primeiro é o que torna o
        # número comparável — e o "somando daria" para de exagerar o alarme.
        por_prancha = {}
        for l in e["linhas"]:
            d = por_prancha.setdefault(l["prancha"], {"prancha": l["prancha"],
                                                      "quantidade": 0.0, "linhas": 0})
            d["quantidade"] += l["quantidade"]
            d["linhas"] += 1
        blocos = sorted(por_prancha.values(), key=lambda d: -d["quantidade"])
        for b in blocos:
            b["quantidade"] = round(b["quantidade"], 2)
        soma = sum(b["quantidade"] for b in blocos)
        saida.append({
            "codigo": e["codigo"],
            "unidade": e["unidade"],
            "pranchas": sorted(e["pranchas"]),
            # `linhas` agora é UMA entrada por prancha — a granularidade da
            # pergunta. O detalhe item a item continua na planilha.
            "linhas": blocos,
            "soma_se_somar": round(soma, 2),
            # 🔑 O contraste que decide: se somar dá muito mais que a maior
            # prancha sozinha, ou são coisas diferentes ou é dobra — e é ISSO
            # que o humano precisa olhar.
            "maior_sozinho": round(max(b["quantidade"] for b in blocos), 2),
        })
    saida.sort(key=lambda x: -x["soma_se_somar"])
    return saida


def merge_plano(itens_pai, itens_filho) -> dict:
    """Qual leitura vence CADA prancha. Não mistura nada por dentro.

    Critério: mais MEDIDO ganha; empate desempata por nº de itens; empate total
    fica com o ORIGINAL — o cliente já viu aquilo, e trocar sem ganho é churn.

    🪤 "Melhor" aqui é por PRANCHA, não pela planilha inteira. No agregado o
    filhote do cliente-19 parecia melhor (151 × 92) e ainda assim tinha perdido 20
    medições nas pranchas que já funcionavam.
    """
    def _resumo(itens):
        d = {}
        for it in itens or []:
            k = str((it or {}).get("ref_sheet") or "").strip()
            if not k:
                continue
            e = d.setdefault(k, {"itens": 0, "medidos": 0})
            e["itens"] += 1
            if (it or {}).get("confidence") == "confirmado":
                e["medidos"] += 1
        return d

    ra, rf = _resumo(itens_pai), _resumo(itens_filho)
    plano = []
    for k in sorted(set(ra) | set(rf)):
        a, f = ra.get(k), rf.get(k)
        if a and not f:
            lado, motivo = "pai", "só a leitura original tem esta prancha"
        elif f and not a:
            lado, motivo = "filho", "só a releitura tem esta prancha"
        elif f["medidos"] > a["medidos"]:
            lado, motivo = "filho", f"mediu mais ({f['medidos']} × {a['medidos']})"
        elif a["medidos"] > f["medidos"]:
            lado, motivo = "pai", f"mediu mais ({a['medidos']} × {f['medidos']})"
        elif f["itens"] > a["itens"]:
            lado, motivo = "filho", f"mesmo medido, mais itens ({f['itens']} × {a['itens']})"
        else:
            lado, motivo = "pai", "empate — fica com o que o cliente já viu"
        esc = a if lado == "pai" else f
        plano.append({"prancha": k, "lado": lado, "motivo": motivo,
                      "pai": a, "filho": f,
                      "itens": esc["itens"], "medidos": esc["medidos"]})

    return {
        "pranchas": plano,
        "total_itens": sum(p["itens"] for p in plano),
        "total_medidos": sum(p["medidos"] for p in plano),
        "do_pai": [p["prancha"] for p in plano if p["lado"] == "pai"],
        "do_filho": [p["prancha"] for p in plano if p["lado"] == "filho"],
    }


def merge_itens(itens_pai, itens_filho, plano: dict) -> list:
    """Aplica o plano: devolve os itens escolhidos, COPIADOS SEM ALTERAÇÃO.

    🚨 Regra dura nº1: nada é promovido aqui. Um item que chegou 'estimado' sai
    'estimado'. O merge escolhe DE ONDE vem a linha, nunca o que ela vale.
    🚨 Regra dura nº4: discipline/section vêm junto — a taxonomia não é refeita.
    """
    lado_da = {p["prancha"]: p["lado"] for p in plano.get("pranchas", [])}
    saida = []
    for origem, itens in (("pai", itens_pai), ("filho", itens_filho)):
        for it in itens or []:
            pr = str((it or {}).get("ref_sheet") or "").strip()
            if pr and lado_da.get(pr) == origem:
                saida.append(dict(it))
    return saida


# ── A MEDIÇÃO ESTAVA NA OBSERVAÇÃO E A QUANTIDADE VINHA ZERO (26/08/2026) ──
_RX_LAYER_MEDIDO = _re.compile(
    r"(?:área|area)\s+hachurada\s+do\s+layer\s+['\"\u2018\u2019\u201c\u201d]?(?P<ly>[^'\"\u2018\u2019\u201c\u201d=]+?)"
    r"['\"\u2018\u2019\u201c\u201d]?\s*=\s*(?P<v>[0-9]+(?:[.,][0-9]+)?)\s*m[²2]"
    r"|comprimento\s+do\s+layer\s+['\"\u2018\u2019\u201c\u201d]?(?P<ly2>[^'\"\u2018\u2019\u201c\u201d=]+?)"
    r"['\"\u2018\u2019\u201c\u201d]?\s*=\s*(?P<v2>[0-9]+(?:[.,][0-9]+)?)\s*m\b",
    _re.IGNORECASE)

_UNI_AREA = {"m²", "m2"}
_UNI_LINEAR = UNIDADES_SO_COMPRIMENTO   # fonte única: o público lá de cima

_TOL_PROCEDENCIA = 0.01      # 1% — é pra confirmar a NOSSA medição, não arredondar


_RX_NUM_COM_UNIDADE = _re.compile(
    r"([0-9]{1,3}(?:\.[0-9]{3})*(?:[.,][0-9]+)?)\s*(m²|m2|ml|m)\b", _re.IGNORECASE)


def quantidade_medida_pelo_pdf(observacao, unidade, area_pdf=0, comprimento_pdf=0,
                               tol=0.01):
    """Igual à `quantidade_da_procedencia`, mas para a medição VETORIAL do PDF.

    🚨 26/08/2026, caso **cliente-41** (cliente do dia, baixou às 13:20).
    Rodado em modo avaliação isolada depois do conserto, o resultado mostrou o
    padrão de novo — a IA escreve a medição NOSSA na observação e deixa a
    quantidade em zero:

        "Piso cerâmico/porcelanato"  qtd 0
            obs: "Área total medida vetorialmente: 13,6 m² (3 ambientes)"
        "Rodapé em cerâmica"         qtd 0
            obs: "perímetro total de paredes medido vetorialmente (38,8 m)"

    O motor mediu 13,6 m² de ambiente e 38,8 m de parede no PDF dele — os dois
    números estão escritos nas linhas, e as duas linhas saem vazias.

    🔑 A PROVA NÃO É O TEXTO, É A IGUALDADE. Só preenche quando o número citado
    bate (±1%) com um valor que NÓS medimos nesta leitura (`rooms_m2` ou
    `walls_m` do motor vetorial). Não casa a frase — casa o NÚMERO. Por isso
    não importa como a IA escreveu.

    📐 `area_pdf` e `comprimento_pdf` aceitam um NÚMERO ou uma LISTA de números.
    Passe a lista com a medição de cada PRANCHA: em job multi-página a soma não
    corresponde a nada físico, e comparar contra ela faz a régua nunca casar
    (caso cliente-14, 31/08 — 16 pranchas, `resgate_pdf=0` com medição existindo).

    🚨 E a família da unidade tem que bater: área com área, comprimento com
    comprimento. É essa trava que segura o caso perigoso do MESMO cliente:

        "Parede de alvenaria"  obs: "38,8 m de paredes medidas vetorialmente
                                     × pé-direito 2,70 m = 104,8 m² bruto"

    Aqui a IA **inventou o pé-direito de 2,70 m** — ninguém informou. O 38,8
    existe na observação e bate com a nossa medição, mas é COMPRIMENTO num item
    de m²: não entra. E o 104,8 não bate com medição nenhuma: também não entra.
    A linha continua zerada, que é o certo — não medimos altura.

    🚫 Não promove confiança: quem chama mantém o `confidence` da IA. A escala
    do PDF veio do carimbo, e carimbo é declaração, não prova.
    """
    if not observacao or not unidade:
        return None
    u = str(unidade).strip().lower()

    # 🩸 31/08/2026 (caso cliente-14) — A RÉGUA COMPARAVA CONTRA A SOMA DO JOB.
    # `area_pdf` chegava como `_pdfvec_area_m2`, que acumula página a página.
    # Num projeto de 16 pranchas do mesmo imóvel isso é a mesma casa contada
    # várias vezes (741,8 m² num imóvel de 400). A observação do item cita o
    # número da PRANCHA dele — 80,5 m² — e 80,5 nunca bate ±1% com 741,8.
    # Resultado no log: `resgate_pdf=0`, que se lê como "não havia o que
    # resgatar" quando a verdade é "a régua estava medindo a coisa errada".
    # Agora aceita uma LISTA de alvos (as medições por prancha) além do número
    # único — retrocompatível com quem passa float.
    # 🪤 O que NÃO se afrouxa junto: a tolerância continua ±1% e a família de
    # unidade continua obrigatória. Mais alvos já aumenta a chance de casar por
    # coincidência; relaxar os dois freios ao mesmo tempo seria trocar linha
    # zerada por número inventado.
    def _alvos(v):
        if v is None:
            return []
        if isinstance(v, (int, float)):
            return [float(v)] if float(v) > 0 else []
        try:
            return sorted({round(float(x), 4) for x in v if float(x or 0) > 0})
        except (TypeError, ValueError):
            return []

    if u in _UNI_AREA:
        alvos = _alvos(area_pdf)
    elif u in _UNI_LINEAR:
        alvos = _alvos(comprimento_pdf)
    else:
        return None
    if not alvos:
        return None
    for m in _RX_NUM_COM_UNIDADE.finditer(str(observacao)):
        bruto, uni_txt = m.group(1), m.group(2).lower()
        # a unidade escrita ao lado do número também tem que ser da família certa
        if u in _UNI_AREA and uni_txt not in ("m²", "m2"):
            continue
        if u in _UNI_LINEAR and uni_txt not in ("ml", "m"):
            continue
        try:
            valor = float(bruto.replace(".", "").replace(",", ".")
                          if bruto.count(",") == 1 and "." in bruto
                          else bruto.replace(",", "."))
        except (TypeError, ValueError):
            continue
        if valor <= 0:
            continue
        if any(abs(valor / alvo - 1.0) <= tol for alvo in alvos):
            return round(valor, 2)
    return None


def quantidade_da_procedencia(observacao, unidade, areas_por_layer=None,
                              comprimentos_por_layer=None):
    """Devolve a quantidade quando a observação CITA uma medição nossa que
    CONFERE com a extração — senão devolve None.

    🚨 26/08/2026, caso cliente-19 (job de 24/08 21:39): 31 de 73 linhas de área e
    comprimento saíram com quantidade ZERO **tendo o número medido escrito na
    própria observação**:

        "Forro de gesso acartonado"   qtd 0  obs: "área hachurada do layer
                                                   -TEFOR = 26.54 m² (17 hachuras)"
        "Revestimento de parede"      qtd 0  obs: "área hachurada do layer
                                                   '-TEPAR' = 268.39 m²"
        "Execução de parede nova"     qtd 0  obs: "comprimento do layer
                                                   '-TEPAR' = 302.14 m"

    O motor mediu, a IA citou o layer e o valor, e a coluna de quantidade veio
    vazia. Medido no acervo: **126 de 1.579** linhas zeradas de área/comprimento
    (8,0%) têm um número medido na observação.

    🔑 ISTO NÃO CONFIA NO TEXTO. O texto só diz ONDE olhar; quem decide é a
    extração. O valor citado tem que bater (±1%) com `get_areas_by_layer()` ou
    `get_walls_by_layer()` do MESMO layer. Se o layer não existe, ou o número
    não confere, devolve None e a linha continua zerada.
    🪤 É a trava que separa isto do experimento REPROVADO de 25/08, onde proibir
    `quantity=0` no prompt destravou 30 de 31 linhas — com chute redondo (50,
    80, 40 m²), só 2 a 5 batendo com algo da prancha. Zero honesto é melhor que
    chute plausível; medição nossa confirmada é melhor que os dois.

    🚫 NÃO promove confiança: quem chama mantém o `confidence` que a IA deu.
    Preencher a quantidade e carimbar 'medido' são passos diferentes.
    """
    if not observacao or not unidade:
        return None
    u = str(unidade).strip().lower()
    obs = str(observacao)
    for m in _RX_LAYER_MEDIDO.finditer(obs):
        e_area = m.group("ly") is not None
        layer = (m.group("ly") if e_area else m.group("ly2")) or ""
        bruto = (m.group("v") if e_area else m.group("v2")) or ""
        layer = layer.strip().strip("'\"\u2018\u2019\u201c\u201d ")
        if not layer:
            continue
        if e_area and u not in _UNI_AREA:
            continue          # citou área e o item é linear: não serve
        if (not e_area) and u not in _UNI_LINEAR:
            continue
        try:
            valor = float(bruto.replace(",", "."))
        except (TypeError, ValueError):
            continue
        if valor <= 0:
            continue
        fonte = (areas_por_layer if e_area else comprimentos_por_layer) or {}
        real = fonte.get(layer)
        if real is None:      # tenta sem diferenciar maiúscula (layer do CAD varia)
            _bx = {str(k).strip().lower(): v for k, v in fonte.items()}
            real = _bx.get(layer.lower())
        if real is None:
            continue
        try:
            real = float(real)
        except (TypeError, ValueError):
            continue
        if real <= 0:
            continue
        if abs(valor / real - 1.0) <= _TOL_PROCEDENCIA:
            return round(valor, 2)
    return None


# ── ITEM CUJA IDENTIDADE É O BLOCO DO CAD (regra nº1) ──────────────────────
# 🩸 04/09/2026, olhando o 1º projeto da cliente-22. A planilha dela
# trazia "Equipamento não identificado — bloco CAD '1258C37_v' — verificar com
# projetista", 1 un, carimbado **✓ MEDIDO DO CAD**.
#
# 🔑 MEDIDO na base inteira: 75 itens assim em projetos de cliente, 55 deles
# com o selo branco (5% de TODO o branco da história). E das 6 vezes em que um
# cliente rejeitou um item BRANCO, **6 de 6 eram desta classe** — é a única
# coisa que faz alguém apagar algo que a gente disse ter medido.
#
# Nomes reais que já saíram na planilha de um cliente pagante, todos brancos:
#     'ftjrtf' · 'WGWRRG' · '6we4f65we4f' · 'dgcfr' · 'esw3r' · 'CP525_p'
#
# O que a geometria prova aqui é que existem N ocorrências DE ALGUMA COISA. Não
# prova QUE COISA é. "✓ Medido do CAD" numa linha que o cliente não consegue
# orçar é a regra nº1 ao contrário: o selo mais forte no item mais fraco.
#
# 🪤 A fronteira é estreita de propósito, e foi calibrada contra a base:
#   • só CONTAGEM (un/pç) — em m²/ml "não identificado" quase sempre fala do
#     MATERIAL ("cobertura — material não identificado"), e o item existe;
#   • "Portas ... não identificadas POR bloco específico" fica de fora — porta
#     é item identificado, o que falta é o bloco;
#   • "Janela j3 — conforme bloco 'j3'", "Difusor/Grelha", "Esquadria flexível"
#     e "Mobiliário — bloco e48" ficam de fora: o nome do item é real, só o
#     tipo é que falta.
# Sem esses três cortes a regra pegava 58 itens em vez de 75 e levava junto
# item legítimo — conferido item a item antes de escrever.
_RE_TEM_BLOCO = _re.compile(r"bloco|layer", _re.I)
_RE_LIDERA_BLOCO = _re.compile(r"^\s*(blocos?|elementos?)\s", _re.I)
_RE_NAO_IDENT = _re.compile(
    r"(bloco|layer)[^.]{0,60}n[ãa]o\s+identificad"
    r"|n[ãa]o\s+identificad[^.]{0,60}(bloco|layer)", _re.I)
# "não identificados POR bloco específico" = o item existe, o bloco é que falta.
_RE_IDENT_POR = _re.compile(r"n[ãa]o\s+identificad[oa]s?\s+por\s", _re.I)
#: Unidades de CONTAGEM. Nada de m/m²/m³/kg aqui — de propósito.
#: 🪤 13/12/2026 — UMA DEFINIÇÃO SÓ. Este nome era definido duas vezes neste
#: módulo: aqui, em 04/09, como ("un", "pç", "pc", "und", "unid"), e mais
#: abaixo, em 22/09, como o conjunto maior, para o selo da tabela impressa.
#: Em Python vale a última: desde 22/09 as três réguas daqui de cima
#: (`item_e_bloco_sem_identidade`, `grupos_da_tabela_repetida`,
#: `identidade_e_palpite_pelo_nome`) já rodam com o conjunto maior, sem que
#: ninguém tenha escolhido isso. Fica o conjunto maior, que é o que está em
#: produção: nenhuma planilha muda.
#: 📏 Medido na história inteira: das unidades que só o conjunto maior tem, a
#: única que existe no banco é "cj", e nenhuma linha em "cj" cai em nenhuma
#: das três réguas.
#: 🔑 Régua que precisar de OUTRA lista ganha OUTRO nome. Quem cuida é
#: `tests/test_nome_de_modulo_tem_uma_definicao_so.py`.
_UNIDADES_DE_CONTAGEM = frozenset({
    "un", "und", "unid", "unidade", "unidades", "pç", "pc", "peca", "peça",
    "pecas", "peças", "cj", "conj", "par", "pares", "jg", "jogo",
})

# 🩸 14/09/2026 — SETA DE COTA VENDIDA COMO PORTA, COM SELO BRANCO.
# Medido na base: **7 linhas em 5 projetos de cliente, 5 delas `confirmado`,
# 40 unidades** entregues como MEDIDAS — de 17/07 até hoje. Num deles, os dois
# itens sozinhos eram **52,6% de tudo que o projeto vendia como medido**:
#   · "Pontos de conexão / sprinklers / derivações — bloco _DOT"     17 un ✓
#   · "Esquadrias gerais — bloco _Open90 (portas com abertura 90°)"  13 un ✓
#
# 🔑 `_DOT` e `_OPEN90` NÃO são blocos do projetista: são os nomes reservados
# que o próprio AutoCAD instala para as PONTAS DE SETA de cota. O desenho tinha
# 59 cotas. A contagem de INSERTs está certa — o que é falso é a identidade, e
# o selo branco diz ao cliente que aquilo foi medido do projeto.
#
# 🪤 Por que uma régua NOVA em vez de alargar a frase: a fronteira acima é
# estreita de propósito e está certa — "Porta de abrir 90° — conforme bloco
# 'j3'" tem item real e só falta o tipo. Aqui o item NÃO é real. Lista FECHADA
# de nomes de sistema, com fronteira dos dois lados: um bloco de projetista
# chamado `PORTA_OPEN90` ou `DOT-01` não pode ser pego junto.
# 🔑 05/10/2026 (E15): UMA lista só. Este guarda (a linha já escrita) e a
# contagem do motor (`dwg_extractor`: a seta nem chega à leitura) leem ESTA
# constante — duas listas iam divergir.
SETAS_DE_COTA_DO_AUTOCAD = frozenset({
    "_ARCHTICK", "_BOXBLANK", "_BOXFILLED", "_CLOSED", "_CLOSEDBLANK", "_CLOSEDFILLED", "_DATUMBLANK",
    "_DATUMFILLED", "_DOT", "_DOTBLANK", "_DOTSMALL", "_INTEGRAL", "_NONE", "_OBLIQUE", "_OPEN", "_OPEN30",
    "_OPEN90", "_ORIGIN", "_ORIGIN2", "_SMALL"})
_RE_BLOCO_DE_SISTEMA = _re.compile(
    r"(?<![A-Za-z0-9_])("
    + "|".join(sorted(map(_re.escape, SETAS_DE_COTA_DO_AUTOCAD), key=len, reverse=True))
    + r")(?![A-Za-z0-9_])", _re.I)


def item_e_bloco_sem_identidade(descricao, unidade) -> bool:
    """A identidade deste item é o nome de um bloco do CAD? Só APONTA.

    Quem rebaixa o selo é o chamador — e só rebaixa, nunca promove.
    """
    _d = str(descricao or "")
    if str(unidade or "").strip().lower() not in _UNIDADES_DE_CONTAGEM:
        return False
    if not _RE_TEM_BLOCO.search(_d):
        return False
    # 🪤 O corte do "identificados POR bloco" NÃO vale para bloco de sistema:
    # ali o item é real e falta o bloco; aqui o "item" é uma ponta de cota.
    if _RE_BLOCO_DE_SISTEMA.search(_d):
        return True
    if _RE_IDENT_POR.search(_d):
        return False
    return bool(_RE_LIDERA_BLOCO.search(_d) or _RE_NAO_IDENT.search(_d))


# 🩸 31/10/2026 (73e07b47): "Bloco autônomo de sinalização de saída", 8 un, num
# projeto só de PDF, saiu com "não sabemos o que é este elemento: o nome do bloco no
# CAD não diz". Bloco autônomo é luminária de emergência; bloco de coroamento é peça
# de concreto: o "bloco" ali é o nome da peça, não o do bloco do CAD.
# 📏 60 dias: 43 linhas em 13 jobs de cliente, 549 un, 33 delas de CAD. Lista FECHADA:
# "bloco de equipamento", "bloco de ponto" e "bloco estrutural" seguem de fora, ali o
# item não tem nome de verdade.
_RE_PECA_CHAMADA_BLOCO = _re.compile(
    r"^\s*blocos?\s+(?:aut[ôo]nomos?|de\s+coroamento|de\s+funda[çc][ãa]o|sobre\s+estacas?"
    r"|de\s+enchimento|cer[âa]micos?|de\s+concreto)\b", _re.I)


def bloco_e_nome_de_peca(descricao) -> bool:
    """O "bloco" que abre a descrição é o nome da peça, não o do bloco do CAD?"""
    _d = str(descricao or "")
    if _RE_BLOCO_DE_SISTEMA.search(_d) or _RE_NAO_IDENT.search(_d):
        return False
    return bool(_RE_PECA_CHAMADA_BLOCO.search(_d))


def contar_bloco_que_e_peca(itens) -> int:
    """Linhas que o guarda da identidade pega só porque a peça se chama "bloco"."""
    return sum(1 for _it in (itens or [])
               if item_e_bloco_sem_identidade(getattr(_it, "description", ""),
                                              getattr(_it, "unit", ""))
               and bloco_e_nome_de_peca(getattr(_it, "description", "")))


# 🩸 31/10/2026 (01e6bfad): a tabela de esquadrias vinha repetida nas pranchas de cada
# pavimento, com o total do prédio. A IA leu "PS-02, QNT=352" em cada uma, com palavras
# diferentes, e a fusão só junta descrição parecida: 352 un saíram em 3 linhas.
# 📏 60 dias: só este job, 53 códigos, 73 linhas e 1.393 de 2.459 un.
# 🪤 Quantidade igual não prova: "4 por pavimento" é contagem, e somar é o certo. A prova
# é a própria linha dizer que leu esse número da tabela, em todas as pranchas do grupo.
_RE_CODIGO_DE_TABELA = _re.compile(r"\b([A-Z]{1,3}-?\d{1,3}[a-z]?)\b")
_RE_QTD_LIDA_DA_TABELA = _re.compile(
    r"\b(?:QNT|QTD|Qtd|Qt)\.?\s*(?:expl[íi]cita\s*)?[=:]?\s*(\d+)\b")
_RE_CONTAGEM_VISUAL = _re.compile(r"contagem\s+visual", _re.I)


def grupos_da_tabela_repetida(itens) -> list:
    """Linhas que são a MESMA leitura da tabela em pranchas diferentes. Só APONTA.

    Mesmo código, mesma quantidade, 2+ pranchas, e cada linha diz que leu esse número.
    """
    por_chave: dict = {}
    for _it in (itens or []):
        _u = str(getattr(_it, "unit", "") or "").strip().lower()
        _q = getattr(_it, "quantity", 0) or 0
        if _u not in _UNIDADES_DE_CONTAGEM or _q <= 0:
            continue
        if getattr(_it, "origem", "") == "revisao_cliente":
            continue
        _cod = _RE_CODIGO_DE_TABELA.search(str(getattr(_it, "description", "") or ""))
        _obs = str(getattr(_it, "observations", "") or "")
        _lido = _RE_QTD_LIDA_DA_TABELA.search(_obs)
        if not (_cod and _lido) or _RE_CONTAGEM_VISUAL.search(_obs) or float(_lido.group(1)) != float(_q):
            continue
        por_chave.setdefault((_cod.group(1), float(_q)), []).append(_it)
    return [g for g in por_chave.values()
            if len({str(getattr(_i, "ref_sheet", "") or "").split(" (")[0].strip() for _i in g}) > 1]


# 🩸 05/10/2026 — a mesma doença pelo outro lado. A DESCRIÇÃO traz nome de peça
# ("Locação e execução de estacas raiz", "Marco topográfico de locação"), mas a
# OBSERVAÇÃO da própria IA diz que o nome é PALPITE pelo nome do bloco ("Nome do
# bloco sugere marco de controle topográfico", "Bloco interpretado
# como locação de estaca tipo 1", "bloco 'XX'. Provavelmente indicador de
# pressão"). Num job de fundação, o MESMO bloco saiu estaca ✓ numa prancha e
# marco topográfico ✓ na outra. Medido no banco (toda a história, jobs de
# cliente): 27 linhas ✓ de contagem por bloco assim, em 13 jobs; olhadas uma a
# uma, 22 são palpite de verdade (selo de prancha contado como peça, o vínculo
# do projeto inteiro como "modelo central", 3 identidades para um mesmo bloco).
# 🪤 O palpite tem de ser sobre O QUE o bloco é. Ficam de fora (medidos):
#   • "bloco indica 70 cm de folga" — medida, não identidade (`(?!\d)`);
#   • "comprimento interpretado como 678 cm" — unidade (só "bloco interpretado
#     como <palavra>");
#   • "localizada provavelmente na cozinha", "e possivelmente lavabo" — lugar
#     (o "provavelmente" vale logo depois da frase que cita o bloco).
# 🪤 Custo medido e aceito (5 das 27): a identidade está no próprio nome do
# bloco e o "provavelmente" é sobre o uso (conjunto de mesa, folha de painel,
# banqueta), e a cubeta de laje nervurada ("nome do bloco sugere cubeta": o
# palpite provavelmente acerta, mas no mesmo job o mesmo bloco saiu com 2
# contagens ✓ diferentes). "Palavra da descrição no nome do bloco → fica"
# salvaria os 3, mas também 3 palpites errados — medido, fora.
_RE_BLOCO_ENTRE_ASPAS = _re.compile(r"bloco\s+'[^']+'", _re.I)
_RE_IDENTIDADE_PALPITE = _re.compile(
    r"(?:nome(?:\s+do\s+bloco)?|bloco)\s+(?:sugere|indica|remete\s+a)\s+(?!\d)"
    r"|bloco\s+interpretado\s+como\s+[^\W\d_]"
    r"|bloco\s+'[^']+'[^.]{0,80}\.\s*(?:provavelmente|possivelmente)\s"
    r"|bloco\s+(?:possivelmente|provavelmente)\s+(?:representa|indica|[eé]\s)"
    # 🩸 22/10/2026 — "bloco 'TU': 82 un. Abreviatura TU usualmente representa
    # ponto de tubulação/água" saiu ✓ num projeto de drywall: a identidade era
    # o "costume" da sigla. Na história inteira, 1 linha ✓ com esta forma.
    r"|(?:abreviatura|sigla|nome(?:\s+do\s+bloco)?)\s+'?[\w-]{1,12}'?\s+"
    r"(?:usualmente|geralmente|normalmente|tipicamente|comumente)\s+"
    r"(?:representa|indica|significa|designa|corresponde)", _re.I)
#: o aviso que a linha ganha (e que a chave do selo reconhece: não promove de volta)
MARCA_IDENTIDADE_PALPITE = "⚠ IDENTIDADE PELO NOME DO BLOCO"


def identidade_e_palpite_pelo_nome(observacao, unidade) -> bool:
    """A observação da linha de CONTAGEM por bloco diz que O QUE a peça é saiu
    de um palpite pelo NOME do bloco? Só APONTA — quem rebaixa é o chamador, e
    só rebaixa."""
    if str(unidade or "").strip().lower() not in _UNIDADES_DE_CONTAGEM:
        return False
    _o = str(observacao or "")
    return bool(_RE_BLOCO_ENTRE_ASPAS.search(_o) and _RE_IDENTIDADE_PALPITE.search(_o))


# ── PAREDE MENOR QUE O PERÍMETRO POSSÍVEL (regra nº1) ──────────────────────
# 🩸 04/09/2026, no 1º projeto da cliente-22. O motor mediu
# **17,18 m** de parede numa casa de **46,79 m²** — e daí saiu a alvenaria
# (44,67 m² = 17,18 × 2,60), o chapisco e o rodapé.
#
# 🔑 Entre todos os retângulos de mesma área, o QUADRADO tem o menor perímetro.
# Então nenhuma edificação pode ter menos parede que `4·√área`:
#
#     4 · √46,79 = 27,36 m   contra   17,18 m medidos
#
# Faltam 59% de parede — e isso IGNORANDO as paredes internas, que só aumentam
# o mínimo. Não é regra de bolso nem benchmark de obra: é geometria, e por isso
# não esbarra na regra nº3 (ratio só alerta). O limite é uma impossibilidade.
#
# 🔑 MEDIDO na base: dos 19 projetos de cliente em que a gente mede parede em
# metro, **3 (16%) estão abaixo do mínimo** — cliente-07 88% abaixo,
# cliente-08 42%, cliente-22 59%. Onze itens BRANCOS saíram desses três.
#
# 🪤 Folga de 5%: o limite é exato só pro quadrado perfeito sem parede interna,
# e medição tem ruído. Os três casos reais estão 42–88% abaixo — a folga não
# muda nenhum deles e evita alarme em planta quase quadrada.
# 🪤 SÓ APONTA. Não corrige o número (regra nº3) — corrigir seria inventar
# parede que ninguém mediu. Quem rebaixa o selo é o chamador.
_FOLGA_PERIMETRO = 0.95


def parede_abaixo_do_minimo(comprimento_m, area_m2):
    """(impossível, mínimo_m). `impossível` = há parede faltando, com certeza.

    `área` é a área de piso medida/lida; `comprimento` é a metragem de parede
    que o motor apurou. Devolve (False, 0.0) quando não dá pra avaliar.
    """
    try:
        _c = float(comprimento_m or 0)
        _a = float(area_m2 or 0)
    except (TypeError, ValueError):
        return False, 0.0
    if _c <= 0 or _a <= 0:
        return False, 0.0
    _minimo = 4.0 * (_a ** 0.5)
    return (_c < _minimo * _FOLGA_PERIMETRO), _minimo


# 🩸 04/09/2026, rodando o conserto num arquivo REAL (filhote `ev6edc7e` da
# cliente-22). O guarda do mínimo de parede não disparou — porque nessa rodada a
# parede saiu só em **m²**, e ele só olhava `ml`/`m`. O motor não é
# determinístico: o MESMO arquivo produziu "17,18 ml" numa rodada e
# "44,67 m²" na outra. Guarda que depende da forma do item guarda metade.
#
# 🔑 Mas o comprimento NÃO se perde — ele fica escrito na observação:
#     "comprimento total do layer PAREDES = 17,18 m (confirmado)
#      × pé-direito estimado 2,60 m = 44,67 m²"
# Ler dali é EXATO. A alternativa que eu ia usar — supor um pé-direito mínimo
# pra converter m² em metro — foi medida e daria **72% de disparo** (13 de 18
# projetos), que é o alarme sem controle de novo. Por este caminho dá 31%
# (5 de 16), que é taxa de defeito, não de ruído.
_RE_COMPR_LAYER = _re.compile(
    r"comprimento\s+total\s+do\s+layer[^=]{0,60}=\s*([0-9]+(?:[.,][0-9]+)?)\s*m",
    _re.I)


def comprimento_de_parede_na_observacao(observacao):
    """O comprimento de parede que a observação declara, em metros. None se não há."""
    _m = _RE_COMPR_LAYER.search(str(observacao or ""))
    if not _m:
        return None
    try:
        return float(_m.group(1).replace(",", "."))
    except (TypeError, ValueError):
        return None


#: o layer que a observação diz ter medido ("layer ARQ-DIV", "layer 'I-WALL'")
_RE_LAYER_DA_PAREDE = _re.compile(r"layer\s+'?([A-Za-z0-9_\-]{2,})'?", _re.I)


# 🩸 24/12/2026 (job 9c73b0c3 — planta de pavimento tipo em PDF): o aviso
# "PAREDE INCOMPLETA: a leitura achou 48,0 m de parede" comparou com o mínimo
# os 48 m do GUARDA-CORPO, a única linha em metro de Fechamentos Verticais; as
# paredes estavam em m², em branco. 📏 90 dias: 35 projetos de cliente com o
# alarme; em 23 a metragem veio SÓ de linha que não é parede do prédio
# (platibanda, muro de divisa, guarda-corpo, gradil, mureta, cobogó, escada,
# brise, pingadeira, verga, baldrame, pilar, base de 10 cm, meia parede).
# 🛑 Quem decide é PAREDE_MINIMO_SO_CONTA_PAREDE, que NASCE DESLIGADA.
_RE_NAO_E_PAREDE = _re.compile(
    r"\b(?:platibanda|muros?\b|mureta|guarda[\s\-]?corpo|gradil|parapeito"
    r"|peitoril|cobogo|escada|brise|pingadeira|contravergas?\b|vergas?\b|embasamento"
    r"|baldrame|pilar(?:es)?\b|vigas?\b|terca|estrutura\s+metalica|shaft|corrimao"
    r"|base\s+(?:em|de)\s+(?:alvenaria|concreto)|alvenaria\s+baixa"
    r"|meia[\s\-]parede|paredes?\s+baixa)", _re.IGNORECASE)
_RE_E_PAREDE = _re.compile(r"\b(?:paredes?\b|alvenaria|drywall|divisoria)",
                           _re.IGNORECASE)


def linha_em_metro_nao_e_parede(desc) -> bool:
    """A linha (em metro, de Fechamentos Verticais) é de um elemento que NÃO é
    parede do prédio — platibanda, muro, guarda-corpo, escada…?

    Vale o que vem PRIMEIRO na descrição: "Muro de divisa em alvenaria" e
    "Guarda-corpo em alvenaria" não são parede; "Alvenaria de vedação junto à
    escada" e "Parede de alvenaria interna ao muro" são. Na dúvida é parede: o
    guarda do mínimo continua como hoje."""
    d = _sem_acento(str(desc or ""))
    m = _RE_NAO_E_PAREDE.search(d)
    if not m:
        return False
    p = _RE_E_PAREDE.search(d)
    return (p is None) or (m.start() <= p.start())


def soma_de_parede_por_layer(itens):
    """(soma_m, n_layers) das linhas de PAREDE em metro, cada layer uma vez.

    🩸 22/10/2026 — projeto de drywall: as paredes vieram separadas por TIPO, uma
    linha por layer (divisória 65,12 m · acústica 42,27 · chapa 17,90 · chapa
    nova 16,28). O guarda do mínimo pegava o MAIOR (65,12 m) contra um mínimo de
    126,5 m pra 1.000 m², disse à cliente que faltavam 94% da parede e rebaixou
    4 linhas — com 141,6 m de parede na própria planilha.
    📏 120 dias: 16 alarmes; somando por layer, 2 deixam de disparar.

    🔑 O `max` do guarda existe pra não contar a MESMA parede duas vezes (a
    mesma metragem em `ml` e na observação do `m²`). A soma só junta layers
    DIFERENTES, cada um pelo seu maior valor; linha sem layer citado não entra.
    Demolição não entra (parede que sai, não a que fica).
    """
    por_layer = {}
    for it in itens or []:
        if str(getattr(it, "discipline", "") or "") != "Fechamentos Verticais":
            continue
        if str(getattr(it, "unit", "") or "").strip().lower() not in ("m", "ml"):
            continue
        if "demoli" in str(getattr(it, "description", "") or "").lower():
            continue
        try:
            q = float(getattr(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        if q <= 0:
            continue
        m = _RE_LAYER_DA_PAREDE.search(str(getattr(it, "observations", "") or ""))
        if not m:
            continue
        lay = m.group(1).upper()
        por_layer[lay] = max(por_layer.get(lay, 0.0), q)
    return round(sum(por_layer.values()), 2), len(por_layer)


# ── 13/11/2026: o comprimento que a PRÓPRIA linha de parede em m² usou ──────
# 🩸 Dois projetos seguidos (12 e 13/11) disseram ao cliente "PAREDE
# INCOMPLETA: a leitura achou 32,0 m / 21,1 m de parede" — e a linha de
# alvenaria da MESMA planilha dizia:
#     "Fonte: comprimento layer A-WALL = 736.86 m … × pé-direito 3.00 m"
#     "Cálculo: comprimento pelo eixo (layer A-PAREDE) = 294,11 m × …"
# `comprimento_de_parede_na_observacao` só conhece "comprimento TOTAL DO
# layer X = N m", e a IA deixou de escrever assim. Sem a parede de verdade, o
# guarda ficou com o que sobrou em metro: escada + guarda-corpo (32,03) e
# muro + cobogó (21,10).
# 📏 90 dias: 29 alarmes em cliente; 4 com a parede da linha m² ACIMA do
# mínimo (3 deles entre 09 e 13/11).
# 🔑 Só lê linha de PAREDE em m² (disciplina + descrição de parede, sem
# demolição) e só o número seguido de "m" (nunca m²/m³). É fonte a mais no
# `max` do guarda: só pode CALAR o alarme, nunca criar — o lado que o guarda
# escolheu desde 04/09.
_RE_COMPR_ESCRITO = _re.compile(
    r"comprimento\b[^=\n]{0,60}?=\s*"
    r"([0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]+)?|[0-9]+(?:[.,][0-9]+)?)"
    r"\s*m(?![²2³3a-zA-Z])", _re.I)
_RE_DESCRICAO_DE_PAREDE = _re.compile(
    r"alvenaria|parede|divis[óo]ria|drywall|veda[çc][ãa]o", _re.I)


def _comprimento_br(texto):
    """🪤 NÃO é o `_numero_br` lá de cima (aquele lê "1.234" como 1,234)."""
    t = str(texto)
    if "." in t and "," in t:
        t = t.replace(".", "").replace(",", ".")
    elif _re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+", t):
        t = t.replace(".", "")
    else:
        t = t.replace(",", ".")
    return float(t)


def aviso_pdf_do_anexo_nao_lido(nomes):
    """O aviso pro cliente quando o anexo descarta PDF porque o projeto já tem CAD.

    🩸 13/11/2026 — a cliente mandou o DWG, depois anexou 12 PDF das pranchas;
    o /add-file refez SÓ com o DWG (certo: o DWG já tinha os 12 desenhos, ler
    os dois dobraria) e ela recebeu a MESMA planilha sem uma palavra.
    📏 90 dias: 4 projetos com PDF anexado depois do CAD, os 4 descartados
    calados. '' quando não há o que dizer."""
    nomes = [str(n) for n in (nomes or []) if str(n).strip()]
    if not nomes:
        return ""
    n = len(nomes)
    quais = ", ".join(nomes[:4]) + (" e mais %d" % (n - 4) if n > 4 else "")
    if n == 1:
        cab = "ℹ O PDF que você anexou (%s) não foi lido" % quais
    else:
        cab = "ℹ Os %d PDF que você anexou (%s) não foram lidos" % (n, quais)
    return (cab + ": este projeto já tem o desenho em CAD (DWG/DXF), e ler o "
            "PDF da mesma prancha junto contaria cada serviço duas vezes. A "
            "planilha continua sendo a do CAD. Se algum desses PDF tem uma "
            "prancha que não está no CAD, mande essa prancha em DWG ou DXF.")


def comprimento_na_linha_de_parede_m2(item):
    """O comprimento (m) que uma linha de PAREDE em m² declara ter usado, ou None.

    Só APONTA. Quem decide é o guarda do mínimo de parede (main.py)."""
    if str(getattr(item, "discipline", "") or "") != "Fechamentos Verticais":
        return None
    if str(getattr(item, "unit", "") or "").strip().lower() not in ("m²", "m2"):
        return None
    desc = str(getattr(item, "description", "") or "")
    if "demoli" in desc.lower() or not _RE_DESCRICAO_DE_PAREDE.search(desc):
        return None
    achados = []
    for m in _RE_COMPR_ESCRITO.finditer(str(getattr(item, "observations", "") or "")):
        try:
            v = _comprimento_br(m.group(1))
        except (TypeError, ValueError):
            continue
        if v > 0:
            achados.append(v)
    return max(achados) if achados else None


# ══════════════════════════════════════════════════════════════════════════
#  ADMINISTRAÇÃO LOCAL DE OBRA — o motor chutava o PRAZO
# ══════════════════════════════════════════════════════════════════════════
# 🩸 04/09/2026. O prompt mandava emitir "Administração local de obra
# (un: mês — quantidade conforme prazo)". A IA obedecia e INVENTAVA a duração
# da obra. Medido em 156 projetos de cliente:
#
#     79 itens · unidade "mês" em 76 · quantidade de 0 a 18 · média 3,8
#     29 dos 79 (37%) saíram ZERO — "Administração local de obra — 0 meses"
#
# Os outros quatro preliminares saem como verba (260 de 346) e têm 7,5% de
# zero. Só este chuta tempo. E é o mais EDITADO do grupo na revisão: 5 edições
# para 9 aprovações — o cliente conserta o nosso palpite.
#
# 🔑 Prazo de obra não sai de planta, sai de cronograma. É a regra dura nº5:
# publicar "3 meses" é a gente virar orçamentista por um instante.
#
# 🪤 O PRÓPRIO PROJETO JÁ NÃO CONFIA NESTE NÚMERO. O cronograma se recusa a
# consumi-lo, e o comentário lá (main.py, caso cliente-70 03/08) diz por quê:
# "usar esse chute aqui seria o cronograma aprendendo com o palpite dele mesmo
# e chamando de informação". Só o quantitativo ainda o publicava.
#
# 🚫 NÃO remove o item: medido, os Preliminares são APROVADOS (58 aprovações de
# 9 pessoas contra 11 rejeições de 3) — tirá-los iria contra o que o cliente
# faz com eles. O que sai é o número inventado, não a linha.
_RE_ADMIN_LOCAL = _re.compile(
    r"administra(?:ç|c)(?:ã|a)o\s+local", _re.I)

# Unidades de TEMPO: é o que denuncia o chute de prazo. "vb" não é chute —
# verba é justamente dizer "isto é um item, o valor é do orçamentista".
_UNIDADES_DE_TEMPO = (
    "mes", "mês", "meses", "dia", "dias", "semana", "semanas",
    "hora", "horas", "h", "ano", "anos",
)

_FRASE_SEM_PRAZO = (
    "⚠ A duração da obra NÃO foi medida — ela não sai da planta. Este item "
    "entra como verba; o prazo vem do cronograma ou do orçamentista."
)


def e_administracao_local(descricao):
    """O item é administração local de obra, em qualquer unidade?

    Régua ÚNICA do reconhecimento. Quem pergunta: o prazo chutado (logo abaixo)
    e a junção das linhas repetidas (main.py `_juntar_admin_local`, 15/09). Duas
    cópias do regex divergiriam na primeira redação nova da IA.
    """
    return bool(_RE_ADMIN_LOCAL.search(str(descricao or "")))


def e_administracao_local_pura(descricao):
    """A descrição COMEÇA com administração local — não embala outro serviço?

    🩸 15/09/2026 (revisão da junção): o reconhecimento acima casa em qualquer
    posição, então "Serviços preliminares — mobilização, canteiro e
    administração local" e "Serviços de coordenação e administração local"
    também passavam. Juntar essas levaria o escopo delas junto. Quem junta
    linha repetida pergunta ESTA.
    """
    return bool(_RE_ADMIN_LOCAL.match(str(descricao or "").strip()))


def administracao_local_com_prazo_chutado(descricao, unidade):
    """O item é administração local de obra cotada em unidade de TEMPO?

    Só isso: a pergunta é sobre a natureza do item, não sobre o valor. Um
    item com quantidade 3 e outro com 0 são o mesmo defeito — nos dois a
    unidade declara um prazo que ninguém mediu.
    """
    if not e_administracao_local(descricao):
        return False
    return str(unidade or "").strip().lower() in _UNIDADES_DE_TEMPO


def normalizar_administracao_local(descricao, unidade, observacao=""):
    """Devolve (unidade, quantidade, observação) já corrigidos, ou None.

    None = a regra não se aplica; quem chama não mexe em nada.
    🪤 Quantidade 1 de propósito, nunca 0: zero era metade do defeito (37% dos
    casos), e uma verba com quantidade 0 não é honestidade, é linha quebrada.
    """
    if not administracao_local_com_prazo_chutado(descricao, unidade):
        return None
    _obs = str(observacao or "")
    if _FRASE_SEM_PRAZO in _obs:
        return ("vb", 1.0, _obs)
    return ("vb", 1.0, (_FRASE_SEM_PRAZO + " " + _obs).strip()[:1000])


# ══════════════════════════════════════════════════════════════════════════
#  RETRATO DO SELO — instrumento, NÃO conserto
# ══════════════════════════════════════════════════════════════════════════
# 🩸 04/09/2026. Medido em 156 projetos: **53% não têm uma única linha branca**
# e o selo VARIA entre rodadas do mesmo commit (duas rodadas com 3 s de
# diferença deram 9 e 6 medidos). Enquanto isso for verdade, nenhum conserto de
# selo pode ser provado — foi assim que o conserto de 26/08 passou 9 dias
# parecendo ter funcionado, sem ninguém ter contador pra dizer.
#
# 🔑 O que falta medir é o OUTRO LADO do guarda que já existe. `selos_sem_medida`
# olha branco SEM prova (e rebaixa). Ninguém olha laranja COM prova — o teto do
# que poderia ser branco. Sem esse número, mexer no selo é no escuro.
#
# 🚫 ISTO NÃO PROMOVE NADA, e não pode passar a promover. Regra dura nº1: só é
# branco o que veio da geometria, e quem decide isso é o caminho de medição, não
# um contador. Promover a partir daqui seria ressuscitar o cross-check
# aposentado e o "área lida vira medida" — os dois já refutados com medição.
# Este módulo devolve NÚMERO. Quem chama, LOGA.
#
# 🪤 Usa AS MESMAS constantes do guarda que rebaixa (`_PROVA_GEOMETRIA`,
# `_PROVA_LAYER_MEDIDO`). Uma segunda definição de "prova" divergiria da
# primeira em semanas, e aí os dois lados contariam coisas diferentes com o
# mesmo nome.


def _tem_prova_de_geometria(observacao):
    """A observação declara medição de geometria? Mesma régua do `selos_sem_medida`."""
    _obs = str(observacao or "").lower()
    if not _obs:
        return False
    if any(p in _obs for p in _PROVA_GEOMETRIA):
        return True
    return bool(_PROVA_LAYER_MEDIDO.search(_obs) or _PROVA_CONTADO_NO_DESENHO.search(_obs))


def retrato_do_selo(items):
    """Fotografia do selo deste job. SÓ CONTA — não altera item nenhum.

    Devolve dict com:
      itens, brancos, laranjas, zerados,
      laranja_com_prova  → o TETO do que poderia virar branco (nunca vira aqui),
      branco_sem_prova   → o inverso; deve ser ~0 porque `selos_sem_medida` já
                           rebaixa. Se subir, é regressão daquele guarda.
    """
    # 🩸 04/09 — RELENDO O PRÓPRIO DIFF. A 1ª versão reimplementava aqui a
    # pergunta "este branco tem prova?" com as mesmas duas constantes do
    # `selos_sem_geometria`. Parecia idêntico e NÃO era: aquele guarda tem
    # ABSOLVIÇÕES que eu não copiei — a principal é o QUADRO DE AÇO (tabela com
    # colunas rotuladas, que ele deliberadamente não rebaixa). Medido no próprio
    # comentário dele: 38 dos 46 confirmados com procedência de texto são aço.
    # Minha versão os acusaria, e o alarme crítico abaixo dispararia FALSO em
    # todo projeto com quadro de aço — alarme sem controle, que a gente desliga
    # em duas semanas e perde o instrumento inteiro.
    # 🔑 Então não reimplemento: PERGUNTO AO GUARDA. O número passa a ser
    # exatamente "o que o `selos_sem_geometria` ainda acusaria depois de ter
    # rodado" — que é 0 quando ele funcionou. Zero divergência possível.
    try:
        # 🩸 27/09/2026 — a chave do selo e a tabela impressa passaram a rodar
        # ANTES deste retrato. As promoções delas são prova própria (número
        # contra a geometria; número contra a tabela da prancha) e a rede de
        # procedência, que olha palavra, acusaria as da tabela sempre ("tabela")
        # e algumas da chave ("sem legenda explícita") — alarme CRÍTICO falso,
        # culpando um guarda que não regrediu. Promoção pelas portas não conta.
        _lista = list(items or [])
        branco_sem_prova = sum(
            1 for a in selos_sem_geometria(_lista)
            if not promovida_por_uma_porta(
                _campo_do_item(_lista[a["indice"]], "observations", "")))
    except Exception:
        branco_sem_prova = 0
    n = brancos = zerados = laranja_com_prova = 0
    for it in (items or []):
        n += 1
        selo = _campo_do_item(it, "confidence", "")
        selo = str(getattr(selo, "value", selo) or "").strip().lower()
        try:
            qtd = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            qtd = 0.0
        if qtd == 0:
            zerados += 1
        prova = _tem_prova_de_geometria(_campo_do_item(it, "observations", ""))
        if selo == "confirmado":
            brancos += 1
        elif qtd > 0 and prova:
            # 🚫 Contado, NUNCA promovido. Ver o bloco de comentário acima.
            laranja_com_prova += 1
    return {
        "itens": n,
        "brancos": brancos,
        "laranjas": n - brancos,
        "zerados": zerados,
        "laranja_com_prova": laranja_com_prova,
        "branco_sem_prova": branco_sem_prova,
    }


# ══════════════════════════════════════════════════════════════════════════
#  NÚMERO QUE O PRÓPRIO MOTOR DIZ SER PARCIAL não pode levar selo BRANCO
# ══════════════════════════════════════════════════════════════════════════
# 🩸 05/09/2026. MEDIDO: 4 itens com selo ✓ MEDIDO cuja observação, na mesma
# linha, diz que o número é um pedaço:
#
#   "comprimento total do layer SAN = 1,42 m. Valor provavelmente parcial"
#   "layer 'A-DUTO-E' = 3,93 m. Trecho curto — provável trecho parcial"
#   "1 ocorrência listada: 9.71 m². Parcial — existem +229 pares não listados"
#
# A geometria FOI medida — por isso o `selos_sem_geometria` os absolve, e com
# razão. O defeito é outro: mediu-se um PEDAÇO e carimbou-se como se fosse o
# item inteiro. O cliente vê 1,42 m de esgoto num prédio e um selo de confiança.
# Regra dura nº1: "medido" quer dizer que a medição é DO ITEM.
#
# 🚫 SÓ REBAIXA. Não corrige o número (regra nº3) — corrigir seria inventar o
# resto que ninguém mediu. E nunca promove nada.
#
# 🪤 A palavra "parcial" sozinha NÃO serve: "planta parcial do 2º pavimento"
# fala do DESENHO, não da medição. Por isso a janela de contexto antes da
# palavra — é a diferença entre guarda e ruído, e alarme com ruído a gente
# desliga em duas semanas.
# 🩸 A 1ª VERSÃO DESTE GUARDA TINHA 80% DE PRECISÃO E EU SÓ VI MEDINDO.
# Ela casava "parcial" e descontava quando vinha depois de palavra de desenho
# ("planta parcial"). Rodei nos 6 brancos reais que contêm a palavra: acertou 4,
# errou 1 — o job `66ebe2d9` diz "(comprimentos PARCIAIS em cm)" falando das
# BARRAS INDIVIDUAIS de uma tabela de aço, não do total entregue. Rebaixar o
# selo de um item legítimo é o custo que [[feedback_alarme_sem_controle_20260826]]
# descreve: o alarme perde crédito e alguém o desliga.
#
# 🔑 Invertido para lista POSITIVA: exige frase que afirme que o VALOR ENTREGUE
# é um pedaço. Falha pra menos (deixa passar redação nova) e nunca pra mais —
# que é o lado certo de errar quando se mexe no selo do cliente.
_FRASES_DE_VALOR_PARCIAL = (
    _re.compile(r"valor\s+(?:\w+\s+){0,2}parcia(?:l|is)", _re.IGNORECASE),
    _re.compile(r"trecho\s+parcia(?:l|is)", _re.IGNORECASE),
    _re.compile(r"quantidade\s+(?:\w+\s+){0,2}parcia(?:l|is)", _re.IGNORECASE),
    _re.compile(r"medi[çc][ãa]o\s+parcia(?:l|is)", _re.IGNORECASE),
    # "1 ocorrência listada: 9,71 m². Parcial — existem +229 pares NÃO LISTADOS"
    _re.compile(r"n[ãa]o\s+list", _re.IGNORECASE),
    _re.compile(r"sem\s+list(?:ar|agem)", _re.IGNORECASE),
)


def numero_declarado_parcial(observacao):
    """A observação admite que a quantidade entregue cobre só PARTE do item?

    Duas famílias, ambas escritas pelo próprio motor:
      · "Valor provavelmente parcial", "trecho parcial" → mediu um pedaço;
      · "+229 pares não listados"                       → somou o que coube.

    🚫 NÃO casa "planta parcial" nem "comprimentos parciais em cm": a primeira
    fala do desenho, a segunda das peças de uma tabela. Nenhuma das duas é
    confissão sobre o número entregue.
    """
    obs = str(observacao or "")
    if not obs:
        return False
    return any(rx.search(obs) for rx in _FRASES_DE_VALOR_PARCIAL)


# ── O NÚMERO QUE A PRÓPRIA LINHA ACHA PEQUENO DEMAIS (06/12/2026) ──────────
# 🩸 Uma escola com 29 portas saiu com "Soleira 0,12 ml" e ✓ MEDIDO, e a nota
# da mesma linha dizia "Valor muito pequeno — provável que apenas 1 soleira foi
# desenhada". Quem deu o selo foi a IA; a dúvida que ela escreveu só era
# conferida na porta de promoção (`ressalva_do_numero`), nunca na linha que já
# chega com selo. O aviso de escala suspeita segurava tudo como estimado e
# escondia o furo: apareceu no 1º projeto com a unidade confirmada.
# 📏 Medido antes de escrever (linhas de m/m² com selo, clientes, desde 28/09):
# 8 em 490, em 4 de 73 projetos — eletroduto de 0,27 m, 0,83 m, 0,90 m.
# 🪤 Lista POSITIVA e ESTREITA de propósito, como a do parcial: a lista inteira
# do `ressalva_do_numero` pegaria 63 linhas com selo e a maioria é garantia
# ("já deduzida a dupla contagem", "bordas não duplicadas", a nota da linha
# que a deduplicação manteve). Aqui só entra a linha que diz que O VALOR é
# pequeno.
_FRASES_DE_VALOR_PEQUENO_DEMAIS = (
    _re.compile(r"valor\s+(?:muito\s+)?(?:pequeno|baixo|reduzido)", _re.IGNORECASE),
    _re.compile(r"(?:comprimento|quantidade|metragem|[áa]rea)\s+muito\s+"
                r"(?:reduzid[oa]|pequen[oa]|curt[oa]|baix[oa])", _re.IGNORECASE),
)
#: "o valor não é pequeno", "sem valor baixo": negada, é garantia.
_RE_NEGA_O_VALOR_PEQUENO = _re.compile(
    r"\b(?:n[ãa]o|sem|nenhum\w*)\b[^.;|]{0,15}$", _re.IGNORECASE)


def numero_declarado_pequeno_demais(observacao, unidade) -> str:
    """O trecho em que a observação diz que o VALOR é pequeno demais ('' se não diz).

    🚫 Não casa "trecho curto", "peça pequena" nem "área pequena do banheiro":
    essas falam da peça ou do ambiente. Só a frase sobre o número entregue.
    🪤 Só linha de MEDIDA (m, ml, m²). Em contagem a frase fala da peça, não do
    número: "Porta veneziana: 1 un. Dimensão ~0,34×0,25 m (área muito pequena —
    confirmar o bbox)" duvida do tamanho do bloco, e a porta é 1 mesmo. Das 13
    linhas com selo que a frase pegava desde 28/09, era a única de contagem.
    """
    if str(unidade or "").strip().lower() not in _PROVA_POR_UNIDADE:
        return ""
    obs = str(observacao or "")
    for rx in _FRASES_DE_VALOR_PEQUENO_DEMAIS:
        for m in rx.finditer(obs):
            if not _RE_NEGA_O_VALOR_PEQUENO.search(obs[:m.start()]):
                return m.group(0)
    return ""


# ── O AVISO DE LEITURA CORTADA (uma frase só) ──────────────────────────────

def aviso_de_leitura_cortada(nome_prancha, n_itens_lidos=None):
    """A frase ÚNICA pra "a resposta da IA foi cortada no teto".

    🩸 09/09/2026 — POR QUE ISTO VIROU FUNÇÃO. A mesma decisão tinha DUAS
    cópias vivas e só uma foi consertada:

        DXF/DWG (consertada em 24/08) → "Reprocessar normalmente NÃO resolve…"
        PDF     (esquecida)           → "Reprocessar pode completar."

    🚨 O conselho velho CUSTA DINHEIRO ao cliente: ele gasta o reprocesso à toa,
    porque o corte vem da DENSIDADE da prancha, não de uma falha passageira —
    reprocessar corta no mesmo lugar. Foi por isso que a frase foi aposentada em
    24/08; ela só não foi aposentada nos dois lugares.

    🪤 E as DUAS redes de segurança erraram pelo MESMO motivo: procuravam a
    variante LONGA ("Reprocessar pode completar **a planilha**.") enquanto o
    caminho do PDF produzia a CURTA. O saneador do merge não casava, e o guarda
    ancorava no texto do DXF — verde desde sempre com o defeito aberto.

    🔑 Agora os dois caminhos CHAMAM daqui. Divergir exige apagar a chamada, e
    há guarda pra isso.
    """
    nome = str(nome_prancha or "esta prancha").strip() or "esta prancha"
    if n_itens_lidos:
        _quanto = (" (li %d itens; os que vieram estão certos, mas faltam "
                   "itens do final)" % int(n_itens_lidos))
    else:
        _quanto = " (os itens que vieram estão certos, mas pode faltar item do final)"
    return (
        "A leitura da prancha '%s' ficou INCOMPLETA: ela tem itens demais para "
        "uma leitura só, e a IA foi cortada no meio da lista%s. Reprocessar "
        "normalmente NÃO resolve — o corte vem da densidade da prancha, não de "
        "uma falha passageira. Para ter a prancha inteira, exporte-a em partes "
        "(por exemplo um pavimento ou uma disciplina por arquivo) e reenvie, ou "
        "fale com a gente que a gente divide aqui." % (nome, _quanto))


# ── A MESCLAGEM DO `project_data` QUE A IA DEVOLVE (uma só) ────────────────

def departamentos_no_formato_do_modelo(bruto):
    """A lista de departamentos no formato que `ProjectData` declara.

    🩸 19/09/2026 — a planilha de um cliente MORREU por causa disto. O motor
    tinha acabado de ler 2 pranchas, 139 itens, 16 medidos, 25 minutos de
    máquina; ao escrever a CAPA, `dept.get('name')` estourou
    `AttributeError: 'str' object has no attribute 'get'`, o job virou `error`
    e o cliente recebeu um e-mail pedindo pra TROCAR O ARQUIVO — por um defeito
    que era nosso. Nada disso tinha a ver com o desenho dele.

    A causa: `models.py` declara `departments: list[dict]`, o prompt pede
    objetos com `name`/`positions`, e a mesclagem copiava o que a IA mandasse.
    Naquele job a IA devolveu uma lista de STRINGS. O tipo declarado não é
    contrato enquanto ninguém o aplica na porta de entrada.

    🔑 Aqui é a porta: o que entra sai no formato do modelo, e o resto do
    sistema pode confiar. Cada item vira `{"name": ..., "positions": int}`;
    string vira o nome; o que não dá pra entender é descartado em vez de
    virar uma linha `None` na capa.
    """
    if isinstance(bruto, (str, bytes)) or not isinstance(bruto, (list, tuple)):
        bruto = [bruto]
    saida = []
    for item in bruto:
        if isinstance(item, dict):
            nome = str(item.get("name") or item.get("nome") or "").strip()
            # Sinônimos porque a IA já devolveu cada um deles: o prompt pede
            # `positions`, e normalizar sem aceitá-los jogaria fora o número
            # que ela mandou — o oposto do que esta função existe pra fazer.
            _p = next((item[k] for k in ("positions", "posicoes", "n", "qtd",
                                         "quantidade") if item.get(k) is not None), 0)
            try:
                postos = int(float(_p))
            except (TypeError, ValueError):
                postos = 0
        else:
            nome, postos = str(item or "").strip(), 0
        if nome:
            saida.append({"name": nome, "positions": postos})
    return saida


# 🩸 31/10/2026 (job a33ec785): o prompt não diz o nome do campo e a IA escreve a
# área construída como quer. `area_total_construida: 447.61` caía fora do
# `pd.get("total_area")`, e o cliente lia "não encontramos a área" com 93 de 93
# linhas em m² vazias. 🔒 Lista branca: terreno, lote, projeção e cobertura são
# outras áreas, e `total_area_measured` é eco da nossa medição, não leitura.
_AREA_CONSTRUIDA_EM_OUTRO_NOME = (
    "area_total_construida", "total_area_construida", "area_construida",
    "area_total_construcao", "total_built_area", "total_area_built",
    "total_construction_area", "built_area", "total_area_residencia",
)


def area_em_campo_vizinho(pd, sf=None):
    """(campo, valor) da área construída que veio com outro nome, ou None.

    `total_area` preenchido manda: aí não há o que resgatar."""
    if not isinstance(pd, dict) or pd.get("total_area"):
        return None
    _sf = sf or (lambda v: float(v or 0))
    for campo in _AREA_CONSTRUIDA_EM_OUTRO_NOME:
        try:
            valor = _sf(pd.get(campo))
        except Exception:
            continue
        if valor and valor > 0:
            return campo, valor
    return None


# 🩸 03/11/2026: o mesmo furo da área, na capa da planilha. O prompt do PDF não
# diz os nomes e o do DXF só pede `name`; nas 1.805 leituras guardadas com
# `project_data`, o nome veio só em campo vizinho em 893, o endereço em 216 e o
# arquiteto em 152, e a capa saía sem as três linhas.
# 🔒 Fora da lista: `client`/`owner`/`proprietario` (é o cliente final, não o
# arquiteto) e `author` (às vezes é o engenheiro, e a capa escreve "Arquitetura:").
_CAPA_EM_OUTRO_NOME = {
    "name": ("project_name", "nome", "obra", "nome_obra", "empreendimento", "project"),
    "address": ("endereco", "location", "local", "localizacao", "obra_localizacao"),
    "architect": ("arquiteto", "architects", "responsavel_arq", "responsavel_arquitetura"),
}
#: 🩸 05/11/2026: o NOME vizinho é muitas vezes o título da prancha que a IA
#: estava lendo — num PDF de várias páginas a capa diria "Projeto: Edifício
#: Residencial — Prancha de Implantação / Cobertura / Quadro de Esquadrias". O
#: endereço veio certo nos 4 jobs desde 03/11. Pedro: "Ligar só endereço e
#: arquiteto". O nome segue contado (etapa com liga=0), nunca vai pra capa.
CAPA_VIZINHA_SO_CONTA = frozenset({"name"})
_RE_CAPA_SEM_VALOR = _re.compile(
    r"^\W*(?:n[ãa]o\s+(?:indicad|informad|identificad|consta|especificad)\w*.*"
    r"|n/?a|null|none|desconhecid\w*|-+|—+)\W*$", _re.IGNORECASE)


def capa_em_campo_vizinho(pd, destino=None) -> dict:
    """{campo da capa: (campo lido, valor)} que veio com outro nome.

    Só o que falta: campo que a leitura já trouxe com o nome certo, ou que o
    `destino` já tem, fica de fora."""
    if not isinstance(pd, dict):
        return {}
    achados = {}
    for campo, vizinhos in _CAPA_EM_OUTRO_NOME.items():
        if str(pd.get(campo) or "").strip() or getattr(destino, campo, ""):
            continue
        for vizinho in vizinhos:
            valor = pd.get(vizinho)
            if isinstance(valor, list):
                valor = ", ".join(str(v).strip() for v in valor if isinstance(v, str) and v.strip())
            if not isinstance(valor, str):
                continue
            valor = " ".join(valor.split())[:240]
            if valor and not _RE_CAPA_SEM_VALOR.match(valor):
                achados[campo] = (vizinho, valor)
                break
    return achados


def mesclar_project_data(destino, pd, area_readings=None, reg_area=None,
                         origem="ia", sf=None):
    """Junta o `project_data` que a IA devolveu de UMA prancha no acumulado.

    🩸 09/09/2026 — POR QUE ISTO VIROU FUNÇÃO. A mesma mesclagem existia em
    DOIS laços vivos do `main.py` (DXF/DWG e PDF) e eles DIVERGIRAM:

        campo                        DXF      PDF
        áreas, name, new_rooms...    colhe    colhe
        workstations, departments    DESCARTA colhe
        warnings                     DESCARTA DESCARTA

    🚨 O `warnings` é o que doía. A IA DETECTA que falta a planta baixa pro
    quadro de especificações e escreve o aviso pedindo o arquivo que falta —
    e os dois laços jogavam fora. Quem colhia era a `analyze_all_sheets`, que
    era MORTA e foi apagada. O cliente recebia itens com "status não
    identificável" e NENHUMA linha dizendo o que enviar pra resolver.
    🪤 E o aparato inteiro existia dos dois lados: o prompt PEDE o aviso, o
    `models.py` tem o campo, o `spreadsheet.py` tem o bloco "⚠ AVISOS DO MOTOR"
    na capa, e o painel acende "precisa de complemento". Só o meio faltava.

    🪤 `workstations`/`departments`: o prompt do DXF PEDE os dois
    (main.py ~10180), o laço descartava, e a capa da planilha tem campo pra
    eles. O MESMO projeto saía com em PDF e sem em DWG.

    🔑 Uma função, os dois chamam. Divergir agora exige apagar a chamada, e há
    guarda pra isso.
    """
    if not isinstance(pd, dict):
        return destino
    _sf = sf or (lambda v: float(v or 0))

    if area_readings is not None:
        for campo in ("total_area", "layout_area", "no_intervention_area"):
            v = pd.get(campo)
            if not v:
                continue
            try:
                vf = _sf(v)
            except Exception:
                continue
            if vf and vf > 0:
                area_readings.setdefault(campo, []).append(vf)
                if reg_area:
                    try:
                        reg_area(origem, campo)
                    except Exception:
                        pass

    # texto que só vale se ainda não temos (o primeiro que vier manda)
    for campo in ("name", "address", "architect"):
        if pd.get(campo) and not getattr(destino, campo, ""):
            setattr(destino, campo, pd[campo])

    # listas: acumulam de todas as pranchas
    for campo in ("demolition_notes", "new_rooms", "kept_elements", "warnings"):
        v = pd.get(campo)
        if not v:
            continue
        atual = list(getattr(destino, campo, None) or [])
        try:
            atual.extend(v if isinstance(v, (list, tuple)) else [v])
        except TypeError:
            continue
        setattr(destino, campo, atual)

    if pd.get("workstations"):
        try:
            destino.workstations = int(float(
                str(pd["workstations"]).replace("un", "").strip()))
        except (TypeError, ValueError):
            pass
    if pd.get("departments"):
        destino.departments = departamentos_no_formato_do_modelo(pd["departments"])
    return destino


# ══════════════════════════════════════════════════════════════════════════
#  O QUE MEDIMOS NO PDF — dito ao cliente, sem atribuir a item nenhum
# ══════════════════════════════════════════════════════════════════════════
# 🩸 17/09/2026. Medido na janela 19/07–16/09: **34 de 34** projetos só-PDF
# saíram sem UMA linha marcada como medida (31 clientes). O cliente conclui
# "esse produto não mede o meu arquivo" — e em 19 desses 34 a gente MEDIU a
# geometria e provou a escala contra as cotas do próprio desenho.
#
# 🚫 A tentativa óbvia — marcar a linha como medida — foi REPROVADA em revisão
# adversarial no mesmo dia, e pelo mesmo furo que aposentou o promotor
# automático em 15/07: a prova disponível é "o número desta linha é igual ao
# total desta prancha", e como só existe UM total de área por prancha, QUALQUER
# linha que cite esse número casa. Demolição pegaria a área do piso novo.
#
# 🔑 A saída é dizer a verdade no nível em que ela é defensável: a PRANCHA.
# "Medimos 22 ambientes, 90,9 m²" é um fato sobre o desenho e não afirma nada
# sobre linha nenhuma da planilha. Impossível virar falso-medido, porque não
# rotula item.
#
# 🪤 O comprimento de parede fica FORA de propósito. Medido em 45 dias, o
# `walls_m` chega a 84× o perímetro mínimo da área (3.213 m num imóvel de
# 90 m²): é a soma de todo traço classificado como parede, as duas faces e
# provavelmente hachura. Mostrar isso ao cliente seria impressionar com um
# número que a gente sabe que está errado.

#: De onde veio a escala NÃO conferida por cota, pela `scale_src` da medição.
#: 🪤 As MESMAS palavras da 1ª coluna de `main._FONTE_DA_ESCALA` — aquela vai pro
#: prompt e pra observação da linha, esta pro e-mail. O guarda
#: `test_a_procedencia_do_email_e_a_mesma_do_motor` reprova se as duas divergirem
#: — fonte nova no motor sem frase aqui também reprova.
FONTE_DA_ESCALA_SEM_PROVA = {
    "carimbo": "do carimbo da prancha",
    "viewport": "da caixa de recorte do PDF",
    "cotas": "das cotas escritas na prancha (por votação)",
    "vista": "do rótulo escrito ao lado do próprio desenho",
    # 25/09: "ESCALA 1:N" escrito na folha, lido do texto (pdf_vector)
    "texto": "da escala escrita na própria folha",
}


def o_que_medimos_na_prancha(por_prancha, project_type: str = "") -> str:
    """Frase honesta sobre a medição do PDF, pro cliente. "" quando não há o que dizer.

    Entra só o que se defende: quantos ambientes e quantos m². A escala é dita
    com a PROCEDÊNCIA dela — conferida contra cota, ou lida de onde veio (a
    `scale_src`) sem conferência — porque as duas coisas valem coisas diferentes.

    🩸 22/09/2026 — jobs ee801b82 e f8d8e6d8 (os mesmos 7 PDFs de estrutura).
    Os dois e-mails abriram com "DE-X: 32 ambiente(s), 892,0 m², na escala 1:125
    lida do carimbo da prancha". Duas mentiras numa linha:
      · "ambiente" numa prancha ESTRUTURAL é qualquer face fechada que o leitor
        vetorial achou (tampa, abertura, contorno de laje) — o número não
        descreve nada que a cliente reconheça, e a planilha dela não usava;
      · a escala tinha vindo do RÓTULO da vista (`scale_src="vista"`), e esta
        frase dizia "carimbo" pra toda escala não conferida, sem olhar a fonte.
    🔑 Em projeto de estrutura o bloco não lista ambientes/m²; em qualquer
    projeto a procedência sai da `scale_src`. Fonte desconhecida é dita como
    desconhecida — nunca emprestada do carimbo.
    """
    if str(project_type or "").strip().lower() == "estrutura":
        return ""
    linhas = []
    for _k, r in sorted((por_prancha or {}).items(),
                        key=lambda kv: -(float((kv[1] or {}).get("rooms_m2") or 0))):
        try:
            m2 = float(r.get("rooms_m2") or 0)
            n = int(r.get("n_rooms") or 0)
        except (TypeError, ValueError):
            continue
        if m2 <= 0 or n <= 0:
            continue
        nome = str(r.get("arquivo") or "").strip() or "prancha"
        esc = r.get("scale")
        cotas = int(r.get("cotas_batem") or 0)
        if r.get("escala_validada") and cotas > 0 and esc:
            # 🪤 "bate com N cotas" é uma AFIRMAÇÃO DE CONCORDÂNCIA, não uma
            # garantia: a validação exige 2 pares e não confere o eixo. Dizer o
            # que foi conferido deixa o cliente julgar; dizer "escala provada"
            # prometeria mais do que a régua entrega.
            comoescala = (f"na escala 1:{esc}, que bate com {cotas} cota(s) "
                          f"escritas no próprio desenho")
        elif esc:
            _src = str(r.get("scale_src") or "").strip().lower()
            _fonte = FONTE_DA_ESCALA_SEM_PROVA.get(_src)
            if _src == "cotas":
                # "sem conferência contra cota" negaria a própria fonte: a
                # votação ACHOU a escala nas cotas; o que faltou foi o par
                # cota×elemento na vista principal.
                comoescala = (f"na escala 1:{esc} lida {_fonte}, sem par "
                              f"cota×elemento que a confirmasse")
            elif _fonte:
                comoescala = (f"na escala 1:{esc} lida {_fonte} "
                              f"(sem conferência contra cota)")
            else:
                comoescala = (f"na escala 1:{esc}, de origem não identificada "
                              f"(sem conferência contra cota)")
        else:
            comoescala = "sem escala confirmada"
        linhas.append(f"{nome}: {n} ambiente(s), {m2:.1f} m², {comoescala}.")
    if not linhas:
        return ""
    return "\n".join(linhas)


def porque_nada_saiu_medido_no_pdf() -> str:
    """A segunda metade da verdade: por que a medição acima não vira selo.

    🔑 Sem esta frase a primeira engana ao contrário — o cliente leria "mediram
    90 m²" e perguntaria por que a planilha está toda laranja.
    """
    return ("Nenhuma linha da planilha saiu marcada como MEDIDA. O motivo é "
            "honesto: a gente mede a geometria da prancha inteira, mas não "
            "consegue afirmar com segurança qual linha da planilha corresponde "
            "a qual pedaço dessa medição — e marcar por semelhança de número já "
            "nos fez atribuir a área do piso novo a uma linha de demolição. "
            "Enquanto não der pra provar a correspondência, a quantidade fica "
            "como estimativa pra você conferir. Com o desenho em DWG ou DXF a "
            "medição sai por item, com selo.")


def area_informada_mudaria_a_planilha(items, pdfvec_m2: float = 0.0) -> bool:
    """Se o cliente informar a área total no envio, ela vira número em alguma linha?

    🩸 22/09/2026 — job ee801b82. O e-mail disse "Se só existe o PDF, me diga a
    área total no upload" a quem tinha 1.116,3 m² de medição vetorial no job —
    e com medição a área digitada não entra em linha NENHUMA. Conselho que a
    própria régua recusa (a doença de 08/09, de novo, agora no e-mail).
    🔑 As mesmas duas travas de `_area_informada_alcancaria` (dentro de
    `_apply_area_honesty`): só piso/forro/laje em m², e só sem medição vetorial.
    Aquela fica local de propósito (fatia executada por testes); esta é a que o
    e-mail consulta. O aviso de projeto aplica as duas em lugares diferentes:
    a de superfície no próprio `_alcanca` (o guarda de 09/09 lê aquela
    expressão pela AST) e a da medição no `if _alcanca and _pv_alc <= 0`.
    🪤 São três cópias da mesma pergunta: o guarda
    `test_as_tres_reguas_da_area_informada_concordam` roda as três nos mesmos
    itens e reprova se uma responder diferente.
    """
    try:
        if float(pdfvec_m2 or 0) > 0:
            return False
    except (TypeError, ValueError):
        return False
    return any(
        (_campo_do_item(it, "unit", "") or "") in FLOOR_M2_UNITS
        and is_floor_surface_para_criar(_campo_do_item(it, "description", "") or "")
        for it in (items or []))


# O quadro de aço que o projetista pôs na prancha, como a IA o cita na
# observação. Mais largo que `_QUADRO_DE_ACO` (que absolve SELO e é estreito de
# propósito): aqui só se pergunta "a prancha trouxe o resumo?", pra texto.
_RX_RESUMO_DE_ACO = _re.compile(
    r"resumos?\s+(?:de\s+)?(?:a[çc]o|tela)"
    r"|quadros?\s*(?:/\s*resumos?\s*)?\s+de\s+(?:a[çc]o|ferr(?:o|os|agem|agens))"
    r"|listas?\s+de\s+ferros?",
    _re.IGNORECASE)
# "Não há quadro/resumo de aço nesta prancha" — a IA escreve isso em linha de
# aço por TAXA. Negação no mesmo trecho da frase, colada antes da citação
# (ancorada no fim: um "sem" solto lá atrás na frase não nega o quadro).
_RX_NEGA_O_RESUMO = _re.compile(
    r"(?:n[ãa]o\s+(?:h[áa]|tem|existe|consta|aparece|foi|veio|apresenta|traz"
    r"|possui|cont[ée]m|inclui|mostra)\b[^.;|]{0,24}"
    r"|\bsem\s+(?:o\s+|a\s+|um\s+|uma\s+)?"
    r"|\baus[êe]ncia\s+d[eoa]s?\s+|\bfalta(?:m)?\s+(?:o\s+|a\s+)?)$",
    _re.IGNORECASE)
# "Quadro de aço não encontrado nesta prancha" — a negação vem DEPOIS.
_RX_NEGA_DEPOIS = _re.compile(
    r"^[^.;|]{0,30}?(?:\bn[ãa]o\s+(?:foi\s+|est[áa]\s+|é\s+|era\s+)?"
    r"(?:encontrad|localizad|dispon[íi]ve|vis[íi]ve|leg[íi]ve|enviad|identificad"
    r"|inclu[íi]d|apresentad|lid|consta|h[áa])|\bausente|\binexistente)",
    _re.IGNORECASE)
# 🩸 22/09/2026 (revisão) — quem AFIRMA que o número saiu do quadro, no mesmo
# trecho da frase: "lido do", "copiado do", "extraído do", "fonte:",
# "confirmado no", "declarado no", "total explícito no", "a partir do",
# "conforme", "soma das". Citar o quadro não basta: "Verificar projeto
# estrutural e quadro de ferragens" é recomendação, não procedência.
_RX_RESUMO_AFIRMADO_ANTES = _re.compile(
    r"(?:\bfonte\b[^:.;|]{0,25}:"
    r"|\b(?:lid|copiad|extra[íi]d|transcrit|confirmad|declarad|expl[íi]cit|tirad"
    r"|obtid|retirad|derivad|basead)[oa]s?\b"
    r"|\ba\s+partir\s+d[oa]s?\b|\bconforme\b|\bde\s+acordo\s+com\b"
    r"|\bcom\s+base\s+n[oa]s?\b|\bsegundo\b|\bsoma\w*\s+d[oa]s?\b)"
    r"[^.;|]{0,60}$",
    _re.IGNORECASE)
_RX_RESUMO_AFIRMADO_DEPOIS = _re.compile(
    r"^[^.;|]{0,25}?\b(?:lid|copiad|extra[íi]d|transcrit)[oa]s?\b|^[^.;|]{0,25}?\btotaliza",
    _re.IGNORECASE)
# Peso que SAIU de uma taxa (regra nº3): nesse trecho o quadro citado não é a
# fonte do número, mesmo com "conforme" ao lado.
_RX_PESO_DA_TAXA_NO_TRECHO = _re.compile(
    r"\btaxa\b[^.;|]{0,60}?\b(?:adotad|aplicad|t[íi]pic)"
    r"|\bconsumo\s+t[íi]pic|\bpor\s+taxa\b"
    r"|\bestimad[oa]s?\s+(?:\w+\s+){0,2}?(?:por|pela)\s+taxa",
    _re.IGNORECASE)


def _citacao_do_resumo_afirma_a_fonte(obs: str, m) -> bool:
    """A citação `m` do quadro diz que o número VEIO dele (e não o nega)?"""
    _ini = max(0, m.start() - 90)
    antes = _re.split(r"[.;|]", obs[_ini:m.start()])[-1]
    depois = _re.split(r"[.;|]", obs[m.end():m.end() + 90])[0]
    if _RX_NEGA_O_RESUMO.search(antes) or _RX_NEGA_DEPOIS.search(depois):
        return False
    if _RX_PESO_DA_TAXA_NO_TRECHO.search(antes + m.group(0) + depois):
        return False
    return bool(_RX_RESUMO_AFIRMADO_ANTES.search(antes)
                or _RX_RESUMO_AFIRMADO_DEPOIS.search(depois))


def linhas_de_aco_do_resumo(items) -> int:
    """Quantas linhas de aço (kg, com número) a IA tirou do resumo de aço da prancha.

    🩸 22/09/2026 — job ee801b82 (estrutura, 7 PDFs). O aviso de topo disse
    "O peso de aço depende do quadro de ferros, que é outra prancha (ARM)" — e
    três das pranchas ENVIADAS traziam o RESUMO DE AÇO, lido em 7 linhas
    (582, 784,45, 1,27, 306, 432,2, 54,6 e 199 kg). A frase afirmava sobre o
    arquivo dela sem olhar o que a leitura achou.

    🪤 Conta só `quantity > 0`: a linha "o peso das sapatas está no RESUMO DE
    AÇO" com 0 kg cita o quadro e não tirou número dele. E a citação negada
    ("Não há quadro/resumo de aço") não conta — é a frase das linhas por taxa.

    🩸 22/09/2026 (revisão adversária) — a 1ª versão contava QUALQUER citação
    não negada. No job 08ba5752 (PDF lido como estrutura, zero quadro de aço)
    as 7 linhas diziam "Não há quadro de aço nestas pranchas. Taxa 100 kg/m³
    adotada [...]. Verificar projeto estrutural e quadro de ferragens": a 1ª
    citação era negada, a 2ª não — e 6 linhas de TAXA viravam "aço lido do
    resumo", trocando a frase verdadeira do ARM por uma falsa.
    🔑 Agora a citação só conta se o mesmo trecho da frase AFIRMA a
    procedência ("lido do", "fonte:", "extraído do", "confirmado no"...), não
    a nega antes nem depois, e não é trecho de peso por taxa.
    📏 Medido (90 d, sem avaliação, now() de testemunha 22/09 15:37): 148
    linhas kg > 0 citam quadro/resumo/lista, em 15 jobs. A régua antiga
    contava 130; esta conta 119. Saem 12 linhas: as 6 do 08ba5752 e as 2 do
    62c49fe6 (taxa, "não há quadro [...] verificar/revisar com quadro de
    ferragens"), a do 7f7ef56a ("conferir com quadro de ferragens quando
    disponível"), a estimativa por comprimento × massa do f8d8e6d8, e 3
    linhas de soma/diagnóstico em jobs que seguem com dezenas lidas do
    quadro. Entram 3: o PLURAL "Soma confirmada dos quadros de ferragens"
    do 7f7ef56a, que a régua antiga (só singular) não via.
    🪤 Por JOB, zeram só os dois que não tinham quadro nenhum (08ba5752 6→0,
    62c49fe6 2→0). 7f7ef56a vai de 1 pra 3 — a régua antiga contava ali a
    linha ERRADA (a recomendação) e perdia as três certas. Os outros 12
    seguem contando (42c354a1 63→60, 6e9649a7 11→10, f8d8e6d8 5→4,
    ee801b82 5→5).
    🩸 A 1ª medição desta revisão disse "130→116, e os TRÊS zeram": ela
    peneirou o acervo com a regex ANTIGA (sem plural), então mediu o alcance
    da régua nova pelo corte da velha e perdeu 3 linhas do 7f7ef56a.
    """
    n = 0
    for it in (items or []):
        try:
            if str(_campo_do_item(it, "unit", "") or "").strip().lower() != "kg":
                continue
            if float(_campo_do_item(it, "quantity", 0) or 0) <= 0:
                continue
            obs = str(_campo_do_item(it, "observations", "") or "")
            if any(_citacao_do_resumo_afirma_a_fonte(obs, m)
                   for m in _RX_RESUMO_DE_ACO.finditer(obs)):
                n += 1
        except (TypeError, ValueError):
            continue
    return n


# 🩸 26/09/2026 — job 32a27efc (muro de arrimo, 7 DXF de estrutura). O cliente
# informou pé-direito 7,32 m — a altura TOTAL do muro no ponto mais fundo — e a
# conta seção × pé-direito × contagem pôs 7,32 m em cada um dos 32 pilares
# 19×30, que no desenho têm de 1,00 a 6,77 m (média 3,84). Deu 13,35 m³ e
# 229,6 m² de fôrma, contra ≈ 7,0 m³ e ≈ 120 m² desenhados.
# 🔑 Em contenção cada pilar tem a altura do muro NAQUELE ponto: o pé-direito
# informado não é altura de pilar.
# 🪤 Sem "muro" sozinho: "muro de divisa" e "gradil sobre muros" são
# arquitetura. "Cortina" só de concreto/estaca: "cortina de vidro" é esquadria.
_RX_CONTENCAO = _re.compile(
    r"arrimo|conten[cç][aã]o|cortina\s+(?:de\s+)?(?:concreto|estacas?)|parede\s+diafragma")


def estrutura_de_contencao(textos) -> bool:
    """Algum dos textos fala de estrutura de CONTENÇÃO (muro de arrimo, cortina
    de concreto/estacas, parede diafragma)? Ignora acento e caixa.

    📏 26/09/2026, acervo de cliente: 6 jobs têm item de Estrutura que casa.
    Só 1 é contenção pura (o 32a27efc, o único com pé-direito informado); 4 são
    edificações que TÊM um muro de arrimo entre lajes, vigas e pilares
    (0745bfc3, 2933cc30, 4a564963, dbd8d03e); 1 é prédio e casa pela nota
    negada "NÃO inclui contenção" e por "cortina de concreto" (6c986633).
    🪤 Quem pergunta pelo JOB desliga a conta dos pilares do PRÉDIO também,
    se um desses informar pé-direito (linha zerada com o motivo, sem número
    errado). Estreitar é decisão pendente, não feita aqui.
    """
    if isinstance(textos, str):
        textos = [textos]     # 🪤 str também é iterável: seria letra por letra
    return any(_RX_CONTENCAO.search(_sem_acento(t).lower()) for t in (textos or []))


# ─────────────────────────────────────────────────────────────────────────────
# 🩸 18/09/2026 — O E-MAIL SE CONTRADIZIA EM DUAS LINHAS
#
# O e-mail de "planilha pronta" imprime o placar exato logo acima:
#     "✓ 7 medido(s) direto do CAD e ⚠ 30 pra você confirmar"
# e a frase seguinte dizia, para QUALQUER job de CAD com `medidos > 0`:
#     "medimos boa parte direto da geometria do desenho"
#
# A condição olhava só se havia ALGUM medido; o texto afirmava PROPORÇÃO.
# Medido no acervo em 18/09 (jobs de cliente concluídos com DWG/DXF que
# recebem a frase): 72 entregas, e em **63 delas menos da metade das linhas
# está medida** — 32 com menos de um quarto. A frase só é verdadeira em 9.
#
# 🔑 Regra dura nº1 é sobre não vender estimativa como medição. Dizer "boa
# parte" com 6,7% medido é a mesma mentira, em prosa, no canal que o cliente
# mais lê — e ainda por cima desmentida pelo número duas linhas acima.
#
# A régua mora aqui, fora do `main.py`, porque guarda tem que EXECUTAR a
# decisão, não ler o fonte dela.
# ─────────────────────────────────────────────────────────────────────────────

#: "Maior parte" quer dizer MAIS DA METADE — o corte não é gosto meu, é o
#: significado da palavra. Em metade exata a frase não ganha adjetivo: sai só
#: o número, que é verdadeiro em qualquer proporção.
_PISO_MAIOR_PARTE = 0.5


def frase_do_quanto_mediu(medidos, total):
    """Como dizer ao cliente o quanto foi medido, sem afirmar proporção falsa.

    Devolve o trecho de frase (texto puro, sem HTML) que descreve a medição.
    Sempre carrega os DOIS números — é o que torna a frase conferível contra o
    placar do próprio e-mail.

    🪤 Nunca chama de "maior parte" o que não PASSA de metade. Em metade exata,
    e abaixo dela, a frase não ganha adjetivo nenhum: diz o número e para.
    🪤 `total` zero ou inválido devolve texto vazio — quem chama decide o que
    fazer, e ninguém afirma nada sobre uma planilha que não existe.
    🪤 NÃO existe ramo para "mediu tudo". Cheguei a escrever um ("medimos todas
    as N") e fui medir antes de defendê-lo: em 101 jobs de CAD de cliente,
    **zero** saíram 100% medidos, e o máximo já visto foi 86,3%. Ramo que a
    produção nunca alcança é código morto com guarda decorativo em cima — o
    erro que a revisão de 18/09 já tinha me mostrado uma vez no mesmo dia.
    ⏭️ Se um dia isso acontecer, o placar do e-mail vai dizer "⚠ 0 pra você
    confirmar (em laranja)", que é a mesma contradição pelo avesso.
    """
    try:
        _m, _t = int(medidos), int(total)
    except (TypeError, ValueError):
        return ""
    if _t <= 0 or _m < 0:
        return ""
    _m = min(_m, _t)
    if _m == 0:
        return ""
    if (_m / float(_t)) > _PISO_MAIOR_PARTE:
        return (f"medimos a maior parte direto da geometria do desenho "
                f"({_m} de {_t} linhas, as em branco)")
    return (f"medimos {_m} de {_t} linhas direto da geometria do desenho "
            f"(as em branco)")


# ─────────────────────────────────────────────────────────────────────────────
#  O nome da prancha como o CLIENTE a enviou
# ─────────────────────────────────────────────────────────────────────────────
_SUFIXO_DO_CONVERSOR = _re.compile(r"_libredwg\.dxf(?=$|\s*\()", _re.IGNORECASE)


def nome_que_o_cliente_enviou(ref_sheet) -> str:
    """"planta_libredwg.dxf" → "planta.dwg": o nome que o cliente reconhece.

    🩸 18/09/2026. Quando o ODA recusa um .dwg, o plano B (libredwg) gera
    "<nome>_libredwg.dxf" e o motor gravava ESSE nome em `ref_sheet`. Medido
    no banco: **2.818 linhas de 43 contas** (26,7% das linhas de cliente) com
    um nome de arquivo que ninguém enviou — e o cliente que se cadastrou hoje
    tinha 77 de 77 assim. Pior: o aviso "você já mandou esse caderno" compara
    o nome ENVIADO com o gravado, e por isso era cego pra todos eles.

    🔑 A volta é DETERMINÍSTICA: só o nosso conversor cola "_libredwg", e só
    em DXF gerado a partir de um DWG. Então "X_libredwg.dxf" veio de "X.dwg",
    sempre. Conferido antes de escrever: das 5.010 linhas com o sufixo, 5.010
    o têm exatamente no fim do nome, 0 antes do "(hint da IA)", 0 com
    "_libredwg_min". Por isso a regex ancora no fim ou no " (".

    🔑 POR QUE LIMPAR NA SAÍDA e não no que se grava: `ref_sheet` é também a
    CHAVE que a tela manda de volta em `/api/sheet?ref=` e que o checkpoint
    usa; a busca já compara radicais (`_stem_da_prancha`), mas as 2.818 linhas
    gravadas só se consertam se a limpeza acontecer na exibição. Uma regra,
    aplicada onde o nome CHEGA ao cliente (planilha, tela, chat) e onde ele é
    COMPARADO (caderno repetido). Nada muda no banco.

    🚫 O que esta regra NÃO sabe: um .dwg que o ODA converteu SEM sufixo sai
    como "X.dxf", indistinguível de um DXF enviado pelo cliente — medido em
    18/09: 9 linhas, 1 job, 1 conta. Fica documentado, não consertado.

    🪤 A extensão volta em minúsculas ("planta.dwg") mesmo se o cliente mandou
    "PLANTA.DWG": o conversor preserva o radical, não a caixa da extensão.
    """
    s = str(ref_sheet or "")
    if not s:
        return ""
    return _SUFIXO_DO_CONVERSOR.sub(".dwg", s)


# ─────────────────────────────────────────────────────────────────────────────
#  O QUADRO DE QUANTITATIVOS IMPRESSO NA PRANCHA (22/09/2026)
# ─────────────────────────────────────────────────────────────────────────────
# 🩸 22/09/2026 — jobs ee801b82 e f8d8e6d8 (os mesmos 7 PDFs de estrutura,
# dois dias seguidos). A 1ª prancha traz um QUADRO DE QUANTITATIVOS impresso
# pelo projetista: concreto 4,90/3,80/13,20/3,90/1,00 m³ e fôrma
# 37,20/31,20/82,70/28,10/4,00 m². Duas leituras independentes da IA deram os
# mesmos dez números — e a honestidade de área zerou os dez nos dois dias,
# porque trata todo m²/m³ de PDF como chute. A planilha saiu com 0 m³ de
# concreto num projeto que DECLARA 26,8 m³.
# 🔑 O número do quadro não é medição nossa, e nunca vira branco/medido. Mas
# também não é chute: é a conta do projetista, copiada. Só que "a observação
# diz que copiou do quadro" é a PALAVRA da IA — ela escreve isso até em número
# que inventou. Por isso a preservação exige uma prova que não saia da mesma
# boca: o número escrito no TEXTO do PDF daquela prancha, ou a soma das linhas
# do quadro batendo com uma linha de TOTAL que a leitura diz ter LIDO (não
# somado).
#: Verbo de TRANSCRIÇÃO + "quadro/tabela de quantitativos" (ou "de
#: quantidades", "de volumes"). "Quadro de áreas" fica de fora de propósito: é
#: outra doença (a área do imóvel colada num item), com régua própria.
#: 📏 Medido em 22/09 (90 dias, sem avaliação, m²/m³/m fora do CAD): 30 linhas
#: em 5 jobs casam, 28 delas zeradas; fora deste caso, 8 zeradas em 2 jobs, e as
#: respostas da IA nesses jobs mostram quadros de verdade (memória de cálculo,
#: tabela de termo de referência, quadro de paginação de piso).
_RE_TRANSCRICAO_DE_QUADRO = _re.compile(
    r"\b(?:lid[oa]s?|extra[ií]d[oa]s?|transcrit[oa]s?|copiad[oa]s?|retirad[oa]s?"
    r"|obtid[oa]s?|conforme)\b[^.|;]{0,40}?"
    r"\b(?:quadros?|tabelas?)\s+(?:de\s+)?(?:resumo\s+de\s+)?"
    r"(?:quantitativ\w*|quantidades\b|volumes\b)",
    _re.IGNORECASE)
#: "não foi lido do quadro de quantitativos" é o CONTRÁRIO da afirmação.
_RE_NEGA_A_TRANSCRICAO = _re.compile(r"\bn[ãa]o\b[^.|;]{0,20}$", _re.IGNORECASE)
_RE_LINHA_DE_TOTAL = _re.compile(r"\b(?:sub)?tota(?:l|is)\b", _re.IGNORECASE)
_RE_TOKEN_NUMERICO = _re.compile(r"\d+(?:[.,]\d+)+")


def afirma_quadro_de_quantitativos(texto) -> bool:
    """A observação AFIRMA que o número foi copiado de um quadro de quantitativos?

    É a condição (a) — necessária, nunca suficiente: sozinha ela não preserva
    número nenhum (ver `veredito_do_quadro_impresso`)."""
    t = str(texto or "")
    for m in _RE_TRANSCRICAO_DE_QUADRO.finditer(t):
        if _RE_NEGA_A_TRANSCRICAO.search(t[max(0, m.start() - 25):m.start()]):
            continue
        return True
    return False


# ─────────────────────────────────────────────────────────────────────────────
#  A ÁREA QUE A PRÓPRIA IA DIZ TER ESTIMADO A OLHO (21/10/2026)
# ─────────────────────────────────────────────────────────────────────────────
# 🩸 20/10/2026 — projeto de paginação de piso (4 PDFs, só PDF). A planilha
# saiu com 280, 180, 120, 85, 55 m² de porcelanato e carpete, e a observação
# de cada linha dizia "Área estimada proporcionalmente" ou "Área estimada por
# leitura visual do polígono do ambiente". A honestidade de área PRESERVOU os
# números: o ramo "cabe na geometria" só confere se o número não passa de
# 1,3× a área medida da maior prancha — e uma das pranchas "mediu" 5.588 m²
# com escala 1:1000 tirada da caixa de recorte. Regra dura nº1: nunca estimar.
# 🔑 Não é a régua do teto que separa: é a CONFISSÃO. Quando a própria leitura
# escreve que a ÁREA foi estimada a olho ou por proporção, o número não tem
# fonte nenhuma, e caber na geometria não o transforma em dado.
# 📏 120 dias (projetos de cliente): 515 linhas preservadas por "cabe na
# geometria" em 20 projetos; 26 delas, em 6 projetos (618 m²), confessam o
# chute. Precisão lida linha a linha: 25 de 26 — a que sobra fala da COR
# ("piso de tom bege identificado visualmente"), e é por isso que a régua exige
# a palavra ÁREA (ou "estimativa visual/baseada na leitura visual").
#: As formas que a leitura escreveu de verdade (120 dias): "Área estimada
#: visualmente", "por/pela leitura visual (do polígono)", "proporcionalmente
#: (para os ambientes marcados)", "com base na leitura proporcional / na
#: composição visual da planta", "pela extensão visual dos boxes",
#: "Estimativa visual da área…", "Estimativa baseada na leitura visual…".
#: 🪤 A janela não atravessa ponto, barra nem ponto e vírgula: "piso …
#: identificado visualmente. Área estimada para ambientes secos" NÃO confessa.
#: 🩸 24/10: "Proporção estimada: 36/(36+16) × 186,87 = 129,3 m²" — a área de
#: uma hachura repartida entre dois pisos pela CONTAGEM de hachuras de cada
#: padrão (a de cada um estava medida) — e "2,94 m² ÷ proporção estimada
#: ~1,5m×1,96m" (perímetro de uma área com proporção suposta). Não diz "área
#: estimada", e passava. 📏 120 dias: "proporção estimada/aproximada" em 5
#: linhas de m², as 5 chute (1 de cliente, já zerada; 4 de avaliação).
_RE_AREA_ESTIMADA_A_OLHO = _re.compile(
    r"\b[áa]rea\b[^.|;]{0,40}?\b(?:estimad[ao]s?|calculad[ao]s?|aproximad[ao]s?)\b"
    r"[^.|;]{0,60}?(?:\bvisualmente\b"
    r"|\b(?:leitura|composi[çc][ãa]o|extens[ãa]o|inspe[çc][ãa]o|an[áa]lise)\s+"
    r"(?:visual|proporcional)\b"
    r"|\bproporcionalmente\b|\ba\s+olho\b|\bpor\s+propor[çc][ãa]o\b)"
    r"|\bestimativa\s+visual\s+d[ao]s?\s+[áa]rea"
    r"|\bestimativa\s+baseada\s+n[ao]\s+leitura\s+visual\b"
    r"|\bpropor[çc][ãa]o\s+(?:estimad|aproximad)[ao]\b",
    _re.IGNORECASE)
#: "não é estimativa visual" é o CONTRÁRIO da confissão.
_RE_NEGA_A_OLHO = _re.compile(r"\bn[ãa]o\b[^.|;]{0,15}$", _re.IGNORECASE)


def confessa_area_a_olho(observacao) -> bool:
    """A observação diz que a ÁREA desta linha foi estimada a olho/por proporção?

    Só lê o texto — não decide nada. Quem decide é a honestidade de área, e só
    com a chave AREA_A_OLHO_NAO_PRESERVA=1."""
    t = str(observacao or "")
    for m in _RE_AREA_ESTIMADA_A_OLHO.finditer(t):
        if _RE_NEGA_A_OLHO.search(t[max(0, m.start() - 20):m.start()]):
            continue
        return True
    return False


# ── "ÁREA ESTIMADA" SEM BASE MEDIDA (25/10/2026) ────────────────────────────
# 🩸 Avaliação ev4ed8f6 (AREA_A_OLHO ligada): dos chutes do 66e0811e passaram
# "Porcelanato … 120 m² — área estimada; confirmar delimitação" e "… 80 m² —
# Área estimada para ambientes com este revestimento". A régua de cima pede
# visual/proporcional/a olho; aqui a leitura escreveu só "área estimada".
# 📏 120 dias, preservadas pelo "cabe na geometria" em projetos de cliente: 118
# linhas com "área estimada" que a régua de cima não pega. Metade cita a BASE
# medida ("igual à área de piso medida (61,5 m²)", "com base nos ambientes
# medidos geometricamente (117,8 m²)", "a partir das cotas lidas") — conta sobre
# medição, fica. A outra metade não cita base nenhuma: 68 linhas em 14 projetos
# (1.732 m²) — "plateia do auditório", "região cinza", "≈ 12 m × 5 m", "por
# analogia", "por simetria", "ambientes com indicação ②". Lidas 22 dessas, ~18
# chute e 3–4 derivado razoável que não citou a base com as palavras abaixo: o
# erro vai pro lado seguro (a linha fica em branco, regra nº1).
# 🔑 Lê só o TEXTO DA LEITURA: a frase que a própria honestidade escreve
# ("Quantidade atribuída pela IA… que medimos nas pranchas") tem "medida" e
# "geometria" e faria toda linha parecer ter base.
_RE_AREA_ESTIMADA_SOZINHA = _re.compile(
    r"\b[áa]rea\b[^.|;]{0,40}?\bestimad[ao]s?\b", _re.IGNORECASE)
_RE_BASE_MEDIDA_CITADA = _re.compile(
    r"medid|\bcotas?\b|vetoria|geom[ée]tric|\bigual\s+[àa]|\bmesma\s+(?:[áa]rea|proje)"
    r"|r[óo]tulo|quadro\s+de\s+[áa]reas|tabela\s+de\s+ambientes|=\s*[0-9]",
    _re.IGNORECASE)
_MARCA_DA_HONESTIDADE = "Quantidade atribuída pela IA a esta linha"


def confessa_area_estimada_sem_base(observacao) -> bool:
    """A leitura diz "área estimada" e NÃO cita nenhuma base medida pra ela?
    Só lê — quem decide é a honestidade, com AREA_ESTIMADA_SEM_BASE_NAO_PRESERVA=1."""
    t = str(observacao or "").split(_MARCA_DA_HONESTIDADE, 1)[0]
    if _RE_BASE_MEDIDA_CITADA.search(t):
        return False
    for m in _RE_AREA_ESTIMADA_SOZINHA.finditer(t):
        if _RE_NEGA_A_OLHO.search(t[max(0, m.start() - 20):m.start()]):
            continue
        return True
    return False


# 🔬 25/10/2026 — EM SOMBRA. As duas réguas acima só pegam o chute que a IA
# CONFESSA. Medido em 120 dias (preservadas pelo "cabe na geometria", clientes):
# 70 linhas / 19 projetos / 4.143 m² nem confessam nem citam base — à mão, 51
# chute ("Confirmar ambientes com indicação ⑤", "2 lavabos × ~3 m²") e 19 com
# base escrita de outro jeito ("9,61 + 9,25 + …", "Área declarada na planta").
# 🪤 Testada em linhas que eu não tinha lido (avaliações), a 1ª versão acertou
# 16 de 22 (73%): "Somatório das áreas: 9,61 + …" e "Prismas: 4,72 + 3,30 …"
# eram base. Por isso NÃO tira número: o motor só anota o que tiraria
# (`motor:sombra-area-sem-base`), e a chave AREA_SEM_BASE_NAO_PRESERVA nasce 0.
_RE_BASE_DA_AREA_LARGA = _re.compile(
    _RE_BASE_MEDIDA_CITADA.pattern
    + r"|declarad|indicad[ao]s?\s+na\s+(?:planta|prancha)|expl[íi]cit|anotad"
    r"|\blid[ao]s?\s+(?:d[ao]s?\b|diretamente|no\s+texto)|\bsoma(?:t[óo]rio|m)?\b"
    r"|extra[íi]d|quadro\s+de\s+quantitativ|correspondente\s+a"
    r"|\d+[,.]\d+\s*(?:m²|m2)?\s*\+\s*~?\d|=\s*[áa]rea|[áa]rea\s+total\s+d[eoa]s?\b"
    # número com 2 casas em m², sem "~" na frente ("OFICINA 493.85m²", "4,40 m²")
    r"|(?:^|[^~\d,.])\d+[,.]\d{2}\s*m(?:²|2)",
    _re.IGNORECASE)
#: frases NOSSAS que, lidas como base, salvariam o chute: as que dizem "medido"
#: negando ("Estimativa: lido de PDF, não medido em geometria", "Área NÃO
#: medida") e os avisos que falam em somar ("⚠ Este serviço aparece em 4
#: pranchas … que somam", "Fundido de 5 entradas com a mesma quantidade")
_RE_NOSSA_PROCEDENCIA = _re.compile(
    r"Estimativa:\s*lido\s+de\s+PDF[^|]*|n[ãa]o\s+medid\w*"
    r"|⚠\s*Este\s+servi[çc]o\s+aparece[^|]*|Fundido\s+de\s+\d+\s+entradas[^|]*",
    _re.IGNORECASE)
#: 🔬 26/10 — "Área estimada. Confirmar com quadro de áreas." A palavra de base
#: está num PEDIDO de conferência, não na fonte do número. Medido em 120 dias:
#: 9 linhas / 4 projetos / 398 m² poupadas só por isso (umas 6 chute claro).
_RE_PEDIDO_DE_CONFERENCIA = _re.compile(
    r"\b(?:confirmar|conferir|verificar|validar)\b[^.|;]*", _re.IGNORECASE)


def area_sem_base_citada(observacao) -> bool:
    """A observação da linha de área não cita DE ONDE veio o número?

    Base = conta, área lida/declarada/anotada na planta, soma de ambientes,
    "igual à" outra área, medição. Lê só o texto da leitura (corta a nossa
    frase da honestidade, as nossas frases de procedência e os pedidos de
    conferência — "confirmar com quadro de áreas" não é de onde veio)."""
    t = str(observacao or "").split(_MARCA_DA_HONESTIDADE, 1)[0]
    t = _RE_NOSSA_PROCEDENCIA.sub(" ", t)
    t = _RE_PEDIDO_DE_CONFERENCIA.sub(" ", t)
    return not _RE_BASE_DA_AREA_LARGA.search(t)


def e_linha_de_total(descricao) -> bool:
    """A linha se apresenta como TOTAL ("TOTAL GERAL", "— total", "subtotal")?"""
    return bool(_RE_LINHA_DE_TOTAL.search(str(descricao or "")))


def _decimal_do_token(tok):
    """'1.234,56' → 1234.56 · '4,90' → 4.9 · '37.20' → 37.2 · o resto → None.

    🪤 Só número COM parte decimal escrita. Inteiro ("4", "215") aparece aos
    montes numa prancha (cota, número de barra, nível) e casaria por acaso; e
    "1.234" com três casas é ambíguo (milhar pt-BR ou decimal) — fica de fora.
    """
    if "," in tok:
        if tok.count(",") != 1:
            return None
        inteiro, dec = tok.split(",")
        if "." in inteiro and not _re.fullmatch(r"\d{1,3}(?:\.\d{3})+", inteiro):
            return None
        try:
            return float(inteiro.replace(".", "") + "." + dec)
        except ValueError:
            return None
    if tok.count(".") == 1 and len(tok.split(".")[1]) != 3:
        try:
            return float(tok)
        except ValueError:
            return None
    return None


def numeros_decimais_do_texto(texto) -> frozenset:
    """Os números decimais escritos no texto de uma prancha, em CENTÉSIMOS.

    Centésimo inteiro, e não float, pra "4,90" e 4.9 serem a mesma coisa sem
    comparação de ponto flutuante. É o que viaja do laço de páginas (onde o
    texto existe) até a honestidade de área (onde o texto já foi apagado)."""
    out = set()
    for tok in _RE_TOKEN_NUMERICO.findall(str(texto or "")):
        v = _decimal_do_token(tok)
        if v is not None and v > 0:
            out.add(int(round(v * 100)))
    return frozenset(out)


def _familia_da_unidade(u):
    u = (u or "").strip().lower()
    if u in ("m³", "m3"):
        return "m3"
    if u in FLOOR_M2_UNITS:
        return "m2"
    if u in ("m", "ml", "mts"):
        return "m"
    return u


def veredito_do_quadro_impresso(linhas, numeros_por_prancha=None):
    """Decide, linha a linha, o que fazer com número de quadro de quantitativos.

    `linhas`: lista de dicts com `arquivo` (nome minúsculo, chave da prancha),
    `pagina` (int ou None), `prancha` (nome pra frase), `unidade`,
    `quantidade`, `texto` (observação) e `descricao`.
    `numeros_por_prancha`: {(arquivo, pagina): frozenset de centésimos} — o que
    `numeros_decimais_do_texto` achou no texto do PDF de cada prancha.

    Devolve uma lista do mesmo tamanho, com `None` (linha fora da régua) ou
    `(tipo, info)`:
      · "texto"     — (a) + o número está no texto do PDF da prancha: preserva;
      · "total"     — (a) + as linhas do quadro somam um TOTAL LIDO (±1%): preserva;
      · "sem_prova" — (a) sem prova: continua zerada, e a frase diz o número;
      · "e_o_total" — a linha É o total das outras: zerada, pra não contar em dobro.
        `info` traz `soma`, `parcelas`, `bate`, `parcelas_com_numero` (quantas
        das linhas que ele resume ficaram com número) e, quando só o NÚMERO
        diz que é total (a descrição não diz), `pela_soma`.

    🪤 Duas travas contra o acaso, porque prancha tem número pra todo lado:
      1. prova por texto só vale se o quadro APARECE no texto — pelo menos dois
         números distintos das linhas (a) daquela prancha estão lá. Um "1,00"
         solto casa em qualquer desenho;
      2. o TOTAL só prova as parcelas quando a própria linha do total diz que
         foi LIDO do quadro e não é uma soma. No ee801b82 o "TOTAL GERAL" era a
         conta da própria IA ("Soma dos valores do quadro: 4,90 + 3,80 + …") —
         conta de chegada, prova nenhuma.
    """
    # a chave do item sai do `ref_sheet` em minúsculas; a do mapa também tem que sair
    nums = {(str(a or "").strip().lower(), p): v
            for (a, p), v in dict(numeros_por_prancha or {}).items()}
    n = len(linhas)
    out = [None] * n

    def _q(l):
        try:
            return float(l.get("quantidade") or 0)
        except (TypeError, ValueError):
            return 0.0

    def _nums_da(l):
        arq = l.get("arquivo") or ""
        if not arq:
            return None
        pg = l.get("pagina")
        if pg is not None:
            return nums.get((arq, int(pg)))
        # sem página no `ref_sheet`: só vale se o arquivo tem UMA página lida
        cands = [v for (a, _p), v in nums.items() if a == arq]
        return cands[0] if len(cands) == 1 else None

    chave = [((l.get("arquivo") or ""), l.get("pagina")) for l in linhas]
    fam = [_familia_da_unidade(l.get("unidade")) for l in linhas]
    qs = [_q(l) for l in linhas]
    afirma = [afirma_quadro_de_quantitativos(l.get("texto"))
              or afirma_quadro_de_quantitativos(l.get("descricao")) for l in linhas]
    total = [e_linha_de_total(l.get("descricao")) for l in linhas]

    # ── o TOTAL: a linha que resume as outras linhas (a) do mesmo quadro ──
    # 🪤 Erra PRA MENOS, de propósito. Linha que se diz total/subtotal, com
    # parcelas no quadro, NUNCA fica com número (bata a soma ou não); e linha
    # que é igual à soma de TODAS as outras do quadro também é total, diga o
    # que disser — senão parcelas descritas como "volume total da estrutura 3"
    # esconderiam o TOTAL GERAL e a planilha contaria em dobro.
    e_o_total = {}
    #: quem cada TOTAL resume — pra dizer, no fim, se alguma parcela ficou com número
    resume = {}
    provada_pelo_total = {}
    grupos = {}
    for i in range(n):
        if (afirma[i] or total[i]) and qs[i] > 0 and chave[i][0]:
            grupos.setdefault((chave[i], fam[i]), []).append(i)
    for membros in grupos.values():
        for i in membros:
            outras = [j for j in membros if j != i and afirma[j]]
            parc = [j for j in outras if not total[j]]
            if total[i] and len(parc) >= 2:
                soma = sum(qs[j] for j in parc)
                bate = abs(soma - qs[i]) <= 0.01 * qs[i]
                e_o_total[i] = {"soma": soma, "parcelas": len(parc), "bate": bate}
                resume[i] = parc
                if (bate and afirma[i]
                        and not a_fonte_declarada_e_uma_soma(linhas[i].get("texto"))):
                    for j in parc:
                        provada_pelo_total[j] = qs[i]
            elif (total[i] and len(parc) == 1
                  and abs(qs[parc[0]] - qs[i]) <= 0.01 * qs[i]):
                # total de UMA linha só é a mesma linha duas vezes — e não prova
                # nada (é o mesmo número)
                e_o_total[i] = {"soma": qs[parc[0]], "parcelas": 1, "bate": True}
                resume[i] = parc
            elif len(outras) >= 2:
                soma = sum(qs[j] for j in outras)
                if abs(soma - qs[i]) <= 0.01 * qs[i]:
                    # 🪤 22/09 (revisão): aqui a linha NÃO se diz total — é o
                    # NÚMERO que manda. Uma parcela legítima igual à soma das
                    # outras cai aqui também, então a frase tem que perguntar,
                    # não afirmar (`pela_soma`).
                    e_o_total[i] = {"soma": soma, "parcelas": len(outras), "bate": True,
                                    "pela_soma": True}
                    resume[i] = outras

    # ── o quadro aparece no texto do PDF? (trava 1) ──
    achados = {}
    for i in range(n):
        if not afirma[i] or qs[i] <= 0:
            continue
        _ns = _nums_da(linhas[i])
        if _ns and int(round(qs[i] * 100)) in _ns:
            achados.setdefault(chave[i], set()).add(int(round(qs[i] * 100)))

    for i in range(n):
        if i in e_o_total:
            out[i] = ("e_o_total", e_o_total[i])
            continue
        if not afirma[i] or qs[i] <= 0:
            continue
        _ns = _nums_da(linhas[i])
        _c = int(round(qs[i] * 100))
        if _ns and _c in _ns and len(achados.get(chave[i], ())) >= 2:
            out[i] = ("texto", {})
        elif i in provada_pelo_total:
            out[i] = ("total", {"total": provada_pelo_total[i]})
        else:
            out[i] = ("sem_prova", {})
    # 🩸 22/09 (revisão): sem prova, as parcelas ficam em branco JUNTO com o
    # total — e aí "fica em branco pra não contar duas vezes" era falso: não
    # conta nem uma. A frase do total precisa saber se alguma parcela ficou.
    for i, parc in resume.items():
        e_o_total[i]["parcelas_com_numero"] = sum(
            1 for j in parc if out[j] and out[j][0] in ("texto", "total"))
    return out


# ─────────────────────────────────────────────────────────────────────────────
#  NÚMERO ESCRITO NA PRANCHA, AO LADO DO MATERIAL (05/10/2026)
# ─────────────────────────────────────────────────────────────────────────────
# 🩸 05/10/2026 — job de 16 PDFs (reforma de portaria): a legenda escreve
# "PISO EM GRANITINA … 66,00 m²", a leitura copiou o 66,00 e a honestidade de
# área zerou, como zera todo m² de PDF. Idem forro 39,80 e 35,60, lamato
# 12,31, revitalização 40,00 — e a cliente preenchia à mão o que zeramos.
# Noutro job, "Volume de concreto (C-25) = 6.16 m³" e "Área de forma = 77.80
# m²" do quadro impresso, zerados: a régua do quadro (acima) só vale quando a
# leitura AFIRMA "quadro de quantitativos", e ali ela escreveu "quadro desta
# prancha".
# 🔑 Decisão (05/10, delegada pelo Pedro): número com unidade ESCRITO no texto
# do PDF, colado ao material da linha, não é chute da IA. Fica como ESTIMADO
# (nunca ✓: ninguém mediu o desenho), com a frase "valor escrito na prancha:
# '…' — confira". Só deixa de zerar.
# 📏 Medido no acervo (41 jobs com PDF, texto pelo pypdfium2 como a produção):
# a maioria dos números que as linhas zeradas citam é área de AMBIENTE ("Bho 01
# A=2,53m²"), de terreno, índice do lote ou parcela de uma soma da IA — esses
# seguem zerando. Colados ao material: ~19 linhas em 9 jobs, de 2 a 69
# caracteres ANTES do número.
# 🪤 Só ANTES: a legenda põe o material antes do número; depois dele vem o
# próximo item ("…A=69,68 m² ESQUADRIA EM ALUMÍNIO…"). Olhando pros dois
# lados, a ÁREA DA EDIFICAÇÃO virou área de telha (3 linhas).
# 🪤 Não atravessa outro número com unidade: o material de antes dele é dele.
# 🪤 QUALQUER material da janela, não só o mais perto: o item da legenda tem
# vários ("FORRO EM GESSO PLACA COM PINTURA EM PVA… 35,60 m²") e a linha do
# forro pode dizer só forro. E não a LINHA de texto inteira: numa vista, o
# pdfium junta "DIVISÓRIAS EM GRANITO … PAREDE REVESTIDA COM PORCELANATO …
# A=11,27 m²" numa linha só, e o 11,27 é do porcelanato (o granito fica 106
# antes) — a divisória de granito continua zerando.
# 🪤 Só m² e m³. Em metro, o número ao lado do material é quase sempre ALTURA
# ("guarda-corpo H=1,10", "bancada h=0,93").
# 🪤 Nome de AMBIENTE não entra na lista ("SALA 15,77 m²" não vira pintura). O
# custo aceito, medido: "Vidro 1,79 m²" é o cesto de coleta — o número é o que
# está escrito, e a frase manda conferir.
MATERIAIS_DA_LEGENDA = (
    "piso", "porcelanato", "ceramic", "granitina", "granilite", "granito", "marmore",
    "terrazzo", "quartzo", "forro", "gesso", "drywall", "pintura", "tinta", "lamato",
    "textura", "revestiment", "azulejo", "pastilha", "ladrilho", "deck", "madeira", "grama",
    "carpete", "vinilic", "laminado", "concreto", "forma", "alvenaria", "telha", "cobertura",
    "manta", "impermeabiliz", "pergolado", "vidro", "rodape", "soleira", "bancada", "emboco",
    "reboco", "contrapiso", "calcada", "paver", "pedra", "asfalt", "escavac", "aterro",
    "armadura", "divisori", "painel", "ripado", "sanca", "tabica", "acm", "aluminio",
    "papel de parede", "epox", "cimento", "laje", "gradil", "guarda-corpo", "corrimao", "muro",
    "paisagismo", "demolic", "regulariz", "massa")
_RE_MATERIAL_DA_LEGENDA = _re.compile(
    r"(?<![a-z])(" + "|".join(_re.escape(m) for m in MATERIAIS_DA_LEGENDA) + r")[a-z]*")
#: número com unidade: vírgula OU ponto ("10.28 m³" do quadro exportado do CAD),
#: milhar pt-BR ("1.447,65 m²") e unidade colada ou com um espaço
_RE_NUMERO_COM_UNIDADE_ESCRITO = _re.compile(
    r"(?<![\d.,])(\d{1,3}(?:\.\d{3})+|\d{1,6})[,.](\d{2})(?!\d)[ \t]?"
    r"(m²|m2|m³|m3|ml|m)(?![A-Za-z0-9²³])", _re.IGNORECASE)
#: quantos caracteres ANTES do número o material pode estar (o maior acerto
#: medido: 69, numa tabela de revestimentos de descrição longa)
_JANELA_DO_MATERIAL = 70
MARCA_VALOR_ESCRITO = "📝 Valor escrito na prancha"


def _minusculo_mesmo_tamanho(s):
    """Minúsculo sem acento, CARACTERE A CARACTERE: o índice continua valendo no
    texto original (o trecho da frase sai de lá, com a caixa e o acento)."""
    return "".join((_ud.normalize("NFD", c)[0].lower() or " ")[0] for c in str(s or ""))


def numeros_escritos_com_material(texto) -> list:
    """Cada "N,NN m²" / "N,NN m³" do texto de uma prancha que tem MATERIAL antes.

    Devolve [(centésimos, "m2" | "m3", (radicais do material…), trecho)], só pro
    número com alguma palavra de `MATERIAIS_DA_LEGENDA` terminando a até
    `_JANELA_DO_MATERIAL` caracteres antes dele, sem outro número com unidade no
    meio. O trecho (do 1º material até a unidade) vai na frase da linha. É o que
    viaja do laço de páginas, onde o texto existe, até a honestidade de área."""
    t = str(texto or "")
    baixo = _minusculo_mesmo_tamanho(t)
    out = []
    fim_anterior = 0
    for m in _RE_NUMERO_COM_UNIDADE_ESCRITO.finditer(t):
        un = m.group(3).lower()
        comeco = max(m.start() - 3 * _JANELA_DO_MATERIAL, fim_anterior)
        fim_anterior = m.end()
        if un in ("m", "ml"):
            continue
        mats = [w for w in _RE_MATERIAL_DA_LEGENDA.finditer(baixo, comeco, m.start())
                if m.start() - w.end() <= _JANELA_DO_MATERIAL]
        if not mats:
            continue
        cent = int(m.group(1).replace(".", "")) * 100 + int(m.group(2))
        trecho = " ".join(t[mats[0].start():m.end()].split())[:140]
        out.append((cent, "m3" if un in ("m³", "m3") else "m2",
                    tuple(sorted({w.group(1) for w in mats})), trecho))
    return out


def registros_escritos_da_prancha(mapa, arquivo, pagina):
    """O que `numeros_escritos_com_material` achou na prancha (arquivo, página).

    Mesma régua da prova do quadro: sem página no `ref_sheet`, só vale se o
    arquivo tem UMA página com registro — senão não se sabe de qual."""
    regs = {(str(a or "").strip().lower(), p): v for (a, p), v in dict(mapa or {}).items()}
    arq = str(arquivo or "").strip().lower()
    if not arq:
        return []
    if pagina is not None:
        return list(regs.get((arq, int(pagina))) or [])
    cands = [v for (a, _p), v in regs.items() if a == arq]
    return list(cands[0]) if len(cands) == 1 else []


def numero_escrito_da_linha(descricao, unidade, quantidade, registros):
    """A quantidade desta linha está ESCRITA na prancha, colada a um material que
    a própria linha cita? Devolve (trecho, chave) ou None.

    Tudo junto: a mesma família de unidade (m² com m², m³ com m³), o mesmo
    número (± 0,01) e um dos materiais de antes do número na DESCRIÇÃO da linha.
    A `chave` — (centésimos, família, materiais que casaram) — é o que a trava
    do duplicado compara entre pranchas (`duplicados_do_numero_escrito`)."""
    u = str(unidade or "").strip().lower()
    fam = "m3" if u in ("m³", "m3") else ("m2" if u in FLOOR_M2_UNITS else None)
    if fam is None or not registros:
        return None
    try:
        c = int(round(float(quantidade or 0) * 100))
    except (TypeError, ValueError):
        return None
    if c <= 0:
        return None
    d = _minusculo_mesmo_tamanho(descricao)
    for cent, f, mats, trecho in registros:
        if f != fam or abs(int(cent) - c) > 1:
            continue
        casou = tuple(s for s in mats if _re.search(r"(?<![a-z])" + _re.escape(s), d))
        if casou:
            return trecho, (int(cent), f, casou)
    return None


def duplicados_do_numero_escrito(achados):
    """A trava do DUPLICADO: o mesmo valor escrito não preenche a mesma coisa duas
    vezes vindo de pranchas diferentes.

    🩸 05/10/2026 (revisão): o carimbo "Área de Cobertura …: 183,98 m²" se repete
    em cada prancha do caderno, e a telha lida em duas folhas virava duas linhas
    com 183,98. Hoje as duas saem zeradas e nada soma em dobro — sem trava, quem
    somasse a coluna contaria a telha 2×. Regressão.
    `achados`: [(id_da_linha, prancha, chave, descrição)] na ordem das linhas, com
    a `chave` de `numero_escrito_da_linha`. Devolve {id: (descrição, prancha)} das
    linhas BARRADAS, cada uma com a 1ª que ficou com o número.
    🪤 Só barra a mesma chave (mesmo número, mesma família, mesmos materiais que
    casaram) em OUTRA prancha. Fica: a mesma prancha (forro e pintura do forro na
    mesma folha — a área da pintura do forro É a do forro) e materiais diferentes
    (legenda "TELHA … SOBRE ESTRUTURA DE MADEIRA": a telha casa por telha, o
    madeiramento por madeira). 🪤 Com o carimbo que só diz "cobertura", telha e
    madeiramento casam pela MESMA palavra — e o de outra prancha fica barrado."""
    dono = {}
    barradas = {}
    for i, prancha, chave, desc in achados:
        if chave not in dono:
            dono[chave] = (prancha, desc)
        elif dono[chave][0] != prancha:
            barradas[i] = (dono[chave][1], dono[chave][0])
    return barradas


def arquivo_do_ref_sheet(ref_sheet, conhecidos=()) -> str:
    """O ARQUIVO de um `ref_sheet` ("x.pdf (Planta de Acabamento)"), com a caixa
    de como veio.

    🩸 05/11/2026 (job 0dce4d2b): o corte no 1º " (" partia "…ACABAMENTO (1).pdf"
    — o nome que o navegador dá ao baixar o mesmo arquivo de novo — em
    "…ACABAMENTO", e a legenda "PISO VINÍLICO … 62,37m²" daquela prancha nunca
    era achada: escritos=0, piso zerado. 📏 90 dias: 36 jobs de cliente com
    arquivo assim (41 PDFs).
    Com `conhecidos` (os arquivos que o laço de páginas guardou), vence o MAIS
    LONGO que abre o `ref_sheet` e termina ali (fim, espaço ou parêntese). Sem
    nenhum que sirva, o corte de antes."""
    r = str(ref_sheet or "").strip()
    rl = r.lower()
    n = 0
    for c in conhecidos or ():
        c = str(c or "").strip().lower()
        if (c and len(c) > n and rl.startswith(c)
                and (len(rl) == len(c) or rl[len(c)] in " (")):
            n = len(c)
    return r[:n] if n else r.split(" (")[0].strip()


# ─────────────────────────────────────────────────────────────────────────────
#  AÇO POR TAXA não vira número (22/09/2026)
# ─────────────────────────────────────────────────────────────────────────────
# 🩸 22/09/2026 — job ee801b82: 294 + 215 + 485 + 751 = 1.745 kg de aço
# "estimado por taxa de consumo típica de 100 kg/m³" numa prancha SEM quadro de
# ferros — o mesmo aço que as listas das outras pranchas já traziam (e 100×
# um volume que o próprio motor zerou). No f8d8e6d8, mais 2.114 kg assim.
# kg não passa pela honestidade de área, então nada tocava nessas linhas.
# 🔑 Regra nº3: razão típica ALERTA, nunca vira número. Peso por taxa não é o
# aço do projeto do cliente — é um índice de livro multiplicado por um volume.
# 📏 Medido em 22/09 (90 dias, sem avaliação, kg > 0 fora do CAD e da revisão
# do cliente), rodando esta função nas 48 linhas que citam taxa/índice/
# consumo/kg por m: 25 linhas em 8 jobs falam de taxa, índice ou consumo; a
# régua pega 24 em 7 jobs (92.146 kg), 16 delas fora deste caso. A 25ª é aço
# de LISTA com a taxa de conferência — fica.
# 🩸 22/09 (revisão): a 1ª versão não via "ÍNDICE", que é a mesma conta com
# outro nome ("Estimativa por índice: 310,38 m² × 25 kg/m² (índice típico
# residencial)"): 3 linhas, 11.710 kg, num job de 18/08 ficavam com número.
# 🪤 A menção à taxa NÃO basta: "Soma dos quadros de ferragens … Taxa média
# ponderada ≈ 141,71 kg/m³" é aço de LISTA com a taxa como conferência. O que
# decide é o peso ter SAÍDO da taxa (multiplicação encostada nela, ou "adotada",
# "estimado por taxa/índice", "consumo típico", "índice típico").
# 🪤 "adotada/aplicada N kg/m" só vale com m³/m²: kg/m SEM expoente é massa
# LINEAR nominal (0,395 kg/m do ø8), que é a conta certa do aço de lista.
# 🪤 "calculado pelo índice/pela taxa DE PERDAS" é o +10% da lista, não taxa de
# consumo: fica de fora.
_RE_PESO_DA_TAXA = _re.compile(
    r"kg\s*/\s*m\s*[³3²2][^.|;]{0,40}?[×x*]\s*\(?\s*\d"
    r"|m\s*[³3²2]\s*\)?\s*[×x*]\s*(?:taxa\s*(?:de\s*)?)?\d+(?:[.,]\d+)?\s*kg\s*/\s*m"
    r"|\b(?:estimad[oa]s?|estimativa|calculad[oa]s?)\s+(?:\w+\s+){0,2}?"
    r"(?:por|pel[oa]|com\s+[oa])\s+(?:taxa|[íi]ndice)(?!\s+de\s+perdas?\b)"
    r"|\btaxa\b[^.|;]{0,60}?\b(?:adotad[oa]|aplicad[oa])"
    r"|\b(?:adotad[oa]|aplicad[oa])\b[^.|;]{0,15}?\d+(?:[.,]\d+)?\s*kg\s*/\s*m\s*[³3²2]"
    r"|\bconsumo\s+t[íi]pico|\btaxa\s+(?:de\s+\w+\s+)?t[íi]pica"
    r"|\b[íi]ndices?\s+(?:de\s+\w+\s+)?t[íi]picos?"
    r"|\bestimativa\s+param[ée]trica",
    _re.IGNORECASE)
#: Prova de que o peso veio de LISTA/QUADRO de ferros — aí a taxa é conferência.
_RE_PESO_DE_LISTA = _re.compile(
    r"\b(?:lid[oa]s?|extra[ií]d[oa]s?|copiad[oa]s?|transcrit[oa]s?|conforme"
    r"|soma\w*(?:\s+confirmad[oa])?\s+d[oa]s?)\b[^.|;]{0,40}?"
    r"\b(?:quadros?|resumos?|listas?|tabelas?|rela[çc][ãa]o)\s+(?:de\s+|do\s+|da\s+)?"
    r"(?:a[çc]o|ferros?|ferragens?|armadura|arma[çc][ãa]o)"
    r"|\b[cp]\.?\s*tot",
    _re.IGNORECASE)


def peso_por_taxa(obs) -> bool:
    """O peso desta linha foi CALCULADO com uma taxa (kg/m³, kg/m²)?"""
    t = str(obs or "")
    if not _RE_PESO_DA_TAXA.search(t):
        return False
    return not _RE_PESO_DE_LISTA.search(t)


#: Aço de ARMADURA (o que uma lista de ferros traz) — não perfil metálico A36.
_RE_ACO_DE_ARMADURA = _re.compile(
    r"\bCA[\s-]?(?:50|60)\b|\barmadura|\barma[çc][ãa]o|\bferr(?:o|os|agem|agens)\b"
    r"|\btela\s+soldada|\bvergalh|[øØ⌀Φφ]\s*\d",
    _re.IGNORECASE)


def e_linha_de_armadura(descricao) -> bool:
    """A descrição é de aço de armadura (CA-50/60, ferros, tela, ø)?

    Serve pra frase do peso por taxa dizer "somaria com o aço das outras
    linhas" só quando essas linhas existem (22/09, revisão)."""
    return bool(_RE_ACO_DE_ARMADURA.search(str(descricao or "")))


# ─────────────────────────────────────────────────────────────────────────────
#  A CONTAGEM POR DENSIDADE (27/09/2026) — irmã do peso por taxa
# ─────────────────────────────────────────────────────────────────────────────
# 🩸 Triagem de 20–27/09: "Estimativa: ~1.323 m² ÷ 11 m²/luminária (densidade
# típica hospitalar)" = 120 luminárias; "1 detector a cada ~30 m²"; "Estimativa
# por boa prática"; "~1 por ambiente". É a mesma conta do aço por taxa — índice
# de livro × área —, só que em peça contada. Regra nº1: não é a contagem do
# projeto do cliente; regra nº3: razão típica só ALERTA.
# 📏 Setembro: 13 linhas `un` em 7 jobs, TODAS de leitura de PDF; 4 depois de
# 22/09 (1 job). Nenhuma com selo — mas com número que o cliente orça.
# 🪤 Só a conta de densidade: "contagem visual" é leitura (fica); "1 vb por
# boa prática" é verba (decisão do Pedro — `vb` não entra).
#: 🩸 27/09 (revisão): a 1ª versão pegava ~metade — escapavam "1 split por
#: ambiente" (palavra no meio), "0,22 spot/m²" e "4 parafusos/m²" (forma
#: multiplicativa), "a cada ~9–12 m²" (faixa), "densidade ~0,22" (sem
#: "típica") e "média 1,5 … por ambiente".
#: 🩸 27/09 (2ª revisão, executada): ainda escapavam "Uma luminária a cada",
#: "para cada", "1 sprinkler/12 m²", "(1/10 m²)", "0,22 spots por m²",
#: "450 m² ÷ 9 = 50", "a cada 10 m², 1 detector", "1 por quarto"; e
#: "densidade 1800 kg/m³" era pega (densidade só vale POR m²).
_NUM_D = r"\d+(?:[.,]\d+)?"
_RE_CONTAGEM_POR_DENSIDADE = _re.compile(
    r"m\s*[²2]\s*÷\s*~?\s*" + _NUM_D + r"\s*(?:m\s*[²2]|=)"
    r"|÷\s*~?\s*" + _NUM_D + r"\s*m\s*[²2]\s*(?:/|por)\s*\w"
    r"|(?:\b\d+|\buma?)\s+(?:\w+\s+)?(?:a|para)\s+cada\s+[~≈]?\s*" + _NUM_D
    + r"(?:\s*[–-]\s*" + _NUM_D + r")?\s*m\s*[²2]"
    r"|\ba\s+cada\s+[~≈]?\s*" + _NUM_D + r"\s*m\s*[²2]\s*,?\s*(?:\d+|uma?)\s"
    r"|\b" + _NUM_D + r"\s+(?:\w+\s+){0,2}por\s+(?:ambiente|c[ôo]modo|sala|quarto|banheiro"
    r"|dormit[óo]rio|su[íi]te)"
    r"|\b" + _NUM_D + r"\s+[a-zà-ú]+(?:\s*/\s*|\s+por\s+)m\s*[²2]"
    r"|\b\d+(?:\s+[a-zà-ú]+)?\s*/\s*" + _NUM_D + r"\s*m\s*[²2]"
    r"|\bpor\s+boa\s+pr[áa]tica"
    r"|\bdensidade\s+(?:t[íi]pica|m[ée]dia|[~≈]?\s*" + _NUM_D
    + r"\s*(?:[a-zà-ú]+\s*)?(?:/|por)\s*m\s*[²2])",
    _re.IGNORECASE)
#: 🪤 "Por apartamento" é planta-tipo × repetição ("1 chuveiro por apartamento
#: × 24 aptos"): contagem do desenho, não índice. Só é densidade quando a linha
#: se diz estimativa (2ª revisão de 27/09).
_RE_POR_APARTAMENTO = _re.compile(
    r"\b" + _NUM_D + r"\s+(?:\w+\s+){0,2}por\s+(?:apartamento|apto)", _re.IGNORECASE)
_RE_SE_DIZ_ESTIMATIVA = _re.compile(
    r"\bestimativa\b|\bestimad[oa]s?\b|\bt[íi]pic[oa]\b|\badotad[oa]\b|\bm[ée]dia\b",
    _re.IGNORECASE)
#: A quantidade veio de FONTE OBJETIVA e a densidade é só conferência — irmã do
#: `_RE_PESO_DE_LISTA` do aço. "4 INSERTs do bloco 'tanque'… 1 por apartamento";
#: "Conforme quadro de luminárias: 32 un. Densidade de 1 a cada 12 m² confere".
#: 🪤 "contagem visual" NÃO é fonte objetiva: a IA escreve "Contagem visual…
#: (1.634 ÷ 8,78 m²/sprinkler)… estimada em ~185" — o número é da conta.
#: 2ª revisão: "lidos DA legenda", "Tabela de luminárias …: 32 un" (sem
#: "conforme") e "… confere" também são fonte com conferência.
_RE_CONTAGEM_DE_FONTE = _re.compile(
    r"\binserts?\b|\bcontagem\s+de\s+blocos\b|\bblocos?\s+['\"‘’]"
    r"|\b(?:conforme|lid[oa]s?\s+(?:n|d)[oa]s?|segundo\s+[oa])\s+(?:o\s+|a\s+)?"
    r"(?:quadro|tabela|legenda|planilha|lista)\b"
    r"|\b(?:legenda|quadro|tabela)\b[^.;:\n]{0,60}:\s*\d"
    r"|\bconfer(?:e|id[oa]s?)\b",
    _re.IGNORECASE)
_UNIDADES_CONTADAS = {"un", "und", "unid", "unidade", "unidades", "pç", "pc",
                      "peca", "peça", "pecas", "peças", "pt", "ponto", "pontos",
                      "cj", "conj", "jg", "jogo", "jogos"}


def contagem_por_densidade(unidade, obs) -> bool:
    """A quantidade desta linha de PEÇA saiu de área × densidade típica?"""
    if str(unidade or "").strip().lower().rstrip(".") not in _UNIDADES_CONTADAS:
        return False
    t = str(obs or "")
    if not (_RE_CONTAGEM_POR_DENSIDADE.search(t)
            or (_RE_POR_APARTAMENTO.search(t) and _RE_SE_DIZ_ESTIMATIVA.search(t))):
        return False
    return not _RE_CONTAGEM_DE_FONTE.search(t)


#: 🩸 30/10/2026 (27b39a2d): "Estimativa: ~3 tomadas por bancada (2 bancadas) = 6
#: tomadas", com a própria linha dizendo que a prancha não tem ponto elétrico. A
#: régua acima cobre "por banheiro/sala/quarto"; estes locais escapavam. 📏 Desde
#: 28/09: 16 linhas em 5 jobs, todas de leitura de PDF, todas regra de bolso.
#: 🪤 Como o "por apartamento", só vale quando a linha se diz estimativa: "1 cuba
#: por bancada" pode ser leitura do desenho. E "por pavimento" fica de fora: pode
#: ser planta-tipo × repetição.
_RE_POR_LOCAL = _re.compile(
    r"\b" + _NUM_D + r"\s+(?:[\w-]+\s+){0,2}por\s+(?:bancada|wc|lavabo|cozinha|copa"
    r"|vesti[áa]rio|espa[çc]o|pia|[áa]rea\s+de\s+servi[çc]o)\b", _re.IGNORECASE)


def contagem_por_local(unidade, obs) -> bool:
    """A quantidade desta linha de PEÇA saiu de "N por local", sem contar no desenho?"""
    if str(unidade or "").strip().lower().rstrip(".") not in _UNIDADES_CONTADAS:
        return False
    t = str(obs or "")
    if not (_RE_POR_LOCAL.search(t) and _RE_SE_DIZ_ESTIMATIVA.search(t)):
        return False
    return not _RE_CONTAGEM_DE_FONTE.search(t)


# ─────────────────────────────────────────────────────────────────────────────
#  O PESO DE AÇO CONTRA A MASSA NOMINAL (22/09/2026)
# ─────────────────────────────────────────────────────────────────────────────
# 🩸 22/09/2026 — job f8d8e6d8, 3ª prancha: a observação traz "CTot = 1473,3 m"
# de ø8 e "PTot … parcialmente cortado na imagem (lido como '58')", e a linha
# saiu com 58 kg. 1.473,3 × 0,395 = 582 kg — o mesmo arquivo, lido no dia
# anterior, deu 582. Erro de 10× com a conta certa escrita na própria linha.
# 🔑 A conferência já existia, mas só no caminho do CAD
# (`structural_extractor`, faixa 0,70–1,70). No PDF ninguém fazia a conta.
# 📏 Medido em 22/09 (90 dias, kg fora do CAD com comprimento total e bitola na
# observação): 1 linha com erro de potência de dez (esta); outras ~9 em 4 jobs
# divergem sem ser dígito perdido — leituras de quadro que a própria IA já
# marcou como inconsistentes (tela soldada?, dois quadros somados?).
# 🚫 Por isso "diverge > 20% → troca pelo calculado" NÃO é a régua: nesses 9
# casos não se sabe se errou o peso ou o comprimento, e trocar seria inventar
# qual dos dois está certo. Só o DÍGITO PERDIDO (razão ≈ 10ⁿ) vira troca; o
# resto ganha um ALERTA com a conta (regra nº3: razão alerta, não decide).
_RE_BITOLA_ACO = _re.compile(
    r"(?:[øØ⌀Φφ]|\bbitola\s*(?:de\s*)?)\s*(\d{1,2}(?:[.,]\d)?)(?!\d)",
    _re.IGNORECASE)
_RE_COMPRIMENTO_TOTAL_ACO = _re.compile(
    r"(?:\bc\.?\s*tot(?:al)?\b|\bcomprimento\s+total\b)(?:\s*\([^)]{0,20}\))?"
    r"[^\d|;]{0,30}?(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)\s*m\b",
    _re.IGNORECASE)
#: Faixa em que peso e comprimento × massa nominal CONCORDAM — a mesma do
#: `structural_extractor` (inclui o acréscimo de 10% de perdas dos quadros).
FAIXA_PESO_NOMINAL = (0.70, 1.70)
#: Quão perto de 10ⁿ a razão tem que ficar pra ser dígito perdido. 📏 Medido:
#: o caso dá 0,997; o vizinho mais próximo no acervo que NÃO é dígito perdido
#: dá 0,856 (tela soldada lida como ø5). Cabe o +10% de perdas (1,10).
FAIXA_DIGITO_PERDIDO = (0.90, 1.20)


def conferencia_do_peso_de_aco(descricao, obs, quantidade):
    """Confere o peso de UMA linha de aço contra comprimento × massa nominal.

    Devolve None (sem o que conferir, ou concorda) ou um dict com `acao`
    ("corrige" | "alerta"), `calculado`, `comprimento_m`, `bitola_mm`,
    `massa_kg_m` e `razao` (peso da linha / calculado).
    Só confere com UMA bitola e UM comprimento total na linha: linha de total
    geral com várias bitolas não tem a quem aplicar a massa.
    """
    from structural_extractor import BITOLAS_MM, massa_linear_kg_m
    import math
    try:
        q = float(quantidade or 0)
    except (TypeError, ValueError):
        return None
    if q <= 0:
        return None
    txt = "%s | %s" % (descricao or "", obs or "")
    bitolas = set()
    for m in _RE_BITOLA_ACO.finditer(txt):
        try:
            b = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        for ok in BITOLAS_MM:
            if abs(b - ok) < 0.05:
                bitolas.add(ok)
    comprimentos = set()
    for m in _RE_COMPRIMENTO_TOTAL_ACO.finditer(str(obs or "")):
        v = num_br_para_float(m.group(1))
        if v:
            comprimentos.add(round(v, 2))
    if len(bitolas) != 1 or len(comprimentos) != 1:
        return None
    b = next(iter(bitolas))
    c = next(iter(comprimentos))
    massa = massa_linear_kg_m(b)
    calc = c * massa
    if calc <= 0:
        return None
    r = q / calc
    info = {"calculado": calc, "comprimento_m": c, "bitola_mm": b,
            "massa_kg_m": massa, "razao": r}
    if FAIXA_PESO_NOMINAL[0] <= r <= FAIXA_PESO_NOMINAL[1]:
        return None
    k = round(math.log10(r))
    if k != 0 and FAIXA_DIGITO_PERDIDO[0] <= r / (10 ** k) <= FAIXA_DIGITO_PERDIDO[1]:
        info["acao"] = "corrige"
    else:
        info["acao"] = "alerta"
    return info


# ── A ÁREA INFORMADA BEM MAIOR QUE A LIDA (29/12/2026) ────────────────────────
# 🩸 28/12/2026 — job fc9f9766: o cliente informou 7.490 m² no envio, a planta
# deu 3.092 m² (uma leitura só) e a planilha saiu sem uma palavra sobre a
# diferença. O aviso de divergência só fala a partir de 25× — corte alto DE
# PROPÓSITO, porque informar a área de reforma de um prédio maior é legítimo.
# Só que esse motivo vale pra um lado: quem informa a área de intervenção
# informa MENOS do que a planta mede. Informar MAIS não tem essa explicação —
# ou faltou prancha (outro pavimento, outro bloco), ou a leitura pegou um
# trecho, ou o número digitado é outra área (terreno).
# 📏 120 dias, clientes, projeto concluído com as duas áreas: 160; informada
# maior que a lida entre 1,3× e 25×: 23 (1 abaixo de 1,5×; 4 de 1,5 a 2×; 14
# de 2 a 5×; 4 de 5 a 25×). Entre 1,05× e 1,3× há 5 — faixa de área construída
# × área útil, que não é erro de ninguém; o corte fica acima dela.
#: A partir de quanto a área informada MAIOR que a lida vira aviso.
RAZAO_AREA_INFORMADA_MAIOR = 1.5
#: Daqui pra cima quem fala é o aviso de divergência (erro de zero, m × m²).
RAZAO_AREA_DIVERGENTE = 25


def area_informada_maior_que_a_lida(informada, lida):
    """Razão informada ÷ lida quando o cliente informou BEM MAIS; senão None.

    None também quando a razão já é do aviso de divergência (≥ 25×), quando
    falta uma das duas áreas e quando o cliente informou menos (área de
    intervenção dentro de um prédio maior — legítimo, não se avisa).
    """
    try:
        inf, med = float(informada or 0), float(lida or 0)
    except (TypeError, ValueError):
        return None
    if inf <= 0 or med <= 0:
        return None
    r = inf / med
    if r < RAZAO_AREA_INFORMADA_MAIOR or r >= RAZAO_AREA_DIVERGENTE:
        return None
    return r


# ── A CONTA ESCRITA POR INTEIRO NA OBSERVAÇÃO (29/12/2026) ────────────────────
# 🩸 28/12/2026 — job 7489f154 (PDF de estrutura): a observação traz a conta
# passo a passo, "241,4 × 0,395 = 95,4 kg", e a coluna saiu com 47,43 kg. A
# leitura devolveu os dois números na mesma linha (conferido na resposta
# guardada: "quantity": 47.43 ao lado da conta de 95,4). Quatro linhas assim.
# A conferência de cima não age: ela procura "comprimento total = N m", e a
# frase aqui é outra.
# 📏 120 dias, linhas em kg fora do CAD: 1.053; 148 trazem UMA conta
# "L × massa = P kg" que fecha e nenhum outro peso escrito; 144 batem com a
# coluna (faixa 0,70–1,70), 4 não — as quatro deste job. Nenhuma com a coluna
# MAIOR que a conta.
# 🚫 Por que a régua é tão estreita. Aberta pra "qualquer conta na observação"
# ela marcaria 36 linhas em 12 projetos, e lidas uma a uma quase todas estão
# certas: a conta é de UMA peça e a linha multiplica por 4, 12; ou é um exemplo
# entre vários; ou a observação fecha com "Total ≈ 95 kg". Por isso: UM peso
# escrito na observação inteira, e ele é o resultado da conta.
_RE_PESO_ESCRITO_ACO = _re.compile(r"\d\s*kg(?!\s*/)", _re.IGNORECASE)
_RE_CONTA_DE_PESO_ACO = _re.compile(
    r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)\s*(?:m\s*)?[×xX*]\s*"
    r"(\d[.,]\d{2,3})\s*(?:kg\s*/\s*m\s*)?=\s*"
    r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)\s*kg(?!\s*/)",
    _re.IGNORECASE)
#: Quanto a massa escrita pode fugir da nominal e ainda ser ela (0,395 × 0,39).
FOLGA_MASSA_NOMINAL = 0.004


def conferencia_da_conta_escrita_de_aco(obs, quantidade):
    """A observação traz UMA conta de peso que fecha; a coluna é outro número.

    Devolve None (nada a conferir, ou a coluna concorda) ou um dict com
    `calculado` (o peso da conta), `comprimento_m`, `massa_kg_m` e `razao`
    (coluna / conta). Só confere quando a observação inteira cita UM peso em
    kg, esse peso é o resultado de "L × massa", a massa é a nominal de uma
    bitola e a multiplicação fecha — fora disso não há como saber a que a
    conta se refere (uma peça de várias, um exemplo, um trecho).
    """
    from structural_extractor import BITOLAS_MM, massa_linear_kg_m
    try:
        q = float(quantidade or 0)
    except (TypeError, ValueError):
        return None
    if q <= 0:
        return None
    t = str(obs or "")
    if len(_RE_PESO_ESCRITO_ACO.findall(t)) != 1:
        return None
    contas = list(_RE_CONTA_DE_PESO_ACO.finditer(t))
    if len(contas) != 1:
        return None
    m = contas[0]
    c = num_br_para_float(m.group(1))
    p = num_br_para_float(m.group(3))
    try:
        massa = float(m.group(2).replace(",", "."))
    except ValueError:
        return None
    if not c or not p or massa <= 0:
        return None
    if not any(abs(massa_linear_kg_m(b) - massa) <= FOLGA_MASSA_NOMINAL
               for b in BITOLAS_MM):
        return None
    if abs(c * massa - p) > max(0.02 * p, 0.2):
        return None
    r = q / p
    if FAIXA_PESO_NOMINAL[0] <= r <= FAIXA_PESO_NOMINAL[1]:
        return None
    return {"calculado": p, "comprimento_m": c, "massa_kg_m": massa, "razao": r}


# ── A CONTA DE MASSA ESCRITA NA OBSERVAÇÃO (31/12/2026) — SÓ REGISTRO ─────────
# 🩸 31/12/2026 — job 27e1a1a4 (PDF de pavimentação): a observação diz
# "1.793,31 m² × 0,05 m × 2,4 t/m³ ≈ 215,20 m³ × 2,4 ≈ 394,53 t". A conta
# escrita dá 215,20 t; a coluna saiu com 394,53 (a leitura aplicou a densidade
# de novo sobre o que já era tonelada). Duas linhas do mesmo projeto.
# 📏 120 dias, clientes: 2.054 contas de multiplicar escritas em 949 linhas de
# 169 projetos; 261 "não fecham" — e, lidas, quase todas são pedaço de conta
# maior (soma, parêntese), conversão de unidade (cm × cm = m²) ou dimensão de
# peça. Conferir "qualquer conta" é ruído, a mesma conclusão da conta do aço,
# acima. A forma estreita — ÁREA × ESPESSURA × DENSIDADE numa linha de massa —
# aparece em 2 linhas de 1 projeto: as duas deste job. Por isso é só REGISTRO
# (`motor:massa-conta-escrita`): o número não muda e a linha não ganha aviso.
_RE_CONTA_DE_MASSA = _re.compile(
    r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)\s*m[²2]\s*[×xX*]\s*"
    r"(\d+(?:[.,]\d+)?)\s*(cm|mm|m)\s*[×xX*]\s*"
    r"(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)\s*(t|ton|kg)\s*/\s*m[³3]",
    _re.IGNORECASE)
#: Quanto a coluna pode fugir da conta escrita e ainda ser ela (arredondamento).
FOLGA_CONTA_DE_MASSA = 0.02


def conferencia_da_conta_de_massa(obs, quantidade, unidade):
    """A observação traz UMA conta "área × espessura × densidade" e a coluna, em
    tonelada ou quilo, é outro número.

    Devolve None (nada a conferir, ou a coluna concorda) ou um dict com
    `calculado` (a massa da conta, na unidade da linha) e `razao` (coluna /
    conta). Só confere linha em t ou kg com exatamente uma conta dessa forma.
    """
    un = str(unidade or "").strip().lower()
    if un not in ("t", "ton", "kg"):
        return None
    try:
        q = float(quantidade or 0)
    except (TypeError, ValueError):
        return None
    if q <= 0:
        return None
    contas = list(_RE_CONTA_DE_MASSA.finditer(str(obs or "")))
    if len(contas) != 1:
        return None
    m = contas[0]
    area = num_br_para_float(m.group(1))
    dens = num_br_para_float(m.group(4))
    try:
        esp = float(m.group(2).replace(",", "."))
    except ValueError:
        return None
    if not area or not dens or esp <= 0:
        return None
    esp *= {"m": 1.0, "cm": 0.01, "mm": 0.001}[m.group(3).lower()]
    massa = area * esp * dens                       # na unidade da densidade
    em_kg = m.group(5).lower() == "kg"
    if em_kg and un != "kg":
        massa /= 1000.0
    elif not em_kg and un == "kg":
        massa *= 1000.0
    if massa <= 0:
        return None
    r = q / massa
    if abs(r - 1.0) <= FOLGA_CONTA_DE_MASSA:
        return None
    return {"calculado": massa, "razao": r}


# ══════════════════════════════════════════════════════════════════════════
#  PÁGINA QUE NÃO É PRANCHA NÃO VIRA LEVANTAMENTO
# ══════════════════════════════════════════════════════════════════════════
# 🩸 22/09/2026 (job 1d0751b8) — um caderno de APRESENTAÇÃO de 35 páginas (2
# pranchas técnicas; as outras 33 render, foto, moodboard, capa e brochura)
# virou uma planilha de 537 linhas. 493 delas (91,8%) nasceram das páginas que
# não são prancha: a fotografia de uma loja JÁ CONSTRUÍDA de outra cidade
# devolveu "Demolição e remoção de revestimentos existentes — 8 vb", e uma
# página de brochura devolveu a planilha inteira de uma loja de ~80 m² que
# ninguém desenhou.
#
# 🔑 A IA não escondeu nada: em 18 das 35 páginas ela ESCREVEU, em prosa, que
# não havia prancha técnica ("Impossível gerar quantitativos sem prancha
# técnica"). Quem ignorou fomos nós — o prompt de arquitetura não oferecia a
# saída "items": [] que o de estrutura oferece, e o motor não tinha onde ler o
# veredito. Agora a leitura devolve `tipo_de_pagina` como CAMPO, e o motor age.
#
# 🚫 A decisão é ESCOPO, não apagar a linha (medido nos 4 casos de 22/09):
#   · 1d0751b8: apagar deixaria a entrega com 44 linhas das 2 páginas técnicas
#     — e essas 44 também saíram zeradas (35/35 páginas sem escala). O cliente
#     ficaria com a planilha vazia em vez de com a lista de serviços que o
#     caderno de fato mostra;
#   · c378477f (19/09): 47 das 500 linhas vêm de página de foto/capa num envio
#     que ENTREGOU — é o caso de [[feedback_o_numero_que_eu_medi_pode_ser_o_meu_
#     proprio_corte]]: barrar por conta própria come entrega de verdade;
#   · ee801b82, 844603fb e 95bab8ba (os outros 3 casos do dia): ZERO linha
#     pelo PROXY que dá pra medir hoje — regex sobre `ref_sheet`, que é texto
#     livre escrito pela leitura.
# 🪤 22/09/2026 (revisão) — ESSE ZERO NÃO É A MEDIDA DESTA RÉGUA. Chamar ele de
# "dano colateral medido" era tautologia, irmã do "0 de 117" de 18/09:
# `tipo_de_pagina` não existe em leitura nenhuma do acervo — ele começa a ser
# PEDIDO neste commit, então em 22/09 nenhuma linha do banco PODE estar
# classificada. E o proxy subconta: na única entrega conferida linha a linha
# (1d0751b8) ele acha 400 das 493 (91,8%). O dano colateral da régua nova só
# fica mensurável depois que o campo existir — é pra essa consulta, em 2-4
# semanas, que o log `motor:pagina-sem-prancha` grava `por_tipo`.
# Então a linha continua, o SERVIÇO continua, e o que some é o NÚMERO — que
# nunca foi contagem da obra do cliente, e sim de uma imagem de apresentação.
#
# 🪤 Falta de estado NÃO é neutra ([[project_a_capa_derrubou_a_planilha]]): sem
# o campo (leitura antiga, cache velho, IA que não respondeu) nada muda. O
# guarda só age sobre o que a IA DISSE, nunca sobre o que ela calou.

#: Valores que a leitura pode devolver em `tipo_de_pagina`. O prompt oferece
#: exatamente estes; os sinônimos abaixo absorvem a variação da IA.
PAGINA_TECNICA = ("planta", "corte", "detalhe", "legenda")
PAGINA_SEM_PRANCHA = ("render", "foto", "moodboard", "capa")

_ROTULO_DA_PAGINA = {
    "planta": "planta baixa",
    "corte": "corte/elevação",
    "detalhe": "detalhe",
    "legenda": "legenda/quadro de especificação",
    "render": "render (perspectiva 3D)",
    "foto": "fotografia",
    "moodboard": "moodboard / amostra de materiais",
    "capa": "capa, índice ou brochura",
}

#: Sinônimo -> valor canônico. Chave já sem acento e em minúscula.
_SINONIMOS_DE_PAGINA = {
    "planta": "planta", "plantas": "planta", "planta baixa": "planta",
    "planta baixa geral": "planta", "layout": "planta", "implantacao": "planta",
    "corte": "corte", "cortes": "corte", "elevacao": "corte",
    "elevacoes": "corte", "corte/elevacao": "corte", "vista": "corte",
    "detalhe": "detalhe", "detalhes": "detalhe", "detalhamento": "detalhe",
    "ampliacao": "detalhe",
    "legenda": "legenda", "quadro": "legenda", "tabela": "legenda",
    "especificacao": "legenda", "memorial": "legenda",
    "render": "render", "renders": "render", "renderizacao": "render",
    "perspectiva": "render", "perspectivas": "render", "3d": "render",
    "imagem 3d": "render", "maquete eletronica": "render",
    "foto": "foto", "fotos": "foto", "fotografia": "foto",
    "fotografias": "foto", "referencia fotografica": "foto",
    "imagem de referencia": "foto",
    "moodboard": "moodboard", "mood board": "moodboard",
    "painel de materiais": "moodboard", "amostra de materiais": "moodboard",
    "amostra de material": "moodboard",
    "capa": "capa", "indice": "capa", "sumario": "capa", "folha de rosto": "capa",
    "brochura": "capa", "apresentacao": "capa",
}


def tipo_de_pagina(bruto):
    """O `tipo_de_pagina` da leitura, normalizado para um dos valores conhecidos.

    Devolve "" quando a IA não disse nada que a gente reconheça — e "" é o
    estado em que NADA muda. Não adivinha por palavra solta dentro de frase:
    o campo é fechado de propósito, e "não consegui dizer" tem que continuar
    sendo distinguível de "disse que é render"."""
    t = " ".join(_sem_acento(bruto).lower().replace("_", " ").split())
    t = t.strip(" .:;-–—()[]\"'")
    if not t:
        return ""
    if t in _SINONIMOS_DE_PAGINA:
        return _SINONIMOS_DE_PAGINA[t]
    # "render conceitual", "foto de fachada": a PRIMEIRA palavra manda, e só
    # quando ela sozinha já é um valor conhecido.
    primeira = t.split()[0]
    return _SINONIMOS_DE_PAGINA.get(primeira, "")


def pagina_e_prancha_tecnica(bruto):
    """True (planta/corte/detalhe/legenda), False (render/foto/moodboard/capa)
    ou None quando a leitura não disse — e None é o caso em que o motor não
    mexe em nada."""
    t = tipo_de_pagina(bruto)
    if t in PAGINA_TECNICA:
        return True
    if t in PAGINA_SEM_PRANCHA:
        return False
    return None


#: Marca que a observação ganha. Vale também como trava de idempotência: a
#: retomada roda o mesmo item de novo e não pode empilhar duas vezes.
MARCA_DE_ESCOPO = "ESCOPO (sem quantidade)"


def escopo_de_pagina_sem_prancha(quantidade, observacao, bruto):
    """(quantidade, observação, zerou) para um item lido de página que a IA
    disse não ser prancha técnica.

    A quantidade some (não é contagem da obra: é contagem de uma imagem) e a
    observação passa a dizer DE QUE página a linha veio. Em página técnica, ou
    quando a leitura não classificou, devolve tudo como veio."""
    obs = "" if observacao is None else str(observacao)
    if pagina_e_prancha_tecnica(bruto) is not False:
        return quantidade, obs, False
    try:
        q = float(quantidade or 0)
    except (TypeError, ValueError):
        q = 0.0
    zerou = q > 0
    if MARCA_DE_ESCOPO in obs:
        return 0, obs, zerou
    rotulo = _ROTULO_DA_PAGINA.get(tipo_de_pagina(bruto), "imagem de apresentação")
    nota = ("%s — esta página é %s, não é prancha técnica. O serviço foi "
            "identificado; a quantidade NÃO sai de imagem de apresentação, "
            "então ficou em branco pra você preencher."
            % (MARCA_DE_ESCOPO, rotulo))
    return 0, (nota + " | " + obs).strip(" |") if obs else nota, zerou


def censo_de_paginas(tipos):
    """Quantas páginas do envio a leitura classificou como prancha técnica,
    quantas como render/foto/moodboard/capa e quantas ela não classificou."""
    tecnicas = sem_prancha = nao_disse = 0
    por_tipo = {}
    for bruto in (tipos or []):
        t = tipo_de_pagina(bruto)
        if t:
            por_tipo[t] = por_tipo.get(t, 0) + 1
        veredito = pagina_e_prancha_tecnica(bruto)
        if veredito is True:
            tecnicas += 1
        elif veredito is False:
            sem_prancha += 1
        else:
            nao_disse += 1
    return {"tecnicas": tecnicas, "sem_prancha": sem_prancha,
            "nao_disse": nao_disse, "total": tecnicas + sem_prancha + nao_disse,
            "por_tipo": por_tipo}


def aviso_das_paginas_sem_prancha(censo, n_linhas_escopo=0, leu_cad=False):
    """O recado ao cliente sobre a COMPOSIÇÃO do envio dele. None quando não há
    página não-técnica — o aviso não existe pra envio normal.

    🪤 A conta é só sobre o que a leitura CLASSIFICOU. Dizer "2 de 35" quando
    10 páginas não foram classificadas seria inventar denominador; as não
    classificadas saem numa frase própria.

    🩸 22/09/2026 (revisão) — O CENSO SÓ ENXERGA PÁGINA DE PDF, e o recado não
    sabia disso. Num envio que também trouxe DWG/DXF, o cliente lia "Nenhuma
    página deste envio é prancha técnica — mande a planta baixa (de preferência
    em DWG/DXF)" sobre o DWG que ele mandou NAQUELE MESMO envio; e o
    denominador da primeira frase excluía, calado, todas as pranchas de CAD
    lidas — o mesmo defeito de denominador que o parágrafo acima guarda.
    Medido em 22/09 19h03 Brasília (90 dias, sem is_eval, `now()` de
    testemunha): 18 dos 167 jobs entregues (10,8%) trazem PDF e DWG/DXF no
    mesmo envio.

    🔑 `leu_cad` é PARÂMETRO, não dedução: quem chama é que sabe se sobrou CAD
    pra analisar, e parâmetro explícito deixa o guarda executar os dois ramos."""
    c = censo or {}
    sem = int(c.get("sem_prancha") or 0)
    if sem <= 0:
        return None
    tec = int(c.get("tecnicas") or 0)
    mudas = int(c.get("nao_disse") or 0)
    classificadas = tec + sem
    partes = [
        "📄 Das páginas dos PDFs deste envio, %d de %d lida(s) são prancha "
        "técnica (planta, corte, detalhe ou legenda). As outras %d são render, "
        "foto, moodboard ou capa."
        % (tec, classificadas, sem)
    ]
    if mudas:
        partes.append("(Outras %d página(s) a leitura não soube classificar.)"
                      % mudas)
    if n_linhas_escopo:
        partes.append(
            "Por isso %d linha(s) desta planilha saíram como ESCOPO, com o "
            "serviço identificado e a quantidade em branco: imagem de "
            "apresentação não é desenho cotado, e contar móvel em render não "
            "mede a sua obra." % int(n_linhas_escopo))
    if tec == 0:
        if leu_cad:
            # 🪤 Pedir "mande o DWG" a quem mandou o DWG é o defeito de R1.
            partes.append("Nenhuma página de PDF deste envio é prancha técnica; "
                          "o desenho em DWG/DXF que veio junto foi lido à "
                          "parte, e é dele que sai o quantitativo medido.")
        else:
            partes.append("Nenhuma página deste envio é prancha técnica — pra "
                          "sair quantitativo de verdade, mande a planta baixa "
                          "(de preferência em DWG/DXF).")
    return " ".join(partes)


# ══════════════════════════════════════════════════════════════════════════
#  A CHAVE DO SELO — a única régua da casa que PROMOVE (22/09/2026)
# ══════════════════════════════════════════════════════════════════════════
#: 🩸 POR QUE ELA EXISTE. Até hoje, TODA régua de revisão só sabia rebaixar
#: ("Só REBAIXA. Nunca promove nada" aparece em 12 lugares, e há 32 pontos de
#: rebaixamento só no main.py). O efeito medido: quem decide o teto do que sai
#: medido é a IA, e o revisor só pode baixá-lo. Se ela for tímida — e o prompt
#: mandava ser, até hoje —, nada corrige pra cima. Em 60 dias, 15 de 69 jobs
#: com CAD entregaram ZERO linha medida, e 43 (62%) menos de 1 em 4.
#:
#: 🔑 O DESENHO: ela roda POR ÚLTIMO, depois das 32 travas, e só promove o que
#: a GEOMETRIA prova. Nenhuma trava é desarmada — quem foi rebaixado por um
#: motivo que continua valendo não volta, porque a prova exigida aqui é o
#: número, não a redação da observação.
#:
#: 🪤 O QUE ELA NÃO FAZ: não mexe em quantidade, não cria linha, não promove
#: `vision_pdf` (Vision lê número, não mede geometria — regra dura nº1), e não
#: promove nada cuja observação diga que o modelo ADOTOU um insumo.

#: Palavras com que o modelo confessa ter escolhido um insumo por conta.
#: Uma só delas basta pra barrar — é o outro lado de "o selo segue a
#: procedência do INSUMO": insumo adotado rebaixa, e aqui ele impede a subida.
_RE_ADOCAO = _re.compile(
    r"\b(adotad|adotei|adotou|consider(?:ei|ou|ando|ad[ao]s?)|presumid|presumi|"
    r"predominante|dominante|de\s+praxe|t[íi]pic|aproximad|estimativa|"
    r"arbitrad|assumid|supondo|suposi)", _re.IGNORECASE)

#: O começo do aviso que a rede de procedência (`selos_sem_geometria`, no
#: main.py) escreve na linha que ela rebaixou. A chave do selo respeita.
MARCA_LIDO_DE_TEXTO = "⚠ ESTIMADO — este número foi LIDO de um texto da prancha"

#: 🩸 27/09/2026 (estudo de leitura, item 3) — o COMEÇO de cada aviso que uma
#: régua do motor escreve quando REBAIXA a linha. Linha com uma destas e selo
#: de medido se contradiz por construção: 12 linhas ✓ desde 23/09 — a chave
#: promovia de novo por cima (só respeitava a do texto lido) e o selo que a
#: própria IA dá passava por todas. Quem escreve usa a constante.
MARCA_CARIMBO = "⚠ FONTE = CARIMBO DA PRANCHA"
MARCA_MENOS_PAREDE = "⚠ A leitura encontrou MENOS parede"
MARCA_UNIDADE_DE_CONTAGEM = "⚠ REBAIXADO: item contável"
MARCA_EXTRACAO_COM_RESSALVA = "Procedência: extração com ressalva"
#: 🩸 28/09/2026 (job dd52081b) — ver `cozinhas_acima_das_unidades`.
MARCA_ACIMA_DO_QUADRO = "⚠ CONTAGEM ACIMA DO QUADRO DE ÁREAS"
#: 📏 28/09/2026 (estudo de leitura, P1a) — ver `e_mobiliario_ou_equipamento`.
MARCA_ESCOPO_MOBILIARIO = "⚠ MÓVEL/EQUIPAMENTO — confirme o escopo"
#: 🩸 29/09/2026 (job 6437838e) — ver `selo_apos_planta_repetida`.
MARCA_PLANTA_REPETIDA = "⚠ A PLANTA APARECE REPETIDA no desenho"
#: 🩸 30/09/2026 (filhote evefe9af) — ver `selo_apos_peca_sem_bloco` e `selo_apos_layer_sem_nome`.
MARCA_PECA_SEM_BLOCO = "⚠ PEÇA DESENHADA SEM BLOCO"
MARCA_LAYER_SEM_NOME = "⚠ LAYER SEM NOME"
MARCA_TUBO_FACE_DUPLA = "⚠ TUBO EM FACE DUPLA"
#: 🩸 01/10/2026 (H76) — ver `selo_apos_contorno_de_peca`.
MARCA_CONTORNO_DE_PECA = "⚠ CONTORNO DE PEÇA, NÃO METRO"
#: 🩸 01/10/2026 (H79) — ver `selo_apos_moldura_ou_limite`.
MARCA_MOLDURA_OU_LIMITE = "⚠ MOLDURA OU LIMITE, NÃO REDE"
#: 🩸 02/10/2026 (H88) — ver `selo_apos_travessa_de_esteira`.
MARCA_TRAVESSA_DE_ESTEIRA = "⚠ ROLETES/TRAVESSAS, NÃO COMPRIMENTO DA ESTEIRA"
#: 🩸 04/10/2026 (E12) — ver `selo_apos_parede_espessa`.
MARCA_PAREDE_ESPESSA = "⚠ PAREDE ESPESSA PELAS DUAS FACES"
#: 🩸 04/10/2026 (E14) — ver `selo_apos_grade_de_tabela`.
MARCA_GRADE_DE_TABELA = "⚠ GRADE DE TABELA, NÃO REDE"
#: 🩸 05/10/2026 (E07) — ver `selo_apos_faixa_de_paralelas`.
MARCA_FAIXA_DE_PARALELAS = "⚠ FAIXA DE PARALELAS, NÃO METRO"
#: 🩸 12/10/2026 — ver `selo_apos_numero_do_quadro`.
MARCA_NUMERO_DO_QUADRO = "⚠ NÚMERO DO QUADRO"
#: 🩸 19/10/2026 — ver `selo_apos_layer_desligado`.
MARCA_LAYER_DESLIGADO = "⚠ LAYER DESLIGADO NO DESENHO"
#: 🩸 17/11/2026 — ver `selo_apos_bloco_fora_das_pranchas`.
MARCA_BLOCO_FORA_DAS_PRANCHAS = "⚠ PEÇA FORA DAS PRANCHAS"
#: 🩸 19/11/2026 — ver `selo_apos_bloco_descartado`.
MARCA_BLOCO_DESCARTADO = "⚠ BLOCO QUE O MOTOR NÃO CONTOU"
#: 🩸 14/12/2026 — ver `selo_apos_bloco_de_indicacao`.
MARCA_BLOCO_DE_INDICACAO = "⚠ SÍMBOLO DE INDICAÇÃO"
#: 🩸 16/12/2026 — ver `linha_da_base_de_referencia_repetida`.
MARCA_BASE_DE_REFERENCIA_REPETIDA = "⚠ MESMA BASE EM OUTRA PRANCHA"
MARCAS_DE_REBAIXAMENTO = (MARCA_NUMERO_DO_QUADRO, MARCA_LAYER_DESLIGADO,
                          MARCA_BLOCO_FORA_DAS_PRANCHAS, MARCA_BLOCO_DESCARTADO,
                          MARCA_BLOCO_DE_INDICACAO, MARCA_BASE_DE_REFERENCIA_REPETIDA,
                          MARCA_PECA_SEM_BLOCO, MARCA_LAYER_SEM_NOME, MARCA_TUBO_FACE_DUPLA,
                          MARCA_CONTORNO_DE_PECA, MARCA_MOLDURA_OU_LIMITE,
                          MARCA_TRAVESSA_DE_ESTEIRA, MARCA_PAREDE_ESPESSA, MARCA_GRADE_DE_TABELA,
                          MARCA_FAIXA_DE_PARALELAS,
                          MARCA_IDENTIDADE_PALPITE,
                          MARCA_PLANTA_REPETIDA, MARCA_LIDO_DE_TEXTO, MARCA_SOMA, MARCA_CARIMBO,
                          MARCA_MENOS_PAREDE, MARCA_UNIDADE_DE_CONTAGEM,
                          MARCA_EXTRACAO_COM_RESSALVA, MARCA_QUANTIDADE_RECUPERADA,
                          MARCA_ESCALA_DIVERGENTE, MARCA_ACIMA_DO_QUADRO,
                          MARCA_ESCOPO_MOBILIARIO, MARCA_CONTA_NAO_FECHA)


_RE_ELETRODOMESTICO = _re.compile(
    r"\b(?:fog[ãa]o|cooktop|geladeira|refrigerador|micro-?ondas|lava-?lou[çc]as|"
    r"m[áa]quina de lavar|lavadora|secadora|televisor|frigobar)\b", _re.IGNORECASE)
_RE_E_OBRA_DO_EQUIPAMENTO = _re.compile(
    r"^\s*(?:ponto|tomada|instala[çc][ãa]o|circuito|alimenta[çc][ãa]o|infra|previs[ãa]o|espera)\b",
    _re.IGNORECASE)


def e_mobiliario_ou_equipamento(disciplina, descricao) -> bool:
    """Móvel ou eletrodoméstico — o que costuma ser comprado à parte e ficar
    fora do orçamento de obra.

    📏 28/09/2026 (estudo de leitura, P1a): em 120 dias, linhas de
    "Mobiliário" COM selo revisadas por clientes: 71 rejeitadas × 4 aprovadas
    (69 numa loja: araras e expositores). O número está certo — é contagem do
    desenho —, o que está em dúvida é o escopo. Disciplina "Mobiliário" ou
    eletrodoméstico em qualquer disciplina (o cooktop rejeitado estava em
    "Complementares"); o PONTO/tomada/instalação do equipamento é obra e fica."""
    if "mobili" in str(disciplina or "").lower():
        return True
    d = str(descricao or "")
    return bool(_RE_ELETRODOMESTICO.search(d)) and not _RE_E_OBRA_DO_EQUIPAMENTO.search(d)


_RE_TOTAL_DE_UNIDADES = _re.compile(r"\bTOTAL\b.{0,15}\bUNIDADES\b|\bUNIDADES\b.{0,6}\bTOTAL\b",
                                    _re.IGNORECASE)
_RE_SO_INTEIRO = _re.compile(r"^\s*(\d{1,4})\s*$")


def unidades_do_quadro(textos):
    """Nº TOTAL de unidades escrito no quadro de áreas, ou None.

    🩸 28/09/2026 (job dd52081b, prédio de apartamentos): o quadro do próprio
    projeto dizia "NÚMERO TOTAL DE UNIDADES 22", e a planilha saiu com 41
    cozinhas, 101 vasos e 160 portas, com selo — a mesma unidade estava
    desenhada na planta do pavimento, na tipologia ampliada e em bloco colado.
    `textos` = [(texto, x, y, altura)]. O número vale se estiver na MESMA
    linha do rótulo (|Δy| ≤ 0,8 × a altura) e à direita dele — o mais perto.
    Rótulos com valores diferentes: ambíguo, None."""
    achados = set()
    for rot, rx, ry, rh in textos:
        if not _RE_TOTAL_DE_UNIDADES.search(str(rot or "")):
            continue
        tol = 0.8 * max(float(rh or 0), 1e-9)
        melhor = None
        for txt, x, y, _h in textos:
            m = _RE_SO_INTEIRO.match(str(txt or ""))
            if not m or x <= rx or abs(y - ry) > tol:
                continue
            if melhor is None or x - rx < melhor[0]:
                melhor = (x - rx, int(m.group(1)))
        if melhor and melhor[1] >= 2:
            achados.add(melhor[1])
    return achados.pop() if len(achados) == 1 else None


_RE_ITEM_DE_COZINHA = _re.compile(
    r"\b(?:cuba|pia)\b[^|;]{0,40}\bcozinha\b|\bfog[ãa]o\b|\bcooktop\b|\bgeladeira\b|\brefrigerador\b",
    _re.IGNORECASE)


def e_item_de_cozinha(descricao) -> bool:
    """Peça que existe UMA por cozinha: cuba/pia de cozinha, fogão, cooktop,
    geladeira."""
    return bool(_RE_ITEM_DE_COZINHA.search(str(descricao or "")))


def cozinhas_acima_das_unidades(n_cozinhas, unidades) -> bool:
    """Cozinhas contadas além do que o quadro de áreas declara: a mesma unidade
    foi desenhada mais de uma vez. Folga de max(2, 25%) pra cozinha de área
    comum (salão de festas, apoio). É RAZÃO: só alerta e tira o selo — o
    número fica (regra nº3)."""
    try:
        n, u = float(n_cozinhas or 0), int(unidades or 0)
    except (TypeError, ValueError):
        return False
    return u >= 2 and n > u + max(2, (u + 3) // 4)


#: 🩸 27/09/2026 (estudo de leitura, item 4) — VÍNCULO DE MODELO: outro
#: arquivo do Revit/IFC colado como bloco ("LUC-ARQ-001-MOD-TIP_rvt",
#: "CENTRAL_rvt-1-PLANTA", "_vinculo__rvt-5-TORRE") virava peça com ✓ — "módulo
#: de fachada 51 un ✓", "cozinha padrão 1 un ✓". É o contêiner do modelo de
#: outra disciplina, não uma peça. Pelo SUFIXO: "IFC-Corrimão" (prefixo) é
#: elemento de verdade importado de IFC e fica fora.
MARCA_VINCULO_DE_MODELO = "⚠ VÍNCULO DE MODELO"
_RE_VINCULO_DE_MODELO = _re.compile(
    r"(?:_rvt|_ifc)(?=$|[-\s'’\"),;.\]])|_vinculo_", _re.IGNORECASE)


def e_vinculo_de_modelo(texto) -> bool:
    """O nome (ou a observação) traz um bloco que é vínculo de modelo?"""
    return bool(_RE_VINCULO_DE_MODELO.search(str(texto or "")))


# 🩸 30/09/2026 — H13 do estudo do acervo: o vínculo do Revit DA MESMA
# disciplina é o CONTEÚDO, não o contexto. Uma implantação "construir e demolir"
# trazia o prédio inteiro dentro do vínculo de arquitetura: 16 linhas, 0 medidas,
# e "fornecimento e instalação de toldo 3 un" — os 3 toldos estavam marcados
# DEMOLIR. O `project_type` do job não diz a disciplina (é sempre o que o cliente
# escolheu); quem diz é o CÓDIGO no nome do arquivo e no nome do vínculo.
_CODIGO_DE_DISCIPLINA = {
    "ARQ": "ARQ", "HID": "HID", "HIDR": "HID", "HS": "HID", "ELE": "ELE", "ELET": "ELE",
    "EST": "EST", "ES": "EST", "CLI": "CLI", "HVAC": "CLI", "CLF": "CLF", "AIT": "AIT",
    "MET": "MET", "MAD": "MAD", "INC": "INC", "PCI": "INC", "GAS": "GAS", "SPDA": "SPDA",
    "TEL": "TEL", "FUN": "FUN",
}


def disciplina_do_nome(nome) -> str:
    """O código de disciplina escrito no nome ('' se nenhum ou ambíguo).

    "XYZ-ABC-HID-ALOJ-GO" → HID; "ABC_ES_EX_HT" → EST. 🪤 "ES" de 2 letras
    também é a sigla do estado ("VITORIA-ES-ARQ"): só vale se nenhum código de
    3+ letras aparece. Dois códigos diferentes no mesmo nome → ''."""
    toks = [t for t in _re.split(r"[^A-Za-z0-9]+", str(nome or "").upper()) if t]
    achados = [t for t in toks if t in _CODIGO_DE_DISCIPLINA]
    longos = {_CODIGO_DE_DISCIPLINA[t] for t in achados if len(t) >= 3}
    if longos:
        return longos.pop() if len(longos) == 1 else ""
    curtos = {_CODIGO_DE_DISCIPLINA[t] for t in achados}
    return curtos.pop() if len(curtos) == 1 else ""


MARCA_PECA_NO_VINCULO = "⚠ PEÇA DE DENTRO DO VÍNCULO"
_RE_CITA_VINCULO = _re.compile(r"v[íi]nculo", _re.IGNORECASE)


def selo_apos_peca_no_vinculo(conf, obs, quantity, unit, contagens, nomes):
    """(conf, obs, rebaixou) — a contagem da peça de DENTRO do vínculo não sai ✓.

    🩸 30/09/2026 (H13). Quem escolhe a vista (só a planta) e a instância (só o
    bloco com conteúdo, uma vez) é heurística sobre o jeito do Revit exportar —
    um engano conta a peça em dobro. Até medir em produção, a contagem vai pra
    IA como base e sai laranja. `contagens` = as quantidades por peça; `nomes` =
    os nomes das peças (minúsculos)."""
    if conf != "confirmado" or not contagens:
        return conf, obs, False
    if str(unit or "").strip().lower() not in _UNIDADES_DE_BLOCO:
        return conf, obs, False
    try:
        q = float(quantity)
    except (TypeError, ValueError):
        return conf, obs, False
    if q <= 0 or abs(q - round(q)) > 1e-6 or int(round(q)) not in contagens:
        return conf, obs, False
    o = str(obs or "")
    if not (_RE_CITA_VINCULO.search(o) or any(n and n in o.lower() for n in (nomes or ()))):
        return conf, obs, False
    return ("estimado",
            MARCA_PECA_NO_VINCULO + " — contada dentro do modelo vinculado do Revit (uma vez por "
            "instância, só na vista de planta): confira a quantidade no projeto. " + o, True)


# 🩸 29/09/2026 (caso 18c57c3c): "Dispositivo elétrico tipo WN — 23 un" e "W-FFF
# — 23 un" (as marcas de NEUTRO e de FASES que o diagrama põe em cada circuito) e
# "Caixa de revisão elétrica (C-REV) — 2 un ✓" (a etiqueta de revisão "01" do
# desenho). Anotação do desenho virou peça na planilha do cliente.
# 📏 Medido no acervo antes: "bloco só de 1–3 traços" pegaria VIGA_3_1, GUARDA-
# CORPO e "CONDU. C" — peças de verdade. O que separa a marca é o NOME: sigla sem
# nenhuma palavra que nomeie peça (≥ 4 letras). No acervo sobram só WN, W-FFF e
# um bloco colado A$C… de 2 traços.
_RE_REVISAO_DO_DESENHO = _re.compile(
    r"(?:^|[^A-Z0-9])REV(?:[^A-Z]|$)|REVIS[AÃ]O|NUVEM", _re.IGNORECASE)
# 🩸 30/09/2026 (H29 do estudo do acervo; em produção, conta de casa de 22/07:
# "símbolo de condutor FASE 109 un CONFIRMADO", mais NEUTRO 14, TERRA 24 e
# RETORNO 16). As marcas de condutor que a planta elétrica põe em cada trecho de
# eletroduto — FASE e RETORNO (1 traço), NEUTRO e TERRA (2 traços) — são blocos
# com a FUNÇÃO no nome, palavra de ≥ 4 letras, e escapavam da regra da sigla.
# Nome = a função (com "cond"/"condutor" na frente, singular ou plural) E
# desenho só de 1–3 LINE. Caixa de terra (retângulo = polilinha) e haste
# (círculo) não são só LINE → continuam peça.
_RE_FUNCAO_DE_CONDUTOR = _re.compile(
    r"^(?:cond(?:utor(?:es)?)?[\s._-]*)?(?:fase|neutro|terra|retorno|protecao)s?$")
# 🩸 30/09/2026 (varredura do estudo do acervo, 127 DXF): a regra da SIGLA
# marcava PEÇA num sprinkler — X1 (104), X2 (88), X3 (85) no layer SPK são as
# conexões dos bicos (X1 + X2 = 192 ≈ 201 bicos), e IF/IP1/IC2 são acessórios
# atravessados no tubo (HPLU100, PVC, HAF). Tudo o que a regra marcou em layer
# de tubulação era peça; nenhuma marca de verdade do acervo mora lá (as de
# fiação ficam em layer de ELÉTRICA; a cruz do eixo em PILAR_EIXOS; o _H0 do TQS
# no 224). Decide pela MAIORIA das inserções (≥ 80%): o X3 tem 3 de 85 no pilar.
_RE_LAYER_DE_TUBULACAO = _re.compile(
    r"spk|sprink|c?pvc|haf|hplu|ppr|pead|esgot|tubula|[aá]gua|hidr[aá]ul|pluvi|hidrante",
    _re.IGNORECASE)
# 🪤 "incêndio" NÃO entra: o alarme de incêndio (SDAI) é ELÉTRICA, e a marca
# de fiação dele pode morar num layer "INCÊNDIO" — soltá-la viraria peça.
_TUBULACAO_MAIORIA = 0.8


def insercoes_em_tubulacao(camadas) -> bool:
    """≥ 80% das inserções do bloco em layer de tubulação/sprinkler?"""
    try:
        tot = sum(int(v) for v in (camadas or {}).values())
        em = sum(int(v) for k, v in (camadas or {}).items()
                 if _RE_LAYER_DE_TUBULACAO.search(str(k)))
    except (TypeError, ValueError):
        return False
    return tot > 0 and em >= _TUBULACAO_MAIORIA * tot


def nota_de_bloco_de_anotacao(nome, assinatura="", camadas=None) -> str:
    """A nota da linha do bloco quando ele é ANOTAÇÃO do desenho ('' se não é).

    Revisão: "REV" como sigla (C-REV, REV_01), REVISÃO, NUVEM — em qualquer bloco.
    Marca: definição só de LINE (1–3) E nome sem palavra de ≥ 4 letras (WN,
    W-FFF) — ou nome que é a FUNÇÃO de um condutor (fase, neutro, terra,
    retorno, proteção). Anônimo (*U/*X) fica de fora: o nome dele não diz
    nada, pra nenhum lado.
    `camadas` ({layer: inserções}): inserido na maioria (≥ 80%) em layer de
    TUBULAÇÃO/sprinkler, a marca não vale — ali os traços são conexão.
    """
    n = str(nome or "").strip()
    if not n or n.startswith("*"):
        return ""
    if _RE_REVISAO_DO_DESENHO.search(n):
        return ("  ⚠ ETIQUETA/NUVEM DE REVISÃO do desenho — NÃO é peça: não conte "
                "como quantidade")
    tipos = {}
    for parte in str(assinatura or "").split("|"):
        if ":" in parte and not parte.startswith("bb:"):
            t, _, q = parte.partition(":")
            try:
                tipos[t] = tipos.get(t, 0) + int(q)
            except ValueError:
                return ""
    if set(tipos) == {"LINE"} and 1 <= tipos["LINE"] <= 3 \
            and not insercoes_em_tubulacao(camadas):
        if _RE_FUNCAO_DE_CONDUTOR.match(_minusculo_sem_acento(n).strip()):
            return ("  ⚠ MARCA DE CONDUTOR (fase/neutro/terra/retorno) em traços — MARCA "
                    "DE ANOTAÇÃO do desenho (fiação): não conte como peça")
        if not any(len(p) >= 4 for p in _re.findall(r"[^\W\d_]+", n)):
            return ("  ⚠ SÓ TRAÇOS e sigla sem nome de peça — MARCA DE ANOTAÇÃO do desenho "
                    "(fiação, eixo, chamada): não conte como peça")
    return ""


def marca_de_rebaixamento(obs) -> str:
    """A marca de rebaixamento que a observação carrega ('' se nenhuma)."""
    t = str(obs or "")
    return next((m for m in MARCAS_DE_REBAIXAMENTO if m in t), "")

#: 🩸 27/09/2026 — a dúvida SOBRE O NÚMERO (ou sobre o que ele é) que a IA
#: escreveu na observação. Colhida das 28 promoções da chave ainda no ar na
#: semana de 20–27/09 (20 delas traziam uma destas) e das que os clientes
#: rejeitaram. 🪤 Só dúvida do NÚMERO: "a associação à largura do leito deve
#: ser confirmada" é dúvida de especificação e não entra; "pintura das duas
#: faces" é o serviço, não dúvida — só "contém/soma ambas as faces" é.
#: 🩸 27/09 (revisão): "cotas confirmam a escala" é garantia — só o PEDIDO
#: ("confirmar/confirme a escala") é dúvida; "piso sobreposto" é o serviço —
#: só sobreposição de desenho/planta/layer é dúvida.
_RE_RESSALVA_DO_NUMERO = _re.compile(
    r"confirm(?:ar|e)\s+(?:a\s+)?escala|escala\s+(?:incorreta|errada|suspeita)"
    r"|unidade\s+(?:do\s+desenho\s+)?suspeita"
    r"|marcad[oa]\s+como\s+estimad|marcar\s+(?:como\s+)?estimad"
    r"|conferir\s+a\s+grandeza"
    r"|(?:layer|acabamento)\s+mist[oa]"
    r"|(?:cont[ée]m|inclui|soma)\s+(?:as\s+)?(?:ambas\s+as|duas)\s+faces"
    r"|sobreposi[çc]|(?:plantas?|layers?|desenhos?|vistas?|pranchas?)\s+sobrepost"
    r"|multiplicad|duplicad|duplica[çc]|dupla\s+contagem|em\s+dobro"
    r"|provavelmente\s+(?:um\s+)?s[íi]mbolo|s[íi]mbolo\s+d[ae]\s+legenda"
    r"|elemento\s+de\s+legenda"
    r"|valor\s+(?:muito\s+)?(?:pequeno|baixo|alto)"
    r"|pode\s+(?:incluir|estar|conter|ser\s+(?:trecho|elemento|s[íi]mbolo|legenda|detalhe))"
    r"|maior\s+que\s+(?:a|o)\s+(?:cozinha|sala|ambiente|[áa]rea|terreno|lote|planta)"
    r"|confirmar\s+se\s+(?:o|a)\s+(?:valor|comprimento|[áa]rea|quantidade|n[úu]mero)",
    _re.IGNORECASE)
#: "sem sobreposição", "não há duplicação": ressalva NEGADA é garantia — mas só
#: nesta família. 🪤 27/09 (revisão): "não é possível confirmar a escala" e
#: "sem cotas para confirmar a escala" são a dúvida mais natural que existe; a
#: negação valendo pra tudo deixava a chave promover justamente essas.
_RE_NEGA_A_RESSALVA = _re.compile(r"\b(?:n[ãa]o|sem|nenhum\w*)\b[^.;|]{0,15}$",
                                  _re.IGNORECASE)
_RE_RESSALVA_QUE_SE_NEGA = _re.compile(
    r"sobrepos|multiplicad|duplica|dupla\s+contagem|em\s+dobro", _re.IGNORECASE)
#: A nota que a deduplicação de m² escreve na linha que ela MANTÉM (main.py,
#: "mais brando — informativo"): fala das OUTRAS linhas, não desta. As outras
#: levam "⚠ Possível sobreposição: outro item…" — essa continua barrando.
_RE_NOTA_DA_VENCEDORA = _re.compile(
    r"⚠\s*\d+\s+outros\s+itens\s+m²\s+do\s+mesmo\s+layer\s+'[^']*'\s+marcados\s+"
    r"como\s+estimado\s+\(poss[íi]vel\s+sobreposi[çc][ãa]o:[^)]*\)", _re.IGNORECASE)


def ressalva_do_numero(obs) -> str:
    """O trecho em que a observação duvida do próprio número ('' se não há)."""
    t = _RE_NOTA_DA_VENCEDORA.sub(" ", str(obs or ""))
    for m in _RE_RESSALVA_DO_NUMERO.finditer(t):
        if (_RE_RESSALVA_QUE_SE_NEGA.match(m.group(0))
                and _RE_NEGA_A_RESSALVA.search(t[:m.start()])):
            continue
        return m.group(0)
    return ""


#: 🩸 02/11/2026 (job 0b572906): "Bancada… 43,60 ml" saiu com ✓ MEDIDO num banho
#: em que a pedra tem 1,30 m, com a IA escrevendo na mesma linha que o número
#: "não representa comprimento físico total". Bater com o layer prova que o
#: número é do layer. Aqui a dúvida é outra: se o layer é a peça. Em 58 promoções
#: de cliente desde 28/09, 18 (10 de 19 projetos) diziam isso por escrito.
_RE_RESSALVA_DA_PECA = _re.compile(
    r"inclui\s+(?:todos|todas|degraus|representa|linhas|espelhos|patamares)"
    r"|m[úu]ltipl[ao]s\s+(?:vistas|cortes)"
    r"|planta\s+repetida"
    r"|pode\s+dobrar|desenhad[ao]s?\s+pel[ao]s\s+(?:duas|2)\s+faces"
    r"|n[ãa]o\s+representa|provavelmente\s+fragmento|pode\s+ser\s+parcial"
    r"|estimad[ao]\s+igual|\bproxy\b"
    r"|padr[õo]es\s+(?:mistos|diferentes)|acabamentos?\s+mistos"
    r"|pode\s+(?:representar|corresponder)",
    _re.IGNORECASE)


def ressalva_da_peca(obs) -> str:
    """O trecho em que a observação duvida que o layer seja a peça ('' se não há)."""
    t = str(obs or "")
    for m in _RE_RESSALVA_DA_PECA.finditer(t):
        if not _RE_NEGA_A_RESSALVA.search(t[:m.start()]):
            return m.group(0)
    return ""


#: 🩸 27/09/2026 — o começo do que as duas PORTAS de promoção escrevem na
#: observação (chave do selo e tabela impressa). Quem roda depois delas (o
#: retrato do selo) precisa saber que a linha foi promovida com prova própria.
PREFIXO_SELO_DA_CHAVE = "✓ MEDIDO — "
PREFIXO_SELO_DA_TABELA = "✓ MEDIDO da tabela impressa — "


def promovida_por_uma_porta(obs) -> bool:
    """A linha ganhou o selo por uma das portas (chave ou tabela impressa)?"""
    t = str(obs or "")
    return t.startswith(PREFIXO_SELO_DA_CHAVE) or t.startswith(PREFIXO_SELO_DA_TABELA)

#: Grandeza que cada unidade aceita como prova. `m³` e `kg` ficam de FORA de
#: propósito: o motor não mede volume nem peso — ele mede comprimento, área e
#: contagem. Volume é sempre área×espessura ou seção×comprimento, e a
#: espessura/seção vem de texto, não de geometria.
#:
#: 🩸 23/09/2026 — CONTAGEM SAIU. A 1ª versão aceitava "un" e promoveu 564
#: linhas em 7 jobs em 23 h, quase todas por COINCIDÊNCIA: contagem é inteiro
#: pequeno (1, 2, 4, 6) e sempre há algum bloco com o mesmo número. Porta
#: corta-fogo = 6 "medido no layer Vaga estacionamento"; elevador = 2 "Pilar
#: 27×100"; seis itens = 1 no mesmo pilar 25×90 (job 686981c9). É o mesmo
#: aviso que a régua da tabela, logo abaixo, já fazia — e a chave não herdou.
_PROVA_POR_UNIDADE = {
    "m": "comprimento", "ml": "comprimento", "m.l.": "comprimento",
    "m²": "area", "m2": "area", "m^2": "area",
}

#: Rótulo curto demais pra ser identidade: layer "0", "E", "J", "p1" aparecem
#: em qualquer texto e "citar" um deles não diz de onde veio o número.
_ROTULO_MINIMO = 3


def _rotulo_citado(rotulo, obs):
    """A observação da PRÓPRIA linha cita o layer/bloco que mediu o número?

    🔑 A prova é o par (número, dono do número). Bater só o número com
    qualquer rótulo do arquivo é coincidência com cara de medição.
    """
    r = str(rotulo or "").strip().lower()
    if len(r) < _ROTULO_MINIMO:
        return False
    t = str(obs or "").lower()
    ini = t.find(r)
    while ini >= 0:
        antes = t[ini - 1] if ini > 0 else " "
        depois = t[ini + len(r)] if ini + len(r) < len(t) else " "
        # borda: "A-WALL" não pode valer dentro de "A-WALL-PATT"
        if not (antes.isalnum() or antes in "-_") and \
                not (depois.isalnum() or depois in "-_"):
            return True
        ini = t.find(r, ini + 1)
    return False


def _bate(a, b, tol=0.005):
    """Dois números medem a mesma coisa? Tolerância relativa de 0,5%."""
    try:
        a, b = float(a), float(b)
    except (TypeError, ValueError):
        return False
    if a <= 0 or b <= 0:
        return False
    return abs(a - b) <= tol * max(a, b)


def prova_da_geometria(quantity, unit, obs, indice):
    """A geometria do arquivo prova esta quantidade? Devolve o motivo, ou "".

    O `indice` é o que o MOTOR mediu neste envio, por grandeza:
        {"comprimento": [(layer, metros), ...],
         "area":        [(layer, m2), ...],
         "contagem":    [(bloco, n), ...]}

    🪤 Só a prova DIRETA mora aqui: a quantidade da linha é, ela mesma, um
    número que o motor mediu. É a prova que não depende de interpretar texto
    nenhum — e por isso é a única que basta sozinha.

    🩸 23/09: "um número que o motor mediu" tem que ser medido NO layer que a
    própria linha cita. A 1ª versão aceitava o número de qualquer layer — e
    promoveu por acaso. Contagem saiu de vez (ver `_PROVA_POR_UNIDADE`).
    """
    grandeza = _PROVA_POR_UNIDADE.get(str(unit or "").strip().lower())
    if not grandeza:
        return ""
    if _RE_ADOCAO.search(str(obs or "")):
        return ""
    for rotulo, valor in (indice or {}).get(grandeza, []):
        if layer_is_anotacao(rotulo):
            continue          # letras e setas não são obra (rede de 24/08)
        if layer_is_carimbo(rotulo):
            continue          # a mobília da prancha também não (27/09)
        if not _rotulo_citado(rotulo, obs):
            continue          # número igual de OUTRO layer é acaso (23/09)
        if _bate(quantity, valor):
            return "%s medido no layer '%s' = %s" % (
                grandeza, rotulo, ("%.2f" % float(valor)).replace(".", ","))
    return ""


#: Unidades em que a quantidade É uma contagem de bloco.
_UNIDADES_DE_BLOCO = {"un", "und", "unid", "unidade", "unidades", "pç", "pc",
                      "peca", "peça", "pecas", "peças", "cj", "conj", "par"}
_RE_CITA_BLOCO = _re.compile(r"\b(bloco|blocos|insert|inserts)\b", _re.IGNORECASE)
_RE_FONTE = _re.compile(r"\bfonte\s*:", _re.IGNORECASE)


def _primeira_citacao(nm, tl, desde=0):
    """Posição da 1ª vez que `nm` aparece em `tl` como nome inteiro (sem letra,
    número, _ ou - colado dos lados), a partir de `desde`; -1 se não aparece."""
    for m in _re.finditer(_re.escape(nm), tl):
        if m.start() < desde:
            continue
        antes = tl[m.start() - 1] if m.start() > 0 else " "
        depois = tl[m.end()] if m.end() < len(tl) else " "
        if not (antes.isalnum() or antes in "_-") and \
                not (depois.isalnum() or depois in "_-"):
            return m.start()
    return -1


def bloco_fonte_da_linha(obs, nomes):
    """O bloco de onde a linha tirou o NÚMERO: o primeiro de `nomes` citado
    depois de "Fonte:" — sem "Fonte:" (ou sem bloco depois dele), o primeiro
    citado no texto. Devolve o nome, ou "".

    🩸 29/09/2026 (job 7939350d): "Fonte: 4 INSERTs do bloco 'PULSADOR DE
    CAMPAINHA' − 2 ocorrências identificadas na legenda = 2 un. Confirmar se há
    campainha associada (bloco 'CAMPAINHA PAREDE' resultou em 0 peças…)". O
    aviso de legenda procurava QUALQUER bloco citado com a contagem igual à
    quantidade, achou a campainha (2 inserções, as 2 na legenda) e disse ao
    cliente que o pulsador era só o símbolo da legenda. Das 55 linhas com o
    aviso no banco, 4 citavam o bloco errado — as outras 3 assim: "Fonte: 1
    INSERT do bloco 'CÂMERAS 360°'. […] Bloco 'CAMERA CFTV' (1 INSERT) é
    flagado como símbolo de legenda e não foi contabilizado".
    🔑 A IA escreve a fonte primeiro ("Fonte:" em 75% das linhas de contagem de
    bloco); o bloco citado depois é comparação, exclusão ou pergunta.
    🔑 `nomes` são TODOS os blocos da extração, não só os suspeitos: com a lista
    curta, a câmera não achava 'CÂMERAS 360°' e a 1ª citação virava a errada.
    Mesma posição, dois nomes ('TOMADA' dentro de 'TOMADA BAIXA'): o mais longo.
    """
    tl = str(obs or "").lower()
    cands = [(str(n), str(n or "").strip().lower()) for n in (nomes or ())]
    cands = [(n, nm) for n, nm in cands if len(nm) >= 2]
    mf = _RE_FONTE.search(tl)
    for desde in ((mf.end(), 0) if mf else (0,)):
        melhor = None
        for nome, nm in cands:
            p = _primeira_citacao(nm, tl, desde)
            if p >= 0 and (melhor is None or (p, -len(nm)) < melhor[0]):
                melhor = ((p, -len(nm)), nome)
        if melhor:
            return melhor[1]
    return ""


def contagem_de_bloco_citada(obs, quantity, unit, blocos, todos=None):
    """A linha é a CONTAGEM de um bloco que a extração contou — com o mesmo
    número? Devolve o nome do bloco, ou "".

    🩸 24/09/2026 (filhote ev900daf, job 09e2e640). A IA escreveu "bloco P70,
    72 un. Texto layer TEXTO-02 confirma '0,70 x 2,10'" — o NÚMERO veio do
    bloco; o layer de texto só confirmou a ESPECIFICAÇÃO. A trava de anotação
    (main.py, "LAYER DE ANOTAÇÃO NÃO É OBRA") olha só os LAYERS citados: o
    único era TEXTO-02, e ela rebaixou 72/57/34 portas que batiam com o bloco.
    Em 90 dias: 39 linhas de contagem citando bloco, em 10 projetos.

    🔑 Não basta a palavra "bloco" na observação — a IA escreveria pra fugir
    da trava. A prova é o PAR: o nome de um bloco que a extração contou E a
    quantidade da linha IGUAL à contagem dele. Contagem é número exato: sem
    tolerância.
    🔑 Com `todos` (os nomes de todos os blocos da extração), só vale o bloco
    FONTE da linha (`bloco_fonte_da_linha`): o citado de passagem com o mesmo
    número não conta (29/09, o pulsador e a campainha).
    """
    if str(unit or "").strip().lower() not in _UNIDADES_DE_BLOCO:
        return ""
    t = str(obs or "")
    if not _RE_CITA_BLOCO.search(t):
        return ""
    try:
        q = float(quantity)
    except (TypeError, ValueError):
        return ""
    if q <= 0 or q != int(q):
        return ""
    if todos is not None:
        blocos = blocos or {}
        fonte = bloco_fonte_da_linha(t, set(todos) | set(blocos))
        if fonte not in blocos:
            return ""
        blocos = {fonte: blocos[fonte]}
    tl = t.lower()
    for nome, n in (blocos or {}).items():
        nm = str(nome or "").strip().lower()
        if len(nm) < 2:
            continue
        try:
            if int(n) != int(q):
                continue
        except (TypeError, ValueError):
            continue
        for m in _re.finditer(_re.escape(nm), tl):
            antes = tl[m.start() - 1] if m.start() > 0 else " "
            depois = tl[m.end()] if m.end() < len(tl) else " "
            if not (antes.isalnum() or antes in "_-") and \
                    not (depois.isalnum() or depois in "_-"):
                return str(nome)
    return ""


def grupos_da_contagem_de_blocos(blocos) -> dict:
    """{nome que a seção CONTAGEM DE BLOCOS mostra: [contagem de cada grupo]}.

    O nome é a RAIZ quando a definição tem assinatura ("FAMÍLIA - TIPO-<id>" →
    "FAMÍLIA") e o nome real quando não tem. A mesma raiz com N definições
    diferentes sai em N linhas ("raiz (tipo 1)", "raiz (tipo 2)"…), uma
    contagem cada: a lista traz as N, da maior pra menor.
    🔑 A mesma receita do extrator (`chave_do_grupo_de_bloco`). O bloco com
    largura sai na seção ESQUADRIAS, com o nome real, e fica de fora daqui."""
    soma, assin, esquadria = {}, {}, set()
    for b in (blocos or []):
        nome = getattr(b, "name", "")
        soma[nome] = soma.get(nome, 0) + (getattr(b, "count", 0) or 0)
        assin[nome] = getattr(b, "assinatura", "")
        if (getattr(b, "width_m", 0) or 0) > 0:
            esquadria.add(nome)
    grupos = {}
    for nome, n in soma.items():
        if nome in esquadria:
            continue
        ch = chave_do_grupo_de_bloco(nome, assin.get(nome, ""))
        grupos[ch] = grupos.get(ch, 0) + int(n)
    por_nome = {}
    for (rotulo, _a), n in grupos.items():
        por_nome.setdefault(str(rotulo), []).append(n)
    return {r: sorted(ns, reverse=True) for r, ns in por_nome.items()}


def contagem_somada_de_bloco_citada(obs, quantity, unit, grupos, todos=None):
    """`(nome, modo)` quando o número da linha é a contagem de blocos do nome
    que a seção CONTAGEM DE BLOCOS mostrou pra IA; `("", …)` quando não é.

    🩸 14/12/2026 — planta de alvenaria exportada do Revit. A IA escreveu
    "Fonte: contagem de INSERTs dos blocos <família>. Soma: tipo 1 = 851 un +
    tipo 2 = 257 un + … = 1.130 un. Especificação confirmada pelo texto … (layer
    de texto)". O número é a soma das linhas "família (tipo N)" da contagem de
    blocos; o único LAYER citado é o do texto que confirma a especificação. A
    trava de anotação olha os layers, e `contagem_de_bloco_citada` não livrou:
    ela procura o nome REAL do bloco ("FAMÍLIA - TIPO-<id>-<vista>"), que a IA
    nunca vê — o prompt mostra a raiz — e um número só. Cinco linhas de bloco
    contado saíram com "a linha vem de uma anotação do desenho, não de medição".
    📏 Teto do alcance em 90 dias: 117 linhas de contagem com a marca citando
    bloco, em 41 projetos (o banco não guarda a contagem pra provar cada uma).

    🔑 A prova é o mesmo PAR de sempre, com o nome que a IA leu: `grupos` =
    `grupos_da_contagem_de_blocos`; o bloco FONTE da linha
    (`bloco_fonte_da_linha`) é um desses nomes, e a quantidade é
      · "grupo": a contagem de um dos grupos dele; ou
      · "total": a soma de TODOS os grupos dele (2 ou mais).
    Soma de PARTE dos grupos não prova (`("", "outro_numero")`: o registro
    conta, pra decidir depois). Nome de 1 ou 2 letras não é identidade.
    🚫 Não promove: só diz que o número não veio de anotação. A linha que soma
    tipos segue pela regra da soma, com a frase dela.
    """
    if str(unit or "").strip().lower() not in _UNIDADES_DE_BLOCO:
        return "", ""
    t = str(obs or "")
    if not _RE_CITA_BLOCO.search(t):
        return "", ""
    try:
        q = float(quantity)
    except (TypeError, ValueError):
        return "", ""
    if q <= 0 or q != int(q):
        return "", ""
    grupos = grupos or {}
    fonte = bloco_fonte_da_linha(t, set(grupos) | set(todos or ()))
    ns = grupos.get(fonte) if fonte else None
    if not ns or len(str(fonte).strip()) < _ROTULO_MINIMO:
        return "", ""
    try:
        ns = [int(n) for n in ns]
    except (TypeError, ValueError):
        return "", ""
    if int(q) in ns:
        return str(fonte), "grupo"
    if len(ns) >= 2 and int(q) == sum(ns):
        return str(fonte), "total"
    return "", "outro_numero"


def contagem_somada_livra_da_anotacao(obs, quantity, unit, estado, todos=None) -> bool:
    """A linha fica SEM a marca de anotação porque o número é a contagem de
    blocos da família citada? Só responde sim com a chave ligada.

    `estado` = {"liga": bool, "grupos": {...}, "achados": [...], "outro": int},
    um por arquivo. Desligada (o padrão), ANOTA em `achados` a linha que teria
    livrado ("modo:nome=quantidade") e devolve False: nada muda. `outro` conta
    a linha que cita a família com um número que não é grupo nem total.
    🔑 A decisão inteira mora aqui: o laço do motor não roda em teste.
    """
    try:
        nome, modo = contagem_somada_de_bloco_citada(
            obs, quantity, unit, (estado or {}).get("grupos"), todos=todos)
    except Exception:
        return False
    if not nome:
        if modo == "outro_numero":
            estado["outro"] = int(estado.get("outro") or 0) + 1
        return False
    estado.setdefault("achados", []).append(
        "%s:%s=%d" % (modo, str(nome)[:30], int(float(quantity))))
    return bool(estado.get("liga"))


def selo_apos_amostra_de_legenda(conf, obs, quantity, unit, amostras, blocos):
    """A contagem de bloco que inclui o SÍMBOLO desenhado na legenda não sai
    medida. Devolve `(conf, obs, rebaixou)`.

    `amostras` = {nome do bloco: (contagem, quantas são amostra de legenda)} —
    ver `dwg_extractor.amostras_de_legenda`. `blocos` = todos os blocos da
    extração ({nome: contagem}): só o bloco FONTE da linha decide (29/09 —
    ver `bloco_fonte_da_linha`). Obrigatório de propósito: sem ele a regra
    volta a casar o bloco citado de passagem.

    🩸 26/09/2026, job 32a27efc: "Pilar nasce = 1 un ✓ MEDIDO" em 3 pranchas.
    O único INSERT 'IND PILAR NASCE' de cada folha era o símbolo da coluna
    "LEGENDA PILARES:" — na planta, nenhum. O prompt diz que contagem de bloco
    é MEDIDO, e a trava de anotação olha só LAYER citado (a linha não citava).
    📏 No banco, piso de 21 linhas confirmadas em 6 jobs (1,2% das 1.785
    contagens de bloco confirmadas).

    🔑 A prova é a mesma de `contagem_de_bloco_citada`: a linha cita o bloco E
    a quantidade é IGUAL à contagem (a amostra está dentro do número).
    🔑 O N é PISO, não conta fechada: a regra não acha todo símbolo da legenda
    (rótulo que não repete o nome escapa). 🩸 Revisão de 26/09: 'tomada baixa'
    com as 5 inserções na coluna da LEGENDA, a regra achou 2, e o aviso dizia
    "na planta: 3" — a verdade era 0. Por isso "no máximo M−N"; "nenhuma" só
    quando TODAS as inserções são amostra. E a linha em que a IA DESCONTOU
    (quantidade = M−N) também não sai medida: é conta, e o N pode faltar.
    🚨 SÓ REBAIXA: não mexe na quantidade, não apaga. O aviso vai na FRENTE e o
    nome do bloco no fim (a tela mostra 110 caracteres; nome do Revit tem 60).
    """
    if conf != "confirmado" or not amostras:
        return conf, obs, False
    pares = {}
    for nome, par in amostras.items():
        try:
            m, n = int(par[0]), int(par[1])
        except (TypeError, ValueError, IndexError):
            continue
        if n > 0:
            pares[nome] = (m, n)
    nome = contagem_de_bloco_citada(obs, quantity, unit,
                                    {k: v[0] for k, v in pares.items()},
                                    todos=blocos or {})
    if nome:
        m, n = pares[nome]
        if n >= m:
            abre = "A única inserção contada é" if m == 1 else "As %d inserções contadas são" % m
            planta = "nenhuma"
        else:
            abre = "%d das %d inserções contadas %s" % (n, m, "é" if n == 1 else "são")
            planta = "no máximo %d" % (m - n)
        aviso = ("⚠ %s o SÍMBOLO desenhado na LEGENDA da prancha — na planta: %s "
                 "(bloco '%s'). Confirme a quantidade. " % (abre, planta, nome))
        return "estimado", aviso + str(obs or ""), True
    nome = contagem_de_bloco_citada(obs, quantity, unit,
                                    {k: v[0] - v[1] for k, v in pares.items()},
                                    todos=blocos or {})
    if not nome:
        return conf, obs, False
    m, n = pares[nome]
    aviso = ("⚠ Conta, não leitura: %d inserções menos %d da LEGENDA — a legenda pode "
             "ter outros símbolos que o motor não achou (bloco '%s'). Confirme a "
             "quantidade. " % (m, n, nome))
    return "estimado", aviso + str(obs or ""), True


def raiz_do_nome_do_bloco(nome) -> str:
    """O nome com que o bloco aparece pra IA na CONTAGEM DE BLOCOS (quando a
    definição tem assinatura): "FAMÍLIA - TIPO-<id>" → "FAMÍLIA"; "Viga_12_1" →
    "Viga". Uma receita só — o prompt (`dwg_extractor`) e as regras que casam o
    nome citado pela IA chamam esta."""
    n = str(nome or "")
    if " - " in n:
        return n.split(" - ", 1)[0].strip() or n
    return _re.sub(r"(_\d+)+$", "", n) or n


_RE_CITA_PECA_SEM_BLOCO = _re.compile(r"PE[ÇC]A\s+POR\s+PE[ÇC]A|RET[ÂA]NGULO|C[ÍI]RCULO", _re.IGNORECASE)


def selo_apos_peca_sem_bloco(conf, obs, quantity, unit, contagens):
    """(conf, obs, rebaixou) — a contagem de PEÇA DESENHADA SEM BLOCO não sai ✓.

    🩸 30/09/2026 (filhote evefe9af, job 9a2c5d87). Com a contagem das peças
    no prompt, a IA marcou "confirmado" em 10 linhas: os 776 blocos (certo o
    número), mas também "pilar circular Ø50,6 — 26" (eram balões de VISTA),
    "pilar Ø60 — 10" (bolinhas de eixo) e peças da legenda. O NÚMERO é contado
    no desenho; o que a peça É sai da leitura da legenda — é inferência, e o
    prompt já pedia 'estimado'. Aqui a régua decide: se a quantidade é a
    contagem de um grupo de peças sem bloco e a observação cita a peça
    (retângulo/círculo/peça por peça), sai laranja com o motivo.
    `contagens` = as quantidades dos grupos (`objetos_sem_bloco` da extração).
    """
    if conf != "confirmado" or not contagens:
        return conf, obs, False
    if str(unit or "").strip().lower() not in _UNIDADES_DE_BLOCO:
        return conf, obs, False
    try:
        q = float(quantity)
    except (TypeError, ValueError):
        return conf, obs, False
    if q <= 0 or abs(q - round(q)) > 1e-6 or int(round(q)) not in contagens:
        return conf, obs, False
    if not _RE_CITA_PECA_SEM_BLOCO.search(str(obs or "")):
        return conf, obs, False
    return ("estimado",
            MARCA_PECA_SEM_BLOCO + " — o número foi contado no desenho, mas o que a peça é "
            "(bloco, pilar, furo, luminária) saiu da leitura da legenda: confira. " + str(obs or ""),
            True)


_RE_LAYER_SO_NUMERO = _re.compile(r"\blayer\s*['\"]?(\d+)['\"]?(?![\w.-])", _re.IGNORECASE)


def selo_apos_layer_sem_nome(conf, obs, unit, layers_com_nome):
    """(conf, obs, rebaixou) — comprimento/área de layer SEM NOME ("205") que a
    própria IA marcou "confirmado" volta a estimado.

    🩸 30/09/2026 (filhote evefe9af): "Comprimento linear de paredes = 265,99 m
    ✓" era o layer "205" — os EIXOS. A chave do selo já não promove layer sem
    nome (`layer_sem_nome`), mas a IA marca "confirmado" por conta própria, e a
    régua que lê layer da observação só enxerga nome com letra. Se a linha é de
    m/m² e só cita layer de número, o serviço é inferência.
    """
    if conf != "confirmado" or layers_com_nome:
        return conf, obs, False
    if str(unit or "").strip().lower() not in _PROVA_POR_UNIDADE:
        return conf, obs, False
    m = _RE_LAYER_SO_NUMERO.search(str(obs or ""))
    if not m:
        return conf, obs, False
    return ("estimado",
            MARCA_LAYER_SEM_NOME + " ('%s') — o nome não diz o que o traço é: o comprimento foi "
            "medido, mas o serviço é leitura nossa; confira. " % m.group(1) + str(obs or ""),
            True)


def selo_apos_tubo_em_face_dupla(conf, obs, unit, layers_citados, layers_face_dupla):
    """(conf, obs, rebaixou) — comprimento de layer de TUBO desenhado pelas duas
    paredes (`dwg_extractor.tubos_em_face_dupla`) não sai medido.

    🩸 30/09/2026 (H34): "tubulação hidrossanitária 1.056 ml CONFIRMADO" era a
    soma das duas paredes do P-PIPE do Revit (≈ 530 m de tubo), e o cliente
    aprovou. SÓ REBAIXA e avisa: não divide por 2 — num feixe de tubos lado a
    lado não dá pra saber, trecho a trecho, qual linha é a parede de qual tubo.
    """
    hit = _marcado_na_linha(conf, obs, unit, layers_citados, layers_face_dupla)
    if not hit:
        return conf, obs, False
    return ("estimado",
            MARCA_TUBO_FACE_DUPLA + " ('%s') — o layer traz as DUAS paredes de cada tubo: "
            "o comprimento do tubo é cerca da METADE; confira. " % hit + str(obs or ""),
            True)


def selo_apos_contorno_de_peca(conf, obs, unit, layers_citados, layers_contorno):
    """(conf, obs, rebaixou) — metro de layer de CONEXÃO que é o contorno das
    peças desenhadas em bloco (`dwg_extractor.layers_de_contorno_de_peca`) não
    sai medido.

    🩸 01/10/2026 (H76): "conexões para eletroduto 376,8 ml ✓" eram 988
    conduletes de 0,38 m de contorno cada, também contados em un. SÓ REBAIXA e
    avisa — a quantidade de peça é a contagem, que já existe em outra linha.
    """
    hit = _marcado_na_linha(conf, obs, unit, layers_citados, layers_contorno)
    if not hit:
        return conf, obs, False
    return ("estimado",
            MARCA_CONTORNO_DE_PECA + " ('%s') — o número é o contorno das peças "
            "desenhadas (conexões, conduletes, caixas), não comprimento de rede: a "
            "quantidade dessas peças é a CONTAGEM em un. " % hit + str(obs or ""),
            True)


def selo_apos_moldura_ou_limite(conf, obs, unit, layers_citados, layers_moldura):
    """(conf, obs, rebaixou) — metro de layer que é, na maior parte, lado de
    retângulo grande (`dwg_extractor.layers_de_moldura_ou_limite`) não sai medido.

    🩸 01/10/2026 (H79): "ramais secundários 12.642 ml ✓" eram, em 72 %, os
    lados do limite da obra repetido. SÓ REBAIXA e avisa — a rede de verdade
    que mora no mesmo layer não se separa trecho a trecho com segurança.
    """
    hit = _marcado_na_linha(conf, obs, unit, layers_citados, layers_moldura)
    if not hit:
        return conf, obs, False
    return ("estimado",
            MARCA_MOLDURA_OU_LIMITE + " ('%s') — a maior parte desse comprimento são os "
            "lados de retângulos grandes (moldura da folha, limite de obra ou de lote): "
            "confira quanto é a rede de verdade. " % hit + str(obs or ""),
            True)


def selo_apos_layer_desligado(conf, obs, unit, layers_citados, layers_desligados):
    """(conf, obs, rebaixou) — metro ou m² de layer DESLIGADO ou CONGELADO no
    desenho (`dwg_extractor`: `layers_desligados_medidos`) não sai medido.

    🩸 19/10/2026 (paisagismo de 15/10): "Área total de pavimentação 2.791,14 m²
    ✓" era o contorno do layer de piso que o projetista DESLIGOU — não aparece
    em nenhuma prancha impressa, e o extrator mede o modelo inteiro. 📏 60 dias:
    5 jobs de cliente com > 50 m² em layer desligado; 2 planilhas usaram o
    número (uma ✓, esta). SÓ REBAIXA e avisa: desligado pode ser rascunho, base
    de outro projeto ou o que o projetista só escondeu pra imprimir.
    """
    hit = _marcado_na_linha(conf, obs, unit, layers_citados, layers_desligados)
    if not hit:
        return conf, obs, False
    return ("estimado",
            MARCA_LAYER_DESLIGADO + " ('%s') — esse layer está desligado ou congelado no "
            "arquivo: o que está nele não aparece na prancha impressa. Confira se faz "
            "parte do projeto antes de usar o número. " % hit + str(obs or ""),
            True)


def selo_apos_travessa_de_esteira(conf, obs, unit, layers_citados, layers_esteira):
    """(conf, obs, rebaixou) — metro de layer de ESTEIRA que é, na maior parte,
    peças curtas — roletes, travessas, caixas — soltas ou lado a lado em escada
    (`dwg_extractor.layers_esteira_por_travessa`) não sai medido.

    🩸 02/10/2026 (H88): um layout de fábrica entregou "esteira 999,31 ml ✓" e
    "543,19 ml ✓": a soma de TODAS as linhas dos layers, e lá estavam roletes,
    travessas e caixas de ~2 m — o comprimento da esteira era ~60 m. O ✓
    veio da IA citando o comprimento do layer. SÓ REBAIXA e avisa: o
    comprimento de verdade (bordas ou eixo) não se separa com segurança.
    """
    hit = _marcado_na_linha(conf, obs, unit, layers_citados, layers_esteira)
    if not hit:
        return conf, obs, False
    return ("estimado",
            MARCA_TRAVESSA_DE_ESTEIRA + " ('%s') — a maior parte desse comprimento são "
            "peças curtas (roletes, travessas, caixas) soltas ou lado a lado, não o "
            "comprimento da esteira: confira pelo eixo ou pelas bordas. " % hit + str(obs or ""),
            True)


#: grafias de metro que a IA escreve e nenhuma das duas tabelas conhece — só para
#: a TRAVA rebaixar (a chave do selo continua só com `_PROVA_POR_UNIDADE`)
_COMPRIMENTO_SO_NA_TRAVA = frozenset({"m.l", "mt", "metro linear", "metros lineares", "m lin",
                                      "m. lin", "lm", "m l"})


def unidade_de_comprimento_na_trava(unit) -> bool:
    """A unidade da linha é metro, pra uma trava que só REBAIXA? Lê as duas
    tabelas ("m", "ml", "m.l.", "metro", "metros", "mts", "m linear") e as
    grafias soltas ("m.l", "mt", "metro linear", "m lin", "lm"), sem caixa,
    espaço a mais nem ponto no fim."""
    u = " ".join(str(unit or "").split()).lower()
    # 🩸 04/10 (verificação do e8fb03c): "m." e "ml." escapavam — o ponto no
    # fim só era tirado pra lista solta, não pras duas tabelas
    for v in (u, u.rstrip(".")):
        if _PROVA_POR_UNIDADE.get(v) == "comprimento" or grandeza_da_unidade(v) == "comprimento":
            return True
        if v in _COMPRIMENTO_SO_NA_TRAVA:
            return True
    return False


#: nome de layer feito SÓ de letras (e espaço): "FOLHA", "Alvenaria", "Margem Externa"
_RE_NOME_SO_LETRAS = _re.compile(r"^[^\W\d_]+(?:\s+[^\W\d_]+)*$")


#: o que abre o nome depois de "layer": aspas, parêntese, aspas angulares
_ABRE_NOME = "['\"“”‘’`(«]"
_RE_PALAVRA_LAYER = _re.compile(r"(?i)\b(?:layers?|camadas?)\b")
_RE_SEPARADOR_DE_LISTA = _re.compile(r"\s*(?:,|/|\+|\be\b)\s*")
#: onde a lista de layers depois de "layers" acaba: '=', ';', '.', ':' ou número
_RE_FIM_DA_LISTA = _re.compile(r"[=;\n]|\.\s|\s\d|:\s*\d")
_TIRA_DO_ITEM = " :'\"“”‘’`()«»"


def _citado_como_layer(nome, obs) -> bool:
    """O nome (só de letras) aparece onde a observação CITA um layer:
    - logo depois de "layer"/"camada" — com ':' ou '=', aspas, '(' ou '«'
      opcionais, ou "layer de <palavra> NOME" ("layer de parede ALVENARIA");
    - como item da LISTA depois de "layers"/"camadas" ("layers PAREDE e
      ALVENARIA", "Layers: ALVENARIA, FOLHA", "layers PAREDE/ALVENARIA");
    - seguido de "(layer)";
    - seguido de "= número" ou ": número" ("Fonte: ALVENARIA = 120 m").
    🩸 04/10 (medido nas observações da produção): aspas soltas NÃO bastam
    ("pontos em posição 'Parede'"), nem a caixa alta ("S ABERTURA NA
    ALVENARIA", "AS PAREDES ONDE…" vêm de texto do desenho citado)."""
    palavras = str(nome or "").split()
    if not palavras:
        return False
    n = r"\s+".join(_re.escape(p) for p in palavras)
    texto = str(obs or "")
    if _re.search(
            r"(?i)(?:\blayers?\b|\bcamadas?\b)\s*(?:de\s+[^\W\d_]+\s+)?[:=]?\s*" + _ABRE_NOME + r"?\s*"
            + n + r"(?![\w-])"
            r"|(?<![\w-])" + n + r"\s*\(\s*(?:layer|camada)\s*\)"
            r"|(?<![\w-])" + n + r"\s*" + _ABRE_NOME.replace("(", ")").replace("«", "»")
            + r"?\s*[=:]\s*\d", texto):
        return True
    alvo = " ".join(palavras)
    for m in _RE_PALAVRA_LAYER.finditer(texto):
        lista = _RE_FIM_DA_LISTA.split(texto[m.end():], 1)[0]
        itens = [" ".join(i.strip(_TIRA_DO_ITEM).split()) for i in _RE_SEPARADOR_DE_LISTA.split(lista)]
        itens = [i for i in itens if i]
        if not itens:
            continue
        # o último item pode trazer o verbo junto ("layers PAREDE e ALVENARIA somam")
        if alvo in itens[:-1] or itens[-1] == alvo or itens[-1].startswith(alvo + " "):
            return True
    return False


def layer_marcado_citado(obs, layers_citados, marcados) -> str:
    """O layer MARCADO que a observação da linha cita ('' se nenhum).

    🩸 04/10/2026 (revisão do E12, medido no acervo): o leitor de layers da
    observação (`main._layers_da_obs`) corta o nome com espaço, acento, ponto,
    '$' ou que começa com '-' ("ARQ_PAREDE EQUIPAMENTOS" → "ARQ_PAREDE") e não
    vê a observação sem a palavra "layer". Se ele não achar o layer marcado,
    procura cada layer marcado no texto, o nome mais longo primeiro:
    - nome com hífen, sublinhado, ponto, '$' ou dígito: em qualquer lugar, com
      borda (`_rotulo_citado`, a régua da chave do selo: "A-WALL" não vale
      dentro de "A-WALL-PATT");
    - nome SÓ de letras: só onde a observação CITA layer (`_citado_como_layer`:
      depois de "layer"/"camada", item da lista de layers, "(layer)", "= número";
      aspas soltas NÃO bastam). 🩸 Medido em linhas ✓ reais: o layer marcado
      "FOLHA" casava "conforme folha ELE-000" e derrubava 5 linhas de OUTROS
      layers; "Alvenaria" marcado faria o mesmo com qualquer "alvenaria".
    Quem usa isto só REBAIXA."""
    mk = {str(x).strip().upper() for x in (marcados or ())}
    if not mk:
        return ""
    hit = next((str(ly) for ly in (layers_citados or ()) if str(ly).strip().upper() in mk), "")
    if hit:
        return hit
    # caixa e acento não importam: "layer 'alvenária'" cita o layer "ALVENARIA"
    texto = _minusculo_sem_acento(str(obs or ""))
    for ly in sorted(marcados, key=lambda s: -len(str(s))):
        nome = _minusculo_sem_acento(str(ly).strip())
        if _RE_NOME_SO_LETRAS.match(nome):
            if _citado_como_layer(nome, texto):
                return str(ly)
        elif _rotulo_citado(nome, texto):
            return str(ly)
    return ""


def _grandeza_do_selo(unit):
    """'comprimento' / 'area' / … pra uma trava que só REBAIXA: metro em
    qualquer grafia (`unidade_de_comprimento_na_trava`), e o resto pela tabela
    da chave (m², m2, m^2) ou pela de grandeza (m2.)."""
    if unidade_de_comprimento_na_trava(unit):
        return "comprimento"
    u = " ".join(str(unit or "").split()).lower()
    return _PROVA_POR_UNIDADE.get(u) or grandeza_da_unidade(u)


def _marcado_na_linha(conf, obs, unit, layers_citados, marcados,
                      grandezas=("comprimento", "area")) -> str:
    """A porta comum das travas por layer marcado — tubo/eletroduto em face
    dupla (H34/H75), contorno de peça (H76), moldura ou limite (H79), rolete/
    travessa de esteira (H88), parede grossa pelas faces (E12), grade de
    tabela (E14), faixa de paralelas (E07): a linha
    CONFIRMADA, na grandeza da trava, que cita um layer marcado → o layer
    ('' = a trava não age).

    🩸 04/10/2026 (revisão do E12, medido no acervo): cada trava achava o
    layer só pelo leitor da observação, que corta o nome com espaço, acento,
    ponto, '$' ou '-' no começo — 53 layers do H79 em 15 jobs ("BORDAS
    ESPESSAS", "Margem Externa", "…$0$…"), 2 do H76, 13 dos 47 do E12 — e só
    conhecia m/ml/m.l. Agora o nome inteiro (`layer_marcado_citado`) e o metro
    em qualquer grafia. Cada trava mantém a grandeza que tinha: as irmãs
    antigas, metro e m²; o E12, só metro."""
    if conf != "confirmado" or not marcados:
        return ""
    if _grandeza_do_selo(unit) not in grandezas:
        return ""
    return layer_marcado_citado(obs, layers_citados, marcados)


def selo_apos_parede_espessa(conf, obs, unit, layers_citados, layers_espessa):
    """(conf, obs, rebaixou) — COMPRIMENTO de layer de parede em que paredes de
    mais de 40 cm somam as duas faces (`dwg_extractor.parede_espessa_na_soma`)
    não sai medido.

    🩸 04/10/2026 (E12): "Parede de alvenaria/concreto 647,88 ml ✓" num
    estacionamento de ~218 m; com o eixo do H73, a soma de hoje é 347,9 — a
    parede de 50 cm do perímetro conta as duas faces — e ia ✓ de novo. SÓ
    REBAIXA e avisa: não divide (a face pode ser de duas paredes de linha
    única com um vão no meio). Área (m²) do layer não é tocada: a hachura da
    parede não conta face.
    """
    # só COMPRIMENTO (a hachura da parede não conta face)
    hit = _marcado_na_linha(conf, obs, unit, layers_citados, layers_espessa, ("comprimento",))
    if not hit:
        return conf, obs, False
    return ("estimado",
            MARCA_PAREDE_ESPESSA + " ('%s') — há paredes de mais de 40 cm desenhadas pelas "
            "duas faces e a soma conta as DUAS: o comprimento das paredes é menor; confira "
            "pelo eixo. " % hit + str(obs or ""),
            True)


def selo_apos_grade_de_tabela(conf, obs, unit, layers_citados, layers_tabela):
    """(conf, obs, rebaixou) — COMPRIMENTO de layer que é, em boa parte, a grade
    de uma tabela desenhada (`dwg_extractor.layers_grade_de_tabela`) não sai
    medido.

    🩸 04/10/2026 (E14): "tubulação 1.285,22 ml ✓" (em dois jobs do mesmo
    projeto) era, em 94–99 %, as linhas da tabela de SIMBOLOGIA desenhada no
    layer da rede. SÓ REBAIXA e avisa: a rede de verdade que more no mesmo
    layer não se separa com segurança. Área (m²) do layer não é tocada: o
    quadro de áreas pode estar no layer de parede, e a hachura dele é medida.
    """
    # só COMPRIMENTO (a hachura do layer é medida)
    hit = _marcado_na_linha(conf, obs, unit, layers_citados, layers_tabela, ("comprimento",))
    if not hit:
        return conf, obs, False
    return ("estimado",
            MARCA_GRADE_DE_TABELA + " ('%s') — a maior parte desse comprimento são as linhas "
            "de uma tabela desenhada (legenda, simbologia ou quadro): confira quanto é a rede "
            "de verdade. " % hit + str(obs or ""),
            True)


def selo_apos_faixa_de_paralelas(conf, obs, unit, layers_citados, layers_faixa):
    """(conf, obs, rebaixou) — COMPRIMENTO de layer desenhado como FAIXA de
    linhas paralelas (`dwg_extractor.layers_em_faixa_de_paralelas`) não sai
    medido.

    🩸 05/10/2026 (E07): uma eletrocalha em faixas de 9 e 17 linhas a 25 mm
    somava 1.058,79 m contra ~111 m de eixo; com a unidade provada, a chave
    promovia a ✓. SÓ REBAIXA e avisa: o comprimento de verdade (a faixa uma
    vez) não se separa com segurança. Área (m²) do layer não é tocada.
    """
    hit = _marcado_na_linha(conf, obs, unit, layers_citados, layers_faixa, ("comprimento",))
    if not hit:
        return conf, obs, False
    return ("estimado",
            MARCA_FAIXA_DE_PARALELAS + " ('%s') — desenhado como faixa de linhas paralelas "
            "(preenchimento): a soma conta cada linha da faixa, o comprimento não foi medido. "
            % hit + str(obs or ""),
            True)


def selo_apos_planta_repetida(conf, obs, quantity, unit, copiados, blocos, contagens=None):
    """A contagem de um bloco que aparece nas CÓPIAS da planta não sai medida.
    Devolve `(conf, obs, rebaixou)`.

    `copiados` = os tipos de bloco que o detector de planta repetida achou em
    cópia (`dwg_extractor.copias_em_sombra`, chave `nomes`); `blocos` = todos os
    blocos da extração ({nome: contagem}) — só o bloco FONTE da linha decide.

    🩸 29/09/2026 (job 6437838e). O DWG elétrico tinha a planta-base desenhada 5
    vezes no modelo, uma por prancha de disciplina. Pia 10 (real 2), bacia 10
    (2), vaga PNE 5 (1): tudo o que é da base aparecia 5×; o que é da disciplina
    (70 luminárias, 14 tomadas de força), 1×. Com a unidade certa as cotas
    provam a escala e a contagem inflada saía ✓ MEDIDO.
    🔑 SÓ REBAIXA (Pedro, 29/09): não divide, não apaga. Pode ser vista temática
    da mesma planta (conte uma vez) ou andar repetido (a soma está certa) — só
    quem conhece o projeto decide; o aviso diz as duas.
    🔑 O tipo que NÃO foi achado em cópia fica como está: é o que mora numa
    vista só (os símbolos da disciplina).
    """
    if conf != "confirmado" or not copiados:
        return conf, obs, False
    blocos = blocos or {}
    # A IA cita o nome que o prompt mostrou — a RAIZ ("Asta con bandera T3", não
    # "Asta con bandera T3 - Planta-flat-1-flat-1"): as duas formas valem.
    todos = dict(blocos)
    for n, c in blocos.items():
        r = raiz_do_nome_do_bloco(n)
        if r != n:
            todos[r] = todos.get(r, 0) + c
    alvo = {}
    for n in copiados:
        if n not in blocos:
            continue
        alvo[n] = blocos[n]
        r = raiz_do_nome_do_bloco(n)
        if r != n:
            alvo[r] = alvo.get(r, 0) + blocos[n]
    nome = contagem_de_bloco_citada(obs, quantity, unit, alvo, todos=todos)
    if not nome and contagens:
        # 🩸 06/12/2026 (chave COPIA_ENTRE_VISTAS_DO_REVIT; sem ela `contagens`
        # vem vazio e nada muda). No export do Revit a IA cita a raiz com o
        # número do GRUPO que o prompt mostra ("raiz (tipo 1): 12 un") — que
        # não é a soma dos nomes reais em cópia. `contagens` = {raiz: números
        # dos grupos com peça em cópia + o total da raiz}. A prova segue sendo o
        # par: o bloco FONTE da linha e o número exato.
        try:
            q = int(float(quantity))
        except (TypeError, ValueError):
            q = None
        cand = {r: q for r, ns in contagens.items() if q is not None and q in ns and r in todos}
        if cand:
            nome = contagem_de_bloco_citada(obs, quantity, unit, cand, todos=todos)
    if not nome:
        return conf, obs, False
    aviso = ("%s: a contagem pode somar a mesma peça em mais de uma cópia — se as cópias "
             "forem andares diferentes, a soma está certa; se forem vistas da mesma planta, "
             "conte uma vez (bloco '%s'). Confirme a quantidade. "
             % (MARCA_PLANTA_REPETIDA, nome))
    return "estimado", aviso + str(obs or ""), True


def selo_apos_bloco_descartado(conf, obs, quantity, unit, descartados, blocos):
    """A linha que repete a contagem de um bloco que o motor DESCARTOU não sai
    medida. Devolve `(conf, obs, rebaixou)`.

    `descartados` = {nome: inserções} dos blocos dinâmicos que a extração jogou
    fora (`procedencia_blocos["dinamicos"]`, a lista que o prompt mostra);
    `blocos` = os blocos que a extração CONTOU ({nome: contagem}).

    🩸 19/11/2026. Num prédio, o motor deixou fora as janelas dinâmicas (a folha
    de janelas de 3 a 11 folhas — o quadro somava 29) e a IA leu a lista de
    descartados e escreveu "67 INSERTs do bloco dinâmico '…' (CONTAGEM DE
    BLOCOS)" com selo de medido: 97 janelas ✓. Já no ar: luminária 337,
    condulete 115. 🔑 SÓ REBAIXA: o número pode até estar certo, mas não passou
    por filtro nenhum (anotação, cópia no mesmo ponto, prancha). O bloco que a
    extração contou com o mesmo nome não é tocado.
    """
    if conf != "confirmado" or not descartados:
        return conf, obs, False
    blocos = blocos or {}
    alvo = {}
    for n, c in descartados.items():
        if n in blocos or not str(n or "").strip():
            continue
        try:
            alvo[str(n)] = int(c)
        except (TypeError, ValueError):
            continue
    if not alvo:
        return conf, obs, False
    todos = dict(blocos)
    todos.update(alvo)
    nome = contagem_de_bloco_citada(obs, quantity, unit, alvo, todos=todos)
    if not nome:
        return conf, obs, False
    # o essencial nos primeiros 110 caracteres (é o que a revisão mostra)
    aviso = ("%s: o número repete a lista de blocos dinâmicos que ficaram FORA da "
             "contagem (bloco '%s') — não passou pelos filtros. Confira nas pranchas. "
             % (MARCA_BLOCO_DESCARTADO, nome))
    return "estimado", aviso + str(obs or ""), True


# 🩸 14/12/2026 — prédio com a planta dentro de bloco. O símbolo que APONTA a
# porta corta-fogo no desenho (bloco com nome de indicação) saiu como a própria
# peça em mais de dez linhas, de 13 a 122 un, seis com selo de medido. A marca
# aponta a peça: pode haver mais de uma por peça (uma em cada vista), ou
# nenhuma. 📏 90 dias, pelo banco (piso: só a linha que traz o nome logo depois
# de "bloco"): 28 linhas de contagem citando bloco com nome assim, 13 com selo,
# em até 8 projetos ("indicador de subida/descida/passagem" do eletroduto,
# "ind. de acesso", "ind. pilar nasce").
# 🔑 Só o nome que COMEÇA por IND / IND. / INDICADOR / INDICAÇÃO, com separador
# depois: "INDIVIDUAL", "INDUÇÃO", "INDUSTRIAL" e "INDESQ2" não são. "Símbolo"
# e "seta" ficam de fora de propósito: o símbolo de vaga pintado no piso e a
# seta de fluxo são serviço.
_RE_NOME_DE_INDICACAO = _re.compile(
    r"^\s*ind(?:ica(?:dor(?:es)?|cao|coes))?(?=$|[\s._\-])")


def nome_de_bloco_de_indicacao(nome) -> bool:
    """O nome do bloco diz que ele é a marca que APONTA uma peça ("IND. PCF",
    "IND PILAR NASCE", "Indicador de subida")?"""
    return bool(_RE_NOME_DE_INDICACAO.match(_minusculo_sem_acento(str(nome or ""))))


def selo_apos_bloco_de_indicacao(conf, obs, quantity, unit, nomes):
    """A contagem cujo bloco FONTE é um símbolo de indicação não sai medida.
    Devolve `(conf, obs, rebaixou)`.

    `nomes` = todos os nomes de bloco que a IA pode ter citado: os reais da
    extração e os que a CONTAGEM DE BLOCOS mostra
    (`grupos_da_contagem_de_blocos`). Só o bloco FONTE da linha decide
    (`bloco_fonte_da_linha`): o símbolo citado de passagem não rebaixa.
    🔑 SÓ REBAIXA: o número é a contagem das marcas e pode até coincidir com o
    das peças; quem confere é a pessoa. Não mexe na quantidade, não apaga.
    O essencial vai nos primeiros 110 caracteres (é o que a revisão mostra).
    """
    if conf != "confirmado" or not nomes:
        return conf, obs, False
    if str(unit or "").strip().lower() not in _UNIDADES_DE_BLOCO:
        return conf, obs, False
    t = str(obs or "")
    if not _RE_CITA_BLOCO.search(t):
        return conf, obs, False
    fonte = bloco_fonte_da_linha(t, nomes)
    if not fonte or not nome_de_bloco_de_indicacao(fonte):
        return conf, obs, False
    aviso = ("%s: o bloco contado ('%s') tem nome de marca que APONTA a peça no "
             "desenho, não de peça. Uma peça pode ter mais de uma marca, ou nenhuma: "
             "confira a quantidade. " % (MARCA_BLOCO_DE_INDICACAO, str(fonte)[:40]))
    return "estimado", aviso + t, True


# ── A PEÇA DA REFERÊNCIA COLADA, REPETIDA DE PRANCHA EM PRANCHA (16/12/2026) ──
# 🩸 job e33d2e6f: três pranchas com a mesma base colada como referência; a peça
# de dentro dela saiu em três linhas (236, 236 e 708 = 3 inserções da base), uma
# com selo. O extrator lê um arquivo por vez e mostra à IA as peças de dentro
# dos blocos (`procedencia_blocos.aninhados`): cada prancha conta a base de novo.
# 📏 90 dias, 247 projetos com CAD, pelo texto da observação: peça de bloco
# aninhado citada em 2+ pranchas do mesmo projeto = 32 blocos em 9 projetos. Em
# 21 deles (3 projetos, 3 clientes, 65 linhas, 39 com selo) o nome tem "$0$" (o
# que o AutoCAD põe na peça de uma referência colada) e a quantidade se repete
# igual entre as pranchas. Nos outros 11 (6 projetos) não há "$0$" e a
# quantidade muda de prancha pra prancha (640 e 650; 21, 24, 35 e 74): são
# pranchas diferentes, não repetição. Por isso a régua pede os DOIS sinais.
# 🛑 NASCE DESLIGADA: BASE_DE_REFERENCIA_REPETIDA_REBAIXA=1 tira o selo e
# avisa; com 0 só conta (`motor:base-de-referencia-repetida`).
_SEPARADOR_DE_REFERENCIA_COLADA = "$0$"
_SUFIXO_DE_LAYER_DESLIGADO = " (desl)"


def pecas_de_referencia_repetidas(arqs) -> dict:
    """As peças de dentro de referência colada que aparecem com a MESMA
    contagem em 2+ arquivos do envio: {nome minúsculo: {"nome", "contagens",
    "arquivos", "iguais"}}.

    `arqs` = um dict por arquivo, com `aninhados` = {bloco pai: {peça: n}} (o
    `procedencia_blocos.aninhados` do extrator). `contagens` traz uma por
    arquivo em que a peça aparece; `iguais` = em quantos arquivos a contagem
    mais comum se repete. 🪤 O nome vem cortado em 30 caracteres pelo
    extrator, que é como a IA o lê e o cita.
    """
    por_peca = {}
    for a in (arqs or []):
        an = a.get("aninhados") if isinstance(a, dict) else None
        if not isinstance(an, dict):
            continue
        do_arquivo = {}
        for filhos in an.values():
            if not isinstance(filhos, dict):
                continue
            for filho, n in filhos.items():
                nome = str(filho or "")
                if nome.endswith(_SUFIXO_DE_LAYER_DESLIGADO):
                    nome = nome[:-len(_SUFIXO_DE_LAYER_DESLIGADO)]
                nome = nome.strip()
                if _SEPARADOR_DE_REFERENCIA_COLADA not in nome:
                    continue
                try:
                    n = int(n)
                except (TypeError, ValueError):
                    continue
                if n > 0:
                    do_arquivo[nome] = do_arquivo.get(nome, 0) + n
        for nome, n in do_arquivo.items():
            por_peca.setdefault(nome.lower(), {"nome": nome, "contagens": []})[
                "contagens"].append(n)
    repetidas = {}
    for chave, d in por_peca.items():
        c = d["contagens"]
        iguais = max(c.count(v) for v in set(c))
        if iguais >= 2:
            repetidas[chave] = {"nome": d["nome"], "contagens": sorted(c),
                                "arquivos": len(c), "iguais": iguais}
    return repetidas


def nomes_das_pecas_aninhadas(arqs) -> list:
    """Todas as peças de dentro de bloco que a IA leu no envio (repetidas ou
    não), sem o sufixo de layer desligado. É a lista em que
    `bloco_fonte_da_linha` procura a fonte: com a lista curta, a peça citada de
    passagem virava a fonte (armadilha de 29/09)."""
    nomes = set()
    for a in (arqs or []):
        an = a.get("aninhados") if isinstance(a, dict) else None
        for filhos in (an.values() if isinstance(an, dict) else ()):
            for filho in (filhos if isinstance(filhos, dict) else ()):
                nome = str(filho or "")
                if nome.endswith(_SUFIXO_DE_LAYER_DESLIGADO):
                    nome = nome[:-len(_SUFIXO_DE_LAYER_DESLIGADO)]
                if nome.strip():
                    nomes.add(nome.strip())
    return sorted(nomes)


def linha_da_base_de_referencia_repetida(obs, quantity, unit, repetidas, nomes=None) -> str:
    """A linha é a contagem de uma peça de `pecas_de_referencia_repetidas`?
    Devolve o aviso pro cliente, ou "".

    Só a peça FONTE da linha decide (`bloco_fonte_da_linha`, entre `nomes` =
    `nomes_das_pecas_aninhadas`), e só com o número de uma das pranchas ou a
    soma de todas: a peça citada de passagem não conta.
    🔑 O aviso não manda descontar: a mesma quantidade em pranchas diferentes
    também acontece em pavimento tipo. Quem conhece o projeto decide.
    O essencial vai nos primeiros 110 caracteres (é o que a revisão mostra).
    """
    if not repetidas:
        return ""
    if str(unit or "").strip().lower() not in _UNIDADES_DE_BLOCO:
        return ""
    try:
        q = float(quantity)
    except (TypeError, ValueError):
        return ""
    if q <= 0 or abs(q - round(q)) > 1e-6:
        return ""
    fonte = bloco_fonte_da_linha(
        obs, list(nomes or ()) + [d["nome"] for d in repetidas.values()])
    d = repetidas.get(str(fonte).lower()) if fonte else None
    if not d:
        return ""
    q = int(round(q))
    c = d["contagens"]
    if q not in c and q != sum(c):
        return ""
    # o número da própria linha, quando é ele que se repete; senão o mais comum
    n = q if c.count(q) >= 2 else max(sorted(set(c)), key=c.count)
    return ("%s: a peça '%s' aparece com %d un em %d arquivos deste envio. Ela está "
            "dentro de um arquivo de referência colado no desenho, então pode ser a "
            "mesma base repetida em cada prancha: confira antes de somar as linhas. "
            % (MARCA_BASE_DE_REFERENCIA_REPETIDA, d["nome"][:40], n, c.count(n)))


def selo_apos_bloco_fora_das_pranchas(conf, obs, quantity, unit, fora, blocos):
    """A contagem de um tipo de bloco com a maior parte das inserções FORA de
    toda janela das pranchas não sai medida. Devolve `(conf, obs, rebaixou)`.

    `fora` = {nome: [fora, total]} (`dwg_extractor.blocos_fora_das_pranchas`);
    `blocos` = todos os blocos da extração ({nome: contagem}).

    🩸 17/11/2026: DWG de mercado com 74 % do desenho fora das pranchas — porta
    de madeira 45 ✓ MEDIDO, e o PDF do mesmo projeto mostra bem menos. A cópia
    de trabalho editada não é cópia exata, então `selo_apos_planta_repetida`
    não a via. 🔑 SÓ REBAIXA (mesma decisão de 29/09): o que está fora pode ser
    desenho legítimo que não foi pra prancha — quem conhece o projeto decide.
    """
    if conf != "confirmado" or not fora:
        return conf, obs, False
    blocos = blocos or {}
    todos = dict(blocos)
    for n, c in blocos.items():
        r = raiz_do_nome_do_bloco(n)
        if r != n:
            todos[r] = todos.get(r, 0) + c
    alvo, quanto = {}, {}
    for n, ft in fora.items():
        if n not in blocos:
            continue
        alvo[n] = blocos[n]
        quanto[n] = ft
        r = raiz_do_nome_do_bloco(n)
        if r != n:
            alvo[r] = alvo.get(r, 0) + blocos[n]
            quanto.setdefault(r, ft)
    nome = contagem_de_bloco_citada(obs, quantity, unit, alvo, todos=todos)
    if not nome:
        return conf, obs, False
    try:
        f, t = (int(x) for x in quanto.get(nome, (0, 0)))
        quem = "%d das %d peças contadas estão" % (f, t) if t else "parte das peças contadas está"
    except (TypeError, ValueError):
        quem = "parte das peças contadas está"
    # o essencial nos primeiros 110 caracteres (é o que a revisão mostra)
    aviso = ("%s: %s em desenhos que nenhuma prancha mostra. Se for cópia de trabalho, "
             "versão antiga ou outra base, a soma está alta — confira nas pranchas "
             "(bloco '%s'). " % (MARCA_BLOCO_FORA_DAS_PRANCHAS, quem, nome))
    return "estimado", aviso + str(obs or ""), True


#: a partir desta fração do layer fora de toda janela, a linha entra no log
_FORA_DA_LINHA_MIN_FRACAO = 0.2


def fora_das_pranchas_da_linha(unit, layers, fora_por_layer):
    """Quanto da linha de m/m² vem de desenho FORA das pranchas — SÓ MEDE.

    `layers` = os layers que a observação cita (`main._layers_da_obs`, em
    maiúsculas); `fora_por_layer` = `dwg_extractor.medida_fora_por_layer`
    ({'m': {LAYER: [fora, total]}, 'm2': {...}}; só traz layer com ≥ 1 fora).

    Devolve None quando a linha não é de comprimento/área ou não cita layer
    (não conta como testada); senão `(passou, layer, fora, total)` com o layer
    citado de MAIOR fração fora — `passou` quando ela é ≥ 20 %. Layer citado
    que não está no registro tem nada fora.

    📏 22/11/2026 — DWG de reforma: parede nova 101,83 m pelo layer, 34,46 m
    dele na planta das pranchas. A contagem já tem regra
    (`selo_apos_bloco_fora_das_pranchas`); o metro e o m² não. Isto conta
    quantas linhas assim existem antes de qualquer regra (Pedro, 22/11).
    """
    u = str(unit or "").strip().lower()
    g = "m" if u in ("m", "ml") else "m2" if u in ("m²", "m2") else None
    if g is None or not layers:
        return None
    tab = (fora_por_layer or {}).get(g) or {}
    melhor = (0.0, "", 0.0, 0.0)
    for ly in layers:
        ft = tab.get(str(ly or "").upper())
        if not ft:
            continue
        try:
            f, t = float(ft[0]), float(ft[1])
        except (TypeError, ValueError, IndexError):
            continue
        fr = f / t if t > 0 else 0.0
        if fr > melhor[0]:
            melhor = (fr, str(ly).upper(), round(f, 1), round(t, 1))
    fr, ly, f, t = melhor
    return (fr >= _FORA_DA_LINHA_MIN_FRACAO, ly, f, t)


def ressalva_da_planta_repetida(copias) -> str:
    """Texto da ressalva quando o desenho tem a planta repetida ('' se não).

    Entra nas ressalvas de ESCALA (m/m²/m³ não saem medidos): o comprimento de
    um layer e a área de uma hachura somam as cópias. A contagem é decidida por
    tipo, em `selo_apos_planta_repetida`."""
    try:
        vet = (copias or {}).get("vetores") or []
        pecas = int((copias or {}).get("pecas") or 0)
    except Exception:
        return ""
    if not vet or pecas <= 0:
        return ""
    return ("a mesma planta aparece repetida no desenho (%d peça(s) em cópia, %d "
            "deslocamento(s)) — comprimento de layer e área de hachura somam as cópias"
            % (pecas, len(vet)))


# ══════════════════════════════════════════════════════════════════════════
#  O NÚMERO DO QUADRO NÃO É CONTAGEM (12/10/2026)
# ══════════════════════════════════════════════════════════════════════════
#: 🩸 12/10/2026 — achado na revisão da seção QUADROS COM QUANTIDADE, antes de
#: ela subir. A seção manda a IA ficar com a quantidade do QUADRO, marcar
#: 'estimado' e citar a contagem do desenho na observação. Se a IA marca
#: 'confirmado' mesmo assim, a rede de procedência (`selos_sem_geometria`) NÃO
#: rebaixa: "contagem de blocos", "bloco 'PA6' = 13 un", "13 inserções do
#: bloco", "seção ESQUADRIAS … 13 un" e "hachura" são prova de geometria e têm
#: precedência sobre a palavra "quadro". A linha saía com 12 (o número ESCRITO
#: pelo projetista), selo ✓ MEDIDO, e a observação dizendo que a contagem deu
#: 13 — provado com as funções reais em 6 de 10 redações testadas.
#: 🔑 A régua não depende da redação da IA: usa o que o motor LEU. Rebaixa só
#: com as três juntas —
#:   (a) a linha está 'confirmado' e a observação cita um quadro de QUANTIDADE
#:       (`cita_quadro_de_quantidade`: não o painel elétrico nem o objeto; e
#:       não o de aço, que tem a exceção dele, `_cita_o_quadro_de_aco`);
#:   (b) a quantidade é a de alguma linha dos quadros lidos NESTE arquivo
#:       (`quantidades_dos_quadros`), no arredondamento da planilha (2 casas);
#:   (c) nenhuma geometria citada dá o MESMO número: nem a contagem do bloco
#:       fonte da linha (`_o_bloco_fonte_conta_o_mesmo`), nem o layer citado
#:       (`prova_da_geometria`). Quadro e desenho batendo, o ✓ fica — é medida.
#: 📏 No passado (12/10): nas planilhas já entregues dos 17 jobs do acervo com
#: quadro lido, 9 linhas confirmadas citam "quadro" — todas contagem de bloco
#: com o quadro citado só pra CONFIRMAR a especificação, ou quadro ELÉTRICO; 2
#: têm quantidade igual à de uma linha de quadro do arquivo, e nas 2 o bloco
#: fonte conta o mesmo: a régua não rebaixaria nenhuma.
#: 🪤 Sem chave própria: sem quadro lido não há quantidade pra comparar, e o
#: registro só existe com QUADRO_COM_QUANTIDADE ligada.
#: 🚨 SÓ REBAIXA: não mexe na quantidade, não apaga.
_RE_CITA_QUADRO = _re.compile(r"\bquadros?\b", _re.IGNORECASE)
#: 🩸 12/10/2026 (revisão, antes de subir): "quadro" também é o PAINEL elétrico
#: e o objeto. Em prancha de elétrica a linha "Quadro de distribuição QD-1 — 1
#: un" cita "quadro" por ser o próprio item; o arquivo costuma ter lista de
#: material (um quadro de quantidade lido) e "1" é linha de quase todo quadro —
#: bastava a IA não citar o bloco fonte pra linha ganhar "é a quantidade que o
#: projetista escreveu no quadro": frase falsa pro cliente. A condição (a) é
#: citar quadro de QUANTIDADE: o "quadro" que NÃO vem seguido, em até 2
#: palavras, de um destes sentidos nem de sigla de painel (QD…, QG…, QL…, QF…).
#: Se TODAS as citações da observação são desses sentidos, a régua não age.
#: 🪤 A pontuação fecha a janela ("QUADRO 1: … distribuição" é quadro de
#: quantidade), e "quadro geral" só é painel quando não é "geral DE alguma
#: coisa" que não seja tensão, força, distribuição, luz ou energia — "QUADRO
#: GERAL DE ÁREAS" é título de quadro de quantidade.
_RE_QUADRO_QUE_NAO_E_DE_QUANTIDADE = _re.compile(
    r"quadros?(?:\s+[^\s.;:|()]+){0,2}?\s+"
    r"(?:el[ée]tric[oa]s?|distribui[çc][ãa]o|cargas?|for[çc]a|luz|ilumina[çc][ãa]o|tomadas?|comandos?"
    r"|medi[çc][ãa]o|medidor(?:es)?|energia|automa[çc][ãa]o|bombas?|telefonia|terminal|terminais"
    r"|disjuntor(?:es)?|branco|negro|avisos?|vidro"
    r"|gera(?:l|is)(?!\s+d[eao]s?\s+(?!baixa|m[ée]dia|alta|for[çc]a|distribui|luz|energia|bt\b))"
    r"|Q[DGLF][A-Z0-9]*(?:[-.][A-Z0-9]+)*)(?![\wÀ-ÿ])",
    _re.IGNORECASE)


def cita_quadro_de_quantidade(obs) -> bool:
    """A observação cita um quadro que pode ser de QUANTIDADE ("QUADRO 1",
    "quadro de esquadrias", "conforme quadro")? Falso se não cita "quadro", ou
    se todas as citações são de painel elétrico / objeto ("quadro de
    distribuição", "quadro QGBT", "quadro branco")."""
    t = str(obs or "")
    return any(not _RE_QUADRO_QUE_NAO_E_DE_QUANTIDADE.match(t, m.start())
               for m in _RE_CITA_QUADRO.finditer(t))


#: 🩸 12/10/2026 — a lista de sentidos sozinha NÃO tirava as 3 linhas de painel
#: do passado: a observação diz "não representa quadro físico adicional",
#: "quadros novos vs existentes" e cita um bloco 'CJ QUADROS'. O que as três
#: têm em comum é que o ITEM da linha é um quadro — "Quadro de força", "Kit de
#: quadros", "Indicação de quadro elétrico": "quadro" entre as 3 primeiras
#: palavras da DESCRIÇÃO. A descrição que cita o quadro de quantidade lá no fim
#: ("Janela maxim-ar — dimensões a confirmar no quadro de esquadrias") não.
_RE_O_ITEM_E_UM_QUADRO = _re.compile(r"^\W*(?:[\wÀ-ÿ.-]+\W+){0,2}quadros?\b", _re.IGNORECASE)


def _sem_os_nomes_de_bloco(obs, blocos) -> str:
    """A observação sem os NOMES DE BLOCO que trazem a palavra "quadro" ('CJ
    QUADROS'): nome de bloco citado não é citação de quadro. 🪤 Só o nome que
    tem mais do que a palavra — um bloco chamado "QUADRO" ou "QUADRO 1" não
    pode apagar a citação "QUADRO 1" da seção."""
    t = str(obs or "")
    for nome in (blocos or {}):
        nm = str(nome or "").strip()
        if (_RE_CITA_QUADRO.search(nm)
                and len(_re.sub(r"[\W_]", "", _RE_CITA_QUADRO.sub("", nm))) >= 2):
            t = _re.sub(_re.escape(nm), " ", t, flags=_re.IGNORECASE)
    return t


_RE_NUMERO_NO_COMECO = _re.compile(r"^\s*(\d{1,3}(?:\.\d{3})+(?:,\d+)?|\d+(?:[.,]\d+)?)")
_RE_SO_MILHAR = _re.compile(r"^\d{1,3}(?:\.\d{3})+$")


def numero_escrito_no_quadro(texto):
    """O número de uma célula de quantidade de quadro, como o projetista a
    escreveu: "12", "12 un", "12,00", "148,50 m²", "1.250" (milhar), "2.404,96".
    None quando a célula não é só uma quantidade ("V", "ver projeto", "2 x 3")
    ou é zero. A régua do que é quantidade é a do leitor (`_RE_QQ_NUMERO`)."""
    s = str(texto or "")
    if not _RE_QQ_NUMERO.match(s):
        return None
    m = _RE_NUMERO_NO_COMECO.match(s)
    if not m:
        return None
    n = m.group(1)
    if "," in n:
        n = n.replace(".", "").replace(",", ".")
    elif _RE_SO_MILHAR.match(n):
        n = n.replace(".", "")
    try:
        v = float(n)
    except ValueError:
        return None
    return v if v > 0 else None


def quantidades_dos_quadros(registro) -> list:
    """Os NÚMEROS das linhas dos quadros que o motor leu no arquivo (o registro
    é o `metadata["quadros_com_quantidade"]` da extração), sem repetição e em
    2 casas. Registro ausente ou estranho → []."""
    out = set()
    try:
        for q in (registro or {}).get("quadros") or []:
            for linha in q.get("linhas") or []:
                v = numero_escrito_no_quadro(linha.get("q"))
                if v is not None:
                    out.add(round(v, 2))
    except Exception:
        return []
    return sorted(out)


def _o_bloco_fonte_conta_o_mesmo(obs, q, unit, blocos) -> bool:
    """O bloco de onde a linha tirou o número (`bloco_fonte_da_linha`) tem, na
    extração, a MESMA contagem que a quantidade?

    🪤 Não exige a palavra "bloco" (como `contagem_de_bloco_citada` exige): a
    seção ESQUADRIAS do prompt lista "nome: N un" e a IA cita assim ("seção
    ESQUADRIAS — 'janela 1.4: 1 un'"). Aqui o erro caro é rebaixar a contagem
    de verdade e dizer ao cliente que ela é "do quadro" — "1" e "2" são linha
    de quase todo quadro. Vale o nome como a extração tem e a RAIZ dele, que é
    o que o prompt mostra (a mesma conta de `selo_apos_planta_repetida`)."""
    if str(unit or "").strip().lower() not in _UNIDADES_DE_BLOCO or q != int(q):
        return False
    todos = {}
    try:
        for n, c in (blocos or {}).items():
            todos[n] = todos.get(n, 0) + int(c)
            r = raiz_do_nome_do_bloco(n)
            if r != n:
                todos[r] = todos.get(r, 0) + int(c)
    except (TypeError, ValueError, AttributeError):
        return False
    fonte = bloco_fonte_da_linha(obs, set(todos))
    return bool(fonte) and todos.get(fonte) == int(q)


def selo_apos_numero_do_quadro(conf, obs, quantity, unit, quantidades, blocos, indice,
                               descricao=""):
    """(conf, obs, rebaixou) — a quantidade ESCRITA num quadro não sai ✓ MEDIDO
    só porque a observação também cita uma contagem. Ver o comentário acima.

    `quantidades` = `quantidades_dos_quadros` do arquivo; `blocos` = todos os
    blocos da extração ({nome: contagem}); `indice` = o que o motor mediu
    (`prova_da_geometria`); `descricao` = a descrição do item — quando o
    próprio item é um quadro (painel), a régua não age.
    """
    if conf != "confirmado" or not quantidades:
        return conf, obs, False
    if _RE_O_ITEM_E_UM_QUADRO.match(str(descricao or "")):
        return conf, obs, False           # o item da linha É um quadro
    t = str(obs or "")
    if (not cita_quadro_de_quantidade(_sem_os_nomes_de_bloco(t, blocos))
            or _cita_o_quadro_de_aco(t.lower(), unit)):
        return conf, obs, False
    try:
        q = float(quantity)
    except (TypeError, ValueError):
        return conf, obs, False
    if q <= 0:
        return conf, obs, False
    try:
        if not any(abs(q - float(x)) < 0.005 for x in quantidades):
            return conf, obs, False
    except (TypeError, ValueError):
        return conf, obs, False
    if _o_bloco_fonte_conta_o_mesmo(t, q, unit, blocos):
        return conf, obs, False           # a contagem do bloco fonte dá o mesmo número
    if prova_da_geometria(q, unit, t, indice):
        return conf, obs, False           # o layer citado mede o mesmo número
    aviso = ("%s — é a quantidade que o projetista escreveu no quadro; a contagem do "
             "desenho deu outro valor ou não foi citada. " % MARCA_NUMERO_DO_QUADRO)
    return "estimado", aviso + t, True


def linha_zerada_so_de_legenda(obs, quantity, unit, amostras) -> str:
    """Linha com quantidade ZERO cujo bloco citado existe SÓ na legenda da prancha.

    Devolve o nome do bloco (a linha sai da planilha) ou "".

    🩸 29/09/2026 (caso 18c57c3c): a legenda da prancha elétrica tinha 18 símbolos
    que a planta não usa (tomada de forro, pontos de telefonia, a central de
    alarme e seus sensores…). A IA listou cada um com quantidade 0 — 18 linhas
    vazias pro cliente "preencher", quando o próprio desenho diz que aquilo não
    está nesta planta. Linha zerada é do produto (o que a gente não conseguiu
    medir, o cliente completa); linha de item que o desenho só MOSTRA na legenda
    não é lacuna de medida, é fora do escopo da prancha.
    🔑 Só com as duas provas: quantidade exatamente 0 E a linha cita um bloco
    cujas inserções são TODAS amostra de legenda (a mesma régua de
    `selo_apos_amostra_de_legenda`). Quantidade > 0, ou bloco com uma inserção
    fora da legenda, fica.
    """
    if str(unit or "").strip().lower() not in _UNIDADES_DE_BLOCO:
        return ""
    try:
        if float(quantity or 0) != 0:
            return ""
    except (TypeError, ValueError):
        return ""
    t = str(obs or "")
    if not _RE_CITA_BLOCO.search(t):
        return ""
    tl = t.lower()
    for nome, par in (amostras or {}).items():
        try:
            m, n = int(par[0]), int(par[1])
        except (TypeError, ValueError, IndexError):
            continue
        if m < 1 or n < m:
            continue
        nm = str(nome or "").strip().lower()
        if len(nm) < 2:
            continue
        for mt in _re.finditer(_re.escape(nm), tl):
            antes = tl[mt.start() - 1] if mt.start() > 0 else " "
            depois = tl[mt.end()] if mt.end() < len(tl) else " "
            if not (antes.isalnum() or antes in "_-") and \
                    not (depois.isalnum() or depois in "_-"):
                return str(nome)
    return ""


def selo_com_prova_da_geometria(items, indice):
    """Promove a 'confirmado' as linhas que a geometria do arquivo prova.

    Devolve [{indice, descricao, unidade, motivo}] — as linhas promovidas.
    Não altera quantidade, descrição nem observação: só o selo.

    🚨 Anda só pra UM lado, como as outras — mas para CIMA, e só com prova.
    Nunca rebaixa: item que já está confirmado sai daqui como estava.
    """
    promovidos = []
    for i, it in enumerate(items or []):
        selo = _campo_do_item(it, "confidence", "")
        selo = str(getattr(selo, "value", selo) or "").strip().lower()
        if selo != "estimado":
            continue                      # só sobe quem está laranja
        if str(_campo_do_item(it, "origem", "") or "").strip().lower() != "dxf_geom":
            continue                      # PDF não mede geometria (regra nº1)
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        if q <= 0:
            continue                      # linha em branco não é medição
        _obs = str(_campo_do_item(it, "observations", "") or "")
        # 🩸 27/09/2026 — A DÚVIDA QUE A PRÓPRIA IA ESCREVEU. A chave só olha
        # linha LARANJA — a que a IA deixou estimada — e a promovia porque o
        # número bate com o layer, por cima do motivo que a IA deu. Das 28
        # promoções ainda no ar na semana de 20–27/09, 20 diziam no texto
        # "confirmar escala", "valor muito pequeno — escala incorreta",
        # "múltiplas plantas sobrepostas… pode estar multiplicado", "layer MISTO,
        # marcar estimado"; e a rede de procedência tinha acabado de rebaixar
        # uma delas ("LIDO de um texto") quando a chave a devolveu. Bater com o
        # layer prova que o número é do layer — não que o layer é o serviço.
        if marca_de_rebaixamento(_obs) or ressalva_do_numero(_obs):
            continue
        # 🩸 26/09 (job 32a27efc): a recuperação COPIA o número do layer numa
        # linha que a IA deixou zerada — e diz por que ela fica estimada ("a
        # soma do layer pode incluir traço que não é deste item"). Conferir a
        # cópia contra o próprio layer é prova circular: sempre bate. Sem isto a
        # observação saía dizendo ESTIMADO e ✓ MEDIDO na mesma linha.
        if MARCA_QUANTIDADE_RECUPERADA in str(_campo_do_item(it, "observations", "") or ""):
            continue
        # 🩸 26/09 (job 32a27efc, 7 pranchas em 0,001 e 0,1): a trava de escala
        # divergente rebaixa a linha da prancha que discorda — e a chave roda
        # DEPOIS dela. O número bate com o layer porque foi medido na escala
        # suspeita: bater não prova nada, e a chave desfazia o rebaixamento.
        # 📏 No acervo, 0 das 28 promoções traz este aviso: o furo foi provado
        # executando, antes de morder cliente.
        if MARCA_ESCALA_DIVERGENTE in str(_campo_do_item(it, "observations", "") or ""):
            continue
        motivo = prova_da_geometria(
            q, _campo_do_item(it, "unit", ""),
            _campo_do_item(it, "observations", ""), indice)
        if not motivo:
            continue
        promovidos.append({
            "indice": i,
            "descricao": str(_campo_do_item(it, "description", "") or "")[:60],
            "unidade": str(_campo_do_item(it, "unit", "") or "").strip(),
            "motivo": motivo,
            "ressalva_da_peca": ressalva_da_peca(_obs),
            # 01/01: a regra dos 100% (ou a da rede inteira) marcou a linha como
            # TOTAL das de baixo e a rebaixou — quem decide é a chave, no main.
            "total_das_partes": MARCA_TOTAL_DAS_PARTES in _obs,
            # 06/12: a linha diz que o valor é pequeno demais, ou que mede só
            # parte — quem decide se promove é a chave, no main.
            "numero_pequeno_ou_parcial": (
                numero_declarado_pequeno_demais(_obs, _campo_do_item(it, "unit", ""))
                or ("mede só parte" if numero_declarado_parcial(_obs) else "")),
        })
    return promovidos


#: 31/12/2026 — O SELO DO VOLUME PELAS SEÇÕES TRANSVERSAIS.
#: `_PROVA_POR_UNIDADE` deixa o m³ de fora porque volume era sempre área ×
#: espessura lida de texto. O volume de terraplenagem pelas seções
#: (`dxf_infra.volumes_por_secoes`) é outra conta: a ÁREA de corte e de aterro
#: de cada seção é medida na hachura, a escala de cada seção é provada pelos
#: rótulos de distância e cota dos pontos, e a distância entre seções vem da
#: posição escrita no título de cada uma (estaca ou km) — conferida por não
#: faltar nenhuma no meio. 🪤 A distância É lida de texto: por isso a prova tem
#: régua e chave próprias, e o motivo que vai pra observação diz isso.
_UNIDADES_DE_VOLUME = {"m³", "m3", "m^3"}
_RE_CITA_SECOES_TRANSVERSAIS = _re.compile(r"se[çc][õo]es\s+transversais", _re.IGNORECASE)


def prova_do_volume_por_secoes(quantity, unit, obs, volumes) -> str:
    """A linha em m³ é um dos volumes que a leitura das seções provou? Devolve
    o motivo, ou "".

    `volumes` = [(tipo, m³, detalhe)] de `dxf_infra.provas_do_volume_por_secoes`.
    🔑 Três condições: unidade de volume, a observação cita as seções
    transversais (a fonte) e a quantidade bate com EXATAMENTE um dos volumes —
    corte e aterro iguais não dizem qual dos dois a linha é."""
    if str(unit or "").strip().lower() not in _UNIDADES_DE_VOLUME:
        return ""
    t = str(obs or "")
    if not _RE_CITA_SECOES_TRANSVERSAIS.search(t) or _RE_ADOCAO.search(t):
        return ""
    casam = set()
    try:
        for tipo, v, det in (volumes or []):
            if _bate(quantity, v):
                casam.add((str(tipo), round(float(v), 1), str(det)))
    except (TypeError, ValueError):
        return ""
    if len(casam) != 1:
        return ""
    tipo, v, det = next(iter(casam))
    return ("volume de %s pelas seções transversais = %.0f m³ (%s; a área de cada seção medida "
            "na hachura, a distância entre seções pela posição escrita em cada uma)" % (
                tipo, v, det))


#: O começo do aviso da regra dos 100% (`linhas_pai_e_filho`). O texto inteiro é
#: montado no main; o teste confere que os dois continuam dizendo a mesma coisa.
MARCA_TOTAL_DAS_PARTES = "NÃO SOME COM AS DE BAIXO"


def totais_que_sao_volume_provado(achados, items, volumes) -> list:
    """Dos achados de `linhas_pai_e_filho`, os que NÃO são total de ninguém: a
    linha é um volume que a leitura das seções provou e as irmãs não somam
    esse volume. Devolve as posições em `achados`.

    🩸 31/12/2026 (avaliação do selo do volume, rodovia): a IA escreveu
    "total" na descrição do corte e criou ao lado, na mesma disciplina, o
    transporte do excedente (corte − aterro). A diferença ficou dentro dos
    35% da regra e o corte saiu com "parece ser o TOTAL de 1 linha" — de
    uma linha que é OUTRO serviço. 🔑 O volume das seções é um número só,
    medido de uma vez: ele só é o total das irmãs se elas somam ELE (a
    folga de 0,5% da prova); 35% é folga de quadro lido, não de medida."""
    fora = []
    for k, a in enumerate(achados or []):
        try:
            it = items[a["indice"]]
            if _bate(a.get("soma_partes"), a.get("quantidade")):
                continue
        except (IndexError, KeyError, TypeError):
            continue
        if prova_do_volume_por_secoes(_campo_do_item(it, "quantity", 0),
                                      _campo_do_item(it, "unit", ""),
                                      _campo_do_item(it, "observations", ""), volumes):
            fora.append(k)
    return fora


def selo_do_volume_por_secoes(items, volumes) -> dict:
    """As linhas de corte e de aterro que o volume pelas seções prova.

    Devolve {casam, ja_brancas, com_total, com_marca, com_ressalva, repetidas,
    promovidos}
    — `promovidos` no formato de `selo_com_prova_da_geometria` ([{indice,
    descricao, unidade, motivo}]). Não altera item nenhum: quem promove é a
    porta (`_selo_medido_com_prova`, no main), e só com a chave ligada.

    🔑 Anda só pra cima e só com prova, como a chave do selo: linha do CAD,
    laranja, com número, sem marca de rebaixamento e sem dúvida do número na
    observação. 🪤 Um volume, UMA linha: duas linhas com o mesmo volume (a IA
    repetiu o total em cada categoria de material) não sobem — uma delas é
    cópia e não dá pra saber qual.
    🩸 31/12 (avaliação): a linha que a regra dos 100% marcou como TOTAL das
    de baixo também não sobe — a regra rebaixa o total de propósito, e a
    porta vinha depois e devolvia o selo por cima do aviso."""
    r = {"casam": 0, "ja_brancas": 0, "com_total": 0, "com_marca": 0,
         "com_ressalva": 0, "repetidas": 0, "promovidos": []}
    por_motivo, aptas = {}, []
    for i, it in enumerate(items or []):
        if str(_campo_do_item(it, "origem", "") or "").strip().lower() != "dxf_geom":
            continue
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        if q <= 0:
            continue
        obs = str(_campo_do_item(it, "observations", "") or "")
        motivo = prova_do_volume_por_secoes(q, _campo_do_item(it, "unit", ""), obs, volumes)
        if not motivo:
            continue
        r["casam"] += 1
        por_motivo[motivo] = por_motivo.get(motivo, 0) + 1
        selo = _campo_do_item(it, "confidence", "")
        selo = str(getattr(selo, "value", selo) or "").strip().lower()
        if selo == "confirmado":
            r["ja_brancas"] += 1
            continue
        if selo != "estimado":
            continue
        if MARCA_TOTAL_DAS_PARTES in obs:
            r["com_total"] += 1
            continue
        if marca_de_rebaixamento(obs):
            r["com_marca"] += 1
            continue
        if ressalva_do_numero(obs):
            r["com_ressalva"] += 1
            continue
        aptas.append((i, it, motivo))
    for i, it, motivo in aptas:
        if por_motivo.get(motivo) != 1:
            r["repetidas"] += 1
            continue
        r["promovidos"].append({
            "indice": i,
            "descricao": str(_campo_do_item(it, "description", "") or "")[:60],
            "unidade": str(_campo_do_item(it, "unit", "") or "").strip(),
            "motivo": motivo,
        })
    return r


def contagem_com_bloco_citado(items, indice):
    """SÓ CONTA — não promove, não rebaixa, não altera item nenhum.

    Quantas linhas de CONTAGEM laranja teriam a prova ESTRITA: o bloco FONTE da
    linha (`bloco_fonte_da_linha`) é um bloco que a extração contou, e a
    quantidade é exatamente a contagem dele.

    🩸 Por que só medir: a chave do selo aceitou "un" em 22/09 e promoveu 564
    linhas em 23 h por coincidência — inteiro pequeno sempre bate com algum
    bloco (ver `_PROVA_POR_UNIDADE`). Lá bastava o número igual em QUALQUER
    bloco; aqui o número tem de ser o do bloco que a própria linha diz ser a
    fonte. 📏 06/12, 30 dias: 4.461 linhas de contagem do CAD com número e sem
    selo, 2.694 sem marca de rebaixamento, 766 citando bloco. Este contador diz
    quantas dessas passam na régua estrita — e quantas são inteiro de 1 ou 2
    (`provadas_ate_2`), onde o acaso mora. Só depois dele dá pra decidir.

    🪤 Dois limites do índice, que guarda o nome REAL do bloco e não traz o tipo
    que mora em cópia da planta: (1) no export do Revit a IA cita a raiz
    ("família (tipo 1)"), não o nome real — essas linhas caem em `sem_fonte`,
    a menos; (2) se o bloco fonte da linha não está no índice e a observação
    cita DEPOIS um bloco do índice com o mesmo número, a linha entra em
    `provadas`, a mais. É medida pra decidir, não régua pra promover.

    Devolve {linhas, brancas, laranjas, com_marca, citam_bloco, provadas,
    provadas_ate_2, provadas_nome_curto, outro_numero, sem_fonte}; e
    citam_bloco = provadas + outro_numero + sem_fonte.
    """
    contagens = {}
    for nome, n in (indice or {}).get("contagem", []) or []:
        try:
            contagens.setdefault(str(nome), set()).add(int(n))
        except (TypeError, ValueError):
            continue
    r = dict.fromkeys(("linhas", "brancas", "laranjas", "com_marca", "citam_bloco",
                       "provadas", "provadas_ate_2", "provadas_nome_curto",
                       "outro_numero", "sem_fonte"), 0)
    for it in items or []:
        if str(_campo_do_item(it, "unit", "") or "").strip().lower() not in _UNIDADES_DE_BLOCO:
            continue
        if str(_campo_do_item(it, "origem", "") or "").strip().lower() != "dxf_geom":
            continue
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        if q <= 0 or q != int(q):
            continue
        r["linhas"] += 1
        selo = _campo_do_item(it, "confidence", "")
        selo = str(getattr(selo, "value", selo) or "").strip().lower()
        if selo == "confirmado":
            r["brancas"] += 1
            continue
        if selo != "estimado":
            continue
        r["laranjas"] += 1
        obs = str(_campo_do_item(it, "observations", "") or "")
        if (marca_de_rebaixamento(obs) or ressalva_do_numero(obs)
                or MARCA_QUANTIDADE_RECUPERADA in obs or MARCA_ESCALA_DIVERGENTE in obs):
            r["com_marca"] += 1
            continue
        if not _RE_CITA_BLOCO.search(obs):
            continue
        r["citam_bloco"] += 1
        fonte = bloco_fonte_da_linha(obs, contagens)
        if not fonte:
            r["sem_fonte"] += 1
            continue
        if int(q) not in contagens.get(fonte, ()):
            r["outro_numero"] += 1
            continue
        r["provadas"] += 1
        if q <= 2:
            r["provadas_ate_2"] += 1
        if len(fonte.strip()) < _ROTULO_MINIMO:
            r["provadas_nome_curto"] += 1
    return r


#: 02/01/2027 — O SELO DA CONTAGEM COM O BLOCO FONTE NO MESMO NÚMERO.
#: 📏 O contador acima rodou em sombra desde 06/12: em 41 projetos de cliente
#: com CAD, 2.503 contagens laranja, 184 com a prova estrita (22 projetos), 83
#: delas com número até 2 — onde o acaso mora. 🩸 O caso que reabriu a conta
#: (job 81f6a012): 29 contagens, todas laranja, 10 com a prova.
#: 🔑 Mesma porta e mesmas travas da chave do selo (linha do CAD, laranja, sem
#: marca de rebaixamento, sem dúvida do número na observação) e mais quatro,
#: que fecham o que tirou a contagem da chave em 23/09:
#:   · número de 3 pra cima — 1 e 2 batem com algum bloco por acaso;
#:   · o bloco FONTE da linha, pelo nome (3 letras ou mais, fora anotação e
#:     carimbo), contado pelo motor com exatamente esse número;
#:   · nenhum OUTRO bloco citado entre aspas antes dele: se a linha abre com um
#:     bloco que o índice não tem (a raiz do Revit), o que vem depois é
#:     comparação — o 2º limite dito no contador;
#:   · um bloco, um número, UMA linha: duas linhas com o mesmo par não sobem
#:     (uma é cópia e não dá pra saber qual).
CONTAGEM_MINIMA_COM_SELO = 3
_RE_BLOCO_CITADO_ENTRE_ASPAS = _re.compile(
    r"\b(?:blocos?|inserts?)\b[^'\"“”‘’.;|\n]{0,40}['\"“‘]([^'\"“”‘’\n]{2,120})['\"”’]",
    _re.IGNORECASE)
#: A nota em que a IA diz que o número é estimativa. Não segura a linha (o
#: número é o do bloco, não o palpite) — só avisa a porta, pra ela dizer ao
#: cliente que a nota é anterior à conferência.
_RE_NOTA_DIZ_ESTIMADO = _re.compile(r"\bestimad[ao]s?\b|\bcontagem\s+visual\b", _re.IGNORECASE)


def _posicao_da_fonte(obs, fonte):
    """(posição da 1ª citação de `fonte`, de onde a procura partiu) — a mesma
    ordem de `bloco_fonte_da_linha`: depois de "Fonte:", senão do começo."""
    tl = str(obs or "").lower()
    nm = str(fonte or "").strip().lower()
    mf = _RE_FONTE.search(tl)
    for desde in ((mf.end(), 0) if mf else (0,)):
        p = _primeira_citacao(nm, tl, desde)
        if p >= 0:
            return p, desde
    return -1, 0


#: O que `rebaixar_itens_sem_identidade` (main) escreve na linha que rebaixou.
_FRASE_NAO_SABEMOS_O_QUE_E = "não sabemos o que é"


def selo_da_contagem_com_bloco_citado(items, indice) -> dict:
    """As linhas de contagem que o bloco fonte, contado pelo motor, prova.

    Devolve {linhas, laranjas, com_marca, citam_bloco, sem_fonte, outro_numero,
    provadas, ate_2, nome_curto, anotacao, com_total, sem_identidade, outra_antes,
    repetidas, promovidos} — `promovidos` no formato de
    `selo_com_prova_da_geometria`
    ([{indice, descricao, unidade, motivo, diz_estimado}]). Não altera item
    nenhum: quem promove é a porta (`_selo_medido_com_prova`, no main), e só
    com a chave ligada. `provadas` é a mesma conta de `contagem_com_bloco_citado`.

    🩸 02/01/2027, nas duas primeiras avaliações: 13 das 18 linhas que subiram
    eram "bloco genérico, elemento não identificado" — as que
    `item_e_bloco_sem_identidade` REBAIXA de propósito (a contagem prova que
    existem N de alguma coisa, não que coisa). A linha cuja identidade é só o
    nome do bloco não sobe aqui: `sem_identidade`.
    """
    contagens = {}
    for nome, n in (indice or {}).get("contagem", []) or []:
        try:
            contagens.setdefault(str(nome), set()).add(int(n))
        except (TypeError, ValueError):
            continue
    r = dict.fromkeys(("linhas", "laranjas", "com_marca", "citam_bloco", "sem_fonte",
                       "outro_numero", "provadas", "ate_2", "nome_curto", "anotacao",
                       "com_total", "sem_identidade", "outra_antes", "repetidas"), 0)
    r["promovidos"] = []
    por_par, aptas = {}, []
    for i, it in enumerate(items or []):
        if str(_campo_do_item(it, "unit", "") or "").strip().lower() not in _UNIDADES_DE_BLOCO:
            continue
        if str(_campo_do_item(it, "origem", "") or "").strip().lower() != "dxf_geom":
            continue
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        if q <= 0 or q != int(q):
            continue
        r["linhas"] += 1
        obs = str(_campo_do_item(it, "observations", "") or "")
        # 🪤 a fonte é procurada mesmo sem a palavra "bloco": a linha que só
        # NOMEIA o bloco com o mesmo número não sobe (o filtro vem abaixo), mas
        # conta como repetição da que sobe — na dúvida, nenhuma das duas.
        fonte = bloco_fonte_da_linha(obs, contagens)
        casa = bool(fonte) and int(q) in contagens.get(fonte, ())
        if casa:
            # toda linha que casa conta pra repetição — branca ou com marca também
            par = (fonte, int(q))
            por_par[par] = por_par.get(par, 0) + 1
        selo = _campo_do_item(it, "confidence", "")
        selo = str(getattr(selo, "value", selo) or "").strip().lower()
        if selo != "estimado":
            continue
        r["laranjas"] += 1
        if (marca_de_rebaixamento(obs) or ressalva_do_numero(obs)
                or MARCA_QUANTIDADE_RECUPERADA in obs or MARCA_ESCALA_DIVERGENTE in obs):
            r["com_marca"] += 1
            continue
        if not _RE_CITA_BLOCO.search(obs):
            continue
        r["citam_bloco"] += 1
        if not fonte:
            r["sem_fonte"] += 1
            continue
        if not casa:
            r["outro_numero"] += 1
            continue
        r["provadas"] += 1
        if q < CONTAGEM_MINIMA_COM_SELO:
            r["ate_2"] += 1
            continue
        if len(fonte.strip()) < _ROTULO_MINIMO:
            r["nome_curto"] += 1
            continue
        if layer_is_anotacao(fonte) or layer_is_carimbo(fonte):
            r["anotacao"] += 1
            continue
        if MARCA_TOTAL_DAS_PARTES in obs:
            r["com_total"] += 1
            continue
        _desc = _campo_do_item(it, "description", "")
        _un = _campo_do_item(it, "unit", "")
        # (a marca do palpite pelo nome já é de rebaixamento: cai em `com_marca`)
        if (_FRASE_NAO_SABEMOS_O_QUE_E in obs
                or item_e_bloco_sem_identidade(_desc, _un)
                or identidade_e_palpite_pelo_nome(obs, _un)):
            r["sem_identidade"] += 1
            continue
        p, desde = _posicao_da_fonte(obs, fonte)
        # no texto em minúsculas, o mesmo em que `_posicao_da_fonte` mede
        if any(desde <= m.start(1) < p
               for m in _RE_BLOCO_CITADO_ENTRE_ASPAS.finditer(obs.lower())):
            r["outra_antes"] += 1
            continue
        aptas.append((i, it, fonte, int(q), obs))
    for i, it, fonte, q, obs in aptas:
        if por_par.get((fonte, q)) != 1:
            r["repetidas"] += 1
            continue
        r["promovidos"].append({
            "indice": i,
            "descricao": str(_campo_do_item(it, "description", "") or "")[:60],
            "unidade": str(_campo_do_item(it, "unit", "") or "").strip(),
            "motivo": "contagem do bloco '%s' = %d" % (fonte, q),
            "diz_estimado": bool(_RE_NOTA_DIZ_ESTIMADO.search(obs)),
        })
    return r


# ══════════════════════════════════════════════════════════════════════════
#  A MESMA PEÇA COM SELO EM VÁRIAS PRANCHAS (27/09/2026)
# ══════════════════════════════════════════════════════════════════════════
#: 🩸 Triagem de 20–27/09: 287 linhas com selo e o aviso "aparece em N
#: pranchas", em 8 projetos. Restaurante de UM andar em 11 DWG do Revit: a
#: porta veneziana (4 reais) com selo na planta de layout, na civil, na de
#: pisos, na de revestimentos e na ampliação — 21 se o cliente somar. O portão
#: PPT03, o MESMO elemento do Revit (bloco "…-4728387"), com selo em 4 pranchas.
#: 🔑 06/09 (Pedro): a passada 6 não apaga nem rebaixa, porque andar diferente
#: é quantidade de verdade. Continua valendo: a linha e o número ficam; sai só
#: o selo, e só com PROVA de que é a mesma peça:
#:   (1) o mesmo número de elemento do Revit — o Revit põe o id da instância no
#:       nome do bloco ("HTB - PORTA VENEZIANA - 0_70x2_10-2314776-PLANTA DE
#:       PISO"), e a IA o copia ("IDs 454096, 2314776"). Id é da peça: vale em
#:       qualquer prancha;
#:   (2) o mesmo bloco/layer citado, com a MESMA quantidade, em pranchas do
#:       MESMO pavimento (o título diz o mesmo andar, ou nenhum, e uma delas é
#:       temática — layout, forro, pontos, piso…). Andar diferente nunca junta.
#: 🩸 Revisão de 27/09 (executada): a 1ª versão juntava andares que a régua não
#: reconhecia — "PRIMEIRO × SEGUNDO PAVIMENTO", "PAV 01 × PAV 02", "BLOCO_A",
#: as páginas de um PDF de elétrica — porque "nenhum diz andar + um é temático"
#: bastava. Agora o TEMA tem que ser diferente: o mesmo tema em duas pranchas
#: (layout × layout, elétrica p1 × p2) é o jeito de desenhar ANDARES, e nunca
#: junta. O andar também é lido do nome da vista (hint), e a régua de andar
#: conhece ordinal, "pav 01", nível, lote, casa, sobrado, tipo.
#: 📏 30 dias (1ª versão): (1) 44 linhas em 2 projetos; (2) 30 grupos em 5.
MARCA_MESMA_PECA = "⚠ MESMA PEÇA"
#: O nome entre aspas: a aspa não pode vir colada em letra ("caixa d'água:
#: bloco 'CX'" virava o nome "água: bloco "; "'P1' e 'P2'" virava " e ").
_RE_CITADO_ENTRE_ASPAS = _re.compile(r"(?<!\w)['‘]([^'’\n]{3,120})['’](?!\w)")
#: O id do Revit mora DENTRO do nome do bloco, colado no hífen, e é o último
#: pedaço ou vem antes da vista: "…0_70x2_10-2314776-PLANTA DE PISO",
#: "…PPT03-4728387". Fora do nome ("SINAPI - 103328", "ARQ-123456-R01" como
#: número de prancha) não conta; zero à esquerda também não ("P1-000123").
_RE_ID_NO_NOME = _re.compile(r"-([1-9]\d{5,7})(?=-|$)")
_RE_IDS_EM_PROSA = _re.compile(
    r"\bIDs?\b\s*:?\s*((?:[A-Z]{0,2}\d{2,8}\s*(?:[,;]|\be\b)\s*)*[A-Z]{0,2}\d{2,8})",
    _re.IGNORECASE)
#: 🪤 Biblioteca de bloco com DATA no nome ("…-esteiras-04112022"): a data é a
#: mesma em peças diferentes — não é id de instância. (Em prosa, "IDs 120512"
#: é id: a IA disse que é.)
_RE_PARECE_DATA = _re.compile(
    r"^(?:(?:0[1-9]|[12]\d|3[01])(?:0[1-9]|1[0-2])(?:(?:19|20)\d\d|\d\d)"
    r"|(?:19|20)\d\d(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01]))$")
#: O andar/unidade que o TÍTULO da prancha diz (com o que o identifica:
#: "bloco A" ≠ "bloco B"). Irmã de `dwg_extractor._RE_PAVIMENTO_OU_UNIDADE`,
#: que só pergunta SE diz; aqui é preciso saber QUAL.
_RE_PAVIMENTO_DO_TITULO = _re.compile(
    r"t[eé]rreo|superior|inferior|subsolo|cobertura|mezanino|[aá]tico|sobreloja|garagem"
    r"|(?:primeir|segund|terceir|quart|quint|sext|s[eé]tim|oitav|non|d[eé]cim)[oa]"
    r"\s+(?:pav\w*|andar|n[íi]vel)"
    r"|\d+\s*[ºª°o]?\s*(?:pav\w*|andar)"
    r"|pav(?:imento)?\.?[\s_-]*\d+|andar[\s_-]*\d+|n[íi]vel[\s_-]*[+-]?[\d,.]+"
    r"|\bpav\w*\.?[\s_-]+tipo|\btipo[\s_-]*\d+"
    r"|\b(?:bloco|torre|casa|lote|sobrado|edif[íi]cio|pr[ée]dio|unidade|quadra)[\s_-]*[^\W_]+"
    r"|\bapto?\.?[\s_-]*\d+",
    _re.IGNORECASE)


def ids_de_elemento_citados(obs) -> set:
    """Os números de elemento do Revit que a observação cita."""
    t = str(obs or "")
    ids = set()
    for nome in _RE_CITADO_ENTRE_ASPAS.findall(t):
        ids.update(x for x in _RE_ID_NO_NOME.findall(nome.strip())
                   if not _RE_PARECE_DATA.match(x))
    for m in _RE_IDS_EM_PROSA.finditer(t):
        ids.update(x for x in _re.findall(r"\d+", m.group(1))
                   if 6 <= len(x) <= 8 and x[0] != "0")
    return ids


def _pavimentos_do_titulo(titulo) -> frozenset:
    out = set()
    for m in _RE_PAVIMENTO_DO_TITULO.finditer(str(titulo or "")):
        s = " ".join(_re.split(r"[\s_.\-]+", _minusculo_sem_acento(m.group(0)))).strip()
        out.add(_re.sub(r"\b0+(\d)", r"\1", s))       # "pav 01" = "pav 1"
    return frozenset(out)


def _temas_do_titulo(titulo) -> frozenset:
    from dwg_extractor import _RE_PLANTA_TEMATICA
    return frozenset(_minusculo_sem_acento(m.group(0))
                     for m in _RE_PLANTA_TEMATICA.finditer(str(titulo or "")))


def _andares_diferentes(t1, t2) -> bool:
    """Os dois títulos NOMEIAM andares/unidades, e não os mesmos."""
    a, b = _pavimentos_do_titulo(t1), _pavimentos_do_titulo(t2)
    return bool(a) and bool(b) and a != b


def mesmo_pavimento_entre_pranchas(t1, t2) -> bool:
    """Duas pranchas desenham o MESMO pavimento, com assuntos diferentes?

    Só quando os títulos dizem o MESMO andar/unidade (ou nenhum dos dois diz) E
    os temas são DIFERENTES (planta baixa × layout, pontos × forro). O mesmo
    tema dos dois lados é como se desenham andares — não junta. Na dúvida, não:
    andar diferente é quantidade."""
    if not str(t1 or "").strip() or not str(t2 or "").strip():
        return False
    if _pavimentos_do_titulo(t1) != _pavimentos_do_titulo(t2):
        return False
    return _temas_do_titulo(t1) != _temas_do_titulo(t2)


def selos_da_mesma_peca(linhas) -> list:
    """As linhas com selo que contam a MESMA peça de outra linha com selo, de
    outra prancha. Devolve [{indice, prancha_da_outra, motivo}].

    `linhas`: [{prancha, titulo, servico, unidade, quantidade, texto, selo,
    origem}] — `titulo` é a prancha + o nome da vista (é nele que se lê o
    andar); `servico` é o substantivo da descrição (porta, janela…): id igual
    em serviço diferente (a tela da porta, a ferragem) não é a mesma linha.

    Fica o selo na linha de MAIOR quantidade (a planta mais completa); empate,
    a que vem primeiro. Pelo id, só sai o selo quando TODOS os ids da linha já
    estão em linhas com selo de outra prancha — id que só cruza em parte é peça
    a mais, e "não some" seria mentira (revisão 27/09).
    🚨 Só rebaixa, e só o selo — não mexe no número.
    """
    ordem = sorted(range(len(linhas or [])),
                   key=lambda i: (-_num_ou_zero(linhas[i].get("quantidade")), i))
    donos_id = {}        # (servico, unidade, id) -> (prancha, titulo) da que ficou
    donos_nome = {}      # (servico, unidade, nome) -> [(prancha, titulo, qtd)]
    saem = []
    for i in ordem:
        ln = linhas[i]
        if str(ln.get("selo") or "").strip().lower() != "confirmado":
            continue
        if str(ln.get("origem") or "").strip().lower() == "revisao_cliente":
            continue
        q = _num_ou_zero(ln.get("quantidade"))
        pr = str(ln.get("prancha") or "").strip()
        tit = str(ln.get("titulo") or pr).strip()
        sv = str(ln.get("servico") or "").strip().lower()
        un = str(ln.get("unidade") or "").strip().lower()
        if q <= 0 or not pr or not sv:
            continue
        txt = str(ln.get("texto") or "")
        ids = ids_de_elemento_citados(txt)
        nomes = {" ".join(_minusculo_sem_acento(n).split())
                 for n in _RE_CITADO_ENTRE_ASPAS.findall(txt)}
        motivo, outra = "", ""
        donos = [donos_id.get((sv, un, x)) for x in sorted(ids)]
        if donos and all(d and d[0].lower() != pr.lower()
                         and not _andares_diferentes(d[1], tit) for d in donos):
            motivo = "elemento %s do Revit nas duas" % min(ids)
            outra = donos_id[(sv, un, min(ids))][0]
        if not motivo:
            for n in sorted(nomes):
                for p, t2, q2 in donos_nome.get((sv, un, n), []):
                    if (p.lower() != pr.lower() and _bate(q, q2)
                            and mesmo_pavimento_entre_pranchas(t2, tit)):
                        motivo, outra = ("mesmo '%s', mesma quantidade, mesmo "
                                         "pavimento" % n[:40]), p
                        break
                if motivo:
                    break
        if motivo:
            saem.append({"indice": i, "prancha_da_outra": outra, "motivo": motivo})
            continue
        for x in ids:
            donos_id.setdefault((sv, un, x), (pr, tit))
        for n in nomes:
            donos_nome.setdefault((sv, un, n), []).append((pr, tit, q))
    return saem


def _num_ou_zero(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


# ══════════════════════════════════════════════════════════════════════════
#  A TABELA IMPRESSA — nível 1 para CONTAGEM (22/09/2026)
# ══════════════════════════════════════════════════════════════════════════
#: ⏭️ Decisão do Pedro em 21/09: *"se você conseguiu ver numa tabela… tem que
#: colocar como medido — independente se é PDF ou CAD"*. O nível 1 nasceu
#: preso ao vocabulário "quadro de quantitativos", que é como ESTRUTURA
#: escreve. 📊 Medido em 90 dias (7.628 linhas com número, não medidas, sem
#: CAD): "quadro de quantitativos" alcança **24 linhas**; "tabela", "legenda"
#: e "quadro" juntos alcançam **2.888 (38%)**.
#:
#: 🔑 E a quebra por família decide o recorte: dessas 2.888, **1.859 são
#: CONTAGEM** (134 projetos), 350 kg, e **só 247 são m²**. Contagem de tabela
#: é o que a IA faz bem (20–29% de acerto em símbolo, contra 2–9% em área —
#: auditoria de 19/09); ÁREA lida de legenda é exatamente o vazamento da rede
#: de 24/08 ("Conforme legenda código 04", 33.962 m² como medidos). Por isso
#: esta régua é SÓ contagem, e as outras famílias ficam onde estão.
#:
#: 🩸 O caso: cliente de 22/09 17:57 (16 PDFs, 537 linhas, ZERO medidas). 86
#: linhas dele dizem "Quantidade conforme TABELA DE EQUIPAMENTOS da prancha".
_RE_AFIRMA_TABELA = _re.compile(
    r"\b(?:conforme|segundo|de acordo com|indicad[ao] n[ao]|lid[ao] n[ao]|"
    r"consta n[ao]|extra[íi]d[ao] d[ao]|d[ao])?\s*"
    r"\b(tabela|legenda|quadro|planilha|rela[çc][ãa]o|lista)\b",
    _re.IGNORECASE)

#: 🪤 A NEGAÇÃO não é procedência — é ressalva. "não consta na tabela", "sem
#: legenda", "a tabela não traz". Mesma trava que a régua da soma usa.
_RE_NEGA_TABELA = _re.compile(
    r"\b(?:n[ãa]o|sem|falta|ausente|inexist)\w*\b[^.]{0,30}$", _re.IGNORECASE)

#: A mesma negação, do outro lado: "a tabela NÃO traz", "o quadro não indica".
_RE_NEGA_DEPOIS = _re.compile(
    r"^[^.]{0,16}\b(?:n[ãa]o|sem|nada)\b", _re.IGNORECASE)

#: As unidades de CONTAGEM são `_UNIDADES_DE_CONTAGEM`, definido UMA vez, lá
#: em cima, junto do item cuja identidade é o bloco do CAD.

#: Quantos números DISTINTOS daquela prancha precisam estar no texto do PDF
#: pra gente aceitar que ali existe mesmo uma tabela.
#: 🪤 Contagem é número PEQUENO e inteiro: "7" aparece em qualquer prancha, e
#: uma prova de UMA linha seria acaso com cara de medição. Três linhas
#: diferentes, com três números diferentes, todas dizendo que leram da tabela,
#: e os três achados no texto — isso é a tabela, não coincidência.
_MINIMO_DE_PROVAS_NA_PRANCHA = 3


def afirma_tabela_impressa(texto) -> bool:
    """A observação diz que o número foi lido de uma TABELA impressa?

    Vocabulário largo de propósito (tabela/legenda/quadro/planilha/relação/
    lista): cada disciplina escreve de um jeito, e foi o vocabulário estreito
    que deixou o nível 1 alcançando 24 linhas de 2.888.
    """
    t = str(texto or "")
    for m in _RE_AFIRMA_TABELA.finditer(t):
        # 🪤 A negação cabe dos DOIS lados: "sem tabela na prancha" (antes)
        # e "a tabela NÃO traz este item" (depois). A 1ª versão só olhava
        # pra trás e deixava passar a segunda — achado do guarda, não meu.
        if _RE_NEGA_TABELA.search(t[max(0, m.start() - 32):m.start()]):
            continue
        if _RE_NEGA_DEPOIS.search(t[m.end():m.end() + 32]):
            continue
        return True
    return False


# ── 07/12/2026: CITAR a tabela não é LER a quantidade nela ──────────────────
#: 🩸 O caso: PDF de uma casa térrea, 16 linhas de porta e janela com o selo
#: "MEDIDO da tabela impressa" e a própria observação dizendo "Contagem
#: visual … Confirmar com quadro de esquadrias". A prancha nem tinha quadro.
#: O conector de `_RE_AFIRMA_TABELA` é OPCIONAL: a palavra solta basta, e
#: número pequeno (1, 2, 3) sempre está no texto de um PDF.
#: 📊 Medido nas linhas gravadas em 90 dias: 205 com este selo, em 17
#: projetos. Refeitas com a régua de hoje e com esta, de graça (204 das 205
#: voltam com a de hoje — é o controle): 129 dizem "contagem visual", 52 só
#: citam a tabela como pendência, 9 dizem "quantidade estimada", 3 só têm
#: "quadro" no nome da peça. As 11 que sobram são leitura, mas a prancha
#: fica sem as três provas. NENHUMA das 204 mantém o selo.
#: 🔑 Quatro jeitos de citar sem ler, cada um com o seu motivo no log:
#:   contagem_visual     — a nota diz que os símbolos foram contados a olho
#:   quantidade_estimada — a nota diz que a quantidade é estimada
#:   tabela_a_conferir   — a tabela só aparece como pendência ("confirmar
#:                         com", "ver legenda do projeto")
#:   so_o_nome           — "quadro" é a peça (quadro de distribuição) ou a
#:                         palavra só está no nome do item, sem conector
#: 🪤 Só TIRA candidatas: quem não passa em `afirma_tabela_impressa` nunca
#: chega aqui. A trava das três provas é refeita com o que sobrou.
_RE_CONTADO_A_OLHO = _re.compile(
    r"\bcontagem\s+visual\b|\bcontad[ao]s?\s+visualmente\b", _re.IGNORECASE)

#: O substantivo vem ANTES: "quantidade estimada", "contagem visual estimada".
#: 🪤 O aviso do motor "⚠ ESTIMADO — este número foi LIDO…" tem o adjetivo na
#: frente e não casa — de propósito: aquela linha é justamente a que esta
#: porta existe pra promover.
_RE_QUANTIDADE_ESTIMADA = _re.compile(
    r"\b(?:quantidade|contagem|total)\b[^.;|]{0,40}\bestimad[ao]s?\b",
    _re.IGNORECASE)

#: Verbo de pendência na MESMA frase, antes da tabela: a tabela é onde o
#: cliente deve conferir, não de onde o número veio.
_RE_TABELA_A_CONFERIR = _re.compile(
    r"\b(?:confirmar|conferir|verificar|checar|validar|consultar|ver|vide|"
    r"depende[mr]?)\b", _re.IGNORECASE)

#: Onde a frase acaba. 🪤 Ponto só com espaço depois: "1.20x2.10" não parte.
_RE_FIM_DE_FRASE = _re.compile(r"[.;|](?:\s|$)|\s[—–-]\s")

#: "Quadro" que é PEÇA de elétrica, não tabela. Lista do que apareceu.
#: 🪤 "quadro geral" sozinho é a peça; "quadro geral de esquadrias" é tabela.
_RE_QUADRO_QUE_E_PECA = _re.compile(
    r"\s+(?:de\s+|d[ae]\s+)?(?:distribui|el[ée]tric|luz|for[çc]a|medi[çc]|"
    r"medidor|comando|disjuntor|energia|automa|prote[çc]|q[dglf]\w*\b|"
    r"(?:geral|parcial|terminal)(?:\s+de\s+(?:luz|for[çc]a|distribui|energia|"
    r"baixa|entrada)|(?!\s+d[eao]s?\s)))", _re.IGNORECASE)

#: O conector de procedência colado na palavra. No NOME do item é ele que
#: separa "conforme legenda de pontos elétricos" de "Quadro de distribuição".
_RE_CONECTOR_DE_LEITURA = _re.compile(
    r"\b(?:conforme|segundo|de\s+acordo\s+com|indicad[ao]s?\s+n[ao]s?|"
    r"lid[ao]s?\s+n[ao]s?|constam?\s+n[ao]s?|extra[íi]d[ao]s?\s+d[ao]s?)"
    r"(?:\s+[ao]s?)?\s*$", _re.IGNORECASE)

#: A frase que a consolidação do motor escreve: "mesma família (quadro)".
_RE_NOME_DA_FAMILIA = _re.compile(r"mesma\s+fam[íi]lia\s*\(\s*$", _re.IGNORECASE)


def _como_cita_a_tabela(texto, exige_conector=False) -> str:
    """"leitura", "pendencia", "nome" ou "" (não cita) — a melhor das citações.

    Mesmas negações de `afirma_tabela_impressa`: o que lá não conta, aqui
    também não. `exige_conector` é o modo do NOME do item.
    """
    t = str(texto or "")
    achou = ""
    for m in _RE_AFIRMA_TABELA.finditer(t):
        if _RE_NEGA_TABELA.search(t[max(0, m.start() - 32):m.start()]):
            continue
        if _RE_NEGA_DEPOIS.search(t[m.end():m.end() + 32]):
            continue
        antes = t[:m.start(1)]
        if (m.group(1).lower() == "quadro"
                and _RE_QUADRO_QUE_E_PECA.match(t[m.end():m.end() + 40])):
            achou = achou or "nome"
            continue
        if _RE_NOME_DA_FAMILIA.search(antes):
            achou = achou or "nome"
            continue
        cortes = list(_RE_FIM_DE_FRASE.finditer(antes))
        frase = antes[cortes[-1].end():] if cortes else antes
        if _RE_TABELA_A_CONFERIR.search(frase):
            achou = "pendencia"
            continue
        if exige_conector and not _RE_CONECTOR_DE_LEITURA.search(antes):
            achou = achou or "nome"
            continue
        return "leitura"
    return achou


def motivo_de_nao_ser_leitura_de_tabela(texto, descricao="") -> str:
    """"" quando a linha diz ter LIDO a quantidade numa tabela; senão o motivo.

    Motivos: `contagem_visual`, `quantidade_estimada`, `tabela_a_conferir`,
    `so_o_nome`. Só olha o texto — a prova do número é de quem chama.
    """
    obs = str(texto or "")
    if _RE_CONTADO_A_OLHO.search(obs):
        return "contagem_visual"
    if _RE_QUANTIDADE_ESTIMADA.search(obs):
        return "quantidade_estimada"
    na_obs = _como_cita_a_tabela(obs)
    if na_obs == "leitura":
        return ""
    no_nome = _como_cita_a_tabela(descricao, exige_conector=True)
    if no_nome == "leitura":
        return ""
    if "pendencia" in (na_obs, no_nome):
        return "tabela_a_conferir"
    return "so_o_nome"


#: 📏 13/12/2026 — QUANTO DO TEXTO DA PÁGINA A IA NÃO RECEBE. O leitor de PDF
#: manda para a IA os primeiros 3.000 caracteres do texto da página
#: (`analyzer`: `_corpo[:3000]`); o texto inteiro só alimenta a prova do quadro
#: impresso. 🩸 O caso: prancha de fundação com 11.201 caracteres e a legenda
#: de quantidades perto do fim — a leitura contou as marcas do desenho (67) e a
#: legenda dizia 75. 📏 90 dias, pelo log `motor:area-regra-vazia`: 422 de
#: 1.445 páginas (29%) passam de 3.000 caracteres, em 81 de 144 projetos;
#: mediana das cortadas 7.036. O que há nesse resto o banco não diz — é o que
#: este registro mede. SÓ REGISTRO: o corte e o prompt não mudam.
CORTE_DO_TEXTO_DA_PAGINA_PARA_A_IA = 3000
_RE_NUMERO_NO_TEXTO = _re.compile(r"(?<![\w.,])\d[\d.,]*(?!\w)")
_PALAVRAS_ALEM_DO_CORTE = (
    ("legenda", _re.compile(r"legenda", _re.IGNORECASE)),
    ("quant", _re.compile(r"\bquant|\bqtd|\bqtde", _re.IGNORECASE)),
    ("total", _re.compile(r"\btota(?:l|is)\b", _re.IGNORECASE)),
    ("quadro", _re.compile(r"\bquadro|\btabela", _re.IGNORECASE)),
    ("m2", _re.compile(r"m²|\bm2\b", _re.IGNORECASE)),
)


def texto_alem_do_corte(texto, corte: int = CORTE_DO_TEXTO_DA_PAGINA_PARA_A_IA):
    """O que o texto da página tem DEPOIS do corte que vai para a IA, ou None
    quando o texto cabe inteiro.

    {'total', 'alem', 'numeros', 'palavras'}: caracteres da página, quantos
    ficam de fora, quantos números há nesse resto e quais palavras de quadro
    ou legenda aparecem nele (com a contagem). PURA.
    """
    t = str(texto or "")
    if len(t) <= int(corte):
        return None
    resto = t[int(corte):]
    palavras = {}
    for nome, rx in _PALAVRAS_ALEM_DO_CORTE:
        n = len(rx.findall(resto))
        if n:
            palavras[nome] = n
    return {"total": len(t), "alem": len(resto),
            "numeros": len(_RE_NUMERO_NO_TEXTO.findall(resto)),
            "palavras": palavras}


def selo_da_tabela_impressa(linhas, numeros_por_prancha=None, so_leitura=False):
    """Promove CONTAGENS lidas de tabela cujo número está no texto do PDF.

    `linhas`: dicts com `arquivo`, `pagina`, `unidade`, `quantidade`,
    `texto`, `descricao`, `selo`, `origem` — o mesmo formato que
    `veredito_do_quadro_impresso` recebe, mais `selo`/`origem`.
    `numeros_por_prancha`: {(arquivo, pagina): frozenset de centésimos}.

    Devolve [{indice, motivo}] — só as promovidas. Nunca rebaixa.

    `so_leitura` (07/12/2026): deixa de fora a linha que CITA a tabela sem
    ter lido a quantidade nela (`motivo_de_nao_ser_leitura_de_tabela`), e a
    trava das três provas conta só as que ficaram.
    """
    nums = {(str(a or "").strip().lower(), p): v
            for (a, p), v in dict(numeros_por_prancha or {}).items()}

    def _nums_da(l):
        arq = str(l.get("arquivo") or "").strip().lower()
        if not arq:
            return None
        pg = l.get("pagina")
        if pg is not None:
            return nums.get((arq, int(pg)))
        cands = [v for (a, _p), v in nums.items() if a == arq]
        return cands[0] if len(cands) == 1 else None

    # 1ª passada: quem é candidata, e qual número dela está no texto
    candidatas = {}          # indice -> (chave da prancha, centesimos)
    for i, l in enumerate(linhas or []):
        selo = str(getattr(l.get("selo"), "value", l.get("selo")) or "").strip().lower()
        if selo != "estimado":
            continue
        if str(l.get("origem") or "").strip().lower() == "dxf_geom":
            continue          # CAD tem a prova da geometria, que é mais forte
        if str(l.get("unidade") or "").strip().lower() not in _UNIDADES_DE_CONTAGEM:
            continue
        obs = l.get("texto") or ""
        if not (afirma_tabela_impressa(obs) or afirma_tabela_impressa(l.get("descricao"))):
            continue
        if _RE_ADOCAO.search(str(obs)):
            continue          # a IA disse que adotou: não é leitura
        if so_leitura and motivo_de_nao_ser_leitura_de_tabela(
                obs, l.get("descricao")):
            continue          # cita a tabela, mas a quantidade não veio dela
        try:
            q = float(l.get("quantidade") or 0)
        except (TypeError, ValueError):
            continue
        if q <= 0 or abs(q - round(q)) > 1e-9:
            continue          # contagem é inteiro; fração aqui é outra coisa
        do_texto = _nums_da(l)
        if not do_texto:
            continue
        cent = int(round(q * 100))
        if cent not in do_texto:
            continue
        candidatas[i] = ((str(l.get("arquivo") or "").strip().lower(),
                          l.get("pagina")), cent)

    # 2ª passada: a trava anti-acaso — a prancha tem mesmo uma tabela?
    por_prancha = {}
    for i, (chave, cent) in candidatas.items():
        por_prancha.setdefault(chave, set()).add(cent)

    promovidos = []
    for i, (chave, cent) in sorted(candidatas.items()):
        distintos = len(por_prancha.get(chave, ()))
        if distintos < _MINIMO_DE_PROVAS_NA_PRANCHA:
            continue
        promovidos.append({
            "indice": i,
            "motivo": ("tabela impressa na prancha: a quantidade está escrita "
                       "no texto do PDF, com outras %d leituras da mesma "
                       "prancha conferidas" % (distintos - 1)),
        })
    return promovidos


# ══════════════════════════════════════════════════════════════════════════
#  A PRANCHA DONA DA DISCIPLINA — leitura por PROJETO, não por prancha
#  (24/09/2026)
# ══════════════════════════════════════════════════════════════════════════
#: 🩸 O caso: job b6df4f3d, 6 pranchas — DEMOLIR,
#: LAYOUT, ARQUITETURA, PONTOS, PISO, FORRO. Cada prancha é lida sozinha e
#: TODAS repetem a planta-base: o piso saiu por ambiente (lido na PONTOS,
#: 28,7 m²) E como porcelanato (lido na PISO, 28,39 m²); o forro saiu 28,7 m²
#: na PONTOS E 36 m² em 5 linhas na FORRO. Quem soma a coluna paga duas vezes.
#: 📊 90 dias: 24 de 175 projetos, 216 linhas de piso e 89 de forro lidas
#: FORA da prancha própria, num projeto que TINHA a prancha própria.
#:
#: 🔑 NÃO É LER TUDO JUNTO: as pranchas continuam lidas uma por vez (memória
#: do servidor). Isto roda DEPOIS, sobre a lista de linhas — sem arquivo,
#: sem IA.
#:
#: 🪤 As três armadilhas, tiradas dos nomes REAIS dos 24 projetos:
#:   1. "PISO" também é ANDAR ("PLANTA DE PISO - 1O PISO", "VIGA (PISO 1)");
#:      o andar sai do nome ANTES de classificar.
#:   2. Projeto de vários andares ("PAGINACAO TERREO" × "LAYOUT 1O PAV"):
#:      só é repetição dentro do MESMO andar.
#:   3. Rodapé e soco têm prancha própria ("P RODAPE", "P SOCALO").

_RE_ANDAR = [
    (_re.compile(r"\b(\d{1,2})\s*[Oºª°]?\s*(?:PAVTO|PAVIMENTO|PAV|ANDAR|PISO)\b"), r"\1PAV"),
    (_re.compile(r"\bPISO\s*(\d{1,2})\b"), r"\1PAV"),
    (_re.compile(r"\b(TERREO|SUBSOLO|SUPERIOR|INFERIOR|MEZANINO)\b"), r"\1"),
    (_re.compile(r"\bPAV(?:TO|IMENTO)?\.?\s*TIPO\b"), "TIPO"),
]
_RE_DONA = {
    "piso": _re.compile(r"\bPISOS?\b|\bPAGINAC|\bPAG\.?\s*PISO|\bPIS\b"),
    "rodape": _re.compile(r"\bRODAPES?\b|\bSOCALOS?\b|\bSOCULOS?\b"),
    "forro": _re.compile(r"\bFORROS?\b"),
}
#: 🔑 24/09 (simulação em 90 dias): a regra LARGA ("fora da dona = repetido")
#: tirava 274 linhas de 19 projetos, e muitas eram legítimas — piso tátil da
#: prancha de acessibilidade, piso da copa no DETALHE, calçada e rampa da
#: implantação, e o MEMORIAL virava "dono" de piso por falar de piso. A linha
#: só sai quando a prancha de onde ela veio é claramente de OUTRA disciplina
#: (pontos, elétrica, layout, demolição…) — que é o caso de verdade: a planta
#: de pontos repetindo o piso da planta-base.
_RE_OUTRA_DISCIPLINA = _re.compile(
    r"\bPONTOS?\b|\bELETRIC|\bHIDRAUL|\bLUMINOTEC|\bILUMINAC|\bLAYOUT\b|"
    r"\bDEMOLI|\bDEMOLIR\b|\bINTERRUPTOR|\bSPLIT\b|\bCLIMATIZ|\bAR\s*CONDIC|"
    r"\bINCENDIO\b|\bSPDA\b|\bLOGICA\b|\bMOBILIARIO\b|\bLUMINARIAS?\b")
#: nunca é DONA: fala de tudo sem ser planta de nada
_RE_NUNCA_DONA = _re.compile(r"\bMEMORIAL\b|\bDESCRITIVO\b|\bESPECIFICAC|\bCADERNO\b|"
                             # "Planta de DEMOLIÇÃO Forro" não é dona do forro NOVO
                             r"\bDEMOLI")
#: palavras que não dizem O QUE é a linha (pra conferir se a dona já tem igual)
_PALAVRAS_VAZIAS = {
    "para", "com", "sem", "conforme", "area", "areas", "tipo", "tipos", "especificacao",
    "material", "novo", "nova", "novos", "novas", "fornecimento", "instalacao",
    "execucao", "definir", "confirmar", "planta", "layer", "projeto", "legenda",
    "referencia", "acabamento", "total", "geral", "ambiente", "identificada",
    "memorial", "descritivo", "prancha", "quadro", "item", "itens", "servico"}


#: assunto = a própria disciplina: a linha fala do piso/forro INTEIRO
_CABECAS_DA_FAMILIA = {"piso", "pisos", "forro", "forros", "rodape", "rodapes",
                       "revestimento", "revestimentos", "pavimentacao"}


def _palavras_do_item(desc):
    """A palavra que diz O QUE é a linha — a 1ª que importa ("sanca",
    "piso", "forro", "sinalizacao"). 🪤 Comparar QUALQUER palavra era frouxo:
    "Sanca … perfil LED" casava com "Acabamento … perfil" da prancha de forro
    e a única sanca do projeto ia embora (simulação de 24/09)."""
    t = _sem_acento(str(desc or "")).lower()
    for w in _re.findall(r"[a-z]{4,}", t):
        if w not in _PALAVRAS_VAZIAS:
            return {w}
    return set()
#: nunca sai daqui: é outro serviço (demolir, remover) ou o que já existe
_RE_NAO_E_REPETICAO = _re.compile(
    r"demol|remo[cç]|remov|retirad|retirar|arranc|remanej|existente|reaproveit",
    _re.IGNORECASE)
_RE_RODAPE_ITEM = _re.compile(r"rodap|s[oó]culo|s[oó]calo", _re.IGNORECASE)
_RE_TETO_ITEM = _re.compile(r"\bteto\b|\bforro\b", _re.IGNORECASE)


def _nome_limpo(nome):
    # "08.18_P PISO_CLIENTE": o "_" é letra pro regex e matava a borda de PISO
    return _sem_acento(str(nome or "")).upper().replace("_", " ")


def andar_da_prancha(nome):
    """O andar que o nome da prancha declara ("TERREO", "1PAV", "TIPO"…), ou ""."""
    t = _nome_limpo(nome)
    for rx, rep in _RE_ANDAR:
        m = rx.search(t)
        if m:
            return m.expand(rep)
    return ""


def disciplinas_da_prancha(nome):
    """As disciplinas de que a prancha é DONA pelo nome: {'piso','rodape','forro'}.

    O andar é tirado ANTES ("PLANTA DE PISO - 1O PISO" é dona de piso;
    "VIGA (PISO 1)" não é)."""
    t = _nome_limpo(nome)
    if _RE_NUNCA_DONA.search(t):
        return set()
    for rx, _rep in _RE_ANDAR:
        t = rx.sub(" ", t)
    return {d for d, rx in _RE_DONA.items() if rx.search(t)}


def prancha_de_outra_disciplina(nome):
    """A prancha é, pelo nome, de uma disciplina que NÃO é piso/forro/rodapé
    (pontos, elétrica, layout, demolição…)? Só dessas sai repetição."""
    return bool(_RE_OUTRA_DISCIPLINA.search(_nome_limpo(nome)))


def familia_do_item(discipline, description):
    """'piso' | 'rodape' | 'forro' | None — a que prancha dona a linha pertence.

    Demolição, remoção e o que já existe NUNCA são repetição: são outro
    serviço, e a prancha de piso não os traz."""
    desc = str(description or "")
    if _RE_NAO_E_REPETICAO.search(desc):
        return None
    disc = _sem_acento(str(discipline or "")).lower()
    if "piso" in disc or "rodape" in disc:
        return "rodape" if _RE_RODAPE_ITEM.search(desc) else "piso"
    if "forro" in disc:
        return "forro"
    if "revestiment" in disc and _RE_TETO_ITEM.search(desc) and "pintura" in desc.lower():
        return "forro"      # pintura de teto é serviço do forro
    return None


def repetidos_entre_pranchas(items):
    """Índices das linhas lidas FORA da prancha dona da sua disciplina.

    Uma linha só sai quando: (a) o projeto tem uma prancha DONA daquela
    disciplina pelo nome; (b) do MESMO andar da prancha da linha; (c) essa
    dona trouxe uma linha do MESMO ASSUNTO (palavra em comum) — dona sem a
    linha não manda ninguém embora; e (d) a prancha da linha é, pelo nome, de
    OUTRA disciplina (pontos, layout…). Devolve (indices, detalhes), detalhes =
    [{indice, familia, de, dona, descricao}].
    """
    linhas = []
    for i, it in enumerate(items or []):
        ref = str(_campo_do_item(it, "ref_sheet", "") or "")
        fam = familia_do_item(_campo_do_item(it, "discipline", ""),
                              _campo_do_item(it, "description", ""))
        linhas.append((i, ref, fam))
    donas = {}                         # familia -> {prancha: andar}
    for _i, ref, _f in linhas:
        for d in disciplinas_da_prancha(ref):
            donas.setdefault(d, {})[ref] = andar_da_prancha(ref)
    if "rodape" not in donas and "piso" in donas:
        donas["rodape"] = dict(donas["piso"])      # sem prancha de rodapé, a de piso é a dona
    if not donas:
        return set(), []
    trouxe = {}                        # (familia, prancha dona) -> palavras das linhas dela
    for _i, ref, fam in linhas:
        if fam and ref in donas.get(fam, {}):
            trouxe.setdefault((fam, ref), set()).update(
                _palavras_do_item(_campo_do_item(items[_i], "description", "")))
    fora, det = set(), []
    for i, ref, fam in linhas:
        if not fam or fam not in donas or ref in donas[fam]:
            continue
        if not prancha_de_outra_disciplina(ref):
            continue       # planta baixa, detalhe, memorial, nome mudo: fica
        andar = andar_da_prancha(ref)
        # 🔑 a dona tem que JÁ TER uma linha do mesmo assunto (uma palavra que
        # diz o que é, em comum). Sanca só na prancha de luminotécnico, sem
        # sanca nenhuma na de forro, é a ÚNICA sanca do projeto: fica.
        _pal = _palavras_do_item(_campo_do_item(items[i], "description", ""))
        # 🩸 24/09 (filhote evb74149): "Piso — revestimento de piso do ambiente
        # SALA" na planta de LAYOUT não casava com "Fornecimento e assentamento
        # de porcelanato" da de PISO — e o piso saiu duas vezes de novo. Linha
        # cujo assunto é a PRÓPRIA disciplina ("piso", "forro"…) é a disciplina
        # inteira: basta a dona ter linha da família. Sanca continua exigindo sanca.
        _generica = bool(_pal & _CABECAS_DA_FAMILIA)
        dona = next((p for p, a in donas[fam].items()
                     if a == andar and (fam, p) in trouxe
                     and (_generica or (_pal & trouxe[(fam, p)]))), None)
        if dona is None:
            continue
        fora.add(i)
        det.append({"indice": i, "familia": fam, "de": ref, "dona": dona,
                    "descricao": str(_campo_do_item(items[i], "description", "") or "")[:70]})
    return fora, det


# ══════════════════════════════════════════════════════════════════════════
#  A RELEITURA RESPEITA O QUE O CLIENTE REJEITOU (24/09/2026) — regra nº7
# ══════════════════════════════════════════════════════════════════════════
#: 🩸 O caso: job b6df4f3d. A cliente rejeitou 4 linhas às 17:23
#: (administração local, limpeza final, mobilização, proteção); o filhote das
#: 17:35 trouxe as 4 de volta. `_fundir_revisoes_do_cliente` só lê
#: `action=edit` — rejeição era ignorada em TODA releitura.
#: 📊 90 dias: 104 releituras (8 reprocessos do cliente, 96 filhotes), 6 com
#: rejeição no pai, 19 linhas rejeitadas que voltariam.
#:
#: 🪤 A IA reescreve a descrição a cada leitura ("Administração local — equipe
#: de gestão…" virou "Administração local — mobilização, desmobilização…"):
#: casar pela frase exata, como a fusão das edições, não acha nada. Casa por
#: PALAVRAS PRINCIPAIS — e por isso as travas abaixo, porque aqui o erro é
#: APAGAR, e apagar errado é invisível pro cliente (duplicar ele vê).

_PALAVRAS_SEM_PESO_REJ = {
    "para", "com", "sem", "conforme", "area", "areas", "tipo", "especificacao",
    "material", "fornecimento", "instalacao", "execucao", "definir", "confirmar",
    "projeto", "obra", "obras", "durante", "incluindo", "variantes", "varias",
    "servico", "servicos", "todos", "todas", "geral", "total", "item", "itens"}
_SIMILARIDADE_MIN_REJ = 0.6
_TOL_QTD_REJ = 0.05


def _palavras_principais(desc):
    t = _sem_acento(str(desc or "")).lower()
    return {w for w in _re.findall(r"[a-z]{4,}", t)[:14] if w not in _PALAVRAS_SEM_PESO_REJ}


def _nome_do_servico(desc):
    """Palavras principais ANTES do travessão — o nome do serviço. A cauda
    ("— equipe de gestão…") é o que a IA reescreve a cada leitura."""
    return _palavras_principais(_re.split(r"\s[—–-]\s", str(desc or ""), maxsplit=1)[0])


def par_da_linha_rejeitada(rejeitada, itens, usados=None):
    """Índice da linha da leitura NOVA que é a mesma que o cliente REJEITOU, ou None.

    `rejeitada`: {description, unit, quantity} — a foto `_antes` da rejeição.
    Só casa quando TUDO vale: mesma unidade; nenhum atributo distintivo
    diferente (`pode_fundir`: PM1 ≠ PM2, 80x210 ≠ 90x210); quantidade igual
    (±5%) — exceto verba, que é genérica por natureza e é o que os clientes
    mais rejeitam; ≥60% das palavras principais em comum; linha que o cliente
    EDITOU (✏️) nunca; e UM vencedor só — empate não adivinha.
    """
    usados = usados or set()
    un = str((rejeitada or {}).get("unit") or "").strip().lower()
    desc_r = str((rejeitada or {}).get("description") or "")
    pal_r = _palavras_principais(desc_r)
    nome_r = _nome_do_servico(desc_r)
    if not un or len(pal_r) < 2:
        return None
    try:
        q_r = float((rejeitada or {}).get("quantity") or 0)
    except (TypeError, ValueError):
        q_r = 0.0
    melhores = []
    for i, it in enumerate(itens or []):
        if i in usados:
            continue
        if str(_campo_do_item(it, "unit", "") or "").strip().lower() != un:
            continue
        if str(_campo_do_item(it, "observations", "") or "").startswith("✏"):
            continue                       # ✏️ o cliente editou: é dele, fica
        d = str(_campo_do_item(it, "description", "") or "")
        if not pode_fundir(desc_r, d):
            continue
        if un != "vb":
            try:
                q = float(_campo_do_item(it, "quantity", 0) or 0)
            except (TypeError, ValueError):
                continue
            if q <= 0 or q_r <= 0 or abs(q - q_r) > _TOL_QTD_REJ * max(q, q_r):
                continue
        pal = _palavras_principais(d)
        if not pal:
            continue
        sim = len(pal_r & pal) / float(min(len(pal_r), len(pal)))
        # nome do serviço (antes do travessão) IGUAL, com 2+ palavras que pesam:
        # "Administração local de obra — <cauda que a IA reescreve>"
        nome = _nome_do_servico(d)
        if len(nome_r) >= 2 and len(nome) >= 2 and nome_r == nome:
            sim = max(sim, 1.0)
        if sim >= _SIMILARIDADE_MIN_REJ:
            melhores.append((sim, i))
    if not melhores:
        return None
    melhores.sort(reverse=True)
    if len(melhores) > 1 and abs(melhores[0][0] - melhores[1][0]) < 1e-9:
        return None                        # empate: não adivinha
    return melhores[0][1]


# ══════════════════════════════════════════════════════════════════════════
#  VERBAS PRELIMINARES NUMA LINHA SÓ, A DEFINIR (24/09/2026, decisão do Pedro)
# ══════════════════════════════════════════════════════════════════════════
#: 📊 90 dias: 25 das 440 rejeições de cliente são estas verbas gerais
#: (administração local, mobilização, limpeza final, proteção, canteiro,
#: placa), em 8 dos 43 projetos revisados — e dois clientes em dois dias
#: apagaram as MESMAS quatro, uma a uma. A IA sugere cada uma como "1 vb" em
#: várias pranchas; escopo e valor dependem do contrato e do canteiro, não do
#: desenho. Pedro, 24/09: "uma linha só, a definir".
#:
#: 🚫 Nunca junta o que EMBALA outro serviço (a revisão de 15/09 do
#: `_juntar_admin_local` pegou um sprinkler engolido) nem demolição/remoção —
#: essas saem do DESENHO (prancha de demolir), não são verba genérica.

_RE_VERBA_PRELIMINAR = _re.compile(
    r"administra[cç][aã]o\s+local|\bmobiliza|\bdesmobiliza|\bcanteiro|\btapume|"
    r"limpeza\s+(?:final|geral|permanente|fina|de\s+obra|da\s+obra)|"
    r"prote[cç][aã]o\s+(?:de|das|dos|do|da)\s+(?:[aá]reas?|pisos?|superf|mobili|esquadri|revestiment|existente)|"
    r"placa\s+de\s+obra|instala[cç][oõ]es\s+provis|liga[cç][oõ]es\s+provis|"
    r"servi[cç]os\s+preliminares",
    _re.IGNORECASE)
_RE_NAO_E_VERBA_GERAL = _re.compile(
    r"sprinkler|inc[eê]ndio|el[eé]tric|hidr[aá]ulic|estrutur|concret|impermeab|"
    r"demoli|remo[cç]|retirad|arranc|pintura|porcelan|cer[aâ]mic|lumin",
    _re.IGNORECASE)


def e_verba_preliminar(desc, unit, confidence="", observations=""):
    """A linha é verba GERAL de obra (vai pra linha única)?

    Só o NOME do serviço (antes do travessão) decide o que é; a descrição
    inteira decide o que NÃO pode ser (serviço embalado junto)."""
    if str(unit or "").strip().lower() != "vb":
        return False
    if str(getattr(confidence, "value", confidence) or "").strip().lower() == "confirmado":
        return False
    if str(observations or "").startswith("✏"):
        return False                       # ✏️ o cliente mexeu: é dele
    d = str(desc or "")
    nome = _re.split(r"\s[—–-]\s", d, maxsplit=1)[0]
    if not _RE_VERBA_PRELIMINAR.search(nome):
        return False
    return not _RE_NAO_E_VERBA_GERAL.search(d)


# ── Parede pelo NOME do serviço (derivações com o pé-direito) ─────────────────
# 🩸 24/09/2026 — job `0a999117` (projeto de GÁS): "Tubulação de gás natural
# embutida em tubo MMC — … inclui … recomposição de ALVENARIA/reboco" em metro
# virou 1.088 m de parede, e a derivação de pintura escreveu 6.530 m² de
# "Pintura látex sobre paredes internas" num projeto sem uma parede sequer. Foi
# a 1ª linha PD.1 da base inteira. A regra aceitava a palavra em QUALQUER ponto
# do texto.
# 📊 Medido antes (120 dias, m/ml, qtd>0): palavra de parede só na CAUDA = 36
# linhas em 25 projetos e NENHUMA é parede (eletroduto até 2.200 m, rodapé,
# demolição, rufo, corrimão, "geometria de linhas de plantas" 3.852 m). Com a
# palavra no nome ainda entram "Demolição de alvenaria" (9 linhas) e "Eletroduto
# embutido no piso ou parede" (6) — por isso a regra é a CABEÇA do nome, não a
# presença da palavra.
_RE_SERVICO_ANTES_DA_PAREDE = _re.compile(
    r"^(?:(?:fornecimento|instala[çc][ãa]o|execu[çc][ãa]o|constru[çc][ãa]o|"
    r"levantamento|comprimento|metragem|extens[ãa]o|total|linear|e|de|da|do|"
    r"das|dos|em)\s+)+")
_RE_CABECA_PAREDE = _re.compile(
    r"^(?:paredes?|alvenarias?|divis[óo]rias?|drywall|meia[- ]paredes?|"
    r"tabiques?)\b")
# Cabeça FRACA só vale com a palavra de parede no próprio nome:
# "Fechamento vertical / parede" é parede; "Vedação de juntas com silicone" não.
# "Mureta em alvenaria" é; "Muro de arrimo em concreto armado" (150 m na base)
# e "Mureta em concreto" (222 m) não — a regra antiga também não os contava.
_RE_CABECA_FRACA_PAREDE = _re.compile(r"^(?:fechamento|veda[çc][ãa]o|muros?|muretas?)\b")
_RE_PALAVRA_PAREDE = _re.compile(r"\b(?:paredes?|alvenarias?|divis[óo]rias?|drywall)\b")


#: Nome de LAYER de parede (não de serviço): a palavra é um pedaço inteiro do
#: nome ("ARQ-ALV", "A-WALL", "00_PAREDE", "parede drywall"). 🪤 Ficam de fora
#: os layers que moram junto da parede e não são o traço dela: hachura/padrão,
#: acabamento, revestimento, piso, forro, cota, texto e o eixo do quadriculado —
#: e a INSTALAÇÃO que corre na parede ("ELETRODUTO PAREDE"): eletroduto é linha
#: ÚNICA, e parear dois paralelos cortaria a medição dele pela metade.
_RE_LAYER_PAREDE = _re.compile(
    r"(?:^|[^a-z])(?:paredes?|alvenarias?|alven|alv|walls?|drywall|divisorias?|vedacao)(?:[^a-z]|$)")
_RE_LAYER_NAO_PAREDE = _re.compile(
    r"(?:^|[^a-z])(?:patt|pattern|hach\w*|hatch\w*|fnsh|finish|acab\w*|revest\w*|piso|forro|"
    r"cotas?|dim|textos?|txt|eixos?|eletrod\w*|tubo\w*|tubula\w*|hidr\w*|esgoto|agua|gas|"
    r"eletric\w*|lumin\w*|tomadas?|dutos?|cabos?|leitos?|calhas?)(?:[^a-z]|$)")


_TOKENS_HACHURA_DE_PAREDE = {"alv", "tijolo", "wall", "dw", "drywall", "parede", "paredes"}
_TOKENS_NAO_E_SECAO = {"selo", "corta", "fogo", "cortafogo", "vao", "pilar", "pilares"}


def layer_de_hachura_de_parede(nome) -> bool:
    """O layer é o PREENCHIMENTO da parede na planta (alvenaria, tijolo, drywall)?

    🩸 27/09/2026 (estudo de leitura, item 1): a hachura que preenche a
    ESPESSURA da parede cortada virava "m² de drywall" com ✓ — shaft 0,18 m² ✓
    (real ~2,5), drywall 1,44 m² ✓ (uma parede de ~23 m). Por TOKEN, com
    'alv'/'tijolo' também no começo do token ('ALV1', 'TIJOLO 9'). Selo
    corta-fogo, vão e pilar ficam fora: são peça ou buraco, não seção.
    """
    n = _minusculo_sem_acento(str(nome or ""))
    toks = [t for t in _re.split(r"[\s_\-.]+", n) if t]
    if any(t in _TOKENS_NAO_E_SECAO for t in toks):
        return False
    return layer_e_parede(nome) or any(
        t in _TOKENS_HACHURA_DE_PAREDE or t.startswith(("alv", "tijolo")) for t in toks)


#: 🩸 06/10/2026 — reforma de escritório: "demolir" e "a construir" eram a
#: parede a demolir e a nova, em duas faces, e o nome não dizia "parede": a
#: correção face → eixo não rodava ("Demolição de paredes = 91,95 ml" contra
#: ~48 pelo eixo). É a convenção mais comum de projeto de reforma. Por TOKEN:
#: todo pedaço do nome é o ESTADO da obra ou um prefixo genérico ("ARQ-DEMOLIR",
#: "PDF_Arq Construir", "ARQ_À REMOVER"). 🪤 Com objeto no nome não é parede: o
#: Archicad põe "Novo_" em TODO layer (portas, pergolado, laje — 90–99 % em
#: duas linhas), e há "BRISE_EXECUTAR", "MOBILIÁRIO NOVO", "PISO A DEMOLIR".
#: Só os estados vistos no acervo; número solto também não ("Novo_0").
_RE_ESTADO_DA_REFORMA = _re.compile(
    r"^(?:constru\w*|demol\w*|executar|remov\w*|retirar|reforma|novos?|novas?)$")
_PREFIXOS_GENERICOS_DE_LAYER = {"a", "ar", "arq", "arquitetura", "lb", "l", "pdf", "pdf2", "layer",
                                "de", "da", "do", "em", "e"}


def _layer_so_do_estado_da_reforma(n) -> bool:
    toks = [t for t in _re.split(r"[^a-z0-9]+", n) if t]
    return (any(_RE_ESTADO_DA_REFORMA.match(t) for t in toks)
            and all(_RE_ESTADO_DA_REFORMA.match(t) or t in _PREFIXOS_GENERICOS_DE_LAYER for t in toks))


def layer_e_parede(nome) -> bool:
    """O LAYER é o traço da parede? (ver `_RE_LAYER_PAREDE` e o layer que é só o
    estado da reforma, `_RE_ESTADO_DA_REFORMA`)"""
    n = _minusculo_sem_acento(str(nome or ""))
    return (bool(_RE_LAYER_PAREDE.search(n) or _layer_so_do_estado_da_reforma(n))
            and not _RE_LAYER_NAO_PAREDE.search(n))


#: H95 (04/10/2026) — o layer genérico de ARQUITETURA (a palavra inteira:
#: "4 - ARQUITETURA 01", "ARQ_ARQUITETURA"; não "arquiteturapaisagismo") entra
#: na RÉGUA DA ESPESSURA do H51 (`dwg_extractor.espessura_dos_pares`) — e SÓ
#: lá. 🩸 Num projeto do acervo (cm lido como mm) as paredes estavam em
#: "4 - ARQUITETURA 01..06" (layers de ESPESSURA DE PENA, não de andar) e o
#: H51 não as via: 6 linhas de alvenaria saíram ✓ com a unidade errada (de
#: 0,05× a ~6× por linha). Antes × depois do extract nos 342 DXF do acervo:
#: muda só esse desenho; nenhuma soma, nenhum alarme falso.
#: Ficam de fora o `_RE_LAYER_NAO_PAREDE` e o que mora no layer de arquitetura
#: sem ser parede: mobiliário, equipamento, layout, paisagismo, vegetação.
_RE_LAYER_ARQUITETURA = _re.compile(r"(?:^|[^a-z])arquitetura(?:[^a-z]|$)")
_RE_ARQUITETURA_NAO_PAREDE = _re.compile(
    r"(?:^|[^a-z])(?:mobili\w*|equip\w*|layout|paisag\w*|vegeta\w*)(?:[^a-z]|$)")


def layer_de_arquitetura(nome) -> bool:
    """O LAYER genérico de arquitetura entra na régua da espessura (H95)?
    Só pra MEDIR a espessura das paredes — não vira parede em mais nada."""
    n = _minusculo_sem_acento(str(nome or ""))
    return (bool(_RE_LAYER_ARQUITETURA.search(n)) and not _RE_LAYER_NAO_PAREDE.search(n)
            and not _RE_ARQUITETURA_NAO_PAREDE.search(n))


def e_parede_pelo_nome(descricao):
    """A linha É parede? Decide a CABEÇA do nome do serviço (antes do travessão).

    "Alvenaria de vedação — bloco cerâmico"            → sim
    "Comprimento total de paredes drywall — layer …"   → sim (pula o serviço)
    "Tubulação de gás — … recomposição de alvenaria"   → NÃO (palavra na cauda)
    "Demolição de alvenaria existente"                 → NÃO (é demolição)
    "Eletroduto embutido no piso ou parede"            → NÃO (é eletroduto)
    """
    nome = _re.split(r"\s*[—–]\s*", descricao or "", maxsplit=1)[0]
    nome = " ".join(nome.replace("_", " ").lower().split())
    resto = _RE_SERVICO_ANTES_DA_PAREDE.sub("", nome)
    if _RE_CABECA_PAREDE.match(resto):
        return True
    return bool(_RE_CABECA_FRACA_PAREDE.match(resto) and _RE_PALAVRA_PAREDE.search(resto))


# ── Leitura por FOLHA: o que é cada desenho do arquivo ────────────────────────
# 🩸 24/09/2026 — job `0a999117` (projeto de gás de um prédio de 7 andares): um
# DWG com 12 folhas — plantas, ESQUEMA VERTICAL e detalhes lado a lado no mesmo
# modelspace. O motor somava o layer de tubo do arquivo inteiro: 1.088 m "✓
# MEDIDO" = plantas UMA vez + 837 m do esquema vertical (o mesmo tubo redesenhado,
# "SEM ESCALA") + 33 m de detalhes. O certo, pelas plantas × andares, era ~518 m.
# E "PLANTA BAIXA QUARTO/QUINTO/SEXTO PAVIMENTO" desenhada uma vez vale por três.
# Fogões: 31 contados, 42 no prédio. É a mesma raiz do "TIPO 6X" do mesmo dia.
# O arquivo já diz tudo isso: a folha diz QUE PEDAÇO do modelspace mostra e o
# título diz O QUE é. Estas duas funções leem o título; a geometria fica no
# extrator (`dwg_extractor.mapa_de_folhas`).

def _minusculo_sem_acento(s):
    return "".join(c for c in _ud.normalize("NFD", s or "")
                   if _ud.category(c) != "Mn").lower()


# Desenho que NÃO entra na soma: é o mesmo objeto redesenhado de outro jeito
# (esquema, isométrico, diagrama) ou um recorte ampliado (detalhe, ampliação).
# Situação/localização são a planta do terreno em escala pequena, com o prédio
# de novo dentro.
_RE_DESENHO_FORA_DA_SOMA = _re.compile(
    r"\b(?:esquema|isometric|diagrama|unifilar|multifilar|trifilar|detalhe|"
    r"detalhamento|det\b|ampliacao|ampliad|situacao|localizacao|"
    # 25/09: "3D - Térreo - Banho" (vista 3D do Revit) é o isométrico da
    # tubulação — sem isto, o "térreo" do nome fazia dela uma PLANTA
    r"3d\b|axonometric|"
    # 25/09: PLANTA-CHAVE é o mapinha de onde a folha fica no conjunto — o
    # contorno do prédio em escala pequena, desenhado no layer do leito
    r"planta\s*-?\s*chave|key\s*-?\s*plan)")
# VISTA (corte, elevação, fachada): o objeto visto DE LADO.
# 24/09: ficava inteira na soma — nas elevações de um lavabo, tirar a vista
# levava a ÁREA de 50,5 para 30,0 m² (o REVESTIMENTO DE PAREDE só existe nela).
# 🩸 25/09 (job 53f0483f): nos cortes de uma subestação o COMPRIMENTO do leito
# visto de lado somou ~1,4 km ao da planta. Linha em vista é contorno de peça
# de pé ou o mesmo trecho da planta visto de novo — não é metro de nada.
# Regra desde então (ver `dwg_extractor.aplicar_leitura_por_folha`): na vista
# o comprimento sai; a área fica — menos, no CORTE, a faixa fina da seção
# cortada (laje "31 m²" que era espessura × vão); bloco sai quando o mesmo
# bloco aparece fora da vista no arquivo.
_RE_DESENHO_VISTA = _re.compile(
    r"\b(?:corte|fachada|elevacao|elev|vista|perspectiva)\b")
_RE_DESENHO_CORTE = _re.compile(r"\b(?:corte|secao|section)\b")
#: 🩸 27/09: "PAGINAÇÃO DE PISO" (a planta do piso, sem a palavra "planta") não
#: era desenho nenhum — e a folha de detalhe do banheiro somava a planta, a
#: paginação e o forro do MESMO banheiro. Layout é planta pelo mesmo motivo.
_RE_DESENHO_PLANTA = _re.compile(
    r"\b(?:planta|pavimento|pav|terreo|subsolo|garagem|cobertura|telhado|"
    r"mezanino|andar|paginacao|layout|leiaute)\b")


# 🩸 Medido no acervo local (24/09): o texto de LEGENDA "SIGLA DE AMPLIAÇÃO I
# 'XX' número da ampliação" virou título e tirou 448 m de uma planta inteira.
# Texto solto só é título quando COMEÇA pelo que o desenho é (o atributo
# TITULO* do carimbo não precisa disto — ele já é título por definição).
_RE_COMECO_DE_TITULO = _re.compile(
    r"^\s*(?:\d{1,3}\s*[.\-–:)]?\s*)?(?:planta|esquema|isometric|diagrama|unifilar|"
    r"detalhe|detalhamento|det\b|ampliacao|ampliad|situacao|localizacao|corte|"
    r"fachada|elevacao|elev\b|vista|perspectiva|pavimento|terreo|subsolo|garagem|"
    r"cobertura|telhado|mezanino|paginacao|layout|leiaute)")


# 🩸 25/09/2026 — títulos de uma folha industrial vinham `%%UCORTE "A-A"`: o
# código de SUBLINHADO do AutoCAD na frente, e "começa pelo tipo" dava falso.
_RE_SUBLINHADO_AUTOCAD = _re.compile(r"%%[uUoO]")


def parece_titulo_de_desenho(texto):
    """Um TEXTO solto pode ser o título do desenho? Só se começar pelo que ele é."""
    texto = _RE_SUBLINHADO_AUTOCAD.sub("", texto or "")
    return bool(_RE_COMECO_DE_TITULO.match(_minusculo_sem_acento(texto)))


# 🩸 30/09/2026 (estudo do acervo, elétrico de uma casa de ~50 m²) — a folha
# inteira era UMA janela com o título "PLANTA BAIXA - DIAGRAMAS": a planta com
# os eletrodutos no canto e, no resto, quadro de cargas e unifilar. "diagrama"
# é testado antes de "planta", a folha foi pra 'fora' e o comprimento caiu de
# 4.061 para 51 m — somem os ~133 m de eletroduto e as tomadas.
# 🔑 Só volta a ser planta o título COMPOSTO (com separador) em que uma parte
# diz "planta" e TODA parte de fora é diagrama elétrico: o unifilar é desenhado
# em layer próprio, não redesenha o eletroduto. Esquema e isométrico ficam
# 'fora' — eles SÃO o tubo da planta de novo (o 837 m do esquema vertical).
# "DETALHE PLANTA BAIXA TÍPICA" (sem separador) também continua 'fora'.
# 📏 Nos 97 DXF do acervo local, 21 têm desenho 'fora'; só este é composto.
_RE_SEPARADOR_DE_TITULO = _re.compile(r"\s+[-–—+|]\s+|\s*/\s*|\s+e\s+")
_RE_SO_DIAGRAMA_ELETRICO = _re.compile(r"\b(?:diagrama|unifilar|multifilar|trifilar)")
_RE_PALAVRA_PLANTA = _re.compile(r"\bplanta\b")


def _planta_e_diagrama_na_mesma_folha(t):
    """t já em minúsculo sem acento. "planta baixa - diagramas" → True."""
    # sem separador sai 1 parte só — e ela já é 'fora' (o título casou): nunca é planta
    partes = [p for p in _RE_SEPARADOR_DE_TITULO.split(t) if p.strip()]
    fora = [p for p in partes if _RE_DESENHO_FORA_DA_SOMA.search(p)]
    planta = [p for p in partes if p not in fora and _RE_PALAVRA_PLANTA.search(p)]
    return bool(planta) and all(_RE_SO_DIAGRAMA_ELETRICO.search(p) for p in fora)


def tipo_do_desenho(titulo):
    """'fora' (não soma), 'vista' (fica como está), 'planta' (soma) ou '' (não sei).

    "PLANTA BAIXA TÉRREO"                  → 'planta'
    "ESQUEMA VERTICAL DE GÁS"              → 'fora'
    "DETALHE PLANTA BAIXA TÍPICA DO PI"    → 'fora'   (detalhe ganha de planta)
    "PLANTA BAIXA - DIAGRAMAS"             → 'planta' (folha com as duas coisas)
    "ELEVAÇÃO 1" / "CORTE AA"              → 'vista'  (revestimento de parede mora aqui)
    "LEGENDA"                              → ''
    """
    # %%U/%%O (sublinhado do AutoCAD) colado na palavra: "%%UCORTE" não é "corte"
    t = _minusculo_sem_acento(_RE_SUBLINHADO_AUTOCAD.sub("", titulo or ""))
    if _RE_DESENHO_FORA_DA_SOMA.search(t):
        if _planta_e_diagrama_na_mesma_folha(t):
            return "planta"
        return "fora"
    if _RE_DESENHO_VISTA.search(t):
        return "vista"
    if _RE_DESENHO_PLANTA.search(t):
        return "planta"
    return ""


def vista_e_corte(titulo):
    """True quando a vista é um CORTE (a faixa fina da seção cortada sai da
    soma); False pra elevação/fachada (toda a área é revestimento, fica)."""
    return bool(_RE_DESENHO_CORTE.search(
        _minusculo_sem_acento(_RE_SUBLINHADO_AUTOCAD.sub("", titulo or ""))))


# 🩸 13/12/2026 — uma escola em 8 DXF exportados do Revit: 2 plantas, 5 cortes e
# as elevações, um arquivo cada. As esquadrias contadas em cada corte e nas
# elevações viraram linha com selo, ao lado das mesmas peças nas plantas (91
# linhas de esquadria com selo, 83 delas com o aviso de repetição).
# O registro `motor:vistas-do-revit` não viu: ele lê o nome da VISTA dentro do
# nome do bloco, e ali a vista se chama só "dd", "ee" — a palavra "corte" está
# no NOME DO ARQUIVO (5 de 6 arquivos saíram `cortes=0 sem_tipo=[dd; ee]`). E a
# régua que tira do corte a família que a planta já conta
# (`dwg_extractor.aplicar_leitura_por_folha`) compara DENTRO do arquivo: aqui a
# planta era outro arquivo do projeto.
# 🔑 SÓ MEDE (log `motor:corte-entre-arquivos`): nos arquivos que o nome diz
# serem de corte, seção, elevação ou fachada, quantas peças são de família que
# os OUTROS arquivos de CAD do projeto também contam, e quantas linhas da
# planilha vieram deles. Não decide nada.
# 🪤 "vista" no nome NÃO entra (no Revit é também nome de vista de planta). O
# nome que diz planta junto ("PLANTA E CORTES") fica do lado dos outros.
# 🪤 Borda por LETRA, não `\b`: "corte1" e "corte_aa" são corte.
_RE_ARQUIVO_DE_CORTE = _re.compile(
    r"(?<![a-z])(?:cortes?|secao|secoes|sections?|elevacao|elevacoes|elev|fachadas?)(?![a-z])")
_UNIDADES_DE_PECA_CONTADA = frozenset({"un", "und", "pç", "pc", "cj"})


def arquivo_de_corte_pelo_nome(nome) -> bool:
    """O NOME do arquivo (ou do `ref_sheet`) diz que ele é só de corte, seção,
    elevação ou fachada? "corte dd.dxf" → True; "PLANTA E CORTES.dxf" → False."""
    t = _re.sub(r"[\W_]+", " ", radical_da_prancha(nome))
    return bool(_RE_ARQUIVO_DE_CORTE.search(t)) and not _RE_DESENHO_PLANTA.search(t)


def corte_entre_arquivos(familias_por_arquivo) -> dict:
    """{} sem arquivo de corte pelo nome ou sem outro arquivo com peça na conta;
    senão {cortes, outros, pecas, na_planta, cabe, so_no_corte, arquivos, familias}.

    `familias_por_arquivo` = {arquivo: {família: peças na conta}}.
    pecas = peças na conta dos arquivos de corte; na_planta = as de família que
    algum OUTRO arquivo também conta; cabe = dessas, as de família em que o
    arquivo de corte mostra NO MÁXIMO o que os outros contam, somados (a
    elevação que mostra mais que a planta é o único registro do resto);
    so_no_corte = as de família que só o corte tem;
    arquivos = {arquivo de corte: [peças, na_planta, cabe]};
    familias = {família: [nos cortes, nos outros]}, as 6 que mais repetem.
    Função PURA."""
    fam = {}
    for arq, d in (familias_por_arquivo or {}).items():
        limpo = {}
        for f, n in (d or {}).items():
            try:
                n = int(n or 0)
            except (TypeError, ValueError):
                continue
            if n > 0 and str(f).strip():
                limpo[str(f)] = n
        if limpo:
            fam[str(arq)] = limpo
    cortes = sorted(a for a in fam if arquivo_de_corte_pelo_nome(a))
    outros = [a for a in fam if a not in cortes]
    if not cortes or not outros:
        return {}
    fora = {}
    for a in outros:
        for f, n in fam[a].items():
            fora[f] = fora.get(f, 0) + n
    out = {"cortes": len(cortes), "outros": len(outros), "pecas": 0, "na_planta": 0,
           "cabe": 0, "so_no_corte": 0, "arquivos": {}, "familias": {}}
    repete = {}
    for a in cortes:
        pecas = sum(fam[a].values())
        na = sum(n for f, n in fam[a].items() if f in fora)
        cabe = sum(n for f, n in fam[a].items() if f in fora and n <= fora[f])
        out["arquivos"][a] = [pecas, na, cabe]
        out["pecas"] += pecas
        out["na_planta"] += na
        out["cabe"] += cabe
        for f, n in fam[a].items():
            if f in fora:
                repete[f] = repete.get(f, 0) + n
    out["so_no_corte"] = out["pecas"] - out["na_planta"]
    out["familias"] = {f: [n, fora[f]] for f, n in
                       sorted(repete.items(), key=lambda kv: (-kv[1], kv[0]))[:6]}
    return out


def linhas_de_arquivo_de_corte(items) -> dict:
    """As linhas de CONTAGEM (un, pç, cj) com quantidade que vieram de prancha
    que o nome diz ser de corte/elevação: {linhas, com_selo, un_com_selo,
    com_aviso} — com_aviso = as com selo que já levam um dos avisos de
    repetição. Só conta. Função PURA."""
    out = {"linhas": 0, "com_selo": 0, "un_com_selo": 0, "com_aviso": 0}
    for it in items or []:
        if str(_campo_do_item(it, "unit", "") or "").strip().lower() not in _UNIDADES_DE_PECA_CONTADA:
            continue
        try:
            q = float(_campo_do_item(it, "quantity", 0) or 0)
        except (TypeError, ValueError):
            continue
        if q <= 0 or not arquivo_de_corte_pelo_nome(_campo_do_item(it, "ref_sheet", "")):
            continue
        out["linhas"] += 1
        selo = _campo_do_item(it, "confidence", "")
        if str(getattr(selo, "value", selo) or "").strip().lower() != "confirmado":
            continue
        out["com_selo"] += 1
        out["un_com_selo"] += int(round(q))
        obs = str(_campo_do_item(it, "observations", "") or "")
        if "Este serviço aparece em" in obs or MARCA_MESMA_ESQUADRIA in obs:
            out["com_aviso"] += 1
    return out


# 🩸 08/12/2026 — uma folha de PDF só com cortes e fachadas de uma casa teve os
# retângulos dos cortes lidos como 15 cômodos (83 m²), e a medida foi pro piso,
# pro contrapiso e pra laje. A medição vetorial do PDF não sabe o que a folha
# desenha, e nenhum registro dizia: o arquivo é apagado depois do job e não dava
# pra contar no banco quantas folhas medidas são assim.
# 🔑 SÓ CONTA os títulos que o texto da página traz (log
# `pdfvec:desenhos-da-pagina`). Não decide nada.
def desenhos_ditos_no_texto(texto) -> dict:
    """{'planta', 'vista', 'corte', 'fora'}: quantas LINHAS do texto de uma
    página são título de desenho, por tipo (`tipo_do_desenho`); `corte` é a
    parte das vistas que é corte. Linha longa (frase de nota) não é título, e
    a linha tem de COMEÇAR pelo que o desenho é (`parece_titulo_de_desenho`)."""
    out = {"planta": 0, "vista": 0, "corte": 0, "fora": 0}
    for linha in str(texto or "").splitlines():
        linha = linha.strip()
        if not linha or len(linha) > 60 or not parece_titulo_de_desenho(linha):
            continue
        t = tipo_do_desenho(linha)
        if t in out:
            out[t] += 1
            if t == "vista" and vista_e_corte(linha):
                out["corte"] += 1
    return out


#: 04/12: perspectiva é vista, mas NÃO em verdadeira grandeza — a área desenhada
#: nela não é a área da peça. Ver `vista_e_perspectiva`.
_RE_DESENHO_PERSPECTIVA = _re.compile(r"\bperspectiv")


def vista_e_perspectiva(titulo):
    """True quando a vista é uma PERSPECTIVA ("PERSPECTIVA 01", "corte
    perspectivado"). Elevação, fachada e corte são projeção ortogonal: a área
    da hachura ali é a do revestimento. Na perspectiva o plano está encurtado,
    então a área desenhada não mede nada.

    🩸 04/12/2026 — 2 projetos de cliente (17/11 e 23/10) tiraram da MESMA
    perspectiva "impermeabilização de laje de varanda 670,65 m²" e
    "revestimento de fachada 716,68 m²", os dois BRANCOS: a perspectiva caía
    em 'vista' e a área da vista fica (é onde mora o revestimento de parede).
    Usada só com a chave PERSPECTIVA_SEM_AREA (ver `aplicar_leitura_por_folha`).
    """
    return bool(_RE_DESENHO_PERSPECTIVA.search(
        _minusculo_sem_acento(_RE_SUBLINHADO_AUTOCAD.sub("", titulo or ""))))


_ORDINAIS = {
    "primeiro": 1, "segundo": 2, "terceiro": 3, "quarto": 4, "quinto": 5,
    "sexto": 6, "setimo": 7, "oitavo": 8, "nono": 9, "decimo": 10,
}
_ORD = r"(?:primeiro|segundo|terceiro|quarto|quinto|sexto|setimo|oitavo|nono|decimo)"
_NUM = r"\d{1,2}\s*[ºª°o]?"
_SEP = r"\s*(?:,|/|-|–|\be\b)\s*"
_RE_PAV = r"\s*(?:pav|andar|pisos?\b)"
_RE_LISTA_NUM = _re.compile(r"((?:" + _NUM + _SEP + r")+" + _NUM + r")" + _RE_PAV)
_RE_LISTA_ORD = _re.compile(r"((?:" + _ORD + _SEP + r")+" + _ORD + r")" + _RE_PAV)
_RE_FAIXA_NUM = _re.compile(r"(\d{1,2})\s*[ºª°o]?\s*(?:ao|a|ate)\s*(\d{1,2})\s*[ºª°o]?" + _RE_PAV)
_RE_FAIXA_ORD = _re.compile("(" + _ORD + r")\s*(?:ao|a|ate)\s*(" + _ORD + ")" + _RE_PAV)
_RE_UM_ANDAR = _re.compile(
    r"(?:\b" + _ORD + r"|\b\d{1,2}\s*[ºª°o]?)" + _RE_PAV
    + r"|\b(?:terreo|subsolo|mezanino|cobertura|telhado|garagem)\b")
_RE_TIPO_VEZES = _re.compile(
    r"\btipo\b[^0-9]{0,20}?\(?\s*(\d{1,2})\s*x\b|\btipo\b[^0-9]{0,20}?\bx\s*(\d{1,2})\b|"
    r"\b(\d{1,2})\s*x\s*\)?\s*$")


def andares_do_titulo(titulo):
    """Quantos andares um desenho representa → (n, como). n=1 quando não dá pra saber.

    "PLANTA BAIXA PRIMEIRO E SEGUNDO PAVIMENTO"      → (2, 'lista')
    "PLANTA BAIXA QUARTO/QUINTO/SEXTO PAVIMENTO"     → (3, 'lista')
    "4 - 5 E 6 PAV."                                 → (3, 'lista')
    "2º AO 7º PAVIMENTO"                             → (6, 'faixa')
    "PAVIMENTO TIPO (6X)"                            → (6, 'tipo')
    "2 - 7 PAV"                                      → (1, 'ambiguo')  faixa ou lista?
    "PLANTA BAIXA TERCEIRO PAVIMENTO"                → (1, '')
    """
    # escala não é andar: "1:50 - 2 E 3 PAV" são 2 andares, não 3
    t = _re.sub(r"\d+\s*:\s*\d+", " ", _minusculo_sem_acento(titulo))
    if not t.strip():
        return 1, ""
    m = _RE_TIPO_VEZES.search(t)
    if m and "tipo" in t:
        n = int(next(g for g in m.groups() if g))
        return (n, "tipo") if 2 <= n <= 60 else (1, "")
    m = _RE_FAIXA_NUM.search(t)
    if m:
        a, b = int(m.group(1)), int(m.group(2))
        return (b - a + 1, "faixa") if 2 <= b - a + 1 <= 60 else (1, "")
    m = _RE_FAIXA_ORD.search(t)
    if m:
        a, b = _ORDINAIS[m.group(1)], _ORDINAIS[m.group(2)]
        return (b - a + 1, "faixa") if b > a else (1, "")
    m = _RE_LISTA_ORD.search(t)
    if m:
        n = len(set(_re.findall(_ORD, m.group(1))))
        return (n, "lista") if n >= 2 else (1, "")
    m = _RE_LISTA_NUM.search(t)
    if m:
        cadeia = m.group(1)
        nums = [int(x) for x in _re.findall(r"\d{1,2}", cadeia)]
        so_hifen = not _re.search(r",|/|\be\b", cadeia)
        if len(set(nums)) == 2 and so_hifen and abs(nums[1] - nums[0]) != 1:
            return 1, "ambiguo"         # "2 - 7": do 2º ao 7º, ou 2º e 7º?
        n = len(set(nums))
        return (n, "lista") if n >= 2 else (1, "")
    # UM andar dito com todas as letras ("TERCEIRO PAVIMENTO", "7 PAV", "TÉRREO")
    # não é "não sei": o nome da folha não pode passar por cima dele.
    if _RE_UM_ANDAR.search(t):
        return 1, "um"
    return 1, ""


# ══════════════════════════════════════════════════════════════════════════
#  ANEXO DE CAD DE OUTRA DISCIPLINA NÃO APAGA O PDF (29/09/2026)
# ══════════════════════════════════════════════════════════════════════════
#: 🩸 Job a5d54b42: projeto com o PDF da ELÉTRICA (…-PE-ELE-…); a
#: cliente anexou o DWG da HIDRÁULICA (…-PE-HID-…). O anexo processa
#: "só o CAD e descarta os PDFs" (o PDF seria a mesma prancha em estimativa) —
#: e a planilha trocou 29 linhas de elétrica por 23 de hidráulica.
#: 🔑 Descartar continua certo no caso comum, medido em 25 projetos com PDF e
#: CAD juntos: um DWG com todas as folhas + um PDF por folha, com nomes que não
#: batem ("…R00.dwg" × "…R00-F01.pdf", "PROJETO 01.dwg" × "Folha 03.pdf"). O
#: que separa o caso daqui é a DISCIPLINA escrita no nome dos dois: o PDF só
#: fica quando ele e TODOS os CADs trazem código de disciplina e nenhum bate.
#: Nos 25, só este projeto muda.
_DISCIPLINAS_NO_NOME = frozenset({
    "ARQ", "EST", "ELE", "ELT", "HID", "HIDR", "SAN", "PCI", "INC", "SPDA",
    "HVAC", "AVAC", "CLI", "CLIM", "AC", "TEL", "CAB", "DAD", "GAS", "SEG",
    "LUM", "MEC", "AUT"})


def disciplinas_no_nome(caminho) -> frozenset:
    """Os códigos de disciplina escritos como PEDAÇO do nome do arquivo."""
    import os as _os
    base = _os.path.splitext(_os.path.basename(str(caminho or "")))[0]
    return frozenset(t for t in _re.split(r"[^A-Za-z0-9]+", base.upper())
                     if t in _DISCIPLINAS_NO_NOME)


def pdfs_de_outra_disciplina(pdfs, cads) -> list:
    """Os PDFs do projeto que NÃO são a mesma prancha de nenhum CAD anexado.

    Só fica o PDF cujo nome traz disciplina, com TODOS os CADs trazendo
    disciplina também e nenhuma em comum. Sem código em algum dos lados, vale a
    regra antiga (o CAD substitui o PDF)."""
    d_cads = [disciplinas_no_nome(c) for c in (cads or [])]
    if not d_cads or not all(d_cads):
        return []
    fica = []
    for p in pdfs or []:
        d = disciplinas_no_nome(p)
        if d and all(not (d & dc) for dc in d_cads):
            fica.append(p)
    return fica


# 🩸 13/12/2026 — reforma de um apartamento: o projeto tinha 4 PDF (marmoraria,
# gesso, piso, pranchas da reforma) e 206 linhas; a pessoa anexou o DWG da
# planta do andar e o anexo, que lê só o CAD, devolveu 47. Os PDF não eram "a
# mesma prancha em estimativa": eram outros desenhos. O nome não trazia código
# de disciplina, e `pdfs_de_outra_disciplina` não tinha como segurar.
# O PDF ANTIGO que o CAD anexado tira sai calado de propósito (é o descarte
# desejado no caso comum), e por isso não dava pra contar no banco quantas
# linhas cada anexo leva embora.
# 🔑 SÓ MEDE (log `anexo:pdf-antigo-fora`): quantas linhas da planilha de agora
# vieram dos PDF que vão ficar de fora, e se o nome de algum deles bate com o
# de um CAD. Não decide nada.
# 🪤 Nome que não bate NÃO prova desenho diferente: nos 25 projetos medidos em
# 29/09 o caso comum é "…R00.dwg" × "…R00-F01.pdf" e "PROJETO 01.dwg" ×
# "Folha 03.pdf". É um dado pro log, não uma régua.
def _mesma_folha_pelo_nome(a, b) -> bool:
    ra, rb = _radical_sem_copia(a), _radical_sem_copia(b)
    if not ra or not rb:
        return False
    curto, longo = sorted((ra, rb), key=len)
    return ra == rb or (len(curto) >= 6 and longo.startswith(curto))


def linhas_dos_pdfs_que_o_anexo_tira(pdfs_fora, cads, linhas) -> dict:
    """{} sem PDF de fora; senão {pdfs, cads, linhas_da_base, dos_pdfs,
    com_selo, casam, por_pdf}.

    `linhas` = as linhas que o projeto tem agora ({ref_sheet, confidence}), ou
    None quando a leitura da base falhou (os três números saem -1).
    dos_pdfs = linhas cuja prancha é um dos PDF de fora; com_selo = as medidas
    entre elas; casam = quantos desses PDF têm o nome de um dos CADs (igual,
    ou um começa pelo outro); por_pdf = {pdf: linhas}, os 6 de mais linhas.
    Função PURA."""
    pdfs = [str(p) for p in (pdfs_fora or []) if str(p or "").strip()]
    if not pdfs:
        return {}
    cads = [str(c) for c in (cads or []) if str(c or "").strip()]
    out = {"pdfs": len(pdfs), "cads": len(cads), "linhas_da_base": -1, "dos_pdfs": -1,
           "com_selo": -1,
           "casam": sum(1 for p in pdfs if any(_mesma_folha_pelo_nome(p, c) for c in cads)),
           "por_pdf": {}}
    if linhas is None:
        return out
    radical = {}
    for p in pdfs:
        radical.setdefault(_radical_sem_copia(p), p)
    por_pdf = {p: 0 for p in pdfs}
    out.update(linhas_da_base=0, dos_pdfs=0, com_selo=0)
    for it in linhas:
        out["linhas_da_base"] += 1
        ref = str(_campo_do_item(it, "ref_sheet", "") or "")
        if not _RE_REF_DE_PDF.search(ref):
            continue                    # linha de CAD com o mesmo nome não é do PDF
        dono = radical.get(_radical_sem_copia(ref))
        if dono is None:
            continue
        por_pdf[dono] += 1
        out["dos_pdfs"] += 1
        selo = _campo_do_item(it, "confidence", "")
        if str(getattr(selo, "value", selo) or "").strip().lower() == "confirmado":
            out["com_selo"] += 1
    out["por_pdf"] = dict(sorted(por_pdf.items(), key=lambda kv: (-kv[1], kv[0]))[:6])
    return out


# ─────────────────────────────────────────────────────────────────────────────
#  O PDF que é a MESMA prancha de um CAD que a leitura já leu
# ─────────────────────────────────────────────────────────────────────────────
_RE_NOME_COM_DICA = _re.compile(r"^(.*?\.(?:pdf|dwg|dxf))(?:\s*\(.*)?$", _re.IGNORECASE)
_RE_EXTENSAO_DE_PRANCHA = _re.compile(r"\.(?:pdf|dwg|dxf)$", _re.IGNORECASE)
#: o que os NOSSOS conversores colam no nome do DXF que eles geram
_SUFIXOS_DO_CONVERSOR_NO_RADICAL = ("_libredwg_min", "_libredwg", ".slim")


def radical_da_prancha(nome) -> str:
    """O nome da prancha sem pasta, sem extensão, sem o sufixo do conversor e
    sem a dica que a leitura cola depois do nome ("X.dxf (Planta baixa)") —
    em minúsculas e sem acento, pra comparar o PDF com o CAD."""
    n = str(nome or "").replace("\\", "/").rsplit("/", 1)[-1].strip()
    m = _RE_NOME_COM_DICA.match(n)
    if m:
        n = m.group(1)
    n = _RE_EXTENSAO_DE_PRANCHA.sub("", n)
    for suf in _SUFIXOS_DO_CONVERSOR_NO_RADICAL:
        if n.lower().endswith(suf):
            n = n[: -len(suf)]
            break
    n = _ud.normalize("NFKD", n.strip().casefold())
    return "".join(c for c in n if not _ud.combining(c))


#: Expressões de TABELA DE QUANTIDADE numa prancha — onde o PDF traz o que a
#: leitura do CAD pode não trazer (texto dentro de bloco). Expressão, não
#: palavra solta: "TABELA" sozinha é nota de revisão ("atualização da tabela de
#: revestimentos"), e "RESUMO" também aparece à toa.
_TABELAS_DE_QUANTIDADE = (
    "QUADRO DE CARGA", "DIAGRAMA UNIFILAR", "LIGACAO UNIFILAR", "DIAGRAMA TRIFILAR",
    "LISTA DE MATERIA", "QUANTITATIVO", "QUADRO DE ESQUADRIA", "TABELA DE ESQUADRIA",
    "RESUMO DO ACO", "RESUMO DE ACO", "TABELA DE ACO", "QUADRO DE ACO", "LISTA DE FERRO",
    "QUADRO DE AREA", "TABELA DE AREA", "POTENCIA INSTALADA",
)


def tabela_de_quantidade_no_texto(texto) -> str:
    """A expressão de tabela de quantidade achada no texto da prancha ('' se não).

    🩸 29/09/2026 (job 6437838e). Os PDFs do quadro de cargas, do unifilar e do
    rack traziam os totais do projetista por quadro (69 luminárias de teto alto,
    14 tomadas de elevacar…), disjuntores e cabos — e a leitura do DWG das
    mesmas folhas não trouxe: o texto estava dentro de bloco.
    """
    t = _ud.normalize("NFKD", str(texto or "")).encode("ascii", "ignore").decode().upper()
    t = _re.sub(r"\s+", " ", t)
    for k in _TABELAS_DE_QUANTIDADE:
        if k in t:
            return k
    return ""


def pdfs_da_prancha_ja_lida_no_cad(pdfs, refs_do_cad, texto_do_pdf=None,
                                   ficam_por_tabela=None) -> list:
    """Os PDFs do envio que são a MESMA prancha de um CAD que rendeu linhas.

    `refs_do_cad` = o `ref_sheet` das linhas que a leitura do CAD produziu.

    🩸 29/09/2026 (job 1b96bd42): 8 DWG + o PDF de cada um, com o MESMO nome
    ("…HT.006.3PAV…-R01.dwg" e "…-R01.pdf"). O envio inicial lia os dois e a
    planilha trazia a prancha 006 duas vezes: 10 linhas do DWG e 30 do PDF. Em
    60 dias, 204 linhas de PDF em 3 projetos repetiam prancha que o CAD já
    tinha lido — nenhuma medida (a leitura do PDF só estima). O /add-file já
    descarta os PDFs; o envio inicial não. Pedro, 29/09: ler só o DWG.
    🔑 Só sai o PDF cujo CAD RENDEU linha. Se o DWG não converteu ou não deu
    nada, o PDF de mesmo nome é o plano B e fica — 8b7a2b71: o DWG falhou 3
    vezes e as 14 linhas vieram do PDF.
    🔑 Nome igual, e só nome igual: "prancha 01.pdf" com um DWG "geral.dwg"
    continua como hoje (lá a consolidação é quem junta).
    🔑 29/09 (Pedro): prancha de TABELA fica mesmo com o CAD lido — o texto do
    quadro pode morar dentro de bloco no DWG (`tabela_de_quantidade_no_texto`).
    `texto_do_pdf(caminho)` dá o texto da folha; quem fica por isso vai pra
    `ficam_por_tabela` como (caminho, expressão). Sem leitor, ou se ele falha,
    vale a regra sem a exceção.
    """
    lidos = {radical_da_prancha(r) for r in (refs_do_cad or ()) if r}
    lidos.discard("")
    sai = []
    for p in (pdfs or ()):
        if radical_da_prancha(p) not in lidos:
            continue
        if texto_do_pdf is not None:
            try:
                k = tabela_de_quantidade_no_texto(texto_do_pdf(p))
            except Exception:
                k = ""
            if k:
                if ficam_por_tabela is not None:
                    ficam_por_tabela.append((p, k))
                continue
        sai.append(p)
    return sai


# ══════════════════════════════════════════════════════════════════════════
#  TIPO DE BLOCO COM MUITAS PEÇAS QUE NÃO VIROU LINHA (18/10/2026)
# ══════════════════════════════════════════════════════════════════════════
#: 🩸 18/10/2026 — avaliação de um elétrico de galpão: nas duas rodadas com a
#: base contada uma vez, a IA não fez linha pra cadeiras (40, 14, 12, 5) nem
#: sofá (12) de uma prancha — os blocos estavam no texto que ela leu. Ninguém
#: no motor olhava se o que o desenho tem com muitas peças chegou à planilha.
#: 📏 Medido antes, em 13 planilhas entregues (14 DXF de cliente): 43 tipos com
#: ≥ 5 peças sem linha que cite o bloco. ~22 eram anotação (fiação, seta,
#: chamada, corte, norte, hachura de planta) — saem pelo nome; 9 eram de um
#: projeto que o cliente marcou ESTRUTURA (fora do escopo — não roda lá); os
#: ~10 que sobram (cobogó 15, soleira 8, bicicleta 6, painel de fachada 27…)
#: são o que a rede quer mostrar.
#: 🔑 SÓ AVISA: não cria linha, não mexe em número. A IA às vezes descreve a
#: peça sem citar o bloco — o aviso diz "confira", não "faltou".
_BLOCO_SEM_LINHA_MIN = 5
#: começo de palavra que denuncia ANOTAÇÃO no nome do bloco (já sem acento)
_PREFIXOS_DE_ANOTACAO = ("seta", "chamad", "anota", "callout", "simb", "smb", "norte",
                         "neutro", "retorno", "hatch", "arvore", "arbol", "pessoa",
                         "vegeta", "corte", "eixo", "nivel", "titulo", "carimbo", "logo",
                         "cota", "revis",
                         # 19/10 (log de produção): etiqueta do Revit
                         "identificador")
#: palavra inteira de anotação (curta demais pra prefixo). 🪤 "terra" NÃO entra:
#: caixa/haste de terra é peça; a marca de fiação Cond-Terra sai por "cond".
_PALAVRAS_DE_ANOTACAO = frozenset({"cond", "fase", "tree"})
#: 🪤 "eleva" não vira prefixo: "elevador" é peça
_PARES_DE_ANOTACAO = ("view reference", "floor plan", "elevacoes de ponto", "elevacao de ponto",
                      "spot elevation", "level head", "grid head", "section head")
#: 🩸 19/10 (log de produção): blocos de nome digitado à toa ("GFHJGF",
#: "SDFHSDFH", "SFGKJLIÇ") — palavra longa quase sem vogal. Sigla curta
#: ("QDLF", "PF") não entra: precisa de palavra de ≥ 6 letras.
_VOGAIS_DO_NOME = frozenset("aeiouy")


def _nome_digitado_a_toa(palavras) -> bool:
    longas = [p for p in palavras if p.isalpha() and len(p) >= 4]
    if not longas or not any(len(p) >= 6 for p in longas):
        return False
    return all(sum(c in _VOGAIS_DO_NOME for c in p) / len(p) < 0.2 for p in longas)
#: export do Revit: "Família - Tipo-<id da peça>-<vista>" — a família é o tipo
_RE_PECA_DO_REVIT_NO_NOME = _re.compile(r"-(?:\d{5,}|V\d{1,3})-")


def _nome_normalizado_do_bloco(s) -> str:
    """Minúsculo, sem acento, tudo que não é letra/número vira um espaço."""
    return " ".join(_re.findall(r"[a-z0-9]+", _minusculo_sem_acento(str(s or ""))))


def familia_do_bloco_para_aviso(nome) -> str:
    """O tipo que o aviso cita: no export do Revit, a família (antes de " - ");
    no resto, o nome como está."""
    n = str(nome or "").strip()
    if _RE_PECA_DO_REVIT_NO_NOME.search(n) and " - " in n:
        return n.split(" - ")[0].strip() or n
    return n


def bloco_e_anotacao_pelo_nome(nome) -> bool:
    """O nome diz que o bloco é anotação do desenho (seta, chamada, corte, norte,
    marca de fiação…) — ou não tem nenhuma palavra de ≥ 4 letras (1F+N+T, 11111)."""
    k = _nome_normalizado_do_bloco(nome)
    if not k:
        return True
    palavras = k.split()
    if not any(len(p) >= 4 and p.isalpha() for p in palavras):
        return True
    if any(p in _PALAVRAS_DE_ANOTACAO for p in palavras):
        return True
    if any(p.startswith(_PREFIXOS_DE_ANOTACAO) for p in palavras):
        return True
    if _nome_digitado_a_toa(palavras):
        return True
    return any(par in k for par in _PARES_DE_ANOTACAO)


def blocos_sem_linha(blocos, textos, minimo: int = _BLOCO_SEM_LINHA_MIN) -> list:
    """Tipos de bloco com ≥ `minimo` peças que nenhum texto da planilha cita.

    `blocos` = {nome: peças} (já somado por família); `textos` = descrição +
    observação de cada linha final. Casa pelo nome normalizado como palavras
    inteiras. Devolve [(nome, peças)] do maior pro menor."""
    corpo = " " + " ".join(_nome_normalizado_do_bloco(t) for t in (textos or ())) + " "
    out = []
    for nome, n in (blocos or {}).items():
        try:
            n = int(n)
        except (TypeError, ValueError):
            continue
        if n < minimo or bloco_e_anotacao_pelo_nome(nome):
            continue
        k = _nome_normalizado_do_bloco(nome)
        if (" " + k + " ") in corpo:
            continue
        out.append((str(nome), n))
    return sorted(out, key=lambda t: (-t[1], t[0]))


def aviso_de_blocos_sem_linha(faltam, teto: int = 8) -> str:
    """A linha do aviso ao cliente ('' sem nada)."""
    if not faltam:
        return ""
    lista = ", ".join("'%s' (%d)" % (str(n)[:50], k) for n, k in faltam[:teto])
    mais = " e mais %d tipo(s)" % (len(faltam) - teto) if len(faltam) > teto else ""
    return ("🔎 Estes tipos de bloco aparecem no desenho com várias peças e nenhuma linha "
            "da planilha cita o bloco: %s%s. Pode ser anotação do desenho ou algo fora do "
            "seu escopo — mas, se for peça da obra, confira: pode ter ficado de fora do "
            "levantamento." % (lista, mais))


# ── PROJETO DE INFRAESTRUTURA OU DE TERRENO (30/12/2026) ──────────────────────
# 🩸 30/12/2026 — job f686a51a: um levantamento topográfico de lote entrou como
# projeto de arquitetura. Saíram 10 linhas, 3 medidas, e nenhuma palavra
# dizendo que o produto foi feito pra edificação.
# 📏 Toda a história (571 projetos de cliente concluídos com itens, de 21/04 a
# 30/12/2026), contando as linhas cuja DESCRIÇÃO fala de pavimentação,
# drenagem pluvial, terraplenagem ou topografia: seis projetos ficam entre 50%
# e 81% das linhas (pavimento de via, drenagem, loteamento, eixo viário,
# levantamento de lote) e, lidos um a um, os seis são de infraestrutura ou de
# terreno. O seguinte com pelo menos 3 linhas assim tem 24%; depois, 15%. O
# corte do aviso fica no meio do vão.
# 🪤 A lista de palavras foi escrita olhando esses mesmos projetos, e a
# contagem foi feita no banco com a mesma lista (não com esta função): o que
# segura a régua é o vão largo, não a lista. Palavra solta não decide nada —
# "guia" é perfil de drywall, "imprimação asfáltica" é impermeabilização,
# "aterro" é contrapiso: 268 projetos têm ao menos uma linha que casa.
# 🚫 Das 18 linhas em m³ desses seis projetos nenhuma saiu medida (13 em
# branco). O motor mede comprimento, área e contagem; não há modelo de terreno
# nem cálculo de corte e aterro.
RX_LINHA_DE_INFRA = _re.compile(
    r"(topogr|planialtim|terraplen|aterro|talude|greide|pavimenta|meio[- ]fio|"
    r"\bguia\b|sarjet|cbuq|asf[aá]lt|sub-?leito|sub-?base|bica corrida|"
    r"imprima[çc]|drenagem pluvial|galeria|bueiro|boca de lobo|po[çc]o de visita|"
    r"loteamento|estaqueamento|curvas? de n[ií]vel|poligonal|movimento de terra|"
    r"fresagem|escava[çc][aã]o mec|corte e aterro|bota[- ]fora)", _re.I)
#: Menos linhas que isto não dizem de que é o projeto.
MIN_LINHAS_DE_INFRA = 3
#: Fração das linhas a partir da qual o projeto é de infraestrutura ou terreno.
FRACAO_DE_INFRA = 0.40
#: A partir daqui o caso é REGISTRADO, pra medir o vão com o que chegar (na
#: história, 7 projetos em 571; só o registro, nunca o aviso).
FRACAO_DE_INFRA_REGISTRADA = 0.20


def projeto_de_infra_ou_terreno(descricoes):
    """O que as linhas da planilha dizem sobre o projeto ser de infraestrutura
    ou de terreno: {"linhas", "de_infra", "fracao", "avisa"}; None quando há
    menos de 3 linhas desse tipo ou elas são menos de 20% da planilha.

    `descricoes` = a descrição de cada linha final. `avisa` só é True de 40%
    pra cima; entre 20% e 40% o caso é só registrado.
    """
    linhas = [str(d) for d in (descricoes or ()) if str(d or "").strip()]
    if not linhas:
        return None
    de_infra = sum(1 for d in linhas if RX_LINHA_DE_INFRA.search(d))
    if de_infra < MIN_LINHAS_DE_INFRA:
        return None
    fracao = de_infra / len(linhas)
    if fracao < FRACAO_DE_INFRA_REGISTRADA:
        return None
    return {"linhas": len(linhas), "de_infra": de_infra, "fracao": fracao,
            "avisa": fracao >= FRACAO_DE_INFRA}


def aviso_de_projeto_de_infra(info) -> str:
    """A frase do aviso de projeto ('' quando o caso não é de aviso)."""
    if not info or not info.get("avisa"):
        return ""
    return ("Este projeto parece ser de infraestrutura ou de terreno: %d das %d linhas "
            "são de pavimentação, drenagem, terraplenagem ou topografia. O AI.arq foi "
            "feito pra arquitetura e interiores. Ele mede comprimento, área e contagem "
            "no desenho, mas não calcula volume de terra (corte e aterro) nem espessura "
            "de camada: confira essas linhas e preencha as que saíram em branco."
            % (info["de_infra"], info["linhas"]))


# ── O ARQUIVO TRAZ BEM MAIS DO QUE O PROJETO (01/01/2027) ─────────────────────
# 🩸 job aa8a6127: o cliente informou 109 m² e enviou um DWG em que as pranchas
# mostram 4 % do comprimento desenhado. A planilha somou o arquivo inteiro:
# ~4.900 m² de parede. O aviso "Parte do desenho está FORA das pranchas" cala
# de 90 % pra cima de propósito (quem plota do modelo tem quase tudo "fora"),
# e nada dizia ao cliente que o arquivo era maior do que o projeto.
# 🔑 Duas provas independentes, as DUAS exigidas: (1) quase tudo fora das
# janelas das pranchas — a fronteira de 90 % do aviso vizinho, do lado de cima
# — e (2) a parede da planilha passa de 10× a área que o cliente informou. Só
# a (1) é o projetista que plota do modelo; só a (2) também acontece com
# escala errada.
# 📏 90 dias (01/01/2027): 136 projetos com área informada, 53 com linha de
# parede em m². Parede ÷ área: mediana 2,1 · p75 4,7 · p90 12,5. De 10× pra
# cima: 6 projetos de 5 clientes. Com as duas provas: 2 projetos, 1 cliente.
# 🛑 AVISA_ARQUIVO_MAIOR_QUE_O_PROJETO nasce em 0: só registra
# (`motor:arquivo-maior-que-o-projeto`), inclusive o caso "só pela parede",
# pra medir em produção o que a regra mais larga pegaria.
ARQUIVO_MAIOR_FRACAO_FORA = 0.90
ARQUIVO_MAIOR_RAZAO_PAREDE = 10.0
ARQUIVO_MAIOR_MIN_M = 50.0        # m DENTRO das janelas: o mesmo piso do aviso vizinho


def _campo_da_linha(linha, nome):
    return linha.get(nome) if isinstance(linha, dict) else getattr(linha, nome, None)


def _numero_finito(v):
    """float(v) se for número finito; senão None."""
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if (x == x and abs(x) != float("inf")) else None


def parede_em_m2_da_planilha(itens) -> float:
    """Soma das linhas de PAREDE em m² que têm número (alvenaria, divisória,
    drywall). Acabamento de parede (pintura, chapisco, revestimento) e
    demolição não entram: quem decide é `e_parede_pelo_nome`."""
    total = 0.0
    for it in itens or []:
        un = str(_campo_da_linha(it, "unit") or "").strip().lower().replace("²", "2")
        if un != "m2":
            continue
        q = _numero_finito(_campo_da_linha(it, "quantity"))
        if q is None or q <= 0:
            continue
        if e_parede_pelo_nome(str(_campo_da_linha(it, "description") or "")):
            total += q
    return total


def arquivo_maior_que_o_projeto(area_informada, parede_m2, arquivos):
    """As duas provas de que o arquivo traz bem mais do que o projeto.

    `arquivos` = o resumo por arquivo (cada um com o `fora_das_pranchas` do
    extrator: {"m", "total_m", ...}). None quando não há o que comparar (sem
    área informada ou sem parede na planilha). Senão um dicionário:
      razao           parede ÷ área informada
      pela_parede     razao ≥ ARQUIVO_MAIOR_RAZAO_PAREDE
      pelas_pranchas  algum arquivo com ≥ ARQUIVO_MAIOR_FRACAO_FORA do
                      comprimento fora das janelas (e ≥ 50 m dentro delas)
      fracao, fora_m, total_m   do arquivo com mais metro fora (ou None)
      avisa           as duas provas juntas
    """
    area, parede = _numero_finito(area_informada), _numero_finito(parede_m2)
    if area is None or parede is None or area <= 0 or parede <= 0:
        return None
    melhor = None
    for a in arquivos or []:
        f = a.get("fora_das_pranchas") if isinstance(a, dict) else None
        if not isinstance(f, dict):
            continue
        fora, total = _numero_finito(f.get("m")), _numero_finito(f.get("total_m"))
        if fora is None or total is None or total <= 0:
            continue
        # 50 m DENTRO bastam: com ≥ 90 % fora, o de fora já passa de 450 m.
        if (total - fora) < ARQUIVO_MAIOR_MIN_M:
            continue
        if fora / total >= ARQUIVO_MAIOR_FRACAO_FORA and (melhor is None or fora > melhor[1]):
            melhor = (fora / total, fora, total)
    razao = parede / area
    pela_parede = razao >= ARQUIVO_MAIOR_RAZAO_PAREDE
    return {
        "area": area, "parede_m2": parede, "razao": razao,
        "pela_parede": pela_parede, "pelas_pranchas": melhor is not None,
        "fracao": melhor[0] if melhor else None,
        "fora_m": melhor[1] if melhor else None,
        "total_m": melhor[2] if melhor else None,
        "avisa": bool(pela_parede and melhor is not None),
    }


def aviso_arquivo_maior_que_o_projeto(v) -> str:
    """O aviso de projeto. '' quando as duas provas não estão juntas.

    🪤 Formata SÓ os números (a frase o cliente lê)."""
    if not (isinstance(v, dict) and v.get("avisa")):
        return ""

    def _n(x):
        return f"{float(x):,.0f}".replace(",", ".")

    mostram = 100.0 * (1.0 - float(v["fracao"]))
    quanto = "menos de 1 %" if mostram < 1 else "só %d %%" % int(round(mostram))
    return (
        "⚠ Este arquivo parece trazer bem mais do que o seu projeto. Você informou %s m² "
        "de área, e as paredes desta planilha somam %s m² (%d vezes a área). As pranchas "
        "do arquivo mostram %s do que está desenhado, e o resto também entrou na conta. "
        "Se o seu projeto é só uma parte do arquivo, as quantidades estão somando o "
        "arquivo inteiro. Pra medir só o projeto, envie um DWG ou DXF que tenha só a "
        "área dele."
        % (_n(v["area"]), _n(v["parede_m2"]), int(round(v["razao"])), quanto))


# ══════════════════════════════════════════════════════════════════════
#  A AVALIAÇÃO COM PARTE DOS ARQUIVOS DO PROJETO (02/01/2027)
# ══════════════════════════════════════════════════════════════════════
#: 🩸 02/01/2027 (job aa8a6127): a avaliação isolada refaz o projeto com TUDO
#: que está na pasta dele. O cliente tinha mandado 1 DWG e, 36 minutos depois,
#: anexado 3 PDF — que o anexo deixa de fora (projeto com CAD). Na avaliação
#: os 3 entraram como se fossem do envio inicial: a IA leu os três (US$ 0,40
#: numa avaliação que eu tinha dito "perto de zero") e a planilha de teste
#: veio com 52 linhas que a do cliente não tem — comparar linha a linha
#: deixou de ser direto.
#: 📏 90 dias, 364 projetos, 1.395 intervalos entre um arquivo e o seguinte
#: da mesma pasta: 1.370 até 1 min, 5 entre 1 e 3 min (o maior, 2,0), 20
#: acima de 3 min (o menor, 3,5) — em 20 projetos. O envio inicial sobe em
#: fila, um atrás do outro; o anexo vem depois de a planilha ficar pronta.
#: 🔑 Só a ROTA DE AVALIAÇÃO usa isto, e só quando o administrador pede
#: (`?arquivos=`). Nada muda no projeto do cliente.
ARQUIVOS_DA_AVALIACAO = ("inicial", "cad", "pdf")
#: salto, em minutos, que separa o envio inicial do que foi anexado depois
SALTO_DO_ANEXO_MIN = 3.0


def _ext_do_arquivo_da_avaliacao(nome) -> str:
    return str(nome or "").lower().rsplit(".", 1)[-1] if "." in str(nome or "") else ""


def _data_do_objeto(texto):
    """Data do Storage ("2027-01-01T22:07:31.123Z") em segundos; None se não der."""
    from datetime import datetime, timezone
    s = str(texto or "").strip()
    if not s:
        return None
    if s.endswith("Z") or s.endswith("z"):
        s = s[:-1] + "+00:00"
    try:
        d = datetime.fromisoformat(s)
    except ValueError:
        return None
    if d.tzinfo is None:
        d = d.replace(tzinfo=timezone.utc)
    return d.timestamp()


def arquivos_da_avaliacao(objetos, modo):
    """(ficam, fora): os nomes que entram na avaliação e os que saem.

    `objetos` = [(nome, data_de_criação_no_storage), …]; a ordem de entrada é
    mantida nas duas listas.
      "cad"      só DWG e DXF
      "pdf"      só PDF
      "inicial"  só o envio inicial: os arquivos em fila a partir do primeiro,
                 até o primeiro salto maior que SALTO_DO_ANEXO_MIN
      ""/None    todos (a avaliação de sempre)
    Levanta ValueError em modo desconhecido e, no "inicial", quando algum
    arquivo não tem data legível: sem a data não dá pra dizer o que é anexo, e
    avaliar "tudo" calado é justamente o que esta opção existe pra evitar."""
    m = str(modo or "").strip().lower()
    itens = [(str(n or ""), d) for n, d in (objetos or ())]
    if not m:
        return [n for n, _ in itens], []
    if m not in ARQUIVOS_DA_AVALIACAO:
        raise ValueError("arquivos=%r não existe (aceitos: %s)"
                         % (str(modo)[:40], ", ".join(ARQUIVOS_DA_AVALIACAO)))
    if m in ("cad", "pdf"):
        quer = ("dwg", "dxf") if m == "cad" else ("pdf",)
        return ([n for n, _ in itens if _ext_do_arquivo_da_avaliacao(n) in quer],
                [n for n, _ in itens if _ext_do_arquivo_da_avaliacao(n) not in quer])
    datas = [_data_do_objeto(d) for _, d in itens]
    if any(t is None for t in datas):
        raise ValueError("arquivos=inicial: %d de %d arquivo(s) sem data de envio legível "
                         "— não dá pra separar o que foi anexado depois"
                         % (sum(1 for t in datas if t is None), len(datas)))
    ordem = sorted(range(len(itens)), key=lambda i: datas[i])
    iniciais = set()
    anterior = None
    for i in ordem:
        if anterior is not None and (datas[i] - anterior) > SALTO_DO_ANEXO_MIN * 60.0:
            break
        iniciais.add(i)
        anterior = datas[i]
    return ([itens[i][0] for i in range(len(itens)) if i in iniciais],
            [itens[i][0] for i in range(len(itens)) if i not in iniciais])
