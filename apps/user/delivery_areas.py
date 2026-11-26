"""
Delivery regions and areas (English / Arabic), from the client's area directories
(Cairo_Governorate_Areas.pdf, Giza_Governorate_Areas.pdf, November 2026).

Delivery is limited to Cairo and Giza. An address stores the English names:
`region` is a key of REGIONS and `city` is one of that region's area values.
Areas whose plain name repeats across groups (the numbered districts of
6th of October and Sheikh Zayed) are stored with their group, e.g.
"Sheikh Zayed – First District".
"""

_DISTRICTS = [
    ("First District", "الحي الأول"), ("Second District", "الحي الثاني"), ("Third District", "الحي الثالث"),
    ("Fourth District", "الحي الرابع"), ("Fifth District", "الحي الخامس"), ("Sixth District", "الحي السادس"),
    ("Seventh District", "الحي السابع"), ("Eighth District", "الحي الثامن"), ("Ninth District", "الحي التاسع"),
    ("Tenth District", "الحي العاشر"), ("Eleventh District", "الحي الحادي عشر"), ("Twelfth District", "الحي الثاني عشر"),
]

_CAIRO = [
    ("East Cairo", "شرق القاهرة", [
        ("Heliopolis", "مصر الجديدة"), ("El Nozha", "النزهة"), ("East Nasr City", "شرق مدينة نصر"),
        ("West Nasr City", "غرب مدينة نصر"), ("Ain Shams", "عين شمس"), ("El Matareya", "المطرية"),
        ("El Marg", "المرج"), ("El Salam First", "السلام أول"), ("El Salam Second", "السلام ثان"),
    ]),
    ("West Cairo", "غرب القاهرة", [
        ("Zamalek / West Cairo", "الزمالك / غرب القاهرة"), ("Central Cairo", "وسط القاهرة"), ("Abdeen", "عابدين"),
        ("Azbakeya", "الأزبكية"), ("Bulaq", "بولاق أبو العلا"), ("El Mosky", "الموسكي"), ("El Waily", "الوايلي"),
        ("Bab El Shaaria", "باب الشعرية"), ("Manshiet Nasser", "منشأة ناصر"),
    ]),
    ("North Cairo", "شمال القاهرة", [
        ("Shubra", "شبرا"), ("El Sahel", "الساحل"), ("Rod El Farag", "روض الفرج"), ("El Sharabeya", "الشرابية"),
        ("El Zawya El Hamra", "الزاوية الحمراء"), ("Hadayek El Kobba", "حدائق القبة"), ("El Zeitoun", "الزيتون"),
        ("El Amireya", "الأميرية"),
    ]),
    ("South Cairo", "جنوب القاهرة", [
        ("Maadi", "المعادي"), ("Mokattam", "المقطم"), ("Old Cairo", "مصر القديمة"), ("El Basatin", "البساتين"),
        ("Dar El Salam", "دار السلام"), ("El Khalifa", "الخليفة"), ("El Sayeda Zeinab", "السيدة زينب"), ("Tora", "طرة"),
        ("Helwan", "حلوان"), ("El Maasara", "المعصرة"), ("El Tebbin", "التبين"), ("15th of May City", "مدينة ١٥ مايو"),
    ]),
    ("New cities and urban developments", "المدن الجديدة والتجمعات العمرانية", [
        ("New Cairo", "القاهرة الجديدة"), ("First Settlement", "التجمع الأول"), ("Third Settlement", "التجمع الثالث"),
        ("Fifth Settlement", "التجمع الخامس"), ("Sixth Settlement", "التجمع السادس"), ("El Rehab", "الرحاب"),
        ("Madinaty", "مدينتي"), ("El Shorouk City", "مدينة الشروق"), ("Badr City", "مدينة بدر"),
        ("New Heliopolis", "هليوبوليس الجديدة"), ("Capital Gardens", "حدائق العاصمة"),
        ("New Administrative Capital", "العاصمة الإدارية الجديدة"),
    ]),
    ("Other well-known neighbourhoods", "أحياء أخرى معروفة", [
        ("Downtown Cairo", "وسط البلد"), ("Garden City", "جاردن سيتي"), ("Kasr El Nil", "قصر النيل"),
        ("Manial", "المنيل"), ("Abbassia", "العباسية"), ("El Daher", "الظاهر"), ("El Faggala", "الفجالة"),
        ("El Hussein", "الحسين"), ("El Gamaleya", "الجمالية"), ("El Darb El Ahmar", "الدرب الأحمر"),
        ("El Azhar", "الأزهر"), ("Sayeda Aisha", "السيدة عائشة"), ("Fustat", "الفسطاط"), ("Sheraton", "شيراتون"),
        ("Ard El Golf", "أرض الجولف"), ("Almaza", "ألماظة"), ("Korba", "الكوربة"), ("Roxy", "روكسي"),
        ("Hegaz", "الحجاز"), ("Alf Maskan", "ألف مسكن"), ("Gesr El Suez", "جسر السويس"),
        ("El Nozha El Gedida", "النزهة الجديدة"), ("El Hay El Asher", "الحي العاشر"), ("El Hay El Sabea", "الحي السابع"),
        ("El Hay El Samen", "الحي الثامن"), ("Zahraa Nasr City", "زهراء مدينة نصر"),
        ("Hadayek El Maadi", "حدائق المعادي"), ("Zahraa El Maadi", "زهراء المعادي"), ("New Maadi", "المعادي الجديدة"),
        ("Degla", "دجلة"), ("Wadi Hof", "وادي حوف"), ("Hadayek Helwan", "حدائق حلوان"),
        ("Arab El Maadi", "عرب المعادي"), ("Asmarat", "الأسمرات"),
    ]),
]

