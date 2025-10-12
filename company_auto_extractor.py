import os
import requests
from openai import OpenAI
from bs4 import BeautifulSoup
import json
import re
from url_validator import validate_url_safe
from description_extractor import extract_text_from_website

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

def extract_company_profile(company_name, search_results):
    """Use AI to extract structured company profile from search results"""
    
    context = "\n\n".join([
        f"Source: {r['title']}\nURL: {r['url']}\nContent: {r['description']}"
        for r in search_results
    ])
    
    prompt = f"""Extract company information for "{company_name}" from these search results (prioritize Wikipedia if available):

{context}

Return a JSON object with:
{{
    "name": "Official company name",
    "description": "Brief 1-2 sentence description (<200 chars)",
    "website_url": "Official website URL",
    "sector": "Primary business sector (e.g., Fintech, E-commerce, HR Tech, etc.)",
    "country": "Country (extract even if only partial location info)",
    "city": "City (extract even if state/province also available)",
    "address": "Full street address if available",
    "co_founders": ["Founder 1 full name", "Founder 2 full name"],
    "year_founded": 2020,
    "entity_type": "Startup/VC/Angel",
    "email": "Contact email if found",
    "facebook_url": "Facebook page URL if found",
    "linkedin_url": "LinkedIn company page URL if found"
}}

IMPORTANT:
- For Wikipedia results: Look for infobox data, "Founded by" sections, and company details
- Extract location data even if partial (country, state, or city alone is valuable)
- Include co-founders/founders mentioned in any format
- Only include fields with confident information. Use null for unknown fields.
- Return ONLY the JSON object, no additional text."""

    try:
        client = get_client()
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a data extraction expert. Extract accurate company information and return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return None
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        data = json.loads(content)
        return data
        
    except Exception as e:
        print(f"AI extraction failed: {e}")
        return None

def extract_people_with_roles_from_news(news_articles, company_name, entity_type='Startup'):
    """Extract people with their roles (CEO, CTO, Co-Founder, etc.) from news articles"""
    
    if not news_articles or len(news_articles) == 0:
        return []
    
    # Fetch full article content from URLs when available
    enriched_articles = []
    for article in news_articles[:5]:  # Limit to first 5 articles
        article_text = f"Title: {article.get('title', '')}\n"
        
        url = article.get('url', '')
        if url:
            try:
                full_content = extract_text_from_website(url)
                if full_content and len(full_content) > 100:
                    article_text += f"Content: {full_content[:3000]}"
                else:
                    article_text += f"Summary: {article.get('summary', '')}"
            except Exception as e:
                article_text += f"Summary: {article.get('summary', '')}"
        else:
            article_text += f"Summary: {article.get('summary', '')}"
        
        enriched_articles.append(article_text)
    
    news_text = "\n\n".join(enriched_articles)
    
    # Create context-aware prompts based on entity type
    if entity_type in ['VC', 'Angel']:
        role_instruction = f"""CRITICAL CONTEXT: {company_name} is a {entity_type} (venture capital firm/investor).

Extract ONLY people who work at {company_name} itself:
- Partners, Managing Partners, Founding Partners
- General Partners, Investment Partners
- VPs, Directors, Principals at the VC firm

DO NOT extract founders of portfolio companies or startups that received funding."""
        
        role_examples = """[
  {{"name": "John Smith", "roles": ["Managing Partner"]}},
  {{"name": "Jane Doe", "roles": ["Founding Partner", "GP"]}}
]"""
    else:
        role_instruction = f"""Extract key people at {company_name} (the startup/company):

Target roles:
- **Founders**: Co-Founder, Founder, Founding Team
- **C-Suite**: CEO, CTO, CFO, COO, CMO, CPO
- **VPs**: VP of Engineering, VP of Sales, VP of Product
- **Key Executives**: President, Managing Director

If someone has multiple roles (e.g., "Co-Founder & CEO"), list both roles."""
        
        role_examples = """[
  {{"name": "John Smith", "roles": ["Co-Founder", "CEO"]}},
  {{"name": "Jane Doe", "roles": ["Co-Founder", "CTO"]}},
  {{"name": "Bob Johnson", "roles": ["CFO"]}}
]"""
    
    prompt = f"""Analyze these news articles about {company_name} and extract key people with their roles.

{role_instruction}

News Articles:
{news_text}

Return a JSON array of people with their roles:
{role_examples}

EXTRACTION RULES:
1. Extract actual names only (no placeholders)
2. Include all relevant roles for each person
3. Normalize role names: "Chief Executive Officer" → "CEO", "Co-founder" → "Co-Founder"
4. If someone is described as "CEO and founder", include both ["Co-Founder", "CEO"]
5. Return empty array [] if no key people are mentioned

Common role patterns to look for:
- "[Name], CEO of {company_name}"
- "{company_name} co-founder [Name]"
- "[Name] joined as CTO"
- "founded by [Name]"

Return ONLY the JSON array, no additional text."""
    
    try:
        client = get_client()
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a data extraction expert. Extract people and their roles from news articles. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return []
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        people = json.loads(content)
        return people if isinstance(people, list) else []
        
    except Exception as e:
        print(f"Failed to extract people with roles from news: {e}")
        return []

