import json

import pytest

from codex_orchestrator.direct_usage import direct_usage


def log(*events):
    return "\n".join(json.dumps(event) for event in events).encode()


def completed(input_tokens=100, cached=80, output=10):
    return {
        "type": "turn.completed",
        "usage": {
            "input_tokens": input_tokens,
            "cached_input_tokens": cached,
            "output_tokens": output,
        },
    }


def snapshot(count):
    return {
        "type": "event_msg",
        "payload": {
            "type": "token_count",
            "info": {
                "total_token_usage": {
                    "input_tokens": count,
                    "cached_input_tokens": 20,
                    "output_tokens": 10,
                },
                "last_token_usage": {"input_tokens": 1000},
            },
        },
    }


def test_direct_cli_counts_partial_turns():
    result = direct_usage(log(completed(), completed(200, 0, 20), {"type": "turn.started"}))
    assert result["attempts"] == 3
    assert result["token_totals"]["total_tokens"] == 330
    assert result["token_totals"]["uncached_input_tokens"] == 220
    assert result["token_coverage_turns"]["total_tokens"] == 2


def test_rollout_uses_only_latest_cumulative_snapshot():
    result = direct_usage(log(snapshot(100), snapshot(200), snapshot(200)))
    assert result["token_totals"]["total_tokens"] == 210
    assert result["coverage_unit"] == "snapshot"


@pytest.mark.parametrize(
    "data",
    [
        b"not json",
        b"{}",
        log(snapshot(200), snapshot(100)),
        log(snapshot(100), completed()),
        log(
            {"type": "thread.started", "thread_id": "one"},
            {"type": "thread.started", "thread_id": "two"},
        ),
    ],
)
def test_reject_ambiguous_log(data):
    with pytest.raises(ValueError):
        direct_usage(data)
