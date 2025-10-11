# Startup Data Aggregator

## Overview
This project is a web application designed to aggregate and manage data for startups, VCs, Angel investors, and Government funding agencies, with a primary focus on the Philippine startup ecosystem. Its core purpose is to track companies, investors, co-founders, and funding history, providing a searchable interface with entity type classification (Startup, VC, Angel, Government). The system aims to be a comprehensive resource for understanding the landscape of Philippine startups, offering insights into funding rounds, investor portfolios, and key individuals within these entities.

## Recent Changes (October 11, 2025)
### Social Media Extraction Fallback (Latest)
- **New Feature**: Extract address and contact info from LinkedIn, Facebook, or Instagram when website is missing
- **AI-Powered Scraping**: Uses GPT-4o to extract data directly from social media pages
- **Fallback Chain**: LinkedIn → Facebook → Instagram (tries each platform until data is found)
- **What's Extracted**: Address, city, country, email, phone number
- **Source Tracking**: Citations show "LinkedIn Profile", "Facebook Profile", or "Instagram Profile"
- **Auto-Activation**: Automatically triggered when company has no website URL
- **Tested**: Successfully extracted Prosperna's address from LinkedIn ("Civic Prime Building, Civic Drive, Alabang Unit 603, Muntinlupa, Philippines")

### LinkedIn & Facebook URL Extraction from Web Search
- **Bug Fix**: Web search now extracts full LinkedIn and Facebook URLs from search results
- **Before**: Only stored "linkedin.com" or "facebook.com" (incomplete URLs)
- **After**: Properly extracts full URLs like "https://www.linkedin.com/company/prosperna"
- **Source Tracking**: URLs tracked with "Web Search" source for provenance
- **Implementation**: Regex extraction from Brave Search API results
- **Tested**: Successfully extracts LinkedIn and Facebook URLs for companies like Prosperna

### Multi-Page Crawling for Address & Contact Extraction
- **Intelligent Web Crawling**: System now crawls multiple pages (About Us, Contact, Locations) to find information
- **Smart Link Discovery**: Automatically finds and follows relevant links on company websites
- **Security**: SSRF-safe validation - only follows same-domain links
- **Crawl Limit**: Checks top 5 most relevant pages to avoid excessive requests
- **Comprehensive Extraction**: Searches for address, email, phone, Facebook, LinkedIn across multiple pages
- **Source Citation**: Tracks extraction as "Company Website (Multi-page Crawl)" for transparency
- **Fallback Strategy**: Multi-page crawl → Single-page extraction → Web search (three-layer approach)
- **Functions Added**: `extract_address_from_website()` and `extract_contact_from_website()`

### Article Extraction Feature
- **New Feature**: Extract companies (VCs, Angels, Startups, Government) from news article URLs
- **AI-Powered**: GPT-4o automatically identifies company entity types and roles
- **UI Integration**: "📰 Extract Companies from Article" button in Admin Tools section
- **Entity Classification**: Accurately distinguishes between VC, Angel, Startup, and Government entities
- **Role Detection**: Identifies role in article (investor, portfolio_company, mentioned, partnership)
- **Duplicate Protection**: Automatically skips companies that already exist in database
- **Citation Tracking**: Full provenance tracking - logs article URL, role, and source in change_logs
- **Batch Creation**: Can create multiple companies from a single article (tested: 13 companies from one TechCrunch article)
- **API Endpoint**: POST `/api/extract-from-article` with optional `auto_create` flag

### Removed Philippine Bias from Web Search & News Extraction
- **Critical Fix**: Removed hardcoded "Philippines" from all web search queries
- **Context-Aware Searches**: Web search now uses company's actual country, entity_type, and sector for context
- **No Default Location**: System no longer assumes Philippine companies unless explicitly stated
- **Entity-Type Specific Queries**: VC searches use "venture capital", Angels use "angel investor", Government uses "government agency"
- **News Search Fix**: News extraction now builds context from company attributes instead of defaulting to "Philippines startup"
- **Data Quality**: Prevents US/global companies from being polluted with Philippine data
- **Functions Updated**: `search_web_for_company()` and `extract_company_news()` now accept country and entity_type parameters

