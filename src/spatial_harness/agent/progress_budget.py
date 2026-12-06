"""Bound model calls without treating tool traffic or previews as scene progress."""
import hashlib
import json
from langchain_core.callbacks import AsyncCallbackHandler

class ProgressBudgetExceeded(RuntimeError):
    pass

class ProgressBudget(AsyncCallbackHandler):
    raise_error=True

    def __init__(self,ws,emit=None,max_calls=40,max_idle=16):
        self.ws=ws;self.emit=emit;self.max_calls=max_calls;self.max_idle=max_idle
        self.calls=0;self.idle=0;self.seen=set();self.last_report=self.read_report()

    def read_report(self):
        p=self.ws.path('work/last-execution.json')
        return p.read_bytes() if p.exists() else b''

    def changed(self):
        raw=self.read_report()
        if raw==self.last_report:return False
        self.last_report=raw
        try:
            r=json.loads(raw)
            if not r.get('ok') or not any(r.get('changes',{}).values()):return False
            index=self.ws.path('work/scene-index.json')
            if not index.exists():return False
            sig=hashlib.sha256(index.read_bytes()).hexdigest()
            if sig in self.seen:return False
            self.seen.add(sig);return True
        except (ValueError,TypeError):return False

    async def on_chat_model_start(self,serialized,messages,**kwargs):
        if self.changed():self.idle=0
        reason=None
        if self.calls>=self.max_calls:reason=f'已达到本次模型调用预算（{self.max_calls} 次），停止继续消耗。'
        elif self.idle>=self.max_idle:reason=f'连续 {self.max_idle} 次模型调用没有产生新的有效对象修改，已停止重复尝试。'
        state={'model_calls':self.calls,'calls_without_edit':self.idle,'max_calls':self.max_calls,'max_calls_without_edit':self.max_idle,'stopped':bool(reason),'reason':reason,'note':'Object changes are execution progress, not proof of geometric improvement.'}
        self.ws.path('logs/progress-budget.json').write_text(json.dumps(state,ensure_ascii=False))
        if reason:
            if self.emit:self.emit({'stage':'stalled','message':reason})
            raise ProgressBudgetExceeded(reason)
        if self.idle==self.max_idle//2 and self.emit:
            self.emit({'stage':'progress_warning','message':'多轮调用尚未产生对象修改，正在限制继续探索的预算'})
        self.calls+=1;self.idle+=1
