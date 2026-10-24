from src.services.template_catalog import template_catalog


def test_static_mode_default_is_a_static_template_for_every_supported_aspect_ratio():
    assert template_catalog.get_default_for_aspect("9:16", "static") == "static_bulletin_flash"
    assert template_catalog.get_default_for_aspect("16:9", "static") == "static_wide_bulletin"
    assert template_catalog.get_default_for_aspect("1:1", "static") == "static_square_quote"


def test_incompatible_static_mode_promotes_to_dynamic_video_template():
    template_id, content_mode = template_catalog.resolve_execution_template(
        "image_gallery_matted", content_mode="static", aspect_ratio="16:9"
    )

    assert template_id == "video_full_overlay"
    assert content_mode == "generated_video"


def test_explicit_static_template_remains_static():
    template_id, content_mode = template_catalog.resolve_execution_template(
        "static_bulletin_flash", content_mode="static", aspect_ratio="9:16"
    )

    assert template_id == "static_bulletin_flash"
    assert content_mode == "static"
