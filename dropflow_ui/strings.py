"""Plain-language action names and the interface text added in 4.0."""
import i18n

# function name -> (title or None to keep the engine label, one-line description)
ACTIONS = {
    "act_organize_pdf": ("Organize pages", "Reorder, rotate or remove pages"),
    "act_merge_pdfs": ("Merge into one PDF", "Join these files in order"),
    "act_compress_pdfs": (None, "Make the file smaller to send"),
    "act_split_pdf": ("Split into smaller PDFs", "One file for every few pages"),
    "act_extract_pages": ("Take out some pages", "Save only the pages you need"),
    "act_split_ranges": ("Split by page ranges", "One PDF for each range"),
    "act_ocr_pdf_to_pdf": ("Make a scan searchable", "Adds selectable text to scanned pages"),
    "act_ocr_pdf": ("Get the text", "Saves the text, also from scans"),
    "act_images_pdf_to_pptx": ("Create a PowerPoint", "One slide for each page or image"),
    "act_data_to_xlsx": ("Create an Excel file", "Puts tables into a workbook"),
    "act_images_to_pdf": (None, "Images become PDF pages"),
    "act_mixed_to_pdf": ("Combine all into one PDF", "PDFs and images together"),
    "act_images_to_gif": ("Create an animated GIF", "Plays the images in order"),
    "act_compress_image": (None, "Smaller file, same dimensions"),
    "act_ocr_to_pdf": ("Make a searchable PDF", "Reads the text in the images"),
    "act_ocr": ("Get the text", "Reads the text in the images"),
    "act_compress_video": (None, "Smaller video, easy to share"),
    "act_convert_media": ("Convert video or audio", "MP4, MKV, MP3, GIF and more"),
    "act_extract_audio": ("Save the audio (MP3)", "Keeps only the sound"),
    "act_docx_to_pdf": ("Convert to PDF", "Ready to print or share"),
    "act_docx_to_txt": ("Get the text", "Saves plain text"),
    "act_convert_office": ("Convert document", "PDF, images, text and more"),
    "act_extract_zip": ("Extract files", "Unpacks into a new folder"),
    "act_extract_rar": ("Extract files", "Unpacks into a new folder"),
    "act_extract_archive": ("Extract files", "Unpacks into new folders"),
    "act_zip": ("Pack into a ZIP", "One file with everything inside"),
}

def title(action):
    return ACTIONS.get(action.func.__name__, (None, ""))[0] or action.label

def description(action):
    name = action.func.__name__
    if name in ACTIONS:
        return ACTIONS[name][1]
    if "pages as" in action.label:
        return "One image for each page"
    return "Same picture, different format"

