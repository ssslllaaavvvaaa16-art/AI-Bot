import json, tempfile, unittest, zipfile
from datetime import date
from pathlib import Path
from email import policy
from email.parser import BytesParser
from unittest.mock import patch, MagicMock
from wellmonitor_bot.core import Message,Store,parse,window,detect,export_report
from wellmonitor_bot.ai import MockAI,OllamaAI

class Tests(unittest.TestCase):
 def setUp(self):
    self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.p=Path(self.tmp.name)
    self.s=Store(self.p/'data.db'); self.addCleanup(self.s.close)
    self.fixture=[Message(**m) for m in json.loads(Path('demo/messages.json').read_text(encoding='utf-8'))]
 def test_ingest_idempotent(self):
    self.assertTrue(self.s.ingest(self.fixture[0])); self.assertFalse(self.s.ingest(self.fixture[0]))
 def test_conflict(self):
    m=self.fixture[0]; self.s.ingest(m)
    with self.assertRaises(ValueError): self.s.ingest(Message(m.chat_id,m.mid,m.timestamp,m.text+'!',m.author))
 def test_reject_real(self):
    with self.assertRaises(ValueError): self.s.ingest(Message('real','demo-1','2026-12-02T00:00:00+05:00','x','x'))
 def test_reject_naive_time(self):
    with self.assertRaises(ValueError): self.s.ingest(Message('demo-phase-3','demo-1','2026-12-02T00:00:00','x','x'))
 def test_normalization(self):
    obs,issues=parse(self.fixture[6]); self.assertFalse(issues); self.assertEqual(obs[0]['value'],'15.0')
 def test_bad_line(self): self.assertTrue(parse(self.fixture[7])[1])
 def test_ambiguous(self):
    m=self.fixture[0]; self.assertFalse(parse(Message(m.chat_id,m.mid,m.timestamp,m.text+'\nСкважина DEMO-002',m.author))[0])
 def test_duplicate_parameter(self):
    m=self.fixture[0]; self.assertFalse(parse(Message(m.chat_id,m.mid,m.timestamp,m.text+'\nРбуф = 21 МПа',m.author))[0])
 def test_units(self):
    m=self.fixture[0]; self.assertFalse(parse(Message(m.chat_id,m.mid,m.timestamp,m.text.replace('МПа','л'),m.author))[0])
 def test_window(self): self.assertEqual(window(date(2026,12,3)),('2026-12-01T21:00:00+00:00','2026-12-02T21:00:00+00:00'))
 def test_report(self):
    for m in self.fixture:self.s.ingest(m)
    p=export_report(self.s,date(2026,12,3),self.p/'report',MockAI()); self.assertEqual(len(p['messages']),4); self.assertEqual(len(p['alerts']),1); self.assertEqual(len(p['reviews']),1); self.assertEqual(p['alerts'][0]['change_pct'],'-21.18'); self.assertEqual(p['alerts'][0]['source_mid'],'demo-5'); self.assertIn('DEMO_ROLLING_MAD',p['alerts'][0]['rules']); self.assertEqual(p['alerts'][0]['ai_status'],'MOCK')
    mail=BytesParser(policy=policy.default).parsebytes((self.p/'report'/'report.eml').read_bytes()); self.assertEqual(mail['To'],'recipient@example.invalid'); self.assertEqual(next(mail.iter_attachments()).get_filename(),'archive.zip')
    with zipfile.ZipFile(self.p/'report'/'archive.zip') as z:self.assertIsNone(z.testzip())
 def test_ollama_valid_mock_http(self):
    ai=OllamaAI(); event={'synthetic':True,'well':'DEMO-1','parameter':'Рбуф','previous':'20','current':'16','unit':'MPa','change_pct':'-20','rules':['DEMO']}
    resp=MagicMock(); resp.__enter__.return_value.read.return_value=json.dumps({'message':{'content':json.dumps({'summary':'Тест'})}}).encode()
    with patch.object(ai.opener,'open',return_value=resp) as call:
        self.assertEqual(ai.explain(event),('Тест','OLLAMA_UNVERIFIED_REVIEW_REQUIRED')); self.assertEqual(call.call_args.args[0].full_url,'http://127.0.0.1:11434/api/chat')
 def test_ollama_fallback(self):
    ai=OllamaAI(); event={'synthetic':True,'well':'DEMO-1','parameter':'Рбуф','previous':'20','current':'16','unit':'MPa','change_pct':'-20','rules':['DEMO']}
    with patch.object(ai.opener,'open',side_effect=OSError): self.assertEqual(ai.explain(event)[1],'FALLBACK')
 def test_ollama_reject_real(self):
    with self.assertRaises(ValueError): OllamaAI().explain({'synthetic':False})
 def test_same_timestamp_skipped(self):
    for m in self.fixture:self.s.ingest(m)
    m=self.fixture[5]; self.s.ingest(Message(m.chat_id,'demo-conflict-time',m.timestamp,m.text.replace('16 МПа','17 МПа'),m.author))
    start,end=window(date(2026,12,3)); self.assertEqual(detect(self.s.observations(end),start,end),[])
 def test_model_allowlist(self):
    with self.assertRaises(ValueError): OllamaAI('cloud-model')
if __name__=='__main__':unittest.main()
