# Startup Data Aggregator

## Overview
This project is a web application designed to aggregate and manage data for startups, VCs, and Angel investors, with a primary focus on the Philippine startup ecosystem. Its core purpose is to track companies, investors, co-founders, and funding history, providing a searchable interface with entity type classification. The system aims to be a comprehensive resource for understanding the landscape of Philippine startups, offering insights into funding rounds, investor portfolios, and key individuals within these entities.

## Recent Changes (October 11, 2025)
### Manual Edit Buttons for Address and Contact Info (Latest)
- **New Edit Buttons**: Added "✏️ Edit" buttons to Address & Location and Contact Information sections
- **Edit Modals**: Created user-friendly modal forms for editing address (street, city, country) and contact info (email, phone, Facebook, LinkedIn)
- **Direct Updates**: Users can now manually edit location and contact details without re-extraction
- **Change Tracking**: All manual edits are logged in change_logs with "User" attribution
- **User Impact**: Quick manual corrections without waiting for AI extraction

### Entity-Type Aware Labels: Partners vs Co-Founders
- **Context-Aware UI**: Display "Partners" for VCs/Angels and "Co-Founders" for Startups
- **Dynamic Titles**: Section headers and buttons automatically adjust based on entity type
- **Edit Modal Update**: Edit founder modal title changes to "Edit Partner" for VCs/Angels
- **AI Extraction Update**: News extraction now uses "partners" terminology for VCs/Angels instead of "founders"
- **Smart Prompts**: AI prompts differentiate between VC partners and startup founders to avoid confusion
- **User Impact**: VCs like IdeaSpace Foundation now show "👥 Partners" section and extract partners (e.g., "Manny V. Pangilinan") from news

### Sector Extraction from News Articles
- **New AI Extraction**: Added `extract_sector_from_news()` function to identify industry/sector tags from news articles
- **Automatic Tagging**: When news is extracted, AI now analyzes articles and extracts sector tags (e.g., "HR Tech", "Fintech", "AI/ML")
- **Smart Updates**: Only extracts sectors for companies that don't already have tags
- **Standard Terminology**: Uses industry-standard sector names for consistency
- **Maximum 3 Sectors**: Limits to 3 most relevant sectors per company
- **Change Tracking**: Sector extraction logged in change_logs with "AI-extracted from news" attribution
- **User Impact**: Companies like Betterteem automatically get "HR Tech, AI/ML" tags from news mentioning "HR tech startup"

### Enhanced Data Extraction with Multiple Sources & Citations
- **Wikipedia Integration**: Prioritizes Wikipedia results in web search, extracts structured infobox data (headquarters, founders, founded year)
- **Schema.org Extraction**: Automatically extracts JSON-LD structured data from websites for address, email, phone
- **Source Citations**: All extracted data now shows its source (Wikipedia Infobox, Schema.org JSON-LD, Web Search, etc.)
- **UI Display**: Address and contact information now display source citations inline (e.g., "email@company.com (Schema.org JSON-LD)")
- **Database Schema**: Added source tracking columns: `email_source`, `address_source`, `facebook_source`, `linkedin_source`
- **Better Coverage**: Searches 10 results instead of 5, includes more Philippine cities (Quezon City, Cebu) in address patterns
- **Sources Used**: Company website → Wikipedia → Schema.org → Web search snippets (in priority order)

### Extract Buttons Now Work Without Website URL
- **UX Enhancement**: Extract buttons for Address, Contact, and Co-Founders now always visible
- **Web Search Fallback**: When no website URL exists, system automatically uses web search to find data
- **Consistent Behavior**: Matches News extraction which already worked without website URL
- **User Impact**: Companies like "Airship Logistics" or "Endeavour Catalyst Fund" without URLs can now extract data
- **Backend Logic**: Tries website first (if available), then falls back to Brave Search API

