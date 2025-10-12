import feedparser
import requests
from bs4 import BeautifulSoup
import psycopg2
import os
from datetime import datetime
import re

class StartupScraper:
    def __init__(self):
        self.conn = psycopg2.connect(os.environ['DATABASE_URL'])
        self.cur = self.conn.cursor()
    
    def scrape_techcrunch_startups(self):
        feeds = [
            'https://techcrunch.com/category/startups/feed/',
            'https://techcrunch.com/tag/funding/feed/',
            'https://techcrunch.com/category/venture/feed/'
        ]
        
        companies_added = 0
        
        for feed_url in feeds:
            print(f"Scraping feed: {feed_url}")
            feed = feedparser.parse(feed_url)
            
            for entry in feed.entries:
                try:
                    company_data = self.extract_company_from_article(entry)
                    if company_data:
                        self.save_company(company_data)
                        companies_added += 1
                except Exception as e:
                    print(f"Error processing entry: {str(e)}")
                    continue
        
        self.conn.commit()
        print(f"Added {companies_added} companies from TechCrunch feeds")
        return companies_added
    
    def extract_company_from_article(self, entry):
        title = entry.get('title', '')
        description = entry.get('summary', '')
        link = entry.get('link', '')
        
        if not any(keyword in title.lower() for keyword in ['raises', 'funding', 'startup', 'launches', 'series', 'seed']):
            return None
        
        company_name = self.extract_company_name(title)
        if not company_name:
            return None
        
        funding_info = self.extract_funding_info(title, description)
        location_info = self.extract_location(title, description)
        
        company_data = {
            'name': company_name,
            'description': description[:500] if description else None,
            'website_url': link,
            'source': 'TechCrunch',
            'sector': self.extract_sector(description),
            'funding_stage': funding_info.get('stage'),
            'funding_amount': funding_info.get('amount'),
            'country': location_info.get('country'),
            'city': location_info.get('city'),
            'region': location_info.get('region')
        }
        
        return company_data
    
    def extract_company_name(self, title):
        patterns = [
            r'^([A-Z][A-Za-z0-9\s]+?)\s+(?:raises|secures|lands|gets|closes)',
            r'^([A-Z][A-Za-z0-9\s]+?)\s+(?:launches|announces)',
            r'(?:Startup\s+)?([A-Z][A-Za-z0-9\s]+?)\s+raises',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, title)
            if match:
                name = match.group(1).strip()
                if len(name) > 2 and len(name) < 50:
                    return name
        
        return None
    
    def extract_funding_info(self, title, description):
        info = {'stage': None, 'amount': None}
        
        text = (title + ' ' + description).lower()
        
        if 'series a' in text:
            info['stage'] = 'Series A'
        elif 'series b' in text:
            info['stage'] = 'Series B'
        elif 'series c' in text:
            info['stage'] = 'Series C'
        elif 'seed' in text:
            info['stage'] = 'Seed'
        elif 'pre-seed' in text:
            info['stage'] = 'Pre-Seed'
        
        amount_pattern = r'\$(\d+(?:\.\d+)?)\s*(million|billion|M|B)'
        match = re.search(amount_pattern, text, re.IGNORECASE)
        if match:
            amount = float(match.group(1))
            unit = match.group(2).lower()
            if unit in ['billion', 'b']:
                amount *= 1000
            info['amount'] = amount
        
        return info
    
    def extract_sector(self, description):
        sectors = {
            'AI': ['artificial intelligence', 'machine learning', 'ai', 'ml'],
            'Fintech': ['fintech', 'financial', 'payment', 'banking'],
            'Healthcare': ['health', 'medical', 'biotech', 'pharma'],
            'E-commerce': ['e-commerce', 'ecommerce', 'retail', 'marketplace'],
            'SaaS': ['saas', 'software as a service', 'enterprise software'],
            'Cybersecurity': ['security', 'cybersecurity', 'cyber'],
            'EdTech': ['education', 'edtech', 'learning'],
            'Climate': ['climate', 'sustainability', 'green', 'renewable'],
        }
        
        description_lower = description.lower()
        for sector, keywords in sectors.items():
            if any(keyword in description_lower for keyword in keywords):
                return sector
        
        return 'Other'
    
    def extract_location(self, title, description):
        location = {'country': None, 'city': None, 'region': None}
        text = (title + ' ' + description).lower()
        
        # US cities
        us_cities = {
            'san francisco': ('USA', 'San Francisco', 'California'),
            'new york': ('USA', 'New York', 'New York'),
            'boston': ('USA', 'Boston', 'Massachusetts'),
            'seattle': ('USA', 'Seattle', 'Washington'),
            'austin': ('USA', 'Austin', 'Texas'),
            'los angeles': ('USA', 'Los Angeles', 'California'),
            'chicago': ('USA', 'Chicago', 'Illinois'),
            'miami': ('USA', 'Miami', 'Florida'),
        }
        
        # International cities
        international = {
            'london': ('UK', 'London', 'England'),
            'singapore': ('Singapore', 'Singapore', 'Singapore'),
            'berlin': ('Germany', 'Berlin', 'Berlin'),
            'paris': ('France', 'Paris', 'Île-de-France'),
            'amsterdam': ('Netherlands', 'Amsterdam', 'North Holland'),
            'bangalore': ('India', 'Bangalore', 'Karnataka'),
            'beijing': ('China', 'Beijing', 'Beijing'),
            'tokyo': ('Japan', 'Tokyo', 'Tokyo'),
            'toronto': ('Canada', 'Toronto', 'Ontario'),
        }
        
        all_locations = {**us_cities, **international}
        
        for city_key, (country, city, region) in all_locations.items():
            if city_key in text:
                location['country'] = country
                location['city'] = city
                location['region'] = region
                break
        
        # Fallback to country patterns if no city found
        if not location['country']:
            if 'based in' in text or 'headquartered in' in text:
                if 'us' in text or 'united states' in text or 'california' in text:
                    location['country'] = 'USA'
                elif 'uk' in text or 'britain' in text:
                    location['country'] = 'UK'
                elif 'india' in text:
                    location['country'] = 'India'
        
        return location
    
    def save_company(self, company_data):
        self.cur.execute("""
            SELECT id FROM companies WHERE name = %s OR %s = ANY(aliases)
        """, (company_data['name'], company_data['name']))
        
        if self.cur.fetchone():
            print(f"Company {company_data['name']} already exists, skipping")
            return
        
        self.cur.execute("""
            INSERT INTO companies (name, description, sector, funding_stage, website_url, source, country, city, region)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (
            company_data['name'],
            company_data['description'],
            company_data['sector'],
            company_data['funding_stage'],
            company_data['website_url'],
            company_data['source'],
            company_data.get('country'),
            company_data.get('city'),
            company_data.get('region')
        ))
        
        company_id = self.cur.fetchone()[0]
        
        if company_data.get('funding_amount'):
            self.cur.execute("""
                INSERT INTO funding_rounds (company_id, round_name, amount, currency)
                VALUES (%s, %s, %s, %s)
            """, (
                company_id,
                company_data['funding_stage'],
                company_data['funding_amount'],
                'USD'
            ))
        
        print(f"Added company: {company_data['name']}")
    
    def close(self):
        self.cur.close()
        self.conn.close()

if __name__ == '__main__':
    scraper = StartupScraper()
    scraper.scrape_techcrunch_startups()
    scraper.close()
