let companies = [];
let currentCompanyId = null;
let currentFilters = {
    search: '',
    sector: '',
    funding_stage: '',
    entity_type: '',
    country: ''
};
let allSectors = []; // Store sectors globally for reuse

async function loadStats() {
    try {
        const response = await fetch('/api/stats');
        const stats = await response.json();
        
        document.getElementById('total-companies').textContent = stats.total_companies;
        document.getElementById('total-vcs').textContent = stats.total_vcs;
        document.getElementById('total-angels').textContent = stats.total_angels;
        document.getElementById('total-sectors').textContent = stats.total_sectors;
        
        // Store sectors globally and populate dropdowns
        if (stats.all_sectors && stats.all_sectors.length > 0) {
            allSectors = stats.all_sectors;
            
            // Populate sector filter dropdown
            const sectorFilter = document.getElementById('sector-filter');
            const currentValue = sectorFilter.value;
            
            sectorFilter.innerHTML = '<option value="">All Sectors</option>' + 
                allSectors.map(sector => 
                    `<option value="${sector}">${sector}</option>`
                ).join('');
            
            if (currentValue && allSectors.includes(currentValue)) {
                sectorFilter.value = currentValue;
            }
            
            // Populate edit modal sector dropdown
            populateEditSectorDropdown();
        }
    } catch (error) {
        console.error('Error loading stats:', error);
    }
}

function populateEditSectorDropdown() {
    const editSectorSelect = document.getElementById('edit-company-sector');
    if (editSectorSelect && allSectors.length > 0) {
        // Store current selection
        const currentSelections = Array.from(editSectorSelect.selectedOptions).map(opt => opt.value);
        
        // Populate with dynamic sectors
        editSectorSelect.innerHTML = allSectors.map(sector => 
            `<option value="${sector}">${sector}</option>`
        ).join('');
        
        // Restore selections
        Array.from(editSectorSelect.options).forEach(option => {
            option.selected = currentSelections.includes(option.value);
        });
    }
}

