"""Standard-mode model & API tests with isolated temporary storage."""
import tempfile,unittest
from pathlib import Path
from fastapi.testclient import TestClient
from backend.main import create_app
from backend.synthetic import read_cohort
from backend.features import graph_features
import numpy as np

class AMLTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory()
        cls.path=Path(cls.tmp.name)/"test.db"
        cls.context=TestClient(create_app(cls.path,advanced=False))
        cls.c=cls.context.__enter__()
    @classmethod
    def tearDownClass(cls):
        cls.context.__exit__(None,None,None);cls.tmp.cleanup()

    def test_independent_cohorts_and_graph(self):
        train,t=read_cohort("train");test,v=read_cohort("test")
        self.assertTrue(set(a["account_id"] for a in train).isdisjoint(a["account_id"] for a in test))
        x,a,detail=graph_features(train,t)
        self.assertEqual(x.shape,(600,10));self.assertEqual(a.shape,(600,600))
        self.assertTrue(np.isfinite(x).all())
        self.assertEqual(sum(d["outbound_count"] for d in detail),len(t))

    def test_dashboard_assets_and_health(self):
        for path in ["/","/assets/app.js","/assets/style.css","/docs"]:
            self.assertEqual(self.c.get(path).status_code,200)
        self.assertTrue(self.c.get("/api/health").json()["model_ready"])

    def test_model_metrics(self):
        m=self.c.get("/api/models").json()
        self.assertEqual(m["test_accounts"],250)
        self.assertTrue(any(x["name"]=="Graph Neural Network" for x in m["metrics"]))
        for x in m["metrics"]:
            self.assertEqual(sum(sum(row) for row in x["confusion_matrix"]),250)
            for k in ["accuracy","precision","recall","f1","pr_auc","roc_auc"]:self.assertTrue(0<=x[k]<=1)

    def test_account_detail_and_report(self):
        top=self.c.get("/api/accounts?limit=1").json()["items"][0]
        id_=top["account_id"]
        d=self.c.get("/api/accounts/"+id_).json()
        self.assertTrue(0<=d["risk_score"]<=100)
        self.assertEqual(len(d["factors"]),5)
        self.assertIn("not an LLM",self.c.get("/api/report/"+id_).json()["report"])
        self.assertEqual(self.c.get("/api/accounts/UNKNOWN").status_code,404)

    def test_graph_api(self):
        graph=self.c.get("/api/network").json()
        ids={n["id"] for n in graph["nodes"]}
        self.assertIn(graph["focus"],ids)
        self.assertLessEqual(len(ids),13)
        self.assertTrue(all(e["sender"] in ids and e["receiver"] in ids for e in graph["edges"]))

    def test_simulation_and_csv(self):
        before=self.c.get("/api/summary").json()["transfers"]
        r=self.c.post("/api/simulate",json={"count":3})
        self.assertEqual(r.status_code,201,r.text)
        self.assertEqual(r.json()["created"],3)
        self.assertEqual(self.c.get("/api/summary").json()["transfers"],before+3)
        self.assertIn(r.json()["items"][0]["tx_id"],self.c.get("/api/export?kind=transfers").text)

    def test_manual_transfer_and_validation(self):
        ids=[a["account_id"] for a in self.c.get("/api/accounts?limit=2").json()["items"]]
        data={"sender":ids[0],"receiver":ids[1],"amount":1250,"channel":"UPI"}
        self.assertEqual(self.c.post("/api/transfers",json=data).status_code,201)
        self.assertEqual(self.c.post("/api/transfers",json={**data,"amount":-1}).status_code,422)
        self.assertEqual(self.c.post("/api/transfers",json={**data,"sender":ids[1]}).status_code,422)
        self.assertEqual(self.c.post("/api/transfers",json={**data,"sender":"MISSING"}).status_code,404)

    def test_case_history_and_filters(self):
        case=self.c.get("/api/cases?limit=1").json()["items"][0]
        key=case["case_id"]
        r=self.c.patch("/api/cases/"+key,json={"status":"Investigating","note":"Review synthetic evidence"})
        self.assertEqual(r.status_code,200);self.assertEqual(r.json()["status"],"Investigating")
        d=self.c.get("/api/cases/"+key).json()
        self.assertEqual(d["history"][0]["note"],"Review synthetic evidence")
        self.assertEqual(self.c.get("/api/cases?status=Investigating").json()["total"],1)
        self.assertEqual(self.c.get("/api/cases/UNKNOWN").status_code,404)

if __name__=="__main__":unittest.main()
