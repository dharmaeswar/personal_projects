import json, hashlib
from dataclasses import dataclass, field, asdict
@dataclass
class Event:
    seq:int; kind:str; name:str; payload:dict=field(default_factory=dict)
    def to_dict(self): return asdict(self)
class History:
    def __init__(self): self.events=[]
    def append(self,kind,name,payload=None):
        e=Event(len(self.events),kind,name,payload or {}); self.events.append(e); return e
    def commands(self): return [(e.kind,e.name) for e in self.events if e.kind in ("activity","timer","signal_wait","side_effect")]
    def digest(self): return hashlib.sha256(json.dumps([e.to_dict() for e in self.events],sort_keys=True).encode()).hexdigest()
    def to_json(self): return json.dumps([e.to_dict() for e in self.events],indent=2,sort_keys=True)
    @classmethod
    def from_json(cls,s):
        h=cls(); h.events=[Event(**d) for d in json.loads(s)]; return h
