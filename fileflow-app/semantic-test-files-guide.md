# Semantic test files: searches to try

Folder: `fileflow-app\semantic-test-files` (11 files: pdf, docx, xlsx, csv, txt, pptx, one Arabic docx).
Every file says things in different words than the searches below, so a hit means the search understood the meaning.
Checked with the real model on 2026-12-04: 51 of 55 searches put the right passage first.

Keep this guide outside the folder, or it would be searched too.

## Works (right passage first)

| Search | Finds | File |
| --- | --- | --- |
| cat / kitty | "Our feline companion ... kitten" | Pets_and_Animals.docx |
| dog / puppy | the Arabic dog tip (الكلب) and "Canines need daily exercise" | نصائح_منزلية.docx, Pets_and_Animals.docx |
| horse | "Equestrian care ... mare or stallion" | Pets_and_Animals.docx |
| pet birds | "Parakeets and canaries" | Pets_and_Animals.docx |
| fish tank | "Goldfish and other aquarium dwellers" | Pets_and_Animals.docx |
| car engine oil | "Changing the motor oil" | Vehicle_Maintenance_Guide.pdf |
| wheels losing air | "Tyre pressure ... under-inflated" | Vehicle_Maintenance_Guide.pdf |
| car won't start in the cold | "A flat battery" | Vehicle_Maintenance_Guide.pdf |
| noisy brakes | "squealing noise when stopping" | Vehicle_Maintenance_Guide.pdf |
| vacation days | "Annual leave ... paid holiday" | Employee_Handbook.docx |
| monthly pay | "Remuneration is transferred" | Employee_Handbook.docx |
| remote work | "Working from home" | Employee_Handbook.docx |
| getting fired | "dismissal" | Employee_Handbook.docx |
| which laptop sold best | Notebook computer rows | Sales_Report_Q3.xlsx |
| mobile phone returns | Mobile phone rows | Sales_Report_Q3.xlsx |
| soup recipe / chocolate cake / cold drink for summer / barbecue meat | the matching recipe | Kitchen_Recipes.txt |
| fever | "high temperature" (and the Arabic fever tip) | Clinic_Visit_Notes.pdf |
| headache | "migraine" | Clinic_Visit_Notes.pdf |
| feeling tired all the time | "low iron ... tiredness" | Clinic_Visit_Notes.pdf |
| sprained foot | "twisting the ankle" | Clinic_Visit_Notes.pdf |
| kid coughing | "persistent cough" | Clinic_Visit_Notes.pdf |
| lost luggage / hotel room / going to the beach / getting lost | the matching day | Travel_Journal.txt |
| package arrived broken / waited weeks for my order / charged twice / unhappy customers | the matching comments | Customer_Feedback.csv |
| rain / hurricane / very hot weather / snow on the roads | the matching slide | Weather_Briefing.pptx |
| saving money / debt / investing / budgeting | the matching paragraph | Personal_Finance_Basics.pdf |
| كلب / السيارة / توفير المال | the Arabic tips | نصائح_منزلية.docx |
| طعام القطط / نزهة الكلب / ارتفاع حرارة الطفل | the Arabic tips | نصائح_منزلية.docx |
| cat food | the Arabic cat tip, then the English cat paragraph | both docx files |
| quantum physics / football match results / wedding dress | nothing (correct) | |

## Still weak (small-model limits)

- **قطة** and **صداع** alone find nothing: single Arabic words are the weakest case. "طعام القطط" or "صداع شديد عند الطفل" work.
- **calling in sick** doesn't link to "If you are unwell and cannot come to the office".
- **earbuds** / **headphones** don't find the "Wireless earbuds" table rows (a product name in a numbers table).
