# Simulador Polymarket «Sobe ou Desce»

Testa, **sem dinheiro e sem carteira**, a estratégia do post da pspspsps5: comprar o
«Sobe» e o «Desce» do mesmo mercado cripto de 5 ou 15 minutos e ganhar se o par custar
menos de 1 $. Só usa as APIs públicas de leitura do Polymarket.

Requisitos: Python 3.9 ou superior, sem bibliotecas extra.

## 1. Backtest histórico (`historico.py`)

```bash
python historico.py --ativo btc --janela 15m --dias 7
python historico.py --ativo eth --janela 5m --dias 2 --otimista
```

Simula ordens de compra passivas (maker, sem taxa) a um preço `b` nos dois lados,
colocadas na abertura de cada mercado, e usa as execuções reais para saber se e quando
teriam executado:

| Resultado | Lucro por ação |
|---|---|
| executam as duas pernas | `1 − 2b` (garantido) |
| executa só uma perna | `1 − b` se acertou, `−b` se falhou |

A variante «perseguir 2¢» sobe a 2.ª perna para `1 − b − 0,02` logo que a 1.ª executa.

Pressupostos favoráveis ao bot: sem fila de prioridade (no modo conservador a ordem só
executa se o preço passar por baixo do bid; com `--otimista` basta tocá-lo), sem latência,
quantidade toda executada.

## 2. Monitor ao vivo (`ao_vivo.py`)

```bash
python ao_vivo.py --minutos 30
```

Lê o livro de ofertas de BTC/ETH/SOL/XRP (5m e 15m) a cada 2 s e calcula o custo de
comprar o par já, como taker: `ask Sobe + ask Desce + taxas`. Assinala com ★ cada momento
em que esse custo fica abaixo de 1 $.

Taxa de taker (regra atual do Polymarket): `ações × taxa × p × (1 − p)`, com taxa 0,05
no BTC 5m/15m e 0,01 nos outros cripto. Os makers não pagam taxa.

Os resultados ficam em `resultados/` (CSV por mercado e JSON de resumo).