async function loadCompanies() {
    try {
        const params = new URLSearchParams();
        if (currentFilters.search) params.append('search', currentFilters.search);
        if (currentFilters.sector) params.append('sector', currentFilters.sector);
        if (currentFilters.funding_stage) params.append('funding_stage', currentFilters.funding_stage);
        if (currentFilters.entity_type) params.append('entity_type', currentFilters.entity_type);
        if (currentFilters.country) params.append('country', currentFilters.country);
        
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
                ${company.entity_type ? 
                    (Array.isArray(company.entity_type) ? 
                        company.entity_type.map(type => 
                            `<span class="entity-badge entity-${type.toLowerCase().replace(/ /g, '-')}">${type}</span>`
                        ).join(' ') : 
                        `<span class="entity-badge entity-${company.entity_type.toLowerCase().replace(/ /g, '-')}">${company.entity_type}</span>`
                    ) : ''}
                ${company.sector ? (Array.isArray(company.sector) 
                    ? company.sector.map(s => `<span class="badge badge-sector">${s}</span>`).join(' ')
                    : `<span class="badge badge-sector">${company.sector}</span>`) : ''}
                ${company.funding_stage ? `<span class="badge badge-funding">${company.funding_stage}</span>` : ''}
                ${company.year_founded ? `<span class="badge badge-year">Founded ${company.year_founded}</span>` : ''}
                ${company.vcs && company.vcs.length > 0 && company.vcs[0].id ? 
                    company.vcs.map(vc => {
                        const isAngel = Array.isArray(vc.entity_type) ? vc.entity_type.includes('Angel') : vc.entity_type === 'Angel';
                        return `<span class="badge badge-vc-investor">${isAngel ? '👼' : '💼'} ${vc.name}</span>`;
                    }).join(' ') : ''}
                ${company.website_url ? `<a href="${company.website_url}" target="_blank" onclick="event.stopPropagation()" class="badge badge-link">🔗 Website</a>` : ''}
            </div>
        </div>
    `).join('');
}

async function findAndOpenCompany(companyName) {
    try {
        // Search for company by name or alias
        const response = await fetch(`/api/companies?search=${encodeURIComponent(companyName)}`);
        const results = await response.json();
        
        if (!results || results.length === 0) {
            alert(`Company "${companyName}" not found in database`);
            return;
        }
        
        // Find exact match first (case-insensitive)
        let company = results.find(c => c.name.toLowerCase() === companyName.toLowerCase());
        
        // If no exact match, check aliases
        if (!company) {
            company = results.find(c => 
                c.aliases && Array.isArray(c.aliases) && 
                c.aliases.some(alias => alias.toLowerCase() === companyName.toLowerCase())
            );
        }
        
        // If still no match, just use first result
        if (!company) {
            company = results[0];
        }
        
        // Open the company detail page
        showCompanyDetails(company.id);
    } catch (error) {
        console.error('Error finding company:', error);
        alert(`Error searching for company: ${error.message}`);
    }
}

async function showCompanyDetails(companyId) {
    currentCompanyId = companyId; // Track current company for refreshes
    try {
        const response = await fetch(`/api/companies/${companyId}`);
        const company = await response.json();
        
        let detailsHTML = `
            <h2>${company.name}
                <button onclick="showEditModal(${company.id})" class="btn btn-edit" style="float: right; margin-left: 10px;">✏️ Edit</button>
                <button onclick="showMergeModal(${company.id}, '${company.name.replace(/'/g, "\\'")}')" class="btn btn-edit" style="float: right; margin-left: 10px; background: #e67e22;">🔗 Merge</button>
                <button onclick="deleteCompany(${company.id}, '${company.name.replace(/'/g, "\\'")}')" class="btn btn-delete" style="float: right; margin-left: 10px; background: #e74c3c;">🗑️ Delete</button>
                <button onclick="validateCompanyData(${company.id})" class="btn btn-edit" style="float: right; margin-left: 10px; background: #9b59b6;">🔍 Validate Data</button>
                <a href="/api/companies/${company.id}/export-pdf" download class="btn btn-edit" style="float: right; background: #27ae60; color: white; text-decoration: none;">📄 Export PDF</a>
            </h2>
            ${company.website_url ? `
                <div style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); padding: 15px; border-radius: 8px; margin-bottom: 20px;">
                    <div style="display: flex; align-items: center; justify-content: space-between;">
                        <div style="color: white;">
                            <strong>✨ Auto-Enrich Company Data</strong>
                            <p style="margin: 5px 0 0 0; font-size: 0.9em; opacity: 0.9;">Extract all missing information (description, key people, contact info, etc.) in one click</p>
                        </div>
                        <button onclick="enrichAll(${company.id})" class="btn" style="background: white; color: #667eea; font-weight: bold; font-size: 1.1em; padding: 12px 24px;">🤖 Enrich All</button>
                    </div>
                </div>
            ` : ''}
            ${!company.website_url ? `
                <div class="enrich-section" style="background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); padding: 15px; border-radius: 8px; margin-bottom: 20px;">
                    <div style="display: flex; align-items: center; justify-content: space-between;">
                        <div style="color: white;">
                            <strong>🔍 Missing Information</strong>
                            <p style="margin: 5px 0 0 0; font-size: 0.9em; opacity: 0.9;">Search the web to find website, description, address, and contact info</p>
                        </div>
                        <button onclick="webSearchEnrich(${company.id})" class="btn" style="background: white; color: #667eea; font-weight: bold;">🌐 Search Web</button>
                    </div>
                </div>
            ` : ''}
            <div class="enrich-section">
                <h4>
                    📝 Description
                    ${company.website_url ? `<button onclick="extractDescription(${company.id}, '${company.description ? company.description.replace(/'/g, "\\'") : ''}')" class="btn btn-enrich">🤖 Extract</button>` : ''}
                </h4>
                <p>${company.description || 'No description available'}</p>
                ${company.website_url ? '<small>Extract or update description from company website using AI</small>' : ''}
            </div>
        `;
        
        // Add Mission and Vision sections
        if (company.mission || company.vision) {
            detailsHTML += `
                <div class="detail-section" style="background: #f0f7ff; border-left: 4px solid #2196F3; padding: 15px; border-radius: 4px; margin-bottom: 15px;">
                    ${company.mission ? `
                        <h4 style="color: #1976D2; margin-bottom: 10px;">🎯 Mission</h4>
                        <p style="color: #333; margin-bottom: ${company.vision ? '15px' : '0'};">${company.mission}</p>
                    ` : ''}
                    ${company.vision ? `
                        <h4 style="color: #1976D2; margin-bottom: 10px;">🔭 Vision</h4>
                        <p style="color: #333; margin: 0;">${company.vision}</p>
                    ` : ''}
                </div>
            `;
        }
        
        // Add Financial Highlights section
        if (company.financial_highlights && Object.keys(company.financial_highlights).length > 0) {
            const fh = company.financial_highlights;
            detailsHTML += `
                <div class="detail-section" style="background: #f0fdf4; border-left: 4px solid #10b981; padding: 15px; border-radius: 4px; margin-bottom: 15px;">
                    <h4 style="color: #059669; margin-bottom: 10px;">💰 Financial Highlights</h4>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: 15px;">
                        ${fh.revenue ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Revenue</div>
                                <div style="font-size: 16px; font-weight: 600; color: #059669;">${fh.revenue}</div>
                            </div>
                        ` : ''}
                        ${fh.funding ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Funding</div>
                                <div style="font-size: 16px; font-weight: 600; color: #059669;">${fh.funding}</div>
                            </div>
                        ` : ''}
                        ${fh.valuation ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Valuation</div>
                                <div style="font-size: 16px; font-weight: 600; color: #059669;">${fh.valuation}</div>
                            </div>
                        ` : ''}
                        ${fh.growth_metrics ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Growth</div>
                                <div style="font-size: 16px; font-weight: 600; color: #059669;">${fh.growth_metrics}</div>
                            </div>
                        ` : ''}
                    </div>
                    ${fh.other_metrics && Object.keys(fh.other_metrics).length > 0 ? `
                        <div style="margin-top: 10px;">
                            ${Object.entries(fh.other_metrics).map(([key, value]) => `
                                <p style="margin: 5px 0;"><strong>${key}:</strong> ${value}</p>
                            `).join('')}
                        </div>
                    ` : ''}
                </div>
            `;
        }
        
        // Add Target Market section
        if (company.target_market) {
            detailsHTML += `
                <div class="detail-section" style="background: #fef3c7; border-left: 4px solid #f59e0b; padding: 15px; border-radius: 4px; margin-bottom: 15px;">
                    <h4 style="color: #d97706; margin-bottom: 10px;">🎯 Target Market</h4>
                    <p style="color: #333; margin: 0;">${company.target_market}</p>
                </div>
            `;
        }
        
        // Add Board Members section
        if (company.board_members && Array.isArray(company.board_members) && company.board_members.length > 0) {
            detailsHTML += `
                <div class="detail-section" style="background: #f3e8ff; border-left: 4px solid #9333ea; padding: 15px; border-radius: 4px; margin-bottom: 15px;">
                    <h4 style="color: #7c3aed; margin-bottom: 10px;">👔 Board of Directors</h4>
                    <ul style="margin: 0; padding-left: 20px;">
                        ${company.board_members.map(member => `
                            <li style="margin: 8px 0;">
                                <strong>${member.name}</strong> ${member.title ? `- ${member.title}` : ''}
                                ${member.background ? `<br><small style="color: #666;">${member.background}</small>` : ''}
                            </li>
                        `).join('')}
                    </ul>
                </div>
            `;
        }
        
        // Add Top Customers section
        if (company.top_customers && company.top_customers.length > 0) {
            detailsHTML += `
                <div class="detail-section" style="background: #fce7f3; border-left: 4px solid #ec4899; padding: 15px; border-radius: 4px; margin-bottom: 15px;">
                    <h4 style="color: #db2777; margin-bottom: 10px;">🏢 Top Customers</h4>
                    <div style="display: flex; flex-wrap: wrap; gap: 8px;">
                        ${company.top_customers.map(customer => `
                            <span style="background: #fff; padding: 6px 12px; border-radius: 16px; border: 1px solid #f9a8d4; color: #db2777; font-size: 14px;">${customer}</span>
                        `).join('')}
                    </div>
                </div>
            `;
        }
        
        // Add Partnerships section
        if (company.partnerships && company.partnerships.length > 0) {
            detailsHTML += `
                <div class="detail-section" style="background: #e0f2fe; border-left: 4px solid #0ea5e9; padding: 15px; border-radius: 4px; margin-bottom: 15px;">
                    <h4 style="color: #0284c7; margin-bottom: 10px;">🤝 Strategic Partnerships</h4>
                    <div style="display: flex; flex-wrap: wrap; gap: 8px;">
                        ${company.partnerships.map(partner => `
                            <span style="background: #fff; padding: 6px 12px; border-radius: 16px; border: 1px solid #7dd3fc; color: #0284c7; font-size: 14px;">${partner}</span>
                        `).join('')}
                    </div>
                </div>
            `;
        }
        
        // Add VC Statistics section for VCs and Angels
        const entityTypes = Array.isArray(company.entity_type) ? company.entity_type : [company.entity_type];
        if ((entityTypes.includes('VC') || entityTypes.includes('Angel')) && 
            (company.aum || company.fund_size || company.check_size || 
             (company.investment_stages && company.investment_stages.length > 0) ||
             (company.geographic_focus && company.geographic_focus.length > 0) ||
             company.investments_per_year || company.exit_count ||
             (company.notable_exits && company.notable_exits.length > 0))) {
            detailsHTML += `
                <div class="detail-section" style="background: #ede9fe; border-left: 4px solid #8b5cf6; padding: 15px; border-radius: 4px; margin-bottom: 15px;">
                    <h4 style="color: #7c3aed; margin-bottom: 10px;">📊 VC Statistics</h4>
                    <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(250px, 1fr)); gap: 15px;">
                        ${company.aum ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Assets Under Management</div>
                                <div style="font-size: 16px; font-weight: 600; color: #7c3aed;">${company.aum}</div>
                            </div>
                        ` : ''}
                        ${company.fund_size ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Fund Size</div>
                                <div style="font-size: 16px; font-weight: 600; color: #7c3aed;">${company.fund_size}</div>
                            </div>
                        ` : ''}
                        ${company.check_size ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Typical Check Size</div>
                                <div style="font-size: 16px; font-weight: 600; color: #7c3aed;">${company.check_size}</div>
                            </div>
                        ` : ''}
                        ${company.investments_per_year ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Investments Per Year</div>
                                <div style="font-size: 16px; font-weight: 600; color: #7c3aed;">${company.investments_per_year}</div>
                            </div>
                        ` : ''}
                        ${company.exit_count ? `
                            <div>
                                <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Total Exits</div>
                                <div style="font-size: 16px; font-weight: 600; color: #7c3aed;">${company.exit_count}</div>
                            </div>
                        ` : ''}
                    </div>
                    ${company.investment_stages && company.investment_stages.length > 0 ? `
                        <div style="margin-top: 15px;">
                            <div style="font-size: 12px; color: #6c757d; margin-bottom: 8px;">Investment Stages</div>
                            <div style="display: flex; flex-wrap: wrap; gap: 8px;">
                                ${company.investment_stages.map(stage => `
                                    <span style="background: #fff; padding: 6px 12px; border-radius: 16px; border: 1px solid #c4b5fd; color: #7c3aed; font-size: 14px;">${stage}</span>
                                `).join('')}
                            </div>
                        </div>
                    ` : ''}
                    ${company.geographic_focus && company.geographic_focus.length > 0 ? `
                        <div style="margin-top: 15px;">
                            <div style="font-size: 12px; color: #6c757d; margin-bottom: 8px;">Geographic Focus</div>
                            <div style="display: flex; flex-wrap: wrap; gap: 8px;">
                                ${company.geographic_focus.map(region => `
                                    <span style="background: #fff; padding: 6px 12px; border-radius: 16px; border: 1px solid #c4b5fd; color: #7c3aed; font-size: 14px;">🌍 ${region}</span>
                                `).join('')}
                            </div>
                        </div>
                    ` : ''}
                    ${company.notable_exits && company.notable_exits.length > 0 ? `
                        <div style="margin-top: 15px;">
                            <div style="font-size: 12px; color: #6c757d; margin-bottom: 8px;">Notable Exits</div>
                            <ul style="margin: 0; padding-left: 20px;">
                                ${company.notable_exits.map(exit => `
                                    <li style="margin: 4px 0; color: #333;">${exit}</li>
                                `).join('')}
                            </ul>
                        </div>
                    ` : ''}
                </div>
            `;
        }
        
        // Add Investment Thesis section for VCs and Angels
        if (entityTypes.includes('VC') || entityTypes.includes('Angel')) {
            detailsHTML += `
                <div class="enrich-section">
                    <h4>
                        💡 Investment Thesis & Focus
                        ${company.website_url ? `<button onclick="extractInvestmentThesis(${company.id})" class="btn btn-enrich">🤖 Extract</button>` : ''}
                    </h4>
                    <p>${company.investment_thesis || 'No investment thesis available'}</p>
                    ${company.thesis_source ? `<small style="color: #666;">Source: ${company.thesis_source}</small><br>` : ''}
                    ${company.website_url ? '<small>Extract investment focus and themes from website, news, and web search using AI</small>' : ''}
                </div>
            `;
        }
        
        if (company.year_founded || company.sector || company.funding_stage || company.entity_type || company.source_article_url) {
            detailsHTML += `
                <div class="detail-section">
                    <h4>Company Information</h4>
                    <p>
                        ${company.entity_type ? `<strong>Type:</strong> ${Array.isArray(company.entity_type) ? company.entity_type.join(' + ') : company.entity_type}<br>` : ''}
                        ${company.aliases && company.aliases.length > 0 ? `<strong>Also known as:</strong> <span style="color: #6c757d; font-style: italic;">${company.aliases.join(', ')}</span><br>` : ''}
                        ${company.year_founded ? `<strong>Founded:</strong> ${company.year_founded}<br>` : ''}
                        ${company.sector ? `<strong>Sector:</strong> ${Array.isArray(company.sector) ? company.sector.join(', ') : company.sector}<br>` : ''}
                        ${company.funding_stage ? `<strong>Funding Stage:</strong> ${company.funding_stage}<br>` : ''}
                        ${company.projected_valuation ? `<strong>Projected Valuation:</strong> $${Number(company.projected_valuation).toLocaleString()}<br>` : ''}
                        ${company.country || company.city ? `<strong>Location:</strong> ${[company.city, company.region, company.country].filter(x => x).join(', ')}<br>` : ''}
                        ${company.website_url ? `<strong>Website:</strong> <a href="${company.website_url}" target="_blank">${company.website_url}</a><br>` : ''}
                        ${company.source_article_url ? `<strong>📰 Source Article:</strong> <a href="${company.source_article_url}" target="_blank" style="color: #2563eb;">View Article</a><br>` : ''}
                    </p>
                </div>
            `;
        }
        
        if (company.vcs && company.vcs.length > 0 && company.vcs[0].id) {
            // Context-aware label based on entity type
            const investorsLabel = entityTypes.includes('Startup') ? 'Investors' : 
                                 entityTypes.includes('Ecosystem Builder') ? 'Partners & Supporters' :
                                 'Investors & Partners';
            
            detailsHTML += `
                <div class="detail-section">
                    <h4>${investorsLabel}</h4>
                    <ul class="vc-list">
                        ${company.vcs.map(vc => {
                            const isAngel = Array.isArray(vc.entity_type) ? vc.entity_type.includes('Angel') : vc.entity_type === 'Angel';
                            const entityTypeDisplay = Array.isArray(vc.entity_type) ? vc.entity_type.join(' + ') : vc.entity_type;
                            return `
                            <li>
                                <strong>${isAngel ? '👼' : '💼'} <a href="#" onclick="showCompanyDetails(${vc.id}); return false;" style="color: inherit; text-decoration: underline;">${vc.name}</a></strong> (${entityTypeDisplay})
                                ${vc.website_url ? `<br><a href="${vc.website_url}" target="_blank">${vc.website_url}</a>` : ''}
                            </li>
                            `;
                        }).join('')}
                    </ul>
                </div>
            `;
        }
        
        if (company.portfolio_companies && company.portfolio_companies.length > 0 && company.portfolio_companies[0].id) {
            // Context-aware label based on entity type
            const portfolioLabel = entityTypes.includes('VC') || entityTypes.includes('Angel') ? 'Portfolio Companies' :
                                 entityTypes.includes('Ecosystem Builder') ? 'Supported Companies' :
                                 entityTypes.includes('Incubator') || entityTypes.includes('Accelerator') ? 'Portfolio Companies' :
                                 'Related Companies';
            
            detailsHTML += `
                <div class="enrich-section">
                    <h4>
                        💼 ${portfolioLabel}
                        ${company.website_url && (entityTypes.includes('VC') || entityTypes.includes('Angel')) ? `<button onclick="refreshPortfolio(${company.id})" class="btn btn-enrich">🔄 Refresh</button>` : ''}
                    </h4>
                    <ul class="vc-list">
                        ${company.portfolio_companies.map(pc => {
                            const pcEntityTypeDisplay = Array.isArray(pc.entity_type) ? pc.entity_type.join(' + ') : pc.entity_type;
                            return `
                                <li>
                                    <strong>🚀 <a href="#" onclick="showCompanyDetails(${pc.id}); return false;" style="color: inherit; text-decoration: underline;">${pc.name}</a></strong> (${pcEntityTypeDisplay})
                                    ${pc.sector ? ` - ${Array.isArray(pc.sector) ? pc.sector.join(', ') : pc.sector}` : ''}
                                    ${pc.description ? `<br><small>${pc.description.substring(0, 100)}${pc.description.length > 100 ? '...' : ''}</small>` : ''}
                                    ${pc.website_url ? `<br><a href="${pc.website_url}" target="_blank">${pc.website_url}</a>` : ''}
                                </li>
                            `;
                        }).join('')}
                    </ul>
                    ${entityTypes.includes('VC') || entityTypes.includes('Angel') ? '<small>Extracts portfolio from VC website and news articles using AI</small>' : ''}
                </div>
            `;
        }
        
        // Funding Rounds Section
        if (company.funding_rounds && company.funding_rounds.length > 0 && company.funding_rounds[0].round_name) {
            // Calculate summary stats
            const totalFunding = company.funding_rounds.reduce((sum, round) => {
                return sum + (parseFloat(round.amount) || 0);
            }, 0);
            const numRounds = company.funding_rounds.length;
            
            // Check if there are multiple currencies
            const currencies = [...new Set(company.funding_rounds.map(r => r.currency).filter(c => c))];
            const hasMixedCurrencies = currencies.length > 1;
            const singleCurrency = currencies.length === 1 ? currencies[0] : '$';
            
            // Format total funding display
            let totalFundingDisplay = 'N/A';
            if (totalFunding > 0) {
                if (hasMixedCurrencies) {
                    totalFundingDisplay = `${totalFunding.toLocaleString()} <small style="color: #6c757d;">(Mixed currencies)</small>`;
                } else {
                    totalFundingDisplay = `${singleCurrency} ${totalFunding.toLocaleString()}`;
                }
            }
            
            // Get all unique lead investors
            const leadInvestors = [...new Set(
                company.funding_rounds
                    .map(r => r.investors)
                    .filter(inv => inv)
                    .join(', ')
                    .split(',')
                    .map(i => i.trim())
            )].slice(0, 3); // Show top 3 lead investors
            
            detailsHTML += `
                <div class="detail-section" style="border-top: 1px solid #e1e4e8; padding-top: 20px; margin-top: 20px;">
                    <!-- Tabs -->
                    <div style="display: flex; border-bottom: 2px solid #e1e4e8; margin-bottom: 20px;">
                        <button class="funding-tab active" data-tab="rounds" style="padding: 12px 24px; background: none; border: none; border-bottom: 3px solid #5469d4; color: #5469d4; font-weight: 600; cursor: pointer;">Funding Rounds</button>
                        <button class="funding-tab" data-tab="investors" style="padding: 12px 24px; background: none; border: none; color: #6c757d; font-weight: 600; cursor: pointer;">Investors</button>
                    </div>
                    
                    <!-- Summary Stats -->
                    <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; margin-bottom: 25px; padding: 15px; background: #f8f9fa; border-radius: 8px;">
                        <div>
                            <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Total Funding Amount</div>
                            <div style="font-size: 20px; font-weight: 700; color: #1a1a1a;">${totalFundingDisplay}</div>
                        </div>
                        <div>
                            <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Number of Funding Rounds</div>
                            <div style="font-size: 20px; font-weight: 700; color: #1a1a1a;">${numRounds}</div>
                        </div>
                        <div>
                            <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px;">Lead Investors</div>
                            <div style="font-size: 14px; font-weight: 600; color: #1a1a1a;">${leadInvestors.join(', ') || 'N/A'}</div>
                        </div>
                    </div>
                    
                    <!-- Funding Rounds Table -->
                    <div id="funding-rounds-tab" class="funding-tab-content">
                        <table style="width: 100%; border-collapse: collapse;">
                            <thead>
                                <tr style="border-bottom: 2px solid #e1e4e8; text-align: left;">
                                    <th style="padding: 12px 8px; font-size: 13px; color: #6c757d; font-weight: 600;">Announced Date</th>
                                    <th style="padding: 12px 8px; font-size: 13px; color: #6c757d; font-weight: 600;">Transaction Name</th>
                                    <th style="padding: 12px 8px; font-size: 13px; color: #6c757d; font-weight: 600;">Number of Investors</th>
                                    <th style="padding: 12px 8px; font-size: 13px; color: #6c757d; font-weight: 600;">Money Raised</th>
                                    <th style="padding: 12px 8px; font-size: 13px; color: #6c757d; font-weight: 600;">Lead Investors</th>
                                </tr>
                            </thead>
                            <tbody>
                                ${company.funding_rounds.map(round => {
                                    const investorList = round.investors ? round.investors.split(',').map(i => i.trim()) : [];
                                    const numInvestors = investorList.length;
                                    const leadInv = investorList.slice(0, 2).join(', ');
                                    
                                    return `
                                    <tr style="border-bottom: 1px solid #e1e4e8;">
                                        <td style="padding: 16px 8px; font-size: 14px; color: #1a1a1a;">${round.round_date ? new Date(round.round_date).toLocaleDateString('en-US', { month: 'short', day: 'numeric', year: 'numeric' }) : 'N/A'}</td>
                                        <td style="padding: 16px 8px; font-size: 14px; color: #1a1a1a;">
                                            <span style="color: #e91e63; margin-right: 6px;">💡</span>
                                            ${round.round_name}
                                        </td>
                                        <td style="padding: 16px 8px; font-size: 14px; color: #1a1a1a; text-align: center;">${numInvestors || '—'}</td>
                                        <td style="padding: 16px 8px; font-size: 14px; color: #1a1a1a; font-weight: 600;">${round.amount ? `${round.currency || '$'}${Number(round.amount).toLocaleString()}` : '—'}</td>
                                        <td style="padding: 16px 8px; font-size: 14px; color: #5469d4;">${leadInv || '—'}</td>
                                    </tr>
                                    `;
                                }).join('')}
                            </tbody>
                        </table>
                    </div>
                    
                    <!-- Investors Tab -->
                    <div id="funding-investors-tab" class="funding-tab-content" style="display: none;">
                        ${(() => {
                            // Get all unique investors from funding rounds
                            const allInvestors = company.funding_rounds
                                .map(r => r.investors)
                                .filter(inv => inv)
                                .join(', ')
                                .split(',')
                                .map(inv => inv.trim())
                                .filter(inv => inv);
                            
                            const uniqueInvestors = [...new Set(allInvestors)];
                            
                            if (uniqueInvestors.length === 0) {
                                return '<p style="color: #6c757d; padding: 20px; text-align: center;">No investor information available</p>';
                            }
                            
                            return `
                                <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 15px; padding: 10px 0;">
                                    ${uniqueInvestors.map(investor => `
                                        <div style="padding: 12px 16px; background: #f8f9fa; border-left: 3px solid #5469d4; border-radius: 4px;">
                                            <div style="font-weight: 600; color: #1a1a1a;">💼 ${investor}</div>
                                        </div>
                                    `).join('')}
                                </div>
                            `;
                        })()}
                    </div>
                </div>
            `;
        }
        
        // Build location display from available data
        let locationParts = [];
        if (company.address) locationParts.push(company.address);
        if (company.city) locationParts.push(company.city);
        if (company.country) locationParts.push(company.country);
        
        const locationDisplay = locationParts.length > 0 
            ? locationParts.join(', ')
            : 'No location information available';
        
        detailsHTML += `
            <div class="enrich-section">
                <h4>
                    📍 Address & Location
                    <button onclick="enrichCompany(${company.id}, 'address')" class="btn btn-enrich">🤖 Extract</button>
                    <button onclick="showEditAddressModal(${company.id})" class="btn btn-edit" style="margin-left: 5px;">✏️ Edit</button>
                </h4>
                <p>${locationDisplay}</p>
                ${company.latitude && company.longitude ? (() => {
                    const lat = Number(company.latitude);
                    const lng = Number(company.longitude);
                    return Number.isFinite(lat) && Number.isFinite(lng) ? `
                        <p style="margin-top: 10px;">
                            <strong>📌 Coordinates:</strong> ${lat.toFixed(6)}, ${lng.toFixed(6)}
                            ${company.osm_link ? `<br><strong>🗺️ Map:</strong> <a href="${company.osm_link}" target="_blank">View on OpenStreetMap</a>` : ''}
                        </p>
                    ` : '';
                })() : ''}
                ${company.address_source ? `<small style="color: #7f8c8d;">📍 Source: ${company.address_source}</small>` : ''}
                ${locationParts.length === 0 ? '<small>Extract location from company website, Wikipedia, or web search</small>' : ''}
            </div>
        `;
        
        detailsHTML += `
            <div class="enrich-section">
                <h4>
                    📞 Contact Information
                    <button onclick="enrichCompany(${company.id}, 'contact')" class="btn btn-enrich">🤖 Extract</button>
                    <button onclick="showEditContactModal(${company.id})" class="btn btn-edit" style="margin-left: 5px;">✏️ Edit</button>
                </h4>
                <p>
                    ${company.email ? `<strong>Email:</strong> <a href="mailto:${company.email}">${company.email}</a>${company.email_source ? ` <small style="color: #7f8c8d;">(${company.email_source})</small>` : ''}<br>` : ''}
                    ${company.phone ? `<strong>Phone:</strong> <a href="tel:${company.phone}">${company.phone}</a>${company.phone_source ? ` <small style="color: #7f8c8d;">(${company.phone_source})</small>` : ''}<br>` : ''}
                    ${company.facebook_url ? `<strong>Facebook:</strong> <a href="${company.facebook_url}" target="_blank">${company.facebook_url}</a>${company.facebook_source ? ` <small style="color: #7f8c8d;">(${company.facebook_source})</small>` : ''}<br>` : ''}
                    ${company.linkedin_url ? `<strong>LinkedIn:</strong> <a href="${company.linkedin_url}" target="_blank">${company.linkedin_url}</a>${company.linkedin_source ? ` <small style="color: #7f8c8d;">(${company.linkedin_source})</small>` : ''}<br>` : ''}
                    ${!company.email && !company.phone && !company.facebook_url && !company.linkedin_url ? 'No contact information available' : ''}
                </p>
                ${!company.email && !company.phone && !company.facebook_url && !company.linkedin_url ? '<small>Extract contact info from company website, Schema.org, Wikipedia, or web search</small>' : ''}
            </div>
        `;
        
        const peopleLabel = 'Key People';
        const peopleLabelLower = peopleLabel.toLowerCase();
        
        detailsHTML += `
            <div class="enrich-section">
                <h4>
                    👥 ${peopleLabel}
                    <button onclick="enrichCompany(${company.id}, 'co_founders')" class="btn btn-enrich">🤖 Extract</button>
                    ${company.founders && company.founders.length > 0 && company.founders[0].id ? 
                        `<button onclick="deleteAllFounders(${company.id}, '${peopleLabel}')" class="btn btn-delete" style="background-color: #e74c3c; margin-left: 5px;">🗑️ Delete All</button>` 
                        : ''}
                </h4>
        `;
        
        if (company.founders && company.founders.length > 0 && company.founders[0].id) {
            detailsHTML += `
                <ul class="founders-list">
                    ${company.founders.map(founder => {
                        // Display roles if available, otherwise fall back to title
                        let roleDisplay = '';
                        if (founder.roles && Array.isArray(founder.roles) && founder.roles.length > 0) {
                            roleDisplay = founder.roles.map(role => 
                                `<span class="badge badge-sector" style="background: #e8eaf6; color: #3f51b5; margin-left: 5px;">${role}</span>`
                            ).join(' ');
                        } else if (founder.title) {
                            roleDisplay = `<span class="badge badge-sector" style="background: #e8eaf6; color: #3f51b5; margin-left: 5px;">${founder.title}</span>`;
                        }
                        
                        return `
                        <li>
                            <strong><a href="#" onclick="showPersonDetails(${founder.id}); return false;" style="color: #2196F3; text-decoration: none; cursor: pointer;">${founder.name}</a></strong>
                            ${roleDisplay}
                            ${founder.aliases && founder.aliases.length > 0 ? `<br><small style="color: #7f8c8d;">Also known as: ${founder.aliases.join(', ')}</small>` : ''}
                            ${founder.bio ? `<br><small>${founder.bio}</small>` : ''}
                            ${founder.source ? `<br><small style="color: #7f8c8d;">📍 Source: ${founder.source}</small>` : ''}
                            <button onclick="deleteFounder(${founder.id}, ${company.id}, '${founder.name.replace(/'/g, "\\'")}')" class="btn btn-delete" style="float: right; margin-top: -5px; margin-left: 5px; background-color: #e74c3c;">🗑️ Delete</button>
                            <button onclick="showMergePeopleModal(${founder.id}, '${founder.name.replace(/'/g, "\\'")}')" class="btn btn-edit" style="float: right; margin-top: -5px; margin-left: 5px; background: #e67e22;">🔗 Merge</button>
                            <button onclick="showEditFounderModal(${founder.id}, '${Array.isArray(company.entity_type) ? company.entity_type[0] : company.entity_type}')" class="btn btn-edit" style="float: right; margin-top: -5px;">✏️ Edit</button>
                        </li>
                        `;
                    }).join('')}
                </ul>
            `;
        } else {
            detailsHTML += `<p>No ${peopleLabelLower} listed</p><small>Extract ${peopleLabelLower} (founders, CEOs, executives, etc.) from company website, news, or web search</small>`;
        }
        
        detailsHTML += '</div>';
        
        detailsHTML += `
            <div class="enrich-section">
                <h4>
                    📰 News Articles
                    <button onclick="enrichCompany(${company.id}, 'news')" class="btn btn-enrich">🤖 Extract</button>
                    ${company.news_articles && company.news_articles.length > 0 ? `
                        <button onclick="reanalyzeNewsForRelationships(${company.id})" class="btn btn-enrich" style="background: #9b59b6;">🔍 Find Relationships</button>
                    ` : ''}
                </h4>
                <div id="news-section-${company.id}">
        `;
        
        if (company.news_articles && company.news_articles.length > 0 && company.news_articles[0].id) {
            detailsHTML += `
                <ul class="news-list" style="list-style: none; padding: 0;">
                    ${company.news_articles.map(article => `
                        <li style="margin-bottom: 15px; padding: 10px; background: #f8f9fa; border-radius: 5px;">
                            <strong><a href="${article.url}" target="_blank" style="color: #3498db; text-decoration: underline; cursor: pointer;">${article.title}</a></strong>
                            <br><small style="color: #7f8c8d;">Source: ${article.source} | <a href="${article.url}" target="_blank" style="color: #3498db; text-decoration: underline;">Read more →</a></small>
                            ${article.summary ? `<br><p style="margin: 5px 0 0 0; color: #34495e;">${article.summary}</p>` : ''}
                        </li>
                    `).join('')}
                </ul>
            `;
        } else {
            detailsHTML += '<p>No news articles found. Click "Extract" to fetch recent news.</p>';
        }
        
        detailsHTML += `
                </div>
            </div>
        `;
        
        // Extraction Sources section
        if (company.extraction_sources && company.extraction_sources.length > 0) {
            const sourceTypeIcons = {
                'article_url': '📰',
                'pasted_text': '📝',
                'screenshot': '📸',
                'pdf': '📄'
            };
            
            detailsHTML += `
                <div class="detail-section" style="background: #fff3cd; border-left: 4px solid #ffc107; padding: 15px; border-radius: 4px; margin-bottom: 15px;">
                    <h4 style="color: #856404; margin-bottom: 10px;">📚 Extraction Sources</h4>
                    <p style="color: #856404; font-size: 0.9em; margin-bottom: 15px;">Articles and documents used to extract data for this company</p>
                    <ul style="list-style: none; padding: 0; margin: 0;">
                        ${company.extraction_sources.map(source => `
                            <li style="margin-bottom: 12px; padding: 10px; background: white; border-radius: 4px; border: 1px solid #ffeeba;">
                                <div style="display: flex; align-items: start; gap: 10px;">
                                    <span style="font-size: 24px;">${sourceTypeIcons[source.source_type] || '📄'}</span>
                                    <div style="flex: 1;">
                                        ${source.source_url && source.source_url !== 'pasted_text' && source.source_url !== 'screenshot' && source.source_url !== 'pdf_document' 
                                            ? `<a href="${source.source_url}" target="_blank" style="color: #0066cc; text-decoration: underline; font-weight: 500;">${source.source_title}</a>`
                                            : `<span style="color: #333; font-weight: 500;">${source.source_title}</span>`
                                        }
                                        <br>
                                        <small style="color: #666;">
                                            Extracted ${new Date(source.extracted_at).toLocaleString()} by ${source.extracted_by}
                                        </small>
                                    </div>
                                </div>
                            </li>
                        `).join('')}
                    </ul>
                </div>
            `;
        }
        
        if (company.change_logs && company.change_logs.length > 0 && company.change_logs[0].id) {
            detailsHTML += `
                <div class="detail-section">
                    <h4>Change History</h4>
                    <ul class="change-log-list">
                        ${company.change_logs.map(log => `
                            <li>
                                <strong>${new Date(log.changed_at).toLocaleString()}</strong> by ${log.changed_by || 'System'}
                                <br><small>${log.change_description}</small>
                            </li>
                        `).join('')}
                    </ul>
                </div>
            `;
        }
        
        document.getElementById('company-details').innerHTML = detailsHTML;
        document.getElementById('company-modal').style.display = 'block';
        
        // Add tab switching functionality for funding rounds
        const fundingTabs = document.querySelectorAll('.funding-tab');
        fundingTabs.forEach(tab => {
            tab.addEventListener('click', function() {
                const targetTab = this.getAttribute('data-tab');
                
                // Update active tab styling
                fundingTabs.forEach(t => {
                    t.classList.remove('active');
                    t.style.borderBottom = 'none';
                    t.style.color = '#6c757d';
                });
                this.classList.add('active');
                this.style.borderBottom = '3px solid #5469d4';
                this.style.color = '#5469d4';
                
                // Show/hide tab content
                document.getElementById('funding-rounds-tab').style.display = targetTab === 'rounds' ? 'block' : 'none';
                document.getElementById('funding-investors-tab').style.display = targetTab === 'investors' ? 'block' : 'none';
            });
        });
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

document.getElementById('country-filter').addEventListener('change', (e) => {
    currentFilters.country = e.target.value;
    loadCompanies();
});

async function loadCountries() {
    try {
        const response = await fetch('/api/countries');
        const data = await response.json();
        
        const countryFilter = document.getElementById('country-filter');
        countryFilter.innerHTML = '<option value="">All Countries</option>' + 
            data.countries.map(country => 
                `<option value="${country}">${country}</option>`
            ).join('');
    } catch (error) {
        console.error('Error loading countries:', error);
    }
}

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
    
    // Get selected sectors as array
    const sectorSelect = document.getElementById('company-sector');
    const selectedSectors = Array.from(sectorSelect.selectedOptions).map(opt => opt.value);
    
    const companyData = {
        name: document.getElementById('company-name').value,
        description: document.getElementById('company-description').value,
        year_founded: document.getElementById('company-year').value ? parseInt(document.getElementById('company-year').value) : null,
        sector: selectedSectors.length > 0 ? selectedSectors : null,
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

let currentEditingCompany = null;

async function showEditModal(companyId) {
    try {
        const [companyResponse, investorsResponse] = await Promise.all([
            fetch(`/api/companies/${companyId}`),
            fetch('/api/companies?entity_type=VC,Angel')
        ]);
        
        const company = await companyResponse.json();
        const investors = await investorsResponse.json();
        currentEditingCompany = company;
        
        // Show web search banner if website URL is missing
        const webSearchBanner = document.getElementById('edit-web-search-banner');
        if (!company.website_url) {
            webSearchBanner.style.display = 'block';
        } else {
            webSearchBanner.style.display = 'none';
        }
        
        document.getElementById('edit-company-id').value = company.id;
        document.getElementById('edit-company-name').value = company.name || '';
        document.getElementById('edit-company-description').value = company.description || '';
        document.getElementById('edit-company-year').value = company.year_founded || '';
        
        // Handle multiple sector selection
        const sectorSelect = document.getElementById('edit-company-sector');
        const companySectors = Array.isArray(company.sector) ? company.sector : (company.sector ? [company.sector] : []);
        Array.from(sectorSelect.options).forEach(option => {
            option.selected = companySectors.includes(option.value);
        });
        
        document.getElementById('edit-company-funding').value = company.funding_stage || '';
        document.getElementById('edit-company-url').value = company.website_url || '';
        document.getElementById('edit-company-country').value = company.country || '';
        document.getElementById('edit-company-city').value = company.city || '';
        
        // Populate investors dropdown
        const investorSelect = document.getElementById('edit-company-investors');
        investorSelect.innerHTML = '';
        const currentInvestorIds = company.vcs ? company.vcs.map(vc => vc.id) : [];
        
        investors.forEach(investor => {
            const option = document.createElement('option');
            option.value = investor.id;
            const entityTypeDisplay = Array.isArray(investor.entity_type) ? investor.entity_type.join(' + ') : investor.entity_type;
            option.textContent = `${investor.name} (${entityTypeDisplay})`;
            if (currentInvestorIds.includes(investor.id)) {
                option.selected = true;
            }
            investorSelect.appendChild(option);
        });
        
        document.getElementById('edit-modal').style.display = 'block';
        document.getElementById('company-modal').style.display = 'none';
    } catch (error) {
        console.error('Error loading company for edit:', error);
        alert('Error loading company data');
    }
}

document.getElementById('cancel-edit').addEventListener('click', () => {
    document.getElementById('edit-modal').style.display = 'none';
    currentEditingCompany = null;
});

document.querySelector('.close-edit').addEventListener('click', () => {
    document.getElementById('edit-modal').style.display = 'none';
    currentEditingCompany = null;
});

document.getElementById('edit-company-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const companyId = document.getElementById('edit-company-id').value;
    const changedBy = document.getElementById('edit-changed-by').value || 'User';
    
    // Get selected investors
    const investorSelect = document.getElementById('edit-company-investors');
    const selectedInvestors = Array.from(investorSelect.selectedOptions).map(opt => parseInt(opt.value));
    
    // Get selected sectors as array
    const sectorSelect = document.getElementById('edit-company-sector');
    const selectedSectors = Array.from(sectorSelect.selectedOptions).map(opt => opt.value);
    
    const companyData = {
        name: document.getElementById('edit-company-name').value,
        description: document.getElementById('edit-company-description').value,
        year_founded: document.getElementById('edit-company-year').value ? parseInt(document.getElementById('edit-company-year').value) : null,
        sector: selectedSectors.length > 0 ? selectedSectors : null,
        funding_stage: document.getElementById('edit-company-funding').value,
        website_url: document.getElementById('edit-company-url').value,
        country: document.getElementById('edit-company-country').value,
        city: document.getElementById('edit-company-city').value,
        investor_ids: selectedInvestors,
        changed_by: changedBy
    };
    
    try {
        const response = await fetch(`/api/companies/${companyId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(companyData)
        });
        
        if (response.ok) {
            document.getElementById('edit-modal').style.display = 'none';
            currentEditingCompany = null;
            loadCompanies();
            loadStats();
            alert('Company updated successfully!');
        } else {
            const error = await response.json();
            alert('Error updating company: ' + (error.error || 'Unknown error'));
        }
    } catch (error) {
        console.error('Error updating company:', error);
        alert('Error updating company. Please try again.');
    }
});

