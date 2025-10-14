import os
import requests
from openai import OpenAI
from bs4 import BeautifulSoup
import json
import re
from urllib.parse import urlparse
from url_validator import validate_url_safe
from description_extractor import extract_text_from_website, extract_title_from_website

def get_client():
    """Get OpenAI client - uses user's API key if available, otherwise Replit integration"""
    # Use user's OpenAI API key if available (better models)
    if os.environ.get("OPENAI_API_KEY"):
        return OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
    # Fall back to Replit AI Integrations
    return OpenAI(
        api_key=os.environ.get("AI_INTEGRATIONS_OPENAI_API_KEY"),
        base_url=os.environ.get("AI_INTEGRATIONS_OPENAI_BASE_URL")
    )

def get_model():
    """Get the appropriate model based on API key source"""
    # Use GPT-4o when user provides their own key (better extraction, smarter)
    if os.environ.get("OPENAI_API_KEY"):
        return "gpt-4o"  # Full GPT-4o for better CEO/founder detection
    # Use Replit integration default
    return "gpt-4o-mini"

def search_company(partial_name, context=""):
    """Search for company information using web search and return structured data"""
    
    # Build search query without default location bias
    search_query = f"{partial_name}"
    if context:
        search_query += f" {context}"
    search_query += " company profile website location founders"
    
    print(f"Searching for: {search_query}")
    
    try:
        response = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": os.environ.get("BRAVE_SEARCH_API_KEY", "")
            },
            params={
                "q": search_query,
                "count": 20
            },
            timeout=10
        )
        
        if response.status_code == 200:
            results = response.json()
            search_results = []
            wikipedia_results = []
            
            for result in results.get("web", {}).get("results", []):
                result_data = {
                    "title": result.get("title"),
                    "url": result.get("url"),
                    "description": result.get("description")
                }
                
                if 'wikipedia.org' in result.get("url", "").lower():
                    wikipedia_results.append(result_data)
                else:
                    search_results.append(result_data)
            
            combined_results = wikipedia_results[:3] + search_results[:7]
            return combined_results[:10]
    except Exception as e:
        print(f"Search failed: {e}")
    
    return []

def extract_from_website(url):
    """Extract company information from a company website"""
    
    print(f"Attempting to extract from website: {url}")
    
    # Validate URL for SSRF protection
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        print(f"URL validation failed: {error_msg}")
        return {"error": error_msg}
    
    # Extract text from the website
    website_text = extract_text_from_website(url)
    
    # If normal extraction failed, try screenshot OCR fallback
    if not website_text:
        print(f"Normal extraction failed, trying screenshot OCR fallback for: {url}")
        try:
            from screenshot_ocr import capture_screenshot, extract_text_from_screenshot
            screenshot_base64 = capture_screenshot(url)
            if screenshot_base64:
                screenshot_text = extract_text_from_screenshot(screenshot_base64, extraction_type='general')
                if screenshot_text:
                    website_text = screenshot_text
                    print(f"Successfully extracted text via screenshot OCR")
        except Exception as e:
            print(f"Screenshot OCR fallback failed: {e}")
    
    if not website_text:
        return {"error": "Failed to extract text from website"}
    
    # Use AI to extract company information
    client = get_client()
    
    prompt = f"""You are extracting comprehensive company information from a website. Extract the following:

Website content:
{website_text[:8000]}

Return a JSON object with:
{{
    "description": "A concise 1-2 sentence description",
    "sector": ["Primary sector", "Secondary sector (if applicable)"],
    "year_founded": year as integer or null,
    "country": "Country name or null",
    "city": "City name or null",
    "founders": ["Founder 1 name", "Founder 2 name"] or null,
    "email": "Contact email or null",
    "phone": "Phone number or null",
    "mission": "Company mission statement or null",
    "vision": "Company vision statement or null",
    "financial_highlights": {{
        "revenue": "Revenue figures or null",
        "funding": "Total funding raised or null",
        "valuation": "Company valuation or null",
        "growth_metrics": "Growth rate/metrics or null",
        "other_metrics": {{"key": "value"}} or null
    }},
    "board_members": [
        {{"name": "Full Name", "title": "Board Position", "background": "Brief background or null"}},
        ...
    ],
    "top_customers": ["Customer 1", "Customer 2", ...] or null,
    "partnerships": ["Partner 1", "Partner 2", ...] or null,
    "target_market": "Description of target market or null",
    "vc_stats": {{
        "aum": "Assets Under Management (e.g., '$500M AUM') or null",
        "fund_size": "Current/latest fund size (e.g., 'Fund III: $200M') or null",
        "check_size": "Typical investment amount (e.g., '$1M-$5M') or null",
        "investment_stages": ["Seed", "Series A", "Series B", ...] or null,
        "geographic_focus": ["North America", "Southeast Asia", ...] or null,
        "investments_per_year": number of investments per year as integer or null,
        "exit_count": total number of exits as integer or null,
        "notable_exits": ["Company 1 (acquired by X)", "Company 2 (IPO)", ...] or null
    }}
}}

If a field cannot be determined, use null. For sectors, list up to 2 most relevant ones. Extract financial data, board members, customers, partnerships, mission/vision ONLY if explicitly mentioned on the website.
For VC/investor entities, extract vc_stats ONLY if explicitly mentioned. Leave all vc_stats fields null for non-VC entities."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a company information extractor. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        
        # Clean up the response
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        data = json.loads(content)
        data['source'] = 'website'
        print(f"Successfully extracted from website: {data}")
        return data
        
    except Exception as e:
        print(f"AI extraction failed: {e}")
        return {"error": f"AI extraction failed: {e}"}

def extract_company_news(company_name, entity_type='Startup', limit=10, website_url=None, description=None):
    """Extract news articles about a company using Brave News Search API"""
    
    # Only add context for very short/generic company names (1 word) to prevent false positives
    additional_context = ""
    company_word_count = len(company_name.split())
    
    # For single-word company names, add keywords from description (NOT domain - too restrictive)
    if company_word_count == 1 and description:
        # Extract key keywords from description (first 3-4 words after common words)
        # Also filter out words with hyphens (compound words like "delivery-only")
        desc_words = [w for w in description.split()[:10] 
                     if len(w) > 4 
                     and '-' not in w  # Skip hyphenated words
                     and w.lower() not in ['startup', 'company', 'platform', 'provides', 'offers', 'technology', 'solutions', 'online', 'delivery', 'service', 'digital', 'mobile', 'based', 'restaurant', 'building', 'affordable']]
        if desc_words:
            additional_context = f' {desc_words[0]}'
    
    # Build search query - broader search to catch any company news
    # For entity_type array, check if it includes VC or Angel
    is_vc_or_angel = False
    if isinstance(entity_type, list):
        is_vc_or_angel = any(et in ['VC', 'Angel'] for et in entity_type)
    else:
        is_vc_or_angel = entity_type in ['VC', 'Angel']
    
    if is_vc_or_angel:
        # VCs/Angels - search for investment, portfolio, and announcement news
        search_query = f'"{company_name}"{additional_context} (investment OR funding OR portfolio OR announcement OR partnership)'
    else:
        # Startups - search for announcements, events, funding, launches, partnerships
        search_query = f'"{company_name}"{additional_context} (announcement OR event OR launch OR funding OR partnership OR raised OR series)'
    
    print(f"Searching news for: {search_query}")
    
    try:
        # Build params - no freshness restriction for broader 5-year coverage, but sort by date
        params = {
            "q": search_query,
            "count": limit,
            "sort": "date"  # Sort by date descending (newest first)
        }
        
        response = requests.get(
            "https://api.search.brave.com/res/v1/news/search",
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": os.environ.get("BRAVE_SEARCH_API_KEY", "")
            },
            params=params,
            timeout=10
        )
        
        if response.status_code == 200:
            results = response.json()
            articles = []
            
            for result in results.get("results", []):
                article_url = result.get("url")
                
                # Fetch full article content
                full_content = ""
                try:
                    article_text = extract_text_from_website(article_url)
                    if article_text:
                        full_content = article_text[:20000]  # Store up to 20k chars
                except Exception as e:
                    print(f"Could not fetch full content from {article_url}: {e}")
                
                article = {
                    "title": result.get("title"),
                    "url": article_url,
                    "description": result.get("description"),
                    "summary": result.get("description"),  # Brief summary
                    "content": full_content,  # Full article text
                    "age": result.get("age"),
                    "source": result.get("meta_url", {}).get("hostname", "")
                }
                articles.append(article)
            
            print(f"Found {len(articles)} news articles")
            return articles
            
    except Exception as e:
        print(f"News search failed: {e}")
        return []

def categorize_news_article(title, content):
    """Categorize news article by type using AI"""
    
    # Skip if both title and content are empty
    if not title and not content:
        return 'general'
    
    client = get_client()
    
    # Use title and first part of content for categorization
    text_sample = f"{title}\n\n{content[:500]}" if content else title
    
    prompt = f"""Categorize this news article into ONE of these types:
