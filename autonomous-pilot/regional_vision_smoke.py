"""Bounded regional transfer-learning feasibility experiment, public data only.
Train a small classifier over frozen DINOv2 embeddings. Disjoint source-row blocks
are a provisional split, NOT independent fields, plants, sessions or seasons.
Never enable a model for operational use from this experiment alone.
"""
import argparse, collections, hashlib, io, json, math, random
from pathlib import Path
from public_vision_smoke import DATASET,DATASET_REV,candidates,class_names,get_bytes
from vision_benchmark import TARGETS,metrics

MODEL='facebook/dinov2-small'
REV='ed25f3a31f01632728cabb09d1542f84ab7b0056'
NEGATIVE={'zea mays','glycine max','phaseolus vulgaris','brassica napus','lens culinaris','pisum sativum','linum usitatissimum','beta vulgaris'}
CLASSES=sorted(TARGETS)+['other crop']
LIMITS={'calibration':{**{k:20 for k in TARGETS},'other crop':30},'holdout':{**{k:8 for k in TARGETS},'other crop':16}}
# Assign entire 140-row blocks to one side before seeing results; no split adjustment.
BLOCKS={'calibration':[0,2,4,6],'holdout':[1,3,5,7]}
def class_for(species):return species if species in TARGETS else 'other crop' if species in NEGATIVE else None

