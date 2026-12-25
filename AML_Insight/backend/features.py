"""Construct feature matrix and normalized message-passing graph from account/transfer records."""
import numpy as np
from scipy import sparse

def graph_features(accounts, txs):
    ids=[a["account_id"] for a in accounts]
    index={id_:i for i,id_ in enumerate(ids)}
    n=len(ids)
    if not n:
        raise ValueError("No accounts")
    inbound=np.zeros(n); outbound=np.zeros(n)
    in_value=np.zeros(n); out_value=np.zeros(n)
    rows=[];cols=[]
    for t in txs:
        u=index.get(t["sender"]);v=index.get(t["receiver"])
        if u is None or v is None or u==v:
            continue
        inbound[v]+=1;outbound[u]+=1
        in_value[v]+=float(t["amount"]);out_value[u]+=float(t["amount"])
        rows.append(u);cols.append(v)
    directed=sparse.csr_matrix((np.ones(len(rows)),(rows,cols)),shape=(n,n))
    directed.data[:]=1
    undirected=directed.maximum(directed.T)
    degree=np.asarray(undirected.sum(axis=1)).ravel()
    reciprocal=np.asarray(directed.multiply(directed.T).sum(axis=1)).ravel()
    mean_activity=np.asarray(undirected@(inbound+outbound)).ravel()/np.maximum(1,degree)
    x=np.column_stack([np.log1p(inbound),np.log1p(outbound),np.log1p(in_value),np.log1p(out_value),
            np.log1p(degree),np.log1p(reciprocal),np.log1p(mean_activity),
            np.log1p([a["age_days"] for a in accounts]),
            [a["kyc_status"]!="Verified" for a in accounts],
            [a["customer_type"]=="Business" for a in accounts]]).astype(float)
    with_self=undirected+sparse.eye(n,format="csr")
    d=np.asarray(with_self.sum(axis=1)).ravel()
    normal=sparse.diags(1/np.sqrt(d))
    adj=(normal@with_self@normal).tocsr()
    details=[{"account_id":id_,"inbound_count":int(inbound[i]),"outbound_count":int(outbound[i]),
             "inbound_value":round(float(in_value[i]),2),"outbound_value":round(float(out_value[i]),2),
             "counterparties":int(degree[i]),"reciprocal_links":int(reciprocal[i])}
            for i,id_ in enumerate(ids)]
    return x,adj,details