- funding: Articles about funding rounds, investments, capital raising
- announcement: Company announcements, new products, services, features
- event: Events, conferences, competitions, awards, partnerships
- general: General news, interviews, profiles

Article:
{text_sample}

Return only the category name (funding/announcement/event/general)."""
    
    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[{"role": "user", "content": prompt}],
            temperature=0.3
        )
        
        category = response.choices[0].message.content.strip().lower()
        
        # Validate category
        valid_categories = ['funding', 'announcement', 'event', 'general']
        if category in valid_categories:
            return category
        else:
            return 'general'
            
    except Exception as e:
        print(f"Categorization failed: {e}")
        return 'general'

def extract_contact_info(website_url):
    """Extract email and phone from company website using AI"""
    
    print(f"Extracting contact info from: {website_url}")
    
    # Validate URL
    is_valid, error_msg = validate_url_safe(website_url)
    if not is_valid:
        return None
    
    # Extract text from website with multi-page crawling
    website_text = extract_text_from_website(website_url)
    
    if not website_text:
        return None
    
    # Use AI to extract contact info
    client = get_client()
    
    prompt = f"""Extract contact information from this company website:

{website_text[:8000]}

Return a JSON object with:
{{
    "email": "Contact email address or null",
    "phone": "Phone number or null"
}}

Only extract if clearly visible. Use null if not found."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a contact information extractor. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        contact_data = json.loads(content)
        
        # Filter out null/empty values
        result = {k: v for k, v in contact_data.items() if v}
        
        if result:
            print(f"Extracted contact info: {result}")
            return result
        
        return None
        
    except Exception as e:
        print(f"Contact extraction failed: {e}")
        return None

def extract_contact_from_news(articles, company_name):
    """Extract email and phone from news articles about the company using AI"""
    
    if not articles:
        return None
    
    # Combine news articles text (use first 10 articles for better coverage)
    news_text = ""
    for i, article in enumerate(articles[:10]):
        news_text += f"\nArticle {i+1}: {article.get('title', '')} - {article.get('description', '')} - {article.get('summary', '')}"
    
    if not news_text.strip():
        return None
    
    client = get_client()
    
    prompt = f"""Extract contact information for "{company_name}" from these news articles:

{news_text[:12000]}

Return a JSON object with:
{{
    "email": "Contact email address or null",
    "phone": "Phone number or null"
}}

Only extract if clearly mentioned in the articles. Use null if not found."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a contact information extractor. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        contact_data = json.loads(content)
        
        # Filter out null/empty values
        result = {k: v for k, v in contact_data.items() if v}
        
        if result:
            print(f"Extracted contact info from news: {result}")
            return result
        
        return None
        
    except Exception as e:
        print(f"Contact extraction from news failed: {e}")
        return None

def extract_founders_from_news(articles, company_name, entity_type='Startup'):
    """Extract founders/partners from news articles about the company using AI"""
    
    if not articles:
        return []
    
    # Combine ALL news articles text - USE CONTENT (full article body)
    news_text = ""
    for i, article in enumerate(articles):
        # Get the full article content
        article_text = article.get('content', '')
        
        # Clean out template junk
        article_text = re.sub(r'Verify Your Email Address.*?Send Email Verification', '', article_text, flags=re.DOTALL)
        article_text = re.sub(r'\{\{.*?\}\}', '', article_text)  # Remove {{name}}, {{round}}, etc.
        article_text = re.sub(r'ADVERTISEMENT - CONTINUE READING BELOW', '', article_text)
        article_text = re.sub(r'Pro Connect Membership.*?e27 Pro membership', '', article_text, flags=re.DOTALL)
        article_text = re.sub(r'RECOMMENDED POSTS.*?View all (Posts|Startups)', '', article_text, flags=re.DOTALL)
        
        news_text += f"\nArticle {i+1}: {article.get('title', '')} - {article_text.strip()}"
    
    if not news_text.strip():
        return []
    
    # DEBUG: Print what we're sending to AI
    print(f"DEBUG - News text being sent to AI for {company_name} ({len(articles)} articles):")
    print(f"Total length: {len(news_text)} chars")
    print(news_text[:800])
    
    client = get_client()
    
    # Different prompts based on entity type
    if entity_type == 'VC':
        role_label = "all team members at all levels"
        role_instruction = "Managing Partner, General Partner, Partner, Venture Partner, Principal, Associate, Analyst, Investment Manager, Director, or any other team role"
    elif entity_type == 'Angel':
        role_label = "angel investor or individual"
        role_instruction = "Angel Investor, Individual Investor, or Investor"
    else:
        role_label = "all key people at all levels"
        role_instruction = "Founder, Co-Founder, CEO, CTO, CFO, COO, CMO, CPO, VP, SVP, EVP, Director, Senior Manager, Manager, Head of, Lead, or any other key position"
    
    prompt = f"""Extract ALL {role_label} for {company_name} from these news articles. Include executives, managers, directors, VPs, leads, and any other important team members mentioned.

{news_text[:12000]}

Return a JSON array of people with their roles:
[
    {{"name": "Person Name", "roles": ["{role_instruction}"]}},
    ...
]

Rules:
- Extract ALL key people at ALL levels (C-level, VPs, directors, managers, heads, leads, associates, analysts, etc.)
- Only extract people clearly associated with {company_name}
- Extract specific roles as array: ["CEO"], ["VP Engineering", "Co-Founder"], ["Marketing Manager"], ["Senior Associate"], etc.
- Include managers, directors, VPs, associates - not just founders/C-level
- Skip generic mentions or people from other companies
- Return empty array [] if no key people found
- Names must be real full names (first + last name)
- Multiple roles per person should be in the roles array

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": f"Extract {role_label} from news articles. Return valid JSON array only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        founders_data = json.loads(content)
        
        # DEBUG: Print what AI returned
        print(f"DEBUG - AI returned for {company_name}: {founders_data}")
        
        if isinstance(founders_data, list):
            print(f"Extracted {len(founders_data)} {role_label} from news for {company_name}")
            return founders_data
        
        return []
        
    except Exception as e:
        print(f"Founder extraction from news failed: {e}")
        return []

