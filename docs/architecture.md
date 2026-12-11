# Architecture

```mermaid
flowchart LR
  U[User] --> UI[Streamlit workbench]
  UI -->|HTTP pages and retry on 429| API[FastAPI mock REST API]
  API --> SEED[(Synthetic customer CSV)]
  UI -->|boto3 S3 API| MOTO[Moto local S3-compatible server]
  MOTO --> RAW[(raw/ sample objects)]
  UI --> MAP[Column mapping and normalization]
  MAP --> VAL[Configurable validation]
  VAL -->|pass| CLEAN[(clean/ accepted data)]
  VAL -->|fail plus issue details| QUAR[(quarantine/ rejected data)]
  VAL --> REPORT[(reports/ quality JSON)]
```

The source adapters are local by default. The REST client follows the API's pagination metadata and retries 429 responses using `Retry-After`. The boto3 adapter targets an in-process Moto server and reads/writes the same S3 API shape used by AWS. See the AWS architecture mapping in the [README](../README.md#aws-design-basis--architecture-mapping-not-a-real-deployment); this project does not perform a real AWS deployment.
