import json, tempfile, unittest
from pathlib import Path
import numpy as np
from audit_tools.terrain_baseline import fit, predict
from audit_tools.terrain_labeler import save_labels

class TerrainToolsTests(unittest.TestCase):
    def test_separable_centroids_and_finite_scores(self):
        x=np.array([[0,0],[.1,0],[5,5],[5.1,5],[10,0],[10.1,0]])
        model=fit(x,['Clear','Clear','Steppe','Steppe','Swamp','Swamp'])
        scores,_=predict(x,model)
        np.testing.assert_array_equal(scores.argmax(axis=1),[0,0,1,1,2,2])
        np.testing.assert_allclose(scores.sum(axis=1),1)
        self.assertTrue(np.isfinite(scores).all())

    def test_atomic_labels_backup_preserves_unknown_fields(self):
        with tempfile.TemporaryDirectory() as directory:
            p=Path(directory)/'labels.json'; original={'T1':{'label':'Clear','extra':17}}
            save_labels(p,original); updated={**original,'T2':{'label':'Steppe'}}; save_labels(p,updated)
            self.assertEqual(json.loads(p.read_text()),updated)
            self.assertEqual(json.loads(p.with_suffix('.json.bak').read_text()),original)
            self.assertFalse(p.with_suffix('.json.tmp').exists())

    def test_evaluation_board_not_in_seed_labels(self):
        p=Path('audits/20261109/terrain/seed_labels_pending_swamp.json')
        self.assertTrue(all(z['key'][0]!='Map 9' for z in json.loads(p.read_text())))

    def test_detail_save_preserves_existing_answer_and_unknown_fields(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QImage
        from audit_tools.terrain_labeler import Labeler
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);crop=root/'crop.png';im=QImage(20,20,QImage.Format.Format_RGB32);im.fill(0);im.save(str(crop))
            q=[{'queue_id':'X1','key':['Map 12','test',1,1],'hex_id':'test','crop':str(crop),'split':'evaluation'}]
            (root/'review_queue.json').write_text(json.dumps(q))
            original={'X1':{'key':q[0]['key'],'label':'Other','status':'needs_review','seconds':12,'background':'Unknown','unknown_field':17},'untouched':{'extra':True}}
            (root/'human_labels.json').write_text(json.dumps(original))
            window=Labeler(root,review_other=True);window.details.setText('Salt Marsh, Woods, Salt Marsh');window.notes.setText('Color unclear');window.save_details()
            saved=json.loads((root/'human_labels.json').read_text())
            self.assertEqual(saved['X1']['terrain_details'],['Salt Marsh','Woods'])
            self.assertEqual(saved['X1']['label'],'Other');self.assertEqual(saved['X1']['seconds'],12)
            self.assertEqual(saved['X1']['unknown_field'],17);self.assertEqual(saved['untouched'],original['untouched'])
            self.assertEqual(json.loads((root/'human_labels.json.bak').read_text()),original)
            window.close()

    def test_new_details_save_and_navigation_survive_reopen_and_merge(self):
        import os
        os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
        from PySide6.QtWidgets import QApplication
        from PySide6.QtGui import QImage
        from audit_tools.terrain_labeler import Labeler
        app=QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory);crop=root/'crop.png';im=QImage(20,20,QImage.Format.Format_RGB32);im.fill(0);im.save(str(crop))
            q=[{'queue_id':f'X{i}','key':['Map 8','test',i,0],'hex_id':str(i),'crop':str(crop),'split':'evaluation'} for i in range(3)]
            (root/'review_queue.json').write_text(json.dumps(q))
            original={'X0':{'label':'Steppe','unknown':17}}
            (root/'human_labels.json').write_text(json.dumps(original))
            window=Labeler(root,unanswered_only=True);self.assertEqual(len(window.queue),2)
            window.detail_choice.setCurrentText('Salt Marsh');window.add_detail();window.save_button.click()
            saved=json.loads((root/'human_labels.json').read_text())
            self.assertEqual(saved['X1']['label'],'Other');self.assertEqual(saved['X1']['terrain_details'],['Salt Marsh'])
            self.assertIn('Saved X1',window.saved_status.text())
            # Simulate another window adding an unrelated field after this one opened.
            saved['X0']['external']='retained';(root/'human_labels.json').write_text(json.dumps(saved))
            window.move(1);window.details.setText('Hills, Woods');window.notes.setText('Uncertain background');window.move(1)
            saved=json.loads((root/'human_labels.json').read_text())
            self.assertEqual(saved['X2']['label'],'Mixed');self.assertEqual(saved['X0']['external'],'retained')
            self.assertEqual(saved['X0']['unknown'],17);window.close()
            reopened=Labeler(root);reopened.index=1;reopened.show_crop()
            self.assertEqual(reopened.details.text(),'Salt Marsh');self.assertEqual(reopened.answers['X2']['notes'],'Uncertain background')
            reopened.close()

if __name__=='__main__': unittest.main()
