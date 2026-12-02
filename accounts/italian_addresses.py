import re

from django.utils.translation import gettext as _

from .models import ItalianLocality


def italian_localities(postal_code):
    """Restituisce le coppie località e provincia registrate per un CAP italiano."""
    if not re.fullmatch(r"[0-9]{5}", postal_code):
        return []
    return list(
        ItalianLocality.objects.filter(postal_code=postal_code)
        .order_by("city", "province").values("city", "province")
    )


def clean_italian_address(form, data, prefix):
    """Verifica CAP e località italiani e ricava la provincia da salvare nel form."""
    if str(data.get(f"{prefix}_country", "")) != "IT":
        return
    postal = f"{prefix}_postal_code"
    city = f"{prefix}_city"
    region = f"{prefix}_region"
    if postal in form.errors or city in form.errors:
        return
    localities = italian_localities(data.get(postal, ""))
    if not localities:
        form.add_error(postal, _("Inserisci un CAP italiano presente nell’elenco."))
        return
    name = data.get(city, "").casefold()
    matches = [row for row in localities if row["city"].casefold() == name]
    if len(matches) > 1:
        province = data.get(region, "").casefold()
        matches = [row for row in matches if row["province"].casefold() == province]
    if len(matches) != 1:
        form.add_error(city, _("Seleziona una città o località associata al CAP."))
        return
    data[city] = matches[0]["city"]
    data[region] = matches[0]["province"]
