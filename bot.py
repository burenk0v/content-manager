import asyncio, logging, os
from pathlib import Path
from aiogram import Bot, Dispatcher, F
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, BaseFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import Message, CallbackQuery
from aiogram.utils.keyboard import InlineKeyboardBuilder
from openai import AsyncOpenAI
from anthropic import AsyncAnthropic
from tinydb import TinyDB, Query

logging.basicConfig(level=logging.INFO)
BOT_TOKEN=os.environ["BOT_TOKEN"]
DATA=Path(os.getenv("DATA_DIR","/var/lib/content-manager")); DATA.mkdir(parents=True,exist_ok=True)
DB=TinyDB(DATA/"db.json",ensure_ascii=False); S=DB.table("settings"); T=DB.table("topics"); P=DB.table("posts"); Q=Query()
def escape_md(value):
 return ''.join('\\'+ch if ch in '_*`[\\' else ch for ch in str(value))
def escape_md_code(value):
 return str(value).replace(chr(92),chr(92)*2).replace(chr(96),chr(92)+chr(96))
def get(k,d=""):
 r=S.get(Q.key==k); return r["value"] if r else d
def setv(k,v): S.upsert({"key":k,"value":v},Q.key==k)
for k,v in {"provider":"openai","base_url":"","api_key":"","model":"","system_message":"You are a professional content writer. Create engaging, accurate posts for a Telegram channel.","channel_id":""}.items():
 if S.get(Q.key==k) is None:setv(k,v)
class Auth(BaseFilter):
 async def __call__(self,e):
  user=getattr(e,"from_user",None)
  chat=getattr(e,"chat",None) or getattr(getattr(e,"message",None),"chat",None)
  return bool(user and chat and chat.type=="private")
class Form(StatesGroup):
 base=State(); key=State(); model=State(); system=State(); channel=State(); topic=State()

MODEL_CACHE=[]
dp=Dispatcher(storage=MemoryStorage()); dp.message.filter(Auth()); dp.callback_query.filter(Auth())
def kb():
 b=InlineKeyboardBuilder(); b.button(text="Settings",callback_data="settings"); b.button(text="Topics",callback_data="topics"); b.button(text="Generate",callback_data="generate"); b.adjust(2,1); return b.as_markup()
def settings_kb():
 b=InlineKeyboardBuilder()
 b.button(text="Provider: "+("Anthropic" if get("provider")=="anthropic" else "OpenAI-compatible"),callback_data="provider:toggle")
 b.button(text="Base URL",callback_data="cfg:base")
 b.button(text="API Token",callback_data="cfg:key")
 b.button(text="Select Model",callback_data="cfg:model")
 b.button(text="System Message",callback_data="cfg:system")
 b.button(text="Publishing Channel",callback_data="cfg:channel")
 b.button(text="Test LLM connection",callback_data="test_llm")
 b.button(text="Back to main menu",callback_data="home")
 b.adjust(1,2,2,1,1,1,1)
 return b.as_markup()
async def settings_text():
 token=get("api_key"); mask=(token[:3]+"••••"+token[-3:]) if len(token)>8 else ("set" if token else "not set")
 system="default" if get("system_message")=="You are a professional content writer. Create engaging, accurate posts for a Telegram channel." else ("custom" if get("system_message") else "not set")
 return f"*Settings*\nBase URL: `{escape_md_code(get('base_url') or 'not set')}`\nAPI token: `{mask}`\nModel: `{escape_md_code(get('model') or 'not set')}`\nSystem Message: `{system}`\nChannel: `{escape_md_code(get('channel_id') or 'not set')}`\n\nChoose a setting to change or test the LLM connection."
async def ask(m,state_context,new_state,prompt): await state_context.set_state(new_state); await m.answer(prompt+"\nSend /cancel to abort.")
async def save(m,state_context,key,label):
 val=(m.text or "").strip()
 if not val: await m.answer("Empty value. Try again or /cancel."); return
 setv(key,val)
 await state_context.clear()
 if key=="api_key":
  try: await m.delete()
  except Exception: pass
 if key=="topic":
  await m.answer(label+" saved.")
 else:
  await m.answer(label+" saved.")
  await m.answer(await settings_text(),reply_markup=settings_kb())