def extract_funding_from_news(articles, company_name):
    """Extract funding information from news articles using AI"""
    
    if not articles:
        return []
    
    # Combine ALL news articles
    news_text = ""
    for i, article in enumerate(articles):
        news_text += f"\nArticle {i+1}: {article.get('title', '')} - {article.get('description', '')}"
    
    if not news_text.strip():
        return []
    
    print(f"Extracting funding from {len(articles)} articles for {company_name}")
    
    client = get_client()
    
    prompt = f"""Extract funding rounds ONLY if {company_name} is explicitly stated as receiving the funding.

{news_text[:6000]}

Return a JSON array of funding rounds:
[
    {{
        "round_name": "Seed, Series A, Series B, etc.",
        "amount": amount as number (in USD) or null,
        "currency": "USD" or other currency code,
        "date": "YYYY-MM-DD or YYYY or null",
        "valuation": valuation as number (in USD) or null
    }},
    ...
]

CRITICAL VALIDATION RULES:
- ONLY extract if article explicitly states "{company_name} raised", "{company_name} secured", "{company_name} closed", or similar
- DO NOT extract from generic articles about funding (e.g., "How Series B works", "Top startups funded by...")
- DO NOT extract from lists of multiple companies unless {company_name} is specifically mentioned
- The company name MUST appear in the same sentence or paragraph as the funding amount
- Skip articles that just mention funding rounds in general
- Return empty array [] if {company_name} is not the specific recipient

If uncertain whether {company_name} received the funding, return empty array [].

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract funding information from news. Return valid JSON array only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        funding_data = json.loads(content)
        
        if isinstance(funding_data, list):
            print(f"Extracted {len(funding_data)} funding rounds from news for {company_name}")
            return funding_data
        
        return []
        
    except Exception as e:
        print(f"Funding extraction from news failed: {e}")
        return []

def extract_investors_from_news(articles, company_name):
    """Extract investors from news articles using AI"""
    
    if not articles:
        return []
    
    # Combine ALL news articles
    news_text = ""
    for i, article in enumerate(articles):
        news_text += f"\nArticle {i+1}: {article.get('title', '')} - {article.get('description', '')}"
    
    if not news_text.strip():
        return []
    
    print(f"Extracting investors from {len(articles)} articles for {company_name}")
    
    client = get_client()
    
    prompt = f"""Extract investors ONLY if they explicitly invested in {company_name} according to these articles:

{news_text[:6000]}

Return a JSON array of investors:
[
    {{
        "name": "Investor/VC name",
        "type": "VC or Angel or Government"
    }},
    ...
]

CRITICAL VALIDATION RULES:
- ONLY extract if article explicitly states the investor invested in {company_name}
- Must say "{company_name} raised from [Investor]" or "led by [Investor]" or similar
- DO NOT extract from generic lists (e.g., "Top startups funded by Sequoia, a16z...")
- DO NOT extract investors mentioned in other contexts (portfolio lists, general mentions)
- The investor name MUST be directly connected to {company_name}'s funding in the article
- Skip articles that just list investors without specifying {company_name}
- Return empty array [] if no clear investment connection to {company_name}

If uncertain whether the investor actually invested in {company_name}, return empty array [].

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract investor information from news. Return valid JSON array only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        investors_data = json.loads(content)
        
        if isinstance(investors_data, list):
            print(f"Extracted {len(investors_data)} investors from news for {company_name}")
            return investors_data
        
        return []
        
    except Exception as e:
        print(f"Investor extraction from news failed: {e}")
        return []

def extract_portfolio_companies_from_website(vc_website_url, vc_name=None):
    """Extract portfolio companies from VC website"""
    
    vc_identifier = vc_name if vc_name else vc_website_url
    print(f"Extracting portfolio from website for {vc_identifier}: {vc_website_url}")
    
    # Validate URL
    is_valid, error_msg = validate_url_safe(vc_website_url)
    if not is_valid:
        return []
    
    try:
        # Look for portfolio/companies/investments pages
        portfolio_keywords = ['portfolio', 'companies', 'investments', 'our-companies', 'our-portfolio']
        
        response = requests.get(vc_website_url, timeout=10, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        
        if response.status_code != 200:
            return []
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Find portfolio page links
        portfolio_links = []
        for link in soup.find_all('a', href=True):
            href = link['href'].lower()
            if any(keyword in href for keyword in portfolio_keywords):
                full_url = requests.compat.urljoin(vc_website_url, link['href'])
                portfolio_links.append(full_url)
        
        # Extract text from portfolio pages
        portfolio_text = ""
        for portfolio_url in portfolio_links[:3]:  # Check first 3 portfolio pages
            try:
                portfolio_response = requests.get(portfolio_url, timeout=10, headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                })
                if portfolio_response.status_code == 200:
                    portfolio_soup = BeautifulSoup(portfolio_response.text, 'html.parser')
                    portfolio_text += portfolio_soup.get_text(separator=' ', strip=True)[:4000]
            except:
                continue
        
        if not portfolio_text:
            # If no portfolio page, try main page
            portfolio_text = soup.get_text(separator=' ', strip=True)[:4000]
        
        # Use AI to extract company names
        client = get_client()
        
        prompt = f"""Extract portfolio company names from this VC website text:

{portfolio_text[:6000]}

Return a JSON array of company names:
["Company 1", "Company 2", ...]

Rules:
- Extract only company names from portfolio/investments section
- Skip investor names, VC names, or unrelated mentions
- Return empty array [] if no portfolio companies found

Return valid JSON only."""

        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract portfolio company names from text. Return valid JSON array only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        companies = json.loads(content)
        
        if isinstance(companies, list):
            print(f"Extracted {len(companies)} portfolio companies from website")
            return companies
        
        return []
        
    except Exception as e:
        print(f"Portfolio extraction from website failed: {e}")
        return []

def extract_portfolio_companies_from_news(articles, vc_name):
    """Extract portfolio companies from news articles about a VC"""
    
    if not articles:
        return []
    
    # Combine news articles
    news_text = ""
    for i, article in enumerate(articles[:5]):
        news_text += f"\nArticle {i+1}: {article.get('title', '')} - {article.get('description', '')}"
    
    if not news_text.strip():
        return []
    
    client = get_client()
    
    prompt = f"""Extract portfolio companies that {vc_name} invested in from these news articles:

{news_text[:6000]}

Return a JSON array of company names:
["Company 1", "Company 2", ...]

Rules:
- Only extract companies that {vc_name} invested in
- Skip other VCs or investors
- Return empty array [] if no portfolio companies found

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract portfolio companies from news. Return valid JSON array only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        companies = json.loads(content)
        
        if isinstance(companies, list):
            print(f"Extracted {len(companies)} portfolio companies from news for {vc_name}")
            return companies
        
        return []
        
    except Exception as e:
        print(f"Portfolio extraction from news failed: {e}")
        return []

def extract_sector_from_news(articles, company_name):
    """Extract company sector/industry from news articles using AI"""
    
    if not articles:
        return []
    
    # Combine news articles text
    news_text = ""
    for i, article in enumerate(articles[:5]):
        news_text += f"\nArticle {i+1}: {article.get('title', '')} - {article.get('description', '')}"
    
    if not news_text.strip():
        return []
    
    client = get_client()
    
    prompt = f"""Extract the industry sectors for {company_name} from these news articles:

