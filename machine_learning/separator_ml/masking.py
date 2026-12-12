import numpy as np


def sample_masks(known, rng, mode="uniform", frequency=None):
    hidden = np.zeros_like(known, dtype=bool)
    for i, row in enumerate(known):
        indices = np.flatnonzero(row)
        if len(indices) < 2:
            continue
        if mode == "target_conditioned":
            p = 1 / np.sqrt(np.maximum(frequency[indices], 1))
            p = p / p.sum()
            chosen = rng.choice(indices, p=p, size=1)
        else:
            chosen = rng.choice(
                indices, size=int(rng.integers(1, len(indices))), replace=False
            )
        hidden[i, chosen] = True
    return hidden
