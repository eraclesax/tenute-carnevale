import re

from django.core.exceptions import ValidationError


def normalize_postcode(code):
    """Normalizza maiuscole, spazi e trattini mantenendo gli zeri iniziali."""
    return re.sub(r"[\s-]+", "", code).upper()


def parse_postcodes(text):
    """Legge CAP separati da righe, virgole o punti e virgola e rimuove i duplicati."""
    codes = set()
    for entry in re.split(r"[,;\r\n]+", text.strip()):
        entry = entry.strip()
        if not entry:
            continue
        if not re.fullmatch(r"[a-zA-Z0-9 \t-]+", entry):
            raise ValidationError("Inserisci solo codici postali, separati da righe, virgole o punti e virgola.")
        code = normalize_postcode(entry)
        if not code or len(code) > 32:
            raise ValidationError("Inserisci un codice postale valido per ogni voce.")
        codes.add(code)
    return codes
