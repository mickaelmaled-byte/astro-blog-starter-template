"""Monitor ao vivo (só leitura): há momentos em que comprar Sobe + Desce custa menos de 1 $?

A cada poucos segundos lê o livro de ofertas dos mercados «Up or Down» abertos e calcula,
para quem compra como TAKER (executa já, ao preço de venda que está no livro):

    custo do par = melhor ask do Sobe + melhor ask do Desce + taxa de taker de cada lado

Se o custo < 1 $, havia lucro garantido (antes de latência e de outros bots chegarem primeiro).
Também mede quantas ações estavam disponíveis a esse preço.

Uso:  python ao_vivo.py --minutos 30
      python ao_vivo.py --ativos btc eth --janelas 5m 15m --intervalo 2
"""
import argparse
import csv
import os
import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import pm


def melhor_ask(livro):
    asks = sorted(((float(a["price"]), float(a["size"])) for a in livro.get("asks", [])))
    return asks[0] if asks else (None, 0.0)


def mercados_abertos(ativos, janelas):
    agora = int(time.time())
    slugs = [pm.slug(a, j, agora // pm.DURACAO[j] * pm.DURACAO[j]) for a in ativos for j in janelas]
    return [pm.info_mercado(m) for m in pm.mercados_por_slug(slugs, fechados=False)]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ativos", nargs="+", default=["btc", "eth", "sol", "xrp"])
    ap.add_argument("--janelas", nargs="+", default=["5m", "15m"])
    ap.add_argument("--minutos", type=float, default=20)
    ap.add_argument("--intervalo", type=float, default=2.0, help="segundos entre leituras")
    ap.add_argument("--saida", default="resultados")
    a = ap.parse_args()

    os.makedirs(a.saida, exist_ok=True)
    carimbo = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M")
    caminho = os.path.join(a.saida, f"ao_vivo_{carimbo}.csv")
    fim = time.time() + a.minutos * 60
    mercados, atualizado = [], 0
    leituras = []  # (slug, custo_taker)
    oport = []

    with open(caminho, "w", newline="") as f, ThreadPoolExecutor(8) as ex:
        w = csv.writer(f)
        w.writerow(["hora_utc", "mercado", "ask_sobe", "ask_desce", "taxas", "custo_par",
                    "acoes_disponiveis", "segundos_para_fecho"])
        print(f"A monitorizar {a.ativos} {a.janelas} durante {a.minutos:g} min (Ctrl+C para parar)…")
        try:
            while time.time() < fim:
                if time.time() - atualizado > 20:  # apanha os mercados novos que vão abrindo
                    mercados = mercados_abertos(a.ativos, a.janelas)
                    atualizado = time.time()
                tokens = [(m, lado) for m in mercados for lado in ("Up", "Down")]
                livros = list(ex.map(lambda x: pm.livro(x[0]["tokens"][x[1]]), tokens))
                hora = datetime.now(timezone.utc)
                for i in range(0, len(tokens), 2):
                    m = tokens[i][0]
                    (pu, qu), (pd, qd) = melhor_ask(livros[i]), melhor_ask(livros[i + 1])
                    if pu is None or pd is None:
                        continue
                    taxas = pm.taxa_taker(pu, m["fee_rate"]) + pm.taxa_taker(pd, m["fee_rate"])
                    custo = pu + pd + taxas
                    fecho = datetime.fromisoformat(m["fim"].replace("Z", "+00:00"))
                    resta = int((fecho - hora).total_seconds())
                    w.writerow([hora.strftime("%H:%M:%S"), m["slug"], pu, pd, round(taxas, 4),
                                round(custo, 4), min(qu, qd), resta])
                    leituras.append((m["slug"], custo))
                    if custo < 1:
                        oport.append((m["slug"], custo, min(qu, qd)))
                        print(f"  ★ {hora:%H:%M:%S} {m['slug']}: par a {custo:.4f} $ "
                              f"({min(qu, qd):.0f} ações) → lucro {(1 - custo) * min(qu, qd):.2f} $")
                f.flush()
                time.sleep(a.intervalo)
        except KeyboardInterrupt:
            pass

    if not leituras:
        print("Sem leituras.")
        return
    custos = [c for _, c in leituras]
    print(f"\n=== {len(leituras)} leituras de {len({s for s, _ in leituras})} mercados ===")
    print(f"Custo do par como taker — mínimo {min(custos):.4f} · mediana {statistics.median(custos):.4f} "
          f"· máximo {max(custos):.4f}")
    print(f"Leituras com custo < 1 $: {len(oport)} ({100 * len(oport) / len(leituras):.2f}%)")
    if oport:
        lucro = sum((1 - c) * q for _, c, q in oport)
        print(f"Lucro teórico se apanhasses TODAS (sem contar que se repetem entre leituras): {lucro:.2f} $")
    print(f"Detalhe em {caminho}")


if __name__ == "__main__":
    main()
