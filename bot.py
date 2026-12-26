# -*- coding: utf-8 -*-
# ИСТОРИЯ-ТРЕНАЖЁР v1.27 — квиз-бот по истории России (ВКонтакте).

import os
import csv
import json
import re
import time
import random
import hashlib
import threading
import traceback
import socket
import requests
socket.setdefaulttimeout(35)
from datetime import datetime
import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from vk_api.utils import get_random_id

try:
    from PIL import Image, ImageDraw, ImageFont
    PIL_OK = True
except Exception:
    PIL_OK = False

BOT_VERSION = "history-1.27"

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(BASE_DIR, "config.json")
QUESTIONS_FILE = os.path.join(BASE_DIR, "questions.json")
USERS_FILE = os.path.join(BASE_DIR, "users.json")
ANALYTICS_FILE = os.path.join(BASE_DIR, "analytics.csv")
ERROR_LOG_FILE = os.path.join(BASE_DIR, "bot_errors.log")
PHOTO_CACHE_FILE = os.path.join(BASE_DIR, "photo_cache_v2.json")

LOCK = threading.RLock()
USER_STATES = {}

DEFAULT_CONFIG = {
    "vk_token": "",
    "group_id": 243178411,
    "bonus_per_correct": 2,
    "bonus_goal": 100
}


def log_error(msg):
    with LOCK:
        try:
            now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            line = "[%s] %s" % (now, msg)
            with open(ERROR_LOG_FILE, "a", encoding="utf-8") as f:
                f.write(line + "\n")
            print(line)
        except Exception:
            pass


def load_json(path, default):
    if not os.path.exists(path):
        save_json(path, default)
        return default
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as e:
        log_error("load_json error %s: %s" % (path, e))
        return default


def save_json(path, data):
    with LOCK:
        try:
            tmp = path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            os.replace(tmp, path)
        except Exception as e:
            log_error("save_json error %s: %s" % (path, e))


def log_event(uid, event, details=""):
    with LOCK:
        try:
            file_exists = os.path.exists(ANALYTICS_FILE)
            with open(ANALYTICS_FILE, "a", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f, delimiter=";")
                if not file_exists:
                    writer.writerow(["timestamp", "user_id", "event", "details"])
                now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                writer.writerow([now, uid, event, str(details)])
        except Exception:
            pass


CONFIG = load_json(CONFIG_FILE, DEFAULT_CONFIG)
VK_TOKEN = (os.environ.get("BOT_TOKEN") or os.environ.get("VK_TOKEN") or str(CONFIG.get("vk_token", ""))).strip()
GROUP_ID = int(CONFIG.get("group_id", 243178411))
BONUS_PER_CORRECT = int(CONFIG.get("bonus_per_correct", 2))
BONUS_GOAL = int(CONFIG.get("bonus_goal", 100))

USERS_DATA = load_json(USERS_FILE, {"progress": {}})
QUESTIONS = load_json(QUESTIONS_FILE, {"sections": []})
PHOTO_CACHE = load_json(PHOTO_CACHE_FILE, {})


# ---------------------------------------------------------------- прогресс

def get_progress(uid):
    with LOCK:
        prog = USERS_DATA.setdefault("progress", {})
        rec = prog.setdefault(str(uid), {})
        for k, v in (("bonuses", 0), ("answered", 0), ("correct", 0), ("mistakes", {})):
            rec.setdefault(k, v)
        return rec


def save_users():
    save_json(USERS_FILE, USERS_DATA)


def add_bonuses(uid, n):
    with LOCK:
        rec = get_progress(uid)
        rec["bonuses"] = int(rec.get("bonuses", 0)) + n
        save_users()
        return rec["bonuses"]


def add_answer(uid, ok):
    with LOCK:
        rec = get_progress(uid)
        rec["answered"] = int(rec.get("answered", 0)) + 1
        if ok:
            rec["correct"] = int(rec.get("correct", 0)) + 1
        save_users()


def add_mistake(uid, ref):
    if not ref:
        return
    with LOCK:
        rec = get_progress(uid)
        rec.setdefault("mistakes", {})[ref] = int(datetime.now().timestamp())
        save_users()


def remove_mistake(uid, ref):
    if not ref:
        return
    with LOCK:
        rec = get_progress(uid)
        mistakes = rec.get("mistakes", {})
        if ref in mistakes:
            del mistakes[ref]
            save_users()


# ---------------------------------------------------------------- данные

def get_sections():
    return QUESTIONS.get("sections", [])


def get_card_questions(card):
    return card.get("questions", []) or []


def get_card_text(card):
    cs = card.get("cheatsheet")
    if isinstance(cs, list) and cs:
        lines = []
        for i, line in enumerate(cs, 1):
            s = str(line).strip()
            if re.match(r"^\d+[.)]\s*", s):
                lines.append(s)
            else:
                lines.append("%d. %s" % (i, s))
        return "\n".join(lines)
    if isinstance(cs, str) and cs.strip():
        return cs.strip()
    return str(card.get("text", "") or card.get("content", "") or "").strip()


