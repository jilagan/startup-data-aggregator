# Startup Data Aggregator

## Overview
This project is a web application designed to aggregate and manage data for startups, VCs, Angel investors, and Government funding agencies, with a primary focus on the Philippine startup ecosystem. Its core purpose is to track companies, investors, co-founders, and funding history, providing a searchable interface with entity type classification (Startup, VC, Angel, Government). The system aims to be a comprehensive resource for understanding the landscape of startups, offering insights into funding rounds, investor portfolios, and key individuals within these entities. The ambition is to be a global resource, moving beyond a Philippine-centric bias.

## Recent Changes (October 12, 2025)
- **Full Article Content Storage & Complete Extraction**: Major fix - system now fetches and stores FULL article text (up to 20k chars) instead of brief snippets. Added `content` column to news_articles table. AI processes ALL articles (not just first 5) with complete context for extraction. Prioritizes actual news over blog/shop pages using smart ordering. Fixed SQL parameter escaping bug (%%blog%% instead of %blog%). Successfully extracts people (3 founders from Dr Clear Aligners), funding rounds ($8M Series A), and investors (Insignia Ventures Partners) across all companies.
- **News Extraction Complete Fix**: Fixed critical bug where key people extraction was failing due to empty news summaries being prioritized. Now filters out empty articles and prioritizes content-rich summaries (ORDER BY LENGTH(summary) DESC). Uses database news articles instead of fresh API results for better data quality. Fixed missing 'summary' field in Brave API results and SQL column errors.
- **News Article AI Validation**: Added intelligent validation to filter out irrelevant articles (e.g., "Sage Group" vs "Sagesoft Solutions"). System now accepts legal suffix variations (Inc., LLC, Ltd.) while strictly rejecting different companies. Validation covers news articles, funding rounds, and investors.
- **Contact Info from News**: Enhanced contact extraction with news article fallback. System now extracts email/phone from news when website doesn't have contact info. Multi-source extraction: Website → Web Search → News Articles → Social Media.
- **Key People Extraction Fixes**: Fixed multiple import errors for `extract_founders_from_news` function (3 locations total). Added 'summary' field to Brave News API results for consistency. People extraction from news now works correctly with proper database queries.
- **Multi-Entity-Type Support**: Migrated `entity_type` from single varchar to text[] array, enabling companies to have dual roles (e.g., SageSoft and Xurpas are now {Startup, VC}). Updated all SQL queries with array operators (`ANY`, `&&`) and fixed **13 bugs total** (6 frontend JavaScript, 7 backend Python) for proper array handling. Fixed bugs in: portfolio extraction (3), investment thesis extraction, investor creation, article extraction, and all UI components. UI displays "Startup + VC" badges, and VC/Angel features work for dual-entity companies. Stats correctly count entities in multiple categories.
- **Enhanced Screenshot OCR Fallback**: Extended OCR fallback coverage to both web search extraction AND direct enrichment endpoint. Fixes blocked websites (77soft.com, etc.) that previously failed with "Failed to extract text from website" error.
- **Smart News Search**: Enhanced news extraction with 5-year coverage and intelligent context. System adds domain/keywords only for single-word company names to prevent false positives (e.g., "Swarm" + "swarm.work" avoids drone news). News sorted by date (newest first) with no time restrictions, providing comprehensive historical coverage while surfacing recent developments first.
- **PDF Export Refresh**: Completely refreshed PDF export to properly display arrays as tags. Entity types show as "Startup + VC", aliases display properly, co-founders/key people include multi-role badges, and investor entity types display correctly. Context-aware labels (Partners for VCs/Angels, Key People for Startups).
- **Alias Tracking**: Added `aliases text[]` column to prevent re-extracting merged/deleted companies. Extraction checks both name and aliases before creating new entries. Merge function automatically saves deleted company names as aliases with proper deduplication using `ARRAY(SELECT DISTINCT ...)` pattern. UI displays "Also known as: alias1, alias2" for transparency.
- **Merge Bug Fixes**: Fixed news article unique constraint error by deleting duplicates before transfer. Fixed portfolio refresh function signature. All merge edge cases now handled properly.
- **Article Extraction with People & Role Logging**: Enhanced "Extract Companies from Article" feature to automatically extract and link key people with their specific roles (Founder, CEO, CTO, etc.) to companies. When extracting from articles, system now captures multiple roles per person (e.g., ["Co-Founder", "CEO"]) and properly logs all changes. Works for both new and existing companies with full change tracking showing what people and roles were added from which article.
- **Crunchbase-Style Funding Rounds**: Redesigned funding section with professional table layout including summary stats (Total Funding, Number of Rounds, Lead Investors), tabbed interface (Funding Rounds/Investors), and proper columns (Date, Transaction Name, # Investors, Money Raised, Lead Investors). Handles mixed currencies with clear indicators.
- **"Key People" Terminology**: Renamed section from "Co-Founders/Partners" to universal "Key People" label. Reflects that extraction captures all important people (founders, CEOs, CTOs, VPs, executives) - not just co-founders. More inclusive and accurate terminology throughout UI, modals, and messages.
- **Multi-Role Extraction**: Enhanced people extraction to capture multiple roles (CEO, CTO, CFO, Co-Founder, etc.) without creating duplicates. One person can now have multiple roles displayed as badges (e.g., "John Doe - Co-Founder, CEO"). Roles are stored in an array in the junction table and automatically merged during extraction.
- **Source Article Tracking**: Added `source_article_url` field to track the original article when companies are created through article extraction. Article link is displayed in company detail view as "📰 Source Article" for full transparency and citation tracking.
- **Database Column Size Fix**: Increased `description_source` column from varchar(100) to varchar(500) to accommodate longer extraction source metadata. Fixes "value too long" errors during extraction (e.g., MedHyve).
- **Web Search Options**: Completely redesigned web search UX - now shows 5-8 search result options (Wikipedia, official websites, etc.) with titles, domains, and descriptions. User selects which result to extract from instead of system auto-selecting the first result. Provides better accuracy and user control.
- **Address Extraction Enhancement**: Increased per-page text limit from 4000 → 6000 → 8000 characters and total AI input from 6000 → 12000 → 16000 characters. Fixes cases where addresses appear at the very bottom of pages in footers/contact sections (e.g., Hive Health, FlowerStore).
- **Screenshot OCR Fallback**: Integrated Playwright + OpenAI Vision API to extract data from blocked pages (LinkedIn, Facebook, Instagram). When content scraping is blocked, system captures screenshot and uses OCR to extract founder names, addresses, and contact info. Handles LinkedIn profile URLs in news articles.
- **Contact Sales Page Crawling**: Added "sales", "contact-sales", "contactsales", "contact_sales" to page keywords for multi-page crawling. Fixes address extraction for companies like Xamun Technologies Inc. that put contact info on "Contact Sales" pages.
- **Delete Company Feature**: Added comprehensive company deletion with cascade removal of all related data (co-founders, funding rounds, investors, news, change logs). Includes double confirmation (warning + type company name) for safety.
- **Alias/Brand Name Website Detection**: Enhanced website URL detection to check content in parentheses (e.g., "(AC Health)" from "Ayala Healthcare Holdings (AC Health)"). Fixes cases where company uses alias/brand name in domain (e.g., achealth.com.ph).
- **Address Extraction Fix**: Increased website text truncation from 4000 to 8000 characters to capture footer addresses that were previously cut off (fixed Kahero Apps extraction).
- **Enhanced Co-Founder Extraction from News Titles**: Added regex fallback patterns to extract founder names from article titles when content fetch fails (e.g., LinkedIn blocking). Patterns include support for formats like "Name - Co-Founder at Company" and "Name, Founder of Company".
- **News Article Fallback for Co-Founders**: When website extraction finds no founders, system now automatically checks existing news articles in database as fallback source.
- **Company Name Validation**: Added validation to prevent false positives in founder extraction - extracts core company name parts and verifies match before accepting. Correctly excludes similar company names (e.g., "Solik" vs "Soolok").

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
- **Database**: PostgreSQL with a unified `companies` table for Startups, VCs, Angels, and Government entities. Uses `entity_type text[]` array to support dual-entity companies (e.g., operating companies with investment arms). Includes `aliases text[]` for tracking merged/deleted company names. Tables: `co_founders`, `company_founders` (junction), `funding_rounds`, `change_logs`, `co_founder_change_logs`, and `news_articles`.
- **Key Features**:
  - **AI-Powered Data Extraction**: Utilizes AI for extracting descriptions, founders, investors, funding, valuations, contact information, and sectors from news articles, websites, and Wikipedia. Includes multi-source fallback (Website → Web Search → News) and multi-page crawling for comprehensive data gathering.
  - **Social Media Extraction**: Extracts address and contact info from LinkedIn, Facebook, or Instagram profiles when website is missing.
  - **Global Location Support**: Expanded address regex and country inference to support 15+ countries, removing Philippine-only bias in web searches and news extraction.
  - **Source Priority System**: Implements a hierarchy (Manual > Company Website > Wikipedia > Web Search > News) to prevent low-quality data from overwriting high-priority descriptions, with full change logging.
  - **Multi-Entity-Type System**: Companies can have multiple entity types (e.g., {Startup, VC}) to represent real-world dual roles. Backend uses array operators (`ANY`, `&&`), frontend properly handles array display ("Startup + VC" badges). Stats count dual entities in both categories.
  - **Alias Tracking**: Prevents re-extraction of merged companies by tracking aliases. Extraction checks both `name` and `aliases` before creating new entries. Merge automatically saves deleted names as aliases.
  - **Multi-Sector Support**: Companies can have multiple sectors.
  - **Context-Aware Extraction**: AI distinguishes between VC and startup founders and infers location.
  - **Entity Merge Tool**: UI-driven tool to combine duplicate entities.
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
- **OpenAI API**: User's custom API key with GPT-4o model for AI-powered extraction and Vision API for screenshot OCR.
- **BeautifulSoup**: For web scraping.
- **Playwright + Chromium**: For screenshot capture of blocked pages (LinkedIn, Facebook, Instagram) with headless browser automation.
- **Brave Search API**: For comprehensive web searches and news extraction.
- **TechCrunch RSS feeds**: For news scraping.
- **Philippine VC Portfolios**: Specific websites for portfolio scraping (e.g., Foxmont Capital Partners, Kickstart Ventures).