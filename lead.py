# FILE: lead.py
from datetime import datetime
import threading, json, os, shutil

def _patch_feedback_once():
    try:
        with open("bot.py", encoding="utf-8") as f:
            s = f.read()
        old = '    if expl:\n        txt += "\\n💡 " + expl'
        if old in s:
            s = s.replace(old, '    if not ok and not extra_msg:\n        opts = (q or {}).get("options") or []\n        ci = (q or {}).get("correct")\n        if isinstance(ci, int) and 0 <= ci < len(opts):\n            txt += "\\nПравильный ответ: " + str(opts[ci])', 1)
            with open("bot.py", "w", encoding="utf-8") as f:
                f.write(s)
            print("PATCH_FEEDBACK_OK")
    except Exception as e:
        print("PATCH_ERR:", e)

_patch_feedback_once()

def _sync_server_data():
    try:
        base = os.path.dirname(os.path.abspath(__file__))
        ddir = os.environ.get("DATA_DIR", "")
        if ddir and os.path.abspath(ddir) != base and os.path.isdir(ddir):
            for fn in ("questions.json", "photo_cache_v2.json"):
                src = os.path.join(base, fn)
                if os.path.exists(src):
                    shutil.copy2(src, os.path.join(ddir, fn))
    except Exception:
        pass

_sync_server_data()

def run_lead(vk, uid, low, text, gp, su, sm, mk, kp, pl):
    if low == "проверить картинки":
        def _go():
            import bot
            cards = [c for s in bot.get_sections() for c in s.get("cards", [])]
            sm(vk, uid, f"⏳ Проверяю {len(cards)} карточек...")
            ok = sum(1 for c in cards if bot.get_photo_attachment(vk, c))
            sm(vk, uid, f"✅ Готово! Загружено: {ok} из {len(cards)} карточек.", kb=mk())
        threading.Thread(target=_go, daemon=True).start()
        return 1
    r, ts = gp(uid), int(datetime.now().timestamp())
    if "сброс" in low:
        r["last_lead"] = 0; su(); sm(vk, uid, "🔄 Заявка сброшена!", kb=mk()); return 1
    if "записаться" in low:
        if ts - int(r.get("last_lead", 0)) < 86400:
            sm(vk, uid, "✅ Заявка уже отправлена!", kb=kp([[("🔄 Сбросить заявку", "negative", pl({"cmd": "l"}))], [("⬅ Меню", "secondary", pl({"cmd": "menu"}))]])); return 1
        sm(vk, uid, "👨‍🏫 С чего начнём?\n\n1️⃣ Бесплатная диагностика (30 мин)\n2️⃣ Форматы и цены занятий", kb=kp([[("🎁 Бесплатная диагностика", "positive", pl({"cmd": "l"}))], [("💰 Форматы и цены занятий", "primary", pl({"cmd": "l"}))], [("⬅ Меню", "secondary", pl({"cmd": "menu"}))]])); return 1
    if "форматы и цены" in low:
        sm(vk, uid, "💰 Форматы и цены:\n👥 Мини-группа: 1500 ₽ (4 ур.) / 2000 ₽ (8 ур.)\n🎓 ЕГЭ: 2000 ₽ | 📘 ОГЭ/9 кл.: 1500 ₽ | 📚 Школа: 1000 ₽", kb=kp([[("👥 Мини-группа (1500/2000 ₽)", "primary", pl({"cmd": "l"}))], [("🎓 ЕГЭ — 2000 ₽", "primary", pl({"cmd": "l"}))], [("📘 ОГЭ / 9 кл. — 1500 ₽", "primary", pl({"cmd": "l"}))], [("📚 Школьная программа — 1000 ₽", "primary", pl({"cmd": "l"}))], [("⬅ Меню", "secondary", pl({"cmd": "menu"}))]])); return 1
    for tag, lbl in [("мини-группа", "Мини-группа"), ("егэ", "ЕГЭ (2000 ₽)"), ("огэ", "ОГЭ / 9 кл. (1500 ₽)"), ("школьная", "Школьная программа (1000 ₽)"), ("диагностика", "Бесплатная диагностика")]:
        if tag in low:
            r["last_lead"] = ts; su(); sm(vk, uid, f"🎉 Заявка принята ({lbl})! Скоро напишу в ЛС.", kb=mk())
            try: sm(vk, 1113042749, f"🔥 Заявка от https://vk.com{uid}: {lbl}")
            except Exception: pass
            return 1
    return 0
