"""
Screenshot-based OCR using Playwright and OpenAI Vision API
Bypasses content blocking by capturing screenshots and extracting text
"""

import os
import base64
from playwright.sync_api import sync_playwright
from openai import OpenAI

def get_client():
    """Get OpenAI client"""
    api_key = os.environ.get('OPENAI_API_KEY')
    if not api_key:
        raise ValueError("OPENAI_API_KEY not configured")
    return OpenAI(api_key=api_key)

def capture_screenshot(url, timeout=30000):
    """
    Capture screenshot of a URL using Playwright headless browser
    
    Args:
        url: The URL to screenshot
        timeout: Timeout in milliseconds (default 30 seconds)
    
    Returns:
        Base64 encoded screenshot image or None if failed
    """
    try:
        # Find Nix chromium executable
        import subprocess
        chromium_path = subprocess.check_output(['which', 'chromium']).decode().strip()
        
        with sync_playwright() as p:
            # Launch headless Chromium using Nix executable
            browser = p.chromium.launch(
                headless=True,
                executable_path=chromium_path,
                args=['--no-sandbox', '--disable-setuid-sandbox', '--disable-dev-shm-usage']
            )
            
            # Create new page
            page = browser.new_page()
            
            # Navigate to URL
            page.goto(url, timeout=timeout, wait_until='networkidle')
            
            # Take screenshot
            screenshot_bytes = page.screenshot(full_page=True, type='png')
            
            # Close browser
            browser.close()
            
            # Convert to base64
            screenshot_base64 = base64.b64encode(screenshot_bytes).decode('utf-8')
            
            return screenshot_base64
            
    except Exception as e:
        print(f"Screenshot capture failed for {url}: {e}")
        return None

def extract_text_from_screenshot(screenshot_base64, extraction_type='general'):
    """
    Extract text from screenshot using OpenAI Vision API
    
    Args:
        screenshot_base64: Base64 encoded screenshot
        extraction_type: Type of extraction ('general', 'founder', 'contact', 'address')
    
    Returns:
        Extracted text or structured data
    """
    try:
        client = get_client()
        
        # Build prompt based on extraction type
        if extraction_type == 'founder':
            prompt = """Analyze this screenshot and extract any founder or co-founder names visible.
Look for:
- Profile names with titles like "Founder", "Co-Founder", "CEO", "Founding Partner"
- Names in "About" or "Team" sections with founder roles
- LinkedIn profile names with founder/CEO titles

Return a JSON object with this structure:
{
    "founders": ["Name 1", "Name 2"],
    "company_name": "extracted company name if visible"
}

If no founders are visible, return empty arrays."""

        elif extraction_type == 'contact':
            prompt = """Extract all contact information visible in this screenshot:
- Email addresses
- Phone numbers
- Social media links (LinkedIn, Facebook, Twitter/X, Instagram)

Return a JSON object:
{
    "email": "email@example.com or null",
    "phone": "phone number or null",
    "linkedin": "LinkedIn URL or null",
    "facebook": "Facebook URL or null",
    "twitter": "Twitter URL or null",
    "instagram": "Instagram URL or null"
}"""

        elif extraction_type == 'address':
            prompt = """Extract address information visible in this screenshot:
- Street address
- City
- State/Province
- Country
- ZIP/Postal code

Return a JSON object:
{
    "address": "Full street address or null",
    "city": "City name or null",
    "country": "Country name or null"
}"""

        else:  # general
            prompt = """Extract all visible text from this screenshot. Focus on:
- Main headings and titles
- Company information
- Contact details
- Names and roles
- Any structured data

Return the extracted text in a clear, organized format."""

        # Call Vision API
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": prompt
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{screenshot_base64}"
                            }
                        }
                    ]
                }
            ],
            temperature=0.2,
            max_tokens=1000
        )
        
        content = response.choices[0].message.content
        
        # Try to parse as JSON for structured extraction types
        if extraction_type in ['founder', 'contact', 'address']:
            import json
            import re
            
            # Clean up JSON formatting
            if content.startswith("```"):
                content = re.sub(r'^```json?\s*', '', content)
                content = re.sub(r'\s*```$', '', content)
            
            return json.loads(content)
        
        return content
        
    except Exception as e:
        print(f"OCR extraction failed: {e}")
        return None

def extract_linkedin_profile_info(linkedin_url):
    """
    Extract founder information from LinkedIn profile using screenshot OCR
    
    Args:
        linkedin_url: LinkedIn profile URL
    
    Returns:
        Dict with founder name and company info, or None
    """
    # Capture screenshot
    screenshot = capture_screenshot(linkedin_url)
    
    if not screenshot:
        return None
    
    # Extract founder info using Vision API
    result = extract_text_from_screenshot(screenshot, extraction_type='founder')
    
    return result

def extract_contact_from_blocked_page(url):
    """
    Extract contact info from a page that blocks scraping, using screenshot OCR
    
    Args:
        url: URL of the blocked page
    
    Returns:
        Dict with contact information, or None
    """
    # Capture screenshot
    screenshot = capture_screenshot(url)
    
    if not screenshot:
        return None
    
    # Extract contact info using Vision API
    result = extract_text_from_screenshot(screenshot, extraction_type='contact')
    
    return result