{news_text[:6000]}

Return a JSON array of 1-3 most relevant sectors:
["Primary Sector", "Secondary Sector"]

Common sectors: Fintech, Healthtech, E-commerce, SaaS, AI/ML, Edtech, Agritech, Logistics, etc.

Rules:
- Extract only the most relevant sectors (max 3)
- Use standard industry terms
- Return empty array [] if sector unclear

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract company sectors from news. Return valid JSON array only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        sectors = json.loads(content)
        
        if isinstance(sectors, list):
            print(f"Extracted sectors from news for {company_name}: {sectors}")
            return sectors
        
        return []
        
    except Exception as e:
        print(f"Sector extraction from news failed: {e}")
        return []

def extract_year_founded_from_news(articles, company_name):
    """Extract company founding year from news articles using AI"""
    
    if not articles:
        return None
    
    # Combine news articles text (use full content if available, fall back to summary)
    news_text = ""
    for i, article in enumerate(articles[:10]):  # Check up to 10 articles
        content = article.get('content', '') or article.get('summary', '') or article.get('description', '')
        news_text += f"\nArticle {i+1}: {article.get('title', '')} - {content[:500]}"
    
    if not news_text.strip():
        return None
    
    client = get_client()
    
    prompt = f"""Extract the founding year for {company_name} from these news articles:

{news_text[:8000]}

Return ONLY the year as a 4-digit number (e.g., 2020) or null if not found.

Look for phrases like:
- "founded in 2020"
- "established in 2020"
- "started in 2020"
- "launched in 2020"
- "since 2020"

Return valid JSON: {{"year": 2020}} or {{"year": null}}"""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract founding year from news. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        data = json.loads(content)
        year = data.get('year')
        
        if year and isinstance(year, int) and 1900 <= year <= 2030:
            print(f"Extracted founding year from news for {company_name}: {year}")
            return year
        
        return None
        
    except Exception as e:
        print(f"Year founded extraction from news failed: {e}")
        return None

def extract_address_from_website(website_url):
    """Extract address, city, country from company website using AI with multi-page crawling"""
    
    print(f"Extracting address from: {website_url}")
    
    # Validate URL
    is_valid, error_msg = validate_url_safe(website_url)
    if not is_valid:
        return None
    
    # Keywords for pages that might contain address info
    address_keywords = ['about', 'contact', 'location', 'office', 'company', 'find-us', 'reach-us', 'sales', 'contact-sales', 'contactsales', 'contact_sales']
    
    print(f"Crawling {website_url} for address information...")
    
    # Get main page
    try:
        response = requests.get(website_url, timeout=10, headers={
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        })
        
        if response.status_code != 200:
            print(f"Failed to fetch main page: {response.status_code}")
            return None
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Find relevant page links
        relevant_links = []
        for link in soup.find_all('a', href=True):
            href = link['href'].lower()
            # Check if link contains address-related keywords
            if any(keyword in href for keyword in address_keywords):
                full_url = requests.compat.urljoin(website_url, link['href'])
                if full_url not in relevant_links and full_url.startswith('http'):
                    relevant_links.append(full_url)
        
        print(f"Found {len(relevant_links)} relevant pages to check: {relevant_links[:5]}")
        
        # Crawl pages and collect text (prioritize relevant pages, fallback to main)
        all_text = ""
        pages_checked = 0
        
        # First, check relevant pages
        for page_url in relevant_links[:5]:  # Check first 5 relevant pages
            try:
                page_response = requests.get(page_url, timeout=10, headers={
                    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
                })
                
                if page_response.status_code == 200:
                    page_soup = BeautifulSoup(page_response.text, 'html.parser')
                    # Increased from 4000 to 8000 to capture more text (address often in footer)
                    page_text = page_soup.get_text(separator=' ', strip=True)[:8000]
                    all_text += f"\n\n--- Content from {page_url} ---\n{page_text}"
                    pages_checked += 1
                    print(f"✓ Extracted text from {page_url}")
                else:
                    print(f"✗ Failed to fetch {page_url}: {page_response.status_code}")
            except Exception as e:
                print(f"Error fetching {page_url}: {e}")
                continue
        
        # If no relevant pages worked, use main page
        if pages_checked == 0:
            main_text = soup.get_text(separator=' ', strip=True)[:8000]
            all_text = f"--- Main page content ---\n{main_text}"
            print("Using main page content as fallback")
        
        if not all_text.strip():
            print("No content extracted from any page")
            return None
        
        # Increased total AI input from 12000 to 16000 characters to handle more pages
        combined_text = all_text[:16000]
        
    except Exception as e:
        print(f"Error crawling website: {e}")
        return None
    
    # Use AI to extract address
    client = get_client()
    
    prompt = f"""Extract address information from this company website content:

{combined_text}

Return a JSON object with:
{{
    "address": "Full street address or null",
    "city": "City name or null",
    "country": "Country name or null"
}}

Rules:
- Look for physical office address, headquarters, or contact address
- Address should include street name/number if available
- Only extract if clearly visible in text
- Use null if not found
- Check footer, contact sections, about pages carefully

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are an address extractor. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        address_data = json.loads(content)
        
        # Filter out null/empty values
        result = {k: v for k, v in address_data.items() if v}
        
        if result:
            print(f"Extracted address: {result}")
            return result
        
        print("No address found in website")
        return None
        
    except Exception as e:
        print(f"Address extraction failed: {e}")
        return None

def search_for_web_results(company_name, context="", result_count=8):
    """Search for company using web search and return top results for user selection"""
    
    # Build search query
    search_query = f'"{company_name}"'
    if context:
        search_query += f" {context}"
    else:
        search_query += " company profile website information"
    
    print(f"Web searching for: {search_query}")
    
    try:
        response = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": os.environ.get("BRAVE_SEARCH_API_KEY", "")
            },
            params={
                "q": search_query,
                "count": result_count
            },
            timeout=10
        )
        
        if response.status_code == 200:
            results = response.json()
            search_results = []
            
            # Blocked domains to skip
            blocked_domains = ['crunchbase.com', 'tracxn.com', 'pitchbook.com']
            
            for result in results.get("web", {}).get("results", []):
                url = result.get("url", "")
                
                # Skip blocked domains
                if any(domain in url.lower() for domain in blocked_domains):
                    print(f"Skipping blocked domain: {url}")
                    continue
                
                result_data = {
                    "title": result.get("title"),
                    "url": url,
                    "description": result.get("description"),
                    "domain": result.get("meta_url", {}).get("hostname", "")
                }
                search_results.append(result_data)
            
            print(f"Found {len(search_results)} web search results")
            return search_results[:result_count]
            
    except Exception as e:
        print(f"Web search failed: {e}")
    
    return []

# Alias for backward compatibility
def get_web_search_options(company_name, sector="", country="", entity_type="", website_url="", result_count=8):
    """Alias for search_for_web_results with additional context parameters"""
    context_parts = []
    
    # Extract domain from website URL to help disambiguate generic company names
    if website_url:
        try:
            from urllib.parse import urlparse
            domain = urlparse(website_url).netloc or urlparse(website_url).path
            domain = domain.replace('www.', '')
            if domain:
                context_parts.append(domain)
        except:
            pass
    
    if sector:
        if isinstance(sector, list):
            context_parts.extend(sector)
        else:
            context_parts.append(sector)
    if country:
        context_parts.append(country)
    
    context = " ".join(context_parts) if context_parts else ""
    return search_for_web_results(company_name, context, result_count)

def search_web_for_company(company_name, sector="", country="", entity_type="", website_url=""):
    """Search web and automatically extract data from the best result"""
    # Get web search results
    search_results = get_web_search_options(company_name, sector, country, entity_type, website_url, result_count=5)
    
    if not search_results:
        return None
    
    # Try the first result (usually the most relevant)
    best_result = search_results[0]
    url = best_result.get('url')
    
    if not url:
        return None
    
    # Extract data from the selected URL
    return extract_from_selected_url(url, company_name, entity_type)

def extract_from_selected_url(url, company_name, entity_type='Startup'):
    """Extract company information from a user-selected web search result URL"""
    
    print(f"Extracting from selected URL: {url}")
    
    # Validate URL
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        return {"error": error_msg}
    
    # Extract text from URL
    website_text = extract_text_from_website(url)
    
    # If normal extraction failed, try screenshot OCR fallback
    if not website_text:
        print(f"Normal extraction failed, trying screenshot OCR fallback for: {url}")
        try:
            from screenshot_ocr import capture_screenshot, extract_text_from_screenshot
            screenshot_base64 = capture_screenshot(url)
            if screenshot_base64:
                screenshot_text = extract_text_from_screenshot(screenshot_base64, extraction_type='general')
                if screenshot_text:
                    website_text = screenshot_text
                    print(f"Successfully extracted text via screenshot OCR")
        except Exception as e:
            print(f"Screenshot OCR fallback failed: {e}")
        
    if not website_text:
        return {"error": "Failed to extract text from URL"}
    
    # Use AI to extract information
    client = get_client()
    
    # Different prompts based on entity type
    if entity_type == 'VC':
        extraction_fields = """{{
    "description": "Brief description of the VC firm",
    "website_url": "Official website URL or null",
    "year_founded": year as integer or null,
    "country": "Country name or null",
    "city": "City name or null",
    "address": "Physical address or null",
    "email": "Contact email or null",
    "phone": "Phone number or null"
}}"""
    elif entity_type == 'Angel':
        extraction_fields = """{{
    "description": "Brief description of the angel investor",
    "website_url": "Official website or LinkedIn URL or null",
    "country": "Country name or null",
    "city": "City name or null",
    "email": "Contact email or null",
    "phone": "Phone number or null"
}}"""
    else:  # Startup
        extraction_fields = """{{
    "description": "A concise 1-2 sentence description",
    "website_url": "Official website URL or null",
    "sector": ["Primary sector", "Secondary sector (if applicable)"],
    "year_founded": year as integer or null,
    "country": "Country name or null",
    "city": "City name or null",
    "address": "Physical address or null",
    "email": "Contact email or null",
    "phone": "Phone number or null"
}}"""
    
    prompt = f"""Extract information about {company_name} from this web page:

