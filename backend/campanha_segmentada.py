# -*- coding: utf-8 -*-
"""Campanha de e-mail por situação da conta (dezembro/2026).

Quatro e-mails, um por situação, só para quem marcou o aceite de marketing no
cadastro:

  · mkt_sem_projeto      — tem conta e nunca enviou projeto: mostra o exemplo pronto;
  · mkt_cad_medido       — um projeto, em CAD, com linha medida: o que mudou desde então;
  · mkt_so_pdf           — um projeto, só em PDF: no DWG ou DXF o desenho é medido;
  · mkt_cad_sem_medida   — um projeto, em CAD, sem linha medida: vale reenviar.

Este módulo NÃO fala com a rede nem com o banco. Recebe as linhas já lidas e
devolve quem recebe o quê (`classificar`) e o texto de cada e-mail (`montar`).
Quem lê o banco e quem envia mora no `main.py`.

Por que cada regra existe (medido em 08/12/2026):
  · quem nunca enviou projeto já recebeu o lembrete "suba sua primeira prancha"
    e não enviou; por isso o primeiro e-mail não pede envio, mostra o exemplo;
  · quem enviou um projeto viu resultados diferentes (medido, só estimativa em
    PDF, CAD sem medida), e um texto só não serve aos três;
  · sem campanha, em 14 dias, volta perto de 1 em 100. É a linha de base contra
    a qual o retorno desta campanha se compara.
"""
import html as _html
import json as _json
from datetime import datetime, timedelta, timezone

SEGMENTOS = ("mkt_sem_projeto", "mkt_cad_medido", "mkt_so_pdf", "mkt_cad_sem_medida")
REF_DA_CAMPANHA = "dez26"

# Quem acabou de chegar ainda está nos lembretes automáticos: a campanha espera.
DIAS_DE_CONTA_SEM_PROJETO = 14
DIAS_DESDE_O_PROJETO = 10
# No máximo um e-mail nosso por pessoa por semana.
DIAS_SEM_EMAIL = 7

MOTIVO_RECUSOU = "nao_aceitou_marketing"
MOTIVO_DESCADASTROU = "descadastrou"
MOTIVO_DA_CASA = "conta_da_casa"
MOTIVO_JA_RECEBEU = "ja_recebeu_esta_campanha"
MOTIVO_EMAIL_RECENTE = "recebeu_email_na_semana"
MOTIVO_CONTA_RECENTE = "conta_recente"
MOTIVO_PROJETO_RECENTE = "projeto_recente"
MOTIVO_PROJETO_NAO_CONCLUIU = "projeto_nao_concluiu"
MOTIVO_VARIOS_PROJETOS = "dois_ou_mais_projetos"
MOTIVO_SEM_CONTAGEM = "projeto_sem_contagem_de_medidas"
MOTIVO_SEM_ARQUIVO = "projeto_sem_tipo_de_arquivo"
MOTIVO_SEM_DATA = "sem_data"


