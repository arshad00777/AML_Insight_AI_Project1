"""Standalone evaluation, no database or server required."""
import argparse,json
from .model import AMLModel
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--advanced",action="store_true")
    args=p.parse_args()
    print(json.dumps(AMLModel(advanced=args.advanced).info,indent=2))
