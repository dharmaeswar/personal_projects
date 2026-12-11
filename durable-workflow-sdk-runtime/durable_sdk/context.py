import random
_REGISTRY={}
def workflow(fn): _REGISTRY[fn.__name__]=fn; fn._is_workflow=True; return fn
def activity(fn): fn._is_activity=True; return fn
class WorkflowContext:
    """Deterministic context: time/random/side-effects come from history on replay."""
    def __init__(self,engine,run):
        self._engine=engine; self._run=run; self._rng=random.Random(run.seed)
    def now(self): return self._run.clock
    def random(self): return self._rng.random()
    def uuid(self): return f"{self._run.workflow_id}-{self._run.next_id()}"
    def execute_activity(self,fn,*args,retries=2):
        return self._engine._execute_activity(self._run,fn,args,retries)
    def sleep(self,seconds):
        return self._engine._timer(self._run,seconds)
    def side_effect(self,name,fn):
        return self._engine._side_effect(self._run,name,fn)
    def wait_signal(self,name):
        return self._engine._wait_signal(self._run,name)
    def patched(self,change_id):
        return self._engine._patched(self._run,change_id)
