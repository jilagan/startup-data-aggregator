import os
import requests
from bs4 import BeautifulSoup
from openai import OpenAI
import urllib3

# Suppress SSL warnings when we intentionally disable verification
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

# the newest OpenAI model is "gpt-5" which was released August 7, 2025.
# do not change this unless explicitly requested by the user
AI_INTEGRATIONS_OPENAI_API_KEY = os.environ.get("AI_INTEGRATIONS_OPENAI_API_KEY")
AI_INTEGRATIONS_OPENAI_BASE_URL = os.environ.get("AI_INTEGRATIONS_OPENAI_BASE_URL")

# This is using Replit's AI Integrations service, which provides OpenAI-compatible API access without requiring your own OpenAI API key.
openai_client = OpenAI(
    api_key=AI_INTEGRATIONS_OPENAI_API_KEY,
    base_url=AI_INTEGRATIONS_OPENAI_BASE_URL
)

def extract_title_from_website(url):
    """Extract the title from a website URL."""
    try:
        blocked_domains = ['crunchbase.com', 'tracxn.com']
        
        if any(domain in url.lower() for domain in blocked_domains):
            return None
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        # Try with SSL verification first
        try:
            response = requests.get(url, headers=headers, timeout=10, verify=True)
            response.raise_for_status()
        except requests.exceptions.SSLError:
            # Retry without SSL verification if SSL error occurs
            print(f"SSL error for {url}, retrying without verification...")
            response = requests.get(url, headers=headers, timeout=10, verify=False)
            response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Try to get the title tag
        if soup.title and soup.title.string:
            return soup.title.string.strip()
        
        # Try og:title meta tag as fallback
        og_title = soup.find('meta', property='og:title')
        if og_title and og_title.get('content'):
            return og_title['content'].strip()
        
        # Return URL as last resort
        return url.split('/')[-1] or url
    except Exception as e:
        print(f"Error extracting title from {url}: {e}")
        return url.split('/')[-1] or url

def extract_text_from_website(url, prioritize_section=None):
    """Extract text content from a website URL, optionally prioritizing specific sections."""
    try:
        # Blocklist: sites that block web scraping
        blocked_domains = ['crunchbase.com', 'tracxn.com']
        
        if any(domain in url.lower() for domain in blocked_domains):
            print(f"Skipping blocked domain: {url}")
            return None
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'
        }
        
        # Try with SSL verification first
        try:
            response = requests.get(url, headers=headers, timeout=10, verify=True)
            response.raise_for_status()
        except requests.exceptions.SSLError:
            # Retry without SSL verification if SSL error occurs
            print(f"SSL error for {url}, retrying without verification...")
            response = requests.get(url, headers=headers, timeout=10, verify=False)
            response.raise_for_status()
        
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # Remove script and style elements
        for script in soup(["script", "style", "nav", "footer", "header"]):
            script.decompose()
        
        # Get text from common content areas
        text_content = []
        
        # If looking for "About Us" section, prioritize it
        if prioritize_section == 'about':
            about_section = soup.find(lambda tag: tag.name in ['section', 'div', 'article'] and 
                                      tag.get_text() and
                                      any(keyword in tag.get_text().lower() for keyword in ['about us', 'about', 'who we are', 'our story', 'our mission']))
            if about_section:
                text_content.insert(0, about_section.get_text(separator=' ', strip=True))
        
        # If looking for "Contact Us" section, prioritize it
        elif prioritize_section == 'contact':
            contact_section = soup.find(lambda tag: tag.name in ['section', 'div', 'article', 'footer'] and 
                                        tag.get_text() and
                                        any(keyword in tag.get_text().lower() for keyword in ['contact us', 'contact', 'get in touch', 'reach us', 'find us']))
            if contact_section:
                text_content.insert(0, contact_section.get_text(separator=' ', strip=True))
        
        # If looking for "Portfolio" section, prioritize it
        elif prioritize_section == 'portfolio':
            portfolio_section = soup.find(lambda tag: tag.name in ['section', 'div', 'article', 'main'] and 
                                         tag.get_text() and
                                         any(keyword in tag.get_text().lower() for keyword in ['portfolio', 'our companies', 'our investments', 'investees', 'our portfolio', 'companies we back', 'backed companies']))
            if portfolio_section:
                # Get the full portfolio section text
                portfolio_text = portfolio_section.get_text(separator=' ', strip=True)
                text_content.insert(0, portfolio_text)
        
        # Try to find main content areas
        main_content = soup.find('main') or soup.find('article') or soup.find(class_=['content', 'main-content', 'about', 'portfolio'])
        
        if main_content:
            text_content.append(main_content.get_text(separator=' ', strip=True))
        else:
            # Fallback to body
            text_content.append(soup.body.get_text(separator=' ', strip=True) if soup.body else '')
        
        # Get meta description (always useful)
        meta_desc = soup.find('meta', attrs={'name': 'description'})
        if meta_desc and meta_desc.get('content'):
            text_content.insert(0, meta_desc['content'])
        
        # Combine and clean up
        full_text = ' '.join(text_content)
        # Remove excessive whitespace
        full_text = ' '.join(full_text.split())
        
        # Limit to first 8000 characters to avoid token limits
        return full_text[:8000]
    except Exception as e:
        print(f"Error extracting text from {url}: {e}")
        return None

def extract_company_description(website_text, company_name, entity_type='Startup'):
    """Use LLM to extract a concise company description from website text."""
    try:
        entity_context = {
            'Startup': 'a startup company',
            'VC': 'a venture capital firm',
            'Angel': 'an angel investor or angel network'
        }.get(entity_type, 'a company')
        
        prompt = f"""You are analyzing the website content of {company_name}, which is {entity_context}.

Website Content:
{website_text}

Task: Extract a concise, professional description of this {entity_type.lower()} (1-2 sentences, maximum 200 characters).

The description should:
- Be factual and professional
- Focus on what they do, their focus area, or their mission
- NOT include contact info, addresses, or navigation text
- Be suitable for a business directory

Respond with ONLY the description text, nothing else."""

        response = openai_client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": "You are a professional business analyst who extracts concise company descriptions from website content."},
                {"role": "user", "content": prompt}
            ],
            max_tokens=150
        )
        
        description = response.choices[0].message.content
        if not description:
            return None
            
        description = description.strip()
        
        # Clean up the description
        description = description.strip('"').strip("'").strip()
        
        # Ensure it's not too long
        if len(description) > 250:
            description = description[:247] + "..."
        
        return description
    except Exception as e:
        print(f"Error using LLM to extract description: {e}")
        return None

def get_description_from_url(url, company_name, entity_type='Startup'):
    """Complete pipeline: fetch website, extract text, use LLM to get description."""
    # Extract text from website, prioritizing "About Us" sections
    website_text = extract_text_from_website(url, prioritize_section='about')
    if not website_text:
        return None
    
    # Use LLM to extract description
    description = extract_company_description(website_text, company_name, entity_type)
    return description
