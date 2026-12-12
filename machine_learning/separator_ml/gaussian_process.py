"""Matérn GP benchmark on the frozen experimental regression population.

Run: machine_learning/.venv/bin/python -m separator_ml.gaussian_process
from machine_learning, or set PYTHONPATH=machine_learning from repository root.
"""
import argparse
import csv
import hashlib
import json
import warnings
from pathlib import Path

import numpy as np
from sklearn.gaussian_process import GaussianProcessRegressor
from sklearn.gaussian_process.kernels import ConstantKernel, Matern, RBF, WhiteKernel
from sklearn.impute import SimpleImputer
from sklearn.metrics import mean_absolute_error, r2_score
from sklearn.model_selection import GroupKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler
from threadpoolctl import threadpool_limits

from .baselines import features


def estimator(nu):
    covariance = (RBF(length_scale=1., length_scale_bounds=(1e-3, 1e3))
                  if nu == 'rbf' else Matern(length_scale=1.,
                  length_scale_bounds=(1e-3, 1e3), nu=nu))
    kernel = ConstantKernel(1., (1e-3, 1e3)) * covariance + WhiteKernel(.1, (1e-6, 1e2))
    return make_pipeline(
        SimpleImputer(strategy='median', keep_empty_features=True),
        StandardScaler(),
        GaussianProcessRegressor(kernel=kernel, alpha=1e-8,
                                 n_restarts_optimizer=0, random_state=42),
    )


def run(source, output, smoothness=(1.5,), folds=5):
    source, output = Path(source), Path(output)
    output.mkdir(parents=True, exist_ok=True)
    raw = (source / 'records.json').read_bytes()
    records = json.loads(raw)
    meta = json.loads((source / 'preprocessing.json').read_text())
    names = meta['targets']
    x = np.array([[r['cells'].get(n, {}).get('value', np.nan) for n in names] for r in records])
    splits = np.array([r['split'] for r in records])
    # Prove the inherited source groups are disjoint before fitting anything.
    group_sets = {s: {r['group_id'] for r in records if r['split']==s} for s in ('train','validation','test')}
    assert not (group_sets['train'] & group_sets['validation'] or group_sets['train'] & group_sets['test'] or group_sets['validation'] & group_sets['test'])
    results, predictions, fits, cv_rows = [], [], [], []
    for j, name in enumerate(names):
        eligible = np.isfinite(x[:,j]) & (np.isfinite(x).sum(axis=1)>=2)
        train = eligible & (splits=='train')
        y = x[train,j]
        mean, scale = y.mean(), y.std()
        if len(y)<2 or scale==0: continue
        inputs = features(x[train], j)
        groups = np.array([r['group_id'] for r,t in zip(records,train) if t])
        n_folds = min(folds, len(set(groups)))
        scores = []
        if (len(smoothness) > 1 or smoothness == ('rbf',)) and n_folds >= 2:
            partitions = list(GroupKFold(n_splits=n_folds).split(inputs, y, groups))
            for nu in smoothness:
                losses = []
                for fold, (fit_ids, hold_ids) in enumerate(partitions):
                    assert not (set(groups[fit_ids]) & set(groups[hold_ids]))
                    center = y[fit_ids].mean()
                    spread = y[fit_ids].std()
                    spread = spread if spread > 0 else 1.
                    candidate = estimator(nu)
                    with warnings.catch_warnings(record=True) as fold_warnings, threadpool_limits(limits=1):
                        warnings.simplefilter('always')
                        candidate.fit(inputs[fit_ids], (y[fit_ids]-center)/spread)
                        guess = candidate.predict(inputs[hold_ids])*spread+center
                    loss = float(mean_absolute_error(y[hold_ids], guess))
                    losses.append(loss)
                    cv_rows.append(dict(target=name, nu=nu, fold=fold,
                        train_n=len(fit_ids), holdout_n=len(hold_ids), mae=loss,
                        holdout_groups=';'.join(sorted(set(groups[hold_ids]))),
                        warnings=json.dumps([str(w.message) for w in fold_warnings])))
                scores.append((float(np.mean(losses)), nu))
            selected_nu = min(scores)[1]
        else:
            selected_nu = 1.5 if 1.5 in smoothness else smoothness[0]
        model = estimator(selected_nu)
        with warnings.catch_warnings(record=True) as caught, threadpool_limits(limits=1):
            warnings.simplefilter('always')
            model.fit(features(x[train],j),(y-mean)/scale)
            for split in ('validation','test'):
                ids=np.flatnonzero(eligible & (splits==split))
                if not len(ids): continue
                pred=model.predict(features(x[ids],j))*scale+mean
                truth=x[ids,j]; mae=mean_absolute_error(truth,pred)
                baseline=mean_absolute_error(truth,np.full(len(ids),np.median(y)))
                results.append(dict(target=name,nu=selected_nu,cv_tuned=bool(scores) and len(smoothness)>1,split=split,train_n=len(y),n=len(ids),groups=len({records[i]['group_id'] for i in ids}),mae=mae,rmse=float(np.sqrt(np.mean((truth-pred)**2))),r2=r2_score(truth,pred) if len(ids)>1 and np.var(truth)>0 else None,median_baseline_mae=baseline,mae_improvement_percent=100*(1-mae/baseline) if baseline else None))
                predictions.extend(dict(target=name,split=split,record_id=records[i]['record_id'],group_id=records[i]['group_id'],truth=a,prediction=b) for i,a,b in zip(ids,truth,pred))
        fits.append(dict(target=name,nu=selected_nu,cv_mean_fold_mae=scores,kernel=str(model[-1].kernel_),warnings=[str(w.message) for w in caught]))
        print(name, 'completed', flush=True)
    for filename, values in [('metrics.csv',results),('predictions.csv',predictions),('cross_validation.csv',cv_rows)]:
        if not values: continue
        with (output/filename).open('w',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=list(values[0]));writer.writeheader();writer.writerows(values)
    (output/'run_config.json').write_text(json.dumps(dict(source=str(source.resolve()),records_sha256=hashlib.sha256(raw).hexdigest(),targets=names,kernel='Constant * RBF + WhiteKernel' if smoothness == ('rbf',) else 'Constant * Matern + WhiteKernel',smoothness_candidates=list(smoothness),cv_folds=folds,selection='minimum mean fold MAE; GroupKFold on training groups only',optimizer='L-BFGS-B; marginal likelihood on training data only; no restarts',preprocessing='Training-only median imputation, missingness indicators, feature and target standardization',evaluation='One full-context prediction per record/target; frozen source-grouped splits; no simulation input',fits=fits),indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',default='machine_learning/reports/v5_all_models')
    parser.add_argument('--output',default='machine_learning/reports/matern_gp')
    parser.add_argument('--smoothness', type=float, nargs='+', default=[1.5])
    parser.add_argument('--kernel', choices=['matern','rbf'], default='matern')
    parser.add_argument('--folds', type=int, default=5)
    args=parser.parse_args()
    run(args.source,args.output,('rbf',) if args.kernel=='rbf' else args.smoothness,args.folds)
