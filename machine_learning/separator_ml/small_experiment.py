"""Finalize the validation-selected small model on the frozen full population."""
import json
from pathlib import Path
import numpy as np
from .train import run
from .evaluate import metrics, save_csv
from .model import MaskedTransformer


def main():
    source=Path('reports/v5_all_models')
    grid=json.loads(Path('reports/v7_small_grid/grid_results.json').read_text())
    assert len(grid['results'])==27, 'Grid must finish before selection'
    best=min(grid['results'],key=lambda r:r['best_validation_huber'])
    out=Path('reports/v7_small_full');out.mkdir(exist_ok=True)
    meta=json.loads((source/'preprocessing.json').read_text())
    records=json.loads((source/'records.json').read_text())
    x=np.array([[r['cells'].get(t,{}).get('value',np.nan) for t in meta['targets']] for r in records],dtype=np.float32)
    config=json.loads((source/'run_config.json').read_text())
    config.update(output=str(out),architecture=grid['architecture'],batch_size=best['batch_size'],learning_rate=best['learning_rate'],epochs=best['max_epochs'],patience=12,seeds=[17,29,43],masking_modes=['uniform'])
    for name,value in [('preprocessing.json',meta),('records.json',records),('grid_selection.json',best)]:
        (out/name).write_text(json.dumps(value,indent=2))
    run(config,x,records,meta)
    rows=list(__import__('csv').DictReader((out/'test_predictions.csv').open()))
    selected={}
    for r in rows:
        for k in ['truth','prediction','seed_sd']:r[k]=float(r[k])
        r['conditioning_count']=int(r['conditioning_count'])
        key=r['record_id'],r['target'],r['model']
        if key not in selected or r['conditioning_count']>selected[key]['conditioning_count']:selected[key]=r
    save_csv(out/'full_context_metrics.csv',metrics(list(selected.values()),0))
    print('Selected',best['trial'])
    for a in [dict(),grid['architecture']]:
        print(a or 'reference',sum(p.numel() for p in MaskedTransformer(20,**a).parameters()))

if __name__=='__main__':main()