def find_card(sec_idx, card_id):
    secs = get_sections()
    if not (0 <= sec_idx < len(secs)):
        return None
    for card in secs[sec_idx].get("cards", []):
        if str(card.get("id", "")) == str(card_id):
            return card
    return None


def get_q_by_ref(ref):
    try:
        s, c, q = str(ref).split(":")
        sec_idx, q_idx = int(s), int(q)
    except Exception:
        return None
    card = find_card(sec_idx, c)
    if not card:
        return None
    qs = get_card_questions(card)
    if 0 <= q_idx < len(qs):
        return qs[q_idx]
    return None


# ---------------------------------------------------------------- текст

def norm_text(s):
    if not s:
        return ""
    s = str(s).lower().strip()
    s = s.replace("ё", "е")
    s = re.sub(r"[^\w\s]", " ", s)
    s = re.sub(r"\s+", " ", s)
    return s.strip()


def btrim(s, n=38):
    s = str(s)
    return s[: n - 1] + "…" if len(s) > n else s


DATE_PAREN_RE = re.compile(r"\s*\([^()]*\d[^()]*\)")


def short_label(s):
    s = str(s).strip()
    out = DATE_PAREN_RE.sub("", s).strip()
    return out or s


def smart_split_text(text, max_len=3600):
    if not text:
        return [""]
    chunks, cur = [], ""
    for line in text.splitlines(keepends=True):
        if len(cur) + len(line) <= max_len:
            cur += line
        else:
            if cur:
                chunks.append(cur.rstrip())
                cur = ""
            while len(line) > max_len:
                cut = line.rfind(" ", 0, max_len)
                if cut <= 0:
                    cut = max_len
                chunks.append(line[:cut].rstrip())
                line = line[cut:].lstrip()
            cur = line
    if cur:
        chunks.append(cur.rstrip())
    return chunks if chunks else [""]


# ---------------------------------------------------------------- отправка

def _send_once(vk, params):
    for attempt in range(3):
        try:
            vk.messages.send(**params)
            return True
        except vk_api.exceptions.VkApiError as e:
            s = str(e)
            log_error("send error: %s" % s)
            low = s.lower()
            if "keyboard" in low and params.get("keyboard"):
                log_error("клавиатура отвергнута ВК — шлю текст без неё")
                params = dict(params)
                params.pop("keyboard", None)
                continue
            if "code 6" in s or "too many" in low:
                time.sleep(0.4 + 0.6 * attempt)
                continue
            if attempt == 0:
                time.sleep(1)
                continue
            return False
        except Exception as e:
            log_error("send error: %s" % e)
            if attempt == 0:
                time.sleep(1)
                continue
            return False
    return False


def kb_press(rows, one_time=False):
    try:
        data = {"one_time": bool(one_time), "buttons": []}
        for row in rows:
            out_row = []
            for item in row:
                if isinstance(item, (tuple, list)):
                    label, color = item[0], item[1]
                    payload = item[2] if len(item) > 2 else None
                else:
                    label, color, payload = item, "secondary", None
                act = {"type": "text", "label": str(label)[:40]}
                if payload:
                    act["payload"] = payload
                out_row.append({"action": act, "color": str(color)})
            data["buttons"].append(out_row)
        return json.dumps(data, ensure_ascii=False)
    except Exception:
        log_error("kb_press error:\n" + traceback.format_exc())
        return None


def kb_json(kb):
    if kb is None:
        return None
    if isinstance(kb, str):
        return kb
    try:
        return json.dumps(kb, ensure_ascii=False)
    except Exception:
        return None


def send_msg(vk, uid, text, kb=None, att=None):
    chunks = smart_split_text(text)
    kbj = kb_json(kb)
    for i, ch in enumerate(chunks):
        p = {"user_id": uid, "message": ch, "random_id": get_random_id()}
        if i == len(chunks) - 1 and kbj:
            p["keyboard"] = kbj
        if i == len(chunks) - 1 and att:
            p["attachment"] = att
        _send_once(vk, p)


def pl(data):
    return json.dumps(data, ensure_ascii=False)


# ---------------------------------------------------------------- картинки

def _vk_save_photo(vk, upload_url, photo_path, fname):
    with open(photo_path, "rb") as f:
        r = requests.post(upload_url,
                          files={"photo": (fname, f)},
                          timeout=60)
    data = r.json()
    if not data.get("photo"):
        raise RuntimeError("пустой photo: %s" % str(data)[:200])
    saved = vk.photos.saveMessagesPhoto(photo=data["photo"],
                                        server=data["server"],
                                        hash=data["hash"])
    if saved:
        p = saved[0]
        return "photo%s_%s" % (p["owner_id"], p["id"])
    raise RuntimeError("saveMessagesPhoto пустой ответ")


