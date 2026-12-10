"""Generate reproducible cross-cloud operations fixtures using Python's standard library."""

import argparse
import gzip
import hashlib
import json
import random
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

from scenarios import incident_cases, operation_cases


CLUSTERS = (
    {"id": "eks-a", "provider": "eks", "account": "account-a", "profile": "aws-dev",
     "credential_source": "identity-center", "change_mode": "direct"},
    {"id": "aks-a", "provider": "aks", "tenant": "tenant-a", "subscription": "subscription-a",
     "profile": "azure-dev", "credential_source": "entra", "change_mode": "direct"},
    {"id": "eks-managed", "provider": "eks", "account": "account-b", "profile": "aws-managed",
     "credential_source": "aws-azure-login", "change_mode": "ams-rfc"},
)
NAMES = (
    ("commerce", ("checkout", "payments", "basket", "orders", "catalogue", "prices")),
    ("logistics", ("dispatch", "tracking", "returns", "stock", "picking", "billing")),
    ("platform", ("gateway", "signing", "scheduler", "identity", "secrets-sync", "backup")),
    ("support", ("helpdesk", "exports", "notifications", "subscriptions", "reporting", "webhooks")),
)
EXERCISE_START = datetime(2026, 1, 15, 10, tzinfo=timezone.utc)
BULK_START = datetime(2026, 1, 1, tzinfo=timezone.utc)


def build_world():
    entities = []
    targets = []
    for namespace, names in NAMES:
        entities.append({
            "apiVersion": "backstage.io/v1alpha1", "kind": "Group",
            "metadata": {"name": namespace}, "spec": {"type": "team", "children": []},
        })
        for name in names:
            entities.append({
                "apiVersion": "backstage.io/v1alpha1", "kind": "Component",
                "metadata": {"name": name, "annotations": {"backstage.io/kubernetes-id": name},
                             "links": [{"url": f"https://runbooks.example.invalid/{name}", "title": "Runbook"}]},
                "spec": {"type": "service", "lifecycle": "experimental",
                         "owner": f"group:default/{namespace}"},
            })
            for cluster in CLUSTERS:
                target_id = f"{cluster['id']}/{namespace}/{name}"
                targets.append({
                    "id": target_id, "cluster_id": cluster["id"], "namespace": namespace,
                    "name": name, "uid": str(uuid.uuid5(uuid.NAMESPACE_URL, f"ops-data/{target_id}")),
                    "entity_ref": f"component:default/{name}",
                })
    return {"clusters": CLUSTERS, "workloads": targets}, entities


def telemetry(workloads, count, seed):
    """Emit correlated span, log, metric and event groups, then any requested extra metrics."""
    rng = random.Random(seed)
    groups, tail = divmod(count, 4)
    for index in range(groups + tail):
        target = rng.choice(workloads)
        at = (BULK_START + timedelta(seconds=index)).isoformat(timespec="seconds")
        latency = rng.randint(12, 89)
        code = 200
        # The burst affects one cluster's checkout workload, with ordinary traffic around it.
        if index % 600 < 90 and target["id"] == "aks-a/commerce/checkout":
            latency = rng.randint(400, 950)
            code = 503
        marker = {"at": at, "target_id": target["id"], "workload_uid": target["uid"]}
        metric = {**marker, "kind": "metric", "name": "http_request_duration_ms", "value": latency}
        if index >= groups:
            yield metric
            continue
        trace = f"{rng.getrandbits(128):032x}"
        span = f"{rng.getrandbits(64):016x}"
        yield {**marker, "kind": "span", "trace_id": trace, "span_id": span,
               "name": "GET /health", "duration_ms": latency, "http_status": code}
        yield {**marker, "kind": "log", "trace_id": trace, "span_id": span,
               "severity": "ERROR" if code == 503 else "INFO", "code": "upstream_error" if code == 503 else "ok"}
        yield metric
        yield {**marker, "kind": "event", "reason": "Unhealthy" if code == 503 else "ProbeSucceeded"}


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def generate(out, count, seed):
    out.mkdir(parents=True, exist_ok=False)
    inventory, catalog = build_world()
    targets = {target["id"]: target for target in inventory["workloads"]}
    write_json(out / "inventory.json", inventory)
    write_json(out / "backstage.json", catalog)
    write_json(out / "incidents.json", incident_cases(targets, EXERCISE_START))
    write_json(out / "operations.json", operation_cases(targets, EXERCISE_START))

    telemetry_path = out / "telemetry.ndjson.gz"
    with telemetry_path.open("wb") as stream:
        with gzip.GzipFile(fileobj=stream, mode="wb", filename="", mtime=0, compresslevel=1) as sink:
            for row in telemetry(inventory["workloads"], count, seed):
                sink.write((json.dumps(row, separators=(",", ":")) + "\n").encode("utf-8"))
    write_json(out / "manifest.json", {
        "schema_version": 1, "synthetic": True, "seed": seed, "telemetry_rows": count,
        "sha256": {path.name: sha256(path) for path in sorted(out.iterdir())},
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", required=True, type=Path, help="new output directory")
    parser.add_argument("--rows", type=int, default=2048)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    if not 0 <= args.rows <= 10_000_000:
        parser.error("--rows must be in 0..10000000")
    try:
        generate(args.out, args.rows, args.seed)
    except FileExistsError:
        parser.error(f"output directory already exists: {args.out}")
    print(f"Wrote {args.rows:,} synthetic telemetry rows to {args.out}")


if __name__ == "__main__":
    main()
