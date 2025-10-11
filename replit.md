# Startup Data Aggregator

## Overview
This project is a web application designed to aggregate and manage data for startups, VCs, and Angel investors, with a primary focus on the Philippine startup ecosystem. Its core purpose is to track companies, investors, co-founders, and funding history, providing a searchable interface with entity type classification. The system aims to be a comprehensive resource for understanding the landscape of Philippine startups, offering insights into funding rounds, investor portfolios, and key individuals within these entities.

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
- **Backend**: Flask application serving a REST API. Utilizes Replit's OpenAI integration (gpt-4o-mini) for AI-powered data extraction. Implements SSRF protection for URL validation.
- **Frontend**: HTML templates, CSS styling, and client-side JavaScript for interactivity.
- **Database**: PostgreSQL with a unified `companies` table for Startups, VCs, and Angels (`entity_type` differentiation). Includes tables for `co_founders`, `company_founders` (junction), `funding_rounds`, `change_logs`, `co_founder_change_logs`, and `news_articles`.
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
- **Replit AI Integrations (OpenAI)**: `gpt-4o-mini` for AI-powered extraction.
- **BeautifulSoup**: For web scraping.
- **Brave Search API**: For comprehensive web searches and news extraction.
- **TechCrunch RSS feeds**: For news scraping.
- **Philippine VC Portfolios**: Specific websites for portfolio scraping (e.g., Foxmont Capital Partners, Kickstart Ventures).