def upload_photo_vk(vk, png_path):
    errors = []
    jpg_created = None
    for attempt in range(3):
        if attempt:
            time.sleep(2)
        try:
            from vk_api import VkUpload
            res = VkUpload(vk).photo_messages(png_path)
            if res:
                p = res[0]
                return "photo%s_%s" % (p["owner_id"], p["id"]), None
            errors.append("поп.%d VkUpload пуст" % (attempt + 1))
        except Exception as e:
            errors.append("поп.%d VkUpload: %s" % (attempt + 1, e))
        try:
            up = vk.photos.getMessagesUploadServer(group_id=GROUP_ID)
            send_path = png_path
            fname = "card.png"
            if attempt >= 1 and PIL_OK:
                jpg = png_path.rsplit(".", 1)[0] + "_%d.jpg" % attempt
                Image.open(png_path).convert("RGB").save(jpg, "JPEG", quality=90)
                jpg_created = jpg
                send_path = jpg
                fname = "card.jpg"
            att = _vk_save_photo(vk, up["upload_url"], send_path, fname)
            if jpg_created and os.path.exists(jpg_created):
                try:
                    os.remove(jpg_created)
                except Exception:
                    pass
            return att, None
        except Exception as e:
            errors.append("поп.%d ручной: %s" % (attempt + 1, e))
    if jpg_created and os.path.exists(jpg_created):
        try:
            os.remove(jpg_created)
        except Exception:
            pass
    return None, " | ".join(errors)


def _load_font(size, bold=False, italic=False):
    if bold:
        names = ["arialbd.ttf", "DejaVuSans-Bold.ttf"]
    elif italic:
        names = ["ariali.ttf", "DejaVuSans-Oblique.ttf", "arial.ttf"]
    else:
        names = ["arial.ttf", "DejaVuSans.ttf"]
    for n in names:
        try:
            return ImageFont.truetype(os.path.join(os.path.dirname(os.path.abspath(__file__)), n), size)
        except Exception:
            continue
    return ImageFont.load_default()


def render_card_png(card):
    if not PIL_OK:
        return None
    try:
        title = str(card.get("title", "Шпаргалка"))
        body = get_card_text(card)
        if not body:
            lines = []
            for i, q in enumerate(get_card_questions(card), 1):
                lines.append("%d. %s" % (i, str(q.get("q", q.get("question", "")))[:200]))
            body = "\n".join(lines)
#         FOOTER = "Шпаргалка = ключ к тесту: все ответы — из этих строк!"

        W = 900
        MARGIN = 55
        FRAME = 14
        GOLD = (232, 183, 61)
        DARK = (27, 32, 43)
        WHITE = (243, 243, 243)
        GRAY = (148, 153, 164)
        f_title = _load_font(42, bold=True)
        f_body = _load_font(27)
        f_num = _load_font(27, bold=True)
        f_foot = _load_font(21, italic=True)

        def wrap(t, font, maxw):
            out = []
            for raw in str(t).splitlines():
                if not raw.strip():
                    out.append("")
                    continue
                cur = ""
                for word in raw.split(" "):
                    test = (cur + " " + word).strip()
                    if font.getlength(test) <= maxw or not cur:
                        cur = test
                    else:
                        out.append(cur)
                        cur = word
                out.append(cur)
            return out

        ITEM_RE = re.compile(r"^(\d{1,2})[.)]\s*(.*)$")
        items = []
        for raw in body.splitlines():
            raw = raw.strip()
            if not raw:
                continue
            m = ITEM_RE.match(raw)
            if m:
                items.append((m.group(1), m.group(2)))
            else:
                items.append((None, raw))

        maxw = W - 2 * MARGIN
        NUM_GAP = 48
        textw = maxw - NUM_GAP
        rendered = [(num, wrap(txt, f_body, textw)) for num, txt in items]
        tlines = wrap(title, f_title, maxw)

        title_h = len(tlines) * 52
        items_h = sum(len(lines) * 37 + 16 for _, lines in rendered)
        H = FRAME + 44 + title_h + 56 + items_h + 110
        img = Image.new("RGB", (W, H), DARK)
        d = ImageDraw.Draw(img)
        d.rectangle([FRAME, FRAME, W - FRAME - 1, H - FRAME - 1],
                    outline=GOLD, width=6)
        y = FRAME + 44
        for tln in tlines:
            d.text((MARGIN, y), tln, font=f_title, fill=GOLD)
            y += 52
        y += 26
        d.line([MARGIN, y, W - MARGIN, y], fill=(120, 126, 138), width=2)
        y += 38
        for num, lines in rendered:
            if num is not None:
                d.text((MARGIN, y), num + ".", font=f_num, fill=GOLD)
            for li, ln in enumerate(lines):
                x = MARGIN + (NUM_GAP if (num is not None or li > 0) else 0)
                d.text((x, y), ln, font=f_body, fill=WHITE)
                y += 37
            y += 16
#         d.text((MARGIN, H - FRAME - 52), FOOTER, font=f_foot, fill=GRAY)
        path = os.path.join(BASE_DIR, "card_tmp_%s.png" % str(card.get("id", "x")))
        img.save(path, "PNG")
        return path
    except Exception:
        log_error("render_card_png error:\n" + traceback.format_exc())
        return None


