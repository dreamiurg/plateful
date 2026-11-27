"""One fast pass: largest part first, each on the first plate where it fits."""


def run(engine, *, time_budget, rng):
    return engine.greedy()
