"""Read-only comparison of observed usage from two independently recorded runs."""

import streamlit as st

from codex_orchestrator.direct_usage import direct_usage
from codex_orchestrator.usage_report import usage_report

FIELDS = (
    ("Input", "input_tokens"),
    ("Cached input", "cached_input_tokens"),
    ("Uncached input", "uncached_input_tokens"),
    ("Output", "output_tokens"),
    ("Reasoning output", "reasoning_output_tokens"),
    ("Total", "total_tokens"),
)


def display_tokens(value):
    return "Unknown" if value is None else f"{value:,}"


def usage_panel(group, *, snapshot=False):
    totals = group["token_totals"]
    coverage = group["token_coverage_turns"]
    attempts = group["attempts"]
    st.metric("Observed total tokens", display_tokens(totals["total_tokens"]))
    st.table(
        [
            {
                "Counter": label,
                "Tokens": display_tokens(totals[key]),
                "Coverage": ("Snapshot" if coverage[key] else "Unknown")
                if snapshot
                else f"{coverage[key]}/{attempts} turns",
            }
            for label, key in FIELDS
        ]
    )
    if snapshot:
        st.caption("Latest cumulative snapshot; completeness across turns is unknown.")
    elif not attempts or coverage["total_tokens"] != attempts:
        st.warning("Incomplete usage coverage. Observed totals may undercount the run.")


def usage_view(source):
    st.subheader("Token usage comparison")
    st.caption(
        "Compare the same task and scope for a fair benchmark. No model calls are made here."
    )
    managed, normal = st.columns(2)
    with managed:
        st.markdown("### Orchestrator")
        report = usage_report(source)
        st.caption(
            f"Selected cycle: {report['cycle'] or 'standalone session'} · recorded managed turns"
        )
        usage_panel(report["total"])
    with normal:
        st.markdown("### Regular Codex")
        uploaded = st.file_uploader(
            "Select a regular Codex JSONL log",
            type=["jsonl"],
            key=f"baseline_{source.name}",
            help="Choose a single direct Codex CLI export or desktop session log. "
            "Parsed locally; not saved to the project.",
        )
        if uploaded is None:
            st.metric("Observed total tokens", "Unknown")
            st.info("Select a log to populate this panel; no baseline is assumed.")
        else:
            try:
                result = direct_usage(uploaded.getvalue())
            except ValueError as exc:
                st.warning(str(exc))
            else:
                st.caption(result["format"])
                usage_panel(result, snapshot=result["coverage_unit"] == "snapshot")
    st.caption(
        "Cached input is part of input; reasoning output is part of output. "
        "Totals are input + output, not account quota, billing, or a savings guarantee."
    )
