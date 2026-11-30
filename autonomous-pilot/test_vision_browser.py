"""Synthetic model adapter exercised through actual browser and independent archive."""
import tempfile, threading, os, io
from pathlib import Path
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright
from archive import Archive,make_server
class ResearchStub:
    provider='test-only';version='fixture-not-model'
    def predict(self,raw):
        with Image.open(io.BytesIO(raw)) as im: im.verify()
        return [{'species':'Bassia scoparia','score':.97}]
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp);a=Archive(root/'archive.sqlite3');s=make_server(a,'owner','technician',provider=ResearchStub());threading.Thread(target=s.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{s.server_port}/'
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            def client(token):
                c=b.new_context(viewport={'width':390,'height':844});page=c.new_page();page.set_default_timeout(10000);page.goto(url);page.get_by_text('Ready. Data stored only on this device.').wait_for();page.get_by_text('Local archive (optional)').click();page.locator('#archiveToken').fill(token);return c,page
            def click(p,n):p.get_by_role('button',name=n,exact=True).click()
            tc,tech=client('technician');oc,owner=client('owner')
            click(tech,'Start next assignment');click(tech,'Simulate arrival at point')
            for task in ('ground','whole','detail'):
                im=Image.new('RGB',(640,480),'#a8b38c');d=ImageDraw.Draw(im)
                for x in range(0,640,20):
                    for y in range(0,480,20):
                        if (x//20+y//20)%2==0:d.rectangle((x,y,x+19,y+19),fill='#285a32')
                d.text((10,10),task,fill='white');path=root/(task+'.png');im.save(path)
                tech.locator('#capture').set_input_files(str(path));tech.get_by_text('Basic technical quality check passed.',exact=False).wait_for();click(tech,'Save picture and continue');tech.get_by_text('Saved on this device. Not synced.').wait_for()
            click(tech,'Send saved records to archive');tech.get_by_text('Local originals retained.',exact=False).wait_for()
            assert len(a.export_vision())==1 and a.export_vision()[0]['status']=='review_required'
            click(owner,'Retrieve authorized archive records');owner.get_by_text('additional authorized records',exact=False).wait_for();click(owner,'Office review');owner.locator('#visionRefresh').click();owner.get_by_text('Local model candidate — review required').wait_for();assert 'bassia scoparia' in owner.locator('#screen').inner_text()
            tech.locator('#visionRefresh').click();tech.get_by_text('Owner access required').wait_for();assert tech.locator('[data-model-finding]').count()==0
            # Force a busy operation: invalidation must not depend on a full render.
            owner.evaluate('restoring=true');owner.locator('#archiveToken').fill('technician');assert owner.locator('[data-model-finding]').count()==0 and owner.get_by_text('Local model candidate — review required',exact=True).count()==0;owner.evaluate('restoring=false');
            owner.locator('#visionRefresh').click();owner.get_by_text('Owner access required').wait_for();assert owner.locator('[data-model-finding]').count()==0 and owner.get_by_text('Local model candidate — review required',exact=True).count()==0
            print('PASS: actual image capture, automatic paired inference through test stub, owner display, technician denial, token change clears results; no automated clearance')
            b.close()
    finally:s.shutdown();s.server_close()