def run(out):
    import requests,torch
    from PIL import Image,ImageOps
    from transformers import AutoImageProcessor,AutoModel
    from huggingface_hub import HfApi
    torch.set_num_threads(2);torch.manual_seed(20271130);out.mkdir(parents=True,exist_ok=False)
    if HfApi().dataset_info(DATASET).sha!=DATASET_REV:raise RuntimeError('Dataset changed; inspect version')
    processor=AutoImageProcessor.from_pretrained(MODEL,revision=REV,trust_remote_code=False)
    model=AutoModel.from_pretrained(MODEL,revision=REV,trust_remote_code=False,use_safetensors=True).eval()
    s=requests.Session();records=[];features=[];seen=set();row_ids=set();counts={split:collections.Counter() for split in BLOCKS};bytes_read=0;names=None;rng=random.Random(20271130)
    for split,blocks in BLOCKS.items():
        for block in blocks:
            for local in (24,58,92):
                offset=block*140+local
                resp=s.get('https://datasets-server.huggingface.co/rows',params={'dataset':DATASET,'config':'default','split':'train','offset':offset,'length':12},timeout=30);resp.raise_for_status();payload=resp.json();current=class_names(payload)
                if names is not None and names!=current:raise RuntimeError('Class mapping changed')
                names=current;rows=payload.get('rows',[]);rng.shuffle(rows)
                for record in rows:
                    row=record['row'];idx=record['row_idx'];opts=candidates(row,names);opts=[(class_for(species),k,box,species) for species,k,box in opts if class_for(species) is not None and counts[split][class_for(species)]<LIMITS[split][class_for(species)]]
                    if not opts or idx in row_ids:continue
                    if idx//140!=block:raise RuntimeError('Unexpected source block')
                    asset=row.get('image',{});url=asset.get('src');ow=asset.get('width');oh=asset.get('height')
                    if not isinstance(url,str) or type(ow) is not int or type(oh) is not int or min(ow,oh)<100:continue
                    try:raw=get_bytes(s,url,12*1024*1024)
                    except (requests.RequestException,ValueError):continue
                    bytes_read+=len(raw)
                    if bytes_read>400*1024*1024:raise RuntimeError('Public source download cap reached')
                    row_ids.add(idx);used=set()
                    with Image.open(io.BytesIO(raw)) as im:
                        im=im.convert('RGB');iw,ih=im.size
                        if abs(iw/ih-ow/oh)>.01:continue
                        opts.sort(key=lambda r:(counts[split][r[0]],-min(r[2][2:])))
                        for cls,k,box,species in opts:
                            if cls in used or counts[split][cls]>=LIMITS[split][cls]:continue
                            x,y,w,h=box
                            if x+w>ow+2 or y+h>oh+2:continue
                            crop=im.crop((int(x*iw/ow),int(y*ih/oh),min(iw,math.ceil((x+w)*iw/ow)),min(ih,math.ceil((y+h)*ih/oh))))
                            if min(crop.size)<80:continue
                            buf=io.BytesIO();crop.save(buf,format='PNG');digest=hashlib.sha256(buf.getvalue()).hexdigest()
                            if digest in seen:continue
                            seen.add(digest);used.add(cls);counts[split][cls]+=1
                            records.append({'sample_id':f'row-{idx}-box-{k}','species':cls,'original_species':species,'group_id':f'block-{block}','split':split,'image_sha256':digest})
                            inputs=processor(images=ImageOps.pad(crop,(224,224),color=(127,127,127)),return_tensors='pt')
                            with torch.inference_mode():f=torch.nn.functional.normalize(model(**inputs).last_hidden_state[:,0,:],dim=-1)[0].clone()
                            features.append(f)
                    if all(counts[split][k]>=n for k,n in LIMITS[split].items()):break
                if all(counts[split][k]>=n for k,n in LIMITS[split].items()):break
            if all(counts[split][k]>=n for k,n in LIMITS[split].items()):break
        print('SPLIT',split,dict(counts[split]),flush=True)
    if any(counts['calibration'][k]<4 for k in CLASSES) or any(counts['holdout'][k]<2 for k in CLASSES):raise RuntimeError('Insufficient class coverage; no result claimed')
    # All feature extraction frozen; classifier training uses calibration data only.
    train=[i for i,r in enumerate(records) if r['split']=='calibration'];test=[i for i,r in enumerate(records) if r['split']=='holdout']
    X=torch.stack([features[i] for i in train]);y=torch.tensor([CLASSES.index(records[i]['species']) for i in train]);weights=torch.tensor([len(train)/(len(CLASSES)*counts['calibration'][c]) for c in CLASSES]);head=torch.nn.Linear(X.shape[-1],len(CLASSES));opt=torch.optim.AdamW(head.parameters(),lr=.03,weight_decay=.01)
    for _ in range(200):
        opt.zero_grad();loss=torch.nn.functional.cross_entropy(head(X*10),y,weight=weights);loss.backward();opt.step()
    with torch.no_grad():probs=head(torch.stack([features[i] for i in test])*10).softmax(-1)
    params={'version':1,'base':MODEL,'base_revision':REV,'labels':CLASSES,'weights':head.weight.detach().tolist(),'bias':head.bias.detach().tolist(),'feature_scale':10,'data_revision':DATASET_REV,'training_counts':dict(counts['calibration']),'scope':'exploratory; not approved for operation'};payload=json.dumps(params,sort_keys=True,separators=(',',':'));version=hashlib.sha256(payload.encode()).hexdigest();(out/'experimental-head.json').write_text(payload+'\n')
    preds=[]
    for i,p in zip(test,probs):
        score,top=p.max(0);r=records[i];preds.append({'sample_id':r['sample_id'],'image_sha256':r['image_sha256'],'species':CLASSES[int(top)],'score':float(score),'provider':'regional-dinov2-provisional','model_version':version})
    for name,data in [('truth.jsonl',records),('predictions.jsonl',preds)]: (out/name).write_text(''.join(json.dumps(r)+'\n' for r in data))
    result={'scope':'public annotated crops; source row block split only; no independent field, plant, session or season verification; not actual phone images','base':MODEL,'base_revision':REV,'dataset':DATASET,'dataset_revision':DATASET_REV,'head_sha256':version,'counts':{k:dict(v) for k,v in counts.items()},'downloaded_image_bytes':bytes_read,'scores':[metrics(records,preds,t) for t in (.5,.9)],'top1_all_classes':sum(records[i]['species']==p['species'] for i,p in zip(test,preds))/len(test)}
    (out/'results.json').write_text(json.dumps(result,indent=2)+'\n');print('REGIONAL_RESULTS',json.dumps(result),flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,required=True);run(p.parse_args().output)
