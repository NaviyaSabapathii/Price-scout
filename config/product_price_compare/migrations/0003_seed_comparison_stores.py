from django.db import migrations


def create_comparison_stores(apps, schema_editor):
    Store = apps.get_model('product_price_compare', 'Store')
    database = schema_editor.connection.alias
    Store.objects.using(database).get_or_create(
        name='Amazon',
        defaults={'website': 'https://www.amazon.in/'},
    )
    Store.objects.using(database).get_or_create(
        name='Flipkart',
        defaults={'website': 'https://www.flipkart.com/'},
    )


class Migration(migrations.Migration):

    dependencies = [
        ('product_price_compare', '0002_offer_availability_offer_rating'),
    ]

    operations = [
        migrations.RunPython(create_comparison_stores, migrations.RunPython.noop),
    ]
