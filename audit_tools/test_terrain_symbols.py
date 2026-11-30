import unittest
import numpy as np
from PySide6.QtGui import QImage
from audit_tools.terrain_symbols import symbol_features,components,fit_model,classify
from audit_tools.terrain_water_evidence import lake_review_hint, water_evidence
from maps.artwork_symbols import OPEN_WATER

def image(array):
    a=np.ascontiguousarray(array,dtype=np.uint8)
    return QImage(a.data,a.shape[1],a.shape[0],a.shape[1]*3,QImage.Format.Format_RGB888).copy()

class SymbolTests(unittest.TestCase):
    def test_black_road_and_blended_halo_are_not_vegetation(self):
        a=np.full((50,50,3),[205,205,165],dtype=np.uint8)
        a[:,22:28]=[145,149,102] # colored anti-alias fringe
        a[:,24:26]=[30,30,30]
        _,_,ink=symbol_features(image(a),np.ones((50,50),bool))
        self.assertEqual(int(ink.sum()),0)

    def test_native_olive_symbol_survives_and_boundary_is_excluded(self):
        a=np.full((50,50,3),[205,205,165],dtype=np.uint8)
        a[20:24,20:23]=[145,149,102];a[0:3,0:3]=[145,149,102]
        mask=np.ones((50,50),bool);mask[:5]=False
        f,names,ink=symbol_features(image(a),mask)
        self.assertEqual(int(ink.sum()),12)
        self.assertEqual(len(f),len(names));self.assertTrue(np.isfinite(f).all())

    def test_components_and_both_classifiers(self):
        mask=np.zeros((10,10),bool);mask[1:3,1:3]=True;mask[7,7]=True
        self.assertEqual(sorted(len(p) for p in components(mask)),[1,4])
        x=np.array([[0,0],[.1,0],[5,5],[5.1,5],[10,0],[10.1,0]])
        y=np.array(['Clear','Clear','Steppe','Steppe','Swamp','Swamp'])
        for kind in ['centroid','knn3','knn5']:
            np.testing.assert_array_equal(classify(x,fit_model(x,y,kind)),y)

    def test_lake_dots_require_intact_ink_inside_hex(self):
        pixels = np.full((64, 64, 3), (197, 197, 162), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 64, 64),
                    'vertices': [(32, 4), (56, 18), (56, 46),
                                 (32, 60), (8, 46), (8, 18)]}
        pixels[29:35, 2:6] = OPEN_WATER
        self.assertEqual(water_evidence(pixels, geometry), 'none')
        pixels[25:32, 20:27] = OPEN_WATER
        self.assertEqual(water_evidence(pixels, geometry), 'ambiguous interior water')
        pixels[35:42, 32:39] = OPEN_WATER
        self.assertEqual(water_evidence(pixels, geometry), 'lake dots')
        pixels[29:32, 4:20] = OPEN_WATER
        self.assertEqual(water_evidence(pixels, geometry), 'edge or continuous water')

    def test_lake_review_hint_keeps_enclosed_dots_beside_edge_water(self):
        pixels = np.full((64, 64, 3), (197, 197, 162), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 64, 64),
                    'vertices': [(32, 4), (56, 18), (56, 46),
                                 (32, 60), (8, 46), (8, 18)]}
        pixels[20:44, 5:10] = OPEN_WATER
        pixels[24:31, 20:27] = OPEN_WATER
        self.assertIsNone(lake_review_hint('Lakes', .9, pixels, geometry)['suggestion'])
        pixels[34:41, 32:39] = OPEN_WATER
        hint = lake_review_hint('No lakes', .9, pixels, geometry)
        self.assertEqual(hint['suggestion'], 'Lakes')
        self.assertEqual(hint['enclosed_lake_dots'], 2)

    def test_lake_review_hint_flags_broad_water_with_separate_dots(self):
        pixels = np.full((120, 120, 3), (197, 197, 162), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 120, 120),
                    'vertices': [(60, 6), (106, 32), (106, 88),
                                 (60, 114), (14, 88), (14, 32)]}
        pixels[30:75, :30] = OPEN_WATER
        pixels[49:56, 46:53] = OPEN_WATER
        pixels[65:72, 67:74] = OPEN_WATER
        hint = lake_review_hint('Lakes', .9, pixels, geometry)
        self.assertEqual(hint['enclosed_lake_dots'], 2)
        self.assertIsNone(hint['suggestion'])
        self.assertIn('check surface', hint['review_reason'])

    def test_broad_water_inside_hex_is_not_a_lake_dot_pattern(self):
        pixels = np.full((56, 56, 3), (206, 204, 164), dtype=np.uint8)
        geometry = {'bbox': (0, 0, 56, 56),
                    'vertices': [(28, 4), (49, 16), (49, 40),
                                 (28, 52), (7, 40), (7, 16)]}
        pixels[18:35, 17:37] = OPEN_WATER
        self.assertEqual(water_evidence(pixels, geometry), 'edge or continuous water')

if __name__=='__main__':unittest.main()
