import os
from flask import Flask, jsonify, request, render_template
from flask_cors import CORS
import psycopg2
from psycopg2.extras import RealDictCursor
from datetime import datetime

app = Flask(__name__)
CORS(app)

def get_db_connection():
    conn = psycopg2.connect(os.environ['DATABASE_URL'])
    return conn

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/companies', methods=['GET'])
def get_companies():
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    
    sector = request.args.get('sector')
    funding_stage = request.args.get('funding_stage')
    search = request.args.get('search')
    
    query = """
        SELECT c.*, 
               COALESCE(json_agg(DISTINCT jsonb_build_object('id', cf.id, 'name', cf.name, 'title', cf.title)) 
                   FILTER (WHERE cf.id IS NOT NULL), '[]') as founders,
               COALESCE(json_agg(DISTINCT jsonb_build_object('round_name', fr.round_name, 'amount', fr.amount, 
                   'currency', fr.currency, 'round_date', fr.round_date, 'investors', fr.investors)) 
                   FILTER (WHERE fr.id IS NOT NULL), '[]') as funding_rounds
        FROM companies c
        LEFT JOIN company_founders cfr ON c.id = cfr.company_id
        LEFT JOIN co_founders cf ON cfr.founder_id = cf.id
        LEFT JOIN funding_rounds fr ON c.id = fr.company_id
        WHERE 1=1
    """
    params = []
    
    if sector:
        query += " AND c.sector ILIKE %s"
        params.append(f'%{sector}%')
    
    if funding_stage:
        query += " AND c.funding_stage ILIKE %s"
        params.append(f'%{funding_stage}%')
    
    if search:
        query += " AND (c.name ILIKE %s OR c.description ILIKE %s)"
        params.append(f'%{search}%')
        params.append(f'%{search}%')
    
    query += " GROUP BY c.id ORDER BY c.created_at DESC"
    
    cur.execute(query, params)
    companies = cur.fetchall()
    
    cur.close()
    conn.close()
    
    return jsonify(companies)

@app.route('/api/companies/<int:company_id>', methods=['GET'])
def get_company(company_id):
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    
    cur.execute("""
        SELECT c.*, 
               COALESCE(json_agg(DISTINCT jsonb_build_object('id', cf.id, 'name', cf.name, 'title', cf.title, 'bio', cf.bio)) 
                   FILTER (WHERE cf.id IS NOT NULL), '[]') as founders,
               COALESCE(json_agg(DISTINCT jsonb_build_object('id', fr.id, 'round_name', fr.round_name, 'amount', fr.amount, 
                   'currency', fr.currency, 'round_date', fr.round_date, 'investors', fr.investors)) 
                   FILTER (WHERE fr.id IS NOT NULL), '[]') as funding_rounds
        FROM companies c
        LEFT JOIN company_founders cfr ON c.id = cfr.company_id
        LEFT JOIN co_founders cf ON cfr.founder_id = cf.id
        LEFT JOIN funding_rounds fr ON c.id = fr.company_id
        WHERE c.id = %s
        GROUP BY c.id
    """, (company_id,))
    
    company = cur.fetchone()
    
    cur.close()
    conn.close()
    
    if company:
        return jsonify(company)
    return jsonify({'error': 'Company not found'}), 404

@app.route('/api/companies', methods=['POST'])
def add_company():
    data = request.json
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    
    cur.execute("""
        INSERT INTO companies (name, description, year_founded, sector, funding_stage, 
                               projected_valuation, website_url, source)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        RETURNING id
    """, (
        data.get('name'),
        data.get('description'),
        data.get('year_founded'),
        data.get('sector'),
        data.get('funding_stage'),
        data.get('projected_valuation'),
        data.get('website_url'),
        data.get('source', 'manual')
    ))
    
    company_id = cur.fetchone()['id']
    
    if 'founders' in data and data['founders']:
        for founder in data['founders']:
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
                round_data.get('round_date'),
                round_data.get('investors')
            ))
    
    conn.commit()
    cur.close()
    conn.close()
    
    return jsonify({'id': company_id, 'message': 'Company added successfully'}), 201

@app.route('/api/stats', methods=['GET'])
def get_stats():
    conn = get_db_connection()
    cur = conn.cursor(cursor_factory=RealDictCursor)
    
    cur.execute("SELECT COUNT(*) as total_companies FROM companies")
    total_companies = cur.fetchone()['total_companies']
    
    cur.execute("SELECT COUNT(DISTINCT sector) as total_sectors FROM companies WHERE sector IS NOT NULL")
    total_sectors = cur.fetchone()['total_sectors']
    
    cur.execute("SELECT sector, COUNT(*) as count FROM companies WHERE sector IS NOT NULL GROUP BY sector ORDER BY count DESC LIMIT 5")
    top_sectors = cur.fetchall()
    
    cur.execute("SELECT funding_stage, COUNT(*) as count FROM companies WHERE funding_stage IS NOT NULL GROUP BY funding_stage ORDER BY count DESC")
    funding_stages = cur.fetchall()
    
    cur.close()
    conn.close()
    
    return jsonify({
        'total_companies': total_companies,
        'total_sectors': total_sectors,
        'top_sectors': top_sectors,
        'funding_stages': funding_stages
    })

if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000, debug=True)
