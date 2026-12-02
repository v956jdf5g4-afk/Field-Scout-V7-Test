"""Actual two technician browser profiles with different credential scopes."""
import tempfile,threading,json
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from archive import make_server
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from device_access import DeviceAccess
from test_private_registry import fixture

with tempfile.TemporaryDirectory() as tmp:
    p=Path(tmp);r=PrivateRegistry(p/'r.sqlite');m=fixture();r.append(m);e=PrivateEvidence(p/'e.sqlite',r);d=DeviceAccess(p/'credentials.sqlite',r);v1,v2=m['visits'][:2];scope={'owner':{v['id'] for v in m['visits']},'technician':{v1['id'],v2['id']}};a=d.issue('technician',[v1['id']],scope['technician']);b=d.issue('technician',[v2['id']],scope['technician']);s=make_server(None,'unused-owner','unused-tech',assignment_registry=r,assignment_scopes=scope,private_evidence=e,device_access=DeviceAccess(d.path,r,read_only=True));th=threading.Thread(target=s.serve_forever,daemon=True);th.start();url=f'http://127.0.0.1:{s.server_port}/private/'
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True);pages=[browser.new_page(viewport={'width':390,'height':844}) for _ in range(2)];errors=[]
            for page in pages:page.on('pageerror',lambda err:errors.append(str(err)));page.goto(url);expect(page.locator('#status')).to_contain_text('Ready.')
            def connect(page,credential,expected='Sync complete:'):
                page.locator('#token').fill(credential);page.locator('#sync').click();expect(page.locator('#status')).to_contain_text(expected)
            p1,p2=pages;connect(p1,a['token']);connect(p2,b['token']);assert p1.evaluate('profile.deviceId')==a['deviceId'];assert p2.evaluate('profile.deviceId')==b['deviceId'];assert p1.evaluate('profile.active')==[v1['id']];assert p2.evaluate('profile.active')==[v2['id']]
            connect(p1,b['token'],'already enrolled in another role or registry or device credential');assert p1.evaluate('profile.active')==[v1['id']]
            replacement=d.renew(a['deviceId'],scope);connect(p1,replacement['token']);assert p1.evaluate('profile.deviceId')==a['deviceId'];assert p1.evaluate('profile.active')==[v1['id']]
            connect(p1,a['token'],'Authentication required');updated=d.renew(a['deviceId'],scope,visits=[v2['id']]);connect(p1,updated['token']);assert p1.evaluate('profile.active')==[v2['id']];assert p1.evaluate('Object.keys(profile.history).length')==2;d.revoke(a['deviceId']);connect(p1,updated['token'],'Authentication required');assert p1.evaluate('profile.active')==[v2['id']];connect(p2,b['token']);assert p2.evaluate('profile.active')==[v2['id']]
            assert not errors,errors;browser.close()
        print('PASS: scoped individual technician profiles, same-role credential switch denial, stable renewal, revoked-token denial, preserved cached records')
    finally:s.shutdown();s.server_close();th.join()
