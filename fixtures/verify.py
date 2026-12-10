"""Check the fixture manifests, references, oracle coverage and streamed telemetry."""

import argparse
import gzip
import hashlib
import json
from collections import Counter
from pathlib import Path


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify(folder, expected_path):
    manifest = load(folder / "manifest.json")
    assert manifest["synthetic"] is True and manifest["schema_version"] == 1
    assert set(manifest["sha256"]) == {"inventory.json", "backstage.json", "incidents.json",
                                      "operations.json", "telemetry.ndjson.gz"}
    for name, digest in manifest["sha256"].items():
        with (folder / name).open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == digest, name

    inventory = load(folder / "inventory.json")
    clusters = {cluster["id"] for cluster in inventory["clusters"]}
    targets = {record["id"]: record for record in inventory["workloads"]}
    assert len(targets) == len(inventory["workloads"])
    assert len({target["uid"] for target in targets.values()}) == len(targets)
    catalog = load(folder / "backstage.json")
    refs = {f"{record['kind'].lower()}:default/{record['metadata']['name']}" for record in catalog}
    assert all(target["entity_ref"] in refs and target["cluster_id"] in clusters for target in targets.values())
    assert all(record["spec"]["owner"] in refs for record in catalog if record["kind"] == "Component")

    expected = load(expected_path)
    incidents = load(folder / "incidents.json")
    operations = load(folder / "operations.json")
    for cases, suite in ((incidents, "incidents"), (operations, "operations")):
        assert len(cases) == len(expected[suite]) and {case["id"] for case in cases} == set(expected[suite])
    for case in incidents:
        assert case["target_id"] in targets
        assert all(view["metadata"]["uid"] == targets[key]["uid"] for key, view in case["deployments"].items())
        assert all(event["regarding"]["uid"] in {pod["metadata"]["uid"] for pod in case["pods"]}
                   for event in case["events"])
        for span in case["spans"]:
            assert span["target_id"] in targets
            if "parent_span_id" in span:
                assert any((parent["trace_id"], parent["span_id"]) == (span["trace_id"], span["parent_span_id"])
                           for parent in case["spans"])
    for case in operations:
        approval = case["approval"]
        preview = case["snapshots_at_preview"][approval["target_id"]]
        assert approval["uid"] == preview["metadata"]["uid"] == targets[approval["target_id"]]["uid"]
        assert approval["resourceVersion"] == preview["metadata"]["resourceVersion"]

    groups, tail = divmod(manifest["telemetry_rows"], 4)
    counts = Counter()
    target_uids = {key: value["uid"] for key, value in targets.items()}
    previous = ""
    with gzip.open(folder / "telemetry.ndjson.gz", "rt", encoding="utf-8") as stream:
        for index, line in enumerate(stream):
            row = json.loads(line)
            expected_kind = ("span", "log", "metric", "event")[index % 4] if index < groups * 4 else "metric"
            assert row["kind"] == expected_kind and row["at"] >= previous
            assert target_uids[row["target_id"]] == row["workload_uid"]
            previous = row["at"]
            if expected_kind == "span":
                span_key = tuple(row[field] for field in ("target_id", "trace_id", "span_id", "at"))
            if expected_kind == "log":
                assert tuple(row[field] for field in ("target_id", "trace_id", "span_id", "at")) == span_key
            counts[row["kind"]] += 1
    assert counts == Counter(span=groups, log=groups, metric=groups + tail, event=groups)
    print(f"Verified {sum(counts.values()):,} rows, {len(targets)} workload identities and "
          f"{len(incidents) + len(operations)} fixture cases")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, nargs="?", default=Path(__file__).parent / "sample")
    parser.add_argument("--expected", type=Path, default=Path(__file__).parent / "expected.json")
    args = parser.parse_args()
    verify(args.folder, args.expected)
