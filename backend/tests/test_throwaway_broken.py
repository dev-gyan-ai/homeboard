def test_deliberately_broken() -> None:
    """Throwaway PR only (S0-010 AC10): an unrelated failing test must not hide the isolation job."""
    assert 1 == 2
