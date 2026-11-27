"""Read-only transport screening on Windows with the host disconnected."""

from collections import Counter, defaultdict
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import argparse
import json
import struct
import subprocess
import os
import sys
import zlib

PROJECT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT))
import numpy as np
from audit_tools.windows_map_rgb import open_rgb
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, hex_vertices, is_playable_hex, printed_hex_number

REGIONS = {(board, region['name']): region for board, definition in barbarossa_grids.items()
           for region in definition['regions']}
TERRAIN = PROJECT / 'map_terrain.json'
TRANSPORT = PROJECT / 'map_transport.json'
SHEET_SIZE = 30
DEFAULT_OUTPUT = PROJECT / 'tmp' / 'offline-transport-audit'
REMAINING_BOARDS = ('Map 2', 'Map 5', 'Map 6')

@lru_cache(maxsize=20)
def stroke_indices(width):
    offsets = np.r_[np.arange(-19, -4), np.arange(5, 20)]
    centers = np.arange(3, width - 3)
    slopes = np.linspace(-1.8, 1.8, 13)
    x = np.rint(centers[None, None, :] + slopes[:, None, None] * offsets[None, :, None]).astype(int)
    valid = (x >= 6) & (x < width - 6)
    return np.clip(x, 6, width - 7), (21 + offsets)[None, :, None], valid

def strength(strip):
    rgb = strip.astype(np.int16)
    x, y, valid = stroke_indices(strip.shape[1])
    luma = rgb.sum(axis=2)
    blue = (rgb[:, :, 2] - rgb[:, :, 0] >= 24) & (rgb[:, :, 1] - rgb[:, :, 0] >= 12)
    center = luma[y, x]
    contrast = np.minimum(luma[y, x - 5], luma[y, x + 5]) - center
    dry = valid & ~blue[y, x] & ~blue[y, x-5] & ~blue[y, x+5]
    line = (contrast >= 78) & dry
    line_score = np.minimum(line[:, :15].sum(axis=1), line[:, 15:].sum(axis=1)).max()
    ink = np.all(rgb == (29, 31, 28), axis=2)
    dots = (ink[y, x-1] | ink[y, x] | ink[y, x+1]) & valid
    dot_a, dot_b = dots[:, :15], dots[:, 15:]
    n_a, n_b = dot_a.sum(axis=1), dot_b.sum(axis=1)
    dashed = (n_a >= 4) & (n_b >= 4) & (n_a <= 11) & (n_b <= 11) & dot_a[:, -6:].any(axis=1) & dot_b[:, :6].any(axis=1)
    dry_banks = (dry[:, :15].sum(axis=1) >= 11) & (dry[:, 15:].sum(axis=1) >= 11)
    water = blue[y, x-5] & blue[y, x+5] & valid
    water_banks = (water[:, :15].sum(axis=1) >= 9) & (water[:, 15:].sum(axis=1) >= 9)
    land_dashes = bool(np.any(dashed & dry_banks))
    ferry_dashes = bool(np.any(dashed & water_banks))
    return int(line_score), land_dashes, ferry_dashes

def geometry(key):
    grid = REGIONS[key[:2]]['grid']
    center = hex_center(grid, *key[2:])
    return np.asarray(hex_vertices(grid, *center))

def side_strip(image, a, b):
    length = np.linalg.norm(b-a)
    tangent = (b-a)/length
    normal = np.array((-tangent[1], tangent[0]))
    columns = np.arange(-int(length/2)+4, int(length/2)-3)
    if len(columns) < 19:
        return None
    p = (a+b)/2 + columns[None,:,None]*tangent + np.arange(-21,22)[:,None,None]*normal
    x,y = np.moveaxis(np.rint(p).astype(int),-1,0)
    if x.min()<0 or y.min()<0 or x.max()>=image.shape[1] or y.max()>=image.shape[0]:
        return None
    return image[y,x]

def png_write(path, pixels):
    def chunk(tag, data):
        return struct.pack('>I',len(data)) + tag + data + struct.pack('>I',zlib.crc32(tag+data))
    height,width = pixels.shape[:2]
    pixels = b''.join(b'\0' + row.tobytes() for row in pixels)
    path.write_bytes(b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR',struct.pack('>IIBBBBB',width,height,8,2,0,0,0))
                     + chunk(b'IDAT',zlib.compress(pixels,5)) + chunk(b'IEND',b''))

