"""Unit tests for statistical anomaly detection module."""

from src.anomaly_detector import AnomalyDetector
from src.money import Money


def test_anomaly_detector_baseline_and_spike():
    detector = AnomalyDetector(z_threshold=3.0, ratio_threshold=2.5)

    # Need at least 3 samples to calculate z-score
    detector.record("AWS", Money("10000.00"))
    detector.record("AWS", Money("10200.00"))
    detector.record("AWS", Money("9800.00"))
    detector.record("AWS", Money("10100.00"))

    # Normal transaction: should NOT be an anomaly
    is_anomaly, z_score, mean = detector.detect("AWS", Money("10500.00"))
    assert not is_anomaly
    assert abs(z_score) < 3.0
    assert 9900 <= mean <= 10200

    # Extreme spike: ₹100,000 when mean is ~₹10,000 (10x ratio and huge z-score)
    is_anomaly_spike, z_spike, mean_spike = detector.detect("AWS", Money("100000.00"))
    assert is_anomaly_spike
    assert z_spike >= 3.0


def test_anomaly_detector_insufficient_history():
    detector = AnomalyDetector()
    detector.record("NEW_VENDOR", Money("5000.00"))

    # Less than 3 samples -> should return False
    is_anomaly, z_score, mean = detector.detect("NEW_VENDOR", Money("50000.00"))
    assert not is_anomaly
    assert z_score == 0.0
