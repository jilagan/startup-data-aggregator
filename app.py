import os
from flask import Flask, jsonify, request, render_template, send_file
from flask_cors import CORS
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime
from decimal import Decimal
import logging
import requests
from description_extractor import get_description_from_url
from company_auto_extractor import extract_from_website, extract_company_news, extract_contact_info, extract_founders_from_news, extract_funding_from_news, extract_investors_from_news, extract_portfolio_companies_from_news, extract_portfolio_companies_from_website, extract_sector_from_news, extract_year_founded_from_news, extract_investment_thesis
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib import colors
from io import BytesIO
from xml.sax.saxutils import escape as xml_escape

app = Flask(__name__)
CORS(app)

def safe_xml_escape(value):
    """Safely escape XML characters, handling None values"""
    if value is None:
        return ""
    return xml_escape(str(value))

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Source priority hierarchy (higher = more reliable)
SOURCE_PRIORITY = {
    'News': 1,
    'Web Search': 2,
    'Wikipedia': 3,
    'Company Website': 4,
    'Schema.org': 4,
    'Manual': 5  # User-entered data has highest priority
}

def should_update_field(current_source, new_source):
    """Check if field should be updated based on source priority"""
    if not current_source:
        return True  # Always update if no current source
    
    current_priority = SOURCE_PRIORITY.get(current_source, 0)
    new_priority = SOURCE_PRIORITY.get(new_source, 0)
    
    # Only update if new source has equal or higher priority
    return new_priority >= current_priority

def serialize_for_json(value):
    """Convert values to JSON-serializable types"""
    if isinstance(value, Decimal):
        return float(value)
    elif isinstance(value, datetime):
        return value.isoformat()
    elif isinstance(value, list):
        return [serialize_for_json(v) for v in value]
    elif isinstance(value, dict):
        return {k: serialize_for_json(v) for k, v in value.items()}
    return value

def get_db_connection():
    try:
        conn = psycopg2.connect(os.environ['DATABASE_URL'])
        return conn
    except KeyError:
        logger.error("DATABASE_URL environment variable not set")
        raise
    except psycopg2.Error as e:
        logger.error(f"Database connection error: {e}")
        raise

def is_valid_founder_name(name):
    """Validate that founder name is not template text or placeholder"""
    if not name or not isinstance(name, str):
        return False
    
    name_lower = name.lower().strip()
    
    # Filter out template text and placeholders
    invalid_patterns = [
        'founder names if mentioned',
        'if mentioned',
        'founder name',
        'co-founder',
        'placeholder',
        'unknown',
        'n/a',
        'null',
        'none'
    ]
    
    # Check if name matches any invalid pattern
    for pattern in invalid_patterns:
        if pattern in name_lower:
            return False
    
    # Must have at least 2 characters and not be all special characters
    if len(name.strip()) < 2:
        return False
    
    return True

def save_extraction_source(cur, company_id, source_url, source_title, source_type, extracted_by):
    """Save extraction source to tracking table"""
    try:
        cur.execute("""
            INSERT INTO extraction_sources (company_id, source_url, source_title, source_type, extracted_by)
            VALUES (%s, %s, %s, %s, %s)
        """, (company_id, source_url, source_title, source_type, extracted_by))
    except Exception as e:
        logger.error(f"Error saving extraction source: {e}")

