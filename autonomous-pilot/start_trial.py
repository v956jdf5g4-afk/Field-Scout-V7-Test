"""One-command local synthetic trial setup; never overwrites a prior trial."""
import argparse,datetime,ipaddress,subprocess,sys
from pathlib import Path
from setup_private_trial import create_trial

def arguments(root,port,ip=None,cert=None,key=None):
    if not 1<=port<=65535:raise ValueError('Invalid port')
    if ip:
        addr=ipaddress.IPv4Address(ip)
        if not any(addr in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16')):raise ValueError('Private LAN address required')
        if not cert or not key or not Path(cert).is_file() or not Path(key).is_file():raise ValueError('Trusted certificate and key required; no insecure fallback')
    elif cert or key:raise ValueError('Supply private LAN address with certificate and key')
    args=[sys.executable,str(Path(__file__).resolve().with_name('launch.py')),'--registry',str(root/'registry.sqlite3'),'--assignment-scopes',str(root/'scopes.json'),'--data-dir',str(root/'data'),'--port',str(port)]
    if ip:args+=['--private-lan-ip',ip,'--tls-cert',str(Path(cert).resolve()),'--tls-key',str(Path(key).resolve())]
    return args

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('directory',type=Path);p.add_argument('--port',type=int,default=8766)
    p.add_argument('--test-center',type=float,nargs=2);p.add_argument('--confirm-noncustomer-permitted',action='store_true')
    p.add_argument('--private-lan-ip');p.add_argument('--tls-cert');p.add_argument('--tls-key')
    a=p.parse_args();root=a.directory.resolve()
    try:
        args=arguments(root,a.port,a.private_lan_ip,a.tls_cert,a.tls_key)
        if a.private_lan_ip and not (a.test_center and a.confirm_noncustomer_permitted):raise ValueError('Phone trial requires an explicitly permitted noncustomer test center')
        if a.test_center and not a.confirm_noncustomer_permitted:raise ValueError('Confirm permitted noncustomer location')
        import PIL,shapely
        create_trial(root,test_center=a.test_center,confirm_noncustomer_permitted=a.confirm_noncustomer_permitted)
    except (ValueError,OSError,ImportError) as e:p.error(str(e))
    return subprocess.call(args)
if __name__=='__main__':sys.exit(main())