@dp.message(Command("start","help"))
async def start(m): await m.answer("*Content Manager* — Telegram-only AI content assistant.\n\nConfigure LLM: tap Settings or use /settings. Add topics: /topic_add. Set channel: /set_channel. Publish a message by replying to it with /publish.",reply_markup=kb())
@dp.message(Command("cancel"))
async def cancel(m,state: FSMContext): await state.clear(); await m.answer("Cancelled.")
@dp.message(Command("settings"))
async def settings(m): await m.answer(await settings_text(),reply_markup=settings_kb())
@dp.callback_query(F.data=="home")
async def cbhome(c):
 await c.message.edit_text("*Content Manager* — Telegram-only AI content assistant.\n\nConfigure LLM: tap Settings or use /settings. Add topics: /topic_add. Set channel: /set_channel. Publish a message by replying to it with /publish.",reply_markup=kb())
 await c.answer()

@dp.callback_query(F.data=="settings")
async def cbsettings(c): await c.message.answer(await settings_text(),reply_markup=settings_kb()); await c.answer()
@dp.callback_query(F.data=="provider:toggle")
async def toggle_provider(c):
 global MODEL_CACHE
 MODEL_CACHE=[]
 setv("provider","anthropic" if get("provider")!="anthropic" else "openai")
 await c.message.edit_text(await settings_text(),reply_markup=settings_kb())
 await c.answer("Provider changed.")

@dp.callback_query(F.data.startswith("cfg:"))
async def configure_setting(c,state: FSMContext):
 key=c.data.split(":",1)[1]
 options={
  "base":(Form.base,"Send the API Base URL for the selected provider (e.g. https://api.example.com/v1)."),
  "key":(Form.key,"Send the API token in your next message. The message will be deleted where possible."),
  "model":(Form.model,"Send the model name exactly as required by your provider."),
  "system":(Form.system,"Send the complete System/Developer Message. You can include multiple paragraphs."),
  "channel":(Form.channel,"Send channel @username or numeric chat ID. The bot must be a channel administrator.")
 }
 if key=="model":
  await show_models(c)
  return
 if key not in options:
  await c.answer("Unknown setting.",show_alert=True); return
 next_state,prompt=options[key]
 await state.set_state(next_state)
 await c.message.answer(prompt+"\nSend /cancel to abort.")
 await c.answer()
@dp.message(Command("set_base_url"))
async def base(m,state: FSMContext): await ask(m,state,Form.base,"Send the API Base URL for the selected provider (e.g. https://api.example.com/v1).")
@dp.message(Form.base)
async def base_save(m,state: FSMContext): await save(m,state,"base_url","Base URL")
@dp.message(Command("set_api_key"))
async def key(m,state: FSMContext): await ask(m,state,Form.key,"Send API token in your next message.")
@dp.message(Form.key)
async def key_save(m,state: FSMContext): await save(m,state,"api_key","API token")
@dp.message(Command("set_model"))
async def model(m,state: FSMContext):
 parts=(m.text or "").split(maxsplit=1)
 if len(parts)==2 and parts[1].strip():
  setv("model",parts[1].strip())
  await state.clear()
  await m.answer("Model saved.\\n\\n"+await settings_text(),reply_markup=settings_kb())
 else:
  await ask(m,state,Form.model,"Send model name, or use /set_model MODEL_ID.")
@dp.message(Form.model)
async def model_save(m,state: FSMContext): await save(m,state,"model","Model")
@dp.message(Command("set_system_message"))
async def system(m,state: FSMContext): await ask(m,state,Form.system,"Send the complete System/Developer Message.")
@dp.message(Form.system)
async def system_save(m,state: FSMContext): await save(m,state,"system_message","System Message")
@dp.message(Command("set_channel"))
async def channel(m,state: FSMContext): await ask(m,state,Form.channel,"Send channel @username or numeric chat ID. Bot must be a channel administrator.")
@dp.message(Form.channel)
async def channel_save(m,state: FSMContext): await save(m,state,"channel_id","Channel")
@dp.message(Command("topic_add"))
async def topic_add(m,state: FSMContext): await ask(m,state,Form.topic,"Send topic for AI generation.")
@dp.message(Form.topic)
async def topic_save(m,state: FSMContext):
 name=(m.text or "").strip()
 if not name: await m.answer("Topic cannot be empty."); return
 i=T.insert({"name":name}); await state.clear(); await m.answer(f"Added topic #{i}: {escape_md(name)}")
