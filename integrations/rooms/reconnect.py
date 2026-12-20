"""Bounded, wakeable retry policy for resuming a room without blocking its game."""

import asyncio
from random import uniform
from time import monotonic


class ReconnectWindow:
    def __init__(self, seconds=45, *, attempt_limit=12):
        self.deadline = monotonic() + seconds
        self.attempt_limit = attempt_limit
        self.delay = 0.

    async def next_attempt(self, wake=None):
        """Return the time available for the next attempt, or zero when the window has ended."""
        remaining = self.deadline - monotonic()
        if remaining <= 0:
            return 0.
        delay = min(remaining, self.delay * uniform(.8, 1.2))
        self.delay = min(self.delay * 2, 6.) if self.delay else .5
        if wake is None:
            await asyncio.sleep(delay)
        elif not wake.is_set() and delay:
            try:
                await asyncio.wait_for(wake.wait(), delay)
            except TimeoutError:
                pass
        if wake is not None:
            wake.clear()
        return max(0., min(self.attempt_limit, self.deadline - monotonic()))
