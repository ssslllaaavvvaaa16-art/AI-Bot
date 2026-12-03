import argparse,json
from datetime import date
from pathlib import Path
from .core import Message,Store,export_report
from .ai import MockAI,OllamaAI

def main():
    ap=argparse.ArgumentParser(description='Synthetic-only Stage 00; no live MAX or mail')
    ap.add_argument('--date',default='2026-12-03',type=date.fromisoformat)
    ap.add_argument('--output',type=Path,default=Path('output'))
    ap.add_argument('--ollama',action='store_true',help='Opt-in loopback requests, synthetic only; start offline Ollama first')
    ap.add_argument('--model',choices=['qwen3:4b','qwen3:8b'],default='qwen3:4b')
    args=ap.parse_args(); args.output.mkdir(parents=True,exist_ok=True)
    fixture=Path(__file__).resolve().parents[1]/'demo'/'messages.json'
    store=Store(args.output/'demo.db')
    try:
        inserted=sum(store.ingest(Message(**m)) for m in json.loads(fixture.read_text(encoding='utf-8')))
        report=export_report(store,args.date,args.output/str(args.date),OllamaAI(args.model) if args.ollama else MockAI())
        print(json.dumps({'mode':'SYNTHETIC_ONLY','inserted':inserted,'messages':len(report['messages']),'observations':len(report['observations']),'alerts':len(report['alerts']),'reviews':len(report['reviews']),'ai_statuses':sorted(set(a['ai_status'] for a in report['alerts']))},ensure_ascii=False))
    finally: store.close()
if __name__=='__main__': main()
