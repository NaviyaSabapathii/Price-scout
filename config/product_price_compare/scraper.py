import logging
import os
from urllib.parse import quote_plus

from selenium import webdriver
from selenium.common.exceptions import TimeoutException, WebDriverException
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .product_search import (
    PAGE_TIMEOUT_SECONDS,
    RESULT_TIMEOUT_SECONDS,
    _amazon_cards,
    _amazon_listings,
    _flipkart_cards,
    _flipkart_listings,
    _page_state,
)


logger = logging.getLogger(__name__)


class ProductSearchError(RuntimeError):
    pass


def launch_chrome():
    driver_path = os.environ.get('CHROMEDRIVER_PATH', '').strip()
    if not driver_path:
        raise ProductSearchError(
            'Set CHROMEDRIVER_PATH to an approved ChromeDriver executable.'
        )
    if not os.path.isfile(driver_path):
        raise ProductSearchError(
            'CHROMEDRIVER_PATH does not point to an existing ChromeDriver executable.'
        )

    options = Options()
    options.add_argument('--headless=new')
    options.add_argument('--window-size=1365,1000')
    service = Service(executable_path=driver_path)
    try:
        return webdriver.Chrome(service=service, options=options)
    except WebDriverException as exc:
        logger.exception('Chrome WebDriver initialization failed using CHROMEDRIVER_PATH')
        raise ProductSearchError(
            'ChromeDriver could not start. Check the configured driver and Chrome compatibility.'
        ) from exc


def _search_retailer(product_name, platform, search_url, find_cards, extract_listings):
    if not product_name.strip():
        raise ValueError('Product name cannot be empty.')

    driver = launch_chrome()
    try:
        try:
            driver.set_page_load_timeout(PAGE_TIMEOUT_SECONDS)
            driver.get(search_url)
            WebDriverWait(driver, RESULT_TIMEOUT_SECONDS).until(
                EC.presence_of_element_located((By.TAG_NAME, 'body'))
            )
            state = WebDriverWait(driver, RESULT_TIMEOUT_SECONDS).until(
                lambda browser: _page_state(browser, find_cards)
            )
            if state == 'restricted':
                raise ProductSearchError(
                    f'{platform} reported a CAPTCHA or access restriction. '
                    'No attempt was made to bypass it.'
                )
            if state == 'empty':
                return []

            return [
                {
                    'product_name': listing.title,
                    'price': listing.price,
                    'rating': listing.rating,
                    'product_url': listing.url or 'N/A',
                    'availability': listing.availability,
                }
                for listing in extract_listings(driver, search_url)
            ]
        except TimeoutException as exc:
            raise ProductSearchError(
                f'{platform} results did not load before the search timed out.'
            ) from exc
        except WebDriverException as exc:
            raise ProductSearchError(f'{platform} could not be searched right now.') from exc
    finally:
        try:
            driver.quit()
        except WebDriverException:
            logger.exception('Could not close the %s search browser', platform)


def search_amazon(product_name: str) -> list[dict[str, str]]:
    search_url = f'https://www.amazon.in/s?k={quote_plus(product_name)}'
    return _search_retailer(
        product_name,
        'Amazon',
        search_url,
        _amazon_cards,
        _amazon_listings,
    )


def search_flipkart(product_name: str) -> list[dict[str, str]]:
    search_url = f'https://www.flipkart.com/search?q={quote_plus(product_name)}'
    return _search_retailer(
        product_name,
        'Flipkart',
        search_url,
        _flipkart_cards,
        _flipkart_listings,
    )