### Global Location Support & Enhanced Search Limits
- **Fixed Philippine Bias**: Removed hardcoded Philippine-only location extraction
- **Address Regex Expansion**: Now matches addresses from 15+ countries (USA, UK, Singapore, India, Indonesia, Vietnam, Thailand, Malaysia, Australia, Canada, Germany, France, Japan, China, Korea, Philippines)
- **Country Inference Enhancement**: Automatically infers country from investor names/locations for all countries, not just Philippines
- **Pattern Matching**: Detects city/country mentions in investor names and funding text (e.g., "Singapore", "Silicon Valley", "Tokyo")
- **Investor-Based Inference**: Uses investor's country data and names to determine startup location
- **Global Ready**: System now works equally well for companies worldwide, not just Philippine startups
- **Increased Search Limits**: Brave Search API limits increased - company search: 8→20 results, news extraction: 20 articles (API max), combined results: 5→10 items
- **Updated API Key**: Refreshed Brave Search API key for continued service

### GPT-4o Integration & Enhanced CEO Detection
- **Upgraded AI Model**: Switched from Replit's OpenAI integration to user's custom API key with GPT-4o (more powerful model)
- **Regex Fallback for CEO Detection**: Added intelligent regex-based fallback that extracts CEO names when AI fails
- **Pattern Matching**: Detects patterns like "Prosperna CEO Dennis Velasco" and "CEO Dennis Velasco" in news articles
- **HTML Tag Handling**: Automatically strips HTML tags from news summaries before pattern matching
- **Complete Article Search**: Searches ALL news articles (not just first 10) to find CEO mentions anywhere in the dataset
- **Case-Sensitive Matching**: Ensures accurate name extraction by stopping at lowercase words
- **Real Results**: Successfully extracted "Dennis Velasco" from Prosperna news articles where GPT-4o failed

### Source Priority System for Description Protection
- **Data Quality Protection**: Implemented source priority hierarchy to prevent low-quality data from overwriting high-quality descriptions
- **Priority Hierarchy**: Manual (5) > Company Website/Schema.org (4) > Wikipedia (3) > Web Search (2) > News (1)
- **Automatic Blocking**: System automatically blocks description updates from lower-priority sources
- **Source Tracking**: Added `description_source` column to track data provenance for all descriptions
- **Complete Coverage**: All description update paths now respect source priority:
  - Manual edits (PUT/POST) set source to 'Manual' (highest priority)
  - Website extraction sets source to 'Company Website'
  - Web search sets source to 'Web Search' or 'Wikipedia'
  - Portfolio extraction sets source to 'Company Website'
- **User-Friendly**: Skipped updates return informative messages (e.g., "Skipped: Current description from 'Company Website' has higher priority than 'News'")
- **Change Logging**: All attempts logged in change_logs for full audit trail

### Added Government Entity Type
- **New Entity Type**: Added "Government" as a fourth entity type alongside Startup, VC, and Angel
- **Entity Classification**: Government entities (like DOST) are now properly classified separately from VCs
- **UI Filter**: Added "Government" option to entity type filter dropdown
- **Updated DOST**: Changed Department of Science and Technology (DOST) from VC to Government entity type
- **User Impact**: Better categorization of funding sources - government agencies no longer mixed with VCs

### Delete All Co-Founders/Partners Button
- **New Button**: Added "🗑️ Delete All" button next to the Extract button in the co-founders/partners section
- **Entity-Type Aware**: Shows "Delete All Partners" for VCs/Angels, "Delete All Co-Founders" for Startups
- **Bulk Deletion**: Removes all co-founders/partners from a company with one click
- **Confirmation Dialog**: Asks for confirmation before deleting with entity-type aware messaging
- **Smart Cleanup**: Only fully deletes co-founders with no other company links; otherwise just removes the link
- **Detailed Feedback**: Shows count and status (e.g., "5 fully deleted, 2 removed but still linked to other companies")
- **Change Tracking**: All deletions logged in co_founder_change_logs with "bulk delete" notation
- **API Endpoint**: DELETE `/api/companies/{id}/co-founders` for bulk deletion

### Manual Edit Buttons for Address and Contact Info
- **New Edit Buttons**: Added "✏️ Edit" buttons to Address & Location and Contact Information sections
- **Edit Modals**: Created user-friendly modal forms for editing address (street, city, country) and contact info (email, phone, Facebook, LinkedIn)
- **Direct Updates**: Users can now manually edit location and contact details without re-extraction
- **Change Tracking**: All manual edits are logged in change_logs with "User" attribution

