# FILE: lead.py
from datetime import datetime
import threading

def run_lead(vk, uid, low, text, gp, su, sm, mk, kp, pl):
    if low == "проверить картинки":
        def _check_all():
            import bot
            secs = bot.get_sections()
            cards = [c for s in secs for c in s.get("cards", [])]
            sm(vk, uid, f"⏳ Начинаю проверку и генерацию всех {len(cards)} карточек на ПК...")
            ok, err = 0, []
            for c in cards:
                try:
                    att = bot.get_photo_attachment(vk, c)
                    if att:
                        ok += 1
                    else:
                        err.append(c.get("title", "?"))
                except Exception as e:
                    err.append(f"{c.get('title', '?')}: {e}")
            msg = f"✅ Проверка завершена!\nУспешно загружено в кеш: {ok} из {len(cards)} карточек."
            if err:
                msg += "\n❌ Ошибки:\n" + "\n".join(err[:10])
            sm(vk, uid, msg, kb=mk())
        threading.Thread(target=_check_all, daemon=True).start()
        return 1

    r = gp(uid)
    ts = int(datetime.now().timestamp())
    if "сброс" in low:
        r["last_lead"] = 0
        su()
        sm(vk, uid, "🔄 Заявка сброшена! Теперь ты можешь выбрать нужный вариант заново.", kb=mk())
        return 1
    if "записаться" in low:
        if ts - int(r.get("last_lead", 0)) < 86400:
            kb = kp([
                [("🔄 Сбросить заявку", "negative", pl({"cmd": "l"}))],
                [("⬅ Меню", "secondary", pl({"cmd": "menu"}))]
            ])
            sm(vk, uid, "✅ Заявка уже отправлена! Преподаватель скоро напишет тебе в личные сообщения.\n\nЕсли хочешь изменить выбранный вариант — нажми кнопку ниже:", kb=kb)
            return 1
        kb = kp([
            [("🎁 Бесплатная диагностика", "positive", pl({"cmd": "l"}))],
            [("💰 Форматы и цены занятий", "primary", pl({"cmd": "l"}))],
            [("⬅ Меню", "secondary", pl({"cmd": "menu"}))]
        ])
        sm(vk, uid, "👨‍🏫 С чего начнём?\n\n1️⃣ Бесплатная диагностика (30 мин): определим текущий уровень по учебнику Мединского и составим план подготовки.\n2️⃣ Форматы и цены: если уже готов выбрать формат занятий.", kb=kb)
        return 1
    if "форматы и цены" in low:
        kb = kp([
            [("👥 Мини-группа (1500/2000 ₽)", "primary", pl({"cmd": "l"}))],
            [("🎓 ЕГЭ — 2000 ₽ (60 мин)", "primary", pl({"cmd": "l"}))],
            [("📘 ОГЭ / 9 кл. — 1500 ₽ (60 мин)", "primary", pl({"cmd": "l"}))],
            [("📚 Школьная программа — 1000 ₽", "primary", pl({"cmd": "l"}))],
            [("⬅ Меню", "secondary", pl({"cmd": "menu"}))]
        ])
        sm(vk, uid, "💰 Форматы и стоимость занятий:\n\n👥 Мини-группа (до 10 чел.):\n• 1 500 ₽/мес — 4 урока по 60 мин\n• 2 000 ₽/мес — 8 уроков по 60 мин\n\n👤 Индивидуально:\n• ЕГЭ — 2 000 ₽ (60 мин)\n• ОГЭ / устный экзамен 9 кл. — 1 500 ₽ (60 мин)\n• Школьная программа — 1 000 ₽ (45 мин)\n\nВыбери подходящий вариант ниже, чтобы оставить заявку:", kb=kb)
        return 1
    for tag, label in [("мини-группа", "Мини-группа (1500/2000 ₽/мес)"), ("егэ", "ЕГЭ индивидуально (2000 ₽)"), ("огэ", "ОГЭ / устный 9 кл. (1500 ₽)"), ("школьная", "Школьная программа (1000 ₽)"), ("диагностика", "Бесплатная диагностика (30 мин)")]:
        if tag in low:
            r["last_lead"] = ts
            su()
            sm(vk, uid, f"🎉 Заявка принята ({label})!\n\nЯ уже передал её преподавателю — скоро он напишет тебе в личные сообщения, чтобы согласовать удобное время.", kb=mk())
            try:
                sm(vk, 1113042749, f"🔥 Новая заявка от https://vk.com{uid}\nФормат: {label}")
            except Exception:
                pass
            return 1
    return 0
