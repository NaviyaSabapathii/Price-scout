import logging

from django.db.models import Q
from django.db import transaction
from django.shortcuts import get_object_or_404, render

from .forms import ProductSearchForm
from .models import Offer, Product, SearchResult, SearchRun
from .product_search import ProductListing, _price_amount
from .scraper import ProductSearchError, search_amazon, search_flipkart


logger = logging.getLogger(__name__)

PLATFORMS = ('Amazon', 'Flipkart')


def _format_offer_price(price):
    amount = f'{price:,.2f}'.rstrip('0').rstrip('.')
    return f'₹ {amount}'


def _admin_offer_results(query):
    results = {platform: [] for platform in PLATFORMS}
    offers = (
        Offer.objects
        .filter(store__name__in=PLATFORMS)
        .filter(Q(product__name__icontains=query) | Q(product_name__icontains=query))
        .select_related('product', 'store')
        .order_by('store__name', 'price')
    )
    for offer in offers:
        results[offer.store.name].append(ProductListing(
            platform=offer.store.name,
            title=offer.product_name or offer.product.name,
            price=_format_offer_price(offer.price),
            price_amount=offer.price,
            url=offer.product_url or None,
            rating=offer.rating or 'N/A',
            availability=offer.availability or 'N/A',
        ))
    return results


def _live_offer_results(query):
    results = {platform: [] for platform in PLATFORMS}
    errors = {}
    searchers = (
        ('Amazon', search_amazon),
        ('Flipkart', search_flipkart),
    )
    for platform, searcher in searchers:
        try:
            scraped_products = searcher(query)
        except ProductSearchError as exc:
            logger.error('Could not search %s with Selenium: %s', platform, exc)
            errors[platform] = str(exc)
            continue

        for product in scraped_products:
            price = product.get('price') or 'N/A'
            product_url = product.get('product_url')
            results[platform].append(ProductListing(
                platform=platform,
                title=product.get('product_name') or 'N/A',
                price=price,
                price_amount=_price_amount(price),
                url=product_url if product_url and product_url != 'N/A' else None,
                rating=product.get('rating') or 'N/A',
                availability=product.get('availability') or 'N/A',
            ))
    return results, errors


def _persist_search_run(query, results, errors):
    with transaction.atomic():
        search_run = SearchRun.objects.create(
            query=query,
            amazon_error=errors.get('Amazon', ''),
            flipkart_error=errors.get('Flipkart', ''),
        )
        SearchResult.objects.bulk_create([
            SearchResult(
                search_run=search_run,
                platform=platform,
                product_name=listing.title,
                price=listing.price,
                price_amount=listing.price_amount,
                rating=listing.rating,
                availability=listing.availability,
                product_url=listing.url or '',
            )
            for platform in PLATFORMS
            for listing in results[platform]
        ])
        search_run.refresh_from_db()
        stored_results = {platform: [] for platform in PLATFORMS}
        for result in search_run.results.all():
            stored_results[result.platform].append(ProductListing(
                platform=result.platform,
                title=result.product_name,
                price=result.price,
                price_amount=result.price_amount,
                url=result.product_url or None,
                rating=result.rating or 'N/A',
                availability=result.availability or 'N/A',
            ))
    return stored_results, search_run


def product_list(request):
    return render(request, 'product_price_compare/product_list.html', {
        'form': ProductSearchForm(),
    })


def product_search_results(request):
    form = ProductSearchForm(request.GET)
    query = ''
    results = {'Amazon': [], 'Flipkart': []}
    errors = {}
    search_run = None
    searched = form.is_valid()

    if searched:
        query = form.cleaned_data['q']
        results = _admin_offer_results(query)
        live_results, errors = _live_offer_results(query)
        live_results, search_run = _persist_search_run(query, live_results, errors)
        errors = {
            platform: getattr(search_run, f'{platform.lower()}_error')
            for platform in PLATFORMS
        }
        for platform in PLATFORMS:
            existing = {
                (product.title.casefold(), product.price_amount)
                for product in results[platform]
            }
            for product in live_results[platform]:
                key = (product.title.casefold(), product.price_amount)
                if key not in existing:
                    results[platform].append(product)
                    existing.add(key)

    products = results['Amazon'] + results['Flipkart']
    products.sort(key=lambda product: (
        product.price_amount is None,
        product.price_amount if product.price_amount is not None else 0,
    ))
    lowest_product = min(
        (
            product for product in products
            if product.price_amount is not None
        ),
        key=lambda product: product.price_amount,
        default=None,
    )
    lowest_price = lowest_product.price_amount if lowest_product else None

    platforms = [
        {'name': name, 'products': results[name], 'error': errors.get(name, '')}
        for name in PLATFORMS
    ]
    return render(request, 'product_price_compare/search_results.html', {
        'form': form,
        'platforms': platforms,
        'lowest_product': lowest_product,
        'query': query,
        'searched': searched,
        'browser_error': errors.get('browser', ''),
        'lowest_price': lowest_price,
    })


def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk)
    offers = product.offers.select_related('store').order_by('price', 'store__name')
    return render(request, 'product_price_compare/product_detail.html', {
        'product': product,
        'offers': offers,
    })
