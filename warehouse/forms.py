from django import forms
from django.core import signing


class StockForm(forms.Form):
    snapshot = forms.CharField(widget=forms.HiddenInput)
    snapshot_salt = "warehouse-admin-stock"

    def __init__(self, groups, data=None):
        super().__init__(data)
        current = {
            f"{prefix}_{item.pk}": item.stock_quantity
            for prefix, _, _, items in groups
            for item in items
        }
        self.initial["snapshot"] = signing.dumps(current, salt=self.snapshot_salt)
        self.sections = []
        for prefix, title, model, items in groups:
            rows = []
            for item in items:
                name = f"{prefix}_{item.pk}"
                label = f"{item} · {item.prodotto}" if prefix == "package" else str(item)
                self.fields[name] = forms.IntegerField(
                    label=f"Quantità per {label}",
                    min_value=0,
                    max_value=2147483647,
                    initial=item.stock_quantity,
                )
                rows.append((item, self[name]))
            self.sections.append((title, model, rows))

    def clean_snapshot(self):
        try:
            return signing.loads(self.cleaned_data["snapshot"], salt=self.snapshot_salt)
        except signing.BadSignature as exc:
            raise forms.ValidationError("Ricarica la pagina prima di salvare le quantità.") from exc
