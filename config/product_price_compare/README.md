# Product Price Compare

Search for a product name and compare current matching listings from Amazon
India and Flipkart on one page. The results show product name, price, rating,
availability, and original listing links in tables grouped by platform.
Missing information is shown as `N/A`. The lowest-priced listing is shown
separately with its platform, price, and a link when available. Searches use
Selenium WebDriver and explicit waits. Loading failures, empty results,
invalid links, and detected CAPTCHA/access restrictions are reported; access
restrictions are never bypassed.

The `scraper.py` module provides `search_amazon(product_name)` and
`search_flipkart(product_name)`. The Django search view passes the same query to
both functions, combines their results, and compares available prices. Each
function returns dictionaries containing product name, price, rating, product
URL, and availability. A failure at one retailer does not stop the other
search.

Each valid search is saved as a `SearchRun`, and extracted live listings are
stored as related `SearchResult` records. The results page reads the saved
snapshot for that request; older search snapshots are kept for review in the
read-only Search Runs section of Django admin and are not substituted for a
failed live search. Search errors are recorded with their run.

The Django admin also supports manually maintained products and store offers.
Add or edit a product by entering its name, then use the separate **Amazon
Results** and **Flipkart Results** sections. Each section has only three input
columns: Product Name, Price, and Rating. Amazon and Flipkart stores are
created by the migrations. Matching offers entered in admin appear in search
results alongside live Selenium results and remain visible if live search is
unavailable.

## Expected output example

For the search `iPhone 16`, the page groups results by platform and shows
product name, price, rating, availability, and listing links when available.
The following prices and ratings are illustrative only; actual results depend
on the live retailer pages:

### Amazon Results

| Product Name | Price | Rating | Availability | Product URL |
| --- | ---: | ---: | --- | --- |
| iPhone 16 128GB | ₹69,900 | 4.5 | N/A | Open listing |
| iPhone 16 256GB | ₹79,900 | 4.4 | N/A | Open listing |

### Flipkart Results

| Product Name | Price | Rating | Availability | Product URL |
| --- | ---: | ---: | --- | --- |
| iPhone 16 128GB | ₹67,999 | 4.4 | N/A | Open listing |
| iPhone 16 256GB | ₹78,999 | 4.3 | N/A | Open listing |

The separate lowest-price section would identify **iPhone 16 128GB** on
**Flipkart** at the illustrative price of **₹67,999**.

From the workspace root, apply the database migrations and start the app:

```powershell
.\venv\Scripts\python.exe .\config\manage.py migrate
.\venv\Scripts\python.exe .\config\manage.py createsuperuser
.\venv\Scripts\python.exe .\config\manage.py runserver
```

Open `/` and submit a product name. The form navigates to `/search/?q=...`,
where the search view calls Selenium and renders the results template.
Selenium requires Google Chrome and an administrator-approved ChromeDriver
whose `MAJOR.MINOR.BUILD` matches the installed Chrome version. The app
requires an explicit driver path and does not invoke Selenium Manager. Set
`CHROMEDRIVER_PATH` before starting Django:

```powershell
$env:CHROMEDRIVER_PATH = 'C:\approved\chromedriver.exe'
.\venv\Scripts\python.exe .\config\manage.py runserver
```

For managed Windows devices, ask your administrator to approve the driver.
Application Control restrictions must not be disabled or bypassed.

Run the app tests with:

```powershell
.\venv\Scripts\python.exe .\config\manage.py test product_price_compare.tests
```
