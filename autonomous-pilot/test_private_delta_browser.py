"""Actual browser protocol: measure payload bytes, verify interrupted/corrupt replay and recovery."""
import base64,datetime,io,json,random,tempfile,threading
from pathlib import Path
from PIL import Image
from playwright.sync_api import sync_playwright,expect
from archive import make_server
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from test_private_registry import fixture
from test_private_evidence import event,package

with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp);r=PrivateRegistry(p/'r.sqlite');m=fixture();v=m['visits'][0];r.append(m);scope={v['id']};scopes={'owner':scope,'technician':scope};a=PrivateEvidence(p/'e.sqlite',r);total=0
    # Six distinct ~922kB PNG originals; deterministic public-free random pixels.
    rng=random.Random(216);raw_by_id={}
    for i,site in enumerate(v['sites']):
        for j,task in enumerate(site['tasks']):
            x=event(m,v,ident=f'P{i}-{j}',site=i,task=task);b=io.BytesIO();Image.frombytes('RGB',(640,480),rng.randbytes(640*480*3)).save(b,format='PNG');raw=b.getvalue();x['photo']='data:image/png;base64,'+base64.b64encode(raw).decode();a.ingest(package(x),'technician',scope);raw_by_id[x['id']]=raw;total+=len(raw)
    assert len(raw_by_id)==6
    def start(archive,port=0):
        s=make_server(None,'owner-token','tech-token',port=port,assignment_registry=r,assignment_scopes=scopes,private_evidence=archive);th=threading.Thread(target=s.serve_forever,daemon=True);th.start();return s,th
    def stop(s,t):s.shutdown();s.server_close();t.join()
    s,t=start(a);port=s.server_port;url=f'http://127.0.0.1:{port}/private/'
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True);ctx=browser.new_context(service_workers='block');page=ctx.new_page();requests=[];responses=[]
            page.on('request',lambda q:requests.append(q) if '/api/' in q.url else None);page.on('response',lambda q:responses.append(q) if '/api/' in q.url else None)
            page.goto(url);expect(page.locator('#status')).to_contain_text('Ready.')
            def sync(page,token='tech-token',status='Sync complete:'):
                page.locator('#token').fill(token);page.locator('#sync').click();expect(page.locator('#status')).to_contain_text(status,timeout=30000)
            def metrics():
                return {'upload_body_bytes':sum(len(q.post_data_buffer or b'') for q in requests),'download_body_bytes':sum(len(q.body()) for q in responses),'original_gets':sum('/api/private/original/' in q.url for q in requests),'event_posts':sum(q.url.endswith('/api/private/event') for q in requests),'batch_probes':sum(q.url.endswith('/api/private/photo-batch-probe') for q in requests),'manifest_pages':sum('/api/private/page?' in q.url for q in requests)}
            sync(page);assert page.evaluate('events.length')==6;initial=metrics();assert initial['original_gets']==6 and initial['event_posts']==0
            requests.clear();responses.clear();sync(page);repeat=metrics();assert repeat['original_gets']==0 and repeat['event_posts']==0;assert repeat['upload_body_bytes']+repeat['download_body_bytes']<total/100;assert repeat['batch_probes']==1 and repeat['manifest_pages']==3
            print('DELTA_METRICS '+json.dumps({'original_bytes':total,'initial_download':initial,'unchanged_repeat':repeat},sort_keys=True))
            # Fresh owner device: corrupt first response, correct headers and byte count.
            c=browser.new_context(service_workers='block');other=c.new_page();other.goto(url);expect(other.locator('#status')).to_contain_text('Ready.')
            def corrupt(route):
                resp=route.fetch();raw=resp.body();route.fulfill(response=resp,body=bytes([raw[0]^1])+raw[1:])
            other.route('**/api/private/original/*',corrupt);sync(other,'owner-token','Downloaded original digest');assert other.evaluate('events.length')==0;other.unroute('**/api/private/original/*',corrupt)
            # Interrupt the second original. First is durable; repeat safely loads rest.
            count=[0]
            def interrupt(route):
                count[0]+=1
                if count[0]==2:route.abort()
                else:route.continue_()
            other.route('**/api/private/original/*',interrupt);sync(other,'owner-token','Sync stopped:');assert other.evaluate('events.length')==1;other.unroute('**/api/private/original/*',interrupt);sync(other,'owner-token');assert other.evaluate('events.length')==6
            # Archive restored to an empty earlier copy at same origin, originals retained
            # in the source and device. The probe cannot mistake prior receipts for presence.
            stop(s,t);restored=PrivateEvidence(p/'restored.sqlite',r);s,t=start(restored,port);requests.clear();responses.clear();sync(page);recovered=metrics();assert recovered['event_posts']==6 and recovered['original_gets']==0;assert restored.verify()=={'events':6,'photos':6};assert a.verify()=={'events':6,'photos':6}
            for ident,raw in raw_by_id.items():assert restored.original(ident,'owner',scope)==('image/png',raw)
            print('PASS: unchanged sync transfers no original bytes; corrupt download refused; interrupted replay resumes; restored archive receives missing exact originals')
            browser.close()
    finally:stop(s,t)
