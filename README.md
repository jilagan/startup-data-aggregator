# Startup Data Aggregator

A web application that legally aggregates and displays startup data from various sources including TechCrunch RSS feeds.

## Features

- **Legal Data Collection**: Scrapes startup data from TechCrunch RSS feeds with proper attribution
- **PostgreSQL Database**: Stores companies, co-founders, and funding information
- **Interactive Frontend**: Browse, search, and filter startups by sector and funding stage
- **Manual Data Entry**: Add companies manually through the admin interface
- **Extensible Architecture**: Easy to add more data sources and APIs

## Data Sources

- TechCrunch RSS Feeds (Startups, Funding, Venture Capital)
- Manual entry for data from other sources

## Database Schema

### Companies
- Company Name
- Description
- Year Founded
- Sector
- Funding Stage
- Projected Valuation
- Website URL
- Data Source

### Co-Founders
- Name
- Title
- Bio

### Funding Rounds
- Round Name
- Amount
- Currency
- Date
- Investors

## Usage

### Running the Application

The Flask web server runs automatically on port 5000.

### Running the Scraper

To collect startup data from TechCrunch:

```bash
python scraper.py
```

This will scrape the latest startup articles from TechCrunch RSS feeds and populate the database.

### Adding Companies Manually

Use the "Add Company" button in the web interface to manually enter startup data.

## Tech Stack

- **Backend**: Flask (Python)
- **Database**: PostgreSQL
- **Frontend**: Vanilla JavaScript, HTML, CSS
- **Data Collection**: BeautifulSoup, feedparser

## Legal Compliance

All data collection follows legal guidelines:
- Uses publicly available RSS feeds with proper attribution
- Respects Terms of Service of data sources
- Links back to original content
- Manual entry option for data from restricted sources
