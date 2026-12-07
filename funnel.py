# FILE: funnel.py
import os

GROUP_SLUG = "club243178411"
ADMIN_ID = 1113042749

def pbar(val, goal=100):
    v = max(0, min(int(val), int(goal)))
    filled = int(round(10.0 * v / goal)) if goal else 0
    return "[" + ("■" * filled) + ("□" * (10 - filled)) + f"] {v}/{goal} б."

def on_start(vk, uid, msg_obj, get_progress, save_users, send_msg, menu_kb):
    rec = get_progress(uid)
    changed = False
    ref_raw = str(msg_obj.get("ref") or "").strip()
    if not rec.get("welcomed"):
        rec["welcomed"] = True
        bonus = 15
        if ref_raw.isdigit() and int(ref_raw) != int(uid) and not rec.get("invited_by"):
            rec["invited_by"] = int(ref_raw)
            bonus = 20
        rec["bonuses"] = int(rec.get("bonuses", 0)) + bonus
        changed = True
        send_msg(vk, uid,
                 f"🎁 Тебе начислено +{bonus} приветственных баллов!\n"
                 f"🔥 До бесплатного урока: {pbar(rec['bonuses'])}\n\n"
                 "Решай тесты по карточкам или позови друга — и забери бесплатный индивидуальный урок!",
                 kb=menu_kb())
    if changed:
        save_users()

def on_answer(vk, uid, ok, st, get_progress, save_users, send_msg, bonus_goal=100):
    rec = get_progress(uid)
    if ok:
        st["streak_err"] = 0
        b = int(rec.get("bonuses", 0))
        extra = f"\n🔥 До бесплатного урока: {pbar(b, bonus_goal)}"
        if b >= bonus_goal and not rec.get("goal_notified"):
            rec["goal_notified"] = True
            save_users()
            extra += "\n🎉 Цель достигнута! Зайди в «Статистику» или нажми «Записаться на занятие» в меню, чтобы забрать бесплатный урок!"
        elif b in (50, 70, 90):
            extra += "\n⚡ Уже близко! Осталось совсем немного до бесплатного разбора тем с репетитором."
        inv_id = rec.get("invited_by")
        if inv_id and not rec.get("ref_rewarded") and int(rec.get("answered", 0)) >= 5:
            rec["ref_rewarded"] = True
            save_users()
            inv_rec = get_progress(inv_id)
            inv_rec["free_lessons"] = int(inv_rec.get("free_lessons", 0)) + 1
            save_users()
            try:
                send_msg(vk, inv_id,
                         "🎉 Твой друг начал подготовку в тренажёре!\n"
                         "Тебе начислен 1 БЕСПЛАТНЫЙ индивидуальный урок с репетитором. Нажми «👨‍🏫 Записаться на занятие» в меню → «🎁 Бесплатная диагностика» или напиши в чат, чтобы выбрать время!")
                send_msg(vk, ADMIN_ID, f"👥 Реферал сработал! [id{inv_id}" + chr(124) + f"Ученик] пригласил [id{uid}" + chr(124) + "Друга] (5+ ответов) и получил бесплатный урок.")
            except Exception as e:
                print("REF ERR:", e)
        return extra
    else:
        err_cnt = int(st.get("streak_err", 0)) + 1
        st["streak_err"] = err_cnt
        if err_cnt in (2, 4):
            return ("\n\n⚠️ На таких ловушках на ОГЭ/ЕГЭ чаще всего теряют баллы. "
                    "Хочешь разберём эту тему лично за 30 минут на бесплатной диагностике или в мини-группе (всего 1 500 ₽/мес)? Нажми «👨‍🏫 Записаться на занятие» в главном меню!")
        return ""

def show_referral(vk, uid, get_progress, send_msg, menu_kb):
    rec = get_progress(uid)
    link = f"https://vk.me{GROUP_SLUG}?ref={uid}"
    fl = int(rec.get("free_lessons", 0))
    txt = (
        "👥 БЕСПЛАТНЫЙ УРОК ЗА ДРУГА\n\n"
        "Поделись своей персональной ссылкой с одноклассником:\n"
        f"👉 {link}\n\n"
        "Как это работает:\n"
        "1️⃣ Друг переходит по ссылке и сразу получает +20 стартовых баллов.\n"
        "2️⃣ Как только он ответит на 5 вопросов в тренажёре — ты получаешь БЕСПЛАТНЫЙ индивидуальный урок по истории!\n\n"
        f"🎁 Твои заработанные уроки за друзей: {fl}"
    )
    send_msg(vk, uid, txt, kb=menu_kb())
