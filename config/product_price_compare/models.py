from django.core.validators import MinValueValidator
from django.db import models


class Product(models.Model):
    name = models.CharField(max_length=200, verbose_name='Product name')
    brand = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Store(models.Model):
    name = models.CharField(max_length=100, unique=True)
    website = models.URLField(blank=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return self.name


class Offer(models.Model):
    product = models.ForeignKey(Product, related_name='offers', on_delete=models.CASCADE)
    store = models.ForeignKey(Store, related_name='offers', on_delete=models.CASCADE)
    product_name = models.CharField(max_length=200, default='', verbose_name='Product name')
    price = models.DecimalField(
        max_digits=10,
        decimal_places=2,
        validators=[MinValueValidator(0.01)],
    )
    rating = models.CharField(max_length=100, blank=True)
    availability = models.CharField(max_length=120, blank=True)
    product_url = models.URLField(blank=True, verbose_name='Product URL')
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['price', 'store__name']

    def __str__(self):
        return f'{self.product_name or self.product} at {self.store}: {self.price}'


class SearchRun(models.Model):
    query = models.CharField(max_length=150)
    searched_at = models.DateTimeField(auto_now_add=True)
    amazon_error = models.TextField(blank=True)
    flipkart_error = models.TextField(blank=True)

    class Meta:
        ordering = ['-searched_at']

    def __str__(self):
        return f'{self.query} ({self.searched_at:%Y-%m-%d %H:%M})'


class SearchResult(models.Model):
    class Platform(models.TextChoices):
        AMAZON = 'Amazon', 'Amazon'
        FLIPKART = 'Flipkart', 'Flipkart'

    search_run = models.ForeignKey(
        SearchRun,
        related_name='results',
        on_delete=models.CASCADE,
    )
    platform = models.CharField(max_length=10, choices=Platform.choices)
    product_name = models.CharField(max_length=500)
    price = models.CharField(max_length=100)
    price_amount = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        null=True,
        blank=True,
    )
    rating = models.CharField(max_length=100, blank=True)
    availability = models.CharField(max_length=120, blank=True)
    product_url = models.URLField(blank=True, verbose_name='Product URL')

    class Meta:
        ordering = ['platform', 'product_name']

    def __str__(self):
        return f'{self.platform}: {self.product_name}'
