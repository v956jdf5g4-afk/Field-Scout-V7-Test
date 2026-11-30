"""Replaceable offline plant-ID adapter. No external inference, no treatment advice."""
import hashlib, io, math, re
from pathlib import Path
from vision_benchmark import TARGETS,norm

def hash_file(path):
    h=hashlib.sha256()
    with open(path,'rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):h.update(chunk)
    return h.hexdigest()

class LocalPlantModel:
    provider='local-transformers-image-classification'
    def __init__(self,model_dir):
        from transformers import AutoImageProcessor,AutoModelForImageClassification
        import torch
        self.torch=torch;directory=Path(model_dir).resolve(strict=True)
        # Only explicitly provisioned local, safe tensor weights. No model download or remote code.
        weights=directory/'model.safetensors';config=directory/'config.json';prep=directory/'preprocessor_config.json'
        if not all(x.is_file() for x in (weights,config,prep)):raise ValueError('Local model is incomplete')
        self.version='sha256:'+hashlib.sha256(''.join(hash_file(x) for x in (weights,config,prep)).encode()).hexdigest()
        self.processor=AutoImageProcessor.from_pretrained(str(directory),local_files_only=True,trust_remote_code=False)
        self.model=AutoModelForImageClassification.from_pretrained(str(directory),local_files_only=True,trust_remote_code=False,use_safetensors=True).eval()
        self.torch.set_num_threads(2)
    def predict(self,raw):
        from PIL import Image,ImageOps
        with Image.open(io.BytesIO(raw)) as im:
            if im.width*im.height>50_000_000:raise ValueError('Image pixel limit exceeded')
            image=ImageOps.exif_transpose(im).convert('RGB');inputs=self.processor(images=image,return_tensors='pt')
            with self.torch.inference_mode():probs=self.model(**inputs).logits.softmax(-1)[0];scores,ids=self.torch.topk(probs,min(3,len(probs)))
        return [{'species':str(self.model.config.id2label[int(i)]),'score':float(s)} for s,i in zip(scores,ids)]

def candidate_list(value):
    if not isinstance(value,list) or not 1<=len(value)<=10:raise ValueError('Invalid model prediction')
    rows=[]
    for c in value:
        if not isinstance(c,dict) or not isinstance(c.get('species'),str) or not c['species'].strip() or len(c['species'])>200 or type(c.get('score')) not in (float,int) or not math.isfinite(c['score']) or not 0<=c['score']<=1:raise ValueError('Invalid model candidate')
        rows.append({'species':norm(c['species']),'score':float(c['score'])})
    return sorted(rows,key=lambda c:c['score'],reverse=True)

def interpret_pair(provider,images):
    if set(images)!= {'whole','detail'}:raise ValueError('Paired evidence required')
    per={}
    for task,raw in images.items():per[task]=candidate_list(provider.predict(raw))
    a,b=per['whole'][0],per['detail'][0]
    if a['species']!=b['species']:reason='The two photos produced different top candidates; collect another view or review.'
    elif a['species'] not in TARGETS:reason='Candidate is outside the initial supported regional weed set.'
    elif min(a['score'],b['score'])<.9:reason='Model score below the provisional research threshold; additional evidence or review required.'
    else:reason='The two photos agree on a supported candidate; model and field reliability remain unvalidated.'
    return {'provider':provider.provider,'model_version':provider.version,'status':'review_required','reason':reason,'per_image':per,'disclaimer':'Image-level candidates only. Scores are not calibrated probabilities. No field-wide finding or treatment recommendation.'}
