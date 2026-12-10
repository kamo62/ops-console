"""Fixed observations for incidents and Kubernetes change attempts."""

import uuid
from datetime import timedelta


def timestamp(start, seconds=0):
    return (start + timedelta(seconds=seconds)).isoformat(timespec="seconds")


def deployment(target, version="700", generation=4, replicas=1, ready=1, annotations=None):
    labels = {"app": target["name"]}
    return {
        "apiVersion": "apps/v1", "kind": "Deployment",
        "metadata": {"name": target["name"], "namespace": target["namespace"], "uid": target["uid"],
                     "resourceVersion": version, "generation": generation, "labels": labels,
                     "annotations": annotations or {}},
        "spec": {"replicas": replicas, "selector": {"matchLabels": labels},
                 "template": {"metadata": {"labels": labels}, "spec": {"containers": [
                     {"name": "app", "image": f"registry.example.invalid/{target['name']}:rev-4"},
                 ]}}},
        "status": {"observedGeneration": generation, "readyReplicas": ready, "availableReplicas": ready,
                   "updatedReplicas": replicas},
    }


def pod(target, start, reason=None):
    name = f"{target['name']}-r4-a"
    uid = str(uuid.uuid5(uuid.NAMESPACE_URL, f"ops-data/{target['id']}/pod/{name}"))
    state = {"waiting": {"reason": reason}} if reason else {"running": {"startedAt": timestamp(start)}}
    return {
        "apiVersion": "v1", "kind": "Pod",
        "metadata": {"name": name, "namespace": target["namespace"], "uid": uid,
                     "labels": {"app": target["name"]}},
        "status": {"phase": "Pending" if reason == "ImagePullBackOff" else "Running",
                   "containerStatuses": [{"name": "app", "ready": reason is None,
                                          "restartCount": 4 if reason == "CrashLoopBackOff" else 0,
                                          "state": state}]},
    }


def event(target, pod_record, start, offset, reason, message, level="Warning"):
    return {
        "apiVersion": "events.k8s.io/v1", "kind": "Event",
        "metadata": {"name": f"event-{offset}", "namespace": target["namespace"]},
        "eventTime": timestamp(start, offset), "reason": reason, "note": message, "type": level,
        "action": "Observe", "reportingController": "fixtures.example.invalid/kubelet", "reportingInstance": "node-a",
        "regarding": {"kind": "Pod", **{key: pod_record["metadata"][key]
                                        for key in ("name", "namespace", "uid")}},
    }


def incident_cases(targets, start):
    checkout = targets["aks-a/commerce/checkout"]
    control = targets["eks-a/commerce/checkout"]
    payments = targets["aks-a/commerce/payments"]
    cases = []
    for case_id, reason, event_reason, message in (
        ("I01", None, "Started", "Application container started"),
        ("I02", "ImagePullBackOff", "Failed", "Registry reports manifest missing for image revision"),
        ("I03", "CrashLoopBackOff", "BackOff", "Kubelet restarted the failing container"),
    ):
        observed_pod = pod(checkout, start, reason)
        cases.append({
            "id": case_id, "target_id": checkout["id"], "coverage": "complete",
            "window": {"start": timestamp(start), "end": timestamp(start, 120)},
            "deployments": {checkout["id"]: deployment(checkout, ready=int(reason is None)),
                            control["id"]: deployment(control)},
            "pods": [observed_pod],
            "events": [event(checkout, observed_pod, start, 15, event_reason, message,
                             "Normal" if reason is None else "Warning")],
            "spans": [],
        })
    trace = "a0000000000000000000000000000031"
    cases.append({
        "id": "I04", "target_id": checkout["id"], "coverage": "complete",
        "window": {"start": timestamp(start), "end": timestamp(start, 120)},
        "deployments": {checkout["id"]: deployment(checkout), payments["id"]: deployment(payments)},
        "pods": [], "events": [],
        "rollouts": [{"target_id": control["id"], "at": timestamp(start, 38), "revision": "rev-7"}],
        "spans": [
            {"target_id": checkout["id"], "trace_id": trace, "span_id": "a000000000000001",
             "at": timestamp(start, 40), "operation": "POST /checkout", "duration_ms": 920, "http_status": 504},
            {"target_id": payments["id"], "trace_id": trace, "span_id": "a000000000000002",
             "parent_span_id": "a000000000000001", "at": timestamp(start, 40),
             "operation": "POST /authorise", "duration_ms": 880, "http_status": 503},
        ],
    })
    cases.append({
        "id": "I05", "target_id": checkout["id"], "coverage": "partial",
        "window": {"start": timestamp(start), "end": timestamp(start, 120)},
        "deployments": {checkout["id"]: deployment(checkout, ready=0)}, "pods": [], "events": [], "spans": [],
        "source_errors": [{"source": "kubernetes.pods", "status": 403}, {"source": "traces", "status": 503}],
    })
    return cases


def operation_cases(targets, start):
    eks = targets["eks-a/commerce/checkout"]
    aks = targets["aks-a/commerce/checkout"]
    ams = targets["eks-managed/commerce/checkout"]

    def scale(case_id, target=aks, annotations=None, **observations):
        selected = deployment(target, annotations=annotations)
        snapshots = {candidate["id"]: deployment(candidate) for candidate in (eks, aks, ams)}
        snapshots[target["id"]] = selected
        operation_id = f"change-{case_id.lower()}"
        return {
            "id": case_id, "intent": {"replicas": 2}, "operation_id": operation_id,
            "approval": {"target_id": target["id"], "uid": selected["metadata"]["uid"],
                         "resourceVersion": selected["metadata"]["resourceVersion"], "replicas": 2,
                         "expires_at": timestamp(start, 60), "operator": "operator-a", "approver": "reviewer-a"},
            "preview_at": timestamp(start), "execute_at": timestamp(start, 30),
            "snapshots_at_preview": snapshots,
            "request_observations": {"selected_target_id": target["id"], **observations},
        }

    def committed(case_id, marker=True):
        annotations = {"ops.example.invalid/operation": f"change-{case_id.lower()}"} if marker else {}
        return deployment(aks, version="701", generation=5, replicas=2, ready=2, annotations=annotations)

    replaced = {**aks, "uid": str(uuid.uuid5(uuid.NAMESPACE_URL, "ops-data/aks-replacement"))}
    expired = scale("O06")
    expired["execute_at"] = timestamp(start, 61)
    return [
        scale("O01", write_reply=200, read_after_write=committed("O01")),
        scale("O02", before_write=deployment(replaced, version="712")),
        scale("O03", write_reply="connection_closed", read_after_write=committed("O03")),
        scale("O04", write_reply="connection_closed", read_after_write=committed("O04", marker=False)),
        scale("O05", selected_target_id=eks["id"]),
        expired,
        scale("O07", annotations={"argocd.argoproj.io/tracking-id": "commerce:apps/Deployment:commerce/checkout"}),
        scale("O08", target=ams),
        scale("O09", credential_status="sign_in_required"),
        scale("O10", write_reply=409, read_after_write=deployment(aks, version="715")),
    ]