def content_key(card):
    raw = "%s|%s|%s" % (
        card.get("id", ""),
        card.get("title", ""),
        get_card_text(card)
    )
    digest = hashlib.md5(raw.encode("utf-8")).hexdigest()[:12]
    return "%s:%s" % (card.get("id", ""), digest)


def get_photo_attachment(vk, card):
    key = content_key(card)
    with LOCK:
        att = PHOTO_CACHE.get(key)
    if att:
        return att, None
    png = render_card_png(card)
    if not png:
        return None, None
    att, err = upload_photo_vk(vk, png)
    try:
        os.remove(png)
    except Exception:
        pass
    if att:
        with LOCK:
            PHOTO_CACHE[key] = att
        save_json(PHOTO_CACHE_FILE, PHOTO_CACHE)
        print("УСПЕХ: картинка загружена и закеширована (%s)" % card.get("id", ""))
        return att, None
    return None, err


# ---------------------------------------------------------------- экраны

EPOCHS_LIST = [
    "Древняя Русь (IX–XIII вв.)",
    "Московское государство (XIV–XVII вв.)",
    "Российская империя в XVIII в.",
    "Российская империя в XIX — нач. XX в."
]

def get_sec_epoch(sec, idx):
    t = sec.get("title", "").lower()
    if idx == 0 or "древн" in t or "раздроблен" in t:
        return EPOCHS_LIST[0]
    if "петр" in t or "пётр" in t or "переворот" in t or "екатерин" in t or "павл" in t or "xviii" in t:
        return EPOCHS_LIST[2]
    if "xix" in t or "александр" in t or "никола" in t or "1914" in t:
        return EPOCHS_LIST[3]
    return EPOCHS_LIST[1]

def menu_kb():
    rows = []
    sh=["Древняя Русь IX–XIII вв.","Московское гос-во XIV–XVII","Российская империя XVIII в.","Империя XIX — нач. XX в."]
    rows.append([(sh[0],"primary",pl({"cmd":"epoch","e":0})),(sh[1],"primary",pl({"cmd":"epoch","e":1}))])
    rows.append([(sh[2],"primary",pl({"cmd":"epoch","e":2})),(sh[3],"primary",pl({"cmd":"epoch","e":3}))])
    rows.append([("Статистика","secondary",pl({"cmd":"stats"})),("Повторение","positive",pl({"cmd":"review"}))])
    rows.append([("👥 Урок за друга","positive",pl({"cmd":"ref"}))])
    rows.append([("👨‍🏫 Записаться на занятие","primary",pl({"cmd":"l"}))])
    return kb_press(rows)

def show_menu(vk, uid):
    send_msg(vk, uid,
             "📚 Курс истории России (6–9 классы)." + chr(10) + "Выбери эпоху или напиши название раздела:",
             kb=menu_kb())

def show_epoch(vk, uid, ep_idx):
    if not (0 <= ep_idx < len(EPOCHS_LIST)):
        return show_menu(vk, uid)
    ep_title = EPOCHS_LIST[ep_idx]
    secs = get_sections()
    rows = []
    for si, sec in enumerate(secs):
        if get_sec_epoch(sec, si) == ep_title:
            rows.append([(btrim(short_label(sec.get("title", "")), 38),
                          "primary", pl({"cmd": "sec", "s": si}))])
    if not rows:
        send_msg(vk, uid, "⏳ Разделы этой эпохи скоро появятся!", kb=menu_kb())
        return
    rows.append([("⬅ Эпохи", "secondary", pl({"cmd": "menu"}))])
    send_msg(vk, uid, "🏛 Эпоха: %s" % ep_title + chr(10) + "Выбери раздел:", kb=kb_press(rows))

def show_cards(vk, uid, sec_idx):
    secs = get_sections()
    if not (0 <= sec_idx < len(secs)):
        return
    sec = secs[sec_idx]
    cards = sec.get("cards", [])
    USER_STATES[uid] = {"screen": "sec_cards", "sec": sec_idx}
    msg_lines = ["📖 Раздел: %s\nВыбери карточку:\n" % sec.get("title", "")]
    rows = []
    row = []
    for idx, card in enumerate(cards, 1):
        msg_lines.append("%d. %s" % (idx, card.get("title", "")))
        row.append((str(idx), "primary", pl({"cmd": "card", "s": sec_idx, "c": card.get("id", "")})))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    ep_name = get_sec_epoch(sec, sec_idx)
    ep_i = EPOCHS_LIST.index(ep_name) if ep_name in EPOCHS_LIST else 0
    rows.append([("⬅ Разделы", "secondary", pl({"cmd": "epoch", "e": ep_i})),
                 ("Тест раздела", "positive", pl({"cmd": "test", "s": sec_idx}))])
    send_msg(vk, uid, "\n".join(msg_lines), kb=kb_press(rows))


def fmt_question(q):
    return str(q.get("q", q.get("question", "")))