_GIZA = [
    ("Official administrative districts", "الأحياء الإدارية", [
        ("North Giza", "شمال الجيزة"), ("South Giza", "جنوب الجيزة"), ("Dokki", "الدقي"), ("Agouza", "العجوزة"),
        ("Haram", "الهرم"), ("Bulaq El Dakrour", "بولاق الدكرور"), ("Omraneya", "العمرانية"),
        ("El Talbiya", "الطالبية"), ("El Warraq", "الوراق"), ("West El Mounira", "المنيرة الغربية"),
    ]),
    ("Administrative centres and towns", "المراكز والمدن", [
        ("Giza City", "مدينة الجيزة"), ("Kerdasa", "كرداسة"), ("Oseem", "أوسيم"),
        ("Manshiet El Qanater", "منشأة القناطر"), ("Abu El Nomros", "أبو النمرس"), ("El Hawamdeya", "الحوامدية"),
        ("El Badrashein", "البدرشين"), ("El Ayat", "العياط"), ("El Saff", "الصف"), ("Atfih", "أطفيح"),
        ("Bahariya Oasis", "الواحات البحرية"), ("El Bawiti", "الباويطي"),
    ]),
    ("New cities and urban developments", "المدن الجديدة", [
        ("6th of October City", "مدينة السادس من أكتوبر"), ("Sheikh Zayed City", "مدينة الشيخ زايد"),
        ("New Sheikh Zayed", "الشيخ زايد الجديدة"), ("October Gardens", "حدائق أكتوبر"),
        ("New October City", "مدينة أكتوبر الجديدة"), ("New Sphinx City", "مدينة سفنكس الجديدة"),
    ]),
    ("Central and North Giza", "مناطق وسط وشمال الجيزة", [
        ("Mohandessin", "المهندسين"), ("Imbaba", "إمبابة"), ("Kit Kat", "الكيت كات"), ("Mit Okba", "ميت عقبة"),
        ("Ard El Lewa", "أرض اللواء"), ("Bein El Sarayat", "بين السرايات"), ("El Mounira", "المنيرة"),
        ("El Sahafeyeen", "الصحفيين"), ("Lebanon Square", "ميدان لبنان"), ("Sphinx Square", "ميدان سفنكس"),
        ("El Sudan", "السودان"), ("El Bohouth", "البحوث"), ("Warraq El Arab", "وراق العرب"),
        ("Warraq El Hadar", "وراق الحضر"), ("Geziret Mohamed", "جزيرة محمد"), ("Tanash", "طناش"),
        ("Bashtil", "بشتيل"), ("El Baragil", "البراجيل"),
    ]),
    ("Haram and Faisal", "مناطق الهرم وفيصل", [
        ("Faisal", "فيصل"), ("Mashaal", "مشعل"), ("El Remaya", "الرماية"), ("Hadayek El Ahram", "حدائق الأهرام"),
        ("Kafr Ghatati", "كفر غطاطي"), ("Nazlet El Semman", "نزلة السمان"), ("Nazlet El Batran", "نزلة البطران"),
        ("Kafr Tohormos", "كفر طهرمس"), ("Kafr El Malaka", "كفر الملكة"), ("Saft El Laban", "صفط اللبن"),
        ("Monshaat El Bakari", "منشأة البكاري"), ("El Kom El Akhdar", "الكوم الأخضر"),
        ("El Mariouteya", "المريوطية"), ("El Mansoureya", "المنصورية"), ("El Matbaa", "المطبعة"),
        ("El Tawabeq", "الطوابق"), ("El Masaken", "المساكن"), ("El Lebini", "اللبيني"), ("El Arish", "العريش"),
        ("El Madkour", "مدكور"), ("El Omraneya El Gharbeya", "العمرانية الغربية"),
        ("El Omraneya El Sharqeya", "العمرانية الشرقية"), ("El Talbiya Faisal", "الطالبية فيصل"),
        ("El Talbiya Haram", "الطالبية هرم"),
    ]),
    ("South Giza", "مناطق جنوب الجيزة", [
        ("El Moneeb", "المنيب"), ("Saqiet Mekki", "ساقية مكي"), ("Bahr El Aazam", "البحر الأعظم"),
        ("Giza Square", "ميدان الجيزة"), ("Rabie El Gizy", "ربيع الجيزي"), ("Omm El Masryeen", "أم المصريين"),
        ("El Qasabgi", "القصبجي"), ("Geziret El Dahab", "جزيرة الذهب"), ("Tersa", "ترسا"),
        ("El Haraneya", "الحرانية"), ("Manial Shiha", "منيل شيحة"), ("Nazlet El Ashtar", "نزلة الأشطر"),
        ("Zawyet Abu Muslim", "زاوية أبو مسلم"), ("Shabramant", "شبرامنت"), ("El Manawat", "المنوات"),
        ("Tammouh", "طموه"), ("Abu Sir", "أبو صير"), ("Saqqara", "سقارة"), ("Dahshur", "دهشور"),
    ]),
    ("Greater West Giza", "مناطق غرب الجيزة", [
        ("Abu Rawash", "أبو رواش"), ("Nahia", "ناهيا"), ("El Motamadeya", "المعتمدية"), ("Bani Magdoul", "بني مجدول"),
        ("Kafr Hakim", "كفر حكيم"), ("Barqash", "برقاش"), ("Nakla", "نكلا"), ("El Wardan", "وردان"),
        ("El Qatta", "القطا"), ("Manshiet Radwan", "منشأة رضوان"), ("Smart Village", "القرية الذكية"),
        ("New Giza", "نيو جيزة"), ("Cairo–Alexandria Desert Road", "طريق القاهرة الإسكندرية الصحراوي"),
    ]),
    ("6th of October", "مناطق السادس من أكتوبر", _DISTRICTS + [
        ("Distinguished District", "الحي المتميز"), ("West Somid", "غرب سوميد"),
        ("North Expansions", "التوسعات الشمالية"), ("Eastern Expansions", "التوسعات الشرقية"),
        ("Southern Residential Districts", "الأحياء السكنية الجنوبية"),
        ("October Industrial Zone", "المنطقة الصناعية بأكتوبر"), ("Tourism Zone", "المنطقة السياحية"),
        ("Investors Area", "منطقة المستثمرين"), ("Al Bashayer", "البشاير"), ("Al Fardous City", "مدينة الفردوس"),
        ("Al Ashgar District", "حي الأشجار"), ("Al Wahat Road", "طريق الواحات"), ("Al Hosary Area", "منطقة الحصري"),
        ("Degla Gardens", "دجلة جاردنز"),
    ]),
    ("Sheikh Zayed", "مناطق الشيخ زايد", _DISTRICTS + [
        ("Thirteenth District", "الحي الثالث عشر"), ("Fourteenth District", "الحي الرابع عشر"),
        ("Fifteenth District", "الحي الخامس عشر"), ("Sixteenth District", "الحي السادس عشر"),
        ("Green Revolution", "الثورة الخضراء"), ("Green Belt", "الحزام الأخضر"), ("Zayed 2000", "زايد ٢٠٠٠"),
        ("Beverly Hills", "بيفرلي هيلز"), ("Zayed Extensions", "امتدادات الشيخ زايد"),
    ]),
    ("Bahariya Oasis", "مناطق الواحات البحرية", [
        ("El Bawiti", "الباويطي"), ("El Qasr", "القصر"), ("Mandisha", "منديشة"), ("El Zabu", "الزبو"),
        ("El Agouz", "العجوز"), ("El Heiz", "الحيز"), ("El Qebala", "القبالة"),
    ]),
]

