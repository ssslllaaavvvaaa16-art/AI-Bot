from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, date, time, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from statistics import median
from collections import Counter
from email.message import EmailMessage
import json, re, sqlite3, hashlib, zipfile

# Fixed UTC+5 for the synthetic report dates; production uses IANA tzdata.
TZ = timezone(timedelta(hours=5), 'Asia/Yekaterinburg-demo')
ALLOWED = frozenset({'demo-phase-3', 'demo-phase-4', 'demo-phase-5'})
WELL = re.compile(r'^Скважина\s+(DEMO-\d+)\s*$', re.M)
PAD = re.compile(r'^КП\s+(DEMO-\w+)\s*$', re.M)
LINE = re.compile(r'^(Рбуф|Рзаб|Рлин|Рзатр|Тлин|Тзаб|Метанол|Ингибитор|Остаток БДР)\s*=\s*([+-]?\d+(?:[.,]\d+)?)\s*(МПа|бар|кгс/см²|°C|°С|л/ч|л)\s*$', re.M)
PRESSURE = {'МПа':Decimal(1),'бар':Decimal('0.1'),'кгс/см²':Decimal('0.0980665')}
FIELDS = {'Рбуф':'MPa','Рзаб':'MPa','Рлин':'MPa','Рзатр':'MPa','Тлин':'C','Тзаб':'C','Метанол':'L/h','Ингибитор':'L/h','Остаток БДР':'L'}

@dataclass(frozen=True)
class Message:
    chat_id: str
    mid: str
    timestamp: str
    text: str
    author: str
    synthetic: bool = True
    def utc(self):
        dt = datetime.fromisoformat(self.timestamp)
        if dt.tzinfo is None: raise ValueError('timestamp needs offset')
        return dt.astimezone(timezone.utc).isoformat()
    def validate(self):
        if self.synthetic is not True or self.chat_id not in ALLOWED or not self.mid.startswith('demo-'):
            raise ValueError('Only allowlisted synthetic messages')
        self.utc()


def parse(m: Message):
    m.validate()
    wells, pads = WELL.findall(m.text), PAD.findall(m.text)
    if len(wells) != 1 or len(pads) != 1:
        return [], ['ambiguous or missing well/pad']
    seen, obs, problems = set(), [], []
    for key, raw, unit in LINE.findall(m.text):
        if key in seen:
            problems.append(f'duplicate {key}'); continue
        seen.add(key)
        val = Decimal(raw.replace(',', '.'))
        if key.startswith('Р') and unit in PRESSURE: norm = val * PRESSURE[unit]
        elif key.startswith('Т') and unit in {'°C','°С'}: norm = val
        elif key in {'Метанол','Ингибитор'} and unit == 'л/ч': norm = val
        elif key == 'Остаток БДР' and unit == 'л': norm = val
        else: problems.append(f'incompatible unit {key}'); continue
        if not key.startswith('Т') and norm < 0: problems.append(f'negative {key}'); continue
        obs.append(dict(pad=pads[0],well=wells[0],parameter=key,raw=raw,raw_unit=unit,value=str(norm),unit=FIELDS[key]))
    if not obs: problems.append('no recognized measurements')
    # Conservative: malformed or ambiguous reports are not eligible for alerts.
    candidates = [s for s in m.text.splitlines() if '=' in s and s.split('=')[0].strip() in FIELDS]
    if len(candidates) != len(LINE.findall(m.text)): problems.append('unparsed measurement line')
    return ([], problems) if problems else (obs, [])