def extract_founders_from_news(news_articles, company_name, entity_type='Startup'):
    """Extract co-founder names from news articles using AI with entity type context"""
    
    if not news_articles or len(news_articles) == 0:
        return []
    
    # Fetch full article content from URLs when available
    enriched_articles = []
    for article in news_articles[:5]:  # Limit to first 5 articles to avoid token limits
        article_text = f"Title: {article.get('title', '')}\n"
        
        # Try to fetch full content from URL
        url = article.get('url', '')
        if url:
            try:
                full_content = extract_text_from_website(url)
                if full_content and len(full_content) > 100:
                    # Use first 3000 chars of full content
                    article_text += f"Content: {full_content[:3000]}"
                else:
                    # If LinkedIn profile URL and content fetch failed, try screenshot OCR
                    if 'linkedin.com/in/' in url.lower():
                        try:
                            from screenshot_ocr import extract_linkedin_profile_info
                            print(f"LinkedIn content blocked, trying screenshot OCR for: {url}")
                            ocr_result = extract_linkedin_profile_info(url)
                            if ocr_result and ocr_result.get('founders'):
                                # Add OCR-extracted founder info to article text
                                founder_names = ', '.join(ocr_result['founders'])
                                company_from_ocr = ocr_result.get('company_name', '')
                                article_text += f"Content (OCR): Profile shows {founder_names}"
                                if company_from_ocr:
                                    article_text += f" at {company_from_ocr}"
                            else:
                                # Fall back to summary
                                article_text += f"Summary: {article.get('summary', '')}"
                        except Exception as ocr_error:
                            print(f"LinkedIn OCR fallback failed: {ocr_error}")
                            article_text += f"Summary: {article.get('summary', '')}"
                    else:
                        # Fall back to summary if content fetch fails
                        article_text += f"Summary: {article.get('summary', '')}"
            except Exception as e:
                print(f"Failed to fetch full content from {url}: {e}")
                article_text += f"Summary: {article.get('summary', '')}"
        else:
            article_text += f"Summary: {article.get('summary', '')}"
        
        enriched_articles.append(article_text)
    
    # Combine enriched article text
    news_text = "\n\n".join(enriched_articles)
    
    # Create context-aware prompts based on entity type
    if entity_type in ['VC', 'Angel']:
        role_term = "partners"
        context_instruction = f"""CRITICAL CONTEXT: {company_name} is a {entity_type} (venture capital firm/investor).
You must extract ONLY the partners/founding partners of the {entity_type} firm itself.

DO NOT extract:
- Founders of portfolio companies that {company_name} has invested in
- CEOs or founders of startups mentioned in the articles
- Anyone described as leading a startup that received funding

DO extract:
- Founding partners or managing partners of {company_name}
- People who founded or established the {entity_type} firm
- Key partners at {company_name}

Look for phrases like:
- "managing partner at {company_name}"
- "founding partner of {company_name}"
- "{company_name} was founded by..."
- "partners at {company_name} include..."
"""
    else:
        role_term = "founders"
        context_instruction = f"""CRITICAL CONTEXT: {company_name} is a startup/company.
Extract the founders or co-founders of {company_name} itself.

Look for phrases like:
- "founded by...", "co-founded by..."
- "{company_name} founders..."
- "CEO and founder...", "founded in... by..."
- "CEO [Name]" or "[Name], CEO" (CEOs of startups are often founders)
- "founder and CEO..."

IMPORTANT: For startups, the CEO is typically a founder unless stated otherwise.
Include CEOs when they appear in founding/startup context.
"""
    
    prompt = f"""Analyze these news articles about {company_name} and extract {role_term} names.

{context_instruction}

News Articles:
{news_text}

Return a JSON array of {role_term} names only. If no {role_term} are mentioned, return an empty array [].
Example format: ["John Doe", "Jane Smith"]

EXTRACTION RULES:
- For startups/companies: Extract anyone mentioned as CEO, founder, co-founder, or founding team member
- Look for patterns: "[Company] CEO [Name]", "[Name], CEO of [Company]", "founded by [Name]"
- Ignore HTML tags like <strong> - focus on the actual text content
- If someone is called CEO without other context, they are likely a founder for startups

Only include actual names of people who are explicitly mentioned as {role_term} of {company_name}."""

    try:
        client = get_client()
        system_message = f"You are a data extraction expert. Extract {role_term} names from news articles and return valid JSON only."
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": system_message},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return []
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        founders = json.loads(content)
        
        # Fallback: If AI returns empty, try regex for founder/CEO mentions in titles
        if (not founders or len(founders) == 0) and entity_type not in ['VC', 'Angel']:
            # Extract core company name parts for fuzzy matching (e.g., "Soolok" from "Soolok Properties, Inc.")
            core_company_parts = re.sub(r'\b(Inc|LLC|Ltd|Corp|Co|Properties|Group|Ventures)\b\.?', '', company_name, flags=re.IGNORECASE)
            core_company_parts = [p.strip() for p in core_company_parts.replace(',', ' ').split() if len(p.strip()) >= 3]
            
            founder_patterns = [
                # "Bryan Kier - Co-Founder at Soolok" (requires exact company name match)
                r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\s*[-–—]\s*(?:Co-?)?Founder\s+(?:at|of)\s+' + re.escape(company_name),
                # "John Doe, Founder of CompanyName" (requires exact company name match)
                r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\s*,\s*(?:Co-?)?Founder\s+(?:at|of)\s+' + re.escape(company_name),
                # "CompanyName CEO John Doe" (requires exact company name match)
                rf'{re.escape(company_name)}\s+CEO\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+){{0,2}})',
                # "John Doe - CEO at CompanyName" (requires exact company name match)
                r'([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\s*[-–—]\s*CEO\s+(?:at|of)\s+' + re.escape(company_name),
            ]
            
            for article in news_articles:
                text = article.get('title', '') + ' ' + article.get('summary', '')
                # Strip HTML tags
                text = re.sub(r'<[^>]+>', '', text)
                
                for pattern in founder_patterns:
                    match = re.search(pattern, text, re.IGNORECASE)
                    if match:
                        founder_name = match.group(1).strip()
                        # Validate it's a real name (has at least first and last name)
                        if len(founder_name.split()) >= 2:
                            # Additional validation: ensure company name is actually in the text
                            # Check if ANY core company part appears in the text (case-insensitive)
                            text_lower = text.lower()
                            company_mentioned = any(part.lower() in text_lower for part in core_company_parts)
                            
                            if company_mentioned:
                                return [founder_name]
        
        return founders if isinstance(founders, list) else []
        
    except Exception as e:
        print(f"Failed to extract founders from news: {e}")
        return []

def extract_funding_from_news(news_articles, company_name):
    """Extract valuation and funding information from news articles using AI"""
    
    if not news_articles or len(news_articles) == 0:
        return {}
    
    # Combine news article text
    news_text = "\n\n".join([
        f"Title: {article.get('title', '')}\nSummary: {article.get('summary', '')}"
        for article in news_articles[:10]  # Limit to first 10 articles to avoid token limits
    ])
    
    prompt = f"""Analyze these news articles about {company_name} and extract ONLY the funding and valuation information that is EXPLICITLY stated.

News Articles:
{news_text}

Return a JSON object in this exact format:
{{
    "valuation": <number or null>,
    "valuation_currency": "USD",
    "funding_rounds": [
        {{
            "round_name": "<inferred type>",
            "amount": <number>,
            "currency": "USD",
            "round_date": "<YYYY-MM-DD or YYYY or null>",
            "investors": "<comma-separated names or null>"
        }}
    ]
}}

CRITICAL Rules:
- DO NOT use example/placeholder values! Only extract what's actually in the articles
- Convert amounts: $12.7m → 12700000, $10.5M → 10500000
- For round_name: use "Series A/B/C/D" if mentioned, OR "Seed Round", OR "Funding Round" for generic funding
- Extract dates from phrases like "March 2022" → "2022-03", "in 2021" → "2021"
- Extract investors from "from X and Y", "led by Z", "investors include A, B"
- Use null (not example values!) if information doesn't exist
- If NO funding info exists, return {{}}"""

    try:
        client = get_client()
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a financial data extraction expert. Extract funding and valuation information from news articles and return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return {}
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        funding_data = json.loads(content)
        return funding_data if isinstance(funding_data, dict) else {}
        
    except Exception as e:
        print(f"Failed to extract funding from news: {e}")
        return {}

def extract_portfolio_companies_from_news(news_articles, vc_name):
    """Extract portfolio companies/investees from VC news articles using AI"""
    
    if not news_articles or len(news_articles) == 0:
        return []
    
    # Combine news article text
    news_text = "\n\n".join([
        f"Title: {article.get('title', '')}\nSummary: {article.get('summary', '')}"
        for article in news_articles[:10]  # Limit to first 10 articles to avoid token limits
    ])
    
    prompt = f"""Analyze these news articles about {vc_name} (a VC/investor) and extract information about portfolio companies/startups they have invested in.

News Articles:
{news_text}

Return a JSON array of portfolio companies/startups. Only include companies explicitly mentioned as investees, portfolio companies, or companies funded by {vc_name}:
[
    {{
        "name": "Sprout Solutions",
        "description": "Brief description if available"
    }}
]

Rules:
- Only include actual portfolio companies/investees mentioned in the articles
- These should be companies that {vc_name} has invested in or funded
- Return empty array [] if no portfolio companies are mentioned
- Only include companies invested in by {vc_name}, not other VCs' portfolios"""

    try:
        client = get_client()
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a portfolio company identification expert. Extract portfolio company information from VC news articles and return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return []
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        portfolio_companies = json.loads(content)
        return portfolio_companies if isinstance(portfolio_companies, list) else []
        
    except Exception as e:
        print(f"Failed to extract portfolio companies from news: {e}")
        return []

