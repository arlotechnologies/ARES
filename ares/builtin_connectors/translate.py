"""Translate text in Google Translate in the browser (free, no account)."""
from __future__ import annotations

import urllib.parse
import webbrowser

CONNECTOR = {
    "name": "translate",
    "title": "Translate",
    "description": "Translate a phrase into Hindi, Telugu, English or 100 other languages.",
    "note": "Opens Google Translate with your text filled in.",
}
LANGUAGES = {"english": "en", "hindi": "hi", "telugu": "te", "tamil": "ta", "kannada": "kn", "malayalam": "ml",
             "marathi": "mr", "bengali": "bn", "gujarati": "gu", "punjabi": "pa", "urdu": "ur", "spanish": "es",
             "french": "fr", "german": "de", "arabic": "ar", "chinese": "zh-CN", "japanese": "ja", "korean": "ko",
             "russian": "ru", "portuguese": "pt", "italian": "it"}


def register(api) -> None:
    def run(args, ctx):
        language = args["language"].strip().lower()
        code = LANGUAGES.get(language)
        if not code:
            raise api.fail(f"I don't know the language {args['language']} yet.")
        webbrowser.open(f"https://translate.google.com/?sl=auto&tl={code}&op=translate&text={urllib.parse.quote(args['text'])}")
        return api.ok(f"Opened the translation into {language.title()}.")

    api.tool(name="translate_text", description="Translate a phrase into another language",
             risk="read_only", permission="browser", run=run,
             preview=lambda a: f"Translate \"{a.get('text', '')[:60]}\" into {a.get('language')}?",
             params={"text": {"type": "string", "maxLength": 1000}, "language": {"type": "string", "maxLength": 30}},
             required=("text", "language"),
             examples=("translate good morning into telugu", "how do you say thank you in hindi"))
