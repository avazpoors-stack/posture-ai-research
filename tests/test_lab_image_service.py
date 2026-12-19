import io

import pytest
from PIL import Image

from conftest import solid_photo, synthetic_photo
from posture_ai.lab.contracts import QualityStatus
from posture_ai.lab.image_service import ImageRejected, assess_quality, load_image


def test_good_photo_is_measurable():
    loaded = load_image(synthetic_photo())
    quality = assess_quality(loaded.image)
    assert quality.status in {QualityStatus.Q2_ACCEPTABLE, QualityStatus.Q3_PROTOCOL_COMPLIANT}
    assert "resolution_too_low" not in quality.reasons
    assert quality.width == 1200 and quality.height == 1800


def test_tiny_image_is_q0():
    quality = assess_quality(load_image(synthetic_photo(width=300, height=400)).image)
    assert quality.status is QualityStatus.Q0_UNUSABLE
    assert "resolution_too_low" in quality.reasons


def test_mid_resolution_image_requires_retake():
    quality = assess_quality(load_image(synthetic_photo(width=700, height=950)).image)
    assert quality.status is QualityStatus.Q1_RETAKE_REQUIRED
    assert "resolution_below_q2_minimum" in quality.reasons


def test_featureless_image_has_low_contrast():
    quality = assess_quality(load_image(solid_photo()).image)
    assert quality.status is QualityStatus.Q1_RETAKE_REQUIRED
    assert "low_contrast" in quality.reasons


def test_dark_image_is_flagged_underexposed():
    quality = assess_quality(load_image(solid_photo(colour=12)).image)
    assert "underexposed" in quality.reasons


def test_exif_orientation_is_normalized_and_metadata_dropped():
    image = Image.new("RGB", (1200, 1800), (180, 180, 180))
    exif = image.getexif()
    exif[274] = 6  # rotate 90 degrees on display
    exif[34853] = {1: "N"}  # GPS block placeholder
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", exif=exif)
    loaded = load_image(buffer.getvalue())
    assert loaded.exif_orientation_applied is True
    assert (loaded.width, loaded.height) == (1800, 1200)
    assert not loaded.image.getexif().get(34853)


def test_unsupported_format_is_rejected():
    buffer = io.BytesIO()
    Image.new("RGB", (100, 100), (10, 10, 10)).save(buffer, format="TGA")
    with pytest.raises(ImageRejected, match="unsupported_format:tga"):
        load_image(buffer.getvalue())


@pytest.mark.parametrize("image_format", ["GIF", "TIFF", "BMP", "WEBP", "PNG"])
def test_phone_and_screenshot_formats_are_accepted(image_format):
    buffer = io.BytesIO()
    Image.new("RGB", (300, 500), (120, 130, 140)).save(buffer, format=image_format)
    loaded = load_image(buffer.getvalue())
    assert loaded.image.mode == "RGB"
    assert (loaded.width, loaded.height) == (300, 500)


def test_heic_from_a_samsung_phone_is_accepted():
    pillow_heif = pytest.importorskip("pillow_heif")
    pillow_heif.register_heif_opener()
    buffer = io.BytesIO()
    Image.new("RGB", (1080, 1920), (170, 160, 150)).save(buffer, format="HEIF", quality=70)
    loaded = load_image(buffer.getvalue())
    assert loaded.image_format in {"HEIF", "HEIC"}
    assert (loaded.width, loaded.height) == (1080, 1920)


def test_size_limit_is_generous_and_configurable():
    buffer = io.BytesIO()
    Image.new("RGB", (400, 600), (90, 90, 90)).save(buffer, format="JPEG")
    data = buffer.getvalue()
    assert load_image(data).image.size  # default budget accepts it
    with pytest.raises(ImageRejected, match="image_too_large"):
        load_image(data, max_bytes=len(data) - 1)
    with pytest.raises(ImageRejected, match="image_too_many_pixels"):
        load_image(data, max_pixels=10)


@pytest.mark.parametrize("payload", [b"", b"not an image at all"])
def test_invalid_bytes_are_rejected(payload):
    with pytest.raises(ImageRejected):
        load_image(payload)
