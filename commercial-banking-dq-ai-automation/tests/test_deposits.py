from cb_dq_ai.deposits import *
ROWS=[{'segment':'retail','balance':100,'inflow':20,'outflow':5},{'segment':'retail','balance':50,'inflow':10,'outflow':15},{'segment':'business','balance':200,'inflow':30,'outflow':10}]
def test_seg(): assert segment_balances(ROWS)=={'retail':150,'business':200}
def test_flow(): assert net_flow(ROWS)==30
def test_rec(): assert reconcile(100,100.005)
def test_rec_fail(): assert not reconcile(100,101)
def test_attr(): assert attrition_rate(100,90)==0.1
def test_growth(): assert growth_rate(100,110)==0.1
def test_zero(): assert growth_rate(0,10)==0
def test_themes(): assert top_themes(['fees fees service','fees service'],1)==[('fees',3)]
def test_dash(): assert dashboard(ROWS)['total_balance']==350
def test_gov(): assert governance_check('balance','owner','definition')
