import os
from openai import OpenAI
import json
import re

def get_client():
    """Get OpenAI client - uses user's API key if available"""
    if os.environ.get("OPENAI_API_KEY"):
        return OpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
    return OpenAI(
        api_key=os.environ.get("AI_INTEGRATIONS_OPENAI_API_KEY"),
        base_url=os.environ.get("AI_INTEGRATIONS_OPENAI_BASE_URL")
    )

def get_model():
    """Get the appropriate model based on API key source"""
    if os.environ.get("OPENAI_API_KEY"):
        return "gpt-4o"
    return "gpt-4o-mini"

def validate_news_article(company_name, article):
    """
    Validate if a news article is actually about the specified company.
    Returns: (is_valid: bool, reason: str)
    """
    
    client = get_client()
    
    prompt = f"""You are a data validator. Check if this news article is ACTUALLY about the company "{company_name}".

COMPANY NAME: {company_name}

ARTICLE TO VALIDATE:
- Title: {article.get('title', '')}
- Description: {article.get('description', '')}
- URL: {article.get('url', '')}

VALIDATION TASK:
1. Check if the article is specifically about "{company_name}"
2. Watch for similar but different company names (e.g., "Sage Group" is NOT "Sagesoft Solutions")
3. Accept variations with legal suffixes: "Inc.", "LLC", "Ltd.", "Corporation", "Corp.", "Limited", "Pte Ltd", etc.
   - Example: "Sagesoft Solutions Inc." IS the same as "Sagesoft Solutions" ✓
   - Example: "Ninja Van Ltd." IS the same as "Ninja Van" ✓

Return JSON:
{{
    "is_valid": true or false,
    "confidence": "high" or "medium" or "low",
    "reason": "Brief explanation"
}}

RED FLAGS (mark as FALSE):
- Article is about a different company with similar name (e.g., "Sage Group" vs "Sagesoft Solutions")
- Article is about a person/topic, not the company
- Company name doesn't match (partial matches like "Sage" for "Sagesoft Solutions" are NOT valid)
- Generic industry news that doesn't mention this specific company

ACCEPT AS VALID:
- Same company name with/without legal suffixes (Inc., LLC, Ltd., Corp., etc.)
- Same company with minor capitalization differences

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a precise data validator. Be strict about company name matching."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1
        )
        
        content = response.choices[0].message.content
        
        # Clean up response
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        result = json.loads(content)
        
        is_valid = result.get('is_valid', False)
        reason = result.get('reason', 'Validation failed')
        
        return is_valid, reason
        
    except Exception as e:
        print(f"News article validation failed: {e}")
        return True, f"Validation error: {e}"  # Default to keeping article on error

def validate_funding_round(company_name, round_data, news_articles):
    """
    Validate if a funding round is real by checking against news articles.
    Returns: (is_valid: bool, reason: str)
    """
    
    # Combine news articles
    news_text = ""
    for article in news_articles[:10]:
        news_text += f"\nArticle: {article.get('title', '')} - {article.get('description', '')}\nURL: {article.get('url', '')}"
    
    if not news_text.strip():
        return False, "No news articles to validate against"
    
    client = get_client()
    
    prompt = f"""You are a data validator. Verify if this funding information is ACTUALLY TRUE for {company_name}.

CLAIMED FUNDING DATA:
- Company: {company_name}
- Round: {round_data.get('round_name')}
- Amount: {round_data.get('currency', '')} {round_data.get('amount', '')}
- Investors: {round_data.get('investors', 'None listed')}
- Date: {round_data.get('round_date', 'Unknown')}

NEWS ARTICLES TO CHECK:
{news_text[:8000]}

VALIDATION TASK:
1. Check if ANY article explicitly states that {company_name} raised this specific funding
2. Look for exact mentions like "{company_name} raised", "{company_name} secured", "{company_name} closed"
3. Verify the amount and investors match what's claimed

