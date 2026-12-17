from src.elt_transform import transform,reconcile
def test_clean():
 c,b=transform([{"id":1,"amount":10,"region":"ny"}]); assert c[0]["region"]=="NY" and not b
def test_bad_dup():
 c,b=transform([{"id":1,"amount":1},{"id":1,"amount":2},{"amount":3}]); assert len(c)==1 and len(b)==2
def test_reconcile():
 assert reconcile([{"amount":10}],[{"amount":10}])==0
