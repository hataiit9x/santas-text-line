# Santa's Text Line 🎄

Text who the gift is for + your budget. Santa's agent replies with 3 gift
options, you pick a number, confirm with YES, and the order is placed —
all over iMessage. No app, no account.

**Text START to +1 (415) 799-0121** (Linq sandbox line, Merry Shipmas Online).

## How it works

- **Linq** Partner API v3 (`api.linqapp.com`) for iMessage send/receive.
  Inbound messages are picked up by polling `GET /v3/chats/{id}/messages`;
  a signed webhook receiver (`POST /webhook`, Standard Webhooks) is included
  for deployments with a public endpoint.
- **Nebius Token Factory** open model as the agent brain, via the
  OpenAI-compatible API. Every reply carries a real runtime badge:
  `model | latency ms | tok/s`.
- Confirm-before-order: the agent never places an order without an explicit
  YES to its order summary.

## Configuration

| Env var | Value |
|---|---|
| `NEBIUS_API_KEY` | Nebius Token Factory API key |
| `NEBIUS_BASE_URL` | `https://api.tokenfactory.nebius.com/v1` |
| `NEBIUS_MODEL_ID` | `deepseek-ai/DeepSeek-V4.1-Flash-1017-fast` |
| `LINQ_API_KEY` | Linq Partner API token |
| `PORT` | `8787` |

Run: `python3 server.py` (Python 3 stdlib only).
