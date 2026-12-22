"""Highlighting inside semantic results: the closest sentence, shared words, and the PDF preview."""
import tempfile
import unittest
from pathlib import Path

from engine import preview
from engine.semantic_focus import (add_focus, add_terms, lookalike_only, query_stems, rerank, sentence_spans, single_word,
                                   term_spans, word_overlap)
from tests.pdf_helpers import annotation_counts


class SentenceTests(unittest.TestCase):
    def test_sentences_split_and_fragments_join_a_neighbour(self):
        text = 'Introduction. The game has strong replay value thanks to random maps. Fig. 3 shows the menu screen in detail.'
        pieces = [text[a:b] for a, b in sentence_spans(text)]
        self.assertEqual(pieces, ['Introduction. The game has strong replay value thanks to random maps.',
                                  'Fig. 3 shows the menu screen in detail.'])

    def test_long_runs_without_full_stops_are_split(self):
        text = ' '.join(f'word{i}' for i in range(120))
        spans = sentence_spans(text)
        self.assertGreater(len(spans), 2)
        self.assertTrue(all(b - a <= 240 for a, b in spans))
        self.assertEqual(spans[0][0], 0)
        self.assertEqual(spans[-1][1], len(text))

    def test_arabic_sentences(self):
        text = 'هذا تقرير عن المبيعات السنوية للشركة. ارتفعت الأرباح بنسبة كبيرة هذا العام؟ نعم بالتأكيد ارتفعت كثيرا جدا.'
        self.assertEqual(len(sentence_spans(text)), 3)


class TermTests(unittest.TestCase):
    def test_shared_words_use_simple_stems_and_skip_filler(self):
        stems = query_stems('documents about replays of games')
        text = 'Players replayed the game; replay value and gaming are discussed in this document.'
        found = [text[a:b] for a, b in term_spans(text, stems)]
        self.assertIn('game', found)
        self.assertIn('replay', found)
        self.assertIn('replayed', found)
        self.assertNotIn('document', found)   # "documents" is filler in a description

    def test_a_longer_lookalike_word_is_not_a_shared_word(self):
        stems = query_stems('steal')
        text = 'Stealth mechanics let you steal, and stealing is fun; he steals often.'
        self.assertEqual([text[a:b] for a, b in term_spans(text, stems)], ['steal', 'stealing', 'steals'])

    def test_one_word_lookalike_passages_are_recognised(self):
        self.assertTrue(single_word('steal'))
        self.assertFalse(single_word('stealing things from shops'))
        self.assertTrue(lookalike_only('steal', 'The stealth mechanics are great.'))
        self.assertFalse(lookalike_only('steal', 'Stealth helps you steal the key.'))
        self.assertFalse(lookalike_only('steal', 'The thief took the jewellery.'))   # meaning only: kept
        self.assertFalse(lookalike_only('steal money', 'The stealth mechanics are great.'))

    def test_arabic_article_and_letter_forms(self):
        stems = query_stems('أرباح الشركة')
        text = 'ارتفعت الارباح في شركة كبيرة'
        found = [text[a:b] for a, b in term_spans(text, stems)]
        self.assertEqual(found, ['الارباح', 'شركة'])


class FocusTests(unittest.TestCase):
    def test_best_sentence_is_marked(self):
        text = 'The weather was cold. Invoices are due within thirty days of delivery. Lunch was served at noon.'
        match = {'context': text, 'score': 1.0}
        vectors = {'The weather was cold.': [0., 1.], 'Invoices are due within thirty days of delivery.': [1., 0.],
                   'Lunch was served at noon.': [0.2, 0.9]}
        calls = []
        def embed(texts):
            calls.append(list(texts))
            return [vectors.get(t) for t in texts]
        add_focus([match], 'payment terms', [1., 0.], embed, 'model-a')
        self.assertEqual(match['focus']['text'], 'Invoices are due within thirty days of delivery.')
        self.assertEqual(text[match['focus']['start']:match['focus']['end']], match['focus']['text'])
        # The same passage and description later come from memory, without the model.
        again = {'context': text, 'score': 1.0}
        add_focus([again], 'payment terms', [1., 0.], embed, 'model-a')
        self.assertEqual(again['focus'], match['focus'])
        self.assertEqual(len(calls), 1)

    def test_single_sentence_needs_no_model_and_skipped_texts_are_safe(self):
        single = {'context': 'Only one sentence lives in this passage.', 'score': 1.0}
        skipped = {'context': 'First sentence is here now. Second sentence is here now.', 'score': .5}
        add_focus([single, skipped], 'anything', [1., 0.], lambda texts: [None] * len(texts))
        self.assertEqual(single['focus']['start'], 0)
        self.assertNotIn('focus', skipped)

    def test_terms_are_added_to_every_match(self):
        matches = [{'context': 'Quarterly revenue grew.'}, {'context': 'Nothing related.'}]
        add_terms(matches, 'revenues growth')
        self.assertEqual(matches[0]['terms'], [[10, 17]])
        self.assertEqual(matches[1]['terms'], [])


