"""Read synthetic workload snapshots and scope evidence to their identities."""

import gzip
import json
from collections import defaultdict, deque
from pathlib import Path

DEFAULT_DATA = Path(__file__).resolve().parent / "fixtures" / "sample"


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def replica_state(deployment):
    spec = deployment["spec"]
    status = deployment["status"]
    meta = deployment["metadata"]
    fresh = status.get("observedGeneration", -1) >= meta["generation"]
    desired = spec["replicas"]
    ready = status.get("readyReplicas", 0)
    if not fresh:
        state = "awaiting_observation"
    elif ready == status.get("updatedReplicas", 0) == desired:
        state = "scaled_down" if desired == 0 else "ready"
    else:
        state = "progressing"
    return {"desired": desired, "ready": ready, "state": state}


def assess(case, deployment, waiting_reasons, dependency, failed_requests):
    if case["coverage"] != "complete":
        return "unknown"
    if "ImagePullBackOff" in waiting_reasons:
        return "image_pull_failure"
    if "CrashLoopBackOff" in waiting_reasons:
        return "repeated_container_exit"
    if dependency:
        return "degraded_dependency"
    if not failed_requests and deployment and replica_state(deployment)["state"] == "ready":
        return "healthy"
    return "unknown"


class OpsData:
    def __init__(self, folder=DEFAULT_DATA):
        folder = Path(folder)
        manifest = read_json(folder / "manifest.json")
        if manifest["schema_version"] != 1 or manifest["synthetic"] is not True:
            raise ValueError("Expected a version 1 synthetic data manifest.")
        inventory = read_json(folder / "inventory.json")
        self.clusters = {cluster["id"]: cluster for cluster in inventory["clusters"]}
        self.targets = {target["id"]: target for target in inventory["workloads"]}
        catalog = read_json(folder / "backstage.json")
        self.services = {}
        for entity in catalog:
            if entity["kind"] != "Component":
                continue
            metadata, spec = entity["metadata"], entity["spec"]
            namespace = metadata.get("namespace", "default")
            ref = f"component:{namespace}/{metadata['name']}"
            self.services[ref] = {"ref": ref, "name": metadata["name"], "owner": spec["owner"]}
        self.cases = {case["id"]: case for case in read_json(folder / "incidents.json")}
        if not self.services or not self.cases or not self.clusters:
            raise ValueError("The catalog, cluster inventory and capture list must contain data.")
        self.targets_by_service = defaultdict(list)
        for target in self.targets.values():
            if target["entity_ref"] not in self.services or target["cluster_id"] not in self.clusters:
                raise ValueError(f"Unknown service or cluster for workload {target['id']}.")
            self.targets_by_service[target["entity_ref"]].append(target)
        for case in self.cases.values():
            if case["target_id"] not in self.targets:
                raise ValueError(f"Unknown primary workload in capture {case['id']}.")
            for target_id, deployment in case["deployments"].items():
                target = self.targets[target_id]
                metadata = deployment["metadata"]
                if any(metadata[field] != target[field] for field in ("uid", "namespace", "name")):
                    raise ValueError(f"Deployment identity mismatch in capture {case['id']}.")
        self.telemetry = defaultdict(lambda: deque(maxlen=6))
        self.log_counts = defaultdict(int)
        with gzip.open(folder / "telemetry.ndjson.gz", "rt", encoding="utf-8") as stream:
            for line in stream:
                row = json.loads(line)
                target = self.targets[row["target_id"]]
                if row["workload_uid"] != target["uid"]:
                    raise ValueError(f"Telemetry UID mismatch for workload {target['id']}.")
                if row["kind"] == "log":
                    self.log_counts[target["id"]] += 1
                    self.telemetry[target["id"]].append(row)

    def catalog(self):
        default_case = "I04" if "I04" in self.cases else next(iter(self.cases))
        return {
            "services": sorted(self.services.values(), key=lambda service: service["name"]),
            "cases": [{"id": case["id"], "window": case["window"]} for case in self.cases.values()],
            "default_target": self.targets[self.cases[default_case]["target_id"]],
            "default_case": default_case,
        }

    def service_view(self, ref, case_id):
        if ref not in self.services or case_id not in self.cases:
            raise KeyError("Unknown service or evidence capture.")
        case = self.cases[case_id]
        return {
            "service": self.services[ref],
            "window": case["window"],
            "workloads": [self.workload_view(target, case) for target in self.targets_by_service[ref]],
        }

    def workload_view(self, target, case):
        target_id = target["id"]
        deployment = case["deployments"].get(target_id)
        inspection = self.incident(case, target, deployment) if case["target_id"] == target_id else None
        return {
            "target": target,
            "cluster": self.clusters[target["cluster_id"]],
            "replicas": replica_state(deployment) if deployment else None,
            "resource_version": deployment["metadata"]["resourceVersion"] if deployment else None,
            "rollouts": [row for row in case.get("rollouts", []) if row["target_id"] == target_id],
            "incident": inspection,
            "logs": list(reversed(self.telemetry.get(target_id, ()))),
            "log_count": self.log_counts.get(target_id, 0),
        }

    def incident(self, case, target, deployment):
        # shortcut: these pod projections belong to the primary captured workload.
        # A live adapter must resolve pod ownership through ReplicaSet owner references.
        pod_uids = {pod["metadata"]["uid"] for pod in case["pods"]}
        events = [row for row in case["events"] if row["regarding"]["uid"] in pod_uids]
        pods = []
        for pod in case["pods"]:
            for container in pod["status"].get("containerStatuses", []):
                waiting = container["state"].get("waiting", {}).get("reason")
                pods.append({"name": pod["metadata"]["name"], "container": container["name"],
                             "waiting": waiting, "restarts": container["restartCount"]})

        primary = [span for span in case["spans"] if span["target_id"] == target["id"]]
        failed_parents = {
            (span["trace_id"], span["span_id"]) for span in primary if span["http_status"] >= 500
        }
        dependants = [
            span for span in case["spans"]
            if (span["trace_id"], span.get("parent_span_id")) in failed_parents
            and span["target_id"] != target["id"]
            and self.targets[span["target_id"]]["cluster_id"] == target["cluster_id"]
            and span["http_status"] >= 500
        ]
        dependency = dependants[0] if dependants else None
        return {
            "assessment": assess(case, deployment, {pod["waiting"] for pod in pods},
                                 dependency, failed_parents),
            "coverage": case["coverage"],
            "events": events,
            "pods": pods,
            "spans": primary + dependants,
            "source_errors": case.get("source_errors", []),
        }
