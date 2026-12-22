import importlib.util
import unittest
from pathlib import Path
import numpy as np
from engine.semantic_relevance import relevance, score_passages

spec=importlib.util.spec_from_file_location('passage_utils',Path(__file__).resolve().parents[2]/'fileflow-semantic/passage_utils.py')
utils=importlib.util.module_from_spec(spec);spec.loader.exec_module(utils)

class Tokenizer:
    def encode(self,text,**kwargs):return text.split()
    def decode(self,ids,**kwargs):return ' '.join(ids)

class SemanticRelevanceTests(unittest.TestCase):
    def test_no_redundant_tail_at_window_boundary(self):
        for size,expected in [(315,1),(316,1),(317,1),(379,1),(380,1),(381,2),(696,2),(697,3),(1012,3)]:
            with self.subTest(tokens=size):
                chunks=list(utils.split_passages(' '.join(f'word{i}' for i in range(size)),Tokenizer()))
                self.assertEqual(len(chunks),expected)
                words={word for chunk in chunks for word in chunk.split()}
                self.assertEqual(len(words),size)
                self.assertTrue(all(len(chunk.split())>=65 or size<65 for chunk in chunks))
    def test_discards_junk_but_keeps_short_phrases(self):
        for text in ['.', '...', '123456 2026']:
            self.assertEqual(list(utils.split_passages(text,Tokenizer())),[])
        self.assertEqual(list(utils.split_passages('Tax fraud',Tokenizer())),['Tax fraud'])
        self.assertTrue(utils.usable_text('غش في الامتحان'))
        self.assertTrue(utils.usable_text('Fraud'))
        self.assertTrue(utils.usable_text('غش'))
    def test_relevance_requires_absolute_and_query_specific_evidence(self):
        self.assertIsNone(relevance([1.],[.99],[.9]))
        self.assertIsNone(relevance([1.],[0.],[.77]))
        self.assertIsNone(relevance([float('nan')],[0.],[1.]))
        self.assertGreater(relevance([1.],[.9],[.85]),0)
        self.assertIsNone(relevance([1.],[.95],[1.], 'replayability'))
        self.assertIsNotNone(relevance([1.],[.8],[1.], 'Fraud'))
        with self.assertRaises(ValueError):relevance([1.],[0.,0.],[1.])

    def test_vectorised_scoring_matches_scalar_rule(self):
        query=[1.,0.];reference=[.6,.8]
        vectors=np.array([[1.,0.],[.79,.61],[.95,.1],[float('nan'),0.],[.95,.05],[.7,0.],[.85,-.2]],dtype=np.float16)
        texts=['long enough passage about something','x','also long enough passage text','nan','ab','low similarity','short but strong']
        short=np.array([False,False,False,False,True,False,True])
        indexes,margins,similarities=score_passages(query,reference,vectors,short)
        expected=[i for i,(v,t) in enumerate(zip(vectors.astype(float).tolist(),texts)) if relevance(query,reference,v,t if short[i] else None) is not None]
        self.assertEqual(indexes.tolist(),expected)
        self.assertEqual(expected,[0,2,4,6])
        self.assertTrue(all(s>=.78 for s in similarities.tolist()))
        self.assertEqual(len(score_passages(query,reference,np.zeros((0,0),dtype=np.float16),np.zeros(0,dtype=bool))[0]),0)
        with self.assertRaises(ValueError):score_passages(query,reference,np.zeros((1,3)),np.zeros(1,dtype=bool))
