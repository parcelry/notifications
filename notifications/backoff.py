from datetime import timedelta

MAX_ATTEMPTS = 6


def delay_seconds(attempts, base=30):
    """Seconds to wait after the given number of failed attempts.

    30s, 1m, 2m, 4m, 8m with the default base.
    """
    if attempts < 1:
        return 0
    return base * 2 ** (attempts - 1)


def schedule(base=30, max_attempts=MAX_ATTEMPTS):
    """Delays between consecutive attempts of one delivery."""
    return [delay_seconds(n, base) for n in range(1, max_attempts)]


def exhausted(attempts, max_attempts=MAX_ATTEMPTS):
    return attempts >= max_attempts


def next_attempt_at(now, attempts, base=30):
    return now + timedelta(seconds=delay_seconds(attempts, base))