### Entity-Type Aware Labels: Partners vs Co-Founders
- **Context-Aware UI**: Display "Partners" for VCs/Angels and "Co-Founders" for Startups
- **Dynamic Titles**: Section headers and buttons automatically adjust based on entity type
- **Edit Modal Update**: Edit founder modal title changes to "Edit Partner" for VCs/Angels
- **AI Extraction Update**: News extraction now uses "partners" terminology for VCs/Angels instead of "founders"

### AI-Powered Sector Extraction from News
- **Smart Extraction**: AI extracts sector tags from news articles (e.g., "HR Tech", "AI/ML")
- **Non-Destructive**: Only updates sectors when company.sector is null/empty, prevents overwrites
- **API Endpoint**: POST `/api/companies/{id}/extract-sector` for targeted sector extraction

### Phone Contact Bug Fix
- **Database Schema**: Added missing `phone` and `phone_source` columns to companies table
- **Contact Enrichment**: Fixed SQL syntax errors during phone number extraction from websites
- **Complete Contact Info**: Phone numbers now properly stored and displayed alongside email and social media

## User Preferences
None specified yet.

## System Architecture

### UI/UX Decisions
- Responsive design with entity type badges for clear classification.
- Consistent use of "VC" and "Angel" terminology across dropdowns.
- Admin Tools UI section with a distinct purple gradient design.
- User-friendly edit modals and confirmation dialogs for data integrity.
- Context-aware UI for displaying "Partners" for VCs/Angels and "Co-Founders" for Startups.

### Technical Implementations
- **Backend**: Flask application serving a REST API. Utilizes user's OpenAI API key with GPT-4o model for AI-powered data extraction. Implements SSRF protection for URL validation.
- **Frontend**: HTML templates, CSS styling, and client-side JavaScript for interactivity.
- **Database**: PostgreSQL with a unified `companies` table for Startups, VCs, Angels, and Government entities (`entity_type` differentiation). Includes tables for `co_founders`, `company_founders` (junction), `funding_rounds`, `change_logs`, `co_founder_change_logs`, and `news_articles`.
- **Key Features**:
  - **AI-Powered Data Extraction**: Utilizes AI for extracting descriptions, founders, investors, funding, valuations, contact information, and sectors from news articles, websites, and Wikipedia.
  - **Multi-Sector Support**: Companies can have multiple sectors (PostgreSQL text array).
  - **Context-Aware Extraction**: AI distinguishes between VC and startup founders and infers location.
  - **Entity Merge Tool**: UI-driven tool to combine duplicate entities while preserving relationships and logging changes.
  - **Automated Relationship Creation**: Automatically links VCs to portfolio companies and startups to investors.
  - **Comprehensive Search & Filtering**: Filters by entity type, sector, funding stage, and full-text search.
  - **Change Tracking**: Extensive logging of all data modifications.
  - **Enrichment Features**: "Extract from URL" functionality and web search fallback for data extraction.
  - **Manual Edit Capabilities**: Allows manual editing of address and contact information with change logging.
  - **Bulk Deletion**: Functionality to delete all co-founders/partners with entity-type awareness and detailed feedback.
  - **PDF Export**: Generates comprehensive company profiles as PDF documents.
  - **Blocked Domain Filtering**: Skips sites like Crunchbase and Tracxn during web scraping.

### System Design Choices
- Unified `companies` table for all entity types.
- Emphasis on audit trails and `change_logs` for data integrity and traceability.
- Prioritization of structured data sources (e.g., Wikipedia, Schema.org) in web searches.
- Robust error handling, validation, and SSRF protection.
- Scalable design for new data sources and extraction capabilities.

## External Dependencies
- **PostgreSQL**: Primary database.
- **OpenAI API**: User's custom API key with GPT-4o model for AI-powered extraction.
- **BeautifulSoup**: For web scraping.
- **Brave Search API**: For comprehensive web searches and news extraction.
- **TechCrunch RSS feeds**: For news scraping.
- **Philippine VC Portfolios**: Specific websites for portfolio scraping (e.g., Foxmont Capital Partners, Kickstart Ventures).