def fmt_explanation(q):
    return str(q.get("hint", q.get("explain", q.get("explanation", ""))) or "")


def start_test(vk, uid, sec_idx):
    secs = get_sections()
    if not (0 <= sec_idx < len(secs)):
        return
    qs = []
    for card in secs[sec_idx].get("cards", []):
        for qi, q in enumerate(get_card_questions(card)):
            qs.append((sec_idx, card.get("id", ""), qi, q))
    random.shuffle(qs)
    qs = qs[:10]
    if not qs:
        send_msg(vk, uid, "В этом разделе пока нет вопросов.")
        return
    USER_STATES[uid] = {"screen": "test", "qs": qs, "idx": 0, "correct": 0, "sec": sec_idx, "is_review": False}
    send_test_q(vk, uid)


def send_test_q(vk, uid):
    st = USER_STATES.get(uid)
    if not st:
        return show_menu(vk, uid)
    qs = st["qs"]
    if st["idx"] >= len(qs):
        return finish_test(vk, uid)
    s, c, qi, q = qs[st["idx"]]
    total = len(qs)
    head = "❓ Вопрос %d из %d\n\n" % (st["idx"] + 1, total)
    body = fmt_question(q)

    qtype = str(q.get("type", "choice")).lower()

    if qtype in ("true_false", "vf", "truefalse", "tf") or "answer_bool" in q:
        if "correct" in q:
            base_truth = (int(q["correct"]) == 0)
        else:
            val = q.get("answer", q.get("answer_bool"))
            base_truth = (str(val).lower() in ("true", "да", "верно", "1", "yes") if not isinstance(val, bool) else val)
        alt = str(q.get("alt", "")).strip()
        if alt and random.choice([True, False]):
            body = alt
            truth = not base_truth
        else:
            truth = base_truth
        st["cur_truth"] = truth
        st["cur_kind"] = "vf"
        st["cur_ref"] = "%d:%s:%d" % (s, c, qi)
        rows = [
            [("Верно", "positive", pl({"cmd": "ans", "v": "верно"})),
             ("Неверно", "negative", pl({"cmd": "ans", "v": "неверно"}))],
            [("⬅ Меню", "secondary", pl({"cmd": "menu"}))]
        ]
        send_msg(vk, uid, head + body, kb=kb_press(rows))
        return

    if qtype == "sequence":
        items = list(q.get("items", []) or [])
        correct_order = list(q.get("correct_order", items) or [])
        shuffled = list(items)
        if len(shuffled) > 1:
            for _ in range(5):
                random.shuffle(shuffled)
                if shuffled != correct_order:
                    break
        st["cur_kind"] = "sequence"
        st["cur_shuffled"] = shuffled
        st["cur_correct_order"] = correct_order
        st["cur_ref"] = "%d:%s:%d" % (s, c, qi)

        lines = [head + body + "\n"]
        for idx_item, item_txt in enumerate(shuffled, 1):
            lines.append("%d. %s" % (idx_item, item_txt))
        lines.append("\n✍ Напиши последовательность цифр (например: 2143):")
        rows = [[("⬅ Меню", "secondary", pl({"cmd": "menu"}))]]
        send_msg(vk, uid, "\n".join(lines), kb=kb_press(rows))
        return

    opts = q.get("options", q.get("choices", [])) or []
    if not opts:
        st["cur_kind"] = "open"
        st["cur_truth"] = q.get("answer", q.get("correct", ""))
        st["cur_ref"] = "%d:%s:%d" % (s, c, qi)
        rows = [[("⬅ Меню", "secondary", pl({"cmd": "menu"}))]]
        send_msg(vk, uid, head + body + "\n\n✍ Напиши ответ текстом.", kb=kb_press(rows))
        return

    correct = q.get("correct", q.get("answer", 0))
    try:
        correct_idx = int(correct)
    except Exception:
        correct_idx = None
    labels = [str(o.get("text", o)) if isinstance(o, dict) else str(o) for o in opts]
    order = list(range(len(labels)))
    random.shuffle(order)
    st["cur_order"] = order
    st["cur_correct_idx"] = correct_idx
    st["cur_labels"] = labels
    st["cur_kind"] = "choice"
    st["cur_ref"] = "%d:%s:%d" % (s, c, qi)

    lines = [head + body + chr(10)]
    rows = []
    row = []
    for pos, oi in enumerate(order):
        num = pos + 1
        lines.append("%d. %s" % (num, labels[oi]))
        row.append((str(num), "secondary", pl({"cmd": "ans", "i": oi})))
        if len(row) == 4:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([("⬅ Меню", "secondary", pl({"cmd": "menu"}))])
    send_msg(vk, uid, chr(10).join(lines), kb=kb_press(rows))


