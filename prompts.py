"""Finite voice vocabulary. Only the assistant is scripted. The caller speaks freely."""
from dialog import CANCELLED,DAYS,SAVED,name,spoken,clarify_hour
from datetime import timedelta

INTRO="سلام، پذیرش هوشمند. بفرمایید."
DUPLICATE="درخواست این ساعت قبلاً به پذیرش رسیده. دوباره ثبت نکردم."
UNCERTAIN="مطمئن نشدم. دوباره می‌گید؟"
LATER="هنوز ثبت نکردم. هر وقت آماده بودید بفرمایید."
HANDOFF="لطفاً مستقیم با پذیرش تماس بگیرید."
CLOSED="درخواستی ثبت نشد. لطفاً با پذیرش تماس بگیرید."
def readback(day,h,m):
    if not (0<=day<3 and 0<=h<24 and 0<=m<60):
        raise ValueError("Invalid proposal")
    if m%15==0:
        return (f"تاکسی برای {DAYS[day]}، ساعت {spoken(h,m)}. درسته؟",)
    clock=name(h%12 or 12)
    start=f"تاکسی برای {DAYS[day]}، ساعت {clock}"
    suffix="و "+spoken(h,m).removeprefix(clock+" و ")+". درسته؟"
    return (start,suffix)
def for_reply(dialog,reply):
    if reply.kind!="readback":
        return (reply.text,)
    offer=dialog.offer
    if not offer or reply.token!=dialog.turn or offer.date()!=dialog.base+timedelta(days=dialog.day) or (offer.hour,offer.minute)!=dialog.hm:
        raise ValueError("Stale proposal")
    return readback(dialog.day,*dialog.hm)
def lines():
    result={
      INTRO,DUPLICATE,UNCERTAIN,LATER,HANDOFF,CLOSED,SAVED,CANCELLED,
      "هنوز ثبت نکردم. روز و ساعت رو دوباره می‌گید؟",
      "هنوز ثبت نکردم. چه زمانی براتون مناسبه؟",
      "صداتون رو نشنیدم. دوباره می‌گید؟",
      "چه روزی؟","چه ساعتی؟","منظورتون تاکسیه؟",
      "کدوم روز و ساعت رو ترجیح می‌دید؟","روز رو عوض کنم یا ساعت رو؟",
      "صبح یا عصر؟","روز و ساعت رو دوباره می‌گید؟","چه روزی براتون تاکسی بگیرن؟",
      "دوازده ظهر یا شب؟","برای چه ساعتی؟","این ساعت گذشته. چه ساعتی مد نظرتونه؟",
      "تاکسی برای چه روزی؟","چه ساعتی مد نظرتونه؟","تأیید می‌کنید؟",
      "روز و ساعت رو لطفاً دوباره بگید.","چه ساعتی حرکت می‌کنید؟",
      "روز رو دوباره می‌گید؟","صبح یا شب؟","ساعت رو دوباره می‌گید؟",
      "متوجه نشدم. چه روزی و چه ساعتی؟","درخواست تاکسی دارید؟"
    }
    for i in range(1,12):
        result.add(clarify_hour(i))
        result.add(name(i)+" صبح یا شب؟")
    for d in range(3):
        for h in range(24):
            for m in range(60):
                result.update(readback(d,h,m))
    return sorted(result)
