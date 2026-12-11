from __future__ import annotations

import io
import json
from pathlib import Path

import pandas as pd


SUPPORTED = {".csv", ".json", ".jsonl", ".ndjson", ".parquet", ".pq"}


def read_dataset(raw: bytes, filename: str) -> pd.DataFrame:
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED:
        raise ValueError(f"Unsupported format: {suffix or '(no extension)'}")
    stream = io.BytesIO(raw)
    if suffix == ".csv":
        return pd.read_csv(stream)
    if suffix in {".jsonl", ".ndjson"}:
        return pd.read_json(stream, lines=True)
    if suffix == ".json":
        return pd.read_json(stream)
    return pd.read_parquet(stream)


def serialize_dataset(frame: pd.DataFrame, fmt: str) -> tuple[bytes, str, str]:
    if fmt == "CSV":
        return frame.to_csv(index=False).encode("utf-8"), "csv", "text/csv"
    if fmt == "JSONL":
        return frame.to_json(orient="records", lines=True, force_ascii=False).encode("utf-8"), "jsonl", "application/x-ndjson"
    stream = io.BytesIO()
    frame.to_parquet(stream, index=False)
    return stream.getvalue(), "parquet", "application/vnd.apache.parquet"


def to_json_bytes(data: object) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str).encode("utf-8")
