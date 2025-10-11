import psycopg2
import os
import re

conn = psycopg2.connect(os.environ['DATABASE_URL'])
cur = conn.cursor()

# Get all startups with VC sources
cur.execute("""
    SELECT id, name, source 
    FROM companies 
    WHERE source LIKE 'VC:%' AND entity_type = 'Startup'
""")
startups = cur.fetchall()

# Get all VCs
cur.execute("""
    SELECT id, name 
    FROM companies 
    WHERE entity_type IN ('VC', 'Angel')
""")
vcs = {name: vc_id for vc_id, name in cur.fetchall()}

# Create VC-Startup relationships
relationships_added = 0
for startup_id, startup_name, source in startups:
    # Extract VC name from source field (format: "VC: VC Name")
    if source and source.startswith('VC: '):
        vc_name = source[4:]  # Remove "VC: " prefix
        
        if vc_name in vcs:
            vc_id = vcs[vc_name]
            
            # Insert relationship
            try:
                cur.execute("""
                    INSERT INTO vc_portfolio (vc_id, startup_id)
                    VALUES (%s, %s)
                    ON CONFLICT (vc_id, startup_id) DO NOTHING
                """, (vc_id, startup_id))
                
                if cur.rowcount > 0:
                    relationships_added += 1
                    print(f"✅ Linked {vc_name} -> {startup_name}")
            except Exception as e:
                print(f"Error linking {vc_name} -> {startup_name}: {e}")
                continue

conn.commit()
print(f"\n✅ Total relationships created: {relationships_added}")

cur.close()
conn.close()