FONTS = [r'C:\Windows\Fonts\arial.ttf', r'C:\Windows\Fonts\tahoma.ttf',
         '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', '/usr/share/fonts/truetype/freefont/FreeSerif.ttf']


def _font_pdf(path, pages):
    """A PDF whose text keeps any Unicode (Helvetica cannot hold ligatures or Arabic)."""
    import ctypes
    import pypdfium2 as pdfium
    import pypdfium2.raw as pdfium_c
    font_path = next((Path(p) for p in FONTS if Path(p).is_file()), None)
    if font_path is None:
        raise unittest.SkipTest('No Unicode TrueType font on this computer.')
    data = font_path.read_bytes()
    buffer = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
    document = pdfium.PdfDocument.new()
    try:
        font = pdfium_c.FPDFText_LoadFont(document, buffer, len(data), pdfium_c.FPDF_FONT_TRUETYPE, 1)
        for lines in pages:
            page = document.new_page(595, 842)
            for y, text in lines:
                obj = pdfium_c.FPDFPageObj_CreateTextObj(document, font, ctypes.c_float(12))
                encoded = (text + '\x00').encode('utf-16-le')
                pdfium_c.FPDFText_SetText(obj, ctypes.cast(encoded, ctypes.POINTER(ctypes.c_ushort)))
                pdfium_c.FPDFPageObj_Transform(obj, 1, 0, 0, 1, 72, 842 - y)
                pdfium_c.FPDFPage_InsertObject(page, obj)
            page.gen_content()
            page.close()
        document.save(str(path))
    finally:
        document.close()


class PreviewTests(unittest.TestCase):
    def test_passage_text_from_the_model_is_found_on_the_page(self):
        # The model gives text back NFKC-folded ("\u00bd" -> "1\u20442", "\u2122" -> "TM", Arabic
        # presentation forms -> plain letters) with runs of spaces shrunk; the page keeps the originals.
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'offer.pdf'
            _font_pdf(path, [[(72, 'Save \u00bd on Caf\u00e9\u2122 orders'), (90, 'placed   before noon today.')]])
            model_text = 'Save 1\u20442 on Caf\u00e9TM orders placed before noon today.'
            data = preview.highlighted_pdf(path, [{'text': model_text, 'kind': 'semantic'}])
            self.assertIsNotNone(data)
            self.assertEqual(annotation_counts(data), [2])   # Both 5-word runs, across the line break.
            # Compared as typed, the model's text is not on the page.
            self.assertIsNone(preview.highlighted_pdf(path, [{'text': model_text, 'kind': 'exact'}]))

    def test_normalized_map_points_at_original_characters(self):
        folded, origin = preview._normalized('A  \ufb01\r\nB \ufee3\ufeae')
        self.assertEqual(folded, 'a fi b \u0645\u0631')
        self.assertEqual(origin, [0, 1, 3, 3, 4, 6, 7, 8, 9])


class OneWordSearchTests(unittest.TestCase):
    def _search(self, query, lines, vectors):
        import json, os
        from unittest.mock import patch
        from engine import semantic_client as client
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory); component = root / 'component'; component.mkdir()
            (component / 'manifest.json').write_text(json.dumps({'modelFiles': {'model.safetensors': 'd' * 64}}))
            document = root / 'notes.txt'; document.write_text('x')
            blocks = [(f'Page {i + 1}', text) for i, text in enumerate(lines)]
            def fake_request(payload, cancel, *_, **__):
                if payload['op'] == 'query':
                    return {'vectors': [[1., 0., 0.]], 'reference': [0., 1., 0.]}
                return {'texts': [b['text'] for b in payload['blocks']], 'locations': [b['location'] for b in payload['blocks']],
                        'vectors': [vectors.get(b['text'], [0., 0., 1.]) for b in payload['blocks']]}
            with patch.dict(os.environ, {'LOCALAPPDATA': directory, 'FILEFLOW_SEMANTIC_PATH': str(component)}), \
                    patch.object(client, 'request', side_effect=fake_request), \
                    patch('engine.search.extractors.extract_text_from_file', return_value=iter(blocks)):
                result = client.search([str(document)], [query], None, {}, lambda *a, **k: None, lambda: False, 'one-word')
        return [m['context'] for f in result['files'] for m in f.get('matches', [])]

    def test_steal_keeps_theft_and_drops_stealth_only_passages(self):
        stealth = 'The stealth mechanics in this game are superb.'
        theft = 'The thief took the jewellery at night.'
        weak = 'Weakly related passage about games here.'
        # similarity = first value, margin = first - second.
        vectors = {stealth: [0.84, 0.78, 0.], theft: [0.84, 0.78, 0.], weak: [0.80, 0.76, 0.]}
        found = self._search('steal', [stealth, theft, weak], vectors)
        self.assertEqual(found, [theft])          # weak: margin 0.04 < one-word 0.045
        found = self._search('steal money', [stealth, theft, weak], vectors)
        self.assertCountEqual(found, [stealth, theft])   # weak: more than the window below the best