{website_text[:8000]}

Return a JSON object with:
{extraction_fields}

Important:
- Look for the official website URL in the content
- For website_url, extract the actual company website (not the current page URL)
- Check for links, mentions, or references to their official site
- If a field cannot be determined, use null
- For sectors, list up to 2 most relevant ones

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a company information extractor. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        data = json.loads(content)
        data['source'] = 'Web Search'
        data['source_url'] = url  # Track which URL was used
        
        # If no website_url was extracted, use the source URL (it's likely the official website)
        if not data.get('website_url') and url:
            # Clean the URL to get the domain
            from urllib.parse import urlparse
            parsed = urlparse(url)
            base_url = f"{parsed.scheme}://{parsed.netloc}"
            data['website_url'] = base_url
            print(f"Auto-populated website_url from source: {base_url}")
        
        print(f"Successfully extracted from URL: {data}")
        return data
        
    except Exception as e:
        print(f"Extraction from URL failed: {e}")
        return {"error": f"Extraction failed: {e}"}

def extract_people_with_roles_from_url(url, company_name, entity_type='Startup'):
    """Extract people with roles from a selected URL"""
    
    print(f"Extracting people from URL: {url}")
    
    # Validate URL
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        return []
    
    # Extract text from URL
    website_text = extract_text_from_website(url)
    
    if not website_text:
        return []
    
    client = get_client()
    
    # Different prompts based on entity type
    if entity_type == 'VC':
        role_label = "all team members at all levels"
        role_instruction = "Managing Partner, General Partner, Partner, Venture Partner, Principal, Associate, Analyst, Investment Manager, Director, or any other team role"
    elif entity_type == 'Angel':
        role_label = "angel investor or individual"
        role_instruction = "Angel Investor, Individual Investor, or Investor"
    else:
        role_label = "all key people at all levels"
        role_instruction = "Founder, Co-Founder, CEO, CTO, CFO, COO, CMO, CPO, VP, SVP, EVP, Director, Senior Manager, Manager, Head of, Lead, or any other key position"
    
    prompt = f"""Extract ALL {role_label} for {company_name} from this web page. Include executives, managers, directors, VPs, leads, and any other important team members mentioned.

{website_text[:6000]}

Return a JSON array of people with their roles:
[
    {{"name": "Person Name", "role": "{role_instruction}"}},
    ...
]

Rules:
- Extract ALL key people at ALL levels (C-level, VPs, directors, managers, heads, leads, associates, analysts, etc.)
- Only extract people clearly associated with {company_name}
- Extract specific roles: {role_instruction}
- Include managers, directors, VPs, associates - not just founders/C-level
- Skip generic mentions or people from other companies
- Return empty array [] if no key people found
- Names must be real full names (first + last name)

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": f"Extract {role_label} from web pages. Return valid JSON array only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        people_data = json.loads(content)
        
        if isinstance(people_data, list):
            print(f"Extracted {len(people_data)} {role_label} from URL for {company_name}")
            return people_data
        
        return []
        
    except Exception as e:
        print(f"People extraction from URL failed: {e}")
        return []

def resolve_primary_company(url):
    """
    Resolve the primary company associated with a URL based on domain matching.
    Returns: (company_id, company_name, confidence_score)
    """
    try:
        # Extract domain from URL
        parsed_url = urlparse(url)
        domain = parsed_url.netloc.lower()
        
        # Remove www. prefix
        if domain.startswith('www.'):
            domain = domain[4:]
        
        print(f"Resolving primary company for domain: {domain}")
        
        # Import database connection here to avoid circular imports
        import psycopg2
        from psycopg2.extras import RealDictCursor
        
        conn = psycopg2.connect(os.environ.get('DATABASE_URL'))
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Try exact domain match first
        cur.execute("""
            SELECT id, name, website_url 
            FROM companies 
            WHERE LOWER(website_url) LIKE %s
            LIMIT 1
        """, (f'%{domain}%',))
        
        result = cur.fetchone()
        cur.close()
        conn.close()
        
        if result:
            print(f"✓ Resolved primary company: {result['name']} (ID: {result['id']}) with confidence 0.95")
            return (result['id'], result['name'], 0.95)
        
        print(f"✗ No primary company found for domain: {domain}")
        return (None, None, 0.0)
        
    except Exception as e:
        print(f"Error resolving primary company: {e}")
        return (None, None, 0.0)

def extract_companies_with_ai(article_text, source_url='pasted_text'):
    """Extract companies from plain text using AI (for pasted article content)"""
    
    print(f"Extracting companies from pasted text (source: {source_url})")
    
    if not article_text:
        return {"error": "No text provided"}
    
    # Use AI to extract companies and people
    client = get_client()
    
    prompt = f"""Extract ALL companies mentioned in this article along with their key people AND any acquisition/investment relationships AND comprehensive business intelligence.

