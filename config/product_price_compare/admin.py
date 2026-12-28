from django.contrib import admin
from django.forms import HiddenInput

from .models import Offer, Product, SearchResult, SearchRun, Store


class PlatformOfferInline(admin.TabularInline):
    model = Offer
    fields = ['product_name', 'price', 'rating', 'store']
    extra = 2
    platform_store = None

    def get_queryset(self, request):
        return super().get_queryset(request).filter(store__name=self.platform_store)

    def formfield_for_foreignkey(self, db_field, request, **kwargs):
        if db_field.name == 'store':
            store = Store.objects.filter(name=self.platform_store).first()
            kwargs['queryset'] = Store.objects.filter(name=self.platform_store)
            kwargs['widget'] = HiddenInput()
            kwargs['initial'] = store.pk if store else None
        return super().formfield_for_foreignkey(db_field, request, **kwargs)


class AmazonOfferInline(PlatformOfferInline):
    platform_store = 'Amazon'
    verbose_name = 'Amazon result'
    verbose_name_plural = 'Amazon Results'


class FlipkartOfferInline(PlatformOfferInline):
    platform_store = 'Flipkart'
    verbose_name = 'Flipkart result'
    verbose_name_plural = 'Flipkart Results'


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    fields = ['name']
    list_display = ['name']
    search_fields = ['name']
    inlines = [AmazonOfferInline, FlipkartOfferInline]


class SearchResultInline(admin.TabularInline):
    model = SearchResult
    extra = 0
    can_delete = False
    fields = [
        'platform',
        'product_name',
        'price',
        'price_amount',
        'rating',
        'availability',
        'product_url',
    ]
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(SearchRun)
class SearchRunAdmin(admin.ModelAdmin):
    list_display = ['query', 'searched_at']
    search_fields = ['query']
    readonly_fields = ['query', 'searched_at', 'amazon_error', 'flipkart_error']
    fields = readonly_fields
    inlines = [SearchResultInline]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
