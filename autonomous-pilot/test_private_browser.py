"""Actual Chromium private collection, offline recovery, transfer and remote judgment."""
import datetime,io,tempfile,threading,json
from pathlib import Path
from PIL import Image,ImageDraw
from playwright.sync_api import sync_playwright,expect
from archive import make_server
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from test_private_registry import fixture
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);r=PrivateRegistry(root/'r.sqlite');m=fixture();v=m['visits'][0];now=datetime.datetime.now(datetime.timezone.utc);v['due']=(now-datetime.timedelta(days=1)).isoformat();v['entryValidUntil']=(now+datetime.timedelta(days=2)).isoformat();m['visits']=[v,m['visits'][1]];r.append(m)
    a=PrivateEvidence(root/'e.sqlite',r);s=make_server(None,'owner-token','tech-token',assignment_registry=r,assignment_scopes={'owner':{x['id'] for x in m['visits']},'technician':{v['id']}},private_evidence=a);th=threading.Thread(target=s.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{s.server_port}/private/'
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True);site=v['sites'][0];errors=[]
            tc=b.new_context(viewport={'width':390,'height':844},permissions=['geolocation'],geolocation={'latitude':site['latitude'],'longitude':site['longitude'],'accuracy':4});oc=b.new_context(viewport={'width':960,'height':900})
            tech=tc.new_page();owner=oc.new_page()
            for page in (tech,owner):page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url);expect(page.locator('#status')).to_contain_text('Ready.')
            def connect(page,token):
                page.locator('#token').fill(token);page.locator('#sync').click();expect(page.locator('#status')).to_contain_text('Sync complete:')
            connect(tech,'tech-token');expect(tech.get_by_text('1 authorized visits cached',exact=False)).to_be_visible();expect(tech.get_by_text(m['visits'][1]['id'],exact=False)).to_have_count(0)
            tech.get_by_role('button',name='Open assignment',exact=True).click()
            # Point guidance is advisory, scoped and available offline; saving still checks a fresh fix.
            tech.get_by_role('button',name='Check my location').click();expect(tech.locator('#point-guidance')).to_contain_text('Location matches the sampling point')
            tc.set_geolocation({'latitude':site['latitude']+.01,'longitude':site['longitude'],'accuracy':4});tech.get_by_role('button',name='Check my location').click();expect(tech.locator('#point-guidance')).to_contain_text('Not confidently inside')
            tc.set_geolocation({'latitude':site['latitude'],'longitude':site['longitude'],'accuracy':30});tech.get_by_role('button',name='Check my location').click();expect(tech.locator('#point-guidance')).to_contain_text('Not confidently inside')
            tc.set_geolocation({'latitude':site['latitude'],'longitude':site['longitude'],'accuracy':4});tech.get_by_role('button',name='Check my location').click();expect(tech.locator('#point-guidance')).to_contain_text('Location matches the sampling point')
            assert tech.evaluate('events.length')==0
            im=Image.new('RGB',(640,480));d=ImageDraw.Draw(im)
            for y in range(0,480,16):
                for x in range(0,640,16):d.rectangle((x,y,x+15,y+15),fill=(20,70,30) if (x//16+y//16)%2 else (220,210,150))
            buf=io.BytesIO();im.save(buf,format='PNG');raw=buf.getvalue()
            tech.locator('input[type=file]').set_input_files({'name':'test.png','mimeType':'image/png','buffer':raw});expect(tech.get_by_role('button',name='Verify location and save')).to_be_enabled();tech.locator('#monitorLink').click();expect(tech.locator('#status')).to_contain_text('Finish saving');assert tech.url.endswith('/private/')
            tc.set_geolocation({'latitude':site['latitude']+.01,'longitude':site['longitude'],'accuracy':4});tech.get_by_role('button',name='Verify location and save').click();expect(tech.locator('#status')).to_contain_text('picture retained')
            # Simulate process termination after selection and failed GPS; no event assigned yet.
            assert tech.evaluate("read('profiles','pending-capture').then(x=>x.photo.size)") == len(raw)
            assert tech.evaluate('events.length')==0
            tech.evaluate('navigator.serviceWorker.ready');tech.wait_for_function('navigator.serviceWorker.controller !== null')
            tech.close();tc.set_offline(True);tech=tc.new_page();tech.on('pageerror',lambda e:errors.append(str(e)));tech.goto(url)
            expect(tech.locator('#status')).to_contain_text('Pending original recovered')
            assert tech.evaluate('events.length')==0
            expect(tech.locator('input[type=file]')).to_be_disabled();expect(tech.get_by_role('button',name='Export pending original')).to_be_visible()
            tc.set_geolocation({'latitude':site['latitude'],'longitude':site['longitude'],'accuracy':4});tech.get_by_role('button',name='Verify location and save').click();expect(tech.locator('#status')).to_contain_text('Original saved on this device.')
            assert tech.evaluate("read('profiles','pending-capture').then(x=>x===undefined)")
            assert tech.evaluate("events[0].photo.arrayBuffer().then(b=>Array.from(new Uint8Array(b)))")==list(raw)
            assert tech.evaluate('events.length')==1;tech.evaluate('navigator.serviceWorker.ready');tech.wait_for_function('navigator.serviceWorker.controller !== null');tc.set_offline(True);tech.reload();expect(tech.locator('#status')).to_contain_text('Offline profile loaded');assert tech.evaluate('events.length')==1
            tech.get_by_role('button',name='Open assignment',exact=True).click();expect(tech.get_by_text('Sampling point S1 · whole',exact=True)).to_be_visible()
            tech.get_by_role('button',name='Check my location').click();expect(tech.locator('#point-guidance')).to_contain_text('Location matches the sampling point');assert tech.evaluate('events.length')==1
            # Explicit discard only removes the pending original, never the previously saved one.
            second=tc.new_page();second.goto(url);expect(second.locator('#status')).to_contain_text('Offline profile loaded');second.get_by_role('button',name='Open assignment',exact=True).click()
            tech.locator('input[type=file]').set_input_files({'name':'retake.png','mimeType':'image/png','buffer':raw})
            expect(tech.get_by_role('button',name='Verify location and save')).to_be_enabled()
            original_id=tech.evaluate("read('profiles','pending-capture').then(x=>x.capture.id)")
            second.locator('input[type=file]').set_input_files({'name':'competing.png','mimeType':'image/png','buffer':raw})
            expect(second.locator('#status')).to_contain_text('Pending original not stored')
            expect(second.get_by_role('button',name='Verify location and save')).to_be_disabled()
            second.get_by_role('button',name='Discard unsaved picture / retake').click()
            expect(second.locator('#status')).to_contain_text('discarded by your request')
            assert tech.evaluate("read('profiles','pending-capture').then(x=>x.capture.id)")==original_id
            second.close()
            tech.get_by_role('button',name='Discard unsaved picture / retake').click()
            expect(tech.locator('#status')).to_contain_text('discarded by your request')
            assert tech.evaluate("read('profiles','pending-capture').then(x=>x===undefined)")
            assert tech.evaluate('events.length')==1
            # Expired draft cannot be assigned after recovery; original export remains available.
            tech.locator('input[type=file]').set_input_files({'name':'expired.png','mimeType':'image/png','buffer':raw})
            expect(tech.get_by_role('button',name='Verify location and save')).to_be_enabled()
            tech.evaluate("read('profiles','pending-capture').then(x=>{x.capture.at=new Date(Date.now()-31*60000).toISOString();return write('profiles',x)})")
            tech.close();tech=tc.new_page();tech.on('pageerror',lambda e:errors.append(str(e)));tech.goto(url)
            expect(tech.get_by_role('heading',name='Pending original needs attention')).to_be_visible()
            expect(tech.get_by_role('button',name='Verify location and save')).to_have_count(0)
            expect(tech.get_by_role('button',name='Export pending original')).to_be_visible()
            tech.get_by_role('button',name='Discard unsaved picture / retake').click()
            expect(tech.locator('#status')).to_contain_text('discarded by your request')
            tech.get_by_role('button',name='Open assignment',exact=True).click()
            tech.get_by_label('Why can you not complete this task?').fill('Need assistance from safe location');tech.get_by_role('button',name='Save help request').click();expect(tech.locator('#status')).to_contain_text('Help saved on this device.')
            tc.set_offline(False);connect(tech,'tech-token');assert a.verify()=={'events':2,'photos':1}
            connect(owner,'owner-token');expect(owner.get_by_text('Assistance: Need assistance from safe location')).to_be_visible();expect(owner.get_by_role('heading',name='Priority review queue')).to_be_visible();expect(owner.get_by_text('Help requested — '+v['fieldId'],exact=False)).to_be_visible();owner.get_by_role('button',name='Calculate suggested visits').click();expect(owner.get_by_text('Suggestions only. No new assignments or access changes saved.')).to_be_visible()
            expect(tech.get_by_role('heading',name='Candidate sampling locations')).to_have_count(0);owner.get_by_label('Current assigned field visit').select_option(v['id']);owner.get_by_label('Number of candidate points').fill('3');owner.get_by_label('Proposed visit date (UTC)').fill('2027-06-20');owner.get_by_role('button',name='Generate candidate locations').click();expect(owner.get_by_text('Held draft only — no assignment saved.')).to_be_visible();expect(owner.get_by_text('3 of 3 candidate points;',exact=False)).to_be_visible();expect(owner.get_by_role('button',name='Export private held draft')).to_be_enabled();assert r.verify()['visits']==len(m['visits'])
            owner.get_by_role('button',name='View ground photograph').first.click();expect(owner.locator('img')).to_have_count(1)
            owner.get_by_label('Professional judgment (not a treatment authorization)').first.fill('Synthetic owner judgment');owner.get_by_role('button',name='Save judgment',exact=True).first.click();expect(owner.locator('#status')).to_contain_text('Judgment saved')
            owner.get_by_role('button',name='Record help reviewed').first.click();expect(owner.locator('#status')).to_contain_text('Resolution saved');connect(owner,'owner-token');assert a.verify()=={'events':4,'photos':1}
            connect(tech,'tech-token');assert tech.evaluate("events.some(e=>e.type==='resolved')");assert not tech.evaluate("events.some(e=>e.type==='review')");tech.get_by_role('button',name='Open assignment',exact=True).click();expect(tech.get_by_text('Sampling point S1 · whole',exact=True)).to_be_visible()
            tech.locator('#token').fill('owner-token');tech.locator('#sync').click();expect(tech.locator('#status')).to_contain_text('already enrolled in another role');assert not tech.evaluate("events.some(e=>e.type==='review')");assert tech.evaluate('profile.role')=='technician'
            assert not errors,errors
            b.close()
        print('PASS: private scoped assignment, actual PNG capture, wrong GPS rejection, IndexedDB and service-worker offline reload, safe help, owner evidence review, role denial and cross-device synchronization')
    finally:s.shutdown();s.server_close();th.join()
