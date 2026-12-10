"""Check the console against the bundled data and its HTTP contract."""

import json
import threading
import unittest
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from ops_data import DEFAULT_DATA, OpsData, read_json
from server import make_server

CHECKOUT = "component:default/checkout"
AKS = "aks-a/commerce/checkout"
EKS = "eks-a/commerce/checkout"


class EvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = OpsData()

    def test_incident_assessments_match_fixtures(self):
        expected = read_json(DEFAULT_DATA.parent / "expected.json")["incidents"]
        for case_id, oracle in expected.items():
            with self.subTest(case=case_id):
                by_target = {
                    row["target"]["id"]: row
                    for row in self.data.service_view(CHECKOUT, case_id)["workloads"]
                }
                incident = by_target[oracle["target_id"]]["incident"]
                self.assertEqual(incident["assessment"], oracle["assessment"])
                if "evidence_reason" in oracle:
                    self.assertIn(oracle["evidence_reason"], [pod["waiting"] for pod in incident["pods"]])
                if "dependency_id" in oracle:
                    self.assertEqual(
                        [(span["target_id"], span["trace_id"]) for span in incident["spans"]],
                        [(AKS, oracle["trace_id"]), (oracle["dependency_id"], oracle["trace_id"])],
                    )
                if "unavailable_sources" in oracle:
                    self.assertEqual([row["source"] for row in incident["source_errors"]],
                                     oracle["unavailable_sources"])
                self.assertIsNone(by_target[EKS]["incident"])

    def test_workload_identity_and_capture_gaps(self):
        checkout = self.data.service_view(CHECKOUT, "I04")
        by_id = {row["target"]["id"]: row for row in checkout["workloads"]}
        self.assertEqual(len({row["target"]["uid"] for row in by_id.values()}), 3)
        self.assertEqual(by_id[AKS]["replicas"]["ready"], 1)
        self.assertEqual(by_id[AKS]["rollouts"], [])
        self.assertEqual(by_id[EKS]["rollouts"][0]["revision"], "rev-7")
        self.assertIsNone(by_id[EKS]["replicas"])
        for target_id, row in by_id.items():
            self.assertTrue(all(log["target_id"] == target_id and log["workload_uid"] == row["target"]["uid"]
                                for log in row["logs"]))
        backup = self.data.service_view("component:default/backup", "I04")
        self.assertEqual(len(backup["workloads"]), 3)
        self.assertTrue(all(row["replicas"] is None and row["incident"] is None
                            for row in backup["workloads"]))


class HttpTest(unittest.TestCase):
    def test_console_and_fixture_routes(self):
        with make_server(0) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            url = f"http://127.0.0.1:{server.server_port}"
            try:
                with urlopen(url, timeout=5) as response:
                    self.assertIn(b"Ops Console", response.read())
                with urlopen(url + "/api/catalog", timeout=5) as response:
                    self.assertEqual(len(json.load(response)["services"]), 24)
                query = urlencode({"ref": CHECKOUT, "case": "I04"})
                with urlopen(url + f"/api/service?{query}", timeout=5) as response:
                    self.assertEqual(len(json.load(response)["workloads"]), 3)
                for path, code in (("/api/service", 400), ("/api/service?ref=missing&case=I04", 404),
                                   ("/fixtures/expected.json", 404)):
                    with self.subTest(path=path), self.assertRaises(HTTPError) as error:
                        urlopen(url + path, timeout=5)
                    self.assertEqual(error.exception.code, code)
                with self.assertRaises(HTTPError) as error:
                    urlopen(Request(url + "/api/service", method="POST"), timeout=5)
                self.assertEqual(error.exception.code, 501)
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    unittest.main()
