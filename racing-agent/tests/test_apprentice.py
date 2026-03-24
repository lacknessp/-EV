"""Unit tests for apprentice claim detection."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from engine.apprentice import detect_apprentice_claim


def test_no_claim():
    assert detect_apprentice_claim("B Button") == 0.0
    assert detect_apprentice_claim("") == 0.0
    assert detect_apprentice_claim("S Cooper") == 0.0


def test_a1_claim():
    assert detect_apprentice_claim("Z Moore (a1)") == 3.0
    assert detect_apprentice_claim("J Smith a1") == 3.0


def test_a2_claim():
    assert detect_apprentice_claim("Z Moore (a2)") == 2.0


def test_a3_claim():
    assert detect_apprentice_claim("J Lee (a3)") == 1.5


def test_a4_claim():
    assert detect_apprentice_claim("T Brown (a4)") == 0.5


def test_nonstandard_a1_5():
    # a1.5 → between a1 and a2 → maps to 1.5
    assert detect_apprentice_claim("J Green (a1.5)") == 1.5


def test_case_insensitive():
    assert detect_apprentice_claim("J Smith (A2)") == 2.0


def test_space_in_claim():
    assert detect_apprentice_claim("J Smith (a 3)") == 1.5
