"""«ما الجديد في المكتبة»: what changed in the app itself, newest first; shown once after the app is updated, and
always from «مساعدة». Add the new version on top when VERSION changes (tests/test_batch5.py checks that it is there)."""
from __future__ import annotations

APP_CHANGES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("1.2.0", (
        "صفحة «مساعدة» فيها أجوبة الأسئلة الشائعة بخطوات بسيطة.",
        "شاشة «مساحة التخزين»: ترى ما يحفظه البرنامج على جهازك وتنظّف ما لا يلزم بضغطة.",
        "إن أعاد Steam ملفات لعبتك إلى الإنجليزية نخبرك بتنبيه من ويندوز (مع «التشغيل مع ويندوز»).",
        "نكتشف نسخ Game Pass ومتجر مايكروسوفت ونشرح لماذا لا يُثبَّت التعريب عليها.",
        "إن لم نجد على جهازك أي لعبة لها تعريب نشرح لك السبب وما تفعله.",
        "بعد التثبيت نخبرك كيف تفعّل العربية داخل اللعبة، إن كانت تحتاج خطوة منك.",
        "تنزيل الإصدار الجديد من المكتبة من داخلها، مع التحقق من بصمته.",
    )),
    ("1.1.0", (
        "نافذة «التفاصيل» لكل لعبة: حالة التعريب ونسخته وكل الأزرار في مكان واحد.",
        "فحص قبل التثبيت: اللعبة، المساحة، صلاحية الكتابة، والتعديلات الأخرى.",
        "يمكن أن يبقى Steam مفتوحاً أثناء التثبيت ما دام لا يحدّث اللعبة.",
        "«حدّث كل التعريبات» بضغطة، وما الجديد في كل نسخة تعريب.",
        "روابط احتياطية للتنزيل، وتحقق من توقيع الفهرس.",
    )),
    ("1.0.2", (
        "نافذة الترحيب تُغلق بضغطة واحدة ولا تعود.",
        "البرنامج لا يتجمّد أثناء التنزيل، وصور الألعاب تظهر.",
        "خطوات أوضح للتثبيت اليدوي.",
    )),
)


def _v(s: str) -> tuple:
    try:
        return tuple(int(x) for x in s.split("."))
    except ValueError:
        return ()


def since(last: str, current: str) -> list[dict]:
    """[{version, items}] newer than ``last`` up to ``current`` (newest first). ``last`` empty: nothing (a first
    install has no "before")."""
    if not last or not _v(last):
        return []
    return [{"version": v, "items": list(items)} for v, items in APP_CHANGES
            if _v(last) < _v(v) <= _v(current)]


def current(version: str) -> list[dict]:
    return [{"version": v, "items": list(items)} for v, items in APP_CHANGES if v == version]