def convert_to_date(date_value):
    """Convert various date formats to PostgreSQL-compatible date string"""
    if date_value is None:
        return None
    
    # If it's a string, try to parse and validate it
    if isinstance(date_value, str):
        date_value = date_value.strip()
        
        # If it's just a year (YYYY), convert to January 1st
        if len(date_value) == 4 and date_value.isdigit():
            return f"{date_value}-01-01"
        
        # Try to parse as full date (YYYY-MM-DD)
        if len(date_value) == 10:
            try:
                # Validate the date by parsing it
                datetime.strptime(date_value, '%Y-%m-%d')
                return date_value  # Valid date, return as-is
            except ValueError:
                # Invalid date format or values (e.g., month 13, day 32)
                return None
    
    # If it's an integer year, convert to January 1st
    if isinstance(date_value, int):
        if 1900 <= date_value <= 2100:  # Sanity check for valid year range
            return f"{date_value}-01-01"
    
    # If we can't convert it, return None
    return None

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/companies', methods=['GET'])
def get_companies():
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        sector = request.args.get('sector')
        funding_stage = request.args.get('funding_stage')
        entity_type = request.args.get('entity_type')
        country = request.args.get('country')
        search = request.args.get('search')
        
        query = """
            SELECT c.*, 
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', cf.id, 'name', cf.name, 'title', cf.title, 'source', cf.source, 'roles', cfr.roles)) 
                       FILTER (WHERE cf.id IS NOT NULL), '[]'::json) as founders,
                   COALESCE(json_agg(DISTINCT jsonb_build_object('round_name', fr.round_name, 'amount', fr.amount, 
                       'currency', fr.currency, 'round_date', fr.round_date, 'investors', fr.investors)) 
                       FILTER (WHERE fr.id IS NOT NULL), '[]'::json) as funding_rounds,
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', vc.id, 'name', vc.name, 'entity_type', vc.entity_type)) 
                       FILTER (WHERE vc.id IS NOT NULL AND 'Startup' = ANY(c.entity_type)), '[]'::json) as vcs
            FROM companies c
            LEFT JOIN company_founders cfr ON c.id = cfr.company_id
            LEFT JOIN co_founders cf ON cfr.founder_id = cf.id
            LEFT JOIN funding_rounds fr ON c.id = fr.company_id
            LEFT JOIN vc_portfolio vp ON c.id = vp.startup_id
            LEFT JOIN companies vc ON vp.vc_id = vc.id
            WHERE 1=1
        """
        params = []
        
        if sector:
            query += " AND %s = ANY(c.sector)"
            params.append(sector)
        
        if funding_stage:
            query += " AND c.funding_stage ILIKE %s"
            params.append(f'%{funding_stage}%')
        
        if entity_type:
            entity_types = [et.strip() for et in entity_type.split(',')]
            # Use array overlap operator to check if any requested type matches any company type
            query += " AND c.entity_type && %s"
            params.append(entity_types)
        
        if country:
            query += " AND c.country ILIKE %s"
            params.append(f'%{country}%')
        
        if search:
            query += " AND (c.name ILIKE %s OR c.description ILIKE %s)"
            params.append(f'%{search}%')
            params.append(f'%{search}%')
        
        query += " GROUP BY c.id ORDER BY c.created_at DESC"
        
        cur.execute(query, params)
        companies = cur.fetchall()
        
        return jsonify(companies)
    except Exception as e:
        logger.error(f"Error fetching companies: {e}")
        return jsonify({'error': 'Failed to fetch companies'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>', methods=['GET'])
def get_company(company_id):
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company with related data (optimized - limit news/logs)
        cur.execute("""
            SELECT c.*, 
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', cf.id, 'name', cf.name, 'title', cf.title, 'bio', cf.bio, 'roles', cfr.roles, 'aliases', cf.aliases)) 
                       FILTER (WHERE cf.id IS NOT NULL), '[]'::json) as founders,
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', fr.id, 'round_name', fr.round_name, 'amount', fr.amount, 
                       'currency', fr.currency, 'round_date', fr.round_date, 'investors', fr.investors)) 
                       FILTER (WHERE fr.id IS NOT NULL), '[]'::json) as funding_rounds,
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', vc.id, 'name', vc.name, 'entity_type', vc.entity_type, 'website_url', vc.website_url)) 
                       FILTER (WHERE vc.id IS NOT NULL AND 'Startup' = ANY(c.entity_type)), '[]'::json) as vcs,
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', pc.id, 'name', pc.name, 'sector', pc.sector, 'website_url', pc.website_url, 'description', pc.description)) 
                       FILTER (WHERE pc.id IS NOT NULL AND c.entity_type && ARRAY['VC', 'Angel']), '[]'::json) as portfolio_companies
            FROM companies c
            LEFT JOIN company_founders cfr ON c.id = cfr.company_id
            LEFT JOIN co_founders cf ON cfr.founder_id = cf.id
            LEFT JOIN funding_rounds fr ON c.id = fr.company_id
            LEFT JOIN vc_portfolio vp ON c.id = vp.startup_id
            LEFT JOIN companies vc ON vp.vc_id = vc.id
            LEFT JOIN vc_portfolio vp2 ON c.id = vp2.vc_id
            LEFT JOIN companies pc ON vp2.startup_id = pc.id
            WHERE c.id = %s
            GROUP BY c.id
        """, (company_id,))
        
        company = cur.fetchone()
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # Fetch recent news articles separately (limit 15 most recent)
        cur.execute("""
            SELECT id, title, url, summary, source, category, created_at
            FROM news_articles
            WHERE company_id = %s
            ORDER BY created_at DESC
            LIMIT 15
        """, (company_id,))
        company['news_articles'] = cur.fetchall()
        
        # Fetch recent change logs separately (limit 30 most recent)
        cur.execute("""
            SELECT id, changed_by, change_description, changed_at, old_values, new_values
            FROM change_logs
            WHERE company_id = %s
            ORDER BY changed_at DESC
            LIMIT 30
        """, (company_id,))
        company['change_logs'] = cur.fetchall()
        
        # Fetch extraction sources
        cur.execute("""
            SELECT id, source_url, source_title, source_type, extracted_at, extracted_by
            FROM extraction_sources
            WHERE company_id = %s
            ORDER BY extracted_at DESC
        """, (company_id,))
        company['extraction_sources'] = cur.fetchall()
        
        return jsonify(company)
    except Exception as e:
        logger.error(f"Error fetching company {company_id}: {e}")
        return jsonify({'error': 'Failed to fetch company'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/export-pdf', methods=['GET'])
def export_company_pdf(company_id):
    """Export company details to PDF"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company data with all related information
        cur.execute("""
            SELECT c.*, 
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', cf.id, 'name', cf.name, 'title', cf.title, 'source', cf.source)) 
                       FILTER (WHERE cf.id IS NOT NULL), '[]'::json) as founders,
                   COALESCE(json_agg(DISTINCT jsonb_build_object('round_name', fr.round_name, 'amount', fr.amount, 
                       'currency', fr.currency, 'round_date', fr.round_date, 'investors', fr.investors)) 
                       FILTER (WHERE fr.id IS NOT NULL), '[]'::json) as funding_rounds,
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', vc.id, 'name', vc.name, 'entity_type', vc.entity_type)) 
                       FILTER (WHERE vc.id IS NOT NULL AND 'Startup' = ANY(c.entity_type)), '[]'::json) as vcs,
                   COALESCE(json_agg(DISTINCT jsonb_build_object('id', pc.id, 'name', pc.name, 'description', pc.description, 'entity_type', pc.entity_type, 'sector', pc.sector)) 
                       FILTER (WHERE pc.id IS NOT NULL AND c.entity_type && ARRAY['VC', 'Angel']), '[]'::json) as portfolio_companies
            FROM companies c
            LEFT JOIN company_founders cfr ON c.id = cfr.company_id
            LEFT JOIN co_founders cf ON cfr.founder_id = cf.id
            LEFT JOIN funding_rounds fr ON c.id = fr.company_id
            LEFT JOIN vc_portfolio vp ON c.id = vp.startup_id
            LEFT JOIN companies vc ON vp.vc_id = vc.id
            LEFT JOIN vc_portfolio vp2 ON c.id = vp2.vc_id
            LEFT JOIN companies pc ON vp2.startup_id = pc.id
            WHERE c.id = %s
            GROUP BY c.id
        """, (company_id,))
        
        company = cur.fetchone()
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # Create PDF in memory
        buffer = BytesIO()
        doc = SimpleDocTemplate(buffer, pagesize=letter,
                                rightMargin=72, leftMargin=72,
                                topMargin=72, bottomMargin=18)
        
        # Container for PDF elements
        story = []
        styles = getSampleStyleSheet()
        
        # Custom styles - matching web typography
        title_style = ParagraphStyle(
            'CustomTitle',
            parent=styles['Heading1'],
            fontSize=24,
            fontName='Helvetica-Bold',
            textColor=colors.HexColor('#1a1a1a'),
            spaceAfter=30
        )
        
        heading_style = ParagraphStyle(
            'CustomHeading',
            parent=styles['Heading2'],
            fontSize=12,
            fontName='Helvetica-Bold',
            textColor=colors.HexColor('#6c757d'),
            spaceAfter=12,
            spaceBefore=16
        )
        
        value_style = ParagraphStyle(
            'ValueStyle',
            parent=styles['Normal'],
            fontSize=20,
            fontName='Helvetica-Bold',
            textColor=colors.HexColor('#1a1a1a')
        )
        
        # Title
        story.append(Paragraph(safe_xml_escape(company['name']), title_style))
        
        # Entity Type as tags
        entity_types = company.get('entity_type', ['Startup'])
        if isinstance(entity_types, list):
            entity_type_text = ' + '.join(entity_types)
        else:
            entity_type_text = entity_types
        story.append(Paragraph(f"<i>{safe_xml_escape(entity_type_text)}</i>", styles['Normal']))
        story.append(Spacer(1, 12))
        
        # Aliases if present
        if company.get('aliases') and len(company['aliases']) > 0:
            aliases_text = f"<i>Also known as: {safe_xml_escape(', '.join(company['aliases']))}</i>"
            story.append(Paragraph(aliases_text, styles['Normal']))
            story.append(Spacer(1, 12))
        
        # Description
        if company.get('description'):
            story.append(Paragraph("DESCRIPTION", heading_style))
            story.append(Paragraph(safe_xml_escape(company['description']), styles['BodyText']))
            story.append(Spacer(1, 12))
        
        # Investment Thesis and Focus (for VCs/Angels)
        if company.get('investment_thesis'):
            entity_types = company.get('entity_type', ['Startup'])
            if isinstance(entity_types, list):
                is_vc_or_angel = any(et in ['VC', 'Angel'] for et in entity_types)
            else:
                is_vc_or_angel = entity_types in ['VC', 'Angel']
            
            if is_vc_or_angel:
                story.append(Paragraph("INVESTMENT THESIS & FOCUS", heading_style))
                story.append(Paragraph(safe_xml_escape(company['investment_thesis']), styles['BodyText']))
                story.append(Spacer(1, 12))
        
        # Basic Information
        story.append(Paragraph("BASIC INFORMATION", heading_style))
        info_data = []
        if company.get('year_founded'):
            info_data.append(['Year Founded:', safe_xml_escape(str(company['year_founded']))])
        if company.get('sector'):
            sectors = ', '.join(company['sector']) if isinstance(company['sector'], list) else company['sector']
            info_data.append(['Sector:', safe_xml_escape(sectors)])
        if company.get('funding_stage'):
            info_data.append(['Funding Stage:', safe_xml_escape(company['funding_stage'])])
        if company.get('projected_valuation'):
            info_data.append(['Projected Valuation:', safe_xml_escape(f"${company['projected_valuation']:,.2f}")])
        if company.get('website_url'):
            info_data.append(['Website:', safe_xml_escape(company['website_url'])])
        
        if info_data:
            info_table = Table(info_data, colWidths=[2*inch, 4*inch])
            info_table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (0, -1), 10),
                ('FONTSIZE', (1, 0), (1, -1), 11),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#6c757d')),
                ('TEXTCOLOR', (1, 0), (1, -1), colors.HexColor('#1a1a1a')),
            ]))
            story.append(info_table)
            story.append(Spacer(1, 12))
        
        # Location
        if company.get('address') or company.get('city') or company.get('country'):
            story.append(Paragraph("LOCATION", heading_style))
            location_data = []
            
            # Full address if available
            if company.get('address'):
                location_data.append(['Address:', safe_xml_escape(company['address'])])
            
            # City, Region, Country
            location_parts = []
            if company.get('city'):
                location_parts.append(safe_xml_escape(company['city']))
            if company.get('region'):
                location_parts.append(safe_xml_escape(company['region']))
            if company.get('country'):
                location_parts.append(safe_xml_escape(company['country']))
            if location_parts:
                location_data.append(['City/Region/Country:', ', '.join(location_parts)])
            
            # Coordinates if available
            if company.get('latitude') and company.get('longitude'):
                location_data.append(['Coordinates:', f"{company['latitude']}, {company['longitude']}"])
            
            if location_data:
                location_table = Table(location_data, colWidths=[2*inch, 4*inch])
                location_table.setStyle(TableStyle([
                    ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                    ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 0), (0, -1), 10),
                    ('FONTSIZE', (1, 0), (1, -1), 11),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                    ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#6c757d')),
                    ('TEXTCOLOR', (1, 0), (1, -1), colors.HexColor('#1a1a1a')),
                ]))
                story.append(location_table)
                story.append(Spacer(1, 12))
        
        # Contact Information
        contact_info = []
        if company.get('email'):
            contact_info.append(['Email:', safe_xml_escape(company['email'])])
        if company.get('phone'):
            contact_info.append(['Phone:', safe_xml_escape(company['phone'])])
        if company.get('website_url') and not any(info[0] == 'Website:' for info in info_data):
            contact_info.append(['Website:', safe_xml_escape(company['website_url'])])
        if company.get('facebook_url'):
            contact_info.append(['Facebook:', safe_xml_escape(company['facebook_url'])])
        if company.get('linkedin_url'):
            contact_info.append(['LinkedIn:', safe_xml_escape(company['linkedin_url'])])
        
        if contact_info:
            story.append(Paragraph("CONTACT INFORMATION", heading_style))
            contact_table = Table(contact_info, colWidths=[1.5*inch, 4.5*inch])
            contact_table.setStyle(TableStyle([
                ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
                ('FONTSIZE', (0, 0), (0, -1), 10),
                ('FONTSIZE', (1, 0), (1, -1), 11),
                ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#6c757d')),
                ('TEXTCOLOR', (1, 0), (1, -1), colors.HexColor('#1a1a1a')),
            ]))
            story.append(contact_table)
            story.append(Spacer(1, 12))
        
        # Get co-founders with roles from junction table
        cur.execute("""
            SELECT cf.id, cf.name, cf.source, cfr.roles
            FROM company_founders cfr
            JOIN co_founders cf ON cfr.founder_id = cf.id
            WHERE cfr.company_id = %s
        """, (company_id,))
        founders_with_roles = cur.fetchall()
        
        # Co-Founders / Key People
        if founders_with_roles and len(founders_with_roles) > 0:
            # Check entity type for label
            entity_types = company.get('entity_type', ['Startup'])
            if isinstance(entity_types, list):
                is_vc_or_angel = any(et in ['VC', 'Angel'] for et in entity_types)
            else:
                is_vc_or_angel = entity_types in ['VC', 'Angel']
            
            label = "Partners" if is_vc_or_angel else "Key People"
            story.append(Paragraph(label, heading_style))
            
            for founder in founders_with_roles:
                founder_text = f"<b>{safe_xml_escape(founder['name'])}</b>"
                
                # Add roles as tags if present
                if founder.get('roles') and len(founder['roles']) > 0:
                    roles_text = ', '.join(founder['roles'])
                    founder_text += f" - {safe_xml_escape(roles_text)}"
                
                if founder.get('source'):
                    founder_text += f"<br/><i>Source: {safe_xml_escape(founder['source'])}</i>"
                story.append(Paragraph(founder_text, styles['BodyText']))
                story.append(Spacer(1, 6))
            story.append(Spacer(1, 6))
        
        # Funding Rounds
        if company.get('funding_rounds') and len(company['funding_rounds']) > 0 and company['funding_rounds'][0].get('round_name'):
            story.append(Paragraph("FUNDING HISTORY", heading_style))
            for round_data in company['funding_rounds']:
                round_text = f"<b>{safe_xml_escape(round_data.get('round_name', 'Funding Round'))}</b>"
                if round_data.get('amount'):
                    round_text += f": {safe_xml_escape(round_data.get('currency', 'USD'))} ${round_data['amount']:,.2f}"
                if round_data.get('round_date'):
                    round_text += f" ({safe_xml_escape(str(round_data['round_date']))})"
                if round_data.get('investors'):
                    round_text += f"<br/>Investors: {safe_xml_escape(round_data['investors'])}"
                story.append(Paragraph(round_text, styles['BodyText']))
                story.append(Spacer(1, 6))
            story.append(Spacer(1, 6))
        
        # Investors (for Startups)
        if company.get('vcs') and len(company['vcs']) > 0 and company['vcs'][0].get('id'):
            story.append(Paragraph("INVESTORS", heading_style))
            for vc in company['vcs']:
                # Handle entity_type array
                vc_type = vc.get('entity_type', ['VC'])
                if isinstance(vc_type, list):
                    vc_type_text = ' + '.join(vc_type)
                else:
                    vc_type_text = vc_type
                story.append(Paragraph(f"• {safe_xml_escape(vc['name'])} ({safe_xml_escape(vc_type_text)})", styles['BodyText']))
            story.append(Spacer(1, 12))
        
        # Portfolio Companies (for VCs/Angels)
        if company.get('portfolio_companies') and len(company['portfolio_companies']) > 0 and company['portfolio_companies'][0].get('id'):
            story.append(Paragraph("PORTFOLIO COMPANIES", heading_style))
            for pc in company['portfolio_companies']:
                pc_text = f"<b>{safe_xml_escape(pc['name'])}</b>"
                
                # Add entity type
                if pc.get('entity_type'):
                    pc_type = pc['entity_type']
                    if isinstance(pc_type, list):
                        pc_type_text = ' + '.join(pc_type)
                    else:
                        pc_type_text = pc_type
                    pc_text += f" ({safe_xml_escape(pc_type_text)})"
                
                story.append(Paragraph(pc_text, styles['BodyText']))
                
                # Add description if available
                if pc.get('description'):
                    desc_text = f"<i>{safe_xml_escape(pc['description'][:200])}{'...' if len(pc['description']) > 200 else ''}</i>"
                    story.append(Paragraph(desc_text, styles['Normal']))
                
                # Add sector if available
                if pc.get('sector'):
                    sectors = ', '.join(pc['sector']) if isinstance(pc['sector'], list) else pc['sector']
                    story.append(Paragraph(f"Sector: {safe_xml_escape(sectors)}", styles['Normal']))
                
                story.append(Spacer(1, 6))
            story.append(Spacer(1, 6))
        
        # VC-Specific Statistics (for VCs/Angels)
        entity_types = company.get('entity_type', ['Startup'])
        if isinstance(entity_types, list):
            is_vc_or_angel = any(et in ['VC', 'Angel'] for et in entity_types)
        else:
            is_vc_or_angel = entity_types in ['VC', 'Angel']
        
        if is_vc_or_angel and (company.get('aum') or company.get('fund_size') or company.get('check_size') or 
                               company.get('investment_stages') or company.get('geographic_focus') or 
                               company.get('investments_per_year') or company.get('exit_count') or company.get('notable_exits')):
            story.append(Paragraph("VC/ANGEL INVESTOR STATISTICS", heading_style))
            
            vc_stats = []
            if company.get('aum'):
                vc_stats.append(['Assets Under Management:', safe_xml_escape(company['aum'])])
            if company.get('fund_size'):
                vc_stats.append(['Fund Size:', safe_xml_escape(company['fund_size'])])
            if company.get('check_size'):
                vc_stats.append(['Typical Check Size:', safe_xml_escape(company['check_size'])])
            if company.get('investments_per_year'):
                vc_stats.append(['Investments Per Year:', safe_xml_escape(str(company['investments_per_year']))])
            if company.get('exit_count'):
                vc_stats.append(['Total Exits:', safe_xml_escape(str(company['exit_count']))])
            if company.get('investment_stages'):
                stages = ', '.join(company['investment_stages']) if isinstance(company['investment_stages'], list) else company['investment_stages']
                vc_stats.append(['Investment Stages:', safe_xml_escape(stages)])
            if company.get('geographic_focus'):
                geo = ', '.join(company['geographic_focus']) if isinstance(company['geographic_focus'], list) else company['geographic_focus']
                vc_stats.append(['Geographic Focus:', safe_xml_escape(geo)])
            
            if vc_stats:
                vc_table = Table(vc_stats, colWidths=[2*inch, 4*inch])
                vc_table.setStyle(TableStyle([
                    ('FONTNAME', (0, 0), (0, -1), 'Helvetica-Bold'),
                    ('FONTNAME', (1, 0), (1, -1), 'Helvetica'),
                    ('FONTSIZE', (0, 0), (0, -1), 10),
                    ('FONTSIZE', (1, 0), (1, -1), 11),
                    ('BOTTOMPADDING', (0, 0), (-1, -1), 8),
                    ('TEXTCOLOR', (0, 0), (0, -1), colors.HexColor('#6c757d')),
                    ('TEXTCOLOR', (1, 0), (1, -1), colors.HexColor('#1a1a1a')),
                ]))
                story.append(vc_table)
            
            # Notable exits as a list
            if company.get('notable_exits') and len(company['notable_exits']) > 0:
                story.append(Spacer(1, 6))
                story.append(Paragraph("<b>Notable Exits:</b>", styles['BodyText']))
                for exit_item in company['notable_exits']:
                    story.append(Paragraph(f"• {safe_xml_escape(exit_item)}", styles['Normal']))
            
            story.append(Spacer(1, 12))
        
        # Business Intelligence Sections
        # Mission Statement
        if company.get('mission'):
            story.append(Paragraph("MISSION STATEMENT", heading_style))
            story.append(Paragraph(safe_xml_escape(company['mission']), styles['BodyText']))
            story.append(Spacer(1, 12))
        
        # Vision Statement
        if company.get('vision'):
            story.append(Paragraph("VISION STATEMENT", heading_style))
            story.append(Paragraph(safe_xml_escape(company['vision']), styles['BodyText']))
            story.append(Spacer(1, 12))
        
        # Financial Highlights
        if company.get('financial_highlights'):
            story.append(Paragraph("FINANCIAL HIGHLIGHTS", heading_style))
            fin_highlights = company['financial_highlights']
            if isinstance(fin_highlights, dict):
                for key, value in fin_highlights.items():
                    story.append(Paragraph(f"<b>{safe_xml_escape(key.replace('_', ' ').title())}:</b> {safe_xml_escape(str(value))}", styles['BodyText']))
            else:
                story.append(Paragraph(safe_xml_escape(str(fin_highlights)), styles['BodyText']))
            story.append(Spacer(1, 12))
        
        # Board of Directors
        if company.get('board_members') and len(company['board_members']) > 0:
            story.append(Paragraph("BOARD OF DIRECTORS", heading_style))
            for board_member in company['board_members']:
                if isinstance(board_member, dict):
                    member_text = f"<b>{safe_xml_escape(board_member.get('name', 'Unknown'))}</b>"
                    if board_member.get('title'):
                        member_text += f" - {safe_xml_escape(board_member['title'])}"
                    story.append(Paragraph(member_text, styles['BodyText']))
                    if board_member.get('background'):
                        story.append(Paragraph(f"<i>{safe_xml_escape(board_member['background'])}</i>", styles['Normal']))
                else:
                    story.append(Paragraph(f"• {safe_xml_escape(str(board_member))}", styles['BodyText']))
                story.append(Spacer(1, 4))
            story.append(Spacer(1, 8))
        
        # Top Customers/Clients
        if company.get('top_customers') and len(company['top_customers']) > 0:
            story.append(Paragraph("TOP CUSTOMERS/CLIENTS", heading_style))
            customers = ', '.join(company['top_customers']) if isinstance(company['top_customers'], list) else company['top_customers']
            story.append(Paragraph(safe_xml_escape(customers), styles['BodyText']))
            story.append(Spacer(1, 12))
        
        # Strategic Partnerships
        if company.get('partnerships') and len(company['partnerships']) > 0:
            story.append(Paragraph("STRATEGIC PARTNERSHIPS", heading_style))
            partnerships = ', '.join(company['partnerships']) if isinstance(company['partnerships'], list) else company['partnerships']
            story.append(Paragraph(safe_xml_escape(partnerships), styles['BodyText']))
            story.append(Spacer(1, 12))
        
        # Target Market
        if company.get('target_market'):
            story.append(Paragraph("TARGET MARKET", heading_style))
            story.append(Paragraph(safe_xml_escape(company['target_market']), styles['BodyText']))
            story.append(Spacer(1, 12))
        
        # Build PDF
        doc.build(story)
        
        # Get PDF data
        pdf_data = buffer.getvalue()
        buffer.close()
        
        # Create response
        pdf_buffer = BytesIO(pdf_data)
        pdf_buffer.seek(0)
        
        # Clean filename
        filename = f"{company['name'].replace(' ', '_')}_company_profile.pdf"
        
        return send_file(
            pdf_buffer,
            mimetype='application/pdf',
            as_attachment=True,
            download_name=filename
        )
        
    except Exception as e:
        logger.error(f"Error generating PDF for company {company_id}: {e}")
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies', methods=['POST'])
def add_company():
    conn = None
    cur = None
    try:
        data = request.json
        if not data or not data.get('name'):
            return jsonify({'error': 'Company name is required'}), 400
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Handle sector as array
        sector_data = data.get('sector')
        if sector_data and not isinstance(sector_data, list):
            sector_data = [sector_data] if sector_data else None
        
        # Handle entity_type as array
        entity_type_data = data.get('entity_type', 'Startup')
        if entity_type_data and not isinstance(entity_type_data, list):
            entity_type_data = [entity_type_data]
        
        # Set description_source to 'Manual' if description is provided
        description_source = 'Manual' if data.get('description') else None
        
        cur.execute("""
            INSERT INTO companies (name, description, description_source, year_founded, sector, funding_stage, 
                                   projected_valuation, website_url, source, country, city, region, entity_type,
                                   address, email, facebook_url, linkedin_url)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            RETURNING id
        """, (
            data.get('name'),
            data.get('description'),
            description_source,
            data.get('year_founded'),
            sector_data,
            data.get('funding_stage'),
            data.get('projected_valuation'),
            data.get('website_url'),
            data.get('source', 'manual'),
            data.get('country'),
            data.get('city'),
            data.get('region'),
            entity_type_data,
            data.get('address'),
            data.get('email'),
            data.get('facebook_url'),
            data.get('linkedin_url')
        ))
        
        company_id = cur.fetchone()['id']
        
        if 'founders' in data and data['founders']:
            for founder in data['founders']:
                # Validate founder name (filter out template text)
                if not is_valid_founder_name(founder.get('name')):
                    logger.info(f"Skipping invalid founder name in manual entry: {founder.get('name')}")
                    continue
                
                cur.execute("""
                    INSERT INTO co_founders (name, title, bio)
                    VALUES (%s, %s, %s)
                    RETURNING id
                """, (founder.get('name'), founder.get('title'), founder.get('bio')))
                
                founder_id = cur.fetchone()['id']
                
                cur.execute("""
                    INSERT INTO company_founders (company_id, founder_id)
                    VALUES (%s, %s)
                """, (company_id, founder_id))
        
        if 'funding_rounds' in data and data['funding_rounds']:
            for round_data in data['funding_rounds']:
                cur.execute("""
                    INSERT INTO funding_rounds (company_id, round_name, amount, currency, round_date, investors)
                    VALUES (%s, %s, %s, %s, %s, %s)
                """, (
                    company_id,
                    round_data.get('round_name'),
                    round_data.get('amount'),
                    round_data.get('currency', 'USD'),
                    convert_to_date(round_data.get('round_date')),
                    round_data.get('investors')
                ))
        
        # Handle VC investor relationships
        if 'investor_ids' in data and data['investor_ids']:
            for vc_id in data['investor_ids']:
                cur.execute("""
                    INSERT INTO vc_portfolio (vc_id, startup_id)
                    VALUES (%s, %s)
                """, (vc_id, company_id))
        
        conn.commit()
        return jsonify({'id': company_id, 'message': 'Company added successfully'}), 201
    except Exception as e:
        logger.error(f"Error adding company: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': 'Failed to add company'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>', methods=['PUT'])
def update_company(company_id):
    conn = None
    cur = None
    try:
        data = request.json
        if not data:
            return jsonify({'error': 'No data provided'}), 400
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute("SELECT * FROM companies WHERE id = %s", (company_id,))
        old_company = cur.fetchone()
        
        if not old_company:
            return jsonify({'error': 'Company not found'}), 404
        
        updatable_fields = ['name', 'description', 'year_founded', 'sector', 'funding_stage', 
                            'projected_valuation', 'website_url', 'country', 'city', 'region', 'entity_type',
                            'address', 'email', 'facebook_url', 'linkedin_url', 'longitude', 'latitude', 'osm_link']
        
        old_values = {}
        new_values = {}
        changes = []
        
        update_parts = []
        params = []
        
        for field in updatable_fields:
            if field in data:
                old_value = old_company.get(field)
                new_value = data[field]
                
                # Handle sector as array
                if field == 'sector' and new_value and not isinstance(new_value, list):
                    new_value = [new_value] if new_value else None
                
                # Only update if values are actually different
                if new_value != old_value:
                    old_values[field] = serialize_for_json(old_value)
                    new_values[field] = serialize_for_json(new_value)
                    update_parts.append(f"{field} = %s")
                    params.append(new_value)
                
                # Track source for description changes (manual edits have highest priority)
                if field == 'description':
                    update_parts.append("description_source = %s")
                    params.append('Manual')
                
                field_display = field.replace('_', ' ').title()
                if old_company.get(field):
                    old_val_str = ', '.join(old_company.get(field)) if isinstance(old_company.get(field), list) else str(old_company.get(field))
                    new_val_str = ', '.join(new_value) if isinstance(new_value, list) else str(new_value)
                    changes.append(f"{field_display}: '{old_val_str}' → '{new_val_str}'")
                else:
                    new_val_str = ', '.join(new_value) if isinstance(new_value, list) else str(new_value)
                    changes.append(f"{field_display}: Added '{new_val_str}'")
        
        if update_parts:
            update_query = f"UPDATE companies SET {', '.join(update_parts)} WHERE id = %s"
            params.append(company_id)
            cur.execute(update_query, params)
        
        # Handle VC investor relationships
        if 'investor_ids' in data:
            new_investor_ids = set(data['investor_ids'])
            
            # Get current investors
            cur.execute("""
                SELECT vc_id, c.name 
                FROM vc_portfolio vp
                JOIN companies c ON vp.vc_id = c.id
                WHERE vp.startup_id = %s
            """, (company_id,))
            current_investors = cur.fetchall()
            current_investor_ids = {inv['vc_id'] for inv in current_investors}
            current_investor_names = {inv['vc_id']: inv['name'] for inv in current_investors}
            
            # Calculate differences
            to_add = new_investor_ids - current_investor_ids
            to_remove = current_investor_ids - new_investor_ids
            
            # Remove old relationships
            if to_remove:
                removed_names = [current_investor_names[vc_id] for vc_id in to_remove]
                cur.execute("""
                    DELETE FROM vc_portfolio 
                    WHERE startup_id = %s AND vc_id = ANY(%s)
                """, (company_id, list(to_remove)))
                old_values['investors'] = removed_names
                changes.append(f"Investors: Removed {', '.join(removed_names)}")
            
            # Add new relationships
            if to_add:
                added_names = []
                for vc_id in to_add:
                    cur.execute("SELECT name FROM companies WHERE id = %s", (vc_id,))
                    vc_name = cur.fetchone()
                    if vc_name:
                        added_names.append(vc_name['name'])
                        cur.execute("""
                            INSERT INTO vc_portfolio (vc_id, startup_id)
                            VALUES (%s, %s)
                        """, (vc_id, company_id))
                new_values['investors'] = added_names
                changes.append(f"Investors: Added {', '.join(added_names)}")
        
        # Log changes if any
        if changes:
            change_description = "; ".join(changes)
            changed_by = data.get('changed_by', 'System')
            
            cur.execute("""
                INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                VALUES (%s, %s, %s, %s, %s)
            """, (company_id, changed_by, change_description, 
                  psycopg2.extras.Json(old_values), 
                  psycopg2.extras.Json(new_values)))
        
        conn.commit()
        return jsonify({'message': 'Company updated successfully', 'changes': change_description if changes else 'No changes'}), 200
    except Exception as e:
        logger.error(f"Error updating company: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': 'Failed to update company'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/stats', methods=['GET'])
def get_stats():
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute("SELECT COUNT(*) as total_companies FROM companies WHERE 'Startup' = ANY(entity_type)")
        total_companies = cur.fetchone()['total_companies']
        
        cur.execute("SELECT COUNT(DISTINCT sector) as total_sectors FROM companies WHERE sector IS NOT NULL AND 'Startup' = ANY(entity_type)")
        total_sectors = cur.fetchone()['total_sectors']
        
        cur.execute("SELECT sector, COUNT(*) as count FROM companies WHERE sector IS NOT NULL AND 'Startup' = ANY(entity_type) GROUP BY sector ORDER BY count DESC LIMIT 5")
        top_sectors = cur.fetchall()
        
        cur.execute("SELECT funding_stage, COUNT(*) as count FROM companies WHERE funding_stage IS NOT NULL AND 'Startup' = ANY(entity_type) GROUP BY funding_stage ORDER BY count DESC")
        funding_stages = cur.fetchall()
        
        cur.execute("SELECT COUNT(*) as total_vcs FROM companies WHERE 'VC' = ANY(entity_type)")
        total_vcs = cur.fetchone()['total_vcs']
        
        cur.execute("SELECT COUNT(*) as total_angels FROM companies WHERE 'Angel' = ANY(entity_type)")
        total_angels = cur.fetchone()['total_angels']
        
        # Get all unique sectors across all companies
        cur.execute("""
            SELECT DISTINCT UNNEST(sector) as sector_name
            FROM companies
            WHERE sector IS NOT NULL AND array_length(sector, 1) > 0
            ORDER BY sector_name
        """)
        all_sectors = [row['sector_name'] for row in cur.fetchall()]
        
        return jsonify({
            'total_companies': total_companies,
            'total_sectors': total_sectors,
            'top_sectors': top_sectors,
            'funding_stages': funding_stages,
            'total_vcs': total_vcs,
            'total_angels': total_angels,
            'all_sectors': all_sectors
        })
    except Exception as e:
        logger.error(f"Error fetching stats: {e}")
        return jsonify({'error': 'Failed to fetch stats'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/countries', methods=['GET'])
def get_countries():
    """Get all unique countries from the database."""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute("""
            SELECT DISTINCT country
            FROM companies
            WHERE country IS NOT NULL AND country != ''
            ORDER BY country
        """)
        countries = [row['country'] for row in cur.fetchall()]
        
        return jsonify({'countries': countries})
    except Exception as e:
        logger.error(f"Error fetching countries: {e}")
        return jsonify({'error': 'Failed to fetch countries'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/source-stats', methods=['GET'])
def get_source_stats():
    """Get statistics on article sources and domains."""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get companies extracted from articles by source domain
        cur.execute("""
            SELECT 
                CASE 
                    WHEN source_article_url IS NULL THEN 'Direct Entry'
                    ELSE SUBSTRING(source_article_url FROM '://([^/]+)')
                END as source_domain,
                COUNT(*) as company_count
            FROM companies
            GROUP BY source_domain
            ORDER BY company_count DESC
        """)
        companies_by_source = cur.fetchall()
        
        # Get news articles by source
        cur.execute("""
            SELECT source, COUNT(*) as article_count
            FROM news_articles
            WHERE source IS NOT NULL
            GROUP BY source
            ORDER BY article_count DESC
        """)
        news_by_source = cur.fetchall()
        
        # Get news articles by category
        cur.execute("""
            SELECT category, COUNT(*) as count
            FROM news_articles
            WHERE category IS NOT NULL
            GROUP BY category
            ORDER BY count DESC
        """)
        news_by_category = cur.fetchall()
        
        # Get total counts
        cur.execute("SELECT COUNT(*) as total FROM companies WHERE source_article_url IS NOT NULL")
        total_extracted_companies = cur.fetchone()['total']
        
        cur.execute("SELECT COUNT(*) as total FROM news_articles")
        total_news_articles = cur.fetchone()['total']
        
        return jsonify({
            'companies_by_source': companies_by_source,
            'news_by_source': news_by_source,
            'news_by_category': news_by_category,
            'total_extracted_companies': total_extracted_companies,
            'total_news_articles': total_news_articles
        })
    except Exception as e:
        logger.error(f"Error fetching source stats: {e}")
        return jsonify({'error': 'Failed to fetch source statistics'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/missing-descriptions', methods=['GET'])
def get_missing_descriptions():
    """Get companies that have no description."""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute("""
            SELECT id, name, entity_type, website_url 
            FROM companies 
            WHERE (description IS NULL OR description = '') 
            AND website_url IS NOT NULL
            ORDER BY entity_type, name
        """)
        
        companies = cur.fetchall()
        return jsonify(companies)
    except Exception as e:
        logger.error(f"Error fetching companies with missing descriptions: {e}")
        return jsonify({'error': 'Failed to fetch companies'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/extract-description', methods=['POST'])
def extract_description(company_id):
    """Extract description from company's website using AI."""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company details including current description
        cur.execute("SELECT id, name, entity_type, website_url, description, description_source FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # Get mode from request (replace or append)
        mode = request.json.get('mode', 'replace') if request.json else 'replace'
        changed_by = request.json.get('changed_by', 'AI Auto-Extract') if request.json else 'AI Auto-Extract'
        
        # Try multiple sources for description
        extracted_description = None
        new_source = None
        
        # 1. Try website first (if available)
        if company['website_url']:
            extracted_description = get_description_from_url(
                company['website_url'], 
                company['name'], 
                company['entity_type']
            )
            if extracted_description:
                new_source = 'Company Website'
        
        # 2. Fallback to web search if website failed
        if not extracted_description:
            from company_auto_extractor import search_web_for_company
            web_data = search_web_for_company(
                company['name'],
                sector=company.get('sector', ''),
                country=company.get('country', ''),
                entity_type=company.get('entity_type', ''),
                website_url=company.get('website_url', '')
            )
            if web_data and web_data.get('description'):
                extracted_description = web_data['description']
                new_source = web_data.get('description_source', 'Web Search')
        
        # 3. Fallback to news articles if still no description
        if not extracted_description:
            from company_auto_extractor import extract_company_news
            news_data = extract_company_news(
                company['name'],
                entity_type=company.get('entity_type', ''),
                website_url=company.get('website_url'),
                description=company.get('description')
            )
            if news_data and news_data.get('description'):
                extracted_description = news_data['description']
                new_source = 'News'
        
        if not extracted_description:
            return jsonify({'error': 'Failed to extract description from website, web search, or news'}), 500
        
        # Check source priority - only update if new source has higher/equal priority
        # BUT: always allow update if description is empty, regardless of source priority
        current_source = company.get('description_source')
        current_description = company.get('description')
        
        if current_description and not should_update_field(current_source, new_source):
            return jsonify({
                'message': f'Skipped: Current description from "{current_source}" has higher priority than "{new_source}"',
                'description': current_description
            }), 200
        
        # Prepare final description based on mode
        old_description = company.get('description') or ''
        source_label = new_source.lower() if new_source else 'unknown source'
        
        if mode == 'append' and old_description:
            # Append with attribution
            final_description = f"{old_description} | From {source_label}: {extracted_description}"
            change_description = f"Description: Appended from {source_label} - '{extracted_description}'"
        else:
            # Replace (default behavior)
            final_description = extracted_description
            change_description = f"Description: AI-extracted from {source_label} - '{extracted_description}'"
        
        # Update company with final description and source
        cur.execute("""
            UPDATE companies 
            SET description = %s, description_source = %s, updated_at = NOW() 
            WHERE id = %s
        """, (final_description, new_source, company_id))
        
        # Log the change with mode information
        cur.execute("""
            INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            company_id, 
            changed_by,
            change_description,
            psycopg2.extras.Json({'description': old_description or None}),
            psycopg2.extras.Json({'description': final_description})
        ))
        
        conn.commit()
        action_text = 'replaced' if mode == 'replace' else 'appended'
        return jsonify({
            'message': f'Description {action_text} successfully',
            'description': final_description
        }), 200
    except Exception as e:
        logger.error(f"Error extracting description: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/enrich', methods=['POST'])
def enrich_company(company_id):
    """Extract additional data (address, co-founders, news) for a company"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company details
        cur.execute("SELECT id, name, website_url, address, description, email, facebook_url, linkedin_url FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        data_type = request.json.get('data_type')  # 'address', 'co_founders', 'news', 'contact', or 'all'
        changed_by = request.json.get('changed_by', 'AI Auto-Extract')
        
        results = {}
        old_values = {}
        new_values = {}
        website_data = None  # Initialize to avoid UnboundLocalError
        
        # Extract contact info if requested - use multi-page crawling
        if data_type in ['contact', 'all']:
            contact_data = None
            
            # Try dedicated multi-page contact extraction first (crawls About Us, Contact pages)
            if company['website_url']:
                from company_auto_extractor import extract_contact_info
                contact_data = extract_contact_info(company['website_url'])
            
            # Fallback to basic single-page extraction if multi-page failed
            if not contact_data or not any(contact_data.get(f) for f in ['email', 'facebook_url', 'linkedin_url', 'phone']):
                if company['website_url']:
                    basic_contact = extract_contact_info(company['website_url'])
                    if basic_contact:
                        contact_data = basic_contact if contact_data is None else {**contact_data, **basic_contact}
            
            # Fallback to web search if still no data found
            if not contact_data or not any(contact_data.get(f) for f in ['email', 'facebook_url', 'linkedin_url', 'phone']):
                from company_auto_extractor import search_web_for_company
                web_data = search_web_for_company(
                    company['name'], 
                    sector=company.get('sector', ''),
                    country=company.get('country', ''),
                    entity_type=company.get('entity_type', ''),
                    website_url=company.get('website_url', '')
                )
                if web_data:
                    contact_data = web_data if contact_data is None else {**contact_data, **web_data}
            
            # Try extracting from existing news articles as additional fallback
            if not contact_data or not any(contact_data.get(f) for f in ['email', 'phone']):
                cur.execute("""
                    SELECT title, url, summary 
                    FROM news_articles 
                    WHERE company_id = %s 
                    ORDER BY published_date DESC 
                    LIMIT 10
                """, (company_id,))
                
                existing_news = cur.fetchall()
                if existing_news and len(existing_news) > 0:
                    news_articles_list = [
                        {
                            'title': article['title'],
                            'url': article['url'],
                            'summary': article.get('summary', '')
                        }
                        for article in existing_news
                    ]
                    
                    from company_auto_extractor import extract_contact_from_news
                    news_contact = extract_contact_from_news(news_articles_list, company['name'])
                    if news_contact:
                        contact_data = news_contact if contact_data is None else {**contact_data, **news_contact}
            
            # If website is missing, try social media as final fallback
            if not company['website_url'] and not contact_data:
                from company_auto_extractor import extract_from_social_media
                
                # Try LinkedIn first
                if company.get('linkedin_url'):
                    social_data = extract_from_social_media(company['linkedin_url'], 'contact')
                    if social_data:
                        contact_data = social_data if contact_data is None else {**contact_data, **social_data}
                
                # Try Facebook if still no data
                if not contact_data and company.get('facebook_url'):
                    social_data = extract_from_social_media(company['facebook_url'], 'contact')
                    if social_data:
                        contact_data = social_data if contact_data is None else {**contact_data, **social_data}
                
                # Try Instagram as last resort
                if not contact_data and company.get('instagram_url'):
                    social_data = extract_from_social_media(company['instagram_url'], 'contact')
                    if social_data:
                        contact_data = social_data if contact_data is None else {**contact_data, **social_data}
            
            contact_fields = ['email', 'facebook_url', 'linkedin_url', 'phone']
            for field in contact_fields:
                if contact_data and contact_data.get(field) and not company.get(field):
                    old_values[field] = company.get(field)
                    new_values[field] = contact_data[field]
                    
                    # Map field names to source columns
                    source_field_map = {
                        'email': 'email_source',
                        'facebook_url': 'facebook_source',
                        'linkedin_url': 'linkedin_source',
                        'phone': 'phone_source'
                    }
                    source_field = source_field_map.get(field)
                    source_value = contact_data.get(f'{field}_source', 'Company Website (Multi-page Crawl)')
                    
                    # Update both value and source (only if source field exists)
                    if source_field:
                        cur.execute(f"UPDATE companies SET {field} = %s, {source_field} = %s WHERE id = %s", 
                                   (contact_data[field], source_value, company_id))
                        results[field] = contact_data[field]
                        results[f'{field}_source'] = source_value
                    else:
                        # Fallback for fields without source tracking
                        cur.execute(f"UPDATE companies SET {field} = %s WHERE id = %s", 
                                   (contact_data[field], company_id))
                        results[field] = contact_data[field]
            
            if data_type == 'contact' and not results:
                return jsonify({'error': 'No contact information found on website'}), 404
        
        # Extract from website if URL available
        if data_type in ['address', 'co_founders', 'all']:
            website_data = None
            
            # Try website first if available
            if company['website_url']:
                website_data = extract_from_website(company['website_url'])
            
            # Fallback to web search if no website URL or no data found
            if not website_data or (not website_data.get('address') and not website_data.get('co_founders')):
                from company_auto_extractor import search_web_for_company
                web_data = search_web_for_company(
                    company['name'], 
                    sector=company.get('sector', ''),
                    country=company.get('country', ''),
                    entity_type=company.get('entity_type', ''),
                    website_url=company.get('website_url', '')
                )
                if web_data:
                    website_data = web_data if website_data is None else {**website_data, **web_data}
            
            # Check for extraction errors
            if website_data and website_data.get('error'):
                return jsonify({'error': f'Website extraction failed: {website_data["error"]}'}), 400
            
            # Extract address - use multi-page crawling for better results
            if data_type in ['address', 'all']:
                address_data = None
                
                # Try dedicated multi-page address extraction first (crawls About Us, Contact pages)
                if company['website_url']:
                    from company_auto_extractor import extract_address_from_website
                    address_data = extract_address_from_website(company['website_url'])
                
                # Fallback to basic website extraction if multi-page failed
                if not address_data and website_data and website_data.get('address'):
                    address_data = {
                        'address': website_data['address'],
                        'city': website_data.get('city'),
                        'country': website_data.get('country')
                    }
                
                # If website is missing, try social media as fallback
                if not company['website_url'] and not address_data:
                    from company_auto_extractor import extract_from_social_media
                    
                    # Try LinkedIn first
                    if company.get('linkedin_url'):
                        social_data = extract_from_social_media(company['linkedin_url'], 'address')
                        if social_data:
                            address_data = social_data
                    
                    # Try Facebook if still no data
                    if not address_data and company.get('facebook_url'):
                        social_data = extract_from_social_media(company['facebook_url'], 'address')
                        if social_data:
                            address_data = social_data
                    
                    # Try Instagram as last resort
                    if not address_data and company.get('instagram_url'):
                        social_data = extract_from_social_media(company['instagram_url'], 'address')
                        if social_data:
                            address_data = social_data
                
                if address_data and address_data.get('address'):
                    old_values['address'] = company.get('address')
                    new_values['address'] = address_data['address']
                    
                    # Save address with source citation
                    address_source = address_data.get('address_source', 'Company Website (Multi-page Crawl)')
                    cur.execute("UPDATE companies SET address = %s, address_source = %s WHERE id = %s", 
                               (address_data['address'], address_source, company_id))
                    results['address'] = address_data['address']
                    results['address_source'] = address_source
                    
                    # Also save city and country if extracted
                    if address_data.get('city') and not company.get('city'):
                        cur.execute("UPDATE companies SET city = %s WHERE id = %s", 
                                   (address_data['city'], company_id))
                        results['city'] = address_data['city']
                    
                    if address_data.get('country') and not company.get('country'):
                        cur.execute("UPDATE companies SET country = %s WHERE id = %s", 
                                   (address_data['country'], company_id))
                        results['country'] = address_data['country']
                
                # If no full address but we can infer country from context, save that
                if not results.get('address'):
                    # Check if we can infer location from investors or funding
                    cur.execute("""
                        SELECT fr.investors, c2.country as investor_country, c2.name as investor_name
                        FROM funding_rounds fr
                        LEFT JOIN vc_portfolio vp ON vp.startup_id = %s
                        LEFT JOIN companies c2 ON c2.id = vp.vc_id
                        WHERE fr.company_id = %s
                    """, (company_id, company_id))
                    
                    funding_data = cur.fetchall()
                    inferred_country = None
                    inference_source = None
                    
                    # Common countries/regions to check for in investor names or funding text
                    country_patterns = {
                        'Philippines': ['philippine', 'manila', 'cebu'],
                        'Singapore': ['singapore', 'singaporean'],
                        'Indonesia': ['indonesia', 'indonesian', 'jakarta'],
                        'Vietnam': ['vietnam', 'vietnamese', 'hanoi', 'ho chi minh'],
                        'Thailand': ['thailand', 'thai', 'bangkok'],
                        'Malaysia': ['malaysia', 'malaysian', 'kuala lumpur'],
                        'India': ['india', 'indian', 'bangalore', 'mumbai'],
                        'USA': ['america', 'us ', 'usa', 'silicon valley', 'california', 'new york'],
                        'UK': ['uk', 'britain', 'british', 'london'],
                        'Australia': ['australia', 'australian', 'sydney'],
                        'Japan': ['japan', 'japanese', 'tokyo'],
                        'China': ['china', 'chinese', 'beijing', 'shanghai'],
                        'Korea': ['korea', 'korean', 'seoul'],
                    }
                    
                    for row in funding_data:
                        # Check investor's country first (most reliable)
                        if row.get('investor_country'):
                            inferred_country = row['investor_country']
                            inference_source = f"{row.get('investor_name', 'investor')} location"
                            break
                        
                        # Check if investor name or funding mentions any country
                        investor_text = (row.get('investors') or '') + ' ' + (row.get('investor_name') or '')
                        investor_text_lower = investor_text.lower()
                        
                        for country, patterns in country_patterns.items():
                            if any(pattern in investor_text_lower for pattern in patterns):
                                inferred_country = country
                                inference_source = f"Funding from {row.get('investor_name', 'investor')}"
                                break
                        
                        if inferred_country:
                            break
                    
                    # Save inferred country if found and company doesn't have one
                    if inferred_country:
                        cur.execute("SELECT country FROM companies WHERE id = %s", (company_id,))
                        current = cur.fetchone()
                        if not current.get('country'):
                            old_values['country'] = None
                            new_values['country'] = inferred_country
                            cur.execute("UPDATE companies SET country = %s WHERE id = %s", 
                                       (inferred_country, company_id))
                            results['country'] = f"{inferred_country} (inferred from {inference_source})"
                
                # Only return error if we have no location data at all
                if data_type == 'address' and not results:
                    # Check if company already has some location data
                    cur.execute("SELECT country, city FROM companies WHERE id = %s", (company_id,))
                    existing = cur.fetchone()
                    if existing.get('country') or existing.get('city'):
                        location_parts = []
                        if existing.get('city'):
                            location_parts.append(existing['city'])
                        if existing.get('country'):
                            location_parts.append(existing['country'])
                        return jsonify({
                            'message': f"Location already available: {', '.join(location_parts)}",
                            'existing_location': {'country': existing.get('country'), 'city': existing.get('city')}
                        }), 200
                    else:
                        return jsonify({'error': 'No address information found on website'}), 404
            
            # Extract co-founders
            if data_type in ['co_founders', 'all']:
                if website_data and website_data.get('co_founders'):
                    founders_added = []
                    for founder_name in website_data['co_founders']:
                        # Validate founder name (filter out template text)
                        if not is_valid_founder_name(founder_name):
                            logger.info(f"Skipping invalid founder name: {founder_name}")
                            continue
                        
                        # Check if founder already exists (check both name and aliases, case-insensitive)
                        cur.execute("""
                            SELECT id FROM co_founders 
                            WHERE LOWER(name) = LOWER(%s) 
                               OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                        """, (founder_name, founder_name))
                        existing = cur.fetchone()
                        
                        if existing:
                            founder_id = existing['id']
                            
                            # Check if this founder was explicitly deleted from THIS company
                            cur.execute("""
                                SELECT 1 FROM co_founder_change_logs 
                                WHERE co_founder_id = %s 
                                AND change_description = %s
                                ORDER BY changed_at DESC LIMIT 1
                            """, (founder_id, f'Deleted co-founder: {founder_name} from company_id: {company_id}'))
                            
                            was_deleted = cur.fetchone()
                            if was_deleted:
                                # Was explicitly deleted from this company - skip re-adding
                                logger.info(f"Skipping re-extraction of deleted founder: {founder_name} for company {company_id}")
                                continue
                        else:
                            cur.execute("""
                                INSERT INTO co_founders (name, source) 
                                VALUES (%s, %s) RETURNING id
                            """, (founder_name, f'Extracted from {company["name"]} website'))
                            founder_id = cur.fetchone()['id']
                        
                        # Link founder to company
                        cur.execute("""
                            INSERT INTO company_founders (company_id, founder_id)
                            VALUES (%s, %s) ON CONFLICT DO NOTHING
                        """, (company_id, founder_id))
                        
                        if cur.rowcount > 0:
                            founders_added.append(founder_name)
                    
                    if founders_added:
                        results['co_founders'] = founders_added
                        new_values['co_founders'] = founders_added
                    else:
                        # Return empty array if no founders found
                        results['co_founders'] = []
                else:
                    # Return empty array if no founders extracted from website
                    results['co_founders'] = []
                
                # If no founders found from website, try extracting from existing news articles
                if not results.get('co_founders') or len(results.get('co_founders', [])) == 0:
                    # Fetch existing news articles from database
                    cur.execute("""
                        SELECT title, url, summary 
                        FROM news_articles 
                        WHERE company_id = %s 
                        ORDER BY published_date DESC 
                        LIMIT 10
                    """, (company_id,))
                    
                    existing_news = cur.fetchall()
                    if existing_news and len(existing_news) > 0:
                        # Convert to list of dicts for extraction function
                        news_articles_list = [
                            {
                                'title': article['title'],
                                'url': article['url'],
                                'summary': article.get('summary', '')
                            }
                            for article in existing_news
                        ]
                        
                        # Try to extract founders from news
                        try:
                            from company_auto_extractor import extract_founders_from_news
                            founder_names = extract_founders_from_news(
                                news_articles_list, 
                                company['name'], 
                                company.get('entity_type', 'Startup')
                            )
                            
                            if founder_names and len(founder_names) > 0:
                                founders_from_news = []
                                for founder_item in founder_names:
                                    # Handle both string format and object format
                                    if isinstance(founder_item, str):
                                        founder_name = founder_item
                                    elif isinstance(founder_item, dict):
                                        founder_name = founder_item.get('name')
                                    else:
                                        continue
                                    
                                    # Validate founder name
                                    if not is_valid_founder_name(founder_name):
                                        logger.info(f"Skipping invalid founder name from news: {founder_name}")
                                        continue
                                    
                                    # Check if founder already exists (check both name and aliases, case-insensitive)
                                    cur.execute("""
                                        SELECT id FROM co_founders 
                                        WHERE LOWER(name) = LOWER(%s) 
                                           OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                                    """, (founder_name, founder_name))
                                    existing = cur.fetchone()
                                    
                                    if existing:
                                        founder_id = existing['id']
                                        
                                        # Check if this founder was explicitly deleted from THIS company
                                        cur.execute("""
                                            SELECT 1 FROM co_founder_change_logs 
                                            WHERE co_founder_id = %s 
                                            AND change_description = %s
                                            ORDER BY changed_at DESC LIMIT 1
                                        """, (founder_id, f'Deleted co-founder: {founder_name} from company_id: {company_id}'))
                                        
                                        was_deleted = cur.fetchone()
                                        if was_deleted:
                                            logger.info(f"Skipping re-extraction of deleted founder: {founder_name} for company {company_id}")
                                            continue
                                    else:
                                        cur.execute("""
                                            INSERT INTO co_founders (name, source) 
                                            VALUES (%s, %s) RETURNING id
                                        """, (founder_name, f'Extracted from {company["name"]} news articles'))
                                        founder_id = cur.fetchone()['id']
                                    
                                    # Link founder to company
                                    cur.execute("""
                                        INSERT INTO company_founders (company_id, founder_id)
                                        VALUES (%s, %s) ON CONFLICT DO NOTHING
                                    """, (company_id, founder_id))
                                    
                                    if cur.rowcount > 0:
                                        founders_from_news.append(founder_name)
                                
                                if founders_from_news:
                                    results['co_founders'] = founders_from_news
                                    new_values['co_founders'] = founders_from_news
                        except Exception as e:
                            logger.error(f"Error extracting founders from existing news: {e}")
                            # Don't fail the entire request
        
        # Extract news articles with company context (NO PHILIPPINE BIAS!)
        if data_type in ['news', 'all']:
            news_articles = extract_company_news(
                company['name'],
                entity_type=company.get('entity_type', ''),
                website_url=company.get('website_url'),
                description=company.get('description')
            )
            
            # Check for errors
            if isinstance(news_articles, dict) and news_articles.get('error'):
                return jsonify({'error': f'News extraction failed: {news_articles["error"]}'}), 400
            
            if news_articles and isinstance(news_articles, list) and len(news_articles) > 0:
                from company_auto_extractor import categorize_news_article
                
                for article in news_articles:
                    # Safely extract all values
                    title = article.get('title', '')
                    url = article.get('url', '')
                    summary = article.get('summary') or article.get('description', '')
                    content = article.get('content', '')
                    source = article.get('source', '')
                    
                    # Categorize the article
                    category = categorize_news_article(title, content)
                    
                    cur.execute("""
                        INSERT INTO news_articles (company_id, title, url, summary, content, source, category)
                        VALUES (%s, %s, %s, %s, %s, %s, %s)
                        ON CONFLICT DO NOTHING
                    """, (company_id, title, url, summary, content, source, category))
                
                results['news_articles'] = len(news_articles)
                new_values['news_articles'] = f"{len(news_articles)} articles added"
                
                # Fetch ALL news articles from DATABASE for extraction (has complete content)
                # Prioritize actual news sources over blog/shop pages
                query = """
                    SELECT title, url, summary, content
                    FROM news_articles 
                    WHERE company_id = %s 
                    AND (content IS NOT NULL AND content != '' OR summary IS NOT NULL AND summary != '')
                    ORDER BY 
                        CASE 
                            WHEN source NOT LIKE '%%blog%%' AND source NOT LIKE '%%shop%%' 
                                 AND (title ILIKE '%%funding%%' OR title ILIKE '%%raise%%' OR title ILIKE '%%series%%' 
                                      OR title ILIKE '%%investment%%' OR title ILIKE '%%million%%' OR title ILIKE '%%founder%%') 
                            THEN 1
                            WHEN source NOT LIKE '%%blog%%' AND source NOT LIKE '%%shop%%' THEN 2
                            ELSE 3
                        END,
                        LENGTH(COALESCE(content, summary)) DESC
                """
                cur.execute(query, (company_id,))
                
                db_news_articles = cur.fetchall()
                
                # Convert to list of dicts - USE CONTENT (full article body), not summary
                db_news_list = []
                for article in db_news_articles:
                    content = article['content'] if 'content' in article and article['content'] else ''
                    
                    db_news_list.append({
                        'title': article['title'],
                        'url': article['url'],
                        'content': content  # Pass the full article content
                    })
                
                # Try to extract people with roles from news articles
                try:
                    
                    from company_auto_extractor import extract_founders_from_news
                    people_with_roles = extract_founders_from_news(
                        db_news_list,  # Use DATABASE news, not fresh Brave API results
                        company['name'], 
                        company.get('entity_type', 'Startup')
                    )
                    
                    if people_with_roles and len(people_with_roles) > 0:
                        people_added = []
                        for person_data in people_with_roles:
                            person_name = person_data.get('name')
                            # Handle both "roles" (array) and "role" (singular) for backward compatibility
                            if 'roles' in person_data:
                                person_roles = person_data['roles'] if isinstance(person_data['roles'], list) else [person_data['roles']]
                            elif 'role' in person_data:
                                person_roles = [person_data['role']] if person_data['role'] else ['Co-Founder']
                            else:
                                person_roles = ['Co-Founder']
                            
                            # Validate name
                            if not is_valid_founder_name(person_name):
                                logger.info(f"Skipping invalid person name from news: {person_name}")
                                continue
                            
                            # Check if person already exists (check both name and aliases, case-insensitive)
                            cur.execute("""
                                SELECT id FROM co_founders 
                                WHERE LOWER(name) = LOWER(%s) 
                                   OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                            """, (person_name, person_name))
                            existing = cur.fetchone()
                            
                            if existing:
                                person_id = existing['id']
                                
                                # Check if explicitly deleted from THIS company
                                cur.execute("""
                                    SELECT 1 FROM co_founder_change_logs 
                                    WHERE co_founder_id = %s 
                                    AND change_description LIKE %s
                                    ORDER BY changed_at DESC LIMIT 1
                                """, (person_id, f'%Deleted%{person_name}%company_id: {company_id}%'))
                                
                                was_deleted = cur.fetchone()
                                if was_deleted:
                                    logger.info(f"Skipping re-extraction of deleted person: {person_name} for company {company_id}")
                                    continue
                            else:
                                # Create new person
                                cur.execute("""
                                    INSERT INTO co_founders (name, source) 
                                    VALUES (%s, %s) RETURNING id
                                """, (person_name, f'Extracted from {company["name"]} news articles'))
                                person_id = cur.fetchone()['id']
                            
                            # Check if relationship exists
                            cur.execute("""
                                SELECT roles FROM company_founders 
                                WHERE company_id = %s AND founder_id = %s
                            """, (company_id, person_id))
                            existing_relation = cur.fetchone()
                            
                            if existing_relation:
                                # Merge roles: combine existing + new roles, remove duplicates
                                existing_roles = existing_relation['roles'] or []
                                merged_roles = list(set(existing_roles + person_roles))
                                
                                cur.execute("""
                                    UPDATE company_founders 
                                    SET roles = %s 
                                    WHERE company_id = %s AND founder_id = %s
                                """, (merged_roles, company_id, person_id))
                                people_added.append(f"{person_name} ({', '.join(merged_roles)})")
                            else:
                                # Create new relationship with roles
                                cur.execute("""
                                    INSERT INTO company_founders (company_id, founder_id, roles)
                                    VALUES (%s, %s, %s)
                                """, (company_id, person_id, person_roles))
                                people_added.append(f"{person_name} ({', '.join(person_roles)})")
                        
                        if people_added:
                            results['people_from_news'] = people_added
                            new_values['people_from_news'] = people_added
                except Exception as e:
                    logger.error(f"Error extracting people with roles from news: {e}")
                    # Don't fail the entire request if this fails
                
                # Try to extract funding and valuation from news articles
                try:
                    # Use database news articles for funding extraction (same as people extraction)
                    funding_data = extract_funding_from_news(db_news_list, company['name'])
                    if funding_data and isinstance(funding_data, list) and len(funding_data) > 0:
                        # funding_data is a LIST of funding rounds
                        funding_rounds_added = []
                        for round_info in funding_data:
                            # Check if this round already exists
                            # Handle NULL round_name properly in duplicate check
                            round_name = round_info.get('round_name')
                            if round_name is None or round_name == 'None':
                                # For NULL/unknown round names, check by amount and date only
                                cur.execute("""
                                    SELECT id FROM funding_rounds 
                                    WHERE company_id = %s 
                                    AND round_name IS NULL
                                    AND amount = %s
                                """, (company_id, round_info.get('amount')))
                            else:
                                cur.execute("""
                                    SELECT id FROM funding_rounds 
                                    WHERE company_id = %s 
                                    AND round_name = %s 
                                    AND amount = %s
                                """, (company_id, round_name, round_info.get('amount')))
                            
                            if not cur.fetchone():  # Only insert if not duplicate
                                # Convert 'None' string to actual NULL
                                round_name_value = round_name if round_name and round_name != 'None' else None
                                
                                cur.execute("""
                                    INSERT INTO funding_rounds 
                                    (company_id, round_name, amount, currency, round_date, investors)
                                    VALUES (%s, %s, %s, %s, %s, %s)
                                """, (
                                    company_id,
                                    round_name_value,
                                    round_info.get('amount'),
                                    round_info.get('currency', 'USD'),
                                    convert_to_date(round_info.get('round_date')),
                                    round_info.get('investors')
                                ))
                                # Display "Unknown Round" for NULL/None round names
                                display_round_name = round_name_value or "Unknown Round"
                                funding_rounds_added.append(
                                    f"{display_round_name}: {round_info.get('currency', 'USD')} {round_info.get('amount'):,}" 
                                    if round_info.get('amount') else display_round_name
                                )
                        
                        if funding_rounds_added:
                            results['funding_rounds'] = funding_rounds_added
                            new_values['funding_rounds'] = funding_rounds_added
                except Exception as e:
                    logger.error(f"Error extracting funding from news: {e}")
                    # Don't fail the entire request if this fails
                
                # Try to extract investors from news articles
                try:
                    investors_data = extract_investors_from_news(db_news_list, company['name'])
                    if investors_data and len(investors_data) > 0:
                        investors_added = []
                        for investor_info in investors_data:
                            # Check if investor already exists (check both name and aliases, case-insensitive)
                            cur.execute("""
                                SELECT id FROM companies 
                                WHERE (LOWER(name) = LOWER(%s) 
                                   OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases))))
                                   AND entity_type && ARRAY['VC', 'Angel']
                            """, (investor_info.get('name'), investor_info.get('name')))
                            existing = cur.fetchone()
                            
                            if existing:
                                investor_id = existing['id']
                            else:
                                # Create new investor entity
                                investor_type = investor_info.get('entity_type', 'VC')
                                # Ensure entity_type is an array
                                investor_type_array = [investor_type] if isinstance(investor_type, str) else investor_type
                                cur.execute("""
                                    INSERT INTO companies (name, entity_type, description, source)
                                    VALUES (%s, %s, %s, %s) RETURNING id
                                """, (
                                    investor_info.get('name'),
                                    investor_type_array,
                                    investor_info.get('description'),
                                    f"Extracted from {company['name']} news"
                                ))
                                investor_id = cur.fetchone()['id']
                            
                            # Link investor to company
                            cur.execute("""
                                INSERT INTO vc_portfolio (vc_id, startup_id)
                                VALUES (%s, %s) ON CONFLICT DO NOTHING
                            """, (investor_id, company_id))
                            investors_added.append(f"{investor_info.get('name')} ({investor_info.get('entity_type', 'VC')})")
                        
                        if investors_added:
                            results['investors_from_news'] = investors_added
                            new_values['investors_from_news'] = investors_added
                except Exception as e:
                    logger.error(f"Error extracting investors from news: {e}")
                    # Don't fail the entire request if this fails
                
                # Try to extract sector tags from news articles
                try:
                    # Only extract sectors if company doesn't already have them
                    if not company.get('sector') or (isinstance(company.get('sector'), list) and len(company.get('sector')) == 0):
                        sector_tags = extract_sector_from_news(news_articles, company['name'])
                        if sector_tags and len(sector_tags) > 0:
                            cur.execute("""
                                UPDATE companies 
                                SET sector = %s 
                                WHERE id = %s
                            """, (sector_tags, company_id))
                            
                            results['sectors_from_news'] = sector_tags
                            old_values['sector'] = company.get('sector')
                            new_values['sector'] = sector_tags
                            logger.info(f"Extracted sectors from news for {company['name']}: {sector_tags}")
                except Exception as e:
                    logger.error(f"Error extracting sectors from news: {e}")
                    # Don't fail the entire request if this fails
                
                # Try to extract founding year from news articles
                try:
                    # Only extract year if company doesn't already have it
                    if not company.get('year_founded'):
                        year_founded = extract_year_founded_from_news(news_articles, company['name'])
                        if year_founded:
                            cur.execute("""
                                UPDATE companies 
                                SET year_founded = %s 
                                WHERE id = %s
                            """, (year_founded, company_id))
                            
                            results['year_founded_from_news'] = year_founded
                            old_values['year_founded'] = None
                            new_values['year_founded'] = year_founded
                            logger.info(f"Extracted founding year from news for {company['name']}: {year_founded}")
                except Exception as e:
                    logger.error(f"Error extracting year founded from news: {e}")
                    # Don't fail the entire request if this fails
                
                # If this is a VC/Angel, extract portfolio companies from news articles AND website
                try:
                    # Check if entity_type includes VC or Angel (entity_type is now an array)
                    entity_types = company.get('entity_type') if isinstance(company.get('entity_type'), list) else [company.get('entity_type')]
                    if any(et in ['VC', 'Angel'] for et in entity_types):
                        portfolio_added = []
                        
                        # Extract from news articles
                        portfolio_data_news = extract_portfolio_companies_from_news(news_articles, company['name'])
                        
                        # Extract from website if available
                        portfolio_data_website = []
                        if company.get('website_url'):
                            portfolio_data_website = extract_portfolio_companies_from_website(company['website_url'], company['name'])
                        
                        # Combine both sources
                        all_portfolio_data = portfolio_data_news + portfolio_data_website
                        
                        if all_portfolio_data and len(all_portfolio_data) > 0:
                            for portfolio_info in all_portfolio_data:
                                # Check if portfolio company already exists (check both name and aliases, case-insensitive)
                                cur.execute("""
                                    SELECT id FROM companies 
                                    WHERE LOWER(name) = LOWER(%s) 
                                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                                """, (portfolio_info.get('name'), portfolio_info.get('name')))
                                existing = cur.fetchone()
                                
                                if existing:
                                    portfolio_company_id = existing['id']
                                else:
                                    # Create new startup entity
                                    cur.execute("""
                                        INSERT INTO companies (name, entity_type, description, source)
                                        VALUES (%s, ARRAY['Startup'], %s, %s) RETURNING id
                                    """, (
                                        portfolio_info.get('name'),
                                        portfolio_info.get('description'),
                                        f"Extracted from {company['name']} portfolio"
                                    ))
                                    portfolio_company_id = cur.fetchone()['id']
                                
                                # Link portfolio company to VC/Angel
                                cur.execute("""
                                    INSERT INTO vc_portfolio (vc_id, startup_id)
                                    VALUES (%s, %s) ON CONFLICT DO NOTHING
                                """, (company_id, portfolio_company_id))
                                
                                if cur.rowcount > 0:
                                    portfolio_added.append(portfolio_info.get('name'))
                            
                            if portfolio_added:
                                results['portfolio_companies'] = portfolio_added
                                new_values['portfolio_companies'] = portfolio_added
                                results['portfolio_source'] = f"News: {len(portfolio_data_news)}, Website: {len(portfolio_data_website)}"
                except Exception as e:
                    logger.error(f"Error extracting portfolio companies: {e}")
                    # Don't fail the entire request if this fails
                
            elif data_type == 'news':
                return jsonify({'error': 'No news articles found'}), 404
        
        # Log changes if any were made
        if new_values:
            change_descriptions = []
            if 'email' in new_values:
                change_descriptions.append(f"Email: AI-extracted")
            if 'facebook_url' in new_values:
                change_descriptions.append(f"Facebook: AI-extracted")
            if 'linkedin_url' in new_values:
                change_descriptions.append(f"LinkedIn: AI-extracted")
            if 'address' in new_values:
                change_descriptions.append(f"Address: AI-extracted")
            if 'co_founders' in new_values:
                change_descriptions.append(f"Co-founders: Added {', '.join(new_values['co_founders'])}")
            if 'co_founders_from_news' in new_values:
                change_descriptions.append(f"Co-founders from news: Added {', '.join(new_values['co_founders_from_news'])}")
            if 'news_articles' in new_values:
                change_descriptions.append(f"News: {new_values['news_articles']}")
            if 'valuation' in new_values:
                change_descriptions.append(f"Valuation: AI-extracted from news (${new_values['valuation']:,})")
            if 'funding_rounds' in new_values:
                # Filter out None values before joining
                funding_rounds = [str(r) for r in new_values['funding_rounds'] if r is not None]
                if funding_rounds:
                    change_descriptions.append(f"Funding rounds: Added {', '.join(funding_rounds)}")
            if 'investors_from_news' in new_values:
                change_descriptions.append(f"Investors from news: Added {', '.join(new_values['investors_from_news'])}")
            if 'portfolio_companies_from_news' in new_values:
                change_descriptions.append(f"Portfolio companies from news: Added {', '.join(new_values['portfolio_companies_from_news'])}")
            if 'sector' in new_values:
                sectors_str = ', '.join(new_values['sector']) if isinstance(new_values['sector'], list) else str(new_values['sector'])
                change_descriptions.append(f"Sectors: AI-extracted from news ({sectors_str})")
            if 'year_founded' in new_values:
                change_descriptions.append(f"Year Founded: AI-extracted from news ({new_values['year_founded']})")
            
            cur.execute("""
                INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                company_id,
                changed_by,
                '; '.join(change_descriptions),
                psycopg2.extras.Json(old_values),
                psycopg2.extras.Json(new_values)
            ))
        
        # Save comprehensive business intelligence fields if extracted from website
        if website_data:
            updates = []
            bi_new_values = {}
            bi_old_values = {}
            bi_changes = []
            
            # Get current values for change logging
            cur.execute("""
                SELECT mission, vision, financial_highlights, board_members, 
                       top_customers, partnerships, target_market,
                       aum, fund_size, check_size, investment_stages, geographic_focus,
                       investments_per_year, exit_count, notable_exits
                FROM companies WHERE id = %s
            """, (company_id,))
            current_bi = cur.fetchone()
            
            if website_data.get('mission') and not current_bi.get('mission'):
                updates.append("mission = %s")
                bi_new_values['mission'] = website_data['mission']
                bi_old_values['mission'] = None
                bi_changes.append("Mission: AI-extracted")
                
            if website_data.get('vision') and not current_bi.get('vision'):
                updates.append("vision = %s")
                bi_new_values['vision'] = website_data['vision']
                bi_old_values['vision'] = None
                bi_changes.append("Vision: AI-extracted")
                
            if website_data.get('financial_highlights') and not current_bi.get('financial_highlights'):
                updates.append("financial_highlights = %s")
                bi_new_values['financial_highlights'] = website_data['financial_highlights']
                bi_old_values['financial_highlights'] = None
                bi_changes.append("Financial Highlights: AI-extracted")
                
            if website_data.get('board_members') and not current_bi.get('board_members'):
                updates.append("board_members = %s")
                bi_new_values['board_members'] = website_data['board_members']
                bi_old_values['board_members'] = None
                bi_changes.append("Board Members: AI-extracted")
                
            if website_data.get('top_customers') and not current_bi.get('top_customers'):
                updates.append("top_customers = %s")
                bi_new_values['top_customers'] = website_data['top_customers']
                bi_old_values['top_customers'] = None
                bi_changes.append("Top Customers: AI-extracted")
                
            if website_data.get('partnerships') and not current_bi.get('partnerships'):
                updates.append("partnerships = %s")
                bi_new_values['partnerships'] = website_data['partnerships']
                bi_old_values['partnerships'] = None
                bi_changes.append("Partnerships: AI-extracted")
                
            if website_data.get('target_market') and not current_bi.get('target_market'):
                updates.append("target_market = %s")
                bi_new_values['target_market'] = website_data['target_market']
                bi_old_values['target_market'] = None
                bi_changes.append("Target Market: AI-extracted")
            
            # Extract and save VC-specific statistics
            vc_stats = website_data.get('vc_stats', {}) if website_data.get('vc_stats') else {}
            
            if vc_stats.get('aum') and not current_bi.get('aum'):
                updates.append("aum = %s")
                bi_new_values['aum'] = vc_stats['aum']
                bi_old_values['aum'] = None
                bi_changes.append("AUM: AI-extracted")
                
            if vc_stats.get('fund_size') and not current_bi.get('fund_size'):
                updates.append("fund_size = %s")
                bi_new_values['fund_size'] = vc_stats['fund_size']
                bi_old_values['fund_size'] = None
                bi_changes.append("Fund Size: AI-extracted")
                
            if vc_stats.get('check_size') and not current_bi.get('check_size'):
                updates.append("check_size = %s")
                bi_new_values['check_size'] = vc_stats['check_size']
                bi_old_values['check_size'] = None
                bi_changes.append("Check Size: AI-extracted")
                
            if vc_stats.get('investment_stages') and not current_bi.get('investment_stages'):
                updates.append("investment_stages = %s")
                bi_new_values['investment_stages'] = vc_stats['investment_stages']
                bi_old_values['investment_stages'] = None
                bi_changes.append("Investment Stages: AI-extracted")
                
            if vc_stats.get('geographic_focus') and not current_bi.get('geographic_focus'):
                updates.append("geographic_focus = %s")
                bi_new_values['geographic_focus'] = vc_stats['geographic_focus']
                bi_old_values['geographic_focus'] = None
                bi_changes.append("Geographic Focus: AI-extracted")
                
            if vc_stats.get('investments_per_year') and not current_bi.get('investments_per_year'):
                updates.append("investments_per_year = %s")
                bi_new_values['investments_per_year'] = vc_stats['investments_per_year']
                bi_old_values['investments_per_year'] = None
                bi_changes.append("Investments Per Year: AI-extracted")
                
            if vc_stats.get('exit_count') and not current_bi.get('exit_count'):
                updates.append("exit_count = %s")
                bi_new_values['exit_count'] = vc_stats['exit_count']
                bi_old_values['exit_count'] = None
                bi_changes.append("Exit Count: AI-extracted")
                
            if vc_stats.get('notable_exits') and not current_bi.get('notable_exits'):
                updates.append("notable_exits = %s")
                bi_new_values['notable_exits'] = vc_stats['notable_exits']
                bi_old_values['notable_exits'] = None
                bi_changes.append("Notable Exits: AI-extracted")
            
            if updates:
                # Build update query
                update_query = f"UPDATE companies SET {', '.join(updates)} WHERE id = %s"
                values = []
                
                if website_data.get('mission') and not current_bi.get('mission'):
                    values.append(website_data['mission'])
                if website_data.get('vision') and not current_bi.get('vision'):
                    values.append(website_data['vision'])
                if website_data.get('financial_highlights') and not current_bi.get('financial_highlights'):
                    values.append(psycopg2.extras.Json(website_data['financial_highlights']))
                if website_data.get('board_members') and not current_bi.get('board_members'):
                    values.append(psycopg2.extras.Json(website_data['board_members']))
                if website_data.get('top_customers') and not current_bi.get('top_customers'):
                    values.append(website_data['top_customers'])
                if website_data.get('partnerships') and not current_bi.get('partnerships'):
                    values.append(website_data['partnerships'])
                if website_data.get('target_market') and not current_bi.get('target_market'):
                    values.append(website_data['target_market'])
                
                # Add VC stats values
                if vc_stats.get('aum') and not current_bi.get('aum'):
                    values.append(vc_stats['aum'])
                if vc_stats.get('fund_size') and not current_bi.get('fund_size'):
                    values.append(vc_stats['fund_size'])
                if vc_stats.get('check_size') and not current_bi.get('check_size'):
                    values.append(vc_stats['check_size'])
                if vc_stats.get('investment_stages') and not current_bi.get('investment_stages'):
                    values.append(vc_stats['investment_stages'])
                if vc_stats.get('geographic_focus') and not current_bi.get('geographic_focus'):
                    values.append(vc_stats['geographic_focus'])
                if vc_stats.get('investments_per_year') and not current_bi.get('investments_per_year'):
                    values.append(vc_stats['investments_per_year'])
                if vc_stats.get('exit_count') and not current_bi.get('exit_count'):
                    values.append(vc_stats['exit_count'])
                if vc_stats.get('notable_exits') and not current_bi.get('notable_exits'):
                    values.append(vc_stats['notable_exits'])
                
                values.append(company_id)
                cur.execute(update_query, tuple(values))
                
                # Add to results and change log
                results.update(bi_new_values)
                new_values.update(bi_new_values)
                old_values.update(bi_old_values)
                
                # Log BI changes separately if not already logged
                if bi_changes:
                    cur.execute("""
                        INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        company_id,
                        changed_by,
                        '; '.join(bi_changes),
                        psycopg2.extras.Json(bi_old_values),
                        psycopg2.extras.Json(bi_new_values)
                    ))
        
        conn.commit()
        return jsonify({
            'message': 'Company enriched successfully',
            'results': results
        }), 200
        
    except Exception as e:
        import traceback
        logger.error(f"Error enriching company: {e}")
        logger.error(f"Traceback: {traceback.format_exc()}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/extract_portfolio', methods=['POST'])
def extract_portfolio(company_id):
    """Extract portfolio companies from VC/Angel website and news"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company details
        cur.execute("SELECT id, name, website_url, entity_type FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # Check if entity_type includes VC or Angel (entity_type is now an array)
        entity_types = company['entity_type'] if isinstance(company['entity_type'], list) else [company['entity_type']]
        if not any(et in ['VC', 'Angel'] for et in entity_types):
            return jsonify({'error': 'Portfolio extraction is only available for VCs and Angels'}), 400
        
        if not company['website_url']:
            return jsonify({'error': 'Website URL is required for portfolio extraction'}), 400
        
        changed_by = request.json.get('changed_by', 'AI Portfolio Extraction')
        portfolio_added = []
        
        # Extract from website
        portfolio_data_website = extract_portfolio_companies_from_website(company['website_url'], company['name'])
        logger.info(f"Portfolio extraction from website for {company['name']}: {len(portfolio_data_website)} companies found")
        logger.info(f"Website portfolio data: {portfolio_data_website}")
        
        # Get news articles for additional extraction
        cur.execute("SELECT title, url, summary, source FROM news_articles WHERE company_id = %s", (company_id,))
        news_articles = cur.fetchall()
        
        portfolio_data_news = []
        if news_articles and len(news_articles) > 0:
            portfolio_data_news = extract_portfolio_companies_from_news(news_articles, company['name'])
            logger.info(f"Portfolio extraction from news for {company['name']}: {len(portfolio_data_news)} companies found")
            logger.info(f"News portfolio data: {portfolio_data_news}")
        else:
            logger.info(f"No news articles found for {company['name']}")
        
        # Combine both sources - normalize strings to dicts
        all_portfolio_data = []
        for item in portfolio_data_website:
            if isinstance(item, str):
                all_portfolio_data.append({'name': item})
            else:
                all_portfolio_data.append(item)
        for item in portfolio_data_news:
            if isinstance(item, str):
                all_portfolio_data.append({'name': item})
            else:
                all_portfolio_data.append(item)
        
        logger.info(f"Total portfolio companies to process: {len(all_portfolio_data)}")
        
        if all_portfolio_data and len(all_portfolio_data) > 0:
            for portfolio_info in all_portfolio_data:
                # Check if portfolio company already exists (check both name and aliases, case-insensitive)
                cur.execute("""
                    SELECT id FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (portfolio_info.get('name'), portfolio_info.get('name')))
                existing = cur.fetchone()
                
                if existing:
                    portfolio_company_id = existing['id']
                else:
                    # Create new startup entity
                    description = portfolio_info.get('description')
                    description_source = 'Company Website' if description else None
                    cur.execute("""
                        INSERT INTO companies (name, entity_type, description, description_source, source)
                        VALUES (%s, ARRAY['Startup'], %s, %s, %s) RETURNING id
                    """, (
                        portfolio_info.get('name'),
                        description,
                        description_source,
                        f"Extracted from {company['name']} portfolio"
                    ))
                    portfolio_company_id = cur.fetchone()['id']
                
                # Link portfolio company to VC/Angel
                cur.execute("""
                    INSERT INTO vc_portfolio (vc_id, startup_id)
                    VALUES (%s, %s) ON CONFLICT DO NOTHING
                """, (company_id, portfolio_company_id))
                
                if cur.rowcount > 0:
                    portfolio_added.append(portfolio_info.get('name'))
        
        # Log the changes
        if portfolio_added:
            cur.execute("""
                INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                company_id,
                changed_by,
                f"Portfolio companies extracted: {', '.join(portfolio_added)} (Website: {len(portfolio_data_website)}, News: {len(portfolio_data_news)})",
                psycopg2.extras.Json({}),
                psycopg2.extras.Json({'portfolio_companies': portfolio_added})
            ))
        
        conn.commit()
        
        return jsonify({
            'message': 'Portfolio extraction complete',
            'portfolio_companies_added': len(portfolio_added),
            'source_breakdown': {
                'website': len(portfolio_data_website),
                'news': len(portfolio_data_news)
            }
        }), 200
        
    except Exception as e:
        logger.error(f"Error extracting portfolio: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/extract-from-url', methods=['POST'])
def extract_from_url():
    """Extract company profile from a website URL"""
    try:
        data = request.json
        url = data.get('website_url')
        company_name = data.get('name', '')
        
        if not url:
            return jsonify({'error': 'Website URL is required'}), 400
        
        # Extract information from website
        extracted_data = extract_from_website(url)
        
        if not extracted_data:
            return jsonify({'error': 'Failed to extract information from website'}), 500
        
        # Use provided name if extraction didn't find one
        if not extracted_data.get('description') and company_name:
            # Try to get description using existing extractor
            from description_extractor import get_description_from_url
            description = get_description_from_url(url, company_name, 'Startup')
            if description:
                extracted_data['description'] = description
        
        return jsonify({
            'message': 'Information extracted successfully',
            'data': extracted_data
        }), 200
        
    except Exception as e:
        logger.error(f"Error extracting from URL: {e}")
        return jsonify({'error': str(e)}), 500

@app.route('/api/extract-from-article', methods=['POST'])
def extract_from_article():
    """Extract companies from an article URL and optionally create them in database"""
    conn = None
    cur = None
    try:
        data = request.json
        article_url = data.get('article_url')
        auto_create = data.get('auto_create', False)
        changed_by = data.get('changed_by', 'Article Extraction')
        
        if not article_url:
            return jsonify({'error': 'Article URL is required'}), 400
        
        # Extract companies from article
        from company_auto_extractor import extract_companies_from_article
        extraction_result = extract_companies_from_article(article_url)
        
        if 'error' in extraction_result:
            return jsonify({'error': extraction_result['error']}), 500
        
        companies_found = extraction_result.get('companies', [])
        
        # If auto_create is enabled, create companies in database
        if auto_create and companies_found:
            conn = get_db_connection()
            cur = conn.cursor(cursor_factory=RealDictCursor)
            
            created_companies = []
            skipped_companies = []
            
            for company_data in companies_found:
                company_name = company_data.get('name')
                entity_type = company_data.get('entity_type', 'Startup')
                description = company_data.get('description')
                people = company_data.get('people', [])
                
                if not company_name:
                    continue
                
                # Check if company already exists (check both name and aliases)
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (company_name, company_name))
                existing = cur.fetchone()
                
                if existing:
                    company_id = existing['id']
                    
                    # Still extract and link people even if company exists
                    people_added = []
                    if people:
                        for person_data in people:
                            person_name = person_data.get('name')
                            # Handle both "roles" (new format) and "role" (old format) for backward compatibility
                            if 'roles' in person_data:
                                person_roles = person_data['roles'] if isinstance(person_data['roles'], list) else [person_data['roles']]
                            elif 'role' in person_data:
                                person_roles = [person_data['role']]
                            else:
                                person_roles = ['Co-Founder']
                            
                            if not is_valid_founder_name(person_name):
                                continue
                            
                            # Check if person exists (check both name and aliases, case-insensitive)
                            cur.execute("""
                                SELECT id FROM co_founders 
                                WHERE LOWER(name) = LOWER(%s) 
                                   OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                            """, (person_name, person_name))
                            existing_person = cur.fetchone()
                            
                            if existing_person:
                                person_id = existing_person['id']
                            else:
                                # Create new person
                                cur.execute("""
                                    INSERT INTO co_founders (name, source) 
                                    VALUES (%s, %s) RETURNING id
                                """, (person_name, f'Extracted from article: {article_url}'))
                                person_id = cur.fetchone()['id']
                            
                            # Check if relationship exists
                            cur.execute("""
                                SELECT roles FROM company_founders 
                                WHERE company_id = %s AND founder_id = %s
                            """, (company_id, person_id))
                            existing_relation = cur.fetchone()
                            
                            if existing_relation:
                                # Merge roles
                                existing_roles = existing_relation['roles'] or []
                                merged_roles = list(set(existing_roles + person_roles))
                                cur.execute("""
                                    UPDATE company_founders 
                                    SET roles = %s 
                                    WHERE company_id = %s AND founder_id = %s
                                """, (merged_roles, company_id, person_id))
                            else:
                                # Create new relationship
                                cur.execute("""
                                    INSERT INTO company_founders (company_id, founder_id, roles)
                                    VALUES (%s, %s, %s)
                                """, (company_id, person_id, person_roles))
                            
                            people_added.append(f"{person_name} ({', '.join(person_roles)})")
                    
                    # Log changes if people were added to existing company
                    if people_added:
                        cur.execute("""
                            INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (
                            company_id,
                            changed_by,
                            f'Added {len(people_added)} key people from article: {", ".join(people_added)}',
                            psycopg2.extras.Json({}),
                            psycopg2.extras.Json({
                                'people_added': people_added,
                                'source_article': article_url,
                                'article_context': company_data.get('role_in_article')
                            })
                        ))
                    
                    skipped_companies.append({
                        'name': company_name,
                        'id': existing['id'],
                        'reason': 'Already exists',
                        'people_added': people_added
                    })
                    continue
                
                # Create new company
                # Ensure entity_type is an array
                entity_type_array = [entity_type] if isinstance(entity_type, str) else entity_type
                
                # Extract comprehensive business intelligence fields
                mission = company_data.get('mission')
                vision = company_data.get('vision')
                financial_highlights = company_data.get('financial_highlights')
                board_members = company_data.get('board_members')
                top_customers = company_data.get('top_customers')
                partnerships = company_data.get('partnerships')
                target_market = company_data.get('target_market')
                
                # Extract VC-specific statistics
                vc_stats = company_data.get('vc_stats', {}) if company_data.get('vc_stats') else {}
                aum = vc_stats.get('aum')
                fund_size = vc_stats.get('fund_size')
                check_size = vc_stats.get('check_size')
                investment_stages = vc_stats.get('investment_stages')
                geographic_focus = vc_stats.get('geographic_focus')
                investments_per_year = vc_stats.get('investments_per_year')
                exit_count = vc_stats.get('exit_count')
                notable_exits = vc_stats.get('notable_exits')
                
                cur.execute("""
                    INSERT INTO companies (
                        name, entity_type, description, description_source, source_article_url,
                        mission, vision, financial_highlights, board_members, top_customers,
                        partnerships, target_market, aum, fund_size, check_size, investment_stages,
                        geographic_focus, investments_per_year, exit_count, notable_exits
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    RETURNING id, name, entity_type
                """, (
                    company_name, entity_type_array, description, 'Article Extraction', article_url,
                    mission, vision, 
                    psycopg2.extras.Json(financial_highlights) if financial_highlights else None,
                    psycopg2.extras.Json(board_members) if board_members else None,
                    top_customers, partnerships, target_market,
                    aum, fund_size, check_size, investment_stages, geographic_focus,
                    investments_per_year, exit_count, notable_exits
                ))
                
                new_company = cur.fetchone()
                company_id = new_company['id']
                
                # Extract and link people to the new company
                people_added = []
                if people:
                    for person_data in people:
                        person_name = person_data.get('name')
                        # Handle both "roles" (new format) and "role" (old format) for backward compatibility
                        if 'roles' in person_data:
                            person_roles = person_data['roles'] if isinstance(person_data['roles'], list) else [person_data['roles']]
                        elif 'role' in person_data:
                            person_roles = [person_data['role']]
                        else:
                            person_roles = ['Co-Founder']
                        
                        if not is_valid_founder_name(person_name):
                            continue
                        
                        # Check if person exists (check both name and aliases, case-insensitive)
                        cur.execute("""
                            SELECT id FROM co_founders 
                            WHERE LOWER(name) = LOWER(%s) 
                               OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                        """, (person_name, person_name))
                        existing_person = cur.fetchone()
                        
                        if existing_person:
                            person_id = existing_person['id']
                        else:
                            # Create new person
                            cur.execute("""
                                INSERT INTO co_founders (name, source) 
                                VALUES (%s, %s) RETURNING id
                            """, (person_name, f'Extracted from article: {article_url}'))
                            person_id = cur.fetchone()['id']
                        
                        # Create relationship
                        cur.execute("""
                            INSERT INTO company_founders (company_id, founder_id, roles)
                            VALUES (%s, %s, %s)
                        """, (company_id, person_id, person_roles))
                        
                        people_added.append(f"{person_name} ({', '.join(person_roles)})")
                
                # Log the creation with article citation
                cur.execute("""
                    INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    new_company['id'],
                    changed_by,
                    f'Company created from article extraction',
                    psycopg2.extras.Json({}),
                    psycopg2.extras.Json({
                        'name': company_name,
                        'entity_type': entity_type,
                        'description': description,
                        'description_source': 'Article Extraction',
                        'source_article': article_url,
                        'role_in_article': company_data.get('role_in_article'),
                        'people_extracted': people_added
                    })
                ))
                
                created_companies.append({
                    'id': new_company['id'],
                    'name': new_company['name'],
                    'entity_type': new_company['entity_type'],
                    'role_in_article': company_data.get('role_in_article'),
                    'people_added': people_added
                })
            
            # Process acquisition/investment/partnership relationships
            # Support both old "acquisitions" format and new "relationships" format
            relationships = extraction_result.get('relationships', extraction_result.get('acquisitions', []))
            relationships_created = []
            
            for rel in relationships:
                # Handle both old format (acquirer/acquired) and new format (company_a/company_b)
                company_a_name = rel.get('company_a', rel.get('acquirer'))
                company_b_name = rel.get('company_b', rel.get('acquired'))
                relationship_type = rel.get('relationship_type', 'acquisition')
                description = rel.get('description', '')
                
                if not company_a_name or not company_b_name:
                    continue
                
                # For partnerships, we only create vc_portfolio records for investment/acquisition
                # Partnerships are tracked in change_logs but not in vc_portfolio table
                should_create_portfolio = relationship_type in ['investment', 'acquisition']
                
                # Find company A (check both name and aliases)
                cur.execute("""
                    SELECT id, name, entity_type FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(alias) FROM unnest(aliases) AS alias)
                """, (company_a_name, company_a_name))
                company_a = cur.fetchone()
                
                # Find company B (check both name and aliases)
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(alias) FROM unnest(aliases) AS alias)
                """, (company_b_name, company_b_name))
                company_b = cur.fetchone()
                
                if company_a and company_b:
                    if should_create_portfolio:
                        # Check if relationship already exists
                        cur.execute("""
                            SELECT id FROM vc_portfolio 
                            WHERE vc_id = %s AND startup_id = %s
                        """, (company_a['id'], company_b['id']))
                        
                        if not cur.fetchone():
                            # Create portfolio relationship
                            cur.execute("""
                                INSERT INTO vc_portfolio (vc_id, startup_id)
                                VALUES (%s, %s)
                            """, (company_a['id'], company_b['id']))
                            
                            # Log the relationship creation
                            cur.execute("""
                                INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                                VALUES (%s, %s, %s, %s, %s)
                            """, (
                                company_a['id'],
                                changed_by,
                                f'{relationship_type.capitalize()} relationship created from article',
                                psycopg2.extras.Json({}),
                                psycopg2.extras.Json({
                                    'relationship_type': relationship_type,
                                    'company_a': company_a_name,
                                    'company_b': company_b_name,
                                    'description': description,
                                    'source_article': article_url
                                })
                            ))
                            
                            relationships_created.append({
                                'company_a': company_a_name,
                                'company_b': company_b_name,
                                'type': relationship_type
                            })
                    else:
                        # For partnerships, just log it without creating portfolio relationship
                        cur.execute("""
                            INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (
                            company_a['id'],
                            changed_by,
                            f'Partnership relationship detected from article',
                            psycopg2.extras.Json({}),
                            psycopg2.extras.Json({
                                'relationship_type': 'partnership',
                                'partner_a': company_a_name,
                                'partner_b': company_b_name,
                                'description': description,
                                'source_article': article_url
                            })
                        ))
                        
                        relationships_created.append({
                            'company_a': company_a_name,
                            'company_b': company_b_name,
                            'type': 'partnership'
                        })
            
            # VALIDATION LAYER: Ensure people are linked to primary company
            primary_company = extraction_result.get('primary_company', {})
            primary_company_id = primary_company.get('id')
            primary_company_name = primary_company.get('name')
            primary_confidence = primary_company.get('confidence', 0.0)
            
            if primary_company_id and primary_confidence > 0.9:
                print(f"🛡️ VALIDATION: Ensuring all people are linked to primary company: {primary_company_name} (ID: {primary_company_id})")
                
                # Collect all unique people extracted from the article
                all_people = set()
                for company_data in companies_found:
                    for person_data in company_data.get('people', []):
                        person_name = person_data.get('name')
                        if person_name and is_valid_founder_name(person_name):
                            all_people.add(person_name)
                
                # Ensure each person is linked to the primary company
                people_auto_linked = []
                for person_name in all_people:
                    # Find person ID
                    cur.execute("""
                        SELECT id FROM co_founders 
                        WHERE LOWER(name) = LOWER(%s) 
                           OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                    """, (person_name, person_name))
                    person = cur.fetchone()
                    
                    if person:
                        person_id = person['id']
                        
                        # Check if already linked to primary company
                        cur.execute("""
                            SELECT roles FROM company_founders 
                            WHERE company_id = %s AND founder_id = %s
                        """, (primary_company_id, person_id))
                        existing_link = cur.fetchone()
                        
                        if not existing_link:
                            # Auto-link to primary company with default role
                            cur.execute("""
                                INSERT INTO company_founders (company_id, founder_id, roles)
                                VALUES (%s, %s, %s)
                            """, (primary_company_id, person_id, ['Partner']))
                            
                            people_auto_linked.append(person_name)
                            print(f"✓ Auto-linked {person_name} to primary company {primary_company_name}")
                
                # Log auto-linking if any occurred
                if people_auto_linked:
                    cur.execute("""
                        INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        primary_company_id,
                        'Auto-Validation',
                        f'Auto-linked {len(people_auto_linked)} people to primary company from article',
                        psycopg2.extras.Json({}),
                        psycopg2.extras.Json({
                            'people_auto_linked': people_auto_linked,
                            'source_article': article_url,
                            'primary_company': primary_company_name,
                            'validation_confidence': primary_confidence
                        })
                    ))
                    print(f"🛡️ VALIDATION COMPLETE: Auto-linked {len(people_auto_linked)} people to {primary_company_name}")
            
            # Save extraction sources for all companies (created and skipped)
            article_title = extraction_result.get('article_title', article_url.split('/')[-1] if article_url else 'Article')
            for company in created_companies:
                save_extraction_source(cur, company['id'], article_url, article_title, 'article_url', changed_by)
            for company in skipped_companies:
                if 'id' in company:
                    save_extraction_source(cur, company['id'], article_url, article_title, 'article_url', changed_by)
            
            conn.commit()
            
            return jsonify({
                'message': 'Article processed successfully',
                'total_found': len(companies_found),
                'created': len(created_companies),
                'skipped': len(skipped_companies),
                'relationships_created': len(relationships_created),
                'companies_found': companies_found,
                'created_companies': created_companies,
                'skipped_companies': skipped_companies,
                'acquisition_relationships': relationships_created,
                'article_url': article_url
            }), 200
        else:
            # Just return extracted data without creating companies
            acquisitions = extraction_result.get('acquisitions', [])
            return jsonify({
                'message': 'Companies extracted successfully',
                'total_found': len(companies_found),
                'companies': companies_found,
                'acquisitions': acquisitions,
                'article_url': article_url
            }), 200
        
    except Exception as e:
        logger.error(f"Error extracting from article: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/extract-from-text', methods=['POST'])
def extract_from_text():
    """Extract companies from pasted article text (for when URLs are blocked)"""
    conn = None
    cur = None
    try:
        data = request.json
        article_text = data.get('article_text')
        auto_create = data.get('auto_create', False)
        changed_by = data.get('changed_by', 'Text Extraction')
        
        if not article_text:
            return jsonify({'error': 'Article text is required'}), 400
        
        # STAGE 0: Extract document authors
        from openai import OpenAI
        import json
        import os
        
        client = OpenAI(api_key=os.environ.get('OPENAI_API_KEY'))
        
        logger.info("Stage 0: Extracting document authors from text...")
        author_response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "You extract document authors (creators), not people mentioned in content. Look for 'About the Authors' or author bio sections. Respond with JSON only."},
                {"role": "user", "content": f"""Find the AUTHORS who CREATED/WROTE this document.

Look for sections titled "About the Authors", "Authors", "Written by", or author bio sections.
IMPORTANT: Do NOT extract executives or people mentioned in the body content - ONLY the document authors.

Return JSON:
{{"authors": [{{"name": "Full Name", "affiliation": "Company/Organization", "title": "Job title"}}]}}

If no authors section exists, return empty array.

=== TEXT ===
{article_text}"""}
            ],
            temperature=0,
            max_tokens=2000,
            response_format={"type": "json_object"}
        )
        
        author_data = json.loads(author_response.choices[0].message.content)
        document_authors = author_data.get('authors', [])
        logger.info(f"Stage 0 complete. Found {len(document_authors)} document authors: {[a.get('name') for a in document_authors]}")
        
        # STAGE 1: Extract companies using OpenAI
        from company_auto_extractor import extract_companies_with_ai
        extraction_result = extract_companies_with_ai(article_text, source_url='pasted_text')
        
        if 'error' in extraction_result:
            return jsonify({'error': extraction_result['error']}), 500
        
        companies_found = extraction_result.get('companies', [])
        
        # Add authors to people extraction - USE THEIR ACTUAL TITLES
        people_found = extraction_result.get('people', [])
        for author in document_authors:
            # Use their actual job title, not generic "Author"
            actual_title = author.get('title', 'Author')
            author_person = {
                'name': author.get('name'),
                'roles': [actual_title] if actual_title else ['Author'],
                'company': author.get('affiliation'),
                'affiliation': author.get('affiliation')
            }
            people_found.insert(0, author_person)
        
        logger.info(f"Total people after merging authors: {len(people_found)} (including {len(document_authors)} document authors)")
        
        # If auto_create is enabled, create companies in database
        if auto_create and companies_found:
            conn = get_db_connection()
            cur = conn.cursor(cursor_factory=RealDictCursor)
            
            created_companies = []
            skipped_companies = []
            
            for company_data in companies_found:
                company_name = company_data.get('name')
                entity_type = company_data.get('entity_type', 'Startup')
                description = company_data.get('description')
                people = company_data.get('people', [])
                
                if not company_name:
                    continue
                
                # Check if company already exists (check both name and aliases)
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (company_name, company_name))
                existing = cur.fetchone()
                
                if existing:
                    skipped_companies.append({'name': company_name, 'reason': 'Already exists'})
                    continue
                
                # Create new company
                # Extract comprehensive business intelligence fields
                mission = company_data.get('mission')
                vision = company_data.get('vision')
                financial_highlights = company_data.get('financial_highlights')
                board_members = company_data.get('board_members')
                top_customers = company_data.get('top_customers')
                partnerships = company_data.get('partnerships')
                target_market = company_data.get('target_market')
                
                # Extract VC-specific statistics
                vc_stats = company_data.get('vc_stats', {}) if company_data.get('vc_stats') else {}
                aum = vc_stats.get('aum')
                fund_size = vc_stats.get('fund_size')
                check_size = vc_stats.get('check_size')
                investment_stages = vc_stats.get('investment_stages')
                geographic_focus = vc_stats.get('geographic_focus')
                investments_per_year = vc_stats.get('investments_per_year')
                exit_count = vc_stats.get('exit_count')
                notable_exits = vc_stats.get('notable_exits')
                
                cur.execute("""
                    INSERT INTO companies (
                        name, entity_type, description, description_source,
                        mission, vision, financial_highlights, board_members, top_customers,
                        partnerships, target_market, aum, fund_size, check_size, investment_stages,
                        geographic_focus, investments_per_year, exit_count, notable_exits
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, name, entity_type
                """, (
                    company_name,
                    [entity_type] if isinstance(entity_type, str) else entity_type,
                    description,
                    'Text Extraction',
                    mission, vision,
                    psycopg2.extras.Json(financial_highlights) if financial_highlights else None,
                    psycopg2.extras.Json(board_members) if board_members else None,
                    top_customers, partnerships, target_market,
                    aum, fund_size, check_size, investment_stages, geographic_focus,
                    investments_per_year, exit_count, notable_exits
                ))
                new_company = cur.fetchone()
                company_id = new_company['id']
                
                # Extract and link people
                people_added = []
                if people:
                    for person_data in people:
                        person_name = person_data.get('name')
                        # Handle both "roles" and "role" formats
                        if 'roles' in person_data:
                            person_roles = person_data['roles'] if isinstance(person_data['roles'], list) else [person_data['roles']]
                        elif 'role' in person_data:
                            person_roles = [person_data['role']]
                        else:
                            person_roles = ['Co-Founder']
                        
                        if not is_valid_founder_name(person_name):
                            continue
                        
                        # Check if person exists
                        cur.execute("""
                            SELECT id FROM co_founders 
                            WHERE LOWER(name) = LOWER(%s) 
                               OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                        """, (person_name, person_name))
                        existing_person = cur.fetchone()
                        
                        if existing_person:
                            person_id = existing_person['id']
                        else:
                            # Create new person
                            cur.execute("""
                                INSERT INTO co_founders (name, source) 
                                VALUES (%s, %s) RETURNING id
                            """, (person_name, 'Text Extraction'))
                            person_id = cur.fetchone()['id']
                        
                        # Create relationship
                        cur.execute("""
                            INSERT INTO company_founders (company_id, founder_id, roles)
                            VALUES (%s, %s, %s)
                        """, (company_id, person_id, person_roles))
                        
                        people_added.append(f"{person_name} ({', '.join(person_roles)})")
                
                # Log the creation
                cur.execute("""
                    INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    new_company['id'],
                    changed_by,
                    f'Company created from text extraction',
                    psycopg2.extras.Json({}),
                    psycopg2.extras.Json({
                        'name': company_name,
                        'entity_type': entity_type,
                        'description': description,
                        'description_source': 'Text Extraction',
                        'role_in_article': company_data.get('role_in_article'),
                        'people_extracted': people_added
                    })
                ))
                
                created_companies.append({
                    'id': new_company['id'],
                    'name': new_company['name'],
                    'entity_type': new_company['entity_type'],
                    'role_in_article': company_data.get('role_in_article'),
                    'people_added': people_added
                })
            
            # Process acquisition/investment relationships
            acquisitions = extraction_result.get('acquisitions', [])
            relationships_created = []
            
            for acq in acquisitions:
                acquirer_name = acq.get('acquirer')
                acquired_name = acq.get('acquired')
                relationship_type = acq.get('relationship_type', 'acquisition')
                
                if not acquirer_name or not acquired_name:
                    continue
                
                # Find companies
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (acquirer_name, acquirer_name))
                acquirer = cur.fetchone()
                
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (acquired_name, acquired_name))
                acquired = cur.fetchone()
                
                if acquirer and acquired:
                    # Check if relationship already exists
                    cur.execute("""
                        SELECT id FROM vc_portfolio 
                        WHERE vc_id = %s AND startup_id = %s
                    """, (acquirer['id'], acquired['id']))
                    
                    if not cur.fetchone():
                        # Create portfolio relationship
                        cur.execute("""
                            INSERT INTO vc_portfolio (vc_id, startup_id)
                            VALUES (%s, %s)
                        """, (acquirer['id'], acquired['id']))
                        
                        # Log the relationship creation
                        cur.execute("""
                            INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (
                            acquirer['id'],
                            changed_by,
                            f'{relationship_type.capitalize()} relationship created from text',
                            psycopg2.extras.Json({}),
                            psycopg2.extras.Json({
                                'relationship_type': relationship_type,
                                'acquirer': acquirer_name,
                                'acquired': acquired_name,
                                'source': 'Text Extraction'
                            })
                        ))
                        
                        relationships_created.append({
                            'acquirer': acquirer_name,
                            'acquired': acquired_name,
                            'type': relationship_type
                        })
            
            # Save extraction sources for all companies (created and skipped)
            # Extract title from the extraction result (AI can infer it) or use first line as fallback
            text_title = extraction_result.get('article_title', article_text.split('\n')[0][:100] if article_text else 'Pasted Text')
            for company in created_companies:
                save_extraction_source(cur, company['id'], 'pasted_text', text_title, 'pasted_text', changed_by)
            for company in skipped_companies:
                if 'id' in company:
                    save_extraction_source(cur, company['id'], 'pasted_text', text_title, 'pasted_text', changed_by)
            
            conn.commit()
            
            # Format authors with affiliations for response
            authors_with_affiliations = []
            for author in document_authors:
                authors_with_affiliations.append({
                    'name': author.get('name'),
                    'affiliation': author.get('affiliation'),
                    'roles': [author.get('title', 'Author')] if author.get('title') else ['Author']
                })
            
            return jsonify({
                'message': 'Text processed successfully',
                'total_found': len(companies_found),
                'created': len(created_companies),
                'skipped': len(skipped_companies),
                'relationships_created': len(relationships_created),
                'people_found': len(people_found),
                'authors_processed': len(authors_with_affiliations),
                'companies_found': companies_found,
                'created_companies': created_companies,
                'skipped_companies': skipped_companies,
                'acquisition_relationships': relationships_created,
                'authors': authors_with_affiliations
            }), 200
        else:
            # Just return extracted data without creating companies
            acquisitions = extraction_result.get('acquisitions', [])
            
            # Format authors for preview
            authors_preview = []
            for author in document_authors:
                authors_preview.append({
                    'name': author.get('name'),
                    'affiliation': author.get('affiliation'),
                    'roles': [author.get('title', 'Author')] if author.get('title') else ['Author']
                })
            
            return jsonify({
                'message': 'Companies extracted successfully',
                'total_found': len(companies_found),
                'companies': companies_found,
                'people': people_found,
                'acquisitions': acquisitions,
                'authors': authors_preview
            }), 200
        
    except Exception as e:
        logger.error(f"Error extracting from text: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/extract-from-screenshot', methods=['POST'])
def extract_from_screenshot():
    """Extract companies from screenshot using OCR and Vision API"""
    conn = None
    cur = None
    try:
        data = request.json
        screenshot_data = data.get('screenshot_data')
        auto_create = data.get('auto_create', False)
        changed_by = data.get('changed_by', 'Screenshot Extraction')
        
        if not screenshot_data:
            return jsonify({'error': 'Screenshot data is required'}), 400
        
        # Extract base64 image data (remove data:image/png;base64, prefix if present)
        if 'base64,' in screenshot_data:
            screenshot_base64 = screenshot_data.split('base64,')[1]
        else:
            screenshot_base64 = screenshot_data
        
        # Use OpenAI Vision API to extract text from screenshot
        from openai import OpenAI
        import os
        
        client = OpenAI(api_key=os.environ.get('OPENAI_API_KEY'))
        
        logger.info("Extracting text from screenshot using Vision API...")
        
        vision_response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {
                    "role": "user",
                    "content": [
                        {
                            "type": "text",
                            "text": """Extract all text content from this screenshot. Focus on:
- Article headlines and titles
- Company names and descriptions
- People names and their roles/titles
- Any business-related information
- Funding details, valuations, locations

Return the extracted text in a clear, organized format preserving the structure of the content."""
                        },
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/png;base64,{screenshot_base64}"
                            }
                        }
                    ]
                }
            ],
            temperature=0.2,
            max_tokens=2000
        )
        
        extracted_text = vision_response.choices[0].message.content
        logger.info(f"Extracted text from screenshot: {extracted_text[:200]}...")
        
        # Use unified author + company extraction (same as PDF)
        from openai import OpenAI
        import json
        
        client = OpenAI(api_key=os.environ.get('OPENAI_API_KEY'))
        
        # STAGE 0: Extract document authors
        logger.info("Stage 0: Extracting document authors from screenshot...")
        author_response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "You extract document authors (creators), not people mentioned in content. Look for 'About the Authors' or author bio sections. Respond with JSON only."},
                {"role": "user", "content": f"""Find the AUTHORS who CREATED/WROTE this document.

Look for sections titled "About the Authors", "Authors", "Written by", or author bio sections.
IMPORTANT: Do NOT extract executives or people mentioned in the body content - ONLY the document authors.

Return JSON:
{{"authors": [{{"name": "Full Name", "affiliation": "Company/Organization", "title": "Job title"}}]}}

If no authors section exists, return empty array.

=== TEXT ===
{extracted_text}"""}
            ],
            temperature=0,
            max_tokens=2000,
            response_format={"type": "json_object"}
        )
        
        author_data = json.loads(author_response.choices[0].message.content)
        document_authors = author_data.get('authors', [])
        logger.info(f"Stage 0 complete. Found {len(document_authors)} document authors: {[a.get('name') for a in document_authors]}")
        
        # Now extract companies using the existing AI function
        from company_auto_extractor import extract_companies_with_ai
        extraction_result = extract_companies_with_ai(extracted_text, source_url='screenshot_ocr')
        
        if 'error' in extraction_result:
            return jsonify({'error': extraction_result['error']}), 500
        
        companies_found = extraction_result.get('companies', [])
        
        # Add authors to people extraction - USE THEIR ACTUAL TITLES
        people_found = extraction_result.get('people', [])
        for author in document_authors:
            # Use their actual job title, not generic "Author"
            actual_title = author.get('title', 'Author')
            author_person = {
                'name': author.get('name'),
                'roles': [actual_title] if actual_title else ['Author'],
                'company': author.get('affiliation'),
                'affiliation': author.get('affiliation')
            }
            people_found.insert(0, author_person)
        
        logger.info(f"Total people after merging authors: {len(people_found)} (including {len(document_authors)} document authors)")
        
        # If auto_create is enabled, create companies in database
        if auto_create and companies_found:
            conn = get_db_connection()
            cur = conn.cursor(cursor_factory=RealDictCursor)
            
            created_companies = []
            skipped_companies = []
            
            for company_data in companies_found:
                company_name = company_data.get('name')
                entity_type = company_data.get('entity_type', 'Startup')
                description = company_data.get('description')
                people = company_data.get('people', [])
                
                if not company_name:
                    continue
                
                # Check if company already exists (check both name and aliases)
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (company_name, company_name))
                existing = cur.fetchone()
                
                if existing:
                    skipped_companies.append({'name': company_name, 'reason': 'Already exists'})
                    continue
                
                # Create new company
                # Extract comprehensive business intelligence fields
                mission = company_data.get('mission')
                vision = company_data.get('vision')
                financial_highlights = company_data.get('financial_highlights')
                board_members = company_data.get('board_members')
                top_customers = company_data.get('top_customers')
                partnerships = company_data.get('partnerships')
                target_market = company_data.get('target_market')
                
                # Extract VC-specific statistics
                vc_stats = company_data.get('vc_stats', {}) if company_data.get('vc_stats') else {}
                aum = vc_stats.get('aum')
                fund_size = vc_stats.get('fund_size')
                check_size = vc_stats.get('check_size')
                investment_stages = vc_stats.get('investment_stages')
                geographic_focus = vc_stats.get('geographic_focus')
                investments_per_year = vc_stats.get('investments_per_year')
                exit_count = vc_stats.get('exit_count')
                notable_exits = vc_stats.get('notable_exits')
                
                cur.execute("""
                    INSERT INTO companies (
                        name, entity_type, description, description_source,
                        mission, vision, financial_highlights, board_members, top_customers,
                        partnerships, target_market, aum, fund_size, check_size, investment_stages,
                        geographic_focus, investments_per_year, exit_count, notable_exits
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id, name, entity_type
                """, (
                    company_name,
                    [entity_type] if isinstance(entity_type, str) else entity_type,
                    description,
                    'Screenshot Extraction',
                    mission, vision,
                    psycopg2.extras.Json(financial_highlights) if financial_highlights else None,
                    psycopg2.extras.Json(board_members) if board_members else None,
                    top_customers, partnerships, target_market,
                    aum, fund_size, check_size, investment_stages, geographic_focus,
                    investments_per_year, exit_count, notable_exits
                ))
                new_company = cur.fetchone()
                company_id = new_company['id']
                
                # Extract and link people
                people_added = []
                if people:
                    for person_data in people:
                        person_name = person_data.get('name')
                        # Handle both "roles" and "role" formats
                        if 'roles' in person_data:
                            person_roles = person_data['roles'] if isinstance(person_data['roles'], list) else [person_data['roles']]
                        elif 'role' in person_data:
                            person_roles = [person_data['role']]
                        else:
                            person_roles = ['Co-Founder']
                        
                        if not is_valid_founder_name(person_name):
                            continue
                        
                        # Check if person exists
                        cur.execute("""
                            SELECT id FROM co_founders 
                            WHERE LOWER(name) = LOWER(%s) 
                               OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                        """, (person_name, person_name))
                        existing_person = cur.fetchone()
                        
                        if existing_person:
                            person_id = existing_person['id']
                        else:
                            # Create new person
                            cur.execute("""
                                INSERT INTO co_founders (name, source) 
                                VALUES (%s, %s) RETURNING id
                            """, (person_name, 'Screenshot Extraction'))
                            person_id = cur.fetchone()['id']
                        
                        # Create relationship
                        cur.execute("""
                            INSERT INTO company_founders (company_id, founder_id, roles)
                            VALUES (%s, %s, %s)
                        """, (company_id, person_id, person_roles))
                        
                        people_added.append(f"{person_name} ({', '.join(person_roles)})")
                
                # Log the creation with full screenshot for audit
                cur.execute("""
                    INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    new_company['id'],
                    changed_by,
                    f'Company created from screenshot extraction',
                    psycopg2.extras.Json({}),
                    psycopg2.extras.Json({
                        'name': company_name,
                        'entity_type': entity_type,
                        'description': description,
                        'description_source': 'Screenshot Extraction',
                        'role_in_article': company_data.get('role_in_article'),
                        'people_extracted': people_added,
                        'extracted_text_preview': extracted_text[:500],
                        'screenshot_base64': screenshot_base64,  # Store full screenshot for audit
                        'screenshot_format': 'png'
                    })
                ))
                
                created_companies.append({
                    'id': new_company['id'],
                    'name': new_company['name'],
                    'entity_type': new_company['entity_type'],
                    'role_in_article': company_data.get('role_in_article'),
                    'people_added': people_added
                })
            
            # Process ALL people and create their affiliated institutions if needed (including authors)
            authors_processed = []
            for person_data in people_found:
                person_name = person_data.get('name')
                person_affiliation = person_data.get('company') or person_data.get('affiliation')
                person_roles = person_data.get('roles', ['Team Member'])
                
                if isinstance(person_roles, str):
                    person_roles = [person_roles]
                
                if not is_valid_founder_name(person_name) or not person_affiliation:
                    continue
                
                # Check if affiliated institution exists
                cur.execute("""
                    SELECT id, name, entity_type FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (person_affiliation, person_affiliation))
                affiliated_company = cur.fetchone()
                
                if not affiliated_company:
                    # Create the affiliated institution
                    affiliation_lower = person_affiliation.lower()
                    if any(keyword in affiliation_lower for keyword in ['capital', 'ventures', 'partners', 'vc', 'fund']):
                        entity_type = 'VC'
                    elif any(keyword in affiliation_lower for keyword in ['consulting', 'bcg', 'mckinsey']):
                        entity_type = 'Ecosystem Builder'
                    elif any(keyword in affiliation_lower for keyword in ['university', 'college', 'institute']):
                        entity_type = 'University'
                    else:
                        entity_type = 'Startup'
                    
                    cur.execute("""
                        INSERT INTO companies (name, entity_type, description_source)
                        VALUES (%s, %s, %s) RETURNING id, name
                    """, (person_affiliation, [entity_type], 'Screenshot Extraction - Author Affiliation'))
                    affiliated_company = cur.fetchone()
                    
                    # Log the institution creation
                    cur.execute("""
                        INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        affiliated_company['id'],
                        changed_by,
                        f'Institution created from author affiliation in screenshot',
                        psycopg2.extras.Json({}),
                        psycopg2.extras.Json({
                            'name': person_affiliation,
                            'entity_type': entity_type,
                            'created_for_author': person_name
                        })
                    ))
                
                # Link the person to their affiliation
                cur.execute("""
                    SELECT id FROM co_founders 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (person_name, person_name))
                existing_person = cur.fetchone()
                
                if existing_person:
                    person_id = existing_person['id']
                else:
                    cur.execute("""
                        INSERT INTO co_founders (name, source) 
                        VALUES (%s, %s) RETURNING id
                    """, (person_name, 'Screenshot Extraction'))
                    person_id = cur.fetchone()['id']
                
                # Create relationship to affiliated institution - ADD roles as separate tags
                cur.execute("""
                    INSERT INTO company_founders (company_id, founder_id, roles)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (company_id, founder_id) 
                    DO UPDATE SET roles = (
                        SELECT ARRAY(
                            SELECT DISTINCT unnest(company_founders.roles || EXCLUDED.roles)
                        )
                    )
                """, (affiliated_company['id'], person_id, person_roles))
                
                authors_processed.append({
                    'name': person_name,
                    'affiliation': person_affiliation,
                    'roles': person_roles
                })
            
            logger.info(f"Processed {len(authors_processed)} authors with affiliations from screenshot")
            
            # Process acquisition/investment relationships
            acquisitions = extraction_result.get('acquisitions', [])
            relationships_created = []
            
            for acq in acquisitions:
                acquirer_name = acq.get('acquirer')
                acquired_name = acq.get('acquired')
                relationship_type = acq.get('relationship_type', 'acquisition')
                
                if not acquirer_name or not acquired_name:
                    continue
                
                # Find companies
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (acquirer_name, acquirer_name))
                acquirer = cur.fetchone()
                
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (acquired_name, acquired_name))
                acquired = cur.fetchone()
                
                if acquirer and acquired:
                    # Check if relationship already exists
                    cur.execute("""
                        SELECT id FROM vc_portfolio 
                        WHERE vc_id = %s AND startup_id = %s
                    """, (acquirer['id'], acquired['id']))
                    
                    if not cur.fetchone():
                        # Create portfolio relationship
                        cur.execute("""
                            INSERT INTO vc_portfolio (vc_id, startup_id)
                            VALUES (%s, %s)
                        """, (acquirer['id'], acquired['id']))
                        
                        # Log the relationship creation
                        cur.execute("""
                            INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                            VALUES (%s, %s, %s, %s, %s)
                        """, (
                            acquirer['id'],
                            changed_by,
                            f'{relationship_type.capitalize()} relationship created from screenshot',
                            psycopg2.extras.Json({}),
                            psycopg2.extras.Json({
                                'relationship_type': relationship_type,
                                'acquirer': acquirer_name,
                                'acquired': acquired_name,
                                'source': 'Screenshot Extraction'
                            })
                        ))
                        
                        relationships_created.append({
                            'acquirer': acquirer_name,
                            'acquired': acquired_name,
                            'type': relationship_type
                        })
            
            # Save extraction sources for all companies (created and skipped)
            # Extract title from the extraction result (AI can infer it) or use first line as fallback
            screenshot_title = extraction_result.get('article_title', extracted_text.split('\n')[0][:100] if extracted_text else 'Screenshot OCR')
            for company in created_companies:
                save_extraction_source(cur, company['id'], 'screenshot', screenshot_title, 'screenshot', changed_by)
            for company in skipped_companies:
                if 'id' in company:
                    save_extraction_source(cur, company['id'], 'screenshot', screenshot_title, 'screenshot', changed_by)
            
            conn.commit()
            
            return jsonify({
                'message': 'Screenshot processed successfully',
                'total_found': len(companies_found),
                'created': len(created_companies),
                'skipped': len(skipped_companies),
                'relationships_created': len(relationships_created),
                'people_found': len(people_found),
                'authors_processed': len(authors_processed),
                'companies_found': companies_found,
                'created_companies': created_companies,
                'skipped_companies': skipped_companies,
                'acquisition_relationships': relationships_created,
                'authors': authors_processed,
                'extracted_text_preview': extracted_text[:500]
            }), 200
        else:
            # Just return extracted data without creating companies
            acquisitions = extraction_result.get('acquisitions', [])
            
            # Format authors for preview
            authors_preview = []
            for author in document_authors:
                authors_preview.append({
                    'name': author.get('name'),
                    'affiliation': author.get('affiliation'),
                    'roles': [author.get('title', 'Author')] if author.get('title') else ['Author']
                })
            
            return jsonify({
                'message': 'Companies extracted successfully',
                'total_found': len(companies_found),
                'companies': companies_found,
                'people': people_found,
                'acquisitions': acquisitions,
                'authors': authors_preview,
                'extracted_text_preview': extracted_text[:500]
            }), 200
        
    except Exception as e:
        logger.error(f"Error extracting from screenshot: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/extract-from-pdf', methods=['POST'])
def extract_from_pdf():
    """Extract comprehensive business intelligence from PDF using Vision API"""
    conn = None
    cur = None
    try:
        data = request.json
        pdf_data = data.get('pdf_data')
        auto_create = data.get('auto_create', False)
        changed_by = data.get('changed_by', 'PDF Extraction')
        
        if not pdf_data:
            return jsonify({'error': 'PDF data is required'}), 400
        
        # Extract base64 PDF data
        if 'base64,' in pdf_data:
            pdf_base64 = pdf_data.split('base64,')[1]
        else:
            pdf_base64 = pdf_data
        
        import base64
        import io
        from PyPDF2 import PdfReader
        from openai import OpenAI
        import os
        
        client = OpenAI(api_key=os.environ.get('OPENAI_API_KEY'))
        
        logger.info("Extracting text from PDF...")
        
        # Decode PDF
        pdf_bytes = base64.b64decode(pdf_base64)
        
        # Extract text from PDF using PyPDF2
        pdf_file = io.BytesIO(pdf_bytes)
        pdf_reader = PdfReader(pdf_file)
        
        # Extract text from all pages (limit to first 20 pages)
        pdf_text = ""
        page_count = min(len(pdf_reader.pages), 20)
        logger.info(f"Extracting text from {page_count} page(s)")
        
        for i, page in enumerate(pdf_reader.pages[:page_count]):
            page_text = page.extract_text()
            if page_text.strip():
                pdf_text += f"\n\n--- Page {i+1} ---\n{page_text}"
        
        if not pdf_text.strip():
            return jsonify({'error': 'No text could be extracted from PDF. The PDF might be image-based or protected.'}), 400
        
        logger.info(f"Extracted {len(pdf_text)} characters from PDF. Analyzing with AI...")
        
        # Debug: Check if "About the Authors" exists in extracted text
        if "about the author" in pdf_text.lower():
            logger.info("DEBUG: Found 'About the Authors' section in PDF text")
        else:
            logger.warning("DEBUG: 'About the Authors' section NOT FOUND in extracted text")
            # Log a sample of the end of the PDF (where authors usually are)
            logger.info(f"DEBUG: Last 500 chars of PDF: {pdf_text[-500:]}")
        
        import json
        import re
        
        # Comprehensive extraction prompt - now explicitly listing company extraction priority
        extraction_prompt = """Analyze this PDF document and extract ALL business intelligence with citations to specific sections/pages.

CRITICAL INSTRUCTIONS FOR COMPANY EXTRACTION:
1. First, scan the ENTIRE document for ALL company names - look in:
   - Headers, titles, and author affiliations
   - Tables, lists, and charts (especially portfolio lists)
   - Body paragraphs, footnotes, and references
   - Case studies and examples
   - Any mention of: startups, fintechs, VCs, tech companies, businesses
   
2. Extract EVERY company name you find, including:
   - CloudCFO, Taxumo, Lista, OneCFO, and similar fintech/tech companies
   - Companies in "portfolio" or "investment" tables
   - Companies mentioned even once
   - Author institutional affiliations (universities, research centers)
   
3. DO NOT skip companies because they lack details - extract the name and whatever info is available

Extract and structure the following information:

1. **Companies** - Extract EVERY company name found (minimum 10-20 companies if they exist) with whatever information is available:
   - Name
   - Entity type (Startup, VC, Angel, Incubator, Government, University, etc.)
   - Description (comprehensive, with citations to document sections)
   - Mission statement (if mentioned)
   - Vision statement (if mentioned)
   - Year founded
   - Sector/industry
   - Country and city
   - Target market (who they serve, geographic focus, customer segments)
   - VC Statistics (for VCs/Angels only): AUM, fund size, typical check size, investment stages (Seed/Series A/B/C), geographic focus, investments per year, exit count, notable exits
   
2. **Authors & People** - PRIORITY ORDER:
   
   **FIRST: Document Authors** - Extract the people who WROTE/CREATED this document:
   - Look for "About the Authors", "Authors:", "Written by", "By:", or author bio sections (can be at beginning OR end)
   - These are the CREATORS of the document, not executives mentioned in the content
   - Extract their full name
   - Set role as "Author" 
   - Extract their institutional affiliation from their bio (e.g., "Managing Partner at Foxmont Capital Partners")
   - Example: If you see "Bea Mantecon - Director of Value Creation at Foxmont Capital Partners" → name: "Bea Mantecon", role: "Author", affiliation: "Foxmont Capital Partners"
   
   **THEN: People Mentioned in Document** - Extract other people mentioned in the content:
   - Full name
   - Role/title (CEO, CFO, Board Member, Partner, Researcher, Analyst, etc.)
   - Company/Institution affiliation
   - Board membership (if they're on the board)
   
3. **Financial Highlights** - Extract ALL financial data:
   - Revenue (current, historical, projected)
   - Funding rounds (amounts, dates, investors)
   - Valuation (current, historical)
   - Growth metrics (YoY growth, user growth, etc.)
   - Profitability status
   - Any other financial metrics mentioned
   
4. **Board Members** - List all board members with:
   - Name
   - Title/role on board
   - Background/credentials if mentioned
   
5. **Top Customers/Clients** - List major customers or partnerships mentioned

6. **Strategic Partnerships** - List key partnerships or collaborations

7. **Investment/Acquisition Relationships** - Identify who invested in whom, or who acquired whom

Return a JSON object with this structure:
{
  "companies": [
    {
      "name": "Company Name",
      "entity_type": "Startup/VC/Angel/etc",
      "description": "Comprehensive description with [citation to page/section]",
      "mission": "Mission statement if available",
      "vision": "Vision statement if available",
      "year_founded": 2020,
      "sector": "Technology",
      "country": "Philippines",
      "city": "Manila",
      "target_market": "Description of target market, customer segments, geographic focus",
      "financial_highlights": {
        "revenue": "Specific revenue figures with dates",
        "funding": "Funding details",
        "valuation": "Valuation details",
        "growth_metrics": "Growth data",
        "other_metrics": {}
      },
      "board_members": [
        {"name": "John Doe", "title": "Board Chairman", "background": "Former CEO of XYZ"}
      ],
      "top_customers": ["Customer 1", "Customer 2"],
      "partnerships": ["Partner 1", "Partner 2"],
      "vc_stats": {
        "aum": "Assets Under Management if VC/Angel",
        "fund_size": "Fund size if VC/Angel",
        "check_size": "Typical check size if VC/Angel",
        "investment_stages": ["Seed", "Series A", "Series B"],
        "geographic_focus": ["Southeast Asia", "Global"],
        "investments_per_year": 10,
        "exit_count": 5,
        "notable_exits": ["Exit Company 1 (IPO)", "Exit Company 2 (Acquisition)"]
      }
    }
  ],
  "people": [
    {"name": "Person Name", "roles": ["CEO", "Board Member"], "company": "Company Name"}
  ],
  "relationships": [
    {"investor": "VC Name", "portfolio_company": "Startup Name", "type": "investment", "details": "Investment details"}
  ]
}

Be thorough and extract EVERYTHING. Include citations in descriptions.

IMPORTANT: You MUST respond with ONLY a valid JSON object. Do not include any explanatory text, markdown formatting, or code blocks. Just return the raw JSON object."""

        # STAGE 1: First extract ALL company names (fast, comprehensive scan)
        name_extraction_prompt = """Scan this document and list EVERY company, organization, startup, or business name mentioned ANYWHERE.

Look in:
- Tables and lists (especially portfolio or investment lists)
- Paragraphs and sentences
- Headers and titles
- Author affiliations
- Footnotes and references
- Case studies and examples

Return a JSON object with this format:
{
  "company_names": ["Company 1", "Company 2", "Company 3", ...]
}

Extract ALL names including: CloudCFO, Taxumo, Lista, OneCFO, GCash, etc. DO NOT SKIP ANY."""

        # STAGE 0: Extract document authors FIRST (separate, focused extraction)
        author_extraction_prompt = """Find the AUTHORS who CREATED/WROTE this document.

Look for sections titled "About the Authors", "Authors", "Written by", or author bio sections.
These sections usually list the creators of the document with their titles and affiliations.

IMPORTANT: Do NOT extract executives or people mentioned in the body content - ONLY the document authors.

Return JSON with this format:
{
  "authors": [
    {"name": "Full Name", "affiliation": "Company/Organization from their bio", "title": "Their job title from bio"}
  ]
}

If no "About the Authors" section exists, return empty array."""

        logger.info("Stage 0: Extracting document authors...")
        author_response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "You extract document authors (creators of the document), not people mentioned in the content. Look for 'About the Authors' or author bio sections. Respond with JSON only."},
                {"role": "user", "content": f"{author_extraction_prompt}\n\n=== PDF CONTENT ===\n{pdf_text}"}
            ],
            temperature=0,
            max_tokens=2000,
            response_format={"type": "json_object"}
        )
        
        author_data = json.loads(author_response.choices[0].message.content)
        document_authors = author_data.get('authors', [])
        logger.info(f"Stage 0 complete. Found {len(document_authors)} document authors: {[a.get('name') for a in document_authors]}")
        
        # STAGE 1: Extract all company names
        stage1_prompt = f"{name_extraction_prompt}\n\n=== PDF CONTENT ===\n{pdf_text}"
        
        logger.info("Stage 1: Extracting all company names...")
        stage1_response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "You are a name extraction specialist. Extract EVERY company/organization name mentioned in the document. Be comprehensive. Respond with JSON only."},
                {"role": "user", "content": stage1_prompt}
            ],
            temperature=0,
            max_tokens=4000,
            response_format={"type": "json_object"}
        )
        
        stage1_data = json.loads(stage1_response.choices[0].message.content)
        company_names = stage1_data.get('company_names', [])
        logger.info(f"Stage 1 complete. Found {len(company_names)} company names: {company_names}")
        
        # STAGE 2: Extract detailed information for all found companies
        full_prompt = f"{extraction_prompt}\n\nCOMPANIES TO EXTRACT (extract details for ALL of these):\n{', '.join(company_names)}\n\n=== PDF CONTENT ===\n{pdf_text}"
        
        logger.info("Stage 2: Extracting detailed information for all companies...")
        ai_response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": f"You are a comprehensive business intelligence extraction system. PRIORITY: First extract document authors from the cover/header with their affiliations, then extract ALL {len(company_names)} companies listed, then all other people mentioned, relationships, and business intelligence. Do not skip document authors. Respond ONLY with valid JSON."},
                {"role": "user", "content": full_prompt}
            ],
            temperature=0.05,
            max_tokens=12000,
            response_format={"type": "json_object"}
        )
        
        extracted_content = ai_response.choices[0].message.content
        logger.info(f"Stage 2 complete. Extracted details for companies.")
        
        # Log the people array to debug author extraction
        try:
            debug_data = json.loads(extracted_content)
            people_count = len(debug_data.get('people', []))
            logger.info(f"DEBUG: AI returned {people_count} people in JSON response")
            if people_count > 0:
                logger.info(f"DEBUG: First 5 people: {debug_data.get('people', [])[:5]}")
            else:
                logger.info(f"DEBUG: NO PEOPLE in AI response! Keys found: {list(debug_data.keys())}")
        except Exception as e:
            logger.error(f"DEBUG: Failed to parse AI response for logging: {e}")
        
        # Parse JSON response
        
        if extracted_content.startswith("```"):
            extracted_content = re.sub(r'^```json?\s*', '', extracted_content)
            extracted_content = re.sub(r'\s*```$', '', extracted_content)
        
        extraction_data = json.loads(extracted_content)
        
        companies_found = extraction_data.get('companies', [])
        people_found = extraction_data.get('people', [])
        relationships_found = extraction_data.get('relationships', [])
        
        # Merge document authors from Stage 0 into people list
        for author in document_authors:
            author_person = {
                'name': author.get('name'),
                'roles': ['Author'],
                'company': author.get('affiliation'),
                'affiliation': author.get('affiliation'),
                'title_from_bio': author.get('title')  # Preserve their actual job title
            }
            people_found.insert(0, author_person)  # Insert at beginning to prioritize
        
        logger.info(f"Total people after merging authors: {len(people_found)} (including {len(document_authors)} document authors)")
        
        # If auto_create is enabled, create companies in database
        if auto_create and companies_found:
            conn = get_db_connection()
            cur = conn.cursor(cursor_factory=RealDictCursor)
            
            created_companies = []
            skipped_companies = []
            
            for company_data in companies_found:
                company_name = company_data.get('name')
                entity_type = company_data.get('entity_type', 'Startup')
                description = company_data.get('description')
                mission = company_data.get('mission')
                vision = company_data.get('vision')
                year_founded = company_data.get('year_founded')
                sector = company_data.get('sector')
                country = company_data.get('country')
                city = company_data.get('city')
                target_market = company_data.get('target_market')
                financial_highlights = company_data.get('financial_highlights', {})
                board_members = company_data.get('board_members', [])
                top_customers = company_data.get('top_customers', [])
                partnerships = company_data.get('partnerships', [])
                
                if not company_name:
                    continue
                
                # Check if company already exists
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (company_name, company_name))
                existing = cur.fetchone()
                
                if existing:
                    skipped_companies.append({'name': company_name, 'reason': 'Already exists'})
                    continue
                
                # Extract VC-specific statistics
                vc_stats = company_data.get('vc_stats', {}) if company_data.get('vc_stats') else {}
                aum = vc_stats.get('aum')
                fund_size = vc_stats.get('fund_size')
                check_size = vc_stats.get('check_size')
                investment_stages = vc_stats.get('investment_stages')
                geographic_focus = vc_stats.get('geographic_focus')
                investments_per_year = vc_stats.get('investments_per_year')
                exit_count = vc_stats.get('exit_count')
                notable_exits = vc_stats.get('notable_exits')
                
                # Create new company with all extracted data
                cur.execute("""
                    INSERT INTO companies (
                        name, entity_type, description, mission, vision, 
                        year_founded, sector, country, city, target_market,
                        financial_highlights, board_members, top_customers, partnerships,
                        description_source, aum, fund_size, check_size, investment_stages,
                        geographic_focus, investments_per_year, exit_count, notable_exits
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) 
                    RETURNING id, name, entity_type
                """, (
                    company_name,
                    [entity_type] if isinstance(entity_type, str) else entity_type,
                    description,
                    mission,
                    vision,
                    year_founded,
                    [sector] if sector and isinstance(sector, str) else sector,
                    country,
                    city,
                    target_market,
                    psycopg2.extras.Json(financial_highlights) if financial_highlights else None,
                    psycopg2.extras.Json(board_members) if board_members else None,
                    top_customers if top_customers else None,
                    partnerships if partnerships else None,
                    'PDF Extraction',
                    aum, fund_size, check_size, investment_stages, geographic_focus,
                    investments_per_year, exit_count, notable_exits
                ))
                new_company = cur.fetchone()
                company_id = new_company['id']
                
                # Extract and link people (only for this company)
                people_added = []
                company_people = [p for p in people_found if 
                                  p.get('company', '').lower() == company_name.lower() or
                                  p.get('affiliation', '').lower() == company_name.lower()]
                
                for person_data in company_people:
                    person_name = person_data.get('name')
                    person_roles = person_data.get('roles', ['Team Member'])
                    if isinstance(person_roles, str):
                        person_roles = [person_roles]
                    
                    if not is_valid_founder_name(person_name):
                        continue
                    
                    # Check if person exists
                    cur.execute("""
                        SELECT id FROM co_founders 
                        WHERE LOWER(name) = LOWER(%s) 
                           OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                    """, (person_name, person_name))
                    existing_person = cur.fetchone()
                    
                    if existing_person:
                        person_id = existing_person['id']
                    else:
                        # Create new person
                        cur.execute("""
                            INSERT INTO co_founders (name, source) 
                            VALUES (%s, %s) RETURNING id
                        """, (person_name, 'PDF Extraction'))
                        person_id = cur.fetchone()['id']
                    
                    # Create relationship
                    cur.execute("""
                        INSERT INTO company_founders (company_id, founder_id, roles)
                        VALUES (%s, %s, %s)
                        ON CONFLICT (company_id, founder_id) 
                        DO UPDATE SET roles = EXCLUDED.roles
                    """, (company_id, person_id, person_roles))
                    
                    people_added.append(f"{person_name} ({', '.join(person_roles)})")
                
                # Log the creation (without storing full PDF to save disk space)
                cur.execute("""
                    INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    company_id,
                    changed_by,
                    f'Company created from PDF extraction ({page_count} pages)',
                    psycopg2.extras.Json({}),
                    psycopg2.extras.Json({
                        'name': company_name,
                        'entity_type': entity_type,
                        'description': description,
                        'mission': mission,
                        'vision': vision,
                        'year_founded': year_founded,
                        'sector': sector,
                        'target_market': target_market,
                        'financial_highlights': financial_highlights,
                        'board_members': board_members,
                        'top_customers': top_customers,
                        'partnerships': partnerships,
                        'people_extracted': people_added,
                        'pdf_pages': page_count
                        # NOTE: Not storing pdf_base64 to conserve disk space
                    })
                ))
                
                created_companies.append({
                    'id': company_id,
                    'name': company_name,
                    'entity_type': new_company['entity_type'],
                    'mission': mission,
                    'vision': vision,
                    'financial_highlights': financial_highlights,
                    'people_added': people_added
                })
            
            # Process ALL people and create their affiliated institutions if needed
            authors_processed = []
            for person_data in people_found:
                person_name = person_data.get('name')
                person_affiliation = person_data.get('company') or person_data.get('affiliation')
                person_roles = person_data.get('roles', ['Team Member'])
                
                if isinstance(person_roles, str):
                    person_roles = [person_roles]
                
                if not is_valid_founder_name(person_name) or not person_affiliation:
                    continue
                
                # Check if affiliated institution exists
                cur.execute("""
                    SELECT id, name, entity_type FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (person_affiliation, person_affiliation))
                affiliated_company = cur.fetchone()
                
                if not affiliated_company:
                    # Create the affiliated institution (University, Government, etc.)
                    # Determine entity type based on name patterns
                    affiliation_lower = person_affiliation.lower()
                    if any(keyword in affiliation_lower for keyword in ['university', 'college', 'institute of technology', 'school']):
                        entity_type = 'University'
                    elif any(keyword in affiliation_lower for keyword in ['government', 'ministry', 'department', 'agency']):
                        entity_type = 'Government'
                    elif any(keyword in affiliation_lower for keyword in ['research', 'laboratory', 'institute']):
                        entity_type = 'Ecosystem Builder'
                    else:
                        entity_type = 'Startup'  # Default
                    
                    cur.execute("""
                        INSERT INTO companies (name, entity_type, description_source)
                        VALUES (%s, %s, %s) RETURNING id, name
                    """, (person_affiliation, [entity_type], 'PDF Extraction - Author Affiliation'))
                    affiliated_company = cur.fetchone()
                    
                    # Log the institution creation
                    cur.execute("""
                        INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                        VALUES (%s, %s, %s, %s, %s)
                    """, (
                        affiliated_company['id'],
                        changed_by,
                        f'Institution created from author affiliation in PDF',
                        psycopg2.extras.Json({}),
                        psycopg2.extras.Json({
                            'name': person_affiliation,
                            'entity_type': entity_type,
                            'created_for_author': person_name
                        })
                    ))
                
                # Now link the person to their affiliation
                # Check if person exists
                cur.execute("""
                    SELECT id FROM co_founders 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (person_name, person_name))
                existing_person = cur.fetchone()
                
                if existing_person:
                    person_id = existing_person['id']
                else:
                    # Create new person
                    cur.execute("""
                        INSERT INTO co_founders (name, source) 
                        VALUES (%s, %s) RETURNING id
                    """, (person_name, 'PDF Extraction'))
                    person_id = cur.fetchone()['id']
                
                # Create relationship to affiliated institution - ADD roles as separate tags
                cur.execute("""
                    INSERT INTO company_founders (company_id, founder_id, roles)
                    VALUES (%s, %s, %s)
                    ON CONFLICT (company_id, founder_id) 
                    DO UPDATE SET roles = (
                        SELECT ARRAY(
                            SELECT DISTINCT unnest(company_founders.roles || EXCLUDED.roles)
                        )
                    )
                """, (affiliated_company['id'], person_id, person_roles))
                
                authors_processed.append({
                    'name': person_name,
                    'affiliation': affiliated_company['name'],
                    'roles': person_roles
                })
            
            # Process investment/acquisition relationships
            relationships_created = []
            for rel in relationships_found:
                investor_name = rel.get('investor')
                portfolio_name = rel.get('portfolio_company')
                rel_type = rel.get('type', 'investment')
                
                if not investor_name or not portfolio_name:
                    continue
                
                # Find companies
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (investor_name, investor_name))
                investor = cur.fetchone()
                
                cur.execute("""
                    SELECT id, name FROM companies 
                    WHERE LOWER(name) = LOWER(%s) 
                       OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                """, (portfolio_name, portfolio_name))
                portfolio = cur.fetchone()
                
                if investor and portfolio:
                    # Check if relationship already exists
                    cur.execute("""
                        SELECT id FROM vc_portfolio 
                        WHERE vc_id = %s AND startup_id = %s
                    """, (investor['id'], portfolio['id']))
                    
                    if not cur.fetchone():
                        cur.execute("""
                            INSERT INTO vc_portfolio (vc_id, startup_id)
                            VALUES (%s, %s)
                        """, (investor['id'], portfolio['id']))
                        
                        relationships_created.append({
                            'investor': investor_name,
                            'portfolio': portfolio_name,
                            'type': rel_type
                        })
            
            # Save extraction sources for all companies (created and skipped)
            # Extract title from the extraction result (AI can infer it) or use first line as fallback
            pdf_title = extraction_result.get('article_title', extracted_pdf_text.split('\n')[0][:100] if extracted_pdf_text else f'PDF ({page_count} pages)')
            for company in created_companies:
                save_extraction_source(cur, company['id'], 'pdf_document', pdf_title, 'pdf', changed_by)
            for company in skipped_companies:
                if 'id' in company:
                    save_extraction_source(cur, company['id'], 'pdf_document', pdf_title, 'pdf', changed_by)
            
            conn.commit()
            
            return jsonify({
                'message': 'PDF processed successfully',
                'total_found': len(companies_found),
                'created': len(created_companies),
                'skipped': len(skipped_companies),
                'relationships_created': len(relationships_created),
                'people_found': len(people_found),
                'authors_processed': len(authors_processed),
                'companies_found': companies_found,
                'created_companies': created_companies,
                'skipped_companies': skipped_companies,
                'authors': authors_processed,
                'pdf_pages': page_count
            }), 200
        else:
            # Just return extracted data without creating companies
            return jsonify({
                'message': 'Companies extracted successfully from PDF',
                'total_found': len(companies_found),
                'companies': companies_found,
                'people': people_found,
                'relationships': relationships_found,
                'pdf_pages': page_count
            }), 200
        
    except Exception as e:
        logger.error(f"Error extracting from PDF: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/web-search-options', methods=['POST'])
def get_web_search_options_endpoint(company_id):
    """Get web search result options for user to choose from"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company info
        cur.execute("SELECT * FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # Get search options
        from company_auto_extractor import get_web_search_options
        options = get_web_search_options(
            company['name'], 
            sector=company.get('sector', ''),
            country=company.get('country', ''),
            entity_type=company.get('entity_type', '')
        )
        
        if not options:
            return jsonify({'error': 'No search results found'}), 404
        
        return jsonify({
            'message': f'Found {len(options)} search result options',
            'options': options,
            'company_name': company['name']
        }), 200
        
    except Exception as e:
        logger.error(f"Error getting web search options: {e}")
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/web-search', methods=['POST'])
def web_search_enrich(company_id):
    """Search web for company information and enrich the database"""
    conn = None
    cur = None
    try:
        data = request.json
        changed_by = data.get('changed_by', 'Web Search')
        selected_url = data.get('selected_url')  # New: allow selecting specific URL
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company info
        cur.execute("SELECT * FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # If a specific URL was selected, extract from that URL
        if selected_url:
            from company_auto_extractor import extract_from_selected_url
            web_data = extract_from_selected_url(
                selected_url,
                company['name'],
                entity_type=company.get('entity_type', '')
            )
        else:
            # Original behavior: auto-select best result
            from company_auto_extractor import search_web_for_company
            web_data = search_web_for_company(
                company['name'], 
                sector=company.get('sector', ''),
                country=company.get('country', ''),
                entity_type=company.get('entity_type', ''),
                website_url=company.get('website_url', '')
            )
        
        if not web_data:
            return jsonify({'error': 'No information found via web search'}), 404
        
        results = {}
        old_values = {}
        new_values = {}
        new_source = 'Web Search'
        
        # Update website URL if found
        if web_data.get('website_url') and not company.get('website_url'):
            old_values['website_url'] = company.get('website_url')
            new_values['website_url'] = web_data['website_url']
            cur.execute("UPDATE companies SET website_url = %s WHERE id = %s", 
                       (web_data['website_url'], company_id))
            results['website_url'] = web_data['website_url']
        
        # Update description if found and source priority allows
        if web_data.get('description'):
            current_source = company.get('description_source')
            if should_update_field(current_source, new_source):
                old_values['description'] = company.get('description')
                new_values['description'] = web_data['description']
                cur.execute("UPDATE companies SET description = %s, description_source = %s WHERE id = %s", 
                           (web_data['description'], new_source, company_id))
                results['description'] = web_data['description']
            else:
                logger.info(f"Skipped updating description: current source '{current_source}' has higher priority than '{new_source}'")
        
        # Update sectors if found and not already set
        if web_data.get('sector'):
            # Convert to array if it's a string
            new_sectors = web_data['sector'] if isinstance(web_data['sector'], list) else [web_data['sector']]
            current_sectors = company.get('sector') or []
            
            # Add new sectors that aren't already present
            sectors_added = []
            for sector in new_sectors:
                if sector and sector not in current_sectors:
                    current_sectors.append(sector)
                    sectors_added.append(sector)
            
            if sectors_added:
                old_values['sector'] = company.get('sector')
                new_values['sector'] = current_sectors
                cur.execute("UPDATE companies SET sector = %s WHERE id = %s", 
                           (current_sectors, company_id))
                results['sector'] = sectors_added
        
        # Update location fields (country, city) if found - accept partial data
        location_fields = ['country', 'city', 'address']
        for field in location_fields:
            if web_data.get(field) and not company.get(field):
                old_values[field] = company.get(field)
                new_values[field] = web_data[field]
                cur.execute(f"UPDATE companies SET {field} = %s WHERE id = %s", 
                           (web_data[field], company_id))
                results[field] = web_data[field]
        
        # Update contact info if found - accept partial data
        contact_fields = ['email', 'facebook_url', 'linkedin_url']
        for field in contact_fields:
            if web_data.get(field) and not company.get(field):
                old_values[field] = company.get(field)
                new_values[field] = web_data[field]
                cur.execute(f"UPDATE companies SET {field} = %s WHERE id = %s", 
                           (web_data[field], company_id))
                results[field] = web_data[field]
        
        # Extract co-founders from web search results (Wikipedia, etc.)
        if web_data.get('co_founders') and len(web_data['co_founders']) > 0:
            founders_added = []
            for founder_name in web_data['co_founders']:
                # Validate founder name (filter out template text)
                if not is_valid_founder_name(founder_name):
                    logger.info(f"Skipping invalid founder name from web search: {founder_name}")
                    continue
                
                if founder_name:
                    # Check if co-founder already exists (check both name and aliases, case-insensitive)
                    cur.execute("""
                        SELECT id FROM co_founders 
                        WHERE LOWER(name) = LOWER(%s) 
                           OR LOWER(%s) = ANY(SELECT LOWER(unnest(aliases)))
                    """, (founder_name, founder_name))
                    existing_founder = cur.fetchone()
                    
                    if existing_founder:
                        founder_id = existing_founder['id']
                        
                        # Check if this founder was explicitly deleted from THIS company
                        cur.execute("""
                            SELECT 1 FROM co_founder_change_logs 
                            WHERE co_founder_id = %s 
                            AND change_description = %s
                            ORDER BY changed_at DESC LIMIT 1
                        """, (founder_id, f'Deleted co-founder: {founder_name} from company_id: {company_id}'))
                        
                        was_deleted = cur.fetchone()
                        if was_deleted:
                            # Was explicitly deleted from this company - skip re-adding
                            logger.info(f"Skipping re-extraction of deleted founder: {founder_name} for company {company_id}")
                            continue
                    else:
                        # Create new co-founder
                        cur.execute("""
                            INSERT INTO co_founders (name, source)
                            VALUES (%s, %s)
                            RETURNING id
                        """, (founder_name, 'Web Search'))
                        founder_id = cur.fetchone()['id']
                    
                    # Link co-founder to company (if not already linked)
                    cur.execute("""
                        INSERT INTO company_founders (company_id, founder_id)
                        VALUES (%s, %s)
                        ON CONFLICT DO NOTHING
                    """, (company_id, founder_id))
                    
                    if cur.rowcount > 0:
                        founders_added.append(founder_name)
            
            if founders_added:
                results['co_founders'] = founders_added
                new_values['co_founders'] = founders_added
        
        # Log changes
        if new_values:
            change_descriptions = []
            if 'website_url' in new_values:
                change_descriptions.append(f"Website: Found via web search")
            if 'description' in new_values:
                change_descriptions.append(f"Description: Extracted from web")
            if 'sector' in new_values:
                sectors_list = ', '.join(results.get('sector', []))
                change_descriptions.append(f"Sectors: Added {sectors_list}")
            if 'country' in new_values:
                change_descriptions.append(f"Country: {new_values['country']}")
            if 'city' in new_values:
                change_descriptions.append(f"City: {new_values['city']}")
            if 'address' in new_values:
                change_descriptions.append(f"Address: Found via web search")
            if 'email' in new_values:
                change_descriptions.append(f"Email: Found via web search")
            if 'facebook_url' in new_values:
                change_descriptions.append(f"Facebook: Found via web search")
            if 'linkedin_url' in new_values:
                change_descriptions.append(f"LinkedIn: Found via web search")
            if 'co_founders' in new_values:
                change_descriptions.append(f"Co-founders: Added {', '.join(new_values['co_founders'])} from web search")
            
            cur.execute("""
                INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                company_id,
                changed_by,
                '; '.join(change_descriptions),
                psycopg2.extras.Json(old_values),
                psycopg2.extras.Json(new_values)
            ))
        
        conn.commit()
        return jsonify({
            'message': 'Web search completed successfully',
            'results': results
        }), 200
        
    except Exception as e:
        logger.error(f"Error in web search enrichment: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/co-founders', methods=['GET'])
def get_co_founders():
    """Get all co-founders with optional search"""
    conn = None
    cur = None
    try:
        search = request.args.get('search', '').strip()
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        if search:
            cur.execute("""
                SELECT * FROM co_founders 
                WHERE name ILIKE %s
                ORDER BY name
            """, (f'%{search}%',))
        else:
            cur.execute("SELECT * FROM co_founders ORDER BY name")
        
        founders = cur.fetchall()
        return jsonify(founders)
    except Exception as e:
        logger.error(f"Error fetching co-founders: {e}")
        return jsonify({'error': 'Failed to fetch co-founders'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/co-founders/<int:founder_id>', methods=['GET'])
def get_co_founder(founder_id):
    """Get a single co-founder's details with all company affiliations"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute("""
            SELECT cf.*, 
                   json_agg(
                       jsonb_build_object(
                           'id', c.id, 
                           'name', c.name,
                           'entity_type', c.entity_type,
                           'roles', cfr.roles,
                           'website_url', c.website_url
                       ) ORDER BY c.name
                   ) FILTER (WHERE c.id IS NOT NULL) as companies
            FROM co_founders cf
            LEFT JOIN company_founders cfr ON cf.id = cfr.founder_id
            LEFT JOIN companies c ON cfr.company_id = c.id
            WHERE cf.id = %s
            GROUP BY cf.id
        """, (founder_id,))
        
        founder = cur.fetchone()
        if not founder:
            return jsonify({'error': 'Co-founder not found'}), 404
        
        return jsonify(founder)
    except Exception as e:
        logger.error(f"Error fetching co-founder: {e}")
        return jsonify({'error': 'Failed to fetch co-founder'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/co-founders/<int:founder_id>', methods=['PUT'])
def update_co_founder(founder_id):
    """Update co-founder information"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get current data
        cur.execute("SELECT * FROM co_founders WHERE id = %s", (founder_id,))
        current = cur.fetchone()
        if not current:
            return jsonify({'error': 'Co-founder not found'}), 404
        
        data = request.json
        changed_by = data.get('changed_by', 'User')
        
        # Track changes
        old_values = {}
        new_values = {}
        change_descriptions = []
        
        # Update name if changed
        if 'name' in data and data['name'] != current['name']:
            old_values['name'] = current['name']
            new_values['name'] = data['name']
            change_descriptions.append(f"Name: '{current['name']}' → '{data['name']}'")
        
        # Update title if changed
        if 'title' in data and data['title'] != current.get('title'):
            old_values['title'] = current.get('title')
            new_values['title'] = data['title']
            change_descriptions.append(f"Title: '{current.get('title') or 'None'}' → '{data['title']}'")
        
        # Update bio if changed
        if 'bio' in data and data['bio'] != current.get('bio'):
            old_values['bio'] = current.get('bio')
            new_values['bio'] = data['bio']
            change_descriptions.append(f"Bio updated")
        
        if not new_values:
            return jsonify({'message': 'No changes made'}), 200
        
        # Update co-founder
        update_fields = []
        update_values = []
        
        if 'name' in new_values:
            update_fields.append("name = %s")
            update_values.append(new_values['name'])
        if 'title' in new_values:
            update_fields.append("title = %s")
            update_values.append(new_values['title'])
        if 'bio' in new_values:
            update_fields.append("bio = %s")
            update_values.append(new_values['bio'])
        
        update_fields.append("updated_at = NOW()")
        update_values.append(founder_id)
        
        cur.execute(f"""
            UPDATE co_founders 
            SET {', '.join(update_fields)}
            WHERE id = %s
        """, update_values)
        
        # Log changes
        cur.execute("""
            INSERT INTO co_founder_change_logs (co_founder_id, changed_by, change_description, old_values, new_values)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            founder_id,
            changed_by,
            '; '.join(change_descriptions),
            psycopg2.extras.Json(old_values),
            psycopg2.extras.Json(new_values)
        ))
        
        conn.commit()
        return jsonify({
            'message': 'Co-founder updated successfully',
            'changes': change_descriptions
        }), 200
        
    except Exception as e:
        logger.error(f"Error updating co-founder: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/co-founders/<int:founder_id>', methods=['DELETE'])
def delete_co_founder(founder_id):
    """Delete a co-founder from a specific company"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        data = request.get_json(silent=True) or {}
        changed_by = data.get('changed_by', 'User')
        company_id = data.get('company_id')
        
        if not company_id:
            return jsonify({'error': 'company_id is required'}), 400
        
        # Get current data for logging
        cur.execute("""
            SELECT cf.*, 
                   json_agg(DISTINCT jsonb_build_object('id', c.id, 'name', c.name)) 
                       FILTER (WHERE c.id IS NOT NULL) as companies
            FROM co_founders cf
            LEFT JOIN company_founders cfr ON cf.id = cfr.founder_id
            LEFT JOIN companies c ON cfr.company_id = c.id
            WHERE cf.id = %s
            GROUP BY cf.id
        """, (founder_id,))
        
        current = cur.fetchone()
        if not current:
            return jsonify({'error': 'Co-founder not found'}), 404
        
        # Check if founder is linked to this company
        cur.execute("""
            SELECT 1 FROM company_founders 
            WHERE founder_id = %s AND company_id = %s
        """, (founder_id, company_id))
        
        if not cur.fetchone():
            return jsonify({'error': 'Co-founder is not linked to this company'}), 404
        
        # Log deletion with company context
        cur.execute("""
            INSERT INTO co_founder_change_logs (co_founder_id, changed_by, change_description, old_values, new_values)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            founder_id,
            changed_by,
            f"Deleted co-founder: {current['name']} from company_id: {company_id}",
            psycopg2.extras.Json({
                'name': current['name'],
                'title': current.get('title'),
                'bio': current.get('bio'),
                'source': current.get('source'),
                'company_id': company_id,
                'companies': current.get('companies')
            }),
            psycopg2.extras.Json({})
        ))
        
        # Delete link from this specific company
        cur.execute("""
            DELETE FROM company_founders 
            WHERE founder_id = %s AND company_id = %s
        """, (founder_id, company_id))
        
        # Check if founder is still linked to other companies
        cur.execute("""
            SELECT COUNT(*) as count FROM company_founders WHERE founder_id = %s
        """, (founder_id,))
        
        remaining_links = cur.fetchone()['count']
        
        # Only delete the co_founder record if no other companies reference it
        if remaining_links == 0:
            cur.execute("DELETE FROM co_founders WHERE id = %s", (founder_id,))
            message = f'Co-founder "{current["name"]}" removed from this company and deleted (no other company links)'
        else:
            message = f'Co-founder "{current["name"]}" removed from this company (still linked to {remaining_links} other companies)'
        
        conn.commit()
        return jsonify({'message': message}), 200
        
    except Exception as e:
        logger.error(f"Error deleting co-founder: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/co-founders', methods=['DELETE'])
def delete_all_co_founders(company_id):
    """Delete all co-founders from a specific company"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        data = request.get_json(silent=True) or {}
        changed_by = data.get('changed_by', 'User')
        
        # Get all co-founders for this company
        cur.execute("""
            SELECT cf.id, cf.name, cf.title, cf.bio, cf.source
            FROM co_founders cf
            JOIN company_founders cfr ON cf.id = cfr.founder_id
            WHERE cfr.company_id = %s
        """, (company_id,))
        
        founders = cur.fetchall()
        
        if not founders:
            return jsonify({'message': 'No co-founders found for this company'}), 200
        
        deleted_count = 0
        removed_count = 0
        
        for founder in founders:
            founder_id = founder['id']
            
            # Log deletion
            cur.execute("""
                INSERT INTO co_founder_change_logs (co_founder_id, changed_by, change_description, old_values, new_values)
                VALUES (%s, %s, %s, %s, %s)
            """, (
                founder_id,
                changed_by,
                f"Deleted co-founder: {founder['name']} from company_id: {company_id} (bulk delete)",
                psycopg2.extras.Json({
                    'name': founder['name'],
                    'title': founder.get('title'),
                    'bio': founder.get('bio'),
                    'source': founder.get('source'),
                    'company_id': company_id
                }),
                psycopg2.extras.Json({})
            ))
            
            # Delete link from this company
            cur.execute("""
                DELETE FROM company_founders 
                WHERE founder_id = %s AND company_id = %s
            """, (founder_id, company_id))
            
            # Check if founder is still linked to other companies
            cur.execute("""
                SELECT COUNT(*) as count FROM company_founders WHERE founder_id = %s
            """, (founder_id,))
            
            remaining_links = cur.fetchone()['count']
            
            # Delete the co_founder record if no other companies reference it
            if remaining_links == 0:
                cur.execute("DELETE FROM co_founders WHERE id = %s", (founder_id,))
                deleted_count += 1
            else:
                removed_count += 1
        
        conn.commit()
        
        total = len(founders)
        message = f'Deleted {total} co-founder(s) from this company'
        if deleted_count > 0 and removed_count > 0:
            message += f' ({deleted_count} fully deleted, {removed_count} removed but still linked to other companies)'
        elif deleted_count > 0:
            message += f' (all fully deleted)'
        elif removed_count > 0:
            message += f' (all still linked to other companies)'
        
        return jsonify({'message': message, 'count': total}), 200
        
    except Exception as e:
        logger.error(f"Error deleting all co-founders: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/co-founders/<int:founder_id>/changes', methods=['GET'])
def get_co_founder_changes(founder_id):
    """Get change history for a co-founder"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        cur.execute("""
            SELECT * FROM co_founder_change_logs 
            WHERE co_founder_id = %s 
            ORDER BY changed_at DESC
        """, (founder_id,))
        
        changes = cur.fetchall()
        return jsonify(changes)
    except Exception as e:
        logger.error(f"Error fetching co-founder changes: {e}")
        return jsonify({'error': 'Failed to fetch changes'}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/people/merge', methods=['POST'])
def merge_people():
    """Merge two duplicate people/founders into one"""
    conn = None
    cur = None
    try:
        data = request.json
        source_id = data.get('source_id')  # The person to remove
        target_id = data.get('target_id')  # The person to keep
        changed_by = data.get('changed_by', 'User')
        
        if not source_id or not target_id:
            return jsonify({'error': 'Both source_id and target_id are required'}), 400
        
        if source_id == target_id:
            return jsonify({'error': 'Cannot merge a person with themselves'}), 400
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get both people
        cur.execute("SELECT * FROM co_founders WHERE id IN (%s, %s)", (source_id, target_id))
        people = cur.fetchall()
        
        if len(people) != 2:
            return jsonify({'error': 'One or both people not found'}), 404
        
        source = next(p for p in people if p['id'] == source_id)
        target = next(p for p in people if p['id'] == target_id)
        
        # Transfer company relationships with role merging
        transfers = []
        
        # Get all companies the source person is linked to
        cur.execute("""
            SELECT company_id, roles 
            FROM company_founders 
            WHERE founder_id = %s
        """, (source_id,))
        source_companies = cur.fetchall()
        
        for company_rel in source_companies:
            company_id = company_rel['company_id']
            source_roles = company_rel['roles'] or []
            
            # Check if target is already linked to this company
            cur.execute("""
                SELECT roles FROM company_founders 
                WHERE company_id = %s AND founder_id = %s
            """, (company_id, target_id))
            target_rel = cur.fetchone()
            
            if target_rel:
                # Merge roles
                target_roles = target_rel['roles'] or []
                merged_roles = list(set(source_roles + target_roles))
                cur.execute("""
                    UPDATE company_founders 
                    SET roles = %s 
                    WHERE company_id = %s AND founder_id = %s
                """, (merged_roles, company_id, target_id))
                transfers.append(f"Merged roles for company ID {company_id}")
            else:
                # Transfer the relationship
                cur.execute("""
                    UPDATE company_founders 
                    SET founder_id = %s 
                    WHERE company_id = %s AND founder_id = %s
                """, (target_id, company_id, source_id))
                transfers.append(f"Transferred relationship with company ID {company_id}")
        
        # Add source person name (and any of their aliases) to target person's aliases
        # This prevents re-extracting the merged/deleted person
        cur.execute("""
            UPDATE co_founders 
            SET aliases = ARRAY(
                SELECT DISTINCT alias 
                FROM unnest(
                    COALESCE(aliases, ARRAY[]::text[]) || 
                    ARRAY[%s] || 
                    COALESCE((SELECT aliases FROM co_founders WHERE id = %s), ARRAY[]::text[])
                ) AS alias
                WHERE alias IS NOT NULL AND alias != ''
            )
            WHERE id = %s
        """, (source['name'], source_id, target_id))
        
        # Delete source person
        cur.execute("DELETE FROM co_founders WHERE id = %s", (source_id,))
        
        # Log the merge in co_founder_change_logs
        cur.execute("""
            INSERT INTO co_founder_change_logs (co_founder_id, changed_by, change_description, old_values, new_values)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            target_id,
            changed_by,
            f"Merged person '{source['name']}' (ID {source_id}) into '{target['name']}' (ID {target_id}). {', '.join(transfers) if transfers else 'No relationships transferred'}",
            psycopg2.extras.Json({'source_id': source_id, 'source_name': source['name']}),
            psycopg2.extras.Json({'transfers': transfers})
        ))
        
        conn.commit()
        return jsonify({
            'message': f"Successfully merged '{source['name']}' into '{target['name']}'",
            'transfers': transfers
        }), 200
        
    except Exception as e:
        logger.error(f"Error merging people: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/merge', methods=['POST'])
def merge_companies():
    """Merge two duplicate companies into one"""
    conn = None
    cur = None
    try:
        data = request.json
        source_id = data.get('source_id')  # The one to remove
        target_id = data.get('target_id')  # The one to keep
        changed_by = data.get('changed_by', 'User')
        
        if not source_id or not target_id:
            return jsonify({'error': 'Both source_id and target_id are required'}), 400
        
        if source_id == target_id:
            return jsonify({'error': 'Cannot merge a company with itself'}), 400
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get both companies
        cur.execute("SELECT * FROM companies WHERE id IN (%s, %s)", (source_id, target_id))
        companies = cur.fetchall()
        
        if len(companies) != 2:
            return jsonify({'error': 'One or both companies not found'}), 404
        
        source = next(c for c in companies if c['id'] == source_id)
        target = next(c for c in companies if c['id'] == target_id)
        
        # Build update data from source to target (only non-null values)
        merge_updates = {}
        for field in ['description', 'year_founded', 'sector', 'funding_stage', 'projected_valuation', 
                      'website_url', 'country', 'city', 'region', 'address', 'email', 
                      'facebook_url', 'linkedin_url']:
            if source.get(field) and not target.get(field):
                merge_updates[field] = source[field]
        
        # Update target with source data
        if merge_updates:
            update_parts = [f"{k} = %s" for k in merge_updates.keys()]
            params = list(merge_updates.values()) + [target_id]
            cur.execute(f"""
                UPDATE companies 
                SET {', '.join(update_parts)}
                WHERE id = %s
            """, params)
        
        # Transfer all relationships
        transfers = []
        
        # Transfer funding rounds
        cur.execute("UPDATE funding_rounds SET company_id = %s WHERE company_id = %s", (target_id, source_id))
        if cur.rowcount > 0:
            transfers.append(f"{cur.rowcount} funding rounds")
        
        # Transfer vc_portfolio (as VC) - handle duplicates
        # First, delete any source relationships that would create duplicates with target
        cur.execute("""
            DELETE FROM vc_portfolio 
            WHERE vc_id = %s 
            AND startup_id IN (SELECT startup_id FROM vc_portfolio WHERE vc_id = %s)
        """, (source_id, target_id))
        
        # Now safely transfer remaining relationships
        cur.execute("UPDATE vc_portfolio SET vc_id = %s WHERE vc_id = %s", (target_id, source_id))
        if cur.rowcount > 0:
            transfers.append(f"{cur.rowcount} portfolio companies")
        
        # Transfer vc_portfolio (as startup) - handle duplicates
        # First, delete any source relationships that would create duplicates with target
        cur.execute("""
            DELETE FROM vc_portfolio 
            WHERE startup_id = %s 
            AND vc_id IN (SELECT vc_id FROM vc_portfolio WHERE startup_id = %s)
        """, (source_id, target_id))
        
        # Now safely transfer remaining relationships
        cur.execute("UPDATE vc_portfolio SET startup_id = %s WHERE startup_id = %s", (target_id, source_id))
        if cur.rowcount > 0:
            transfers.append(f"{cur.rowcount} investors")
        
        # Transfer news articles - handle duplicates (unique constraint on company_id, url)
        # First, delete any source news articles that would create duplicates with target
        cur.execute("""
            DELETE FROM news_articles 
            WHERE company_id = %s 
            AND url IN (SELECT url FROM news_articles WHERE company_id = %s)
        """, (source_id, target_id))
        
        # Now safely transfer remaining news articles
        cur.execute("UPDATE news_articles SET company_id = %s WHERE company_id = %s", (target_id, source_id))
        if cur.rowcount > 0:
            transfers.append(f"{cur.rowcount} news articles")
        
        # Transfer change logs
        cur.execute("UPDATE change_logs SET company_id = %s WHERE company_id = %s", (target_id, source_id))
        if cur.rowcount > 0:
            transfers.append(f"{cur.rowcount} change logs")
        
        # Transfer co-founder relationships - handle duplicates
        # First, delete any source relationships that would create duplicates with target
        cur.execute("""
            DELETE FROM company_founders 
            WHERE company_id = %s 
            AND founder_id IN (SELECT founder_id FROM company_founders WHERE company_id = %s)
        """, (source_id, target_id))
        
        # Now safely transfer remaining relationships
        cur.execute("UPDATE company_founders SET company_id = %s WHERE company_id = %s", (target_id, source_id))
        if cur.rowcount > 0:
            transfers.append(f"{cur.rowcount} co-founder links")
        
        # Add source company name (and any of its aliases) to target company's aliases
        # This prevents re-extracting the merged/deleted company name
        cur.execute("""
            UPDATE companies 
            SET aliases = ARRAY(
                SELECT DISTINCT alias 
                FROM unnest(
                    COALESCE(aliases, ARRAY[]::text[]) || 
                    ARRAY[%s] || 
                    COALESCE((SELECT aliases FROM companies WHERE id = %s), ARRAY[]::text[])
                ) AS alias
                WHERE alias IS NOT NULL AND alias != ''
            )
            WHERE id = %s
        """, (source['name'], source_id, target_id))
        
        # Delete source company
        cur.execute("DELETE FROM companies WHERE id = %s", (source_id,))
        
        # Log the merge
        cur.execute("""
            INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
            VALUES (%s, %s, %s, %s, %s)
        """, (
            target_id,
            changed_by,
            f"Merged company '{source['name']}' (ID {source_id}) into '{target['name']}' (ID {target_id}). Transferred: {', '.join(transfers) if transfers else 'no relationships'}",
            psycopg2.extras.Json({'source_id': source_id, 'source_name': source['name']}),
            psycopg2.extras.Json({'merged_fields': merge_updates, 'transfers': transfers})
        ))
        
        conn.commit()
        return jsonify({
            'message': f"Successfully merged '{source['name']}' into '{target['name']}'",
            'merged_fields': list(merge_updates.keys()),
            'transfers': transfers
        }), 200
        
    except Exception as e:
        logger.error(f"Error merging companies: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>', methods=['DELETE'])
def delete_company(company_id):
    """Delete a company and all related data"""
    conn = None
    cur = None
    try:
        data = request.get_json(silent=True) or {}
        changed_by = data.get('changed_by', 'System')
        
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company info before deletion
        cur.execute("SELECT name, entity_type FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # Track what's being deleted
        deletions = []
        
        # Count related data
        cur.execute("SELECT COUNT(*) as count FROM company_founders WHERE company_id = %s", (company_id,))
        founder_count = cur.fetchone()['count']
        if founder_count > 0:
            deletions.append(f"{founder_count} co-founder link(s)")
        
        cur.execute("SELECT COUNT(*) as count FROM funding_rounds WHERE company_id = %s", (company_id,))
        funding_count = cur.fetchone()['count']
        if funding_count > 0:
            deletions.append(f"{funding_count} funding round(s)")
        
        cur.execute("SELECT COUNT(*) as count FROM vc_portfolio WHERE startup_id = %s OR vc_id = %s", (company_id, company_id))
        portfolio_count = cur.fetchone()['count']
        if portfolio_count > 0:
            deletions.append(f"{portfolio_count} investor relationship(s)")
        
        cur.execute("SELECT COUNT(*) as count FROM news_articles WHERE company_id = %s", (company_id,))
        news_count = cur.fetchone()['count']
        if news_count > 0:
            deletions.append(f"{news_count} news article(s)")
        
        cur.execute("SELECT COUNT(*) as count FROM change_logs WHERE company_id = %s", (company_id,))
        log_count = cur.fetchone()['count']
        if log_count > 0:
            deletions.append(f"{log_count} change log(s)")
        
        # Delete all related data
        cur.execute("DELETE FROM company_founders WHERE company_id = %s", (company_id,))
        cur.execute("DELETE FROM funding_rounds WHERE company_id = %s", (company_id,))
        cur.execute("DELETE FROM vc_portfolio WHERE startup_id = %s OR vc_id = %s", (company_id, company_id))
        cur.execute("DELETE FROM news_articles WHERE company_id = %s", (company_id,))
        cur.execute("DELETE FROM change_logs WHERE company_id = %s", (company_id,))
        cur.execute("DELETE FROM co_founder_change_logs WHERE change_description LIKE %s", (f'%company_id: {company_id}%',))
        
        # Delete the company itself
        cur.execute("DELETE FROM companies WHERE id = %s", (company_id,))
        
        conn.commit()
        
        deletion_summary = f"Deleted: {', '.join(deletions)}" if deletions else "No related data"
        
        return jsonify({
            'message': f"Successfully deleted '{company['name']}' ({company['entity_type']})",
            'deleted': {
                'company_id': company_id,
                'company_name': company['name'],
                'entity_type': company['entity_type'],
                'related_data': deletions
            },
            'summary': deletion_summary
        }), 200
        
    except Exception as e:
        logger.error(f"Error deleting company: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/validate-data', methods=['POST'])
def validate_company_data(company_id):
    """Manually validate funding rounds and investors using AI"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company details
        cur.execute("SELECT * FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # Get news articles for validation
        cur.execute("SELECT * FROM news_articles WHERE company_id = %s", (company_id,))
        news_articles = cur.fetchall()
        
        if not news_articles:
            return jsonify({'error': 'No news articles to validate against. Add news first.'}), 400
        
        from data_validator import validate_funding_round, validate_investor_relationship, validate_news_article
        
        validation_results = {
            'company_id': company_id,
            'company_name': company['name'],
            'news_articles_validated': 0,
            'news_articles_deleted': 0,
            'funding_rounds_validated': 0,
            'funding_rounds_deleted': 0,
            'investors_validated': 0,
            'investors_deleted': 0,
            'details': []
        }
        
        # Validate news articles first
        for article in news_articles:
            validation_results['news_articles_validated'] += 1
            is_valid, reason = validate_news_article(company['name'], dict(article))
            
            if not is_valid:
                # Delete irrelevant news article
                cur.execute("DELETE FROM news_articles WHERE id = %s", (article['id'],))
                validation_results['news_articles_deleted'] += 1
                validation_results['details'].append({
                    'type': 'news_article',
                    'action': 'deleted',
                    'data': article.get('title', 'Unknown title'),
                    'reason': reason
                })
                logger.info(f"Deleted irrelevant news article {article['id']}: {reason}")
        
        # Re-fetch remaining valid news articles for funding/investor validation
        cur.execute("SELECT * FROM news_articles WHERE company_id = %s", (company_id,))
        news_articles = cur.fetchall()
        
        # Validate funding rounds
        cur.execute("SELECT * FROM funding_rounds WHERE company_id = %s", (company_id,))
        funding_rounds = cur.fetchall()
        
        for fr in funding_rounds:
            validation_results['funding_rounds_validated'] += 1
            is_valid, reason = validate_funding_round(company['name'], dict(fr), news_articles)
            
            if not is_valid:
                # Delete invalid funding round
                cur.execute("DELETE FROM funding_rounds WHERE id = %s", (fr['id'],))
                validation_results['funding_rounds_deleted'] += 1
                validation_results['details'].append({
                    'type': 'funding_round',
                    'action': 'deleted',
                    'data': f"{fr['round_name']} - {fr['currency']} {fr['amount']}",
                    'reason': reason
                })
                logger.info(f"Deleted invalid funding round {fr['id']}: {reason}")
        
        # Validate investors
        cur.execute("""
            SELECT vp.id, vp.vc_id, c.name as investor_name, c.entity_type
            FROM vc_portfolio vp
            JOIN companies c ON vp.vc_id = c.id
            WHERE vp.startup_id = %s
        """, (company_id,))
        investors = cur.fetchall()
        
        for inv in investors:
            validation_results['investors_validated'] += 1
            is_valid, reason = validate_investor_relationship(
                company['name'], 
                inv['investor_name'], 
                inv['entity_type'],
                news_articles
            )
            
            if not is_valid:
                # Delete invalid investor relationship
                cur.execute("DELETE FROM vc_portfolio WHERE id = %s", (inv['id'],))
                validation_results['investors_deleted'] += 1
                validation_results['details'].append({
                    'type': 'investor',
                    'action': 'deleted',
                    'data': f"{inv['investor_name']} ({inv['entity_type']})",
                    'reason': reason
                })
                logger.info(f"Deleted invalid investor relationship {inv['id']}: {reason}")
        
        conn.commit()
        
        # Create summary message
        summary = f"Validation complete: "
        total_deleted = (validation_results['news_articles_deleted'] + 
                        validation_results['funding_rounds_deleted'] + 
                        validation_results['investors_deleted'])
        
        if total_deleted > 0:
            parts = []
            if validation_results['news_articles_deleted'] > 0:
                parts.append(f"{validation_results['news_articles_deleted']} news article(s)")
            if validation_results['funding_rounds_deleted'] > 0:
                parts.append(f"{validation_results['funding_rounds_deleted']} funding round(s)")
            if validation_results['investors_deleted'] > 0:
                parts.append(f"{validation_results['investors_deleted']} investor(s)")
            summary += f"Deleted {', '.join(parts)}"
        else:
            summary += "All data validated successfully, no deletions needed"
        
        validation_results['summary'] = summary
        
        return jsonify(validation_results), 200
        
    except Exception as e:
        logger.error(f"Error validating company data: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/extract-investment-thesis', methods=['POST'])
def extract_investment_thesis_endpoint(company_id):
    """Extract investment thesis for VCs and Angels"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company details
        cur.execute("SELECT * FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        # Check if entity_type includes VC or Angel (entity_type is now an array)
        entity_types = company['entity_type'] if isinstance(company['entity_type'], list) else [company['entity_type']]
        if not any(et in ['VC', 'Angel'] for et in entity_types):
            return jsonify({'error': 'Investment thesis extraction only available for VCs and Angels'}), 400
        
        # Get news articles
        cur.execute("SELECT * FROM news_articles WHERE company_id = %s", (company_id,))
        news_articles = cur.fetchall()
        
        # Check if we have news articles or website
        if not news_articles and not company.get('website_url'):
            return jsonify({'error': 'No news articles or website available. Please add news or a website URL first to extract investment thesis.'}), 400
        
        # Extract investment thesis
        thesis_result = extract_investment_thesis(
            company['name'],
            company['entity_type'],
            company.get('website_url'),
            news_articles
        )
        
        if not thesis_result:
            return jsonify({'error': 'Could not extract investment thesis. Try adding more news articles or updating the website URL.'}), 404
        
        # Update database
        cur.execute("""
            UPDATE companies 
            SET investment_thesis = %s, thesis_source = %s
            WHERE id = %s
        """, (thesis_result['investment_thesis'], thesis_result['thesis_source'], company_id))
        
        # Log the change
        changed_by = request.json.get('changed_by', 'AI Auto-Extract') if request.json else 'AI Auto-Extract'
        cur.execute("""
            INSERT INTO change_logs (company_id, changed_by, change_description)
            VALUES (%s, %s, %s)
        """, (company_id, changed_by, f"Investment thesis: AI-extracted from {thesis_result['thesis_source']}"))
        
        conn.commit()
        
        return jsonify({
            'investment_thesis': thesis_result['investment_thesis'],
            'thesis_source': thesis_result['thesis_source'],
            'themes': thesis_result.get('themes', [])
        }), 200
        
    except Exception as e:
        logger.error(f"Error extracting investment thesis: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/companies/<int:company_id>/reanalyze-news', methods=['POST'])
def reanalyze_company_news(company_id):
    """Re-analyze existing news articles for missed relationships"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get company and its news articles
        cur.execute("SELECT name FROM companies WHERE id = %s", (company_id,))
        company = cur.fetchone()
        if not company:
            return jsonify({'error': 'Company not found'}), 404
        
        cur.execute("""
            SELECT id, title, summary, url
            FROM news_articles
            WHERE company_id = %s
        """, (company_id,))
        news_articles = cur.fetchall()
        
        if not news_articles:
            return jsonify({'message': 'No news articles to analyze'}), 200
        
        # Use AI to detect relationships from all news summaries
        from openai import OpenAI
        import json
        import os
        
        client = OpenAI(api_key=os.environ.get('OPENAI_API_KEY'))
        
        combined_text = "\n\n".join([f"{article['title']}\n{article['summary']}" for article in news_articles])
        
        response = client.chat.completions.create(
            model="gpt-4o",
            messages=[
                {"role": "system", "content": "Extract investment/acquisition relationships from news. Respond with JSON only."},
                {"role": "user", "content": f"""Analyze these news articles about {company['name']} and extract ALL investment/acquisition relationships.

Look for:
- "Company X invested in Company Y"
- "Company X led funding round for Company Y"  
- "Company X acquired Company Y"
- "Company X launched/founded Company Y"
- "fresh funds from Company X"
- "funding from Company X"

=== NEWS ARTICLES ===
{combined_text}

Return JSON:
{{"relationships": [{{"investor": "Company Name", "portfolio_company": "{company['name']}", "relationship_type": "investment|acquisition|founding"}}]}}"""}
            ],
            temperature=0,
            max_tokens=2000,
            response_format={"type": "json_object"}
        )
        
        result = json.loads(response.choices[0].message.content)
        relationships = result.get('relationships', [])
        
        relationships_created = []
        
        for rel in relationships:
            investor_name = rel.get('investor')
            rel_type = rel.get('relationship_type', 'investment')
            
            if not investor_name:
                continue
            
            # Find or create investor company
            cur.execute("""
                SELECT id, name, entity_type FROM companies 
                WHERE LOWER(name) LIKE LOWER(%s)
                   OR LOWER(%s) = ANY(
                       SELECT LOWER(alias) FROM unnest(aliases) AS alias
                   )
            """, (f"%{investor_name}%", investor_name))
            investor = cur.fetchone()
            
            if not investor:
                # Create investor company
                entity_type = 'VC' if 'venture' in investor_name.lower() or 'capital' in investor_name.lower() else 'Venture Builder'
                cur.execute("""
                    INSERT INTO companies (name, entity_type, description_source)
                    VALUES (%s, %s, %s) RETURNING id, name
                """, (investor_name, [entity_type], 'News Re-analysis'))
                investor = cur.fetchone()
            
            # Check if relationship already exists
            cur.execute("""
                SELECT id FROM vc_portfolio 
                WHERE vc_id = %s AND startup_id = %s
            """, (investor['id'], company_id))
            
            if not cur.fetchone():
                # Create relationship
                cur.execute("""
                    INSERT INTO vc_portfolio (vc_id, startup_id)
                    VALUES (%s, %s)
                """, (investor['id'], company_id))
                
                # Log the relationship
                cur.execute("""
                    INSERT INTO change_logs (company_id, changed_by, change_description, old_values, new_values)
                    VALUES (%s, %s, %s, %s, %s)
                """, (
                    investor['id'],
                    'News Re-analysis',
                    f'{rel_type.capitalize()} relationship with {company["name"]} detected from news',
                    psycopg2.extras.Json({}),
                    psycopg2.extras.Json({
                        'relationship_type': rel_type,
                        'investor': investor_name,
                        'portfolio': company['name']
                    })
                ))
                
                relationships_created.append({
                    'investor': investor_name,
                    'portfolio': company['name'],
                    'type': rel_type
                })
        
        conn.commit()
        
        return jsonify({
            'message': f'Re-analyzed {len(news_articles)} news articles',
            'relationships_found': len(relationships_created),
            'relationships': relationships_created
        }), 200
        
    except Exception as e:
        logger.error(f"Error re-analyzing news: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/people/<int:person_id>/extract-linkedin', methods=['POST'])
def extract_person_linkedin(person_id):
    """Extract LinkedIn profile URL for a person using web search"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get person details
        cur.execute("SELECT * FROM co_founders WHERE id = %s", (person_id,))
        person = cur.fetchone()
        
        if not person:
            return jsonify({'error': 'Person not found'}), 404
        
        # Search for LinkedIn profile
        search_query = f'"{person["name"]}" LinkedIn profile'
        
        # Add company context if available
        cur.execute("""
            SELECT c.name as company_name
            FROM company_founders cf
            JOIN companies c ON cf.company_id = c.id
            WHERE cf.founder_id = %s
            LIMIT 1
        """, (person_id,))
        company_context = cur.fetchone()
        
        if company_context:
            search_query += f' {company_context["company_name"]}'
        
        logger.info(f"Searching for LinkedIn: {search_query}")
        
        # Use Brave Search API
        try:
            response = requests.get(
                "https://api.search.brave.com/res/v1/web/search",
                headers={
                    "Accept": "application/json",
                    "X-Subscription-Token": os.environ.get("BRAVE_SEARCH_API_KEY", "")
                },
                params={
                    "q": search_query,
                    "count": 10
                },
                timeout=10
            )
            
            if response.status_code == 200:
                results = response.json()
                linkedin_url = None
                
                # Look for LinkedIn URLs in search results
                for result in results.get("web", {}).get("results", []):
                    url = result.get("url", "")
                    if "linkedin.com/in/" in url.lower():
                        linkedin_url = url
                        break
                
                if not linkedin_url:
                    return jsonify({'error': 'LinkedIn profile not found in search results'}), 404
                
                # Update database
                cur.execute("""
                    UPDATE co_founders 
                    SET linkedin_url = %s
                    WHERE id = %s
                """, (linkedin_url, person_id))
                
                conn.commit()
                
                return jsonify({
                    'linkedin_url': linkedin_url,
                    'message': 'LinkedIn profile extracted successfully'
                }), 200
            else:
                return jsonify({'error': 'Web search failed'}), 500
                
        except Exception as e:
            logger.error(f"Web search error: {e}")
            return jsonify({'error': 'Failed to search for LinkedIn profile'}), 500
        
    except Exception as e:
        logger.error(f"Error extracting LinkedIn profile: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

@app.route('/api/people/<int:person_id>/clear-linkedin', methods=['DELETE'])
def clear_person_linkedin(person_id):
    """Clear LinkedIn profile URL for a person"""
    conn = None
    cur = None
    try:
        conn = get_db_connection()
        cur = conn.cursor(cursor_factory=RealDictCursor)
        
        # Get person details
        cur.execute("SELECT * FROM co_founders WHERE id = %s", (person_id,))
        person = cur.fetchone()
        
        if not person:
            return jsonify({'error': 'Person not found'}), 404
        
        old_linkedin_url = person.get('linkedin_url')
        
        if not old_linkedin_url:
            return jsonify({'message': 'No LinkedIn URL to clear'}), 200
        
        # Clear LinkedIn URL
        cur.execute("""
            UPDATE co_founders 
            SET linkedin_url = NULL
            WHERE id = %s
        """, (person_id,))
        
        conn.commit()
        
        logger.info(f"Cleared LinkedIn URL for person {person_id}: {old_linkedin_url}")
        
        return jsonify({
            'message': 'LinkedIn profile cleared successfully'
        }), 200
        
    except Exception as e:
        logger.error(f"Error clearing LinkedIn profile: {e}")
        if conn:
            conn.rollback()
        return jsonify({'error': str(e)}), 500
    finally:
        if cur:
            cur.close()
        if conn:
            conn.close()

if __name__ == '__main__':
    debug_mode = os.environ.get('FLASK_DEBUG', 'False').lower() == 'true'
    app.run(host='0.0.0.0', port=5000, debug=debug_mode)
