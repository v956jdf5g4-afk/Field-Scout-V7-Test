"""Start isolated local prototype. Standard library only; no cloud or paid APIs."""
import argparse,secrets,webbrowser,json
from pathlib import Path
from archive import Archive,make_server
from monitor import Monitor
def run():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--data-dir",type=Path,default=None);p.add_argument("--port",type=int,default=None);p.add_argument("--no-browser",action="store_true");p.add_argument("--private-lan-ip",help="Explicit private IPv4 address for a synthetic HTTPS test only");p.add_argument("--tls-cert",type=Path);p.add_argument("--tls-key",type=Path);p.add_argument("--registry",type=Path,help="Existing validated synthetic private registry");p.add_argument("--assignment-scopes",type=Path,help="Local JSON owner and technician visit ID lists");p.add_argument('--device-access',type=Path,help='Existing individually revocable synthetic credentials; disables temporary shared tokens');a=p.parse_args()
    if bool(a.tls_cert)!=bool(a.tls_key) or (a.private_lan_ip and not a.tls_cert):p.error("Private LAN requires a trusted TLS certificate and key")
    if bool(a.registry)!=bool(a.assignment_scopes):p.error('Private registry and explicit assignment scopes must be supplied together')
    if a.device_access and not a.registry:p.error('Device credentials require private registry mode')
    if a.data_dir is None:a.data_dir=Path(__file__).resolve().parent/('private-synthetic-data' if a.registry else 'synthetic-data')
    a.data_dir.mkdir(parents=True,exist_ok=True)
    if a.port is None:a.port=8766 if a.registry else 8765
    archive=monitor=registry=scopes=private_evidence=private_monitor=device_access=None
    if a.registry:
        from private_registry import PrivateRegistry
        from private_evidence import PrivateEvidence
        registry=PrivateRegistry(a.registry,read_only=True);scopes=json.loads(a.assignment_scopes.read_text(encoding='utf-8'))
        private_evidence=PrivateEvidence(a.data_dir/'private-evidence-092.sqlite3',registry)
        from private_monitor import PrivateMonitor
        private_monitor=PrivateMonitor(private_evidence,a.data_dir/'private-monitor-093.sqlite3')
        if a.device_access:
            from device_access import DeviceAccess
            device_access=DeviceAccess(a.device_access,registry,read_only=True)
    else:
        archive=Archive(a.data_dir/'synthetic-archive-05.sqlite3');monitor=Monitor(archive.path,a.data_dir/'synthetic-monitor-071.sqlite3')
    owner=secrets.token_urlsafe(24);tech=secrets.token_urlsafe(24)
    try:server=make_server(archive,owner,tech,port=a.port,monitor=monitor,bind_ip=a.private_lan_ip or "127.0.0.1",tls_cert=a.tls_cert,tls_key=a.tls_key,assignment_registry=registry,assignment_scopes=scopes,private_evidence=private_evidence,private_monitor=private_monitor,device_access=device_access)
    except OSError as e:raise SystemExit("Cannot start local prototype on the selected port. Close the conflicting process or explicitly select a test port; changing the port creates a different browser storage origin.") from e
    url=f"{'https' if a.tls_cert else 'http'}://{a.private_lan_ip or '127.0.0.1'}:{server.server_port}/"+("private/" if registry else "")
    credentials="Individually issued device credentials required. Shared tokens disabled." if device_access else f"Owner token: {owner}\nTechnician token: {tech}"
    print(f"Local synthetic test only: {url}\n{credentials}\nData directory: {a.data_dir.resolve()}\nUse fictional test data only. Do not expose this server to the internet. Keep this window open.",flush=True)
    if not a.no_browser:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=="__main__":run()
