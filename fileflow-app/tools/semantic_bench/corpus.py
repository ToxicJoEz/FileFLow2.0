"""A labelled test library for semantic search, in English and Arabic.

Each document mixes a few unrelated sections, like real files do, so a search has
to find the right part of a file and not just the right file. Look-alike words
(steal/stealth, car/career, plan/planet, art/artist) and near-topics are planted
on purpose. QUERIES lists what a good search must find (anchors: a phrase from
each passage that should come back) and, for nonsense queries, nothing at all.

    python tools/semantic_bench/run.py      # builds the files and scores the search
"""

DOCS = {
    'game_design_document.txt': [
        "Combat overview. The player fights with a sword and a shield. Light attacks are fast but weak, heavy attacks break guards. Parrying at the right moment staggers the enemy and opens a counterattack window.",
        "Infiltration chapter. In the castle level the player can creep past the patrols by staying in the shadows. Guards have a cone of vision; crouching in tall grass hides you, and knocking out a sentry from behind keeps the alarm silent. Players who are never seen earn the Ghost badge.",
        "Crafting. Wood, iron ore and leather are gathered in the open world and combined at a workbench into arrows, potions and armour upgrades. Rare recipes are found in hidden chests.",
        "Competitive mode. Twice a year we host an online championship: sixty-four teams play elimination brackets over two weekends, and the winning squad takes home the prize pool of 50,000 dollars plus a trophy.",
        "Economy. Gold is earned from quests and from selling loot to merchants. Prices rise in cities that the player has helped, which rewards exploration.",
    ],
    'city_news_burglary.docx': [
        "Local council approves new bicycle lanes along the river road. Construction starts in March and is expected to last four months.",
        "Jewellery shop robbed overnight. A thief broke the back window of a jewellery store on Market Street at around 2 a.m. and took rings, necklaces and cash worth about 40,000 pounds. Police are reviewing camera footage and ask witnesses to come forward.",
        "Weather: a cold front will bring rain on Thursday, with temperatures dropping to eight degrees at night.",
        "Sports: the city's basketball club won its third match in a row after a close finish against the visitors.",
    ],
    'supplier_invoice_terms.pdf': [
        "Invoice number 2024-118. Supplier: Nile Office Supplies. Items: 40 boxes of printer paper, 12 toner cartridges, 6 office chairs.",
        "Payment terms. The full amount must be paid within thirty days of the invoice date. Payments received after the due date are charged a late fee of two percent per month on the outstanding balance.",
        "Returns. Unused items in their original packaging may be returned within fourteen days for a full refund. Furniture that has been assembled cannot be returned.",
        "Delivery. Orders above 5,000 pounds are delivered free of charge within Greater Cairo; other areas pay a flat shipping fee.",
    ],
    'employment_contract.docx': [
        "This agreement is made between Delta Software LLC (the Employer) and the Employee named below, who will work as a backend developer at the Cairo office.",
        "Salary and benefits. The Employee receives a monthly gross salary of 45,000 pounds, paid on the last working day of each month, plus private medical insurance for the employee and their family.",
        "Annual leave. The Employee is entitled to twenty-one working days of paid vacation per year, rising to thirty days after ten years of service. Unused days may be carried over for up to three months.",
        "Termination. Either party may end this contract by giving two months' written notice. During the notice period the Employee must hand over all company equipment and documents.",
        "Confidentiality. The Employee shall not disclose source code, customer lists or business plans to any third party, during or after employment.",
    ],
    'family_recipes.txt': [
        "Chocolate cake. Mix two cups of flour, one and a half cups of sugar, three quarters of a cup of cocoa powder and two teaspoons of baking powder. Add eggs, milk and melted butter, pour into a tin and bake at 180 degrees for thirty-five minutes.",
        "Red lentil soup. Fry chopped onion and carrot in olive oil, add one cup of red lentils, cumin and four cups of water, simmer for twenty-five minutes and blend until smooth. Serve with lemon wedges and toasted bread.",
        "Grilled chicken. Marinate chicken thighs in yogurt, garlic, paprika and lemon juice for at least two hours, then grill over medium heat for about twelve minutes per side.",
    ],
    'egypt_travel_guide.pdf': [
        "Getting there. Most visitors arrive at Cairo International Airport. Citizens of many countries can buy a visa on arrival for 25 US dollars or apply online for an e-visa before the trip.",
        "Best time to visit. October to April is the most comfortable season, with warm days and cool nights. Summer in Luxor and Aswan regularly passes forty degrees, so plan outdoor sightseeing for early morning.",
        "Three days in Cairo. Day one: the Giza pyramids and the Sphinx. Day two: the Egyptian Museum and a felucca ride on the Nile at sunset. Day three: Islamic Cairo, Khan el-Khalili bazaar and the Citadel.",
        "Money. The Egyptian pound is the local currency. Cards are accepted in hotels and malls, but carry cash for taxis, markets and tips.",
    ],
    'medicine_leaflet.txt': [
        "What this medicine is for. Ibuprofen 400 mg tablets relieve mild to moderate pain such as headache, toothache and period pain, and reduce fever.",
        "How to take it. Adults take one tablet up to three times a day with food or milk. Leave at least six hours between doses and do not take more than three tablets in 24 hours.",
        "Possible side effects. Some people get an upset stomach, heartburn, nausea or dizziness. Stop taking the tablets and see a doctor at once if you notice black stools, vomiting blood or swelling of the face.",
        "Storage. Keep below 25 degrees, out of the sight and reach of children.",
    ],
    'it_security_policy.docx': [
        "Passwords must be at least fourteen characters long and must not be reused across systems. Two-factor authentication is mandatory for email and VPN access.",
        "Suspicious emails. Do not click links or open attachments in unexpected messages that ask for your login details or urgent payments. Forward them to security@company.example and delete them.",
        "Lost or stolen devices. If your laptop or phone is lost or taken, report it to the IT helpdesk within one hour so the device can be locked and wiped remotely.",
        "Software installation. Only applications from the approved catalogue may be installed on company computers.",
    ],
    'art_history_notes.txt': [
        "Impressionism began in France in the 1870s. Painters such as Monet and Renoir worked outdoors and used quick brushstrokes to capture changing light.",
        "The artist's studio. Many artists of the period rented studios in Montmartre, where rents were low and models, dealers and critics gathered in the cafes.",
        "Restoring old paintings. Conservators remove yellowed varnish with solvents, fill paint losses and retouch only the damaged areas so the original work stays visible.",
    ],
    'car_maintenance.txt': [
        "Engine oil. Change the oil and the oil filter every 10,000 kilometres or once a year, whichever comes first. Check the level monthly with the dipstick while the engine is cold.",
        "Tyres. Keep the tyres inflated to the pressure printed inside the driver's door. Rotate them every 8,000 kilometres and replace them when the tread is below 1.6 millimetres.",
        "Brakes. A squealing noise or a soft pedal means the pads or the brake fluid need attention. Have the brakes inspected at every service.",
    ],
    'career_advice.docx': [
        "Writing a CV. Keep it to two pages, start with your most recent job and describe results with numbers, for example 'cut report preparation time by 40 percent'.",
        "Job interviews. Research the company, prepare short stories that show how you solved problems, and have two or three questions ready for the interviewer.",
        "Changing careers. Before moving to a new field, take a short course, talk to people who already work in it and try a small freelance project to test whether you enjoy the work.",
    ],
    'astronomy_planets.txt': [
        "Mars is the fourth planet from the Sun. Its red colour comes from iron oxide dust, and it has the tallest volcano in the solar system, Olympus Mons.",
        "Jupiter is a gas giant more than eleven times wider than Earth. Its Great Red Spot is a storm that has been raging for at least 350 years.",
        "Exoplanets. Astronomers have confirmed more than five thousand planets orbiting other stars, mostly by watching a star dim slightly when a planet passes in front of it.",
    ],
    'website_project_plan.docx': [
        "Project goals. Launch the new online store by 1 June with product search, a shopping cart and card payments.",
        "Milestones and deadlines. Design approved by 15 February; backend and payment integration finished by 30 March; testing in April; launch on 1 June.",
        "Budget. Total budget 600,000 pounds: 45 percent development, 20 percent design, 15 percent hosting and tools, 20 percent marketing and contingency.",
        "Risks. Payment provider approval may take longer than expected; if it is not approved by April, launch with cash on delivery first.",
    ],
    'football_world_cup.txt': [
        "The knockout stage begins after the groups. Sixteen national teams play single-elimination matches, and drawn games go to extra time and then penalties.",
        "The final was decided in a penalty shoot-out after a 3-3 draw, and the captain lifted the golden trophy in front of eighty thousand fans.",
        "Training. Between matches, players focus on recovery: ice baths, light jogging and video analysis of the next opponent.",
    ],
    'esports_season_report.pdf': [
        "Season summary. The professional league grew to twelve teams this year, and average online viewership reached 1.2 million per match day.",
        "The spring championship in Riyadh had a record prize pool of 3 million dollars; the Korean team won the grand final 3-1 after losing the first map.",
        "Player health. Teams now employ physiotherapists and limit practice to eight hours a day to prevent wrist injuries and burnout.",
    ],
    'regional_sales.csv': {
        'header': 'Month,Region,Product,Units Sold,Revenue (EGP)',
        'rows': [
            'January,Cairo,Laptop,120,2400000', 'January,Alexandria,Laptop,45,900000', 'January,Cairo,Printer,60,300000',
            'February,Cairo,Laptop,135,2700000', 'February,Giza,Phone,300,1500000', 'March,Alexandria,Printer,80,400000',
            'March,Cairo,Phone,410,2050000', 'April,Giza,Laptop,70,1400000',
        ],
    },
    'staff_leave_balances.csv': {
        'header': 'Employee,Department,Annual Leave Days Left,Sick Days Taken',
        'rows': ['Mona Adel,Finance,12,2', 'Karim Fathy,Engineering,4,0', 'Sara Nabil,Marketing,18,5', 'Omar Hany,Engineering,9,1'],
    },
    'تقرير_الشركة_السنوي.docx': [
        "نبذة عن الشركة. تأسست شركة النيل للصناعات الغذائية في القاهرة عام 1998، ويعمل بها اليوم أكثر من ثلاثمائة موظف في ثلاثة مصانع.",
        "النتائج المالية. ارتفع صافي الربح في السنة المالية الحالية بنسبة 24 بالمئة مقارنة بالعام الماضي، ووصلت المبيعات إلى 850 مليون جنيه بفضل التوسع في التصدير.",
        "خطط التوسع. تخطط الإدارة لافتتاح فرع جديد في الإسكندرية خلال العام القادم، وإطلاق خط إنتاج للعصائر الطبيعية.",
        "المسؤولية الاجتماعية. تبرعت الشركة بوجبات مدرسية لعشرين مدرسة في صعيد مصر.",
    ],
    'وصفات_مصرية.txt': [
        "الكشري. يُسلق الأرز والعدس البني معًا، وتُسلق المكرونة على حدة، ثم تُرص الطبقات وتُغطى بصلصة الطماطم بالخل والثوم، ويُزين الطبق بالبصل المقرمش والحمص.",
        "الملوخية. تُفرم أوراق الملوخية وتُضاف إلى مرق الدجاج المغلي، ثم تُقلى الثوم مع الكزبرة الجافة وتُضاف في النهاية مع شهقة.",
        "أم علي. تُقطع رقائق العجين المخبوزة وتُوضع في صينية مع المكسرات والزبيب، ثم يُصب عليها الحليب الساخن المحلى بالسكر وتُخبز حتى يتحمر الوجه.",
    ],
    'عقد_ايجار_شقة.txt': [
        "الطرف الأول هو المالك، والطرف الثاني هو المستأجر، وموضوع العقد شقة سكنية في الدور الثالث بمدينة نصر.",
        "القيمة الإيجارية. يلتزم المستأجر بدفع إيجار شهري قدره ثمانية آلاف جنيه في الخامس من كل شهر، ويدفع تأمينًا يعادل إيجار شهرين يُرد عند انتهاء العقد.",
        "مدة العقد. مدة هذا العقد سنة واحدة تبدأ من أول يناير، وتتجدد تلقائيًا ما لم يخطر أحد الطرفين الآخر كتابة قبل شهر من انتهائها.",
        "الصيانة. يتحمل المستأجر إصلاح الأعطال البسيطة، بينما يتحمل المالك إصلاح المواسير والكهرباء الرئيسية.",
    ],
    'نصائح_مرض_السكري.txt': [
        "ما هو السكري؟ هو ارتفاع مستمر في نسبة السكر في الدم بسبب نقص هرمون الإنسولين أو ضعف استجابة الجسم له.",
        "النظام الغذائي. يُنصح بتقليل السكريات والنشويات البيضاء، والإكثار من الخضروات والبقوليات، وتوزيع الوجبات على مدار اليوم.",
        "الرياضة. المشي نصف ساعة يوميًا يساعد على خفض سكر الدم وتحسين حساسية الجسم للإنسولين.",
    ],
    'أخبار_الحوادث.txt': [
        "سرقة محل ذهب. اقتحم لصان محلًا للمشغولات الذهبية في حي شبرا فجر أمس واستوليا على مجوهرات تقدر قيمتها بنصف مليون جنيه، وتمكنت الشرطة من القبض عليهما بعد يومين.",
        "حادث مروري. انقلبت سيارة نقل على الطريق الصحراوي دون إصابات، وتسبب الحادث في تكدس مروري لعدة ساعات.",
    ],
    'mixed_meeting_notes.txt': [
        "Meeting notes, 3 March. Attendees: Hana, Youssef, Ahmed. The team reviewed the mobile app release; crash reports dropped by half after the last update.",
        "تقرر تأجيل إطلاق النسخة الجديدة من التطبيق أسبوعين حتى يتم إصلاح مشكلة الدفع الإلكتروني وإعادة اختبارها.",
        "Action items: Youssef updates the privacy policy, Hana prepares the App Store screenshots, Ahmed talks to the payment provider.",
    ],
}

