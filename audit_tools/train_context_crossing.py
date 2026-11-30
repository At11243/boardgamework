"""Fit frozen narrow/context CNNs; keep fresh challenge sealed until selection."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np
from PySide6.QtGui import QImage, QImageReader

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.model_agreement import load_cnn
from audit_tools.review_training import validate_training_rows
from audit_tools.train_crossing_capacity import calibration_rank
from audit_tools.train_review_crossing import pixel_signature, scores, threshold
from audit_tools.transport_cnn import context_patch_grid, fit, forward, patch_grid
from maps.campaign_grid_definitions import barbarossa_grids


REFERENCE = Path('audits/map_vision_pilot/cnn-resumed-20261127/expanded.npz')


def source_examples(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row['key'][0]].append(row)
    QImageReader.setAllocationLimit(2048)
    examples, unreadable = [], []
    for board, group in sorted(groups.items()):
        image = QImage(str(Path('assets/maps') / barbarossa_grids[board]['filename']))
        if image.isNull():
            raise ValueError('Missing source artwork.')
        for row in group:
            narrow = edge_sample(image,row['key'],row['side'])
            context = edge_sample(image,row['key'],row['side'],depth=36,endpoint_margin=-8)
            if narrow is None or context is None:
                unreadable.append(row)
                continue
            examples.append({'row':row,'narrow':narrow,'context':context})
    return examples, unreadable


def predict_weights(examples, name, weights):
    grid = context_patch_grid if name == 'context' else lambda p: patch_grid(p,contrast=True)
    result = []
    for e in examples:
        pixels,row = e[name],e['row']
        logits = np.mean([forward(grid(p),weights)[0] for p in (pixels,pixels[:,::-1])],axis=0)
        result.append({'key':row['key'],'side':row['side'],'role':row['role'],'actual':row['label'],
                       'prediction':('No crossing','Crossing')[int(logits.argmax())],
                       'margin':float(abs(logits[1]-logits[0]))})
    return result


def summaries(predictions):
    cal = [r for r in predictions if r['role']=='calibration']
    cutoff = threshold(cal)
    return {'calibration_rank':calibration_rank(cal),'empty_margin_cutoff':cutoff,
            'calibration':scores(cal,cutoff),'predictions':predictions}


def matched_workload(models):
    """Compare missed crossings when reviewers see the same number of edges."""
    size = len(models['reference']['predictions'])
    result = {}
    for budget in sorted({(size + 3) // 4, (size + 1) // 2, (3 * size + 3) // 4}):
        result[budget] = {}
        for name, model in models.items():
            ranked = sorted(model['predictions'], key=lambda row: (
                -row['margin'] if row['prediction'] == 'Crossing' else row['margin'],
                row['key'], row['side']))
            result[budget][name] = sum(row['actual'] == 'Crossing' for row in ranked[budget:])
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--final-test',action='store_true')
    args=parser.parse_args()
    root=args.root
    config=json.loads((root/'experiment.json').read_bytes())
    for name,field in (('fitting-labels.json','fitting_sha256'),('fresh-queue.json','fresh_queue_sha256')):
        if sha256((root/name).read_bytes()).hexdigest()!=config[field]:
            raise ValueError('Frozen experiment input changed.')
    if args.final_test:
        if (root/'fresh-evaluation.json').exists():
            raise ValueError('Final challenge already evaluated; keep results frozen.')
        selection=json.loads((root/'model-selection.json').read_bytes())
        adjudicated=json.loads((root/'fresh-labels.json').read_bytes())
        queue=json.loads((root/'fresh-queue.json').read_bytes())['labels']
        indexed={r['queue_id']:r for r in queue}
        if len(adjudicated['labels'])!=len(queue):
            raise ValueError('Every challenge item needs a label or explicit deferral.')
        rows=[];deferred=[];seen=set()
        for r in adjudicated['labels']:
            q=indexed[r['queue_id']]
            if r['queue_id'] in seen or r['key']!=q['key'] or r['side']!=q['side']:
                raise ValueError('Challenge identity changed or duplicated.')
            seen.add(r['queue_id'])
            if r['label'] not in ('Crossing','No crossing'):
                deferred.append(r);continue
            rows.append({**r,'role':'evaluation'})
        validate_training_rows(rows)
        examples,unreadable=source_examples(rows)
        known=json.loads((root/'pixel-signatures.json').read_bytes())
        unique=[];duplicates=[]
        for e in examples:
            if any(pixel_signature(e[name]) in known[name] for name in ('narrow','context')):
                duplicates.append(e['row'])
            else:unique.append(e)
        report={}
        comparison=json.loads((root/'context-comparison.json').read_bytes())
        # All three fixed checkpoints are compared once. The calibration
        # selection above is immutable and cannot be changed by fresh scores.
        for name in ('reference', 'narrow', 'context'):
            path=REFERENCE if name=='reference' else root/(name+'.npz')
            sampler='context' if name=='context' else 'narrow'
            classifier=load_cnn(path,evaluation_boards=('Map 8','Map 11'),average_reflections=True,
                                expected_classes={'Crossing','No crossing'},
                                expected_sampling=(36,-8) if sampler=='context' else None)
            predictions=[]
            for e in unique:
                label,margin=classifier(e[sampler]);r=e['row']
                predictions.append({'key':r['key'],'side':r['side'],'actual':r['label'],
                                    'prediction':label,'margin':margin})
            cutoff=comparison['models'][name]['empty_margin_cutoff']
            report[name]={'scores':scores(predictions,cutoff),'predictions':predictions,'checkpoint_sha256':sha256(path.read_bytes()).hexdigest()}
        (root/'fresh-evaluation.json').write_text(json.dumps({'models':report,'selected_before_opening_labels':selection,
            'missed_crossings_by_review_budget':matched_workload(report),
            'deferred_labels':deferred,'unreadable':unreadable,'cross_set_pixel_duplicates':duplicates,
            'scope':'New edges on training-excluded Maps 8/11; curated half near known routes, half random. No hyperparameters selected from these results.'},indent=2))
        print(json.dumps({n:r['scores'] for n,r in report.items()},indent=2));return
    if (root/'model-selection.json').exists() or any((root/(n+'.npz')).exists() for n in ('narrow','context')):
        raise ValueError('Frozen fit already exists.')
    started=time.monotonic()
    rows=json.loads((root/'fitting-labels.json').read_bytes())['labels'];validate_training_rows(rows)
    examples,unreadable=source_examples(rows)
    roles={name:defaultdict(set) for name in ('narrow','context')}
    for e in examples:
        for name in roles:roles[name][pixel_signature(e[name])].add(e['row']['role'])
    quarantined=[e['row'] for e in examples if any(len(roles[n][pixel_signature(e[n])])>1 for n in roles)]
    examples=[e for e in examples if all(len(roles[n][pixel_signature(e[n])])==1 for n in roles)]
    (root/'pixel-signatures.json').write_text(json.dumps({n:sorted(roles[n]) for n in roles},indent=2))
    reports={}
    reference=load_cnn(REFERENCE,evaluation_boards=('Map 8','Map 11'),average_reflections=True,
                       expected_classes={'Crossing','No crossing'})
    reference_predictions=[]
    for e in examples:
        if e['row']['role']=='training':continue
        label,margin=reference(e['narrow']);r=e['row']
        reference_predictions.append({'key':r['key'],'side':r['side'],'role':r['role'],
            'actual':r['label'],'prediction':label,'margin':margin})
    reports['reference']=summaries(reference_predictions)
    for name,settings in config['variants'].items():
        grid=context_patch_grid if name=='context' else lambda p:patch_grid(p,contrast=True)
        training=[]
        for e in examples:
            if e['row']['role']=='training':
                pixels=e[name];training.extend((grid(p),int(e['row']['label']=='Crossing')) for p in (pixels,pixels[:,::-1]))
        print(name,'training views',len(training),flush=True)
        weights=fit(training,config['epochs'],balanced=True,peak_pooling=True,filters=config['filters'],
                    learning_rate=config['learning_rate'],gradient_clip=.5)
        np.savez_compressed(root/(name+'.npz'),**dict(zip(('kernel','bias','head','intercept'),weights)),
                            classes=('No crossing','Crossing'),contrast=True,input_mode=settings['input_mode'],
                            sampling_depth=settings['depth'],sampling_endpoint_margin=settings['endpoint_margin'],
                            average_opposite=False,training_boards=sorted({e['row']['key'][0] for e in examples if e['row']['role']=='training'}))
        predictions=predict_weights([e for e in examples if e['row']['role']!='training'],name,weights)
        reports[name]={**summaries(predictions),'training_views':len(training),'parameters':sum(w.size for w in weights)}
        print(name,'calibration',reports[name]['calibration'],flush=True)
        del training
    selected=max(reports,key=lambda n:(*reports[n]['calibration_rank'],n=='reference',n=='narrow'))
    selection={'selected_using_calibration_only':selected,'fresh_labels_read':False,
               'experiment_sha256':sha256((root/'experiment.json').read_bytes()).hexdigest(),
               'ranks':{n:r['calibration_rank'] for n,r in reports.items()}}
    (root/'model-selection.json').write_text(json.dumps(selection,indent=2))
    for r in reports.values():r['development_evaluation']=scores([p for p in r['predictions'] if p['role']=='evaluation'],r['empty_margin_cutoff'])
    (root/'context-comparison.json').write_text(json.dumps({'models':reports,'quarantined':quarantined,
        'unreadable':unreadable,'seconds':round(time.monotonic()-started,1),'scope':'Known development edges only; fresh challenge not read.'},indent=2))
    print(json.dumps({'selection':selection,'models':{n:{k:v for k,v in r.items() if k!='predictions'} for n,r in reports.items()}},indent=2),flush=True)


if __name__=='__main__':
    main()
