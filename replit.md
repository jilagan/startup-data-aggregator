# Startup Data Aggregator

## Overview
This project is a web application designed to aggregate and manage data for startups, VCs, Angel investors, Government funding agencies, Ecosystem Builders, Incubators, Accelerators, Venture Builders, and Universities. Its primary purpose is to track companies, investors, co-founders, and funding history, providing a searchable interface with entity type classification. The system aims to be a comprehensive, global resource for understanding the startup ecosystem, offering insights into funding rounds, investor portfolios, and key individuals within these entities.

## User Preferences
None specified yet.

## System Architecture

### UI/UX Decisions
- Responsive design with entity type badges for clear classification.
- Consistent terminology (VC, Angel) across UI components.
- Dedicated Admin Tools section with a distinct purple gradient design.
- User-friendly edit modals and confirmation dialogs.
- Context-aware UI for displaying "Partners" for VCs/Angels and "Key People" for Startups.
- **Clickable Entity Navigation**: Investor and portfolio company names are clickable in detail pages, enabling seamless navigation between entities.
- **Dynamic Sector Dropdowns**: All sector dropdowns (filter and edit modal) are populated dynamically from database, auto-updating as new sectors are added.

### Technical Implementations
- **Backend**: Flask application serving a REST API. Utilizes OpenAI API (GPT-4o) for AI-powered extraction and implements SSRF protection.
- **Frontend**: HTML templates, CSS, and client-side JavaScript.
- **Database**: PostgreSQL with a unified `companies` table supporting multiple `entity_type` (text array) and `aliases` (text array). Includes tables for `co_founders`, `funding_rounds`, `change_logs`, and `news_articles`.
- **Key Features**:
  - **AI-Powered Data Extraction**: Extracts descriptions, founders, investors, funding, valuations, contact information, and sectors from articles, websites, and Wikipedia with multi-source fallbacks (Website → Web Search → News). Includes automatic founding year extraction from news. Web searches include website domain to disambiguate generic company names (prevents confusion for names like "Honest", "Simple", etc.). Uses smart search system with Perplexity API as primary (AI-powered, citation-backed) and Brave Search as fallback for reliability.
  - **Multi-Entity-Type System**: Companies can have multiple entity types (e.g., {Startup, VC}), with UI displaying "Startup + VC" badges. Supported entity types: Startup, VC, Angel, Ecosystem Builder, Incubator, Accelerator, Venture Builder, University, Government.
  - **Alias Tracking**: Prevents re-extraction of merged/deleted companies by checking `name` and `aliases`.
  - **Comprehensive Search & Filtering**: Filters by entity type, sector, funding stage, and full-text search.
  - **Change Tracking**: Extensive logging of all data modifications and extractions (including people and their roles).
  - **Entity Merge Tool**: UI-driven tool for combining duplicate companies and people. Merge function supports transferring all relationships, merging roles when the same person is linked to the same company, and full change logging.
  - **Automated Relationship Creation**: Links VCs to portfolio companies and startups to investors.
  - **Screenshot OCR Fallback**: Uses Playwright + OpenAI Vision API to extract data from blocked pages via screenshots.
  - **Contact Info Extraction**: Multi-source extraction (Website → Web Search → News Articles → Social Media).
  - **Multi-Role Extraction**: Captures multiple roles per person (e.g., "Co-Founder, CEO") displayed as badges.
  - **Crunchbase-Style Funding Rounds**: Professional table layout with summary stats, tabbed interface, and mixed currency handling.
  - **PDF Export**: Generates comprehensive company profiles, displaying arrays as tags and context-aware labels.
  - **Smart News Search**: Enhanced news extraction with 5-year coverage, intelligent context for company names, and sorting by date. Advanced search query includes announcement, event, launch, partnership, and funding keywords for comprehensive coverage.
  - **News Categorization**: AI-powered article classification into types (funding, announcement, event, general) stored in database for filtering and analysis.
  - **Comprehensive People Extraction**: Extracts ALL key people at all levels (executives, VPs, directors, managers, heads, leads, associates, analysts) from news and websites, not just C-level/founders.
  - **LinkedIn Profile Discovery**: Automatically finds and saves LinkedIn profiles for people using web search with company context. Displayed in person detail pages with one-click extraction. Includes "Clear" button to remove incorrect LinkedIn URLs with full change logging.
  - **Source Statistics Dashboard**: Comprehensive analytics tracking article sources and domains. Shows companies extracted per source, news articles by source, article categorization, and total extraction metrics for data quality analysis.
  - **Relationship Detection (Investment, Acquisition, Partnership)**: AI automatically detects three types of relationships from news articles:
    - **Investment**: VC/Angel invested in startup → creates vc_portfolio relationship
    - **Acquisition**: Company A acquired Company B → creates vc_portfolio relationship
    - **Partnership**: Company A partnered/collaborated with Company B → logs partnership in change_logs, extracts partner companies as separate entities, but does NOT create vc_portfolio relationship
    - All partner companies mentioned are extracted as database entities for comprehensive ecosystem mapping
  - **Geolocation & Mapping**: Companies can have precise map coordinates (longitude, latitude) stored with automatic OpenStreetMap link generation. Address & Location modal includes integrated Leaflet.js map for setting location by clicking, plus Nominatim geocoding for searching locations by address or point of interest (auto-populated with company name). Global companies map view displays all located companies with search by name/alias.
  - **Country Filtering**: Dynamic country dropdown filter populated from database, enabling location-based company filtering alongside entity type and sector filters.
  - **Text Extraction Mode**: Article extraction modal features dual-mode operation - URL extraction (default) and text extraction for when websites block automated scraping. Users can paste article text directly, triggering same AI-powered company/people/relationship extraction as URL mode. Useful for anti-bot sites, paywalls, and blocked pages.
  - **Screenshot Extraction Mode**: Article extraction modal includes screenshot mode for OCR-based extraction. Users can paste images from clipboard (Ctrl+V/Cmd+V) or upload screenshot files. Uses OpenAI Vision API (GPT-4o) to extract text, then AI extracts companies, people, and relationships. Perfect for blocked websites, PDFs rendered as images, or any visual content. Full screenshots are stored in change_logs as base64 PNG for complete audit trail.
  - **PDF Extraction Mode**: Article extraction modal supports PDF upload with comprehensive business intelligence extraction. Uses PyPDF2 to extract text from text-based PDFs, then AI extracts all business intelligence including VC statistics. Supports drag-and-drop file upload. Extracts mission, vision, financial highlights, board members, top customers, strategic partnerships, target market, VC stats (AUM, fund size, check size, stages, etc.), plus standard company/people/relationship data. Full PDFs stored as base64 in change_logs for audit trail.
  - **Comprehensive Business Intelligence Extraction**: ALL extraction methods (URL, text, screenshot, PDF) now extract complete business intelligence data: mission statement, vision statement, financial highlights (revenue, funding, valuation, growth metrics), board of directors, top customers/clients, strategic partnerships, and target market. Data displayed in color-coded sections in company detail pages with dedicated icons and styling.
  - **VC-Specific Statistics**: Comprehensive extraction and display of VC/Angel investor statistics across all extraction methods. Captures: Assets Under Management (AUM), fund size, typical check size, investment stages (Seed, Series A, etc.), geographic focus regions, investments per year, total exit count, and notable exits. Data extracted from websites, articles, PDFs, and screenshots. Professional purple-themed UI section displays all metrics with grid layout for numerical stats, tag-based display for stages/regions, and detailed list for notable exits. Only visible for VCs/Angels with actual statistics data.
  - **Extraction Source Tracking with Titles**: All extraction methods (URL, text, screenshot, PDF) now capture actual article/document titles instead of generic text. URL extraction uses webpage `<title>` tags, text/screenshot/PDF extractions use AI to infer titles from content. Titles are stored in `extraction_sources` table for better audit trail visibility and citation tracking.

### System Design Choices
- Unified `companies` table for all entity types.
- Emphasis on audit trails and `change_logs` for data integrity.
- Prioritization of structured data sources in web searches.
- Robust error handling, validation, and SSRF protection.
- **AI Format Resilience**: All extraction code handles both singular (`"role"`) and plural (`"roles"`) formats from AI, plus both string and object formats, ensuring consistent operation despite AI output variability.

## External Dependencies
- **PostgreSQL**: Primary database.
- **OpenAI API**: For AI-powered extraction and Vision API for screenshot OCR.
- **BeautifulSoup**: For web scraping.
- **Playwright + Chromium**: For screenshot capture and headless browser automation.
- **Perplexity Search API**: Primary AI-powered search engine for web and news searches with citation tracking (falls back to Brave Search if unavailable).
- **Brave Search API**: Fallback search engine for web searches and news extraction.
- **TechCrunch RSS feeds**: For news scraping.
- **Philippine VC Portfolios**: Specific websites for portfolio scraping.