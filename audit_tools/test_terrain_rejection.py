import unittest
import numpy as np
from audit_tools.terrain_rejection import fit_gate,gate_score,spatial_masks

class RejectionTests(unittest.TestCase):
    def test_target_other_separation_and_saved_model_roundtrip(self):
        import tempfile
        from pathlib import Path
        x=np.array([[0,0],[.1,.1],[.2,0],[5,5],[5.1,5],[5,5.1]])
        y=np.array([-1,-1,-1,1,1,1])
        for kind in ['ridge1','ridge10','knn3','knn5']:
            model=fit_gate(x,y,kind);score=gate_score(x,model)
            self.assertTrue(np.isfinite(score).all());np.testing.assert_array_equal(np.where(score>0,1,-1),y)
            with tempfile.TemporaryDirectory() as folder:
                p=Path(folder)/'gate.npz';np.savez_compressed(p,**model);loaded=dict(np.load(p));loaded['kind']=str(loaded['kind'])
                np.testing.assert_allclose(gate_score(x,loaded),score)

    def test_spatial_buffer_and_evaluation_exclusion(self):
        groups=[('Map 6',0,0),('Map 6',1,1),('Map 6',2,0),('Map 9',0,0),('Map 12',0,0)]
        train,val=spatial_masks(groups,np.array([True,True,True,False,True]),groups[0])
        np.testing.assert_array_equal(train,[False,False,True,False,True])
        np.testing.assert_array_equal(val,[True,False,False,False,False])
        self.assertFalse(np.any(train&val))

    def test_missing_other_class_refuses_fit(self):
        with self.assertRaises(ValueError):fit_gate(np.zeros((3,2)),np.ones(3),'ridge1')

if __name__=='__main__':unittest.main()