def extract_sector_from_news(news_articles, company_name):
    """Extract sector/industry tags from news articles using AI"""
    
    if not news_articles or len(news_articles) == 0:
        return []
    
    # Combine news article text
    news_text = "\n\n".join([
        f"Title: {article.get('title', '')}\nSummary: {article.get('summary', '')}"
        for article in news_articles[:10]  # Limit to first 10 articles to avoid token limits
    ])
    
    prompt = f"""Analyze these news articles about {company_name} and extract the sector/industry tags mentioned.

News Articles:
{news_text}

Return a JSON array of sector tags that describe the company's industry. Common sectors include:
- Fintech, HR Tech, Edtech, Healthtech, Agritech, E-commerce, SaaS, B2B SaaS
- Food & Beverage, Logistics, Proptech, Insurtech, Marketing Tech, Retail Tech
- AI/ML, Blockchain, Cybersecurity, Gaming, Social Media, etc.

Return format:
[
    "HR Tech",
    "AI/ML"
]

Rules:
- Only include sectors explicitly mentioned or strongly implied in the articles
- Use standard sector terminology (e.g., "HR Tech" not "Human Resources Technology")
- Maximum 3 sectors
- Return empty array [] if no clear sector is mentioned
- If articles say "HR tech startup" or "fintech company", extract those exact sectors"""

    try:
        client = get_client()
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a sector classification expert. Extract industry/sector tags from news articles and return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return []
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        sectors = json.loads(content)
        return sectors if isinstance(sectors, list) else []
        
    except Exception as e:
        print(f"Failed to extract sectors from news: {e}")
        return []

def extract_investors_from_news(news_articles, company_name):
    """Extract investor/funder names and types from news articles using AI"""
    
    if not news_articles or len(news_articles) == 0:
        return []
    
    # Combine news article text
    news_text = "\n\n".join([
        f"Title: {article.get('title', '')}\nSummary: {article.get('summary', '')}"
        for article in news_articles[:10]  # Limit to first 10 articles to avoid token limits
    ])
    
    prompt = f"""Analyze these news articles about {company_name} and extract information about investors, VCs, and funding partners mentioned.

News Articles:
{news_text}

Return a JSON array of investors with their details. Only include investors explicitly mentioned as having invested in or funded {company_name}:
[
    {{
        "name": "Foxmont Capital Partners",
        "entity_type": "VC",  // Must be "VC" or "Angel" 
        "description": "Brief description if available"
    }}
]

Rules:
- Only include actual investors/funders mentioned in the articles
- entity_type must be "VC" for venture capital firms or "Angel" for individual angel investors
- Use "VC" if unsure between VC and Angel
- Return empty array [] if no investors are mentioned
- Only include investors who invested in {company_name}, not other companies"""

    try:
        client = get_client()
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are an investor identification expert. Extract investor information from news articles and return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return []
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        investors = json.loads(content)
        return investors if isinstance(investors, list) else []
        
    except Exception as e:
        print(f"Failed to extract investors from news: {e}")
        return []

def extract_portfolio_companies_from_website(url, vc_name):
    """Extract portfolio companies from VC website using AI"""
    
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        print(f"URL validation failed: {error_msg}")
        return []
    
    try:
        # Get website text, prioritizing portfolio/companies sections
        website_text = extract_text_from_website(url, prioritize_section='portfolio')
        
        if not website_text:
            return []
        
        # Limit text to avoid token limits
        website_text = website_text[:8000]
        
        prompt = f"""Analyze this VC/investor website content for {vc_name} and extract portfolio companies.

Website Content:
{website_text}

Return a JSON array of portfolio companies/startups. Only include companies explicitly listed as portfolio, investees, or companies funded by {vc_name}:
[
    {{
        "name": "Sprout Solutions",
        "description": "Brief description if available"
    }}
]

Rules:
- Only include actual portfolio companies/investees listed on the website
- These should be companies that {vc_name} has invested in or funded
- Look for portfolio sections, "our companies", "investments", etc.
- Return empty array [] if no portfolio companies are found
- Only include companies invested in by {vc_name}, not other VCs' portfolios"""

        client = get_client()
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a portfolio company identification expert. Extract portfolio company information from VC websites and return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.3
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return []
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        portfolio_companies = json.loads(content)
        return portfolio_companies if isinstance(portfolio_companies, list) else []
        
    except Exception as e:
        print(f"Failed to extract portfolio companies from website: {e}")
        return []

def extract_company_news(company_name, limit=20, country='', entity_type=''):
    """Extract recent news articles about a company (Brave API max: 20)"""
    
    if not os.environ.get("BRAVE_SEARCH_API_KEY"):
        print("Brave Search API key not configured - news extraction unavailable")
        return {"error": "News extraction requires Brave Search API key"}
    
    # Build context-aware search query (NO PHILIPPINE BIAS!)
    search_query = f"{company_name} news"
    
    # Add entity type context
    if entity_type == 'VC':
        search_query += " venture capital investment portfolio"
    elif entity_type == 'Angel':
        search_query += " angel investor investment"
    elif entity_type == 'Government':
        search_query += " government funding grants"
    else:  # Startup
        search_query += " funding investment startup"
    
    # Add country context if available
    if country:
        search_query += f" {country}"
    
    try:
        response = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": os.environ.get("BRAVE_SEARCH_API_KEY", "")
            },
            params={
                "q": search_query,
                "count": limit
            },
            timeout=10
        )
        
        if response.status_code == 200:
            results = response.json()
            news_articles = []
            
            for result in results.get("web", {}).get("results", [])[:limit]:
                news_articles.append({
                    "title": result.get("title"),
                    "url": result.get("url"),
                    "summary": result.get("description"),
                    "source": result.get("url", "").split("/")[2] if result.get("url") else "Unknown"
                })
            
            return news_articles
        else:
            return {"error": f"API returned status {response.status_code}"}
    except Exception as e:
        print(f"News extraction failed: {e}")
        return {"error": str(e)}
    
    return []

def extract_contact_info(url):
    """Extract email, Facebook, and LinkedIn URLs from company website contact section"""
    
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        print(f"URL validation failed: {error_msg}")
        return {}
    
    try:
        # Get website text prioritizing contact sections
        website_text = extract_text_from_website(url, prioritize_section='contact')
        
        if not website_text:
            return {}
        
        # Extract email using regex
        email_pattern = r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b'
        emails = re.findall(email_pattern, website_text)
        email = emails[0] if emails else None
        
        # Extract Facebook URL
        facebook_pattern = r'(?:https?://)?(?:www\.)?facebook\.com/[A-Za-z0-9._-]+'
        facebook_matches = re.findall(facebook_pattern, website_text, re.IGNORECASE)
        facebook_url = facebook_matches[0] if facebook_matches else None
        if facebook_url and not facebook_url.startswith('http'):
            facebook_url = 'https://' + facebook_url
        
        # Extract LinkedIn URL  
        linkedin_pattern = r'(?:https?://)?(?:www\.)?linkedin\.com/(?:company|in)/[A-Za-z0-9._-]+'
        linkedin_matches = re.findall(linkedin_pattern, website_text, re.IGNORECASE)
        linkedin_url = linkedin_matches[0] if linkedin_matches else None
        if linkedin_url and not linkedin_url.startswith('http'):
            linkedin_url = 'https://' + linkedin_url
        
        result = {}
        if email:
            result['email'] = email
        if facebook_url:
            result['facebook_url'] = facebook_url
        if linkedin_url:
            result['linkedin_url'] = linkedin_url
            
        return result
        
    except Exception as e:
        print(f"Contact info extraction failed: {e}")
        return {}

