"""Real-origin browser integration. Requires Chromium and a normal loopback origin."""
import os,tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright
from archive import Archive,make_server
with tempfile.TemporaryDirectory() as tmp:
    archive=Archive(Path(tmp)/'db.sqlite3');server=make_server(archive,'owner-test','technician-test');threading.Thread(target=server.serve_forever,daemon=True).start();url=f'http://127.0.0.1:{server.server_port}/'
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
            def client(token):
                c=b.new_context(viewport={'width':390,'height':844});page=c.new_page();page.set_default_timeout(10000);page.goto(url);page.get_by_text('Ready. Data stored only on this device.').wait_for();page.get_by_text('Local archive (optional)').click();page.locator('#archiveToken').fill(token);return c,page
            def click(page,name):page.get_by_role('button',name=name,exact=True).click()
            def send(page):click(page,'Send saved records to archive');page.get_by_text('Local originals retained.',exact=False).wait_for()
            def pull(page):click(page,'Retrieve authorized archive records');page.get_by_text('additional authorized records',exact=False).wait_for()
            tc,tech=client('technician-test');oc,owner=client('owner-test')
            click(tech,'Start next assignment');click(tech,'Simulate arrival at point');click(tech,'Use sample picture (simulation)');click(tech,'Save picture and continue');tech.get_by_text('Saved on this device. Not synced.').wait_for();click(tech,'Cannot complete / need help');tech.get_by_text('Today’s work').wait_for();send(tech);pull(owner);assert owner.evaluate('events.length')==2
            click(owner,'Office review');owner.get_by_text('Collector requested assistance',exact=False).wait_for();click(owner,'Mark help reviewed; resume collection');send(owner);pull(tech);assert tech.evaluate('events.some(e=>e.type==="resolved")');click(tech,'Start next assignment');click(tech,'Simulate arrival at point');assert 'Step 2 of 3' in tech.locator('#screen').inner_text()
            for _ in range(2):click(tech,'Use sample picture (simulation)');click(tech,'Save picture and continue');tech.get_by_text('Saved on this device. Not synced.').wait_for()
            click(tech,'Simulate arrival at point');
            for _ in range(3):click(tech,'Use sample picture (simulation)');click(tech,'Save picture and continue');tech.get_by_text('Saved on this device. Not synced.').wait_for()
            send(tech);pull(owner);assert owner.evaluate('photos(VISITS[0]).length')==6;click(owner,'Office review');owner.get_by_role('textbox',name='Professional judgment').fill('Synthetic owner judgment');click(owner,'Save judgment (does not authorize treatment)');send(owner);pull(tech);assert not tech.evaluate('events.some(e=>e.type==="review")');send(tech);assert '0 new records' in tech.locator('#archiveStatus').inner_text();print('PASS: two browser contexts, six two-site technician images, owner resolution, resume and owner-only judgment; idempotent replay')
            b.close()
    finally:server.shutdown();server.server_close()
