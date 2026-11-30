from playwright.sync_api import sync_playwright
from pathlib import Path
import os
import tempfile, threading, http.server, functools, json
ROOT=Path(__file__).resolve().parent
class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=str(ROOT)))
threading.Thread(target=server.serve_forever,daemon=True).start()
url=f'http://127.0.0.1:{server.server_port}/index.html'
with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.environ.get('PLAYWRIGHT_CHROMIUM_EXECUTABLE') or ('/usr/bin/chromium' if Path('/usr/bin/chromium').exists() else None),headless=True,args=['--no-sandbox','--disable-dev-shm-usage'])
    c=browser.new_context(viewport={'width':390,'height':844},accept_downloads=True)
    page=c.new_page(); errors=[]; page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(url); page.get_by_text('Ready. Data stored only on this device.').wait_for()
    assert page.evaluate('assign({x:50,y:50,accuracy:4,age:0})')=='DEMO-A'
    assert page.evaluate('assign({x:99,y:50,accuracy:15,age:0})') is None
    assert page.evaluate('assign({x:50,y:50,accuracy:4,age:61})') is None
    assert page.evaluate('assign({x:50,y:50,accuracy:26,age:0})') is None
    assert page.evaluate('assign({x:50,y:50,accuracy:4,age:0},[FIELDS[0],{...FIELDS[0],id:"other"}])') is None
    print('PASS: conservative synthetic field assignment (5 cases)')
    page.get_by_role('button',name='Start next assignment').click(); page.get_by_role('button',name='Simulate uncertain location').click(); assert 'Location uncertain' in page.locator('#status').inner_text(); page.get_by_role('button',name='Simulate arrival in field').click()
    def sample():
        page.get_by_role('button',name='Use sample picture (simulation)').click(); page.get_by_role('button',name='Save picture and continue').click(); page.get_by_text('Saved on this device. Not synced.').wait_for()
    sample(); page.reload(); page.get_by_text('Ready. Data stored only on this device.').wait_for(); page.get_by_role('button',name='Start next assignment').click(); page.get_by_role('button',name='Simulate arrival in field').click(); assert 'Step 2 of 3' in page.locator('#screen').inner_text(); sample(); sample(); page.get_by_role('heading',name='Collection complete').wait_for()
    print('PASS: guided capture, receipt, reload and resume, completion')
    page.get_by_role('button',name='Next assignment').click(); page.get_by_role('button',name='Start next assignment').click(); page.get_by_role('button',name='Simulate arrival in field').click(); page.get_by_role('button',name='Cannot complete / need help').click(); page.get_by_text('No additional safe, incomplete assignments available.').wait_for(); page.get_by_role('button',name='Office review').click(); assert 'Entry status unknown' in page.locator('#screen').inner_text(); assert 'Collector requested assistance' in page.locator('#screen').inner_text(); page.get_by_role('button',name='Mark help reviewed; resume collection').click(); page.get_by_text('Evidence incomplete; no agronomic conclusion.').wait_for();
    print('PASS: unsafe field held, help request persisted and resumable')
    page.get_by_role('button',name='Collect evidence').click(); page.get_by_role('button',name='Start next assignment').click(); page.get_by_role('button',name='Simulate arrival in field').click(); sample(); sample(); sample(); page.get_by_role('button',name='Office review').click(); assert 'SIMULATED: Routine follow-up indicated' in page.locator('#screen').inner_text(); assert 'No chemical recommendation' in page.locator('#screen').inner_text(); page.get_by_role('textbox',name='Professional judgment').fill('Synthetic judgment: request history.'); page.get_by_role('button',name='Save judgment (does not authorize treatment)').click(); page.get_by_text('Prior judgment: Synthetic judgment: request history.').wait_for()
    print('PASS: simulated routine and exception analysis; judgment stored')
    page.get_by_text('Data and recovery').click()
    with tempfile.TemporaryDirectory() as d:
        with page.expect_download() as dl: page.get_by_role('button',name='Export full backup').click()
        backup=Path(d)/'backup.json'; dl.value.save_as(str(backup)); data=json.loads(backup.read_text()); assert len(data['events'])==9 and sum(e['type']=='photo' for e in data['events'])==6; assert all(e['photo'].startswith('data:image/svg+xml;base64,') for e in data['events'] if e['type']=='photo')
        c2=browser.new_context(viewport={'width':390,'height':844}); b=c2.new_page(); b.goto(url); b.get_by_text('Ready. Data stored only on this device.').wait_for(); b.get_by_text('Data and recovery').click(); b.locator('#import').set_input_files(str(backup)); b.get_by_text('Restore complete: 9 additional records. Nothing removed.').wait_for(); b.locator('#import').set_input_files(str(backup)); b.get_by_text('Restore complete: 0 additional records. Nothing removed.').wait_for(); b.get_by_role('button',name='Office review').click(); b.get_by_text('Prior judgment: Synthetic judgment: request history.').wait_for(); data['events'][0]['at']='2027-01-01T00:00:00Z'; bad=Path(d)/'bad.json'; bad.write_text(json.dumps(data)); b.locator('#import').set_input_files(str(bad)); b.get_by_text('Restore rejected: Conflicting event ID. Existing records unchanged.').wait_for(); c2.close()
    print('PASS: full backup with six originals; clean restore, repeat restore and conflict rejection')
    page.evaluate('navigator.serviceWorker.ready'); page.wait_for_function('!!navigator.serviceWorker.controller'); c.set_offline(True); page.reload(); page.get_by_text('Ready. Data stored only on this device.').wait_for(); page.get_by_role('button',name='Office review').click(); page.get_by_text('Prior judgment: Synthetic judgment: request history.').wait_for(); c.set_offline(False)
    print('PASS: service-worker offline reload, retained evidence and judgment')
    assert not errors,errors
    print('PASS: no uncaught browser errors; Chromium 390px mobile viewport (not actual iPhone)')
    browser.close()
server.shutdown()
