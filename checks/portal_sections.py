"""Shared section styling stays on every portal page without altering permissions."""
import base64
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
with tempfile.TemporaryDirectory() as tmp:
    os.environ.update(DATA_DIR=tmp, APP_USER="design-owner", APP_PASSWORD="design-test-password-2026")
    import server
    client = server.app.test_client()
    auth = {"Authorization": "Basic " + base64.b64encode(b"design-owner:design-test-password-2026").decode()}
    paths = {
        "/companies/": "companies", "/suppliers/": "suppliers",
        "/warehouse/": "warehouse", "/requests/": "requests", "/competitors/": "competitors",
        "/references/": "references", "/training/": "training", "/admin/": "admin",
        "/admin/manager-desk/": "manager", **{p: "training" for p in server.TRAINING_PAGE_PATHS},
    }
    for path, section in paths.items():
        page = client.get(path, headers=auth)
        assert page.status_code == 200, (path, page.status_code)
        html = page.get_data(as_text=True)
        assert f'osk-{section}"' in html and 'href="/portal-sections.css"' in html, path
        assert 'src="/portal-nav.js"' in html, path
    transport = client.get("/transport/", headers=auth)
    assert transport.status_code == 200 and b'href="/portal-nav.css"' in transport.data
    assert b'html[data-section=transport]' in client.get("/portal-nav.css", headers=auth).data
    css = client.get("/portal-sections.css", headers=auth)
    assert css.status_code == 200 and css.mimetype == "text/css"
    assert client.get("/admin/manager-desk/").status_code == 302
    assert b"osk-login" in client.get("/login").data
    assert client.get("/login.css").status_code == 200
    print(f"PASS: shared styles and navigation on {len(paths) + 1} authenticated pages; independent login styling")
