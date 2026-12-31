# -*- coding: utf-8 -*-
"""SOMBRA da área da hachura com mais de um contorno (31/12/2026). Só mede.

POR QUE EXISTE
--------------
`dwg_extractor._hatch_area` soma os contornos da hachura COM SINAL (o shoelace
da sequência de todos eles). Daí, medido com hachuras sintéticas em 31/12:

  - o FURO desenhado no mesmo sentido do contorno entra SOMANDO: um piso de
    100 m² com um furo de 4 m² sai 104 m², e o certo é 96;
  - duas ILHAS em sentidos opostos se descontam: 100 + 60 sai 40 (quando dá
    zero exato a função cai no plano B e soma as duas — por isso 100 + 100
    em sentidos opostos sai certo, e o defeito passa despercebido).

O certo é a regra PAR-ÍMPAR dos contornos (ilha soma, furo desconta, em
qualquer sentido) — `dxf_infra.area_e_caixa_da_hachura`, que a leitura das
seções transversais já usa.

POR QUE SÓ REGISTRO
-------------------
Trocar a medição muda TODA área de hachura de TODO projeto, e ninguém sabe em
quantos arquivos reais a diferença aparece. Este registro responde isso: a
cada arquivo, quantas hachuras têm mais de um contorno, em quantas as duas
medições diferem, pra que lado e em quantos m², e quantas hoje somem da
medição (`zeradas`: área zero hoje, positiva na par-ímpar). Nada aqui muda `HatchArea`,
prompt ou planilha — o registro vira o log `motor:hachura-par-impar`.

CUSTO
-----
Hachura de um contorno só não é olhada (as duas medições são a mesma conta).
Teto de hachuras, de contornos por hachura e de tempo; o que ficou de fora é
contado (`cortadas`, `grandes`).
"""
from __future__ import annotations

import time

#: no máximo tantas hachuras compostas por arquivo
MAX_HACHURAS = 4000
#: hachura com mais contornos que isto não é medida (a união fica cara)
MAX_CONTORNOS = 200
#: e no máximo tantos segundos por arquivo
MAX_SEGUNDOS = 4.0
#: as duas medições "diferem" a partir desta fração da maior delas
TOL_REL = 0.01
MAX_LAYERS = 5


class SombraDaHachura:
    """Acumula, hachura a hachura, a comparação das duas medições."""

    def __init__(self, fator_de_area=1.0, medir=None, relogio=time.monotonic):
        self.f = float(fator_de_area or 0) or 1.0
        if medir is None:
            from dxf_infra import area_e_caixa_da_hachura as medir
        self._medir = medir
        self._relogio = relogio
        self._t0 = None
        self.simples = self.compostas = self.diferem = 0
        self.a_mais = self.a_menos = 0
        self.falhas = self.cortadas = self.grandes = self.zeradas = 0
        self.m2_hoje = self.m2_par_impar = 0.0
        self._layers: dict = {}

    def olha(self, hachura, area_de_hoje) -> None:
        """Compara a área que o extrator mediu (`area_de_hoje`, na unidade do
        desenho²) com a par-ímpar. Nunca levanta."""
        try:
            n = len(hachura.paths)
        except Exception:
            return
        if n < 2:
            self.simples += 1
            return
        if n > MAX_CONTORNOS:
            self.grandes += 1
            return
        if self._t0 is None:
            self._t0 = self._relogio()
        if self.compostas >= MAX_HACHURAS or self._relogio() - self._t0 > MAX_SEGUNDOS:
            self.cortadas += 1
            return
        self.compostas += 1
        try:
            hoje = float(area_de_hoje or 0)
            certa = float(self._medir(hachura)[0] or 0)
        except Exception:
            self.falhas += 1
            return
        if hoje <= 0 and certa > 0:
            self.zeradas += 1                  # hoje a hachura some da medição
            return
        if hoje <= 0 or certa <= 0:
            self.falhas += 1
            return
        if abs(hoje - certa) <= TOL_REL * max(hoje, certa):
            return
        self.diferem += 1
        if hoje > certa:
            self.a_mais += 1
        else:
            self.a_menos += 1
        self.m2_hoje += hoje * self.f
        self.m2_par_impar += certa * self.f
        try:
            lay = str(hachura.dxf.layer)
        except Exception:
            lay = "?"
        reg = self._layers.setdefault(lay, [0, 0.0, 0.0])
        reg[0] += 1
        reg[1] += hoje * self.f
        reg[2] += certa * self.f

    def registro(self) -> dict:
        """{} quando o arquivo não tem hachura de mais de um contorno."""
        if not (self.compostas or self.cortadas or self.grandes):
            return {}
        layers = sorted(self._layers.items(), key=lambda kv: -abs(kv[1][1] - kv[1][2]))
        return {
            "simples": self.simples, "compostas": self.compostas, "diferem": self.diferem,
            "a_mais": self.a_mais, "a_menos": self.a_menos,
            "m2_hoje": round(self.m2_hoje, 2), "m2_par_impar": round(self.m2_par_impar, 2),
            "zeradas": self.zeradas,
            "falhas": self.falhas, "cortadas": self.cortadas, "grandes": self.grandes,
            "layers": [[lay, v[0], round(v[1], 2), round(v[2], 2)]
                       for lay, v in layers[:MAX_LAYERS]],
        }


def resumo_do_registro(reg) -> str:
    """O corpo do log `motor:hachura-par-impar`, ou '' sem registro."""
    r = dict(reg or {})
    if not r:
        return ""
    ex = "; ".join("%s: n=%s hoje=%s par_impar=%s" % (str(v[0])[:28], v[1], v[2], v[3])
                   for v in (r.get("layers") or []) if len(v) >= 4)
    return ("simples=%s compostas=%s diferem=%s a_mais=%s a_menos=%s m2_hoje=%s "
            "m2_par_impar=%s zeradas=%s falhas=%s cortadas=%s grandes=%s ex=[%s]" % (
                r.get("simples"), r.get("compostas"), r.get("diferem"), r.get("a_mais"),
                r.get("a_menos"), r.get("m2_hoje"), r.get("m2_par_impar"), r.get("zeradas"),
                r.get("falhas"), r.get("cortadas"), r.get("grandes"), ex))[:600]
