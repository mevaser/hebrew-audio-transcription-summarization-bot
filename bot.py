"""Telegram composition root. Nothing connects to a service on import."""
import logging
import os
from pathlib import Path

from handlers.gateway import Gateway
from jobs.policy import Limits
from jobs.provider import Provider


def build(token, limits, root):
    from telegram import InlineKeyboardMarkup, InlineKeyboardButton
    from telegram.ext import ApplicationBuilder, CallbackQueryHandler, MessageHandler, filters

    def keyboard(rows):
        return InlineKeyboardMarkup([[InlineKeyboardButton(label, callback_data=action)]
                                     for label, action in rows])

    async def startup(app):
        gateway.start()

    async def stop(app):
        await gateway.close()

    async def on_error(update, context):
        logging.warning('Update failed (%s)', type(context.error).__name__)

    app = (ApplicationBuilder().token(token).concurrent_updates(8)
           .post_init(startup).post_stop(stop).build())
    gateway = Gateway(root, limits, app.bot, Provider(limits), keyboard)
    app.add_handler(CallbackQueryHandler(gateway.handle))
    app.add_handler(MessageHandler(filters.UpdateType.MESSAGE & (
        filters.TEXT | filters.VOICE | filters.AUDIO | filters.Document.ALL
    ), gateway.handle))
    app.add_error_handler(on_error)
    return app


def main():
    from dotenv import load_dotenv
    load_dotenv()
    limits = Limits.from_env()
    token = os.getenv('TELEGRAM_BOT_TOKEN') or os.getenv('BOT_TOKEN')
    if not token or not limits.users:
        raise SystemExit('Configure TELEGRAM_BOT_TOKEN and ALLOWED_USER_IDS first.')
    if limits.live and not all(os.getenv(key) for key in (
            'OPENAI_API_KEY', 'RUNPOD_API_KEY', 'RUNPOD_ENDPOINT_ID')):
        raise SystemExit('Missing provider configuration.')
    logging.basicConfig(level=logging.WARNING)
    for name in ('httpx', 'httpcore', 'telegram', 'openai'):
        logging.getLogger(name).setLevel(logging.CRITICAL)
    root = Path(os.environ.get('BOT_DATA_DIR', Path.home() / '.transcription-bot'))
    root.mkdir(parents=True, mode=0o700, exist_ok=True)
    app = build(token, limits, root)
    app.run_polling(allowed_updates=['message', 'callback_query'])


if __name__ == '__main__':
    main()
