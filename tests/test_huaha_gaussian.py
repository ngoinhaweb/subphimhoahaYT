import numpy as np
from haizflow.pipeline.huaha_gaussian import GaussianSettings, settings_from_mode, apply_bands
from haizflow.pipeline.huaha_pro import expand_bounds, refine_lines

def test_settings_and_bounds():
    assert settings_from_mode("sub-gaussian:250:120:#FF0000") == GaussianSettings(200,100,"#FF0000")
    assert settings_from_mode("sub-gaussian:0:0:invalid") == GaussianSettings(0,0,"#000000")
    assert expand_bounds((10,20,210,70), 640, 480) == (6,16,214,74)
    assert expand_bounds((0,0,5,5), 20,20) == (0,0,9,9)

def test_two_bands_leave_gap_and_outside_untouched():
    frame=np.random.default_rng(2).integers(0,256,(100,200,3),dtype=np.uint8)
    bands=[(10,50,70,10),(20,70,60,10)]
    result=apply_bands(frame,bands,GaussianSettings(200,20,"#000000"))
    assert np.array_equal(result[60:70],frame[60:70])
    assert np.array_equal(result[:50],frame[:50])
    assert not np.array_equal(result[50:60],frame[50:60])
    assert not np.array_equal(result[70:80],frame[70:80])

def test_zero_strength_and_opacity_is_identity():
    frame=np.full((60,100,3),100,dtype=np.uint8)
    assert np.array_equal(apply_bands(frame,[(10,50,60,20)],GaussianSettings(0,0)),frame)