def page(image, candidates, path):
    if not candidates:
        return
    canvas=np.full((((len(candidates)+5)//6)*154,6*156,3),255,np.uint8)
    for i,row in enumerate(candidates):
        vertices=geometry(tuple(row['key']))
        x0,y0=np.floor(vertices.min(axis=0)-6).astype(int)
        x1,y1=np.ceil(vertices.max(axis=0)+6).astype(int)
        if x0<0 or y0<0 or x1>image.shape[1] or y1>image.shape[0]:
            continue
        tile=image[y0:y1,x0:x1]
        scale=min(150/tile.shape[0], 150/tile.shape[1])
        ys=(np.arange(int(tile.shape[0]*scale))/scale).astype(int)
        xs=(np.arange(int(tile.shape[1]*scale))/scale).astype(int)
        off_y,off_x=i//6*154,i%6*156
        canvas[off_y:off_y+len(ys),off_x:off_x+len(xs)]=tile[ys[:,None],xs]
    png_write(path,canvas)

def scan(image, targets):
    candidates=[]
    counts=Counter()
    for index, (key, surface) in enumerate(targets):
        if index % 256 == 0:
            require_disconnected()
        vertices=geometry(key)
        sides=[]
        missing=0
        for side,a in enumerate(vertices):
            strip=side_strip(image,a,vertices[(side+1)%6])
            if strip is None:
                missing+=1
                continue
            magnitude,dashes,ferry=strength(strip)
            if magnitude>=11 or dashes or ferry:
                sides.append(dict(side=side,strength=magnitude,dashes=dashes,ferry=ferry))
        counts['considered']+=1
        if missing:
            counts['at least one edge unavailable']+=1
        else:
            counts['all six edges scanned']+=1
        if sides:
            counts['flagged']+=1
            candidates.append(dict(key=key,surface=surface,
                                   printed=printed_hex_number(REGIONS[key[:2]],*key[2:]),edges=sides))
    candidates.sort(key=lambda row:(-sum(e['strength']>=11 for e in row['edges']),
                                   -len(row['edges']),-max(e['strength'] for e in row['edges']),row['key']))
    return counts,candidates

def require_disconnected():
    """Fail closed when Windows reports an active non-loopback interface."""
    if sys.platform != 'win32':
        raise SystemExit('This offline launcher requires Windows.')
    powershell = (Path(os.environ['SystemRoot']) / 'System32' / 'WindowsPowerShell'
                  / 'v1.0' / 'powershell.exe')
    script = """
$ErrorActionPreference = 'Stop'
[Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
    Where-Object { $_.OperationalStatus -eq 'Up' -and $_.NetworkInterfaceType -ne 'Loopback' } |
    ForEach-Object { $_.Name }
"""
    result = subprocess.run([str(powershell), '-NoProfile', '-NonInteractive', '-Command', script],
                            capture_output=True, text=True, check=False)
    if result.returncode != 0 or result.stderr.strip():
        raise SystemExit('Could not confirm the network is disconnected. No scan was started.')
    if result.stdout.strip():
        raise SystemExit('Disconnect these active network interfaces before starting:\n'
                         + result.stdout.strip())


def input_snapshot(output):
    raw, links = TERRAIN.read_bytes(), TRANSPORT.read_bytes()
    fingerprints = dict(terrain_sha256=sha256(raw).hexdigest(), transport_sha256=sha256(links).hexdigest())
    output.mkdir(parents=True, exist_ok=True)
    manifest = output / 'input-fingerprints.json'
    if manifest.exists():
        if json.loads(manifest.read_bytes()) != fingerprints:
            raise SystemExit('The saved map changed. Use a new --output folder for this audit.')
    else:
        manifest.write_text(json.dumps(fingerprints, indent=2), encoding='utf-8')
    return raw, links, fingerprints


def write_report(path, report):
    temporary = path.with_suffix('.json.tmp')
    temporary.write_text(json.dumps(report, indent=2), encoding='utf-8')
    temporary.replace(path)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--board', action='append', choices=barbarossa_grids,
                        help='Select a board. Defaults to Maps 2, 5, and 6.')
    parser.add_argument('--output', type=Path, default=DEFAULT_OUTPUT)
    parser.add_argument('--check-only', action='store_true', help='Check disconnection without reading the map.')
    args = parser.parse_args()
    require_disconnected()
    if args.check_only:
        print('No active non-loopback network interfaces. No map was read.')
        return

    output = args.output.resolve()
    if output == PROJECT or output in (TERRAIN, TRANSPORT):
        raise SystemExit('Choose a separate output folder.')
    raw, links, hashes = input_snapshot(output)
    linked = {tuple(r[name]) for r in json.loads(links)['connections'] for name in ('source_key', 'target_key')}
    targets = defaultdict(list)
    excluded = defaultdict(Counter)
    for row in json.loads(raw)['hexes']:
        key = tuple(row['key'])
        props = row['properties']
        if props.get('transport_review_status') != 'Verified':
            continue
        if not is_playable_hex(*key):
            excluded[key[0]]['nonplayable records'] += 1
        elif key in linked:
            excluded[key[0]]['records with saved links'] += 1
        else:
            targets[key[0]].append((key, props.get('surface')))

    for board in dict.fromkeys(args.board or REMAINING_BOARDS):
        require_disconnected()
        name = board.split()[-1]
        report_path = output / f'board-{name}.json'
        if report_path.is_file():
            saved = json.loads(report_path.read_bytes())
            if any(saved.get(k) != value for k, value in hashes.items()):
                raise SystemExit(f'The saved {board} report has a different input snapshot.')
            print(board, saved['counts'], '(already scanned)', flush=True)
            continue
        print(f'Scanning {board} ({len(targets[board])} records)...', flush=True)
        with open_rgb(PROJECT / 'assets' / 'maps' / barbarossa_grids[board]['filename']) as image:
            counts, candidates = scan(image, targets[board])
            pages = {}
            for scope, rows in (('land', [r for r in candidates if r['surface'] != 'Water']),
                                ('water', [r for r in candidates if r['surface'] == 'Water'])):
                for offset in range(0, len(rows), SHEET_SIZE):
                    require_disconnected()
                    batch = rows[offset:offset + SHEET_SIZE]
                    sheet = f'{name}-{scope}-{1 + offset // SHEET_SIZE}'
                    page(image, batch, output / f'{sheet}.png')
                    pages[sheet] = [r['key'] for r in batch]
        require_disconnected()
        write_report(report_path, dict(**hashes, board=board, counts=counts, candidates=candidates,
                                       pages=pages, excluded=excluded[board]))
        print(board, dict(counts), flush=True)
    print(f'Audit scan complete. Results: {output}', flush=True)


if __name__ == '__main__':
    main()
