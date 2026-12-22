import unittest
from engine.semantic_passages import MAX_CHARS, TABLE_ROWS, group_blocks

class PassageGroupingTests(unittest.TestCase):
    def test_lines_merge_up_to_limit_with_ranges(self):
        lines=[(f'Line {i}', 'x'*(MAX_CHARS//4-2)) for i in range(1, 11)]
        groups=group_blocks(iter(lines))
        self.assertEqual([g['location'] for g in groups],['Lines 1–4','Lines 5–8','Lines 9–10'])
        self.assertTrue(all(len(g['text'])<=MAX_CHARS for g in groups))

    def test_paragraph_gap_ends_a_group_once_it_has_content(self):
        # A blank line (gap in line numbers) ends a paragraph once it has some text.
        lines=[('Line 1','a'*150),('Line 3','b'*50),('Line 4','c'*50),('Line 8','d'*50),('Line 10','e'*20),('Line 12','f'*20)]
        groups=group_blocks(iter(lines))
        self.assertEqual([g['location'] for g in groups],['Line 1','Lines 3–4','Lines 8–12'])

    def test_long_line_is_split_on_whitespace(self):
        groups=group_blocks(iter([('Line 7',' '.join(['word']*1000))]))
        self.assertGreater(len(groups),1)
        self.assertTrue(all(g['location']=='Line 7' and len(g['text'])<=MAX_CHARS for g in groups))
        self.assertTrue(all(not g['text'].startswith('ord') for g in groups))

    def test_epub_sections_do_not_merge(self):
        items=[('Section: a.xhtml • Block 1','alpha'),('Section: a.xhtml • Block 2','beta'),('Section: b.xhtml • Block 1','gamma')]
        self.assertEqual([g['location'] for g in group_blocks(iter(items))],['Section: a.xhtml • Blocks 1–2','Section: b.xhtml • Block 1'])

    def test_csv_rows_carry_header(self):
        items=[('Row 1','Game | Genre')]+[(f'Row {i}',f'Game {i} | RPG') for i in range(2,46)]
        groups=group_blocks(iter(items),table=True)
        starts=list(range(2,46,TABLE_ROWS))
        self.assertEqual([g['location'] for g in groups],[f'Rows {a}–{min(a+TABLE_ROWS-1,45)}' for a in starts])
        self.assertTrue(all(g['text'].startswith('Columns: Game | Genre\n') for g in groups))
        self.assertIn(f'Game {TABLE_ROWS+1} | RPG',groups[0]['text'])

    def test_xlsx_cells_join_per_row_and_sheet(self):
        items=[('Sheet: S1 • Row 1','Title'),('Sheet: S1 • Row 1','Studio'),
               ('Sheet: S1 • Row 2','Elden Ring'),('Sheet: S1 • Row 2','FromSoftware'),
               ('Sheet: S2 • Row 1','Only row')]
        groups=group_blocks(iter(items),table=True)
        self.assertEqual(groups[0],{'location':'Sheet: S1 • Row 2','text':'Columns: Title | Studio\nElden Ring | FromSoftware'})
        self.assertEqual(groups[1],{'location':'Sheet: S2 • Row 1','text':'Only row'})

    def test_paged_formats_keep_their_location(self):
        items=[(1,'Intro'),(1,'More on page one'),(2,'Page two'),('Slide 3','Slide text')]
        groups=group_blocks(iter(items))
        self.assertEqual(groups,[{'location':1,'text':'Intro\nMore on page one'},{'location':2,'text':'Page two'},{'location':'Slide 3','text':'Slide text'}])

    def test_passage_cap_marks_truncation(self):
        from engine import semantic_passages
        items=[(page,'text') for page in range(semantic_passages.MAX_PASSAGES_PER_FILE+5)]
        groups=group_blocks(iter(items))
        self.assertEqual(len(groups),semantic_passages.MAX_PASSAGES_PER_FILE)
        self.assertTrue(groups.truncated)
