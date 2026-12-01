"""Actual Chromium, two independent contexts; all images and fields fictional."""
import tempfile,threading
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from archive import Archive,make_server
from private_registry import PrivateRegistry
from private_evidence import PrivateEvidence
from private_monitor import PrivateMonitor
from test_private_registry import fixture
from test_private_monitor import pairs

with tempfile.TemporaryDirectory() as d:
    r=PrivateRegistry(Path(d)/"registry.sqlite");manifest=fixture();r.append(manifest);a=PrivateEvidence(Path(d)/"source.sqlite",r);v1,v2=manifest["visits"][:2];pairs(a,manifest,v1)
    m=PrivateMonitor(a,Path(d)/"monitor.sqlite");scope={v1["id"],v2["id"]}
    s=make_server(None,"owner-token","tech-token",assignment_registry=r,assignment_scopes={"owner":{v["id"] for v in manifest["visits"]},"technician":scope},private_evidence=a,private_monitor=m);th=threading.Thread(target=s.serve_forever,daemon=True);th.start()
    url=f"http://127.0.0.1:{s.server_port}/private/monitor"
    try:
        with sync_playwright() as p:
            b=p.chromium.launch(headless=True);owner=b.new_page(viewport={"width":900,"height":900});tech=b.new_page(viewport={"width":390,"height":844})
            errors=[]
            for page in (owner,tech):page.on("pageerror",lambda e:errors.append(str(e)));page.goto(url)
            def connect(page,token):
                page.locator("#token").fill(token);page.get_by_role("button",name="Connect / refresh").click()
                expect(page.locator("#status")).to_contain_text("Connected as")
            def saved(page):expect(page.locator("#status")).to_have_text("Saved to independent monitoring ledger.")
            connect(tech,"tech-token");expect(tech.locator("img").first).to_have_attribute("src",__import__("re").compile("^blob:"));tech.get_by_label("Unique station ID").fill("FS-001");tech.get_by_text("Both views depict the same marked plant.",exact=True).click();tech.get_by_text("Assigned and permitted station was placed safely (simulation).",exact=True).click();tech.get_by_role("button",name="Register station").click();saved(tech);expect(tech.get_by_text("Awaiting initial office review.")).to_be_visible()
            connect(owner,"owner-token");owner.get_by_label("Initial measured height in mm (optional)").fill("10");owner.get_by_text("I confirm both original views depict the same marked plant.",exact=True).click();owner.get_by_role("button",name="Complete initial review").click();saved(owner)
            owner.get_by_role("button",name="Assign follow-up").click();saved(owner)
            connect(tech,"tech-token");expect(tech.get_by_text("Find station FS-001")).to_be_visible();expect(tech.get_by_text("Remote identification queue")).to_have_count(0);expect(tech.get_by_text("Decision deadline",exact=False)).to_have_count(0)
            # Ingest the later paired collection through the normal archive boundary.
            pairs(a,manifest,v2,10)
            tech.get_by_role("button",name="Connect / refresh").click();expect(tech.locator("#status")).to_contain_text("Connected as technician")
            tech.get_by_label("Enter the station ID you located").fill("FS-001");tech.get_by_text("I compared the previous photographs.",exact=True).click();tech.get_by_role("button",name="Submit follow-up").click();saved(tech)
            owner.get_by_role("button",name="Connect / refresh").click();expect(owner.get_by_text("Repeat evidence awaiting identity review")).to_be_visible()
            owner.get_by_label("Measured height in mm (optional)").fill("45");owner.get_by_text("I verified this is the same marked plant and the two new views depict it.",exact=True).click();owner.get_by_role("button",name="Confirm same plant").click();saved(owner)
            owner.get_by_label("Correct / confirm species").fill("Kochia");owner.get_by_role("button",name="Save confirmed identification").click();saved(owner);expect(owner.get_by_text("FS-001 · Kochia",exact=True)).to_be_visible();expect(owner.get_by_text("Observed change: 5.00 mm/day",exact=False)).to_be_visible()
            owner.reload();expect(owner.locator("#app")).to_be_empty();connect(owner,"owner-token");expect(owner.get_by_text("FS-001 · Kochia",exact=True)).to_be_visible()
            tech.get_by_role("button",name="Connect / refresh").click();expect(tech.get_by_role("button",name="Report retrieval")).to_be_visible();tech.get_by_label("Station ID retrieved").fill("FS-001");tech.get_by_text("I physically retrieved the exact station (simulation).",exact=True).click();tech.get_by_role("button",name="Report retrieval").click();saved(tech)
            owner.get_by_role("button",name="Connect / refresh").click();expect(owner.get_by_role("button",name="Retire station")).to_be_visible();owner.get_by_text("Confirm reported station retrieval",exact=True).click();owner.get_by_role("button",name="Retire station").click();saved(owner)
            owner.locator("#token").fill("tech-token");expect(owner.locator("#app")).to_be_empty();expect(owner.locator("img")).to_have_count(0);owner.get_by_role("button",name="Connect / refresh").click();expect(owner.get_by_text("No assigned repeat tasks.")).to_be_visible();expect(owner.get_by_text("FS-001 · Kochia",exact=True)).to_have_count(0)
            assert not errors,errors
            b.close()
        print("PASS: private scoped technician station placement, initial office review, paired evidence to unknown plant track, deadline-limited assignment, two-context follow-up, verified identity, retrospective label, measured growth, retrieval, retirement, reload and credential invalidation")
    finally:s.shutdown();s.server_close();th.join()
