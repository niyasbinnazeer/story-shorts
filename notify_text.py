"""Sends a text message to your private review chat."""
from config import env
from web import post_form


def send(text):
    token = env("STORY_BOT_TOKEN", "") or env("TELEGRAM_BOT_TOKEN", "")
    chat = env("TELEGRAM_REVIEW_CHAT_ID", "")
    if token and chat.isdigit():
        post_form(f"https://api.telegram.org/bot{token}/sendMessage", {"chat_id": chat, "text": text[:4000]})
