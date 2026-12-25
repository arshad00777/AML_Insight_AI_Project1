"""Local AML investigation demonstration. Fictional records only."""
import csv,io,json,os,sqlite3,uuid
from datetime import datetime,timedelta,timezone
from contextlib import contextmanager,asynccontextmanager
from pathlib import Path
from typing import Literal
import numpy as np
from fastapi import FastAPI,HTTPException,Query
from fastapi.responses import FileResponse,StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel,Field,ConfigDict
from .synthetic import make_network,CHANNELS
from .model import AMLModel

ROOT=Path(__file__).resolve().parents[1]
FRONTEND=ROOT/"frontend"
Channel=Literal["UPI","Bank transfer","Card","Wallet"]
ReviewStatus=Literal["Open","Investigating","Escalated","Closed"]

def now():return datetime.now(timezone.utc)
def stamp(t=None):return (t or now()).isoformat(timespec="seconds")

class Transfer(BaseModel):
    model_config=ConfigDict(extra="forbid",allow_inf_nan=False)
    sender:str=Field(min_length=1,max_length=40,pattern=r"^[a-zA-Z0-9_-]+$")
    receiver:str=Field(min_length=1,max_length=40,pattern=r"^[a-zA-Z0-9_-]+$")
    amount:float=Field(gt=0,le=10000000)
    channel:Channel="UPI"

class Simulation(BaseModel):
    count:int=Field(default=5,ge=1,le=30)

class Review(BaseModel):
    status:ReviewStatus
    note:str=Field(default="",max_length=600)