# What each search should return. `anchors` are phrases from the passages that are
# right answers; a result is correct when its text contains one of them.
# `min_found`: how many of the anchors a good search must return (default: all).
QUERIES = [
    # Synonyms and paraphrase (no shared words with the answer)
    {'q': 'sneaking past guards without being seen', 'anchors': ['creep past the patrols']},
    {'q': 'sneak', 'anchors': ['creep past the patrols'], 'min_found': 0},
    {'q': 'stealth gameplay', 'anchors': ['creep past the patrols']},
    {'q': 'a robbery at a shop', 'anchors': ['Jewellery shop robbed', 'سرقة محل ذهب']},
    {'q': 'steal', 'anchors': ['Jewellery shop robbed', 'سرقة محل ذهب', 'Lost or stolen devices'], 'min_found': 1},
    {'q': 'theft', 'anchors': ['Jewellery shop robbed', 'سرقة محل ذهب', 'Lost or stolen devices'], 'min_found': 1},
    {'q': 'how long do I have to pay the invoice', 'anchors': ['within thirty days of the invoice date']},
    {'q': 'penalty for paying late', 'anchors': ['late fee of two percent']},
    {'q': 'can I get my money back for a product', 'anchors': ['full refund']},
    {'q': 'how many vacation days do employees get', 'anchors': ['twenty-one working days']},
    {'q': 'notice period before quitting', 'anchors': ["two months' written notice"]},
    {'q': 'monthly pay', 'anchors': ['monthly gross salary']},
    {'q': 'dessert baking instructions', 'anchors': ['Chocolate cake', 'أم علي'], 'min_found': 1},
    {'q': 'soup recipe', 'anchors': ['Red lentil soup']},
    {'q': 'when is the weather nice for visiting Egypt', 'anchors': ['October to April']},
    {'q': 'do I need a visa', 'anchors': ['visa on arrival']},
    {'q': 'what can make you feel sick after taking the pills', 'anchors': ['upset stomach']},
    {'q': 'maximum daily dose', 'anchors': ['three tablets in 24 hours']},
    {'q': 'phishing', 'anchors': ['Suspicious emails']},
    {'q': 'my company laptop was stolen', 'anchors': ['Lost or stolen devices']},
    {'q': 'painters working outdoors to capture light', 'anchors': ['Impressionism']},
    {'q': 'art', 'anchors': ['Impressionism', "The artist's studio", 'Restoring old paintings'], 'min_found': 1},
    {'q': 'car', 'anchors': ['Engine oil', 'Tyres', 'Brakes', 'سيارة نقل'], 'min_found': 1},
    {'q': 'switching to a different profession', 'anchors': ['Changing careers']},
    {'q': 'preparing for a job interview', 'anchors': ['Job interviews']},
    {'q': 'red planet', 'anchors': ['Mars is the fourth planet']},
    {'q': 'project deadlines', 'anchors': ['Milestones and deadlines']},
    {'q': 'plan', 'anchors': ['Milestones and deadlines', 'Project goals', 'خطط التوسع', 'Risks.'], 'min_found': 0},
    {'q': 'tournament', 'anchors': ['online championship', 'spring championship', 'knockout stage', 'The final was decided'], 'min_found': 2},
    {'q': 'gaming competition with prize money', 'anchors': ['online championship', 'spring championship']},
    {'q': 'who won the final', 'anchors': ['The final was decided', 'won the grand final'], 'min_found': 1},
    {'q': 'laptop sales in Cairo', 'anchors': ['Cairo | Laptop'], 'min_found': 1},
    {'q': 'how much annual leave does Karim have left', 'anchors': ['Karim Fathy']},
    # Arabic, and across languages
    {'q': 'أرباح الشركة هذا العام', 'anchors': ['ارتفع صافي الربح']},
    {'q': 'company profit growth', 'anchors': ['ارتفع صافي الربح']},
    {'q': 'فتح فرع جديد', 'anchors': ['خطط التوسع']},
    {'q': 'طريقة عمل الكشري', 'anchors': ['الكشري']},
    {'q': 'كم الإيجار الشهري', 'anchors': ['القيمة الإيجارية']},
    {'q': 'security deposit for the apartment', 'anchors': ['القيمة الإيجارية']},
    {'q': 'نصائح غذائية لمرضى السكر', 'anchors': ['النظام الغذائي']},
    {'q': 'سرقة', 'anchors': ['سرقة محل ذهب', 'Jewellery shop robbed'], 'min_found': 1},
    {'q': 'why was the app release delayed', 'anchors': ['تقرر تأجيل']},
    # Nothing in the library is about these: a good search returns nothing.
    {'q': 'quantum physics lecture notes', 'anchors': []},
    {'q': 'knitting a wool scarf', 'anchors': []},
    {'q': 'volcanic eruption evacuation', 'anchors': [], 'allow': ['Mars is the fourth planet']},
    {'q': 'الفيزياء النووية', 'anchors': []},
    {'q': 'stealth', 'anchors': ['creep past the patrols'], 'min_found': 0},
]

