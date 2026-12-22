"""Mobile browser entry and security invariants, using disposable synthetic data."""
import base64
import os
from pathlib import Path
import struct
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

with tempfile.TemporaryDirectory() as directory:
    os.environ.update(DATA_DIR=directory, APP_USER="owner",
                      APP_PASSWORD="mobile-test-fixture-password")
    import server
    from mobile_portal import ASSETS
    client = server.app.test_client()
    owner = {"Authorization": "Basic " + base64.b64encode(
        b"owner:mobile-test-fixture-password").decode()}
    def assert_mobile_head(resp):
        assert resp.status_code == 200
        assert resp.headers["Cache-Control"] == "private, no-store"
        source = resp.get_data(as_text=True)
        for tag in ('rel="manifest" href="/osk.webmanifest"', 'rel="apple-touch-icon"',
                    'href="/osk-mobile.css"'):
            assert source.count(tag) == 1, tag
    for route in ("/", "/companies/", "/references/", "/admin/manager-desk/"):
        assert client.get(route).status_code == 302, route
        assert_mobile_head(client.get(route, headers=owner))
    assert_mobile_head(client.get("/login"))
    for route, (_, mime) in ASSETS.items():
        response = client.get(route)
        assert response.status_code == 200 and response.mimetype == mime
        assert response.headers["X-Content-Type-Options"] == "nosniff"
    manifest = client.get("/osk.webmanifest").get_json(force=True)
    assert manifest["id"] == manifest["scope"] == manifest["start_url"] == "/"
    assert manifest["display"] == "standalone"
    for icon in manifest["icons"]:
        data = client.get(icon["src"]).data
        size = struct.unpack(">II", data[16:24])
        assert data.startswith(b"\x89PNG\r\n\x1a\n") and icon["sizes"] == "%sx%s" % size
    assert {i["purpose"] for i in manifest["icons"]} == {"any", "maskable"}
    assert client.get("/api/records").status_code == 401
    assert client.get("/access.js").status_code == 401
    assert client.get("/api/admin/manager-desk/snapshot").status_code == 401
    assert "/api/records" not in ASSETS and len(ASSETS) == 6
    print("PASS: PWA manifest/icons are public, private pages stay no-store, private API and assets require sign-in")