class Store:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
        CREATE TABLE IF NOT EXISTS messages(chat_id TEXT, mid TEXT, ts TEXT NOT NULL, raw TEXT NOT NULL, PRIMARY KEY(chat_id,mid));
        CREATE TABLE IF NOT EXISTS observations(chat_id TEXT,mid TEXT,ts TEXT,pad TEXT,well TEXT,parameter TEXT,raw TEXT,raw_unit TEXT,value TEXT,unit TEXT,PRIMARY KEY(chat_id,mid,parameter),FOREIGN KEY(chat_id,mid) REFERENCES messages(chat_id,mid));
        CREATE TABLE IF NOT EXISTS review(chat_id TEXT,mid TEXT,reason TEXT,PRIMARY KEY(chat_id,mid));
        ''')
    def close(self): self.db.close()
    def ingest(self,m):
        m.validate(); raw=json.dumps(asdict(m),ensure_ascii=False,sort_keys=True)
        obs, issues=parse(m)
        with self.db:
            old=self.db.execute('SELECT raw FROM messages WHERE chat_id=? AND mid=?',(m.chat_id,m.mid)).fetchone()
            if old:
                if old['raw']!=raw: raise ValueError('conflicting duplicate; revision handling deferred')
                return False
            self.db.execute('INSERT INTO messages VALUES(?,?,?,?)',(m.chat_id,m.mid,m.utc(),raw))
            for o in obs:
                self.db.execute('INSERT INTO observations VALUES(?,?,?,?,?,?,?,?,?,?)',(m.chat_id,m.mid,m.utc(),*[o[k] for k in ('pad','well','parameter','raw','raw_unit','value','unit')]))
            if issues: self.db.execute('INSERT INTO review VALUES(?,?,?)',(m.chat_id,m.mid,'; '.join(issues)))
        return True
    def messages(self,start,end):
        return [json.loads(r['raw']) for r in self.db.execute('SELECT raw FROM messages WHERE ts>=? AND ts<? ORDER BY ts,chat_id,mid',(start,end))]
    def observations(self,end):
        return [dict(r) for r in self.db.execute('SELECT * FROM observations WHERE ts<? ORDER BY ts,chat_id,mid,parameter',(end,))]
    def reviews(self,start,end):
        return [dict(r) for r in self.db.execute('SELECT review.* FROM review JOIN messages USING(chat_id,mid) WHERE ts>=? AND ts<? ORDER BY ts,chat_id,mid',(start,end))]


def window(day: date):
    end=datetime.combine(day,time(2),TZ)
    start=end-timedelta(days=1)
    return tuple(x.astimezone(timezone.utc).isoformat() for x in (start,end))


def detect(rows,start,end,threshold=Decimal('10'),mad_multiplier=Decimal('6')):
    """DEMO thresholds only. Never production alarms. Rolling median/MAD requires 5 prior distinct times."""
    hist, alerts = {}, []
    rows = sorted(rows,key=lambda r:(r['ts'],r['chat_id'],r['mid'],r['parameter']))
    counts=Counter((r['chat_id'],r['pad'],r['well'],r['parameter'],r['unit'],r['ts']) for r in rows)
    for r in rows:
        key=(r['chat_id'],r['pad'],r['well'],r['parameter'],r['unit'])
        if counts[(*key,r['ts'])] != 1: continue
        prior=hist.setdefault(key,[]); val=Decimal(r['value']); reasons=[]
        # Same-timestamp readings are ambiguous for chronological comparison.
        previous=[p for p in prior if p['ts']<r['ts']]
        if start<=r['ts']<end and previous and r['unit']=='MPa':
            p=previous[-1]; prev=Decimal(p['value']); change=(val-prev)/abs(prev)*100 if prev else None
            if change is not None and abs(change)>=threshold: reasons.append('DEMO_ABS_PERCENT_CHANGE')
            distinct={p['ts']:Decimal(p['value']) for p in previous}
            vals=list(distinct.values())[-5:]
            if len(vals)==5:
                med=median(vals); mad=median([abs(x-med) for x in vals])
                if mad>0 and abs(val-med)>mad_multiplier*mad: reasons.append('DEMO_ROLLING_MAD')
            if reasons:
                alerts.append(dict(synthetic=True,status='REVIEW_REQUIRED',chat_id=r['chat_id'],pad=r['pad'],well=r['well'],parameter=r['parameter'],unit=r['unit'],previous=str(prev),current=str(val),change_pct=str(round(change,2)) if change is not None else None,rules=reasons,source_mid=r['mid'],previous_mid=p['mid'],timestamp=r['ts']))
        prior.append(r)
    return alerts


def export_report(store,day,out,provider):
    start,end=window(day); out=Path(out); out.mkdir(parents=True,exist_ok=True)
    messages=store.messages(start,end); obs=store.observations(end); alerts=detect(obs,start,end)
    for a in alerts:
        a['comment'],a['ai_status']=provider.explain(a)
    payload={'schema_version':'0.1','synthetic':True,'coverage':'SYNTHETIC_ONLY_NOT_MAX_VERIFIED','window_utc':[start,end],'messages':messages,'observations':[o for o in obs if start<=o['ts']<end],'reviews':store.reviews(start,end),'alerts':alerts}
    files={'archive.json':json.dumps(payload,ensure_ascii=False,indent=2),'archive.txt':'СИНТЕТИЧЕСКИЕ ДАННЫЕ\n'+'\n\n'.join(f"{m['timestamp']} | {m['chat_id']} | {m['mid']} | {m['author']}\n{m['text']}" for m in messages),'alerts.json':json.dumps(alerts,ensure_ascii=False,indent=2)}
    for chat in sorted(ALLOWED): files[f'{chat}.json']=json.dumps([m for m in messages if m['chat_id']==chat],ensure_ascii=False,indent=2)
    for name,value in files.items(): (out/name).write_text(value,encoding='utf-8')
    with zipfile.ZipFile(out/'archive.zip','w',zipfile.ZIP_DEFLATED) as z:
        for name,value in files.items():
            info=zipfile.ZipInfo(name); info.compress_type=zipfile.ZIP_DEFLATED; z.writestr(info,value.encode())
    mail=EmailMessage(); mail['Subject']=f'[DEMO] WellMonitor {day}'; mail['From']='demo@example.invalid'; mail['To']='recipient@example.invalid'; mail['Message-ID']=f'<wellmonitor-demo-{day}@example.invalid>'
    mail.set_content(f'СИНТЕТИЧЕСКИЙ ОТЧЁТ. Сообщений: {len(messages)}. Отклонений: {len(alerts)}. Не отправлять.')
    mail.add_attachment((out/'archive.zip').read_bytes(),maintype='application',subtype='zip',filename='archive.zip')
    (out/'report.eml').write_bytes(mail.as_bytes())
    manifest={name:hashlib.sha256((out/name).read_bytes()).hexdigest() for name in sorted([*files,'archive.zip','report.eml'])}
    (out/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    return payload
