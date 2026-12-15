"""Word meanings from the Free Dictionary API (free, no account)."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.parse
import urllib.request

CONNECTOR = {
    "name": "dictionary",
    "title": "Dictionary",
    "description": "The meaning of an English word, read aloud.",
    "note": "Uses dictionaryapi.dev. The word you ask about is sent to it.",
}


def meaning(entries: list) -> str:
    entry = entries[0]
    parts = []
    for block in entry.get("meanings", [])[:2]:
        definitions = block.get("definitions") or []
        if definitions:
            parts.append(f"as a {block.get('partOfSpeech', 'word')}: {definitions[0].get('definition', '')}")
    return f"{entry.get('word', '').capitalize()}, " + "; ".join(parts) if parts else "I found no meaning."


def register(api) -> None:
    def run(args, ctx):
        word = args["word"].strip().lower()
        if not re.fullmatch(r"[a-z][a-z' -]{0,40}", word):
            raise api.fail("Say a single English word.")
        try:
            request = urllib.request.Request("https://api.dictionaryapi.dev/api/v2/entries/en/" + urllib.parse.quote(word),
                                             headers={"User-Agent": "ARES-assistant"})
            with urllib.request.urlopen(request, timeout=10) as reply:
                entries = json.loads(reply.read().decode("utf-8"))
        except urllib.error.HTTPError:
            raise api.fail(f"I couldn't find the word {word}.") from None
        except OSError:
            raise api.fail("I couldn't reach the dictionary. Check the internet connection.") from None
        return api.ok(meaning(entries))

    api.tool(name="define_word", description="Say what an English word means",
             risk="read_only", permission="browser", run=run, preview=lambda a: f"Look up {a.get('word')}?",
             params={"word": {"type": "string", "maxLength": 40}}, required=("word",),
             examples=("what does serendipity mean", "define ephemeral"))
