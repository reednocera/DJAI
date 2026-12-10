import numpy as np
import pytest

from backend.audio import _autocorrelation


@pytest.mark.parametrize('size', [1, 2, 7, 32, 99, 257])
def test_fft_autocorrelation_matches_direct_lag_products(size):
    values = np.random.default_rng(42).normal(size=size)
    expected = np.array([np.dot(values[:size-lag], values[lag:]) for lag in range(size)])
    np.testing.assert_allclose(_autocorrelation(values), expected, rtol=1e-11, atol=1e-11)


def test_endpoints_do_not_wrap_and_silence_stays_zero():
    values = np.zeros(17)
    values[0], values[-1] = 2, 3
    expected = np.zeros(17)
    expected[0], expected[-1] = 13, 6
    np.testing.assert_allclose(_autocorrelation(values), expected, atol=1e-12)
    np.testing.assert_array_equal(_autocorrelation(np.zeros(17)), np.zeros(17))
    assert _autocorrelation(np.array([])).size == 0
