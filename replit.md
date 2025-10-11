# Startup Data Aggregator

## Overview
A web application that aggregates startup data from legal sources (primarily TechCrunch RSS feeds) and provides a searchable interface to browse companies, founders, and funding information.

## Recent Changes (October 11, 2025)
- Initial project setup
- Created PostgreSQL database with schema for companies, co-founders, and funding rounds
- Built Flask backend API with filtering and search capabilities
- Implemented TechCrunch RSS feed scraper
- Created responsive frontend with search/filter functionality
- Added manual data entry interface for admin use

## Project Architecture

### Backend (Flask)
- `app.py`: Main Flask application with REST API endpoints
  - `/api/companies`: GET (with filters), POST (add new)
  - `/api/companies/<id>`: GET company details
  - `/api/stats`: Dashboard statistics
- `scraper.py`: TechCrunch RSS feed scraper

### Frontend
- `templates/index.html`: Main application interface
- `static/css/style.css`: Responsive styling
- `static/js/app.js`: Client-side logic for filtering and display

### Database Schema
- **companies**: Main company data
- **co_founders**: Founder information
- **company_founders**: Junction table linking companies and founders
- **funding_rounds**: Funding history for each company

## Data Sources
- TechCrunch RSS feeds (legal, with attribution)
- Manual entry for data from other sources

## User Preferences
None specified yet.