window.onclick = (event) => {
    if (event.target.classList.contains('modal')) {
        event.target.style.display = 'none';
    }
};

// VC/Angel submission modal
document.getElementById('add-vc-btn').addEventListener('click', () => {
    document.getElementById('vc-modal').style.display = 'block';
});

document.querySelector('.close-vc').addEventListener('click', () => {
    document.getElementById('vc-modal').style.display = 'none';
});

document.getElementById('cancel-vc').addEventListener('click', () => {
    document.getElementById('vc-modal').style.display = 'none';
});

document.getElementById('add-vc-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const vcData = {
        name: document.getElementById('vc-name').value,
        entity_type: document.getElementById('vc-type').value,
        website_url: document.getElementById('vc-url').value,
        country: document.getElementById('vc-country').value,
        description: document.getElementById('vc-description').value || null,
        source: 'manual'
    };
    
    try {
        const response = await fetch('/api/companies', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(vcData)
        });
        
        if (response.ok) {
            const result = await response.json();
            document.getElementById('vc-modal').style.display = 'none';
            document.getElementById('add-vc-form').reset();
            
            // If no description was provided, offer to auto-extract
            if (!vcData.description) {
                if (confirm('VC/Angel added! Would you like to auto-extract the description from their website using AI?')) {
                    await extractSingleDescription(result.id);
                }
            }
            
            loadCompanies();
            loadStats();
            alert('VC/Angel added successfully!');
        } else {
            alert('Error adding VC/Angel. Please try again.');
        }
    } catch (error) {
        console.error('Error adding VC/Angel:', error);
        alert('Error adding VC/Angel. Please try again.');
    }
});

