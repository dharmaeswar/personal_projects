from durable_sdk import WorkflowEngine, activity, workflow
calls={"charge":0}
@activity
def charge(amount): calls["charge"]+=1; return f"charged-{amount}"
@workflow
def order(ctx,amount):
    receipt=ctx.execute_activity(charge,amount)
    ctx.sleep(60)
    token=ctx.side_effect("token",lambda:"tok-1")
    return {"receipt":receipt,"at":ctx.now(),"token":token,"rand":round(ctx.random(),4)}
if __name__=="__main__":
    e=WorkflowEngine(); print(e.start("order-1",order,99))
    print("replay:",e.replay("order-1",order,99),"activity calls:",calls["charge"])
    print(e.runs["order-1"].history.to_json())
