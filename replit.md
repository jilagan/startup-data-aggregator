# Startup Data Aggregator

## Overview
A web application that aggregates startup data from legal sources, focusing on Philippine startups and their investors. The system tracks companies, VCs, Angels, co-founders, funding history, and provides a searchable interface with entity type classification.

## Recent Changes (October 11, 2025)
### Multi-Sector Support & Data Validation (Latest)
- **Multi-Sector Tags**: Companies can now have multiple sectors (e.g., "B2B SaaS, Fintech, Retail Tech")
- **Database Schema**: Converted sector from varchar to text[] array for multi-tag support
- **Frontend Multi-Select**: Both Add and Edit forms now support multiple sector selection
- **Sector Display**: Company details and portfolio views show all sectors joined with commas
- **Array Filtering**: PostgreSQL array contains operator (@>) used for sector-based filtering
- **Template Text Validation**: Fixed AI extraction bug that saved prompt template text as actual co-founder data
- **Founder Name Validation**: Added `is_valid_founder_name()` function to filter out placeholder text like "Founder names if mentioned"
- **Data Cleanup**: Removed invalid template text from database; validated all founder insertion points
- **AI Prompt Enhancement**: Updated extraction prompts to use empty arrays instead of text examples

### Context-Based Location Inference
- **Smart Country Detection**: System now infers country from funding rounds and investor data
- **Philippine Government Signals**: Detects "Philippine government" in funding rounds → automatically sets country to Philippines
- **Investor Location**: Uses investor country to infer startup location (e.g., IdeaSpace VC → Philippines)
- **Partial Data Display**: Shows country/city even without full street address
- **Example**: Packworks shows "Philippines, Manila" based on government funding context

### Entity Merge Tool & Terminology Consistency
- **Merge Duplicate Companies**: New merge tool allows combining duplicate entities through UI
- **Safe Data Transfer**: Merges transfer all relationships (funding rounds, VC portfolio, news, co-founders, change logs)
- **Merge Preview**: Side-by-side comparison before merging with user confirmation
- **Terminology Fix**: Standardized all dropdowns to use "VC" and "Angel" consistently (removed "Venture Capital" variant)
- **Change Tracking**: All merges logged in change_logs with full audit trail
- **API Endpoint**: POST /api/companies/merge handles merge operations with transaction safety

### Portfolio Company Extraction from VC News
- **Reverse Investor Extraction**: When fetching news for VCs/Angels, system now extracts mentioned portfolio companies
- **Auto-create Portfolio Relationships**: Automatically links VCs to their portfolio companies when mentioned in news
- **Startup Auto-creation**: Creates new startup entities if portfolio company doesn't exist in database
- **Example**: Point72 Ventures news articles mention Sprout Solutions → automatic relationship creation
- **Change Logging**: Tracks portfolio companies extracted from news with full audit trail
- **Deduplication**: Prevents duplicate relationships using ON CONFLICT DO NOTHING

### Wikipedia & Web Search Enhancement
- **Wikipedia Prioritization**: Web search now prioritizes Wikipedia results for structured company information
- **Partial Location Data**: System now saves partial location data (country, state, or city) even without full address
- **Partial Contact Info**: Contact fields (email, Facebook, LinkedIn) saved individually when available
- **Co-founders from Wikipedia**: AI extracts founder names from Wikipedia infoboxes and company profiles
- **Enhanced AI Prompts**: Better instructions for parsing Wikipedia content and structured data
- **Comprehensive Web Search**: Searches up to 8 results, prioritizing Wikipedia sources with proper citations
- **Edit Modal Web Search**: Added Search Web button to Edit page for enriching newly created companies
- **Multi-investor Fix**: Fixed Kickstart Ventures portfolio to include all companies (Edamama, Pickup Coffee)

