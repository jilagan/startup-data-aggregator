let companies = [];
let currentFilters = {
    search: '',
    sector: '',
    funding_stage: '',
    entity_type: ''
};

async function loadStats() {
    try {
        const response = await fetch('/api/stats');
        const stats = await response.json();
        
        document.getElementById('total-companies').textContent = stats.total_companies;
        document.getElementById('total-vcs').textContent = stats.total_vcs;
        document.getElementById('total-angels').textContent = stats.total_angels;
        document.getElementById('total-sectors').textContent = stats.total_sectors;
    } catch (error) {
        console.error('Error loading stats:', error);
    }
}

async function loadCompanies() {
    try {
        const params = new URLSearchParams();
        if (currentFilters.search) params.append('search', currentFilters.search);
        if (currentFilters.sector) params.append('sector', currentFilters.sector);
        if (currentFilters.funding_stage) params.append('funding_stage', currentFilters.funding_stage);
        if (currentFilters.entity_type) params.append('entity_type', currentFilters.entity_type);
        
        const response = await fetch(`/api/companies?${params}`);
        companies = await response.json();
        
        renderCompanies();
    } catch (error) {
        console.error('Error loading companies:', error);
        document.getElementById('companies-grid').innerHTML = 
            '<div class="loading">Error loading companies. Please try again.</div>';
    }
}

function renderCompanies() {
    const grid = document.getElementById('companies-grid');
    
    if (companies.length === 0) {
        grid.innerHTML = '<div class="loading">No companies found. Try adjusting your filters or run the scraper to collect data.</div>';
        return;
    }
    
    grid.innerHTML = companies.map(company => `
        <div class="company-card" onclick="showCompanyDetails(${company.id})">
            <h3>${company.name}</h3>
            <p>${company.description ? company.description.substring(0, 150) + '...' : 'No description available'}</p>
            <div class="company-meta">
                ${company.entity_type ? `<span class="badge badge-entity-type">${company.entity_type}</span>` : ''}
                ${company.sector ? `<span class="badge badge-sector">${company.sector}</span>` : ''}
                ${company.funding_stage ? `<span class="badge badge-funding">${company.funding_stage}</span>` : ''}
                ${company.year_founded ? `<span class="badge badge-year">Founded ${company.year_founded}</span>` : ''}
                ${company.source ? `<span class="badge badge-source">Source: ${company.source}</span>` : ''}
                ${company.website_url ? `<a href="${company.website_url}" target="_blank" onclick="event.stopPropagation()" class="badge badge-link">🔗 Website</a>` : ''}
            </div>
        </div>
    `).join('');
}

async function showCompanyDetails(companyId) {
    try {
        const response = await fetch(`/api/companies/${companyId}`);
        const company = await response.json();
        
        let detailsHTML = `
            <h2>${company.name}</h2>
            <div class="detail-section">
                <h4>Description</h4>
                <p>${company.description || 'No description available'}</p>
            </div>
        `;
        
        if (company.year_founded || company.sector || company.funding_stage) {
            detailsHTML += `
                <div class="detail-section">
                    <h4>Company Information</h4>
                    <p>
                        ${company.year_founded ? `<strong>Founded:</strong> ${company.year_founded}<br>` : ''}
                        ${company.sector ? `<strong>Sector:</strong> ${company.sector}<br>` : ''}
                        ${company.funding_stage ? `<strong>Funding Stage:</strong> ${company.funding_stage}<br>` : ''}
                        ${company.projected_valuation ? `<strong>Projected Valuation:</strong> $${company.projected_valuation}M<br>` : ''}
                        ${company.country || company.city ? `<strong>Location:</strong> ${[company.city, company.region, company.country].filter(x => x).join(', ')}<br>` : ''}
                        ${company.website_url ? `<strong>Website:</strong> <a href="${company.website_url}" target="_blank">${company.website_url}</a><br>` : ''}
                        ${company.source ? `<strong>Source:</strong> ${company.source}` : ''}
                    </p>
                </div>
            `;
        }
        
        if (company.founders && company.founders.length > 0 && company.founders[0].id) {
            detailsHTML += `
                <div class="detail-section">
                    <h4>Co-Founders</h4>
                    <ul class="founder-list">
                        ${company.founders.map(founder => `
                            <li>
                                <strong>${founder.name}</strong>
                                ${founder.title ? ` - ${founder.title}` : ''}
                                ${founder.bio ? `<br><small>${founder.bio}</small>` : ''}
                            </li>
                        `).join('')}
                    </ul>
                </div>
            `;
        }
        
        if (company.funding_rounds && company.funding_rounds.length > 0 && company.funding_rounds[0].round_name) {
            detailsHTML += `
                <div class="detail-section">
                    <h4>Funding History</h4>
                    <ul class="funding-list">
                        ${company.funding_rounds.map(round => `
                            <li>
                                <strong>${round.round_name || 'Funding Round'}</strong>
                                ${round.amount ? ` - ${round.currency || '$'}${round.amount}M` : ''}
                                ${round.round_date ? `<br><small>Date: ${round.round_date}</small>` : ''}
                                ${round.investors ? `<br><small>Investors: ${round.investors}</small>` : ''}
                            </li>
                        `).join('')}
                    </ul>
                </div>
            `;
        }
        
        document.getElementById('company-details').innerHTML = detailsHTML;
        document.getElementById('company-modal').style.display = 'block';
    } catch (error) {
        console.error('Error loading company details:', error);
    }
}

document.getElementById('search').addEventListener('input', (e) => {
    currentFilters.search = e.target.value;
    loadCompanies();
});

document.getElementById('sector-filter').addEventListener('change', (e) => {
    currentFilters.sector = e.target.value;
    loadCompanies();
});

document.getElementById('funding-filter').addEventListener('change', (e) => {
    currentFilters.funding_stage = e.target.value;
    loadCompanies();
});

document.getElementById('entity-type-filter').addEventListener('change', (e) => {
    currentFilters.entity_type = e.target.value;
    loadCompanies();
});

document.querySelector('.close').addEventListener('click', () => {
    document.getElementById('company-modal').style.display = 'none';
});

document.querySelector('.close-add').addEventListener('click', () => {
    document.getElementById('add-modal').style.display = 'none';
});

document.getElementById('add-company-btn').addEventListener('click', () => {
    document.getElementById('add-modal').style.display = 'block';
});

document.getElementById('cancel-add').addEventListener('click', () => {
    document.getElementById('add-modal').style.display = 'none';
});

document.getElementById('add-company-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const companyData = {
        name: document.getElementById('company-name').value,
        description: document.getElementById('company-description').value,
        year_founded: document.getElementById('company-year').value ? parseInt(document.getElementById('company-year').value) : null,
        sector: document.getElementById('company-sector').value,
        funding_stage: document.getElementById('company-funding').value,
        website_url: document.getElementById('company-url').value
    };
    
    try {
        const response = await fetch('/api/companies', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(companyData)
        });
        
        if (response.ok) {
            document.getElementById('add-modal').style.display = 'none';
            document.getElementById('add-company-form').reset();
            loadCompanies();
            loadStats();
        } else {
            alert('Error adding company. Please try again.');
        }
    } catch (error) {
        console.error('Error adding company:', error);
        alert('Error adding company. Please try again.');
    }
});

window.onclick = (event) => {
    if (event.target.classList.contains('modal')) {
        event.target.style.display = 'none';
    }
};

loadStats();
loadCompanies();
