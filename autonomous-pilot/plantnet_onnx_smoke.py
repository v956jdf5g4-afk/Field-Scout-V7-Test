"""Bounded public-data research smoke test. No customer data or credentials.
Downloads only public model weights and licensed public NDSU dataset samples.
Does not send images to any inference service; runs CPU inference locally.
Results are feasibility evidence, not an independently validated agronomic model.
"""
import argparse, collections, hashlib, io, json, math, random, sys
from urllib.parse import urlsplit
from pathlib import Path
from vision_benchmark import metrics, norm, TARGETS

MODEL='PlantNet/mobilenetv4-hybrid-m-plantclef2024'
REV='68d5fb4'
ONNX_SHA='301324bef838157b8d5b56a98ce90e1210125c3ff2a20a9ce93844e8989987a2'
DATASET='Project-AgML/weed_crop_detection'
DATASET_REV='f0674891754330d73b6e721642ab470fe952a398'
LABELS={'kochia':'bassia scoparia','horseweed':'erigeron canadensis','water hemp':'amaranthus tuberculatus','waterhemp':'amaranthus tuberculatus','common waterhemp':'amaranthus tuberculatus','ragweed':'ambrosia artemisiifolia','common ragweed':'ambrosia artemisiifolia','redroot pigweed':'amaranthus retroflexus','corn':'zea mays','soybean':'glycine max','black bean':'phaseolus vulgaris','canola':'brassica napus','lentil':'lens culinaris','field pea':'pisum sativum','flax':'linum usitatissimum','sugar beet':'beta vulgaris'}

def label(s):
    n=norm(s);return LABELS.get(n,n)
def class_names(payload):
    features=payload.get('features',[])
    obj=next((f.get('type') for f in features if f.get('name')=='objects'),None)
    if not isinstance(obj,dict):raise ValueError('Missing documented objects feature')
    # Sequence/struct schemas vary; locate explicit category ClassLabel names only.
    def search(d):
        if not isinstance(d,dict):return None
        for key in ('category','category_id','categories'):
            if key in d:
                c=d[key]
                while isinstance(c,dict) and 'feature' in c:c=c['feature']
                if isinstance(c,dict) and isinstance(c.get('names'),list):return c['names']
        for key in ('feature','fields','type'):
            ans=search(d.get(key))
            if ans:return ans
        return None
    names=search(obj)
    if not names or not all(isinstance(s,str) for s in names):raise ValueError('No explicit class-label names; refusing to guess category mapping')
    return names

def candidates(row,names):
    objects=row.get('objects',{});keys=('category','category_id','categories','label')
    if isinstance(objects,list):
        b=[o.get('bbox') for o in objects];c=[next((o[k] for k in keys if k in o),None) for o in objects]
    elif isinstance(objects,dict):
        b=objects.get('bbox');c=next((objects[k] for k in keys if k in objects),None)
    else:raise ValueError('Unsupported annotation container: '+type(objects).__name__)
    if not isinstance(b,list) or not isinstance(c,list) or len(b)!=len(c):
        print('Annotation keys/types:',{k:(type(v).__name__,len(v) if isinstance(v,list) else None) for k,v in objects.items()} if isinstance(objects,dict) else 'list',flush=True)
        raise ValueError('Unsupported annotation schema')
    out=[]
    for k,(box,category) in enumerate(zip(b,c)):
        if type(category) is not int or not 0<=category<len(names):raise ValueError('Unknown category')
        if not isinstance(box,list) or len(box)!=4 or not all(type(v) in (int,float) and math.isfinite(v) for v in box):continue
        x,y,w,h=box
        if min(w,h)<100 or x<0 or y<0:continue
        species=label(names[category]);out.append((species,k,box))
    return out