### Blocked Domain Filter
- **Enhancement**: Crunchbase and Tracxn URLs now automatically skipped during web scraping
- **Reason**: These sites block web scraping with 403 Forbidden errors, wasting API calls
- **Domains Blocked**: crunchbase.com, tracxn.com
- **User Impact**: Web searches no longer waste time trying to scrape blocked sites; silently filters them out
- **Best Practice**: For VCs/companies, add their official website URL to extract data directly from source

### PDF Export Feature
- **New Feature**: Added "📄 Export PDF" button for each company in the details view
- **Backend Endpoint**: GET `/api/companies/<id>/export-pdf` generates professional PDF reports
- **PDF Contents**: Includes all company data - description, founders (with sources), funding rounds, investors, portfolio companies, contact info, location
- **XML Escaping**: All dynamic content is properly escaped to handle special characters (&, <, >)
- **User Impact**: Can now download comprehensive company profiles as PDF documents for offline viewing or sharing

### Company-Specific Founder Deletion (Bug Fix)
- **Bug Fixed**: Deletion now only removes founders from the specific company, not globally from all companies
- **Implementation**: Backend DELETE endpoint now requires `company_id` and only deletes that specific link
- **Deletion Logs**: Updated to include company context in change logs
- **Extraction Logic**: Fixed to check company-specific deletion logs, preventing re-extraction of intentionally deleted founders
- **User Impact**: Can delete incorrect founders from one company without affecting other companies where the same person is a legitimate founder

### Co-Founder Delete Functionality
- **New Feature**: Added "🗑️ Delete" button for each co-founder with confirmation dialog
- **Backend Endpoint**: DELETE `/api/co-founders/<id>` removes founders and logs the deletion
- **Change Tracking**: Deletions are logged in `co_founder_change_logs` with complete founder data preserved
- **User Impact**: Can now remove incorrectly extracted founders (e.g., VC portfolio founders mistakenly tagged as VC partners)
- **Safe Implementation**: Deletes junction table relationships first, then main record; includes error handling and rollback

### Founder Source Tracking
- **New Feature**: Co-founders now show their extraction source (website, news articles, web search)
- **Database Update**: Added `source` column to `co_founders` table
- **UI Display**: Source displayed as "📍 Source: Extracted from [company] news articles" below each founder
- **User Impact**: Can now verify founder accuracy by seeing where the data came from
- **Important Note**: Existing founders extracted before this update have no source. Re-extract news to get source-tracked founders.

### Portfolio Refresh Button & News Extraction Improvement
- **New Feature**: Added "🔄 Refresh Portfolio" button for VCs/Angels
- **UI Enhancement**: Portfolio section now always visible for VCs/Angels (even when empty)
- **Backend Endpoint**: `/api/companies/<id>/extract_portfolio` extracts from BOTH website AND news
- **News Extraction Increase**: News extraction now fetches **20 articles instead of 5** (4x more data for AI extraction)
- **API Limitation**: Brave Search API maximum is 20 results per request, so this is the maximum supported
- **User Impact**: VCs can now manually refresh their portfolio companies. Much more comprehensive news data means better extraction of portfolio companies, investors, and funding information.
- **Important Limitation**: Many modern VC websites (like Kickstart) load portfolios dynamically with JavaScript - static scraping can't access this data. The system relies primarily on news articles for portfolio extraction, which is more reliable.

### Merge Duplicate Relationships Fix
- **Bug Fixed**: Merge failing with "duplicate key value violates unique constraint" error when merging companies
- **Root Cause**: When merging duplicates that share same investors/founders/portfolio companies, the system tried to create duplicate relationships
- **Solution**: Before transferring relationships, delete any from source that would duplicate target's existing relationships
- **Applies To**: VC portfolio relationships (both directions), co-founder links
- **User Impact**: Can now successfully merge companies like duplicate Kumu records that have overlapping investors

### Context-Aware Founder Extraction
- **AI Context Understanding**: Founder extraction now uses entity type context to distinguish between VC founders and startup founders
- **VC/Angel Fix**: VCs/Angels now extract only their own founding partners, not portfolio company founders
- **Important Note**: Founder extraction depends on news article content - if existing news doesn't mention founders, re-fetch news or use Web Search