async def list_topics(m):
 items=T.all()
 if not items: await m.answer("No topics yet. Use /topic_add."); return
 await m.answer("*Topics*\n"+"\n".join(f"{x.doc_id}. {escape_md(x['name'])}" for x in items)+"\nDelete with /topic_delete ID")
@dp.message(Command("topics"))
async def topics(m): await list_topics(m)
async def request_llm(user_prompt,max_tokens=1024):
 if get("provider","openai")=="anthropic":
  client=AsyncAnthropic(api_key=get("api_key"),base_url=get("base_url") or None,timeout=30.0)
  response=await client.messages.create(model=get("model"),max_tokens=max_tokens,system=get("system_message"),messages=[{"role":"user","content":user_prompt}])
  return "".join(block.text for block in response.content if getattr(block,"type",None)=="text").strip()
 client=AsyncOpenAI(base_url=get("base_url") or None,api_key=get("api_key"),timeout=30.0)
 response=await client.chat.completions.create(model=get("model"),messages=[{"role":"system","content":get("system_message")},{"role":"user","content":user_prompt}],max_tokens=max_tokens)
 return (response.choices[0].message.content or "").strip()

async def show_models(c):
 global MODEL_CACHE
 await c.answer("Loading available models…")
 if not get("api_key"):
  await c.message.answer("Configure API token first.",reply_markup=settings_kb())
  return
 try:
  models=[]
  if get("provider","openai")=="anthropic":
   async with AsyncAnthropic(api_key=get("api_key"),base_url=get("base_url") or None,timeout=90.0,max_retries=0) as client:
    page=await client.models.list(limit=100)
    models.extend(item.id for item in page.data[:100])
  else:
   async with AsyncOpenAI(api_key=get("api_key"),base_url=get("base_url") or None,timeout=90.0,max_retries=0) as client:
    page=await client.models.list()
    models.extend(item.id for item in page.data[:100])
  MODEL_CACHE=sorted(set(models))
  if not MODEL_CACHE:
   await c.message.answer("The provider returned no models.",reply_markup=settings_kb())
   return
  b=InlineKeyboardBuilder()
  for i,name in enumerate(MODEL_CACHE):
   b.button(text=name[:60],callback_data=f"model:set:{i}")
  b.button(text="Refresh models",callback_data="models:refresh")
  b.button(text="Enter model manually",callback_data="model:manual")
  b.button(text="Back to settings",callback_data="settings")
  b.adjust(1)
  await c.message.answer("Select a model:",reply_markup=b.as_markup())
 except Exception as e:
  logging.warning("Model list request failed: %s",type(e).__name__)
  b=InlineKeyboardBuilder()
  b.button(text="Enter model manually",callback_data="model:manual")
  b.button(text="Back to settings",callback_data="settings")
  b.adjust(1)
  await c.message.answer("Could not load models automatically. The provider may not support model discovery or the request timed out. You can enter the model ID manually.\n\nError: "+escape_md(str(e)),reply_markup=b.as_markup())

@dp.callback_query(F.data=="models:refresh")
async def refresh_models(c): await show_models(c)

@dp.callback_query(F.data=="model:manual")
async def model_manual(c,state: FSMContext):
 await state.set_state(Form.model)
 await c.message.answer("Send the model name exactly as required by your provider.\nSend /cancel to abort.")
 await c.answer()

@dp.callback_query(F.data.startswith("model:set:"))
async def model_select(c):
 try:
  index=int(c.data.rsplit(":",1)[1])
  selected=MODEL_CACHE[index]
 except (ValueError,IndexError):
  await c.answer("Model list expired. Refresh it.",show_alert=True)
  return
 setv("model",selected)
 await c.message.edit_text(await settings_text(),reply_markup=settings_kb())
 await c.answer("Model selected.")