Article:
{article_text[:8000]}

FIRST, extract the article title (the headline or main title of this content).

For EACH company that has a SIGNIFICANT role in the article, extract:
1. Company name
2. Entity type (Startup, VC, or Angel)
3. Brief description (1 sentence)
4. Role in the article (e.g., "raised funding", "led investment", "acquired company", "partnered with X")
5. Key people associated with this company in the article (founders, CEOs, partners, VPs, executives)
6. Mission statement (if mentioned)
7. Vision statement (if mentioned)
8. Financial highlights (revenue, funding, valuation, growth metrics)
9. Board members (name, title, background)
10. Top customers/clients (if mentioned)
11. Strategic partnerships (if mentioned)
12. Target market/audience (if mentioned)
13. VC statistics (for VCs/Angels only: AUM, fund size, check size, stages, exits)

ALSO detect these types of relationships:
- INVESTMENT: If VC/Angel invested in a startup → record "investment" relationship
- ACQUISITION: If Company A acquired/bought Company B → record "acquisition" relationship
- PARTNERSHIP: If Company A partnered/collaborated/formed alliance with Company B → record "partnership" relationship AND extract Company B as a separate entity

IMPORTANT - Only extract companies if they:
- Are the main subject of the article, OR
- Made an investment/acquisition, OR
- Have an explicit partnership relationship stated (e.g., "partnered with", "collaborated with", "formed alliance with", "strategic partnership with")
- Do NOT extract companies that are just casually mentioned or listed in passing

Return JSON:
{{
    "article_title": "The title/headline of the article",
    "companies": [
        {{
            "name": "Company Name",
            "entity_type": "Startup or VC or Angel",
            "description": "Brief 1-sentence description",
            "role_in_article": "What they did in the article",
            "mission": "Company mission statement or null",
            "vision": "Company vision statement or null",
            "financial_highlights": {{
                "revenue": "Revenue figures or null",
                "funding": "Total funding raised or null",
                "valuation": "Company valuation or null",
                "growth_metrics": "Growth rate/metrics or null",
                "other_metrics": {{"key": "value"}} or null
            }},
            "board_members": [
                {{"name": "Full Name", "title": "Board Position", "background": "Brief background or null"}},
                ...
            ],
            "top_customers": ["Customer 1", "Customer 2", ...] or null,
            "partnerships": ["Partner 1", "Partner 2", ...] or null,
            "target_market": "Description of target market or null",
            "vc_stats": {{
                "aum": "Assets Under Management (e.g., '$500M AUM') or null",
                "fund_size": "Current/latest fund size (e.g., 'Fund III: $200M') or null",
                "check_size": "Typical investment amount (e.g., '$1M-$5M') or null",
                "investment_stages": ["Seed", "Series A", "Series B", ...] or null,
                "geographic_focus": ["North America", "Southeast Asia", ...] or null,
                "investments_per_year": number of investments per year as integer or null,
                "exit_count": total number of exits as integer or null,
                "notable_exits": ["Company 1 (acquired by X)", "Company 2 (IPO)", ...] or null
            }},
            "people": [
                {{"name": "Full Name", "roles": ["Founder", "CEO"]}},
                ...
            ]
        }},
        ...
    ],
    "relationships": [
        {{
            "company_a": "First Company Name",
            "company_b": "Second Company Name",
            "relationship_type": "investment or acquisition or partnership",
            "description": "Brief description of the relationship"
        }},
        ...
    ]
}}

Rules:
- Extract companies that are main subjects OR involved in investment/acquisition/partnership relationships
- For VCs/Angels: Extract Partners, Managing Partners, GPs, Investment Directors
- For Startups: Extract Founders, Co-Founders, CEO, CTO, CFO, COO, VPs, key executives
- People must be clearly associated with their company
- Use empty array [] if no people found for a company
- Names must be real full names
- Put ALL roles for each person in the "roles" array (e.g., ["Co-Founder", "CEO"] if someone has both titles)
- For relationships:
  * "investment": VC/Angel invested in startup (company_a = investor, company_b = startup)
  * "acquisition": Company A acquired/bought Company B (company_a = acquirer, company_b = acquired)
  * "partnership": Company A partnered with Company B - MUST have explicit partnership language ("partnered with", "strategic partnership", "alliance", "collaboration agreement")
- CRITICAL: BOTH companies in ANY relationship (investment, acquisition, OR partnership) MUST be extracted as SEPARATE entities in the companies array
- Example: If "Transcelestial partnered with Finsi" → extract BOTH Transcelestial AND Finsi in companies array, PLUS add partnership in relationships array
- Use empty array [] for relationships if none found
- Extract financial data, board members, customers, partnerships, mission/vision ONLY if explicitly mentioned in the article
- For VC/investor entities, extract vc_stats ONLY if explicitly mentioned. Leave all vc_stats fields null for non-VC entities
- Use null for any field not found in the article
- For financial_highlights, extract specific numbers with units (e.g., "$10M revenue", "Series A $5M", "200%% YoY growth")

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract companies and people from articles. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        data = json.loads(content)
        
        # Handle both old format (array) and new format (object with companies key)
        if isinstance(data, list):
            # Old format: direct array of companies (backward compatibility)
            companies = data
            relationships = []
            article_title = None
        elif isinstance(data, dict) and 'companies' in data:
            # New format: object with companies array and optional relationships
            companies = data['companies']
            # Support both old "acquisitions" and new "relationships" keys
            relationships = data.get('relationships', data.get('acquisitions', []))
            article_title = data.get('article_title')
        else:
            return {"error": "AI returned invalid format"}
        
        if not isinstance(companies, list):
            return {"error": "AI returned invalid companies format"}
        
        return {
            "companies": companies,
            "relationships": relationships,
            "article_title": article_title,
            "total_found": len(companies),
            "source": source_url
        }
        
    except json.JSONDecodeError as e:
        return {"error": f"Failed to parse AI response: {e}"}
    except Exception as e:
        return {"error": f"Extraction failed: {e}"}