def create_app(db_path=None,advanced=None,seed_demo=True):
    path=Path(db_path or os.getenv("AML_DB_PATH",str(ROOT/"data"/"aml_insight.db")))
    path.parent.mkdir(parents=True,exist_ok=True)
    rng=np.random.default_rng()
    @contextmanager
    def db():
        con=sqlite3.connect(path,timeout=30)
        con.row_factory=sqlite3.Row
        try:
            with con:yield con
        finally:con.close()
    def init():
        with db() as c:
            c.execute("PRAGMA journal_mode=WAL")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS accounts(account_id TEXT PRIMARY KEY,customer_type TEXT NOT NULL,
              age_days INTEGER NOT NULL,kyc_status TEXT NOT NULL,synthetic_label INTEGER);
            CREATE TABLE IF NOT EXISTS transfers(tx_id TEXT PRIMARY KEY,sender TEXT NOT NULL,
              receiver TEXT NOT NULL,amount REAL NOT NULL,channel TEXT NOT NULL,occurred_at TEXT NOT NULL,
              risk_score REAL NOT NULL DEFAULT 0,flagged INTEGER NOT NULL DEFAULT 0,source TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS tx_time ON transfers(occurred_at);
            CREATE INDEX IF NOT EXISTS tx_sender ON transfers(sender);
            CREATE INDEX IF NOT EXISTS tx_receiver ON transfers(receiver);
            CREATE TABLE IF NOT EXISTS account_scores(account_id TEXT PRIMARY KEY,score REAL NOT NULL,
              flagged INTEGER NOT NULL,details TEXT NOT NULL,scored_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS cases(case_id TEXT PRIMARY KEY,account_id TEXT UNIQUE NOT NULL,
              status TEXT NOT NULL,opened_at TEXT NOT NULL,updated_at TEXT NOT NULL,note TEXT NOT NULL DEFAULT '');
            CREATE TABLE IF NOT EXISTS case_history(id INTEGER PRIMARY KEY AUTOINCREMENT,case_id TEXT NOT NULL,
              status TEXT NOT NULL,note TEXT NOT NULL,occurred_at TEXT NOT NULL);
            """)
    def insert_transfer(c,t,source):
        c.execute("INSERT INTO transfers(tx_id,sender,receiver,amount,channel,occurred_at,source) VALUES (?,?,?,?,?,?,?)",
                  (t["tx_id"],t["sender"],t["receiver"],t["amount"],t["channel"],t["occurred_at"],source))
    def recent(c):
        return [dict(r) for r in c.execute("SELECT * FROM transfers WHERE occurred_at >= ?",
                   (stamp(now()-timedelta(days=30)),))]
    def rescore(c):
        accounts=[dict(r) for r in c.execute("SELECT * FROM accounts ORDER BY account_id")]
        if not accounts:return {},{}
        result,x=app.state.model.predict_accounts(accounts,recent(c))
        scores={r["account_id"]:r for r in result}
        vector={r["account_id"]:x[i] for i,r in enumerate(result)}
        at=stamp()
        for r in result:
            c.execute("""INSERT INTO account_scores(account_id,score,flagged,details,scored_at) VALUES(?,?,?,?,?)
              ON CONFLICT(account_id) DO UPDATE SET score=excluded.score,flagged=excluded.flagged,
              details=excluded.details,scored_at=excluded.scored_at""",
              (r["account_id"],r["risk_score"],int(r["flagged"]),json.dumps(r),at))
            if r["flagged"]:
                case_id="AML-"+uuid.uuid4().hex[:10].upper()
                cursor=c.execute("INSERT OR IGNORE INTO cases(case_id,account_id,status,opened_at,updated_at,note) VALUES(?,?,?,?,?,?)",
                                 (case_id,r["account_id"],"Open",at,at,""))
                if cursor.rowcount:
                    c.execute("INSERT INTO case_history(case_id,status,note,occurred_at) VALUES(?,?,?,?)",
                              (case_id,"Open","Automatic synthetic model alert",at))
        return scores,vector
    def seed(c):
        if c.execute("SELECT COUNT(*) FROM accounts").fetchone()[0]:return
        accounts,txs=make_network(120,1534,"DEMO",now()-timedelta(days=29),days=29)
        for a in accounts:
            c.execute("INSERT INTO accounts VALUES(?,?,?,?,?)",tuple(a[k] for k in ["account_id","customer_type","age_days","kyc_status","synthetic_label"]))
        for t in txs:insert_transfer(c,t,"Demo seed")
        scores,_=rescore(c)
        # Initial ledger uses a snapshot at seeding (not a backtest).
        for t in txs:
            s=max(scores[t["sender"]]["risk_score"],scores[t["receiver"]]["risk_score"])
            f=scores[t["sender"]]["flagged"] or scores[t["receiver"]]["flagged"]
            c.execute("UPDATE transfers SET risk_score=?,flagged=? WHERE tx_id=?",(s,int(f),t["tx_id"]))
    @asynccontextmanager
    async def lifespan(app):
        init();app.state.model=AMLModel(advanced)
        with db() as c:
            if seed_demo:seed(c)
            rescore(c)
        yield
    app=FastAPI(title="AML Insight",version="1.0.0",description="Synthetic AML portfolio demonstration — not a compliance decision system.",lifespan=lifespan)
    def decode_account(r):
        d=json.loads(r["details"]);d["scored_at"]=r["scored_at"]
        return d
    def case_info(c,case_id):
        row=c.execute("""SELECT cs.*,s.score AS current_score,s.flagged AS currently_flagged
          FROM cases cs JOIN account_scores s ON cs.account_id=s.account_id WHERE cs.case_id=?""",(case_id,)).fetchone()
        if not row:raise HTTPException(404,"Case not found")
        return dict(row)
    @app.get("/api/health")
    def health():return {"status":"ok","demo":True,"model_ready":True,"advanced":app.state.model.advanced}
    @app.get("/api/models")
    def models():return app.state.model.info
    @app.get("/api/summary")
    def summary():
        with db() as c:
            s=dict(c.execute("""SELECT COUNT(*) AS accounts,COALESCE(SUM(flagged),0) AS flagged_accounts,
              COALESCE(AVG(score),0) AS avg_score FROM account_scores""").fetchone())
            s.update(dict(c.execute("""SELECT COUNT(*) AS transfers,COALESCE(SUM(amount),0) AS volume,
              COALESCE(SUM(flagged),0) AS flagged_transfers FROM transfers""").fetchone()))
            s.update(dict(c.execute("""SELECT COALESCE(SUM(CASE WHEN status IN ('Open','Investigating','Escalated') THEN 1 ELSE 0 END),0) AS active_cases,
              COALESCE(SUM(CASE WHEN status='Closed' THEN 1 ELSE 0 END),0) AS closed_cases FROM cases""").fetchone()))
            since=(now()-timedelta(days=6)).date().isoformat()
            days={r["day"]:dict(r) for r in c.execute("""SELECT substr(occurred_at,1,10) day,COUNT(*) total,SUM(flagged) flagged
              FROM transfers WHERE occurred_at>=? GROUP BY day""",(since,))}
            s["trend"]=[days.get((now()-timedelta(days=i)).date().isoformat(),
                   {"day":(now()-timedelta(days=i)).date().isoformat(),"total":0,"flagged":0}) for i in reversed(range(7))]
            s["risk_distribution"]=[dict(r) for r in c.execute("""SELECT CASE WHEN score>=80 THEN 'High'
              WHEN score>=65 THEN 'Elevated' ELSE 'Low' END AS level,COUNT(*) count FROM account_scores GROUP BY level""")]
            s["volume"]=round(s["volume"],2);s["avg_score"]=round(s["avg_score"],1)
            return s
    @app.get("/api/accounts")
    def accounts(search:str="",risk:Literal["all","flagged","low"]="all",offset:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=200)):
        where=["s.account_id LIKE ?"];args=["%"+search[:80]+"%"]
        if risk=="flagged":where.append("s.flagged=1")
        if risk=="low":where.append("s.flagged=0")
        q=" AND ".join(where)
        with db() as c:
            total=c.execute("SELECT COUNT(*) FROM account_scores s WHERE "+q,args).fetchone()[0]
            rows=[decode_account(r) for r in c.execute("SELECT s.* FROM account_scores s WHERE "+q+
                   " ORDER BY score DESC,account_id LIMIT ? OFFSET ?",args+[limit,offset])]
            return {"items":rows,"total":total}
    @app.get("/api/accounts/{account_id}")
    def account_detail(account_id:str):
        with db() as c:
            row=c.execute("SELECT * FROM account_scores WHERE account_id=?",(account_id,)).fetchone()
            if not row:raise HTTPException(404,"Account not found")
            item=decode_account(row)
            acc=[dict(r) for r in c.execute("SELECT * FROM accounts ORDER BY account_id")]
            from .features import graph_features
            x,_,_=graph_features(acc,recent(c))
            index=next(i for i,a in enumerate(acc) if a["account_id"]==account_id)
            item["factors"]=app.state.model.explain(x[index])
            item["explanation_method"]=app.state.model.info["explanation"]
            latest=c.execute("SELECT * FROM cases WHERE account_id=?",(account_id,)).fetchone()
            item["case"]=dict(latest) if latest else None
            item["recent_transfers"]=[dict(t) for t in c.execute(
                "SELECT * FROM transfers WHERE sender=? OR receiver=? ORDER BY occurred_at DESC LIMIT 10",(account_id,account_id))]
            return item
    @app.get("/api/network")
    def network(account_id:str=Query("")):
        with db() as c:
            if not account_id:
                first=c.execute("SELECT account_id FROM account_scores ORDER BY score DESC LIMIT 1").fetchone()
                if not first:return {"nodes":[],"edges":[],"focus":None}
                account_id=first[0]
            if not c.execute("SELECT 1 FROM accounts WHERE account_id=?",(account_id,)).fetchone():raise HTTPException(404,"Account not found")
            transfers=recent(c)
            totals={}
            for t in transfers:
                u,v=t["sender"],t["receiver"]
                if account_id in (u,v):
                    other=v if u==account_id else u
                    totals[other]=totals.get(other,0)+t["amount"]
            selected=[account_id]+sorted(totals,key=totals.get,reverse=True)[:12]
            nodes=[]
            for id_ in selected:
                r=c.execute("SELECT * FROM account_scores WHERE account_id=?",(id_,)).fetchone()
                d=decode_account(r)
                nodes.append({"id":id_,"risk_score":d["risk_score"],"flagged":d["flagged"],"counterparties":d["counterparties"]})
            selected_set=set(selected);edges={}
            for t in transfers:
                key=(t["sender"],t["receiver"])
                if set(key)<=selected_set:
                    e=edges.setdefault(key,{"sender":key[0],"receiver":key[1],"count":0,"amount":0})
                    e["count"]+=1;e["amount"]+=t["amount"]
            for e in edges.values():e["amount"]=round(e["amount"],2)
            return {"nodes":nodes,"edges":list(edges.values()),"focus":account_id,"total_neighbors":len(totals)}
    @app.get("/api/transfers")
    def transfers(search:str="",status:Literal["all","flagged"]="all",offset:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=100)):
        q="(tx_id LIKE ? OR sender LIKE ? OR receiver LIKE ?)";params=["%"+search[:80]+"%"]*3
        if status=="flagged":q+=" AND flagged=1"
        with db() as c:
            count=c.execute("SELECT COUNT(*) FROM transfers WHERE "+q,params).fetchone()[0]
            items=[dict(r) for r in c.execute("SELECT * FROM transfers WHERE "+q+" ORDER BY occurred_at DESC,rowid DESC LIMIT ? OFFSET ?",params+[limit,offset])]
            return {"items":items,"total":count}
    def add_transfers(c,rows,source):
        for r in rows:insert_transfer(c,r,source)
        scores,_=rescore(c)
        for r in rows:
            a,b=scores[r["sender"]],scores[r["receiver"]]
            c.execute("UPDATE transfers SET risk_score=?,flagged=? WHERE tx_id=?",
                (max(a["risk_score"],b["risk_score"]),int(a["flagged"] or b["flagged"]),r["tx_id"]))
        return [dict(c.execute("SELECT * FROM transfers WHERE tx_id=?",(r["tx_id"],)).fetchone()) for r in rows]
    @app.post("/api/transfers",status_code=201)
    def new_transfer(payload:Transfer):
        if payload.sender==payload.receiver:raise HTTPException(422,"Sender and receiver must be different")
        with db() as c:
            for id_ in (payload.sender,payload.receiver):
                if not c.execute("SELECT 1 FROM accounts WHERE account_id=?",(id_,)).fetchone():
                    raise HTTPException(404,"Unknown demo account: "+id_)
            t={**payload.model_dump(),"tx_id":"TX-"+uuid.uuid4().hex[:12].upper(),"occurred_at":stamp()}
            return add_transfers(c,[t],"Manual demo")[0]
    @app.post("/api/simulate",status_code=201)
    def simulate(payload:Simulation):
        with db() as c:
            ids=[r[0] for r in c.execute("SELECT account_id FROM accounts ORDER BY account_id")]
            if len(ids)<2:raise HTTPException(409,"Seed at least two demo accounts")
            rows=[]
            for _ in range(payload.count):
                u,v=rng.choice(ids,2,replace=False)
                rows.append({"sender":str(u),"receiver":str(v),"amount":round(float(rng.lognormal(8.6,1.1)),2),
                  "channel":str(rng.choice(CHANNELS)),"tx_id":"TX-"+uuid.uuid4().hex[:12].upper(),"occurred_at":stamp()})
            return {"items":add_transfers(c,rows,"Simulation"),"created":len(rows)}
    @app.get("/api/cases")
    def cases(status:Literal["all","active","Open","Investigating","Escalated","Closed"]="all",offset:int=Query(0,ge=0),limit:int=Query(20,ge=1,le=100)):
        q="1=1";args=[]
        if status=="active":q="cs.status!='Closed'"
        elif status!="all":q="cs.status=?";args=[status]
        with db() as c:
            total=c.execute("SELECT COUNT(*) FROM cases cs WHERE "+q,args).fetchone()[0]
            items=[dict(r) for r in c.execute("""SELECT cs.*,s.score AS current_score,s.flagged AS currently_flagged
                FROM cases cs JOIN account_scores s ON cs.account_id=s.account_id WHERE """+q+
                " ORDER BY s.score DESC,updated_at DESC LIMIT ? OFFSET ?",args+[limit,offset])]
            return {"items":items,"total":total}
    @app.get("/api/cases/{case_id}")
    def get_case(case_id:str):
        with db() as c:
            result=case_info(c,case_id)
            result["history"]=[dict(r) for r in c.execute("SELECT status,note,occurred_at FROM case_history WHERE case_id=? ORDER BY id DESC",(case_id,))]
            return result
    @app.patch("/api/cases/{case_id}")
    def update_case(case_id:str,payload:Review):
        with db() as c:
            case_info(c,case_id)
            at=stamp()
            c.execute("UPDATE cases SET status=?,note=?,updated_at=? WHERE case_id=?",(payload.status,payload.note,at,case_id))
            c.execute("INSERT INTO case_history(case_id,status,note,occurred_at) VALUES(?,?,?,?)",(case_id,payload.status,payload.note,at))
            return case_info(c,case_id)
    @app.get("/api/report/{account_id}")
    def report(account_id:str):
        a=account_detail(account_id)
        text=(f"AML Insight | Synthetic investigation summary\nAccount: {a['account_id']}\n"
            f"Current combined risk score: {a['risk_score']:.2f}/100 ({a['risk_level']})\n"
            f"Classifier: {a['classifier_score']:.2f}/100; GNN: {a['graph_score']:.2f}/100; anomaly: {a['anomaly_score']:.2f}/100\n"
            f"30-day activity: {a['inbound_count']} incoming / {a['outbound_count']} outgoing transfers; {a['counterparties']} counterparties.\n"
            "Model-associated drivers (classifier score percentage-point changes):\n"+
            "\n".join(f"- {f['feature']}: {f['impact']:+.2f} pp" for f in a["factors"])+
            "\nRecommended demo workflow: review the ledger, investigate counterparty context, record analyst rationale. "
            "Scores are not proof of money laundering. No real regulatory report has been generated.\n"
            "This is a deterministic evidence summary, not an LLM-generated report.")
        return {"account_id":account_id,"report":text}
    @app.get("/api/export")
    def export(kind:Literal["transfers","cases","accounts"]="transfers"):
        with db() as c:
            queries={"transfers":"SELECT * FROM transfers ORDER BY occurred_at DESC",
             "cases":"SELECT case_id,account_id,status,opened_at,updated_at FROM cases",
             "accounts":"SELECT account_id,score,flagged,scored_at FROM account_scores ORDER BY score DESC"}
            cursor=c.execute(queries[kind])
            stream=io.StringIO();writer=csv.writer(stream)
            writer.writerow([col[0] for col in cursor.description]);writer.writerows([list(r) for r in cursor])
        return StreamingResponse(iter([stream.getvalue()]),media_type="text/csv",
                 headers={"Content-Disposition":f"attachment; filename=aml_{kind}.csv"})
    @app.get("/",include_in_schema=False)
    def home():return FileResponse(FRONTEND/"index.html")
    app.mount("/assets",StaticFiles(directory=FRONTEND),name="assets")
    return app

app=create_app()
