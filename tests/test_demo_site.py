"""演示站点本身的行为（标准库 urllib，不需要浏览器）。"""

import json
import threading
import urllib.error
import urllib.request

import pytest

from demo_site.server import DemoState, create_server


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


@pytest.fixture(scope="module")
def site():
    state = DemoState("demo", "demo123")
    server = create_server("127.0.0.1", 0, state)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield state, f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
    server.server_close()


def send(request):
    """发送请求；3xx 跳转不自动跟随，而是作为带 headers 的响应返回。"""
    try:
        return urllib.request.build_opener(NoRedirect).open(request, timeout=5)
    except urllib.error.HTTPError as exc:
        if exc.code < 400:
            return exc
        raise


def get(url, cookie=None):
    headers = {"Cookie": cookie} if cookie else {}
    return send(urllib.request.Request(url, headers=headers))


def post(url, data=b"", cookie=None):
    request = urllib.request.Request(url, data=data, method="POST")
    if cookie:
        request.add_header("Cookie", cookie)
    return send(request)


def login(base):
    response = post(base + "/login", b"username=demo&password=demo123")
    return response.headers["Set-Cookie"].split(";")[0]


def test_dashboard_without_session_redirects_to_login(site):
    _, base = site

    response = get(base + "/")

    assert response.code == 302
    assert response.headers["Location"] == "/login"


def test_login_sets_http_only_session_cookie(site):
    _, base = site

    response = post(base + "/login", b"username=demo&password=demo123")

    assert response.code == 303
    set_cookie = response.headers["Set-Cookie"]
    assert set_cookie.startswith("sid=")
    assert "HttpOnly" in set_cookie


def test_wrong_password_is_rejected(site):
    state, base = site
    login_count_before = state.login_count

    with pytest.raises(urllib.error.HTTPError) as excinfo:
        urllib.request.urlopen(base + "/login", b"username=demo&password=wrong", timeout=5)

    assert excinfo.value.code == 401
    assert state.login_count == login_count_before  # 未创建新会话


def test_dashboard_shows_current_value_to_logged_in_user(site):
    _, base = site

    html = get(base + "/", login(base)).read().decode("utf-8")

    assert '<span id="metric-value">100</span>' in html


def test_change_endpoint_updates_value(site):
    state, base = site
    cookie = login(base)

    assert json.loads(get(base + "/change?to=250", cookie).read()) == {"value": 250}
    assert json.loads(get(base + "/change?by=5").read()) == {"value": 255}
    assert json.loads(post(base + "/change").read()) == {"value": 256}
    assert state.value == 256

    html = get(base + "/", cookie).read().decode("utf-8")
    assert '<span id="metric-value">256</span>' in html


def test_logout_invalidates_session(site):
    _, base = site
    cookie = login(base)
    post(base + "/logout", cookie=cookie)

    response = get(base + "/", cookie)

    assert response.code == 302
    assert response.headers["Location"] == "/login"