class RerankTests(unittest.TestCase):
    def test_word_overlap_breaks_near_ties_and_weak_tails_are_dropped(self):
        candidates = [
            {'margin': 0.050, 'text': 'Payment is due within thirty days of the invoice date.'},
            {'margin': 0.052, 'text': 'Passwords must be fourteen characters long.'},
            {'margin': 0.020, 'text': 'Invoice number 118 lists printer paper.'},       # below the cut-off even with the bonus
            {'margin': 0.036, 'text': 'Office chairs were delivered on Monday.'},        # far below the best
        ]
        kept = rerank('when is the invoice due', candidates, 20, 0.035)
        # The password passage scores like the invoice one but shares no words with the
        # description, so it falls more than the window below the best answer.
        self.assertEqual([k['text'][:8] for k in kept], ['Payment '])
        self.assertAlmostEqual(kept[0]['score'], 0.050 + 0.03 * word_overlap(query_stems('when is the invoice due'), candidates[0]['text']))

    def test_strong_results_survive_the_relative_cut(self):
        candidates = [{'margin': m, 'text': f'Passage {i} text here.'} for i, m in enumerate([0.15, 0.09, 0.085, 0.05])]
        kept = rerank('broad topic search', candidates, 20, 0.035)
        self.assertEqual(len(kept), 3)
        self.assertEqual(len(rerank('broad topic search', candidates, 2, 0.035)), 2)

    def test_one_word_descriptions_need_more_and_skip_lookalikes(self):
        candidates = [{'margin': 0.038, 'text': 'A thief took the rings.'},
                      {'margin': 0.060, 'text': 'Stealth mechanics are great.'},
                      {'margin': 0.055, 'text': 'They steal the plans at night.'}]
        kept = rerank('steal', candidates, 20, 0.035)
        self.assertEqual([k['text'][:4] for k in kept], ['They'])

    def test_results_must_stand_out_from_a_one_topic_folder(self):
        from engine.semantic_relevance import STANDOUT_MIN_PASSAGES, LibrarySpread
        spread = LibrarySpread()
        # A folder where every passage is about the same topic: similarities cluster
        # tightly around 0.80, so 0.81 is just "typical" and 0.86 stands out.
        spread.add([0.79, 0.80, 0.81] * STANDOUT_MIN_PASSAGES)
        candidates = [{'margin': 0.06, 'similarity': 0.81, 'text': 'Game sales table row.'},
                      {'margin': 0.05, 'similarity': 0.86, 'text': 'Sales in Europe passed ten million.'}]
        kept = rerank('best selling game in europe', candidates, 20, 0.035, spread)
        self.assertEqual([k['text'][:5] for k in kept], ['Sales'])
        # One-word descriptions keep their own stricter rules and skip this check.
        single = rerank('sales', [{'margin': 0.06, 'similarity': 0.81, 'text': 'Sales table.'}], 20, 0.035, spread)
        self.assertEqual(len(single), 1)

    def test_small_folders_are_not_measured(self):
        from engine.semantic_relevance import LibrarySpread
        spread = LibrarySpread()
        spread.add([0.79, 0.80, 0.81] * 10)
        self.assertFalse(spread.measured())
        self.assertTrue(spread.stands_out(0.80))
        kept = rerank('a longer description', [{'margin': 0.06, 'similarity': 0.80, 'text': 'Some passage.'}], 20, 0.035, spread)
        self.assertEqual(len(kept), 1)

    def test_spread_ignores_bad_values_and_flat_folders(self):
        from engine.semantic_relevance import STANDOUT_MIN_PASSAGES, LibrarySpread
        spread = LibrarySpread()
        spread.add([0.8] * STANDOUT_MIN_PASSAGES + [float('nan'), float('inf')])
        self.assertEqual(spread.count, STANDOUT_MIN_PASSAGES)
        self.assertIsNone(spread.standout(0.9))     # nothing to measure against
        self.assertTrue(spread.stands_out(0.8))


