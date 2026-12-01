"""Start isolated local prototype. Standard library only; no cloud or paid APIs."""
import argparse,secrets,webbrowser
from pathlib import Path
from archive import Archive,make_server
from monitor import Monitor
def run():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("--data-dir",type=Path,default=Path(__file__).resolve().parent/"synthetic-data");p.add_argument("--port",type=int,default=8765);p.add_argument("--no-browser",action="store_true");a=p.parse_args()
    a.data_dir.mkdir(parents=True,exist_ok=True)
    archive=Archive(a.data_dir/"synthetic-archive-05.sqlite3");monitor=Monitor(archive.path,a.data_dir/"synthetic-monitor-071.sqlite3")
    owner=secrets.token_urlsafe(24);tech=secrets.token_urlsafe(24)
    try:server=make_server(archive,owner,tech,port=a.port,monitor=monitor)
    except OSError as e:raise SystemExit("Cannot start local prototype on the selected port. Close the conflicting process or explicitly select a test port; changing the port creates a different browser storage origin.") from e
    url=f"http://127.0.0.1:{server.server_port}/"
    print(f"Local synthetic test only: {url}\nOwner token: {owner}\nTechnician token: {tech}\nData directory: {a.data_dir.resolve()}\nDo not expose this server to the internet. Keep this window open.",flush=True)
    if not a.no_browser:webbrowser.open(url)
    try:server.serve_forever()
    except KeyboardInterrupt:pass
    finally:server.server_close()
if __name__=="__main__":run()
