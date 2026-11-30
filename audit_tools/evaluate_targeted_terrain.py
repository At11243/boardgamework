"""Compare the fixed baseline before/after new labels; no live terrain writes."""
import json, os, hashlib
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from pathlib import Path
from collections import Counter
import numpy as np
from audit_tools.terrain_baseline import CLASSES, fit, predict
from audit_tools.terrain_labeler import ROOT

BATCH=Path('audits/20261112/terrain_targeted')
OUT=BATCH/'evaluation'

def main():
    protected=[ROOT/'human_labels.json', BATCH/'human_labels.json', Path('map_terrain.json')]
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in protected}
    manifest=json.loads((ROOT/'manifest.json').read_text()); extras=json.loads((ROOT/'extra_crops.json').read_text())
    X=np.load(ROOT/'features.npz')['X']
    features={tuple(z['key']):X[z['features_index']] for z in manifest['rows']}
    features.update({tuple(z['key']):np.array(z['features']) for z in extras})
    queue=json.loads((BATCH/'review_queue.json').read_text())
    features.update({tuple(z['key']):np.array(z['features']) for z in queue})
    old_queue=json.loads((ROOT/'review_queue.json').read_text())
    all_rows={tuple(z['key']):z for z in old_queue+queue}
    old=json.loads((ROOT/'human_labels.json').read_text()); new=json.loads((BATCH/'human_labels.json').read_text())
    assert len(new)==len(queue)==36 and set(new)=={z['queue_id'] for z in queue},'Incomplete batch'
    for z in queue:assert new[z['queue_id']]['key']==z['key'],'Answer/queue key mismatch'
    seeds=json.loads((ROOT/'seed_labels_pending_swamp.json').read_text())
    seeds += [{'key':z['key'],'label':'Swamp','status':'confirmed'} for z in extras if z.get('seed_candidate')]
    by_key={tuple(z['key']):z for z in seeds}
    by_key.update({tuple(z['key']):z for z in old.values()})
    valid=lambda z:z.get('status')=='confirmed' and z['label'] in CLASSES
    old_train=[z for z in by_key.values() if valid(z) and z['key'][0]!='Map 9']
    by_key.update({tuple(z['key']):z for z in new.values()})
    train=[z for z in by_key.values() if valid(z) and z['key'][0]!='Map 9']
    evaluation=[z for z in by_key.values() if valid(z) and z['key'][0]=='Map 9']
    assert not {tuple(z['key']) for z in train} & {tuple(z['key']) for z in evaluation}
    def build(records):return fit(np.array([features[tuple(z['key'])] for z in records]),[z['label'] for z in records])
    before=build(old_train); after=build(train)
    counts=Counter(z['label'] for z in train)
    records=[]
    for z in evaluation:
        key=tuple(z['key']); f=features[key][None,:]; scores,distances=predict(f,after); j=int(scores[0].argmax())
        old_pred=CLASSES[int(predict(f,before)[0][0].argmax())]
        exclusion=features[key][10]>.10 or float(distances[0,j])>4
        records.append({'key':z['key'],'actual':z['label'],'before':old_pred,'after':CLASSES[j],
            'correct':CLASSES[j]==z['label'],'background':z.get('background','Unknown'),
            'suggestion':None if exclusion else CLASSES[j],'score':float(scores[0,j]),
            'crop':all_rows[key]['crop'],'context':all_rows[key].get('context'),
            'batch':'targeted' if key in {tuple(t['key']) for t in queue} else 'original'})
    def metrics(rows):
        result={}
        for c in CLASSES:
            truth=[z for z in rows if z['actual']==c]; predicted=[z for z in rows if z['after']==c]
            correct=sum(z['correct'] for z in truth)
            result[c]={'training':counts[c],'evaluation':len(truth),'correct':correct,
                'recall':correct/len(truth) if truth else None,
                'precision':sum(z['correct'] for z in predicted)/len(predicted) if predicted else None}
        return result
    results={'answers':len(new),'new_labels':dict(Counter(z['label'] for z in new.values())),
        'background_answers':dict(Counter(z.get('background','Unknown') for z in new.values())),
        'training_total':len(train),'evaluation_total':len(records),
        'correct_before':sum(z['before']==z['actual'] for z in records),'correct_after':sum(z['correct'] for z in records),
        'accepted_suggestions':sum(z['suggestion'] is not None for z in records),
        'per_class':metrics(records),'targeted_per_class':metrics([z for z in records if z['batch']=='targeted']),
        'confusion':{c:dict(Counter(z['after'] for z in records if z['actual']==c)) for c in CLASSES},
        'records':records,'limits':'Fixed feature/centroid method; Map 9 excluded from fitting. Targeted, small, non-random evaluation. Other/Mixed/Unsure excluded from closed-set metrics; no deployment accuracy claim. Background is recorded separately, not a texture feature label.'}
    OUT.mkdir(exist_ok=True)
    (OUT/'metrics.json').write_text(json.dumps(results,indent=2),encoding='utf-8')
    np.savez_compressed(OUT/'baseline.npz',mean=after[0],scale=after[1],centers=after[2])
    # Illustrate every held-out raw class error rather than hiding abstentions.
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage,QPainter,QColor,QFont,QFontDatabase
    from PySide6.QtCore import Qt
    app=QApplication.instance() or QApplication([]);QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf')
    errors=[z for z in records if not z['correct']]
    for start in range(0,len(errors),9):
        image=QImage(1500,1200,QImage.Format.Format_RGB32);image.fill(QColor('white'));p=QPainter(image);p.setFont(QFont('Arial',12))
        for i,z in enumerate(errors[start:start+9]):
            x=i%3*500;y=i//3*400;p.drawText(x+5,y+22,str(z['key']));p.drawText(x+5,y+45,f"Human: {z['actual']} / model: {z['after']}")
            p.drawImage(x+5,y+55,QImage(z['crop']).scaled(350,330,Qt.AspectRatioMode.KeepAspectRatio,Qt.TransformationMode.FastTransformation))
        p.end();image.save(str(OUT/f'errors-{start//9+1:02}.png'))
    lines=['# Targeted batch evaluation','',f"All 36 answers saved. New texture labels: {results['new_labels']}.",
        f"Background answers: {results['background_answers']}. These remain separate from texture; ambiguous color is not automatically resolved.",'',
        f"Training: {len(train)} confirmed seed/human textures. Evaluation: {len(records)} Map 9 target-class labels. The same evaluation examples were compared before and after adding new training labels: {results['correct_before']} correct before, {results['correct_after']} after.",'',
        '| Class | Training | Evaluation | Correct | Recall | Precision |','| --- | --- | --- | --- | --- | --- |']
    for c,m in results['per_class'].items():lines.append(f"| {c} | {m['training']} | {m['evaluation']} | {m['correct']} | {m['recall']} | {m['precision']} |")
    lines += ['',results['limits'],'',
        'The error contact sheets show raw model predictions, including cases where the suggestion mechanism abstains. They compare to human answers; they are not independent adjudication of those answers. See metrics.json for every result and the confusion matrix.',
        '', 'No live map labels or user answers changed. The fitted model is saved only beside this report. No background/desert classifier, neural model, or correction-time advantage is claimed.',
        '', 'Reproduce: `.venv/Scripts/python.exe -m audit_tools.evaluate_targeted_terrain`']
    (OUT/'REPORT.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==h for p,h in hashes.items())
    print(json.dumps({k:v for k,v in results.items() if k not in ['records']},indent=2))
if __name__=='__main__':main()
