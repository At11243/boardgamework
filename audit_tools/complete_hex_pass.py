"""Validate frozen native-artwork signoffs, preview, then atomically save statuses.

No terrain values or transport connections are edited. Run without --apply first.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from audit_tools.apply_cnn_visual_review import apply_review, plan_review
from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.review_training import export_reviews, merge_labels
from maps.campaign_grid_definitions import barbarossa_grids

SOURCE = 'native_completion_visual_20261127'


def collect_reviews(root):
    decisions = json.loads((root / 'visual-decisions.json').read_bytes())
    if decisions['source'] != SOURCE or decisions['reviewer'] != 'assistant_direct_visual':
        raise ValueError('Explicit native-artwork decisions required.')
    merged, votes = {'sheets': {}, 'candidates': []}, {}
    manifests = {}
    for decision in decisions['reviews']:
        name, sheet = decision['manifest'], decision['sheet']
        if name not in manifests:
            manifest = json.loads((root / name).read_bytes())
            manifests[name] = manifest
            merged['candidates'].extend(manifest['candidates'])
            for field in ('terrain_sha256', 'transport_sha256'):
                if field in merged and merged[field] != manifest[field]:
                    raise ValueError('Review manifests have different saved-map snapshots.')
                merged[field] = manifest[field]
        manifest = manifests[name]
        if sheet in votes or sha256((root / sheet).read_bytes()).hexdigest() != decision['image_sha256']:
            raise ValueError('Duplicate sheet or changed reviewed image.')
        panels = manifest['sheets'][sheet]
        indexed = {r['panel']: r for r in panels}
        selected = decision['verify']
        if len(selected) != len(set(selected)) or not set(selected) <= indexed.keys():
            raise ValueError('Invalid panel selection.')
        if any(indexed[n]['clipped'] for n in selected):
            raise ValueError('Clipped target cannot be verified.')
        merged['sheets'][sheet] = panels
        votes[sheet] = {'verify': selected}
    return merged, votes, decisions


def counts(data, cells):
    records = {tuple(r['key']): r['properties'] for r in data['hexes']}
    pending = [pending_components(records.get(k, {})) for k in cells]
    return {'total': len(cells), 'fully_verified': sum(not any(p.values()) for p in pending),
            **{n + '_verified': sum(not p[n] for p in pending) for n in ('terrain', 'details', 'transport')}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    root = args.root
    if (root / 'verification_report.json').exists():
        raise ValueError('Applied pass is frozen; use a new pass directory.')
    manifest, decisions, review = collect_reviews(root)
    terrain, transport = Path('map_terrain.json'), Path('map_transport.json')
    raw, links = terrain.read_bytes(), transport.read_bytes()
    expected, edits = plan_review(raw, links, manifest, {'reviews': []}, decisions, source=SOURCE)
    cells = set(campaign_cells(Path('assets/maps')))
    if not {tuple(r['key']) for r in edits} <= cells:
        raise ValueError('Approval outside canonical playable campaign.')
    before, after = counts(json.loads(raw), cells), counts(expected, cells)
    if after['fully_verified'] - before['fully_verified'] != len(edits) or len(edits) != review['newly_complete_target']:
        raise ValueError('Completion gain differs from explicit signoffs.')
    plan = {'source': SOURCE, 'terrain_sha256': manifest['terrain_sha256'],
            'transport_sha256': manifest['transport_sha256'], 'edits': edits,
            'model_role': 'No CNN-only verification. Each applied status has native-artwork visual signoff.',
            'references': review['references'], 'source_artwork': {
                board: {'file': barbarossa_grids[board]['filename'],
                        'sha256': sha256((Path('assets/maps') / barbarossa_grids[board]['filename']).read_bytes()).hexdigest()}
                for board in sorted({r['key'][0] for r in edits})}}
    exported = export_reviews(plan)
    older = json.loads((root / 'expanded_labels.json').read_bytes())
    combined, conflicts = merge_labels([('positive_corpus', older), (SOURCE, exported)])
    if conflicts:
        (root / 'review-label-conflicts.json').write_text(json.dumps(conflicts, indent=2))
        raise ValueError('Visual signoffs conflict with retained crossing labels; review before saving.')
    (root / 'completion-plan.json').write_text(json.dumps(plan, indent=2))
    (root / 'completion-preview.json').write_text(json.dumps({'before': before, 'after': after,
        'newly_complete': len(edits), 'by_board': dict(Counter(r['key'][0] for r in edits)),
        'new_transport_labels': len(exported['labels']), 'merged_unique_edges': len(combined), 'conflicts': 0}, indent=2))
    if not args.apply:
        print((root / 'completion-preview.json').read_text(), flush=True)
        return
    backup = Path('mapping_backups/before-native-completion-20261127.zip')
    saved, actual = apply_review(terrain, transport, manifest, {'reviews': []}, decisions, backup, source=SOURCE)
    if saved != expected or actual != edits or counts(saved, cells) != after:
        raise AssertionError('Saved mapping differs from exact approved plan.')
    (root / 'new_transport_labels.json').write_text(json.dumps(exported, indent=2))
    (root / 'future-merged-labels.json').write_text(json.dumps({'labels': combined,
        'scope': 'Future training only. Board roles retained; geometric conflicts checked; new empty examples not used in current capacity experiment.'}, indent=2))
    report = {'before': before, 'after': after, 'newly_complete': len(edits),
              'remaining_to_10976': max(0, 10976 - after['fully_verified']),
              'by_board': dict(Counter(r['key'][0] for r in edits)), 'backup': str(backup),
              'saved_terrain_sha256': sha256(terrain.read_bytes()).hexdigest(),
              'unchanged_transport_sha256': sha256(links).hexdigest(),
              'protected_fields_transport_and_exact_backup_checks': 'passed',
              'scope': 'Terrain, values, existing verified components, unknown fields and transport connections unchanged. Only missing detail/transport review statuses and their provenance updated.'}
    (root / 'verification_report.json').write_text(json.dumps(report, indent=2))
    Path('map_batches/campaign-review-20261127-completion.json').write_text(json.dumps({
        'status': 'applied', 'source': SOURCE, 'plan': str(root / 'completion-plan.json'),
        'report': str(root / 'verification_report.json'), **report}, indent=2))
    print(json.dumps(report, indent=2), flush=True)


if __name__ == '__main__':
    main()
