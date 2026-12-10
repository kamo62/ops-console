# Ops Console

Inspect a service from a Backstage catalog snapshot, find its Deployments across clusters, and review the Kubernetes events and trace evidence for a selected workload. This is a read-only starter that runs entirely on localhost with synthetic data.

## Run

Use Python 3.12 or later and a browser. There are no packages to install, credentials to configure or services to start besides the console.

```sh
python3 -B server.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). Use `--port 8001` if port 8000 is occupied. Stop the server with Ctrl+C.

## Try the fixtures

- The default capture opens Checkout on AKS. Follow the failed checkout request to its failed downstream Payments span. The captured Checkout Deployment still has all its desired replicas ready.
- Select the same-named Checkout Deployment on standard EKS. Its separate rollout appears only when that cluster is selected. No Deployment readiness snapshot was captured for that cluster in this window.
- Switch back to AKS and change the evidence capture. There are cases for a healthy rollout, an image pull failure, repeated container exits, a dependency failure and unavailable evidence sources.
- Filter the service catalog by name or owner. Choose a service absent from the current capture to see its registered workloads with readiness marked unavailable.
- Open **Sample telemetry logs** under a selected workload. Those logs come from a separate generated time range and are displayed separately from the capture.

The fixture inventory contains 24 services, 72 distinct Deployment UIDs across three clusters, five evidence captures and 2,048 telemetry rows. The same namespace and Deployment name appear across clusters. The current console uses the cluster-scoped target and UID to keep evidence separate.

## Check and generate more data

```sh
python3 -B -m unittest test_console
python3 -B fixtures/verify.py
python3 -B fixtures/generate.py --out /tmp/ops-console-100k --rows 100000 --seed 42
python3 -B server.py --data /tmp/ops-console-100k --port 8001
```

The generator requires a new output directory. The server streams the telemetry at startup and retains the most recent six log rows per workload, plus its total log count. The fixture verifier checks checksums and references. The console tests check the actual diagnoses, workload isolation and HTTP entry points.

[Fixture documentation](fixtures/README.md) covers provenance and field shapes. Current records are offline projections. The ten operation scenarios in the fixtures are inputs for the next milestone. [Roadmap](ROADMAP.md)

[MIT licence](LICENSE). The original fixture licence is included in [fixtures/LICENSE](fixtures/LICENSE).