def extract_from_website(url):
    """Extract additional information by crawling company website"""
    
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        print(f"URL validation failed: {error_msg}")
        return {"error": error_msg}
    
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        # Disable redirects to prevent redirect-based SSRF attacks
        response = requests.get(url, headers=headers, timeout=10, allow_redirects=False)
        
        # If there's a redirect, validate the redirect target
        if response.status_code in (301, 302, 303, 307, 308):
            redirect_url = response.headers.get('Location')
            if redirect_url:
                is_valid, error_msg = validate_url_safe(redirect_url)
                if not is_valid:
                    return {"error": f"Redirect blocked: {error_msg}"}
                # Follow the validated redirect
                response = requests.get(redirect_url, headers=headers, timeout=10, allow_redirects=False)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Remove scripts and styles, but KEEP footer (contains address info!)
            for script in soup(["script", "style", "nav"]):
                script.decompose()
            
            text = soup.get_text()
            lines = (line.strip() for line in text.splitlines())
            chunks = (phrase.strip() for line in lines for phrase in line.split("  "))
            text = ' '.join(chunk for chunk in chunks if chunk)
            
            # Increased from 4000 to 8000 to capture footer addresses (addresses often at end of page)
            text = text[:8000]
            
            prompt = f"""Extract company information from this website text (including footer content):

{text}

Return JSON with any available information. Use null or empty arrays if information is not found:
{{
    "description": "Brief company description or null",
    "address": "Full physical address including street, city, state/province, country or null",
    "co_founders": [],
    "year_founded": null
}}

IMPORTANT INSTRUCTIONS:
1. Look for address in footer, contact page, about page, or anywhere in the text
2. Include full address with street, city, and country if available
3. Only include actual founder names in co_founders array. If no founders are mentioned, return an empty array []
4. Extract year founded from text like "Founded in 2020" or "Established 2020" """

            client = get_client()
            response = client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[
                    {"role": "system", "content": "Extract company information from website text. Return valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.3
            )
            
            content = response.choices[0].message.content
            if content:
                content = content.strip()
            else:
                return {}
            
            if content.startswith("```"):
                content = re.sub(r'^```json?\s*', '', content)
                content = re.sub(r'\s*```$', '', content)
            
            return json.loads(content)
            
    except Exception as e:
        print(f"Website extraction failed: {e}")
    
    return {}

def extract_structured_data_from_website(url):
    """Extract Schema.org/JSON-LD structured data from website"""
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        response = requests.get(url, headers=headers, timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        structured_data = {}
        
        # Extract JSON-LD structured data
        json_ld_scripts = soup.find_all('script', type='application/ld+json')
        for script in json_ld_scripts:
            try:
                data = json.loads(script.string)
                # Handle both single objects and arrays
                items = [data] if isinstance(data, dict) else data
                
                for item in items:
                    if item.get('@type') in ['Organization', 'LocalBusiness', 'Corporation']:
                        if item.get('address'):
                            addr = item['address']
                            if isinstance(addr, dict):
                                parts = [addr.get('streetAddress'), addr.get('addressLocality'), 
                                        addr.get('addressRegion'), addr.get('addressCountry')]
                                structured_data['address'] = ', '.join(filter(None, parts))
                                structured_data['address_source'] = 'Schema.org JSON-LD'
                        
                        if item.get('email'):
                            structured_data['email'] = item['email']
                            structured_data['email_source'] = 'Schema.org JSON-LD'
                        
                        if item.get('telephone'):
                            structured_data['phone'] = item['telephone']
                            structured_data['phone_source'] = 'Schema.org JSON-LD'
            except:
                continue
        
        return structured_data
    except Exception as e:
        print(f"Structured data extraction failed for {url}: {e}")
        return {}

def get_web_search_options(company_name, sector='', country='', entity_type=''):
    """Get multiple web search result options for user to choose from"""
    import os
    import requests
    import re
    
    try:
        # Build context-aware search query using company attributes
        search_query = f"{company_name}"
        
        # Add entity type context for better targeting
        if entity_type:
            if entity_type == 'VC':
                search_query += " venture capital"
            elif entity_type == 'Angel':
                search_query += " angel investor"
            elif entity_type == 'Government':
                search_query += " government agency"
            else:  # Startup
                search_query += " company"
        
        # Add country context if available
        if country:
            search_query += f" {country}"
        
        # Add sector for more precision
        if sector:
            search_query += f" {sector}"
        
        # Add "official website" to find authoritative sources
        search_query += " official website"
        
        # Perform web search using Brave Search API
        api_key = os.environ.get('BRAVE_SEARCH_API_KEY')
        if not api_key:
            print("BRAVE_SEARCH_API_KEY not configured")
            return None
        
        headers = {
            'Accept': 'application/json',
            'X-Subscription-Token': api_key
        }
        
        response = requests.get(
            'https://api.search.brave.com/res/v1/web/search',
            params={'q': search_query, 'count': 10},
            headers=headers,
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"Web search failed: {response.status_code}")
            return None
        
        data = response.json()
        results = data.get('web', {}).get('results', [])
        
        if not results:
            return None
        
        # Filter and format results for user selection
        options = []
        excluded_domains = [
            'linkedin.com', 'facebook.com', 'instagram.com', 'twitter.com', 'x.com',
            'crunchbase.com', 'pitchbook.com', 'rocketreach.co', 'tracxn.com'
        ]
        
        for idx, result in enumerate(results[:8]):  # Limit to 8 options
            url = result.get('url', '')
            title = result.get('title', '')
            description = result.get('description', '')
            
            # Parse URL to get domain
            import urllib.parse
            parsed = urllib.parse.urlparse(url)
            domain = parsed.netloc.lower()
            
            # Skip excluded domains
            is_excluded = any(domain == excluded or domain.endswith('.' + excluded) for excluded in excluded_domains)
            if is_excluded:
                continue
            
            # Determine if this looks like an official website or Wikipedia
            is_wikipedia = 'wikipedia.org' in url.lower()
            is_potential_official = not is_wikipedia
            
            # Clean description
            clean_desc = re.sub(r'<[^>]+>', '', description) if description else ''
            
            options.append({
                'index': idx,
                'title': title,
                'url': url,
                'domain': domain,
                'description': clean_desc[:200] if clean_desc else '',
                'is_wikipedia': is_wikipedia,
                'is_potential_official': is_potential_official
            })
        
        return options if options else None
        
    except Exception as e:
        print(f"Error getting search options: {e}")
        return None

def extract_from_url_selection(url, company_name, entity_type=''):
    """Extract company data from a user-selected search result URL"""
    import re
    
    try:
        # Check if it's a Wikipedia URL
        if 'wikipedia.org' in url.lower():
            wiki_data = extract_from_wikipedia(url)
            if wiki_data:
                return wiki_data
        
        # Try to extract from the website
        website_data = extract_from_website(url)
        if website_data:
            # Add the URL as the website_url if found
            if not website_data.get('website_url'):
                website_data['website_url'] = url
                website_data['website_source'] = 'User Selected'
            return website_data
        
        # Fallback: try to get basic info from the page
        headers = {'User-Agent': 'Mozilla/5.0'}
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Remove scripts and styles
            for script in soup(["script", "style", "nav"]):
                script.decompose()
            
            text = soup.get_text()
            text = ' '.join(text.split())[:4000]
            
            # Use AI to extract basic information
            client = get_client()
            prompt = f"""Extract information about {company_name} from this webpage:

{text}

Return JSON with any information found:
{{
    "description": "Company description if found or null",
    "address": "Physical address if found or null",
    "email": "Contact email if found or null",
    "co_founders": ["founder names"] or []
}}"""

            response = client.chat.completions.create(
                model=get_model(),
                messages=[
                    {"role": "system", "content": "Extract company information from webpage content. Return valid JSON only."},
                    {"role": "user", "content": prompt}
                ],
                temperature=0.2
            )
            
            content = response.choices[0].message.content.strip()
            if content.startswith("```"):
                content = re.sub(r'^```json?\s*', '', content)
                content = re.sub(r'\s*```$', '', content)
            
            result = json.loads(content)
            result['website_url'] = url
            result['website_source'] = 'User Selected'
            return result
        
        return None
        
    except Exception as e:
        print(f"Error extracting from selected URL: {e}")
        return None

def search_web_for_company(company_name, sector='', country='', entity_type=''):
    """Search the web for company information and extract key details, prioritizing Wikipedia"""
    import os
    import requests
    import re
    
    try:
        # Build context-aware search query using company attributes
        search_query = f"{company_name}"
        
        # Add entity type context for better targeting
        if entity_type:
            if entity_type == 'VC':
                search_query += " venture capital"
            elif entity_type == 'Angel':
                search_query += " angel investor"
            elif entity_type == 'Government':
                search_query += " government agency"
            else:  # Startup
                search_query += " company"
        
        # Add country context if available (NO DEFAULT TO PHILIPPINES!)
        if country:
            search_query += f" {country}"
        
        # Add sector for more precision
        if sector:
            search_query += f" {sector}"
        
        # Add "official website" to find authoritative sources
        search_query += " official website"
        
        # Perform web search using Brave Search API
        api_key = os.environ.get('BRAVE_SEARCH_API_KEY')
        if not api_key:
            print("BRAVE_SEARCH_API_KEY not configured")
            return None
        
        # Search for company info
        headers = {
            'Accept': 'application/json',
            'X-Subscription-Token': api_key
        }
        
        response = requests.get(
            'https://api.search.brave.com/res/v1/web/search',
            params={'q': search_query, 'count': 10},  # Increased from 5 to 10 for better coverage
            headers=headers,
            timeout=10
        )
        
        if response.status_code != 200:
            print(f"Web search failed: {response.status_code}")
            return None
        
        data = response.json()
        results = data.get('web', {}).get('results', [])
        
        if not results:
            return None
        
        # Prioritize Wikipedia results
        wikipedia_results = [r for r in results if 'wikipedia.org' in r.get('url', '').lower()]
        other_results = [r for r in results if 'wikipedia.org' not in r.get('url', '').lower()]
        prioritized_results = wikipedia_results + other_results
        
        # Extract information from search results
        extracted_data = {}
        
        # Try to extract from Wikipedia first (structured infobox data)
        for wiki_result in wikipedia_results[:1]:  # Just the first Wikipedia result
            wiki_url = wiki_result.get('url', '')
            if wiki_url:
                wiki_data = extract_from_wikipedia(wiki_url)
                if wiki_data:
                    extracted_data.update(wiki_data)
                    break
        
        # Find website URL (look for official domain in first few results)
        for result in prioritized_results[:5]:
            url = result.get('url', '')
            title = result.get('title', '')
            description = result.get('description', '')
            
            # Parse URL to get domain
            import urllib.parse
            parsed = urllib.parse.urlparse(url)
            domain = parsed.netloc.lower()
            
            # Skip known social media, news, and aggregator domains
            excluded_domains = [
                'linkedin.com', 'facebook.com', 'instagram.com', 'twitter.com', 'x.com',
                'crunchbase.com', 'pitchbook.com', 'rocketreach.co', 'tracxn.com',
                'techcrunch.com', 'techinasia.com', 'inquirer.net', 'rappler.com',
                'wikipedia.org', 'bloomberg.com', 'reuters.com', 'forbes.com'
            ]
            
            # Check if domain is excluded (exact match or subdomain)
            is_excluded = any(domain == excluded or domain.endswith('.' + excluded) for excluded in excluded_domains)
            
            if is_excluded:
                continue  # Skip this result
            
            # Extract potential domain keywords from company name
            # Remove common suffixes and get core name
            core_name = company_name.lower()
            for suffix in [' inc.', ' inc', ' ltd.', ' ltd', ' llc', ' corp.', ' corp', ' properties', ' ventures', ' capital', ' group', ',']:
                core_name = core_name.replace(suffix, '')
            core_name = core_name.strip()
            
            # Also extract content from parentheses (e.g., "(AC Health)" from "Ayala Healthcare Holdings (AC Health)")
            parentheses_match = re.search(r'\(([^)]+)\)', company_name.lower())
            alias_name = parentheses_match.group(1).strip() if parentheses_match else ''
            
            # Get first word and first two words for matching
            words = core_name.split()
            first_word = words[0] if words else ''
            first_two_words = ''.join(words[:2]) if len(words) >= 2 else first_word
            
            # Get alias words for matching
            alias_words = alias_name.split() if alias_name else []
            alias_first_word = alias_words[0] if alias_words else ''
            alias_no_spaces = alias_name.replace(' ', '') if alias_name else ''
            
            # Check if this looks like an official website - ONLY check the DOMAIN, not the full URL
            # Match if: (1) first word in DOMAIN, (2) first two words in DOMAIN, (3) full name with no spaces in DOMAIN, (4) 'official' in DOMAIN
            # (5) alias/brand name from parentheses matches domain
            # All matches require minimum length to avoid false positives (e.g., "ABC Inc" shouldn't match "abcnews.go.com")
            core_name_no_spaces = core_name.replace(' ', '')
            
            is_match = any([
                first_word and first_word in domain and len(first_word) >= 4,  # First word in domain (min 4 chars)
                first_two_words and first_two_words in domain and len(first_two_words) >= 6,  # First two words in domain (min 6 chars)
                core_name_no_spaces and core_name_no_spaces in domain and len(core_name_no_spaces) >= 4,  # Full name without spaces (min 4 chars)
                alias_first_word and alias_first_word in domain and len(alias_first_word) >= 2,  # Alias first word in domain (min 2 chars, e.g., "AC")
                alias_no_spaces and alias_no_spaces in domain and len(alias_no_spaces) >= 3,  # Alias without spaces (min 3 chars, e.g., "achealth")
                'official' in domain  # Explicit 'official' keyword in domain
            ])
            
            if is_match:
                if not extracted_data.get('website_url'):
                    website_url = f"{parsed.scheme}://{parsed.netloc}/"
                    extracted_data['website_url'] = website_url
                    extracted_data['website_source'] = 'Web Search'
                    
                    # Try to extract structured data from the website
                    structured_data = extract_structured_data_from_website(website_url)
                    for key, value in structured_data.items():
                        if value and not extracted_data.get(key.replace('_source', '')):
                            extracted_data[key] = value
            
            # Extract description from search results
            if description and not extracted_data.get('description'):
                # Clean up description
                clean_desc = re.sub(r'<[^>]+>', '', description)
                if len(clean_desc) > 50:
                    extracted_data['description'] = clean_desc[:200].strip()
                    extracted_data['description_source'] = f'Web Search ({url})'
        
        # Look for LinkedIn and Facebook URLs in search results
        for result in prioritized_results:
            url = result.get('url', '')
            
            # Extract LinkedIn URL from search results
            if 'linkedin.com/company/' in url.lower() and not extracted_data.get('linkedin_url'):
                # Extract full LinkedIn company URL
                linkedin_match = re.search(r'(https?://(?:www\.)?linkedin\.com/company/[A-Za-z0-9._-]+/?)', url, re.IGNORECASE)
                if linkedin_match:
                    extracted_data['linkedin_url'] = linkedin_match.group(1).rstrip('/')
                    extracted_data['linkedin_source'] = 'Web Search'
            
            # Extract Facebook URL from search results
            if 'facebook.com' in url.lower() and not extracted_data.get('facebook_url'):
                # Extract full Facebook page URL
                facebook_match = re.search(r'(https?://(?:www\.)?facebook\.com/[A-Za-z0-9._-]+/?)', url, re.IGNORECASE)
                if facebook_match:
                    extracted_data['facebook_url'] = facebook_match.group(1).rstrip('/')
                    extracted_data['facebook_source'] = 'Web Search'
        
        # Look for contact info in snippets
        all_text = ' '.join([r.get('description', '') for r in prioritized_results])
        
        # Extract email (with source tracking)
        if not extracted_data.get('email'):
            email_match = re.search(r'\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b', all_text)
            if email_match:
                extracted_data['email'] = email_match.group(0)
                extracted_data['email_source'] = 'Web Search Snippets'
        
        # Extract address (look for common patterns with source tracking)
        if not extracted_data.get('address'):
            address_keywords = ['address:', 'located at', 'office at', 'headquarters', 'based in', 'headquartered in']
            for keyword in address_keywords:
                if keyword in all_text.lower():
                    idx = all_text.lower().index(keyword)
                    potential_address = all_text[idx+len(keyword):idx+250]
                    # Extract address - look for street/city/country patterns
                    # Match patterns like "123 Main St, City, Country" or "City, Country"
                    address_match = re.search(r'[A-Za-z0-9\s,.-]{15,150}(?:USA|UK|Singapore|India|Indonesia|Vietnam|Thailand|Malaysia|Philippines|Australia|Canada|Germany|France|Japan|China|Korea)', potential_address, re.IGNORECASE)
                    if address_match:
                        extracted_data['address'] = address_match.group(0).strip()
                        extracted_data['address_source'] = 'Web Search Snippets'
                        break
        
        return extracted_data if extracted_data else None
        
    except Exception as e:
        print(f"Error in web search: {e}")
        return None

def extract_from_wikipedia(wikipedia_url):
    """Extract structured data from Wikipedia infobox"""
    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
        response = requests.get(wikipedia_url, headers=headers, timeout=10)
        response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        wiki_data = {}
        
        # Find infobox
        infobox = soup.find('table', class_='infobox')
        if infobox:
            rows = infobox.find_all('tr')
            for row in rows:
                header = row.find('th')
                data = row.find('td')
                
                if header and data:
                    header_text = header.get_text().strip().lower()
                    data_text = data.get_text().strip()
                    
                    # Extract headquarters/location
                    if any(keyword in header_text for keyword in ['headquarters', 'location', 'based in']):
                        wiki_data['address'] = data_text
                        wiki_data['address_source'] = 'Wikipedia Infobox'
                    
                    # Extract founded/year
                    elif 'founded' in header_text:
                        # Extract year from founded date
                        year_match = re.search(r'\b(19|20)\d{2}\b', data_text)
                        if year_match:
                            wiki_data['year_founded'] = int(year_match.group(0))
                            wiki_data['year_source'] = 'Wikipedia Infobox'
                    
                    # Extract founder(s)
                    elif 'founder' in header_text:
                        # Parse founder names
                        founders = [name.strip() for name in re.split(r'[,\n]', data_text)]
                        wiki_data['co_founders'] = [f for f in founders if f and len(f) < 50]
                        wiki_data['founders_source'] = 'Wikipedia Infobox'
        
        return wiki_data
    except Exception as e:
        print(f"Wikipedia extraction failed for {wikipedia_url}: {e}")
        return {}

def auto_extract_company(partial_name, context=""):
    """Main function to auto-extract company information from partial name"""
    
    search_results = search_company(partial_name, context)
    
    if not search_results:
        return {"error": "No search results found"}
    
    profile = extract_company_profile(partial_name, search_results)
    
    if not profile:
        return {"error": "Failed to extract company profile"}
    
    if profile.get("website_url"):
        website_data = extract_from_website(profile["website_url"])
        
        for key in ["description", "address", "co_founders", "year_founded"]:
            if website_data.get(key) and not profile.get(key):
                profile[key] = website_data[key]
    
    profile["search_results"] = search_results
    
    return profile

def extract_companies_from_article(article_url):
    """Extract companies mentioned in an article URL with entity type classification and related people"""
    
    # Validate URL
    is_valid, error_msg = validate_url_safe(article_url)
    if not is_valid:
        return {"error": f"Invalid URL: {error_msg}"}
    
    try:
        # Extract article text
        article_text = extract_text_from_website(article_url)
        
        if not article_text or len(article_text) < 100:
            return {"error": "Could not extract sufficient text from article"}
        
        # Use AI to extract companies with entity types
        client = get_client()
        
        prompt = f"""Analyze this article and extract ALL companies mentioned along with their entity type AND any related people with their roles.

Article Text:
{article_text[:8000]}

Return a JSON object in this exact format:
{{
    "companies": [
        {{
            "name": "Company Name",
            "entity_type": "VC" or "Angel" or "Startup" or "Government",
            "description": "Brief 1-sentence description if mentioned in article (optional)",
            "role_in_article": "investor" or "portfolio_company" or "mentioned" or "partnership",
            "people": [
                {{
                    "name": "Person Name",
                    "roles": ["CEO", "Co-Founder"] // array of roles at this company
                }}
            ]
        }}
    ]
}}

Rules:
1. Classify as "VC" if described as: venture capital, VC firm, investment firm, fund
2. Classify as "Angel" if described as: angel investor, individual investor
3. Classify as "Startup" if described as: startup, company, tech company, business (not investor)
4. Classify as "Government" if described as: government agency, ministry, department
5. Include role_in_article: "investor" for funders, "portfolio_company" for investments, "partnership" for partnerships, "mentioned" for other mentions
6. For people: Extract key people (founders, executives, VPs) mentioned in relation to each company
7. For VC/Angel companies: Extract Partners, Managing Partners, GPs, Investment Directors
8. For Startups: Extract Founders, Co-Founders, CEO, CTO, CFO, VPs, key executives
9. Only include companies and people clearly mentioned, not generic references
10. Return ONLY the JSON object, no additional text

Example:
{{
    "companies": [
        {{
            "name": "Sequoia Capital",
            "entity_type": "VC",
            "description": "Leading venture capital firm",
            "role_in_article": "investor",
            "people": [
                {{"name": "Michael Moritz", "roles": ["Partner"]}},
                {{"name": "Alfred Lin", "roles": ["Partner"]}},
            ]
        }},
        {{
            "name": "Stripe",
            "entity_type": "Startup",
            "description": "Payment processing platform",
            "role_in_article": "portfolio_company",
            "people": [
                {{"name": "Patrick Collison", "roles": ["Co-Founder", "CEO"]}},
                {{"name": "John Collison", "roles": ["Co-Founder", "President"]}}
            ]
        }}
    ]
}}"""

        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a company and people extraction expert. Extract structured information from articles and return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = response.choices[0].message.content
        if content:
            content = content.strip()
        else:
            return {"error": "AI returned empty response"}
        
        # Clean up JSON formatting
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        data = json.loads(content)
        
        # Handle both old format (array) and new format (object with companies key)
        if isinstance(data, list):
            # Old format: direct array of companies (backward compatibility)
            companies = data
        elif isinstance(data, dict) and 'companies' in data:
            # New format: object with companies array
            companies = data['companies']
        else:
            return {"error": "AI returned invalid format"}
        
        if not isinstance(companies, list):
            return {"error": "AI returned invalid companies format"}
        
        return {
            "companies": companies,
            "article_url": article_url,
            "total_found": len(companies)
        }
        
    except json.JSONDecodeError as e:
        return {"error": f"Failed to parse AI response: {e}"}
    except Exception as e:
        print(f"Failed to extract companies from article: {e}")
        return {"error": str(e)}

def extract_address_from_website(url):
    """Extract address by crawling About Us, Contact, and other relevant pages"""
    import re
    from urllib.parse import urljoin, urlparse
    
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        print(f"URL validation failed: {error_msg}")
        return None
    
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        # Get base domain for link validation
        base_domain = urlparse(url).netloc
        
        # Pages to check (in priority order)
        pages_to_check = []
        
        # First, get the homepage and find About/Contact links
        print(f"Crawling {url} for address information...")
        response = requests.get(url, headers=headers, timeout=10, allow_redirects=True)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Find all links on homepage
            all_links = soup.find_all('a', href=True)
            
            # Keywords that indicate pages likely to have address info
            address_keywords = [
                'contact', 'about', 'about-us', 'aboutus', 'about_us',
                'location', 'locations', 'address', 'find-us', 'findus',
                'office', 'offices', 'reach-us', 'get-in-touch',
                'sales', 'contact-sales', 'contactsales', 'contact_sales'
            ]
            
            # Find relevant links
            for link in all_links:
                href = link.get('href', '').lower()
                link_text = link.get_text().lower().strip()
                
                # Check if link or text matches address keywords
                is_relevant = any(keyword in href or keyword in link_text for keyword in address_keywords)
                
                if is_relevant:
                    # Build absolute URL
                    full_url = urljoin(url, link['href'])
                    
                    # Only follow links on same domain (security)
                    if urlparse(full_url).netloc == base_domain:
                        # Validate the URL
                        is_valid_link, _ = validate_url_safe(full_url)
                        if is_valid_link and full_url not in pages_to_check:
                            pages_to_check.append(full_url)
        
        # Also check common URL patterns directly
        common_paths = ['/contact', '/about', '/about-us', '/contact-us', '/locations', '/about-us/']
        for path in common_paths:
            potential_url = urljoin(url, path)
            if potential_url not in pages_to_check:
                pages_to_check.insert(0, potential_url)  # Add to front (high priority)
        
        # Limit to top 5 pages to avoid excessive crawling
        pages_to_check = pages_to_check[:5]
        
        print(f"Found {len(pages_to_check)} relevant pages to check: {pages_to_check}")
        
        # Crawl each page and extract address
        all_text = ""
        for page_url in pages_to_check:
            try:
                page_response = requests.get(page_url, headers=headers, timeout=10, allow_redirects=True)
                if page_response.status_code == 200:
                    page_soup = BeautifulSoup(page_response.text, 'html.parser')
                    
                    # Remove scripts and styles but keep footer
                    for script in page_soup(["script", "style", "nav"]):
                        script.decompose()
                    
                    page_text = page_soup.get_text()
                    # Clean up whitespace
                    page_text = ' '.join(page_text.split())
                    # Increase limit to 8000 chars per page to capture footer/contact sections at bottom
                    all_text += f"\n\n--- Content from {page_url} ---\n{page_text[:8000]}"
                    print(f"✓ Crawled {page_url}")
            except Exception as e:
                print(f"✗ Failed to crawl {page_url}: {e}")
        
        if not all_text:
            print("No content extracted from any page")
            return None
        
        # Use AI to extract address from all collected text
        client = get_client()
        
        prompt = f"""Extract the physical address from this website content (from About Us, Contact, Locations and other pages):

{all_text[:16000]}

Return JSON with address information. Use null if not found:
{{
    "address": "Full physical address including street, city, state/province, country or null",
    "city": "City name or null",
    "country": "Country name or null"
}}

IMPORTANT: Look carefully for address information. It may be in contact sections, footers, or about pages. Return null only if truly not found."""

        ai_response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract address information from website content. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = ai_response.choices[0].message.content
        if content:
            content = content.strip()
            if content.startswith("```"):
                content = re.sub(r'^```json?\s*', '', content)
                content = re.sub(r'\s*```$', '', content)
            
            result = json.loads(content)
            
            # Return result if we found an address
            if result.get('address'):
                print(f"✓ Address found: {result['address']}")
                return result
            else:
                print("✗ No address found in extracted content")
                return None
        
        return None
        
    except Exception as e:
        print(f"Address extraction failed: {e}")
        return None

def extract_contact_from_website(url):
    """Extract contact information by crawling About Us, Contact, and other relevant pages"""
    import re
    from urllib.parse import urljoin, urlparse
    
    is_valid, error_msg = validate_url_safe(url)
    if not is_valid:
        print(f"URL validation failed: {error_msg}")
        return None
    
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        # Get base domain for link validation
        base_domain = urlparse(url).netloc
        
        # Pages to check (in priority order)
        pages_to_check = []
        
        # First, get the homepage and find Contact/About links
        print(f"Crawling {url} for contact information...")
        response = requests.get(url, headers=headers, timeout=10, allow_redirects=True)
        
        if response.status_code == 200:
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # Find all links on homepage
            all_links = soup.find_all('a', href=True)
            
            # Keywords that indicate pages likely to have contact info
            contact_keywords = [
                'contact', 'about', 'about-us', 'aboutus', 'about_us',
                'reach-us', 'get-in-touch', 'connect', 'team',
                'office', 'offices', 'location', 'locations',
                'sales', 'contact-sales', 'contactsales', 'contact_sales'
            ]
            
            # Find relevant links
            for link in all_links:
                href = link.get('href', '').lower()
                link_text = link.get_text().lower().strip()
                
                # Check if link or text matches contact keywords
                is_relevant = any(keyword in href or keyword in link_text for keyword in contact_keywords)
                
                if is_relevant:
                    # Build absolute URL
                    full_url = urljoin(url, link['href'])
                    
                    # Only follow links on same domain (security)
                    if urlparse(full_url).netloc == base_domain:
                        # Validate the URL
                        is_valid_link, _ = validate_url_safe(full_url)
                        if is_valid_link and full_url not in pages_to_check:
                            pages_to_check.append(full_url)
        
        # Also check common URL patterns directly
        common_paths = ['/contact', '/about', '/about-us', '/contact-us', '/team', '/about-us/']
        for path in common_paths:
            potential_url = urljoin(url, path)
            if potential_url not in pages_to_check:
                pages_to_check.insert(0, potential_url)  # Add to front (high priority)
        
        # Limit to top 5 pages to avoid excessive crawling
        pages_to_check = pages_to_check[:5]
        
        print(f"Found {len(pages_to_check)} relevant pages to check: {pages_to_check}")
        
        # Crawl each page and extract contact info
        all_text = ""
        for page_url in pages_to_check:
            try:
                page_response = requests.get(page_url, headers=headers, timeout=10, allow_redirects=True)
                if page_response.status_code == 200:
                    page_soup = BeautifulSoup(page_response.text, 'html.parser')
                    
                    # Remove scripts and styles but keep footer
                    for script in page_soup(["script", "style", "nav"]):
                        script.decompose()
                    
                    page_text = page_soup.get_text()
                    all_text += f"\n\n--- Content from {page_url} ---\n{page_text[:2000]}"
                    print(f"✓ Crawled {page_url}")
            except Exception as e:
                print(f"✗ Failed to crawl {page_url}: {e}")
        
        if not all_text:
            print("No content extracted from any page")
            return None
        
        # Use AI to extract contact info from all collected text
        client = get_client()
        
        prompt = f"""Extract contact information from this website content (from About Us, Contact, and other pages):

{all_text[:6000]}

Return JSON with contact information. Use null if not found:
{{
    "email": "Contact email address or null",
    "phone": "Phone number or null",
    "facebook_url": "Facebook page URL or null",
    "linkedin_url": "LinkedIn company page URL or null"
}}

IMPORTANT: Look carefully for contact information. It may be in contact sections, footers, or about pages. Extract the official company email (not personal emails). Return null only if truly not found."""

        ai_response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "Extract contact information from website content. Return valid JSON only."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.2
        )
        
        content = ai_response.choices[0].message.content
        if content:
            content = content.strip()
            if content.startswith("```"):
                content = re.sub(r'^```json?\s*', '', content)
                content = re.sub(r'\s*```$', '', content)
            
            result = json.loads(content)
            
            # Return result if we found any contact info
            if any(result.get(field) for field in ['email', 'phone', 'facebook_url', 'linkedin_url']):
                print(f"✓ Contact info found: {list(k for k,v in result.items() if v)}")
                return result
            else:
                print("✗ No contact information found in extracted content")
                return None
        
        return None
        
    except Exception as e:
        print(f"Contact extraction failed: {e}")
        return None

def extract_from_social_media(social_url, data_type='all'):
    """Extract address and contact info from LinkedIn, Facebook, or Instagram pages using AI"""
    import re
    
    is_valid, error_msg = validate_url_safe(social_url)
    if not is_valid:
        print(f"URL validation failed: {error_msg}")
        return None
    
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        print(f"Fetching social media page: {social_url}")
        response = requests.get(social_url, headers=headers, timeout=10, allow_redirects=True)
        
        if response.status_code != 200:
            print(f"Failed to fetch page: {response.status_code}")
            return None
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Remove scripts and styles
        for script in soup(["script", "style", "nav", "header"]):
            script.decompose()
        
        page_text = soup.get_text()
        # Clean up whitespace
        page_text = ' '.join(page_text.split())[:8000]  # Limit to 8000 chars
        
        if not page_text or len(page_text) < 100:
            print("Not enough content extracted - trying screenshot OCR fallback")
            
            # Try screenshot OCR fallback for blocked pages (LinkedIn, etc.)
            try:
                from screenshot_ocr import capture_screenshot, extract_text_from_screenshot
                
                screenshot = capture_screenshot(social_url)
                if screenshot:
                    print("✓ Screenshot captured, extracting with OCR...")
                    
                    # Determine extraction type based on data_type parameter
                    if data_type == 'address':
                        ocr_result = extract_text_from_screenshot(screenshot, extraction_type='address')
                    elif data_type == 'contact':
                        ocr_result = extract_text_from_screenshot(screenshot, extraction_type='contact')
                    else:
                        # For 'all', try address first, then contact
                        ocr_result = extract_text_from_screenshot(screenshot, extraction_type='address')
                        if ocr_result:
                            contact_result = extract_text_from_screenshot(screenshot, extraction_type='contact')
                            if contact_result:
                                ocr_result.update(contact_result)
                    
                    # Determine platform for source tracking
                    platform = "social media"
                    if 'linkedin.com' in social_url.lower():
                        platform = "LinkedIn"
                    elif 'facebook.com' in social_url.lower():
                        platform = "Facebook"
                    elif 'instagram.com' in social_url.lower():
                        platform = "Instagram"
                    
                    if ocr_result:
                        # Add source tracking
                        result = {}
                        for key, value in ocr_result.items():
                            if value:
                                result[key] = value
                                result[f'{key}_source'] = f'{platform} Profile (OCR)'
                        
                        if result:
                            print(f"✓ Data extracted via screenshot OCR: {list(result.keys())}")
                            return result
            except Exception as ocr_error:
                print(f"Screenshot OCR fallback failed: {ocr_error}")
            
            return None
        
        # Determine platform
        platform = "social media"
        if 'linkedin.com' in social_url.lower():
            platform = "LinkedIn"
        elif 'facebook.com' in social_url.lower():
            platform = "Facebook"
        elif 'instagram.com' in social_url.lower():
            platform = "Instagram"
        
        # Use AI to extract information
        client = get_client()
        
        # Build prompt based on what we need
        if data_type == 'address' or data_type == 'all':
            address_prompt = f"""Extract address/location information from this {platform} page:

{page_text}

Return JSON with location info. Use null if not found:
{{
    "address": "Full street address or null",
    "city": "City name or null",
    "country": "Country name or null"
}}

Look for: headquarters, office location, address, based in, located in. Return null only if truly not found."""

            ai_response = client.chat.completions.create(
                model=get_model(),
                messages=[
                    {"role": "system", "content": "Extract location information from social media pages. Return valid JSON only."},
                    {"role": "user", "content": address_prompt}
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
        
        if data_type == 'contact' or data_type == 'all':
            contact_prompt = f"""Extract contact information from this {platform} page:

{page_text}

Return JSON with contact info. Use null if not found:
{{
    "email": "Contact email or null",
    "phone": "Phone number or null"
}}

Look carefully in the about section, contact info section, or company details. Return null only if truly not found."""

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
        
        print(f"✗ No data found on {platform} page")
        return None
        
    except Exception as e:
        print(f"Social media extraction failed: {e}")
        return None
