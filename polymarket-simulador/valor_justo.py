"""Teste «valor justo»: o preço do Polymarket anda atrasado em relação ao BTC real?

Para cada mercado «Up or Down» fechado:
  * preço de referência S0 = preço do BTC na Binance no segundo de abertura;
  * em cada compra real (taker) no Polymarket, calcula a probabilidade justa do lado comprado
        P(Sobe) = Φ( ln(S/S0) / (σ·√τ) )
    com S = preço Binance `--atraso` segundos ANTES (o que já saberias), σ = volatilidade
    realizada dos últimos 15 min e τ = segundos que faltam;
  * se P_justa − preço − taxa > limiar, compra `--acoes` ações a esse preço (como taker,
    pagando taxa). No máximo uma entrada por mercado a cada 30 s.

O preço de entrada é o de uma compra que alguém fez de facto nesse segundo, por isso havia
liquidez; mas na realidade outros bots competem pelo mesmo preço.

Uso:  python valor_justo.py --ativo btc --janela 15m --dias 3
"""
import argparse
import math
import statistics
import time
from concurrent.futures import ThreadPoolExecutor

import pm
from historico import carregar

BINANCE = "https://data-api.binance.vision/api/v3/klines"


def precos_binance(simbolo, ini, fim):
    """Fecho de cada segundo {epoch_s: preço} entre ini e fim."""
    blocos = list(range(ini, fim, 1000))

    def um(s):
        d = pm.get(BINANCE, {"symbol": simbolo, "interval": "1s", "startTime": s * 1000,
                             "endTime": min(s + 999, fim) * 1000, "limit": 1000})
        return {k[0] // 1000: float(k[4]) for k in d}

    out = {}
    with ThreadPoolExecutor(6) as ex:
        for parte in ex.map(um, blocos):
            out.update(parte)
    return out


def preco_em(px, t):
    for d in range(0, 10):
        if t - d in px:
            return px[t - d]
    return None


def phi(x):
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def vol_por_seg(px, t, janela=900):
    rets, ant = [], None
    for s in range(t - janela, t + 1, 5):
        p = preco_em(px, s)
        if p and ant:
            rets.append(math.log(p / ant))
        ant = p or ant
    if len(rets) < 20:
        return None
    return statistics.pstdev(rets) / math.sqrt(5)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ativo", default="btc", choices=["btc", "eth", "sol", "xrp"])
    ap.add_argument("--janela", default="15m", choices=["5m", "15m"])
    ap.add_argument("--dias", type=float, default=3)
    ap.add_argument("--acoes", type=float, default=10)
    ap.add_argument("--atraso", type=int, default=2, help="segundos de atraso da tua informação")
    a = ap.parse_args()

    dur = pm.DURACAO[a.janela]
    dados = carregar(a.ativo, a.janela, a.dias)
    inis = [int(m["slug"].rsplit("-", 1)[1]) for m, _ in dados]
    print("A descarregar preços de 1 s da Binance…")
    px = precos_binance(a.ativo.upper() + "USDT", min(inis) - 960, max(inis) + dur + 5)

    limiares = [0.0, 0.02, 0.04, 0.06, 0.10]
    res = {l: [] for l in limiares}       # (pnl, preço, minutos que faltavam)
    calib = []                            # (p_justa, p_mercado, ganhou)
    for (m, trs), ini in zip(dados, inis):
        s0 = preco_em(px, ini)
        if not s0:
            continue
        ultima = {l: -999 for l in limiares}
        for t in trs:
            if t["side"] != "BUY":
                continue
            ts, p = t["timestamp"], float(t["price"])
            tau = ini + dur - ts
            s = preco_em(px, ts - a.atraso)
            sig = vol_por_seg(px, ts - a.atraso)
            if not s or not sig or tau <= 0:
                continue
            p_up = phi(math.log(s / s0) / (sig * math.sqrt(tau)))
            justo = p_up if t["outcome"] == "Up" else 1 - p_up
            ganhou = m["vencedor"] == t["outcome"]
            calib.append((justo, p, ganhou))
            vant = justo - p - pm.taxa_taker(p, m["fee_rate"])
            for l in limiares:
                if vant > l and ts - ultima[l] >= 30:
                    ultima[l] = ts
                    q = min(a.acoes, float(t["size"]))
                    pnl = q * ((1 if ganhou else 0) - p - pm.taxa_taker(p, m["fee_rate"]))
                    res[l].append((pnl, p, tau / 60, q))

    print(f"\n=== {a.ativo.upper()} {a.janela} · {len(dados)} mercados · atraso {a.atraso}s ===")
    if calib:
        brier_m = statistics.mean((p - g) ** 2 for _, p, g in calib)
        brier_j = statistics.mean((j - g) ** 2 for j, _, g in calib)
        print(f"Erro (Brier, menor = melhor) — preço do Polymarket: {brier_m:.4f} · modelo Binance: {brier_j:.4f}")
    print(f"\n{'vantagem mínima':>16} | {'entradas':>8} | {'acerto':>7} | {'preço médio':>11} | "
          f"{'lucro total':>11} | {'por entrada':>11} | {'capital usado':>13}")
    for l in limiares:
        r = res[l]
        if not r:
            print(f"{l:>16.2f} | {0:>8}")
            continue
        tot = sum(x[0] for x in r)
        ac = sum(1 for x in r if x[0] > 0) / len(r)
        cap = sum(x[1] * x[3] for x in r)
        print(f"{l:>16.2f} | {len(r):>8} | {100 * ac:>6.1f}% | {statistics.mean(x[1] for x in r):>11.3f} | "
              f"{tot:>10.2f}$ | {tot / len(r):>10.3f}$ | {cap:>12.0f}$")


if __name__ == "__main__":
    main()