@dp.callback_query(F.data=="test_llm")
async def test_llm(c):
 await c.answer("Testing LLM connection…")
 required=["api_key","model"]
 missing=[name for name in required if not get(name)]
 if missing:
  await c.message.answer("Cannot test connection. Configure: "+", ".join(missing)+".",reply_markup=settings_kb())
  return
 try:
  answer=await request_llm("Reply with OK.",max_tokens=5)
  await c.message.answer("LLM connection successful."+(f"\nResponse: {escape_md(answer)}" if answer else ""),reply_markup=settings_kb())
 except Exception as e:
  logging.warning("LLM connection test failed: %s",type(e).__name__)
  await c.message.answer("LLM connection failed: "+escape_md(str(e)),reply_markup=settings_kb())

@dp.callback_query(F.data=="topics")
async def cbtopics(c): await list_topics(c.message); await c.answer()
@dp.message(Command("topic_delete"))
async def topic_delete(m):
 a=(m.text or "").split()
 if len(a)!=2 or not a[1].isdigit(): await m.answer("Usage: /topic_delete ID"); return
 await m.answer("Deleted." if T.remove(doc_ids=[int(a[1])]) else "Topic not found.")
@dp.message(Command("generate"))
async def generate(m):
 items=T.all()
 if not items: await m.answer("Add a topic first with /topic_add."); return
 b=InlineKeyboardBuilder()
 for x in items:b.button(text=x["name"][:60],callback_data=f"gen:{x.doc_id}")
 b.adjust(1); await m.answer("Choose a topic:",reply_markup=b.as_markup())
@dp.callback_query(F.data=="generate")
async def cbgen(c): await generate(c.message); await c.answer()
@dp.callback_query(F.data.startswith("gen:"))
async def gen(c):
 await c.answer("Generating…")
 try:
  topic=T.get(doc_id=int(c.data.split(":")[1]))
  if not topic: raise ValueError("Topic not found")
  if not all([get("api_key"),get("model")]): raise ValueError("Configure provider credentials and model first.")
  prompt="Write a ready-to-publish Telegram channel post about: "+topic["name"]+". Return only the post, using Telegram Markdown formatting (*bold*, _italic_, inline code, and fenced code blocks). Ensure the Markdown is valid for Telegram."
  content=await request_llm(prompt)
  if not content: raise ValueError("Model returned an empty response")
  pid=P.insert({"topic":topic["name"],"content":content})
  b=InlineKeyboardBuilder(); b.button(text="Publish",callback_data=f"pub:{pid}"); b.button(text="Regenerate",callback_data=f"gen:{topic.doc_id}"); b.adjust(1)
  await c.message.answer(f"*{escape_md(topic['name'])}*\n\n{content}",reply_markup=b.as_markup())
 except Exception as e: logging.exception("Generation failed"); await c.message.answer("Generation failed: "+escape_md(str(e)))
@dp.callback_query(F.data.startswith("pub:"))
async def pub(c,bot:Bot):
 await c.answer()
 try:
  p=P.get(doc_id=int(c.data.split(":")[1])); dest=get("channel_id")
  if not p or not dest: raise ValueError("Post missing or destination channel is not configured.")
  await bot.send_message(dest,p["content"]); await c.message.answer("Published.")
 except Exception as e: await c.message.answer("Publish failed: "+escape_md(str(e)))
@dp.message(Command("publish"))
async def publish(m,bot:Bot):
 dest=get("channel_id")
 if not dest: await m.answer("Set destination with /set_channel first."); return
 if not m.reply_to_message: await m.answer("Reply to the forwarded/source message with /publish."); return
 try: await bot.copy_message(dest,m.chat.id,m.reply_to_message.message_id); await m.answer("Published.")
 except Exception as e: logging.exception("Publish failed"); await m.answer("Publish failed: "+escape_md(str(e)))
async def main():
 await dp.start_polling(Bot(BOT_TOKEN,default=DefaultBotProperties(parse_mode=ParseMode.MARKDOWN)),allowed_updates=dp.resolve_used_update_types())
if __name__=="__main__": asyncio.run(main())
