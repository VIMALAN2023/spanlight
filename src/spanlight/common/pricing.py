"""Per-model token prices, in USD per million tokens.

Cost is computed once, when the call happens, and stored on the span. The dashboard only
sums it, so changing a price later never rewrites history. The numbers below are
illustrative list prices; edit them to match your own contract.
"""

from __future__ import annotations

PRICES_PER_MTOK: dict[str, tuple[float, float]] = {
    # model: (input, output)
    "gpt-4.1": (2.00, 8.00),
    "gpt-4.1-mini": (0.40, 1.60),
    "gpt-4.1-nano": (0.10, 0.40),
    "claude-sonnet-4-5": (3.00, 15.00),
    "claude-haiku-4-5": (1.00, 5.00),
    "gemini-2.5-flash": (0.30, 2.50),
    "gemini-2.5-flash-lite": (0.10, 0.40),
}

DEFAULT_PRICE = (0.50, 1.50)


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = PRICES_PER_MTOK.get(model, DEFAULT_PRICE)
    return round((input_tokens * price_in + output_tokens * price_out) / 1_000_000, 8)
