"""Summarize the already scored frozen validation; never reinterpret human labels."""
import json,hashlib,os
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from collections import Counter
from audit_tools.pipeline_validation_batch import OUT,score

def main():
    answers_path=OUT/'human_labels.json';before=hashlib.sha256(answers_path.read_bytes()).hexdigest();score()
    results=json.loads((OUT/'frozen_results.json').read_text());records=results['records'];queue=json.loads((OUT/'review_queue.json').read_text());answers=json.loads(answers_path.read_text())
    ids={tuple(z['key']):z['queue_id'] for z in queue};rows={tuple(z['key']):z for z in queue}
    accepted=[z for z in records if z['suggested_terrain'] is not None];correct=sum(z['human']==z['suggested_terrain'] for z in accepted)
    conflicts=[z for z in records if z['human'] in ['Clear','Steppe','Swamp'] and z['details'] and z['human'] not in z['details']]
    lines=['# Frozen Map 8 pipeline results','',
        'All 36 human answers saved. Frozen artifact fingerprints passed. Both model stages and predictions were fixed before these answers; no fitting/tuning was performed during scoring. Live map data and human answers were not changed.','',
        f'Human answers: {dict(Counter(z["human"] for z in records))}.','',
        '## Results by sampling group','',
        '| Group | Total | Target textures | Correct target suggestions | Target sent to review | Other | Other sent to review | Mixed/Unsure |',
        '| --- | --- | --- | --- | --- | --- | --- | --- |']
    for name in ['random_frame','challenge','all']:
        r=results[name];lines.append(f"| {name} | {r['count']} | {r['target_count']} | {r['correct_target_suggestions']} | {r['target_rejections']} | {r['other_count']} | {r['other_rejected']} | {r['mixed_unsure']} |")
    lines += ['',f'Overall, {len(accepted)} suggestions were made, of which {correct} matched the broad human labels ({correct/len(accepted):.1%}). Thirteen crops received no terrain suggestion and remain for manual review. Of those thirteen, three have target labels, five are Other, and five are Mixed. All five Mixed cases happened to be rejected; they are reported separately rather than silently treated as definite negatives.',
        '', 'The random-frame subset has 13 correct suggestions among 14 accepted; the targeted challenge subset has eight among nine. Neither the pooled 91.3% nor these small subset figures establish a per-hex confidence or automatic verification threshold.',
        '', '## Per-class target results','', '| Human texture | Count | Correct suggestions | Sent to review | Wrong texture |','| --- | --- | --- | --- | --- |']
    for c in ['Clear','Steppe','Swamp']:
        subset=[z for z in records if z['human']==c];n=sum(z['suggested_terrain']==c for z in subset);reject=sum(z['suggested_terrain'] is None for z in subset)
        lines.append(f'| {c} | {len(subset)} | {n} | {reject} | {len(subset)-n-reject} |')
    lines += ['', '## Saved-label consistency questions','',
        'The following broad/specific labels disagree. Preserve both as entered and ask for clarification; do not use these as new training truth until resolved. The primary numbers above use the broad label consistently with the pre-existing scoring protocol.']
    for z in conflicts:lines.append(f"- **{ids[tuple(z['key'])]}** `{z['key']}`: broad **{z['human']}**, details **{z['details']}**; model suggestion **{z['suggested_terrain']}** (None means sent for review).")
    lines += ['', '## Every target mismatch or rejection','', '| Question | Stable key | Human | Model |','| --- | --- | --- | --- |']
    errors=[z for z in records if z['human'] in ['Clear','Steppe','Swamp'] and z['human']!=z['suggested_terrain']]
    for z in errors:lines.append(f"| {ids[tuple(z['key'])]} | {z['key']} | {z['human']} | {z['suggested_terrain'] or 'Review'} |")
    lines += ['', 'See target-errors.png for the remaining mismatches/rejections and frozen_results.json for all 36 decisions. No terrain was automatically corrected.',
        '', '## Practical conclusion','',
        'Suitable for a review-only pilot with explicit human Accept/Correct/Skip and no automatic Verified status or terrain saves. Not suitable for unattended mapping: Steppe still gets confused with Clear, and unfamiliar terrain still needs explicit human review. Keep the frozen Map 8 result intact if improving the model again; further tuning against this board turns it into development data.',
        '', 'The 24-example random-frame subset is a spatially thinned sample of the eligible grid, not every possible map hex. The other twelve are model-selected challenges. Four Other examples cannot establish rejection performance for all unsupported terrain; per-class sample sizes remain small. Salt Marsh is still distinct from Swamp; no background/desert detector or roads/railway check is implemented.',
        '', 'Reproduce: `.venv/Scripts/python.exe -m audit_tools.report_pipeline_validation`']
    (OUT/'RESULTS.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage,QPainter,QColor,QFont,QFontDatabase
    from PySide6.QtCore import Qt
    app=QApplication.instance() or QApplication([]);QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf')
    im=QImage(1500,1000,QImage.Format.Format_RGB32);im.fill(QColor('white'));p=QPainter(im);p.setFont(QFont('Arial',12))
    for i,z in enumerate(errors):
        x=i%3*500;y=i//3*500;p.drawText(x+5,y+22,f"{ids[tuple(z['key'])]} {z['key']}");p.drawText(x+5,y+45,f"Human: {z['human']} / model: {z['suggested_terrain'] or 'REVIEW'}")
        p.drawImage(x+5,y+60,QImage(rows[tuple(z['key'])]['crop']).scaled(350,400,Qt.AspectRatioMode.KeepAspectRatio))
    p.end();im.save(str(OUT/'target-errors.png'))
    assert hashlib.sha256(answers_path.read_bytes()).hexdigest()==before
    print('Report written; conflicts:',[(ids[tuple(z['key'])],z['human'],z['details']) for z in conflicts])

if __name__=='__main__':main()
