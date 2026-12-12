"""Plot grid training and validation trajectories with identical axes."""
import json
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
p=Path('reports/v6_grid')
r=json.loads((p/'grid_results.json').read_text())
fig,axes=plt.subplots(3,3,figsize=(12,10),sharex=True,sharey=True)
for trial in r['results']:
    if trial['max_epochs'] != 100:
        continue
    row=[32,128,256].index(trial['batch_size'])
    col=[.0001,.0003,.001].index(trial['learning_rate'])
    ax=axes[row,col]
    h=trial['history']
    ax.plot([t['epoch'] for t in h],[t['train_huber'] for t in h],label='Training',color='#2474a6')
    ax.plot([t['epoch'] for t in h],[t['validation_huber'] for t in h],label='Validation',color='#d46524')
    ax.scatter(trial['best_epoch'],trial['best_validation_huber'],color='#d46524',s=35,zorder=5)
    ax.set_title(f"Batch {trial['batch_size']} · LR {trial['learning_rate']}")
    ax.grid(alpha=.15)
for ax in axes[-1]:ax.set_xlabel('Epoch')
for ax in axes[:,0]:ax.set_ylabel('Huber loss')
axes[0,0].legend()
fig.suptitle('20-property transformer grid · seed 17\nEarly stopping: patience 12; dots mark best validation checkpoints')
fig.tight_layout()
out=Path('../visualizations/figures')
fig.savefig(out/'transformer_grid_loss.png',dpi=180)
fig.savefig(out/'transformer_grid_loss.pdf')
