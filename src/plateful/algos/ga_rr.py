"""ga for three quarters of the time, then rr starting from ga's best layout."""

import time

from plateful.algos import ga, rr

GA_SHARE = 0.75


def run(engine, *, time_budget, rng):
    deadline = time.monotonic() + time_budget
    layout = ga.run(engine, time_budget=GA_SHARE * time_budget, rng=rng)
    return rr.run(engine, time_budget=max(0.0, deadline - time.monotonic()), rng=rng, initial=layout)
