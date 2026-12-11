import copy, threading
from .history import History
class NonDeterminismError(Exception): pass
class WorkflowFailed(Exception): pass
class _Run:
    def __init__(self,wid,seed=42):
        self.workflow_id=wid; self.seed=seed; self.history=History(); self.clock=0.0
        self.signals={}; self._id=0; self.replaying=False; self.cursor=0; self.patches=set()
        self.lock=threading.Lock()
    def next_id(self): self._id+=1; return self._id
class WorkflowEngine:
    """Event-sourced durable execution: record commands, replay to recover.
    On replay, activity/timer/side-effect results are read from history and
    the command sequence must match exactly, else NonDeterminismError."""
    def __init__(self): self.runs={}
    def start(self,workflow_id,fn,*args,seed=42):
        run=_Run(workflow_id,seed); self.runs[workflow_id]=run
        run.history.append("started",fn.__name__,{"args":list(args)})
        return self._drive(run,fn,args)
    def _drive(self,run,fn,args):
        from .context import WorkflowContext
        ctx=WorkflowContext(self,run)
        try:
            result=fn(ctx,*args)
        except (WorkflowFailed,NonDeterminismError):
            raise
        except Exception as e:
            run.history.append("failed",fn.__name__,{"error":str(e)}); raise WorkflowFailed(str(e)) from e
        if not run.replaying:
            run.history.append("completed",fn.__name__,{"result":result})
        return result
    def replay(self,workflow_id,fn,*args):
        """Re-execute against recorded history; returns result without re-running activities."""
        run=self.runs[workflow_id]; saved=copy.deepcopy(run.history)
        run.replaying=True; run.cursor=0; run.clock=0.0; run._id=0
        try:
            result=self._drive(run,fn,args)
        finally:
            run.replaying=False; run.history=saved
        return result
    def signal(self,workflow_id,name,payload):
        run=self.runs[workflow_id]; run.signals[name]=payload
        run.history.append("signal",name,{"payload":payload})
    def _check_replay(self,run,kind,name):
        cmds=[e for e in run.history.events if e.kind in ("activity","timer","signal_wait","side_effect")]
        if run.cursor>=len(cmds):
            raise NonDeterminismError(f"new command {kind}:{name} not in history at {run.cursor}")
        e=cmds[run.cursor]; run.cursor+=1
        if (e.kind,e.name)!=(kind,name):
            raise NonDeterminismError(f"expected {e.kind}:{e.name}, got {kind}:{name}")
        return e
    def _execute_activity(self,run,fn,args,retries):
        if run.replaying:
            e=self._check_replay(run,"activity",fn.__name__)
            if "error" in e.payload: raise WorkflowFailed(e.payload["error"])
            return e.payload["result"]
        last=None
        for attempt in range(retries+1):
            try:
                result=fn(*args)
                run.history.append("activity",fn.__name__,{"args":list(args),"result":result,"attempts":attempt+1})
                return result
            except Exception as e: last=e
        run.history.append("activity",fn.__name__,{"args":list(args),"error":str(last),"attempts":retries+1})
        raise WorkflowFailed(f"activity {fn.__name__} failed: {last}")
    def _timer(self,run,seconds):
        if seconds<0: raise ValueError("timer must be >= 0")
        if run.replaying:
            e=self._check_replay(run,"timer","sleep"); run.clock+=e.payload["seconds"]; return run.clock
        run.clock+=seconds; run.history.append("timer","sleep",{"seconds":seconds,"fires_at":run.clock}); return run.clock
    def _side_effect(self,run,name,fn):
        if run.replaying:
            return self._check_replay(run,"side_effect",name).payload["result"]
        result=fn(); run.history.append("side_effect",name,{"result":result}); return result
    def _wait_signal(self,run,name):
        if run.replaying:
            return self._check_replay(run,"signal_wait",name).payload["payload"]
        if name not in run.signals: raise WorkflowFailed(f"signal {name} not received")
        payload=run.signals[name]; run.history.append("signal_wait",name,{"payload":payload}); return payload
    def _patched(self,run,change_id):
        # Versioning: first run records patch; replay of old history without it returns False.
        if run.replaying:
            return any(e.kind=="patch" and e.name==change_id for e in run.history.events)
        if change_id not in run.patches:
            run.patches.add(change_id); run.history.append("patch",change_id,{})
        return True