### Investor Extraction & Co-founder Editing
- **Investor Extraction from News**: AI automatically identifies VC and Angel investors mentioned in news articles
- **Auto-create Investor Entities**: Creates new VC/Angel company records when investors are mentioned in news
- **Automatic Relationship Linking**: Links extracted investors to startups via vc_portfolio junction table
- **Co-founder Edit Functionality**: Full editing capability for co-founder information with validation
- **Co-founder Change Logs**: Dedicated `co_founder_change_logs` table tracks all co-founder edits
- **API Endpoints**: PUT /api/co-founders/<id> for editing with automatic change tracking
- **Frontend Edit Modal**: User-friendly edit buttons and form for each co-founder
- **Database Updates**: Added `updated_at` column to co_founders table for timestamp tracking
- **Transaction Safety**: Proper error handling prevents transaction aborts during enrichment
- **Investor Deduplication**: Smart matching prevents duplicate investor entities using name comparison

### Funding & Valuation Extraction from News
- **AI-Powered Financial Data Extraction**: Automatically extracts valuation and funding information from news articles
- **Valuation Tracking**: AI identifies company valuations mentioned in news and updates `companies.projected_valuation`
- **Funding Rounds**: Automatically creates funding round records with round name, amount, currency, date, and investors
- **Smart Deduplication**: Prevents duplicate funding rounds using round name and amount matching
- **Integrated with News Extraction**: When extracting news, system now also pulls financial data automatically
- **Change Logging**: All valuation and funding updates tracked with detailed audit trail
- **Database Usage**: Leverages existing `funding_rounds` table and `projected_valuation` column
- **Use Replit AI Integrations**: Uses gpt-4o-mini via AI_INTEGRATIONS_OPENAI_API_KEY for reliable extraction

### Enhanced Extraction with Contact Info & Targeted Scraping
- **Contact Information Extraction**: Added email, Facebook URL, and LinkedIn URL extraction from company websites
- **Co-founders from News**: AI automatically extracts founder names mentioned in news articles when news is fetched
- **Database fields**: Added `email`, `facebook_url`, `linkedin_url` columns to companies table
- **Targeted scraping**: Description extraction now prioritizes "About Us" sections for better accuracy
- **Contact section priority**: Address and contact extraction now targets "Contact Us" sections specifically
- **Regex-based extraction**: Smart pattern matching for emails, Facebook pages, and LinkedIn profiles
- **News article analysis**: AI analyzes news article titles and summaries to identify co-founder mentions
- **Frontend display**: New Contact Information section in company details with extract button; news articles now clickable
- **Change tracking**: All contact info and news-based founder extractions logged with full audit trail
- **Legal compliance**: URL extraction from company websites (no direct FB/LinkedIn scraping per ToS)

### Description Re-Extraction & Append Mode
- **Always-visible Extract button**: Description extraction button now shows even when description exists
- **Replace or Append mode**: User chooses whether to replace existing description or append with "From website:" attribution
- **Confirmation dialog**: Prevents accidental overwrites by asking user intent before extraction
- **Enhanced change tracking**: Logs clearly indicate whether description was replaced or appended
- **Full audit trail**: All extraction modes tracked in change_logs with before/after values

### Company Enrichment & Auto-Extraction Features
- **Smart extraction from website URLs**: "Extract from URL" button in Add Company form auto-fills description using AI
- **Company detail enrichment**: Extract address, co-founders, and news articles from company websites
- **Database enhancements**: Added `address` field to companies table; created `news_articles` table
- **Security**: SSRF protection with URL validation (blocks private IPs, localhost, metadata endpoints)
- **Error handling**: Proper validation and user feedback for failed extractions
- **API endpoints**: `/api/companies/<id>/enrich` and `/api/companies/extract-from-url`
- **Note**: News extraction requires Brave Search API key (optional feature, shows helpful error if not configured)

### Multi-VC Support & Missing Startups Added
- Fixed multi-VC display: Startups now correctly show all their investors (PayMongo, Advance, EDGE Tutor, Etaily, Locad)
- Added 3 major missing Philippine startups: Kumu (5 VCs), Sprout Solutions (3 VCs), Packworks
- Current database: 62 Startups, 7 VCs, 1 Angel across 16 sectors

