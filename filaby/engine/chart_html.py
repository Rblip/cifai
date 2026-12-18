"""D-178: chart_html module for turning chart blocks into HTML fragments.

This module provides functions to convert chart data blocks into HTML fragments
with fixed class names. The stylesheet (filaby-charts.css) controls the visual
appearance through CSS variables.
"""
import html


def style_tokens():
    """Return the CSS custom property values from the stylesheet's :root block.
    
    The PDF uses these values for consistent styling.
    Returns a dict with keys: 'fl-shade', 'fl-ink', 'fl-hatch', etc.
    """
    import re
    from pathlib import Path
    
    # Try multiple locations for the CSS file
    candidates = [
        Path(__file__).parent.parent / "assets" / "filaby-charts.css",  # source: filaby/engine/ -> filaby/assets/
        Path(__file__).parent / "assets" / "filaby-charts.css",      # zip: extracted/ -> extracted/assets/
    ]
    css_file = next((c for c in candidates if c.exists()), None)
    
    if not css_file:
        return {}
    
    css_content = css_file.read_text(encoding="utf-8")
    
    # Extract :root block
    root_match = re.search(r':root\s*\{([^}]*)\}', css_content, re.DOTALL)
    if not root_match:
        return {}
    
    root_block = root_match.group(1)
    
    # Extract all --fl-* variables
    tokens = {}
    for match in re.finditer(r'--fl-([a-zA-Z0-9-]+)\s*:\s*([^;]+)', root_block):
        var_name = match.group(1)
        value = match.group(2).strip()
        tokens[f'--fl-{var_name}'] = value
    
    return tokens


def _html_row(chart, row):
    """Build an HTML row for a per-loan chart."""
    # row has: label, sublabel, break_even, stake, result
    be = row.get('break_even')
    
    # Format break_even
    if isinstance(be, dict):
        # Range: {low, high}
        be_low = be.get('low', 0)
        be_high = be.get('high', 0)
        shade_html = f'<div class="fl-hatch" style="--fl-x:{be_low*100}%;--fl-w:{(be_high-be_low)*100}%"></div>'
    elif isinstance(be, (int, float)):
        # Single value
        be_pct = be * 100 if be <= 1 else 100
        if be < 1:
            shade_html = f'<div class="fl-shade" style="--fl-x:{be_pct}%"></div>'
        else:
            shade_html = ''
    else:
        shade_html = ''
    
    stake = row.get('stake', 0)
    stake_pct = stake * 100
    
    # Result class
    result = row.get('result', '')
    result_class = 'fl-no' if 'no stake is enough' in result or 'raises' in result else ''
    
    # Sublabel
    sublabel = row.get('sublabel', '')
    sub_html = f'<span class="fl-sub">{html.escape(sublabel)}</span>' if sublabel else ''
    
    return f'''<div class="fl-row">
  <div class="fl-label">{html.escape(row.get('label', ''))}{sub_html}</div>
  <div class="fl-track">{shade_html}<div class="fl-stake" style="--fl-x:{stake_pct}%"></div></div>
  <div class="fl-result{(" " + result_class) if result_class else ""}">{html.escape(result)}</div>
</div>'''


def _html_ladder_row(chart, row, companies):
    """Build an HTML row for a ladder chart."""
    tax = row.get('tax', 0)
    label = row.get('label', '')
    be = row.get('break_even', 0)
    result = row.get('result', '')
    reference = row.get('reference', None)
    countries = row.get('countries', [])
    
    # Format break_even
    be_pct = be * 100 if be <= 1 else 100
    if be < 1:
        shade_html = f'<div class="fl-shade" style="--fl-x:{be_pct}%"></div>'
    else:
        shade_html = ''
    
    # Company lines
    company_lines = ''
    for c in companies:
        company_lines += f'<div class="fl-company-line" style="--fl-x:{c["stake"]*100}%"></div>'
    
    # Reference
    ref_html = f'<span class="fl-reference">{html.escape(reference)}</span>' if reference else ''
    
    # Countries
    country_html = ''
    if countries:
        country_spans = []
        for country in countries:
            classes = ['fl-country']
            if country.get('bold'):
                classes.append('fl-bold')
            if country.get('approx'):
                classes.append('fl-approx')
            name = country["name"]
            if country.get('approx'):
                name = f"≈ {name}"
            country_spans.append(f'<span class="{" ".join(classes)}">{html.escape(name)}</span>')
        country_html = f'<span class="fl-sub">{", ".join(country_spans)}</span>'
    
    # Result class
    result_class = 'fl-no' if 'no stake is enough' in result else ''
    
    return f'''<div class="fl-row">
  <div class="fl-label">{html.escape(label)}{ref_html}{country_html}</div>
  <div class="fl-track">{shade_html}{company_lines}</div>
  <div class="fl-result{(" " + result_class) if result_class else ""}">{html.escape(result)}</div>
</div>'''


def build_html(block):
    """Build HTML fragment for a chart block.
    
    Adds an 'html' field to the block with the HTML fragment.
    """
    if 'html' in block:
        return  # Already has html
    
    chart = block.get('chart', {})
    kind = chart.get('kind')
    text = block.get('text', '')
    
    if kind == 'break_even_loans':
        rows = chart.get('rows', [])
        row_html = ''.join(_html_row(chart, row) for row in rows)
        
        axis = '<div class="fl-axis">'
        for tick in [0, 25, 50, 75, 100]:
            axis += f'<span class="fl-tick" style="--fl-x:{tick}%">{tick}%</span>'
        axis += '<span class="fl-axis-label">group\'s stake in the borrower</span></div>'
        
        html_content = f'<figure class="fl-chart fl-loans">{row_html}{axis}<figcaption class="fl-text">{html.escape(text)}</figcaption></figure>'
        block['html'] = html_content
        
    elif kind == 'break_even_ladder':
        panels = chart.get('panels', [])
        panel_html = ''
        
        for panel in panels:
            country = panel.get('country', '')
            saving = panel.get('saving', '')
            companies = panel.get('companies', [])
            rows = panel.get('rows', [])
            
            # Panel header
            panel_header = f'<div class="fl-panel-head"><span class="fl-panel-title">{html.escape(country)}</span><span class="fl-saving">{html.escape(saving)}</span></div>'
            
            # Company names with stacking
            company_spans = []
            for i, c in enumerate(companies):
                company_spans.append(f'<span class="fl-company" style="--fl-x:{c["stake"]*100}%;--fl-level:{i}">{html.escape(c["name"])} {int(c["stake"]*100)}%</span>')
            companies_html = f'<div class="fl-companies" style="--fl-levels:{len(companies)}">{"".join(company_spans)}</div>'
            
            # Rows
            rows_html = ''.join(_html_ladder_row(chart, row, companies) for row in rows)
            
            # Axis
            axis = '<div class="fl-axis">'
            for tick in [0, 25, 50, 75, 100]:
                axis += f'<span class="fl-tick" style="--fl-x:{tick}%">{tick}%</span>'
            axis += '<span class="fl-axis-label">group\'s stake in the borrower</span></div>'
            
            panel_html += f'<div class="fl-panel">{panel_header}{companies_html}{rows_html}{axis}</div>'
        
        html_content = f'<figure class="fl-chart fl-ladder">{panel_html}<figcaption class="fl-text">{html.escape(text)}</figcaption></figure>'
        block['html'] = html_content
