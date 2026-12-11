import argparse, json
from .nondet import check_source
def main(argv=None):
    p=argparse.ArgumentParser(prog="durable-sdk",description="Durable workflow SDK tools")
    sub=p.add_subparsers(dest="cmd",required=True)
    c=sub.add_parser("check",help="lint workflow source for non-determinism"); c.add_argument("path")
    a=p.parse_args(argv)
    if a.cmd=="check":
        findings=check_source(open(a.path).read()); print(json.dumps(findings,indent=2)); return 1 if findings else 0
if __name__=="__main__": raise SystemExit(main())