# Written after tuning, to check the settings were not fitted to QUERIES alone.
HOLDOUT = [
    {'q': 'hiding from enemies in a video game', 'anchors': ['creep past the patrols']},
    {'q': 'burglar broke a window', 'anchors': ['Jewellery shop robbed']},
    {'q': 'interest charged on overdue bills', 'anchors': ['late fee of two percent']},
    {'q': 'returning items I bought', 'anchors': ['full refund']},
    {'q': 'free shipping', 'anchors': ['Delivery. Orders above']},
    {'q': 'health insurance for my family', 'anchors': ['private medical insurance']},
    {'q': 'keeping company secrets', 'anchors': ['Confidentiality']},
    {'q': 'how to cook lentils', 'anchors': ['Red lentil soup']},
    {'q': 'marinade for meat', 'anchors': ['Grilled chicken']},
    {'q': 'what currency is used in Egypt', 'anchors': ['Money. The Egyptian pound']},
    {'q': 'itinerary for a short trip to Cairo', 'anchors': ['Three days in Cairo']},
    {'q': 'painkiller for a headache', 'anchors': ['What this medicine is for']},
    {'q': 'two factor authentication rules', 'anchors': ['Passwords must be']},
    {'q': 'fixing damaged paintings', 'anchors': ['Restoring old paintings']},
    {'q': 'when should I replace my tires', 'anchors': ['Tyres']},
    {'q': 'giant storm on a planet', 'anchors': ['Jupiter']},
    {'q': 'planets around other stars', 'anchors': ['Exoplanets']},
    {'q': 'how the money for the website is split', 'anchors': ['Budget. Total budget']},
    {'q': 'penalty shootout', 'anchors': ['The final was decided']},
    {'q': 'preventing injuries in professional gamers', 'anchors': ['Player health']},
    {'q': 'phone sales in Giza', 'anchors': ['Giza | Phone']},
    {'q': 'مدة عقد الإيجار', 'anchors': ['مدة العقد']},
    {'q': 'من يدفع تكاليف إصلاح الكهرباء', 'anchors': ['الصيانة']},
    {'q': 'فوائد المشي لمرضى السكري', 'anchors': ['الرياضة. المشي']},
    {'q': 'how to make koshari', 'anchors': ['الكشري']},
    {'q': 'traffic accident on the desert road', 'anchors': ['حادث مروري']},
    {'q': 'تبرعات الشركة للمدارس', 'anchors': ['المسؤولية الاجتماعية']},
    {'q': 'who has to update the privacy policy', 'anchors': ['Action items']},
    {'q': 'medieval castle architecture', 'anchors': []},
    {'q': 'stock market crash', 'anchors': []},
    {'q': 'تربية القطط', 'anchors': []},
]
