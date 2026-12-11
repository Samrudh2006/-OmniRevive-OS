import pytest
from fastapi.testclient import TestClient
from backend.app.main import app

@pytest.fixture
def client():
    return TestClient(app)

def test_frontend_root_serves_modular_html(client):
    res = client.get("/")
    assert res.status_code == 200
    text = res.text
    assert "/static/styles/main.css" in text
    assert "cfo_approvals" in text
    assert "cfo-queue-tbody" in text
    assert "view-cfo_approvals" in text
    # Ensure massive monolithic inline script blocks were unbundled
    assert "function mountComponents() {" not in text
    assert 'role="status"' in text

    # The page's scripts are all external now (CSP has no 'unsafe-inline'), so the
    # module loader lives in one of them. Follow the script tags it names and
    # check the loader still points at the modular entry.
    import re

    srcs = re.findall(r'<script[^>]+src="([^"]+)"', text)
    assert srcs, "the page names no external scripts"
    bodies = []
    for src in srcs:
        got = client.get(src.split("?")[0])
        assert got.status_code == 200, src
        bodies.append(got.text)
    joined = "\n".join(bodies)
    assert "/static/main.js" in joined
    assert 'script.type = "module"' in joined
    assert 'script.src = attempt === 0 ? modulePath' in joined
    assert "data-inline" in text
    assert "onclick=" not in text


def test_frontend_static_assets_served(client):
    # Main JS
    res_js = client.get("/static/main.js")
    assert res_js.status_code == 200
    assert "window.switchNavTab" in res_js.text
    assert "window.runBenchmarkAction" in res_js.text
    assert "refreshCfoQueueUI" in res_js.text

    # Main CSS
    res_css = client.get("/static/styles/main.css")
    assert res_css.status_code == 200
    assert len(res_css.text) > 5000

    # Modular Services
    for svc in ["apiClient.js", "recoveryService.js", "b2bVoiceService.js", "cfoService.js", "auditService.js"]:
        res_svc = client.get(f"/static/services/{svc}")
        assert res_svc.status_code == 200, f"Failed to fetch /static/services/{svc}"
        assert len(res_svc.text) > 100

    # Modular Utils
    for util in ["formatters.js", "toast.js", "audioPlayer.js"]:
        res_util = client.get(f"/static/utils/{util}")
        assert res_util.status_code == 200, f"Failed to fetch /static/utils/{util}"
        assert len(res_util.text) > 100

    # Modular Components
    for comp in ["topologyCanvas.js", "weibullChart.js", "cfoApprovalModal.js", "copilotDrawer.js", "cedarModal.js"]:
        res_comp = client.get(f"/static/components/{comp}")
        assert res_comp.status_code == 200, f"Failed to fetch /static/components/{comp}"
        assert len(res_comp.text) > 100
