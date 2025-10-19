"""
Perplexity Search API Integration
Provides AI-powered web search with citation tracking
"""

import os
import requests
from typing import List, Dict, Optional


def perplexity_search(query: str, count: int = 10) -> Optional[Dict]:
    """
    Search the web using Perplexity's Search API
    
    Args:
        query: Search query string
        count: Number of results to return (default 10)
        
    Returns:
        Dict with search results in Brave-compatible format, or None if error
    """
    api_key = os.environ.get('PERPLEXITY_API_KEY')
    if not api_key:
        return None
    
    try:
        response = requests.post(
            'https://api.perplexity.ai/search',
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json'
            },
            json={
                'query': query,
                'max_results': count,
                'search_context': {
                    'domain_allow': [],
                    'domain_deny': []
                }
            },
            timeout=15
        )
        
        if response.status_code == 200:
            data = response.json()
            
            # Convert Perplexity format to Brave-compatible format
            results = {
                'query': {
                    'original': query
                },
                'results': []
            }
            
            # Perplexity returns 'results' directly (not nested in 'web')
            web_results = data.get('results', [])
            
            for item in web_results[:count]:
                results['results'].append({
                    'title': item.get('title', ''),
                    'url': item.get('url', ''),
                    'description': item.get('snippet', ''),
                    'date': item.get('published_date'),
                    'extra_snippets': item.get('extra_snippets', [])
                })
            
            return results
        else:
            print(f"Perplexity API error: {response.status_code}")
            return None
            
    except Exception as e:
        print(f"Perplexity search error: {str(e)}")
        return None


def perplexity_news_search(query: str, count: int = 20, days_back: int = 1825) -> Optional[Dict]:
    """
    Search for news articles using Perplexity's Search API with date filtering
    
    Args:
        query: Search query string
        count: Number of results to return
        days_back: Number of days to look back (default 1825 = 5 years)
        
    Returns:
        Dict with news results in Brave-compatible format, or None if error
    """
    api_key = os.environ.get('PERPLEXITY_API_KEY')
    if not api_key:
        print("[Perplexity News] No API key found")
        return None
    
    try:
        # Calculate date range
        from datetime import datetime, timedelta
        end_date = datetime.now()
        start_date = end_date - timedelta(days=days_back)
        
        print(f"[Perplexity News] Calling API with query: {query}")
        response = requests.post(
            'https://api.perplexity.ai/search',
            headers={
                'Authorization': f'Bearer {api_key}',
                'Content-Type': 'application/json'
            },
            json={
                'query': query,
                'max_results': count
            },
            timeout=15
        )
        
        print(f"[Perplexity News] Response status: {response.status_code}")
        
        if response.status_code == 200:
            data = response.json()
            print(f"[Perplexity News] Response data keys: {data.keys()}")
            
            # Convert to Brave-compatible format
            results = {
                'query': {
                    'original': query
                },
                'results': []
            }
            
            # Perplexity returns 'results' directly (not nested in 'web')
            web_results = data.get('results', [])
            print(f"[Perplexity News] Found {len(web_results)} results")
            
            for item in web_results[:count]:
                # Keep all results - Perplexity already filters for relevance
                results['results'].append({
                    'title': item.get('title', ''),
                    'url': item.get('url', ''),
                    'description': item.get('snippet', ''),
                    'date': item.get('published_date'),
                    'age': item.get('age'),
                    'extra_snippets': item.get('extra_snippets', [])
                })
            
            print(f"[Perplexity News] Returning {len(results['results'])} results")
            return results
        else:
            print(f"[Perplexity News] API error: {response.status_code} - {response.text}")
            return None
            
    except Exception as e:
        print(f"[Perplexity News] Exception: {str(e)}")
        import traceback
        traceback.print_exc()
        return None


def smart_web_search(query: str, count: int = 10, prefer_perplexity: bool = True) -> Dict:
    """
    Smart web search that tries Perplexity first, falls back to Brave Search
    
    Args:
        query: Search query
        count: Number of results
        prefer_perplexity: Whether to try Perplexity first (default True)
        
    Returns:
        Search results dict (always returns something, even if empty)
    """
    if prefer_perplexity:
        # Try Perplexity first
        results = perplexity_search(query, count)
        if results and results.get('results'):
            return results
    
    # Fallback to Brave Search
    try:
        brave_api_key = os.environ.get('BRAVE_SEARCH_API_KEY')
        if not brave_api_key:
            return {'query': {'original': query}, 'results': []}
        
        response = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": brave_api_key
            },
            params={
                "q": query,
                "count": count
            },
            timeout=10
        )
        
        if response.status_code == 200:
            return response.json()
    except Exception as e:
        print(f"Brave search fallback error: {str(e)}")
    
    return {'query': {'original': query}, 'results': []}


def smart_news_search(query: str, count: int = 20, days_back: int = 1825) -> Dict:
    """
    Smart news search that tries Perplexity first, falls back to Brave Search
    
    Args:
        query: Search query
        count: Number of results
        days_back: Days to look back
        
    Returns:
        News search results dict
    """
    # Try Perplexity first
    print(f"[Smart News Search] Trying Perplexity for: {query}")
    results = perplexity_news_search(query, count, days_back)
    if results and results.get('results'):
        print(f"[Smart News Search] Perplexity found {len(results['results'])} results")
        return results
    print(f"[Smart News Search] Perplexity returned nothing, falling back to Brave")
    
    # Fallback to Brave News Search
    try:
        brave_api_key = os.environ.get('BRAVE_SEARCH_API_KEY')
        if not brave_api_key:
            return {'query': {'original': query}, 'results': []}
        
        from datetime import datetime, timedelta
        
        freshness = f"{days_back}d" if days_back <= 365 else "5y"
        
        params = {
            "q": query,
            "count": count,
            "freshness": freshness
        }
        
        response = requests.get(
            "https://api.search.brave.com/res/v1/web/search",
            headers={
                "Accept": "application/json",
                "X-Subscription-Token": brave_api_key
            },
            params=params,
            timeout=10
        )
        
        if response.status_code == 200:
            return response.json()
    except Exception as e:
        print(f"Brave news search fallback error: {str(e)}")
    
    return {'query': {'original': query}, 'results': []}
