"""Apply explicit native-artwork approvals, filling only blank terrain values."""
import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

from audit_tools.auto_verify_water import save_mapping_with_backup
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from audit_tools.preview_feature_free import has_positive_details
from audit_tools.review_training import export_reviews, merge_labels
from maps.mapping_fields import terrain_component_verified
from rapid_map_reviewer import canonical_hex_key

SOURCE = 'native_context_visual_20261127'


def plan_review(raw, links, manifest, approvals, playable):
    if any(sha256(blob).hexdigest()!=manifest[field] for blob,field in
           ((raw,'terrain_sha256'),(links,'transport_sha256'))):
        raise ValueError('Saved map changed since native review.')
    data=json.loads(raw)
    records={}
    for row in data['hexes']:
        key=tuple(row['key'])
        if key!=canonical_hex_key(key) or key in records:
            raise ValueError('Saved mapping keys must be unique and canonical.')
        records[key]=row
    candidates={tuple(r['key']):r for r in manifest['candidates']}
    if len(candidates)!=len(manifest['candidates']):
        raise ValueError('Duplicate review candidate.')
    linked={canonical_hex_key(r[e+'_key']) for r in json.loads(links)['connections'] for e in ('source','target')}
    edits=[];seen=set()
    for approval in approvals:
        key=tuple(approval['key'])
        if key in seen or key not in candidates or key not in playable or key!=canonical_hex_key(key):
            raise ValueError('Duplicate, noncanonical or unproposed approval.')
        seen.add(key)
        candidate=candidates[key]
        before=deepcopy(records[key]['properties']) if key in records else {}
        missing=pending_components(before)
        tags=approval.get('confirmed_terrain',candidate['terrain']);surface=candidate['surface']
        if surface not in ('Land','Water') or not set(tags)<= {'Clear','Steppe','Woods','Lakes','Hills','Desert Hills','Mountain','Desert','Sandy Desert','Stony Desert','Salt Marsh','Swamp','Lake/Sea'}:
            raise ValueError('Unsupported confirmed surface or terrain.')
        if (candidate['clipped'] or missing!=candidate['pending'] or not any(missing.values())
                or has_positive_details(before) or key in linked
                or before.get('review_status') not in (None,'Unknown','Suggested','Verified')
                or before.get('transport_review_status') not in (None,'Unknown','Verified')):
            raise ValueError(f'Approval is no longer eligible: {key}')
        if not tags or len(set(tags))!=len(tags) or ('Clear' in tags and len(tags)>1):
            raise ValueError('Invalid confirmed terrain combination.')
        if (surface=='Water') != (tags==['Lake/Sea']):
            raise ValueError('Confirmed surface and terrain disagree.')
        if before.get('terrain') and set(before['terrain'])!=set(tags):
            raise ValueError('Existing terrain values cannot be replaced by this pass.')
        if before.get('surface') not in (None,'','Unknown',surface):
            raise ValueError('Existing surface cannot be replaced by this pass.')
        patch={}
        if missing['terrain']:
            if not before.get('terrain'):patch['terrain']=tags
            if before.get('surface') in (None,'','Unknown'):patch['surface']=surface
            patch.update(terrain_review_status='Verified',terrain_component_verification_source=SOURCE)
        elif not before.get('terrain') or before.get('surface')!=surface:
            raise ValueError('Cannot fill values of an already verified terrain component.')
        if missing['details']:patch.update(review_status='Verified',details_verification_source=SOURCE)
        if missing['transport']:patch.update(transport_review_status='Verified',transport_verification_source=SOURCE)
        props={**before,**patch}
        if any(pending_components(props).values()):
            raise ValueError('Approval did not complete all components.')
        added=key not in records
        if added:
            row={'key':list(key),'properties':props};data['hexes'].append(row);records[key]=row
        else:records[key]['properties']=props
        edits.append({**approval,'before':before,'patch':patch,'new_record':added,
                      'scope':'Explicit full-target terrain, empty details and empty-crossing visual review.'})
    return data,edits


