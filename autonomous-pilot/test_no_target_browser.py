"""Two actual Chromium profiles; verify no-target evidence, offline resume, sync and review."""
import datetime,io,tempfile,threading
from pathlib import Path
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
from archive import make_server
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from test_private_registry import fixture
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);r=PrivateRegistry(root/'r.sqlite');m=fixture();v=m['visits'][0];now=datetime.datetime.now(datetime.timezone.utc);v['due']=(now-datetime.timedelta(hours=1)).isoformat();v['entryValidUntil']=(now+datetime.timedelta(days=1)).isoformat();v['sites']=v['sites'][:1];m['visits']=[v];r.append(m);a=PrivateEvidence(root/'e.sqlite',r);scopes={role:{v['id']} for role in ('owner','technician')}
    s=make_server(None,'owner-token','tech-token',assignment_registry=r,assignment_scopes=scopes,private_evidence=a);th=threading.Thread(target=s.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{s.server_port}/private/'
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True);site=v['sites'][0];errors=[]
            tc=b.new_context(viewport={'width':390,'height':844},permissions=['geolocation'],geolocation={'latitude':site['latitude'],'longitude':site['longitude'],'accuracy':4});oc=b.new_context(viewport={'width':900,'height':900});tech=tc.new_page();owner=oc.new_page()
            for page in (tech,owner):page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url);expect(page.locator('#status')).to_contain_text('Ready.')
            def connect(page,token):
                page.locator('#token').fill(token);page.locator('#sync').click();expect(page.locator('#status')).to_contain_text('Sync complete:')
            connect(tech,'tech-token');tech.get_by_role('button',name='Open assignment',exact=True).click()
            im=Image.new('RGB',(640,480));d=ImageDraw.Draw(im)
            for y in range(0,480,16):
                for x in range(0,640,16):d.rectangle((x,y,x+15,y+15),fill=(20,70,30) if (x//16+y//16)%2 else (220,210,150))
            buf=io.BytesIO();im.save(buf,format='PNG');tech.locator('input[type=file]').set_input_files({'name':'sample.png','mimeType':'image/png','buffer':buf.getvalue()});expect(tech.get_by_role('button',name='Verify location and save')).to_be_enabled();tech.get_by_role('button',name='Verify location and save').click();expect(tech.locator('#status')).to_contain_text('Original saved on this device')
            tech.get_by_role('button',name='Verify location and record no visible target').click();expect(tech.locator('#status')).to_contain_text('Confirm the sample observation first')
            tech.get_by_label('I photographed this sample and no individual target is visible.').check();tc.set_geolocation({'latitude':site['latitude']+.01,'longitude':site['longitude'],'accuracy':4});tech.get_by_role('button',name='Verify location and record no visible target').click();expect(tech.locator('#status')).to_contain_text('could not be verified');assert tech.evaluate('events.length')==1
            tc.set_geolocation({'latitude':site['latitude'],'longitude':site['longitude'],'accuracy':4});tech.get_by_label('I photographed this sample and no individual target is visible.').check();tech.get_by_role('button',name='Verify location and record no visible target').click();expect(tech.locator('#status')).to_contain_text('Sample outcome saved');expect(tech.get_by_text('Collection complete. Synchronize when connected.')).to_be_visible();assert tech.evaluate('events.length')==2
            tech.evaluate('navigator.serviceWorker.ready');tech.wait_for_function('navigator.serviceWorker.controller !== null');tc.set_offline(True);tech.reload();expect(tech.locator('#status')).to_contain_text('Offline profile loaded');expect(tech.get_by_text('3/3 tasks',exact=False)).to_be_visible();tc.set_offline(False);connect(tech,'tech-token');assert a.verify()=={'events':2,'photos':1}
            connect(owner,'owner-token');expect(owner.get_by_text('Technician reported no distinct individual target visible',exact=False)).to_be_visible();expect(owner.get_by_text('Evidence review — '+v['fieldId'],exact=False)).to_be_visible();owner.get_by_label('Professional judgment (not a treatment authorization)').fill('Reviewed synthetic ground and operator outcome; no field-wide conclusion.');owner.get_by_role('button',name='Save judgment',exact=True).click();expect(owner.locator('#status')).to_contain_text('Judgment saved');connect(owner,'owner-token');assert a.verify()=={'events':3,'photos':1};expect(owner.get_by_text('Collected and reviewed — '+v['fieldId'],exact=False)).to_be_visible()
            connect(tech,'tech-token');assert not tech.evaluate("events.some(e=>e.type==='review')");assert not errors,errors;b.close()
        print('PASS: no-target explicit confirmation, fresh GPS refusal, ground evidence, offline reload, bounded transfer, linked owner review and technician judgment denial')
    finally:s.shutdown();s.server_close();th.join()