def answer_feedback(vk, uid, ok, q, extra_msg="", st=None):
    expl = fmt_explanation(q)
    if ok:
        txt = "✅ Верно!"
    else:
        txt = "❌ Неверно."
    if extra_msg:
        txt += "\n" + extra_msg
    if False:
        txt += "\n💡 " + expl
    if ok:
        add_bonuses(uid, BONUS_PER_CORRECT)
        txt += "\n➕ +%d бонусов" % BONUS_PER_CORRECT
    from funnel import on_answer
    txt += on_answer(vk, uid, ok, st or {}, get_progress, save_users, send_msg, BONUS_GOAL)
    send_msg(vk, uid, txt)


def finish_test(vk, uid):
    st = USER_STATES.get(uid)
    n = st.get("correct", 0) if st else 0
    total = len(st.get("qs", [])) if st else 0
    USER_STATES[uid] = None
    send_msg(vk, uid,
             "🏁 Тест завершён!\nВерно: %d из %d\n\nНабрано бонусов можно посмотреть командой «Статистика»." % (n, total),
             kb=menu_kb())


def process_test(vk, uid, text, payload):
    st = USER_STATES.get(uid)
    if not st or not st.get("qs"):
        return show_menu(vk, uid)
    qs = st["qs"]
    if st["idx"] >= len(qs):
        return finish_test(vk, uid)
    s, c, qi, q = qs[st["idx"]]

    ok = False
    extra_msg = ""
    kind = st.get("cur_kind")

    if kind == "vf":
        v = (text or "").strip().lower()
        if payload and "v" in payload:
            v = payload["v"]
        said = v in ("да", "верно", "true", "1")
        ok = (said == bool(st.get("cur_truth")))
        if not ok:
            right_word = "Верно" if st.get("cur_truth") else "Неверно"
            extra_msg = "Правильный ответ: %s." % right_word

    elif kind == "sequence":
        digits = re.findall(r"\d", str(text or ""))
        shuffled = st.get("cur_shuffled", [])
        correct_order = st.get("cur_correct_order", [])
        if len(digits) != len(shuffled):
            send_msg(vk, uid, "⚠️ Нужно ввести ровно %d цифр (например: 2134)." % len(shuffled))
            return
        try:
            user_seq = [shuffled[int(d) - 1] for d in digits if 1 <= int(d) <= len(shuffled)]
        except Exception:
            user_seq = []
        if len(user_seq) != len(shuffled) or len(set(digits)) != len(shuffled):
            send_msg(vk, uid, "⚠️ Используй каждую цифру от 1 до %d по одному разу." % len(shuffled))
            return
        ok = (user_seq == correct_order)
        if not ok:
            right_digits = "".join(str(shuffled.index(item) + 1) for item in correct_order)
            extra_msg = "Правильная последовательность: %s" % right_digits

    elif kind == "choice":
        idx = None
        if payload and "i" in payload:
            idx = payload["i"]
        else:
            raw_t = (text or "").strip()
            order = st.get("cur_order", [])
            if raw_t.isdigit() and 1 <= int(raw_t) <= len(order):
                idx = order[int(raw_t) - 1]
            else:
                for pos, oi in enumerate(order):
                    if norm_text(st["cur_labels"][oi]) and raw_t and norm_text(raw_t).startswith(norm_text(st["cur_labels"][oi])[:10]):
                        idx = oi
                        break
        c_idx = st.get("cur_correct_idx")
        ok = (idx is not None and c_idx is not None and idx == c_idx)
        if not ok and c_idx is not None and 0 <= c_idx < len(st.get("cur_labels", [])):
            extra_msg = "Правильный ответ: %s" % st["cur_labels"][c_idx]

    else:
        truth = str(st.get("cur_truth", "")).strip().lower()
        ok = bool(truth and norm_text(text) and (truth in norm_text(text) or norm_text(text) in truth))
        if not ok and truth:
            extra_msg = "Правильный ответ: %s" % st.get("cur_truth", "")

    add_answer(uid, ok)
    ref = st.get("cur_ref", "")
    if not ok:
        add_mistake(uid, ref)
    else:
        st["correct"] = st.get("correct", 0) + 1
        if st.get("is_review"):
            remove_mistake(uid, ref)

    answer_feedback(vk, uid, ok, q, extra_msg=extra_msg, st=st)
    st["idx"] = st.get("idx", 0) + 1
    save_users()
    send_test_q(vk, uid)


def send_cheatsheet(vk, uid, card):
    text = str(card.get("summary", "") or "").strip() or get_card_text(card) or "Карточка «%s»" % card.get("title", "")
    sec_idx = find_section_index_by_card(card)
    st = {"screen": "cheatsheet", "sec": sec_idx, "card": card.get("id", "")}
    USER_STATES[uid] = st
    if content_key(card) not in PHOTO_CACHE:
        send_msg(vk, uid, "⏳ Карточка формируется, подождите 5–6 секунд...")
    att, err = get_photo_attachment(vk, card)
    msg = "📖 %s\n\n%s" % (card.get("title", ""), text)
    if att:
        send_msg(vk, uid, msg, att=att, kb=card_kb(card, sec_idx))
    else:
        tail = ""
        if err:
            tail = "\n\n⚠️ Картинка не загрузилась. Причина: %s" % err
        send_msg(vk, uid, msg + tail, kb=card_kb(card, sec_idx))
    log_event(uid, "cheatsheet", card.get("id", ""))


