from __future__ import annotations

import re
from typing import Any

import pandas as pd


EMAIL = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def normalize(frame: pd.DataFrame, mapping: dict[str, str]) -> pd.DataFrame:
    out = frame.copy()
    renames = {src: target.strip() for src, target in mapping.items() if src in out.columns and target.strip() and src != target.strip()}
    out = out.rename(columns=renames)
    for col in out.select_dtypes(include=["object", "string"]).columns:
        out[col] = out[col].astype("string").str.strip().replace("", pd.NA)
    return out


def validate(
    frame: pd.DataFrame,
    required: list[str],
    email_column: str | None,
    numeric_column: str | None,
    minimum: float | None,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    accepted_rows: list[dict[str, Any]] = []
    issue_rows: list[dict[str, Any]] = []
    for idx, row in frame.iterrows():
        issues: list[str] = []
        for col in required:
            if col not in frame.columns or pd.isna(row.get(col)):
                issues.append(f"{col}: required value is missing")
        if email_column and email_column in frame.columns and not pd.isna(row.get(email_column)):
            if not EMAIL.match(str(row[email_column])):
                issues.append(f"{email_column}: invalid email format")
        if numeric_column and numeric_column in frame.columns and not pd.isna(row.get(numeric_column)):
            try:
                number = float(row[numeric_column])
                if minimum is not None and number < minimum:
                    issues.append(f"{numeric_column}: must be ≥ {minimum:g}")
            except (ValueError, TypeError):
                issues.append(f"{numeric_column}: must be numeric")
        record = row.to_dict()
        record["source_row"] = int(idx) + 1
        if issues:
            issue_rows.append({**record, "issues": issues, "issue_count": len(issues)})
        else:
            accepted_rows.append(record)
    accepted = pd.DataFrame(accepted_rows, columns=[*frame.columns, "source_row"])
    quarantine = pd.DataFrame(issue_rows, columns=[*frame.columns, "source_row", "issues", "issue_count"])
    if "issues" in quarantine:
        quarantine["issues"] = quarantine["issues"].map(lambda values: " | ".join(values))
    return accepted, quarantine


def quality_report(total: int, accepted: pd.DataFrame, quarantine: pd.DataFrame) -> dict[str, Any]:
    return {
        "summary": {
            "input_rows": int(total),
            "accepted_rows": int(len(accepted)),
            "quarantined_rows": int(len(quarantine)),
            "acceptance_rate": round(len(accepted) / total, 4) if total else 0.0,
        },
        "issues_by_rule": _issue_counts(quarantine),
    }


def _issue_counts(quarantine: pd.DataFrame) -> dict[str, int]:
    counts: dict[str, int] = {}
    if "issues" not in quarantine:
        return counts
    for cell in quarantine["issues"].dropna():
        for issue in str(cell).split(" | "):
            rule = issue.split(":", 1)[-1].strip()
            counts[rule] = counts.get(rule, 0) + 1
    return counts
