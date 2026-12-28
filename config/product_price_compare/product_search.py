import logging
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
import re
from urllib.parse import quote_plus, urljoin, urlsplit

from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait


logger = logging.getLogger(__name__)

RESULT_LIMIT = 10
PAGE_TIMEOUT_SECONDS = 20
RESULT_TIMEOUT_SECONDS = 12
PRICE_PATTERN = re.compile(r'(?<!\d)(\d[\d,]*(?:\.\d{1,2})?)')
AVAILABILITY_PATTERN = re.compile(
    r'\b(?:only\s+\d+\s+left(?:\s+in\s+stock)?|in stock|out of stock|sold out|'
    r'currently unavailable|temporarily unavailable)\b',
    re.IGNORECASE,
)
ACCESS_RESTRICTION_PATTERN = re.compile(
    r'\b(?:captcha|robot check|access denied|unusual traffic|automated access|'
    r'verify (?:that )?you are human|security check)\b',
    re.IGNORECASE,
)
NO_RESULTS_PATTERN = re.compile(
    r'\b(?:no results found|no products found|did not match any products|'
    r'no matching products|no products match|we couldn.t find any results)\b',
    re.IGNORECASE,
)


@dataclass(frozen=True)
class ProductListing:
    platform: str
    title: str
    price: str
    price_amount: Decimal | None
    url: str | None
    rating: str = 'N/A'
    availability: str = 'N/A'


class BrowserUnavailableError(RuntimeError):
    pass


def _amazon_cards(driver):
    return driver.find_elements(By.CSS_SELECTOR, '[data-component-type="s-search-result"]')


def _flipkart_cards(driver):
    cards = driver.find_elements(By.CSS_SELECTOR, 'div[data-id]')
    if cards:
        return cards
    cards = driver.find_elements(By.CSS_SELECTOR, 'div.tUxRFH, div.cPHDOP')
    if cards:
        return cards
    return driver.find_elements(By.CSS_SELECTOR, 'a[href*="/p/"]')


def _first_element(container, selectors):
    for selector in selectors:
        elements = container.find_elements(By.CSS_SELECTOR, selector)
        if elements:
            return elements[0]
    return None


def _element_text(element):
    if element is None:
        return ''
    return (
        element.text.strip()
        or (element.get_attribute('innerText') or '').strip()
        or (element.get_attribute('textContent') or '').strip()
    )


def _price_amount(price):
    match = PRICE_PATTERN.search(price)
    if not match:
        return None
    try:
        return Decimal(match.group(1).replace(',', ''))
    except InvalidOperation:
        return None


def _availability(container):
    for line in container.text.splitlines():
        value = line.strip()
        if AVAILABILITY_PATTERN.search(value):
            return value[:120]
    return ''


def _page_text(driver):
    bodies = driver.find_elements(By.TAG_NAME, 'body')
    return f'{driver.title}\n{bodies[0].text if bodies else ""}'


def _access_restricted(driver):
    return bool(ACCESS_RESTRICTION_PATTERN.search(_page_text(driver)))


def _page_state(driver, find_cards):
    text = _page_text(driver)
    if ACCESS_RESTRICTION_PATTERN.search(text):
        return 'restricted'
    if find_cards(driver):
        return 'results'
    if NO_RESULTS_PATTERN.search(text):
        return 'empty'
    return False


def _retailer_url(href, search_url, domain):
    if not href:
        return ''
    url = urljoin(search_url, href)
    parsed = urlsplit(url)
    hostname = (parsed.hostname or '').lower()
    if parsed.scheme != 'https' or not (hostname == domain or hostname.endswith(f'.{domain}')):
        return ''
    return url


def _make_listing(platform, title, price, href, rating, availability, search_url, domain):
    url = _retailer_url(href, search_url, domain)
    if href and not url:
        logger.warning('Ignoring an invalid product link from %s', platform)

    title = title or 'N/A'
    price = price or 'N/A'
    rating = rating or 'N/A'
    availability = availability or 'N/A'
    if title == price == rating == availability == 'N/A':
        return None

    return ProductListing(
        platform=platform,
        title=title,
        price=price,
        price_amount=_price_amount(price),
        url=url or None,
        rating=rating,
        availability=availability,
    )


