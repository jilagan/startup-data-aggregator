import requests
from bs4 import BeautifulSoup
import psycopg2
import os
import re
from urllib.parse import urljoin

class VCPortfolioScraper:
    def __init__(self):
        self.conn = psycopg2.connect(os.environ['DATABASE_URL'])
        self.cur = self.conn.cursor()
        
        # Philippine VC firms and their portfolio companies
        self.vc_data = {
            'Foxmont Capital Partners': {
                'companies': [
                    {'name': '1Export', 'url': 'https://www.1export.com', 'sector': 'Logistics'},
                    {'name': 'AHG Lab', 'url': 'https://ahglab.com', 'sector': 'E-commerce'},
                    {'name': 'Advance', 'url': 'https://advance.ph', 'sector': 'Fintech'},
                    {'name': 'Armada Brands', 'url': 'https://armadabrands.ph', 'sector': 'E-commerce'},
                    {'name': 'BeFit', 'url': 'https://befit.ph', 'sector': 'Fitness'},
                    {'name': 'Booky', 'url': 'https://booky.ph', 'sector': 'F&B Tech'},
                    {'name': 'Bounce', 'url': 'https://bounce.ph', 'sector': 'Media & Entertainment'},
                    {'name': 'Bravo Pizza', 'url': 'https://bravopizza.ph', 'sector': 'F&B Tech'},
                    {'name': 'Denarii', 'url': 'https://denarii.com', 'sector': 'Fintech'},
                    {'name': 'EDGE Tutor', 'url': 'https://edgetutor.com', 'sector': 'EdTech'},
                    {'name': 'Edamama', 'url': 'https://edamama.ph', 'sector': 'E-commerce'},
                    {'name': 'Etaily', 'url': 'https://etaily.market', 'sector': 'E-commerce'},
                    {'name': 'Expedock', 'url': 'https://expedock.com', 'sector': 'Logistics'},
                    {'name': 'HelixPay', 'url': 'https://helixpay.ph', 'sector': 'Fintech'},
                    {'name': 'Invesko', 'url': 'https://invesko.ph', 'sector': 'Fintech'},
                    {'name': "Kraver's Canteen", 'url': 'https://kravers.ph', 'sector': 'F&B Tech'},
                    {'name': 'Kumu', 'url': 'https://kumu.ph', 'sector': 'Media & Entertainment'},
                    {'name': 'Locad', 'url': 'https://www.locad.com', 'sector': 'Logistics'},
                    {'name': 'MedHyve', 'url': 'https://medhyve.com', 'sector': 'HealthTech'},
                    {'name': 'Mochi', 'url': 'https://mochi.ph', 'sector': 'B2B SaaS'},
                    {'name': 'Mosaic', 'url': 'https://mosaic.ph', 'sector': 'B2B SaaS'},
                    {'name': 'NextPay', 'url': 'https://nextpay.ph', 'sector': 'Fintech'},
                    {'name': 'Niv Della', 'url': 'https://nivdella.com', 'sector': 'E-commerce'},
                    {'name': 'Pickup Coffee', 'url': 'https://pickupcoffee.com', 'sector': 'F&B Tech'},
                    {'name': 'Prosperna', 'url': 'https://prosperna.com', 'sector': 'E-commerce'},
                    {'name': 'Colourette Cosmetics', 'url': 'https://colourette.ph', 'sector': 'E-commerce'},
                    {'name': 'Toki', 'url': 'https://toki.ph', 'sector': 'E-commerce'},
                ]
            },
            'Kickstart Ventures': {
                'companies': [
                    {'name': 'Skillshare', 'url': 'https://www.skillshare.com', 'sector': 'EdTech'},
                    {'name': 'Edamama', 'url': 'https://edamama.ph', 'sector': 'E-commerce'},
                    {'name': 'Coins.ph', 'url': 'https://coins.ph', 'sector': 'Fintech'},
                    {'name': 'Kumu', 'url': 'https://kumu.ph', 'sector': 'Media & Entertainment'},
                    {'name': 'Zalora Philippines', 'url': 'https://www.zalora.com.ph', 'sector': 'E-commerce'},
                    {'name': 'Pickup Coffee', 'url': 'https://pickupcoffee.com', 'sector': 'F&B Tech'},
                    {'name': 'Wattpad', 'url': 'https://www.wattpad.com', 'sector': 'Media & Entertainment'},
                    {'name': 'Xendit', 'url': 'https://www.xendit.co', 'sector': 'Fintech'},
                    {'name': 'Dialpad', 'url': 'https://www.dialpad.com', 'sector': 'B2B SaaS'},
                    {'name': 'SariSuki', 'url': 'https://sarisuki.com', 'sector': 'E-commerce'},
                    {'name': 'RuralNet', 'url': 'https://ruralnet.ph', 'sector': 'Fintech'},
                    {'name': 'Transcelestial', 'url': 'https://transcelestial.com', 'sector': 'Technology'},
                ]
            },
            'Manila Angel Investors Network (MAIN)': {
                'companies': [
                    {'name': 'Fortuna', 'url': 'https://fortuna.ph', 'sector': 'Fintech'},
                    {'name': 'Tabella', 'url': 'https://tabella.ph', 'sector': 'B2B SaaS'},
                    {'name': 'Taxumo', 'url': 'https://taxumo.com', 'sector': 'Fintech'},
                    {'name': 'Flowerstore', 'url': 'https://flowerstore.ph', 'sector': 'E-commerce'},
                    {'name': '1Export', 'url': 'https://www.1export.com', 'sector': 'Logistics'},
                    {'name': 'Gappify', 'url': 'https://gappify.com', 'sector': 'Technology'},
                    {'name': 'Kumu', 'url': 'https://kumu.ph', 'sector': 'Media & Entertainment'},
                    {'name': 'Aqwire', 'url': 'https://aqwire.io', 'sector': 'Fintech'},
                    {'name': 'LenderLink', 'url': 'https://lenderlink.ph', 'sector': 'Fintech'},
                    {'name': 'Shoppable Business', 'url': 'https://shoppable.ph', 'sector': 'E-commerce'},
                    {'name': 'Many Touches', 'url': 'https://manytouches.com', 'sector': 'Technology'},
                ]
            },
            'ICCP SBI Venture Partners': {
                'companies': [
                    {'name': 'Propseller', 'url': 'https://propseller.ph', 'sector': 'PropTech'},
                    {'name': 'PayMongo', 'url': 'https://paymongo.com', 'sector': 'Fintech'},
                    {'name': 'Grosari', 'url': 'https://grosari.com', 'sector': 'E-commerce'},
                    {'name': 'Biolmagene', 'url': 'https://biolmagene.com', 'sector': 'HealthTech'},
                ]
            },
            'Kaya Founders': {
                'companies': [
                    {'name': 'Various Portfolio Companies', 'url': 'https://www.kayafounders.com', 'sector': 'Various'},
                ]
            }
        }
    
    def scrape_and_save_all(self):
        total_added = 0
        
        for vc_name, vc_info in self.vc_data.items():
            print(f"\nProcessing {vc_name} portfolio...")
            
            for company in vc_info['companies']:
                try:
                    if self.save_company(company, vc_name):
                        total_added += 1
                except Exception as e:
                    print(f"Error saving {company['name']}: {str(e)}")
                    continue
        
        self.conn.commit()
        print(f"\n✅ Total companies added: {total_added}")
        return total_added
    
    def save_company(self, company_data, vc_name):
        # Check if company already exists (check name, aliases, and website)
        self.cur.execute("""
            SELECT id FROM companies WHERE name = %s OR %s = ANY(aliases) OR website_url = %s
        """, (company_data['name'], company_data['name'], company_data['url']))
        
        if self.cur.fetchone():
            print(f"⏭️  {company_data['name']} already exists, skipping")
            return False
        
        # Insert company
        self.cur.execute("""
            INSERT INTO companies (name, sector, website_url, source, country)
            VALUES (%s, %s, %s, %s, %s)
            RETURNING id
        """, (
            company_data['name'],
            company_data['sector'],
            company_data['url'],
            f"VC: {vc_name}",
            'Philippines'
        ))
        
        company_id = self.cur.fetchone()[0]
        print(f"✅ Added: {company_data['name']} ({company_data['sector']}) - {company_data['url']}")
        
        return True
    
    def close(self):
        self.cur.close()
        self.conn.close()

if __name__ == '__main__':
    scraper = VCPortfolioScraper()
    scraper.scrape_and_save_all()
    scraper.close()
