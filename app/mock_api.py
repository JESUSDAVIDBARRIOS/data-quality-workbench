from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import JSONResponse

app = FastAPI(title="Data Quality Workbench Mock API", version="1.0.0")
_rate_limited: set[tuple[int, int]] = set()


@lru_cache(maxsize=1)
def _records() -> list[dict]:
    data_path = Path(__file__).resolve().parents[1] / "data" / "customers.csv"
    frame = pd.read_csv(data_path)
    return frame.astype(object).where(pd.notna(frame), None).to_dict(orient="records")


@app.get("/health")
def health():
    return {"status": "ok", "records": len(_records())}


@app.get("/customers")
def customers(
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=250),
    rate_limit_every: int = Query(0, ge=0, le=100),
):
    limit_key = (page, rate_limit_every)
    if rate_limit_every and page % rate_limit_every == 0 and limit_key not in _rate_limited:
        _rate_limited.add(limit_key)
        return JSONResponse(
            status_code=429,
            content={"detail": "Simulated rate limit", "page": page},
            headers={"Retry-After": "0.15"},
        )
    records = _records()
    start = (page - 1) * page_size
    if start >= len(records) and page != 1:
        raise HTTPException(404, "Page not found")
    items = records[start : start + page_size]
    return {
        "data": items,
        "page": page,
        "page_size": page_size,
        "total": len(records),
        "has_more": start + page_size < len(records),
    }
