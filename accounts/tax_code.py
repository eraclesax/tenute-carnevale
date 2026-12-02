import re
from string import ascii_uppercase


# Valori dei caratteri in posizione dispari secondo il D.M. 23 dicembre 1976.
ODD_VALUES = dict(zip(
    "0123456789" + ascii_uppercase,
    (1, 0, 5, 7, 9, 13, 15, 17, 19, 21, 1, 0, 5, 7, 9, 13, 15, 17, 19, 21,
     2, 4, 18, 20, 11, 3, 6, 8, 12, 14, 16, 10, 22, 25, 24, 23),
))
OMOCODIA = str.maketrans("LMNPQRSTUV", "0123456789")
NUMERIC_SLOT = "[0-9LMNPQRSTUV]"


def is_valid_italian_tax_code(code):
    """Verifica struttura e carattere di controllo di un codice fiscale italiano normalizzato."""
    if re.fullmatch(r"[0-9]{11}", code):
        if code == "00000000000":
            return False
        digits = [int(digit) for digit in code]
        doubled = [digit * 2 for digit in digits[1:-1:2]]
        total = sum(digits[:-1:2]) + sum(value % 10 + value // 10 for value in doubled)
        return (total + digits[-1]) % 10 == 0

    if not re.fullmatch(
        rf"[A-Z]{{6}}{NUMERIC_SLOT}{{2}}[ABCDEHLMPRST]{NUMERIC_SLOT}{{2}}[A-Z]{NUMERIC_SLOT}{{3}}[A-Z]", code,
    ):
        return False

    day = int(code[9:11].translate(OMOCODIA))
    if not (1 <= day <= 31 or 41 <= day <= 71):
        return False
    odd_total = sum(ODD_VALUES[character] for character in code[:15:2])
    even_total = sum(int(character) if character.isdigit() else ord(character) - ord("A")
                     for character in code[1:15:2])
    return ascii_uppercase[(odd_total + even_total) % 26] == code[-1]