class SlicingTests(unittest.TestCase):
    def test_long_lines_split_evenly_at_sentence_ends(self):
        from engine.semantic_passages import MAX_CHARS, group_blocks
        sentence = 'The studio shipped a new patch for the game today. '
        line = (sentence * 30).strip()
        blocks = group_blocks([('Line 1', line), ('Line 2', 'Short closing note about the patch.')])
        sizes = [len(b['text']) for b in blocks]
        self.assertTrue(all(size <= MAX_CHARS for size in sizes))
        self.assertTrue(all(b['text'].endswith('.') for b in blocks))
        self.assertGreater(min(sizes[:-1]), MAX_CHARS // 2)

    def test_a_page_never_starts_with_a_lone_fragment(self):
        # PDF pages often start with the end of the last page's sentence.
        from engine.semantic_passages import MAX_CHARS, group_blocks
        paragraph = ' '.join(['Mojang really outdid themselves with Terraria and its sandbox mechanics.'] * 8)
        blocks = group_blocks([(3, 'offers endless replayability.'), (3, paragraph), (4, 'Short page.')])
        self.assertTrue(all(len(b['text']) >= 120 or b['location'] == 4 for b in blocks), blocks)
        self.assertTrue(blocks[0]['text'].startswith('offers endless replayability.'))
        self.assertTrue(all(len(b['text']) <= MAX_CHARS for b in blocks))
        self.assertEqual({b['location'] for b in blocks}, {3, 4})

    def test_lines_never_leave_a_lone_fragment(self):
        from engine.semantic_passages import MAX_CHARS, group_blocks
        long_line = ' '.join(['The studio shipped a patch that fixed the crash on load.'] * 9)
        blocks = group_blocks([('Line 1', 'offers endless replayability.'), ('Line 2', long_line)])
        self.assertTrue(all(len(b['text']) >= 120 for b in blocks), blocks)
        self.assertEqual(blocks[0]['location'], 'Lines 1–2')
        self.assertTrue(all(len(b['text']) <= MAX_CHARS for b in blocks))
        joined = ' '.join(b['text'] for b in blocks).split()
        self.assertEqual(joined, ('offers endless replayability. ' + long_line).split())

    def test_separate_paragraphs_stay_separate_passages(self):
        # docx paragraphs share one location; two topics must not blur into one passage.
        from engine.semantic_passages import group_blocks
        where = 'Page ~1 • Document Start'
        blocks = group_blocks([(where, 'Living with animals'),
                               (where, 'Our cat sleeps on the sofa all afternoon and purrs softly.'),
                               (where, 'The dog barks at the mailman and loves long walks in the park.')])
        self.assertEqual([b['text'] for b in blocks],
                         ['Living with animals\nOur cat sleeps on the sofa all afternoon and purrs softly.',
                          'The dog barks at the mailman and loves long walks in the park.'])

    def test_table_rows_of_sentences_are_their_own_passages(self):
        from engine.semantic_passages import group_blocks
        rows = [('Row 1', 'Order | Rating | Customer comment'),
                ('Row 2', 'A1 | 1 | The package arrived smashed and the vase was broken.'),
                ('Row 3', 'A2 | 5 | Friendly support agent solved my issue quickly.')]
        blocks = group_blocks(rows, table=True)
        self.assertEqual(blocks[0], {'location': 'Row 2', 'text': 'Order: A1\nRating: 1\nCustomer comment: The package arrived smashed and the vase was broken.'})
        self.assertEqual(len(blocks), 2)
        numbers = [('Row 1', 'Month | Region | Units')] + [(f'Row {n}', f'Jan | Cairo | {n}') for n in range(2, 6)]
        self.assertEqual(len(group_blocks(numbers, table=True)), 1)    # plain values still share a passage

    def test_table_focus_skips_the_column_names(self):
        text = 'Columns: Player | Game | Time\nP1 | Celeste | 36 minutes flat\nP2 | Doom Eternal | 44 minutes total'
        match = {'context': text, 'score': 1.0}
        vectors = {'Columns: Player | Game | Time': [1., 0.], 'P1 | Celeste | 36 minutes flat': [0.5, 0.5],
                    'P2 | Doom Eternal | 44 minutes total': [0.9, 0.1]}
        add_focus([match], 'doom time', [1., 0.], lambda texts: [vectors.get(t) for t in texts])
        self.assertEqual(match['focus']['text'], 'P2 | Doom Eternal | 44 minutes total')


if __name__ == '__main__':
    unittest.main()
