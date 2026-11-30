"""Save explicit signoffs from a prepared artwork manifest in a new batch."""
import argparse
from hashlib import sha256
import json
from pathlib import Path

from audit_tools.apply_context_visual_review import SOURCE, apply_review, plan_review
from audit_tools.campaign_review import campaign_cells
from audit_tools.complete_hex_pass import counts


def digest(blob):
    return sha256(blob).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('batch', type=Path)
    parser.add_argument('backup', type=Path)
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()
    original = json.loads(args.manifest.read_bytes())
    batch = json.loads(args.batch.read_bytes())
    if 'edits' in batch or args.backup.exists():
        raise ValueError('Use a new batch and backup.')
    for source in original['source_artwork'].values():
        if digest(Path(source['file']).read_bytes()) != source['sha256']:
            raise ValueError('Original artwork changed.')
    terrain, transport = Path('map_terrain.json'), Path('map_transport.json')
    raw, links = terrain.read_bytes(), transport.read_bytes()
    if digest(links) != original['transport_sha256']:
        raise ValueError('Transport changed since panel preparation.')
    candidates, approvals = [], []
    for review in batch['reviews']:
        sheet = review['sheet']
        if digest((args.manifest.parent / sheet).read_bytes()) != review['image_sha256']:
            raise ValueError('Reviewed image changed.')
        panels = {row['panel']: row for row in original['sheets'][sheet]}
        for panel in review['verify']:
            candidates.append(panels[panel])
            approval = {'key': panels[panel]['key'], 'sheet': sheet, 'panel': panel}
            confirmed = review.get('confirmed_terrain', {}).get(str(panel))
            if confirmed is not None:
                approval['confirmed_terrain'] = confirmed
            approvals.append(approval)
    manifest = {'candidates': candidates, 'terrain_sha256': digest(raw),
                'transport_sha256': digest(links)}
    cells = set(campaign_cells(Path('assets/maps')))
    expected, edits = plan_review(raw, links, manifest, approvals, cells)
    before, after = counts(json.loads(raw), cells), counts(expected, cells)
    if after['fully_verified'] - before['fully_verified'] != len(edits):
        raise ValueError('Incorrect whole-hex gain.')
    report = {'source': SOURCE, 'before': before, 'after': after,
              'newly_complete': len(edits), 'backup': str(args.backup)}
    if args.apply:
        saved, applied = apply_review(terrain, transport, manifest, approvals, cells, args.backup)
        if saved != expected or applied != edits:
            raise ValueError('Saved edits differ from the review plan.')
        args.batch.write_text(json.dumps({**batch, **report, 'edits': edits}, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
