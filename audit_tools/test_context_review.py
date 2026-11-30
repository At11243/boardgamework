from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np
from PySide6.QtGui import QColor,QImage

from audit_tools.apply_context_visual_review import apply_review,plan_review,collect,SOURCE
from audit_tools.campaign_review import pending_components
from audit_tools.map_vision_pilot import edge_sample
from audit_tools.model_agreement import load_cnn
from audit_tools.review_training import export_reviews
from audit_tools.transport_cnn import context_patch_grid,fit,forward


class ContextReviewTests(unittest.TestCase):
    def fixture(self,existing=False):
        key=['Map 9','FB-RF',10,63]
        props={'weather_zone':'CC','future':{'zero':0,'unknown':None}}
        data={'future_root':[None,0], 'hexes':[{'key':key,'properties':props,'future_row':True}] if existing else []}
        raw=json.dumps(data).encode();links=b'{"connections":[],"future_transport":0}'
        manifest={'terrain_sha256':sha256(raw).hexdigest(),'transport_sha256':sha256(links).hexdigest(),
                  'candidates':[{'key':key,'terrain':['Desert'],'surface':'Land','clipped':False,'pending':pending_components(props if existing else {})}]}
        approvals=[{'key':key,'sheet':'native','panel':1}]
        return raw,links,manifest,approvals,{tuple(key)}

    def test_temporary_add_and_existing_record_preserve_all_other_fields(self):
        for existing in (False,True):
            raw,links,m,approvals,cells=self.fixture(existing)
            with TemporaryDirectory() as directory:
                root=Path(directory);terrain=root/'terrain.json';transport=root/'transport.json';backup=root/'recovery.zip'
                terrain.write_bytes(raw);transport.write_bytes(links)
                saved,edits=apply_review(terrain,transport,m,approvals,cells,backup)
                self.assertEqual(edits[0]['new_record'],not existing)
                self.assertEqual(saved['future_root'],[None,0])
                if existing:
                    self.assertTrue(saved['hexes'][0]['future_row'])
                    self.assertEqual(saved['hexes'][0]['properties']['future'],{'zero':0,'unknown':None})
                    self.assertEqual(saved['hexes'][0]['properties']['weather_zone'],'CC')
                self.assertFalse(any(pending_components(saved['hexes'][0]['properties']).values()))
                self.assertEqual(transport.read_bytes(),links)
                with ZipFile(backup) as z:self.assertEqual(z.read('terrain.json'),raw)
                labels=export_reviews({'source':'native_context_visual_20261127','edits':edits})['labels']
                self.assertEqual(len(labels),6)
                self.assertEqual({r['context'] for r in labels},{'Land'})
                self.assertEqual({r['terrain_context'] for r in labels},{'Desert'})

    def test_existing_terrain_manual_positive_and_stale_files_are_rejected(self):
        for field,value in (('terrain',['Woods']),('surface','Water'),('reefs','Present'),('transport_review_status','In progress')):
            raw,links,m,approvals,cells=self.fixture(True)
            data=json.loads(raw);data['hexes'][0]['properties'][field]=value
            changed=json.dumps(data).encode();m['terrain_sha256']=sha256(changed).hexdigest()
            m['candidates'][0]['pending']=pending_components(data['hexes'][0]['properties'])
            with self.assertRaises(ValueError):plan_review(changed,links,m,approvals,cells)
        args=self.fixture()
        with self.assertRaisesRegex(ValueError,'changed'):plan_review(args[0]+b' ',*args[1:])

    def test_visual_terrain_override_is_explicit_and_fills_only_blank_values(self):
        raw,links,m,approvals,cells=self.fixture()
        approvals[0]['confirmed_terrain']=['Salt Marsh']
        data,edits=plan_review(raw,links,m,approvals,cells)
        self.assertEqual(data['hexes'][0]['properties']['terrain'],['Salt Marsh'])
        self.assertEqual(edits[0]['confirmed_terrain'],['Salt Marsh'])
        raw,links,m,approvals,cells=self.fixture(True)
        original=json.loads(raw);original['hexes'][0]['properties']['terrain']=['Sandy Desert']
        raw=json.dumps(original).encode();m['terrain_sha256']=sha256(raw).hexdigest()
        approvals[0]['confirmed_terrain']=['Salt Marsh']
        with self.assertRaisesRegex(ValueError,'Existing terrain'):plan_review(raw,links,m,approvals,cells)

    def test_duplicate_clipped_outside_or_linked_approval_rejected(self):
        raw,links,m,approvals,cells=self.fixture()
        with self.assertRaises(ValueError):plan_review(raw,links,m,approvals*2,cells)
        with self.assertRaises(ValueError):plan_review(raw,links,m,approvals,set())
        m['candidates'][0]['clipped']=True
        with self.assertRaises(ValueError):plan_review(raw,links,m,approvals,cells)
        m['candidates'][0]['clipped']=False
        links=json.dumps({'connections':[{'source_key':approvals[0]['key'],'target_key':approvals[0]['key']}]}).encode()
        m['transport_sha256']=sha256(links).hexdigest()
        with self.assertRaises(ValueError):plan_review(raw,links,m,approvals,cells)

    def test_source_artwork_changes_invalidate_frozen_visual_review(self):
        raw,links,m,approvals,cells=self.fixture()
        with TemporaryDirectory() as directory:
            root=Path(directory);source=root/'source.png';sheet=root/'native.png'
            source.write_bytes(b'synthetic original');sheet.write_bytes(b'synthetic panel')
            m['source_artwork']={'synthetic':{'file':str(source),'sha256':sha256(source.read_bytes()).hexdigest()}}
            row={**m['candidates'][0],'panel':1};m['sheets']={'native.png':[row]}
            (root/'native-manifest.json').write_text(json.dumps(m))
            decision={'source':SOURCE,'reviewer':'assistant_direct_visual','reviews':[{'sheet':'native.png',
                'image_sha256':sha256(sheet.read_bytes()).hexdigest(),'verify':[1]}]}
            (root/'native-decisions.json').write_text(json.dumps(decision))
            self.assertEqual(len(collect(root)[1]),1)
            source.write_bytes(b'changed source')
            with self.assertRaisesRegex(ValueError,'artwork changed'):collect(root)

    def test_wider_sampler_retains_legacy_center_and_adds_corner_context(self):
        image=QImage(400,400,QImage.Format.Format_RGB32);image.fill(QColor('white'))
        image.setPixelColor(247,200,QColor('black'))
        with patch('audit_tools.map_vision_pilot.region_for',return_value={'grid':{}}), \
             patch('audit_tools.map_vision_pilot.hex_center',return_value=(200,200)), \
             patch('audit_tools.map_vision_pilot.hex_vertices',return_value=[(160,200),(240,200)]):
            original=edge_sample(image,['synthetic','A',1,1],0)
            wide=edge_sample(image,['synthetic','A',1,1],0,depth=36,endpoint_margin=-8)
        np.testing.assert_array_equal(original,wide[12:-12,11:-11])
        self.assertEqual(original.shape,(49,75,3));self.assertEqual(wide.shape,(73,97,3))
        self.assertTrue((original==255).all());self.assertTrue((wide==0).any())

    def test_context_checkpoint_requires_its_sampler_and_matches_direct_forward(self):
        pixels=np.random.default_rng(2).integers(0,255,(73,91,3),dtype=np.uint8)
        grids=context_patch_grid(pixels)
        self.assertEqual(len(grids),15)
        weights=fit([(grids,0),(grids,1)],0,peak_pooling=True)
        self.assertEqual(sum(w.size for w in weights),1090)
        with TemporaryDirectory() as directory:
            path=Path(directory)/'context.npz'
            np.savez(path,**dict(zip(('kernel','bias','head','intercept'),weights)),classes=('No crossing','Crossing'),
                     contrast=True,input_mode='edge-context-v1',sampling_depth=36,sampling_endpoint_margin=-8,
                     training_boards=('Map 5',))
            with self.assertRaisesRegex(ValueError,'sampling'):load_cnn(path)
            classify=load_cnn(path,evaluation_boards=('Map 8',),expected_sampling=(36,-8))
            label,margin=classify(pixels);logits=forward(grids,weights)[0]
            self.assertEqual(label,('No crossing','Crossing')[int(logits.argmax())])
            self.assertAlmostEqual(margin,float(abs(logits[1]-logits[0])))
            with self.assertRaisesRegex(ValueError,'73-row'):classify(pixels[:49])
            with self.assertRaisesRegex(ValueError,'evaluation board'):
                load_cnn(path,evaluation_boards=('Map 5',),expected_sampling=(36,-8))


if __name__=='__main__':unittest.main()
