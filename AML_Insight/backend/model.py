"""Random Forest, anomaly detector and a trainable two-layer graph convolutional network."""
import os
import numpy as np
from scipy.special import expit
from sklearn.ensemble import RandomForestClassifier, IsolationForest
from sklearn.preprocessing import StandardScaler
from sklearn.metrics import accuracy_score,balanced_accuracy_score,precision_score,recall_score,f1_score,average_precision_score,roc_auc_score,confusion_matrix
from threadpoolctl import threadpool_limits
from .features import graph_features
from .synthetic import read_cohort,FEATURE_NAMES

THRESHOLD=.65

class GraphNetwork:
    """Two graph-convolution layers with self loops, sparse aggregation and learned weights.
    Training is full-batch weighted binary cross-entropy with Adam; no test labels used.
    """
    def fit(self,x,a,y,epochs=160):
        rng=np.random.default_rng(212)
        w1=rng.normal(0,.16,(x.shape[1],24))
        b1=np.zeros(24)
        w2=rng.normal(0,.16,(24,1))
        b2=np.zeros(1)
        p=[w1,b1,w2,b2]
        m=[np.zeros_like(v) for v in p];v=[np.zeros_like(x) for x in p]
        ax=a@x
        weights=np.where(y==1, len(y)/(2*max(1,y.sum())),len(y)/(2*max(1,(y==0).sum())))
        y=y.reshape(-1,1)
        weights=weights.reshape(-1,1)
        for t in range(1,epochs+1):
            z=ax@w1+b1
            h=np.maximum(z,0)
            ah=a@h
            logit=ah@w2+b2
            dp=(expit(logit)-y)*weights/len(y)
            dz=(a.T@(dp@w2.T))*(z>0)
            grads=[ax.T@dz+.002*w1,dz.sum(axis=0),ah.T@dp+.002*w2,dp.sum(axis=0)]
            for i,(param,g) in enumerate(zip(p,grads)):
                m[i]=.9*m[i]+.1*g;v[i]=.999*v[i]+.001*g*g
                param-=.012*(m[i]/(1-.9**t))/(np.sqrt(v[i]/(1-.999**t))+1e-8)
        self.w1,self.b1,self.w2,self.b2=p
        return self
    def predict(self,x,a):
        return expit((a@np.maximum((a@x)@self.w1+self.b1,0))@self.w2+self.b2).ravel()

def metrics(name,score,y,threshold=THRESHOLD):
    pred=score>=threshold
    funcs={"accuracy":accuracy_score,"balanced_accuracy":balanced_accuracy_score,
           "precision":lambda a,b:precision_score(a,b,zero_division=0),
           "recall":lambda a,b:recall_score(a,b,zero_division=0),
           "f1":lambda a,b:f1_score(a,b,zero_division=0)}
    result={k:round(float(fn(y,pred)),4) for k,fn in funcs.items()}
    return {"name":name,**result,"pr_auc":round(float(average_precision_score(y,score)),4),
            "roc_auc":round(float(roc_auc_score(y,score)),4),"confusion_matrix":confusion_matrix(y,pred,labels=[0,1]).tolist()}

class AMLModel:
    def __init__(self,advanced=None):
        advanced=(os.getenv("AML_ADVANCED","0")=="1") if advanced is None else advanced
        self.advanced=advanced
        train_a,train_t=read_cohort("train");test_a,test_t=read_cohort("test")
        tx,ta,_=graph_features(train_a,train_t);vx,va,_=graph_features(test_a,test_t)
        ty=np.array([a["synthetic_label"] for a in train_a])
        vy=np.array([a["synthetic_label"] for a in test_a])
        self.scaler=StandardScaler().fit(tx)
        sx=self.scaler.transform(tx);sv=self.scaler.transform(vx)
        self.reference=np.median(tx[ty==0],axis=0)
        self.rf=RandomForestClassifier(n_estimators=180,max_depth=9,min_samples_leaf=5,class_weight="balanced",random_state=33,n_jobs=1)
        self.iso=IsolationForest(n_estimators=120,random_state=33,n_jobs=1)
        with threadpool_limits(limits=2):
            self.rf.fit(tx,ty)
            self.iso.fit(sx[ty==0])
            self.gnn=GraphNetwork().fit(sx,ta,ty)
            self.primary=self.rf
            self.classifier_name="Random Forest"
            if advanced:
                try:
                    from xgboost import XGBClassifier
                except ImportError as e:
                    raise RuntimeError("Install requirements-advanced.txt to use advanced mode") from e
                self.primary=XGBClassifier(n_estimators=150,max_depth=3,learning_rate=.05,random_state=33,
                    scale_pos_weight=float((ty==0).sum()/ty.sum()),n_jobs=1,eval_metric="logloss")
                self.primary.fit(tx,ty)
                self.classifier_name="XGBoost"
            values=-self.iso.score_samples(sx[ty==0])
            self.low,self.high=np.percentile(values,[5,99])
            test_primary=self.primary.predict_proba(vx)[:,1]
            test_gnn=self.gnn.predict(sv,va)
            test_anomaly=self.anomaly(sv)
        # fixed combination and thresholds, selected in advance, not tuned on test cohort
        combined=.65*test_primary+.35*test_gnn
        rows=[metrics("Random Forest",self.rf.predict_proba(vx)[:,1],vy),
              metrics("Graph Neural Network",test_gnn,vy),
              metrics("Isolation Forest (anomaly only)",test_anomaly,vy)]
        if advanced:rows.append(metrics("XGBoost",test_primary,vy))
        rows.append(metrics("Combined risk model",combined,vy))
        self.info={"dataset":"Independent artificial account networks", "train_accounts":len(ty),
                   "test_accounts":len(vy),"train_transactions":len(train_t),"test_transactions":len(test_t),
                   "test_prevalence":round(float(vy.mean()),4),"threshold":THRESHOLD,
                   "classifier":self.classifier_name,"advanced":advanced,
                   "metrics":rows,"explanation":"Classifier feature replacement relative to synthetic reference; not causal or SHAP."}

    def anomaly(self,x):
        v=-self.iso.score_samples(x)
        return np.clip((v-self.low)/max(.001,self.high-self.low),0,1)

    def predict_accounts(self,accounts,txs):
        x,a,detail=graph_features(accounts,txs)
        sx=self.scaler.transform(x)
        classifier=self.primary.predict_proba(x)[:,1]
        gnn=self.gnn.predict(sx,a)
        anomaly=self.anomaly(sx)
        score=.65*classifier+.35*gnn
        results=[]
        for i,account in enumerate(accounts):
            results.append({**account,**detail[i],"risk_score":round(100*float(score[i]),2),
                "classifier_score":round(100*float(classifier[i]),2),"graph_score":round(100*float(gnn[i]),2),
                "anomaly_score":round(100*float(anomaly[i]),2),"flagged":bool(score[i]>=THRESHOLD),
                "risk_level":"High" if score[i]>=.8 else "Elevated" if score[i]>=THRESHOLD else "Low",
                "classifier":self.classifier_name})
        return results,x

    def explain(self,x):
        x=np.asarray(x).reshape(1,-1)
        baseline=float(self.primary.predict_proba(x)[0,1])
        replacement=np.repeat(x,len(FEATURE_NAMES),axis=0)
        for i,ref in enumerate(self.reference):replacement[i,i]=ref
        delta=baseline-self.primary.predict_proba(replacement)[:,1]
        return [{"feature":name,"impact":round(float(value)*100,2)} for name,value in sorted(zip(FEATURE_NAMES,delta),key=lambda x:abs(x[1]),reverse=True)[:5]]
