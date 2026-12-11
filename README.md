# Clearline · Data Quality Workbench

A data intake and quality workbench for integrating mixed datasets and reviewing row-level issues. It reads from a paginated REST API and an S3-compatible Moto bucket, supports CSV, JSON, JSONL, and Parquet, and routes records into accepted and quarantined outputs with a JSON quality report.

## What is included

- **Mock REST API:** FastAPI service with page and page-size controls, `has_more` metadata, and configurable simulated HTTP 429 responses with `Retry-After` headers.
- **Local object storage:** boto3 talks to an in-process Moto S3-compatible server. Startup seeds a bucket with CSV and JSONL objects from the included synthetic customer data.
- **Workbench:** Streamlit UI to fetch a source, inspect a preview and column profile, rename fields, configure required/email/numeric rules, run validation, inspect row-level issues, download outputs, or write them to local S3.
- **Formats:** CSV, JSON array, JSONL/NDJSON, and Parquet for reads. Clean and quarantine exports support CSV, JSONL, and Parquet; the report is JSON.

## Quick start

Python 3.11 or 3.12 is recommended.

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

Open two terminals in the repository and activate the same virtual environment in both. Start the API in terminal one:

```powershell
uvicorn app.mock_api:app --reload --port 8000
```

Start the UI in terminal two:

```powershell
streamlit run app/main.py
```

The workbench opens at `http://localhost:8501`. No AWS account, AWS credentials, or AWS network connection is needed. The sample credentials in `.env.example` are Moto test credentials only.

## End-to-end demo scenario

1. Choose **Paginated mock API**. Set page size to `5` and simulate a `429` every `3rd page`.
2. Select **Fetch all API pages**. The client follows page metadata and retries rate-limited requests using `Retry-After`.
3. Open **Inspect** and review the seeded customer rows and column profile.
4. In **Map & validate**, rename fields if desired. Keep `customer_id` and `full_name` required, validate `email`, and set `annual_spend` minimum to `0`.
5. Run the pipeline. **Results & export** shows accepted rows, quarantined rows, row-level issue text, and the issue summary.
6. Download clean data, quarantine, and report, or write all three to the local Moto bucket.
7. Repeat with **Local S3 bucket (Moto)** and select `customers.jsonl` to exercise the second intake source.

The sample intentionally contains an invalid email, a negative and a nonnumeric spend value, and a missing email. All names and records are synthetic.

## Configuration

Copy `.env.example` to `.env`. The defaults are local. `MOCK_API_PAGE_SIZE` sets the initial UI value; `MOCK_API_RATE_LIMIT_EVERY` documents the local default (the UI control is per run). `MOCK_API_URL`, `S3_ENDPOINT_URL`, `S3_BUCKET`, and `AWS_REGION` can be changed for local development. Moto accepts the placeholder access key and secret configured in `.env.example`.

## Architecture diagram

```mermaid
flowchart LR
  U[User] --> UI[Streamlit workbench]
  UI -->|HTTP pages + retry on 429| API[FastAPI mock REST API]
  API --> SEED[(Synthetic customer seed)]
  UI -->|boto3 S3 API| MOTO[Moto local S3-compatible server]
  MOTO --> RAW[(raw/ sample objects)]
  UI --> MAP[Column mapping + normalization]
  MAP --> VAL[Configurable validation]
  VAL -->|pass| CLEAN[(clean/ accepted data)]
  VAL -->|fail + issue details| QUAR[(quarantine/ rejected data)]
  VAL --> REPORT[(reports/ quality JSON)]
```

## AWS design basis — architecture mapping, not a real deployment

The demo's boto3 adapter targets an in-process Moto server at `S3_ENDPOINT_URL` and creates the `data-quality-demo` bucket locally. Moto is an S3 API emulator for development; this repository does **not** deploy to AWS or connect to a real AWS account.

For a deployed environment, the same storage adapter can be configured with the AWS SDK's normal endpoint resolution: omit `endpoint_url`, select the target region, and use the workload's AWS SDK default credential chain. On AWS, run the worker or application with an attached IAM role (for example, an ECS task role, EKS IRSA role, or EC2 instance profile). Do not ship static access keys. Scope the role to the pipeline bucket and required prefixes: `s3:ListBucket` constrained to the bucket/prefixes, `s3:GetObject` for `raw/*`, and `s3:PutObject` for `clean/*`, `quarantine/*`, and `reports/*`; add KMS permissions only if the bucket uses a customer-managed key. Production bucket policy should enforce encryption, block public access, and apply lifecycle/retention rules appropriate to the data.

Expected storage layout:

```text
s3://<pipeline-bucket>/
  raw/<source>/<run-id>/...          # immutable source objects
  clean/<dataset>/<run-id>/...       # accepted, normalized records
  quarantine/<dataset>/<run-id>/...  # rejected records with row-level issues
  reports/<dataset>/<run-id>.json    # counts, acceptance rate, issue counts
```

The demo writes to `clean/`, `quarantine/`, and `reports/` in Moto; the `raw/` sample files are seeded at startup. The layout and role policy above are an architecture mapping for a future AWS deployment only.
