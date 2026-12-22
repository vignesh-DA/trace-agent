def confidence(
    score: float,
    *,
    integrity: bool,
    temporal: bool,
    contradiction: bool,
    challenged: bool,
    missing: bool,
) -> float:
    """Each independent check can only lower the final score."""
    return max(
        0,
        min(
            score,
            1 if integrity else 0,
            1 if temporal else 0.30,
            0.40 if contradiction else 1,
            1 if challenged else 0.45,
            0.55 if missing else 1,
        ),
    )


def recovered(
    *,
    healthy_seconds: int,
    flaps: int,
    lag: float,
    failures: int,
    explained: bool,
    window: int = 300,
) -> bool:
    return healthy_seconds >= window > 0 and flaps == lag == failures == 0 and explained