i18n.AR.update({
    "Open": "فتح", "Convert files": "تحويل الملفات", "Recent": "السجل", "Send to phone": "إرسال إلى الهاتف",
    "Drop files here": "اسحب الملفات هنا", "Choose files": "اختيار ملفات", "Choose folder": "اختيار مجلد",
    "PDFs, photos, documents, videos and ZIP files": "ملفات PDF وصور ومستندات وفيديو وملفات ZIP",
    "Everything stays on this computer.": "كل شيء يبقى على هذا الحاسوب.",
    "Drop to add": "أفلت للإضافة", "What do you want to do?": "ماذا تريد أن تفعل؟",
    "Search, for example: shrink, merge, image": "ابحث، مثلًا: تصغير، دمج، صورة",
    "Add more": "إضافة المزيد", "Start over": "البدء من جديد", "Nothing matches that search.": "لا توجد نتائج مطابقة.",
    "Favorite": "مفضلة", "Organize pages": "تنظيم الصفحات", "Reorder, rotate or remove pages": "ترتيب الصفحات أو تدويرها أو حذفها",
    "Join these files in order": "يجمع الملفات بالترتيب", "Make the file smaller to send": "يصغّر الملف لتسهيل إرساله",
    "Split into smaller PDFs": "تقسيم إلى ملفات أصغر", "One file for every few pages": "ملف لكل عدد من الصفحات",
    "Take out some pages": "استخراج صفحات محددة", "Save only the pages you need": "احفظ الصفحات التي تحتاجها فقط",
    "Split by page ranges": "تقسيم حسب نطاق الصفحات", "One PDF for each range": "ملف PDF لكل نطاق",
    "Make a scan searchable": "جعل المسح الضوئي قابلًا للبحث", "Adds selectable text to scanned pages": "يضيف نصًا قابلًا للتحديد إلى الصفحات الممسوحة",
    "Get the text": "استخراج النص", "Saves the text, also from scans": "يحفظ النص حتى من الصفحات الممسوحة",
    "Create a PowerPoint": "إنشاء عرض PowerPoint", "One slide for each page or image": "شريحة لكل صفحة أو صورة",
    "Create an Excel file": "إنشاء ملف Excel", "Puts tables into a workbook": "يضع الجداول في مصنف",
    "Images become PDF pages": "تصبح الصور صفحات PDF", "PDFs and images together": "ملفات PDF والصور معًا",
    "Create an animated GIF": "إنشاء GIF متحرك", "Plays the images in order": "يعرض الصور بالترتيب",
    "Smaller file, same dimensions": "حجم أصغر بالأبعاد نفسها", "Make a searchable PDF": "إنشاء PDF قابل للبحث",
    "Reads the text in the images": "يقرأ النص داخل الصور", "Smaller video, easy to share": "فيديو أصغر وأسهل للمشاركة",
    "Convert video or audio": "تحويل فيديو أو صوت", "MP4, MKV, MP3, GIF and more": "MP4 وMKV وMP3 وGIF والمزيد",
    "Save the audio (MP3)": "حفظ الصوت (MP3)", "Keeps only the sound": "يحتفظ بالصوت فقط",
    "Ready to print or share": "جاهز للطباعة أو المشاركة", "Saves plain text": "يحفظ نصًا عاديًا",
    "Convert document": "تحويل المستند", "PDF, images, text and more": "PDF وصور ونص والمزيد",
    "Extract files": "استخراج الملفات", "Unpacks into a new folder": "يفك الضغط في مجلد جديد",
    "Unpacks into new folders": "يفك الضغط في مجلدات جديدة", "Pack into a ZIP": "جمع في ملف ZIP",
    "One file with everything inside": "ملف واحد يحتوي على كل شيء", "One image for each page": "صورة لكل صفحة",
    "Same picture, different format": "الصورة نفسها بصيغة أخرى",
    "Convert to": "تحويل إلى", "More options": "خيارات إضافية", "Save in": "الحفظ في", "Same folder as the original": "مجلد الملف الأصلي",
    "Change": "تغيير", "Use original folder": "استخدام المجلد الأصلي", "File name": "اسم الملف",
    "Automatic": "تلقائي", "You can use {name}, {action}, {index} and {date}.": "يمكنك استخدام {name} و{action} و{index} و{date}.",
    "Your originals are never changed.": "لا تتغير ملفاتك الأصلية أبدًا.", "Start": "ابدأ", "Preset": "إعداد محفوظ", "None": "بدون",
    "Name this preset": "سمّ هذا الإعداد", "Working on it…": "جارٍ العمل…", "All done": "تم بنجاح",
    "Stopped": "توقفت العملية", "Convert something else": "تحويل ملف آخر", "Try again": "المحاولة مجددًا",
    "{n} of {total} done": "اكتمل {n} من {total}", "{before} → {after}": "{before} ← {after}",
    "This archive needs a password": "هذا الأرشيف محمي بكلمة مرور", "Password": "كلمة المرور", "Show password": "إظهار كلمة المرور", "Unlock": "فتح",
    "Nothing here yet": "لا يوجد شيء بعد", "Your finished jobs will show up here.": "ستظهر المهام المكتملة هنا.",
    "Use files again": "استخدام الملفات مجددًا", "Clear list": "مسح القائمة",
    "Those files have been moved or deleted.": "تم نقل هذه الملفات أو حذفها.",
    "Put files on your phone": "انقل الملفات إلى هاتفك",
    "Choose files, then scan the code with your phone camera. No app or cable needed.": "اختر الملفات ثم امسح الرمز بكاميرا الهاتف. لا حاجة إلى تطبيق أو كابل.",
    "Scan with your phone camera": "امسح الرمز بكاميرا الهاتف",
    "Your phone and this computer must be on the same network.": "يجب أن يكون الهاتف والحاسوب على الشبكة نفسها.",
    "Waiting for your phone…": "في انتظار هاتفك…", "Phone connected": "تم اتصال الهاتف", "Sent: {name}": "تم إرسال: {name}",
    "Stop sharing": "إيقاف المشاركة", "Copy link": "نسخ الرابط", "Copied": "تم النسخ", "Network": "الشبكة",
    "Phone can't open it? Allow DropFlow in Windows Firewall for private networks, then try again.": "الهاتف لا يفتح الرابط؟ اسمح لـ DropFlow في جدار حماية ويندوز للشبكات الخاصة ثم حاول مجددًا.",
    "Phone can't open it? Check that a firewall is not blocking DropFlow.": "الهاتف لا يفتح الرابط؟ تأكد أن جدار الحماية لا يحظر DropFlow.",
    "No network found. Connect this computer to your router and try again.": "لم يتم العثور على شبكة. صل الحاسوب بالموجّه وحاول مجددًا.",
    "Sharing stopped after 15 minutes without activity.": "توقفت المشاركة بعد 15 دقيقة دون نشاط.",
    "Phone": "الهاتف", "Move files by scanning a code with your phone camera. No app or cable needed.": "انقل الملفات بمسح رمز بكاميرا الهاتف. لا حاجة إلى تطبيق أو كابل.",
    "Drop files here, or choose them.": "اسحب الملفات هنا أو اخترها.", "Get files from phone": "استلام ملفات من الهاتف",
    "Photos and files arrive in Downloads, ready to convert.": "تصل الصور والملفات إلى مجلد التنزيلات جاهزة للتحويل.", "Show code": "إظهار الرمز",
    "Add files to send": "إضافة ملفات للإرسال", "Convert received files": "تحويل الملفات المستلمة", "Received": "تم الاستلام",
    "{n} files received": "تم استلام {n} من الملفات", "1 file received": "تم استلام ملف واحد", "Files are arriving from your phone.": "تصل ملفات من هاتفك.",
    "Send to computer": "إرسال إلى الحاسوب", "Keep this page open until every file says Sent.": "أبقِ هذه الصفحة مفتوحة حتى يظهر «تم الإرسال» لكل ملف.",
    "Photos": "الصور", "Files": "الملفات", "Sent": "تم الإرسال", "Computer disk is full": "قرص الحاسوب ممتلئ",
    "Preview": "معاينة", "Before": "قبل", "After": "بعد", "about": "حوالي", "smaller": "أصغر", "Drag the picture to look around.": "اسحب الصورة لاستعراضها.",
    "This file won't get smaller at this quality. It will be left as it is.": "لن يصغر هذا الملف بهذه الجودة، وسيبقى كما هو.",
    "No preview for this file.": "لا تتوفر معاينة لهذا الملف.", "This file is too large to preview.": "الملف كبير جدًا للمعاينة.",
    "Your files": "ملفاتك", "Tap a file to save it to this phone.": "اضغط على ملف لحفظه على هذا الهاتف.", "Download all (ZIP)": "تنزيل الكل (ZIP)",
    "Look": "المظهر", "General": "عام", "Theme": "السمة", "Glass": "زجاجي", "System": "النظام", "Midnight": "منتصف الليل", "Light": "فاتح",
    "Ocean": "محيط", "Forest": "غابة", "Rose": "وردي", "Sepia": "بني دافئ", "High contrast": "تباين عالٍ",
    "Open DropFlow with": "فتح DropFlow بواسطة", "Start with the computer": "التشغيل مع الحاسوب",
    "Show “Send to DropFlow” when I right-click a file": "إظهار «إرسال إلى DropFlow» عند النقر بالزر الأيمن على ملف",
    "Remember recent jobs on this computer": "حفظ المهام الأخيرة على هذا الحاسوب", "Tell me about new versions": "إعلامي بالإصدارات الجديدة",
    "Text recognition languages": "لغات التعرّف على النص", "Helper programs": "البرامج المساعدة",
    "ready": "جاهز", "not installed": "غير مثبّت", "Best quality for Word, Excel and PowerPoint": "أفضل جودة لملفات Word وExcel وPowerPoint",
    "Needed to read text from scans": "مطلوب لقراءة النص من المسح الضوئي", "Needed for video and audio": "مطلوب للفيديو والصوت", "Needed for RAR files": "مطلوب لملفات RAR",
    "Checking…": "جارٍ التحقق…", "Version {v} is available": "الإصدار {v} متاح", "Open DropFlow": "فتح DropFlow",
    "DropFlow is still running": "DropFlow ما زال يعمل", "Find it in the system tray.": "تجده في منطقة الإشعارات.",
    "Finish or cancel the current job first.": "أكمل المهمة الحالية أو ألغها أولًا.",
    "A job is running. Stop it and quit?": "هناك مهمة قيد التنفيذ. هل تريد إيقافها والخروج؟",
    "Drag pages to change their order.": "اسحب الصفحات لتغيير ترتيبها.", "Add PDF": "إضافة PDF", "Remove": "إزالة", "Continue": "متابعة",
    "Choose at least one page.": "احتفظ بصفحة واحدة على الأقل.", "Shortcut saved": "تم حفظ الاختصار",
    "Time per frame": "مدة كل إطار", "Use NVIDIA graphics card": "استخدام بطاقة NVIDIA", "Video size": "أبعاد الفيديو", "Keep original": "كما في الأصل",
    "Lower number = better quality": "رقم أقل = جودة أفضل", "Target size (MB, optional)": "الحجم المستهدف (م.ب، اختياري)",
})

def files_title(paths, tr):
    import engine
    return engine.describe(list(paths)) if i18n.get_language() == "en" else (
        {1: "ملف واحد", 2: "ملفان"}.get(len(paths), f"{len(paths)} " + ("ملفات" if len(paths) % 100 in range(3, 11) else "ملفًا")))
