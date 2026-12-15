"""Partner integrations platform core (synthetic, in-memory).

Models self-service OAuth app registration, delegated access with scopes,
rate limiting, abuse protection, and an audit trail for partner/AI-client
activity — the backend semantics behind a partner-facing API platform.
No real credentials, tokens are opaque synthetic ids.
"""
from __future__ import annotations
import hashlib, time
from dataclasses import dataclass, field

ALLOWED_SCOPES = {"atlas:read", "atlas:write", "clusters:list", "billing:read"}

@dataclass
class OAuthApp:
    app_id: str; partner: str; name: str; redirect_uris: list
    scopes: set; active: bool = True

@dataclass
class Grant:
    user: str; app_id: str; scopes: set; expires_at: float

class PartnerPlatform:
    def __init__(self, rate_limit=5, window=60):
        self.apps={}; self.grants={}; self.audit=[]; self.calls={}
        self.rate_limit=rate_limit; self.window=window; self._n=0
    def _log(self, actor, action, ok, detail=""):
        self.audit.append({"actor":actor,"action":action,"ok":ok,"detail":detail})
    def register_app(self, partner, name, redirect_uris, scopes):
        bad=set(scopes)-ALLOWED_SCOPES
        if bad: raise ValueError(f"unknown scopes: {sorted(bad)}")
        if not redirect_uris or any(not u.startswith("https://") for u in redirect_uris):
            raise ValueError("redirect URIs must be https")
        self._n+=1; app_id=f"app_{self._n}"
        self.apps[app_id]=OAuthApp(app_id,partner,name,list(redirect_uris),set(scopes))
        self._log(partner,"register_app",True,app_id); return app_id
    def authorize(self, user, app_id, scopes, ttl=3600, now=None):
        now=time.time() if now is None else now
        app=self.apps.get(app_id)
        if not app or not app.active: raise ValueError("unknown or inactive app")
        if not set(scopes)<=app.scopes: raise ValueError("scope exceeds app registration")
        token=hashlib.sha256(f"{user}:{app_id}:{now}".encode()).hexdigest()[:24]
        self.grants[token]=Grant(user,app_id,set(scopes),now+ttl)
        self._log(user,"authorize",True,app_id); return token
    def call_api(self, token, scope, now=None):
        now=time.time() if now is None else now
        g=self.grants.get(token)
        if not g or g.expires_at<now:
            self._log("?","call_api",False,"expired/unknown token"); return {"ok":False,"error":"invalid_token"}
        if scope not in g.scopes:
            self._log(g.user,"call_api",False,f"missing {scope}"); return {"ok":False,"error":"insufficient_scope"}
        hist=[t for t in self.calls.get(g.app_id,[]) if now-t<self.window]
        if len(hist)>=self.rate_limit:
            self._log(g.user,"call_api",False,"rate_limited"); return {"ok":False,"error":"rate_limited"}
        hist.append(now); self.calls[g.app_id]=hist
        self._log(g.user,"call_api",True,scope)
        return {"ok":True,"user":g.user,"app_id":g.app_id,"scope":scope}
    def revoke(self, app_id):
        if app_id in self.apps: self.apps[app_id].active=False
        self.grants={t:g for t,g in self.grants.items() if g.app_id!=app_id}
        self._log("admin","revoke",True,app_id)
    def audit_trail(self, actor=None):
        return [a for a in self.audit if actor is None or a["actor"]==actor]