def get_bytes(session,url,max_bytes):
    if urlsplit(url).scheme!='https':raise ValueError('Expected public HTTPS asset')
    with session.get(url,timeout=(10,30),stream=True) as resp:
        resp.raise_for_status();chunks=[];size=0
        for chunk in resp.iter_content(65536):
            size+=len(chunk)
            if size>max_bytes:raise ValueError('Public asset too large')
            chunks.append(chunk)
    return b''.join(chunks)

def run(outdir):
    import requests,numpy as np,onnxruntime as ort
    from PIL import Image
    from huggingface_hub import HfApi,hf_hub_download
    outdir.mkdir(parents=True,exist_ok=False)
    api=HfApi();actual=api.dataset_info(DATASET).sha
    if actual!=DATASET_REV:raise RuntimeError('Dataset revision changed; inspect before continuing: '+str(actual))
    revision=api.model_info(MODEL,revision=REV).sha
    labels_path=Path(hf_hub_download(MODEL,'labels.json',revision=revision,token=False))
    labels=json.loads(labels_path.read_text(encoding='utf-8'))
    if not isinstance(labels,list) or len(labels)!=7806 or not all(isinstance(x,dict) and isinstance(x.get('species'),str) for x in labels):raise ValueError('Invalid official label mapping')
    # The published labels may append taxonomic authorities; match the binomial, not the authority.
    # Keep the full raw name for every prediction, and report matching labels for audit.
    aliases={'kochia scoparia':'bassia scoparia','conyza canadensis':'erigeron canadensis'}
    def model_species(raw):
        parts=raw.replace('_',' ').split()
        binomial=norm(' '.join(parts[:2]))
        return aliases.get(binomial,label(binomial))
    names_model=[model_species(x['species']) for x in labels]
    matches=[{'raw':x['species'],'mapped':n} for x,n in zip(labels,names_model) if n in TARGETS]
    print('Taxonomy audit:',json.dumps({'examples':labels[:3],'matches':matches,'relevant_names':[x['species'] for x in labels if any(ep in x['species'].lower() for ep in ('scoparia','canadensis','artemisiifolia','retroflexus','tuberculatus'))][:100]}),flush=True)
    vocab=set(names_model);coverage=sorted(TARGETS&vocab);print('Model target vocabulary:',coverage,flush=True)
    if not coverage:
        result={'model':MODEL,'model_revision':revision,'target_vocabulary':coverage,'status':'not_suitable_no_supported_species'}
        (outdir/'results.json').write_text(json.dumps(result,indent=2));print('PUBLIC_VISION_RESULTS',json.dumps(result),flush=True);return
    model_path=Path(hf_hub_download(MODEL,'onnx/model.onnx',revision=revision,token=False))
    if model_path.stat().st_size>200*1024*1024 or hashlib.sha256(model_path.read_bytes()).hexdigest()!=ONNX_SHA:raise ValueError('Published model digest mismatch')
    options=ort.SessionOptions();options.intra_op_num_threads=2;options.inter_op_num_threads=1
    model=ort.InferenceSession(str(model_path),sess_options=options,providers=['CPUExecutionProvider'])
    mean=np.array([.485,.456,.406],dtype=np.float32)[:,None,None];std=np.array([.229,.224,.225],dtype=np.float32)[:,None,None]
    session=requests.Session();session.trust_env=True;seen=set();truth=[];preds=[];counts=collections.Counter();total_bytes=0;negative={'zea mays','glycine max','phaseolus vulgaris','brassica napus','lens culinaris','pisum sativum','linum usitatissimum','beta vulgaris'}
    # Spread across source rows; no repeated image/group, no tuning on results.
    offsets=[0,140,280,420,560,700,840,980];rng=random.Random(20271130);names=None
    for offset in offsets:
        res=session.get('https://datasets-server.huggingface.co/rows',params={'dataset':DATASET,'config':'default','split':'train','offset':offset,'length':12},timeout=30);res.raise_for_status();payload=res.json();current=class_names(payload)
        if names is not None and current!=names:raise ValueError('Inconsistent class mapping')
        names=current;rows=payload.get('rows',[]);rng.shuffle(rows)
        for record in rows:
            row=record['row'];idx=record['row_idx'];opts=candidates(row,names);opts=[a for a in opts if (a[0] in TARGETS and counts[a[0]]<5) or (a[0] in negative and sum(counts[n] for n in negative)<5)];opts.sort(key=lambda a:(a[0] not in TARGETS,counts[a[0]],-min(a[2][2:])))
            if not opts or idx in seen:continue
            species,k,box=opts[0];asset=row.get('image',{});url=asset.get('src');ow=asset.get('width');oh=asset.get('height')
            if not isinstance(url,str) or type(ow) is not int or type(oh) is not int or min(ow,oh)<100:continue
            try:raw=get_bytes(session,url,12*1024*1024)
            except (requests.RequestException,ValueError) as exc:print('Skipped unavailable public image row',idx,type(exc).__name__,flush=True);continue
            total_bytes+=len(raw)
            if total_bytes>200*1024*1024:raise RuntimeError('Public download cap reached')
            with Image.open(io.BytesIO(raw)) as im:
                im=im.convert('RGB');iw,ih=im.size;x,y,w,h=box
                if x+w>ow+2 or y+h>oh+2:continue # never guess original image coordinate system
                if abs(iw/ih-ow/oh)>.01:continue
                crop=im.crop((int(x*iw/ow),int(y*ih/oh),min(iw,math.ceil((x+w)*iw/ow)),min(ih,math.ceil((y+h)*ih/oh))))
                if min(crop.size)<80:continue
                buf=io.BytesIO();crop.save(buf,format='PNG');digest=hashlib.sha256(buf.getvalue()).hexdigest();sid=f'row-{idx}-box-{k}'
                if digest in {t['image_sha256'] for t in truth}:continue
                inputs=np.asarray(crop.resize((512,512),Image.Resampling.BICUBIC),dtype=np.float32).transpose(2,0,1)/255.0
                logits=model.run(['logits'],{'pixel_values':((inputs-mean)/std)[None]})[0][0]
                if logits.shape!=(len(names_model),) or not np.isfinite(logits).all():raise ValueError('Invalid ONNX output')
                probs=np.exp(logits-logits.max());probs/=probs.sum();top=int(probs.argmax());score=probs[top]
                truth.append({'sample_id':sid,'species':species,'group_id':f'row-{idx}','split':'holdout','image_sha256':digest});preds.append({'sample_id':sid,'species':names_model[top],'raw_species':labels[top]['species'],'score':float(score),'provider':MODEL,'model_version':revision,'image_sha256':digest});counts[species]+=1;seen.add(idx)
                print('Evaluated public crop',sid,'truth=',species,'prediction=',preds[-1]['species'],'score=',round(float(score),3),flush=True)
            if len(truth)>=30:break
        if len(truth)>=30:break
    if not truth:raise RuntimeError('No valid public test samples')
    for name,rows in [('truth.jsonl',truth),('predictions.jsonl',preds)]:
        (outdir/name).write_text(''.join(json.dumps(r)+'\n' for r in rows))
    result={'dataset':DATASET,'dataset_revision':actual,'model':MODEL,'model_revision':revision,'onnx_sha256':ONNX_SHA,'labels_sha256':hashlib.sha256(labels_path.read_bytes()).hexdigest(),'target_vocabulary':coverage,'samples_by_label':dict(counts),'downloaded_image_bytes':total_bytes,'scope':'public annotated single-plant bounding-box crops; not representative phone imagery or independent field/season validation','scores':[metrics(truth,preds,t) for t in (.5,.9)]}
    (outdir/'results.json').write_text(json.dumps(result,indent=2)+'\n');print('PUBLIC_VISION_RESULTS',json.dumps(result),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',required=True,type=Path);a=p.parse_args();run(a.output)
