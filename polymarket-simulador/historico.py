"""Backtest histórico da estratégia «comprar Sobe e Desce por menos de 1 $».

Usa as execuções reais (trades) de mercados já fechados e simula:

  A) MAKER em pares: põe uma ordem de compra (bid) a preço b no Sobe E no Desce logo
     na abertura. Se as duas executarem, o par paga 1 $ de certeza → lucro 1 − 2b.
     Se só uma executar, ficas com uma aposta direcional (ganhas 1 − b ou perdes b).
     Variante «perseguir»: quando a 1.ª perna executa, sobe a ordem da 2.ª perna
     até 1 − b − margem, para fechar o par com uma margem menor mas mais depressa.

  (A arbitragem como TAKER — comprar os dois lados ao preço de venda no livro — mede-se
   com ao_vivo.py, porque o histórico de execuções não mostra o livro de ofertas.)

Pressupostos (são favoráveis a ti — a realidade será pior):
  * ordem executa se houve um negócio do outro lado a um preço PIOR que o teu bid
    (modo conservador) ou igual (modo --otimista); não se modela a fila de prioridade;
  * executa a quantidade toda; sem latência; maker não paga taxa (regra atual);
  * os rebates de maker são ignorados.

Uso:  python historico.py --ativo btc --janela 15m --dias 3
"""
import argparse
import csv
import json
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pm


def preco_sobe(t):
    """Converte qualquer execução para o preço equivalente do «Sobe» (Up)."""
    p = float(t["price"])
    return p if t["outcome"] == "Up" else 1 - p


def simular_maker(trs, b, vencedor, otimista, margem_perseguir=None):
    """Devolve (pnl por ação-par, estado). estado ∈ par | so_sobe | so_desce | nada."""
    cmp = (lambda x, lim: x <= lim + 1e-9) if otimista else (lambda x, lim: x < lim - 1e-9)
    bid_up, bid_dn = b, b
    preco_up = preco_dn = None
    for t in trs:
        u = preco_sobe(t)
        if preco_up is None and cmp(u, bid_up):
            preco_up = bid_up
            if margem_perseguir is not None and preco_dn is None:
                bid_dn = max(bid_dn, round(1 - preco_up - margem_perseguir, 2))
        if preco_dn is None and cmp(1 - u, bid_dn):
            preco_dn = bid_dn
            if margem_perseguir is not None and preco_up is None:
                bid_up = max(bid_up, round(1 - preco_dn - margem_perseguir, 2))
        if preco_up is not None and preco_dn is not None:
            return 1 - preco_up - preco_dn, "par"
    if preco_up is not None:
        return (1 if vencedor == "Up" else 0) - preco_up, "so_sobe"
    if preco_dn is not None:
        return (1 if vencedor == "Down" else 0) - preco_dn, "so_desce"
    return 0.0, "nada"


