from django import forms


class ProductSearchForm(forms.Form):
    q = forms.CharField(
        label='Product name',
        max_length=150,
        strip=True,
        widget=forms.TextInput(attrs={
            'type': 'search',
            'placeholder': 'Search for a product',
            'autocomplete': 'off',
        }),
    )