Return JSON:
{{
    "is_valid": true or false,
    "confidence": "high" or "medium" or "low",
    "reason": "Explanation of why it's valid or invalid",
    "supporting_evidence": "Quote from article if valid, or null"
}}

CRITICAL RULES:
- Mark FALSE if company name doesn't appear with the funding in articles
- Mark FALSE if it's from generic guides like "How Series B works"
- Mark FALSE if it's from investor portfolio lists without explicit funding announcement
- Mark FALSE if investor names sound generic (e.g., "Venture Capitalist Alpha", "VC Beta")
- Mark TRUE only if there's clear evidence {company_name} received this specific funding
- If uncertain, mark FALSE (better safe than sorry)

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a strict data validator. Reject anything suspicious or unverified."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1  # Low temperature for consistent validation
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        validation = json.loads(content)
        
        is_valid = validation.get('is_valid', False)
        confidence = validation.get('confidence', 'low')
        reason = validation.get('reason', 'No reason provided')
        
        # Extra strict: reject if low confidence even if marked valid
        if is_valid and confidence == 'low':
            is_valid = False
            reason = f"Low confidence validation rejected. {reason}"
        
        return is_valid, reason
        
    except Exception as e:
        print(f"Validation failed: {e}")
        return False, f"Validation error: {e}"

def validate_investor_relationship(company_name, investor_name, investor_type, news_articles):
    """
    Validate if an investor actually invested in a company.
    Returns: (is_valid: bool, reason: str)
    """
    
    # Combine news articles
    news_text = ""
    for article in news_articles[:10]:
        news_text += f"\nArticle: {article.get('title', '')} - {article.get('description', '')}\nURL: {article.get('url', '')}"
    
    if not news_text.strip():
        return False, "No news articles to validate against"
    
    client = get_client()
    
    prompt = f"""You are a data validator. Verify if this investor relationship is ACTUALLY TRUE.

CLAIMED RELATIONSHIP:
- Company: {company_name}
- Investor: {investor_name} ({investor_type})
- Claim: {investor_name} invested in {company_name}

NEWS ARTICLES TO CHECK:
{news_text[:8000]}

VALIDATION TASK:
1. Check if ANY article explicitly states that {investor_name} invested in {company_name}
2. Look for phrases like "led by {investor_name}", "raised from {investor_name}", "{investor_name} invested"
3. Verify the investor is actually connected to this specific company

Return JSON:
{{
    "is_valid": true or false,
    "confidence": "high" or "medium" or "low",
    "reason": "Explanation of why it's valid or invalid",
    "supporting_evidence": "Quote from article if valid, or null"
}}

RED FLAGS (mark as FALSE):
- Investor has generic placeholder name (e.g., "Venture Capitalist Alpha", "VC Beta", "Angel Investor X")
- Article just lists top VCs without connecting them to {company_name}
- Investor mentioned in different context (portfolio list, industry overview)
- No explicit statement of investment in {company_name}
- If uncertain, mark FALSE

Return valid JSON only."""

    try:
        response = client.chat.completions.create(
            model=get_model(),
            messages=[
                {"role": "system", "content": "You are a strict data validator. Reject anything suspicious or unverified."},
                {"role": "user", "content": prompt}
            ],
            temperature=0.1
        )
        
        content = response.choices[0].message.content
        
        if content.startswith("```"):
            content = re.sub(r'^```json?\s*', '', content)
            content = re.sub(r'\s*```$', '', content)
        
        validation = json.loads(content)
        
        is_valid = validation.get('is_valid', False)
        confidence = validation.get('confidence', 'low')
        reason = validation.get('reason', 'No reason provided')
        
        # Extra strict: reject if low confidence
        if is_valid and confidence == 'low':
            is_valid = False
            reason = f"Low confidence validation rejected. {reason}"
        
        return is_valid, reason
        
    except Exception as e:
        print(f"Validation failed: {e}")
        return False, f"Validation error: {e}"
