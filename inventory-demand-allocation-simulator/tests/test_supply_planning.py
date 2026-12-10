from inventory_ds.supply_planning import Order, StockCount, otif, backlog, inventory_accuracy, allocation_escalations, data_cleansing_alerts, kpi_dashboard
O=[Order("1","A","US",10,10,5,5),Order("2","A","US",10,10,5,7),Order("3","B","US",10,6,5,5),
   Order("4","B","US",10,0,1,None,allocated=False),Order("5","C","US",4,0,20,None)]
C=[StockCount("A","US",100,100),StockCount("B","US",50,44),StockCount("C","US",20,25)]
def test_otif():
    r=otif(O); assert r["orders"]==3 and abs(r["otif_rate"]-1/3)<1e-9 and r["miss_reasons"]=={"late":1,"short":1}
def test_otif_empty(): assert otif([])["otif_rate"]==0.0
def test_backlog():
    r=backlog(O,today=10); assert r["open_orders"]==2 and r["backlog_units"]==14 and r["aging"]["<=14d"]==1
def test_accuracy():
    r=inventory_accuracy(C); assert r["skus"]==3 and abs(r["accuracy_rate"]-1/3)<1e-9 and r["worst"][0]["sku"]=="B"
def test_escalations():
    e=allocation_escalations(O,today=10); assert [x["order_id"] for x in e]==["4"] and e[0]["reason"]=="unallocated"
def test_alerts():
    bad=[Order("1","", "US",0,5,1,1),Order("1","A","US",5,5,1,1)]
    a=data_cleansing_alerts(bad,[StockCount("A","US",-1,0)]); assert len(a)>=4
def test_dashboard_keys():
    d=kpi_dashboard(O,C,today=10); assert set(d)=={"otif","backlog","inventory_accuracy","escalations","data_alerts"}
