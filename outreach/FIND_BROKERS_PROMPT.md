# Prompt: find small US freight brokers to interview

Paste everything below the line into a research AI with web access (Claude with web search, ChatGPT deep research, Perplexity). Change the STATES line each run to get new results.

---

You are a B2B research assistant. Build a list of **small US freight brokerages** I can contact for **customer discovery interviews** (not a sales blast). I am researching how small brokers handle proof-of-delivery (POD) collection, lumper and detention receipts, and invoicing.

## Who counts as a fit
- A US company with **active FMCSA broker authority** (it has a broker MC number). Check it on FMCSA SAFER / Licensing & Insurance (L&I) if you can.
- **Small:** roughly 3–25 employees, or about 10–30 loads a day. Signs to look for: LinkedIn company size "2–10" or "11–50", a single office, the owner named on the website.
- Mainly **truckload or LTL brokering** (dry van, reefer, flatbed).
- **Exclude:** large brokers (more than 100 employees, or household names), pure carriers with no brokerage, freight forwarders that only do ocean or air, dispatch services, and load-board resellers.

## Where to look
1. FMCSA records (SAFER company snapshot, L&I, the DOT census data on data.transportation.gov) for authority, MC/DOT number, address and phone.
2. The company's own website (About, Team and Contact pages) for the owner or ops/billing manager and the main contact details.
3. Public LinkedIn company pages and public search results for size and titles. **Do not log in, scrape, or bypass any site's rules.**
4. Industry directories and association member lists that are public (for example TIA), local chamber of commerce listings, and Google Maps business listings.

## STATES for this run
Texas, Illinois, Georgia (change each run)

## What to return
**25 companies**, as a CSV table with these columns:

| column | notes |
|---|---|
| company | legal or trading name |
| mc_number | broker MC number; leave blank if not found |
| dot_number | if found |
| authority_status | "active", "inactive" or "not verified" |
| city_state | |
| main_phone | from FMCSA or the company website only |
| website | |
| general_email | only if **published** on the website (e.g. info@, ops@) |
| contact_name | owner / operations manager / billing manager, if publicly named |
| contact_title | |
| size_signal | e.g. "LinkedIn 11–50", "website lists 6 staff" |
| freight_type | dry van / reefer / flatbed / LTL / mixed |
| fit_score | 1–5 (5 = clearly small, active, truckload-focused) |
| sources | the URLs where each fact came from |
| notes | anything useful for a first conversation (years in business, niche lanes, recent news) |

## Rules
- **Never guess or construct email addresses** (no "firstname@company.com" patterns). Leave the field blank if it isn't published.
- Business contact information only. No personal phone numbers, home addresses or social profiles of family.
- Every row must have at least one source URL. Mark anything you could not confirm as "not verified".
- No duplicates. If two names share one MC number, list it once.
- After the table, write 3 lines: how many fit well, which sources worked best, and what to search next time to find more.
