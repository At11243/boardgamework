"""Reconcile the current campaign checkpoint with its exact saves and review receipts."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from zipfile import ZipFile

from audit_tools.campaign_review import campaign_cells, pending_components
from audit_tools.complete_hex_pass import counts
from rapid_map_reviewer import canonical_hex_key

ROOT = Path(__file__).parent
TERRAIN, TRANSPORT = Path('map_terrain.json'), Path('map_transport.json')
QUEUE = Path('AI/verification-queue.json')
GOAL = 27_100


def digest(raw):
    return sha256(raw).hexdigest()


def index(data):
    result = {}
    for row in data['hexes']:
        key = tuple(row['key'])
        assert key not in result
        result[key] = row
    return result


def complete(records, playable):
    canonical = {}
    for key, row in records.items():
        alias = canonical_hex_key(key)
        value = row['properties']
        assert alias not in canonical or canonical[alias] == value
        canonical[alias] = value
    return {key for key in playable if not any(pending_components(canonical.get(key, {})).values())}


def changed_properties(before, after, patch, positive_water, original):
    assert before.keys() <= after.keys()
    for field, value in before.items():
        if field in ('review_status', 'details_verification_source', 'terrain_review_status',
                     'terrain_component_verification_source'):
            continue
        if field == 'hexsides':
            for side, previous in value.items():
                revised = after[field][side]
                assert previous.keys() <= revised.keys()
                for name, old in previous.items():
                    if name == 'waterway' and old != revised[name]:
                        assert (tuple(patch['key']), int(side), old) in positive_water
                        assert before.get('review_status') == 'Suggested'
                        assert original.get('hexsides', {}).get(side) == previous
                    elif name == 'border' and old != revised[name]:
                        assert old == 'None' and before.get('review_status') == 'Suggested'
                        assert original.get('hexsides', {}).get(side) == previous
                    else:
                        assert old == revised[name], (patch['key'], side, name)
        elif field == 'settlement' and value != after[field]:
            assert value == {'type': 'None', 'name': ''} and before.get('review_status') == 'Suggested'
            assert original.get(field) == value
        else:
            assert value == after[field], (patch['key'], field)


def main():
    playable = set(campaign_cells(Path('assets/maps')))
    live = TERRAIN.read_bytes()
    graph = TRANSPORT.read_bytes()
    receipts = sorted(Path('map_batches').glob('campaign-review-20261202-target27100-*.json'),
                      key=lambda path: json.loads(path.read_bytes())['before']['fully_verified'])
    assert receipts and len(playable) == 34_302
    protected = set(map(tuple, json.loads(Path('tmp/target27078/protected-keys.json').read_bytes())['protected']))
    imported, pre_import = (index(json.loads(subprocess.check_output([
        'git', '-C', '.public-staging', 'show', f'{commit}:map_terrain.json'
    ]))) for commit in ('67acddb', '8fc849c'))
    legacy = {key: row['properties'] for key, row in imported.items() if key not in pre_import}
    snapshots = []
    for path in receipts:
        receipt = json.loads(path.read_bytes())
        with ZipFile(receipt['backup']) as archive:
            assert archive.testzip() is None and archive.read(TRANSPORT.name) == graph
            saved = archive.read(TERRAIN.name)
        assert receipt['terrain_sha256'] == digest(saved) and receipt['transport_sha256'] == digest(graph)
        snapshots.append((path, receipt, saved))
    initial = json.loads(snapshots[0][2])
    baseline = counts(initial, playable)
    assert baseline['fully_verified'] == 26_100
    verified = []
    holds = defaultdict(list)
    for i, (path, receipt, saved) in enumerate(snapshots):
        before = json.loads(saved)
        next_raw = snapshots[i+1][2] if i+1 < len(snapshots) else live
        after = json.loads(next_raw)
        first, last = index(before), index(after)
        source_changes = {(tuple(entry['key']), entry['side'], entry['before_hexside']['waterway'])
                          for approval in receipt['approvals'] for evidence in approval.get('legacy_waterway_corrections', ())
                          for entry in evidence['original_machine_fields']}
        if path.stem.endswith('_rivers'):
            # The receipt records revised paired defaults through guarded source review.
            source_changes |= {(tuple(change['key']), int(side), 'None')
                               for change in receipt['edits'] for side, edge in change['before'].get('hexsides', {}).items()
                               if edge.get('waterway')=='None' and change['after']['hexsides'][side].get('waterway')=='Minor River'}
        assert receipt['before'] == counts(before, playable) and receipt['after'] == counts(after, playable)
        edits = {tuple(r['key']): r for r in receipt['edits']}
        assert first.keys() <= last.keys() and not edits.keys() & protected
        # Preserve the exact old record order and check the entire resulting document.
        assert [key for key in last if key in first] == list(first)
        for key in last:
            if key not in edits:
                assert first[key] == last[key]
                continue
            edit = edits[key]
            old = first.get(key, {}).get('properties', {})
            assert key in playable and old == edit['before'] and (key not in first) == edit['new_record']
            expected = {**first.get(key, {'key': list(key)}), 'properties': edit['after']}
            assert last[key] == expected
            changed_properties(old, expected['properties'], edit, source_changes, legacy.get(key, {}))
        assert after == {**before, 'hexes': list(last.values())}
        old_verified, new_verified = complete(first, playable), complete(last, playable)
        assert old_verified <= new_verified
        gain = len(new_verified - old_verified)
        assert gain == len(receipt['approvals'])
        for row in receipt['approvals']:
            assert tuple(row['key']) in new_verified-old_verified
            assert digest(Path(row['artwork']['file']).read_bytes())==row['artwork']['sha256']
            panel = Path(receipt['manifest']).parent / row['sheet']
            assert digest(panel.read_bytes())==row['sheet_sha256']
        for row in receipt.get('deferred', []) + receipt.get('held_before_preview', []):
            holds[tuple(row['key'])].extend(row['reasons'])
        verified.append(dict(receipt=path.as_posix(), backup=Path(receipt['backup']).as_posix(),
                             gain=gain, saved_terrain_sha256=digest(next_raw)))

    current = json.loads(live)
    current_records = index(current)
    final = counts(current, playable)
    initial_verified, final_verified = complete(index(initial), playable), complete(current_records, playable)
    assert len(final_verified)==final['fully_verified'] and initial_verified <= final_verified
    gain = len(final_verified - initial_verified)
    assert gain == sum(r['gain'] for r in verified)
    queue = json.loads(QUEUE.read_bytes())
    assert queue['terrain_sha256'] == digest(live)
    actual_queue = {(*board.split(' / '), *coord): stages for stages, boards in queue['groups'].items()
                    for board, coords in boards.items() for coord in coords}
    expected_queue = {key: ', '.join(stage for stage, pending in pending_components(
        current_records.get(key, {}).get('properties', {})).items() if pending) for key in playable-final_verified}
    assert actual_queue == expected_queue
    queue_totals = Counter(expected_queue.values()) | Counter(complete=len(final_verified))
    assert queue_totals == queue['totals']
    reference = Path('reference/charts/UICFB.pdf')
    current_report = dict(baseline=baseline, current=final, gain=gain, lost=0,
                          remaining=GOAL-len(final_verified), goal=GOAL,
                          map_terrain_sha256=digest(live), map_transport_sha256=digest(graph),
                          queue_sha256=digest(QUEUE.read_bytes()), transport_records=len(json.loads(graph)['connections']),
                          reference_pdf=reference.as_posix(), reference_pdf_page=4,
                          reference_pdf_sha256=digest(reference.read_bytes()), receipts=verified,
                          new_fully_verified_hexes=sorted(final_verified-initial_verified))
    (ROOT/'integrity-recount.json').write_text(json.dumps(current_report,indent=2)+'\n',encoding='utf-8')
    still_pending = [{'key': key, 'reasons': flow} for key, flow in sorted(holds.items()) if key not in final_verified]
    (ROOT/'remaining-deferrals.json').write_text(json.dumps(still_pending,indent=2)+'\n',encoding='utf-8')
    print({key:current_report[key] for key in ('baseline','current','gain','remaining','transport_records')})


if __name__ == '__main__':
    main()
