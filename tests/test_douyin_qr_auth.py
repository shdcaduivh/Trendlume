from src.providers.publishing.auth_service import (
    _has_douyin_login_cookie,
    _is_douyin_creator_url,
)


def test_douyin_qr_login_cookie_ignores_anonymous_tracking_cookie():
    assert not _has_douyin_login_cookie([{"name": "sid_tt", "value": "anonymous"}])
    assert not _has_douyin_login_cookie([{"name": "passport_auth_status", "value": "0"}])
    assert _has_douyin_login_cookie([{"name": "sessionid_ss", "value": "logged-in"}])
    assert _has_douyin_login_cookie([{"name": "passport_auth_status", "value": "1"}])


def test_douyin_qr_login_accepts_current_creator_center_routes():
    assert _is_douyin_creator_url("https://creator.douyin.com/")
    assert _is_douyin_creator_url("https://creator.douyin.com/creator-micro/content/manage")
    assert not _is_douyin_creator_url("https://www.douyin.com/")
