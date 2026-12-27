from haizflow.pipeline.huaha_detector import expand_subtitle_box
import pytest

def test_padding_is_four_source_pixels_and_clipped():
    assert expand_subtitle_box((10, 20, 30, 10), 1000, 500) == pytest.approx((9.6, 19.2, 30.8, 11.6))
    assert expand_subtitle_box((0, 0, 100, 100), 1920, 1080) == pytest.approx((0, 0, 100, 100))
