"""Build the SQLite dictionary used by source setup and the Windows executable."""

from contextlib import closing
import gzip
from hashlib import sha256
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from scripts.download_llm import download_file
from src.config import PROJECT_ROOT
from src.dictionary import DICTIONARY_PATH, normalize_lookup


ARCHIVE_URL = "https://en-word.net/static/english-wordnet-2025.xml.gz"
ARCHIVE_SHA256 = "9ca6d1dcb75f822fdd66617f7d9da48142ace38dd544d6ad5e2feca1674ad3fe"


def build_dictionary(archive: Path, destination: Path) -> None:
    with gzip.open(archive, "rb") as source, closing(sqlite3.connect(destination)) as conn, conn:
        conn.executescript(
            """
            CREATE TABLE forms (
                term TEXT NOT NULL,
                is_variant INTEGER NOT NULL,
                sense_order INTEGER NOT NULL,
                synset TEXT NOT NULL,
                PRIMARY KEY (term, is_variant, sense_order, synset)
            ) WITHOUT ROWID;
            CREATE TABLE senses (
                synset TEXT PRIMARY KEY,
                part_of_speech TEXT NOT NULL,
                definition TEXT NOT NULL
            ) WITHOUT ROWID;
            """
        )
        lexicon = None
        for event, element in ET.iterparse(source, events=("start", "end")):
            if event == "start":
                if element.tag == "Lexicon":
                    lexicon = element
                continue

            if element.tag == "LexicalEntry":
                lemma = element.find("Lemma")
                if lemma is not None:
                    forms = [lemma, *element.findall("Form")]
                    senses = element.findall("Sense")
                    conn.executemany(
                        "INSERT OR IGNORE INTO forms VALUES (?, ?, ?, ?)",
                        (
                            (term, form is not lemma, order, sense.attrib["synset"])
                            for form in forms
                            if (term := normalize_lookup(form.attrib["writtenForm"]))
                            for order, sense in enumerate(senses)
                        ),
                    )
                lexicon.remove(element)
            elif element.tag == "Synset":
                definition = " ".join(element.findtext("Definition", "").split())
                if definition:
                    conn.execute(
                        "INSERT INTO senses VALUES (?, ?, ?)",
                        (element.attrib["id"], element.attrib["partOfSpeech"], definition),
                    )
                lexicon.remove(element)

        if not conn.execute("SELECT 1 FROM forms JOIN senses USING (synset) LIMIT 1").fetchone():
            raise ValueError("No usable definitions found in the WordNet archive.")


def prepare_dictionary() -> Path:
    if DICTIONARY_PATH.is_file():
        return DICTIONARY_PATH

    DICTIONARY_PATH.parent.mkdir(parents=True, exist_ok=True)
    cache = PROJECT_ROOT / ".cache" / "wordnet"
    cache.mkdir(parents=True, exist_ok=True)
    archive = cache / ARCHIVE_URL.rsplit("/", 1)[1]
    print("[Setup] Preparing the offline English dictionary...")
    with TemporaryDirectory(dir=DICTIONARY_PATH.parent, prefix=".wordnet-") as folder:
        staging = Path(folder)
        if not archive.is_file() or sha256(archive.read_bytes()).hexdigest() != ARCHIVE_SHA256:
            download = download_file(ARCHIVE_URL, staging / archive.name)
            if sha256(download.read_bytes()).hexdigest() != ARCHIVE_SHA256:
                raise ValueError("The WordNet archive checksum did not match.")
            download.replace(archive)
        database = staging / DICTIONARY_PATH.name
        build_dictionary(archive, database)
        if not DICTIONARY_PATH.is_file():
            database.replace(DICTIONARY_PATH)
    return DICTIONARY_PATH


if __name__ == "__main__":
    print(prepare_dictionary())
