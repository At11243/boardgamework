import json,tempfile,unittest,hashlib,contextlib,io
from pathlib import Path
from unittest.mock import patch
from audit_tools import pipeline_validation_batch as pipeline

class FrozenValidationTests(unittest.TestCase):
    def test_scores_other_rejections_and_preserves_answers_and_checks_freeze(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory)
            labels=['Steppe','Swamp','Other','Mixed'];suggestions=['Steppe',None,None,'Clear']
            queue=[{'queue_id':str(i),'key':['Map 8','R',i,0]} for i in range(4)]
            answers={z['queue_id']:{'key':z['key'],'label':labels[i]} for i,z in enumerate(queue)}
            predictions=[{'key':z['key'],'suggested_terrain':suggestions[i],'sampling_frame':'random frame' if i<3 else 'challenge stratum'} for i,z in enumerate(queue)]
            for name,data in [('review_queue.json',queue),('human_labels.json',answers),('frozen_predictions.json',predictions)]:
                (root/name).write_text(json.dumps(data))
            before=(root/'human_labels.json').read_bytes()
            (root/'protocol.json').write_text(json.dumps({'frozen_sha256':{'frozen_predictions.json':hashlib.sha256((root/'frozen_predictions.json').read_bytes()).hexdigest()},'rules':'test'}))
            with patch.object(pipeline,'OUT',root),contextlib.redirect_stdout(io.StringIO()):
                pipeline.score();r=json.loads((root/'frozen_results.json').read_text())
                self.assertEqual(r['all']['other_rejected'],1);self.assertEqual(r['all']['target_rejections'],1)
                self.assertEqual(r['all']['correct_target_suggestions'],1);self.assertEqual(r['all']['mixed_unsure'],1)
                self.assertEqual(r['random_frame']['count'],3);self.assertEqual(r['challenge']['count'],1)
                self.assertEqual((root/'human_labels.json').read_bytes(),before)
                (root/'frozen_predictions.json').write_text('[]')
                with self.assertRaises(AssertionError):pipeline.score()

if __name__=='__main__':unittest.main()