def collect(root):
    decisions=json.loads((root/'native-decisions.json').read_bytes())
    if decisions['source']!=SOURCE or decisions['reviewer']!='assistant_direct_visual':
        raise ValueError('Explicit visual signoff required.')
    manifests={};merged={'candidates':[]};approvals=[];sheets=set()
    for review in decisions['reviews']:
        name=review.get('manifest','native-manifest.json')
        if name not in manifests:
            m=json.loads((root/name).read_bytes());manifests[name]=m
            for source in m.get('source_artwork',{}).values():
                if sha256(Path(source['file']).read_bytes()).hexdigest()!=source['sha256']:
                    raise ValueError('Original source artwork changed after visual review.')
            for field in ('terrain_sha256','transport_sha256'):
                if field in merged and merged[field]!=m[field]:raise ValueError('Different review snapshots.')
                merged[field]=m[field]
            merged['candidates'].extend(m['candidates'])
        m=manifests[name];sheet=review['sheet']
        if sheet in sheets or sha256((root/sheet).read_bytes()).hexdigest()!=review['image_sha256']:
            raise ValueError('Duplicate or changed review image.')
        sheets.add(sheet)
        indexed={r['panel']:r for r in m['sheets'][sheet]}
        chosen=review['verify']
        if len(chosen)!=len(set(chosen)) or not set(chosen)<=indexed.keys():raise ValueError('Invalid panel choices.')
        for n in chosen:
            row=indexed[n]
            if row['clipped']:raise ValueError('Clipped target approved.')
            approval={'key':row['key'],'sheet':sheet,'panel':n}
            if str(n) in review.get('confirmed_terrain',{}):
                approval['confirmed_terrain']=review['confirmed_terrain'][str(n)]
            approvals.append(approval)
        # Clipping is part of the actual reviewed panel, not a classifier label.
        for r in m['sheets'][sheet]:
            for c in merged['candidates']:
                if c['key']==r['key']:c['clipped']=r['clipped'];break
    # Unreviewed candidates cannot be selected; give them a fail-closed flag.
    for c in merged['candidates']:c.setdefault('clipped',True)
    return merged,approvals,decisions


def apply_review(terrain,transport,manifest,approvals,playable,backup):
    raw,links=terrain.read_bytes(),transport.read_bytes()
    expected,edits=plan_review(raw,links,manifest,approvals,playable)
    save_mapping_with_backup(expected,terrain,transport,backup,raw,links)
    if json.loads(terrain.read_bytes())!=expected or transport.read_bytes()!=links:
        raise AssertionError('Saved files differ from approved plan.')
    with ZipFile(backup) as z:
        if z.testzip() is not None or z.read(terrain.name)!=raw or z.read(transport.name)!=links:
            raise AssertionError('Recovery archive is not exact.')
    return expected,edits


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,required=True)
    parser.add_argument('--apply',action='store_true')
    args=parser.parse_args();root=args.root
    if (root/'verification_report.json').exists():raise ValueError('Applied pass is frozen.')
    manifest,approvals,decisions=collect(root)
    terrain,transport=Path('map_terrain.json'),Path('map_transport.json')
    raw,links=terrain.read_bytes(),transport.read_bytes();playable=set(campaign_cells(Path('assets/maps')))
    expected,edits=plan_review(raw,links,manifest,approvals,playable)
    before,after=counts(json.loads(raw),playable),counts(expected,playable)
    if after['fully_verified']-before['fully_verified']!=len(edits):raise ValueError('Completion count mismatch.')
    if decisions.get('goal_new_complete') is not None and len(edits)!=decisions['goal_new_complete']:
        raise ValueError('Explicit bounded pass target differs from approved unique keys.')
    plan={'source':SOURCE,'terrain_sha256':sha256(raw).hexdigest(),'transport_sha256':sha256(links).hexdigest(),
          'references':decisions['references'],'model_role':'Candidate retrieval only; every applied key has native visual signoff.', 'edits':edits}
    exported=export_reviews(plan)
    old=json.loads((root/'known-labels.json').read_bytes())
    combined,conflicts=merge_labels([('retained_visual',old),(SOURCE,exported)])
    if conflicts:
        (root/'label-conflicts.json').write_text(json.dumps(conflicts,indent=2));raise ValueError('Visual signoffs conflict with retained edge labels.')
    preview={'before':before,'after':after,'newly_complete':len(edits),'new_records':sum(e['new_record'] for e in edits),
             'by_board':dict(Counter(e['key'][0] for e in edits)),'new_transport_observations':len(exported['labels']),
             'new_terrain_values':sum('terrain' in e['patch'] for e in edits),'conflicting_edge_labels':0}
    (root/'verification-plan.json').write_text(json.dumps(plan,indent=2))
    (root/'verification-preview.json').write_text(json.dumps(preview,indent=2))
    if not args.apply:print(json.dumps(preview,indent=2));return
    backup=Path('mapping_backups/before-context-visual-20261127.zip')
    saved,actual=apply_review(terrain,transport,manifest,approvals,playable,backup)
    if saved!=expected or actual!=edits:raise AssertionError('Applied edits changed after preview.')
    report={**preview,'remaining_to_11976':max(0,11976-after['fully_verified']),'backup':str(backup),
            'saved_terrain_sha256':sha256(terrain.read_bytes()).hexdigest(),'unchanged_transport_sha256':sha256(links).hexdigest()}
    (root/'new_transport_labels.json').write_text(json.dumps(exported,indent=2))
    (root/'future-labels.json').write_text(json.dumps({'labels':combined},indent=2))
    (root/'verification_report.json').write_text(json.dumps(report,indent=2))
    Path('map_batches/campaign-review-20261127-context.json').write_text(json.dumps({'status':'applied','plan':str(root/'verification-plan.json'),**report},indent=2))
    print(json.dumps(report,indent=2))


if __name__=='__main__':main()
