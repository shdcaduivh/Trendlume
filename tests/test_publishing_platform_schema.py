from src.domain.enums import CredentialType, PlatformType
from src.schemas.publishing import CredentialCreate, SocialAccountCreate


def test_official_oauth_platforms_are_accepted_for_future_account_binding():
    credential = CredentialCreate(
        platform=PlatformType.YOUTUBE,
        credential_type=CredentialType.OAUTH,
        payload={"access_token": "test-token", "scope": "youtube.upload"},
    )
    account = SocialAccountCreate(
        platform=PlatformType.TIKTOK,
        account_name="TikTok 官方测试账号",
        credential_id="cred_tiktok_test",
    )

    assert credential.platform is PlatformType.YOUTUBE
    assert credential.credential_type is CredentialType.OAUTH
    assert account.platform is PlatformType.TIKTOK
