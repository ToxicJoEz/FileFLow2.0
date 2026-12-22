"""A bilingual A3 sheet with a real-style Arabic title block, in four fonts. Writes sheet_<font>.html and truth.json."""
import json
from pathlib import Path
HERE = Path(__file__).parent
# (x, y, size, text, rtl) in mm; rtl texts are right-aligned at x
CELLS = [
    (408, 214, 4.5, "وزارة البيئة والمياه والزراعة", True),
    (408, 221, 3.5, "المديرية العامة للمشاريع", True),
    (228, 214, 3.2, "MINISTRY OF ENVIRONMENT, WATER AND AGRICULTURE", False),
    (408, 232, 4.0, "اسم المشروع: محطة معالجة مياه الصرف الصحي", True),
    (228, 232, 3.0, "PROJECT: SEWAGE TREATMENT PLANT", False),
    (408, 243, 4.0, "عنوان المخطط: مخطط الأنابيب والأجهزة", True),
    (228, 243, 3.0, "TITLE: PIPING AND INSTRUMENT DIAGRAM", False),
    (408, 254, 3.5, "رقم المخطط", True),
    (303, 254, 3.5, "WT-4512-PID-001", False),
    (408, 263, 3.5, "المقياس", True),
    (340, 263, 3.5, "1:100", False),
    (297, 263, 3.5, "التاريخ ٢٠٢٦/٠٣/١٥", True),
    (408, 272, 3.5, "رقم المراجعة", True),
    (340, 272, 3.5, "B", False),
    (297, 272, 3.5, "صادر للاعتماد", True),
    (408, 283, 3.0, "المصمم: م. أحمد علي", True),
    (297, 283, 3.0, "المراجع: م. سارة محمد", True),
]
BODY = [
    (120, 60, 4.0, "مضخة التغذية الرئيسية", True),
    (98, 72, 3.5, "P-101 A/B", False),
    (290, 60, 4.0, "خزان المياه المعالجة", True),
    (243, 72, 3.5, "T-201", False),
    (200, 120, 3.0, "صمام التحكم بالتدفق", True),
    (170, 128, 3.0, "FCV-1203", False),
    (400, 40, 3.5, "ملاحظات عامة:", True),
    (400, 48, 3.0, "١. جميع الأبعاد بالمليمتر ما لم يذكر خلاف ذلك", True),
    (400, 55, 3.0, "٢. جميع المناسيب بالمتر فوق سطح البحر", True),
    (400, 62, 3.0, "٣. يجب التحقق من الأبعاد في الموقع قبل التنفيذ", True),
]
FONTS = {"arial": "Arial", "tahoma": "Tahoma", "simplified": "Simplified Arabic", "traditional": "Traditional Arabic"}
lines = ['<rect x="10" y="10" width="400" height="277" fill="none" stroke="#000" stroke-width="0.7"/>',
         '<rect x="225" y="205" width="185" height="82" fill="none" stroke="#000" stroke-width="0.5"/>']
for y in (225, 236, 247, 258, 267, 276):
    lines.append(f'<line x1="225" y1="{y}" x2="410" y2="{y}" stroke="#000" stroke-width="0.3"/>')
lines.append('<line x1="300" y1="247" x2="300" y2="287" stroke="#000" stroke-width="0.3"/>')
lines.append('<line x1="365" y1="247" x2="365" y2="276" stroke="#000" stroke-width="0.3"/>')
lines += ['<circle cx="110" cy="90" r="12" fill="none" stroke="#000" stroke-width="0.5"/>',
          '<rect x="230" y="78" width="40" height="30" fill="none" stroke="#000" stroke-width="0.5"/>',
          '<line x1="122" y1="90" x2="230" y2="90" stroke="#000" stroke-width="0.5"/>']
if __name__ == "__main__":
    for key, font in FONTS.items():
        texts = []
        for x, y, size, text, rtl in CELLS + BODY:
            attrs = 'direction="rtl" text-anchor="start"' if rtl else 'text-anchor="start"'
            texts.append(f'<text x="{x}" y="{y}" font-size="{size}" {attrs}>{text}</text>')
        html = f'''<!doctype html><html><head><meta charset="utf-8"><style>@page {{ size: 420mm 297mm; margin: 0 }}
body {{ margin: 0; font-family: "{font}", sans-serif }} svg {{ display: block }}</style></head><body>
<svg width="420mm" height="297mm" viewBox="0 0 420 297" xmlns="http://www.w3.org/2000/svg">
{chr(10).join(lines + texts)}
</svg></body></html>'''
        (HERE / f"sheet_{key}.html").write_text(html, encoding="utf-8")
    (HERE / "truth.json").write_text(json.dumps([t for *_r, t, _rtl in CELLS + BODY], ensure_ascii=False, indent=1), encoding="utf-8")
