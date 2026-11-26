"""Funções comuns: acesso às APIs públicas do Polymarket (só leitura) e regras de taxas.

Nada aqui coloca ordens nem precisa de carteira ou chaves.
"""
import json
import time
import urllib.parse
import urllib.request

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
DATA = "https://data-api.polymarket.com"
UA = {"User-Agent": "Mozilla/5.0 (simulador-polymarket; leitura)"}

DURACAO = {"5m": 300, "15m": 900}


def get(url, params=None, tentativas=4):
    if params:
        url += "?" + urllib.parse.urlencode(params, doseq=True)
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.loads(r.read())
        except Exception:
            if i == tentativas - 1:
                raise
            time.sleep(1.5 * (i + 1))


def taxa_taker(preco, rate):
    """Taxa em USDC por ação comprada como taker: rate × p × (1 − p). Makers não pagam."""
    return rate * preco * (1 - preco)


def slug(ativo, janela, inicio):
    return f"{ativo}-updown-{janela}-{inicio}"


def mercados_por_slug(slugs, fechados):
    """Devolve os mercados (dict) para uma lista de slugs, em lotes."""
    out = []
    for i in range(0, len(slugs), 20):
        params = [("slug", s) for s in slugs[i:i + 20]]
        params.append(("closed", "true" if fechados else "false"))
        params.append(("limit", "100"))
        out.extend(get(f"{GAMMA}/markets", params))
    return out


def info_mercado(m):
    tokens = json.loads(m["clobTokenIds"])
    nomes = json.loads(m["outcomes"])
    precos = json.loads(m.get("outcomePrices") or "[]")
    fee = (m.get("feeSchedule") or {}).get("rate", 0) if m.get("feesEnabled") else 0
    vencedor = None
    if m.get("closed") and precos:
        p = [float(x) for x in precos]
        if max(p) >= 0.99:
            vencedor = nomes[p.index(max(p))]
    return {
        "slug": m["slug"],
        "condition": m["conditionId"],
        "tokens": dict(zip(nomes, tokens)),
        "fee_rate": fee,
        "vencedor": vencedor,
        "fim": m.get("endDate"),
        "inicio": m.get("eventStartTime"),
        "tick": float(m.get("orderPriceMinTickSize") or 0.01),
        "min_acoes": float(m.get("orderMinSize") or 5),
    }


def trades(condition):
    """Todas as execuções (lado taker) de um mercado, por ordem cronológica."""
    linhas, cursor = [], None
    while True:
        params = {"condition": condition, "limit": 1000}
        if cursor:
            params = {"condition": condition, "cursor": cursor}
        d = get(f"{DATA}/v2/trades", params)
        linhas.extend(d["data"])
        cursor = d["pagination"].get("next_cursor")
        if not cursor:
            break
    linhas.sort(key=lambda t: t["timestamp"])
    return linhas


def livro(token_id):
    return get(f"{CLOB}/book", {"token_id": token_id})