// Auto-extract descriptions modal
document.getElementById('extract-descriptions-btn').addEventListener('click', async () => {
    document.getElementById('extract-modal').style.display = 'block';
    
    try {
        const response = await fetch('/api/companies/missing-descriptions');
        const companies = await response.json();
        
        const listDiv = document.getElementById('missing-companies-list');
        if (companies.length === 0) {
            listDiv.innerHTML = '<p style="color: #4caf50;">✅ All companies have descriptions!</p>';
            document.getElementById('start-extraction').style.display = 'none';
        } else {
            listDiv.innerHTML = `
                <p><strong>${companies.length} companies missing descriptions:</strong></p>
                <ul style="max-height: 300px; overflow-y: auto; list-style: none; padding: 0;">
                    ${companies.map(c => `
                        <li style="padding: 8px; margin: 5px 0; background: #f5f5f5; border-radius: 4px;">
                            <strong>${c.name}</strong> (${Array.isArray(c.entity_type) ? c.entity_type.join(' + ') : c.entity_type}) - ${c.website_url}
                        </li>
                    `).join('')}
                </ul>
            `;
            document.getElementById('start-extraction').style.display = 'inline-block';
        }
    } catch (error) {
        console.error('Error loading missing descriptions:', error);
        document.getElementById('missing-companies-list').innerHTML = '<p style="color: red;">Error loading companies</p>';
    }
});

document.querySelectorAll('.close-extract').forEach(btn => {
    btn.addEventListener('click', () => {
        document.getElementById('extract-modal').style.display = 'none';
    });
});

document.getElementById('start-extraction').addEventListener('click', async () => {
    const statusDiv = document.getElementById('extraction-status');
    const startBtn = document.getElementById('start-extraction');
    startBtn.disabled = true;
    statusDiv.innerHTML = '<p>🤖 Extracting descriptions... Please wait...</p>';
    
    try {
        const response = await fetch('/api/companies/missing-descriptions');
        const companies = await response.json();
        
        let success = 0;
        let failed = 0;
        
        for (const company of companies) {
            statusDiv.innerHTML = `<p>🤖 Processing ${company.name}... (${success + failed + 1}/${companies.length})</p>`;
            
            try {
                const extractResponse = await fetch(`/api/companies/${company.id}/extract-description`, {
                    method: 'POST',
                    headers: {
                        'Content-Type': 'application/json'
                    },
                    body: JSON.stringify({ changed_by: 'AI Auto-Extract' })
                });
                
                if (extractResponse.ok) {
                    success++;
                } else {
                    failed++;
                }
            } catch (err) {
                failed++;
            }
        }
        
        statusDiv.innerHTML = `
            <p style="color: #4caf50;">✅ Extraction complete!</p>
            <p>Success: ${success}, Failed: ${failed}</p>
        `;
        
        document.getElementById('missing-companies-list').innerHTML = '';
        loadCompanies();
    } catch (error) {
        console.error('Error during extraction:', error);
        statusDiv.innerHTML = '<p style="color: red;">Error during extraction</p>';
    } finally {
        startBtn.disabled = false;
    }
});

async function extractSingleDescription(companyId) {
    try {
        const response = await fetch(`/api/companies/${companyId}/extract-description`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({ changed_by: 'AI Auto-Extract' })
        });
        
        if (response.ok) {
            loadCompanies();
            loadStats();
        }
    } catch (error) {
        console.error('Error extracting description:', error);
    }
}

document.getElementById('extract-from-url-btn')?.addEventListener('click', async () => {
    const urlInput = document.getElementById('company-url');
    const nameInput = document.getElementById('company-name');
    const descriptionInput = document.getElementById('company-description');
    const sectorInput = document.getElementById('company-sector');
    const btn = document.getElementById('extract-from-url-btn');
    
    if (!urlInput.value) {
        alert('Please enter a website URL first');
        return;
    }
    
    btn.disabled = true;
    btn.textContent = '⏳ Extracting...';
    
    try {
        const response = await fetch('/api/companies/extract-from-url', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                website_url: urlInput.value,
                name: nameInput.value
            })
        });
        
        const result = await response.json();
        
        if (response.ok && result.data) {
            if (result.data.description) descriptionInput.value = result.data.description;
            if (result.data.address) {
                console.log('Extracted address:', result.data.address);
            }
            if (result.data.co_founders && result.data.co_founders.length > 0) {
                console.log('Extracted co-founders:', result.data.co_founders);
            }
            
            alert('Information extracted successfully! Description has been filled in.');
        } else {
            alert('Failed to extract information from the website');
        }
    } catch (error) {
        console.error('Error extracting from URL:', error);
        alert('Error extracting information');
    } finally {
        btn.disabled = false;
        btn.textContent = '🤖 Extract';
    }
});

