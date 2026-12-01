"""Network interruption and safe replay in two actual Chromium contexts."""
import tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from archive import Archive,make_server
from test_archive import review,pkg
ALL={'DEMO-A','DEMO-B','DEMO-C'}
with tempfile.TemporaryDirectory() as tmp:
    a=Archive(Path(tmp)/'a.sqlite');s=make_server(a,'owner-token','tech-token');th=threading.Thread(target=s.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{s.server_port}/'
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True)
            def page(token):
                c=b.new_context(viewport={'width':390,'height':844},service_workers='block');x=c.new_page();x.goto(url);expect(x.locator('#status')).to_contain_text('Ready.');x.get_by_text('Local archive (optional)').click();x.locator('#archiveToken').fill(token);return x
            def click(x,name):x.get_by_role('button',name=name,exact=True).click()
            tech=page('tech-token');owner=page('owner-token')
            for name in ('Start next assignment','Simulate arrival at point','Use sample picture (simulation)','Save picture and continue'):click(tech,name)
            expect(tech.locator('#status')).to_contain_text('Saved on this device.')
            click(tech,'Cannot complete / need help');expect(tech.get_by_text('Today’s work')).to_be_visible()
            push=tech.locator('#archivePush');pull=owner.locator('#archivePull')
            calls=[]
            def interrupt(route):
                calls.append(route.request.url)
                if len(calls)==2:route.abort()
                else:route.continue_()
            tech.route('**/api/archive/event',interrupt);push.click();expect(tech.locator('#archiveStatus')).to_contain_text('1 completed receipts; 1 new records confirmed.')
            assert len(a.export(ALL)['events'])==1 and tech.evaluate('events.length')==2
            tech.unroute('**/api/archive/event',interrupt);push.click();expect(tech.locator('#archiveStatus')).to_have_text('Archive received 1 new records. Local originals retained.')
            assert len(a.export(ALL)['events'])==2
            calls.clear();owner.route('**/api/archive/page?*',interrupt);pull.click();expect(owner.locator('#archiveStatus')).to_contain_text('1 completed receipts; 1 new records confirmed.')
            assert owner.evaluate('events.length')==1
            owner.unroute('**/api/archive/page?*',interrupt);pull.click();expect(owner.locator('#archiveStatus')).to_have_text('Retrieved 1 additional authorized records. Nothing removed.')
            assert owner.evaluate('events.length')==2
            pull.click();expect(owner.locator('#archiveStatus')).to_have_text('Retrieved 0 additional authorized records. Nothing removed.')
            # A credential switch while the next page is in flight must not import its result.
            a.ingest(pkg(review()),'owner',ALL)
            owner.route('**/api/archive/page?*',lambda route:(owner.evaluate("document.querySelector('#archiveToken').value='tech-token';document.querySelector('#archiveToken').dispatchEvent(new Event('input'))"),route.continue_()))
            pull.click();expect(owner.locator('#archiveStatus')).to_contain_text('Archive credentials changed')
            assert not owner.evaluate("events.some(e=>e.type==='review')")
            b.close()
        print('PASS: interrupted upload/download, preserved partial receipts, idempotent retry and credential-change abort in Chromium')
    finally:s.shutdown();s.server_close();th.join()
