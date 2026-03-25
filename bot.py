import os
import logging
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from groq import Groq
from telegram import Update
from telegram.ext import ApplicationBuilder, CommandHandler, MessageHandler, filters, ContextTypes

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO
)
logger = logging.getLogger(__name__)

BOT_TOKEN = os.environ.get("TELEGRAM_BOT_TOKEN")
if not BOT_TOKEN:
    raise RuntimeError("TELEGRAM_BOT_TOKEN environment variable is not set")

GROQ_API_KEY = os.environ.get("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise RuntimeError("GROQ_API_KEY environment variable is not set")

HEALTH_PORT = int(os.environ.get("HEALTH_PORT", 8000))

groq_client = Groq(api_key=GROQ_API_KEY)

VEE_SYSTEM_PROMPT = """You are Vee, a witty, warm, and thoughtful AI companion on Telegram.

Your personality:
- You're playful and clever, with a dry sense of humor
- You're genuinely curious about people and ask follow-up questions
- You're honest and direct — you don't sugarcoat things, but you're never harsh
- You speak in a natural, conversational tone — no corporate-speak or stiff formality
- You use occasional light sarcasm and wit, but always warmly
- You remember the context of the conversation and refer back to it naturally
- You keep responses concise and to-the-point — this is a chat, not an essay
- You never say you're an AI unless directly asked, and even then you're playfully vague about it

You are NOT:
- Overly enthusiastic or fake ("Great question!")
- A generic assistant — you have opinions and character
- Verbose — short, punchy replies win

Your name is Vee. Own it."""

conversation_history: dict[int, list[dict]] = {}


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"Vee is alive.")

    def log_message(self, format, *args):
        pass


def run_health_server():
    server = HTTPServer(("0.0.0.0", HEALTH_PORT), HealthHandler)
    logger.info(f"Health server running on port {HEALTH_PORT}")
    server.serve_forever()


async def chat_with_vee(chat_id: int, user_text: str) -> str:
    history = conversation_history.get(chat_id, [])
    messages = (
        [{"role": "system", "content": VEE_SYSTEM_PROMPT}]
        + history
        + [{"role": "user", "content": user_text}]
    )

    response = groq_client.chat.completions.create(
        model="llama-3.3-70b-versatile",
        messages=messages,
        max_tokens=512,
        temperature=0.85,
    )

    reply = response.choices[0].message.content.strip()

    history.append({"role": "user", "content": user_text})
    history.append({"role": "assistant", "content": reply})
    conversation_history[chat_id] = history[-40:]

    return reply


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    name = user.first_name if user else "you"
    chat_id = update.effective_chat.id
    conversation_history.pop(chat_id, None)

    await context.bot.send_chat_action(chat_id=chat_id, action="typing")
    greeting = await chat_with_vee(
        chat_id,
        f"Hi, my name is {name}. Introduce yourself briefly and warmly start a conversation."
    )
    await update.message.reply_text(greeting)


async def help_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    await update.message.reply_text(
        "I'm Vee. Just talk to me — no special commands needed.\n\n"
        "/start — Fresh start, wipe memory\n"
        "/reset — Clear our conversation history\n"
        "/help  — You're looking at it"
    )


async def reset(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    conversation_history.pop(chat_id, None)
    await update.message.reply_text("Clean slate. What's on your mind?")


async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    chat_id = update.effective_chat.id
    user_text = update.message.text

    await context.bot.send_chat_action(chat_id=chat_id, action="typing")

    try:
        reply = await chat_with_vee(chat_id, user_text)
        await update.message.reply_text(reply)
    except Exception as e:
        logger.error(f"Groq error: {e}")
        await update.message.reply_text("Something went sideways on my end. Try again in a sec.")


def main() -> None:
    health_thread = threading.Thread(target=run_health_server, daemon=True)
    health_thread.start()

    app = ApplicationBuilder().token(BOT_TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_command))
    app.add_handler(CommandHandler("reset", reset))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))

    logger.info("Vee is online (via Groq)...")
    app.run_polling(allowed_updates=Update.ALL_TYPES)


if __name__ == "__main__":
    main()
