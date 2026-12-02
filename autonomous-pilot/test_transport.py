"""Actual trusted TLS handshake and hostile host/origin tests, local synthetic only."""
import json,ssl,subprocess,tempfile,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from archive import Archive,make_server
from test_archive import photo,pkg
OWNER='owner-token-0123456789abcdef'
TECH='tech-token-0123456789abcdefg'
def certificates(directory):
    root=Path(directory)
    def cmd(*args):subprocess.run(['openssl',*args],cwd=root,check=True,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
    cmd('req','-x509','-newkey','rsa:2048','-nodes','-keyout','ca.key','-out','ca.pem','-days','2','-subj','/CN=Field Scout test CA','-addext','basicConstraints=critical,CA:TRUE','-addext','keyUsage=critical,keyCertSign,cRLSign')
    cmd('req','-new','-newkey','rsa:2048','-nodes','-keyout','server.key','-out','server.csr','-subj','/CN=127.0.0.1')
    (root/'extensions.cnf').write_text('basicConstraints=critical,CA:FALSE\nkeyUsage=critical,digitalSignature,keyEncipherment\nextendedKeyUsage=serverAuth\nsubjectAltName=IP:127.0.0.1\n')
    cmd('x509','-req','-in','server.csr','-CA','ca.pem','-CAkey','ca.key','-CAcreateserial','-out','server.pem','-days','2','-extfile','extensions.cnf')
    return root/'ca.pem',root/'server.pem',root/'server.key'
class Transport(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.dir=Path(self.tmp.name);self.a=Archive(self.dir/'a.sqlite')
    def tearDown(self):self.tmp.cleanup()
    def test_unsafe_binding_refused(self):
        for kwargs in ({'bind_ip':'0.0.0.0'},{'bind_ip':'8.8.8.8'},{'bind_ip':'192.168.10.2'},{'bind_ip':'example.com'},{'tls_cert':'missing.pem'}):
            with self.assertRaises(ValueError):make_server(self.a,OWNER,TECH,**kwargs)
    def test_host_origin_guard_and_auth(self):
        s=make_server(self.a,OWNER,TECH);t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f'http://127.0.0.1:{s.server_port}'
        def get(headers):
            return urllib.request.urlopen(urllib.request.Request(url+'/api/session',headers=headers),timeout=5)
        try:
            with get({'Authorization':'Bearer '+TECH}) as r:self.assertEqual(json.load(r)['transport'],'synthetic-loopback')
            for headers in ({'Host':'attacker.invalid','Authorization':'Bearer '+TECH},{'Origin':'https://attacker.invalid','Authorization':'Bearer '+TECH}):
                with self.assertRaises(urllib.error.HTTPError) as e:get(headers)
                self.assertEqual(e.exception.code,403)
            with self.assertRaises(urllib.error.HTTPError) as e:get({})
            self.assertEqual(e.exception.code,401)
            with get({'Origin':url,'Authorization':'Bearer '+OWNER}) as r:self.assertEqual(json.load(r)['role'],'owner')
        finally:s.shutdown();s.server_close();t.join()
    def test_tls_certificate_and_roles(self):
        ca,cert,key=certificates(self.dir)
        with self.assertRaises(ValueError):make_server(self.a,'weak','short',tls_cert=cert,tls_key=key)
        s=make_server(self.a,OWNER,TECH,tls_cert=cert,tls_key=key)
        t=threading.Thread(target=s.serve_forever,daemon=True);t.start();url=f'https://127.0.0.1:{s.server_port}'
        trust=ssl.create_default_context(cafile=str(ca))
        def request(path,token=TECH,body=None,context=trust):
            r=urllib.request.Request(url+path,headers={'Authorization':'Bearer '+token},data=json.dumps(body).encode() if body is not None else None)
            with urllib.request.urlopen(r,context=context,timeout=5) as res:
                self.assertEqual(res.headers['Cache-Control'],'no-store');return json.load(res)
        try:
            with self.assertRaises(urllib.error.URLError) as e:request('/api/session',context=ssl.create_default_context())
            self.assertIsInstance(e.exception.reason,ssl.SSLCertVerificationError)
            self.assertEqual(request('/api/session')['transport'],'synthetic-tls')
            self.assertEqual(request('/api/archive/event',body=pkg(photo()))['added'],1)
            self.assertEqual(request('/api/archive/page',token=OWNER)['events'],[photo()])
            with self.assertRaises(urllib.error.HTTPError) as e:request('/api/vision')
            self.assertEqual(e.exception.code,403)
        finally:s.shutdown();s.server_close();t.join()
if __name__=='__main__':unittest.main(verbosity=2)
