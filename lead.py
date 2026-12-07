from datetime import datetime
def run_lead(vk,uid,low,text,gp,su,sm,mk,kp,pl):
 r=gp(uid); ts=int(datetime.now().timestamp())
 if "записаться" in low:
  if ts-int(r.get("last_lead",0))<86400: sm(vk,uid,"✅ Заявка уже отправлена!",kb=mk()); return 1
  kb=kp([[("9 класс (ОГЭ / устный)","primary",pl({"cmd":"l"}))],[("10-11 класс (ЕГЭ)","primary",pl({"cmd":"l"}))],[("⬅ Меню","secondary",pl({"cmd":"menu"}))]])
  sm(vk,uid,"👨‍🏫 Выбери свой класс:",kb=kb); return 1
 if "класс" in low:
  r["last_lead"]=ts; su()
  msg=("📩 Заявка! [id%s"+chr(124)+"Ученик] — %s (решено: %s)")%(uid,text,r.get("answered",0))
  open("leads.csv","a",encoding="utf-8").write(str(datetime.now())+";id"+str(uid)+";"+text+"\n")
  try: sm(vk,1113042749,msg)
  except Exception as e: print("ERR:",e)
  sm(vk,uid,"✅ Заявка принята! Преподаватель скоро напишет тебе сам.",kb=mk()); return 1