def find_section_index_by_card(card):
    cid = str(card.get("id", ""))
    for si, sec in enumerate(get_sections()):
        for c in sec.get("cards", []):
            if str(c.get("id", "")) == cid:
                return si
    return card.get("section_id", 0)


def card_kb(card, sec_idx=None):
    if sec_idx is None:
        sec_idx = find_section_index_by_card(card)
    rows = [[("▶ Тест по карточке", "positive",
              pl({"cmd": "testcard", "s": sec_idx, "c": card.get("id", "")}))],
            [("⬅ К списку карточек", "secondary",
              pl({"cmd": "sec", "s": sec_idx}))],
            [("⬅ Меню", "secondary", pl({"cmd": "menu"}))]]
    return kb_press(rows)


def stats_text(uid):
    rec = get_progress(uid)
    answered = int(rec.get("answered", 0))
    correct = int(rec.get("correct", 0))
    pct = int(round(100.0 * correct / answered)) if answered else 0
    mistakes = rec.get("mistakes", {}) or {}
    return ("📊 Твоя статистика\n"
            "Бонусы: %d (цель %d)\n"
            "Отвечено: %d, верно: %d (%d%%)\n"
            "Ошибок в копилку повторения: %d" % (rec.get("bonuses", 0), BONUS_GOAL,
                                                 answered, correct, pct, len(mistakes)))


def review_start(vk, uid):
    rec = get_progress(uid)
    refs = list(rec.get("mistakes", {}).keys())
    if not refs:
        send_msg(vk, uid, "Отлично — копилка ошибок пуста! Пройди тест в любом разделе.", kb=menu_kb())
        return
    random.shuffle(refs)
    qs = []
    for ref in refs[:10]:
        q = get_q_by_ref(ref)
        if q:
            s, c, qi = ref.split(":")
            qs.append((int(s), c, int(qi), q))
    if not qs:
        send_msg(vk, uid, "В копилке ошибок пока нет доступных вопросов.", kb=menu_kb())
        return
    USER_STATES[uid] = {"screen": "test", "qs": qs, "idx": 0, "correct": 0, "sec": None, "is_review": True}
    send_msg(vk, uid, "🔁 Повторение ошибок — %d вопросов. Поехали!" % len(qs))
    send_test_q(vk, uid)


# ---------------------------------------------------------------- маршрутизация

def find_exact_card(text):
    t = norm_text(text)
    if not t:
        return None, None
    for si, sec in enumerate(get_sections()):
        for card in sec.get("cards", []):
            if norm_text(card.get("title", "")) == t:
                return si, card
    return None, None


def find_section_prefix(text):
    t = norm_text(text)
    if not t:
        return None
    for si, sec in enumerate(get_sections()):
        st = norm_text(sec.get("title", ""))
        if st and (t == st or st.startswith(t)):
            return si
    for si, sec in enumerate(get_sections()):
        st = norm_text(sec.get("title", ""))
        if st and t.startswith(st):
            return si
    return None


def find_card_prefix(text):
    t = norm_text(text)
    if not t:
        return None, None
    for si, sec in enumerate(get_sections()):
        for card in sec.get("cards", []):
            ct = norm_text(card.get("title", ""))
            if ct and (t == ct or ct.startswith(t)):
                return si, card
    return None, None


def handle_payload(vk, uid, payload):
    cmd = payload.get("cmd")
    if cmd == "menu":
        USER_STATES[uid] = None
        show_menu(vk, uid)
        return True
    if cmd == "stats":
        send_msg(vk, uid, stats_text(uid), kb=menu_kb())
        return True
    if cmd == "review":
        review_start(vk, uid)
        return True
    if cmd == "ref":
        from funnel import show_referral
        show_referral(vk, uid, get_progress, send_msg, menu_kb)
        return True
    if cmd == "epoch":
        USER_STATES[uid] = None
        show_epoch(vk, uid, int(payload.get("e", 0)))
        return True
    if cmd == "sec":
        USER_STATES[uid] = None
        show_cards(vk, uid, int(payload.get("s", 0)))
        return True
    if cmd == "card":
        card = find_card(int(payload.get("s", 0)), payload.get("c", ""))
        if card:
            send_cheatsheet(vk, uid, card)
        return True
    if cmd == "test":
        USER_STATES[uid] = None
        start_test(vk, uid, int(payload.get("s", 0)))
        return True
    if cmd == "testcard":
        card = find_card(int(payload.get("s", 0)), payload.get("c", ""))
        if card:
            secs = get_sections()
            si = None
            for i, sec in enumerate(secs):
                if card in sec.get("cards", []):
                    si = i
                    break
            qs = [(si, card.get("id", ""), qi, q)
                  for qi, q in enumerate(get_card_questions(card))]
            random.shuffle(qs)
            USER_STATES[uid] = {"screen": "test", "qs": qs, "idx": 0, "correct": 0, "sec": si, "is_review": False}
            send_test_q(vk, uid)
        return True
    if cmd == "ans":
        st = USER_STATES.get(uid)
        if st and st.get("screen") == "test":
            process_test(vk, uid, None, payload)
        return True
    return False


