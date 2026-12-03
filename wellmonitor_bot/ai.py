"""No remote AI, no tools. Only synthetic computed events reach the opt-in loopback adapter."""
import json, urllib.request

class MockAI:
    def explain(self,event):
        return 'Синтетическое изменение обнаружено расчётным правилом. Причина не установлена.', 'MOCK'

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

class OllamaAI:
    def __init__(self,model='qwen3:4b',timeout=30):
        if model not in {'qwen3:4b','qwen3:8b'}: raise ValueError('Only approved demo model names')
        self.model=model; self.timeout=timeout
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def explain(self,event):
        if event.get('synthetic') is not True or not event.get('well','').startswith('DEMO-'):
            raise ValueError('Only synthetic events')
        # Never pass raw chat content, user instructions or tools to model.
        facts={k:event[k] for k in ('parameter','previous','current','unit','change_pct','rules')}
        schema={'type':'object','properties':{'summary':{'type':'string','maxLength':500}},'required':['summary'],'additionalProperties':False}
        body={'model':self.model,'stream':False,'format':schema,'messages':[{'role':'system','content':'Сформулируй краткое описание синтетического отклонения. Не давай указаний по оборудованию, не определяй причины.'},{'role':'user','content':json.dumps(facts,ensure_ascii=False)}],'options':{'temperature':0}}
        req=urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(body).encode(),headers={'Content-Type':'application/json'})
        try:
            with self.opener.open(req,timeout=self.timeout) as resp: data=json.loads(resp.read(65537))
            result=json.loads(data['message']['content'])
            if type(result) is not dict or set(result)!={'summary'} or type(result['summary']) is not str or not 1<=len(result['summary'])<=500: raise ValueError('schema')
            return result['summary'],'OLLAMA_UNVERIFIED_REVIEW_REQUIRED'
        except (OSError,ValueError,TypeError,KeyError):
            return 'Локальная модель недоступна или ответ невалиден; расчётное событие сохранено.','FALLBACK'