async function webSearchEnrich(companyId) {
    const btn = event.target;
    btn.disabled = true;
    const originalText = btn.textContent;
    btn.textContent = '🔍 Getting options...';
    
    try {
        // First, get search options
        const optionsResponse = await fetch(`/api/companies/${companyId}/web-search-options`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });
        
        const optionsResult = await optionsResponse.json();
        
        if (optionsResponse.ok && optionsResult.options) {
            // Show options modal
            showWebSearchOptions(companyId, optionsResult.options, optionsResult.company_name);
        } else {
            alert(`Could not find search results: ${optionsResult.error || 'No results found'}`);
        }
    } catch (error) {
        console.error('Error getting web search options:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

function showWebSearchOptions(companyId, options, companyName) {
    const modalHTML = `
        <div class="modal" id="search-options-modal" style="display: block;">
            <div class="modal-content" style="max-width: 800px;">
                <div class="modal-header">
                    <h2>🔍 Choose Search Result for ${companyName}</h2>
                    <span class="close" onclick="closeSearchOptionsModal()">&times;</span>
                </div>
                <div class="modal-body">
                    <p style="margin-bottom: 20px; color: #666;">Select which website to extract information from:</p>
                    ${options.map((option, idx) => `
                        <div class="search-option" style="border: 1px solid #ddd; border-radius: 8px; padding: 15px; margin-bottom: 15px; background: ${option.is_wikipedia ? '#f0f9ff' : '#fff'};">
                            <div style="display: flex; justify-content: space-between; align-items: start;">
                                <div style="flex: 1;">
                                    <div style="display: flex; align-items: center; gap: 8px; margin-bottom: 8px;">
                                        ${option.is_wikipedia ? '<span style="background: #3b82f6; color: white; padding: 2px 8px; border-radius: 4px; font-size: 0.75em;">WIKIPEDIA</span>' : ''}
                                        <strong style="color: #1e40af;">${option.title}</strong>
                                    </div>
                                    <div style="color: #16a34a; font-size: 0.85em; margin-bottom: 8px;">${option.domain}</div>
                                    ${option.description ? `<div style="color: #666; font-size: 0.9em;">${option.description}</div>` : ''}
                                </div>
                                <button onclick="selectSearchOption(${companyId}, '${option.url.replace(/'/g, "\\'")}')" 
                                        class="btn" 
                                        style="background: #10b981; color: white; margin-left: 15px; white-space: nowrap;">
                                    ✓ Choose
                                </button>
                            </div>
                        </div>
                    `).join('')}
                </div>
            </div>
        </div>
    `;
    
    // Add modal to page
    const existingModal = document.getElementById('search-options-modal');
    if (existingModal) {
        existingModal.remove();
    }
    document.body.insertAdjacentHTML('beforeend', modalHTML);
}

function closeSearchOptionsModal() {
    const modal = document.getElementById('search-options-modal');
    if (modal) {
        modal.remove();
    }
}

async function selectSearchOption(companyId, selectedUrl) {
    closeSearchOptionsModal();
    
    // Show loading state
    const loadingDiv = document.createElement('div');
    loadingDiv.innerHTML = '<div style="position: fixed; top: 50%; left: 50%; transform: translate(-50%, -50%); background: white; padding: 30px; border-radius: 12px; box-shadow: 0 4px 6px rgba(0,0,0,0.1); z-index: 10001;">🔍 Extracting information...</div>';
    document.body.appendChild(loadingDiv);
    
    try {
        const response = await fetch(`/api/companies/${companyId}/web-search`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                changed_by: 'Web Search (User Selected)',
                selected_url: selectedUrl
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            const extracted = [];
            if (result.results.website_url) extracted.push(`Website: ${result.results.website_url}`);
            if (result.results.description) extracted.push(`Description: ${result.results.description.substring(0, 50)}...`);
            if (result.results.address) extracted.push(`Address: ${result.results.address}`);
            if (result.results.email) extracted.push(`Email: ${result.results.email}`);
            if (result.results.facebook_url) extracted.push(`Facebook URL found`);
            if (result.results.linkedin_url) extracted.push(`LinkedIn URL found`);
            
            if (extracted.length > 0) {
                alert('Successfully found:\n\n' + extracted.join('\n'));
                showCompanyDetails(companyId);
            } else {
                alert('No new information found from selected source.');
            }
        } else {
            alert(`Extraction failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error during extraction:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        loadingDiv.remove();
    }
}

async function webSearchEnrichFromEdit() {
    const companyId = document.getElementById('edit-company-id').value;
    const btn = event.target;
    btn.disabled = true;
    const originalText = btn.textContent;
    btn.textContent = '🔍 Searching...';
    
    try {
        const response = await fetch(`/api/companies/${companyId}/web-search`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                changed_by: 'Web Search'
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            // Update form fields with found data
            if (result.results.website_url) {
                document.getElementById('edit-company-url').value = result.results.website_url;
            }
            if (result.results.description) {
                document.getElementById('edit-company-description').value = result.results.description;
            }
            
            const extracted = [];
            if (result.results.website_url) extracted.push(`Website: ${result.results.website_url}`);
            if (result.results.description) extracted.push(`Description: ${result.results.description.substring(0, 50)}...`);
            if (result.results.address) extracted.push(`Address: ${result.results.address}`);
            if (result.results.email) extracted.push(`Email: ${result.results.email}`);
            if (result.results.facebook_url) extracted.push(`Facebook URL`);
            if (result.results.linkedin_url) extracted.push(`LinkedIn URL`);
            
            if (extracted.length > 0) {
                alert('Successfully found:\n\n' + extracted.join('\n') + '\n\nForm fields have been updated. Click "Update Company" to save.');
                // Hide the banner after successful search
                document.getElementById('edit-web-search-banner').style.display = 'none';
            } else {
                alert('No new information found via web search.');
            }
        } else {
            alert(`Web search failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error in web search:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

async function enrichCompany(companyId, dataType) {
    const btn = event.target;
    btn.disabled = true;
    const originalText = btn.textContent;
    btn.textContent = '⏳ Extracting...';
    
    try {
        const response = await fetch(`/api/companies/${companyId}/enrich`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                data_type: dataType,
                changed_by: 'AI Auto-Extract'
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            // Handle case where data already exists
            if (result.message && !result.results) {
                alert(result.message);
                showCompanyDetails(companyId);
                return;
            }
            
            let successMsg = 'Successfully extracted: ';
            const extracted = [];
            if (result.results && result.results.email) extracted.push(`Email: ${result.results.email}`);
            if (result.results && result.results.facebook_url) extracted.push(`Facebook: ${result.results.facebook_url}`);
            if (result.results && result.results.linkedin_url) extracted.push(`LinkedIn: ${result.results.linkedin_url}`);
            if (result.results && result.results.address) extracted.push(`Address: ${result.results.address}`);
            if (result.results && result.results.co_founders && Array.isArray(result.results.co_founders) && result.results.co_founders.length > 0) {
                extracted.push(`Co-founders: ${result.results.co_founders.join(', ')}`);
            }
            if (result.results && result.results.co_founders_from_news && Array.isArray(result.results.co_founders_from_news) && result.results.co_founders_from_news.length > 0) {
                extracted.push(`Co-founders from news: ${result.results.co_founders_from_news.join(', ')}`);
            }
            if (result.results && result.results.news_articles) extracted.push(`${result.results.news_articles} news articles`);
            
            if (extracted.length > 0) {
                alert(successMsg + extracted.join('\n'));
                showCompanyDetails(companyId);
            } else {
                alert('Extraction complete, but no new data was found on the website.');
            }
        } else {
            alert(`Extraction failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error enriching company:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

async function enrichAll(companyId) {
    const btn = event.target;
    btn.disabled = true;
    const originalText = btn.textContent;
    btn.textContent = '⏳ Enriching...';
    
    try {
        const dataTypes = ['co_founders', 'contact', 'address', 'news'];
        let totalExtracted = [];
        
        for (const dataType of dataTypes) {
            const response = await fetch(`/api/companies/${companyId}/enrich`, {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json'
                },
                body: JSON.stringify({
                    data_type: dataType,
                    changed_by: 'AI Auto-Enrich All'
                })
            });
            
            if (!response.ok) {
                let errorMsg = 'Unknown error';
                try {
                    const errorData = await response.json();
                    errorMsg = errorData.error || errorData.message || errorMsg;
                } catch (e) {
                    errorMsg = await response.text() || errorMsg;
                }
                
                // If it's just a "not found" error (404), continue with other data types
                // Only abort on real errors (500, network issues, etc.)
                if (response.status === 404 || errorMsg.toLowerCase().includes('not found') || errorMsg.toLowerCase().includes('no ')) {
                    console.log(`No ${dataType} found, continuing...`);
                    continue;
                } else {
                    alert(`❌ Enrichment failed at ${dataType}:\n${errorMsg}`);
                    btn.disabled = false;
                    btn.textContent = originalText;
                    return;
                }
            }
            
            const result = await response.json();
            
            if (result.results) {
                if (result.results.email) totalExtracted.push(`Email: ${result.results.email}`);
                if (result.results.facebook_url) totalExtracted.push(`Facebook`);
                if (result.results.linkedin_url) totalExtracted.push(`LinkedIn`);
                if (result.results.address) totalExtracted.push(`Address: ${result.results.address}`);
                if (result.results.co_founders && result.results.co_founders.length > 0) {
                    totalExtracted.push(`${result.results.co_founders.length} key people from website`);
                }
                if (result.results.co_founders_from_news && result.results.co_founders_from_news.length > 0) {
                    totalExtracted.push(`${result.results.co_founders_from_news.length} key people from news`);
                }
                if (result.results.news_articles) totalExtracted.push(`${result.results.news_articles} news articles`);
            }
        }
        
        if (totalExtracted.length > 0) {
            alert('🎉 Enrichment complete!\n\nExtracted:\n' + totalExtracted.join('\n'));
        } else {
            alert('✓ Enrichment complete!\n\nNo new data found. All available information has already been extracted.');
        }
        
        showCompanyDetails(companyId);
    } catch (error) {
        console.error('Error enriching company:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

async function refreshPortfolio(companyId) {
    const btn = event.target;
    btn.disabled = true;
    const originalText = btn.textContent;
    btn.textContent = '⏳ Extracting...';
    
    try {
        const response = await fetch(`/api/companies/${companyId}/extract_portfolio`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                changed_by: 'AI Portfolio Extraction'
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            const count = result.portfolio_companies_added || 0;
            if (count > 0) {
                alert(`✅ Successfully extracted ${count} portfolio ${count === 1 ? 'company' : 'companies'} from website and news!`);
                showCompanyDetails(companyId);
            } else {
                alert('Portfolio extraction complete, but no new companies were found.');
            }
        } else {
            alert(`Portfolio extraction failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error extracting portfolio:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

async function extractDescription(companyId, existingDescription) {
    const btn = event.target;
    
    // If description exists, show modal to choose mode
    let mode = 'replace';
    if (existingDescription && existingDescription.trim()) {
        // Show custom modal with three options
        const choice = await new Promise((resolve) => {
            const modal = document.createElement('div');
            modal.className = 'modal';
            modal.innerHTML = `
                <div class="modal-content" style="max-width: 500px;">
                    <h3>Extract Description</h3>
                    <p>This company already has a description:</p>
                    <p style="background: #f0f0f0; padding: 10px; border-radius: 5px; font-style: italic;">
                        "${existingDescription.substring(0, 150)}${existingDescription.length > 150 ? '...' : ''}"
                    </p>
                    <p>What would you like to do?</p>
                    <div style="display: flex; gap: 10px; margin-top: 20px;">
                        <button class="btn" onclick="this.closest('.modal').dispatchEvent(new CustomEvent('choice', {detail: 'replace'}))" 
                                style="background: #e74c3c; flex: 1;">🔄 Replace</button>
                        <button class="btn" onclick="this.closest('.modal').dispatchEvent(new CustomEvent('choice', {detail: 'append'}))" 
                                style="background: #3498db; flex: 1;">➕ Append</button>
                        <button class="btn" onclick="this.closest('.modal').dispatchEvent(new CustomEvent('choice', {detail: 'cancel'}))" 
                                style="background: #95a5a6; flex: 1;">❌ Cancel</button>
                    </div>
                </div>
            `;
            document.body.appendChild(modal);
            modal.style.display = 'block';
            
            // Handle backdrop click to cancel
            modal.addEventListener('click', (e) => {
                if (e.target === modal) {
                    modal.dispatchEvent(new CustomEvent('choice', {detail: 'cancel'}));
                }
            });
            
            modal.addEventListener('choice', (e) => {
                document.body.removeChild(modal);
                resolve(e.detail);
            });
        });
        
        if (choice === 'cancel') {
            return; // User cancelled, don't proceed
        }
        mode = choice;
    }
    
    btn.disabled = true;
    const originalText = btn.textContent;
    btn.textContent = '⏳ Extracting...';
    
    try {
        const response = await fetch(`/api/companies/${companyId}/extract-description`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                changed_by: 'AI Auto-Extract',
                mode: mode
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            const actionText = mode === 'replace' ? 'replaced with' : 'appended with';
            alert(`Successfully ${actionText} extracted description:\n${result.description}`);
            showCompanyDetails(companyId);
            loadCompanies();
        } else {
            alert(`Extraction failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error extracting description:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

// Validate Company Data Function
async function validateCompanyData(companyId) {
    if (!confirm('This will use AI to verify all funding rounds and investors against news articles. Invalid data will be automatically deleted. Continue?')) {
        return;
    }
    
    const btn = event.target;
    btn.disabled = true;
    const originalText = btn.textContent;
    btn.textContent = '⏳ Validating...';
    
    try {
        const response = await fetch(`/api/companies/${companyId}/validate-data`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });
        
        const result = await response.json();
        
        if (response.ok) {
            let message = result.summary + '\n\n';
            
            if (result.details && result.details.length > 0) {
                message += 'Details:\n';
                result.details.forEach(detail => {
                    message += `\n❌ Deleted ${detail.type}: ${detail.data}\n   Reason: ${detail.reason}\n`;
                });
            }
            
            alert(message);
            showCompanyDetails(companyId); // Refresh to show updated data
        } else {
            alert(`Validation failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error validating company data:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

// Extract Investment Thesis Function
async function extractInvestmentThesis(companyId) {
    const btn = event.target;
    
    btn.disabled = true;
    const originalText = btn.textContent;
    btn.textContent = '⏳ Extracting...';
    
    try {
        const response = await fetch(`/api/companies/${companyId}/extract-investment-thesis`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                changed_by: 'AI Auto-Extract'
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            if (result.investment_thesis) {
                alert(`Successfully extracted investment thesis:\n\nThesis: ${result.investment_thesis}\n\nSource: ${result.thesis_source}`);
            } else {
                alert('No investment thesis found. Try adding more news articles or checking the website.');
            }
            showCompanyDetails(companyId);
        } else {
            alert(`Extraction failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error extracting investment thesis:', error);
        alert('Network error: Unable to connect to server');
    } finally {
        btn.disabled = false;
        btn.textContent = originalText;
    }
}

// Edit Key Person Functions
async function showEditFounderModal(founderId, entityType = 'Startup') {
    try {
        const response = await fetch(`/api/co-founders/${founderId}`);
        const founder = await response.json();
        
        if (!response.ok) {
            alert(`Error: ${founder.error || 'Failed to load key person'}`);
            return;
        }
        
        // Update modal title based on entity type
        const label = 'Key Person';
        const modalTitle = document.querySelector('#edit-founder-modal h2');
        if (modalTitle) {
            modalTitle.textContent = `✏️ Edit ${label}`;
        }
        
        document.getElementById('founder-id').value = founder.id;
        document.getElementById('founder-name').value = founder.name || '';
        document.getElementById('founder-title').value = founder.title || '';
        document.getElementById('founder-bio').value = founder.bio || '';
        
        document.getElementById('edit-founder-modal').style.display = 'block';
    } catch (error) {
        console.error('Error loading key person:', error);
        alert('Failed to load key person information');
    }
}

document.getElementById('edit-founder-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const founderId = document.getElementById('founder-id').value;
    const data = {
        name: document.getElementById('founder-name').value,
        title: document.getElementById('founder-title').value,
        bio: document.getElementById('founder-bio').value,
        changed_by: 'User'
    };
    
    try {
        const response = await fetch(`/api/co-founders/${founderId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(data)
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert(result.message);
            document.getElementById('edit-founder-modal').style.display = 'none';
            // Refresh the current company details if open
            const companyModal = document.getElementById('company-modal');
            if (companyModal.style.display === 'block') {
                // Find the currently open company and reload it
                const companyId = document.querySelector('#company-details h2 button')?.getAttribute('onclick')?.match(/\d+/)?.[0];
                if (companyId) {
                    showCompanyDetails(parseInt(companyId));
                }
            }
        } else {
            alert(`Error: ${result.error || 'Failed to update key person'}`);
        }
    } catch (error) {
        console.error('Error updating key person:', error);
        alert('Failed to update key person');
    }
});

// Close edit founder modal
document.querySelectorAll('.close-founder').forEach(btn => {
    btn.onclick = () => {
        document.getElementById('edit-founder-modal').style.display = 'none';
    };
});

// Close on outside click
window.addEventListener('click', (e) => {
    if (e.target.id === 'edit-founder-modal') {
        e.target.style.display = 'none';
    }
});

// Delete Key Person Function
async function deleteFounder(founderId, companyId, founderName) {
    if (!confirm(`Are you sure you want to delete "${founderName}" from Key People? This action cannot be undone.`)) {
        return;
    }
    
    try {
        const response = await fetch(`/api/co-founders/${founderId}`, {
            method: 'DELETE',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                changed_by: 'User',
                company_id: companyId
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert(result.message);
            // Refresh the company details to show updated founder list
            showCompanyDetails(companyId);
        } else {
            alert(`Error: ${result.error || 'Failed to delete key person'}`);
        }
    } catch (error) {
        console.error('Error deleting key person:', error);
        alert('Failed to delete key person');
    }
}

// Delete All Key People Function
async function deleteAllFounders(companyId, peopleLabel) {
    const confirmMessage = `Are you sure you want to delete ALL ${peopleLabel.toLowerCase()} from this company? This action cannot be undone.`;
    
    if (!confirm(confirmMessage)) {
        return;
    }
    
    try {
        const response = await fetch(`/api/companies/${companyId}/co-founders`, {
            method: 'DELETE',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                changed_by: 'User'
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert(result.message);
            // Refresh the company details to show updated founder list
            showCompanyDetails(companyId);
            loadCompanies();
        } else {
            alert(`Error: ${result.error || 'Failed to delete all key people'}`);
        }
    } catch (error) {
        console.error('Error deleting all key people:', error);
        alert('Failed to delete all key people');
    }
}

// Delete Company Function
async function deleteCompany(companyId, companyName) {
    const confirmMessage = `⚠️ WARNING: This will permanently delete "${companyName}" and ALL related data including:
    
• Key People
• Funding rounds
• Investor relationships
• News articles
• Change logs

This action CANNOT be undone!

Are you absolutely sure you want to delete this company?`;
    
    if (!confirm(confirmMessage)) {
        return;
    }
    
    // Double confirmation for safety
    const doubleConfirm = prompt(`To confirm deletion, please type the company name exactly: "${companyName}"`);
    
    if (doubleConfirm !== companyName) {
        alert('Deletion cancelled - company name did not match.');
        return;
    }
    
    try {
        const response = await fetch(`/api/companies/${companyId}`, {
            method: 'DELETE',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                changed_by: 'User'
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert(`✅ ${result.message}\n\n${result.summary}`);
            // Close the modal and refresh the company list
            document.getElementById('company-details').innerHTML = '';
            loadCompanies();
        } else {
            alert(`❌ Error: ${result.error || 'Failed to delete company'}`);
        }
    } catch (error) {
        console.error('Error deleting company:', error);
        alert('❌ Failed to delete company. Please try again.');
    }
}

// Merge functionality
let selectedMergeSourceId = null;

function showMergeModal(targetId, targetName) {
    document.getElementById('merge-target-id').value = targetId;
    document.getElementById('merge-target-name').value = targetName;
    document.getElementById('merge-search').value = '';
    document.getElementById('merge-results').innerHTML = '';
    document.getElementById('merge-preview').style.display = 'none';
    document.getElementById('confirm-merge').disabled = true;
    selectedMergeSourceId = null;
    document.getElementById('merge-modal').style.display = 'block';
}

// Search for companies to merge
document.getElementById('merge-search').addEventListener('input', async (e) => {
    const searchTerm = e.target.value.trim();
    const targetId = parseInt(document.getElementById('merge-target-id').value);
    
    if (searchTerm.length < 2) {
        document.getElementById('merge-results').innerHTML = '';
        return;
    }
    
    try {
        const response = await fetch(`/api/companies?search=${encodeURIComponent(searchTerm)}`);
        const companies = await response.json();
        
        const filtered = companies.filter(c => c.id !== targetId);
        
        if (filtered.length === 0) {
            document.getElementById('merge-results').innerHTML = '<p style="color: #666;">No matching companies found</p>';
            return;
        }
        
        document.getElementById('merge-results').innerHTML = filtered.map(c => `
            <div class="merge-result-item" style="padding: 10px; border: 1px solid #ddd; border-radius: 5px; margin-bottom: 10px; cursor: pointer;" onclick="selectMergeSource(${c.id}, '${c.name.replace(/'/g, "\\'")}')">
                <strong>${c.name}</strong> ${c.entity_type ? `<span class="badge badge-entity-type" style="font-size: 0.8em;">${Array.isArray(c.entity_type) ? c.entity_type.join(' + ') : c.entity_type}</span>` : ''}
                ${c.description ? `<br><small style="color: #666;">${c.description.substring(0, 100)}...</small>` : ''}
            </div>
        `).join('');
    } catch (error) {
        console.error('Error searching companies:', error);
    }
});

function selectMergeSource(sourceId, sourceName) {
    selectedMergeSourceId = sourceId;
    const targetName = document.getElementById('merge-target-name').value;
    
    document.getElementById('merge-keep-name').textContent = targetName;
    document.getElementById('merge-remove-name').textContent = sourceName;
    document.getElementById('merge-preview').style.display = 'block';
    document.getElementById('confirm-merge').disabled = false;
}

// Confirm merge
document.getElementById('confirm-merge').addEventListener('click', async () => {
    const targetId = parseInt(document.getElementById('merge-target-id').value);
    const changedBy = document.getElementById('merge-changed-by').value || 'User';
    
    if (!selectedMergeSourceId) {
        alert('Please select a company to merge');
        return;
    }
    
    if (!confirm('Are you sure you want to merge these companies? This action cannot be undone.')) {
        return;
    }
    
    const btn = document.getElementById('confirm-merge');
    btn.disabled = true;
    btn.textContent = 'Merging...';
    
    try {
        const response = await fetch('/api/companies/merge', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                source_id: selectedMergeSourceId,
                target_id: targetId,
                changed_by: changedBy
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert(result.message + '\n\nTransferred:\n' + result.transfers.join('\n'));
            document.getElementById('merge-modal').style.display = 'none';
            showCompanyDetails(targetId);
            loadCompanies();
            loadStats();
        } else {
            alert(`Merge failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error merging companies:', error);
        alert('Network error: Unable to merge companies');
    } finally {
        btn.disabled = false;
        btn.textContent = 'Merge Companies';
    }
});

// Close merge modal
document.querySelectorAll('.close-merge').forEach(btn => {
    btn.onclick = () => {
        document.getElementById('merge-modal').style.display = 'none';
    };
});

document.getElementById('cancel-merge').addEventListener('click', () => {
    document.getElementById('merge-modal').style.display = 'none';
});

// Merge People functionality
let selectedMergePeopleSourceId = null;

function showMergePeopleModal(targetId, targetName) {
    document.getElementById('merge-people-target-id').value = targetId;
    document.getElementById('merge-people-target-name').value = targetName;
    document.getElementById('merge-people-search').value = '';
    document.getElementById('merge-people-results').innerHTML = '';
    document.getElementById('merge-people-preview').style.display = 'none';
    document.getElementById('confirm-merge-people').disabled = true;
    selectedMergePeopleSourceId = null;
    document.getElementById('merge-people-modal').style.display = 'block';
}

// Search for people to merge
document.getElementById('merge-people-search').addEventListener('input', async (e) => {
    const searchTerm = e.target.value.trim();
    const targetId = parseInt(document.getElementById('merge-people-target-id').value);
    
    if (searchTerm.length < 2) {
        document.getElementById('merge-people-results').innerHTML = '';
        return;
    }
    
    try {
        const response = await fetch(`/api/co-founders?search=${encodeURIComponent(searchTerm)}`);
        const people = await response.json();
        
        const filtered = people.filter(p => p.id !== targetId);
        
        if (filtered.length === 0) {
            document.getElementById('merge-people-results').innerHTML = '<p style="color: #666;">No matching people found</p>';
            return;
        }
        
        document.getElementById('merge-people-results').innerHTML = filtered.map(p => `
            <div class="merge-result-item" style="padding: 10px; border: 1px solid #ddd; border-radius: 5px; margin-bottom: 10px; cursor: pointer;" onclick="selectMergePeopleSource(${p.id}, '${p.name.replace(/'/g, "\\'")}')">
                <strong>${p.name}</strong>
                ${p.title ? `<br><small style="color: #666;">${p.title}</small>` : ''}
                ${p.bio ? `<br><small style="color: #999;">${p.bio.substring(0, 80)}...</small>` : ''}
            </div>
        `).join('');
    } catch (error) {
        console.error('Error searching people:', error);
    }
});

function selectMergePeopleSource(sourceId, sourceName) {
    selectedMergePeopleSourceId = sourceId;
    const targetName = document.getElementById('merge-people-target-name').value;
    
    document.getElementById('merge-people-keep-name').textContent = targetName;
    document.getElementById('merge-people-remove-name').textContent = sourceName;
    document.getElementById('merge-people-preview').style.display = 'block';
    document.getElementById('confirm-merge-people').disabled = false;
}

// Confirm merge people
document.getElementById('confirm-merge-people').addEventListener('click', async () => {
    const targetId = parseInt(document.getElementById('merge-people-target-id').value);
    const changedBy = document.getElementById('merge-people-changed-by').value || 'User';
    
    if (!selectedMergePeopleSourceId) {
        alert('Please select a person to merge');
        return;
    }
    
    if (!confirm('Are you sure you want to merge these people? This action cannot be undone.')) {
        return;
    }
    
    const btn = document.getElementById('confirm-merge-people');
    btn.disabled = true;
    btn.textContent = 'Merging...';
    
    try {
        const response = await fetch('/api/people/merge', {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                source_id: selectedMergePeopleSourceId,
                target_id: targetId,
                changed_by: changedBy
            })
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert(result.message + '\n\nTransfers:\n' + result.transfers.join('\n'));
            document.getElementById('merge-people-modal').style.display = 'none';
            // Reload the current company details if visible
            if (currentCompanyId) {
                showCompanyDetails(currentCompanyId);
            }
            loadCompanies();
        } else {
            alert(`Merge failed: ${result.error || 'Unknown error'}`);
        }
    } catch (error) {
        console.error('Error merging people:', error);
        alert('Network error: Unable to merge people');
    } finally {
        btn.disabled = false;
        btn.textContent = 'Merge People';
    }
});

// Close merge people modal
document.querySelectorAll('.close-merge-people').forEach(btn => {
    btn.onclick = () => {
        document.getElementById('merge-people-modal').style.display = 'none';
    };
});

document.getElementById('cancel-merge-people').addEventListener('click', () => {
    document.getElementById('merge-people-modal').style.display = 'none';
});

// Edit Address Functions
let addressMap = null;
let addressMarker = null;

async function showEditAddressModal(companyId) {
    try {
        const response = await fetch(`/api/companies/${companyId}`);
        const company = await response.json();
        
        if (!response.ok) {
            alert(`Error: ${company.error || 'Failed to load company'}`);
            return;
        }
        
        document.getElementById('address-company-id').value = company.id;
        document.getElementById('edit-address').value = company.address || '';
        document.getElementById('edit-city').value = company.city || '';
        document.getElementById('edit-country').value = company.country || '';
        
        // Set existing coordinates if available
        document.getElementById('address-lat').value = company.latitude || '';
        document.getElementById('address-lng').value = company.longitude || '';
        
        // Pre-fill location search with company name
        document.getElementById('location-search').value = company.name;
        document.getElementById('search-results').style.display = 'none';
        
        document.getElementById('edit-address-modal').style.display = 'block';
        
        // Initialize map after modal is visible
        setTimeout(() => {
            const defaultLat = company.latitude || 14.5995;  // Manila default
            const defaultLng = company.longitude || 120.9842;
            const zoom = company.latitude ? 16 : 5;  // Zoom in close if coords exist, world view otherwise
            
            if (!addressMap) {
                addressMap = L.map('address-map').setView([defaultLat, defaultLng], zoom);
                
                L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                    attribution: '© OpenStreetMap contributors',
                    maxZoom: 19
                }).addTo(addressMap);
            } else {
                addressMap.setView([defaultLat, defaultLng], zoom);
                addressMap.invalidateSize();
            }
            
            // Remove all existing click handlers to avoid duplicates
            addressMap.off('click');
            
            // Add fresh click handler
            addressMap.on('click', async function(e) {
                    const lat = e.latlng.lat;
                    const lng = e.latlng.lng;
                    
                    // Update coordinate fields
                    document.getElementById('address-lat').value = lat.toFixed(6);
                    document.getElementById('address-lng').value = lng.toFixed(6);
                    
                    // Remove old marker if exists
                    if (addressMarker) {
                        addressMap.removeLayer(addressMarker);
                    }
                    
                    // Reverse geocode to get address if fields are empty
                    const addressField = document.getElementById('edit-address');
                    const countryField = document.getElementById('edit-country');
                    
                    let tooltipText = 'Selected Location';
                    
                    // Always try reverse geocoding to get better address data
                    try {
                        const response = await fetch(`https://nominatim.openstreetmap.org/reverse?format=json&lat=${lat}&lon=${lng}`, {
                            headers: {
                                'User-Agent': 'StartupDataAggregator/1.0'
                            }
                        });
                        
                        if (!response.ok) {
                            throw new Error(`HTTP ${response.status}: ${response.statusText}`);
                        }
                        
                        const data = await response.json();
                        console.log('Reverse geocoding result:', data);
                        
                        if (data && data.address) {
                            // Build address from components
                            const addressParts = [];
                            if (data.address.house_number) addressParts.push(data.address.house_number);
                            if (data.address.road) addressParts.push(data.address.road);
                            if (data.address.suburb || data.address.neighbourhood) {
                                addressParts.push(data.address.suburb || data.address.neighbourhood);
                            }
                            
                            const address = addressParts.join(', ') || data.display_name.split(',').slice(0, 2).join(', ');
                            const country = data.address.country || '';
                            
                            // Always update if we got data (unless user manually filled it)
                            if (!addressField.value || addressField.value === '') {
                                addressField.value = address;
                                console.log('Auto-filled address:', address);
                            }
                            
                            if (!countryField.value || countryField.value === '') {
                                countryField.value = country;
                                console.log('Auto-filled country:', country);
                            }
                            
                            // Use display name for tooltip
                            tooltipText = data.display_name || 'Selected Location';
                        } else {
                            console.warn('No address data in reverse geocoding response');
                            tooltipText = `Location: ${lat.toFixed(4)}, ${lng.toFixed(4)}`;
                        }
                    } catch (error) {
                        console.error('Reverse geocoding failed:', error);
                        tooltipText = `Location: ${lat.toFixed(4)}, ${lng.toFixed(4)}`;
                        alert('Could not auto-fill address. Please type it manually or try clicking again.');
                    }
                    
                    // Add new marker with tooltip
                    addressMarker = L.marker([lat, lng])
                        .bindTooltip(tooltipText, { permanent: false, direction: 'top' })
                        .addTo(addressMap);
            });
            
            // Add existing marker if coordinates exist
            if (company.latitude && company.longitude) {
                if (addressMarker) {
                    addressMap.removeLayer(addressMarker);
                }
                
                // Build address display for tooltip
                const addressParts = [];
                if (company.address) addressParts.push(company.address);
                if (company.city) addressParts.push(company.city);
                if (company.country) addressParts.push(company.country);
                const addressDisplay = addressParts.join(', ') || 'Company Location';
                
                addressMarker = L.marker([company.latitude, company.longitude])
                    .bindTooltip(addressDisplay, { permanent: false, direction: 'top' })
                    .addTo(addressMap);
            }
        }, 100);
    } catch (error) {
        console.error('Error loading company:', error);
        alert('Failed to load company information');
    }
}

// Location search using Nominatim (OpenStreetMap)
document.getElementById('search-location-btn').addEventListener('click', async () => {
    const query = document.getElementById('location-search').value.trim();
    
    if (!query) {
        alert('Please enter a location to search');
        return;
    }
    
    try {
        const response = await fetch(`https://nominatim.openstreetmap.org/search?format=json&q=${encodeURIComponent(query)}&limit=5`);
        const results = await response.json();
        
        const resultsDiv = document.getElementById('search-results');
        
        if (results.length === 0) {
            resultsDiv.innerHTML = '<p style="padding: 10px; color: #666;">No results found. Try a different search term.</p>';
            resultsDiv.style.display = 'block';
            return;
        }
        
        resultsDiv.innerHTML = results.map(result => `
            <div style="padding: 10px; border-bottom: 1px solid #eee; cursor: pointer; hover: background: #f5f5f5;" 
                 onclick="selectSearchLocation(${result.lat}, ${result.lon}, '${result.display_name.replace(/'/g, "\\'")}')">
                <strong>${result.display_name}</strong>
                <div style="font-size: 0.85em; color: #666;">Type: ${result.type || 'unknown'}</div>
            </div>
        `).join('');
        
        resultsDiv.style.display = 'block';
    } catch (error) {
        console.error('Error searching location:', error);
        alert('Failed to search location. Please try again.');
    }
});

// Allow Enter key to trigger search
document.getElementById('location-search').addEventListener('keypress', (e) => {
    if (e.key === 'Enter') {
        e.preventDefault();
        document.getElementById('search-location-btn').click();
    }
});

// Select a location from search results
async function selectSearchLocation(lat, lng, displayName) {
    // Update coordinate fields
    document.getElementById('address-lat').value = parseFloat(lat).toFixed(6);
    document.getElementById('address-lng').value = parseFloat(lng).toFixed(6);
    
    // Parse displayName to extract address, city, and country
    // Format: "Name, Street, District, City, Region, Country"
    const parts = displayName.split(',').map(p => p.trim());
    
    const addressField = document.getElementById('edit-address');
    const cityField = document.getElementById('edit-city');
    const countryField = document.getElementById('edit-country');
    
    if (parts.length >= 2) {
        // Last part is country
        const country = parts[parts.length - 1];
        
        // Look for city-like names (contains "City" or is a known major city)
        let cityIndex = -1;
        let city = '';
        
        for (let i = parts.length - 2; i >= 0; i--) {
            if (parts[i].includes('City') || parts[i].includes('Municipality')) {
                cityIndex = i;
                city = parts[i];
                break;
            }
        }
        
        // Build address from parts before the city (or first 2-3 parts if no city found)
        let address;
        if (cityIndex > 0) {
            address = parts.slice(0, cityIndex).join(', ');
        } else {
            address = parts.slice(0, Math.min(3, parts.length - 1)).join(', ');
        }
        
        addressField.value = address;
        if (city) cityField.value = city;
        countryField.value = country;
        
        console.log('Auto-filled from search - Address:', address, 'City:', city, 'Country:', country);
    }
    
    // Update map view and marker
    if (addressMap) {
        addressMap.setView([lat, lng], 16);
        
        if (addressMarker) {
            addressMap.removeLayer(addressMarker);
        }
        addressMarker = L.marker([lat, lng])
            .bindTooltip(displayName, { permanent: false, direction: 'top' })
            .bindPopup(displayName)
            .addTo(addressMap)
            .openPopup();
    }
    
    // Hide search results
    document.getElementById('search-results').style.display = 'none';
    document.getElementById('location-search').value = '';
}

document.getElementById('edit-address-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const companyId = document.getElementById('address-company-id').value;
    const lat = document.getElementById('address-lat').value;
    const lng = document.getElementById('address-lng').value;
    
    const data = {
        address: document.getElementById('edit-address').value || null,
        city: document.getElementById('edit-city').value || null,
        country: document.getElementById('edit-country').value || null,
        latitude: lat ? parseFloat(lat) : null,
        longitude: lng ? parseFloat(lng) : null,
        osm_link: (lat && lng) ? `https://www.openstreetmap.org/?mlat=${lat}&mlon=${lng}#map=15/${lat}/${lng}` : null,
        changed_by: 'User'
    };
    
    try {
        const response = await fetch(`/api/companies/${companyId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(data)
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert('Address updated successfully');
            document.getElementById('edit-address-modal').style.display = 'none';
            showCompanyDetails(parseInt(companyId));
            loadCompanies();
        } else {
            alert(`Error: ${result.error || 'Failed to update address'}`);
        }
    } catch (error) {
        console.error('Error updating address:', error);
        alert('Failed to update address');
    }
});

// Close edit address modal
document.querySelectorAll('.close-address').forEach(btn => {
    btn.onclick = () => {
        document.getElementById('edit-address-modal').style.display = 'none';
    };
});

// Edit Contact Functions
async function showEditContactModal(companyId) {
    try {
        const response = await fetch(`/api/companies/${companyId}`);
        const company = await response.json();
        
        if (!response.ok) {
            alert(`Error: ${company.error || 'Failed to load company'}`);
            return;
        }
        
        document.getElementById('contact-company-id').value = company.id;
        document.getElementById('edit-email').value = company.email || '';
        document.getElementById('edit-phone').value = company.phone || '';
        document.getElementById('edit-facebook').value = company.facebook_url || '';
        document.getElementById('edit-linkedin').value = company.linkedin_url || '';
        
        document.getElementById('edit-contact-modal').style.display = 'block';
    } catch (error) {
        console.error('Error loading company:', error);
        alert('Failed to load company information');
    }
}

document.getElementById('edit-contact-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const companyId = document.getElementById('contact-company-id').value;
    const data = {
        email: document.getElementById('edit-email').value || null,
        phone: document.getElementById('edit-phone').value || null,
        facebook_url: document.getElementById('edit-facebook').value || null,
        linkedin_url: document.getElementById('edit-linkedin').value || null,
        changed_by: 'User'
    };
    
    try {
        const response = await fetch(`/api/companies/${companyId}`, {
            method: 'PUT',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(data)
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert('Contact information updated successfully');
            document.getElementById('edit-contact-modal').style.display = 'none';
            showCompanyDetails(parseInt(companyId));
            loadCompanies();
        } else {
            alert(`Error: ${result.error || 'Failed to update contact information'}`);
        }
    } catch (error) {
        console.error('Error updating contact:', error);
        alert('Failed to update contact information');
    }
});

// Close edit contact modal
document.querySelectorAll('.close-contact').forEach(btn => {
    btn.onclick = () => {
        document.getElementById('edit-contact-modal').style.display = 'none';
    };
});

// Close on outside click for all modals
window.addEventListener('click', (e) => {
    if (e.target.id === 'edit-founder-modal') {
        e.target.style.display = 'none';
    }
    if (e.target.id === 'edit-address-modal') {
        e.target.style.display = 'none';
    }
    if (e.target.id === 'edit-contact-modal') {
        e.target.style.display = 'none';
    }
});

// Global Companies Map
let companiesMap = null;
let companiesMarkers = [];
let companiesWithLocations = [];

async function showCompaniesMap() {
    document.getElementById('companies-map-modal').style.display = 'block';
    
    // Fetch companies with locations
    try {
        const response = await fetch('/api/companies');
        const allCompanies = await response.json();
        
        companiesWithLocations = allCompanies.filter(c => c.latitude && c.longitude);
        document.getElementById('map-companies-count').textContent = companiesWithLocations.length;
        
        // Initialize map after modal is visible
        setTimeout(() => {
            if (!companiesMap) {
                companiesMap = L.map('companies-map').setView([20, 0], 2);  // World view
                
                L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                    attribution: '© OpenStreetMap contributors',
                    maxZoom: 19
                }).addTo(companiesMap);
            } else {
                companiesMap.invalidateSize();
            }
            
            // Clear existing markers
            companiesMarkers.forEach(marker => companiesMap.removeLayer(marker));
            companiesMarkers = [];
            
            // Add markers for all companies
            companiesWithLocations.forEach(company => {
                const marker = L.marker([company.latitude, company.longitude])
                    .bindPopup(`
                        <div style="min-width: 200px;">
                            <strong>${company.name}</strong><br>
                            ${company.country ? `📍 ${company.country}<br>` : ''}
                            ${company.sector ? `🏢 ${Array.isArray(company.sector) ? company.sector.join(', ') : company.sector}<br>` : ''}
                            <a href="#" onclick="event.preventDefault(); document.getElementById('companies-map-modal').style.display='none'; showCompanyDetails(${company.id});" style="color: #2563eb;">View Details</a>
                        </div>
                    `)
                    .addTo(companiesMap);
                
                companiesMarkers.push({marker, company});
            });
            
            // Fit map to markers if there are any
            if (companiesWithLocations.length > 0) {
                const bounds = L.latLngBounds(companiesWithLocations.map(c => [c.latitude, c.longitude]));
                companiesMap.fitBounds(bounds, {padding: [50, 50]});
            }
        }, 100);
    } catch (error) {
        console.error('Error loading companies map:', error);
        alert('Failed to load companies map');
    }
}

// Map search functionality
document.getElementById('map-search').addEventListener('input', (e) => {
    const searchTerm = e.target.value.toLowerCase();
    
    if (!searchTerm) {
        // Show all markers
        companiesMarkers.forEach(({marker}) => {
            if (!companiesMap.hasLayer(marker)) {
                marker.addTo(companiesMap);
            }
        });
        return;
    }
    
    // Filter markers based on search
    let foundCompany = null;
    companiesMarkers.forEach(({marker, company}) => {
        const matchesName = company.name.toLowerCase().includes(searchTerm);
        const matchesAlias = company.aliases && company.aliases.some(alias => 
            alias.toLowerCase().includes(searchTerm)
        );
        
        if (matchesName || matchesAlias) {
            if (!companiesMap.hasLayer(marker)) {
                marker.addTo(companiesMap);
            }
            if (!foundCompany) {
                foundCompany = {marker, company};
            }
        } else {
            if (companiesMap.hasLayer(marker)) {
                companiesMap.removeLayer(marker);
            }
        }
    });
    
    // Center on first found company
    if (foundCompany) {
        companiesMap.setView([foundCompany.company.latitude, foundCompany.company.longitude], 13);
        foundCompany.marker.openPopup();
    }
});

// View Companies Map button
document.getElementById('view-map-btn').addEventListener('click', showCompaniesMap);

// Close companies map modal
document.querySelectorAll('.close-companies-map').forEach(btn => {
    btn.addEventListener('click', () => {
        document.getElementById('companies-map-modal').style.display = 'none';
    });
});

loadStats();
loadCompanies();
loadCountries();

// Article extraction modal handlers
document.getElementById('extract-article-btn').addEventListener('click', () => {
    document.getElementById('article-extract-modal').style.display = 'block';
    document.getElementById('article-url').value = '';
    document.getElementById('article-extraction-status').innerHTML = '';
    document.getElementById('article-results').innerHTML = '';
});

document.querySelectorAll('.close-article').forEach(btn => {
    btn.addEventListener('click', () => {
        document.getElementById('article-extract-modal').style.display = 'none';
    });
});

// Screenshot and PDF handling
let screenshotImageData = null;
let pdfFileData = null;

// Toggle between URL, text, screenshot, and PDF extraction
document.querySelectorAll('input[name="extract-method"]').forEach(radio => {
    radio.addEventListener('change', (e) => {
        const method = e.target.value;
        document.getElementById('url-input-group').style.display = method === 'url' ? 'block' : 'none';
        document.getElementById('text-input-group').style.display = method === 'text' ? 'block' : 'none';
        document.getElementById('screenshot-input-group').style.display = method === 'screenshot' ? 'block' : 'none';
        document.getElementById('pdf-input-group').style.display = method === 'pdf' ? 'block' : 'none';
        
        // Clear validation
        document.getElementById('article-url').removeAttribute('required');
        document.getElementById('article-text').removeAttribute('required');
        
        if (method === 'url') {
            document.getElementById('article-url').setAttribute('required', 'required');
        } else if (method === 'text') {
            document.getElementById('article-text').setAttribute('required', 'required');
        }
    });
});

// Handle clipboard paste for screenshots
document.addEventListener('paste', (e) => {
    const method = document.querySelector('input[name="extract-method"]:checked')?.value;
    const screenshotGroup = document.getElementById('screenshot-input-group');
    
    if (method !== 'screenshot' || screenshotGroup.style.display === 'none') {
        return;
    }
    
    const items = e.clipboardData?.items;
    if (!items) return;
    
    for (let i = 0; i < items.length; i++) {
        if (items[i].type.indexOf('image') !== -1) {
            e.preventDefault();
            const blob = items[i].getAsFile();
            displayScreenshot(blob);
            break;
        }
    }
});

// Handle file upload button
document.getElementById('screenshot-upload-btn').addEventListener('click', () => {
    document.getElementById('screenshot-upload').click();
});

document.getElementById('screenshot-upload').addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (file && file.type.startsWith('image/')) {
        displayScreenshot(file);
    }
});

function displayScreenshot(blob) {
    const reader = new FileReader();
    reader.onload = (e) => {
        const img = new Image();
        img.onload = () => {
            const canvas = document.getElementById('screenshot-preview');
            const ctx = canvas.getContext('2d');
            
            // Set canvas size to image size (with max width)
            const maxWidth = 800;
            const scale = Math.min(1, maxWidth / img.width);
            canvas.width = img.width * scale;
            canvas.height = img.height * scale;
            
            // Draw image
            ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
            
            // Show preview
            canvas.style.display = 'block';
            
            // Store base64 image data
            screenshotImageData = canvas.toDataURL('image/png');
            
            // Update paste area text
            document.querySelector('#screenshot-paste-area p').textContent = '✅ Screenshot loaded - Paste again to replace';
        };
        img.src = e.target.result;
    };
    reader.readAsDataURL(blob);
}

// PDF upload handler
document.getElementById('pdf-upload-btn').addEventListener('click', () => {
    document.getElementById('pdf-upload').click();
});

document.getElementById('pdf-upload').addEventListener('change', (e) => {
    const file = e.target.files[0];
    if (file && file.type === 'application/pdf') {
        const reader = new FileReader();
        reader.onload = (e) => {
            pdfFileData = e.target.result;
            
            // Show file info
            document.getElementById('pdf-filename').textContent = file.name;
            document.getElementById('pdf-filesize').textContent = (file.size / 1024 / 1024).toFixed(2) + ' MB';
            document.getElementById('pdf-file-info').style.display = 'block';
        };
        reader.readAsDataURL(file);
    } else {
        alert('Please select a valid PDF file');
    }
});

// PDF drag-and-drop handlers
const pdfDropArea = document.getElementById('pdf-drop-area');

pdfDropArea.addEventListener('dragover', (e) => {
    e.preventDefault();
    e.stopPropagation();
    pdfDropArea.style.borderColor = '#6366f1';
    pdfDropArea.style.background = '#f0f4ff';
});

pdfDropArea.addEventListener('dragleave', (e) => {
    e.preventDefault();
    e.stopPropagation();
    pdfDropArea.style.borderColor = '#ddd';
    pdfDropArea.style.background = '#f9f9f9';
});

pdfDropArea.addEventListener('drop', (e) => {
    e.preventDefault();
    e.stopPropagation();
    
    // Reset visual feedback
    pdfDropArea.style.borderColor = '#ddd';
    pdfDropArea.style.background = '#f9f9f9';
    
    const files = e.dataTransfer.files;
    if (files.length > 0) {
        const file = files[0];
        if (file.type === 'application/pdf') {
            const reader = new FileReader();
            reader.onload = (e) => {
                pdfFileData = e.target.result;
                
                // Show file info
                document.getElementById('pdf-filename').textContent = file.name;
                document.getElementById('pdf-filesize').textContent = (file.size / 1024 / 1024).toFixed(2) + ' MB';
                document.getElementById('pdf-file-info').style.display = 'block';
            };
            reader.readAsDataURL(file);
        } else {
            alert('Please drop a valid PDF file');
        }
    }
});

document.getElementById('article-extract-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    
    const method = document.querySelector('input[name="extract-method"]:checked').value;
    const articleUrl = method === 'url' ? document.getElementById('article-url').value : null;
    const articleText = method === 'text' ? document.getElementById('article-text').value : null;
    const autoCreate = document.getElementById('auto-create-companies').checked;
    const statusDiv = document.getElementById('article-extraction-status');
    const resultsDiv = document.getElementById('article-results');
    const submitBtn = e.target.querySelector('button[type="submit"]');
    
    // Validate screenshot if screenshot mode
    if (method === 'screenshot' && !screenshotImageData) {
        statusDiv.innerHTML = '<p style="color: red;">❌ Please paste or upload a screenshot first.</p>';
        return;
    }
    
    // Validate PDF if PDF mode
    if (method === 'pdf' && !pdfFileData) {
        statusDiv.innerHTML = '<p style="color: red;">❌ Please upload a PDF file first.</p>';
        return;
    }
    
    submitBtn.disabled = true;
    const extractionType = method === 'screenshot' ? 'screenshot' : method === 'pdf' ? 'PDF' : 'article';
    statusDiv.innerHTML = '<p>🤖 Extracting companies from ' + extractionType + '... Please wait...</p>';
    resultsDiv.innerHTML = '';
    
    try {
        let endpoint, body;
        
        if (method === 'url') {
            endpoint = '/api/extract-from-article';
            body = {
                article_url: articleUrl,
                auto_create: autoCreate,
                changed_by: 'Article Extraction'
            };
        } else if (method === 'text') {
            endpoint = '/api/extract-from-text';
            body = {
                article_text: articleText,
                auto_create: autoCreate,
                changed_by: 'Text Extraction'
            };
        } else if (method === 'screenshot') {
            endpoint = '/api/extract-from-screenshot';
            body = {
                screenshot_data: screenshotImageData,
                auto_create: autoCreate,
                changed_by: 'Screenshot Extraction'
            };
        } else if (method === 'pdf') {
            endpoint = '/api/extract-from-pdf';
            body = {
                pdf_data: pdfFileData,
                auto_create: autoCreate,
                changed_by: 'PDF Extraction'
            };
        }
        
        const response = await fetch(endpoint, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            },
            body: JSON.stringify(body)
        });
        
        const result = await response.json();
        
        if (!response.ok) {
            statusDiv.innerHTML = `<p style="color: red;">❌ Error: ${result.error}</p>`;
            return;
        }
        
        const companies = result.companies || result.companies_found || [];
        
        if (companies.length === 0) {
            statusDiv.innerHTML = '<p style="color: orange;">⚠️ No companies found in this article.</p>';
            return;
        }
        
        // Display success message
        if (autoCreate) {
            statusDiv.innerHTML = `
                <p style="color: #4caf50;">✅ Article processed successfully!</p>
                <p><strong>Total found:</strong> ${result.total_found}</p>
                <p><strong>Created:</strong> ${result.created || 0}</p>
                <p><strong>Skipped (already exist):</strong> ${result.skipped || 0}</p>
                ${result.authors_processed ? `<p><strong>Authors/Affiliations:</strong> ${result.authors_processed}</p>` : ''}
            `;
        } else {
            statusDiv.innerHTML = `
                <p style="color: #4caf50;">✅ Extraction complete!</p>
                <p><strong>Total found:</strong> ${result.total_found}</p>
            `;
        }
        
        // Display results table
        resultsDiv.innerHTML = `
            <h4 style="margin-top: 20px;">Companies Found:</h4>
            <table style="width: 100%; border-collapse: collapse; margin-top: 10px;">
                <thead>
                    <tr style="background: #f5f5f5; border-bottom: 2px solid #ddd;">
                        <th style="padding: 10px; text-align: left;">Company Name</th>
                        <th style="padding: 10px; text-align: left;">Type</th>
                        <th style="padding: 10px; text-align: left;">Role</th>
                        ${autoCreate ? '<th style="padding: 10px; text-align: left;">Status</th>' : ''}
                    </tr>
                </thead>
                <tbody>
                    ${companies.map((company, idx) => {
                        const created = result.created_companies?.find(c => c.name === company.name);
                        const skipped = result.skipped_companies?.find(c => c.name === company.name);
                        
                        return `
                            <tr style="border-bottom: 1px solid #eee;">
                                <td style="padding: 10px;">
                                    <a href="#" onclick="findAndOpenCompany('${company.name.replace(/'/g, "\\'")}'); return false;" 
                                       style="color: #2196F3; text-decoration: underline; cursor: pointer;">
                                        ${company.name}
                                    </a>
                                </td>
                                <td style="padding: 10px;">
                                    <span class="entity-badge entity-${(Array.isArray(company.entity_type) ? company.entity_type[0] : (company.entity_type || 'Startup')).toLowerCase()}">${Array.isArray(company.entity_type) ? company.entity_type.join(' + ') : (company.entity_type || 'Startup')}</span>
                                </td>
                                <td style="padding: 10px;">${company.role_in_article || 'mentioned'}</td>
                                ${autoCreate ? `<td style="padding: 10px;">${
                                    created ? '<span style="color: #4caf50;">✓ Created</span>' : 
                                    skipped ? `<span style="color: orange;">⚠ ${skipped.reason}</span>` : ''
                                }</td>` : ''}
                            </tr>
                        `;
                    }).join('')}
                </tbody>
            </table>
            
            ${result.authors && result.authors.length > 0 ? `
                <h4 style="margin-top: 30px;">Authors & Affiliations Extracted:</h4>
                <table style="width: 100%; border-collapse: collapse; margin-top: 10px;">
                    <thead>
                        <tr style="background: #f0f4ff; border-bottom: 2px solid #ddd;">
                            <th style="padding: 10px; text-align: left;">Author Name</th>
                            <th style="padding: 10px; text-align: left;">Affiliation</th>
                            <th style="padding: 10px; text-align: left;">Role</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${result.authors.map(author => `
                            <tr style="border-bottom: 1px solid #eee;">
                                <td style="padding: 10px;">${author.name}</td>
                                <td style="padding: 10px;">
                                    <a href="#" onclick="findAndOpenCompany('${author.affiliation.replace(/'/g, "\\'")}'); return false;" 
                                       style="color: #2196F3; text-decoration: underline; cursor: pointer;">
                                        ${author.affiliation}
                                    </a>
                                </td>
                                <td style="padding: 10px;">${Array.isArray(author.roles) ? author.roles.join(', ') : author.roles}</td>
                            </tr>
                        `).join('')}
                    </tbody>
                </table>
            ` : ''}
        `;
        
        // Reload companies if any were created
        if (autoCreate && (result.created > 0 || result.authors_processed > 0)) {
            loadCompanies();
            loadStats();
        }
        
    } catch (error) {
        console.error('Error extracting from article:', error);
        statusDiv.innerHTML = `<p style="color: red;">❌ Error: ${error.message}</p>`;
    } finally {
        submitBtn.disabled = false;
    }
});

// Person Detail Modal Functions
async function showPersonDetails(personId) {
    try {
        const response = await fetch(`/api/co-founders/${personId}`);
        const person = await response.json();
        
        if (!response.ok) {
            alert(`Error: ${person.error || 'Failed to load person'}`);
            return;
        }
        
        const companies = person.companies || [];
        
        document.getElementById('person-detail-content').innerHTML = `
            <h2>${person.name}</h2>
            ${person.aliases && person.aliases.length > 0 ? `<p style="color: #7f8c8d; font-style: italic; margin-top: 5px;">Also known as: ${person.aliases.join(', ')}</p>` : ''}
            ${person.title ? `<p style="color: #666; font-size: 1.1em; margin-top: 10px;">${person.title}</p>` : ''}
            ${person.bio ? `<p style="margin-top: 15px;">${person.bio}</p>` : ''}
            
            <div style="margin-top: 20px; padding: 15px; background: #f8f9fa; border-radius: 8px;">
                <h4 style="margin: 0 0 10px 0; color: #1a1a1a;">LinkedIn Profile</h4>
                ${person.linkedin_url ? `
                    <div style="display: flex; align-items: center; gap: 10px; flex-wrap: wrap;">
                        <a href="${person.linkedin_url}" target="_blank" style="color: #0077b5; text-decoration: none; font-weight: 500; flex: 1; min-width: 200px;">
                            🔗 ${person.linkedin_url}
                        </a>
                        <button onclick="clearLinkedInProfile(${person.id})" class="btn btn-secondary" style="background: #dc3545; color: white;">
                            ✕ Clear
                        </button>
                    </div>
                ` : `
                    <p style="color: #999; margin: 0 0 10px 0;">No LinkedIn profile found</p>
                    <button onclick="extractLinkedInProfile(${person.id})" class="btn btn-primary" style="background: #0077b5;">
                        🔍 Find LinkedIn Profile
                    </button>
                `}
            </div>
            
            <h3 style="margin-top: 30px; border-bottom: 2px solid #ddd; padding-bottom: 10px;">
                Company Affiliations (${companies.length})
            </h3>
            
            ${companies.length > 0 ? `
                <div style="margin-top: 20px;">
                    ${companies.map(company => `
                        <div style="padding: 15px; border: 1px solid #e0e0e0; border-radius: 8px; margin-bottom: 15px; background: #f9f9f9;">
                            <h4 style="margin: 0;">
                                <a href="#" onclick="viewCompany(${company.id}); return false;" style="color: #2196F3; text-decoration: none;">
                                    ${company.name}
                                </a>
                            </h4>
                            <div style="margin-top: 8px;">
                                ${company.entity_type ? 
                                    (Array.isArray(company.entity_type) ? 
                                        company.entity_type.map(type => 
                                            `<span class="badge badge-entity-type">${type}</span>`
                                        ).join(' ') : 
                                        `<span class="badge badge-entity-type">${company.entity_type}</span>`
                                    ) : ''
                                }
                                ${company.roles && company.roles.length > 0 ? 
                                    company.roles.map(role => 
                                        `<span class="badge" style="background: #9c27b0; color: white; margin-left: 5px;">${role}</span>`
                                    ).join(' ') : ''
                                }
                            </div>
                            ${company.website_url ? `
                                <a href="${company.website_url}" target="_blank" style="color: #666; font-size: 0.9em; display: inline-block; margin-top: 8px;">
                                    🔗 ${company.website_url}
                                </a>
                            ` : ''}
                        </div>
                    `).join('')}
                </div>
            ` : `
                <p style="color: #999; margin-top: 20px;">No company affiliations found.</p>
            `}
        `;
        
        document.getElementById('person-detail-modal').style.display = 'block';
    } catch (error) {
        console.error('Error loading person details:', error);
        alert('Failed to load person information');
    }
}

function viewCompany(companyId) {
    document.getElementById('person-detail-modal').style.display = 'none';
    showCompanyDetails(companyId);
}

async function extractLinkedInProfile(personId) {
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = 'Searching...';
    
    try {
        const response = await fetch(`/api/people/${personId}/extract-linkedin`, {
            method: 'POST'
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert('LinkedIn profile found and saved!');
            showPersonDetails(personId);
        } else {
            alert(`Error: ${result.error || 'Failed to find LinkedIn profile'}`);
            btn.disabled = false;
            btn.textContent = '🔍 Find LinkedIn Profile';
        }
    } catch (error) {
        console.error('Error extracting LinkedIn:', error);
        alert('Failed to extract LinkedIn profile');
        btn.disabled = false;
        btn.textContent = '🔍 Find LinkedIn Profile';
    }
}

async function clearLinkedInProfile(personId) {
    if (!confirm('Are you sure you want to clear this LinkedIn profile URL?')) {
        return;
    }
    
    const btn = event.target;
    btn.disabled = true;
    btn.textContent = 'Clearing...';
    
    try {
        const response = await fetch(`/api/people/${personId}/clear-linkedin`, {
            method: 'DELETE'
        });
        
        const result = await response.json();
        
        if (response.ok) {
            alert('LinkedIn profile cleared successfully!');
            showPersonDetails(personId);
        } else {
            alert(`Error: ${result.error || 'Failed to clear LinkedIn profile'}`);
            btn.disabled = false;
            btn.textContent = '✕ Clear';
        }
    } catch (error) {
        console.error('Error clearing LinkedIn:', error);
        alert('Failed to clear LinkedIn profile');
        btn.disabled = false;
        btn.textContent = '✕ Clear';
    }
}

async function reanalyzeNewsForRelationships(companyId) {
    if (!confirm('Re-analyze news articles to find missed investment/acquisition relationships?')) {
        return;
    }
    
    try {
        const response = await fetch(`/api/companies/${companyId}/reanalyze-news`, {
            method: 'POST',
            headers: {
                'Content-Type': 'application/json'
            }
        });
        
        const result = await response.json();
        
        if (response.ok) {
            if (result.relationships_found > 0) {
                alert(`✅ Found ${result.relationships_found} relationships!\n\n${result.relationships.map(r => `${r.investor} → ${r.portfolio} (${r.type})`).join('\n')}`);
                // Refresh company details to show new relationships
                showCompanyDetails(companyId);
            } else {
                alert('No new relationships found in the news articles.');
            }
        } else {
            alert(`Error: ${result.error || 'Failed to re-analyze news'}`);
        }
    } catch (error) {
        console.error('Error re-analyzing news:', error);
        alert('Failed to re-analyze news articles');
    }
}

// Close person detail modal
document.querySelectorAll('.close-person-detail').forEach(btn => {
    btn.onclick = () => {
        document.getElementById('person-detail-modal').style.display = 'none';
    };
});

// Source Statistics Modal
document.getElementById('source-stats-btn')?.addEventListener('click', async () => {
    const modal = document.getElementById('source-stats-modal');
    const content = document.getElementById('source-stats-content');
    
    modal.style.display = 'block';
    content.innerHTML = '<div class="loading">Loading source statistics...</div>';
    
    try {
        const response = await fetch('/api/source-stats');
        const data = await response.json();
        
        content.innerHTML = `
            <div style="display: grid; grid-template-columns: repeat(3, 1fr); gap: 20px; margin-bottom: 30px; padding: 15px; background: #f8f9fa; border-radius: 8px;">
                <div>
                    <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px; text-transform: uppercase; font-weight: bold;">Total Extracted Companies</div>
                    <div style="font-size: 24px; font-weight: 700; color: #1a1a1a;">${data.total_extracted_companies || 0}</div>
                </div>
                <div>
                    <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px; text-transform: uppercase; font-weight: bold;">Total News Articles</div>
                    <div style="font-size: 24px; font-weight: 700; color: #1a1a1a;">${data.total_news_articles || 0}</div>
                </div>
                <div>
                    <div style="font-size: 12px; color: #6c757d; margin-bottom: 4px; text-transform: uppercase; font-weight: bold;">Unique Sources</div>
                    <div style="font-size: 24px; font-weight: 700; color: #1a1a1a;">${(data.news_by_source?.length || 0)}</div>
                </div>
            </div>

            <h3 style="margin-top: 30px; margin-bottom: 15px;">Companies Extracted by Source Domain</h3>
            <div style="background: white; border: 1px solid #e1e4e8; border-radius: 8px; overflow: hidden; margin-bottom: 30px;">
                <table style="width: 100%; border-collapse: collapse;">
                    <thead>
                        <tr style="background: #f8f9fa; border-bottom: 2px solid #e1e4e8;">
                            <th style="padding: 12px; text-align: left; font-size: 13px; color: #6c757d; font-weight: 600;">Source Domain</th>
                            <th style="padding: 12px; text-align: right; font-size: 13px; color: #6c757d; font-weight: 600;">Company Count</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${data.companies_by_source?.map(item => `
                            <tr style="border-bottom: 1px solid #e1e4e8;">
                                <td style="padding: 12px; font-size: 14px; color: #1a1a1a;">${item.source_domain || 'Unknown'}</td>
                                <td style="padding: 12px; text-align: right; font-size: 14px; font-weight: 600; color: #5469d4;">${item.company_count}</td>
                            </tr>
                        `).join('') || '<tr><td colspan="2" style="padding: 20px; text-align: center; color: #999;">No data available</td></tr>'}
                    </tbody>
                </table>
            </div>

            <h3 style="margin-top: 30px; margin-bottom: 15px;">News Articles by Source</h3>
            <div style="background: white; border: 1px solid #e1e4e8; border-radius: 8px; overflow: hidden; margin-bottom: 30px;">
                <table style="width: 100%; border-collapse: collapse;">
                    <thead>
                        <tr style="background: #f8f9fa; border-bottom: 2px solid #e1e4e8;">
                            <th style="padding: 12px; text-align: left; font-size: 13px; color: #6c757d; font-weight: 600;">Source Domain</th>
                            <th style="padding: 12px; text-align: right; font-size: 13px; color: #6c757d; font-weight: 600;">Article Count</th>
                        </tr>
                    </thead>
                    <tbody>
                        ${data.news_by_source?.map(item => `
                            <tr style="border-bottom: 1px solid #e1e4e8;">
                                <td style="padding: 12px; font-size: 14px; color: #1a1a1a;">${item.source || 'Unknown'}</td>
                                <td style="padding: 12px; text-align: right; font-size: 14px; font-weight: 600; color: #5469d4;">${item.article_count}</td>
                            </tr>
                        `).join('') || '<tr><td colspan="2" style="padding: 20px; text-align: center; color: #999;">No data available</td></tr>'}
                    </tbody>
                </table>
            </div>

            <h3 style="margin-top: 30px; margin-bottom: 15px;">News Articles by Category</h3>
            <div style="display: grid; grid-template-columns: repeat(auto-fill, minmax(200px, 1fr)); gap: 15px;">
                ${data.news_by_category?.map(item => `
                    <div style="padding: 20px; background: linear-gradient(135deg, #667eea 0%, #764ba2 100%); border-radius: 8px; color: white; text-align: center;">
                        <div style="font-size: 14px; opacity: 0.9; text-transform: capitalize;">${item.category || 'Uncategorized'}</div>
                        <div style="font-size: 32px; font-weight: bold; margin-top: 8px;">${item.count}</div>
                    </div>
                `).join('') || '<p style="color: #999;">No categorized articles</p>'}
            </div>
        `;
    } catch (error) {
        console.error('Error loading source statistics:', error);
        content.innerHTML = '<p style="color: red; text-align: center; padding: 20px;">Failed to load source statistics</p>';
    }
});

// Close source stats modal
document.querySelectorAll('.close-source-stats').forEach(btn => {
    btn.onclick = () => {
        document.getElementById('source-stats-modal').style.display = 'none';
    };
});

// Close modal when clicking outside
window.addEventListener('click', (e) => {
    const modal = document.getElementById('source-stats-modal');
    if (e.target === modal) {
        modal.style.display = 'none';
    }
});