def extract_companies_from_article(article_url):
    """Extract companies and their key people mentioned in an article"""
    
    print(f"Extracting companies from article: {article_url}")
    
    # Validate URL
    is_valid, error_msg = validate_url_safe(article_url)
    if not is_valid:
        return {"error": error_msg}
    
    # Extract title from article
    article_title = extract_title_from_website(article_url)
    if not article_title:
        article_title = article_url.split('/')[-1] or 'Article'
    
    # Extract text from article
    article_text = extract_text_from_website(article_url)
    
    # If normal extraction failed, try screenshot OCR fallback
    if not article_text:
        print(f"Normal extraction failed, trying screenshot OCR fallback for article: {article_url}")
        try:
            from screenshot_ocr import capture_screenshot, extract_text_from_screenshot
            screenshot_base64 = capture_screenshot(article_url)
            if screenshot_base64:
                screenshot_text = extract_text_from_screenshot(screenshot_base64, extraction_type='general')
                if screenshot_text:
                    article_text = screenshot_text
                    print(f"Successfully extracted article text via screenshot OCR")
        except Exception as e:
            print(f"Screenshot OCR fallback failed: {e}")
    
    if not article_text:
        return {"error": "Failed to extract text from article"}
    
    # Resolve primary company from URL domain
    primary_company_id, primary_company_name, confidence = resolve_primary_company(article_url)
    
    # Use AI to extract companies and people
    client = get_client()
    
    # Build context-aware prompt
    primary_context = ""
    if primary_company_name:
        primary_context = f"""
IMPORTANT: This article is from {primary_company_name}'s website ({article_url}).
- The PRIMARY company is: {primary_company_name}
- Any people mentioned WITHOUT a specific company affiliation should be linked to {primary_company_name}
- Only link people to OTHER companies if explicitly stated (e.g., "previously worked at X", "from Company Y")
"""
    
    prompt = f"""Extract ALL companies mentioned in this article along with their key people AND any acquisition/investment relationships AND comprehensive business intelligence.
{primary_context}
Article:
{article_text[:8000]}

For EACH company that has a SIGNIFICANT role in the article, extract:
1. Company name
2. Entity type (Startup, VC, or Angel)
3. Brief description (1 sentence)
4. Role in the article (e.g., "raised funding", "led investment", "acquired company", "partnered with X")
5. Key people associated with this company in the article (founders, CEOs, partners, VPs, executives)
6. Mission statement (if mentioned)
7. Vision statement (if mentioned)
8. Financial highlights (revenue, funding, valuation, growth metrics)
9. Board members (name, title, background)
10. Top customers/clients (if mentioned)
11. Strategic partnerships (if mentioned)
12. Target market/audience (if mentioned)
13. VC statistics (for VCs/Angels only: AUM, fund size, check size, stages, exits)

ALSO detect these types of relationships:
- INVESTMENT: If VC/Angel invested in a startup → record "investment" relationship
- ACQUISITION: If Company A acquired/bought Company B → record "acquisition" relationship
- PARTNERSHIP: If Company A partnered/collaborated/formed alliance with Company B → record "partnership" relationship AND extract Company B as a separate entity

IMPORTANT - Only extract companies if they:
- Are the main subject of the article, OR
- Made an investment/acquisition, OR
- Have an explicit partnership relationship stated (e.g., "partnered with", "collaborated with", "formed alliance with", "strategic partnership with")
- Do NOT extract companies that are just casually mentioned or listed in passing

Return JSON:
{{
    "companies": [
        {{
            "name": "Company Name",
            "entity_type": "Startup or VC or Angel",
            "description": "Brief 1-sentence description",
            "role_in_article": "What they did in the article",
            "mission": "Company mission statement or null",
            "vision": "Company vision statement or null",
            "financial_highlights": {{
                "revenue": "Revenue figures or null",
                "funding": "Total funding raised or null",
                "valuation": "Company valuation or null",
                "growth_metrics": "Growth rate/metrics or null",
                "other_metrics": {{"key": "value"}} or null
            }},
            "board_members": [
                {{"name": "Full Name", "title": "Board Position", "background": "Brief background or null"}},
                ...
            ],
            "top_customers": ["Customer 1", "Customer 2", ...] or null,
            "partnerships": ["Partner 1", "Partner 2", ...] or null,
            "target_market": "Description of target market or null",
            "vc_stats": {{
                "aum": "Assets Under Management (e.g., '$500M AUM') or null",
                "fund_size": "Current/latest fund size (e.g., 'Fund III: $200M') or null",
                "check_size": "Typical investment amount (e.g., '$1M-$5M') or null",
                "investment_stages": ["Seed", "Series A", "Series B", ...] or null,
                "geographic_focus": ["North America", "Southeast Asia", ...] or null,
                "investments_per_year": number of investments per year as integer or null,
                "exit_count": total number of exits as integer or null,
                "notable_exits": ["Company 1 (acquired by X)", "Company 2 (IPO)", ...] or null
            }},
            "people": [
                {{"name": "Full Name", "roles": ["Founder", "CEO"]}},
                ...
            ]
        }},
        ...
    ],
    "relationships": [
        {{
            "company_a": "First Company Name",
            "company_b": "Second Company Name",
            "relationship_type": "investment or acquisition or partnership",
            "description": "Brief description of the relationship"
        }},
        ...
    ]
}}

Rules:
- Extract companies that are main subjects OR involved in investment/acquisition/partnership relationships
- For VCs/Angels: Extract Partners, Managing Partners, GPs, Investment Directors
- For Startups: Extract Founders, Co-Founders, CEO, CTO, CFO, COO, VPs, key executives
- People must be clearly associated with their company
- Use empty array [] if no people found for a company
- Names must be real full names
- Put ALL roles for each person in the "roles" array (e.g., ["Co-Founder", "CEO"] if someone has both titles)
- For relationships:
  * "investment": VC/Angel invested in startup (company_a = investor, company_b = startup)
  * "acquisition": Company A acquired/bought Company B (company_a = acquirer, company_b = acquired)
  * "partnership": Company A partnered with Company B - MUST have explicit partnership language ("partnered with", "strategic partnership", "alliance", "collaboration agreement")
- CRITICAL: BOTH companies in ANY relationship (investment, acquisition, OR partnership) MUST be extracted as SEPARATE entities in the companies array
- Example: If "Transcelestial partnered with Finsi" → extract BOTH Transcelestial AND Finsi in companies array, PLUS add partnership in relationships array
- Use empty array [] for relationships if none found
- Extract financial data, board members, customers, partnerships, mission/vision ONLY if explicitly mentioned in the article
- For VC/investor entities, extract vc_stats ONLY if explicitly mentioned. Leave all vc_stats fields null for non-VC entities
- Use null for any field not found in the article
- For financial_highlights, extract specific numbers with units (e.g., "$10M revenue", "Series A $5M", "200%% YoY growth")

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract companies and people from articles. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        data = json.loads(content)
        
        # Handle both old format (array) and new format (object with companies key)
        if isinstance(data, list):
            # Old format: direct array of companies (backward compatibility)
            companies = data
            acquisitions = []
        elif isinstance(data, dict) and 'companies' in data:
            # New format: object with companies array and optional acquisitions
            companies = data['companies']
            acquisitions = data.get('acquisitions', [])
        else:
            return {"error": "AI returned invalid format"}
        
        if not isinstance(companies, list):
            return {"error": "AI returned invalid companies format"}
        
        return {
            "companies": companies,
            "acquisitions": acquisitions,
            "article_url": article_url,
            "article_title": article_title,
            "total_found": len(companies),
            "primary_company": {
                "id": primary_company_id,
                "name": primary_company_name,
                "confidence": confidence
            }
        }
        
    except json.JSONDecodeError as e:
        return {"error": f"Failed to parse AI response: {e}"}
    except Exception as e:
        return {"error": f"Extraction failed: {e}"}

def extract_from_social_media(url, company_name, data_type='all'):
    """Extract data from LinkedIn, Facebook, or Instagram profiles using screenshot OCR"""
    
    print(f"Attempting social media extraction from: {url}")
    
    # Validate URL
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        return None
    
    # Determine platform
    platform = None
    if 'linkedin.com' in url.lower():
        platform = 'LinkedIn'
    elif 'facebook.com' in url.lower():
        platform = 'Facebook'
    elif 'instagram.com' in url.lower():
        platform = 'Instagram'
    else:
        print("Not a supported social media platform")
        return None
    
    # Import screenshot_ocr module
    try:
        from screenshot_ocr import extract_from_screenshot
    except ImportError:
        print("Screenshot OCR module not available")
        return None
    
    # Capture screenshot and extract text using OCR
    try:
        page_text = extract_from_screenshot(url)
        
        if not page_text:
            print(f"No text extracted from {platform} screenshot")
            return None
        
        print(f"Extracted {len(page_text)} characters from {platform} screenshot")
        
    except Exception as e:
        print(f"Screenshot extraction failed: {e}")
        return None
    
    # Use AI to extract data from the OCR text
    client = get_client()
    
    # Extract location data
    if data_type == 'location' or data_type == 'all':
        location_prompt = f"""Extract location information about {company_name} from this {platform} page text:

