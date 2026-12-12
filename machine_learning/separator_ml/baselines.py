import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from threadpoolctl import threadpool_limits


def features(x, target):
    other = np.delete(x, target, axis=1)
    return np.concatenate([other, np.isnan(other).astype(float)], axis=1)


def fit_baselines(x):
    models = []
    for j in range(x.shape[1]):
        valid = np.isfinite(x[:, j]) & (np.isfinite(x).sum(axis=1) >= 2)
        model = HistGradientBoostingRegressor(
            max_iter=100, max_leaf_nodes=15, l2_regularization=1, random_state=42
        )
        with threadpool_limits(limits=1):
            model.fit(features(x[valid], j), x[valid, j])
        models.append(model)
    return models
