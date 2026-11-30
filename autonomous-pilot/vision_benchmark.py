"""Offline-first species benchmark, not a treatment recommendation engine.
Input JSONL: independently labeled samples and prediction JSONL from any provider.
No external network calls in scoring. Keep image paths and labels outside public source.
"""
import argparse, collections, hashlib, json, math, re
from pathlib import Path

TARGETS={'bassia scoparia','ambrosia artemisiifolia','erigeron canadensis','amaranthus retroflexus','amaranthus tuberculatus'}
ALIASES={'kochia scoparia':'bassia scoparia','con yza canadensis':'erigeron canadensis','conyza canadensis':'erigeron canadensis'}
def norm(s):
    if not isinstance(s,str):return ''
    s=' '.join(s.strip().lower().split());return ALIASES.get(s,s)
def read_rows(path):
    with open(path,encoding='utf-8') as f:return [json.loads(line) for line in f if line.strip()]
def validate_unique(rows,key):
    ids=[r.get(key) for r in rows]
    if not all(isinstance(i,str) and i for i in ids) or len(set(ids))!=len(ids):raise ValueError('Missing or duplicate '+key)
def metrics(truth,predictions,threshold=.9):
    if not 0<=threshold<=1:raise ValueError('Threshold must be in [0,1]')
    validate_unique(truth,'sample_id');validate_unique(predictions,'sample_id');truth_ids={r['sample_id'] for r in truth};pmap={r['sample_id']:r for r in predictions}
    if set(pmap)-truth_ids:raise ValueError('Unknown prediction ID')
    groups={};seen=set();labels=set();rows=[]
    for t in truth:
        species=norm(t.get('species'));group=t.get('group_id');digest=t.get('image_sha256');split=t.get('split')
        if not species or not isinstance(group,str) or not group or not isinstance(digest,str) or not re.fullmatch('[0-9a-f]{64}',digest) or split not in ('calibration','holdout'):raise ValueError('Missing verified label/group/digest/split')
        if digest in seen:raise ValueError('Duplicate image digest: leakage risk')
        seen.add(digest);old=groups.setdefault(group,split)
        if old!=split:raise ValueError('Group crosses calibration and holdout')
        if split!='holdout':continue
        p=pmap.get(t['sample_id'],{});pred=norm(p.get('species'));score=p.get('score');provider=p.get('provider');model=p.get('model_version');valid=bool(pred and type(score) in (int,float) and math.isfinite(score) and 0<=score<=1 and provider and model and p.get('image_sha256')==digest)
        accepted=bool(valid and score>=threshold and pred in TARGETS)
        rows.append((species,pred if accepted else None));labels.add(species)
    if not rows:raise ValueError('No holdout examples')
    def ratio(n,d):return n/d if d else None
    n=len(rows);accepted=sum(p is not None for _,p in rows);correct=sum(t==p for t,p in rows);per={}
    for label in sorted(labels|TARGETS):
        tp=sum(t==label and p==label for t,p in rows);actual=sum(t==label for t,p in rows);predicted=sum(p==label for t,p in rows)
        per[label]={'support':actual,'accepted_predictions':predicted,'precision':ratio(tp,predicted),'recall_including_abstentions':ratio(tp,actual),'missed_or_abstained':actual-tp}
    return {'holdout_examples':n,'threshold':threshold,'accepted':accepted,'abstained_or_missing':n-accepted,'coverage':ratio(accepted,n),'accepted_precision':ratio(correct,accepted),'overall_correct_fraction':ratio(correct,n),'per_species':per,'gate':'not automatically passed: require independent field/season data, representative image types, adequate per-species sample sizes and agronomic review'}

def blind_manifest(truth,path):
    validate_unique(truth,'sample_id');output=Path(path)
    with output.open('x',encoding='utf-8') as f:
        for r in truth:
            if r.get('split')=='holdout':f.write(json.dumps({k:r[k] for k in ['sample_id','image_sha256','image_path']})+'\n')

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('truth');p.add_argument('predictions',nargs='?');p.add_argument('--threshold',type=float,default=.9);p.add_argument('--blind-manifest');p.add_argument('--output');a=p.parse_args();truth=read_rows(a.truth)
    if a.blind_manifest:blind_manifest(truth,a.blind_manifest)
    else:
        if not a.predictions:p.error('predictions required for scoring')
        result=json.dumps(metrics(truth,read_rows(a.predictions),a.threshold),indent=2)
        if a.output:
            with open(a.output,'x',encoding='utf-8') as f:f.write(result+'\n')
        else:print(result)
