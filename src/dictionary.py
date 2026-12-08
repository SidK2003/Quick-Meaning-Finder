"""Read definitions for complete selections from the offline dictionary."""

from contextlib import closing
import sqlite3
import unicodedata

from .config import PROJECT_ROOT


DICTIONARY_PATH = PROJECT_ROOT / "assets" / "wordnet" / "wordnet-2025.sqlite3"
PARTS_OF_SPEECH = {
    "n": "noun", "v": "verb", "a": "adjective", "s": "adjective", "r": "adverb",
}


def normalize_lookup(text: str) -> str:
    """Normalize case and spacing while keeping punctuation within a selection."""
    return " ".join(unicodedata.normalize("NFC", text).casefold().split())


def lookup_definition(selection: str) -> str | None:
    key = normalize_lookup(selection)
    if not key or not DICTIONARY_PATH.is_file():
        return None

    # Prefer the literal entry. A selection may also include quotes or end punctuation.
    trimmed = key.strip("\"'“”‘’()[] .,;:!?")
    try:
        uri = f"{DICTIONARY_PATH.as_uri()}?mode=ro&immutable=1"
        with closing(sqlite3.connect(uri, uri=True)) as conn:
            rows = conn.execute(
                """
                SELECT forms.term, senses.part_of_speech, senses.definition
                FROM forms JOIN senses USING (synset)
                WHERE forms.term IN (?, ?)
                ORDER BY forms.term = ? DESC, forms.is_variant, forms.sense_order,
                         senses.part_of_speech, forms.synset
                """,
                (key, trimmed, key),
            )
            definitions = []
            matched_term = None
            for term, part_of_speech, definition in rows:
                if matched_term is not None and term != matched_term:
                    break
                matched_term = term
                label = PARTS_OF_SPEECH.get(part_of_speech)
                line = f"({label}) {definition}" if label else definition
                if line not in definitions:
                    definitions.append(line)
                if len(definitions) == 3:
                    break
            return "\n\n".join(definitions) or None
    except sqlite3.Error as error:
        print(f"[dictionary] Could not read {DICTIONARY_PATH.name}: {error}")
        return None