def _quando(texto):
    """Data do banco (ISO, com fuso) -> datetime com fuso; None se não der pra ler."""
    if not texto:
        return None
    try:
        d = datetime.fromisoformat(str(texto).strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _tipos_de_arquivo(valor):
    """`file_types` do projeto -> (quantos de CAD, quantos de PDF). Aceita dict ou texto JSON."""
    if isinstance(valor, str):
        try:
            valor = _json.loads(valor)
        except ValueError:
            valor = None
    if not isinstance(valor, dict):
        return 0, 0

    def n(chave):
        try:
            return int(valor.get(chave) or 0)
        except (TypeError, ValueError):
            return 0
    return n("dwg") + n("dxf"), n("pdf")


def _email_limpo(valor):
    e = str(valor or "").strip().lower()
    return e if "@" in e[1:-1] and " " not in e else ""


def classificar(perfis, projetos, descadastrados, com_email_recente, ja_receberam,
                agora, eh_da_casa=lambda _e: False):
    """Quem recebe qual e-mail. Devolve (listas, fora).

    `listas`: {segmento: [{"email", "nome", "projeto", "job_id"}]}, em ordem de e-mail.
    `fora`:   {motivo: quantas pessoas} — toda conta que não entra tem um motivo contado.

    O aceite de marketing é a primeira pergunta e só `True` passa: vazio, nulo
    ou qualquer outro valor é "não".
    """
    descadastrados = {_email_limpo(e) for e in descadastrados}
    com_email_recente = {_email_limpo(e) for e in com_email_recente}
    ja_receberam = {_email_limpo(e) for e in ja_receberam}
    por_dono = {}
    for p in projetos or []:
        if p.get("is_eval") or p.get("parent_job_id"):
            continue                       # avaliação nossa e reprocesso não são "um projeto do cliente"
        dono = str(p.get("user_id") or "").strip()
        if dono:
            por_dono.setdefault(dono, []).append(p)
    listas = {s: [] for s in SEGMENTOS}
    fora = {}
    vistos = set()

    def sai(motivo):
        fora[motivo] = fora.get(motivo, 0) + 1

    for perfil in perfis or []:
        email = _email_limpo(perfil.get("email"))
        if not email or email in vistos:
            continue
        vistos.add(email)
        if perfil.get("accept_marketing") is not True:
            sai(MOTIVO_RECUSOU)
            continue
        if email in descadastrados:
            sai(MOTIVO_DESCADASTROU)
            continue
        if eh_da_casa(email) or "+" in email.split("@", 1)[0]:
            sai(MOTIVO_DA_CASA)
            continue
        if email in ja_receberam:
            sai(MOTIVO_JA_RECEBEU)
            continue
        if email in com_email_recente:
            sai(MOTIVO_EMAIL_RECENTE)
            continue
        meus = por_dono.get(str(perfil.get("user_id") or "").strip(), [])
        nome = str(perfil.get("full_name") or "").strip()
        if not meus:
            criado = _quando(perfil.get("created_at"))
            if criado is None:
                sai(MOTIVO_SEM_DATA)
            elif criado > agora - timedelta(days=DIAS_DE_CONTA_SEM_PROJETO):
                sai(MOTIVO_CONTA_RECENTE)
            else:
                listas["mkt_sem_projeto"].append(
                    {"email": email, "nome": nome, "projeto": "", "job_id": ""})
            continue
        if len(meus) > 1:
            sai(MOTIVO_VARIOS_PROJETOS)
            continue
        proj = meus[0]
        if str(proj.get("status") or "") != "done":
            sai(MOTIVO_PROJETO_NAO_CONCLUIU)
            continue
        feito = _quando(proj.get("created_at"))
        if feito is None:
            sai(MOTIVO_SEM_DATA)
            continue
        if feito > agora - timedelta(days=DIAS_DESDE_O_PROJETO):
            sai(MOTIVO_PROJETO_RECENTE)
            continue
        cad, pdf = _tipos_de_arquivo(proj.get("file_types"))
        medidas = proj.get("linhas_medidas")
        if cad == 0 and pdf == 0:
            sai(MOTIVO_SEM_ARQUIVO)
            continue
        if cad == 0:
            seg = "mkt_so_pdf"
        elif medidas is None:
            sai(MOTIVO_SEM_CONTAGEM)       # projeto de antes da contagem existir: não se supõe
            continue
        elif int(medidas) > 0:
            seg = "mkt_cad_medido"
        else:
            seg = "mkt_cad_sem_medida"
        listas[seg].append({"email": email, "nome": nome,
                            "projeto": str(proj.get("project_name") or "").strip(),
                            "job_id": str(proj.get("job_id") or "").strip()})
    for s in SEGMENTOS:
        listas[s].sort(key=lambda d: d["email"])
    return listas, fora


# ─────────────────────────── os textos ───────────────────────────

def _lista(itens):
    linhas = "".join(
        '<tr><td valign="top" style="padding:0 10px 10px 0;font-size:15px;font-weight:700;color:#4F46E5;'
        'font-family:Arial,sans-serif;">%d.</td><td style="padding:0 0 10px;font-size:15px;line-height:1.55;'
        'color:#475569;font-family:Arial,sans-serif;">%s</td></tr>' % (i + 1, t)
        for i, t in enumerate(itens))
    return ('<table role="presentation" cellpadding="0" cellspacing="0" style="margin:14px 0 4px;">'
            + linhas + '</table>')


def _caixa(texto):
    return ('<div style="background:#f1f5f9;border-left:3px solid #4F46E5;border-radius:8px;'
            'padding:12px 14px;margin:14px 0 4px;font-size:14px;line-height:1.55;color:#334155;'
            'font-family:Arial,sans-serif;">' + texto + '</div>')


def _motivo_do_rodape(link_de_saida):
    return ("Você está recebendo este e-mail porque tem uma conta no AI.arq e marcou no cadastro "
            "que aceita receber novidades. Para não receber mais, "
            f'<a href="{_html.escape(link_de_saida, quote=True)}" '
            'style="color:#8b93f6;text-decoration:none;">clique aqui</a>.')


def montar(segmento, saudacao, projeto, link_de_saida, moldura, imagem):
    """(assunto, html) do e-mail de um segmento.

    `saudacao` já vem pronta ("Fulano, bom dia,"); `moldura` é o `_email_wrap` e
    `imagem` o `_email_img` da casa — o mesmo molde de todos os e-mails.
    """
    if segmento not in SEGMENTOS:
        raise KeyError(segmento)
    g = saudacao
    pn = _html.escape(projeto or "seu projeto")
    rodape = _motivo_do_rodape(link_de_saida)
    if segmento == "mkt_sem_projeto":
        corpo = (imagem("mkt-exemplo.png",
                        "Um quantitativo de exemplo aberto: medido, estimado com a conta ou em branco",
                        margem="2px 0 14px")
                 + f"{g}<br><br>Você criou sua conta no AI.arq e ainda não enviou um projeto. "
                   "Antes de mandar um arquivo seu, dá pra ver o que volta."
                   "<br><br>Deixamos um quantitativo de exemplo aberto, de um DXF bem organizado. "
                   "São 28 itens, e cada um diz de onde o número saiu:"
                 + _lista(["<b>Medido</b>: lido na geometria do desenho.",
                           "<b>Estimado, com a conta à mostra</b>: você vê como o número foi montado e confere.",
                           "<b>Em branco</b>: o que o desenho não informa fica pra você preencher. "
                           "O sistema não inventa."])
                 + "No mesmo exemplo estão a planilha, o rascunho do memorial e o cronograma físico."
                   "<br><br>Não precisa enviar nada pra olhar. E se alguma coisa travou no caminho "
                   "(o arquivo, o formato, uma dúvida), responda este e-mail e me conte.")
        return ("Veja um quantitativo pronto antes de enviar o seu",
                moldura("Veja o resultado antes de enviar", corpo,
                        "Ver o quantitativo de exemplo", "https://ai.arq.br/exemplo.html",
                        preheader="28 itens abertos: o que foi medido, o que é estimativa e o que ficou em branco.",
                        reason=rodape))
    if segmento == "mkt_cad_medido":
        corpo = (imagem("mkt-mudou.png",
                        "Unidade do desenho, avisos no topo, revisão no celular e esquadria repetida",
                        margem="2px 0 14px")
                 + f"{g}<br><br>Você levantou o quantitativo do <b>{pn}</b> no AI.arq. "
                   "Desde então o sistema mudou em quatro pontos que aparecem logo no próximo envio:"
                 + _lista(["<b>Pergunta a unidade do desenho.</b> Quando não consegue provar a escala sozinho, "
                           "o sistema pergunta se o desenho está em mm, cm ou m, em vez de supor.",
                           "<b>Avisos no topo do resultado.</b> O que pede a sua atenção aparece antes da planilha.",
                           "<b>Revisão pelo celular.</b> Dá pra conferir e corrigir os itens sem abrir o computador.",
                           "<b>Esquadria repetida entre pranchas vira aviso.</b> "
                           "A mesma porta em duas pranchas é sinalizada pra não entrar duas vezes."])
                 + "Se tiver outro projeto na mesa, mande o DWG ou o DXF. "
                   "E se o primeiro resultado deixou alguma coisa a desejar, responda este e-mail "
                   "e me conte o que faltou.")
        return ("O que mudou no AI.arq desde o seu projeto",
                moldura("O que mudou desde o seu projeto", corpo,
                        "Enviar um projeto", "https://ai.arq.br/dashboard.html",
                        preheader="Pergunta de unidade, avisos no topo, revisão pelo celular "
                                  "e aviso de esquadria repetida.",
                        reason=rodape))
    if segmento == "mkt_so_pdf":
        corpo = (imagem("mkt-pdf-dwg.png", "PDF sai como estimativa; no DWG ou DXF o desenho é medido",
                        margem="2px 0 14px")
                 + f"{g}<br><br>O quantitativo do <b>{pn}</b> foi levantado a partir de PDF. "
                   "No PDF o AI.arq lê a imagem da prancha, e o que ele levanta dali sai como <b>estimativa</b>."
                   "<br><br>No <b>DWG ou DXF</b> o sistema trabalha com a geometria do desenho: "
                   "o que ele consegue medir sai marcado como medido, e o resto continua como estimativa."
                   "<br><br>Se o arquivo de CAD está com quem projetou, o pedido pode ser este:"
                 + _caixa("“Pode me enviar o projeto em DWG, com o desenho no Modelo, em escala 1:1?”")
                 + "<br>Com o arquivo em mãos, é só enviar. Dá pra anexar ao mesmo projeto ou abrir um novo.")
        return ("Seu projeto veio em PDF. No DWG, o AI.arq mede",
                moldura("No PDF é estimativa. No DWG, é medida", corpo,
                        "Enviar o DWG ou DXF", "https://ai.arq.br/dashboard.html",
                        preheader="No PDF os números saem como estimativa. No DWG ou DXF o sistema mede o desenho.",
                        reason=rodape))
    corpo = (imagem("mkt-unidade.png", "Meça uma porta: 800, 80 ou 0,80 diz a unidade do desenho",
                    margem="2px 0 14px")
             + f"{g}<br><br>O quantitativo do <b>{pn}</b> saiu só com estimativas: "
               "o AI.arq leu o arquivo, mas não mediu a geometria do desenho. "
               "Sei que não era o resultado que você esperava."
               "<br><br>Desde então o sistema mudou em um ponto que pesa nesse tipo de caso: "
               "quando não consegue provar a escala sozinho, ele <b>pergunta a unidade do desenho</b> "
               "(mm, cm ou m), em vez de supor."
               "<br><br>Antes de reenviar, duas conferências rápidas no CAD:"
             + _lista(["<b>Desenho no Modelo, em escala 1:1.</b>",
                       "<b>Meça uma porta.</b> Uma porta de 80 cm deve medir 800, 80 ou 0,80. "
                       "É o número que diz em que unidade o desenho está."])
             + "Se voltar sem medida de novo, responda este e-mail. Eu olho o arquivo.")
    return ("Seu desenho voltou sem medida. Vale reenviar",
            moldura("Seu desenho voltou sem linha medida", corpo,
                    "Reenviar o projeto", "https://ai.arq.br/dashboard.html",
                    preheader="Agora o sistema pergunta a unidade do desenho quando não consegue provar a escala.",
                    reason=rodape))