# Groups whose area names are only unique together with the group name.
_QUALIFIED_GROUPS = {"6th of October": "السادس من أكتوبر", "Sheikh Zayed": "الشيخ زايد"}


def _build(groups):
    seen, result = set(), []
    for group_en, group_ar, areas in groups:
        items = []
        for name_en, name_ar in areas:
            if group_en in _QUALIFIED_GROUPS:
                value, label_ar = f"{group_en} – {name_en}", f"{_QUALIFIED_GROUPS[group_en]} – {name_ar}"
            else:
                value, label_ar = name_en, name_ar
            if value in seen:  # e.g. El Bawiti is listed under two groups: keep the first
                continue
            seen.add(value)
            items.append({"value": value, "en": value, "ar": label_ar})
        result.append({"en": group_en, "ar": group_ar, "areas": items})
    return result


REGIONS = {
    "Cairo": {"en": "Cairo", "ar": "القاهرة", "groups": _build(_CAIRO)},
    "Giza": {"en": "Giza", "ar": "الجيزة", "groups": _build(_GIZA)},
}

AREAS_BY_REGION = {
    region: {area["value"] for group in data["groups"] for area in group["areas"]}
    for region, data in REGIONS.items()
}


def delivery_areas_payload():
    """For the API: [{value, en, ar, groups: [{en, ar, areas: [{value, en, ar}]}]}], in display order."""
    return [{"value": region, **data} for region, data in REGIONS.items()]
