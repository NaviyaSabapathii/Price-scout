from decimal import Decimal
from unittest.mock import Mock, call, patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from selenium.common.exceptions import TimeoutException, WebDriverException

from .models import Offer, Product, SearchResult, SearchRun, Store
from .product_search import (
    BrowserUnavailableError,
    ProductListing,
    _availability,
    _amazon_listings,
    _flipkart_listings,
    _make_listing,
    _page_state,
    _price_amount,
    _retailer_url,
    search_products,
)
from .scraper import ProductSearchError, launch_chrome, search_amazon, search_flipkart


class ProductComparisonTests(TestCase):
    def setUp(self):
        self.product = Product.objects.create(name='Wireless Headphones', brand='Acme')
        self.first_store = Store.objects.create(name='North Shop')
        self.second_store = Store.objects.create(name='South Shop')
        Offer.objects.create(
            product=self.product,
            store=self.first_store,
            price=Decimal('79.99'),
            product_url='https://north.example/headphones',
        )
        Offer.objects.create(
            product=self.product,
            store=self.second_store,
            price=Decimal('69.99'),
            product_url='https://south.example/headphones',
        )

    def test_homepage_renders_without_starting_browser(self):
        response = self.client.get(reverse('product_price_compare:product_list'))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Compare Amazon and Flipkart')
        self.assertContains(response, 'action="/search/"')

    @patch('product_price_compare.views._live_offer_results')
    def test_search_displays_results_from_both_platforms(self, live_offer_results):
        live_offer_results.return_value = (
            {
                'Amazon': [ProductListing(
                    platform='Amazon',
                    title='Wireless Headphones',
                    price='₹ 3,999',
                    price_amount=Decimal('3999'),
                    url='https://www.amazon.in/dp/example',
                    rating='4.5 out of 5 stars',
                    availability='Out of stock',
                )],
                'Flipkart': [ProductListing(
                    platform='Flipkart',
                    title='Wireless Headphones',
                    price='₹ 4,799',
                    price_amount=Decimal('4799'),
                    url='https://www.flipkart.com/example/p/itm123',
                    rating='4.4',
                )],
            },
            {},
        )

        response = self.client.get(
            reverse('product_price_compare:search'),
            {'q': 'Wireless Headphones'},
        )

        self.assertEqual(response.request['PATH_INFO'], '/search/')
        live_offer_results.assert_called_once_with('Wireless Headphones')
        self.assertContains(response, 'Amazon')
        self.assertContains(response, 'Flipkart')
        self.assertContains(response, '₹ 3,999')
        self.assertContains(response, '₹ 4,799')
        self.assertContains(response, 'Lowest-priced result')
        self.assertContains(response, 'Amazon Results')
        self.assertContains(response, 'Flipkart Results')
        self.assertContains(response, 'Product Name')
        self.assertContains(response, 'Rating')
        self.assertContains(response, 'Availability')
        self.assertContains(response, 'Product URL')
        self.assertContains(response, 'Out of stock')
        self.assertContains(response, 'Open listing')
        self.assertContains(response, 'Open product listing')
        self.assertContains(response, 'href="https://www.amazon.in/dp/example"')
        self.assertEqual(response.context['lowest_product'].platform, 'Amazon')
        self.assertEqual(response.context['lowest_price'], Decimal('3999'))

    @patch('product_price_compare.views.search_flipkart')
    @patch('product_price_compare.views.search_amazon')
    def test_admin_offers_are_displayed_when_live_browser_is_unavailable(
        self,
        search_amazon,
        search_flipkart,
    ):
        search_amazon.side_effect = ProductSearchError('driver unavailable')
        search_flipkart.side_effect = ProductSearchError('driver unavailable')
        product = Product.objects.create(name='iPhone 16')
        amazon = Store.objects.get(name='Amazon')
        flipkart = Store.objects.get(name='Flipkart')
        Offer.objects.create(
            product=product,
            store=amazon,
            product_name='iPhone 16 128GB',
            price=Decimal('69900'),
            rating='4.5',
        )
        Offer.objects.create(
            product=product,
            store=amazon,
            product_name='iPhone 16 256GB',
            price=Decimal('79900'),
            rating='4.4',
        )
        Offer.objects.create(
            product=product,
            store=flipkart,
            product_name='iPhone 16 128GB',
            price=Decimal('67999'),
            rating='4.4',
        )
        Offer.objects.create(
            product=product,
            store=flipkart,
            product_name='iPhone 16 256GB',
            price=Decimal('78999'),
            rating='4.3',
        )

        with self.assertLogs('product_price_compare.views', level='ERROR'):
            response = self.client.get(reverse('product_price_compare:search'), {'q': 'iPhone'})

        self.assertContains(response, 'iPhone 16 128GB')
        self.assertContains(response, '₹ 69,900')
        self.assertContains(response, '₹ 79,900')
        self.assertContains(response, '₹ 67,999')
        self.assertContains(response, '₹ 78,999')
        self.assertContains(response, '4.5')
        self.assertContains(response, 'driver unavailable', count=2)
        self.assertEqual(response.context['lowest_product'].platform, 'Flipkart')

    @patch('product_price_compare.views._live_offer_results')
    def test_missing_result_fields_are_displayed_as_na(self, live_offer_results):
        live_offer_results.return_value = (
            {
                'Amazon': [ProductListing(
                    platform='Amazon',
                    title='Partial product result',
                    price='N/A',
                    price_amount=None,
                    url=None,
                )],
                'Flipkart': [],
            },
            {},
        )

        response = self.client.get(reverse('product_price_compare:search'), {'q': 'phone'})

        self.assertContains(response, '<td class="price-cell">N/A</td>')
        self.assertContains(response, '<td>N/A</td>', count=2)
        self.assertContains(response, '<td class="product-url">N/A</td>')
        self.assertContains(response, 'Availability')
        self.assertContains(response, 'Product URL')
        self.assertContains(response, 'No product prices could be compared.')

    @patch('product_price_compare.views._live_offer_results')
    def test_blank_search_is_rejected_without_starting_browser(self, live_offer_results):
        response = self.client.get(reverse('product_price_compare:search'), {'q': ' '})

        live_offer_results.assert_not_called()
        self.assertContains(response, 'This field is required.')

    @patch('product_price_compare.views.search_flipkart')
    @patch('product_price_compare.views.search_amazon')
    def test_view_calls_both_scrapers_and_keeps_success_when_one_fails(
        self,
        search_amazon,
        search_flipkart,
    ):
        search_amazon.side_effect = ProductSearchError('Amazon timed out.')
        search_flipkart.return_value = [{
            'product_name': 'Wireless Headphones',
            'price': '₹ 4,799',
            'rating': '4.4',
            'product_url': 'https://www.flipkart.com/example/p/itm123',
            'availability': 'N/A',
        }]

        with self.assertLogs('product_price_compare.views', level='ERROR'):
            response = self.client.get(reverse('product_price_compare:search'), {'q': 'headphones'})

        search_amazon.assert_called_once_with('headphones')
        search_flipkart.assert_called_once_with('headphones')
        self.assertContains(response, 'Amazon timed out.')
        self.assertContains(response, '₹ 4,799')
        self.assertEqual(response.context['lowest_product'].platform, 'Flipkart')
        search_run = SearchRun.objects.get(query='headphones')
        self.assertEqual(search_run.amazon_error, 'Amazon timed out.')
        self.assertEqual(search_run.flipkart_error, '')
        saved_result = search_run.results.get()
        self.assertEqual(saved_result.platform, 'Flipkart')
        self.assertEqual(saved_result.product_name, 'Wireless Headphones')

    @patch('product_price_compare.views.search_flipkart', return_value=[])
    @patch('product_price_compare.views.search_amazon')
    def test_old_search_snapshot_is_not_shown_after_a_live_failure(
        self,
        search_amazon,
        search_flipkart,
    ):
        search_amazon.side_effect = [
            [{
                'product_name': 'Previously fetched phone',
                'price': '₹ 10,000',
                'rating': '4.0',
                'product_url': 'https://www.amazon.in/dp/previous',
                'availability': 'In stock',
            }],
            ProductSearchError('Amazon unavailable'),
        ]

        with self.assertLogs('product_price_compare.views', level='ERROR'):
            first_response = self.client.get(
                reverse('product_price_compare:search'),
                {'q': 'snapshot phone'},
            )
            second_response = self.client.get(
                reverse('product_price_compare:search'),
                {'q': 'snapshot phone'},
            )

        self.assertContains(first_response, 'Previously fetched phone')
        self.assertNotContains(second_response, 'Previously fetched phone')
        self.assertContains(second_response, 'No product prices could be compared.')
        self.assertEqual(SearchRun.objects.filter(query='snapshot phone').count(), 2)

    @patch('product_price_compare.product_search.WebDriverWait')
    @patch('product_price_compare.scraper.launch_chrome')
    def test_scraper_searches_both_sites_and_closes_browser(self, launch_chrome, wait):
        browser = Mock()
        browser.find_elements.return_value = []
        launch_chrome.return_value = browser
        wait.return_value.until.return_value = True

        results, errors = search_products('phone & case')

        self.assertEqual(
            browser.get.call_args_list,
            [
                call('https://www.amazon.in/s?k=phone+%26+case'),
                call('https://www.flipkart.com/search?q=phone+%26+case'),
            ],
        )
        self.assertEqual(results, {'Amazon': [], 'Flipkart': []})
        self.assertEqual(set(errors), {'Amazon', 'Flipkart'})
        browser.quit.assert_called_once()

    @patch('product_price_compare.scraper.launch_chrome')
    def test_scraper_rejects_empty_product_names_before_starting_browser(self, launch_chrome):
        for query in ('', '   '):
            with self.subTest(query=query), self.assertRaises(ValueError):
                search_products(query)

        launch_chrome.assert_not_called()

    def test_amazon_parser_selects_product_heading_and_listing_url(self):
        brand = Mock(text='Apple')
        heading = Mock(text='iPhone 16 128 GB with Camera Control')
        link = Mock()
        link.get_attribute.return_value = 'https://www.amazon.in/dp/B0DGJHBX5Y'
        price = Mock(text='₹76,990')
        rating = Mock(text='4.5 out of 5 stars')
        card = Mock(text='Apple\niPhone 16 128 GB\nIn stock')
        card.find_elements.side_effect = lambda _by, selector: {
            'h2': [brand, heading],
            'a[href*="/dp/"]': [link],
            '.a-price .a-offscreen': [price],
            '.a-icon-alt': [rating],
        }.get(selector, [])
        browser = Mock()
        browser.find_elements.return_value = [card]

        listings = _amazon_listings(browser, 'https://www.amazon.in/s?k=iPhone+16')

        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0].title, 'iPhone 16 128 GB with Camera Control')
        self.assertEqual(listings[0].price_amount, Decimal('76990'))
        self.assertEqual(listings[0].rating, '4.5 out of 5 stars')
        self.assertEqual(listings[0].url, 'https://www.amazon.in/dp/B0DGJHBX5Y')
        self.assertEqual(listings[0].availability, 'In stock')

    def test_flipkart_parser_uses_current_listing_selectors(self):
        link = Mock()
        link.get_attribute.return_value = 'https://www.flipkart.com/iphone/p/itm123'
        title = Mock(text='Apple iPhone 17 (Black, 256 GB)')
        price = Mock(text='₹92,100')
        rating = Mock(text='4.6')
        card = Mock(tag_name='div', text='Apple iPhone 17\n₹92,100\n4.6')
        card.get_attribute.return_value = ''
        card.find_elements.side_effect = lambda _by, selector: {
            'a[href*="/p/"]': [link],
            '.RG5Slk': [title],
            '.hZ3P6w': [price],
            '.MKiFS6': [rating],
        }.get(selector, [])
        browser = Mock()
        browser.find_elements.return_value = [card]

        listings = _flipkart_listings(browser, 'https://www.flipkart.com/search?q=iPhone+17')

        self.assertEqual(len(listings), 1)
        self.assertEqual(listings[0].title, 'Apple iPhone 17 (Black, 256 GB)')
        self.assertEqual(listings[0].price_amount, Decimal('92100'))
        self.assertEqual(listings[0].rating, '4.6')
        self.assertEqual(listings[0].url, 'https://www.flipkart.com/iphone/p/itm123')

    @patch('product_price_compare.scraper._amazon_listings')
    @patch('product_price_compare.scraper._page_state', return_value='results')
    @patch('product_price_compare.scraper.WebDriverWait')
    @patch('product_price_compare.scraper.launch_chrome')
    def test_amazon_scraper_returns_product_dictionaries(
        self,
        launch_chrome,
        wait,
        page_state,
        amazon_listings,
    ):
        browser = Mock()
        launch_chrome.return_value = browser
        wait.return_value.until.return_value = True
        amazon_listings.return_value = [ProductListing(
            platform='Amazon',
            title='iPhone 16',
            price='₹ 69,900',
            price_amount=Decimal('69900'),
            url='https://www.amazon.in/dp/example',
            rating='4.5',
            availability='In stock',
        )]

        products = search_amazon('iPhone 16')

        self.assertEqual(
            browser.get.call_args.args[0],
            'https://www.amazon.in/s?k=iPhone+16',
        )
        self.assertEqual(products, [{
            'product_name': 'iPhone 16',
            'price': '₹ 69,900',
            'rating': '4.5',
            'product_url': 'https://www.amazon.in/dp/example',
            'availability': 'In stock',
        }])
        browser.quit.assert_called_once()

    @patch('product_price_compare.scraper.webdriver.Chrome')
    def test_chrome_initialization_uses_approved_driver_path(self, create_browser):
        driver_path = r'C:\approved\chromedriver.exe'
        with (
            patch.dict('os.environ', {'CHROMEDRIVER_PATH': driver_path}),
            patch('product_price_compare.scraper.os.path.isfile', return_value=True),
        ):
            browser = launch_chrome()

        self.assertIs(browser, create_browser.return_value)
        service = create_browser.call_args.kwargs['service']
        self.assertEqual(service.path, driver_path)

    @patch('product_price_compare.scraper.webdriver.Chrome')
    def test_chrome_initialization_requires_an_explicit_driver_path(self, create_browser):
        with patch.dict('os.environ', {'CHROMEDRIVER_PATH': ''}):
            with self.assertRaisesRegex(ProductSearchError, 'Set CHROMEDRIVER_PATH'):
                launch_chrome()

        create_browser.assert_not_called()

    @patch('product_price_compare.scraper.webdriver.Chrome')
    def test_chrome_initialization_logs_underlying_webdriver_error(self, create_browser):
        create_browser.side_effect = WebDriverException('Chrome startup denied')
        driver_path = r'C:\approved\chromedriver.exe'
        with (
            patch.dict('os.environ', {'CHROMEDRIVER_PATH': driver_path}),
            patch('product_price_compare.scraper.os.path.isfile', return_value=True),
        ):
            with self.assertLogs('product_price_compare.scraper', level='ERROR') as logs:
                with self.assertRaises(ProductSearchError):
                    launch_chrome()

        self.assertIn('Chrome startup denied', '\n'.join(logs.output))

    @patch('product_price_compare.scraper._flipkart_listings')
    @patch('product_price_compare.scraper._page_state', return_value='results')
    @patch('product_price_compare.scraper.WebDriverWait')
    @patch('product_price_compare.scraper.launch_chrome')
    def test_flipkart_scraper_returns_product_dictionaries(
        self,
        launch_chrome,
        wait,
        page_state,
        flipkart_listings,
    ):
        browser = Mock()
        launch_chrome.return_value = browser
        wait.return_value.until.return_value = True
        flipkart_listings.return_value = [ProductListing(
            platform='Flipkart',
            title='iPhone 16',
            price='₹ 67,999',
            price_amount=Decimal('67999'),
            url='https://www.flipkart.com/iphone/p/itm123',
            rating='4.4',
            availability='In stock',
        )]

        products = search_flipkart('iPhone 16')

        self.assertEqual(
            browser.get.call_args.args[0],
            'https://www.flipkart.com/search?q=iPhone+16',
        )
        self.assertEqual(products, [{
            'product_name': 'iPhone 16',
            'price': '₹ 67,999',
            'rating': '4.4',
            'product_url': 'https://www.flipkart.com/iphone/p/itm123',
            'availability': 'In stock',
        }])
        browser.quit.assert_called_once()

    @patch('product_price_compare.scraper.launch_chrome')
    @patch('product_price_compare.product_search.WebDriverWait')
    @patch('product_price_compare.product_search._flipkart_listings')
    def test_flipkart_results_survive_an_amazon_failure(
        self,
        flipkart_listings,
        wait,
        launch_chrome,
    ):
        browser = Mock()
        browser.get.side_effect = [WebDriverException('Amazon unavailable'), None]
        launch_chrome.return_value = browser
        wait.return_value.until.return_value = 'results'
        flipkart_listing = ProductListing(
            platform='Flipkart',
            title='Wireless Headphones',
            price='₹ 4,799',
            price_amount=Decimal('4799'),
            url='https://www.flipkart.com/example/p/itm123',
        )
        flipkart_listings.return_value = [flipkart_listing]

        with self.assertLogs('product_price_compare.product_search', level='ERROR'):
            results, errors = search_products('headphones')

        self.assertIn('Amazon', errors)
        self.assertNotIn('Flipkart', errors)
        self.assertEqual(results['Flipkart'], [flipkart_listing])
        self.assertEqual(browser.get.call_count, 2)
        browser.quit.assert_called_once()

    @patch('product_price_compare.product_search._access_restricted', return_value=False)
    @patch('product_price_compare.product_search.WebDriverWait')
    @patch('product_price_compare.scraper.launch_chrome')
    @patch('product_price_compare.product_search._flipkart_listings')
    def test_amazon_timeout_does_not_prevent_flipkart_search(
        self,
        flipkart_listings,
        launch_chrome,
        wait,
        access_restricted,
    ):
        browser = Mock()
        launch_chrome.return_value = browser
        wait.return_value.until.side_effect = [TimeoutException('Amazon timed out'), 'results']
        flipkart_listing = ProductListing(
            platform='Flipkart',
            title='Wireless Headphones',
            price='₹ 4,799',
            price_amount=Decimal('4799'),
            url='https://www.flipkart.com/example/p/itm123',
        )
        flipkart_listings.return_value = [flipkart_listing]

        results, errors = search_products('headphones')

        self.assertIn('timed out', errors['Amazon'])
        self.assertEqual(results['Flipkart'], [flipkart_listing])
        self.assertEqual(browser.get.call_count, 2)
        browser.quit.assert_called_once()

    @patch('product_price_compare.product_search.WebDriverWait')
    @patch('product_price_compare.scraper.launch_chrome')
    def test_selenium_timeout_with_captcha_is_reported_without_bypass(self, launch_chrome, wait):
        browser = Mock(title='Robot Check')
        browser.find_elements.return_value = [Mock(text='Complete the CAPTCHA to continue.')]
        launch_chrome.return_value = browser
        wait.return_value.until.side_effect = TimeoutException('page timeout')

        results, errors = search_products('phone')

        self.assertEqual(results, {'Amazon': [], 'Flipkart': []})
        self.assertTrue(all('No attempt was made to bypass it' in message for message in errors.values()))
        browser.quit.assert_called_once()

    def test_scraper_rejects_product_links_outside_retailer_domains(self):
        self.assertEqual(
            _retailer_url('/dp/example', 'https://www.amazon.in/s?k=phone', 'amazon.in'),
            'https://www.amazon.in/dp/example',
        )
        self.assertEqual(
            _retailer_url(
                'https://amazon.in.attacker.example/item',
                'https://www.amazon.in',
                'amazon.in',
            ),
            '',
        )

    def test_invalid_product_url_does_not_discard_other_product_fields(self):
        with self.assertLogs('product_price_compare.product_search', level='WARNING'):
            product = _make_listing(
                'Amazon',
                'Wireless Headphones',
                '₹ 4,799',
                'https://untrusted.example/product',
                '',
                '',
                'https://www.amazon.in/s?k=headphones',
                'amazon.in',
            )

        self.assertIsNotNone(product)
        self.assertEqual(product.title, 'Wireless Headphones')
        self.assertIsNone(product.url)

    def test_missing_listing_fields_are_reported_as_na(self):
        product = _make_listing(
            'Amazon',
            '',
            '₹ 4,799',
            '',
            '',
            '',
            'https://www.amazon.in/s?k=headphones',
            'amazon.in',
        )

        self.assertIsNotNone(product)
        self.assertEqual(product.title, 'N/A')
        self.assertEqual(product.rating, 'N/A')
        self.assertEqual(product.availability, 'N/A')
        self.assertEqual(product.price_amount, Decimal('4799'))

    def test_price_parser_handles_currency_and_grouping(self):
        self.assertEqual(_price_amount('₹ 12,34,567.89'), Decimal('1234567.89'))
        self.assertIsNone(_price_amount('Price unavailable'))

    def test_availability_is_extracted_when_the_listing_shows_it(self):
        card = Mock(text='Wireless Headphones\n₹ 4,799\nOnly 2 left in stock')

        self.assertEqual(_availability(card), 'Only 2 left in stock')

    def test_access_restriction_is_reported_as_a_page_state(self):
        body = Mock(text='Please complete the CAPTCHA to continue.')
        browser = Mock(title='Robot Check', find_elements=Mock(return_value=[body]))

        self.assertEqual(_page_state(browser, Mock()), 'restricted')

    def test_empty_results_are_reported_as_a_page_state(self):
        body = Mock(text='Sorry, no results found.')
        browser = Mock(title='Search', find_elements=Mock(return_value=[body]))

        self.assertEqual(_page_state(browser, Mock(return_value=[])), 'empty')

    @patch('product_price_compare.views.search_flipkart')
    @patch('product_price_compare.views.search_amazon')
    def test_browser_setup_error_is_shown_without_empty_results(
        self,
        search_amazon,
        search_flipkart,
    ):
        search_amazon.side_effect = ProductSearchError('driver unavailable')
        search_flipkart.side_effect = ProductSearchError('driver unavailable')

        with self.assertLogs('product_price_compare.views', level='ERROR'):
            response = self.client.get(reverse('product_price_compare:search'), {'q': 'phone'})

        self.assertContains(response, 'driver unavailable', count=2)
        self.assertNotContains(response, 'No matching products found.')

    @patch('product_price_compare.scraper.launch_chrome')
    def test_missing_browser_driver_is_reported(self, launch_chrome):
        launch_chrome.side_effect = ProductSearchError('driver unavailable')

        with self.assertRaisesRegex(BrowserUnavailableError, 'driver unavailable'):
            search_products('phone')

    def test_product_detail_orders_offers_by_price(self):
        response = self.client.get(
            reverse('product_price_compare:product_detail', args=[self.product.pk])
        )

        self.assertEqual(response.status_code, 200)
        offers = list(response.context['offers'])
        self.assertEqual([offer.price for offer in offers], [Decimal('69.99'), Decimal('79.99')])

    def test_product_admin_has_amazon_and_flipkart_offer_sections(self):
        admin_user = get_user_model().objects.create_superuser(
            username='admin',
            email='admin@example.test',
            password='TestAdminPassword123!',
        )
        self.client.force_login(admin_user)

        response = self.client.get(reverse('admin:product_price_compare_product_add'))

        self.assertContains(response, 'Amazon Results')
        self.assertContains(response, 'Flipkart Results')
        self.assertContains(response, 'Product name')
        self.assertContains(response, 'Price')
        self.assertContains(response, 'Rating')
        self.assertNotContains(response, 'Product URL')
        self.assertNotContains(response, 'Availability')
        self.assertNotContains(response, 'Description')
        inline_formsets = response.context['inline_admin_formsets']
        self.assertEqual(len(inline_formsets), 2)
        for inline in inline_formsets:
            form = inline.formset.forms[0]
            visible_inputs = [
                name for name, field in form.fields.items()
                if name != 'DELETE' and not field.widget.is_hidden
            ]
            self.assertEqual(visible_inputs, ['product_name', 'price', 'rating'])
            store_field = form.fields['store']
            self.assertTrue(store_field.widget.is_hidden)
            self.assertEqual(store_field.queryset.count(), 1)

    def test_search_run_history_is_available_read_only_in_admin(self):
        admin_user = get_user_model().objects.create_superuser(
            username='history-admin',
            email='history-admin@example.test',
            password='TestAdminPassword123!',
        )
        self.client.force_login(admin_user)
        search_run = SearchRun.objects.create(query='wireless headphones')
        SearchResult.objects.create(
            search_run=search_run,
            platform=SearchResult.Platform.AMAZON,
            product_name='Wireless Headphones',
            price='₹ 3,999',
            price_amount=Decimal('3999'),
        )

        response = self.client.get(
            reverse(
                'admin:product_price_compare_searchrun_change',
                args=[search_run.pk],
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'wireless headphones')
        self.assertContains(response, 'Wireless Headphones')

    def test_multiple_platform_results_can_be_added_to_one_product(self):
        amazon = Store.objects.get(name='Amazon')
        Offer.objects.create(
            product=self.product,
            store=amazon,
            product_name='Wireless Headphones - 128GB',
            price=Decimal('39.99'),
        )
        Offer.objects.create(
            product=self.product,
            store=amazon,
            product_name='Wireless Headphones - 256GB',
            price=Decimal('49.99'),
        )

        self.assertEqual(self.product.offers.filter(store=amazon).count(), 2)
