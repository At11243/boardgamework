"""Score predictions saved before Map 12 labeling. No fitting or source writes."""
import json,hashlib
from pathlib import Path
from collections import Counter

ROOT=Path('audits/20261112/terrain_fresh_map12')

def main():
    paths=[ROOT/'human_labels.json',ROOT/'frozen_predictions.json',ROOT/'frozen_model.npz',Path('map_terrain.json')]
    before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}
    provenance=json.loads((ROOT/'selection_provenance.json').read_text())
    assert before[str(ROOT/'frozen_model.npz')]==provenance['model_sha256']
    answers=json.loads(paths[0].read_text());queue=json.loads((ROOT/'review_queue.json').read_text());pred={tuple(z['key']):z['prediction'] for z in json.loads(paths[1].read_text())}
    assert set(answers)=={z['queue_id'] for z in queue},'Incomplete answer set'
    for z in queue:assert answers[z['queue_id']]['key']==z['key']
    target=['Clear','Steppe','Swamp'];records=[{'id':i,'key':z['key'],'actual':z['label'],'prediction':pred[tuple(z['key'])],'terrain_details':z.get('terrain_details',[])} for i,z in answers.items()]
    confusion={c:dict(Counter(z['prediction'] for z in records if z['actual']==c)) for c in sorted(set(z['actual'] for z in records))}
    matched=[z for z in records if z['actual'] in target];other=[z for z in records if z['actual']=='Other'];ambiguous=[z for z in records if z['actual'] in ['Mixed','Unsure']]
    result={'answered':len(answers),'label_counts':dict(Counter(z['label'] for z in answers.values())),'confusion':confusion,'target_count':len(matched),'target_correct':sum(z['actual']==z['prediction'] for z in matched),'known_other_forced_predictions':len(other),'mixed_or_unsure_count':len(ambiguous),'records':records,'limits':'No Clear examples; only two Swamp. Model-stratified challenge, not random map coverage. Frozen detector has no rejection class: all Other cases receive inappropriate target-class outputs. Salt Marsh remains outside Swamp; missing specific details were not inferred.'}
    (ROOT/'frozen_score.json').write_text(json.dumps(result,indent=2),encoding='utf-8')
    report=['# Frozen Map 12 evaluation','',f"All {len(answers)} answers saved: {result['label_counts']}.",'',f"Frozen predictions match {result['target_correct']}/{len(matched)} target-class answers. This does not mean all-map accuracy: {len(other)} explicit Other answers were forced into target classes by a model that cannot reject unfamiliar terrain.",'','| Human answer | Frozen prediction counts |','| --- | --- |']
    report += [f'| {c} | {counts} |' for c,counts in confusion.items()]
    report += ['',result['limits'],'','No retraining or label changes occurred. User reports some Salt Marsh examples; the broad Other answers do not identify their exact IDs. Optional detail fields now allow named terrain/combination annotations without altering broad labels automatically.','', 'Reproduce: `.venv/Scripts/python.exe -m audit_tools.score_fresh_terrain`','', 'Next priority: train and validate an out-of-scope/rejection mechanism using human-confirmed training examples of other terrain. Preserve Map 12 as evaluation for now; if its labels are later used to fit rejection, it must be retired as an independent test.']
    (ROOT/'FROZEN_RESULTS.md').write_text('\n'.join(report)+'\n',encoding='utf-8')
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==v for p,v in before.items())
    print(json.dumps({k:v for k,v in result.items() if k!='records'},indent=2))
if __name__=='__main__':main()