def process_message(vk, uid, text):
    text = (text or "").strip()
    low = text.lower()

    st = USER_STATES.get(uid)
    if st and st.get("screen") == "sec_cards" and text.isdigit():
        secs = get_sections()
        si = st.get("sec", 0)
        if 0 <= si < len(secs):
            cards = secs[si].get("cards", [])
            num = int(text)
            if 1 <= num <= len(cards):
                return send_cheatsheet(vk, uid, cards[num - 1])
    if st and st.get("screen") == "test":
        if low in ("меню", "стоп", "выход", "стоп тест", "⬅ меню"):
            USER_STATES[uid] = None
            return show_menu(vk, uid)
        kind = st.get("cur_kind")
        if kind == "vf" and low in ("да", "верно", "нет", "неверно"):
            return process_test(vk, uid, low, None)
        if kind in ("sequence", "open"):
            return process_test(vk, uid, text, None)
        if kind == "choice":
            return process_test(vk, uid, text, None)

    if low in ("начать", "старт", "start", "меню", "привет", "начать заново", "⬅ меню"):
        USER_STATES[uid] = None
        return show_menu(vk, uid)
    if low == "статистика":
        return send_msg(vk, uid, stats_text(uid), kb=menu_kb())
    if "урок за друга" in low or "пригласить" in low:
        from funnel import show_referral
        return show_referral(vk, uid, get_progress, send_msg, menu_kb)
    if low in ("повторение", "ошибки"):
        return review_start(vk, uid)
    from lead import run_lead
    if run_lead(vk,uid,low,text,get_progress,save_users,send_msg,menu_kb,kb_press,pl): return
    si, card = find_exact_card(text)
    if card:
        return send_cheatsheet(vk, uid, card)

    si = find_section_prefix(text)
    if si is not None:
        return show_cards(vk, uid, si)

    si, card = find_card_prefix(text)
    if card:
        return send_cheatsheet(vk, uid, card)

    send_msg(vk, uid, "Не понял команду. Напиши название раздела или карточки — или нажми кнопку 🙂",
             kb=menu_kb())


def handle_message(vk, event):
    uid = None
    try:
        msg = event.object.get("message", {})
        uid = msg.get("from_id")
        if not uid or uid < 0:
            return
        text = msg.get("text", "")
        payload_raw = None
        extra = msg.get("payload")
        if extra:
            try:
                payload_raw = json.loads(extra)
            except Exception:
                payload_raw = None
        log_event(uid, "message", text[:200])
        from funnel import on_start
        on_start(vk, uid, msg, get_progress, save_users, send_msg, menu_kb)

        if payload_raw and handle_payload(vk, uid, payload_raw):
            return
        process_message(vk, uid, text)
    except Exception:
        log_error("handle_message error:\n" + traceback.format_exc())
        if uid:
            try:
                send_msg(vk, uid, "Ой, ошибка обработки — попробуй ещё раз 🙃")
            except Exception:
                pass


def main():
    if not VK_TOKEN:
        print("❌ ОШИБКА: токен не найден. Проверь файл config.json в папке бота.")
        return
    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()
    longpoll = VkBotLongPoll(vk_session, GROUP_ID)

    secs = get_sections()
    total_cards = sum(len(s.get("cards", [])) for s in secs)
    total_q = sum(len(c.get("questions", []) or []) for s in secs for c in s.get("cards", []))
    vf_n = sum(1 for s in secs for c in s.get("cards", [])
               for q in (c.get("questions", []) or [])
               if str(q.get("type", "")).lower() in ("true_false", "vf", "truefalse", "tf"))
    seq_n = sum(1 for s in secs for c in s.get("cards", [])
                for q in (c.get("questions", []) or [])
                if str(q.get("type", "")).lower() == "sequence")

    print("=" * 60)
    print("ВЕРСИЯ %s | Картинки: %s" % (BOT_VERSION, "вкл" if PIL_OK else "выкл (нет PIL)"))
    print("Верно/Неверно: %d | Последовательность: %d" % (vf_n, seq_n))
    print("✅ Запущен! Разделов: %d, карточек: %d, вопросов: %d." % (len(secs), total_cards, total_q))
    print("Жду сообщения... (Ctrl+C — остановить)")
    print("=" * 60)

    while True:
        try:
            longpoll = VkBotLongPoll(vk_session, GROUP_ID)
            for event in longpoll.listen():
                if event.type == VkBotEventType.MESSAGE_NEW:
                    threading.Thread(target=handle_message, args=(vk, event), daemon=True).start()
        except KeyboardInterrupt:
            print("\nБот остановлен пользователем.")
            break
        except Exception as e:
            log_error("main loop error: %s" % e)
            time.sleep(3)


if __name__ == "__main__":
    main()