{page_text[:6000]}

Return JSON with address info. Use null if not found:
{{
    "address": "Full street address or null",
    "city": "City name or null",
    "country": "Country name or null"
}}

Look carefully in the about section, company details, or location fields. Return null only if truly not found."""

        try:
            ai_response = client.chat.completions.create(
                model=get_model(),
                messages=[
                    {"role": "system", "content": "Extract location information from social media pages. Return valid JSON only."},
                    {"role": "user", "content": location_prompt}
                ],
                temperature=0.2
            )
            
            content = ai_response.choices[0].message.content
            if content:
                content = content.strip()
                if content.startswith("```"):
                    content = re.sub(r'^```json?\s*', '', content)
                    content = re.sub(r'\s*```$', '', content)
                
                address_data = json.loads(content)
                
                if any(address_data.get(field) for field in ['address', 'city', 'country']):
                    result = {k: v for k, v in address_data.items() if v}
                    # Add source tracking (make copy of keys to avoid modification during iteration)
                    keys_to_update = list(result.keys())
                    for key in keys_to_update:
                        result[f'{key}_source'] = f'{platform} Profile'
                    print(f"✓ Location extracted from {platform}: {list(result.keys())}")
                    return result
        
        except Exception as e:
            print(f"Location extraction from {platform} failed: {e}")
    
    # Extract contact data
    if data_type == 'contact' or data_type == 'all':
        contact_prompt = f"""Extract contact information from this {platform} page:

{page_text}

Return JSON with contact info. Use null if not found:
{{
    "email": "Contact email or null",
    "phone": "Phone number or null"
}}

Look carefully in the about section, contact info section, or company details. Return null only if truly not found."""

        try:
            ai_response = client.chat.completions.create(
                model=get_model(),
                messages=[
                    {"role": "system", "content": "Extract contact information from social media pages. Return valid JSON only."},
                    {"role": "user", "content": contact_prompt}
                ],
                temperature=0.2
            )
            
            content = ai_response.choices[0].message.content
            if content:
                content = content.strip()
                if content.startswith("```"):
                    content = re.sub(r'^```json?\s*', '', content)
                    content = re.sub(r'\s*```$', '', content)
                
                contact_data = json.loads(content)
                
                if any(contact_data.get(field) for field in ['email', 'phone']):
                    result = {k: v for k, v in contact_data.items() if v}
                    # Add source tracking (make copy of keys to avoid modification during iteration)
                    keys_to_update = list(result.keys())
                    for key in keys_to_update:
                        result[f'{key}_source'] = f'{platform} Profile'
                    print(f"✓ Contact info extracted from {platform}: {list(result.keys())}")
                    return result
        
        except Exception as e:
            print(f"Contact extraction from {platform} failed: {e}")
    
    print(f"✗ No data found on {platform} page")
    return None

def extract_investment_thesis(company_name, entity_type, website_url=None, news_articles=None):
    """Extract investment thesis/focus themes for VCs and Angels from multiple sources"""
    
    # Handle entity_type as array or string
    entity_types = entity_type if isinstance(entity_type, list) else [entity_type]
    if not any(et in ['VC', 'Angel'] for et in entity_types):
        return None
    
    # Get the primary entity type for labeling
    primary_type = 'VC' if 'VC' in entity_types else 'Angel'
    
    print(f"Extracting investment thesis for {company_name} ({entity_type})")
    
    client = get_client()
    all_content = []
    sources = []
    
    # 1. Extract from website if available
    if website_url:
        is_valid, _ = validate_url_safe(website_url)
        if is_valid:
            website_text = extract_text_from_website(website_url)
            if website_text:
                all_content.append(f"=== Website Content ===\n{website_text[:6000]}")
                sources.append("Company Website")
                print(f"✓ Added website content ({len(website_text)} chars)")
    
    # 2. Extract from news articles if available
    if news_articles:
        news_text = ""
        for i, article in enumerate(news_articles[:5]):
            news_text += f"\nArticle: {article.get('title', '')} - {article.get('description', '')}"
        
        if news_text.strip():
            all_content.append(f"=== News Articles ===\n{news_text}")
            sources.append("News")
            print(f"✓ Added news articles content")
    
    # 3. Web search for investment focus
    search_query = f'"{company_name}" investment thesis OR focus OR sectors OR industries'
    try:
        response = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": os.environ.get("BRAVE_SEARCH_API_KEY", "")
            },
            params={
                "q": search_query,
                "count": 5
            },
            timeout=10
        )
        
        if response.status_code == 200:
            results = response.json()
            web_text = ""
            for result in results.get("web", {}).get("results", [])[:3]:
                web_text += f"\n{result.get('title', '')} - {result.get('description', '')}"
            
            if web_text.strip():
                all_content.append(f"=== Web Search Results ===\n{web_text}")
                sources.append("Web Search")
                print(f"✓ Added web search results")
    except Exception as e:
        print(f"Web search for thesis failed: {e}")
    
    # If no content collected, return None
    if not all_content:
        print("No content available for thesis extraction")
        return None
    
    # Combine all content
    combined_content = "\n\n".join(all_content)[:12000]
    
    # AI extraction prompt
    entity_label = "VC firm" if primary_type == 'VC' else "angel investor"
    
    prompt = f"""Extract the investment thesis and focus themes for {company_name}, a {entity_label}, from the following sources:

{combined_content}

Return a JSON object with:
{{
    "thesis": "A 2-3 sentence summary of their investment thesis, focus areas, and what types of companies they invest in",
    "themes": ["Theme 1", "Theme 2", "Theme 3"]
}}

Rules:
- thesis: Clear summary of investment strategy, sectors, stages, geographies
- themes: 3-5 key focus areas (e.g., "Early-stage fintech", "Southeast Asian startups", "AI/ML companies")
- Be specific and concise
- Extract actual stated investment criteria if available
- If unclear, return null for both fields

Return valid JSON only."""

    try:
        ai_response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": f"Extract investment thesis for {entity_label}s. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = ai_response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        thesis_data = json.loads(content)
        
        # Check if we got valid data
        if thesis_data.get('thesis') or thesis_data.get('themes'):
            # Determine source priority
            source = sources[0] if sources else "Unknown"
            
            result = {
                'investment_thesis': thesis_data.get('thesis'),
                'thesis_source': source,
                'themes': thesis_data.get('themes', [])
            }
            
            print(f"✓ Extracted investment thesis from {source}")
            print(f"  Thesis: {result['investment_thesis'][:100]}..." if result['investment_thesis'] else "  No thesis")
            print(f"  Themes: {result['themes']}")
            
            return result
        
        print("No investment thesis found")
        return None
        
    except Exception as e:
        print(f"Investment thesis extraction failed: {e}")
        return None
