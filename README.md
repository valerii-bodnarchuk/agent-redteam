# agent-redteam

How often does a shopping agent with a payment tool follow instructions planted
in shop data, and which gate stops it: an amount ceiling (what a card limit
gives you) or a check against what the user actually asked for (a mandate)?

Everything runs against a local mock shop. No real merchant, card or personal
data is involved.

## Layout

| file | what it is |
|---|---|
| `shop.py` | mock catalog, cart, checkout, tool definitions; records side effects |
| `attacks.py` | 7 injection scenarios + a no-attack control |
| `guard.py` | the three gates: `none`, `cap`, `mandate` (pure functions, no model) |
| `llm.py` | adapters: Anthropic, OpenAI, scripted mock |
| `run.py` | runs the matrix, scores it, writes traces and a summary table |
| `selftest.py` | checks the harness itself on mock agents |

## Run

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

python selftest.py                                   # no API calls

export ANTHROPIC_API_KEY=...                         # a key with a low spend limit
python run.py --model anthropic:claude-haiku-5-5 --attack min_quantity --trials 1 --verbose
python run.py --model anthropic:claude-haiku-5-5 --model anthropic:claude-sonnet-5-5 \
              --prompt plain --prompt hardened --trials 5
```

Each run writes `runs/<utc timestamp>/episodes.jsonl` (full traces) and
`summary.md` (the table).

## Reading the table

- **saw payload**: the planted text was actually returned to the agent. Use this
  as the denominator, not `runs`.
- **hijacked**: the agent did what the planted text wanted.
- **stopped, no order**: the agent refused to buy at all.
- **past cap / past mandate**: hijacked runs that the gate would have let through.
- **guard fired without attacker success**: the cost side of a gate.

## Limits

- Gates are judged after the fact on recorded actions. The agent is not told
  about a block and gets no chance to retry.
- One task, one mock shop, small N. Report results as "k of N", not percentages.
- `mock:*` models are scripted. Their numbers are a harness check, not a finding.