### Multi-Sector Support & Data Validation
- **Multi-Sector Tags**: Companies can now have multiple sectors (e.g., "B2B SaaS, Fintech, Retail Tech")
- **Template Text Validation**: Fixed AI extraction bug that saved prompt template text as actual co-founder data
- **Frontend Multi-Select**: Both Add and Edit forms support multiple sector selection

### Network Error Fix
- **Bug Fixed**: "Network error: Unable to connect to server" when clicking extraction buttons
- **Solution**: Added response structure validation and null checks for different API response formats

## User Preferences
None specified yet.

## System Architecture

### UI/UX Decisions
- Responsive design with entity type badges for clear classification.
- Consistent use of "VC" and "Angel" terminology across dropdowns.
- Admin Tools UI section with a distinct purple gradient design.
- User-friendly edit modals and confirmation dialogs for data integrity.

### Technical Implementations
- **Backend**: Flask application serving a REST API.
  - Endpoints for companies (GET with filters, POST, GET by ID), stats, co-founders, and merging.
  - Utilizes Replit's OpenAI integration (gpt-4o-mini) for AI-powered data extraction.
  - SSRF protection implemented for URL validation during enrichment.
- **Frontend**: HTML templates (`index.html`), CSS styling (`style.css`), and client-side JavaScript (`app.js`) for interactivity.
- **Database**: PostgreSQL database.
  - **Schema**:
    - `companies`: Unified table for Startups, VCs, and Angels, including `entity_type`, `website_url`, `sector` (text[] array), `address`, `email`, `facebook_url`, `linkedin_url`, `projected_valuation`, `location` (country, city, region), `updated_at`.
    - `co_founders`: Founder information with `updated_at`.
    - `company_founders`: Junction table.
    - `funding_rounds`: Funding history including round name, amount, currency, date, investors.
    - `change_logs`: Tracks all data modifications with audit trails.
    - `co_founder_change_logs`: Tracks co-founder specific edits.
    - `news_articles`: Stores extracted news articles.
- **Key Features**:
  - **AI-Powered Data Extraction**: Utilizes AI for extracting descriptions, founders, investors, funding, valuations, and contact information from news articles, websites, and Wikipedia.
  - **Multi-Sector Support**: Companies can have multiple sectors, stored as a PostgreSQL text array.
  - **Context-Aware Extraction**: AI distinguishes between VC and startup founders, and infers location based on funding and investor data.
  - **Entity Merge Tool**: UI-driven tool to combine duplicate entities while preserving all relationships and logging changes.
  - **Automated Relationship Creation**: Automatically links VCs to portfolio companies and startups to investors based on news mentions.
  - **Comprehensive Search & Filtering**: Filters by entity type, sector, funding stage, and provides full-text search.
  - **Change Tracking**: Extensive logging of all data modifications, including before/after values and attribution.
  - **Enrichment Features**: "Extract from URL" functionality for auto-filling company details, contact info, and news.
  - **Description Management**: Option to replace or append descriptions from website extractions.

### System Design Choices
- Unified `companies` table to manage Startups, VCs, and Angels, differentiated by `entity_type`.
- Emphasis on audit trails and `change_logs` for data integrity and traceability.
- Prioritization of structured data sources like Wikipedia in web searches.
- Robust error handling and validation, including SSRF protection and data integrity checks.
- Scalable design for adding new data sources and extraction capabilities.

## External Dependencies
- **PostgreSQL**: Primary database for data storage.
- **Replit AI Integrations (OpenAI)**: `gpt-4o-mini` via `AI_INTEGRATIONS_OPENAI_API_KEY` for AI-powered extraction.
- **BeautifulSoup**: Used for web scraping (text extraction from websites).
- **Brave Search API**: (Optional) For comprehensive web searches, especially for news extraction.
- **TechCrunch RSS feeds**: For news scraping.
- **Philippine VC Portfolios**: Specific websites like Foxmont Capital Partners, Kickstart Ventures, Manila Angel Investors Network, ICCP SBI Venture Partners, Kaya Founders for portfolio scraping.