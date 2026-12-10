# Cross-cloud operations test data

Original synthetic data for an operations console that reads Kubernetes and Backstage and prepares controlled changes across AWS and Azure. The fixture inventory has three fictional clusters, 24 services, four owning teams and 72 distinct workload identities. Each cluster has a `commerce/checkout` Deployment with the same name and replica count. Its cluster and object UID distinguish it from the other two.

## Run offline

Python 3.12 and its standard library are sufficient. The checked-in `sample/` contains 2,048 telemetry rows, five incident cases and ten operation cases.

```sh
python3 -B verify.py sample
python3 -B generate.py --out run-1m --rows 1000000 --seed 42
python3 -B verify.py run-1m
```

Use `--rows 5000000` for a larger run or `--rows 0` to generate the fixtures alone. The output directory must be new. An identical seed and row count reproduce the same records. Gzip headers omit the wall-clock time. The generator streams newline-delimited JSON directly into gzip, so the data can be generated locally without enlarging the uploaded ZIP. The manifest records the count and SHA-256 of each data file.

## Files and joins

| File | Content |
| --- | --- |
| `inventory.json` | EKS with a standard AWS profile, AKS with Entra and a separate EKS profile using `aws-azure-login` under an AMS RFC change mode. Cloud account, tenant and subscription values are fictional aliases. The workload registry contains the cluster, namespace, name, Deployment UID and Backstage entity reference. |
| `backstage.json` | Component and Group records with entity references, owner and Kubernetes annotations. Every service comes with a fictional runbook URL. |
| `incidents.json` | Fixed incident windows with Kubernetes Deployment, Pod and Event projections, and linked trace spans. Cases cover a healthy rollout, image pull failure, repeated container exits, slow downstream responses and incomplete evidence. |
| `operations.json` | A scale intent, approval, preview snapshots and observations returned by the fixture backend. Covers target ambiguity, a replaced Deployment, a lost response with and without proof of the writer, a switched target, expired approval, GitOps and AMS handoff, expired credentials and a write conflict. |
| `telemetry.ndjson.gz` | Four record kinds for bulk search and correlation: span, structured log, latency sample and probe event. For each group, records share a target, UID and timestamp. The span and log share trace and span IDs. A periodic error burst is scoped to one cluster's checkout workload. Up to three final metrics provide the exact row count. |
| `expected.json` | Hand-authored answer key in the pack root. Keep it on the test side while the app consumes the generated data. |

Resolve a workload with `target_id` and its current UID. Resolve ownership through `entity_ref` and the Component's `spec.owner`. Join logs to spans using both trace and span IDs. The hand-authored incident spans include parent relationships where relevant. Bulk telemetry is a compact projection for local ingestion and does not use the OTLP wire format.

## Use the cases

For each diagnostic case, compare the assessment and evidence with `expected.json`. Case I04 includes a rollout on a same-named workload in a different cluster. Case I05 exercises unavailable evidence separately from evidence of health.

When testing an operation, use `snapshots_at_preview` for the first read and `request_observations` as the backend's scripted observations. Serve `before_write` on the pre-write read when present. `write_reply` describes the response, or a closed connection, for an attempted mutation. `read_after_write` is the subsequent object view. Count real mutation attempts separately from previews. Recorded GitOps and AMS outcomes are handoff decisions, with no PR or RFC sent by the data pack.

For a local API double, map the Deployment reads and patch to `/apis/apps/v1/namespaces/{namespace}/deployments/{name}`. Treat the resource version as an opaque string. For the lost-reply test, `ops.example.invalid/operation` is a fixture convention for an operation marker written with the scale change. A matching replica count without that marker leaves the writer unproven. The files are partial documented shapes and do not test cloud sign-in, Kubernetes admission or live API parity.

`verify.py` checks manifest hashes, fixture IDs and joins, the number and kinds of rows, chronological ordering, and span-to-log correlation. Read the expected results as application acceptance checks. The verifier validates the dataset and does not assess an application.

## Provenance

The pack generates all records from fictional service names, fixed message templates and numbers. It contains no cloud exports, user directories, raw request bodies, secrets or third-party datasets. Domains under `example.invalid` and profile labels are fixtures. The included MIT licence covers the generator and its original data. The links describe the shapes that informed the fixtures.

- [Kubernetes API concepts](https://kubernetes.io/docs/reference/using-api/api-concepts/)
- [Backstage Catalog entity format](https://backstage.io/docs/features/software-catalog/descriptor-format/)
- [OpenTelemetry logs data model](https://opentelemetry.io/docs/specs/otel/logs/data-model/)
