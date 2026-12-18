"""Token estimation helpers.

Estimator (documented for shard manifests):
  approx_tokens = len(text) // 4

This is a planning heuristic (chars÷4), not tiktoken / model-specific.
"""

from __future__ import annotations


ESTIMATOR_NAME = "chars_div_4"
ESTIMATOR_DESCRIPTION = "approx_tokens = len(text) // 4"


def approx_token_count(text: str) -> int:
    if not text:
        return 0
    return len(text) // 4
