from django import forms


class QuantityForm(forms.Form):
    quantity = forms.IntegerField(label="Quantità", min_value=1, max_value=999)


class VariantChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, variant):
        return f"{variant.name} · {variant.price:.2f} €"


class AddToCartForm(QuantityForm):
    variant = VariantChoiceField(label="Formato", queryset=None, empty_label=None)

    def __init__(self, *args, product, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["variant"].queryset = product.variants.filter(active=True)
        self.fields["quantity"].initial = 1
