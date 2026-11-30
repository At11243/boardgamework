"""Render native verification panels and a separate blind crossing challenge."""
import argparse
from hashlib import sha256
import json
import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QPointF, QRectF
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImage, QImageReader, QPainter, QPen
from PySide6.QtWidgets import QApplication

from audit_tools.map_vision_pilot import edge_sample
from audit_tools.terrain import crop_hex, region_for
from maps.campaign_grid_definitions import barbarossa_grids
from maps.hex_model import hex_center, hex_vertices, printed_hex_number


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--preview', default='native-preview.json')
    parser.add_argument('--manifest', default='native-manifest.json')
    parser.add_argument('--prefix', default='')
    parser.add_argument('--skip-fresh', action='store_true')
    args = parser.parse_args()
    root = args.root
    if (root / args.manifest).exists():
        raise ValueError('Frozen native manifest exists.')
    preview = json.loads((root / args.preview).read_bytes())
    for field, file in (('terrain_sha256', 'map_terrain.json'), ('transport_sha256', 'map_transport.json')):
        if sha256(Path(file).read_bytes()).hexdigest() != preview[field]:
            raise ValueError('Map changed since preview.')
    app = QApplication.instance() or QApplication([])
    QFontDatabase.addApplicationFont('C:/Windows/Fonts/arial.ttf')
    QImageReader.setAllocationLimit(2048)
    sheets, sources = {}, {}
    groups = {}
    for row in preview['candidates']:
        groups.setdefault('+'.join(row['terrain']), []).append(row)
    image, board = None, None
    def load(name):
        path = Path('assets/maps') / barbarossa_grids[name]['filename']
        sources[name] = {'file': str(path), 'sha256': sha256(path.read_bytes()).hexdigest()}
        return QImage(str(path))
    for terrain, rows in sorted(groups.items()):
        prefix = args.prefix + terrain.replace('/', '-').lower()
        for start in range(0, len(rows), 48):
            name = f'{prefix}-{start//48+1:02d}.png'
            sheet = QImage(1360, 1230, QImage.Format.Format_RGB32)
            sheet.fill(QColor('white'))
            painter = QPainter(sheet)
            painter.setFont(QFont('Arial', 9))
            panels = []
            for i, row in enumerate(rows[start:start+48]):
                key = row['key']
                if board != key[0]:
                    board, image = key[0], load(key[0])
                region = region_for(key)
                cx, cy = hex_center(region['grid'], *key[2:])
                crop, _, geometry = crop_hex(image, key, padding=4)
                x, y = i % 8 * 170, i // 8 * 205
                painter.drawImage(QRectF(x+3, y, 164, 176), image, QRectF(cx-82, cy-88, 164, 176))
                painter.setPen(QColor('black'))
                painter.drawText(x+3, y+189, f'{i+1} {key[0]} {key[1]}')
                painter.drawText(x+3, y+202, f'{key[2]},{key[3]} #{printed_hex_number(region,*key[2:])}')
                panels.append({**row, 'panel': i+1, 'clipped': crop is None})
            painter.end()
            sheet.save(str(root/name))
            sheets[name] = panels
    manifest = {**preview, 'sheets': sheets, 'source_artwork': sources}
    (root / args.manifest).write_text(json.dumps(manifest, indent=2))
    if args.skip_fresh:
        print('Native panels',len(preview['candidates']),'sheets',len(sheets),flush=True)
        return
    challenge = json.loads((root / 'fresh-queue.json').read_bytes())['labels']
    challenge_sheets = {}
    for start in range(0, len(challenge), 24):
        name = f'fresh-{start//24+1:02d}.png'
        sheet = QImage(1000, 1740, QImage.Format.Format_RGB32)
        sheet.fill(QColor('white'))
        painter = QPainter(sheet)
        painter.setFont(QFont('Arial', 9))
        panels = []
        for i, row in enumerate(challenge[start:start+24]):
            key, side = row['key'], row['side']
            if board != key[0]:
                board, image = key[0], load(key[0])
            vertices = hex_vertices(region_for(key)['grid'], *hex_center(region_for(key)['grid'],*key[2:]))
            a, b = vertices[side], vertices[(side+1)%6]
            mx, my = (a[0]+b[0])/2, (a[1]+b[1])/2
            x, y = i % 4 * 250, i // 4 * 290
            painter.drawImage(QRectF(x, y, 200, 180), image, QRectF(mx-100,my-90,200,180))
            painter.setPen(QPen(QColor('magenta'), 1))
            for vx, vy in (a,b):
                painter.drawEllipse(QPointF(x+vx-mx+100,y+vy-my+90),3,3)
            pixels = edge_sample(image,key,side,depth=36,endpoint_margin=-8)
            strip = QImage(pixels.data,pixels.shape[1],pixels.shape[0],pixels.strides[0],QImage.Format.Format_RGB888).copy()
            painter.drawImage(QPointF(x,y+182),strip)
            painter.setPen(QColor('black'))
            painter.drawText(x+95,y+200,f'{row["queue_id"]} {key[0]} {key[1]}')
            painter.drawText(x+95,y+216,f'{key[2]},{key[3]} side {side}')
            painter.drawText(x+95,y+232,'No model scores shown')
            panels.append({'panel':i+1, 'queue_id':row['queue_id']})
        painter.end()
        sheet.save(str(root/name))
        challenge_sheets[name] = panels
    (root/'fresh-sheets.json').write_text(json.dumps(challenge_sheets,indent=2))
    print('Native panels',len(preview['candidates']),'sheets',len(sheets),'blind challenge',len(challenge),flush=True)


if __name__ == '__main__':
    main()