### AI-Powered Description Extraction
- Added Gobi-Core, WaveMaker Partners, and Endeavor Catalyst to VC database (now 7 VCs total)
- Built VC/Angel submission form for easy addition of new investors to crawl
- Implemented AI description extraction using Replit's OpenAI integration (gpt-4o-mini)
- Web scraping pipeline extracts text from company websites using BeautifulSoup
- LLM generates concise professional descriptions (1-2 sentences, <200 chars)
- Batch auto-extraction processes all companies missing descriptions
- All AI extractions logged in change_logs with "AI Auto-Extract" attribution
- Admin Tools UI section with purple gradient design for VC submission and description extraction

### Edit Functionality with Change Tracking
- Implemented full edit modal with investor management
- Added automatic change logs tracking all field changes with before/after values
- Investor relationships fully editable through UI with multi-select
- Change logs auto-generate descriptions for all field changes including VC associations
- PUT /api/companies/<id> now handles investor_ids array for add/remove operations

### Entity Type Classification System
- Added `entity_type` column to companies table (values: 'Startup', 'VC', 'Angel')
- Created unified table structure for Startups, VCs, and Angels
- Updated API with comma-separated entity_type filtering (e.g., ?entity_type=VC,Angel)
- Enhanced frontend with entity type filter dropdown and badges
- Stats dashboard now shows separate counts for Startups, VCs, and Angels

### Philippine Startup Data Collection
- Built VC portfolio scraper targeting major Philippine VCs and Angels
- Successfully scraped 50 Philippine startups from VC portfolios with website URLs
- Added 5 major Philippine VCs/Angels as separate entities:
  - Foxmont Capital Partners (VC)
  - Kickstart Ventures (VC)
  - Manila Angel Investors Network (Angel)
  - ICCP SBI Venture Partners (VC)
  - Kaya Founders (VC)
- Current database: 59 Startups, 4 VCs, 1 Angel across 14 sectors

### Initial Setup
- Created PostgreSQL database with schema for companies, co-founders, and funding rounds
- Built Flask backend API with filtering and search capabilities
- Implemented TechCrunch RSS feed scraper
- Created responsive frontend with search/filter functionality
- Added manual data entry interface for admin use
- Added location tracking (country, city, region) with automatic extraction

## Project Architecture

### Backend (Flask)
- `app.py`: Main Flask application with REST API endpoints
  - `/api/companies`: GET (with filters: sector, funding_stage, entity_type), POST (add new)
  - `/api/companies/<id>`: GET company details
  - `/api/stats`: Dashboard statistics (startups, VCs, angels, sectors)
- `scraper.py`: TechCrunch RSS feed scraper
- `vc_portfolio_scraper.py`: Philippine VC portfolio scraper

### Frontend
- `templates/index.html`: Main application interface
- `static/css/style.css`: Responsive styling with entity type badges
- `static/js/app.js`: Client-side logic for filtering and display

### Database Schema
- **companies**: Unified table for Startups, VCs, and Angels
  - entity_type field distinguishes between Startup/VC/Angel
  - Includes website_url, sector, location, source attribution
- **co_founders**: Founder information
- **company_founders**: Junction table linking companies and founders
- **funding_rounds**: Funding history for each company

## Data Sources
- **Philippine VC Portfolios**: Foxmont, Kickstart, MAIN, ICCP SBI, Kaya Founders
- **TechCrunch RSS feeds**: Legal, with attribution
- **Manual entry**: For data from other sources

## Philippine Startup Ecosystem Focus
The application now focuses on the Philippine startup ecosystem by:
1. Identifying VCs and Angels active in the Philippines
2. Extracting their portfolio companies with website URLs
3. Tracking investor relationships through source attribution
4. Providing entity type classification to distinguish investors from startups

## Key Features
- Entity type filtering (Startups, VCs, Angels)
- Sector and funding stage filtering
- Website URL tracking for all entities
- Source attribution for data compliance
- Location tracking (country, city, region)
- Interactive dashboard with stats breakdown

## User Preferences
None specified yet.
