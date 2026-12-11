from __future__ import annotations

import os
import time
from functools import lru_cache
from pathlib import Path

import boto3
import pandas as pd
import requests
from dotenv import load_dotenv
from moto.server import ThreadedMotoServer

from app.io import SUPPORTED, read_dataset

load_dotenv()

ROOT = Path(__file__).resolve().parents[1]
API_URL = os.getenv("MOCK_API_URL", "http://127.0.0.1:8000")
BUCKET = os.getenv("S3_BUCKET", "data-quality-demo")
ENDPOINT = os.getenv("S3_ENDPOINT_URL", "http://127.0.0.1:5001")


def fetch_api(page_size: int, rate_limit_every: int, max_retries: int = 5) -> pd.DataFrame:
    rows: list[dict] = []
    page = 1
    while True:
        response = requests.get(
            f"{API_URL}/customers",
            params={"page": page, "page_size": page_size, "rate_limit_every": rate_limit_every},
            timeout=10,
        )
        attempts = 0
        while response.status_code == 429 and attempts < max_retries:
            attempts += 1
            time.sleep(float(response.headers.get("Retry-After", "0.15")))
            response = requests.get(
                f"{API_URL}/customers",
                params={"page": page, "page_size": page_size, "rate_limit_every": rate_limit_every},
                timeout=10,
            )
        response.raise_for_status()
        payload = response.json()
        rows.extend(payload["data"])
        if not payload["has_more"]:
            break
        page += 1
    return pd.DataFrame(rows)


@lru_cache(maxsize=1)
def _moto_server() -> ThreadedMotoServer:
    port = int(ENDPOINT.rsplit(":", 1)[-1])
    server = ThreadedMotoServer(ip_address="127.0.0.1", port=port, verbose=False)
    server.start()
    return server


def s3_client():
    _moto_server()
    return boto3.client(
        "s3",
        endpoint_url=ENDPOINT,
        region_name=os.getenv("AWS_REGION", "us-east-1"),
        aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID", "test"),
        aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY", "test"),
    )


def ensure_seeded() -> None:
    client = s3_client()
    buckets = [item["Name"] for item in client.list_buckets().get("Buckets", [])]
    if BUCKET not in buckets:
        client.create_bucket(Bucket=BUCKET)
    existing = client.list_objects_v2(Bucket=BUCKET, Prefix="raw/").get("KeyCount", 0)
    if existing:
        return
    csv = (ROOT / "data" / "customers.csv").read_bytes()
    frame = pd.read_csv(ROOT / "data" / "customers.csv")
    jsonl = frame.to_json(orient="records", lines=True, force_ascii=False).encode("utf-8")
    client.put_object(Bucket=BUCKET, Key="raw/customers.csv", Body=csv, ContentType="text/csv")
    client.put_object(Bucket=BUCKET, Key="raw/customers.jsonl", Body=jsonl, ContentType="application/x-ndjson")


def list_raw_objects() -> list[str]:
    ensure_seeded()
    result = s3_client().list_objects_v2(Bucket=BUCKET, Prefix="raw/")
    return [obj["Key"] for obj in result.get("Contents", []) if Path(obj["Key"]).suffix.lower() in SUPPORTED]


def read_s3_object(key: str) -> pd.DataFrame:
    ensure_seeded()
    obj = s3_client().get_object(Bucket=BUCKET, Key=key)
    return read_dataset(obj["Body"].read(), key)


def put_object(key: str, body: bytes, content_type: str) -> None:
    ensure_seeded()
    s3_client().put_object(Bucket=BUCKET, Key=key, Body=body, ContentType=content_type)
