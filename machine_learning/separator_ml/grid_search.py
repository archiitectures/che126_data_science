"""Frozen-split validation grid; test values are excluded."""
import copy
import itertools
import json
from pathlib import Path
import numpy as np
import torch
from .model import MaskedTransformer
from .masking import sample_masks
from .device import select_device


def run(output="reports/v6_grid", architecture=None):
    source = Path('reports/v5_all_models')
    out = Path(output)
    out.mkdir(exist_ok=True)
    meta = json.loads((source/'preprocessing.json').read_text())
    records = [r for r in json.loads((source/'records.json').read_text()) if r['split'] != 'test']
    x = np.array([[r['cells'].get(t, {}).get('value', np.nan) for t in meta['targets']] for r in records])
    known = np.isfinite(x)
    train = np.array([r['split']=='train' for r in records]) & (known.sum(1)>=2)
    val = np.array([r['split']=='validation' for r in records]) & (known.sum(1)>=2)
    z = np.nan_to_num((x-meta['center'])/meta['scale']).astype('float32')
    device = select_device('auto')
    torch.set_num_threads(2)
    va = torch.tensor(z[val], device=device)
    vk = torch.tensor(known[val], device=device)
    vh = torch.tensor(sample_masks(known[val], np.random.default_rng(101), 'uniform'), device=device)
    results = []
    for batch, lr, cap in itertools.product([32,128,256], [0.0001,0.0003,0.001], [10,30,100]):
        torch.manual_seed(17)
        rng = np.random.default_rng(17)
        model = MaskedTransformer(x.shape[1], **(architecture or {})).to(device)
        optimizer = torch.optim.AdamW(model.parameters(), lr=lr)
        best, stale, history = float('inf'), 0, []
        for epoch in range(cap):
            model.train()
            ids = np.flatnonzero(train)
            rng.shuffle(ids)
            total, count = 0., 0
            for start in range(0,len(ids),batch):
                idx = ids[start:start+batch]
                a = torch.tensor(z[idx],device=device)
                k = torch.tensor(known[idx],device=device)
                h = torch.tensor(sample_masks(known[idx],rng,'uniform'),device=device)
                optimizer.zero_grad()
                loss = torch.nn.functional.huber_loss(model(a,k,h)[h],a[h])
                loss.backward()
                torch.nn.utils.clip_grad_norm_(model.parameters(),1.)
                optimizer.step()
                n = int(h.sum())
                total += float(loss.detach().cpu())*n
                count += n
            model.eval()
            with torch.no_grad():
                score = float(torch.nn.functional.huber_loss(model(va,vk,vh)[vh],va[vh]).cpu())
            history.append(dict(epoch=epoch+1,train_huber=total/count,validation_huber=score))
            if score < best-1e-5:
                best, stale, best_epoch = score, 0, epoch+1
                state = copy.deepcopy(model.state_dict())
            else:
                stale += 1
            if stale >= 12:
                break
        name = f'b{batch}_lr{lr}_e{cap}'
        torch.save({k:v.cpu() for k,v in state.items()},out/(name+'.pt'))
        results.append(dict(trial=name,batch_size=batch,learning_rate=lr,max_epochs=cap,best_epoch=best_epoch,best_validation_huber=best,history=history))
        (out/'grid_results.json').write_text(json.dumps(dict(architecture=architecture or {},seed=17,patience=12,min_delta=1e-5,device=str(device),masking='uniform',train_records=int(train.sum()),validation_records=int(val.sum()),results=results,best_trial=min(results,key=lambda r:r['best_validation_huber'])['trial']),indent=2))
        print(name, best, best_epoch, flush=True)


if __name__ == '__main__':
    run()
