"""Synthetic accounts and transaction networks. No real identities or payment data."""
import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CHANNELS = ("UPI", "Bank transfer", "Card", "Wallet")
ACCOUNT_FIELDS = ["account_id", "customer_type", "age_days", "kyc_status", "synthetic_label"]
TX_FIELDS = ["tx_id", "sender", "receiver", "amount", "channel", "occurred_at"]
FEATURE_NAMES = ["Inbound transactions", "Outbound transactions", "Incoming value",
                 "Outgoing value", "Distinct counterparties", "Reciprocal connections",
                 "Mean neighbor activity", "Account age", "KYC incomplete", "Business account"]


def make_network(n, seed, prefix, start=None, days=30):
    """Generate fictional graph cohorts; label is a noisy simulation target, not evidence."""
    rng = np.random.default_rng(seed)
    start = start or datetime(2025, 1, 1, tzinfo=timezone.utc)
    ids = [f"{prefix}-{i+1:04d}" for i in range(n)]
    latent = rng.random(n) < .14
    labels = np.where(rng.random(n) < .09, ~latent, latent).astype(int)
    accounts = [{"account_id": ids[i],
        "customer_type": "Business" if rng.random() < .23 else "Individual",
        "age_days": int(rng.integers(7, 1900)),
        "kyc_status": "Review required" if rng.random() < (.36 if latent[i] else .08) else "Verified",
        "synthetic_label": int(labels[i])} for i in range(n)]
    txs = []
    # Heterogeneous synthetic populations. The data are not a representation of actual AML methods.
    popularity = rng.lognormal(0, .6, n) * np.where(latent, 1.4, 1)
    candidates = np.arange(n)
    for sender in range(n):
        count = int(rng.poisson(11 if latent[sender] else 5)) + 1
        for _ in range(count):
            weights = popularity * np.where(latent == latent[sender], 1.8, 1.0)
            weights[sender] = 0
            receiver = int(rng.choice(candidates, p=weights / weights.sum()))
            amount = float(np.clip(rng.lognormal(8.5 + .55*latent[sender], 1.15), 20, 800000))
            time = start + timedelta(seconds=int(rng.integers(0, int(days*86400))))
            txs.append({"tx_id": f"{prefix}-TX-{len(txs)+1:06d}", "sender":ids[sender],
                        "receiver":ids[receiver], "amount":round(amount,2),
                        "channel":str(rng.choice(CHANNELS)), "occurred_at":time.isoformat(timespec="seconds")})
    txs.sort(key=lambda r:r["occurred_at"])
    return accounts, txs


def write_training():
    out = ROOT / "data"
    out.mkdir(exist_ok=True)
    # Independent networks: no account or edge is shared across train and test.
    for name,n,seed in (("train",600,732),("test",250,948)):
        accounts, txs = make_network(n, seed, name.upper())
        for kind, rows, fields in (("accounts",accounts,ACCOUNT_FIELDS),("transactions",txs,TX_FIELDS)):
            with (out / f"{name}_{kind}.csv").open("w",encoding="utf-8",newline="") as handle:
                writer=csv.DictWriter(handle,fieldnames=fields)
                writer.writeheader();writer.writerows(rows)


def read_cohort(name):
    out=ROOT / "data"
    paths=[out/f"{name}_accounts.csv",out/f"{name}_transactions.csv"]
    if not all(p.exists() for p in paths):
        write_training()
    with paths[0].open(encoding="utf-8",newline="") as f:
        accounts=list(csv.DictReader(f))
    with paths[1].open(encoding="utf-8",newline="") as f:
        txs=list(csv.DictReader(f))
    for a in accounts:
        a["age_days"]=int(a["age_days"])
        a["synthetic_label"]=int(a["synthetic_label"])
    for t in txs:
        t["amount"]=float(t["amount"])
    return accounts,txs


if __name__=="__main__":
    write_training()
    print("Generated independent synthetic training and test cohorts.")
