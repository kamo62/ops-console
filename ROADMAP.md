# Roadmap

## Available

Read-only service catalog, cluster-scoped Deployment inventory, rollout readiness, incident evidence and workload logs from the bundled synthetic fixtures. Runs on a locally bound Python process with a browser interface.

## Next milestone

1. Add a local Kubernetes API test server for the checked-in scale scenarios. Make a preview show the cluster, workload UID, resource version and requested replica count before approval.
2. Apply only the approved change while the workload version is current. Record every decision and exercise wrong-cluster selection, a replaced workload, expired approval, permission loss and a write conflict.
3. Verify the requested replicas using read-back. Distinguish a confirmed operation from an ambiguous result if the write response is lost. Require evidence of attribution before reporting success. Cover the GitOps and AMS fixtures with explicit handoff outcomes.
4. Run the read-only and change workflows against the complete fixture set. Test stale previews, switching between identical Deployment names, and the outcome shown after an interrupted change.

## Later

Connect the published Backstage catalog, then add live read-only EKS and AKS integrations and verify authentication against real environments. Test standard AWS profiles, `aws-azure-login` for managed AWS profiles and Entra for AKS. Integrate with the applicable GitOps or AMS change route before enabling live changes.
