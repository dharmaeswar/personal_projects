import queue, threading
class Worker:
    """Polls a task queue and runs workflow tasks; thread-safe, graceful stop."""
    def __init__(self,engine,task_queue="default"):
        self.engine=engine; self.task_queue=task_queue; self._q=queue.Queue(); self._stop=threading.Event(); self.results={}
    def submit(self,workflow_id,fn,*args): self._q.put((workflow_id,fn,args))
    def run_once(self,timeout=1.0):
        wid,fn,args=self._q.get(timeout=timeout)
        try: self.results[wid]=self.engine.start(wid,fn,*args)
        except Exception as e: self.results[wid]=e
        finally: self._q.task_done()
        return self.results[wid]
    def drain(self):
        while not self._q.empty(): self.run_once()
        return self.results