def _amazon_listings(driver, search_url):
    listings = []
    seen_items = set()
    for card in _amazon_cards(driver):
        link = _first_element(card, ['a[href*="/dp/"]', 'h2 a'])
        href = link.get_attribute('href') if link else ''
        headings = [
            text
            for heading in card.find_elements(By.CSS_SELECTOR, 'h2')
            if (text := _element_text(heading))
        ]
        title = max(headings, key=len, default='')
        if not title:
            title = _element_text(_first_element(card, ['h2 a span', 'h2 span']))
        price = _element_text(_first_element(card, ['.a-price .a-offscreen']))
        rating = _element_text(_first_element(card, ['.a-icon-alt']))
        product = _make_listing(
            'Amazon', title, price, href, rating, _availability(card), search_url, 'amazon.in'
        )
        if product is None:
            continue
        key = product.url or (product.title, product.price)
        if key in seen_items:
            continue
        seen_items.add(key)
        listings.append(product)
        if len(listings) == RESULT_LIMIT:
            break
    return listings


def _flipkart_listings(driver, search_url):
    listings = []
    seen_items = set()
    for card in _flipkart_cards(driver):
        card_href = card.get_attribute('href') if card.tag_name.lower() == 'a' else ''
        link = (
            card
            if card_href and '/p/' in card_href
            else _first_element(card, ['a.k7wcnx[href*="/p/"]', 'a[href*="/p/"]'])
        )
        href = link.get_attribute('href') if link else ''
        title = _element_text(_first_element(
            card,
            ['.RG5Slk', '.KzDlHZ', '.wjcEIp', '.s1Q9rs'],
        ))
        if not title and link:
            title = link.get_attribute('title') or link.get_attribute('aria-label') or ''
            if not title:
                image = _first_element(link, ['img[alt]'])
                title = image.get_attribute('alt') if image else ''
        if not title and card.tag_name.lower() == 'a':
            title = card.get_attribute('title') or card.get_attribute('aria-label') or 'N/A'
        price = _element_text(_first_element(card, ['.hZ3P6w', '.Nx9bqj', '._30jeq3']))
        rating = _element_text(_first_element(card, ['.MKiFS6', '.XQDdHH', '._3LWZlK']))
        product = _make_listing(
            'Flipkart', title, price, href, rating, _availability(card), search_url, 'flipkart.com'
        )
        if product is None:
            continue
        key = product.url or (product.title, product.price)
        if key in seen_items:
            continue
        seen_items.add(key)
        listings.append(product)
        if len(listings) == RESULT_LIMIT:
            break
    return listings


def search_products(query):
    if not query.strip():
        raise ValueError('Product name cannot be empty.')

    try:
        from .scraper import ProductSearchError, launch_chrome

        driver = launch_chrome()
    except ProductSearchError as exc:
        raise BrowserUnavailableError(str(exc)) from exc

    search_targets = [
        ('Amazon', f'https://www.amazon.in/s?k={quote_plus(query)}', _amazon_cards, _amazon_listings),
        ('Flipkart', f'https://www.flipkart.com/search?q={quote_plus(query)}', _flipkart_cards, _flipkart_listings),
    ]
    results = {name: [] for name, _, _, _ in search_targets}
    errors = {}
    try:
        try:
            driver.set_page_load_timeout(PAGE_TIMEOUT_SECONDS)
        except WebDriverException as exc:
            raise BrowserUnavailableError('Could not configure the Selenium browser.') from exc
        for name, search_url, find_cards, extract_listings in search_targets:
            try:
                driver.get(search_url)
                state = WebDriverWait(driver, RESULT_TIMEOUT_SECONDS).until(
                    lambda browser: _page_state(browser, find_cards)
                )
                if state == 'restricted':
                    errors[name] = (
                        'A CAPTCHA or access restriction was detected. No attempt was made to bypass it.'
                    )
                    continue
                if state == 'empty':
                    errors[name] = 'No matching products found.'
                    continue
                results[name] = extract_listings(driver, search_url)
                if not results[name]:
                    errors[name] = 'No usable product listings were found on this page.'
            except TimeoutException:
                try:
                    restricted = _access_restricted(driver)
                except WebDriverException:
                    logger.exception('Could not inspect %s after a Selenium timeout', name)
                    errors[name] = 'This store could not be searched right now.'
                    continue
                if restricted:
                    errors[name] = (
                        'A CAPTCHA or access restriction was detected. No attempt was made to bypass it.'
                    )
                else:
                    errors[name] = 'No product listings loaded before the search timed out.'
            except WebDriverException:
                logger.exception('Selenium could not read %s search results', name)
                errors[name] = 'This store could not be searched right now.'
    finally:
        try:
            driver.quit()
        except WebDriverException:
            logger.exception('Could not close the Selenium browser')

    return results, errors