def carregar(ativo, janela, dias):
    dur = pm.DURACAO[janela]
    agora = int(time.time())
    ultimo = (agora // dur) * dur - dur  # último mercado já terminado
    inicios = list(range(ultimo - int(dias * 86400) + dur, ultimo + 1, dur))
    slugs = [pm.slug(ativo, janela, s) for s in inicios]
    print(f"A procurar {len(slugs)} mercados {ativo.upper()} {janela}…")
    mercados = [pm.info_mercado(m) for m in pm.mercados_por_slug(slugs, fechados=True)]
    mercados = [m for m in mercados if m["vencedor"]]
    print(f"{len(mercados)} mercados resolvidos. A descarregar execuções…")

    def um(m):
        ini = int(m["slug"].rsplit("-", 1)[1])
        trs = [t for t in pm.trades(m["condition"]) if ini <= t["timestamp"] < ini + dur]
        return m, trs

    with ThreadPoolExecutor(6) as ex:
        return list(ex.map(um, mercados))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ativo", default="btc", choices=["btc", "eth", "sol", "xrp"])
    ap.add_argument("--janela", default="15m", choices=["5m", "15m"])
    ap.add_argument("--dias", type=float, default=2)
    ap.add_argument("--acoes", type=float, default=10, help="ações por perna (min. 5)")
    ap.add_argument("--otimista", action="store_true", help="executa também quando o preço toca o bid")
    ap.add_argument("--saida", default="resultados")
    a = ap.parse_args()

    dados = carregar(a.ativo, a.janela, a.dias)
    os.makedirs(a.saida, exist_ok=True)
    fee = dados[0][0]["fee_rate"] if dados else 0
    bids = [0.40, 0.42, 0.44, 0.45, 0.46, 0.47, 0.48, 0.49]
    estrategias = [(f"maker {b:.2f}", b, None) for b in bids]
    estrategias += [(f"maker {b:.2f} + perseguir 2¢", b, 0.02) for b in (0.40, 0.44, 0.46)]

    resumo = []
    base = f"{a.ativo}_{a.janela}_{a.dias:g}d" + ("_otimista" if a.otimista else "")
    with open(os.path.join(a.saida, f"{base}_mercados.csv"), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["estrategia", "mercado", "vencedor", "estado", "pnl_usd"])
        for nome, b, marg in estrategias:
            pnls, estados = [], {"par": 0, "so_sobe": 0, "so_desce": 0, "nada": 0}
            for m, trs in dados:
                pnl, est = simular_maker(trs, b, m["vencedor"], a.otimista, marg)
                pnl *= a.acoes
                pnls.append(pnl)
                estados[est] += 1
                w.writerow([nome, m["slug"], m["vencedor"], est, f"{pnl:.4f}"])
            n = len(pnls)
            capital = 2 * b * a.acoes
            resumo.append({
                "estrategia": nome,
                "mercados": n,
                "pares_completos_%": round(100 * estados["par"] / n, 1),
                "so_uma_perna_%": round(100 * (estados["so_sobe"] + estados["so_desce"]) / n, 1),
                "nenhuma_%": round(100 * estados["nada"] / n, 1),
                "pnl_total_usd": round(sum(pnls), 2),
                "pnl_medio_por_mercado_usd": round(sum(pnls) / n, 4),
                "pior_mercado_usd": round(min(pnls), 2),
                "desvio_padrao_usd": round(statistics.pstdev(pnls), 3),
                "capital_por_mercado_usd": round(capital, 2),
            })

    print(f"\n=== {a.ativo.upper()} {a.janela} · {len(dados)} mercados · {a.acoes:g} ações/perna · "
          f"taxa taker {fee} · modo {'otimista' if a.otimista else 'conservador'} ===\n")
    cab = ["estrategia", "pares_completos_%", "so_uma_perna_%", "nenhuma_%",
           "pnl_total_usd", "pnl_medio_por_mercado_usd", "pior_mercado_usd"]
    print(" | ".join(f"{c:>14}" if i else f"{c:<28}" for i, c in enumerate(cab)))
    for r in resumo:
        print(" | ".join(f"{str(r[c]):>14}" if i else f"{r[c]:<28}" for i, c in enumerate(cab)))
    with open(os.path.join(a.saida, f"{base}_resumo.json"), "w") as f:
        json.dump({
            "gerado": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "ativo": a.ativo, "janela": a.janela, "dias": a.dias, "acoes_por_perna": a.acoes,
            "modo": "otimista" if a.otimista else "conservador", "taxa_taker": fee,
            "mercados": len(dados),
            "primeiro": dados[0][0]["slug"] if dados else None,
            "ultimo": dados[-1][0]["slug"] if dados else None,
            "maker": resumo,
        }, f, indent=2, ensure_ascii=False)
    print(f"\nFicheiros em {a.saida}/{base}_*.{{csv,json}}")


if __name__ == "__main__":
    main()
